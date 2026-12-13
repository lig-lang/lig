//! 実行前の検査：名前が変数か記号か関数かを、見える範囲ごとに決める（仕様 2・5・7）。
//!
//! Python 版の resolver.py を移したもの。Error の文と、どの Error を先に出すかも
//! 同じにする。見える範囲は、ファイルの最上位と、それぞれの関数・演算子の本体である。
//! 最上位のさらに外側に、読み込んだ名前の範囲（今は空。段階5）を置く。

use std::collections::{HashMap, HashSet};
use std::rc::Rc;

use crate::ast::{Stmt, StmtKind};
use crate::error::{LigError, LigResult, py_repr};
use crate::names::is_reserved;

/// 見える範囲。variables と functions は、この範囲で新しく作る名前（作った順）。
#[derive(Debug)]
pub struct Scope {
    pub variables: Vec<String>,
    pub functions: Vec<String>,
    /// variables のうち for の変数。内側の関数や演算子からは「外の変数」に数えない
    pub loop_variables: HashSet<String>,
    /// 読み込んだ名前の範囲か
    pub imported: bool,
    pub owners: HashMap<String, String>,
    /// 名前が最初に出た所（#88）。変数は 名前 → (種類, 行)、関数は 名前 → 行
    pub origins: HashMap<String, (&'static str, u32)>,
    pub function_lines: HashMap<String, u32>,
    pub parent: Option<Rc<Scope>>,
}

// 名前の重なりの Error に書く、もう一方の所の種類（仕様 8、#88）
const ASSIGNED: &str = "assigned";
const FOR_VARIABLE: &str = "for variable";
const ARGUMENT: &str = "argument name";
const FUNCTION: &str = "function defined";

/// 名前の重なりの Error に足す、もう一方の行（仕様 8、#88）。
pub fn origin_text(kind: &str, line: u32) -> String {
    format!(" ({kind} on line {line})")
}

/// 外の範囲の変数 name が作られた所。
/// 読み込んだ変数なら、行の代わりに export したファイルを示す（仕様 8・11、#88）。
fn outer_origin(name: &str, parent: &Option<Rc<Scope>>) -> String {
    match owner_of_variable(name, parent) {
        Some(s) if s.imported => format!(
            " (variable of {})",
            s.owners.get(name).cloned().unwrap_or_default()
        ),
        Some(s) => s
            .origins
            .get(name)
            .map(|(k, l)| origin_text(k, *l))
            .unwrap_or_default(),
        None => String::new(),
    }
}

/// 関数 name が定義された所。own（この範囲の関数）を先に見る。
fn function_origin(name: &str, parent: &Option<Rc<Scope>>, own: Option<&Ordered>) -> String {
    if let Some(at) = own.and_then(|o| o.get(name)) {
        return origin_text(FUNCTION, at);
    }
    let mut s = scope_of_function(name, parent);
    while let Some(scope) = &s {
        if !scope.imported {
            break;
        }
        s = scope_of_function(name, &scope.parent);
    }
    s.and_then(|scope| scope.function_lines.get(name).copied())
        .map(|at| origin_text(FUNCTION, at))
        .unwrap_or_default()
}

impl Scope {
    pub fn has_variable(&self, name: &str) -> bool {
        self.variables.iter().any(|v| v == name)
    }

    pub fn has_function(&self, name: &str) -> bool {
        self.functions.iter().any(|f| f == name)
    }

    pub fn function_slot(&self, name: &str) -> Option<usize> {
        self.functions.iter().position(|f| f == name)
    }

    pub fn variable_slot(&self, name: &str) -> Option<usize> {
        self.variables.iter().position(|v| v == name)
    }
}

/// 関数・演算子の定義の文（の置き場所）から、その本体の見える範囲を引く表。
pub type Scopes = HashMap<usize, Rc<Scope>>;

pub fn stmt_key(stmt: &Stmt) -> usize {
    stmt as *const Stmt as usize
}

/// 読み込んだファイルが export した名前の範囲（仕様 11）。
/// 引数は (名前, その名前を export したファイルの名前) の並び。
pub fn imported_scope(variables: &[(String, String)], functions: &[(String, String)]) -> Rc<Scope> {
    let mut owners = HashMap::new();
    for (n, f) in variables.iter().chain(functions) {
        owners.insert(n.clone(), f.clone());
    }
    Rc::new(Scope {
        variables: variables.iter().map(|(n, _)| n.clone()).collect(),
        functions: functions.iter().map(|(n, _)| n.clone()).collect(),
        loop_variables: HashSet::new(),
        imported: true,
        owners,
        origins: HashMap::new(),
        function_lines: HashMap::new(),
        parent: None,
    })
}

/// ファイルの最上位の見える範囲と、関数・演算子の本体の見える範囲の表を返す。
pub fn resolve(body: &[Stmt], imported: Rc<Scope>) -> LigResult<(Rc<Scope>, Scopes)> {
    let mut scopes = Scopes::new();
    let top = build_scope(body, Some(imported), &[], 1, &mut scopes)?;
    Ok((top, scopes))
}

/// 作った順を保つ「名前 → 行」の表（Python の dict の setdefault と同じ）。
#[derive(Default)]
struct Ordered {
    names: Vec<(String, u32)>,
}

impl Ordered {
    fn set_default(&mut self, name: &str, line: u32) {
        if !self.contains(name) {
            self.names.push((name.to_string(), line));
        }
    }

