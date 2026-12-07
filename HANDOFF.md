# Handoff: credits and delivery queue

Branch `queue-and-credits`. Delete this file when the work it describes is merged.

## State

All 18 planned tasks are built, tested and committed: per-app credit balances, app-to-app jobs and events with a
delivery queue (module `relay`), a separate dispatcher process (`app/worker/`), the SDK calls, the guide pages and the
example app. The binding design is `docs/superpowers/specs/2026-12-05-queue-and-credits-design.md` and the plan is
`docs/superpowers/plans/2026-12-05-queue-and-credits.md`.

A final whole-branch review found nothing critical. Its Important findings are fixed in two commits (the claim round
and delivery semantics, then the sweep and the dispatcher process). Those commits pass `xarch check --strict`, ruff,
2545 server tests, 558 SDK tests, `mkdocs build --strict`, `alembic check` on Postgres 18 and `deploy/sdk_e2e.py`.

The maintainer answered the twelve owner questions on 2026-12-06: ten "yes, as built" and two "no". Both "no"
answers are built, committed (`7b0786d`) and have had a live run:

- **Consent is read again just before each post** (Q10). The sender, the receiver, the consent or subscription and
  the address are read after the claim; a post no longer allowed is not made. The delivery goes back to `pending`,
  due at once, and the attempt is not counted (`Queue.release`, result `Withheld`); the sweep then cancels and
  refunds it as before. A receiver disabled in between is withheld the same way and waits. The pace credit stays
  spent. When the read fails nothing is posted and nothing is written: the lease runs out, and that attempt counts.
- **The API writes no delivery line to Loki** (Q5). A cancel and a publish that skips a subscriber store a reference
  in the new table `outcome_lines`, in their own transaction, and answer. A dispatcher's sweep takes the rows
  (`FOR UPDATE SKIP LOCKED`, deleted in the transaction that takes them) and writes the lines, so within about 30
  seconds. A line can still be lost; the table keeps at most 10,000 rows, the oldest dropped first.

## Open

1. **The live checks and the scoped re-review are done; three Low findings are open.** On 2026-12-06, on commit
   `f987768` (the storage change included), `deploy/e2e.py` passed all 293 checks and `deploy/sdk_e2e.py` all 112.
   The kill-proof check's earlier failure was the host's disk stalls; never make it pass by waiting longer for
   attempt 2. The re-review of the two fix commits found nothing Critical or Important. The Low findings come from
   reading the code and none is reproduced:
   - A stop that lands as a claim round begins can outlast `stop_grace_period` (20 s) and have a post killed.
   - While Keycloak does not answer, a receiver with no kept token that is listed first ends every round, so receivers
     with a kept token wait too.
   - `finish`: a commit that succeeded but was not acknowledged reads as lost, and its final log line is not written.
   - Tests: no test was removed without a rename or split (server 2488 to 2545, SDK 556 to 558).
   - Fixed after the review, same day: a fourth finding (a lapsed sixth attempt could be posted a seventh time) and
     three loosened sweep assertions in `tests/worker/test_dispatcher.py`.
   - On `7b0786d`, rebuilt on a stack that already had data: `deploy/e2e.py` passed all 294 checks and
     `deploy/sdk_e2e.py` all 112, and `alembic check` on Postgres found nothing to change. The gate passes with 2618
     server tests and 558 SDK tests. No test runs two dispatchers at once (the live stack has two).
2. **The approved wording is applied and the proofs are written (2026-12-06); the five places they found are
   decided (2026-12-07).**
   - Applied to `docs/rules/invariants.md`: the rewordings on INV-06, 07, 08, 10, 11, 25, 32, 33, 37, P-31, A9 and
     A10 (each says "Reworded 2026-12-06" or "Added 2026-12-06"), and P-34 to P-38 as section N. 75 rules now. The
     fifteen decisions are in "The owner's answers (2026-12-06)". `docs/rules/proposed.md` holds only what is open.
   - Proofs, in `docs/rules/lean/`: `Credits.lean` (P-35, P-36, P-37) and `Deliveries.lean` (P-34, P-38, any number
     of dispatchers) are new; `Registration.lean` has the callback scope (INV-06). All nine files check on Lean
     4.36.0 with no error, warning, `sorry` or axiom of their own (32 + 51 + 40 + 59 + 32 + 21 + 48 + 54 + 38
     `#print axioms` lines, about three minutes). The models are written from the code; `lean/README.md` says what
     they leave out (among it: the consent check at the call, a publish's copies, doorman's own log lines, the caps,
     the retry waits, real time).
   - **Found while proving (`proposed.md`, H-37 to H-41), and decided by the maintainer on 2026-12-07: each is
     accepted by changing the wording, with no code change.** The approved words are in `docs/rules/invariants.md`
     (INV-06, INV-25, P-34, P-38); `proposed.md`, `lean/README.md` and two Lean docstrings say so. No theorem
     changed.
     - H-37, INV-06: a failed registration that found a callback scope left over by an earlier failed clean-up
       removes it. The rule now says such a scope may be gone.
     - H-38, P-34: the reads before a post are made one after another. The rule now says a disable or a withdrawal
       stops the post when it is committed before the reads begin and not undone before its own read is made.
     - H-39, INV-25: a claim round or a sweep cancels on what it read earlier. The rule now says a delivery accepted
       after consent was put back, but before that claim or sweep cancels, may be cancelled too, and is refunded.
     - H-40, P-38: the clean-up clears the `key` of a delivery older than 24 hours, a `delivering` one too. The rule
       now speaks of the status, attempts, lease and payload, and says the clean-up may clear the `key`.
     - H-41, P-34: the 45 seconds are of doorman's decision to post. The rule now says a process that stalls after
       deciding can send later.
   - P-35, P-36 and P-37 are proved as worded. Not proved, tests only: INV-11's doorman lines, INV-33, INV-37 but
     for "a payload is stored only while its delivery is not final".
   - The gate passes on this tree: 2618 server tests, 558 SDK tests, `mkdocs build --strict`.
