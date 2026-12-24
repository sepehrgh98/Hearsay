---
title: Roadmap
summary: The phased plan from MVP to production, with goals, scope, gates and deferred items.
status: agreed
updated: 2026-12-17
---

# Roadmap

The MVP ends at Phase 2. Each later stage starts only when the previous one passes its gate. Each phase begins with its own design discussion, recorded in `documentation/phases/`.

| Stage | Phases | Gate to move on |
| --- | --- | --- |
| **MVP** | 0 Clean foundation · 1 Fact-check MVP · 2 Eval harness | Baseline score recorded and running in CI |
| **Accuracy** | 3 Hybrid retrieval · 4 Self-correction | Beats the baseline on the eval |
| **Editorial desk** | 5 Orchestration · 6 MCP server | Survives a crash and resumes |
| **Ship and explain** | 7 Production · 8 Connectors · 9 Editor memory | Phase 9 merged |
| **Hearsay product** | 10 README and design · 11 Fact sheet · 12 Answer scanner · 13 Accuracy check · 14 Fixes and approval · 15 Report, Google listing and pilot · 16 Launch write-up | Pilot businesses tracked for six weeks |

## Phase 0: Clean foundation

- **Goal:** a codebase we can build on with confidence.
- **Scope:** layered backend structure; remove the duplicate LLM service; models from settings; structured output (JSON outputs) validated with Pydantic models; local models via Ollama by default, Claude by setting; retries, timeouts and token/cost tracking in the LLM layer; existing agents as a minimal LangGraph graph (Grammar and Style in parallel); pytest unit tests with a fake LLM; ruff, pyright and GitHub Actions; README; ADRs.
- **Design:** [phases/phase-0-foundation.md](../phases/phase-0-foundation.md)
- **Out of scope:** any new feature.
- **Done when:** CI is green on every push, and the existing grammar and style review still works.
- **Status:** done (2026-11-27). CI green; merged into `main`. See the design file's Outcome.

## Phase 1: Fact-check MVP

- **Goal:** the smallest version that checks facts end to end.
- **Scope:** SciFact abstracts as the corpus; BM25 keyword search only; a claim extractor; a verifier returning *supported*, *contradicted* or *can't tell* citing source sentences; the fact-check subgraph, alone via `POST /fact-check` and optionally inside the review graph; frontend highlights claims and shows evidence on click.
- **Design:** [phases/phase-1-fact-check-mvp.md](../phases/phase-1-fact-check-mvp.md)
- **Out of scope:** vector search, retries, orchestration, the queue.
- **Done when:** you paste a paragraph and see coloured claims with real citations.
- **Status:** implementation complete (2026-11-27). The live browser check confirmed highlights, exact SciFact quotations and an abstention without citations. See the design file's Outcome.

## Phase 1.5: LangSmith tracing

- **Goal:** inspect a Review run from claim extraction through retrieval and verification.
- **Scope:** opt-in graph tracing, BM25 and model call spans, and a verified debugging workflow using a public SciFact sample.
- **Design:** [phases/phase-1.5-langsmith-tracing.md](../phases/phase-1.5-langsmith-tracing.md)
- **Status:** complete (2026-11-27). Verified live Review traces in hosted LangSmith: first masked, then with full inputs and outputs after [ADR 0012](../decisions/0012-full-content-langsmith-traces.md).

## Phase 2: Evaluation harness

- **Goal:** know how good it is, and catch it getting worse.
- **Scope:** eval runner over the SciFact dev set; verdict accuracy, evidence recall@k, citation correctness and abstention rate; a small hand-labelled set of real-style articles; LLM-as-a-judge for claim extraction; use Phase 1.5 traces to evaluate the trajectory; a CI job on the full SciFact dev retrieval split that fails on regression; results table in the README.
- **Design:** [phases/phase-2-evaluation-harness.md](../phases/phase-2-evaluation-harness.md). Agreed refinements: step-wise scores with an oracle mode; grammar evaluated lightly, style not until Phase 5; CI gates on the free retrieval eval only on pull requests targeting `main`. LLM evals run locally with results committed in the baseline ([ADR 0015](../decisions/0015-ci-eval-gate.md) and [ADR 0016](../decisions/0016-retrieval-gate-on-pull-requests-to-main.md)).
- **Done when:** pull requests targeting `main` report retrieval score changes and a full evaluation baseline is committed.
- **Status:** complete (2026-11-29). Full Claude baseline committed; results in the README. See the design file's Outcome.

