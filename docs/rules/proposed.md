# Proposed rules: what is still open

**Status, 2026-12-05.** The owner approved every rule and every rewording this page held before the queue and
credits: P-01 to P-33 are now approved rules in `invariants.md` (sections H to M, under the same numbers), and the
rewordings R-INV-05, 08, 15, 17 to 20, 27 to 29, 32 to 34, R-X2, R-X3, R-A9 and R-A10 are applied there to the rules
they reworded.

**A new set is waiting for the owner.** The queue and credits
(`docs/superpowers/specs/2026-12-05-queue-and-credits-design.md`, "Rules, profile and deployment") reword ten
approved rules (nine INV rules and P-31) and two assumptions, and add five rules. They are in "Proposed 2026-12-05: the queue and credits"
below: R-INV-06, 07, 08, 10, 11, 25, 32, 33, 37, R-P-31, R-A9, R-A10 and P-34 to P-38. Every one is **proposed, not
approved**: nothing is applied to `invariants.md`, and no proof is written, until the owner approves the words. That
section begins with the questions the owner is asked.

What else is here: the holes and contradictions found while mapping (H-1 to H-9), each with its status; the places
where writing the proofs showed the code doing less than an approved rule says (H-10 to H-14); and the places where
the queue and credits, as built, read or differ from their spec (H-15 to H-34). Row IDs (LS-…, CE-…) are those of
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
| H-15 | A crashed dispatcher's deliveries could be stranded | Decided 2026-12-05 (reading confirmed; built) |
| H-16 | A publish and a full queue | **Decided 2026-12-05: the owner's own decision**; built. Its log line: Q8 |
| H-17 | A subscription whose endpoint is later removed | Decided 2026-12-05 (reading confirmed; built) |
| H-18 | `ALLOW_LOCAL_CALLBACKS` is wider than `ALLOW_LOCAL_REDIRECTS` | Decided 2026-12-05 (reading confirmed; built) |
| H-19 | "A name inside doorman's network" | Decided 2026-12-05 (reading confirmed; built) |
| H-20 | "A disable cancels it": nothing happens at the moment of the disable | Decided 2026-12-05 (reading confirmed; built) |
| H-21 | No per-address number for sends | Decided 2026-12-05 (reading confirmed; built) |
| H-22 | The `worker/` part needed a test tier | Decided 2026-12-05 (reading confirmed; built) |
| H-23 | A realm made earlier has no `doorman-callbacks` client | Decided 2026-12-05 (reading confirmed). The owner's local data was not wiped by the build |
| H-24 | A publish's credits come back by the sweep, not with the status change | Open: Q1, Q2 |
| H-25 | A refund goes to a balance by its name | Open: Q3 |
| H-26 | The spec's claim step does not describe pacing | Open: Q4 |
| H-27 | A delivery put back after a lost lease is due at once | Open: Q5 |
| H-28 | An attempt can take about 13 seconds, not 10 | Open: Q6 |
| H-29 | A cancel and a publish write their log lines inside the request | Open: Q7 |
| H-30 | A `spend` above the balance's capacity answers 402 | Open: Q9 |
| H-31 | Only sends and publishes are counted apart | Open: Q10 |
| H-32 | What one app now learns of, or causes in, another | Open: Q13, Q14 |
| H-33 | The cost of one claim with thousands of short paced routes | Open: Q16 |
| H-34 | Small mismatches between the spec and the code | Open: Q17 |

---

## Proposed 2026-12-05: the queue and credits

**Every entry in this section is proposed, not approved.** Nothing here is applied to `invariants.md` and nothing
here is proved. The words were checked against the code and its tests as built, not against the spec; where the two
differ, the rule says what the code does and a hole (H-15 to H-34, at the end of this page) says so.

Test file names are under `tests/` (`relay/` is `tests/modules/relay/`, `credits/` is `tests/modules/credits/`,
`apps/` is `tests/modules/apps/`, `web/` is `tests/web/`); `sdk/` is `clients/python/tests/`. A name in double quotes
is a row of the table test named before it. **Live** means `deploy/e2e.py`, which needs the running stack with
Postgres and two dispatchers; the other tests run on SQLite with fakes, where no two transactions really run at once.

### Questions for the owner

Each can be answered yes or no. "Yes" keeps the code as built, except Q16. The recommended answer is in brackets.

| | Question | About |
|---|---|---|
| Q1 | May the credits of a publish that reached nobody come back up to about 30 seconds late, by the sweep, and not in the step that ends its last copy? (yes) | P-36, H-24 |
| Q2 | May a publish whose copies have all been deleted, 30 days on, never be refunded? (yes) | P-36, H-24 |
| Q3 | If an app deletes a balance and makes a new one under the same name, may a late refund land in the new one, never above its capacity? (yes) | P-36, H-25 |
| Q4 | When a paced endpoint has no credit left, may every due delivery of that same sender and name wait together, while the app's other deliveries go ahead? (yes) | H-26 |
| Q5 | After a dispatcher dies during an attempt, may the delivery be tried again at once, without the usual retry wait? (yes) | P-38, H-27 |
| Q6 | May one attempt take up to about 13 seconds (3 to look the name up, then 10 for the call), where the spec says 10? (yes) | H-28 |
| Q7 | May a cancel and a publish wait a few seconds on the log server before they answer? (yes) | R-INV-11, H-29 |
| Q8 | Is a skipped subscriber told well enough: always counted in the publisher's answer, and one log line for each of the two apps, which is lost if the log server does not take it? (yes) | P-34, H-16 |
| Q9 | May a `spend` larger than the balance can ever hold answer 402 with no wait, and not 422? (yes) | H-30 |
| Q10 | May subscribing, unsubscribing, and reading or cancelling deliveries count with an app's ordinary calls, with only sends and publishes counted apart? (yes) | R-INV-33, H-31 |
| Q11 | May a credit call, a cancel or a read admitted just before a disable or a cut-off still be done just after it? (yes) | R-INV-10 |
| Q12 | May a callback scope stay in Keycloak for a disabled app, and after a failed registration whose clean-up failed too? (yes) | R-INV-06, R-A10 |
| Q13 | May doorman write its own delivery lines into the receiver's log stream, so that a sender's deliveries add lines to another app's logs? (yes) | R-INV-08, R-INV-11, H-32 |
| Q14 | May a sender an app accepts learn that the app's queue is full (429), and may a publisher see which of the apps it listed got a copy? (yes) | R-INV-08, H-32 |
| Q15 | After consent is withdrawn, may the waiting deliveries be cancelled by the next claim or sweep, about 30 seconds, and not at once, so that they stay if consent is given back in between? (yes) | R-INV-25 |
| Q16 | Shall the cost of one claim, when one app has thousands of paced routes that are all short, be cut in the code before release? (yes: change the code) | H-33 |
| Q17 | Do you accept the small differences listed under H-34 as they are? (yes) | H-34 |

### Rewordings of approved rules

#### R-INV-06 A failed registration leaves nothing usable (outgrown)
**Proposed, not approved.** What changes: registration now also makes a client scope in Keycloak, `callback-<app>`.
- **Given** a registration that fails at any step. **Then** doorman, Keycloak and the registration token are as they
  were before it began: it stored no app, a Keycloak client it made is deleted, **the callback scope `callback-<app>`
  it made is removed**, and the token is unused again. If the name was taken (RG-3, RG-4), the app or client that
  holds it is still there.
