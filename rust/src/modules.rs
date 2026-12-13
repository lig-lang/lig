//! 別のファイルの読み込み（仕様 11。Python 版の modules.py）。
//!
//! 起動したファイルから import をたどり、すべてのファイルを実行前に読んで検査する。
//! 実行は、読み込まれたファイルから、import した順に（深さ優先で）行う（#36 M2）。
//! 同じファイルは一度だけ読み、一度だけ実行する。互いに読み込み合うと Error。

use std::collections::{HashMap, HashSet};
use std::fs;
use std::io;
use std::path::{Component, Path, PathBuf};

use crate::ast::{Program, StmtKind};
use crate::compile::{self, CompileFail, ImportCtx, Symbols};
use crate::error::{LigError, py_repr};
use crate::interp::ModuleCode;
use crate::lexer::{self, SYMBOL_OPERATORS};
use crate::parser::{self, Parser, UserOps};
use crate::resolver::imported_scope;

/// 読んだファイル1つ。
struct Loaded {
    /// 実際のパス（同じファイルかを比べる）
    path: PathBuf,
    /// Error に示す名前（起動したファイルは None）
    name: Option<String>,
    /// 実行する順の番号（検査が終わったときに決まる）
    run: usize,
    exported_vars: Vec<String>,
    exported_funcs: Vec<String>,
    /// export した演算子のうち、語の名前のもの（式を読むときに要る）
    exported_ops: UserOps,
    /// export していない関数の名前（書いた順）
    hidden_funcs: Vec<String>,
}

pub struct Loader {
    base: PathBuf,
    loaded: Vec<Loaded>,
    by_path: HashMap<PathBuf, usize>,
    /// 読んでいる途中のファイル（互いに読み込み合うのを見つける）
    stack: Vec<usize>,
    /// 実行する順に並べたもの
    order: Vec<ModuleCode>,
    syms: Symbols,
}

/// ファイルの読み込みに失敗した理由（Python 版の _read_failure）。
fn read_failure(e: &io::Error) -> String {
    match e.kind() {
        io::ErrorKind::NotFound | io::ErrorKind::NotADirectory => "file not found".into(),
        io::ErrorKind::IsADirectory => "is a directory".into(),
        io::ErrorKind::PermissionDenied => "permission denied".into(),
        _ => {
            let text = e.to_string();
            let text = match text.rfind(" (os error ") {
                Some(i) => &text[..i],
                None => &text,
            };
            if text.is_empty() {
                "cannot read".into()
            } else {
                text.to_lowercase()
            }
        }
    }
}

fn locate(mut e: LigError, name: &Option<String>) -> LigError {
    e.locate(None, name.as_deref());
    e
}

fn parse_fail(f: parser::Fail) -> LigError {
    match f {
        parser::Fail::Lig(e) => e,
        parser::Fail::Deep => LigError::new("the program is nested too deeply"),
    }
}

/// `/` で区切った相対パス。各部分は ASCII の英数字と _ - . だけ（仕様 11、#36 M1）。
fn valid_path(path: &str) -> bool {
    path.ends_with(".lig")
        && path.split('/').all(|part| {
            !part.is_empty()
                && part
                    .bytes()
                    .all(|b| b.is_ascii_alphanumeric() || matches!(b, b'_' | b'.' | b'-'))
        })
}

/// base からの相対パス（Python の os.path.relpath。どちらも実際のパス）。
fn relpath(path: &Path, base: &Path) -> String {
    let p: Vec<Component> = path.components().collect();
    let b: Vec<Component> = base.components().collect();
    let common = p.iter().zip(&b).take_while(|(x, y)| x == y).count();
    let mut parts: Vec<String> = vec!["..".to_string(); b.len() - common];
    for c in &p[common..] {
        parts.push(c.as_os_str().to_string_lossy().into_owned());
    }
    if parts.is_empty() {
        ".".to_string()
    } else {
        parts.join("/")
    }
}

impl Loader {
    /// 起動したファイルを読み、すべてのファイルを検査して、実行する順に返す。
    pub fn load_main(
        main_path: &Path,
        source: &str,
    ) -> Result<(Vec<ModuleCode>, Vec<String>), CompileFail> {
        let real = fs::canonicalize(main_path).unwrap_or_else(|_| main_path.to_path_buf());
        let base = real.parent().map(Path::to_path_buf).unwrap_or_default();
        let mut loader = Loader {
            base,
            loaded: Vec::new(),
            by_path: HashMap::new(),
            stack: Vec::new(),
            order: Vec::new(),
            syms: Symbols::default(),
        };
        loader.load(source, real, None)?;
        Ok((loader.order, loader.syms.names))
    }

