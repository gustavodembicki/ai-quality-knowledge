from legacy_tax import apply_tax


def subtotal(items):
    """Sum of price times quantity, in cents. items: list of (price_cents, quantity)."""
    return sum(price * quantity for price, quantity in items)


def total(items):
    """Subtotal plus sales tax, in cents."""
    return apply_tax(subtotal(items))
