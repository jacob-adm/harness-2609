"""A per-run log of every tool call. Each entry carries the hash of the entry before it.

A changed, removed or reordered entry breaks the chain from that point on. Entries cut
from the end leave a valid, shorter chain, and the hashes after a change can be computed
again: to detect that, keep the final hash the run prints somewhere the run cannot write.
"""
from __future__ import annotations

import datetime
import hashlib
import json
import pathlib
import sys

GENESIS = "0" * 64
LONG = 2000


def _digest(previous: str, entry: dict) -> str:
    body = json.dumps(entry, sort_keys=True, separators=(",", ":"), ensure_ascii=True)
    return hashlib.sha256((previous + body).encode()).hexdigest()


def _summarise(value):
    """Arguments as logged: long strings are replaced by their length, hash and first characters."""
    if isinstance(value, dict):
        return {key: _summarise(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_summarise(item) for item in value]
    if isinstance(value, str) and len(value) > LONG:
        return {"length": len(value), "sha256": hashlib.sha256(value.encode("utf-8", "surrogatepass")).hexdigest(),
                "head": value[:200]}
    return value


class ActionLog:
    def __init__(self, path: pathlib.Path):
        self.path = pathlib.Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.path.touch()
        self.last = GENESIS
        self.seq = 0

    def record(self, kind: str, tool: str, args: dict | None = None, **fields) -> dict:
        """Append one entry. ``kind`` is "decision" (before a call) or "result" (after it ran)."""
        self.seq += 1
        entry = {"seq": self.seq, "time": datetime.datetime.now(datetime.timezone.utc).isoformat(),
                 "kind": kind, "tool": tool, "args": _summarise(args or {}), **fields, "prev": self.last}
        entry["hash"] = self.last = _digest(entry["prev"], entry)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(entry, sort_keys=True) + "\n")
        return entry


def verify(path: pathlib.Path) -> tuple[bool, str]:
    """Whether the log at ``path`` is an unbroken chain, and a sentence saying what was found."""
    previous, count = GENESIS, 0
    for number, line in enumerate(pathlib.Path(path).read_text(encoding="utf-8").splitlines(), 1):
        try:
            entry = json.loads(line)
            if json.dumps(entry, sort_keys=True) != line:   # such as a name given twice, of which only one is checked
                return False, f"line {number} is not written as this harness writes it"
            claimed = entry.pop("hash")
        except (ValueError, KeyError, AttributeError):
            return False, f"line {number} is not a log entry"
        if entry.get("prev") != previous or entry.get("seq") != number or _digest(previous, entry) != claimed:
            return False, f"the chain breaks at line {number}"
        previous, count = claimed, number
    return True, f"{count} entries, unbroken; final hash {previous}"


if __name__ == "__main__":
    ok, message = verify(pathlib.Path(sys.argv[1]))
    print(message)
    raise SystemExit(0 if ok else 1)
