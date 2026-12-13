from getpass import getpass

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select

from app.db.session import SessionLocal, get_engine
from app.models.user import User, UserRole
from app.schemas.users import UserCreate
from app.services.user_accounts import create_user


def main() -> None:
    with SessionLocal(bind=get_engine()) as session:
        existing_admin = session.scalar(
            select(User.id).where(User.role == UserRole.ADMIN)
        )
        if existing_admin is not None:
            raise SystemExit("An Admin account already exists; bootstrap cancelled.")

        full_name = input("Full name: ").strip()
        username = input("Username: ").strip()
        email = input("Email: ").strip()
        password = getpass("Password (minimum 12 characters): ")
        confirmation = getpass("Confirm password: ")
        if password != confirmation:
            raise SystemExit("Passwords did not match; no account was created.")

        try:
            request = UserCreate(
                full_name=full_name,
                username=username,
                email=email,
                password=password,
                role=UserRole.ADMIN,
            )
        except ValidationError:
            raise SystemExit("Invalid account details; no account was created.") from None

        try:
            create_user(session, request)
        except HTTPException:
            raise SystemExit(
                "Could not create the Admin account; check for duplicate account details."
            ) from None

    print("Admin account created.")


if __name__ == "__main__":
    main()
