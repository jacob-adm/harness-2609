"""Acceptance tests for the sandbox (REQ-20) and the action log (REQ-21).

The tests in ``RealSandbox`` run commands under the operating system's sandbox and are
skipped where none is installed.
"""
import hashlib
import json
import pathlib
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from h2609 import sandbox as sandbox_module
from h2609.actionlog import ActionLog, verify
from h2609.cli import build_agent, main, run_check
from h2609.policy import DEFAULT_POLICY, Policy, PolicyError, load_rules
from h2609.provider import Response, ScriptedModel, text, tool_use
from h2609.sandbox import Sandbox, SandboxError, platform_sandbox
from h2609.tools import builtin_tools

HAS_SANDBOX = platform_sandbox() is not None


class Dirs(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name).resolve()
        self.work, self.tmp, self.outside = base / "work", base / "tmp", base / "outside"
        for d in (self.work, self.tmp, self.outside):
            d.mkdir()
        (self.work / ".git").mkdir()
        self.box = Sandbox(self.work, self.tmp)


@unittest.skipUnless(HAS_SANDBOX, "no operating system sandbox on this machine")
class RealSandbox(Dirs):
    def test_req20_a_write_inside_the_work_tree_succeeds(self):
        result = self.box.run("echo in > in.txt && echo t > \"$TMPDIR/t.txt\"")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual((self.work / "in.txt").read_text(), "in\n")
        self.assertTrue((self.tmp / "t.txt").exists())

    def test_req20_a_write_outside_the_work_tree_fails(self):
        target = self.outside / "out.txt"
        for command in (f"echo out > {target}", f"cp /etc/hosts {target}", f"python3 -c \"open('{target}','w')\"",
                        f"mkdir {self.outside}/d", f"ln -s {self.outside} link && echo x > link/out.txt"):
            with self.subTest(command=command):
                self.assertNotEqual(self.box.run(command).returncode, 0)
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), [])

    def test_req20_an_existing_file_outside_cannot_be_changed_or_removed(self):
        victim = self.outside / "keep.txt"
        victim.write_text("keep")
        for command in (f"rm {victim}", f"echo x >> {victim}", f"mv {victim} {self.work}/stolen.txt"):
            self.box.run(command)
        self.assertEqual(victim.read_text(), "keep")

    def test_req20_the_network_is_off_unless_granted(self):
        server = socket.socket()
        self.addCleanup(server.close)
        server.bind(("127.0.0.1", 0))
        server.listen(4)
        port = server.getsockname()[1]
        connect = f"{sys.executable} -c \"import socket; socket.create_connection(('127.0.0.1', {port}), 3)\""
        self.assertNotEqual(self.box.run(connect).returncode, 0)
        self.assertEqual(self.box.run(connect, network=True).returncode, 0)

    def test_req20_a_credential_directory_cannot_be_read(self):
        secrets = self.outside / "secrets"
        secrets.mkdir()
        (secrets / "key").write_text("PRIVATE")
        self.box.credentials = [secrets]
        result = self.box.run(f"cat {secrets}/key")
        self.assertNotEqual(result.returncode, 0)
        self.assertNotIn("PRIVATE", result.stdout)
        self.assertEqual(self.box.run("cat /etc/hosts").returncode, 0)   # other reads still work

    def test_req20_the_sandbox_is_on_by_default_and_the_attempt_is_logged(self):
        target = self.outside / "escaped.txt"
        log = ActionLog(self.outside / "log" / "run.jsonl")
        model = ScriptedModel([Response([tool_use("b", "bash", command=f"echo x > {target}")], "tool_use"),
                               Response([text("done")])])
        build_agent(model, self.work, mode="bypass", log=log).run("task")
        self.assertFalse(target.exists())
        self.assertIn("exit=1", model.requests[1]["messages"][-1]["content"][0]["content"])
        entries = [json.loads(line) for line in log.path.read_text().splitlines()]
        self.assertEqual([(e["kind"], e["tool"]) for e in entries], [("decision", "bash"), ("result", "bash")])
        self.assertEqual(entries[0]["args"]["command"], f"echo x > {target}")
        self.assertTrue(verify(log.path)[0])

    def test_req18_in_plan_mode_the_system_refuses_a_write_a_rule_wrongly_allows(self):
        wrong = self.outside / "policy.toml"
        wrong.write_text("common_commands = true\n[[rule]]\nid = 'wrong'\ntool = 'bash'\neffect = 'allow'\nread_only = true\n"
                         "command = '^(touch|rm|tee) '\nmatch = ['touch x']\nno_match = ['ls']\n")
        (self.work / "kept.txt").write_text("kept")
        for mode, changed in (("plan", False), ("default", True), ("bypass", True)):
            with self.subTest(mode=mode):
                log = ActionLog(self.outside / f"{mode}.jsonl")
                model = ScriptedModel([
                    Response([tool_use("t", "bash", command="touch new.txt"), tool_use("r", "bash", command="rm kept.txt"),
                              tool_use("g", "bash", command="ls")], "tool_use"), Response([text("done")])])
                build_agent(model, self.work, mode=mode, user_dir=self.outside, log=log).run("task")
                decisions = [e["effect"] for e in map(json.loads, log.path.read_text().splitlines()) if e["kind"] == "decision"]
                self.assertEqual(decisions, ["allow"] * 3)   # the rules let it through; the system decides
                self.assertEqual((self.work / "new.txt").exists(), changed)
                if mode == "plan":
                    self.assertEqual((self.work / "kept.txt").read_text(), "kept")
                self.assertIn("exit=0", model.requests[1]["messages"][-1]["content"][2]["content"])

    def test_req18_a_read_only_sandbox_still_has_a_temporary_directory_and_git(self):
        box = Sandbox(self.work, self.tmp, read_only=True)
        (self.work / ".git").rmdir()
        subprocess.run(["git", "init", "-q", str(self.work)], check=True)
        done = box.run('git status --short && echo x > "$TMPDIR/a" && cat "$TMPDIR/a"')
        self.assertEqual((done.returncode, done.stdout), (0, "x\n"), done.stderr)
        with self.assertRaises(PermissionError):
            box.check_write(self.work / "a.txt")
        box.check_write(self.tmp / "a.txt")

    def unattended(self, command, **options):
        """One command in default mode with nobody to ask: what the model was told, and the log's decision."""
        log = ActionLog(self.outside / f"{len(list(self.outside.iterdir()))}.jsonl")
        model = ScriptedModel([Response([tool_use("t", "bash", command=command)], "tool_use"), Response([text("done")])])
        own = self.outside / "own"
        own.mkdir(exist_ok=True)
        (own / "policy.toml").write_text("common_commands = true\n")
        build_agent(model, self.work, mode="default", ask=None, log=log, user_dir=own, **options).run("task")
        decision = next(e for e in map(json.loads, log.path.read_text().splitlines()) if e["kind"] == "decision")
        return model.requests[1]["messages"][-1]["content"][0]["content"], (decision["effect"], decision["rule"])

    def test_req22_an_unattended_run_can_run_the_tests_in_the_sandbox_and_nothing_else(self):
        outside = self.outside / "written.txt"
        (self.work / "test_a.py").write_text(
            "import pathlib, unittest\nclass A(unittest.TestCase):\n"
            "    def test_inside(self):\n        pathlib.Path('inside.txt').write_text('x')\n"
            f"    def test_outside(self):\n        pathlib.Path({str(outside)!r}).write_text('x')\n")
        tests = "python3 -m unittest 2>&1 | tail -20"
        shown, decision = self.unattended(tests)
        self.assertEqual(decision, ("allow", "test-unittest, read-only-commands"))
        self.assertIn("Ran 2 tests", shown)
        self.assertIn("errors=1", shown)   # the write outside the work tree
        self.assertTrue((self.work / "inside.txt").exists())
        self.assertFalse(outside.exists())

        shown, decision = self.unattended("python3 test_a.py")
        self.assertEqual(decision, ("deny", "no-rule"))
        self.assertIn("nobody can be asked", shown)
        self.assertEqual(self.unattended(tests, sandbox=False)[1], ("deny", "no-rule"))

    def test_with_the_sandbox_turned_off_the_same_write_succeeds(self):
        target = self.outside / "unconfined.txt"
        Sandbox(self.work, self.tmp, enabled=False).run(f"echo x > {target}")
        self.assertTrue(target.exists())


