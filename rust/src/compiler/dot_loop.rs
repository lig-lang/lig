use crate::syntax::{DotBound, DotLoop, Expr, Kind, Stmt, Symbol, Token};

// Only recognize a single, side-effect-free arithmetic update. The runtime
// checks the actual bindings and values before executing the faster loop.
pub(super) fn recognize(statement: &Stmt) -> Option<DotLoop> {
    let Kind::For(index, Expr::Range(first, last), body) = &statement.kind else { return None; };
    if !matches!(first.as_ref(), Expr::Literal(Token::Int(0))) { return None; }
    let [update] = body.as_slice() else { return None; };
    let Kind::Set(Expr::Name(target), op, Expr::Binary(sum, old, product), false) = &update.kind else {
        return None;
    };
    let Expr::Name(old) = old.as_ref() else { return None; };
    let Expr::Binary(mul, a, b) = product.as_ref() else { return None; };
    if op != "=" || sum.text != "+" || mul.text != "*" || old.text != target.text || target.text == index.text {
        return None;
    }
    let left = indexed_vector(a, index)?;
    let right = indexed_vector(b, index)?;
    let bound = match last.as_ref() {
        Expr::Literal(Token::Int(last)) => DotBound::LastIndex(*last),
        Expr::Binary(op, count, one) if op.text == "-" && matches!(one.as_ref(), Expr::Literal(Token::Int(1))) => {
            let Expr::Call(function, args) = count.as_ref() else { return None; };
            let Expr::Name(function) = function.as_ref() else { return None; };
            let [(None, Expr::Name(vector))] = args.as_slice() else { return None; };
            if function.text != "count" || vector.text != left.text { return None; }
            DotBound::LeftLength(function.clone())
        }
        _ => return None,
    };
    Some(DotLoop {
        target: target.clone(),
        left: left.clone(),
        right: right.clone(),
        bound,
        fallback: Box::new(statement.clone()),
    })
}

fn indexed_vector<'a>(expr: &'a Expr, index: &Symbol) -> Option<&'a Symbol> {
    let Expr::Get(base, item) = expr else { return None; };
    let Expr::Name(base) = base.as_ref() else { return None; };
    let Expr::Name(item) = item.as_ref() else { return None; };
    (item.text == index.text && base.text != index.text).then_some(base)
}
