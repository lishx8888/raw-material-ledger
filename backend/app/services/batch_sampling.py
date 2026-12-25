from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.inventory import InventoryLot, Material
from app.models.transaction import InboundOrder, SampleRecord
from app.models.user import User
from app.schemas.batch_sampling import BatchSampleCreate
from app.schemas.inventory import SampleCreate
from app.services.bulk_imports import _validation_error_text
from app.services.inbounds import sample_inbound


def batch_sample_inbounds(
    db: Session,
    payload: BatchSampleCreate,
    recorder: User,
) -> dict[str, Any]:
    seen_inbounds: set[int] = set()
    seen_requests: set[str] = set()
    for index, item in enumerate(payload.items, start=1):
        if item.inbound_id in seen_inbounds:
            raise ValueError(f"第 {index} 行：同一入库单不能重复提交")
        if item.request_id in seen_requests:
            raise ValueError(f"第 {index} 行：取样请求标识不能重复")
        seen_inbounds.add(item.inbound_id)
        seen_requests.add(item.request_id)
    labels: dict[int, tuple[str, str, str]] = {}
    inbound_ids = [item.inbound_id for item in payload.items]
    rows = db.execute(
        select(
            InboundOrder.id,
            InboundOrder.order_no,
            InventoryLot.lot_number,
            Material.name,
        )
        .join(InventoryLot, InventoryLot.inbound_order_id == InboundOrder.id)
        .join(Material, Material.id == InventoryLot.material_id)
        .where(InboundOrder.id.in_(inbound_ids))
    ).all()
    for row in rows:
        labels[int(row[0])] = (str(row[1]), str(row[2]), str(row[3]))
    results: list[dict[str, Any]] = []
    try:
        for index, item in enumerate(payload.items, start=1):
            order_no, lot_number, material_name = labels.get(
                item.inbound_id, (f"入库单#{item.inbound_id}", "—", "—")
            )
            existing_sample = db.scalar(
                select(SampleRecord.id).where(
                    SampleRecord.request_id == item.request_id
                )
            )
            try:
                payload_item = SampleCreate(
                    request_id=item.request_id,
                    package_id=item.package_id,
                    sample_weight=item.sample_weight,
                    sampled_at=item.sampled_at,
                    remark=payload.remark,
                    operator_employee_id=payload.operator_employee_id,
                    operator_name=payload.operator_name,
                )
                created = sample_inbound(
                    db,
                    item.inbound_id,
                    payload_item,
                    recorder,
                    commit=False,
                )
            except HTTPException as exc:
                db.rollback()
                detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                raise ValueError(
                    f"第 {index} 行（{order_no} / {material_name} / 批号 {lot_number}）：{detail}（本批次已全部回滚，未取样）"
                ) from None
            except ValidationError as exc:
                db.rollback()
                raise ValueError(
                    f"第 {index} 行（{order_no} / {material_name} / 批号 {lot_number}）：{_validation_error_text(exc)}（本批次已全部回滚，未取样）"
                ) from None
            results.append(
                {
                    "inbound_id": item.inbound_id,
                    "inbound_order_no": created.order_no,
                    "lot_number": created.lot_number,
                    "material_name": created.material.name,
                    "existing": existing_sample is not None,
                }
            )
        db.commit()
    except ValueError:
        raise
    except Exception:
        db.rollback()
        raise
    return {"total_rows": len(results), "rows": results}
