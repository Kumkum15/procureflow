"""Company purchasing rules. Limits block a request; risks are shown to the manager."""

from dataclasses import dataclass
from decimal import Decimal

from app.domain.money import format_rupees
from app.domain.scoring import Need, Offer

MIN_SUPPLIER_RATING = Decimal("3.0")
MAX_ORDER_PAISE = 50_00_000 * 100

HIGH_VALUE_PAISE = 10_00_000 * 100
LOW_RATING = Decimal("3.5")
MIN_COMPETING_OFFERS = 2


@dataclass(frozen=True)
class PolicyInput:
    offer: Offer
    need: Need
    total_paise: int
    offer_count: int
    available_budget_paise: int


def supplier_allowed(offer: Offer) -> bool:
    return offer.rating >= MIN_SUPPLIER_RATING


def order_limit_error(total_paise: int) -> str | None:
    if total_paise <= MAX_ORDER_PAISE:
        return None
    return (
        f"The order total of {format_rupees(total_paise)} is above the "
        f"{format_rupees(MAX_ORDER_PAISE)} limit for one request."
    )


def find_risks(check: PolicyInput) -> list[str]:
    risks = []
    if check.total_paise > check.available_budget_paise:
        risks.append(
            f"Over budget: the order costs {format_rupees(check.total_paise)} but only "
            f"{format_rupees(check.available_budget_paise)} is available."
        )
    if check.total_paise > HIGH_VALUE_PAISE:
        risks.append(f"High-value order: above {format_rupees(HIGH_VALUE_PAISE)}.")
    if check.offer_count < MIN_COMPETING_OFFERS:
        risks.append("Only one supplier met the requirements, so there was no price comparison.")
    if check.offer.rating < LOW_RATING:
        risks.append(f"Low supplier rating: {check.offer.rating} out of 5.")
    if check.offer.delivery_days == check.need.needed_within_days:
        risks.append("Delivery is due on the last acceptable day, with no room for delay.")
    return risks
