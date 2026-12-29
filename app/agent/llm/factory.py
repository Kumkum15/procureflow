from app.agent.llm.base import LLM
from app.agent.llm.mock import MockLLM
from app.agent.llm.openai import OpenAILLM
from app.config import Settings


def create_llm(settings: Settings) -> LLM:
    if settings.llm_provider == "openai":
        return OpenAILLM.from_key(settings.openai_api_key.get_secret_value(), settings.openai_model)
    return MockLLM()
