"""A permission question shows the whole call, in an editor (REQ-25) and at a terminal (REQ-18)."""
import contextlib
import io
import os
import unittest
from unittest import mock

from h2609 import cli
from h2609.provider import Response, text, tool_use
from h2609.tools import Tool, builtin_tools
from tests.test_acp import Workdir

YES = {"outcome": "selected", "optionId": "yes"}
NO = {"outcome": "selected", "optionId": "no"}


class InAnEditor(Workdir):
    def ask(self, name, outcome=NO, **args):
        client, _ = self.local([Response([tool_use("c1", name, **args)], "tool_use"), Response([text("done")])],
                               on_permission=lambda c, request: outcome)
        _, session = client.open(self.dir)
        client.prompt(session, "go")
        self.assertEqual(len(client.permissions), 1)
        result = [u for u in client.updates if u["sessionUpdate"] == "tool_call_update"][-1]
        return client.permissions[0]["toolCall"]["content"], result["content"]

    def test_req25_an_edit_is_shown_as_a_difference_and_stays_with_the_result(self):
        (self.dir / "a.txt").write_bytes(b"one\r\ntwo\r\n")
        diff = {"type": "diff", "path": str(self.dir / "a.txt"), "oldText": "one\r\ntwo\r\n", "newText": "one\r\n2\r\n"}
        asked, result = self.ask("search_replace", YES, path="a.txt", search="two", replace="2")
        self.assertEqual(asked, [diff])
        self.assertEqual((self.dir / "a.txt").read_bytes().decode(), diff["newText"])
        self.assertEqual(result[0], diff)
        self.assertIn("OK", result[1]["content"]["text"])

    def test_req25_a_new_file_and_an_overwritten_one(self):
        asked, _ = self.ask("write_file", path="new.txt", content="x\n")
        self.assertEqual(asked, [{"type": "diff", "path": str(self.dir / "new.txt"), "oldText": None, "newText": "x\n"}])
        asked, result = self.ask("write_file", path="a.txt", content="x\n")
        self.assertEqual((asked[0]["oldText"], asked[0]["newText"]), ("alpha\n", "x\n"))
        self.assertEqual([c["type"] for c in result], ["content"])   # refused: nothing changed, so no difference
        self.assertEqual((self.dir / "a.txt").read_text(), "alpha\n")

    def test_req25_the_path_shown_is_the_file_a_link_leads_to(self):
        (self.dir / "link.txt").symlink_to("a.txt")
        asked, _ = self.ask("write_file", path="link.txt", content="x\n")
        self.assertEqual(asked[0]["path"], str(self.dir / "a.txt"))

    def test_req25_a_long_command_is_shown_to_its_end(self):
        command = "python3 run.py " + "x" * 5000 + " ```\n<!-- --> END"
        asked, _ = self.ask("bash", command=command)
        shown = asked[0]["content"]["text"]
        self.assertIn(command, shown)
        self.assertTrue(shown.startswith("````\n") and shown.endswith("\n````"), "the block can be closed from inside")

    def test_req25_an_edit_that_cannot_be_made_is_still_asked_about_and_says_so(self):
        asked, _ = self.ask("search_replace", path="a.txt", search="missing", replace="new words")
        self.assertIn("occurs 0 times", asked[0]["content"]["text"])
        self.assertIn("new words", asked[0]["content"]["text"])


class AtATerminal(Workdir):
    def ask(self, name, args, tools=None):
        out = io.StringIO()
        with mock.patch("sys.stdin.isatty", return_value=True, create=True), \
                mock.patch("builtins.input", return_value="n"), contextlib.redirect_stderr(out):
            self.assertEqual(cli.ask_at_terminal(name, args, tools or builtin_tools(self.dir)), "no")
        return out.getvalue()

    def test_req18_an_edit_is_shown_as_a_difference(self):
        shown = self.ask("search_replace", {"path": "a.txt", "search": "alpha", "replace": "beta"})
        self.assertIn("\n-alpha\n+beta\n", shown)
        self.assertIn("\n+x\n", self.ask("write_file", {"path": "new.txt", "content": "x\n"}))
        self.assertIn("no change", self.ask("write_file", {"path": "a.txt", "content": "alpha\n"}))

    def test_req18_a_pipe_is_asked_about_and_not_read(self):
        os.mkfifo(self.dir / "pipe")
        for name, args in (("write_file", {"content": "x"}), ("search_replace", {"search": "a", "replace": "b"})):
            with self.subTest(tool=name):
                self.assertIn("not a regular file", self.ask(name, {"path": "pipe", **args}))

    def test_req18_characters_that_hide_text_are_shown(self):
        shown = self.ask("bash", {"command": "rm x\x1b[2K\rls \u202e\u200b é"})
        self.assertIn(r"rm x\x1b[2K\rls \u202e\u200b é", shown)
        self.assertIn(r"+\x1b[8mhidden", self.ask("write_file", {"path": "n", "content": "\x1b[8mhidden"}))

    def test_req18_the_arguments_of_another_tool_are_shown(self):
        tools = {"send": Tool("send", "", {}, [], lambda **k: "")}
        shown = self.ask("send", {"path": "p", "to": "someone", "body": "all of it"}, tools)
        self.assertIn("someone", shown)
        self.assertIn("all of it", shown)

    def test_req07_the_preview_of_a_fuzzy_edit_is_the_edit(self):
        target = self.dir / "f.py"
        target.write_text("def f():\n        return 1\n")
        args = {"path": "f.py", "search": "def f():\n    return 1", "replace": "def f():\n    return 2"}
        tool = builtin_tools(self.dir, edit_match="fuzzy")["search_replace"]
        change = tool.preview(**args)
        tool.run(**args)
        self.assertEqual(target.read_text(), change.after)
        self.assertNotEqual(change.before, change.after)


if __name__ == "__main__":
    unittest.main()
