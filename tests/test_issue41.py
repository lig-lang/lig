"""Issue #41 の判断：ベクトルの要素の名前（キー）を str だけにする。"""

import unittest

from support import LigTestCase, run_io, run_until_error


class ExampleTest(LigTestCase):
    def test_issue_example(self):
        src = (
            'counts = ["the": 28, "and": 7]\n'
            'print(tostr(counts["the"]))\n'
            'point = ["x": 3, "y": 4]\n'
            'key = "x"\n'
            "print(tostr(point[key]))   // a variable holding a str also works\n"
        )
        self.assertOutput(src, "28\n3\n")


class ElementNameTest(LigTestCase):
    def test_any_str_is_a_name(self):
        self.assertShows('["日本": 1, "a b": 2, "": 3]', '["日本": 1, "a b": 2, "": 3]')
        self.assertShows('["日本": 1, "a b": 2, "": 3][""]', "3")

    def test_symbol_or_other_name_is_error(self):
        for src in ("a = [x: 3]", "a = [1: 3]", "a = [true: 3]", "a = [[]: 3]"):
            with self.subTest(src=src):
                self.assertLigError(src)

    def test_symbol_name_error_suggests_str(self):
        out, err = run_until_error("a = [x: 3]")
        self.assertIn("must be str", str(err))
        self.assertIn('"x":', str(err))

    def test_duplicate_name_is_error(self):
        self.assertLigError('a = ["x": 1, "x": 2]')
        self.assertLigError('a = ["x": 1]\nb = [a ..., "x": 2]')

    def test_names_can_be_built_like_a_dictionary(self):
        # str から名前を作れるので、名前付きのベクトルを辞書として使える
        src = (
            "counts = []\n"
            'for w in split("b a b c b a", " ")\n'
            "    found = false\n"
            "    for k:v in counts\n"
            "        if k == w\n"
            "            found = true\n"
            "    if found\n"
            "        counts = set(counts, w, counts[w] + 1)\n"
            "    else\n"
            "        counts = [counts ..., w: 1]\n"
            "print(tostr(counts))\n"
        )
        self.assertOutput(src, '["b": 3, "a": 2, "c": 1]\n')


class IndexTest(LigTestCase):
    def test_dec_is_position_and_str_is_name(self):
        self.assertShows('["x": 3, "y": 4][1]', "4")
        self.assertShows('["x": 3, "y": 4]["y"]', "4")

    def test_symbol_index_is_error(self):
        out, err = run_until_error('p = ["x": 3]\nv = p[x]')
        self.assertIn("num or str", str(err))

    def test_missing_name_is_error(self):
        self.assertLigError('v = ["x": 3]["z"]')

    def test_str_target_has_no_names(self):
        self.assertLigError('v = "abc"["a"]')


class SetTest(LigTestCase):
    def test_set_by_str_name(self):
        self.assertShows('set(["x": 1, "y": 2], "x", 5)', '["x": 5, "y": 2]')

    def test_set_by_symbol_is_error(self):
        self.assertLigError('v = set(["x": 1], x, 5)')


class ForTest(LigTestCase):
    def test_key_is_str_or_number(self):
        src = 'for k:v in [5, "x": 6]\n    print(tostr([k, v]))'
        self.assertOutput(src, '[0, 5]\n["x", 6]\n')


class NamedArgumentTest(LigTestCase):
    AREA = "function area(num, num) as (h, w)\n    return h * 10 + w\n"

    def test_str_names_match_as_names(self):
        self.assertOutput(self.AREA + 'print(tostr(area("w": 2, "h": 3)))', "32\n")
        self.assertOutput(self.AREA + 'print(tostr(area(3, "w": 2)))', "32\n")
        self.assertOutput(self.AREA + 'k = "w"\nprint(tostr(area(3, k: 2)))', "32\n")

    def test_call_with_vector_uses_str_names(self):
        self.assertOutput(self.AREA + 'print(tostr(area * ["w": 2, "h": 3]))', "32\n")

    def test_symbol_name_is_error(self):
        self.assertLigError(self.AREA + "x = area(h: 3, w: 2)")

    def test_unknown_name_is_error(self):
        self.assertLigError(self.AREA + 'x = area("h": 3, "z": 2)')


class ToStrTest(LigTestCase):
    def test_names_are_quoted_and_escaped(self):
        self.assertShows('["x": 3, "y": [1, "z": "a"]]', '["x": 3, "y": [1, "z": "a"]]')
        self.assertShows(r'["a\"b\n": 1]', r'["a\"b\n": 1]')


class IoResultTest(LigTestCase):
    def test_result_names_are_str(self):
        out = run_io('r = input()\nprint(tostr(r))\nprint(r["value"])', stdin=b"hi\n")[0]
        self.assertEqual(out, '["ok": true, "value": "hi"]\nhi\n')
        out = run_io('r = input()\nprint(tostr(r["ok"]) + " " + r["reason"])')[0]
        self.assertEqual(out, "false end of input\n")


class SymbolSetRemainsTest(LigTestCase):
    def test_undefined_name_is_still_a_symbol(self):
        self.assertOutput("a = apple\nprint(tostr(a == apple))\nprint(tostr(a))", "true\napple\n")


if __name__ == "__main__":
    unittest.main()
