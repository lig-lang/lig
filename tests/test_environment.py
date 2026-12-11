import sys
import unittest


class EnvironmentTest(unittest.TestCase):
    def test_python_is_3_15(self):
        # AGENTS.md: CPython 3.15 で書く
        self.assertEqual(sys.version_info[:2], (3, 15))
        self.assertEqual(sys.implementation.name, "cpython")


if __name__ == "__main__":
    unittest.main()
