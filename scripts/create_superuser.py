"""
Create, deactivate or reset an admin superuser. Passwords are prompted for.

    python -m scripts.create_superuser --email a@b.co --name "Ada Obi"
    python -m scripts.create_superuser --email a@b.co --reset-password
    python -m scripts.create_superuser --email a@b.co --deactivate [--force]
"""

import argparse
import asyncio
import getpass
import sys

from pydantic import EmailStr, TypeAdapter, ValidationError
from sqlmodel.ext.asyncio.session import AsyncSession

from src.admin.auth_service import AdminAuthService
from src.auth.redis import RedisService
from src.auth.schemas import NewPassword
from src.config import settings
from src.db import models  # noqa: F401  (registers every table)
from src.db.database import create_engine
from src.exceptions import ARCIPError
from src.providers.redis_client import create_redis


def prompt_new_password() -> str:
    password = getpass.getpass("Password: ")
    if password != getpass.getpass("Confirm password: "):
        sys.exit("Passwords do not match")
    try:
        return TypeAdapter(NewPassword).validate_python(password)
    except ValidationError as exc:
        sys.exit(exc.errors()[0]["msg"])


async def run(args: argparse.Namespace, password: str) -> None:
    engine = create_engine(settings.DATABASE_URL)
    redis_client = create_redis(settings.REDIS_URL)
    service, redis = AdminAuthService(), RedisService(redis_client)
    try:
        async with AsyncSession(engine, expire_on_commit=False) as session:
            if args.deactivate:
                await service.deactivate(args.email, session, redis, args.force)
                print(f"Deactivated {args.email}")
            elif args.reset_password:
                await service.reset_password(args.email, password, session, redis)
                print(f"Password reset for {args.email}; their sessions were ended")
            else:
                await service.create_superuser(args.email, args.name, password, session)
                print(f"Created superuser {args.email}")
    except ARCIPError as exc:
        sys.exit(exc.message)
    finally:
        await redis_client.aclose()
        await engine.dispose()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--email", required=True)
    parser.add_argument("--name")
    action = parser.add_mutually_exclusive_group()
    action.add_argument("--deactivate", action="store_true")
    action.add_argument("--reset-password", action="store_true")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()

    password = ""
    if not args.deactivate:
        if not args.reset_password:
            if not args.name:
                parser.error("--name is required")
            try:
                TypeAdapter(EmailStr).validate_python(args.email)
            except ValidationError:
                parser.error("--email is not a valid address")
        password = prompt_new_password()
    asyncio.run(run(args, password))


if __name__ == "__main__":
    main()
