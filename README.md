# Enterprise Connect – Backend

Python FastAPI modular monolith for Enterprise Connect (chat, calls, meetings).
One image runs three process types (SDD ADR-01):

| Process | Entrypoint | Port |
|---|---|---|
| api (REST `/api/v1`) | `uvicorn app.main_api:app` | 8000 |
| realtime (WebSocket) | `uvicorn app.main_realtime:app` | 8001 |
| worker (Taskiq) | `taskiq worker app.main_worker:broker` | – |

## Status

Repository structure only (Task 9). What exists and is tested: settings loading,
DB/Redis lifecycle, `/healthz` and `/readyz`, Alembic wiring. No business module is
implemented yet; module folders under `app/modules/` are intentionally empty.

## Layout

```
app/
  main_api.py  main_realtime.py  main_worker.py
  core/          settings, db, lifespan, health
  modules/       one folder per bounded context (see app/modules/README.md)
  realtime/      WebSocket gateway, ticket auth, Redis fan-out
  integrations/  livekit, storage (S3-compatible), push, email, clamav
  outbox/        transactional outbox relay
  shared/        cross-cutting helpers (errors, pagination, ids)
migrations/      Alembic (async)
tests/unit       no external services
tests/integration  needs PostgreSQL + Redis (EC_IT_* variables)
docker/Dockerfile
```

## Local development

Requires Python 3.12+ and [uv](https://docs.astral.sh/uv/). PostgreSQL and Redis come
from the `enterprise-connect-infra` dev stack.

```bash
cp .env.example .env       # fill in local values; never commit .env
uv sync
uv run uvicorn app.main_api:app --reload
uv run pytest
uv run alembic upgrade head
```

## Rules

- No secrets in code or git; configuration only through `EC_*` environment variables.
- No mocked or placeholder endpoints: a route is added only with its real implementation and tests.
- Design documents: SRS, SDD, ER, API spec (linked from the project).
