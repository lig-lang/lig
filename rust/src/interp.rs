//! 実行（docs/performance.md の3章・5章）。実行前に作る表は compile.rs にある。
//!
//! 動き・Error の文・行番号は Python 版の interpreter.py と同じにする。
//! - Error の行は、いちばん内側の式の節の行（Python 版の `evaluate`）、なければ文の行。
//! - 入れ子が深すぎるときは Python 版と同じ文の Error にする。正確な段数は処理系ごとに
//!   違ってよく、仕様は「少なくとも1万段までは動く」とだけ決めている（#21 の B9）。
//!
//! 段階3の途中：制御構文まで実行する。関数・演算子の定義・入出力・import を使う
//! プログラムは、「まだ実行しない」として扱う。

use std::collections::{HashMap, HashSet};
use std::io::Write;
use std::rc::Rc;

use crate::ast::Fixity;
use crate::builtins::{self, Builtin, quote_str};
use crate::compile::{
    BinOp, CElem, CIndex, CmpOp, Code, Compiled, FuncCode, Op, OpReg, Place, Stmt, Target,
};
use crate::error::{LigError, LigResult, py_repr};
use crate::frame::{Def, DefList, Frame, FuncRef};
use crate::num::{self, Num};
use crate::rng::LigRandom;
use crate::value::{LStr, Value, VecData, equal};

/// 実行の深さの上限（歩数）。式の節1つを3歩、引数のベクトルなどを1歩と数える。
/// 1万段の入れ子を十分に超えて計算でき、スタック（4 GiB）にも余裕がある。
const RECURSION_LIMIT: usize = 400_000;
const BASE_FRAMES: usize = 0;
const FRAMES_PER_NODE: usize = 3;

/// 入れ子が深すぎるとき（Python 版の RecursionError に当たる）。文の所で Error にする。
enum Fail {
    Lig(LigError),
    Deep,
    /// exit(n)：終了コード n で終わる（仕様 9）
    Exit(u8),
}

impl From<LigError> for Fail {
    fn from(e: LigError) -> Self {
        Fail::Lig(e)
    }
}

type R<T> = Result<T, Fail>;

impl Fail {
    /// 行番号がまだなければ入れる。
    fn with_line(self, line: u32) -> Fail {
        match self {
            Fail::Lig(mut e) => {
                if e.line.is_none() {
                    e.line = Some(line);
                }
                Fail::Lig(e)
            }
            deep => deep,
        }
    }
}

fn with_line(f: Fail, line: u32) -> Fail {
    f.with_line(line)
}

fn err<T>(message: impl Into<String>) -> R<T> {
    Err(Fail::Lig(LigError::new(message)))
}

/// 文を実行した結果。break・next・return は、いちばん近い受け手まで戻る。
enum Flow {
    Normal,
    Break,
    Next,
    Return(Value),
}

pub struct Interp<'a> {
    out: &'a mut dyn Write,
    /// 端末に出すときは、print のたびに出す（仕様 9、#57）
    flush_each: bool,
    /// 今実行している範囲の frame
    frame: Rc<Frame>,
    sym_names: Vec<String>,
    /// ファイルごとの実行時の状態（仕様 11）。current は今実行しているファイル
    modules: Vec<ModuleRt>,
    current: usize,
    frames: usize,
    random: LigRandom,
    /// args() が返す、起動するときに渡された引数（仕様 9）
    args: Vec<String>,
}

/// 1つのファイルの実行時の状態。
struct ModuleRt {
    /// Error に示すファイルの名前（起動したファイルは None）
    name: Option<String>,
    /// ファイルの最上位の frame。演算子の本体の外側になる（仕様 6）
    top: Rc<Frame>,
    /// 演算子の表：番号 → (記号, 置き方) と、登録した定義の並び（書いた順）
    op_keys: Vec<(String, Fixity)>,
    operators: Vec<DefList>,
    /// 読み込んだファイルの演算子の定義（import した順。仕様 11）
    imported_ops: Vec<DefList>,
    /// 直接読み込んだファイルにあるが export していない関数 → そのファイル
    not_exported: HashMap<String, String>,
    /// 最上位の関数の名前（置き場所の順）
    functions: Vec<String>,
}

/// 実行するファイル（読み込まれたファイルから、import した順。仕様 11）。
pub struct ModuleCode {
    pub name: Option<String>,
    pub compiled: Compiled,
    /// 直接読み込んだファイルの番号（import した順）
    pub imports: Vec<usize>,
    pub not_exported: HashMap<String, String>,
    /// 読み込んだ演算子のうち、語の名前で、このファイルで使えるもの
    pub imported_operator_names: HashSet<String>,
}

/// 実行の終わり方。
pub enum Finish {
    Done,
    Exit(u8),
}

impl<'a> Interp<'a> {
    pub fn new(out: &'a mut dyn Write, flush_each: bool) -> Self {
        Interp {
            out,
            flush_each,
            frame: Frame::new(0, 0, None),
            sym_names: Vec::new(),
            modules: Vec::new(),
            current: 0,
            frames: BASE_FRAMES,
            random: LigRandom::new(),
            args: Vec::new(),
        }
    }

    pub fn with_args(mut self, args: Vec<String>) -> Self {
        self.args = args;
        self
    }

    /// すべてのファイルを、並んだ順に実行する。sym_names は記号の名前の表（ファイル共通）。
    pub fn run(&mut self, modules: Vec<ModuleCode>, sym_names: Vec<String>) -> LigResult<Finish> {
        self.sym_names = sym_names;
        for (i, module) in modules.into_iter().enumerate() {
            match self.run_module(i, module) {
                Ok(()) => {}
                Err(Fail::Exit(code)) => return Ok(Finish::Exit(code)),
                Err(Fail::Lig(e)) => return Err(e),
                // 文の所で行番号付きの Error にしているので、ここには来ない
                Err(Fail::Deep) => return Err(LigError::new("the program is nested too deeply")),
            }
        }
        Ok(Finish::Done)
    }

    fn m(&self) -> &ModuleRt {
        &self.modules[self.current]
    }

    /// Error に、どのファイルの何行目かを入れる（いちばん内側で一度だけ）。
    fn locate(&self, f: Fail, line: u32) -> Fail {
        match f {
            Fail::Lig(mut e) => {
                e.locate(Some(line), self.m().name.as_deref());
                Fail::Lig(e)
            }
            Fail::Deep => {
                let mut e = LigError::at("the program is nested too deeply", line);
                e.locate(None, self.m().name.as_deref());
                Fail::Lig(e)
            }
            exit => exit,
        }
    }

    fn run_module(&mut self, index: usize, module: ModuleCode) -> R<()> {
        let compiled = module.compiled;
        // 直接読み込んだファイルが export した関数の定義を集める（仕様 11）
        let imported = Frame::new(0, compiled.imported_functions.len(), None);
        for (slot, name) in compiled.imported_functions.iter().enumerate() {
            for &child in &module.imports {
                let c = &self.modules[child];
                let Some(cs) = c.functions.iter().position(|f| f == name) else {
                    continue;
                };
                let defs = c.top.defs.borrow()[cs].clone();
                for d in exported_definitions(&defs) {
                    let d = match d {
                        Def::Func(code, None) => Def::Func(code, Some(c.top.clone())),
                        other => other,
                    };
                    imported.defs.borrow_mut()[slot].push(d);
                }
            }
        }
        let top = Frame::new(compiled.n_vars, compiled.n_funcs, Some(imported));
        // 読み込んだ演算子を、import した順に、その中の定義順で並べる（仕様 11）
        let mut imported_ops = vec![DefList::default(); compiled.op_keys.len()];
        for (id, (symbol, fixity)) in compiled.op_keys.iter().enumerate() {
            let symbol_op = crate::lexer::SYMBOL_OPERATORS.contains(&symbol.as_str());
            if !symbol_op && !module.imported_operator_names.contains(symbol) {
                continue; // 先のファイルの変数や関数に隠れた語の演算子（#36）
            }
            for &child in &module.imports {
                let c = &self.modules[child];
                if let Some(cid) = c
                    .op_keys
                    .iter()
                    .position(|k| k.0 == *symbol && k.1 == *fixity)
                {
                    imported_ops[id].extend(exported_definitions(&c.operators[cid]));
                }
            }
        }
        self.modules.push(ModuleRt {
            name: module.name,
            top: top.clone(),
            operators: vec![DefList::default(); compiled.op_keys.len()],
            op_keys: compiled.op_keys,
            imported_ops,
            not_exported: module.not_exported,
            functions: compiled.top.functions.clone(),
        });
        self.current = index;
        self.frame = top;
        self.register_operators(&compiled.op_regs)?;
        self.execute_block(&compiled.stmts)?;
        Ok(())
    }

    /// 演算子の定義を、実行前に書いた順にまとめて登録する（仕様 6）。
    /// 1つの値だけの定義の左辺の引数と右辺も、ここで計算する。
    fn register_operators(&mut self, regs: &[OpReg]) -> R<Flow> {
        for reg in regs {
            let line = match reg {
                OpReg::Func { line, .. } | OpReg::Value { line, .. } => *line,
            };
            self.register(reg).map_err(|f| self.locate(f, line))?;
        }
        Ok(Flow::Normal)
    }

