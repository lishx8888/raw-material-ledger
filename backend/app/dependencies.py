from typing import Annotated

import jwt
from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.enums import Role
from app.models.user import User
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


def require_roles(*roles: Role):
    def role_checker(current_user: CurrentUser) -> User:
        if current_user.role not in roles:
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail="没有执行此操作的权限",
            )
        return current_user

    return role_checker


AdminUser = Annotated[User, Depends(require_roles(Role.ADMIN))]
WarehouseUser = Annotated[
    User, Depends(require_roles(Role.ADMIN, Role.WAREHOUSE))
]
SamplerUser = Annotated[User, Depends(require_roles(Role.ADMIN, Role.SAMPLER))]
ProductionIssueUser = Annotated[
    User,
    Depends(require_roles(Role.ADMIN, Role.WAREHOUSE, Role.PRODUCTION)),
]
