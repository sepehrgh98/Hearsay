---
title: "ADR 0067: Bounded business extraction requests"
summary: Split a source into consecutive sections with original sentence IDs and checkpoint every extraction.
status: accepted
updated: 2026-12-17
---

# ADR 0067 — Bounded business extraction requests

## Context

The original extractor submitted an entire page. A slow generation could discard all evidence from a large menu. [Partial read recovery](0066-partial-reads.md) protected other pages. We also need to keep successful work within a page.

## Decision

Plan deterministic sentence ranges inside the worker's page evaluation. Keep the selected source immutable. A section has an inclusive start, a first fresh sentence and an exclusive end. Up to two earlier sentences may supply context. Every proposal must cite only submitted IDs and at least one fresh sentence. The Phase 11 independent value checks still apply to every citation. The agent receives the existing randomized untrusted page wrapper.

Prefer visible menu headings and explicit branch or page labels near a split. Keep a following price with its item when space permits. Block suspicious lines before submission and reset overlap at blocked or oversized lines. These are text heuristics. The stored sentences do not retain original HTML structure or physical PDF boundaries.

Start with 24 lines or 3,000 numbered characters per request and four logical extractions per page. A single longer line can run alone. Estimate capacity conservatively from UTF-8 bytes including the rendered system and user envelopes and response schema, plus 512 tokens for chat formatting and 1,024 for output. Skip a line that cannot fit. Keep any smaller configured generation limit. The extraction limit travels in the call context and applies to Ollama retries. Shared client options stay unchanged.

Store policy version, source fingerprint, ranges and ordered outcomes in the existing job checkpoint. Outcomes count completed ordinals. Save the next reservation before inference and the outcome, merged facts and rejection counts together afterwards. Resume a reserved section without an outcome by marking it interrupted and advancing once. Recheck the source fingerprint. Older reservations without a section plan retain the whole-page recovery rule. Evaluate progress once per page. Retain the 25-page, 50-call and 900-second limits.

## Consequences

More, shorter requests can increase total time and consume the call budget sooner. A 110-line synthetic menu of short items covered 24, 46, 68 and 90 unique lines after successive calls. The remaining 20 were reported as omitted. This experiment measures coverage only. The frozen comparison will measure quality and runtime. Any skipped work produces incomplete coverage and retains the partial publication protections.
