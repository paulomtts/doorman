# ADR 0009: A small Python client that verifies and checks

## Status

Superseded by [ADR 0023](0023-sdk-covers-the-whole-api.md). Owner agreed, 2026-12-03.

## Context

Python apps should not write token verification and permission checks themselves.

## Decision

A package of its own in this repository that verifies a token, refuses one with no role (with no switch to turn that
off) and asks doorman for a check, counting any failure as "no". Async, Python 3.12 and later, with FastAPI as an
optional extra. No sign-in, registration, invitations or grants.

## Consequences

Apps need not be on 3.15. It imports nothing from the service. Everything it left out, apps wrote by hand.

## Alternatives

Not recorded.
