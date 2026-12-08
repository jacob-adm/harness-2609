"""What a person is shown before they allow a call: the whole of it."""
from __future__ import annotations

import difflib
import json

from .policy import FILE_TOOLS


def visible(text: str) -> str:
    """The text with characters that a screen would hide or act on written as escapes."""
    return "".join(c if c.isprintable() or c in "\n\t" else c.encode("unicode_escape").decode() for c in text)


def scope(tool: str) -> str:
    """What the answer "for this session" covers."""
    if tool == "bash":
        return "this exact command"
    return "this tool on this file" if tool in FILE_TOOLS else "every call of this tool"


KEPT = ("An answer for this project is kept for exactly this command line. It also covers what the command runs, "
        "such as a script or tests, after that has changed.")


def describe(name: str, args: dict, tools: dict):
    """``(change, None)`` for an edit that can be made, else ``(None, text)`` with the whole call."""
    problem = ""
    preview = getattr(tools.get(name), "preview", None)
    if preview is not None:
        try:
            return preview(**args), None
        except Exception as error:   # the question is still asked, and says why there is no difference to show
            problem = f"The change cannot be shown: {error}\n"
    if name == "bash":
        return None, visible(str(args.get("command", "")))
    return None, visible(problem + json.dumps(args, indent=2, ensure_ascii=False))


def difference(change) -> str:
    """A change as a unified diff for a terminal."""
    before = [] if change.before is None else change.before.split("\n")
    lines = difflib.unified_diff(before, change.after.split("\n"), "now" if before else "no file", "after", lineterm="")
    return visible("\n".join([str(change.path), *lines]) if before != change.after.split("\n")
                   else f"{change.path}\n(no change)")
