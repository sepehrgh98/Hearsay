---
title: "ADR 0054: Reuse the fact-check engine for Hearsay"
summary: Owners need to know when AI assistants misrepresent their businesses.
status: accepted
updated: 2026-12-17
---

# ADR 0054: Reuse the fact-check engine for Hearsay

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Owners need to know when AI assistants misrepresent their businesses.

## Options considered

1. Build a separate checking system.
2. Reuse the fact-check engine for Hearsay.

## Decision

Use EditoralFlow’s retrieval, verification and citations to check assistant claims against business facts. This keeps the evidence trail owners need.

## Consequences

Business workspaces and answer collection can evolve separately from the verifier. Existing review tools remain available.