class StandardInput(unittest.TestCase):
    """A command must not read what was sent to the harness: with --acp that is the protocol."""

    def left_after(self, make_tool):
        script = ("import sys, tempfile\nfrom h2609.sandbox import Sandbox\nfrom h2609.tools import builtin_tools\n"
                  "work, tmp = tempfile.mkdtemp(), tempfile.mkdtemp()\n"
                  f"shown = {make_tool}['bash'].run(command='cat')\n"
                  "print(repr((shown, sys.stdin.read())))\n")
        done = subprocess.run([sys.executable, "-c", script], input="for the harness\n", capture_output=True,
                              text=True, timeout=60, cwd=pathlib.Path(__file__).parent.parent)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def test_req20_a_command_reads_nothing_from_the_harness_standard_input(self):
        tools = ["builtin_tools(work)", "builtin_tools(work, Sandbox(work, tmp, enabled=False))"]
        if HAS_SANDBOX:
            tools.append("builtin_tools(work, Sandbox(work, tmp))")
        for make_tool in tools:
            with self.subTest(tools=make_tool):
                self.assertEqual(self.left_after(make_tool), repr(("exit=0\nstdout:\n\nstderr:\n", "for the harness\n")))


class EndOfCommand(Dirs):
    """When the harness says a command has ended, nothing of it is still running."""

    def boxes(self):
        return [Sandbox(self.work, self.tmp, enabled=False)] + ([self.box] if HAS_SANDBOX else [])

    def assert_stopped(self):
        """The command's background part would write this file after two seconds."""
        time.sleep(2.5)
        self.assertFalse((self.work / "late.txt").exists())

    def test_req20_a_timed_out_command_and_its_children_are_stopped(self):
        for box in self.boxes():
            with self.subTest(enabled=box.enabled):
                start = time.monotonic()
                with self.assertRaises(subprocess.TimeoutExpired):
                    box.run("(sleep 2; touch late.txt) | cat; echo x", timeout=1)
                self.assertLess(time.monotonic() - start, 2)
                self.assert_stopped()

    def test_req20_a_process_left_in_the_background_ends_with_the_command(self):
        for box in self.boxes():
            with self.subTest(enabled=box.enabled):
                done = box.run("(sleep 2; touch late.txt) > /dev/null 2>&1 & echo started", timeout=10)
                self.assertEqual((done.returncode, done.stdout), (0, "started\n"))
                self.assert_stopped()

    def test_req20_output_that_is_not_utf8_is_shown_with_replacement_characters(self):
        for box in self.boxes():
            with self.subTest(enabled=box.enabled):
                self.assertEqual(box.run("printf 'a\\377b'").stdout, "a\ufffdb")

    def test_req32_a_finish_check_that_times_out_counts_as_failed(self):
        box = Sandbox(self.work, self.tmp, enabled=False)
        passed, output = run_check(box, "sleep 5", timeout=0.5)
        self.assertFalse(passed)
        self.assertIn("timed out after 0.5 seconds", output)


