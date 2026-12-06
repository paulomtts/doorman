# Notes on doorman

People sign in, write notes and share them by email: one FastAPI file, `app.py`, with its own Alloy for logs. Sharing
a note also sends the app a job, `note-shared`, which doorman delivers to `POST /hooks/jobs`; that route checks it with
`doorman.deliveries.verify` and logs the delivery's ID. The guide's "Build an App" page
(`docs/guide/getting-started/build-an-app.md`) builds it step by step.

With doorman's stack up (`docker compose up -d --build` at the repository's root), run from this folder:

```sh
uv run doorman issue-token notes                     # the operator: type demo, then DEMO_USER_PASSWORD from the root .env
uv run doorman register app:doorman                  # you: paste the token; the app's secret goes to .env
docker compose up -d --build                         # the app on http://localhost:9100, and its Alloy
uv run doorman invite app:doorman you@example.com    # you: the email to set a password is in Mailpit, http://localhost:8025
```

Then open <http://localhost:9100/login>, sign in, and try the notes routes from `/docs`. After sharing a note, its
delivery shows in the app's logs (`docker compose logs notes`). If `notes` was registered before it had an endpoint,
send the new definition first: `uv run doorman update app:doorman`.

The endpoint, `http://notes:9100/hooks/jobs`, is plain HTTP on a name inside doorman's Docker network: the local stack
allows that (`ALLOW_LOCAL_CALLBACKS`), a real deployment does not.
