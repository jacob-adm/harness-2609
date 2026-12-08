"""What a person meets in ordinary use: answers for the session, ends of a run, memory review, skills as people write them."""
import json
import os
import pathlib
import re
import signal
import socket
import subprocess
import sys
import tempfile
import time
import unittest
from unittest import mock

from h2609 import cli, mcp, question, sandbox
from h2609.actionlog import ActionLog
from h2609.cli import build_agent, build_policy
from h2609.memory import Inbox
from h2609.models import ModelError, check, load_models
from h2609.policy import PolicyError, Rule, Unit, load_rules
from h2609.provider import Response, ScriptedModel, text, tool_use
from h2609.sandbox import Sandbox, platform_sandbox
from h2609.skills import discover, prompt_section, skill_tool
from tests import test_long_sessions
from tests.test_acp import Workdir
from tests.test_faults import DONE, ROOT, CommandLine, FaultyServer, reply
from tests.test_long_sessions import HOT, read, said


def rule(**fields):
    return "[[rule]]\n" + "".join(f"{k} = {json.dumps(v)}\n" for k, v in {"id": "r", "tool": "bash", **fields}.items())


class Session(Workdir):
    def policy(self, body="", mode="default"):
        own = self.dir / "own"
        own.mkdir(exist_ok=True)
        (own / "policy.toml").write_text(body)
        self.asked = []
        return build_policy(self.dir, mode, own, ask=lambda tool, args: self.asked.append(args) or "always")

    def test_req19_a_line_is_allowed_as_a_whole_and_its_parts_are_not(self):
        for line, parts in (("./build && ./deploy", ["./build", "./deploy"]), ("cd sub && rm -r out", ["rm -r out"]),
                            ("X=1 ./gen", ["./gen"]), ("./gen '$HOME'", ["./gen $HOME"])):
            with self.subTest(line=line):
                policy = self.policy()
                self.assertTrue(policy.check("bash", {"command": line}).allowed)
                self.assertEqual(policy.decide("bash", {"command": line}).effect, "allow")
                for part in parts:
                    self.assertEqual(policy.decide("bash", {"command": part}).effect, "ask", part)

    def test_req19_a_rule_that_denies_goes_before_every_answer(self):
        policy = self.policy()
        for tool, args in (("bash", {"command": "./x && ./y"}), ("write_file", {"path": "a.txt"}), ("mcp__s__t", {})):
            with self.subTest(tool=tool):
                self.assertTrue(policy.check(tool, args).allowed)
                self.assertEqual(policy.decide(tool, args).effect, "allow")
                policy.add_session_rule(Rule(id="no", tool=tool, effect="deny"))
                self.assertEqual(policy.decide(tool, args).rule, "no")

    def test_req19_a_rule_that_denies_one_part_goes_before_an_answer_for_the_line(self):
        policy = self.policy()
        policy.check("bash", {"command": "./x && ./y"})
        policy.add_session_rule(Rule(id="yes", tool="bash", effect="allow", command=re.compile("^./y$")))
        policy.add_session_rule(Rule(id="no", tool="bash", effect="deny", command=re.compile("^./y$")))
        self.assertEqual(policy.decide("bash", {"command": "./x && ./y"}).rule, "no")

    def test_req19_a_rule_that_denies_holds_for_a_line_that_cannot_be_read(self):
        line = {"command": "./deploy prod <<EOF\nEOF"}
        for body in (rule(effect="deny"), rule(effect="deny", command="^./deploy", match=["./deploy"], no_match=["ls"])):
            self.assertEqual(self.policy(body).check("bash", line).rule, "r")
        self.assertEqual(self.policy().decide("bash", line).effect, "ask")

    def test_req19_an_answer_for_a_file_does_not_follow_a_link_made_later(self):
        policy = self.policy()
        policy.check("write_file", {"path": "a.txt"})
        (self.dir / "a.txt").unlink()
        (self.dir / "b.txt").write_text("")
        (self.dir / "a.txt").symlink_to(self.dir / "b.txt")
        for name in ("a.txt", "b.txt"):
            self.assertEqual(policy.decide("write_file", {"path": name}).effect, "ask", name)

    def test_req19_the_question_says_what_the_answer_covers(self):
        self.assertEqual([question.scope(t) for t in ("bash", "write_file", "mcp__s__t")],
                         ["this exact command", "this tool on this file", "every call of this tool"])
        client, _ = self.local([Response([tool_use("w", "write_file", path="n.txt", content="x")], "tool_use"), said()],
                               on_permission=lambda c, r: {"outcome": "selected", "optionId": "no"})
        _, session = client.open(self.dir)
        client.prompt(session, "go")
        self.assertEqual(client.permissions[0]["options"][1]["name"], "Allow this tool on this file for this session")
        with mock.patch("sys.stdin") as terminal, mock.patch("builtins.input", return_value="n") as asked, \
                mock.patch("sys.stderr"):
            terminal.isatty.return_value = True
            cli.ask_at_terminal("bash", {"command": "ls"}, {})
        self.assertIn("this exact command", asked.call_args.args[0])

    def test_req22_a_rule_for_the_whole_line_that_would_never_apply_is_refused(self):
        for effect in ("ask", "allow"):
            (self.dir / "p.toml").write_text(rule(effect=effect, raw="x", match=["x"], no_match=["y"]))
            with self.assertRaisesRegex(PolicyError, "raw"):
                load_rules(self.dir / "p.toml")

    def test_req22_a_path_rule_holds_as_written_and_where_its_link_leads(self):
        (self.dir / "real").mkdir()
        (self.dir / "link").symlink_to(self.dir / "real")
        made = Rule(id="r", path=f"{self.dir}/link/*")
        for place in ("link", "real"):
            self.assertTrue(made.matches("write_file", Unit(path=f"{self.dir}/{place}/x")), place)


