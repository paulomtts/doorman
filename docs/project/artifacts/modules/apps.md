# Module: apps

## Responsibility

Owns the apps themselves: who may register, what each declares, whether it is let in, and how often it may call.

## Behavior

- Issue a registration token: for one valid, free name, valid 24 hours.
- Register: claim the token, make the Keycloak client and its roles and the OpenFGA store, save the app, return the
  secret once.
- Update and read the definition.
- Disable, enable, renew the secret (operator).
- Authenticate a calling app or an operator from its token.
- Count requests against a limit, and give a count back.

## Invariants

- A name is unique, fixed and never one of the system's own (INV-28); a title is not another app's name or title (P-17).
- A token registers one name, once (INV-05). A failed registration leaves nothing usable (INV-06, with its exceptions).
- Only an enabled app with a token newer than its cut-off is admitted (INV-01, INV-10).
- A disable wins over any enable that began before it (INV-09). A cut-off never moves back (INV-14).
- An update never removes what is in use (INV-25).

## Contract

Commands and results are in `app/modules/apps/contract/`: `IssueToken`, `Register`, `Update`, `ReadDefinition`,
`SetEnabled`, `RenewSecret`, `Authenticate`, `AuthenticateOperator`, `Throttle`, `GiveBack`. Each answers with a
result value, such as `Registered`, `TokenInvalid`, `Taken`, `Refused`, `Limited` or `Unreachable`. The definition
(`Definition`, `Branding`) is published here too.

## Dependencies via ports

| Need | Port |
|---|---|
| Stored apps | `AppRepo` |
| Registration tokens | `TokenRepo` |
| Clients in the identity system | `Identity` |
| Each app's permission model | `PermissionModel` |
| Which types, roles and grants are in use | `Usage` |
| Verified tokens | `TokenVerifier` |
| Request counters | `RateLimiter` |
| One-at-a-time changes, time | `Locks`, `Clock` (kernel) |
