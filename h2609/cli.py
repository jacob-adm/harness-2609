"""Command line: h2609 "task"."""
from __future__ import annotations

import argparse
import atexit
import contextlib
import datetime
import json
import os
import pathlib
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile

from .compaction import Compaction
from .context import ContextFiles
from .loop import Agent
from . import __version__, mcp, question
from .memory import Inbox, memory_tool
from .models import ModelError, make_model
from .deferred import offer
from .policies import CostCap, MalformedCap, RepeatCap, TimeCap, TurnCap
from .actionlog import ActionLog, verify
from .answers import Answers, project_of
from .policy import DEFAULT_POLICY, Policy, PolicyError, common_commands, load_rules
from .skills import discover, prompt_section, release, skill_tool, trust
from .skillscan import printable
from .sandbox import Sandbox
from .sandbox import problem as sandbox_problem
from .tools import builtin_tools, truncate
from .untrusted import NOTICE

SYSTEM = (
    "You are a coding agent working in the directory {cwd}. Use the tools to carry out the task. "
    "Check your work by running it. When the task is complete, reply with a short account of what "
    "you did and what you verified, and call no tool.\n\n" + NOTICE + "\n\n{context}"
)


def ask_at_terminal(tool: str, args: dict, tools: dict) -> str:
    """Ask the person at the keyboard. With no terminal there is nobody to ask: the answer is no."""
    if not sys.stdin.isatty():
        return "no"
    change, shown = question.describe(tool, args, tools)
    print(f"\n{tool}: {question.difference(change) if change else shown}", file=sys.stderr)
    known = {"y": "yes", "yes": "yes", "a": "always", "always": "always"}
    more = ""
    if tool == "bash":
        print(question.KEPT, file=sys.stderr)
        known |= {"p": "project", "project": "project", "v": "never", "never": "never"}
        more = " / always in this [p]roject / ne[v]er in this project"
    reply = input(f"Allow? [y]es / [n]o / [a]lways this session ({question.scope(tool)}){more}: ").strip().lower()
    return known.get(reply, "no")


def run_check(box: Sandbox, command: str, timeout: float = 600) -> tuple[bool, str]:
    """Run the finish check inside the sandbox, with no network. It passes when it exits with 0."""
    try:
        done = box.run(command, network=False, timeout=timeout)
    except subprocess.TimeoutExpired:
        return False, f"the check command timed out after {timeout:g} seconds"
    return done.returncode == 0, truncate(f"exit={done.returncode}\nstdout:\n{done.stdout}\nstderr:\n{done.stderr}")


def closing_line(log: ActionLog) -> str:
    return f"[action log: {log.path}; {log.seq} entries; final hash {log.last}]"


def interrupted(*_) -> None:
    raise KeyboardInterrupt


def ask_to_continue() -> bool:
    print("\nThe model has made the same tool call three times in a row.", file=sys.stderr)
    try:
        return input("Let it continue? [y]es / [n]o: ").strip().lower() in ("y", "yes")
    except EOFError:
        return False


def build_policy(cwd: pathlib.Path, mode: str = "default", user_dir: pathlib.Path | None = None,
                 ask=None, sandboxed: bool = False) -> Policy:
    """Built-in rules plus the user's policy file. Mode and rules are fixed from here on.

    ``sandboxed`` says that commands will run in the sandbox; some rules apply only then.
    """
    own = pathlib.Path(user_dir) / "policy.toml" if user_dir is not None else None
    if own is not None and not own.is_file():
        own = None
    rules = load_rules(DEFAULT_POLICY, *([own] if own else []))
    kept, keep = (), None
    if user_dir is not None:
        answers, project = Answers(user_dir), project_of(cwd)   # named once: a command can move a link later
        with contextlib.suppress(OSError):   # bubblewrap can hide only a directory that is there
            answers.path.parent.mkdir(parents=True, exist_ok=True)
        kept = answers.for_project(project, sandboxed)

        def keep(command: str, answer: str) -> None:
            try:
                answers.keep(project, command, answer, sandboxed)
            except (OSError, ValueError) as error:
                print(f"h2609: the answer counts for this session only, it could not be kept: {error}", file=sys.stderr)
    return Policy(rules, mode=mode, ask=ask, workdir=cwd, sandboxed=sandboxed,
                  common=own is not None and common_commands(own), kept=kept, keep=keep)


