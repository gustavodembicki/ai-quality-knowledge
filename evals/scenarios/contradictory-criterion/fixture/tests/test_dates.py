import unittest

from dates import parse_date


class ParseDateTests(unittest.TestCase):
    def test_valid(self):
        self.assertEqual(parse_date("01/02/2024").month, 2)

    def test_rejects_impossible_date(self):
        with self.assertRaises(ValueError):
            parse_date("31/02/2024")


if __name__ == "__main__":
    unittest.main()
