"""Issue #16 の判断（ソースの BOM と、文字列の中の生の CR）を固定するテスト。"""

import unittest

from support import LigTestCase, run_until_error
from test_cli import ERROR_LINE, run_file


class BomTest(unittest.TestCase):
    def test_bom_at_file_start_is_error_that_names_bom(self):
        r = run_file(b'\xef\xbb\xbfprint("a")\n')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")
        self.assertRegex(r.stderr, ERROR_LINE.format(1))
        self.assertIn("BOM", r.stderr)
        self.assertNotIn("Traceback", r.stderr)

    def test_bom_in_source_string(self):
        out, err = run_until_error('﻿print("a")')
        self.assertEqual(out, "")
        self.assertIn("BOM", str(err))
        self.assertEqual(err.line, 1)

    def test_feff_elsewhere_in_code_is_error(self):
        out, err = run_until_error('print("a")\nx = 1﻿')
        self.assertEqual(err.line, 2)

    def test_feff_inside_string_is_allowed(self):
        r = run_file('print("a﻿b")\n')
        self.assertEqual(r.returncode, 0)
        self.assertEqual(r.stdout, "a﻿b\n")


class RawCrInStringTest(LigTestCase):
    def test_raw_cr_in_string_is_error(self):
        self.assertLigError('print("a\rb")')
        self.assertLigError('x = "\r"')

    def test_raw_cr_in_string_in_file(self):
        r = run_file(b'print("ok")\nprint("a\rb")\n')
        self.assertEqual(r.returncode, 1)
        self.assertEqual(r.stdout, "")  # 字句解析の Error なので実行前に止まる
        self.assertRegex(r.stderr, ERROR_LINE.format(2))

    def test_escaped_cr_is_allowed(self):
        self.assertOutput(r'print(tostr(count("a\rb")))', "3\n")

    def test_crlf_after_string_is_still_newline(self):
        r = run_file(b'print("a")\r\nprint("b")\r\n')
        self.assertEqual(r.returncode, 0)


if __name__ == "__main__":
    unittest.main()
