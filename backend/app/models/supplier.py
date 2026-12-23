from sqlalchemy import Boolean, CheckConstraint, Enum, Integer, String, true
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin
from app.models.enums import SupplierCategory


class Supplier(TimestampMixin, Base):
    __tablename__ = "suppliers"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), unique=True, nullable=False)
    supplier_category: Mapped[SupplierCategory] = mapped_column(
        Enum(
            SupplierCategory,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="supplier_category",
        ),
        default=SupplierCategory.RAW,
        server_default=SupplierCategory.RAW.value,
        nullable=False,
    )
    address: Mapped[str | None] = mapped_column(String(255))
    contact: Mapped[str | None] = mapped_column(String(128))
    remark: Mapped[str | None] = mapped_column(String(500))
    license_file_name: Mapped[str | None] = mapped_column(String(255))
    license_stored_name: Mapped[str | None] = mapped_column(String(255))
    license_content_type: Mapped[str | None] = mapped_column(String(100))
    license_size: Mapped[int | None] = mapped_column(Integer)
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )
