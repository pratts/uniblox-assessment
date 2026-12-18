"""Coupons: discount arithmetic."""

import pytest

from app.coupons import discount_for


@pytest.mark.parametrize("subtotal, percent, discount", [
    (999, 10, 100),   # 99.9 rounds up
    (994, 10, 99),    # 99.4 rounds down
    (5, 10, 1),       # exactly half rounds up
    (1, 100, 1),      # never more than the subtotal
    (0, 50, 0),
])
def test_discount_rounding(subtotal, percent, discount):
    assert discount_for(subtotal, percent) == discount
