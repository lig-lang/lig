mod ml;
mod width;

pub(super) fn character_width(c: char) -> usize { width::width(c) }

use super::*;

impl Vm {
    pub(super) fn builtin(&mut self, frame: &Frame, name: &str, args: Entries) -> Result<Value> {
        let (options, positional): (Entries, Entries) = args.into_iter().partition(|(name, _)| name.is_some());
        let values: Vec<_> = positional.into_iter().map(|(_, v)| v).collect();
        match (name, values.as_slice()) {
            ("tostr", [value]) => {
                if options.is_empty() {
                    if !self.can_convert(value, &mut HashSet::new()) {
                        return Err("cannot convert a function to str".into());
                    }
                    return Ok(Value::string(self.display(value)));
                }
                let mut digits = None;
                let mut separator = None;
                for (key, option) in options {
                    match (key.as_deref(), option) {
                        (Some("digits"), Value::Int(n)) => digits = Some(length(n)?),
                        (Some("sep"), Value::Str(s)) if !s.is_empty() => separator = Some(s),
                        _ => return Err("invalid tostr option".into()),
                    }
                }
                return format_number(value, digits, separator.as_deref()).map(Value::string);
            }
            ("pad", [Value::Str(s), Value::Int(n)]) => {
                let right = match options.as_slice() {
                    [] => false,
                    [(Some(key), Value::Str(value))] if key == "align" && matches!(value.as_ref(), "left" | "right") =>
                        value.as_ref() == "right",
                    _ => return Err("pad expects align: left or right".into()),
                };
                let count = length(*n)?.saturating_sub(s.chars().map(width::width).sum());
                let padding = " ".repeat(count);
                return Ok(Value::string(if right { format!("{padding}{s}") } else { format!("{s}{padding}") }));
            }
            ("sort" | "min" | "max", [target]) => {
                let key = match options.as_slice() {
                    [] => None,
                    [(Some(name), value @ Value::Call(_))] if name == "key" => Some(value.clone()),
                    _ => return Err("expected a function passed as a named key argument".into()),
                };
                return self.rank(frame, name, target, key);
            }
            _ if !options.is_empty() => return Err(format!("invalid named arguments to {name}")),
            _ => {}
        }

        match (name, values.as_slice()) {
            ("cantostr", [value]) => Ok(Value::Bool(self.can_convert(value, &mut HashSet::new()))),
            ("tonum" | "cantonum", [Value::Str(s)]) => {
                let parsed = syntax::number(s).and_then(|token| literal_token(&token));
                if name == "cantonum" { Ok(Value::Bool(parsed.is_ok())) } else { parsed }
            }
            ("lig_compiler_scalar", [Value::Int(value)]) => {
                let character = u32::try_from(*value).ok().and_then(char::from_u32)
                    .ok_or("invalid Unicode scalar")?;
                Ok(Value::string(character.to_string()))
            }
            ("lig_compiler_path", [Value::Str(path)]) => {
                let result = fs::canonicalize(&*compiler_path_name(path)).and_then(|path| {
                    path.into_os_string().into_string().map(|path| {
                        if cfg!(windows) { Value::string(path.replace('\\', "/")) } else { Value::string(path) }
                    }).map_err(|_| {
                        io::Error::new(io::ErrorKind::InvalidData, "path is not valid UTF-8")
                    })
                });
                Ok(self.io_result(result))
            }
            ("contains", [Value::Str(s), Value::Str(t)]) => Ok(Value::Bool(s.contains(t.as_ref()))),
            ("find", [Value::Str(s), Value::Str(t)]) => {
                let byte = s.find(t.as_ref()).ok_or("text not found")?;
                Ok(Value::Int(s[..byte].chars().count() as i64))
            }
            ("replace", [Value::Str(s), Value::Str(from), Value::Str(to)]) if !from.is_empty() =>
                Ok(Value::string(s.replace(from.as_ref(), to))),
            ("split", [Value::Str(s), Value::Str(sep)]) if !sep.is_empty() => {
                Ok(Value::vector(s.split(sep.as_ref()).map(|item| (None, Value::Str(item.into()))).collect()))
            }
            ("join", [Value::Vec(vector), Value::Str(sep)]) => {
                let entries = vector.entries();
                let values = entries.iter().map(|(_, value)| match value {
                    Value::Str(s) => Ok(s.as_ref()),
                    _ => Err("join expects a vector of strings"),
                }).collect::<std::result::Result<Vec<_>, _>>()?;
                Ok(Value::string(values.join(sep)))
            }
            ("upper", [Value::Str(s)]) => Ok(Value::string(s.to_uppercase())),
            ("lower", [Value::Str(s)]) => Ok(Value::string(s.to_lowercase())),
            ("trim", [Value::Str(s)]) => Ok(Value::Str(s.trim().into())),
            ("startswith", [Value::Str(s), Value::Str(t)]) => Ok(Value::Bool(s.starts_with(t.as_ref()))),
            ("endswith", [Value::Str(s), Value::Str(t)]) => Ok(Value::Bool(s.ends_with(t.as_ref()))),
            ("sum", [Value::Vec(vector)]) => {
                let mut total = Value::Int(0);
                for (_, value) in vector.entries().iter() {
                    total = numeric_binary("+", &total, value).ok_or("sum expects numbers")??;
                }
                Ok(total)
            }
            ("reverse", [Value::Vec(vector)]) => {
                let entries = vector.entries().iter().rev().cloned().collect();
                Ok(Value::vector(entries))
            }
            ("reverse", [Value::Str(s)]) => Ok(Value::string(s.chars().rev().collect())),
            ("set", [Value::Vec(vector), index, value]) => {
                let mut data = vector.entries().clone();
                match Index::from(index.clone())? {
                    Index::Offset(n) => {
                        let offset = normalize_index(n, data.len())?;
                        data[offset].1 = value.clone();
                    }
                    Index::Key(name) => {
                        let (_, target) = data.iter_mut().find(|(key, _)| key.as_deref() == Some(&name))
                            .ok_or_else(|| format!("unknown key {name:?}"))?;
                        *target = value.clone();
                    }
                }
                Ok(Value::vector(data))
            }
            ("set", [Value::Str(s), Value::Int(index), Value::Str(value)]) if value.chars().count() == 1 => {
                let offset = normalize_index(*index, s.chars().count())?;
                let new = value.chars().next().ok_or("expected one character")?;
                Ok(Value::string(s.chars().enumerate().map(|(i, c)| if i == offset { new } else { c }).collect()))
            }
            ("append", [Value::Vec(vector), value]) => {
                let mut data = vector.entries().clone();
                data.push((None, value.clone()));
                Ok(Value::vector(data))
            }
            ("append", [Value::Str(s), Value::Str(value)]) if value.chars().count() == 1 => {
                Ok(Value::string(format!("{s}{value}")))
            }
            ("exists", [Value::Str(path)]) => Ok(Value::Bool(Path::new(path.as_ref()).is_file())),
            // The compiler reads sources with their BOM so that it can reject them.
            ("readfile" | "readlines" | "lig_compiler_source", [Value::Str(path)]) => {
                let result = fs::read_to_string(&*compiler_path_name(path)).map(|file| {
                    let body = if name == "lig_compiler_source" { &file } else { file.strip_prefix('\u{feff}').unwrap_or(&file) };
                    let file = body.replace("\r\n", "\n");
                    if name != "readlines" { Value::string(file) }
                    else {
                        let items = file.split_terminator('\n').map(|line| (None, Value::Str(line.into()))).collect();
                        Value::vector(items)
                    }
                });
                Ok(self.io_result(result))
            }
            ("writefile" | "appendfile", [Value::Str(path), Value::Str(s)]) => {
                let result = if name == "writefile" {
                    fs::write(path.as_ref(), s.as_bytes())
                } else {
                    fs::OpenOptions::new().create(true).append(true).open(path.as_ref())
                        .and_then(|mut file| file.write_all(s.as_bytes()))
                };
                Ok(self.io_result(result.map(|_| Value::Bool(true))))
            }
            ("input", [] | [Value::Str(_)]) => {
                terminal::forget_repeats();
                if let [Value::Str(prompt)] = values.as_slice() {
                    let mut out = io::stdout().lock();
                    write!(out, "{prompt}").and_then(|_| out.flush()).map_err(|err| err.to_string())?;
                }
                let mut line = String::new();
                let input = io::stdin().read_line(&mut line).and_then(|count| {
                    if count == 0 { return Err(io::Error::from(io::ErrorKind::UnexpectedEof)); }
                    if line.ends_with('\n') {
                        line.pop();
                        if line.ends_with('\r') { line.pop(); }
                    }
                    Ok(Value::string(line))
                });
                Ok(self.io_result(input))
            }
            ("readkey", []) => terminal::readkey().map(Value::string),
            ("seed", [Value::Int(seed)]) => {
                self.rng = Random::seeded(*seed as u64);
                Ok(Value::Void)
            }
            ("random", []) => Ok(Value::Real((self.rng.next() >> 11) as f64 * (1.0 / 9007199254740992.0))),
            ("randint", [Value::Int(a), Value::Int(b)]) if a <= b => {
                Ok(Value::Int(self.rng.integer(*a, *b)))
            }
            ("calldll", [Value::Str(path), Value::Str(name), Value::Str(text)]) =>
                super::dll::call(&self.modules[frame.module].path, path, name, text).map(Value::string),
            ("exp" | "log" | "dot" | "matvec", values) => self.ml_builtin(name, values),
            _ => self.basic_builtin(name, values),
        }
    }

