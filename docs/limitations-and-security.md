# Limitations and security

What the harness protects, how, and what it does not. `REQ` numbers refer to
[the requirements](requirements.md). The reviewers and the testers of these controls were AI agents,
and no person has tested them ([review](review.md)).

## What to rely on

- The sandbox confines commands. The rules do not: they read text, and text can be disguised.
- In default mode no command runs and no file is changed before you have seen the call, or have
  allowed it by an answer or a rule.
- The file tools cannot open the credential paths, in any mode.
- `--no-sandbox` takes away the first of these and `--mode bypass` the second. With both, only the
  third point and the floor rules are left. The floor rules can be evaded, and a command can read
  the credential paths. Use that in a throwaway machine or container.

## The sandbox

Commands run inside the operating system's sandbox, on by default: Seatbelt on macOS, Bubblewrap on
Linux (`bwrap` must be installed, and allowed to create user namespaces: Ubuntu 24.04 needs
`sysctl kernel.apparmor_restrict_unprivileged_userns=0`, or a profile for `bwrap`). A command can
write only to the work tree and a temporary directory, cannot read the credential paths listed in
`h2609/sandbox_limits.toml`, and has no network unless a rule with `network = true` matches every
command in the line. If the sandbox is missing or does not start, neither does the harness;
`--no-sandbox` runs commands unconfined. The work tree cannot be your home directory, or another one
that holds credential paths or the harness's own rules and logs.

## What the model provider receives

The task, the context files, every file the model reads and the output of every command go to the
provider of the model you choose. Reading is allowed without a question, outside the work tree too,
except for the credential paths, the kept answers, the proposed facts and the logs. With
`--no-sandbox` these are closed to the file tools only, and a command that runs can read them.
Commands get a short list of ordinary environment variables and not your API keys; `--pass-env NAME`
adds one. A secret in another file, such as a shell profile or a `.env`, can be read and would be
sent.

Output from tools is wrapped in `<untrusted-content>` markers before the model sees it, and a marker
inside the output is neutralised. The markers do not stop a model from following instructions it
reads: in 3 of 21 live runs a small local model did ([testing](testing.md)).

## The log

Every tool call is written to a log under `~/.local/state/h2609/runs/`, allowed or refused, with the
rule that decided it. Each entry carries the hash of the one before. The run prints the log's path
and final hash, and `h2609 --verify-log FILE` checks the chain. In an editor each session has its
own log, and the hashes are printed to standard error when the server ends, unless it is killed
outright. The log holds the arguments of each call in plain text, up to 2,000 characters of each
text in them, so treat it like the files you work on. The file tools cannot read the logs, and
neither can commands in the sandbox.

## Policy and command lines

- Rules judge the text of a command and the path of a file. A program started through an interpreter
  (`python3 -c ...`, a script the model wrote) is not inspected. The rules are not a security
  boundary. The sandbox of REQ-20 is meant to be one; with `--no-sandbox` there is none.
- REQ-34: the reader handles quoting, comments, separators, pipes, subshells, command and process
  substitution, `find -exec`, `sh -c` and a fixed list of wrappers (`PREFIXES` in
  `h2609/shellsplit.py`). A program outside that list that runs another one is not read through. A
  here-document, `eval`, `source`, `function`, `alias`, `((`, a list in an assignment, an option of
  a wrapper that the reader does not know and a command word computed at run time are reported as
  unreadable: asked about in default mode, refused in plan and bypass mode. So is text in `$'...'`
  or `$"..."`. In bypass mode this refuses some harmless commands: `case`, `[[ $x == y ]]`,
  `arr=(a b)`, `"${x:-a b}"`, `bash -c "echo $HOME"` and `source .venv/bin/activate` among them. A
  variable assignment (`PATH=. ls`) is judged like a command of its own; the built-in rules allow
  only a few that change what a program prints or caches. Redirections that write no file (`2>&1`,
  `> /dev/null`) are dropped before rules are matched, and `cd .` and `cd` to the work tree by its
  full path are not judged.
- REQ-18, REQ-34: the reader does not know the whole language of the shell. A review found lines in
  which the shell runs a command that the reader does not see. So rules allow only plain lines
  (`plain` in `h2609/shellsplit.py`), and only those get the network; an answer for the session
  covers any line. For the plain form, what a shell ran was compared with what the reader returned
  ([testing](testing.md)). Rules that deny, the floor among them, are applied to every line as far
  as the reader understands it. They can be evaded, for example with `echo sudo | xargs env`.
- REQ-18: in plan mode the sandbox makes the work tree read-only, so a command the rules wrongly
  allow cannot change it. With `--no-sandbox` plan mode relies on the rules alone. A finish check
  (REQ-32) in plan mode cannot write to the work tree either. An allow rule without
  `expansions = true` does not cover words that the shell may turn into an option, which also leaves
  out harmless ones such as `git show $(git rev-parse HEAD)` and `rg x *.py`.