    fn register(&mut self, reg: &OpReg) -> R<()> {
        match reg {
            OpReg::Func { id, code, .. } => {
                let (symbol, fixity) = &self.m().op_keys[*id];
                let sets: Vec<&str> = code.sets.iter().map(String::as_str).collect();
                if builtin_handles(symbol, *fixity, &sets) {
                    return err(format!(
                        "the built-in operator {symbol} already handles ({}) and cannot be redefined",
                        sets.join(", ")
                    ));
                }
                let current = self.current;
                self.modules[current].operators[*id].push(Def::Func(code.clone(), None));
            }
            OpReg::Value {
                id,
                operands,
                value,
                ..
            } => {
                let mut values = Vec::with_capacity(operands.len());
                for o in operands {
                    values.push(self.value(o)?);
                }
                let (symbol, fixity) = &self.m().op_keys[*id];
                let types: Vec<&str> = values.iter().map(Value::type_name).collect();
                if builtin_handles(symbol, *fixity, &types) {
                    return err(format!(
                        "a one-value definition of {symbol} overlaps the built-in operator"
                    ));
                }
                let fixity = *fixity;
                let result = self.value(value)?;
                if fixity == Fixity::Comparison && !matches!(result, Value::Bool(_)) {
                    return err(format!(
                        "a comparison must be bool, got {}",
                        result.type_name()
                    ));
                }
                let current = self.current;
                self.modules[current].operators[*id].push(Def::Value(values.into(), result));
            }
        }
        Ok(())
    }

    fn has_operator(&self, id: Option<usize>) -> Option<usize> {
        let m = self.m();
        id.filter(|&i| !m.operators[i].is_empty() || !m.imported_ops[i].is_empty())
    }

    /// 利用者の演算子の定義を選んで使う（仕様 6、#45 の1）。
    ///
    /// まず1つの値だけの定義から値がぴったり合うものを、なければ集合で受ける定義
    /// から集合が合うものを、それぞれ先に定義したものから探す。
    fn call_operator(&mut self, id: usize, operands: Vec<Value>) -> R<Value> {
        // 自分のファイルの定義、次に読み込んだファイルの定義（仕様 11）
        let m = self.m();
        for list in [&m.operators[id], &m.imported_ops[id]] {
            if let Some(v) = list.find_value(&operands) {
                return Ok(v.clone());
            }
        }
        let mut definitions: Vec<Def> = m.operators[id].to_vec();
        definitions.extend(m.imported_ops[id].iter().cloned());
        for d in &definitions {
            let Def::Func(code, _) = d else {
                continue;
            };
            if fits(code, &operands, &[]) {
                // 本体は、定義を書いたファイルの最上位を外側として実行する
                let top = self.modules[code.module].top.clone();
                let vars = bind(code, operands, Vec::new());
                return self.invoke(code, &top, vars);
            }
        }
        let (symbol, fixity) = &self.m().op_keys[id];
        let shown: Vec<&str> = operands.iter().map(Value::type_name).collect();
        err(format!(
            "no definition of the {} operator {symbol} matches ({})",
            fixity.name(),
            shown.join(", ")
        ))
    }

    fn execute_block(&mut self, body: &[Stmt]) -> R<Flow> {
        for s in body {
            match self.execute(s)? {
                Flow::Normal => {}
                other => return Ok(other),
            }
        }
        Ok(Flow::Normal)
    }

    /// 文を実行する。Error に行番号がなければ、この文の行を入れる（いちばん内側の文）。
    /// 入れ子が深すぎるときも、いちばん内側の文の行で Error にする（Python 版と同じ）。
    fn execute(&mut self, s: &Stmt) -> R<Flow> {
        match self.execute_inner(s) {
            Ok(flow) => Ok(flow),
            Err(f) => Err(self.locate(f, s.line())),
        }
    }

    fn execute_inner(&mut self, s: &Stmt) -> R<Flow> {
        match s {
            Stmt::Assign { target, value, .. } => {
                let v = self.value(value)?;
                match target {
                    Target::Place(p) => self.store(p, v),
                    Target::Reserved(name) => {
                        return err(format!(
                            "{} is a built-in name and cannot be a variable",
                            py_repr(name)
                        ));
                    }
                }
            }
            Stmt::Expr { value, .. } => {
                self.evaluate(value)?;
            }
            Stmt::Update {
                place,
                func,
                rest,
                name_line,
                call_line,
                ..
            } => self.update(place, *func, rest, *name_line, *call_line)?,
            Stmt::Concat {
                place,
                rest,
                name_line,
                plus_line,
                ..
            } => self.concat(place, rest, *name_line, *plus_line)?,
            Stmt::If {
                branches, orelse, ..
            } => {
                for (condition, body) in branches {
                    let v = self.value(condition)?;
                    if truth(&v).map_err(|e| with_line(e, condition.line))? {
                        return self.execute_block(body);
                    }
                }
                if let Some(o) = orelse {
                    return self.execute_block(o);
                }
            }
            Stmt::While {
                condition, body, ..
            } => loop {
                let v = self.value(condition)?;
                if !truth(&v).map_err(|e| with_line(e, condition.line))? {
                    break;
                }
                match self.execute_block(body)? {
                    Flow::Break => break,
                    Flow::Return(v) => return Ok(Flow::Return(v)),
                    _ => {}
                }
            },
            Stmt::For {
                key,
                name,
                iterable,
                body,
                ..
            } => return self.execute_for(*key, *name, iterable, body),
            Stmt::FunctionDef { slot, code, .. } => {
                // 定義の文を実行した時点で有効になる（仕様 5）
                self.frame.defs.borrow_mut()[*slot].push(Def::Func(code.clone(), None));
            }
            Stmt::ValueDef {
                depth,
                slot,
                args,
                value,
                ..
            } => {
                // 左辺の引数も右辺も、その場で計算する（仕様 5）
                let args = self.vector(args)?;
                let result = self.value(value)?;
                self.frame.up(*depth).defs.borrow_mut()[*slot]
                    .push(Def::Value(args.items.into(), result));
            }
            Stmt::Return { value, .. } => {
                let v = match value {
                    Some(v) => self.value(v)?,
                    None => Value::Nothing,
                };
                return Ok(Flow::Return(v));
            }
            Stmt::Break { .. } => return Ok(Flow::Break),
            Stmt::Next { .. } => return Ok(Flow::Next),
        }
        Ok(Flow::Normal)
    }

    /// `for x in v` と `for k:v in point`（仕様 7）。始めた時点の値をたどる。
    fn execute_for(
        &mut self,
        key: Option<usize>,
        name: usize,
        iterable: &Code,
        body: &[Stmt],
    ) -> R<Flow> {
        let target = self.value(iterable)?;
        let count = match &target {
            Value::Vec(v) => v.items.len(),
            Value::Str(s) => s.len(),
            other => {
                return Err(Fail::Lig(LigError::at(
                    format!("for can go through vec or str, got {}", other.type_name()),
                    iterable.line,
                )));
            }
        };
        let mut result = Ok(Flow::Normal);
        for i in 0..count {
            let (k, item) = match &target {
                Value::Vec(v) => {
                    // 名前があれば名前の str、なければ番号（仕様 7、#41）
                    let k = match v.name(i) {
                        Some(n) => Value::str(n.clone()),
                        None => Value::int(i as i64),
                    };
                    (k, v.items[i].clone())
                }
                Value::Str(s) => (
                    Value::int(i as i64),
                    Value::str(LStr::from_chars(vec![s.char_at(i)])),
                ),
                _ => unreachable!(),
            };
            {
                let mut vars = self.frame.vars.borrow_mut();
                if let Some(k_slot) = key {
                    vars[k_slot] = Some(k);
                }
                vars[name] = Some(item);
            }
            match self.execute_block(body) {
                Ok(Flow::Break) => break,
                Ok(Flow::Return(v)) => {
                    result = Ok(Flow::Return(v));
                    break;
                }
                Ok(_) => {}
                Err(e) => {
                    result = Err(e);
                    break;
                }
            }
        }
        // 繰り返しが終わった後は使えない（仕様 7）：値をなくす
        let mut vars = self.frame.vars.borrow_mut();
        if let Some(k_slot) = key {
            vars[k_slot] = None;
        }
        vars[name] = None;
        result
    }

    fn load(&self, p: &Place) -> R<Value> {
        let frame = self.frame.up(p.depth);
        let vars = frame.vars.borrow();
        match &vars[p.slot] {
            Some(v) => Ok(v.clone()),
            None => err(format!(
                "the variable {} has no value yet",
                py_repr(&p.name)
            )),
        }
    }

    fn store(&self, p: &Place, v: Value) {
        let frame = self.frame.up(p.depth);
        frame.vars.borrow_mut()[p.slot] = Some(v);
    }

