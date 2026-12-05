# ADR 0024: Keycloak's screens with one shared theme

## Status

Accepted. Owner, 2026-12-04; details are calls made while building, 2026-12-05. Supersedes
[ADR 0022](0022-apps-serve-their-own-sign-in-screens.md).

## Context

Apps should look like themselves at sign-in without ever handling passwords.

## Decision

One theme reads a title, logo, accent colour and welcome line from the app's client. Apps register those four values
and never HTML, CSS or script.

## Consequences

Apps never see passwords. Password setup, reset and emails are already built, and single sign-on stays. Little freedom
of design. Every page says "Sign-in by doorman", and a title may not be another app's or a reserved name (a title that
only starts with one is accepted, H-5). Emails are not branded (call made while building). Light mode only (call).

## Alternatives

- One Keycloak theme per app: rejected. An operator installs each, and app code would run on the password page.
- Apps' own screens (ADR 0022): replaced.
- Branded emails through a custom mail provider: not built, not tested (call).
