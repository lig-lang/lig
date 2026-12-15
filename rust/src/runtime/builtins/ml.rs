use super::*;

impl Vm {
    pub(super) fn ml_builtin(&mut self, name: &str, args: &[Value]) -> Result<Value> {
        match (name, args) {
            ("mlexp", [value]) => finite(number(value, "exp")?.exp()),
            ("mllog", [value]) => {
                let value = number(value, "log")?;
                if value <= 0.0 {
                    return Err("log requires a positive number".into());
                }
                finite(value.ln())
            }
            ("mldot", [Value::Vec(left), Value::Vec(right)]) => {
                let right_entries = self.vector_entries(*right);
                let right = right_entries.iter().map(|(_, value)| number(value, "dot"));
                finite(dot(&self.vector_entries(*left), right, "dot")?)
            }
            ("mlmatvec", [Value::Vec(matrix), Value::Vec(vector)]) => {
                let vector = self.vector_entries(*vector).iter()
                    .map(|(_, value)| number(value, "matvec")).collect::<Result<Vec<_>>>()?;
                let rows = self.vector_entries(*matrix);
                let mut result = Vec::with_capacity(rows.len());
                for (_, row) in rows.iter() {
                    let Value::Vec(row) = row else {
                        return Err("matvec requires a matrix with vector rows".into());
                    };
                    let value = dot(&self.vector_entries(*row), vector.iter().copied().map(Ok), "matvec")?;
                    result.push((None, finite(value)?));
                }
                Ok(self.vector(result))
            }
            _ => Err(format!("invalid arguments to {name}")),
        }
    }
}

fn number(value: &Value, operation: &str) -> Result<f64> {
    value.numeric().ok_or_else(|| format!("{operation} requires numeric values"))
}

fn dot(
    left: &[(Option<String>, Value)],
    right: impl ExactSizeIterator<Item = Result<f64>>,
    operation: &str,
) -> Result<f64> {
    if left.len() != right.len() {
        return Err(format!(
            "{operation} dimension mismatch: {} and {}",
            left.len(),
            right.len()
        ));
    }

    let mut sum = 0.0;
    for ((_, left), right) in left.iter().zip(right) {
        sum += number(left, operation)? * right?;
    }
    Ok(sum)
}