    fn contains(&self, name: &str) -> bool {
        self.names.iter().any(|(n, _)| n == name)
    }

    fn get(&self, name: &str) -> Option<u32> {
        self.names.iter().find(|(n, _)| n == name).map(|(_, l)| *l)
    }
}

#[derive(Default)]
struct Found<'a> {
    outer_assigned: Ordered,
    outer_values: Ordered,
    assigned: Ordered,
    loop_names: Ordered,
    functions: Ordered,
    function_defs: HashSet<String>,
    definitions: Vec<&'a Stmt>,
}

fn err<T>(message: String, line: u32) -> LigResult<T> {
    Err(LigError::at(message, line))
}

/// name が外の範囲の変数なら、それを持つ範囲を返す（for の変数は数えない）。
fn owner_of_variable(name: &str, parent: &Option<Rc<Scope>>) -> Option<Rc<Scope>> {
    let mut s = parent.clone();
    while let Some(scope) = s {
        if scope.has_variable(name) && !scope.loop_variables.contains(name) {
            return Some(scope);
        }
        s = scope.parent.clone();
    }
    None
}

/// name を関数として持ついちばん近い外側の範囲。
fn scope_of_function(name: &str, parent: &Option<Rc<Scope>>) -> Option<Rc<Scope>> {
    let mut s = parent.clone();
    while let Some(scope) = s {
        if scope.has_function(name) {
            return Some(scope);
        }
        s = scope.parent.clone();
    }
    None
}

