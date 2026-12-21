use super::*;

pub(crate) struct Placement {
    pub file: PathBuf,
    pub source_line: usize,
    pub name: String,
    pub address: usize,
    pub memory_line: usize,
    pub source: String,
    pub end: Option<usize>,
}

pub(super) fn read(path: &Path) -> Result<Vec<Placement>> {
    let source = match fs::read_to_string(path) {
        Ok(source) => source,
        Err(error) if error.kind() == std::io::ErrorKind::NotFound => return Ok(Vec::new()),
        Err(error) => return Err(format!("{}: {error}", path.display())),
    };
    let directory = path.parent().unwrap_or(Path::new("."));
    let mut file = None;
    let mut placements = Vec::new();
    for (index, line) in source.lines().enumerate() {
        let memory_line = index + 1;
        let error = |message: &str| format!("{message}\n{}\n({})", source_context(memory_line, line, None), path.display());
        let raw = line;
        let line = line.trim();
        if line.is_empty() || line.starts_with("//") { continue; }
        if let Some(header) = line.strip_prefix('#') {
            let (name, rest) = header.trim_start().strip_prefix('"')
                .and_then(|value| value.split_once('"'))
                .ok_or_else(|| error("expected a quoted source file name after #"))?;
            let rest = rest.trim();
            if name.is_empty() || !(rest.is_empty() || rest.starts_with("//")) {
                return Err(error("expected a quoted source file name after #"));
            }
            file = Some(directory.join(name).canonicalize()
                .map_err(|cause| error(&format!("cannot open source file {name:?}: {cause}")))?);
            continue;
        }
        let tokens: Vec<_> = line.split_once("//").map_or(line, |(before, _)| before)
            .split_whitespace().collect();
        let (source_line, name, address, end) = match tokens.as_slice() {
            ["line", line, name, address] => (line, *name, address, None),
            ["line", line, name, address, "..", end] if name.ends_with(".body") => {
                (line, name.strip_suffix(".body").unwrap(), address, Some(parse_address(end).map_err(error)?))
            }
            _ => return Err(error("expected line NUMBER NAME @0xADDRESS or NAME.body @0xSTART .. @0xEND")),
        };
        let source_line = source_line.parse::<usize>().ok().filter(|line| *line != 0)
            .ok_or_else(|| error("source line must be a positive integer"))?;
        let address = parse_address(address).map_err(error)?;
        placements.push(Placement {
            file: file.clone().ok_or_else(|| error("missing source file header"))?,
            source_line, name: name.into(), address, memory_line, source: raw.into(), end,
        });
    }
    Ok(placements)
}

fn parse_address(text: &str) -> std::result::Result<usize, &'static str> {
    text.strip_prefix("@0x")
        .filter(|value| !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_hexdigit()))
        .and_then(|value| usize::from_str_radix(value, 16).ok())
        .ok_or("invalid hexadecimal memory slot")
}

impl Placement {
    pub fn is_vector_definition(&self, program: &Program) -> bool {
        vector_definition(&program.body, self)
    }
    pub fn exists_in(&self, program: &Program) -> bool {
        declarations(&program.body, self)
            || program.functions.iter().any(|(f, _)| self.in_function(f))
    }

    fn in_function(&self, function: &Function) -> bool {
        (function.line == self.source_line
            && (function.name == self.name || function.params.contains(&self.name)))
            || declarations(&function.body, self)
    }
}

fn vector_definition(body: &[Stmt], placement: &Placement) -> bool {
    body.iter().any(|statement| match &statement.kind {
        Kind::Set(Expr::Name(name), op, Expr::Address(inner), _) if matches!(inner.as_ref(), Expr::Vec(_)) => {
            statement.line == placement.source_line && name.text == placement.name && op == "="
        }
        Kind::For(_, _, body) | Kind::Loop(_, body) => vector_definition(body, placement),
        Kind::If(_, yes, no) => vector_definition(yes, placement) || vector_definition(no, placement),
        _ => false,
    })
}

#[derive(Clone, Copy)]
pub(crate) struct Layout {
    pub module: usize,
    pub line: usize,
    pub name_slot: usize,
    pub binding: usize,
    pub start: usize,
    pub end: usize,
}

