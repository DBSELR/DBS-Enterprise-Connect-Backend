import uuid
from datetime import datetime

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base


class Call(Base):
    """Phase 0 subset of `calls`: one-to-one audio calls (SRS call states)."""

    __tablename__ = "calls"
    __table_args__ = (
        CheckConstraint("state IN ('ringing','active','ended')", name="state_valid"),
        CheckConstraint(
            "end_reason IS NULL OR end_reason IN "
            "('declined','cancelled','no_answer','completed','failed')",
            name="end_reason_valid",
        ),
        Index("ix_calls_ringing_expiry", "expires_at", postgresql_where="state = 'ringing'"),
    )

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    conversation_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("conversations.id", ondelete="CASCADE")
    )
    caller_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    callee_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("employees.id"), index=True)
    state: Mapped[str] = mapped_column(String(10))
    end_reason: Mapped[str | None] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    answered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