fn build_scope(
    body: &[Stmt],
    parent: Option<Rc<Scope>>,
    params: &[String],
    line: u32,
    scopes: &mut Scopes,
) -> LigResult<Rc<Scope>> {
    let mut found = Found::default();
    collect(body, &mut found, &[])?;
    let from_function = |name: &str| function_origin(name, &parent, Some(&found.functions));

    let mut outer_vars: HashSet<String> = HashSet::new();
    let mut outer_funcs: HashSet<String> = HashSet::new();
    let mut s = parent.clone();
    while let Some(scope) = s {
        // ファイルの最上位では、読み込んだ変数は自分の `=` で隠れる（仕様 11）
        let is_parent = parent.as_ref().is_some_and(|p| Rc::ptr_eq(p, &scope));
        if !(scope.imported && is_parent) {
            for v in &scope.variables {
                if !scope.loop_variables.contains(v) {
                    outer_vars.insert(v.clone());
                }
            }
        }
        // 名前の段はファイルの中で当てはめる。読み込んだ関数は名前を縛らない（#36 M9）
        if !scope.imported {
            outer_funcs.extend(scope.functions.iter().cloned());
        }
        s = scope.parent.clone();
    }

    let in_function = !parent.as_ref().is_some_and(|p| p.imported);
    if in_function {
        for (name, at) in &found.assigned.names {
            if let Some(owner) = owner_of_variable(name, &parent) {
                if owner.imported {
                    return err(
                        format!(
                            "{} is a variable of {} and is read-only here",
                            py_repr(name),
                            owner.owners.get(name).cloned().unwrap_or_default()
                        ),
                        *at,
                    );
                }
                // 外の名前に書くときは outer を付ける（仕様 5、#45 の7）
                return err(
                    format!(
                        "{} is an outer variable; write 'outer {} = …' to define it again outside{}",
                        py_repr(name),
                        name,
                        outer_origin(name, &parent)
                    ),
                    *at,
                );
            }
        }
    }
    for (name, at) in &found.outer_assigned.names {
        check_outer_variable(name, *at, &parent)?;
    }
    for (name, at) in &found.functions.names {
        if found.function_defs.contains(name) {
            continue; // 1つの値だけの定義しかない関数の名前だけを見る
        }
        if let Some(s) = scope_of_function(name, &parent) {
            if s.imported {
                return err(
                    format!(
                        "{} is a function of {}; a one-value definition cannot be added to an \
                         imported function",
                        py_repr(name),
                        s.owners.get(name).cloned().unwrap_or_default()
                    ),
                    *at,
                );
            }
            return err(
                format!(
                    "{} is an outer function; write 'outer {}(…) = …' to add a one-value \
                     definition to it{}",
                    py_repr(name),
                    name,
                    function_origin(name, &parent, None)
                ),
                *at,
            );
        }
    }
    for (name, at) in &found.outer_values.names {
        match scope_of_function(name, &parent) {
            None => {
                return err(
                    format!(
                        "there is no outer function {} for outer to add to",
                        py_repr(name)
                    ),
                    *at,
                );
            }
            Some(s) if s.imported => {
                return err(
                    format!(
                        "{} is a function of {}; a one-value definition cannot be added to an \
                         imported function",
                        py_repr(name),
                        s.owners.get(name).cloned().unwrap_or_default()
                    ),
                    *at,
                );
            }
            Some(_) => {}
        }
    }

    for name in params {
        if is_reserved(name) {
            return err(
                format!(
                    "{} is a built-in name and cannot be an argument name",
                    py_repr(name)
                ),
                line,
            );
        }
        if outer_vars.contains(name) {
            return err(
                format!(
                    "the argument name {} is already a variable outside the function{}",
                    py_repr(name),
                    outer_origin(name, &parent)
                ),
                line,
            );
        }
    }
    for (name, at) in &found.loop_names.names {
        if is_reserved(name) {
            return err(
                format!(
                    "{} is a built-in name and cannot be a for variable",
                    py_repr(name)
                ),
                *at,
            );
        }
        if outer_funcs.contains(name) || found.functions.contains(name) {
            return err(
                format!(
                    "{} is a function and cannot be a for variable{}",
                    py_repr(name),
                    from_function(name)
                ),
                *at,
            );
        }
        if let Some(assigned_at) = found.assigned.get(name) {
            return err(
                format!(
                    "{} is a for variable and cannot also be assigned with = (assigned on line {})",
                    py_repr(name),
                    assigned_at
                ),
                *at,
            );
        }
        if outer_vars.contains(name) || params.contains(name) {
            let other = if outer_vars.contains(name) {
                outer_origin(name, &parent)
            } else {
                origin_text(ARGUMENT, line)
            };
            return err(
                format!(
                    "the for variable {} is already a variable outside the loop{}",
                    py_repr(name),
                    other
                ),
                *at,
            );
        }
    }
    for (name, at) in &found.functions.names {
        if is_reserved(name) {
            return err(
                format!(
                    "{} is a built-in name and cannot be a function",
                    py_repr(name)
                ),
                *at,
            );
        }
        if outer_vars.contains(name)
            || params.contains(name)
            || found.assigned.contains(name)
            || found.loop_names.contains(name)
        {
            let other = if outer_vars.contains(name) {
                outer_origin(name, &parent)
            } else if params.contains(name) {
                origin_text(ARGUMENT, line)
            } else if let Some(l) = found.assigned.get(name) {
                origin_text(ASSIGNED, l)
            } else {
                origin_text(FOR_VARIABLE, found.loop_names.get(name).unwrap_or(0))
            };
            return err(
                format!(
                    "{} is a variable and cannot also be a function{}",
                    py_repr(name),
                    other
                ),
                *at,
            );
        }
    }
    let is_func = |name: &str| outer_funcs.contains(name) || found.functions.contains(name);
    for (name, at) in &found.assigned.names {
        if is_func(name) {
            return err(
                format!(
                    "{} is a function and cannot be assigned with ={}",
                    py_repr(name),
                    from_function(name)
                ),
                *at,
            );
        }
    }
    for name in params {
        if is_func(name) {
            return err(
                format!(
                    "the argument name {} is a function{}",
                    py_repr(name),
                    from_function(name)
                ),
                line,
            );
        }
    }

    // この範囲の変数：params、`=` の名前、for の変数（外の変数を除く）。置き場所の番号は、
    // params が先頭から順に並ぶようにする（呼び出しで値を入れるため）。
    let mut own: Vec<String> = Vec::new();
    let mut push = |n: &String| {
        if !outer_vars.contains(n) && !own.contains(n) {
            own.push(n.clone());
        }
    };
    for p in params {
        push(p);
    }
    for (n, _) in &found.assigned.names {
        push(n);
    }
    for (n, _) in &found.loop_names.names {
        push(n);
    }
    let loop_variables: HashSet<String> = found
        .loop_names
        .names
        .iter()
        .map(|(n, _)| n.clone())
        .filter(|n| !outer_vars.contains(n))
        .collect();
    let mut origins = HashMap::new();
    for n in &own {
        let origin = if params.contains(n) {
            (ARGUMENT, line)
        } else if let Some(at) = found.assigned.get(n) {
            (ASSIGNED, at)
        } else {
            (FOR_VARIABLE, found.loop_names.get(n).unwrap_or(0))
        };
        origins.insert(n.clone(), origin);
    }
    let function_lines = found.functions.names.iter().cloned().collect();
    let scope = Rc::new(Scope {
        variables: own,
        functions: found
            .functions
            .names
            .iter()
            .map(|(n, _)| n.clone())
            .collect(),
        loop_variables,
        imported: false,
        owners: HashMap::new(),
        origins,
        function_lines,
        parent,
    });
    for def in &found.definitions {
        let (def_body, def_params) = match &def.kind {
            StmtKind::FunctionDef { body, params, .. }
            | StmtKind::OperatorDef { body, params, .. } => (body, params),
            _ => continue,
        };
        let inner = build_scope(def_body, Some(scope.clone()), def_params, def.line, scopes)?;
        scopes.insert(stmt_key(def), inner);
    }
    Ok(scope)
}

