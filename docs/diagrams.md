# Diagrams

How the harness works, from the whole to its parts. The sources are the `.mmd` files in
[diagrams](diagrams), and `python3 scripts/diagrams.py` draws them again. The
[presentation](harness-2609.pptx) shows simpler versions as shapes that can be edited.

1. [What is enforced](#what-is-enforced)
2. [Overview](#overview)
3. [The agent loop](#the-agent-loop)
4. [Permission for a tool call](#permission-for-a-tool-call)
5. [What each part can reach](#what-each-part-can-reach)
6. [Compaction](#compaction)
7. [How a run ends](#how-a-run-ends)
8. [Skills, MCP servers and memory](#skills-mcp-servers-and-memory)
9. [A session in an editor](#a-session-in-an-editor)
10. [One task, step by step](#one-task-step-by-step)
11. [File map](#file-map)

**Colours.** A thick border marks a control that the harness or the operating system enforces. Green is a
good end, red is a refusal or a stop. Yellow with a dashed border is the part that needs your
attention: it is not confined, or it is about to be replaced by a summary.

## What is enforced

Read this first. It says how much each box below protects you.

| Control | Enforced by | Covers | Does not cover |
|---|---|---|---|
| Sandbox | The operating system | Shell commands and the finish check | MCP servers, and anything with `--no-sandbox` |
| Path check | The harness | The three file tools. Credential paths stay closed in every mode, and changes are limited to the work tree and a temporary directory | Shell commands, which the sandbox confines. With `--no-sandbox` the limit on changes is gone |
| Policy | The harness, before every tool call | Every tool, MCP tools too | What a program does once it runs. Rules read text, and text can be disguised |
| Caps | The harness, before every turn | Turns, cost, time, faulty answers, repeated calls | A single long turn, which can pass the cost or time cap before it is counted |
| Finish check | The harness, after the final answer | Whether your command exits with 0 | Runs without `--check` |
| Markers around tool output | Nothing. The model is told that it is data | | A model can still follow instructions that it reads there |

[Limitations and security](limitations-and-security.md) has the details.

## Overview

![The person, the model provider, the harness process, the sandbox, the MCP servers and the action log](diagrams/overview.svg)

The model only proposes. The loop sends each tool call through the policy, and the log receives the
decision and the result. Shell commands run in the operating system's sandbox. MCP servers do not.

## The agent loop

![The loop from the task through caps, model call, tool calls and finish check to its four endings](diagrams/loop.svg)

There is one loop. Caps and compaction are separate objects that it calls before each turn, so
a new one does not change the loop. Tool calls run one after the other, in the order the model gave.
An error is returned to the model, which can try again.

## Permission for a tool call

![How a tool call is allowed, asked about or denied](diagrams/permission.svg)

- **Floor rules** come first and hold in every mode, bypass mode too.
- **A line is plain** when it has nothing in it that the shell would turn into something else. Rules
  allow only plain lines.
- **An answer** counts for exactly that command line, or for that tool on that file. For an MCP tool,
  an answer for the session covers every later call of that tool, whatever its arguments. "Always in this
  project" and "never in this project" exist for commands only and are kept between sessions.
- **With nobody to ask,** as in a script, a question is a no.

[Permissions](permissions.md) describes the modes and how to write rules.

## What each part can reach

![What shell commands, file tools and MCP servers can read and write](diagrams/sandbox.svg)

This is the state with the sandbox on and in default mode. In plan mode the work tree cannot be
written. The finish check never gets the network, also where a rule grants it to the same command.

With `--no-sandbox` commands are as free as the MCP servers. The file tools stay closed to the red
paths, but can change any other file that the policy allows.

## Compaction

![The conversation before and after compaction](diagrams/compaction.svg)

The distance is 16,000 tokens, or a quarter of the window where that is smaller. A model entry can
set another one. A second compaction updates the first summary and does not start again. A tool call
stays with its result. If no whole summary comes back, the conversation stays as it was.

## How a run ends

![The caps, the finish check and the endings with their exit statuses](diagrams/endings.svg)

The numbers are the defaults. `--max-turns`, `--max-cost` and `--max-seconds` change the first three.
The check is run by the harness, so the model's word is not enough. The model may still change files
that the command uses, such as the tests.

## Skills, MCP servers and memory

![How skills, MCP servers and proposed facts reach the model](diagrams/extensions.svg)

A person decides about each of the three: by trusting a skills directory,
by listing a server in the user's own configuration, or by accepting a proposed fact. The scan
of a skill looks for known signs and does not prove that the skill is safe. The repository's own
`AGENTS.md` and `CLAUDE.md` are different: they are loaded without a question and without a scan.

## A session in an editor

![The messages between the editor, the harness and the model](diagrams/editor.svg)

`h2609 --acp` speaks the Agent Client Protocol on standard input and output. Each session has its own
conversation and its own log.

## One task, step by step

![A task that reads a file, edits it after a question and ends with a passing check](diagrams/task.svg)

The decision is logged before the tool runs and the result after it, so a call that never came back
can be seen in the log.

## File map

| Part | Files | Requirements |
|---|---|---|
| Loop and finish check | `h2609/loop.py`, `h2609/cli.py` (builds the agent and runs the check) | REQ-01, REQ-02, REQ-32 |
| Caps | `h2609/policies.py` | REQ-02, REQ-31 |
| Compaction | `h2609/compaction.py` | REQ-13 to REQ-16 |
| Models and providers | `h2609/models.py`, `h2609/anthropic_provider.py`, `h2609/openai_provider.py` | REQ-03, REQ-04 |
| Tools | `h2609/tools.py`, `h2609/fuzzy.py`, `h2609/deferred.py` | REQ-05 to REQ-08 |
| Policy | `h2609/policy.py`, `h2609/shellsplit.py`, `h2609/answers.py`, `h2609/question.py` (what the person is shown), `h2609/default_policy.toml` | REQ-18, REQ-19, REQ-22, REQ-23, REQ-34 |
| Sandbox | `h2609/sandbox.py`, `h2609/sandbox_limits.toml` | REQ-20, REQ-22 |
| Log | `h2609/actionlog.py` | REQ-21 |
| Context files and memory | `h2609/context.py`, `h2609/memory.py` | REQ-09, REQ-10, REQ-12 |
| Skills | `h2609/skills.py`, `h2609/skillscan.py`, `h2609/skill_rules.toml` | REQ-11, REQ-27, REQ-29 |
| MCP | `h2609/mcp.py` | REQ-08, REQ-11, REQ-28 |
| Editor | `h2609/acp.py` | REQ-25 |
| Markers around tool output | `h2609/untrusted.py` | REQ-33 |
