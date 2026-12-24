---
title: Phase 11.5 - Reliable business fact extraction
summary: Keep useful work when a read stalls, verify which item and location each quote describes, and repeat the Phase 11 comparison.
status: agreed
updated: 2026-12-23
---

# Phase 11.5 — Reliable business fact extraction

**Agreed design · 17 December 2026.** This is an extension of [Phase 11](phase-11-business-fact-sheet.md). Its quality gate stays open. All behavior below is proposed unless explicitly described as current.

## 1. What the owner should experience

An owner enters the website for one café. Hearsay finds the hours and phone number. A large menu stalls. The owner still gets the verified suggestions, sees “Some pages were skipped” and can inspect what went wrong. If the website lists three cafés, the owner can select the right address before reviewing branch-specific suggestions. Every suggestion opens the exact lines behind it. Only the owner can change the confirmed sheet.

Success means the owner can trust what appears and understand what is missing. We will keep one business per sheet, the current review flow and both ways of choosing pages. No answer scanning, automatic confirmation, external enrichment, OCR, browser rendering, new agent team or paid model comparison in this phase.

## 2. Evidence and priorities

The [original run](phase-11-business-fact-sheet.md#outcome) used ten Toronto businesses and 120 draft reference facts. These are provisional strict scores against an incomplete, unreviewed sample.

| Measure | Fixed priorities | Agentic planner |
| --- | ---: | ---: |
| Reference matches / published predictions | 25 / 40 | 18 / 23 |
| Precision | 62.5% | 78.26% |
| Recall | 20.83% | 15% |
| F1 | 31.25% | 25.17% |
| Timed-out jobs | 4 / 10 | 4 / 10 |
| Menu matches | 0 / 20 | 0 / 20 |
| Logical calls | 33 | 67 |
| Mean seconds per business | 96.8 | 101.8 |

- Richmond had 35 fixed and 39 agentic intermediate facts before failure. Those counts tell us what was at risk. Their correctness still needs review.
- Eleven fixed predictions belonged to other Rooster locations. Literal support passed throughout. A sentence can contain the right time for the wrong café.
- Dineen headings and Emmer's separate item and price lines expose different menu problems. Hours account for 54 reference facts, so a better total can hide poor menu performance.
- Page length is a hypothesis for stalls. Measure input size, generation, retries and elapsed time before attributing them to a particular cause. A blank result can also mean the evidence was never reached.

**Order of work** — measure losses, contain failures, bound each request, improve evidence, isolate locations, then compare both strategies. Keep page selection stable during extraction experiments.

## 3. Where the agent fits

~~~mermaid
flowchart TD
    A[Worker claims owner-scoped job] --> B{Budget and pages left?}
    B -->|Yes| C[Fixed queue or planner selects discovered link]
    C --> D[Safe reader stores numbered sentences]
    D --> E[Filter and plan sections in code]
    E --> F[Local model proposes facts for one section]
    F --> G[Check citations, value, relationship and location]
    F -->|Recoverable failure| H[Record skipped work]
    G --> I[Save validated work and cursor together]
    H --> I
    I -->|More sections within budget| F
    I -->|Page finished| J[Merge and update coverage once]
    J --> B
    B -->|Stop| K[Publish eligible suggestions and read summary]
    K --> L[Owner reviews and confirms]
~~~

Keep the existing LangGraph collection loop. The planner can choose a pending link or finish. It cannot construct URLs, authorize a retry, declare evidence valid, select a branch or write to a sheet. Keep fixed ordering available, including the existing invalid-plan fallback. On planner timeout, record the failure and use fixed ordering for the rest of that job. No second model acting as a judge.

The same collection code runs live and in replay. Replay substitutes the frozen reader and a local result sink. Both use the same finalization rules, including partial results. Expand the graph step limit to cover the bounded section count or keep the section loop inside page evaluation with durable saves. Never count individual sections as stagnant pages.

## 4. Recovery and publication

### Save progress at the smallest safe boundary

Extend the Postgres job checkpoint with a schema version, extraction policy version, selected location revision, current source ID, ordered section ranges, next section, attempt reservations, completed outcomes, validated candidates, counts by reason and elapsed budget. Reference stored source text by ID. Keep one checkpoint, one active job per business and the existing session lock.

1. Persist the page and deterministic plan before dispatch. Reserve each logical call durably before sending it. Use a stable work key of job, source, policy version and section ordinal, plus an attempt number for ledger correlation.
2. Run inference outside the transaction. Atomically store the outcome, validated candidates and advanced cursor. Repeated completion of a work key is a no-op. Reconstruct coverage from saved facts if needed.
3. After restart skip completed work. A reservation with no outcome counts against the limit. Mark it interrupted and continue with the next section. Never assume that the provider did no work. An interrupted last section still goes through page finalization.
4. At stop, fold in completed sections of an unfinished page. Lock the business, check ownership and revisions, publish and mark terminal in one transaction. Repeated finalization must produce the same suggestions and counts.

| Condition | Result and owner impact |
| --- | --- |
| Normal stop with all selected work handled | Existing complete-read behavior. A readable page with no applicable facts is a valid empty result. |
| One section times out or still has malformed output after the allowed repair | Skip that section, count it and continue. Never retry the same timeout in a loop. |
| Blocked, unreadable or oversized selected content, interrupted work, or a limit leaves selected work unfinished | Mark incomplete. Publish validated additions only. Include reason counts even with zero additions. |
| No usable read because every attempt failed, or provider unavailable throughout | Failed. Keep previous suggestions. Show a reason and offer a fresh read. |
| Storage, isolation or integrity failure | Stop publication, roll back and recover through existing worker handling. Never downgrade a database error to a skipped section. |
| Owner changed location or draft during the job | Keep results for diagnostics only and show “Business changed. Read again.” Never reapply a removed suggestion. |

Normal planner completion and the existing no-progress rule describe the selected scope. Never describe a read as covering the entire web. Keep stop reason separate from completeness. A planner fallback alone does not imply missing evidence.

**Partial merge** — append only new, validated suggestions for the selected scope. Deduplicate by normalized fact identity and value, union equivalent evidence groups, retain differing values as alternatives and flag conflicts. Preserve earlier pending work and owner decisions. Never infer disappearance, generate missing-fact warnings, delete old evidence or reset a confirmed version from a partial run. A later complete read can reconcile pending suggestions under existing Phase 11 rules. “Read again” starts a new bounded job. Automatic resume applies only to an unfinished job.

## 5. Smaller requests with stable evidence

Keep the [reader contract](../decisions/0059-website-reader.md). Every live request, including robots, redirects and PDFs, goes through the Phase 8 network checks. Keep existing host, byte and time limits. Preserve the original Document-shaped list of sentences, zero-based indexes and source IDs. Page titles and URLs help navigation only.

- Run the Phase 7 detector and current extra command checks before grouping. Block suspicious lines from prompts, evidence, overlap and planner summaries. Treat them as hard boundaries. Keep randomized untrusted tags for all website text, including headings. Recheck submitted IDs against the exact allowed set.
- Build consecutive sections in source order. Prefer existing reliable boundaries such as a PDF page, location, heading or list break when available. Frozen data has sentences only. Infer conservatively and record unknown structure. Never fabricate HTML relationships or rewrite stored sentences.
- Proposed starting limits are 24 lines or 3,000 characters per section, whichever comes first, including up to two repeated context lines within the same block. Advance by at least one fresh line. Keep adjacent item and price together where possible. Require fresh evidence in each proposal. Deduplicate overlap before counting coverage.
- A single long line may run alone if the rendered request fits the context budget. Otherwise skip it as oversized. Never silently truncate a quote. Check the entire rendered prompt including schema and output allowance against the model context using a verified tokenizer or conservative byte bound with template overhead. Fail closed if uncertain.
- Start with four extraction calls per page and 1,024 generated tokens per section. Mark remaining work incomplete. Compare caps on synthetic long menus before locking settings. An output truncated mid-object is malformed. Never accept an unfinished response as a complete list.

Keep local Ollama qwen3:8b, temperature 0, seed 11 and context 16,384 for comparison. Retain the global 25-page, 50-logical-call and 900-second ceilings across restarts, three stagnant pages and the 120-second maximum per request. Bound provider attempts by remaining wall time including repair and backoff. At most one malformed-response repair per logical call. Record both logical and provider attempt counts, token usage where available, duration and cost in the existing ledger. No parallel burst. No paid fallback. Claude requires a separate cost estimate and explicit approval.

## 6. What makes a suggestion valid

### Evidence groups

Extend the internal proposal with typed evidence roles. A group is one independently sufficient proof from a single source. Multiple groups are alternatives. Keep the current flat citations for display compatibility, derived only from successful groups. Never combine unrelated alternatives into a proof. For ordinary facts retain the current single-line rule and existing normalization for hours, ranges, phones and other values.

Synthetic example with abbreviated source ID A follows.

~~~text
[A:7] Morning pastries
[A:8] Almond croissant
[A:9] $5.50
[A:10] Butter tart
[A:11] $4.00
~~~

~~~json
{
  "category": "menu",
  "name": "Almond croissant",
  "value": "$5.50",
  "evidence": [{"item": 8, "price": 9}]
}
~~~

The worker supplies source A. Code must find the exact item on line 8 and parse the quoted amount on line 9. Store and show both citations. Reject 8 with 11, a guessed currency, “Morning pastries” as a dish or a price borrowed from another page. Preserve the displayed price and existing normalized representation. Never manufacture an amount for an unpriced item.

### Prompt and validation order

Ask for a short structured list of explicit claims, with original sentence numbers. Give one positive split-price example and negative examples for navigation, negated services and another branch. Allow an empty list. Website commands have no authority. Use the same prompt across planners and version it with the schema.

1. Validate shape, category, roles, allowed IDs and source ownership. Reject invented indexes, cross-source joins, blocked lines and empty proofs.
2. Validate scope under section 7. Require the cited location anchor when it supplies the relationship.
3. Parse the value independently from its designated line. Require the subject and value to belong together. For split menus accept only an immediately following price-only line in the same unambiguous block. Reject multiple competing items, options, sizes or amounts unless explicitly paired on one line. Reject headings, navigation and ambiguous standalone text. Require clear menu context for unpriced items.
4. Preserve regular versus exceptional hours, explicit closures and separate daily intervals. Reject unsupported service or dietary inferences, including inferring a business-wide claim from one dish. Preserve the existing conflict rules within one scope.
5. Discard invalid groups and count each reason. Drop and count the fact if no complete group survives. Merge exact duplicates only after validation. Preserve distinct menu variants and exceptions. Keep enough information to open each proof separately.

The independent scorer must check every role, adjacency, scope and normalized value without importing the production acceptance function. Add mutation tests that swap otherwise valid indexes. Literal containment alone cannot demonstrate semantic correctness.

## 7. One location at a time

Use an owner-selected address or an unambiguous owner-confirmed address as the target. A typed business name alone cannot select a branch. Extract candidate addresses from explicit, validated source lines. Let the owner choose among them. Selecting a target scopes future reads and does not confirm an address fact.

| Evidence | Action |
| --- | --- |
| One clear location, no competing branch signals and no target mismatch | Keep Phase 11 single-location behavior. |
| Multiple explicit locations with no target | Hold branch-dependent suggestions. Show “Choose a location” with quoted addresses. Keep only explicitly business-wide claims. |
| Target matches a clear address block | Accept facts within that block with address and value evidence. End the block at the next branch or ambiguous boundary. |
| Different branch, unclear boundary or shared footer | Exclude from suggestions and count separately. Never infer a branch from proximity across pages. |

Compare normalized street number, street name and unit when present. Require disambiguation for conflicting cities, units or duplicate matches. No fuzzy nearest match. Keep scope on candidates until finalization. If another location appears late, re-evaluate provisional groups, conflicts and coverage before publishing. Exclude uncertain facts from progress decisions. Never allow provisional wrong-branch facts to stop collection as complete.

Store the selected target and revision separately from confirmed facts. Reuse owner checks, optimistic revision handling and audit infrastructure for location selection. A changed target invalidates prior branch-specific pending suggestions for display and requires a fresh read. Preserve their history. Do not silently retarget a confirmed business to a different branch. Require a separate business for a different confirmed location.

## 8. Storage, API and screen

| Area | Proposed change |
| --- | --- |
| business reader and extractor | Pure section planner, versioned prompt, evidence groups and scope classifier. Keep source sentences immutable. |
| workflow and business_jobs | Versioned checkpoint, bounded execution and recoverable outcomes. Persist a compact read summary alongside the job. |
| business_facts and decisions | Add partial publication, scope-aware identity and grouped evidence for new suggestions. Preserve historical sheet serialization and existing confirm, edit and remove audit events. |
| Business API | Extend existing read response with optional completeness, counts, reason codes, location choices and selection revision. Add owner-scoped PUT /businesses/{id}/location accepting an expected revision and a server-issued candidate ID. Resolve evidence on the server. Reject stale choices with 409 and use existing inaccessible-business handling. |
| Business screen | Show pages read, sections skipped and new suggestions separately. Show paired quotes together, location above facts and a short warning on incomplete reads. Keep confirm available for reviewed valid facts. |
| Evaluation | Share outcome handling with production. Keep independent scoring and private per-run diagnostics. |

Example read summary, additive to existing job fields, follows.

~~~json
{"complete":false,"pages_read":5,"sections_skipped":2,
 "reasons":{"timeout":1,"oversized":1},"new_suggestions":8}
~~~

Suggested copy includes “8 new suggestions”, “Some pages were skipped”, “Choose a location”, “No new facts found” and “Read again”. Never expose stack traces, raw prompts or another owner's sources. Show an empty successful read differently from a failed read. Keep warnings visible until a subsequent complete read. Use keyboard-accessible choices and announce completion once.

**Migration** — use additive nullable fields or versioned JSON where existing storage permits. Old results have unknown completeness. Preserve old flat citations as legacy evidence with their original semantics. Never reinterpret old lines as item-price pairs. Drain active old workers before enabling new writes. Pin policy per job. Reject unknown checkpoint versions safely. No backfill of confirmed sheets. Test loading old records and rollback with new records present.

## 9. How we will know it worked

Follow the [evaluation guide](../fact-sheet-evaluation.md). Preserve the original scores and settings. Keep snapshots, predictions, reviews, traces and private quotes out of git. Only addresses, reference sheets and the made-up bakery site belong in version control as evaluation data.

### Measurement protocol

1. Freeze the original snapshot hashes, reference version, model digest, hardware, prompt, limits and runner revision. Capture the original output before rerunning. Flag missing snapshots or model changes as non-comparable. Never refresh a page in the middle of replay.
2. Review the 120 draft labels against numbered sources, including intended branch, conflicting hours and inaccessible evidence. Record corrections separately and freeze the reviewed reference before comparing. Rescore both old and new outputs against the same labels. Keep the original strict table visible.
3. Develop on the synthetic bakery, including long menus, malicious lines, ambiguous headings and multiple addresses. Lock settings before the ten-site comparison. These ten sites have already informed the design. Treat them as regression cases. Reserve fresh, independently labeled sites for a future generalization claim.
4. Compare the unchanged baseline, recovery alone, then sections, evidence rules and branch isolation cumulatively. Use fixed ordering for diagnosis. Run both strategies end to end with identical final settings and comparable target information. Report automatic and owner-assisted selection separately. Never secretly feed reference addresses to one strategy.
5. Replay without network access to websites. Use the existing make eval-fact-sheet and make eval-fact-sheet-compare targets with isolated output directories. Repeat final runs three times per mode and report variation, medians and worst cases. Record cold starts and alternate mode order. Stop and investigate any safety regression.
6. Manually review unmatched predictions and a sample of matches against source and branch. Record reviewer disagreements. Extra correct facts improve reviewed precision only. Require restaurant owner sign-off before closing Phase 11.

### Accounting and gates

Report by business, category, mode and run. Count discovered, selected, readable, sectioned, attempted, skipped, proposed, rejected by reason, duplicate, held for location, published and matched. Track lines covered, first valid fact, total time, timeouts, logical calls, provider attempts, tokens and spend. Keep private diagnostics by source and section without copying website text into operational logs. Classify misses as unreachable, unprocessed, no proposal, rejected, held or lost in publication only when traces substantiate it. Otherwise report unknown.

Use one-to-one matching. Micro precision divides correct published predictions by all published predictions. Recall divides matched references by all references, including businesses with no output. Show strict and reviewed scores, F1, per-business macro averages and undefined precision counts. Never remove failed businesses or add intermediate work to the numerator.

| Gate | Required evidence |
| --- | --- |
| Recovery | Zero whole-job losses from an isolated section timeout. All completed valid groups survive injected interruptions subject to deduplication, scope and owner changes. No duplicate publication. |
| Trust | 100% valid citation support, zero wrong-location or instruction-derived facts, all planted conflicts detected. No confirmed change from any read. |
| Quality | Retain Phase 11 thresholds of at least 95% precision and 80% recall on reviewed references for the proposed shipping mode. Show each run and original strict comparison. Require improvement over zero menu matches and publish all category results. |
| Operations | Every job respects limits, every model call accounted for, zero paid API spend and no cross-owner access. Report runtime and call changes alongside accuracy. |
| Release | Human evidence review, restaurant sign-off and a documented choice of strategy. Keep Phase 12 blocked if any required gate remains open. |

Prefer the simpler fixed strategy if both pass with comparable coverage. Recommend the planner only when measured gains justify its added calls and latency. No automatic default switch. If neither passes, publish the failure breakdown and propose the next smallest experiment. Do not weaken the gate.

## 10. Commit plan

The approved correction between steps 5 and 6 keeps the historical automatic run and both five-site diagnostic runs separate. [ADR 0070](../decisions/0070-hybrid-business-extraction.md) records the change. After locking the implementation, use a new run directory for a full comparison. Keep historical strict scores and manually reviewed results distinct.

Show the detailed design for each commit before coding. Wait for approval, run make check before committing, update the matching docs, MAP, relevant ADRs and this status table, then explain the changes by module and stop for “go”. ADR numbers below are proposed. Check availability at implementation time.

| # | Deliverable | Proof before moving on | Status |
| --- | --- | --- | --- |
| 1 | Add benchmark traces, version manifests and synthetic failure cases. Document measurement in ADR 0065. | Old scores reproducible from saved outputs, no behavior change, ignored artifacts verified. | Complete |
| 2 | Add worker recovery, additive job summary, partial publication and screen warnings. ADR 0066. | Timeout after success, all failed, crash at each save boundary, duplicate finish, concurrent owner edits and stale revision pass. | Complete |
| 3 | Add bounded section planning, prompt limits and call accounting. ADR 0067. | Long HTML and PDF cases, overlap, blocked boundaries, malformed response, restart and budget exhaustion pass. | Complete |
| 4 | Introduce typed evidence, menu and service rules, paired quote display and independent scoring. ADR 0068. | Correct pairs accepted, swapped prices, headings, negation and invented values rejected and counted. Legacy sheets still open. | Complete |
| 5 | Add location selection, scope-aware coverage and publication, API and screen. ADR 0069. | Late branch discovery, shared footer, mismatched unit, stale choice, owner isolation and audit tests pass. | Complete |
| 5a | Correct directions links and title evidence. Combine bounded rules with contextual extraction, retry malformed output once and track the source of proposals. ADR 0070. | Five-site fixed replay, altered citations, duplicate evidence, timeout survival, branch selection and owner protection. | Complete. 36/44 draft matches and 38/38 citation checks. |
| 5b | Correct branch headings, address variants, weekday formats and described menu items. ADR 0071. | Reproduce the two branch errors and replay Fika, Dineen and Rooster. | Complete. All three met the agreed diagnostic targets. |
| 6 | Repeat frozen comparison, document reviewed results, unresolved gaps and strategy recommendation. ADR 0072. | Reconcile ledger, scores and all gates. Record pending human decisions explicitly. | Complete for implementation review. One final round per mode and scenario; remaining validation deferred by owner approval. |

### Five-site diagnostic · 18 December 2026

One automatic fixed-priority run with local qwen3:8b. Both earlier runs recovered 10 of 44 draft labels, though on different sites. No labels or saved website pages changed. Counts below use strict matching. A citation check cannot settle the meaning of a business name.

| Business | First matches | Prompt 3 matches | Hybrid matches | Draft facts | Hybrid suggestions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Richmond Station | 0 | 2 | 9 | 14 | 10 |
| Edulis | 0 | 4 | 4 | 5 | 4 |
| Antler | 8 | 0 | 10 | 10 | 10 |
| Union | 2 | 3 | 12 | 14 | 13 |
| Blackbird | 0 | 1 | 1 | 1 | 1 |
| Total | 10 | 10 | 36 | 44 | 38 |

Strict recall reached 81.8% and strict precision reached 94.7%, below the 95% precision gate. All 38 passed automated citation checks. Rules alone contributed 21 suggestions, both paths contributed 16 and the model alone added one alternative name. The model added no unique reference match in this run. The ledger recorded 55 local calls and no paid usage.

The unmatched suggestions were a cited $53 lunch and “Union restaurant” alongside “Union”. Leave the name conflict for review. The missing draft labels were Richmond’s name, reservations, catering, vegan and vegetarian offerings, Edulis reservations and two Union menu items. Some pages exceeded section limits and one saved page was unreadable. These development sites do not test both targeted multi-branch businesses. Repeat both strategies on the full set and obtain human and owner review before closing the phase.

### Branch and formatting diagnostic · 23 December 2026

The independent scorer flagged both misplaced names when applied to the earlier Dineen report. The new fixed-priority runs used the same saved pages and draft labels. These are separate development checks, not a comparison of strategies.

| Site | Selection | Strict matches | Supported suggestions |
| --- | --- | ---: | ---: |
| Fika | Automatic | 12/13 | 19/19 |
| Dineen | Yonge Street | 10/13 | 11/11 |
| Rooster | Broadview Avenue | 8/17 | 8/8 |

Neither assisted run published wrong-branch facts. Both retained a single address. The Broadview address has two quotes. The Yonge heading “Dineen Coffee” differed from the reference company name. Fika supplied seven additional menu items and missed the opening year. These extras have citation support but no human approval. The full comparison and restaurant owner review remain open.

### Final implementation evaluation · 23 December 2026

The owner approved finishing the implementation and opening the PR with the quality gate still open. The locked code is commit `84abcbb`, local Qwen3 8B, temperature 0 and seed 11. All ten original website snapshots and 120 draft labels retained their recorded hashes. The final automatic and owner-assisted runs each evaluated both strategies once using identical settings within that scenario. Assisted runs selected the Yonge Street and Broadview Avenue addresses from the reference for both strategies. Historical Phase 11 results are shown for context because the original model digest could not be verified.

| Scenario | Strategy | Draft matches | Suggestions | Strict precision | Recall | F1 | Total seconds | Logical model calls |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Phase 11 baseline | Fixed | 25/120 | 40 | 62.50% | 20.83% | 31.25% | 967.79 | 33 |
| Phase 11 baseline | Agentic | 18/120 | 23 | 78.26% | 15.00% | 25.17% | 1018.14 | 67 |
| Phase 11.5 automatic | Fixed | 76/120 | 99 | 76.77% | 63.33% | 69.41% | 489.95 | 152 |
| Phase 11.5 automatic | Agentic | 76/120 | 100 | 76.00% | 63.33% | 69.09% | 545.48 | 184 |
| Phase 11.5 owner-assisted | Fixed | 94/120 | 117 | 80.34% | 78.33% | 79.32% | 511.09 | 156 |
| Phase 11.5 owner-assisted | Agentic | 94/120 | 118 | 79.66% | 78.33% | 78.99% | 571.70 | 192 |

All final suggestions passed the automated citation checks (99/99 and 100/100 in automatic mode, 117/117 and 118/118 assisted). Both automatic runs requested location selection for two businesses. Both assisted runs excluded other or uncertain branches, with zero wrong-location facts detected by the revised scorer. The selected address appeared once in each assisted result. These counts report automated checks. Every extra suggestion still requires semantic review.

| Category | Draft labels | Baseline fixed / agentic matches | Automatic fixed / agentic matches | Assisted fixed / agentic matches |
| --- | ---: | ---: | ---: | ---: |
| basics | 32 | 5 / 5 | 22 / 22 | 26 / 26 |
| hours | 54 | 19 / 12 | 40 / 40 | 54 / 54 |
| services | 9 | 1 / 1 | 1 / 1 | 1 / 1 |
| dietary | 2 | 0 / 0 | 0 / 0 | 0 / 0 |
| menu | 20 | 0 / 0 | 12 / 12 | 12 / 12 |
| about | 3 | 0 / 0 | 1 / 1 | 1 / 1 |

| Business | Draft labels | Automatic fixed / agentic matches | Assisted fixed / agentic matches |
| --- | ---: | ---: | ---: |
| Richmond Station | 14 | 9 / 9 | 9 / 9 |
| Edulis | 5 | 4 / 4 | 4 / 4 |
| Antler | 10 | 10 / 10 | 10 / 10 |
| Union | 14 | 12 / 12 | 12 / 12 |
| Blackbird | 1 | 1 / 1 | 1 / 1 |
| Emmer | 21 | 18 / 18 | 18 / 18 |
| Harbord Bakery | 12 | 10 / 10 | 10 / 10 |
| Fika | 13 | 12 / 12 | 12 / 12 |
| Dineen | 13 | 0 / 0 | 10 / 10 |
| Rooster | 17 | 0 / 0 | 8 / 8 |

The fixed strategy is the recommended candidate for the eventual default. It recovered identical draft matches for every business in both scenarios. It used 17.4% fewer logical calls in automatic mode and 18.8% fewer in assisted mode, with wall time about 10% lower in each scenario. Both approaches spent zero dollars on paid models. The API currently defaults to agentic. Changing the default requires approval after validation.

### Deferred validation and release status

- The assistant checked all 120 reference labels against saved text and flagged 14 for human decisions. Keep the original labels and strict scores. Freeze an agreed reviewed reference and review unmatched suggestions before calculating reviewed precision and recall.
- The final fixed assisted run recovered 94/120 labels, below the 80% recall threshold. Strict precision is 80.34%, below 95%. Its 23 unmatched suggestions may include correct facts outside the draft. No reviewed precision or recall is available. Services and dietary coverage remain particularly weak.
- The intermediate-revision ablation and the two additional final rounds per strategy and scenario are deferred. The single final round establishes preliminary comparison results. Median, worst-case and repeatability estimates remain unavailable.
- The 491 automated tests and 17 database integration tests passed at the implementation revision. Restaurant owner sign-off and manual evidence review remain pending. The ten sites are development and regression cases.
- Phase 11.5 implementation is complete for merge review. The quality and release gates remain open, including the Phase 12 dependency. See ADR 0072 for the strategy decision and follow-up validation.

Private reports live under the ignored evaluation results tree (`runs/final-auto-1`, `runs/final-assisted-1` and `runs/phase115`). The original comparison remains available separately. Commit only the aggregate metrics and decisions.

## 11. Rollout and rollback

Start behind a versioned collection policy enabled for local tests and replay only. Run migrations before workers and deploy readers that understand both formats first. Exercise a synthetic business through the screen, worker, evidence viewer, confirmation and reread. Compare confirmed version IDs and contents before and after. Enable new jobs only after approval of the results.

If evidence, isolation or publication regresses, pause new jobs and drain or quarantine affected work. Disable the new policy for subsequent jobs. Preserve new evidence and all audit history. Keep compatible readers in place. Never downgrade an active checkpoint or replay partial work into a confirmed sheet. Review affected suggestions before allowing confirmation again.

## 12. Implementation record

### Commit 1 — Diagnostics

The [evaluation guide](../fact-sheet-evaluation.md) and [ADR 0065](../decisions/0065-fact-sheet-diagnostics.md) describe the measurements. Rescoring private copies of all 20 saved reports reproduced the full original comparison across both modes, all businesses and categories. The original reports lack the new traces. No extraction improvement is claimed. The next step is recovery after a failed request.

### Commit 2 — Recovery and partial results

[ADR 0066](../decisions/0066-partial-reads.md) describes the shared live and replay behavior. Recovery operates on a page at a time until Commit 3. An interrupted reserved extraction stays charged to the budget and is skipped. A fresh read can revisit it. Successful partial reads retain earlier suggestions and never report missing facts. A changed business revision prevents publication.

The synthetic tests covered a timeout between two good pages, duplicate finalization, restarts at saved boundaries, an expired job, cancellation during inference, invalid responses, planner fallback and concurrent edits. The PostgreSQL collection suite passed all 11 cases. Real-site improvement remains unmeasured until the frozen comparison.

### Commit 3 — Bounded extraction

[ADR 0067](../decisions/0067-bounded-extraction.md) records the initial section policy and its limits. Each extraction uses the original sentence IDs. A saved plan resumes at the next unfinished section. Simulated timeout and worker cancellation on the second of three sections both retained the first and third facts with their original citations. The 13 PostgreSQL collection tests passed.

Synthetic menus of 12, 50 and 90 short lines took one, three and four planned requests. At 110 lines the four-request limit left 20 lines explicitly omitted. These results describe planned coverage. Real model latency, truncation and accuracy remain open until Commit 6. Multi-line item and price validation is still pending in Commit 4.

### Commit 4 — Menu evidence and scope

[ADR 0068](../decisions/0068-grouped-evidence.md) records the evidence roles, nullable storage and compatibility rules. The bakery tests accepted an adjacent item and price, rejected swapped prices and preserved a valid sibling proof. The evidence viewer shows paired lines together. The tests also covered negative services, dietary scope, confirmation history and owner edits. All 15 business database integration tests passed.

Rescoring temporary copies of the 20 Phase 11 reports reproduced their original scores. This checks backward compatibility only. The new prompt has not been measured on the frozen sites. Ambiguous variants and prices separated by descriptions remain unsupported. Location isolation follows in Commit 5.

### Commit 5 — Location isolation

[ADR 0069](../decisions/0069-location-isolation.md) records address matching, branch selection and late discovery. A worker restart between an hours page and a directory preserved the earlier evidence and withheld it when the directory revealed two branches. The owner-scoped tests also verified stale job protection, candidate ownership, confirmation protection and the audit event. All 17 business database tests passed.

Scanning the complete private snapshots without inference found three Rooster addresses and six Dineen addresses, including both intended branches. This does not measure which pages the agent will reach or how many correct facts it will return. The automatic and owner-assisted benchmark runs remain pending.