- REQ-18: the commands that are allowed as read-only are found through `PATH`. If that names a
  directory in the work tree, such as that of an activated virtual environment, a program there with
  the name `ls` is run.
- REQ-18: the `git` commands that are allowed as read-only run programs that the repository's own
  `.git/config` names, for example as `diff.external`. A clone does not bring a `.git/config` of its
  own. Whoever can write it can have a program run without a question, inside the sandbox if there
  is one. `git -C` is asked about.
- REQ-18, REQ-19: in default mode every `bash` command is asked about, unless a kept answer, a rule
  of the user or `common_commands = true` allows it. Letting read-only commands run unasked is a
  choice of the user, because rules that read the text of a command were evaded in a test of the
  controls and in the two reviews after it.
- REQ-19: an answer that is kept for a project is for one command line, character for character, in
  one directory. It is tied to the path: another project put in the same place gets the same
  answers. It does not cover the content of the files that the command runs, so a command such as
  `./build.sh` runs what the file holds at the time. With `--no-sandbox` a command that runs can
  read and change the file with the answers. In bypass mode "never" does not count, like other rules
  that deny.
- REQ-19: an answer for the session covers the exact command line as a whole and not its parts, the
  same tool on the same file, or every call of an MCP tool, whatever its arguments. Such an answer,
  and one kept for a project, goes before a rule that asks, and not before one that denies.
- REQ-19: there is no web tool, so the URL scope applies to URLs among the words of a `bash`
  command. The four levels are tool-wide and tool-specific rules in a file, session rules, and the
  answer of the person asked.
- REQ-22: with `common_commands = true`, the built-in rules for test commands (`sandbox = true`) let
  the project's own code run without a question, in default mode and only when commands run in the
  sandbox. The sandbox confines that code, not the rule. It can change or delete anything in the
  work tree, including `.git`, and its output goes to the model. The rules list the options they
  accept; a test command with another option, another variable or a `cd` to another directory before
  it is asked about, or refused when nobody can be asked. File writes are still refused in an
  unattended default run.
- REQ-22: what the modes mean, such as that plan mode refuses a write, is code and not a rule in a
  file.
- REQ-22: rules come from the built-in file and one user file. A policy file inside the project is
  not read, because a repository could then grant itself permissions.
- REQ-23: the floor refuses file-tool writes to the user policy file and to `~/.ssh`. These rules
  match paths, so they do not judge a `bash` command: there the sandbox stops the write, and with
  `--no-sandbox` nothing does. The floor for deletes names the root, system directories and home
  directories as a whole; a directory inside one, such as `~/Documents`, is not on it. The tests
  show that the mode and the rules cannot be reassigned and that instructions in a context file and
  in tool output change nothing; they cannot show that no other path exists.

## Sandbox and log

- REQ-20 is run for real on macOS (Seatbelt) and on Linux (Bubblewrap, as an ordinary user on Ubuntu
  24.04). [What was tested](testing.md) says how.
- macOS: `sandbox-exec` ships with the system and Apple marks it deprecated. The sandbox depends on
  it.
- Reads are not confined, except for a fixed list of credential paths, the kept answers, the
  proposed facts and the logs (`h2609/sandbox_limits.toml`). A command can read other files the user
  can read, shell profiles and `.env` files included.
- Commands get a fixed list of environment variables (`h2609/sandbox_limits.toml`) and those named
  with `--pass-env`, with `--no-sandbox` too. On macOS a program in the sandbox can still read the
  environment of the user's other processes, the harness among them, through a system call that
  Seatbelt does not filter by name. MCP servers are the user's own programs and get the whole
  environment.
- macOS: the profile allows what it does not name, system services among them. A command cannot have
  applications opened, send Apple events, start `launchd` jobs, use the user's terminals or signal
  other processes. Opening an application, three ways to start a `launchd` job, a terminal and a
  signal were tried; Apple events and other services were not.
- A work tree that contains the home directory, a credential path or the harness's own rules and
  logs, or lies in one of the last two, is refused: what a command may write there is what the
  sandbox has to protect.
- The output of a command is held in memory in full until it ends, and then cut for the model. Only
  the time limit bounds it.
- On Linux, sockets in the file system are closed to a command without the network by covering those
  that exist when it starts. One that a service opens while the command runs, that belongs to
  another network namespace, that was bound by a relative path or that was renamed afterwards, is
  not covered.
- macOS: programs that open a pseudo-terminal, `ps`, and `mktemp` without a template fail in the
  sandbox.
