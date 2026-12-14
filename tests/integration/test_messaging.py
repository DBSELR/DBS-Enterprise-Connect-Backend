import asyncio
import uuid

from httpx import AsyncClient
from sqlalchemy import func, select

from app.core.config import get_settings
from app.core.db import make_engine, make_sessionmaker
from app.outbox.models import OutboxEvent
from tests.integration.conftest import login


async def _dm(client: AsyncClient, a, b) -> tuple[str, dict[str, str], dict[str, str]]:
    ha, hb = await login(client, a.email), await login(client, b.email)
    r = await client.post(
        "/api/v1/conversations/direct", json={"employee_id": str(b.id)}, headers=ha
    )
    assert r.status_code == 200, r.text
    return r.json()["id"], ha, hb


async def test_direct_conversation_is_unique_per_pair(client: AsyncClient, make_user) -> None:
    a, b = await make_user("Asha"), await make_user("Bala")
    conv_id, ha, hb = await _dm(client, a, b)
    r = await client.post(
        "/api/v1/conversations/direct", json={"employee_id": str(a.id)}, headers=hb
    )
    assert r.json()["id"] == conv_id
    assert sorted(r.json()["member_ids"]) == sorted([str(a.id), str(b.id)])


async def test_send_assigns_increasing_seq_and_writes_outbox(
    client: AsyncClient, make_user
) -> None:
    a, b = await make_user("Asha"), await make_user("Bala")
    conv_id, ha, hb = await _dm(client, a, b)
    seqs = []
    for i, h in enumerate([ha, hb, ha]):
        r = await client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"client_msg_id": f"m{i}", "body": f"hello {i}"},
            headers=h,
        )
        assert r.status_code == 201, r.text
        seqs.append(r.json()["seq"])
    assert seqs == [1, 2, 3]

    r = await client.get(f"/api/v1/conversations/{conv_id}/messages?after_seq=1", headers=hb)
    assert [m["body"] for m in r.json()["items"]] == ["hello 1", "hello 2"]
    assert r.json()["last_seq"] == 3

    engine = make_engine(str(get_settings().database_url))
    async with make_sessionmaker(engine)() as s:
        n = await s.scalar(select(func.count()).select_from(OutboxEvent))
    await engine.dispose()
    assert n == 3


async def test_retry_with_same_client_msg_id_is_idempotent(client: AsyncClient, make_user) -> None:
    a, b = await make_user("Asha"), await make_user("Bala")
    conv_id, ha, _ = await _dm(client, a, b)
    body = {"client_msg_id": "retry-1", "body": "only once"}
    r1 = await client.post(f"/api/v1/conversations/{conv_id}/messages", json=body, headers=ha)
    r2 = await client.post(f"/api/v1/conversations/{conv_id}/messages", json=body, headers=ha)
    assert (r1.status_code, r2.status_code) == (201, 200)
    assert r1.json()["id"] == r2.json()["id"]
    r = await client.get(f"/api/v1/conversations/{conv_id}/messages", headers=ha)
    assert len(r.json()["items"]) == 1


async def test_concurrent_sends_get_unique_gapless_seq(client: AsyncClient, make_user) -> None:
    a, b = await make_user("Asha"), await make_user("Bala")
    conv_id, ha, hb = await _dm(client, a, b)

    async def send(i: int):
        return await client.post(
            f"/api/v1/conversations/{conv_id}/messages",
            json={"client_msg_id": f"c{i}", "body": str(i)},
            headers=ha if i % 2 else hb,
        )

    results = await asyncio.gather(*(send(i) for i in range(20)))
    assert all(r.status_code == 201 for r in results)
    assert sorted(r.json()["seq"] for r in results) == list(range(1, 21))


async def test_non_member_cannot_read_or_post(client: AsyncClient, make_user) -> None:
    a, b, c = await make_user("Asha"), await make_user("Bala"), await make_user("Chitra")
    conv_id, _, _ = await _dm(client, a, b)
    hc = await login(client, c.email)
    r = await client.get(f"/api/v1/conversations/{conv_id}/messages", headers=hc)
    assert r.status_code == 404
    r = await client.post(
        f"/api/v1/conversations/{conv_id}/messages",
        json={"client_msg_id": "x", "body": "intrude"},
        headers=hc,
    )
    assert r.status_code == 404
    r = await client.post(f"/api/v1/conversations/{conv_id}/call-token", headers=hc)
    assert r.status_code == 404


async def test_cannot_dm_yourself_or_unknown_employee(client: AsyncClient, make_user) -> None:
    a = await make_user("Asha")
    ha = await login(client, a.email)
    r = await client.post(
        "/api/v1/conversations/direct", json={"employee_id": str(a.id)}, headers=ha
    )
    assert r.status_code == 422
    r = await client.post(
        "/api/v1/conversations/direct", json={"employee_id": str(uuid.uuid4())}, headers=ha
    )
    assert r.status_code == 404
