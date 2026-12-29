from datetime import date, datetime, timedelta, timezone

FIRST_MONTH = 4
# India has one time zone and no daylight saving, so a fixed offset is exact.
IST = timezone(timedelta(hours=5, minutes=30))


def fiscal_year(day: date) -> int:
    """Return the year in which the Indian fiscal year (April to March) began."""
    return day.year if day.month >= FIRST_MONTH else day.year - 1


def current_fiscal_year() -> int:
    return fiscal_year(datetime.now(IST).date())
