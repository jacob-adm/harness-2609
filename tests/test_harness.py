"""Acceptance tests for the minimum viable harness. Each test names its requirement."""
import ast
import pathlib
import re
import shutil
import tempfile
import unittest

from h2609 import loop as loop_module
from h2609.cli import build_agent
from h2609.compaction import PREVIOUS_MARK, SUMMARY_MARK, Compaction
from h2609.context import ContextFiles
from h2609.loop import Agent
from h2609.policies import CostCap, StopRun, TurnCap
from h2609.provider import ContextOverflow, Response, ScriptedModel, text, tool_use
from h2609.tools import OUTPUT_LIMIT, builtin_tools

ROOT = pathlib.Path(__file__).resolve().parent.parent


def call(n, name="bash", **args):
    return Response([tool_use(f"c{n}", name, **(args or {"command": f"echo {n}"}))], "tool_use")


def answer(value="done", **kw):
    return Response([text(value)], "end_turn", **kw)


class Workdir(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name).resolve()
        (self.dir / ".git").mkdir()

    def agent(self, script, policies=(), **kw):
        model = ScriptedModel(list(script), **kw)
        return Agent(model=model, tools=builtin_tools(self.dir), system="sys", policies=list(policies)), model


class Loop(Workdir):
    def test_req01_runs_tool_calls_in_order_then_returns_the_answer(self):
        two = Response([tool_use("a", "bash", command="echo first > order.txt"),
                        tool_use("b", "bash", command="echo second >> order.txt")], "tool_use")
        agent, model = self.agent([two, answer("finished")])
        result = agent.run("task")
        self.assertEqual((result.status, result.text, result.turns), ("answered", "finished", 2))
        self.assertEqual((self.dir / "order.txt").read_text(), "first\nsecond\n")
        results = model.requests[1]["messages"][-1]["content"]
        self.assertEqual([b["tool_use_id"] for b in results], ["a", "b"])

    def test_req01_a_failing_tool_is_reported_to_the_model_as_an_error(self):
        agent, model = self.agent([call(1, "read_file", path="missing.txt"), answer()])
        agent.run("task")
        block = model.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(block["is_error"])
        self.assertIn("FileNotFoundError", block["content"])

    def test_req02_a_new_policy_stops_the_run_without_a_change_to_the_loop(self):
        class StopAtTwo:
            def before_turn(self, agent):
                if agent.turns == 2:
                    raise StopRun("custom policy")
        agent, model = self.agent([call(1), call(2), call(3)], [StopAtTwo()])
        result = agent.run("task")
        self.assertEqual((result.status, result.reason, result.turns), ("stopped", "custom policy", 2))
        source = pathlib.Path(loop_module.__file__).read_text()
        for name in ("TurnCap", "CostCap", "StopAtTwo", "max_turns", "max_cost"):
            self.assertNotIn(name, source)

    def test_req02_turn_cap_and_cost_cap_are_policies(self):
        agent, _ = self.agent([call(1), call(2), call(3)], [TurnCap(2)])
        self.assertEqual(agent.run("task").reason, "turn cap reached (2)")
        priced = Response([tool_use("c", "bash", command="true")], "tool_use", cost=0.6)
        agent, _ = self.agent([priced, priced, priced], [CostCap(1.0)])
        result = agent.run("task")
        self.assertEqual((result.status, result.turns), ("stopped", 2))

    def test_a_refusal_ends_the_run_as_refused(self):
        agent, _ = self.agent([Response([text("no")], "refusal")])
        self.assertEqual(agent.run("task").status, "refused")


class Tools(Workdir):
    def test_req05_the_builtin_tools_are_exactly_four(self):
        self.assertEqual(sorted(builtin_tools(self.dir)), ["bash", "read_file", "search_replace", "write_file"])

    def test_req17_code_is_searched_with_ripgrep_globs_and_traversal_without_a_question(self):
        (self.dir / "src" / "deep").mkdir(parents=True)
        (self.dir / "src" / "deep" / "found.py").write_text("def needle():\n    pass\n")
        (self.dir / "src" / "other.txt").write_text("nothing\n")
        lines = ["grep -rn needle src", "ls src/*/*.py", "find . -name '*.py'"] + (["rg -n needle"] if shutil.which("rg") else [])
        own = self.dir / "own"
        own.mkdir()
        (own / "policy.toml").write_text("common_commands = true\n")
        for line in lines:
            with self.subTest(command=line):
                model = ScriptedModel([call(1, "bash", command=line), answer()])
                build_agent(model, self.dir, mode="plan", sandbox=False, user_dir=own).run("find it")   # plan mode: nobody is asked
                shown = model.requests[1]["messages"][-1]["content"][0]["content"]
                self.assertIn("found.py", shown)
                self.assertNotIn("other.txt", shown)

    def test_req05_bash_reports_exit_code_and_output_is_cut_at_the_limit(self):
        tools = builtin_tools(self.dir)
        self.assertTrue(tools["bash"].run(command="echo hi; exit 3").startswith("exit=3\nstdout:\nhi"))
        self.assertLessEqual(len(tools["bash"].run(command="yes | head -c 60000")), OUTPUT_LIMIT + 20)

    def test_req07_search_replace_needs_exactly_one_match(self):
        tools, target = builtin_tools(self.dir), self.dir / "f.txt"
        target.write_text("alpha beta beta")
        self.assertEqual(tools["search_replace"].run(path="f.txt", search="alpha", replace="gamma"), "OK")
        self.assertEqual(target.read_text(), "gamma beta beta")
        for search, count in (("beta", 2), ("delta", 0)):
            with self.assertRaisesRegex(ValueError, f"occurs {count} times"):
                tools["search_replace"].run(path="f.txt", search=search, replace="x")
            self.assertEqual(target.read_text(), "gamma beta beta")

    def test_req07_no_editing_tool_takes_a_line_number(self):
        tools = builtin_tools(self.dir)
        for name in ("write_file", "search_replace"):
            for parameter in tools[name].schema["input_schema"]["properties"]:
                self.assertNotRegex(parameter, r"line|offset|row")


