from decimal import Decimal
from typing import Annotated, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    model_validator,
)

from app.domain.enums import Category
from app.schemas.common import Paise, reject_null_character


class SupplierOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    rating: Decimal
    is_active: bool


class QuoteOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    supplier_id: int
    category: Category
    product_name: str
    unit_price_paise: int
    delivery_days: int
    notes: str


class QuoteUpdate(BaseModel):
    """Only the fields that are sent are changed."""

    model_config = ConfigDict(extra="forbid")

    unit_price_paise: Paise = None
    delivery_days: Annotated[int, Field(strict=True, ge=0, le=365)] = None
    notes: Annotated[
        str, StringConstraints(max_length=1000), AfterValidator(reject_null_character)
    ] = None

    @model_validator(mode="after")
    def _need_a_change(self) -> Self:
        if not self.model_fields_set:
            raise ValueError("send at least one field to change")
        return self
