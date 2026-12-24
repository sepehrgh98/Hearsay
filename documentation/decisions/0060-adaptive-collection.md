---
title: "ADR 0060: Bounded adaptive page selection"
summary: A planner may select discovered links while code enforces limits.
status: accepted
updated: 2026-12-17
---

# ADR 0060: Bounded adaptive page selection

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Business sites vary. A link to holiday hours can become important after the reader discovers an exception to regular hours.

## Options considered

1. Always crawl in fixed priority order.
2. Let one planner choose from the reader’s pending links based on missing facts and disagreements.

## Decision

Support both paths through the same reader. Introduce a LangGraph planner in commit 4. Code owns link eligibility, request safety, evidence validation, progress checks and resource limits. The owner resolves disagreements.

## Consequences

Planning adds model calls and can miss evidence by stopping early. Compare coverage, precision, time and cost against fixed priorities on identical snapshots. Keep fixed priorities available as a fallback.