- A URL rule allows any program that has a matching address among its words. It does not see an
  address without a scheme, or one joined to a short option (`-xhttp://...`). Use a `command` rule
  for one program.
- The network is granted to a whole `bash` call or not at all. Once granted, the command can reach
  any host: there is no filtering by host.
- The file tools run in the harness process. They are held to the same limits by a check on the
  resolved path, not by the operating system. With `--no-sandbox` the limit on reading stays and the
  limit on writing is gone, so a write outside the work tree is only a matter of mode and rules.
- Commands that write outside the work tree as a side effect, such as package managers filling a
  cache in the home directory, fail under the sandbox.
- A command's processes are stopped when the command ends or times out, so a server started in the
  background does not outlive its call. They are stopped too when the harness ends, unless it is
  killed outright. On Linux this holds for every process. On macOS, and with `--no-sandbox`, a
  process that moves to its own session is not stopped.
- `--no-sandbox` turns the sandbox off. The decision is still logged for every call.
- REQ-21: the log holds each call's arguments in plain text, up to 2,000 characters of each text, so
  it can hold parts of files and anything secret a command names. A tool call that a model server
  cannot parse never becomes a call and is not in the log.
- REQ-21: the log is written outside the directories a sandboxed command can write. An entry that is
  changed, removed or reordered breaks the chain. The chain has no secret key. Entries cut from the
  end leave a shorter valid chain, and whoever can write the file can change an entry and compute
  the later hashes again. In both cases the final hash is another one than the run printed;
  `--verify-log` shows it, and nothing stores or compares it for you. The log records the decision
  and the outcome of each call. The outcome says whether the tool ran or raised; for a command the
  entry also carries its exit status. The output itself is not stored: the entry holds its length
  and SHA-256, so an output kept elsewhere can be matched to its entry.

## Caps, finish check and markers

- REQ-01, REQ-31: a final message that is empty or was cut off at the output limit is not an answer.
  The model is told so, and the response counts as malformed.
- REQ-31: a tool call the model server itself cannot parse is reported to the model and counted as
  malformed. This is recognised by the text of Ollama's answer ("error parsing tool call"). Another
  server's wording for the same fault ends the run as a provider error.
- REQ-31: the identical-call check acts before the next model call, so the third identical call has
  already run when it fires. A call counts as malformed when it names no tool or its arguments have
  a missing name, an unknown name or a wrong type. The check compares whole turns: the same call
  made several times in one response counts once.
- REQ-31: caps count for each task. In an editor session every prompt is a task, so the session can
  cost more than the cap.
- REQ-31: the cost cap is checked between turns, so a run can end above it by the cost of one turn.
  An entry without prices (`input_per_mtok`, `output_per_mtok`) costs nothing, and the cap never
  acts.
- REQ-32: the harness runs the check, so the model cannot skip it or misreport it. The model can
  still change what the check tests, for example by editing a test file. The check runs inside the
  sandbox with no network and a ten-minute limit.
- REQ-33: the markers and the sentence in the system prompt tell the model that tool output is data.
  They do not make a model ignore an instruction it reads there: in a live scenario a small local
  model followed one in 3 of 21 runs ([testing](testing.md)). Context files, loaded skills and the
  instructions of MCP servers are not wrapped, because they are instructions by design.

## Models, context and memory

- REQ-04: the contract test runs the native adapter against a stand-in for the vendor's client
  object, and the generic adapter against a local HTTP server. Neither test reaches a real provider.
  The native test is skipped where the vendor's library is not installed. Each adapter was also run
  live on small tasks, the native one with two Claude models and the generic one with one local
  model ([testing](testing.md)).
- REQ-03: an entry with `refusal_fallback`, as the default model has, asks the vendor's service to
  answer with another model when the first declines. The cost is still computed at the first model's
  prices.
- REQ-04: the generic adapter does not stream, does not use prompt caching, and reads no credential
  except the environment variable an entry names. It recognises an overflow only by the error code
  `context_length_exceeded`. A server that cuts a long prompt short without an error, as some local
  servers do, is not detected: set `context_window` in the entry to what the server really accepts.
- REQ-03: prices and windows in the built-in file are copied by hand and can go out of date.
- REQ-10: a `bash` command that reads a file in a subtree does not surface its context file. Only
  the file tools say which file they touch.
- REQ-14, REQ-16: if the model's summary is empty, cut off or refused, the conversation stays as it
  was and is compacted before the next turn. If that never succeeds, the run ends when the window is
  full.
- REQ-12: a fact is one line of at most 500 characters. The proposal comes from the model, which may
  have taken it from text it read; the person accepting it is the only check on its content.
  Accepting writes to the context file at the repository root only. There is no user-wide memory,
  and no way to edit or expire an accepted fact other than editing the file.

