# Machine-checked proofs of the rules

Lean 4 proofs for the rules in [`../invariants.md`](../invariants.md). They are about a **model** of doorman written
from the code, not about the Python itself: read "What the model leaves out" and "Model to code" before relying on
a line of the table.

| File | What it models |
|---|---|
| `Interleaving.lean` | One app, any number of requests at once: disable, enable, secret renewal, a change, a log push, the clock, Keycloak issuing tokens. Every external call is a step; steps interleave freely |
| `Access.lean` | Any number of apps, people and items: members, roles, items, grants, the check, the definition update. Every external call is a step and a change may stop after any step |
| `Registration.lean` | The gate as two pure functions; registration tokens with any number of attempts at once; one failed registration |

Nothing is bounded: apps, people, items, tokens, requests and seconds are natural numbers, and every theorem is
proved for all reachable states by induction, not by enumeration. The only finite checks are the example runs.

## Checking them

Lean **4.36.0** (commit `611c117bfaf7b7ae1cfcf246ce6fba31e8f509e9`), core only: no Mathlib, no Lake, no other
package. Each file stands alone. From the repository root, with that `lean` on the `PATH`:

```sh
for f in Registration Access Interleaving; do lean docs/rules/lean/$f.lean || echo "FAILED $f"; done
```

`lean FILE` writes nothing to disk, so no build output lands in the repository. It takes about three and a half minutes in
all (13 s, 77 s and 112 s on the machine that wrote them, under load). A passing run prints only the `#print axioms` lines (25 + 33 + 35), each ending in a subset of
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
- **Several doorman processes.** One process; what is per process (A4) is not modelled.
- **Liveness and fairness.** Nothing here says a request ever finishes.
- **The clients** (`clients/python`) and what an app does with a token (A9).

How the assumptions and exclusions of `invariants.md` appear:

| | In the model |
|---|---|
| A1 | Tokens exist only through the step `issue`; the gate receives verified claims |
| A2 | `issue` needs the Keycloak client on, and stamps the token with the secret current then |
| A3 | One clock, `now`, which `tick` only moves forward; Keycloak stamps tokens with it |
| A4 | Not modelled (one process) |
| A5 | No hand edit, except the step `hand` in `Access.lean` (role mappings set by hand in Keycloak), which the rules that claim to survive hand edits are proved against |
| A6 | Each SQL statement is one step; the lock is "at most one holder" (`mutual_exclusion`) |
| A7 | A failing call is either no step at all, or the step followed by the request stopping (`abort`, `kcLost`) |
| A8 | Not assumed: a request may stop for good after any step (`abort` in `Interleaving` and `Access`, `die` in `Registration`). The theorems that need a request to run to its end are those of INV-06, which names A8 |
| A9, A10, A11 | Not modelled |
| X1 | Shown reachable: `x1_change_holding_lock` (the change finishes), `x1_disable_503_while_change_writes`, `x1_renewal_503_while_change_writes` (a 503 for want of the lock while it still writes). "No other change gets in": `inv10_disable_written`, `inv10_renewal_written` |
| X9 | Shown reachable: `x9_push_in_flight`; it is the second branch of `inv11` |
| X11 | Its three cases are reached: `x11_disable_without_lock` (EN-2), `x11_disable_keycloak_fails` (EN-3), `x11_losing_enable_leaves_client_on` (EN-13). "doorman refuses those tokens": `refused_while_disabled` |
| X2 to X8, X10 | Not modelled |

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

## Coverage of the 37 rules

**Proved**: the theorem says what the rule says, under the assumptions and exclusions the rule itself names, within
what the model holds; a remainder, where there is one, is stated in the row. **Part**: only the named part is
modelled. **No**: not modelled.

