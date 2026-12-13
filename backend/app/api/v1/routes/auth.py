from fastapi import APIRouter, Depends, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user
from app.core.errors import api_exception
from app.core.security import (
    create_access_token,
    dummy_password_hash,
    verify_password,
)
from app.db.session import get_db
from app.models.user import User
from app.schemas.auth import AccessTokenResponse, LoginRequest
from app.schemas.users import UserResponse


router = APIRouter(prefix="/auth", tags=["authentication"])


@router.post(
    "/login",
    response_model=AccessTokenResponse,
    summary="Authenticate with username or email",
)
def login(
    request: LoginRequest,
    session: Session = Depends(get_db),
) -> AccessTokenResponse:
    user = session.scalar(
        select(User).where(
            or_(
                func.lower(User.username) == request.username,
                func.lower(User.email) == request.username,
            )
        )
    )
    password_hash = user.hashed_password if user is not None else dummy_password_hash()
    valid_password = verify_password(request.password, password_hash)
    if user is None or not user.is_active or not valid_password:
        raise api_exception(
            status.HTTP_401_UNAUTHORIZED,
            "AUTHENTICATION_FAILED",
            "Invalid username/email or password.",
            headers={"WWW-Authenticate": "Bearer"},
        )

    token, expires_in = create_access_token(user.id, user.role)
    return AccessTokenResponse(access_token=token, expires_in=expires_in)


@router.get(
    "/me",
    response_model=UserResponse,
    summary="Get the authenticated user's profile",
)
def get_me(
    current_user: User = Depends(get_active_user),
) -> User:
    return current_user
