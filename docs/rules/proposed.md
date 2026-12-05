# Proposed rules: what is still open

**Status, 2026-12-05.** The owner approved every rule and every rewording this page held: P-01 to P-33 are now
approved rules in `invariants.md` (sections H to M, under the same numbers), and the rewordings R-INV-05, 08, 15, 17
to 20, 27 to 29, 32 to 34, R-X2, R-X3, R-A9 and R-A10 are applied there to the rules they reworded. Nothing on this
page is an approved rule, and nothing proposed is left waiting for approval.

What stays here: the holes and contradictions found while mapping (H-1 to H-9), each with its status, and the places
where writing the proofs showed the code doing less than an approved rule says (H-10 to H-14). Row IDs (LS-…, CE-…)
are those of `decision-matrices.md`, section 7.

| | | Status |
|---|---|---|
| H-1 | Anyone could ask which app names and titles exist | Closed 2026-12-05 (code) |
| H-2 | Two apps could end with the same title | Closed 2026-12-05 (code) |
| H-3 | A title can block a name | Decided and closed 2026-12-05 (P-14) |
| H-4 | A list delete and a list revoke hold the lock for the whole list | **Decided 2026-12-05: kept as it is**; P-07 stands with its exception, the sign-in spec gives way |
| H-5 | A reserved word is refused as a title only when it is the whole title | **Decided 2026-12-05: kept as it is** |
| H-6 | doorman cannot tell whether its realm enforces members only | Open |
| H-7 | The member step has no automated test | Open |
| H-8 | "May have been made" is sometimes said when nothing was | Open (P-04 records it); one more case since 2026-12-05 |
| H-9 | Small mismatches between a spec and the code | Open |
| H-10 | P-04: a Postgres failure inside the first entry answered 500, not "may have been made" | Closed 2026-12-05 (code) |
| H-11 | P-03: an empty list delete or revoke took the app's lock | Closed 2026-12-05 (code) |
| H-12 | P-29: a session ended in one process could be written back by a renewal in another | Closed 2026-12-05 (the owner's decision; code). The other half is a known limit, left open: X12 |
| H-13 | P-30: signing out failed when the issuer was not yet known and Keycloak was out of reach | Closed 2026-12-05 (code) |
| H-14 | P-04 to the letter: adding roles, or removing roles without `member`, in a list answered the plain 503 | Decided by the owner and closed 2026-12-05 (code) |

---

## Holes and contradictions found while mapping

### H-1 Anyone can ask which app names and titles exist (new)
`RegistrationService.register` compares the title and the name with every app's **before** it looks at the
registration token. Scenario: with no token at all, send `POST /apps` with `Authorization: Bearer x`, a valid
definition named `zz-probe` and `branding.title = "billing"`. If an app is named or titled "billing" the answer is
422 "The title 'billing' is another app's name or title."; if not, 401. Swapping the roles (name `billing`, no
title) tells whether some app's *title* is "billing". Bounded only by 10 registration requests a minute per
address. Before branding, an anonymous caller learned nothing (RG-2 came before RG-3). INV-04 ("changes nothing")
is not broken; nothing approved says anonymous callers *learn* nothing, and app names are also visible as client IDs
in sign-in addresses, so the owner may accept it. Closing it means claiming the token before the comparison.
A registered app has the same oracle through `PUT /apps/self` (INV-08).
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
list"); the single delete has the same shape for one item.
- **Decided 2026-12-05: kept as it is.** A list delete and a list revoke hold the app's lock for the whole list.
  P-07 stands with this exception, and the sign-in spec gives way. No code changed. The exception is a run of the
  Lean model (`Lists.lean` · `list_delete_holds_the_lock_throughout`).

### H-5 A reserved name is refused as a title only when it is the whole title
`Branding.check` refuses a title equal to `doorman`, `grafana`, … but not one that starts with it: "Doorman Admin"
and "doorman console" pass, although the name rule (INV-28) refuses `doorman-…`. A title wholly in Cyrillic or Greek
letters that looks like a Latin one also passes (only a mix within one title is refused). The "Sign-in by doorman"
line (P-19) is the remaining guard. The theme spec asks only for equality, so this is as specified; INV-28's "no
app can pass for … doorman's own" is what it weakens.
- **Decided 2026-12-05: kept as it is.** Only a whole reserved word is refused as a title; a title that starts with
  one, or looks like one in other letters, is accepted. No code changed.

### H-6 doorman cannot tell whether its realm enforces members only
The rule lives entirely in Keycloak's configuration. A realm created before 2026-12-05 keeps signing in any account
until `members_only.py` is run by hand; nothing in doorman checks or reports it. Not a bug in the new code; it is why
X2 keeps a "Left" and A10 names the step. **Open.** The case is a theorem of the Lean model (`MembersOnly.lean` ·
`x2_left_old_realm`).

### H-7 The member step has no automated test
`RequireAppMember.java`, the policy binding and the theme's second check are pinned by no test in the repository;
the tests pin the realm file's shape and the migration script. The spec's "prove it live" list (single sign-on,
`prompt=none`, reset, set-password link) is covered only as far as `deploy/e2e.py` goes, which this draft did not
run (the running stack was not to be used). **Open.** Since 2026-12-05 the step and the two flows are modelled and
proved in `lean/MembersOnly.lean` (P-20 to P-22), under the assumption that Keycloak runs a flow as modelled; that is
not a test of the Java. The set-password link runs no flow of the realm file and has neither proof nor test.

### H-8 "May have been made" is sometimes said when nothing was
Not unsafe, but an app reading the answer cannot tell: a list grant, invitation or removal whose **first** entry
could not get the lock answers 503 "some of its changes may have been made", where the single call answers a plain
503 and a list register answers a plain 503. P-04 records it ("errs on the safe side"). **Open.** Reached in the
Lean model (`Lists.lean` · `h8_may_have_been_made_when_nothing_was`, against `register_lock_not_had_is_plain`).
Since 2026-12-05 (H-10) there is one more case of the same kind, in every list form: the first write of the first
entry fails without having taken effect, and the answer is "may have been made" (`Lists.lean` ·
`first_write_fails_and_may_have_been_made_is_said`).

### H-9 Small mismatches between a spec and the code
- Theme spec: "`welcome`: up to 200 characters"; the code refuses an empty welcome (1 to 200; leave it out for none).
- Sign-in spec: `start` is shown without `await`; in the code it is `async` (it asks for the issuer).
- An invalid address is no longer counted against the minute cap (INV-34); the old matrix row IN-1 said it was.

**Open.**

---

## Found while proving (2026-12-05)

Five places where the code did less than an approved rule says. The code was changed for each the same day; each
is kept here with what it was and how it was closed.

### H-10 A Postgres failure inside the first entry of a list answered 500 (P-04)
P-04: "When a dependency fails … the answer is never 'done'; it says that some changes may have been made and that
the same call may be sent again: 503". `part_way` gave that answer for a failure that is not `Unavailable` only when
an earlier entry was already done; with nothing done yet the error was raised as it was, and the route answered 500,
although a write might have been made: a list register with an owner whose item was stored and whose grant record
then failed; a list delete whose grants had left OpenFGA and whose transaction then failed; a list grant failing at
the first person's second role.
- **Closed 2026-12-05.** `part_way(done, writing=True)` now wraps the writes of every hold
  (`app/modules/access/application/logic/changes.py`; `grants_service.py` · `register_each`, `delete_each`,
  `grant_each`, `revoke_each`; `membership_service.py` · `_invite`, `remove_roles`): whatever fails from a hold's first
  write on is answered "some of its changes may have been made" (503 for a dependency, Postgres or anything
  unexpected, which `_partly` logs with its traceback; 422 for a refusal). Before the first write of the first entry
  the plain answer stays, and nothing was written. `POST /users/{id}/roles/remove` with `member` among the roles
  answers the same way (`remove_roles_each`); the single calls are unchanged (RR-3 503, RR-7 500). Matrix: LS-4, LS-7,
  LS-9, LS-D5, LS-V4, RL-4 to RL-6. Tests: logic/test_changes ·
  test_a_failure_once_a_write_was_begun_says_some_changes_may_have_been_made(); each form's
  test_a_failure_in_the_first_…_says_some_changes_may_have_been_made_once_a_write_was_begun(); test_remove_roles_each.
  Lean: `Lists.lean` · `p04_in_hold`, `p01_nothing_changed`, `first_entry_failure_says_may_have_been_made`,
  `list_delete_failure_says_may_have_been_made`, `remove_one_failure_says_may_have_been_made`; the old behaviour is
  the mutant `mutant_no_writing_flag`. What it costs is one more case of H-8.

### H-11 An empty list delete or revoke took the app's lock (P-03)
P-03: "An empty list changes nothing, takes no lock". `delete_each` and `revoke_each` took the lock before they
looked at the list, so an empty one could wait 30 seconds and answer 503.
- **Closed 2026-12-05.** An empty list delete reads only the app, and a list revoke with no people or no roles makes
  its checks, without the lock; both are still refused for a disabled app or a token from before the cut-off (LS-D0,
  LS-V0). Tests: test_delete_resources · test_an_empty_list_changes_nothing_and_takes_no_lock(); test_revoke_roles ·
  test_empty_lists_change_nothing_and_take_no_lock(). Lean: `Lists.lean` · `p03_empty_has_no_entry`,
  `p03_empty_still_refused`, `empty_delete_takes_no_lock`, `empty_revoke_takes_no_lock`.

### H-12 A session ended in one process could come back through a renewal in another (P-29)
P-29: "A session ended meanwhile is not written back by a renewal that was under way." The lock that orders a
renewal and an `end` is per event loop, and a store offered only get, set and delete: a renewal in one process read
the session again, found it, another process's `end` deleted it, and the renewal wrote it back.
- **Decided by the owner and closed 2026-12-05.** A `Store` has a fourth method, `replace(key, value, seconds)`,
  which keeps the value only if the key still holds one that has not expired, in one step; a renewal writes its
  tokens back with it, and a client made with a store that has no `replace` is refused (SS-15, SS-18). Tests:
  sdk/test_sessions · test_a_session_another_process_ends_during_a_renewal_is_not_written_back(),
  test_the_memory_store_replaces_only_a_value_it_still_holds(),
  test_a_store_without_replace_is_refused_when_the_client_is_made(). Lean: `Client.lean` · `p29_never_comes_back`, now
  for any number of processes; the old behaviour is the mutant `mutant_read_then_set`. It rests on a store's
  `replace` being one step, which the client cannot check.
- **Left open by choice, a known limit (X12 in `invariants.md`):** a renewal Keycloak refuses in one process reads
  the store again, finds the tokens it sent, and deletes; tokens another process stored between that read and the
  delete go with it. One person is signed out for nothing; nobody is let in. Lean: `Client.lean` ·
  `p29_refused_renewal_deletes_tokens_just_stored`.

### H-13 Signing out failed when Keycloak was out of reach and the issuer was not yet known (P-30)
P-30: "`end` … does not fail for want of a session or of Keycloak." `end` built the sign-out address from the issuer,
which, when the client was given none, is fetched from Keycloak the first time a process needs it: in a process just
started, with Keycloak out of reach, `end` forgot the session and then raised.
- **Closed 2026-12-05.** `end` catches it: the address is then `home_url`, else the root of the app's own origin,
  else `/` (SS-17). Test: sdk/test_sessions ·
  test_end_works_when_the_issuer_is_not_yet_known_and_keycloak_cannot_be_reached(). Lean: `Client.lean` · `p30`,
  `p30_issuer_unknown_and_keycloak_down`; the old behaviour is the mutant `mutant_end_needs_the_issuer`.

### H-14 Adding roles, or removing roles without `member`, in a list answered the plain 503 (P-04, to the letter)
`POST /users/{id}/roles/add` and `/roles/remove` are among the list forms P-04 speaks of. With several roles and no
`member` among those to remove, the change is one write to Keycloak, and when it failed the answer was the plain 503
"A dependency is unavailable.", without the words that some changes may have been made, although the write may have
taken effect with its answer lost (A7).
- **Decided by the owner and closed 2026-12-05: both calls give the long message.** The one write sits in
  `part_way(done, writing=True)` (`membership_service.py` · `add_roles`, `remove_roles`; `controller.py` ·
  `add_roles_each`, `remove_roles_each`): its failure, a dependency's or anything unexpected (logged), answers "some
  of its changes may have been made" (503). The checks, the lock and the read before the write stay plain; the
  single-role routes are unchanged. Matrix: RL-7 to RL-9. Tests: access/application/test_add_roles_each ("the
  identity system down on the write", "an unexpected error on the write",
  test_sent_again_after_a_failure_on_the_write_the_call_finishes(),
  test_the_single_form_keeps_its_plain_answer_when_the_write_fails()); test_remove_roles_each (the "…, without
  member" cases). Not modelled in Lean: one hold and one write, with no state of the list model.
