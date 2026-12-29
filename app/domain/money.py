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
