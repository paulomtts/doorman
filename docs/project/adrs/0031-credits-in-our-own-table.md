# ADR 0031: Credits are balances in our own table

## Status

Accepted. Owner, 2026-12-05. **Not built.**

## Context

Apps need to count what may still be used, refill it over time, and ask before acting.

## Decision

doorman keeps balances in Postgres. An app makes as many as it wants at runtime, each with a capacity and a refill
mode. A send may spend from one.

## Consequences

About one table and one pure refill rule. At most 1,000,000 balances per app. `create` on an existing balance changes
its settings and keeps its amount. A send is refused at once if the balance is short, and the spend is ignored if the
balance does not exist.

## Alternatives

- OpenMeter: not chosen; a metering product with its own services to run.
- A Redis-based limiter: not chosen; the stack has no Redis.
