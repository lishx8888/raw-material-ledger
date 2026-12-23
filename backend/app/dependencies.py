from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.permissions import Permission, user_has_permission
from app.security import decode_access_token


DBSession = Annotated[Session, Depends(get_db)]
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/auth/login")

credentials_exception = HTTPException(
    status_code=status.HTTP_401_UNAUTHORIZED,
    detail="登录状态无效或已过期",
    headers={"WWW-Authenticate": "Bearer"},
)


def get_current_user(
    token: Annotated[str, Depends(oauth2_scheme)], db: DBSession
) -> User:
    try:
        payload = decode_access_token(token)
        if payload.get("type") != "access":
            raise credentials_exception
        user_id = int(payload["sub"])
    except (jwt.InvalidTokenError, KeyError, TypeError, ValueError):
        raise credentials_exception from None

    user = db.get(User, user_id)
    if user is None or not user.is_active:
        raise credentials_exception
    return user


CurrentUser = Annotated[User, Depends(get_current_user)]


def require_permission(*permissions: Permission):
    def permission_checker(current_user: CurrentUser) -> User:
        if not user_has_permission(current_user, *permissions):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="没有执行此操作的权限",
            )
        return current_user

    return permission_checker


ViewUser = Annotated[User, Depends(require_permission(Permission.VIEW))]
LedgerExportUser = Annotated[
    User, Depends(require_permission(Permission.LEDGER_EXPORT))
]
InboundCreateUser = Annotated[
    User, Depends(require_permission(Permission.INBOUND_CREATE))
]
InboundEditUser = Annotated[
    User, Depends(require_permission(Permission.INBOUND_EDIT))
]
InboundDeleteUser = Annotated[
    User, Depends(require_permission(Permission.INBOUND_DELETE))
]
SampleCreateUser = Annotated[
    User, Depends(require_permission(Permission.SAMPLE_CREATE))
]
SampleEditUser = Annotated[
    User, Depends(require_permission(Permission.SAMPLE_EDIT))
]
SampleDeleteUser = Annotated[
    User, Depends(require_permission(Permission.SAMPLE_DELETE))
]
IssueCreateUser = Annotated[
    User, Depends(require_permission(Permission.ISSUE_CREATE))
]
IssueEditUser = Annotated[
    User, Depends(require_permission(Permission.ISSUE_EDIT))
]
IssueDeleteUser = Annotated[
    User, Depends(require_permission(Permission.ISSUE_DELETE))
]
IssuePickingUser = Annotated[
    User, Depends(require_permission(Permission.VIEW, Permission.ISSUE_CREATE))
]
ReturnCreateUser = Annotated[
    User, Depends(require_permission(Permission.RETURN_CREATE))
]
ReturnEditUser = Annotated[
    User, Depends(require_permission(Permission.RETURN_EDIT))
]
ReturnDeleteUser = Annotated[
    User, Depends(require_permission(Permission.RETURN_DELETE))
]
ExpireProcessUser = Annotated[
    User, Depends(require_permission(Permission.EXPIRE_PROCESS))
]
InitialStockUser = Annotated[
    User, Depends(require_permission(Permission.INITIAL_STOCK_CREATE))
]
MasterDataUser = Annotated[
    User, Depends(require_permission(Permission.MASTER_MANAGE))
]
UserManageUser = Annotated[
    User, Depends(require_permission(Permission.USER_MANAGE))
]
ConfigManageUser = Annotated[
    User, Depends(require_permission(Permission.CONFIG_MANAGE))
]
