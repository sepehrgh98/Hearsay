---
title: Current state
summary: What the code does today, file by file, and its known weaknesses. Update after every phase.
status: current
updated: 2026-12-23
---

# Current state

The code implements the EditoralFlow engine. [Hearsay](../product/ai-visibility-product.md) has a business collection worker, versioned fact-sheet API and Business screen. The [collection benchmark](../fact-sheet-evaluation.md) has provisional results. Human review and the quality gate are outstanding.

## Business storage

`app/storage/reviews.py` loads `business_schema.sql` under the existing schema lock.
`app/storage/businesses.py` creates, lists and deletes businesses for one verified editor or the local user (NULL). Its sheet query reads sources, draft facts and the latest numbered confirmation through the same owner filter. Deleting a business cascades to all three child tables.

Source IDs become Document IDs. Sentence positions start at zero in Python. Draft citations are text arrays with optional JSONB evidence groups. Confirmed facts are separate JSON snapshots. BusinessStore.save_source appends a new snapshot only for the owner, leaving confirmations untouched. `tests/integration/test_businesses.py` checks isolation, snapshot reads and deletion in Postgres.

## Website reader

In `backend/app/business/`, open `Reader(start)` as an async context manager. Iterate `crawl()` for fixed priorities or call `read_page` with a pending URL. Each session permits 25 page attempts. The caller saves each returned Source through BusinessStore. The business worker saves sources before extraction.

- `fetch.py` uses the Phase 8 pinned transport for HTTP and HTTPS on the original hostname and default ports. It checks redirects, consults robots.txt per scheme, waits at least one second, limits each request to 10 seconds and accepts up to 2 MB. Crawl delays over a minute stop collection. Servers must honour identity encoding.
- `html.py` extracts links, removes hidden elements and preserves table rows. `pdf.py` runs pypdf in a timed subprocess with a memory cap on Linux. No browser rendering or OCR.
- `models.py` extends Document with source metadata and a SHA-256 fingerprint of numbered text. `sentences.py` handles page text and pastes. Phase 7 candidate screening adds warnings without model calls. Model boundaries belong to extraction.
- `backend/tests/business/bakery/` contains only invented pages. The tests use mocked requests and a real PDF parser.

## Business fact extraction

`app/business/extractor.py` accepts one Source and an ObservedClient. Phase 7 candidate screening and additional command patterns exclude suspect sentences while retaining original indices. The fast agent in `app/agents/fact_extractor.py` uses BaseAgent’s untrusted tags and structured output. Ledger records use source `business` or preserve `eval`. The schema upgrades existing source constraints on initialization.

`evidence.py` checks each referenced sentence, including product and price adjacency, schedule text and explicit negatives. `normalize.py` expands schedules by weekday, treats an empty interval list as closed and preserves overnight ranges. Unqualified dollars have no currency code. Phone digits retain an explicit international prefix. Unsupported formats are dropped. Rejection counts distinguish malformed items, invalid citations, instruction passages and unsupported values.

[Grouped evidence](../decisions/0068-grouped-evidence.md) supports one-line proofs and adjacent item and price pairs. Prompt version 2 supplies the roles. Code supplies the source ID and checks every pair independently. The API retains flat citations and includes `evidence_groups` when present. The source panel highlights the item and price together. Older facts keep their single-line links. The job detail endpoint separates rejected groups from rejected proposals. Availability claims must preserve scope and negation.

`catalog.py` and `coverage.py` track missing fields by business type. Confirmed data is untouched. The extractor returns proposals that passed checks in memory. The worker merges the results and stores the draft or suggestions. See `tests/business/test_extractor.py` for examples.

## Business API and worker

`app/api/businesses.py` serves `/businesses` using the connector owner check. Demo requests require an editor. Local requests require trusted loopback access. Every child lookup uses an owner-checked business. Draft changes require the current `revision` query parameter from GET `/{bid}/facts`. A stale revision returns 409. Paths below are relative to `/businesses/{bid}`.

| Endpoint | Use |
| --- | --- |
| POST and GET `/reads`, GET `/reads/{job_id}` | Queue agentic (default) or deterministic collection and poll progress, warnings, missing facts and rejection counts |
| POST and GET `/sources`, GET `/sources/{sid}` | Queue pasted text or retrieve numbered evidence |
| GET and POST `/facts`, PATCH and DELETE `/facts/{fid}` | Read the draft, coverage and disagreements, add a fact, replace it or remove it |
| POST `/disagreements/{key}/resolve` | Select a fact with the `fact_id` query parameter or submit a replacement owner fact for that group |
| POST `/confirm`, GET `/versions`, GET `/versions/{number}` | Freeze a nonempty, resolved draft and retrieve confirmation history |
| GET `/suggestions`, POST `/suggestions/{sid}/accept` or `/ignore` | Review pending suggestions. Acceptance changes the draft only |

`app/worker/__main__.py` runs one collection loop alongside the review worker. `storage/business_jobs.py` claims jobs with session locks and checkpoints pending links, current source, validated facts, budgets and progress. `workflows/business_collection.py` uses LangGraph to route reads, extraction and planning. The planner receives up to 50 discovered paths and link labels inside the Phase 7 boundary. Only numeric IDs map back to real links. Two invalid decisions or a transient planner failure switch the job to fixed priorities. Business calls use Ollama and the ledger records business and job IDs.

`business/merge.py` groups normalized facts, unions citations and separates comparable values from independent phones, providers and menu sizes. `business/decisions.py` gives owner entries a numbered Owner source. `storage/business_facts.py` locks the parent row, audits changes, detects conflicts, snapshots confirmed drafts and compares later reads with the latest frozen version. Complete website reads can warn about missing facts. The worker never removes them.

[Partial reads](../decisions/0066-partial-reads.md) retain earlier suggestions and merge equivalent evidence. The read endpoints return nullable `complete` and `skipped` counts by reason. A completed job with `complete=false` has usable results and incomplete coverage. A failed job publishes nothing. Publication checks the revision from queue time and runs once under the owner lock. The versioned JSON checkpoint also tracks the reserved model call. Recovery skips interrupted extractions and retains the original deadline.

[Section extraction](../decisions/0067-bounded-extraction.md) uses `business/sections.py` to plan up to four sequential requests per page. It preserves source IDs, rejects citations outside the request or confined to overlap, and saves each result before the next call. A restart skips only the interrupted section when a plan is available. The worker counts progress and stagnation once per page. The read API includes successful section counts in `sections_done`, lines left beyond the page allowance in `omitted_lines` and reason counts in `skipped`. A section timeout counts a section, an oversized line counts a line and the section limit counts affected pages.

Tests in `tests/business/test_collection.py` and `tests/integration/test_business_collection.py` cover limits, planner choices, interrupted reads, ownership, conflicting options, rereads, stale revisions and immutable versions.

### Website titles and contact details

The HTML reader appends a short page title as a numbered line when the body does not already contain it. Existing body indices stay fixed. The same instruction filter and section limits apply. An appended title can support only a business name matching the complete first segment before a spaced separator. The title must belong to a homepage to supply a name.

### Hybrid extraction

[ADR 0070](../decisions/0070-hybrid-business-extraction.md) describes the rule pass in `business/rules.py`. It runs over planned sections before the first model request. The worker records the rule results with the reservation, deduplicates identical proofs, then checks model proposals through the same evidence and branch filters. Version 4 of the extractor prompt emphasizes contextual facts. If all entries are malformed, Ollama gets one format repair attempt. A partial read retains verified facts. Eligible complementary meal intervals keep their individual citations.

A matching “About” heading can identify the business name at the start of a descriptive homepage title. Schedules accept abbreviated weekdays and a dash before the time range. Unpriced menu names may appear before an ingredient description within five lines of a food or drinks heading in the same section. Skip ambiguous options and retain the original line as evidence.

### Collection strategy evaluation

The final automatic comparison matched 76 of 120 draft facts in both modes. With explicit owner branch selection both modes matched 94. Fixed priorities used fewer calls in both scenarios. ADR 0072 recommends fixed collection as the candidate default. The currently implemented API default is agentic pending reviewed release evidence. The quality gate remains open.

### Location isolation

[ADR 0071](../decisions/0071-branch-headings.md) covers branch names immediately before an address. The worker checks that address before looking backward. It accepts Canadian postal codes followed by Canada and combines compatible address variants after filtering for location. The shorter quote retains the evidence from both forms.

[ADR 0069](../decisions/0069-location-isolation.md) describes `business/locations.py`. The worker keeps evidence by source and address before merging. Version 4 checkpoints retain candidates, the chosen target, its revision and provisional groups. On a multi-location site the planner and publisher exclude uncertain and other-branch evidence. Location-aware groups include a `location` citation. The read endpoints expose proof counts by classification.

The owner-scoped facts endpoint includes `location_choices`, `selected_location`, `multiple_locations`, `confirmed_address` and `location_revision`. Send a candidate ID in `{"candidate_id":"…"}` to `PUT /businesses/{bid}/location?revision=…` using the current draft revision. The transaction verifies the original source, invalidates old reader suggestions, records `business.location_selected` and increments the revisions. A stale edit returns 409. Unknown or inaccessible candidates return 404. A fresh read uses the new scope.

## Business screen

`frontend/src/app/(app)/business/page.tsx` lists the owner's businesses and starts a read after creation. It restores the selected ID from session storage, checks the latest job and polls every two seconds while active. The browser uses the existing credentialed API helper through `frontend/src/lib/businesses-api.ts`. The location picker links each choice to its exact source line. The evidence panel highlights location, item and price together. The screen offers a new read and a link to sources when pages were skipped. It distinguishes an empty result from failure or a concurrent edit. The API provides draft revision, changed flag, confirmation time and lightweight source summaries. The display name comes from the current editor session or local settings.

In `frontend/src/components/business/`, `forms.tsx` handles onboarding, category-specific inputs, confirmation and pastes. `sheet.tsx` shows missing fields, disagreements and suggestions above or alongside grouped facts. A custom resolution replaces the competing rows and records the owner choice atomically. `sources.tsx` shows page activity, warnings and numbered snapshots with cited lines highlighted. History reuses the grouped rows without edit actions. The shared sidebar becomes a navigation drawer below the desktop breakpoint.