| Rule | Status | Theorems, and what is missing |
|---|---|---|
| INV-01 | Proved, at the gate | `Registration.inv01`. Signature, audience and expiry are inside "the token verified" (A1). In flight: INV-10, INV-11 |
| INV-02 | Part | `inv02` (app gate: a subject that is not the app's service account), `inv03_other_client` (operator gate). That every route passes one of the two gates is not modelled |
| INV-03 | Part | `inv03`, `inv03_other_client`. Which routes use the operator gate is not modelled |
| INV-04 | Part | `inv04`: without a verified token neither gate admits. "Nothing changes" and the list of open routes are not modelled |
| INV-05 | Proved, one point weaker | `inv05`, `inv05_claim`, `inv05_other_name`, `regs_counts`; holds with attempts dying (`reach_died`). "Within 24 hours": proved for the claim, which must come before expiry; the app row is written a few calls later. "Only its digest is stored": not modelled |
| INV-06 | Proved, under the rule's own needs | `inv06` (RG-3 to RG-7 with the clean-up and the release working, nothing else going on: the app rows, the Keycloak clients and the token are as they were before the attempt, which covers RG-3 and RG-4, where the app or client holding the name stays), and with other requests going on `inv06_token` (the token unused again), `inv06_name` (the client it made deleted, no app stored), `inv06_gate`. The three cases the rule sets apart are reached: `rg8_orphan_client`, `lost_create_answer_keeps_name`, `failed_release_keeps_token` |
| INV-07 | Proved, by construction | `Access.own_state_only`, with `Registration.inv01` (the app is the token's client). Routes and bodies are not modelled |
| INV-08 | Part | `frame`, `inv08_checks`: definition, roles, items, grants and check answers. Logs and rate-limit counts are not modelled |
| INV-09 | Proved | `Interleaving.inv09`, `enable_stamp`, `refused_while_disabled` |
| INV-10 | Proved | `inv10_returned` (any return after holding the lock, 200 or 503, Postgres failures included), `inv10_disable_returned`, `inv10_renewal`, `inv10_enable`; after a 503 for want of the lock: `inv10_lock_free`, `inv10_disable_written`, `inv10_renewal_written` |
| INV-11 | Proved, X9 apart | `inv11`, `dbVer_tracks` |
| INV-12 | Proved | `inv12_returned`, `inv12_time` (A1 to A3): a renewal that reached its final cut-off, which is every 200 and the 503 of RS-3, refuses every token issued at or before the second it read for that cut-off; `inv12`: when Keycloak renewed, no token on an older secret is admitted. The last sentence is reached: `rs3_old_secret_still_works` (Keycloak did not renew; a later token on the old secret is admitted). Why the rule counts from that second: `late_cut_off_write_admits_new_second`. RS-2 is reached: `rs2_renewal_without_lock_admits_token` |
| INV-13 | Proved | `inv13`, `inv13_old_tokens`; the last sentence is reached: `reenable_admits_token_issued_after_cut_off` |
| INV-14 | Proved | `inv14`, `cut_mono_step`, `change_keeps_row` |
| INV-15 | Proved | `Access.inv15`, with OpenFGA evaluating as `fgaAllows` (the rule's own "needs") |
| INV-16 | Part | `Access.inv16` (the check, Keycloak or OpenFGA down), `Registration.inv16_gate` (signing keys). Postgres down, other routes and the Python client are not modelled |
| INV-17 | Proved, for checks | `inv17`. The Python client is not modelled |
| INV-18 | Proved | `inv18`: at the moment the grant is written to OpenFGA |
| INV-19 | Proved, less the 30 seconds | `inv19`, `inv19_order`. "Within 30 seconds through any other process" is not modelled |
| INV-20 | Proved | `inv20`: in every reachable state, so after any failure or death |
| INV-21 | Proved | `inv21` |
| INV-22 | Proved | `inv22` (a hand edit apart, A5) |
| INV-23 | Proved | `inv23` (success); `inv23_mail_fails`, `inv23_member_stays` (IN-10); `inv23_fails_before_add` (IN-9, old roles gone); `inv23_enters_early`, `inv23_fails_early` (IN-6, IN-9, old roles not yet removed), reached in `failed_invitation_keeps_old_role`; the exclusion IN-11 is reached in `in11_member_without_mail` |
| INV-24 | Proved, less the listing | `inv24`, `inv24_check`. "Not listed" is not modelled |
| INV-25 | Proved | `inv25`, `inv25_drop`. The only role mappings an update removes are of roles the old definition did not declare (made by hand) |
| INV-26 | No | Real time and the per-process answers |
| INV-27 | No | Address syntax |
| INV-28 | Part, under its own "needs" | `Registration.inv28`, `inv28_issue`: one app row per name, never a reserved name, given that Keycloak refuses a second client of the same ID (`mutant_kc_not_unique`). "A name never changes" (`require_same_name`) and the list of reserved words are not modelled |
| INV-29 | No | Keycloak client settings |
| INV-30 | Proved, by construction | `Access.inv30`: no step changes or removes an account. That the adapter makes no other account call was read in the code, not proved |
| INV-31 | Proved, less the address | `inv31`, under the rule's own need that the account does not change between the read and the mail (the model has no step that changes an account). "The account's own address" is not modelled |
| INV-32 | Part | `inv32_check` (same answer), `inv32_steps` (add role, remove role, grant, revoke start or are refused the same way with any accounts). That the refusals look the same on the wire is not modelled |
| INV-33 | No | Limits |
| INV-34 | No | Limits |
| INV-35 | No | Labels |
| INV-36 | No | Sizes and places. One call per batch is how the push is modelled, not a theorem |
| INV-37 | No | What is logged and returned |

Count, against the wording of 2026-12-04 (INV-06, 10, 12, 13, 23, 31, X1 and X11 reworded, and INV-06 and INV-12
again after the notes of the first count): 22 proved (with a stated remainder: INV-01, 05, 07, 11, 17, 19, 24, 30, 31), 7 in part (INV-02, 03, 04, 08, 16, 28, 32), 8 not modelled
(INV-26, 27, 29, 33 to 37). None is left "weaker than the wording".

## The proofs are not empty

**Reached states.** Each group of theorems has runs of the real model, checked by evaluation (`by decide`), that
reach the states it speaks of: `reach_disabled`, `reach_reenabled`, `reach_change_after_renewal`,
`reach_change_after_reenable`, `reach_change_after_disable_503`, `reach_push`, `lock_excludes` (Interleaving); `reach_allowed`, `reach_removed`,
`reach_reinvited`, `reach_updated`, `reach_two_apps` (Access); `gate_admits`, `reach_registered`,
`reach_failed_then_registered`, `clean_failures_happen`, `name_taken_happens`, `name_held_by_keycloak_happens`,
`reach_two_at_once`, `reach_died` (Registration).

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

Seen while modelling, outside the 37 rules: if Postgres fails at a disable's second write after a later enable has
succeeded, the app can end enabled in doorman with its Keycloak client off. It fails closed.
