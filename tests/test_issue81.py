"""#81：要素への代入の Error の文。

左辺が要素の取り出しとして読めるときは、演算子の定義を勧めず、いつも
`cannot assign to an element; use set(a, n, v)` とする。取り出しとして読めない形
（`neg [] = 0`）では、今までどおり演算子の定義を勧める（#33）。
"""

import unittest

from support import LigTestCase, run_until_error

ELEMENT = "cannot assign to an element; use set(a, n, v)"


class ElementAssignmentTest(LigTestCase):
    def error(self, source):
        _, e = run_until_error(source)
        return e.message, e.line

    def test_element_assignment_always_suggests_set(self):
        for src in ("a[1] = 2", 'p["x"] = 1', "f(1)[0] = 2", "a[1][2] = 3", "neg [1] = 0"):
            with self.subTest(src=src):
                self.assertEqual(self.error(src), (ELEMENT, 1))

    def test_assigned_variable(self):
        self.assertEqual(self.error("a = [1]\na[0] = 2"), (ELEMENT, 2))

    def test_not_an_element_keeps_operator_suggestion(self):
        message, line = self.error("neg [] = 0")
        self.assertEqual(line, 1)
        self.assertEqual(
            message,
            "'neg' is not defined as an operator; define it first, "
            "e.g. operator neg (vec) as (x)",
        )


if __name__ == "__main__":
    unittest.main()
