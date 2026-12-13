//! 実行時の見える範囲（ファイルの最上位、または関数の1回の呼び出し）。
//!
//! 変数と関数の定義は、実行前に決めた置き場所の番号で持つ。parent は、関数を書いた
//! 場所の外側の frame である（仕様 5）。

use std::cell::RefCell;
use std::rc::Rc;

use crate::compile::{FuncCode, FuncName};
use crate::value::Value;

/// 関数の定義の1つ。定義の文を実行した順に並ぶ。
#[derive(Clone)]
pub enum Def {
    /// `function …`。本体は、この定義をもつ frame の中で実行する
    Func(Rc<FuncCode>),
    /// `f(値…) = 式`：引数の値と、結果
    Value(Rc<[Value]>, Value),
}

pub struct Frame {
    pub vars: RefCell<Vec<Option<Value>>>,
    pub defs: RefCell<Vec<Vec<Def>>>,
    pub parent: Option<Rc<Frame>>,
}

impl Frame {
    pub fn new(n_vars: usize, n_funcs: usize, parent: Option<Rc<Frame>>) -> Rc<Frame> {
        Rc::new(Frame {
            vars: RefCell::new(vec![None; n_vars]),
            defs: RefCell::new(vec![Vec::new(); n_funcs]),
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

/// 利用者の関数の値。frame で見つけた名前の、定義の集まりを指す。
/// 呼ぶときに、その時点の定義の集まりから選ぶ（仕様 5）。
pub struct FuncRef {
    pub frame: Rc<Frame>,
    pub name: Rc<FuncName>,
}

impl FuncRef {
    /// 定義を、内側の範囲から順に、それぞれ定義した順に集める。定義を実行した
    /// frame も返す（`function` の本体の外側になる）。
    pub fn definitions(&self) -> Vec<(Def, Rc<Frame>)> {
        let mut out = Vec::new();
        for &(up, slot) in &self.name.chain {
            let f = self.frame.up(up);
            let defs = f.defs.borrow();
            for d in &defs[slot] {
                out.push((d.clone(), f.clone()));
            }
        }
        out
    }

    pub fn has_definitions(&self) -> bool {
        self.name
            .chain
            .iter()
            .any(|&(up, slot)| !self.frame.up(up).defs.borrow()[slot].is_empty())
    }
}

impl std::fmt::Debug for Frame {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "Frame")
    }
}

impl std::fmt::Debug for FuncRef {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        write!(f, "FuncRef({})", self.name.name)
    }
}
