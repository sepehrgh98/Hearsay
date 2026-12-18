---
title: "ADR 0066: Keep verified work after an incomplete read"
summary: Record skipped pages, resume reserved work safely and protect confirmed sheets during partial publication.
status: accepted
updated: 2026-12-17
---

# ADR 0066 — Partial website reads

## Context

A model timeout previously failed the entire run. Publishing every surviving job as complete would supersede pending suggestions and report missing facts even when the relevant page was skipped.

## Decision

Extend the existing [Postgres checkpoint](0062-collection-recovery.md) with the starting business revision, an in-flight call marker, skipped-page counts and nullable completeness. Keep the existing job status values. The API exposes only the summary alongside existing progress fields. Older terminal rows have unknown completeness. Drain old workers before switching versions. An old running job without a starting revision cannot publish.

Reserve before inference. On restart an unreserved saved page is ready to extract. An interrupted extraction consumes its reservation and is skipped. An interrupted planner falls back to fixed ordering. Retain the original start time, page count and model count. Never add a synthetic ledger call for a reservation that might not have reached the provider. Record cancellation when an observed call is interrupted by the running process.

Recover from transient provider failures and exhausted response validation on individual pages. A successful extraction that finds nothing is usable. Unreadable pages and pages containing only blocked text do not count as successes. Skips do not increment the three-page no-progress count. A job-wide timeout reloads the last durable checkpoint before publication. Limits with unfinished work produce an incomplete read.

Lock the owner-scoped business and job in one transaction. Reject a changed revision. Publish at most once. Before the first confirmation merge into the draft. After confirmation merge matching pending evidence and retain other pending suggestions. Respect prior decisions and do not infer missing facts from partial reads. A complete read retains the Phase 11 reconciliation rules. When every page fails, leave the sheet and suggestions alone.

## Consequences

A conservative skip can leave one page unprocessed after a crash. A fresh read gives it another chance. The same worker finalization runs in the benchmark's isolated database. Reports distinguish completed partial reads from failures. No schema migration, automatic confirmation or paid fallback is needed.
