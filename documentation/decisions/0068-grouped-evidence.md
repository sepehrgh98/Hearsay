---
title: "ADR 0068: Verify related menu lines together"
summary: Store independently verified item and price pairs while retaining flat citations and older confirmed versions.
status: accepted
updated: 2026-12-17
---

# ADR 0068 — Grouped business evidence

## Context

A sentence with a product name and a separate price line cannot each establish the whole claim. Simply searching for a number elsewhere in the source would allow prices to move between dishes. A quoted word such as “vegan” can also describe a single dish.

## Decision

Version 2 of the extraction prompt accepts ordinary sentence IDs or item and price roles. The worker supplies the source. Code checks the original indexes against the section, instruction detector and overlap rules in [ADR 0067](0067-bounded-extraction.md). For a two-line price the first line must name the item and the next line must contain the complete quoted price alone. Reject ambiguous options, competing prices, navigation and recognized headings. Never supply a missing currency code. An unpriced name requires an immediately preceding recognized menu heading and must not be followed by a price.

A pair is one proof. Sibling pairs are alternatives. Discard failed pairs individually and reject the proposal if none survive. Preserve the Phase 11 one-line rules for ordinary citations. Require an explicit statement for service or dietary availability and preserve negative meaning. Keep unsupported schedule formats out of the weekly schedule.

Store a list of line or item-price objects on new validated facts. Flatten only successful groups into citations. Keep distinct groups when equivalent facts merge. The nullable JSONB column on business_facts is added during database initialization. The existing JSON suggestion and version records carry the same structure. Omit absent groups when serializing legacy and owner rows so comparisons remain stable. No historical backfill. Owner edits replace website evidence with their owner source. Retain the existing audit path.

## Consequences

The screen opens both lines together. The independent scorer checks source, adjacency, roles, normalized amounts, currency and scope. Rejected group counts are separate from rejected proposal counts. Reviewers still need to check meaning. Text-only heuristics can miss unfamiliar headings, menu formats or visually aligned columns. Ambiguous options, prices separated by descriptions and branch selection are outside this decision.