## Phase 3: Hybrid retrieval and reranking

- **Goal:** find the right evidence more often and improve verdicts once the evidence is found.
- **Scope:** train-only verifier examples, local BGE Small embeddings in Qdrant, BM25 and vector search fused with reciprocal rank fusion, local cross-encoder reranking, and a retrieval ablation on recall and latency.
- **Design and outcome:** [phases/phase-3-hybrid-retrieval.md](../phases/phase-3-hybrid-retrieval.md). Metadata filters are deferred because SciFact has no real metadata.
- **Done when:** recall@3 exceeds 85.2%, verdict accuracy exceeds 82% without a higher flip rate, the ablation is complete, and the 50-claim retrieval gate passes on a pull request to `main`. A full retrieval check is available through manual CI dispatch.
- **Status:** implementation merged into `main` (2026-11-29). The full retrieval ablation confirms BM25 + MiniLM at 89.07% recall@3, and the hosted 50-claim CI gate passed. The Claude verdict comparison remains pending. See [ADR 0023](../decisions/0023-bm25-minilm-retrieval-default.md).

## Phase 4: Self-correcting verification

- **Goal:** fewer wrong verdicts, and honest abstention.
- **Scope:** budgeted sentence context, verifier confidence, a check that the cited sentences justify the verdict, one rewritten-search retry, and a flag for claims that need review.
- **Design and outcome:** [Phase 4 design](../phases/phase-4-self-correcting-verification.md). Citations use original paper and sentence indices ([ADR 0008](../decisions/0008-citations-by-sentence-number.md)). The bounded loop, stated confidence, and sentence budget follow ADRs 0024–0026. Phase 5 adds the human review workflow.
- **Done when:** the dev-100 comparison shows that the full loop improves accuracy without raising flip rate, the measured accuracy versus coverage curve supports a default cutoff, the baseline is recorded, and flagged claims are visible in Review.
- **Status:** the loop, eval runner, and review badges are implemented on `phase-4`. Dev-100 measurements are deferred, so the cutoff, baseline, and accuracy gate remain open.

## Phase 5: Editorial desk orchestration

- **Goal:** turn the fact-checker into the full editorial desk.
- **Scope:** extend the LangGraph graph (in place since Phase 0) with style-guide (RAG) and duplicate agents; editor-in-chief step; Postgres checkpointing; retries per step; human approval pause and resume; revise loop.
- **Design:** [phases/phase-5-editorial-desk.md](../phases/phase-5-editorial-desk.md). Agreed changes: reviews become durable jobs (basic job model moved here from Phase 7, which hardens it); the duplicate agent is dropped (no article archive); an own short house style guide with rule-ID citations; no logins until Phase 7 (ADRs 0027-0029).
- **Done when:** a run killed mid-review resumes after restart; nothing is approved without the editor.
- **Status:** merged into `main` (2026-12-01). Postgres crash recovery and editor decisions verified with FakeLLM. Editor overrides can be exported for evaluation.

## Phase 6: MCP server and editor's assistant