    /// `s = s + t`。左の s を先に読み、t を計算した後で、置き場所がまだ同じ str を
    /// 指していれば、置き場所の分を手放してその場で足す（`update` と同じ考え方）。
    /// str どうしでなければ、普通の `+` と同じに計算する。
    fn concat(&mut self, place: &Place, rest: &Code, name_line: u32, plus_line: u32) -> R<()> {
        let first = self.frame.up(place.depth).vars.borrow()[place.slot].clone();
        let Some(mut target) = first else {
            return Err(Fail::Lig(LigError::at(
                format!("the variable {} has no value yet", py_repr(&place.name)),
                name_line,
            )));
        };
        // `+` の節の分を数える
        self.frames += FRAMES_PER_NODE;
        let other = self.value(rest);
        self.frames -= FRAMES_PER_NODE;
        let other = other?;
        let frame = self.frame.up(place.depth);
        if let (Value::Str(_), Value::Str(t)) = (&target, &other) {
            let taken = {
                let mut vars = frame.vars.borrow_mut();
                if vars[place.slot]
                    .as_ref()
                    .is_some_and(|now| same_object(now, &target))
                {
                    vars[place.slot].take()
                } else {
                    None
                }
            };
            drop(taken);
            if let Value::Str(s) = &mut target {
                Rc::make_mut(s).push_str(t);
            }
            frame.vars.borrow_mut()[place.slot] = Some(target);
            return Ok(());
        }
        let result = self
            .binary(BinOp::Add, target, other)
            .map_err(|f| f.with_line(plus_line))?;
        frame.vars.borrow_mut()[place.slot] = Some(result);
        Ok(())
    }

    fn update(
        &mut self,
        place: &Place,
        func: Builtin,
        rest: &[Code],
        name_line: u32,
        call_line: u32,
    ) -> R<()> {
        // 最初の引数の値は、後に続く引数より先に読む（Python 版と同じ順）
        let first = self.frame.up(place.depth).vars.borrow()[place.slot].clone();
        let Some(mut target) = first else {
            return Err(Fail::Lig(LigError::at(
                format!("the variable {} has no value yet", py_repr(&place.name)),
                name_line,
            )));
        };
        // 呼び出しと引数のベクトルの分を数える。
        self.frames += FRAMES_PER_NODE + 1;
        let mut values = Vec::with_capacity(rest.len());
        let mut failed = None;
        for code in rest {
            match self.value(code) {
                Ok(v) => values.push(v),
                Err(e) => {
                    failed = Some(e);
                    break;
                }
            }
        }
        self.frames -= FRAMES_PER_NODE + 1;
        if let Some(e) = failed {
            return Err(e);
        }
        // 置き場所がまだ同じ値を指していれば、置き場所の分を手放して、その場で変えられる
        // ようにする（docs/performance.md の5章）。後に続く引数の計算で置き場所が変わって
        // いれば（outer など）、先に読んだ値を使い、置き場所には触らない。
        let frame = self.frame.up(place.depth);
        let taken = {
            let mut vars = frame.vars.borrow_mut();
            if vars[place.slot]
                .as_ref()
                .is_some_and(|now| same_object(now, &target))
            {
                vars[place.slot].take()
            } else {
                None
            }
        };
        let restore = taken.is_some();
        drop(taken);
        let result = match func {
            Builtin::Append => {
                let v = values.pop().unwrap_or(Value::Nothing);
                builtins::append_in_place(&mut target, v)
            }
            _ => {
                let v = values.pop().unwrap_or(Value::Nothing);
                let n = values.pop().unwrap_or(Value::Nothing);
                builtins::set_in_place(&mut target, &n, v)
            }
        };
        match result {
            Ok(()) => {
                frame.vars.borrow_mut()[place.slot] = Some(target);
                Ok(())
            }
            Err(e) => {
                // 確かめてから変えるので、target は元の値のまま。手放した置き場所に戻す
                if restore {
                    frame.vars.borrow_mut()[place.slot] = Some(target);
                }
                Err(Fail::Lig(e).with_line(call_line))
            }
        }
    }

    /// 式を計算し、値を返す。何も返さない結果を使うと Error。
    fn value(&mut self, code: &Code) -> R<Value> {
        let v = self.evaluate(code)?;
        if let Value::Nothing = v {
            return Err(Fail::Lig(LigError::at(
                "the expression returned nothing",
                code.line,
            )));
        }
        Ok(v)
    }

    fn evaluate(&mut self, code: &Code) -> R<Value> {
        self.frames += FRAMES_PER_NODE;
        if self.frames > RECURSION_LIMIT {
            self.frames -= FRAMES_PER_NODE;
            return Err(Fail::Deep);
        }
        let r = self.eval_op(code);
        self.frames -= FRAMES_PER_NODE;
        r.map_err(|f| match f {
            Fail::Lig(mut e) => {
                if e.line.is_none() {
                    e.line = Some(code.line);
                }
                Fail::Lig(e)
            }
            deep => deep,
        })
    }

    fn eval_op(&mut self, code: &Code) -> R<Value> {
        match &code.op {
            Op::Const(v) => Ok(v.clone()),
            Op::SetName(name) => err(format!(
                "the set name {} cannot be used as a value",
                py_repr(name)
            )),
            Op::Local(place) => self.load(place),
            Op::Imported { module, slot, name } => {
                match &self.modules[*module].top.vars.borrow()[*slot] {
                    Some(v) => Ok(v.clone()),
                    None => err(format!("the variable {} has no value yet", py_repr(name))),
                }
            }
            Op::Func(name) => {
                let r = FuncRef {
                    frame: self.frame.up(name.depth),
                    name: name.clone(),
                };
                if !r.has_definitions() {
                    return err(format!(
                        "the function {} is not defined yet",
                        py_repr(&name.name)
                    ));
                }
                Ok(Value::Func(Rc::new(r)))
            }
            Op::Vector(elements) => Ok(Value::Vec(Rc::new(self.vector(elements)?))),
            Op::Index(target, index) => self.index(target, index),
            Op::Call(func, args) => {
                // 利用者の関数を名前で呼ぶときは、関数の値を作らずに呼ぶ（呼び出しを軽くする）
                if let Op::Func(name) = &func.op {
                    let r = FuncRef {
                        frame: self.frame.up(name.depth),
                        name: name.clone(),
                    };
                    if !r.has_definitions() {
                        return Err(Fail::Lig(LigError::at(
                            format!("the function {} is not defined yet", py_repr(&name.name)),
                            func.line,
                        )));
                    }
                    self.frames += 1;
                    let args = self.vector(args);
                    self.frames -= 1;
                    return self.call_user(&r, args?);
                }
                let f = self.value(func)?;
                // 引数のベクトルを作る所を1歩と数える
                self.frames += 1;
                let args = self.vector(args);
                self.frames -= 1;
                self.call(f, args?)
            }
            Op::Unary(negate, id, operand) => {
                let v = self.value(operand)?;
                if !matches!(v, Value::Num(_))
                    && let Some(id) = self.has_operator(*id)
                {
                    return self.call_operator(id, vec![v]);
                }
                let Value::Num(n) = v else {
                    let op = if *negate { "-" } else { "+" };
                    return err(format!("prefix {op} needs num, got {}", v.type_name()));
                };
                if *negate {
                    Ok(Value::Num(n.neg().map_err(LigError::new)?))
                } else {
                    Ok(Value::Num(n))
                }
            }
            Op::Binary(op, id, left, right) => {
                let a = self.value(left)?;
                let b = self.value(right)?;
                if let Some(id) = self.has_operator(*id)
                    && !builtin_handles(op.symbol(), Fixity::Infix, &[a.type_name(), b.type_name()])
                {
                    return self.call_operator(id, vec![a, b]);
                }
                self.binary(*op, a, b)
            }
            Op::Operator(id, operands) => {
                let mut values = Vec::with_capacity(operands.len());
                for o in operands {
                    values.push(self.value(o)?);
                }
                self.call_operator(*id, values)
            }
            Op::Compare(ops, operands) => {
                let mut left = self.value(&operands[0])?;
                for ((op, id), operand) in ops.iter().zip(&operands[1..]) {
                    let right = self.value(operand)?;
                    if !self.compare_with(*op, *id, &left, &right)? {
                        return Ok(Value::Bool(false));
                    }
                    left = right;
                }
                Ok(Value::Bool(true))
            }
            Op::And(left, right) => {
                let l = self.value(left)?;
                if !truth(&l)? {
                    return Ok(Value::Bool(false));
                }
                let r = self.value(right)?;
                Ok(Value::Bool(truth(&r)?))
            }
            Op::Or(left, right) => {
                let l = self.value(left)?;
                if truth(&l)? {
                    return Ok(Value::Bool(true));
                }
                let r = self.value(right)?;
                Ok(Value::Bool(truth(&r)?))
            }
            Op::Not(operand) => {
                let v = self.value(operand)?;
                Ok(Value::Bool(!truth(&v)?))
            }
        }
    }

