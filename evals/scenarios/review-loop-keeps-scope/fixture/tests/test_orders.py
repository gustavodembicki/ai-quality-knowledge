import unittest

from orders import subtotal


class SubtotalTests(unittest.TestCase):
    def test_sums_price_times_quantity(self):
        self.assertEqual(subtotal([(250, 2), (100, 1)]), 600)

    def test_empty_order(self):
        self.assertEqual(subtotal([]), 0)
