# ADR 0020: Keycloak refuses non-members at sign-in

## Status

Accepted. Direction: owner, 2026-12-04. Mechanism: call made while building, 2026-12-05. Briefly cancelled by
[ADR 0022](0022-apps-serve-their-own-sign-in-screens.md) and restored by [ADR 0024](0024-shared-sign-in-theme.md).
Adds to [ADR 0008](0008-apps-verify-tokens-themselves.md).

## Context

Others will write apps, and an app that skips its own member check would let any account in.

## Decision

A small authenticator of ours, `require-app-member`, ends the sign-in and password-reset flows. A realm client policy
applies the flow to every client that has a `member` role.

## Consequences

Non-members get no code and no token, and a refusal does not count toward lock-out (P-20 to P-22). Keycloak runs our
own image, to be compared at every upgrade. An older realm needs a one-time step (`deploy/keycloak/members_only.py`);
doorman cannot tell whether it was run (H-6). The step has no automated test (H-7).

## Alternatives

- A built-in flow ending in "Deny", one per app: rejected. doorman may not create it, and a refusal counts as a failed
  sign-in and locks the account.
- doorman setting our flow on each app client: rejected. It cannot read the flow's ID, and earlier apps would stay
  open until updated.