const WORD: usize = size_of::<u64>();
const BLOCK: usize = 64;

#[derive(Clone, Default)]
#[repr(align(64))]
struct Block([u64; BLOCK / WORD]);

#[derive(Default)]
pub(super) struct Arena {
    base: usize,
    blocks: Vec<Block>,
    occupied: HashSet<usize>,
}

impl Arena {
    pub fn new(layouts: &[Layout]) -> Result<Self> {
        if layouts.is_empty() { return Ok(Self::default()); }
        let mut ranges = Vec::new();
        for layout in layouts {
            let binding_end = layout.binding.checked_add(WORD).ok_or("memory address out of range")?;
            if layout.start >= layout.end || [layout.binding, layout.start, layout.end]
                .iter().any(|address| address % WORD != 0)
            {
                return Err("vector body memory ranges must be nonempty and 8-byte aligned".into());
            }
            ranges.extend([(layout.binding, binding_end), (layout.start, layout.end)]);
        }
        ranges.sort_unstable();
        if ranges.windows(2).any(|pair| pair[0].1 > pair[1].0) {
            return Err("overlapping vector body memory ranges or bindings".into());
        }
        let base = ranges[0].0 / BLOCK * BLOCK;
        let size = ranges.last().unwrap().1 - base;
        if size > 16 * 1024 * 1024 { return Err("vector body arena exceeds 16 MiB".into()); }
        Ok(Self { base, blocks: vec![Block::default(); size.div_ceil(BLOCK)], occupied: HashSet::new() })
    }

    pub fn get(&self, address: usize) -> u64 {
        let index = address - self.base;
        self.blocks[index / BLOCK].0[index % BLOCK / WORD]
    }

    pub fn set(&mut self, address: usize, value: u64) {
        let index = address - self.base;
        self.blocks[index / BLOCK].0[index % BLOCK / WORD] = value;
    }

    pub fn place(&mut self, layout: Layout, values: &Entries) -> Result<bool> {
        if self.occupied.contains(&layout.start) { return Ok(false); }
        if values.iter().any(|(key, value)| key.is_some() || Self::encode(value).is_none()) {
            return Ok(false);
        }
        let capacity = (layout.end - layout.start - WORD) / (2 * WORD);
        if values.len() > capacity { return Err("vector body does not fit in its memory range".into()); }
        self.occupied.insert(layout.start);
        self.set(layout.start, values.len() as u64);
        for (index, (_, value)) in values.iter().enumerate() {
            self.set_element(layout.start, index, value);
        }
        Ok(true)
    }

    pub fn release(&mut self, start: usize) {
        self.occupied.remove(&start);
    }

    fn encode(value: &Value) -> Option<(u64, u64)> {
        match value {
            Value::Int(number) => Some((0, *number as u64)),
            Value::Real(number) => Some((1, number.to_bits())),
            _ => None,
        }
    }

    pub fn set_element(&mut self, start: usize, index: usize, value: &Value) -> bool {
        let Some((kind, data)) = Self::encode(value) else { return false; };
        let address = start + WORD + index * (2 * WORD);
        self.set(address, kind);
        self.set(address + WORD, data);
        true
    }

    pub fn element(&self, start: usize, index: usize) -> Value {
        let address = start + WORD + index * (2 * WORD);
        let data = self.get(address + WORD);
        if self.get(address) == 0 { Value::Int(data as i64) }
        else { Value::Real(f64::from_bits(data)) }
    }
}

fn declarations(body: &[Stmt], placement: &Placement) -> bool {
    body.iter().any(|statement| {
        let on_line = statement.line == placement.source_line;
        match &statement.kind {
            Kind::Set(Expr::Name(name), _, _, _) => on_line && name.text == placement.name,
            Kind::For(name, _, body) => (on_line && name.text == placement.name) || declarations(body, placement),
            Kind::Loop(_, body) => declarations(body, placement),
            Kind::If(_, yes, no) => declarations(yes, placement) || declarations(no, placement),
            _ => false,
        }
    })
}
