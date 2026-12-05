# Proposed rules (not approved)

**Status: draft for the owner, 2026-12-05. Nothing here is approved and nothing here is proved.** The approved rules
are in `invariants.md` (INV-01 to INV-37, A1 to A11, X1 to X11) and stay as they are until the owner decides. No Lean
proof is written for anything on this page.

Numbering, so that nothing here can be mistaken for an approved rule:

- **P-01 to P-33**: new rules, for behaviour built after the approved rules were written.
- **R-…** (R-INV-05, R-X2, …): an approved rule that the code now contradicts or has outgrown, with the old wording
  and the wording proposed in its place. The approved rule keeps its number if the owner accepts the new wording.
- **H-1 to H-9**: holes and contradictions found while mapping, each with a scenario. They are not rules.

Derived from the code in the working tree of 2026-12-05, not from the specs
(`docs/superpowers/specs/2026-12-05-sdk-sign-in-design.md`, `2026-12-05-theme-and-members-only-design.md`). Where the
code and a spec disagree it is said. Row IDs (LS-…, CE-…) are those of `decision-matrices.md`, section 7. Test file
names are under `tests/` as in the matrices (`access/` is `tests/modules/access/`, and so on); `sdk/` is
`clients/python/tests/`. "No test" means no automated test in the repository pins the rule; `deploy/e2e.py` and
`deploy/sdk_e2e.py` need the running stack and are named as **live** only.

---

## A. Calls with lists

The list forms: `POST /resources/{type}/register`, `/resources/{type}/delete`, `/resources/{type}/{id}/grant`,
`/resources/{type}/{id}/revoke`, `POST /invitations` with a list of addresses, `POST /users/{id}/roles/add`,
`/roles/remove`, `POST /members/remove`.

### P-01 A list is checked whole before anything changes
- **Given** a call with lists. **When** one entry would be refused on its own (a bad ID, an undeclared type or role,
  a role that permits nothing there, an item not registered, someone who is not a member, a bad address, an address
  another account holds as its sign-in name), or the app is disabled or its token is not newer than the cut-off.
  **Then** the whole call is refused with that entry's answer and nothing is changed anywhere.
- **Code:** `GrantsService.register_each` (`_registrable`), `delete_each`, `grant_each`, `revoke_each`;
  `MembershipService.invite_each`, `add_roles`, `remove_roles`.
- **Test:** access/application/test_register_resources, test_delete_resources, test_grant_roles, test_invite_each ·
  test_one_bad_entry_changes_nothing(); test_revoke_roles · "one role that permits nothing there refuses the whole
  call".
- **Limits of the rule:** a grant to exactly one person reads their membership only under the lock (still before any
  write). Removing members checks only the app: nothing about a person can refuse a removal. An entry that was fine
  at the checks and is not at its turn stops the call part-way (P-04).

### P-02 A list does what the single calls would do, no more
- **Given** a call with lists that answers "done". **Then** Keycloak, OpenFGA and doorman's records are what the same
  entries sent one at a time would have left. Every approved rule about one change (INV-18 to INV-24, INV-30,
  INV-31) holds for each entry.
- **Code:** each list form calls the single form's own steps (`_write`, `_invite`, `remove_roles`) or the same
  writes in the same order.
- **Test:** test_register_resources · test_a_call_with_lists_does_what_registering_and_granting_one_by_one_does();
  test_delete_resources · …_does_what_the_single_deletions_do(); test_grant_roles · …_the_single_grants_do();
  test_revoke_roles · …_the_single_revocations_do(); test_invite_each · …_the_single_invitations_do();
  test_remove_members · …_the_single_removals_do().

### P-03 At most 100 changes a call; duplicates once; an empty list changes nothing
- **Given** a call with lists. **Then** it makes at most 100 changes (items; people times roles; roles; addresses;
  people), else 422 and nothing changes. An entry given twice counts and is done once. An empty list changes nothing,
  takes no lock, and is still refused for a disabled app or a token from before the cut-off.
- **Code:** `access/application/logic/changes.py` · `bounded`; each list field is capped at 100 entries in the route.
- **Test:** access/application/logic · test_a_call_makes_at_most_a_hundred_changes(); test_grant_roles ·
  test_empty_lists_change_nothing_and_take_no_lock(), "an empty list for a disabled app"; web/routes/test_resources,
  test_members · test_a_list_that_is_not_one_never_reaches_the_controller().

### P-04 A list that stops part-way says so
- **Given** a call with lists that passed its checks. **When** a dependency fails, or an entry is refused at its turn
  because something changed since the checks. **Then** the answer is never "done"; it says that some changes may
  have been made and that the same call may be sent again: 503 when a dependency failed, 422 when an entry was
  refused. A refusal before any entry was done, with no dependency failure, is the plain refusal: nothing changed.
- **Code:** `changes.py` · `part_way`; `access/application/controller.py` · `_partly`; `web/responses.py` · `refuse`.
- **Test:** access/application/logic · test_a_failure_part_way_says_some_changes_may_have_been_made();
  test_grant_roles · test_each_person_is_checked_again_under_the_lock_and_a_refusal_part_way_says_some_were_made();
  test_register_resources · test_an_item_taken_between_the_checks_and_its_turn_stops_the_call_part_way();
  web/routes/test_resources · test_a_call_with_lists_says_why_not_and_when_it_stopped_part_way().
