"""Split a shell command line into the simple commands it would run.

This is a reader for policy decisions, not a shell. It handles quoting,
command separators, pipelines, subshells, command substitution and a few
wrappers. Anything it cannot read with confidence raises ``Unparseable`` so
the caller can refuse to treat the command as understood.
"""
from __future__ import annotations

import re

OPERATOR = re.compile(r"[<>]&-|&>>|<<<|<<-|&>|>>|>&|>\||<>|<&|<<|>|<|;;&|;;|;&|\|\||\|&|&&|[;|&()\n]")
# A line may run without a question only if it is made of these parts alone (see plain).
_CONTROL = r"\x00-\x08\x0a-\x1f\x7f"
_PART = (r"[A-Za-z0-9_@%+=:,./~^*?\[\]!-]|'[^'" + _CONTROL + r"""]*'|"(?:[^"\\$`""" + _CONTROL + r"""]|\\[^\n]|\$[A-Za-z_]\w*|\$\?|\$(?=["|) /.,;:]))*\""""
         r"|\\[!-/:-@\[-`{-~ ]|\$[A-Za-z_]\w*|\$\?")
PLAIN_WORD = re.compile(f"(?:{_PART})(?:#|{_PART})*", re.ASCII)
PLAIN_REDIRECTION = re.compile(r"(?:(?:[12]?>>?|&>)[ \t]*/dev/null|2>&1|1?>&2)(?=[\s;|&]|\Z)", re.ASCII)
PLAIN_SEPARATOR = re.compile(r"&&|\|\||[;|\n]")
CONTINUED = re.compile(r"\$\\\n|[&|<>(;0-9]\\\n(?:\\\n)*[&|<>(;]")   # a line continued inside a sign
REDIRECTIONS = {"&>>", "<<<", "&>", ">>", ">&", ">|", "<>", "<&", ">", "<"}
ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*(\[[^]]*\])?\+?=")
ARITHMETIC = re.compile(r"\$\(\([\w\s+\-*/%<>=!&|^~?:,]*\)\)")
VARIABLE = re.compile(r"\$(?:[A-Za-z_]\w*|[0-9@*#?$!-]|\{[^{}$`'\"\\\s()<>;|&]*\})")
KEYWORDS = {"if", "then", "else", "elif", "fi", "do", "done", "while", "until", "for", "in",
            "case", "esac", "select", "{", "}", "!", "[[", "]]"}
# Programs that run the command in their arguments: the options that take a value, and those that take none.
PREFIXES = {
    "sudo": ("ughpCDRTUrt", "AbEeHiKklnPSsVv", {"user", "group", "host", "prompt", "chdir"}, set()),
    "doas": ("uC", "Lns", set(), set()),
    "env": ("uCP", "i0v", {"unset", "chdir"}, {"ignore-environment", "null", "debug"}),
    "nohup": ("", "", set(), set()),
    "nice": ("n", "0123456789", {"adjustment"}, set()),
    "command": ("", "pvV", set(), set()),
    "exec": ("a", "cl", set(), set()),
    "builtin": ("", "", set(), set()),
    "timeout": ("sk", "fpv", {"signal", "kill-after"}, {"foreground", "preserve-status", "verbose"}),
    "gtimeout": ("sk", "fpv", {"signal", "kill-after"}, {"foreground", "preserve-status", "verbose"}),
    "xargs": ("IJnPLdsEaRS", "0rtpxo", {"max-args", "max-procs", "delimiter", "arg-file", "max-chars"},
              {"null", "max-lines", "replace", "no-run-if-empty", "verbose", "interactive", "exit", "open-tty"}),
    "time": ("of", "palhv", {"output", "format"}, {"portability", "append", "verbose"}),
    "setsid": ("", "cfw", set(), {"ctty", "fork", "wait"}),
    "stdbuf": ("ioe", "", {"input", "output", "error"}, set()),
    "ionice": ("cnpPu", "t", {"class", "classdata"}, {"ignore"}),
    "caffeinate": ("tw", "dimsu", set(), set()),
}
SHELLS = {"sh", "bash", "zsh", "dash", "ksh", "ash", "rbash"}
REFUSED = {"eval", "source", "."}
PLACEHOLDER = "__SUBSTITUTION__"
INNER_SPACE = "␠"  # stands for white space inside one word, so patterns cannot read a word as several


class Unparseable(Exception):
    """The command cannot be split into simple commands with confidence."""


class Word(str):
    """A word as the program gets it, with what its quoting says about it."""
    bare = True         # no character of it was quoted
    name_bare = True    # no quoted character before the first "="
    operator = False    # a redirection sign, not a word
    computed = False    # the shell puts a value or file names into it
    may_be_option = False   # and the result could be an option, or more words than one


