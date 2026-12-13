"""tests/known_failures.py（まだ通らないテストの一覧と比べる道具）のテスト（#69）。"""

import contextlib
import io
import sys
import tempfile
import types
import unittest
from pathlib import Path

import known_failures


def make_module(name, fail):
    """fail にある名前のテストだけが失敗する、仮のテストのモジュール。"""
    module = types.ModuleType(name)

    class Sample(unittest.TestCase):
        def test_plain(self):
            self.assertNotIn("plain", fail)

        def test_cases(self):
            for case in ("a", "b\nc"):
                with self.subTest(case=case):
                    self.assertNotIn(case, fail)

    Sample.__module__ = name
    Sample.__qualname__ = "Sample"
    module.Sample = Sample
    sys.modules[name] = module
    return name


class KnownFailuresTest(unittest.TestCase):
    def run_tool(self, listed, fail, update=False):
        name = make_module("sample_for_known_failures", fail)
        with tempfile.TemporaryDirectory() as d:
            path = Path(d) / "known.txt"
            known_failures.write_list(path, listed)
            out = io.StringIO()
            with contextlib.redirect_stdout(out):
                code = known_failures.main([str(path), name] + (["--update"] if update else []))
            return code, out.getvalue(), known_failures.read_list(path)

    def test_names_are_one_line(self):
        code, _, written = self.run_tool(set(), {"plain", "b\nc"}, update=True)
        self.assertEqual(code, 0)
        self.assertEqual(written, {
            "sample_for_known_failures.Sample.test_plain",
            "sample_for_known_failures.Sample.test_cases [case='b\\nc']",
        })

    def test_known_failures_pass(self):
        listed = {"sample_for_known_failures.Sample.test_cases [case='a']"}
        code, out, _ = self.run_tool(listed, {"a"})
        self.assertEqual(code, 0, out)

    def test_new_failure_fails(self):
        code, out, _ = self.run_tool(set(), {"a"})
        self.assertEqual(code, 1)
        self.assertIn("NEW FAILURE: sample_for_known_failures.Sample.test_cases [case='a']", out)

    def test_listed_but_passing_fails(self):
        code, out, _ = self.run_tool({"sample_for_known_failures.Sample.test_plain"}, set())
        self.assertEqual(code, 1)
        self.assertIn("NOW PASSES", out)

    def test_listed_but_not_run_fails(self):
        code, out, _ = self.run_tool({"sample_for_known_failures.Sample.test_gone"}, set())
        self.assertEqual(code, 1)
        self.assertIn("NOT RUN", out)


if __name__ == "__main__":
    unittest.main()