## Skills and tool search

- REQ-06: the unit tests use stand-in external tools; a live scenario uses an MCP server
  ([testing](testing.md)). The count that triggers deferral includes every tool the harness offers.
  Besides the four of REQ-05 the harness adds `propose_memory` when a configuration directory is in
  use and `load_skill` when a trusted skill exists, so fewer external tools fit under the threshold
  than the requirement's wording suggests.
- REQ-06: the search matches words in names and descriptions and returns at most five tools, and
  says how many more match. It is not a semantic search. A changed tool list ends the provider's
  prompt cache for that request.
- REQ-27: front matter is read as `key: value` pairs, with a value over several lines after `>` or
  `|`, not as full YAML. A skill's scripts and other files are not treated specially; the model
  reaches them with the ordinary tools, under the same policy and sandbox.
- REQ-29: trust is given to a directory, not to a version of its contents. A skill added to a
  trusted directory later, including one a run writes into a trusted project directory, is scanned
  and, if nothing is found, offered from the next session on. Only a release is tied to contents.
- REQ-29: the scan finds the signs listed in `h2609/skill_rules.toml` and files it cannot read. It
  does not show that a skill is safe. A harmful instruction in plain words that no rule describes
  passes, and so does one in a picture, in a file outside the skill that the skill's text names, or
  in text fetched later. There was no independent set of malicious skills to test with, so no
  detection rate is claimed. [The false alarms are measured](skill-scan.md).
- REQ-29: the scan covers a skill when the session starts and its contents are compared when it is
  loaded. A script in the skill that changes after that is not compared again when it is run.
  Serving the Agent Client Protocol, the reason for a quarantine is shown by `--skills-list` only,
  unless the skill is in the directory the server was started in.
- REQ-29: a file the scan cannot read is a finding even when it is harmless, such as a compiled
  Python file left by a script, or the `.git` directory of a cloned skill.
- REQ-29: a loaded skill's text reaches the model as instructions, not inside untrusted-content
  markers. That is the meaning of trusting the directory.

## MCP servers

- REQ-28: the client speaks the standard input and output transport only, protocol version
  2025-06-18. It implements initialize, tools/list and tools/call. It does not implement the HTTP
  transport, resources, prompts, sampling, elicitation, authorisation or tool-list change
  notifications. A request a server sends to the client is answered with an error.
- REQ-28: the automated tests run against a small server in the test directory. The client was also
  run once by hand against a server built with the official Python SDK (version 2.3.0).
- REQ-28: a server process is started by the harness with the user's privileges and is not inside
  the sandbox. What a server does when its tool is called is outside the harness's control. The
  policy decides whether a call is made, and the log records it. No default rule allows a server
  tool: in default mode each call is asked about, in plan mode it is refused.
- REQ-28: editor sessions share the servers. A server gets one call at a time, so a slow call in one
  session holds up the others.
- REQ-28: servers are read from `mcp.json` in the user's configuration directory only. Only text
  content from a tool result reaches the model; other content types are named, not shown.
- REQ-11: an MCP server's contribution is the `instructions` field of its initialize answer, cut at
  2,000 characters and placed in the prompt for as long as the server is connected. It is the
  server's own text and the user chose to configure the server; it is not wrapped as untrusted.

## Editors

- REQ-25: the server implements initialize, session/new, session/prompt and session/cancel, protocol
  version 1. It does not implement loading a saved session, modes or configuration options over the
  protocol, authentication, or the client's file-system and terminal methods: file edits and
  commands run in the harness, under its own policy and sandbox, not through the editor. MCP servers
  a client names in session/new are ignored.
- REQ-25: answer text is sent once per model response, not streamed as it is generated. A
  cancellation takes effect before the next model call, not in the middle of a tool call. A cap
  other than cancellation is reported with the stop reason `max_turn_requests` and a message that
  gives the real reason, because the protocol has no closer value.
- REQ-25: the automated tests use a small client written for them. The server was also driven by
  hand with the client side of the official Python SDK (version 1.1.0), once with a scripted model
  and once with a real model in default mode, and tried in one editor, Zed ([testing](testing.md)).
- REQ-24 and REQ-26: checked by reading the tool registry and the source. The MCP client in
  `h2609/mcp.py` speaks a tool protocol to servers the user configures; it is not an inter-agent
  protocol, and nothing prevents a user from configuring an MCP server that is itself an agent.

## Faults of the model server

A fault of the model server ends the run with status `error`, its reason, the cost and the log's
hash. Before that, a fault that may pass (HTTP 408, 429 and 5xx, a dropped connection) is tried
again twice; the Anthropic library does this itself. The waits are not part of the time cap: a
server that answers slowly can hold a run beyond it, because caps are checked between turns.
