//! 実行時の見える範囲（ファイルの最上位、または関数の1回の呼び出し）。
//!
//! 変数と関数の定義は、実行前に決めた置き場所の番号で持つ。parent は、関数を書いた
//! 場所の外側の frame である（仕様 5）。

use std::cell::RefCell;
use std::rc::Rc;

use crate::compile::{FuncCode, FuncName};
use std::collections::HashMap;

use crate::value::{Key, Value, equal, keys};

/// 関数の定義の1つ。定義の文を実行した順に並ぶ。
#[derive(Clone)]
pub enum Def {
    /// `function …`。本体は、この定義をもつ frame の中で実行する。読み込んだ関数は、
    /// 定義を書いたファイルの最上位の frame を持つ（仕様 11）
    Func(Rc<FuncCode>, Option<Rc<Frame>>),
    /// `f(値…) = 式`：引数の値と、結果
    Value(Rc<[Value]>, Value),
}

/// 1つの名前の定義の並び（定義の文を実行した順）。1つの値だけの定義は、値から結果を
/// 引く辞書も持つ（docs/performance.md の 3.3節）。同じ値の定義が重なったときは、
/// 先に定義したものを使う。
///
/// ベクトルを含む引数の定義は辞書に入れず、`others` に位置を並べて `equal` で順に探す。
/// 鍵にできる引数（すべて鍵になる）は、ベクトルを含む定義と等しくなりえない。
/// 鍵にできない引数（ベクトルを含む）は、辞書の定義と等しくなりえない。そのため、
/// どちらか一方だけを探せば、先に定義したものを使う決まりを保てる。
#[derive(Clone, Default)]
pub struct DefList {
    items: Vec<Def>,
    index: HashMap<Vec<Key>, usize>,
    others: Vec<usize>,
}

impl DefList {
    pub fn push(&mut self, d: Def) {
        if let Def::Value(args, _) = &d {
            let at = self.items.len();
            match keys(args) {
                Some(k) => {
                    self.index.entry(k).or_insert(at);
                }
                None => self.others.push(at),
            }
        }
        self.items.push(d);
    }

    pub fn extend(&mut self, defs: impl IntoIterator<Item = Def>) {
        for d in defs {
            self.push(d);
        }
    }

    /// 引数の値がぴったり合う、1つの値だけの定義の結果。
    pub fn find_value(&self, args: &[Value]) -> Option<&Value> {
        if self.index.is_empty() && self.others.is_empty() {
            return None;
        }
        let at = match keys(args) {
            Some(k) => *self.index.get(&k)?,
            None => *self.others.iter().find(|&&at| match &self.items[at] {
                Def::Value(values, _) => {
                    values.len() == args.len() && values.iter().zip(args).all(|(a, b)| equal(a, b))
                }
                Def::Func(..) => false,
            })?,
        };
        match &self.items[at] {
            Def::Value(_, result) => Some(result),
            Def::Func(..) => None,
        }
    }
}

impl std::ops::Deref for DefList {
    type Target = [Def];
    fn deref(&self) -> &[Def] {
        &self.items
    }
}

impl<'a> IntoIterator for &'a DefList {
    type Item = &'a Def;
    type IntoIter = std::slice::Iter<'a, Def>;
    fn into_iter(self) -> Self::IntoIter {
        self.items.iter()
    }
}

pub struct Frame {
    pub vars: RefCell<Vec<Option<Value>>>,
    pub defs: RefCell<Vec<DefList>>,
    pub parent: Option<Rc<Frame>>,
}

impl Frame {
    pub fn new(n_vars: usize, n_funcs: usize, parent: Option<Rc<Frame>>) -> Rc<Frame> {
        Rc::new(Frame {
            vars: RefCell::new(vec![None; n_vars]),
            defs: RefCell::new(vec![DefList::default(); n_funcs]),
            parent,
        })
    }

