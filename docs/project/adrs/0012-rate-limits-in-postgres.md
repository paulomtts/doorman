# ADR 0012: Rate limits counted in Postgres

## Status

Accepted. Owner, 2026-12-03; invitation caps and separate allowances, owner, 2026-12-04.

## Context

doorman's endpoints need limits, per app and per address.

## Decision

Count in Postgres, behind a port, in fixed windows (a minute, a day). Changes, checks, listings and log pushes are
counted apart. Invitations are also capped per inbox and per app, and a daily cap counts only those that succeed.
Keycloak's own protection covers sign-ins.

## Consequences

Limits hold with several copies of doorman. Up to twice a limit can pass across a window's edge (X7). The design left
the numbers to the builder.

## Alternatives

Not recorded.
