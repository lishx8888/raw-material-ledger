from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import delete, exists, or_, select, update
from sqlalchemy.exc import IntegrityError

from app.dependencies import DBSession, MasterDataUser, ViewUser
from app.models.enums import MaterialCategory, MaterialType, PackagingKind
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import (
    BusinessEditLog,
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReplayRun,
    ReturnOrder,
    SampleRecord,
)
from app.services.material_groups import group_materials_for
from app.schemas.material import (
    MaterialCreate,
    MaterialDeleteResponse,
    MaterialResponse,
    MaterialUpdate,
)


router = APIRouter(prefix="/api/materials", tags=["原料资料"])


@router.get("", response_model=list[MaterialResponse])
def list_materials(
    _current_user: ViewUser,
    db: DBSession,
    keyword: str | None = None,
    material_category: MaterialCategory | None = None,
    is_active: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[Material]:
    statement = select(Material)
    if keyword and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        lot_match = exists(
            select(InventoryLot.id).where(
                InventoryLot.material_id == Material.id,
                or_(
                    InventoryLot.lot_number.ilike(pattern),
                    InventoryLot.supplier.ilike(pattern),
                ),
            )
        )
        statement = statement.where(
            or_(
                Material.code.ilike(pattern),
                Material.name.ilike(pattern),
                Material.supplier.ilike(pattern),
                lot_match,
            )
        )
    if material_category is not None:
        statement = statement.where(Material.material_category == material_category)
    if is_active is not None:
        statement = statement.where(Material.is_active == is_active)
    return list(
        db.scalars(
            statement.order_by(Material.id).offset(offset).limit(limit)
        ).all()
    )


@router.post("", response_model=MaterialResponse, status_code=status.HTTP_201_CREATED)
def create_material(
    payload: MaterialCreate, _admin: MasterDataUser, db: DBSession
) -> Material:
    data = payload.model_dump()
    if data["material_category"] == MaterialCategory.PACKAGING:
        data["unit"] = "pc"
        if data.get("packaging_kind") is None:
            data["packaging_kind"] = PackagingKind.OUTER
    else:
        data["packaging_kind"] = None
    material = Material(**data, material_type=MaterialType.FULL_PACKAGE)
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


@router.delete("/{material_id}", response_model=MaterialDeleteResponse)
def remove_material(
    material_id: int,
    _admin: MasterDataUser,
    db: DBSession,
) -> MaterialDeleteResponse:
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原料不存在")
    active_lot = db.scalar(
        select(InventoryLot.id)
        .where(
            InventoryLot.material_id == material.id,
            InventoryLot.inbound_order_id.is_not(None),
        )
        .limit(1)
    )
    if active_lot is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该原料仍有入库批次，不能删除；如不再使用请改为停用",
        )
    references = (
        ("领用单", IssueOrder),
        ("退料单", ReturnOrder),
        ("更正记录", BusinessEditLog),
    )
    for label, model in references:
        exists_row = db.scalar(
            select(model.id).where(model.material_id == material.id).limit(1)
        )
        if exists_row is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"该原料存在{label}记录，不能删除；如不再使用请改为停用",
            )
    try:
        # 入库单已删除后遗留的孤立批次、空包装、待补录取样及历史残留流水随原料一并清理。
        transaction_ids = list(
            db.scalars(
                select(InventoryTransaction.id).where(
                    InventoryTransaction.material_id == material.id
                )
            ).all()
        )
        if transaction_ids:
            db.execute(
                delete(InventoryTransactionPackage).where(
                    InventoryTransactionPackage.transaction_id.in_(transaction_ids)
                )
            )
            db.execute(
                delete(InventoryTransaction).where(
                    InventoryTransaction.id.in_(transaction_ids)
                )
            )
            db.flush()
        orphan_lot_ids = list(
            db.scalars(
                select(InventoryLot.id).where(InventoryLot.material_id == material.id)
            ).all()
        )
        if orphan_lot_ids:
            sample_ids = list(
                db.scalars(
                    select(SampleRecord.id).where(
                        SampleRecord.lot_id.in_(orphan_lot_ids)
                    )
                ).all()
            )
            if sample_ids:
                db.execute(delete(SampleRecord).where(SampleRecord.id.in_(sample_ids)))
            db.execute(
                delete(InventoryPackage).where(
                    InventoryPackage.lot_id.in_(orphan_lot_ids)
                )
            )
            db.execute(delete(InventoryLot).where(InventoryLot.id.in_(orphan_lot_ids)))
            db.flush()
        # 清理重放记录：若仍被同名原料的历史流水引用，则转挂到同名存活原料，避免破坏审计链。
        run_ids = list(
            db.scalars(
                select(ReplayRun.id).where(ReplayRun.material_id == material.id)
            ).all()
        )
        if run_ids:
            referenced = db.scalar(
                select(InventoryTransaction.id)
                .where(InventoryTransaction.replay_run_id.in_(run_ids))
                .limit(1)
            ) is not None or db.scalar(
                select(BusinessEditLog.id)
                .where(BusinessEditLog.replay_run_id.in_(run_ids))
                .limit(1)
            ) is not None
            if referenced:
                survivors = [
                    item.id
                    for item in group_materials_for(db, material)
                    if item.id != material.id
                ]
                if not survivors:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="该原料的重放记录仍被其他流水引用，不能删除",
                    )
                db.execute(
                    update(ReplayRun)
                    .where(ReplayRun.id.in_(run_ids))
                    .values(material_id=survivors[0])
                )
            else:
                db.execute(delete(ReplayRun).where(ReplayRun.id.in_(run_ids)))
            db.flush()
        db.delete(material)
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="该原料仍有关联业务记录，不能删除；如不再使用请改为停用",
        ) from None
    except HTTPException:
        db.rollback()
        raise
    return MaterialDeleteResponse(message="原料已删除")


