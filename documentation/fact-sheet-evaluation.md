---
title: Fact sheet evaluation
summary: How to capture websites safely, check the draft references and compare the two collection strategies locally.
status: guide
updated: 2026-12-17
---

# Fact sheet evaluation

Use the project root, an active local Ollama server with `qwen3:8b`, and a test Postgres URL in `FACT_SHEET_DATABASE_URL`. The test role needs permission to create schemas. Each run drops only its own generated schema. An interrupted process can leave a temporary schema behind.

## Capture and review

1. Run `make eval-fact-sheet-snapshot`. The reader captures up to 25 pages per site using the Phase 8 pinned transport and robots rules. Existing files are kept. Preserve them before starting a new collection.
2. Run `make eval-fact-sheet MODE=review`. Open `backend/evals/results/fact_sheet/reference-review.html` locally to inspect the labels and cited text. Recheck locations, title references and sentence positions after any new capture. Live pages can move or disappear.
3. Freeze the reference sheets before inference. The original sample includes addresses, contact information, daily hours, selected prices and services. It does not enumerate every menu item. Blackbird’s external menu is out of scope. Dineen targets Yonge Street and Rooster targets Broadview Avenue.

## Replay and compare

```sh
make eval-fact-sheet MODE=deterministic
make eval-fact-sheet MODE=agentic
make eval-fact-sheet-compare
```

Run sequentially. Add `ARGS="--business antler"` to isolate a case. Completed results are reused by mode. Use `ARGS="--refresh"` for a deliberate rerun after changes to the code, prompts or model. The input digest checks local snapshot bytes, gold bytes and model name. Generated reports and full snapshots are ignored. The benchmark uses loopback Ollama with temperature 0 and seed 11 and disables tracing during inference. A fixed seed cannot guarantee identical results across hardware, model revisions or randomized prompt boundaries.

Each replay starts at the homepage and follows only links in the frozen graph. The replay reader has no live fetch fallback. Both strategies use the same LangGraph workflow, limits, extractor and validation. For cost accounting, the ledger measures logical calls, including any provider retries. Timings cover local inference and collection work, excluding snapshot downloads. First fact time and precision are undefined for runs with no validated facts. Macro means omit undefined values. Each weekly day counts separately and a split day needs all its intervals.

## Review and interpretation

The local `comparison.json` includes aggregate, category and business results. The scorer normalizes formatting independently, pairs facts one-to-one and checks every cited line. It distinguishes missed pages from pages read without a match. Rejection totals identify possible causes but cannot attribute a specific missing fact to a model or validator without more evidence.

Inspect the local `*.review.json` files. Unmatched predictions start uncredited. Reviewers may record a decision by token in the local `reviews.json` and rerun comparison. For example:

```json
{"example-token": {"correct": true, "support": true}}
```

A literal match is necessary but does not establish that the item is a business fact. Mark unsupported interpretations with `support` false. Do not grant recall credit to extra predictions. Precision is the fraction of predictions verified as correct. Recall is the fraction of reference facts found. F1 combines the two. No-output jobs contribute zero recall. Failed jobs retain partial results locally for diagnosis and publish nothing. Human verification and a restaurant owner’s approval are required before declaring the quality gate met.
