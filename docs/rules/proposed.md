# Proposed rules: what is still open

**Approved, 2026-12-05.** The owner approved every rule and every rewording this page held before the queue and
credits: P-01 to P-33 are approved rules in `invariants.md` (sections H to M, under the same numbers), and the
rewordings R-INV-05, 08, 15, 17 to 20, 27 to 29, 32 to 34, R-X2, R-X3, R-A9 and R-A10 are applied there to the rules
they reworded.

**Approved, 2026-12-06.** The owner approved, as they were proposed, the exact words of every rule and rewording
this page held for the queue and credits (`docs/superpowers/specs/2026-12-05-queue-and-credits-design.md`, "Rules,
profile and deployment"). The rewordings R-INV-06, 07, 08, 10, 11, 25, 32, 33, 37, R-P-31, R-A9 and R-A10 are applied
in `invariants.md` to the rules they reworded, and P-34 to P-38 are approved rules there (section N, under the same
numbers). What the owner decided on the way (fifteen decisions) is in `invariants.md`, "The owner's answers
(2026-12-06)". The proofs are in `docs/rules/lean/` (`Credits.lean`, `Deliveries.lean`, and `Registration.lean` for
the callback scope). No proposal is waiting on this page.

**Found while proving, 2026-12-06; decided, 2026-12-07.** Writing those proofs found five places, H-37 to H-41, in
"Found while proving (2026-12-06)" at the end of this page. Three were sentences of approved rules that the code did
not uphold to the letter (H-37, H-38, H-40), one was a sentence that could be read two ways (H-41), and one was a
case no approved sentence spoke of (H-39). The owner decided all five on 2026-12-07: each is accepted by changing
the wording, with no code change. The words the owner approved are in `invariants.md`, in INV-06, INV-25, P-34 and
P-38.

What else is here: the holes and contradictions found while mapping (H-1 to H-9), each with its status; the places
where writing the proofs showed the code doing less than an approved rule says (H-10 to H-14); and the places where
the queue and credits read or differ from their design (H-15 to H-36); and the places found while proving the
rules of the queue and credits (H-37 to H-41). Row IDs (LS-…, CE-…) are those of
`decision-matrices.md`, section 7.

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
| H-15 | A crashed dispatcher's deliveries could be stranded | Decided 2026-12-05 (built) |
| H-16 | A publish and a full queue | **Decided 2026-12-05: the owner's own decision** (built). Its log line: **decided 2026-12-06** |
| H-17 | A subscription whose endpoint is later removed | Decided 2026-12-05 (built) |
| H-18 | `ALLOW_LOCAL_CALLBACKS` is wider than `ALLOW_LOCAL_REDIRECTS` | Decided 2026-12-05 (built). `compose.yaml` sets it: development only |
| H-19 | "A name inside doorman's network" | Decided 2026-12-05 (built) |
| H-20 | "A disable cancels it": nothing happens at the moment of the disable | Decided 2026-12-05 (built) |
| H-21 | No per-address number for sends | Decided 2026-12-05 (built) |
| H-22 | The `worker/` part needed a test tier | Decided 2026-12-05 (built) |
| H-23 | A realm made earlier has no `doorman-callbacks` client | Decided 2026-12-05. Older local data must be wiped once |
| H-24 | A publish's credits come back by the sweep, not with the status change | **Decided by the owner, 2026-12-06: kept as it is** |
| H-25 | A refund goes to a balance by its name | **Decided by the owner, 2026-12-06: kept as it is** |
| H-26 | The design's claim step does not describe pacing | **Decided by the owner, 2026-12-06: kept as it is**; now in the design |
| H-27 | A delivery put back after a lost lease is due at once | **Decided by the owner, 2026-12-06: kept as it is** |
| H-28 | An attempt can take about 13 seconds, not 10 | **Decided by the owner, 2026-12-06: kept as it is**, worded as 10 seconds for the call after at most 3 to look the name up |
| H-29 | A cancel and a publish wrote their log lines inside the request | **Decided by the owner, 2026-12-06: changed.** Closed (code) |
| H-30 | A `spend` above the balance's capacity answers 402 | **Decided by the owner, 2026-12-06: kept as it is** |
| H-31 | Which calls are checked and counted as light calls | **Decided by the owner, 2026-12-06: kept as it is**; the guide says so |
| H-32 | What one app now learns of, or causes in, another | **Decided by the owner, 2026-12-06**: the log lines, and what a publisher sees |
| H-33 | The cost of one claim for a receiver with a long paced backlog | Closed in the code. What is left is a recorded limit; no question |
| H-34 | Small mismatches between the design and the code | **Decided by the owner, 2026-12-06: all accepted**; the guide states the first five |
| H-35 | The claim round read consent once, a few seconds before the post | **Decided by the owner, 2026-12-06: changed.** Closed (code): it is read again just before each post |
| H-36 | A receiver the dispatcher has no token for | **Decided by the owner, 2026-12-06: kept as it is** |
| H-37 | INV-06 to the letter: a failed registration can remove a callback scope that was there before it began | **Decided by the owner, 2026-12-07: wording changed** (INV-06), no code change |
| H-38 | P-34 to the letter: a disable or a withdrawal committed before the reads begin does not stop the post if it is undone before its own read | **Decided by the owner, 2026-12-07: wording changed** (P-34), no code change |
| H-39 | A claim round or a sweep cancels on what it read earlier: a delivery that never lacked consent can be cancelled | **Decided by the owner, 2026-12-07: wording changed** (INV-25), no code change |
| H-40 | P-38 to the letter: the clean-up of old records clears the `key` of a delivery in flight | **Decided by the owner, 2026-12-07: wording changed** (P-38), no code change |
| H-41 | P-34, the 45 seconds: they bound the time the attempt reads, and the post is made after that read | **Decided by the owner, 2026-12-07: wording changed** (P-34), no code change |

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

