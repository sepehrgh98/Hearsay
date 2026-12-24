---
title: "ADR 0062: Recover collection jobs from Postgres"
summary: Use one durable job checkpoint and serialize owner changes with a draft revision.
status: accepted
updated: 2026-12-17
---

# ADR 0062: Recover collection jobs from Postgres

- **Status:** Accepted
- **Date:** 2026-12-17

## Context

Website reads can outlast an HTTP connection. A worker can stop between downloading a page and extracting facts. The owner can edit the draft while a collection is running.

## Options considered

1. Save graph checkpoints and job progress independently.
2. Persist one checkpoint alongside job progress, including the current source and next action.

## Decision

Use the second option. Run the graph in the existing worker process. One partial unique index admits a single active job per business. A Postgres session lock protects a claim across short transactions and releases on disconnect. Reserve model calls before dispatch. Save each source with the checkpoint identifying it as ready for extraction.

Lock the owner-scoped business row for edits, check the draft revision, and commit the audit event atomically. Publish the job against the latest confirmed version at completion. A reread creates suggestions and missing-field warnings. Only explicit owner confirmation creates another frozen version.

## Consequences

A recovered job can repeat an interrupted external request. Saving a completed page prevents a second download after that checkpoint. A crash during a model request can leave an unused reservation. The model ledger measures completed calls and errors. The 15-minute budget includes time spent offline. A failed job retains sources for inspection and a new read can be queued.
