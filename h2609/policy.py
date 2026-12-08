"""Policy as data: rules loaded from a file decide every tool call.

Rules judge the text of a command or the path of a file. They are not a
security boundary: a program started through an interpreter is not inspected.
"""
from __future__ import annotations

import fnmatch
import glob
import os
import pathlib
import re
import sys
import tomllib
import unicodedata
from dataclasses import dataclass, replace
from typing import Callable

from . import shellsplit

MODES = ("plan", "default", "bypass")
EFFECTS = ("allow", "ask", "deny")
WRITE_TOOLS = ("write_file", "search_replace")
FILE_TOOLS = ("read_file", *WRITE_TOOLS)
TOOLS = ("*", "bash", *FILE_TOOLS, "tool_search", "load_skill", "propose_memory")   # and mcp__<server>__<tool>
TEXT, FLAGS = ("id", "tool", "effect", "reason", "command", "url", "path", "raw"), ("floor", "read_only", "network", "sandbox", "expansions", "common")
DEFAULT_POLICY = pathlib.Path(__file__).parent / "default_policy.toml"


class PolicyError(Exception):
    """A policy file is malformed or one of its examples disagrees with its rule."""


@dataclass(frozen=True)
class Unit:
    """One thing a rule can judge: a simple command, a whole command line, or a file path."""
    words: tuple[str, ...] | None = None
    raw: str | None = None
    path: str | None = None


def same_file_text(path: str) -> str:
    """A path in one form for every spelling that a file system may take for the same file: without
    regard to the case of letters or to how accents are written. Used to refuse, never to allow."""
    return unicodedata.normalize("NFC", unicodedata.normalize("NFC", path).casefold())


def real_path(path: str | pathlib.Path) -> pathlib.Path:
    """The path with links followed. On macOS one directory has several names without any link, such as
    /System/Volumes/Data/Users for /Users; the system is asked for the usual one."""
    path = pathlib.Path(path).resolve()
    if sys.platform != "darwin":
        return path
    # A file can have several equal names (hard links), a directory has one. /.vol names files by number.
    known = path if path.parts[1:2] == (".vol",) else path.parent
    while not os.path.exists(known) and known != known.parent:   # False too where the user may not look
        known = known.parent
    return name_on_disk(known) / path.relative_to(known)


def name_on_disk(path: pathlib.Path) -> pathlib.Path:
    """On macOS the system's own name for a path without links that exists, in the letter case it has on the disk."""
    if sys.platform != "darwin":
        return path
    import fcntl
    try:
        handle = os.open(path, getattr(os, "O_EVTONLY", 0x8000) | os.O_NONBLOCK)
    except OSError:
        return path
    try:
        return pathlib.Path(os.fsdecode(fcntl.fcntl(handle, fcntl.F_GETPATH, b"\0" * 1024).split(b"\0")[0]))
    except OSError:
        return path
    finally:
        os.close(handle)


def file_path(path: str, workdir: pathlib.Path) -> pathlib.Path:
    """The file a path in a tool call names. The policy, the question and the file tools all use this."""
    p = pathlib.Path(os.path.expanduser(path))
    return p if p.is_absolute() else pathlib.Path(workdir) / p


def spellings(pattern: str) -> set[str]:
    """A path pattern as written, and with the links in its fixed part followed, as they are in a unit's path."""
    pattern = os.path.expanduser(pattern)
    parts = pattern.split("/")
    fixed = next((n for n, part in enumerate(parts) if glob.has_magic(part)), len(parts))
    followed = glob.escape(str(real_path("/".join(parts[:fixed]) or "/")))
    return {pattern, "/".join([followed.rstrip("/"), *parts[fixed:]])}


