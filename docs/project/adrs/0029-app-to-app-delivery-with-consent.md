# ADR 0029: Apps reach each other only with declared consent

## Status

Accepted. Owner, 2026-12-05; consent and address rules were proposals and calls approved with the design.
**Built.** The new rule wording was approved on 2026-12-06 and 2026-12-07 and is in `docs/rules/invariants.md`.

## Context

The owner wanted apps to send jobs and events to one another, which doorman does not do today.

## Decision

Both addressed sends and publish/subscribe, with subscriptions made and removed while apps run. The app that is
exposed consents in its definition: the receiver lists the jobs it accepts and from whom; the publisher lists who may
listen. Only addresses named in a definition are ever called.

## Consequences

The rules and the architecture profile may change for this (owner). Rules such as INV-07 and INV-08 need new wording.
An app that is not allowed and an app that does not exist get the same answer. A job waits in the receiver's queue.

## Alternatives

- Subscriptions declared in the definition instead of made at runtime: not chosen.
- A job waiting in the sender's queue: not chosen.
- An address given with each send: ruled out.
