def apply_discount(total_cents, percent):
    """Return the total after a percentage discount, in cents."""
    if not 0 <= percent <= 100:
        raise ValueError(f"invalid percent: {percent}")
    return total_cents - total_cents * percent // 100
