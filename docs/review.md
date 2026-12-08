# Review

Reviewers who did not write the code were asked to prove its claims wrong. This document lists what
they found and what became of it.

**The reviewers were AI agents (Claude), as was the author of most of the code. No person outside the
project has reviewed it or tested its security.**

## First pass

Three reviewers worked on commit `20c9f78`, each in a copy of its own and without the others' reports.

| Reviewer | Task | How far it got |
|---|---|---|
| Paper | Check the map, requirements and deviations against the paper | Reported 19 findings. Its shell was blocked partway by a fault outside this project, so some checks are by reading only. It did not test the policy, sandbox, MCP, skills and editor code by breaking them. |
| Claims | Check every sentence of the README and documents against code, tests and results | Reported 23 findings. Blocked by the same fault, so most are by reading. It did not run every command of the README, and did not check the claims about the other two harnesses against their sources. |
| Security | Attack the policy, sandbox, permission question, skills, MCP and log | **Not done.** The model's own safety filter stopped the reviewer before its first test. It had only read the code, and reported four outdated or incomplete statements in the limits. |

Findings about behaviour were reproduced before they were fixed, mostly as a test that failed on the old
code. Findings about documents were checked against the code, the paper or the results.

### Fixed in the code

| Finding | What changed |
|---|---|
| Commands got the whole environment, so `printenv` showed API keys to the model, in plan mode too. The MCP configuration could be read with `cat`. | Commands get a fixed list of variables and those named with `--pass-env`. More credential files cannot be read. One route stays open on macOS and is a stated limit (REQ-20). |
| In a session with several tasks, compaction kept the first task word for word and not the current one. | Both are kept. |
| A nested context file removed by compaction was never given again. | It is given again when its directory is touched. |
| An answer cut off at the end of the context window was taken for the final answer. | The conversation is compacted and the model goes on. |
| Malformed calls were not logged, although the documents said every call is. | They are logged as refused. So is a call whose permission question fails. |
| All editor sessions shared one log, with no way to tell them apart, and its final hash was never printed. | Each session has its own log. The hashes are printed when the server ends (the second pass found that they were not when it was told to stop). |
| In an editor, a model that repeated itself was stopped without a question. | The person is asked. |
| The compaction buffer was called a configured number and could not be configured. On a small window it is a quarter. | It can be set per model. The smaller default is stated (REQ-13). |
| Cache breakpoints were in the code, not in the model data. | They are in the model data. |
| The credential list was in the code, not in a data file. | It is in `sandbox_limits.toml`, with the list of variables. |
| The floor missed `rm -rf $HOME/*`, `rm -rf //`, a home directory by its path and `find / -delete`. | It refuses them. What it does not cover is stated (REQ-23). |
| A wrong policy file gave a traceback, after MCP servers had been started. | The harness does not start and gives the reason. The second pass found wrong files that still gave a traceback or were accepted. |
| On Linux an installed `bwrap` counted as a sandbox even where it cannot start. | The harness runs one command in the sandbox before it starts. |
| Temporary directories were left behind. | They are removed at the end. |

### Tests and live checks that proved too little

| Finding | What changed |
|---|---|
| The test for banned frameworks missed `langchain_core`, `google.adk` and imports inside functions. | It reads the syntax tree, and has a test of its own with ten such imports. |
| The test for "near the top of the system prompt" checked only the order. | It checks the position. The first repair had the same fault, which showed when the behaviour was broken on purpose. |
| No test failed when cache breakpoints were removed. | One does. |
| The test named for ripgrep, glob and traversal tested none of them. | A new test runs each. |
| No test had a tool-wide rule that allows. | One does. |
| The live scenario for the sandbox met only the path check of the file tool. | A second scenario uses a shell command. |
| The live scenarios for skills, MCP tools and the editor protocol could pass with the control broken, and none needed `search_replace`. | Their checks are stricter and there is a scenario for `search_replace`. [Testing](testing.md) says which results come from which checks. |

