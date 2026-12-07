# Paper map

This map puts each recommendation of the paper next to the code and tests that answer it, one
clause at a time, so a reader can check the harness against the paper's own words.

Pinned version: **arXiv:2609.00006v1** (15 July 2026, the only version at the time of writing).
The quoted text is in [paper-section16.md](paper-section16.md), extracted from the v1 PDF.
[requirements.md](requirements.md) states each requirement and its acceptance test in full; this
map does not repeat them.

## How to read the map

- **Clause** numbers the prescriptive parts of each recommendation: R6.2 is the second clause of
  Recommendation 6. Evidence sentences are not mapped unless they state what to build.
- **Paper** is a quotation from Section 16, word for word.
- **Here** is the requirement that answers the clause, or one of:
  *Deviation* (the clause is not fully met; the reason is in requirements.md under the named
  requirement) and *Condition not met* (the clause applies only in a case that does not hold for
  this project; the reason is in the row).
- **Code** and **Tests** name files and tests that exist. Test names are
  `module.Class.method`; `*` matches any run of characters.

`tests/test_paper_map.py` checks that every recommendation and the minimum viable harness have
rows, that every quotation is found in the verbatim text, that every named file exists, that every
test name matches at least one test, and that every requirement named is defined. Renaming or
deleting a mapped test fails the suite and names the row.

## Map

