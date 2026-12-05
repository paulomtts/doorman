# ADR 0014: Every change to an app holds that app's lock

## Status

Accepted. Call made while building, 2026-12-04, after an audit.

## Context

Requests running at once could undo a disable or a secret renewal, or bring back removed grants.

## Decision

Every change to an app or its permissions holds a Postgres advisory lock for that app, and reads the app again under
it. At most 10 requests hold or wait for one app's lock in a process; waiting ends after 30 seconds.

## Consequences

One app's changes run one at a time and do not hold up other apps'. A long list delete keeps the app's other changes
waiting (owner, 2026-12-05: kept, H-4). A disable records its flag before it waits. Titles and names have one more
lock shared by all apps.

## Alternatives

Not recorded.
