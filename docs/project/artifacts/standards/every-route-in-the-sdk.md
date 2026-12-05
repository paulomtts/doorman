# Standard: every route is in the SDK

## Rule

Every route doorman serves has an SDK method, and the SDK imports no web framework.

## Why

An app developer should write no HTTP call of their own, whatever framework they use (ADR 0023).

## Do

Add the route, its row in `clients/python/src/doorman_client/routes.py` and a typed method that takes and returns
plain values.

## Don't

Add a route and leave apps to call it by hand, or have the SDK take a FastAPI request.
