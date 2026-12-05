# ADR 0021: The list of allowed items is built by checking each candidate

## Status

Accepted. Building the list: owner, 2026-12-04. Method: call made while building, 2026-12-04.

## Context

Apps need to know which items a person may act on, with the same answers a check would give.

## Decision

doorman takes candidates from its own record, a page at a time in ID order, and asks OpenFGA about each, in batches,
exactly as a check does.

## Consequences

The list and the check agree (P-12), and a call's cost is bounded. A page may hold fewer items than asked, even none,
and still have a next page.

## Alternatives

OpenFGA's ListObjects: not used. It is not paged and stops silently at its limits.