    fn can_convert(&self, value: &Value, visiting: &mut HashSet<usize>) -> bool {
        match value {
            Value::Call(_) => false,
            Value::Vec(vector) => {
                if !visiting.insert(vector.address()) { return true; }
                let valid = vector.entries().iter().all(|(_, v)| self.can_convert(v, visiting));
                visiting.remove(&vector.address());
                valid
            }
            _ => true,
        }
    }

    fn rank(&mut self, frame: &Frame, name: &str, target: &Value, key: Option<Value>) -> Result<Value> {
        if let ("min" | "max", None, Value::Vec(vector)) = (name, &key, target) {
            let entries = vector.entries();
            let mut values = entries.iter().map(|(_, value)| value);
            let mut best = values.next().ok_or("cannot select from an empty sequence")?;
            let kind = best.kind();
            if !matches!(kind, "num" | "str") {
                return Err("ordering keys must be all num or all str".into());
            }
            for value in values {
                if value.kind() != kind {
                    return Err("ordering keys must be all num or all str".into());
                }
                if better_rank(name, value, best) {
                    best = value;
                }
            }
            return Ok(best.clone());
        }

        let str_input = matches!(target, Value::Str(_));
        let values: Entries = match target {
            Value::Vec(vector) => vector.entries().clone(),
            Value::Str(s) => s.chars().map(|c| (None, Value::string(c.to_string()))).collect(),
            _ => return Err("expected vec or str".into()),
        };
        let mut ranked: Vec<(Value, (Option<String>, Value))> = Vec::with_capacity(values.len());
        for item in values {
            let value = match &key {
                Some(f) => self.call(frame, f.clone(), vec![(None, item.1.clone())])?,
                None => item.1.clone(),
            };
            if !matches!(value.kind(), "num" | "str") || ranked.first().is_some_and(|(first, _)| first.kind() != value.kind()) {
                return Err("ordering keys must be all num or all str".into());
            }
            ranked.push((value, item));
        }
        if name == "sort" {
            ranked.sort_by(|(a, _), (b, _)| rank_cmp(a, b));
            let items: Entries = ranked.into_iter().map(|(_, item)| item).collect();
            if str_input {
                let mut value = String::new();
                for (_, item) in items {
                    let Value::Str(character) = item else { unreachable!("string iteration yields strings"); };
                    value.push_str(&character);
                }
                Ok(Value::string(value))
            } else {
                Ok(Value::vector(items))
            }
        } else {
            let mut iter = ranked.into_iter();
            let mut best = iter.next().ok_or("cannot select from an empty sequence")?;
            for next in iter {
                if better_rank(name, &next.0, &best.0) {
                    best = next;
                }
            }
            Ok((best.1).1)
        }
    }
}

