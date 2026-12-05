# harness-2609

A small coding agent harness that implements the 18 design recommendations of the paper
*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents* (arXiv:2609.00006),
with each recommendation traced to a requirement and a test.

**Status: early.** The loop, the four tools, context files, compaction, policy rules, approval
modes, the sandbox and the action log exist and are tested (19 of 34 requirements; the trace is in
[the requirements](docs/requirements.md#trace)). It has been run on a handful of small tasks only.

```
pip install -e .
h2609 "The test in test_calc.py fails. Fix the bug and confirm the test passes."
```

Model calls go to the Anthropic API through its Python client, which finds an API key in the
environment or the sign-in of the `ant` command-line tool. The default model and its limits are
in `h2609/models.json`. Runs stop at 50 turns or a cost of 5.00 unless `--max-turns` or
`--max-cost` say otherwise.

## Sandbox and log

Commands run inside the operating system's sandbox, on by default: Seatbelt on macOS, Bubblewrap
on Linux (`bwrap` must be installed). A command can write only to the work tree and a temporary
directory, cannot read the credential directories listed in `h2609/sandbox.py`, and has no network
unless a rule with `network = true` matches every command in the line. If no sandbox is available
the harness refuses to start; `--no-sandbox` runs commands unconfined.

Every tool call is written to a log under `~/.local/state/h2609/runs/`, allowed or refused, with
the rule that decided it. Each entry carries the hash of the one before. The run prints the log's
path and final hash, and `h2609 --verify-log FILE` checks the chain.

The limits of both are listed at the end of [the requirements](docs/requirements.md).

## Modes and rules

`--mode` is fixed for the whole run:

| Mode | What runs |
|---|---|
| `plan` | Reads, and commands a read-only rule allows. No file is written. |
| `default` | What a rule allows. Anything else is asked about at the terminal; with no terminal it is refused. |
| `bypass` | Everything, with no questions, except what a floor rule refuses. |

Rules are data in [`h2609/default_policy.toml`](h2609/default_policy.toml), plus your own in
`~/.config/h2609/policy.toml`. Every rule with a pattern carries examples that must match and
examples that must not; the harness refuses to start if an example disagrees with its rule. Floor
rules (recursive delete of system or home directories, disk tools, elevated privileges, piping
into a shell, force push, power commands, SSH and policy files) hold in every mode.

A `bash` command is split into its simple commands before rules are matched, so quoted text is
not mistaken for a command. A command the harness cannot read, such as a here-document or `eval`,
is asked about in default mode and refused in the other two.

- [Requirements](docs/requirements.md): one requirement and acceptance test per recommendation,
  with every deviation stated.
- [Side by side with two minimal harnesses](docs/comparison.md): what Mini-SWE-Agent and Pi
  already do, and what this project adds.

## Attribution

The recommendations are from:

> Paul Barbaste, Tristan Darrigol, Germain Vu, Tom Wiltberger. *Harness Engineering: Anatomy,
> Architecture, and Evolution of Coding Agents. A Source-Code Study of Eleven Systems.*
> [arXiv:2609.00006v1](https://arxiv.org/abs/2609.00006), July 2026.
> Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This project paraphrases the recommendations and adapts the paper's Listing 3. It is an
independent implementation, not affiliated with or endorsed by the authors. Errors in reading the
paper are this project's own.
