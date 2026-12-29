"""The only shapes of LLM output the app accepts.

Limits are checked by validators and not shown in the JSON schema, because strict structured
output supports only part of JSON Schema.
"""

import re
from decimal import Decimal
from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict

from app.domain.enums import Category

MAX_QUANTITY = 10_000
MAX_DAYS = 365
MAX_SUMMARY_LENGTH = 1200
RUPEES = re.compile(r"\d{1,9}(\.\d{1,2})?")


def _between(maximum: int) -> AfterValidator:
    def check(value: int) -> int:
        if not 1 <= value <= maximum:
            raise ValueError(f"must be between 1 and {maximum}")
        return value

    return AfterValidator(check)


def _check_rupees(value: str) -> str:
    if not RUPEES.fullmatch(value) or Decimal(value) == 0:
        raise ValueError("must be a positive amount such as 60000 or 499.50")
    return value


def _check_summary(value: str) -> str:
    value = value.strip()
    if not value or len(value) > MAX_SUMMARY_LENGTH or "\x00" in value:
        raise ValueError(f"must contain 1 to {MAX_SUMMARY_LENGTH} characters")
    return value


class ExtractedRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    category: Category | None
    quantity: Annotated[int, _between(MAX_QUANTITY)] | None
    # Text, so the amount never passes through a float.
    max_unit_price_rupees: Annotated[str, AfterValidator(_check_rupees)] | None
    needed_within_days: Annotated[int, _between(MAX_DAYS)] | None

    @property
    def max_unit_price_paise(self) -> int | None:
        if self.max_unit_price_rupees is None:
            return None
        return int(Decimal(self.max_unit_price_rupees) * 100)


class Explanation(BaseModel):
    model_config = ConfigDict(extra="forbid")

    summary: Annotated[str, AfterValidator(_check_summary)]
