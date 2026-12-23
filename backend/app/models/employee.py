from datetime import date

from sqlalchemy import CheckConstraint, Date, ForeignKey, String
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin

OPERATION_TYPES = (
    "INBOUND",
    "SAMPLE",
    "ISSUE_RAW",
    "ISSUE_INNER",
    "ISSUE_OUTER",
    "RETURN",
    "EXPIRE",
    "INITIAL_STOCK",
)
OPERATION_TYPE_ORDER = {value: index for index, value in enumerate(OPERATION_TYPES)}
OPERATION_TYPE_SQL = (
    "('INBOUND', 'SAMPLE', 'ISSUE_RAW', 'ISSUE_INNER', 'ISSUE_OUTER', "
    "'RETURN', 'EXPIRE', 'INITIAL_STOCK')"
)


class Employee(TimestampMixin, Base):
    __tablename__ = "employees"
    __table_args__ = (
        CheckConstraint("length(trim(name)) > 0", name="name_not_blank"),
        CheckConstraint(
            "leave_date IS NULL OR leave_date >= hire_date",
            name="valid_employment_period",
        ),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(100), nullable=False)
    employee_no: Mapped[str | None] = mapped_column(String(50), unique=True)
    position: Mapped[str | None] = mapped_column(String(100))
    hire_date: Mapped[date] = mapped_column(Date, nullable=False)
    leave_date: Mapped[date | None] = mapped_column(Date)
    remark: Mapped[str | None] = mapped_column(String(500))

    operations: Mapped[list["EmployeeOperation"]] = relationship(
        back_populates="employee",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    @property
    def responsible_operations(self) -> list[str]:
        return sorted(
            {operation.operation_type for operation in self.operations},
            key=lambda value: OPERATION_TYPE_ORDER.get(value, len(OPERATION_TYPE_ORDER)),
        )


class EmployeeOperation(Base):
    __tablename__ = "employee_operations"
    __table_args__ = (
        CheckConstraint(
            f"operation_type IN {OPERATION_TYPE_SQL}",
            name="employee_operation_type_valid",
        ),
    )

    employee_id: Mapped[int] = mapped_column(
        ForeignKey("employees.id", ondelete="CASCADE"), primary_key=True
    )
    operation_type: Mapped[str] = mapped_column(String(30), primary_key=True)

    employee: Mapped[Employee] = relationship(back_populates="operations")


class OperationOperatorDefault(TimestampMixin, Base):
    __tablename__ = "operation_operator_defaults"
    __table_args__ = (
        CheckConstraint(
            f"operation_type IN {OPERATION_TYPE_SQL}",
            name="operation_type_valid",
        ),
    )

    operation_type: Mapped[str] = mapped_column(String(30), primary_key=True)
    employee_id: Mapped[int | None] = mapped_column(
        ForeignKey("employees.id", ondelete="SET NULL"), nullable=True
    )

    employee: Mapped[Employee | None] = relationship()
