"""Acceptance tests for the contact log. Run from the folder that holds contacts.py."""
import csv
import datetime
import pathlib
import shutil
import subprocess
import sys
import tempfile
import unittest

APP = pathlib.Path.cwd() / "contacts.py"


class Contacts(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.folder = pathlib.Path(temporary.name)
        shutil.copy(APP, self.folder / "contacts.py")
        self.data = self.folder / "contacts.csv"

    def run_app(self, *arguments):
        return subprocess.run([sys.executable, "contacts.py", *arguments], cwd=self.folder, capture_output=True,
                              text=True, encoding="utf-8", stdin=subprocess.DEVNULL, timeout=20)

    def good(self, *arguments):
        done = self.run_app(*arguments)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.splitlines()

    def test_add_prints_a_line_and_writes_the_file(self):
        self.assertEqual(self.good("add", "Harbor Books", "interview", "--date", "2026-03-04", "--note", "Ask for Ana"),
                         ["Added 2026-03-04 Harbor Books"])
        with self.data.open(encoding="utf-8", newline="") as file:
            self.assertEqual(list(csv.reader(file)), [["date", "company", "how", "note"],
                                                      ["2026-03-04", "Harbor Books", "interview", "Ask for Ana"]])

    def test_add_uses_today_without_a_date(self):
        before = datetime.date.today().isoformat()
        line = self.good("add", "Harbor Books", "email")[0]
        self.assertIn(line, {f"Added {d} Harbor Books" for d in (before, datetime.date.today().isoformat())})

    def test_week_shows_its_contacts_and_what_is_left(self):
        self.good("add", "Northwind Bakery", "email", "--date", "2026-03-02")
        self.good("add", "Harbor Books", "interview", "--date", "2026-03-04")
        self.assertEqual(self.good("week", "--date", "2026-03-05"),
                         ["Week 2026-03-01 to 2026-03-07", "2026-03-02  Northwind Bakery  email",
                          "2026-03-04  Harbor Books  interview", "2 of 3, 1 to go"])

    def test_week_with_three_contacts_is_done(self):
        for day in ("02", "03", "04"):
            self.good("add", "Harbor Books", "email", "--date", f"2026-03-{day}")
        self.assertEqual(self.good("week", "--date", "2026-03-02")[-1], "3 of 3, done")

    def test_week_without_contacts(self):
        self.assertEqual(self.good("week", "--date", "2026-03-05"), ["Week 2026-03-01 to 2026-03-07", "0 of 3, 3 to go"])

    def test_weeks_are_listed_newest_first(self):
        self.good("add", "Harbor Books", "email", "--date", "2026-02-24")
        self.good("add", "Northwind Bakery", "email", "--date", "2026-03-02")
        self.assertEqual(self.good("weeks"), ["2026-03-01 to 2026-03-07  1 of 3", "2026-02-22 to 2026-02-28  1 of 3"])

    def test_weeks_without_contacts(self):
        self.assertEqual(self.good("weeks"), ["No contacts yet"])

    def test_a_wrong_date_is_refused(self):
        done = self.run_app("add", "Harbor Books", "email", "--date", "2026-02-30")
        self.assertEqual(done.returncode, 2)
        self.assertTrue(done.stderr.strip())
        self.assertFalse(self.data.exists())


if __name__ == "__main__":
    unittest.main()
