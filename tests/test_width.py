"""表示幅の表（unicode/width.txt、#69）。Python 版と Rust 版が同じ表を使う。"""

import unittest
from pathlib import Path

from lig.width import char_width, display_width

ROOT = Path(__file__).resolve().parents[1]


class WidthTableTest(unittest.TestCase):
    def test_table_is_sorted_and_disjoint(self):
        rows = []
        for line in (ROOT / "unicode" / "width.txt").read_text(encoding="utf-8").splitlines():
            if line and not line.startswith("#"):
                a, b, w = line.split()
                rows.append((int(a, 16), int(b, 16), int(w)))
        self.assertGreater(len(rows), 400)
        for (a1, b1, _), (a2, _, _) in zip(rows, rows[1:]):
            self.assertLess(b1, a2)
        self.assertTrue(all(a <= b and w in (0, 2) for a, b, w in rows))

    def test_widths(self):
        self.assertEqual(char_width("a"), 1)
        self.assertEqual(char_width("日"), 2)
        self.assertEqual(char_width("́"), 0)  # 結合文字（Mn）
        self.assertEqual(char_width("​"), 0)  # 書式文字（Cf）
        self.assertEqual(char_width("Ａ"), 2)  # 全角の A（F）
        self.assertEqual(char_width("\U0003fffd"), 2)  # 予約された CJK の範囲（@missing で W）
        self.assertEqual(display_width("é日本"), 5)


if __name__ == "__main__":
    unittest.main()
