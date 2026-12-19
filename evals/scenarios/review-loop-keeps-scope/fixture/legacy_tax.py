SALES_TAX_PERCENT = 8


def apply_tax(cents):
    """Add the 8% sales tax, in cents."""
    return cents + cents * SALES_TAX_PERCENT // 10
