"""Command line: h2609 "task"."""
from __future__ import annotations

import argparse
import pathlib
import sys

from .compaction import Compaction
from .context import ContextFiles
from .loop import Agent
from .policies import CostCap, TurnCap
from .policy import DEFAULT_POLICY, Policy, load_rules
from .tools import builtin_tools

SYSTEM = (
    "You are a coding agent working in the directory {cwd}. Use the tools to carry out the task. "
    "Check your work by running it. When the task is complete, reply with a short account of what "
    "you did and what you verified, and call no tool.\n\n{context}"
)


def ask_at_terminal(tool: str, args: dict) -> str:
    """Ask the person at the keyboard. With no terminal there is nobody to ask: the answer is no."""
    if not sys.stdin.isatty():
        return "no"
    shown = args.get("command") or args.get("path") or ""
    print(f"\n{tool}: {shown}", file=sys.stderr)
    reply = input("Allow? [y]es / [n]o / [a]lways this session: ").strip().lower()
    return {"y": "yes", "yes": "yes", "a": "always", "always": "always"}.get(reply, "no")


def build_policy(cwd: pathlib.Path, mode: str = "default", user_dir: pathlib.Path | None = None,
                 ask=None) -> Policy:
    """Built-in rules plus the user's policy file. Mode and rules are fixed from here on."""
    files = [DEFAULT_POLICY]
    if user_dir is not None and (pathlib.Path(user_dir) / "policy.toml").is_file():
        files.append(pathlib.Path(user_dir) / "policy.toml")
    return Policy(load_rules(*files), mode=mode, ask=ask, workdir=cwd)


def build_agent(model, cwd: pathlib.Path, max_turns: int = 50, max_cost: float = 5.00,
                user_dir: pathlib.Path | None = None, mode: str = "default", ask=None) -> Agent:
    context = ContextFiles(cwd, user_dir)
    compaction = Compaction()
    policy = build_policy(cwd, mode, user_dir, ask)
    return Agent(model=model, tools=builtin_tools(cwd),
                 system=SYSTEM.format(cwd=cwd, context=context.initial()).rstrip(),
                 policies=[TurnCap(max_turns), CostCap(max_cost), compaction],
                 context=context, compaction=compaction, gate=policy.check)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="h2609", description="Run a coding task in the current directory.")
    parser.add_argument("task")
    parser.add_argument("--model", help="model id from models.json (default: its default)")
    parser.add_argument("--max-turns", type=int, default=50)
    parser.add_argument("--max-cost", type=float, default=5.00)
    parser.add_argument("--mode", choices=["plan", "default", "bypass"], default="default",
                        help="plan: no changes; default: ask before what no rule allows; "
                             "bypass: no questions, floor rules still apply")
    args = parser.parse_args(argv)
    from .anthropic_provider import AnthropicModel
    agent = build_agent(AnthropicModel(args.model), pathlib.Path.cwd(), args.max_turns, args.max_cost,
                        pathlib.Path.home() / ".config" / "h2609", args.mode, ask_at_terminal)
    result = agent.run(args.task)
    if result.text:
        print(result.text)
    print(f"[{result.status}{': ' + result.reason if result.reason else ''}; "
          f"{result.turns} turns; cost {result.cost:.4f}]", file=sys.stderr)
    return 0 if result.status == "answered" else 2


if __name__ == "__main__":
    raise SystemExit(main())
