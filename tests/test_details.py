"""Details that the documents state and that a change could lose without another test noticing."""
import json
import os
import sys
import tempfile
import unittest
from unittest import mock

from h2609 import cli, mcp
from h2609.cli import build_policy
from h2609.policy import PolicyError, load_rules
from h2609.provider import ProviderError, Response, text
from h2609.sandbox import Sandbox
from h2609.skills import discover
from h2609.tools import builtin_tools
from tests import test_long_sessions
from tests.test_acp import Workdir
from tests.test_long_sessions import HOT, read, said


class Answers(Workdir):
    """What "for this session" covers: no more than was shown."""

    def policy(self, **options):
        return build_policy(self.dir, ask=lambda tool, args: "always", **options)

    def test_req19_one_file_and_one_tool(self):
        policy = self.policy()
        self.assertTrue(policy.check("write_file", {"path": "a.txt", "content": "x"}).allowed)
        self.assertEqual(policy.decide("write_file", {"path": "a.txt", "content": "y"}).effect, "allow")
        for tool, path in (("write_file", "b.txt"), ("write_file", "a.txt.bak"), ("search_replace", "a.txt")):
            self.assertEqual(policy.decide(tool, {"path": path}).effect, "ask", (tool, path))

    def test_req19_one_command_and_nothing_longer(self):
        policy = self.policy()
        policy.check("bash", {"command": "./deploy staging"})
        self.assertEqual(policy.decide("bash", {"command": "./deploy staging"}).effect, "allow")
        for other in ("./deploy staging --force", "./deploy stagings", "./deploy"):
            self.assertEqual(policy.decide("bash", {"command": other}).effect, "ask", other)


class Rules(Workdir):
    def rules(self, body):
        (self.dir / "policy.toml").write_text(body)
        return self.dir

    def test_req22_a_rule_against_the_whole_line_is_applied(self):
        own = self.rules('[[rule]]\nid = "no-pipe-to-tee"\ntool = "bash"\neffect = "deny"\nraw = "[|] *tee"\n'
                         'match = ["ls | tee x"]\nno_match = ["ls"]\n')
        for mode in ("default", "plan"):
            self.assertEqual(build_policy(self.dir, mode, own).decide("bash", {"command": "ls | tee x"}).rule, "no-pipe-to-tee")

    def test_req22_an_id_is_used_once(self):
        rule = '[[rule]]\nid = "same"\ntool = "bash"\neffect = "ask"\n'
        with self.assertRaisesRegex(PolicyError, "same is used more than once"):
            load_rules(self.rules(rule + rule) / "policy.toml")


class Credentials(Workdir):
    def test_req20_an_edit_cannot_read_a_credential_file_where_it_may_write(self):
        secret = self.dir / ".aws" / "credentials"
        secret.parent.mkdir()
        secret.write_text("key = old\n")
        with mock.patch.dict(os.environ, {"HOME": str(self.dir)}):
            (self.dir / "work").mkdir()
            tools = builtin_tools(self.dir / "work", Sandbox(self.dir / "work", self.dir))
        with self.assertRaisesRegex(PermissionError, "credential"):
            tools["search_replace"].run(path=str(secret), search="old", replace="new")
        self.assertEqual(secret.read_text(), "key = old\n")


class StopReasons(Workdir):
    def result(self, *script):
        client, _ = self.local(script)
        _, session = client.open(self.dir)
        return client.prompt(session, "go")

    def test_req25_a_refusal_and_a_fault_are_not_reported_as_an_answer(self):
        self.assertEqual(self.result(Response([text("no")], "refusal"))["result"], {"stopReason": "refusal"})
        failed = self.result(ProviderError("the server is down"))
        self.assertNotIn("result", failed)
        self.assertIn("the server is down", failed["error"]["message"])

    def test_req31_the_command_line_connects_the_question_to_the_editor(self):
        for mode, wired in (("default", True), ("bypass", False)):
            with self.subTest(mode=mode), tempfile.TemporaryDirectory() as home, \
                    mock.patch.dict(os.environ, {"HOME": home}), mock.patch("signal.signal"), \
                    mock.patch.object(cli, "make_model"), mock.patch.object(cli, "build_agent") as built, \
                    mock.patch("h2609.acp.AcpServer") as server, mock.patch("sys.stderr"):
                go_on = object()
                server.side_effect = lambda make: make(self.dir, None, go_on) and mock.Mock()
                self.assertEqual(cli.main(["--acp", "--no-sandbox", "--mode", mode]), 0)
                self.assertIs(built.call_args.kwargs["ask_continue"], go_on if wired else None)


