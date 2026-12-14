import uuid

from pydantic import BaseModel


class DirectConversationIn(BaseModel):
    employee_id: uuid.UUID


class ConversationOut(BaseModel):
    id: uuid.UUID
    kind: str
    last_seq: int
    member_ids: list[uuid.UUID]
