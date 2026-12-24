---
title: "ADR 0072: Fact sheet collection strategy and validation status"
summary: Recommend fixed collection with hybrid extraction as the candidate default, with quality and release validation pending.
status: accepted
updated: 2026-12-23
---

# ADR 0072 — Fact sheet collection strategy and validation status

## Context

Phase 11.5 introduced bounded extraction, recovery, verified evidence, branch isolation and hybrid rules plus model extraction. The final comparison used the same ten private snapshots and 120 original draft facts with local Qwen3 8B. Each strategy ran once in automatic mode and once with identical owner-assisted information.

## Options considered

1. Fixed page priorities with hybrid extraction.
2. Agentic page selection with the same hybrid extraction.

## Decision

Recommend fixed page priorities as the candidate default. Both strategies recovered 76/120 original draft facts automatically and 94/120 with the selected branch information. The fixed strategy used 152 versus 184 logical calls automatically and 156 versus 192 with assistance. The fixed runs took 490 and 511 seconds compared with 545 and 572 seconds for agentic. All final suggestions passed automated citation checks and the revised scorer detected zero wrong-location facts. Paid model usage was zero.

The existing API default is agentic pending a reviewed release decision. Retain both modes for evaluation. The owner approved ending implementation work and preparing the PR with validation deferred.

## Consequences

The [phase evaluation](../phases/phase-11.5-extraction-reliability.md#final-implementation-evaluation--23-december-2026) preserves the strict results and limitations. The original draft labels require human review. The 95% precision and 80% recall gates remain open, along with restaurant owner sign-off, intermediate-revision comparisons and additional repeat runs. The final fixed assisted run has 80.34% strict precision and 78.33% recall. Its 23 unmatched suggestions need review. Keep Phase 12 blocked pending the required release evidence. A merge records the implemented work and its known limitations.