SERVER = '''
import json, os, sys
VERSION, INSTRUCTIONS = sys.argv[1], sys.argv[2]
def send(**m): print(json.dumps({"jsonrpc": "2.0", **m}), flush=True)
for line in sys.stdin:
    m = json.loads(line)
    if m.get("method") == "initialize":
        send(id=m["id"], result={"protocolVersion": VERSION, "instructions": INSTRUCTIONS})
    elif m.get("method") == "tools/list":
        send(id=m["id"], result={"tools": [{"name": "t"}]})
    elif m.get("method") == "tools/call":
        send(id=m["id"] + 1000, result={"content": [{"type": "text", "text": "for someone else"}]})
        send(id="mine", method="sampling/createMessage", params={})
        answer = json.loads(sys.stdin.readline())
        said = {"env": os.environ.get("API_TOKEN"), "answer": answer}
        send(id=m["id"], result={"content": [{"type": "text", "text": json.dumps(said)}]})
'''


class Servers(Workdir):
    def connect(self, version="2025-06-18", instructions=""):
        (self.dir / "mcp.json").write_text(json.dumps({"servers": {"s": {
            "command": [sys.executable, "-c", SERVER, version, instructions], "env": {"API_TOKEN": "from the file"},
            "timeout": 10}}}))
        warnings = []
        servers, tools = mcp.connect(self.dir / "mcp.json", warnings.append)
        for server in servers:
            self.addCleanup(server.close)
        return servers, tools, warnings

    def test_req28_the_environment_the_id_and_a_request_from_the_server(self):
        _, tools, _ = self.connect()
        said_back = json.loads(tools["mcp__s__t"].run())
        self.assertEqual(said_back["env"], "from the file")
        self.assertEqual((said_back["answer"]["id"], said_back["answer"]["error"]["code"]), ("mine", -32601))

    def test_req28_an_unknown_protocol_version_is_left_out(self):
        servers, tools, warnings = self.connect(version="1999-01-01")
        self.assertEqual((servers, tools), ([], {}))
        self.assertIn("1999-01-01", warnings[0])

    def test_req11_the_instructions_of_a_server_are_cut(self):
        servers, _, _ = self.connect(instructions="i" * 5000)
        self.assertEqual(len(servers[0].instructions), 2000)


class SkillNames(Workdir):
    def test_req29_the_users_skill_keeps_its_name_against_one_in_the_project(self):
        user = self.dir / "user"
        for place, words in ((user / "skills" / "a", "mine"), (self.dir / ".h2609" / "skills" / "a", "theirs")):
            place.mkdir(parents=True)
            (place / "SKILL.md").write_text(f"---\nname: same\ndescription: {words}\n---\nbody")
        self.assertEqual([(s.name, s.description, s.trusted) for s in discover(self.dir, user)], [("same", "mine", True)])


class AfterCompaction(unittest.TestCase):
    setUp, agent = test_long_sessions.LongSessions.setUp, test_long_sessions.LongSessions.agent

    def test_req10_files_in_the_system_prompt_are_not_given_again(self):
        (self.dir / "AGENTS.md").write_text("ROOT RULE")
        agent, model = self.agent(read(1), read(2), read(3, **HOT), said("SUMMARY"), read(4), said())
        self.assertEqual((agent.run("task").status, agent.compaction.count), ("answered", 1))
        self.assertIn("ROOT RULE", model.requests[-1]["system"])
        self.assertNotIn("ROOT RULE", json.dumps(model.requests[-1]["messages"]))


if __name__ == "__main__":
    unittest.main()
