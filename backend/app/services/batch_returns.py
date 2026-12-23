from __future__ import annotations

from typing import Any

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.transaction import IssueOrder, ReturnOrder
from app.models.user import User
from app.schemas.batch_return import BatchReturnCreate
from app.schemas.issue import ReturnCreate
from app.services.issues import return_issue


def batch_return_issues(
    db: Session,
    payload: BatchReturnCreate,
    recorder: User,
) -> dict[str, Any]:
    seen_issues: set[int] = set()
    seen_requests: set[str] = set()
    for index, item in enumerate(payload.items, start=1):
        if item.issue_id in seen_issues:
            raise ValueError(f"第 {index} 行：同一领用单不能重复提交")
        if item.request_id in seen_requests:
            raise ValueError(f"第 {index} 行：退料请求标识不能重复")
        seen_issues.add(item.issue_id)
        seen_requests.add(item.request_id)
    issue_order_nos = dict(
        db.execute(
            select(IssueOrder.id, IssueOrder.order_no).where(
                IssueOrder.id.in_([item.issue_id for item in payload.items])
            )
        ).all()
    )
    results: list[dict[str, Any]] = []
    try:
        for index, item in enumerate(payload.items, start=1):
            label = issue_order_nos.get(item.issue_id) or f"领用单#{item.issue_id}"
            existing_return = db.scalar(
                select(ReturnOrder.id).where(
                    ReturnOrder.request_id == item.request_id,
                    ReturnOrder.issue_order_id == item.issue_id,
                )
            )
            was_existing = existing_return is not None
            try:
                issue = return_issue(
                    db,
                    item.issue_id,
                    ReturnCreate(
                        request_id=item.request_id,
                        returned_at=item.returned_at,
                        return_weight=item.return_weight,
                        remark=payload.remark,
                        operator_employee_id=payload.operator_employee_id,
                        operator_name=payload.operator_name,
                    ),
                    recorder,
                    commit=False,
                )
            except HTTPException as exc:
                detail = exc.detail if isinstance(exc.detail, str) else str(exc.detail)
                raise ValueError(
                    f"第 {index} 行（{label}）：{detail}（本批次已全部回滚，未退料）"
                ) from None
            returned = issue.return_order
            results.append(
                {
                    "issue_id": item.issue_id,
                    "issue_order_no": issue.order_no,
                    "return_order_no": returned.order_no if returned else "",
                    "existing": was_existing,
                }
            )
        db.commit()
    except ValueError:
        raise
    except Exception:
        db.rollback()
        raise
    return {"total_rows": len(results), "rows": results}
