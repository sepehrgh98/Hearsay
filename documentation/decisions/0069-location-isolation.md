---
title: "ADR 0069: One business location per sheet"
summary: Bind facts to address evidence before merging and let owners select one verified location.
status: accepted
updated: 2026-12-18
---

# ADR 0069 — One business location per sheet

## Context

The Phase 11 fixed run credited literal quotes even when eleven predictions described other Rooster branches. Matching a value to its sentence cannot establish which address it describes. A directory can also appear late in a read.

## Decision

Scan the immutable numbered source for explicit street addresses in code. Reject possible instructions. Keep up to 100 distinct candidates with a server-issued ID, exact label, citation and normalized key. Compare street numbers, street names, common suffixes, directions and units. A missing unit cannot match an explicit unit. Conflicting known cities cannot match. Prefer a qualified address over an otherwise identical unqualified label. Never use a fuzzy match, a link title or the business name to select a branch.

Use an owner selection or a single parseable confirmed address. Each [evidence group](0068-grouped-evidence.md) may carry a location citation from the same source. Scan back at most 16 sentences from the value or menu item. Stop at instructions, recognized branch headings, footer markers or another address. A run of consecutive addresses is a directory. Do not use its last address to assign subsequent hours. A shared statement must explicitly apply to all branches or clearly describe a company founding year.

Keep provisional evidence separate until filtering. Reconsider earlier proofs whenever the worker discovers new branch evidence and again before publication. Merge only eligible facts. The planner sees selected and explicit business-wide facts. Prioritize discovered location links and keep unresolved work out of planner coverage. A single-location site without competing signals retains ordinary publication. On a multi-location site, hold uncertain facts, exclude other branches and publish only eligible evidence. Apply [partial read protections](0066-partial-reads.md) when the location is unresolved.

Add location metadata to the business. Version 4 job checkpoints pin the location revision and preserve provisional evidence across restarts. Drain older workers before deployment. Started pre-location jobs require a fresh read. Under the owner-scoped business lock, verify the expected revision, candidate ID and original line before recording the selection and audit event. Keep the address out of audit metadata. A changed business or location revision prevents stale publication. Retire previous pending suggestions and reader-created unconfirmed rows on selection or first discovery of multiple branches. Preserve owner entries, edits, source history and confirmed versions. The owner must read again after choosing. A confirmed business with a known branch cannot switch to a different branch.

### Discovery links

Prioritize a “Find Us” link for reading. A single shop can use this label for directions, so it cannot establish multiple branches by itself. Keep stronger directory signals such as “Our locations” and distinct addresses. Ignore appended page titles when discovering address candidates. Reconsider provisional facts if a later page reveals multiple branches.

## Consequences

Conservative matching can withhold legitimate details on pages with no address, unusual postal formats or long gaps. The text heuristics cannot recover missing visual structure. Location selection is separate from confirmation. Evaluate automatic discovery and simulated owner selection independently on the same graphs, and review ambiguous cases before release.
