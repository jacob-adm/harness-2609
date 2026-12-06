"""An edit changes the bytes it names and leaves the line endings of the rest alone."""
import pathlib
import random
import tempfile
import unittest

from h2609.memory import Inbox, memory_tool
from h2609.tools import builtin_tools


class LineEndings(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name).resolve()

    def edit(self, before: bytes, search: str, replace: str, match: str = "exact") -> bytes:
        (self.dir / "f").write_bytes(before)
        builtin_tools(self.dir, edit_match=match)["search_replace"].run(path="f", search=search, replace=replace)
        return (self.dir / "f").read_bytes()

    def test_req07_an_edit_keeps_crlf_and_added_lines_get_it(self):
        self.assertEqual(self.edit(b"a\r\nb\r\nc\r\n", "b", "x"), b"a\r\nx\r\nc\r\n")
        self.assertEqual(self.edit(b"a\r\nb\r\nc\r\n", "a\nb\n", "a\nx\ny\n"), b"a\r\nx\r\ny\r\nc\r\n")
        self.assertEqual(self.edit(b"a\r\nb", "b", "b\nc"), b"a\r\nb\r\nc")
        self.assertEqual(self.edit(b"a\r\nb\r\n", "a\r\nb", "a\r\nc"), b"a\r\nc\r\n")

    def test_req07_the_cascade_keeps_crlf(self):
        self.assertEqual(self.edit(b"if a:\r\n\tb  = 1\r\nc\r\n", "if a:\n    b = 1", "if a:\n    b = 2\n    d = 3", "fuzzy"),
                         b"if a:\r\n\tb = 2\r\n\td = 3\r\nc\r\n")

    def test_req07_mixed_endings_stay_as_they_are(self):
        self.assertEqual(self.edit(b"a\r\nb\nc\r\nd\n", "c", "x"), b"a\r\nb\nx\r\nd\n")
        self.assertEqual(self.edit(b"a\r\nb\nc\r\nd\n", "b\n", ""), b"a\r\nc\r\nd\n")

    def test_req07_a_file_with_lf_gets_no_carriage_return(self):
        self.assertEqual(self.edit(b"a\nb\n", "a\r\nb", "a\r\nc"), b"a\nc\n")

    def test_req07_random_edits_leave_every_other_line_byte_for_byte(self):
        pick = random.Random(2609)
        for _ in range(500):
            lines = [f"line {i};".encode() + pick.choice([b"\n", b"\r\n"]) for i in range(pick.randint(1, 8))]
            start = pick.randrange(len(lines))
            stop = pick.randint(start + 1, len(lines))
            search = b"".join(lines[start:stop]).decode().replace("\r\n", "\n")
            new = [f"new {i};\n" for i in range(pick.randint(0, 3))]
            after = self.edit(b"".join(lines), search, "".join(new))
            rest = b"".join(lines[:start]), b"".join(lines[stop:])
            with self.subTest(lines=lines, start=start, stop=stop, new=new):
                self.assertTrue(after.startswith(rest[0]) and after.endswith(rest[1]))
                middle = after[len(rest[0]):len(after) - len(rest[1])]
                self.assertEqual(middle.decode().replace("\r\n", "\n"), "".join(new))

    def test_req12_accepting_a_fact_keeps_the_context_files_endings(self):
        (self.dir / "AGENTS.md").write_bytes(b"# Rules\r\n\r\nBe brief.\r\n")
        user = self.dir / "user"
        user.mkdir()
        memory_tool(Inbox(user), self.dir).run(fact="Run make check.")
        after = Inbox(user).accept(1).read_bytes()
        self.assertTrue(after.startswith(b"# Rules\r\n\r\nBe brief.\r\n"))
        self.assertTrue(after.endswith(b"- Run make check.\r\n"))
        self.assertEqual(after.count(b"\n"), after.count(b"\r\n"))


if __name__ == "__main__":
    unittest.main()
