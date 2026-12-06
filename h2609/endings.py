"""Change part of a text file without touching the line endings of the rest."""
from __future__ import annotations

import os.path
import pathlib


def plain(text: str) -> str:
    """The text with CRLF as LF, which is how the model sees it."""
    return text.replace("\r\n", "\n")


def read(path: pathlib.Path) -> str:
    """The file's text with its line endings as they are."""
    return path.read_bytes().decode("utf-8")


def restore(raw: str, after: str) -> str:
    """``after``, an edit of ``plain(raw)``, with the file's own endings outside the edited span.

    New lines in the span end as the line where the span starts does, or the line before it when
    that one has no ending.
    """
    before = plain(raw)
    if before == raw:
        return after
    head = len(os.path.commonprefix([before, after]))
    tail = len(os.path.commonprefix([before[head:][::-1], after[head:][::-1]]))
    ends = [line.endswith("\r") for line in raw.split("\n")[:-1]]
    first = before.count("\n", 0, head)
    last = before.count("\n", 0, len(before) - tail)
    crlf = ends[min(first, len(ends) - 1)]

    def write(text: str, endings: list[bool]) -> str:
        parts = text.split("\n")
        return "".join(p + ("\r\n" if e else "\n") for p, e in zip(parts, endings)) + parts[-1]

    middle = after[head:len(after) - tail]
    return (write(before[:head], ends[:first]) + write(middle, [crlf] * middle.count("\n"))
            + write(before[len(before) - tail:], ends[last:]))


def write(path: pathlib.Path, raw: str, after: str) -> None:
    path.write_bytes(restore(raw, after).encode("utf-8"))
