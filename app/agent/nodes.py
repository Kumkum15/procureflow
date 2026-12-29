"""Steps of the agent graph.

A step can run twice if the worker dies before its checkpoint is saved, so every database write
here is safe to repeat. Steps that wait for a person do nothing else, because LangGraph runs them
again from the start when they resume.
"""

from typing import Any, NotRequired, TypedDict

from langgraph.types import interrupt
from pydantic import TypeAdapter

from app.agent.llm.base import LLM
from app.agent.prompts import explain, extract_details, question_for
from app.agent.structured import LLMFailed
from app.db import SessionLocal
from app.domain.enums import ProgressStep
from app.services import analysis as analysis_service
from app.services import progress
from app.services.analysis import Analysis, AnalysisFailed
from app.services.suppliers import load_notes

# Plain dicts go in the checkpoint, so it does not depend on our Python classes.
ANALYSIS = TypeAdapter(Analysis)


class AgentState(TypedDict):
    request_id: int
    missing: NotRequired[list[str]]
    analysis: NotRequired[dict[str, Any]]
    explanation: NotRequired[str]
    error: NotRequired[str]


class AgentNodes:
    def __init__(self, llm: LLM) -> None:
        self._llm = llm

    async def extract(self, state: AgentState) -> dict[str, Any]:
        async with SessionLocal() as db:
            request = await progress.start_step(
                db, state["request_id"], ProgressStep.READING_REQUEST
            )
        try:
            details = await extract_details(
                self._llm, request.raw_text, request.question, request.answer
            )
        except LLMFailed as error:
            return {"error": str(error)}

        async with SessionLocal() as db:
            await progress.save_details(
                db,
                request.id,
                category=details.category,
                quantity=details.quantity,
                max_unit_price_paise=details.max_unit_price_paise,
                needed_within_days=details.needed_within_days,
            )
        missing = [name for name in ("category", "quantity") if getattr(details, name) is None]
        if missing and request.answer is not None:
            return {"error": f"The {' and '.join(missing)} is still unclear. Please start again."}
        return {"missing": missing}

    async def ask_question(self, state: AgentState) -> None:
        async with SessionLocal() as db:
            await progress.ask_question(db, state["request_id"], question_for(state["missing"]))

    async def wait_for_answer(self, state: AgentState) -> None:
        interrupt("The requester must answer the question.")

    async def analyse(self, state: AgentState) -> dict[str, Any]:
        async with SessionLocal() as db:
            request = await progress.start_step(
                db, state["request_id"], ProgressStep.COMPARING_SUPPLIERS
            )
            try:
                result = await analysis_service.analyse_request(db, request)
            except AnalysisFailed as error:
                return {"error": str(error)}
        return {"analysis": ANALYSIS.dump_python(result, mode="json")}

    async def explain(self, state: AgentState) -> dict[str, Any]:
        result = ANALYSIS.validate_python(state["analysis"])
        quote_ids = [scored.offer.quote_id for scored in result.ranked[:2]]
        async with SessionLocal() as db:
            await progress.start_step(db, state["request_id"], ProgressStep.WRITING_EXPLANATION)
            notes = await load_notes(db, quote_ids)
        try:
            return {"explanation": await explain(self._llm, result, notes)}
        except LLMFailed as error:
            return {"error": str(error)}

    async def save_recommendation(self, state: AgentState) -> None:
        result = ANALYSIS.validate_python(state["analysis"])
        async with SessionLocal() as db:
            await analysis_service.save_recommendation(
                db, state["request_id"], result, state["explanation"]
            )

    async def wait_for_manager(self, state: AgentState) -> None:
        interrupt("A manager must decide.")

    async def finish(self, state: AgentState) -> None:
        async with SessionLocal() as db:
            await progress.finish(db, state["request_id"])

    async def fail(self, state: AgentState) -> None:
        async with SessionLocal() as db:
            await analysis_service.fail_request(db, state["request_id"], state["error"])
