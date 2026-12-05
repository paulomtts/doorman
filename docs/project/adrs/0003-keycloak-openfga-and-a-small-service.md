# ADR 0003: Keycloak, OpenFGA and a small service of ours

## Status

Accepted. Owner, 2026-12-03.

## Context

Apps need one account per person, roles per app and access to single items. Letting apps call the identity system's
admin API directly would let one app change another's users or roles.

## Decision

Keycloak handles accounts, sign-in, app roles, tokens and emails. OpenFGA holds grants on items. A small service,
doorman, is what apps register with and manage their own things through.

## Consequences

We write no password handling, token issuing or OpenID Connect. Two more services to run. What Keycloak does not give
for free (app-uploaded branding, per-app open sign-up) was left out at first.

## Alternatives

- All our own, with FastAPI and Authlib: rejected. We would own security-critical code, and Authlib documents its
  server support for Flask, not FastAPI.
- Ory Hydra for the protocol, our own accounts: rejected. We would still build accounts, sign-in pages and emails.
- Supabase: raised later and not adopted. It is built to be one app's backend, its OAuth server was in public beta,
  we would build our own sign-in pages, it has no built-in per-app roles, and machine-to-machine support was not
  confirmed.
