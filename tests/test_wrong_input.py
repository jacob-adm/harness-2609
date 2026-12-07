"""Wrong calls, wrong files and bad moments: the run goes on or ends with a reason, and nothing is lost."""
import json
import os
import pathlib
import queue
import signal
import subprocess
import sys
import tempfile
import threading
import unittest
import unittest.mock

from h2609 import mcp
from h2609.actionlog import ActionLog, verify
from h2609.cli import build_agent, build_policy
from h2609.policy import PolicyError, load_rules
from h2609.provider import MalformedResponse, Response, ScriptedModel, text, tool_use
from tests.test_acp import Client, Workdir
from tests.test_faults import DONE, ROOT, CommandLine, FaultyServer, reply
from tests import test_long_sessions
from tests.test_long_sessions import HOT, read, said

RULE = '[[rule]]\nid = "r"\ntool = "bash"\neffect = "deny"\ncommand = "^x$"\nmatch = ["x"]\nno_match = ["y"]\n'


def calls(*blocks):
    return Response(list(blocks), "tool_use")


class Calls(Workdir):
    def test_req31_a_wrong_path_is_answered_and_three_stop_the_run(self):
        for path in (["a.txt", "b.txt"], 5, {"a": 1}):
            with self.subTest(path=path):
                model = ScriptedModel([calls(tool_use(f"c{n}", "read_file", path=path, offset=n)) for n in range(3)])
                result = build_agent(model, self.dir, sandbox=False).run("task")
                self.assertEqual((result.status, result.reason), ("stopped", "3 consecutive malformed responses"))

    def test_req10_a_path_or_a_context_file_that_cannot_be_read_does_not_end_the_run(self):
        (self.dir / "pkg").mkdir()
        (self.dir / "pkg" / "AGENTS.md").write_bytes(b"RULE \xff\xfe END")
        (self.dir / "pkg" / "b.txt").write_text("beta")
        model = ScriptedModel([calls(tool_use("a", "read_file", path="a\0b")),
                               calls(tool_use("b", "read_file", path="pkg/b.txt")), said()])
        self.assertEqual(build_agent(model, self.dir, sandbox=False).run("task").status, "answered")
        self.assertIn("beta", model.requests[-1]["messages"][-1]["content"][0]["content"])
        self.assertIn("RULE", model.requests[-1]["messages"][-1]["content"][1]["text"])

    def test_req10_a_directory_that_cannot_be_opened_does_not_end_the_run(self):
        closed = self.dir / "closed"
        closed.mkdir()
        closed.chmod(0)
        self.addCleanup(closed.chmod, 0o755)
        model = ScriptedModel([calls(tool_use("a", "read_file", path="closed/b.txt")), said()])
        self.assertEqual(build_agent(model, self.dir, sandbox=False).run("task").status, "answered")

    def test_req09_a_first_context_file_that_is_not_utf8_does_not_stop_the_start(self):
        (self.dir / "AGENTS.md").write_bytes(b"RULE \xff")
        self.assertIn("RULE", build_agent(ScriptedModel([]), self.dir, sandbox=False).system)

    def test_req25_a_call_without_its_result_is_not_sent_with_the_next_prompt(self):
        agent = build_agent(ScriptedModel([Response([text("no"), tool_use("a", "bash", command="ls")], "refusal"), said()]),
                            self.dir, sandbox=False)
        self.assertEqual(agent.run("one").status, "refused")
        self.assertEqual(agent.run("two", keep=True).status, "answered")
        self.assertNotIn("tool_use", json.dumps(agent.model.requests[-1]["messages"]))

    def test_req21_text_that_is_not_valid_unicode_is_logged_and_passed_on(self):
        log = ActionLog(self.dir / "run.jsonl")
        tool = mcp.Tool("odd", "", {}, [], lambda **a: "before \ud800 after", input_schema={"type": "object"})
        agent = build_agent(ScriptedModel([calls(tool_use("a", "odd", x="\ud800" * 3000)), said()]), self.dir,
                            sandbox=False, log=log, mode="bypass", external={"odd": tool})
        self.assertEqual(agent.run("task").status, "answered")
        json.dumps(agent.messages[-2], ensure_ascii=False).encode("utf-8")
        self.assertTrue(verify(log.path)[0])
        self.assertEqual([json.loads(e).get("outcome") for e in log.path.read_text().splitlines()], [None, "ok"])

    def test_req21_long_text_inside_nested_arguments_is_shortened_too(self):
        log = ActionLog(self.dir / "run.jsonl")
        log.record("decision", "t", {"o": {"x": "S" * 5000, "l": ["T" * 5000, 1]}})
        self.assertLess(len(log.path.read_text()), 1500)
        self.assertEqual(json.loads(log.path.read_text())["args"]["o"]["x"]["length"], 5000)


