#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 3 ]]; then
    printf 'Usage: %s lig-interpreter input.lig output\n' "$0" >&2
    exit 2
fi

lig=$1
source_file=$2
output=$3
if [[ $source_file != /* ]]; then
    source_file="$PWD/$source_file"
fi
compiler_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d -- "$(dirname -- "$output")/.lig-native.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

"$lig" "$compiler_dir/native.lig" "$source_file" "$work/program.s" "$compiler_dir/runtime.s"
"${CC:-cc}" "$work/program.s" -o "$work/program" -lm
ln -T -- "$work/program" "$output"