    fn name_of(&self, id: usize) -> String {
        let m = &self.loaded[id];
        match &m.name {
            Some(n) => n.clone(),
            None => m
                .path
                .file_name()
                .map(|f| f.to_string_lossy().into_owned())
                .unwrap_or_else(|| "main".into()),
        }
    }

    fn load(
        &mut self,
        source: &str,
        path: PathBuf,
        name: Option<String>,
    ) -> Result<usize, CompileFail> {
        let id = self.loaded.len();
        self.by_path.insert(path.clone(), id);
        self.loaded.push(Loaded {
            path,
            name: name.clone(),
            run: usize::MAX,
            exported_vars: Vec::new(),
            exported_funcs: Vec::new(),
            exported_ops: UserOps::new(),
            hidden_funcs: Vec::new(),
        });
        self.stack.push(id);
        let result = self.check(source, id);
        self.stack.pop();
        match result {
            Ok(code) => {
                self.loaded[id].run = self.order.len();
                self.order.push(code);
                Ok(id)
            }
            Err(CompileFail::Lig(e)) => Err(CompileFail::Lig(locate(e, &name))),
            Err(other) => Err(other),
        }
    }

    /// ファイルを読み、import をたどり、検査して実行の手順にする。
    fn check(&mut self, source: &str, id: usize) -> Result<ModuleCode, CompileFail> {
        let tokens = lexer::tokenize(source)?;
        let mut parser = Parser::new(tokens);
        let imports = parser.parse_imports().map_err(parse_fail)?;
        let mut children: Vec<usize> = Vec::new();
        for (path, line) in imports {
            let child = self.import_file(&path, line, id)?;
            if !children.contains(&child) {
                children.push(child);
            }
        }
        // 読み込んだ名前を、変数・関数・演算子に分ける。読み込んだファイルどうしで名前が
        // 重なったときは、段に関係なく、import した順で先のファイルのものを使う（仕様 11、#36）
        let mut first: Vec<(String, &str, usize)> = Vec::new();
        let mut seen: HashSet<String> = HashSet::new();
        for &c in &children {
            let m = &self.loaded[c];
            let mut vars = m.exported_vars.clone();
            vars.sort();
            let mut funcs = m.exported_funcs.clone();
            funcs.sort();
            let mut ops: Vec<String> = m.exported_ops.keys().cloned().collect();
            ops.sort();
            for (names, kind) in [(vars, "variable"), (funcs, "function"), (ops, "operator")] {
                for n in names {
                    if seen.insert(n.clone()) {
                        first.push((n, kind, c));
                    }
                }
            }
        }
        let pick = |kind: &str| -> Vec<(String, String)> {
            first
                .iter()
                .filter(|(_, k, _)| *k == kind)
                .map(|(n, _, c)| (n.clone(), self.name_of(*c)))
                .collect()
        };
        let variables = pick("variable");
        let functions = pick("function");
        let operator_names: HashSet<String> = first
            .iter()
            .filter(|(_, k, _)| *k == "operator")
            .map(|(n, _, _)| n.clone())
            .collect();
        for &c in &children {
            let ops: UserOps = self.loaded[c]
                .exported_ops
                .iter()
                .filter(|(n, _)| operator_names.contains(*n))
                .map(|(n, f)| (n.clone(), f.clone()))
                .collect();
            parser.add_imported_operators(&ops);
        }
        let body = parser.parse_program()?;
        // export した名前を、読み込む側のために集める
        {
            let m = &mut self.loaded[id];
            for s in &body {
                match &s.kind {
                    StmtKind::Assign {
                        name,
                        exported: true,
                        ..
                    } if !m.exported_vars.contains(name) => m.exported_vars.push(name.clone()),
                    StmtKind::FunctionDef { name, exported, .. } => {
                        if *exported {
                            if !m.exported_funcs.contains(name) {
                                m.exported_funcs.push(name.clone());
                            }
                        } else if !m.hidden_funcs.contains(name) {
                            m.hidden_funcs.push(name.clone());
                        }
                    }
                    StmtKind::OperatorDef {
                        symbol,
                        fixity,
                        exported: true,
                        ..
                    } if !SYMBOL_OPERATORS.contains(&symbol.as_str()) => {
                        m.exported_ops
                            .entry(symbol.clone())
                            .or_default()
                            .insert(*fixity);
                    }
                    _ => {}
                }
            }
        }
        let scope = imported_scope(&variables, &functions);
        // 読み込んだ変数の置き場所：その名前を export した、import した順で最初のファイル
        let mut var_homes = HashMap::new();
        for (name, _) in &variables {
            for &c in &children {
                if self.loaded[c].exported_vars.contains(name) {
                    let run = self.loaded[c].run;
                    if let Some(slot) = self.order[run].compiled.top.variable_slot(name) {
                        var_homes.insert(name.clone(), (run, slot));
                    }
                    break;
                }
            }
        }
        let mut op_keys = Vec::new();
        for &c in &children {
            let run = self.loaded[c].run;
            for key in &self.order[run].compiled.op_keys {
                let usable =
                    SYMBOL_OPERATORS.contains(&key.0.as_str()) || operator_names.contains(&key.0);
                if usable && !op_keys.contains(key) {
                    op_keys.push(key.clone());
                }
            }
        }
        let ctx = ImportCtx {
            // 検査が終わったとき、読み込んだファイルの後ろに並ぶ
            module: self.order.len(),
            scope,
            var_homes,
            op_keys,
        };
        let program = Program {
            body,
            imports: Vec::new(),
        };
        let compiled = compile::compile(&program, &ctx, &mut self.syms)?;
        let mut not_exported = HashMap::new();
        for &c in &children {
            for f in &self.loaded[c].hidden_funcs {
                not_exported
                    .entry(f.clone())
                    .or_insert_with(|| self.name_of(c));
            }
        }
        Ok(ModuleCode {
            name: self.loaded[id].name.clone(),
            compiled,
            imports: children.iter().map(|&c| self.loaded[c].run).collect(),
            not_exported,
            imported_operator_names: operator_names,
        })
    }

