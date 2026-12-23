from fastapi import APIRouter, status

from app.dependencies import DBSession, InitialStockUser
from app.schemas.initial_stock import InitialStockCreate
from app.schemas.inventory import InboundDetailResponse
from app.services.initial_stocks import create_initial_stock


router = APIRouter(prefix="/api/initial-stocks", tags=["期初库存"])


@router.post(
    "", response_model=InboundDetailResponse, status_code=status.HTTP_201_CREATED
)
def post_initial_stock(
    payload: InitialStockCreate, operator: InitialStockUser, db: DBSession
) -> InboundDetailResponse:
    return create_initial_stock(db, payload, operator)
