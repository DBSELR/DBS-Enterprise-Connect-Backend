import uuid
from typing import Literal

from fastapi import APIRouter, Response, status
from pydantic import BaseModel, Field, model_validator

from app.core.deps import EmployeeIdDep, SessionDep
from app.modules.devices.models import Device
from app.modules.devices.service import register_device, remove_device
from app.shared.errors import ApiError

router = APIRouter(prefix="/api/v1/devices", tags=["devices"])


class DeviceIn(BaseModel):
    platform: Literal["ios", "android"]
    push_token: str = Field(min_length=16, max_length=4096)
    apns_env: Literal["sandbox", "production"] | None = None
    app_version: str | None = Field(default=None, max_length=40)

    @model_validator(mode="after")
    def _ios_needs_env(self) -> "DeviceIn":
        if self.platform == "ios" and self.apns_env is None:
            raise ValueError("apns_env is required for iOS devices")
        if self.platform == "android" and self.apns_env is not None:
            raise ValueError("apns_env is only for iOS devices")
        return self


class DeviceOut(BaseModel):
    device_id: uuid.UUID
    device_secret: str


@router.post("", response_model=DeviceOut)
async def register(body: DeviceIn, me: EmployeeIdDep, session: SessionDep) -> DeviceOut:
    dev, secret = await register_device(
        session,
        employee_id=me,
        platform=body.platform,
        push_token=body.push_token,
        apns_env=body.apns_env,
        app_version=body.app_version,
    )
    return DeviceOut(device_id=dev.id, device_secret=secret)


@router.delete("/{device_id}", status_code=status.HTTP_204_NO_CONTENT)
async def unregister(device_id: uuid.UUID, me: EmployeeIdDep, session: SessionDep) -> Response:
    dev = await session.get(Device, device_id)
    if dev is None or dev.employee_id != me:
        raise ApiError(404, "DEVICE_NOT_FOUND", "Device not found")
    await remove_device(session, device_id)
    return Response(status_code=status.HTTP_204_NO_CONTENT)
