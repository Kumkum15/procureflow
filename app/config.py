from functools import lru_cache
from typing import Literal, Self

from pydantic import Field, SecretStr, model_validator
from pydantic_settings import BaseSettings


class Settings(BaseSettings):
    database_url: str
    redis_url: str
    jwt_secret: SecretStr = Field(min_length=32)
    access_token_minutes: int = Field(default=30, ge=1, le=60)
    cookie_secure: bool = True
    seed_demo_password: SecretStr = Field(min_length=12)
    login_limit_per_minute: int = Field(default=10, ge=1)
    ai_limit_per_minute: int = Field(default=10, ge=1)
    cache_enabled: bool = True
    llm_provider: Literal["mock", "openai"] = "mock"
    openai_api_key: SecretStr = SecretStr("")
    openai_model: str = "gpt-6-luna"

    @model_validator(mode="after")
    def _provider_needs_key(self) -> Self:
        if self.llm_provider == "openai" and not self.openai_api_key.get_secret_value():
            raise ValueError("OPENAI_API_KEY is required when LLM_PROVIDER=openai")
        return self


@lru_cache
def get_settings() -> Settings:
    return Settings()
