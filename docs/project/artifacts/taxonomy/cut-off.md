# Taxonomy: cut-off

## Definition

A moment, kept per app, at or before which the app's tokens are refused.

## Recognize it by

A token's issue time is compared with the app's `cut_off`, which only moves forward.

## Example

Renewing a secret sets the cut-off before waiting for the app's lock and again after Keycloak answers
(`app/modules/apps/application/services/operations_service.py`).
