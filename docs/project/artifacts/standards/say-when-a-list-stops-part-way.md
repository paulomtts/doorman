# Standard: say when a list stops part-way

## Rule

In a call with lists, the writes are wrapped in `part_way(done, writing=True)`.

## Why

A dependency may act and then fail. A plain error would let the app think nothing changed (P-04).

## Do

```python
with part_way(done, writing=True):
    self._relations.delete(catalog, grants)
    self._records.remove_resources(app, resources)
```

## Don't

```python
self._relations.delete(catalog, grants)  # a failure after this answers as if nothing had happened
self._records.remove_resources(app, resources)
```
