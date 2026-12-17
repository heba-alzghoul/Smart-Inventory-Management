from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.core.dependencies import get_active_user
from app.db.session import get_db
from app.schemas.dashboard import DashboardResponse
from app.services.dashboard import get_dashboard


router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get(
    "/summary",
    response_model=DashboardResponse,
    summary="Get inventory summary and paginated low-stock products",
    dependencies=[Depends(get_active_user)],
)
def get_dashboard_summary(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=50, ge=1, le=100),
    search: str | None = Query(default=None, max_length=200),
    session: Session = Depends(get_db),
) -> DashboardResponse:
    return get_dashboard(
        session,
        page=page,
        page_size=page_size,
        search=search,
    )