- **From:** spec, "Security" ("removes it if registration fails (INV-06)").
- **Code:** `RegistrationService._create`, `_undo`; `KeycloakIdentity.add_callback_scope`, `remove_callback_scope`.
  The exceptions INV-06 already lists stay, and there is **one more**: when the scope cannot be removed, the client
  and the store still go and the name is free, but the scope stays in Keycloak. The next registration of that name
  deletes it and makes it again, so its audience is the new app. apps/application/test_register ·
  test_a_registration_makes_the_apps_callback_scope(),
  test_a_registration_that_fails_after_the_scope_was_made_removes_it(),
  test_the_scope_cannot_be_made_leaves_no_app_and_the_token_unused(),
  test_a_scope_that_cannot_be_removed_still_lets_the_client_and_store_go(); apps/adapters/test_keycloak_identity ·
  test_a_scope_left_over_from_a_failed_clean_up_is_made_again(), test_a_removed_scope_is_unlinked_and_deleted().
  **Live:** "no callback scope of the name is left".
- **A scope left behind is not usable by an app:** only the `doorman-callbacks` client may ask for it (R-A10), only the
  dispatcher holds that client's secret, and the dispatcher asks for a token only for a receiver that exists and is
  enabled (relay/application/test_claim_deliveries · test_no_token_is_asked_for()).
- **Disabling an app leaves its callback scope in place** (nothing removes it; Q12). Nothing is delivered to a
  disabled app (R-INV-10), and an enable needs no scope made again.
- **Needs:** A7, A8, that Keycloak answers the clean-up calls and the create, and that Postgres answers the release.

#### R-INV-07 The app is always the one the token names (contradicts)
**Proposed, not approved.** What changes: "Nothing in a request can name another app" is no longer true.
- **Given** an admitted app A. **When** it sends any path or body. **Then** the app that acts (the one whose
  definition, members, items, grants, logs, balances, subscriptions and sent deliveries the call reads or changes, and
  the sender of a job and the publisher of an event) is A, from the token only. A request may name another app in
  two places: the **target** apps of a send, and the **publisher** in the name of an event to subscribe to or
  unsubscribe from (`<publisher>.<event>`). Naming one gives nothing by itself: A reaches it only as R-INV-08 says.
  A field that would name the sender, the publisher of a publish or the subscriber is refused (422), not ignored.
- **From:** spec, "Calls" ("The sender is the app the token names, never a field of the body") and "Rules".
- **Code:** `app/web/routes/relay.py` (`known_fields`, `extra="forbid"`), `app/web/routes/credits.py`: every command
  is built with `caller.app`. web/routes/test_relay · test_the_sender_is_the_app_the_token_names(),
  test_the_publisher_and_subscriber_are_the_app_the_token_names(),
  test_a_publisher_named_in_the_body_is_refused_by_name(), test_a_request_becomes_exactly_that_command();
  web/routes/test_credits · test_the_caller_is_the_app_the_token_names(). `spend` names balances of the sender only
  (relay/application/test_send_jobs · "only the sender's own balance is spent from"); a `pace` names a balance of the
  receiver only (relay/application/test_claim_deliveries ·
  test_each_paced_attempt_takes_one_from_the_receiver_s_balance_only()).
- **Needs:** A1.

#### R-INV-08 No app reads or changes another app's roles, members, items, grants, definition, logs, balances, deliveries or subscriptions (outgrown)
**Proposed, not approved.** What changes: balances, deliveries and subscriptions join what is each app's own; apps
now reach each other, only with the consent of the app that is exposed.
- **Given** apps A and B. **When** A makes any sequence of calls. **Then** B's definition, its members' roles in B,
  B's items and grants, the answers to B's checks, **B's balances, B's subscriptions and what B reads of the
  deliveries B sent** are what they would have been without A. A role in A means nothing in B. A's rate-limit counts
  are its own, too.
- **One app reaches another in two ways only**, each with the consent of the app that is exposed (P-34): a job that
  B's definition says it accepts from A, and an event whose publisher's definition lists the subscriber. doorman then
  posts to one of B's own declared endpoints.
- **A sender cannot tell "no such app" from "not allowed".** A send to an app that does not exist, that does not
  accept that job name, or that does not accept it from A gets one and the same 404; so does a subscription to an
  event that does not exist or that A may not hear. One refused target refuses the whole send.
- **A sender reads and cancels only what it sent; a receiver sees a delivery only when it arrives.** Another app's
  delivery ID answers as one that does not exist.
- **From:** spec, "Calls", "Security" and "Rules".
- **Code:** every balance, subscription and delivery is keyed by its app; the sender is part of every read and cancel.
  relay/application/test_send_jobs · "no such app", "the app does not take that name", "the app does not take it from
  this sender", "one bad target refuses the whole list"; web/routes/test_relay ·
  test_every_refusal_of_a_target_reads_the_same(); relay/application/test_subscribe · "an event the publisher does not
  list the app for", "an event the publisher does not declare", "a publisher that does not exist";
  relay/application/test_read_deliveries · "another sender's ID is unknown"; relay/application/test_cancel_deliveries ·
  "another sender's is not"; relay/adapters/test_db_queue · test_get_returns_only_what_the_sender_sent(),
  test_a_sender_cancels_only_its_own_pending_rows_once(); relay/application/test_unsubscribe ·
  test_only_the_events_named_are_removed_and_only_the_caller_s(); credits/application/test_take_credits ·
  test_another_app_s_balance_of_the_same_name_is_untouched(); credits/adapters/test_db_balances ·
  test_two_apps_may_use_the_same_key_and_the_same_name(). **Live:** "another app cannot read the balance", "the
  subscriber cannot read the copy".
- **Needs:** A1, A10.
- **Not covered, by design** (the old list stays: shared accounts, per-address counters, one space of names and
  titles). New, and each only towards an app that consented:
  - A sender B accepts can keep up to 1,000 deliveries waiting for B; all senders together 10,000. Past that, other
    senders' sends to B answer 429. A sender B accepts therefore learns that B's queue is full, which says something
    of what others sent (Q14). An app B does not accept gets the 404 first and learns nothing.
  - Each attempt at a paced endpoint takes 1 from B's own balance of that name, whoever sent the delivery. B chose
    this when it declared the pace.
  - The answer to a publish gives numbers only (`copies`, `skipped`), never names. But the publisher can list the
    deliveries it sent, and each copy shows the app it goes to; so a publisher sees which of the apps it listed
    subscribed and got a copy (Q14).
  - doorman writes its own line about each delivery's end, and about each skipped subscriber, into the log streams of
    **both** apps (R-INV-11). So A's deliveries to B add lines to B's stream: fixed fields only, never a payload,
    not counted against B's log allowance (Q13). INV-35 still holds as worded: it speaks of lines an app pushes.
  - A delivery tells the receiver the sender's name, and its payload is whatever the sender chose to send (R-INV-32).

#### R-INV-10 Nothing admitted on an old token changes anything after a cut-off or a disable (outgrown)
**Proposed, not approved.** What changes: the new calls do not take the app's lock, so each is given its own, weaker
promise, written out below. The promise for roles, memberships, items, grants and the definition stays as it is.
- **Given** a disable, a secret renewal or a re-enable that has returned after holding the app's lock. **Then**, as
  today, no role, membership, item, grant or definition of that app changes through doorman on a token issued at or
  before the cut-off; and after a disable, none at all until an enable succeeds. For the queue and credits:
  1. **A send, a publish, a subscription and an unsubscription** read the app again inside the call, just before
     they write, and are refused (401) if it is disabled or the token is not newer than the cut-off. The read takes
     no lock and is not in the write's transaction: one that passed it may still be written if the disable or the
     cut-off lands in that moment, as a log push may (X9).
  2. **Credit calls, and reading, listing and cancelling deliveries, and listing subscriptions**, are checked at the
     door only. One admitted just before a disable or a cut-off may be done just after it (Q11).
  3. **The same `key` sent again** within 24 hours gets the first answer before the app is read again. It queues,
     charges and takes nothing.
  4. **A secret renewal cancels nothing.** A delivery accepted before it is still delivered after it.
  5. **After a disable**, a claim that reads the sender after the disable takes none of its waiting deliveries for an
     attempt: it cancels those it meets. The next sweep cancels the rest and gives back what the jobs spent. A sweep
     starts every 30 seconds while a dispatcher runs, so this is done within about 30 seconds, plus the time the
     sweep takes. **An attempt already in flight is finished**; if it fails, its delivery is cancelled, not tried
     again. An event's copies are cancelled the same way, and their publication is refunded as P-36 says.
  6. **Nothing is sent to a disabled receiver.** Its deliveries wait, and may expire. An attempt already in flight
     to it is finished.
  7. **A disabled app's balances and subscriptions are kept.** A refund still reaches a disabled app's balance.