    /// 変数の置き場所を、作ったベクトルのまま使う。
    pub fn with_vars(
        vars: Vec<Option<Value>>,
        n_funcs: usize,
        parent: Option<Rc<Frame>>,
    ) -> Rc<Frame> {
        Rc::new(Frame {
            vars: RefCell::new(vars),
            defs: RefCell::new(vec![DefList::default(); n_funcs]),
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
    /// 引数の値がぴったり合う、1つの値だけの定義の結果。内側の範囲から順に探す。
    pub fn find_value(&self, args: &[Value]) -> Option<Value> {
        for &(up, slot) in &self.name.chain {
            let f = self.frame.up(up);
            if let Some(v) = f.defs.borrow()[slot].find_value(args) {
                return Some(v.clone());
            }
        }
        None
    }

    /// 集合で受ける定義を、内側の範囲から順に、それぞれ定義した順に見て、fits に合う
    /// 最初のものを返す。定義を実行した frame も返す（`function` の本体の外側になる）。
    /// 本体を実行すると定義が増えることがあるので、ここでは借りを返してから戻る。
    pub fn choose(&self, fits: impl Fn(&FuncCode) -> bool) -> Option<(Rc<FuncCode>, Rc<Frame>)> {
        for &(up, slot) in &self.name.chain {
            let f = self.frame.up(up);
            let defs = f.defs.borrow();
            for d in &defs[slot] {
                if let Def::Func(code, home) = d
                    && fits(code)
                {
                    let home = home.clone().unwrap_or_else(|| f.clone());
                    return Some((code.clone(), home));
                }
            }
        }
        None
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

/// 関数の呼び出しが終わった frame を、輪になった参照だけで残っているなら空にする。
///
/// frame の変数が、その frame で見つけた関数（`alias = size` など）を持つと、
/// frame → 関数の値 → frame の輪ができ、Rc だけでは解放されない。そこで、
/// 呼び出しの終わりに、この frame から届く値（ベクトル・関数の値・この frame の中で
/// 作った frame）を数え、どれも外から指されていなければ、変数と定義を空にして輪を切る。
/// 外から指されている（関数の値を返した、など）ときは何もしない。
///
/// この frame の外側の frame は調べない。調べない値から指されていれば「外から指されて
/// いる」と数えるので、まだ使う frame を空にすることはない。
pub fn release_if_unreachable(frame: Rc<Frame>) {
    if Rc::strong_count(&frame) == 1 {
        return; // 輪はない。このまま手放せば解放される
    }
    let mut g = Graph::default();
    let root = frame.clone();
    g.node(Node::Frame(frame), &root);
    let mut i = 0;
    while i < g.nodes.len() {
        g.expand(i, &root);
        i += 1;
    }
    let n = g.nodes.len();
    let mut internal = vec![0usize; n];
    for edges in &g.edges {
        for &to in edges {
            internal[to] += 1;
        }
    }
    let mut alive = vec![false; n];
    let mut stack: Vec<usize> = Vec::new();
    for k in 0..n {
        // root は、この関数の引数と root の分の2つを除く。ほかは調べるときに写した分を除く
        let extra = if k == 0 { 2 } else { 1 };
        if g.strong(k) > internal[k] + extra {
            alive[k] = true;
            stack.push(k);
        }
    }
    while let Some(k) = stack.pop() {
        for &to in &g.edges[k] {
            if !alive[to] {
                alive[to] = true;
                stack.push(to);
            }
        }
    }
    if alive[0] {
        return;
    }
    // 借りを返してから手放す（手放すときに、ほかの frame を借りることがある）
    let mut vars = Vec::new();
    let mut defs = Vec::new();
    for (k, node) in g.nodes.iter().enumerate() {
        if let (false, Node::Frame(f)) = (alive[k], node) {
            vars.push(std::mem::take(&mut *f.vars.borrow_mut()));
            defs.push(std::mem::take(&mut *f.defs.borrow_mut()));
        }
    }
    drop(g);
    drop(vars);
    drop(defs);
}

enum Node {
    Frame(Rc<Frame>),
    Vec(Rc<crate::value::VecData>),
    Func(Rc<FuncRef>),
    Args(Rc<[Value]>),
}

#[derive(Default)]
struct Graph {
    nodes: Vec<Node>,
    edges: Vec<Vec<usize>>,
    index: std::collections::HashMap<usize, usize>,
}

impl Graph {
    fn strong(&self, k: usize) -> usize {
        match &self.nodes[k] {
            Node::Frame(r) => Rc::strong_count(r),
            Node::Vec(r) => Rc::strong_count(r),
            Node::Func(r) => Rc::strong_count(r),
            Node::Args(r) => Rc::strong_count(r),
        }
    }

    /// 値を節として足し、番号を返す。調べなくてよい値なら None。
    fn node(&mut self, node: Node, root: &Rc<Frame>) -> Option<usize> {
        let key = match &node {
            Node::Frame(r) => {
                // root と、root の中で作った frame だけを調べる
                if !inside(r, root) {
                    return None;
                }
                Rc::as_ptr(r) as *const () as usize
            }
            Node::Vec(r) => Rc::as_ptr(r) as *const () as usize,
            Node::Func(r) => Rc::as_ptr(r) as *const () as usize,
            Node::Args(r) => Rc::as_ptr(r) as *const () as usize,
        };
        if let Some(&k) = self.index.get(&key) {
            return Some(k);
        }
        let k = self.nodes.len();
        self.nodes.push(node);
        self.edges.push(Vec::new());
        self.index.insert(key, k);
        Some(k)
    }

    fn value(&mut self, v: &Value, root: &Rc<Frame>) -> Option<usize> {
        match v {
            Value::Vec(r) => self.node(Node::Vec(r.clone()), root),
            Value::Func(r) => self.node(Node::Func(r.clone()), root),
            _ => None,
        }
    }

    fn expand(&mut self, k: usize, root: &Rc<Frame>) {
        let mut out = Vec::new();
        match &self.nodes[k] {
            Node::Frame(f) => {
                let f = f.clone();
                if !Rc::ptr_eq(&f, root)
                    && let Some(p) = &f.parent
                    && let Some(to) = self.node(Node::Frame(p.clone()), root)
                {
                    out.push(to);
                }
                for v in f.vars.borrow().iter().flatten() {
                    out.extend(self.value(v, root));
                }
                for d in f.defs.borrow().iter().flatten() {
                    if let Def::Value(args, result) = d {
                        out.extend(self.node(Node::Args(args.clone()), root));
                        out.extend(self.value(result, root));
                    }
                }
            }
            Node::Vec(v) => {
                let v = v.clone();
                for item in &v.items {
                    out.extend(self.value(item, root));
                }
            }
            Node::Func(r) => {
                let frame = r.frame.clone();
                out.extend(self.node(Node::Frame(frame), root));
            }
            Node::Args(a) => {
                let a = a.clone();
                for item in a.iter() {
                    out.extend(self.value(item, root));
                }
            }
        }
        self.edges[k] = out;
    }
}

/// f が root か、root の中で作った frame（parent をたどると root に着く）か。
fn inside(f: &Rc<Frame>, root: &Rc<Frame>) -> bool {
    let mut cur = Some(f.clone());
    while let Some(c) = cur {
        if Rc::ptr_eq(&c, root) {
            return true;
        }
        cur = c.parent.clone();
    }
    false
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::compile::FuncName;

    fn func_of(frame: &Rc<Frame>) -> Value {
        Value::Func(Rc::new(FuncRef {
            frame: frame.clone(),
            name: Rc::new(FuncName {
                name: Rc::from("size"),
                depth: 0,
                chain: vec![(0, 0)],
            }),
        }))
    }

    fn vec_of(items: Vec<Value>) -> Value {
        Value::Vec(Rc::new(crate::value::VecData { items, names: None }))
    }

    #[test]
    fn value_definitions_keep_the_first_match() {
        let mut list = DefList::default();
        list.push(Def::Value(vec![Value::int(1)].into(), Value::int(10)));
        list.push(Def::Value(
            vec![Value::Num(crate::num::Num::Real(1.0))].into(),
            Value::int(20),
        ));
        list.push(Def::Value(vec![Value::int(2)].into(), Value::int(30)));
        assert!(matches!(
            list.find_value(&[Value::Num(crate::num::Num::Real(1.0))]),
            Some(Value::Num(crate::num::Num::Int(10)))
        ));
        assert!(matches!(
            list.find_value(&[Value::int(2)]),
            Some(Value::Num(crate::num::Num::Int(30)))
        ));
        assert!(list.find_value(&[Value::int(3)]).is_none());
        // ベクトルを含む引数は equal で探し、先の定義を使う
        let v =
            |items: Vec<Value>| Value::Vec(Rc::new(crate::value::VecData { items, names: None }));
        list.push(Def::Value(
            vec![v(vec![Value::int(1)])].into(),
            Value::int(40),
        ));
        list.push(Def::Value(
            vec![v(vec![Value::Num(crate::num::Num::Real(1.0))])].into(),
            Value::int(50),
        ));
        assert!(matches!(
            list.find_value(&[v(vec![Value::Num(crate::num::Num::Real(1.0))])]),
            Some(Value::Num(crate::num::Num::Int(40)))
        ));
        assert!(list.find_value(&[v(vec![Value::int(2)])]).is_none());
        assert!(list.find_value(&[Value::int(1), Value::int(1)]).is_none());
        assert_eq!(list.len(), 5);
    }

    #[test]
    fn releases_frames_kept_only_by_their_own_values() {
        // alias = size：frame → 関数の値 → frame の輪
        let f = Frame::new(2, 1, None);
        f.vars.borrow_mut()[0] = Some(vec_of(vec![func_of(&f)]));
        let weak = Rc::downgrade(&f);
        release_if_unreachable(f);
        assert!(weak.upgrade().is_none());

        // 中で作った frame（呼んだ内側の関数の frame）を通る輪
        let f = Frame::new(1, 1, None);
        let child = Frame::new(1, 1, Some(f.clone()));
        child.vars.borrow_mut()[0] = Some(func_of(&child));
        f.vars.borrow_mut()[0] = Some(func_of(&child));
        drop(child);
        let weak = Rc::downgrade(&f);
        release_if_unreachable(f);
        assert!(weak.upgrade().is_none());
    }

    #[test]
    fn keeps_frames_still_used_outside() {
        // 関数の値を返したときは、frame の中身を残す
        let f = Frame::new(1, 1, None);
        let returned = func_of(&f);
        f.vars.borrow_mut()[0] = Some(func_of(&f));
        let weak = Rc::downgrade(&f);
        release_if_unreachable(f);
        let f = weak.upgrade().unwrap();
        assert!(f.vars.borrow()[0].is_some());
        drop(returned);

        // 外のベクトルが、frame の中のベクトルを通して指しているとき
        let f = Frame::new(1, 1, None);
        let shared = vec_of(vec![func_of(&f)]);
        f.vars.borrow_mut()[0] = Some(shared.clone());
        let weak = Rc::downgrade(&f);
        release_if_unreachable(f);
        assert!(weak.upgrade().unwrap().vars.borrow()[0].is_some());
        drop(shared);
    }
}