def text_of(words) -> str:
    """One simple command as text for pattern matching: words joined by one space.

    White space inside a word (it was quoted) is replaced, so ``-m 'push --force'``
    stays one argument and is not read as the words ``push`` and ``--force``.
    """
    return " ".join(re.sub(r"\s", INNER_SPACE, w) for w in words)


def plain(line: str) -> bool:
    """Whether a line is made only of plain words without braces, quoted text, $NAME, $?, ; && || | and line breaks, comments, and
    redirections that write no file.

    ``split`` reads much more of the shell's language, to find what a rule refuses. It cannot be relied on to
    find everything: the language has too many corners. So a rule can only allow a line that has none.
    """
    at, begins, spaced, open_ended = 0, True, True, False
    while at < len(line):
        if line[at] in " \t":
            at, spaced = at + 1, True
        elif spaced and line.startswith("\\\n", at):   # between two words; inside one it is not plain
            at += 2
        elif line[at] == "#" and (spaced or begins):
            end = line.find("\n", at)
            at = len(line) if end < 0 else end
        elif sign := PLAIN_SEPARATOR.match(line, at):
            if begins and sign.group() != "\n":
                return False
            open_ended = sign.group() in ("&&", "||", "|") or open_ended and begins
            at, begins, spaced = sign.end(), True, True
        elif not begins and spaced and (sign := PLAIN_REDIRECTION.match(line, at)):
            at, spaced = sign.end(), False
        elif (begins or spaced) and (word := PLAIN_WORD.match(line, at)):
            if begins and word.group() in KEYWORDS | {"function", "coproc", "time"}:
                return False
            at, begins, spaced, open_ended = word.end(), False, False, False
        else:
            return False
    return not open_ended


