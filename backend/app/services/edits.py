"""单据更正：修改已过账单据的业务时间与数量，并按原料全量重放。

更正不删除单据，也不直接改库存余额：只更新单据当前字段与包装定义，
再调用 replay_material 重放该原料全部流水，由重放生成新的流水版本并
联动重排后续领用与退料，旧版本保留用于审计（readme 3.7 / 3.8）。

原料退料量始终由重放按应退量计算；包材退料量可在退料单更正时调整，并由重放重新计算库存。
"""

from __future__ import annotations

import json
import logging
from datetime import date, datetime, timezone
from decimal import Decimal

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models.enums import MaterialType, PackageStatus
from app.models.inventory import InventoryLot, InventoryPackage
from app.models.transaction import (
    BusinessEditLog,
    InboundOrder,
    IssueOrder,
    ReplayRun,
    ReturnOrder,
    SampleRecord,
)
from app.models.user import User
from app.schemas.inventory import InboundDetailResponse, InboundUpdate, SampleUpdate
from app.schemas.issue import IssueResponse, IssueUpdate, ReturnUpdate
from app.services.inbounds import (
    MAX_QUANTITY,
    _normalize_received_at,
    _normalize_returned_at,
    get_inbound,
    request_fingerprint,
)
from app.services.issue_selection import ZERO, quantize
from app.services.issues import get_issue
from app.services.operators import business_today, resolve_operator
from app.services.units import ensure_integer_quantity, is_packaging


logger = logging.getLogger(__name__)


def _json_default(value: object) -> str:
    if isinstance(value, Decimal):
        return format(value, "f")
    if isinstance(value, datetime):
        # 审计前后值统一按 UTC 记录，避免同一时刻出现两种时区表示。
        return (value.astimezone(timezone.utc) if value.tzinfo else value).isoformat()
    if isinstance(value, date):
        return value.isoformat()
    raise TypeError(f"不支持的审计字段类型: {type(value)}")


def _fingerprint(entity_type: str, entity_id: int, payload) -> str:
    data = payload.model_dump(exclude={"request_id"})
    data["entity_type"] = entity_type
    data["entity_id"] = entity_id
    return request_fingerprint(data)


def _find_edit(db: Session, request_id: str) -> BusinessEditLog | None:
    return db.scalar(
        select(BusinessEditLog).where(BusinessEditLog.request_id == request_id)
    )


def _replayed_edit(
    db: Session,
    request_id: str,
    fingerprint: str,
    entity_type: str,
    entity_id: int,
) -> BusinessEditLog | None:
    """同一 request_id 重复提交时返回已有更正记录，内容不一致则拒绝。"""
    existing = _find_edit(db, request_id)
    if existing is None:
        return None
    if (
        existing.request_fingerprint != fingerprint
        or existing.entity_type != entity_type
        or existing.entity_id != entity_id
    ):
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="request_id 已用于其他更正请求",
        )
    return existing


def _integrity_conflict(
    db: Session, request_id: str, exc: IntegrityError
) -> HTTPException:
    """只有 request_id 唯一约束冲突才当作幂等冲突，其余完整性错误如实暴露。"""
    if _find_edit(db, request_id) is not None:
        return HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="request_id 已用于其他更正请求",
        )
    logger.error("单据更正写入失败（request_id=%s）: %s", request_id, exc, exc_info=True)
    return HTTPException(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        detail="更正保存失败，请稍后重试",
    )


def _record_edit(
    db: Session,
    *,
    request_id: str,
    fingerprint: str,
    entity_type: str,
    entity_id: int,
    material_id: int,
    operator: User,
    reason: str,
    before: dict,
    after: dict,
) -> BusinessEditLog:
    log = BusinessEditLog(
        request_id=request_id,
        request_fingerprint=fingerprint,
        entity_type=entity_type,
        entity_id=entity_id,
        material_id=material_id,
        operator_id=operator.id,
        operator_name=operator.full_name,
        reason=reason,
        before_data=json.dumps(
            before, ensure_ascii=False, sort_keys=True, default=_json_default
        ),
        after_data=json.dumps(
            after, ensure_ascii=False, sort_keys=True, default=_json_default
        ),
    )
    db.add(log)
    db.flush()
    run = db.scalar(
        select(ReplayRun)
        .where(ReplayRun.request_id == request_id)
        .order_by(ReplayRun.id.desc())
    )
    if run is not None:
        log.replay_run_id = run.id
    return log


