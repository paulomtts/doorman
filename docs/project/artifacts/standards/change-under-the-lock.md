# Standard: change an app under its lock

## Rule

A change to an app's definition or permissions takes the app's lock, then reads the app again and refuses it if the app
is disabled or the token is cut off.

## Why

Without it, a request running at once can undo a disable or a renewal, or bring back removed grants.

## Do

```python
with self._locks.hold(app):
    open_to(self._catalogs.get(app), issued_at).require_type(resource.type)
    self._records.add_resource(app, resource)
```

## Don't

```python
catalog = open_to(self._catalogs.get(app), issued_at)  # read before the lock: may be stale by the write
with self._locks.hold(app):
    self._records.add_resource(app, resource)
```
