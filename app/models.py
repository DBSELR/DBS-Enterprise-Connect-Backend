"""Imports every module's models so Base.metadata is complete (Alembic, tests)."""

from app.modules.calls.models import Call
from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.devices.models import Device
from app.modules.employees.models import Employee
from app.modules.messages.models import Message
from app.outbox.models import OutboxEvent

__all__ = [
    "Call",
    "Conversation",
    "ConversationMember",
    "Device",
    "Employee",
    "Message",
    "OutboxEvent",
]
