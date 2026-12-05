# ADR 0010: Logs go to stdout, and Alloy ships them to Loki

## Status

Accepted. Owner, 2026-12-03. The part about other machines is superseded by
[ADR 0018](0018-log-intake-through-doorman.md).

## Context

Apps' logs should be readable in one Grafana.

## Decision

Apps print to stdout; Alloy ships the lines to Loki; Grafana reads them, signing in through Keycloak. Logs do not pass
through the SDK. A container on the same machine opts in with a label. An app elsewhere runs its own Alloy with a
password per machine (replaced).

## Consequences

Works in any language. A noisy app cannot slow permission checks. Anyone who can use Grafana can read every app's
logs.

## Alternatives

- Sending logs through the SDK or doorman: rejected. It would help only Python, lines would be lost in a crash, and a
  noisy app would slow checks.
- OpenSearch, SigNoz, Graylog, and Datadog (a hosted service) were considered against the Grafana stack, which was
  taken for its low running cost and Keycloak sign-in.
