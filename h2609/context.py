"""Discovery of Markdown context files, at start and when a tool touches a subtree."""
from __future__ import annotations

import pathlib

NAMES = ("AGENTS.md", "CLAUDE.md")


def repository_root(cwd: pathlib.Path) -> pathlib.Path:
    for directory in [cwd, *cwd.parents]:
        if (directory / ".git").exists():
            return directory
    return cwd


def _label(path: pathlib.Path) -> str:
    return f'<context path="{path}">'


def _render(path: pathlib.Path) -> str:
    try:
        body = path.read_text(encoding="utf-8", errors="replace")
    except OSError as error:
        body = f"(this file cannot be read: {error.strerror})"
    return f"{_label(path)}\n{body}\n</context>"


class ContextFiles:
    """Tracks which directories' context files the model has already been given."""

    def __init__(self, cwd: pathlib.Path, user_dir: pathlib.Path | None = None):
        self.cwd = pathlib.Path(cwd).resolve()
        self.root = repository_root(self.cwd)
        self.user_dir = user_dir
        self.loaded: set[pathlib.Path] = set()
        self.at_start: frozenset[pathlib.Path] = frozenset()

    def _files(self, directory: pathlib.Path) -> list[pathlib.Path]:
        return [directory / n for n in NAMES if (directory / n).is_file()]

    def _take(self, directory: pathlib.Path) -> list[str]:
        if directory in self.loaded:
            return []
        self.loaded.add(directory)
        return [_render(f) for f in self._files(directory)]

    def initial(self) -> str:
        """User scope first, then every directory from the repository root to the start directory."""
        parts: list[str] = []
        if self.user_dir is not None:
            parts += self._take(pathlib.Path(self.user_dir))
        chain = [self.cwd, *self.cwd.parents]
        chain = list(reversed(chain[:chain.index(self.root) + 1]))
        for directory in chain:
            parts += self._take(directory)
        self.at_start = frozenset(self.loaded)   # these are in the system prompt, which is never compacted
        return "\n".join(parts)

    def forget_unless_in(self, messages: list[dict]) -> None:
        """After compaction: files that are no longer in the conversation are given again when touched."""
        shown = "\n".join(b["text"] for m in messages for b in m["content"] if b.get("type") == "text")
        self.loaded = {d for d in self.loaded if d in self.at_start
                       or any(_label(f) in shown for f in self._files(d))}

    def touched(self, path: pathlib.Path) -> list[str]:
        """Context files for directories between the root and ``path`` not given before."""
        target = pathlib.Path(path)
        target = (target if target.is_absolute() else self.cwd / target).resolve()
        if self.root != target and self.root not in target.parents:
            return []
        chain = [d for d in reversed([target.parent, *target.parent.parents])
                 if d == self.root or self.root in d.parents]
        parts: list[str] = []
        for directory in chain:
            parts += self._take(directory)
        return parts
