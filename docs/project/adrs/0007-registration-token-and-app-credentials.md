# ADR 0007: Apps register with a one-time token and act with their own credentials

## Status

Accepted. Owner, 2026-12-03. Extended by [ADR 0017](0017-registration-token-names-the-app.md).

## Context

Only services the operator lets in may use doorman, and one must be possible to cut off without touching the rest.

## Decision

An operator issues a single-use token, valid 24 hours and stored only as a digest. Registering makes a confidential
client for the app (authorization code with PKCE, and client credentials, "full scope allowed" off). doorman knows
the calling app from its token alone and accepts only the client's own service account. An operator is a person with
the `doorman-admin` role signed in through the operator client.

## Consequences

An app's tokens carry no roles of other apps. A person's token cannot act as an app. A lost secret is renewed by the
operator.

## Alternatives

Not recorded.