/// `outer 名前 = 式` の名前が、外側の範囲の変数かを確かめる（仕様 5、#45 の7）。
fn check_outer_variable(name: &str, at: u32, parent: &Option<Rc<Scope>>) -> LigResult<()> {
    if let Some(owner) = owner_of_variable(name, parent) {
        if owner.imported {
            return err(
                format!(
                    "{} is a variable of {} and is read-only here; outer cannot define it",
                    py_repr(name),
                    owner.owners.get(name).cloned().unwrap_or_default()
                ),
                at,
            );
        }
        return Ok(());
    }
    let mut s = parent.clone();
    while let Some(scope) = s {
        if scope.loop_variables.contains(name) {
            let other = scope
                .origins
                .get(name)
                .map(|(k, l)| origin_text(k, *l))
                .unwrap_or_default();
            return err(
                format!(
                    "{} is a for variable outside; outer cannot define it{}",
                    py_repr(name),
                    other
                ),
                at,
            );
        }
        if scope.has_function(name) {
            let other = scope
                .function_lines
                .get(name)
                .map(|l| origin_text(FUNCTION, *l))
                .unwrap_or_default();
            return err(
                format!(
                    "{} is a function and cannot be assigned with ={}",
                    py_repr(name),
                    other
                ),
                at,
            );
        }
        s = scope.parent.clone();
    }
    err(
        format!(
            "there is no outer variable {}; outer cannot make a new name outside",
            py_repr(name)
        ),
        at,
    )
}

/// 文の並びから、この範囲で作る名前を集める（中の関数の本体には入らない）。
/// active は、外側の for の変数と、その for の行。
fn collect<'a>(body: &'a [Stmt], found: &mut Found<'a>, active: &[(String, u32)]) -> LigResult<()> {
    for stmt in body {
        match &stmt.kind {
            StmtKind::Assign {
                name, outer: true, ..
            } => found.outer_assigned.set_default(name, stmt.line),
            StmtKind::ValueDef {
                name, outer: true, ..
            } => found.outer_values.set_default(name, stmt.line),
            StmtKind::Assign { name, .. } => found.assigned.set_default(name, stmt.line),
            StmtKind::FunctionDef { name, .. } => {
                found.functions.set_default(name, stmt.line);
                found.function_defs.insert(name.clone());
                found.definitions.push(stmt);
            }
            StmtKind::ValueDef { name, .. } => found.functions.set_default(name, stmt.line),
            StmtKind::OperatorDef { symbol, .. } => {
                // 演算子の本体も、関数の本体と同じく1つの範囲になる（仕様 6）
                if is_reserved(symbol) {
                    return err(
                        format!(
                            "{} is a built-in name and cannot be an operator",
                            py_repr(symbol)
                        ),
                        stmt.line,
                    );
                }
                found.definitions.push(stmt);
            }
            StmtKind::If { branches, orelse } => {
                for (_, branch) in branches {
                    collect(branch, found, active)?;
                }
                if let Some(o) = orelse {
                    collect(o, found, active)?;
                }
            }
            StmtKind::While { body, .. } => collect(body, found, active)?,
            StmtKind::For {
                key, name, body, ..
            } => {
                let names: Vec<String> = key.iter().chain(std::iter::once(name)).cloned().collect();
                for n in &names {
                    if let Some((_, at)) = active.iter().find(|(a, _)| a == n) {
                        return err(
                            format!(
                                "the nested for reuses the variable {}{}",
                                py_repr(n),
                                origin_text(FOR_VARIABLE, *at)
                            ),
                            stmt.line,
                        );
                    }
                    found.loop_names.set_default(n, stmt.line);
                }
                let mut inner: Vec<(String, u32)> = active.to_vec();
                inner.extend(names.into_iter().map(|n| (n, stmt.line)));
                collect(body, found, &inner)?;
            }
            _ => {}
        }
    }
    Ok(())
}