---

## Holes and contradictions of the queue and credits (2026-12-05)

Two groups. H-15 to H-23 are gaps in the design that the owner decided on 2026-12-05 (H-16 is the owner's own
decision); the code follows each decision. H-24 to H-36 are places where the code differed from the design, or did
something the design did not describe. The owner decided every one of them on 2026-12-06: each says what the code
does and what was decided, under the number of its question in `invariants.md`, "The owner's answers
(2026-12-06)". Two changed the
code (H-29, H-35); the others are now in the design as built. None is open. The design is
`docs/superpowers/specs/2026-12-05-queue-and-credits-design.md`.

### H-15 A crashed dispatcher's deliveries could be stranded
The design's claim loop lists only receivers with a *pending* delivery due, and puts back run-out leases only for
those. A receiver whose only deliveries were the dead dispatcher's `delivering` ones would never be visited.
- **Decided 2026-12-05.** The list of receivers due also holds every receiver with a `delivering` delivery whose lease
  has run out, whatever that receiver's state (P-38). Tests: relay/application/test_claim_deliveries · "a receiver
  with only an expired lease is still visited"; relay/adapters/test_db_queue ·
  test_a_receiver_at_its_cap_is_listed_once_a_lease_runs_out().

### H-16 A publish and a full queue
The limits table said 429 over a waiting cap, with no word on a publish; read to the letter, one subscriber with a
full queue would have refused the publish for all.
- **Decided by the owner, 2026-12-05** (in the design): only the subscriber whose queue is full is skipped; the
  others get their copies; the publish is not refused; the skip is logged; nothing is kept for later (P-34). With
  it: the publisher is told `skipped`, a number; a publish that made no copy charges nothing (P-35).
- **What "never fails silently" comes to in the code:** the count is always in the publisher's answer and is
  kept with the publication. The log lines, one for the publisher and one for the subscriber, are written by a
  dispatcher within about 30 seconds of the publish; if Loki does not take them, or more than about 10,000 lines
  wait unwritten, they are lost. The skipped subscriber then has no way to learn of the skip. The design's own
  table says "Lost if Loki is down".
- **Decided by the owner, 2026-12-06:** such a line is notice enough (Q8), and the publish does not wait for it
  (Q5; R-INV-11, H-29).

### H-17 A subscription whose endpoint is later removed
Only `accepts` blocks an endpoint's removal; the design says nothing of an endpoint a subscription names.
- **Decided 2026-12-05.** The update is allowed. A publish makes no copy for that subscription, and a waiting copy
  is cancelled, as when consent is withdrawn (R-INV-25). The subscription itself stays, and counts towards the 200.
  Tests: relay/application/test_publish_event · "a subscriber whose endpoint is gone gets no copy";
  relay/domain/test_delivery · "not to an endpoint the receiver no longer declares".

