# Decision matrices

Step 1 of 2: the rules as the code decides them (working tree, 2026-12-04, after the owner's rule decisions of the
same day). Nothing is proved on this page: the proofs are in `lean/` (`lean/README.md`). Derived from the services, domain and adapters, not from docstrings or the
guide. Where the code and a document disagree, the code is what is written down, and `invariants.md` says so.

**Changed 2026-12-05.** Section 7 is new: the paths built since (calls with lists, several permissions in one check,
the list of allowed items, reading the definition, the body limit, branding, members-only sign-in, the Python
client's sessions). Its rules, P-01 to P-33, were approved by the owner on 2026-12-05 and are in `invariants.md`
(sections H to M); what is still open is in `proposed.md`. Rows of the earlier sections changed only
where the code now behaves differently; each says "Changed 2026-12-05" or "New 2026-12-05".

## How to read this

- One table per operation. Rows are checked **top to bottom**: the first row whose condition holds decides. Row IDs
  are stable: a row added since the first version takes the next free number in its table and sits where it is
  checked.
- **Result** is the controller's result and the HTTP status the route gives it.
- **State** says what changed and where: **KC** Keycloak, **FGA** OpenFGA, **PG** doorman's Postgres, **Loki**.
  "None" means nothing was written.
- **Test** names the test that covers the row, as `file · test id` or `file · test_function()`. File names are under
  `tests/`: `apps/` is `tests/modules/apps/`, `access/` is `tests/modules/access/`, `logs/` is `tests/modules/logs/`,
  `web/` is `tests/web/`. "gap:" names a part of the row no test covers. **live** means it was checked against the
  running stack on 2026-12-04 and is not a test.
- `deploy/e2e.py` runs many of these against the real stack. It is not counted as a test here: it needs the stack.
- "Postgres fails" rows: the fakes raise an error no controller catches, as a database error is. The tests show the
  error escapes (500) and what was written before it.

Fixed answers used everywhere:

| Controller result | HTTP |
|---|---|
| `Rejected(reason)` (access) | 422 with the reason |
| `Invalid(reason)` (apps, logs) | 422 (apps) or 400 (logs) with the reason |
| `Unreachable` | 503 "A dependency is unavailable." |
| `Missing` | 404 |
| `Refused` | 401 on app routes, 403 on operator routes |
| `Limited(seconds)` | 429 with `Retry-After` |
| An exception no controller catches (Postgres down outside the lock, a malformed answer from Keycloak) | 500 |
| **New 2026-12-05.** `Conflicting(reason)` (access: LS-R6) | 409 with the reason |
| **New 2026-12-05.** `PartlyDone(reason, unreachable)` (access, calls with lists: 7.3) | 503 if a dependency failed, else 422; the reason says some changes may have been made and the call may be sent again |
| **New 2026-12-05.** A body over 256 KiB (BL-1, BL-2) | 413, before any gate |

There are 29 operations: 10 in `apps`, 18 in `access`, 1 in `logs` (20 before 2026-12-05; the 9 new ones are in section 7).

---

## 1. The gate (`app/web/dependencies.py`, and four `apps` operations)

Every route but `/health` and the API description passes a gate first. It is described once here.

### 1.1 Which gate each route has

| Route | Gate | Counters (per minute) |
|---|---|---|
| `POST /registration-tokens`, `POST /apps/{app}/disable`, `/enable`, `/secret` | operator | `operator:<address>` 600 |
| `POST /apps` | registration | `register:<address>` 10 |
| `PUT /apps/self`, `POST /invitations`, `PUT`/`DELETE /users/..`, `PUT`/`DELETE /resources/..` | app, general | `ip:<address>` 1200, `app:<app>` 600 |
| `POST /check` | app, checks | `check-ip:<address>` 1200, `check-app:<app>` 600 |
| `GET /members`, `GET /grants` | app, listings | `list-ip:<address>` 1200, `list-app:<app>` 10 |
| `POST /logs` | app, logs | `logs-ip:<address>` 600, `logs-app:<app>` 300; after the batch is read, `logs-data:<app>` 60 MiB (section 4.1) |
| `POST /invitations`. **Changed 2026-12-05:** counted inside the operation (`MembershipService`), no longer in the route: section 3.2, and IE-6, IE-7 for a list | invitation caps | `invite:<app>:<inbox>` 3 a minute (every attempt); `inbox-day:<app>:<inbox>` 10 and `invite-day:<app>` 200 a UTC day (only invitations that succeed, section 3.2) |

`<address>` is the peer address of the connection. `<inbox>` is a digest of the address in lower case with any
`+tag` removed; the address itself is not stored.

The gate hands the route the app **and the second its token was issued**; every change carries that second to the
place where it writes (AC-4, UP-4, LP-14). Tests: web/routes/test_members, web/routes/test_resources ·
test_a_change_carries_when_the_callers_token_was_issued() (7 ids); web/routes/test_registration ·
test_an_update_carries_when_the_callers_token_was_issued(); web/routes/test_logs ·
test_the_batch_is_pushed_as_sent_for_the_app_the_token_names().

### 1.2 App routes, in order

| ID | When | Result | State | Test |
|---|---|---|---|---|
| G-01 | No `Authorization: Bearer` header | 401 "A bearer token is required." | None, not counted | web/test_dependencies · test_a_request_without_a_token_is_turned_away() |
| G-02 | The address is over its count for this kind of route | 429, token not read | PG: count +1 | web/test_dependencies · an address, before its token is read; checks from an address…; listings from an address…; log pushes from an address… |
| G-03 | `authenticate` refuses (AU-1 to AU-6) | 401 "The caller is not a registered, enabled app." | PG: address count +1 | web/test_dependencies · a refused app |
| G-04 | `authenticate` cannot reach the signing keys (AU-7) | 503 | PG: address count +1 | web/test_dependencies · unreachable keys for an app |
| G-05 | The app is over its count for this kind of route | 429 | PG: both counts +1 | web/test_dependencies · one app; checks by one app; listings by one app; log pushes by one app; too many requests |
| G-06 | Otherwise | The operation runs **for the app the token names**, with the token's issue time; no path or body can name another | PG: both counts +1 | web/routes/test_registration · test_an_update_changes_the_calling_app_whatever_the_body_names(); web/routes/test_members · test_a_role_change_acts_for_the_calling_app(); web/routes/test_resources · test_a_path_becomes_exactly_that_command(); the tests of 1.1 |
| G-07 | The body or path is not valid for the route (unknown field, wrong type, too long, user ID not a UUID). Judged **after** the gate | 422, input not sent back; controller not called | As G-06 | web/test_responses; web/routes/test_registration · test_a_caller_is_identified_before_its_body_is_judged(), test_a_body_that_is_not_json_or_has_unknown_fields_is_explained(); web/routes/test_members · test_a_user_id_that_is_not_one_never_reaches_the_controller() |
| G-08 | Postgres fails while counting or while reading the app | 500; the operation does not run | Unknown | web/test_dependencies · test_a_failure_no_controller_reports_is_an_error_and_nothing_runs() (2 ids) |

Checks, listings and log pushes are counted apart from changes: web/test_dependencies ·
test_checks_and_changes_are_counted_apart(); web/routes/test_members ·
test_listing_members_is_counted_apart_with_ten_a_minute_for_the_app(); web/routes/test_resources ·
test_listing_grants_is_counted_apart…(); web/routes/test_logs · test_log_pushes_are_counted_apart…().

### 1.3 Operator routes, in order

| ID | When | Result | State | Test |
|---|---|---|---|---|
| G-10 | No bearer token | 401 | None, not counted | web/test_dependencies · an operator route |
| G-11 | The address made more than 600 operator requests this minute | 429, token not read | PG: count +1 | web/test_dependencies · operator requests from an address |
| G-12 | `authenticate_operator` refuses (AO-2 to AO-4) | 403 "The token is invalid or expired, or is not an operator's." | PG: count +1 | web/test_dependencies · someone who is not an operator |
| G-13 | Signing keys unreachable (AO-5) | 503 | PG: count +1 | web/test_dependencies · unreachable keys for an operator |
| G-14 | Otherwise | The operation runs | PG: count +1 | web/routes/test_operator |

An operator is not an app: no cut-off, no disabled flag, no per-operator counter.

### 1.4 Registration route (`POST /apps`) and open routes

| ID | When | Result | State | Test |
|---|---|---|---|---|
| G-20 | The address made more than 10 registration requests this minute | 429, before the token is looked at | PG: count +1 | web/test_dependencies · registrations from an address |
| G-21 | No bearer token | 401 | PG: count +1 (counted first here) | web/test_dependencies · test_a_request_without_a_token_is_turned_away · registration…; test_a_registration_without_a_token_is_counted_before_it_is_turned_away() |
| G-22 | Unknown field in the body | 422 "Unknown fields: …" | PG: count +1 | web/routes/test_registration · test_an_unknown_field_in_a_definition_is_reported() |
| G-23 | Otherwise | `register` runs; the bearer token is the registration token | | web/routes/test_registration · test_registering() |
| G-30 | `GET /health` | 200, no gate, no count | None | web/routes/test_health |
| G-31 | `GET /docs`, `/redoc`, `/openapi.json` (FastAPI's defaults, left on) | 200, no gate, no count | None | web/test_dependencies · test_the_api_description_is_open_and_counted_nowhere() (3 ids) |

### 1.5 `authenticate` (which app is calling)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| AU-1 | The token is not a valid RS256 token from this realm for audience `doorman-api`: bad signature, other issuer, other audience, expired, or missing any of `exp`, `iat`, `iss`, `aud`, `sub` | `Refused` | None | apps/application/test_authenticate · an unverifiable token is refused; apps/adapters/test_jwt_token_verifier · test_any_other_token_has_no_caller() (7 ids) |
| AU-2 | The token names no client (`azp` missing) | `Refused` | None | apps/adapters/test_translations · a token naming no client has no caller |
| AU-3 | `azp` is not a registered app | `Refused` | None | test_authenticate · a client that never registered is refused |
| AU-4 | The app is disabled | `Refused` | None | test_authenticate · a disabled app is refused; apps/domain/test_app · a disabled app |
| AU-5 | `sub` is not the app's own service account (a signed-in person's token for the app) | `Refused` | None | test_authenticate · a signed-in person's token for the app is refused; test_app · someone other than the service account |
| AU-6 | The app has a cut-off and the token's `iat` is at or before it (same second counts) | `Refused` | None | test_app · a token issued in the second of the cut-off; a token issued before the cut-off; apps/application/test_renew_secret · test_a_token_issued_up_to_the_renewal_is_refused(); tests/kernel/logic/test_cut_off (4 ids) |
| AU-7 | The signing keys cannot be fetched | `Unreachable` | None | test_authenticate · unreachable signing keys are reported; test_jwt_token_verifier · test_keys_that_cannot_be_fetched_are_not_a_refusal() |
| AU-8 | Otherwise | `Admitted(app, issued_at)`, app = `azp`, issued_at = `iat` | None | test_authenticate · the app's service account is admitted; test_app · test_an_app_admits_its_service_account() |

### 1.6 `authenticate_operator`

| ID | When | Result | State | Test |
|---|---|---|---|---|
| AO-1 | Token valid (as AU-1), `azp` is the operator client (`doorman-operator`) **and** the realm roles include `doorman-admin` | `Allowed` | None | apps/application/test_authenticate_operator · an operator is allowed |
| AO-2 | Valid, operator client, no `doorman-admin` role | `Refused` | None | · a person without the role is refused |
| AO-3 | Valid, has the role, but signed in through another client | `Refused` | None | · an operator signed in to an app is refused |
| AO-4 | Token not valid | `Refused` | None | · an unverifiable token is refused |
| AO-5 | Signing keys unreachable | `Unreachable` | None | · unreachable signing keys are reported |

### 1.7 `throttle`

Windows are fixed: a minute starts on the minute, a day at midnight UTC. One statement adds the amount and reads the
total, so two requests cannot both read the old count. The amount is 1 for a request, the byte count for log data.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| TH-1 | With this amount, the key's count in the current window is at most the limit | `Passed(window start)` | PG: count + amount | apps/application/test_throttle · a request at the limit passes; an amount up to the limit passes |
| TH-2 | With this amount, the count is over the limit, and refusals count (every limit but two) | `Limited(seconds until the window ends)` | PG: count + amount (refused hits count too) | · a request over the limit waits for the minute; a daily limit waits for the day; an amount over the limit waits |
| TH-5 | Over the limit, and the limit counts only what passes (the daily invitation caps, log data) | `Limited(…)` | PG: count + amount, then − amount at once | · a cap that counts only what passes still refuses; test_a_refused_hit_counts_unless_the_cap_counts_only_what_passes() |
| TH-3 | Another key, or the next window | Counted from zero | | · test_each_key_has_its_own_count_and_the_next_minute_starts_again(), test_a_daily_count_lasts_the_whole_day(); apps/adapters/test_db_repos · test_hits_are_counted_per_key_and_window(), test_a_minute_window_starting_never_clears_a_days_count() |
| TH-4 | Postgres fails | 500 (no `Unreachable` variant) | Unknown | · test_a_count_that_cannot_be_kept_is_an_error_not_a_pass() |

Counts older than two days are deleted when a new window starts (test_db_repos · test_counts_older_than_two_days_are_cleared()).
An amount and a negative amount: test_db_repos · test_an_amount_counts_as_that_many_hits_and_a_negative_one_gives_them_back().

### 1.8 `give_back`

| ID | When | Result | State | Test |
|---|---|---|---|---|
| GB-1 | Always (called for an invitation that failed, with the window `Passed` named) | `GivenBack` | PG: count − 1 in **that** window, even once it has ended | apps/application/test_give_back · a hit is given back; test_a_hit_given_back_is_free_again_in_its_own_window_even_after_it_ended() |

---

## 2. `apps` controller

### 2.1 `issue_token` (operator, `POST /registration-tokens`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| IT-1 | The name is not 2 to 40 characters: a lowercase letter, then lowercase letters, digits or hyphens | `Invalid` 422 | None | apps/application/test_issue_token · a name that is not valid gets no token; web/routes/test_operator · a name that gets no token |
| IT-2 | The name is, or starts with followed by a hyphen, one of: `doorman`, `grafana`, `account`, `admin-cli`, `broker`, `realm-management`, `security-admin-console` | `Invalid` 422 | None | test_issue_token · a reserved name gets no token; apps/domain/test_definition |
| IT-3 | Otherwise | `Issued(token, now + 24 h)` 201. The token is 32 random bytes, shown once | PG: token row (SHA-256 digest, name, expiry, unused) | test_issue_token · test_an_issued_token_registers_one_app_within_a_day(), test_every_token_is_different_and_long(); test_operator · a token and its expiry |
| IT-4 | The name is already a registered app | **Changed 2026-12-05:** `Taken` 409 "That app name is already taken."; checked after IT-1 and IT-2, before a token is made. A name taken later, or held only by a leftover Keycloak client, still gets a token and finds RG-3 or RG-4 | None | test_issue_token · a name already registered gets no token; test_a_token_issued_before_its_name_was_taken_finds_it_taken(); test_a_name_held_only_by_a_leftover_client_still_gets_a_token_and_registration_finds_it_taken() |
| IT-6 | **New 2026-12-05 (H-3, the owner's decision).** The name equals (as RG-10 compares) the title of another app, enabled or disabled. Checked after IT-4 | `Taken` 409 "The name '…' is the title of the app '…': that app must change its title first." | None. A title set after the token was issued is still found by RG-10 | test_issue_token · a name that is another app's title gets no token, and the answer names that app; test_a_disabled_apps_title_holds_its_name_too(); test_a_token_issued_before_a_title_took_its_name_still_finds_the_name_refused_and_stays_unused(); web/routes/test_operator · the reason a name is taken |
| IT-5 | Postgres fails | 500 | None | test_issue_token · test_a_token_that_cannot_be_stored_is_never_handed_out() |

Any number of live tokens may exist for one name.

### 2.2 `register` (`POST /apps`, bearer = registration token)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RG-1 | The definition is not valid (section 2.8). Checked **before** the token | `Invalid` 422 | None; token untouched | apps/application/test_register · a plain HTTP redirect is invalid; apps/domain/test_definition |
| RG-2 | No unused, unexpired token with this digest **issued for this name** | `TokenInvalid` 401 | None; a token for another name stays unused | test_register · an unknown token is refused; a token issued for another name is refused; test_issue_token · test_a_token_registers_only_its_name_and_is_not_used_up_by_another(); apps/adapters/test_db_repos · test_a_token_is_claimed_once_until_released_and_never_after_expiry(), test_a_token_is_claimed_only_for_its_name… |
| RG-10 | **New 2026-12-05; changed 2026-12-05 (H-1, H-2).** The title equals (ignoring case, spaces and letter width) another app's name or title, or the name equals another app's title. Checked **after** the token is claimed: once before anything is made, against every app in Postgres; and again **under the shared lock** `names and titles`, just before the app is saved (5.2) | `Invalid` 422 "The title '…' is another app's name or title." or "The name '…' is another app's title." | PG: token claimed, then released (usable again). Found under the lock: KC client and FGA store deleted again, as RG-6. A caller without a valid token for this name gets RG-2 and learns nothing | test_register · a title that is another app's name is invalid; a title that is another app's title is invalid; a name that is another app's title is invalid; the three "without a good token nobody learns…"; test_a_title_refused_leaves_the_token_usable(); test_a_name_or_title_taken_while_the_app_was_made_is_refused_and_undone() (2 ids); test_names_and_titles_are_compared_and_the_app_saved_under_the_shared_lock_and_nothing_slow_is_under_it(); apps/domain/test_definition · test_a_title_may_not_be_another_apps(), test_a_new_name_may_not_be_another_apps_title() |
| RG-3 | doorman already has an app with this name | `Taken` 409 | PG: token claimed, then released | test_register · a registered name is taken; test_a_name_found_taken_frees_its_token() |
| RG-4 | Keycloak already has a client with this name | `Taken` 409 | PG: token claimed, then released | test_register · a name the identity system holds is taken; apps/adapters/test_keycloak_identity · test_a_conflicting_client_is_a_taken_name() |
| RG-5 | Keycloak fails while the client, its roles or its secret are made | `Unreachable` 503 | KC: client deleted again. PG: token released | test_register · an identity system that is down fails the registration; test_keycloak_identity · test_a_client_that_cannot_be_finished_is_removed() |
| RG-6 | OpenFGA fails making the store or its model | `Unreachable` 503 | FGA: store deleted again. KC: client deleted. PG: token released | test_register · a permission store that is down fails the registration; test_a_failed_registration_removes_what_it_made_and_frees_the_token(); apps/adapters/test_translations · test_a_store_whose_model_is_refused_is_removed() |
| RG-7 | Postgres cannot store the app | `Unreachable` 503 (500 if the error is Postgres's own) | FGA: store deleted. KC: client deleted, even if the store could not be. PG: token released | test_register · test_an_app_that_cannot_be_stored_frees_its_name() (2 ids) |
| RG-8 | The clean-up of RG-5 to RG-7 fails too | 503 or 500 | KC: an orphan client keeps the name taken. FGA: maybe an orphan store. PG: token released, no app | test_register · test_a_clean_up_that_fails_too_frees_the_token_but_leaves_the_name_taken() |
| RG-9 | Otherwise | `Registered(name, secret)` 201; the secret is shown once | KC: confidential client named as the app, PKCE, full scope off, 5-minute tokens, roles `member` + declared, service account. **Changed 2026-12-05:** the client is made disabled and enabled as the last step, once its roles exist (MO-7); no implicit flow, no direct grants; sign-out may return only to its redirect addresses; the four `doorman.brand.*` attributes written, empty when unset (test_keycloak_identity · test_a_new_client_is_enabled_only_once_its_member_role_exists(), test_a_branded_client_carries_every_brand_attribute()). FGA: store + model. PG: app row (enabled, no cut-off, no disables); token used for good | test_register · a valid token and definition register; test_keycloak_identity · test_a_new_client_cannot_see_other_apps_roles_and_uses_pkce(); test_translations · test_a_definition_becomes_a_model…; web/routes/test_registration · credentials are shown once registered |

### 2.3 `update` (app, `PUT /apps/self`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| UP-1 | The new definition is not valid. Checked before the lock | `Invalid` 422 | None | apps/application/test_update · an update cannot add a plain HTTP redirect |
| UP-2 | The app's lock cannot be had (section 5.1) | `Unreachable` 503 | None | test_update · a busy lock |
| UP-3 | No such app (cannot happen behind the gate) | `Missing` 404 | None | test_update · an unknown app is missing |
| UP-4 | Read **while holding the lock**: the app is disabled, or the caller's token was issued at or before the app's cut-off | `Refused` 401 | None | test_update · a disabled app is refused; a token from the second of the app's cut-off is refused; test_an_update_waiting_for_the_lock_does_not_land_after_a_disable(); test_an_update_on_a_token_cut_off_while_it_waited_does_not_land(); test_an_update_on_a_token_from_after_the_cut_off_lands() |
| UP-5 | The name differs from the app's | `Invalid` 422 "An app cannot change its name." | None | test_update · the name cannot change; test_a_refused_update_writes_no_permission_model() |
| UP-13 | **New 2026-12-05; changed 2026-12-05 (H-2).** The title equals another app's name or title (as RG-10; the app's own is skipped). Read under this app's lock before anything changes; and again **under the shared lock** `names and titles`, after Keycloak was changed and just before the save (5.3). An update without a title takes no shared lock | `Invalid` 422 "The title '…' is another app's name or title." | Before anything changes: none. Found under the shared lock: FGA has an unused newer model; KC given back the old definition (if that fails: 503, KC keeps the new one until an update succeeds) | test_update · an update cannot take another app's title; an app keeps its own title; test_a_title_taken_while_the_client_was_changed_is_refused_and_the_client_given_back_its_old_definition(); test_a_title_is_compared_and_saved_under_the_shared_lock_and_nothing_slow_is_under_it() |
| UP-6 | A role left out of the new definition is held by at least one person (asked of Keycloak) | `InUse` 409 | None | test_update · a role someone holds cannot be removed; apps/adapters/test_keycloak_identity · test_held_roles() |
| UP-7 | A role is granted on items of a type on which, in the new definition, it permits nothing (role removed, or emptied for that type) | `InUse` 409 | None | test_update · a granted role cannot be removed; apps/application/logic/test_removals |
| UP-8 | A type left out of the new definition still has registered resources | `InUse` 409 | None | test_update · a type with resources cannot be removed |
| UP-9 | Keycloak fails, while asked who holds roles or while being changed | `Unreachable` 503 | See 5.3 | test_update · an identity system that is down fails the update; test_an_update_the_identity_system_fails_keeps_the_old_definition_until_sent_again() |
| UP-10 | OpenFGA fails writing the new model | `Unreachable` 503 | None | test_update · a permission store that is down fails the update; test_an_update_the_permission_store_refuses_changes_nothing_else() |
| UP-11 | Otherwise | `Updated` 204 | FGA: new model. KC: new roles added, roles not in the definition deleted (never `member`), redirect addresses replaced; other client settings kept. **Changed 2026-12-05:** the four brand attributes are written every time (empty clears one), and sign-out addresses are set to the redirect addresses (test_keycloak_identity · test_an_update_that_drops_branding_clears_every_brand_attribute(), test_an_update_lets_an_app_registered_before_sign_out_return_to_its_addresses()). PG: definition and model ID; **disabled flag, disables and cut-off untouched** | test_update · an unused role can be removed; test_an_update_is_sent_to_the_identity_system_and_kept(); test_keycloak_identity · test_an_update_keeps_other_client_settings_and_drops_removed_roles(); apps/adapters/test_db_repos · test_saving_an_app_again_never_undoes_a_disable(), …_a_cut_off() |
| UP-12 | A role people hold app-wide keeps its name but loses permissions | `Updated`: not "in use"; holders lose those permissions at once. Kept so by the owner (2026-12-04) | As UP-11 | test_update · a role people hold may lose a permission, as the owner decided |

UP-6 to UP-8 are reported together: "Still in use: …; …."

### 2.4 `set_enabled(false)`: disable (operator, `POST /apps/{app}/disable`)

`disables` is the app's count of disables asked for. "Mark disabled" is one statement: `disabled = true, disables =
disables + 1`.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| EN-1 | No such app | `Missing` 404 | None | apps/application/test_set_enabled · an unknown app is missing |
| EN-2 | The lock cannot be had | `Unreachable` 503 | PG: **marked disabled already**. KC: untouched (still issues tokens) | · test_a_disable_takes_effect_at_once_even_when_the_apps_lock_is_busy() |
| EN-3 | Keycloak fails | `Unreachable` 503 | PG: marked disabled. KC: unknown | · an identity system that is down is reported; test_a_disabled_app_is_refused_even_when_the_identity_system_failed() |
| EN-4 | Otherwise | `Switched(false)` 200 `{"enabled": false}` | PG: marked disabled before the lock and again after Keycloak answered. KC: client disabled. No cut-off | · an app is disabled; test_the_switch_is_stored_under_the_apps_lock() · disabling is kept; test_an_enable_that_finishes_while_a_disable_waits_does_not_win() |
| EN-5 | The app was already disabled | Same as EN-4 | Same | test_set_enabled · an app already disabled is disabled again |

### 2.5 `set_enabled(true)`: enable (operator, `POST /apps/{app}/enable`)

The enable reads `disables` when it begins (before the lock).

| ID | When | Result | State | Test |
|---|---|---|---|---|
| EN-6 | No such app | `Missing` 404 | None | test_set_enabled · an unknown app cannot be enabled |
| EN-7 | The lock cannot be had | `Unreachable` 503 | None | · test_an_enable_waits_for_the_lock_before_taking_effect() |
| EN-12 | Under the lock, `disables` has changed since the enable began: a disable was asked for meanwhile, whether or not it succeeded | `Switched(false)` 200 `{"enabled": false}` | None. KC untouched | · test_a_disable_asked_while_an_enable_waits_for_the_lock_wins_even_when_the_disable_fails() (2 ids) |
| EN-8 | Keycloak fails | `Unreachable` 503 | PG: unchanged (still disabled, no new cut-off). KC: unknown | · test_an_enable_the_identity_system_never_heard_of_is_not_kept() |
| EN-13 | A disable is asked for while Keycloak is being called: the last write finds `disables` changed | `Switched(false)` 200 `{"enabled": false}` | KC: client enabled, then **disabled again**. PG: still disabled (cut-off set if it was disabled) | · test_a_disable_asked_while_an_enable_holds_the_lock_wins_even_when_the_disable_fails() (2 ids) |
| EN-9 | The app was disabled (read under the lock) | `Switched(true)` 200 | KC: client enabled. PG: cut-off = now, **then** disabled = false, in one statement that holds only if `disables` is unchanged | · an app is enabled again; test_a_token_issued_before_an_app_is_enabled_again_stays_refused(); test_an_app_is_marked_enabled_only_once_its_cut_off_is_set(); test_an_enable_asked_after_a_disable_wins(); apps/adapters/test_db_repos · test_an_enable_never_undoes_a_disable_asked_after_it_began() |
| EN-10 | The app was not disabled | `Switched(true)` 200 | KC: enabled (no change). PG: disabled = false written (same condition); **no cut-off** | · test_enabling_an_app_already_enabled_leaves_its_tokens_working() |
| EN-11 | Postgres fails after Keycloak enabled the client | 500 | KC: enabled. PG: still disabled; cut-off set or not | · test_an_enable_that_cannot_be_recorded_leaves_the_app_refused_by_doorman() |

EN-13 and EN-9 are decided at the same write: EN-13 when the count changed, EN-9 or EN-10 otherwise.

### 2.6 `renew_secret` (operator, `POST /apps/{app}/secret`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RS-1 | No such app | `Missing` 404 | None | apps/application/test_renew_secret · an unknown app is missing |
| RS-2 | The lock cannot be had | `Unreachable` 503 | PG: **cut-off = now already written**. KC: secret unchanged | · test_old_tokens_are_cut_off_before_the_renewal_waits_for_the_lock() |
| RS-3 | Keycloak fails | `Unreachable` 503 | PG: cut-off set before the lock and again after the failure. KC: secret changed or not, nobody was told the new one | · an identity system that is down is reported; test_tokens_issued_while_the_renewal_waited_are_cut_off_too() · the identity system fails… |
| RS-4 | Otherwise | `Renewed(secret)` 200, shown once | KC: new secret. PG: cut-off = time before the lock, then = time after Keycloak answered | · a new secret is returned; test_a_secret_is_replaced_under_the_apps_lock(); test_a_token_issued_up_to_the_renewal_is_refused(); test_tokens_issued_while_the_renewal_waited… · the renewal succeeds |
| RS-5 | A cut-off earlier than the one in force is written | Ignored: a cut-off never moves back | None | · test_a_later_cut_off_is_not_moved_back_by_an_earlier_one(); apps/adapters/test_db_repos · test_a_cut_off_never_moves_back() |
| RS-6 | The app is disabled | Same as RS-4: allowed, stays disabled | Same | · a disabled app's secret is renewed; test_a_disabled_app_stays_disabled_after_its_secret_is_renewed() |
| RS-7 | Postgres fails writing the second cut-off | 500 | KC: secret changed and not shown. PG: cut-off at the first time only | · test_a_renewal_whose_second_cut_off_fails_keeps_the_first() |

### 2.7 `authenticate`, `authenticate_operator`, `throttle`, `give_back`

Sections 1.5 to 1.8.

### 2.8 What a definition must be (`Definition.check`, used by RG-1 and UP-1)

All tested in apps/domain/test_definition (4 valid ids, 34 invalid ids).

| Field | Rule |
|---|---|
| `name` | As IT-1 and IT-2 |
| `redirect_uris` | 1 to 20. Each at most 255 characters, `https://host[:port][/path or ?query]`; host of letters, digits, dots, hyphens only; no whitespace, `#`, `*` or backslash; so no wildcard, fragment or user part. `http://localhost` or `http://127.0.0.1` only when `ALLOW_LOCAL_REDIRECTS` is on |
| `home_url` | Optional; same rule as a redirect address. Also registered in Keycloak as a redirect address |
| `resource_types` | At most 20. Name: lowercase letter then up to 29 lowercase letters, digits or `_`; not `app`, `user`, `self`, `this`. 1 to 10 actions, each a name of the same form |
| `roles` | At most 30, at most 400 permissions in all. Name of the same form, not `member`. Each permission is `type:action` of a declared type and action |
| `branding` | **New 2026-12-05.** Optional; unknown fields in it are refused (422). `title`: 1 to 60 characters, no space at either end, no control, format or line-separator character, no mix of Latin with Cyrillic or Greek letters, not equal (ignoring case, spaces, letter width) to a name of IT-2. `welcome`: 1 to 200 characters, same character rules. `accent`: `#RRGGBB` with contrast of at least 4.5 to 1 on white. `logo`: `data:image/png`, `jpeg` or `webp`, base64 of at most 48 KiB, first bytes matching the type. Tests: apps/domain/test_definition · test_valid_branding_passes(), test_invalid_branding_is_rejected(), test_branding_with_nothing_set_is_no_branding(). Another app's name or title: RG-10, UP-13 |

---

## 3. `access` controller

### 3.1 Rows shared by the operations below

Every **change** (invite, add roles, remove roles, register resource, delete resource, grant, revoke) takes the
app's lock first, then reads the app, and carries the second the caller's token was issued. Check and the two
listings take no lock.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| AC-1 | (changes only) The app's lock cannot be had | `Unreachable` 503 | None | access/application/test_register_resource · a lock that cannot be had is reported; test_grant · test_no_change_is_made_when_the_apps_lock_cannot_be_had() (7 ids) |
| AC-2 | The app is not registered (cannot happen behind the gate) | `Rejected` 422 "The app does not exist." | None | test_invite · an unknown app is rejected; test_list_members, test_list_grants · an unknown app is rejected; access/application/logic/test_catalogs |
| AC-3 | The app is disabled. For a change: read **while holding the lock**, so also when the disable came while it waited | `Rejected` 422 "The app is disabled." | None | test_grant · test_no_change_lands_after_a_disable_that_came_while_it_waited() (7 ids); test_list_members, test_list_grants · a disabled app is rejected; test_check · a disabled app gets no answer |
| AC-4 | (changes only) The caller's token was issued at or before the app's cut-off, read **while holding the lock**, so also when the renewal or re-enable came while it waited | `Rejected` 422 "The caller's token was issued before the app's last cut-off: fetch a new token." | None | test_grant · a token from the second of the app's cut-off is rejected; test_no_change_lands_on_a_token_cut_off_while_it_waited() (7 ids); test_a_change_on_a_token_from_after_the_cut_off_lands() (7 ids); access/adapters/test_db · test_an_app_row_becomes_its_catalog() |

Every change reads and writes only under the lock: test_grant · test_every_change_reads_and_writes_under_the_apps_lock() (7 ids).

### 3.2 `invite` (`POST /invitations`)

**Changed 2026-12-05:** in the operation itself (`MembershipService.invite`), after the address is parsed (IN-1) and before the lock, in this order: `invite:<app>:<inbox>` counts the attempt (3 a minute, refusals
count too). Then `inbox-day:<app>:<inbox>` and `invite-day:<app>` are each **reserved**: counted before the
invitation runs (TH-1, so invitations at once cannot pass a cap together), not counted if refused (TH-5), and given
back (GB-1) if anything after them fails: a cap after it refuses, or the invitation answers anything but `Invited`,
or raises. Only invitations that succeed stay counted. A process that dies in between leaves its reservations counted.
Tests (**changed 2026-12-05**, they moved with the code): access/application/test_invite ·
test_each_invitation_limit_is_counted_over_its_own_window_per_app_and_inbox(),
test_a_failed_invitation_gives_back_its_daily_counts_but_not_the_minutes(),
test_an_invitation_that_succeeds_keeps_its_counts(),
test_a_daily_limit_that_refuses_gives_back_the_one_counted_before_it_and_invites_nobody(),
test_a_bad_address_is_refused_before_anything_is_counted(); access/adapters/test_apps_quotas (4 tests);
web/routes/test_members · test_a_limit_on_invitations_answers_429_with_when_to_come_back(). **live**: a rejected invitation left
`invite-day` at 0, a successful one made it 1.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| IN-1 | The address is not valid: over 254 characters, local part over 64, anything but letters, digits, `_ + - .` before the `@`, two dots in a row, a bad domain. Checked before the lock | `Rejected` 422 "The email address is not valid." | None. **Changed 2026-12-05:** no invitation cap is counted for an address that is not valid (it has no inbox) | access/application/test_invite · a bad address is rejected; access/domain/test_rules · test_a_bad_address_is_refused() |
| IN-2 | A role named is neither `member` nor declared by the app | `Rejected` 422 "The app has no role: …" | None | test_invite · a role the app never declared is rejected |
| IN-3 | Keycloak fails while finding, creating or reading the account | `Unreachable` 503 | KC: the account may have been created, without roles and without mail | test_invite · an identity system that is down is reported; test_an_identity_system_that_fails_after_making_the_account_leaves_it_without_roles_or_mail() |
| IN-4 | Another account uses the address as its sign-in name but not as its email | `Rejected` 422 "That address cannot be invited: …" | None | test_invite · test_an_address_that_cannot_have_an_account_is_rejected_with_its_reason(); access/adapters/test_keycloak_directory · test_an_address_held_only_as_a_sign_in_name_cannot_be_invited() |
| IN-5 | The account disappears between being found and being read | `Rejected` 422 "The person is not a member of the app." | None | test_invite · an account gone between being found and being read is rejected |
| IN-6 | The person does not hold `member`, and OpenFGA fails deleting grants left from before | `Unreachable` 503 | KC: account exists, roles unchanged. Grants: unchanged or partly deleted | test_invite · test_an_invitation_that_cannot_delete_leftover_grants_changes_no_role() |
| IN-7 | The person does not hold `member` (new, removed before, or removed by hand) | Continues at IN-9 | FGA then PG: every item grant of this person in this app deleted; **then KC: every role of this app they hold removed** | test_invite · test_an_invitation_starts_a_newcomer_without_leftover_grants() · someone who is not a member…; test_someone_who_was_not_a_member_holds_only_what_the_invitation_gives() (3 ids) |
| IN-8 | The person already holds `member` | Continues at IN-9 | Grants and roles kept | test_invite · a member keeps their grants; test_someone_who_was_not_a_member_holds_only_what_the_invitation_gives · a member keeps the roles they hold |
| IN-9 | Keycloak fails removing old roles (IN-7) or adding the roles | `Unreachable` 503 | KC: no roles added (one call). Someone who was not a member may already have lost their old roles | test_invite · test_an_invitation_whose_roles_cannot_be_added_leaves_someone_who_was_not_a_member_with_no_role() |
| IN-10 | The account is enabled and never finished its setup (address not verified, or a password still to set), and the setup mail cannot be sent | `Unreachable` 503 | KC: the roles **this** invitation added are removed. A member keeps the roles held before; someone who was not a member is left with **no role** of the app. The account stays | test_invite · test_an_invitation_of_a_member_whose_mail_fails_takes_back_only_the_roles_it_added(); test_a_failed_invitation_of_someone_who_was_not_a_member_leaves_them_no_role() |
| IN-11 | As IN-10, and taking the roles back fails too | `Unreachable` 503 | KC: the person is a member with the new roles and got no mail | test_invite · test_an_invitation_whose_mail_and_take_back_both_fail_leaves_a_member_without_mail() |
| IN-12 | The address has no account | `Invited(new user ID)` 200 | KC: account created (sign-in name = address, must set a password and verify the address); `member` + roles named; setup mail sent (valid 3 days; **changed 2026-12-05:** it always names the app, so its pages carry the app's branding, and returns to the app's home URL if it has one) | test_invite · an unknown address gets an account; a new account is emailed; test_an_invitation_with_roles_also_makes_the_person_a_member(); test_keycloak_directory · test_the_setup_link_lasts_three_days() |
| IN-13 | The account exists, enabled, setup never finished | `Invited(its ID)` 200 | KC: missing roles added; setup mail sent again | test_invite · an unfinished account is emailed again |
| IN-14 | The account exists and is active | `Invited(its ID)` 200 | KC: missing roles added. **No mail**, nothing else about the account changes | test_invite · an active account is not emailed; a known address keeps its account, whatever its case |
| IN-15 | The account exists and is disabled in Keycloak | `Invited(its ID)` 200 | KC: missing roles added. No mail | test_invite · a disabled account is not emailed |
| IN-16 | The person holds app roles but not `member` (left by hand in Keycloak) | As IN-12 to IN-15 | The old roles are **removed first** (IN-7, owner's decision 2026-12-04): afterwards they hold exactly `member` and the roles named | test_invite · test_someone_who_was_not_a_member_holds_only_what_the_invitation_gives() · a role left without membership is taken away; only the roles the invitation names are left |

### 3.3 `add_roles` (`PUT /users/{user_id}/roles/{role}`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| AR-1 | The role is neither `member` nor declared | `Rejected` 422 "The app has no role: …" | None | access/application/test_add_roles · an undeclared role is rejected |
| AR-2 | Keycloak fails | `Unreachable` 503 | None (one call) | · an identity system that is down is reported |
| AR-3 | The account does not exist, or does not hold `member` (same answer for both) | `Rejected` 422 "The person is not a member of the app." | None | · a non-member is rejected; an unknown account looks like a non-member; access/domain/test_rules · test_only_a_member_passes_the_membership_requirement() |
| AR-4 | Otherwise | `Done` 204 | KC: role mapping added. This process's stored answer for the person dropped | · a member gets a role; test_adding_a_role_looks_at_the_person_afresh() |
| AR-5 | The role is `member` | AR-3 for a non-member (so this never makes a member), AR-4 without effect for a member | | · member cannot be added: only an invitation makes a member; member added to a member changes nothing |

### 3.4 `remove_roles` (`DELETE /users/{user_id}/roles/{role}`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RR-1 | The role is neither `member` nor declared | `Rejected` 422 | None | access/application/test_remove_roles · an undeclared role is rejected |
| RR-2 | The role is `member`, and OpenFGA fails deleting the person's item grants | `Unreachable` 503 | The person is still a member; records kept (FGA may have deleted some batches) | · test_a_removal_that_cannot_delete_grants_leaves_the_person_a_member_with_the_record() |
| RR-3 | Keycloak fails (reading the person, or removing roles) | `Unreachable` 503 | For `member`: item grants already gone, the person still a member with their app-wide roles | · an identity system that is down is reported; test_a_removal_the_identity_system_fails_leaves_a_member_without_item_grants() |
| RR-4 | The account does not exist, or holds no role in this app (same answer for both) | `Done` 204 | For `member`: any item grants left for that ID are deleted (FGA then PG). Otherwise none | · an unknown account has nothing to remove; a stranger to the app has nothing to remove; test_removing_member_deletes_leftover_grants_whatever_the_identity_system_says() (2 ids) |
| RR-5 | The role is `member` | `Done` 204 | FGA then PG: all the person's item grants in this app deleted. Then KC: **every** role of this app the person holds removed. The account stays | · test_removing_member_takes_every_role_and_item_grant(); test_removing_a_person_removes_all_their_item_grants_and_nobody_elses() |
| RR-6 | Another role | `Done` 204 | KC: that role removed, also from someone who holds it without `member`. Item grants kept | · a role is removed; test_removing_another_role_keeps_item_grants(); test_a_leftover_role_without_membership_can_still_be_removed() |
| RR-7 | Postgres fails between the OpenFGA delete and the last record | 500 | FGA: grants gone. PG: some records left without effect. Still a member | · test_a_removal_postgres_fails_part_way_keeps_the_record_and_the_member() |

### 3.5 `register_resource` (`PUT /resources/{type}/{id}`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RE-1 | The app did not declare the type | `Rejected` 422 "The app has no such resource type or action." | None | access/application/test_register_resource · an undeclared type is rejected |
| RE-2 | The ID is not 1 to 128 of letters, digits and `_ - . @ \| =` | `Rejected` 422 | None | · an ID that could name a relation is rejected; access/domain/test_rules · test_a_resource_id_that_could_confuse_the_store_is_refused() |
| RE-3 | Otherwise (also when already registered) | `Done` 204 | PG: resource row. Nothing in FGA. No cap on how many | · a declared type is registered; registering twice is harmless |

### 3.6 `delete_resource` (`DELETE /resources/{type}/{id}`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| DR-1 | The type is not declared, or the item is not registered for this app | `Rejected` 422 | None | access/application/test_delete_resource · an unknown item is rejected; an undeclared type is rejected |
| DR-2 | OpenFGA fails deleting the item's grants | `Unreachable` 503 | The item and every record stay (FGA may have deleted some batches of 100) | · a permission store that is down is reported; test_a_deletion_that_cannot_remove_grants_keeps_the_item_and_the_record() |
| DR-3 | Otherwise | `Done` 204 | FGA: the item's grants deleted. Then PG: their records, then the item | · a registered item is deleted; test_deleting_an_item_removes_its_grants() |
| DR-4 | Postgres fails part-way | 500 | FGA: grants gone. PG: item and some records remain | · test_a_deletion_postgres_fails_part_way_keeps_the_item_and_its_records() |

### 3.7 `grant` (`PUT /resources/{type}/{id}/grants/{user_id}/{role}`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| GR-1 | The type is not declared | `Rejected` 422 "The app has no such resource type or action." | None | access/application/test_grant · an undeclared type is rejected |
| GR-2 | The item is not registered for this app | `Rejected` 422 "The resource is not registered." | None | · an unknown item is rejected |
| GR-3 | The role has no permission on this type (so also `member`, and any undeclared role) | `Rejected` 422 "The role '…' permits nothing on '…'." | None | · a role that permits nothing there is rejected; tests/kernel/logic/test_roles |
| GR-4 | Keycloak fails reading the person | `Unreachable` 503 | None | · an identity system that is down |
| GR-5 | The account does not exist, or does not hold `member` (read fresh, not from the 30-second answer) | `Rejected` 422 "The person is not a member of the app." | None | · a non-member is rejected; an unknown account is rejected; test_a_grant_looks_at_the_person_afresh() |
| GR-6 | OpenFGA fails writing | `Unreachable` 503 | PG: the record **stays**, without effect | · a permission store that is down; test_a_grant_is_recorded_before_it_takes_effect() |
| GR-7 | Otherwise (also when already granted) | `Done` 204 | PG: grant record, **then** FGA: the tuple | · a member is granted a role on an item; access/adapters/test_openfga_relations · test_writes_and_deletes_are_repeatable() |

### 3.8 `revoke` (`DELETE /resources/{type}/{id}/grants/{user_id}/{role}`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RV-1 | The type is not declared, or the item is not registered | `Rejected` 422 | None | access/application/test_revoke · an unknown item is rejected; an undeclared type is rejected |
| RV-2 | The role has no permission on this type | `Rejected` 422 | None | · a role that permits nothing there is rejected |
| RV-3 | OpenFGA fails | `Unreachable` 503 | Record and effect both stay | · a permission store that is down is reported; test_a_revocation_that_fails_stays_on_record() |
| RV-4 | Otherwise. The person need not be a member or exist; a grant never made is fine | `Done` 204 | FGA: tuple deleted, **then** PG: record deleted | · a grant is revoked; revoking what was never granted is harmless; test_revoking_removes_the_record_and_the_effect() |
| RV-5 | Postgres fails after OpenFGA deleted | 500 | Effect gone, record stays | · test_a_revocation_postgres_fails_after_the_store_keeps_the_record_without_effect() |

### 3.9 `check` (`POST /check`)

No lock, no cut-off test beyond the gate's (it changes nothing). Changes nothing anywhere, except this process's
stored answer about the person (30 seconds).

| ID | When | Result | State | Test |
|---|---|---|---|---|
| CK-1 | The item's type is not declared, or the item is not registered **for the calling app** | `Rejected` 422 | None | access/application/test_check · an unknown item is rejected; another app's item is unknown |
| CK-2 | The permission is not `type:action` with the item's own type and one of its declared actions | `Rejected` 422 "The app has no such resource type or action." | None | · a permission of another type is rejected; access/domain/test_rules · test_a_catalog_refuses_what_the_app_never_declared() |
| CK-3 | Keycloak fails (and no stored answer under 30 seconds old) | `Unreachable` 503, never "allowed" | None | · an identity system that is down gives no answer; access/adapters/test_keycloak_directory · test_an_identity_system_that_fails_is_never_read_as_an_answer() |
| CK-4 | The account does not exist (or the ID is not an account ID) | `Denied` 200 `{"allowed": false}` | None | · an unknown account is denied; access/adapters/test_account_ids |
| CK-5 | The account is disabled in Keycloak | `Denied` | None | · a disabled account is denied |
| CK-6 | The person does not hold `member`, whatever else they hold or were granted | `Denied` | None | · a non-member is denied even with a leftover grant |
| CK-7 | No role of the app includes the permission | `Denied`; OpenFGA is not asked | None | · an action no role includes is denied |
| CK-8 | OpenFGA fails | `Unreachable` 503 | None | · a permission store that is down gives no answer; access/adapters/test_openfga_relations · test_a_permission_store_that_fails_gives_no_answer() |
| CK-9 | The person holds, app-wide, a **declared** role that includes the permission | `Allowed` 200 `{"allowed": true}` | None | · an app-wide role counts on every item; test_openfga_relations · test_a_check_asks_with_app_wide_roles_as_context() |
| CK-10 | The person was granted, on this item, a role that includes the permission | `Allowed` | None | · an item role counts |
| CK-11 | Otherwise | `Denied` | None | · a role without the permission is denied; test_openfga_relations · test_only_a_yes_allows() |
| CK-12 | A role given by hand in Keycloak that the app never declared | Ignored | None | · test_a_check_may_use_a_cached_person_and_asks_only_about_declared_roles(); test_rules · test_only_declared_roles_take_part_in_a_check() |
| CK-13 | The answer about the person (exists, enabled, roles) is under 30 seconds old | Reused. Dropped at once by any role change made through **this process**; not by a change made in Keycloak by hand or by another process | Memory only | test_keycloak_directory · test_a_stale_answer_is_reused_for_30_seconds_and_dropped_on_a_role_change(), test_an_answer_fetched_before_a_role_change_is_not_kept_after_it(), test_a_role_change_that_fails_part_way_drops_the_stored_answer() |
| CK-14 | A member who was invited and never set a password | Treated as any member | None | · a member who never set a password counts as any member |

AC-3 for a check: test_check · a disabled app gets no answer (it sits before CK-1).

### 3.10 `list_members` (`GET /members`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LM-1 | Keycloak fails | `Unreachable` 503 | None | access/application/test_list_members · an identity system that is down |
| LM-2 | Otherwise | `MembersListed`: everyone holding `member` or a declared role, with those roles only, ordered by address then ID. People holding a role without `member` are listed. Not paged. A snapshot | None | · everyone holding a role is listed, members or not; members are listed by address…; a role the app did not declare is not listed…; access/adapters/test_keycloak_directory · test_members_are_read_page_by_page_for_every_role_of_the_app() |

### 3.11 `list_grants` (`GET /grants`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LG-1 | Otherwise (after AC-2, AC-3) | `GrantsListed`: every grant **record** of the app, ordered by type, item, person, role. A record without effect (GR-6) is listed too | None | access/application/test_list_grants · every grant is listed in order of item…; an app without grants lists none; access/adapters/test_db · test_every_grant_of_one_app_is_listed() |
| LG-2 | Postgres fails | 500 (no `Unreachable` variant) | None | · test_grants_that_cannot_be_read_are_an_error_not_an_empty_list() |

---

## 4. `logs` controller

### 4.1 `push` (`POST /logs`)

Rows LP-1 to LP-4 are decided in the route, before the controller. "Data" is what Loki counts against its own limit:
each line and the `service` and `container` kept beside it, in bytes (logs/domain/test_batch · test_size, 2 ids).

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LP-1 | Not `Content-Type: application/x-protobuf`, or a `Content-Encoding` other than `snappy` | 415 | None | web/routes/test_logs · test_only_what_alloy_sends_is_taken() (3 ids) |
| LP-2 | 8 pushes are already in flight in this process, or 2 for this app | 503 with `Retry-After: 1`; the body is not read | None | · test_a_push_is_turned_away_before_its_body_is_read_when_no_place_is_free() (2 ids); test_an_app_holding_its_places_leaves_the_others_theirs() |
| LP-3 | The body is over 2 MiB, declared or as it arrives | 413 | None; place freed | · test_a_body_too_large_is_refused_before_it_is_read() (2 ids) |
| LP-4 | The body takes more than 10 seconds to arrive | 408 | None; place freed | · test_a_body_sent_too_slowly_is_refused_and_frees_its_place() |
| LP-5 | The body says it unpacks to more than 2 MiB, or holds more than 1,000 streams or 50,000 lines | `TooLarge` 413 | None | logs/application/test_push_logs · a batch that unpacks too large; logs/adapters/test_loki_batch_reader · test_a_batch_that_unpacks_too_large_is_refused_before_unpacking(), test_a_batch_of_too_many_streams_or_lines_is_refused() |
| LP-6 | The body is not Loki's push protocol, or a stream's labels are over 4 KiB | `Invalid` 400 | None | test_push_logs · a batch that cannot be read; test_loki_batch_reader · test_a_body_that_is_not_the_push_protocol_or_breaks_a_rule_is_refused() (19 ids) |
| LP-7 | Any line is dated more than an hour before now or more than five minutes after, or is over 256,000 bytes | `Invalid` 400; the **whole batch** is refused, reading stops at that line | None | test_push_logs · a line dated long ago is refused; logs/domain/test_batch · test_a_line_out_of_bounds_refuses_the_batch() |
| LP-8 | A `service` or `container` label is not a plain name (1 to 128 letters, digits, `. _ -`, starting with a letter or digit) | `Invalid` 400, whole batch | None | test_batch · test_a_kept_label_that_is_not_a_plain_name_refuses_the_batch() |
| LP-9 | The batch holds no lines | `Stored(0)` 204 | None; Loki not called, no data counted | test_push_logs · test_nothing_is_stored_from_a_refused_or_an_empty_batch(); test_an_empty_batch_counts_no_data() |
| LP-13 | With this batch's data, the app would pass 60 MiB this minute (`logs-data:<app>`, TH-5) | `Limited(seconds until the minute ends)` 429 with `Retry-After` | None; the batch's data not counted | test_push_logs · a push past the app's data for the minute waits; test_the_data_counted_is_what_would_be_stored(); test_a_batch_past_the_data_limit_is_not_stored(); logs/adapters/test_apps_data_quota (2 tests); web/routes/test_logs · test_a_push_past_the_app_s_data_for_the_minute_is_told_when_to_come_back(). **live**: pushes 1 to 31 stored 59.1 MiB, push 32 got 429 with `Retry-After: 29` |
| LP-14 | Read just before Loki is called: the app is disabled, or the token was issued at or before its cut-off | `Refused` 401 | PG: the data counted. Loki: nothing | test_push_logs · a push from an app disabled since its token was checked is refused; a push on a token from the second of the app's cut-off is refused; a push on a token from after the cut-off is stored; test_a_disable_that_lands_while_the_batch_is_read_stops_it_before_it_is_stored(); logs/domain/test_sender; logs/adapters/test_db_senders; web/routes/test_logs · test_pushing_logs · an app disabled or cut off… |
| LP-10 | Loki is down, fails, or answers 429 | `Unreachable` 503 (the sender retries) | PG: the data counted. Loki: none, or (Loki's 429 per stream) possibly part; a resent line already stored is ignored by Loki (**live**) | test_push_logs · the store is down; logs/adapters/test_loki_log_store (3 ids) |
| LP-11 | Loki answers another 4xx | `Invalid` 400 (the sender drops the batch) | Loki: **keeps the lines of the batch it accepted** (**live**, 2026-12-04: a line too old and a line too long were refused, the other lines of the batch stored) | test_push_logs · a batch the store refuses for good is invalid; test_loki_log_store · Loki refuses the lines for good; Loki finds the batch too large |
| LP-12 | Otherwise | `Stored(lines)` 204 | PG: data counted. Loki: one stream labelled only `app=<the app the token names>`. `service` and `container` kept beside each line, not as labels. Every other label, the sender's `app` label, its metadata and `X-Scope-OrgID` are dropped | test_push_logs · a batch is stored; test_the_lines_are_stored_under_the_calling_app_s_name_only(); test_batch · test_only_the_service_and_container_are_kept_beside_each_line(); test_loki_log_store · test_an_app_s_lines_go_to_one_stream_named_for_it…; web/routes/test_logs · test_the_batch_is_pushed_as_sent_for_the_app_the_token_names() |

The place taken at LP-2 is freed whatever happens: web/routes/test_logs · test_a_finished_push_frees_its_place_whatever_the_answer(),
test_a_push_that_fails_unexpectedly_frees_its_place().

Alloy v1.22.0 on a 429 (**live**): it retries on its own backoff (after about 0.5, 1.7, 3.1, 6.5 and 13.6 seconds in
the run), ignores `Retry-After`, and delivered the batch on the sixth attempt. Its defaults stop after ten retries,
about eight and a half minutes.

---

## 5. Order and failure points

### 5.1 The app's lock

- One lock per app name (a Postgres advisory lock, on its own connection). Taken by: `update`, `set_enabled`,
  `renew_secret`, and the seven access changes (**new 2026-12-05:** and the calls with lists, section 7.3, some once per entry). **Not** by `register`, `issue_token`, the gate, `check`, the listings
  or `push`.
- **New 2026-12-05 (H-2):** one more lock of the same kind, shared by all apps, keyed `names and titles` (an app name
  holds no space, so it is never an app's own). Taken by `register` and by an `update` with a title, always after the
  app's own lock. It covers only reading every app's name and title, comparing (RG-10, UP-13) and saving the app or
  its definition: no Keycloak or OpenFGA call is made under it, so a slow one holds up no other app. The same limits
  apply: 10 in line per process, 30 seconds' wait, else `Unreachable`.
- At most 10 requests per process may hold or wait for one app's lock; the 11th is `Unreachable`. A waiter gives up
  after 30 seconds, also `Unreachable`. Operator calls share this line with the app's own changes.
- Decided **before** the lock: validation of a definition (UP-1) and of an address (IN-1); marking an app disabled
  (EN-2 to EN-4); the count of disables an enable starts from; the first cut-off of a renewal (RS-2 to RS-4); the
  whole gate, including the cut-off test (AU-6).
- Decided **under** the lock: whether the app is disabled and whether the caller's token is newer than its cut-off
  (UP-4, AC-3, AC-4), whether a disable was asked since an enable began (EN-12), everything else in a change.

So, in time order:

| A request… | …then this happens | Outcome |
|---|---|---|
| passed the gate and waits for the lock | the app is disabled | Refused when it gets the lock (UP-4, AC-3) |
| passed the gate and waits for the lock | the secret is renewed, or the app re-enabled | Refused when it gets the lock: its token is not newer than the cut-off (UP-4, AC-4) |
| holds the lock, already past those tests | the app is disabled, or its secret renewed | It finishes. A disable or renewal that gets the same lock returns only after it; one that cannot (EN-2, RS-2) answers 503 while it may still be writing |
| is a log push past the gate | the app is disabled or cut off before the push reaches Loki | Refused (LP-14). If it lands while Loki is being called, the lines are stored, before the disable can return only if Loki answers first |
| is a check or a listing in flight | the app is disabled | It finishes; it changes nothing |
| is an enable, begun | a disable is asked for, before or while the enable holds the lock | The disable wins: the enable answers `{"enabled": false}` (EN-12, EN-13) and leaves Keycloak off; doorman refuses the app even if the disable then answers 503 |
| is a disable, begun | an enable is asked for after it | The later enable wins once it has the lock after the disable, or loses to the disable's second write if it gets the lock first (the disable marks the app disabled again once Keycloak answered) |

### 5.2 `register`: steps and what a failure leaves

| Step | System | If this step fails |
|---|---|---|
| 1. Validate the definition | none | Nothing happened |
| 2. Claim the token (one statement: right digest, right name, unused, unexpired) | PG | Nothing happened |
| 3. **Changed 2026-12-05 (H-1):** read every app's name and title and compare (RG-10), only now that the token is claimed. Is the name in doorman? | PG | Token released |
| 4. Create the client (**changed 2026-12-05:** disabled), its roles; read its service account and secret; enable the client | KC | Client deleted; token released. If the delete fails too, or the answer to creating the client is lost: doorman never learns the client, makes no other clean-up and releases the token; the leftover client keeps the name taken (409) until an administrator deletes it (guide, `operators.md`, "If a registration fails") |
| 5. Create the store and its model | FGA | Store deleted (if it was made); client deleted; token released |
| 6. **Changed 2026-12-05 (H-2):** under the shared lock `names and titles`, compare again (RG-10), then store the app | PG | Refused, the lock not had, or the store failed: store deleted, then client deleted (even if the store delete failed); token released. If the release fails too (500): no app, name free, token used; the operator issues a new one |
| A crash of the process between 2 and 6 | | The token stays used; whatever was made stays, with no app in doorman. The gate refuses the client (AU-3) |

Two registrations of one name at once (two tokens): Keycloak accepts one client; the other gets `Taken`. Two
registrations or updates that would clash by title at once: the one that reaches step 6 second is refused (RG-10)
and undone; until then Keycloak shows its title too.

### 5.3 `update`: steps under the lock

| Step | System | If this step fails |
|---|---|---|
| 1. Read the app; disabled? token newer than the cut-off? same name? | PG | Nothing changed |
| 2. Which removed roles do people hold? | KC | Nothing changed |
| 3. Types with resources, granted roles | PG | Nothing changed |
| 4. Write the new model | FGA | Nothing changed |
| 5. Add new roles, delete roles no longer declared, replace redirect addresses | KC | FGA has an unused newer model. KC is changed in part: a removed role may be gone while doorman still declares it (adding that role then answers 503 until the update is sent again) |
| 6. Save the definition and model ID. **Changed 2026-12-05 (H-2):** with a title, under the shared lock `names and titles`, after comparing again (UP-13) | PG | Refused, the lock not had, or the save failed: Keycloak is given back the old definition (if that fails too, as 5 with Keycloak fully changed). Checks go on using the old model and old definition |

Sending the same update again repairs 5 and 6 (test_update · test_an_update_the_identity_system_fails_keeps_the_old_definition_until_sent_again()).

### 5.4 Disable, enable, renew

| Operation | Order | A failure leaves |
|---|---|---|
| Disable | PG mark disabled, count +1 (no lock) → lock → KC client off → PG mark disabled again | After the first step doorman refuses the app whatever fails next, and no enable that began before it can undo it (EN-12, EN-13). Keycloak may still let the client sign people in and issue tokens until a disable succeeds |
| Enable | read the count (no lock) → lock → count changed? stop → KC client on → PG cut-off (only if it was disabled) → PG flag off if the count is unchanged, else KC client off again | The app stays refused by doorman unless every step succeeded. Keycloak may be enabled while doorman is not (EN-8, EN-11, or the client-off call of EN-13 failing) |
| Renew | PG cut-off (no lock) → lock → KC new secret → PG cut-off again (also when Keycloak failed) | Tokens up to the last cut-off written are refused. Without the lock (RS-2): only those up to the first, the secret unchanged, so tokens issued on it during the wait work: renew again. The secret may have changed without anyone being told it (RS-3): renew again |

### 5.5 Access changes: which side is written first

The rule in every one: **the record in Postgres never shows less than OpenFGA holds.**

| Operation | Order | A failure in between leaves |
|---|---|---|
| Grant | PG record → FGA tuple | A record without effect (listed, counts as "in use", removable) |
| Revoke | FGA tuple → PG record | A record without effect |
| Delete resource | FGA tuples of the item → PG records → PG item | The item, with records without effect |
| Remove `member` | FGA tuples of the person → PG records → KC roles | Still a member, with fewer or no item grants. Never a non-member who keeps grants |
| Invite | KC find or create → (not a member: FGA tuples → PG records → KC remove every app role) → KC add roles → KC mail → (mail failed: KC remove the roles just added) | An account without roles; or a member who got no mail (IN-11) |
| Add role, remove another role | one KC call | Nothing, or all of it |

### 5.6 Log push

`gate → format (415) → place (503) → body (413, 408) → unpack and check every line → data this minute (429) → app
enabled and token newer than its cut-off (401) → one call to Loki → place freed`. Nothing is written to Loki before
that call. doorman sends a batch whole or not at all; Loki keeps the accepted lines of a batch it answers 4xx to
(LP-11, live).

---

## 6. Counts

| | |
|---|---|
| Operations | 29 (apps 10, access 18, logs 1); 20 before section 7 |
| Matrix rows | Sections 1 to 5: 170 (RG-10, UP-13 and IT-6 added 2026-12-05). Section 7 counts its own. Before: web gate 19; `apps` 65 (`authenticate` 8, `authenticate_operator` 5, `throttle` 5, `give_back` 1, `issue_token` 5, `register` 9, `update` 12, enable and disable 13, `renew_secret` 7); `access` 69 (4 shared); `logs` 14. New since the first version: TH-5, GB-1, EN-12, EN-13, AC-4, LP-13, LP-14 |
| Rows marked **untested** | 0 (the 27 of the first version now have tests) |
| Rows tested, with a named gap | 0 (the 10 of the first version are closed) |
| Rows also checked live | LP-10, LP-11, LP-13; the invitation caps of 3.2 |

---

## 7. New paths (2026-12-05)

**Everything in this section is new.** It maps code built after the rules of 2026-12-04; the rules these rows
uphold, P-01 to P-33, were **approved by the owner on 2026-12-05** and are in `invariants.md` (sections H to M),
which names the Lean proof of each, where there is one (`lean/README.md`). Rows are read top to bottom as elsewhere.
H-1 to H-14 are the holes listed in `proposed.md`: H-4 and H-5 were decided on 2026-12-05 (kept as they are); H-10
to H-14 were five places where the code did less than an approved rule says, and the code was changed for each the
same day (the rows say "Changed 2026-12-05": LS-4, LS-7, LS-9, LS-D0, LS-D5, LS-V0, LS-V4, RL-4 to RL-8, SS-15,
SS-17, SS-18).

### 7.1 Routes and their gates

| Route | Operation | Gate | Counters (per minute) |
|---|---|---|---|
| `POST /resources/{type}/register` (`ids`, optional `owner` + `role`) | `register_resources` | app, general | as G-02, G-05, then LS-1 |
| `POST /resources/{type}/delete` (`ids`) | `delete_resources` | app, general | the same |
| `POST /resources/{type}/{id}/grant`, `/revoke` (`user_ids`, `roles`) | `grant_roles`, `revoke_roles` | app, general | the same |
| `POST /invitations` with `email` a list | `invite_each` | app, general | the same, then the invitation caps for each address (IE-6, IE-7) |
| `POST /users/{id}/roles/add`, `/roles/remove` (`roles`) | `add_roles`, `remove_roles` (as before, with several roles) | app, general | as G-02, G-05, then LS-1 |
| `POST /members/remove` (`user_ids`) | `remove_members` | app, general | the same |
| `POST /check` with `permission` a list | `check_each` | app, checks | `check-ip`, `check-app`: **one** check whatever the list's length |
| `POST /check/list` | `list_allowed` | app, checks | `check-ip:<address>` 1200, `check-app:<app>` 600 |
| `GET /apps/self` | `read_definition` | app, general | `ip:<address>` 1200, `app:<app>` 600 |
| every route but `/logs` | | body limit, **before** the gate | none (7.2) |

Every list field takes at most 100 entries, and unknown fields are refused, in the route (G-07). The single routes
are unchanged. Tests: web/routes/test_resources · test_a_call_with_lists_is_one_request_that_counts_each_change(),
test_a_list_that_is_not_one_never_reaches_the_controller(), test_a_list_call_carries_when_the_callers_token_was_issued(),
test_several_permissions_count_as_one_check(), test_listing_allowed_items_is_counted_with_checks();
web/routes/test_members · test_a_call_with_a_list_is_one_request_that_counts_each_change(),
test_a_list_that_is_not_one_never_reaches_the_controller(); web/routes/test_registration ·
test_reading_the_definition_is_counted_with_changes().

### 7.2 Body limit (`app/web/body_limit.py`, before every gate)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| BL-1 | The path is `/logs` | Passed on unread; `/logs` keeps its own limit (LP-3) | None | web/test_body_limit · test_logs_keep_their_own_larger_limit() |
| BL-2 | `Content-Length` is not a number, or is over 262,144 | 413 "The request body is larger than 256 KiB.", `Connection: close`; the token is not looked at, nothing is parsed | None; **no limit counts it** | · test_a_body_over_256_kib_is_refused_before_the_token_is_checked() |
| BL-3 | The body, as it arrives, passes 262,144 bytes | 413, the rest is not read | None | · the same test |
| BL-4 | Otherwise | The whole body is read (no time limit), then the gate runs | None | · test_a_body_up_to_the_limit_reaches_the_route_whole(), test_the_largest_bodies_a_call_may_send_fit() |

### 7.3 Calls with lists

#### Rows shared by every list form

Checked after the gate (G-01 to G-07), before the form's own rows.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LS-1 | The call would make *n* changes, 2 ≤ *n* ≤ 100, and *n* − 1 more would pass `app:<app>` (600) or `ip:<address>` (1200). *n* is: different IDs; people × roles; roles; address spellings given; people | 429 with `Retry-After`; the operation does not run | PG: the addition is not kept for the key that refused; if the app's key passed first, its addition stays | web/routes/test_resources · test_a_limit_counted_per_change_refuses_the_whole_call() |
| LS-2 | The call would make more than 100 changes (only people × roles can, the lists being capped at 100) | `Rejected` 422; LS-1 is skipped | PG: the gate's one count | access/application/logic · test_a_call_makes_at_most_a_hundred_changes() |
| LS-3 | An entry is given twice | Counted and done once | | each form's "duplicates count once" case |
| LS-4 | The form's checks passed, and then a dependency fails (lock, Keycloak, OpenFGA, mail); or, **changed 2026-12-05 (H-10)**, Postgres or anything unexpected fails once an entry was done **or once the current entry's writes have begun** (`part_way(done, writing=True)`); such an unexpected cause is logged with its traceback (`_partly`) | `PartlyDone` 503 "The call stopped part-way: some of its changes may have been made. Sending the same call again is safe." | The entries done stay done; the failing entry is left as the single call's failure leaves it | logic · test_a_failure_part_way_says_some_changes_may_have_been_made(), test_the_reason_keeps_the_cause_and_an_interruption_is_not_wrapped_twice(); web/routes/test_resources · test_a_call_with_lists_says_why_not_and_when_it_stopped_part_way() |
| LS-5 | The checks passed, at least one entry is done, and a later entry is refused under its own hold (the app was disabled, the token cut off, a person removed, an item deleted or taken meanwhile) | `PartlyDone` 422, the same words after the reason | The entries done stay done; the rest untouched | test_grant_roles · test_each_person_is_checked_again_under_the_lock_and_a_refusal_part_way_says_some_were_made(); test_invite_each, test_remove_members · test_a_disable_that_lands_part_way_stops_the_rest_and_says_some_were_made() |
| LS-6 | As LS-5, but the **first** entry is the one refused | The plain refusal (422, or 409 for LS-R6) | None | test_register_resources · test_a_disable_while_waiting_lands_nothing() |
| LS-7 | **Changed 2026-12-05 (H-10).** Postgres (or anything unexpected) fails before any entry is done **and before the first entry's first write**: a read under the first hold | 500 | None: nothing was written | test_register_resources · "the database reading the first item again, before any write"; test_grant_roles, test_revoke_roles, test_remove_members, test_invite_each · their "…, before any write" cases; test_remove_roles_each · test_a_database_failure_before_any_write_is_left_as_it_is() |
| LS-9 | **New 2026-12-05 (H-10).** No entry is done yet, the first entry's writes have begun, and Postgres or anything unexpected fails (before: 500) | LS-4 (503) | What was written stays, as the single call's failure leaves it. Said also when the very first write itself failed and nothing changed (the safe side, as H-8) | access/application/logic/test_changes · test_a_failure_once_a_write_was_begun_says_some_changes_may_have_been_made(); each form's test_a_failure_in_the_first_…_says_some_changes_may_have_been_made_once_a_write_was_begun(); test_register_resources · test_an_unexpected_error_that_stops_a_call_part_way_is_still_logged_with_its_cause() |
| LS-8 | The same call is sent again after LS-4 or LS-5 and passes | The form's "done" | The state of the call having succeeded once | each form's test_sent_again_after_a_failure_part_way_the_call_finishes() |

The answer never names which entries were done.

#### `register_resources` (`POST /resources/{type}/register`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LS-R1 | `owner` without `role`, or `role` without `owner` (route) | 422 "Give an owner and a role together, or neither." | None | web/routes/test_resources · test_a_list_that_is_not_one_never_reaches_the_controller() |
| LS-R2 | Read **without** the lock: the app is unknown, disabled, or the token is not newer than the cut-off (AC-2 to AC-4) | `Rejected` 422 | None | test_register_resources · a disabled app; a token from before the cut-off |
| LS-R3 | The type is not declared, or an ID is not valid (RE-1, RE-2) | `Rejected` 422 | None | · one bad ID refuses the whole call; test_one_bad_entry_changes_nothing() |
| LS-R4 | With an owner: the role permits nothing on the type (GR-3) | `Rejected` 422 | None | · an owner's role that permits nothing there |
| LS-R5 | With an owner: Keycloak fails, or the owner is not a member, read fresh (GR-4, GR-5) | `Unreachable` 503, or `Rejected` 422 | None | · an identity system that is down; an owner who is not a member |
| LS-R6 | With an owner: an item is already registered, someone holds a role on it (on record), and the owner does not hold this role on it | `Conflicting` 409; the whole call | None | · an existing item someone else holds a role on refuses the whole call; test_an_existing_item_held_otherwise_refuses_the_whole_call_and_changes_nothing(); web/routes/test_resources · test_registering_items_that_would_take_one_from_someone_answers_409() |
| LS-R7 | Then, **for each item, under its own hold of the lock**: the lock cannot be had | First item: `Unreachable` 503. Later: LS-4 | Items before it are done | · test_each_item_takes_the_lock_alone_and_every_write_is_under_it() |
| LS-R8 | Under the hold, LS-R2 to LS-R6 are read again and one refuses | LS-6 for the first item, LS-5 after | | · test_a_disable_while_waiting_lands_nothing(), test_an_item_taken_between_the_checks_and_its_turn_stops_the_call_part_way() |
| LS-R9 | With an owner: OpenFGA fails writing the grant; or (**changed 2026-12-05**, LS-9) Postgres fails storing the item or the grant's record, for the first item too | LS-4 (503) | PG: this item and its grant record, without effect. Items before it done | · a permission store that fails part-way |
| LS-R10 | Otherwise | `Done` 204 | Per item: PG item row (also when already there); with an owner, PG grant record **then** FGA tuple. An existing item nobody holds a role on, or that the owner already holds the role on, goes through | · every item is registered; and its owner granted the role on each; test_an_existing_item_goes_to_its_owner_only_when_that_takes_nothing_from_anyone(); test_another_apps_items_are_untouched() |

Without an owner nothing reaches OpenFGA and LS-R4 to LS-R6 do not apply.

#### `delete_resources` (`POST /resources/{type}/delete`)

One hold of the lock for the whole list (H-4).

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LS-D0 | **New 2026-12-05 (H-11).** No item in the list | `Done` 204 after AC-2 to AC-4, read **without** the lock (`Rejected` 422 for a disabled app or an old token) | None; no lock | test_delete_resources · test_an_empty_list_changes_nothing_and_takes_no_lock(); an empty list for a disabled app; an empty list with a token from before the cut-off |
| LS-D1 | The lock cannot be had | `Unreachable` 503 | None | test_delete_resources · the app's lock cannot be had |
| LS-D2 | Under the lock: AC-2 to AC-4 | `Rejected` 422 | None | · a token from before the cut-off |
| LS-D3 | The type is not declared, or **any** item is not registered for this app | `Rejected` 422; none is deleted | None | · one unknown item refuses the whole call; test_one_bad_entry_changes_nothing() |
| LS-D4 | OpenFGA fails deleting the items' grants (batches of 100) | LS-4 (503) | Every item and every record stays; OpenFGA may have deleted some | · a permission store that is down may have acted; test_a_failure_leaves_every_item_registered_and_every_grant_on_record_so_the_call_can_be_sent_again() |
| LS-D5 | Postgres fails removing the records. **Changed 2026-12-05 (H-10): was 500** | LS-4 (503) | FGA: the grants are gone. PG: **nothing** removed (one transaction): every item and record stays | · the same test, "the database, after the store acted" |
| LS-D6 | Otherwise | `Done` 204 | FGA: every grant on the items deleted. Then PG, in one transaction: their grant records and the items | · every item is deleted; test_the_whole_list_is_deleted_under_one_hold_of_the_lock_and_every_write_is_under_it(); test_a_list_delete_that_failed_part_way_succeeds_when_sent_again(); test_another_apps_items_are_untouched() |

#### `grant_roles` (`POST /resources/{type}/{id}/grant`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LS-G1 | Read without the lock: AC-2 to AC-4; the type is not declared or the item not registered (GR-1, GR-2) | `Rejected` 422 | None | test_grant_roles · an unknown item; a disabled app; a token from before the cut-off; an empty list for a disabled app |
| LS-G2 | A role permits nothing on the type (GR-3) | `Rejected` 422 | None | · one role that permits nothing there refuses the whole call |
| LS-G3 | No people, or no roles | `Done` 204 | None; no lock | · test_empty_lists_change_nothing_and_take_no_lock() |
| LS-G4 | Two or more people: Keycloak fails, or one is not a member, read fresh | `Unreachable` 503, or `Rejected` 422 | None | · an identity system down; one non-member refuses the whole call; test_one_bad_entry_changes_nothing() |
| LS-G5 | Then, **for each person, under their own hold**: the lock cannot be had, or Keycloak fails reading the person | LS-4 (503), also for the first person | People before are done | · test_each_person_takes_the_lock_alone_and_every_write_is_under_it() |
| LS-G6 | Under the hold, LS-G1, LS-G2 and the person's membership are read again and one refuses | LS-6 for the first person, LS-5 after | | · test_each_person_is_checked_again_under_the_lock…(), test_each_persons_membership_is_read_again_under_the_lock() |
| LS-G7 | OpenFGA fails writing a grant; or (**changed 2026-12-05**, LS-9) Postgres fails at a record, for the first person too | LS-4 (503) | PG: that record stays without effect; this person's earlier roles and the people before are done | · a permission store that fails part-way |
| LS-G8 | Otherwise | `Done` 204 | Per person, per role: PG record **then** FGA tuple (GR-7) | · members are granted every role; test_a_call_with_lists_does_what_the_single_grants_do(); test_another_apps_grants_are_untouched() |

#### `revoke_roles` (`POST /resources/{type}/{id}/revoke`)

One hold of the lock for the whole list.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LS-V0 | **New 2026-12-05 (H-11).** No people, or no roles | `Done` 204 after the checks of LS-V2, read **without** the lock | None; no lock | test_revoke_roles · test_empty_lists_change_nothing_and_take_no_lock(); an empty list for a disabled app |
| LS-V1 | The lock cannot be had | `Unreachable` 503 | None | test_revoke_roles · the app's lock cannot be had |
| LS-V2 | Under the lock: AC-2 to AC-4; type not declared or item not registered; a role permits nothing on the type | `Rejected` 422 | None | · an unknown item; one role that permits nothing there refuses the whole call; an empty list for a disabled app |
| LS-V3 | OpenFGA fails (one call for every tuple) | LS-4 (503) | Every record stays | · a permission store that is down may have acted; test_a_permission_store_that_is_down_leaves_every_grant_on_record() |
| LS-V4 | Postgres fails removing a record. **Changed 2026-12-05 (H-10): was 500 for the first record** | LS-4 (503), for the first record too. Postgres failing at the reads before any write: 500 (LS-7) | FGA: all effects gone. PG: the records not yet removed stay, without effect | · the database failing part-way; test_a_failure_before_any_record_is_removed_says_some_changes_may_have_been_made_once_a_write_was_begun() |
| LS-V5 | Otherwise. People need not be members; a grant never made is fine | `Done` 204 | FGA: the tuples deleted. Then PG: the records, one by one | · every role is taken from every person; people need not be members…; test_one_hold_of_the_lock_covers_every_write() |

#### `invite_each` (`POST /invitations`, `email` a list)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| IE-1 | An address is not valid (IN-1) | `Rejected` 422 | None, nothing counted | test_invite_each · one bad address; test_one_bad_entry_changes_nothing() |
| IE-2 | More than 100 different addresses (spellings of one address, differing in case, are one) | `Rejected` 422 | None | LS-2 |
| IE-3 | Read without the lock: AC-2 to AC-4 | `Rejected` 422 | None | · a disabled app; a token from before the cut-off |
| IE-4 | A role is neither `member` nor declared (IN-2) | `Rejected` 422 | None | · an undeclared role |
| IE-5 | Two or more addresses: Keycloak fails, or another account holds one of them as its sign-in name and not as its email (IN-4). Up to two questions to Keycloak for each address | `Unreachable` 503, or `Rejected` 422 "That address cannot be invited: …" | None, nothing counted yet | · an identity system that is down; an address another account holds as its sign-in name refuses the whole call |
| IE-6 | `invite:<app>:<inbox>` (3 a minute) refuses for one of the addresses | `Limited` 429 | PG: the minute counts taken so far are kept (every attempt counts). No daily count. Nobody invited, no mail | · a limit that is reached; test_every_limit_is_counted_for_each_address_spellings_once() |
| IE-7 | `inbox-day:<app>:<inbox>` (10) or `invite-day:<app>` (200) refuses for one of the addresses | `Limited` 429 | PG: every daily count taken for this call given back; minute counts kept. Nobody invited | · test_a_limit_that_refuses_one_address_refuses_the_call_gives_back_every_daily_count_and_sends_nothin…() |
| IE-8 | Then, **for each address, under its own hold**, the steps of IN-2 to IN-16. The lock, Keycloak, OpenFGA or the mail fails; or (**changed 2026-12-05**, LS-9) Postgres or anything unexpected fails once this address's account was made or a write begun (reading the grants of someone who left, before any write, for the first address: 500, LS-7) | LS-4 (503), also for the first address | Addresses before are invited and keep their daily counts; the failing one is as IN-3, IN-6, IN-9 to IN-11 leave it; its daily counts and those of the addresses after it are given back | · mail that fails part-way; test_each_address_takes_the_lock_alone_and_every_write_is_under_it(); test_sent_again_after_a_failure_part_way_the_call_finishes() |
| IE-9 | Under a hold, the app or the roles are read again and refuse | LS-6 for the first address (every daily count given back), LS-5 after (given back for the addresses not invited) | | · test_a_disable_that_lands_part_way_stops_the_rest_and_says_some_were_made() |
| IE-10 | Otherwise | `InvitedEach` 200 `{"user_ids": {address as given: user ID}}`; every spelling of one address has the same ID | Per address as IN-12 to IN-16; counts kept | · every address is invited; spellings of one address are invited once and each answered; test_a_call_with_a_list_does_what_the_single_invitations_do(); test_inviting_someone_who_left_drops_their_grants_in_that_app_only(); web/routes/test_members · test_inviting_a_list_answers_each_address_and_counts_each_address_given_as_a_change() |

A list of exactly one address skips IE-5 and meets IN-4 under its hold. Two addresses of one inbox (`a@x`, `a+tag@x`)
are two addresses and count twice against that inbox's caps.

#### `add_roles_each`, `remove_roles_each` (`POST /users/{id}/roles/add`, `/roles/remove`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RL-1 | More than 100 different roles | `Rejected` 422 | None | LS-2 |
| RL-2 | No roles | `Done` 204 after AC-2 to AC-4, read without the lock | None; no lock | access/application/test_add_roles, test_remove_roles · an empty list for a disabled app; an empty list with a token from before the cut-off |
| RL-3 | Otherwise | As AR-1 to AR-5, or RR-1 to RR-7, for the whole list: every role is checked first; they are added, or removed, in **one** call to Keycloak (all or none). `member` among roles to remove removes the person (RR-5): for the answers of a failure, see RL-4 to RL-8 | As those rows | test_add_roles, test_remove_roles; web/routes/test_members · test_a_role_change_acts_for_the_calling_app() |
| RL-4 | **New 2026-12-05 (H-10).** `/roles/remove` with `member` among the roles (`remove_roles_each`): the lock cannot be had | `Unreachable` 503 (RR as the single call) | None | access/application/test_remove_roles_each · the app's lock cannot be had |
| RL-5 | As RL-4, under the lock: Postgres fails reading the person's grants, before any write | 500 | None | · test_a_database_failure_before_any_write_is_left_as_it_is() |
| RL-6 | As RL-4, once the person's grants began to go: OpenFGA, Postgres or Keycloak fails (RR-2, RR-3, RR-7 for the single call, which keeps its 503, 503 and 500) | `PartlyDone` 503 (LS-4) | As RR-2, RR-3 or RR-7 leaves it: still a member, with fewer or no item grants, or records without effect | · the identity system down once the grants were dropped; the database after the store acted; test_sent_again_after_a_failure_part_way_the_call_finishes() |
| RL-7 | **Changed 2026-12-05 (H-14, the owner's decision).** `/roles/add` (`add_roles_each`), and `/roles/remove` without `member`: the lock cannot be had, or Keycloak fails reading the person, before the write | `Unreachable` 503, the plain one | None | access/application/test_add_roles_each · the app's lock cannot be had; the identity system down before the write; test_remove_roles_each · the identity system down before the write, without member |
| RL-8 | As RL-7: the one write to Keycloak fails (Keycloak, or anything unexpected, which is logged). Before: the plain 503 | `PartlyDone` 503 (LS-4) | None, or all (A7) | test_add_roles_each · the identity system down on the write; an unexpected error on the write; test_an_unexpected_error_on_the_write_is_still_logged_with_its_cause(); test_sent_again_after_a_failure_on_the_write_the_call_finishes(); test_remove_roles_each · the same, "without member" |
| RL-9 | The single-role routes (`PUT`, `DELETE /users/{id}/roles/{role}`) | Unchanged: AR-1 to AR-5, RR-1 to RR-7, the plain answers | | test_add_roles_each, test_remove_roles_each · test_the_single_form_keeps_its_plain_answer_when_the_write_fails() |

#### `remove_members` (`POST /members/remove`)

| ID | When | Result | State | Test |
|---|---|---|---|---|
| MR-1 | Read without the lock: AC-2 to AC-4 | `Rejected` 422 | None | test_remove_members · a disabled app; a token from before the cut-off |
| MR-2 | Then, **for each person, under their own hold**, RR-2 to RR-5 for `member`. The lock, OpenFGA or Keycloak fails; or (**changed 2026-12-05**, LS-9) Postgres fails once the person's grants began to go (reading their grants before any write, for the first person: 500, LS-7) | LS-4 (503), also for the first person | People before are wholly removed; the failing one is as RR-2 or RR-3 leaves them: still a member, with fewer or no item grants | · a permission store that fails part-way; test_each_person_takes_the_lock_alone_and_every_write_is_under_it() |
| MR-3 | Under a hold, the app is read again and refuses | LS-6 for the first person, LS-5 after | | · test_a_disable_that_lands_part_way_stops_the_rest_and_says_some_were_made() |
| MR-4 | Otherwise. A stranger or an unknown ID has nothing to remove (RR-4) | `Done` 204 | Per person: FGA then PG item grants, then KC every role of the app | · every person is removed; a stranger has nothing to remove; test_a_call_with_a_list_does_what_the_single_removals_do(); test_another_apps_grants_are_untouched() |

### 7.4 `check_each` (`POST /check`, `permission` a list)

No lock; changes nothing but this process's 30-second answer about the person. Counted as one check.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| CE-1 | The list, duplicates dropped, holds no permission or more than 20 | `Rejected` 422 | None | access/application/test_check_each · no permission at all is rejected; more than twenty permissions are rejected; duplicates count once toward the twenty; web/routes/test_resources · test_a_check_body_with_a_bad_list_never_reaches_the_controller() |
| CE-2 | AC-2, AC-3; the item's type is not declared or the item is not registered for the calling app (CK-1) | `Rejected` 422 | None | · an unknown item is rejected; another app's item is unknown; a disabled app gets no answer |
| CE-3 | **Any** permission is not `type:action` of the item's type and a declared action (CK-2) | `Rejected` 422: the whole call | None | · a permission of another type fails the whole request; an unknown action fails the whole request |
| CE-4 | Keycloak fails, with no answer under 30 seconds old (CK-3) | `Unreachable` 503 | None | · an identity system that is down gives no answer |
| CE-5 | The account does not exist, is disabled, or does not hold `member` (CK-4 to CK-6) | `CheckedEach`, every permission false; OpenFGA not asked | None | · a non-member is denied everything even with a leftover grant; a disabled account…; an unknown account… |
| CE-6 | A permission no role of the app includes (CK-7) | False for it; the others are still asked | None | · an action no role includes is a no, the others are still asked |
| CE-7 | OpenFGA fails, or leaves an action unanswered | `Unreachable` 503: no answer for any | None | · a permission store that is down gives no answer |
| CE-8 | Otherwise | `CheckedEach` 200 `{"allowed": {permission: true or false}}`, each as CK-9 to CK-12 would give, once, in the order given; **one** question to OpenFGA, with the person's declared roles | None | · each permission is answered on its own; an item role counts; a permission named twice is answered once; test_each_answer_is_what_a_single_check_gives(); test_the_permission_store_is_asked_once_with_declared_roles_and_a_cached_person() |

### 7.5 `list_allowed` (`POST /check/list`)

No lock. Body: `user_id`, `permission`, `resource_type`, optional `after` (an item ID), `limit` (100 when left out).

| ID | When | Result | State | Test |
|---|---|---|---|---|
| LA-1 | AC-2, AC-3 | `Rejected` 422 | None | access/application/test_list_allowed · an unknown app; a disabled app gets no answer |
| LA-2 | The type is not declared | `Rejected` 422 | None | · an undeclared type is rejected |
| LA-3 | The permission is not `type:action` of that type and a declared action | `Rejected` 422 | None | · a permission of another type is rejected; an undeclared action is rejected |
| LA-4 | `limit` is not 1 to 100, or `after` is not an item ID | `Rejected` 422 | None | · an empty page is rejected; a page over a hundred items is rejected; a place that is no item ID is rejected; web/routes/test_resources · test_a_listing_body_that_is_not_valid_never_reaches_the_controller() |
| LA-5 | Keycloak fails, with no answer under 30 seconds old | `Unreachable` 503 | None | · an identity system that is down gives no answer |
| LA-6 | The account does not exist, is disabled, or does not hold `member`; or no role includes the permission | `AllowedListed` 200 `{"resource_ids": [], "next": null}`; the same for all of these | None | · a non-member lists nothing even with a leftover role and grant; a disabled account lists nothing; an unknown account lists nothing, as a non-member; an action no role includes lists nothing |
| LA-7 | The person holds, app-wide, a declared role that includes the permission | Candidates: the app's registered items of the type after `after`, by ID, `limit` + 1 of them | None | · an app-wide role lists every registered item of the type |
| LA-8 | Otherwise | Candidates: items of the type on which a grant **record** gives the person a role that includes the permission | None | · an item role lists that item only; roles without the permission list nothing; a grant on an item no longer registered is not listed |
| LA-9 | OpenFGA fails, or leaves a candidate unanswered | `Unreachable` 503 | None | · a permission store that is down gives no answer |
| LA-10 | Otherwise | `AllowedListed` 200: of the first `limit` candidates, those OpenFGA allows as a check would ask it, in ID order; `next` is the last candidate of the page when more exist, else null. A page may hold fewer than `limit` and still have a `next` | None | · a grant on record that the permission store does not hold is not listed; a long list comes in pages…; the last page says there is no next; a page may hold fewer items than asked…; another app's items and grants are never listed; test_the_list_holds_exactly_the_items_a_check_allows(); test_the_list_agrees_with_check_as_roles_grants_and_items_change(); test_a_page_asks_the_permission_store_about_no_more_items_than_it_holds() |
| LA-11 | Postgres fails reading the candidates | 500 | None | no test |

### 7.6 `read_definition` (`GET /apps/self`)

No lock.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| RD-1 | No such app (cannot happen behind the gate) | `Missing` 404 | None | apps/application/test_read_definition · an unknown app is missing |
| RD-2 | The app is disabled, or the token was issued at or before its cut-off (read once more, after the gate) | `Refused` 401 | None | · a disabled app is refused; a token from the second of the app's cut-off is refused |
| RD-3 | Otherwise | 200: `name`, `redirect_uris`, `home_url`, `resource_types`, `roles`, `branding`, as last registered or updated **successfully** (the logo as the `data:` address sent) | None | · an app reads what it last registered or updated; a token from after the cut-off reads it; test_an_update_that_succeeded_is_read_back_and_one_that_failed_is_not(); test_an_app_reads_only_its_own_definition(); web/routes/test_registration · test_reading_the_definition(), test_a_definition_is_read_for_the_calling_app_with_when_its_token_was_issued(); apps/adapters/test_db_repos · test_a_definition_stored_before_branding_reads_as_unbranded(), test_branding_is_read_back_exactly_as_sent() |

### 7.7 Members-only sign-in (Keycloak: `deploy/keycloak/`)

Not a doorman controller: Keycloak decides. Mapped from `RequireAppMember.java` and `doorman-realm.json`. The step
is the last, REQUIRED, execution of `app-browser` (after the cookie or the forms, so single sign-on and
`prompt=none` reach it) and of `app-reset-credentials`. The client policy `doorman-members-only` sends every client
that has a role named `member` through `app-browser`.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| MO-1 | The client has no role `member`, in `app-browser` (setting `refuse`) | Refused: 403 page, no code | None | no test (the setting: sdk/test_members_only · test_the_realm_files_browser_flow_has_the_shape_the_spec_names()) |
| MO-2 | The client has no role `member`, in `app-reset-credentials` (setting `allow`: the account console, Grafana) | Passes | Signed in | sdk/test_members_only · test_the_reset_flow_ends_with_the_member_step_letting_clients_without_the_role_through() (the setting only) |
| MO-3 | The account is disabled, or does not hold the client's `member` role (held directly, **or through a group or a composite role**) | Refused: 403 page "not a member of this app", shown as a challenge, so not counted towards lock-out; no code, no token | The Keycloak session the cookie or form made stays | no test; **live** `deploy/e2e.py`: a removed person cannot sign in to the app |
| MO-4 | The refusal page is posted with "sign in with another account" | The session is ended and the flow starts again | Signed out of Keycloak | no test |
| MO-5 | The refusal page is posted otherwise | MO-3 again | None | no test |
| MO-6 | Otherwise | Passes: the code is issued | | no test; **live** |
| MO-7 | A client being registered, before its `member` role exists | Disabled (RG-9), so Keycloak signs nobody in to it; the policy applies from the moment it is enabled | | apps/adapters/test_keycloak_identity · test_a_new_client_is_enabled_only_once_its_member_role_exists() |
| MO-8 | A realm made before these flows, and `members_only.py` never run | **None of the above applies**: any account signs in (X2, "Left"); doorman does not notice (H-6) | | sdk/test_members_only: the script's own behaviour (6 tests) |
| MO-9 | A removed member refreshes a token they hold | Keycloak still answers; the tokens carry no role of the app (X3) | | sdk/test_sessions · test_a_renewal_that_says_the_person_left_is_no_access() (the client's side) |

doorman's own reading of membership (CK-6, GR-5, AR-3) counts direct roles only; the difference from MO-3 shows only
under a hand edit (A5).

### 7.8 Sessions in the Python client (`clients/python/src/doorman_client/sessions.py`)

Not a doorman controller: it runs in the app. Tests are in `clients/python/tests/test_sessions.py`.

| ID | When | Result | State | Test |
|---|---|---|---|---|
| SS-1 | `start`, `finish`: the definition lists no redirect address | `ValueError` | None | test_signing_in_needs_a_redirect_address() |
| SS-2 | `start` with an address the definition does not list, or not on the deployment's origin | `ValueError` | None | test_a_redirect_address_the_definition_does_not_list_is_refused(), test_start_refuses_an_address_that_is_not_this_deployments() |
| SS-3 | `start` otherwise | The issuer's sign-in address (code flow, PKCE S256, new random `state`), and a 10-minute cookie holding the state, the verifier and the redirect address | Cookie only | test_start_sends_the_browser_to_the_issuers_sign_in_page_with_pkce(), test_each_start_has_its_own_state() |
| SS-4 | `finish`: a query parameter is given twice | `Unauthenticated` | None | test_a_repeated_query_parameter_is_refused() |
| SS-5 | `finish`: no sign-in cookie of the right form (none, expired, a session cookie, two different ones) | `Unauthenticated`; Keycloak is not asked | None | test_a_callback_replayed_is_refused_without_asking_keycloak_again(), test_a_sign_in_that_is_not_right_is_refused_and_makes_no_session() |
| SS-6 | `finish`: Keycloak answered with `error`; or the `state` differs; or there is no code | `Unauthenticated` | None | the same test |
| SS-7 | `finish`: Keycloak refuses the app's own credentials | `DoormanError` (not the person's fault) | None | test_the_apps_credentials_refused_keep_the_session() |
| SS-8 | `finish`: Keycloak refuses the code (400, 401), or does not answer with tokens | `Unauthenticated`, or `DoormanError` | None | test_a_sign_in_that_is_not_right_is_refused_and_makes_no_session() |
| SS-9 | `finish`: the access token fails the client's check, or carries no `member` role | `Unauthenticated`, or `NoAccess`; no session | None | test_someone_who_is_not_a_member_gets_no_session() |
| SS-10 | `finish` otherwise | A new random session ID in the cookie (replacing the sign-in cookie); the tokens in the store under a digest of the ID, for as long as Keycloak would renew them | Store | test_each_sign_in_is_a_new_session(), test_finish_exchanges_the_code_with_the_verifier_and_the_apps_secret(), test_the_store_given_is_used_and_holds_no_session_id_as_its_key() |
| SS-11 | `user`: the method is not `GET`, `HEAD` or `OPTIONS`, and there is not exactly one `Origin` header equal to the app's origin. Checked **first** | `NotAllowed` | None; the session is not read | test_a_change_from_another_origin_is_refused_before_the_session_is_read(), test_a_forged_request_is_refused_even_without_a_session(), test_two_origin_headers_are_refused() |
| SS-12 | `user`: no session cookie of the right form, two different ones, a cookie header over 16 KiB, or nothing in the store | `Unauthenticated` | None | test_a_malformed_or_unknown_cookie_is_simply_not_signed_in(), test_two_different_session_cookies_are_not_signed_in(), test_a_cookie_header_past_its_cap_is_not_read(), test_a_session_idle_past_keycloaks_limit_is_gone() |
| SS-13 | `user`: the access token is about to expire, and Keycloak refuses the renewal | `Unauthenticated`; the session is forgotten, unless another process stored newer tokens meanwhile (those are used). **Known limit, left open by the owner 2026-12-05:** tokens another process stores between this read and the delete are deleted with it: the person is signed out, nobody is let in | Store | test_a_renewal_keycloak_refuses_ends_the_session(), test_a_refused_renewal_uses_the_tokens_another_process_just_stored() |
| SS-14 | As SS-13, but Keycloak cannot be reached or refuses the app's credentials | `DoormanError`; the session is kept | None | test_keycloak_out_of_reach_keeps_the_session_for_later(), test_the_apps_credentials_refused_keep_the_session() |
| SS-15 | As SS-13, Keycloak renews, and the session was ended meanwhile, in this process or another on the same store. **Changed 2026-12-05 (H-12, the owner's decision):** the tokens are written back with the store's `replace`, which keeps them only if the key still holds a value, in one step | `Unauthenticated`; nothing written back | None | test_a_renewal_does_not_bring_back_a_session_ended_meanwhile(), test_a_session_another_process_ends_during_a_renewal_is_not_written_back(), test_the_memory_store_replaces_only_a_value_it_still_holds() |
| SS-16 | `user` otherwise (renewed first when about to expire; one renewal at a time for one session) | The `Principal` of the stored access token, if it passes the client's check; `NoAccess` when it carries no `member` | Store, on renewal | test_a_token_about_to_expire_is_renewed_and_kept(), test_a_token_with_time_left_is_not_renewed(), test_requests_at_once_on_one_session_renew_it_once_and_leave_no_lock_behind(), test_a_slow_renewal_of_one_session_does_not_hold_up_another(), test_a_renewal_that_says_the_person_left_is_no_access() |
| SS-17 | `end`, with or without a session, with or without Keycloak | Keycloak's sign-out address (returning to `home_url` when there is one) and a cookie that clears the session's; never an error. **Changed 2026-12-05 (H-13):** when the issuer was not given, is not yet learned and cannot be asked for, the address is `home_url`, else the root of the app's own origin, else `/` | Store: the session forgotten; Keycloak's ended when it can be reached | test_end_forgets_the_session_ends_keycloaks_and_gives_its_sign_out_address(), test_end_without_a_session_still_clears_the_cookie(), test_end_works_when_keycloak_cannot_be_reached(), test_end_works_when_the_issuer_is_not_yet_known_and_keycloak_cannot_be_reached() (2 cases) |
| SS-18 | **New 2026-12-05 (H-12).** The client is made with a store that has no `replace` | `TypeError` when it is made | None | test_a_store_without_replace_is_refused_when_the_client_is_made() |

### 7.9 Lists: locks and order of writes

| Form | Checks before any lock | Holds of the lock | Order of writes | After a failure |
|---|---|---|---|---|
| Register | app, type, IDs, owner's role, owner a member, no item taken | One per item; everything read again under it | PG item → (owner) PG record → FGA tuple | Items before are whole; the failing item may be registered with a record without effect |
| Delete | none (all under the lock; an empty list: the app only, no lock) | **One for the list** | FGA tuples of all items → PG records and items, one transaction | Every item and record stays |
| Grant | app, item, roles; members if two or more people | One per person; everything read again under it | per role: PG record → FGA tuple | People before are whole; a record without effect for the failing grant |
| Revoke | none (all under the lock; no people or no roles: the same checks, no lock) | **One for the list** | FGA tuples, one call → PG records one by one | Records without effect |
| Invite | addresses, app, roles; sign-in names if two or more; then the caps | One per address (inside the single invitation) | as "Invite" in 5.5 | Addresses before are invited; daily counts of the rest given back |
| Add or remove roles | (empty list: app only) | One | one KC call (a failure of it: RL-8); with `member` among roles to remove, as "Remove `member`" in 5.5 | Nothing, or all; with `member`: still a member, with fewer or no item grants (RL-6) |
| Remove members | app | One per person | as "Remove `member`" in 5.5 | People before are wholly removed; the failing one is still a member |

The rule of 5.5 holds in every row: the record in Postgres never shows less than OpenFGA holds. Under each hold the
app's disabled flag and cut-off are read again (5.1), so a disable, renewal or re-enable between two holds stops the
rest (LS-5). A list delete or revoke keeps every other change of the app, and an operator's disable or renewal,
waiting for the whole list (H-4).

**Changed 2026-12-05 (H-10).** In every form the writes of a hold sit in `part_way(done, writing=True)`: whatever
fails from the hold's first write on is answered LS-4, "some of its changes may have been made", for the first entry
too. A failure before the first write of the first entry keeps its plain answer (the refusal, the plain 503 where
the lock is outside `part_way`, or 500 for Postgres), and nothing was written. The single calls are unchanged.

### 7.10 Counts for this section

| | |
|---|---|
| New operations | 11: `read_definition`; `check_each`, `list_allowed`, `register_resources`, `delete_resources`, `grant_roles`, `revoke_roles`, `invite_each`, `remove_members`, `remove_roles_each`, `add_roles_each` |
| New rows | 121: body limit 4; lists shared 9, register 10, delete 7, grant 8, revoke 6, invite 10, roles 9, remove members 4; `check_each` 8; `list_allowed` 11; `read_definition` 3; members-only 9; sessions 18; and RG-10, UP-13, IT-6 and the `branding` row in sections 2.1, 2.2, 2.3, 2.8 |
| Rows with no automated test | LA-11, MO-1 (in part), MO-3 to MO-6; the theme's second check of branding (2.8) |
| Checked live for this section | Nothing: the running stack was not used |