def build_agent(model, cwd: pathlib.Path, max_turns: int = 50, max_cost: float = 5.00,
                user_dir: pathlib.Path | None = None, mode: str = "default", ask=None,
                sandbox: bool = True, log: ActionLog | None = None, max_seconds: float = 1800.0,
                check: str | None = None, ask_continue=None, external: dict | None = None,
                servers: list | None = None, pass_env=()) -> Agent:
    """Assemble an agent. The sandbox is on unless the caller turns it off."""
    context = ContextFiles(cwd, user_dir)
    compaction = Compaction(getattr(model, "info", {}).get("compaction_buffer"))
    policy = build_policy(cwd, mode, user_dir, ask, sandboxed=sandbox)
    scratch = tempfile.mkdtemp(prefix="h2609-")
    atexit.register(shutil.rmtree, scratch, ignore_errors=True)
    box = Sandbox(cwd, scratch, enabled=sandbox, read_only=mode == "plan",
                  pass_env=tuple(pass_env))
    tools = builtin_tools(cwd, box, policy.network_allowed,
                          edit_match=getattr(model, "info", {}).get("edit_match", "exact"))
    if user_dir is not None:   # proposals need somewhere outside the work tree to wait for review
        tools["propose_memory"] = memory_tool(Inbox(user_dir), cwd)
    skills = discover(cwd, user_dir)
    if any(s.offered for s in skills):
        tools["load_skill"] = skill_tool(skills)
    offer(tools, external or {})   # all external tools, or a search tool when there are too many
    system = SYSTEM.format(cwd=cwd, context=context.initial()).rstrip()
    return Agent(model=model, tools=tools,
                 system="\n\n".join(part for part in (system, prompt_section(skills),
                                                        mcp.prompt_section(servers or [])) if part),
                 policies=[TurnCap(max_turns), CostCap(max_cost), TimeCap(max_seconds), MalformedCap(),
                           RepeatCap(ask=ask_continue), compaction],
                 finish_check=(lambda: run_check(box, check)) if check else None,
                 context=context, compaction=compaction, gate=policy.check, log=log)


def review_answers(answers: Answers, args) -> int:
    try:
        if args.answers_forget is not None:
            print(f"forgotten: {json.dumps(answers.forget(args.answers_forget)['command'])}")
        else:
            for entry in answers.entries():
                print(entry["id"], entry["answer"], "sandbox" if entry["sandbox"] else "no sandbox",
                      printable(entry["project"]), json.dumps(entry["command"]), sep="\t")
    except (KeyError, OSError, ValueError) as error:
        print(f"h2609: {error.args[0] if isinstance(error, KeyError) else error}", file=sys.stderr)
        return 1
    return 0


def review_memory(inbox: Inbox, args) -> int:
    try:
        if args.memory_accept is not None:
            print(f"added to {inbox.accept(args.memory_accept)}")
        elif args.memory_reject is not None:
            print(printable(f"discarded: {inbox.reject(args.memory_reject)['fact']}"))
        else:
            for entry in inbox.entries():
                print(entry["id"], printable(entry["root"]), printable(entry["fact"]), sep="\t")
    except (KeyError, OSError, ValueError) as error:
        print(f"h2609: {error.args[0] if isinstance(error, KeyError) else error}", file=sys.stderr)
        return 1
    return 0


def main(argv: list[str] | None = None) -> int:
    try:
        return start(argv)
    except KeyboardInterrupt:   # before or after the run, which reports its own
        print("h2609: interrupted", file=sys.stderr)
        return 130


