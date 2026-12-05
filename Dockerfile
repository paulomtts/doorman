FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
WORKDIR /srv

COPY pyproject.toml uv.lock ./
RUN UV_PYTHON_DOWNLOADS=never uv sync --frozen --no-dev --no-cache

COPY alembic.ini ./
COPY app ./app

RUN useradd --system --no-create-home doorman
USER doorman

EXPOSE 8000
CMD ["/srv/.venv/bin/python", "-m", "app.bootstrap.main"]
