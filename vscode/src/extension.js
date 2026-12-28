const path = require('node:path');
const vscode = require('vscode');
const words = require('./language-data.json');
const { resolveExecutable } = require('./executable');
const wordPattern = new RegExp(words.wordPattern, 'g');

// This is only for suppressing suggestions inside comments and strings.
// It never tries to parse or validate LIG code.
function inCommentOrString(text) {
  let state = 'code';
  for (let i = 0; i < text.length; i++) {
    const char = text[i];
    const next = text[i + 1];
    if (state === 'line') {
      if (char === '\n' || char === '\r') state = 'code';
    } else if (state === 'block') {
      if (char === '*' && next === '/') { state = 'code'; i++; }
    } else if (state === 'string') {
      if (char === '\n' || char === '\r') state = 'code';
      else if (char === '\\' && next !== '\n' && next !== '\r') i++;
      else if (char === '"') state = 'code';
    } else if (char === '/' && next === '/') { state = 'line'; i++; }
    else if (char === '/' && next === '*') { state = 'block'; i++; }
    else if (char === '"') state = 'string';
  }
  return state !== 'code';
}

function completionItems(document, position) {
  const before = document.getText(new vscode.Range(0, 0, position.line, position.character));
  if (inCommentOrString(before)) return [];
  // Replace the entire LIG atom, including Unicode or symbol characters.
  const range = document.getWordRangeAtPosition(position, wordPattern);
  const groups = [
    [words.keywords, vscode.CompletionItemKind.Keyword],
    [words.wordOperators, vscode.CompletionItemKind.Operator],
    [words.constants, vscode.CompletionItemKind.Constant],
    [words.types, vscode.CompletionItemKind.TypeParameter],
    [words.specials, vscode.CompletionItemKind.Keyword],
    [words.builtins, vscode.CompletionItemKind.Function]
  ];
  return groups.flatMap(([names, kind]) => names.map(name => {
    const item = new vscode.CompletionItem(name, kind);
    item.range = range;
    // A built-in name can also be assigned as a function value; do not insert parentheses.
    return item;
  }));
}

async function runOrCompile(action) {
  if (!vscode.workspace.isTrusted) {
    vscode.window.showWarningMessage('Trust this workspace before running LIG code.');
    return;
  }
  const document = vscode.window.activeTextEditor?.document;
  if (!document || document.languageId !== 'lig' || document.uri.scheme !== 'file') {
    vscode.window.showWarningMessage('Open a saved .lig file first.');
    return;
  }
  const scope = vscode.workspace.getWorkspaceFolder(document.uri);
  if (!scope) {
    vscode.window.showWarningMessage('Open the folder containing this .lig file in VS Code before running or compiling.');
    return;
  }
  try {
    if (document.isDirty && !(await document.save())) {
      vscode.window.showWarningMessage('The LIG file could not be saved. No command was run.');
      return;
    }
    const configured = vscode.workspace.getConfiguration('lig', document.uri).get('executablePath', 'lig').trim();
    const file = document.uri.fsPath;
    const cwd = path.dirname(file);
    const executable = resolveExecutable(configured, cwd);
    if (!executable) {
      vscode.window.showErrorMessage('LIG executable not found. Restart VS Code after installing LIG, or set lig.executablePath to the full executable path.');
      return;
    }
    const args = action === 'compile' ? [file, '--compile'] : [file];
    // ProcessExecution passes arguments directly, preserving paths with spaces and avoiding shell interpolation.
    const execution = new vscode.ProcessExecution(executable, args, { cwd });
    const label = (action === 'compile' ? 'Compile ' : 'Run ') + path.basename(file);
    const task = new vscode.Task({ type: 'lig', action, file }, scope, label, 'LIG', execution, []);
    task.presentationOptions = { reveal: vscode.TaskRevealKind.Always, focus: action === 'run', panel: vscode.TaskPanelKind.Dedicated };
    await vscode.tasks.executeTask(task);
  } catch (error) {
    vscode.window.showErrorMessage('Could not start LIG. Check the installation and lig.executablePath. ' + String(error));
  }
}

function activate(context) {
  context.subscriptions.push(
    vscode.languages.registerCompletionItemProvider({ language: 'lig' }, { provideCompletionItems: completionItems }, '@'),
    vscode.commands.registerCommand('lig.runFile', () => runOrCompile('run')),
    vscode.commands.registerCommand('lig.compileFile', () => runOrCompile('compile'))
  );
}

module.exports = { activate, deactivate() {} };
