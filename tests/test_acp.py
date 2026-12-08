"""Acceptance tests for the ACP server (REQ-25), single agent (REQ-24) and no inter-agent protocol (REQ-26)."""
import json
import pathlib
import queue
import re
import subprocess
import sys
import tempfile
import threading
import unittest

from h2609 import acp
from h2609.cli import build_agent
from h2609.provider import Response, ScriptedModel, text, tool_use

HERE = pathlib.Path(__file__).parent
PACKAGE = pathlib.Path(acp.__file__).parent
WAIT = 20


class Client:
    """A minimal protocol client. ``on_permission(request)`` returns the outcome to answer with."""

    def __init__(self, send, lines: queue.Queue, on_permission=None):
        self._send_line, self._lines, self._next = send, lines, 0
        self.updates, self.permissions, self.on_permission = [], [], on_permission

    def send(self, message):
        self._send_line(json.dumps({"jsonrpc": "2.0", **message}) + "\n")

    def call(self, method, params):
        """Send a request and return its answer, handling what the server sends meanwhile."""
        self._next += 1
        wanted = self._next
        self.send({"id": wanted, "method": method, "params": params})
        while True:
            message = json.loads(self._lines.get(timeout=WAIT))
            if message.get("method") == "session/update":
                self.updates.append(message["params"]["update"])
            elif message.get("method") == "session/request_permission":
                self.permissions.append(message["params"])
                self.send({"id": message["id"], "result": {"outcome": self.on_permission(self, message["params"])}})
            elif message.get("id") == wanted:
                return message

    def open(self, cwd):
        started = self.call("initialize", {"protocolVersion": 1, "clientCapabilities": {}})["result"]
        return started, self.call("session/new", {"cwd": str(cwd), "mcpServers": []})["result"]["sessionId"]

    def prompt(self, session, words):
        return self.call("session/prompt", {"sessionId": session, "prompt": [{"type": "text", "text": words}]})

    def seen(self):
        return [(u["sessionUpdate"], u.get("status") or u.get("content", {}).get("text")) for u in self.updates]


class Workdir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name).resolve()
        (self.dir / ".git").mkdir()
        (self.dir / "a.txt").write_text("alpha\n")

    def local(self, script, mode="default", on_permission=None, **options):
        """A server in this process, so the test can look at what the model was sent."""
        to_server, from_server = queue.Queue(), queue.Queue()
        reader = iter(to_server.get, None)
        writer = type("Writer", (), {"write": staticmethod(from_server.put), "flush": staticmethod(lambda: None)})
        model = ScriptedModel(list(script))
        server = acp.AcpServer(lambda cwd, ask, go_on: build_agent(model, cwd, mode=mode, ask=ask, ask_continue=go_on,
                                                                   sandbox=False, **options),
                               reader, writer)
        thread = threading.Thread(target=server.serve, daemon=True)
        thread.start()
        self.addCleanup(thread.join, 5)
        self.addCleanup(to_server.put, None)
        return Client(to_server.put, from_server, on_permission), model


READ_THEN_ANSWER = [Response([text("Reading."), tool_use("t1", "read_file", path="a.txt")], "tool_use"),
                    Response([text("It says alpha.")])]


class OverStdio(Workdir):
    def test_req25_a_client_starts_the_server_opens_a_session_and_completes_a_prompt(self):
        script = [[r.content, r.stop_reason] for r in READ_THEN_ANSWER]
        process = subprocess.Popen([sys.executable, str(HERE / "acp_test_agent.py"), "default", json.dumps(script)],
                                   stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True,
                                   env={**__import__("os").environ, "PYTHONPATH": str(PACKAGE.parent)})
        lines = queue.Queue()
        reader = threading.Thread(target=lambda: [lines.put(line) for line in process.stdout], daemon=True)
        reader.start()
        # Cleanups run last to first: close the input, wait for the exit, let the reader finish, close the output.
        self.addCleanup(process.stdout.close)
        self.addCleanup(reader.join, 10)
        self.addCleanup(process.wait, 10)
        self.addCleanup(process.stdin.close)

        def send(line):
            process.stdin.write(line)
            process.stdin.flush()
        client = Client(send, lines)
        started, session = client.open(self.dir)
        self.assertEqual((started["protocolVersion"], started["agentInfo"]["name"]), (1, "h2609"))
        answer = client.prompt(session, "What does a.txt say?")

        self.assertEqual(answer["result"], {"stopReason": "end_turn"})
        self.assertEqual(client.seen(), [("agent_message_chunk", "Reading."), ("tool_call", "pending"),
                                         ("tool_call_update", "completed"), ("agent_message_chunk", "It says alpha.")])
        call, done = client.updates[1], client.updates[2]
        self.assertEqual((call["toolCallId"], call["kind"], call["title"], call["rawInput"]),
                         ("t1", "read", "read_file: a.txt", {"path": "a.txt"}))
        self.assertEqual(done["toolCallId"], "t1")
        self.assertIn("alpha", done["content"][0]["content"]["text"])


