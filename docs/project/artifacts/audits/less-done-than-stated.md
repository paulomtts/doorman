# Audit: the code does less than its stated rule

## Symptom

A rule, docstring or document promises more than the code does.

## Example

Writing the Lean proofs (2026-12-05) found P-03, P-04, P-29 and P-30 not upheld to the letter: for instance, an empty
list delete still took the app's lock. Earlier, several invariants claimed more than the code and were reworded.

## Why it is wrong

People and apps act on what is stated.

## Detection

Model each rule and try every order of steps; read each "Upheld" line against the code.

## Fix

Change the code, or reword the rule with the owner's approval. See `docs/rules/proposed.md`, H-10 to H-14.