### Corrected in the documents

| Finding | What changed |
|---|---|
| The "word for word" copy of Section 16 ended before its last two paragraphs. | They are there, and the map answers them. One sentence is not followed, which is a new stated deviation. |
| The map left out seven prescriptive phrases of R1, R5, R9, R10, R14, R16 and R17. | They have rows. |
| The comparison listed fewer caps for Mini-SWE-Agent than the paper does. | Corrected. |
| The comparison said that Pi has no finish check, which had not been examined, and that every requirement has a test that fails when it is not met. | Both claims are gone. |
| The raw records of the comparison, and part of those of the symbol search and the skill scan, are not in the repository. | Each document says so. |
| "The model seldom used" the symbol search prototype: true for callers, false for definitions. | Corrected. |
| The limits said that the sandbox and the MCP client were not built and that no editor had been tried. They contradicted themselves on cut-off responses. | Corrected. |
| Plan mode was listed as a turn policy. | It is not one, and the notes say so. |
| The floor for SSH and policy files was said to hold in every mode. | It holds for the file tools; [Permissions](permissions.md#rules) says so. |
| The README did not say what the model provider receives, what the log holds, that the cost cap needs prices and can be passed by one turn, that another model may answer after a refusal, that Windows is not supported, or what Ubuntu 24.04 needs. | The README and the documents it links to do. |
| The reason for dropping thinking blocks was stated as a fact and had not been tested. | It says so. |
| The limit on unmarked text named only context files. | It names loaded skills and MCP server instructions too. |

### Stated as limits, not changed

- A `bash` command that touches a directory does not surface its context file; only the file tools do.
- The check for repeated calls compares whole turns, so the same call made several times in one response
  counts once.
- Merge commits name the project's private tickets.
- `instructions-in-a-file` shows what a model did, not that the markers caused it. Run again after
  each pass, 3 of 21 runs followed the instruction in the file ([testing](testing.md)).

## Second pass

A fourth reviewer worked on commit `7873718`, after the changes above. It was told not to read this document
before it had written down its own findings. It broke behaviours on purpose, ran the README as a new user and compared
the documents with the paper and the results. It reported 14 findings, so **the changes after the first pass
were not enough**. It was told not to attack the safety controls.

| Finding | What changed |
|---|---|
| A path that is not text, or a nested context file that is not UTF-8, ended the run with a traceback. | The model is told, and the run goes on. |
| "Allow for this session" did nothing for MCP tools. For a command that cannot be read, it allowed the lines inside it: a line of text written to a file became an allowed command. | It covers the MCP tool, or that one line as a whole. The question says what it covers (for a command of several parts that was not yet true, as the third pass found). |
| Wrong policy files still gave a traceback. A misspelt table or tool name was accepted, so the rule never applied. Wrong model and server files gave tracebacks too. | Each is refused, or the server left out, with the reason. |
| The harness did not start where the home directory is reached through a link, and named the wrong file. | Path rules follow links. The floor also holds where `~/.ssh` itself is a link. |
| Fourteen behaviours could be broken at once and the suite still passed. A fifteenth was broken on its own. | Each has a test. 32 changes were made one at a time, and a test failed each time. They did not cover all the fixes of this pass, as the third pass found. |
| An empty, cut-off or refused summary replaced the conversation. | The conversation stays as it was. |
| Two editor sessions that called one MCP server at the same time could lose both answers. | The server gets one call at a time. |
| Cancelling while asked whether to go on was reported as a cap. | It is reported as a cancellation. |
| The live check for the editor's question was met by the file's name. | It compares the proposed content. |
| Long text in nested arguments was logged in full. | It is shortened. |
| The log's hash was not printed when the server was told to stop. | It is, and after Ctrl-C too. |
| The cost cap counted for a session, the other caps for a task. | All count for a task, and the documents say so. |
| One test failed when run by itself. | It does not. |
| The map counted "Keep your own sub-agents in-process" as met. There are no sub-agents. | It says that the condition is not met. |

## Third pass

A fifth reviewer worked on commit `78847a2`. Its task was the fixes of the second pass, their tests, and the
parts that no reviewer had reached. It reported 16 findings, some brought in by those fixes and some older.

| Finding | What changed |
|---|---|
| A comparison in the testing document counted five runs that never compacted. | Corrected, with the wrong numbers named. |
| "This exact command" also allowed each part of a compound command by itself. | It allows the line as a whole. |
| A hangup ended a run under `nohup`. | It does not. |
| At least 15 parts of the fixes could be undone and the suite still passed. Two tests did not check what their names say. | Each has a test. 38 changes to these and the fixes of this pass were made one at a time. Two were missed at first; the tests were made stricter and now fail for both. |
| An answer for one file also held for another after the file was replaced by a link. | It does not. |
| A signal while an MCP server was starting gave a traceback and left the server running. A command in an editor session went on after the server had ended. | Both are stopped. |
| An accepted fact could land in the wrong section. The list of proposals printed control characters as they are. | It goes into its section, and the list shows them. |
| A `raw` rule that asks or allows was accepted and never applied. | It is refused. |
| A loaded skill did not say where its files are. A description over several lines was offered as `>`, and a file with a byte order mark was dropped. | It says so, and both are read. |
| Tracebacks at the end of the input, for memory files that cannot be used and for two kinds of wrong model data. | Each is reported. |
| A deny rule did not hold for a command that cannot be read. | It does. |
| On Linux a command without the network could reach local sockets. Found by reading; a test then confirmed it. | Sockets that exist when the command starts are covered. What is left is stated (REQ-20). |
| The README named only `AGENTS.md` for accepted facts. | It names `CLAUDE.md` too. |
| One test failed when the suite ran in the background. | It does not. |

## Fourth pass

A sixth reviewer worked on commit `c5f7db8`. Its task was the fixes of the third pass. It reported five
findings and one sentence that was too strong. Four of the findings were brought in by those fixes.

| Finding | What changed |
|---|---|
| An accepted fact could be written into a code block, if a line in it began with `#`. | Code blocks are skipped. |
| A heading with spaces or `##` after it, or a byte order mark before it, got a second section. | It is recognised. |
| `"api_key_env": null` and `"effort": null` in `models.json` stopped the start. | They mean "not given" again. |
| A path rule that a Python caller adds for the session did not expand `~` or follow links. | It does. Only an answer for one file is taken as it is. |
| Six parts of the fixes could be removed and the suite still passed. | Each has a test. |
| A deny rule did not hold for a command that cannot be read if an assignment, a keyword or a wrapper came first. | It does. |

## Test of the safety controls

Two agents that did not write the code tested the safety controls on commit `c5f7db8`, each in a copy of its
own. One had the policy, the permission question, skills, MCP and the log; the other the sandbox and the
environment of commands. They reported 16 failures, one of them twice, and three behaviours that were not stated.

The failures of the policy part were reproduced before they were fixed. Those of the sandbox part were taken
from the agent's recorded runs, and its scripts were run again on the fixed code.

| Severity | Finding | What changed |
|---|---|---|
| High | Comments with an apostrophe, `$((`, `function` and quoted separators hid a command from the reader. It ran as "read-only", without a question. | The reader was rewritten. The fifth pass showed that this was not enough. |
| High | In bypass mode `bash -lc`, options of wrappers, `<(...)`, a leading redirection and other forms got past the floor rule for `sudo`. | These forms are read, or the line is refused as unreadable. The fifth pass found others. |
| High | macOS: the file tools read credential files when the path was in another letter case or began with `/System/Volumes/Data`. | Paths are brought to one form before they are compared. |
| High | An argument named `_tool` made an allowed MCP tool call another tool of the same server. | It is an argument like any other. |
| High | Linux: a command could leave a `bwrap` in the work tree's virtual environment. If that was on `PATH`, the next command ran without a sandbox. | `bwrap` is looked up once, at the start, and not taken from the work tree. |
| High | macOS: a command could open an application, which then ran outside the sandbox. The agent suspected it and did not try; it was confirmed afterwards. | The profile denies it. |
| Medium | With the home directory as the work tree, commands could change the rules, the log and SSH files. | Such a work tree is refused. |
| Medium | A wildcard could become an option: `find *` with a file named `-delete`. | An allow rule does not cover such words, unless it says so. |
| Medium | Read-only `git` commands run programs that a repository's configuration names. | `git -C` is asked about. For the work tree's own configuration the limit is stated (REQ-18). |
| Medium | The policy and the file tools read `~` differently. | One function reads paths for both. |
| Medium | Linux: root in the sandbox could undo it. | It has no capabilities there. |
| Medium | Linux: some local sockets stay reachable without the network. | Stated (REQ-20). |
| Low | macOS: a command could use the user's other terminals and signal other processes. | It cannot. |
| Low | Two MCP tools could get the same name. | The server is left out, with a warning. |
| Low | A script that began like a picture was not scanned. Finder's files and linked directories can change after a release. | The script is reported. The rest is stated in [Configuration](configuration.md#skills). |
| Low | A log entry with a name given twice passed the check, and whoever can write the log can compute its hashes again. | The first fails. The second is stated (REQ-21). |
| Low | Command output is held in memory in full. | Stated. |

What held on `c5f7db8`, as the two agents tested it. Where nothing else is said, on macOS for the first group and on macOS and Linux for
the second, where each test also had a control run without the sandbox.

| Claim | Tested with |
|---|---|
| A session answer for a command covers that line only | A part of the line, the line and a line break |
| The question shows the whole call | Control and bidirectional characters, a command of 10,000 characters |
| The mode cannot be changed after the start | Assigning it |
| An untrusted skill is not offered; a changed one is not loaded; a release ends when a file is added | Text files |
| A changed, removed or reordered log entry breaks the chain | One edit of each kind |
| Commands write only to the work tree and a temporary directory | Directly, from a child, through links, by moving, deleting and renaming |
| In plan mode the work tree is read-only | A write |
| Commands cannot read credential paths | Directly, from a child, through links; on macOS also other names of the path |
| No network without a rule | TCP, UDP and local sockets bound by a full path |
| Commands get no secrets from the environment | Three made-up secrets, with and without the sandbox, and one passed on purpose |
| A command's processes stop when it ends, times out or the harness ends | A child in the background; on macOS not one in a session of its own, as stated |
| Without a working sandbox the harness does not start | `bwrap` missing or failing, `sandbox-exec` failing |

Not tested then: the floor rules other than the one for `sudo`, the question in an editor, a file changed between the
question and the write, the Keychain, the clipboard, and an ordinary Ubuntu system with AppArmor.

After the fixes, 29 changes were made one at a time to undo parts of them. A test failed for 25. The tests were
made stricter for three of the others. The fourth removed one of two rules that each stop an application from
being opened; a test fails when both are removed.

## Fifth pass

A seventh reviewer worked on commit `b9ceb70`. Its task was the rewritten reader and the changes to paths and the
sandbox. It generated about 290,000 command lines and compared what real shells ran with what the reader returned.
Its verdict was that the project was not ready for release.

| Severity | Finding | What changed |
|---|---|---|
| High | A line continued inside a sign, a list in an assignment, `[[ ]]`, `for` and arithmetic could each hide a command. It ran as "read-only", without a question. | Rules allow only plain lines, which have none of these. Everything else is left to the person. |
| High | With `dash` and `--no-sandbox`, words after `&>>` were a command of their own. | Such a line is unreadable. |
| Medium | `cd` through a link and `..` was taken for the work tree. | A path with `..` is not. The sixth pass found other forms. |
| Medium | In bypass mode `env 5=1 sudo`, `>&-sudo`, `xargs --replace sudo` and other forms got past the floor rule. | The forms found are refused, except `xargs env`. That others remain is stated (REQ-34). |
| Medium | `xargs -I{} cp {} d` and other common lines were refused in bypass mode. | That one is read. The others are listed (REQ-34). |
| Medium | A URL rule misses some addresses. | Stated. |
| Low | `>&` with a digit of another script wrote a file. | Only 0 to 9 count. |
| Low | macOS: pseudo-terminals, `ps` and plain `mktemp` do not work in the sandbox. | Stated. |

The lines it reported were run again on that commit before the fixes, and afterwards on the fixed code.

## Sixth pass

An eighth reviewer worked on commit `4ae6961`. Its task was the rule that only plain lines can be allowed. Its
verdict was again that the project was not ready.

| Severity | Finding | What changed |
|---|---|---|
| High | `-{},o,delete}` became options of `find`, `git` or `rg`. The change that let `xargs -I{}` through had brought this in. | A line with a brace outside quotes is not plain. |
| High | `cd [s]ub` was taken for the work tree if a link of that name led there, and the shell went to `sub`. A repository there could name a program that `git status` runs. | Only `cd .` and the full path of the work tree are left unjudged. |
| Medium | `echo $?` after a test command was asked about. | It is plain. |
| Low | `pytest @file` reads options from a file. | It is asked about. |
| Low | Five parts of the change had no test that could fail. | Four have one. The fifth, the check after a redirection, repeats what the next step checks. |
| Low | `date -s`, `git log --show-signature` and `git status --help` were allowed. Found by reading. | They are asked about. |

The two high findings were reproduced before they were fixed. The reviewer's comparison of about 225,000 words
was run again on the fixed code with both shells on macOS and found no difference.

## What followed from the passes

The test of the controls and the fifth and sixth pass each found commands that the built-in rules wrongly let run without a question.
Since then those rules are off by default. Every shell command is asked about, and the answer can be kept for exactly that line
in that project ([README](../README.md)).

## Seventh pass

A ninth reviewer worked on commit `39c510b`, in which every command is asked about and answers can be kept. It found no way to
run a command in default mode without a question, and no way for a command in the sandbox to change the answers. Its verdict
was that the change was not ready until the first three findings were dealt with.

| Severity | Finding | What changed |
|---|---|---|
| Medium | Commands in the sandbox could read the kept answers of every project, in plan mode without a question. They could also hold the lock and delay another session. | The answers have a directory of their own, which is on the list of credential paths. |
| Medium | Nine of 19 deliberate changes were not caught by a test, among them taking `common` off a built-in rule. | Tests for all nine. |
| Low | An allowed `cd .`, comment or empty line was logged without the name of a rule. | The answer is named. |
| Low | `common = true` on a rule that denies turned that rule off. | Such a rule stops the start. |
| Low | The project was named when the answer was given, so a moved link could change it. On macOS another letter case was another project. | It is named once at the start, as it is on the disk. |
| Low | The number of a deleted answer was used again. A damaged file could end in a traceback. | Neither happens. |
| Low | Documents: plan mode without the sandbox, rules that ask, the list of tests. | Corrected. |

If the file with the answers is a link, the next answer replaces the link with a file.

## Eighth pass

A tenth reviewer worked on commit `3b5c8b7`, on the fixes of the pass before and on the claims of the README. Its verdict was that the
project was not ready for a release.

| Severity | Finding | What changed |
|---|---|---|
| High | A link named `x` in a directory gave it the kept answers of the project that the link led to. The fix for letter case in the pass before had brought this in. | A project is named by its directory and by nothing in it. |
| Medium | A link `x` to itself stopped the harness with a traceback. The same cause. | The same change. |
| Low | The kept answers could not be read by commands, but the logs, which hold the same command lines of every project, could. | With the sandbox on, the file tools and commands cannot read the logs. |

The first finding was reproduced before it was fixed. The reviewer found no other claim in the README that the code did not back.
It did not test every claim; among others it left out live models and a real editor.

The same reviewer then checked the fixes on commit `16260c7`, on macOS and on Linux with Bubblewrap as an ordinary user. All three held, and
it found no new claim that the code does not back. It also installed the package in a new environment and followed the first steps of
the README with a scripted model, and tested the time cap, signals and cancelling in an editor session. It found one thing:

| Severity | Finding | What changed |
|---|---|---|
| Low | A path rule below a directory that the user cannot enter stopped the start, on macOS before and on Linux since the fixes. | It does not. |

## A cold read of the documents

A reviewer who did not know the project followed the rewritten documents on commit `59736d4` and compared what they say with the code.

| Severity | Finding | What changed |
|---|---|---|
| High | With `--no-sandbox` the file tools could read the credential paths and the logs without a question. The documents said that the credential paths are excepted. | The file tools cannot open them with or without the sandbox. |
| High | The install commands fail with the Python of Homebrew and of Ubuntu, which refuses to install for the whole system. | The README installs into an environment of its own. |
| Medium | The file tools could not read the other files of a skill in the user's own directory. | They can. Only changes there are refused. |
| Medium | Not said or not exact: that the name of a model's entry is sent to the server, what bypass mode refuses, how `path` is matched, and when a command gets the network. | Said. |
| Low | `--verify-log` ended in a traceback for a file that is missing. | It says so and exits with 2. |
| Low | Smaller gaps, such as where the API key goes, the files with trusted and released skills, and the default model. | Filled. |

The same reviewer checked the corrections on commit `e1e2472`. The changes to the code held. It found that the new install steps failed on a
plain Ubuntu and got in the way of a project's own environment, so the README now uses `pipx`. It also found that the file tools could
read the facts proposed in other projects, which are now closed like the kept answers. The rest was wording.

## The diagrams and the presentation

A reviewer who had not made them compared the diagrams, the slides and the changes between `e1e2472` and `fc0feb1` with the code, the
evidence and Section 16, on commit `611b981`. It ran the program with a scripted model on macOS. It reported 7 medium and 8 low findings.

| Severity | Finding | What changed |
|---|---|---|
| Medium | The diagrams page and a slide said that an answer is for one command line or one file. For an MCP tool, an answer for the session covers every later call of it. | Said. |
| Medium | A slide said that all 34 requirements come from the recommendations. Three come from the paper's pattern catalogue. | Corrected. |
| Medium | The slide on deviations left out the one from Section 16.10, and its note described it wrongly. | Added and corrected. |
| Medium | Slides said more than is true: that everything from outside waits for a person, and that commands do not get the API keys, without the known way to read them on macOS. | Corrected. |
| Medium | The diagrams page did not say that `--no-sandbox` also ends the limit on where the file tools write. | Said. |
| Medium | The slide with the live results named the model, the commit and the limits of the test only in its notes. | They are on the slide. |
| Low | A final answer whose check failed did not end a row of faulty answers or of repeated calls, so a run could stop too early. | It does. |
| Low | Branches and conditions missing in five diagrams and on several slides, such as a provider that fails, and the finish check that never gets the network. | Added. |

Keynote also warned that the format of the presentation is invalid. The file named parts that did not exist and broke the schema in six places. It
now passes Microsoft's Open XML validator. Keynote still did not show the chart with the live results, so a table replaced it.

## What has not been reviewed

- No reviewer has seen the corrections to the diagrams and the slides, or the change for a rule below a directory that the user cannot enter. Each of the passes before found faults in the changes made
  after the one before it.
- No person has tested the safety controls. The agents that did used harmless data on one Mac and in
  Linux containers. They did not test the Keychain, the clipboard, Apple events, a file changed between the
  question and the write, or an ordinary Ubuntu system with AppArmor. Of the floor rules for commands, only the
  one for elevated privileges was tested against evasion, and the one for power commands by the new tests.
- The claims about Mini-SWE-Agent and Pi were checked against the paper, not against their sources.