    /// ベクトル（と呼び出しの引数）を作る。
    fn vector(&mut self, elements: &[CElem]) -> R<VecData> {
        let mut data = VecData::default();
        let mut seen: Vec<Rc<LStr>> = Vec::new();
        let add =
            |data: &mut VecData, seen: &mut Vec<Rc<LStr>>, value: Value, name: Option<Rc<LStr>>| {
                if let Some(n) = &name {
                    if seen.iter().any(|s| s == n) {
                        return err(format!("duplicate element name {}", quote_str(n)));
                    }
                    seen.push(n.clone());
                }
                data.push(value, name);
                Ok(())
            };
        for el in elements {
            match el {
                CElem::Item { label, value, line } => {
                    let mut name = None;
                    if let Some(label) = label {
                        let l = self.value(label)?;
                        // 要素の名前は str だけ（仕様 4、#41）
                        match l {
                            Value::Str(s) => name = Some(s),
                            other => {
                                let hint = match &other {
                                    Value::Sym(id) => format!(
                                        "; write \"{}\": to use it as a name",
                                        self.sym_names[*id as usize]
                                    ),
                                    _ => String::new(),
                                };
                                return Err(Fail::Lig(LigError::at(
                                    format!(
                                        "an element name must be str, got {}{}",
                                        other.type_name(),
                                        hint
                                    ),
                                    *line,
                                )));
                            }
                        }
                    }
                    let v = self.value(value)?;
                    add(&mut data, &mut seen, v, name)?;
                }
                CElem::Spread { value, line } => match self.value(value)? {
                    Value::Vec(v) => {
                        for (i, item) in v.items.iter().enumerate() {
                            let name = v.names.as_ref().and_then(|n| n[i].clone());
                            add(&mut data, &mut seen, item.clone(), name)?;
                        }
                    }
                    Value::Str(s) => {
                        for c in s.chars() {
                            add(
                                &mut data,
                                &mut seen,
                                Value::str(LStr::from_chars(vec![c])),
                                None,
                            )?;
                        }
                    }
                    other => {
                        return Err(Fail::Lig(LigError::at(
                            format!("... cannot spread {}", other.type_name()),
                            *line,
                        )));
                    }
                },
                CElem::Range { start, end, line } => {
                    self.frames += 1; // range_values の段
                    let ends = self.range_values(start, end, *line);
                    self.frames -= 1;
                    let (a, b) = ends?;
                    for n in a..=b {
                        data.push(Value::int(n), None);
                    }
                }
            }
        }
        Ok(data)
    }

    /// `a .. b` の両端。小さい方から大きい方へだけ。始めが終わりより大きければ空。
    fn range_values(&mut self, start: &Code, end: &Code, line: u32) -> R<(i64, i64)> {
        let a = self.value(start)?;
        let b = self.value(end)?;
        let mut ends = [0i64; 2];
        for (k, v) in [&a, &b].into_iter().enumerate() {
            match v {
                Value::Num(Num::Int(n)) => ends[k] = *n,
                other => {
                    let mut e = builtins::integer_error("both ends of ..", other, "integers");
                    e.line = Some(line);
                    return Err(Fail::Lig(e));
                }
            }
        }
        let [a, b] = ends;
        if a > b {
            return Ok((1, 0));
        }
        if (b as i128) - (a as i128) >= 1_000_000_000 {
            // 作れない大きさは、処理系の限界として Error にする（#66）
            return Err(Fail::Lig(LigError::at("the range is too large", line)));
        }
        Ok((a, b))
    }

    fn index(&mut self, target: &Code, index: &CIndex) -> R<Value> {
        let t = self.value(target)?;
        if !matches!(t, Value::Vec(_) | Value::Str(_)) {
            return err(format!("cannot index {}", t.type_name()));
        }
        let (start, end) = match index {
            CIndex::Range(start, end) => (start, end),
            CIndex::Single(i) => {
                let key = self.value(i)?;
                return self.index_one(&t, &key);
            }
        };
        self.frames += 1; // slice の段
        let ends = self.value(start).and_then(|s| Ok((s, self.value(end)?)));
        self.frames -= 1;
        let (s, e) = ends?;
        for v in [&s, &e] {
            if !matches!(v, Value::Num(Num::Int(_))) {
                return Err(Fail::Lig(builtins::integer_error(
                    "both ends of ..",
                    v,
                    "integers",
                )));
            }
        }
        // 後ろから数える番号を直した後で、始めが終わりより大きければ空（仕様 4、#45 の3）
        let (from, to) = if builtins::slice_is_empty(&t, &s, &e, "index")? {
            (0, 0)
        } else {
            let i = builtins::resolve_position(&t, &s, "index")?;
            let j = builtins::resolve_position(&t, &e, "index")?;
            (i, j + 1)
        };
        Ok(match &t {
            Value::Str(x) => Value::str(x.slice(from, to)),
            Value::Vec(v) => Value::Vec(Rc::new(v.pick(from, to))),
            _ => unreachable!(),
        })
    }

    fn index_one(&mut self, t: &Value, key: &Value) -> R<Value> {
        if let Value::Str(name) = key {
            // 名前は str で指す（仕様 4、#41）
            let Value::Vec(v) = t else {
                return err(format!("a str has no element named {}", quote_str(name)));
            };
            return match v.index_of_name(name) {
                Some(i) => Ok(v.items[i].clone()),
                None => err(format!("no element named {}", quote_str(name))),
            };
        }
        if !matches!(key, Value::Num(_)) {
            let hint = match key {
                Value::Sym(id) => format!(
                    "; write [\"{}\"] to take an element by name",
                    self.sym_names[*id as usize]
                ),
                _ => String::new(),
            };
            return err(format!(
                "an index must be num or str, got {}{}",
                key.type_name(),
                hint
            ));
        }
        let i = builtins::resolve_position(t, key, "index")?;
        Ok(match t {
            Value::Vec(v) => v.items[i].clone(),
            Value::Str(s) => Value::str(LStr::from_chars(vec![s.char_at(i)])),
            _ => unreachable!(),
        })
    }

    fn binary(&mut self, op: BinOp, a: Value, b: Value) -> R<Value> {
        match (&a, &b) {
            (Value::Num(x), Value::Num(y)) => {
                let r = match op {
                    BinOp::Add => x.add(*y),
                    BinOp::Sub => x.sub(*y),
                    BinOp::Mul => x.mul(*y),
                    BinOp::Pow => match x.pow(*y) {
                        Some(r) => r,
                        None => return err("0 raised to a negative power (division by zero)"),
                    },
                    BinOp::Div | BinOp::Rem => {
                        let r = if op == BinOp::Div {
                            x.div(*y)
                        } else {
                            x.rem(*y)
                        };
                        match r {
                            Some(r) => r,
                            None => return err("division by zero"),
                        }
                    }
                };
                Ok(Value::Num(r.map_err(LigError::new)?))
            }
            (Value::Str(x), Value::Str(y)) if op == BinOp::Add => Ok(Value::str(x.concat(y))),
            (Value::Str(x), Value::Num(n)) if op == BinOp::Mul => {
                let count = match n {
                    Num::Int(c) if *c >= 0 => *c,
                    _ => {
                        return Err(Fail::Lig(builtins::integer_error(
                            "the count of str * n",
                            &b,
                            "a non-negative integer",
                        )));
                    }
                };
                if (x.len() as i128) * (count as i128) > 1_000_000_000 {
                    return err("the str would be too long");
                }
                Ok(Value::str(x.repeat(count as usize)))
            }
            (Value::Builtin(_) | Value::Func(_), _) if op == BinOp::Mul => match b {
                Value::Vec(args) => {
                    let args = Rc::try_unwrap(args).unwrap_or_else(|rc| (*rc).clone());
                    self.call(a, args)
                }
                other => err(format!(
                    "a func can be multiplied only by vec, got {}",
                    other.type_name()
                )),
            },
            _ => err(format!(
                "no operator {} for {} and {}",
                op.symbol(),
                a.type_name(),
                b.type_name()
            )),
        }
    }

    /// 比較。組み込みが扱わない組み合わせで、利用者の comparison があれば使う（仕様 6）。
    fn compare_with(&mut self, op: CmpOp, id: Option<usize>, a: &Value, b: &Value) -> R<bool> {
        if !matches!(op, CmpOp::Eq | CmpOp::Ne)
            && let Some(i) = self.has_operator(id)
        {
            let symbol = self.m().op_keys[i].0.clone();
            if !builtin_handles(&symbol, Fixity::Comparison, &[a.type_name(), b.type_name()]) {
                // comparison で定義した比較は、必ず bool を返す（仕様 6）
                let result = self.call_operator(i, vec![a.clone(), b.clone()])?;
                return match result {
                    Value::Bool(b) => Ok(b),
                    other => err(format!(
                        "the comparison {symbol} must return bool, got {}",
                        other.type_name()
                    )),
                };
            }
        }
        if let CmpOp::User(i) = op {
            return err(format!(
                "cannot compare {} and {} with {}",
                a.type_name(),
                b.type_name(),
                self.m().op_keys[i].0
            ));
        }
        self.compare(op, a, b)
    }

    fn compare(&mut self, op: CmpOp, a: &Value, b: &Value) -> R<bool> {
        let c = match (op, a, b) {
            (CmpOp::Eq, _, _) => return Ok(equal(a, b)),
            (CmpOp::Ne, _, _) => return Ok(!equal(a, b)),
            (_, Value::Num(x), Value::Num(y)) => x.cmp(*y),
            (_, Value::Str(x), Value::Str(y)) => x.cmp(y),
            _ => {
                return err(format!(
                    "cannot compare {} and {} with {}",
                    a.type_name(),
                    b.type_name(),
                    op.symbol()
                ));
            }
        };
        Ok(match op {
            CmpOp::Lt => c.is_lt(),
            CmpOp::Gt => c.is_gt(),
            CmpOp::Le => c.is_le(),
            _ => c.is_ge(),
        })
    }