- **Errs on the safe side:** the lock not had for a later entry, or for the first entry of a grant, invitation or
  removal list, also answers "may have been made" although that entry changed nothing.

### P-05 The same list sent again finishes it and changes nothing else
- **Given** a call with lists that stopped part-way. **When** the same call is sent again and succeeds. **Then** the
  end state is that of the call having succeeded once. Entries already done are not done twice: a member invited
  again keeps their grants, an item already registered to its owner stays theirs, a deletion or revocation already
  made is not an error for a revocation and for a deletion never happened part-way in doorman's record (P-10).
- **Code:** OpenFGA writes ignore duplicates and deletes ignore missing tuples (`openfga_relations.py`); record
  writes are upserts; `_invite` for a member adds only missing roles.
- **Test:** test_register_resources, test_grant_roles, test_revoke_roles, test_invite_each, test_remove_members ·
  test_sent_again_after_a_failure_part_way_the_call_finishes(); test_delete_resources ·
  test_a_list_delete_that_failed_part_way_succeeds_when_sent_again().
- **Not covered:** an unfinished account invited again gets its setup mail again (INV-31 allows it; the minute cap
  of INV-34 bounds it).

### P-06 Every write of a list is made under the app's lock, after the app is read again
- **Given** a call with lists. **Then** each of its writes is made while it holds the app's lock, and under each
  hold it first reads again that the app is enabled and its token newer than the cut-off. So INV-10 holds for lists:
  a disable, renewal or re-enable that lands between two entries stops the rest (P-04); entries done before it stay.
- **Code:** `GrantsService._turn`, `grant_each`, `delete_each`, `revoke_each`; `MembershipService._invite`,
  `remove_roles`.
- **Test:** test_register_resources · test_each_item_takes_the_lock_alone_and_every_write_is_under_it(),
  test_a_disable_while_waiting_lands_nothing(); test_grant_roles · test_each_person_takes_the_lock_alone…();
  test_invite_each · test_each_address_takes_the_lock_alone…(), test_a_disable_that_lands_part_way_stops_the_rest…();
  test_remove_members · the same two; test_delete_resources ·
  test_the_whole_list_is_deleted_under_one_hold_of_the_lock_and_every_write_is_under_it(); test_revoke_roles ·
  test_one_hold_of_the_lock_covers_every_write().

### P-07 A long list does not keep the app's other changes waiting for the whole list
- **Given** a list of items to register, people to grant, addresses to invite or people to remove. **Then** the
  lock is held for one entry at a time, so another change of the app waits for one entry at most.
- **Code and test:** as P-06.
- **Not true of two forms, by the code's own choice:** a list delete and a list revoke hold the lock once for the
  whole list. See H-4: the sign-in spec asks for the rule without this exception.

### P-08 A list counts once for each change against the limits
- **Given** a call with lists making *n* changes (*n* at most 100). **Then** it counts *n* against the app's and the
  address's limits for changes (600 and 1200 a minute), as *n* single calls would. Over a limit, the whole call is
  refused 429 before anything changes, and what it would have added is not kept. The invitation caps of INV-34 are
  counted for each address of a list.
- **Code:** `web/dependencies.py` · `per_change` (the gate counted one; the rest is counted here);
  `MembershipService.invite_each`.
- **Test:** web/routes/test_resources · test_a_call_with_lists_is_one_request_that_counts_each_change(),
  test_a_limit_counted_per_change_refuses_the_whole_call(); web/routes/test_members ·
  test_a_call_with_a_list_is_one_request_that_counts_each_change(),
  test_inviting_a_list_answers_each_address_and_counts_each_address_given_as_a_change(); test_invite_each ·
  test_every_limit_is_counted_for_each_address_spellings_once().
- **Detail:** an invitation list counts each spelling given against the change limits, and each address once
  against the invitation caps. If the app's count passes and the address's refuses, the app's count keeps the
  addition (safe side).

### P-09 Registering with an owner never takes an item from someone
- **Given** a list register naming an owner and a role. **When** an item is already registered and someone holds a
  role on it. **Then** unless the owner already holds that role on it, the whole call is refused 409 and nothing
  changes. An item nobody holds a role on (as an earlier call left it part-way) goes to the owner.
- **Code:** `GrantsService._registrable` (`ItemTaken`), read again under each item's hold;
  `AccessController.register_resources`.
- **Test:** test_register_resources ·
  test_an_existing_item_goes_to_its_owner_only_when_that_takes_nothing_from_anyone(),
  test_an_existing_item_held_otherwise_refuses_the_whole_call_and_changes_nothing();
  web/routes/test_resources · test_registering_items_that_would_take_one_from_someone_answers_409().
- **What it is not:** a limit on the app. The app can still grant any member a role on any of its items with the
  grant call; the rule guards against two of the app's own requests using one ID.

### P-10 A list delete leaves doorman's record whole or untouched
- **Given** a list delete. **Then** every item must be registered or none is deleted; the grants leave OpenFGA
  first; then the items and their grant records leave Postgres in one transaction. After any failure every item is
  still registered and every grant is still on record (some without effect), so INV-20 holds and the call can be
  sent again.
- **Code:** `GrantsService.delete_each`; `db_records.py` · `remove_resources`.
- **Test:** test_delete_resources ·
  test_a_failure_leaves_every_item_registered_and_every_grant_on_record_so_the_call_can_be_sent_again().

## B. Reading

