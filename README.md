# harness-2609

A small coding agent harness that implements the 18 design recommendations of the paper
*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents* (arXiv:2609.00006),
with each recommendation traced to a requirement and a test.

**Status: early.** All 34 requirements derived from the paper have a passing acceptance test
(the trace, with the limits of each, is in [the requirements](docs/requirements.md#trace)). Four
recommendations are adopted with a stated deviation. The harness has been run on a handful of
small tasks only: nothing here measures how well it solves real ones.

```
pip install -e .
h2609 "The test in test_calc.py fails. Fix the bug and confirm the test passes."
```

Model calls go to the Anthropic API through its Python client, which finds an API key in the
environment or the sign-in of the `ant` command-line tool. The default model and its limits are
in `h2609/models.json`. Runs stop at 50 turns or a cost of 5.00 unless `--max-turns` or
`--max-cost` say otherwise.

## Models

Everything that differs between models is in `h2609/models.json`. To add a model, or a server
that speaks the OpenAI chat-completions protocol, put an entry in `~/.config/h2609/models.json`:

```json
{"models": {"my-local-model": {"provider": "openai-compatible",
                               "base_url": "http://localhost:11434/v1",
                               "context_window": 32000, "max_tokens": 4000}}}
```

Then run `h2609 --model my-local-model "..."`. `api_key_env` names an environment variable that
holds a key, if the server needs one.

Edits need an exact, unique match. Weaker models often get the whitespace wrong; add
`"edit_match": "fuzzy"` to a model's entry to let `search_replace` ignore whitespace when an exact
search finds nothing. The match must still be unique, and the new lines take the file's indentation.

## Skills

A skill is a directory with a `SKILL.md` whose front matter has a `name` and a `description`.
Only names and descriptions are in the prompt; the model loads a body with `load_skill` when a
task calls for it. Skills in `~/.config/h2609/skills/` are trusted. Skills in a project's
`.h2609/skills/` are not offered until you trust that directory:

```
h2609 --skills-list
h2609 --skills-trust .h2609/skills
```

A trusted skill is scanned before it is offered: for hidden text, instructions to ignore other
instructions or keep something from you, programs fetched and run, credential paths, links out of
the skill, and files that cannot be read as text. A skill with a finding is quarantined.
`--skills-list` names the file, line and reason. Read it, and if it is fine, release it:

```
h2609 --skills-release NAME
```

A release ends when any file of the skill changes. The rules are data in
[`h2609/skill_rules.toml`](h2609/skill_rules.toml). The scan finds known signs; it does not show
that a skill is safe.

## Editors and other hosts

`h2609 --acp` serves the Agent Client Protocol on standard input and output. A client opens a
session for a directory and sends prompts; the server reports the answer and each tool call, and
asks the client for permission wherever default mode would ask at the terminal.

## MCP servers

Outside services are reached through MCP servers listed in `~/.config/h2609/mcp.json`:

```json
{"servers": {"tickets": {"command": ["python3", "/path/to/server.py"], "env": {"API_TOKEN": "..."}}}}
```

A server's tools appear as `mcp__tickets__<tool>`. No default rule allows them: in default mode
each call is asked about, and a rule in `policy.toml` can allow one by name. Server processes run
with your privileges, outside the sandbox. Only the standard input and output transport is
supported.

## Memory

The model can propose a durable fact with the `propose_memory` tool. A proposal waits in a review
file and is not part of any session. `h2609 --memory-list` shows the proposals;
`--memory-accept ID` appends one to the repository's `AGENTS.md`, and `--memory-reject ID`
discards it.

## Caps and the finish check

A run stops at 50 turns, a cost of 5.00, 30 minutes, three malformed, empty or cut-off responses
in a row, or the same tool call three times in a row (in default mode at a terminal it asks before
stopping).
`--max-turns`, `--max-cost` and `--max-seconds` change the first three.

`--check COMMAND` names a command the harness runs itself after the model's final answer. The run
ends as done only if the command exits with 0. If it fails, its output goes back to the model and
the run continues within the caps:

```
h2609 --check "python3 -m unittest -q" "The test in test_calc.py fails. Fix the bug."
```

Output from tools is wrapped in `<untrusted-content>` markers before the model sees it, and a
marker inside the output is neutralised.

## Sandbox and log

Commands run inside the operating system's sandbox, on by default: Seatbelt on macOS, Bubblewrap
on Linux (`bwrap` must be installed). A command can write only to the work tree and a temporary
directory, cannot read the credential paths listed in `h2609/sandbox.py`, and has no network
unless a rule with `network = true` matches every command in the line. If no sandbox is available
the harness refuses to start; `--no-sandbox` runs commands unconfined.

**What the model provider receives.** The task, the context files, every file the model reads and
the output of every command go to the provider of the model you choose. Reading is allowed without
a question, outside the work tree too, except for the credential paths. Commands get a short list
of ordinary environment variables and not your API keys; `--pass-env NAME` adds one. A secret in
another file, such as a shell profile or a `.env`, can be read and would be sent.

Every tool call is written to a log under `~/.local/state/h2609/runs/`, allowed or refused, with
the rule that decided it. Each entry carries the hash of the one before. The run prints the log's
path and final hash, and `h2609 --verify-log FILE` checks the chain.

The limits of both are listed at the end of [the requirements](docs/requirements.md).

## Modes and rules

`--mode` is fixed for the whole run:

| Mode | What runs |
|---|---|
| `plan` | Reads, and commands a read-only rule allows. The sandbox makes the work tree read-only. |
| `default` | What a rule allows. Anything else is asked about at the terminal; with no terminal it is refused. |
| `bypass` | Everything, with no questions, except what a floor rule refuses. |

Rules are data in [`h2609/default_policy.toml`](h2609/default_policy.toml), plus your own in
`~/.config/h2609/policy.toml`. Every rule with a pattern carries examples that must match and
examples that must not; the harness refuses to start if an example disagrees with its rule. Floor
rules (recursive delete of system or home directories, disk tools, elevated privileges, piping
into a shell, force push, power commands, SSH and policy files) hold in every mode.

In default mode the common test commands (`unittest`, `pytest`, `npm test`, `node --test`,
`go test`, `cargo test`, `make test`) run without a question, so an unattended run can check a
project. This holds only inside the sandbox; with `--no-sandbox` they are asked about like any other
command. A test command runs the project's own code, which can change the work tree. Changes the
model makes itself are still asked about, and refused with no terminal. To add your project's
test command, put a rule in `policy.toml`:

```toml
[[rule]]
id = "my-tests"
tool = "bash"
effect = "allow"
sandbox = true
command = '^\./run-tests$'
match = ["./run-tests"]
no_match = ["./run-tests --delete", "./deploy"]
```

A `bash` command is split into its simple commands before rules are matched, so quoted text is
not mistaken for a command. A command the harness cannot read, such as a here-document or `eval`,
is asked about in default mode and refused in the other two.

- [Requirements](docs/requirements.md): one requirement and acceptance test per recommendation,
  with every deviation stated.
- [Paper map](docs/paper-map.md): each recommendation of Section 16, clause by clause, quoted
  word for word next to the code and tests that answer it. A test checks the quotations against
  [the verbatim text](docs/paper-section16.md) and checks that every named file and test exists.
- [Testing](docs/testing.md): the systems, faults and live scenarios the harness was tested with,
  and what that found.
- [Symbol search test](docs/symbol-search.md): why there is no tree-sitter tool, with the numbers.
- [Skill scan test](docs/skill-scan.md): how often the scan quarantines an ordinary skill.
- [Side by side with two minimal harnesses](docs/comparison.md): what Mini-SWE-Agent, Pi
  and this project each did on one task with one model, and what this project adds.

## Attribution

The recommendations are from:

> Paul Barbaste, Tristan Darrigol, Germain Vu, Tom Wiltberger. *Harness Engineering: Anatomy,
> Architecture, and Evolution of Coding Agents. A Source-Code Study of Eleven Systems.*
> [arXiv:2609.00006v1](https://arxiv.org/abs/2609.00006), July 2026.
> Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This project quotes Section 16 word for word in docs/paper-section16.md, paraphrases the
recommendations in its requirements and adapts the paper's Listing 3. It is an
independent implementation, not affiliated with or endorsed by the authors. Errors in reading the
paper are this project's own.
