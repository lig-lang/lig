"""bench のプログラムと同じ計算を、Python で直接書いたもの（CPython との比べ用）。

使い方（リポジトリの最上位で）:

    python bench/run.py --command "python bench/cpython.py"

run.py は、処理系のコマンドの後ろに .lig のパスと大きさを付けて起動する。
ここでは .lig の名前で、同じ計算をする関数を選ぶ。出力は lig のプログラムと
1文字違わず同じにする（run.py が expected.txt の SHA-256 で確かめる）。
"""

import math
import sys
import threading
from pathlib import Path


def fib(n):
    def f(k):
        if k < 2:
            return k
        return f(k - 1) + f(k - 2)

    print(f(n))


def loop(n):
    total = 0
    for i in range(1, n + 1):
        total = (total + i * i) % 1000000007
    print(total)


def memo(n):
    # outer fib(k) = answer と同じく、計算した値を覚えて再帰する
    known = {}

    def f(k):
        if k < 2:
            return k
        if k in known:
            return known[k]
        answer = (f(k - 1) + f(k - 2)) % 1000000007
        known[k] = answer
        return answer

    print(f(n))


def append(n):
    v = []
    for i in range(1, n + 1):
        v.append(i)
    print(f"{len(v)} {v[-1]}")


def strcat(n):
    s = ""
    for _ in range(n):
        s = s + "ab"
    print(len(s))


def print_lines(n):
    out = sys.stdout
    for i in range(1, n + 1):
        out.write("line " + str(i) + "\n")


def sort(n):
    v = []
    x = 12345
    for _ in range(n):
        x = (x * 1103515245 + 12345) % 2147483648
        v.append(x)
    s = sorted(v)
    print(f"{s[0]} {s[-1]}")


def lookup(n):
    p = {"x": 3, "y": 4, "z": 5}
    q = [3, 4, 5]
    total = 0
    for _ in range(n):
        total = total + p["x"] * p["y"] - q[1] + q[-1]
    print(total)


def real(n):
    total = 0.0
    for i in range(1, n + 1):
        total = total + math.sqrt(i) / i
    print(f"{total:.6f}")


PROGRAMS = {
    "startup": lambda n: None,
    "fib": fib,
    "loop": loop,
    "memo": memo,
    "append": append,
    "strcat": strcat,
    "print": print_lines,
    "sort": sort,
    "lookup": lookup,
    "real": real,
}


def main():
    name = Path(sys.argv[1]).stem
    n = int(sys.argv[2]) if len(sys.argv) > 2 else 0
    # memo は大きさと同じ深さまで再帰する。lig の「少なくとも1万段」に合わせて深くする
    sys.setrecursionlimit(max(1000, n * 3 + 100))
    threading.stack_size(512 * 1024 * 1024)
    t = threading.Thread(target=PROGRAMS[name], args=(n,))
    t.start()
    t.join()


if __name__ == "__main__":
    main()
