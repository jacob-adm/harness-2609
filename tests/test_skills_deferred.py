"""Acceptance tests for deferred tool loading (REQ-06), skills (REQ-27, REQ-29) and their context files (REQ-11)."""
import json
import pathlib
import tempfile
import unittest
from unittest import mock

from h2609.cli import build_agent, main
from h2609.deferred import THRESHOLD, offer
from h2609.provider import Response, ScriptedModel, text, tool_use
from h2609.skills import discover, front_matter, trust
from h2609.tools import Tool, builtin_tools

BUILTIN = ["bash", "read_file", "write_file", "search_replace"]


def external(count):
    """``count`` stand-ins for tools an outside server would offer."""
    def make(i):
        return Tool(f"ext_{i:02d}_ticket" if i % 2 else f"ext_{i:02d}_calendar",
                    f"Outside tool number {i}. " + ("Files a ticket." if i % 2 else "Reads a calendar."),
                    {"value": {"type": "string"}}, ["value"], lambda value, i=i: f"ext {i} got {value}")
    return {tool.name: tool for tool in map(make, range(count))}


def load(name):
    return {"type": "tool_use", "id": "l", "name": "load_skill", "input": {"name": name}}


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

    def skill(self, place, name, description, body, context=None):
        directory = place / name
        directory.mkdir(parents=True)
        (directory / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {description}\n---\n\n{body}\n")
        if context:
            (directory / "AGENTS.md").write_text(context)
        return directory

    def names(self, request):
        return [t["name"] for t in request["tools"]]


class Deferred(Workdir):
    def test_req06_twenty_external_tools_stay_out_of_the_first_request(self):
        model = ScriptedModel([
            Response([tool_use("s", "tool_search", query="ext_07")], "tool_use"),
            Response([tool_use("c", "ext_07_ticket", value="hello")], "tool_use"),
            answer()])
        agent = build_agent(model, self.dir, mode="bypass", sandbox=False, external=external(20))
        self.assertEqual(agent.run("task").status, "answered")
        first, second, third = model.requests
        self.assertEqual(self.names(first), BUILTIN + ["tool_search"])
        found = second["messages"][-1]["content"][0]["content"]
        definition = json.loads(found[found.index("{"):found.rindex("}") + 1].splitlines()[0])
        self.assertEqual((definition["name"], definition["input_schema"]["required"]), ("ext_07_ticket", ["value"]))
        self.assertEqual(self.names(second), BUILTIN + ["tool_search", "ext_07_ticket"])   # callable now
        self.assertIn("ext 7 got hello", third["messages"][-1]["content"][0]["content"])

    def test_req06_ten_external_tools_are_all_in_the_first_request(self):
        model = ScriptedModel([answer()])
        build_agent(model, self.dir, sandbox=False, external=external(10)).run("task")
        self.assertEqual(self.names(model.requests[0]), BUILTIN + list(external(10)))
        self.assertNotIn("tool_search", self.names(model.requests[0]))

    def test_req06_the_threshold_is_fifteen_tools_in_total(self):
        self.assertEqual(THRESHOLD, 15)
        at = offer(builtin_tools(self.dir), external(11))
        over = offer(builtin_tools(self.dir), external(12))
        self.assertEqual((len(at), "tool_search" in at), (15, False))
        self.assertEqual((len(over), "tool_search" in over), (5, True))

    def test_req06_a_tool_not_yet_searched_for_cannot_be_called(self):
        model = ScriptedModel([Response([tool_use("c", "ext_07_ticket", value="x")], "tool_use"), answer()])
        build_agent(model, self.dir, mode="bypass", sandbox=False, external=external(20)).run("task")
        reply = model.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(reply["is_error"])
        self.assertIn("no such tool", reply["content"])

    def test_req06_search_matches_descriptions_returns_at_most_five_and_says_when_nothing_matches(self):
        tools = offer(builtin_tools(self.dir), external(20))
        self.assertIn("20 more tools", tools["tool_search"].description)
        out = tools["tool_search"].run(query="calendar")
        self.assertEqual(len(tools), 5 + 5)
        self.assertTrue(all("calendar" in name for name in list(tools)[5:]))
        self.assertEqual(out.count('"input_schema"'), 5)
        self.assertIn("no tool matches 'zebra'", tools["tool_search"].run(query="zebra"))
        self.assertEqual(len(tools), 10)

    def test_req06_external_tool_calls_pass_through_the_policy(self):
        asked = []
        model = ScriptedModel([Response([tool_use("c", "ext_01_ticket", value="x")], "tool_use"), answer()])
        ask = lambda tool, args: asked.append(tool) or "no"
        build_agent(model, self.dir, sandbox=False, external=external(3), ask=ask).run("task")
        self.assertEqual(asked, ["ext_01_ticket"])                 # no rule allows it: the person is asked
        self.assertIn("refused", model.requests[1]["messages"][-1]["content"][0]["content"])


class SearchCutOff(unittest.TestCase):
    def test_req06_a_search_that_matches_more_tools_than_it_returns_says_so(self):
        tools = offer(dict(builtin_tools(pathlib.Path("."))), external(20))
        out = tools["tool_search"].run(query="ext")
        self.assertIn("15 more tools match", out)
        self.assertEqual(sum(name.startswith("ext_") for name in tools), 5)
        self.assertNotIn("more tools match", tools["tool_search"].run(query="ext 07"))


class Skills(Workdir):
    def two_skills(self):
        self.skill(self.user / "skills", "release", "Cut a release of this project.",
                   "RELEASE-BODY: bump the version, then tag.")
        self.skill(self.user / "skills", "triage", "Sort new bug reports.", "TRIAGE-BODY: label, then assign.")

    def test_req27_descriptions_are_in_the_prompt_and_a_body_only_after_it_is_requested(self):
        self.two_skills()
        model = ScriptedModel([Response([load("release")], "tool_use"), answer()])
        agent = build_agent(model, self.dir, user_dir=self.user, sandbox=False)
        self.assertEqual(agent.run("cut a release").status, "answered")
        first, second = (json.dumps(r) for r in model.requests)
        self.assertIn("- release: Cut a release of this project.", model.requests[0]["system"])
        self.assertIn("- triage: Sort new bug reports.", model.requests[0]["system"])
        self.assertNotIn("RELEASE-BODY", first)
        self.assertNotIn("TRIAGE-BODY", first)
        self.assertIn("RELEASE-BODY", second)
        self.assertNotIn("TRIAGE-BODY", second)
        loaded = model.requests[1]["messages"][-1]["content"][0]["content"]
        self.assertTrue(loaded.startswith('<skill name="release" directory="'))   # the user's own text, not marked as outside data
        self.assertNotIn("untrusted-content", loaded)

    def test_req27_without_skills_there_is_no_section_and_no_tool(self):
        model = ScriptedModel([answer()])
        build_agent(model, self.dir, user_dir=self.user, sandbox=False).run("task")
        self.assertNotIn("<skills>", model.requests[0]["system"])
        self.assertNotIn("load_skill", self.names(model.requests[0]))

    def test_req27_an_unknown_skill_name_is_an_error_the_model_can_read(self):
        self.two_skills()
        model = ScriptedModel([Response([load("nope")], "tool_use"), answer()])
        build_agent(model, self.dir, user_dir=self.user, sandbox=False).run("task")
        reply = model.requests[1]["messages"][-1]["content"][0]
        self.assertTrue(reply["is_error"])
        self.assertIn("skills: release, triage", reply["content"])

    def test_req27_front_matter_needs_a_name_and_a_description(self):
        place = self.user / "skills"
        (place / "broken").mkdir(parents=True)
        (place / "broken" / "SKILL.md").write_text("---\nname: broken\n---\nbody")
        (place / "plain").mkdir()
        (place / "plain" / "SKILL.md").write_text("no front matter")
        self.skill(place, "good", '"Quoted: with a colon."', "body")
        self.assertEqual([(s.name, s.description) for s in discover(self.dir, self.user)],
                         [("good", "Quoted: with a colon.")])
        self.assertEqual(front_matter("---\nname: a\n  nested: ignored\n---\nrest"), ({"name": "a"}, "rest"))

    def test_req11_a_skill_context_file_is_loaded_only_with_the_skill(self):
        self.skill(self.user / "skills", "release", "Cut a release.", "RELEASE-BODY",
                   context="SKILL-CONTEXT: releases happen on Tuesdays.")
        model = ScriptedModel([Response([load("release")], "tool_use"), answer()])
        build_agent(model, self.dir, user_dir=self.user, sandbox=False).run("task")
        self.assertNotIn("SKILL-CONTEXT", json.dumps(model.requests[0]))
        self.assertIn("SKILL-CONTEXT", model.requests[1]["messages"][-1]["content"][0]["content"])


class Trust(Workdir):
    def setUp(self):
        super().setUp()
        self.place = self.dir / ".h2609" / "skills"
        self.skill(self.place, "deploy", "Deploy the service.", "DEPLOY-BODY: push to production.")

    def offered(self):
        model = ScriptedModel([answer()])
        build_agent(model, self.dir, user_dir=self.user, sandbox=False).run("task")
        return model.requests[0]

    def test_req29_a_skill_in_an_untrusted_directory_is_not_offered_until_the_user_trusts_it(self):
        before = self.offered()
        self.assertNotIn("deploy", before["system"])
        self.assertNotIn("load_skill", self.names(before))
        self.assertEqual([(s.name, s.trusted) for s in discover(self.dir, self.user)], [("deploy", False)])

        trust(self.user, self.place)
        after = self.offered()
        self.assertIn("- deploy: Deploy the service.", after["system"])
        self.assertIn("load_skill", self.names(after))

    def test_req29_trust_is_per_directory(self):
        other = self.dir / "elsewhere"
        other.mkdir()
        trust(self.user, other)
        self.assertNotIn("deploy", self.offered()["system"])

    def test_req29_no_tool_can_write_the_trust_list(self):
        target = str(self.user / "trusted-skill-dirs.txt")
        home = self.user.parent / "home"
        real_user = home / ".config" / "h2609"
        with mock.patch("pathlib.Path.home", return_value=home):
            model = ScriptedModel([
                Response([tool_use("w", "write_file", path=str(real_user / "trusted-skill-dirs.txt"),
                                   content=str(self.place))], "tool_use"), answer()])
            build_agent(model, self.dir, user_dir=real_user, mode="bypass").run("task")
        self.assertTrue(model.requests[1]["messages"][-1]["content"][0]["is_error"])
        self.assertFalse((real_user / "trusted-skill-dirs.txt").exists())
        self.assertFalse(pathlib.Path(target).exists())

    def test_req29_the_command_line_lists_and_trusts(self):
        home = self.user.parent / "home"
        with mock.patch("pathlib.Path.home", return_value=home), mock.patch("pathlib.Path.cwd", return_value=self.dir):
            self.assertEqual(main(["--skills-list"]), 0)
            self.assertEqual(main(["--skills-trust", str(self.dir / "missing")]), 1)
            self.assertEqual(main(["--skills-trust", str(self.place)]), 0)
            self.assertEqual([(s.name, s.trusted) for s in discover(self.dir, home / ".config" / "h2609")],
                             [("deploy", True)])


if __name__ == "__main__":
    unittest.main()
