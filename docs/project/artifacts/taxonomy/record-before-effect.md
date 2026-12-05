# Taxonomy: record before effect

## Definition

Writing in two stores in the order that never leaves access doorman's own record does not show.

## Recognize it by

A grant is recorded before it is written to OpenFGA, and removed from OpenFGA before its record is.

## Example

`GrantsService._write` and `revoke` in `app/modules/access/application/services/grants_service.py` (INV-20).
