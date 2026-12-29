from datetime import date

import pytest

from app.domain.fiscal_year import fiscal_year


@pytest.mark.parametrize(
    ("day", "expected"),
    [(date(2026, 4, 1), 2026), (date(2026, 12, 31), 2026), (date(2027, 3, 31), 2026)],
)
def test_fiscal_year_runs_april_to_march(day: date, expected: int) -> None:
    assert fiscal_year(day) == expected