| Clause | Paper | Here | Code | Tests |
|---|---|---|---|---|
| R1.1 | "Start with a linear while loop" | REQ-01 | h2609/loop.py | test_harness.Loop.test_req01_* |
| R1.2 | "graduate to a middleware pipeline only when orthogonal turn policies emerge" | REQ-02 | h2609/loop.py, h2609/policies.py | test_harness.Loop.test_req02_* |
| R1.3 | "once you need three or more independent turn-level policies" | REQ-02 | h2609/policies.py | test_harness.Loop.test_req02_*, test_caps_check.Caps.test_req31_the_assembled_agent_* |
| R1.4 | "adopt Mistral Vibe’s middleware pipeline pattern—each policy becomes a composable middleware, not a new branch in the loop body" | REQ-02 | h2609/loop.py, h2609/policies.py | test_harness.Loop.test_req02_* |
| R2.1 | "If you ship a foundation model, couple tightly to your home provider and expose a generic fallback adapter for portability" | Condition not met: this project ships no model. The generic fallback is built anyway (REQ-04). | h2609/openai_provider.py | test_models_memory.Contract.test_req04_* |
| R2.2 | "if you don’t, provider-native optimizations are still on the table—budget for per-model metadata instead" | REQ-03 | h2609/models.py, h2609/models.json, h2609/anthropic_provider.py | test_models_memory.ModelData.test_req03_* |
| R2.3 | "cache breakpoints, thinking tiers, and reasoning effort are reachable from an abstraction" | REQ-03 | h2609/models.json, h2609/anthropic_provider.py | test_models_memory.ModelData.test_req03_every_built_in_entry_*, test_models_memory.Contract.test_req03_cache_breakpoints_* |
| R3.1 | "Begin with just a bash tool." | Deviation (REQ-05) | h2609/tools.py | test_harness.Tools.test_req05_the_builtin_tools_are_exactly_four |
| R3.2 | "Add more tools only in response to observed failure modes." | REQ-05 | h2609/tools.py | test_harness.Tools.test_req05_* |
| R4.1 | "When your tool count exceeds ∼15, adopt deferred tool loading." | REQ-06 | h2609/deferred.py | test_skills_deferred.Deferred.test_req06_* |
| R5.1 | "exact unique-substring replacement for frontier models" | REQ-07 | h2609/tools.py | test_harness.Tools.test_req07_search_replace_needs_exactly_one_match |
| R5.2 | "a fuzzy cascade for open or weaker models" | REQ-07 | h2609/fuzzy.py, h2609/models.py | test_fuzzy_edit.FuzzyEdit.test_req07_* |
| R5.3 | "in either case handle drift at the tool, never by line numbers" | REQ-07 | h2609/tools.py | test_harness.Tools.test_req07_no_editing_tool_takes_a_line_number |
| R5.4 | "Match your edit-tool contract to your model tier" | REQ-07 | h2609/models.py, h2609/tools.py | test_fuzzy_edit.FuzzyEdit.test_req07_* |
| R6.1 | "Auto-discover hierarchical Markdown context files at project, user, and extension scopes" | REQ-09, REQ-11 | h2609/context.py, h2609/skills.py, h2609/mcp.py | test_harness.Context.test_req09_*, test_skills_deferred.Skills.test_req11_*, test_mcp.ServerContext.test_req11_* |
| R6.2 | "read your neighbors’ filenames too" | REQ-09 | h2609/context.py | test_harness.Context.test_req09_* |
| R6.3 | "Inject top-level content near the top of the system prompt" | REQ-09 | h2609/context.py | test_harness.Context.test_req09_* |
| R6.4 | "surface nested files just-in-time when tools touch their subtree" | REQ-10 | h2609/context.py | test_harness.Context.test_req10_*, test_long_sessions.LongSessions.test_req10_* |
| R6.5 | "let the model persist durable facts—by direct edits, bounded snapshot files, or a human-reviewed inbox" | REQ-12 | h2609/memory.py | test_models_memory.Memory.test_req12_* |
| R7.1 | "Implement threshold compaction at a fixed buffer below the model’s context window" | REQ-13 | h2609/compaction.py | test_harness.Compacting.test_req13_*, test_models_memory.ModelData.test_req03_a_small_window_*, test_long_sessions.Buffer.test_req13_* |
| R7.2 | "preserve a verbatim recent tail" | Deviation (REQ-14) | h2609/compaction.py | test_harness.Compacting.test_req14_*, test_long_sessions.LongSessions.test_req14_* |
| R7.3 | "merge summaries incrementally rather than re-summarizing" | REQ-15 | h2609/compaction.py | test_harness.Compacting.test_req15_* |
| R7.4 | "wire the same routine to fire reactively on overflow" | REQ-16 | h2609/compaction.py, h2609/loop.py | test_harness.Compacting.test_req16_*, test_models_memory.GenericAdapter.test_req04_an_overflow_error_* |
| R8.1 | "Do not build RAG over code." | REQ-17 | pyproject.toml | test_harness.Dependencies.test_req17_req30_* |
| R8.2 | "Use ripgrep, glob, tree-sitter symbol extraction, and file-system traversal instead." | Deviation (REQ-17): ripgrep, glob and traversal through `bash`; no tree-sitter tool (a prototype was tested and dropped) | h2609/tools.py | test_harness.Tools.test_req17_* |
| R9.1 | "implement a three-mode approval system (PLAN / DEFAULT / YOLO)" | REQ-18 | h2609/policy.py, h2609/sandbox.py | test_policy.Modes.test_req18_*, test_sandbox_log.RealSandbox.test_req18_* |
| R9.2 | "with permission-scope patterns" | REQ-19 | h2609/policy.py, h2609/default_policy.toml | test_policy.Scopes.* |
| R9.3 | "For a developer tool (semi-trusted) context" | REQ-18 | h2609/policy.py | test_policy.Modes.test_req18_* |
| R10.1 | "implement OS-level sandboxing" | Deviation (REQ-20): macOS and Linux, no Windows | h2609/sandbox.py | test_sandbox_log.RealSandbox.test_req20_*, test_sandbox_log.SandboxSetup.test_req20_* |
| R10.2 | "with policy-as-code" | REQ-22 | h2609/policy.py, h2609/default_policy.toml | test_policy.PolicyFile.test_req22_* |
| R10.3 | "and per-agent audit trails" | REQ-21 | h2609/actionlog.py | test_sandbox_log.Log.test_req21_*, test_start_and_log.EveryCall.test_req21_*, test_start_and_log.OverTheProtocol.test_req21_* |
| R10.4 | "reuse OS binaries" | REQ-20 | h2609/sandbox.py | test_sandbox_log.SandboxSetup.test_req20_* |
| R10.5 | "For enterprise / shared / automated contexts" | REQ-20 | h2609/sandbox.py | test_sandbox_log.RealSandbox.test_req20_the_sandbox_is_on_by_default_* |
| R11.1 | "codify safety rules as data or dedicated policy files rather than as imperative code" | REQ-22 | h2609/policy.py, h2609/default_policy.toml, h2609/sandbox_limits.toml | test_policy.PolicyFile.test_req22_* |
| R11.2 | "if you support a YOLO mode, keep a floor beneath it" | REQ-23 | h2609/policy.py, h2609/default_policy.toml | test_policy.Floor.test_req23_floor_* |
| R11.3 | "the bypass flag frozen at module import so injected content cannot flip it at runtime" | REQ-23 | h2609/policy.py | test_policy.Floor.test_req23_mode_and_rules_cannot_be_reassigned, test_policy.Floor.test_req23_text_read_during_a_run_* |
| R12.1 | "Stay single-agent until you can point to a concrete breadth-first exploration phase where parallel context isolation clearly beats serial search." | REQ-24 | h2609/tools.py | test_acp.SingleAgent.test_req24_* |
| R13.1 | "Ship an ACP server" | REQ-25 | h2609/acp.py | test_acp.OverStdio.test_req25_*, test_acp.Sessions.test_req25_* |
| R13.2 | "Keep your own sub-agents in-process." | Condition not met: there are no sub-agents (REQ-24). | h2609/acp.py | test_acp.SingleAgent.* |
| R13.3 | "For main-agent ↔ sub-agent coordination within your own runtime, do not adopt either" | REQ-26 | h2609/acp.py | test_acp.SingleAgent.test_req26_* |
| R14.1 | "Use Skills for capability templates (workflows, domain knowledge, procedural recipes)" | REQ-27 | h2609/skills.py | test_skills_deferred.Skills.test_req27_* |
| R14.2 | "MCP for external integrations (Slack, databases, internal APIs)" | REQ-28 | h2609/mcp.py | test_mcp.Client.test_req28_* |
| R14.3 | "If you install third-party skills, treat them as packages: trust tiers" | REQ-29 | h2609/skills.py | test_skills_deferred.Trust.test_req29_* |
| R14.4 | "scanning, and quarantine (Hermes) are the emerging baseline" | REQ-29 | h2609/skillscan.py, h2609/skill_rules.toml, h2609/skills.py | test_skill_scan.Scan.test_req29_* |
| R14.5 | "in that order of priority" | REQ-27, REQ-28 | h2609/skills.py, h2609/mcp.py | test_skills_deferred.Skills.test_req27_*, test_mcp.Client.test_req28_* |
| R15.1 | "Do not use LangChain, LangGraph, AutoGen, CrewAI, LlamaIndex, Pydantic AI, Genkit, Google ADK, or Semantic Kernel for the agent runtime." | REQ-30 | pyproject.toml | test_harness.Dependencies.test_req17_req30_* |
| R15.2 | "Use raw SDK calls" | REQ-30 | h2609/anthropic_provider.py, h2609/openai_provider.py | test_harness.Dependencies.test_req17_req30_the_package_imports_none_of_them |
| R16.1 | "Do not build a vector-embedding retrieval layer for code." | REQ-17 | pyproject.toml | test_harness.Dependencies.test_req17_req30_* |
| R16.2 | "first prove it improves over ripgrep+tree-sitter on a held-out task set before adding the infrastructure" | Condition not met: no semantic retrieval is proposed here. | pyproject.toml | test_harness.Dependencies.test_req17_req30_* |
| R17.1 | "Do not wrap every upstream SaaS API as a 1-to-1 tool." | REQ-08 | h2609/tools.py, h2609/mcp.py | test_mcp.NoServiceTools.test_req08_* |
| R17.2 | "Consolidate instead." | REQ-08 | h2609/tools.py, h2609/mcp.py | test_mcp.NoServiceTools.test_req08_* |
| R18.1 | "Do not over-engineer stuck detection" | REQ-31 | h2609/policies.py | test_caps_check.Caps.test_req31_the_assembled_agent_has_every_cap_and_nothing_heavier |
| R18.2 | "do ship the cheap caps" | REQ-31 | h2609/policies.py | test_caps_check.Caps.test_req31_*, test_start_and_log.Repeats.test_req31_*, test_models_memory.GenericAdapter.test_req31_*, test_harness.Loop.test_req02_turn_cap_and_cost_cap_are_policies |
| MVH.1 | "linear loop (Mini-SWE-Agent)" | REQ-01 | h2609/loop.py | test_harness.Loop.test_req01_* |
| MVH.2 | "middleware-style policies (Mistral Vibe)" | REQ-02 | h2609/policies.py | test_harness.Loop.test_req02_* |
| MVH.3 | "four-tool surface (bash, read, write, search_replace)" | REQ-05 | h2609/tools.py | test_harness.Tools.test_req05_the_builtin_tools_are_exactly_four |
| MVH.4 | "hierarchical Markdown context auto-discovery" | REQ-09 | h2609/context.py | test_harness.Context.test_req09_* |
| MVH.5 | "threshold compaction" | REQ-13 | h2609/compaction.py | test_harness.Compacting.test_req13_* |
| MVH.6 | "Start here, measure [17], add the minimum that your observed failure modes demand." | Deviation (REQ-05) | h2609/tools.py | test_harness.Tools.test_req05_the_builtin_tools_are_exactly_four |

MVH is Section 16.10, "A Minimum Viable Harness". Where Listing 3 is simpler than a
recommendation, this project follows the recommendation; requirements.md lists the four places.

## Open clauses

Four recommendations are not fully met, and one sentence of Section 16.10 is not followed. Each is stated as a deviation in requirements.md:

| Clause | What is missing |
|---|---|
| R3.1 | The harness starts with four tools, not with `bash` alone. |
| R7.2 | The kept tail drops the model's thinking blocks. |
| R8.2 | No tree-sitter symbol extraction. [A prototype was tested and dropped](symbol-search.md). |
| R10.1 | No Windows sandbox. |
| MVH.6 | The sandbox, skills and MCP were built from the start, not after observed failures. |