### H-18 `ALLOW_LOCAL_CALLBACKS` is wider than `ALLOW_LOCAL_REDIRECTS`
The design says "like `ALLOW_LOCAL_REDIRECTS`", which allows only `http://localhost`; a dispatcher in a container
cannot reach an app that way.
- **Decided 2026-12-05.** When it is set, an endpoint may be plain HTTP on any host, and the check of the resolved
  address is skipped. It is for a developer's machine only. The shipped `compose.yaml` sets it, as a local stack
  needs; any real deployment must leave it off. Tests: apps/domain/test_definition ·
  test_allowing_local_redirects_does_not_allow_local_endpoints(); relay/adapters/test_http_callbacks ·
  test_plain_http_is_refused_unless_local_callbacks_are_allowed(),
  test_with_local_callbacks_allowed_nothing_is_resolved_or_checked().

### H-19 "A name inside doorman's network"
- **Decided 2026-12-05.** At registration: a host ending in `.internal`, `.local`, `.localhost`, `.lan` or
  `.home.arpa` is refused, beside IP addresses and single-word hosts. The real guard is at each attempt: the name is
  resolved, and the call is made only if every address it has is a public one. Tests: apps/domain/test_definition ·
  "a host inside the network", "a home network host"; relay/adapters/test_http_callbacks ·
  test_a_host_that_resolves_to_an_inner_address_is_not_called(),
  test_one_inner_address_among_several_refuses_the_call(), test_the_call_goes_to_the_address_that_was_checked().

### H-20 "A disable cancels it": nothing happens at the moment of the disable
- **Decided 2026-12-05.** A disable does not touch the queue. A claim takes none of a disabled sender's deliveries,
  and the sweep cancels and refunds them: within about 30 seconds, plus the time a sweep takes. R-INV-10, point 5,
  is worded so.

### H-21 No per-address number for sends
- **Decided 2026-12-05.** 1,200 a minute per address, counted apart, as for other calls (R-INV-33).

### H-22 The `worker/` part needed a test tier
- **Decided 2026-12-05.** It uses the tier `web/` uses (a fake controller, injected). The architecture profile
  changed only by the `worker/` part the owner approved.

### H-23 A realm made earlier has no `doorman-callbacks` client
The realm file is read only when the realm is first made.
- **Decided 2026-12-05:** the local realm is made again; there is no data to carry over. Before this code runs on
  older local data, the local volumes must be removed once (guide, `operators.md`, "Data made by an older version").
  An app registered before callback tokens has no callback scope, and nothing adds one: deliveries to it would wait
  and expire. With no deployment and no data kept, no such app exists.

### H-24 A publish's credits come back by the sweep, not with the status change (differs from the design)
The design: "The take, the delivery rows and (for a refund) the status change are one Postgres transaction." That is
true for a job. For a publish the refund depends on all its copies, not on one status change, and the code leaves it
to the sweep.
- **What the code does:** each sweep looks for paid publishes not yet refunded whose copies are all `failed`,
  `expired` or `cancelled`, marks each refunded and gives the credits back, in one transaction. A dispatcher sweeps
  when it starts and then 30 seconds after its last sweep ended. So the refund is up to about 30 seconds late, plus
  the time a sweep takes, and waits for a dispatcher to run. It is still at most once and never above capacity
  (P-36). A publish with no copy left in the database is never refunded: its copies are the only evidence that none
  was delivered. That is reached only if no refund could be made for 30 days.
- **Decided by the owner, 2026-12-06: kept as it is** (Q1), and now in the design.

### H-25 A refund goes to a balance by its name (not in the design until 2026-12-06)
The design said only that a refund to a balance deleted meanwhile is dropped.
- **Decided by the owner, 2026-12-06: kept as it is**, and now in the design. A balance is its name. A refund goes
  to the sender's balance of that name as it is at that moment; so one deleted and made again receives it, up to its
  capacity. The app controls its own balances and could `give` itself the same. Test:
  relay/adapters/test_db_queue ·
  test_a_late_refund_lands_in_a_balance_deleted_and_made_again_under_the_name_never_above_its_capacity().

### H-26 The design's claim step does not describe pacing (the design is silent)
The design's step 4 says only "takes the pace, if any", and its table says "Short: the delivery waits (not an
attempt) and may expire". It does not say what a waiting delivery does to those behind it. Built to the letter, one
paced endpoint without credit would have held back the receiver's other deliveries.
- **What the code does:**
  1. Deliveries are still taken oldest first.
  2. Before anything is locked, the claim reads the receiver's pace balances once and shares out the credits they
     hold among the oldest paced deliveries.
  3. When a pace balance has no credit left for a delivery, **every due delivery that balance paces waits
     together**: jobs from any sender to any endpoint with that pace, and event copies heard there. They wait until
     the balance would hold a credit again, or 60 seconds when it never would by itself. No attempt is counted. One
     statement does this for each pace that is short; a receiver has at most 10 endpoints, so at most 10 paces.
  4. The claim then **reads on** to the next due deliveries, until its places are filled or nothing more had to
     wait. Deliveries to an endpoint without a pace, or with a pace that has credit, are not held back.
  5. Only then are the credits taken, under the balance's lock. A delivery found short only at that point (another
     call took the credit in between) **waits alone**.
  6. Each attempt takes 1, a retry too. A pace that names no existing balance does not pace. A waiting delivery may
     expire. A credit taken is not given back if the attempt fails (P-36).
