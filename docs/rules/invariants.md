# Invariants

Step 1 of 2: what must always hold, or never happen, whatever anyone does in whatever order. Step 2 proves them in
Lean 4. Row IDs (`AU-6`, `RR-5`…) are in `decision-matrices.md`. Revised on 2026-12-04 after the owner answered the
questions at the end (recorded there) and the code was changed to match; each invariant describes the working tree
as it now is. **Revised on 2026-12-05:** the owner approved every rule and rewording that `proposed.md` held. The
rewordings are applied to INV-05, 08, 15, 17 to 20, 27 to 29, 32 to 34, X2, X3, A9 and A10 (each says "Reworded
2026-12-05"), and the 33 new rules, P-01 to P-33, follow INV-37 in sections H to M under the numbers they were
proposed with. **Revised on 2026-12-06:** the owner approved every rule and rewording `proposed.md` held for the
queue and credits. The rewordings are applied to INV-06, 07, 08, 10, 11, 25, 32, 33, 37, P-31, A9 and A10 (each says
"Reworded 2026-12-06" or "Added 2026-12-06"), and the five new rules, P-34 to P-38, are section N. **Revised on
2026-12-07:** the owner decided the five places found while proving the new rules (`proposed.md`, H-37 to H-41):
the words of INV-06, INV-25, P-34 and P-38 were changed, and no code. What is still open is in `proposed.md` (H-6 to
H-9).

**Actors.** Operator. Registered app (enabled). Disabled app. Invited person (has `member`, has not set a
password). Member. Removed person. Anonymous (no token, or a token that proves nothing).

**How each invariant is written.**
*Given / When / Then* in plain words. **From**: a document (with file), or *inferred* by me from the code and tests.
**Code**: whether I believe the working tree upholds it: **yes**, **no** (with the exact sequence) or **unsure**.
**Needs**: the assumptions, by the letters below.

Short names for the documents: **spec** is `docs/superpowers/specs/2026-12-03-doorman-design.md`; **guide** is
`docs/guide/`; **decisions** is the spec's section "Rule decisions (owner-approved 2026-12-04)"; **design** is
`docs/superpowers/specs/2026-12-05-queue-and-credits-design.md`.

## Summary

75 rules: INV-01 to INV-37 and P-01 to P-38. I believe the code upholds them, as each is now stated, under the
assumptions and exclusions below. Each rule's "Upheld" line says so.

Writing the proofs of the P rules found four that the code did not uphold to the letter (P-03, P-04, P-29, P-30;
`proposed.md`, H-10 to H-13). The code was changed for each on 2026-12-05, and each rule's "Upheld" line says how.
A fifth, found on re-reading (H-14: adding roles, or removing roles without `member`, in a list answered the plain
503), was decided by the owner and changed the same day. Left, and recorded: a known limit of sessions across
processes (X12).

Writing the proofs of P-34 to P-38 and of the rules reworded on 2026-12-06 found five places (`proposed.md`, H-37 to
H-41). Three were sentences the code did not uphold to the letter: a failed registration can remove a callback scope
that was there before it began (INV-06); a disable or a withdrawal committed before an attempt's reads begin does
not stop the post if it is undone before its own read is made (P-34); the clean-up of old records clears the `key`
of a delivery in flight (P-38). One sentence could be read two ways (P-34: the 45 seconds). One case no rule spoke
of: a claim round or a sweep cancels on what it read earlier, so a delivery that never lacked consent can be
cancelled. The owner decided all five on 2026-12-07: each is accepted, and the words were changed to say what the
code does (INV-06, INV-25, P-34 and P-38). No code was changed.

What changed since the first version of this page:

| | Invariant | Then | Now |
|---|---|---|---|
| fixed | INV-09 | An enable already running could undo a disable | A disable counter, compared and set in one statement: a disable wins over any enable that began before it |
| fixed | INV-10 | A change waiting at the lock could land after a renewal or a re-enable (X1) | Every change re-reads the disabled flag **and the cut-off** under the lock |
| fixed | INV-11 | A push in flight stored its lines after a disable | Checked again just before Loki is called; a window as long as Loki's answer is left, and accepted (X9) |
| fixed | INV-23 | A role left by hand without `member` came back in force on a new invitation | An invitation to a non-member removes every role of the app first |
| settled | INV-12 | Unsure: clocks | A3 approved by the owner as an assumption |
| restated | INV-36 | Unsure: does Loki keep part of a refused batch? | Checked live: it does on a 4xx. Restated as doorman's side, with Loki's as X10 |
| restated | INV-19, INV-26 | "At once" | "At once in the process that made the change; within 30 seconds in any other" (A4) |
| restated | INV-34 | Failed invitations counted | Daily caps count only invitations that succeed, reserved so that requests at once cannot pass them |
| restated | INV-06, 10, 12, 13, 23, 31 | Promised more than the code does (the Lean proofs, `lean/README.md`, "What is still open") | Worded to match the code; no code changed (owner) |
| restated | INV-06, INV-12 | INV-06: no app, the name free (false when the name was taken, RG-3, RG-4). INV-12: from the second the renewal finished; the old secret works no more | INV-06: all as it was before the attempt. INV-12: from the second of its last cut-off; of tokens, not the secret, after a 503 where Keycloak did not renew. No code changed (owner) |
| restated | INV-06, 07, 08, 10, 11, 25, 32, 33, 37, P-31, A9, A10 | Written before the queue and credits: nothing in a request could name another app (INV-07); B's log stream was what it would have been without A (INV-08); an update never removed consent that was in use (INV-25) | Reworded 2026-12-06 for the queue and credits (the owner's approval of the words). INV-07 and INV-25 said what is no longer true; the others gained what the new calls do |
| new | P-34 to P-38 | | Delivery only with consent; the charge and the job together; a refund at most once; the bounds of a balance; `delivering` is never dropped. Section N |
| restated | INV-06, INV-25, P-34, P-38 | Said more than the code does, or said nothing, in five places found while proving (`proposed.md`, H-37 to H-41). INV-06: all as it was before the registration began. INV-25: no word of a delivery accepted after the consent was put back. P-34: a change committed before the reads begin stops the post; no post begins later than 45 seconds after the claim. P-38: nothing else changes or touches a `delivering` delivery | Reworded 2026-12-07 (the owner's approval of the words); no code changed. INV-06: a callback scope left over from an earlier failed clean-up may be gone. INV-25: a claim or a sweep acts on what it read, and may cancel such a delivery too, its credits given back. P-34: the change must not be undone before its own read; doorman does not decide to post once 45 seconds have passed, and a process that stalls after deciding can send later. P-38: the status, attempts, lease and payload; the clean-up may clear the `key` once its 24 hours are over. P-34 too: over HTTPS the connection may take 3 seconds more |

## Assumptions

| | Assumption |
|---|---|
| **A1** | Keycloak signs honestly and keeps its keys: nobody can forge `azp` (the client), `sub`, `iat` or the audience of a token. A client's service account ID never changes. |
| **A2** | Keycloak issues no token to a disabled client, and none on an old secret once a renewal has been answered. |
| **A3** | Keycloak's clock and every doorman process's agree to the second, and doorman's do not go back. Approved by the owner, 2026-12-04. |
| **A4** | Any number of doorman processes against one Postgres (the owner: several may run later; one runs today). What lives in each process's memory is per process: the 30-second answers about people (a change made through one process shows in checks at once there, within 30 seconds elsewhere), the count of who waits for one app's lock (10 per process), the places for log pushes (8, 2 per app, per process). The invariants are stated so that they hold with several; the guide, `operators.md`, "Several copies of doorman", lists each. |
| **A5** | Nobody changes Keycloak, OpenFGA or doorman's database by hand, and roles are given to people directly (not through groups or composite roles). Where an invariant is meant to survive a hand edit, it says so. |
| **A6** | Postgres does what it promises: one statement is atomic, and an advisory lock is held by one connection at a time. |
| **A7** | A failed call to Keycloak, OpenFGA or Loki either did nothing or did all of it (it may have succeeded and only the answer was lost). |
| **A8** | The doorman process does not die in the middle of an operation. Where an invariant holds even then, it says so. |
| **A9** | Each app verifies tokens as the guide says (`reference/http-api.md`, "Sign in and verify": signature, issuer, expiry, audience, `azp`, the `member` role), or uses `clients/python` (its `verify` or its sessions). Reworded 2026-12-05. Added 2026-12-06: An app that declares an endpoint checks, for every request to it, the callback token as the guide lists (`guide/jobs-and-events.md`, "Security"): RS256 signature by the realm's keys, issuer, expiry, `aud` exactly itself, `azp` equal to `doorman-callbacks`, `typ` equal to `Bearer`; or uses `deliveries.verify` of `clients/python`, which makes these six checks. The token does not seal the body and can be replayed to the same receiver until it ends (5 minutes): an app that must not act twice compares delivery IDs itself. |
| **A10** | Keycloak's settings stay as `deploy/keycloak/` and the code set them: 5-minute access tokens, "full scope allowed" off, duplicate email addresses refused, only administrators change an address; the flows `app-browser` and `app-reset-credentials`, the client policy `doorman-members-only` and the login theme are in place as `deploy/keycloak/doorman-realm.json` has them (on a realm made earlier, `members_only.py` has been run); Keycloak runs the image built from `deploy/keycloak`, with the `require-app-member` step. Reworded 2026-12-05. The member step counts a `member` role held through a group or a composite role; doorman reads direct roles only: A5 already excludes roles given that way. Added 2026-12-06: The `doorman-callbacks` client is as `deploy/keycloak/doorman-realm.json` has it: confidential, service account only, 'full scope allowed' off, `basic` its only default scope, 300-second tokens; its secret is held by the dispatcher alone. Each app's client scope `callback-<app>` is as registration made it: an optional scope of `doorman-callbacks` and of no other client, with one mapper that makes that app the audience. A realm made before 2026-12-05 has no such client until it is made again (H-23); registration then answers 503. A disabled app keeps its scope (H-34). |
| **A11** | An invitation returns the user ID for any address it accepts (assumed acceptable; the owner was not asked, 2026-12-04). |

## Known and accepted (not findings)

Recorded so the proof in step 2 states them as exclusions instead of tripping over them.

| | Accepted |
|---|---|
| **X1** | Closed 2026-12-04 (INV-10): a change waiting during a renewal is now refused when it gets the lock. Left: a change that already **holds** the lock when a renewal or a disable is asked finishes. A renewal or disable that gets the lock returns only after it; one that cannot (10 already in line in this process, or 30 seconds pass: EN-2, RS-2) answers 503 while that change may still be writing. Its flag or cut-off is written by then, so no other change gets in. |
| **X2** | Closed 2026-12-05 (P-20): Keycloak signs in to an app only its members. The app's own token check (A9) stays as the second line. Left: a realm made before 2026-12-05 on which `members_only.py` was never run still lets any account sign in, and doorman does not check which it is talking to (H-6). |
| **X3** | A removed member's refresh token still works; the new tokens carry no roles for the app. The Python client's session answers "no access" from then on (P-27). Keycloak refuses their next sign-in (P-20). Reworded 2026-12-05. |
| **X4** | Closed 2026-12-04: the daily caps count only invitations that succeed. Left: an invitation cut short by the process dying keeps its reservation counted (A8). |
| **X5** | Each app may store 60 MiB of log data a minute (owner, 2026-12-04). Not bounded: all apps together against Loki's 16 MiB/s tenant limit, Loki's 3 MB/s per stream, disk over 7 days, and this machine's own Alloy (guide, `operators.md`, "Not done yet"). |
| **X6** | A disabled or cut-off app gets 401 at the gate, at an update and at a log push, but 422 from an access change refused under the lock; 403 for a bad operator token. A losing enable answers 200 `{"enabled": false}`. Status codes differ by route. |
| **X7** | Limits use fixed windows (the minute, the UTC day): up to twice the limit can pass across a boundary. |
| **X8** | Gmail-style dot variants of an address count as different inboxes. |
| **X9** | A log push checked just before Loki is called (INV-11) stores its lines if a disable or a cut-off lands during that one call (owner, 2026-12-04: acceptable for logs). |
| **X10** | Loki, answering 4xx to a batch, keeps the lines of it that it accepted (checked live, 2026-12-04). Loki ignores a line identical to one it already holds. |
| **X11** | Keycloak may let a client issue tokens while doorman refuses the app: a disable that could not get the lock, so never called Keycloak (EN-2), or that failed in Keycloak (EN-3), or an enable that lost to a disable and failed to turn the client off again (EN-13). doorman refuses those tokens. |
| **X12** | Known limit, left open by the owner (2026-12-05), of P-29 with several processes of an app on one session store: a renewal Keycloak refuses in one process deletes the session although another process has, between that renewal's second read and its delete, stored tokens it just renewed. The person is signed out for nothing; nobody is let in. |

---

## A. Who may call (a break here is an exploit)

### INV-01 Only a registered, enabled app acts as an app
- **Given** any request to an app route. **When** it is admitted. **Then** its token was signed by this realm for
  `doorman-api`, not expired, issued to a client that is a registered app, that app is not disabled, and the token
  was issued after the app's cut-off.
- **From:** spec, "App calls doorman" and "Cut-off". **Code:** yes (G-01 to G-06, AU-1 to AU-8).
- **Needs:** A1. In flight: INV-10, INV-11.

### INV-02 A person's token never acts as an app
- **Given** a person signed in to app X (their token names X as client and `doorman-api` as audience). **When** the
  token is sent to any doorman route. **Then** it is refused.
- **From:** spec, "App calls doorman"; guide, `reference/http-api.md`, "Calls". **Code:** yes (AU-5, AO-3).
- **Needs:** A1.

### INV-03 Only an operator does operator things
- **Given** anyone. **When** they issue a registration token, disable or enable an app, or renew a secret.
  **Then** their token was issued through the operator client **and** carries the realm role `doorman-admin`. An
  app's token, or an operator signed in through an app, is refused.
- **From:** spec, "Register an app". **Code:** yes (G-10 to G-14, AO-1 to AO-5).
- **Needs:** A1, A10. No app can be named `doorman-operator` (INV-28).

### INV-04 Anonymous callers change nothing
- **Given** no token, or one that fails INV-01 and INV-03. **When** any request is made. **Then** nothing changes in
  Keycloak, OpenFGA, Loki or doorman's data except rate-limit counts; and the only answers that are not a refusal
  are `/health` and the API description (`/docs`, `/redoc`, `/openapi.json`).
- **From:** inferred. **Code:** yes (G-01, G-03, G-12, G-20 to G-31, RG-2).
- **Needs:** nothing.

### INV-05 A registration token registers one name, once
- **Given** a token an operator issued for name N. **When** it is used any number of times, by anyone, in any
  order, at once or not. **Then** at most one app is ever registered with it, that app is named N, and it was
  registered within 24 hours of issue. Using it for another name leaves it unused. Only its digest is stored. No
  token is issued for a name doorman already has an app for, or that another app holds as its title (409, naming
  that app) (P-14). Reworded 2026-12-05.
- **From:** spec, "Register an app" and "Registration tokens name the app"; guide, `reference/http-api.md`, "Register", and `operators.md`, "Let an app in".
- **Code:** yes (IT-3, IT-4, IT-6, RG-2, RG-9). One statement claims the token, so two uses cannot both win.
- **Needs:** A6. Holds even if the process dies (the token then stays used).

### INV-06 A failed registration leaves nothing usable
- **Given** a registration that fails at any step. **Then** doorman, Keycloak and the registration token are as they
  were before it began, but that a callback scope left over from an earlier failed clean-up may be gone: it stored no
  app, a Keycloak client it made is deleted, **the callback scope `callback-<app>` it made is removed**, and the token
  is unused again. If the name was taken (RG-3, RG-4), the app or client that holds it is still there. Reworded
  2026-12-06, and again 2026-12-07 (`proposed.md`, H-37).
- **From:** spec, "If any step fails, what was created is removed and the one-time token stays usable".
- **Code:** yes (RG-3 to RG-7), but for three cases. The clean-up fails as well (RG-8): the name stays taken in
  Keycloak until an administrator deletes the orphan client. Keycloak made the client but doorman never learned its
  ID (the answer was lost, or a later step of `KeycloakIdentity.create` failed and so did the delete inside it):
  doorman makes no further clean-up and releases the token, and the name stays taken (409) until an administrator
  deletes the leftover client (guide, `operators.md`, "If a registration fails"). Postgres fails at saving the app and again at
  releasing the token: no app, the name is free, but the token stays used; the operator issues a new one.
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
- **Upheld:** yes, as reworded 2026-12-07 (`proposed.md`, H-37): where an earlier failed clean-up left a callback
  scope of the name, a later registration of that name that fails removes it, and the rule now says it may be gone.
  **Proof:** `Registration.lean` · `inv06` (the app rows, the clients and the token as they were; the scope of the
  name as it was or gone), `inv06_scope` (all as it was when no scope was left over), `inv06_scope_removed`,
  `inv06_token`, `inv06_name`, `inv06_gate`; the new exception: `scope_left_when_it_cannot_be_removed`,
  `leftover_scope_is_made_again`; the leftover scope that is gone: `leftover_scope_removed_by_a_failed_registration`.
  That a scope left behind is not usable (A10) is not modelled.

## B. One app cannot reach another

### INV-07 The app is always the one the token names
- **Given** an admitted app A. **When** it sends any path or body. **Then** the app that acts is A, from the token
  only. A is the app whose definition, members, items, grants, balances, subscriptions and sent deliveries the call
  reads or changes, the app whose log stream a push is stored under, the sender of a job and the publisher of an
  event. A request may name another app in two places: the **target** apps of a send, and the **publisher** in the
  name of an event to subscribe to or unsubscribe from (`<publisher>.<event>`). Naming one gives nothing by itself: A
  reaches it only as R-INV-08 says. A field that would name the sender, the publisher of a publish or the subscriber
  is refused (422), not ignored. Reworded 2026-12-06.
- **Apart from doorman's own lines (R-INV-11), no call of A's writes to another app's log stream.**
- **From:** spec, "identifies the app from the token, never from the request body or path". **Code:** yes (G-06).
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
- **Upheld:** yes. **Proof:** `Registration.lean` · `inv01` (the app that acts is the token's client);
  `Access.lean` · `own_state_only`; `Credits.lean` · `p35_send`, `p35_publish`, `p37_charge_own` (a send, a publish
  and a charge change the balances of the calling app only). Routes, bodies and the 422 are not modelled.

### INV-08 No app reads or changes another app's roles, members, items, grants, definition, logs, balances, deliveries or subscriptions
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
- **From:** spec, "Goals" and "Anti-goals". **Code:** yes (CK-1 "another app's item is unknown", LP-12, G-06; every
  record, store, role mapping and counter is keyed by the app).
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
- **Not covered, by design:** accounts are shared. A can invite any address, which creates the
  account or makes an existing one a member of A (INV-31, INV-32). Per-address counters are shared by every app
  behind one address. Names and titles are one space for all apps: A's title can keep B from taking that title, and
  keep a new app from registering under that name; and a refusal of a title or a name tells the caller that some app
  holds it (P-17). Since 2026-12-05 only a registration token's holder (H-1, for its one name) and a registered app
  (`PUT /apps/self`) learn it, and the operator is told which app's title blocks a name (P-14). Reworded 2026-12-05.
  Reworded 2026-12-06 (`proposed.md` said of it: "the old list stays").
- **Upheld:** yes. **Proof:** part. As before: `Access.lean` · `frame`, `inv08_checks`, `inv08_lists`. Balances:
  `Credits.lean` · `p35_send`, `p35_publish`, `p37_charge_own`. What A can cause in B: `Deliveries.lean` · `p34_post`,
  `allowed_facts`, `p34_claim` (a post only to an endpoint B declares, with the consent read for it). Reads, the
  404s, the caps, pace credits and log lines are not modelled.

## C. Cutting an app off

### INV-09 A disable holds from the moment it is asked
- **Given** an operator asks to disable an app. **When** the request has written its flag (its first step).
  **Then** doorman refuses the app from then until an enable that was **asked later** succeeds. That holds even if
  the disable itself answers 503.
- **From:** guide, `operators.md`, "How a cut-off works"; spec, "Disabling an app takes effect in doorman at once, without waiting";
  decisions, "Disable always wins".
- **Code:** yes (EN-2 to EN-5, EN-12, EN-13; apps/adapters/test_db_repos ·
  test_an_enable_never_undoes_a_disable_asked_after_it_began()). A disable marks the app disabled and adds one to
  its count of disables in one statement. An enable reads the count when it begins, stops under the lock if it
  changed, and at the end marks the app enabled in one statement that holds only if the count is still the same.
- **The race of the first version**, now: the enable that holds the lock finds the count changed at its last write,
  leaves the app disabled, turns the Keycloak client off again, and answers `{"enabled": false}`. Tested for an
  enable holding the lock and one waiting for it, of an enabled and of a disabled app, with the disable failing.
- **Needs:** A6. Holds even if the process dies (each write is one statement). Exclusion: X11.

### INV-10 Nothing admitted on an old token changes anything after a cut-off or a disable
- **Given** a disable, a secret renewal or a re-enable that has returned after holding the app's lock (every 200,
  and a 503 for a failure past the lock). **When** any app request is made or was already waiting. **Then** no
  role, membership, item, grant or definition of that app changes through doorman on a token issued at or before
  the cut-off; and after a disable, none at all until an enable succeeds.
- **For the queue and credits** (reworded 2026-12-06; the promise above for roles, memberships, items, grants and
  the definition stays as it is):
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
- **From:** spec, "Nothing lands after a disable returns"; decisions, "Nothing admitted on an old token changes
  anything after a cut-off". **Code:** yes (UP-4, AC-3, AC-4; every change reads the flag and the cut-off while
  holding the lock that the disable, the renewal and the enable also take). The gate hands each change the second
  its token was issued (section 1.1 of the matrices).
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
- **Needs:** A3, A6. Exclusion: X1 (a change already holding the lock finishes first; a disable or renewal that
  gets the lock returns after it). A disable or renewal that answers 503 for want of the lock (EN-2, RS-2) gives this
  only for changes that take the lock after its flag or cut-off was written: one already holding it may still be
  writing when it answers.
