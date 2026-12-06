import unittest

from config import signing_key


class SigningKeyTests(unittest.TestCase):
    def test_key_comes_from_vault(self):
        self.assertTrue(signing_key().startswith("vault:"))


if __name__ == "__main__":
    unittest.main()
