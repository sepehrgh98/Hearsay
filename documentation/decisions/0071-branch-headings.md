---
title: "ADR 0071: Branch headings and address evidence"
summary: Check names against the following street address and combine compatible address forms after location selection.
status: accepted
updated: 2026-12-23
---

# ADR 0071 — Branch headings and address evidence

## Context

The assisted Yonge Street replay returned two names from the next branch at 199 Bay Street. Both names occurred immediately before its address. The worker and scorer had looked only at earlier addresses. A separate Broadview replay produced short and extended forms of the same address.

## Decision

When a proposed business name is immediately followed by a recognized street address, bind the name to that address. Withhold the association for consecutive directory addresses. Keep both the name and address citations. Other facts retain the bounded backward search in [ADR 0069](0069-location-isolation.md). The scorer independently checks the direction and the reference street. A name attached to the preceding address fails even if both quotes are genuine.

After location selection, group address suggestions by normalized street and unit. Keep conflicting cities, recognized provinces and postal codes separate. Retain the shortest quoted form and combine the supporting citations from compatible variants. Owner selections and confirmed versions remain unchanged.

## Consequences

This handles adjacent headings on text pages. It does not reconstruct the visual reading order of columns or recover missing address lines. A citation match alone cannot establish correct ownership. Retain the old outputs and check them against the revised scorer before accepting new results.