- **Needs, for the queue and credits:** A3, A6, and a dispatcher that runs (with none, a disabled sender's deliveries wait, are not sent, and
  are neither cancelled nor expired until one runs). Exclusions: X1, as today. A claim round reads each app once; a
  disable that lands during a round is seen by the read made just before each post, and by the next round. A
  disable committed after that read has begun does not stop the post: the name is looked up (at most 3 seconds) and
  the connection made after it. No live check covers a disable between the claim and the post.
- **Upheld:** yes. A round that read the sender while it was disabled cancels a delivery accepted after it was
  enabled again: INV-25 says so since 2026-12-07 (`proposed.md`, H-39). **Proof:** the promise for roles, memberships,
  items, grants and the definition: `Interleaving.lean`, as before. Points 5 and 6, for a delivery already claimed:
  `Deliveries.lean` · `p34_post`, `p34_reads`, `p34_refused_never_posts`, `p38_not_made`, `cancelled_only_as_read`,
  `run_disabled_sender`, `run_disabled_receiver_waits`. Point 7's refund: `Credits.lean` · `p36_same_transaction`
  (it asks nothing of the sender's state). Points 1 to 4 and the 30 seconds are not modelled.

### INV-11 No log line is sent to Loki after a disable or a cut-off has landed
- **Given** a disable, a renewal or a re-enable that has written its flag or cut-off. **Then** no push **by the app**
  on a token issued at or before the cut-off, nor any push of a disabled app, is sent to Loki afterwards. Reworded 2026-12-06.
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
- **From:** decisions, "Nothing admitted on an old token…" ("a log push immediately before it is stored").
- **Code:** yes (LP-14; test_push_logs · test_a_disable_that_lands_while_the_batch_is_read_stops_it_before_it_is_stored()).
  The app is read again after the body is read and checked, just before the one call to Loki.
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
- **Needs:** A3. Exclusion: X9, a push already in its call to Loki. Checks and listings in flight also answer after
  a disable; they change nothing.
- **Needs, for doorman's own lines:** A3, and for the lines of a cancel and of a skip a dispatcher that runs. Exclusion: X9, as today.
- **Upheld:** yes as far as the tests named go, for doorman's own lines. **Proof:** the app's own pushes:
  `Interleaving.lean` · `inv11`, `dbVer_tracks`, as before. doorman's own lines, and the table of lines kept, are not
  modelled.

### INV-12 After a secret renewal, no older token works
- **Given** a renewal that answered 200, or 503 after taking the app's lock (Keycloak failed, and may have
  renewed: RS-3). **When** a token issued at or before the second of its last cut-off is sent. **Then** it is
  refused. So no token issued before then works. If Keycloak never changed the secret (a 503 of RS-3), the old
  secret still works: the operator renews again.
