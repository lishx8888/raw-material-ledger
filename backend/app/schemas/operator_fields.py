from pydantic import Field, field_validator


class OperatorPayloadFields:
    operator_employee_id: int | None = Field(default=None, gt=0)
    operator_name: str | None = Field(default=None, max_length=100)

    @field_validator("operator_name", check_fields=False)
    @classmethod
    def normalize_operator_name(cls, value: str | None) -> str | None:
        if value is None:
            return None
        value = value.strip()
        return value or None
