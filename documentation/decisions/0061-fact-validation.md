---
title: "ADR 0061: Validate proposals before counting coverage"
summary: Use category-specific checks and count rejected proposals separately from normalized facts.
status: accepted
updated: 2026-12-17
---

# ADR 0061: Validate proposals before counting coverage

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

A quote can contain a product and a price that belongs to another item. A missing service and an explicitly unavailable service have different meanings.

## Options considered

1. Accept any literal value found in a cited sentence.
2. Require each cited sentence to support the value and check category-specific context in code.

## Decision

Choose the second approach. Keep original display text and attach source IDs in code. Require explicit price associations and reject ambiguous hours. Preserve unknown currency and missing country codes. Count rejections by cause. Count explicit negative answers toward coverage.

## Consequences

One accepted schedule can produce several daily facts. Coverage measures expected fields with evidence. It cannot measure truth or menu completeness. Conservative English patterns may miss valid phrasings and evidence split across lines. Measure the tradeoff in the Phase 11 evaluation.
