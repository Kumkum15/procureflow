import re
from decimal import Decimal

RUPEE_TEXT = re.compile(r"\d{1,10}(\.\d{1,2})?")


def format_rupees(paise: int) -> str:
    """Format with Indian digit grouping, e.g. 119600000 paise -> ₹11,96,000."""
    rupees, remainder = divmod(paise, 100)
    digits = str(rupees)
    head, tail = digits[:-3], digits[-3:]
    groups = []
    while head:
        groups.insert(0, head[-2:])
        head = head[:-2]
    text = "₹" + ",".join([*groups, tail])
    return f"{text}.{remainder:02d}" if remainder else text


def parse_rupees(text: str) -> int:
    """Convert typed text such as "₹59,800.50" to paise without using a float."""
    cleaned = text.replace("₹", "").replace(",", "").strip()
    if not RUPEE_TEXT.fullmatch(cleaned):
        raise ValueError("enter an amount in rupees, such as 59800 or 59800.50")
    return int(Decimal(cleaned) * 100)
