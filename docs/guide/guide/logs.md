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
