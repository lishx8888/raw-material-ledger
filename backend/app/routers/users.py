from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.dependencies import DBSession, UserManageUser
from app.models.employee import Employee
from app.models.user import User
from app.permissions import Permission, effective_permissions
from app.schemas.user import PasswordReset, UserCreate, UserResponse, UserUpdate
from app.security import hash_password


router = APIRouter(
    prefix="/api/users",
    tags=["用户管理"],
)


def _validate_employee_link(
    db: Session, employee_id: int | None, exclude_user_id: int | None = None
) -> None:
    if employee_id is None:
        return
    employee = db.get(Employee, employee_id)
    if employee is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND, detail="关联员工不存在"
        )
    statement = select(User.id).where(User.employee_id == employee_id)
    if exclude_user_id is not None:
        statement = statement.where(User.id != exclude_user_id)
    if db.scalar(statement.limit(1)) is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="该员工已关联其他登录账号"
        )


@router.get("", response_model=list[UserResponse])
def list_users(
    _admin: UserManageUser,
    db: DBSession,
    is_active: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
) -> list[User]:
    statement = select(User)
    if is_active is not None:
        statement = statement.where(User.is_active == is_active)
    return list(db.scalars(statement.order_by(User.id).offset(offset).limit(limit)).all())


@router.post("", response_model=UserResponse, status_code=status.HTTP_201_CREATED)
def create_user(payload: UserCreate, _admin: UserManageUser, db: DBSession) -> User:
    _validate_employee_link(db, payload.employee_id)
    user = User(
        username=payload.username,
        full_name=payload.full_name,
        password_hash=hash_password(payload.password),
        role=payload.role,
        custom_permissions=payload.permissions,
        is_active=payload.is_active,
        employee_id=payload.employee_id,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="用户名已存在或关联员工已被占用"
        ) from None
    db.refresh(user)
    return user


@router.patch("/{user_id}", response_model=UserResponse)
def update_user(
    user_id: int,
    payload: UserUpdate,
    admin: UserManageUser,
    db: DBSession,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    changes = payload.model_dump(exclude_unset=True)
    permissions_provided = "permissions" in changes
    provided_permissions = changes.pop("permissions", None)
    if changes.get("is_active") is False and user.id == admin.id:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST, detail="不能停用当前登录管理员"
        )
    role_changed = "role" in changes and changes["role"] != user.role
    if permissions_provided:
        changes["custom_permissions"] = provided_permissions
    elif role_changed:
        changes["custom_permissions"] = None
    if user.id == admin.id:
        proposed_role = changes.get("role", user.role)
        proposed_custom = changes.get(
            "custom_permissions", user.custom_permissions
        )
        if Permission.USER_MANAGE.value not in effective_permissions(
            proposed_role, proposed_custom
        ):
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="不能移除当前登录账号的用户管理权限",
            )
    if "employee_id" in changes:
        _validate_employee_link(db, changes["employee_id"], exclude_user_id=user.id)
    for field, value in changes.items():
        setattr(user, field, value)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT, detail="关联员工已被其他账号占用"
        ) from None
    db.refresh(user)
    return user


@router.post("/{user_id}/reset-password", response_model=UserResponse)
def reset_password(
    user_id: int,
    payload: PasswordReset,
    _admin: UserManageUser,
    db: DBSession,
) -> User:
    user = db.get(User, user_id)
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="用户不存在")

    user.password_hash = hash_password(payload.new_password)
    db.commit()
    db.refresh(user)
    return user
