# Module: access

## Responsibility

Owns who holds what in each app: members and their app-wide roles, items, grants, and the answers to permission checks.

## Behavior

- Invite one or several addresses; add and remove roles; remove members. Removing `member` removes the person from
  the app.
- Register and delete items, optionally registering with an owner.
- Grant and revoke roles on items.
- Check one or several permissions; list the items a person may act on, a page at a time.
- List an app's members and grants.

## Invariants

- A check says yes only for an enabled member with a role that includes the permission, and a failure is never a yes
  (INV-15, INV-16).
- Grants go only to members, on registered items, with roles that mean something there (INV-18).
- doorman's record never shows less than OpenFGA holds (INV-20).
- Every change holds the app's lock and rereads that the app is enabled and the token current (INV-10).
- Only an invitation makes a member, and only an account that never finished setup is emailed (INV-22, INV-31).
- A list is checked whole before anything changes and says so if it stops part-way (P-01, P-04).

## Contract

Commands and results are in `app/modules/access/contract/`: `Invite`, `InviteEach`, `AddRoles`, `RemoveRoles`,
`RemoveMembers`, `RegisterResource(s)`, `DeleteResource(s)`, `GrantRole(s)`, `RevokeRole(s)`, `Check`, `CheckEach`,
`ListAllowed`, `ListMembers`, `ListGrants`. The app and the token's issue time come from the gate, never from the
request. Answers include `Done`, `Allowed`, `Denied`, `Rejected`, `Limited`, `Conflicting`, `PartlyDone` and
`Unreachable`.

## Dependencies via ports

| Need | Port |
|---|---|
| The app's types, roles and state | `Catalogs` |
| Accounts, app roles and setup email | `Directory` |
| Items and grants on record | `Records` |
| What checks are answered from | `Relations` |
| Invitation limits | `Quotas` |
| One-at-a-time changes | `Locks` (kernel) |

`Catalogs` reads doorman's database; `Quotas` goes through the apps module's controller.
