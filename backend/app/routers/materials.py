from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError

from app.dependencies import AdminUser, CurrentUser, DBSession
from app.models.inventory import InventoryLot, Material
from app.schemas.material import MaterialCreate, MaterialResponse, MaterialUpdate


router = APIRouter(prefix="/api/materials", tags=["原料资料"])


@router.get("", response_model=list[MaterialResponse])
def list_materials(
    _current_user: CurrentUser,
    db: DBSession,
    keyword: str | None = None,
    is_active: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[Material]:
    statement = select(Material)
    if keyword and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(
            or_(
                Material.code.ilike(pattern),
                Material.name.ilike(pattern),
                Material.specification.ilike(pattern),
                Material.supplier.ilike(pattern),
            )
        )
    if is_active is not None:
        statement = statement.where(Material.is_active == is_active)
    return list(
        db.scalars(
            statement.order_by(Material.id).offset(offset).limit(limit)
        ).all()
    )


@router.post("", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
def create_material(
    payload: MaterialCreate, _admin: AdminUser, db: DBSession
) -> Material:
    material = Material(**payload.model_dump())
    db.add(material)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="原料编码已存在"
        ) from None
    db.refresh(material)
    return material


@router.patch("/{material_id}", response_model=MaterialResponse)
def update_material(
    material_id: int,
    payload: MaterialUpdate,
    _admin: AdminUser,
    db: DBSession,
) -> Material:
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原料不存在")
    changes = payload.model_dump(exclude_unset=True)
    changing_type = (
        "material_type" in changes
        and changes["material_type"] != material.material_type
    )
    changing_unit = "unit" in changes and changes["unit"] != material.unit
    if changing_type or changing_unit:
        has_lots = db.scalar(
            select(InventoryLot.id).where(InventoryLot.material_id == material.id).limit(1)
        )
        if has_lots is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="已有批次的原料不能修改类型或单位",
            )
    for field, value in changes.items():
        setattr(material, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="原料编码已存在"
        ) from None
    db.refresh(material)
    return material
