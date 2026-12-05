# ADR 0004: One account per person, roles per app, invitation only

## Status

Accepted. Owner, 2026-12-03.

## Context

People should not keep one account per app, and a role in one app must mean nothing in another.

## Decision

Each person has one account with single sign-on. Roles belong to an app. Every app has a built-in `member` role, and
a person becomes a member only by invitation.

## Consequences

Removing a person from an app removes their roles and grants there and keeps the account. There is no open sign-up.
An app cannot change an active account.

## Alternatives

Each app choosing open sign-up or invitation only. The owner wanted this in an early idea; it was left out of the
first version because the chosen setup (ADR 0003) does not give it for free.
