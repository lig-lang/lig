use super::*;

pub(crate) struct Placement {
    pub file: PathBuf,
    pub source_line: usize,
    pub name: String,
    pub address: usize,
    pub memory_line: usize,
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
        let error = |message: &str| format!("{} (line {memory_line}): {message}", path.display());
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
        let ["line", source_line, name, address] = tokens.as_slice() else {
            return Err(error("expected line NUMBER NAME @0xADDRESS"));
        };
        let source_line = source_line.parse::<usize>().ok().filter(|line| *line != 0)
            .ok_or_else(|| error("source line must be a positive integer"))?;
        let address = address.strip_prefix("@0x")
            .filter(|value| !value.is_empty() && value.bytes().all(|byte| byte.is_ascii_hexdigit()))
            .and_then(|value| usize::from_str_radix(value, 16).ok())
            .ok_or_else(|| error("invalid hexadecimal memory slot"))?;
        placements.push(Placement {
            file: file.clone().ok_or_else(|| error("missing source file header"))?,
            source_line, name: (*name).into(), address, memory_line,
        });
    }
    Ok(placements)
}

impl Placement {
    pub fn exists_in(&self, program: &Program) -> bool {
        declarations(&program.body, self)
            || program.functions.iter().any(|(f, _)| self.in_function(f))
            || program.classes.iter().any(|(class, _)| {
                class.methods.iter().any(|method| self.in_function(method))
            })
    }

    fn in_function(&self, function: &Function) -> bool {
        (function.line == self.source_line
            && (function.name == self.name || function.params.contains(&self.name)))
            || declarations(&function.body, self)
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
