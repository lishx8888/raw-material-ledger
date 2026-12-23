from fastapi import APIRouter

from app.dependencies import ConfigManageUser, DBSession, ViewUser
from app.schemas.config import ConfigResponse, ConfigValueUpdate
from app.services.configs import list_configs, update_config


router = APIRouter(prefix="/api/configs", tags=["系统配置"])


@router.get("", response_model=list[ConfigResponse])
def get_configs(_current_user: ViewUser, db: DBSession) -> list[ConfigResponse]:
    return list_configs(db)


@router.patch("/{key}", response_model=ConfigResponse)
def patch_config(
    key: str, payload: ConfigValueUpdate, operator: ConfigManageUser, db: DBSession
) -> ConfigResponse:
    return update_config(db, key, payload.value, operator)