    fn call(&mut self, func: Value, args: VecData) -> R<Value> {
        if let Value::Func(f) = &func {
            return self.call_user(f, args);
        }
        let Value::Builtin(b) = func else {
            if let Value::Sym(id) = &func {
                let name = &self.sym_names[*id as usize];
                if let Some(file) = self.m().not_exported.get(name) {
                    return err(format!("{} is not exported by {file}", py_repr(name)));
                }
            }
            return err(format!("cannot call {}", func.type_name()));
        };
        let mut positional = Vec::with_capacity(args.items.len());
        let mut named: Vec<(Rc<LStr>, Value)> = Vec::new();
        let names = args.names;
        for (i, item) in args.items.into_iter().enumerate() {
            match names.as_ref().and_then(|n| n[i].clone()) {
                None => {
                    if !named.is_empty() {
                        return err("arguments without names must come before named ones");
                    }
                    positional.push(item);
                }
                Some(name) => named.push((name, item)),
            }
        }
        let allowed = b.named();
        if allowed.is_empty() {
            if !named.is_empty() {
                return err(format!("{} does not take named arguments", b.name()));
            }
        } else {
            for (name, _) in &named {
                let n = name.to_string_lossless();
                if !allowed.contains(&n.as_str()) {
                    let list: Vec<String> = allowed
                        .iter()
                        .map(|a| quote_str(&LStr::from_str(a)))
                        .collect();
                    return err(format!(
                        "{} does not take the named argument {} (it takes {})",
                        b.name(),
                        quote_str(name),
                        list.join(", ")
                    ));
                }
            }
        }
        self.call_builtin(b, positional, named)
    }

    /// 定義を選んで呼ぶ（仕様 5、#45 の1）。
    ///
    /// まず1つの値だけの定義から値がぴったり合うものを、なければ集合で受ける定義
    /// から集合が合うものを、それぞれ先に定義したもの（内側の範囲から）から探す。
    fn call_user(&mut self, f: &FuncRef, args: VecData) -> R<Value> {
        let mut named: Vec<(Rc<LStr>, Value)> = Vec::new();
        let positional = match args.names {
            // 名前付きの引数がなければ、引数のベクトルをそのまま使う
            None => args.items,
            Some(names) => {
                let mut positional = Vec::with_capacity(args.items.len());
                for (item, name) in args.items.into_iter().zip(names) {
                    match name {
                        None => {
                            if !named.is_empty() {
                                return err("arguments without names must come before named ones");
                            }
                            positional.push(item);
                        }
                        Some(name) => named.push((name, item)),
                    }
                }
                positional
            }
        };
        if named.is_empty()
            && let Some(v) = f.find_value(&positional)
        {
            return Ok(v);
        }
        if let Some((code, frame)) = f.choose(|code| fits(code, &positional, &named)) {
            let vars = bind(&code, positional, named);
            return self.invoke(&code, &frame, vars);
        }
        let mut shown: Vec<String> = positional
            .iter()
            .map(|v| v.type_name().to_string())
            .collect();
        for (k, v) in &named {
            shown.push(format!("{}: {}", quote_str(k), v.type_name()));
        }
        err(format!(
            "no definition of {} matches ({})",
            f.name.name,
            shown.join(", ")
        ))
    }

    /// 定義の本体を実行する。vars は、引数を先頭に並べた変数の置き場所（bind が作る）。
    fn invoke(&mut self, code: &FuncCode, outer: &Rc<Frame>, vars: Vec<Option<Value>>) -> R<Value> {
        let frame = Frame::with_vars(vars, code.n_funcs, Some(outer.clone()));
        let saved = std::mem::replace(&mut self.frame, frame);
        // 別のファイルの関数・演算子は、そのファイルの中で実行する（仕様 11）
        let saved_module = std::mem::replace(&mut self.current, code.module);
        let r = self.execute_block(&code.body);
        self.current = saved_module;
        let frame = std::mem::replace(&mut self.frame, saved);
        // 輪になった参照だけで残る frame を空にする（関数の値を変数に入れたときなど）
        crate::frame::release_if_unreachable(frame);
        match r? {
            Flow::Return(v) => Ok(v),
            _ => Ok(Value::Nothing),
        }
    }

