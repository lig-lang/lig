# LIG 0.2 の仕様確認用サンプル

対象は [LIG 0.2 言語仕様案](../docs/v0.2-draft/spec.md)。仕様の例に加え、規則ごとの挙動を確認するケースを用意した。単独で実行できるように、未定義だった変数を補ったり、説明文をコメントにしたりした例もある。

## 個別に実行

リポジトリのルートで実行する。

```sh
cargo build --manifest-path rust/Cargo.toml
./rust/target/debug/lig audit/samples/functions/fibonacci-and-func-value.lig
./rust/target/debug/lig audit/samples/objects/hero-mage-spec-output.lig
```

Windows では `lig.exe` を実行する。`import` の相対パスは `.lig` ファイルの場所が基準。`readfile` などの相対パスは起動したディレクトリが基準なので、付属の入力ファイルを読む例ではその例のディレクトリに移動して実行する。

## まとめて実行

```sh
python3 audit/run.py rust/target/debug/lig audit/cases.json
```

[cases.json](cases.json) に期待出力、終了コード、必要な入力や引数を記載した。ランナーはケースごとに一時ディレクトリを作り、プロセッサの数だけ並べて実行する。結果は一覧の順に表示する。`FAIL` は期待値との差、`PROBE` は仕様の境界を調べる例で期待値との差があった場合。意図的にエラーを起こす例は、期待どおりエラーになれば `PASS` と表示する。

## サンプル一覧