class Ends(CommandLine):
    def start(self, *flags, script, before=()):
        server = FaultyServer(script)
        self.addCleanup(server.close)
        self.run_cli("--help", server=server)
        process = subprocess.Popen([*before, sys.executable, "-m", "h2609.cli", "--no-sandbox", "--mode", "bypass",
                                    "--model", "m", *flags], cwd=self.work, text=True,
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                                   env={**os.environ, "HOME": str(self.home), "PYTHONPATH": str(ROOT)})
        self.addCleanup(process.kill)
        return process

    def wait_for(self, name):
        for _ in range(400):
            if (self.work / name).exists():
                return
            time.sleep(0.05)
        self.fail(f"{name} never appeared")

    def test_req21_a_hangup_ends_a_run_and_not_one_under_nohup(self):
        for before, code in (((), 130), (("nohup",), 0)):
            with self.subTest(before=before):
                (self.work / "on").unlink(missing_ok=True)
                process = self.start("task", script=[reply(command="touch on; sleep 1"), DONE], before=before)
                self.wait_for("on")
                process.send_signal(signal.SIGHUP)
                _, errors = process.communicate(timeout=20)
                self.assertEqual(process.returncode, code, errors)
                self.assertIn("[action log: ", errors)

    def test_req20_a_command_does_not_outlive_an_editor_server_that_is_stopped(self):
        for stop in ("signal", "input"):
            with self.subTest(stop=stop):
                for name in ("on", "late"):
                    (self.work / name).unlink(missing_ok=True)
                process = self.start("--acp", script=[reply(command="touch on; sleep 9; touch late"), DONE])

                def send(number, method, **params):
                    process.stdin.write(json.dumps({"jsonrpc": "2.0", "id": number, "method": method, "params": params}) + "\n")
                    process.stdin.flush()
                send(1, "initialize", protocolVersion=1)
                process.stdout.readline()
                send(2, "session/new", cwd=str(self.work))
                session = json.loads(process.stdout.readline())["result"]["sessionId"]
                send(3, "session/prompt", sessionId=session, prompt=[{"type": "text", "text": "go"}])
                self.wait_for("on")
                began = time.monotonic()
                if stop == "signal":
                    process.send_signal(signal.SIGTERM)
                else:
                    process.stdin.close()
                process.wait(20)
                process.stdout.close()
                process.stderr.close()
                if stop == "signal":
                    process.stdin.close()
                time.sleep(max(0, 10 - (time.monotonic() - began)))
                self.assertFalse((self.work / "late").exists())

    def test_req28_a_server_that_is_starting_is_stopped_with_the_harness(self):
        source = "import os, pathlib, sys, time; pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); time.sleep(60)"
        process = self.start("task", script=[DONE])
        process.kill()
        process.communicate()
        ready = ("import os, pathlib, runpy, sys; pathlib.Path(sys.argv[1]).write_text(str(os.getpid())); "
                 "import atexit, time; atexit.register(time.sleep, 60); "   # it does not end by itself when its input closes
                 "sys.argv = [sys.argv[2], '1']; runpy.run_path(sys.argv[0], run_name='__main__')")
        (self.home / ".config" / "h2609" / "mcp.json").write_text(json.dumps({"servers": {
            "first": {"command": [sys.executable, "-c", ready, str(self.work / "first"), str(ROOT / "tests" / "mcp_test_server.py")]},
            "s": {"command": [sys.executable, "-c", source, str(self.work / "pid")]}}}))
        process = self.start("task", script=[DONE])
        self.wait_for("pid")
        time.sleep(0.2)
        process.send_signal(signal.SIGTERM)
        _, errors = process.communicate(timeout=20)
        self.assertNotIn("Traceback", errors)
        self.assertEqual(process.returncode, 130)
        for name in ("first", "pid"):
            with self.assertRaises(ProcessLookupError, msg=name):
                os.kill(int((self.work / name).read_text()), 0)

    def test_req28_servers_are_closed_after_a_run_and_when_they_fail(self):
        started = []
        real = mcp.Server

        def server(*args, **options):
            started.append(real(*args, **options))
            return started[-1]
        source = ("import json, sys\nfor line in sys.stdin:\n    m = json.loads(line)\n    if 'id' in m:\n"
                  "        r = {'protocolVersion': '2025-06-18'} if m['method'] == 'initialize' else {'tools': [5]}\n"
                  "        print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}), flush=True)\n")
        (self.work / "mcp.json").write_text(json.dumps({"servers": {"s": {"command": [sys.executable, "-c", source]}}}))
        warnings = []
        with mock.patch.object(mcp, "Server", server):
            self.assertEqual(mcp.connect(self.work / "mcp.json", warnings.append), ([], {}))
        self.assertEqual(len(warnings), 1)
        self.assertIsNotNone(started[0].process.poll())
        fake = mock.Mock(instructions="")
        with mock.patch.dict(os.environ, {"HOME": str(self.home)}), mock.patch("signal.signal"), \
                mock.patch.object(cli, "make_model", return_value=ScriptedModel([said()])), \
                mock.patch.object(mcp, "connect", return_value=([fake], {})), mock.patch("sys.stderr"), mock.patch("sys.stdout"):
            self.assertEqual(cli.main(["--no-sandbox", "task"]), 0)
        fake.close.assert_called_once()

    def test_req31_no_answer_to_whether_to_go_on_is_a_no(self):
        with mock.patch("builtins.input", side_effect=EOFError), mock.patch("sys.stderr"):
            self.assertFalse(cli.ask_to_continue())


