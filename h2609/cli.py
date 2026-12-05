"""Command line: h2609 "task"."""
from __future__ import annotations

import argparse
import pathlib
import sys

from .compaction import Compaction
from .context import ContextFiles
from .loop import Agent
from .policies import CostCap, TurnCap
from .tools import builtin_tools

SYSTEM = (
    "You are a coding agent working in the directory {cwd}. Use the tools to carry out the task. "
    "Check your work by running it. When the task is complete, reply with a short account of what "
    "you did and what you verified, and call no tool.\n\n{context}"
)


def build_agent(model, cwd: pathlib.Path, max_turns: int = 50, max_cost: float = 5.00,
                user_dir: pathlib.Path | None = None) -> Agent:
    context = ContextFiles(cwd, user_dir)
    compaction = Compaction()
    return Agent(model=model, tools=builtin_tools(cwd),
                 system=SYSTEM.format(cwd=cwd, context=context.initial()).rstrip(),
                 policies=[TurnCap(max_turns), CostCap(max_cost), compaction],
                 context=context, compaction=compaction)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="h2609", description="Run a coding task in the current directory.")
    parser.add_argument("task")
    parser.add_argument("--model", help="model id from models.json (default: its default)")
    parser.add_argument("--max-turns", type=int, default=50)
    parser.add_argument("--max-cost", type=float, default=5.00)
    args = parser.parse_args(argv)
    from .anthropic_provider import AnthropicModel
    agent = build_agent(AnthropicModel(args.model), pathlib.Path.cwd(), args.max_turns, args.max_cost,
                        pathlib.Path.home() / ".config" / "h2609")
    result = agent.run(args.task)
    if result.text:
        print(result.text)
    print(f"[{result.status}{': ' + result.reason if result.reason else ''}; "
          f"{result.turns} turns; cost {result.cost:.4f}]", file=sys.stderr)
    return 0 if result.status == "answered" else 2


if __name__ == "__main__":
    raise SystemExit(main())
