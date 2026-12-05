# ADR 0016: A cut-off time, and a disable always wins

## Status

Accepted. Owner, 2026-12-04.

## Context

A review found that tokens issued before a disable or a secret renewal, and changes already waiting, could still act.

## Decision

Each app has a cut-off time that only moves forward; a token issued at or before it is refused. Every change checks the
disabled flag and the cut-off again under the app's lock, and a log push just before storing. Each app counts its
disables, so a disable beats any enable that began before it.

## Consequences

Nothing admitted on an old token changes anything afterwards (INV-10). Two small windows are accepted: a change that
already holds the lock finishes (X1), and a log push already on its way to Loki is stored (X9). Clocks must agree to
the second (A3).

## Alternatives

Refusing only tokens issued before the cut-off, not at it: not taken, since a token from the same second may belong to
whoever held the old credentials. Otherwise Not recorded.
