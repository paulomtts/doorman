# ADR 0001: Python, FastAPI, SQLModel and Postgres

## Status

Accepted. Owner, 2026-12-03.

## Context

One small backend was needed for sign-in and role-based access, so apps never build them again. Traffic is expected to
be low; simplicity matters more than scale.

## Decision

The service is written in Python with FastAPI, SQLModel and Postgres. It runs on Python 3.15.

## Consequences

Postgres is the only store doorman has of its own. Apps need not be on 3.15: the SDK supports 3.12 and later.

## Alternatives

Not recorded.