| サンプル | 期待する結果 |
| --- | --- |
| [assignment](samples/assignment-and-scope/assignment.lig) | 正常終了 |
| [value types](samples/assignment-and-scope/value-types.lig) | 正常終了 |
| [undefined at execution](samples/assignment-and-scope/undefined-at-execution.lig) | Error |
| [undefined in skipped body](samples/assignment-and-scope/undefined-in-skipped-body.lig) | 正常終了 |
| [vector sharing and new key](samples/assignment-and-scope/vector-sharing-and-new-key.lig) | 正常終了 |
| [numeric index out of bounds](samples/assignment-and-scope/numeric-index-out-of-bounds.lig) | Error |
| [constructor and field](samples/assignment-and-scope/constructor-and-field.lig) | 正常終了 |
| [function alias](samples/assignment-and-scope/function-alias.lig) | 正常終了 |
| [function reads file scope](samples/assignment-and-scope/function-reads-file-scope.lig) | 正常終了 |
| [file cannot see local](samples/assignment-and-scope/file-cannot-see-local.lig) | Error |
| [local shadow](samples/assignment-and-scope/local-shadow.lig) | 正常終了 |
| [shadow RHS 5](samples/assignment-and-scope/shadow-rhs-5.lig) | 正常終了 |
| [shadow RHS 8](samples/assignment-and-scope/shadow-rhs-8.lig) | 正常終了 |
| [if has no scope](samples/assignment-and-scope/if-has-no-scope.lig) | 正常終了 |
| [variable-function collision](samples/assignment-and-scope/variable-function-collision.lig) | Error |
| [variable-operator collision](samples/assignment-and-scope/variable-operator-collision.lig) | Error |
| [parameter-function collision](samples/assignment-and-scope/parameter-function-collision.lig) | Error |
| [iteration variable-operator collision](samples/assignment-and-scope/iteration-variable-operator-collision.lig) | Error |
| [function overloads](samples/functions/function-overloads.lig) | 正常終了 |
| [Fibonacci and func value](samples/functions/fibonacci-and-func-value.lig) | 正常終了 |
| [one-value forward call](samples/functions/one-value-forward-call.lig) | 正常終了 |
| [one-value written before declaration](samples/functions/one-value-written-before-declaration.lig) | Error |
| [one-value must be literal](samples/functions/one-value-must-be-literal.lig) | Error |
| [one-value duplicate by numeric equality](samples/functions/one-value-duplicate-by-numeric-equality.lig) | Error |
| [nested function declaration](samples/functions/nested-function-declaration.lig) | Error |
| [returnless function is not a value](samples/functions/returnless-function-is-not-a-value.lig) | Error |
| [return constructed object](samples/functions/return-constructed-object.lig) | 正常終了 |
| [operators and comparisons](samples/operators/operators-and-comparisons.lig) | 正常終了 |
| [forward operator](samples/operators/forward-operator.lig) | 正常終了 |
| [same operator with two placements](samples/operators/same-operator-with-two-placements.lig) | Error |
| [comparison must return bool](samples/operators/comparison-must-return-bool.lig) | Error |
| [precedence](samples/operators/precedence.lig) | 正常終了 |
| [comparison evaluation order and short circuit](samples/operators/comparison-evaluation-order-and-short-circuit.lig) | 正常終了 |
| [forward class](samples/operators/forward-class.lig) | 正常終了 |
| [loop](samples/control-flow/loop.lig) | 正常終了 |
| [for shadow](samples/control-flow/for-shadow.lig) | 正常終了 |
| [for scope](samples/control-flow/for-scope.lig) | 正常終了 |
| [for variable read-only](samples/control-flow/for-variable-read-only.lig) | Error |
| [for snapshot](samples/control-flow/for-snapshot.lig) | 正常終了 |
| [if requires bool](samples/control-flow/if-requires-bool.lig) | Error |
| [loop requires bool](samples/control-flow/loop-requires-bool.lig) | Error |
| [Hero Mage spec output](samples/objects/hero-mage-spec-output.lig) | 正常終了 |
| [private field](samples/objects/private-field.lig) | Error |
| [typed field](samples/objects/typed-field.lig) | Error |
| [uninitialized field](samples/objects/uninitialized-field.lig) | Error |
| [field-argument collision](samples/objects/field-argument-collision.lig) | Error |
| [inherited field redeclaration](samples/objects/inherited-field-redeclaration.lig) | Error |
| [destructors child then parent](samples/objects/destructors-child-then-parent.lig) | 正常終了 |
| [bound public method value](samples/objects/bound-public-method-value.lig) | 正常終了 |
| [override needs matching parent](samples/objects/override-needs-matching-parent.lig) | Error |
| [undefined stops before next statement](samples/errors-and-io/undefined-stops-before-next-statement.lig) | Error |
| [duplicate reports both positions](samples/errors-and-io/duplicate-reports-both-positions.lig) | Error |
| [file success](samples/errors-and-io/file-success/main.lig) | 正常終了 |
| [file failure](samples/errors-and-io/file-failure.lig) | 正常終了 |
| [import public](samples/imports/import-public/main.lig) | 正常終了 |
| [import private](samples/imports/import-private/main.lig) | Error |
| [import shadow](samples/imports/import-shadow/main.lig) | 正常終了 |
| [import origin once and shared mutation](samples/imports/import-origin-once-and-shared-mutation/main.lig) | 正常終了 |
| [function reads its defining file](samples/imports/function-reads-its-defining-file/main.lig) | 正常終了 |
| [import cycle](samples/imports/import-cycle/main.lig) | Error |
| [import collision](samples/imports/import-collision/main.lig) | Error |
| [one-value across imports](samples/imports/one-value-across-imports/main.lig) | Error |
| [operator import](samples/imports/operator-import/main.lig) | 正常終了 |
| [vector copy keeps inner reference](samples/copies-and-values/vector-copy-keeps-inner-reference.lig) | 正常終了 |
| [object copy keeps nested reference](samples/copies-and-values/object-copy-keeps-nested-reference.lig) | 正常終了 |
| [integer overflow](samples/copies-and-values/integer-overflow.lig) | Error |
| [non-finite result](samples/copies-and-values/non-finite-result.lig) | Error |
| [integer minimum and reference equality](samples/copies-and-values/integer-minimum-and-reference-equality.lig) | 正常終了 |
| [escapes](samples/copies-and-values/escapes.lig) | 正常終了 |
| [invalid Unicode escape](samples/copies-and-values/invalid-unicode-escape.lig) | Error |
| [print all basic types](samples/copies-and-values/print-all-basic-types.lig) | 正常終了 |
| [string builtins](samples/builtins/string-builtins.lig) | 正常終了 |
| [conversion builtins](samples/builtins/conversion-builtins.lig) | 正常終了 |
| [number and vector builtins](samples/builtins/number-and-vector-builtins.lig) | 正常終了 |
| [I/O and CLI builtins](samples/builtins/i-o-and-cli-builtins/main.lig) | 終了コード 7 |
| [deterministic random](samples/builtins/deterministic-random.lig) | 正常終了 |
| [ranges and named arguments](samples/builtins/ranges-and-named-arguments.lig) | 正常終了 |
| [exit and destructor](samples/objects/exit-and-destructor.lig) | 境界の確認 |
| [function identity across export boundary](samples/imports/function-identity-across-export-boundary/main.lig) | 正常終了 |
| [slots follow assignments and recursive frames](samples/assignment-and-scope/scope-slots.lig) | 正常終了 |
| [local slots shadow imported functions and variables](samples/imports/slot-shadow/main.lig) | 正常終了 |
| [pointer: address before a bracket](samples/pointers/address-no-right-space.lig) | 正常終了 |
| [pointer: address after a bracket](samples/pointers/address-no-left-space.lig) | 正常終了 |
| [pointer: address next to delimiters](samples/pointers/address-delimiters.lig) | 正常終了 |
| [pointer: address joined to a name](samples/pointers/address-joined-name.lig) | Error |
| [line breaks inside brackets](samples/syntax/bracket-line-breaks.lig) | 正常終了 |
| [line break in brackets ignores wide indentation](samples/syntax/bracket-wide-indentation.lig) | 正常終了 |
| [unclosed bracket reports the opening line](samples/syntax/unclosed-bracket.lig) | Error |
| [unclosed bracket stops at the next definition](samples/syntax/unclosed-before-function.lig) | Error |
| [mismatched brackets](samples/syntax/mismatched-brackets.lig) | Error |
| [runtime error inside continued brackets](samples/syntax/continued-runtime-error.lig) | Error |
| [parent constructor through super](samples/objects/super-constructor.lig) | 正常終了 |
| [parent constructor without a definition](samples/objects/super-default-constructor.lig) | 正常終了 |
| [parent constructor argument mismatch](samples/objects/super-constructor-mismatch.lig) | Error |
| [parent constructor outside a constructor](samples/objects/super-constructor-in-method.lig) | Error |
| [parent constructor has no value](samples/objects/super-constructor-value.lig) | Error |
| [vector keys](samples/builtins/vector-keys.lig) | 正常終了 |
| [vector key test needs a string](samples/builtins/haskey-number.lig) | Error |
| [replaced values are released](samples/memory/replaced-values.lig) | 正常終了 |
| [break and next](samples/control-flow/break-and-next.lig) | 正常終了 |
| [break outside a loop fails before execution](samples/control-flow/break-outside-loop.lig) | Error |
| [next in a function called from a loop](samples/control-flow/next-in-called-function.lig) | Error |
| [next is a reserved word](samples/control-flow/next-reserved.lig) | Error |
| [break takes no value](samples/control-flow/break-value.lig) | Error |
| [parent constructor is not a value](samples/objects/super-constructor-stored.lig) | Error |
| [stored super cannot construct later](samples/objects/super-stored.lig) | Error |
| [invalid word in brackets reports its own line](samples/syntax/continued-invalid-word.lig) | Error |
| [unclosed string in brackets reports its own line](samples/syntax/continued-unclosed-string.lig) | Error |
| [invalid expression in brackets reports the first line](samples/syntax/continued-invalid-expression.lig) | Error |
| [constructor search continues to ancestors by arguments](samples/objects/super-constructor-ancestor.lig) | 正常終了 |
| [integer out of range in brackets reports its own line](samples/syntax/continued-large-integer.lig) | Error |
| [real out of range in brackets reports its own line](samples/syntax/continued-large-real.lig) | Error |
| [smallest integer without a minus reports its own line](samples/syntax/continued-integer-minimum.lig) | Error |
| [subtracted integer out of range reports its own line](samples/syntax/continued-integer-subtraction.lig) | Error |
| [integer out of range before a power reports its own line](samples/syntax/continued-integer-power.lig) | Error |
| [byte order mark in a source file](samples/syntax/byte-order-mark.lig) | Error |
| [byte order mark in an imported file](samples/imports/byte-order-mark/main.lig) | Error |
| [hint text plus number](samples/syntax/hint-text-plus-number.lig) | Error |
| [hint missing spaces](samples/syntax/hint-missing-spaces.lig) | Error |
| [hint assignment in condition](samples/syntax/hint-assignment-in-condition.lig) | Error |
| [hint function signature](samples/functions/hint-function-signature.lig) | Error |
| [hint method signature](samples/objects/hint-method-signature.lig) | Error |
| [object member syntax error line](samples/objects/member-syntax-error-line.lig) | Error |
| [hint omitted for a leading assignment](samples/syntax/hint-leading-assignment.lig) | Error |
| [hint lists callable methods once](samples/objects/hint-callable-methods.lig) | Error |
| [hint omits an inherited constructor](samples/objects/hint-inherited-constructor.lig) | Error |
| [hint omits methods hidden by a private override](samples/objects/hint-hidden-method.lig) | Error |
| [hint lists private methods inside an object](samples/objects/hint-private-method-inside.lig) | Error |

## CPython との速度比較

[bench/README.md](bench/README.md) を参照。
