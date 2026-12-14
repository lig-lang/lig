use crate::syntax::{DotBound, DotLoop, Expr, Kind, Stmt, Symbol, Token};

// Recognize a product added to an accumulator, with an optional named
// intermediate. The runtime checks the actual bindings and values.
pub(super) fn recognize(statement: &Stmt) -> Option<DotLoop> {
    let Kind::For(index, Expr::Vec(items), body) = &statement.kind else { return None; };
    let [(None, Expr::Range(first, last))] = items.as_slice() else { return None; };
    if !matches!(first.as_ref(), Expr::Literal(Token::Int(0))) { return None; }
    let (target, product, intermediate) = match body.as_slice() {
        [update] => {
            let (target, product) = addition(update)?;
            (target, product, None)
        }
        [calculate, update] => {
            let Kind::Set(Expr::Name(intermediate), op, product, false) = &calculate.kind else {
                return None;
            };
            let (target, addend) = addition(update)?;
            let Expr::Name(addend) = addend else { return None; };
            if op != "=" || addend.text != intermediate.text || target.text == intermediate.text {
                return None;
            }
            (target, product, Some(intermediate))
        }
        _ => return None,
    };
    let Expr::Binary(mul, a, b) = product else { return None; };
    if mul.text != "*" || target.text == index.text {
        return None;
    }
    let left = indexed_vector(a, index)?;
    let right = indexed_vector(b, index)?;
    if intermediate.is_some_and(|name| {
        [&index.text, &left.text, &right.text].contains(&&name.text)
    }) {
        return None;
    }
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
        intermediate: intermediate.cloned(),
        left: left.clone(),
        right: right.clone(),
        bound,
        fallback: Box::new(statement.clone()),
    })
}

fn addition(statement: &Stmt) -> Option<(&Symbol, &Expr)> {
    let Kind::Set(Expr::Name(target), op, expression, false) = &statement.kind else {
        return None;
    };
    match (op.as_str(), expression) {
        ("+=", addend) => Some((target, addend)),
        ("=", Expr::Binary(sum, old, addend)) if sum.text == "+" => {
            let Expr::Name(old) = old.as_ref() else { return None; };
            (old.text == target.text).then_some((target, addend.as_ref()))
        }
        _ => None,
    }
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
    fn recognizes_compound_assignment() {
        let statement = parse_one("for i in [0 .. 3]\n    total += a[i] * b[i]");
        let dot = recognize(&statement).expect("eligible dot loop");
        assert!(dot.intermediate.is_none());
    }

    #[test]
    fn retains_the_name_of_a_separate_product() {
        let statement = parse_one("for i in [0 .. 3]\n    product = a[i] * b[i]\n    total += product");
        let dot = recognize(&statement).expect("eligible dot loop");
        assert_eq!(dot.intermediate.unwrap().text, "product");
    }

    #[test]
    fn rejects_an_intermediate_that_changes_a_loop_input() {
        let statement = parse_one("for i in [0 .. 3]\n    a = a[i] * b[i]\n    total += a");
        assert!(recognize(&statement).is_none());
    }

    #[test]
    fn rejects_loop_with_an_additional_statement() {
        let statement = parse_one("for i in [0 .. 3]\n    total = total + a[i] * b[i]\n    print(total)");
        assert!(recognize(&statement).is_none());
    }
}