class ForThisSession(Workdir):
    def policy(self, *answers, **options):
        asked, left = [], list(answers)
        return asked, build_policy(self.dir, ask=lambda tool, args: asked.append(args) or left.pop(0), **options)

    def test_req19_for_this_session_covers_every_call_of_one_server_tool(self):
        asked, policy = self.policy("always", "no")
        for n in range(3):
            self.assertTrue(policy.check("mcp__s__t", {"n": n}).allowed)
        self.assertFalse(policy.check("mcp__s__other", {}).allowed)
        self.assertEqual(len(asked), 2)

    def test_req19_for_this_session_covers_an_unreadable_command_and_nothing_inside_it(self):
        line = "cat > notes.md <<EOF\npython3 deploy.py\nEOF"
        asked, policy = self.policy("always")
        for _ in range(2):
            self.assertTrue(policy.check("bash", {"command": line}).allowed)
        self.assertEqual(len(asked), 1)
        for other in ("python3 deploy.py", line + "\npython3 deploy.py", line + "\n", "cat > notes.md <<EOF"):
            self.assertEqual(policy.decide("bash", {"command": other}).effect, "ask", other)

    def test_req19_for_this_session_holds_where_a_rule_asks(self):
        own = self.dir / "own"
        own.mkdir()
        (own / "policy.toml").write_text(RULE.replace('"deny"', '"ask"'))
        asked, policy = self.policy("always", user_dir=own)
        for _ in range(2):
            self.assertTrue(policy.check("bash", {"command": "x"}).allowed)
        self.assertEqual(len(asked), 1)

    def test_req19_a_rule_against_the_whole_line_holds_for_an_unreadable_one(self):
        own = self.dir / "own"
        own.mkdir()
        (own / "policy.toml").write_text('[[rule]]\nid = "r"\ntool = "bash"\neffect = "deny"\nraw = "deploy"\n'
                                         'match = ["deploy"]\nno_match = ["y"]\n')
        _, policy = self.policy(user_dir=own)
        self.assertEqual(policy.check("bash", {"command": "cat <<EOF\ndeploy\nEOF"}).rule, "r")


