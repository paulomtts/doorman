# ADR 0026: The same call takes one value or a list

## Status

Accepted. Owner, 2026-12-05.

## Context

Apps often need several permissions, items or people at once, and each took a request.

## Decision

The same SDK method takes one value or a list, and doorman's routes take lists. A list of permissions answers per
permission and is true only if all are held. A list is checked whole first, makes at most 100 changes, and counts once
per entry against the limits.

## Consequences

No new method names. An outage halfway can leave some changes made; the error says so, and repeating is safe. A list
delete and a list revoke hold the app's lock for the whole list (H-4).

## Alternatives

New methods for lists: not wanted by the owner.
