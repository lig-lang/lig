"""Issue #21 の A（制御構文）の判断と、#22 のレビューで見つかった不具合を固定するテスト。"""

import unittest

from support import LigTestCase, run_until_error


class A1ForVariableTest(LigTestCase):
    def test_value_is_gone_after_loop(self):
        out, err = run_until_error('for x in [1, 2]\n    print(tostr(x))\nprint(tostr(x))')
        self.assertEqual(out, "1\n2\n")
        self.assertIn("no value", str(err))

    def test_value_is_gone_after_break(self):
        src = 'for x in [1, 2]\n    break\nprint(tostr(x))'
        out, err = run_until_error(src)
        self.assertIn("no value", str(err))

    def test_assign_to_for_variable_is_error_before_running(self):
        out, err = run_until_error('print("a")\nx = 1\nfor x in [1]\n    print("b")')
        self.assertEqual(out, "")
        out, err = run_until_error('print("a")\nfor x in [1]\n    x = 2')
        self.assertEqual(out, "")
        out, err = run_until_error('print("a")\nfor k:v in [1]\n    print("b")\nk = 1')
        self.assertEqual(out, "")

    def test_nested_for_with_same_name_is_error(self):
        out, err = run_until_error('print("a")\nfor i in [1]\n    for i in [2]\n        print("b")')
        self.assertEqual(out, "")
        self.assertLigError('for k:v in [1]\n    for v in [2]\n        print("b")')

    def test_sequential_for_may_reuse_name(self):
        src = "for i in [1, 2]\n    print(tostr(i))\nfor i in [3]\n    print(tostr(i))"
        self.assertOutput(src, "1\n2\n3\n")

    def test_builtin_names_cannot_be_for_variables(self):
        # #22 のレビュー：for true in [1] が通っていた（仕様 2 の名前の順番に反する）。
        for name in ["true", "false", "count", "print", "tostr", "dec", "str", "put", "exit", "and", "in"]:
            with self.subTest(name=name):
                out, err = run_until_error(f'print("a")\nfor {name} in [1]\n    print("ok")')
                self.assertEqual(out, "")
                out, err = run_until_error(f'print("a")\nfor {name}:v in [1]\n    print("ok")')
                self.assertEqual(out, "")
                out, err = run_until_error(f'print("a")\nfor k:{name} in [1]\n    print("ok")')
                self.assertEqual(out, "")

    def test_two_names_must_differ(self):
        self.assertLigError('for a:a in [1]\n    print("ok")')


class A2KeyOfUnnamedElementTest(LigTestCase):
    def test_unnamed_elements_give_numbers(self):
        src = 'for k:v in [5, "x": 6, 7]\n    print(tostr(k) + "=" + tostr(v))'
        self.assertOutput(src, "0=5\nx=6\n2=7\n")

    def test_key_types(self):
        # 名前があれば str、なければ番号（#41）
        src = 'for k:v in [5, "x": 6]\n    print(tostr(k == 0) + " " + tostr(k == "x"))'
        self.assertOutput(src, "true false\nfalse true\n")

    def test_str_gives_numbers(self):
        self.assertOutput('for k:c in "ab"\n    print(tostr(k) + c)', "0a\n1b\n")


class A3BreakNextPlaceTest(LigTestCase):
    def test_outside_loop_is_error_before_running(self):
        for word in ["break", "next"]:
            with self.subTest(word=word):
                out, err = run_until_error(f'print("a")\n{word}')
                self.assertEqual(out, "")
                out, err = run_until_error(f'print("a")\nif true\n    {word}')
                self.assertEqual(out, "")

    def test_inside_if_inside_loop(self):
        src = "for i in [1, 2, 3]\n    if i == 2\n        next\n    print(tostr(i))"
        self.assertOutput(src, "1\n3\n")


class A4BlockTest(LigTestCase):
    def test_body_on_same_line_is_error(self):
        self.assertLigError('if true print("a")')
        self.assertLigError('while false print("a")')
        self.assertLigError('for x in [1] print("a")')

    def test_empty_block_is_error(self):
        self.assertLigError('if true\nprint("a")')
        self.assertLigError("if true")
        self.assertLigError('for x in [1]\nprint("a")')

    def test_comment_only_block_is_error(self):
        self.assertLigError('if true\n    // nothing\nprint("a")')
        self.assertLigError('while false\n    /* nothing */\nprint("a")')

    def test_inconsistent_indentation_is_error(self):
        self.assertLigError('if true\n\tprint("a")\n    print("b")')
        self.assertLigError('if true\n    print("a")\n\tprint("b")')

    def test_same_indentation_string(self):
        self.assertOutput('if true\n \tprint("a")\n \tprint("b")', "a\nb\n")


class A5IterableTest(LigTestCase):
    def test_non_vec_str_is_error(self):
        for value in ["5", "true", "foo", "print"]:
            with self.subTest(value=value):
                self.assertLigError(f'for x in {value}\n    print("a")')

    def test_goes_through_value_at_start(self):
        src = (
            "v = [1, 2]\n"
            "for x in v\n"
            "    v = append(v, 9)\n"
            "    print(tostr(x))\n"
            "print(tostr(count(v)))\n"
        )
        self.assertOutput(src, "1\n2\n4\n")


if __name__ == "__main__":
    unittest.main()
