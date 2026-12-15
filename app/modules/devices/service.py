import hashlib
import hmac
import secrets
import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.devices.models import Device


def _hash(secret: str) -> str:
    return hashlib.sha256(secret.encode()).hexdigest()


async def register_device(
    session: AsyncSession,
    *,
    employee_id: uuid.UUID,
    platform: str,
    push_token: str,
    apns_env: str | None,
    app_version: str | None,
) -> tuple[Device, str]:
    """Create or take over the row for this push token; returns a fresh device secret."""
    secret = secrets.token_urlsafe(32)
    dev = (
        await session.execute(select(Device).where(Device.push_token == push_token))
    ).scalar_one_or_none()
    if dev is None:
        dev = Device(
            push_token=push_token,
            employee_id=employee_id,
            platform=platform,
            apns_env=apns_env,
            app_version=app_version,
            secret_hash=_hash(secret),
        )
        session.add(dev)
    else:
        # Same phone, possibly a different employee signed in: the old secret stops working.
        dev.employee_id, dev.platform, dev.apns_env = employee_id, platform, apns_env
        dev.app_version, dev.secret_hash = app_version, _hash(secret)
    await session.commit()
    await session.refresh(dev)
    return dev, secret


async def authenticate_device(
    session: AsyncSession, device_id: uuid.UUID, secret: str
) -> Device | None:
    dev = await session.get(Device, device_id)
    if dev is None or not hmac.compare_digest(dev.secret_hash, _hash(secret)):
        return None
    return dev


async def devices_for(session: AsyncSession, employee_id: uuid.UUID) -> list[Device]:
    rows = await session.execute(select(Device).where(Device.employee_id == employee_id))
    return list(rows.scalars())


async def remove_device(session: AsyncSession, device_id: uuid.UUID) -> None:
    await session.execute(delete(Device).where(Device.id == device_id))
    await session.commit()
