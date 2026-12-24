---
title: Fact sheet evaluation
summary: How to capture websites safely, check the draft references and compare the two collection strategies locally.
status: guide
updated: 2026-12-23
---

# Fact sheet evaluation

Use the project root, an active local Ollama server with `qwen3:8b`, and a test Postgres URL in `FACT_SHEET_DATABASE_URL`. The test role needs permission to create schemas. Each run drops only its own generated schema. An interrupted process can leave a temporary schema behind.

## Corrective replay

Keep the initial five automatic cases under `auto-1`. Use `correction-1` for the separate five-site diagnostic with prompt version 3. Verify original snapshot fingerprints before appending the title in memory. Reports with `numbered_titles` reconstruct those lines for citation checks. Older reports keep their original sentence lists. Never pool different prompts or revisions into one comparison. Once settings are locked, start a fresh full series. Draft labels and owner review remain separate.

## Hybrid extraction

Keep version 4 diagnostics in `hybrid-1`. Use automatic mode with no reference address. The rule pass covers only planned evidence. Each page records rule counts and hashes of category, name and citation mapped to rules, model or both. These identify contributions before publication. Count unique published facts separately. A successful format repair counts as two attempts within one ledger call. A rule match can survive a failed model request. Check every interval against the saved evidence and review any unmatched prediction manually.

## Branch and formatting diagnostic

Run Fika in automatic mode and Dineen and Rooster in a separate owner-assisted directory. Use fixed priorities and the frozen pages. Keep the original reports. Rescoring the original assisted Dineen output must flag both Bay Street names attributed to Yonge Street. Check the short and long Broadview address quotes, validate all menu names against their descriptions and count any extras separately from draft matches. Never pool automatic and assisted scores.

## Final Phase 11.5 reports

The locked automatic and owner-assisted comparisons are in the ignored run directories `final-auto-1` and `final-assisted-1`. Each contains ten reports per strategy, the configuration manifest, a comparison JSON and per-business review files. The results in the phase document use the original draft references. The assistant's label review and session checklist are under `runs/phase115`. Resolve the flagged labels and review unmatched predictions before reporting reviewed scores. The approved implementation closeout defers remaining repeated runs and intermediate-revision comparisons.

## Capture and review

1. Run `make eval-fact-sheet-snapshot`. The reader captures up to 25 pages per site using the Phase 8 pinned transport and robots rules. Existing files are kept. Preserve them before starting a new collection.
2. Run `make eval-fact-sheet MODE=review`. Open `backend/evals/results/fact_sheet/reference-review.html` locally to inspect the labels and cited text. Recheck locations, title references and sentence positions after any new capture. Live pages can move or disappear.
3. Freeze the reference sheets before inference. The original sample includes addresses, contact information, daily hours, selected prices and services. It does not enumerate every menu item. Blackbird’s external menu is out of scope. Dineen targets Yonge Street and Rooster targets Broadview Avenue.

## Replay and compare

```sh
make eval-fact-sheet MODE=deterministic ARGS="--run trial-1"
make eval-fact-sheet MODE=agentic ARGS="--run trial-1"
make eval-fact-sheet-compare ARGS="--run trial-1"
```

Run sequentially. Add `ARGS="--run trial-1 --business antler"` to isolate a case. Completed results are reused by mode. Choose a new run name to repeat an experiment or change configuration. This replaces the refresh flag. The input digest checks local snapshot bytes, gold bytes and model name. Generated reports and full snapshots are ignored. The benchmark uses loopback Ollama with temperature 0 and seed 11 and disables tracing during inference. A fixed seed cannot guarantee identical results across hardware, model revisions or randomized prompt boundaries.

Each replay starts at the homepage and follows only links in the frozen graph. The replay reader has no live fetch fallback. Both strategies use the same LangGraph workflow, limits, extractor and validation. For cost accounting, the ledger measures logical calls, including any provider retries. Timings cover local inference and collection work, excluding snapshot downloads. First fact time and precision are undefined for runs with no validated facts. Macro means omit undefined values. Each weekly day counts separately and a split day needs all its intervals.

## Comparing branch selection

Use separate run names for automatic collection and simulated owner selection. The default collector receives no reference address. With `--owner-assisted`, the runner supplies only the reference location as the simulated owner target for labeled cases. Rooster and Dineen have targets. All other cases follow the ordinary path. No expected facts are sent to a model. Apply the flag to both modes. Mixing scenarios in a run is rejected.

