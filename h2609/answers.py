"""Answers about shell commands that are kept for a project: "always" and "never".

An answer is for one command line, character for character, in one work tree. It is kept in the user's own
directory, in a directory of its own that the file tools and commands in the sandbox can neither read nor write.
"""
from __future__ import annotations

import contextlib
import datetime
import fcntl
import json
import os
import pathlib

from .policy import name_on_disk

KINDS = {"id": int, "project": str, "command": str, "answer": str, "sandbox": bool}


def project_of(workdir: pathlib.Path) -> str:
    """The name of a work tree: its path without links and, on macOS, in the letter case it has on the disk."""
    return str(name_on_disk(pathlib.Path(workdir).resolve()))   # nothing in the directory has a say in this


class Answers:
    def __init__(self, user_dir: pathlib.Path):
        self.path = pathlib.Path(user_dir) / "answers" / "kept.jsonl"

    def entries(self) -> list[dict]:
        try:
            lines = self.path.read_text(encoding="utf-8").splitlines()
        except FileNotFoundError:
            return []
        except UnicodeDecodeError as error:
            raise ValueError(f"{self.path}: {error}") from None
        found = []
        for number, line in enumerate(lines, 1):
            try:
                entry = json.loads(line)
                if not all(type(entry[key]) is kind for key, kind in KINDS.items()) or entry["answer"] not in ("always", "never"):
                    raise TypeError
            except (ValueError, KeyError, TypeError, RecursionError):
                raise ValueError(f"{self.path}: line {number} is not an answer") from None
            found.append(entry)
        return found

    def for_project(self, project: str, sandboxed: bool) -> list[dict]:
        """The answers that count here. An "always" that was given with the sandbox on does not count without it."""
        return [e for e in self.entries() if e["project"] == project and (e["answer"] == "never" or sandboxed or not e["sandbox"])]

    def keep(self, project: str, command: str, answer: str, sandboxed: bool) -> dict:
        """Add an answer. It takes the place of an earlier one for the same line in the same project."""
        with self._locked() as lock:
            entries = self.entries()
            number = max([0, *map(int, lock.read().split()), *(e["id"] for e in entries)]) + 1
            lock.truncate(0)
            lock.write(f"{number}\n")   # the number of a deleted answer is not used again
            entry = {"id": number, "project": project, "command": command,
                     "answer": answer, "sandbox": sandboxed,
                     "time": datetime.datetime.now(datetime.timezone.utc).isoformat(timespec="seconds")}
            self._write([e for e in entries if (e["project"], e["command"]) != (project, command)] + [entry])
        return entry

    def forget(self, entry_id: int) -> dict:
        with self._locked():
            entries = self.entries()
            found = next((e for e in entries if e["id"] == entry_id), None)
            if found is None:
                raise KeyError(f"no answer with id {entry_id}")
            self._write([e for e in entries if e is not found])
        return found

    @contextlib.contextmanager
    def _locked(self):
        """Two sessions can be answered at the same time."""
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with open(self.path.with_suffix(".lock"), "a+") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            lock.seek(0)
            yield lock

    def _write(self, entries: list[dict]) -> None:
        new = self.path.with_suffix(".new")
        new.write_text("".join(json.dumps(e) + "\n" for e in entries), encoding="utf-8")
        new.chmod(0o600)
        os.replace(new, self.path)
