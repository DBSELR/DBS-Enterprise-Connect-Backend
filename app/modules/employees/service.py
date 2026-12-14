from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password
from app.modules.employees.models import Employee


def normalize_email(email: str) -> str:
    return email.strip().lower()


async def get_by_email(session: AsyncSession, email: str) -> Employee | None:
    result = await session.execute(select(Employee).where(Employee.email == normalize_email(email)))
    return result.scalar_one_or_none()


async def create_employee(
    session: AsyncSession, *, email: str, display_name: str, password: str
) -> Employee:
    emp = Employee(
        email=normalize_email(email),
        display_name=display_name.strip(),
        password_hash=hash_password(password),
    )
    session.add(emp)
    await session.flush()
    return emp
