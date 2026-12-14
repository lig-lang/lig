use super::*;

impl Vm {
    pub(super) fn try_dot_loop(&mut self, frame: &mut Frame, dot: &syntax::DotLoop) -> bool {
        // A method can assign to an instance field by name. A surrounding
        // for can also make the accumulator name read-only.
        if frame.receiver.is_some() || frame.iteration.iter().any(|(slot, _)| *slot == dot.target.slot) {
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
        for ((_, left), (_, right)) in left.iter().zip(right) {
            // On overflow or incompatible values, the original loop reports
            // the Error at its original line and retains the original order.
            let Some(next) = accumulate(total, left, right) else { return false; };
            total = next;
        }
        self.assign(frame, Location::Name(&dot.target), total).is_ok()
    }
}

fn accumulate(total: Value, left: &Value, right: &Value) -> Option<Value> {
    if let (Value::Int(total), Value::Int(left), Value::Int(right)) = (&total, left, right) {
        return total.checked_add(left.checked_mul(*right)?).map(Value::Int);
    }
    let product = numeric_binary("*", left, right)?.ok()?;
    numeric_binary("+", &total, &product)?.ok()
}