class Context(Workdir):
    def test_req09_user_then_root_then_nested_files_each_labelled(self):
        user = self.dir / "userconf"
        (self.dir / "sub").mkdir()
        user.mkdir()
        (user / "AGENTS.md").write_text("USER RULE")
        (self.dir / "AGENTS.md").write_text("ROOT RULE")
        (self.dir / "sub" / "CLAUDE.md").write_text("NESTED RULE")
        system = build_agent(ScriptedModel([]), self.dir / "sub", user_dir=user).system
        positions = [system.index(s) for s in ("USER RULE", "ROOT RULE", "NESTED RULE")]
        self.assertEqual(positions, sorted(positions))
        self.assertLess(system.index("<context "), 2000, "the files are not near the top of the prompt")
        for path in (user / "AGENTS.md", self.dir / "AGENTS.md", self.dir / "sub" / "CLAUDE.md"):
            self.assertIn(f'<context path="{path}">', system)

    def test_req09_skills_and_server_instructions_come_after_the_context_files(self):
        (self.dir / "AGENTS.md").write_text("ROOT RULE")
        skill = self.dir / "userconf" / "skills" / "s"
        skill.mkdir(parents=True)
        (skill / "SKILL.md").write_text("---\nname: s\ndescription: A SKILL LINE\n---\nbody")
        system = build_agent(ScriptedModel([]), self.dir, user_dir=self.dir / "userconf").system
        self.assertLess(system.index("ROOT RULE"), system.index("A SKILL LINE"))

    def test_req10_a_subtree_file_is_surfaced_once_when_a_tool_touches_it(self):
        (self.dir / "pkg").mkdir()
        (self.dir / "pkg" / "AGENTS.md").write_text("PKG RULE")
        (self.dir / "pkg" / "a.py").write_text("x = 1\n")
        model = ScriptedModel([call(1, "read_file", path="pkg/a.py"),
                               call(2, "read_file", path="pkg/a.py"), answer()])
        build_agent(model, self.dir).run("task")
        dumps = [str(r["system"]) + str(r["messages"]) for r in model.requests]
        self.assertEqual([d.count("PKG RULE") for d in dumps], [0, 1, 1])

    def test_req10_a_path_outside_the_repository_surfaces_nothing(self):
        outside = tempfile.TemporaryDirectory()
        self.addCleanup(outside.cleanup)
        (pathlib.Path(outside.name) / "AGENTS.md").write_text("OUTSIDE")
        self.assertEqual(ContextFiles(self.dir).touched(pathlib.Path(outside.name) / "x.py"), [])


