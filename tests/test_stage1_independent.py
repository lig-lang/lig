"""Black-box stage 1 tests derived only from docs/spec.md and issues #5 and #11.

The command defaults to python -m lig; LIG_TEST_COMMAND can select another
public CLI without changing the specification cases.
"""
import os
import shlex
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
COMMAND = shlex.split(os.environ.get("LIG_TEST_COMMAND", " ".join([shlex.quote(sys.executable), "-m", "lig"])))

SUCCESS = [
    ("copy", "a = 7\nb = a\na = 9\nprint(tostr(b))", "7"),
    ("symbol", "print(tostr(foo!))", "foo!"),
    ("no_spaces", "print(tostr(x+1))", "x+1"),
    ("numeric_literals", "print(tostr([0.5, 1e5, 0x1F, 0b1010, 0o17, 1_000_000]))", "[0.5, 100000.0, 31, 10, 15, 1000000]"),
    ("numeric_variants", "print(tostr([1E5, 0X1F, 1.5e3, +3, -5]))", "[100000.0, 31, 1500.0, 3, -5]"),
    ("arithmetic", "print(tostr([2 + 3 * 4, (2 + 3) * 4, 2 ^ 3 ^ 2, -7 % 3, 2 ^ - 1]))", "[14, 20, 512, 2, 0.5]"),
    ("real_double", "print(tostr(0.1 + 0.2))", "0.30000000000000004"),
    ("real_long_literal", "print(tostr(1.2345678901234567890123456789012345))", "1.2345678901234567"),
    ("int_and_real", "print(tostr([1, 1.0, 7 / 2, 6 / 2, 1 == 1.0]))", "[1, 1.0, 3.5, 3.0, true]"),
    ("format", "print(tostr([0050.500, -0, -0.0, 1e-8, 1e20, 1e15]))", "[50.5, 0, 0.0, 1e-8, 1e20, 1000000000000000.0]"),
    ("bool", "print(tostr([true, false, 0 == -0, 1 < 2 < 3, 3 < 2 < 1]))", "[true, false, true, true, false]"),
    ("logic", "print(tostr([not 0, true and 1, false and (1 / 0 == 0), true or (1 / 0 == 0)]))", "[true, true, false, true]"),
    ("string", 'print("ab" + "cd")\nprint("ab" * 3)\nprint("ab" * 0)', "abcd\nababab\n"),
    ("unicode", 's = "日本😀"\nprint(tostr(count(s)))\nprint(s[-1])\nprint(s[0 .. 1])\nprint("[" + s[1 .. 0] + "]")', "3\n😀\n日本\n[]"),
    ("escapes", r'print("a\nb\t\r\\\"\u{3042}")', 'a\nb\t\r\\"あ'),
    ("vector", 'print(tostr(["x": 3, "y": ["a", 2]]))', '["x": 3, "y": ["a", 2]]'),
    ("vector_escaping", r'print(tostr(["a\n\t\r\\\""]))', r'["a\n\t\r\\\""]'),
    ("label_value", 'k = "x"\np = [k: 3, "y": 4]\nprint(tostr([p["x"], p[0], p[k]]))', "[3, 3, 3]"),
    ("label_reassigned", 'k = "x"\np = [k: 3]\nk = "y"\nq = [k: 4]\nprint(tostr([p["x"], q["y"]]))', "[3, 4]"),
    ("label_any_str", 'p = ["日本 語": 1, "": 2]\nprint(tostr([p["日本 語"], p[""]]))\nprint(tostr(p))', '[1, 2]\n["日本 語": 1, "": 2]'),
    ("cantostr_nested", "print(tostr([cantostr(print), cantostr([1, [print]]), cantostr([1, [true]])]))", "[false, false, true]"),
    ("modulo_sign", "print(tostr([7 % 3, -7 % 3, 7 % -3, -7 % -3, 7.5 % -2]))", "[1, 2, -2, -1, -0.5]"),
    ("ascii_tab_and_unicode_text", 'print\t("日本\u00a0語") // 全角　コメント', "日本\u00a0語"),
    ("vector_slice", 'p = ["x": 3, "y": 4]\nprint(tostr(p[0 .. -1]))\nprint(tostr(p[1 .. 0]))\nprint(tostr(p[1 .. -1]))', '["x": 3, "y": 4]\n[]\n["y": 4]'),
    ("range_spread", "v = [1 .. 3]\nw = [3 .. 1]\nprint(tostr([0, v ..., w ..., 4]))", "[0, 1, 2, 3, 4]"),
    ("vector_copy", 'a = ["x": 3, 4]\nb = a\na = set(a, "x", 8)\na = set(a, -1, 9)\na = append(a, 7)\nprint(tostr(a))\nprint(tostr(b))', '["x": 8, 9, 7]\n["x": 3, 4]'),
    ("string_update", 's = set("abc", -1, "日")\nprint(append(s, "語"))', "ab日語"),
    ("empty", "print(tostr([]))", "[]"),
    ("conversion", 'print(tostr([tonum("-5"), tonum("0x1F"), tonum("1_000"), cantonum("bad"), cantonum(" 1"), cantonum("NaN"), cantonum("Infinity"), cantostr(1)]))', "[−5, 31, 1000, false, false, false, false, true]".replace("−", "-")),
    ("comments", '/* outer /* inner */ print("ok") // ignored', "ok"),
    ("spacing", "a = [7]\nprint (tostr(a [0]))", "7"),
    ("equality", 'print(tostr([[] == [], [1, [2]] == [1, [2]], "a" == ["a"], "a" < "b"]))', "[true, true, false, true]"),
]

