"""表示幅の表（unicode/width.txt）を、Unicode の公式のデータから作る（仕様 10 の pad、#69）。

    python unicode/gen_width.py EastAsianWidth.txt DerivedGeneralCategory.txt > unicode/width.txt

幅の決まり（仕様 10、#46 C2）：

- 一般カテゴリが Mn・Me・Cf の文字は 0
- それ以外で、East Asian Width が F・W の文字は 2
- それ以外は 1

East Asian Width は、ファイルに書かれた範囲と、`# @missing:` の行で決まる既定の値
（CJK の予約された範囲は W など）を使う。一般カテゴリは、書かれていない文字を Cn
（割り当てなし）とする。表には幅が 1 でない範囲だけを書く。
"""

import hashlib
import re
import sys

LINE = re.compile(r"^([0-9A-F]{4,6})(?:\.\.([0-9A-F]{4,6}))?\s*;\s*(\w+)")
MISSING = re.compile(r"^#\s*@missing:\s*([0-9A-F]{4,6})\.\.([0-9A-F]{4,6})\s*;\s*(\w+)")
LAST = 0x10FFFF


def read_ranges(path, use_missing):
    """ファイルの (始め, 終わり, 値) を、@missing の既定、書かれた値の順に当てた表にする。"""
    data = open(path, encoding="utf-8").read()
    values = [None] * (LAST + 1)
    for line in data.splitlines():
        m = MISSING.match(line)
        if m and use_missing:
            a, b, v = int(m[1], 16), int(m[2], 16), m[3]
            for c in range(a, b + 1):
                values[c] = v
    for line in data.splitlines():
        m = LINE.match(line)
        if m:
            a = int(m[1], 16)
            b = int(m[2], 16) if m[2] else a
            for c in range(a, b + 1):
                values[c] = m[3]
    first = data.splitlines()[0].lstrip("# ").strip()
    digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
    return values, first, digest


def main(eaw_path, gc_path):
    eaw, eaw_name, eaw_sha = read_ranges(eaw_path, use_missing=True)
    gc, gc_name, gc_sha = read_ranges(gc_path, use_missing=False)
    widths = []
    for c in range(LAST + 1):
        if gc[c] in ("Mn", "Me", "Cf"):
            widths.append(0)
        elif eaw[c] in ("F", "W"):
            widths.append(2)
        else:
            widths.append(1)
    out = [
        "# 表示幅の表（仕様 10 の pad、#69）。unicode/gen_width.py で作る。手で直さない。",
        "# Python 版（lig/width.py）と Rust 版（rust/src/width.rs）が同じこの表を使う。",
        f"# 元のデータ：{eaw_name}（SHA-256 {eaw_sha}）",
        f"#           {gc_name}（SHA-256 {gc_sha}）",
        "# 1行に「始め 終わり 幅」（16進、両端を含む）。ここにない文字の幅は 1。",
    ]
    start = 0
    for c in range(1, LAST + 2):
        if c == LAST + 1 or widths[c] != widths[start]:
            if widths[start] != 1:
                out.append(f"{start:04X} {c - 1:04X} {widths[start]}")
            start = c
    sys.stdout.write("\n".join(out) + "\n")


if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2])
