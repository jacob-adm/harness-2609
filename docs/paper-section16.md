# Section 16 of the paper, verbatim

This file holds the text of Section 16, "Design Recommendations: A Practitioner's Guide", of:

> Paul Barbaste, Tristan Darrigol, Germain Vu, Tom Wiltberger. *Harness Engineering: Anatomy,
> Architecture, and Evolution of Coding Agents. A Source-Code Study of Eleven Systems.*
> arXiv:2609.00006v1, July 2026. https://arxiv.org/abs/2609.00006v1

The paper is licensed under CC BY 4.0 (https://creativecommons.org/licenses/by/4.0/). The text
was extracted from the v1 PDF (SHA-256
e81b5a4855adda8cc5e46db0a05cd69e0d0d542bd49cec6b157c17e6001395d7) with `pdftotext -layout`.
Changes: line breaks and page numbers removed, words split across lines rejoined, Markdown
headings added. The code of Listing 3 is not reproduced, only its caption. No other words were changed. The PDF is the authority.

[The paper map](paper-map.md) quotes from this file, and a test checks that every quotation is
found here word for word.

## 16 Design Recommendations: A Practitioner’s Guide

The preceding sections are descriptive, cataloging what the eleven production harnesses actually contain. This section is prescriptive: we distill the observations into actionable recommendations for an engineer designing a new coding agent. Each recommendation cites the observations that support it, names the systems that implement it, and identifies the trade-off that might justify a different choice. Where the corpus agrees with the Anthropic Effective Agents series [16–19], we flag the agreement as cross-source validation. Where the corpus diverges from or extends the series, we note that too. The recommendations are grouped by subsystem and ordered roughly in the sequence a practitioner would encounter them when bootstrapping an agent.

## 16.1 Loop Architecture

Recommendation 1. Start with a linear while loop; graduate to a middleware pipeline only when orthogonal turn policies emerge. Evidence: Observation 1 (loop sophistication does not predict benchmark performance); Mini-SWE-Agent’s 50-line linear loop reports 74%+ on SWE-Bench Verified (self-reported; see the footnote to Table 4). Upgrade path: once you need three or more independent turn-level policies (turn limits, cost caps, auto-compaction, context-budget warnings, read-only mode), adopt Mistral Vibe’s middleware pipeline pattern—each policy becomes a composable middleware, not a new branch in the loop body.

## 16.2 Provider Coupling

Recommendation 2. If you ship a foundation model, couple tightly to your home provider and expose a generic fallback adapter for portability; if you don’t, provider-native optimizations are still on the table—budget for per-model metadata instead. Evidence: Observation 2. Mistral Vibe’s “provider-first with generic fallback” remains the vendor pattern. For multi-provider harnesses, Pi’s per-model compat quirk flags, Hermes’s declarative provider profiles, and OpenCode’s transform matrix show that cache breakpoints, thinking tiers, and reasoning effort are reachable from an abstraction—the cost is a maintained per-provider conditioning layer, paid once and centrally.

## 16.3 Tool Design

Recommendation 3. Begin with just a bash tool. Add more tools only in response to observed failure modes. Evidence: Mini-SWE-Agent’s single-tool design reports 74%+ on SWE-Bench with essentially no tool infrastructure (self-reported); Aizawa et al. [18] caution that “more tools don’t always lead to better outcomes.” A common sequence is: add read_file and write_file when bash output truncation becomes a problem; add grep/glob when bash+find/rg feels awkward; add search_replace when full-file writes waste tokens.

Recommendation 4. When your tool count exceeds ∼15, adopt deferred tool loading. Evidence: Claude Code’s shouldDefer flag + ToolSearchTool reduces the initial prompt by ∼40%; Codex independently converged with defer_loading flags plus a BM25-ranked tool_search; Hermes collapses overflowing MCP catalogs into three BM25-searched bridge tools once schemas would exceed 10% of the context window. Below ∼15 tools the indirection is not worth the added complexity; above it, the prompt bloat becomes prohibitive.

## 16.4 File Editing

Recommendation 5. Match your edit-tool contract to your model tier: exact unique-substring replacement for frontier models, a fuzzy cascade for open or weaker models—and in either case handle drift at the tool, never by line numbers. Evidence: Observation 4. The frontier-model camp has converged on exact contracts (Claude Code; Mistral Vibe deleted its SEARCH/REPLACE tool and converged on exact matching mid-2026; Pi adds only Unicode/whitespace canonicalization with byte-fidelity overlay). The drift-tolerant camp serves broader model ranges (OpenCode’s nine-stage cascade at Levenshtein 0.65, Hermes’s nine-strategy chain, Aider’s RelativeIndenter). Gemini CLI’s LLM edit-fixer subcall is the emerging third option: repair the match with a model instead of a threshold. Avoid line-number-based edits: models drift on line numbers more than on contextual matching.

## 16.5 Memory and Context

Recommendation 6. Auto-discover hierarchical Markdown context files at project, user, and extension scopes—and read your neighbors’ filenames too. Evidence: all eleven systems that manage repo context converged on the pattern, and the newest ones read multiple conventions (Hermes: own file, then AGENTS.md, CLAUDE.md, .cursorrules; OpenCode: AGENTS.md/CLAUDE.md/CONTEXT.md plus remote URLs; OpenHands ingests three ecosystems’ files as scoped rules). Inject top-level content near the top of the system prompt, surface nested files just-in-time when tools touch their subtree (Mistral Vibe, OpenCode, Hermes, Gemini CLI), and let the model persist durable facts—by direct edits, bounded snapshot files, or a human-reviewed inbox (Observation 5).

Recommendation 7. Implement threshold compaction at a fixed buffer below the model’s context window; preserve a verbatim recent tail; merge summaries incrementally rather than re-summarizing; and wire the same routine to fire reactively on overflow. Evidence: Claude Code fires below a 13 K-token buffer and post-restores files; Gemini CLI compacts at 50% preserving the last 30%; Pi and OpenCode pass the previous summary back for merging (anchored/iterative summaries), which preserves early decisions that from-scratch re-summarization loses; Mistral Vibe re-injects prior user messages into the compacted envelope and reuses the routine on mid-turn ContextTooLong errors; OpenHands routes overflow errors into condensation. Aggressive compaction protects against context rot [19]; conservative preservation keeps recent reasoning coherent.

Recommendation 8. Do not build RAG over code. Use ripgrep, glob, tree-sitter symbol extraction, and file-system traversal instead. Evidence: Observation 9; 0/11 systems use vector embeddings for code retrieval; Rajasekaran et al. [19] favor JIT retrieval in practice, and all their concrete recommendations point toward deterministic tools. Code has rich deterministic structure (paths, language servers, tree-sitter parses) that semantic similarity cannot replicate, and changes minute-to-minute, making embeddings stale.

## 16.6 Safety Architecture by Deployment Context

Recommendation 9. For a developer tool (semi-trusted) context: implement a three-mode approval system (PLAN / DEFAULT / YOLO) with permission-scope patterns. Evidence: Gemini CLI’s PLAN/DEFAULT/YOLO modes, Mistral Vibe’s 4-layer permission hierarchy (tool-wide + tool-specific + session rules + interactive callback); matches how a human developer triages risk.

Recommendation 10. For enterprise / shared / automated contexts: implement OS-level sandboxing with policy-as-code and per-agent audit trails. Evidence: Observation 6; Codex and Gemini CLI ship native cross-platform sandboxes (Bubblewrap on Linux—vendored in Codex’s case—Seatbelt on macOS, restricted tokens on Windows), and Claude Code wraps Anthropic’s reusable sandbox-runtime as an opt-in. Gemini CLI’s implementation shows the cost is tolerable when you reuse OS binaries (Node child_process or equivalent) rather than writing namespace plumbing from scratch.

Recommendation 11. Regardless of tier, codify safety rules as data or dedicated policy files rather than as imperative code—and if you support a YOLO mode, keep a floor beneath it. Evidence: Codex’s Starlark execpolicy rules with parse-time-validated inline examples, Claude Code’s PreToolUse hooks, Gemini CLI’s per-mode TOML, OpenCode’s last-match-wins rulesets. Hermes adds the floor lesson: its twelve hardline patterns survive –yolo, with the bypass flag frozen at module import so injected content cannot flip it at runtime. Policies-as-code survive refactors and are auditable independently of the loop implementation.

## 16.7 Multi-Agent Orchestration

Recommendation 12. Stay single-agent until you can point to a concrete breadth-first exploration phase where parallel context isolation clearly beats serial search. Evidence: Hadfield et al. [17] caution that multi-agent systems use ∼15× more tokens than a chat baseline and that “most coding tasks involve fewer truly parallelizable tasks than research”; Mistral Vibe’s task tool delegates to sub-agents (its prompt encourages launching several in parallel), which is sufficient for most coding workflows.

Recommendation 13. Ship an ACP server: it is no longer just an editor integration—it makes your harness consumable by hosts and meta-orchestrators. Keep your own sub-agents in-process. Evidence: Observation 11. An ACP server now buys three audiences at once: IDEs (Zed, JetBrains), hosting harnesses (OpenHands runs Claude Code/Codex/Gemini CLI as interchangeable ACP backends), and meta-harnesses (Omnigent drives Goose and Qwen over ACP). Six of eleven corpus systems ship it. For agent ↔ agent mesh topologies, A2A remains Gemini CLI’s bet alone—defensible, unproven. For main-agent ↔ sub-agent coordination within your own runtime, do not adopt either (see Recommendation 12): in-process primitives are what production systems use, and even the cross-process exceptions (Pi’s JSONL extension, Hermes’s SQLite-blackboard swarm) avoid the standard protocols for that role.

## 16.8 Extensibility

Recommendation 14. Use Skills for capability templates (workflows, domain knowledge, procedural recipes) and MCP for external integrations (Slack, databases, internal APIs)—in that order of priority. Evidence: Observation 8: skills now lead MCP in adoption (9/11 vs. 8/11), discovery is cross-vendor (OpenCode reads ~/.claude/skills), and distribution has registries and provenance. MCP remains the right layer for running external processes; Pi demonstrates the defensible minimal position (skills plus CLI tools with READMEs, no MCP). If you install third-party skills, treat them as packages: trust tiers, scanning, and quarantine (Hermes) are the emerging baseline [89].

## 16.9 What Not to Build (Anti-Patterns)

Recommendation 15. Do not use LangChain, LangGraph, AutoGen, CrewAI, LlamaIndex, Pydantic AI, Genkit, Google ADK, or Semantic Kernel for the agent runtime. Evidence: Observation 9; 0/11 production harnesses in the corpus use these frameworks—Gemini CLI skips Google’s own. Schluntz & Zhang [16] explicitly warn: “frameworks often create extra layers of abstraction that can obscure the underlying prompts and responses, making them harder to debug.” Use raw SDK calls—or, the 2026 corollary (Section 14.2): if you want a batteries-included starting point, the harness SDKs (Claude Agent SDK, openai-codex, openhands-sdk) are the framework layer now, with the corpus’s patterns built in.

Recommendation 16. Do not build a vector-embedding retrieval layer for code. Evidence: Observation 9; 0/11 systems do this. The embeddings that do appear serve conversation memory (OpenClaw’s default hybrid search; Hermes’s opt-in plugins), and Hermes shows lexical SQLite FTS5 sufficing for that role at 642K-line scale. If you believe your domain needs semantic code retrieval, first prove it improves over ripgrep+tree-sitter on a held-out task set before adding the infrastructure.

Recommendation 17. Do not wrap every upstream SaaS API as a 1-to-1 tool. Evidence: Aizawa et al. [18]; “a common error we’ve observed is tools that merely wrap existing software functionality or API endpoints.” Consolidate instead.

Recommendation 18. Do not over-engineer stuck detection—but do ship the cheap caps, which cost a dozen lines. Evidence: Claude Code and Codex still ship no automated stuck detection and deliver production-quality agents. The floor moved, though: even Mini-SWE-Agent now caps consecutive malformed responses and wall-clock time, OpenCode’s doom-loop check is a three-identical-calls counter routed to a permission ask, and Hermes hashes call signatures but ships the hard stop disabled, trusting warnings. OpenHands’s five-scenario StuckDetector and Gemini CLI’s hybrid hash+LLM service remain platform-tier investments.

## 16.10 A Minimum Viable Harness

As a concrete starting point, Listing 3 sketches a minimum viable harness in ∼90 lines of Python, combining the patterns recommended above: linear loop (Mini-SWE-Agent), middleware-style policies (Mistral Vibe), four-tool surface (bash, read, write, search_replace), hierarchical Markdown context auto-discovery (all four provider-native systems), and threshold compaction (Claude Code/Gemini CLI/Mistral Vibe). It is not a drop-in library; it is a scaffold to be copied and specialized.

[Listing 3: A minimum viable harness, ∼90 LoC Python. Illustrative scaffold, not production code. Not reproduced here.]

The scaffold above deliberately omits features for which our corpus shows divergence: sandbox (Recommendations 9–10 are deployment-specific), multi-agent (Recommendation 12 defers it), MCP/Skills (Recommendation 14 is extensibility, not core). Start here, measure [17], add the minimum that your observed failure modes demand.

Observation 13. The 90-line minimum viable agent in Listing 3 implements 10 of the 18 recommendations directly and is compatible with the remaining eight. It does so with no framework dependencies, no RAG, no vector store, no multi-agent orchestration, and no sandbox, which lines up with the twin absences (Observation 9) and the “start simple” principle of [16]. We conjecture, without proof, that this scaffold running on a frontier model would match Mini-SWE-Agent’s SWE-Bench numbers, and that moving beyond those numbers is primarily a model-capability question (Observation 1) rather than a scaffold question.
