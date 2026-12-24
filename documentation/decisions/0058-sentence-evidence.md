---
title: "ADR 0058: Check website facts against numbered sentences"
summary: A model can cite a real page while inventing a price.
status: accepted
updated: 2026-12-17
---

# ADR 0058: Check website facts against numbered sentences

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

A model can cite a real page while inventing a price.

## Options considered

1. Keep only the page URL.
2. Check website facts against numbered sentences.

## Decision

Keep each source as a Document with zero-based sentence positions. Require [source:sentence] references for extracted facts and verify the cited text contains the value.

## Consequences

Drop and count failures. Preserve cited source snapshots across reads. Owner additions carry the Owner label.
