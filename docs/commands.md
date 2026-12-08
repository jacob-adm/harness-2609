# Commands

`h2609 TASK` runs one task in the current directory. The answer goes to standard output. Questions,
the closing line with the result and cost, and the path and final hash of the log go to standard
error.

## Options of a run

| Option | Meaning |
|---|---|
| `--mode plan\|default\|bypass` | What may run without a question. See [Permissions](permissions.md). Default: `default`. |
| `--model MODEL` | A model from the model data. See [Configuration](configuration.md#models). |
| `--check COMMAND` | A command that has to pass before the run counts as done. |
| `--max-turns N` | Model calls in a run. Default: 50. |
| `--max-cost N` | Cost of a run in US dollars, computed from the prices in the model data. Default: 5.00. |
| `--max-seconds N` | Wall-clock time of a run. Default: 1800. |
| `--pass-env NAME` | Let commands see this environment variable. Repeat it for more. |
| `--no-sandbox` | Run commands without the operating system's sandbox, and let the file tools write outside the work tree. The file tools still cannot open the credential paths. |
| `--acp` | Serve the Agent Client Protocol on standard input and output. The other options apply to every session. |

## Other commands

| Command | Meaning |
|---|---|
| `h2609 --answers-list` | The kept answers: number, `always` or `never`, whether the sandbox was on, directory and command. |
| `h2609 --answers-forget ID` | Delete one. |
| `h2609 --skills-list` | The skills, whether each is trusted or quarantined, and why. |
| `h2609 --skills-trust DIR` | Trust a skills directory. |
| `h2609 --skills-release NAME` | Offer a quarantined skill as long as its contents do not change. |
| `h2609 --memory-list` | The facts that the model proposed. |
| `h2609 --memory-accept ID` | Add one to the repository's context file. |
| `h2609 --memory-reject ID` | Discard one. |
| `h2609 --verify-log FILE` | Check the chain of a log and print its final hash. |
| `h2609 --version`, `h2609 --help` | |

## Caps

A run stops at 50 turns, a cost of 5.00, 30 minutes, three malformed, empty or cut-off responses in
a row, or the same tool calls in three turns in a row (in default mode it asks before stopping, at a
terminal or in an editor). Caps are checked between turns, so a run can end above its cost by one
turn. In an editor they count for each prompt, so a session can cost more than `--max-cost`.
`--max-turns`, `--max-cost` and `--max-seconds` change the first three.

## The finish check

`--check COMMAND` names a command the harness runs itself after the model's final answer. The run
ends as done only if the command exits with 0. If it fails, its output goes back to the model and
the run continues within the caps:

```
h2609 --check "python3 -m unittest -q" "The test in test_calc.py fails. Fix the bug."
```

## Exit status

| Status | Meaning |
|---|---|
| 0 | The run ended with an answer, and the check passed if there was one. Other commands: done. |
| 1 | `--verify-log` found a broken chain, or a list, trust, release, accept, reject or forget command failed. |
| 2 | The run was stopped by a cap, ended with an error or did not pass the check, or it did not start because of a wrong option, rule, model or MCP file, or a missing sandbox. `--verify-log`: the file cannot be read. |
| 130 | Interrupted, by Ctrl-C or a signal to end. |

## Files

| Path | Content |
|---|---|
| `~/.config/h2609/models.json` | Models of your own. |
| `~/.config/h2609/policy.toml` | Rules of your own, and `common_commands`. |
| `~/.config/h2609/mcp.json` | MCP servers. |
| `~/.config/h2609/skills/` | Skills that are trusted. |
| `~/.config/h2609/trusted-skill-dirs.txt` | Directories trusted with `--skills-trust`. Delete a line to end the trust. |
| `~/.config/h2609/released-skills.txt` | Hashes of the contents released with `--skills-release`. Delete the file to end all releases. |
| `~/.config/h2609/AGENTS.md`, `CLAUDE.md` | Context for every project. |
| `~/.config/h2609/answers/` | Kept answers. |
| `~/.config/h2609/memory-inbox.jsonl` | Proposed facts. |
| `~/.local/state/h2609/runs/` | One log for each run or editor session. |
| `.h2609/skills/` in a project | Skills that are offered once you trust the directory. |
