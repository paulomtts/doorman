# ADR 0017: A registration token is tied to one app name

## Status

Accepted. Owner, 2026-12-04. Extends [ADR 0007](0007-registration-token-and-app-credentials.md).

## Context

A token that could register any name let whoever got hold of it take another.

## Decision

The operator chooses the name when issuing the token. The token registers that name only, and none is issued for a
name already taken.

## Consequences

The operator must know the name beforehand. A token sent with another name is refused and stays unused.

## Alternatives

A token for any name, as first designed (ADR 0007).
