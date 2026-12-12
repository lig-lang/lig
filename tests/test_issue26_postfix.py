"""Issue #26 の判断のうち、後置きの演算子とすべての読み方を試す決まり（O1・O8・O12）。"""

import unittest

from support import LigTestCase, run_until_error
from test_cli import run_file

BOTH = (
    "operator (dec) ! as (n)\n    return n * 10\n"
    "operator (dec) ! (dec) as (a, b)\n    return a + b\n"
)


class O1PostfixDefinitionTest(LigTestCase):
    def test_sets_before_symbol(self):
        self.assertOutput("operator (vec) last as (v)\n    return v[-1]\nprint(tostr([1, 2] last))", "2\n")
        self.assertOutput("operator (str) ? as (s)\n    return s + \"?\"\nprint(\"a\" ?)", "a?\n")

    def test_one_value_definition(self):
        self.assertOutput("0 ! = 1\noperator (dec) ! as (n)\n    return n * (n - 1) !\nprint(tostr(4 !))", "24\n")

    def test_as_needs_one_name(self):
        self.assertLigError("operator (dec) ! as (a, b)\n    return 1")
        self.assertLigError("operator (dec) !\n    return 1")


class O8CandidatesTest(LigTestCase):
    def test_error_lists_all_readings(self):
        out, err = run_until_error(BOTH + "a = 1\nb = 2\nx = a ! - b")
        self.assertEqual(err.message, "'a ! - b' can be read in more than one way; add parentheses")
        self.assertEqual(err.details, ["a ! (- b)", "(a !) - b"])
        self.assertEqual(err.line, 7)

    def test_cli_output(self):
        r = run_file(BOTH + 'print("x")\nx = 1 ! - 2\n')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")
        self.assertEqual(
            r.stderr,
            "Error: '1 ! - 2' can be read in more than one way; add parentheses (line 6):\n"
            "  1 ! (- 2)\n"
            "  (1 !) - 2\n",
        )

    def test_readings_use_source_text(self):
        out, err = run_until_error(BOTH + "x = count([1, 2]) ! - 0x1F")
        self.assertEqual(err.details, ["count([1, 2]) ! (- 0x1F)", "(count([1, 2]) !) - 0x1F"])

    def test_three_readings(self):
        src = BOTH + "operator ! (dec) as (n)\n    return n\nx = 1 ! ! 2"
        out, err = run_until_error(src)
        self.assertGreaterEqual(len(err.details), 2)
        self.assertEqual(len(err.details), len(set(err.details)))

    def test_set_mismatch_does_not_count(self):
        # 読み方は構文だけで数える：集合が合わない読み方も数に入る
        src = (
            "operator (vec) ! as (v)\n    return v\n"
            "operator (dec) ! (dec) as (a, b)\n    return a + b\n"
            "x = 1 ! - 2"
        )
        out, err = run_until_error(src)
        self.assertEqual(len(err.details), 2)


class O12NoIndexOrCallAfterPostfixTest(LigTestCase):
    def test_parenthesized_right_side_is_infix(self):
        self.assertOutput(BOTH + "print(tostr(1 ! (- 2)))", "-1\n")
        self.assertOutput(
            "operator (dec) ! as (n)\n    return n\n"
            "operator (dec) ! (vec) as (a, v)\n    return a + count(v)\n"
            "print(tostr(1 ! [5, 6]))",
            "3\n",
        )

    def test_index_after_postfix_needs_parentheses(self):
        last = "operator (vec) last as (v)\n    return v[-1]\n"
        self.assertLigError(last + "x = [[1, 2]] last [0]")
        self.assertOutput(last + "print(tostr(([[1, 2]] last)[0]))", "1\n")

    def test_postfix_chain_is_allowed(self):
        self.assertOutput(BOTH + "print(tostr(1 ! !))", "100\n")


if __name__ == "__main__":
    unittest.main()
