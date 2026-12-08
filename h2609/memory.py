"""Durable facts, reviewed by a person before they reach a context file.

The model can only propose. A proposal is one line in an inbox file under the user's
configuration directory, which no tool can write and no session loads. A person lists the
inbox and accepts or rejects each entry; an accepted fact is appended to the context file
at the root of the repository it was proposed in, and is loaded from the next session on.
"""
from __future__ import annotations

import datetime
import json
import pathlib
import re

from . import endings
from .context import NAMES, repository_root
from .tools import Tool

HEADING = "## Remembered facts"
MAX_FACT = 500


class Inbox:
    def __init__(self, user_dir: pathlib.Path):
        self.path = pathlib.Path(user_dir) / "memory-inbox.jsonl"

    def entries(self) -> list[dict]:
        if not self.path.is_file():
            return []
        entries = []
        for number, line in enumerate(self.path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
            if line.strip():
                try:
                    entry = json.loads(line)
                    if not (isinstance(entry["id"], int) and isinstance(entry["fact"], str) and isinstance(entry["root"], str)):
                        raise TypeError
                except (ValueError, KeyError, TypeError):
                    raise ValueError(f"{self.path}: line {number} is not a proposal") from None
                entries.append(entry)
        return entries

    def _write(self, entries: list[dict]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")

    def propose(self, fact: str, cwd: pathlib.Path) -> dict:
        fact = " ".join(str(fact).split())   # one line: a fact cannot add headings or sections
        if not fact:
            raise ValueError("the fact is empty")
        if len(fact) > MAX_FACT:
            raise ValueError(f"a fact is at most {MAX_FACT} characters")
        entries = self.entries()
        entry = {"id": max((e["id"] for e in entries), default=0) + 1, "fact": fact,
                 "root": str(repository_root(pathlib.Path(cwd))),
                 "time": datetime.datetime.now(datetime.timezone.utc).isoformat()}
        self._write(entries + [entry])
        return entry

    def _take(self, entry_id: int) -> dict:
        entries = self.entries()
        found = [e for e in entries if e["id"] == entry_id]
        if not found:
            raise KeyError(f"no proposal with id {entry_id}")
        self._write([e for e in entries if e["id"] != entry_id])
        return found[0]

    def reject(self, entry_id: int) -> dict:
        return self._take(entry_id)

    def accept(self, entry_id: int) -> pathlib.Path:
        """Append the fact to the repository's context file and remove it from the inbox."""
        entry = next((e for e in self.entries() if e["id"] == entry_id), None)
        if entry is None:
            raise KeyError(f"no proposal with id {entry_id}")
        root = pathlib.Path(entry["root"])
        target = next((root / name for name in NAMES if (root / name).is_file()), root / NAMES[0])
        try:
            raw = endings.read(target) if target.is_file() else ""
        except UnicodeDecodeError as error:
            raise ValueError(f"{target}: {error}") from error
        lines = endings.plain(raw).rstrip("\n").split("\n") if raw.strip() else []
        headings = _headings(lines)
        start = next((n + 1 for n, title in headings if title == HEADING), None)
        if start is None:
            lines += ["", HEADING, ""] if lines else [HEADING, ""]
            start = len(lines) - 1
        stop = next((n for n, _ in headings if n >= start), len(lines))
        section = "\n".join(lines[start:stop]).strip("\n")
        lines[start:stop] = ["", *([section] if section else []), f"- {entry['fact']}", ""]
        endings.write(target, raw, "\n".join(lines).rstrip("\n") + "\n")
        self._take(entry_id)
        return target


def _headings(lines: list[str]) -> list[tuple[int, str]]:
    """The headings of the first two levels with their line numbers, without those in code blocks."""
    found, fence = [], ""
    for n, line in enumerate(lines):
        mark = re.match(r" {0,3}(`{3,}|~{3,})(.*)", line)
        if fence:
            if mark and mark[1].startswith(fence) and not mark[2].strip():
                fence = ""
        elif mark and not (mark[1][0] == "`" and "`" in mark[2]):
            fence = mark[1]
        elif title := re.fullmatch(r"\ufeff?(#{1,2})[ \t]+(.*?)(?:[ \t]+#+)?[ \t]*", line):
            found.append((n, f"{title[1]} {title[2]}"))
    return found


def memory_tool(inbox: Inbox, cwd: pathlib.Path) -> Tool:
    def propose(fact: str) -> str:
        entry = inbox.propose(fact, cwd)
        return (f"proposal {entry['id']} recorded for review. It is not part of any session "
                "until a person accepts it.")
    return Tool("propose_memory",
                "Propose one durable fact about this repository for later sessions, such as a build "
                "command or a convention. A person reviews proposals; you cannot accept one.",
                {"fact": {"type": "string", "description": "One sentence, at most 500 characters."}},
                ["fact"], propose)