### P-11 Several permissions in one check: each answer is the single check's
- **Given** `POST /check` with a list of permissions for one person and one item. **Then** the list holds 1 to 20
  different permissions, each answered exactly as a single check would answer it; one permission a single check
  would refuse refuses the whole call; a failure gives no answer at all (INV-16). It counts as one check.
- **Code:** `GrantsService.allows_each`; `web/routes/resources.py` · `check`.
- **Test:** access/application/test_check_each · test_each_answer_is_what_a_single_check_gives(), and the cases of test_check_each();
  web/routes/test_resources · test_several_permissions_count_as_one_check().

### P-12 The list of allowed items holds exactly what a check allows
- **Given** `POST /check/list` by app A for a person, a permission and a type. **Then** an item is listed only if A
  registered it and a check for that person, permission and item would say yes at that moment; items come in order
  of ID, at most 100 a page, each page saying where the next starts. Someone who is not a member, a disabled account
  and an unknown account all list nothing, with the same answer (INV-32). Another app's items are never listed. A
  failure gives no list (INV-16). It is counted with checks.
- **Code:** `GrantsService.allowed`; `access/domain/page.py`; `db_records.py` · `items`, `granted_items`;
  `openfga_relations.py` · `allowed_among`.
- **Test:** access/application/test_list_allowed · test_the_list_holds_exactly_the_items_a_check_allows(),
  test_the_list_agrees_with_check_as_roles_grants_and_items_change(), and the cases of test_list_allowed(); web/routes/test_resources ·
  test_listing_allowed_items_is_counted_with_checks().
- **Needs:** INV-20 (candidates come from doorman's record, so a grant OpenFGA held without a record would be
  missed). Pages are read without a lock: items registered or deleted between two pages may be missed or seen.

### P-13 An app reads its own definition, and only its own
- **Given** `GET /apps/self` by app A. **Then** the answer is the definition A last registered or updated
  successfully, branding included; a failed update is never read back. A disabled app, or a token from before the
  cut-off, is refused 401. No request can name another app. It is counted with changes.
- **Code:** `RegistrationService.definition`; `web/routes/registration.py`.
- **Test:** apps/application/test_read_definition (5 cases) ·
  test_an_update_that_succeeded_is_read_back_and_one_that_failed_is_not(),
  test_an_app_reads_only_its_own_definition(); web/routes/test_registration ·
  test_reading_the_definition_is_counted_with_changes().

## C. Registration and requests

### P-14 No registration token is issued for a name already registered, or held as a title
- **Given** an operator asks for a token for a name doorman already has an app for. **Then** 409, and no token is
  stored. A name taken later, or held only by a leftover Keycloak client, is still found taken at registration
  (RG-3, RG-4).
- **Given** an operator asks for a token for a name another app, enabled or disabled, holds as its title (compared as
  P-17 compares). **Then** 409 "The name '…' is the title of the app '…': that app must change its title first.", and
  no token is stored. A title set after the token was issued is still found at registration (RG-10), and that
  refusal leaves the token unused. **Decided by the owner 2026-12-05 (H-3).**
- **Code:** `RegistrationService.issue_token`; `Definition.title_holder`; `web/routes/operator.py`.
- **Test:** apps/application/test_issue_token · "a name already registered gets no token", "a name that is another
  app's title gets no token, and the answer names that app", test_a_disabled_apps_title_holds_its_name_too(),
  test_a_token_issued_before_its_name_was_taken_finds_it_taken(),
  test_a_token_issued_before_a_title_took_its_name_still_finds_the_name_refused_and_stays_unused(),
  test_a_name_held_only_by_a_leftover_client_still_gets_a_token_and_registration_finds_it_taken();
  apps/domain/test_definition · test_the_app_holding_a_name_as_its_title_is_found(); web/routes/test_operator ·
  "the reason a name is taken".

### P-15 No request body over 256 KiB is read or parsed
- **Given** any route but `/logs` (which keeps its own 2 MiB). **When** the body is over 256 KiB, declared or as it
  arrives, or its declared length is not a number. **Then** 413, before the token is looked at and before anything
  is parsed; the connection is closed. Every body a valid call can send fits.
- **Code:** `web/body_limit.py` · `BodyLimit`.
- **Test:** web/test_body_limit · test_a_body_over_256_kib_is_refused_before_the_token_is_checked(),
  test_a_body_up_to_the_limit_reaches_the_route_whole(), test_logs_keep_their_own_larger_limit(),
  test_the_largest_bodies_a_call_may_send_fit().
- **Not covered:** a 413 is counted against no limit, and nothing bounds how slowly a body may arrive (it is read
  before the address is counted; see R-INV-33).

## D. Branding

### P-16 Branding is four plain values, checked twice
- **Given** any registered app, after any updates. **Then** its branding is at most: a title of 1 to 60 characters;
  a welcome line of 1 to 200; an accent `#RRGGBB` with contrast of at least 4.5 to 1 on white; a logo that is a
  PNG, JPEG or WebP `data:` address of at most 48 KiB of base64 whose first bytes match its type. Title and welcome
  hold no control, format or line-separator character, no space at either end, and do not mix Latin with Cyrillic or
  Greek letters. Nothing else reaches the sign-in page: no HTML, CSS, script or address. The sign-in theme checks
  each value again and drops what does not pass, and writes text escaped.
