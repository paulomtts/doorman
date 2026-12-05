# Sign people in

Four calls, with plain values in and out, so they work with any framework:

```python
start = await doorman.sessions.start()                 # send the browser to start.url, with start.cookie
cookie = await doorman.sessions.finish(url, headers)   # on the redirect address: the URL as received
user = await doorman.sessions.user(method, headers)    # on each request: a Principal
end = await doorman.sessions.end(headers)              # send the browser to end.url, with end.cookie
```

`headers` is any mapping or list of name-value pairs; each cookie is a `Set-Cookie` value to send back.
[Build an App, step 3](../getting-started/build-an-app.md#step-3-sign-people-in) shows them in FastAPI.

| Call | Raises |
|---|---|
| `finish` | `Unauthenticated` for a sign-in this browser did not start in the last ten minutes, or that went wrong; `NoAccess` for someone who is not a member |
| `user` | `Unauthenticated` when there is no session, or Keycloak ended it; `NotAllowed` for any method but `GET`, `HEAD` and `OPTIONS` without an `Origin` header equal to the app's, so other sites cannot act in a person's name |

`user` gives a `Principal`: `user_id` (Keycloak's ID for the person), `roles` (the app-wide roles their token carried)
and `claims`. Decide with [`can`](permissions.md), which asks doorman now, not with `roles`.

How it works: Keycloak's authorization code flow with PKCE. The browser keeps only a random session ID, in an
`HttpOnly`, `SameSite=Lax` cookie named `doorman-<app>` (`__Host-doorman-<app>` and `Secure` over https). The tokens
stay in a store on the server, and the SDK renews them shortly before they expire. `end` signs the person out here
and at Keycloak, which then sends the browser to `home_url`. If Keycloak cannot be reached and this process has not
yet learned its address, `end` still signs the person out here and sends the browser to `home_url` (else to your
app's root).

!!! warning "In production"
    Make sign-out a `POST` route, and keep access logs off for the redirect address: its URL carries the sign-in code.

## Members only

Keycloak refuses to sign anyone in to your app who is not its member, with a page saying so; your code never hears of
them. This holds on a fresh sign-in, through a session from another app, with `prompt=none`, and at the end of a
password reset started from your app's page. The page's "Sign in with another account" button ends that Keycloak
session and shows your sign-in form again; a refusal does not count towards locking the account. Invite people first
([Members](permissions.md#members)). `NoAccess` still covers someone removed while signed
in: their next renewed token has no roles.

## One redirect address per deployment

!!! warning "One deployment, one redirect address"
    The cookie's name, its `Secure` flag and the origin a change must come from all follow from the redirect address.

It is `Doorman(..., redirect_uri=...)`, else `DOORMAN_REDIRECT_URI`, else the definition's first `redirect_uris`
entry, and it must be one the definition lists. To develop on localhost and serve over https with one definition, list
both, and set the variable where the app is served:

```python
Definition(name="notes", redirect_uris=["http://localhost:9100/callback", "https://notes.example.com/callback"], ...)
```

```sh
DOORMAN_REDIRECT_URI=https://notes.example.com/callback   # in production; on your machine, leave it unset
```

## Several processes

Sessions are kept in memory, at most 100,000 of them. A restart signs people out of the app (Keycloak usually signs
them straight back in, without a password). Several processes need one shared store: any object with these four
methods.

```python
class RedisStore:
    async def get(self, key: str) -> str | None:
        return await redis.get(key)

    async def set(self, key: str, value: str, seconds: int) -> None:
        await redis.set(key, value, ex=seconds)

    async def delete(self, key: str) -> None:
        await redis.delete(key)

    async def replace(self, key: str, value: str, seconds: int) -> bool:
        return bool(await redis.set(key, value, ex=seconds, xx=True))


doorman = Doorman(definition, store=RedisStore())
```

`replace` saves the value only if the key still holds one, and says whether it did. It must check and save in one
step (one command, one SQL statement), never a read and then a write: a renewal saves its tokens with it, so a
session that another process signed out meanwhile stays signed out.

It holds people's tokens: guard it as you guard the app's secret.

## An API called with a token

When a caller sends a person's access token instead of a cookie (another service, a script), check it yourself:

```python
user = await doorman.verify(token)                       # raises Unauthenticated (401) or NoAccess (403)
user = await doorman.require(token, "note:read", note_id)  # verify, then ask doorman; NotAllowed (403) too
```

`verify` checks the signature, issuer, expiry, audience, that the token was issued to your app, and the `member` role.
None of these can be turned off.