class Cancelled(Workdir):
    def test_req25_either_sign_of_a_cancellation_is_enough(self):
        same = [Response([tool_use(f"r{i}", "read_file", path="a.txt")], "tool_use") for i in range(3)]

        def notified(client, request):
            client.send({"method": "session/cancel", "params": {"sessionId": request["sessionId"]}})
            return {"outcome": "selected", "optionId": "no"}
        for sign in (notified, lambda client, request: {"outcome": "cancelled"}):
            client, _ = self.local(same, on_permission=sign)
            _, session = client.open(self.dir)
            self.assertEqual(client.prompt(session, "go")["result"], {"stopReason": "cancelled"})


class Facts(CommandLine):
    def setUp(self):
        super().setUp()
        (self.work / ".git").mkdir()
        self.inbox = Inbox(self.home / ".config" / "h2609")

    def test_req12_a_fact_goes_into_its_own_section(self):
        target = self.work / "AGENTS.md"
        target.write_text("# P\n\n## Remembered facts\n\n- old\n\n## Release steps\n\n1. tag\n")
        self.inbox.accept(self.inbox.propose("new", self.work)["id"])
        self.assertEqual(target.read_text(), "# P\n\n## Remembered facts\n\n- old\n- new\n\n## Release steps\n\n1. tag\n")

    def test_req12_an_empty_section_and_a_heading_only_mentioned(self):
        target = self.work / "AGENTS.md"
        code = "```sh\n# build first\n## Remembered facts\nmake\n```\n"
        for before, after in (("## Remembered facts\n\n## Next\n", "## Remembered facts\n\n- new\n\n## Next\n"),
                              ("## Remembered facts\n\n# Next\n", "## Remembered facts\n\n- new\n\n# Next\n"),
                              (f"## Remembered facts\n\n- old\n\n{code}\n## N\n", f"## Remembered facts\n\n- old\n\n{code}- new\n\n## N\n"),
                              (code, f"{code}\n## Remembered facts\n\n- new\n"),
                              ("## Remembered facts  \n\n- old\n", "## Remembered facts  \n\n- old\n- new\n"),
                              ("\ufeff## Remembered facts ##\n\n- old\n", "\ufeff## Remembered facts ##\n\n- old\n- new\n"),
                              ("## Remembered facts\n", "## Remembered facts\n\n- new\n"),
                              ("See ## Remembered facts below.\n", "See ## Remembered facts below.\n\n## Remembered facts\n\n- new\n")):
            target.write_text(before, encoding="utf-8")
            self.inbox.accept(self.inbox.propose("new", self.work)["id"])
            self.assertEqual(target.read_text(encoding="utf-8"), after)

    def test_req12_the_list_shows_hidden_characters(self):
        self.inbox.propose("good\x1b[2K\x1b[1Gbad", self.work)
        shown = self.run_cli("--memory-list").stdout
        self.assertNotIn("\x1b", shown)
        self.assertIn("good\\x1b[2K", shown)
        self.assertIn("good\\x1b[2K", self.run_cli("--memory-reject", "1").stdout)

    def test_req12_a_file_that_cannot_be_used_is_reported(self):
        (self.work / "AGENTS.md").write_bytes(b"\xff")
        self.inbox.propose("one", self.work)
        gone = self.home / "gone"
        gone.mkdir()
        self.inbox.propose("two", gone)
        gone.rmdir()
        done = [self.run_cli("--memory-accept", "1"), self.run_cli("--memory-accept", "2")]
        self.assertEqual(len(self.inbox.entries()), 2, "a fact that was not written was removed")
        for damage in ("not json\n", "[]\n", "{}\n"):
            self.inbox.path.write_text(damage)
            done.append(self.run_cli("--memory-list"))
            self.assertIn("memory-inbox.jsonl", done[-1].stderr)
        for one in done:
            self.assertEqual(one.returncode, 1, one.stderr)
            self.assertNotIn("Traceback", one.stderr)


