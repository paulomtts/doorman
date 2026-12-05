# ADR 0025: The SDK runs sign-in and keeps sessions

## Status

Accepted. SDK sign-in: owner, 2026-12-05. Where the session lives: call made while building, told to the owner.

## Context

The SDK could not sign anyone in, so the example app wrote all of it by hand and showed little of the SDK.

## Decision

`sessions.start`, `finish`, `user` and `end` run the authorization code flow with PKCE. The cookie holds a random ID;
the tokens are in a store the SDK renews, in memory by default.

## Consequences

An app writes no OAuth or token code. Several processes of an app need a shared store, which is as sensitive as the
app's secret, and must offer an atomic `replace` (owner, 2026-12-05). One known limit stays (X12).

## Alternatives

Encrypted tokens in the cookie: rejected. Each renewal needs a new cookie on the response, and cookies can pass 4 KB.