- Tests: relay/application/test_claim_deliveries ·
  test_a_short_pace_makes_every_due_delivery_it_paces_wait_in_one_statement(),
  test_a_short_pace_makes_the_event_copies_it_paces_wait_too(),
  test_the_claim_keeps_looking_past_short_routes_and_shares_the_credits_once(),
  test_several_paces_on_one_receiver_are_each_shared_out_on_their_own(),
  test_a_paced_route_is_served_first_in_first_out(),
  test_a_paced_backlog_does_not_starve_the_receiver_s_deliveries_to_an_endpoint_without_a_pace(),
  test_a_delivery_short_of_its_pace_waits_with_no_attempt_counted(), test_a_retry_takes_one_again(), "a pace that
  names no balance does not pace"; relay/adapters/test_db_queue ·
  test_wait_routes_waits_every_due_pending_row_of_those_jobs_and_events_to_the_receiver_only(),
  test_wait_leaves_a_candidate_pending_with_its_attempts_but_due_later(),
  test_paced_takes_one_for_each_name_from_the_receiver_s_own_balance(); relay/application/test_sweep_queue ·
  test_a_paced_delivery_that_waits_past_its_max_wait_expires(). Point 5, the delivery that waits alone, is tested
  in the database adapter only; no test of the claim reaches it.
- **Decided by the owner, 2026-12-06: kept as it is** (Q2). The points are in the design's claim loop. Since the
  same day, a credit taken is also not given back when the attempt is not made (P-36).

### H-27 A delivery put back after a lost lease is due at once (differs from the design)
The design gives the retries their waits (10 seconds, 1 minute, 5 minutes, 30 minutes, 2 hours) and says the lost
attempt "counts as one of the six". It does not say when the next attempt comes.
- **What the code does:** the delivery is `pending` and due at once; the lost attempt counts. The lease (60 seconds)
  has already been waited out. So a receiver that makes dispatchers die could be tried six times within a few
  minutes, not over 2 hours 36 minutes.
- **Decided by the owner, 2026-12-06: kept as it is** (Q3), and now in the design. A delivery put back because its
  attempt was not made (P-38) is due at once too.

### H-28 An attempt can take about 13 seconds, not 10 (differs from the design)
The design: "anything but a 2xx within 10 seconds (3 to connect)".
- **What the code does:** the name is looked up first, for at most 3 seconds; then the post has 3 seconds to connect
  and 10 in all, a slow answer included. So the worst case is about 13 seconds from start to result. The 10-second
  rule holds for the post itself. Nothing else depends on it: the lease is 60 seconds, and no post begins with 15
  seconds or less of it left. Tests: relay/adapters/test_http_callbacks ·
  test_an_attempt_has_3_seconds_to_connect_and_10_in_all(), test_an_attempt_past_its_whole_time_is_none(),
  test_a_name_that_takes_too_long_to_resolve_is_not_called().
- **Decided by the owner, 2026-12-06: kept as it is** (Q4), worded "10 seconds for the call, after at most 3 to
  look the name up". The design and the guide say so.

### H-29 A cancel and a publish wrote their log lines inside the request (the design was silent)
The design said the lines are written "as a delivery's result is written", which a dispatcher does. A cancel and a
publish's skips happen in an app's request, with no dispatcher involved.
- **What the code did:** each wrote all its lines in one push before it answered, waiting at most about 2 seconds
  at each step of the push, so a few seconds at worst when Loki was slow.
- **Decided by the owner, 2026-12-06: changed** (Q5). **Closed (code).** The request stores, in the transaction
  that makes its change, which delivery or publication a line is due for (table `outcome_lines`, an ID only), and
  answers. The sweep of a dispatcher takes those rows and writes the lines, within about 30 seconds. The API pushes
  no line about a delivery; `SendingService` is given no log server. R-INV-11 has the exact words, the bound on the
  table (about 10,000 rows, the oldest dropped) and the tests.
- **What it costs:** a cancel's and a skip's line come up to about 30 seconds late, stamped with the time they are
  written; and they wait for a dispatcher to run. They may still be lost, as Q8 allows.