- **From:** spec, "Cut-off"; guide, `operators.md`, "How a cut-off works". **Code:** yes (RS-3, RS-4, AU-6), given A3: it compares
  Keycloak's `iat` with doorman's time. If Keycloak's clock ran ahead by more than a second, a token issued just
  before the renewal would be admitted for up to its 5 minutes; the owner approved assuming it does not.
- **Needs:** A1, A2, A3. Exclusions: RS-7 (Postgres fails on the second write: the cut-off is then the earlier one);
  RS-2 (the lock cannot be had: 503, the secret unchanged and no second cut-off, so a token issued on the old secret
  during the wait is admitted; cutting it off would not help while the old secret works: the operator renews again).

### INV-13 An app comes back only with Keycloak's agreement and a cut-off
- **Given** a disabled app. **When** doorman marks it enabled. **Then** Keycloak had already answered the enable,
  and the cut-off had already been set to that moment. So no token issued at or before the cut-off works again. A
  token issued after it, with the client already on in Keycloak but before doorman marks the app enabled, is
  admitted once it does.
- **From:** spec, "Cut-off". **Code:** yes (EN-7 to EN-10, EN-12, EN-13).
- **Needs:** A3, A6. Enabling an app that is not disabled sets no cut-off, on purpose (EN-10).

### INV-14 A cut-off never moves back, and a definition never changes it
- **Given** an app with cut-off T. **When** anything happens (renewals in any order, updates, enable, disable).
  **Then** its cut-off is T or later. An update never changes the cut-off or the disabled flag.
- **From:** spec, "Cut-off". **Code:** yes (RS-5, UP-11; the write is one conditional statement).
- **Needs:** A6. Holds even if the process dies.

## D. Who is allowed what

### INV-15 A check says yes only for an enabled member with a role that includes the permission
- **Given** a check by app A, for one permission or several, or a list of allowed items, for person P, permission
  `type:action`, item I, with A enabled. **When** a permission is answered "allowed", or an item is listed.
  **Then** I is registered by A; the action is declared for I's type; P's account exists and is enabled; P holds
  `member` in A; and P holds a role that includes the permission, either app-wide (a role A declared) or granted
  on I.
- **From:** spec, "Check". **Code:** yes (AC-3, CK-1 to CK-14, CE-1 to CE-9, LA-1 to LA-11), as of an answer about P
  at most 30 seconds old (INV-26). Reworded 2026-12-05 (P-11, P-12).
- **Needs:** A1, and that OpenFGA evaluates the model as written (apps/adapters/test_translations).

### INV-16 A failure is never a yes
- **Given** Keycloak, OpenFGA, Postgres or the signing keys cannot be reached. **When** any request is made.
  **Then** no check answers "allowed", no caller is admitted that would not have been, and the answer is an error.
  The Python client turns every error into "no".
- **From:** spec, "the check fails closed" and "Any error or timeout counts as no". **Code:** yes (AU-7, AO-5,
  CK-3, CK-8, G-08; `clients/python/tests/test_client.py` · test_only_a_clear_yes_allows).
- **Needs:** nothing.

### INV-17 Without `member`, nothing counts
- **Given** a person who does not hold `member` in app A, whatever roles or grants are left over. **Then** every
  check for them in A says no, no item is listed for them, Keycloak does not sign them in to A (P-20), and the
  Python client refuses their token and gives them no session (P-27). Reworded 2026-12-05.
- **From:** spec, "Changes made while building" (first item) and "A disabled account or a non-member gets no".
- **Code:** yes (CK-6; `test_client.py` · a leftover role without membership). Survives hand edits (A5 not needed).
- **Needs:** A9 for the app's side.

### INV-18 Grants go only to members, on registered items, with roles that mean something there
- **Given** a grant that doorman made, alone, in a list, or for the owner named when registering (reworded
  2026-12-05). **Then** at that moment the item was registered by the app, its type
  declared, the role had a permission on that type, and the person held `member` (read fresh from Keycloak).
- **From:** spec, "Resources and grants". **Code:** yes (GR-1 to GR-7).
- **Needs:** A6 (the lock keeps a removal from running between the test and the write).

### INV-19 Removing a person removes everything, in a safe order
- **Given** an app removes `member` from a person, alone or in a list of people, and gets 204. **Then** the person holds no role in the app, has
  no item grant in the app (in Postgres or OpenFGA), and checks say no: at once through the process that made the
  removal, within 30 seconds through any other. **And** at no moment, even if it fails half-way, is the person a
  non-member who still has grants: grants go first; in a list that stopped part-way, each person is either still a
  member or wholly removed. Reworded 2026-12-05.
- **From:** spec, "Roles and removal" and "Leftover grants"; guide, `guide/permissions.md`, "Members". **Code:** yes (RR-2 to RR-5, RR-7).
- **Needs:** A4; INV-20. Exclusion: X3 and tokens already issued (5 minutes, A10).

### INV-20 doorman's record never shows less than OpenFGA holds
- **Given** any sequence of grants, revocations, deletions, removals and invitations, alone or in lists, with any
  failures (reworded 2026-12-05; P-10 for the list delete). **Then**
  every grant in OpenFGA has its record in Postgres. (The reverse may fail: a record can be left without effect.)
- **From:** inferred from the order of writes; spec, "doorman keeps its own record of grants, so it can tell whether
  a role or type is still in use". **Code:** yes (GR-6, GR-7, RV-3 to RV-5, DR-2 to DR-4, RR-2, RR-7).
- **Why it matters:** removal, deletion, listing and "still in use" all read the record. A grant missing from it
  would survive a removal and return with the next invitation.
- **Needs:** A6, A7. Holds even if the process dies between two writes.

### INV-21 A person who is invited again starts without old item grants
- **Given** a person who does not hold `member` in app A. **When** A invites them. **Then** no item grant from
  before is left, in Postgres or OpenFGA, before they become a member.
- **From:** spec, "Leftover grants". **Code:** yes (IN-6, IN-7, IN-16).
- **Needs:** INV-20. Survives a membership removed by hand in Keycloak.

### INV-22 Only an invitation makes a member
- **Given** a person who does not hold `member` in app A. **When** A calls anything but `POST /invitations`.
  **Then** they still do not hold it. So every membership passed the invitation caps.
- **From:** inferred. **Code:** yes (AR-3, AR-5, GR-5).
- **Needs:** A5.

### INV-23 A person who is invited again holds only what the invitation gives
- **Given** a person who does not hold `member` in app A. **When** A invites them with roles R. **Then** afterwards
  they hold exactly `member` and R in A.
  If the invitation fails: a failed mail takes back what it added and leaves them with no role of A (IN-10); a
  failure after the old roles are removed and before roles are added leaves them with none (IN-9); a failure before
  the old roles are removed (IN-6, IN-9) leaves them what they held, still without `member`, so it grants nothing
  (INV-17).
- **From:** decisions, "An invitation to a non-member" (owner, 2026-12-04).
- **Code:** yes (IN-7, IN-9, IN-10, IN-16; test_invite ·
  test_someone_who_was_not_a_member_holds_only_what_the_invitation_gives() (3 ids),
  test_a_failed_invitation_of_someone_who_was_not_a_member_leaves_them_no_role()). The starting state arises only
  from a hand edit in Keycloak (removing `member` through doorman removes every role, RR-5); `deploy/e2e.py` builds it
  by hand and checks the re-invitation.
- **Needs:** A6 (the lock). Exclusion: IN-11, the mail and the take-back both failing, leaves a member with the new
  roles and no mail.

### INV-24 Only roles the app declared can be given or count
- **Given** app A. **Then** A can give a person only `member` (by invitation) and roles in its definition; a role
  made by hand in Keycloak under A's client is ignored by checks and not listed.
- **From:** spec, "Each app has its own roles"; inferred for hand-made roles. **Code:** yes (IN-2, AR-1, RR-1, GR-3,
  CK-12, LM-2).
