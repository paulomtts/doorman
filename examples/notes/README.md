# Notes on doorman

People sign in, write notes and share them by email: one FastAPI file, `app.py`, with its own Alloy for logs. The
guide's "Build an App" page (`docs/guide/getting-started/build-an-app.md`) builds it step by step.

With doorman's stack up (`docker compose up -d --build` at the repository's root), run from this folder:

```sh
uv run doorman issue-token notes                     # the operator: type demo, then DEMO_USER_PASSWORD from the root .env
uv run doorman register app:doorman                  # you: paste the token; the app's secret goes to .env
docker compose up -d --build                         # the app on http://localhost:9100, and its Alloy
uv run doorman invite app:doorman you@example.com    # you: the email to set a password is in Mailpit, http://localhost:8025
```

Then open <http://localhost:9100/login>, sign in, and try the notes routes from `/docs`.
