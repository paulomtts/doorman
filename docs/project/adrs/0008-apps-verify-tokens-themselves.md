# ADR 0008: Each app verifies tokens and refuses non-members

## Status

Accepted. Owner, 2026-12-03. The refusal of non-members is now also done at sign-in
([ADR 0020](0020-keycloak-refuses-non-members.md)); the app's own check stays.

## Context

As set up at first, Keycloak let any account sign in to any app.

## Decision

Each app verifies the access token (signature, issuer, expiry, audience) and refuses a person with no role for it.
Since 2026-12-04, after an audit: the token's `azp` must be the app, and the person must hold `member` (call made
while building).

## Consequences

"Invitation only" depended on every app doing this. Apps written in other languages implement it themselves (A9).

## Alternatives

Not recorded.
