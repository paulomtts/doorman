# doorman

doorman signs people in to your apps and tells each app who may do what, so no app builds that again.

## What your app gets

- **Sign-in.** Sign-in pages that show your app's title, colour and logo; sessions and sign-out; requests from other
  sites refused; access tokens checked. One account works across every app it is invited to.
- **Who gets in.** Only people you invite can sign in; a new account is emailed a link to set its password. Give
  people roles across the whole app, remove them, and list your members.
- **Who can do what.** Declare your kinds of items, their actions and your roles. Ask whether a person may act on an
  item, share one item with one person, and list the items a person can see.
- **Logs.** Your app's log lines appear in one shared log viewer, under your app's name, beside every other app's.
- **Credits.** Keep named balances that refill over time: take some before an action, give them back, or charge a
  cost known only afterwards.
- **Jobs and events.** Send a job to your app or to another that accepts it, or publish an event that subscribed apps
  receive. doorman posts each one to the receiver's address and tries again if it does not answer; a job can be paid
  for from a balance.
- **Easy to plug in.** Describe your app in code and register it once. A Python SDK works with any framework or none;
  other languages call the HTTP API. Calls that change things take one value or a list.
- **Operator control.** An operator lets each app in with a one-time token, and can disable an app, enable it again
  and renew its secret. After a leak, the app's members and grants can be listed to see what changed.

## An app using it

```python
from doorman_client import Branding, Definition, Doorman

doorman = Doorman(Definition(
    name="notes",
    redirect_uris=["http://localhost:9100/callback"],
    resources={"note": ["read", "write"]},
    roles={"owner": ["note:read", "note:write"], "reader": ["note:read"]},
    branding=Branding(title="Notes", accent="#7e57c2"),
    endpoints={"jobs": "https://notes.example.com/hooks/jobs"},
    accepts={"note-shared": "jobs"},
))

# In your request handlers, whatever the framework:
start = await doorman.sessions.start()               # send the browser to start.url to sign in
user = await doorman.sessions.user(method, headers)  # who is signed in

await doorman.items.register("note", note_id, owner=user, role="owner")
await doorman.require(user, "note:write", note_id)   # raises unless doorman says yes

ana = await doorman.members.invite("ana@example.com")  # a new account is emailed a link
await doorman.items.grant("note", note_id, ana, "reader")
readable = [i async for i in doorman.items.visible_to(user, "note:read")]

taken = await doorman.credits.take("exports")          # taken.ok: whether there was enough
await doorman.jobs.send("notes", "note-shared", {"note": note_id})
delivery = await doorman.deliveries.verify(headers, body)  # in the route at /hooks/jobs
```

Register it once, with a one-time token from an operator: `uv run doorman register myapp.main:doorman`.

## Run it

You need Docker and uv.

```sh
cp .env.example .env   # first time only; fill in every value (an older .env needs DOORMAN_CALLBACKS_SECRET)
docker compose up -d --build
uv run --project clients/python python deploy/e2e.py   # optional end-to-end check, about a minute
```

doorman is then at http://localhost:8000. This is for local development only: plain HTTP, every port bound to this
machine.

Built on Keycloak, OpenFGA and Grafana Loki.

## Documentation

https://paulomtts.github.io/doorman/

## Licence

MIT (`LICENSE`); the few files taken from Keycloak and xarch keep their own licences, listed in `THIRD_PARTY_NOTICES.md`.
