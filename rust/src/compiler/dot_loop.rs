use crate::syntax::{DotBound, DotLoop, Expr, Kind, Stmt, Symbol, Token};

// Only recognize a single, side-effect-free arithmetic update. The runtime
// checks the actual bindings and values before executing the faster loop.
pub(super) fn recognize(statement: &Stmt) -> Option<DotLoop> {
    let Kind::For(index, Expr::Vec(items), body) = &statement.kind else { return None; };
    let [(None, Expr::Range(first, last))] = items.as_slice() else { return None; };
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

#[cfg(test)]
mod tests {
    use super::*;
    use crate::syntax::{lex, parse, Ops};

    fn parse_one(source: &str) -> Stmt {
        parse(&lex(source).unwrap(), &Ops::default()).unwrap().body.remove(0)
    }

    #[test]
    fn recognizes_vector_range_for_dot() {
        let statement = parse_one("for i in [0 .. count(a) - 1]\n    total = total + a[i] * b[i]");
        let dot = recognize(&statement).expect("eligible dot loop");
        assert_eq!(dot.target.text, "total");
        assert!(matches!(dot.bound, DotBound::LeftLength(ref name) if name.text == "count"));
    }

    #[test]
    fn rejects_loop_with_an_additional_statement() {
        let statement = parse_one("for i in [0 .. 3]\n    total = total + a[i] * b[i]\n    print(total)");
        assert!(recognize(&statement).is_none());
    }
}
