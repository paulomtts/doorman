# Invariants

Step 1 of 2: what must always hold, or never happen, whatever anyone does in whatever order. Step 2 proves them in
Lean 4. Row IDs (`AU-6`, `RR-5`…) are in `decision-matrices.md`. Revised on 2026-12-04 after the owner answered the
questions at the end (recorded there) and the code was changed to match; each invariant describes the working tree
as it now is.

**Actors.** Operator. Registered app (enabled). Disabled app. Invited person (has `member`, has not set a
password). Member. Removed person. Anonymous (no token, or a token that proves nothing).

**How each invariant is written.**
*Given / When / Then* in plain words. **From**: a document (with file), or *inferred* by me from the code and tests.
**Code**: whether I believe the working tree upholds it: **yes**, **no** (with the exact sequence) or **unsure**.
**Needs**: the assumptions, by the letters below.

Short names for the documents: **spec** is `docs/superpowers/specs/2026-12-03-doorman-design.md`; **README** is
`README.md`; **decisions** is the spec's section "Rule decisions (owner-approved 2026-12-04)".

## Summary

37 invariants. I believe the code upholds all 37, as each is now stated, under the assumptions and exclusions below.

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

## Assumptions

| | Assumption |
|---|---|
| **A1** | Keycloak signs honestly and keeps its keys: nobody can forge `azp` (the client), `sub`, `iat` or the audience of a token. A client's service account ID never changes. |
| **A2** | Keycloak issues no token to a disabled client, and none on an old secret once a renewal has been answered. |
| **A3** | Keycloak's clock and every doorman process's agree to the second, and doorman's do not go back. Approved by the owner, 2026-12-04. |
| **A4** | Any number of doorman processes against one Postgres (the owner: several may run later; one runs today). What lives in each process's memory is per process: the 30-second answers about people (a change made through one process shows in checks at once there, within 30 seconds elsewhere), the count of who waits for one app's lock (10 per process), the places for log pushes (8, 2 per app, per process). The invariants are stated so that they hold with several; the README, "Several copies of doorman", lists each. |
| **A5** | Nobody changes Keycloak, OpenFGA or doorman's database by hand, and roles are given to people directly (not through groups or composite roles). Where an invariant is meant to survive a hand edit, it says so. |
| **A6** | Postgres does what it promises: one statement is atomic, and an advisory lock is held by one connection at a time. |
| **A7** | A failed call to Keycloak, OpenFGA or Loki either did nothing or did all of it (it may have succeeded and only the answer was lost). |
| **A8** | The doorman process does not die in the middle of an operation. Where an invariant holds even then, it says so. |
| **A9** | Each app verifies tokens as the README says (signature, issuer, expiry, audience, `azp`, the `member` role), or uses `clients/python`. |
| **A10** | Keycloak's settings stay as `deploy/keycloak/` and the code set them: 5-minute access tokens, "full scope allowed" off, duplicate email addresses refused, only administrators change an address. |
| **A11** | An invitation returns the user ID for any address it accepts (assumed acceptable; the owner was not asked, 2026-12-04). |

## Known and accepted (not findings)

Recorded so the proof in step 2 states them as exclusions instead of tripping over them.

| | Accepted |
|---|---|
| **X1** | Closed 2026-12-04 (INV-10): a change waiting during a renewal is now refused when it gets the lock. Left: a change that already **holds** the lock when a renewal or a disable is asked finishes. A renewal or disable that gets the lock returns only after it; one that cannot (10 already in line in this process, or 30 seconds pass: EN-2, RS-2) answers 503 while that change may still be writing. Its flag or cut-off is written by then, so no other change gets in. |
| **X2** | Any account can sign in to any app in Keycloak. The app's own token check is what makes it invite-only (A9). |
| **X3** | A removed member's refresh token still works; the new tokens carry no roles for the app. |
| **X4** | Closed 2026-12-04: the daily caps count only invitations that succeed. Left: an invitation cut short by the process dying keeps its reservation counted (A8). |
| **X5** | Each app may store 60 MiB of log data a minute (owner, 2026-12-04). Not bounded: all apps together against Loki's 16 MiB/s tenant limit, Loki's 3 MB/s per stream, disk over 7 days, and this machine's own Alloy (README, "Not done yet"). |
| **X6** | A disabled or cut-off app gets 401 at the gate, at an update and at a log push, but 422 from an access change refused under the lock; 403 for a bad operator token. A losing enable answers 200 `{"enabled": false}`. Status codes differ by route. |
| **X7** | Limits use fixed windows (the minute, the UTC day): up to twice the limit can pass across a boundary. |
| **X8** | Gmail-style dot variants of an address count as different inboxes. |
| **X9** | A log push checked just before Loki is called (INV-11) stores its lines if a disable or a cut-off lands during that one call (owner, 2026-12-04: acceptable for logs). |
| **X10** | Loki, answering 4xx to a batch, keeps the lines of it that it accepted (checked live, 2026-12-04). Loki ignores a line identical to one it already holds. |
| **X11** | Keycloak may let a client issue tokens while doorman refuses the app: a disable that could not get the lock, so never called Keycloak (EN-2), or that failed in Keycloak (EN-3), or an enable that lost to a disable and failed to turn the client off again (EN-13). doorman refuses those tokens. |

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
- **From:** spec, "App calls doorman"; README, "What an app can call". **Code:** yes (AU-5, AO-3).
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
  registered within 24 hours of issue. Using it for another name leaves it unused. Only its digest is stored.
