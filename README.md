# Enterprise Connect – Backend

Python FastAPI modular monolith for Enterprise Connect (chat, calls, meetings).
One image runs three process types (SDD ADR-01):

| Process | Entrypoint | Port |
|---|---|---|
| api (REST `/api/v1`) | `uvicorn app.main_api:app` | 8000 |
| realtime (WebSocket) | `uvicorn app.main_realtime:app` | 8001 |
| worker (Taskiq) | `taskiq worker app.main_worker:broker` | – |
| outbox relay (PoC) | `python -m app.main_relay` | – |

## Status: Task 10 proof of concept

Implemented and tested end to end (see `tests/`):

| Endpoint | What it does |
|---|---|
| `POST /api/v1/auth/login` | Argon2id password check, returns a 15-minute EdDSA access token |
| `POST /api/v1/auth/ws-ticket` | One-time 30-second WebSocket ticket (Redis, GETDEL) |
| `POST /api/v1/conversations/direct` | Get or create the single DM between two employees |
| `POST /api/v1/conversations/{id}/messages` | Send: per-conversation `seq`, idempotent on `client_msg_id`, outbox row in the same transaction |
| `GET /api/v1/conversations/{id}/messages?after_seq=` | Ordered catch-up |
| `POST /api/v1/conversations/{id}/call-token` | 10-minute LiveKit token scoped to the conversation's room |
| `WS /ws?ticket=` (realtime) | Receives `message.created` frames via outbox relay → Redis `u:{id}` |

PoC limits, by design (full versions are in the phase plan): no refresh tokens, lockout
or rate limits yet (Phase 1); direct conversations only (Phase 2); the relay polls every
100 ms as its own process (moves into the worker with LISTEN/NOTIFY in Phase 2); the call
token is not yet a call lifecycle (Phases 5–6). Employees are created with
`python -m app.cli create-employee` until the admin console exists.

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
tests/integration  needs PostgreSQL + Redis (EC_IT_DATABASE_URL, EC_IT_REDIS_URL);
                   LiveKit test also needs EC_IT_LIVEKIT_URL/_API_KEY/_API_SECRET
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
EC_NEW_PASSWORD='...' uv run python -m app.cli create-employee --email a@example.com --name Asha
```

## Rules

- No secrets in code or git; configuration only through `EC_*` environment variables.
- No mocked or placeholder endpoints: a route is added only with its real implementation and tests.
- Design documents: SRS, SDD, ER, API spec (linked from the project).
