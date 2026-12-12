"""仕様 2：名前と代入。"""

import unittest

from support import LigTestCase


class AssignmentTest(LigTestCase):
    def test_assign_evaluates_right_side(self):
        self.assertOutput("a = 1 + 2\nprint(tostr(a))", "3\n")

    def test_assign_copies_value(self):
        # b = a はその時点の値を写す。後で a を変えても b は変わらない。
        src = "a = [1, 2]\nb = a\na = set(a, 0, 9)\nprint(tostr(b))\nprint(tostr(a))"
        self.assertOutput(src, "[1, 2]\n[9, 2]\n")

    def test_reassign(self):
        self.assertOutput("a = 1\na = a + 1\nprint(tostr(a))", "2\n")

    def test_index_on_left_side_is_error(self):
        self.assertLigError("a = [1, 2]\na[1] = 7")


class NameResolutionTest(LigTestCase):
    def test_unknown_name_is_symbol(self):
        self.assertShows("hello", "hello")

    def test_symbol_equals_itself(self):
        self.assertShows("foo == foo", "true")
        self.assertShows("foo == bar", "false")

    def test_variable_used_before_assignment(self):
        # foo は左辺に来るので変数。最初の代入より前に使うと Error。
        self.assertLigError("x = foo\nfoo = 1")

    def test_builtin_name_cannot_be_variable(self):
        self.assertLigError("print = 1")
        self.assertLigError("tostr = 1")

    def test_set_name_cannot_be_variable(self):
        for name in ["dec", "str", "bool", "func", "vec", "sym"]:
            with self.subTest(name=name):
                self.assertLigError(f"{name} = 1")

    def test_names_can_contain_symbols(self):
        self.assertOutput("empty? = 1\nsave! = 2\nprint(tostr(empty? + save!))", "3\n")

    def test_name_without_spaces_is_one_name(self):
        # x+1 は1つの名前として読み、定義がなければ記号になる（仕様 6）。
        self.assertOutput("x = 5\nprint(tostr(x+1))", "x+1\n")

    def test_name_must_be_ascii(self):
        self.assertLigError("名前 = 1")

    def test_name_cannot_start_with_digit_or_sign(self):
        self.assertLigError("1a = 1")
        self.assertLigError("-a = 1")
        self.assertLigError("+a = 1")

    def test_signed_number_is_always_number(self):
        self.assertShows("-5", "-5")
        self.assertShows("+3", "3")
        self.assertShows("2 - -5", "7")


class DelimiterTest(LigTestCase):
    def test_delimiters_need_no_spaces(self):
        self.assertShows('[1,2,["x":3]]', '[1, 2, ["x": 3]]')

    def test_braces_are_reserved(self):
        self.assertLigError("a = {}")


class CommentTest(LigTestCase):
    def test_line_comment(self):
        self.assertOutput('// comment\nprint("a") // trailing\n', "a\n")

    def test_block_comment(self):
        self.assertOutput('/* one\ntwo */\nprint(/* inside */ "a")', "a\n")

    def test_comment_marks_inside_string(self):
        self.assertOutput('print("// not /* a comment */")', "// not /* a comment */\n")

    def test_unterminated_block_comment(self):
        self.assertLigError('/* never closed\nprint("a")')


if __name__ == "__main__":
    unittest.main()