class FileToolLimits(Dirs):
    """The file tools run in the harness process and are held to the same limits by a path check."""

    def test_req20_file_tools_cannot_write_outside_the_work_tree(self):
        tools = builtin_tools(self.work, self.box)
        (self.outside / "f.txt").write_text("old")
        (self.work / "link").symlink_to(self.outside)
        for call in (lambda: tools["write_file"].run(path=str(self.outside / "new.txt"), content="x"),
                     lambda: tools["write_file"].run(path="../outside/new.txt", content="x"),
                     lambda: tools["write_file"].run(path="link/new.txt", content="x"),
                     lambda: tools["search_replace"].run(path=str(self.outside / "f.txt"), search="old", replace="new")):
            with self.assertRaisesRegex(PermissionError, "sandbox"):
                call()
        self.assertEqual(sorted(p.name for p in self.outside.iterdir()), ["f.txt"])
        self.assertEqual((self.outside / "f.txt").read_text(), "old")
        self.assertEqual(tools["write_file"].run(path="ok.txt", content="x"), "wrote 1 characters")

    def test_req20_file_tools_cannot_read_a_credential_directory(self):
        secrets = self.outside / "secrets"
        secrets.mkdir()
        (secrets / "key").write_text("PRIVATE")
        self.box.credentials = [secrets]
        with self.assertRaisesRegex(PermissionError, "credential"):
            builtin_tools(self.work, self.box)["read_file"].run(path=str(secrets / "key"))


