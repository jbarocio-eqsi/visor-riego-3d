FROM ghcr.io/astral-sh/uv:0.13.4 AS uv
FROM python:3.13-slim

COPY --from=uv /uv /usr/local/bin/uv
WORKDIR /app

RUN apt-get update && apt-get install -y --no-install-recommends libexpat1 && rm -rf /var/lib/apt/lists/*
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev

COPY app ./app
COPY alembic.ini ./
COPY alembic ./alembic
RUN groupadd --gid 10001 visor \
    && useradd --uid 10001 --gid 10001 visor \
    && mkdir -p /app/data \
    && chown visor:visor /app/data

USER visor
CMD ["sh", "-c", "/app/.venv/bin/python -m app.migrate && exec /app/.venv/bin/uvicorn app.main:app --host 0.0.0.0 --port 8001"]