    /// 入出力の組み込みの関数（仕様 9。Python 版の io_builtins.py）。
    fn call_io(&mut self, b: Builtin, args: Vec<Value>) -> R<Value> {
        let name = b.name();
        let text = |i: usize| match &args[i] {
            Value::Str(s) => s.to_string_lossless(),
            _ => String::new(),
        };
        match b {
            Builtin::Put => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                if let Value::Str(s) = &args[0] {
                    let _ = self.write_str(s);
                }
                if self.flush_each {
                    let _ = self.out.flush(); // 端末なら呼び出すたびにすぐ出す（仕様 9、#57）
                }
                Ok(Value::Nothing)
            }
            Builtin::Warn => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                // ためた出力を先に出し、書いた順に並べる（仕様 9、#57）
                let _ = self.out.flush();
                let mut err = std::io::stderr().lock();
                let _ = err.write_all(text(0).as_bytes());
                let _ = err.write_all(b"\n");
                let _ = err.flush();
                Ok(Value::Nothing)
            }
            Builtin::Input => {
                if args.len() > 1 {
                    return err(format!(
                        "input takes 0 or 1 argument(s), got {}",
                        args.len()
                    ));
                }
                if let Some(prompt) = args.first() {
                    builtins::expect(name, prompt, &["str"])?;
                    if let Value::Str(s) = prompt {
                        let _ = self.write_str(s);
                    }
                }
                let _ = self.out.flush();
                let line = crate::files::read_line(&mut std::io::stdin().lock());
                Ok(match line {
                    Ok(Some(bytes)) => match String::from_utf8(bytes) {
                        Ok(t) => crate::files::ok(Some(Value::str(LStr::from_str(&t)))),
                        Err(_) => crate::files::failed("not valid UTF-8"),
                    },
                    Ok(None) => crate::files::failed("end of input"),
                    Err(e) => crate::files::failed(&crate::files::reason(&e)),
                })
            }
            Builtin::Readfile | Builtin::Readlines | Builtin::Exists => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                let path = text(0);
                Ok(match b {
                    Builtin::Readfile => crate::files::readfile(&path),
                    Builtin::Readlines => crate::files::readlines(&path),
                    _ => Value::Bool(crate::files::exists(&path)),
                })
            }
            Builtin::Writefile | Builtin::Appendfile => {
                builtins::arity(name, &args, 2)?;
                builtins::expect(name, &args[0], &["str"])?;
                builtins::expect(name, &args[1], &["str"])?;
                Ok(crate::files::write(
                    &text(0),
                    &text(1),
                    b == Builtin::Appendfile,
                ))
            }
            Builtin::Args => {
                builtins::arity(name, &args, 0)?;
                let items = self
                    .args
                    .iter()
                    .map(|a| Value::str(LStr::from_str(a)))
                    .collect();
                Ok(Value::Vec(Rc::new(VecData { items, names: None })))
            }
            _ => {
                builtins::arity(name, &args, 1)?;
                let n = &args[0];
                let Value::Num(x) = n else {
                    return err(format!("exit: expected num, got {}", n.type_name()));
                };
                let Num::Int(code) = x else {
                    return Err(Fail::Lig(builtins::integer_error(
                        "exit code",
                        n,
                        "an integer from 0 to 255",
                    )));
                };
                if !(0..=255).contains(code) {
                    return err(format!(
                        "exit code must be an integer from 0 to 255, got {}",
                        num::num_to_str(*x)
                    ));
                }
                Err(Fail::Exit(*code as u8))
            }
        }
    }

    fn call_builtin(
        &mut self,
        b: Builtin,
        mut args: Vec<Value>,
        named: Vec<(Rc<LStr>, Value)>,
    ) -> R<Value> {
        let name = b.name();
        match b {
            Builtin::Put
            | Builtin::Warn
            | Builtin::Input
            | Builtin::Readfile
            | Builtin::Readlines
            | Builtin::Writefile
            | Builtin::Appendfile
            | Builtin::Exists
            | Builtin::Args
            | Builtin::Exit => self.call_io(b, args),
            Builtin::Print => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                if let Value::Str(s) = &args[0] {
                    let _ = self.write_str(s);
                    let _ = self.out.write_all(b"\n");
                    if self.flush_each {
                        let _ = self.out.flush();
                    }
                }
                Ok(Value::Nothing)
            }
            Builtin::Tostr => {
                builtins::arity(name, &args, 1)?;
                let text = if named.is_empty() {
                    self.to_str(&args[0], false)?
                } else {
                    let get = |key: &str| {
                        named
                            .iter()
                            .find(|(n, _)| n.to_string_lossless() == key)
                            .map(|(_, v)| v)
                    };
                    builtins::tostr_named(&args[0], get("digits"), get("sep"))?
                };
                Ok(Value::str(LStr::from_str(&text)))
            }
            Builtin::Cantostr => {
                builtins::arity(name, &args, 1)?;
                Ok(Value::Bool(self.to_str(&args[0], false).is_ok()))
            }
            Builtin::Tonum => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                let Value::Str(s) = &args[0] else {
                    unreachable!()
                };
                Ok(Value::Num(builtins::tonum(s)?))
            }
            Builtin::Cantonum => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["str"])?;
                let Value::Str(s) = &args[0] else {
                    unreachable!()
                };
                Ok(Value::Bool(builtins::cantonum(s)))
            }
            Builtin::Count => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["vec", "str"])?;
                Ok(Value::int(builtins::length_of(&args[0]) as i64))
            }
            Builtin::Set => {
                builtins::arity(name, &args, 3)?;
                let value = args.pop().unwrap_or(Value::Nothing);
                let n = args.pop().unwrap_or(Value::Nothing);
                let mut target = args.pop().unwrap_or(Value::Nothing);
                builtins::set_in_place(&mut target, &n, value)?;
                Ok(target)
            }
            Builtin::Append => {
                builtins::arity(name, &args, 2)?;
                let value = args.pop().unwrap_or(Value::Nothing);
                let mut target = args.pop().unwrap_or(Value::Nothing);
                builtins::append_in_place(&mut target, value)?;
                Ok(target)
            }
            Builtin::Contains => {
                let a = builtins::str_args(name, &args, 2)?;
                Ok(Value::Bool(builtins::find(a[0], a[1]).is_some()))
            }
            Builtin::Find => {
                let a = builtins::str_args(name, &args, 2)?;
                match builtins::find(a[0], a[1]) {
                    Some(i) => Ok(Value::int(i as i64)),
                    None => err(format!(
                        "find: {} is not in the str; check with contains first",
                        quote_str(a[1])
                    )),
                }
            }
            Builtin::Replace => {
                let a = builtins::str_args(name, &args, 3)?;
                if a[1].is_empty() {
                    return err("replace: the str to replace must not be empty");
                }
                Ok(Value::str(builtins::replace(a[0], a[1], a[2])))
            }
            Builtin::Split => {
                let a = builtins::str_args(name, &args, 2)?;
                if a[1].is_empty() {
                    return err("split: the separator must not be empty");
                }
                let parts = builtins::split(a[0], a[1])
                    .into_iter()
                    .map(Value::str)
                    .collect();
                Ok(Value::Vec(Rc::new(VecData {
                    items: parts,
                    names: None,
                })))
            }
            Builtin::Join => {
                builtins::arity(name, &args, 2)?;
                builtins::expect(name, &args[0], &["vec"])?;
                builtins::expect(name, &args[1], &["str"])?;
                let (Value::Vec(v), Value::Str(sep)) = (&args[0], &args[1]) else {
                    unreachable!()
                };
                let mut out: Vec<char> = Vec::new();
                for (k, item) in v.items.iter().enumerate() {
                    let Value::Str(x) = item else {
                        return err(format!(
                            "join: every element must be str, got {}",
                            item.type_name()
                        ));
                    };
                    if k > 0 {
                        out.extend(sep.chars());
                    }
                    out.extend(x.chars());
                }
                Ok(Value::str(LStr::from_chars(out)))
            }
            Builtin::Upper | Builtin::Lower | Builtin::Trim => {
                let a = builtins::str_args(name, &args, 1)?;
                Ok(Value::str(match b {
                    Builtin::Upper => builtins::upper(a[0]),
                    Builtin::Lower => builtins::lower(a[0]),
                    _ => builtins::trim(a[0]),
                }))
            }
            Builtin::Startswith | Builtin::Endswith => {
                let a = builtins::str_args(name, &args, 2)?;
                Ok(Value::Bool(if b == Builtin::Startswith {
                    builtins::starts_with(a[0], a[1])
                } else {
                    builtins::ends_with(a[0], a[1])
                }))
            }
            Builtin::Abs => {
                // 種類を保つ（#58 の N11）。整数の最小値の abs は範囲を超えるので Error。
                Ok(Value::Num(match builtins::num_arg(name, &args)? {
                    Num::Int(n) => Num::Int(
                        n.checked_abs()
                            .ok_or_else(|| LigError::new(num::INT_RANGE_ERROR))?,
                    ),
                    Num::Real(x) => Num::Real(x.abs()),
                }))
            }
            Builtin::Floor | Builtin::Ceil | Builtin::Round => {
                Ok(Value::Num(match builtins::num_arg(name, &args)? {
                    Num::Int(n) => Num::Int(n),
                    // round は四捨五入（0から遠いほうへ。#58 の N7）
                    Num::Real(x) => builtins::real_to_int(match b {
                        Builtin::Floor => x.floor(),
                        Builtin::Ceil => x.ceil(),
                        _ => x.round(),
                    })?,
                }))
            }
            Builtin::Sqrt => {
                let n = builtins::num_arg(name, &args)?;
                if n.is_negative() {
                    return err(format!(
                        "sqrt: cannot take the square root of a negative number {}",
                        num::num_to_str(n)
                    ));
                }
                // いつも実数（#58 の N11）
                Ok(Value::Num(Num::Real(
                    num::check_real(n.as_f64().sqrt()).map_err(LigError::new)?,
                )))
            }
            Builtin::Min | Builtin::Max => {
                self.key_arity(name, &args)?;
                let items = builtins::elements(name, &args[0])?;
                if items.is_empty() {
                    return err(format!("{name}: the vec is empty"));
                }
                // "key" があれば、結果がいちばん小さい（大きい）要素を返す。同じなら先のもの
                let keys = self.keys(name, &named, &items)?;
                let want = if b == Builtin::Min {
                    std::cmp::Ordering::Less
                } else {
                    std::cmp::Ordering::Greater
                };
                let mut best = 0;
                for i in 1..items.len() {
                    if builtins::order(&keys[i], &keys[best]) == want {
                        best = i;
                    }
                }
                Ok(items[best].clone())
            }
            Builtin::Sum => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["vec"])?;
                let Value::Vec(v) = &args[0] else {
                    unreachable!()
                };
                // すべて整数なら整数、実数が1つでもあれば実数（#58 の N11）
                let mut total = Num::Int(0);
                for x in &v.items {
                    let Value::Num(n) = x else {
                        return err(format!(
                            "sum: every element must be num, got {}",
                            x.type_name()
                        ));
                    };
                    total = total.add(*n).map_err(LigError::new)?;
                }
                Ok(Value::Num(total))
            }
            Builtin::Sort => {
                self.key_arity(name, &args)?;
                let items = builtins::elements(name, &args[0])?;
                let keys = self.keys(name, &named, &items)?;
                // 並べ替えは安定。"key" があれば、その結果で並べる（#45 の2）
                let mut order: Vec<usize> = (0..items.len()).collect();
                order.sort_by(|&i, &j| builtins::order(&keys[i], &keys[j]));
                Ok(match &args[0] {
                    Value::Str(s) => Value::str(LStr::from_chars(
                        order.iter().map(|&i| s.char_at(i)).collect(),
                    )),
                    Value::Vec(v) => {
                        // 名前付きの要素は、名前と値の組のまま並べ替える
                        let names = v
                            .names
                            .as_ref()
                            .map(|n| order.iter().map(|&i| n[i].clone()).collect());
                        Value::Vec(Rc::new(VecData {
                            items: order.iter().map(|&i| v.items[i].clone()).collect(),
                            names,
                        }))
                    }
                    _ => unreachable!(),
                })
            }
            Builtin::Reverse => {
                builtins::arity(name, &args, 1)?;
                builtins::expect(name, &args[0], &["vec", "str"])?;
                Ok(match &args[0] {
                    Value::Str(s) => {
                        let mut c: Vec<char> = s.chars().collect();
                        c.reverse();
                        Value::str(LStr::from_chars(c))
                    }
                    Value::Vec(v) => {
                        let mut d = (**v).clone();
                        d.items.reverse();
                        if let Some(n) = &mut d.names {
                            n.reverse();
                        }
                        Value::Vec(Rc::new(d))
                    }
                    _ => unreachable!(),
                })
            }
            Builtin::Random => {
                builtins::arity(name, &args, 0)?;
                Ok(Value::Num(Num::Real(self.random.random())))
            }
            Builtin::Randint => {
                builtins::arity(name, &args, 2)?;
                let lo = builtins::expect_integer("randint: an argument", &args[0])?;
                let hi = builtins::expect_integer("randint: an argument", &args[1])?;
                if lo > hi {
                    return err("randint: a must not be greater than b");
                }
                Ok(Value::int(self.random.randint(lo, hi)))
            }
            Builtin::Pad => {
                builtins::arity(name, &args, 2)?;
                builtins::expect(name, &args[0], &["str"])?;
                let Value::Str(s) = &args[0] else {
                    unreachable!()
                };
                let n = builtins::whole_number("pad", "the width", &args[1])?;
                let align = named
                    .iter()
                    .find(|(k, _)| k.to_string_lossless() == "align")
                    .map(|(_, v)| v.clone());
                let right = match &align {
                    None => false,
                    Some(Value::Str(a)) if a.to_string_lossless() == "left" => false,
                    Some(Value::Str(a)) if a.to_string_lossless() == "right" => true,
                    Some(_) => return err("pad: \"align\" must be \"left\" or \"right\""),
                };
                let width = crate::width::display_width(s.chars());
                let gap = n as i128 - width as i128;
                if gap <= 0 {
                    return Ok(args[0].clone()); // 切り詰めない
                }
                if gap > 1_000_000_000 {
                    // 作れない大きさは、処理系の限界として Error にする（#66。文は Python 版と同じ）
                    return err("the value is too large");
                }
                let spaces = LStr::Ascii(" ".repeat(gap as usize));
                Ok(Value::str(if right {
                    spaces.concat(s)
                } else {
                    s.concat(&spaces)
                }))
            }
            Builtin::Seed => {
                // 乱数の種を決める。同じ n なら、どの処理系でも同じ並び（仕様 10、#59）
                builtins::arity(name, &args, 1)?;
                let n = builtins::expect_integer("seed: the argument", &args[0])?;
                self.random.seed(n);
                Ok(Value::Nothing)
            }
        }
    }

    /// sort・min・max は値を1つだけ受け取る。関数を名前なしで渡したら "key": を勧める（#46 A2）。
    fn key_arity(&self, name: &str, args: &[Value]) -> R<()> {
        if args.len() == 2 && matches!(args[1], Value::Builtin(_) | Value::Func(_)) {
            return err(format!(
                "{name}: pass the function by name, e.g. {name}(v, \"key\": f)"
            ));
        }
        builtins::arity(name, args, 1)?;
        Ok(())
    }

    /// "key" があれば、各要素に当てた結果を返す。なければ要素そのもの（#45 の2、#46）。
    fn keys(&mut self, name: &str, named: &[(Rc<LStr>, Value)], items: &[Value]) -> R<Vec<Value>> {
        let key = named
            .iter()
            .find(|(n, _)| n.to_string_lossless() == "key")
            .map(|(_, v)| v.clone());
        let Some(f) = key else {
            if !builtins::all_num_or_all_str(items) {
                return err(format!("{name}: elements must be all num or all str"));
            }
            return Ok(items.to_vec());
        };
        if !matches!(f, Value::Builtin(_) | Value::Func(_)) {
            return err(format!(
                "{name}: \"key\" must be func, got {}",
                f.type_name()
            ));
        }
        let mut keys = Vec::with_capacity(items.len());
        for x in items {
            let k = self.call(
                f.clone(),
                VecData {
                    items: vec![x.clone()],
                    names: None,
                },
            )?;
            if let Value::Nothing = k {
                return err(format!("{name}: the \"key\" function returned nothing"));
            }
            keys.push(k);
        }
        if !builtins::all_num_or_all_str(&keys) {
            return err(format!(
                "{name}: the \"key\" function must return all num or all str"
            ));
        }
        Ok(keys)
    }

    fn write_str(&mut self, s: &LStr) -> std::io::Result<()> {
        match s {
            LStr::Ascii(a) => self.out.write_all(a.as_bytes()),
            LStr::Wide(_) => self.out.write_all(s.to_string_lossless().as_bytes()),
        }
    }

    /// tostr(x)。func は Error（仕様 3）。
    fn to_str(&self, v: &Value, nested: bool) -> LigResult<String> {
        Ok(match v {
            Value::Num(n) => num::num_to_str(*n),
            // ベクトルの中の str は "..." で囲む（仕様 3）
            Value::Str(s) if nested => quote_str(s),
            Value::Str(s) => s.to_string_lossless(),
            Value::Bool(b) => (if *b { "true" } else { "false" }).to_string(),
            Value::Sym(id) => self.sym_names[*id as usize].clone(),
            Value::Vec(data) => {
                let mut parts = Vec::with_capacity(data.items.len());
                for (i, item) in data.items.iter().enumerate() {
                    let text = self.to_str(item, true)?;
                    // 名前も "..." で囲む（仕様 3、#41）
                    parts.push(match data.name(i) {
                        Some(n) => format!("{}: {}", quote_str(n), text),
                        None => text,
                    });
                }
                format!("[{}]", parts.join(", "))
            }
            Value::Builtin(_) | Value::Func(_) | Value::Nothing => {
                return Err(LigError::new("tostr: a func cannot be converted to str"));
            }
        })
    }
}

