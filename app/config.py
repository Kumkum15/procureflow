from functools import lru_cache

from pydantic import Field, SecretStr
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    redis_url: str
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=30, ge=1, le=60)
    cookie_secure: bool = True
    seed_demo_password: SecretStr = Field(min_length=12)


@lru_cache
def get_settings() -> Settings:
    return Settings()
