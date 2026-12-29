"""Turn a structured request into a recommendation. No LLM is involved in any decision here."""

from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.domain.enums import ProgressStep, RequestStatus
from app.domain.policy import PolicyInput, find_risks, order_limit_error, supplier_allowed
from app.domain.scoring import Need, ScoredOffer, meets_need, rank_offers
from app.models import PurchaseRequest, Recommendation
from app.services import audit
from app.services.budgets import get_current_budget
from app.services.progress import lock_request
from app.services.suppliers import load_offers


class AnalysisFailed(Exception):
    """No recommendation is possible. The message is safe to show to the user."""


@dataclass(frozen=True)
class Analysis:
    ranked: list[ScoredOffer]
    quantity: int
    total_paise: int
    risks: list[str]

    @property
    def best(self) -> ScoredOffer:
        return self.ranked[0]

    @property
    def alternative(self) -> ScoredOffer | None:
        return self.ranked[1] if len(self.ranked) > 1 else None


async def analyse_request(db: AsyncSession, request: PurchaseRequest) -> Analysis:
    if request.category is None or request.quantity is None:
        raise ValueError("The request details must be extracted before analysis")
    need = Need(request.quantity, request.max_unit_price_paise, request.needed_within_days)
    offers = await load_offers(db, request.category)
    eligible = [offer for offer in offers if supplier_allowed(offer) and meets_need(offer, need)]
    if not eligible:
        raise AnalysisFailed("No approved supplier meets the price limit and delivery deadline.")

    ranked = rank_offers(eligible)
    best = ranked[0].offer
    total_paise = need.quantity * best.unit_price_paise
    if limit_error := order_limit_error(total_paise):
        raise AnalysisFailed(limit_error)

    budget = await get_current_budget(db, request.department_id)
    available = budget.total_paise - budget.reserved_paise if budget else 0
    risks = find_risks(PolicyInput(best, need, total_paise, len(ranked), available))
    return Analysis(ranked, need.quantity, total_paise, risks)


async def save_recommendation(
    db: AsyncSession, request_id: int, analysis: Analysis, explanation: str
) -> None:
    request = await lock_request(db, request_id)
    if request.status != RequestStatus.PROCESSING:
        return  # an earlier run of this step already saved the result
    request.status = RequestStatus.PENDING_APPROVAL
    request.progress_step = ProgressStep.WAITING_FOR_MANAGER
    best, alternative = analysis.best.offer, analysis.alternative
    db.add(
        Recommendation(
            request_id=request.id,
            quote_id=best.quote_id,
            alternative_quote_id=alternative.offer.quote_id if alternative else None,
            supplier_id=best.supplier_id,
            quantity=analysis.quantity,
            unit_price_paise=best.unit_price_paise,
            total_paise=analysis.total_paise,
            delivery_days=best.delivery_days,
            scores=[_score_row(scored) for scored in analysis.ranked],
            risks=analysis.risks,
            explanation=explanation,
        )
    )
    audit.record(
        db,
        actor_id=None,
        action="recommendation_created",
        entity_type="purchase_request",
        entity_id=request.id,
        details={"supplier_id": best.supplier_id, "total_paise": analysis.total_paise},
    )
    await db.commit()


async def fail_request(db: AsyncSession, request_id: int, reason: str) -> None:
    request = await lock_request(db, request_id)
    if request.status != RequestStatus.PROCESSING:
        return  # an earlier run of this step already saved the result
    request.status = RequestStatus.FAILED
    request.progress_step = None
    request.failure_reason = reason
    audit.record(
        db,
        actor_id=None,
        action="request_failed",
        entity_type="purchase_request",
        entity_id=request.id,
        details={"reason": reason},
    )
    await db.commit()


def _score_row(scored: ScoredOffer) -> dict[str, str | int]:
    return {
        "supplier": scored.offer.supplier_name,
        "unit_price_paise": scored.offer.unit_price_paise,
        "delivery_days": scored.offer.delivery_days,
        "price_score": str(scored.price_score),
        "delivery_score": str(scored.delivery_score),
        "rating_score": str(scored.rating_score),
        "total_score": str(scored.total_score),
    }