/// 定義の並びから、export したものを選ぶ（仕様 11）。
///
/// 1つの値だけの定義は、集合が合う export した定義に属するときだけ見える（#36 M8）。
fn exported_definitions(defs: &[Def]) -> Vec<Def> {
    let exported: Vec<&FuncCode> = defs
        .iter()
        .filter_map(|d| match d {
            Def::Func(code, _) if code.exported => Some(&**code),
            _ => None,
        })
        .collect();
    defs.iter()
        .filter(|d| match d {
            Def::Func(code, _) => code.exported,
            Def::Value(values, _) => exported.iter().any(|code| {
                code.sets.len() == values.len()
                    && code
                        .sets
                        .iter()
                        .zip(values.iter())
                        .all(|(s, v)| s == v.type_name())
            }),
        })
        .cloned()
        .collect()
}

/// 組み込みが扱う組み合わせか（仕様 6）。ここに当たる利用者の定義は Error。
fn builtin_handles(symbol: &str, fixity: Fixity, sets: &[&str]) -> bool {
    matches!(
        (fixity, symbol, sets),
        (Fixity::Comparison, "==" | "!=", _)
            | (Fixity::Infix, "+", ["num", "num"] | ["str", "str"])
            | (Fixity::Infix, "-" | "/" | "%" | "^", ["num", "num"])
            | (
                Fixity::Infix,
                "*",
                ["num", "num"] | ["str", "num"] | ["func", "vec"]
            )
            | (Fixity::Prefix, "+" | "-", ["num"])
            | (
                Fixity::Comparison,
                "<" | ">" | "<=" | ">=",
                ["num", "num"] | ["str", "str"]
            )
    )
}

/// 2つの値が、同じ Rc の中身を指すか。
fn same_object(a: &Value, b: &Value) -> bool {
    match (a, b) {
        (Value::Vec(x), Value::Vec(y)) => Rc::ptr_eq(x, y),
        (Value::Str(x), Value::Str(y)) => Rc::ptr_eq(x, y),
        _ => false,
    }
}

/// 引数が定義に合うか（数・名前・集合）。値は写さない。
fn fits(code: &FuncCode, positional: &[Value], named: &[(Rc<LStr>, Value)]) -> bool {
    let n = code.params.len();
    if positional.len() + named.len() != n {
        return false;
    }
    for (v, set) in positional.iter().zip(&code.sets) {
        if v.type_name() != set {
            return false;
        }
    }
    let mut seen = vec![false; n];
    seen[..positional.len()].iter_mut().for_each(|s| *s = true);
    for (name, v) in named {
        let name = name.to_string_lossless();
        let Some(i) = code.params.iter().position(|p| *p == name) else {
            return false;
        };
        if seen[i] || v.type_name() != code.sets[i] {
            return false;
        }
        seen[i] = true;
    }
    true
}

/// 合うと確かめた引数を、as の名前の順（本体の置き場所の順）に並べ、変数の置き場所
/// 全体を作る。
fn bind(
    code: &FuncCode,
    positional: Vec<Value>,
    named: Vec<(Rc<LStr>, Value)>,
) -> Vec<Option<Value>> {
    let mut vars: Vec<Option<Value>> = Vec::with_capacity(code.n_vars);
    vars.extend(positional.into_iter().map(Some));
    vars.resize(code.n_vars.max(code.params.len()), None);
    for (name, v) in named {
        let name = name.to_string_lossless();
        if let Some(i) = code.params.iter().position(|p| *p == name) {
            vars[i] = Some(v);
        }
    }
    vars
}

