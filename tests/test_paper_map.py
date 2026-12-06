"""The paper map quotes the paper word for word and names code and tests that exist."""
import fnmatch
import pathlib
import re
import unittest

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
VERSION = "arXiv:2609.00006v1"
HERE = re.compile(r"^(REQ-\d\d(, REQ-\d\d)*|Deviation \((REQ-\d\d)\)(: .+)?|Condition not met: .+)$")


def squash(text):
    return re.sub(r"\s+", " ", text).strip()


def map_rows(text=None):
    text = (DOCS / "paper-map.md").read_text(encoding="utf-8") if text is None else text
    rows = []
    for line in text.splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) == 7 and re.fullmatch(r"(R\d+|MVH)\.\d+", cells[1]):
            rows.append(dict(zip(("clause", "paper", "here", "code", "tests"), cells[1:6])))
    return rows


def all_tests():
    names = []
    for suite in unittest.defaultTestLoader.discover(str(ROOT / "tests"), top_level_dir=str(ROOT / "tests")):
        stack = [suite]
        while stack:
            item = stack.pop()
            if isinstance(item, unittest.TestSuite):
                stack.extend(item)
            else:
                names.append(item.id())
    return names


def unresolved(rows, tests):
    """(clause, problem) for each code path or test name in ``rows`` that names nothing."""
    problems = []
    for row in rows:
        for path in filter(None, (p.strip() for p in row["code"].split(","))):
            if path != "—" and not (ROOT / path).is_file():
                problems.append((row["clause"], path))
        for name in filter(None, (n.strip() for n in row["tests"].split(","))):
            if name != "—" and not fnmatch.filter(tests, name):
                problems.append((row["clause"], name))
    return problems


class PaperMap(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.rows = map_rows()
        cls.tests = all_tests()
        cls.requirements = (DOCS / "requirements.md").read_text(encoding="utf-8")

    def test_the_pinned_version_is_the_same_in_every_document(self):
        for name in ("paper-map.md", "paper-section16.md", "requirements.md"):
            with self.subTest(document=name):
                text = (DOCS / name).read_text(encoding="utf-8")
                self.assertIn(VERSION, text)
                self.assertEqual(set(re.findall(r"arXiv:2609\.00006v\d+", text)), {VERSION})

    def test_every_recommendation_and_the_minimum_harness_have_rows(self):
        recs = {int(r["clause"][1:].split(".")[0]) for r in self.rows if r["clause"].startswith("R")}
        self.assertEqual(recs, set(range(1, 19)))
        self.assertTrue(any(r["clause"].startswith("MVH.") for r in self.rows))

    def test_clauses_are_unique(self):
        clauses = [r["clause"] for r in self.rows]
        self.assertEqual(len(clauses), len(set(clauses)))

    def test_every_quotation_is_in_the_verbatim_text(self):
        text = (DOCS / "paper-section16.md").read_text(encoding="utf-8")
        source = squash(text.split("\n## 16 ", 1)[1])
        for row in self.rows:
            with self.subTest(clause=row["clause"]):
                quote = re.fullmatch(r"\"(.+)\"", row["paper"])
                self.assertIsNotNone(quote, "the Paper cell is not a quotation")
                self.assertTrue(squash(quote.group(1)) in source, f"not in Section 16: {quote.group(1)}")

    def test_every_answer_names_a_defined_requirement_or_says_why_not(self):
        defined = set(re.findall(r"\*\*(REQ-\d\d)\*\*", self.requirements))
        for row in self.rows:
            with self.subTest(clause=row["clause"]):
                self.assertRegex(row["here"], HERE)
                self.assertLessEqual(set(re.findall(r"REQ-\d\d", row["here"])), defined)

    def test_a_deviation_is_stated_in_the_requirements(self):
        for row in self.rows:
            if row["here"].startswith("Deviation"):
                with self.subTest(clause=row["clause"]):
                    rec = row["clause"].split(".")[0]
                    self.assertIn(f"Deviation on {rec}:", self.requirements)

    def test_only_a_deviation_may_name_no_code_or_tests(self):
        for row in self.rows:
            with self.subTest(clause=row["clause"]):
                if not row["here"].startswith("Deviation"):
                    self.assertNotIn("—", (row["code"], row["tests"]))

    def test_every_code_path_and_test_name_exists(self):
        self.assertEqual(unresolved(self.rows, self.tests), [])

    def test_a_renamed_test_is_reported_with_its_clause(self):
        row = dict(self.rows[0], tests="test_harness.Loop.test_req01_renamed_away")
        self.assertEqual(unresolved([row], self.tests), [(row["clause"], "test_harness.Loop.test_req01_renamed_away")])


class RequirementsTrace(unittest.TestCase):
    """The trace in requirements.md names tests that exist."""

    def test_every_trace_entry_names_existing_tests(self):
        tests = all_tests()
        text = (DOCS / "requirements.md").read_text(encoding="utf-8")
        trace = text.split("## Trace", 1)[1]
        problems = []
        for line in trace.splitlines():
            cells = [c.strip() for c in line.split("|")]
            if len(cells) < 4 or not re.fullmatch(r"REQ-\d\d", cells[1]):
                continue
            module = None
            for ref in re.findall(r"`([^`]+)`", cells[2]):
                if ref.startswith("tests/"):
                    module = pathlib.Path(ref).stem
                    continue
                if not fnmatch.filter(tests, f"{module}.{ref}"):
                    problems.append((cells[1], f"{module}.{ref}"))
        self.assertEqual(problems, [])


if __name__ == "__main__":
    unittest.main()