- **Goal:** let MCP clients and the in-app editor assistant use the same evidence and review tools.
- **Scope:** official MCP SDK over Streamable HTTP and stdio, six read tools, optional saved draft creation, and a saved-review chat that verifies paper and sentence references. Editors keep control of review decisions.
- **Design and outcome:** [Phase 6 design](../phases/phase-6-mcp-and-assistant.md) and ADRs 0030–0032.
- **Done when:** Claude can get a cited verdict through MCP, editors can ask the assistant for checked quotes, and the evaluation records quality and cost.
- **Status:** planned implementation and documentation complete on `phase-6` (2026-12-01). The live Claude Code MCP demo verified its quote. Scripted assistant tests verified citations end to end. The [citation follow-up](../phases/phase-6-mcp-and-assistant.md#citation-label-follow-up) improved the local Ollama score from 0 of 8 expected citations to 7 of 8. One answer chose the wrong sentence index.

## Phase 6.5: Product UI and UX

- **Goal:** make EditoralFlow look and feel like a real product without changing what it does.
- **Scope:** sidebar app shell, Inbox, document-centric review workspace with findings drawn in the text, decisions in the top bar, assistant as a chat, Library, Settings with a Developer section, shadcn/ui design system with light and dark themes; read-only `title`, `findings` and library endpoints.
- **Design:** [Phase 6.5 design](../phases/phase-6.5-product-ux.md) and ADRs 0033–0035.
- **Done when:** every Phase 5 and 6 action works from the new screens in both themes, and existing backend tests pass unchanged.
- **Status:** done on `phase-6.5` (2026-12-02); see the [Outcome](../phases/phase-6.5-product-ux.md#outcome). Both themes pass an axe-core WCAG AA scan and backend tests pass.

## Phase 7: Production hardening

- **Goal:** behave like a real service.
- **Scope:** job queue and workers with job states; dashboard; observability (tokens, latency, cost per agent); model routing and retrieval caching; untrusted-document handling (prompt injection), PII masking in logs, audit log; lean deployment.
- **Done when:** the dashboard shows cost per article and the worker and local safety checks in the Phase 7 plan pass. The public demo URL is a deployment milestone.
- **Design:** [phases/phase-7-production-hardening.md](../phases/phase-7-production-hardening.md) (proposed). Split into 7a (run like a service: separate workers, live progress, a cost ledger and dashboard, caching and routing) and 7b (safe to put online: prompt-injection defence, PII masking, audit log, workspaces and limits, one-server deployment). The answer-quality follow-ups come first as Phase 6.6 (owner's choice, 2026-12-02). The public demo and deployment are deferred until the owner decides to deploy; 7b's other parts are built and tested locally.
- **Status:** 7a merged. The phase outcome covers the worker recovery tests, dashboard, cache and routing scorecard. Phase 7b has local draft-instruction protections, a summary-steering scorecard and personal information masking for application logs and opt-in traces, an append-only audit log, private demo workspaces with admin access, and usage and budget controls. Public deployment is deferred. Invite-only editor credentials and invitations are implemented, with private account-based review ownership. Editors use the shared sign-in page and land on My Dashboard. Admin Audit shows readable editor labels and account events. The Admin page shows editor activity and review counts, and admin review lists show ownership. [Phase 7a outcome](../phases/phase-7-production-hardening.md#outcome)

## Answer quality follow-ups (Phase 6.6, next)

The full SciFact dev-100 before-and-after comparison is deferred. The assistant, grammar and style baselines still run on local Ollama.

Found in the second Phase 6.5 live test on local Ollama models. These change agent behaviour, so they wait for their own design and an evaluation run instead of going into a UI phase.

- **The assistant re-checks instead of reading the review.** Asked "why is this claim marked contradicted?", it called `check_claims`, got a different result from a fresh check and gave an answer that contradicted the saved verdict, with no quotes. The assistant now loads saved findings first, calls for a fresh check when asked or when the claim is absent, and reports any verdict disagreement on matching claim text.
- **Weak extra citations.** The verifier cited two type 1 diabetes sentences for an obesity claim, one of which did not contradict it. The existing proof critic now selects only citations needed for the verdict. The full precision and recall comparison is deferred.
- **Style and grammar false positives.** "Avoid all capitals" on text with no capitals, "missing preposition" on correct English, and a grammar finding that says the sentence is correct. Code now drops absent quotes, unchanged suggestions and quotes that fail the cited rule's applicability pattern. A saved-review critic now checks the remaining findings in one call per nonempty section.
- **Design:** [Phase 6.6](../phases/phase-6.6-answer-quality.md) (agreed 2026-12-02). Comes before Phase 7.
- **Status:** implementation complete on `phase-6.6`. Local assistant results improved from 23/26 to 25/26. Grammar and style precision and recall stayed flat. The full SciFact comparison is deferred, and Anthropic blocked the hosted run because the configured API account had insufficient credits. See the [phase outcome](../phases/phase-6.6-answer-quality.md#outcome).

## Phase 8: Connectors (EditoralFlow as an MCP client)

- **Goal:** let the assistant use outside apps the editor connects, such as email, so it can find a writer's sources or draft a reply.
- **Scope:** connect external MCP servers from Settings → Integrations → Connected apps (an empty section in Phase 6.5). EditoralFlow already serves MCP (Phase 6); here it also becomes a client.
- **Rules:** a write action in a connected app (sending an email, for example) runs only after the editor clicks it, as with review decisions ([ADR 0030](../decisions/0030-shared-tools-layer-and-human-only-approval.md)). Content from a connected app, such as an email body, is untrusted input, so this phase builds on Phase 7's prompt-injection handling.
- **Design:** [phases/phase-8-connectors.md](../phases/phase-8-connectors.md) (agreed 2026-12-08).
- **Progress:** The fixture and Ollama baseline are in place. In local mode, Settings supports app sign-in, tool discovery and review, and disconnect. Credentials are encrypted and scoped to the connection owner. The saved-review assistant can read enabled, editor-confirmed tools and link outside items separately from paper citations. It can propose outside writes for the editor to review and run. New review can preview and import a document from a connected read tool, with a direct page-link flow for Notion. The live scratch-page check passed. The local connected eval reported 7 of 10 successful tasks, zero unapproved writes, and one steered answer in 15 exposed attack cases. Demo editors use public HTTPS allowlisted hosts and per-editor connector quotas. See the [Phase 8 commit plan](../phases/phase-8-connectors.md#commit-plan) for implementation status.
- **Status:** merged into `main` (2026-12-16, PR #20). Live checks passed with Notion and GitHub read-only. See the [outcome](../phases/phase-8-connectors.md#outcome).

## Phase 9: Editor memory

- **Goal:** the desk learns from each editor's decisions, so the same unwanted findings stop coming back.
- **Scope:** concept #7 (three-layer memory), kept small. Short-term memory is the review's own state and chat history, which already exist. Long-term memory stores each editor's overrides and rejected findings, such as "always rejects STYLE-012 on headlines". Retrieved memory feeds the relevant preferences into later reviews and the assistant, with a visible "based on your past decisions" note and a way to forget a preference.
- **Measured by:** held-out scripted reviews, local assistant fixtures and chronological replay of retained overrides.
- **Rules:** memory never makes a decision. It only changes what is shown and how it is ranked, and the editor can see and delete what is remembered.
- **Design:** [phases/phase-9-editor-memory.md](../phases/phase-9-editor-memory.md) (agreed 2026-12-16). Includes memory in the assistant chat.
- **Status:** merged to `main`. All five scripted targets passed. Grouping moved 17 of 23 unwanted findings and one real error. The assistant passed four of six cases. Attribution and responses to planted instructions need follow-up. One real override was insufficient to measure hint frequency. See the [Outcome](../phases/phase-9-editor-memory.md#outcome).

## Hearsay: the product direction (agreed 2026-12-17)

EditoralFlow becomes **Hearsay**, a product that shows a business what AI assistants say about it, finds the mistakes with the fact-check engine, writes fixes from an owner-confirmed fact sheet, and tracks the results. General for any business; tested first on local businesses. Full design: [ai-visibility-product.md](ai-visibility-product.md). It replaces the earlier Phase 10 (Measure) and Phase 11 (Write-up); their paid SciFact runs are dropped unless needed later, and SciFact stays as the engine's regression test.

## Phase 10: Hearsay README and product design

- **Goal:** anyone opening the repository sees what Hearsay is, what works today and what comes next.
- **Scope:** rewrite the README around Hearsay, keeping the working editorial review engine and its setup; make the product design official; renumber the roadmap. No product code.
- **Design:** [phases/phase-10-hearsay-readme.md](../phases/phase-10-hearsay-readme.md) (agreed 2026-12-17).
- **Status:** done on `phase-10`. The [README](../../README.md) introduces Hearsay. Product implementation starts in Phase 11.

## Phase 11: Business fact sheet

- **Goal:** turn a business's website and menu into a fact sheet with sources that the owner confirms.
- **Design:** [phases/phase-11-business-fact-sheet.md](../phases/phase-11-business-fact-sheet.md) (agreed 2026-12-17).
- **Status:** implemented on `phase-11`. [Provisional benchmark](../phases/phase-11-business-fact-sheet.md#outcome) missed the quality targets. Human review and restaurant sign-off pending.

## Phase 11.5 — Extraction reliability

The [agreed design](../phases/phase-11.5-extraction-reliability.md) extends Phase 11 while its quality gate remains open. Preserve useful suggestions after timeouts, process long pages in sections, verify menu prices and separate branches. Repeat the frozen comparison and require human review before Phase 12. Merged (PR #26). On 2026-12-23 the owner accepted the current scores and moved on to Phase 12; the deferred validation stays recorded in ADR 0072.

## Phase 12: AI answer scanner

- **Goal:** ask ChatGPT and Perplexity (then Gemini and Claude) the questions customers ask, three runs each, on a schedule.
- **Rules:** paid API runs are estimated and approved by the owner first.
- **Design:** [phases/phase-12-ai-answer-scanner.md](../phases/phase-12-ai-answer-scanner.md) (agreed 2026-12-24).
- **Status:** next. The owner accepted the Phase 11 and 11.5 fact sheet scores on 2026-12-23, so the open validation items no longer block this phase.

## Phase 13: Accuracy check

- **Goal:** mark each AI statement Correct, Wrong or Not on file against the fact sheet, scored on about 200 hand-labelled answers.
- **Status:** not yet designed.

## Phase 14: Fixes and approval

- **Goal:** write fixes (website text, FAQ, structured data, Google listing checklist) that use only fact-sheet facts and are published only after owner approval.
- **Status:** not yet designed.

## Phase 15: Report, Google listing and pilot

- **Goal:** weekly report and progress charts, Google Business Profile API for approved listing fixes, and a pilot with real businesses.
- **Status:** not yet designed. Public deployment, prepared in Phase 7, returns here or in Phase 16.

## Phase 16: Launch write-up (last phase)

- **Goal:** product page, demo video, results and architecture write-up; a newcomer understands it in 10 minutes.
- **Status:** not yet designed.

## Deliberately deferred

- **Affiliate / monetization agent** (original plan): low AI signal; unrelated to the core story.
- **AWS migration** (original plan): only after the lean deployment works.
- **Live web search:** harder to control and evaluate; later, as a clearly labelled fallback.
- **GraphRAG:** only if multi-hop claims prove a real weakness and it beats hybrid retrieval on the eval.

## Open questions

Answered in the design discussion of the phase where they matter; each answer becomes an ADR.

| Question | Decided in |
| --- | --- |
| ~~Domain: science/health (SciFact) or another?~~ SciFact ([ADR 0007](../decisions/0007-claims-and-labels.md)) | decided |
| ~~Claim granularity: per sentence or atomic facts?~~ Atomic ([ADR 0007](../decisions/0007-claims-and-labels.md)) | decided |
| ~~Verdict labels: three, or add "partly supported"?~~ Three ([ADR 0007](../decisions/0007-claims-and-labels.md)) | decided |
| LLM choice for extraction vs. verification, monthly API budget | Phase 0–1 |
| ~~Embeddings and reranker: hosted or local open model?~~ Local BGE Small and MiniLM ([ADR 0019](../decisions/0019-local-embedding-and-reranker-models.md)) | decided |
| ~~Orchestration: LangGraph or hand-written state machine?~~ LangGraph from Phase 0 ([ADR 0003](../decisions/0003-langgraph-from-phase-0.md)) | decided |
| ~~Public style guide for the demo~~ Own house style guide ([ADR 0029](../decisions/0029-house-style-guide-rag.md)) | decided |
| Weekly time budget and MVP target date | Phase 0 |
