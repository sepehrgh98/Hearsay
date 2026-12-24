---
title: "ADR 0059: Limit website reads to the owner’s site"
summary: User-supplied URLs and redirects can lead to private services or unrelated sites.
status: accepted
updated: 2026-12-17
---

# ADR 0059: Limit website reads to the owner’s site

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

User-supplied URLs and redirects can lead to private services or unrelated sites.

## Options considered

1. Follow all links from the starting page.
2. Limit website reads to the owner’s site.

## Decision

Stay on the supplied site and apply the Phase 8 outbound check to every HTTP or HTTPS request, including robots.txt, PDF downloads and redirect targets. Respect robots.txt to honour site restrictions.

## Consequences

Identify Hearsay, space requests out and cap reads at 25 pages and 2 MB per page. Owners can paste missing text.