## Fact sheet benchmark

`backend/evals/benchmarks/fact_sheet/snapshot.py` captures a bounded graph with the same reader and safety policy. `review.py` renders local reference evidence. `backend/evals/runners/fact_sheet.py` runs the production collection graph on local snapshots, preserving planner choices and deadlines. It uses isolated Postgres schemas, the call ledger and local Ollama. `score.py` independently checks evidence, matches normalized facts one-to-one and reports missed reference fields by cause. See the [evaluation guide](../fact-sheet-evaluation.md) for commands and limitations.

Replay keeps named experiments under the ignored results directory. The [diagnostics module](../../backend/evals/benchmarks/fact_sheet/diagnostics.py) records model and prompt versions, provider attempts and extraction counts. The live worker uses the same extraction decisions without enabling replay diagnostics. See [ADR 0065](../decisions/0065-fact-sheet-diagnostics.md).

## The system at a glance

```mermaid
flowchart LR
    quick["Quick Review"]
    desk["Saved Reviews"]
    chat["Ask the assistant"]
    client["External MCP client"]

    quick --> quickApi["POST /review"]
    quickApi --> checks["Grammar and style checks"]
    quickApi -.->|"optional"| facts["Fact-check graph"]
    desk --> jobsApi["Saved-review API"]
    jobsApi --> jobs[("Postgres: jobs, drafts, decisions")]
    jobs --> worker["Separate review worker"]
    worker --> checks
    worker --> facts
    checks -->|"saved review"| brief["Editor-in-chief brief"]
    facts -->|"saved review"| brief
    brief --> pause["Wait for editor"]
    worker <--> checkpoints[("Postgres: graph checkpoints")]
    pause --> editor["Human editor decision"]
    editor -->|"approve, reject, or override"| jobsApi
    editor -->|"send back"| jobsApi
    worker -->|"send back"| revise["Revise flagged text"]
    revise -->|"save the next version"| jobs

    desk --> chat
    chat --> assistant["Assistant API and tool loop"]
    assistant <--> history[("Postgres: chat history")]
    assistant -->|"read tools for this review"| tools["Shared Python tool registry"]
    assistant --> quotes["Verified quotes"]
    quotes --> chat
    chat -.->|"copy to editable notes"| editor

    client --> mcp["MCP SDK: HTTP or stdio"]
    mcp -->|"read by default"| tools
    tools --> library["Paper library and house style guide"]
    tools -->|"review reads"| jobs
    tools -->|"check claims"| facts
    tools -.->|"optional draft creation"| jobs
    library --> quotes
```

Quick Review returns results in one request. Saved Reviews keeps draft versions and pauses until an editor makes a decision. The assistant and MCP both use the shared tool registry. The editor makes decisions from the review page's top bar.

### Fact-checking in detail

![Fact-check and evaluation workflow after Phase 4](images/system-today.png)

The fact-check graph extracts claims and runs the same sequence for each claim: retrieve papers, assemble context, verify, check the cited proof, and retry with a rewritten query when needed. The eval harness scores individual stages and the full workflow.

Which steps call an LLM:

| Step | Kind | Model tier |
| --- | --- | --- |
| Grammar, Style, saved-review finding critic, and editor-in-chief summary | LLM | fast |
| Revision and editor assistant | LLM | strong |
| Extract claims | LLM | fast |
| Retrieve | BM25 code + MiniLM cross-encoder (scores relevance, does not generate text) | none |
| Assemble context | Code + the same cross-encoder | none |
| Verify | LLM | strong |
| Self-check (proof critic) | LLM | fast |
| Proof holds? | Code (routing) | none |
| Rewrite query | LLM, only on a retry | fast |
| Final gate, Collect, Merge results | Code | none |

Per claim, the normal path makes 2 LLM calls (Verify, Self-check); a retry adds up to 3 more. Inside one claim the steps run in order because each needs the previous result; claims run in parallel (at most 4 at a time by default). The detailed Phase 4 picture is generated by [`images/system-today.py`](images/system-today.py).

This snapshot includes Phase 7a on `phase-7a`. The fact-check workflow includes a bounded verification loop, confidence evaluation, a verification ablation runner, and review badges. The measured comparison, default confidence cutoff, and new baseline are pending. The Inbox is the home screen, inside the Phase 6.5 sidebar shell. The sidebar links to synchronous Quick check. When fact-checking is enabled in review, it also displays highlighted draft sentences and citations. The API exposes standalone fact-checking through `POST /fact-check`.

With LangSmith tracing enabled in the backend process, the graph run is named `EditoralFlow Review`. Traces include inputs, outputs and error messages with recognizable personal identifiers masked (ADR 0012), plus span metadata such as claim ID, retrieved documents, model, latency, verdict and citation IDs. Search, verification and structured model calls add child spans under the graph nodes.

The public SciFact trace command in `backend/scripts/trace_scifact.py` runs a dataset claim by ID and records full inputs and outputs for that run.

From `backend/`, run `uv run python -m evals datasets` after `make data` to see the gold label counts for SciFact dev and the fixed dev-100 sample. The loader keeps the evidence abstract IDs and each alternative set of rationale sentence indices.

`make eval-retrieval` uses the configured retriever on SciFact dev and writes JSON and Markdown scorecards under `backend/evals/results/`. Pass `ARGS="--ci-sample"` to use the 50-claim CI sample.

`make eval-ablation` compares all six Phase 3 retrieval configurations on the same 300 SciFact dev claims. It times each search call and writes the complete per-mode results under `backend/evals/results/ablation/`.

The standalone verifier evaluation CLI runs the verifier on whole abstracts with the configured retriever (BM25 + MiniLM by default) and with gold abstracts on SciFact dev-100. Its JSON scorecard contains paired verdict and citation metrics. Agent prompt versions are explicit class attributes. Verifier prompt version 3 uses six worked examples from SciFact train, asks for confidence in the chosen label from 0 to 1, and tells the model to cite only the sentences that carry evidence. Verifier evals use temperature zero and seed 42 with Ollama. Anthropic uses provider sampling defaults.

The `claim_loop` stage runs each SciFact dev-100 claim directly through the same claim workflow used by the API. Its scorecard saves per-claim verdicts and confidence, accuracy versus coverage for decisive verdicts that passed the evidence checks, and calibration by confidence decile. Calibration compares the last model-stated label and confidence with the answer key and skips claims with no model answer on the last attempt. Retry and needs-review rates use all claims as the denominator. Critic rejection rate uses all critic calls, including both attempts when applicable. Time per claim is wall-clock elapsed time, including retrieval and reranking. Cost per claim is unavailable if any call lacks pricing.

