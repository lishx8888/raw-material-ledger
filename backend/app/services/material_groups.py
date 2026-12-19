from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models.inventory import Material


def material_name_key(name: str) -> str:
    """原料名称归集键：忽略首尾空白与英文大小写，中文名称按原文归集。"""
    return name.strip().lower()


def group_materials_for(db: Session, material: Material) -> list[Material]:
    """返回与给定原料名称相同的全部原料资料，按 id 升序。"""
    return list(
        db.scalars(
            select(Material)
            .where(func.lower(func.trim(Material.name)) == material_name_key(material.name))
            .order_by(Material.id)
        ).all()
    )


def group_material_ids(db: Session, material_id: int) -> list[int]:
    """返回与指定原料同名的全部原料 id；原料不存在时返回空列表。"""
    material = db.get(Material, material_id)
    if material is None:
        return []
    return [item.id for item in group_materials_for(db, material)]
