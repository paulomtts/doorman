# ADR 0022: Apps serve their own sign-in screens

## Status

Superseded by [ADR 0024](0024-shared-sign-in-theme.md). Owner, 2026-12-04. Never built; withdrawn the same day.
It had replaced [ADR 0006](0006-sign-in-pages-with-operator-installed-themes.md).

## Context

The owner wanted a person signing in to an app to see only that app's screens.

## Decision

Each app serves its own screens and forwards email and password to doorman. doorman gets the tokens with a login client
only it holds, then standard token exchange.

## Consequences

Full freedom of design. Every app would see the passwords typed into it, and one password serves all apps; apps would
have to be trusted with passwords. No single sign-on. The Keycloak step of ADR 0020 was to be dropped.

## Alternatives

- doorman serving HTML the app sends: rejected. The app's script would run on doorman's address and could read every
  app's passwords.
- doorman's own form with the app's logo, colours and wording: offered and recommended, not chosen then.
- For tokens, the password grant on the app's own client (the app could skip doorman) and the older token exchange
  (needs preview features): rejected.