- **From:** spec, "Register an app" and "Registration tokens name the app"; README, "Register an app".
- **Code:** yes (IT-3, RG-2, RG-9). One statement claims the token, so two uses cannot both win.
- **Needs:** A6. Holds even if the process dies (the token then stays used).

### INV-06 A failed registration leaves nothing usable
- **Given** a registration that fails at any step. **Then** doorman, Keycloak and the registration token are as they
  were before it began: it stored no app, a Keycloak client it made is deleted, and the token is unused again. If
  the name was taken (RG-3, RG-4), the app or client that holds it is still there.
- **From:** spec, "If any step fails, what was created is removed and the one-time token stays usable".
- **Code:** yes (RG-3 to RG-7), but for three cases. The clean-up fails as well (RG-8): the name stays taken in
  Keycloak until an administrator deletes the orphan client. Keycloak made the client but doorman never learned its
  ID (the answer was lost, or a later step of `KeycloakIdentity.create` failed and so did the delete inside it):
  doorman makes no further clean-up and releases the token, and the name stays taken (409) until an administrator
  deletes the leftover client (README, "If a registration fails"). Postgres fails at saving the app and again at
  releasing the token: no app, the name is free, but the token stays used; the operator issues a new one.
- **Needs:** A7, A8, that Keycloak answers the clean-up call and the create, and that Postgres answers the release.

## B. One app cannot reach another

### INV-07 The app is always the one the token names
- **Given** an admitted app A. **When** it sends any path or body. **Then** the operation acts on A only. Nothing
  in a request can name another app.
- **From:** spec, "identifies the app from the token, never from the request body or path". **Code:** yes (G-06).
- **Needs:** A1.

### INV-08 No app reads or changes another app's roles, members, items, grants, definition or logs
- **Given** apps A and B. **When** A makes any sequence of calls. **Then** B's definition, its members' roles in B,
  B's items and grants, the answers to B's checks, and B's log stream are what they would have been without A.
  A role in A means nothing in B. A's rate-limit counts are its own, too.
- **From:** spec, "Goals" and "Anti-goals". **Code:** yes (CK-1 "another app's item is unknown", LP-12, G-06; every
  record, store, role mapping and counter is keyed by the app).
- **Needs:** A1, A10. **Not covered, by design:** accounts are shared. A can invite any address, which creates the
  account or makes an existing one a member of A (INV-31, INV-32). Per-address counters are shared by every app
  behind one address.

## C. Cutting an app off

### INV-09 A disable holds from the moment it is asked
- **Given** an operator asks to disable an app. **When** the request has written its flag (its first step).
  **Then** doorman refuses the app from then until an enable that was **asked later** succeeds. That holds even if
  the disable itself answers 503.
- **From:** README, "Cut an app off"; spec, "Disabling an app takes effect in doorman at once, without waiting";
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
- **From:** spec, "Nothing lands after a disable returns"; decisions, "Nothing admitted on an old token changes
  anything after a cut-off". **Code:** yes (UP-4, AC-3, AC-4; every change reads the flag and the cut-off while
  holding the lock that the disable, the renewal and the enable also take). The gate hands each change the second
  its token was issued (section 1.1 of the matrices).
- **Needs:** A3, A6. Exclusion: X1 (a change already holding the lock finishes first; a disable or renewal that
  gets the lock returns after it). A disable or renewal that answers 503 for want of the lock (EN-2, RS-2) gives this
  only for changes that take the lock after its flag or cut-off was written: one already holding it may still be
  writing when it answers.

### INV-11 No log line is sent to Loki after a disable or a cut-off has landed
- **Given** a disable, a renewal or a re-enable that has written its flag or cut-off. **Then** no push on a token
  issued at or before the cut-off, nor any push of a disabled app, is sent to Loki afterwards.