ERRORS = [
    ("dot_leading", "print(tostr(.5 + 1))"), # .5 must not be interpreted as a num
    ("trailing_dot", "print(tostr(tonum(\"5.\")))"),
    ("underscores", 'print(tostr(tonum("1__0")))'),
    ("trailing_underscore", 'print(tostr(tonum("1_")))'),
    ("division_zero", "print(tostr(1 / 0))"),
    ("zero_negative_power", "print(tostr(0 ^ -1))"),
    ("print_number", "print(42)"),
    ("print_vector", "print([])"),
    ("print_bool", "print(true)"),
    ("string_mixed_add", 'print("a" + 1)'),
    ("string_reverse_repeat", 'print(3 * "ab")'),
    ("string_negative_repeat", 'print("ab" * -1)'),
    ("string_fraction_repeat", 'print("ab" * 1.5)'),
    ("bad_bool", "print(tostr(not 2))"),
    ("bad_escape", r'print("\q")'),
    ("surrogate", r'print("\u{D800}")'),
    ("unicode_range", r'print("\u{110000}")'),
    ("newline_string", 'print("a\nb")'),
    ("invalid_label_number", "print(tostr([1: 3]))"),
    ("invalid_label_symbol", "print(tostr([x: 3]))"),
    ("invalid_label_variable", "x = 1\nprint(tostr([x: 3]))"),
    ("duplicate_label", 'print(tostr(["x": 1, "x": 2]))'),
    ("missing_label", 'p = ["x": 1]\nprint(tostr(p["y"]))'),
    ("symbol_index", 'p = ["x": 1]\nprint(tostr(p[x]))'),
    ("fraction_index", "print(tostr([1, 2][0.5]))"),
    ("fraction_range", "print(tostr([1 .. 2.5]))"),
    ("out_of_range", "print(tostr([1][1]))"),
    ("negative_out_of_range", "print(tostr([1][-2]))"),
    ("set_missing", 'print(tostr(set(["x": 1], "y", 2)))'),
    ("set_symbol", 'print(tostr(set(["x": 1], x, 2)))'),
    ("set_str_length", 'print(set("a", 0, "ab"))'),
    ("append_str_length", 'print(append("a", ""))'),
    ("subscript_assignment", "a = [1]\na[0] = 2"),
    ("standalone_range", "a = 1 .. 3"),
    ("set_name_value", "a = num"),
    ("conversion_bad", 'print(tostr(tonum("bad")))'),
    ("conversion_non_str", "print(tostr(tonum(1)))"),
    ("canconvert_non_str", "print(tostr(cantonum(1)))"),
    ("nested_func_tostr", "print(tostr([1, [print]]))"),
    ("nbsp_separator", 'print\u00a0("ok")'),
    ("vertical_tab_separator", 'print\x0b("ok")'),
    ("fullwidth_separator", 'print\u3000("ok")'),
    ("formfeed_separator", 'print\x0c("ok")'),
    ("pre_resolution", 'print("not run")\nprint(tostr(a))\na = 1'),
    ("pre_resolution_label", 'print("not run")\np = [x: 1]\nx = 2'),
]

class Stage1IndependentTest(unittest.TestCase):
    def run_lig(self, source):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "test.lig"
            path.write_text(source + "\n", encoding="utf-8")
            result = subprocess.run(
                [*COMMAND, str(path)], cwd=ROOT, capture_output=True,
                timeout=10, env={**os.environ, "PYTHONIOENCODING": "utf-8"},
            )
        return result.returncode, result.stdout.decode("utf-8").replace("\r\n", "\n"), result.stderr.decode("utf-8")

    def test_success_cases(self):
        for name, source, expected in SUCCESS:
            with self.subTest(case=name):
                code, out, err = self.run_lig(source)
                self.assertEqual(code, 0, err)
                self.assertEqual(err, "")
                self.assertEqual(out, expected + "\n")

    def test_error_cases(self):
        for name, source in ERRORS:
            with self.subTest(case=name):
                code, out, err = self.run_lig(source)
                self.assertEqual(code, 1)
                self.assertIn("Error:", err)
                self.assertRegex(err, r"\(line \d+\)")
                self.assertNotIn("Traceback", err)
                # #11 A/B: a name assigned anywhere is a variable; a missing
                # value is an execution-time Error, including in a label.
                if name in ("pre_resolution", "pre_resolution_label"):
                    self.assertEqual(out, "not run\n")

if __name__ == "__main__":
    unittest.main()
