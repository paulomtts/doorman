# ADR 0027: The queue only delivers

## Status

Accepted. Owner, 2026-12-05. **Not built.** Design:
[queue and credits](../../superpowers/specs/2026-12-05-queue-and-credits-design.md).

## Context

Apps each end up building a job queue.

## Decision

doorman takes a job into the receiver's queue and delivers it by calling the target back, with a payload if wanted. It
does not run jobs or learn whether the work finished.

## Consequences

Statuses describe delivery only: pending, delivering, delivered, failed, expired, cancelled (proposed, approved with
the design). Delivery is at least once, in no promised order. Work lost after a 2xx is the app's business.

## Alternatives

A first list of statuses (pending, running, complete, timeout), which would have tracked the work: replaced.