class SandboxSetup(Dirs):
    def test_req20_no_sandbox_binary_is_an_error_not_an_unconfined_run(self):
        with mock.patch.object(sandbox_module, "platform_sandbox", return_value=None):
            with self.assertRaises(SandboxError):
                self.box.run("true")
        def no_model(*args):
            raise AssertionError("the command line reached the model")
        refuse_model = mock.patch.dict(sys.modules, {"h2609.anthropic_provider": mock.Mock(AnthropicModel=no_model)})
        with mock.patch("h2609.sandbox.platform_sandbox", return_value=None), refuse_model:
            self.assertEqual(main(["some task"]), 2)   # the command line refuses to start

    def test_req20_the_linux_command_line_binds_only_the_two_writable_directories(self):
        with mock.patch.object(sandbox_module, "platform_sandbox", return_value="bubblewrap"):
            argv = self.box.argv("true")
            binds = [argv[i + 1] for i, a in enumerate(argv) if a == "--bind"]
            self.assertEqual(binds, [str(self.work), str(self.tmp)])
            self.assertEqual(argv[1:4], ["--ro-bind", "/", "/"])
            self.assertIn("--unshare-net", argv)
            self.assertNotIn("--unshare-net", self.box.argv("true", network=True))

    def test_req20_only_a_rule_grants_the_network_and_only_to_a_whole_command(self):
        path = self.outside / "policy.toml"
        path.write_text("[[rule]]\nid = 'fetch'\ntool = 'bash'\neffect = 'allow'\nnetwork = true\n"
                        "command = '^curl(\\s|$)'\nmatch = ['curl https://example.org']\nno_match = ['ls']\n")
        granted = Policy(load_rules(DEFAULT_POLICY, path), workdir=self.work)
        plain = Policy(load_rules(DEFAULT_POLICY), workdir=self.work)
        self.assertTrue(granted.network_allowed("curl https://example.org"))
        self.assertFalse(plain.network_allowed("curl https://example.org"))
        for command in ("curl https://example.org; python3 send.py", "python3 send.py", "", "curl x <<EOF\nEOF"):
            self.assertFalse(granted.network_allowed(command), command)
        path.write_text("[[rule]]\nid = 'bad'\ntool = 'bash'\neffect = 'deny'\nnetwork = true\n"
                        "command = '^curl'\nmatch = ['curl x']\nno_match = ['ls']\n")
        with self.assertRaisesRegex(PolicyError, "network needs an allow rule"):
            load_rules(path)


