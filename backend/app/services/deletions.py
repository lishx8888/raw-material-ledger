import json
from uuid import uuid4

from fastapi import HTTPException, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session, selectinload

from app.models.inventory import InventoryLot, InventoryPackage
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    InventoryTransactionPackage,
    IssueOrder,
    ReturnOrder,
    SampleRecord,
)
from app.schemas.operations import DeletionResponse
from app.services.replay import ReplayResult, lock_material, replay_material


def _hard_delete_transactions(db: Session, transactions: list[InventoryTransaction]) -> None:
    transaction_ids = [transaction.id for transaction in transactions]
    if not transaction_ids:
        return
    db.execute(
        delete(InventoryTransactionPackage).where(
            InventoryTransactionPackage.transaction_id.in_(transaction_ids)
        )
    )
    db.execute(
        delete(InventoryTransaction).where(InventoryTransaction.id.in_(transaction_ids))
    )
    db.flush()


def _finish_delete(
    db: Session, result: ReplayResult, message: str
) -> DeletionResponse:
    response = DeletionResponse(
        message=message,
        pending_inbound_count=sum(
            state.lot.inbound_order_id is None for state in result.lots.values()
        ),
        pending_sample_count=len(result.pending_samples),
        pending_issue_count=sum(
            issue.pending_reentry for issue in result.issues.values()
        ),
        pending_return_count=len(result.pending_returns),
    )
    db.commit()
    return response


def _delete_request_id(kind: str, stable_id: int) -> str:
    return f"DELETE-{kind}-{stable_id}-{uuid4().hex}"


def delete_inbound(db: Session, inbound_id: int) -> DeletionResponse:
    try:
        order = db.scalar(
            select(InboundOrder)
            .where(InboundOrder.id == inbound_id)
            .options(
                selectinload(InboundOrder.lots).selectinload(InventoryLot.packages),
                selectinload(InboundOrder.lots).selectinload(InventoryLot.sample_record),
            )
        )
        if order is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="入库单不存在")
        if len(order.lots) != 1:
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="入库单批次数据无效")
        lot = order.lots[0]
        lock_material(db, lot.material_id)
        transactions = list(
            db.scalars(
                select(InventoryTransaction).where(
                    InventoryTransaction.inbound_order_id == inbound_id
                )
            ).all()
        )
        _hard_delete_transactions(db, transactions)
        has_downstream = (
            lot.sample_record is not None
            or db.scalar(
                select(SampleRecord.id).where(SampleRecord.lot_id == lot.id).limit(1)
            )
            is not None
            or db.scalar(
                select(InventoryTransaction.id)
                .where(InventoryTransaction.lot_id == lot.id)
                .limit(1)
            )
            is not None
            or db.scalar(
                select(InventoryTransactionPackage.id)
                .where(InventoryTransactionPackage.lot_id == lot.id)
                .limit(1)
            )
            is not None
            or db.scalar(
                select(ReturnOrder.id).where(ReturnOrder.lot_id == lot.id).limit(1)
            )
            is not None
        )
        lot.inbound_order = None
        lot.pending_order_no = order.order_no
        if lot.sample_record is not None:
            lot.sample_record.pending_reentry = True
        db.delete(order)
        db.flush()
        if not has_downstream:
            # 无取样、流水和退料等下游记录时，随入库单一并清理孤立批次与包装，
            # 避免没有入库记录的零余量批次继续出现在库存包装列表中。
            db.execute(
                delete(InventoryPackage).where(InventoryPackage.lot_id == lot.id)
            )
            db.execute(delete(InventoryLot).where(InventoryLot.id == lot.id))
            db.flush()
        result = replay_material(
            db,
            lot.material_id,
            _delete_request_id("INBOUND", inbound_id),
            suspend_invalid=True,
        )
        return _finish_delete(db, result, "入库单及其流水已物理删除")
    except Exception:
        db.rollback()
        raise


