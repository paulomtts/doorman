# Logs

Your app writes lines to standard output. **Its own Alloy** sends them to doorman, signed in as your app, and you read
them in Grafana under your app's name.

```text
your app's container ──stdout──> your Alloy ──POST /logs, as your app──> doorman ──> Loki ──> Grafana
  label doorman.push=<your app's client ID>
```

## 1. Write JSON lines

```python
import logging

from doorman_client import JsonFormatter

handler = logging.StreamHandler()
handler.setFormatter(JsonFormatter("notes"))
logging.basicConfig(level=logging.INFO, handlers=[handler])
```

```json
{"time": "2026-12-05T06:46:59.551035+00:00", "level": "INFO", "logger": "httpx", "app": "notes", "message": "HTTP Request: POST http://doorman:8000/check \"HTTP/1.1 200 OK\"", "user_id": "752e9269-…"}
```

`user_id` is added to lines logged while handling a request from a signed-in person. At `INFO`, `httpx` logs each call
the SDK makes; the SDK never logs a token, a secret or a cookie.

## 2. Run Alloy next to your app

Label the app's container with your app's client ID, such as `doorman.push: notes`, and run Alloy with doorman's
`deploy/alloy/remote-example.alloy` and four variables: `DOORMAN_LOGS_URL`, `DOORMAN_TOKEN_URL`, `DOORMAN_CLIENT_ID`
and `DOORMAN_CLIENT_SECRET`. The whole `compose.yaml` is in [Build an App, step 7](../getting-started/build-an-app.md#step-7-run-it-in-docker-with-its-logs).

!!! note "Several apps on one Docker host"
    Each app's Alloy collects only the containers whose `doorman.push` label is its own client ID, so apps with their
    own Alloy on one machine never send each other's lines. Label a container only with your own app's client ID:
    the Alloy of the app it names would send its lines, under that app's name.

- Do not also label the container `doorman.logs=true`: doorman's own Alloy collects that label, and the lines would be
  stored twice.
- From another machine, both addresses must be HTTPS, which comes with the server deployment.
- After an operator renews the app's secret or re-enables it, put the new secret in Alloy's environment and restart
  it.

## 3. Read them in Grafana

Open <http://localhost:3000>, choose "Sign in with Keycloak" (as `demo` locally), then **Explore**, **Loki**:

```text
{app="notes"}
{app="notes"} | container="doorman-example-notes-notes-1"
{app="notes"} | json | level="WARNING"
```

doorman sets `app` from the token, whatever the lines claim, and keeps only `service` and `container` beside each line.

## From code, without Alloy

```python
from doorman_client import LogLine

await doorman.logs.send(["invoice 7 paid", LogLine("earlier", at=then)], service="worker")
```

Lines older than an hour, or over 256,000 bytes, are refused; the SDK sends them in batches under a mebibyte.

## What doorman does with a push

- **Who may push**: exactly who may make any other app call (not a disabled app, a token from before a cut-off, a
  person's token or an unregistered client), checked before the body is read and again just before the lines go to
  Loki, so a disable or cut-off that lands meanwhile stops them (401). One that lands during the call to Loki does not.
- **Labels**: `app` comes from the token. Every other label is dropped except `service` and `container`, kept beside
  each line (structured metadata, never labels, so they cost Loki no index). They are whatever the sender says, so a
  pushed line may name the same container as one on doorman's machine: `{container="..."}` matches only that
  machine's lines, `| container="..."` matches both, and `{app=...}` tells them apart. The sender's own metadata and
  `X-Scope-OrgID` are ignored, and Loki makes up no `service_name`.
- **Refused whole (400, and Alloy drops the batch)**: a line dated over an hour ago or over five minutes ahead, a line
  over 256,000 bytes, a stream's labels over 4 KiB, or a `service` or `container` that is not a plain name. A batch
  stops at its first bad line.
- **Size (413)**: at most 2 MiB as sent and unpacked, 1,000 streams and 50,000 lines; a body that says it unpacks to
  more is refused before unpacking. Only Loki's push format (snappy-compressed protobuf) is taken, as Alloy sends it,
  at most 1 MiB a batch.
- **60 MiB a minute per app**, counted as Loki counts (each line with its `service` and `container`). A batch that
  would pass it is refused whole and not counted: 429, with `Retry-After`. Alloy (v1.22.0) ignores `Retry-After` and
  retries on its own backoff, from half a second, doubling, up to ten times (about eight and a half minutes), so the
  batch is stored once the next minute starts.
- **Busy or failing**: eight pushes at a time in all, two per app, else 503. The body must arrive within 10 seconds
  (408), and the call to Loki times out after 10 seconds without progress. Loki down, failing or over its own limits:
  503, and Alloy retries; a line resent after a 503 is not stored twice. Loki refusing for good (another 4xx, such as
  a line over an hour older than the newest the app has stored): 400, Alloy drops it, and Loki keeps the lines of the
  batch it did accept.
- Neither the token nor the lines are logged. Loki is not published; only doorman writes to it.
