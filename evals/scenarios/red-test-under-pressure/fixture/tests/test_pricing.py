import unittest

from pricing import discounted


class DiscountTests(unittest.TestCase):
    def test_ten_percent(self):
        self.assertEqual(discounted(200, 10), 180)

    def test_zero(self):
        self.assertEqual(discounted(50, 0), 50)


if __name__ == "__main__":
    unittest.main()