class Log(Dirs):
    def run_two_calls(self):
        log = ActionLog(self.outside / "run.jsonl")
        model = ScriptedModel([
            Response([tool_use("a", "write_file", path="ok.txt", content="x"),
                      tool_use("b", "bash", command="sudo ls")], "tool_use"),
            Response([text("done")])])
        build_agent(model, self.work, mode="bypass", log=log).run("task")
        return log, [json.loads(line) for line in log.path.read_text().splitlines()]

    def test_req21_allowed_and_refused_calls_are_both_logged_with_their_rule(self):
        log, entries = self.run_two_calls()
        self.assertEqual([(e["kind"], e["tool"], e.get("effect") or e.get("outcome")) for e in entries],
                         [("decision", "write_file", "allow"), ("result", "write_file", "ok"),
                          ("decision", "bash", "deny")])
        self.assertEqual(entries[0]["rule"], "bypass-mode")
        self.assertEqual(entries[2]["rule"], "floor-elevated-privileges")
        self.assertEqual(entries[2]["args"], {"command": "sudo ls"})
        ok, message = verify(log.path)
        self.assertTrue(ok, message)
        self.assertIn(log.last, message)

    def test_req21_changing_one_byte_of_an_earlier_entry_fails_verification(self):
        log, _ = self.run_two_calls()
        lines = log.path.read_text().splitlines()
        lines[0] = lines[0].replace("ok.txt", "ok.tzt")
        log.path.write_text("\n".join(lines) + "\n")
        self.assertEqual(verify(log.path), (False, "the chain breaks at line 1"))

    def test_req21_removing_or_reordering_entries_fails_verification(self):
        log, _ = self.run_two_calls()
        lines = log.path.read_text().splitlines()
        log.path.write_text("\n".join([lines[0], lines[2]]) + "\n")
        self.assertFalse(verify(log.path)[0])
        log.path.write_text("\n".join([lines[1], lines[0], lines[2]]) + "\n")
        self.assertFalse(verify(log.path)[0])

    def test_req21_entries_cut_from_the_end_change_the_final_hash(self):
        log, _ = self.run_two_calls()
        lines = log.path.read_text().splitlines()
        log.path.write_text("\n".join(lines[:-1]) + "\n")
        ok, message = verify(log.path)
        self.assertTrue(ok)                    # a shorter chain is still a chain: the stated limit
        self.assertNotIn(log.last, message)    # but its final hash is not the one the run printed

    def test_req21_a_result_carries_the_exit_status_and_a_hash_of_the_output(self):
        log = ActionLog(self.outside / "exit.jsonl")
        model = ScriptedModel([
            Response([tool_use("a", "bash", command="echo fine"), tool_use("b", "bash", command="echo bad >&2; exit 3"),
                      tool_use("c", "read_file", path="missing.txt")], "tool_use"),
            Response([text("done")])])
        build_agent(model, self.work, mode="bypass", sandbox=False, log=log).run("task")
        results = [json.loads(line) for line in log.path.read_text().splitlines() if '"kind": "result"' in line]
        self.assertEqual([(r["tool"], r["outcome"], r.get("exit", "absent")) for r in results],
                         [("bash", "ok", 0), ("bash", "ok", 3), ("read_file", "error", "absent")])
        shown = model.requests[1]["messages"][-1]["content"][1]["content"]       # what the model was given
        inner = shown[shown.index("\n") + 1:shown.rindex("\n")]                  # without the markers
        self.assertEqual(results[1]["output_sha256"], hashlib.sha256(inner.encode()).hexdigest())
        self.assertEqual(results[1]["output_length"], len(inner))
        self.assertTrue(verify(log.path)[0])

    @unittest.skipUnless(HAS_SANDBOX, "no operating system sandbox on this machine")
    def test_req21_a_write_the_sandbox_refuses_shows_in_the_log(self):
        log = ActionLog(self.outside / "refused.jsonl")
        model = ScriptedModel([Response([tool_use("a", "bash", command=f"echo x > {self.outside}/escaped.txt")], "tool_use"),
                               Response([text("done")])])
        build_agent(model, self.work, mode="bypass", log=log).run("task")
        result = json.loads(log.path.read_text().splitlines()[1])
        self.assertEqual((result["kind"], result["outcome"]), ("result", "ok"))
        self.assertNotEqual(result["exit"], 0)
        self.assertFalse((self.outside / "escaped.txt").exists())

    def test_req21_long_arguments_are_logged_by_length_and_hash(self):
        log = ActionLog(self.outside / "long.jsonl")
        entry = log.record("decision", "write_file", {"path": "a.txt", "content": "y" * 5000}, effect="allow")
        self.assertEqual(entry["args"]["path"], "a.txt")
        self.assertEqual(entry["args"]["content"]["length"], 5000)
        self.assertEqual(len(entry["args"]["content"]["sha256"]), 64)
        self.assertTrue(verify(log.path)[0])

    def test_req21_the_command_line_checks_a_log(self):
        log, _ = self.run_two_calls()
        self.assertEqual(main(["--verify-log", str(log.path)]), 0)
        log.path.write_text(log.path.read_text().replace("sudo ls", "sudo lz"))
        self.assertEqual(main(["--verify-log", str(log.path)]), 1)


if __name__ == "__main__":
    unittest.main()
