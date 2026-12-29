"""A rule-based stand-in for a real LLM: free, offline and always gives the same answer."""

import json
import re
from typing import Any

from pydantic import BaseModel

from app.agent.schemas import Explanation, ExtractedRequest
from app.domain.enums import Category

KEYWORDS = {
    "laptop": Category.LAPTOP,
    "monitor": Category.MONITOR,
    "chair": Category.OFFICE_CHAIR,
    "printer": Category.PRINTER,
}
PRICE = re.compile(r"(?:₹|\brs\.?|\binr)\s*([\d,]+(?:\.\d{1,2})?)", re.IGNORECASE)
DEADLINE = re.compile(r"(\d+)\s*(day|week|month)s?", re.IGNORECASE)
NUMBER = re.compile(r"\b\d{1,6}\b")
DAYS = {"day": 1, "week": 7, "month": 30}


class MockLLM:
    async def complete(self, instructions: str, data: str, schema: type[BaseModel]) -> str:
        facts = json.loads(data)
        if schema is ExtractedRequest:
            return json.dumps(_extract(f"{facts['request']} {facts['answer'] or ''}"))
        if schema is Explanation:
            return json.dumps({"summary": _explain(facts)})
        raise NotImplementedError(schema.__name__)


def _extract(text: str) -> dict[str, Any]:
    price = PRICE.search(text)
    deadline = DEADLINE.search(text)
    quantity = NUMBER.search(DEADLINE.sub(" ", PRICE.sub(" ", text)))
    category = next((c for word, c in KEYWORDS.items() if word in text.lower()), None)
    return {
        "category": category,
        "quantity": int(quantity.group()) if quantity else None,
        "max_unit_price_rupees": price.group(1).replace(",", "") if price else None,
        "needed_within_days": (
            int(deadline.group(1)) * DAYS[deadline.group(2).lower()] if deadline else None
        ),
    }


def _explain(facts: dict[str, Any]) -> str:
    chosen = facts["recommended"]
    return (
        f"{chosen['supplier']} has the best overall score ({chosen['total_score']} out of 100): "
        f"{chosen['unit_price']} each, delivered in {chosen['delivery_days']} days, "
        f"for a total of {facts['order_total']}."
    )
