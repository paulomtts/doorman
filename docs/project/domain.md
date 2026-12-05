# Domain Diagram

> What exists in this problem domain, and how does it work?

## Concepts

- Operator: a person who lets apps in and cuts them off.
- Person: one account (email and password), shared by all apps.
- App: a registered application. Its name is also its client ID, and never changes.
- Definition: what an app declares: name, redirect addresses, home address, item types with their actions, roles with
  their permissions, branding.
- Branding: title, logo, accent colour and welcome line of the app's sign-in pages.
- Registration token: a single-use pass, valid 24 hours, to register one name.
- Permission: an action on an item type, written `type:action`.
- Role: a named set of permissions belonging to one app. `member` is built in and has none.
- Member: a person who holds `member` in an app.
- Invitation: the only way a person becomes a member.
- Item: one thing of an app's, a type and an ID (`invoice:123`).
- Grant: a role given to a member on one item.
- Cut-off: the time at or before which an app's tokens are refused.
- Disabled app: an app doorman refuses until an operator enables it.
- Log line: a line an app pushes to doorman, stored under the app's name.
- Session: a person's sign-in to one app, kept by the Python SDK.

## Relationships

- An operator issues registration tokens; each registers at most one app.
- An app owns its definition, roles, items and grants. None of them mean anything in another app.
- A person may be a member of any number of apps, with different roles in each.
- A role held app-wide counts on every item of that app; a grant counts on one item.
- Keycloak holds accounts and app-wide roles; OpenFGA holds each app's permission model and grants; doorman holds apps,
  tokens, items and its own record of grants.

## Rules

The full, approved list is [invariants.md](../rules/invariants.md). The ones that shape the domain:

- An app is identified by its token, never by anything in the request (INV-07).
- No app reads or changes what is another's (INV-08).
- A check says yes only for an enabled member with a role that includes the permission, and a failure is never a yes
  (INV-15, INV-16).
- Without `member`, nothing counts (INV-17); only an invitation makes a member (INV-22).
- Grants go only to members, on registered items, with roles that mean something there (INV-18).
- Removing a person removes their roles and grants in that app (INV-19).
- Nothing admitted on an old token changes anything after a cut-off or disable (INV-10).
- An update never removes what is in use (INV-25).
- A name is unique, fixed, and never one of the system's own (INV-28).

## Diagram

```mermaid
classDiagram
  Operator "1" --> "*" RegistrationToken : issues
  RegistrationToken "1" --> "0..1" App : registers
  App "1" --> "1" Definition : declares
  Definition "1" --> "*" Role : names
  Definition "1" --> "*" ItemType : names
  App "1" --> "*" Item : registers
  ItemType "1" --> "*" Item : types
  Person "*" --> "*" Role : holds in an app
  Grant "*" --> "1" Item : on
  Grant "*" --> "1" Person : to
  Grant "*" --> "1" Role : gives
```