class _Reader:
    """Reads one command text from left to right, as the shell does."""

    def __init__(self, text: str, depth: int):
        if depth > 8:
            raise Unparseable("nesting too deep")
        if CONTINUED.search(text):
            raise Unparseable("a line continued inside a sign")
        self.text, self.depth, self.at, self.inner = text, depth, 0, []

    def commands(self, closing: bool = False) -> list[list[str]]:
        """The commands up to the end of the text, or up to the parenthesis that closes a substitution."""
        found, words, level = [], [], 0
        text = self.text
        while True:
            while text.startswith((" ", "\t", "\\\n"), self.at):
                self.at += 2 if text[self.at] == "\\" else 1
            if self.at >= len(text):
                if closing:
                    raise Unparseable("unbalanced parenthesis")
                break
            if text[self.at] == "#":   # a comment, to the end of the line
                end = text.find("\n", self.at)
                self.at = len(text) if end < 0 else end
                continue
            sign = OPERATOR.match(text, self.at)
            if sign and not text.startswith(("<(", ">("), self.at):
                sign = sign.group()
                if sign.startswith("<<") and sign != "<<<":
                    raise Unparseable("here-document; write files with the write_file tool")
                if text.startswith("((", self.at):
                    raise Unparseable("(( is read in more than one way")
                self.at += len(sign)
                if sign in (">&-", "<&-"):   # complete without a file
                    words += [_operator(sign[:2]), Word("-")]
                    continue
                if sign == "(" and words and ASSIGNMENT.fullmatch(words[-1]) and text[self.at - 2] == "=":
                    raise Unparseable("a list in an assignment")
                if sign in REDIRECTIONS:
                    words.append(_operator(sign))
                    continue
                if sign == ")" and closing and level == 0:
                    break
                level += (sign == "(") - (sign == ")")
                found += _simple(words, self.depth)
                words = []
                continue
            word = self.word()
            if closing and word == "case" and word.bare:
                raise Unparseable("case inside a substitution")
            if word == "=~" and word.bare:
                raise Unparseable("a regular expression in [[ ]] has its own quoting")
            # A number is part of the redirection after it only when nothing is between them.
            if re.fullmatch("[0-9]+", word) and word.bare and text.startswith(("<", ">"), self.at) \
                    and not text.startswith(("<(", ">("), self.at):
                word.operator = True
            words.append(word)
        found += _simple(words, self.depth)
        return found + self.inner

    def word(self) -> Word:
        text, out, quote, begun = self.text, [], "", self.at
        bare = name_bare = True
        computed = splits = leading = False

        def expansion(value: str) -> None:
            nonlocal computed, splits, leading
            computed = True
            splits |= not quote or "@" in value
            leading |= not "".join(out)
            out.append(value)

        while self.at < len(text):
            c = text[self.at]
            if quote == "'":
                self.at += 1
                if c == "'":
                    quote = ""
                else:
                    out.append(c)
                continue
            if not quote and (c in " \t\n;|&()" or c in "<>" and not (
                    self.at == begun and text.startswith(("<(", ">("), self.at))):
                break
            if c == "\\":
                following = text[self.at + 1:self.at + 2]
                self.at += 2
                if following == "\n":
                    continue
                bare, name_bare = False, name_bare and "=" in "".join(out)
                out.append(following if not quote or following in ('"', "\\", "$", "`") else "\\" + following)
                continue
            if c == '"' or c == "'" and not quote:
                quote = "" if quote else c
                bare, name_bare = False, name_bare and "=" in "".join(out)
                self.at += 1
                continue
            if not quote and text.startswith(("$'", '$"'), self.at):
                raise Unparseable("text in $'...' or $\"...\" is rewritten by the shell")
            if text.startswith(("$(", "<(", ">("), self.at) and (c == "$" or not quote):
                if text.startswith("$((", self.at):
                    sum_ = ARITHMETIC.match(text, self.at)
                    if not sum_:
                        raise Unparseable("$(( is read in more than one way")
                    self.at = sum_.end()
                else:
                    inside = _Reader(text, self.depth + 1)
                    inside.at = self.at + 2
                    self.inner += inside.commands(closing=True)
                    self.at = inside.at
                expansion(PLACEHOLDER)
                continue
            if c == "`":
                end = text.find("`", self.at + 1)
                if end < 0:
                    raise Unparseable("unbalanced backquote")
                body = text[self.at + 1:end]
                if "\\" in body:
                    raise Unparseable("a backslash inside backquotes")
                self.inner += split(body, self.depth + 1)
                self.at = end + 1
                expansion(PLACEHOLDER)
                continue
            if c == "$":
                value = VARIABLE.match(text, self.at)
                if value and not re.search(r"@[A-Za-z]\}$", value.group()):
                    self.at = value.end()
                    expansion(value.group())
                    continue
                if value or text.startswith(("${", "$["), self.at):
                    raise Unparseable("an expansion this reader does not know")
            if not quote and re.match(r"\{\}(?:[\s;|&()<>]|\Z)", text[self.at:self.at + 3]):   # at the end of a word it stays as it is
                out.append("{}")
                self.at += 2
                continue
            if not quote and c in "*?[{":
                computed = True
                leading |= not "".join(out)
                splits |= c == "{" and not "".join(out)
            out.append(c)
            self.at += 1
        if quote:
            raise Unparseable("unbalanced quote")
        word = Word("".join(out))
        word.bare, word.name_bare, word.computed = bare, name_bare, computed
        word.may_be_option = computed and (splits or leading or word.startswith("-"))
        return word


def _operator(sign: str) -> Word:
    word = Word(sign)
    word.operator = True
    return word


def _simple(words: list[Word], depth: int) -> list[list[str]]:
    """One simple command: its redirections are put last, where the shell also lets them stand."""
    plain, moved, i = [], [], 0
    while i < len(words):
        start = i
        if words[i].operator and re.fullmatch("[0-9]+", words[i]):
            i += 1
        if not words[i].operator:
            plain.append(words[i])
            i += 1
            continue
        if i + 1 >= len(words) or words[i + 1].operator:
            raise Unparseable("a redirection without a file")
        sign, target = words[i], words[i + 1]
        i += 2
        if sign in ("&>", "&>>") and i < len(words):
            raise Unparseable("words after &> or &>>, which some shells read as a new command")
        if not (sign in (">", ">>", "&>", "&>>") and target == "/dev/null" or sign == ">&" and re.fullmatch("[0-9]", target)):
            moved += words[start:i]
    return _unwrap(plain, moved, depth)


def split(command: str, _depth: int = 0) -> list[list[str]]:
    """The simple commands in ``command``, each as its list of words.

    Redirections are kept at the end of the word list (``>`` and the file name after it), so a
    pattern can tell ``echo hi`` from ``echo hi > file``; those that write no file
    (``2>&1``, ``> /dev/null``) are dropped. Variable assignments are
    listed as a command of their own: ``PATH=. ls`` is not the same as ``ls``.
    """
    return _Reader(command, _depth).commands()