@dataclass(frozen=True)
class Rule:
    id: str
    tool: str = "*"            # "*" is tool-wide; a tool name is tool-specific
    effect: str = "deny"
    floor: bool = False        # in force in every mode, bypass included
    read_only: bool = False    # an allow rule that may also be used in plan mode
    network: bool = False      # a command this rule matches may use the network
    sandbox: bool = False      # an allow rule used only when commands run in the sandbox
    expansions: bool = False   # an allow rule that also accepts words the shell may turn into options
    common: bool = False       # an allow rule for a common command, in force only where those are wanted
    command: re.Pattern | None = None   # searched in one simple command (shellsplit.text_of)
    url: re.Pattern | None = None       # searched in each URL among a simple command's words
    path: str | None = None             # glob matched against the absolute path of a file tool
    raw: re.Pattern | None = None       # searched in the whole command line as written
    reason: str = ""
    level: str = "file"        # "file" or "session"
    answer: bool = False       # an answer for exactly this call: its path is taken as it is

    def matches(self, tool: str, unit: Unit) -> bool:
        if self.tool not in ("*", tool):
            return False
        if self.effect == "allow" and not self.expansions and (self.command or self.url) \
                and any(getattr(word, "may_be_option", False) for word in unit.words or ()):
            return False   # with a file named -delete, "find *" deletes
        if self.command is not None:
            return unit.words is not None and any(self.command.search(text) for text in self._texts(unit.words))
        if self.url is not None:   # to allow a command, the rule must cover every address in it
            found = [bool(self.url.search(u)) for u in shellsplit.urls(unit.words or ())]
            return bool(found) and (all(found) if self.effect == "allow" else any(found))
        if self.path is not None:
            if unit.path is None:
                return False
            # An answer was given for one file, wherever a link leads later.
            patterns = spellings(self.path) if not self.answer else (self.path,)
            return any(fnmatch.fnmatchcase(unit.path, p) or self.effect != "allow" and
                       fnmatch.fnmatchcase(same_file_text(unit.path), same_file_text(p)) for p in patterns)
        if self.raw is not None:
            return unit.raw is not None and bool(self.raw.search(unit.raw))
        return unit.raw is None    # a rule with no pattern covers every command or path of its tool

    def _texts(self, words) -> list[str]:
        """The command as text. A rule that refuses or asks also sees the program's name in small letters,
        because some file systems find ``SUDO`` too."""
        texts = [shellsplit.text_of(words)]
        if self.effect != "allow" and words and words[0] != words[0].lower():
            texts.append(shellsplit.text_of([words[0].lower(), *words[1:]]))
        return texts


@dataclass(frozen=True)
class Decision:
    effect: str
    rule: str = ""
    reason: str = ""

    @property
    def allowed(self) -> bool:
        return self.effect == "allow"


def units_for(tool: str, args: dict, workdir: pathlib.Path) -> tuple[list[Unit], str]:
    """The units of a tool call, and why the call could not be read, if it could not.

    For bash the first unit is the whole line as written; the rest are its simple commands.
    """
    if tool == "bash":
        raw = str(args.get("command", ""))
        try:
            commands = shellsplit.split(raw)
        except shellsplit.Unparseable as error:
            # Not readable with confidence. Floor rules still see a crude split of the line,
            # quoted text included: for a line already refused as unreadable, over-matching is safe.
            crude = [f.split() for f in re.split(r"[;|&()`\n]|\$\(", raw)]
            return [Unit(raw=raw)] + [Unit(words=tuple(w)) for f in crude for w in shellsplit.behind_wrappers(f)], str(error)
        return [Unit(raw=raw)] + [Unit(words=tuple(c)) for c in commands], ""
    if tool in FILE_TOOLS:
        return [Unit(path=str(real_path(file_path(str(args.get("path", "")), workdir))))], ""
    return [Unit()], ""


