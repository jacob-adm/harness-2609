"""search_replace for models that get whitespace wrong, replayed from recorded calls."""
import json
import pathlib
import tempfile
import unittest

from h2609.cli import build_agent
from h2609.models import ModelError, load_models
from h2609.provider import ScriptedModel

CALLS = json.loads((pathlib.Path(__file__).parent / "fixtures" / "edit_failures.json").read_text())["calls"]
LANDS = {   # recorded call -> lines of the file after the edit that were not in it before
    0: ["\t\t\tq.items = q.items[1:]"],
    5: [" " * 24 + "else:", " " * 28 + "self.errors.append('negative count')", " " * 28 + "continue",
        " " * 20 + "out.append((name, count))"],
    6: ["\tdropped  int", "\tshut   bool"],
    7: ["\tdropped int", "\tshut bool"],
    8: ["\tdropped int", "\tshut   bool"],
    9: [" " * 24 + "else:"],
}


class FuzzyEdit(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = pathlib.Path(tmp.name).resolve()

    def edit(self, before, search, replace, info=None):
        """(result or error, file afterwards) from the tool an agent for this model is given."""
        model = ScriptedModel([])
        model.info = {"edit_match": "fuzzy"} if info is None else info
        target = self.dir / "file"
        target.write_text(before)
        try:
            result = build_agent(model, self.dir).tools["search_replace"].run(
                path="file", search=search, replace=replace)
        except ValueError as error:
            result = error
        return result, target.read_text()

    def test_req07_recorded_whitespace_failures_land_once_with_the_files_indentation(self):
        for number, added in LANDS.items():
            call = CALLS[number]
            with self.subTest(call=number):
                result, after = self.edit(call["before"], call["search"], call["replace"])
                self.assertRegex(str(result), r"^OK \(no exact match; matched one place ignoring")
                old = call["before"].split("\n")
                self.assertEqual([line for line in after.split("\n") if line not in old], added)
                if call["file"].endswith(".py"):
                    compile(after, call["file"], "exec")

    def test_req07_the_other_recorded_failures_still_change_nothing(self):
        for number, call in enumerate(CALLS):
            if number not in LANDS:
                with self.subTest(call=number):
                    result, after = self.edit(call["before"], call["search"], call["replace"])
                    self.assertIsInstance(result, ValueError)
                    self.assertEqual(after, call["before"])

    def test_req07_every_built_in_model_keeps_exact_matching(self):
        for name, info in load_models()["models"].items():
            for number in LANDS:
                with self.subTest(model=name, call=number):
                    call = CALLS[number]
                    result, after = self.edit(call["before"], call["search"], call["replace"], info)
                    self.assertRegex(str(result), "occurs 0 times; it must occur exactly once")
                    self.assertEqual(after, call["before"])

    def test_req07_an_ambiguous_match_changes_nothing_and_states_the_count(self):
        for before in ("a  = 1\nb\na   = 1\n", "\ta = 1\nb\n\t\ta = 1\n"):
            result, after = self.edit(before, "  a = 1", "  a = 2")
            self.assertRegex(str(result), "2 times when whitespace is ignored")
            self.assertEqual(after, before)

    def test_req07_equal_indentation_is_preferred_to_ignoring_it(self):
        result, after = self.edit("    a  = 1\na  = 1\n", "    a = 1\n", "    a = 2\n")
        self.assertIn("ignoring spacing", str(result))
        self.assertEqual(after, "    a = 2\na  = 1\n")

    def test_req07_lines_the_edit_repeats_keep_the_files_text(self):
        _, after = self.edit('\tx = "two  spaces"  \n\ty = 1\n', 'x = "two spaces"\ny = 1', 'x = "two spaces"\ny = 2')
        self.assertEqual(after, '\tx = "two  spaces"  \n\ty = 2\n')

    def test_req07_new_nesting_uses_the_files_tabs_even_from_column_zero(self):
        _, after = self.edit("all:  app\n\nclean:\n\trm app\n", "all: app", "all: app\n    strip app")
        self.assertEqual(after, "all:  app\n\tstrip app\n\nclean:\n\trm app\n")

    def test_req07_indentation_that_cannot_be_worked_out_changes_nothing(self):
        cases = [
            ("if a:\n    b  = 1\n", "if a:\nb = 1", "if a:\nb = 2"),                 # nesting lost in the search
            ("    if a:\n        b  = 1\n", "if a:\n        b = 1", "if a:\n    c = 1"),  # two answers
            ("if a:\n    b  = 1\n", "if a:\n    b = 1", "if a:\n\tb = 2"),            # tabs for a file of spaces
        ]
        for before, search, replace in cases:
            with self.subTest(search=search):
                result, after = self.edit(before, search, replace)
                self.assertIsInstance(result, ValueError)
                self.assertEqual(after, before)

    def test_req07_a_line_moved_one_level_out_is_placed(self):
        self.assertEqual(self.edit("    b  = 1\n", "    b = 1", "c = 1")[1], "c = 1\n")

    def test_req07_blank_search_text_matches_nothing(self):
        for search in ("   \n   ", " \t "):
            result, after = self.edit("a\n\nb\n", search, "x")
            self.assertIsInstance(result, ValueError)
            self.assertEqual(after, "a\n\nb\n")

    def test_req07_an_unknown_edit_match_is_an_error_at_load(self):
        path = self.dir / "models.json"
        path.write_text(json.dumps({"models": {"m": {"provider": "openai-compatible", "base_url": "http://localhost:1/v1", "context_window": 1,
                                                     "max_tokens": 1, "edit_match": "loose"}}}))
        with self.assertRaisesRegex(ModelError, "model m: edit_match must be one of exact, fuzzy"):
            load_models(path)


if __name__ == "__main__":
    unittest.main()