- **From:** spec, "How the features meet" (a disabled sender, a secret renewal, a disabled receiver) and "Rules".
- **Code:** `SendingService.send`, `publish`; `SubscriptionService._current`; `Peer.require_current`;
  `DeliveryRules.endpoint`; `DispatchService.claim`, `sweep`. The credits and delivery-reading routes pass no token
  time to their controllers. relay/application/test_send_jobs · "a sender disabled since its token was checked", "a
  token from the second of the cut-off", "a token after it", "the same key after the target withdrew its consent
  answers the first"; relay/application/test_publish_event · "a disabled publisher", "a publisher cut off";
  relay/application/test_subscribe · "a disabled caller", "a caller cut off"; relay/application/test_unsubscribe · "a
  disabled caller", "a caller cut off"; relay/application/test_claim_deliveries · "a job whose sender is disabled is
  cancelled", "a disabled receiver is skipped", "a receiver disabled after it was listed is skipped";
  relay/application/test_sweep_queue · test_a_disabled_sender_s_pending_deliveries_are_cancelled_and_refunded(),
  test_a_secret_renewal_cancels_nothing_a_delivery_accepted_before_the_cut_off_is_still_claimed(),
  test_a_disabled_receiver_s_deliveries_wait_and_expire_as_usual(),
  test_a_disabled_app_s_balances_and_subscriptions_are_kept(). **Live:** "the renewal cancels nothing: the waiting
  jobs are tried again", "and their credits are back", "a job sent to a disabled receiver waits with no attempt".
- **Needs:** A3, A6, and a dispatcher that runs (with none, a disabled sender's deliveries wait, are not sent, and
  expire). Exclusions: X1, as today. A claim reads each app once a round, so a disable that lands during a round is
  seen by the next.

#### R-INV-11 No log line is sent to Loki after a disable or a cut-off has landed (outgrown)
**Proposed, not approved.** What changes: doorman now writes lines of its own into apps' streams.
- **Given** a disable, a renewal or a re-enable that has written its flag or cut-off. **Then** no push **by the app**
  on a token issued at or before the cut-off, nor any push of a disabled app, is sent to Loki afterwards.
- **doorman's own lines are not the app's pushes, and are written whatever the app's state.** When a delivery reaches
  a final status (`delivered`, `failed`, `expired`, `cancelled`), doorman writes one line into the sender's stream and
  one into the receiver's (one line when they are the same app): ID, kind, name, sender, receiver, status, attempts,
  HTTP status. When a publish skips a subscriber, it writes one line into the publisher's stream and one into the
  subscriber's: publication ID, event, both apps, "queue full". Never a payload. A retry writes no line. The lines
  are not counted against either app's log allowance.
- **A line is written at most once, and may be lost.** The status change is committed first, then the line is
  pushed. If Loki does not take it, the line is lost and nothing else changes; doorman's own log then says that a
  line was lost, without its content. If the process dies between the two, the line is lost without a word.
- **Where the push is made** (Q7): a dispatcher writes the lines of what it delivered, failed, expired or cancelled.
  The lines of an app's own cancel, and of a publish's skips, are written inside that request, in one push for the
  whole call that waits at most about 2 seconds at each step (connecting, sending, reading); the request answers
  after it, whether or not Loki took the lines.
- **From:** spec, "How the features meet" ("Logs", "The skip's log line") and "If something fails" ("Loki is down").
- **Code:** `LokiOutcomes.record`, `cancelled`, `skipped`; `DispatchService.deliver`, `claim`, `sweep`;
  `SendingService.cancel`, `publish`. The old part: LP-14, as today. relay/adapters/test_loki_outcomes ·
  test_a_final_status_is_one_line_for_the_sender_and_one_for_the_receiver(),
  test_an_app_that_sent_itself_a_job_gets_one_line(), test_the_line_holds_its_fields_in_order(),
  test_a_line_loki_does_not_take_is_lost_and_nothing_raises(),
  test_a_cancel_s_lines_are_one_push_to_each_sender_and_receiver(), test_a_cancel_s_push_waits_at_most_2_seconds(),
  test_skips_are_one_push_of_each_line_to_the_publisher_and_to_its_subscriber(),
  test_the_skips_push_waits_at_most_2_seconds(), test_a_skip_s_line_loki_does_not_take_is_lost_and_nothing_raises();
  relay/application/test_sweep_queue ·
  test_every_final_status_is_recorded_once_for_both_apps_and_never_the_payload(),
  test_each_expired_and_cancelled_delivery_is_recorded_once(), test_what_a_failed_sweep_already_made_final_is_recorded();
  relay/application/test_deliver_attempt · test_a_final_status_is_recorded_once(), test_a_retry_is_not_recorded();
  relay/application/test_cancel_deliveries · test_every_delivery_a_cancel_stops_is_recorded_in_one_call().
- **Needs:** A3. Exclusion: X9, as today.

#### R-INV-25 An update never removes what is in use (contradicts)
**Proposed, not approved.** What changes: taking consent away is allowed, and ends what waited because of it.
- **Given** an accepted update. **Then**, as today, no role that disappeared was held by anyone; every granted
  (type, role) pair still has the role permitting something on that type; every registered item's type is still
  declared; and users, items and grants are as before.
- **Consent may be removed.** An update may remove a job name from `accepts`, an app from a job's `from_apps`, an
  event from `publishes`, an app from an event's list, or an endpoint that only subscriptions name. It is not
  refused, whatever waits. Deliveries that waited because of what was removed are cancelled, and what the jobs among
  them spent is given back: by a claim that meets them, or by the next sweep, so within about 30 seconds while a
  dispatcher runs (Q15). An attempt already in flight is finished. If the consent is put back before a claim or a
  sweep looks, the delivery is not cancelled.
- **One removal is refused:** a definition whose `accepts` names an endpoint the same definition does not declare
  (422). So an endpoint that a job name still points at cannot be removed alone; removed together with those job
  names, or with the job names pointed elsewhere, it can. A waiting delivery goes to wherever its job name or its
  subscription points at the time of the attempt.
- **Unsubscribing** is the same from the subscriber's side: the copies still waiting are cancelled by the next
  claim or sweep.
- **From:** spec, "What an app declares" (last point) and "Rules".
- **Code:** `Definition._check_accepts`; `DeliveryRules.endpoint`; `DispatchService._addressed`, `sweep`. The old
  part: UP-6 to UP-8, UP-11. apps/application/test_update · "an update that removes an endpoint an accept still names
  is invalid"; apps/domain/test_definition · "an accept pointing at no declared endpoint";
  relay/application/test_sweep_queue · "jobs of a withdrawn from_apps entry are cancelled", "jobs of a removed job
  name are cancelled", "jobs to a removed endpoint are cancelled", "copies whose subscription was removed are
  cancelled", "copies whose subscriber was taken off the publisher's list are cancelled";
  relay/application/test_claim_deliveries · "a job the receiver no longer accepts from the sender is cancelled", "a job
  whose endpoint is gone is cancelled", "a copy whose subscription was removed is cancelled";
  relay/application/test_publish_event · "a subscriber whose endpoint is gone gets no copy"; relay/domain/test_delivery
  · "not to an endpoint the receiver no longer declares".