/// 条件に使える値は bool と、整数の 0・1 だけ（仕様 7）。
fn truth(v: &Value) -> R<bool> {
    match v {
        Value::Bool(b) => Ok(*b),
        Value::Num(Num::Int(0)) => Ok(false),
        Value::Num(Num::Int(1)) => Ok(true),
        other => err(format!(
            "a condition must be bool, 0 or 1, got {}",
            other.type_name()
        )),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// プログラムを実行し、標準出力と Error の文を返す。main と同じく、大きなスタックの
    /// スレッドで動かす（最適化しないビルドでは、1段の呼び出しが多くのスタックを使う）。
    fn run(src: &str) -> (String, Option<String>) {
        let src = src.to_string();
        std::thread::Builder::new()
            .stack_size(4 << 30)
            .spawn(move || run_here(&src))
            .unwrap()
            .join()
            .unwrap()
    }

    fn run_here(src: &str) -> (String, Option<String>) {
        let loaded = crate::modules::Loader::load_main(std::path::Path::new("test.lig"), src);
        let (modules, syms) = match loaded {
            Ok(m) => m,
            Err(crate::compile::CompileFail::Lig(e)) => {
                return (String::new(), Some(e.to_string()));
            }
            Err(_) => panic!("not implemented: {src}"),
        };
        let mut out = Vec::new();
        let r = Interp::new(&mut out, false).run(modules, syms);
        (
            String::from_utf8(out).unwrap(),
            r.err().map(|e| e.to_string()),
        )
    }

    #[test]
    fn prints_values() {
        let (out, e) =
            run("x = [\"a\": 1, 2.5, \"s\\n\"]\nprint(tostr(x))\nprint(tostr(x[\"a\"] + 1))\n");
        assert_eq!(out, "[\"a\": 1, 2.5, \"s\\n\"]\n2\n");
        assert_eq!(e, None);
    }

    #[test]
    fn updates_in_place_and_keeps_copies() {
        let (out, _) = run(
            "a = [1]\nb = a\na = append(a, count(a))\na = set(a, 0, 9)\nprint(tostr([a, b]))\n",
        );
        assert_eq!(out, "[[9, 1], [1]]\n");
        let (out, _) =
            run("s = \"ab\"\nt = s\ns = append(s, \"猫\")\ns = set(s, 0, \"x\")\nprint(s + t)\n");
        assert_eq!(out, "xb猫ab\n");
    }

    #[test]
    fn string_and_vector_functions() {
        let (out, e) = run(concat!(
            "print(tostr([split(\"a,,b\", \",\"), join([\"x\", \"y\"], \"-\"), find(\"日本語\", \"語\")]))\n",
            "print(tostr([replace(\"abab\", \"ab\", \"c\"), trim(\"\\u{3000} a \\n\"), upper(\"ß\")]))\n",
            "print(tostr(sort([\"b\": 2, \"a\": 1], \"key\": abs)))\n",
            "print(tostr([min(\"cab\"), max([1, 2.5]), sum([1, 2.5]), reverse(\"ab\")]))\n",
            "print(tostr([floor(-2.5), ceil(-2.5), round(-2.5), round(2.5), sqrt(4)]))\n",
        ));
        assert_eq!(e, None);
        assert_eq!(
            out,
            concat!(
                "[[\"a\", \"\", \"b\"], \"x-y\", 2]\n",
                "[\"cc\", \"a\", \"SS\"]\n",
                "[\"a\": 1, \"b\": 2]\n",
                "[\"a\", 2.5, 3.5, \"ba\"]\n",
                "[-3, -2, -3, 3, 2.0]\n",
            )
        );
        let (_, e) = run("x = sort([3, 1], abs)\n");
        assert_eq!(
            e.as_deref(),
            Some("sort: pass the function by name, e.g. sort(v, \"key\": f) (line 1)")
        );
        let (_, e) = run("x = min([])\n");
        assert_eq!(e.as_deref(), Some("min: the vec is empty (line 1)"));
    }

    #[test]
    fn random_like_spec() {
        let (out, _) = run(concat!(
            "seed(1)\n",
            "print(tostr([randint(1, 100), randint(1, 100), randint(1, 100), randint(1, 100), randint(1, 100)]))\n",
            "seed(1)\n",
            "print(tostr(random()))\n",
        ));
        assert_eq!(out, "[58, 23, 1, 84, 72]\n0.7029218331588505\n");
    }

    #[test]
    fn error_lines_like_python() {
        // いちばん内側の式の節の行
        let (out, e) = run("print(\"a\")\nx = [1,\n  2 / 0]\n");
        assert_eq!(out, "a\n");
        assert_eq!(e.as_deref(), Some("division by zero (line 3)"));
        // その場で変える文でも、Error の行と値は変えない
        let (out, e) = run("a = [1]\na = set(a, 5, 0)\n");
        assert_eq!(out, "");
        assert_eq!(
            e.as_deref(),
            Some("index 5 is out of range (length 1) (line 2)")
        );
        let (_, e) = run("a = append(a, 1)\n");
        assert_eq!(
            e.as_deref(),
            Some("the variable 'a' has no value yet (line 1)")
        );
        let (_, e) = run("print = 1\n");
        assert_eq!(
            e.as_deref(),
            Some("'print' is a built-in name and cannot be a variable (line 1)")
        );
        let (_, e) = run("x = print(\"a\")\n");
        assert_eq!(
            e.as_deref(),
            Some("the expression returned nothing (line 1)")
        );
    }

    #[test]
    fn control_flow() {
        let (out, e) = run(concat!(
            "for k:v in [\"a\": 1, 2]\n    if v == 2\n        next\n    print(tostr([k, v]))\n",
            "i = 0\nwhile true\n    i = i + 1\n    if i > 2\n        break\nprint(tostr(i))\n",
            "for c in \"日本\"\n    print(c)\n",
        ));
        assert_eq!(out, "[\"a\", 1]\n3\n日\n本\n");
        assert_eq!(e, None);
        let (_, e) = run("x = 1\nif 2\n    x = 3\n");
        assert_eq!(
            e.as_deref(),
            Some("a condition must be bool, 0 or 1, got num (line 2)")
        );
    }

    #[test]
    fn deep_nesting_of_blocks() {
        // 少なくとも1万段までは動く（仕様、AGENTS.md）
        let mut src = String::new();
        for d in 0..10_000 {
            src.push_str(&" ".repeat(d * 4));
            src.push_str("if true\n");
        }
        src.push_str(&" ".repeat(10_000 * 4));
        src.push_str("print(\"ok\")\n");
        let src = src.clone();
        let (out, e) = std::thread::Builder::new()
            .stack_size(4 << 30)
            .spawn(move || run(&src))
            .unwrap()
            .join()
            .unwrap();
        assert_eq!(e, None);
        assert_eq!(out, "ok\n");
    }

    #[test]
    fn functions_choose_definitions() {
        let (out, e) = run(concat!(
            "function fact(num) as (n)\n    return n * fact(n - 1)\nfact(0) = 1\n",
            "function show(num) as (n)\n    return \"num\"\n",
            "function show(str) as (s)\n    return \"str\"\n",
            "print(tostr([fact(5), show(1), show(\"a\"), show(\"s\": \"b\")]))\n",
            "print(tostr(sort([3, 1, 2], \"key\": show)))\n",
        ));
        assert_eq!(e, None);
        assert_eq!(out, "[120, \"num\", \"str\", \"str\"]\n[3, 1, 2]\n");
        let (_, e) = run("function f(num) as (n)\n    return n\nprint(tostr(f(\"a\")))\n");
        assert_eq!(
            e.as_deref(),
            Some("no definition of f matches (str) (line 3)")
        );
        let (_, e) = run("print(tostr(f(1)))\nfunction f(num) as (n)\n    return n\n");
        assert_eq!(
            e.as_deref(),
            Some("the function 'f' is not defined yet (line 1)")
        );
    }

    #[test]
    fn outer_and_closures() {
        let (out, e) = run(concat!(
            "total = 0\nfunction add(num) as (n)\n    outer total = total + n\n",
            "function fib(num) as (n)\n    r = fib(n - 1) + fib(n - 2)\n    outer fib(n) = r\n    return r\n",
            "fib(0) = 0\nfib(1) = 1\n",
            "for i in [1, 2, 3]\n    add(i)\n",
            "function make(num) as (k)\n    function get() as ()\n        return k\n    return get\n",
            "g = make(7)\nprint(tostr([total, fib(60), g(), g == g, make(1) == make(1)]))\n",
        ));
        assert_eq!(e, None);
        assert_eq!(out, "[6, 1548008755920, 7, true, false]\n");
    }

    #[test]
    fn deep_recursion() {
        // 少なくとも1万段までは動き、超えたら Error（仕様 5、AGENTS.md）
        let src = concat!(
            "function down(num) as (n)\n    if n == 0\n        return 0\n",
            "    return down(n - 1) + 1\nprint(tostr(down(10000)))\n",
            "function f(num) as (n)\n    return f(n + 1)\nf(0)\n",
        );
        let (out, e) = std::thread::Builder::new()
            .stack_size(4 << 30)
            .spawn(move || run(src))
            .unwrap()
            .join()
            .unwrap();
        assert_eq!(out, "10000\n");
        assert_eq!(
            e.as_deref(),
            Some("the program is nested too deeply (line 7)")
        );
    }

    #[test]
    fn user_operators() {
        let (out, e) = run(concat!(
            "operator (vec) + (vec) as (a, b)\n    return [sum(a) + sum(b)]\n",
            "[] + [] = []\n",
            "operator (num) ! as (n)\n    return n * (n - 1) !\n0 ! = 1\n",
            "operator neg (num) as (x)\n    return - x\n",
            "comparison (vec) < (vec) as (a, b)\n    return sum(a) < sum(b)\n",
            "print(tostr([[1] + [2], [] + [], 5 !, neg neg 3, [1] < [2] < [3], 1 < 2]))\n",
        ));
        assert_eq!(e, None);
        assert_eq!(out, "[[3], [], 120, 3, true, true]\n");
        let (_, e) = run("operator (num) + (num) as (a, b)\n    return 0\n");
        assert_eq!(
            e.as_deref(),
            Some(
                "the built-in operator + already handles (num, num) and cannot be redefined (line 1)"
            )
        );
        let (_, e) =
            run("comparison (vec) < (vec) as (a, b)\n    return 1\nprint(tostr([1] < [2]))\n");
        assert_eq!(
            e.as_deref(),
            Some("the comparison < must return bool, got num (line 3)")
        );
        let (out, e) = run(
            "print(\"start\")\noperator (vec) dot (vec) as (a, b)\n    return 1\nprint(tostr([1] dot \"x\"))\n",
        );
        assert_eq!(out, "start\n");
        assert_eq!(
            e.as_deref(),
            Some("no definition of the infix operator dot matches (vec, str) (line 4)")
        );
    }
}
