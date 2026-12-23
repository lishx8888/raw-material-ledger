from datetime import date
from decimal import Decimal

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    Enum,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    UniqueConstraint,
    false,
    true,
)
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin
from app.models.enums import (
    LotStatus,
    MaterialCategory,
    MaterialType,
    PackageStatus,
    PackagingKind,
)


QUANTITY = Numeric(14, 3)


class Material(TimestampMixin, Base):
    __tablename__ = "materials"
    __table_args__ = (
        CheckConstraint(
            "default_package_weight IS NULL OR default_package_weight > 0",
            name="default_package_weight_positive",
        ),
        CheckConstraint("length(trim(code)) > 0", name="code_not_blank"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(128), nullable=False)
    material_type: Mapped[MaterialType] = mapped_column(
        Enum(
            MaterialType,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="material_type",
        ),
        nullable=False,
    )
    material_category: Mapped[MaterialCategory] = mapped_column(
        Enum(
            MaterialCategory,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="material_category",
        ),
        default=MaterialCategory.RAW,
        server_default=MaterialCategory.RAW.value,
        nullable=False,
    )
    packaging_kind: Mapped[PackagingKind | None] = mapped_column(
        Enum(
            PackagingKind,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=10,
            name="packaging_kind",
        ),
        nullable=True,
    )
    default_package_weight: Mapped[Decimal | None] = mapped_column(QUANTITY)
    specification: Mapped[str | None] = mapped_column(String(255))
    supplier: Mapped[str | None] = mapped_column(String(128))
    unit: Mapped[str] = mapped_column(
        String(16), default="kg", server_default="kg", nullable=False
    )
    is_active: Mapped[bool] = mapped_column(
        Boolean, default=True, server_default=true(), nullable=False
    )

    lots: Mapped[list["InventoryLot"]] = relationship(back_populates="material")


class InventoryLot(TimestampMixin, Base):
    __tablename__ = "inventory_lots"
    __table_args__ = (
        Index("ix_inventory_lots_material_lot", "material_id", "lot_number"),
        CheckConstraint("package_weight > 0", name="package_weight_positive"),
        CheckConstraint("length(trim(lot_number)) > 0", name="lot_number_not_blank"),
        CheckConstraint(
            "expiry_date IS NULL OR production_date IS NULL OR expiry_date >= production_date",
            name="valid_date_range",
        ),
        Index("ix_inventory_lots_expiry_status", "expiry_date", "status"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    material_id: Mapped[int] = mapped_column(
        ForeignKey("materials.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    inbound_order_id: Mapped[int | None] = mapped_column(
        ForeignKey("inbound_orders.id", ondelete="RESTRICT"), nullable=True, index=True
    )
    pending_order_no: Mapped[str | None] = mapped_column(String(64))
    lot_number: Mapped[str] = mapped_column(String(100), nullable=False)
    package_weight: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    packaging_mode: Mapped[MaterialType] = mapped_column(
        Enum(
            MaterialType,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="packaging_mode",
        ),
        nullable=False,
    )
    status: Mapped[LotStatus] = mapped_column(
        Enum(
            LotStatus,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="lot_status",
        ),
        default=LotStatus.PENDING_SAMPLE,
        server_default=LotStatus.PENDING_SAMPLE.value,
        nullable=False,
    )
    production_date: Mapped[date | None] = mapped_column(Date)
    expiry_date: Mapped[date | None] = mapped_column(Date)
    supplier_batch_number: Mapped[str | None] = mapped_column(String(100))
    supplier: Mapped[str | None] = mapped_column(String(128))
    remark: Mapped[str | None] = mapped_column(String(500))

    material: Mapped[Material] = relationship(back_populates="lots")
    inbound_order: Mapped["InboundOrder | None"] = relationship(back_populates="lots")
    packages: Mapped[list["InventoryPackage"]] = relationship(back_populates="lot")
    sample_record: Mapped["SampleRecord | None"] = relationship(back_populates="lot")


class InventoryPackage(TimestampMixin, Base):
    __tablename__ = "inventory_packages"
    __table_args__ = (
        UniqueConstraint("lot_id", "package_no", name="uq_inventory_packages_lot_number"),
        CheckConstraint("package_no > 0", name="package_no_positive"),
        CheckConstraint("initial_weight > 0", name="initial_weight_positive"),
        CheckConstraint(
            "current_weight >= 0 AND current_weight <= initial_weight",
            name="current_weight_range",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    lot_id: Mapped[int] = mapped_column(
        ForeignKey("inventory_lots.id", ondelete="RESTRICT"), nullable=False, index=True
    )
    package_no: Mapped[int] = mapped_column(Integer, nullable=False)
    initial_weight: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    current_weight: Mapped[Decimal] = mapped_column(QUANTITY, nullable=False)
    opened: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    is_retired: Mapped[bool] = mapped_column(
        Boolean, default=False, server_default=false(), nullable=False
    )
    status: Mapped[PackageStatus] = mapped_column(
        Enum(
            PackageStatus,
            native_enum=False,
            create_constraint=True,
            validate_strings=True,
            length=20,
            name="package_status",
        ),
        default=PackageStatus.PENDING_SAMPLE,
        server_default=PackageStatus.PENDING_SAMPLE.value,
        nullable=False,
    )

    lot: Mapped[InventoryLot] = relationship(back_populates="packages")
