# Requirements

> What does it require to exist?

Built behaviour only. Test paths are under `tests/` unless they start with `clients/` or `deploy/`.
`deploy/e2e.py` and `deploy/sdk_e2e.py` need the running Compose stack. Rule IDs are in
[invariants.md](../rules/invariants.md).

## Functional

- FR-1: An operator issues a registration token for one app name; it works once, within 24 hours, for that name only
  (INV-05). Rationale: whoever gets hold of a token cannot take another name. Verified by:
  `modules/apps/application/test_issue_token.py`, `test_register.py`.
- FR-2: An app registers with that token and its definition and receives its own client secret once. A failed
  registration leaves nothing usable (INV-06). Rationale: one app can be cut off alone. Verified by:
  `modules/apps/application/test_register.py`.
- FR-3: An app updates and reads back its definition; an update never removes what is in use (INV-25, P-13).
  Rationale: existing users, items and grants are kept. Verified by: `test_update.py`, `test_read_definition.py` in
  `modules/apps/application/`.
- FR-4: An app invites people by email. Only an account that never finished setup is emailed (INV-31). Rationale:
  invitation only, and an app cannot touch an active account. Verified by: `modules/access/application/test_invite.py`.
- FR-5: Keycloak signs in to an app only its members (P-20). Rationale: apps written by others cannot be relied on to
  refuse non-members. Verified by: `deploy/e2e.py`; the member step has no automated test (H-7).
- FR-6: An app adds and removes its own roles and removes people; removal takes their grants (INV-19). Rationale: each
  app has its own roles. Verified by: `test_add_roles.py`, `test_remove_roles.py` in `modules/access/application/`.
- FR-7: An app registers and deletes items and grants and revokes roles on them (INV-18). Rationale: access to single
  items. Verified by: `test_register_resource.py`, `test_delete_resource.py`, `test_grant.py`, `test_revoke.py`.
- FR-8: An app checks one or several permissions, and lists the items a person may act on (INV-15, P-11, P-12).
  Rationale: apps ask instead of keeping their own access rules; several permissions at once save requests. Verified
  by: `test_check.py`, `test_check_each.py`, `test_list_allowed.py`.
- FR-9: Calls that change things take one value or a list of up to 100 changes (P-01 to P-10). Rationale: fewer
  requests, without new functions. Verified by: the list tests in `modules/access/application/`,
  `clients/python/tests/test_lists.py`.
- FR-10: An app lists its members and grants. Rationale: to find what a leaked credential left behind. Verified by:
  `test_list_members.py`, `test_list_grants.py`.
- FR-11: An operator disables, enables and renews an app's secret (INV-09 to INV-14). Rationale: cut off one app;
  recover a lost or leaked secret. Verified by: `test_set_enabled.py`, `test_renew_secret.py`.
- FR-12: An app sets title, logo, accent and welcome line of its sign-in pages (P-16 to P-19). Rationale: sign-in
  pages look like the app, and nothing an app sends can run. Verified by:
  `modules/apps/domain/test_definition.py`, `modules/apps/adapters/test_keycloak_identity.py`.
- FR-13: An app on its own stack pushes its logs to doorman and they are stored under its name only (INV-35).
  Rationale: apps that share no machine need a checked way in. Verified by: `modules/logs/`,
  `web/routes/test_logs.py`, `deploy/e2e.py`.
- FR-14: Every route has an SDK method, including operator actions. Rationale: the owner requires everything the API
  does to be usable through the SDK. Verified by: `web/routes/test_sdk_coverage.py`.
- FR-15: The SDK signs people in and out and keeps their sessions (P-25 to P-32). Rationale: an app writes no OAuth or
  token code. Verified by: `clients/python/tests/test_sessions.py`.

## Non-functional

- NFR-1: doorman fails closed: an unreachable dependency is never a yes (INV-16). Rationale: a wrong yes gives access
  away. Verified by: `test_check.py`, `clients/python/tests/`.
- NFR-2: No app reaches another's data, and a person's token never acts as an app (INV-02, INV-08). Rationale: apps
  share one service. Verified by: tests and `deploy/e2e.py`; Lean models in `docs/rules/lean/` for part of it.
- NFR-3: Requests are limited per app and per address, counted apart for changes, checks, listings and logs (INV-33).
  Rationale: one caller cannot use up another's share. Verified by: `web/test_dependencies.py`,
  `modules/apps/application/test_throttle.py`.
- NFR-4: Invitations are capped at 3 a minute and 10 a day per app and inbox, and 200 a day per app (INV-34).
  Rationale: stop invitation flooding. Verified by: `test_invite.py`, `test_invite_each.py`.
- NFR-5: Bodies are limited to 256 KiB, log batches to 2 MiB (P-15, INV-36). Rationale: nobody can use up the
  service's memory with one request. Verified by: `web/test_body_limit.py`, `web/routes/test_logs.py`.
- NFR-6: Secrets are shown once and kept nowhere; neither tokens nor log lines are logged (INV-37, P-31). Rationale:
  Not recorded. Verified by: tests and review.
- NFR-7: Access tokens last 5 minutes. Rationale: apps that verify locally keep accepting them until they expire.
  Verified by: `modules/apps/adapters/test_keycloak_identity.py`.
- NFR-8: Simplicity comes before scale; traffic is expected to be low. Rationale: stated by the owner. Verified by:
  review.
- NFR-9: The code follows the project's architecture profile. Rationale: Not recorded. Verified by:
  `uv run xarch check --strict` (`architecture/test_rules.py`).
- NFR-10: The SDK runs on Python 3.12+ and depends on no web framework. Rationale: apps need not be on 3.15 or any
  one framework. Verified by: `clients/python/pyproject.toml`, review.
