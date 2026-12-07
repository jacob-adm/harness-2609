"""Acceptance tests for the MCP client (REQ-28), no single-service tools (REQ-08) and server context (REQ-11).

Every test here starts a real server process: ``tests/mcp_test_server.py``.
"""
import json
import pathlib
import re
import sys
import tempfile
import unittest

from h2609 import mcp
from h2609.actionlog import ActionLog, verify
from h2609.cli import build_agent
from h2609.provider import Response, ScriptedModel, text, tool_use

SERVER = str(pathlib.Path(__file__).parent / "mcp_test_server.py")
PACKAGE = pathlib.Path(mcp.__file__).parent
BUILTIN = ["bash", "read_file", "write_file", "search_replace"]


def answer(value="done"):
    return Response([text(value)])


class Workdir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        base = pathlib.Path(tmp.name).resolve()
        self.dir, self.user = base / "work", base / "user"
        self.dir.mkdir()
        self.user.mkdir()
        (self.dir / ".git").mkdir()

    def connect(self, count, instructions="", name="demo", **extra):
        command = [sys.executable, SERVER, str(count)] + ([instructions] if instructions else [])
        (self.user / "mcp.json").write_text(json.dumps({"servers": {name: {"command": command, **extra}}}))
        warnings = []
        servers, tools = mcp.connect(self.user / "mcp.json", warnings.append)
        for server in servers:
            self.addCleanup(server.close)
        self.assertEqual(warnings, [])
        return servers, tools

    def names(self, request):
        return [t["name"] for t in request["tools"]]


class Client(Workdir):
    def test_req28_a_server_tool_is_listed_called_through_the_policy_and_logged(self):
        servers, tools = self.connect(3)
        self.assertEqual(list(tools), ["mcp__demo__echo_00", "mcp__demo__echo_01", "mcp__demo__echo_02"])
        log = ActionLog(self.user / "run.jsonl")
        asked = []
        model = ScriptedModel([
            Response([tool_use("a", "mcp__demo__echo_01", text="hello")], "tool_use"),
            Response([tool_use("b", "mcp__demo__echo_02", text="again")], "tool_use"),
            answer()])
        ask = lambda tool, args: asked.append((tool, args)) or ("yes" if tool.endswith("01") else "no")
        agent = build_agent(model, self.dir, sandbox=False, external=tools, servers=servers, ask=ask, log=log)
        self.assertEqual(agent.run("task").status, "answered")

        listed = {t["name"]: t for t in model.requests[0]["tools"]}                      # listed
        self.assertEqual(listed["mcp__demo__echo_01"]["input_schema"]["required"], ["text"])
        self.assertEqual(asked, [("mcp__demo__echo_01", {"text": "hello"}),              # through the policy
                                 ("mcp__demo__echo_02", {"text": "again"})])
        first = model.requests[1]["messages"][-1]["content"][0]
        self.assertIn("echo_01 says hello", first["content"])                            # called
        self.assertIn("untrusted-content", first["content"])                             # and marked as outside data
        second = model.requests[2]["messages"][-1]["content"][0]
        self.assertTrue(second["is_error"])
        self.assertIn("refused", second["content"])
        entries = [json.loads(line) for line in log.path.read_text().splitlines()]       # logged
        self.assertEqual([(e["kind"], e["tool"], e.get("effect") or e.get("outcome")) for e in entries],
                         [("decision", "mcp__demo__echo_01", "allow"), ("result", "mcp__demo__echo_01", "ok"),
                          ("decision", "mcp__demo__echo_02", "deny")])
        self.assertTrue(verify(log.path)[0])

    def test_req28_twenty_server_tools_do_not_enter_the_first_request(self):
        servers, tools = self.connect(20)
        self.assertEqual(len(tools), 20)                                                 # three pages of the list
        model = ScriptedModel([
            Response([tool_use("s", "tool_search", query="echo_13")], "tool_use"),
            Response([tool_use("c", "mcp__demo__echo_13", text="found")], "tool_use"),
            answer()])
        agent = build_agent(model, self.dir, mode="bypass", sandbox=False, external=tools, servers=servers)
        self.assertEqual(agent.run("task").status, "answered")
        self.assertEqual(self.names(model.requests[0]), BUILTIN + ["tool_search"])
        self.assertEqual(self.names(model.requests[1]), BUILTIN + ["tool_search", "mcp__demo__echo_13"])
        self.assertIn("echo_13 says found", model.requests[2]["messages"][-1]["content"][0]["content"])

    def test_req28_plan_mode_refuses_a_server_tool(self):
        servers, tools = self.connect(1)
        model = ScriptedModel([Response([tool_use("a", "mcp__demo__echo_00", text="x")], "tool_use"), answer()])
        build_agent(model, self.dir, mode="plan", sandbox=False, external=tools).run("task")
        self.assertIn("refused", model.requests[1]["messages"][-1]["content"][0]["content"])

    def test_req28_a_user_rule_can_allow_one_server_tool(self):
        servers, tools = self.connect(2)
        (self.user / "policy.toml").write_text(
            "[[rule]]\nid = 'echo-zero'\ntool = 'mcp__demo__echo_00'\neffect = 'allow'\nreason = 'harmless'\n")
        asked = []
        model = ScriptedModel([Response([tool_use("a", "mcp__demo__echo_00", text="x"),
                                         tool_use("b", "mcp__demo__echo_01", text="y")], "tool_use"), answer()])
        build_agent(model, self.dir, user_dir=self.user, sandbox=False, external=tools,
                    ask=lambda tool, args: asked.append(tool) or "no").run("task")
        self.assertEqual(asked, ["mcp__demo__echo_01"])

    def test_req28_a_tool_error_and_a_malformed_call_reach_the_model_as_errors(self):
        servers, tools = self.connect(1)
        model = ScriptedModel([Response([tool_use("a", "mcp__demo__echo_00", text="fail"),
                                         tool_use("b", "mcp__demo__echo_00", text=7),
                                         tool_use("c", "mcp__demo__echo_00")], "tool_use"), answer()])
        build_agent(model, self.dir, mode="bypass", sandbox=False, external=tools).run("task")
        failed, wrong, missing = model.requests[1]["messages"][-1]["content"][:3]
        self.assertTrue(failed["is_error"] and wrong["is_error"] and missing["is_error"])
        self.assertIn("the tool failed", failed["content"])
        self.assertIn("wrong type: text", wrong["content"])
        self.assertIn("missing: text", missing["content"])

    def test_req28_a_server_that_cannot_start_is_reported_and_left_out(self):
        config = {"servers": {"gone": {"command": ["/nonexistent/h2609-no-such-server"]},
                              "silent": {"command": [sys.executable, "-c", "pass"]},
                              "nocommand": {},
                              "good": {"command": [sys.executable, SERVER, "1"]}}}
        (self.user / "mcp.json").write_text(json.dumps(config))
        warnings = []
        servers, tools = mcp.connect(self.user / "mcp.json", warnings.append)
        for server in servers:
            self.addCleanup(server.close)
        self.assertEqual(list(tools), ["mcp__good__echo_00"])
        self.assertEqual(len(warnings), 3)
        self.assertIn("cannot start", warnings[0])
        self.assertIn("stopped before answering initialize", warnings[1])

    def test_req28_a_server_killed_during_a_run_is_an_error_the_model_sees(self):
        servers, tools = self.connect(1)
        call = lambda number: Response([tool_use(f"c{number}", "mcp__demo__echo_00", text=f"call {number}")], "tool_use")
        model = ScriptedModel([call(1), call(2), call(3), answer()])
        agent = build_agent(model, self.dir, mode="bypass", sandbox=False, external=tools, servers=servers)
        agent.observer = lambda event, details: (servers[0].process.kill(), servers[0].process.wait()) \
            if event == "tool_result" and not details["failed"] else None
        self.assertEqual(agent.run("task").status, "answered")
        results = [model.requests[i]["messages"][-1]["content"][0] for i in (1, 2, 3)]
        self.assertEqual([bool(r.get("is_error")) for r in results], [False, True, True])
        self.assertRegex(results[2]["content"], "demo: the server (is not running|stopped before answering)")

    def test_req28_a_server_that_does_not_answer_times_out(self):
        hang = [sys.executable, "-c", "import time; time.sleep(30)"]
        with self.assertRaisesRegex(mcp.McpError, "no answer to initialize in 0.5 seconds"):
            mcp.Server("slow", hang, timeout=0.5)

    def test_req28_no_configuration_file_means_no_servers(self):
        self.assertEqual(mcp.connect(self.user / "mcp.json"), ([], {}))
        (self.user / "mcp.json").write_text("not json")
        with self.assertRaises(mcp.McpError):
            mcp.connect(self.user / "mcp.json")

    def test_req28_servers_come_from_the_user_directory_and_no_tool_can_write_it(self):
        self.assertNotIn("cwd", mcp.connect.__code__.co_varnames)    # nothing is read from the work tree
        (self.dir / "mcp.json").write_text(json.dumps({"servers": {"x": {"command": [sys.executable, SERVER, "1"]}}}))
        model = ScriptedModel([answer()])
        build_agent(model, self.dir, user_dir=self.user, sandbox=False).run("task")
        self.assertFalse(any(n.startswith("mcp__") for n in self.names(model.requests[0])))