- **Needs:** A5, A6, and a dispatcher that runs. Narrowing a role people hold app-wide (UP-12) stays allowed.

#### R-INV-32 An app learns nothing about accounts that are not its members (outgrown)
**Proposed, not approved.** What changes: one sentence is added; the rest stays.
- **Added:** "The queue checks no user and no permission. A payload is the sender's own data, passed on unread: it
  may carry a user ID of someone who is not the receiver's member. That is the sender's doing, not doorman's; a
  user ID names the same person in every app. doorman itself tells the receiver nothing about any account."
- **From:** spec, "How the features meet" ("Users and permissions") and "Rules".
- **Code:** the relay module reads no account, role or grant; the payload goes on as the text that was sent.
  relay/domain/test_delivery · test_the_body_carries_the_payload_as_it_was_sent();
  relay/adapters/test_db_queue · test_a_payload_is_stored_and_read_back_byte_for_byte(). No test pins "reads no
  account": it is the absence of any such call.
- **Needs:** nothing.

#### R-INV-33 A limit refuses before any work, and one caller cannot use up another's (outgrown)
**Proposed, not approved.** What changes: two more kinds are counted apart, and a receiver's queue has caps.
- **Given** a key over its limit in the current window. **Then**, as today, the request is refused with 429 before
  anything is changed or sent, and for an address before the token is read. Counting is atomic. Checks, listings, log
  pushes, changes, **sends and credit calls** are counted apart, so a flood of one cannot block another. Each app's
  counts are its own.
- **Sends:** a send and a publish are counted together, apart from every other call: 600 a minute per app and
  **1,200 a minute per address**. A send counts once for each distinct target app; a publish counts once, whatever
  its copies.
- **Credit calls:** 6,000 a minute per app and 12,000 per address, apart from every other call. A call with a list
  counts once for each distinct balance named.
- **Counted with an app's ordinary calls** (600 per app, 1,200 per address; Q10): subscribing, unsubscribing,
  listing subscriptions, and reading, listing and cancelling deliveries. A list of events, and a list of delivery IDs
  to read or to cancel, counts once for each distinct entry.
- A list over a limit is refused whole, before anything is done. More than 100 entries are refused before the
  entries are counted.
- **A receiver's waiting caps.** A send is refused whole with 429, and nothing is queued or charged, when one of its
  targets already has 1,000 deliveries waiting from this sender, or 10,000 waiting in all. A publish is **never**
  refused for a full queue: it leaves out only the subscribers whose queue is full (P-34). Only deliveries that are
  `pending` count; one in flight or final does not. These refusals are made inside the call, after the checks and
  before anything is written, and carry no `Retry-After`.
- **From:** spec, "Delivery" (the limits table), "Credits" (rate limit), "How the features meet" (calls with lists).
- **Code:** `app/web/dependencies.py` (`sending_app`, `crediting_app`, `per_entry`); `app/web/routes/relay.py`,
  `credits.py` (`_counted`); `DbQueue._full`. web/test_dependencies · test_each_kind_of_caller_has_its_own_limit();
  web/routes/test_relay · test_sends_are_counted_apart_and_once_for_each_target(),
  test_a_publish_is_counted_once_as_a_send(), test_a_send_over_the_limit_is_refused_whole(),
  test_a_list_of_ids_counts_once_for_each_id(), test_a_list_of_events_counts_once_for_each_event(),
  test_a_list_of_ids_over_the_limit_is_refused_whole(), test_a_list_of_events_over_the_limit_is_refused_whole(),
  test_reading_listing_and_cancelling_are_counted_as_calls(), test_listing_subscriptions_is_counted_once(),
  test_a_send_naming_more_than_100_apps_is_refused_before_it_is_counted_or_sent(); web/routes/test_credits ·
  test_credit_calls_are_counted_apart_at_6000_a_minute(), test_a_list_counts_once_for_each_balance(),
  test_a_name_given_twice_is_counted_and_sent_once(), test_a_list_over_the_limit_is_refused_whole();
  relay/application/test_send_jobs · "1,000 already waiting from this sender", "10,000 waiting for the receiver", "what
  is no longer waiting does not count"; relay/adapters/test_db_queue · test_one_full_receiver_refuses_the_whole_send(),
  test_the_caps_count_only_what_is_waiting(), test_rows_in_flight_do_not_count_toward_a_cap().
- **Needs:** A6. Exclusions: X7; per-address counts are shared behind a proxy. The caps are tested when something is
  queued, so the number waiting can pass a cap by the few deliveries that come back from an attempt (at most 4 in
  flight to one receiver).

#### R-INV-37 Secrets are shown once and kept nowhere, and R-P-31 (outgrown)
**Proposed, not approved.** What changes: three more things are never shown.
- **INV-37, added:** "No payload, no callback token and not the `doorman-callbacks` secret is written to doorman's or
  the dispatcher's logs, put in an error, in an answer to another app, or shown by a `repr`. The API process does not
  hold the `doorman-callbacks` secret at all; only the dispatcher does. A callback token goes to one place: the
  `Authorization` header of the post to the receiver it was issued for."
- **What is kept, so the title is not misread:** a payload is stored in doorman's database until 3 days after its
  delivery's final status, then removed; it is returned by no route. A dispatcher keeps each callback token in memory
  until 60 seconds before it ends.
- **P-31, added:** "Nor does a payload or a callback token appear in an error or a `repr` of the Python client; a
  refused delivery's error holds neither the token nor the body."
- **From:** spec, "Security" and "Anti-goals" ("a payload in a log").
- **Code:** by reading every `logger` call of the relay, the credits module, `platform/callbacks.py` and the
  dispatcher: they log an error's type, a status code, an app's name or a delivery's ID. relay/domain/test_delivery ·
  test_a_waiting_job_s_repr_never_shows_its_payload(), test_a_refusal_never_shows_the_payload();
  relay/application/test_send_jobs · test_a_send_s_repr_never_shows_its_payload();
  relay/application/test_publish_event · test_a_publish_s_repr_never_shows_its_payload();
  relay/application/test_claim_deliveries · test_an_attempt_never_shows_its_url_token_or_payload();
  relay/adapters/test_keycloak_callback_tokens · test_neither_the_secret_nor_a_token_shows_in_a_log_or_a_repr();
  relay/adapters/test_http_callbacks · test_neither_the_token_nor_the_body_nor_the_query_shows_in_a_log();
  web/routes/test_relay · test_a_payload_is_never_shown_in_a_refusal(),
  test_a_published_payload_is_never_shown_in_a_refusal(); sdk/test_deliveries ·
  test_no_token_or_payload_shows_in_the_error_or_the_repr(); sdk/test_jobs · test_a_sent_job_shows_no_payload(),
  test_a_publish_refusal_is_a_doorman_error_without_the_payload(). **Live:** "no payload, endpoint or query is in the
  dispatchers' logs", "no callback token is in the dispatchers' logs", "no job payload is in doorman's logs".
- **Needs:** nothing. An answer that refuses an unknown field names the field, as the older routes do; a field's name
  is not a payload.

