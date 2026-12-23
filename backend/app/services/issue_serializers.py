import json

from app.models.enums import TransactionType
from app.models.transaction import IssueOrder, ReturnOrder
from app.schemas.inventory import PackageResponse
from app.schemas.issue import (
    IssuePackageResponse,
    IssuePreviewPackage,
    IssuePreviewResponse,
    IssueResponse,
    ReturnResponse,
    SampleAdjustmentResponse,
)
from app.schemas.material import MaterialResponse
from app.services.issue_selection import IssuePlan


def serialize_issue_preview(plan: IssuePlan) -> IssuePreviewResponse:
    return IssuePreviewResponse(
        material=MaterialResponse.model_validate(plan.material),
        requested_weight=plan.requested_weight,
        total_available_weight=plan.total_available_weight,
        actual_weight=plan.actual_weight,
        expected_return_weight=plan.expected_return_weight,
        shortage_weight=plan.shortage_weight,
        can_issue=plan.can_issue,
        packages=[
            IssuePreviewPackage(
                sequence_no=index,
                package_id=item.package.id,
                package_no=item.package.package_no,
                lot_id=item.package.lot.id,
                lot_number=item.package.lot.lot_number,
                expiry_date=item.package.lot.expiry_date,
                received_at=(
                    item.package.lot.inbound_order.received_at
                    if item.package.lot.inbound_order is not None
                    else None
                ),
                opened=item.package.opened,
                current_weight=item.package.current_weight,
                issue_weight=item.weight,
                material_id=item.package.lot.material.id,
                material_code=item.package.lot.material.code,
                material_name=item.package.lot.material.name,
                packaging_mode=item.package.lot.packaging_mode,
                package_weight=item.package.lot.package_weight,
            )
            for index, item in enumerate(plan.items, start=1)
        ],
        sample_adjustments=[
            SampleAdjustmentResponse(**item) for item in plan.sample_adjustments
        ],
    )


def serialize_return(
    return_order: ReturnOrder, issue: IssueOrder | None = None
) -> ReturnResponse:
    issue = issue or return_order.issue_order
    snapshot = json.loads(return_order.issue_snapshot or "{}")
    return_transaction = next(
        (
            transaction
            for transaction in return_order.inventory_transactions
            if transaction.transaction_type == TransactionType.RETURN
            and transaction.is_current
        ),
        None,
    )
    returned_package = (
        return_transaction.package_details[0].package
        if return_transaction and return_transaction.package_details
        else None
    )
    return ReturnResponse(
        id=return_order.id,
        order_no=return_order.order_no,
        request_id=return_order.request_id,
        issue_order_id=issue.id if issue else None,
        issue_order_no=issue.order_no if issue else snapshot["order_no"],
        issue_requested_weight=(
            issue.requested_weight if issue else snapshot.get("requested_weight")
        ),
        issue_issued_at=issue.issued_at if issue else snapshot.get("issued_at"),
        pending_reentry=return_order.pending_reentry,
        material=MaterialResponse.model_validate(
            issue.material if issue else return_order.material
        ),
        lot_id=return_order.lot_id,
        lot_number=return_order.lot.lot_number,
        expiry_date=return_order.lot.expiry_date,
        return_weight=return_order.return_weight,
        returned_at=return_order.returned_at,
        operator_id=return_order.operator_id,
        operator_name=return_order.operator_name,
        operator_employee_id=return_order.operator_employee_id,
        recorder_name=return_order.recorder_name,
        remark=return_order.remark,
        returned_package=(
            PackageResponse.model_validate(returned_package)
            if returned_package is not None
            else None
        ),
    )


def serialize_issue(order: IssueOrder) -> IssueResponse:
    issue_transaction = next(
        (
            transaction
            for transaction in order.inventory_transactions
            if transaction.transaction_type == TransactionType.ISSUE
            and transaction.is_current
        ),
        None,
    )
    details = sorted(
        issue_transaction.package_details if issue_transaction else [],
        key=lambda detail: detail.sequence_no,
    )
    return_order = next(
        (
            returned
            for returned in order.return_orders
            if returned.pending_reentry
            or any(
                transaction.transaction_type == TransactionType.RETURN
                and transaction.is_current
                for transaction in returned.inventory_transactions
            )
        ),
        None,
    )
    return IssueResponse(
        id=order.id,
        order_no=order.order_no,
        request_id=order.request_id,
        status=order.status,
        pending_reentry=order.pending_reentry,
        material=MaterialResponse.model_validate(order.material),
        requested_weight=order.requested_weight,
        actual_weight=order.actual_weight,
        expected_return_weight=order.expected_return_weight,
        returned_weight=order.returned_weight,
        applicant_id=order.applicant_id,
        applicant_name=order.applicant_name,
        applicant_employee_id=order.applicant_employee_id,
        issuer_id=order.issuer_id,
        issuer_name=order.issuer_name,
        issued_at=order.issued_at,
        closed_at=order.closed_at,
        created_at=order.created_at,
        updated_at=order.updated_at,
        remark=order.remark,
        packages=[
            IssuePackageResponse(
                sequence_no=detail.sequence_no,
                package_id=detail.package_id,
                package_no=detail.package.package_no,
                lot_id=detail.lot_id,
                lot_number=detail.lot.lot_number,
                expiry_date=detail.lot.expiry_date,
                weight=detail.weight,
                current_weight=detail.package.current_weight,
                opened=detail.package.opened,
                status=detail.package.status,
                material_id=detail.lot.material.id,
                material_code=detail.lot.material.code,
                material_name=detail.lot.material.name,
                packaging_mode=detail.lot.packaging_mode,
                package_weight=detail.lot.package_weight,
            )
            for detail in details
        ],
        return_order=(
            serialize_return(return_order, order) if return_order is not None else None
        ),
    )
