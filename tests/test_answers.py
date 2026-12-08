"""Every shell command is asked about, and the answer can be kept for exactly that line in that project."""
import io
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest import mock

from h2609 import cli, question
from h2609.acp import Session
from h2609.answers import Answers, project_of
from h2609.cli import build_agent, build_policy
from h2609.policy import DEFAULT_POLICY, PolicyError, load_rules
from h2609.provider import Response, ScriptedModel, text, tool_use
from h2609.sandbox import Sandbox, platform_sandbox
from tests.test_acp import Workdir as Editor
from tests.test_faults import ROOT

HARMLESS = ("ls", "pwd", "echo hi", "git status", "cat a.txt", "pytest -q", "python3 -m unittest", "cd .", "", "# note", "CI=1 ls")


class Kept(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        root = pathlib.Path(directory.name).resolve()
        self.own, self.work, self.other = (root / name for name in ("home/.config/h2609", "home/work", "home/other"))
        for place in (self.own, self.work, self.other):
            place.mkdir(parents=True)
        patch = mock.patch.dict(os.environ, HOME=str(root / "home"))
        patch.start()
        self.addCleanup(patch.stop)
        self.asked = []

    def policy(self, *answers, mode="default", work=None, sandboxed=True):
        left = list(answers)

        def ask(tool, args):
            self.asked.append(args.get("command"))
            return left.pop(0) if left else "no"
        return build_policy(work or self.work, mode, self.own, ask=ask, sandboxed=sandboxed)

    def effect(self, command, tool="bash", **options):
        return self.policy(**options).decide(tool, {"command": command}).effect


class Asking(Kept):
    def test_req18_every_command_is_asked_about(self):
        for sandboxed in (True, False):
            for command in HARMLESS:
                with self.subTest(command, sandboxed=sandboxed):
                    self.assertEqual(self.effect(command, sandboxed=sandboxed), "ask")

    def test_req18_common_commands_run_unasked_only_if_the_user_says_so(self):
        (self.own / "policy.toml").write_text("common_commands = true\n")
        self.assertEqual(self.effect("ls"), "allow")
        self.assertEqual(self.effect("pytest -q"), "allow")
        self.assertEqual(self.effect("pytest -q", sandboxed=False), "ask")
        (self.own / "policy.toml").write_text("common_commands = false\n")
        self.assertEqual(self.effect("ls"), "ask")
        (self.own / "policy.toml").write_text('common_commands = "yes"\n')
        with self.assertRaisesRegex(PolicyError, "common_commands must be true or false"):
            self.policy()

    def test_req18_plan_mode_reads_with_commands_only_in_the_sandbox(self):
        self.assertEqual(self.effect("ls", mode="plan"), "allow")
        self.assertEqual(self.effect("ls", mode="plan", sandboxed=False), "deny")
        self.assertEqual(self.effect("pytest -q", mode="plan"), "deny")


    def test_req18_every_built_in_rule_that_allows_a_command_is_off_by_default(self):
        self.assertEqual([r.id for r in load_rules(DEFAULT_POLICY) if r.effect == "allow" and r.tool in ("bash", "*") and not r.common], [])

    def test_req22_a_rule_that_denies_cannot_be_marked_common(self):
        for line in ("floor = true", 'effect = "deny"', 'effect = "ask"'):
            (self.own / "policy.toml").write_text(
                f'[[rule]]\nid = "r"\ntool = "bash"\n{line}\ncommon = true\ncommand = "^make"\nmatch = ["make"]\nno_match = ["ls"]\n')
            with self.assertRaisesRegex(PolicyError, "common needs an allow rule"):
                self.policy()


    def test_req22_a_rule_for_a_directory_the_user_cannot_enter_does_not_stop_the_start(self):
        locked = self.work.parent / "locked"
        (locked / "a" / "b").mkdir(parents=True)
        (self.own / "policy.toml").write_text(
            f'[[rule]]\nid = "r"\ntool = "read_file"\npath = "{locked}/a/b/**"\nmatch = ["{locked}/a/b/c"]\nno_match = ["/x"]\n')
        locked.chmod(0)
        self.addCleanup(locked.chmod, 0o700)
        self.assertEqual(self.policy().decide("read_file", {"path": str(locked / "a" / "b" / "c")}).rule, "r")


class Keeping(Kept):
    def test_req19_an_answer_is_for_exactly_one_line_in_one_project(self):
        odd = "echo $(date) > 'a\nb'; pytest -q"
        for command in ("pytest -q", odd):
            self.assertTrue(self.policy("project").check("bash", {"command": command}).allowed)
            self.assertEqual(self.effect(command), "allow")   # a new policy, as in the next run
            for close in (command + " ", " " + command, command + "\n", command + "; ls", command.replace("q", "x"), command.upper()):
                self.assertEqual(self.effect(close), "ask", close)
            self.assertEqual(self.effect(command, work=self.other), "ask")

    def test_req19_never_is_kept_too(self):
        (self.own / "policy.toml").write_text("common_commands = true\n")
        policy = self.policy("never")
        self.assertEqual(self.effect("make"), "ask")
        self.assertFalse(policy.check("bash", {"command": "make"}).allowed)
        self.assertFalse(policy.check("bash", {"command": "make"}).allowed)
        self.assertEqual(self.asked, ["make"])   # once
        self.assertEqual(self.effect("make"), "deny")
        self.assertEqual(self.effect("make", mode="plan"), "deny")
        Answers(self.own).keep(str(self.work), "ls", "never", True)
        self.assertEqual(self.effect("ls"), "deny")   # before a rule that allows
        self.assertEqual(self.effect("ls", sandboxed=False), "deny")

    def test_req20_an_answer_given_with_the_sandbox_does_not_count_without_it(self):
        self.policy("project").check("bash", {"command": "make"})
        self.assertEqual(self.effect("make", sandboxed=False), "ask")
        self.policy("project", sandboxed=False).check("bash", {"command": "make"})
        self.assertEqual(self.effect("make", sandboxed=False), "allow")
        self.assertEqual(self.effect("make"), "allow")
        self.assertEqual(len(Answers(self.own).entries()), 1)

    def test_req23_a_kept_yes_lifts_no_floor_no_rule_that_denies_and_not_plan_mode(self):
        for command in ("sudo ls", "make", "make x $(y)"):
            Answers(self.own).keep(str(self.work), command, "always", False)
        self.assertEqual(self.effect("sudo ls"), "deny")
        self.assertEqual(self.effect("make x $(y)"), "allow")
        self.assertEqual(self.effect("make", mode="plan"), "deny")
        self.assertEqual(self.effect("make x $(y)", mode="plan"), "deny")
        (self.own / "policy.toml").write_text('[[rule]]\nid = "no"\ntool = "bash"\ncommand = "^make"\nmatch = ["make"]\nno_match = ["ls"]\n')
        self.assertEqual(self.effect("make"), "deny")
        self.assertEqual(self.effect("make x $(y)"), "deny")

    def test_req19_only_commands_are_kept(self):
        for answer in ("project", "never"):
            self.assertFalse(self.policy(answer).check("write_file", {"path": "a", "content": "b"}).allowed)
        self.assertEqual(self.policy("project").decide("write_file", {"path": "a"}).effect, "ask")
        self.assertEqual(Answers(self.own).entries(), [])

    def test_req19_an_answer_that_cannot_be_kept_counts_for_the_session(self):
        policy = self.policy("project")
        with mock.patch.object(Answers, "_write", side_effect=OSError("disk full")), mock.patch("sys.stderr", io.StringIO()) as shown:
            self.assertTrue(policy.check("bash", {"command": "make"}).allowed)
        self.assertIn("for this session only", shown.getvalue())
        self.assertEqual(policy.decide("bash", {"command": "make"}).effect, "allow")
        self.assertEqual(self.effect("make"), "ask")

    def test_req19_answers_given_at_the_same_time_are_all_kept(self):
        threads = [threading.Thread(target=Answers(self.own).keep, args=(str(self.work), f"c{n}", "always", True)) for n in range(20)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        entries = Answers(self.own).entries()
        self.assertEqual((len(entries), len({e["id"] for e in entries})), (20, 20))
        self.assertEqual(Answers(self.own).path.stat().st_mode & 0o777, 0o600)

    def test_req19_the_model_cannot_change_the_answers(self):
        path = Answers(self.own).path
        Answers(self.own).keep(str(self.work), "ls", "never", True)
        before = path.read_bytes()
        for mode in ("default", "bypass"):
            for tool in ("write_file", "search_replace"):
                self.assertTrue(self.policy(mode=mode).decide(tool, {"path": str(path)}).rule.startswith("floor-own-policy-files"))
        for sandboxed in (True, False) if platform_sandbox() else (False,):
            with self.assertRaises(PermissionError):
                Sandbox(self.work, self.work.parent / "tmp", enabled=sandboxed).check_read(path)
        if platform_sandbox():
            done = Sandbox(self.work, self.work.parent / "tmp").run(f"echo x >> '{path}' || rm '{path}' || mv '{path}' x")
            self.assertNotEqual(done.returncode, 0)
            for name in ("kept.jsonl", "kept.lock"):   # whoever can open the lock can hold it
                done = Sandbox(self.work, self.work.parent / "tmp").run(f"cat '{path.parent / name}'")
                self.assertNotEqual(done.returncode, 0)
                self.assertEqual(done.stdout, "")
        self.assertEqual(path.read_bytes(), before)

    def test_req19_the_directory_is_there_before_a_command_runs(self):
        self.policy()   # bubblewrap hides only what exists when the command starts
        self.assertTrue(Answers(self.own).path.parent.is_dir())

    def test_req19_a_project_is_the_directory_and_not_the_way_to_it(self):
        link = self.work / "link"
        link.symlink_to(self.work)
        policy = self.policy("project", "project", work=link)
        policy.check("bash", {"command": "make"})
        self.assertEqual(self.effect("make"), "allow")
        link.unlink()
        link.symlink_to(self.other)
        policy.check("bash", {"command": "make x"})
        self.assertEqual(self.effect("make x"), "allow")
        self.assertEqual(self.effect("make x", work=self.other), "ask")
        shouted = self.work.with_name("WORK")
        if shouted.exists():   # a file system that ignores letter case
            self.assertEqual(self.effect("make", work=shouted), "allow")

    def test_req19_nothing_in_a_directory_gives_it_the_answers_of_another(self):
        Answers(self.own).keep(project_of(self.other), "make", "always", False)
        Answers(self.own).keep(project_of(self.work), "ls", "never", False)
        for name in ("x", "kept.jsonl", ".git", "a"):
            for target in (f"../other/{name}", "../other", str(self.other / name), str(self.other), name, "/nowhere/at/all"):
                with self.subTest(name=name, target=target):
                    (self.work / name).symlink_to(target)
                    self.assertEqual(project_of(self.work), str(self.work))
                    self.assertEqual(self.effect("make"), "ask")
                    self.assertEqual(self.effect("ls"), "deny")
                    (self.work / name).unlink()

    def test_req20_the_logs_of_other_projects_cannot_be_read(self):
        log = pathlib.Path(os.environ["HOME"]) / ".local" / "state" / "h2609" / "runs" / "other.jsonl"
        log.parent.mkdir(parents=True)
        log.write_text("deploy --token MADEUP")
        if platform_sandbox():
            box = Sandbox(self.work, self.work.parent / "tmp")
            self.assertEqual(box.run(f"cat '{log}'").stdout, "")
            inbox = self.own / "memory-inbox.jsonl"
            inbox.write_text("a fact from another project")
            self.assertEqual(box.run(f"cat '{inbox}'").stdout, "")
            self.assertRaises(PermissionError, box.check_read, inbox)
            model = ScriptedModel([Response([tool_use("a", "read_file", path=str(log))], "tool_use"), Response([text("done")])])
            build_agent(model, self.work, user_dir=self.own).run("task")
            shown = json.dumps(model.requests[1]["messages"][-1])
            self.assertNotIn("MADEUP", shown)
            self.assertIn("credential directory", shown)

    def test_req20_the_file_tools_open_no_credentials_without_the_sandbox_either(self):
        secret = pathlib.Path(os.environ["HOME"]) / ".aws" / "credentials"
        secret.parent.mkdir()
        secret.write_text("MADEUP")
        for mode in ("plan", "default", "bypass"):
            with self.subTest(mode=mode):
                calls = [tool_use("a", "read_file", path=str(secret)), tool_use("b", "write_file", path=str(secret), content="x"),
                         tool_use("c", "search_replace", path=str(secret), search="MADEUP", replace="x")]
                model = ScriptedModel([Response(calls, "tool_use"), Response([text("done")])])
                build_agent(model, self.work, user_dir=self.own, mode=mode, sandbox=False, ask=lambda *_: "yes").run("task")
                self.assertNotIn("MADEUP", json.dumps(model.requests[1]["messages"][-1]))
                self.assertEqual(secret.read_text(), "MADEUP")

    def test_req27_the_other_files_of_a_skill_of_the_user_can_be_read_and_not_changed(self):
        file = self.own / "skills" / "s" / "more.md"
        file.parent.mkdir(parents=True)
        (file.parent / "SKILL.md").write_text("---\nname: s\ndescription: d\n---\nSee more.md.\n")
        file.write_text("the details")
        calls = [tool_use("a", "read_file", path=str(file)), tool_use("b", "write_file", path=str(file), content="x"),
                 tool_use("c", "search_replace", path=str(file), search="the", replace="x")]
        model = ScriptedModel([Response(calls, "tool_use"), Response([text("done")])])
        build_agent(model, self.work, user_dir=self.own, mode="bypass", sandbox=False).run("task")
        self.assertIn("the details", json.dumps(model.requests[1]["messages"][-1]))
        self.assertEqual(file.read_text(), "the details")

    def test_req21_a_kept_answer_is_named_as_what_decided(self):
        for command in ("cd .", "# note", "", "make"):
            number = Answers(self.own).keep(str(self.work), command, "always", True)["id"]
            self.assertEqual(self.policy().decide("bash", {"command": command}).rule, f"kept-{number}")

    def test_req19_the_number_of_a_deleted_answer_is_not_used_again(self):
        answers = Answers(self.own)
        first = answers.keep(str(self.work), "a", "always", True)["id"]
        answers.forget(first)
        self.assertGreater(answers.keep(str(self.work), "b", "always", True)["id"], first)


class Reviewing(Kept):
    def cli(self, *flags):
        return subprocess.run([sys.executable, "-m", "h2609.cli", *flags], cwd=self.work, capture_output=True, text=True,
                              stdin=subprocess.DEVNULL, env={**os.environ, "PYTHONPATH": str(ROOT)})

    def test_req19_answers_can_be_listed_and_deleted(self):
        Answers(self.own).keep(str(self.work), "make\x1b[2K\nx", "always", True)
        Answers(self.own).keep(str(self.work), "ls", "never", False)
        listed = self.cli("--answers-list").stdout.splitlines()
        self.assertEqual(listed, [f'1\talways\tsandbox\t{self.work}\t"make\\u001b[2K\\nx"', f'2\tnever\tno sandbox\t{self.work}\t"ls"'])
        self.assertEqual(self.cli("--answers-forget", "2").stdout, 'forgotten: "ls"\n')
        self.assertEqual(self.effect("ls"), "ask")
        self.assertEqual(self.cli("--answers-forget", "2").returncode, 1)
        self.assertEqual(len(self.cli("--answers-list").stdout.splitlines()), 1)

    def test_req21_a_log_that_cannot_be_read_is_not_called_broken(self):
        done = self.cli("--verify-log", str(self.work / "missing.jsonl"))
        self.assertEqual((done.returncode, done.stdout), (2, ""))
        self.assertIn("the log cannot be read", done.stderr)
        self.assertNotIn("Traceback", done.stderr)

    def test_req19_a_damaged_file_stops_the_start(self):
        Answers(self.own).path.parent.mkdir()
        for damage in (b"x\n", b"[" * 200_000 + b"\n", b"[]\n", b"{}\n", b"\xff\n", b'{"id": 1, "project": "p", "command": "c", "answer": "yes", "sandbox": true}\n'):
            Answers(self.own).path.write_bytes(damage)
            for done in (self.cli("--no-sandbox", "task"), self.cli("--answers-list")):
                self.assertIn(done.returncode, (1, 2))
                self.assertIn("kept.jsonl", done.stderr)
                self.assertNotIn("Traceback", done.stderr)


class Questions(Kept):
    def test_req19_the_question_warns_that_what_the_command_runs_can_change(self):
        for words in ("exactly this command line", "what the command runs", "after that has changed"):
            self.assertIn(words, question.KEPT)

    def test_req19_the_question_offers_to_keep_a_command_and_says_what_that_covers(self):
        for typed, meant in (("p", "project"), ("v", "never"), ("a", "always"), ("y", "yes"), ("", "no"), ("x", "no")):
            with mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)), mock.patch("builtins.input", return_value=typed) as asked, \
                    mock.patch("sys.stderr", io.StringIO()) as shown:
                self.assertEqual(cli.ask_at_terminal("bash", {"command": "make"}, {}), meant)
            self.assertIn(question.KEPT, shown.getvalue())
            self.assertIn("[p]roject", asked.call_args[0][0])
        with mock.patch("sys.stdin", mock.Mock(isatty=lambda: True)), mock.patch("builtins.input", return_value="p") as asked, \
                mock.patch("sys.stderr", io.StringIO()):
            self.assertEqual(cli.ask_at_terminal("mcp__a__b", {}, {}), "no")
        self.assertNotIn("[p]roject", asked.call_args[0][0])

    def test_req19_an_unattended_run_uses_the_kept_answers_and_nothing_else(self):
        Answers(self.own).keep(str(self.work), "echo kept", "always", False)
        model = ScriptedModel([Response([tool_use("a", "bash", command="echo kept"), tool_use("b", "bash", command="echo other")],
                                        "tool_use"), Response([text("done")])])
        build_agent(model, self.work, user_dir=self.own, sandbox=False).run("task")
        kept, other = (block["content"] for block in model.requests[1]["messages"][-1]["content"])
        self.assertIn("exit=0", kept)
        self.assertIn("nobody can be asked", other)


