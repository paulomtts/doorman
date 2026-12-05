# Items, permissions and members

An **item** is one thing your app protects: a note, an invoice. doorman stores only its type and ID, and who holds
which role on it. A person may do something to an item through an **app-wide role** (given when invited, or later) or
a **grant** (a role on that one item).

## Ask before you act

```python
await doorman.require(user, "note:share", note_id)                  # raises NotAllowed (403) unless doorman says yes
await doorman.require(user, ["note:read", "note:share"], note_id)   # every one must be held

if await doorman.items.can(user, "note:read", note_id):
    ...
may = await doorman.items.can(user, ["note:read", "note:delete"], note_id)
may["note:delete"]   # Permissions reads as {"note:read": True, "note:delete": False}
if may:              # true only when every one is held
    ...
```

- `require` raises for anything but a clear yes: an unknown item, a permission the type lacks, doorman unreachable.
- `can` never raises: anything but a clear yes is `False`, and the reason is logged by the `doorman_client` logger.
- A list is 1 to 20 permissions of one type, asked in one request and counted as one check. An empty list is a
  `ValueError`, never a pass.
- `require` takes a `Principal` (from `sessions.user`) or a person's access token; `can` takes a `Principal` or a
  user ID. A user ID given to `require` is read as a token, and refused with 401.

## Items

```python
await doorman.items.register("note", note_id)                            # once, before any check on it
await doorman.items.register("note", note_id, owner=user, role="owner")  # and give its owner a role, in one request
await doorman.items.grant("note", note_id, reader_id, "reader")
await doorman.items.revoke("note", note_id, reader_id, "reader")
await doorman.items.delete("note", note_id)                              # and every grant on it

readable = [id async for id in doorman.items.visible_to(user, "note:read")]   # walks every page
grants = await doorman.items.grants()   # [Grant(item_type, item_id, user_id, role)], every grant of the app
```

!!! warning "A check on an unregistered item is `False`"
    doorman answers only about items your app registered, even for someone whose app-wide role covers every note.

Registering with `owner` and `role` is safe to send again: it grants the role on an item that is new, has no grants
yet, or on which the owner already holds that role. An item someone else holds a role on is refused with 409, and
nothing changes.

## Members

```python
user_id = await doorman.members.invite("ana@example.com", ["admin"])   # a new account is emailed a setup link
await doorman.members.add_role(user_id, "admin")
await doorman.members.remove_role(user_id, "admin")
await doorman.members.remove(user_id)        # every role and grant in the app goes
members = await doorman.members.list()       # [Member(user_id, email, roles)]
```

Everyone invited holds `member`, which is what lets them sign in. An account that has already set its password (in
another app) is added without an email. From the command line, as the app: `uv run doorman invite app:doorman ana@example.com
--role admin`.

Roles changed by hand in Keycloak can leave things behind; doorman cleans them up:

- Removing a person (or their `member` role) removes their grants even if their membership was already taken away
  in Keycloak.
- Inviting someone who is not a member first takes away every grant and role of the app they still hold, so they hold
  only `member` and the roles the invitation names; if its email then fails, they hold no role of the app at all.
  A member invited again keeps what they hold.

## One value or a list

Every call that changes something takes one value or a list, in one request:

```python
await doorman.items.register("note", [a, b, c], owner=user, role="owner")
await doorman.items.delete("note", [a, b])
await doorman.items.grant("note", note_id, [ana, bo], ["reader", "owner"])   # everyone gets every role
user_ids = await doorman.members.invite(["ana@example.com", "bo@example.com"], "reader")   # {email: user_id}
await doorman.members.remove([ana, bo])
```

- Text is always one value: `"reader"` is one role, never six letters.
- doorman checks every entry first: one it would refuse refuses the whole call, and nothing changes.
- At most 100 changes a call; each counts against the [limits](../reference/python-client.md#limits) as a single
  call would.
- An empty list changes nothing.
- If Keycloak, OpenFGA, the mail or doorman's own database fails part-way, the `DoormanError` says "stopped
  part-way": some changes may have been made, and sending the same call again is safe.
