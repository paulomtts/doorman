# Standard: no secrets in output

## Rule

No secret, token, code, cookie value, payload or log line goes into a log, an error message or a `repr`; a secret is
returned once.

## Why

The approved rules require it (INV-37, P-31).

## Do

Answer a bad request by naming the field and what is wrong with it.

## Don't

Echo the request's input back in the error: it may hold a secret.