#### R-A9, R-A10 (outgrown)
**Proposed, not approved.**
- **A9, added:** "An app that declares an endpoint checks, for every request to it, the callback token as the spec's
  'Security' lists (and the guide will): RS256 signature by the realm's keys, issuer, expiry, `aud` exactly itself,
  `azp` equal to `doorman-callbacks`, `typ` equal to `Bearer`; or uses `deliveries.verify` of `clients/python`, which
  makes these six checks. The token does not seal the body and can be replayed to the same receiver until it ends (5
  minutes): an app that must not act twice compares delivery IDs itself."
  Code: sdk/test_deliveries · test_a_token_that_fails_any_of_the_six_checks_is_refused(),
  test_an_audience_listed_alone_is_this_app(), test_a_delivery_from_doorman_is_read(),
  test_headers_without_one_bearer_token_are_refused(). **Live:** "the other app refuses it", "doorman refuses it".
- **A10, added:** "The `doorman-callbacks` client is as `deploy/keycloak/doorman-realm.json` has it: confidential,
  service account only, 'full scope allowed' off, `basic` its only default scope, 300-second tokens; its secret is
  held by the dispatcher alone. Each app's client scope `callback-<app>` is as registration made it: an optional
  scope of `doorman-callbacks` and of no other client, with one mapper that makes that app the audience. A realm made
  before 2026-12-05 has no such client until it is made again (H-23); registration then answers 503. A disabled
  app keeps its scope (Q12)."
  Code: apps/adapters/test_keycloak_identity · test_a_callback_scope_carries_only_the_app_as_audience(),
  test_a_realm_without_the_callbacks_client_is_unavailable(); relay/adapters/test_keycloak_callback_tokens ·
  test_a_token_is_asked_for_as_doorman_callbacks_with_the_receiver_s_scope(). **Live:** "doorman-callbacks gets a
  token for the app's callback scope", "doorman-callbacks' token without a scope names no audience", "registration
  made the app's callback scope".

### New rules

#### P-34 Delivery only with consent
**Proposed, not approved.**
- **Given** a delivery doorman posts. **Then** it goes to an endpoint the receiving app declares in its own
  definition, and at the time of the attempt:
  - for a **job**, the receiver's `accepts` names that job and either the sender is the receiver itself or the
    receiver lists the sender for it;
  - for an **event's copy**, the publisher's `publishes` lists the receiver for that event, and the receiver holds a
    subscription to it at one of its declared endpoints;
  - the sender is enabled, and so is the receiver.
- **Consent is checked when the call is made** (a send or a subscription without it is the 404 of R-INV-08) **and
  read again at every attempt**, never kept from the send. A waiting delivery that lost it is cancelled, not sent
  (R-INV-25). The address is read from the receiver's definition at each attempt and never comes from a request.
- **A publish** makes one copy for each subscriber that the publisher still lists, that still declares the
  subscription's endpoint, and whose queue has room. It is never refused for a full queue (the owner's decision,
  2026-12-05). A subscriber whose queue is full gets no copy of that publish, and nothing is kept for it to receive
  later. The others get theirs.
- **A skip is told in two ways** (Q8). The publisher's answer always carries `skipped`, how many subscribers were
  left out, never which. And doorman writes one line for each skipped subscriber into the publisher's log stream and
  into that subscriber's, all in one push. **That line can be lost:** if Loki does not take it within about 2 seconds
  a step, it is gone, and the publish is not affected. So the words "never silently" hold for the publisher's answer,
  and for the logs only when Loki takes the line. The same `key` sent again returns the first answer, its `skipped`
  included, and writes no line again.
- A new subscriber gets only what is published afterwards. An event with no subscriber is accepted and makes no copy.
- **From:** spec, "What an app declares", "Calls" ("A publish and a full queue"), "Delivery" and "Rules"; the owner's
  decision of 2026-12-05 on a publish and the waiting caps.
- **Code:** `Peer.takes`, `lets_hear`, `address`; `DeliveryRules.endpoint`; `SendingService.send`, `publish`;
  `SubscriptionService.subscribe`; `DispatchService._addressed`; `DbQueue._publish`; `LokiOutcomes.skipped`.
  relay/domain/test_peer · test_takes(), test_lets_hear(), test_a_job_whose_endpoint_is_not_declared_is_not_taken();
  relay/domain/test_delivery · test_endpoint(), test_the_endpoint_of_an_event_s_copy();
  relay/application/test_claim_deliveries · test_a_job_that_lost_its_consent_is_cancelled_and_recorded_not_delivered(),
  test_an_event_copy_that_lost_its_consent_is_cancelled_and_recorded(),
  test_without_a_token_a_job_that_lost_its_consent_is_still_cancelled_and_recorded();
  relay/application/test_publish_event · "one copy for each subscriber", "a subscriber the publisher no longer lists
  gets no copy", "one subscriber's queue is full", "full from this publisher alone", "full in all", "every subscriber's
  queue is full", test_one_subscriber_s_queue_full_skips_only_it_and_says_so_once(),
  test_every_subscriber_s_queue_full_queues_nothing_and_says_so_for_all_at_once(),
  test_the_same_key_again_after_a_skip_answers_the_first_and_says_nothing_more(),
  test_a_new_subscriber_gets_nothing_published_before_it_subscribed(); relay/adapters/test_db_queue ·
  test_a_publish_leaves_out_only_the_subscribers_whose_queue_is_full(),
  test_a_publish_whose_every_subscriber_is_full_is_kept_with_its_skips(); web/routes/test_relay ·
  test_a_publisher_is_told_counts_and_never_who(). **Live:** "it gets its copy while the full one is skipped".
- **Needs:** A6, R-A10. **Limits of the rule:** consent is read without a lock, once for each app in a claim round.
  An attempt claimed just before consent is withdrawn, or before a disable, is still posted (within about 13
  seconds: H-28). The same `key` sent again within 24 hours gets the first answer even if consent changed since;
  nothing new is queued. A delivery is at-least-once: the receiver may get it twice, with the same ID.

#### P-35 No charge without a job, and no job without the charge
**Proposed, not approved.**
- **Given** a send or a publish with `spend`. **Then** the credits are taken and the deliveries are queued in one
  Postgres transaction: both happen, or neither.
  - A send takes the `spend` once for each job it makes (three targets, three times), all or nothing across the
    balances and the targets.
  - A publish takes it once, whatever the number of copies, and only if at least one copy is made. With no
    subscriber, or every subscriber skipped, nothing is taken and the answer's `charged` is empty; a short balance
    does not refuse such a publish.
  - A balance that is short refuses the call at once with 402: nothing is queued and nothing is taken. The answer
    says when to come back when a refill would make it enough.
  - A call refused for any other reason (404, 413, 422, 429, 401) or that fails (503) takes nothing.
