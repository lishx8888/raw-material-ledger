import logging
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI
from sqlalchemy.exc import SQLAlchemyError

from app.bootstrap import bootstrap_admin
from app.config import get_settings
from app.database import SessionLocal
from app.routers import (
    auth,
    bulk_imports,
    configs,
    employees,
    health,
    inbounds,
    initial_stocks,
    issues,
    ledger,
    lots,
    materials,
    monitoring,
    returns,
    stocks,
    suppliers,
    users,
)


logger = logging.getLogger(__name__)
settings = get_settings()


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    try:
        with SessionLocal() as db:
            bootstrap_admin(db)
    except SQLAlchemyError:
        logger.error("管理员引导失败，请确认数据库可用且已执行 Alembic 迁移", exc_info=True)
    yield


app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    lifespan=lifespan,
)
app.include_router(health.router)
app.include_router(auth.router)
app.include_router(bulk_imports.router)
app.include_router(users.router)
app.include_router(materials.router)
app.include_router(inbounds.router)
app.include_router(lots.router)
app.include_router(issues.router)
app.include_router(returns.router)
app.include_router(stocks.router)
app.include_router(ledger.router)
app.include_router(configs.router)
app.include_router(monitoring.router)
app.include_router(initial_stocks.router)
app.include_router(suppliers.router)
app.include_router(employees.router)
app.include_router(employees.defaults_router)
