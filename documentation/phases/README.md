---
title: Phase designs
summary: How per-phase design documents are written and kept.
status: guide
updated: 2026-12-24
---

# Phase designs

Each phase gets one design file here, written and agreed before coding starts: `phase-0-foundation.md`, `phase-1-fact-check-mvp.md`, and so on.

Each phase file contains:

1. **Goal** in plain English.
2. **Design:** structure, components, data flow, with a diagram.
3. **Decisions** made (each also recorded as an ADR in `../decisions/`).
4. **Done when:** the checks that close the phase.
5. **Outcome** (filled in at the end): what was built, the numbers, what changed from the plan.

Agreed so far: [Phase 0](phase-0-foundation.md) (done), [Phase 1](phase-1-fact-check-mvp.md) (done), [Phase 1.5](phase-1.5-langsmith-tracing.md) (done), [Phase 2](phase-2-evaluation-harness.md) (done), [Phase 3](phase-3-hybrid-retrieval.md) (done), [Phase 4](phase-4-self-correcting-verification.md) (implemented, measurement pending), [Phase 5](phase-5-editorial-desk.md) (done), [Phase 6](phase-6-mcp-and-assistant.md) (done), [Phase 6.5](phase-6.5-product-ux.md) (done). [Phase 6.6](phase-6.6-answer-quality.md) (agreed, next). Proposed: [Phase 7](phase-7-production-hardening.md) (answers recorded, deployment deferred). [Phase 8](phase-8-connectors.md) (agreed, next). [Phase 9](phase-9-editor-memory.md) (done). [Phase 10](phase-10-hearsay-readme.md) (done). [Phase 11](phase-11-business-fact-sheet.md) (done), [Phase 11.5](phase-11.5-extraction-reliability.md) (done). [Phase 12](phase-12-ai-answer-scanner.md) (agreed, next).
