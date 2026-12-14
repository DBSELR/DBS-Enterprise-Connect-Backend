"""WebSocket gateway: `/ws?ticket=...`.

The client first gets a one-time ticket from POST /api/v1/auth/ws-ticket (30 s), so the
long-lived access token never appears in a URL. After redeeming it the socket
subscribes to Redis channel `u:{employee_id}` and forwards each event as a JSON frame.
Messages are sent over REST; the socket only receives (SDD ADR-05).
"""

import asyncio
import contextlib
import json

from fastapi import APIRouter, WebSocket, WebSocketDisconnect
from redis.asyncio import Redis

from app.modules.auth.service import redeem_ws_ticket
from app.outbox.relay import user_channel

router = APIRouter()

CLOSE_UNAUTHORIZED = 4401


@router.websocket("/ws")
async def ws(websocket: WebSocket, ticket: str = "") -> None:
    redis: Redis = websocket.app.state.redis
    employee_id = await redeem_ws_ticket(redis, ticket) if ticket else None
    if employee_id is None:
        await websocket.close(code=CLOSE_UNAUTHORIZED)
        return
    await websocket.accept()
    pubsub = redis.pubsub()
    await pubsub.subscribe(user_channel(str(employee_id)))
    await websocket.send_text(
        json.dumps({"type": "ready", "data": {"employee_id": str(employee_id)}})
    )

    async def forward() -> None:
        async for item in pubsub.listen():
            if item.get("type") == "message":
                await websocket.send_text(item["data"])

    async def receive() -> None:
        # Only application-level pings are accepted from the client.
        while True:
            raw = await websocket.receive_text()
            with contextlib.suppress(ValueError):
                if json.loads(raw).get("type") == "ping":
                    await websocket.send_text('{"type":"pong"}')

    tasks = [asyncio.create_task(forward()), asyncio.create_task(receive())]
    try:
        await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
    except WebSocketDisconnect:
        pass
    finally:
        for t in tasks:
            t.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)
        await pubsub.unsubscribe()
        await pubsub.aclose()