class SkillFiles(Workdir):
    def skill(self, source):
        place = self.dir / "user" / "skills" / "s"
        place.mkdir(parents=True, exist_ok=True)
        (place / "SKILL.md").write_bytes(source.encode("utf-8"))
        return place, discover(self.dir, self.dir / "user")

    def test_req27_a_description_over_several_lines_and_a_byte_order_mark(self):
        for mark in (">", "|", ">-"):
            _, found = self.skill(f"\ufeff---\nname: s\ndescription: {mark}\n  Makes a release\n  of the project.\nother: x\n---\nBODY")
            self.assertIn("- s: Makes a release of the project.\n", prompt_section(found))
            self.assertNotIn("name: s", skill_tool(found).run(name="s"))
        _, found = self.skill("---\nname: s\ndescription: >\n  Makes a release\n\n  of the project.\n---\nBODY")
        self.assertIn("- s: Makes a release of the project.\n", prompt_section(found))

    def test_req27_a_loaded_skill_says_where_its_files_are(self):
        place, found = self.skill("---\nname: s\ndescription: d\n---\nRun scripts/go.py")
        self.assertIn(str(place.resolve()), skill_tool(found).run(name="s"))


class ModelData(Workdir):
    def test_req03_fields_of_the_wrong_kind_are_refused(self):
        good = {"provider": "anthropic", "context_window": 9000, "max_tokens": 10}
        for key in ("api_key_env", "effort", "provider"):
            with self.assertRaisesRegex(ModelError, key):
                check({**good, key: 5}, "m")
        check({**good, "api_key_env": None, "effort": None}, "m")
        with self.assertRaisesRegex(ModelError, "provider"):
            check({**good, "provider": None}, "m")
        (self.dir / "models.json").write_text('{"default": ["m"]}')
        with self.assertRaisesRegex(ModelError, "default"):
            load_models(self.dir / "models.json")

    def test_req03_an_entry_needs_no_prices_and_no_effort(self):
        try:
            from h2609.anthropic_provider import AnthropicModel
        except ImportError:
            self.skipTest("the vendor's library is not installed")
        model = AnthropicModel.__new__(AnthropicModel)
        model.model_id, model.info = "m", {"max_tokens": 10}
        model.client = mock.Mock()
        usage = mock.Mock(input_tokens=5, output_tokens=5, cache_creation_input_tokens=0, cache_read_input_tokens=0)
        model.client.messages.create.return_value = mock.Mock(usage=usage, stop_reason="end_turn",
                                                              to_dict=lambda: {"content": [text("x")]})
        self.assertEqual(model.complete("", [], []).cost, 0)
        self.assertNotIn("output_config", model.client.messages.create.call_args.kwargs)


