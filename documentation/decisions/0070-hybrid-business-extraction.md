---
title: "ADR 0070: Verify rule and model proposals together"
summary: Recover predictable business facts even when a local model returns unusable output.
status: accepted
updated: 2026-12-18
---

# ADR 0070 — Hybrid business extraction

## Context

In two five-site diagnostic runs the fixed reader matched ten of 44 draft facts each time. Different businesses lost facts. One malformed model response erased an entire set of otherwise readable schedules. A generic directions link also caused a single restaurant to be treated as a chain.

## Decision

Run bounded rules once per page plan before the first model reservation. Reuse the numbered lines, instruction screening, citation checks and address binding for both paths. Persist the rule results with the plan when reserving a call. Resume from that checkpoint. A timeout or invalid answer leaves those results available for partial publication. A changed business revision still prevents publication.

Recognize literal contact details, street addresses, explicit schedules and simple prices. Append a short HTML title after existing lines for name evidence. Only a homepage title can supply a new name this way. Ignore navigation headings. Read directions links early and require stronger evidence to infer branches, as described in [ADR 0069](0069-location-isolation.md).

Merge identical evidence once. Join adjacent lunch or brunch and dinner schedules only after selecting eligible evidence for the same day, document and address anchor. Keep separate intervals with their own citations. Preserve conflicting alternatives. Skip exceptional schedules and incomplete continuations. These rules cover explicit patterns and cannot establish the meaning of every heading.

Prompt version 4 gives the local model more responsibility for context. An empty list is valid. A mixed list keeps valid entries. If every entry is malformed, the existing Ollama repair attempt supplies a format hint. A second failure is counted and skipped. Both attempts remain one logical ledger call. No extra planner, paid provider or background service is introduced.

## Consequences

Rules can recover clear values on model failure but can also match unrelated text. Review extra facts separately. The evaluation records both sources of a proposal, keeps model attempts distinct and checks citations independently. A combined schedule requires evidence for every interval. The five development sites cannot establish general performance. Keep the initial reports and evaluate both strategies again with the same locked settings before making a recommendation.
