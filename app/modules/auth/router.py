from fastapi import APIRouter

from app.core.deps import EmployeeIdDep, RedisDep, SessionDep
from app.core.security import create_access_token, verify_password
from app.modules.auth.schemas import LoginIn, TokenOut, WsTicketOut
from app.modules.auth.service import issue_ws_ticket
from app.modules.employees.service import get_by_email
from app.shared.errors import ApiError

router = APIRouter(prefix="/api/v1/auth", tags=["auth"])


@router.post("/login", response_model=TokenOut)
async def login(body: LoginIn, session: SessionDep) -> TokenOut:
    # PoC: access token only. Refresh rotation, lockout and rate limits come in Phase 1.
    emp = await get_by_email(session, body.email)
    ok = verify_password(emp.password_hash if emp else None, body.password)
    if emp is None or not ok or not emp.is_active:
        raise ApiError(401, "AUTH_INVALID_CREDENTIALS", "Invalid email or password")
    token, ttl = create_access_token(emp.id)
    return TokenOut(access_token=token, expires_in=ttl)


@router.post("/ws-ticket", response_model=WsTicketOut)
async def ws_ticket(me: EmployeeIdDep, redis: RedisDep) -> WsTicketOut:
    ticket, ttl = await issue_ws_ticket(redis, me)
    return WsTicketOut(ticket=ticket, expires_in=ttl)
