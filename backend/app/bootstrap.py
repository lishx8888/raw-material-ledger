import logging

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.database import SessionLocal
from app.models.enums import Role
from app.models.user import User
from app.security import hash_password


logger = logging.getLogger(__name__)


def bootstrap_admin(db: Session) -> bool:
    settings = get_settings()
    username = settings.admin_username.strip().lower()
    password = settings.admin_password
    if not username or not password:
        logger.info("未配置初始管理员密码，跳过管理员引导")
        return False
    if len(password) < 8:
        raise ValueError("ADMIN_PASSWORD 至少需要 8 个字符")

    existing_user = db.scalar(select(User).where(User.username == username))
    if existing_user is not None:
        logger.info("初始管理员已存在，不修改其密码或资料")
        return False

    db.add(
        User(
            username=username,
            full_name=settings.admin_full_name.strip() or "系统管理员",
            password_hash=hash_password(password),
            role=Role.ADMIN,
            is_active=True,
        )
    )
    db.commit()
    logger.info("初始管理员 %s 创建成功", username)
    return True


def main() -> None:
    with SessionLocal() as db:
        created = bootstrap_admin(db)
    print("管理员已创建" if created else "无需创建管理员")


if __name__ == "__main__":
    main()