- **Code:** `apps/domain/published.py` · `Branding.check`; `deploy/keycloak/themes/doorman/login/brand.ftl`.
- **Test:** apps/domain/test_definition · test_valid_branding_passes(), test_invalid_branding_is_rejected(),
  test_branding_with_nothing_set_is_no_branding(); web/routes/test_registration ·
  test_an_unknown_branding_field_is_reported(). The theme's own checks: no test.

### P-17 A title is not a system name, nor another app's name or title
- **Given** any sequence of registrations and updates, **at once or one at a time**. **Then** no app's title equals,
  ignoring case, spaces and letter width, a name doorman keeps for itself, another app's name, or another app's
  title; and no new app's name equals another app's title.
- **How it holds at once:** every registration, and every update that sets a title, compares and saves under one
  lock shared by all apps (`names and titles`, a Postgres advisory lock like an app's own). The lock covers only
  reading every app's name and title, comparing, and the one Postgres write that saves the app or its definition; no
  Keycloak or OpenFGA call is made under it. The comparison is also made earlier, before anything is made or changed,
  so a clash is usually refused before Keycloak is called; one that appears in between (another request saved first)
  is refused under the lock, and what was made is undone: a registration deletes its client and store and frees its
  token, an update gives Keycloak back the old definition. An update without a title takes no shared lock.
- **Code:** `Branding.check`, `Definition.require_own_title`, `require_own_name`, `title_holder`;
  `RegistrationService.register`, `_create`, `_apply`, `_save_titled`, `NAMES_AND_TITLES`; `db_app_repo.py` ·
  `names_and_titles`; `platform/sql/locks.py`.
- **Test:** apps/domain/test_definition · test_a_title_may_not_be_another_apps(),
  test_a_new_name_may_not_be_another_apps_title(); apps/application/test_register · "a title that is another app's
  name is invalid", "a name that is another app's title is invalid",
  test_a_name_or_title_taken_while_the_app_was_made_is_refused_and_undone() (2 cases),
  test_names_and_titles_are_compared_and_the_app_saved_under_the_shared_lock_and_nothing_slow_is_under_it();
  test_update · "an update cannot take another app's title", "an app keeps its own title",
  test_a_title_taken_while_the_client_was_changed_is_refused_and_the_client_given_back_its_old_definition(),
  test_a_title_is_compared_and_saved_under_the_shared_lock_and_nothing_slow_is_under_it(),
  test_a_refused_title_is_given_back_in_keycloak_even_when_the_shared_lock_cannot_be_had();
  apps/adapters/test_db_repos · test_names_and_titles_lists_every_app(). The tests drive the race with fakes; the
  advisory lock itself is the same one every app's changes use.
- **Not covered:** while a request that will be refused under the lock is between its Keycloak call and the lock,
  Keycloak already shows its title (a registration's new client, an update's new brand), until it is undone; if the
  undo fails too, until an administrator deletes the client (README, "If a registration fails") or the app's next
  update succeeds. A title set after a token was issued still blocks that name at registration (P-14). It costs
  something of INV-08 (R-INV-08).

### P-18 Only doorman writes an app's brand, and writes all of it every time
- **Given** a registration or an update. **Then** the client's four brand attributes are all written, empty when
  unset, so branding that was dropped is cleared; the client's other attributes are sent back as they were.
- **Code:** `keycloak_identity.py` · `_brand`, `create`, `update`.
- **Test:** apps/adapters/test_keycloak_identity · test_a_branded_client_carries_every_brand_attribute(),
  test_an_update_that_drops_branding_clears_every_brand_attribute(); test_db_repos ·
  test_a_definition_stored_before_branding_reads_as_unbranded().
- **Needs:** A5 (nobody edits the attributes by hand; the theme's second check is what holds if someone does).

### P-19 Every sign-in page says it is doorman's
- **Given** any app's sign-in page, branded or not. **Then** it carries the line "Sign-in by doorman", which no
  branding removes or replaces.
- **Code:** `brand.ftl`. **Test:** no test.

## E. Members only

### P-20 Keycloak signs in to an app only its members
- **Given** an account that does not hold `member` in app A (or is disabled). **When** it tries to sign in to A: a
  fresh sign-in, single sign-on from another app, `prompt=none`, a forgotten-password reset followed to the end, or
  a set-password link. **Then** Keycloak issues no code and no token for A.
- **Code:** `deploy/keycloak/require-app-member/src/doorman/RequireAppMember.java`; `doorman-realm.json` (flow
  `app-browser`: the member step is REQUIRED after the cookie and the forms; flow `app-reset-credentials` ends with
  the same step; client policy `doorman-members-only` binds every client that has a `member` role to `app-browser`).
- **Test:** sdk/test_members_only · test_the_realm_files_browser_flow_has_the_shape_the_spec_names(),
  test_the_reset_flow_ends_with_the_member_step_letting_clients_without_the_role_through() pin the realm file only.
  The authenticator itself: no test. **live** only: `deploy/e2e.py` ("a removed person cannot sign in to the app").
- **Needs:** R-A10. Not covered: tokens already issued, and R-X3.

### P-21 The member step fails closed
- **Given** an app's client. **Then** it is made disabled and is enabled only once its `member` role exists, so
  there is no moment at which the policy does not yet apply to it and anyone could sign in. In `app-browser`, a
  client with no `member` role is refused. If the step is missing from the server, the flow cannot run and nobody
  signs in to an app.
- **Code:** `keycloak_identity.py` · `create`; `RequireAppMember.java`; authenticator config
  `clients-without-member-role = refuse` (browser), `allow` (reset, for the account console and Grafana).
- **Test:** apps/adapters/test_keycloak_identity · test_a_new_client_is_enabled_only_once_its_member_role_exists().
  The rest: no test.

### P-22 A refusal for not being a member is not a failed sign-in
- **Given** a refused non-member. **Then** they see a page saying the account is not a member of this app, with one
  way on: sign in with another account, which ends the session and starts again. The refusal does not count towards
  Keycloak's lock-out, and submitting the page again shows it again.
- **Code:** `RequireAppMember.java`; `doorman-refused.ftl`. **Test:** no test.

### P-23 An app's client offers the browser sign-in and its own service account, nothing else
- **Given** a registered app. **Then** the implicit flow and direct (password) grants are off, and doorman never
  turns on device or token-exchange grants.
- **Code:** `keycloak_identity.py` · `create`.
- **Test:** test_keycloak_identity · test_a_new_client_cannot_see_other_apps_roles_and_uses_pkce().

### P-24 Bringing an existing realm up to date adds and never overwrites
- **Given** a realm made before members-only. **When** `deploy/keycloak/members_only.py` is run, any number of
  times. **Then** it adds the flows, the client policy and profile, the login theme and the reset flow only where
  they are missing; a flow or policy of the same name that differs stops it and is left alone.
- **Code:** `deploy/keycloak/members_only.py`.
- **Test:** sdk/test_members_only · test_a_missing_flow_is_made_as_the_realm_file_says(),
  test_running_again_changes_nothing(), test_a_flow_of_the_same_name_that_differs_stops_it_and_is_left_alone(),
  test_client_policies_are_added_beside_the_realms_own(), test_a_client_policy_of_the_same_name_that_differs_stops_it().

## F. Sessions in the Python client

All in `clients/python/src/doorman_client/sessions.py`, `stores.py`, `keys.py`; tests in sdk/test_sessions.

### P-25 The browser holds a random ID, never a token
- **Then** the session cookie holds only a random ID; the tokens stay in the store, under a digest of that ID, so
  nothing read from the store works as a cookie. The cookie is `HttpOnly`, `SameSite=Lax`, for the whole site, named
  after the app; over HTTPS also `Secure` with the `__Host-` prefix.
- **Test:** test_the_store_given_is_used_and_holds_no_session_id_as_its_key(),
  test_cookies_are_http_only_lax_and_for_the_whole_site(), test_one_redirect_address_sets_the_cookie_and_the_origin().

### P-26 A sign-in is finished only by the browser that started it, once, within ten minutes
- **Then** `finish` makes a session only when the browser carries the sign-in cookie `start` gave it, the `state`
  matches, no parameter is given twice, Keycloak sent a code and exchanges it with the verifier (PKCE, S256).
  Every sign-in makes a new session ID. The redirect address is one the definition lists, on the deployment's origin.
- **Test:** test_a_sign_in_that_is_not_right_is_refused_and_makes_no_session(),
  test_a_repeated_query_parameter_is_refused(), test_a_callback_replayed_is_refused_without_asking_keycloak_again(),
  test_each_sign_in_is_a_new_session(), test_finish_exchanges_the_code_with_the_verifier_and_the_apps_secret(),
  test_a_redirect_address_the_definition_does_not_list_is_refused(),
  test_start_refuses_an_address_that_is_not_this_deployments().

### P-27 Only a member has a session that answers
- **Then** `finish` gives no session to an account that is not a member, and `user` answers only with a token that
  passes the client's own check (A9): signature, issuer, expiry, audience, issued to this app, `member`. After a
  removal the session answers "no access" from the next renewal, at most five minutes later.
- **Test:** test_someone_who_is_not_a_member_gets_no_session(), test_a_renewal_that_says_the_person_left_is_no_access().

### P-28 A change must come from the app's own pages
- **Then** for any method but `GET`, `HEAD` and `OPTIONS`, `user` first requires exactly one `Origin` header equal
  to the app's origin, before the session is read; else it refuses, with or without a session.
- **Test:** test_a_change_from_another_origin_is_refused_before_the_session_is_read(),
  test_a_forged_request_is_refused_even_without_a_session(), test_two_origin_headers_are_refused(),
  test_the_apps_own_origin_and_safe_methods_pass().

### P-29 A session ends when Keycloak says so, and never comes back
- **Then** a session is renewed by one request at a time. A renewal Keycloak refuses ends the session; Keycloak out
  of reach, or the app's own credentials refused, keeps it. A session ended meanwhile is not written back by a
  renewal that was under way. A session is kept no longer than Keycloak would still renew it.
- **Test:** test_a_renewal_keycloak_refuses_ends_the_session(), test_keycloak_out_of_reach_keeps_the_session_for_later(),
  test_the_apps_credentials_refused_keep_the_session(), test_a_renewal_does_not_bring_back_a_session_ended_meanwhile(),
  test_end_waits_for_a_renewal_under_way_and_nothing_is_written_back(),
  test_requests_at_once_on_one_session_renew_it_once_and_leave_no_lock_behind(),
  test_a_refused_renewal_uses_the_tokens_another_process_just_stored(),
  test_a_session_idle_past_keycloaks_limit_is_gone().

### P-30 Signing out always works
- **Then** `end` forgets the session, asks Keycloak to end its own, clears the cookie and gives Keycloak's sign-out
  address; it does not fail for want of a session or of Keycloak.
- **Test:** test_end_forgets_the_session_ends_keycloaks_and_gives_its_sign_out_address(),
  test_end_without_a_session_still_clears_the_cookie(), test_end_works_when_keycloak_cannot_be_reached().

### P-31 No secret, token, code, state or cookie value is shown
- **Then** none appears in an error, a log line or a `repr`; Keycloak's own words are never repeated.
- **Test:** test_no_secret_token_code_or_cookie_shows_in_errors_logs_or_reprs().

### P-32 The default store cannot grow without end
- **Then** the in-memory store keeps at most its size (100,000 by default), dropping what expired first, then the
  oldest; a cookie header over 16 KiB is not read.
- **Test:** test_the_memory_store_keeps_at_most_its_size_dropping_the_oldest(),
  test_the_memory_store_drops_what_expired_before_anything_still_good(),
  test_a_cookie_header_past_its_cap_is_not_read().
- **Not covered:** the in-memory store is per process; several processes need a shared store (the docstring says so).

### P-33 `require` with a list passes only when every permission is held
- **Then** in the client, a list of permissions is a pass only when all are held; an empty list is an error, never
  a pass; the list answer of `can` is true only when every answer is true.
- **Code:** `clients/python/src/doorman_client/items.py`, `client.py`.
- **Test:** sdk/test_lists · test_require_with_a_list_needs_every_permission(),
  test_require_with_an_empty_or_mixed_list_is_an_error_never_a_pass(),
  test_require_with_a_list_verifies_a_token_first().

---

## Approved rules the code contradicts or has outgrown

"Contradicts": the approved wording is now false of the code. "Outgrown": still true, but silent about new paths that
the rule is plainly meant to cover.

### R-INV-05 (outgrown)
- **Old:** "…at most one app is ever registered with it, that app is named N, and it was registered within 24 hours
  of issue. Using it for another name leaves it unused. Only its digest is stored."
- **Proposed:** the same, and: "No token is issued for a name doorman already has an app for, or that another app
  holds as its title (409, naming that app)." (P-14.)
  The matrix row IT-4 said the opposite and is corrected.

### R-INV-08 (contradicts, in two small ways)
- **Old:** "…B's definition, its members' roles in B, B's items and grants, the answers to B's checks, and B's log
  stream are what they would have been without A. … Not covered, by design: accounts are shared…"
- **Proposed:** the same, with two more things under "Not covered, by design": "Names and titles are one space for
  all apps: A's title can keep B from taking that title, and keep a new app from registering under that name; and a
  refusal of a title or a name tells the caller that some app holds it (P-17)." The owner should decide whether
  this is by design: see H-1 and H-3. Since 2026-12-05 only a registration token's holder (H-1, for its one name)
  and a registered app (`PUT /apps/self`) learn it, and the operator is told which app's title blocks a name (P-14).

### R-INV-15, R-INV-17 (outgrown)
- **Old (INV-15):** "Given a check by app A for person P, permission `type:action`, item I … When the answer is
  'allowed'. Then I is registered by A; …"
- **Proposed:** "Given a check by app A, for one permission or several, or a list of allowed items … When a
  permission is answered 'allowed', or an item is listed. Then …" (the conditions unchanged). Code adds CE-1 to
  CE-9 and LA-1 to LA-11.
- **Old (INV-17):** "…every check for them in A says no, and the Python client refuses their token for A."
- **Proposed:** "…every check for them in A says no, no item is listed for them, Keycloak does not sign them in to
  A (P-20), and the Python client refuses their token and gives them no session (P-27)."

### R-INV-18, R-INV-19, R-INV-20 (outgrown)
- **INV-18 old:** "Given a grant that doorman accepted. Then at that moment the item was registered by the app…"
  **Proposed:** "Given a grant that doorman made, alone, in a list, or for the owner named when registering. Then…"
- **INV-19 old:** "Given an app removes `member` from a person and gets 204…" **Proposed:** "Given an app removes
  `member` from a person, alone or in a list of people, and gets 204…; in a list that stopped part-way, each person
  is either still a member or wholly removed."
- **INV-20 old:** "Given any sequence of grants, revocations, deletions, removals and invitations, with any
  failures." **Proposed:** "…, alone or in lists, with any failures." (P-10 for the list delete.)

### R-INV-27 (outgrown)
- **Old:** "Sign-in only ever returns to an HTTPS address the app registered."
- **Proposed:** "Sign-in **and sign-out** only ever return to an HTTPS address the app registered": the client's
  post-sign-out addresses are set to its redirect addresses at registration and at every update.
  Code: `keycloak_identity.py`; test_keycloak_identity ·
  test_an_update_lets_an_app_registered_before_sign_out_return_to_its_addresses().

### R-INV-28 (outgrown)
- **Old:** "A name is unique, fixed, and never one of the system's own … So no app can pass for the operator client
  or doorman's own."
- **Proposed:** add "The same holds for what the sign-in page shows: P-17 and P-19." H-2 is closed, so the title
  half holds for requests at once too, save the moment P-17 names under "Not covered".

### R-INV-29 (outgrown)
- **Old:** "…its Keycloak client is confidential, uses the authorization code with PKCE, has 'full scope allowed'
  off…, issues 5-minute access tokens, and has the built-in role `member`."
- **Proposed:** add "It has no implicit flow and no direct grants (P-23); it is enabled only once `member` exists
  (P-21); it returns from sign-out only to its redirect addresses (R-INV-27); its brand attributes are doorman's
  (P-18)."

### R-INV-32 (outgrown)
- **Old:** "When A adds a role, removes a role, grants, revokes or checks. Then the answer is the same whether the
  account exists or not."
- **Proposed:** "When A adds or removes roles, removes members, grants, revokes, checks or lists allowed items,
  alone or in lists. Then …". The two things an invitation tells are unchanged; a list of addresses tells the second
  (IN-4) before anything is invited (IE-5).

### R-INV-33 (contradicts)
- **Old:** "Given a key over its limit in the current window. Then the request is refused with 429 before the
  operation runs, and for an address before the token is even read. …"
- **What the code does now:** the invitation caps are counted inside the operation (they moved from the route into
  `MembershipService`): for one address after the address is parsed and before anything else; for a list after all
  the checks, which ask Keycloak about each address up to twice. The per-change counts of a list are taken after the
  gate, before the operation. And every body is read, up to 256 KiB, before the address is counted.
- **Proposed:** "Given a key over its limit in the current window. Then the request is refused with 429 **before
  anything is changed or sent**, and for an address before the token is read (the body, at most 256 KiB, is read
  first). The gate's limits refuse before the operation runs; a list's own counts and the invitation caps refuse
  after the call was checked and before its first change. …" (rest unchanged).

### R-INV-34 (outgrown, one detail contradicts)
- **Old:** "…in any minute A makes at most 3 invitation attempts to one inbox; in any UTC day at most 10 invitations
  to one inbox and 200 in all succeed, even when many are sent at once… No setup mail is sent beyond these. A failed
  invitation does not use up a daily place."
- **Proposed:** "…in any minute at most 3 invitations to one inbox **get past the limit, alone or in lists; each
  address of a list counts**; in any UTC day … succeed … A failed invitation, and each address of a list that
  stopped before reaching it, does not use up a daily place. A list refused by a cap invites nobody."
- **The detail:** an address that is not valid is no longer counted at all (before, the minute count was kept:
  IN-1). "No setup mail is sent beyond these" was already not exact under A7 (a mail sent whose answer was lost gives
  its daily place back); the minute cap still bounds mail to 3 a minute per inbox.
- **Code:** `MembershipService.invite`, `invite_each`, `_take`, `_give_back`; `access/adapters/apps_quotas.py`.
  **Test:** test_invite_each · test_every_limit_is_counted_for_each_address_spellings_once(),
  test_a_limit_that_refuses_one_address_refuses_the_call_gives_back_every_daily_count_and_sends_nothin…;
  access/adapters/test_apps_quotas (4 tests); web/routes/test_members ·
  test_a_limit_on_invitations_answers_429_with_when_to_come_back().

### R-X2 (contradicts)
- **Old:** "Any account can sign in to any app in Keycloak. The app's own token check is what makes it invite-only
  (A9)."
- **Proposed:** "Closed 2026-12-05 (P-20): Keycloak signs in to an app only its members. The app's own token check
  (A9) stays as the second line. Left: a realm made before 2026-12-05 on which `members_only.py` was never run
  still lets any account sign in, and doorman does not check which it is talking to (H-6)."

### R-X3 (outgrown)
- **Old:** "A removed member's refresh token still works; the new tokens carry no roles for the app."
- **Proposed:** the same, and: "The Python client's session answers 'no access' from then on (P-27). Keycloak
  refuses their next sign-in (P-20)."

### R-A9, R-A10 (outgrown)
- **A9 proposed:** "Each app verifies tokens as the README says…, or uses `clients/python` (its `verify` or its
  sessions)."
- **A10 proposed:** add "…; the flows `app-browser` and `app-reset-credentials`, the client policy
  `doorman-members-only` and the login theme are in place as `deploy/keycloak/doorman-realm.json` has them (on a
  realm made earlier, `members_only.py` has been run); Keycloak runs the image built from `deploy/keycloak`, with
  the `require-app-member` step."
- **A5 note, no rewording needed:** the member step counts a `member` role held through a group or a composite
  role; doorman reads direct roles only. A5 already excludes roles given that way.

### Approved rules that still hold as worded and now cover more code
INV-10 (each hold of a list reads the app again: P-06), INV-16 (CE-7, CE-8, LA-9, LA-10), INV-21 to INV-24 and
INV-31 (each address of a list goes through the single invitation's steps), INV-25 (an update's title check sits
before the "in use" checks and writes nothing), INV-30. No rewording proposed.

---

## Holes and contradictions found while mapping

Most serious first. H-1 to H-3 were closed on 2026-12-05 (code and tests changed; each says how); the rest are
open and no code was changed for them.

### H-1 Anyone can ask which app names and titles exist (new)
`RegistrationService.register` compares the title and the name with every app's **before** it looks at the
registration token. Scenario: with no token at all, send `POST /apps` with `Authorization: Bearer x`, a valid
definition named `zz-probe` and `branding.title = "billing"`. If an app is named or titled "billing" the answer is
422 "The title 'billing' is another app's name or title."; if not, 401. Swapping the roles (name `billing`, no
title) tells whether some app's *title* is "billing". Bounded only by 10 registration requests a minute per
address. Before branding, an anonymous caller learned nothing (RG-2 came before RG-3). INV-04 ("changes nothing")
is not broken; nothing approved says anonymous callers *learn* nothing, and app names are also visible as client IDs
in sign-in addresses, so the owner may accept it. Closing it means claiming the token before the comparison.
A registered app has the same oracle through `PUT /apps/self` (R-INV-08).
- **Closed 2026-12-05.** `register` claims the token (RG-2) before it compares the name and title, so without a
  token valid for that name the answer is 401 whatever apps exist. A refusal of the comparison frees the token again,
  as every refusal after the claim does (RG-3), so it stays usable: the claim is still one statement, two claims
  still cannot both succeed, and a token for another name is still refused unused. What is left: the holder of a
  token learns, for its own name only, whether some app holds that name or the title it sends; a registered app keeps
  the oracle through `PUT /apps/self`. Tests: test_register · the three "without a good token nobody learns…" cases,
  test_a_title_refused_leaves_the_token_usable().

### H-2 Two apps can end with the same title, or a title equal to another app's name (new)
The comparison is a read followed by a write, with no lock shared between apps and no constraint in Postgres: an
update holds only its own app's lock, and a registration holds none. Scenario: apps `a` and `b` each send
`PUT /apps/self` with title "Payroll" at the same moment; each reads the names and titles before the other saved;
both answer 204; two sign-in pages are titled "Payroll". Likewise app `a` updating its title to "Ledger" while app
`ledger` registers. P-17 therefore holds only for requests one at a time. No test covers requests at once.
- **Closed 2026-12-05.** The compare and the save are serialised across apps under one shared advisory lock,
  `names and titles` (P-17 says what it covers). In the scenario, whichever of `a` and `b` saves second finds
  "Payroll" taken under the lock: it answers 422 and Keycloak is given back its old definition; a registration that
  loses deletes its client and store and frees its token. No Keycloak or OpenFGA call is made under the shared lock,
  so a slow one holds up only its own app (whose own lock it holds, as before); the shared lock is held for one read
  and one write in Postgres. What is left is the moment P-17 names under "Not covered".

### H-3 A title can block a name for good, also from a disabled app (new)
Scenario: app `a` sets its title to "payroll". The operator later issues a token for `payroll` (201: `issue_token`
compares names only), and the registration answers 422 "The name 'payroll' is another app's title." every time,
until `a` changes its title. Disabling `a` does not free it (a disabled app's title still counts and it cannot
update), so only an edit by hand does. One app thereby decides what another may be called. Whether titles and names
should share one space at this price is the owner's call.
- **Decided and closed 2026-12-05.** Titles and names keep one space. Issuing a token for a name another app holds
  as its title answers 409 naming that app (P-14), so the operator learns at once and can have that app change its
  title (re-enabling it first if it is disabled). The rest of the rule stays: a title set after the token was issued
  still makes registration answer 422 (RG-10), and the token stays usable for when the title is changed.

### H-4 A list delete and a list revoke hold the app's lock for the whole list (contradicts the spec)
The sign-in spec, "Lists in the other calls": "A long list must not hold the app's lock so long that its other
changes time out." `delete_each` holds one lock while it deletes, in batches of 100, every grant of up to 100
items; the number of grants on an item is not bounded. Scenario: an app deletes 100 items that each have 2,000
grants: 2,000 calls to OpenFGA under one hold. Every other change of the app waits; after 30 seconds each answers
503, and a disable or a secret renewal asked for meanwhile answers 503 too (EN-2, RS-2: its flag or cut-off is
written, so nothing new gets in, but the deletion finishes). `revoke_each` is bounded (100 grants, one OpenFGA
call). The code's docstring states the choice ("The one hold keeps the app's other changes waiting for the whole
list"); the single delete has the same shape for one item. P-07 is drafted with the exception; the owner decides
which gives way.

### H-5 A reserved name is refused as a title only when it is the whole title
`Branding.check` refuses a title equal to `doorman`, `grafana`, … but not one that starts with it: "Doorman Admin"
and "doorman console" pass, although the name rule (INV-28) refuses `doorman-…`. A title wholly in Cyrillic or Greek
letters that looks like a Latin one also passes (only a mix within one title is refused). The "Sign-in by doorman"
line (P-19) is the remaining guard. The theme spec asks only for equality, so this is as specified; INV-28's "no
app can pass for … doorman's own" is what it weakens.

### H-6 doorman cannot tell whether its realm enforces members only
The rule lives entirely in Keycloak's configuration. A realm created before 2026-12-05 keeps signing in any account
until `members_only.py` is run by hand; nothing in doorman checks or reports it. Not a bug in the new code; it is why
R-X2 keeps a "Left" and R-A10 names the step.

### H-7 The member step has no automated test
`RequireAppMember.java`, the policy binding and the theme's second check are pinned by no test in the repository;
the tests pin the realm file's shape and the migration script. The spec's "prove it live" list (single sign-on,
`prompt=none`, reset, set-password link) is covered only as far as `deploy/e2e.py` goes, which this draft did not
run (the running stack was not to be used).

### H-8 "May have been made" is sometimes said when nothing was
Not unsafe, but an app reading the answer cannot tell: a list grant, invitation or removal whose **first** entry
could not get the lock answers 503 "some of its changes may have been made", where the single call answers a plain
503 and a list register answers a plain 503. P-04 records it.

### H-9 Small mismatches between a spec and the code
- Theme spec: "`welcome`: up to 200 characters"; the code refuses an empty welcome (1 to 200; leave it out for none).
- Sign-in spec: `start` is shown without `await`; in the code it is `async` (it asks for the issuer).
- An invalid address is no longer counted against the minute cap (R-INV-34); the old matrix row IN-1 said it was.
