import json

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, selectinload

from app.models.enums import IssueStatus, TransactionType
from app.models.inventory import InventoryLot, InventoryPackage, Material
from app.models.transaction import (
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReturnOrder,
)
from app.models.user import User
from app.schemas.issue import (
    IssueCreate,
    IssuePreviewCreate,
    IssuePreviewResponse,
    IssueResponse,
    ReturnCreate,
)
from app.services.inbounds import (
    MAX_QUANTITY,
    _normalize_received_at,
    _normalize_returned_at,
    document_number,
    request_fingerprint,
)
from app.services.issue_selection import ZERO, build_issue_plan, quantize
from app.services.issue_serializers import serialize_issue, serialize_issue_preview
from app.services.material_groups import group_materials_for
from app.services.operators import resolve_operator
from app.services.units import ensure_integer_quantity, is_packaging


def issue_load_options():
    issue_details = selectinload(IssueOrder.inventory_transactions).selectinload(
        InventoryTransaction.package_details
    )
    return_details = selectinload(IssueOrder.return_orders).selectinload(
        ReturnOrder.inventory_transactions
    )
    return (
        selectinload(IssueOrder.material),
        issue_details.selectinload(InventoryTransactionPackage.package)
        .selectinload(InventoryPackage.lot)
        .joinedload(InventoryLot.material),
        issue_details.selectinload(InventoryTransactionPackage.lot).joinedload(
            InventoryLot.material
        ),
        selectinload(IssueOrder.return_orders).selectinload(ReturnOrder.lot),
        selectinload(IssueOrder.return_orders).selectinload(ReturnOrder.material),
        return_details.selectinload(InventoryTransaction.package_details).selectinload(
            InventoryTransactionPackage.package
        ),
    )


def get_issue(db: Session, issue_id: int) -> IssueResponse:
    order = db.scalar(
        select(IssueOrder)
        .where(IssueOrder.id == issue_id)
        .options(*issue_load_options())
    )
    if order is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="领用单不存在")
    return serialize_issue(order)


def preview_issue(db: Session, payload: IssuePreviewCreate) -> IssuePreviewResponse:
    material = db.get(Material, payload.material_id)
    if material is not None:
        ensure_integer_quantity(material, payload.requested_weight, "领用数量")
    if payload.issued_at is None:
        plan = build_issue_plan(db, payload.material_id, payload.requested_weight)
    else:
        from app.services.replay import historical_issue_plan

        issued_at = _normalize_received_at(payload.issued_at)
        plan = historical_issue_plan(
            db, payload.material_id, payload.requested_weight, issued_at
        )
    return serialize_issue_preview(plan)


def _issue_fingerprint(payload: IssueCreate) -> str:
    return request_fingerprint(payload.model_dump(exclude={"request_id"}))


def _return_fingerprint(issue_id: int, payload: ReturnCreate) -> str:
    data = payload.model_dump(exclude={"request_id"})
    data["issue_id"] = issue_id
    return request_fingerprint(data)


def _find_issue_by_request(db: Session, request_id: str) -> IssueOrder | None:
    return db.scalar(
        select(IssueOrder)
        .where(IssueOrder.request_id == request_id)
        .options(*issue_load_options())
    )


def _handle_issue_integrity_error(
    db: Session, payload: IssueCreate, fingerprint: str
) -> IssueResponse:
    existing = _find_issue_by_request(db, payload.request_id)
    if existing is not None and existing.request_fingerprint == fingerprint:
        return serialize_issue(existing)
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="request_id 已用于其他领用请求或库存流水",
    )


def create_issue(
    db: Session, payload: IssueCreate, operator: User, *, commit: bool = True
) -> IssueResponse:
    fingerprint = _issue_fingerprint(payload)
    adjustments: list[dict] = []
    try:
        existing = _find_issue_by_request(db, payload.request_id)
        if existing is not None:
            if existing.request_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="request_id 已用于其他领用请求",
                )
            return serialize_issue(existing)

        from app.services.replay import lock_material, replay_material

        material = lock_material(db, payload.material_id)
        ensure_integer_quantity(material, payload.requested_weight, "领用数量")
        members = group_materials_for(db, material)
        if not any(item.is_active for item in members):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="停用原料不能领用"
            )
        issued_at = _normalize_received_at(payload.issued_at)
        operator_snapshot = resolve_operator(
            db,
            operator,
            payload.operator_employee_id,
            payload.operator_name,
            issued_at.date(),
        )
        restored_return = None
        if payload.restore_return_id is not None:
            restored_return = db.scalar(
                select(ReturnOrder)
                .where(ReturnOrder.id == payload.restore_return_id)
                .with_for_update()
            )
            if (
                restored_return is None
                or restored_return.issue_order_id is not None
                or not restored_return.pending_reentry
                or not restored_return.issue_snapshot
            ):
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="待补录退料单不存在或已恢复关联",
                )
            if restored_return.material_id not in {item.id for item in members}:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="补录领用的原料名称必须与原退料单一致",
                )
        snapshot = (
            json.loads(restored_return.issue_snapshot) if restored_return else {}
        )
        order = IssueOrder(
            order_no=snapshot.get("order_no") or document_number("ISS"),
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            status=IssueStatus.PENDING,
            material_id=material.id,
            requested_weight=payload.requested_weight,
            actual_weight=ZERO,
            expected_return_weight=ZERO,
            returned_weight=ZERO,
            applicant_id=None if operator_snapshot.explicit else operator.id,
            applicant_name=operator_snapshot.operator_name,
            applicant_employee_id=operator_snapshot.operator_employee_id,
            issuer_id=operator.id,
            issuer_name=operator.full_name,
            issued_at=issued_at,
            remark=payload.remark,
        )
        if restored_return is not None:
            restored_return.issue_order = order
            restored_return.pending_reentry = True
        db.add(order)
        db.flush()
        result = replay_material(db, material.id, payload.request_id)
        if result.issues[order.id].actual_weight > MAX_QUANTITY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="领取总重量超出允许范围"
            )
        adjustments = list(result.sample_adjustments)
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        db.rollback()
        return _handle_issue_integrity_error(db, payload, fingerprint)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    response = get_issue(db, order.id)
    if adjustments:
        from app.schemas.issue import SampleAdjustmentResponse

        response.sample_adjustments = [
            SampleAdjustmentResponse(**item) for item in adjustments
        ]
    return response


