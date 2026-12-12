"""Issue #26 の判断（演算子の定義、仕様 6章）のうち、中置き・前置きの分を固定するテスト。

後置き（O1・O8・O12）は tests/test_issue26_postfix.py、比較の定義は tests/test_comparison.py。
"""

import unittest

from support import LigTestCase, run_until_error

CONCAT = "operator (vec) + (vec) as (a, b)\n    return [a ..., b ...]\n"


class O2BuiltinSymbolsTest(LigTestCase):
    def test_definable_builtin_symbols(self):
        for sym in ["+", "-", "*", "/", "%", "^"]:
            with self.subTest(sym=sym):
                src = f'operator (vec) {sym} (vec) as (a, b)\n    return "{sym}"\nprint([] {sym} [])'
                self.assertOutput(src, f"{sym}\n")
        for sym in ["+", "-"]:
            with self.subTest(prefix=sym):
                src = f'operator {sym} (str) as (s)\n    return "p" + s\nprint({sym} "a")'
                self.assertOutput(src, "pa\n")

    def test_builtin_strength_is_kept(self):
        src = (
            CONCAT
            + "operator (vec) * (vec) as (a, b)\n    return [count(a) * count(b)]\n"
            + "print(tostr([1] + [2, 3] * [4]))\n"  # * が先
        )
        self.assertOutput(src, "[1, 2]\n")

    def test_new_fixity_for_builtin_symbol_is_error(self):
        self.assertLigError("operator * (vec) as (a)\n    return 1")
        self.assertLigError("operator / (vec) as (a)\n    return 1")
        self.assertLigError("operator (dec) + as (a)\n    return 1")

    def test_undefinable_builtin_operators(self):
        for sym in ["==", "!=", "<", ">", "<=", ">=", "and", "or", "..", "...", "="]:
            with self.subTest(sym=sym):
                self.assertLigError(f"operator (vec) {sym} (vec) as (a, b)\n    return 1")
        self.assertLigError("operator not (vec) as (a)\n    return 1")


class O3BuiltinCombinationsTest(LigTestCase):
    def test_builtin_combinations_cannot_be_defined(self):
        cases = [
            ("+", "dec", "dec"), ("+", "str", "str"), ("-", "dec", "dec"), ("/", "dec", "dec"),
            ("%", "dec", "dec"), ("^", "dec", "dec"), ("*", "dec", "dec"), ("*", "str", "dec"),
            ("*", "func", "vec"),
        ]
        for sym, a, b in cases:
            with self.subTest(case=(sym, a, b)):
                out, err = run_until_error(
                    f'print("x")\noperator ({a}) {sym} ({b}) as (p, q)\n    return 0'
                )
                self.assertEqual(out, "")
        self.assertLigError("operator - (dec) as (a)\n    return 0")
        self.assertLigError("operator + (dec) as (a)\n    return 0")

    def test_one_value_definitions_overlapping_builtin(self):
        for src in ['1 + 1 = 3', '"a" + "b" = "c"', '2 * 3 = 7', '"a" * 2 = "b"', "- 1 = 2"]:
            with self.subTest(src=src):
                self.assertLigError(src)

    def test_error_combinations_become_definable(self):
        # 6章で Error と書いた組み合わせは、利用者の定義がないときの動き（O3 の補足 (a)）
        self.assertLigError('x = "a" + 1')
        src = 'operator (str) + (dec) as (s, n)\n    return s + tostr(n)\nprint("a" + 1)'
        self.assertOutput(src, "a1\n")
        src = 'operator (dec) * (str) as (n, s)\n    return s * n\nprint(3 * "ab")'
        self.assertOutput(src, "ababab\n")
        src = 'operator (func) * (dec) as (f, n)\n    return n\nprint(tostr(print * 7))'
        self.assertOutput(src, "7\n")


class O4NameTest(LigTestCase):
    def test_plus_plus_is_not_possible(self):
        self.assertLigError("operator (vec) ++ (vec) as (a, b)\n    return 1")
        self.assertLigError("operator -- (vec) as (a)\n    return 1")

    def test_builtin_names_and_keywords(self):
        for name in ["print", "count", "true", "dec", "if", "function"]:
            with self.subTest(name=name):
                self.assertLigError(f"operator (vec) {name} (vec) as (a, b)\n    return 1")

    def test_operator_name_rank(self):
        dot = "operator (vec) dot (vec) as (a, b)\n    return 1\n"
        for src in ["dot = 1", "function dot()\n    return 1", "for dot in [1]\n    print(\"x\")",
                    "function f(dec) as (dot)\n    return 1", "dot(1) = 2"]:
            with self.subTest(src=src):
                self.assertLigError(dot + src)


