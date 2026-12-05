# ADR 0019: Rules are written and approved, then proved in Lean

## Status

Accepted. Owner, 2026-12-04.

## Context

The owner wanted proofs of how doorman behaves. Proving straight away risks proving rules nobody wanted.

## Decision

Write the rules in plain Given/When/Then words with decision matrices; the owner approves them; then prove them in
Lean 4. The owner's order of work for a change: build, full tests, audit, `xarch` check and review, proofs, full tests.

## Consequences

`docs/rules/` is the record of what must hold. The proofs are about a model of the code, not the Python itself. Writing
them found places where a rule claimed more than the code did, and places where the code did less than a rule.

## Alternatives

- Proving without a plain-language step: not taken, for the reason above.
- A separate behaviour-test (BDD) tool: rejected, a third copy of the rules that would drift.
