"""The four built-in tools: bash, read_file, write_file and search_replace."""
from __future__ import annotations

import pathlib
import re
import subprocess
from dataclasses import dataclass
from typing import Callable

from . import endings, fuzzy

OUTPUT_LIMIT = 25_000
BASH_TIMEOUT = 120


def exit_status(output: str) -> int | None:
    """The exit status in the command tool's output, or None when the command did not finish."""
    found = re.match(r"exit=(-?\d+)\n", output)
    return int(found.group(1)) if found else None


def truncate(value: str, limit: int = OUTPUT_LIMIT) -> str:
    return value if len(value) <= limit else value[:limit] + "\n...[truncated]"


@dataclass
class Tool:
    name: str
    description: str
    properties: dict
    required: list[str]
    run: Callable[..., str]
    path_arg: str | None = None
    trusted_output: bool = False   # output is the harness's or the user's own text, not outside data
    input_schema: dict | None = None   # a full schema from outside, used in place of properties

    @property
    def schema(self) -> dict:
        if self.input_schema is not None:
            return {"name": self.name, "description": self.description, "input_schema": self.input_schema}
        return {
            "name": self.name,
            "description": self.description,
            "input_schema": {
                "type": "object",
                "properties": self.properties,
                "required": self.required,
                "additionalProperties": False,
            },
        }


def builtin_tools(workdir: pathlib.Path, sandbox=None, network_for=None,
                  edit_match: str = "exact") -> dict[str, Tool]:
    """The four tools. With a sandbox, commands run inside it and file tools obey its limits.

    ``network_for(command)`` says whether one command may use the network; the default is no.
    ``edit_match="fuzzy"`` lets search_replace ignore whitespace when an exact search finds nothing.
    """
    workdir = pathlib.Path(workdir)

    def resolve(path: str) -> pathlib.Path:
        p = pathlib.Path(path)
        return p if p.is_absolute() else workdir / p

    def bash(command: str) -> str:
        try:
            if sandbox is not None:
                network = bool(network_for(command)) if network_for else False
                r = sandbox.run(command, network=network, timeout=BASH_TIMEOUT)
            else:
                r = subprocess.run(command, shell=True, stdin=subprocess.DEVNULL, capture_output=True, text=True,
                                   timeout=BASH_TIMEOUT, cwd=workdir)
        except subprocess.TimeoutExpired:
            return f"ERROR: command timed out after {BASH_TIMEOUT} seconds"
        return truncate(f"exit={r.returncode}\nstdout:\n{r.stdout}\nstderr:\n{r.stderr}")

    def read_file(path: str, offset: int = 0, limit: int = 2000) -> str:
        if sandbox is not None:
            sandbox.check_read(resolve(path))
        lines = resolve(path).read_text(encoding="utf-8").splitlines()
        chosen = lines[offset:offset + limit]
        return truncate("\n".join(f"{offset + i + 1:4}: {line}" for i, line in enumerate(chosen)))

    def write_file(path: str, content: str) -> str:
        target = resolve(path)
        if sandbox is not None:
            sandbox.check_write(target)
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(content, encoding="utf-8")
        return f"wrote {len(content)} characters"

    def search_replace(path: str, search: str, replace: str) -> str:
        target = resolve(path)
        if sandbox is not None:
            sandbox.check_read(target)
            sandbox.check_write(target)
        raw = endings.read(target)
        before, search, replace = endings.plain(raw), endings.plain(search), endings.plain(replace)
        count = before.count(search)
        if count == 0 and edit_match == "fuzzy":
            after, ignored = fuzzy.replace(before, search, replace)
            endings.write(target, raw, after)
            return f"OK (no exact match; matched one place ignoring {ignored})"
        if count != 1:
            raise ValueError(f"search string occurs {count} times; it must occur exactly once")
        endings.write(target, raw, before.replace(search, replace, 1))
        return "OK"

    string = {"type": "string"}
    tools = [
        Tool("bash", "Run a shell command in the working directory and return its exit code, "
             "standard output and standard error.", {"command": string}, ["command"], bash),
        Tool("read_file", "Read a text file. Lines are returned with their numbers. "
             "offset is the number of lines to skip; limit is the number of lines to return.",
             {"path": string, "offset": {"type": "integer"}, "limit": {"type": "integer"}},
             ["path"], read_file, "path"),
        Tool("write_file", "Create or overwrite a file with the given content.",
             {"path": string, "content": string}, ["path", "content"], write_file, "path"),
        Tool("search_replace", "Replace one exact substring of a file. The search string must "
             "occur exactly once in the file; otherwise nothing changes and the count is reported.",
             {"path": string, "search": string, "replace": string},
             ["path", "search", "replace"], search_replace, "path"),
    ]
    return {t.name: t for t in tools}
