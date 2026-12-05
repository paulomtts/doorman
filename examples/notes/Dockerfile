FROM python:3.15-slim

COPY --from=ghcr.io/astral-sh/uv:0.13.12 /uv /usr/local/bin/uv
COPY --from=client . /srv/clients/python
WORKDIR /srv/examples/notes
COPY pyproject.toml uv.lock ./
RUN UV_PYTHON_DOWNLOADS=never uv sync --frozen --no-cache
COPY app.py ./

USER nobody
CMD [".venv/bin/uvicorn", "app:app", "--host", "0.0.0.0", "--port", "9100", "--no-access-log"]