- **Three cases where a job is queued and nothing is taken, each as designed:** no `spend` was given; a balance the
  `spend` names does not exist (it is passed over, and is not in `charged`: the owner's decision); the same `key`
  sent again within 24 hours (the first answer comes back, and nothing more is queued or taken).
- The `spend` is taken from the sender's own balances only. A name given twice in `spend` is taken once.
- **From:** spec, "How the features meet" ("Spending and queueing cannot disagree") and "Rules".
- **Code:** `DbQueue._accept`, `_publish`, `_charged`; `platform/sql/balances.py` · `take`.
  relay/adapters/test_db_queue · test_the_charge_and_the_job_are_one_transaction(),
  test_a_short_send_writes_nothing_and_takes_nothing(),
  test_accept_takes_the_spend_once_a_job_from_the_sender_s_own_balances(),
  test_publish_charges_once_whatever_the_copies(),
  test_a_publish_making_no_copy_charges_nothing_and_a_short_balance_does_not_refuse_it(),
  test_a_send_spending_from_no_balance_that_exists_is_queued_and_charged_nothing(),
  test_the_same_send_key_again_charges_nothing_more(),
  test_a_key_two_requests_send_at_once_makes_one_set_of_jobs(); relay/application/test_send_jobs · "three targets are
  charged three times", "the balance is short", "several balances, one short", "the balance does not exist",
  test_a_send_refused_as_short_queues_nothing_and_takes_nothing(), test_a_send_to_a_full_queue_takes_nothing();
  relay/application/test_publish_event · "a publish is charged once, whatever the copies", "no subscriber charges
  nothing", "every subscriber skipped charges nothing, and a short balance does not refuse it",
  test_a_short_publish_makes_nothing_and_takes_nothing(). **Live:** "20 paid sends at once on one credit: exactly one
  more is accepted, the rest 402".
- **Needs:** A6. Holds even if the process dies (one transaction). A receiver's `pace` is not a charge of the sender:
  see H-26.

#### P-36 A refund at most once, never above capacity
**Proposed, not approved.**
- **Given** a job that spent credits. **When** it becomes `failed`, `expired` or `cancelled`. **Then** what it spent
  goes back to the sender's balances in the same transaction as that status change, once. A job that is `delivered`
  gives nothing back; nor does one put back for a retry.
- **Given** a publish that spent credits. **Then** what it spent goes back once, and only when every one of its
  copies is `failed`, `expired` or `cancelled` and none was delivered. A copy gives nothing back by itself. **The
  sweep does this**, not the status change of the last copy: so up to about 30 seconds later, while a dispatcher
  runs (Q1). A publish with a skipped subscriber is weighed by the copies that were made.
- **Never above capacity:** a refund stops at the balance's capacity, and what does not fit is lost. A balance at its
  capacity gets nothing.
- **By name** (Q3): the refund goes to the sender's balance of the name that was spent from. If that balance was
  deleted, the refund is dropped. If it was deleted and a new one made under the same name, the new one receives it,
  up to its capacity. The reading behind this: a balance is its name, and an app controls its own balances, so it
  gains nothing it could not give itself with `give`.
- **Never refunded** (Q2): a publish none of whose copies is left in the database. Copies are deleted only when all of
  a publish's copies have been final for 30 days, and the sweep weighs refunds before it deletes; so this is reached
  only if every refund attempt failed for those 30 days.
- A refund is made whatever the sender's state: a disabled app's balance receives it.
- A `pace` credit is not a charge and is never given back, also when the attempt it paid for fails.
- **From:** spec, "How the features meet" (a job fails, expires or is cancelled; a publish; the balance was deleted)
  and "Rules".
- **Code:** `DbQueue._made_final`, `_refund`, `_owed` (the `refunded` mark is written with the refund),
  `refund_publications`, `forget`; `platform/sql/balances.py` · `give`. relay/adapters/test_db_queue ·
  test_a_failed_an_expired_and_a_cancelled_job_each_give_the_credits_back_once(),
  test_a_delivered_job_is_not_refunded(), test_a_job_put_back_for_a_retry_is_not_refunded(),
  test_a_late_finish_on_a_final_row_gives_nothing_back(), test_a_failed_refund_leaves_the_status_as_it_was(),
  test_a_refund_never_passes_capacity(), test_a_refund_to_a_deleted_balance_is_dropped(),
  test_an_event_copy_is_never_refunded_on_its_own(),
  test_a_publication_is_refunded_only_when_every_copy_is_final_and_none_was_delivered(),
  test_a_publication_whose_copies_were_removed_before_it_is_never_refunded(),
  test_forget_keeps_every_copy_of_a_publication_until_all_are_final_for_30_days();
  relay/application/test_sweep_queue · test_what_expired_and_cancelled_jobs_spent_is_given_back_once(),
  test_a_publication_is_given_back_only_when_every_copy_is_final_and_none_was_delivered(),
  test_a_publication_none_of_whose_copies_is_left_is_not_given_back(),
  test_publications_are_given_back_before_anything_is_forgotten(), test_a_second_sweep_changes_nothing_more().
  **Live:** "cancelling the paid job puts its credit back", "it fails its way to expired, and puts the credit back".
  No test pins the balance deleted and made again under the same name.
- **Needs:** A6, and for a publish a dispatcher that runs. Holds even if the process dies: the mark and the refund are
  one transaction.

#### P-37 A balance is never above its capacity, and never below zero but by `charge`
**Proposed, not approved.**
- **Given** any sequence of calls, refills, refunds and paced attempts on a balance. **Then** its amount is at most
  its capacity; and it is below zero only if a `charge` took it there.
  - `take`, a `spend` and a `pace` take only what the balance holds: all or nothing, never below zero. A balance
    below zero refuses every one of them until refills or `give` bring it back.
  - `give`, a refund and a refill stop at the capacity. A `Reset` sets the amount to the capacity at its boundary,
    which also wipes a debt.
  - `create` on a balance that exists keeps the amount, and cuts it to a lower new capacity.
  - Only `charge` subtracts without looking; it may go below zero by any amount.
- Each change locks the balance's row, refills it as of now, changes it and writes it in one transaction; rows are
  locked in name order.
- **From:** spec, "Credits" and "Rules".
- **Code:** `platform/sql/balances.py` · `take`, `give`, `charge`; `kernel/logic/refill.py`; `DbBalances.create`.
  tests/kernel/logic/test_refill · test_refilled(), test_resettled(); credits/application/test_take_credits · "enough
  is taken", "a list is all or nothing", "a debt refuses every take"; credits/application/test_give_credits · "never
  above capacity", "a give pays off a debt"; credits/application/test_charge_credits · "a charge may go below zero";
  credits/application/test_create_balances · "a capacity below the amount cuts it", "a debt is kept";
  credits/adapters/test_db_balances · test_a_give_stops_at_capacity_and_a_charge_goes_below_zero(),
  test_a_take_is_all_or_nothing_across_balances(), test_balances_are_locked_in_name_order(),
  test_refill_is_written_with_the_take(); relay/adapters/test_db_queue · test_a_refund_never_passes_capacity(),
  test_paced_takes_one_for_each_name_from_the_receiver_s_own_balance(). With many calls at once it is shown **live**
  only: "200 takes at once from 50 credits: exactly 50 go through", "20 charges of 3 at once on 10 leave -50", "the
  balance never reads below 0, and reads 0 after".
- **Needs:** A6.

#### P-38 `delivering` is never dropped: only a result or a run-out lease moves it
**Proposed, not approved.**
- **Given** a delivery that is `delivering` (one attempt is in flight). **Then** only two things change it:
  1. **the result of that attempt**, written by the dispatcher that claimed it, in one statement that holds only
     while the delivery is still `delivering` on that same attempt number: `delivered` on a 2xx; else `pending` again
     for a retry; else `failed` after the sixth;
  2. **its lease running out** (60 seconds after it was claimed, because the dispatcher died or stalled): the next
     claim for that receiver, by any dispatcher, puts it back to `pending`, or makes it `failed` if that was the
     sixth attempt. The lost attempt counts as one of the six. This is done whatever the receiver's state, disabled
     or gone, and with or without a callback token.
- A cancel, the expiry, a disable, a withdrawal of consent and the clean-up of old records never touch a `delivering`
  delivery. A cancel that finds it `delivering` leaves it and does not list it as cancelled. Once it is `pending`
  again, they apply as to any waiting delivery.
- A result that arrives after the lease was lost changes nothing. A cancel and a claim cannot both win: each is one
  conditional statement.
- **A delivery put back is due at once** (Q5), without the wait a failed attempt gets.
- **From:** spec, "Delivery" (the transitions; "After a crash") and "Rules"; the owner's requirement that a job, once
  started, cannot be dropped.
- **Code:** `DbQueue.finish`, `expire`, `cancel`, `cancel_route`, `forget`; `DbClaiming.put_back`, `take`.
  relay/adapters/test_db_queue · test_finish_writes_the_result_of_the_attempt_it_was_claimed_with(),
  test_finish_changes_nothing_once_the_attempt_number_moved_on(),
  test_expire_makes_waiting_rows_expired_and_never_one_in_flight(), test_a_cancel_and_a_claim_cannot_both_win(),
  test_put_back_fails_the_sixth_attempt(), test_a_receiver_at_its_cap_is_listed_once_a_lease_runs_out();
  relay/application/test_cancel_deliveries · "one in flight is not"; relay/application/test_sweep_queue · "one in
  flight is never expired"; relay/application/test_claim_deliveries · test_a_lapsed_lease_is_put_back(),
  test_a_lost_sixth_attempt_fails_and_is_recorded(),
  test_a_receiver_with_no_token_counts_no_attempt_but_its_lapsed_lease_is_put_back(), "a receiver with only an
  expired lease is still visited", test_a_claimed_delivery_is_in_flight_on_a_lease_of_60_seconds();
  relay/application/test_deliver_attempt · "a result after the lease was put back is lost", "a result after the row
  was claimed again is lost", test_a_late_answer_leaves_the_newer_attempt_untouched_and_records_nothing().
  **Live:** "the killed attempt's delivery reads delivering until its lease runs out".
- **Needs:** A3 between dispatchers (a lease is compared with each dispatcher's own clock), A6, and a dispatcher that
  runs: with none, a `delivering` delivery stays as it is. Holds if a dispatcher dies; that is the case it is for.
  **Not promised:** that the receiver gets a delivery once. After a lost lease, or a 2xx that did not arrive, it gets
  the same delivery again, with the same ID.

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

Two groups. H-15 to H-23 are the nine gaps found in the spec before the build; the owner confirmed each reading on
2026-12-05 (H-16 is the owner's own decision), and each is built as read. H-24 to H-34 were found while building:
places where the code differs from the spec, or does something the spec does not describe. Each has the reading the
code follows, a recommendation, and a question in the list at the top of "Proposed 2026-12-05". The spec is
`docs/superpowers/specs/2026-12-05-queue-and-credits-design.md`; it was not changed.

### H-15 A crashed dispatcher's deliveries could be stranded
The spec's claim loop lists only receivers with a *pending* delivery due, and puts back run-out leases only for
those. A receiver whose only deliveries were the dead dispatcher's `delivering` ones would never be visited, against
"taken again when its lease ends, within 60 seconds".
- **Decided 2026-12-05.** The list of receivers due also holds every receiver with a `delivering` delivery whose lease
  has run out, whatever that receiver's state (P-38). Tests: relay/application/test_claim_deliveries · "a receiver
  with only an expired lease is still visited"; relay/adapters/test_db_queue ·
  test_a_receiver_at_its_cap_is_listed_once_a_lease_runs_out().

### H-16 A publish and a full queue
The limits table said 429 over a waiting cap, with no word on a publish; read to the letter, one subscriber with a
full queue would have refused the publish for all.
- **Decided by the owner, 2026-12-05** (now in the spec): only the subscriber whose queue is full is skipped; the
  others get their copies; the publish is not refused; the skip is logged; nothing is kept for later. Built so
  (P-34). With it: the publisher is told `skipped`, a number; a publish that made no copy charges nothing (P-35).
- **What "never fails silently" comes to in the code (Q8):** the count is always in the publisher's answer and is
  kept with the publication. The log lines, one for the publisher and one for the subscriber, are written in one
  push inside the request; if Loki does not take them they are lost. The skipped subscriber then has no way to
  learn of the skip. The spec's own table says "Lost if Loki is down", so this is as specified.
  **Recommendation: accept.**

### H-17 A subscription whose endpoint is later removed
Only `accepts` blocks an endpoint's removal; the spec says nothing of an endpoint a subscription names.
- **Decided 2026-12-05.** The update is allowed. A publish makes no copy for that subscription, and a waiting copy
  is cancelled, as when consent is withdrawn (R-INV-25). The subscription itself stays, and counts towards the 200.
  Tests: relay/application/test_publish_event · "a subscriber whose endpoint is gone gets no copy";
  relay/domain/test_delivery · "not to an endpoint the receiver no longer declares".

### H-18 `ALLOW_LOCAL_CALLBACKS` is wider than `ALLOW_LOCAL_REDIRECTS`
The spec says "like `ALLOW_LOCAL_REDIRECTS`", which allows only `http://localhost`; a dispatcher in a container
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
- **Decided 2026-12-05.** A disable does not touch the queue. The claim takes none of a disabled sender's
  deliveries, and the sweep cancels and refunds them within about 30 seconds. R-INV-10, point 5, is worded so.

### H-21 No per-address number for sends
- **Decided 2026-12-05.** 1,200 a minute per address, counted apart, as for other calls (R-INV-33).

### H-22 The `worker/` part needed a test tier
- **Decided 2026-12-05.** It uses the tier `web/` uses (a fake controller, injected). The architecture profile
  changed only by the `worker/` part the owner approved.

### H-23 A realm made earlier has no `doorman-callbacks` client
The realm file is read only when the realm is first made.
- **Decided 2026-12-05:** the local realm is made again; there is no data to carry over. **The build did not wipe the
  owner's local data**: it ran on a throwaway stack. Before the new code runs on older local data, the local volumes
  must be removed once (guide, `operators.md`, "A `.env` and realm made before callback tokens"). An app registered
  before this feature has no callback scope, and nothing adds one: deliveries to it would wait and expire. With no
  deployment and no data kept, no such app exists.

### H-24 A publish's credits come back by the sweep, not with the status change (differs from the spec)
The spec: "The take, the delivery rows and (for a refund) the status change are one Postgres transaction." That is
true for a job. For a publish the refund depends on all its copies, not on one status change, and the code leaves it
to the sweep.
- **The reading the code follows:** every 30 seconds the sweep looks for paid publishes not yet refunded whose
  copies are all `failed`, `expired` or `cancelled`, marks each refunded and gives the credits back, in one
  transaction. So the refund is up to about 30 seconds late, and waits for a dispatcher to run. It is still at most
  once and never above capacity (P-36). A publish with no copy left in the database is never refunded: its copies
  are the only evidence that none was delivered. That is reached only if refunds failed for 30 days.
- **Recommendation: accept** (Q1, Q2). To change it, the refund would move into the step that ends the last copy:
  a medium change, with more locks held in the claim.

### H-25 A refund goes to a balance by its name (not in the spec)
The spec: "The balance was deleted meanwhile: nothing to return to; dropped." It does not say what happens if a
balance of the same name exists again by then.
- **The reading the code follows:** a balance is its name. A refund goes to the sender's balance of that name as it
  is at that moment; so one deleted and made again receives it, up to its capacity. The app controls its own
  balances and could `give` itself the same, so nothing is gained. No test pins this case.
- **Recommendation: accept** (Q3). To change it, each charge would keep a stamp of the balance it came from.

### H-26 The spec's claim step does not describe pacing (the spec is silent)
The spec's step 4 says only "takes the pace, if any", and its table says "Short: the delivery waits (not an
attempt) and may expire". It does not say what a waiting delivery does to those behind it. Built to the letter, one
paced endpoint without credit would have held back the receiver's other deliveries.
- **The reading the code follows:**
  1. Deliveries are still taken oldest first.
  2. Before anything is locked, the claim reads the receiver's pace balances once and shares out the credits they
     hold among the oldest paced deliveries.
  3. A delivery left without a credit makes **every due delivery of its route** (same kind, sender and name, to this
     receiver) wait together: until the balance would hold a credit again, or 60 seconds when it never would by
     itself. No attempt is counted. So a route keeps its order, and never blocks the others.
  4. The claim then **reads on** to the next due deliveries, until its places are filled or nothing more had to
     wait.
  5. Only then are the credits taken, under the balance's lock. A delivery found short only at that point (another
     call took the credit in between) **waits alone**, not with its route.
  6. Each attempt takes 1, a retry too. A pace that names no existing balance does not pace. A waiting delivery may
     expire. A credit taken is not given back if the attempt fails (P-36).
- Tests: relay/application/test_claim_deliveries ·
  test_a_short_pace_makes_every_due_delivery_of_each_short_route_wait(),
  test_the_claim_keeps_looking_past_short_routes_and_shares_the_credits_once(),
  test_a_paced_route_is_served_first_in_first_out(),
  test_a_paced_backlog_does_not_starve_the_receiver_s_deliveries_to_an_endpoint_without_a_pace(),
  test_a_delivery_short_of_its_pace_waits_with_no_attempt_counted(), test_a_retry_takes_one_again(), "a pace that
  names no balance does not pace"; relay/application/test_sweep_queue ·
  test_a_paced_delivery_that_waits_past_its_max_wait_expires(). The delivery that waits alone has no test of its own.
- **Recommendation: accept, and add these six points to the spec's claim step** (Q4).

### H-27 A delivery put back after a lost lease is due at once (differs from the spec)
The spec gives the retries their waits (10 seconds, 1 minute, 5 minutes, 30 minutes, 2 hours) and says the lost
attempt "counts as one of the six". It does not say when the next attempt comes.
- **The reading the code follows:** the delivery is `pending` and due at once; the lost attempt counts. The lease
  (60 seconds) has already been waited out. So a receiver that makes dispatchers die could be tried six times within
  a few minutes, not over 2 hours 36 minutes.
- **Recommendation: accept** (Q5). To change it: one line, giving the put-back delivery the wait of its attempt
  number.

### H-28 An attempt can take about 13 seconds, not 10 (differs from the spec)
The spec: "anything but a 2xx within 10 seconds (3 to connect)".
- **What the code does:** the name is looked up first, for at most 3 seconds; then the post has 3 seconds to connect
  and 10 in all, a slow answer included. So the worst case is about 13 seconds from start to result. The 10-second
  rule holds for the post itself. Nothing else depends on it: the lease is 60 seconds. Tests:
  relay/adapters/test_http_callbacks · test_an_attempt_has_3_seconds_to_connect_and_10_in_all(),
  test_an_attempt_past_its_whole_time_is_none(), test_a_name_that_takes_too_long_to_resolve_is_not_called().
- **Recommendation: accept, and say "10 seconds for the call, after at most 3 to look the name up"** (Q6). To change
  it, the lookup's time would be taken off the 10.

### H-29 A cancel and a publish write their log lines inside the request (the spec is silent)
The spec says the lines are written "as a delivery's result is written", which a dispatcher does. A cancel and a
publish's skips happen in an app's request, with no dispatcher involved.
- **What the code does:** each writes all its lines in one push before it answers, waiting at most about 2 seconds
  at each step of the push (connecting, sending, reading), so a few seconds at worst when Loki is slow. The cancel or
  the publish is already written by then and is not undone; lines Loki does not take are lost. A review noted that an
  error of an unexpected kind in the push (not a network error) is not caught; it is on the list for the final
  pass.
- **Recommendation: accept** (Q7). The other way is to hand the lines to the dispatcher, which needs a place to keep
  them.

### H-30 A `spend` above the balance's capacity answers 402 (not in the spec)
`credits.take` of more than the capacity is a 422. The spec does not say what a send does when its `spend`, times
its targets, is more than the balance can ever hold.
- **The reading the code follows:** it is a short balance that never fills: 402 with no `Retry-After`. Tests:
  relay/application/test_send_jobs · "more than the capacity is short for good", "three jobs asking more than the
  capacity in all".
- **Recommendation: accept** (Q9). To change it to 422: one mapping.

### H-31 Only sends and publishes are counted apart (the spec is silent)
The spec's table counts "sends and publishes" apart at 600 a minute. It gives no number for the other queue calls.
- **The reading the code follows:** subscribing, unsubscribing, listing subscriptions, and reading, listing and
  cancelling deliveries count with the app's ordinary calls (600 a minute per app, 1,200 per address, shared with
  its changes to members, items and grants). A list counts once for each distinct entry (R-INV-33). So an app that
  polls its deliveries often uses up the room for its other changes.
