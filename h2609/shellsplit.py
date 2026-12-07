"""Split a shell command line into the simple commands it would run.

This is a reader for policy decisions, not a shell. It handles quoting,
command separators, pipelines, subshells, command substitution and a few
wrappers. Anything it cannot read with confidence raises ``Unparseable`` so
the caller can refuse to treat the command as understood.
"""
from __future__ import annotations

import re
import shlex

SEPARATOR = re.compile(r"[;|&()]+")
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\[[^]]*\])?\+?=")
# A redirection that writes no file: to /dev/null, or from one descriptor to another. A digit before
# it is part of it only at the start of a word.
NO_FILE = re.compile(r"(?:(?:(?<![^\s;|&()])\d|&)?>>?[ \t]*/dev/null|(?:(?<![^\s;|&()])\d)?>&\d)(?=[\s;|&()<>]|$)")
KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "in",
            "case", "esac", "select", "function", "{", "}", "!", "time", "[[", "]]"}
PREFIXES = {"sudo", "doas", "env", "nohup", "nice", "command", "exec", "xargs", "builtin", "timeout"}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh"}
REFUSED = {"eval", "source", "."}
PLACEHOLDER = "__SUBSTITUTION__"
INNER_SPACE = "␠"  # stands for white space inside one word, so patterns cannot read a word as several


class Unparseable(Exception):
    """The command cannot be split into simple commands with confidence."""


def text_of(words) -> str:
    """One simple command as text for pattern matching: words joined by one space.

    White space inside a word (it was quoted) is replaced, so ``-m 'push --force'``
    stays one argument and is not read as the words ``push`` and ``--force``.
    """
    return " ".join(re.sub(r"\s", INNER_SPACE, w) for w in words)


def _close(text: str, start: int) -> int:
    """Index of the parenthesis that closes the one before ``start``."""
    depth, i, quote = 1, start, ""
    while i < len(text):
        c = text[i]
        if c == "\\":
            i += 2
            continue
        if quote:
            quote = "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "(":
            depth += 1
        elif c == ")":
            depth -= 1
            if depth == 0:
                return i
        i += 1
    raise Unparseable("unbalanced parenthesis")


def _lift(text: str) -> tuple[str, list[str]]:
    """Take command substitutions out of ``text``. Returns the rest and the inner commands."""
    out, inner, i, quote = [], [], 0, ""
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            if text[i + 1:i + 2] != "\n":   # the shell removes a backslash and the line break after it
                out.append(text[i:i + 2])
            i += 2
            continue
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == "'" and not quote:
            quote = "'"
        elif c == '"':
            quote = "" if quote else '"'
        elif not quote and text[i:i + 2] in ("$'", '$"'):
            raise Unparseable("text in $'...' or $\"...\" is rewritten by the shell")
        elif text.startswith("$(", i) and not text.startswith("$((", i):
            end = _close(text, i + 2)
            inner.append(text[i + 2:end])
            out.append(PLACEHOLDER)
            i = end + 1
            continue
        elif c == "`":
            end = text.find("`", i + 1)
            if end < 0:
                raise Unparseable("unbalanced backquote")
            inner.append(text[i + 1:end])
            out.append(PLACEHOLDER)
            i = end + 1
            continue
        elif not quote and (dropped := NO_FILE.match(text, i)):
            out.append(" ")
            i = dropped.end()
            continue
        elif c == "\n" and not quote:
            c = ";"
        elif text.startswith("<<", i) and not quote and not text.startswith("<<<", i):
            raise Unparseable("here-document; write files with the write_file tool")
        out.append(c)
        i += 1
    if quote:
        raise Unparseable("unbalanced quote")
    return "".join(out), inner


def split(command: str, _depth: int = 0) -> list[list[str]]:
    """The simple commands in ``command``, each as its list of words.

    Redirections stay in the word list (``>`` and the file name after it), so a
    pattern can tell ``echo hi`` from ``echo hi > file``; those that write no file
    (``2>&1``, ``> /dev/null``) are dropped. Variable assignments are
    listed as a command of their own: ``PATH=. ls`` is not the same as ``ls``.
    """
    if _depth > 8:
        raise Unparseable("nesting too deep")
    rest, inner = _lift(command)
    lexer = shlex.shlex(rest, posix=True, punctuation_chars=";|&()<>")
    lexer.whitespace_split = True
    lexer.commenters = ""
    try:
        tokens = list(lexer)
    except ValueError as error:
        raise Unparseable(str(error)) from error
    commands: list[list[str]] = []
    current: list[str] = []
    for token in tokens + [";"]:
        if SEPARATOR.fullmatch(token):
            commands += _unwrap(current, _depth)
            current = []
        else:
            current.append(token)
    for text in inner:
        commands += split(text, _depth + 1)
    return commands


def _unwrap(words: list[str], depth: int) -> list[list[str]]:
    assigned = []
    while words and (words[0] in KEYWORDS or ASSIGNMENT.match(words[0])):
        if words[0] not in KEYWORDS:
            assigned.append(words[0])
        words = words[1:]
    found = [assigned] if assigned else []
    if not words:
        return found
    head = words[0].rsplit("/", 1)[-1]
    if "$" in words[0] or PLACEHOLDER in words[0]:
        raise Unparseable("the command word is computed at run time")
    if head in REFUSED:
        raise Unparseable(f"{head} runs text this reader cannot see")
    found.append(words)
    if head in SHELLS and "-c" in words[1:]:
        position = words.index("-c", 1)
        if position + 1 >= len(words):
            raise Unparseable("shell -c with no command text")
        found += split(words[position + 1], depth + 1)
    elif head in PREFIXES:
        tail = words[1:]
        while tail and (tail[0].startswith("-") or ASSIGNMENT.match(tail[0]) or tail[0].isdigit()):
            tail = tail[1:]
        found += _unwrap(tail, depth)
    return found


def urls(words) -> list[str]:
    return [w for w in words if re.match(r"[A-Za-z][A-Za-z0-9+.-]*://", w)]
