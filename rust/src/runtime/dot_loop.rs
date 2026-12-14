use super::*;

impl Vm {
    pub(super) fn try_dot_loop(&mut self, frame: &mut Frame, dot: &syntax::DotLoop) -> bool {
        // A method can assign to an instance field by name.
        if frame.receiver.is_some() {
            return false;
        }

        let Ok(Value::Vec(left)) = self.lookup(frame, &dot.left) else { return false; };
        let count = match &dot.bound {
            syntax::DotBound::LastIndex(last) => {
                if *last < 0 { return true; }
                let Some(count) = usize::try_from(*last).ok().and_then(|last| last.checked_add(1)) else {
                    return false;
                };
                // Keep the interpreter's range size limit.
                if count > MAX_RANGE_LEN { return false; }
                count
            }
            syntax::DotBound::LeftLength(count) => {
                if !matches!(self.lookup(frame, count), Ok(Value::Call(Callable::Builtin(name))) if name == "count") {
                    return false;
                }
                let count = self.vectors[left].len();
                if count > MAX_RANGE_LEN { return false; }
                count
            }
        };
        if count == 0 { return true; }

        let Ok(Value::Vec(right)) = self.lookup(frame, &dot.right) else { return false; };
        let Some(left) = self.vectors[left].get(..count) else { return false; };
        let Some(right) = self.vectors[right].get(..count) else { return false; };
        let Ok(mut total) = self.lookup(frame, &dot.target) else { return false; };
        if total.numeric().is_none() { return false; }
        if self.check_name_assignment(frame, &dot.target).is_err()
            || dot.intermediate.as_ref().is_some_and(|name| self.check_name_assignment(frame, name).is_err())
        {
            return false;
        }
        let mut last_product = None;
        for ((_, left), (_, right)) in left.iter().zip(right) {
            // On overflow or incompatible values, the original loop reports
            // the Error at its original line and retains the original order.
            let Some((next, product)) = accumulate(total, left, right) else { return false; };
            total = next;
            last_product = Some(product);
        }
        // Commit only after success, so the fallback starts with untouched bindings.
        let bindings = frame.local.as_mut().unwrap_or(&mut self.modules[frame.module].globals);
        if let (Some(name), Some(product)) = (&dot.intermediate, last_product) {
            bindings.set(name.slot, product);
        }
        bindings.set(dot.target.slot, total);
        true
    }
}

fn accumulate(total: Value, left: &Value, right: &Value) -> Option<(Value, Value)> {
    if let (Value::Int(total), Value::Int(left), Value::Int(right)) = (&total, left, right) {
        let product = left.checked_mul(*right)?;
        return Some((Value::Int(total.checked_add(product)?), Value::Int(product)));
    }
    let product = numeric_binary("*", left, right)?.ok()?;
    let sum = numeric_binary("+", &total, &product)?.ok()?;
    Some((sum, product))
}
