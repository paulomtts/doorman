# ADR 0006: Keycloak sign-in pages, themes installed by an administrator

## Status

Superseded by [ADR 0022](0022-apps-serve-their-own-sign-in-screens.md), and that by
[ADR 0024](0024-shared-sign-in-theme.md). Owner, 2026-12-03.

## Context

Apps wanted their own look on the sign-in page. Earlier ideas had doorman serve pages an app sends, then take a logo
and colours at registration.

## Decision

Sign-in uses Keycloak's pages. An app does not upload branding; an administrator installs a theme for it.

## Consequences

Nothing an app sends runs on a sign-in page. Every new look needs an operator.

## Alternatives

Pages sent by apps, and logo and colours sent at registration. Both were dropped when Keycloak was chosen (ADR 0003),
which does not give them for free.
