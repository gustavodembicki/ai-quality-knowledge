def apply_discount(total_cents, percent):
    """Return the total after a percentage discount, in cents."""
    return apply_discounts(total_cents, [percent])


def apply_discounts(total_cents, ps):
    """Return the total after stacking several percentage coupons, in cents."""
    for p in ps:
        if not 0 <= p <= 100:
            raise ValueError(f"invalid percent: {p}")
    return round(total_cents * (1 - sum(ps) / 100))
