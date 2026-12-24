---
title: "ADR 0063: Review the business fact sheet in the existing app"
summary: Separate draft review, source inspection and confirmation history in one workspace.
status: accepted
updated: 2026-12-17
---

# ADR 0063: Review the business fact sheet in the existing app

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Owners need to understand disagreements, check evidence and see which facts are currently in use while a reading job can continue after they leave.

## Options considered

1. Use separate pages for every step and restart the flow on later visits.
2. Keep a single business workspace with Fact sheet, Sources and History tabs.

## Decision

Use the second option. Recover the latest job from Postgres and poll while it is active. Show completed source activity and keep raw site text in a plain-text evidence panel. Offer a choice between cited alternatives or an owner-supplied value in a single transaction. Show missing information separately from blocking disagreements.

## Consequences

The browser stores only the selected business ID for the tab. A stale revision requires a refresh before another change. The confirmation dialog warns when pending suggestions will be dismissed. Prior versions remain read-only. On phones the shared navigation opens in a drawer.
