---
title: "ADR 0064: Compare collection strategies on frozen website graphs"
summary: Control source drift and separate sampled reference recall from evidence support.
status: accepted
updated: 2026-12-17
---

# ADR 0064: Compare collection strategies on frozen website graphs

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Live sites change between runs. A planner can save requests while skipping evidence. A reference sample cannot establish whether every additional extracted fact is wrong.

## Options considered

1. Run each strategy on the live site and count every unmatched prediction as incorrect.
2. Replay the same bounded graph, compare one-to-one against frozen reference facts and inspect unmatched predictions separately.

## Decision

Use the second approach. Capture breadth first using the production reader. Keep source text, raw results and review material outside Git. Commit only public addresses, reference facts and the fictional fixture as dataset material. Select one location for multi-location businesses. Count disallowed reads and expose links outside the 25-page snapshot. Replay offline with a fixed local model, seed and temperature, using fresh Postgres schemas and ledger attribution.

## Consequences

Timing excludes live downloads. The replay cannot choose pages outside the frozen graph. Report precision conservatively while extra predictions await review. Measure recall over the reference sample. A failed job contributes no published facts. Human review and restaurant sign-off remain separate requirements. No new default is selected from provisional measurements.
