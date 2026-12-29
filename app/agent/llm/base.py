from typing import Protocol

from pydantic import BaseModel


class LLMUnavailable(Exception):
    """The provider could not be reached or returned an error."""


class LLM(Protocol):
    async def complete(self, instructions: str, data: str, schema: type[BaseModel]) -> str:
        """Return JSON text that should match the schema. The caller must still validate it."""
        ...
