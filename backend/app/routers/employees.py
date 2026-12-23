from datetime import date
from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError

from app.dependencies import DBSession, MasterDataUser, ViewUser
from app.models.employee import (
    OPERATION_TYPES,
    Employee,
    EmployeeOperation,
    OperationOperatorDefault,
)
from app.models.transaction import (
    InboundOrder,
    InventoryTransaction,
    IssueOrder,
    ReturnOrder,
    SampleRecord,
)
from app.models.user import User
from app.schemas.employee import (
    EffectiveOperationDefaultResponse,
    EmployeeCreate,
    EmployeeDeleteResponse,
    EmployeeResponse,
    EmployeeUpdate,
    OperationDefaultsUpdate,
    OperationDefaultResponse,
)
from app.services.operators import (
    business_today,
    effective_default_operator,
    validate_default_employee,
)


router = APIRouter(prefix="/api/employees", tags=["员工管理"])
defaults_router = APIRouter(prefix="/api/operation-defaults", tags=["默认操作人"])


@router.get("", response_model=list[EmployeeResponse])
def list_employees(
    _current_user: ViewUser,
    db: DBSession,
    keyword: str | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 200,
) -> list[Employee]:
    statement = select(Employee)
    if keyword and keyword.strip():
        pattern = f"%{keyword.strip()}%"
        statement = statement.where(
            Employee.name.ilike(pattern)
            | Employee.employee_no.ilike(pattern)
            | Employee.position.ilike(pattern)
        )
    return list(
        db.scalars(
            statement.order_by(Employee.hire_date.desc(), Employee.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )


@router.post("", response_model=EmployeeResponse, status_code=status.HTTP_201_CREATED)
def create_employee(
    payload: EmployeeCreate, _admin: MasterDataUser, db: DBSession
) -> Employee:
    employee = Employee(**payload.model_dump(exclude={"responsible_operations"}))
    employee.operations = [
        EmployeeOperation(operation_type=operation_type)
        for operation_type in payload.responsible_operations
    ]
    db.add(employee)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="员工工号已存在"
        ) from None
    db.refresh(employee)
    return employee


@router.patch("/{employee_id}", response_model=EmployeeResponse)
def update_employee(
    employee_id: int,
    payload: EmployeeUpdate,
    _admin: MasterDataUser,
    db: DBSession,
) -> Employee:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="员工不存在")
    changes = payload.model_dump(
        exclude_unset=True, exclude={"responsible_operations"}
    )
    hire_date = changes.get("hire_date", employee.hire_date)
    leave_date = changes["leave_date"] if "leave_date" in changes else employee.leave_date
    if leave_date is not None and hire_date is not None and leave_date < hire_date:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="离职日期不能早于入职日期",
        )
    if "responsible_operations" in payload.model_fields_set:
        desired = list(payload.responsible_operations or [])
        existing = {item.operation_type: item for item in employee.operations}
        for operation_type in list(existing):
            if operation_type not in desired:
                employee.operations.remove(existing[operation_type])
        for operation_type in desired:
            if operation_type not in existing:
                employee.operations.append(EmployeeOperation(operation_type=operation_type))
    for field, value in changes.items():
        setattr(employee, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="员工工号已存在"
        ) from None
    db.refresh(employee)
    return employee


@router.delete("/{employee_id}", response_model=EmployeeDeleteResponse)
def remove_employee(
    employee_id: int, _admin: MasterDataUser, db: DBSession
) -> EmployeeDeleteResponse:
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="员工不存在")
    references = (
        ("入库单", InboundOrder, InboundOrder.operator_employee_id),
        ("取样记录", SampleRecord, SampleRecord.operator_employee_id),
        ("领用单", IssueOrder, IssueOrder.applicant_employee_id),
        ("退料单", ReturnOrder, ReturnOrder.operator_employee_id),
        ("库存流水", InventoryTransaction, InventoryTransaction.operator_employee_id),
    )
    for label, model, column in references:
        if db.scalar(select(model.id).where(column == employee.id).limit(1)) is not None:
            raise HTTPException(
                status_code=status.HTTP_409_CONFLICT,
                detail=f"该员工已有{label}记录，不能删除；离职请填写离职日期",
            )
    db.execute(
        update(OperationOperatorDefault)
        .where(OperationOperatorDefault.employee_id == employee.id)
        .values(employee_id=None)
    )
    db.execute(
        update(User).where(User.employee_id == employee.id).values(employee_id=None)
    )
    db.delete(employee)
    db.commit()
    return EmployeeDeleteResponse(message="员工已删除")


def _operation_default_rows(db) -> list[OperationDefaultResponse]:
    rows = {
        row.operation_type: row
        for row in db.scalars(select(OperationOperatorDefault)).all()
    }
    result: list[OperationDefaultResponse] = []
    for operation_type in OPERATION_TYPES:
        row = rows.get(operation_type)
        employee = db.get(Employee, row.employee_id) if row and row.employee_id else None
        result.append(
            OperationDefaultResponse(
                operation_type=operation_type,
                employee_id=row.employee_id if row and employee is not None else None,
                employee_name=employee.name if employee is not None else None,
            )
        )
    return result


@defaults_router.get("", response_model=list[OperationDefaultResponse])
def get_operation_defaults(
    _current_user: ViewUser, db: DBSession
) -> list[OperationDefaultResponse]:
    return _operation_default_rows(db)


@defaults_router.get("/effective", response_model=list[EffectiveOperationDefaultResponse])
def get_effective_operation_defaults(
    current_user: ViewUser,
    db: DBSession,
    on_date: date | None = None,
    operation_type: str | None = None,
) -> list[EffectiveOperationDefaultResponse]:
    target_date = on_date or business_today()
    if operation_type is not None and operation_type not in OPERATION_TYPES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"不支持的操作类型：{operation_type}",
        )
    types = (operation_type,) if operation_type else OPERATION_TYPES
    return [
        EffectiveOperationDefaultResponse(
            **effective_default_operator(db, item, target_date, current_user).__dict__
        )
        for item in types
    ]


@defaults_router.put("", response_model=list[OperationDefaultResponse])
def save_operation_defaults(
    payload: OperationDefaultsUpdate, _admin: MasterDataUser, db: DBSession
) -> list[OperationDefaultResponse]:
    for item in payload.defaults:
        if item.operation_type not in OPERATION_TYPES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"不支持的操作类型：{item.operation_type}",
            )
        validate_default_employee(db, item.employee_id, item.operation_type)
    for item in payload.defaults:
        row = db.get(OperationOperatorDefault, item.operation_type)
        if item.employee_id is None:
            if row is not None:
                db.delete(row)
            continue
        if row is None:
            db.add(
                OperationOperatorDefault(
                    operation_type=item.operation_type, employee_id=item.employee_id
                )
            )
        else:
            row.employee_id = item.employee_id
    db.commit()
    return _operation_default_rows(db)
