# Audit: tests that cannot fail

## Symptom

The tests stay green when the behaviour they cover is broken on purpose.

## Example

In a first audit (2026-12-04), 114 of 163 deliberate breakages survived. A later pass found three end-to-end checks
that could not fail, and two fakes that hid bugs. The tests were strengthened afterwards.

## Why it is wrong

A passing run then says nothing about the behaviour.

## Detection

Break the code on purpose, one change at a time, and see which test fails. Compare each fake with what the real system
does.

## Fix

Add or sharpen the test until the breakage fails it; correct the fake.
