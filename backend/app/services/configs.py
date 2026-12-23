from dataclasses import dataclass
from decimal import Decimal, InvalidOperation

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.user import SystemConfig, User
from app.schemas.config import ConfigResponse


@dataclass(frozen=True)
class ConfigDefinition:
    default: str
    description: str


ACTION_NAME_KEYS = {
    "inbound_action_name",
    "sample_action_name",
    "issue_action_name",
    "return_action_name",
    "expired_action_name",
}
CONFIG_DEFINITIONS = {
    "inbound_action_name": ConfigDefinition("入库", "入库动作显示名称"),
    "sample_action_name": ConfigDefinition("取样", "取样动作显示名称"),
    "issue_action_name": ConfigDefinition("领料", "领料动作显示名称"),
    "return_action_name": ConfigDefinition("退料", "退料动作显示名称"),
    "expired_action_name": ConfigDefinition("过期", "过期动作显示名称"),
    "sample_weight_kg": ConfigDefinition("0.060", "默认取样数量（重量，kg）"),
    "expiry_warning_days": ConfigDefinition("30", "临期预警天数"),
}


def _validate_config_value(key: str, value: str) -> str:
    value = value.strip()
    if not value:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="配置值不能为空")
    if key in ACTION_NAME_KEYS:
        if len(value) > 100:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="动作显示名不能超过100字"
            )
        return value
    if key == "sample_weight_kg":
        try:
            weight = Decimal(value)
            if not weight.is_finite() or weight <= 0:
                raise InvalidOperation
            quantized = weight.quantize(Decimal("0.001"))
            if quantized != weight:
                raise InvalidOperation
        except InvalidOperation:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="sample_weight_kg 必须大于0且最多三位小数",
            ) from None
        return format(quantized, ".3f")
    if key == "expiry_warning_days":
        if not value.isdigit() or not 0 <= int(value) <= 3650:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="expiry_warning_days 必须是0到3650的整数",
            )
        return str(int(value))
    raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持的配置项")


def get_config_value(db: Session, key: str) -> str:
    definition = CONFIG_DEFINITIONS[key]
    configured = db.scalar(
        select(SystemConfig.value).where(SystemConfig.key == key)
    )
    return configured if configured is not None else definition.default


def list_configs(db: Session) -> list[ConfigResponse]:
    rows = {
        row.key: row
        for row in db.scalars(
            select(SystemConfig).where(SystemConfig.key.in_(CONFIG_DEFINITIONS))
        ).all()
    }
    return [
        ConfigResponse(
            key=key,
            value=rows[key].value if key in rows else definition.default,
            default_value=definition.default,
            description=definition.description,
            is_configured=key in rows,
            updated_at=rows[key].updated_at if key in rows else None,
        )
        for key, definition in CONFIG_DEFINITIONS.items()
    ]


def update_config(
    db: Session, key: str, value: str, operator: User
) -> ConfigResponse:
    if key not in CONFIG_DEFINITIONS:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="不支持的配置项")
    normalized = _validate_config_value(key, value)
    row = db.get(SystemConfig, key)
    if row is None:
        row = SystemConfig(
            key=key,
            value=normalized,
            description=CONFIG_DEFINITIONS[key].description,
            updated_by_id=operator.id,
        )
        db.add(row)
    else:
        row.value = normalized
        row.description = CONFIG_DEFINITIONS[key].description
        row.updated_by_id = operator.id
    db.commit()
    db.refresh(row)
    return ConfigResponse(
        key=key,
        value=row.value,
        default_value=CONFIG_DEFINITIONS[key].default,
        description=row.description or CONFIG_DEFINITIONS[key].description,
        is_configured=True,
        updated_at=row.updated_at,
    )
