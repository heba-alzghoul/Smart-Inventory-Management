from collections.abc import Callable

from fastapi import Depends, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.orm import Session

from app.core.errors import api_exception
from app.core.security import decode_access_token
from app.db.session import get_db
from app.models.user import User, UserRole


_bearer_scheme = HTTPBearer(auto_error=False)


def _unauthorized():
    return api_exception(
        status.HTTP_401_UNAUTHORIZED,
        "UNAUTHORIZED",
        "Authentication is required or the token is invalid.",
        headers={"WWW-Authenticate": "Bearer"},
    )


def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(_bearer_scheme),
    session: Session = Depends(get_db),
) -> User:
    if credentials is None:
        raise _unauthorized()

    payload = decode_access_token(credentials.credentials)
    if payload is None:
        raise _unauthorized()

    user_id = int(payload["sub"])
    user = session.get(User, user_id)
    if user is None or user.role.value != payload["role"]:
        raise _unauthorized()
    return user


def get_active_user(
    current_user: User = Depends(get_current_user),
) -> User:
    if not current_user.is_active:
        raise _unauthorized()
    return current_user


def require_roles(*roles: UserRole) -> Callable[..., User]:
    def role_dependency(
        current_user: User = Depends(get_active_user),
    ) -> User:
        if current_user.role not in roles:
            raise api_exception(
                status.HTTP_403_FORBIDDEN,
                "FORBIDDEN",
                "You do not have permission to perform this operation.",
            )
        return current_user

    return role_dependency
