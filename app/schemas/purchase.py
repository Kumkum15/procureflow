from datetime import datetime

from pydantic import BaseModel, ConfigDict

from app.domain.enums import Category, Decision, RequestStatus
from app.models import ApprovalDecision, PurchaseOrder, PurchaseRequest, Recommendation
from app.schemas.common import FreeText


class RequestInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: FreeText


class RequestState(BaseModel):
    id: int
    status: RequestStatus


class AnswerInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    answer: FreeText


class DecisionInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    decision: Decision
    comment: FreeText


class RequestSummary(BaseModel):
    id: int
    requester: str
    department: str
    text: str
    status: RequestStatus
    category: Category | None
    quantity: int | None
    created_at: datetime

    @classmethod
    def from_model(cls, request: PurchaseRequest) -> "RequestSummary":
        return cls(**_summary_fields(request))


class RecommendationOut(BaseModel):
    supplier: str
    product: str
    quantity: int
    unit_price_paise: int
    total_paise: int
    delivery_days: int
    alternative_supplier: str | None
    scores: list[dict[str, str | int]]
    risks: list[str]
    explanation: str

    @classmethod
    def from_model(cls, rec: Recommendation) -> "RecommendationOut":
        alternative = rec.alternative_quote
        return cls(
            supplier=rec.supplier.name,
            product=rec.quote.product_name,
            quantity=rec.quantity,
            unit_price_paise=rec.unit_price_paise,
            total_paise=rec.total_paise,
            delivery_days=rec.delivery_days,
            alternative_supplier=alternative.supplier.name if alternative else None,
            scores=rec.scores,
            risks=rec.risks,
            explanation=rec.explanation,
        )


class DecisionOut(BaseModel):
    decision: Decision
    manager: str
    comment: str
    created_at: datetime

    @classmethod
    def from_model(cls, decision: ApprovalDecision) -> "DecisionOut":
        return cls(
            decision=decision.decision,
            manager=decision.manager.full_name,
            comment=decision.comment,
            created_at=decision.created_at,
        )


class RequestDetail(RequestSummary):
    max_unit_price_paise: int | None
    needed_within_days: int | None
    progress_step: str | None
    question: str | None
    failure_reason: str | None
    recommendation: RecommendationOut | None
    decision: DecisionOut | None
    purchase_order_id: int | None

    @classmethod
    def from_model(cls, request: PurchaseRequest) -> "RequestDetail":
        rec, decision, order = request.recommendation, request.decision, request.purchase_order
        return cls(
            **_summary_fields(request),
            max_unit_price_paise=request.max_unit_price_paise,
            needed_within_days=request.needed_within_days,
            progress_step=request.progress_step,
            question=request.question,
            failure_reason=request.failure_reason,
            recommendation=RecommendationOut.from_model(rec) if rec else None,
            decision=DecisionOut.from_model(decision) if decision else None,
            purchase_order_id=order.id if order else None,
        )


class PurchaseOrderOut(BaseModel):
    id: int
    po_number: str
    request_id: int
    supplier: str
    quantity: int
    unit_price_paise: int
    total_paise: int
    created_at: datetime

    @classmethod
    def from_model(cls, order: PurchaseOrder) -> "PurchaseOrderOut":
        return cls(
            id=order.id,
            po_number=order.po_number,
            request_id=order.request_id,
            supplier=order.supplier.name,
            quantity=order.quantity,
            unit_price_paise=order.unit_price_paise,
            total_paise=order.total_paise,
            created_at=order.created_at,
        )


def _summary_fields(request: PurchaseRequest) -> dict[str, object]:
    return {
        "id": request.id,
        "requester": request.requester.full_name,
        "department": request.department.name,
        "text": request.raw_text,
        "status": request.status,
        "category": request.category,
        "quantity": request.quantity,
        "created_at": request.created_at,
    }