def _compile(table: dict, source: str) -> Rule:
    known = {"id", "tool", "effect", "floor", "read_only", "network", "sandbox", "expansions", "common", "command", "url", "path",
             "raw", "reason", "match", "no_match"}
    rule_id = table.get("id")
    if not rule_id or not isinstance(rule_id, str):
        raise PolicyError(f"{source}: a rule has no id, or one that is not text")
    if set(table) - known:
        raise PolicyError(f"{source}: rule {rule_id}: unknown field {sorted(set(table) - known)[0]}")
    for names, kind, wanted in ((TEXT, str, "text"), (FLAGS, bool, "true or false"), (("match", "no_match"), list, "a list")):
        for name in names:
            if name in table and not isinstance(table[name], kind):
                raise PolicyError(f"{source}: rule {rule_id}: {name} must be {wanted}")
    if not all(isinstance(example, str) for name in ("match", "no_match") for example in table.get(name, [])):
        raise PolicyError(f"{source}: rule {rule_id}: match and no_match must be lists of text")
    if table.get("tool", "*") not in TOOLS and not table["tool"].startswith("mcp__"):
        raise PolicyError(f"{source}: rule {rule_id}: there is no tool named {table['tool']}")
    effect = table.get("effect", "deny")
    if effect not in EFFECTS:
        raise PolicyError(f"{source}: rule {rule_id}: effect must be one of {EFFECTS}")
    scopes = [s for s in ("command", "url", "path", "raw") if s in table]
    if len(scopes) > 1:
        raise PolicyError(f"{source}: rule {rule_id}: give one of command, url, path, raw")
    if "raw" in table and effect != "deny":
        raise PolicyError(f"{source}: rule {rule_id}: a raw pattern can only deny")
    if table.get("floor") and effect != "deny":
        raise PolicyError(f"{source}: rule {rule_id}: a floor rule must deny")
    if table.get("network") and (effect != "allow" or not ({"command", "url"} & set(table))):
        raise PolicyError(f"{source}: rule {rule_id}: network needs an allow rule with a command or url pattern")
    if table.get("sandbox") and (effect != "allow" or table.get("tool") != "bash"):
        raise PolicyError(f"{source}: rule {rule_id}: sandbox needs an allow rule for bash")
    if table.get("expansions") and (effect != "allow" or "command" not in table):
        raise PolicyError(f"{source}: rule {rule_id}: expansions needs an allow rule with a command pattern")
    if table.get("common") and (effect != "allow" or table.get("tool") != "bash"):
        raise PolicyError(f"{source}: rule {rule_id}: common needs an allow rule for bash")
    fields = {k: table[k] for k in ("tool", "effect", "floor", "read_only", "network", "sandbox", "expansions", "common", "reason")
              if k in table}
    for scope in scopes:
        try:
            fields[scope] = table[scope] if scope == "path" else re.compile(table[scope])
        except re.error as error:
            raise PolicyError(f"{source}: rule {rule_id}: bad pattern: {error}") from error
    rule = Rule(id=rule_id, **fields)
    if scopes:
        if not table.get("match") or not table.get("no_match"):
            raise PolicyError(f"{source}: rule {rule_id}: needs match and no_match examples")
        is_path = scopes[0] == "path"
        tool = rule.tool if rule.tool != "*" else ("write_file" if is_path else "bash")
        examples = [(e, True) for e in table["match"]] + [(e, False) for e in table["no_match"]]
        for example, expected in examples:
            units, unreadable = units_for(tool, {"path" if is_path else "command": example}, pathlib.Path("/"))
            if unreadable:
                raise PolicyError(f"{source}: rule {rule_id}: example {example!r} cannot be read: {unreadable}")
            if any(rule.matches(tool, u) for u in units) != expected:
                wanted = "match" if expected else "not match"
                raise PolicyError(f"{source}: rule {rule_id}: example {example!r} should {wanted}")
    return rule


def load_rules(*paths: pathlib.Path) -> tuple[Rule, ...]:
    rules: list[Rule] = []
    for path in paths:
        try:
            data = tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        except (OSError, ValueError) as error:
            raise PolicyError(f"{path}: {error}") from error
        tables = data.get("rule", [])
        if unknown := sorted(set(data) - {"rule", "common_commands"}):
            raise PolicyError(f"{path}: unknown name {unknown[0]}; each rule begins with [[rule]]")
        if not isinstance(data.get("common_commands", False), bool):
            raise PolicyError(f"{path}: common_commands must be true or false")
        if not isinstance(tables, list) or not all(isinstance(table, dict) for table in tables):
            raise PolicyError(f"{path}: each rule begins with [[rule]]")
        for table in tables:
            rule = _compile(table, str(path))
            if any(rule.id == other.id for other in rules):
                raise PolicyError(f"{path}: rule id {rule.id} is used more than once")
            rules.append(rule)
    return tuple(rules)


