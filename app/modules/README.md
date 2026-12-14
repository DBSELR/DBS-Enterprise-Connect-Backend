# Modules

Each folder is one bounded context of the modular monolith (SDD ADR-01). Modules talk to
each other only through their `service.py` public functions or through outbox events,
never by importing another module's `models.py` or `repository.py`.

Every module will contain, once implemented:

| File | Purpose |
|---|---|
| `router.py` | FastAPI routes (thin: validate, authorize, call service) |
| `schemas.py` | Pydantic v2 request/response models |
| `models.py` | SQLAlchemy 2.0 ORM models |
| `service.py` | Business rules and transactions |
| `repository.py` | Queries |
| `events.py` | Outbox event types this module emits |
| `permissions.py` | RBAC checks for this module |

| Module | Scope (SRS ids) | Phase |
|---|---|---|
| auth | login, refresh rotation, sessions, devices, WS tickets (FR-AUTH) | 1 |
| employees | directory, profiles, presence (FR-EMP) | 1 |
| departments | departments and hierarchy | 1 |
| rbac | roles, permissions, assignments | 1 |
| conversations | direct, group, channel conversations and members (FR-DM/GRP/CH) | 2 |
| messages | send, edit, delete, reactions, receipts, sync, search (FR-MSG) | 2 |
| files | presigned upload/download, scanning (FR-FILE) | 3 |
| notifications | in-app, push, email (FR-NTF) | 3 |
| calls | 1:1 and group calls, LiveKit tokens, webhooks (FR-CALL) | 5-6 |
| meetings | scheduled meetings, invites, lobby (FR-MTG) | 7 |
| admin | administration console APIs (FR-ADM) | 8 |
| audit | append-only audit log | 1 |

Folders are empty on purpose: no module code exists yet.
