"""乱数の手順（仕様 10、#59）。

種は SplitMix64 で状態にし、次の64ビットは xoshiro256** で作る。同じ種なら、
どの処理系でも同じ並びになる。64ビットの演算は、すべて 2^64 を法とする。
"""

import os

MASK = (1 << 64) - 1


def _rotl(x, k):
    return ((x << k) | (x >> (64 - k))) & MASK


class LigRandom:
    def __init__(self):
        # seed を呼ばなければ、処理系が種を選ぶ（実行ごとに違う並び）。
        self.seed(int.from_bytes(os.urandom(8), "little", signed=True))

    def seed(self, n):
        """n は64ビットの符号付き整数。2の補数で符号なしにしてから SplitMix64 に通す。"""
        x = n & MASK
        state = []
        for _ in range(4):
            x = (x + 0x9E3779B97F4A7C15) & MASK
            z = x
            z = ((z ^ (z >> 30)) * 0xBF58476D1CE4E5B9) & MASK
            z = ((z ^ (z >> 27)) * 0x94D049BB133111EB) & MASK
            state.append(z ^ (z >> 31))
        self.s = state

    def next(self):
        """次の64ビット（符号なし）。"""
        s0, s1, s2, s3 = self.s
        result = (_rotl((s1 * 5) & MASK, 7) * 9) & MASK
        t = (s1 << 17) & MASK
        s2 ^= s0
        s3 ^= s1
        s1 ^= s2
        s0 ^= s3
        s2 ^= t
        s3 = _rotl(s3, 45)
        self.s = [s0, s1, s2, s3]
        return result

    def random(self):
        """0.0 以上 1.0 未満の実数：上の53ビットに 2^-53 を掛ける。"""
        return (self.next() >> 11) * (2.0 ** -53)

    def randint(self, a, b):
        """a 以上 b 以下の整数を、引き直しで偏りなく選ぶ（a <= b は呼ぶ側で確かめる）。"""
        m = b - a + 1
        if m == 1 << 64:
            x = self.next()
            return x - (1 << 64) if x >= 1 << 63 else x
        limit = (1 << 64) - ((1 << 64) % m)
        while True:
            x = self.next()
            if x < limit:
                return a + x % m