3. **Maintainer decisions, answered 2026-12-06.** All three are in the design, marked "owner, 2026-12-06".
   - Storage: a payload is removed as soon as its delivery is final (`delivered`, `failed`, `expired`, `cancelled`),
     in the statement that makes it final; the record is still kept 30 days. Built. The sweep's payload step stays
     only for a final row that still has one, which a version that kept payloads may have left; it and its index
     (`ix_deliveries_payload_finished_at`) can go once no such row can exist.
   - Publisher visibility: the code stays. A publisher may see which apps got a copy: `to` in
     `GET /deliveries?publication=`, and the lines in its log stream, the skip's line included, name the subscriber.
     The publish answer still gives only numbers (`copies`, `skipped`). The design is relaxed to say so, and the
     guide, the SDK and the docstrings now state it.
   - Refunds: a late refund to a balance deleted and made again under the same name lands in the new one, never
     above its capacity. No code change; a test now pins it.
   - Deployment warning, not a question: `compose.yaml` sets `ALLOW_LOCAL_CALLBACKS=true` (development only;
     production must not).
4. **The final review ran on 2026-12-07, with three fresh reviewers (correctness, security, what is written against
   the code). No Critical or Important finding.**
   - Correctness: no finding. Its limit: what only Postgres does under concurrency was judged by reading the code,
     and no test runs two dispatchers.
   - Written against the code: wording that had drifted from the code and the theorems (the guide, the HTTP
     reference, an SDK docstring, the design, the ADRs' status, `lean/README.md`). Fixed in the same change as this
     note; no behaviour and no theorem changed.
   - Open for the maintainer:
     - (a) Low, security. Records kept 30 days (publications, even one with no subscriber; jobs an app sends to
       itself) and credit keys kept 24 hours have no storage quota per app, so one app at its rate limit can grow
       the shared database by tens of millions of rows. Reproduced on SQLite for publications; the size is derived
       from the limits, not measured.
     - (b) P-34 in `docs/rules/invariants.md` says the connection is made in at most 3 seconds. Over HTTPS it can be
       up to 3 more for the TLS handshake: `app/platform/callbacks.py` gives the connection 3 seconds, which the
       HTTP library applies to the TCP connection and again to the handshake. The whole post is still bounded at
       10 seconds. The guide and the design now say so; the rule's wording is the maintainer's to change.
     - (c) ADR 0032's "Consequences" still says the wording of the profile's `worker/` part is to be approved. The
       part is in the profile; only the maintainer can say it is approved.
   - Next: the maintainer runs `xarch review`, merges, and deletes this file.

Deferred minors (can wait): `wait_for` docstring; count per create; SDK nits; port and label rules; clock leeway and
`hash(Delivery)`; anycast blocks and NAT64 in the address check; `list` annotations on Python 3.14+; weak tests in the
claim pacing; the opt-in Postgres proofs.

## Things to know before running it

- There is one baseline migration (`m0001_initial.py`) and no production data. Data from before this branch lacks the
  new tables, the `publications.skipped` column and the realm's `doorman-callbacks` client: wipe the database and
  Keycloak data once (see "Data made by an older version" in `docs/guide/operators.md`) and add
  `DOORMAN_CALLBACKS_SECRET` to `.env`.
- A database that already has jobs and credits, made before the table `outcome_lines` was added, needs nothing by
  hand: the API creates the table when it starts (ADR 0015). Start the API before a dispatcher, as Compose does.
- Live checks run against the local stack under its default project name (`e2e.py` names its network). When port
  8000 is taken, move it with an override file kept outside the repository and set `DOORMAN_URL` and `COMPOSE_FILE`
  (see `deploy/e2e.py`). Never stop another project's containers to free a port. Registrations are
  limited to 10 a minute per address: start `deploy/e2e.py` and `deploy/sdk_e2e.py` at least a minute apart. `e2e.py`
  takes about 450 s.
- The dispatcher is the only process that holds the callbacks secret. The API never does.

## Gate

```
uv run xarch check --strict && uv run ruff check && uv run ruff format --check app tests deploy examples && uv run pytest -q
(cd clients/python && uv run pytest -q && uv run ruff check)
uv run --group docs mkdocs build --strict
```

## Rules of the house

- Architecture: `AGENTS.md`. Run `xarch where <path>` before creating a file. Never loosen the profile or edit
  `tests/architecture/test_rules.py`; a profile change needs the maintainer.
- No `#` comments in `app/` or `tests/` (docstrings only).
- The repository is public: no local paths, other projects, emails or secrets in committed files. Never read or print
  `.env` values. Never send code to outside services, and `xarch review` is run by the maintainer only.
- Fixes go to a coding subagent, not the main thread; design documents and Lean proofs are written by the strongest
  model; every new rule's exact wording needs the maintainer's approval before any proof.

## Not in git

The task ledger, per-task briefs and reports, and review diffs lived in a git-ignored folder
(`.superpowers/sdd/…`). They are not here. Everything needed to continue is in this file, the spec, the plan and the
commit history (`git log 6a6f1be..HEAD`).