    fn import_file(
        &mut self,
        path: &str,
        line: u32,
        importer: usize,
    ) -> Result<usize, CompileFail> {
        if !valid_path(path) {
            return Err(CompileFail::Lig(LigError::at(
                format!(
                    "cannot import {}: write a relative path ending in .lig, using ASCII letters, \
                     digits, _ - . and /",
                    py_repr(path)
                ),
                line,
            )));
        }
        let dir = self.loaded[importer]
            .path
            .parent()
            .map(Path::to_path_buf)
            .unwrap_or_else(|| self.base.clone());
        let fail = |e: &io::Error| {
            CompileFail::Lig(LigError::at(
                format!("cannot import {path}: {}", read_failure(e)),
                line,
            ))
        };
        let real = fs::canonicalize(dir.join(path)).map_err(|e| fail(&e))?;
        if let Some(i) = self.stack.iter().position(|&m| self.loaded[m].path == real) {
            let mut chain: Vec<String> = self.stack[i..].iter().map(|&m| self.name_of(m)).collect();
            chain.push(self.name_of(self.stack[i]));
            return Err(CompileFail::Lig(LigError::at(
                format!("import cycle: {}", chain.join(" -> ")),
                line,
            )));
        }
        if let Some(&id) = self.by_path.get(&real) {
            return Ok(id);
        }
        let data = fs::read(&real).map_err(|e| fail(&e))?;
        let name = Some(relpath(&real, &self.base));
        let source = lexer::decode_source(&data).map_err(|e| CompileFail::Lig(locate(e, &name)))?;
        self.load(&source, real, name)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn paths() {
        assert!(valid_path("lib/shapes.lig"));
        assert!(valid_path("../a-b_c.d.lig"));
        assert!(!valid_path("/abs.lig"));
        assert!(!valid_path("a b.lig"));
        assert!(!valid_path("a\\\\b.lig"));
        assert!(!valid_path("a.txt"));
        assert!(!valid_path("a//b.lig"));
        assert_eq!(
            relpath(Path::new("/x/y/lib/a.lig"), Path::new("/x/y")),
            "lib/a.lig"
        );
        assert_eq!(
            relpath(Path::new("/x/z/a.lig"), Path::new("/x/y")),
            "../z/a.lig"
        );
    }
}
