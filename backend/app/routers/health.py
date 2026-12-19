from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError

from app.dependencies import DBSession
from app.schemas.health import HealthResponse


router = APIRouter(prefix="/api", tags=["健康检查"])


@router.get("/health", response_model=HealthResponse)
def health_check(db: DBSession) -> HealthResponse:
    try:
        db.execute(select(1))
    except SQLAlchemyError:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="数据库不可用",
        ) from None
    return HealthResponse(status="ok", database="ok")
