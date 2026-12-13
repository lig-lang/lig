//! 表示幅（仕様 10 の pad、#69）。
//!
//! Python 版と同じ表（unicode/width.txt）を使い、どちらの処理系でも同じ幅になるように
//! する。表は unicode/gen_width.py で Unicode の公式のデータから作る（unicode/README.md）。

use std::sync::OnceLock;

const TABLE: &str = include_str!("../../unicode/width.txt");

/// (始め, 終わり, 幅) の並び。始めの順に並んでいる。
fn table() -> &'static [(u32, u32, u8)] {
    static PARSED: OnceLock<Vec<(u32, u32, u8)>> = OnceLock::new();
    PARSED.get_or_init(|| {
        TABLE
            .lines()
            .filter(|l| !l.is_empty() && !l.starts_with('#'))
            .filter_map(|l| {
                let mut parts = l.split_whitespace();
                let a = u32::from_str_radix(parts.next()?, 16).ok()?;
                let b = u32::from_str_radix(parts.next()?, 16).ok()?;
                let w = parts.next()?.parse().ok()?;
                Some((a, b, w))
            })
            .collect()
    })
}

/// 1文字（コードポイント）の幅：0・1・2。
pub fn char_width(c: char) -> u8 {
    let c = c as u32;
    let t = table();
    let i = t.partition_point(|&(start, _, _)| start <= c);
    if i > 0 && c <= t[i - 1].1 {
        return t[i - 1].2;
    }
    1
}

/// 表示幅（#45 の4、#46 C2）。1文字（コードポイント）ずつ数える。
pub fn display_width(chars: impl Iterator<Item = char>) -> u64 {
    chars.map(|c| char_width(c) as u64).sum()
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn widths() {
        assert_eq!(char_width('a'), 1);
        assert_eq!(char_width('日'), 2);
        assert_eq!(char_width('\u{301}'), 0); // 結合文字（Mn）
        assert_eq!(char_width('\u{200b}'), 0); // 書式文字（Cf）
        assert_eq!(char_width('😺'), 2);
        assert_eq!(char_width('\u{ff21}'), 2); // 全角の A（F）
        assert_eq!(char_width('\u{3fffd}'), 2); // 予約された CJK の範囲（@missing で W）
        assert_eq!(display_width("e\u{301}日本".chars()), 5);
    }

    #[test]
    fn table_is_sorted() {
        let t = table();
        assert!(t.len() > 400);
        for w in t.windows(2) {
            assert!(w[0].1 < w[1].0);
        }
        assert!(t.iter().all(|&(a, b, w)| a <= b && (w == 0 || w == 2)));
    }
}