@router.patch("/{material_id}", response_model=MaterialResponse)
def update_material(
    material_id: int,
    payload: MaterialUpdate,
    _admin: MasterDataUser,
    db: DBSession,
) -> Material:
    material = db.get(Material, material_id)
    if material is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="原料不存在")
    changes = payload.model_dump(exclude_unset=True)
    has_lots = db.scalar(
        select(InventoryLot.id).where(InventoryLot.material_id == material.id).limit(1)
    )
    changing_category = (
        "material_category" in changes
        and changes["material_category"] != material.material_category
    )
    target_category = changes.get("material_category", material.material_category)
    if target_category == MaterialCategory.PACKAGING:
        changes["unit"] = "pc"
        if changes.get("packaging_kind") is None:
            if (
                "packaging_kind" in changes
                or changing_category
                or material.packaging_kind is None
            ):
                changes["packaging_kind"] = (
                    material.packaging_kind
                    if not changing_category and material.packaging_kind is not None
                    else PackagingKind.OUTER
                )
    elif (
        material.material_category == MaterialCategory.PACKAGING
        and "unit" not in changes
        and material.unit == "pc"
    ):
        changes["unit"] = "kg"
    if target_category == MaterialCategory.RAW:
        changes["packaging_kind"] = None
    changing_unit = "unit" in changes and changes["unit"] != material.unit
    if changing_unit and has_lots is not None and not changing_category:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="已有批次的原料不能修改单位",
        )
    changing_name = "name" in changes and changes["name"] != material.name
    if changing_name:
        has_orders = db.scalar(
            select(IssueOrder.id).where(IssueOrder.material_id == material.id).limit(1)
        ) or db.scalar(
            select(ReturnOrder.id).where(ReturnOrder.material_id == material.id).limit(1)
        )
        if has_lots is not None or has_orders is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="已有批次或领退料记录的原料不能修改名称",
            )
    for field, value in changes.items():
        setattr(material, field, value)
    try:
        if changing_category and has_lots is not None:
            from uuid import uuid4

            from app.services.replay import replay_material

            db.flush()
            replay_material(
                db,
                material.id,
                f"MATERIAL-CATEGORY-{material.id}-{uuid4().hex}",
            )
        db.commit()
    except HTTPException:
        db.rollback()
        raise
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="原料编码已存在"
        ) from None
    db.refresh(material)
    return material
