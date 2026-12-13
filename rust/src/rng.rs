//! 乱数の手順（仕様 10、#59）。Python 版の rng.py と同じ並びを作る。
//!
//! 種は SplitMix64 で状態にし、次の64ビットは xoshiro256** で作る。同じ種なら、
//! どの処理系でも同じ並びになる。64ビットの演算は、すべて 2^64 を法とする。

use std::collections::hash_map::RandomState;
use std::hash::{BuildHasher, Hasher};

pub struct LigRandom {
    s: [u64; 4],
}

impl LigRandom {
    /// seed を呼ばなければ、処理系が種を選ぶ（実行ごとに違う並び）。
    pub fn new() -> Self {
        // RandomState は、OS の乱数で種を決める
        let mut h = RandomState::new().build_hasher();
        h.write_u64(0x6c69_6700);
        let mut r = LigRandom { s: [0; 4] };
        r.seed(h.finish() as i64);
        r
    }

    /// n は64ビットの符号付き整数。2の補数で符号なしにしてから SplitMix64 に通す。
    pub fn seed(&mut self, n: i64) {
        let mut x = n as u64;
        for slot in self.s.iter_mut() {
            x = x.wrapping_add(0x9E37_79B9_7F4A_7C15);
            let mut z = x;
            z = (z ^ (z >> 30)).wrapping_mul(0xBF58_476D_1CE4_E5B9);
            z = (z ^ (z >> 27)).wrapping_mul(0x94D0_49BB_1331_11EB);
            *slot = z ^ (z >> 31);
        }
    }

    /// 次の64ビット（符号なし）。xoshiro256**。
    pub fn next_u64(&mut self) -> u64 {
        let [mut s0, mut s1, mut s2, mut s3] = self.s;
        let result = s1.wrapping_mul(5).rotate_left(7).wrapping_mul(9);
        let t = s1 << 17;
        s2 ^= s0;
        s3 ^= s1;
        s1 ^= s2;
        s0 ^= s3;
        s2 ^= t;
        s3 = s3.rotate_left(45);
        self.s = [s0, s1, s2, s3];
        result
    }

    /// 0.0 以上 1.0 未満の実数：上の53ビットに 2^-53 を掛ける。
    pub fn random(&mut self) -> f64 {
        (self.next_u64() >> 11) as f64 * (1.0 / (1u64 << 53) as f64)
    }

    /// a 以上 b 以下の整数を、引き直しで偏りなく選ぶ（a <= b は呼ぶ側で確かめる）。
    pub fn randint(&mut self, a: i64, b: i64) -> i64 {
        let m = (b as i128 - a as i128 + 1) as u128;
        if m == 1u128 << 64 {
            return self.next_u64() as i64;
        }
        let m = m as u64;
        let limit = (1u128 << 64) - ((1u128 << 64) % m as u128);
        loop {
            let x = self.next_u64();
            if (x as u128) < limit {
                return (a as i128 + (x % m) as i128) as i64;
            }
        }
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn same_as_spec_example() {
        // 仕様 10 の例
        let mut r = LigRandom::new();
        r.seed(1);
        let v: Vec<i64> = (0..5).map(|_| r.randint(1, 100)).collect();
        assert_eq!(v, vec![58, 23, 1, 84, 72]);
        r.seed(1);
        assert_eq!(r.random(), 0.7029218331588505);
        r.seed(-1);
        let full = r.randint(i64::MIN, i64::MAX);
        r.seed(-1);
        assert_eq!(full, r.next_u64() as i64);
        // Python 版の rng.py で作った値
        assert_eq!(full, -8118546653352383224);
        r.seed(123456789);
        let v: Vec<i64> = (0..8).map(|_| r.randint(-5, 5)).collect();
        assert_eq!(v, vec![-3, 5, -3, 3, 5, 1, 2, 2]);
        assert_eq!(r.random(), 0.13963116721719293);
    }
}