- **A database made before this change** lacks only that table. No existing table changed, and doorman makes a
  missing table at start (ADR 0015), so nothing is done by hand: guide, `operators.md`, "Data made by an older
  version".
- **Not verified:** on Postgres. The tests run on SQLite, where a row lock is not taken; the statement that takes
  the rows is checked to ask Postgres to pass over held rows, and `alembic check` was run on SQLite only.

### H-30 A `spend` above the balance's capacity answers 402 (not in the design)
`credits.take` of more than the capacity is a 422. The design does not say what a send does when its `spend`, times
its targets, is more than the balance can ever hold.
- **What the code does:** it is a short balance that never fills: 402 with no `Retry-After`. Tests:
  relay/application/test_send_jobs · "more than the capacity is short for good", "three jobs asking more than the
  capacity in all".
- **Decided by the owner, 2026-12-06: kept as it is** (Q6), and now in the design.

### H-31 Which calls are checked and counted as light calls (the design is silent)
The design's table counts "sends and publishes" apart at 600 a minute, and credit calls apart at 6,000. It gives no
number for the other queue calls, and does not say which calls read the app again.
- **Counted:** subscribing, unsubscribing, listing subscriptions, and reading, listing and cancelling deliveries
  count with the app's ordinary calls (600 a minute per app, 1,200 per address, shared with its changes to members,
  items and grants). A list counts once for each distinct entry (R-INV-33). So an app that polls its deliveries
  often uses up the room for its other changes.
- **Checked:** credit calls, and reading, listing and cancelling deliveries, and listing subscriptions, are checked
  at the door only (R-INV-10, point 2). A send, a publish, a subscription and an unsubscription read the app again.
- **Decided by the owner, 2026-12-06: both kept as they are** (Q7). The design and the guide
  (`reference/http-api.md`, "Limits"; `guide/jobs-and-events.md`, "Read and cancel what you sent") say so.

### H-32 What one app now learns of, or causes in, another (the design is silent or brief)
All four are written out in R-INV-08. Each reaches only an app that consented.
1. doorman writes delivery lines into the receiver's log stream, so a sender adds lines to another app's logs: fixed
   fields, never a payload, not counted against the allowance. **Decided by the owner, 2026-12-06: accepted**
   (Q8).
2. A sender an app accepts learns from a 429 that the app's queue is full. An app it does not accept gets the 404
   first. No question: the design's limits table gives the 429.
3. A publisher sees which of the apps it listed got a copy or were skipped: in the list of what it sent, and in its
   own log lines. **Decided by the owner, 2026-12-06**, and in the design ("What a publisher may see").
4. Each attempt at a paced endpoint spends the receiver's own credit, whoever sent the delivery. The receiver chose
   that when it declared the pace.

### H-33 The cost of one claim for a receiver with a long paced backlog (a limit, no question)
A claim once made the deliveries of each short route wait in a statement of its own, and a receiver with thousands
of short routes made one claim take seconds. **That is closed in the code:** one statement makes every due delivery
of a short pace wait, so a claim makes at most 10 such statements for a receiver (H-26, point 3). The question this
hole had asked for that change, so it needs no answer.
- **What is left, as a limit:** one such statement can change up to about 10,000 rows (the receiver's waiting cap,
  and the few above it) and holds them until the claim is committed. A cancel or a sweep step that needs one of
  those rows meanwhile waits for it; on Postgres a call waits at most 5 seconds for a lock and then answers 503, and
  can be sent again. How long that statement takes on Postgres with a full queue is not measured.
- An app reaches this only with its own consent: the deliveries are ones it accepts, to endpoints it paced, on a
  balance it let run out.
- Tests: relay/application/test_claim_deliveries ·
  test_a_short_pace_makes_every_due_delivery_it_paces_wait_in_one_statement(),
  test_a_pace_that_names_no_balance_is_read_once().

### H-34 Small mismatches between the design and the code
None changes a rule above. **Decided by the owner, 2026-12-06: each is accepted as it is** (Q12). The guide states
the first five (`guide/jobs-and-events.md`: sections 2, 3, 5 and "Security"; `guide/credits.md`, "Keys"), and the
design lists all of them under "Questions for the owner".
- A send names up to 100 target apps. The design's "50 apps in any one list" is read as the lists of a definition.
- Only a call that went through is remembered under its `key`. A short `take`, and a send or a publish that was
  refused, leave no key: the same key sent again is tried anew. For credits, one key is one answer for the app,
  whether it was a `take`, a `give` or a `charge`.