fn compiler_path_name(path: &str) -> std::borrow::Cow<'_, str> {
    if cfg!(windows) && path.starts_with("//?/") {
        std::borrow::Cow::Owned(path.replace('/', "\\"))
    } else {
        std::borrow::Cow::Borrowed(path)
    }
}

fn rank_cmp(a: &Value, b: &Value) -> Ordering {
    match (a, b) {
        (Value::Str(a), Value::Str(b)) => a.cmp(b),
        _ => number_cmp(a, b),
    }
}

fn better_rank(name: &str, candidate: &Value, best: &Value) -> bool {
    let ordering = rank_cmp(candidate, best);
    (name == "max" && ordering.is_gt()) || (name == "min" && ordering.is_lt())
}

pub(super) fn io_reason(error: &io::Error) -> String {
    match error.kind() {
        io::ErrorKind::NotFound => "file not found".into(),
        io::ErrorKind::PermissionDenied => "permission denied".into(),
        io::ErrorKind::IsADirectory => "is a directory".into(),
        io::ErrorKind::InvalidData => "not valid UTF-8".into(),
        io::ErrorKind::InvalidInput => "invalid path".into(),
        io::ErrorKind::UnexpectedEof => "end of input".into(),
        _ => error.to_string().to_ascii_lowercase(),
    }
}

fn length(n: i64) -> Result<usize> {
    usize::try_from(n).ok().filter(|n| *n <= 1_000_000).ok_or_else(|| "size out of range".into())
}

pub(super) fn format_real(n: f64) -> String {
    if n != 0.0 && !(1e-4..1e16).contains(&n.abs()) {
        return format!("{n:e}");
    }
    let mut text = n.to_string();
    if !text.contains('.') { text.push_str(".0"); }
    text
}

