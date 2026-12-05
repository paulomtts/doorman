# ADR 0013: The service is synchronous

## Status

Accepted. Call made while building, 2026-12-04.

## Context

FastAPI allows either style. The SDK was already decided to be async (ADR 0009).

## Decision

doorman's own code is synchronous (SQLModel on psycopg, `httpx.Client`). The SDK is async.

## Consequences

A slow dependency holds a thread, so waiting is bounded: at most 10 requests in line for an app's lock, and places for
log pushes. Why it was chosen: Not recorded.

## Alternatives

Not recorded.
