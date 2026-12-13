//! 組み込みの名前と構文の語（仕様 2）。Python 版の builtins.py・parser.py と同じ並び。

/// 組み込みの関数の名前（入出力の関数を含む）。
pub const BUILTIN_FUNCTIONS: [&str; 42] = [
    "print",
    "tostr",
    "cantostr",
    "tonum",
    "cantonum",
    "count",
    "set",
    "append",
    "contains",
    "find",
    "replace",
    "split",
    "join",
    "upper",
    "pad",
    "lower",
    "trim",
    "startswith",
    "endswith",
    "abs",
    "floor",
    "ceil",
    "round",
    "sqrt",
    "min",
    "max",
    "sum",
    "sort",
    "reverse",
    "random",
    "randint",
    "seed",
    "put",
    "warn",
    "input",
    "readfile",
    "readlines",
    "writefile",
    "appendfile",
    "exists",
    "args",
    "exit",
];

/// 集合の名前。値ではなく、式に書くと Error（仕様 2）。
pub const SET_NAMES: [&str; 6] = ["num", "str", "bool", "func", "vec", "sym"];

/// 真偽値（仕様 2）。
pub const CONSTANTS: [&str; 2] = ["true", "false"];

/// 構文の語。名前（変数や記号）には使えない。
pub const KEYWORDS: [&str; 16] = [
    "if",
    "elif",
    "else",
    "while",
    "for",
    "in",
    "break",
    "next",
    "return",
    "function",
    "operator",
    "comparison",
    "import",
    "export",
    "as",
    "outer",
];

pub fn is_keyword(name: &str) -> bool {
    KEYWORDS.contains(&name)
}

pub fn is_builtin_function(name: &str) -> bool {
    BUILTIN_FUNCTIONS.contains(&name)
}

pub fn is_set_name(name: &str) -> bool {
    SET_NAMES.contains(&name)
}

pub fn is_constant(name: &str) -> bool {
    CONSTANTS.contains(&name)
}

/// 組み込みの名前・集合の名前・構文の語・`and` `or` `not`。名前の順番の1段目なので、
/// 変数・関数・演算子の名前にできない（仕様 2、Python 版の RESERVED）。
pub fn is_reserved(name: &str) -> bool {
    is_builtin_function(name)
        || is_set_name(name)
        || is_constant(name)
        || is_keyword(name)
        || matches!(name, "and" | "or" | "not")
}