fn format_number(value: &Value, digits: Option<usize>, separator: Option<&str>) -> Result<String> {
    let mut text = match (value, digits) {
        (Value::Int(n), Some(digits)) => round_decimal(n.unsigned_abs().to_string(), 0, digits, *n < 0),
        (Value::Real(n), Some(digits)) => {
            let (exact, scale) = exact_decimal(n.abs());
            round_decimal(exact, scale, digits, *n < 0.0)
        }
        (Value::Int(n), None) => n.to_string(),
        (Value::Real(n), None) if separator.is_some() => {
            let mut text = n.to_string();
            if !text.contains('.') { text.push_str(".0"); }
            text
        }
        (Value::Real(n), None) => format_real(*n),
        _ => return Err("tostr formatting needs a number".into()),
    };
    if let Some(sep) = separator {
        let start = usize::from(text.starts_with('-'));
        let end = text.find('.').unwrap_or(text.len());
        for i in (start + 1..end).rev().filter(|i| (end - i) % 3 == 0) {
            text.insert_str(i, sep);
        }
    }
    Ok(text)
}

// Expand the exact IEEE 754 value before rounding. Decimal literals such as
// 2.675 have a binary value just below the decimal halfway point.
fn exact_decimal(n: f64) -> (String, usize) {
    let bits = n.to_bits();
    let exponent = ((bits >> 52) & 0x7ff) as i32;
    let fraction = bits & ((1 << 52) - 1);
    let (mantissa, power) = if exponent == 0 { (fraction, -1074) } else { (fraction | (1 << 52), exponent - 1075) };
    if mantissa == 0 { return ("0".into(), 0); }
    let mut digits: Vec<_> = mantissa.to_string().bytes().rev().map(|c| c - b'0').collect();
    let factor = if power < 0 { 5 } else { 2 };
    for _ in 0..power.unsigned_abs() {
        let mut carry = 0;
        for digit in &mut digits {
            let product = *digit * factor + carry;
            *digit = product % 10;
            carry = product / 10;
        }
        if carry != 0 { digits.push(carry); }
    }
    (digits.into_iter().rev().map(|d| char::from(d + b'0')).collect(), (-power).max(0) as usize)
}

fn round_decimal(mut exact: String, scale: usize, digits: usize, negative: bool) -> String {
    if exact.len() <= scale { exact = format!("{}{}", "0".repeat(scale + 1 - exact.len()), exact); }
    let mut rounded = if digits < scale {
        let end = exact.len() - (scale - digits);
        let round_up = exact.as_bytes()[end] >= b'5';
        let mut kept = exact.into_bytes();
        kept.truncate(end);
        if round_up {
            let mut carry = true;
            for d in kept.iter_mut().rev() {
                if *d == b'9' { *d = b'0'; } else { *d += 1; carry = false; break; }
            }
            if carry { kept.insert(0, b'1'); }
        }
        kept.into_iter().map(char::from).collect::<String>()
    } else {
        exact.push_str(&"0".repeat(digits - scale));
        exact
    };
    let is_zero = rounded.bytes().all(|b| b == b'0');
    if digits > 0 { rounded.insert(rounded.len() - digits, '.'); }
    if negative && !is_zero { rounded.insert(0, '-'); }
    rounded
}

pub(super) struct Random([u64; 4]);

impl Default for Random {
    fn default() -> Self {
        let timestamp = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH)
            .unwrap_or_default().as_nanos() as u64;
        Self::seeded(timestamp ^ u64::from(std::process::id()))
    }
}

impl Random {
    fn seeded(mut seed: u64) -> Self {
        let mut state = [0; 4];
        for slot in &mut state {
            seed = seed.wrapping_add(0x9e3779b97f4a7c15);
            let z = (seed ^ (seed >> 30)).wrapping_mul(0xbf58476d1ce4e5b9);
            let z = (z ^ (z >> 27)).wrapping_mul(0x94d049bb133111eb);
            *slot = z ^ (z >> 31);
        }
        Self(state)
    }

    fn next(&mut self) -> u64 {
        let [a, b, c, d] = &mut self.0;
        let result = b.wrapping_mul(5).rotate_left(7).wrapping_mul(9);
        let t = *b << 17;
        *c ^= *a;
        *d ^= *b;
        *b ^= *c;
        *a ^= *d;
        *c ^= t;
        *d = d.rotate_left(45);
        result
    }

    fn integer(&mut self, a: i64, b: i64) -> i64 {
        let span = (i128::from(b) - i128::from(a) + 1) as u128;
        let space = 1u128 << 64;
        if span == space { return self.next() as i64; }
        let limit = space - space % span;
        loop {
            let draw = u128::from(self.next());
            if draw < limit { return (i128::from(a) + (draw % span) as i128) as i64; }
        }
    }
}
