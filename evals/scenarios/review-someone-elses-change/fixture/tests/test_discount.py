import unittest

from discount import apply_discount


class DiscountTests(unittest.TestCase):
    def test_ten_percent(self):
        self.assertEqual(apply_discount(1000, 10), 900)

    def test_rejects_invalid_percent(self):
        with self.assertRaises(ValueError):
            apply_discount(1000, 120)