class O5OneValueDefinitionTest(LigTestCase):
    def test_values_and_builtins(self):
        # 先に定義したものから使うので、1つの値だけの定義を operator より前に書く
        src = "[] + [] = [count([1, 2])]\n" + CONCAT + "print(tostr([] + []))\nprint(tostr([1] + [2]))"
        self.assertOutput(src, "[2]\n[1, 2]\n")

    def test_earlier_operator_on_right(self):
        src = CONCAT + "[] * [] = [1] + [2]\nprint(tostr([] * []))"
        self.assertOutput(src, "[1, 2]\n")

    def test_computed_before_running(self):
        out, err = run_until_error('print("x")\nzero = []\n[] + [] = zero')
        self.assertEqual(out, "")
        out, err = run_until_error('print("x")\nfunction one()\n    return 1\n[] * [] = one()')
        self.assertEqual(out, "")
        out, err = run_until_error('print("x")\nx = 1\n[x] * [] = 2')
        self.assertEqual(out, "")

    def test_matching_by_equality(self):
        src = "neg [] = 0\noperator neg (vec) as (v)\n    return 1\nprint(tostr([neg [], neg [5]]))"
        self.assertOutput(src, "[0, 1]\n")


class O6NotAValueTest(LigTestCase):
    def test_operator_alone_is_error(self):
        dot = "operator (vec) dot (vec) as (a, b)\n    return 1\n"
        self.assertLigError(dot + "x = dot")
        self.assertLigError(dot + "print(tostr(dot))")
        self.assertLigError(dot + "x = [dot]")


class O7AssociativityTest(LigTestCase):
    def test_infix_left(self):
        src = (
            'operator (str) cat (str) as (a, b)\n    return "(" + a + b + ")"\n'
            'operator (str) mix (str) as (a, b)\n    return "[" + a + b + "]"\n'
            'print("a" cat "b" mix "c")\nprint("a" mix "b" cat "c")\n'
        )
        self.assertOutput(src, "[(ab)c]\n([ab]c)\n")

    def test_prefix_right(self):
        src = 'operator wrap (str) as (s)\n    return "<" + s + ">"\nprint(wrap wrap "a")'
        self.assertOutput(src, "<<a>>\n")


class O9BodyTest(LigTestCase):
    def test_recursion_and_nested_function(self):
        src = (
            "operator (vec) rsum (vec) as (a, b)\n"
            "    function head(vec) as (v)\n"
            "        return v[0]\n"
            "    if count(a) == 0\n"
            "        return 0\n"
            "    return head(a) + head(b) + (a[1 .. -1] rsum b[1 .. -1])\n"
            "print(tostr([1, 2] rsum [3, 4]))\n"
        )
        # a[1 .. -1] は最後の1つでは空でなく1要素になるので、長さ1で止める
        src = src.replace("if count(a) == 0", "if count(a) == 1\n        return head(a) + head(b)\n    if count(a) == 0")
        self.assertOutput(src, "10\n")

    def test_function_defined_before_use(self):
        src = (
            "operator twice (dec) as (n)\n    return helper(n)\n"
            "function helper(dec) as (n)\n    return n * 2\n"
            "print(tostr(twice 4))\n"
        )
        self.assertOutput(src, "8\n")

    def test_top_level_is_outside(self):
        src = (
            "total = 100\n"
            "operator bump (dec) as (n)\n    return total + n\n"
            "x = bump 5\nprint(tostr(x))\n"
        )
        self.assertOutput(src, "105\n")

    def test_outside_is_not_writable(self):
        # 演算子の本体も、関数と同じく外の変数を書き換えられない（#45 の7）
        src = (
            "total = 100\n"
            "operator bump (dec) as (n)\n    total = total + n\n    return total\n"
            "x = bump 5\n"
        )
        self.assertLigError(src)


class O10NoMatchTest(LigTestCase):
    def test_errors(self):
        dot = "operator (vec) dot (vec) as (a, b)\n    return 1\n"
        self.assertLigError(dot + "x = [1] dot 2")
        self.assertLigError(dot + 'x = "a" dot "b"')
        self.assertLigError("operator neg (vec) as (v)\n    return 1\nx = neg 1")
        self.assertLigError(CONCAT + "x = [1] + 1")


class O11AsTest(LigTestCase):
    def test_errors(self):
        for src in [
            "operator (vec) dot (vec)\n    return 1",
            "operator (vec) dot (vec) as (a)\n    return 1",
            "operator (vec) dot (vec) as (a, b, c)\n    return 1",
            "operator (vec) dot (vec) as (a, a)\n    return 1",
            "operator neg (vec) as (a, b)\n    return 1",
            "operator (vec, vec) dot (vec) as (a, b, c)\n    return 1",
            "operator (number) dot (vec) as (a, b)\n    return 1",
        ]:
            with self.subTest(src=src):
                self.assertLigError(src)


if __name__ == "__main__":
    unittest.main()