- Expiry is the sweep's. A delivery past its `max_wait` is never taken for an attempt, but it reads `pending`, and
  can still be cancelled, until the next sweep: up to about 30 seconds, plus the time a sweep takes.
- An endpoint that cannot be called (a name that does not resolve, or that resolves to an inner address) is a failed
  attempt and counts as one of the six. Only the first address of a name is tried. A receiver reachable only
  through NAT64 cannot be called.
- A subscription whose publisher no longer lists the app stays, counts towards the 200, and is not marked in the
  list of subscriptions.
- The number waiting for a receiver can pass a cap by the few deliveries that come back from an attempt (R-INV-33).
- A sender disabled between the door and the send may be told 404 where 401 was due, because the targets are checked
  first (R-INV-10, point 1).
- A disabled app keeps its callback scope in Keycloak. Nothing is delivered to it while it is disabled (R-INV-06).
- A dispatcher with no free thread claims nothing in that round, so it puts back no run-out lease then (P-38).
- `deliveries.verify` allows no difference between the app's clock and Keycloak's.
- The names of a publish's skipped subscribers are kept with the publication for 30 days; no route shows them.

### H-35 The claim round read consent once, a few seconds before the post (the design says "at every attempt")
The design: "Consent, the subscription, and whether the sender is enabled are read again at every attempt."
- **What the code did:** a claim round read each app's definition and state once, and used that for every delivery
  it claimed in the round. A post was made on consent read a few seconds earlier, and not read again.
- **Decided by the owner, 2026-12-06: changed** (Q10). **Closed (code).** The dispatcher reads again just before
  each post, on the attempt's own thread: the sender, the receiver, for an event's copy the subscription, and the
  endpoint's address. A post that is no longer allowed is not made; the delivery goes back to wait with the attempt
  not counted. P-34 and P-38 have the exact words.
- **What stays, and was accepted with it:** a round still reads each app once for its claims, lists at most 100
  receivers, visits no new one once 5 seconds have passed, and hands out its attempts when it ends. Receivers not
  reached in a round wait for the next. Those with the fewest attempts in flight are listed first, then those whose
  due delivery is oldest. The outer bound is the lease: no post begins later than 45 seconds after its claim.
