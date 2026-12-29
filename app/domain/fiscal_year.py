from datetime import date

FIRST_MONTH = 4


def fiscal_year(day: date) -> int:
    """Return the year in which the Indian fiscal year (April to March) began."""
    return day.year if day.month >= FIRST_MONTH else day.year - 1
