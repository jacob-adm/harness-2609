"""The documents against the program: options, links, files and examples."""
import json
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib
import unittest

from h2609 import __version__
from h2609.models import load_models
from h2609.policy import DEFAULT_POLICY, FLAGS, TEXT, load_rules

ROOT = pathlib.Path(__file__).resolve().parent.parent
PAGES = [ROOT / "README.md", ROOT / "CONTRIBUTING.md", ROOT / "SECURITY.md", *sorted((ROOT / "docs").glob("*.md"))]
HERE = re.compile(r"https://(?:github\.com/jacob-adm/harness-2609/blob/main|raw\.githubusercontent\.com/jacob-adm/harness-2609/main)/")


def anchors(text):
    heads = re.findall(r"^#+ (.+)$", re.sub(r"^```.*?^```", "", text, flags=re.S | re.M), re.M)
    return {re.sub(r"[^\w\- ]", "", h.lower()).strip().replace(" ", "-") for h in heads}


def blocks(page, language):
    return re.findall(rf"^```{language}\n(.*?)^```", page.read_text(encoding="utf-8"), re.S | re.M)


def h2609(*arguments):
    return subprocess.run([sys.executable, "-m", "h2609.cli", *arguments], cwd=ROOT, capture_output=True, text=True,
                          stdin=subprocess.DEVNULL).stdout


class Documents(unittest.TestCase):
    def test_every_link_to_this_repository_leads_somewhere(self):
        checked = 0
        for page in PAGES:
            for found in re.findall(r"\]\(([^)\s]+)\)|src=\"([^\"]+)\"", page.read_text(encoding="utf-8")):
                link = found[0] or found[1]
                base, link = (ROOT, HERE.sub("", link)) if HERE.match(link) else (page.parent, link)
                if link.startswith(("http:", "https:")):
                    continue
                with self.subTest(page=page.name, link=link):
                    path, _, anchor = link.partition("#")
                    target = base / path if path else page
                    self.assertTrue(target.exists())
                    if anchor:
                        self.assertIn(anchor, anchors(target.read_text(encoding="utf-8")))
                checked += 1
        self.assertGreater(checked, 50)

    def test_every_option_is_in_the_documents_and_every_option_there_exists(self):
        options = set(re.findall(r"--[a-z][a-z-]+", h2609("--help")))
        commands = (ROOT / "docs" / "commands.md").read_text(encoding="utf-8")
        self.assertEqual({o for o in options if not re.search(rf"{o}(?![\w-])", commands)}, set())
        for page in PAGES:
            for line in re.findall(r"h2609 --[^\n`]*", page.read_text(encoding="utf-8")):
                used = set(re.findall(r"(?<![\w-])--[a-z][a-z-]+", re.sub(r'"[^"]*"', "", line)))
                self.assertLessEqual(used, options, f"{page.name}: {line}")

    def test_the_version_is_the_same_everywhere(self):
        shown = h2609("--version")
        self.assertEqual(shown, f"h2609 {__version__}\n")
        self.assertIn(shown, blocks(ROOT / "README.md", "text"))
        self.assertIn(f"\nversion: {__version__}\n", (ROOT / "CITATION.cff").read_text(encoding="utf-8"))

    def test_the_examples_of_files_are_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            own = pathlib.Path(directory)
            models = [b for page in PAGES for b in blocks(page, "json") if '"models"' in b]
            self.assertTrue(models)
            for block in models:
                (own / "models.json").write_text(block)
                self.assertIn("my-local-model", load_models(own / "models.json")["models"])
            rules = [b for page in PAGES for b in blocks(page, "toml")]
            self.assertTrue(rules)
            for block in rules:
                (own / "policy.toml").write_text(block)
                self.assertEqual(len(load_rules(DEFAULT_POLICY, own / "policy.toml")),
                                 len(load_rules(DEFAULT_POLICY)) + len(tomllib.loads(block)["rule"]))
        for page in PAGES:
            for block in blocks(page, "json"):
                json.loads(block)

    def test_every_field_of_a_rule_is_described(self):
        text = (ROOT / "docs" / "permissions.md").read_text(encoding="utf-8")
        table = "\n".join(line.split("|")[1] for line in text.splitlines() if line.startswith("| `"))
        for field in {*TEXT, *FLAGS, "match", "no_match"}:
            self.assertIn(f"`{field}`", table)

    def test_the_pictures_show_no_path_of_the_machine_they_were_made_on(self):
        pictures = [*(ROOT / "docs").glob("screenshots/*.svg"), *(ROOT / "docs").glob("diagrams/*.svg")]
        self.assertEqual(len(pictures), 3)
        for picture in pictures:
            self.assertNotRegex(picture.read_text(encoding="utf-8"), r"/Users/|/private/|/tmp/|/var/folders")


if __name__ == "__main__":
    unittest.main()