- **From:** decisions, "Nothing admitted on an old token…" ("a log push immediately before it is stored").
- **Code:** yes (LP-14; test_push_logs · test_a_disable_that_lands_while_the_batch_is_read_stops_it_before_it_is_stored()).
  The app is read again after the body is read and checked, just before the one call to Loki.
- **Needs:** A3. Exclusion: X9, a push already in its call to Loki. Checks and listings in flight also answer after
  a disable; they change nothing.

### INV-12 After a secret renewal, no older token works
- **Given** a renewal that answered 200, or 503 after taking the app's lock (Keycloak failed, and may have
  renewed: RS-3). **When** a token issued at or before the second of its last cut-off is sent. **Then** it is
  refused. So no token issued before then works. If Keycloak never changed the secret (a 503 of RS-3), the old
  secret still works: the operator renews again.
- **From:** spec, "Cut-off"; README, "Cut an app off". **Code:** yes (RS-3, RS-4, AU-6), given A3: it compares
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
- **Given** a check by app A for person P, permission `type:action`, item I, with A enabled. **When** the answer is "allowed".
  **Then** I is registered by A; the action is declared for I's type; P's account exists and is enabled; P holds
  `member` in A; and P holds a role that includes the permission, either app-wide (a role A declared) or granted
  on I.
- **From:** spec, "Check". **Code:** yes (AC-3, CK-1 to CK-14), as of an answer about P at most 30 seconds old (INV-26).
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
  check for them in A says no, and the Python client refuses their token for A.
- **From:** spec, "Changes made while building" (first item) and "A disabled account or a non-member gets no".
- **Code:** yes (CK-6; `test_client.py` · a leftover role without membership). Survives hand edits (A5 not needed).
- **Needs:** A9 for the app's side.

### INV-18 Grants go only to members, on registered items, with roles that mean something there
- **Given** a grant that doorman accepted. **Then** at that moment the item was registered by the app, its type
  declared, the role had a permission on that type, and the person held `member` (read fresh from Keycloak).
- **From:** spec, "Resources and grants". **Code:** yes (GR-1 to GR-7).
- **Needs:** A6 (the lock keeps a removal from running between the test and the write).

### INV-19 Removing a person removes everything, in a safe order
- **Given** an app removes `member` from a person and gets 204. **Then** the person holds no role in the app, has
  no item grant in the app (in Postgres or OpenFGA), and checks say no: at once through the process that made the
  removal, within 30 seconds through any other. **And** at no moment, even if it fails half-way, is the person a
  non-member who still has grants: grants go first.
- **From:** spec, "Roles and removal" and "Leftover grants"; README. **Code:** yes (RR-2 to RR-5, RR-7).
- **Needs:** A4; INV-20. Exclusion: X3 and tokens already issued (5 minutes, A10).

### INV-20 doorman's record never shows less than OpenFGA holds
- **Given** any sequence of grants, revocations, deletions, removals and invitations, with any failures. **Then**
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
- **Given** an accepted update. **Then** no role that disappeared was held by anyone; every granted (type, role)
  pair still has the role permitting something on that type; every registered item's type is still declared. And
  users, items and grants are as before.
- **From:** spec, "Update an app". **Code:** yes (UP-6 to UP-8, UP-11).
- **Needs:** A5, A6. Narrowing a role people hold app-wide (UP-12) is allowed: the owner confirmed it (2026-12-04),
  so it is the meaning of "in use", not a gap.

### INV-26 A role change shows in checks within 30 seconds, and at once in the process that made it
- **Given** a person's roles or account change. **Then** checks use the new state within 30 seconds; and
  immediately in the doorman process through which the change was made.
- **From:** spec, "Check" and "Cache"; README, "Several copies of doorman". **Code:** yes (CK-13).
- **Needs:** A4. A check already in flight may answer from what it read before.

## E. What an app is

### INV-27 Sign-in only ever returns to an HTTPS address the app registered
- **Given** any registered app, after any updates. **Then** each of its redirect addresses and its home address is
  `https://` with a plain host: no wildcard, fragment, user part or backslash. Plain HTTP is accepted only for
  `localhost` and `127.0.0.1`, and only when the development switch is on.
- **From:** spec, "Redirect URIs must be HTTPS without wildcards". **Code:** yes (RG-1, UP-1, section 2.8).
- **Needs:** `ALLOW_LOCAL_REDIRECTS` is off on a server (README, "Not done yet").

### INV-28 A name is unique, fixed, and never one of the system's own
- **Given** any sequence of registrations and updates. **Then** no two apps share a name; an app's name never
  changes; and no app is named, or named starting with, `doorman`, `grafana`, `account`, `admin-cli`, `broker`,
  `realm-management` or `security-admin-console`. So no app can pass for the operator client or doorman's own.
