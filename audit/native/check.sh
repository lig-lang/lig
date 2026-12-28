#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 1 ]]; then
    printf 'Usage: %s lig-interpreter\n' "$0" >&2
    exit 2
fi

lig=$1
root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)
work=$(mktemp -d)
trap 'rm -rf -- "$work"' EXIT

for sample in "$root/examples/native-sum.lig" "$root"/audit/native/*.lig "$root/audit/native/modules/main.lig"; do
    "$lig" "$sample" > "$work/direct"
    "$root/compiler/build-native.sh" "$lig" "$sample" "$work/program"
    "$work/program" > "$work/native"
    diff -u "$work/direct" "$work/native"
    rm -- "$work/program"
    printf 'PASS %s\n' "$(basename -- "$sample")"
done

printf 'print(9223372036854775807 + 1)\n' > "$work/overflow.lig"
"$root/compiler/build-native.sh" "$lig" "$work/overflow.lig" "$work/program"
status=0
"$work/program" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -s "$work/native"
grep -q 'integer out of range' "$work/error"
printf 'PASS integer overflow\n'
printf 'unsupported = )\n' > "$work/unsupported.lig"
status=0
"$root/compiler/build-native.sh" "$lig" "$work/unsupported.lig" "$work/unsupported" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -e "$work/unsupported"
grep -q 'expected an expression' "$work/error"
printf 'PASS unsupported input is rejected\n'
printf '%s\n' 'print("\u{d800}")' > "$work/invalid-unicode.lig"
status=0
"$root/compiler/build-native.sh" "$lig" "$work/invalid-unicode.lig" "$work/invalid-unicode" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -e "$work/invalid-unicode"
grep -q 'invalid Unicode escape' "$work/error"
printf 'PASS surrogate Unicode escape is rejected before assembly\n'

mkdir -- "$work/modules"
printf 'import "b.lig"\n' > "$work/modules/a.lig"
printf 'import "./a.lig"\n' > "$work/modules/b.lig"
status=0
"$root/compiler/build-native.sh" "$lig" "$work/modules/a.lig" "$work/cycle" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -e "$work/cycle"
grep -q 'import cycle through' "$work/error"
printf 'PASS native import cycle\n'

printf 'import "b.lig"\nimport "c.lig"\n' > "$work/modules/a.lig"
printf 'export same = 1\n' > "$work/modules/b.lig"
printf 'export same = 2\n' > "$work/modules/c.lig"
status=0
"$root/compiler/build-native.sh" "$lig" "$work/modules/a.lig" "$work/duplicate" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -e "$work/duplicate"
grep -q 'exported by more than one imported file' "$work/error"
printf 'PASS native import collision\n'

printf 'import "b.lig"\nprint(secret)\n' > "$work/modules/a.lig"
printf 'secret = 1\n' > "$work/modules/b.lig"
"$root/compiler/build-native.sh" "$lig" "$work/modules/a.lig" "$work/private"
status=0
"$work/private" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -s "$work/native"
grep -q '"secret" is not defined' "$work/error"
printf 'PASS private module binding stays private\n'

printf 'import "b.lig"\nfunction argument()\n    print(42)\n    return 0\nfunction check()\n    public_name = 3\n    public_name(argument())\ncheck()\n' > "$work/modules/a.lig"
printf 'export function public_name(num) as (expected)\n    print(expected)\n' > "$work/modules/b.lig"
"$root/compiler/build-native.sh" "$lig" "$work/modules/a.lig" "$work/shadow"
status=0
"$work/shadow" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test "$(cat "$work/native")" = 42
grep -q 'value is not callable' "$work/error"
printf 'PASS local value shadows an imported function\n'

printf 'import "b.lig", "%s/b.lig"\nprint(value)\n' "$work/modules" > "$work/modules/a.lig"
printf 'print(1)\nexport value = 2\n' > "$work/modules/b.lig"
if [[ $lig != /* ]]; then
    lig="$PWD/$lig"
fi
(cd -- "$work/modules" && "$root/compiler/build-native.sh" "$lig" a.lig "$work/path-alias")
test "$("$work/path-alias")" = $'1\n2'
printf 'PASS relative and absolute imports share initialization\n'

mkdir -- "$work/v03-cli"
cli="$work/v03-cli"
printf 'export function amount()\n    return 7\nprint("once")\n' > "$cli/雪n.lig"
ln -s -- '雪n.lig' "$cli/alias.lig"
cat > "$cli/main.lig" <<'LIG'
import "\u{96ea}\u{6e}.lig", "alias.lig"
/* コメント
*/ print(amount())
print(args())
LIG
test "$("$lig" "$cli/main.lig" --run hello)" = $'once\n7\n["hello"]'
test ! -e "$cli/main.exe"
"$lig" "$cli/main.lig" --compile
rm -- "$cli/main.lig" "$cli/alias.lig" "$cli/雪n.lig"
test "$("$cli/main.exe" world)" = $'once\n7\n["world"]'
printf 'PASS native CLI build and run with canonical Unicode imports\n'

