const assert = require('node:assert');
const fs = require('node:fs');
const path = require('node:path');
const test = require('node:test');
const textmate = require('vscode-textmate');
const oniguruma = require('vscode-oniguruma');

const root = path.join(__dirname, '..');
const read = name => fs.readFileSync(path.join(root, name), 'utf8');
const words = JSON.parse(read('src/language-data.json'));

async function loadGrammar() {
  await oniguruma.loadWASM(fs.readFileSync(require.resolve('vscode-oniguruma/release/onig.wasm')).buffer);
  const registry = new textmate.Registry({
    onigLib: Promise.resolve({
      createOnigScanner: patterns => new oniguruma.OnigScanner(patterns),
      createOnigString: text => new oniguruma.OnigString(text)
    }),
    loadGrammar: async () => textmate.parseRawGrammar(read('syntaxes/lig.tmLanguage.json'), 'lig.json')
  });
  return registry.loadGrammar('source.lig');
}
const grammar = loadGrammar();

// Returns [text, scopes] for each token of a source.
async function tokens(source) {
  const loaded = await grammar;
  let state = textmate.INITIAL;
  return source.split('\n').flatMap(line => {
    const result = loaded.tokenizeLine(line, state);
    state = result.ruleStack;
    return result.tokens.map(token => [line.slice(token.startIndex, token.endIndex), token.scopes.join(' ')]);
  });
}
const scopeOf = async (source, text) => (await tokens(source)).find(token => token[0] === text)?.[1];

test('built-in functions match the runtime and the grammar', async () => {
  const runtime = fs.readFileSync(path.join(root, '../rust/src/runtime.rs'), 'utf8');
  const builtins = [...runtime.match(/const BUILTINS[^=]*= &\[([^\]]*)\]/)[1].matchAll(/"(\w+)"/g)]
    .map(match => match[1]).filter(name => !name.startsWith('lig_'));
  assert.deepStrictEqual([...words.builtins].sort(), builtins.sort());
  for (const name of builtins) {
    assert.match(await scopeOf(`x = ${name}(v)`, name), /support\.function\.builtin/, name);
  }
});

test('keywords are highlighted as whole words', async () => {
  for (const word of words.keywords) assert.match(await scopeOf(`    ${word}`, word), /keyword|storage/, word);
  assert.doesNotMatch(await scopeOf('nextval = 1', 'nextval = 1') ?? '', /keyword\.control/);
});

test('address marker requires spaces or brackets on both sides', async () => {
  const invalid = async source => (await tokens(source)).some(token => token[1].includes('invalid.illegal.address'));
  for (const source of ['x = & a', 'x = &[1]', 'f(& a)', 'f(&(a))']) assert.equal(await invalid(source), false, source);
  for (const source of ['x = &a', 'x = a&', 'f(a&b)']) assert.equal(await invalid(source), true, source);
});

test('unusual whitespace is an error only as indentation of a statement', async () => {
  const invalid = async source => (await tokens(source)).some(token => token[1].includes('invalid.illegal.indentation'));
  assert.equal(await invalid('if true\n\u3000print(1)'), true);
  assert.equal(await invalid('x = & [\n\u3000\u30001,\n\u30002\n]'), false);
  assert.equal(await invalid('print(f(\n\u30001\n), [\n\u30002])'), false);
  for (const comment of ['/* = note */', '// = note', 'f /* = */ (2),', '/*\nx = 1\n*/', '"x = 1",']) {
    assert.equal(await invalid(`print(\n${comment}\n\u30001)`), false, comment);
  }
  assert.equal(await invalid('x = [1]\n\u3000y = 2'), true);
  assert.equal(await invalid('x = "("\n\u3000y = 2'), true);
  assert.equal(await invalid('x = 1 // (\n\u3000y = 2'), true);
});

test('an assignment ends a bracket that was left open', async () => {
  const flagged = (await tokens('print([1\n\u3000x = 2')).some(token => token[1].includes('invalid.illegal.indentation'));
  assert.equal(flagged, true);
});

test('a statement keyword ends a bracket that was left open', async () => {
  const source = 'print(f([1\nfunction g(num) as (a)\n    return a';
  assert.match(await scopeOf(source, 'function'), /storage\.type\.function/);
  assert.match(await scopeOf(source, 'num'), /storage\.type/);
});
