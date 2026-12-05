# Branded Keycloak screens, and members only

Status: direction approved by the owner on 2026-12-04: switch back to Keycloak screens with the shared theme (the owner
also asked whether apps could register their themes), and add refusing non-members at sign-in as well. Details marked
**(call)** were decided while the owner was away on 2026-12-05 and are theirs to overrule. It replaces what remains of
`2026-12-04-app-login-and-sdk-design.md`.

## Intent

People sign in on Keycloak's screens, which look like the app they are signing in to. An app sets that with a few
values, never with HTML, CSS or script. Someone who is not a member of an app cannot sign in to it.

## Approaches

| Branding | Trade-off | |
|---|---|---|
| One Keycloak theme per app | Full freedom; an operator installs each, and app code runs on the password page | Rejected |
| **One shared theme reading a few values from the app's client** | Little freedom; nothing an app sends can run | **Chosen by the owner** |

| Refusing non-members | Trade-off | |
|---|---|---|
| Built-in per-app flow ending in "Deny" | Needs a flow per app, which doorman may not create; a refusal counts as a failed login and locks the account | Rejected (tested) |
| Our flow set on each app client by doorman | Needs the flow's ID, which doorman's account may not read; apps registered earlier stay open until someone updates them | Rejected after review **(call, changed from the first choice)** |
| **A realm client policy that enforces our flow on every client holding a `member` role** | Realm configuration instead of doorman code; covers existing apps at once (tested, spike option D) | **Chosen (call)** |

## Branding

```python
Definition(..., branding=Branding(title="Notes", logo="static/logo.png", accent="#7e57c2", welcome="Sign in to Notes"))
```

All parts optional. It is part of the definition: registered, updated, read back and compared like the rest.

| Value | Rule |
|---|---|
| `title` | 1 to 60 characters; no control, format or line-separator characters |
| `welcome` | 1 to 200 characters, same character rule; shown on the sign-in page only |
| `accent` | `#RRGGBB`, with at least 4.5:1 contrast against white **(call)** |
| `logo` | PNG, JPEG or WebP, at most 48 KB once base64; the file's signature must match; no SVG, no addresses |

- The SDK takes a file path or bytes for the logo; doorman receives a `data:` URI and validates everything. The theme
  checks again and drops what does not pass. doorman is the only writer of the client attributes
  (`doorman.brand.title`, `.logo`, `.accent`, `.welcome`).
- The app's title takes the place of "doorman" at the top of the page, with a small "Sign-in by doorman" line that no
  branding removes **(call)**. Without branding the page says "doorman".
- A title may not equal, ignoring case and spaces, a reserved name or another app's name or title **(call)**.
- Lengths are in Unicode code points. Leading or trailing spaces are refused. The theme's own length caps are twice
  these, so it only drops what doorman would never have stored.
- Every registration and update writes all four attributes, `""` when unset, merged with the client's other attributes:
  Keycloak keeps keys it is not sent.
- A page with no client still renders; the realm attribute `darkMode` is off.
- Light mode only, so one contrast rule is enough **(call)**.
- The card's top border follows the accent, and the spike's debug comment is removed.

**Theme.** `parent=keycloak.v2`, from the spike. The realm file sets `loginTheme`. It covers sign-in, wrong password,
forgotten password, setting a password from an invitation or reset, and sign-out. Expired links and unknown clients stay
plain. Mail to set a password always names the client, with or without `home_url`, so its page is branded.

**Emails stay plain doorman emails (call).** A theme cannot tell which app an email is for; branding them needs a custom
mail provider.

## Members only

- A small authenticator, `require-app-member`: passes an account that holds the client's `member` role, directly or
  through groups.
- Flow `app-browser`, in the realm file, in exactly this shape: a REQUIRED sub-flow holding the usual alternatives
  (cookie, username and password forms), then `require-app-member`, REQUIRED. The step offers only REQUIRED.
- A client policy with the condition "client has the role `member`" and the `auth-flow-enforcer` executor applies that
  flow to every app. If this fails in testing, say so and use the per-client setting instead.
- **Password reset is a second way in** and is a realm-wide flow, so the policy does not cover it. Finishing a reset
  started from an app's sign-in page logs the person in. The realm's reset-credentials flow becomes a copy of the
  built-in one that ends with `require-app-member`, configured to pass clients that have no `member` role (account
  console, Grafana). In `app-browser` the same step refuses a client without the role.
- A refusal is a page saying the account is not a member of this app. It uses a challenge, not a failure, so it does not
  count towards lock-out; submitting that page shows it again. It holds for single sign-on and `prompt=none` too.
- If the authenticator is missing or fails, nobody signs in to an app. It never lets someone through.
- **Prove it live**, for a non-member: fresh sign-in, single sign-on from another app, `prompt=none`, a completed
  "forgot password" reset followed to the end, and an invitation or set-password link: none may yield a code or token
  for the app. A member's same paths still work, and so do the account console and Grafana.
- doorman never turns on token exchange, device or direct grants for app clients.
- A removed member's refresh still succeeds at Keycloak with no roles; the SDK already refuses such a token.

## Image and existing installations

One image, `FROM quay.io/keycloak/keycloak:26.8.2`, with the theme and the authenticator, then `kc.sh build`. The Java is
compiled in an earlier build stage from an official JDK image against Keycloak's own jars; no build tool or downloaded
library, and no jar in the repository **(call)**. The theme copies keycloak.v2's `template.ftl`; compare it and the
authenticator at every Keycloak upgrade. The spike's email templates are not shipped.

A realm file is read only when the realm is first created. A realm that already exists needs the theme, `darkMode`
off, both flows and the policy set once: an idempotent, non-destructive step run with the Keycloak bootstrap admin (not
doorman's account), documented.

## Existing things this changes

The setup-mail test that expects no client without `home_url`; rules X2 and A10 in `docs/rules/invariants.md` (leave
the rules for the rules step); Keycloak client payload tests; reading stored definitions saved without branding; the
SDK definition's comparison (doorman stores the `data:` URI exactly as sent).

## Left to the builder

File layout, the refusal page's wording, how the one-time step is run.

## Not included

Branded emails, per-app custom themes, a Content-Security-Policy change, social or two-factor sign-in.