class Kept(unittest.TestCase):
    setUp, agent = test_long_sessions.LongSessions.setUp, test_long_sessions.LongSessions.agent

    def test_req31_a_summary_counts_towards_the_cost_whether_it_is_used_or_not(self):
        for stop in ("end_turn", "max_tokens"):
            agent, _ = self.agent(read(1), read(2), read(3, **HOT), Response([text("S")], stop, cost=2.0), said())
            self.assertEqual(agent.run("task").cost, 2.0)

    def test_req21_half_a_character_is_in_the_log(self):
        log = ActionLog(self.dir / "run.jsonl")
        log.record("decision", "t", {"x": "\ud800" * 3000})
        self.assertEqual(json.loads(log.path.read_text())["args"]["x"]["length"], 3000)

    @unittest.skipIf(os.geteuid() == 0, "root can read every file")
    def test_req09_a_context_file_that_cannot_be_opened_is_named(self):
        (self.dir / "AGENTS.md").write_text("x")
        (self.dir / "AGENTS.md").chmod(0)
        self.assertIn("cannot be read", build_agent(ScriptedModel([]), self.dir, sandbox=False).system)


@unittest.skipUnless(platform_sandbox() and not sandbox.problem(pathlib.Path.cwd()), "no sandbox here")
class LocalSockets(unittest.TestCase):
    def test_req20_without_the_network_a_local_service_cannot_be_reached(self):
        with tempfile.TemporaryDirectory(dir="/tmp") as outside, tempfile.TemporaryDirectory() as work, \
                tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX) as service:
            path = str(pathlib.Path(outside).resolve() / "s")
            service.bind(path)
            service.listen()
            command = f"{sys.executable} -c \"import socket; socket.socket(socket.AF_UNIX).connect('{path}')\""
            box = Sandbox(pathlib.Path(work), pathlib.Path(tmp))
            self.assertEqual(box.run(command, network=True).returncode, 0)
            self.assertNotEqual(box.run(command, network=False).returncode, 0)


if __name__ == "__main__":
    unittest.main()
