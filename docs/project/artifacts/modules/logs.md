# Module: logs

## Responsibility

Takes the log lines an app pushes from its own stack and stores them under that app's name.

## Behavior

One use case, push: read the batch, check its bounds, count its size against the app's minute, look at the app again,
and store the lines.

## Invariants

- Lines are stored under the calling app's name and no other; only `service` and `container` are kept (INV-35).
- A batch is stored whole or not at all, within bounds: 2 MiB, 1,000 streams, 50,000 lines, 256,000 bytes a line,
  dated at most an hour back or five minutes ahead (INV-36).
- At most 60 MiB a minute per app.
- No line is sent after a disable or cut-off has landed (INV-11; the accepted window is X9).
- Neither tokens nor lines are logged.

## Contract

`PushLogs(app, body, issued_at)` answers `Stored`, `Invalid`, `TooLarge`, `Limited`, `Refused` or `Unreachable`.

## Dependencies via ports

| Need | Port |
|---|---|
| Decoding Loki's push format | `BatchReader` |
| Storing the lines | `LogStore` |
| The app as it is now | `Senders` |
| The bytes allowance | `DataQuota` |
| Time | `Clock` (kernel) |
