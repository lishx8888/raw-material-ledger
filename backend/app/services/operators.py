from dataclasses import dataclass
from datetime import date, datetime

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models.employee import (
    Employee,
    EmployeeOperation,
    OperationOperatorDefault,
)
from app.models.enums import Role
from app.models.user import User


@dataclass(frozen=True)
class OperatorSnapshot:
    recorder_id: int
    recorder_name: str
    operator_id: int
    operator_name: str
    operator_employee_id: int | None
    explicit: bool


@dataclass(frozen=True)
class EffectiveOperatorDefault:
    operation_type: str
    employee_id: int | None
    employee_name: str | None
    source: str


def business_today() -> date:
    return datetime.now(get_settings().timezone).date()


def employee_employed_on(employee: Employee, on_date: date) -> bool:
    if on_date < employee.hire_date:
        return False
    if employee.leave_date is not None and on_date > employee.leave_date:
        return False
    return True


def eligible_responsible_employees(
    db: Session, operation_type: str, on_date: date
) -> list[Employee]:
    return list(
        db.scalars(
            select(Employee)
            .join(EmployeeOperation, EmployeeOperation.employee_id == Employee.id)
            .where(EmployeeOperation.operation_type == operation_type)
            .where(Employee.hire_date <= on_date)
            .where(
                or_(
                    Employee.leave_date.is_(None),
                    Employee.leave_date >= on_date,
                )
            )
            .order_by(Employee.hire_date.asc(), Employee.id.asc())
        ).all()
    )


def effective_default_operator(
    db: Session,
    operation_type: str,
    on_date: date,
    recorder: User,
) -> EffectiveOperatorDefault:
    eligible = eligible_responsible_employees(db, operation_type, on_date)
    if eligible:
        eligible_by_id = {employee.id: employee for employee in eligible}
        # 1. 当前登录账号关联的员工若负责该操作且业务日期在职，最优先。
        if recorder.employee_id is not None:
            linked = eligible_by_id.get(recorder.employee_id)
            if linked is not None:
                return EffectiveOperatorDefault(
                    operation_type=operation_type,
                    employee_id=linked.id,
                    employee_name=linked.name,
                    source="RESPONSIBLE",
                )
        # 2. 其次使用管理员指定的默认操作人员（须在业务日期在职且负责该操作）。
        preferred = db.get(OperationOperatorDefault, operation_type)
        chosen = (
            eligible_by_id.get(preferred.employee_id)
            if preferred is not None and preferred.employee_id is not None
            else None
        )
        # 3. 未定义或默认人员不适用时，取入职最早的负责员工。
        if chosen is None:
            chosen = eligible[0]
        return EffectiveOperatorDefault(
            operation_type=operation_type,
            employee_id=chosen.id,
            employee_name=chosen.name,
            source="RESPONSIBLE",
        )

    admin: User | None = None
    if recorder.role == Role.ADMIN:
        admin = recorder
    else:
        admin = db.scalar(
            select(User)
            .where(User.role == Role.ADMIN, User.is_active.is_(True))
            .order_by(User.id)
            .limit(1)
        )
    if admin is not None:
        return EffectiveOperatorDefault(
            operation_type=operation_type,
            employee_id=None,
            employee_name=admin.full_name,
            source="ADMIN_FALLBACK",
        )
    return EffectiveOperatorDefault(
        operation_type=operation_type,
        employee_id=None,
        employee_name=recorder.full_name,
        source="RECORDER",
    )


def resolve_operator(
    db: Session,
    recorder: User,
    employee_id: int | None,
    operator_name: str | None,
    on_date: date,
) -> OperatorSnapshot:
    explicit = employee_id is not None or bool((operator_name or "").strip())
    if employee_id is not None:
        employee = db.get(Employee, employee_id)
        if employee is None:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST, detail="所选操作人员不存在"
            )
        if on_date < employee.hire_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"所选操作人员 {employee.name} 在业务日期尚未入职",
            )
        if employee.leave_date is not None and on_date > employee.leave_date:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"所选操作人员 {employee.name} 在业务日期已离职",
            )
        return OperatorSnapshot(
            recorder_id=recorder.id,
            recorder_name=recorder.full_name,
            operator_id=recorder.id,
            operator_name=employee.name,
            operator_employee_id=employee.id,
            explicit=True,
        )
    name = (operator_name or "").strip() or recorder.full_name
    if len(name) > 100:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="操作人姓名不能超过100个字符"
        )
    return OperatorSnapshot(
        recorder_id=recorder.id,
        recorder_name=recorder.full_name,
        operator_id=recorder.id,
        operator_name=name,
        operator_employee_id=None,
        explicit=explicit,
    )


def validate_default_employee(
    db: Session, employee_id: int | None, operation_type: str
) -> Employee | None:
    if employee_id is None:
        return None
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="员工不存在"
        )
    if operation_type not in employee.responsible_operations:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"员工 {employee.name} 未负责该操作，不能设为默认操作人",
        )
    return employee
