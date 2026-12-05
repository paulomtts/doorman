# Standard: rules change only with the owner's approval

## Rule

A new or reworded rule is written in plain words, approved by the owner, and only then proved.

## Why

A rule nobody approved may be proved and still be wrong (ADR 0019).

## Do

Write it in `docs/rules/proposed.md`; once approved, move it to `invariants.md` and prove it in `docs/rules/lean/`.

## Don't

Reword an approved rule to match a change in the code without asking.
