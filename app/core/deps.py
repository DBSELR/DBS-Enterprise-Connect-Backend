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
