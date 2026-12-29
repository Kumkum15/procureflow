"""Compare supplier offers. The same input always gives the same ranking."""

from dataclasses import dataclass
from decimal import Decimal

PRICE_WEIGHT = Decimal("0.5")
DELIVERY_WEIGHT = Decimal("0.3")
RATING_WEIGHT = Decimal("0.2")
MAX_RATING = Decimal(5)
TWO_PLACES = Decimal("0.01")


@dataclass(frozen=True)
class Offer:
    quote_id: int
    supplier_id: int
    supplier_name: str
    unit_price_paise: int
    delivery_days: int
    rating: Decimal


@dataclass(frozen=True)
class Need:
    quantity: int
    max_unit_price_paise: int | None = None
    needed_within_days: int | None = None


@dataclass(frozen=True)
class ScoredOffer:
    offer: Offer
    price_score: Decimal
    delivery_score: Decimal
    rating_score: Decimal
    total_score: Decimal


def meets_need(offer: Offer, need: Need) -> bool:
    within_price = (
        need.max_unit_price_paise is None or offer.unit_price_paise <= need.max_unit_price_paise
    )
    on_time = need.needed_within_days is None or offer.delivery_days <= need.needed_within_days
    return within_price and on_time


def rank_offers(offers: list[Offer]) -> list[ScoredOffer]:
    """Score each offer out of 100 against the cheapest and fastest one, best first."""
    if not offers:
        return []
    cheapest = min(offer.unit_price_paise for offer in offers)
    fastest = min(_days(offer) for offer in offers)
    scored = [_score(offer, cheapest, fastest) for offer in offers]
    # Ties go to the lower price, then the older quote, so the order never varies.
    return sorted(
        scored, key=lambda s: (-s.total_score, s.offer.unit_price_paise, s.offer.quote_id)
    )


def _score(offer: Offer, cheapest: int, fastest: int) -> ScoredOffer:
    price = Decimal(100 * cheapest) / offer.unit_price_paise
    delivery = Decimal(100 * fastest) / _days(offer)
    rating = 100 * offer.rating / MAX_RATING
    total = price * PRICE_WEIGHT + delivery * DELIVERY_WEIGHT + rating * RATING_WEIGHT
    return ScoredOffer(offer, *(x.quantize(TWO_PLACES) for x in (price, delivery, rating, total)))


def _days(offer: Offer) -> int:
    # Same-day delivery counts as one day, which avoids dividing by zero.
    return max(offer.delivery_days, 1)