def common_commands(path: pathlib.Path) -> bool:
    """Whether a policy file that load_rules has accepted lets common commands run without a question."""
    return tomllib.loads(pathlib.Path(path).read_text(encoding="utf-8")).get("common_commands", False)


class Policy:
    """Decides tool calls. The mode and the file rules are fixed when it is built."""

    __slots__ = ("_mode", "_rules", "_session", "_ask", "_workdir", "_keep")

    def __init__(self, rules: tuple[Rule, ...], mode: str = "default",
                 ask: Callable[[str, dict], str] | None = None, workdir: pathlib.Path | str = ".",
                 sandboxed: bool = False, common: bool = False, kept=(), keep: Callable[[str, str], None] | None = None):
        """``common``: the common commands run without a question. ``kept``: the answers for this project.
        ``keep(command, answer)`` stores another one."""
        if mode not in MODES:
            raise PolicyError(f"mode must be one of {MODES}")
        common = common or mode == "plan" and sandboxed
        in_force = tuple(r for r in rules if (sandboxed or not r.sandbox) and (common or not r.common))
        for name, value in (("_mode", mode), ("_rules", in_force), ("_session", []),
                            ("_ask", ask), ("_workdir", pathlib.Path(workdir)), ("_keep", keep)):
            object.__setattr__(self, name, value)
        for entry in kept:
            self._answer(f"kept-{entry['id']}", entry["command"], entry["answer"])

    def __setattr__(self, name, value):
        raise AttributeError("a policy cannot be changed after it is built")

    mode = property(lambda self: self._mode)
    floor = property(lambda self: tuple(r for r in self._rules if r.floor))
    session_rules = property(lambda self: tuple(self._session))

    def add_session_rule(self, rule: Rule) -> None:
        """Session rules can allow, ask or deny. They are never floor rules and cannot lift one."""
        self._session.append(replace(rule, floor=False, level="session"))

    def _changes_nothing(self, unit: Unit) -> bool:
        """Whether a command is ``cd`` to the work tree, where every command starts anyway."""
        return (unit.words is not None and len(unit.words) == 2 and unit.words[0] == "cd"
                and not getattr(unit.words[1], "computed", False)   # only these names: the shell could read any other differently
                and unit.words[1] in (".", str(self._workdir), str(self._workdir.resolve())))

    def network_allowed(self, command: str) -> bool:
        """Whether a bash command may use the network: every simple command in it must match
        a rule that grants the network. A line that is not plain never gets it."""
        units, unreadable = units_for("bash", {"command": command}, self._workdir)
        grants = [r for r in (*self._session, *self._rules) if r.network]
        commands = [u for u in units[1:] if not self._changes_nothing(u)]
        return bool(commands) and not unreadable and shellsplit.plain(command) and all(
            any(r.matches("bash", unit) for r in grants) for unit in commands)

    def decide(self, tool: str, args: dict) -> Decision:
        """The decision from rules and mode alone: allow, ask or deny."""
        units, unreadable = units_for(tool, args, self._workdir)
        for rule in self.floor:
            if any(rule.matches(tool, u) for u in units):
                return Decision("deny", rule.id, rule.reason)
        rules = [r for r in (*self._session, *self._rules) if not r.floor]
        if self._mode != "bypass":
            for rule in rules:   # of a line that cannot be read, the crude split is judged too
                if rule.effect == "deny" and any(rule.matches(tool, u) for u in (units if unreadable else units[:1])):
                    return Decision("deny", rule.id, rule.reason)
        line = next((r for r in self._session if r.raw is not None and r.effect == "allow" and self._mode == "default"
                     and r.matches(tool, units[0])), None)   # this very line was allowed for the session
        if unreadable:
            if line is not None:
                return Decision("allow", line.id, line.reason)
            if self._mode == "default":
                return Decision("ask", "unreadable-command", f"the command cannot be read: {unreadable}")
            return Decision("deny", "unreadable-command",
                            f"the command cannot be read, so it cannot be checked: {unreadable}")
        if self._mode == "bypass":
            return Decision("allow", "bypass-mode")
        if self._mode == "plan" and tool in WRITE_TOOLS:
            return Decision("deny", "plan-mode", "plan mode makes no changes")
        judged = [u for u in units[1:] if not self._changes_nothing(u)] if tool == "bash" else units
        verdicts = [self._judge(tool, unit, rules) for unit in judged]
        for effect in ("deny", "ask"):
            for verdict in verdicts:
                if verdict.effect == effect:
                    if effect == "ask" and line is not None:
                        return Decision("allow", line.id, line.reason)
                    if effect == "ask" and self._mode == "plan":
                        return Decision("deny", "plan-mode", "plan mode runs only what a read-only rule allows")
                    return verdict
        if line is not None:
            return Decision("allow", line.id, line.reason)
        if tool == "bash" and not shellsplit.plain(units[0].raw):
            if self._mode == "plan":
                return Decision("deny", "plan-mode", "plan mode runs only plain command lines")
            return Decision("ask", "not-plain", "rules allow only plain command lines")
        if not verdicts:   # nothing but a comment, or cd to the work tree
            return Decision("deny" if self._mode == "plan" else "ask", "no-rule", "no rule allows this")
        return Decision("allow", ", ".join(dict.fromkeys(v.rule for v in verdicts)),
                        "; ".join(dict.fromkeys(v.reason for v in verdicts if v.reason)))

    def _judge(self, tool: str, unit: Unit, rules: list[Rule]) -> Decision:
        hits = [r for r in rules if r.raw is None and r.matches(tool, unit)]
        if self._mode == "plan":
            hits = [r for r in hits if r.effect != "allow" or r.read_only]
        answered = [r for r in hits if r.level == "session" and r.effect == "allow"]
        for group in ([r for r in hits if r.effect == "deny"], answered,   # the person has been asked already
                      [r for r in hits if r.effect == "ask"], hits):
            for rule in group:
                return Decision(rule.effect, rule.id, rule.reason)
        return Decision("ask", "no-rule", "no rule allows this")

    def _answer(self, rule_id: str, command: str, answer: str) -> None:
        """An answer for exactly this command line."""
        reason = "your answer for this project" if answer == "never" else ""
        self.add_session_rule(Rule(id=rule_id, tool="bash", effect="deny" if answer == "never" else "allow", answer=True,
                                   reason=reason, raw=re.compile(r"\A" + re.escape(command) + r"\Z")))

    def _remember(self, tool: str, args: dict) -> None:
        """Allow for the session: this command line as a whole, this tool on this file, or this tool."""
        unit = units_for(tool, args, self._workdir)[0][0]
        if unit.raw is not None:
            scope = {"raw": re.compile(r"\A" + re.escape(unit.raw) + r"\Z")}
        else:
            scope = {"path": glob.escape(unit.path)} if unit.path is not None else {}
        self.add_session_rule(Rule(id=f"session-{len(self._session) + 1}", tool=tool, effect="allow", answer=True, **scope))

    def check(self, tool: str, args: dict) -> Decision:
        """Decide, and settle an 'ask' with the person at the keyboard when there is one."""
        decision = self.decide(tool, args)
        if decision.effect != "ask":
            return decision
        if self._ask is None:
            return Decision("deny", decision.rule, "no rule allows this and nobody can be asked")
        answer = self._ask(tool, args)
        if answer in ("project", "never"):   # only a command can be kept, and only if there is a place for it
            if tool != "bash" or self._keep is None:
                return Decision("deny", "interactive-answer", "this answer cannot be kept")
            command, kind = str(args.get("command", "")), "never" if answer == "never" else "always"
            self._answer(f"session-{len(self._session) + 1}", command, kind)
            self._keep(command, kind)
            if kind == "always":
                return Decision("allow", "interactive-answer")
        if answer == "always":
            self._remember(tool, args)
        if answer in ("yes", "always"):
            return Decision("allow", "interactive-answer")
        return Decision("deny", "interactive-answer", "the user said no")