- **Recommendation: accept** (Q10); the guide should say so. To change it: give delivery reads a kind of their own.

### H-32 What one app now learns of, or causes in, another (the spec is silent or brief)
All four are listed under R-INV-08, "Not covered, by design". Each reaches only an app that consented.
1. doorman writes delivery lines into the receiver's log stream, so a sender adds lines to another app's logs: fixed
   fields, never a payload, not counted against the allowance (Q13).
2. A sender an app accepts learns from a 429 that the app's queue is full (Q14).
3. The spec says the publisher is told "how many copies were made, not for whom". The publish answer does that. But
   the spec also lets a sender list what it sent, and each copy shows its receiver; so a publisher can see which of
   the apps it listed got a copy (Q14).
4. Each attempt at a paced endpoint spends the receiver's own credit, whoever sent the delivery.
- **Recommendation: accept all four.** To close the third, `to` would be left out of an event copy's record.

### H-33 The cost of one claim with thousands of short paced routes (found by review)
When one receiver has very many paced routes that are all short, one claim reads on through them and makes each
wait in turn. Measured during the build, on SQLite: about 2,500 short routes and 10,000 due deliveries took 3.5 to
6 seconds. On Postgres a transaction waits at most 5 seconds for a lock, so another call that waits on those
deliveries meanwhile, such as a cancel, could answer 503. An app reaches this only with its own consent to very many
senders or job names, all paced, so it mostly hurts itself.
- **Recommendation: change the code before release** (Q16): read the routes and make them wait in one statement.

