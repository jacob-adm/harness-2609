"""Find an edit's place when the search text differs from the file in whitespace only.

Used after an exact search found nothing, and only for models whose data says so. Whole lines are
compared, in two stages: first with equal indentation and runs of other whitespace treated as one
space, then with indentation ignored too. A stage that finds several places ends the search.
The replacement is written with the file's indentation, and lines the edit does not change keep
the file's own text. When the indentation cannot be worked out, nothing is changed.
"""
from __future__ import annotations

import difflib
import math


def _split(line: str) -> tuple[str, str]:
    """A line's indentation, and the rest with each run of whitespace as one space."""
    body = line.lstrip(" \t")
    return line[:len(line) - len(body)] if body.strip() else "", " ".join(body.split())


def _lines(text: str) -> list[str]:
    return text.removesuffix("\n").split("\n") if text else []


def _indent_map(search: list, found: list) -> dict[str, str] | None:
    """Search indentation to file indentation; None when one maps to two."""
    known: dict[str, str] = {}
    for (theirs, body), (ours, _) in zip(search, found):
        if body and known.setdefault(theirs, ours) != ours:
            return None
    return known


def _indent(wanted: str, known: dict[str, str], unit: int, style: set[str]) -> str:
    """The file's indentation for ``wanted``. Every known pair must give the same answer.

    ``style`` is the characters the file indents with; a matched line at column 0 does not show them.
    """
    if wanted in known:
        return known[wanted]
    answers = set()
    for theirs, ours in known.items():
        uses = set(ours) or style or set(wanted)
        if set(wanted + theirs) == {" "} and uses == {"\t"}:
            steps, rest = divmod(len(wanted) - len(theirs), unit)
            answers.add("\t" * (len(ours) + steps) if rest == 0 and len(ours) + steps >= 0 else None)
        elif set(wanted + theirs) == uses and len(uses) == 1:
            width = len(ours) + len(wanted) - len(theirs)
            answers.add((wanted + theirs + ours)[0] * width if width >= 0 else None)
        else:
            answers.add(None)
    if len(answers) != 1 or None in answers:
        raise ValueError("search string occurs 0 times exactly; one place matches when whitespace is "
                         "ignored, but the replacement's indentation does not fit it. Nothing was "
                         "changed. Copy the lines from the file with their indentation")
    return answers.pop()


def replace(text: str, search: str, replacement: str) -> tuple[str, str]:
    """The text after the edit, and what was ignored to find its place. ValueError if not unique."""
    file_lines = text.split("\n")
    ours = [_split(line) for line in file_lines]
    theirs = [_split(line) for line in _lines(search)]
    size = len(theirs)
    places: list[int] = []
    ignored = ""
    if any(body for _, body in theirs):
        starts = [i for i in range(len(ours) - size + 1)
                  if all(ours[i + k][1] == theirs[k][1] for k in range(size))]
        places, ignored = [i for i in starts if ours[i:i + size] == theirs], "spacing"
        if not places:
            places, ignored = starts, "indentation and spacing"
    if len(places) != 1:
        raise ValueError(f"search string occurs 0 times exactly and {len(places)} times when whitespace "
                         "is ignored; it must occur exactly once")
    at = places[0]
    known = _indent_map(theirs, ours[at:at + size])
    if known is None:
        raise ValueError("search string occurs 0 times exactly; one place matches when whitespace is "
                         "ignored, but its lines are nested differently. Nothing was changed")
    new_lines = _lines(replacement)
    new = [_split(line) for line in new_lines]
    unit = math.gcd(*(len(indent) for indent, _ in theirs + new)) or 1
    same = {}   # replacement line -> file line whose text it repeats
    for a, b, n in difflib.SequenceMatcher(None, [x[1] for x in theirs], [x[1] for x in new],
                                           autojunk=False).get_matching_blocks():
        same.update({b + k: a + k for k in range(n)})
    style = {line[0] for line in file_lines if line[:1] in (" ", "\t") and line.strip()}
    result = []
    for i, (indent, body) in enumerate(new):
        kept = same.get(i)
        if kept is not None and theirs[kept][0] == indent:
            result.append(file_lines[at + kept])
        elif not body:
            result.append("")
        else:
            source = file_lines[at + kept] if kept is not None else new_lines[i]
            result.append(_indent(indent, known, unit, style) + source.lstrip(" \t"))
    return "\n".join(file_lines[:at] + result + file_lines[at + size:]), ignored
