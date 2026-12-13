from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import api_exception
from app.core.security import hash_password
from app.models.user import User, UserRole
from app.schemas.users import UserCreate, UserUpdate
from starlette import status


def _is_unique_violation(error: IntegrityError) -> bool:
    sqlstate = getattr(error.orig, "sqlstate", None) or getattr(
        error.orig,
        "pgcode",
        None,
    )
    return sqlstate == "23505"


def _ensure_unique(
    session: Session,
    username: str,
    email: str,
    *,
    exclude_user_id: int | None = None,
) -> None:
    query = select(User.id).where(
        or_(
            func.lower(User.username) == username.lower(),
            func.lower(User.email) == email.lower(),
        )
    )
    if exclude_user_id is not None:
        query = query.where(User.id != exclude_user_id)
    if session.scalar(query.limit(1)) is not None:
        raise api_exception(
            status.HTTP_409_CONFLICT,
            "USERNAME_OR_EMAIL_IN_USE",
            "A user with that username or email already exists.",
        )


def _raise_unique_conflict() -> None:
    raise api_exception(
        status.HTTP_409_CONFLICT,
        "USERNAME_OR_EMAIL_IN_USE",
        "A user with that username or email already exists.",
    )


def create_user(session: Session, request: UserCreate) -> User:
    email = str(request.email).lower()
    _ensure_unique(session, request.username, email)
    user = User(
        full_name=request.full_name,
        username=request.username,
        email=email,
        hashed_password=hash_password(request.password),
        role=request.role,
    )
    session.add(user)
    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if _is_unique_violation(error):
            _raise_unique_conflict()
        raise
    session.refresh(user)
    return user


def update_user(
    session: Session,
    user_id: int,
    request: UserUpdate,
) -> User:
    changes = request.model_dump(exclude_unset=True)
    active_admins: list[User] = []
    if "role" in changes or "is_active" in changes:
        active_admins = list(
            session.scalars(
                select(User)
                .where(User.role == UserRole.ADMIN, User.is_active.is_(True))
                .order_by(User.id)
                .with_for_update()
            )
        )

    user = session.scalar(
        select(User).where(User.id == user_id).with_for_update()
    )
    if user is None:
        raise api_exception(
            status.HTTP_404_NOT_FOUND,
            "USER_NOT_FOUND",
            "The requested user was not found.",
        )

    new_username = changes.get("username", user.username)
    new_email = str(changes.get("email", user.email)).lower()
    if "username" in changes or "email" in changes:
        _ensure_unique(
            session,
            new_username,
            new_email,
            exclude_user_id=user.id,
        )

    new_role = changes.get("role", user.role)
    new_active = changes.get("is_active", user.is_active)
    if (
        user.role == UserRole.ADMIN
        and user.is_active
        and (new_role != UserRole.ADMIN or not new_active)
        and len(active_admins) <= 1
    ):
        raise api_exception(
            status.HTTP_409_CONFLICT,
            "FINAL_ADMIN_REQUIRED",
            "The final active Admin cannot be deactivated or demoted.",
        )

    for field, value in changes.items():
        if field == "email":
            value = str(value).lower()
        setattr(user, field, value)

    try:
        session.commit()
    except IntegrityError as error:
        session.rollback()
        if _is_unique_violation(error):
            _raise_unique_conflict()
        raise
    session.refresh(user)
    return user
