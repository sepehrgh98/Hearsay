---
title: Documentation map
summary: Start here. Index of all EditoralFlow documentation for humans and AI agents, plus the rules for keeping it current.
status: current
updated: 2026-12-23
---

# Documentation map

Start here. Every documentation file is listed below with what it answers. Files are Markdown with a short YAML header (`title`, `summary`, `status`, `updated`) so both people and agents can scan them.

## Where things are

| File | Answers | Status |
| --- | --- | --- |
| [fact-sheet-evaluation.md](fact-sheet-evaluation.md) | Capture public pages, review references and score offline replays. | guide |
| [mcp-client-setup.md](mcp-client-setup.md) | How do I connect Claude Code or Claude Desktop, check a cited verdict, connect GitHub, or run the Phase 8 fixture? | guide |
| [Project README](../README.md) | What will Hearsay do, what works today, and how do I run the EditoralFlow engine and inspect its benchmarks? | current |
| [product/vision.md](product/vision.md) | Who will Hearsay serve, and what principles guide the EditoralFlow engine? | agreed |
| [product/roadmap.md](product/roadmap.md) | What gets built in which phase, and when is a phase done? Includes the Phase 6.5 follow-ups, Phase 9 results and the Hearsay phases 10 to 16. | agreed |
| [product/ai-visibility-product.md](product/ai-visibility-product.md) | Hearsay, the product: what AI assistants say about a business, mistakes found with the fact-check engine, approved fixes, progress tracking. Defines Phases 10 to 16. | agreed |
| [product/concept-priorities.md](product/concept-priorities.md) | Which AI engineering concepts matter, and where does each appear? | agreed |
| [architecture/target-architecture.md](architecture/target-architecture.md) | What will the finished system look like, and with which stack? | agreed |
| [architecture/current-state.md](architecture/current-state.md) | How do draft review, fact-checking, evaluation, and saved editorial review jobs work today? Where are the [backend tests and shared helpers](architecture/current-state.md#backend-tests)? Includes the Inbox home screen, Quick check, the Library, Settings → Integrations, Settings → Memory, the shared tools and MCP transports, saved-review assistant citations, dismissed findings, and the Postgres call ledger, metrics API and dashboard. | current |
| [House style guide](../backend/app/data/house_style.json) | Which numbered writing rules does Style check in saved reviews? | current |
| [Evaluation baselines](../backend/evals/benchmarks/baselines/) | Which files do local comparisons and CI read? | current |
| [Connected connector scorecard](../backend/evals/benchmarks/scorecards/connectors_phase8.json) | How did the assistant score with connected fixture tools enabled? | current |
| [Connector baseline scorecard](../backend/evals/benchmarks/baselines/connectors.json) | How did the saved-review assistant score before connected-app tools were available? | current |
| [Memory scorecard](../backend/evals/benchmarks/scorecards/memory_phase9.json) | Which scripted targets passed and which real error was grouped? | current |
| [Assistant memory scorecard](../backend/evals/benchmarks/scorecards/assistant_memory_phase9.json) | How did local Ollama handle six preference and instruction cases? | current |
| [Memory baseline scorecard](../backend/evals/benchmarks/baselines/memory.json) | What does the memory eval score with no memory? | current |
| [decisions/](decisions/) | Why was each significant choice made? (ADRs, numbered) | ongoing |
| [phases/](phases/) | Detailed design and outcome of each phase | ongoing |

### Decisions

| ADR | Title | Status |
| --- | --- | --- |
| [0001](decisions/0001-fact-checking-as-core.md) | Fact-checking is the core of EditoralFlow | accepted |
| [0002](decisions/0002-tech-stack.md) | Tech stack | accepted (evals row superseded by 0013) |
| [0003](decisions/0003-langgraph-from-phase-0.md) | LangGraph from Phase 0 | accepted |
| [0004](decisions/0004-async-llm-calls.md) | Async LLM calls | accepted |
| [0005](decisions/0005-json-outputs-for-structured-answers.md) | JSON outputs for structured answers | accepted |
| [0006](decisions/0006-local-models-with-ollama.md) | Local models with Ollama for development | accepted |
| [0007](decisions/0007-claims-and-labels.md) | Claims and labels | accepted |
| [0008](decisions/0008-citations-by-sentence-number.md) | Citations by sentence number | accepted |
| [0009](decisions/0009-bm25-baseline.md) | BM25 baseline | accepted |
| [0010](decisions/0010-fact-check-subgraph.md) | Fact-check as a subgraph | accepted |
| [0011](decisions/0011-opt-in-langsmith-tracing.md) | Opt-in LangSmith tracing | superseded by 0012 |
| [0012](decisions/0012-full-content-langsmith-traces.md) | Full-content LangSmith traces | accepted, amended with pattern masking |
| [0013](decisions/0013-own-eval-runner-with-langsmith-experiments.md) | Own eval runner with optional LangSmith experiments | accepted |
| [0014](decisions/0014-step-wise-evaluation.md) | Step-wise evaluation with oracle mode | accepted |
| [0015](decisions/0015-ci-eval-gate.md) | CI eval gate on retrieval | accepted (triggers updated by 0016, sample size by 0022) |
| [0016](decisions/0016-retrieval-gate-on-pull-requests-to-main.md) | Run the retrieval gate on pull requests targeting main | accepted |
| [0017](decisions/0017-local-evaluation-panel.md) | Keep evaluation run controls in the local development app | accepted |
| [0018](decisions/0018-qdrant-vector-store.md) | Qdrant vector store | accepted |
| [0019](decisions/0019-local-embedding-and-reranker-models.md) | Local embedding and reranker models | accepted |
| [0020](decisions/0020-hybrid-retrieval-with-rrf-and-reranking.md) | Hybrid retrieval with RRF and reranking | accepted |
| [0021](decisions/0021-provisional-bm25-minilm-default.md) | Provisional BM25 and MiniLM default | superseded by 0023 |
| [0022](decisions/0022-sampled-retrieval-gate.md) | Sampled retrieval gate for pull requests | accepted |
| [0023](decisions/0023-bm25-minilm-retrieval-default.md) | Confirm BM25 and MiniLM as the retrieval default | accepted |
| [0024](decisions/0024-self-correcting-claim-loop.md) | Self-correcting claim loop and proof citation selection | accepted |
| [0025](decisions/0025-stated-confidence-and-review-threshold.md) | Stated confidence and review threshold | accepted |
| [0026](decisions/0026-budgeted-sentence-context.md) | Budgeted sentence context | accepted |
| [0027](decisions/0027-reviews-as-durable-jobs.md) | Reviews as durable jobs | accepted |
| [0028](decisions/0028-editor-approval-with-interrupt-and-checkpointer.md) | Editor approval with interrupt and a Postgres checkpointer | accepted |
| [0029](decisions/0029-house-style-guide-rag.md) | House style retrieval, rule citations and saved-review finding checks | accepted |
| [0030](decisions/0030-shared-tools-layer-and-human-only-approval.md) | Shared tools layer and human-only approval | accepted |
| [0031](decisions/0031-mcp-server-with-official-sdk.md) | MCP server with the official SDK | accepted |
| [0032](decisions/0032-tool-using-editor-assistant.md) | Tool-using editor's assistant and saved findings context | accepted |
| [0033](decisions/0033-design-system-shadcn-light-dark.md) | Design system with shadcn/ui, light and dark themes | accepted |
| [0034](decisions/0034-app-shell-and-document-centric-review.md) | Sidebar app shell and document-centric review workspace | accepted |
| [0035](decisions/0035-read-only-api-additions-for-ux.md) | Read-only API additions for the product UI | accepted |
| [0036](decisions/0036-filter-citations-and-editorial-findings.md) | Filter citations and editorial findings | accepted |
| [0037](decisions/0037-postgres-review-queue.md) | Use Postgres for the review queue | accepted |
| [0038](decisions/0038-model-call-ledger-and-dashboard.md) | Record model usage in a Postgres ledger | accepted |
| [0039](decisions/0039-exact-caches-and-verification-routing.md) | Use exact caches and keep routing opt-in | accepted |
| [0043](decisions/0043-invite-only-editor-accounts.md) | Invite-only editor accounts | accepted |
| [0044](decisions/0044-mcp-client-and-editor-owned-connections.md) | MCP client and editor-owned connections | accepted |
| [0045](decisions/0045-outside-tool-classification-and-fingerprints.md) | Outside tools start off, switching on a lookup tool confirms read access, and changed tools switch off | accepted |
| [0046](decisions/0046-editor-approved-connector-actions.md) | Editor-approved connector actions | accepted |
| [0047](decisions/0047-outside-content-is-not-fact-check-evidence.md) | Outside content informs assistant answers separately from paper evidence | accepted |
| [0048](decisions/0048-github-read-only-oauth.md) | Registered GitHub App, not an OAuth app, for public read-only lookups | accepted |
| [0049](decisions/0049-editor-only-memory-signals.md) | Only the editor's own actions can teach editor memory | accepted |
| [0050](decisions/0050-learned-preferences-by-fixed-rules.md) | Learn preferences with fixed rules, not a model | accepted |
| [0051](decisions/0051-overrides-are-precedents-shown-as-hints.md) | Verdict overrides are precedents shown as hints | accepted |
| [0052](decisions/0052-assistant-memory.md) | Editor-confirmed preferences in assistant chat | accepted |
| [0053](decisions/0053-memory-controls.md) | Separate review choices from editor memory | accepted |
| [0054](decisions/0054-hearsay.md) | Reuse the fact-check engine for Hearsay | accepted |
| [0055](decisions/0055-confirmed-sheet.md) | Use the latest owner-confirmed fact sheet | accepted |
| [0058](decisions/0058-sentence-evidence.md) | Check website facts against numbered sentences | accepted |
| [0059](decisions/0059-website-reader.md) | Limit website reads to the owner’s site | accepted |
| [0060](decisions/0060-adaptive-collection.md) | Bound adaptive page selection and keep a deterministic baseline | accepted |
| [0061](decisions/0061-fact-validation.md) | Validate proposals before counting coverage | accepted |
| [0062](decisions/0062-collection-recovery.md) | Recover reading jobs and protect owner edits and confirmations | accepted |
| [0063](decisions/0063-business-screen.md) | Review the business fact sheet in the existing app | accepted |
| [0064](decisions/0064-frozen-collection-eval.md) | Compare collection strategies on frozen website graphs | accepted |
| [0065](decisions/0065-fact-sheet-diagnostics.md) | Isolate benchmark runs and measure extraction losses | accepted |
| [0066](decisions/0066-partial-reads.md) | Keep verified work after an incomplete read | accepted |
| [0067](decisions/0067-bounded-extraction.md) | Bound business extraction requests and resume by section | accepted |
| [0068](decisions/0068-grouped-evidence.md) | Verify item and price evidence together and preserve legacy citations | accepted |
| [0069](decisions/0069-location-isolation.md) | Keep each business sheet scoped to one location | accepted |
| [0070](decisions/0070-hybrid-business-extraction.md) | Keep verified rule results when model extraction fails | accepted |
| [0071](decisions/0071-branch-headings.md) | Bind names to the next address and combine compatible address evidence | accepted |
| [0072](decisions/0072-fact-sheet-strategy.md) | Recommend fixed collection pending reviewed release evidence | accepted |

### Phases

| Phase | Design | Status |
| --- | --- | --- |
| 0 Clean foundation | [phase-0-foundation.md](phases/phase-0-foundation.md) | done |
| 1 Fact-check MVP | [phase-1-fact-check-mvp.md](phases/phase-1-fact-check-mvp.md) | done |
| 1.5 LangSmith tracing | [phase-1.5-langsmith-tracing.md](phases/phase-1.5-langsmith-tracing.md) | done |
| 2 Evaluation harness | [phase-2-evaluation-harness.md](phases/phase-2-evaluation-harness.md) | complete |
| 3 Smarter search and a confident checker | [phase-3-hybrid-retrieval.md](phases/phase-3-hybrid-retrieval.md) | merged, verdict comparison pending |
| 4 Self-correcting verification | [phase-4-self-correcting-verification.md](phases/phase-4-self-correcting-verification.md) | implementation documented, measurement gate pending |
| 5 Editorial desk | [phase-5-editorial-desk.md](phases/phase-5-editorial-desk.md) | merged |
| 6 MCP server and editor's assistant | [phase-6-mcp-and-assistant.md](phases/phase-6-mcp-and-assistant.md) | merged |
| 6.5 Product UI and UX | [phase-6.5-product-ux.md](phases/phase-6.5-product-ux.md) | done on `phase-6.5` |
| 6.6 Answer quality | [phase-6.6-answer-quality.md](phases/phase-6.6-answer-quality.md) | implemented on `phase-6.6`, SciFact dev-100 deferred, hosted eval blocked |
| 7 Production hardening (7a service, 7b public) | [phase-7-production-hardening.md](phases/phase-7-production-hardening.md) | 7a merged, 7b draft-instruction protections, telemetry masking, audit log, demo workspaces, admin sign-in with Dashboard redirect, usage controls and invite-only editor accounts, private editor workspaces, and one sign-in page with My Dashboard on `phase-7b`; readable audit trail (E4) complete, admin editor activity and review ownership (E5) implemented, public deployment deferred |
| 8 Connectors | [phase-8-connectors.md](phases/phase-8-connectors.md) | merged (PR #20); eval and live Notion and GitHub checks in the Outcome |
| 9 Editor memory | [phase-9-editor-memory.md](phases/phase-9-editor-memory.md) | merged (PR #21). Outcome covers scores and limitations |
| 10 Hearsay README and product design | [phase-10-hearsay-readme.md](phases/phase-10-hearsay-readme.md) | done on `phase-10` ([README](../README.md) and [brand assets](images/brand/)) |
| 11 Business fact sheet | [phase-11-business-fact-sheet.md](phases/phase-11-business-fact-sheet.md) | Merged (PR #25). Fact sheet implementation complete, quality gate remains open. See Phase 11.5 for reliability follow-up. |
| 11.5 Extraction reliability | [Design](phases/phase-11.5-extraction-reliability.md) | Merged (PR #26). ADR 0072 records the fixed strategy recommendation and deferred validation. Owner accepted the scores on 2026-12-23; Phase 12 no longer blocked. |
| 12 AI answer scanner | [phase-12-ai-answer-scanner.md](phases/phase-12-ai-answer-scanner.md) | agreed 2026-12-24, next |

## Status values

`agreed` (decided, change only by a new decision) · `done` (phase complete) · `current` (describes the code as it is now) · `accepted` / `proposed` / `superseded` (ADRs) · `ongoing` (folder that grows) · `template` / `guide`.

## Rules for keeping documentation current

1. **Documentation is part of done.** A feature, fix or phase is not complete until the relevant files here are updated in the same pull request.
2. **After every feature:** update `architecture/current-state.md` and any file whose content is now wrong.
3. **Before every phase:** write `phases/phase-N-<name>.md` and get it agreed before coding.
4. **After every phase:** fill in the phase file's *Outcome* section and update the roadmap status.
5. **Every significant decision** gets a new ADR from `decisions/_template.md`, numbered in order. Never edit an accepted ADR's decision; supersede it with a new one.
6. **Keep this map in sync:** any new, renamed or removed file is reflected in the tables above.
7. **Update the `updated` date** in a file's header whenever its content changes.
8. **One topic per file**, short sections, tables for comparisons, Mermaid for diagrams.
