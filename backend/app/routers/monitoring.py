from fastapi import APIRouter

from app.dependencies import CurrentUser, DBSession
from app.schemas.operations import DashboardResponse, ExpiryLotResponse
from app.services.expiry import get_dashboard, list_expiry


router = APIRouter(prefix="/api", tags=["首页与有效期"])


@router.get("/expiry", response_model=list[ExpiryLotResponse])
def get_expiry(_current_user: CurrentUser, db: DBSession) -> list[ExpiryLotResponse]:
    return list_expiry(db)


@router.get("/dashboard", response_model=DashboardResponse)
def dashboard(_current_user: CurrentUser, db: DBSession) -> DashboardResponse:
    return get_dashboard(db)