def update_inbound(
    db: Session, inbound_id: int, payload: InboundUpdate, operator: User
) -> InboundDetailResponse:
    fingerprint = _fingerprint("INBOUND", inbound_id, payload)
    try:
        if (
            _replayed_edit(
                db, payload.request_id, fingerprint, "INBOUND", inbound_id
            )
            is not None
        ):
            return get_inbound(db, inbound_id, detail=True)

        order = db.scalar(
            select(InboundOrder)
            .where(InboundOrder.id == inbound_id)
            .with_for_update()
        )
        if order is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="入库单不存在"
            )
        if order.order_no.startswith("INI"):
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="期初库存不支持更正，请通过期初功能处理",
            )
        lot = db.scalar(
            select(InventoryLot)
            .where(InventoryLot.inbound_order_id == order.id)
            .with_for_update()
        )
        if lot is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="入库单缺少批次，无法更正"
            )

        from app.services.replay import lock_material, replay_material

        material = lock_material(db, lot.material_id)
        packages = list(
            db.scalars(
                select(InventoryPackage)
                .where(InventoryPackage.lot_id == lot.id)
                .order_by(InventoryPackage.package_no)
                .with_for_update()
            ).all()
        )
        if not packages:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="入库单缺少包装明细，无法更正",
            )

        active = [package for package in packages if not package.is_retired]
        before = {
            "lot_number": lot.lot_number,
            "supplier": lot.supplier,
            "received_at": order.received_at,
            "production_date": lot.production_date,
            "expiry_date": lot.expiry_date,
            "package_weight": lot.package_weight,
            "package_count": len(active),
            "operator_employee_id": order.operator_employee_id,
            "operator_name": order.operator_name,
        }

        if payload.lot_number is not None and payload.lot_number != lot.lot_number:
            lot.lot_number = payload.lot_number
        if payload.supplier is not None and payload.supplier != lot.supplier:
            lot.supplier = payload.supplier
        if payload.received_at is not None:
            order.received_at = _normalize_received_at(payload.received_at)
        if "production_date" in payload.model_fields_set:
            lot.production_date = payload.production_date
        if "expiry_date" in payload.model_fields_set:
            if payload.expiry_date is None:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="有效期不能为空",
                )
            lot.expiry_date = payload.expiry_date
        if (
            lot.production_date is not None
            and lot.expiry_date is not None
            and lot.expiry_date < lot.production_date
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="有效期不能早于生产日期",
            )

        if payload.actual_weight is not None:
            new_weight = quantize(payload.actual_weight)
            new_count = 1
        else:
            new_weight = quantize(
                payload.package_weight
                if payload.package_weight is not None
                else lot.package_weight
            )
            new_count = (
                payload.package_count
                if payload.package_count is not None
                else len(active)
            )
        if new_weight <= ZERO or new_count < 1:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="包装规格和包装数量必须大于0",
            )
        ensure_integer_quantity(
            material,
            new_weight,
            "入库数量" if payload.actual_weight is not None else "包装规格",
        )

        if quantize(new_weight * new_count) > MAX_QUANTITY:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="入库总重量超出允许范围"
            )

        ordered = sorted(packages, key=lambda item: item.package_no)
        next_no = max((item.package_no for item in ordered), default=0)
        while len(ordered) < new_count:
            next_no += 1
            created = InventoryPackage(
                lot=lot,
                package_no=next_no,
                initial_weight=new_weight,
                current_weight=new_weight,
                opened=False,
                status=PackageStatus.PENDING_SAMPLE,
            )
            db.add(created)
            ordered.append(created)

        kept = ordered[:new_count]
        retired = ordered[new_count:]
        sample = db.scalar(select(SampleRecord).where(SampleRecord.lot_id == lot.id))
        if sample is not None and sample.package_id in {
            item.id for item in retired if item.id is not None
        }:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="减少包数会移除已取样的包装，请先更正取样记录",
            )

        for package in kept:
            package.initial_weight = new_weight
            package.current_weight = new_weight
            package.is_retired = False
        for package in retired:
            package.current_weight = ZERO
            package.opened = False
            package.is_retired = True
            package.status = PackageStatus.EMPTY
        lot.package_weight = new_weight
        lot.packaging_mode = (
            MaterialType.BULK if new_count == 1 else MaterialType.FULL_PACKAGE
        )
        if payload.operator_employee_id is not None or payload.operator_name is not None:
            snapshot = resolve_operator(
                db,
                operator,
                payload.operator_employee_id,
                payload.operator_name,
                order.received_at.date(),
            )
            order.operator_name = snapshot.operator_name
            order.operator_employee_id = snapshot.operator_employee_id
            if not order.recorder_name:
                order.recorder_name = snapshot.recorder_name
        db.flush()

        after = {
            "lot_number": lot.lot_number,
            "supplier": lot.supplier,
            "received_at": order.received_at,
            "production_date": lot.production_date,
            "expiry_date": lot.expiry_date,
            "package_weight": lot.package_weight,
            "package_count": new_count,
            "operator_employee_id": order.operator_employee_id,
            "operator_name": order.operator_name,
        }
        replay_material(db, material.id, payload.request_id)
        _record_edit(
            db,
            request_id=payload.request_id,
            fingerprint=fingerprint,
            entity_type="INBOUND",
            entity_id=inbound_id,
            material_id=material.id,
            operator=operator,
            reason=payload.reason,
            before=before,
            after=after,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _integrity_conflict(db, payload.request_id, exc) from None
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_inbound(db, inbound_id, detail=True)


def update_sample(
    db: Session, sample_id: int, payload: SampleUpdate, operator: User
) -> InboundDetailResponse:
    fingerprint = _fingerprint("SAMPLE", sample_id, payload)
    try:
        replayed = _replayed_edit(
            db, payload.request_id, fingerprint, "SAMPLE", sample_id
        )
        sample = db.scalar(
            select(SampleRecord)
            .where(SampleRecord.id == sample_id)
            .with_for_update()
        )
        if sample is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="取样记录不存在"
            )
        lot = db.scalar(
            select(InventoryLot)
            .where(InventoryLot.id == sample.lot_id)
            .with_for_update()
        )
        if lot is None or lot.inbound_order_id is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="取样记录缺少入库来源，无法更正",
            )
        if replayed is not None:
            return get_inbound(db, lot.inbound_order_id, detail=True)
        if sample.pending_reentry:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="取样记录处于待补录状态，请先恢复入库或取样来源",
            )
        order = db.get(InboundOrder, lot.inbound_order_id)

        from app.services.replay import lock_material, replay_material

        material = lock_material(db, lot.material_id)
        if payload.sample_weight is not None:
            ensure_integer_quantity(material, payload.sample_weight, "取样数量")
        before = {
            "sampled_at": sample.sampled_at,
            "sample_weight": sample.sample_weight,
            "package_id": sample.package_id,
            "operator_employee_id": sample.operator_employee_id,
            "operator_name": sample.operator_name,
        }

        if payload.package_id is not None:
            package = db.scalar(
                select(InventoryPackage)
                .where(
                    InventoryPackage.id == payload.package_id,
                    InventoryPackage.lot_id == lot.id,
                )
                .with_for_update()
            )
            if package is None or package.is_retired:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="取样包装不属于该入库批次或已退休",
                )
            sample.package_id = package.id

        if payload.sample_weight is not None:
            sample.sample_weight = quantize(payload.sample_weight)

        if payload.sampled_at is not None:
            sampled_at = _normalize_received_at(payload.sampled_at)
            if sampled_at < order.received_at:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="取样时间不能早于入库时间",
                )
            if lot.expiry_date is not None and sampled_at.date() > lot.expiry_date:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT, detail="批次已过期，不能取样"
                )
            sample.sampled_at = sampled_at

        if payload.operator_employee_id is not None or payload.operator_name is not None:
            snapshot = resolve_operator(
                db,
                operator,
                payload.operator_employee_id,
                payload.operator_name,
                sample.sampled_at.date(),
            )
            sample.operator_name = snapshot.operator_name
            sample.operator_employee_id = snapshot.operator_employee_id
            if not sample.recorder_name:
                sample.recorder_name = snapshot.recorder_name

        after = {
            "sampled_at": sample.sampled_at,
            "sample_weight": sample.sample_weight,
            "package_id": sample.package_id,
            "operator_employee_id": sample.operator_employee_id,
            "operator_name": sample.operator_name,
        }
        replay_material(db, material.id, payload.request_id)
        _record_edit(
            db,
            request_id=payload.request_id,
            fingerprint=fingerprint,
            entity_type="SAMPLE",
            entity_id=sample_id,
            material_id=material.id,
            operator=operator,
            reason=payload.reason,
            before=before,
            after=after,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _integrity_conflict(db, payload.request_id, exc) from None
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_inbound(db, lot.inbound_order_id, detail=True)


def update_issue(
    db: Session, issue_id: int, payload: IssueUpdate, operator: User
) -> IssueResponse:
    fingerprint = _fingerprint("ISSUE", issue_id, payload)
    try:
        if (
            _replayed_edit(db, payload.request_id, fingerprint, "ISSUE", issue_id)
            is not None
        ):
            return get_issue(db, issue_id)

        issue = db.scalar(
            select(IssueOrder).where(IssueOrder.id == issue_id).with_for_update()
        )
        if issue is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="领用单不存在"
            )
        if issue.pending_reentry:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="领用单处于待补录状态，请先恢复来源单据",
            )

        from app.services.replay import lock_material, replay_material

        material = lock_material(db, issue.material_id)
        if payload.requested_weight is not None:
            ensure_integer_quantity(material, payload.requested_weight, "领用数量")
        before = {
            "issued_at": issue.issued_at,
            "requested_weight": issue.requested_weight,
            "applicant_employee_id": issue.applicant_employee_id,
            "applicant_name": issue.applicant_name,
        }

        if payload.requested_weight is not None:
            existing_return = db.scalar(
                select(ReturnOrder.id).where(ReturnOrder.issue_order_id == issue.id)
            )
            if existing_return is not None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="该领用单已退料，更正需求量会联动改变退料量；请先删除退料单或只更正时间",
                )
            issue.requested_weight = quantize(payload.requested_weight)

        if payload.issued_at is not None:
            if issue.issued_at is None:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="领用单尚未过账，无法更正业务时间",
                )
            issue.issued_at = _normalize_received_at(payload.issued_at)

        if payload.operator_employee_id is not None or payload.operator_name is not None:
            on_date = issue.issued_at.date() if issue.issued_at is not None else business_today()
            snapshot = resolve_operator(
                db,
                operator,
                payload.operator_employee_id,
                payload.operator_name,
                on_date,
            )
            issue.applicant_id = None
            issue.applicant_name = snapshot.operator_name
            issue.applicant_employee_id = snapshot.operator_employee_id

        after = {
            "issued_at": issue.issued_at,
            "requested_weight": issue.requested_weight,
            "applicant_employee_id": issue.applicant_employee_id,
            "applicant_name": issue.applicant_name,
        }
        replay_material(db, material.id, payload.request_id)
        _record_edit(
            db,
            request_id=payload.request_id,
            fingerprint=fingerprint,
            entity_type="ISSUE",
            entity_id=issue_id,
            material_id=material.id,
            operator=operator,
            reason=payload.reason,
            before=before,
            after=after,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _integrity_conflict(db, payload.request_id, exc) from None
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_issue(db, issue_id)


def update_return(
    db: Session, return_id: int, payload: ReturnUpdate, operator: User
) -> IssueResponse:
    fingerprint = _fingerprint("RETURN", return_id, payload)
    try:
        replayed = _replayed_edit(
            db, payload.request_id, fingerprint, "RETURN", return_id
        )
        returned = db.scalar(
            select(ReturnOrder).where(ReturnOrder.id == return_id).with_for_update()
        )
        if returned is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND, detail="退料单不存在"
            )
        if returned.issue_order_id is None or returned.pending_reentry:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail="退料单处于待补录状态，请先恢复关联领用单",
            )
        issue = db.scalar(
            select(IssueOrder)
            .where(IssueOrder.id == returned.issue_order_id)
            .with_for_update()
        )
        if issue is None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT, detail="退料单缺少关联领用单"
            )
        if replayed is not None:
            return get_issue(db, issue.id)

        from app.services.replay import lock_material, replay_material

        material = lock_material(db, returned.material_id)
        before = {
            "returned_at": returned.returned_at,
            "return_weight": returned.return_weight,
            "weight_overridden": returned.weight_overridden,
            "operator_employee_id": returned.operator_employee_id,
            "operator_name": returned.operator_name,
        }

        if payload.return_weight is not None:
            if not is_packaging(material):
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="原料退料数量由系统计算，不可手改",
                )
            ensure_integer_quantity(material, payload.return_weight, "退料数量")
            new_weight = quantize(payload.return_weight)
            if new_weight > issue.expected_return_weight:
                raise HTTPException(
                    status_code=status.HTTP_400_BAD_REQUEST,
                    detail="退料数量不能高于理论退料数量",
                )
            returned.return_weight = new_weight
            returned.weight_overridden = new_weight != issue.expected_return_weight
        if payload.returned_at is not None:
            returned.returned_at = _normalize_returned_at(
                payload.returned_at, issue.issued_at
            )
        if payload.operator_employee_id is not None or payload.operator_name is not None:
            snapshot = resolve_operator(
                db,
                operator,
                payload.operator_employee_id,
                payload.operator_name,
                returned.returned_at.date(),
            )
            returned.operator_name = snapshot.operator_name
            returned.operator_employee_id = snapshot.operator_employee_id
            if not returned.recorder_name:
                returned.recorder_name = snapshot.recorder_name

        after = {
            "returned_at": returned.returned_at,
            "return_weight": returned.return_weight,
            "weight_overridden": returned.weight_overridden,
            "operator_employee_id": returned.operator_employee_id,
            "operator_name": returned.operator_name,
        }
        replay_material(db, material.id, payload.request_id)
        _record_edit(
            db,
            request_id=payload.request_id,
            fingerprint=fingerprint,
            entity_type="RETURN",
            entity_id=return_id,
            material_id=material.id,
            operator=operator,
            reason=payload.reason,
            before=before,
            after=after,
        )
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise _integrity_conflict(db, payload.request_id, exc) from None
    except HTTPException:
        db.rollback()
        raise
    except Exception:
        db.rollback()
        raise
    return get_issue(db, issue.id)
