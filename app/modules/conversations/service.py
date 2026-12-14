import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.conversations.models import Conversation, ConversationMember
from app.modules.employees.models import Employee
from app.shared.errors import ApiError


def direct_key(a: uuid.UUID, b: uuid.UUID) -> str:
    x, y = sorted((str(a), str(b)))
    return f"{x}:{y}"


async def get_or_create_direct(
    session: AsyncSession, me: uuid.UUID, other: uuid.UUID
) -> Conversation:
    if me == other:
        raise ApiError(422, "VALIDATION_ERROR", "Cannot start a direct conversation with yourself")
    peer = await session.get(Employee, other)
    if peer is None or not peer.is_active:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", "Employee not found")
    key = direct_key(me, other)
    # Insert-or-nothing keeps concurrent "open DM" requests from creating two conversations.
    await session.execute(
        insert(Conversation)
        .values(id=uuid.uuid4(), kind="direct", direct_key=key)
        .on_conflict_do_nothing(index_elements=["direct_key"])
    )
    conv = (
        await session.execute(select(Conversation).where(Conversation.direct_key == key))
    ).scalar_one()
    await session.execute(
        insert(ConversationMember)
        .values([{"conversation_id": conv.id, "employee_id": e} for e in (me, other)])
        .on_conflict_do_nothing()
    )
    await session.commit()
    return conv


async def member_ids(session: AsyncSession, conversation_id: uuid.UUID) -> list[uuid.UUID]:
    rows = await session.execute(
        select(ConversationMember.employee_id).where(
            ConversationMember.conversation_id == conversation_id
        )
    )
    return list(rows.scalars())


async def require_member(
    session: AsyncSession, conversation_id: uuid.UUID, employee_id: uuid.UUID
) -> None:
    found = await session.get(ConversationMember, (conversation_id, employee_id))
    if found is None:
        # 404 rather than 403 so non-members cannot probe which conversations exist.
        raise ApiError(404, "CONVERSATION_NOT_FOUND", "Conversation not found")