class Sessions(Workdir):
    def test_req25_a_second_prompt_continues_the_same_conversation(self):
        client, model = self.local(READ_THEN_ANSWER + [Response([text("Yes, one line.")])])
        _, session = client.open(self.dir)
        client.prompt(session, "What does a.txt say?")
        answer = client.prompt(session, "Is that the whole file?")
        self.assertEqual(answer["result"], {"stopReason": "end_turn"})
        sent = [m["content"][0].get("text") for m in model.requests[2]["messages"] if m["role"] == "user"]
        self.assertEqual((sent[0], sent[-1]), ("What does a.txt say?", "Is that the whole file?"))

    def test_req25_the_client_is_asked_where_the_policy_would_ask_a_person(self):
        write = [Response([tool_use("w1", "write_file", path="new.txt", content="x")], "tool_use"),
                 Response([text("done")])]
        for outcome, exists, status in (({"outcome": "selected", "optionId": "yes"}, True, "completed"),
                                        ({"outcome": "selected", "optionId": "no"}, False, "failed"),
                                        ({"outcome": "cancelled"}, False, "failed")):
            with self.subTest(outcome=outcome):
                (self.dir / "new.txt").unlink(missing_ok=True)
                client, _ = self.local(write, on_permission=lambda c, request: outcome)
                _, session = client.open(self.dir)
                self.assertEqual(client.prompt(session, "write it")["result"], {"stopReason": "end_turn"})
                asked = client.permissions[0]
                self.assertEqual((asked["sessionId"], asked["toolCall"]["toolCallId"], asked["toolCall"]["title"]),
                                 (session, "w1", "write_file: new.txt"))
                self.assertEqual([o["kind"] for o in asked["options"]], ["allow_once", "allow_always", "reject_once"])
                self.assertEqual((self.dir / "new.txt").exists(), exists)
                self.assertEqual(client.seen()[1], ("tool_call_update", status))

    def test_req25_allowed_calls_and_floor_refusals_do_not_ask_the_client(self):
        script = [Response([tool_use("r", "read_file", path="a.txt"), tool_use("s", "bash", command="sudo ls")], "tool_use"),
                  Response([text("done")])]
        client, _ = self.local(script, on_permission=lambda c, request: self.fail("asked"))
        _, session = client.open(self.dir)
        client.prompt(session, "go")
        self.assertEqual(client.permissions, [])
        self.assertEqual([s for kind, s in client.seen() if kind == "tool_call_update"], ["completed", "failed"])

    def test_req25_a_cancelled_prompt_stops_before_the_next_model_call(self):
        def cancel_then_decline(client, request):
            client.send({"method": "session/cancel", "params": {"sessionId": request["sessionId"]}})
            return {"outcome": "cancelled"}
        script = [Response([tool_use("w1", "write_file", path="new.txt", content="x")], "tool_use"),
                  Response([text("never sent")])]
        client, model = self.local(script, on_permission=cancel_then_decline)
        _, session = client.open(self.dir)
        self.assertEqual(client.prompt(session, "write it")["result"], {"stopReason": "cancelled"})
        self.assertEqual(len(model.requests), 1)
        self.assertFalse((self.dir / "new.txt").exists())

    def test_req25_a_cap_ends_the_prompt_and_says_why(self):
        loop = [Response([tool_use(f"r{i}", "read_file", path="a.txt", offset=i)], "tool_use") for i in range(5)]
        client, _ = self.local(loop, max_turns=2)
        _, session = client.open(self.dir)
        self.assertEqual(client.prompt(session, "go")["result"], {"stopReason": "max_turn_requests"})
        self.assertEqual(client.seen()[-1], ("agent_message_chunk", "[stopped: turn cap reached (2)]"))

    def test_req25_protocol_errors_are_answered_and_the_server_keeps_running(self):
        client, _ = self.local([Response([text("ok")])])
        self.assertEqual(client.call("session/load", {})["error"]["code"], -32601)
        self.assertEqual(client.call("session/prompt", {"sessionId": "nope", "prompt": []})["error"]["code"], -32602)
        self.assertEqual(client.call("session/new", {"cwd": "relative/path"})["error"]["code"], -32602)
        client._send_line("this is not json\n")
        _, session = client.open(self.dir)
        self.assertEqual(client.prompt(session, "hi")["result"], {"stopReason": "end_turn"})


class SingleAgent(Workdir):
    OWN = {"bash", "read_file", "write_file", "search_replace", "tool_search", "propose_memory", "load_skill"}

    def test_req24_no_tool_starts_another_agent_run(self):
        user = self.dir.parent / f"{self.dir.name}-user"
        (user / "skills" / "s").mkdir(parents=True)
        self.addCleanup(__import__("shutil").rmtree, user)
        (user / "skills" / "s" / "SKILL.md").write_text("---\nname: s\ndescription: d\n---\nbody")
        from tests.test_skills_deferred import external
        agent = build_agent(ScriptedModel([]), self.dir, user_dir=user, sandbox=False, external=external(20))
        self.assertEqual(set(agent.tools), self.OWN)
        for module in ("tools.py", "deferred.py", "skills.py", "memory.py", "mcp.py"):   # where tools are defined
            source = (PACKAGE / module).read_text()
            self.assertNotRegex(source, r"from \.(loop|cli|acp) import|Agent\(|build_agent", module)

    def test_req26_the_server_originates_only_updates_and_permission_requests(self):
        self.assertEqual(acp.OUTBOUND, ("session/update", "session/request_permission"))
        source = (PACKAGE / "acp.py").read_text()
        sent = re.findall(r"\.(?:notify|request)\(\s*\"([^\"]+)\"", source)
        self.assertEqual(sorted(set(sent)), sorted(acp.OUTBOUND))

    def test_req26_the_package_has_no_inter_agent_protocol_code(self):
        for source in PACKAGE.glob("*.py"):
            code = source.read_text()
            self.assertNotRegex(code, r"(?i)\ba2a\b|agent2agent|agent-to-agent", source.name)
            self.assertNotRegex(code, r"^\s*(?:import|from)\s+(acp|a2a)\b", source.name)


if __name__ == "__main__":
    unittest.main()
