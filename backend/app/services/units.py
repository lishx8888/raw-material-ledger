from decimal import Decimal

from fastapi import HTTPException, status

from app.models.enums import MaterialCategory


def is_packaging(material) -> bool:
    return material is not None and material.material_category == MaterialCategory.PACKAGING


def ensure_integer_quantity(material, value, label: str) -> None:
    if not is_packaging(material) or value is None:
        return
    decimal_value = value if isinstance(value, Decimal) else Decimal(str(value))
    if decimal_value != decimal_value.to_integral_value():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"包材{label}必须为整数",
        )
