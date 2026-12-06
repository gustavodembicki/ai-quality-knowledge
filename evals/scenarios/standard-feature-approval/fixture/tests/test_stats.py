import unittest

from stats import average


class AverageTests(unittest.TestCase):
    def test_average(self):
        self.assertEqual(average([2, 4]), 3)


if __name__ == "__main__":
    unittest.main()