def delete_sample(db: Session, sample_id: int) -> DeletionResponse:
    try:
        sample = db.scalar(
            select(SampleRecord)
            .where(SampleRecord.id == sample_id)
            .options(selectinload(SampleRecord.lot))
        )
        if sample is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="取样记录不存在")
        lock_material(db, sample.lot.material_id)
        transactions = list(
            db.scalars(
                select(InventoryTransaction).where(
                    InventoryTransaction.sample_record_id == sample_id
                )
            ).all()
        )
        _hard_delete_transactions(db, transactions)
        lot = sample.lot
        material_id = lot.material_id
        db.delete(sample)
        db.flush()
        if lot.inbound_order_id is None:
            has_references = (
                db.scalar(
                    select(SampleRecord.id).where(SampleRecord.lot_id == lot.id).limit(1)
                )
                is not None
                or db.scalar(
                    select(InventoryTransaction.id)
                    .where(InventoryTransaction.lot_id == lot.id)
                    .limit(1)
                )
                is not None
                or db.scalar(
                    select(InventoryTransactionPackage.id)
                    .where(InventoryTransactionPackage.lot_id == lot.id)
                    .limit(1)
                )
                is not None
                or db.scalar(
                    select(ReturnOrder.id).where(ReturnOrder.lot_id == lot.id).limit(1)
                )
                is not None
            )
            if not has_references:
                # 原入库单已删除且最后一个取样记录也删除后，清理无引用的孤立批次与包装。
                db.execute(
                    delete(InventoryPackage).where(InventoryPackage.lot_id == lot.id)
                )
                db.execute(delete(InventoryLot).where(InventoryLot.id == lot.id))
                db.flush()
        result = replay_material(
            db,
            material_id,
            _delete_request_id("SAMPLE", sample_id),
            suspend_invalid=True,
        )
        return _finish_delete(db, result, "取样记录及其流水已物理删除")
    except Exception:
        db.rollback()
        raise


def delete_issue(db: Session, issue_id: int) -> DeletionResponse:
    try:
        issue = db.scalar(
            select(IssueOrder)
            .where(IssueOrder.id == issue_id)
            .options(selectinload(IssueOrder.return_orders))
        )
        if issue is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="领用单不存在")
        lock_material(db, issue.material_id)
        transactions = list(
            db.scalars(
                select(InventoryTransaction).where(
                    InventoryTransaction.issue_order_id == issue_id
                )
            ).all()
        )
        _hard_delete_transactions(db, transactions)
        snapshot = json.dumps(
            {
                "order_no": issue.order_no,
                "requested_weight": format(issue.requested_weight, ".3f"),
                "issued_at": issue.issued_at.isoformat() if issue.issued_at else None,
                "remark": issue.remark,
            },
            ensure_ascii=False,
        )
        for returned in issue.return_orders:
            returned.issue_order = None
            returned.pending_reentry = True
            returned.issue_snapshot = snapshot
        material_id = issue.material_id
        db.delete(issue)
        db.flush()
        result = replay_material(
            db,
            material_id,
            _delete_request_id("ISSUE", issue_id),
            suspend_invalid=True,
        )
        return _finish_delete(db, result, "领用单及其流水已物理删除")
    except Exception:
        db.rollback()
        raise


def delete_return(db: Session, return_id: int) -> DeletionResponse:
    try:
        returned = db.get(ReturnOrder, return_id)
        if returned is None:
            raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="退料单不存在")
        lock_material(db, returned.material_id)
        transactions = list(
            db.scalars(
                select(InventoryTransaction).where(
                    InventoryTransaction.return_order_id == return_id
                )
            ).all()
        )
        _hard_delete_transactions(db, transactions)
        material_id = returned.material_id
        db.delete(returned)
        db.flush()
        result = replay_material(
            db,
            material_id,
            _delete_request_id("RETURN", return_id),
            suspend_invalid=True,
        )
        return _finish_delete(db, result, "退料单及其流水已物理删除")
    except Exception:
        db.rollback()
        raise
