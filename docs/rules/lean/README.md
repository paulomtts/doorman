# Machine-checked proofs of the rules

Lean 4 proofs for the rules in [`../invariants.md`](../invariants.md). They are about a **model** of doorman written
from the code, not about the Python itself: read "What the model leaves out" and "Model to code" before relying on
a line of the table.

| File | What it models |
|---|---|
| `Interleaving.lean` | One app, any number of requests at once: disable, enable, secret renewal, a change, a log push, the clock, Keycloak issuing tokens. Every external call is a step; steps interleave freely |
| `Access.lean` | Any number of apps, people and items: members, roles, items, grants, the check, the definition update. Every external call is a step and a change may stop after any step |
| `Registration.lean` | The gate as two pure functions; registration tokens with any number of attempts at once; one failed registration, with the callback scope it makes and removes |
| `Lists.lean` | The calls with lists that change things (register, delete, grant, revoke, remove members, one person's roles with `member` among them), on one app with any number of requests at once: the checks before any change, one hold of the lock for each entry or for the whole list, the writes one by one, and the answer as `part_way` decides it. Then, as plain functions, a list against its single calls and a list sent again |
| `Names.lean` | Names and titles of all apps: issuing a token, registrations and updates at once, the comparison before and again under the shared lock, the undo |
| `MembersOnly.lean` | Keycloak's two sign-in flows of the realm file and the `require-app-member` step, with clients being made, enabled and deleted meanwhile |
| `Client.lean` | The Python client: the token check, `finish`, `user`, `end`, renewals of one session by several requests and processes on one store, the in-memory store, `require` and `can` with lists |
| `Credits.lean` | A balance as arithmetic (refill, `take`, `give`, `charge`, `create`); then any number of apps, balances, sends, publishes and deliveries at once, every transaction of the code one step: the charge of a send or a publish with its rows, the key, and what is given back when a job or a publication ends |
| `Deliveries.lean` | A delivery from the queue to its post, with any number of dispatchers at once: a claim round's reads, the claim, the attempt's own reads of the subscription, the sender and the receiver one at a time, "not made", the time, the post, the result, a run-out lease put back or failed, a cancel, the expiry; apps and subscriptions changing meanwhile, and an attempt stopping at any point |

Added 2026-12-05 with the rules approved that day (P-01 to P-33): the last four files, the list entries of
`Interleaving.lean` (step `cNext`), and in `Access.lean` the check for several permissions, the list of allowed items
and the give-back of a refused update.

Added 2026-12-06 with the rules approved that day (P-34 to P-38, and the rewordings for the queue and credits):
`Credits.lean`, `Deliveries.lean`, and in `Registration.lean` the callback scope (steps `scopeOk`, `scopeFail`,
`scopeHalf`, `scopeGone`, `unscopeOk`, `unscopeFail`).

Nothing is bounded: apps, people, items, tokens, requests and seconds are natural numbers, and every theorem is
proved for all reachable states by induction, not by enumeration. The only finite checks are the example runs.

## Checking them

Lean **4.36.0** (commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9`), core only: no Mathlib, no Lake, no other
package. Each file stands alone. From the repository root, with that `lean` on the `PATH`:

```sh
for f in Registration Access Interleaving Lists Names MembersOnly Client Credits Deliveries; do lean docs/rules/lean/$f.lean || echo "FAILED $f"; done
```

`lean FILE` writes nothing to disk, so no build output lands in the repository. It takes about three minutes in
all (13 s, 35 s, 98 s, 2 s, 8 s, 1 s, 2 s, 3 s and 3 s on the machine that wrote them). A passing run prints only the
`#print axioms` lines (32 + 51 + 40 + 59 + 32 + 21 + 48 + 54 + 38), each ending in a subset of
`[propext, Classical.choice, Quot.sound]` (Lean's own three) or "does not depend on any axioms"; no `sorryAx`, no
error, no warning. The files contain no `sorry`, `admit`, `native_decide` or `axiom`.

To get that version: `elan toolchain install leanprover/lean4:v4.36.0`, or unpack `lean-4.36.0-linux.tar.zst` from
<https://github.com/leanprover/lean4/releases/tag/v4.36.0> and run its `bin/lean`.

## What the model leaves out

- **Numbers and real time**: rate limits and their windows, token lifetimes (5 minutes, 24 hours), the 30-second
  answers about people, the 30-second wait for a lock and the queue of 10. Time is a counter of seconds that only
  grows; a registration token "expires" by a step that may happen at any moment.
- **Syntax**: parsing, definition and address rules, label handling, sizes of log batches, HTTP status codes and
  routing. The gate is modelled, not which route uses which gate.
- **Inside Keycloak, OpenFGA, Loki and Postgres.** Each is plain data plus the steps doorman takes on it. Token
  verification is "the claims, or none" (A1). OpenFGA's evaluation is the function `fgaAllows`, written from the
  model doorman generates. Loki is a count of sends.
- **Several doorman processes.** One process; what is per process (A4) is not modelled. (`Client.lean` does model
  several processes of an app on one session store: P-29 is proved there for any number of them.)
- **Liveness and fairness.** Nothing here says a request ever finishes.
- **What an app does with a token** (A9), but for `clients/python`, which `Client.lean` models: not its HTTP, its
  cookies' attributes, its key cache or what it logs.
- **Inside Keycloak's sign-in.** `MembersOnly.lean` assumes that Keycloak runs a flow as its processor is modelled
  there (the file states it), that the client policy binds `app-browser`, and that a disabled or unknown client signs
  nobody in. The Java step is transcribed by hand, and so is the realm file (its shape is pinned by
  `clients/python/tests/test_members_only.py`).
- **Lists:** the number 100, duplicates (dropped before anything else), invitations in a list (each address runs the
  single invitation of `Access.lean`), and waiting times.
- **The queue and credits.** The two files do not share a state: `Credits.lean` has the money and lets a delivery's
  status move in every way the queue allows, with no dispatcher; `Deliveries.lean` has the dispatcher and no money.
  Left out of both: the consent check made when a send or a subscription is called and which copies a publish makes
  (a delivery enters `Deliveries.lean` with no check at all, so nothing proved there rests on it); doorman's own log
  lines and the table of lines kept; callback tokens; the caps (1,000 and 10,000 waiting, 4 in flight, 100
  receivers and 5 seconds a round), which `Credits.lean` has as a switch a send may find set at any time; the
  retry waits, `due_at` and `expires_at` (a step may be taken at any time, which is more than the code allows);
  the `key` column of a delivery in `Deliveries.lean` (so H-40 was read in the code); the 24 hours of a key and the
  30 days of a record (steps that may happen at any time); the seconds a 402 names; the calendar's boundaries (any
  function); what is posted. In `Credits.lean` a transaction is one step: what it reads between its statements
  while others commit is not modelled, which rests on the row locks and advisory locks the code takes (A6). The
  amounts a refund gives back are proved bounded and given once, not proved equal to what was spent in general:
  the runs show the amounts.

How the assumptions and exclusions of `invariants.md` appear:

| | In the model |
|---|---|
| A1 | Tokens exist only through the step `issue`; the gate receives verified claims |
| A2 | `issue` needs the Keycloak client on, and stamps the token with the secret current then |
| A3 | One clock, `now`, which `tick` only moves forward; Keycloak stamps tokens with it. In `Deliveries.lean` it is the switch `clocks`: with it off a claim, a put-back and an attempt each read any time (`mutant_clock_ahead`: a put-back before the lease's end, and two posts within one lease) |
| A4 | Not modelled (one process) |
| A5 | No hand edit, except the step `hand` in `Access.lean` (role mappings set by hand in Keycloak), which the rules that claim to survive hand edits are proved against |
| A6 | Each SQL statement is one step; the lock is "at most one holder" (`mutual_exclusion`). In `Credits.lean` a whole transaction is one step, and in `Deliveries.lean` each statement that changes a delivery tests and writes in one step |
| A7 | A failing call is either no step at all, or the step followed by the request stopping (`abort`, `kcLost`) |
| A8 | Not assumed: a request may stop for good after any step (`abort` in `Interleaving` and `Access`, `die` in `Registration`). The theorems that need a request to run to its end are those of INV-06, which names A8 |
| A9 | The client's side is `Client.verify_ok`, `verify_non_member`. What a receiver does with a post (added 2026-12-06) is not modelled |
| A10 | The flows and the step are what `MembersOnly.lean` models; that Keycloak is set up so is assumed. The `doorman-callbacks` client and who may ask for a callback scope (added 2026-12-06) are not modelled |
| A11 | Not modelled |
| X1 | Shown reachable: `x1_change_holding_lock` (the change finishes), `x1_disable_503_while_change_writes`, `x1_renewal_503_while_change_writes` (a 503 for want of the lock while it still writes). "No other change gets in": `inv10_disable_written`, `inv10_renewal_written` |
| X9 | Shown reachable: `x9_push_in_flight`; it is the second branch of `inv11` |
| X11 | Its three cases are reached: `x11_disable_without_lock` (EN-2), `x11_disable_keycloak_fails` (EN-3), `x11_losing_enable_leaves_client_on` (EN-13). "doorman refuses those tokens": `refused_while_disabled` |
| X2 | Closed by P-20 (`MembersOnly.p20_browser`); what is left is `x2_left_old_realm` |
| X3 | `Client.x3_renewal_after_removal` |
| X4 to X8, X10 | Not modelled |
| X12 | Shown reachable: `Client.p29_refused_renewal_deletes_tokens_just_stored` |

## Model to code

Each file's header lists the functions it was written from. The main correspondences:

| Model | Code |
|---|---|
| `Interleaving.next`, steps `dLock dKc dMark` | `apps/application/services/operations_service.py` · `set_enabled(False)`; `apps/adapters/db_app_repo.py` · `disable` |
| steps `eLock eLoad eKc eCut eCas eOff` | `operations_service.py` · `set_enabled(True)`; `db_app_repo.py` · `enable` (the count of disables), `set_cut_off` |
| steps `rCut1 rLock rKc rCut2` | `operations_service.py` · `renew_secret`, `_cut_off` |
| `raise`, `newer` | `db_app_repo.py` · `set_cut_off`; `app/kernel/logic/cut_off.py` · `issued_after_cut_off` |
| gate step of a change or a push, `current` | `apps/application/services/gate_service.py` · `authenticate`; `apps/domain/app.py` · `admit` |
| steps `cLock cCheck cWrite` ("a change") | every method under `locks.hold` in `access/application/services/{grants,membership}_service.py` and `registration_service.py` · `update`, `_apply`; the test is `access/application/logic/catalogs.py` · `open_to` and `app.py` · `require_current` |
| steps `pCheck pSend` | `logs/application/services/intake_service.py` · `push`; `logs/domain/sender.py` · `require_current` |
| the lock | `app/platform/sql/locks.py` · `DbLocks.hold` |
| `Access.check`, `fgaAllows` | `grants_service.py` · `allows`; `access/domain/person.py` · `may_act`; `apps/adapters/openfga_permission_model.py` · `_item`, `_via` |
| grant, revoke, delete an item | `grants_service.py` · `grant`, `revoke`, `delete_resource`; `access/adapters/openfga_relations.py` |
| add and remove roles, invite | `membership_service.py` · `add_roles`, `remove_roles`, `_drop_grants`, `invite`, `_send_setup`; `access/adapters/keycloak_directory.py` |
| update, `stillInUse` | `registration_service.py` · `_apply`; `apps/application/logic/removals.py` · `still_in_use`, `removed_roles`; `apps/adapters/keycloak_identity.py` · `update`, `held_roles` |
| `Registration.authenticate`, `authenticateOperator` | `gate_service.py` · `authenticate`, `authenticate_operator` |
| `Registration.next` | `registration_service.py` · `issue_token`, `register`, `_create`, `_undo`; `apps/adapters/db_token_repo.py` · `claim`, `release`; `keycloak_identity.py` · `create`, `delete` |
| `Registration` steps `scopeOk scopeFail scopeHalf scopeGone unscopeOk unscopeFail`, the field `scope` | `registration_service.py` · `_create`, `_undo`; `keycloak_identity.py` · `add_callback_scope` (a leftover scope is deleted and made again), `remove_callback_scope` |
| `Interleaving` step `cNext` | `grants_service.py` · `register_each` (`_turn`), `grant_each`; `membership_service.py` · `invite_each`, `remove_each`: the next entry's hold, on the same token |
| `Access.checkEach`, `checkPerm` | `grants_service.py` · `allows_each`; `openfga_relations.py` · `allowed_actions` |
| `Access.listAllowed`, `candidates`, `found`, `sortIds`, `granting` | `grants_service.py` · `allowed`; `access/domain/page.py` · `wanted`, `cut`; `db_records.py` · `items`, `granted_items`; `catalog.py` · `roles_granting`; `openfga_relations.py` · `allowed_among` |
| `Access` steps `updSaveFail updBackDrop updBackDone` | `registration_service.py` · `_apply` (the except branch); `keycloak_identity.py` · `update` |
| `Lists.next`: `pre`, `preFail` | `grants_service.py` · `register_each`, `grant_each` (the checks before any lock), `_registrable`, `_registered`, `_member`; `changes.py` · `bounded` |
| `Lists` steps `turn recheckFail write fail endTurn lockFail`, `turnCheck`, `writes` | `grants_service.py` · `_turn`, `register_each`, `delete_each`, `grant_each`, `revoke_each`, `_write`; `membership_service.py` · `remove_each`, `remove_roles` (with `member`: the forms `removeEach` and, for `remove_roles_each`, `removeOne`), `_drop_grants`; `db_records.py` · `add_resource`, `add_grant`, `remove_grant`, `remove_resources` (one transaction); `openfga_relations.py` · `write`, `delete` |
| `Lists.partWay`, `failOutcome`, `lockOutcome`, `Outcome` | `access/application/logic/changes.py` · `part_way` (`partWay`: without `writing`, around the reads of a hold; `failOutcome`: with `writing=True`, around its writes); `access/application/controller.py` · `_each`, `_partly`, `remove_roles_each`; `web/responses.py` · `refuse` |
| `Lists.runEach`, `runSingles`, `singlesOf` | the same writes with nothing else going on, against `grant`, `revoke`, `register`, `delete_resource`, `remove_roles` one at a time |
| `Names.next`, `issue` | `registration_service.py` · `issue_token` |
| `Names` steps `claim rCmpOk rCmpNo rGetFree rGetTaken rKc rKcNo rKcLost rLock rCmpOk2 rCmpNo2 rSave rFail rUndoOk rUndoFail rRelease rReleaseFail` | `registration_service.py` · `register`, `_require_own_name_and_title`, `_create`, `_undo`; `db_token_repo.py` · `claim`, `release`; `keycloak_identity.py` · `create`, `delete` |
| `Names` steps `uStart uKc uKcFail uSavePlain uLock uCmpOk2 uCmpNo2 uSave uFail uBackOk uBackFail` | `registration_service.py` · `_apply` (title part), `_save_titled`; `keycloak_identity.py` · `update` |
| `Names.titleOk`, `nameOk`, `apps`, the shared lock | `apps/domain/published.py` · `Definition.require_own_title`, `require_own_name`, `title_holder`; `db_app_repo.py` · `names_and_titles`, `save`; `platform/sql/locks.py` · `DbLocks.hold(NAMES_AND_TITLES)` |
| `MembersOnly.authenticate`, `admitted`, `setting`, `action` | `deploy/keycloak/require-app-member/src/doorman/RequireAppMember.java` |
| `MembersOnly.appBrowser`, `appReset`, `browserFlow` | `deploy/keycloak/doorman-realm.json` |
| `MembersOnly.kNext` | `keycloak_identity.py` · `create`, `delete`, `set_enabled`, `update` |
| `Client.verify`, `user`, `finish`, `signOut`, `Client.next` (steps `rStart` … `rSet`, `eStart` … `eLogout`) | `clients/python/src/doorman_client/client.py` · `verify`; `sessions.py` · `finish`, `user`, `_renew`, `_keep` (the write-back is the store's `replace`: the one step `rCheckKept`, or `rCheckGone` when it finds nothing), `_one_at_a_time`, `end` (`signOutTo`: which address) |
| `Client.memSet`; `asked`, `askOne`, `askMany`, `truth`, `canMany`, `requireMany` | `stores.py` · `MemoryStore.set`; `items.py`, `client.py` · `can`, `require` |
| `Credits.refilled`, `steady`, `resettled` | `app/kernel/logic/refill.py` · `refilled`, `_steady`, `resettled` |
| `Credits.takeRow`, `giveRow`, `chargeRow`, `createRow`, `takeAll`; steps `take give charge create delete pace` | `app/platform/sql/balances.py` · `take`, `give`, `charge`, `_locked`, `_refilled`, `_write`; `credits/adapters/db_balances.py` · `create`, `move`, `delete`; `relay/adapters/db_queue.py` · `DbClaiming._take_one`, `paced` |
| `Credits` steps `send`, `publish` (with where the transaction stops), `clearKey` | `db_queue.py` · `accept`, `_accept`, `publish`, `_publish`, `_charged`, `_answered`, `_published`, `_full`; `relay/domain/delivery.py` · `check_spend`; `clearKey` is `db_queue.py` · `forget` (its two steps that clear a `key`), `_accept`, `_publish` (each clears the old key it meets). The model keeps one set of keys for an app; the code keeps a send's keys (`deliveries.key`) and a publish's (`publications.key`) apart |
| `Credits` steps `claim back delivered final settle refundPubs forgetCopies` | `db_queue.py` · `finish`, `_finish`, `_made_final`, `_change`, `_refund`, `_owed`, `_give_back`, `_added`, `cancel`, `expire`, `cancel_route`, `refund_publications`, `forget`; `DbClaiming` · `take`, `put_back`, `cancel` |
| `Deliveries.takes`, `endpointOf`, `addressOf`, `allowed` | `relay/domain/peer.py` · `Peer.takes`, `lets_hear`, `address`; `relay/domain/delivery.py` · `DeliveryRules.endpoint`; `dispatch_service.py` · `_allowed`, `_addressed`, `_endpoint` |
| `Deliveries` steps `rRead rSub rTake rCancel putBack` | `relay/application/services/dispatch_service.py` · `claim`, `_visit`, `_claim_for`, `_peer`; `db_queue.py` · `DbClaiming.take`, `cancel`, `put_back`; the sweep's `cancel_route` is `rCancel` |
| `Deliveries` steps `aSub aSender aReceiver aRelease aTime aPost aFinish aDie` | `dispatch_service.py` · `deliver`, `_allowed`; `relay/application/controller.py` · `deliver`; `db_queue.py` · `release`, `finish`, `_finish`, `_final`; `delivery.py` · `after_failure`, `MOST_ATTEMPTS`, `LEASE`, `LEASE_LEFT` |
| `Deliveries` steps `accept cancel expire setApp setSub` | `db_queue.py` · `accept`, `publish` (the row only, with no check), `cancel`, `expire`; an update, a disable, an enable or a removal of an app, a subscription made or removed |

## Coverage of INV-01 to INV-37

**Proved**: the theorem says what the rule says, under the assumptions and exclusions the rule itself names, within
what the model holds; a remainder, where there is one, is stated in the row. **Part**: only the named part is
modelled. **No**: not modelled.

| Rule | Status | Theorems, and what is missing |
|---|---|---|
| INV-01 | Proved, at the gate | `Registration.inv01`. Signature, audience and expiry are inside "the token verified" (A1). In flight: INV-10, INV-11 |
| INV-02 | Part | `inv02` (app gate: a subject that is not the app's service account), `inv03_other_client` (operator gate). That every route passes one of the two gates is not modelled |
| INV-03 | Part | `inv03`, `inv03_other_client`. Which routes use the operator gate is not modelled |
| INV-04 | Part | `inv04`: without a verified token neither gate admits. "Nothing changes" and the list of open routes are not modelled |
| INV-05 | Proved, one point weaker | `inv05`, `inv05_claim`, `inv05_other_name`, `regs_counts`; holds with attempts dying (`reach_died`). The sentence added 2026-12-05: `inv05_issue`, `Names.p14_issue` (the guard of the modelled `issue_token`), with the runs under P-14. "Within 24 hours": proved for the claim, which must come before expiry; the app row is written a few calls later. "Only its digest is stored": not modelled |
| INV-06 | Proved, under the rule's own needs, as reworded 2026-12-07 (H-37) | `inv06` (RG-3 to RG-7 and the callback scope that cannot be made, in each of its three ways, with the clean-up and the release working, nothing else going on: the app rows, the Keycloak clients and the token are as they were before the attempt, which covers RG-3 and RG-4, where the app or client holding the name stays; no other name's scope changes; the scope of the name is as it was or gone), `inv06_scope` (as it was, when no scope of the name was left over before), `inv06_scope_removed`, and with other requests going on `inv06_token` (the token unused again), `inv06_name` (the client it made deleted, no app stored), `inv06_gate`. The cases the rule sets apart are reached: `rg8_orphan_client`, `lost_create_answer_keeps_name`, `failed_release_keeps_token`, and the one added 2026-12-06, `scope_left_when_it_cannot_be_removed`, `leftover_scope_is_made_again`. The case the wording of 2026-12-07 names: `leftover_scope_removed_by_a_failed_registration` (a scope left over before is gone after). "Not usable by an app" is not modelled |
| INV-07 | Proved, by construction | `Access.own_state_only`, with `Registration.inv01` (the app is the token's client); balances (reworded 2026-12-06): `Credits.p35_send`, `p35_publish`, `p37_charge_own`. Routes, bodies, the two places a request may name another app, and the 422 are not modelled |
| INV-08 | Part | `frame`, `inv08_checks`, `inv08_lists`: definition, roles, items, grants, check answers and lists of allowed items. Reworded 2026-12-06: balances are `Credits.p35_send`, `p35_publish`, `p37_charge_own`; "posts only where B consented" is `Deliveries.p34_post`, `allowed_facts`. Reads of deliveries and subscriptions, the one 404, the caps, pace credits, logs and rate-limit counts are not modelled. The one space of names and titles ("Not covered, by design") is reached: `Names.one_space_for_names_and_titles`, `a_title_blocks_a_name_until_changed`; who learns of it: `claim_reads_no_app`, `nothing_before_the_claim`, `a_token_holder_learns_a_title_is_held` |
| INV-09 | Proved | `Interleaving.inv09`, `enable_stamp`, `refused_while_disabled` |
| INV-10 | Proved; the queue's points in part | `inv10_returned` (any return after holding the lock, 200 or 503, Postgres failures included), `inv10_disable_returned`, `inv10_renewal`, `inv10_enable`; after a 503 for want of the lock: `inv10_lock_free`, `inv10_disable_written`, `inv10_renewal_written`. "For the queue and credits" (2026-12-06): points 5 and 6 for a delivery already claimed are `Deliveries.p34_post`, `p34_refused_never_posts`, `p38_not_made`, `cancelled_only_as_read`, `run_disabled_sender`, `run_disabled_receiver_waits`; point 7's refund asks nothing of the sender (`Credits.p36_same_transaction`). Points 1 to 4 (a call admitted before a disable still charges or queues) and the 30 seconds are not modelled. A round that cancels on what it read earlier (H-39, said in INV-25 since 2026-12-07): `Deliveries.stale_reading_cancels` |
| INV-11 | Proved for the app's pushes, X9 apart | `inv11`, `dbVer_tracks`. doorman's own lines (reworded 2026-12-06) are not modelled |
| INV-12 | Proved | `inv12_returned`, `inv12_time` (A1 to A3): a renewal that reached its final cut-off, which is every 200 and the 503 of RS-3, refuses every token issued at or before the second it read for that cut-off; `inv12`: when Keycloak renewed, no token on an older secret is admitted. The last sentence is reached: `rs3_old_secret_still_works` (Keycloak did not renew; a later token on the old secret is admitted). Why the rule counts from that second: `late_cut_off_write_admits_new_second`. RS-2 is reached: `rs2_renewal_without_lock_admits_token` |
| INV-13 | Proved | `inv13`, `inv13_old_tokens`; the last sentence is reached: `reenable_admits_token_issued_after_cut_off` |
| INV-14 | Proved | `inv14`, `cut_mono_step`, `change_keeps_row` |
| INV-15 | Proved | `Access.inv15`; several permissions: `inv15_each`; a listed item: `inv15_list`; with OpenFGA evaluating as `fgaAllows` (the rule's own "needs") |
| INV-16 | Part | `Access.inv16`, `inv16_each`, `inv16_list` (the checks, Keycloak or OpenFGA down), `Registration.inv16_gate` (signing keys); the client: `Client.p33_can_failure`. Postgres down and other routes are not modelled |
| INV-17 | Proved | `inv17`, `inv32_each`, `inv32_list` (checks and lists); Keycloak: `MembersOnly.p20_browser`, `p20_reset` (under that file's assumption, and less the set-password link); the client: `Client.verify_non_member`, `p27_finish`, `p27_user` |
| INV-18 | Proved | `inv18`: at the moment the grant is written to OpenFGA; in a list, or for the owner named when registering: `Lists.inv18` |
| INV-19 | Proved, less the 30 seconds | `inv19`, `inv19_order`; in a list of people: `Lists.inv19_order` (never a non-member with grants, in every reachable state), `inv19_result`, `removal_roles_last`, `roles_kept` (each person still a member or wholly removed). "Within 30 seconds through any other process" is not modelled |
| INV-20 | Proved | `inv20`: in every reachable state, so after any failure or death; with lists: `Lists.inv20` |
| INV-21 | Proved | `inv21` |
| INV-22 | Proved | `inv22` (a hand edit apart, A5) |
| INV-23 | Proved | `inv23` (success); `inv23_mail_fails`, `inv23_member_stays` (IN-10); `inv23_fails_before_add` (IN-9, old roles gone); `inv23_enters_early`, `inv23_fails_early` (IN-6, IN-9, old roles not yet removed), reached in `failed_invitation_keeps_old_role`; the exclusion IN-11 is reached in `in11_member_without_mail` |
| INV-24 | Proved, less the listing | `inv24`, `inv24_check`. "Not listed" is not modelled |
| INV-25 | Proved, less the 30 seconds | `inv25`, `inv25_drop`. The only role mappings an update removes are of roles the old definition did not declare (made by hand). Consent (reworded 2026-12-06): `Deliveries.cancelled_only_as_read`, `p34_post`, `p38_not_made`, `run_withheld_then_cancelled`, `run_withheld_same_number`, `run_address_changed`; the give-back: `Credits.p36_same_transaction`. "Within 30 seconds" and the 422 are not modelled. The sentences added 2026-12-07 (H-39: a claim or a sweep acts on what it read, and may cancel a delivery accepted after the consent was put back): `stale_reading_cancels`, `cancelled_only_as_read` |
| INV-26 | No | Real time and the per-process answers |
| INV-27 | No | Address syntax |
| INV-28 | Part, under its own "needs" | `Registration.inv28`, `inv28_issue`: one app row per name, never a reserved name, given that Keycloak refuses a second client of the same ID (`mutant_kc_not_unique`). "A name never changes" (`require_same_name`) and the list of reserved words are not modelled. The title half: `Names.p17`, `p17_not_reserved`; "Sign-in by doorman" (P-19) is not modelled |
| INV-29 | No | Keycloak client settings |
| INV-30 | Proved, by construction | `Access.inv30`: no step changes or removes an account. That the adapter makes no other account call was read in the code, not proved |
| INV-31 | Proved, less the address | `inv31`, under the rule's own need that the account does not change between the read and the mail (the model has no step that changes an account). "The account's own address" is not modelled |
| INV-32 | Part | `inv32_check`, `inv32_each`, `inv32_list` (same answer), `inv32_steps` (add role, remove role, grant, revoke start or are refused the same way with any accounts). The list forms that change things are not modelled with accounts. That the refusals look the same on the wire is not modelled. The sentence on the queue (2026-12-06) is the absence of a call: not modelled |
| INV-33 | No | Limits. A full queue takes and queues nothing: `Credits.p35_refused_send` (the cap itself is a switch) |
| INV-34 | No | Limits |
| INV-35 | No | Labels |
| INV-36 | No | Sizes and places. One call per batch is how the push is modelled, not a theorem |
| INV-37 | No, but for one sentence | What is logged and returned. "A payload is stored only while its delivery is not final" (2026-12-06): `Deliveries.p38_count` |

Count, against the wording of 2026-12-04 (INV-06, 10, 12, 13, 23, 31, X1 and X11 reworded, and INV-06 and INV-12
again after the notes of the first count): 22 proved (with a stated remainder: INV-01, 05, 07, 11, 17, 19, 24, 30, 31), 7 in part (INV-02, 03, 04, 08, 16, 28, 32), 8 not modelled
(INV-26, 27, 29, 33 to 37). None is left "weaker than the wording". After the rewordings of 2026-12-05: INV-17 is
proved for all three places it names (Keycloak's under an assumption); INV-27, 29, 33 and 34 are still not modelled,
their new sentences included. After the rewordings of 2026-12-06 the count is the same; what each of INV-06, 07, 08,
10, 11, 25, 32, 33 and 37 gained is in its row. After the rewordings of 2026-12-07 (INV-06 and INV-25: H-37, H-39)
the count is the same, and no case of INV-06 is left that is not as worded.

## Coverage of P-01 to P-33

| Rule | Status | Theorems, and what is missing |
|---|---|---|
| P-01 | Proved | `Lists.p01_nothing_changed` (a call refused at its checks, or at its first hold, has written nothing); what the checks are: `pre_register`, `pre_register_owner`, `pre_grant`, `turn_grant`, `turn_delete`, `turn_revoke`. Addresses and invitations are not modelled |
| P-02 | Proved, for five forms | `p02_register`, `p02_grant`, `p02_remove` (exactly the single calls' writes), `p02_revoke`, `p02_delete` (the same stores, read as sets); every entry keeps `inv18`, `inv19_order`, `inv20`. Invitations and role lists are not modelled as lists |
| P-03 | Proved | `p03_no_entry_no_lock`, `p03_empty_has_no_entry` (every list form with nothing in it has no entry), `p03_empty_still_refused`, `empty_grant_takes_no_lock`, `empty_delete_takes_no_lock`, `empty_revoke_takes_no_lock`, `empty_delete_refused_when_disabled`. The number 100 and duplicates are not modelled |
| P-04 | Proved, for the forms modelled | `p01_nothing_changed` (every answer but "done" and "may have been made", the 500 included, was given with nothing written), `p04_done` (an answer "done" means every entry was done), `p04_in_hold` (a failure from a hold's first write on is answered "may have been made", 503), `p04_refused_at_turn`, `reach_stopped_by_disable`, `reach_first_entry_refused`, `first_entry_failure_says_may_have_been_made`, `list_delete_failure_says_may_have_been_made`, `remove_one_failure_says_may_have_been_made`. "Errs on the safe side": `h8_may_have_been_made_when_nothing_was`, `first_write_fails_and_may_have_been_made_is_said`. Invitations are not modelled; nor are adding roles, or removing roles without `member`, in a list (one hold, one write: H-14, closed in the code, tests only) |
| P-05 | Proved, for five forms | `p05_register` (with `resend_not_taken`: the owner's checks pass again), `p05_grant`, `p05_revoke`, `p05_delete`, `p05_remove` (with `left_write`): from what a stop left, with nothing else in between, the same list ends where it would have ended succeeding once, the stores read as sets. Invitations are not modelled |
| P-06 | Proved | `Lists.p06_write_under_lock`, `p06_hold_reads_again`; with INV-10 for a call of several holds: `Interleaving.inv10_returned` and the rest, over the step `cNext`; `reach_list_stopped_by_renewal`, `reach_list_stopped_by_disable` |
| P-07 | Part | Not a safety rule. Reached: `reach_change_between_entries`; the exception (H-4): `list_delete_holds_the_lock_throughout` |
| P-08 | No | Limits |
| P-09 | Proved | `p09` (whenever an owner's grant is written, nobody else holds a role on the item), `reach_item_taken_at_its_turn`, `reach_registered_with_owner` |
| P-10 | Proved | `p10`, `p10_failure`, `Lists.inv20` |
| P-11 | Proved | `Access.p11_answers`, `p11_refused`, `inv15_each`, `inv16_each`, `inv32_each`. "Refused" and "failed" are one answer in the model; "counts as one check" is a limit |
| P-12 | Proved, one page at a time | `p12_listed`, `p12_complete` (needs INV-20, as the rule says), `p12_page`, `inv15_list`, `inv32_list`, `inv16_list`, `inv24_list`, `inv08_lists`. Reads across several pages and the syntax of `after` are not modelled |
| P-13 | Part | `Names.only_a_save_writes` (a failed update is not read back, for the title); the gate is `Registration.inv01`. The rest is not modelled |
| P-14 | Proved | `Names.p14_issue`, `Registration.inv05_issue` (the guard of the modelled `issue_token`), and the runs `p14_no_token_for_a_name_or_title_held`, `p14_title_set_after_the_token`, `refused_first_leaves_token`, `registration_loses_under_the_lock` |
| P-15, P-16 | No | Sizes, syntax, a template |
| P-17 | Proved, less the folding | `Names.p17` (every reachable state, any requests at once, any failure or death), `p17_one_title`, `p17_not_reserved`, `p17_saved_under_the_lock`, `p17_registered_under_the_lock`, `mutual_exclusion`, `nothing_slow_under_the_lock`, `refused_update_is_undone`, `refused_registration_is_undone`, `untitled_update_takes_no_lock`. "Not covered" is reached: `keycloak_shows_a_title_to_be_refused`, `failed_undo_keeps_the_title_in_keycloak`, `orphan_client_shows_a_held_title`. Case, spaces, width and the reserved words are two abstract predicates. The app's own lock around an update is not in this file, so it proves more runs than the code has |
| P-18, P-19 | No | Keycloak attributes; what a page shows |
| P-20 | Part | `MembersOnly.p20_browser` (fresh sign-in, single sign-on, `prompt=none`), `p20_reset`, `ends_with_member`, under the file's assumption about Keycloak. The set-password link runs no flow of the realm file: not modelled, no test (H-7) |
| P-21 | Proved, under the same assumption | `p21_never_open`, `p21_members_only_at_every_moment`, `p21_fails_closed`, `p21_browser_refuses_client_without_role`, `reset_lets_other_clients_through`. "If the step is missing the flow cannot run" is Keycloak's |
| P-22 | Part | `p22_never_a_failure`, `p22_refused_by_cookie`, `p22_refused_after_password`, `p22_posting_again`. The page, and that a challenge does not count towards lock-out, are not modelled |
| P-23, P-24, P-25 | No | Client settings; a script; cookie attributes |
| P-26 | Part | `Client.p26`, `p26_no_cookie`, `finish_session`. The ten minutes (the cookie's `Max-Age`) and the redirect address's text are not modelled |
| P-27 | Proved | `p27_finish`, `p27_user`, `verify_ok`, `verify_non_member`, `x3_renewal_after_removal`. The five minutes are Keycloak's |
| P-28 | Proved | `p28`, `p28_origin`, `p28_safe` |
| P-29 | Proved | For any number of processes and event loops on one store: `p29_never_comes_back` (once ended, by `end` or a refused renewal, the store never holds the session again), `p29_write_back_is_one_step`, `end_in_another_process_stays_ended`; `p29_one_at_a_time` (in each loop), `p29_refused_ends`, `p29_failure_keeps`, `p29_refused_leaves_newer`, `p29_reread`, `p29_reread_gone`. It rests on the store's `replace` being one step. The known limit X12 is reached: `p29_refused_renewal_deletes_tokens_just_stored`. "No longer than Keycloak would renew it" and `MemoryStore.replace` itself are not modelled |
| P-30 | Proved | `p30` (always an address and the clearing cookie, whether or not the issuer is known or Keycloak answers), `p30_forgets`, `p30_address`, `p30_issuer_unknown_and_keycloak_down` |
| P-31 | No | What is written to errors and logs |
| P-32 | Proved, less the cookie cap | `p32`, `p32_expired_first`, `memSet_has` |
| P-33 | Proved | `p33_require`, `p33_empty`, `p33_verify_first`, `p33_truth`, `p33_can`, `p33_can_failure` |

Count: 19 proved (P-01 to 06, 09 to 12, 14, 17, 21, 27 to 30, 32, 33), 5 in part (P-07, 13, 20, 22, 26), 9 not modelled (P-08, 15, 16, 18, 19, 23, 24, 25, 31).
Four of the 19 (P-03, 04, 29, 30) were first proved only for what the code then did; the code was changed on
2026-12-05 and the runs that showed it short are now mutants.

## Coverage of P-34 to P-38

| Rule | Status | Theorems, and what is missing |
|---|---|---|
| P-34 | Proved for the post and the cancel, as reworded 2026-12-07 (H-38, H-41) | `Deliveries.p34_post`: every post was made by an attempt whose own readings (the subscription for a copy, the sender, the receiver) allowed it, to the URL the attempt carries, with the time it read less than 45 seconds after its claim's. That those readings are made after the claim and are of the database: `p34_claim` (an attempt begins with none) with `p34_reads` (each read is of the database at its own step). `allowed_facts`: what "allowed" is (both apps there and enabled, the receiver declares the job and the endpoint and names the sender; or the publisher declares the event and lists the subscriber, and the subscription is there with the endpoint). `reading_facts` (a round's reading is what the round's cache holds), `p34_refused_never_posts`, `cancelled_only_as_read`; runs `run_delivered`, `run_event_delivered`, `run_withheld`, `run_withheld_then_cancelled`, `run_withheld_same_number`, `run_address_changed`, `run_disabled_receiver_waits`, `run_disabled_sender`. The cases the wording of 2026-12-07 names: `reads_not_one_moment` (H-38: a change undone before its own read does not stop the post), `stall_after_the_time_is_read` (H-41: the 45 seconds are of the decision to post), and, in INV-25, `stale_reading_cancels` (H-39). Not modelled: the check when the call is made, which copies a publish makes, a skip and its lines, a round's bounds |
| P-35 | Proved | `Credits.p35_send` (whatever stops the send and whatever it answers: its rows and its takes are both there or neither; a refused send changes nothing), `p35_refused_send`, `p35_key_again` (a key seen again takes and queues nothing; the model keeps one set of keys for an app, where the code keeps a send's and a publish's apart), `p35_publish`, `p35_publish_no_copy`, `takeAll_exact`, `takeAll_others`; runs `run_paid_send`, `run_three_targets`, `run_short`, `run_missing_balance`, `run_key_again`, `run_no_key_twice`, `run_stop_after_take`, `run_publish_no_copy`. Not modelled: the other refusals, the 402's seconds, a key's 24 hours as time |
| P-36 | Proved, less the sum | `p36_at_most_once`, `p36_job` (given back exactly when it is a job that spent something and is failed, expired or cancelled: in every reachable state), `p36_same_transaction`, `p36_publish` (a publication that was given back has every copy failed, expired or cancelled), `p36_by_name`, `give_bounds`, `give_at_capacity`, `p37_never_above`; runs `run_refund`, `run_failed_and_delivered`, `run_refund_lost`, `run_refund_dropped`, `run_refund_to_new_balance`, `run_publish_one_copy_final`, `run_publish_refund`, `run_publish_delivered`, `run_publish_never_refunded`, `run_pace`. That the amounts given back are those spent is shown by the runs, not proved in general. The 30 seconds and 30 days are not modelled |
| P-37 | Proved | `p37_never_above` (every balance of every reachable state is at most its capacity), `p37_below_zero_only_by_charge` (after any step but a `charge`, a balance below zero was already there, no higher), `take_bounds`, `take_refused_in_debt`, `give_bounds`, `refilled_le`, `reset_fills`, `charge_amount`, `create_same`, `create_differs`, `create_keeps_debt`, `p37_charge_own`; runs `run_charge_below_zero`, `run_debt`, `run_reset`, `run_create_again`, `run_create_keeps_debt`. Rests on a change being one step (the row lock, A6). The order of locks and the calendar are not modelled |
| P-38 | Proved, as reworded 2026-12-07 (H-40) | For any number of dispatchers. `Deliveries.p38_only_a_result_or_a_lease`: whatever step is taken, a `delivering` row stays as it was, or the step is the result or the "not made" of the claim that took it under that number, or a put-back at or after its lease's end. `p38_never_a_seventh` (at most one post under each number, and only under 1 to 6), `p38_count` (the count never passes six, and is at most five on a `pending` row; a final row has no payload and a row not final has one), `p38_not_made` ("not made" leaves the count one lower and is written once), `p38_late_result` (a result after another claim changes nothing), `p38_put_back`; runs `run_six_then_failed`, `run_lost_lease`, `run_sixth_lost`, `run_late_result`, `run_result_after_the_lease`, `run_too_late_to_post`, `run_in_flight_is_left`, `run_not_made_lost`. The rule now speaks of the status, attempts, lease and payload, which is what the theorem is about; that the clean-up clears a `delivering` row's `key` (H-40) was read in the code, the model has no `key`. `due_at`, the waits and "Not promised" are not modelled |

Count: 5 proved (P-34 for the post and the cancel only, P-36 with a stated remainder). Before the rewordings of 2026-12-07, P-34 and P-38 each had a
sentence that did not hold to the letter.
In all, for P-01 to P-38: 24 proved, 5 in part, 9 not modelled.

## The proofs are not empty

**Reached states.** Each group of theorems has runs of the real model, checked by evaluation (`by decide`), that
reach the states it speaks of: `reach_disabled`, `reach_reenabled`, `reach_change_after_renewal`,
`reach_change_after_reenable`, `reach_change_after_disable_503`, `reach_push`, `lock_excludes` (Interleaving); `reach_allowed`, `reach_removed`,
`reach_reinvited`, `reach_updated`, `reach_two_apps` (Access); `gate_admits`, `reach_registered`,
`reach_failed_then_registered`, `clean_failures_happen`, `name_taken_happens`, `name_held_by_keycloak_happens`,
`reach_two_at_once`, `reach_died` (Registration); `reach_list_stopped_by_renewal`, `reach_list_stopped_by_disable`
(Interleaving); `reach_listed`, `reach_pages`, `reach_update_given_back` (Access); `reach_registered_with_owner`,
`reach_stopped_by_disable`, `reach_first_entry_refused`, `reach_item_taken_at_its_turn`,
`reach_change_between_entries`, `empty_grant_takes_no_lock`, `empty_delete_takes_no_lock`,
`empty_revoke_takes_no_lock`, `remove_one_lock_not_had_is_plain`, `real_member_recheck_stops_it` (Lists);
`reach_registered`, `reach_updated`, `two_updates_at_once`, `lock_excludes`, `registration_loses_under_the_lock`
(Names); `reach_member_signs_in`, `reach_registered`, `reach_stranger_refused`, `reach_orphan` (MembersOnly);
`reach_renewed`, `reach_signed_out`, `reach_refused_ends`, `reach_refused_uses_newer`,
`end_waits_for_a_renewal_in_its_loop`, `end_in_another_process_stays_ended` (Client); `scope_left_when_it_cannot_be_removed`,
`leftover_scope_is_made_again` (Registration); `run_paid_send`, `run_three_targets`, `run_stop_after_take`,
`run_refund`, `run_refund_to_new_balance`, `run_publish_refund`, `run_publish_never_refunded`, `run_charge_below_zero`,
`run_reset` and the other runs of the table above (Credits); `run_delivered`, `run_event_delivered`,
`run_withheld_then_cancelled`, `run_six_then_failed`, `run_lost_lease`, `run_late_result`, `run_not_made_lost` and the
others (Deliveries).

**Safeguards removed.** Each model takes a record of switches, all on in `Cfg.real`. Turning one off gives a run
that breaks the rule, so the theorem does depend on it:

| Safeguard turned off | Run | Rule that fails |
|---|---|---|
| The count of disables in the enable's last write | `mutant_no_count` | INV-09 |
| The test under the lock (cut-off; disabled) | `mutant_no_recheck`, `mutant_no_recheck_disable` | INV-10 |
| The lock around a change | `mutant_no_lock` | INV-10 |
| The test just before Loki | `mutant_no_push_recheck` | INV-11 |
| The conditional write of the cut-off | `mutant_cut_off_moves_back` | INV-14 |
| The cut-off at enable | `mutant_enable_without_cut_off` | INV-13 |
| The renewal's final cut-off | `mutant_no_final_cut_off` | INV-12 |
| Record before OpenFGA | `mutant_fga_first` | INV-20 |
| Grants before roles in a removal | `mutant_roles_first` | INV-19 |
| An invitation drops old grants | `mutant_invite_keeps_grants` | INV-21 |
| An invitation clears old roles | `mutant_invite_keeps_roles` | INV-23 |
| The in-use test of an update | `mutant_update_in_use` | INV-25 |
| The name in the token's claim | `mutant_any_name` | INV-05 |
| Keycloak refusing a duplicate client | `mutant_kc_not_unique` | INV-28 |
| The atomic claim | `mutant_claim_not_atomic`, `mutant_claim_not_atomic_any_name` | INV-05, but only together with the name: see the remainder below |
| A list reads the app again under every hold | `Interleaving.mutant_list_checks_once` | INV-10 for lists (P-06) |
| "Taken" read again under the item's hold | `Lists.mutant_no_owner_recheck` | P-09 |
| Membership read again under each person's hold | `Lists.mutant_no_member_recheck` | INV-18 |
| The one transaction of a list delete | `Lists.mutant_delete_not_one_transaction` | P-10 |
| `writing=True` around the writes of a hold (the code before 2026-12-05) | `Lists.mutant_no_writing_flag`, `mutant_no_writing_flag_delete` | P-04 |
| Record before OpenFGA (the existing switch) | `Access.mutant_unrecorded_grant_not_listed` | P-12 |
| The shared lock for names and titles | `Names.mutant_no_shared_lock` | P-17 (H-2) |
| The comparison again under the shared lock | `Names.mutant_no_second_comparison`, `mutant_no_second_comparison_name` | P-17; INV-28 and P-14 |
| The claim before the comparison | `Names.mutant_compare_before_claim` | H-1 |
| The client disabled until `member` exists | `MembersOnly.mutant_enabled_first` | P-21 |
| The member step REQUIRED | `MembersOnly.mutant_member_alternative` | P-20 |
| The member step after the cookie and the forms | `MembersOnly.mutant_member_after_forms_only` | P-20 (single sign-on) |
| The setting defaults to refuse | `MembersOnly.mutant_default_allow` | P-21 |
| The origin tested first | `Client.mutant_origin_not_first` | P-28 |
| The token checked before a session is kept | `Client.mutant_keep_before_verify` | P-27 |
| An empty list is an error; the list answer's truth | `Client.mutant_empty_list_passes`, `mutant_plain_dict_truth` | P-33 |
| One renewal at a time in a loop | `Client.mutant_no_lock` | P-29 ("renewed by one request at a time") |
| The write-back as one step, `replace` (the code before 2026-12-05 read, then set) | `Client.mutant_read_then_set`, `mutant_read_then_set_still_renews` | P-29 |
| The write-back keeps tokens only for a session still there | `Client.mutant_no_reread` (against `real_reread_stops_it`) | P-29 |
| A refused renewal compares refresh tokens | `Client.mutant_no_compare` | P-29 |
| `end` catches the issuer not being known (the code before 2026-12-05) | `Client.mutant_end_needs_the_issuer` | P-30 |
| The take and the rows of a send in one transaction | `Credits.mutant_two_transactions` | P-35 |
| A job's give-back in the transaction that makes it final | `Credits.mutant_refund_apart` | P-36 ("neither is ever without the other") |
| A publication is weighed by all its copies | `Credits.mutant_one_copy_enough` | P-36 (given back though a copy was delivered) |
| A publication given back is marked | `Credits.mutant_no_mark` | P-36 (given back twice) |
| A give stops at the capacity | `Credits.mutant_uncapped` | P-37, P-36 |
| "Not made" is written at most once for a claim | `Deliveries.mutant_release_twice` | P-38 (two posts under one number) |
| A run-out lease on the sixth attempt is failed | `Deliveries.mutant_sixth_put_back` | P-38 (a seventh attempt) |
| A result is written only while `delivering` on its number | `Deliveries.mutant_unguarded_result` | P-38 (a late result changes a later claim's row) |
| The dispatchers' clocks agree (A3) | `Deliveries.mutant_clock_ahead` | P-38 (put back before its lease's end: two posts within one lease) |

## What is still open, and what was closed by rewording

The first version of these proofs found five places where a rule said more than the code does, and the second three
more, in the rewording of INV-06 and INV-12. Each time the owner chose to reword the rules (no code change). Each former gap is still a theorem, now showing why the rule's exclusion is needed:

| Former gap | Now | Run kept |
|---|---|---|
| A disable or renewal returns 503 for want of the lock while a change still writes | INV-10 is for returns after holding the lock, with a second guarantee for the rest; X1 | `x1_disable_503_while_change_writes`, `x1_renewal_503_while_change_writes` |
| A renewal that never got the lock leaves a later token valid | INV-12 excludes RS-2 | `rs2_renewal_without_lock_admits_token` |
| A lost answer from Keycloak leaves the name taken | INV-06 needs Keycloak to answer the create | `lost_create_answer_keeps_name` |
| Postgres fails at the release: the token stays used | INV-06 needs Postgres to answer the release | `failed_release_keeps_token` |
| A failed invitation keeps an old role | INV-23's third failure sentence | `failed_invitation_keeps_old_role` |
| INV-06 read to the letter failed for RG-3 and RG-4: when the name is taken, "no app exists" and "the name can be registered again" are false | INV-06: doorman, Keycloak and the token are as they were before the attempt | `name_taken_happens`, `name_held_by_keycloak_happens` |
| INV-12 counted from "the second the renewal finished": a token issued in a later second, while the last cut-off is written, is admitted | INV-12 counts from the second of its last cut-off | `late_cut_off_write_admits_new_second` |
| INV-12 said the old secret works no more; after a 503 where Keycloak did not renew (RS-3), it still works | INV-12 speaks of tokens issued before the cut-off, and says the old secret then still works | `rs3_old_secret_still_works` |

Remainder in the new wording (small; not a way in):

1. **The atomic claim is not what keeps a token to one app.** With the claim's "unused" test dropped but the name
   kept, two attempts still register one app (the second finds the name taken), though the token ends marked
   unused (`mutant_claim_not_atomic`). Only without the name as well does one token register two apps. Not a gap:
   the rule holds with a margin.

**Found on 2026-12-05, and closed in the code the same day** (`proposed.md`, H-10 to H-13). Four approved rules
said more than the code did. The models follow the code as it now is; each run that showed the code short is kept
as a mutant, with the safeguard that was added turned off:

| Rule | What the code did | Now | Run kept |
|---|---|---|---|
| P-04 | A Postgres failure inside the first entry of a list, or in a list delete, after a write was made: 500 | `part_way(done, writing=True)`: "some changes may have been made", 503 | `Lists.mutant_no_writing_flag`, `mutant_no_writing_flag_delete` |
| P-03 | An empty list delete or revoke took the app's lock, and answered 503 when it could not | No entry, no lock: `p03_empty_has_no_entry` | none (the model has no switch for it); `empty_delete_takes_no_lock` is the same run with its new end |
| P-29 | With two processes on one store, an `end` in one was written over by a renewal in the other | The store's `replace`: `p29_never_comes_back` for any number of processes | `Client.mutant_read_then_set`, `mutant_read_then_set_still_renews` |
| P-30 | `end` failed when no issuer was given, none learned yet, and Keycloak was out of reach | Caught; another address is given | `Client.mutant_end_needs_the_issuer` |

Still open: X12 (a refused renewal in one process deletes tokens another just stored: left open by the owner;
`Client.p29_refused_renewal_deletes_tokens_just_stored`), H-8 with one more case
(`Lists.first_write_fails_and_may_have_been_made_is_said`). H-14 (adding roles, or removing roles without `member`,
in a list answered the plain 503) was decided by the owner and closed in the code the same day; those two forms are
not modelled.

**Found on 2026-12-06, decided by the owner on 2026-12-07** (`proposed.md`, H-37 to H-41). The models of the queue
and credits were written from the code; five places came out where the words approved on 2026-12-06 and the code
parted. The owner accepted each by changing the wording, with no code change: INV-06, INV-25, P-34 and P-38 now say
what the code does. No model and no theorem was changed for it. The second column quotes the rule as it read when
the place was found. Each run below is of the real model, every safeguard on:

| | Rule, as it read on 2026-12-06 | What the code does | Run |
|---|---|---|---|
| H-37 | INV-06, "as they were before it began" | A failed registration that found a callback scope left over by an earlier failed clean-up removes it | `Registration.leftover_scope_removed_by_a_failed_registration`; what does hold: `inv06`, `inv06_scope` |
| H-38 | P-34, "committed before these reads begin therefore stops the post" | The reads are made one after another; a disable or a withdrawal undone before its own read does not stop the post, though at no moment were all conditions true | `Deliveries.reads_not_one_moment`; what does hold: `p34_post`, `p34_reads` |
| H-39 | none speaks of it (INV-25, INV-10 point 5, P-34) | A round or a sweep cancels on what it read earlier: a delivery accepted after the consent was put back is cancelled | `Deliveries.stale_reading_cancels`; what does hold: `cancelled_only_as_read` |
| H-40 | P-38, "the clean-up of old records never touch a `delivering` delivery" | `forget` and `_accept` clear the `key` of a delivery accepted 24 hours ago, `delivering` or not | none: read in the code; `p38_only_a_result_or_a_lease` holds for the status, the count, the lease and the payload |
| H-41 | P-34, "no post begins later than 45 seconds after its delivery was claimed" | The 45 seconds are tested on the time the attempt reads; the post comes after | `Deliveries.stall_after_the_time_is_read`; what does hold: `p34_post` |

Two models were no longer what the code does and were corrected, every theorem still proving: `Registration.lean`
let a token be issued for a name already registered (`issue_token` now refuses it: IT-4); `Access.lean` had no step
for an update giving Keycloak back the old definition after a failed save (`_apply`; now `updSaveFail`,
`updBackDrop`, `updBackDone`, with `inv25_back`).

Seen while modelling, outside the rules: if `identity.update` itself fails after changing Keycloak
(`registration_service.py:104`, before the `try`), Keycloak is not given back the old definition (`Names` step
`uKcFail`); P-17's undo speaks only of a refusal under the lock or a failed save. And, from the first version: if Postgres fails at a disable's second write after a later enable has
succeeded, the app can end enabled in doorman with its Keycloak client off. It fails closed.
