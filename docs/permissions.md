# Permissions

What decides whether a tool call runs, is asked about or is refused.

## Modes

`--mode` is fixed for the whole run:

| Mode | What runs |
|---|---|
| `plan` | Reads, and commands a read-only rule allows. The built-in ones are off without the sandbox (see [Common commands](#common-commands)). The sandbox makes the work tree read-only. |
| `default` | Reads, and what a rule of yours or a kept answer allows. Anything else is asked about at the terminal; with no terminal it is refused. |
| `bypass` | Everything, with no questions, except what a floor rule refuses and commands that the harness cannot read. Your own rules that deny count only with `floor = true`, and an answer "never" does not count. |

## Questions and kept answers

**Every shell command is asked about in default mode.** You can allow it once, for this session or
always in this project, or refuse it once or always in this project. An answer "always in this
project" or "never in this project" is kept for exactly that command line in that directory, in
`~/.config/h2609/answers/`, and the next run does not ask again:

```
h2609 --answers-list
h2609 --answers-forget ID
```

A kept answer covers what the command runs, such as a script or the project's tests, also after that
has changed. One given with the sandbox on does not count with `--no-sandbox`. It does not lift a
floor rule, a rule of yours that denies, or plan mode. Without a terminal, commands that you have
not allowed before are refused.

An answer for the session covers the exact command line as a whole, the same tool on the same file,
or, for an MCP tool, every call of that tool; the question says which. Only answers about commands
can be kept for a project.

The question shows the whole call: the command line, or the change to a file as a difference.
Characters that a screen would hide are written as escapes.

## Common commands

To let common commands run without a question, such as `ls`, `git status` and, in the sandbox,
`pytest`, `npm test` or `make test`, put `common_commands = true` at the top of `policy.toml`. The
rules that decide this read the text of a command. Reviewers found disguised commands that such
rules let through ([review](review.md)), so they are off by default. They are in force in plan mode
with the sandbox, where a command can write only to a temporary directory and has no network. In
plan mode without the sandbox, only `common_commands = true` or a rule of yours with
`read_only = true` allows a command.

## Rules

Rules are data in [`h2609/default_policy.toml`](../h2609/default_policy.toml), plus your own in
`~/.config/h2609/policy.toml`. Every rule with a pattern carries examples that must match and
examples that must not; the harness refuses to start if an example disagrees with its rule. Floor
rules (recursive delete of system or home directories, disk tools, elevated privileges, piping into
a shell, force push, power commands) hold in every mode. So do those for SSH files and for changes
to the harness's own files, but only for the file tools. For commands the sandbox protects these
files, and with `--no-sandbox` nothing does.

You can also allow commands by a pattern. Put a rule in `policy.toml`:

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

| Field | Meaning |
|---|---|
| `id` | The name of the rule in the log. |
| `tool` | `bash`, `read_file`, `write_file`, `search_replace`, `load_skill`, `propose_memory`, `tool_search`, an MCP tool as `mcp__SERVER__TOOL`, or `*`. |
| `effect` | `deny` (the default), `ask` or `allow`. |
| `command`, `url`, `path` or `raw` | The pattern, one of the four. The first two and `raw` are regular expressions, `path` is a file pattern. `raw` is matched against the whole command line and can only deny. |
| `match`, `no_match` | Examples. Needed with a pattern. |
| `reason` | Told to the model when the rule refuses a call. |
| `floor` | The rule holds in every mode. For rules that deny. |
| `read_only` | The rule also counts in plan mode. |
| `network` | Gives the network to a line that is plain and in which every command matches such a rule. Needs `command` or `url`. A yes to a question does not give a command the network. |
| `sandbox` | The rule counts only when commands run in the sandbox. |
| `expansions` | The rule also covers words that the shell may turn into an option. |
| `common` | The rule counts only where the common commands do. |

In default and plan mode a rule that denies goes before an answer, an answer before a rule that
asks, and that before a rule that allows. In plan mode an answer that allows does not count.

`path` is matched against the absolute path of the file, so begin it with `/`, `~` or `*`. `*` also
matches `/`. A rule names one tool, so to allow all changes below a directory, write this rule and
the same one for `search_replace`:

```toml
[[rule]]
id = "write-in-src"
tool = "write_file"
effect = "allow"
path = "~/project/src/*"
match = ["~/project/src/a.py", "~/project/src/deep/b.py"]
no_match = ["~/project/setup.py"]
```

## How a command line is read

A `bash` command is split into its simple commands before rules are matched, so quoted text is not
mistaken for a command. A command the harness cannot read, such as a here-document or `eval`, is
asked about in default mode and refused in the other two. Your own rules that deny are applied to it
roughly, word by word, so one can also refuse a command that only contains the text.

A rule can only allow a plain line: words without braces, quoted text, `$NAME`, `$?`, comments, the
separators `;`, `&&`, `||`, `|` and line breaks, and redirections that write no file. A line with
anything else, such as `$(...)`, `( )`, `if` or `> file`, is asked about in default mode, whatever
the rules say, and refused in plan mode. The shell's language has too many corners to be sure what
such a line runs. For the same reason the floor rules find the usual spellings of a command in
bypass mode, not every one.

A rule that allows a command does not cover one with a word that the shell may turn into an option,
such as `*`, `$X` or `{a,b}`: with a file named `-delete`, `find *` deletes. Write `./*` instead, or
put `expansions = true` in a rule for a program whose options are all harmless.

The limits of all this are in
[Limitations and security](limitations-and-security.md#policy-and-command-lines).
