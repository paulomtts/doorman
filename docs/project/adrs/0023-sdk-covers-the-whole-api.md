# ADR 0023: The SDK covers the whole API and depends on no framework

## Status

Accepted. Owner, 2026-12-04. Supersedes [ADR 0009](0009-small-python-client.md). A synchronous version: owner,
2026-12-05, not yet.

## Context

With the first client, app developers still wrote classes and HTTP calls by hand and could not register through it.

## Decision

Everything a user can do through the API can be done through the SDK, as typed async methods. Operator actions are on
a separate object that needs an operator's sign-in. The SDK imports no web framework and takes and returns plain
values.

## Consequences

A test fails when doorman gains a route the SDK does not list. The FastAPI extra was removed. Each app wires cookies
and responses into its own framework.

## Alternatives

Not recorded.
