//! Step execution for `lig program.lig --step [line]`: stops before statements, shows what the
//! previous ones changed, and reads a key. Only direct execution has it. It writes to the standard
//! error, so that the output of the program can still be redirected.

use super::*;
use std::io::IsTerminal;

const VALUE_LIMIT: usize = 100;

enum Stop {
    Line(usize),
    /// The next statement with this many calls around it, or fewer.
    Depth(usize),
    Never,
}

type Texts = BTreeMap<String, String>;

pub(super) struct Step {
    entry: ModuleId,
    stop: Stop,
    color: bool,
    // The variables as they were shown last: those of each open call, and those of each file.
    calls: Vec<Texts>,
    files: HashMap<ModuleId, Texts>,
    /// The program has written a line without its end.
    open_line: bool,
}

impl Step {
    /// Prepares to stop at the first statement, or at the first one on `line` or after it.
    pub(super) fn new(entry: ModuleId, program: &Program, line: Option<usize>) -> Result<Self> {
        if !io::stdin().is_terminal() { return Err("--step requires standard input to be a terminal".into()); }
        let stop = match line {
            None => program.body.first().map_or(Stop::Never, |statement| Stop::Line(statement.line)),
            Some(line) => {
                let methods = program.classes.iter().flat_map(|(class, _)| &class.methods);
                let bodies = program.functions.iter().map(|(function, _)| function).chain(methods).map(|function| &function.body);
                let found = bodies.chain([&program.body]).filter_map(|body| first_line(body, line)).min();
                Stop::Line(found.ok_or_else(|| format!("no statement at line {line} or after it"))?)
            }
        };
        let color = io::stdout().is_terminal() && io::stderr().is_terminal();
        eprintln!("Enter: next line   →: into a function   v: variables   c: run to the end");
        Ok(Self { entry, stop, color, calls: Vec::new(), files: HashMap::new(), open_line: false })
    }

    /// A new call starts without the variables of an earlier one.
    pub(super) fn enter(&mut self, depth: usize) { self.calls.truncate(depth); }

    pub(super) fn wrote(&mut self, open_line: bool) { self.open_line = open_line; }

    pub(super) fn finish(&self) {
        if let Stop::Line(line) = self.stop { eprintln!("The program ended before line {line}."); }
    }
}

fn first_line(body: &[Stmt], from: usize) -> Option<usize> {
    body.iter().filter_map(|statement| {
        let inner = match &statement.kind {
            Kind::If(_, yes, no) => first_line(yes, from).into_iter().chain(first_line(no, from)).min(),
            Kind::Loop(_, body) | Kind::For(_, _, body) => first_line(body, from),
            _ => None,
        };
        Some(statement.line).filter(|line| *line >= from).into_iter().chain(inner).min()
    }).min()
}

fn list(variables: &Texts, changed_from: Option<&Texts>) -> String {
    variables.iter().filter(|(name, text)| changed_from.is_none_or(|old| old.get(*name) != Some(text))).map(|(name, text)| {
        let mut shown: String = text.chars().take(VALUE_LIMIT).collect();
        if shown.len() < text.len() { shown.push('…'); }
        format!("    {name} = {shown}\n")
    }).collect()
}

impl Vm {
    /// Stops before a statement when the user asked for it.
    pub(super) fn pause(&mut self, frame: &Frame, line: usize) -> Result<()> {
        let depth = self.call_depth;
        let Some(step) = &self.step else { return Ok(()) };
        if !match step.stop {
            Stop::Line(target) => frame.module == step.entry && line == target,
            Stop::Depth(limit) => depth <= limit,
            Stop::Never => false,
        } { return Ok(()); }

        let (local, file) = self.visible(frame);
        let module = &self.modules[frame.module];
        let source = module.source.lines().nth(line - 1).unwrap_or_default().trim_end().replace('\t', "    ");
        let place = if frame.module == step.entry { format!("(line {line})") } else {
            format!("({}, line {line})", module.path.file_name().unwrap_or_default().to_string_lossy())
        };
        let step = self.step.as_mut().unwrap();
        step.calls.resize_with(depth + 1, Texts::new);
        let mut text = String::new();
        if std::mem::take(&mut step.open_line) { text.push('\n'); }
        text += &list(&local, Some(&step.calls[depth]));
        text += &list(&file, Some(step.files.entry(frame.module).or_default()));
        text += &if step.color { format!("\x1b[1;36m{place}\x1b[0m {source}\n") } else { format!("{place} {source}\n") };
        eprint!("{text}");
        step.stop = loop {
            match terminal::readkey()?.as_str() {
                "enter" => break Stop::Depth(depth),
                "right" => break Stop::Depth(usize::MAX),
                "v" | "V" => {
                    let all = list(&local, None) + &list(&file, None);
                    eprint!("{}", if all.is_empty() { "    no variables\n" } else { &all });
                }
                "c" | "C" => break Stop::Never,
                _ => {}
            }
        };
        step.calls[depth] = local;
        step.files.insert(frame.module, file);
        Ok(())
    }

    /// Lists the variables of the running call and those of its file that they do not hide.
    fn visible(&self, frame: &Frame) -> (Texts, Texts) {
        let named = |(slot, value): (usize, &Value)| (self.names.text(slot).to_owned(), self.inspect(value));
        // A later one hides an earlier one of the same name, in the order of `lookup`.
        let instance = frame.receiver.as_ref().map(|(instance, _)| instance);
        let mut local: Texts = instance.into_iter().flat_map(|instance| self.field_texts(instance)).collect();
        local.extend(frame.local.iter().flat_map(Slots::iter).map(named));
        local.extend(frame.iteration.iter().map(|(slot, value)| named((*slot, value))));
        // A field hides a variable of the file even before it has a value.
        let hidden = |name: &String| local.contains_key(name) || instance.is_some_and(|instance| instance.fields().contains_key(name));
        let file = self.modules[frame.module].globals.iter().map(named).filter(|(name, _)| !hidden(name)).collect();
        (local, file)
    }

    fn inspect(&self, value: &Value) -> String {
        let text = self.render(value, &mut HashSet::new(), true);
        let Value::Obj(instance) = value else { return text };
        let fields = self.field_texts(instance).map(|(name, value)| format!("{name}: {value}")).collect::<BTreeSet<_>>();
        format!("{text} {{{}}}", fields.into_iter().collect::<Vec<_>>().join(", "))
    }

    fn field_texts(&self, instance: &Handle<Instance>) -> impl Iterator<Item = (String, String)> {
        instance.fields().iter().filter_map(|(name, (_, _, value))| {
            value.as_ref().map(|value| (name.clone(), self.render(value, &mut HashSet::new(), true)))
        }).collect::<Vec<_>>().into_iter()
    }
}
