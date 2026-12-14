"""Admin command line. Until the admin console exists (Phase 8), employees are created here.

    python -m app.cli create-employee --email a@example.com --name "Asha"
The password is read from the EC_NEW_PASSWORD variable or prompted for; never passed as an argument.
"""

import argparse
import asyncio
import getpass
import os
import sys

from app.core.config import get_settings
from app.core.db import make_engine, make_sessionmaker
from app.modules.employees.service import create_employee, get_by_email


async def _create(email: str, name: str, password: str) -> None:
    engine = make_engine(str(get_settings().database_url))
    try:
        async with make_sessionmaker(engine)() as session:
            if await get_by_email(session, email):
                sys.exit(f"employee {email} already exists")
            emp = await create_employee(session, email=email, display_name=name, password=password)
            await session.commit()
            print(emp.id)
    finally:
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(prog="app.cli")
    sub = parser.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("create-employee")
    c.add_argument("--email", required=True)
    c.add_argument("--name", required=True)
    args = parser.parse_args()
    password = os.environ.get("EC_NEW_PASSWORD") or getpass.getpass("Password: ")
    if len(password) < 12:
        sys.exit("password must be at least 12 characters")
    asyncio.run(_create(args.email, args.name, password))


if __name__ == "__main__":
    main()
