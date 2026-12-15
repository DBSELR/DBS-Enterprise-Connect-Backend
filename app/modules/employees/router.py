import uuid

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.core.deps import EmployeeIdDep, SessionDep
from app.modules.employees.service import get_by_email
from app.shared.errors import ApiError

router = APIRouter(prefix="/api/v1/employees", tags=["employees"])


class EmployeeBrief(BaseModel):
    id: uuid.UUID
    display_name: str


@router.get("/lookup", response_model=EmployeeBrief)
async def lookup(
    _: EmployeeIdDep, session: SessionDep, email: str = Query(min_length=3, max_length=320)
) -> EmployeeBrief:
    """Exact-email lookup for the Phase 0 test app. The directory search comes in Phase 1."""
    emp = await get_by_email(session, email)
    if emp is None or not emp.is_active:
        raise ApiError(404, "EMPLOYEE_NOT_FOUND", "Employee not found")
    return EmployeeBrief(id=emp.id, display_name=emp.display_name)
