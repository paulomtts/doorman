# Proposed rules: what is still open

**Approved, 2026-12-05.** The owner approved every rule and every rewording this page held before the queue and
credits: P-01 to P-33 are approved rules in `invariants.md` (sections H to M, under the same numbers), and the
rewordings R-INV-05, 08, 15, 17 to 20, 27 to 29, 32 to 34, R-X2, R-X3, R-A9 and R-A10 are applied there to the rules
they reworded.

**Waiting for the owner's approval of the words, 2026-12-06.** The queue and credits
(`docs/superpowers/specs/2026-12-05-queue-and-credits-design.md`, "Rules, profile and deployment") are built. They
reword ten approved rules (nine INV rules and P-31) and two assumptions, and add five rules. The words are in
"Proposed 2026-12-05: the queue and credits" below: R-INV-06, 07, 08, 10, 11, 25, 32, 33, 37, R-P-31, R-A9, R-A10 and
P-34 to P-38. Every one is **proposed, not approved**: nothing is applied to `invariants.md`, and no proof is
written, until the owner approves the words. The owner answered all twelve questions this page asked on 2026-12-06:
ten kept the code as it was, and two changed it (consent is read again just before each post; a cancel and a
publish's skip do not wait on the log server). The rules below say what the code does after those two changes. No
question is open; that section begins with the list of what was decided.

What else is here: the holes and contradictions found while mapping (H-1 to H-9), each with its status; the places
where writing the proofs showed the code doing less than an approved rule says (H-10 to H-14); and the places where
the queue and credits read or differ from their design (H-15 to H-36). Row IDs (LS-…, CE-…) are those of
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

---

## Proposed 2026-12-05: the queue and credits

**Every entry in this section is proposed, not approved.** Nothing here is applied to `invariants.md` and nothing
here is proved. The words say what the code and its tests do at the commit this page was written against, not what
the design says; where the two differ, a hole (H-15 to H-36, at the end of this page) says so.

Test file names are under `tests/` (`relay/` is `tests/modules/relay/`, `credits/` is `tests/modules/credits/`,
`apps/` is `tests/modules/apps/`, `web/` is `tests/web/`, `worker/` is `tests/worker/`, `kernel/` is
`tests/kernel/`); `sdk/` is `clients/python/tests/`. A name with `()` is a test of the file named before it. A name
in double quotes is a row (`id=`) of a table test in that file. **Live** means a check of `deploy/e2e.py`, by its
text; it needs the running stack with Postgres and two dispatchers. The other tests run on SQLite with fakes, where
no two transactions really run at once.

### Decided by the owner, 2026-12-06

Fifteen decisions, all in the design and all in the rules below. Three were made before this page was rewritten;
twelve answer the questions this page asked (Q1 to Q12, kept here under their numbers). No question is open.

**Decided first, the same day:**

- **Storage.** A payload is removed by the statement that makes its delivery final. The record stays 30 days
  (R-INV-37).
- **What a publisher sees.** A publisher may see which apps got a copy: each copy's receiver in the list of what it
  sent, and the subscriber's name in the publisher's own log lines, the skip's line included. The answer to a publish
  still gives numbers only (R-INV-08, P-34).
- **Refunds.** A late refund to a balance that was deleted and made again under the same name lands in the new one,
  never above its capacity (P-36).

**The twelve questions. Ten were answered yes: the code stays as it was.**

- **Q1, yes.** The credits of a publish that reached nobody come back by the sweep, about 30 seconds after its last
  copy ended; and never, if no refund could be made for 30 days and the copies were deleted. (P-36, H-24)
- **Q2, yes.** When a paced endpoint's balance has no credit left, every due delivery that balance paces waits
  together, whoever sent it, while the receiver's other deliveries go ahead. (H-26, H-33)
- **Q3, yes.** After a dispatcher dies during an attempt, the delivery is tried again as soon as its lease has run
  out, without the usual retry wait. (P-38, H-27)
- **Q4, yes, with its wording.** An attempt is 10 seconds for the call, after at most 3 to look the name up: about
  13 seconds at most. (H-28)
- **Q6, yes.** A `spend` larger than the balance can ever hold answers 402 with no time to come back, not 422.
  (H-30)
- **Q7, yes.** The light calls (credit calls; reading, listing and cancelling deliveries; listing subscriptions) are
  checked at the door only. The delivery and subscription calls, subscribing and unsubscribing included, are counted
  with an app's ordinary calls; credit calls keep their own count. (R-INV-10, R-INV-33, H-31)
- **Q8, yes.** doorman writes its own lines about a delivery into the log streams of both apps, and a skipped
  subscriber is told well enough by such a line. A line the log server does not take may be lost. (R-INV-08,
  R-INV-11, P-34, H-16, H-32)
- **Q9, yes.** After consent is withdrawn, the waiting deliveries are cancelled by the next claim or sweep, about 30
  seconds later, and stay if consent is given back in between. (R-INV-25)
- **Q11, yes.** While Keycloak does not answer a token request, the claim round ends there; when Keycloak refuses a
  token, that receiver's deliveries wait 60 seconds. (P-38, H-36)
- **Q12, yes.** Every small difference listed under H-34 is accepted as it is, and the guide states the first five.
  (H-34)

**Two were answered no, and the code changed for each.**

- **Q5, no.** A cancel, and a publish that skips a subscriber, answer without waiting on the log server. Each
  stores, in the transaction that makes its change, which delivery or publication a line is due for, in a table of
  its own (`outcome_lines`); a dispatcher's sweep takes those rows and writes the lines, within about 30 seconds.
  The API writes no line about a delivery. As Q8 allows, such a line may still be lost. (R-INV-11, H-29)
- **Q10, no.** Reading consent once in the claim round is not enough. The consent, the subscription, the endpoint's
  address, and whether the sender and the receiver are enabled are read again just before each post, and a post that
  is no longer allowed is not made. The round's bounds (at most 100 receivers, no new one after 5 seconds) stay.
  (P-34, P-38, H-35)

### Rewordings of approved rules

#### R-INV-06 A failed registration leaves nothing usable (outgrown)
**Proposed, not approved.** What changes: registration now also makes a client scope in Keycloak, `callback-<app>`.
- **Given** a registration that fails at any step. **Then** doorman, Keycloak and the registration token are as they
  were before it began: it stored no app, a Keycloak client it made is deleted, **the callback scope `callback-<app>`
  it made is removed**, and the token is unused again. If the name was taken (RG-3, RG-4), the app or client that
  holds it is still there.
- **From:** design, "Security" ("removes it if registration fails (INV-06)").
- **Code:** `RegistrationService._create`, `_undo`; `KeycloakIdentity.add_callback_scope`, `remove_callback_scope`.
  The exceptions INV-06 already lists stay, and there is **one more**: when the scope cannot be removed, the client
  and the store still go and the name is free, but the scope stays in Keycloak. The next registration of that name
  deletes it and makes it again, so its audience is the new app.
- **A scope left behind is not usable by an app:** only the `doorman-callbacks` client may ask for it (R-A10), only
  the dispatcher holds that client's secret, and the dispatcher asks for a token only for a receiver that exists and
  is enabled.
- **Disabling an app leaves its callback scope in place:** nothing removes it (H-34). Nothing is delivered to a
  disabled app (R-INV-10), and an enable needs no scope made again.
- **Tests:** apps/application/test_register · test_a_registration_makes_the_apps_callback_scope(),
  test_a_registration_that_fails_after_the_scope_was_made_removes_it(),
  test_the_scope_cannot_be_made_leaves_no_app_and_the_token_unused(),
  test_a_scope_that_cannot_be_removed_still_lets_the_client_and_store_go(); apps/adapters/test_keycloak_identity ·
  test_a_scope_left_over_from_a_failed_clean_up_is_made_again(), test_a_removed_scope_is_unlinked_and_deleted();
  relay/application/test_claim_deliveries · test_no_token_is_asked_for().
- **Live:** "a registration that fails once its callback scope is made answers 503", "no callback scope of the name
  is left".
- **Needs:** A7, A8, that Keycloak answers the clean-up calls and the create, and that Postgres answers the release.

#### R-INV-07 The app is always the one the token names (contradicts)
**Proposed, not approved.** What changes: "Nothing in a request can name another app" is no longer true.
- **Given** an admitted app A. **When** it sends any path or body. **Then** the app that acts is A, from the token
  only. A is the app whose definition, members, items, grants, balances, subscriptions and sent deliveries the call
  reads or changes, the app whose log stream a push is stored under, the sender of a job and the publisher of an
  event. A request may name another app in two places: the **target** apps of a send, and the **publisher** in the
  name of an event to subscribe to or unsubscribe from (`<publisher>.<event>`). Naming one gives nothing by itself: A
  reaches it only as R-INV-08 says. A field that would name the sender, the publisher of a publish or the subscriber
  is refused (422), not ignored.
- **Apart from doorman's own lines (R-INV-11), no call of A's writes to another app's log stream.**
- **From:** design, "Calls" ("The sender is the app the token names, never a field of the body") and "Rules".
- **Code:** `app/web/routes/relay.py` (`known_fields`, the bodies' `extra="forbid"`), `app/web/routes/credits.py`:
  every command is built with `caller.app`. `spend` names balances of the sender only; a `pace` names a balance of
  the receiver only.
- **Tests:** web/routes/test_relay · test_the_sender_is_the_app_the_token_names(),
  test_the_publisher_and_subscriber_are_the_app_the_token_names(),
  test_a_publisher_named_in_the_body_is_refused_by_name(), test_a_request_becomes_exactly_that_command();
  web/routes/test_credits · test_the_caller_is_the_app_the_token_names(); relay/application/test_send_jobs · "only
  the sender's own balance is spent from"; relay/application/test_claim_deliveries ·
  test_each_paced_attempt_takes_one_from_the_receiver_s_balance_only().
- **Needs:** A1.

#### R-INV-08 No app reads or changes another app's roles, members, items, grants, definition, logs, balances, deliveries or subscriptions (outgrown)
**Proposed, not approved.** What changes: balances, deliveries and subscriptions join what is each app's own. Apps
now reach each other, only with the consent of the app that is exposed. **The approved rule says B's log stream is
what it would have been without A. That is no longer so**, and the rule now says exactly what A can add to it.
- **Given** apps A and B. **When** A makes any sequence of calls. **Then**:
  - B's definition, its members' roles in B, B's items and grants, the answers to B's checks and B's subscriptions
    are what they would have been without A. A role in A means nothing in B. A's rate-limit counts are its own.
  - No call of A's reads B's balances, B's subscriptions, the deliveries B sent or B's log stream, and none can name
    them.
  - B's log stream holds no line that A pushed (INV-35).
- **One app reaches another in two ways only**, each with the consent of the app that is exposed (P-34): a job that
  B's definition says it accepts from A, and an event whose publisher's definition lists the subscriber. doorman then
  posts to one of B's own declared endpoints.
- **What A can cause in B, and only where B consented:**
  - **Posts** to B's endpoints (P-34). Each tells B the sender's name, and its payload is whatever A chose to send
    (R-INV-32).
  - **Waiting deliveries.** A can keep up to 1,000 deliveries waiting for B; all senders together 10,000. Past that,
    sends to B answer 429 and publishes skip B (R-INV-33, P-34).
  - **Credits of B's.** Each attempt at a paced endpoint takes 1 from B's own balance of that name, whoever sent the
    delivery. B chose this when it declared the pace.
  - **Lines in B's log stream.** doorman writes its own line when a delivery from A to B becomes final, and when a
    publish of A's skips B (R-INV-11). The fields are fixed: IDs doorman made, the status, the number of attempts,
    the HTTP status, and the names of the two apps and of the job or event, which B's own consent named when the
    delivery was accepted. Never a payload, and no text A is free to choose. The lines are not counted against B's
    log allowance (the owner's decision, 2026-12-06).
- **A sender cannot tell "no such app" from "not allowed".** A send to an app that does not exist, that does not
  accept that job name, or that does not accept it from A gets one and the same 404; so does a subscription to an
  event that does not exist or that A may not hear. One refused target refuses the whole send.
- **What an accepted sender learns of B.** A sender B accepts learns from a 429 that B's queue is full, or that it
  has itself 1,000 waiting there. An app B does not accept gets the 404 first and learns nothing.
- **What a publisher learns of its subscribers** (the owner's decision, 2026-12-06). The answer to a publish gives
  numbers only (`copies`, `skipped`). The publisher can list the deliveries it sent, and each copy shows the app it
  goes to and its status. Its own log lines name the subscriber too: one for each copy that became final, and one
  for each subscriber that was skipped. So a publisher sees which of the apps it listed subscribed, got a copy, or
  were skipped for a full queue. It sees nothing else of their subscriptions.
- **A sender reads and cancels only what it sent.** Another app's delivery ID answers as one that does not exist.
- **A receiver has no call that reads what is sent to it.** It learns of a delivery when the delivery arrives, and
  from doorman's line in its own log stream when the delivery becomes final. That line is also written for a
  delivery that never arrived (expired, cancelled, or failed without reaching it), and for a publish that skipped it.
- **From:** design, "Calls", "Security" and "Rules"; the owner's decision of 2026-12-06 on what a publisher sees.
- **Code:** every balance, subscription and delivery is keyed by its app; the sender is part of every read and
  cancel. `SendingService.send`, `read`, `list`, `cancel`; `DbQueue.get`, `page`, `cancel`, `_full`;
  `SubscriptionService.subscribe`; `LokiOutcomes.record`, `skipped`.
- **Tests:** relay/application/test_send_jobs · "no such app", "the app does not take that name", "the app does not
  take it from this sender", "one bad target refuses the whole list"; web/routes/test_relay ·
  test_every_refusal_of_a_target_reads_the_same(), "no such event, or not let to hear it",
  test_a_publisher_is_told_counts_and_never_who(); relay/application/test_subscribe · "an event the publisher does
  not list the app for", "an event the publisher does not declare", "a publisher that does not exist";
  relay/application/test_read_deliveries · "another sender's ID is unknown"; relay/application/test_list_deliveries ·
  "only what the app sent"; relay/application/test_cancel_deliveries · "another sender's is not";
  relay/application/test_list_subscriptions · "the app's own only"; relay/adapters/test_db_queue ·
  test_get_returns_only_what_the_sender_sent(), test_a_sender_cancels_only_its_own_pending_rows_once();
  relay/application/test_unsubscribe · test_only_the_events_named_are_removed_and_only_the_caller_s();
  credits/application/test_take_credits · test_another_app_s_balance_of_the_same_name_is_untouched();
  credits/adapters/test_db_balances · test_two_apps_may_use_the_same_key_and_the_same_name();
  relay/adapters/test_loki_outcomes · test_a_final_status_is_one_line_for_the_sender_and_one_for_the_receiver(),
  test_skips_are_one_push_of_each_line_to_the_publisher_and_to_its_subscriber().
- **Live:** "another app cannot read the balance", "the subscriber cannot read the copy", "a send to no such app, and
  one to an app that does not accept the name, read the same 404", "an app not listed, and an event that does not
  exist, read the same 404", "deliveries.list(publication=) shows the copy to the publisher", "the skip is in the
  publisher's and the subscriber's logs".
- **Needs:** A1, A10.
- **Not covered, by design:** the old list stays (shared accounts, per-address counters, one space of names and
  titles).

#### R-INV-10 Nothing admitted on an old token changes anything after a cut-off or a disable (outgrown)
**Proposed, not approved.** What changes: the new calls do not take the app's lock, so each is given its own, weaker
promise, written out below. The promise for roles, memberships, items, grants and the definition stays as it is.
- **Given** a disable, a secret renewal or a re-enable that has returned after holding the app's lock. **Then**, as
  today, no role, membership, item, grant or definition of that app changes through doorman on a token issued at or
  before the cut-off; and after a disable, none at all until an enable succeeds. For the queue and credits:
  1. **A send, a publish, a subscription and an unsubscription** read the app again inside the call, just before
     they write, and are refused (401) if it is disabled or the token is not newer than the cut-off. A call that is
     refused for another reason first gets that answer instead: a body that is not valid (422, 413), and for a send
     a target that does not accept it (404). Nothing is queued either way. The read takes no lock and is not in the
     write's transaction: one that passed it may still be written if the disable or the cut-off lands in that
     moment, as a log push may (X9).
  2. **Credit calls, and reading, listing and cancelling deliveries, and listing subscriptions**, are checked at the
     door only. One admitted just before a disable or a cut-off may be done just after it (the owner's decision,
     2026-12-06).
  3. **The same `key` sent again** within 24 hours gets the first answer before the app is read again. It queues,
     charges and takes nothing.
  4. **A secret renewal cancels nothing.** A delivery accepted before it is still delivered after it.
  5. **After a disable**, a claim round that reads the sender after the disable takes none of its waiting deliveries
     for an attempt: it cancels those it meets. The sweep cancels the rest and gives back what the jobs spent. A
     dispatcher sweeps when it starts, and then 30 seconds after its last sweep ended; so this is done within about
     30 seconds, plus the time a sweep takes. **A delivery already claimed is not posted** if the disable is
     committed before the dispatcher reads the sender again, which it does just before each post (P-34): it goes
     back to wait, that attempt not counted, and the next claim or sweep cancels it. **A post that has begun is
     finished.** If it fails, its delivery waits again like any other (or is `failed`, if that was the sixth
     attempt), and the next claim or sweep cancels it. An event's copies are cancelled the same way, and their
     publish is refunded as P-36 says.
  6. **Nothing new is sent to a disabled receiver.** Its deliveries wait, and may expire. A delivery claimed before
     the receiver was disabled is not posted if the disable is committed before the read made just before the post:
     it waits with the others, that attempt not counted, and is not cancelled. A post that has begun is finished; if
     it fails, its delivery waits with the others.
  7. **A disabled app's balances and subscriptions are kept.** A refund still reaches a disabled app's balance.
- **From:** design, "How the features meet" (a disabled sender, a secret renewal, a disabled receiver) and "Rules".
- **Code:** `SendingService.send`, `publish`; `SubscriptionService._current`; `Peer.require_current`;
  `DeliveryRules.endpoint`; `DispatchService.claim`, `deliver`, `_allowed`, `sweep`; `DbQueue.release`;
  `Dispatcher.run`. The credits routes and the routes
  that read, list and cancel deliveries pass no token time to their controllers. In a send the targets are checked
  before the sender is read; no test pins that order.
- **Tests:** relay/application/test_send_jobs · "a sender disabled since its token was checked", "a token from the
  second of the cut-off", "a token after it", "the same key after the target withdrew its consent answers the first";
  relay/application/test_publish_event · "a disabled publisher", "a publisher cut off", "the key is looked up before
  anything else is read"; relay/application/test_subscribe · "a disabled caller", "a caller cut off";
  relay/application/test_unsubscribe · "a disabled caller", "a caller cut off"; web/routes/test_relay · "the sender
  is refused"; relay/application/test_claim_deliveries ·
  test_a_job_that_lost_its_consent_is_cancelled_and_recorded_not_delivered(), "the sender is disabled", "a disabled
  receiver is skipped", "a receiver disabled after it was listed is skipped", "of a disabled receiver, to wait";
  relay/application/test_sweep_queue · test_a_disabled_sender_s_pending_deliveries_are_cancelled_and_refunded(),
  test_a_secret_renewal_cancels_nothing_a_delivery_accepted_before_the_cut_off_is_still_claimed(),
  test_a_disabled_receiver_s_deliveries_wait_and_expire_as_usual(),
  test_a_disabled_app_s_balances_and_subscriptions_are_kept(); relay/application/test_deliver_attempt · "the sender
  was disabled since the claim", "the receiver was disabled since the claim",
  test_a_delivery_no_longer_allowed_is_not_posted_and_waits_again_with_the_attempt_not_counted(),
  test_a_delivery_withheld_for_a_disabled_receiver_waits_and_is_not_cancelled(); worker/test_dispatcher ·
  test_the_sweep_runs_at_once_and_then_every_30_seconds().
- **Live:** "a disabled sender's send is refused", "a send on a token from before the renewal is refused", "the
  renewal cancels nothing: the waiting jobs are tried again", "within 45 seconds its waiting jobs are cancelled, as
  it reads once enabled", "and their credits are back", "a job sent to a disabled receiver waits with no attempt".
- **Needs:** A3, A6, and a dispatcher that runs (with none, a disabled sender's deliveries wait, are not sent, and
  are neither cancelled nor expired until one runs). Exclusions: X1, as today. A claim round reads each app once; a
  disable that lands during a round is seen by the read made just before each post, and by the next round. A
  disable committed after that read has begun does not stop the post: the name is looked up (at most 3 seconds) and
  the connection made after it. No live check covers a disable between the claim and the post.

#### R-INV-11 No log line is sent to Loki after a disable or a cut-off has landed (outgrown)
**Proposed, not approved.** What changes: doorman now writes lines of its own into apps' streams.
- **Given** a disable, a renewal or a re-enable that has written its flag or cut-off. **Then** no push **by the app**
  on a token issued at or before the cut-off, nor any push of a disabled app, is sent to Loki afterwards.
- **doorman's own lines are not the app's pushes, and are written whatever the app's state.** When a delivery
  reaches a final status (`delivered`, `failed`, `expired`, `cancelled`), doorman writes one line into the sender's
  stream and one into the receiver's (one line when they are the same app): ID, kind, name, sender, receiver, status,
  attempts, HTTP status. When a publish skips a subscriber, it writes one line into the publisher's stream and one
  into the subscriber's: publication ID, event, publisher, subscriber, "skipped", "queue full". Never a payload. A
  retry writes no line. The lines are not counted against either app's log allowance.
- **A line is written at most once, and may be missing.** The status change is committed first, then the line is
  pushed. A line is stamped with the time it is pushed, not the time of the change. The ways a line is lost, and
  nothing else changes in any of them:
  - Loki does not take it within about 2 seconds a step. doorman's own log then says that a line was lost, without
    its content.
  - The process dies between the change and the push; for a line a dispatcher took from the table below, between
    taking it and the push.
  - The database's answer to the change is lost. The change may stand, the step reads as failed, and no line is
    written for it. No test pins this case.
  - For the line of an app's cancel or of a publish's skip only: more than about 10,000 such lines wait unwritten,
    and the oldest is dropped; or the delivery or the publication it is about is no longer in the database (30 days)
    when it is taken.
- **Only a dispatcher pushes these lines. The API pushes none** (the owner's decision, 2026-12-06).
  - A dispatcher writes the lines of what it delivered or failed (one push for each, on the attempt's own thread), of
    what a claim cancelled or failed (one call for each receiver, inside the round, once that receiver's claim is
    committed), and of what the sweep expired or cancelled (one call for each step). A log server that is slow
    therefore slows a claim round and a sweep. It slows no request of an app's.
  - **An app's own cancel, and a publish that skips a subscriber, answer without waiting on the log server.** In
    the transaction that makes the change, the request stores one row for each delivery it cancelled, or one row for
    the publish, in the table `outcome_lines`. A row holds the ID of that delivery or publication and nothing else.
    Both are written or neither. The same `key` sent again stores no second row.
  - **A dispatcher writes those lines afterwards.** The first step of each sweep takes the rows, oldest first, 500 at
    a time and at most 10,000 in one sweep: it removes them in a transaction of its own, reads the deliveries and
    publications they name, and only then pushes the lines. So they are written within about 30 seconds, plus the
    time a sweep takes, while a dispatcher runs. A row is removed before its line is pushed: the line is never
    written twice, and is lost if the push fails. A row is taken by one dispatcher: only one sweeps at a time, and
    the rows are locked as they are taken, those another transaction holds being passed over.
  - **The table stays small.** It holds at most about 10,000 rows. A request that stores a row removes, in the same
    transaction, every row older than the newest 10,000, unwritten. So it does not grow while no dispatcher runs; a
    dispatcher that runs empties it whether or not Loki takes the lines.
  - Every push waits at most about 2 seconds at each step (connecting, sending, reading), and holds at most 1,000
    lines.
- **From:** design, "How the features meet" ("Logs", "The skip's log line") and "If something fails" ("Loki is
  down").
- **Code:** `LokiOutcomes.record`, `records`, `skipped`; `DispatchService.deliver`, `claim`, `sweep`, `_write_kept`;
  `DbQueue.cancel`, `_publish`, `_keep`, `lines`, `finish`; `LineRow`. `SendingService` is given no log server. The
  old part: LP-14, as today. On Postgres the table, its row locks and `alembic check` were not run for this change
  (SQLite only); the statement that takes the rows is looked at by a test.
- **Tests:** relay/adapters/test_loki_outcomes ·
  test_a_final_status_is_one_line_for_the_sender_and_one_for_the_receiver(),
  test_an_app_that_sent_itself_a_job_gets_one_line(), test_the_line_holds_its_fields_in_order(),
  test_a_line_loki_does_not_take_is_lost_and_nothing_raises(), test_a_final_status_s_push_waits_at_most_2_seconds(),
  test_many_deliveries_lines_are_one_push_to_each_sender_and_receiver(),
  test_many_deliveries_push_waits_at_most_2_seconds(), test_many_deliveries_lines_go_in_pushes_of_at_most_1000_lines(),
  test_skips_are_one_push_of_each_line_to_the_publisher_and_to_its_subscriber(),
  test_the_skips_of_several_publishes_are_one_push(), test_skips_go_in_pushes_of_at_most_1000_lines(),
  test_the_skips_push_waits_at_most_2_seconds(), test_a_skip_s_line_loki_does_not_take_is_lost_and_nothing_raises();
  relay/application/test_sweep_queue ·
  test_every_final_status_is_recorded_once_for_both_apps_and_never_the_payload(),
  test_each_expired_and_cancelled_delivery_is_recorded_once(),
  test_what_a_failed_sweep_already_made_final_is_recorded(),
  test_the_sweep_expires_and_cancels_in_steps_each_recorded_in_one_call(),
  test_the_sweep_writes_once_the_lines_a_cancel_and_a_publish_s_skip_left_for_it(),
  test_the_lines_kept_are_written_500_at_a_time(),
  test_a_sweep_writes_no_more_lines_than_may_be_kept_and_leaves_the_rest_to_the_next(),
  test_a_busy_sweep_writes_no_line_and_leaves_them_kept(),
  test_the_lines_kept_are_written_before_the_sweep_s_other_steps_so_a_later_failure_loses_none(),
  test_lines_that_cannot_be_taken_are_left_kept_and_the_sweep_is_unreachable();
  relay/application/test_deliver_attempt · test_a_final_status_is_recorded_once(), test_a_retry_is_not_recorded();
  relay/application/test_cancel_deliveries ·
  test_a_cancelled_delivery_has_one_line_kept_for_a_dispatcher_and_the_request_writes_none(),
  test_every_delivery_a_cancel_stops_has_a_line_kept_and_the_request_waits_on_no_log_server(),
  test_a_cancel_that_stops_nothing_keeps_no_line(); relay/application/test_claim_deliveries ·
  test_what_one_receiver_s_claim_made_final_is_recorded_in_one_call(),
  test_a_claim_whose_commit_fails_hands_out_and_records_nothing_of_it(); relay/application/test_publish_event ·
  test_one_subscriber_s_queue_full_skips_only_it_and_keeps_one_line_for_a_dispatcher(),
  test_the_same_key_again_after_a_skip_answers_the_first_and_keeps_no_second_line(),
  test_a_publish_with_no_skip_keeps_no_line(); relay/adapters/test_db_queue ·
  test_a_cancel_keeps_a_line_for_each_delivery_it_stopped_and_for_no_other(),
  test_a_cancel_and_its_lines_are_one_transaction(),
  test_a_publish_keeps_one_line_when_it_leaves_a_subscriber_out_and_none_when_it_does_not(),
  test_a_publish_and_its_line_are_one_transaction(),
  test_lines_hands_each_line_out_once_oldest_first_and_keeps_none_it_handed_out(),
  test_a_line_whose_delivery_or_publication_is_gone_is_dropped(),
  test_lines_passes_over_the_rows_another_transaction_holds(),
  test_no_more_lines_are_kept_than_may_be_and_the_oldest_are_dropped_unwritten(),
  test_a_line_holds_no_payload_only_what_it_is_about().
- **Live:** "the sender's and the receiver's logs each hold one line for the delivery, delivered", "no line in either
  log holds the payload", "the skip is in the publisher's and the subscriber's logs", "the cancel's line is written by
  a dispatcher afterwards, once". The last was added with this change and has not been run; the skip's check now
  waits 75 seconds, not 30.
- **Needs:** A3, and for the lines of a cancel and of a skip a dispatcher that runs. Exclusion: X9, as today.

#### R-INV-25 An update never removes what is in use (contradicts)
**Proposed, not approved.** What changes: taking consent away is allowed, and ends what waited because of it.
- **Given** an accepted update. **Then**, as today, no role that disappeared was held by anyone; every granted
  (type, role) pair still has the role permitting something on that type; every registered item's type is still
  declared; and users, items and grants are as before.
- **Consent may be removed.** An update may remove a job name from `accepts`, an app from a job's `from_apps`, an
  event from `publishes`, an app from an event's list, or an endpoint that only subscriptions name. It is not
  refused, whatever waits. Deliveries that waited because of what was removed are cancelled, and what the jobs among
  them spent is given back: by a claim that meets them, or by the next sweep; so within about 30 seconds, plus the
  time a sweep takes, while a dispatcher runs (the owner's decision, 2026-12-06: not at once). A delivery already
  claimed is not posted if the removal is committed before the dispatcher's read just before the post (P-34): it
  goes back to wait, that attempt not counted, and is then cancelled the same way. A post that has begun is
  finished; if it fails, its delivery waits again and is then cancelled the same way. If the consent is put back
  before a claim or a sweep looks, the delivery is not cancelled.
- **One removal is refused:** a definition whose `accepts` names an endpoint the same definition does not declare
  (422). So an endpoint that a job name still points at cannot be removed alone; removed together with those job
  names, or with the job names pointed elsewhere, it can. A waiting delivery goes to wherever its job name or its
  subscription points when it is claimed. If that address is no longer the one declared just before the post,
  nothing is posted to the old one: the delivery goes back to wait, and the next claim sends it where it points
  then.
- **Unsubscribing** is the same from the subscriber's side: the copies still waiting are cancelled by the next
  claim or sweep.
- **From:** design, "What an app declares" (last point) and "Rules".
- **Code:** `Definition._check_accepts`; `DeliveryRules.endpoint`; `DispatchService._addressed`, `_allowed`, `sweep`.
  The old part: UP-6 to UP-8, UP-11.
- **Tests:** apps/application/test_update · "an update that removes an endpoint an accept still names is invalid";
  apps/domain/test_definition · "an accept pointing at no declared endpoint"; relay/application/test_sweep_queue ·
  "jobs of a withdrawn from_apps entry are cancelled", "jobs of a removed job name are cancelled", "jobs to a removed
  endpoint are cancelled", "copies whose subscription was removed are cancelled", "copies whose subscriber was taken
  off the publisher's list are cancelled", "event copies with consent wait";
  relay/application/test_claim_deliveries ·
  test_a_job_that_lost_its_consent_is_cancelled_and_recorded_not_delivered(), "the receiver no longer accepts it from
  the sender", "the endpoint is gone", test_an_event_copy_that_lost_its_consent_is_cancelled_and_recorded(), "its
  subscription was removed", "its subscriber was taken off the publisher's list", "its endpoint is gone", "the
  publisher no longer declares the event"; relay/application/test_publish_event · "a subscriber whose endpoint is
  gone gets no copy"; relay/domain/test_delivery · "not to an endpoint the receiver no longer declares";
  relay/application/test_deliver_attempt ·
  test_consent_withdrawn_between_the_claim_and_the_post_stops_the_post_and_the_next_claim_cancels_and_refunds(),
  test_a_delivery_withheld_is_delivered_as_the_same_attempt_once_consent_is_back(), "the receiver no longer takes it
  from the sender", "the subscription was removed", "the endpoint's address changed since the claim", "the job now
  goes to another endpoint".
- **Live:** "within 45 seconds the waiting copy is cancelled".
- **Needs:** A5, A6, and a dispatcher that runs. Narrowing a role people hold app-wide (UP-12) stays allowed.

#### R-INV-32 An app learns nothing about accounts that are not its members (outgrown)
**Proposed, not approved.** What changes: one sentence is added; the rest stays.
- **Added:** "The queue checks no user and no permission. A payload is the sender's own data, passed on unread: it
  may carry a user ID of someone who is not the receiver's member. That is the sender's doing, not doorman's; a
  user ID names the same person in every app. doorman itself tells the receiver nothing about any account."
- **From:** design, "How the features meet" ("Users and permissions") and "Rules".
- **Code:** the relay module reads no account, role or grant; the payload goes on as the text that was sent. No test
  pins that it reads no account: it is the absence of any such call.
- **Tests:** relay/domain/test_delivery · test_the_body_carries_the_payload_as_it_was_sent();
  relay/adapters/test_db_queue · test_a_payload_is_stored_and_read_back_byte_for_byte();
  relay/application/test_claim_deliveries · test_the_body_holds_the_delivery_and_the_payload_as_sent().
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
- **Counted with an app's ordinary calls** (600 per app, 1,200 per address; the owner's decision, 2026-12-06):
  subscribing, unsubscribing,
  listing subscriptions, and reading, listing and cancelling deliveries. A list of events, and a list of delivery IDs
  to read or to cancel, counts once for each distinct entry.
- A list over a limit is refused whole, before anything is done. A list of more than 100 entries is refused once
  the call itself has been counted, and before its entries are.
- **A receiver's waiting caps.** A send is refused whole with 429, and nothing is queued or charged, when one of its
  targets already has 1,000 deliveries waiting from this sender, or 10,000 waiting in all. A publish is **never**
  refused for a full queue: it leaves out only the subscribers whose queue is full (P-34). Only deliveries that are
  `pending` count; one in flight or final does not. These refusals are made inside the call, after the checks and
  before anything is written, and carry no `Retry-After`. Such a 429 tells an accepted sender that the receiver's
  queue is full (R-INV-08).
- **From:** design, "Delivery" (the limits table), "Credits" (rate limit), "How the features meet" (calls with
  lists).
- **Code:** `app/web/dependencies.py` (`sending_app`, `crediting_app`, `per_entry`); `app/web/routes/relay.py`,
  `app/web/routes/credits.py` (`_counted`); `DbQueue._full`.
- **Tests:** web/test_dependencies · test_each_kind_of_caller_has_its_own_limit(), "credit calls from an address,
  before the token is read", "credit calls by one app"; web/routes/test_relay ·
  test_sends_are_counted_apart_and_once_for_each_target(), test_a_publish_is_counted_once_as_a_send(),
  test_a_send_over_the_limit_is_refused_whole(), test_a_list_of_ids_counts_once_for_each_id(),
  test_a_list_of_events_counts_once_for_each_event(), test_a_list_of_ids_over_the_limit_is_refused_whole(),
  test_a_list_of_events_over_the_limit_is_refused_whole(),
  test_reading_listing_and_cancelling_are_counted_as_calls(), test_listing_subscriptions_is_counted_once(),
  test_a_send_naming_more_than_100_apps_is_refused_before_it_is_counted_or_sent(),
  test_a_list_of_more_than_100_ids_is_refused_before_it_is_counted_or_sent(),
  test_a_list_of_more_than_100_events_is_refused_before_it_is_counted_or_sent(); web/routes/test_credits ·
  test_credit_calls_are_counted_apart_at_6000_a_minute(), test_a_list_counts_once_for_each_balance(),
  test_a_name_given_twice_is_counted_and_sent_once(), test_a_list_over_the_limit_is_refused_whole();
  relay/application/test_send_jobs · "1,000 already waiting from this sender", "10,000 waiting for the receiver",
  "what is no longer waiting does not count", test_a_send_to_a_full_queue_takes_nothing();
  relay/adapters/test_db_queue · test_one_full_receiver_refuses_the_whole_send(),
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
- **What is kept, so the title is not misread:**
  - A payload is stored in doorman's database only while its delivery is not final. The statement that makes the
    delivery `delivered`, `failed`, `expired` or `cancelled` removes the payload, so both happen or neither (the
    owner's decision, 2026-12-06). A delivery put back to wait for another attempt keeps it. No route returns a
    payload. The delivery's record, without payload, is kept 30 days.
  - A dispatcher keeps each callback token in memory and uses it again until 60 seconds before it ends.
  - The table of lines still to be written (`outcome_lines`, R-INV-11) holds the ID of a delivery or of a
    publication and nothing else: no payload, no token, no name.
- **P-31, added:** "Nor does a payload or a callback token appear in an error or a `repr` of the Python client; a
  refused delivery's error holds neither the token nor the body."
- **From:** design, "Security", "Delivery" ("A final status removes the payload") and "Anti-goals" ("a payload in a
  log").
- **Code:** by reading every logging call of the relay module, the credits module, `app/platform/callbacks.py`,
  `app/worker/dispatcher.py` and `app/bootstrap/dispatcher.py`: they log an error's type, a status code, an app's
  name or a delivery's ID. `DbQueue._made_final`, `finish`, `forget`. The sweep still removes a payload that a final
  delivery has; only a row made final by a version that kept payloads has one.
- **Tests:** relay/adapters/test_db_queue · test_the_change_that_makes_a_delivery_final_removes_its_payload(),
  test_a_delivery_put_back_to_be_tried_again_keeps_its_payload_for_the_next_attempt(),
  test_a_key_seen_again_after_its_job_is_final_returns_the_first_answer_and_stores_no_payload(),
  test_forget_removes_a_payload_a_final_delivery_still_has_records_after_30_days_and_keys_after_one(),
  test_a_line_holds_no_payload_only_what_it_is_about(),
  test_release_puts_an_attempt_that_was_not_made_back_to_wait_uncounted(); relay/domain/test_delivery · test_a_waiting_job_s_repr_never_shows_its_payload(),
  test_a_refusal_never_shows_the_payload(); relay/application/test_send_jobs ·
  test_a_send_s_repr_never_shows_its_payload(); relay/application/test_publish_event ·
  test_a_publish_s_repr_never_shows_its_payload(); relay/application/test_claim_deliveries ·
  test_an_attempt_never_shows_its_url_token_or_payload(); relay/adapters/test_keycloak_callback_tokens ·
  test_neither_the_secret_nor_a_token_shows_in_a_log_or_a_repr(),
  test_a_token_is_kept_for_its_receiver_until_a_minute_before_it_ends(); relay/adapters/test_http_callbacks ·
  test_neither_the_token_nor_the_body_nor_the_query_shows_in_a_log(); web/routes/test_relay ·
  test_a_payload_is_never_shown_in_a_refusal(), test_a_published_payload_is_never_shown_in_a_refusal();
  sdk/test_deliveries · test_no_token_or_payload_shows_in_the_error_or_the_repr(); sdk/test_jobs ·
  test_a_sent_job_shows_no_payload(), test_a_publish_refusal_is_a_doorman_error_without_the_payload().
- **Live:** "no payload, endpoint or query is in the dispatchers' logs", "no callback token is in the dispatchers'
  logs", "no job payload is in doorman's logs", "no event payload is in doorman's logs".
- **Needs:** nothing. An answer that refuses an unknown field names the field, as the older routes do; a field's name
  is not a payload.

#### R-A9, R-A10 (outgrown)
**Proposed, not approved.**
- **A9, added:** "An app that declares an endpoint checks, for every request to it, the callback token as the guide
  lists (`guide/jobs-and-events.md`, "Security"): RS256 signature by the realm's keys, issuer, expiry, `aud` exactly
  itself, `azp` equal to `doorman-callbacks`, `typ` equal to `Bearer`; or uses `deliveries.verify` of
  `clients/python`, which makes these six checks. The token does not seal the body and can be replayed to the same
  receiver until it ends (5 minutes): an app that must not act twice compares delivery IDs itself."
- **A9, tests:** sdk/test_deliveries · test_a_token_that_fails_any_of_the_six_checks_is_refused(),
  test_an_audience_listed_alone_is_this_app(), test_a_delivery_from_doorman_is_read(),
  test_headers_without_one_bearer_token_are_refused().
- **A9, live:** **Live:** "the other app refuses it", "doorman refuses it", "its headers and body pass
  deliveries.verify, the payload as sent".
- **A10, added:** "The `doorman-callbacks` client is as `deploy/keycloak/doorman-realm.json` has it: confidential,
  service account only, 'full scope allowed' off, `basic` its only default scope, 300-second tokens; its secret is
  held by the dispatcher alone. Each app's client scope `callback-<app>` is as registration made it: an optional
  scope of `doorman-callbacks` and of no other client, with one mapper that makes that app the audience. A realm made
  before 2026-12-05 has no such client until it is made again (H-23); registration then answers 503. A disabled
  app keeps its scope (H-34)."
- **A10, tests:** apps/adapters/test_keycloak_identity · test_a_callback_scope_carries_only_the_app_as_audience(),
  test_a_realm_without_the_callbacks_client_is_unavailable(); relay/adapters/test_keycloak_callback_tokens ·
  test_a_token_is_asked_for_as_doorman_callbacks_with_the_receiver_s_scope().
- **A10, live:** **Live:** "doorman-callbacks gets a token for the app's callback scope", "doorman-callbacks' token
  without a scope names no audience", "registration made the app's callback scope".

### New rules

#### P-34 Delivery only with consent
**Proposed, not approved.**
- **Given** a delivery doorman posts. **Then** it goes to an endpoint the receiving app declares in its own
  definition, at the address declared for it. And twice for that attempt, when it was claimed and again when the
  dispatcher read just before the post:
  - for a **job**, the receiver's `accepts` named that job and either the sender was the receiver itself or the
    receiver listed the sender for it;
  - for an **event's copy**, the publisher's `publishes` listed the receiver for that event, and the receiver held a
    subscription to it at one of its declared endpoints;
  - the sender was enabled, and so was the receiver.
- **Consent is checked when the call is made** (a send or a subscription without it is the 404 of R-INV-08) **and
  read again twice for every attempt**, never kept from the send. A waiting delivery that lost it is cancelled, not
  sent (R-INV-25). The address is read from the receiver's definition for each attempt and never comes from a
  request.
- **The read just before the post** (the owner's decision, 2026-12-06). A claim round reads each app once, and its
  attempts are handed out when it ends, a few seconds later. So, on the attempt's own thread and before anything is
  sent, the dispatcher reads from the database again: the sender, the receiver and, for an event's copy, the
  subscription, none of them kept from the claim. It posts only if all of this holds then: the sender is enabled;
  the receiver is enabled; the consent above is still there; and the endpoint the delivery goes to is still
  declared at the address it was claimed for. A withdrawal of consent, an unsubscription, a change of the address or
  a disable that is committed before these reads begin therefore stops the post.
- **A post that is no longer allowed is not made.** Nothing is sent. The delivery goes back to `pending`, due at
  once, and the attempt is not counted (P-38). Then, as for any waiting delivery: the next claim or sweep cancels it
  and gives back what a job spent, if it is still not allowed (R-INV-25); it is taken again, under the same attempt
  number, if it is allowed again by then; and one for a disabled receiver waits. A pace credit taken for the
  attempt is not given back (P-36).
- **If the read fails** (the database does not answer, or a stored definition cannot be read), nothing is posted
  and nothing is written. The delivery is left to its lease, and that attempt counts (P-38).
- **What is left between the read and the post.** The reads take no lock and are not one instant with the post:
  after them the endpoint's name is looked up (at most 3 seconds) and the connection made (at most 3 seconds). A
  change committed in that time does not stop the post. The outer bound is the lease: the time is read after these
  reads, and no post begins later than 45 seconds after its delivery was claimed. A round still lists at most 100
  receivers and visits no new one once 5 seconds have passed.
- **A publish** makes one copy for each subscriber that the publisher still lists, that still declares the
  subscription's endpoint, and whose queue has room. It is never refused for a full queue (the owner's decision,
  2026-12-05). A subscriber whose queue is full gets no copy of that publish, and nothing is kept for it to receive
  later. The others get theirs.
- **A skip is told in two ways** (the owner's decisions, 2026-12-06). The publisher's answer always carries
  `skipped`: how many subscribers were left out, not which. And doorman writes one line for each skipped subscriber
  into the publisher's log stream and into that subscriber's; the line names both apps, so the publisher's log says
  which subscriber was skipped. **The publish does not wait for that line.** It stores, in the transaction that
  writes the publish, that the line is due, and answers; a dispatcher writes it afterwards, within about 30 seconds
  while one runs (R-INV-11). **That line can be lost:** if Loki does not take it within about 2 seconds a step, or if
  more than about 10,000 such lines wait unwritten, it is gone, and the publish is not affected. So "never silently"
  holds for the publisher's answer always, and for the logs only when a dispatcher runs and Loki takes the line. The
  same `key` sent again returns the first answer, its `skipped` included, and stores no line again.
- A new subscriber gets only what is published afterwards. An event with no subscriber is accepted and makes no copy.
- **From:** design, "What an app declares", "Calls" ("A publish and a full queue", "What a publisher may see"),
  "Delivery" and "Rules"; the owner's decisions of 2026-12-05 (a publish and the waiting caps) and 2026-12-06 (what
  a publisher sees).
- **Code:** `Peer.takes`, `lets_hear`, `address`; `DeliveryRules.endpoint`; `SendingService.send`, `publish`;
  `SubscriptionService.subscribe`; `DispatchService.claim`, `_addressed`, `deliver`, `_allowed`, `_write_kept`;
  `DbQueue._publish`, `_keep`, `lines`, `release`; `LokiOutcomes.skipped`. `Attempt` carries the delivery's kind,
  sender and name, which the read before the post needs.
- **Tests:** relay/domain/test_peer · test_takes(), test_lets_hear(),
  test_a_job_whose_endpoint_is_not_declared_is_not_taken(); relay/domain/test_delivery · test_endpoint(),
  test_the_endpoint_of_an_event_s_copy(); relay/application/test_claim_deliveries ·
  test_a_job_that_lost_its_consent_is_cancelled_and_recorded_not_delivered(),
  test_an_event_copy_that_lost_its_consent_is_cancelled_and_recorded(),
  test_without_a_token_a_job_that_lost_its_consent_is_still_cancelled_and_recorded(),
  test_a_round_visits_no_further_receiver_once_5_seconds_have_passed(), "a disabled receiver is skipped";
  relay/application/test_deliver_attempt · "an attempt with 15 seconds or less of its lease left is not made", "the
  sender was disabled since the claim", "the sender is gone since the claim", "the receiver was disabled since the
  claim", "the receiver is gone since the claim", "the receiver no longer takes it from the sender", "the receiver
  no longer takes the job", "the endpoint is no longer declared", "the endpoint's address changed since the claim",
  "the job now goes to another endpoint", "an event's copy that still has consent", "the subscription was removed",
  "the subscription moved to another endpoint", "the publisher no longer lists the subscriber", "the publisher no
  longer declares the event", "the sender cannot be read", "the receiver cannot be read",
  test_a_delivery_no_longer_allowed_is_not_posted_and_waits_again_with_the_attempt_not_counted(),
  test_an_event_s_copy_whose_subscription_was_removed_since_the_claim_is_not_posted(),
  test_when_it_cannot_be_read_whether_the_delivery_is_still_allowed_nothing_is_posted_or_written(),
  test_a_stored_definition_that_cannot_be_read_before_the_post_posts_nothing_and_writes_nothing(),
  test_consent_withdrawn_between_the_claim_and_the_post_stops_the_post_and_the_next_claim_cancels_and_refunds(),
  test_a_delivery_withheld_is_delivered_as_the_same_attempt_once_consent_is_back(),
  test_a_delivery_withheld_for_a_disabled_receiver_waits_and_is_not_cancelled(),
  test_an_attempt_goes_only_to_the_address_read_just_before_the_post();
  relay/application/test_publish_event · "one copy for each subscriber", "a subscriber the publisher no longer lists
  gets no copy", "one subscriber's queue is full", "full from this publisher alone", "full in all", "every
  subscriber's queue is full", test_one_subscriber_s_queue_full_skips_only_it_and_keeps_one_line_for_a_dispatcher(),
  test_every_subscriber_s_queue_full_queues_nothing_and_keeps_one_line_naming_them_all(),
  test_the_same_key_again_after_a_skip_answers_the_first_and_keeps_no_second_line(),
  test_a_new_subscriber_gets_nothing_published_before_it_subscribed(); relay/application/test_sweep_queue ·
  test_the_sweep_writes_once_the_lines_a_cancel_and_a_publish_s_skip_left_for_it(); relay/adapters/test_db_queue ·
  test_a_publish_leaves_out_only_the_subscribers_whose_queue_is_full(),
  test_a_publish_whose_every_subscriber_is_full_is_kept_with_its_skips(),
  test_a_publish_keeps_one_line_when_it_leaves_a_subscriber_out_and_none_when_it_does_not();
  relay/adapters/test_loki_outcomes ·
  test_skips_are_one_push_of_each_line_to_the_publisher_and_to_its_subscriber(); web/routes/test_relay ·
  test_a_publisher_is_told_counts_and_never_who().
- **Live:** "it gets its copy while the full one is skipped", "the skip is in the publisher's and the subscriber's
  logs", "and tells nothing about who".
- **Needs:** A6, R-A10. **Limits of the rule:** consent is read without a lock. A post whose read just before it
  began before consent was withdrawn, or before a disable, is still made. No live check, and no test on Postgres,
  covers a change between the claim and the post: the tests run on SQLite with fakes. The same `key` sent again
  within 24 hours gets the first answer even if consent changed since; nothing new is queued. A delivery is
  at-least-once: the receiver may get it twice, with the same ID.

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
  - A call refused for any other reason (401, 404, 413, 422, 429) takes nothing and queues nothing.
  - **A call that fails with 503 has done both or neither, and the caller cannot tell which:** the database's answer
    to the commit can be lost. Sent again with the same `key` within 24 hours, it returns the first answer if the
    first was written, and is done once if it was not. Sent again without a key, it may queue and charge a second
    time.
- **Three cases where a job is queued and nothing is taken, each as designed:** no `spend` was given; a balance the
  `spend` names does not exist (it is passed over, and is not in `charged`: the owner's decision); the same `key`
  sent again within 24 hours (the first answer comes back, and nothing more is queued or taken).
- The `spend` is taken from the sender's own balances only.
- **From:** design, "How the features meet" ("Spending and queueing cannot disagree") and "Rules".
- **Code:** `DbQueue.accept`, `_accept`, `_publish`, `_charged`; `app/platform/sql/balances.py` (`take`). No test
  pins a commit whose answer is lost.
- **Tests:** relay/adapters/test_db_queue · test_the_charge_and_the_job_are_one_transaction(),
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
  test_a_short_publish_makes_nothing_and_takes_nothing().
- **Live:** "20 paid sends at once on one credit: exactly one more is accepted, the rest 402", "a send naming a
  balance that does not exist is accepted, charged nothing".
- **Needs:** A6. Holds even if the process dies (one transaction). A receiver's `pace` is not a charge of the sender:
  see H-26.

#### P-36 A refund at most once, never above capacity
**Proposed, not approved.**
- **Given** a job that spent credits. **When** it becomes `failed`, `expired` or `cancelled`. **Then** what it spent
  goes back to the sender's balances in the same transaction as that status change, once. A job that is `delivered`
  gives nothing back; nor does one put back for a retry.
- **Given** a publish that spent credits. **Then** what it spent goes back once, and only when every one of its
  copies is `failed`, `expired` or `cancelled` and none was delivered. A copy gives nothing back by itself. **The
  sweep does this**, not the status change of the last copy: so up to about 30 seconds later, plus the time a sweep
  takes, while a dispatcher runs (the owner's decision, 2026-12-06). A publish with a skipped subscriber is weighed
  by the copies that were made.
- **Never above capacity:** a refund stops at the balance's capacity, and what does not fit is lost. A balance at its
  capacity gets nothing.
- **By name** (the owner's decision, 2026-12-06): the refund goes to the sender's balance of the name that was spent
  from, as it is at that moment. If that balance was deleted, the refund is dropped. If it was deleted and a new one
  made under the same name, the new one receives it, up to its capacity. doorman does not tell the two apart.
- **Never refunded** (the owner's decision, 2026-12-06): a publish none of whose copies is left in the database. Copies are deleted only when all
  of a publish's copies have been final for 30 days, and the sweep weighs refunds before it deletes; so this is
  reached only if no refund could be made for those 30 days.
- A refund is made whatever the sender's state: a disabled app's balance receives it.
- A `pace` credit is not a charge and is never given back: not when the attempt it paid for fails, and not when
  that attempt is not made because the delivery was no longer allowed just before the post (P-34). The next attempt
  takes another.
- A delivery put back because its attempt was not made is not final: it gives nothing back until a claim or a sweep
  cancels it.
- **From:** design, "How the features meet" (a job fails, expires or is cancelled; a publish; the balance was
  deleted; the balance was deleted and made again) and "Rules".
- **Code:** `DbQueue._made_final`, `finish`, `_refund`, `_owed` (the `refunded` mark is written with the refund),
  `_give_back`, `refund_publications`, `forget`, `release`; `DbClaiming.paced`; `app/platform/sql/balances.py`
  (`give`).
- **Tests:** relay/adapters/test_db_queue ·
  test_a_failed_an_expired_and_a_cancelled_job_each_give_the_credits_back_once(),
  test_a_delivered_job_is_not_refunded(), test_a_job_put_back_for_a_retry_is_not_refunded(),
  test_a_late_finish_on_a_final_row_gives_nothing_back(), test_a_failed_refund_leaves_the_status_as_it_was(),
  test_a_refund_never_passes_capacity(), test_a_refund_to_a_deleted_balance_is_dropped(),
  test_a_late_refund_lands_in_a_balance_deleted_and_made_again_under_the_name_never_above_its_capacity(),
  test_an_event_copy_is_never_refunded_on_its_own(),
  test_a_publication_is_refunded_only_when_every_copy_is_final_and_none_was_delivered(),
  test_a_publication_whose_copies_were_removed_before_it_is_never_refunded(),
  test_forget_keeps_every_copy_of_a_publication_until_all_are_final_for_30_days();
  relay/application/test_sweep_queue · test_what_expired_and_cancelled_jobs_spent_is_given_back_once(),
  test_a_publication_is_given_back_only_when_every_copy_is_final_and_none_was_delivered(),
  test_a_publication_none_of_whose_copies_is_left_is_not_given_back(),
  test_publications_are_given_back_before_anything_is_forgotten(), test_a_second_sweep_changes_nothing_more(),
  test_a_disabled_sender_s_pending_deliveries_are_cancelled_and_refunded(); relay/application/test_deliver_attempt ·
  test_a_pace_credit_taken_for_an_attempt_that_is_withheld_stays_spent(),
  test_consent_withdrawn_between_the_claim_and_the_post_stops_the_post_and_the_next_claim_cancels_and_refunds().
- **Live:** "cancelling the paid job puts its credit back", "and cancelling it again does not", "it fails its way to
  expired, and puts the credit back".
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
  - `create` on a balance that exists, with the same settings, changes nothing. With a setting that differs, it
    first adds the refill earned so far under the old settings, then cuts the amount to the new capacity if it is
    above it. It never fills the balance otherwise, `start` is ignored, and a debt is kept.
  - Only `charge` subtracts without looking; it may go below zero by any amount.
- Each change locks the balance's row, refills it as of now, changes it and writes it in one transaction; a change
  that is refused writes nothing. Rows are locked in name order.
- **From:** design, "Credits" and "Rules".
- **Code:** `app/platform/sql/balances.py` (`take`, `give`, `charge`); `app/kernel/logic/refill.py` (`refilled`,
  `resettled`); `DbBalances.create`, `move`; `DbClaiming.paced`.
- **Tests:** kernel/logic/test_refill · test_refilled(), test_resettled(), "stops at capacity and banks no time", "a
  reset wipes a debt", "refill earned first, then the clock starts now", "cut to the new capacity", "a debt is
  kept"; credits/application/test_take_credits · "enough is taken", "a list is all or nothing", "a debt refuses
  every take"; credits/application/test_give_credits · "never above capacity", "a give pays off a debt";
  credits/application/test_charge_credits · "a charge may go below zero"; credits/application/test_create_balances ·
  "the same settings touch nothing, the refill clock included", "a new setting adds what was earned so far and
  starts the refill clock now", "a capacity below the amount cuts it", "start is ignored", "a debt is kept", "a
  start above the capacity is refused, even for a balance that exists"; credits/adapters/test_db_balances ·
  test_a_give_stops_at_capacity_and_a_charge_goes_below_zero(), test_a_take_is_all_or_nothing_across_balances(),
  test_refill_is_written_with_the_take(), test_create_resettles_an_existing_balance();
  relay/adapters/test_db_queue · test_balances_are_locked_in_name_order(), test_a_refund_never_passes_capacity(),
  test_paced_takes_one_for_each_name_from_the_receiver_s_own_balance().
- **Live:** with many calls at once it is shown live only: "200 takes at once from 50 credits: exactly 50 go
  through", "20 charges of 3 at once on 10 leave -50", "the balance never reads below 0, and reads 0 after".
- **Needs:** A6.

#### P-38 `delivering` is never dropped: only a result or a run-out lease moves it
**Proposed, not approved.**
- **Given** a delivery that is `delivering` (one attempt is in flight). **Then** only two things change it:
  1. **the result of that attempt**, written by the dispatcher that claimed it, in one statement that holds only
     while the delivery is still `delivering` on that same attempt number. There are four results: `delivered` on a
     2xx; `pending` again for a retry, after a failed post; `failed`, after the sixth; and **not made**, when the
     dispatcher read just before the post that the delivery was no longer allowed (P-34) and posted nothing. The
     statement does not look at the lease: a result that comes after the lease has run out is still written, as
     long as no claim has put the delivery back yet.
  2. **its lease running out** (60 seconds after it was claimed, because the dispatcher died, stalled or was
     stopped): a later claim for that receiver, by any dispatcher, puts it back to `pending`, or makes it `failed` if
     that was the sixth attempt. The lost attempt counts as one of the six. This is done whatever the receiver's
     state, disabled or gone, and with or without a callback token.
- **An attempt that was not made is not counted** (the owner's decision, 2026-12-06). Its result puts the delivery
  back to `pending`, due at once, with one attempt fewer than the claim gave it: the count is what it was before
  that claim, the next attempt carries the same number, and the payload stays. Nothing is given back and no line is
  written, because nothing became final. It is then a waiting delivery like any other (P-34).
- **"Not made" is written at most once for each claim, which is what keeps the attempt number a safe mark.** It is
  the only result that lowers the count, so afterwards the delivery can be claimed again under the same number. The
  dispatcher that wrote it has then finished with that attempt: the statement is tried once and never again,
  whatever the database answers, where the result of a post is tried up to three times. So an earlier holder never
  writes over a later holder of the same number. If that one try gets no answer, the dispatcher writes nothing more:
  the result was either written, or the delivery is left to its lease and the attempt counts.
- **No delivery is ever posted a seventh time.** The count never passes six: a claim adds one, only "not made" takes
  one off, and then nothing was posted. A claim passes over a run-out delivery whose row another transaction holds
  at that moment, and leaves it `delivering`. If that was its sixth attempt, a later claim makes it `failed`; it is
  never put back to be tried again.
- A cancel, the expiry, a disable, a withdrawal of consent and the clean-up of old records never touch a `delivering`
  delivery. A cancel that finds it `delivering` leaves it and does not list it as cancelled. Once it is `pending`
  again, they apply as to any waiting delivery. A disable or a withdrawal of consent that the dispatcher reads just
  before the post does not drop the delivery either: the dispatcher itself puts it back to wait.
- A result that arrives after the delivery was put back, or claimed again, changes nothing. A cancel and a claim
  cannot both win: each is one conditional statement.
- **A delivery put back after a run-out lease is due at once** (the owner's decision, 2026-12-06), without the wait
  a failed attempt gets.
- **An attempt with 15 seconds or less of its lease left is not posted.** The time is read once the delivery was
  read to be still allowed. It is left to its lease, and counts as an attempt. One that is no longer allowed is put
  back uncounted however little of its lease is left.
- **If the read before the post fails,** nothing is posted and nothing is written: the delivery is left to its
  lease, and the attempt counts.
- **From:** design, "Delivery" (the transitions; "After a crash") and "Rules"; the owner's requirement that a job,
  once started, cannot be dropped.
- **Code:** `DbQueue.finish`, `release`, `expire`, `cancel`, `cancel_route`, `forget`, `due`; `DbClaiming.put_back`,
  `take`; `DispatchService.deliver`, `_allowed`, `_claim_for`; `RelayController.deliver`; `Dispatcher.run`. No test
  pins a result written after the lease has run out and before a claim. That two dispatchers never both write for
  one attempt number rests on the argument above; no test runs two at once.
- **Tests:** relay/adapters/test_db_queue · test_finish_writes_the_result_of_the_attempt_it_was_claimed_with(),
  test_finish_changes_nothing_once_the_attempt_number_moved_on(),
  test_expire_makes_waiting_rows_expired_and_never_one_in_flight(), test_a_cancel_and_a_claim_cannot_both_win(),
  test_put_back_fails_the_sixth_attempt(), test_put_back_passes_over_the_rows_another_transaction_holds(),
  test_a_sixth_attempt_held_while_put_back_would_fail_it_is_never_tried_a_seventh_time(),
  test_a_receiver_at_its_cap_is_listed_once_a_lease_runs_out(), test_routes_and_cancel_route(),
  test_forget_keeps_every_copy_of_a_publication_until_all_are_final_for_30_days(),
  test_release_puts_an_attempt_that_was_not_made_back_to_wait_uncounted(),
  test_release_changes_nothing_once_the_attempt_moved_on(),
  test_a_released_attempt_is_taken_again_under_the_same_number_and_a_result_for_it_once_released_changes_nothing(),
  test_release_is_tried_once_so_a_write_that_did_land_is_never_made_a_second_time();
  relay/application/test_cancel_deliveries · "one in flight is not"; relay/application/test_sweep_queue · "one in
  flight is never expired", test_a_disabled_sender_s_pending_deliveries_are_cancelled_and_refunded();
  relay/application/test_claim_deliveries · test_a_lapsed_lease_is_put_back(),
  test_a_lost_sixth_attempt_fails_and_is_recorded(),
  test_a_receiver_with_no_token_counts_no_attempt_but_its_lapsed_lease_is_put_back(), "a receiver with only an
  expired lease is still visited", "an expired lease is put back and counted as an attempt",
  test_a_claimed_delivery_is_in_flight_on_a_lease_of_60_seconds(); relay/application/test_deliver_attempt · "a
  result after the lease was put back is lost", "a result after the row was claimed again is lost", "a result after
  the lost sixth attempt failed is lost",
  test_a_late_answer_leaves_the_newer_attempt_untouched_and_records_nothing(),
  test_an_attempt_too_close_to_the_end_of_its_lease_posts_nothing_and_writes_nothing(),
  test_a_delivery_no_longer_allowed_is_not_posted_and_waits_again_with_the_attempt_not_counted(), "no longer
  allowed, and the row was claimed again meanwhile", "no longer allowed with its lease nearly out is put back, not
  left to its lease", test_a_delivery_that_cannot_be_put_back_is_not_posted_and_is_left_to_its_lease(),
  test_an_attempt_already_withheld_writes_nothing_a_second_time(),
  test_when_it_cannot_be_read_whether_the_delivery_is_still_allowed_nothing_is_posted_or_written();
  worker/test_dispatcher · test_a_stop_lets_a_delivery_in_flight_finish(),
  test_a_stop_does_not_wait_for_a_delivery_that_hangs(),
  test_a_delivery_withheld_is_an_answer_like_any_other_and_logs_no_error().
- **Live:** "the killed attempt's delivery reads delivering until its lease runs out", "within 75 seconds of the kill
  it arrives again, as attempt 2".
- **Needs:** A3 between dispatchers (a lease is compared with each dispatcher's own clock), A6, and a dispatcher that
  runs: with none, a `delivering` delivery stays as it is. Holds if a dispatcher dies; that is the case it is for.
- **Not promised:**
  - That the receiver gets a delivery once. After a lost lease, or a 2xx that did not arrive, it gets the same
    delivery again, with the same ID.
  - That a run-out lease is put back within a fixed time. It is put back by the first claim that visits that
    receiver. A dispatcher with no free thread claims nothing, a round visits at most 100 receivers in 5 seconds
    (H-35), and while Keycloak does not answer a round may end before it reaches the receiver (H-36).
  - That a stopped dispatcher finishes its attempts. On a stop it claims nothing more and waits up to 15 seconds for
    the attempts in flight; the shipped `compose.yaml` kills it after 20. A stop that lands while a claim round is
    under way is seen only when the round ends, so an attempt handed out by that round can be cut off by the kill.
    That attempt is then a run-out lease like any other: counted, and tried again.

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
does and what was decided, under the number of its question in "Decided by the owner, 2026-12-06". Two changed the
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
