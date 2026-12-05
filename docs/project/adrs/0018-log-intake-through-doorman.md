# ADR 0018: Apps with their own stack push logs through doorman

## Status

Accepted. Owner, 2026-12-04. Supersedes the part of [ADR 0010](0010-logs-through-stdout-and-alloy.md) about other
machines.

## Context

An app that does not share the Alloy of this machine needs a way in that says which app is sending.

## Decision

The app's own Alloy sends Loki's push protocol to `POST /logs`, signed in as the app. doorman stores the lines under
that app's name and drops every label it was given but `service` and `container`. The format is read with the standard
library, with no new package.

## Consequences

No password per machine, and no sender can pass for another app. Loki stays unpublished. doorman is now on the path of
those logs, so batches, bytes per minute (60 MiB per app) and pushes in flight are bounded.

## Alternatives

- A shared Docker network with no check: not chosen.
- A username and password per machine (ADR 0010): replaced.
