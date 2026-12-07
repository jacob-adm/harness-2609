"""Skills: directories with a SKILL.md. Descriptions go in the prompt; a body is loaded on request.

A skill is offered to the model only when its directory is trusted. The user's own skills
directory is trusted. A project's skills directory is trusted once the user says so; the
list of trusted directories lives in the user's configuration directory, which no tool can
write.

A trusted skill is scanned before it is offered (skillscan.py). One with a finding is
quarantined: not offered until the user releases it. A release holds for the skill's contents
as they were, so a changed skill is scanned and quarantined again.
"""
from __future__ import annotations

import pathlib
from dataclasses import dataclass

from .context import NAMES, repository_root
from .skillscan import Finding, ScanRule, inspect, load_scan_rules
from .tools import Tool, truncate

PROJECT_DIRS = (".h2609/skills",)
TRUST_FILE = "trusted-skill-dirs.txt"
RELEASE_FILE = "released-skills.txt"


@dataclass
class Skill:
    name: str
    description: str
    directory: pathlib.Path
    trusted: bool
    digest: str = ""                    # of the contents that were scanned; only a trusted skill is scanned
    findings: tuple[Finding, ...] = ()
    released: bool = False              # the user released these contents despite the findings
    rules: tuple[ScanRule, ...] = ()

    @property
    def quarantined(self) -> bool:
        return self.trusted and bool(self.findings) and not self.released

    @property
    def offered(self) -> bool:
        return self.trusted and not self.quarantined

    def checked_body(self) -> str:
        """The body, if the skill still holds what was scanned when the session started."""
        body = self.body()
        if inspect(self.directory, self.rules)[0] != self.digest:
            raise ValueError(f"skill {self.name} has changed since it was scanned; it is scanned again "
                             "when the next session starts")
        return body

    def body(self) -> str:
        """The skill's instructions, then any context file the skill directory carries."""
        _, body = front_matter((self.directory / "SKILL.md").read_text(encoding="utf-8"))
        parts = [body.strip()]
        parts += [f'<context path="{self.directory / n}">\n{(self.directory / n).read_text(encoding="utf-8")}\n</context>'
                  for n in NAMES if (self.directory / n).is_file()]
        return "\n\n".join(parts)


def front_matter(source: str) -> tuple[dict, str]:
    """The ``key: value`` lines between the opening ``---`` lines, and the rest of the file."""
    lines = source.removeprefix("\ufeff").splitlines()
    if not lines or lines[0].strip() != "---" or "---" not in [l.strip() for l in lines[1:]]:
        return {}, source
    end = [l.strip() for l in lines[1:]].index("---") + 1
    fields = {}
    folded = None   # the key whose value is on the indented lines below it
    for line in lines[1:end]:
        key, colon, value = line.partition(":")
        if folded and (line[:1].isspace() or not line.strip()):
            fields[folded] = f"{fields[folded]} {line.strip()}".strip()
        elif colon and key.strip() and not line[:1].isspace():
            folded = key.strip() if value.strip() in (">", "|", ">-", "|-", ">+", "|+") else None
            fields[key.strip()] = "" if folded else value.strip().strip("\"'")
    return fields, "\n".join(lines[end + 1:])


def trusted_dirs(user_dir: pathlib.Path | None) -> list[pathlib.Path]:
    if user_dir is None:
        return []
    own = [(pathlib.Path(user_dir) / "skills").resolve()]
    listed = pathlib.Path(user_dir) / TRUST_FILE
    if listed.is_file():
        own += [pathlib.Path(line.strip()) for line in listed.read_text(encoding="utf-8").splitlines() if line.strip()]
    return own


def trust(user_dir: pathlib.Path, directory: pathlib.Path) -> pathlib.Path:
    """Mark one skills directory as trusted. Returns the resolved directory."""
    directory = pathlib.Path(directory).resolve()
    if not directory.is_dir():
        raise NotADirectoryError(f"{directory} is not a directory")
    listed = pathlib.Path(user_dir) / TRUST_FILE
    before = listed.read_text(encoding="utf-8") if listed.is_file() else ""
    if str(directory) not in before.splitlines():
        listed.parent.mkdir(parents=True, exist_ok=True)
        listed.write_text(before + f"{directory}\n", encoding="utf-8")
    return directory


def released(user_dir: pathlib.Path | None) -> set[str]:
    listed = pathlib.Path(user_dir) / RELEASE_FILE if user_dir else None
    return set(listed.read_text(encoding="utf-8").splitlines()) if listed and listed.is_file() else set()


def release(user_dir: pathlib.Path, skill: Skill) -> None:
    """Let a quarantined skill be offered, as long as its contents stay as they are."""
    listed = pathlib.Path(user_dir) / RELEASE_FILE
    listed.parent.mkdir(parents=True, exist_ok=True)
    with listed.open("a", encoding="utf-8") as handle:
        handle.write(f"{skill.digest}\n")


def discover(cwd: pathlib.Path, user_dir: pathlib.Path | None) -> list[Skill]:
    """Every skill in the user's and the project's skills directories, trusted or not.

    The trusted ones are scanned.
    """
    root = repository_root(pathlib.Path(cwd).resolve())
    trusted, free, rules = trusted_dirs(user_dir), released(user_dir), load_scan_rules()
    places = ([pathlib.Path(user_dir) / "skills"] if user_dir else []) + [root / d for d in PROJECT_DIRS]
    found: dict[str, Skill] = {}
    for place in places:
        place = place.resolve()
        for manifest in sorted(place.glob("*/SKILL.md")):
            if not manifest.is_file():
                continue
            fields, _ = front_matter(manifest.read_text(encoding="utf-8", errors="replace"))
            name, description = fields.get("name", ""), fields.get("description", "")
            if not name or not description or name in found:
                continue   # no name or description: not a skill; first place wins a name
            skill = found[name] = Skill(name, " ".join(description.split())[:500], manifest.parent, place in trusted)
            if skill.trusted:
                digest, findings = inspect(skill.directory, rules)
                skill.digest, skill.findings, skill.released = digest, tuple(findings), digest in free
                skill.rules = rules
    return list(found.values())


def prompt_section(skills: list[Skill]) -> str:
    offered = [s for s in skills if s.offered]
    if not offered:
        return ""
    return ("<skills>\nSkills hold instructions for particular kinds of task. When a task matches one, "
            "call load_skill with its name before starting.\n"
            + "\n".join(f"- {s.name}: {s.description}" for s in offered) + "\n</skills>")


def skill_tool(skills: list[Skill]) -> Tool:
    offered = {s.name: s for s in skills if s.offered}

    def load(name: str) -> str:
        if name not in offered:
            raise KeyError(f"no skill named {name}; skills: {', '.join(sorted(offered))}")
        return truncate(f'<skill name="{name}" directory="{offered[name].directory}">\n{offered[name].checked_body()}\n</skill>')
    return Tool("load_skill", "Load the instructions of one skill listed in the system prompt.",
                {"name": {"type": "string", "description": "The skill's name."}}, ["name"], load,
                trusted_output=True)
