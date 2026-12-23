from __future__ import annotations

from enum import StrEnum
from typing import Any, Iterable


class Permission(StrEnum):
    VIEW = "view"
    LEDGER_EXPORT = "ledger.export"
    INBOUND_CREATE = "inbound.create"
    INBOUND_EDIT = "inbound.edit"
    INBOUND_DELETE = "inbound.delete"
    SAMPLE_CREATE = "sample.create"
    SAMPLE_EDIT = "sample.edit"
    SAMPLE_DELETE = "sample.delete"
    ISSUE_CREATE = "issue.create"
    ISSUE_EDIT = "issue.edit"
    ISSUE_DELETE = "issue.delete"
    RETURN_CREATE = "return.create"
    RETURN_EDIT = "return.edit"
    RETURN_DELETE = "return.delete"
    EXPIRE_PROCESS = "expire.process"
    INITIAL_STOCK_CREATE = "initial_stock.create"
    MASTER_MANAGE = "master.manage"
    USER_MANAGE = "user.manage"
    CONFIG_MANAGE = "config.manage"


ALL_PERMISSIONS: tuple[Permission, ...] = tuple(Permission)
VALID_PERMISSION_CODES = {item.value for item in ALL_PERMISSIONS}

ROLE_TEMPLATES: dict[str, tuple[Permission, ...]] = {
    "ADMIN": ALL_PERMISSIONS,
    "MASTER_DATA": (
        Permission.VIEW,
        Permission.MASTER_MANAGE,
    ),
    "WAREHOUSE": (
        Permission.VIEW,
        Permission.LEDGER_EXPORT,
        Permission.INBOUND_CREATE,
        Permission.INBOUND_EDIT,
        Permission.ISSUE_CREATE,
        Permission.ISSUE_EDIT,
        Permission.RETURN_CREATE,
        Permission.RETURN_EDIT,
        Permission.EXPIRE_PROCESS,
    ),
    "RECEIVER": (
        Permission.VIEW,
        Permission.INBOUND_CREATE,
        Permission.INBOUND_EDIT,
    ),
    "RETURN_CLERK": (
        Permission.VIEW,
        Permission.RETURN_CREATE,
        Permission.RETURN_EDIT,
    ),
    "SAMPLER": (
        Permission.VIEW,
        Permission.SAMPLE_CREATE,
        Permission.SAMPLE_EDIT,
    ),
    "PRODUCTION": (
        Permission.VIEW,
        Permission.ISSUE_CREATE,
        Permission.ISSUE_EDIT,
    ),
    "AUDITOR": (
        Permission.VIEW,
        Permission.LEDGER_EXPORT,
    ),
    "VIEWER": (Permission.VIEW,),
}


def _role_key(role: Any) -> str:
    value = getattr(role, "value", role)
    return str(value or "")


def role_template_permissions(role: Any) -> list[str]:
    return [item.value for item in ROLE_TEMPLATES.get(_role_key(role), ())]


def sanitize_permissions(values: Iterable[str] | None) -> list[str]:
    wanted = {str(item).strip() for item in (values or [])}
    return [item.value for item in ALL_PERMISSIONS if item.value in wanted]


def normalize_permissions(values: Iterable[str]) -> list[str]:
    normalized: set[str] = set()
    for item in values:
        code = str(item).strip()
        if code not in VALID_PERMISSION_CODES:
            raise ValueError(f"不支持的权限：{item}")
        normalized.add(code)
    return [item.value for item in ALL_PERMISSIONS if item.value in normalized]


def effective_permissions(role: Any, custom_permissions: Iterable[str] | None) -> list[str]:
    if custom_permissions is not None:
        return sanitize_permissions(custom_permissions)
    return role_template_permissions(role)


def user_has_permission(user: Any, *permissions: Permission) -> bool:
    if user is None:
        return False
    granted = set(effective_permissions(user.role, getattr(user, "custom_permissions", None)))
    return any(item.value in granted for item in permissions)