def _unwrap(words: list[Word], moved: list[Word], depth: int) -> list[list[str]]:
    if words and words[0] == "[[" and any("[" in w and ("$(" in w or "`" in w) for w in words[1:]):
        raise Unparseable("[[ ]] can run what is in a quoted index")
    assigned = []
    while words and (words[0] in KEYWORDS and words[0].bare or ASSIGNMENT.match(words[0]) and words[0].name_bare):
        if not (words[0] in KEYWORDS and words[0].bare):
            assigned.append(words[0])
        words = words[1:]
    found = [assigned] if assigned else []
    if not words:
        return found + ([moved] if moved else [])
    head = words[0].rsplit("/", 1)[-1].lower()   # some file systems ignore the case of a program's name
    if words[0].computed and words[0] != "[":
        raise Unparseable("the command word is computed at run time")
    if head in REFUSED:
        raise Unparseable(f"{head} runs text this reader cannot see")
    if head in ("function", "coproc", "alias"):
        raise Unparseable(f"{head} gives a name to commands")
    found.append(words + moved)
    if head in SHELLS:
        text = _shell_text(words[1:])
        if text is not None:
            if text.computed and ("$" in text or PLACEHOLDER in text):
                raise Unparseable("the text of shell -c is computed at run time")
            found += split(text, depth + 1)
    elif head in PREFIXES:
        tail = _after_options(head, words[1:])
        if tail:
            found += _unwrap(tail, [], depth)
    elif head == "find":
        for i, word in enumerate(words):
            if word in ("-exec", "-execdir", "-ok", "-okdir"):
                tail = words[i + 1:]
                end = next((n for n, w in enumerate(tail) if w == ";" or w == "+" and n and tail[n - 1] == "{}"), len(tail))
                for w in tail[:1]:
                    if w == "{}":
                        raise Unparseable("find runs the files it finds")
                found += _unwrap(tail[:end], [], depth)
    return found


def _shell_text(words: list[Word]) -> Word | None:
    """The command text of ``sh -c``, also when -c is joined to other options."""
    given, i = False, 0
    while i < len(words) and words[i][:1] in ("-", "+") and words[i] not in ("-", "--"):
        if words[i].computed:
            raise Unparseable("a shell option is computed at run time")
        if not words[i].startswith("--"):
            given |= words[i][0] == "-" and "c" in words[i]
            i += len(re.findall("[oO]", words[i]))   # each takes a name
        elif words[i] in ("--rcfile", "--init-file"):
            i += 1
        i += 1
    if not given:
        return None
    i += i < len(words) and words[i] in ("-", "--")
    if i >= len(words):
        raise Unparseable("shell -c with no command text")
    return words[i]


def _after_options(head: str, words: list[Word]) -> list[Word]:
    """The command that a program such as ``env`` or ``timeout`` runs."""
    valued, flags, long_valued, long_flags = PREFIXES[head]
    i = 0
    while i < len(words) and (words[i].startswith("-") or head in ("env", "sudo") and "=" in words[i]):
        word = words[i]
        i += 1
        if word == "--":
            break
        if not word.startswith("-") or word == "-":
            continue
        if word.may_be_option:
            raise Unparseable(f"an option of {head} is computed at run time")
        if word.startswith("--"):
            name, joined, _ = word[2:].partition("=")
            if name in long_valued:
                i += not joined
            elif name not in long_flags:
                raise Unparseable(f"an option of {head} this reader does not know: {word}")
            continue
        for n, letter in enumerate(word[1:], 2):
            if letter in valued:
                i += n == len(word)
                break
            if letter not in flags:
                raise Unparseable(f"an option of {head} this reader does not know: {word}")
    while head == "env" and i < len(words) and "=" in words[i]:
        i += 1
    if head in ("timeout", "gtimeout"):   # the time comes first
        i += 1
    if i < len(words) and words[i].computed:
        raise Unparseable("the command word is computed at run time")
    return words[i:]


def behind_wrappers(words: list[str]) -> list[list[str]]:
    """For text that cannot be read: the words, and what is left without each leading assignment, keyword,
    wrapper and option. One of them begins with the command, if it is not hidden in another way."""
    found = []
    while words:
        found.append(words)
        head = words[0].rsplit("/", 1)[-1].lower()
        if not (head in KEYWORDS or head in PREFIXES or ASSIGNMENT.match(words[0]) or re.match(r"-|\d", words[0])):
            break
        words = words[1:]
    return found


def urls(words) -> list[str]:
    """The addresses among the words, also after an option as in --url=..., with scheme and host in small letters."""
    found = (re.search(r"(?:^|=)([A-Za-z][A-Za-z0-9+.-]*://[^/?#]*)(.*)", w, re.S) for w in words)
    return [m.group(1).lower() + m.group(2) for m in found if m]
