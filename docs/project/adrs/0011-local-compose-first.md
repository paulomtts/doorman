# ADR 0011: A local Docker Compose setup first, a server later

## Status

Accepted. Owner, 2026-12-03.

## Context

The service needs several others around it (Keycloak, OpenFGA, Postgres, the log stack).

## Decision

This round delivers only the local setup: plain HTTP, ports bound to this machine, mail caught by Mailpit. A server
(Caddy for HTTPS, Keycloak in production mode, a real mail provider, backups) is separate work.

## Consequences

doorman is not ready for a server; the operators guide lists what is missing. There is no production data to carry over.

## Alternatives

Not recorded. The design says only that no nginx is used.
