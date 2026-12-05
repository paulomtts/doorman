# Audit: check, then act without the lock

## Symptom

Code reads that something is allowed, then writes, while another request can change the answer in between.

## Example

An update that undid a disable or a secret renewal, and concurrent calls that brought back removed grants (audit of
2026-12-04). A change already waiting at a secret renewal still landed after it (review of the same day).

## Why it is wrong

A cut-off or a removal must hold once it has been answered (INV-09, INV-10).

## Detection

For every write, find where the facts it rests on were read. Run the two requests in both orders.

## Fix

[change-under-the-lock](../standards/change-under-the-lock.md); for what is outside the lock, one conditional
statement.
