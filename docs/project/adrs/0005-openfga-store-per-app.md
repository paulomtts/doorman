# ADR 0005: App roles in Keycloak, one OpenFGA store per app

## Status

Accepted. Approved by the owner with the design, 2026-12-03. How app-wide roles reach OpenFGA: call made while
building, 2026-12-04.

## Context

A permission check must count both a person's app-wide roles and their grants on one item, and apps must not see each
other's.

## Decision

Keycloak holds which app roles a person has. Each app gets its own OpenFGA store, with a model built from its item
types and roles. doorman passes the app-wide roles to OpenFGA with each question; only grants on items are stored
there. doorman keeps its own record of items and grants.

## Consequences

An app's data is apart from every other's. A role change shows in checks within 30 seconds, since doorman reuses
Keycloak's answer that long (INV-26). doorman can tell whether a role or type is still in use. Its record and OpenFGA
must be written in a safe order (INV-20).

## Alternatives

Not recorded.