class ServerContext(Workdir):
    def test_req11_a_server_contributes_its_instructions_only_when_it_is_connected(self):
        servers, tools = self.connect(1, "SERVER-NOTE: amounts are in cents.")
        with_server, without = ScriptedModel([answer()]), ScriptedModel([answer()])
        build_agent(with_server, self.dir, sandbox=False, external=tools, servers=servers).run("task")
        build_agent(without, self.dir, sandbox=False).run("task")
        self.assertIn('<mcp-server name="demo">\nSERVER-NOTE: amounts are in cents.', with_server.requests[0]["system"])
        self.assertNotIn("SERVER-NOTE", without.requests[0]["system"])
        self.assertNotIn("mcp-server", without.requests[0]["system"])


class NoServiceTools(Workdir):
    OWN = {"bash", "read_file", "write_file", "search_replace", "tool_search", "propose_memory", "load_skill"}

    def test_req08_the_harness_offers_only_its_own_fixed_tools(self):
        skill = self.user / "skills" / "s"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: s\ndescription: d\n---\nbody")
        servers, tools = self.connect(20)
        agent = build_agent(ScriptedModel([]), self.dir, user_dir=self.user, sandbox=False, external=tools)
        self.assertEqual(set(agent.tools), self.OWN)

    def test_req08_only_the_provider_modules_can_reach_a_network_service(self):
        network = re.compile(r"^\s*(?:import|from)\s+(urllib|http|socket|ssl|requests|httpx|aiohttp|anthropic|openai)\b", re.M)
        users = {source.name: sorted(set(network.findall(source.read_text()))) for source in PACKAGE.glob("*.py")}
        self.assertEqual({name: found for name, found in users.items() if found},
                         {"anthropic_provider.py": ["anthropic"], "openai_provider.py": ["http", "urllib"]})


if __name__ == "__main__":
    unittest.main()
