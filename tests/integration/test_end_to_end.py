"""End to end across real processes: api, realtime and outbox relay run as separate
uvicorn/python processes, exactly as in deployment. User B listens on a WebSocket,
user A sends over REST, and B must receive the message through outbox -> Redis -> socket.
"""

import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from collections.abc import Iterator

import httpx
import pytest
import websockets
from websockets.exceptions import InvalidStatus

from tests.integration.conftest import PASSWORD


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _wait_http(url: str, timeout: float = 15) -> None:
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            if httpx.get(url, timeout=1).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.2)
    raise TimeoutError(url)


@pytest.fixture
def stack() -> Iterator[tuple[str, str]]:
    api_port, rt_port = _free_port(), _free_port()
    env = dict(os.environ)
    procs = [
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main_api:app",
                "--port",
                str(api_port),
                "--log-level",
                "warning",
            ],
            env=env,
        ),
        subprocess.Popen(
            [
                sys.executable,
                "-m",
                "uvicorn",
                "app.main_realtime:app",
                "--port",
                str(rt_port),
                "--log-level",
                "warning",
            ],
            env=env,
        ),
        subprocess.Popen([sys.executable, "-m", "app.main_relay"], env=env),
    ]
    try:
        _wait_http(f"http://127.0.0.1:{api_port}/readyz")
        _wait_http(f"http://127.0.0.1:{rt_port}/readyz")
        yield f"http://127.0.0.1:{api_port}", f"ws://127.0.0.1:{rt_port}"
    finally:
        for p in procs:
            p.terminate()
        for p in procs:
            p.wait(timeout=10)


async def test_message_reaches_other_user_over_websocket(stack, make_user) -> None:
    api, ws_base = stack
    a, b = await make_user("Asha"), await make_user("Bala")
    async with httpx.AsyncClient(base_url=api) as c:

        async def token(u) -> dict[str, str]:
            r = await c.post("/api/v1/auth/login", json={"email": u.email, "password": PASSWORD})
            return {"Authorization": f"Bearer {r.json()['access_token']}"}

        ha, hb = await token(a), await token(b)
        conv = (
            await c.post(
                "/api/v1/conversations/direct", json={"employee_id": str(b.id)}, headers=ha
            )
        ).json()

        # Invalid ticket is refused with close code 4401.
        with pytest.raises(InvalidStatus):
            async with websockets.connect(f"{ws_base}/ws?ticket=bogus") as bad:
                await bad.recv()

        ticket = (await c.post("/api/v1/auth/ws-ticket", headers=hb)).json()["ticket"]
        async with websockets.connect(f"{ws_base}/ws?ticket={ticket}") as ws:
            ready = json.loads(await asyncio.wait_for(ws.recv(), 5))
            assert ready == {"type": "ready", "data": {"employee_id": str(b.id)}}

            t0 = time.perf_counter()
            sent = await c.post(
                f"/api/v1/conversations/{conv['id']}/messages",
                json={"client_msg_id": "e2e-1", "body": "Hello Bala"},
                headers=ha,
            )
            assert sent.status_code == 201
            frame = json.loads(await asyncio.wait_for(ws.recv(), 5))
            latency_ms = (time.perf_counter() - t0) * 1000
            print(f"\nREST send -> WebSocket receive latency: {latency_ms:.0f} ms")

            assert frame["type"] == "message.created"
            assert frame["data"]["body"] == "Hello Bala"
            assert frame["data"]["seq"] == 1
            assert frame["data"]["sender_id"] == str(a.id)

            await ws.send(json.dumps({"type": "ping"}))
            assert json.loads(await asyncio.wait_for(ws.recv(), 5)) == {"type": "pong"}

        # The ticket was consumed by the first connection and cannot be reused.
        with pytest.raises(InvalidStatus):
            async with websockets.connect(f"{ws_base}/ws?ticket={ticket}") as again:
                await again.recv()
