# ADR 0002: An edited copy of the xarch web profile

## Status

Accepted. Owner, 2026-12-03; further library allowances approved 2026-12-04.

## Context

The code's structure is checked by `xarch`. The bundled `web` profile expects translations and rendered pages, and
doorman is a JSON service whose platform clients need libraries of their own.

## Decision

Use a copy of the `web` profile (`architecture/doorman/`), without `web/i18n/` and `web/ui/`, that lets `platform/`,
`web/` and `bootstrap/` import the extra libraries they need.

## Consequences

`xarch check --strict` is part of the gate and reports each extra allowance. Profile changes need the owner's approval.

## Alternatives

The bundled `web` profile as it is (chosen first, then replaced by the copy), the bundled `cli` profile, or a custom
profile started from `web`.
