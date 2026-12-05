# ADR 0030: Callbacks carry a Keycloak token for the receiver

## Status

Accepted. Owner, 2026-12-05, on condition that a trial passed; it did. **Not built.**

## Context

A receiving app must know that a callback comes from doorman.

## Decision

One client, `doorman-callbacks`, gets a token whose audience is exactly the receiving app. The receiver checks
signature, issuer, expiry, audience, `azp` and type.

## Consequences

Apps check it with the keys and code they already have. The token does not seal the body and can be replayed to the
same receiver for 5 minutes; HTTPS and the delivery ID are the answer to both. Registration will also make a client
scope per app.

## Alternatives

- doorman signing each callback: the fallback. It seals the body, but is a new key to keep and for apps to trust.
- A shared secret per app: rejected. A second secret per app to store, renew and leak.