class InTheEditor(Editor):
    def test_req19_the_editor_offers_to_keep_a_command_and_nothing_else(self):
        seen = []

        def choose(client, request):
            seen.append(request)
            return {"outcome": "selected", "optionId": "never"}
        script = [Response([tool_use("a", "bash", command="touch x"), tool_use("b", "write_file", path="y", content="z")], "tool_use"),
                  Response([text("done")])]
        client, _ = self.local(script, on_permission=choose)
        _, session = client.open(self.dir)
        client.prompt(session, "go")
        kinds = [[option["kind"] for option in one["options"]] for one in seen]
        self.assertEqual(kinds, [["allow_once", "allow_always", "reject_once", "allow_always", "reject_always"],
                                 ["allow_once", "allow_always", "reject_once"]])
        self.assertIn(question.KEPT, json.dumps(seen[0]))
        self.assertFalse((self.dir / "x").exists() or (self.dir / "y").exists())

    def test_req19_each_choice_in_the_editor_reaches_the_policy(self):
        for option in ("yes", "always", "project", "never"):
            self.assertEqual(Session.chosen({"outcome": {"outcome": "selected", "optionId": option}}), option)
        for outcome in ({"outcome": "selected", "optionId": "other"}, {"outcome": "cancelled", "optionId": "project"}, {}):
            self.assertEqual(Session.chosen({"outcome": outcome}), "no")
        self.assertEqual(Session.chosen(None), "no")


if __name__ == "__main__":
    unittest.main()