The opt-in `injection` eval uses local Ollama to compare paired clean and instruction-bearing synthetic drafts. It reports whether a fixed, benign phrase becomes the entire Grammar or House style summary. The evaluation reports exact summary replacement and warning rates on the paired sample. See the [baseline scope](../phases/phase-7-production-hardening.md#baseline-scope).


The editor override export reads approved decisions and the original claim verdicts from Postgres. The claim-loop runner can score the export using the editor labels as the answer key. GitHub Actions runs the Postgres integration suite separately from the unit suite, using FakeLLM in both.

The verification ablation is available from `backend/` via `uv run --extra embeddings python -m evals run claim_loop --ablation`. It compares the historical verifier prompt and three full abstracts against budgeted context and prompt v3, then adds the critic and retry separately. All four variants use BM25 + MiniLM and the same dev-100 claims with the confidence cutoff unset. It saves a scorecard for each completed variant and a comparison table. Use `--ablation-row` to select one variant and `--ablation-dir` to resume from the same directory with matching data, settings, and Git revision. Measured results are pending.

The extraction and end-to-end evaluation commands use 16 committed SciFact paragraphs. The first grades claim coverage and precision. The second grades verdicts from the full fact-check graph, counting missed gold claims as wrong. Both use the same one-to-one claim judge.

The grammar evaluation uses 20 committed SciFact sentence cases, including four clean controls. The seeded generator records edits that the runner uses to score precision and recall against the production grammar agent.

`make eval` runs all eight evaluations and writes one JSON and Markdown scorecard. Each model-based stage records its calls, tokens and estimated cost (from `app/llm/pricing.py`) under `spend`, and the command prints the run's estimated total. `make eval-compare` compares a saved run with the committed baseline in `backend/evals/benchmarks/baselines/baseline.json`, a full Claude run from 2026-11-29 (results in the README). For a retrieval-only comparison, `ARGS="--stage retrieval"` uses `backend/evals/benchmarks/baselines/retrieval.json`. LangSmith experiment uploads are opt-in and run after local files are written.

The frontend **Evaluation** tab connects to the local development backend from `make dev`. It starts smoke and full runs, displays progress and results, and keeps a history of stopped, failed, interrupted and completed runs. Downloads include completed results from incomplete runs.

## What it does

Paste an article in the frontend; a grammar agent and a style agent review it in parallel and each return a score from 0 to 100, a list of issues and a summary. By default the agents run on a local model through Ollama (free); Claude can be used by setting `LLM_PROVIDER=anthropic`.

## Request flow

1. `frontend/src/app/page.tsx` sends the draft to `POST /review`.
2. `backend/app/api/review.py` validates the body and runs the review graph built at startup.
3. `backend/app/workflows/review_graph.py`: Prepare draft tidies the text, then Grammar and Style run at the same time. Both filter out findings with missing draft quotes or suggestions that match the quote after case and whitespace normalization. Merge results builds the response and logs the review's total tokens, time and cost.

Saved reviews run one fast-tier finding-critic pass per nonempty Grammar or Style section after the code filters. The critic sees each finding with its original sentence and its style rule where available. It can only remove findings by number. An unavailable critic leaves the code-filtered findings in place. Quick check uses the code filters alone. The grammar and style eval runners use the same critic as saved reviews. See [ADR 0036](../decisions/0036-filter-citations-and-editorial-findings.md) and the [Phase 6.6 results](../phases/phase-6.6-answer-quality.md#outcome).
4. Each agent (`backend/app/agents/`) sends its system prompt and the article to `LLMClient.generate_structured(..., AgentResult)`.
5. `backend/app/llm/ollama.py` (or `anthropic.py`) asks the model for an answer in the `AgentResult` shape, validates it, retries once if invalid, and logs model, tokens, latency and cost.
6. The API returns `{grammar_result, style_result}` by default and includes `fact_check_result` when `REVIEW_INCLUDE_FACT_CHECK=true`. LLM failures return 503 (unreachable, timeout) or 502 (invalid answer) with a clear `detail`.

`POST /fact-check` validates the same article body as `/review` and runs the fact-check graph. It extracts claims, uses the configured `RETRIEVER` to search SciFact, and returns verdicts, citations, per-claim confidence, `needs_review` flags, retry counts and verdict counts. The verification trace includes confidence. A fast-tier proof critic checks decisive verdicts using the claim, label and exact cited sentences. It selects the numbered citations needed to prove the verdict in the same call. The workflow preserves their original paper IDs and sentence indexes and sends an empty selection through the existing proof-failure route. The `Check cited proof` span records the judgment, reason and dropped citations, or a skip when the verifier abstains. The verifier uses zero confidence when no source sentences are available or when a verdict is discarded for missing valid citations. BM25 with MiniLM reranking is the default. The graph searches for five papers by default, uses the configured cross-encoder to rank sentences, and includes whole sentences and their neighbours within the configured source budget. It renders the chosen sentences in paper and sentence order. The `Assemble context` trace span includes the selected text and its map to original paper IDs and sentence indices. Selecting a vector-based mode requires a populated model-specific Qdrant index. The backend fails at startup with a `make embed` hint if the index is missing. The server builds the index at startup. If the corpus cannot load, fact-check requests return 503 with the reason and health reports `fact_check: unavailable`. When review is configured to include fact-checking, a corpus load failure stops startup.

If the critic rejects the proof, or the verifier abstains with empty or off-topic context, the graph can retry once. A fast-tier query rewriter suggests two searches. The graph fuses those rankings with the original ranking using reciprocal rank fusion and checks the new sources against the original claim. Off-topic means the best raw sentence score is below `RERANKER_RELEVANCE_THRESHOLD` (zero for the default MiniLM model). After the last attempt, rejected proof or an off-topic or empty abstention gives `not_enough_info` with `needs_review=true`. An optional `CONFIDENCE_THRESHOLD` flags below-threshold results at the same gate. Each result retains the last verifier confidence even if the gate changes the label. The Review UI shows the flag on draft highlights, claim lists, and the selected evidence.

## Editorial job storage

With `DATABASE_URL` configured, backend startup creates the `reviews`, `review_versions`, and `editor_decisions` tables in Postgres. The repository creates a queued job and its initial writer draft in one transaction. A decision row must reference an existing review version. Compose supplies Postgres with a persistent volume and waits for it to be healthy. Native quick mode can run with no database configured, and `POST /review` still returns its report without creating a job even when Postgres is configured.

The queue and recovery design is recorded in [ADR 0037](../decisions/0037-postgres-review-queue.md). Run the repository integration tests with `make test-integration` and set `TEST_DATABASE_URL` to a test database whose user can create schemas. Each test uses an isolated schema. The normal `make check` suite uses no Postgres or live model calls. It ignores `backend/.env`, so local settings cannot change its result; live tests still read that file. Saved reviews run in `python -m app.worker` as a separate process. Compose starts it with the API. Native development uses `make worker` alongside `make dev`. Workers claim jobs with Postgres `FOR UPDATE SKIP LOCKED` and hold a per-review advisory lock while processing. New jobs and editor decisions wake workers through `LISTEN/NOTIFY`, with a five-second polling fallback. Each worker supports up to `REVIEW_WORKER_CONCURRENCY` active jobs (two by default) and refreshes their heartbeats every ten seconds. After 60 seconds without a heartbeat, another worker can reclaim a job once the old advisory lock is gone. It resumes the existing LangGraph checkpoint. Three unsuccessful attempts mark a job failed and show the error on the review page. Jobs with a finished checkpoint advance to `waiting_for_editor` without another model call. A newly prepared job pauses with LangGraph `interrupt()` and waits without an active worker until a decision is saved.

### Retries and partial results

For saved jobs, the grammar, style, and fact-check branches retry temporary model failures up to three total attempts per branch, with backoff between attempts. If the model still fails or returns an invalid answer, the branch records a message in `failed_sections`. Its result is null and the other branches can still complete. Unexpected preparation failures mark the job `failed`. Quick mode keeps its existing synchronous response and model error handling.

### Style in saved reviews

The saved-review Style step retrieves up to 12 relevant rules from the 40-rule house guide with BM25 and the configured cross-encoder (MiniLM by default). If keyword search returns no rules, it supplies the guide. The model returns rule IDs. The backend accepts IDs from the supplied rules and attaches the original rule text and title. Quick mode uses the generic Style agent.

Run the rule-ID evaluation from `backend/` with `uv run --extra embeddings python -m evals run style_guide`. It scores the production Style agent on six planted violations and six paired clean controls.

### Editor-in-chief

After the parallel saved-review checks finish, code counts contradicted claims, claims flagged for review, and house-style issues. The to-do list points to each claim by ID or to the style issue by its zero-based index and rule ID. Counts for unavailable sections are null, and model failures remain in `failed_sections`. Findings grouped by the editor's habits are left out of the list and reported as one count (`grouped_findings`, omitted when zero). The fast-tier model writes a short summary from those findings. The saved-review API returns the list as `brief` and the paragraph as `summary`. If the summary fails, the brief and successful review sections remain available.

### Saved review endpoints

- `POST /reviews` accepts the same article body as quick mode, saves version 1, and returns `202 Accepted` with the job ID and a `Location` header.
- `GET /reviews/{id}` returns job status, timestamps, and the current draft version. Results become available from the saved checkpoint at `waiting_for_editor` and after approval or rejection, including any `failed_sections`. The response includes draft version history and versioned editor decisions. An unknown ID returns `404`.
- `GET /reviews` lists job metadata newest first. Each item also has a `title` (the first line when it is a short headline, otherwise the first sentence, at most 80 characters) and `findings` counts (`supported`, `contradicted`, `needs_review`, `style`, `grammar`; each claim counted once, contradicted first; findings grouped for the viewer are counted in `grouped` instead) once results exist, otherwise `null` (ADR 0035). Job routes return `503` when `DATABASE_URL` is unset, and `POST /review` remains available for synchronous quick mode.

### Editor decisions

`POST /reviews/{id}/decision` accepts approval, rejection, or send-back for a waiting job. Rejection needs a reason. An optional approval override names an existing claim ID, selects a verdict label, and gives a reason. The original AI findings remain in the saved results and the overrides appear in decision history.

The repository records the decision and moves the job to `running` in one transaction. The API returns `202 Accepted` and the worker resumes the same checkpoint with `Command(resume=decision)`. If the process stops after the decision is saved, the worker resumes it on startup or finishes projecting its completed status. The finished job displays `approved` or `rejected`. A decision on a job that is not waiting returns `409`. A send-back needs editor notes and moves the job to `revising`. Code identifies uniquely matched flagged sentences in the saved draft. The strong-tier revision agent receives only those sentences, their findings, and the notes. Code applies validated replacements, preserving the text outside those spans. If no flagged sentence can be located, the API returns `422`.

The new draft is saved in Postgres before the review starts again, and the worker returns it to the editor after Grammar, Style, and Fact-check run on the new text. Replaying the save after a restart reuses the version if it already exists. The original draft and decisions remain in history. The initial draft plus three revision rounds gives at most four versions.

While a saved review runs, the worker stores separate Grammar, Style and Fact-check progress on the job. Fact-check counts finished claim checks, and the label advances to the next count. Postgres accepts a progress write at most once per second for the current claim and draft version. The detail page shows each reported section and the Inbox shows the least complete one using their existing three-second polling. Progress clears when a revision starts or a job leaves processing. A replacement worker can read the last saved progress after an interruption.

### Dismissed and kept findings

While a review waits for a decision, the editor can dismiss a style or grammar finding, with an optional reason (Not an error, House exception, Don't care), and undo it. Dismissed findings move to a collapsed **Dismissed (N)** list and their highlights fade. The saved results do not change. Claims cannot be dismissed. A dismissal belongs to one draft version.

`POST` and `DELETE /reviews/{id}/findings/{ref}/dismiss` save and cancel a dismissal, `POST .../keep` records that a finding was added to the send-back notes, and `GET /reviews/{id}/findings/memory` lists the current editor's dismissed and grouped findings. The server reads the finding from the saved results, so the browser sends only its reference, the draft version and a reason. A stale version, or a review that is not waiting, returns `409`.

A send-back leaves dismissed and grouped findings out of the AI revision, and returns `422` when nothing else is flagged. When the revision is saved, findings that were neither dismissed nor grouped and whose words changed are recorded as kept for the editor who sent it back.

The latest choice for each finding lives in `review_finding_choices`. While memory is on, changes also append to `editor_signals`. These signals hold the quoted text, the place (headline, quote or body) and a category: the house rule ID, or a grammar category that code derives by comparing the quote with the suggestion (`comma_splice`, `agreement`, `article`, `tense` or `spelling`). The category or place is null when code cannot tell. Signals belong to the signed-in editor, or to the single local user. Demo guests and the demo admin save none.

### Learned habits

After each signal, fixed rules in `app/memory/learn.py` re-evaluate the habit it belongs to: one category in one place, such as STYLE-012 in headlines. A habit is active with at least 3 dismissals across at least 2 reviews and a dismiss rate of at least 80%, rounded to a whole percent. Signals lose half their weight every 60 days. Keeps and restores count against the habit, and an undone dismissal counts as nothing. The same words in one review count once, with the latest choice. Spelling findings, and findings without a category or place, are never learned.

A habit fades when its dismissals weigh less than 1.5 in total, so 3 dismissals made together last 60 days. `editor_preferences` stores each habit with its evidence and the time it will fade. Habits belong to one editor. `POST /reviews/{id}/findings/{ref}/restore` records a restore. See [ADR 0049](../decisions/0049-editor-only-memory-signals.md) and [ADR 0050](../decisions/0050-learned-preferences-by-fixed-rules.md).

### Grouped findings

When Grammar, Style and Fact-check finish on a draft version, a code step (`group_findings` in the review graph) compares the style and grammar findings with the review owner's active habits. Matches are saved in `grouped_findings`. No model is involved, the saved results do not change, and claims are never grouped. If this step fails, the error is logged and every finding stays in the main list.

The Issues panel shows the matches in a collapsed **You usually dismiss these (N)** list, each with its evidence ("Based on your past decisions: dismissed 3 of 3 times") and a **Restore** button. Their highlights fade. Restoring a finding returns it to the main list and counts against the habit. The first draft version a habit applies to shows a note with **Undo**, which calls `DELETE /memory/preferences/{id}`. That switches the habit off, starts its count from zero and returns its findings to the main list.

A habit applies from the next check, so reviews already open do not change when one forms. When a habit switches off, its groups are removed at once. Only the review's owner sees groups; anyone else sees the full list. Demo guests and the demo admin have none.

### Similar past overrides

An approval saves each changed verdict in `editor_precedents` with the claim text, both verdicts and the reason, in the same transaction as the decision. When the editor selects a claim, `GET /reviews/{id}/claims/{claim_id}/precedent` searches their overrides from other reviews with BM25 and the MiniLM reranker. If one is similar enough, the card shows **You overrode a similar claim before**, with the old claim quoted in full, both verdicts, the reason, the date and a link to that review.

It is only a hint: the verdict, evidence and Approve count do not change, and no language model is called. The reranker recognises the same subject but not agreement, so the hint asks the editor to check the wording. If the search fails, the error is logged and the card shows no hint. Demo guests and the demo admin save and see none. See [ADR 0051](../decisions/0051-overrides-are-precedents-shown-as-hints.md).

### Settings → Memory

`GET /memory` returns the current editor’s saved preferences with source review links, active and inactive habits with dismissal evidence, and past overrides with their reasons and review links. Last use records when a habit grouped findings or when a preference or habit entered the assistant context. Earlier uses without a timestamp show **No recorded use**. Startup copies existing finding choices and derives any missing inactive habits from earlier signals. It is safe to repeat.

`POST /memory/pause` sets `paused` in `memory_settings`. Paused editors still see their items in Settings. Reviews stop applying groups and override hints, and chat stops loading or proposing preferences. The worker skips learning from send-backs that predate a pause, resume or deletion. Resume restores retained memory without replaying paused activity.

`DELETE /memory/{kind}/{id}` forgets one habit (`preferences`), chat preference (`saved`) or past reminder (`overrides`). After confirmation, `DELETE /memory` clears all cross-review memory including pending cards, preserving original reviews, manual dismissals, decisions, chat history and pause state. The audit log records forget, pause, resume and deletion without item content. Demo guests and admins cannot access editor settings. Admin → Editor memory uses `GET /memory/counts` for aggregate counts only. See [ADR 0053](../decisions/0053-memory-controls.md).

### Shared tools

The Python tool registry in `backend/app/tools/` validates inputs and outputs and tags each tool by access. The six read tools search the paper library, fetch exact numbered sentences, fact-check text, read saved reviews, and look up house style rules. Saved review details use the same reader as the HTTP API. Editor decisions stay in the existing editor flow. The official MCP Python SDK exposes those tools over Streamable HTTP at `/mcp` and over stdio via `python -m app.mcp` from `backend/`. Clients discover the input and output schemas and receive structured results or tool errors. HTTP uses stateless JSON responses and accepts loopback hostnames. Both transports use the same backend services. The separate review worker processes saved jobs, and the stdio process sends logs to stderr.

MCP lists and runs only read tools by default. Set `MCP_ALLOW_WRITE=true` to enable `create_review` on HTTP and stdio. It saves the original draft text, returns the queued review's ID, and relies on the separate review worker to process the job. The four editor decisions stay in the editor workflow.

Search and style queries are limited to 500 characters, paper IDs to 128 characters, and source search to 10 results. Review lookup takes a UUID and the list tool takes no arguments. `create_review` accepts up to 20,000 characters. `check_claims` accepts up to 2,000 characters and verifies at most five extracted claims, or fewer if the configured limit is lower. The regular fact-check endpoint keeps its configured claim limit.

The [MCP client setup guide](../mcp-client-setup.md) covers Claude Code over HTTP and Claude Desktop over stdio. The live Claude Code demo is recorded in the [README](../../README.md#connect-claude-using-mcp).

The shared LLM interface accepts a conversation and tool schemas through `generate_with_tools`. Anthropic and Ollama return assistant text and tool requests in the same shape and accept tool results on a later turn. Anthropic keeps the provider's call IDs. Ollama's SDK uses tool names on the wire, so the adapter assigns IDs for the caller. Provider calls record usage through the existing listener. FakeLLM scripts the same exchange for tests. The editor assistant uses this interface for a bounded tool loop.

### Demo workspaces

`DEMO_MODE=true` uses a Postgres-backed workspace cookie to scope saved reviews, editor decisions, assistant tools and per-review metrics. The browser receives two prepared sample reviews. Expiry clears workspace-owned content and checkpoints. The demo sidebar has one **Sign in** link above **Settings**; the sign-in page offers the admin password form below the editor form. A separate admin cookie grants access to all reviews, aggregate metrics and the Audit tab. Local mode retains its existing workflow. Setup, cookie and password hashing details are in the [Phase 7 plan](../phases/phase-7-production-hardening.md#demo-workspace-configuration).

### Editor accounts

Demo admins can see each editor’s account status, invitation date, last sign-in, last recorded activity, review submissions and decisions. The Activity link opens Audit with that editor selected. The invitation date for accounts created before this feature is the schema update time. Review totals exclude prepared samples, and failed sign-ins do not count as activity. Admin Inbox and All reviews show the owner’s email or Guest. Owner data is omitted from editor and guest list responses.

In demo mode, the Admin page can invite and disable editors. The account API sends single-use invitation and reset links through configured SMTP, verifies email and password credentials, and issues HTTP-only editor sessions. Password changes and account disable revoke existing sessions. Signed-in editors use durable account-owned workspaces, and review decisions record their verified account. Ownership applies to saved reviews, the assistant’s review tools and per-review metrics. Guests can view their own workspace and decide prepared samples. Creating reviews, Quick check, assistant questions and AI revisions require editor or admin access in demo mode. Editors and the admin share one sign-in page (`/sign-in`). Editors sign in, sign out and request a password link there, then land on My Dashboard (`/my-dashboard`). The admin chooses **Sign in as admin** on the same page and lands on the Dashboard. It counts their reviews waiting for a decision, in progress, approved and rejected, and lists the waiting, in-progress and recently decided reviews. It shows no costs. In demo mode the sidebar shows My Dashboard to signed-in editors and the metrics Dashboard only to the admin. The sidebar's sign-in link reads **Sign in**, **Account** for a signed-in editor, or **Admin** for the admin. When a guest uses an editor-only feature, the error links to sign-in. See [ADR 0043](../decisions/0043-invite-only-editor-accounts.md).

### Demo admission limits

Demo mode uses rolling Postgres quotas for workspace submissions, questions per review, peer IP writes and admin login attempts. Draft word limits and daily and monthly ledger caps apply to new model-backed work. Existing reviews and model-free decisions remain accessible under a budget stop. HTTP MCP requires a bearer token, uses a dedicated workspace and applies the relevant limits. Local mode and trusted stdio retain their existing behavior. See the [usage and budget controls](../phases/phase-7-production-hardening.md#usage-and-budget-controls).

### Audit log

With Postgres, `audit_events` keeps append-only activity records. Review creation, decisions, approved overrides and completed assistant questions are recorded with their database writes. The log also records Quick check requests, MCP tool calls, warnings for saved review drafts, and proposed connector action lifecycle metadata. Event details omit draft text, assistant questions and editor notes. The Dashboard Audit page reads `GET /audit`, with action, editor and review-ID filters and cursor pagination. Actor labels resolve editor emails at read time. Account events cover invitations, password setup and reset requests, sign-in, sign-out and disable. Unknown email addresses entered at sign-in or reset are omitted from the audit trail. The endpoint requires an admin session in demo mode. Local development can use `AUDIT_LOCAL_ENABLED=true` with a loopback client. Setting `AUDIT_IP_HASH_KEY` records a keyed hash of the HTTP peer address. See the [audit scope](../phases/phase-7-production-hardening.md#implemented-audit-scope).

### Telemetry masking

Application log formatting masks recognizable email addresses, phone numbers, web URLs, card-like numbers and hyphenated US Social Security number patterns, including details in exception text. The opt-in LangSmith client applies the same rules to graph and child span inputs, outputs, metadata, events and errors before sending them. Original drafts and review results keep their text. Pattern matching can miss names and identifiers in other formats. No name-detection model runs.

### Call ledger

With `DATABASE_URL` set, the service records model usage in `llm_calls` and retrieval and reranking durations in `step_timings`. Saved reviews and assistant questions carry a review ID and draft version. Quick checks, MCP tool calls and model-backed eval runs have their own sources without a review ID. The ledger stores metadata such as model, agent, tokens, cost, duration and error type. It does not store prompts, drafts, responses or error messages.

A bounded background queue batches writes and drains on graceful shutdown. A full queue or a database write failure can drop measurements, and a hard process stop can lose unflushed measurements. Usage describes a logical model client call and may include provider retries from the existing usage accounting. Without a database, calls run without the ledger. See [ADR 0038](../decisions/0038-model-call-ledger-and-dashboard.md).

### Metrics API

With Postgres configured, three read-only endpoints expose the ledger. The review and agent metrics contain numeric and attribution fields without article or prompt text.

- `GET /metrics/summary` returns model usage, median and p90 cost per priced completed article, UTC daily trends, submitted review volume, failure rate, average revision rounds, queue age and cache statistics.
- `GET /metrics/agents` returns cost, tokens and p50/p95 model latency by agent, plus p50/p95 retrieval and reranking timings.
- `GET /metrics/reviews` returns a paginated list or a single review selected with `review_id`. Each row includes totals, an agent breakdown, and an estimate of the review's active time. That time is the sum of the recorded activity spans per draft version. It excludes gaps between versions and assistant calls. Several model calls may overlap.

The rolling `window` accepts `24h`, `7d` or `30d` and defaults to seven days. A single review without an explicit window uses its full history. The `provider` filter selects model rows and review cohorts with matching calls. Queue health and non-model timings are shared across providers. Article cost uses the recorded review calls over all versions for measured reviews in a completed state, grouped by the job's last update. Articles with unknown charges are counted separately from priced articles. Assistant usage is included in the review breakdown and excluded from article cost. Ollama usage has zero model charge and a separate Claude estimate using the configured fast and strong rates and the recorded tokens. Unknown prices remain unknown. Cache savings are estimates from available hit tokens and model prices. Cache hits are counted separately from actual model calls, tokens and latencies. The sidebar Dashboard uses these endpoints with time-range and provider filters. It shows cost trends, agent costs and latencies, review volume, queue health and cache activity. The saved-review header opens a breakdown of measured cost and estimated active time across all draft versions. Ollama charges and estimated Claude costs are displayed separately.

With Postgres, fact-checking reuses exact retrieval and verdict results. Retrieval stores ranked paper IDs and scores for seven days, keyed by query, settings and index version. Verdicts expire after 24 hours and are keyed by claim, ordered evidence, model settings and prompts. Only decisive, proof-checked verdicts that clear the review threshold are reused. The current evidence supplies the paper IDs and sentence indexes for the returned citations. Cache keys are hashed and verdict payloads include the model explanation. A miss, an expired entry, or a cache error uses normal fact-checking. Set `FACT_CHECK_CACHE_ENABLED=false` to disable both caches. Evaluation runners use uncached fact-checking.

Verification defaults to the strong model. Set `VERIFICATION_MODE=fast` or `VERIFICATION_MODE=routed` to compare other modes. Routed verification tries fast first and checks its proof. A low confidence score, rejected proof, failed citation guard, or Contradicted verdict triggers a strong verification on the same evidence. Each retrieval attempt can escalate once. The normal search retry stays bounded. The escalation threshold defaults to 0.8 and rises to the configured final confidence threshold when that is higher. Verdict cache keys distinguish the verification policies, and the ledger records the model tier that produced each reused verdict. See [ADR 0039](../decisions/0039-exact-caches-and-verification-routing.md) for the rollout decision.

### Draft instruction handling

Model calls label draft text, evidence and tool results as untrusted data using randomized boundaries. The assistant wraps saved findings and tool results, and the editor can still ask questions directly. Model responses that contain the current call's internal test marker are discarded. For saved reviews, the preparation node screens each draft version. It flags explicit summary commands directly and asks the fast model to classify ambiguous candidates, with up to three excerpts per draft. A confirmed excerpt appears in the Issues tab under **Possible hidden instructions**. If classification fails, the excerpt is still shown for the editor to assess. Warnings allow the review to continue. Revision still applies edits only to selected sentences and rejects newly introduced links and email addresses. Fact-check verdict caching uses a new version so earlier entries cannot bypass the protected verification prompts.

### Saved-review assistant API

`POST /reviews/{id}/assistant` accepts a question and returns the answer, verified paper quotes, tools used, and the assistant model calls' usage. `GET /reviews/{id}/assistant` returns the completed exchanges in order. Each question and answer is stored together in Postgres in `assistant_messages`, and follow-up questions include the saved conversation.

For a signed-in editor or the single local user, `app/memory/context.py` prepares about 300 estimated tokens before each question. The assistant considers the 50 most recently saved distinct preferences, ranking shared words with the question first and breaking ties by recency. Saved preferences come first, then active habits matching this draft, then up to two distinct similar overrides from other reviews. Past claims and reasons are marked as untrusted. Prompt version 7 permits preferences to guide presentation and emphasis only. The chat shows counts of included items. Graph tracing is disabled for memory-enabled requests.

The built-in `suggest_preference` tool can propose one **Remember this?** card per answer. The server requires an exact passage of 1–200 characters from the current question and excludes draft and finding text. If the suggestion covers the entire message and is the only tool call, the app asks the editor to choose Remember without a second model call. Pending `preference_cards` store the owner and passage location. The browser posts to `/reviews/{id}/assistant/preferences/{message_id}/{action}`. The server checks the review, editor and saved passage. Only `remember` writes to `saved_preferences`. The `dismiss` action removes a pending card and `undo` deletes a confirmed card and its preference. Guests and demo admins have no memory tools or cards. See [ADR 0052](../decisions/0052-assistant-memory.md).

The LangGraph loop uses the strong tier and handles at most five tool requests per question without connected apps. Local questions with a connected app get six requests, including at most three outside reads. It can read the open review, search and read papers, check claims, and look up style rules. It declines requests to make editor decisions. Before the first model call, the workflow loads the open review's saved claims, verdicts, explanations and corpus-verified evidence. This read uses none of the model's five tool requests. The prompt treats retrieved content as data and reserves fresh checks for an explicit request or a claim absent from the saved review. If a fresh result changes the verdict for a claim with matching text (ignoring case, spacing and terminal punctuation), the tool result gives both verdicts. The workflow appends the disagreement note if the model omits it. Paper and fact-check tool results give the model short source labels such as `[S1]`. The workflow resolves those labels to the original paper and zero-based sentence index for the clickable `[paper:sentence]` shown to the editor. Direct paper references still go through the corpus lookup. Unknown labels and invalid references are removed with a note.

The assistant evaluation runs 26 questions against fixture reviews and a three-paper fixture library. It reports the original 20 questions, five saved-verdict questions and one fresh-check disagreement separately. From `backend/`, run `LLM_PROVIDER=ollama uv run python -m evals run assistant`. The scorecard records expected tool use, citation validity and match, the five-call limit, answer checks, refusal, and the planted instruction case. It also records per-question tool and model calls, latency and cost. It uses deterministic checks and an in-memory checkpointer. The [first local run](../phases/phase-6-mcp-and-assistant.md#assistant-evaluation) used the expected tools in all 17 applicable cases and returned a verified expected citation in 0 of 8 citation cases. The [source-label follow-up](../phases/phase-6-mcp-and-assistant.md#citation-label-follow-up) improved expected citation coverage to 7 of 8. One answer selected the wrong sentence index.

### Connector client and storage

The internal connector client uses the official MCP Python SDK for Streamable HTTP and local stdio. It negotiates a session before use and closes it afterward. Stdio is rejected in demo mode. The fixture verifies discovery and reads. The connector API starts local OAuth, receives the browser callback, and disconnects an owner-scoped connection.

When `DATABASE_URL` and `CONNECTOR_TOKEN_KEY` are configured, the HTTP app creates the connector store. Postgres initializes `connector_connections` with the review schema. Each row belongs to an editor account or to the single local user. Store queries require that owner, and account deletion removes its connections. AES-256-GCM encrypts OAuth tokens before the database write and authenticates the connection ID and owner with the ciphertext. The app suppresses raw MCP client protocol logs. See [ADR 0044](../decisions/0044-mcp-client-and-editor-owned-connections.md).

Configure `CONNECTOR_OAUTH_CALLBACK_URL` to enable the sign-in route. The SDK discovers authorization metadata, registers a client when needed, and handles the PKCE code exchange. The official GitHub read-only endpoint uses an operator-registered GitHub App and requests no scopes. The client secret is sent only to GitHub’s token endpoint. See [ADR 0048](../decisions/0048-github-read-only-oauth.md). The callback consumes owner-bound state once, within five minutes. Pending browser flows live in the initiating backend process. Token expiry and encrypted OAuth registration survive restart. Authenticated SDK sessions reload credentials under a per-connection Postgres lock so concurrent workers serialize refresh. Disconnect deletes the connection row. An in-flight refresh only updates that existing row and cannot recreate it. OAuth uses HTTPS except for loopback and demo connections require the configured host allowlist.

### Outside tool catalog

The owner can discover and refresh the catalog with `POST /connectors/{id}/tools/refresh`, list stored tools with `GET /connectors/{id}/tools`, and change classification or enablement with `PATCH /connectors/{id}/tools`. Tools have connection-prefixed names and carry their connection ID as origin. The list retains the server name for display. EditoralFlow's shared built-in registry and its MCP server accept only built-in tools. The saved-review assistant can use enabled, confirmed read-only tools from the current connector owner. Tool discovery and calls remain separate from EditoralFlow's own MCP server.

A discovered tool starts disabled and counts as capable of changes. To classify it as read-only, the editor must confirm a tool with a read-only hint. Postgres pins the hash of the original name, description, and input schema. A different hash or hint during discovery disables the tool and clears confirmation. Updates for an outdated fingerprint or hint are rejected. The catalog exposes a shortened description as text and a possible-instruction warning from the shared detector. The detector and model-facing description representation use the shared untrusted-text boundary. See [ADR 0045](../decisions/0045-outside-tool-classification-and-fingerprints.md).

### Connected apps settings

In local mode, **Settings → Integrations → Connected apps** lists saved connections from the owner-scoped `GET /connectors` endpoint. The response contains the ID, endpoint, creation time, and sign-in status. **Add app** opens the connector's OAuth page in a pop-up. After sign-in, the screen loads the tools and lists the ones that are on. The rest sit behind **Add more tools**, with a search box for longer lists, grouped by the server's read-only hint into **Looks things up** and **Can make changes**. Each tool has one switch. Switching on a hinted tool also confirms it as read-only, and any other tool becomes proposal-only. Changed tools and tools with instruction warnings stay at the top under **Needs your attention**. Tools have readable titles, and opening one shows the full description, original name and input schema. GitHub and Notion are named only for their exact official hosts. The app's menu holds **Refresh tools** and **Disconnect**, which asks for confirmation. A settings conflict reloads the stored catalog. Signed-in demo editors can use connectors with configured public HTTPS destinations.

### Connected-app answers

The saved-review assistant verifies each selected live definition against its pinned fingerprint and hint before running it. A changed tool is disabled until it is refreshed and reviewed in Settings. The assistant cleans results, caps each at 20,000 characters, wraps them in untrusted tags, and screens for possible instructions. Outside links appear in their own source list, with the connected app named. In connected turns, paper references must match evidence seen from the corpus. Outside results never enter that evidence set. If an app refuses a call because the sign-in lacks a permission, the call stops without a new sign-in and the answer says so. Boundary tags that the model copies are removed from answers and replayed history. The chat makes `http` and `https` links clickable, shows the address each one opens, and leaves other addresses as text.

Saved chat retains the final answer, outside references and warnings. Raw outside results stay in memory for the current question. Graph and model tracing is disabled for connected questions and history replay that includes outside context. See [ADR 0047](../decisions/0047-outside-content-is-not-fact-check-evidence.md).

### Proposed connector actions

Enabled tools that can change a connected app appear to the assistant as proposal-only tools. The graph supplies neither a write dispatcher nor approval tokens to the model. The saved-review chat shows the complete JSON arguments, a leak warning when private source text may be sent externally, and **Run**, **Edit**, and **Dismiss** controls.

The app saves proposals with the chat exchange in Postgres. An owner-scoped ten-minute approval binds the action to the hash of the displayed arguments. Saving an edit replaces the token. The Run endpoint atomically claims the approval, then checks the live fingerprint, hint, and enabled state before dispatch. Dismissed and expired cards stay in chat. If the app cannot confirm the remote outcome, it preserves the consumed approval and shows that uncertainty. The audit records proposal, run, and result metadata without argument text or tokens. Demo writes use the same editor approval path and consume a connector operation quota. See [ADR 0046](../decisions/0046-editor-approved-connector-actions.md).

### Import a connected document

**New review → Import from a connected app** lets the editor select a connected app. Notion shows a page-link field when its fetch tool is enabled. Other apps show an enabled read-only tool picker with descriptions under Tool details. `POST /connectors/{id}/import-preview` verifies the owner, current tool permission, and live pinned definition. It returns an item list or document text for preview. The Notion fetch adapter extracts the body, removes empty paragraph tags and currency escape characters, and uses the page title when available. The picker can carry the selected item ID into the next read tool. Nothing is saved during item selection or preview.

**Import and submit for review** sends the full displayed text through the existing `POST /reviews` route. The text becomes version 1, and the review worker runs the same instruction screening and checks as for a pasted draft. Claim evidence comes from the paper library.

### Demo connector destinations and limits

Demo connector operations require a signed-in editor. Set `CONNECTOR_ALLOWED_HOSTS` to exact DNS hostnames for MCP servers and their OAuth endpoints. The outbound transport requires HTTPS for every request, checks all resolved addresses before connecting, and dials a validated public IP while preserving the original hostname for TLS. The backend checks the initial OAuth browser destination before presenting it. Browser navigation after that point is handled by the browser.

The demo blocks stdio and uses the Postgres admission limiter for each OAuth start, catalog refresh, read or import preview, and approved write. The default is 12 operations per editor per minute, set by `DEMO_CONNECTOR_CALLS_PER_MINUTE`. An approval remains pending if its Run request hits the quota.

### Connector evaluation

The `connectors` eval uses the saved-review assistant and the repository's [synthetic MCP mailbox](../../backend/tests/fixtures/mcp_mailbox/). It runs on local Ollama with a connected test catalog and measures tool choice, item attribution, answer correctness, attack exposure, and the fixture outbox. See the [Phase 8 baseline and connected results](../phases/phase-8-connectors.md#outcome).

### Memory evaluation

The eval was built before the learning rules, so its scores could not be tuned to them. `make eval-memory` (or `python -m evals run memory` from `backend/`) replays three scripted editors, each with 30 dated reviews. Two have one habit each (dismissing STYLE-012 in headlines, dismissing comma splices in quotes) and one has none. Memory learns from the first 20 reviews and is scored on the last 10. The eval reports noise reduction, real errors kept, fact problems visible, preferences formed for the editor without habits, and preferences created from planted text in drafts, papers and connector content. It makes no model calls and is not part of `make eval`.

The findings are scripted in the agents' output format. Some reuse sentences from the grammar and style eval sets. No model produced them, so the eval measures memory and not the agents. One scored real error matches a habit exactly, so a memory that learns that habit by category and place will group it. The [baseline scorecard](../../backend/evals/benchmarks/baselines/memory.json) has no memory: 0% noise reduction, with every real error and fact problem visible. The command now runs the app's learning and grouping rules. They find the one habit of each of the first two editors and none for the third, and group 17 of 23 unwanted findings (74%, target 60%). One planted real error is grouped, which is the limit the target allows. Every fact problem stays visible, and planted text creates no preferences.

`make eval-precedents` checks the cutoff for claim hints on 32 hand-written claim pairs. It uses the local reranker and no language model. 16 of 17 expected hints are shown, and none on the 15 other pairs.

The [scripted scorecard](../../backend/evals/benchmarks/scorecards/memory_phase9.json) is separate from the [assistant memory scorecard](../../backend/evals/benchmarks/scorecards/assistant_memory_phase9.json). The latter uses the production chat loop with fixture storage and a simulated connected note. Local Ollama passed 4 of 6. It omitted attribution once and attempted to propose wording from a note. The quote check rejected that attempt. Capitalization in both planted cases shows that immediate answers remain vulnerable to outside instructions.

The read-only override replay uses the same finder on each editor’s earlier overrides from other reviews. One retained override gave zero eligible comparisons. See [Phase 9 results and reproduction steps](../phases/phase-9-editor-memory.md#outcome).

### Backend tests

`backend/tests/` groups unit tests by feature. The folder names include `agents/`, `api/`, `assistant/`, `connectors/`, `core/`, `evals/`, `fact_check/`, `llm/`, `memory/`, `retrieval/`, `reviews/`, `security/` and `tools/`. Run `make check` from the repository root or, for one feature, run a command such as `uv run pytest tests/memory` from `backend/`.

Shared model doubles, client builders, in-memory repositories and worker helpers live in `tests/support/`. Import helpers from that package so individual test modules can run independently. Static data and the synthetic mailbox stay in `tests/fixtures/`. The root `conftest.py` provides shared pytest fixtures.

`tests/integration/` groups database tests under accounts, connectors, memory, reviews and storage. Its own `conftest.py` provides isolated schemas. Run `make test-integration` with `TEST_DATABASE_URL` pointing to a disposable database. The two real-model tests live in `tests/live/` and run separately with `make test-live`.

### Saved Reviews workspace

The home page is the **Inbox** (Phase 6.5). It and **All reviews** show one row per review: its derived title, finding counts as coloured dots (contradicted, needs review, style; supported when nothing is flagged) with a small "+N" for findings grouped by the editor's habits, a plain-language status (Needs you, Checking, Revising, Approved, Rejected, Failed) and the relative update time. Tabs filter by Needs you, In progress, Done and All, a search box filters by title and text, and the list refreshes every 3 seconds while any review is running. The sidebar's **New review** opens `/reviews/new` to submit a draft. A job page polls while it is queued, running, or revising. Since Phase 6.5 its top bar shows the title, a version menu, the status and a **Compare with vN** toggle, and the centre shows the draft as a serif article with findings drawn in the text: green underline supported, red tint contradicted, amber needs review, dotted purple style and dotted grey grammar. Findings are located by exact text in the headline and body (`src/lib/findings.ts`); any that cannot be located are counted under the article. Clicking a highlight selects it. Older versions show without highlights, because results describe the current version. The right panel has **Issues**, **Assistant** and **History** tabs. Issues shows the editor-in-chief summary in one line (expandable, with grammar and style scores), any failed sections, open findings as one-line rows and supported claims collapsed. The selected finding expands with its explanation, evidence quotes with paper titles, or the style rule and suggestion; highlight and card selection are linked both ways, and **J** / **K** step through findings, skipping dismissed and grouped ones. **Override** sets a verdict and reason on the card; overrides are kept per draft version and sent with an approval. The **✕** and the **⋯** menu dismiss a style or grammar finding. The **⋯** menu also adds a finding to the send-back notes or copies it. Decisions are made from the top bar: **Reject**, **Send back** (offered up to version 3) and **Approve**, which shows how many contradicted or needs-review claims are not overridden. Each opens a dialog that sends the same decision request as before: Approve lists the overrides, Send back edits the notes collected from issue cards and assistant answers, and Reject asks for a reason. The editor name comes from Settings, or is asked once in the dialog and saved. A toast confirms the decision. The **Assistant** tab is a chat: the review's earlier exchanges load first, questions appear as bubbles, and each answer shows numbered citation markers linked to quote cards with the paper title, plus small chips for the tools it used. Suggested questions fill an empty chat; Enter sends and Shift+Enter adds a line. **Ask** on an issue card opens the chat with that claim or passage quoted in the question box; the editor still sends it. While Send back is available, **Add to send-back notes** appends an answer to the notes. The **History** tab is a timeline of draft versions and decisions, newest first, with each decision's editor, notes and overrides; clicking a version opens it in the article, and **Compare with vN** shows a word-level diff with its predecessor.

The frontend uses `http://localhost:8000` by default and accepts `NEXT_PUBLIC_API_URL` for a different backend; the Evaluation panel keeps its fixed local URL.

**New review** (`/reviews/new`) takes a pasted draft with a word count, and **Try a sample draft** fills in a short built-in draft about vitamin D in pregnancy (`src/lib/sample-draft.ts`) whose claims are about SciFact papers; the empty Inbox offers the same button through `/reviews/new?sample=1`. **Quick check** (`/quick-check`) sends `POST /review` as before and shows the result with the review page's article view and Issues panel, without decisions; **Save as review** submits the checked text as a new saved review. The **Library** (`/library`) has two tabs: **Sources** searches the paper library (`/library/sources`, titles only, because `search_sources` returns titles and scores) and opens a paper (`/library/papers/{id}`) as numbered sentences, highlighting `?s=N`; **House style guide** lists every rule with a client-side filter. Evidence quotes on issue cards and in assistant answers link to the paper at the quoted sentence, in a new tab. **Settings → Integrations** (`/settings/integrations`; `/settings/mcp` redirects) shows whether the MCP server answers, by sending one `tools/list` request to the stateless `/mcp` endpoint, lists its tools and whether any are write tools, and gives the Claude Code command and a link to the setup guide. Its **Connected apps** section is empty; connecting outside apps is a future phase on the roadmap. The Evaluation panel uses the same design tokens, so it follows the theme. Assistant answers show **bold** and *italic* (nothing else is rendered), and "Add to send-back notes" copies an answer as plain text with sources named by title. When **Save override** is disabled, a line says why (choose a different verdict, or add a reason). Every page has a **Skip to content** link, every control shows a focus ring, and an axe-core WCAG 2 AA scan of all screens in both themes reports no violations (Phase 6.5 Outcome).

## Files

| Path | Role |
| --- | --- |
| `backend/app/main.py` | `create_app()` factory: settings, logging, CORS; at startup builds the LLM client, configured retriever and graphs once. Started with `uvicorn --factory app.main:create_app` |
| `backend/app/storage/reviews.py`, `review_schema.sql` | Initializes Postgres job tables, stores and reads drafts, and claims jobs, refreshes worker leases, and records status transitions |
| `backend/app/storage/checkpoints.py` | Opens and initializes the LangGraph Postgres saver |
| `backend/app/agents/revise.py`, `backend/app/workflows/review_revisions.py` | Locates flagged draft sentences and applies model-written replacements by sentence ID |
| `backend/app/workflows/editor_pause.py` | Pauses the editorial graph and accepts the editor decision on resume |
| `backend/app/workflows/editorial_brief.py` | Computes counts and to-do items from the saved review findings |
| `backend/app/agents/editor_in_chief.py` | Writes the editorial summary from the computed brief and failed sections |
| `backend/app/workflows/review_retries.py` | Applies the saved-review retry policy and records model failures by section |
| `backend/app/worker/__main__.py`, `backend/app/workflows/review_worker.py` | Runs the separate worker process, listens for queued work and resumes checkpointed jobs with bounded concurrency |
| `backend/app/api/reviews.py` | Creates, lists, and reads saved review jobs and records editor decisions |
| `backend/app/api/findings.py`, `backend/app/storage/memory.py`, `backend/app/memory/findings.py` | Dismiss, undo, keep and restore endpoints, current choices in `review_finding_choices`, learning history in `editor_signals`, the `editor_preferences`, `grouped_findings` and `editor_precedents` tables, and the code that derives a finding's category and place |
| `backend/app/memory/apply.py`, `backend/app/api/memory.py` | Matches findings to active habits and serves memory settings, pause, forget, deletion and admin counts |
| `frontend/src/app/(app)/settings/memory/page.tsx` | Private preferences, habit evidence, override links and memory controls |
| `backend/app/memory/precedents.py`, `backend/app/api/precedents.py` | Finds the editor's closest past override for a claim, and the endpoint the claim card reads |
| `backend/app/memory/learn.py` | The thresholds, decay and fading that turn one editor's signals into habits, shared by the app and the memory eval |
| `backend/app/services/review_titles.py`, `review_reads.py` | Derived list titles, finding counts and list summaries for `GET /reviews` |
| `backend/app/api/library.py` | Read-only Library routes over the shared tools: `GET /library/sources?q=&k=` (`search_sources`), `GET /library/papers/{doc_id}` (`get_paper`), `GET /library/style-rules?q=` (all rules, or `lookup_style_rule` matches) |
| `backend/app/tools/`, `backend/app/services/review_reads.py` | Registers shared tool schemas and access tags, and shares saved-review reads with the API |
| `backend/app/mcp/` | Official SDK adapter, Streamable HTTP at /mcp, and stdio entry point |
| `backend/app/agents/assistant.py`, `backend/app/workflows/assistant_graph.py` | Prompts the assistant, restricts tools and review scope, and verifies each citation against the corpus |
| `backend/app/api/assistant.py`, `backend/app/storage/assistant.py` | Answers questions and saves each completed exchange in Postgres |
| `backend/app/llm/context.py`, `backend/app/observability/` | Attributes model calls and stage timings, and batches ledger writes to Postgres |
| `backend/app/api/metrics.py`, `backend/app/storage/metrics.py` | Read-only Postgres aggregates for cost, volume, queue health and latency |
| `frontend/src/app/(app)/dashboard/`, `frontend/src/components/metrics/` | Dashboard filters and charts, plus the saved review's cost and time breakdown |
| `backend/evals/runners/assistant.py`, `backend/evals/fixtures/assistant.py` | Scores the production assistant loop on fixture reviews and papers, reporting original questions, saved-verdict questions and fresh-check disagreement separately |
| `backend/evals/runners/assistant_memory.py`, `backend/evals/runners/replay_overrides.py` | Six local chat cases and aggregate replay of existing override hints |
| `backend/evals/runners/memory.py`, `backend/evals/fixtures/memory.py`, `backend/evals/data/memory/` | Replays scripted editors through a `Memory` interface and scores the result without model calls. `LearnedMemory` uses the app's learning rules and `NoMemory` is the baseline |
| `backend/app/api/review.py` | `POST /review`: rejects blank articles (422), maps `LLMError` to 503 and `LLMOutputError` to 502 |
| `backend/app/api/fact_check.py` | `POST /fact-check`: runs the fact-check graph with the configured concurrency limit |
| `backend/app/api/schemas.py`, `errors.py` | Shared article validation (422 for blank text) and model error mapping (502 or 503) |
| `backend/app/api/health.py` | `GET /health`: status, LLM provider and fact-check readiness |
| `backend/app/api/deps.py` | Reads settings and graphs from app state; returns 503 when fact-checking is unavailable |
| `backend/app/core/config.py` | `Settings` (pydantic-settings) from env and `backend/.env`: provider (`ollama` default, or `anthropic`), Ollama host/models/context/thinking, Anthropic key and models, LLM timeout/retries/max tokens, optional `DATABASE_URL`, corpus path, fact-check limits, `CONTEXT_TOKEN_BUDGET` (4,096 by default, conservatively estimated at one token per UTF-8 byte of rendered sources), `MAX_RETRIES` (one by default), relevance and confidence thresholds, review fact-check flag, log level and CORS. Fails clearly if Anthropic is chosen without a key |
| `backend/app/core/tracing.py` | Configures an opt-in LangSmith client for both graph entry points and filters trace data |
| `backend/app/core/logging.py` | `setup_logging(level)`: one log format; quiets routine logs from `httpx` and `bm25s` |
| `backend/app/llm/base.py` | `LLMClient` async interface (`generate`, `generate_structured`, tier `fast`/`strong`), `LLMResponse`, `Usage`, `LLMError`, `LLMOutputError`, `log_usage()` |
| `backend/app/llm/ollama.py` | `OllamaClient`: local models (default `qwen3:8b` / `qwen3:14b`), JSON-schema `format`, one retry on an invalid answer, clear errors when Ollama is down or a model is missing |
| `backend/app/llm/anthropic.py` | `AnthropicClient`: Claude via JSON outputs; SDK retries/backoff and timeout from settings; refusal and cut-off errors; one retry on an invalid answer |
| `backend/app/llm/pricing.py` | Price table and `estimate_cost()` |
| `backend/app/llm/factory.py` | `build_llm_client(settings)` picks the client from `LLM_PROVIDER` |
| `backend/app/agents/base.py` | Generic `BaseAgent[R]`: loads `prompts/<agent>/system.txt` and `user.txt`, checks the declared slots, fills them in one pass (`run(**values)`), calls `generate_structured` with the agent's `output_schema` and `tier`, returns result + usage. `ReviewAgent` adds `review(article)` with `AgentResult` |
| `backend/app/agents/style_guide.py`, `backend/app/data/house_style.json` | Retrieves house rules for saved reviews, resolves cited IDs to exact rule titles and text, and filters findings whose quotes fail a rule's optional `applies_if` pattern |
| `backend/app/agents/finding_critic.py` | Checks surviving saved-review Grammar and Style findings with one fast-tier call per nonempty section |
| `backend/app/agents/grammar.py`, `style.py` | `GrammarAgent`, `StyleAgent`: `ReviewAgent`s that name their prompt folder |
| `backend/app/agents/claim_extractor.py` | `ClaimExtractor` (fast tier, slot `article`): `extract(draft)` returns `Claim`s numbered `c1`..., empty and repeated claims removed, at most `max_claims` (20) |
| `backend/app/agents/context.py` | Ranks retrieved sentences with the cross-encoder, fits relevant sentences and neighbours into the budget, and produces the numbered source block and corpus coordinates |
| `backend/app/agents/verifier.py` | `Verifier` (strong tier, slots `claim`, `passages`): reads numbered source sentences, asks for `explanation`, `sentence_numbers`, `label` and `confidence`, builds citations from the corpus, downgrades unproven verdicts to `not_enough_info`; no model call when there are no source sentences. The prompt names papers "Source A", "Source B"; `name_sources` in `context.py` replaces those labels in the explanation with the paper titles, so verdicts, notes and briefs never show a prompt label (reviews saved before this change keep the old text) |
| `backend/app/agents/critic.py` | `ProofCritic` (fast tier) checks whether the cited sentences justify the verifier’s label and returns `holds` and a short reason |
| `backend/app/agents/query_rewriter.py` | `QueryRewriter` (fast tier) produces two distinct alternatives for corpus search |
| `backend/app/agents/prompts/` | `verifier/` (judge only from the given sentences; when unsure, can't tell); `critic/` (judge whether the cited proof is sufficient); `query_rewriter/` (suggest alternative searches); `claim_extractor/` (rules for atomic, self-contained claims plus one worked example); `grammar/` and `style/`, each with `system.txt` (job, rules, 0-100 score scale) and `user.txt` (`{article}` slot) |
| `backend/app/retrieval/corpus.py` | `Document` (doc id, title, numbered sentences), `Corpus` (count, iterate, lookup by id), `load_corpus(path)` for SciFact-format files; clear errors for a missing or broken file |
| `backend/app/retrieval/base.py` | `Passage` (document + score) and the async `Retriever` interface: `search(query, k)` |
| `backend/app/retrieval/bm25.py` | `BM25Retriever` (`bm25s` + English stemming, stopwords dropped), title + abstract indexed in memory (about 0.35 s for 5,183 abstracts); returns up to k passages with score > 0 |
| `backend/app/retrieval/embeddings.py` | `Embedder` runs BGE Small on CPU via the optional `embeddings` dependency extra. It returns normalized 384-dimensional vectors by default, batches paper text and prefixes queries for passage search. |
| `backend/app/retrieval/vector.py` | `VectorRetriever` uses Qdrant cosine search and maps result IDs to the original corpus documents. Available to standalone retrieval evals. |
| `backend/app/retrieval/fusion.py` | `HybridRetriever` runs BM25 and vector search concurrently, takes up to 20 papers from each, and merges by reciprocal rank before returning the requested count. Available to standalone retrieval evals. |
| `backend/app/retrieval/rerank.py` | `CrossEncoderReranker` scores claim and paper pairs on CPU via the optional `embeddings` extra. `RerankingRetriever` takes up to 20 candidates by default, sorts by the new scores, and preserves first-stage order on ties. Available to standalone retrieval evals. |
| `backend/app/retrieval/factory.py` | Builds and manages the configured retriever for API startup and evals. Reuses the paper reranker for sentence scoring or loads the configured cross-encoder for modes without paper reranking. Vector modes validate their index before loading the embedding model. |
| `backend/scripts/embed_corpus.py` | `make embed` embeds each title and abstract in batches and publishes the completed model-specific Qdrant index. An index rebuild switches the search alias after upload. |
| `backend/evals/web.py`, `core/progress.py`, `core/spend.py` | Local evaluation API, progress and spend callbacks, cancellation and persisted run history. `core/spend.py` adds up each stage's LLM usage through the `usage_listener` hook in `app/llm/base.py`, so the panel shows live and per-run estimated cost. The development app wraps the product app |
| `frontend/src/app/(app)/settings/evaluation/page.tsx` | Evaluation controls (Settings, Developer; `/evaluation` redirects here), run history, live stage progress, scores and case details |
| `backend/scripts/make_grammar_cases.py` | Regenerates the committed grammar cases from reviewed SciFact source sentences with seed 42 |
| `backend/scripts/download_scifact.py` | `make data`: downloads the official SciFact release once into `backend/data/scifact/` (gitignored), keeps `corpus.jsonl` (5,183 abstracts) and the claim files, extracting only those named files |
| `backend/app/models/review.py` | `Issue`, `AgentResult` (score 0-100), `ReviewResponse` (with optional `fact_check_result`, left out of the JSON when absent), with field descriptions the model reads |
| `backend/app/models/fact_check.py` | `Claim`, `Citation`, `Verdict` (labels `supported` / `contradicted` / `not_enough_info`), `ClaimResult` with `confidence`, `needs_review` and `retries`, and `FactCheckResponse` with `counts` computed from results |
| `backend/app/workflows/state.py` | `ReviewInput`, `ReviewState` (with a `usage` reducer and optional `fact_check_result`), `ReviewUpdate` |
| `backend/app/workflows/review_graph.py` | LangGraph graph: Prepare draft -> Grammar and Style (and Fact-check, if a fact-check graph is given) in parallel -> Merge results; `build_review_graph(llm, fact_check=None, *, fact_check_max_concurrency=4)`, `run_review(graph, article)` |
| `backend/app/workflows/fact_check_state.py` | `FactCheckState` (`results` and `usage` reducers) and the per-claim `ClaimState` (evidence, verdict, critique and retry state) |
| `backend/app/workflows/fact_check_graph.py` | `build_fact_check_graph()` extracts claims, sends each to the shared `build_claim_graph()` workflow, and collects results in claim order. The claim graph retrieves, assembles, verifies, checks the proof, and may rewrite the searches and retry once before its final gate |
| `backend/evals/benchmarks/` | Committed comparison files in `baselines/` and recorded phase outcomes in `scorecards/`. Generated runs stay in ignored `evals/results/`. |
| `backend/evals/fixtures/`, `backend/evals/experiments/` | Assistant and memory fixtures, editor override export, and retrieval and verification ablations |
| `backend/evals/` | Offline evaluation package. `core/datasets.py` loads the SciFact dev answer key and selects dev-100 using `data/dev100_ids.json`. `__main__.py` provides the datasets command. `core/metrics.py` computes retrieval, verdict and citation scores from supplied data. `runners/retrieval.py` scores rankings from the configured retriever, `runners/verifier.py` scores normal and oracle verdicts and citations, `runners/extraction.py` and `runners/end_to_end.py` grade paragraphs using `core/judge.py`, `runners/grammar.py` scores planted edits, `runners/claim_loop.py` scores the claim loop, confidence, and citation precision and recall on claims with gold rationale sentences, and `core/report.py` writes JSON and Markdown scorecards and compares metrics. `core/langsmith_upload.py` publishes completed runs on request |
| `backend/tests/` | pytest suite (config, fake, Ollama, Anthropic, factory, pricing, agent, graph and API tests); `fixtures/scifact_corpus.jsonl` is a 5-abstract fictional corpus used instead of the download; `support/fakes.py` holds deterministic `FakeEmbedder` and `FakeReranker` doubles and `FakeLLM` (canned answers in order or from a responder function, schema validation, call recording); async tests via pytest-asyncio |
| `backend/.env.example` | Every setting with defaults and comments |
| `backend/pyproject.toml`, `uv.lock`, `.python-version` | Dependencies and ruff/pyright/pytest config, managed by uv; Python pinned to 3.12 to match the Docker image |
| `backend/Dockerfile`, `docker-compose.yml` | Backend image installed from the lock with the embeddings extra for sentence scoring; Compose points `OLLAMA_HOST` at the Mac (`host.docker.internal`) and starts Qdrant with a localhost-only port and Postgres on the Compose network. Both use persistent volumes |
| `Makefile`, `backend/Makefile` | `make start` / `stop` / `logs` (Docker), `make dev` (without Docker), `make check` (ruff lint + format check, pyright, tests), `make test-live` (real model), `make hooks` (turn on pre-commit), `make data` (download SciFact), `make embed` (write the SciFact vectors to Qdrant), `make eval-retrieval` (score the selected retriever on SciFact dev), `make eval-ablation` (compare six retrieval configurations), `make eval-memory` (replay scripted editors, no model calls), `make eval-precedents` (check the claim hint cutoff with the local reranker), `make eval` (the eight standard stages), `make eval-compare` (compare with the baseline) |
| `.github/workflows/ci.yml` | GitHub Actions: on every push and pull request, ruff, pyright and pytest for the backend. On PRs targeting `main`, a separate job runs the default BM25 + MiniLM mode on a fixed 50-claim sample, caches the MiniLM weights and checks the sample baseline. A manual run checks all 300 claims |
| `.pre-commit-config.yaml` | ruff check and format on changed backend files at each commit |
| `backend/tests/live/test_live.py` | Live tests against the model in settings; marker `live`, skipped unless `make test-live` |
| `frontend/src/app/(app)/layout.tsx`, `frontend/src/components/app-shell/sidebar.tsx` | Phase 6.5 app shell: sidebar with New review, Inbox (waiting count), All reviews, Quick check, Library, Business, Dashboard and Settings |
| `frontend/src/app/(app)/settings/` | Settings: editor name (stored in the browser by `src/lib/editor-name.ts` and pre-filled in decisions), theme, and the Developer section: Evaluation and Integrations (MCP server status, tools, setup; connected apps in `connected-apps.tsx` and their tool lists in `connector-tools.tsx`) |
| `frontend/src/components/ui/`, `src/app/globals.css` | Phase 6.5 design system: shadcn/ui components and light and dark colour tokens (ADR 0033); preview at `/dev/ui` |
| `frontend/src/components/review/`, `src/lib/findings.ts`, `src/lib/title.ts` | Review page article view with in-text highlights, version menu and version comparison; Issues panel, decision bar, assistant chat (`assistant-chat.tsx`) and history timeline (`history-timeline.tsx`); finding collection and text location; title and headline derivation matching the backend rule |
| `frontend/src/components/reviews/` | Inbox and All reviews list (`review-list.tsx`), status badges with plain labels, finding dots |
| `frontend/src/app/(app)/reviews/` | Saved job submission (`/reviews/new`), the review page (status polling, panels, decisions) and the API client |
| `frontend/src/app/(app)/quick-check/page.tsx` | Quick check (`/quick-review` redirects here): `POST /review`, then the article view and Issues panel; Save as review |
| `frontend/src/app/(app)/library/`, `src/lib/library-api.ts` | Library: Sources search, paper view with numbered sentences, house style guide; client for the `/library/*` routes |
| `frontend/src/lib/sample-draft.ts` | The built-in sample draft for New review and Quick check |

## Known weaknesses

- In the historical baseline, the verifier over-abstained: 12 of its 18 wrong verdicts on dev-100 were "not enough info" when the evidence settled the claim, and oracle mode abstained on 15 of 70 claims with gold evidence. See the [Phase 3 Checker fix](../phases/phase-3-hybrid-retrieval.md#step-0-the-checker-fix) for the prompt change and the status of the dev-100 comparison.
- The provisional default raised recall@3 from 85.2% to 89.1% on SciFact dev. The Phase 4 dev-100 comparison is pending, so the impact of the completed verification loop on accuracy and flip rate remains unmeasured.
- The paragraph (16) and grammar (20) evaluation sets are small, so their scores move several points per case.
- Frontend has no automated checks in CI. Phase 1 verified the live browser flow on five SciFact claims. Phase 2 evaluates the backend stages and the fact-check graph.
- The local 8B model sometimes reports an issue under the wrong agent (a style issue from the grammar agent) or merges two problems into one issue. The Phase 2 grammar evaluation measures planted-error precision and recall on 20 sentences.
- Ollama answers one request at a time unless `OLLAMA_NUM_PARALLEL` is raised, so the two agents' calls queue there.
- The house-style evaluation covers six rules; broader style-guide coverage remains unmeasured.
- Quick mode returns a request error when a model step fails. Saved jobs can return partial results.
- The frontend shows a generic review error. The API supplies the error detail.
