import json
from types import SimpleNamespace
from typing import Any

import pytest
from openai import OpenAIError
from pydantic import SecretStr, ValidationError

from app.agent.llm.base import LLMUnavailable
from app.agent.llm.factory import create_llm
from app.agent.llm.mock import MockLLM
from app.agent.llm.openai import OpenAILLM
from app.agent.schemas import Explanation, ExtractedRequest
from app.config import Settings, get_settings


@pytest.mark.parametrize(
    ("text", "answer", "expected"),
    [
        ("20 laptops under ₹60,000 each, needed in 2 weeks", None, ("laptop", 20, 6000000, 14)),
        (
            "5 chairs below Rs. 7000.50 in 10 days",
            None,
            ("office_chair", 5, 700050, 10),
        ),
        ("printers within 1 month", None, ("printer", None, None, 30)),
        ("some monitors", "12", ("monitor", 12, None, None)),
        ("a coffee machine", None, (None, None, None, None)),
    ],
)
async def test_mock_extraction(text: str, answer: str | None, expected: tuple[object, ...]) -> None:
    data = json.dumps({"request": text, "question": None, "answer": answer})
    outputs = {await MockLLM().complete("", data, ExtractedRequest) for _ in range(3)}
    assert len(outputs) == 1
    got = ExtractedRequest.model_validate_json(outputs.pop())
    assert (
        got.category, got.quantity, got.max_unit_price_paise, got.needed_within_days
    ) == expected  # fmt: skip


class FakeOpenAI:
    def __init__(self, error: Exception | None = None) -> None:
        self.sent: dict[str, Any] = {}
        self._error = error
        self.responses = SimpleNamespace(create=self._create)

    async def _create(self, **kwargs: Any) -> SimpleNamespace:
        self.sent = kwargs
        if self._error:
            raise self._error
        return SimpleNamespace(output_text='{"summary": "ok"}')


async def test_openai_request_is_strict_and_limited() -> None:
    client = FakeOpenAI()
    assert (
        await OpenAILLM(client, "m").complete("rules", "data", Explanation) == '{"summary": "ok"}'
    )
    assert (client.sent["instructions"], client.sent["input"]) == ("rules", "data")
    assert client.sent["text"]["format"]["strict"] is True
    assert client.sent["max_output_tokens"] == 600
    assert client.sent["store"] is False


@pytest.mark.parametrize("schema", [ExtractedRequest, Explanation])
def test_schemas_follow_strict_mode_rules(schema: type) -> None:
    generated = schema.model_json_schema()
    assert generated["additionalProperties"] is False
    assert set(generated["required"]) == set(generated["properties"])


async def test_openai_errors_do_not_leak_details() -> None:
    client = FakeOpenAI(OpenAIError("key sk-123 is invalid"))
    with pytest.raises(LLMUnavailable) as caught:
        await OpenAILLM(client, "m").complete("", "", Explanation)
    assert "sk-123" not in str(caught.value)


def test_provider_is_chosen_by_settings() -> None:
    settings = get_settings()
    assert isinstance(create_llm(settings), MockLLM)
    openai = settings.model_copy(
        update={"llm_provider": "openai", "openai_api_key": SecretStr("test")}
    )
    assert isinstance(create_llm(openai), OpenAILLM)


def test_openai_without_a_key_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    with pytest.raises(ValidationError, match="OPENAI_API_KEY is required"):
        Settings()