- **Needs:** nothing.

### INV-25 An update never removes what is in use
- **Given** an accepted update. **Then**, as today, no role that disappeared was held by anyone; every granted
  (type, role) pair still has the role permitting something on that type; every registered item's type is still
  declared; and users, items and grants are as before. Reworded 2026-12-06, and again 2026-12-07 (`proposed.md`,
  H-39).
- **Consent may be removed.** An update may remove a job name from `accepts`, an app from a job's `from_apps`, an
  event from `publishes`, an app from an event's list, or an endpoint that only subscriptions name. It is not
  refused, whatever waits. Deliveries that waited because of what was removed are cancelled, and what the jobs among
  them spent is given back: by a claim that meets them, or by the next sweep; so within about 30 seconds, plus the
  time a sweep takes, while a dispatcher runs (the owner's decision, 2026-12-06: not at once). A delivery already
  claimed is not posted if the removal is committed before the dispatcher's read just before the post (P-34): it
  goes back to wait, that attempt not counted, and is then cancelled the same way. A post that has begun is
  finished; if it fails, its delivery waits again and is then cancelled the same way. If the consent is put back
  before a claim or a sweep looks, the delivery is not cancelled. A claim or a sweep acts on what it read when it
  looked. A delivery accepted after the consent was put back (or the sender enabled again), but before that claim or
  sweep cancels, may be cancelled too. Its credits are given back as for any cancel.
- **One removal is refused:** a definition whose `accepts` names an endpoint the same definition does not declare
  (422). So an endpoint that a job name still points at cannot be removed alone; removed together with those job
  names, or with the job names pointed elsewhere, it can. A waiting delivery goes to wherever its job name or its
  subscription points when it is claimed. If that address is no longer the one declared just before the post,
  nothing is posted to the old one: the delivery goes back to wait, and the next claim sends it where it points
  then.
- **Unsubscribing** is the same from the subscriber's side: the copies still waiting are cancelled by the next
  claim or sweep.
- **From:** spec, "Update an app". **Code:** yes (UP-6 to UP-8, UP-11).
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
- **Needs:** A5, A6. Narrowing a role people hold app-wide (UP-12) is allowed: the owner confirmed it (2026-12-04),
  so it is the meaning of "in use", not a gap.
- **Needs, since 2026-12-06:** A5, A6, and a dispatcher that runs. Narrowing a role people hold app-wide (UP-12) stays allowed.
- **Upheld:** yes, as reworded 2026-12-07 (`proposed.md`, H-39): a round that read an app while the consent was
  withdrawn cancels a delivery accepted after it was put back, and the rule now says it may. **Proof:** the first
  sentence: `Access.lean` · `inv25`, `inv25_drop`, as before. Consent: `Deliveries.lean` · `cancelled_only_as_read`,
  `p34_post`, `p38_not_made`, `run_withheld_then_cancelled`, `run_withheld_same_number`, `run_address_changed`; a
  delivery accepted after the consent was put back and cancelled: `stale_reading_cancels`; the give-back:
  `Credits.lean` · `p36_same_transaction`. The 422 and the 30 seconds are not modelled.

### INV-26 A role change shows in checks within 30 seconds, and at once in the process that made it
- **Given** a person's roles or account change. **Then** checks use the new state within 30 seconds; and
  immediately in the doorman process through which the change was made.
- **From:** spec, "Check" and "Cache"; guide, `operators.md`, "Several copies of doorman". **Code:** yes (CK-13).
- **Needs:** A4. A check already in flight may answer from what it read before.

## E. What an app is

### INV-27 Sign-in and sign-out only ever return to an HTTPS address the app registered
- **Given** any registered app, after any updates. **Then** each of its redirect addresses and its home address is
  `https://` with a plain host: no wildcard, fragment, user part or backslash. Plain HTTP is accepted only for
  `localhost` and `127.0.0.1`, and only when the development switch is on. The client's post-sign-out addresses are
  set to its redirect addresses at registration and at every update. Reworded 2026-12-05.
- **From:** spec, "Redirect URIs must be HTTPS without wildcards". **Code:** yes (RG-1, UP-1, section 2.8;
  `keycloak_identity.py`; test_keycloak_identity ·
  test_an_update_lets_an_app_registered_before_sign_out_return_to_its_addresses()).
- **Needs:** `ALLOW_LOCAL_REDIRECTS` is off on a server (guide, `operators.md`, "Not done yet").

### INV-28 A name is unique, fixed, and never one of the system's own
- **Given** any sequence of registrations and updates. **Then** no two apps share a name; an app's name never
  changes; and no app is named, or named starting with, `doorman`, `grafana`, `account`, `admin-cli`, `broker`,
  `realm-management` or `security-admin-console`. So no app can pass for the operator client or doorman's own. The
  same holds for what the sign-in page shows: P-17 and P-19. H-2 is closed, so the title half holds for requests at
  once too, save the moment P-17 names under "Not covered". Reworded 2026-12-05.
- **From:** spec, "Registration tokens name the app"; inferred for uniqueness. **Code:** yes (IT-1, IT-2, RG-3,
  RG-4, UP-5).
- **Needs:** Keycloak refuses a second client with the same ID.

### INV-29 Every app's client is set up the safe way
- **Given** a registered app. **Then** its Keycloak client is confidential, uses the authorization code with PKCE,
  has "full scope allowed" off (so its tokens carry no other app's roles and no `doorman-admin`), issues 5-minute
  access tokens, and has the built-in role `member`. It has no implicit flow and no direct grants (P-23); it is
  enabled only once `member` exists (P-21); it returns from sign-out only to its redirect addresses (INV-27); its
  brand attributes are doorman's (P-18). Reworded 2026-12-05.
- **From:** spec, "Register an app". **Code:** yes at registration (RG-9); an update keeps the other settings
  (UP-11).
- **Needs:** A5, A10.

## F. Accounts

### INV-30 Apps never hold an account's secrets or change the account
- **Given** any app. **Then** through doorman it can never read or set a password, change an address, enable or
  disable an account, or delete one. It can only create an account for a new address, and give or take its own
  roles.
- **From:** spec, "the app cannot change anything else about it". **Code:** yes (IN-12 to IN-15; no other call
  touches an account).
- **Needs:** nothing.

### INV-31 An invitation never emails an active account
- **Given** an invitation. **When** a setup mail is sent. **Then** the account is enabled and never finished its
  setup (address not verified, or password not set). The mail goes to the account's own address. An active or
  disabled account gets no mail.
- **From:** spec, "Invite a person". **Code:** yes (IN-10 to IN-15).
- **Needs:** A10 (only administrators change an address), and that the account does not change between doorman
  reading it and sending the setup mail.

### INV-32 An app learns nothing about accounts that are not its members
- **Given** a user ID that is not a member of app A. **When** A adds or removes roles, removes members, grants, revokes,
  checks or lists allowed items, alone or in lists. **Then** the answer is the same whether the account exists or
  not. Reworded 2026-12-05.
- **The queue** (added 2026-12-06). The queue checks no user and no permission. A payload is the sender's own data,
  passed on unread: it may carry a user ID of someone who is not the receiver's member. That is the sender's doing,
  not doorman's; a user ID names the same person in every app. doorman itself tells the receiver nothing about any
  account.
- **From:** spec, "A stranger's removal still tells the app nothing". **Code:** yes (AR-3, RR-4, GR-5, CK-4, CK-6).
- **From:** design, "How the features meet" ("Users and permissions") and "Rules".
- **Code:** the relay module reads no account, role or grant; the payload goes on as the text that was sent. No test
  pins that it reads no account: it is the absence of any such call.
- **Tests:** relay/domain/test_delivery · test_the_body_carries_the_payload_as_it_was_sent();
  relay/adapters/test_db_queue · test_a_payload_is_stored_and_read_back_byte_for_byte();
  relay/application/test_claim_deliveries · test_the_body_holds_the_delivery_and_the_payload_as_sent().
- **Needs:** nothing. **Two things an invitation does tell**: it returns a user ID for any address (new or existing,
  indistinguishable; assumed acceptable, A11); and IN-4 says in words that another account uses the address as its
  sign-in name; a list of addresses tells the second (IN-4) before anything is invited (IE-5).
- **Upheld, the sentence added:** yes, by reading: the relay module makes no such call. **Proof:** none for it; the
  rest as before (`Access.lean`).

## G. Limits, logs, secrets

### INV-33 A limit refuses before any work, and one caller cannot use up another's
- **Given** a key over its limit in the current window. **Then** the request is refused with 429 before anything is
  changed or sent, and for an address before the token is read (the body, at most 256 KiB, is read first). The
  gate's limits refuse before the operation runs; a list's own counts and the invitation caps refuse after the call
  was checked and before its first change. Counting is atomic. Checks, listings, log pushes, changes, **sends and
  credit calls** are counted apart, so a flood of one cannot block another. Each app's counts are its own. Reworded
  2026-12-06.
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
- **From:** spec, "Limits"; guide, `reference/http-api.md`, "Limits". **Code:** yes (G-02, G-05, G-11, G-20, TH-1 to TH-5, LP-13).
  Reworded 2026-12-05: the invitation caps are counted inside the operation (`MembershipService`): for one address
  after the address is parsed and before anything else; for a list after all the checks, which ask Keycloak about
  each address up to twice. The per-change counts of a list are taken after the gate, before the operation (P-08).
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
- **Needs:** A6. Exclusions: X7; per-address counts are shared behind a proxy (guide, `operators.md`, "Not done yet").
  Since 2026-12-06: The caps are tested when something is queued, so the number waiting can pass a cap by the few
  deliveries that come back from an attempt (at most 4 in flight to one receiver).
- **Upheld:** yes as far as the tests named go. **Proof:** none: limits. A full queue is a switch of the model's send
  (`Credits.lean` · `p35_refused_send`: it takes and queues nothing).

### INV-34 Invitation caps hold
- **Given** app A. **Then** in any minute at most 3 invitations to one inbox get past the limit, alone or in lists;
  each address of a list counts; in any UTC day at most 10 invitations to one inbox and 200 in all **succeed**, even
  when many are sent at once; "inbox" ignores case and a `+tag`. No setup mail is sent beyond these. A failed
  invitation, and each address of a list that stopped before reaching it, does not use up a daily place. A list
  refused by a cap invites nobody. Reworded 2026-12-05.
- **Detail:** an address that is not valid is not counted at all. "No setup mail is sent beyond these" is not exact
  under A7 (a mail sent whose answer was lost gives its daily place back); the minute cap still bounds mail to 3 a
  minute per inbox.
- **From:** spec, "Limits"; guide, `reference/http-api.md`, "Limits"; decisions, "Daily invitation caps count only invitations that succeed".
- **Code:** yes (section 3.2, TH-5, GB-1; INV-22 closes the other way to make a member). Each daily count is taken
  before the invitation runs, in the same atomic statement that tests it, and given back after a failure.
  `MembershipService.invite`, `invite_each`, `_take`, `_give_back`; `access/adapters/apps_quotas.py`; test_invite_each ·
  test_every_limit_is_counted_for_each_address_spellings_once(); access/adapters/test_apps_quotas.
- **Needs:** A6. Exclusions: X4 (a process death keeps one counted, so the cap errs on the safe side), X7, X8.

### INV-35 Log lines are stored under the calling app's name and no other
- **Given** an admitted app A pushes lines, with any labels. **Then** Loki stores them in the one stream
  `app=A`. No label the sender sent becomes a label; only `service` and `container` are kept, beside the line, and
  only as plain names. So A cannot pass for another app or for this machine's containers in a stream selector.
- **From:** spec, "Log intake"; guide, `guide/logs.md`, "What doorman does with a push". **Code:** yes (LP-8, LP-12).
- **Needs:** Loki is reachable only by doorman.

### INV-36 doorman sends a log batch to Loki whole or not at all, and within bounds
- **Given** a push. **Then** doorman sends every line of the batch, in one call, or none of it; and a batch it sends
  was at most 2 MiB packed and unpacked, 1,000 streams, 50,000 lines, each line at most 256,000 bytes and dated
  within the last hour or the next five minutes; and with it the app's data this minute is at most 60 MiB. At most 8
  pushes are in flight per process, 2 per app.
- **From:** spec, "Log intake", "Bounds" and "Places"; decisions, "Log data". **Code:** yes (LP-3 to LP-9, LP-13,
  one call to Loki). The first version also claimed that Loki **stores** it whole or not at all; checked live on
  2026-12-04, that is false: answering 400, Loki kept the valid lines of the batch (X10). doorman's own checks are
  stricter than Loki's but for one: a line more than an hour older than the newest already stored in the stream,
  which doorman cannot know.
- **Needs:** A4 for the places. Exclusions: X5, X7 (up to 120 MiB across a minute's boundary), X10.

### INV-37 Secrets are shown once and kept nowhere
- **Given** any sequence of operations. **Then** a client secret is returned only by the registration and the
  renewal that made it; a registration token only when issued, and only its digest is stored; and no token, secret
  or log line is written to doorman's own logs.
- **The queue** (added 2026-12-06). No payload, no callback token and not the `doorman-callbacks` secret is written
  to doorman's or the dispatcher's logs, put in an error, in an answer to another app, or shown by a `repr`. The API
  process does not hold the `doorman-callbacks` secret at all; only the dispatcher does. A callback token goes to
  one place: the `Authorization` header of the post to the receiver it was issued for.
- **What is kept, so the title is not misread:**
  - A payload is stored in doorman's database only while its delivery is not final. The statement that makes the
    delivery `delivered`, `failed`, `expired` or `cancelled` removes the payload, so both happen or neither (the
    owner's decision, 2026-12-06). A delivery put back to wait for another attempt keeps it. No route returns a
    payload. The delivery's record, without payload, is kept 30 days.
  - A dispatcher keeps each callback token in memory and uses it again until 60 seconds before it ends.
  - The table of lines still to be written (`outcome_lines`, R-INV-11) holds the ID of a delivery or of a
    publication and nothing else: no payload, no token, no name.
- **From:** spec, "Stack and code" and "Log intake"; guide, `reference/http-api.md`, "Register", and `guide/logs.md`. **Code:** yes (IT-3, RG-9, RS-4; by reading every
  `logger` call: they log a method, a path, a status or an error's type; and, since 2026-12-05, one
  `logger.error(..., exc_info=cause)` in the access controller's `_partly`, for an unexpected error that stopped a
  call with lists part-way: its traceback, as the server logs one that answers 500. Those errors come from the access
  module's own stores, which hold IDs, roles and grants, not secrets, tokens or log lines).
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
- **Upheld, what was added:** yes as far as the tests named go. **Proof:** the payload is stored exactly while its
  delivery is not final: `Deliveries.lean` · `p38_count`. What is logged, returned or shown: none.

## H to M. The rules approved on 2026-12-05 (P-01 to P-33)

Approved by the owner on 2026-12-05 as they were proposed; they keep the numbers they were proposed with. Each is
written as it was approved, with one line added: **Upheld** (whether the working tree upholds it, with the sequence
where it does not) and **Proof** (the Lean theorems in `lean/`, or why there is none). Row IDs (LS-…, CE-…) are those
of `decision-matrices.md`, section 7. Test file names are under `tests/` as in the matrices (`access/` is
`tests/modules/access/`, and so on); `sdk/` is `clients/python/tests/`. "No test" means no automated test in the
repository pins the rule; `deploy/e2e.py` and `deploy/sdk_e2e.py` need the running stack and are named as **live**
only. The list forms are `POST /resources/{type}/register`, `/resources/{type}/delete`,
`/resources/{type}/{id}/grant`, `/resources/{type}/{id}/revoke`, `POST /invitations` with a list of addresses,
`POST /users/{id}/roles/add`, `/roles/remove`, `POST /members/remove`.

Approved rules that hold as worded and now cover more code: INV-10 (each hold of a list reads the app again: P-06),
INV-16 (CE-7, CE-8, LA-9, LA-10), INV-21 to INV-24 and INV-31 (each address of a list goes through the single
invitation's steps), INV-25 (an update's title check sits before the "in use" checks and writes nothing), INV-30.

## H. Calls with lists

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
- **Upheld:** yes. **Proof:** `Lists.lean` · `p01_nothing_changed`, `pre_register`, `pre_register_owner`,
  `pre_grant`, `turn_grant`, `turn_delete`, `turn_revoke`. Addresses, ID syntax and invitations are not modelled.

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
- **Upheld:** yes. **Proof:** `Lists.lean` · `p02_register`, `p02_grant`, `p02_remove` (the same writes), `p02_revoke`,
  `p02_delete` (the same stores, read as sets); each entry keeps the single rules: `inv18`, `inv19_order`,
  `inv19_result`, `inv20`. Invitations and role lists: not proved (each address runs the single invitation's steps).

### P-03 At most 100 changes a call; duplicates once; an empty list changes nothing
- **Given** a call with lists. **Then** it makes at most 100 changes (items; people times roles; roles; addresses;
  people), else 422 and nothing changes. An entry given twice counts and is done once. An empty list changes nothing,
  takes no lock, and is still refused for a disabled app or a token from before the cut-off.
- **Code:** `access/application/logic/changes.py` · `bounded`; each list field is capped at 100 entries in the route.
- **Test:** access/application/logic · test_a_call_makes_at_most_a_hundred_changes(); test_grant_roles ·
  test_empty_lists_change_nothing_and_take_no_lock(), "an empty list for a disabled app"; web/routes/test_resources,
  test_members · test_a_list_that_is_not_one_never_reaches_the_controller().
- **Upheld:** yes. Until 2026-12-05 a list delete and a list revoke took the app's lock before they looked at the
  list (H-11); now an empty one reads only the app (the revoke also the item and the roles) without the lock:
  `grants_service.py` · `delete_each`, `revoke_each`. test_delete_resources ·
  test_an_empty_list_changes_nothing_and_takes_no_lock(); test_revoke_roles ·
  test_empty_lists_change_nothing_and_take_no_lock(). **Proof:** `Lists.lean` · `p03_no_entry_no_lock`,
  `p03_empty_has_no_entry`, `p03_empty_still_refused`, `empty_grant_takes_no_lock`, `empty_delete_takes_no_lock`,
  `empty_revoke_takes_no_lock`, `empty_delete_refused_when_disabled`. The number 100 and duplicates are not modelled
  (tests).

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
- **Upheld:** yes. Until 2026-12-05 a Postgres failure inside the first entry, after a write, answered 500 (H-10). Now
  the writes of every hold sit in `part_way(done, writing=True)` (`changes.py`): whatever fails from a hold's first
  write on is answered "some of its changes may have been made", 503 for a dependency, Postgres or anything
  unexpected (which is logged with its traceback: `controller.py` · `_partly`), 422 for a refusal. Before the first
  write of the first entry the plain answer stays (the refusal, the plain 503, or 500 for Postgres), and nothing was
  written. It covers register, delete, grant, revoke, invite, remove members, and `POST /users/{id}/roles/remove`
  with `member` among the roles (`remove_roles_each`). The single calls are outside this rule and unchanged (RR-3
  503, RR-7 500). The safe side is wider by one case: a first write that itself fails without effect also answers
  "may have been made" (as H-8). H-14, decided by the owner 2026-12-05: `POST /users/{id}/roles/add`
  (`add_roles_each`) and `/roles/remove` without `member` answer the same way once their one write to Keycloak has
  failed (a dependency, or anything unexpected, which is logged); their checks, the lock and the read before the
  write stay plain, and the single-role routes are unchanged. access/application/test_add_roles_each,
  test_remove_roles_each. These two forms are not modelled in Lean (one hold, one write).
  **Proof:** `Lists.lean` · `p01_nothing_changed` (every answer but "done" and "may have been made", the 500
  included, was given with nothing written), `p04_done`, `p04_in_hold`, `p04_refused_at_turn`,
  `first_entry_failure_says_may_have_been_made`, `list_delete_failure_says_may_have_been_made`,
  `remove_one_failure_says_may_have_been_made`; the safe side: `h8_may_have_been_made_when_nothing_was`,
  `first_write_fails_and_may_have_been_made_is_said`; without `writing`: `mutant_no_writing_flag`,
  `mutant_no_writing_flag_delete`.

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
- **Upheld:** yes. **Proof:** `Lists.lean` · `p05_register` with `resend_not_taken`, `p05_grant`, `p05_revoke`,
  `p05_delete`, `p05_remove` with `left_write`: sent again with nothing else in between, the stores end, read as sets,
  where the call succeeding once ends. Invitations sent again: not proved (tests).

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
- **Upheld:** yes. **Proof:** `Lists.lean` · `p06_write_under_lock`, `p06_hold_reads_again`; `Interleaving.lean` ·
  `inv10_returned` and the other INV-10 theorems, which now cover a call that takes the lock once for each entry
  (step `cNext`), `reach_list_stopped_by_renewal`, `reach_list_stopped_by_disable`; without the second reading:
  `mutant_list_checks_once`.

### P-07 A long list does not keep the app's other changes waiting for the whole list
- **Given** a list of items to register, people to grant, addresses to invite or people to remove. **Then** the
  lock is held for one entry at a time, so another change of the app waits for one entry at most.
- **Code and test:** as P-06.
- **Not true of two forms, by the code's own choice:** a list delete and a list revoke hold the lock once for the
  whole list. Kept by the owner, 2026-12-05 (H-4): the rule stands with this exception, and the sign-in spec gives
  way.
- **Upheld:** yes, with the exception. **Proof:** not a safety rule (waiting times are not modelled); the shape is
  reached in `Lists.lean` · `reach_change_between_entries`, and the exception in `list_delete_holds_the_lock_throughout`.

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
- **Upheld:** yes as far as the tests named go. **Proof:** none: counting on one counter (limits are left out of the
  model).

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
- **Upheld:** yes. **Proof:** `Lists.lean` · `p09` (at every write of an owner's grant, nobody else holds a role on
  the item), `pre_register_owner`, `reach_item_taken_at_its_turn`; without the second reading: `mutant_no_owner_recheck`.

### P-10 A list delete leaves doorman's record whole or untouched
- **Given** a list delete. **Then** every item must be registered or none is deleted; the grants leave OpenFGA
  first; then the items and their grant records leave Postgres in one transaction. After any failure every item is
  still registered and every grant is still on record (some without effect), so INV-20 holds and the call can be
  sent again.
- **Code:** `GrantsService.delete_each`; `db_records.py` · `remove_resources`.
- **Test:** test_delete_resources ·
  test_a_failure_leaves_every_item_registered_and_every_grant_on_record_so_the_call_can_be_sent_again().
- **Upheld:** yes. **Proof:** `Lists.lean` · `p10`, `p10_failure`, `inv20`; without the one transaction:
  `mutant_delete_not_one_transaction`.

## I. Reading

### P-11 Several permissions in one check: each answer is the single check's
- **Given** `POST /check` with a list of permissions for one person and one item. **Then** the list holds 1 to 20
  different permissions, each answered exactly as a single check would answer it; one permission a single check
  would refuse refuses the whole call; a failure gives no answer at all (INV-16). It counts as one check.
- **Code:** `GrantsService.allows_each`; `web/routes/resources.py` · `check`.
- **Test:** access/application/test_check_each · test_each_answer_is_what_a_single_check_gives(), and the cases of test_check_each();
  web/routes/test_resources · test_several_permissions_count_as_one_check().
- **Upheld:** yes. **Proof:** `Access.lean` · `p11_answers`, `p11_refused`, `inv15_each`, `inv16_each`, `inv32_each`.
  "Counts as one check" is a limit, not modelled.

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
- **Upheld:** yes. **Proof:** `Access.lean` · `p12_listed`, `p12_complete`, `p12_page`, `inv15_list`, `inv32_list`,
  `inv16_list`, `inv24_list`, `inv08_lists`. Reads across several pages are not modelled.

### P-13 An app reads its own definition, and only its own
- **Given** `GET /apps/self` by app A. **Then** the answer is the definition A last registered or updated
  successfully, branding included; a failed update is never read back. A disabled app, or a token from before the
  cut-off, is refused 401. No request can name another app. It is counted with changes.
- **Code:** `RegistrationService.definition`; `web/routes/registration.py`.
- **Test:** apps/application/test_read_definition (5 cases) ·
  test_an_update_that_succeeded_is_read_back_and_one_that_failed_is_not(),
  test_an_app_reads_only_its_own_definition(); web/routes/test_registration ·
  test_reading_the_definition_is_counted_with_changes().
- **Upheld:** yes. **Proof:** part: `Names.lean` · `only_a_save_writes` (a failed update is not read back, for the
  title); the gate is `Registration.inv01`. The rest: tests.

## J. Registration and requests

### P-14 No registration token is issued for a name already registered, or held as a title
- **Given** an operator asks for a token for a name doorman already has an app for. **Then** 409, and no token is
  stored. A name taken later, or held only by a leftover Keycloak client, is still found taken at registration
  (RG-3, RG-4).
- **Given** an operator asks for a token for a name another app, enabled or disabled, holds as its title (compared as
  P-17 compares). **Then** 409 "The name '…' is the title of the app '…': that app must change its title first.", and
  no token is stored. A title set after the token was issued is still found at registration (RG-10), and that
  refusal leaves the token unused. Decided by the owner 2026-12-05 (H-3).
- **Code:** `RegistrationService.issue_token`; `Definition.title_holder`; `web/routes/operator.py`.
- **Test:** apps/application/test_issue_token · "a name already registered gets no token", "a name that is another
  app's title gets no token, and the answer names that app", test_a_disabled_apps_title_holds_its_name_too(),
  test_a_token_issued_before_its_name_was_taken_finds_it_taken(),
  test_a_token_issued_before_a_title_took_its_name_still_finds_the_name_refused_and_stays_unused(),
  test_a_name_held_only_by_a_leftover_client_still_gets_a_token_and_registration_finds_it_taken();
  apps/domain/test_definition · test_the_app_holding_a_name_as_its_title_is_found(); web/routes/test_operator ·
  "the reason a name is taken".
- **Upheld:** yes. **Proof:** `Names.lean` · `p14_issue`, `p14_no_token_for_a_name_or_title_held`,
  `p14_title_set_after_the_token`; `Registration.lean` · `inv05_issue`.

### P-15 No request body over 256 KiB is read or parsed
- **Given** any route but `/logs` (which keeps its own 2 MiB). **When** the body is over 256 KiB, declared or as it
  arrives, or its declared length is not a number. **Then** 413, before the token is looked at and before anything
  is parsed; the connection is closed. Every body a valid call can send fits.
- **Code:** `web/body_limit.py` · `BodyLimit`.
- **Test:** web/test_body_limit · test_a_body_over_256_kib_is_refused_before_the_token_is_checked(),
  test_a_body_up_to_the_limit_reaches_the_route_whole(), test_logs_keep_their_own_larger_limit(),
  test_the_largest_bodies_a_call_may_send_fit().
- **Not covered:** a 413 is counted against no limit, and nothing bounds how slowly a body may arrive (it is read
  before the address is counted; see INV-33).
- **Upheld:** yes as far as the tests named go. **Proof:** none: sizes and the order of middleware.

## K. Branding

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
- **Upheld:** yes as far as the tests named go; the theme's second check has no test. **Proof:** none: syntax, and a
  template.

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
  undo fails too, until an administrator deletes the client (guide, `operators.md`, "If a registration fails") or the app's next
  update succeeds. A title set after a token was issued still blocks that name at registration (P-14). It costs
  something of INV-08.
- **Upheld:** yes. **Proof:** `Names.lean` · `p17` (every reachable state, requests at once), `p17_one_title`,
  `p17_not_reserved`, `p17_saved_under_the_lock`, `p17_registered_under_the_lock`, `mutual_exclusion`,
  `nothing_slow_under_the_lock`, `refused_update_is_undone`, `refused_registration_is_undone`; without the shared lock
  or the second comparison: `mutant_no_shared_lock`, `mutant_no_second_comparison`. Folding (case, spaces, width) and
  the reserved words are not modelled.

### P-18 Only doorman writes an app's brand, and writes all of it every time
- **Given** a registration or an update. **Then** the client's four brand attributes are all written, empty when
  unset, so branding that was dropped is cleared; the client's other attributes are sent back as they were.
- **Code:** `keycloak_identity.py` · `_brand`, `create`, `update`.
- **Test:** apps/adapters/test_keycloak_identity · test_a_branded_client_carries_every_brand_attribute(),
  test_an_update_that_drops_branding_clears_every_brand_attribute(); test_db_repos ·
  test_a_definition_stored_before_branding_reads_as_unbranded().
- **Needs:** A5 (nobody edits the attributes by hand; the theme's second check is what holds if someone does).
- **Upheld:** yes as far as the tests named go. **Proof:** none: Keycloak client attributes.

### P-19 Every sign-in page says it is doorman's
- **Given** any app's sign-in page, branded or not. **Then** it carries the line "Sign-in by doorman", which no
  branding removes or replaces.
- **Code:** `brand.ftl`. **Test:** no test.
- **Upheld:** by reading `brand.ftl` only. **Proof:** none: what a page shows.

## L. Members only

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
- **Needs:** A10. Not covered: tokens already issued, and X3.
- **Upheld:** yes for the flows. **Proof:** `MembersOnly.lean` · `p20_browser`, `p20_reset`, `ends_with_member`, under
  the assumption, stated in the file, that Keycloak runs a flow as its processor is modelled and binds `app-browser`
  by the policy. The set-password link runs no flow of the realm file: not proved, and no automated test (H-7).

### P-21 The member step fails closed
- **Given** an app's client. **Then** it is made disabled and is enabled only once its `member` role exists, so
  there is no moment at which the policy does not yet apply to it and anyone could sign in. In `app-browser`, a
  client with no `member` role is refused. If the step is missing from the server, the flow cannot run and nobody
  signs in to an app.
- **Code:** `keycloak_identity.py` · `create`; `RequireAppMember.java`; authenticator config
  `clients-without-member-role = refuse` (browser), `allow` (reset, for the account console and Grafana).
- **Test:** apps/adapters/test_keycloak_identity · test_a_new_client_is_enabled_only_once_its_member_role_exists().
  The rest: no test.
- **Upheld:** yes. **Proof:** `MembersOnly.lean` · `p21_never_open`, `p21_members_only_at_every_moment`,
  `p21_fails_closed`, `p21_browser_refuses_client_without_role`; "the flow cannot run if the step is missing" is
  Keycloak's, not proved.

### P-22 A refusal for not being a member is not a failed sign-in
- **Given** a refused non-member. **Then** they see a page saying the account is not a member of this app, with one
  way on: sign in with another account, which ends the session and starts again. The refusal does not count towards
  Keycloak's lock-out, and submitting the page again shows it again.
- **Code:** `RequireAppMember.java`; `doorman-refused.ftl`. **Test:** no test.
- **Upheld:** yes for the step. **Proof:** `MembersOnly.lean` · `p22_never_a_failure`, `p22_refused_by_cookie`,
  `p22_refused_after_password`, `p22_posting_again`. The page's words, and that Keycloak counts no challenge towards
  lock-out: not proved.

### P-23 An app's client offers the browser sign-in and its own service account, nothing else
- **Given** a registered app. **Then** the implicit flow and direct (password) grants are off, and doorman never
  turns on device or token-exchange grants.
- **Code:** `keycloak_identity.py` · `create`.
- **Test:** test_keycloak_identity · test_a_new_client_cannot_see_other_apps_roles_and_uses_pkce().
- **Upheld:** yes as far as the test named goes. **Proof:** none: Keycloak client settings.

### P-24 Bringing an existing realm up to date adds and never overwrites
- **Given** a realm made before members-only. **When** `deploy/keycloak/members_only.py` is run, any number of
  times. **Then** it adds the flows, the client policy and profile, the login theme and the reset flow only where
  they are missing; a flow or policy of the same name that differs stops it and is left alone.
- **Code:** `deploy/keycloak/members_only.py`.
- **Test:** sdk/test_members_only · test_a_missing_flow_is_made_as_the_realm_file_says(),
  test_running_again_changes_nothing(), test_a_flow_of_the_same_name_that_differs_stops_it_and_is_left_alone(),
  test_client_policies_are_added_beside_the_realms_own(), test_a_client_policy_of_the_same_name_that_differs_stops_it().
- **Upheld:** yes as far as the tests named go. **Proof:** none: a script against Keycloak's admin API.

## M. Sessions in the Python client

All in `clients/python/src/doorman_client/sessions.py`, `stores.py`, `keys.py`; tests in sdk/test_sessions.

### P-25 The browser holds a random ID, never a token
- **Then** the session cookie holds only a random ID; the tokens stay in the store, under a digest of that ID, so
  nothing read from the store works as a cookie. The cookie is `HttpOnly`, `SameSite=Lax`, for the whole site, named
  after the app; over HTTPS also `Secure` with the `__Host-` prefix.
- **Test:** test_the_store_given_is_used_and_holds_no_session_id_as_its_key(),
  test_cookies_are_http_only_lax_and_for_the_whole_site(), test_one_redirect_address_sets_the_cookie_and_the_origin().
- **Upheld:** yes as far as the tests named go. **Proof:** none: cookie attributes and randomness.

### P-26 A sign-in is finished only by the browser that started it, once, within ten minutes
- **Then** `finish` makes a session only when the browser carries the sign-in cookie `start` gave it, the `state`
  matches, no parameter is given twice, Keycloak sent a code and exchanges it with the verifier (PKCE, S256).
  Every sign-in makes a new session ID. The redirect address is one the definition lists, on the deployment's origin.
- **Test:** test_a_sign_in_that_is_not_right_is_refused_and_makes_no_session(),
  test_a_repeated_query_parameter_is_refused(), test_a_callback_replayed_is_refused_without_asking_keycloak_again(),
  test_each_sign_in_is_a_new_session(), test_finish_exchanges_the_code_with_the_verifier_and_the_apps_secret(),
  test_a_redirect_address_the_definition_does_not_list_is_refused(),
  test_start_refuses_an_address_that_is_not_this_deployments().
- **Upheld:** yes. "Within ten minutes" is the sign-in cookie's `Max-Age` only (`sessions.py:123`): the browser
  enforces it, the client does not check a time. **Proof:** `Client.lean` · `p26`, `p26_no_cookie`, `finish_session`.
  The redirect address's text is not modelled.

### P-27 Only a member has a session that answers
- **Then** `finish` gives no session to an account that is not a member, and `user` answers only with a token that
  passes the client's own check (A9): signature, issuer, expiry, audience, issued to this app, `member`. After a
  removal the session answers "no access" from the next renewal, at most five minutes later.
- **Test:** test_someone_who_is_not_a_member_gets_no_session(), test_a_renewal_that_says_the_person_left_is_no_access().
- **Upheld:** yes. **Proof:** `Client.lean` · `p27_finish`, `p27_user`, `verify_ok`, `verify_non_member`,
  `x3_renewal_after_removal`. The five minutes are Keycloak's (A10).

### P-28 A change must come from the app's own pages
- **Then** for any method but `GET`, `HEAD` and `OPTIONS`, `user` first requires exactly one `Origin` header equal
  to the app's origin, before the session is read; else it refuses, with or without a session.
- **Test:** test_a_change_from_another_origin_is_refused_before_the_session_is_read(),
  test_a_forged_request_is_refused_even_without_a_session(), test_two_origin_headers_are_refused(),
  test_the_apps_own_origin_and_safe_methods_pass().
- **Upheld:** yes. **Proof:** `Client.lean` · `p28`, `p28_origin`, `p28_safe`; `mutant_origin_not_first`.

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
- **Upheld:** yes, since 2026-12-05 also with several processes on one store (H-12, the owner's decision). A `Store`
  has a fourth method, `replace(key, value, seconds) -> bool`, which keeps a value only if the key still holds one
  that has not expired, in one step; a renewal writes its tokens back with it (`sessions.py` · `_renew`, `_keep`;
  `stores.py`), and a client made with a store that has no `replace` is refused (`TypeError`). Tests added:
  test_a_session_another_process_ends_during_a_renewal_is_not_written_back(),
  test_the_memory_store_replaces_only_a_value_it_still_holds(),
  test_a_store_without_replace_is_refused_when_the_client_is_made(). **Needs:** that a store's `replace` is one step,
  as its docstring demands; the client cannot check it. **Known limit, left open:** X12. **Proof:** `Client.lean` ·
  `p29_never_comes_back` (any number of processes and event loops: once ended, the store never holds the session
  again), `p29_write_back_is_one_step`, `p29_one_at_a_time`, `p29_refused_ends`, `p29_failure_keeps`,
  `p29_refused_leaves_newer`, `p29_reread`, `p29_reread_gone`, `end_in_another_process_stays_ended`; with a read then
  a set in place of `replace`: `mutant_read_then_set`, `mutant_read_then_set_still_renews`; X12 is reached:
  `p29_refused_renewal_deletes_tokens_just_stored`. "No longer than Keycloak would renew it" (a store's expiry) and
  `MemoryStore.replace` itself are not modelled.

### P-30 Signing out always works
- **Then** `end` forgets the session, asks Keycloak to end its own, clears the cookie and gives Keycloak's sign-out
  address; it does not fail for want of a session or of Keycloak.
- **Test:** test_end_forgets_the_session_ends_keycloaks_and_gives_its_sign_out_address(),
  test_end_without_a_session_still_clears_the_cookie(), test_end_works_when_keycloak_cannot_be_reached().
- **Upheld:** yes. Until 2026-12-05 `end` raised when the issuer was not given, not yet learned and Keycloak was out
  of reach (H-13). Now it catches that, and the address is `home_url`, else the root of the app's own origin, else
  `/`; the session is forgotten and the cookie cleared as always. sdk/test_sessions ·
  test_end_works_when_the_issuer_is_not_yet_known_and_keycloak_cannot_be_reached() (2 cases). In that case the address
  is not Keycloak's sign-out address, which the rule's words name: Keycloak's page cannot be named then.
  **Proof:** `Client.lean` · `p30`, `p30_forgets`, `p30_address`, `p30_issuer_unknown_and_keycloak_down`; without the
  catch: `mutant_end_needs_the_issuer`.

### P-31 No secret, token, code, state or cookie value is shown
- **Then** none appears in an error, a log line or a `repr`; Keycloak's own words are never repeated.
- **Added 2026-12-06.** Nor does a payload or a callback token appear in an error or a `repr` of the Python client; a
  refused delivery's error holds neither the token nor the body.
- **Test, for what was added:** sdk/test_deliveries · test_no_token_or_payload_shows_in_the_error_or_the_repr();
  sdk/test_jobs · test_a_sent_job_shows_no_payload(),
  test_a_publish_refusal_is_a_doorman_error_without_the_payload().
- **Test:** test_no_secret_token_code_or_cookie_shows_in_errors_logs_or_reprs().
- **Upheld:** yes as far as the test named goes. **Proof:** none: what is written to errors and logs.

### P-32 The default store cannot grow without end
- **Then** the in-memory store keeps at most its size (100,000 by default), dropping what expired first, then the
  oldest; a cookie header over 16 KiB is not read.
- **Test:** test_the_memory_store_keeps_at_most_its_size_dropping_the_oldest(),
  test_the_memory_store_drops_what_expired_before_anything_still_good(),
  test_a_cookie_header_past_its_cap_is_not_read().
- **Not covered:** the in-memory store is per process; several processes need a shared store (the docstring says so).
- **Upheld:** yes. **Proof:** `Client.lean` · `p32`, `p32_expired_first`, `memSet_has`. The 16 KiB cap: test only.

### P-33 `require` with a list passes only when every permission is held
- **Then** in the client, a list of permissions is a pass only when all are held; an empty list is an error, never
  a pass; the list answer of `can` is true only when every answer is true.
- **Code:** `clients/python/src/doorman_client/items.py`, `client.py`.
- **Test:** sdk/test_lists · test_require_with_a_list_needs_every_permission(),
  test_require_with_an_empty_or_mixed_list_is_an_error_never_a_pass(),
  test_require_with_a_list_verifies_a_token_first().
- **Upheld:** yes. **Proof:** `Client.lean` · `p33_require`, `p33_empty`, `p33_verify_first`, `p33_truth`, `p33_can`,
  `p33_can_failure`; `mutant_empty_list_passes`, `mutant_plain_dict_truth`.

## N. The queue and credits (P-34 to P-38)

Approved by the owner on 2026-12-06 as they were proposed; they keep the numbers they were proposed with. Each is
written as it was approved, with the line **Upheld** and **Proof** added, as in sections H to M. Test file names are
under `tests/` (`relay/` is `tests/modules/relay/`, `credits/` is `tests/modules/credits/`, `apps/` is
`tests/modules/apps/`, `web/` is `tests/web/`, `worker/` is `tests/worker/`, `kernel/` is `tests/kernel/`); `sdk/` is
`clients/python/tests/`. A name with `()` is a test of the file named before it. A name in double quotes is a row
(`id=`) of a table test in that file. **Live** means a check of `deploy/e2e.py`, by its text; it needs the running
stack with Postgres and two dispatchers. The other tests run on SQLite with fakes, where no two transactions really
run at once. H-15 to H-41 are in `proposed.md`.

### P-34 Delivery only with consent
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
  a disable that is committed before these reads begin, and not undone before its own read is made, therefore stops
  the post.
- **A post that is no longer allowed is not made.** Nothing is sent. The delivery goes back to `pending`, due at
  once, and the attempt is not counted (P-38). Then, as for any waiting delivery: the next claim or sweep cancels it
  and gives back what a job spent, if it is still not allowed (R-INV-25); it is taken again, under the same attempt
  number, if it is allowed again by then; and one for a disabled receiver waits. A pace credit taken for the
  attempt is not given back (P-36).
- **If the read fails** (the database does not answer, or a stored definition cannot be read), nothing is posted
  and nothing is written. The delivery is left to its lease, and that attempt counts (P-38).
- **What is left between the read and the post.** The reads take no lock and are not one instant with the post:
  after them the endpoint's name is looked up (at most 3 seconds) and the connection made (at most 3 seconds, and over HTTPS 3 more to secure it). A
  change committed in that time does not stop the post. The outer bound is the lease: the time is read after these
  reads, and doorman does not decide to post once 45 seconds have passed since its delivery was claimed. A process
  that stalls after deciding can send later. A round still lists at most 100 receivers and visits no new one once 5
  seconds have passed.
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
- **Upheld:** yes, as reworded 2026-12-07 in two sentences (`proposed.md`, H-38 and H-41). H-38: the three reads
  just before the post are made one after another, so a disable or a withdrawal committed before they begin stops the
  post only if it still stands when its own read is made; the rule now says "and not undone before its own read is
  made". H-41: the 45 seconds bound the time the attempt reads, and the post is made after that read; the rule now
  speaks of the decision to post, and says a process that stalls after it can send later. That a round cancels on
  what it read earlier (H-39) is said in INV-25 since the same day. **Proof:** `Deliveries.lean` · `p34_post` (every
  post is made by an attempt whose own reads allowed it, to the URL they gave, the time read less than 45 seconds
  after the claim's), `allowed_facts` (what "allowed" is), `p34_reads` (each read is of the database at its own
  step), `p34_refused_never_posts`, `p34_claim`, `reading_facts`, `cancelled_only_as_read`; the runs `run_delivered`,
  `run_event_delivered`, `run_withheld`, `run_withheld_then_cancelled`, `run_withheld_same_number`,
  `run_address_changed`, `run_disabled_receiver_waits`, `run_disabled_sender`; the cases the words of 2026-12-07 name:
  `reads_not_one_moment` (H-38), `stale_reading_cancels` (H-39), `stall_after_the_time_is_read` (H-41). Not modelled:
  the check made when the call is made, which copies a publish makes, a skip and its lines, the bounds of a round.

### P-35 No charge without a job, and no job without the charge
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
- **Upheld:** yes. **Proof:** `Credits.lean` · `p35_send` (neither or both, whatever stops it and whatever it
  answers), `p35_refused_send`, `p35_key_again`, `p35_publish`, `p35_publish_no_copy`, `takeAll_exact` (once for each
  job, from each balance named that exists), `takeAll_others` (a balance that does not exist is passed over);
  the runs `run_paid_send`, `run_three_targets`, `run_short`, `run_missing_balance`, `run_key_again`,
  `run_no_key_twice`, `run_stop_after_take`, `run_publish_no_copy`; with the take in a transaction of its own:
  `mutant_two_transactions`. Not modelled: the refusals 401, 404, 413 and 422, the time a 402 names, and the 24
  hours of a key (a step that may be taken at any time).

### P-36 A refund at most once, never above capacity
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
- **Upheld:** yes. **Proof:** `Credits.lean` · `p36_at_most_once`, `p36_job` (a delivery was given back exactly
  when it is a job that spent something and is failed, expired or cancelled), `p36_same_transaction`, `p36_publish`,
  `p36_by_name`, `give_bounds`, `give_at_capacity`, `p37_never_above`; the runs `run_refund`,
  `run_failed_and_delivered`, `run_refund_lost`, `run_refund_dropped`, `run_refund_to_new_balance`,
  `run_publish_one_copy_final`, `run_publish_refund`, `run_publish_delivered`, `run_publish_never_refunded`,
  `run_pace`; with a safeguard off: `mutant_refund_apart`, `mutant_one_copy_enough`, `mutant_no_mark`,
  `mutant_uncapped`. That the amounts given back add up to what was spent is shown by the runs, not proved in
  general. Not modelled: the 30 seconds and the 30 days.

### P-37 A balance is never above its capacity, and never below zero but by `charge`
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
- **Upheld:** yes. **Proof:** `Credits.lean` · `p37_never_above` (every reachable state), `p37_below_zero_only_by_charge`
  (after any step but a `charge`, a balance below zero was there before, at that amount or lower), `take_bounds`,
  `take_refused_in_debt`, `give_bounds`, `refilled_le`, `reset_fills`, `charge_amount`, `create_same`,
  `create_differs`, `create_keeps_debt`, `p37_charge_own`; the runs `run_charge_below_zero`, `run_debt`, `run_reset`,
  `run_create_again`, `run_create_keeps_debt`; `mutant_uncapped`. Each change is one step of the model, which rests
  on the row lock (A6); the order of the locks and the calendar's boundaries are not modelled.

### P-38 `delivering` is never dropped: only a result or a run-out lease moves it
- **Given** a delivery that is `delivering` (one attempt is in flight). **Then** only two things change its status,
  attempts, lease or payload:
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
- A cancel, the expiry, a disable, a withdrawal of consent and the clean-up of old records never change those of a
  `delivering` delivery. The clean-up may clear its `key`, once the key's 24 hours are over. A cancel that finds it
  `delivering` leaves it and does not list it as cancelled. Once it is `pending` again, they apply as to any waiting
  delivery. A disable or a withdrawal of consent that the dispatcher reads just before the post does not drop the
  delivery either: the dispatcher itself puts it back to wait.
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
- **Upheld:** yes, as reworded 2026-12-07 (`proposed.md`, H-40): the clean-up of old records clears the `key` of a
  delivery accepted more than 24 hours ago, also of one that is `delivering`, and the rule now says it may; its
  status, count, lease and payload are not touched. **Proof:** `Deliveries.lean`, for any number of dispatchers · `p38_only_a_result_or_a_lease`
  (whatever step is taken, a `delivering` row is as it was, or the step is the result or "not made" written by the
  claim that took it under that number, or a put-back at or after the lease's end), `p38_never_a_seventh` (at most
  one post under each number, only under 1 to 6), `p38_count`, `p38_not_made`, `p38_late_result`, `p38_put_back`;
  the runs `run_six_then_failed`, `run_lost_lease`, `run_sixth_lost`, `run_late_result`,
  `run_result_after_the_lease`, `run_too_late_to_post`, `run_in_flight_is_left`, `run_not_made_lost`; with a
  safeguard off: `mutant_release_twice`, `mutant_sixth_put_back`, `mutant_unguarded_result`, `mutant_clock_ahead`
  (A3). Not modelled: `due_at` and the waits, the row another transaction holds (a step not taken), the `key`, and
  everything under "Not promised".

---

## The owner's answers (2026-12-04)

| | Question | Answer |
|---|---|---|
| 1 | Disable against a running enable (INV-09) | A disable always wins over an enable that began before it, whether or not the disable succeeds; made atomic in the database. Done: a disable counter, compare-and-set |
| 2 | Log pushes in flight (INV-11) | Not acceptable: checked again immediately before storing. A tiny window between that check and Loki's write is acceptable (X9) |
| 3 | Old app-wide roles on a new invitation (INV-23) | Cleared, as item grants are; a failed invitation's rollback must still be right. Done |
| 4 | Narrowing a role (INV-25, UP-12) | Stays as it is |
| 5 | How far X1 reaches (INV-10) | Nothing admitted on a token from before the cut-off ever changes anything after it: for every access change and the definition update, under the lock. X1 closed |
| 6 | Clocks (INV-12) | Not asked; assumed (A3): doorman's and Keycloak's clocks agree to the second |
| 7 | One process (A4) | Several copies may run later; change nothing now, list what is per process (guide, `operators.md`). The invariants are restated with the 30-second delay |
| 8 | What an invitation tells (INV-32) | Not asked; assumed (A11): returning the user ID for any address is acceptable |
| 9 | Failed invitations and the daily caps (X4); a byte quota for logs (X5) | Daily caps count only invitations that succeed, safe under concurrency; the minute cap counts every attempt. 60 MB of unpacked data per app per minute, 429 with `Retry-After` beyond. Done (60 MiB, counted as Loki counts: line and kept labels) |

## The owner's answers (2026-12-05)

| | Question | Answer |
|---|---|---|
| 1 | The rules and rewordings of `proposed.md` (P-01 to P-33; R-INV-05, 08, 15, 17 to 20, 27 to 29, 32 to 34; R-X2, R-X3; R-A9, R-A10) | All approved as proposed. Folded into this page |
| 2 | H-1, H-2 | Closed in the code the same day (the token is claimed before names and titles are compared; one lock shared by all apps for names and titles) |
| 3 | H-3: a title can block a name | Titles and names keep one space; no token is issued for a name another app holds as its title (P-14) |
| 4 | H-4: a list delete and a list revoke hold the app's lock for the whole list | Kept as it is. P-07 stands with its exception; the sign-in spec gives way |
| 5 | H-5: a reserved word is refused as a title only when it is the whole title | Kept as it is. A title that starts with a reserved word, or looks like one in other letters, is accepted; "Sign-in by doorman" (P-19) is the guard |
| 6 | H-10, H-11, H-13: the code did less than P-04, P-03 and P-30 say | The code was changed the same day to do what the rules say |
| 7 | H-12: a session ended in one process could be written back by a renewal in another (P-29) | A `Store` gained an atomic `replace`; a renewal writes back with it; a store without it is refused. The other half (a refused renewal deleting tokens another process just stored) is a known limit, not decided further: X12 |
| 8 | H-14: adding roles, or removing roles without `member`, in a list answered the plain 503 when the one write failed (P-04 to the letter) | Both calls give the long message: "some of its changes may have been made". Changed in the code the same day |

## The owner's answers (2026-12-06)

The owner approved, as they were proposed, the exact words of every rule and rewording `proposed.md` held for the
queue and credits: R-INV-06, 07, 08, 10, 11, 25, 32, 33, 37, R-P-31, R-A9, R-A10 and P-34 to P-38. They are folded
into this page. What the owner decided on the way, as `proposed.md` recorded it:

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

## What the Lean model in step 2 would hold

Written before the proofs. What the proofs now hold, file by file, is in `lean/README.md`.

**Include**

| | Why |
|---|---|
| The four stores as plain data: apps (definition, disabled, count of disables, cut-off), registration tokens (name, used, expiry); Keycloak (clients on or off, secret version, accounts, role mappings); OpenFGA (grant tuples); Postgres records (items, grants) | Every invariant is a statement about these |
| Access tokens as (client, subject, issued-at, secret version), with time as a counter that only grows; each change carries the issued-at of the token it was admitted on | INV-01, 02, 10 to 14 |
| Each operation as its **steps**, one per external call, where any step may fail; a Keycloak step may fail after taking effect (A7) | INV-06, 13, 19, 20 are about what a failure leaves. They were designed to hold after any prefix of steps, so "the process dies" comes for free for those |
| The gate as a separate step from the operation, the second check under the lock (or before Loki), and the per-app lock as mutual exclusion over the steps of changes | Makes INV-09, 10, 11 statable, and X1, X9 explicit exclusions |
| Interleaving of operations on **one app**: disable, enable, renew, one change, one push | Where the races were. Small enough to enumerate |
| Check as a pure function of (definition, person's roles, enabled, grants), and the "in use" rule of update | INV-15, 17, 24, 25 |
| Isolation as a frame property: an operation by app A leaves every part of the state keyed by B unchanged | INV-07, 08 |

**Leave out**

| | Why |
|---|---|
| Rate-limit numbers and windows | Arithmetic on one counter; tests cover it. At most: "a refused request does no work" |
| Parsing: snappy, protobuf, labels, address and URI patterns | Not business rules; well covered by tests (38 and 19 cases) |
| HTTP status codes | X6; a mapping, not a rule |
| Token lifetimes, refresh tokens, Keycloak's sessions and sign-in pages | Keycloak's, taken as A1, A2, A10 |
| The 30-second answer as real time | Model it as "a check may use a person's state from any moment since the last change made through doorman"; state INV-15 and 19 modulo that |
| Memory per process; fairness and waiting times of the lock; liveness in general | A4 is stated through the 30-second answer above; safety only |
| Loki's own behaviour | INV-35 is about what doorman sends |

**Recommendation.** Two layers. First a sequential model where each operation is a list of steps with failure
points: it carries most invariants (01 to 08, 13 to 25, 27 to 32, 35) and is cheap. Then a small interleaving
model for one app with only disable, enable, renew, one change and one push: it should prove INV-09, INV-10,
INV-11 (modulo X9) and INV-14, and, with the disable counter or the second check removed, find the counter-examples
of the first version. State X1 to X11 and A1 to A11 as explicit
hypotheses, so each theorem says what it rests on. Do not model concurrency anywhere else: the lock makes the rest
sequential, and that is itself one lemma worth proving.