### H-34 Small mismatches between the spec and the code
None changes a rule above. **Recommendation: accept each** (Q17); the guide should state the first five.
- A send names up to 100 target apps. The spec's "50 apps in any one list" is read as the lists of a definition.
- Only a call that went through is remembered under its `key`. A short `take`, and a send or a publish that was
  refused, leave no key: the same key sent again is tried anew. For credits, one key is one answer for the app,
  whether it was a `take`, a `give` or a `charge`.
- Expiry is the sweep's. A delivery past its `max_wait` is never taken for an attempt, but it reads `pending`, and
  can still be cancelled, until the next sweep: up to about 30 seconds.
- An endpoint that cannot be called (a name that does not resolve, or that resolves to an inner address) is a failed
  attempt and counts as one of the six. Only the first address of a name is tried. A receiver reachable only
  through NAT64 cannot be called.
- A subscription whose publisher no longer lists the app stays, counts towards the 200, and is not marked in the
  list of subscriptions.
- The number waiting for a receiver can pass a cap by the few deliveries that come back from an attempt (R-INV-33).
- A sender disabled between the door and the send may be told 404 where 401 was due, because the targets are checked
  first.
- In a round, receivers past the 100th oldest wait behind 100 older ones for which Keycloak gives no token. And a
  dispatcher with no free thread puts back no lost lease in that round, so "within 60 seconds" can be a few seconds
  more.
- `deliveries.verify` takes any text as `kind`, and allows no difference between the app's clock and Keycloak's.
- The names of a publish's skipped subscribers are kept with the publication for 30 days; no route shows them.
