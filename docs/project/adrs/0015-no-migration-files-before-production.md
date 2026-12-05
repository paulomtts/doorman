# ADR 0015: Tables are created at start; no migration files before production

## Status

Accepted. Creating at start: call made while building, 2026-12-04. Alembic without migration files: owner,
2026-12-04.

## Context

There is no production data yet. Why no migration files until then: Not recorded.

## Decision

A numbered script, `m0001_initial`, creates missing tables when doorman starts. Alembic is set up with no revisions.
The first revision is generated when going to production.

## Consequences

Until then a schema change means updating the local database by hand. At production the first revision must be
reconciled with tables that already exist (`alembic stamp`). `docs/project/architecture.md` asks for one migration
file per change; this is the exception.

## Alternatives

Not recorded.
