# harness-2609

[![Release](https://img.shields.io/github/v/release/jacob-adm/harness-2609?style=flat-square&color=0F6378&label=release)](https://github.com/jacob-adm/harness-2609/releases/latest) [![Python](https://img.shields.io/badge/python-3.11%2B-0F6378?style=flat-square&color=0F6378&label=python)](https://github.com/jacob-adm/harness-2609/blob/main/pyproject.toml) [![License](https://img.shields.io/github/license/jacob-adm/harness-2609?style=flat-square&color=0F6378&label=license)](https://github.com/jacob-adm/harness-2609/blob/main/LICENSE) [![Paper](https://img.shields.io/badge/arXiv-2609.00006-0F6378?style=flat-square)](https://arxiv.org/abs/2609.00006)

harness-2609 is an independent implementation of the design recommendations in
[*Harness Engineering: Anatomy, Architecture, and Evolution of Coding Agents*](https://arxiv.org/abs/2609.00006)
by Paul Barbaste, Tristan Darrigol, Germain Vu and Tom Wiltberger. The paper dissects the source
code of eleven production coding harnesses and closes with 18 design recommendations and a 90-line
minimum viable harness. This project builds a working coding agent harness from them.

The [paper map](https://github.com/jacob-adm/harness-2609/blob/main/docs/paper-map.md)
quotes the recommendations clause by clause, next to the code and the tests that implement each one.
Four recommendations are adopted with a deviation, and the
[requirements](https://github.com/jacob-adm/harness-2609/blob/main/docs/requirements.md)
give the reason for each. The acceptance tests are this project's reading of the paper, and any error
in that reading is its own. The project is unofficial and is not affiliated with or endorsed by the
authors.

It has been run with live models on small tasks and on macOS only. How well it solves real tasks has
not been measured. AI agents reviewed the code and tested the safety controls. No person has tested the
controls. [Limitations and security](https://github.com/jacob-adm/harness-2609/blob/main/docs/limitations-and-security.md)
and [the review](https://github.com/jacob-adm/harness-2609/blob/main/docs/review.md)
have the details.

## Example output

A bug fix in default mode. The harness asks before it runs a command or changes a file, and runs the
check itself at the end. The program, the sandbox and the files are real, and the model's side
is scripted for the picture.

<p align="center"><img src="https://raw.githubusercontent.com/jacob-adm/harness-2609/main/docs/screenshots/run.svg" alt="h2609 asking about a command and an edit, then passing the check"></p>

What the run left behind, an answer that is kept for this project and a log whose entries are
chained by hashes.

<p align="center"><img src="https://raw.githubusercontent.com/jacob-adm/harness-2609/main/docs/screenshots/after.svg" alt="h2609 --answers-list and h2609 --verify-log"></p>

## Requirements

- macOS or Linux, and Python 3.11 or later. Windows is not supported.
- On Linux, Bubblewrap (`bwrap`), allowed to create user namespaces. Ubuntu 24.04 needs
  `sysctl kernel.apparmor_restrict_unprivileged_userns=0`, or a profile for `bwrap`. macOS has its
  sandbox built in.
- A model. The default is `claude-opus-5-5` from Anthropic, with an API key in `ANTHROPIC_API_KEY`
  or the sign-in of the `ant` command-line tool. A server that speaks the OpenAI chat-completions
  protocol, such as a local one, works too.
- One Python dependency, `anthropic`, which is installed with it.

## Install

Use [pipx](https://pipx.pypa.io). It gives the program an environment of its own and puts
`h2609` on your `PATH`, so it also works while a project's environment is active.
`brew install pipx` or `sudo apt install pipx` installs it, and `pipx ensurepath` sets up the
`PATH`.

From GitHub

```
pipx install git+https://github.com/jacob-adm/harness-2609
```

From a clone

```
git clone https://github.com/jacob-adm/harness-2609
cd harness-2609
pipx install .
```

In a virtual environment, `pip install` works in place of `pipx install`. Check the install.

```sh
h2609 --version
```

```text
h2609 0.1.0
```

## How it works

<p align="center"><img src="https://raw.githubusercontent.com/jacob-adm/harness-2609/main/docs/diagrams/run.svg" alt="One run, from the task through caps, model, policy, sandbox and log to the check"></p>

1. **One loop.** The harness calls the model, runs the tool calls it returns in order and repeats
   until an answer has none. The built-in tools are `bash`, `read_file`, `write_file`
   and `search_replace`.
2. **Every call is judged.** Rules in a data file, the mode of the run and your kept answers decide
   whether a call runs, is asked about or is refused. In default mode every shell command is asked
   about until you have answered. See
   [Permissions](https://github.com/jacob-adm/harness-2609/blob/main/docs/permissions.md).
3. **Commands run in the operating system's sandbox.** They write only to the work tree and a
   temporary directory, cannot read the listed credential paths, and have no network unless a rule
   grants it. If the sandbox does not start, neither does the harness.
4. **Every call is logged.** The log has the call, the rule that decided it and the outcome, and
   each entry carries the hash of the one before.
5. **Runs end.** Caps on turns, cost, time and repeated calls stop a run. With `--check COMMAND` the
   harness runs the check itself, and the run counts as done only if it passes.
6. **Long conversations are compacted.** Near the end of the model's window, older turns are merged
   into a summary and the task is kept word for word.

## Commands

```
h2609 [--mode plan|default|bypass] [--check COMMAND] [--model MODEL] TASK    run a task in the current directory
h2609 --acp                                                                  serve an editor over the Agent Client Protocol
h2609 --answers-list | --answers-forget ID                                   kept answers about commands
h2609 --skills-list | --skills-trust DIR | --skills-release NAME             skills
h2609 --memory-list | --memory-accept ID | --memory-reject ID                facts the model proposed
h2609 --verify-log FILE                                                      check the log of a run
```

See [Commands](https://github.com/jacob-adm/harness-2609/blob/main/docs/commands.md) for every
option, the files the harness uses and the exit status.

## Quick start

With the default model, set the key first. A run stops at a cost of 5 US dollars, checked between
model calls, unless `--max-cost` says otherwise.

```sh
export ANTHROPIC_API_KEY=...
```

In the directory of a project, let it look and change nothing.

```sh
h2609 --mode plan "Explain how this project is tested."
```

Fix something, with your project's own test command as the check. Commands use the `python3` that is
first on your `PATH`, so activate the project's environment first if it has one.

```sh
h2609 --check "python3 -m unittest -q" "The test in test_calc.py fails. Fix the bug."
```

Use a local model. Put an entry in `~/.config/h2609/models.json`. The name of the entry is sent to
the server as the name of the model, so use the server's own name for it.

```json
{"models": {"gpt-oss:20b": {"provider": "openai-compatible",
                            "base_url": "http://localhost:11434/v1",
                            "context_window": 32000, "max_tokens": 4000}}}
```

```sh
h2609 --model gpt-oss:20b "Add a docstring to every function in calc.py."
```

The task, the files the model reads and the output of every command go to the provider of the model
you choose. See
[What the model provider receives](https://github.com/jacob-adm/harness-2609/blob/main/docs/limitations-and-security.md#what-the-model-provider-receives).

## Documentation

**Using it**

- [Commands](https://github.com/jacob-adm/harness-2609/blob/main/docs/commands.md) lists every option,
  the files the harness uses, caps, the finish check and exit status.
- [Permissions](https://github.com/jacob-adm/harness-2609/blob/main/docs/permissions.md) covers modes,
  questions and kept answers, rules of your own, and how a command line is read.
- [Configuration](https://github.com/jacob-adm/harness-2609/blob/main/docs/configuration.md) covers models, skills, MCP servers, memory and editors.
- [Limitations and security](https://github.com/jacob-adm/harness-2609/blob/main/docs/limitations-and-security.md) covers the sandbox, the log, what the model provider receives, and every known limit.
- [For coding agents](https://github.com/jacob-adm/harness-2609/blob/main/docs/AGENTS.md) shows how an
  agent or a script runs the harness unattended and reads the result.

**How it works**

- [Diagrams](https://github.com/jacob-adm/harness-2609/blob/main/docs/diagrams.md) show the loop,
  permissions, sandbox, compaction, endings, extensions, an editor session and one task step by step.
- [Presentation](https://github.com/jacob-adm/harness-2609/blob/main/docs/harness-2609.pptx) covers the
  paper, the harness, the evidence and the limits in 15 slides, as a PowerPoint file.

**The paper**

- [Requirements](https://github.com/jacob-adm/harness-2609/blob/main/docs/requirements.md) state what each
  recommendation requires here, with acceptance tests and every deviation.
- [Paper map](https://github.com/jacob-adm/harness-2609/blob/main/docs/paper-map.md) quotes Section 16
  clause by clause, word for word, next to the code and tests that answer it.
- [Section 16](https://github.com/jacob-adm/harness-2609/blob/main/docs/paper-section16.md) has the
  recommendations as published.

**The evidence**

- [Testing](https://github.com/jacob-adm/harness-2609/blob/main/docs/testing.md) describes the systems,
  faults and live scenarios the harness was tested with, and what that found.
- [Review](https://github.com/jacob-adm/harness-2609/blob/main/docs/review.md) records what reviewers who
  did not write the code found, and what became of it.
- [Side by side with two minimal harnesses](https://github.com/jacob-adm/harness-2609/blob/main/docs/comparison.md) runs Mini-SWE-Agent, Pi and this project on one task with one model.
- [Symbol search test](https://github.com/jacob-adm/harness-2609/blob/main/docs/symbol-search.md) explains why there is no tree-sitter tool, with the numbers.
- [Skill scan test](https://github.com/jacob-adm/harness-2609/blob/main/docs/skill-scan.md) measures how
  often the scan quarantines an ordinary skill.

**The project**

- [Contributing](https://github.com/jacob-adm/harness-2609/blob/main/CONTRIBUTING.md) explains how to run the
  tests and contribute a change.
- [Reporting a vulnerability](https://github.com/jacob-adm/harness-2609/blob/main/SECURITY.md)

## Citation

[CITATION.cff](https://github.com/jacob-adm/harness-2609/blob/main/CITATION.cff) has the entries for
this software and for the paper. The recommendations are from this paper.

> Paul Barbaste, Tristan Darrigol, Germain Vu, Tom Wiltberger. *Harness Engineering: Anatomy,
> Architecture, and Evolution of Coding Agents. A Source-Code Study of Eleven Systems.*
> [arXiv:2609.00006v1](https://arxiv.org/abs/2609.00006), July 2026.
> Licensed [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/).

This project quotes Section 16, except the code of Listing 3, word for word in
[docs/paper-section16.md](https://github.com/jacob-adm/harness-2609/blob/main/docs/paper-section16.md),
paraphrases the recommendations in its requirements and adapts Listing 3. Errors in reading the
paper are this project's own.

## License

Apache License 2.0; see [LICENSE](https://github.com/jacob-adm/harness-2609/blob/main/LICENSE). Text
quoted or adapted from the paper stays under the paper's license, CC BY 4.0.
