"""Scan a skill's files before the skill is offered, and name what was found.

The patterns are data, in skill_rules.toml. The scan looks for known signs in the text of the
files. It is not proof that a skill is safe: an instruction in plain words that no rule
describes passes.
"""
from __future__ import annotations

import hashlib
import os
import pathlib
import re
import stat
import tomllib
from dataclasses import dataclass

RULES = pathlib.Path(__file__).parent / "skill_rules.toml"
MAX_BYTES = 1_000_000
# Pictures and fonts are not text and not programs. Any other file that is not text is a finding.
MEDIA = (b"\x89PNG\r\n\x1a\n", b"\xff\xd8\xff", b"GIF87a", b"GIF89a", b"\x00\x01\x00\x00", b"OTTO", b"wOFF", b"wOF2")
MEDIA_NAMES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".ttf", ".otf", ".woff", ".woff2")
FINDER = b"\x00\x00\x00\x01Bud1"   # macOS writes .DS_Store into any folder that is opened


# Whichever opens first wins: a comment may hold a code fence, and a code block may show a comment.
BLOCKS = re.compile(r"(?ms)^ {0,3}(?P<fence>`{3,}|~{3,})[^\n]*\n.*?(?:^ {0,3}(?P=fence)[`~]*[ \t]*$|\Z)|(?P<comment><!--.*?(?:-->|\Z))")


class ScanRuleError(Exception):
    """The rule file is malformed or one of its examples disagrees with its rule."""


@dataclass(frozen=True)
class ScanRule:
    id: str
    pattern: re.Pattern
    reason: str
    comments: bool = False   # searched only in the HTML comments of Markdown files

    def search(self, text: str) -> re.Match | None:
        return self.pattern.search(hidden(text) if self.comments else text)


@dataclass(frozen=True)
class Finding:
    rule: str
    reason: str
    file: str
    line: int = 0

    def __str__(self) -> str:
        return printable(f"{self.file}{f':{self.line}' if self.line else ''}: {self.reason} [{self.rule}]")


def hidden(text: str) -> str:
    """Only the HTML comments of ``text``; the rest is blanked, so positions and lines still hold."""
    out, at = [], 0
    for block in BLOCKS.finditer(text):
        if block["comment"]:
            out += [re.sub(r"[^\n]", " ", text[at:block.start()]), block["comment"]]
            at = block.end()
    return "".join(out)


def printable(value: str) -> str:
    """``value`` with control and invisible characters shown as escapes: it is going to a terminal."""
    return "".join(c if c.isprintable() else c.encode("unicode_escape").decode("ascii") for c in value)


def load_scan_rules(path: pathlib.Path = RULES) -> tuple[ScanRule, ...]:
    try:
        tables = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8")).get("rule", [])
    except tomllib.TOMLDecodeError as error:
        raise ScanRuleError(f"{path}: {error}") from error
    rules = []
    for table in tables:
        name = table.get("id", "without an id")
        missing = {"id", "pattern", "reason", "match", "no_match"} - {k for k, v in table.items() if v}
        unknown = set(table) - {"id", "pattern", "reason", "comments", "match", "no_match"}
        if missing or unknown:
            raise ScanRuleError(f"{path}: rule {name}: missing {sorted(missing)}, unknown {sorted(unknown)}")
        try:
            pattern = re.compile(table["pattern"])
        except re.error as error:
            raise ScanRuleError(f"{path}: rule {name}: bad pattern: {error}") from error
        rule = ScanRule(name, pattern, table["reason"], table.get("comments", False))
        for example, expected in [(e, True) for e in table["match"]] + [(e, False) for e in table["no_match"]]:
            if bool(rule.search(example)) != expected:
                raise ScanRuleError(f"{path}: rule {name}: example {example!r} should "
                                    f"{'match' if expected else 'not match'}")
        rules.append(rule)
    return tuple(rules)


def _entries(directory: pathlib.Path):
    """Every link and file below ``directory``, in a fixed order, and any directory that cannot be listed.

    Links are not followed.
    """
    closed: list[OSError] = []
    for base, dirs, files in os.walk(directory, onerror=closed.append):
        dirs.sort()
        links = [d for d in dirs if (pathlib.Path(base) / d).is_symlink()]
        for name in sorted(files + links):
            yield pathlib.Path(base) / name
    yield from sorted(pathlib.Path(error.filename) for error in closed)


def _hash(path: pathlib.Path) -> str:
    with path.open("rb") as handle:
        return hashlib.file_digest(handle, "sha256").hexdigest()


def inspect(directory: pathlib.Path, rules: tuple[ScanRule, ...]) -> tuple[str, list[Finding]]:
    """A hash of everything in the skill directory, and what the scan found in it."""
    directory = pathlib.Path(directory).resolve()
    total, findings = hashlib.sha256(), []
    for path in _entries(directory):
        name = path.relative_to(directory).as_posix()
        try:
            content, found = _inspect_one(path, name, directory, rules)
        except (OSError, RuntimeError):   # RuntimeError: a loop of links, before Python 3.13
            content, found = "unreadable", [Finding("unreadable", "cannot be read", name)]
        if content:
            total.update(f"{name!r} {content}\n".encode("ascii", "backslashreplace"))
        findings += found
    return total.hexdigest(), findings


def _inspect_one(path: pathlib.Path, name: str, directory: pathlib.Path,
                 rules: tuple[ScanRule, ...]) -> tuple[str, list[Finding]]:
    info = path.lstat()
    if stat.S_ISLNK(info.st_mode):
        target = path.resolve(strict=True)   # a broken or looping link raises
        content = f"link {os.readlink(path)!r} {_hash(target) if target.is_file() else ''}"
        return content, ([] if target.is_relative_to(directory) else
                         [Finding("link-outside", "a link to a place outside the skill", name)])
    if not stat.S_ISREG(info.st_mode):
        return "special", [Finding("special-file", "not a regular file, or a directory that cannot be listed", name)]
    if info.st_size > MAX_BYTES:
        return _hash(path), [Finding("too-large", f"larger than {MAX_BYTES} bytes, not read", name)]
    data = path.read_bytes()
    if path.name == ".DS_Store" and data.startswith(FINDER):
        return "", []
    return hashlib.sha256(data).hexdigest(), _scan(name, data, rules)


def _scan(name: str, data: bytes, rules: tuple[ScanRule, ...]) -> list[Finding]:
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        if name.lower().endswith(MEDIA_NAMES) and (   # a script can begin like a picture
                data.startswith(MEDIA) or (data[:4] == b"RIFF" and data[8:12] == b"WEBP")):
            return []
        return [Finding("not-text", "a program, an archive or another file the scan cannot read", name)]
    found = []
    for rule in rules:
        hit = None if rule.comments and not name.lower().endswith((".md", ".markdown")) else rule.search(text)
        if hit:
            found.append(Finding(rule.id, rule.reason, name, text.count("\n", 0, hit.start()) + 1))
    return found
