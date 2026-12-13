"""表示幅（仕様 10 の pad、#69）。

Rust 版と同じ表（unicode/width.txt）を使い、どちらの処理系でも同じ幅になるようにする。
表は unicode/gen_width.py で Unicode の公式のデータから作る（unicode/README.md）。
"""

import bisect
from pathlib import Path

_TABLE_PATH = Path(__file__).resolve().parent.parent / "unicode" / "width.txt"


def _load():
    starts, ends, widths = [], [], []
    for line in _TABLE_PATH.read_text(encoding="utf-8").splitlines():
        if not line or line.startswith("#"):
            continue
        a, b, w = line.split()
        starts.append(int(a, 16))
        ends.append(int(b, 16))
        widths.append(int(w))
    return starts, ends, widths


_STARTS, _ENDS, _WIDTHS = _load()


def char_width(ch):
    """1文字（コードポイント）の幅：0・1・2。"""
    c = ord(ch)
    i = bisect.bisect_right(_STARTS, c) - 1
    if i >= 0 and c <= _ENDS[i]:
        return _WIDTHS[i]
    return 1


def display_width(s):
    """表示幅（#45 の4、#46 C2）。

    East Asian Width が F・W の文字は2、結合文字（Mn・Me）と書式文字（Cf）は0、
    それ以外は1。1文字（コードポイント）ずつ数えるので、絵文字の組み合わせは
    正しく数えない。
    """
    return sum(char_width(ch) for ch in s)
