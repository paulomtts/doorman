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
2. **Rewrite `docs/rules/proposed.md`** against the finished code, then get the maintainer's approval of the exact
   wording, then apply it to `docs/rules/invariants.md` and write Lean 4 proofs in `docs/rules/lean/`.
   - Remove process wording ("found by review", "measured during the build", "A review noted", "The build did not
     wipe…"). Soften "mostly hurts itself".
   - R-INV-07 "apart from doorman's own lines (R-INV-11)"; R-INV-08's Then clause is false and silently drops the
     approved log-stream guarantee; R-INV-08 vs R-INV-11 on what a receiver sees; R-INV-10(5) a failed in-flight
     attempt goes back to pending and the sweep cancels it; R-INV-10(1) a send may answer 404, not 401.
   - P-34 consent timing (consent is read at most about 5 s + 13 s before a post); P-35 a 503 may have done both or
     neither, resend with the same `key`; P-37 `create` refills first; P-38 `finish` ignores `lease_until`; sweep
     timing; cite tests that actually assert the claim, and the right test file.
   - Cut the owner questions from 17 to about 12 (merge Q2 into Q1, Q8 into Q13, Q11 into Q10, Q12 into Q17; drop Q16;
     put the 429 half of Q14 in the rule text; add the claim-round and token-less-receiver items).
   - Made stale by the decisions of 2026-12-06 (line numbers as of `b2fdc1a`):
     - Storage: R-INV-37 "What is kept" (lines 344 to 346) says a payload is stored until 3 days after the final
       status. It is now removed with the final status; to cite:
       `test_the_change_that_makes_a_delivery_final_removes_its_payload`.
     - Publisher visibility: Q14's second half (line 89) is answered yes, so with its 429 half in the rule text Q14
       goes; H-32 in the table of holes (line 53) is open only for Q13; R-INV-08's "Not covered, by design" item on a
       publish (lines 175 to 177) becomes the owner's decision, not a question; H-32 point 3 and "To close the
       third…" (lines 923 to 927) quote the design's old "not for whom" as if it stood alone. P-34's "never which"
       (line 407) and H-34's last point, "no route shows them" (line 957), are true of the answer and the routes, but
       should say that the publisher's log line names the skipped subscriber.
     - Refunds: Q3 (line 78) is answered yes and goes; H-25 (line 46, and lines 837 to 843) is decided, not open, and
       its "The spec … does not say" is no longer so; P-36 "By name (Q3)" (lines 482 to 485) drops the question;
       "No test pins…" (lines 508 and 842) is no longer so:
       `test_a_late_refund_lands_in_a_balance_deleted_and_made_again_under_the_name_never_above_its_capacity`.
     - So two more owner questions go than the cut above counts: Q3, and what is left of Q14.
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
