"""The requirements document covers every recommendation of the paper."""
import pathlib
import re
import unittest

DOC = pathlib.Path(__file__).resolve().parent.parent / "docs" / "requirements.md"
STATUSES = ("Adopted", "Adopted with a deviation", "Not adopted")


def recommendation_rows():
    rows = []
    for line in DOC.read_text(encoding="utf-8").splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) >= 6 and re.fullmatch(r"R\d+(, R\d+)*", cells[1]):
            rows.append(cells[1:5])
    return rows


class RequirementsDoc(unittest.TestCase):
    def test_every_recommendation_has_a_row(self):
        seen = {int(n) for row in recommendation_rows() for n in re.findall(r"R(\d+)", row[0])}
        self.assertEqual(seen, set(range(1, 19)))

    def test_every_row_has_a_requirement_a_test_and_a_status(self):
        for rec, requirement, test, status in recommendation_rows():
            with self.subTest(rec=rec, requirement=requirement[:12]):
                self.assertRegex(requirement, r"^\*\*REQ-\d\d\*\*")
                self.assertTrue(test)
                self.assertIn(status, STATUSES)

    def test_requirement_ids_are_unique_and_unbroken(self):
        ids = [int(n) for n in re.findall(r"\*\*REQ-(\d\d)\*\*", DOC.read_text(encoding="utf-8"))]
        self.assertEqual(ids, sorted(set(ids)))
        self.assertEqual(sorted(ids), list(range(1, len(ids) + 1)))


if __name__ == "__main__":
    unittest.main()
