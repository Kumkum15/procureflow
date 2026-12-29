import logging
from collections.abc import Callable

from pydantic import BaseModel, ValidationError

from app.agent.llm.base import LLM, LLMUnavailable

logger = logging.getLogger(__name__)
MAX_ATTEMPTS = 2


class LLMFailed(Exception):
    """Both attempts failed. The message is safe to show to the user."""


async def ask_llm[Output: BaseModel](
    llm: LLM,
    instructions: str,
    data: str,
    schema: type[Output],
    check: Callable[[Output], str | None] = lambda _: None,
) -> Output:
    """Return validated output, retrying once. `check` may return a reason to refuse it."""
    message = ""
    prompt = instructions
    for _ in range(MAX_ATTEMPTS):
        try:
            output = schema.model_validate_json(await llm.complete(prompt, data, schema))
            problem = check(output)
        except LLMUnavailable as error:
            logger.warning("LLM unavailable: %s", error)
            message = "The AI service is unavailable right now. Please submit the request again."
            continue
        except ValidationError as error:
            problem = _describe(error)
        if problem is None:
            return output
        logger.warning("Rejected %s output: %s", schema.__name__, problem)
        message = "The AI gave an unusable answer. Please rephrase the request and try again."
        prompt = f"{instructions}\n\nYour previous answer was rejected: {problem}"
    raise LLMFailed(message)


def _describe(error: ValidationError) -> str:
    # Leaves out the rejected values, which may contain untrusted text.
    return "; ".join(
        f"{'.'.join(map(str, item['loc'])) or 'output'}: {item['type']}" for item in error.errors()
    )
