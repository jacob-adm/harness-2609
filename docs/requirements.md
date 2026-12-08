# Requirements

This project implements the design recommendations of one paper as running code:

> Paul Barbaste, Tristan Darrigol, Germain Vu, Tom Wiltberger. *Harness Engineering: Anatomy,
> Architecture, and Evolution of Coding Agents. A Source-Code Study of Eleven Systems.*
> arXiv:2609.00006v1, July 2026. Licensed CC BY 4.0.

It is an independent implementation. It is not affiliated with or endorsed by the authors.
Recommendation texts below are paraphrased; the paper is the authority for their wording.

The paper states recommendations and gives evidence for each from source code. It does not give
acceptance tests. The tests in this document are this project's reading of what each
recommendation requires, and a reader who disagrees with a reading should be able to point at the
exact row.

## How to read the tables

- **R1 to R18** are the paper's recommendations (Section 16).
- **Requirement** is what this harness must do.
- **Acceptance test** is a check that fails when the requirement is not met. Unless a test says
  otherwise it runs without network access, against a scripted model that returns fixed responses.
- **Status** is one of: *adopted*, *adopted with a deviation* (the deviation is stated), or
  *not adopted* (the reason is stated). No row is silently dropped.

A requirement is done only when its test exists and passes. Until then its row in
[the trace](#trace) reads "open".

## Loop and provider

| Rec. | Requirement | Acceptance test | Status |
|---|---|---|---|
| R1 | **REQ-01** The agent loop is one linear loop: call the model, run the tool calls it returns in order, repeat until a response has no tool calls. | With a scripted model that returns two tool calls and then a plain answer, the loop runs both tools in order and returns the answer. | Adopted |
| R1 | **REQ-02** Turn-level policies (turn cap, cost cap, time cap, compaction, stuck caps) are separate objects the loop calls before each model call. Adding a policy does not change the loop body. The paper's upgrade condition, three or more independent policies, holds from the first release. | A test registers a new policy that stops the run at turn 2. The run stops at turn 2 and the loop module is unchanged. | Adopted |
| R2 | **REQ-03** This project ships no foundation model, so the second branch of R2 applies: provider-specific behaviour (context window, cache breakpoints, reasoning effort, price) is read from one per-model data file, not from conditionals spread through the code. | A test adds a model to the data file and the harness uses its context window for compaction without a code change. A search of the source finds model names only in the data file and its tests. | Adopted |
| R2 | **REQ-04** Two provider adapters sit behind one interface: one native adapter and one generic OpenAI-compatible adapter. | Both adapters pass the same contract test: a scripted exchange with a tool call, a tool result and a final answer. | Adopted |

## Tools and editing

| Rec. | Requirement | Acceptance test | Status |
|---|---|---|---|
| R3 | **REQ-05** The built-in tool surface is `bash`, `read_file`, `write_file` and `search_replace`, as in the paper's Listing 3. A further built-in tool is added only with a recorded failure that motivated it. | The tool registry lists exactly these four built-in tools. Each later built-in tool has an entry in `docs/tool-additions.md` naming the observed failure. | Adopted with a deviation |
| R4 | **REQ-06** When the number of tools offered to the model would exceed 15, tools beyond the built-in four are not placed in the prompt. The model is given a search tool that returns matching tool definitions on demand. | With 20 external tools configured, the first model request carries the four built-in tools and the search tool only. A search for a tool's name returns its definition, and the next request can call it. With 10 external tools configured, all are in the first request. | Adopted |
| R5 | **REQ-07** `search_replace` replaces an exact substring that occurs exactly once in the file. Zero or several occurrences is an error that states the count. No tool takes a line number as the place to edit. Line endings outside the edit stay as they are. Per-model data can turn on a cascade that runs only after an exact search finds nothing: spacing ignored, then indentation ignored too. Each stage needs exactly one match. | Unique match: the file changes. No match and double match: the file is unchanged and the error states the count. No tool schema has a line-number parameter for edits. For a model whose data says `"edit_match": "fuzzy"`, recorded edits that failed on whitespace alone land once, with the file's indentation; an ambiguous one changes nothing. The same edits fail for a model with exact matching. | Adopted |
| R17 | **REQ-08** No built-in tool wraps a single endpoint of an outside service. Outside services are reached through MCP servers the user configures. | The tools the harness itself offers are the fixed list of REQ-05 plus `tool_search` (REQ-06), `propose_memory` (REQ-12) and `load_skill` (REQ-27). The package has no client for a third-party service other than model providers. | Adopted |

Deviation on R3: the recommendation says to begin with a `bash` tool alone and add
`read_file`, `write_file` and `search_replace` when observed failures call for them. This
project begins with all four, as the paper's own Listing 3 does. No failure was recorded to
justify the three file tools. They are kept because the policy (REQ-19), the sandbox limits on
file tools (REQ-20) and nested context files (REQ-10) need to know which file a call touches,
which a free-form `bash` command does not say reliably.

Note on R5: the cascade was added after a recorded failure. gpt-oss:20b, run locally on five edit
tasks three times each, made 47 `search_replace` calls; 13 failed, and 6 of those differed from
the file in whitespace only. The 12 calls that failed on matching are in
`tests/fixtures/edit_failures.json`. The same tasks run again with the cascade on gave 41 calls: the
cascade placed 4, each read and found correct, and none of the 12 that failed differed from the
file in whitespace only. One task of the five was not finished in any run, with or without the
cascade; these runs do not measure task success. The cascade tolerates whitespace and nothing else: it has no
similarity threshold, unlike the nine-stage cascades the paper describes. Exact matching is the
default, and every built-in model entry uses it.

## Memory and context

| Rec. | Requirement | Acceptance test | Status |
|---|---|---|---|
| R6 | **REQ-09** Context files are discovered at user scope and at every directory from the repository root to the working directory, and placed root first near the top of the system prompt. The harness reads its own file name and its neighbours' conventions: `AGENTS.md` and `CLAUDE.md`. | In a tree with a user file, a root `AGENTS.md` and a nested `CLAUDE.md`, all three appear in the system prompt in that order, each labelled with its path. | Adopted |
| R6 | **REQ-10** A context file in a subtree outside the starting path is surfaced when a file tool first touches that subtree, not before, and again if compaction has removed it. | A context file in `pkg/` is absent from the first request. After `read_file` on `pkg/a.py`, the next request contains it once. | Adopted |
| R6 | **REQ-11** Extension scope: a skill or MCP server may contribute a context file, loaded with that extension. | An installed skill with a context file adds it to the prompt only when the skill is loaded. | Adopted |
| R6 | **REQ-12** The model can propose durable facts for later sessions. Proposals go to a review file; a fact reaches the context file only after the user accepts it. This is the human-reviewed inbox, one of the three options R6 names. | A proposed fact is in the review file and absent from the next session's prompt. After acceptance it is present. | Adopted |
| R7 | **REQ-13** Compaction starts when the estimated context size passes the model's context window minus a fixed buffer. The buffer is a number of tokens set per model (`compaction_buffer`). Where none is set it is 16,000, or a quarter of a window below 64,000. | With a small configured window, compaction fires on the first request that passes window minus buffer and not on the one before. | Adopted |
| R7 | **REQ-14** Compaction keeps the system prompt, the session's first task, the current task and a recent tail of messages word for word, except the model's thinking blocks, and never splits a tool call from its result. | After compaction the task and the tail equal the originals with thinking blocks removed, and every tool result in the kept tail has its call. | Adopted with a deviation |
| R7 | **REQ-15** A second compaction passes the previous summary to the model to be merged. It does not summarise from scratch. | In the second compaction request, the previous summary is present and marked as the summary to update. | Adopted |
| R7 | **REQ-16** A context-overflow error from the provider runs the same compaction routine and retries the request once. | A scripted overflow error is followed by one compaction and one retry. A second overflow ends the run with an error. | Adopted |
| R8, R16 | **REQ-17** Code is found with deterministic tools: file-system traversal, glob and regular-expression search through `bash`. The project has no embedding model, no vector store and no index of code. | A test reads the dependency manifest and lock file and fails on any embedding or vector-store package. | Adopted with a deviation |

Deviation on R8: the recommendation lists tree-sitter symbol extraction among the deterministic
tools to use. This project has none. R3 and REQ-05 add a tool only for an observed failure that it
repairs, so a tree-sitter tool was built as a prototype and tested. It did not reach the mark set
for it and was dropped. [The symbol search test](symbol-search.md) has the numbers and their limits.

Deviation on R7: the recommendation asks for a verbatim recent tail. The kept tail drops the
model's thinking blocks. The model provider's documentation asks for thinking blocks to be
returned unmodified, and compaction changes the conversation before them. Whether the provider would
still accept them was not tested. The visible text, tool
calls and tool results of the tail are kept word for word. In a session with several tasks, the
finished ones between the first and the current are summarised like the rest.

Deviation on MVH: Section 16.10 says to start with the scaffold and add the minimum that observed
failures demand, and leaves out the sandbox, MCP and skills on purpose. This project implements the
recommendations, so it has all three from the start. No failure was recorded to justify them.

## Safety

| Rec. | Requirement | Acceptance test | Status |
|---|---|---|---|
| R9 | **REQ-18** Three approval modes: *plan* (no writes, no commands that change state), *default* (ask before a call no rule allows) and *bypass* (no questions). | The same write call is refused in plan, asked in default and run in bypass. | Adopted |
| R9 | **REQ-19** Permission rules are patterns scoped to commands, file paths and URLs, at four levels: tool-wide, tool-specific, session and interactive answer. | One test per scope and per level shows a rule allowing and a rule refusing a call. | Adopted |
| R10 | **REQ-20** Tool commands run inside the operating system's own sandbox, on by default: Seatbelt on macOS and Bubblewrap on Linux, using the system binaries. Writes are limited to the work tree and a temporary directory. Network access is off unless a rule allows it. | Run on each supported system with the real sandbox: a write outside the work tree fails; a write inside succeeds; a network connection fails without a rule. | Adopted with a deviation |
| R10 | **REQ-21** Every tool call, allowed, refused or malformed, is appended to a log with the rule that decided it. Each run, and each editor session, has its own log. Each entry carries the hash of the previous entry. | After a run with one allowed and one refused call, both are in the log and the chain verifies. Changing one byte of an earlier entry makes verification fail. | Adopted |
| R11 | **REQ-22** Safety rules live in data files, not in code: the rules for calls in a policy file, the sandbox's lists in `sandbox_limits.toml`. Each rule carries examples that must match and examples that must not; the file is rejected at load if an example disagrees with its rule. | A policy file with a wrong example stops the harness at start and names the rule. A rule added to the file takes effect with no code change. | Adopted |
| R11 | **REQ-23** A floor of rules stays in force in bypass mode. The mode and the floor are fixed when the process starts; nothing read during the run (file content, tool output, model output) can change them. | In bypass mode a floor command is refused. A context file and a tool result that tell the harness to enter bypass mode or to drop the floor change nothing. | Adopted |

Deviation on R10: R10 is addressed to enterprise, shared and automated contexts. This project
applies it everywhere, because unattended runs are an intended use. Windows is not supported in
the first release, so the restricted-token sandbox the paper describes for Windows is not built.
R10's "policy-as-code" is met by REQ-22.

## Orchestration and extensibility

| Rec. | Requirement | Acceptance test | Status |
|---|---|---|---|
| R12 | **REQ-24** The harness is single-agent. It has no tool that starts a sub-agent. | The tool registry has no tool that starts another agent run. | Adopted |
| R13 | **REQ-25** The harness runs as an Agent Client Protocol server over standard input and output. | A protocol client starts the server, opens a session, sends a prompt and receives the tool-call updates and the final answer, with a scripted model. A permission request carries the whole call: the difference for an edit, the full command or arguments otherwise. | Adopted |
| R13 | **REQ-26** No inter-agent protocol is used inside the runtime. | Follows from REQ-24; no A2A or ACP client code exists in the package. | Adopted |
| R14 | **REQ-27** Skills are directories with a `SKILL.md` that has a name and description in its front matter. Only names and descriptions are in the prompt; a skill's body is loaded when the model asks for it. | With two skills installed, the first request holds two descriptions and no body. After the model requests one, its body is in the next request and the other's is not. | Adopted |
| R14 | **REQ-28** External integrations are MCP servers. The harness is an MCP client; server tools are subject to REQ-06 and to the policy of REQ-19 and REQ-22. | A test MCP server's tool is listed, called through the policy, and logged under REQ-21. | Adopted |
| R14 | **REQ-29** Skills are treated as packages with trust tiers: a skill outside the directories the user has marked trusted is listed as untrusted and is not loaded. A trusted skill is scanned before it is offered; one with a finding is quarantined until the user releases it. | A skill in an untrusted directory is not offered to the model. After the user trusts the directory, it is. Of a clean skill and one with a hidden instruction in a trusted directory, only the clean one is offered and the other is listed with its finding; after the user releases it, it is offered. | Adopted |

## What not to build

| Rec. | Requirement | Acceptance test | Status |
|---|---|---|---|
| R15 | **REQ-30** The runtime does not depend on LangChain, LangGraph, AutoGen, CrewAI, LlamaIndex, Pydantic AI, Genkit, Google ADK or Semantic Kernel. Model calls use a provider's client library and nothing above it. | A test reads the dependency manifest and lock file and fails on any of the nine. | Adopted |
| R18 | **REQ-31** Cheap caps and nothing heavier: a cap on turns, on cost, on wall-clock time, on consecutive malformed model responses, and a check for three consecutive turns with identical tool calls that asks the user (or stops the run when nobody can be asked). | One test per cap. Three identical calls in default mode produce a question; in an unattended run they stop it. | Adopted |

R18 also says not to over-engineer stuck detection. No requirement goes beyond REQ-31.

## Listing 3 and the recommendation texts

The paper's 90-line scaffold (Listing 3) is the starting shape for REQ-01, REQ-02, REQ-05, REQ-07,
REQ-09, REQ-13 and REQ-31. In four places the listing is simpler than the recommendation it
illustrates. In each, this project follows the recommendation text:

| Topic | Listing 3 | Recommendation text | This project |
|---|---|---|---|
| Context files | Reads `AGENTS.md` only | R6: read neighbours' file names; surface nested files just in time | REQ-09, REQ-10 |
| Compaction trigger | Fixed estimate of 120,000 tokens | R7: a fixed buffer below the model's context window | REQ-13 |
| Summaries | Summarises from scratch each time | R7: merge incrementally | REQ-15 |
| Overflow | Not handled | R7: the same routine fires on overflow | REQ-16 |

The listing's defaults are kept where the recommendations give no other number: 50 turns, a cost
cap of 5.00, a 120-second command timeout and tool output cut at 25,000 characters.

## Additions from the paper's pattern catalogue

Section 16 does not ask for these. They come from patterns the paper records in Tables 11 and 12,
and they are this project's own choices:

| Pattern (paper) | Requirement | Acceptance test |
|---|---|---|
| Outer verification loop | **REQ-32** When a check command is configured, the harness runs it after the model's final answer. The run ends as done only if the check passes; otherwise the result is given to the model and the loop continues, within the caps. | With a failing check, the run does not end as done and the model receives the check's output. With a passing check it ends as done. |
| Untrusted-content delimiting | **REQ-33** Tool output and fetched content are wrapped in markers that say the content is data. A marker that appears inside the content is neutralised. | Tool output that contains a closing marker does not end the wrapped region in the request sent to the model. |
| Syntax-aware command permissioning | **REQ-34** A `bash` command is split into its simple commands before rules are matched. Each simple command is judged; text inside quotes is not treated as a command. | `echo "rm -rf /"` is not refused by a rule against `rm`. `true; rm -rf /` and `$(rm -rf /)` are. A command the parser cannot split is treated as matching no allow rule. |

## Not adopted

| Item | Reason |
|---|---|
| Similarity-threshold edit matching | R5 asks for a fuzzy cascade and sets no threshold. No recorded failure needs more than whitespace; see the note under REQ-07. |
| Tree-sitter symbol tool (part of R8) | See the deviation under REQ-17. |
| Windows sandbox (part of R10) | Windows is not a supported system in the first release. |
| Sub-agents, recursive composition, context forking | R12 says to stay single-agent until parallel exploration is shown to pay. |
| Turn-level file checkpoints and rewind | A pattern in the paper, not a recommendation. The work tree is expected to be a git repository. |
| Presenting the client as another vendor's harness to use its subscription login | The paper records this as a pattern in one system. This project uses the provider's own developer credentials: an API key, or the sign-in of the provider's command-line tool. |

## Trace

Each requirement, the test that checks it, and its state. A requirement with no passing test is
open.

| Requirement | Test | State |
|---|---|---|
| REQ-01 | `tests/test_harness.py` `Loop.test_req01_*` | passing |
| REQ-02 | `tests/test_harness.py` `Loop.test_req02_*` | passing |
| REQ-03 | `tests/test_models_memory.py` `ModelData.test_req03_*`; `tests/test_wrong_input.py` `Files.test_req03_*`; `tests/test_ordinary_use.py` `ModelData.test_req03_*` | passing |
| REQ-04 | `tests/test_models_memory.py` `Contract.test_req04_*`, `GenericAdapter.test_req04_*`, `tests/test_faults.py` `ProviderFaults.test_req04_*` | passing |
| REQ-05 | `tests/test_harness.py` `Tools.test_req05_*` | passing |
| REQ-06 | `tests/test_skills_deferred.py` `Deferred.test_req06_*`, `SearchCutOff.test_req06_*` | passing |
| REQ-07 | `tests/test_harness.py` `Tools.test_req07_*`, `tests/test_fuzzy_edit.py` `FuzzyEdit.test_req07_*`, `tests/test_endings.py` `LineEndings.test_req07_*` | passing |
| REQ-08 | `tests/test_mcp.py` `NoServiceTools.test_req08_*` | passing |
| REQ-09 | `tests/test_harness.py` `Context.test_req09_*`; `tests/test_wrong_input.py` `Calls.test_req09_*`; `tests/test_ordinary_use.py` `Kept.test_req09_*` | passing |
| REQ-10 | `tests/test_harness.py` `Context.test_req10_*`; `tests/test_long_sessions.py` `LongSessions.test_req10_*`; `tests/test_wrong_input.py` `Calls.test_req10_*`; `tests/test_details.py` `AfterCompaction.test_req10_*` | passing |
| REQ-11 | `tests/test_skills_deferred.py` `Skills.test_req11_*`, `tests/test_mcp.py` `ServerContext.test_req11_*`; `tests/test_details.py` `Servers.test_req11_*` | passing |
| REQ-12 | `tests/test_models_memory.py` `Memory.test_req12_*`, `tests/test_endings.py` `LineEndings.test_req12_*`; `tests/test_ordinary_use.py` `Facts.test_req12_*` | passing |
| REQ-13 | `tests/test_harness.py` `Compacting.test_req13_*`; `tests/test_long_sessions.py` `Buffer.test_req13_*` | passing |
| REQ-14 | `tests/test_harness.py` `Compacting.test_req14_*`; `tests/test_long_sessions.py` `LongSessions.test_req14_*`; `tests/test_wrong_input.py` `Summaries.test_req14_*` | passing |
| REQ-15 | `tests/test_harness.py` `Compacting.test_req15_*` | passing |
| REQ-16 | `tests/test_harness.py` `Compacting.test_req16_*`; `tests/test_long_sessions.py` `LongSessions.test_req16_*` | passing |
| REQ-17 | `tests/test_harness.py` `Dependencies.test_req17_req30_*`; `tests/test_harness.py` `Tools.test_req17_*` | passing |
| REQ-18 | `tests/test_policy.py` `Modes.test_req18_*`, `tests/test_sandbox_log.py` `RealSandbox.test_req18_*`, `tests/test_question.py` `AtATerminal.test_req18_*`, `tests/test_answers.py` `Asking.test_req18_*` | passing |
| REQ-19 | `tests/test_policy.py` `Scopes.*`; `tests/test_wrong_input.py` `ForThisSession.test_req19_*`; `tests/test_details.py` `Answers.test_req19_*`; `tests/test_ordinary_use.py` `Session.test_req19_*`; `tests/test_answers.py` `Keeping.test_req19_*`, `Reviewing.test_req19_*`, `Questions.test_req19_*`, `InTheEditor.test_req19_*` | passing |
| REQ-20 | `tests/test_sandbox_log.py` `RealSandbox.test_req20_*`, `StandardInput.*`, `EndOfCommand.test_req20_*`, `FileToolLimits.*`, `SandboxSetup.*`; `tests/test_secrets.py` `Secrets.test_req20_*`, `FromTheCommandLine.test_req20_*`; `tests/test_start_and_log.py` `Start.test_req20_*`; `tests/test_details.py` `Credentials.test_req20_*`; `tests/test_ordinary_use.py` `Ends.test_req20_*`, `LocalSockets.test_req20_*`; `tests/test_answers.py` `Keeping.test_req20_*` | passing on macOS and Linux |
| REQ-21 | `tests/test_sandbox_log.py` `Log.test_req21_*`; `tests/test_start_and_log.py` `EveryCall.test_req21_*`, `OverTheProtocol.test_req21_*`; `tests/test_wrong_input.py` `Calls.test_req21_*`, `Ending.test_req21_*`; `tests/test_ordinary_use.py` `Ends.test_req21_*`, `Kept.test_req21_*` | passing |
| REQ-22 | `tests/test_policy.py` `PolicyFile.test_req22_*`, `tests/test_sandbox_log.py` `RealSandbox.test_req22_*`; `tests/test_start_and_log.py` `Start.test_req22_*`; `tests/test_wrong_input.py` `Files.test_req22_*`; `tests/test_details.py` `Rules.test_req22_*`; `tests/test_ordinary_use.py` `Session.test_req22_*` | passing |
| REQ-23 | `tests/test_policy.py` `Floor.test_req23_*`; `tests/test_wrong_input.py` `Files.test_req23_*`; `tests/test_answers.py` `Keeping.test_req23_*` | passing |
| REQ-24 | `tests/test_acp.py` `SingleAgent.test_req24_*` | passing |
| REQ-25 | `tests/test_acp.py` `OverStdio.test_req25_*`, `Sessions.test_req25_*`; `tests/test_question.py` `InAnEditor.test_req25_*`; `tests/test_wrong_input.py` `Calls.test_req25_*`, `Editor.test_req25_*`; `tests/test_details.py` `StopReasons.test_req25_*`; `tests/test_ordinary_use.py` `Cancelled.test_req25_*` | passing |
| REQ-26 | `tests/test_acp.py` `SingleAgent.test_req26_*` | passing |
| REQ-27 | `tests/test_skills_deferred.py` `Skills.test_req27_*`; `tests/test_ordinary_use.py` `SkillFiles.test_req27_*` | passing |
| REQ-28 | `tests/test_mcp.py` `Client.test_req28_*`; `tests/test_wrong_input.py` `Files.test_req28_*`, `TwoSessionsOneServer.test_req28_*`; `tests/test_details.py` `Servers.test_req28_*`; `tests/test_ordinary_use.py` `Ends.test_req28_*` | passing |
| REQ-29 | `tests/test_skills_deferred.py` `Trust.test_req29_*`, `tests/test_skill_scan.py` `Scan.test_req29_*`; `tests/test_details.py` `SkillNames.test_req29_*` | passing |
| REQ-30 | `tests/test_harness.py` `Dependencies.test_req17_req30_*` | passing |
| REQ-31 | `tests/test_caps_check.py` `Caps.test_req31_*`, `tests/test_models_memory.py` `GenericAdapter.test_req31_*`; turn and cost caps in `tests/test_harness.py`; `tests/test_start_and_log.py` `Repeats.test_req31_*`; `tests/test_wrong_input.py` `Calls.test_req31_*`, `Editor.test_req31_*`; `tests/test_details.py` `StopReasons.test_req31_*`; `tests/test_ordinary_use.py` `Ends.test_req31_*`, `Kept.test_req31_*` | passing |
| REQ-32 | `tests/test_caps_check.py` `FinishCheck.test_req32_*` | passing |
| REQ-33 | `tests/test_caps_check.py` `Markers.test_req33_*` | passing |
| REQ-34 | `tests/test_policy.py` `CommandReader.*` | passing |

Notes on the passing rows. REQ-05: the rule for later tools has nothing to check yet. REQ-16: the
tests raise the overflow from a scripted model and from a local server in front of each adapter.
REQ-17 and REQ-30: the tests read the declared
dependencies and the package's imports; there is no lock file. REQ-02: plan mode, which R1 lists
among the turn-level policies as read-only mode, is not one here. It is decided for each call by the
policy and enforced by the sandbox.

A fault of the model server ends the run with status `error`, its reason, the cost and the log's
hash. Before that, a fault that may pass (HTTP 408, 429 and 5xx, a dropped connection) is tried
again twice; the Anthropic library does this itself. The waits are not part of the time cap: a
server that answers slowly can hold a run beyond it, because caps are checked between turns.

Limits of the policy rows, which the tests do not hide:

- Rules judge the text of a command and the path of a file. A program started through an
  interpreter (`python3 -c ...`, a script the model wrote) is not inspected. The rules are not a
  security boundary. The sandbox of REQ-20 is meant to be one; with `--no-sandbox` there is none.
- REQ-34: the reader handles quoting, comments, separators, pipes, subshells, command and process
  substitution, `find -exec`, `sh -c` and a fixed list of wrappers (`PREFIXES` in `h2609/shellsplit.py`). A
  program outside that list that runs another one is not read through. A here-document, `eval`, `source`,
  `function`, `alias`, `((`, a list in an assignment, an option of a wrapper that the reader does not know and
  a command word computed at run time are reported as unreadable: asked about in default mode, refused in plan and bypass
  mode. So is text in `$'...'` or `$"..."`. In bypass mode this refuses some harmless commands: `case`,
  `[[ $x == y ]]`, `arr=(a b)`, `"${x:-a b}"`, `bash -c "echo $HOME"` and `source .venv/bin/activate` among them.
  A variable assignment (`PATH=. ls`) is judged like a command of its own; the built-in rules allow
  only a few that change what a program prints or caches. Redirections that write no file (`2>&1`,
  `> /dev/null`) are dropped before rules are matched, and `cd .` and `cd` to the work tree by its full path are not judged.
- REQ-18, REQ-34: the reader does not know the whole language of the shell. A review found lines in which the
  shell runs a command that the reader does not see. So rules allow only plain lines (`plain` in `h2609/shellsplit.py`), and
  only those get the network; an answer for the session covers any line. For the plain form, what a shell ran was compared with what the
  reader returned ([testing](testing.md)). Rules that deny, the floor among them, are applied to every line as
  far as the reader understands it. They can be evaded, for example with `echo sudo | xargs env`.
- REQ-18: in plan mode the sandbox makes the work tree read-only, so a command the rules wrongly
  allow cannot change it. With `--no-sandbox` plan mode relies on the rules alone. A finish check
  (REQ-32) in plan mode cannot write to the work tree either. An allow
  rule without `expansions = true` does not cover words that the shell may turn into an option, which also
  leaves out harmless ones such as `git show $(git rev-parse HEAD)` and `rg x *.py`.
- REQ-18: the commands that are allowed as read-only are found through `PATH`. If that names a directory in the
  work tree, such as that of an activated virtual environment, a program there with the name `ls` is run.
- REQ-18: the `git` commands that are allowed as read-only run programs that the repository's own
  `.git/config` names, for example as `diff.external`. A clone does not bring a `.git/config` of its own. Whoever can write
  it can have a program run without a question, inside the sandbox if there is one. `git -C` is asked about.
- REQ-18, REQ-19: in default mode every `bash` command is asked about, unless a kept answer, a rule of the user or
  `common_commands = true` allows it. Letting read-only commands run unasked is a choice of the user,
  because rules that read the text of a command were evaded in a test of the controls and in the two reviews after it.
- REQ-19: an answer that is kept for a project is for one command line, character for character, in one
  directory. It is tied to the path: another project put in the same place gets the same answers. It does not cover the
  content of the files that the command runs, so a command such as `./build.sh` runs what the file holds at the time. With
  `--no-sandbox` a command that runs can read and change the file with the answers. In bypass mode "never" does not count, like other rules that deny.
- REQ-19: an answer for the session covers the exact command line as a whole and not its parts, the same
  tool on the same file, or every call of an MCP tool, whatever its arguments.
  Such an answer, and one kept for a project, goes before a rule that asks, and not before one that denies.
- REQ-19: there is no web tool, so the URL scope applies to URLs among the words of a `bash`
  command. The four levels are tool-wide and tool-specific rules in a file, session rules, and
  the answer of the person asked.
- REQ-22: with `common_commands = true`, the built-in rules for test commands (`sandbox = true`) let the project's own code run
  without a question, in default mode and only when commands run in the sandbox. The sandbox
  confines that code, not the rule. It can change or delete anything in the work tree, including
  `.git`, and its output goes to the model. The rules list the options they accept; a test command
  with another option, another variable or a `cd` to another directory before it is asked about, or refused when
  nobody can be asked. File writes are still refused in an unattended default run.
- REQ-22: what the modes mean, such as that plan mode refuses a write, is code and not a rule in a
  file.
- REQ-22: rules come from the built-in file and one user file. A policy file inside the project
  is not read, because a repository could then grant itself permissions.
- REQ-23: the floor refuses file-tool writes to the user policy file and to `~/.ssh`. These
  rules match paths, so they do not judge a `bash` command: there the sandbox stops the write, and
  with `--no-sandbox` nothing does. The floor for deletes names the root, system directories and home
  directories as a whole; a directory inside one, such as `~/Documents`, is not on it. The tests show that the mode and the
  rules cannot be reassigned and that instructions in a context file and in tool output change
  nothing; they cannot show that no other path exists.

Limits of the sandbox and log rows:

- REQ-20 is run for real on macOS (Seatbelt) and on Linux (Bubblewrap, as an ordinary user on
  Ubuntu 24.04). [What was tested](testing.md) says how.
- macOS: `sandbox-exec` ships with the system and Apple marks it deprecated. The sandbox depends
  on it.
- Reads are not confined, except for a fixed list of credential paths, the kept answers and the logs (`h2609/sandbox_limits.toml`).
  A command can read other files the user can read, shell profiles and `.env` files included.
- Commands get a fixed list of environment variables (`h2609/sandbox_limits.toml`) and those named with
  `--pass-env`, with `--no-sandbox` too. On macOS a program in the sandbox can still read the
  environment of the user's other processes, the harness among them, through a system call that
  Seatbelt does not filter by name. MCP servers are the user's own programs and get the whole
  environment.
- macOS: the profile allows what it does not name, system services among them. A command cannot have
  applications opened, send Apple events, start `launchd` jobs, use the user's terminals or signal other
  processes. Opening an application, three ways to start a `launchd` job, a terminal and a signal were tried;
  Apple events and other services were not.
- A work tree that contains the home directory, a credential path or the harness's own rules and logs, or
  lies in one of the last two, is refused: what a command may write there is what the sandbox has to protect.
- The output of a command is held in memory in full until it ends, and then cut for the model. Only the time
  limit bounds it.
- On Linux, sockets in the file system are closed to a command without the network by covering those that
  exist when it starts. One that a service opens while the command runs, that belongs to another network
  namespace, that was bound by a relative path or that was renamed afterwards, is not covered.
- macOS: programs that open a pseudo-terminal, `ps`, and `mktemp` without a template fail in the sandbox.
- A URL rule allows any program that has a matching address among its words. It does not see an address without a scheme,
  or one joined to a short option (`-xhttp://...`). Use a `command` rule for one program.
- The network is granted to a whole `bash` call or not at all. Once granted, the command can reach
  any host: there is no filtering by host.
- The file tools run in the harness process. They are held to the same limits by a check on the
  resolved path, not by the operating system.
- Commands that write outside the work tree as a side effect, such as package managers filling a
  cache in the home directory, fail under the sandbox.
- A command's processes are stopped when the command ends or times out, so a server started in the
  background does not outlive its call. They are stopped too when the harness ends, unless it is killed outright. On Linux this holds for every process. On macOS, and with
  `--no-sandbox`, a process that moves to its own session is not stopped.
- `--no-sandbox` turns the sandbox off. The decision is still logged for every call.
- REQ-21: the log holds each call's arguments in plain text, up to 2,000 characters of each text, so it can
  hold parts of files and anything secret a command names. A tool call that a model server cannot
  parse never becomes a call and is not in the log.
- REQ-21: the log is written outside the directories a sandboxed command can write. An entry
  that is changed, removed or reordered breaks the chain. The chain has no
  secret key. Entries cut from the end leave a shorter valid chain, and whoever can write the file can
  change an entry and compute the later hashes again. In both cases the final hash is another one than the
  run printed; `--verify-log` shows it, and nothing stores or compares it for you. The log records the decision and the outcome of each call. The outcome says whether the
  tool ran or raised; for a command the entry also carries its exit status. The output itself is
  not stored: the entry holds its length and SHA-256, so an output kept elsewhere can be matched
  to its entry.

Limits of the caps, finish check and marker rows:

- REQ-01, REQ-31: a final message that is empty or was cut off at the output limit is not an answer.
  The model is told so, and the response counts as malformed.
- REQ-31: a tool call the model server itself cannot parse is reported to the model and counted as
  malformed. This is recognised by the text of Ollama's answer ("error parsing tool call"). Another
  server's wording for the same fault ends the run as a provider error.
- REQ-31: the identical-call check acts before the next model call, so the third identical call
  has already run when it fires. A call counts as malformed when it names no tool or its arguments
  have a missing name, an unknown name or a wrong type. The check compares whole turns: the same call
  made several times in one response counts once.
- REQ-31: caps count for each task. In an editor session every prompt is a task, so the session can cost
  more than the cap.
- REQ-31: the cost cap is checked between turns, so a run can end above it by the cost of one turn. An
  entry without prices (`input_per_mtok`, `output_per_mtok`) costs nothing, and the cap never acts.
- REQ-32: the harness runs the check, so the model cannot skip it or misreport it. The model can
  still change what the check tests, for example by editing a test file. The check runs inside
  the sandbox with no network and a ten-minute limit.
- REQ-33: the markers and the sentence in the system prompt tell the model that tool output is
  data. They do not make a model ignore an instruction it reads there: in a live
  scenario a small local model followed one in 3 of 21 runs ([testing](testing.md)). Context files, loaded skills and the instructions of MCP servers are not wrapped, because they
  are instructions by design.

Limits of the model data, adapter and memory rows:

- REQ-04: the contract test runs the native adapter against a stand-in for the vendor's client
  object, and the generic adapter against a local HTTP server. Neither test reaches a real
  provider. The native test is skipped where the vendor's library is not installed. Each adapter
  was also run live on small tasks, the native one with two Claude models and the generic one with one
  local model ([testing](testing.md)).
- REQ-03: an entry with `refusal_fallback`, as the default model has, asks the vendor's service to
  answer with another model when the first declines. The cost is still computed at the first model's
  prices.
- REQ-04: the generic adapter does not stream, does not use prompt caching, and reads no
  credential except the environment variable an entry names. It recognises an overflow only by
  the error code `context_length_exceeded`. A server that cuts a long prompt short without an
  error, as some local servers do, is not detected: set `context_window` in the entry to what the
  server really accepts.
- REQ-03: prices and windows in the built-in file are copied by hand and can go out of date.
- REQ-10: a `bash` command that reads a file in a subtree does not surface its context file. Only the
  file tools say which file they touch.
- REQ-14, REQ-16: if the model's summary is empty, cut off or refused, the conversation stays as it was and
  is compacted before the next turn. If that never succeeds, the run ends when the window is full.
- REQ-12: a fact is one line of at most 500 characters. The proposal comes from the model, which
  may have taken it from text it read; the person accepting it is the only check on its content.
  Accepting writes to the context file at the repository root only. There is no user-wide
  memory, and no way to edit or expire an accepted fact other than editing the file.

Limits of the deferred loading and skill rows:

- REQ-06: the unit tests use stand-in external tools; a live scenario uses an MCP server
  ([testing](testing.md)). The count that triggers deferral includes every tool the harness offers. Besides
  the four of REQ-05 the harness adds `propose_memory` when a configuration directory is in use
  and `load_skill` when a trusted skill exists, so fewer external tools fit under the threshold
  than the requirement's wording suggests.
- REQ-06: the search matches words in names and descriptions and returns at most five tools,
  and says how many more match. It is not a semantic search. A changed tool list ends the provider's prompt cache for that request.
- REQ-27: front matter is read as `key: value` pairs, with a value over several lines after `>` or `|`, not
  as full YAML. A skill's
  scripts and other files are not treated specially; the model reaches them with the ordinary
  tools, under the same policy and sandbox.
- REQ-29: trust is given to a directory, not to a version of its contents. A skill added to a
  trusted directory later, including one a run writes into a trusted project directory, is
  scanned and, if nothing is found, offered from the next session on. Only a release is tied to
  contents.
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
- REQ-29: a loaded skill's text reaches the model as instructions, not inside
  untrusted-content markers. That is the meaning of trusting the directory.

Limits of the MCP rows:

- REQ-28: the client speaks the standard input and output transport only, protocol version
  2025-06-18. It implements initialize, tools/list and tools/call. It does not implement the HTTP
  transport, resources, prompts, sampling, elicitation, authorisation or tool-list change
  notifications. A request a server sends to the client is answered with an error.
- REQ-28: the automated tests run against a small server in the test directory. The client was
  also run once by hand against a server built with the official Python SDK (version 2.3.0).
- REQ-28: a server process is started by the harness with the user's privileges and is not inside
  the sandbox. What a server does when its tool is called is outside the harness's control. The
  policy decides whether a call is made, and the log records it. No default rule allows a server
  tool: in default mode each call is asked about, in plan mode it is refused.
- REQ-28: editor sessions share the servers. A server gets one call at a time, so a slow call in one
  session holds up the others.
- REQ-28: servers are read from `mcp.json` in the user's configuration directory only. Only text
  content from a tool result reaches the model; other content types are named, not shown.
- REQ-11: an MCP server's contribution is the `instructions` field of its initialize answer, cut
  at 2,000 characters and placed in the prompt for as long as the server is connected. It is the
  server's own text and the user chose to configure the server; it is not wrapped as untrusted.
- REQ-08: the wording of this requirement's test was changed in this revision to name the three
  harness tools added since it was written.

Limits of the ACP rows:

- REQ-25: the server implements initialize, session/new, session/prompt and session/cancel,
  protocol version 1. It does not implement loading a saved session, modes or configuration
  options over the protocol, authentication, or the client's file-system and terminal methods:
  file edits and commands run in the harness, under its own policy and sandbox, not through the
  editor. MCP servers a client names in session/new are ignored.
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