class Compacting(Workdir):
    def run_small_window(self, script, window=1000, buffer=200, keep_tail=2):
        compaction = Compaction(buffer_tokens=buffer, keep_tail=keep_tail)
        model = ScriptedModel(list(script), context_window=window)
        agent = Agent(model=model, tools=builtin_tools(self.dir), system="sys",
                      policies=[compaction], compaction=compaction)
        return agent, model, compaction, agent.run("task")

    def test_req13_compaction_fires_at_window_minus_buffer_and_not_before(self):
        below = Response([tool_use("c1", "bash", command="true")], "tool_use", input_tokens=700, output_tokens=99)
        at = Response([tool_use("c2", "bash", command="true")], "tool_use", input_tokens=700, output_tokens=100)
        _, model, compaction, _ = self.run_small_window([below, at, answer("SUMMARY"), answer()])
        self.assertEqual(compaction.count, 1)
        self.assertNotIn(SUMMARY_MARK, str(model.requests[1]["messages"]))  # 799 < 800: no compaction
        self.assertEqual(model.requests[2]["tools"], [])                   # 800 >= 800: summary request
        self.assertEqual(model.requests[3]["messages"][1]["content"][0]["text"], SUMMARY_MARK + "SUMMARY")

    def test_req14_the_task_and_the_tail_are_kept_and_calls_stay_with_results(self):
        big = dict(input_tokens=900, output_tokens=0)
        thinking = {"type": "thinking", "thinking": "", "signature": "s"}
        last = Response([thinking, tool_use("c3", "bash", command="echo three")], "tool_use", **big)
        agent, model, _, _ = self.run_small_window(
            [call(1), call(2), last, answer("SUMMARY"), answer()], keep_tail=2)
        before, after = model.requests[2]["messages"], model.requests[4]["messages"]
        self.assertEqual(after[0], before[0])                               # the task, word for word
        self.assertTrue(after[1]["content"][0]["text"].startswith(SUMMARY_MARK))
        self.assertEqual(after[2:], [{"role": "assistant", "content": [last.content[1]]},
                                     agent.messages[3]])                    # tail minus thinking
        ids = [b["id"] for m in after for b in m["content"] if b["type"] == "tool_use"]
        results = [b["tool_use_id"] for m in after for b in m["content"] if b["type"] == "tool_result"]
        self.assertEqual(ids, results)

    def test_req15_a_second_compaction_merges_the_previous_summary(self):
        big = dict(input_tokens=900, output_tokens=0)
        hot = lambda n: Response([tool_use(f"c{n}", "bash", command="true")], "tool_use", **big)
        _, model, compaction, _ = self.run_small_window(
            [hot(1), answer("FIRST SUMMARY"), hot(2), answer("SECOND SUMMARY"), answer()], keep_tail=1)
        self.assertEqual(compaction.count, 2)
        second = model.requests[3]["messages"][0]["content"][0]["text"]
        self.assertIn(PREVIOUS_MARK + "FIRST SUMMARY", second)
        final = str(model.requests[4]["messages"])
        self.assertIn("SECOND SUMMARY", final)
        self.assertNotIn("FIRST SUMMARY", final)

    def test_req16_an_overflow_error_compacts_once_and_retries_once(self):
        _, model, compaction, result = self.run_small_window(
            [call(1), call(2), ContextOverflow("too large"), answer("SUMMARY"), answer("after retry")])
        self.assertEqual((result.status, result.text, compaction.count), ("answered", "after retry", 1))
        self.assertEqual(len(model.requests), 5)

    def test_req16_a_second_overflow_ends_the_run_with_an_error(self):
        _, _, compaction, result = self.run_small_window(
            [call(1), call(2), ContextOverflow("x"), answer("SUMMARY"), ContextOverflow("x")])
        self.assertEqual((result.status, compaction.count), ("error", 1))


class Dependencies(unittest.TestCase):
    BANNED = ("langchain", "langgraph", "autogen", "crewai", "llama-index", "llama_index", "pydantic-ai",
              "genkit", "google-adk", "google.adk", "semantic-kernel",        # REQ-30
              "chromadb", "faiss", "pinecone", "qdrant", "weaviate", "lancedb", "milvus",
              "sentence-transformers", "voyageai", "pgvector", "sqlite-vec")   # REQ-17

    def test_req17_req30_no_framework_and_no_vector_store_is_declared(self):
        declared = (ROOT / "pyproject.toml").read_text().lower()
        dependencies = re.search(r"dependencies = \[(.*?)\]", declared, re.S).group(1)
        self.assertIn("anthropic", dependencies)
        for name in self.BANNED:
            self.assertNotIn(name, dependencies)

    def test_req17_req30_the_package_imports_none_of_them(self):
        for path in (ROOT / "h2609").rglob("*.py"):
            self.assertEqual(self.banned_imports(path.read_text()), [], path.name)

    def test_req17_req30_the_import_check_finds_what_it_should(self):
        for line in ("import langchain", "from langchain_core.messages import X", "def f():\n    import faiss", "import os, crewai",
                     "from google.adk import agents", "from google import adk", "from autogen_agentchat import x", "import sqlite_vec",
                     "import importlib\nimportlib.import_module('langgraph.graph')", "__import__('chromadb')"):
            with self.subTest(line=line):
                self.assertEqual(len(self.banned_imports(line)), 1)
        self.assertEqual(self.banned_imports("import json\nfrom . import mcp\nfrom google import other\nx = 'langchain'"), [])

    def banned_imports(self, source):
        """Modules a source file imports, at any depth, whose name is or begins with a banned one."""
        names = []
        for node in ast.walk(ast.parse(source)):
            if isinstance(node, ast.Import):
                names += [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and not node.level:
                full = [f"{node.module}.{a.name}" for a in node.names]
                names += [node.module] if not any(map(self.is_banned, full)) else full[:1]
            elif isinstance(node, ast.Call) and node.args and isinstance(node.args[0], ast.Constant) \
                    and getattr(node.func, "attr", getattr(node.func, "id", "")) in ("import_module", "__import__"):
                names.append(str(node.args[0].value))
        return [n for n in names if self.is_banned(n)]

    def is_banned(self, module):
        return any(re.match(re.escape(n.replace("-", "_")) + r"(?![a-z0-9])", module) for n in self.BANNED)


if __name__ == "__main__":
    unittest.main()
