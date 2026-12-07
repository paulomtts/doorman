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
answers are built and **not committed, and neither has had a live run**:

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
     three loosened sweep assertions in `tests/worker/test_dispatcher.py`. 2557 server tests pass. Neither fix has had
     a live run.
   - The two changes of 2026-12-06 (above) pass the whole gate with 2618 server tests and 558 SDK tests. Not checked,
     for want of a Postgres server and a live stack where they were built: `alembic check` on Postgres, the new
     table and its `SKIP LOCKED` statements on Postgres, `deploy/e2e.py` and `deploy/sdk_e2e.py`. `e2e.py` has one
     new check that has never run ("the cancel's line is written by a dispatcher afterwards, once") and waits up to
     75 s, not 30, for a skip's line. No test runs two dispatchers at once.
2. **`docs/rules/proposed.md` holds no open question (2026-12-06) and waits for the maintainer's approval of the
   exact wording.** Nothing is applied to `docs/rules/invariants.md` and no Lean 4 proof is written in
   `docs/rules/lean/` until then.
   - It holds 17 entries (R-INV-06, 07, 08, 10, 11, 25, 32, 33, 37 with R-P-31, R-A9, R-A10, and P-34 to P-38). The
     twelve questions are in its list "Decided by the owner, 2026-12-06", with the three earlier decisions.
   - Reworded for the two "no" answers: R-INV-08, R-INV-10, R-INV-11, R-INV-25, R-INV-33, R-INV-37, P-34, P-36 and
     P-38. Holes run to H-36; of H-15 to H-36 none is open. H-29 (lines written inside the request) and H-35 (consent
     read once in the claim round) are closed in the code.
   - Every test, table row and live check it cites was checked by script to exist in the file named, again after the
     rewording. Named in the page as having no test: the order of the checks in a send (404 before 401), a commit
     whose answer is lost (P-35, R-INV-11), a result written after its lease ran out and two dispatchers at once
     (P-38), a post that began before consent was withdrawn, on Postgres or live (P-34), and the delivery that waits
     alone for its pace in a claim (H-26).
   - The three Low findings of item 1 are in the page as limits: P-38 "Not promised", H-36 and R-INV-11.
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
4. After the wording is approved: the full gate again, an audit by fresh reviewers, `xarch check --strict`, and the
   maintainer runs `xarch review` themselves.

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
- Live checks use a throwaway Compose project with an override file kept outside the repository. Registrations are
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
