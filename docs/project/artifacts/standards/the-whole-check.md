# Standard: the whole check

## Rule

A change is finished only when the whole check passes, for the service and for the SDK. CI
(`.github/workflows/ci.yml`) runs these and more: formatting, the live stack and the proofs.

## Why

`AGENTS.md` requires it before any change is finished.

## Do

```sh
uv run xarch check --strict && uv run ruff check && uv run pytest
(cd clients/python && uv run pytest && uv run ruff check)
```

## Don't

Loosen the architecture profile, a check or a test to get a green run. Changes to the profile need the owner's approval.
