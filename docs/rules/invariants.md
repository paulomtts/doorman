# Invariants

Step 1 of 2: what must always hold, or never happen, whatever anyone does in whatever order. Step 2 proves them in
Lean 4. Row IDs (`AU-6`, `RR-5`…) are in `decision-matrices.md`. Revised on 2026-12-04 after the owner answered the
questions at the end (recorded there) and the code was changed to match; each invariant describes the working tree
as it now is. **Revised on 2026-12-05:** the owner approved every rule and rewording that `proposed.md` held. The
rewordings are applied to INV-05, 08, 15, 17 to 20, 27 to 29, 32 to 34, X2, X3, A9 and A10 (each says "Reworded
2026-12-05"), and the 33 new rules, P-01 to P-33, follow INV-37 in sections H to M under the numbers they were
proposed with. What is still open is in `proposed.md` (H-4 to H-9).

**Actors.** Operator. Registered app (enabled). Disabled app. Invited person (has `member`, has not set a
password). Member. Removed person. Anonymous (no token, or a token that proves nothing).

**How each invariant is written.**
*Given / When / Then* in plain words. **From**: a document (with file), or *inferred* by me from the code and tests.
**Code**: whether I believe the working tree upholds it: **yes**, **no** (with the exact sequence) or **unsure**.
**Needs**: the assumptions, by the letters below.

Short names for the documents: **spec** is `docs/superpowers/specs/2026-12-03-doorman-design.md`; **guide** is
`docs/guide/`; **decisions** is the spec's section "Rule decisions (owner-approved 2026-12-04)".

## Summary

70 rules: INV-01 to INV-37 and P-01 to P-33. I believe the code upholds all 70, as each is now stated, under the
assumptions and exclusions below.

Writing the proofs of the P rules found four that the code did not uphold to the letter (P-03, P-04, P-29, P-30;
`proposed.md`, H-10 to H-13). The code was changed for each on 2026-12-05, and each rule's "Upheld" line says how.
A fifth, found on re-reading (H-14: adding roles, or removing roles without `member`, in a list answered the plain
503), was decided by the owner and changed the same day. Left, and recorded: a known limit of sessions across
processes (X12).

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
| **A4** | Any number of doorman processes against one Postgres (the owner: several may run later; one runs today). What lives in each process's memory is per process: the 30-second answers about people (a change made through one process shows in checks at once there, within 30 seconds elsewhere), the count of who waits for one app's lock (10 per process), the places for log pushes (8, 2 per app, per process). The invariants are stated so that they hold with several; the guide, `operators.md`, "Several copies of doorman", lists each. |
| **A5** | Nobody changes Keycloak, OpenFGA or doorman's database by hand, and roles are given to people directly (not through groups or composite roles). Where an invariant is meant to survive a hand edit, it says so. |
| **A6** | Postgres does what it promises: one statement is atomic, and an advisory lock is held by one connection at a time. |
| **A7** | A failed call to Keycloak, OpenFGA or Loki either did nothing or did all of it (it may have succeeded and only the answer was lost). |
| **A8** | The doorman process does not die in the middle of an operation. Where an invariant holds even then, it says so. |
| **A9** | Each app verifies tokens as the guide says (`reference/http-api.md`, "Sign in and verify": signature, issuer, expiry, audience, `azp`, the `member` role), or uses `clients/python` (its `verify` or its sessions). Reworded 2026-12-05. |
| **A10** | Keycloak's settings stay as `deploy/keycloak/` and the code set them: 5-minute access tokens, "full scope allowed" off, duplicate email addresses refused, only administrators change an address; the flows `app-browser` and `app-reset-credentials`, the client policy `doorman-members-only` and the login theme are in place as `deploy/keycloak/doorman-realm.json` has them (on a realm made earlier, `members_only.py` has been run); Keycloak runs the image built from `deploy/keycloak`, with the `require-app-member` step. Reworded 2026-12-05. The member step counts a `member` role held through a group or a composite role; doorman reads direct roles only: A5 already excludes roles given that way. |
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
  were before it began: it stored no app, a Keycloak client it made is deleted, and the token is unused again. If
  the name was taken (RG-3, RG-4), the app or client that holds it is still there.
- **From:** spec, "If any step fails, what was created is removed and the one-time token stays usable".
- **Code:** yes (RG-3 to RG-7), but for three cases. The clean-up fails as well (RG-8): the name stays taken in
  Keycloak until an administrator deletes the orphan client. Keycloak made the client but doorman never learned its
  ID (the answer was lost, or a later step of `KeycloakIdentity.create` failed and so did the delete inside it):
  doorman makes no further clean-up and releases the token, and the name stays taken (409) until an administrator
  deletes the leftover client (guide, `operators.md`, "If a registration fails"). Postgres fails at saving the app and again at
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
  behind one address. Names and titles are one space for all apps: A's title can keep B from taking that title, and
  keep a new app from registering under that name; and a refusal of a title or a name tells the caller that some app
  holds it (P-17). Since 2026-12-05 only a registration token's holder (H-1, for its one name) and a registered app
  (`PUT /apps/self`) learn it, and the operator is told which app's title blocks a name (P-14). Reworded 2026-12-05.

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
- **Given** an accepted update. **Then** no role that disappeared was held by anyone; every granted (type, role)
  pair still has the role permitting something on that type; every registered item's type is still declared. And
  users, items and grants are as before.
- **From:** spec, "Update an app". **Code:** yes (UP-6 to UP-8, UP-11).
- **Needs:** A5, A6. Narrowing a role people hold app-wide (UP-12) is allowed: the owner confirmed it (2026-12-04),
  so it is the meaning of "in use", not a gap.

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
- **From:** spec, "A stranger's removal still tells the app nothing". **Code:** yes (AR-3, RR-4, GR-5, CK-4, CK-6).
- **Needs:** nothing. **Two things an invitation does tell**: it returns a user ID for any address (new or existing,
  indistinguishable; assumed acceptable, A11); and IN-4 says in words that another account uses the address as its
  sign-in name; a list of addresses tells the second (IN-4) before anything is invited (IE-5).

## G. Limits, logs, secrets

### INV-33 A limit refuses before any work, and one caller cannot use up another's
- **Given** a key over its limit in the current window. **Then** the request is refused with 429 before
  anything is changed or sent, and for an address before the token is read (the body, at most 256 KiB, is read
  first). The gate's limits refuse before the operation runs; a list's own counts and the invitation caps refuse
  after the call was checked and before its first change. Counting is atomic. Checks, listings, log
  pushes and changes are counted apart, so a flood of one cannot block another. Each app's counts are its own.
- **From:** spec, "Limits"; guide, `reference/http-api.md`, "Limits". **Code:** yes (G-02, G-05, G-11, G-20, TH-1 to TH-5, LP-13).
  Reworded 2026-12-05: the invitation caps are counted inside the operation (`MembershipService`): for one address
  after the address is parsed and before anything else; for a list after all the checks, which ask Keycloak about
  each address up to twice. The per-change counts of a list are taken after the gate, before the operation (P-08).
- **Needs:** A6. Exclusions: X7; per-address counts are shared behind a proxy (guide, `operators.md`, "Not done yet").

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
- **From:** spec, "Stack and code" and "Log intake"; guide, `reference/http-api.md`, "Register", and `guide/logs.md`. **Code:** yes (IT-3, RG-9, RS-4; by reading every
  `logger` call: they log a method, a path, a status or an error's type; and, since 2026-12-05, one
  `logger.error(..., exc_info=cause)` in the access controller's `_partly`, for an unexpected error that stopped a
  call with lists part-way: its traceback, as the server logs one that answers 500. Those errors come from the access
  module's own stores, which hold IDs, roles and grants, not secrets, tokens or log lines).
- **Needs:** nothing.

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
