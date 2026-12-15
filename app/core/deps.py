"""Request dependencies: DB session, Redis, authenticated employee."""

import uuid
from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import InvalidTokenError, decode_access_token
from app.shared.errors import ApiError

_bearer = HTTPBearer(auto_error=False)


async def get_session(request: Request) -> AsyncIterator[AsyncSession]:
    async with request.app.state.sessionmaker() as session:
        yield session


def get_redis(request: Request) -> Redis:
    redis: Redis = request.app.state.redis
    return redis


async def current_employee_id(
    creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
) -> uuid.UUID:
    if creds is None or creds.scheme.lower() != "bearer":
        raise ApiError(401, "AUTH_REQUIRED", "Missing bearer token")
    try:
        return decode_access_token(creds.credentials)
    except InvalidTokenError:
        raise ApiError(401, "AUTH_INVALID_TOKEN", "Invalid or expired token") from None


SessionDep = Annotated[AsyncSession, Depends(get_session)]
RedisDep = Annotated[Redis, Depends(get_redis)]
EmployeeIdDep = Annotated[uuid.UUID, Depends(current_employee_id)]


async def bearer_or_device_employee_id(request: Request, session: SessionDep) -> uuid.UUID:
    """Accepts `Bearer <access token>` or `Device <device id>.<device secret>`.

    The device form is used only by the native call plugin on call endpoints.
    """
    from app.modules.devices.service import authenticate_device

    header = request.headers.get("authorization", "")
    scheme, _, value = header.partition(" ")
    if scheme.lower() == "bearer" and value:
        try:
            return decode_access_token(value)
        except InvalidTokenError:
            raise ApiError(401, "AUTH_INVALID_TOKEN", "Invalid or expired token") from None
    if scheme.lower() == "device" and "." in value:
        raw_id, _, secret = value.partition(".")
        try:
            device_id = uuid.UUID(raw_id)
        except ValueError:
            device_id = None
        dev = await authenticate_device(session, device_id, secret) if device_id else None
        if dev is not None:
            return dev.employee_id
        raise ApiError(401, "AUTH_INVALID_DEVICE", "Invalid device credential")
    raise ApiError(401, "AUTH_REQUIRED", "Missing credentials")


CallerDep = Annotated[uuid.UUID, Depends(bearer_or_device_employee_id)]