- **What it costs:** two or three more reads of the database for each attempt (the sender, the receiver, and for
  an event's copy the subscription), made with no lock. A moment is still left between the read and the post.
- Tests: relay/application/test_deliver_attempt ·
  test_a_delivery_no_longer_allowed_is_not_posted_and_waits_again_with_the_attempt_not_counted(),
  test_consent_withdrawn_between_the_claim_and_the_post_stops_the_post_and_the_next_claim_cancels_and_refunds(),
  test_when_it_cannot_be_read_whether_the_delivery_is_still_allowed_nothing_is_posted_or_written();
  relay/application/test_claim_deliveries · test_a_round_visits_no_further_receiver_once_5_seconds_have_passed(),
  "each receiver due is visited, oldest first", "a receiver disabled after it was listed is skipped";
  relay/adapters/test_db_queue · test_due_lists_the_receivers_with_fewer_attempts_in_flight_first();
  relay/application/test_deliver_attempt · "an attempt with 15 seconds or less of its lease left is not made". No
  test pins that an app is read once in a round. No live check makes a change between a claim and its post.

### H-36 A receiver the dispatcher has no token for (the design is brief)
The design: "No token: skip the receiver", and for Keycloak being down "nothing is claimed and no attempt is
counted; tried again every round". The code tells two cases apart.
- **Keycloak refuses the token** (the scope or the client is wrong): every due delivery of that receiver waits 60
  seconds, with no attempt counted, and the round goes on to the next receiver. Run-out leases of that receiver are
  still put back, and deliveries that lost their consent are still cancelled.
- **Keycloak does not answer** (within 3 seconds, or with a server error): that receiver's run-out leases are put
  back and its lost-consent deliveries cancelled, nothing of it is claimed, and **the round ends there**. Receivers
  listed after it get nothing in that round: no attempt, even where the dispatcher still holds their token, and no
  run-out lease put back. A receiver whose token the dispatcher still holds is served only when it is listed before
  the first one that needs a new token. Every round does the same until Keycloak answers. Deliveries wait and may
  expire; none is lost and no attempt is counted.
- Tests: relay/application/test_claim_deliveries ·
  test_a_receiver_keycloak_gives_no_token_waits_a_minute_and_leaves_the_due_list(),
  test_while_keycloak_does_not_answer_the_first_receiver_s_lapsed_lease_is_put_back_and_its_deliveries_wait_their_turn(),
  "Keycloak does not answer: the round ends, and that is not the database", "older receivers with no token do not
  hide one that has a token", test_without_a_token_a_job_that_lost_its_consent_is_still_cancelled_and_recorded();
  relay/adapters/test_keycloak_callback_tokens · test_keycloak_that_does_not_answer_is_unavailable(),
  test_a_token_keycloak_refuses_is_none(), test_the_wait_for_a_token_is_short().
- **Decided by the owner, 2026-12-06: kept as it is** (Q11), and now in the design. While Keycloak is down no new
  token can be had anyway; what is lost is the use of tokens still held, for at most their 5 minutes.

---

## Found while proving (2026-12-06)

Five places found while the Lean models of the queue and credits were written from the code (`docs/rules/lean/`,
`Credits.lean`, `Deliveries.lean`, `Registration.lean`). The models were written from the code, not from the rules,
so each place below is a run the checker accepts, or a statement read in the code where the model does not reach.
Nothing was changed for them when they were found: not the code, not a rule, not a model. P-35, P-36 and P-37 are
proved as they are worded; nothing was found against them.

**Decided by the owner, 2026-12-07: all five are accepted by changing the wording, with no code change.** Each place
below is kept as it was written on 2026-12-06, the rule quoted as it then read, with the decision under it. The
words now in force are in `invariants.md`.

### H-37 A failed registration can remove a callback scope that was there before it began (INV-06, to the letter)
INV-06: "doorman, Keycloak and the registration token are as they were before it began". Its own exception lets a
scope stay in Keycloak when it cannot be removed, and says the next registration of that name "deletes it and makes
it again". When that next registration fails too, its clean-up removes the scope it made, so the scope that was in
Keycloak before it began is gone. Keycloak is not as it was: it holds one scope fewer.
1. A registration of the name N makes its Keycloak client and the scope `callback-N`, and fails at saving the app.
2. Its clean-up cannot remove the scope (Keycloak does not answer that call), deletes the client and releases the
   token. The scope `callback-N` stays; the name is free. This is the exception INV-06 names.
3. A second registration of N, with a token: the client is made, the leftover scope is deleted and made again.
4. A later step fails (OpenFGA, say). The clean-up works: scope removed, client deleted, token released.
5. Before step 3 Keycloak held the scope `callback-N`; after step 4 it holds none.
- What holds: no app, no client, the token unused, the name free, and no other name's scope changed
  (`Registration.inv06`); the scope of the name is as it was or gone, never made where there was none; and all is as
  it was whenever no scope was left over when the registration began (`Registration.inv06_scope`).
- Lean: `Registration.leftover_scope_removed_by_a_failed_registration`.
- This leaves less behind, not more, and a leftover scope is usable by no app. **For the owner:** reword INV-06
  ("as they were before it began, but that a callback scope left over from an earlier failed clean-up may be gone"),
  or leave the code to put such a scope back.
- **Decided by the owner, 2026-12-07: wording changed, no code change.** INV-06 now reads "are as they were before
  it began, but that a callback scope left over from an earlier failed clean-up may be gone".

### H-38 A disable or a withdrawal undone between the reads does not stop the post (P-34, to the letter)
P-34: "A disable, or a consent withdrawn, that is committed before these reads begin therefore stops the post".
The reads just before a post are made one after another, each in a transaction of its own: for an event the
subscription, then the sender's app, then the receiver's app. A disable or a withdrawal committed before they begin
stops the post only if it still stands when its own read is made. One that is undone in between does not, and the
post can be made though at no single moment were all the conditions true.
1. An event copy from publisher P to subscriber S is claimed. P is then disabled (committed).
2. The attempt reads the subscription: it is there.
3. S unsubscribes. P is enabled again.
4. The attempt reads the sender P: enabled, and it declares the event. It reads the receiver S: enabled, with the
   endpoint.
5. The post is made. P's disable was committed before the reads began and did not stop it; and at every moment
   from step 1 on, either P was disabled or S was not subscribed.
- What holds: every post is made by an attempt each of whose own reads allowed it, and each read is of the database
  at its own step (`Deliveries.p34_post`, `p34_reads`); a disable or a withdrawal that still stands at its read
  stops the post (`p34_refused_never_posts`, `p38_not_made`).
- Lean: `Deliveries.reads_not_one_moment`.
- **For the owner:** reword the sentence ("that is committed before these reads begin, and not undone before its own
  read is made, stops the post"), or have the three reads made in one transaction.
- **Decided by the owner, 2026-12-07: wording changed, no code change.** P-34 now reads "that is committed before
  these reads begin, and not undone before its own read is made, therefore stops the post".

### H-39 A round or a sweep cancels on what it read earlier (INV-25, INV-10 point 5, P-34: no sentence speaks of it)
A claim round reads each app once and keeps what it read for the rest of the round; the sweep reads the apps and
then cancels route by route (`cancel_route`). Both cancel every `pending` delivery of a route they read as not
allowed, at the moment of the cancel, not of the read. A delivery accepted after the consent was put back, in the
same round or sweep, is cancelled and refunded though at no moment of its life did it lack consent.
1. A round reads the sender A while A is disabled (or while A's definition does not name the job).
2. A is enabled again (or the definition is put back). A sends a job to B: accepted, since the consent is there.
3. The same round reaches the route A to B with what it read in step 1, and cancels every `pending` job of it,
   the new one too. Its credits are given back; its line says it was cancelled.
- What holds: a delivery is cancelled only for a reading that did not allow it, made by the round that cancels
  (`Deliveries.cancelled_only_as_read`); nothing is delivered without consent.
- Lean: `Deliveries.stale_reading_cancels`.
- INV-25 says such a delivery "is cancelled within 30 seconds" of a withdrawal; no sentence says a delivery that
  never lacked consent is not cancelled. The sender loses the job, not credits. **For the owner:** accept it and say
  so in INV-25, or have the cancel leave rows accepted after the reading.
- **Decided by the owner, 2026-12-07: wording changed, no code change.** INV-25 now adds: "A claim or a sweep acts
  on what it read when it looked. A delivery accepted after the consent was put back (or the sender enabled again),
  but before that claim or sweep cancels, may be cancelled too. Its credits are given back as for any cancel."

### H-40 The clean-up of old records clears the `key` of a delivery in flight (P-38, to the letter)
P-38: "The expiry, an app's cancel, a consent cancel, **the clean-up of old records** and a restart of the
dispatcher never touch a `delivering` delivery." The fourth step of `DbQueue.forget` clears the `key` column of
every delivery accepted 24 hours ago or earlier, whatever its status; `DbQueue._accept` does the same for the rows
of the sender and key of a send that comes with a key that old.
1. A job is sent with a key and waits; it is claimed for an attempt shortly before 24 hours have passed since it
   was accepted, so it is `delivering`.
2. The sweep's clean-up runs once the 24 hours have passed: the row's `key` becomes empty while it is `delivering`.
- What is not touched: the status, the count of attempts, the lease, the payload and the result. That is what
  `Deliveries.p38_only_a_result_or_a_lease` proves; the model has no `key` column, so this place was read in the
  code and is not a run of the model.
- The key's 24 hours are over by then (P-35), so no call is answered differently. **For the owner:** reword P-38
  ("never change the status, the attempts, the lease or the payload of a `delivering` delivery"), or have the two
  statements pass over `delivering` rows.
- **Decided by the owner, 2026-12-07: wording changed, no code change.** P-38 now reads "only two things change its
  status, attempts, lease or payload", and "the clean-up of old records never change those of a `delivering`
  delivery. The clean-up may clear its `key`, once the key's 24 hours are over."

### H-41 The 45 seconds bound the time the attempt reads, not the moment of the post (P-34: two readings)
P-34: "no post begins later than 45 seconds after its delivery was claimed". The attempt reads the clock, refuses
when 45 seconds or more have passed since the claim, and then looks the name up (at most 3 seconds), opens the
connection and posts. Nothing bounds the time between the clock read and the first byte of the post: a thread that
stalls there posts later than 45 seconds after the claim, and later than the lease's 60 seconds.
1. A delivery is claimed at time t. The attempt reads consent, then the clock: t + 44. It may post.
2. The thread stalls (the machine is short of CPU, or the name lookup takes its 3 seconds).
3. The post begins at t + 46, or later.
- What holds: the time each posting attempt read is less than 45 seconds after the time its claim read
  (`Deliveries.p34_post`), under A3 (the processes' clocks agree: `mutant_clock_ahead` shows what happens when they
  do not).
- Lean: `Deliveries.stall_after_the_time_is_read`.
- If "begins" means the attempt's decision to post, the sentence holds as proved. If it means the request on the
  wire, it holds only while nothing stalls between the two. **For the owner:** say which.
- **Decided by the owner, 2026-12-07: wording changed, no code change.** It is the decision to post. P-34 now reads
  "doorman does not decide to post once 45 seconds have passed since its delivery was claimed. A process that stalls
  after deciding can send later."
