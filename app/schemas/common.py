from typing import Annotated

from pydantic import AfterValidator, BaseModel, Field, StringConstraints


class Page[Item](BaseModel):
    items: list[Item]
    total: int
    limit: int
    offset: int


def reject_null_character(value: str) -> str:
    # PostgreSQL text cannot store it, so without this check the user would get a 500.
    if "\x00" in value:
        raise ValueError("must not contain null characters")
    return value


FreeText = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=1000),
    AfterValidator(reject_null_character),
]
# Strict, so a price sent as 99.5 or "99" is refused instead of being converted.
Paise = Annotated[int, Field(strict=True, gt=0, le=10**12)]
