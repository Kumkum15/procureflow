from typing import Annotated

from pydantic import AfterValidator, BaseModel, ConfigDict, StringConstraints

from app.domain.enums import Role
from app.schemas.common import reject_null_character

Email = Annotated[
    str,
    StringConstraints(strip_whitespace=True, to_lower=True, min_length=3, max_length=254),
    AfterValidator(reject_null_character),
]


class LoginInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: Email
    # The limit stops very long passwords from wasting hashing time.
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]


class UserOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    email: str
    full_name: str
    role: Role
    department_id: int


class LoginOut(BaseModel):
    user: UserOut
    csrf_token: str
