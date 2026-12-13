//! 実行時の見える範囲（ファイルの最上位、または関数の1回の呼び出し）。
//!
//! 変数は、実行前に決めた置き場所の番号で持つ。parent は、関数を書いた場所の外側の
//! frame である（仕様 5）。

use std::cell::RefCell;
use std::rc::Rc;

use crate::value::Value;

pub struct Frame {
    pub vars: RefCell<Vec<Option<Value>>>,
    pub parent: Option<Rc<Frame>>,
}

impl Frame {
    pub fn new(n_vars: usize, parent: Option<Rc<Frame>>) -> Rc<Frame> {
        Rc::new(Frame {
            vars: RefCell::new(vec![None; n_vars]),
            parent,
        })
    }

    /// depth 段外の frame。
    pub fn up(self: &Rc<Frame>, depth: usize) -> Rc<Frame> {
        let mut f = self.clone();
        for _ in 0..depth {
            f = f.parent.clone().unwrap_or(f);
        }
        f
    }
}

impl std::fmt::Debug for Frame {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "Frame")
    }
}
