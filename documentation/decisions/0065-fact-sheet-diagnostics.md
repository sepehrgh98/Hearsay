---
title: "ADR 0065: Isolated replay diagnostics"
summary: Measure extraction losses without changing collection decisions or overwriting baseline scores.
status: accepted
updated: 2026-12-17
---

# ADR 0065 — Isolated replay diagnostics

## Context

Phase 11 counted final predictions. A failed job could retain useful work internally while publishing nothing. Aggregate rejections could not identify which reference fact was affected.

## Decision

Extend the [frozen comparison](0064-frozen-collection-eval.md) with named run directories and a manifest. Replay observes extraction before merging, counts provider attempts separately from ledger calls and records outcomes by source. A rejection fingerprint covers category, name, value and sentence IDs. Match it only within its source. Keep the scorer independent of production validation.

Preserve existing scoring and failed-job denominators. Count a supported reference match retained in a failed checkpoint as lost during publication, with zero prediction credit. Keep unexplained misses unknown. Avoid storing prompts, raw responses or exception messages in traces.

## Alternatives and consequences

Reconstructing proposals after merging loses duplicates and rejects. Saving entire provider exchanges would retain unnecessary website text. Narrow diagnostics retain less information, so some misses remain unexplained. Fingerprints may reveal predictable values through guessing. Keep them private alongside the reports. Historical reports cannot supply missing counters retroactively.
