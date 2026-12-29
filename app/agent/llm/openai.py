from openai import AsyncOpenAI, OpenAIError
from pydantic import BaseModel

from app.agent.llm.base import LLMUnavailable

TIMEOUT_SECONDS = 20
MAX_OUTPUT_TOKENS = 600


class OpenAILLM:
    def __init__(self, client: AsyncOpenAI, model: str) -> None:
        self._client = client
        self._model = model

    @classmethod
    def from_key(cls, api_key: str, model: str) -> "OpenAILLM":
        # The caller already retries once. SDK retries on top would multiply the cost.
        client = AsyncOpenAI(api_key=api_key, timeout=TIMEOUT_SECONDS, max_retries=0)
        return cls(client, model)

    async def complete(self, instructions: str, data: str, schema: type[BaseModel]) -> str:
        try:
            response = await self._client.responses.create(
                model=self._model,
                instructions=instructions,
                input=data,
                text={
                    "format": {
                        "type": "json_schema",
                        "name": schema.__name__,
                        "schema": schema.model_json_schema(),
                        "strict": True,
                    }
                },
                reasoning={"effort": "none"},
                max_output_tokens=MAX_OUTPUT_TOKENS,
                store=False,
            )
        except OpenAIError as error:
            raise LLMUnavailable(type(error).__name__) from error
        return response.output_text