class Files(CommandLine):
    def refused(self, name, body, reason):
        own = self.home / ".config" / "h2609"
        server = FaultyServer([DONE])
        self.addCleanup(server.close)
        self.run_cli("--help", server=server)
        (own / name).write_text(body)
        done = self.run_cli("--model", "m")
        (own / name).unlink()
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertIn(name, done.stderr)
        self.assertIn(reason, done.stderr)
        self.assertEqual(server.requests, [])

    def test_req22_a_wrong_policy_file_is_refused_with_the_reason(self):
        for body, reason in (
                (RULE.replace("[[rule]]", "[rule]"), "[[rule]]"), (RULE.replace("[[rule]]", "[[rules]]"), "rules"),
                (RULE.replace('tool = "bash"', 'tool = "bsh"'), "bsh"), (RULE.replace('command = "^x$"', "command = 5"), "command"),
                (RULE.replace('match = ["x"]', 'match = "x"', 1), "match"), (RULE.replace('"deny"', '["deny"]'), "effect"),
                (RULE + "floor = 1\n", "floor"), (RULE.replace('id = "r"', "id = 5"), "id"), (RULE + RULE, "more than once")):
            with self.subTest(body=body):
                self.refused("policy.toml", body, reason)

    def test_req03_wrong_model_data_is_refused_with_the_reason(self):
        good = {"provider": "openai-compatible", "base_url": "http://localhost:1/v1", "context_window": 9000, "max_tokens": 10}
        for body, reason in (([], "models"), ({"models": []}, "models"), ({"models": {"m": []}}, "m"),
                             *(({"models": {"m": {**good, key: value}}}, key) for key, value in (
                                 ("base_url", None), ("base_url", "localhost"), ("context_window", "9000"),
                                 ("max_tokens", 0), ("input_per_mtok", "1"), ("compaction_buffer", "1")))):
            with self.subTest(body=body):
                self.refused("models.json", json.dumps(body), reason)

    def test_req28_a_wrong_server_list_is_refused_and_a_wrong_entry_left_out(self):
        for body in ([], {"servers": []}):
            with self.subTest(body=body):
                self.refused("mcp.json", json.dumps(body), "servers")
        for entry in ([], {}, {"command": "python3 x.py"}, {"command": []}, {"command": ["cat"], "env": {"A": 1}},
                      {"command": ["cat"], "timeout": "5"}):
            with self.subTest(entry=entry):
                warnings = []
                (self.work / "mcp.json").write_text(json.dumps({"servers": {"s": entry}}))
                self.assertEqual(mcp.connect(self.work / "mcp.json", warnings.append), ([], {}))
                self.assertEqual(len(warnings), 1)

    def test_req23_the_floor_holds_where_home_or_ssh_is_a_link(self):
        real, link = self.home, self.home.parent / "link"
        link.symlink_to(real)
        (real / "dotfiles").mkdir()
        (real / ".ssh").symlink_to(real / "dotfiles")
        with unittest.mock.patch.dict(os.environ, {"HOME": str(link)}):
            policy = build_policy(self.work, "bypass", link / ".config" / "h2609")
            for path in ("~/.ssh/config", str(real / ".ssh" / "config"), str(real / "dotfiles" / "config"),
                         "~/.config/h2609/policy.toml"):
                self.assertEqual(policy.decide("write_file", {"path": path}).effect, "deny", path)
            self.assertTrue(policy.decide("write_file", {"path": "~/notes.txt"}).allowed)

    def test_req22_the_message_names_the_file_that_is_wrong(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = pathlib.Path(tmp) / "mine.toml"
            path.write_bytes(b"\xff")
            with self.assertRaisesRegex(PolicyError, "mine.toml"):
                load_rules(path)


class Summaries(unittest.TestCase):
    setUp, agent = test_long_sessions.LongSessions.setUp, test_long_sessions.LongSessions.agent

    def test_req14_a_summary_that_is_empty_cut_off_or_refused_replaces_nothing(self):
        for bad in (Response([], "end_turn"), Response([text("half a")], "max_tokens"),
                    Response([text("I cannot help")], "refusal"), MalformedResponse("no")):
            with self.subTest(summary=bad):
                agent, model = self.agent(read(1), read(2), read(3, **HOT), bad, said())
                self.assertEqual(agent.run("task").status, "answered")
                self.assertEqual(agent.compaction.count, 0)
                self.assertEqual(len(model.requests[-1]["messages"]), 7)


class Editor(Workdir):
    def test_req25_cancelling_the_question_whether_to_go_on_is_a_cancellation(self):
        same = [calls(tool_use(f"r{i}", "read_file", path="a.txt")) for i in range(3)]

        def cancel(client, request):
            client.send({"method": "session/cancel", "params": {"sessionId": request["sessionId"]}})
            return {"outcome": "cancelled"}
        client, _ = self.local(same, on_permission=cancel)
        _, session = client.open(self.dir)
        self.assertEqual(client.prompt(session, "go")["result"], {"stopReason": "cancelled"})

    def test_req31_the_cost_cap_counts_for_each_prompt(self):
        agent = build_agent(ScriptedModel([said(cost=5.1), said(cost=1.0)]), self.dir, sandbox=False)
        self.assertEqual(agent.run("one").cost, 5.1)
        second = agent.run("two", keep=True)
        self.assertEqual((second.status, second.cost), ("answered", 1.0))


class TwoSessionsOneServer(unittest.TestCase):
    def test_req28_calls_at_the_same_time_each_get_their_answer(self):
        source = ("import json, sys, threading, time\n"
                  "def serve(m):\n"
                  "    if m['method'] == 'initialize': r = {'protocolVersion': '2025-06-18'}\n"
                  "    else:\n"
                  "        time.sleep(m['params']['arguments']['wait'])\n"
                  "        r = {'content': [{'type': 'text', 'text': str(m['params']['arguments']['wait'])}]}\n"
                  "    print(json.dumps({'jsonrpc': '2.0', 'id': m['id'], 'result': r}), flush=True)\n"
                  "for line in sys.stdin:\n"
                  "    m = json.loads(line)\n"
                  "    if 'id' in m: threading.Thread(target=serve, args=(m,)).start()\n")
        server = mcp.Server("s", [sys.executable, "-c", source], timeout=3)
        self.addCleanup(server.close)
        got = {}

        def call(wait):
            try:
                got[wait] = server.call("t", {"wait": wait})
            except mcp.McpError as error:
                got[wait] = str(error)
        threads = [threading.Thread(target=call, args=(w,)) for w in (0.5, 0.0, 0.2)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(got, {0.5: "0.5", 0.0: "0.0", 0.2: "0.2"})


class Ending(CommandLine):
    def start(self, *flags, script):
        server = FaultyServer(script)
        self.addCleanup(server.close)
        self.run_cli("--help", server=server)
        return subprocess.Popen([sys.executable, "-m", "h2609.cli", "--no-sandbox", "--mode", "bypass", "--model", "m", *flags],
                                cwd=self.work, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                                preexec_fn=lambda: signal.signal(signal.SIGINT, signal.default_int_handler),   # ignored in a background job
                                env={**os.environ, "HOME": str(self.home), "PYTHONPATH": str(ROOT)})

    def ended(self, process, number):
        process.send_signal(number)
        _, errors = process.communicate(timeout=20)
        self.assertNotIn("Traceback", errors)
        self.assertIn("[action log: ", errors)
        self.assertNotEqual(process.returncode, 0)

    def test_req21_a_server_that_is_told_to_stop_prints_its_hashes(self):
        process = self.start("--acp", script=[DONE])
        lines = queue.Queue()

        def send(line):
            process.stdin.write(line)
            process.stdin.flush()
        for message in (("initialize", {"protocolVersion": 1}), ("session/new", {"cwd": str(self.work)})):
            send(json.dumps({"jsonrpc": "2.0", "id": 1, "method": message[0], "params": message[1]}) + "\n")
            lines.put(process.stdout.readline())
        self.ended(process, signal.SIGTERM)

    def test_req21_a_run_that_is_interrupted_prints_its_hash(self):
        for number in (signal.SIGINT, signal.SIGTERM):
            with self.subTest(signal=number):
                started = self.work / f"started-{int(number)}"
                process = self.start("task", script=[reply(command=f"touch {started}; sleep 30"), DONE])
                for _ in range(400):
                    if started.exists():
                        break
                    threading.Event().wait(0.05)
                self.ended(process, number)


if __name__ == "__main__":
    unittest.main()
