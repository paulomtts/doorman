# ADR 0028: Deliver with PgQueuer

## Status

Superseded by [ADR 0032](0032-our-own-delivery-loop.md). Owner, 2026-12-05. Never built.

## Context

The queue (ADR 0027) needs claiming, retries and recovery from a crash, and Postgres is the only store.

## Decision

Use PgQueuer.

## Consequences

Reading version 2.3.1 showed: no maximum wait; limits belong to entry points named in code at start; with doorman's
driver it cannot enqueue inside our transaction; we would still need our own deliveries table, so two records to keep
in step; seven more packages, a second schema with its own upgrade tool, and async workers in synchronous code.

## Alternatives

Procrastinate and Hatchet (a separate server to run) were not chosen. pushq was rejected by the owner as too young.
Procrastinate and Hatchet were judged from general knowledge, not read.