- **From:** spec, "Registration tokens name the app"; inferred for uniqueness. **Code:** yes (IT-1, IT-2, RG-3,
  RG-4, UP-5).
- **Needs:** Keycloak refuses a second client with the same ID.

### INV-29 Every app's client is set up the safe way
- **Given** a registered app. **Then** its Keycloak client is confidential, uses the authorization code with PKCE,
  has "full scope allowed" off (so its tokens carry no other app's roles and no `doorman-admin`), issues 5-minute
  access tokens, and has the built-in role `member`.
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
- **Given** a user ID that is not a member of app A. **When** A adds a role, removes a role, grants, revokes or
  checks. **Then** the answer is the same whether the account exists or not.
- **From:** spec, "A stranger's removal still tells the app nothing". **Code:** yes (AR-3, RR-4, GR-5, CK-4, CK-6).
- **Needs:** nothing. **Two things an invitation does tell**: it returns a user ID for any address (new or existing,
  indistinguishable; assumed acceptable, A11); and IN-4 says in words that another account uses the address as its
  sign-in name.

## G. Limits, logs, secrets

### INV-33 A limit refuses before any work, and one caller cannot use up another's
- **Given** a key over its limit in the current window. **Then** the request is refused with 429 before the
  operation runs, and for an address before the token is even read. Counting is atomic. Checks, listings, log
  pushes and changes are counted apart, so a flood of one cannot block another. Each app's counts are its own.
- **From:** spec, "Limits"; README, "Limits". **Code:** yes (G-02, G-05, G-11, G-20, TH-1 to TH-5, LP-13).
- **Needs:** A6. Exclusions: X7; per-address counts are shared behind a proxy (README, "Not done yet").

### INV-34 Invitation caps hold
- **Given** app A. **Then** in any minute A makes at most 3 invitation attempts to one inbox; in any UTC day at most
  10 invitations to one inbox and 200 in all **succeed**, even when many are sent at once; "inbox" ignores case and
  a `+tag`. No setup mail is sent beyond these. A failed invitation does not use up a daily place.
- **From:** spec, "Limits"; README; decisions, "Daily invitation caps count only invitations that succeed".
- **Code:** yes (section 3.2, TH-5, GB-1; INV-22 closes the other way to make a member). Each daily count is taken
  before the invitation runs, in the same atomic statement that tests it, and given back after a failure.
- **Needs:** A6. Exclusions: X4 (a process death keeps one counted, so the cap errs on the safe side), X7, X8.

### INV-35 Log lines are stored under the calling app's name and no other
- **Given** an admitted app A pushes lines, with any labels. **Then** Loki stores them in the one stream
  `app=A`. No label the sender sent becomes a label; only `service` and `container` are kept, beside the line, and
  only as plain names. So A cannot pass for another app or for this machine's containers in a stream selector.
- **From:** spec, "Log intake"; README, "Logs". **Code:** yes (LP-8, LP-12).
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
- **From:** spec, "Stack and code" and "Log intake"; README. **Code:** yes (IT-3, RG-9, RS-4; by reading every
  `logger` call: they log a method, a path, a status or an error's type).
- **Needs:** nothing.

---

## The owner's answers (2026-12-04)

| | Question | Answer |
|---|---|---|
| 1 | Disable against a running enable (INV-09) | A disable always wins over an enable that began before it, whether or not the disable succeeds; made atomic in the database. Done: a disable counter, compare-and-set |
| 2 | Log pushes in flight (INV-11) | Not acceptable: checked again immediately before storing. A tiny window between that check and Loki's write is acceptable (X9) |
| 3 | Old app-wide roles on a new invitation (INV-23) | Cleared, as item grants are; a failed invitation's rollback must still be right. Done |
| 4 | Narrowing a role (INV-25, UP-12) | Stays as it is |
| 5 | How far X1 reaches (INV-10) | "Nothing admitted on a token from before the cut-off ever changes anything after it", for every access change and the definition update, under the lock. X1 closed |
| 6 | Clocks (INV-12) | Not asked; assumed (A3): doorman's and Keycloak's clocks agree to the second |
| 7 | One process (A4) | Several copies may run later; change nothing now, list what is per process (README). The invariants are restated with the 30-second delay |
| 8 | What an invitation tells (INV-32) | Not asked; assumed (A11): returning the user ID for any address is acceptable |
| 9 | Failed invitations and the daily caps (X4); a byte quota for logs (X5) | Daily caps count only invitations that succeed, safe under concurrency; the minute cap counts every attempt. 60 MB of unpacked data per app per minute, 429 with `Retry-After` beyond. Done (60 MiB, counted as Loki counts: line and kept labels) |

## What the Lean model in step 2 would hold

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
