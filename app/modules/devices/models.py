import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Device(Base):
    """A phone that can receive call pushes.

    `secret_hash` is the SHA-256 of a random device secret given to the native call
    plugin once at registration. The plugin uses it only for call actions (state,
    accept, decline) while the app UI may not be running, e.g. answering on a locked phone.
    """

    __tablename__ = "devices"
    __table_args__ = (
        CheckConstraint("platform IN ('ios','android')", name="platform_valid"),
        CheckConstraint(
            "apns_env IS NULL OR apns_env IN ('sandbox','production')", name="apns_env_valid"
        ),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    employee_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), index=True
    )
    platform: Mapped[str] = mapped_column(String(10))
    push_token: Mapped[str] = mapped_column(Text, unique=True)  # VoIP token (iOS) / FCM token
    apns_env: Mapped[str | None] = mapped_column(String(10))
    app_version: Mapped[str | None] = mapped_column(String(40))
    secret_hash: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )
