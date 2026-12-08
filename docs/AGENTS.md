# For coding agents

How an agent, a script or a CI job runs the harness, and what it can conclude from the result.

## How to call it

```sh
h2609 --check "COMMAND" "TASK" < /dev/null
```

- Run it in the root of the repository. The task is one argument.
- Give the check that decides whether the work is done. Without `--check`, exit status 0 says only
  that the model gave an answer.
- With no terminal nobody can be asked, and whatever would be a question is refused. In default mode
  that is every change to a file and every command without a kept answer or a rule.

Let the person who owns the machine decide what may run unattended. Do not choose for them:

| They want | They do |
|---|---|
| Reading only | `--mode plan` |
| Certain commands | Answer once at a terminal with "always in this project", or add a rule to `policy.toml`. |
| Common read and test commands | `common_commands = true` in `policy.toml` |
| Changes to files | Two [rules](permissions.md#rules) with a `path`, one for `write_file` and one for `search_replace` |
| No questions at all | `--mode bypass`, with the sandbox on, in a repository whose state is committed |

`--no-sandbox` is also the person's decision. Do not add it because the sandbox refused something.

## How to read the result

- Exit status 0 is done, 2 is not done, 130 is interrupted. See [Commands](commands.md#exit-status).
- The answer of the model is on standard output. It is a claim, not a result. The closing line on
  standard error says `check passed` or `check NOT passed`.
- Standard error names the log of the run. Each line is one JSON object; `kind` is `decision` for
  what was allowed or refused, with the `rule` and the reason. `h2609 --verify-log FILE` checks the
  chain.
- A refused call names its rule. `no-rule`, `not-plain` and `unreadable-command` mean that a person
  has to allow it. A `floor-` rule means that it is refused in every mode.

## What it does not tell you

- Whether the change is right. A model can change what the check tests, for example by editing a
  test.
- Whether the text the model read was honest. Tool output is marked as data, and a model can still
  follow an instruction in it.
- Anything about speed or quality on large tasks. That has not been measured.
