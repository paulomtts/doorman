# ADR 0032: Our own delivery table and loop

## Status

Accepted. Owner, 2026-12-05. **Built.** Supersedes [ADR 0028](0028-pgqueuer-for-delivery.md).

## Context

PgQueuer did not cover what the queue needs (ADR 0028).

## Decision

One `deliveries` table in Postgres is the only record. A dispatcher, a second process from the same image, claims due
rows and posts them.

## Consequences

No new package or schema; we write claiming and crash recovery ourselves. A flood of deliveries cannot slow sign-in or
checks (the reason for a separate process, proposed and approved). Needs a new `worker/` part in the architecture
profile, whose wording the owner approved (2026-12-07).

## Alternatives

PgQueuer (ADR 0028), Procrastinate, Hatchet, pushq.