cat > "$cli/error.lig" <<'LIG'
function amount()
    return 7
print(amount() + unknown)
LIG
status=0
"$lig" "$cli/error.lig" --run >"$work/native" 2>"$work/error" || status=$?
test "$status" -eq 1
test ! -s "$work/native"
grep -Fxq 'Error: "unknown" is not defined' "$work/error"
grep -Fxq '(error.lig)' "$work/error"
grep -Fq '(line 3) print(amount() + unknown)' "$work/error"
printf 'PASS native CLI runtime diagnostic restores the caller location\n'

mkdir -- "$cli/deps"
printf '%s\n' 'import "deps/failed.lig"' > "$cli/diagnostic.lig"
printf '%s\n' 'print(unknown)' > "$cli/deps/failed.lig"
"$lig" "$cli/diagnostic.lig" --compile
rm -- "$cli/diagnostic.lig" "$cli/deps/failed.lig"
status=0
"$cli/diagnostic.exe" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
grep -Fxq 'Error: "unknown" is not defined' "$work/error"
grep -Fxq '(line 1) print(unknown)' "$work/error"
grep -Fxq '(deps/failed.lig)' "$work/error"
printf 'PASS native module diagnostic uses a relative path\n'

cat > "$cli/rebuild.lig" <<'LIG'
print("first")
LIG
"$lig" "$cli/rebuild.lig" --compile
printf 'print("second")\n' > "$cli/rebuild.lig"
"$lig" "$cli/rebuild.lig" --compile
test "$("$cli/rebuild.exe")" = second
printf 'print(\n' > "$cli/rebuild.lig"
status=0
"$lig" "$cli/rebuild.lig" --compile 2> "$work/error" || status=$?
test "$status" -eq 1
test "$("$cli/rebuild.exe")" = second
cp -- "$cli/rebuild.exe" "$cli/previous"
printf 'print(1)\n' > "$cli/rebuild.exe"
status=0
"$lig" "$cli/rebuild.exe" --compile 2> "$work/error" || status=$?
test "$status" -eq 1
grep -q 'output would replace the source' "$work/error"
test "$(cat "$cli/rebuild.exe")" = 'print(1)'
printf 'PASS --compile replaces only a previous executable\n'

# Without releasing replaced values, each program needs well over the limit.
cat > "$cli/memory.lig" <<'LIG'
object Row {
    public:
        *vec cells
}
items = & []
for i in [1 .. 6000]
    items = & append(items, i)
total = 0
for turn in [1 .. 2000]
    row = & Row()
    row.cells = & [1 .. 1000]
    text = "x" * 20000
    total += row.cells[999] + count(text)
print(count(items))
print(total)
LIG
"$lig" "$cli/memory.lig" --compile
test "$(ulimit -v 200000; "$lig" "$cli/memory.lig")" = $'6000\n42000000'
test "$(ulimit -v 200000; "$cli/memory.exe")" = $'6000\n42000000'
printf 'PASS replaced values are released\n'
