from decimal import Decimal
from itertools import product

import pytest

from app.domain.enums import RequestStatus as S
from app.domain.money import format_rupees
from app.domain.policy import (
    MAX_ORDER_PAISE,
    PolicyInput,
    find_risks,
    order_limit_error,
    supplier_allowed,
)
from app.domain.scoring import Need, Offer, meets_need, rank_offers
from app.domain.state_machine import InvalidTransition, check_transition

VALID = {
    (None, S.PROCESSING),
    (S.PROCESSING, S.NEEDS_INFO),
    (S.PROCESSING, S.PENDING_APPROVAL),
    (S.PROCESSING, S.FAILED),
    (S.NEEDS_INFO, S.PROCESSING),
    (S.PENDING_APPROVAL, S.APPROVED),
    (S.PENDING_APPROVAL, S.REJECTED),
}


def offer(quote_id: int = 1, price: int = 1000, days: int = 10, rating: str = "4.0") -> Offer:
    return Offer(quote_id, quote_id, f"Supplier {quote_id}", price, days, Decimal(rating))


@pytest.mark.parametrize(("current", "target"), list(product([None, *S], S)))
def test_every_status_change(current: S | None, target: S) -> None:
    if (current, target) in VALID:
        check_transition(current, target)
    else:
        with pytest.raises(InvalidTransition):
            check_transition(current, target)


@pytest.mark.parametrize(
    ("paise", "text"),
    [
        (0, "₹0"),
        (99_900, "₹999"),
        (100_000, "₹1,000"),
        (11_96_000_00, "₹11,96,000"),
        (1_00_00_000_05, "₹1,00,00,000.05"),
    ],
)
def test_rupee_format(paise: int, text: str) -> None:
    assert format_rupees(paise) == text


def test_score_uses_the_documented_weights() -> None:
    cheap_slow, fast_costly = rank_offers([offer(1, 1000, 10, "4.0"), offer(2, 2000, 5, "5.0")])
    # 100*0.5 + 50*0.3 + 80*0.2 and 50*0.5 + 100*0.3 + 100*0.2
    assert (cheap_slow.offer.quote_id, cheap_slow.total_score) == (1, Decimal("81.00"))
    assert (fast_costly.offer.quote_id, fast_costly.total_score) == (2, Decimal("75.00"))


def test_ties_are_broken_the_same_way_every_time() -> None:
    offers = [offer(3), offer(1), offer(2)]
    assert [s.offer.quote_id for s in rank_offers(offers)] == [1, 2, 3]
    assert rank_offers(offers) == rank_offers(offers[::-1])


def test_same_day_delivery_and_no_offers() -> None:
    assert rank_offers([offer(days=0)])[0].delivery_score == 100
    assert rank_offers([]) == []


@pytest.mark.parametrize(
    ("need", "expected"),
    [
        (Need(1), True),
        (Need(1, max_unit_price_paise=1000, needed_within_days=10), True),
        (Need(1, max_unit_price_paise=999), False),
        (Need(1, needed_within_days=9), False),
    ],
)
def test_price_limit_and_deadline(need: Need, expected: bool) -> None:
    assert meets_need(offer(price=1000, days=10), need) is expected


def test_policy_limits_are_exact() -> None:
    assert supplier_allowed(offer(rating="3.0"))
    assert not supplier_allowed(offer(rating="2.9"))
    assert order_limit_error(MAX_ORDER_PAISE) is None
    assert "₹50,00,000" in order_limit_error(MAX_ORDER_PAISE + 1)


def test_no_risks_for_a_safe_order() -> None:
    assert find_risks(PolicyInput(offer(), Need(1), 1000, 2, 1000)) == []


@pytest.mark.parametrize(
    ("check", "message"),
    [
        (PolicyInput(offer(), Need(1), 1001, 2, 1000), "Over budget"),
        (PolicyInput(offer(), Need(1), 10_00_000_01, 2, 10**12), "High-value"),
        (PolicyInput(offer(), Need(1), 1000, 1, 1000), "Only one supplier"),
        (PolicyInput(offer(rating="3.4"), Need(1), 1000, 2, 1000), "Low supplier rating"),
        (PolicyInput(offer(days=7), Need(1, None, 7), 1000, 2, 1000), "last acceptable day"),
    ],
)
def test_each_risk_is_reported(check: PolicyInput, message: str) -> None:
    risks = find_risks(check)
    assert len(risks) == 1
    assert message in risks[0]