~~~sh
make eval-fact-sheet MODE=deterministic ARGS="--run assisted-1 --owner-assisted"
make eval-fact-sheet MODE=agentic ARGS="--run assisted-1 --owner-assisted"
make eval-fact-sheet-compare ARGS="--run assisted-1"
~~~

The independent scorer checks each anchor against the same source, the value position, intervening boundaries and the intended address. Wrong and unverified predictions remain in the denominator and receive no credit. Inspect `wrong_location`, `unverified_location`, `selection_required` and `correctly_excluded`. The last counter counts withheld proofs independently identified as belonging to another reference branch. A business can contribute several proofs. The worker's `location_counts` describe classification decisions. Historical reports retain their original scoring. Review unlabelled or ambiguous cases manually.

## Reading the diagnostics

Use the same run name for both modes and comparison. New files live under `backend/evals/results/fact_sheet/runs/trial-1/`. The Phase 11 originals remain in the parent results area. Each run records the Git revision, tracked backend changes fingerprint, system architecture, local Ollama model digest, settings and prompt hashes in `manifest.json`. Each case records separate snapshot and gold fingerprints. Start from a clean checkout for reproducibility.

- In each business report, `trace.pages` shows blocked and submitted sentence counts, proposals, acceptances, normalized facts, rejections and duplicates. One accepted weekly schedule can expand to several facts. An interrupted page can lack outcome counts.
- Each page now contains `sections`. The zero-based call index links each section to `trace.calls`. The range from `start` through `end - 1` includes context. Only positions from `fresh` onward count toward unique submitted lines. Character counts include the original line numbers. The manifest records the section policy. Use a fresh run name for this version. This includes the planner and extractor, prompt and system character counts, attempts, retries, elapsed milliseconds and error types. The existing ledger rows supply tokens, latency, cost and success when available. A cancelled request may have no ledger row.
- In the comparison, each business has a stages summary. Replay now uses the worker’s publication path in a temporary schema. Check `complete` and `skipped` alongside the stop reason. A partial success contributes verified predictions to the score. An isolated timeout no longer discards earlier results. A failed job gets zero prediction credit even when a supported match survives in its checkpoint.
- A rejection is attributed only for the same source, category, name, value and sentence IDs. A different spelling or structured reference can leave the cause unknown. A timeout is attributed only to a matching section. Evidence with no matching request is marked `outside_processed_sections`. Check omitted and oversized counts before attributing it to an extraction error. They cannot establish what the model would have extracted from another page.

Keep all outputs, including hashes and review files, private. Old reports still score without stage measurements.

## Checking paired evidence

For each new menu prediction review each group separately. For example, `{"item":"[A:11]","price":"[A:12]"}` means both lines from source A are needed together. A second group is independent evidence. The scorer verifies the flat citation list against the groups, checks the direction and distance between roles and parses amount and currency separately from production code. Review the nearby text for headings, competing products and location. Flat Phase 11 reports retain the original scoring path.

Compare `rejected_groups` with `rejected` in each business report. A proposal with a valid pair and a swapped pair contributes one failed group and one accepted proposal. A proposal with no surviving pair contributes a rejected proposal as well. Do not sum these counters. Use a new experiment name for the version 2 prompt.

## Review and interpretation

The local `comparison.json` includes aggregate, category and business results. The scorer normalizes formatting independently, pairs facts one-to-one and checks every cited line. It distinguishes missed pages from pages read without a match. Rejection totals identify possible causes but cannot attribute a specific missing fact to a model or validator without more evidence.

Inspect the local `*.review.json` files. Unmatched predictions start uncredited. Reviewers may record a decision by token in the local `reviews.json` and rerun comparison. For example:

```json
{"example-token": {"correct": true, "support": true}}
```

A literal match is necessary but does not establish that the item is a business fact. Mark unsupported interpretations with `support` false. Do not grant recall credit to extra predictions. Precision is the fraction of predictions verified as correct. Recall is the fraction of reference facts found. F1 combines the two. No-output jobs contribute zero recall. Failed jobs retain intermediate results locally for diagnosis and publish nothing. Legacy reports lack completeness metadata. Rescoring them cannot simulate recovery or discover facts on pages the original run never reached. Human verification and a restaurant owner’s approval are required before declaring the quality gate met.
