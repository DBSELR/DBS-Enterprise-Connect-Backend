# One image, three process types (SDD ADR-01). The command is chosen in Compose:
#   api:      uvicorn app.main_api:app --host 0.0.0.0 --port 8000
#   realtime: uvicorn app.main_realtime:app --host 0.0.0.0 --port 8001
#   worker:   taskiq worker app.main_worker:broker
FROM python:3.12-slim AS base
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 UV_COMPILE_BYTECODE=1 UV_LINK_MODE=copy
COPY --from=ghcr.io/astral-sh/uv:0.5 /uv /usr/local/bin/uv
WORKDIR /srv

FROM base AS deps
COPY pyproject.toml uv.lock ./
RUN uv sync --frozen --no-dev --no-install-project

FROM base AS runtime
RUN useradd --system --uid 10001 --home /srv ec
COPY --from=deps /srv/.venv /srv/.venv
COPY app ./app
COPY migrations ./migrations
COPY alembic.ini ./
ENV PATH="/srv/.venv/bin:$PATH"
USER ec
EXPOSE 8000 8001
CMD ["uvicorn", "app.main_api:app", "--host", "0.0.0.0", "--port", "8000"]
