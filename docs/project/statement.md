# Problem Statement & Use Cases

> What problems are we trying to solve? What must the system do?

## Problem

Every app would otherwise build its own logins, roles and access control. Handing apps the identity system's admin API
instead would let one app change another's users or roles.

## Who is affected

- App developers, who need sign-in, roles and per-item permissions without writing them.
- The people who use the apps, who would otherwise keep one account per app.
- The operator, who decides which apps exist and needs to cut one off without touching the others.

## Use cases

- Operator / let a new app in / a one-time token that registers one app under one name.
- App / register itself / its own credentials, roles, item types and sign-in page branding.
- App / change or read back its definition / users, items and grants are kept; what is in use cannot be removed.
- App / invite a person by email / the person sets a password once and is a member of that app.
- Person / sign in / one account for all apps, on a sign-in page branded as the app; only members get in.
- App / give and take app-wide roles, or remove a person / the account itself stays.
- App / register items and grant roles on them / access to single items.
- App / ask whether a person may do something to an item, or which items they may / a yes or no it can trust.
- App / list its members and grants / it can find what a leaked secret left behind.
- App / send its logs / they are readable in the same Grafana, under the app's name.
- Operator / disable or re-enable an app, or renew its secret / one app is cut off alone.

The first design for a delivery queue and credits is approved and not built (ADRs 0027 to 0032).

## Out of scope

- Writing our own password handling, token issuing or OpenID Connect.
- Open sign-up.
- Apps holding Keycloak or OpenFGA admin credentials, or sending HTML, CSS or script for sign-in pages.
- Branded emails and per-app themes.
- Setting up two-factor or social sign-in.
- Item hierarchies and user groups.
- Deleting an app, audit screens, high availability.
- Per-app access to logs in Grafana.
- SDKs for other languages, and a synchronous Python SDK (for now).
- A server deployment: only the local Docker Compose setup exists.