def _handle_return_integrity_error(
    db: Session,
    issue_id: int,
    payload: ReturnCreate,
    fingerprint: str,
) -> IssueResponse:
    existing = db.scalar(
        select(ReturnOrder).where(ReturnOrder.request_id == payload.request_id)
    )
    if existing is not None and existing.request_fingerprint == fingerprint:
        return get_issue(db, issue_id)
    returned = db.scalar(
        select(ReturnOrder.id).where(ReturnOrder.issue_order_id == issue_id)
    )
    if returned is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="该领用单已完成退料"
        )
    raise HTTPException(
        status_code=status.HTTP_409_CONFLICT,
        detail="request_id 已用于其他退料请求或库存流水",
    )


def return_issue(
    db: Session,
    issue_id: int,
    payload: ReturnCreate,
    operator: User,
    *,
    commit: bool = True,
) -> IssueResponse:
    fingerprint = _return_fingerprint(issue_id, payload)
    try:
        existing_request = db.scalar(
            select(ReturnOrder).where(ReturnOrder.request_id == payload.request_id)
        )
        if existing_request is not None:
            if existing_request.request_fingerprint != fingerprint:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="request_id 已用于其他退料请求",
                )
            return get_issue(db, issue_id)

        issue = db.scalar(
            select(IssueOrder).where(IssueOrder.id == issue_id).with_for_update()
        )
        if issue is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="领用单不存在")
        from app.services.replay import lock_material, replay_material

        material = lock_material(db, issue.material_id)
        existing_return = db.scalar(
            select(ReturnOrder)
            .where(ReturnOrder.issue_order_id == issue.id)
            .with_for_update()
        )
        if existing_return is not None:
            if (
                existing_return.request_id == payload.request_id
                and existing_return.request_fingerprint == fingerprint
            ):
                return get_issue(db, issue_id)
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="该领用单已完成退料"
            )
        if issue.status == IssueStatus.CLOSED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="领用单已关闭，不能退料"
            )
        if issue.status != IssueStatus.ISSUED:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="领用单当前状态不允许退料"
            )
        if issue.expected_return_weight <= ZERO:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="该领用单无应退重量"
            )
        if issue.returned_weight > issue.expected_return_weight:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="已退重量超过应退重量"
            )
        if payload.return_weight is not None:
            if not is_packaging(material):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="原料退料数量由系统计算，不可手改",
                )
            ensure_integer_quantity(material, payload.return_weight, "退料数量")
            return_weight = quantize(payload.return_weight)
            if return_weight > issue.expected_return_weight:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退料数量不能高于理论退料数量",
                )
        else:
            return_weight = issue.expected_return_weight
        weight_overridden = return_weight != issue.expected_return_weight
        returned_at = _normalize_returned_at(payload.returned_at, issue.issued_at)
        operator_snapshot = resolve_operator(
            db,
            operator,
            payload.operator_employee_id,
            payload.operator_name,
            returned_at.date(),
        )
        issue_transaction = db.scalar(
            select(InventoryTransaction)
            .where(
                InventoryTransaction.issue_order_id == issue.id,
                InventoryTransaction.transaction_type == TransactionType.ISSUE,
                InventoryTransaction.is_current.is_(True),
            )
        )
        if issue_transaction is None or not issue_transaction.package_details:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="领用流水缺少有效包装明细"
            )
        last_detail = max(
            issue_transaction.package_details, key=lambda detail: detail.sequence_no
        )
        return_order = ReturnOrder(
            order_no=document_number("RET"),
            request_id=payload.request_id,
            request_fingerprint=fingerprint,
            issue_order_id=issue.id,
            material_id=issue.material_id,
            lot_id=last_detail.lot_id,
            return_weight=return_weight,
            weight_overridden=weight_overridden,
            returned_at=returned_at,
            operator_id=operator_snapshot.operator_id,
            operator_name=operator_snapshot.operator_name,
            operator_employee_id=operator_snapshot.operator_employee_id,
            recorder_name=operator_snapshot.recorder_name,
            remark=payload.remark,
        )
        db.add(return_order)
        db.flush()
        replay_material(db, issue.material_id, payload.request_id)
        if commit:
            db.commit()
        else:
            db.flush()
    except IntegrityError:
        db.rollback()
        return _handle_return_integrity_error(db, issue_id, payload, fingerprint)
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_issue(db, issue_id)
