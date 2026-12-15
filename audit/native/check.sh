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

for sample in "$root/examples/native-sum.lig" "$root"/audit/native/*.lig; do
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
printf 'unsupported = 1.5\n' > "$work/unsupported.lig"
status=0
"$root/compiler/build-native.sh" "$lig" "$work/unsupported.lig" "$work/unsupported" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -e "$work/unsupported"
grep -q 'unsupported source character' "$work/error"
printf 'PASS unsupported input is rejected\n'
printf 'print("a\000b")\n' > "$work/nul.lig"
status=0
"$root/compiler/build-native.sh" "$lig" "$work/nul.lig" "$work/nul" > "$work/native" 2> "$work/error" || status=$?
test "$status" -eq 1
test ! -e "$work/nul"
grep -q 'NUL in a string is not supported yet' "$work/error"
printf 'PASS unsupported NUL is rejected before assembly\n'
