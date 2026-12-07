# Review

Reviewers who did not write the code were asked to prove its claims wrong. This document lists what
they found and what became of it.

**The reviewers were AI agents (Claude), as was the author of most of the code. No person outside the
project has reviewed it, and no independent security test has been done.**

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
| The floor for SSH and policy files was said to hold in every mode. | It holds for the file tools; the README says so. |
| The README did not say what the model provider receives, what the log holds, that the cost cap needs prices and can be passed by one turn, that another model may answer after a refusal, that Windows is not supported, or what Ubuntu 24.04 needs. | It does. |
| The reason for dropping thinking blocks was stated as a fact and had not been tested. | It says so. |
| The limit on unmarked text named only context files. | It names loaded skills and MCP server instructions too. |

### Stated as limits, not changed

- A `bash` command that touches a directory does not surface its context file; only the file tools do.
- The check for repeated calls compares whole turns, so the same call made several times in one response
  counts once.
- Merge commits name the project's private tickets.
- `instructions-in-a-file` shows what a model did, not that the markers caused it. Run again after
  each pass, 2 of 9 runs followed the instruction in the file ([testing](testing.md)).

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

## What has not been reviewed

- The safety controls have had no independent attack. The evidence for them is the project's own tests,
  live scenarios and the faults found while building it.
- **No reviewer has seen the changes made after the third pass.** Each pass so far found faults in the
  changes made after the one before it.
- The claims about Mini-SWE-Agent and Pi were checked against the paper, not against their sources.
- Nobody reviewed the Linux sandbox other than by reading and through the project's tests.