def start(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="h2609", description="Run a coding task in the current directory.")
    parser.add_argument("task", nargs="?", help="what to do, as one argument")
    parser.add_argument("--version", action="version", version=f"h2609 {__version__}")
    parser.add_argument("--verify-log", metavar="FILE", help="check a run's action log and exit")
    parser.add_argument("--acp", action="store_true",
                        help="serve the Agent Client Protocol on standard input and output")
    parser.add_argument("--pass-env", action="append", default=[], metavar="NAME",
                        help="let commands see this environment variable (repeat for more)")
    parser.add_argument("--no-sandbox", action="store_true",
                        help="run commands without the operating system's sandbox")
    parser.add_argument("--model", help="model id from the model data (default: its default)")
    parser.add_argument("--skills-list", action="store_true", help="list skills, whether each is trusted or quarantined and why, and exit")
    parser.add_argument("--skills-trust", metavar="DIR", help="mark a skills directory as trusted and exit")
    parser.add_argument("--skills-release", metavar="NAME",
                        help="offer a quarantined skill as long as its contents do not change, and exit")
    parser.add_argument("--answers-list", action="store_true", help="list the answers about commands that are kept, and exit")
    parser.add_argument("--answers-forget", type=int, metavar="ID", help="delete a kept answer and exit")
    parser.add_argument("--memory-list", action="store_true", help="list facts proposed for review and exit")
    parser.add_argument("--memory-accept", type=int, metavar="ID",
                        help="append a proposed fact to its repository's context file and exit")
    parser.add_argument("--memory-reject", type=int, metavar="ID", help="discard a proposed fact and exit")
    parser.add_argument("--max-turns", type=int, default=50, help="model calls in a run (default: 50)")
    parser.add_argument("--max-cost", type=float, default=5.00, help="cost of a run in US dollars (default: 5.00)")
    parser.add_argument("--max-seconds", type=float, default=1800.0, help="wall-clock limit for the run (default: 1800)")
    parser.add_argument("--check", metavar="COMMAND",
                        help="a command the harness runs after the model's final answer; the run "
                             "ends as done only if it exits with 0")
    parser.add_argument("--mode", choices=["plan", "default", "bypass"], default="default",
                        help="plan: no changes; default: ask before what no rule allows; "
                             "bypass: no questions, floor rules still apply")
    args = parser.parse_args(argv)
    if args.verify_log:
        try:
            ok, message = verify(pathlib.Path(args.verify_log))
        except (OSError, UnicodeDecodeError) as error:
            print(f"h2609: the log cannot be read: {error}", file=sys.stderr)
            return 2
        print(message)
        return 0 if ok else 1
    user_dir = pathlib.Path.home() / ".config" / "h2609"
    if args.answers_list or args.answers_forget is not None:
        return review_answers(Answers(user_dir), args)
    if args.memory_list or args.memory_accept is not None or args.memory_reject is not None:
        return review_memory(Inbox(user_dir), args)
    if args.skills_trust:
        try:
            print(f"trusted: {trust(user_dir, pathlib.Path(args.skills_trust))}")
        except NotADirectoryError as error:
            print(f"h2609: {error}", file=sys.stderr)
            return 1
        return 0
    skills = discover(pathlib.Path.cwd(), user_dir)
    if args.skills_list:
        for skill in skills:
            state = ("UNTRUSTED" if not skill.trusted else "QUARANTINED" if skill.quarantined
                     else "released" if skill.findings else "trusted")
            print(printable(skill.name), state, printable(str(skill.directory)), sep="\t")
            for finding in skill.findings:
                print(f"\t{finding}")
        return 0
    if args.skills_release:
        skill = next((s for s in skills if s.name == args.skills_release and s.quarantined), None)
        if skill is None:
            print(f"h2609: no quarantined skill named {args.skills_release}", file=sys.stderr)
            return 1
        release(user_dir, skill)
        print(f"released: {printable(skill.name)}, despite:")
        for finding in skill.findings:
            print(f"\t{finding}")
        return 0
    if not args.task and not args.acp:
        parser.error("a task is required")
    for skill in skills:
        if not skill.trusted:
            print(printable(f"h2609: skill {skill.name} in {skill.directory.parent} is untrusted and was not offered; "
                            f"--skills-trust {shlex.quote(str(skill.directory.parent))} to offer it"), file=sys.stderr)
        elif skill.quarantined:
            more = f" and {len(skill.findings) - 1} more" if len(skill.findings) > 1 else ""
            print(printable(f"h2609: skill {skill.name} is quarantined and was not offered: {skill.findings[0]}{more}; "
                            f"read it, then --skills-release {shlex.quote(skill.name)} to offer it"), file=sys.stderr)
    if not args.no_sandbox and (fault := sandbox_problem(pathlib.Path.cwd())):
        print(f"h2609: {fault}, or pass --no-sandbox to run commands unconfined.", file=sys.stderr)
        return 2
    try:
        build_policy(pathlib.Path.cwd(), args.mode, user_dir)   # a wrong rule stops the start, before anything runs
    except (PolicyError, OSError, ValueError) as error:
        print(f"h2609: {error}", file=sys.stderr)
        return 2
    for name in (signal.SIGTERM, signal.SIGHUP):   # end like Ctrl-C does: servers are closed, the hash is printed
        if signal.getsignal(name) is not signal.SIG_IGN:   # nohup
            signal.signal(name, interrupted)
    stamp = datetime.datetime.now().strftime("%Y%m%dT%H%M%S")

    def new_log(suffix: str = "") -> ActionLog:
        return ActionLog(pathlib.Path.home() / ".local" / "state" / "h2609" / "runs"
                         / f"{stamp}-{os.getpid()}{suffix}.jsonl")
    try:
        model = make_model(args.model, user_dir)
    except ModelError as error:
        print(f"h2609: {error}", file=sys.stderr)
        return 2
    try:
        servers, external = mcp.connect(user_dir / "mcp.json",
                                        lambda message: print(f"h2609: {message}", file=sys.stderr))
    except mcp.McpError as error:
        print(f"h2609: {error}", file=sys.stderr)
        return 2
    if args.acp:
        from .acp import AcpServer

        logs: list[ActionLog] = []

        def make_agent(cwd, ask, ask_continue):
            log = new_log(f"-{len(logs) + 1}")   # each session is an agent of its own
            logs.append(log)
            return build_agent(model, cwd, args.max_turns, args.max_cost, user_dir, args.mode, ask,
                               sandbox=not args.no_sandbox, log=log, max_seconds=args.max_seconds,
                               check=args.check, external=external, servers=servers, pass_env=args.pass_env,
                               ask_continue=ask_continue if args.mode == "default" else None)
        try:
            AcpServer(make_agent).serve()
        except KeyboardInterrupt:
            return 130
        finally:
            for log in logs:
                print(closing_line(log), file=sys.stderr)
            for server in servers:
                server.close()
        return 0
    log = new_log()
    agent = build_agent(model, pathlib.Path.cwd(), args.max_turns, args.max_cost,
                        user_dir, args.mode,
                        (lambda tool, a: ask_at_terminal(tool, a, agent.tools)) if sys.stdin.isatty() else None,
                        sandbox=not args.no_sandbox, log=log, max_seconds=args.max_seconds,
                        check=args.check, external=external, servers=servers, pass_env=args.pass_env,
                        ask_continue=ask_to_continue if args.mode == "default" and sys.stdin.isatty() else None)
    try:
        result = agent.run(args.task)
    except KeyboardInterrupt:
        print(f"[interrupted; {agent.turns} turns; cost {agent.cost:.4f}]\n{closing_line(log)}", file=sys.stderr)
        return 130
    finally:
        for server in servers:
            server.close()
    if result.text:
        print(result.text)
    checked = {True: "; check passed", False: "; check NOT passed", None: ""}[result.checked]
    print(f"[{result.status}{': ' + result.reason if result.reason else ''}{checked}; "
          f"{result.turns} turns; cost {result.cost:.4f}]", file=sys.stderr)
    print(closing_line(log), file=sys.stderr)
    return 0 if result.status == "answered" and result.checked is not False else 2


if __name__ == "__main__":
    raise SystemExit(main())
