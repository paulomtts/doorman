# Guard: the SDK lists every route

## Refuses

A route doorman serves that the SDK does not list, or a listed route doorman does not serve.

## Why

The route would be usable only by hand-written HTTP calls.

## Caught by

`tests/web/routes/test_sdk_coverage.py`

## Standard

[every-route-in-the-sdk](../standards/every-route-in-the-sdk.md)

## When it fires

Add or remove the row in `clients/python/src/doorman_client/routes.py`, with its SDK method. For a new route module,
add it to the test's `ROUTERS`.
