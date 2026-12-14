from httpx import AsyncClient

from tests.integration.conftest import login


async def test_login_success_and_case_insensitive_email(client: AsyncClient, make_user) -> None:
    u = await make_user("Asha")
    headers = await login(client, u.email.upper())
    assert headers["Authorization"].startswith("Bearer ")


async def test_login_wrong_password_and_unknown_email_look_the_same(
    client: AsyncClient, make_user
) -> None:
    u = await make_user("Asha")
    r1 = await client.post("/api/v1/auth/login", json={"email": u.email, "password": "nope"})
    r2 = await client.post(
        "/api/v1/auth/login", json={"email": "nobody@example.com", "password": "nope"}
    )
    assert r1.status_code == r2.status_code == 401
    assert (
        r1.json()
        == r2.json()
        == {"error": {"code": "AUTH_INVALID_CREDENTIALS", "message": "Invalid email or password"}}
    )


async def test_protected_route_requires_token(client: AsyncClient) -> None:
    r = await client.post("/api/v1/auth/ws-ticket")
    assert r.status_code == 401
    r = await client.post("/api/v1/auth/ws-ticket", headers={"Authorization": "Bearer junk"})
    assert r.status_code == 401
    assert r.json()["error"]["code"] == "AUTH_INVALID_TOKEN"


async def test_ws_ticket_is_one_time(client: AsyncClient, make_user) -> None:
    from app.modules.auth.service import redeem_ws_ticket

    u = await make_user("Asha")
    r = await client.post("/api/v1/auth/ws-ticket", headers=await login(client, u.email))
    assert r.status_code == 200
    ticket = r.json()["ticket"]
    redis = client._transport.app.state.redis  # type: ignore[attr-defined]
    assert await redeem_ws_ticket(redis, ticket) == u.id
    assert await redeem_ws_ticket(redis, ticket) is None
