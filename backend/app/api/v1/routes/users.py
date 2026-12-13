from fastapi import APIRouter, Depends, Query, status
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.dependencies import require_roles
from app.core.errors import api_exception
from app.db.session import get_db
from app.models.user import User, UserRole
from app.schemas.users import UserCreate, UserPage, UserResponse, UserUpdate
from app.services.user_accounts import create_user, update_user


router = APIRouter(
    prefix="/users",
    tags=["users"],
    dependencies=[Depends(require_roles(UserRole.ADMIN))],
)


@router.post(
    "",
    response_model=UserResponse,
    status_code=status.HTTP_201_CREATED,
    summary="Create a staff account",
)
def create_user_endpoint(
    request: UserCreate,
    session: Session = Depends(get_db),
) -> User:
    return create_user(session, request)


@router.get("", response_model=UserPage, summary="List staff accounts")
def list_users(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    session: Session = Depends(get_db),
) -> UserPage:
    total = session.scalar(select(func.count()).select_from(User)) or 0
    users = session.scalars(
        select(User)
        .order_by(User.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()
    return UserPage(
        items=users,
        page=page,
        page_size=page_size,
        total=total,
    )


@router.get(
    "/{user_id}",
    response_model=UserResponse,
    summary="Get a staff account",
)
def get_user(
    user_id: int,
    session: Session = Depends(get_db),
) -> User:
    user = session.get(User, user_id)
    if user is None:
        raise api_exception(
            status.HTTP_404_NOT_FOUND,
            "USER_NOT_FOUND",
            "The requested user was not found.",
        )
    return user


@router.patch(
    "/{user_id}",
    response_model=UserResponse,
    summary="Update a staff account",
)
def update_user_endpoint(
    user_id: int,
    request: UserUpdate,
    session: Session = Depends(get_db),
) -> User:
    return update_user(session, user_id, request)
