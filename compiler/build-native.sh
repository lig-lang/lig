#!/usr/bin/env bash
set -euo pipefail

native=false
if [[ ${1:-} == --native ]]; then
    native=true
    shift
fi
if [[ $# -ne 3 ]]; then
    printf 'Usage: %s [--native] lig input.lig output\n' "$0" >&2
    exit 2
fi

lig=$1
source_file=$2
output=$3
target=()
link_flags=()
libraries=(-ldl)
linked=program
default_cc=cc
case "$(uname -s)" in
    MSYS*|MINGW*|UCRT*)
        lig=$(cygpath -au -- "$lig")
        source_file=$(cygpath -au -- "$source_file")
        output=$(cygpath -au -- "$output")
        target=(windows)
        link_flags=(-municode -mno-red-zone -Wl,--no-insert-timestamp)
        libraries=()
        default_cc=gcc
        linked=program.exe
        ;;
esac
if [[ $source_file != /* ]]; then
    source_file="$PWD/$source_file"
fi
compiler_dir=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)
work=$(mktemp -d -- "$(dirname -- "$output")/.lig-native.XXXXXXXX")
trap 'rm -rf -- "$work"' EXIT

if [[ $native == true ]]; then
    "$lig" "$source_file" "$work/program.s" "$compiler_dir/runtime.s" "${target[@]}"
else
    "$lig" "$compiler_dir/native.lig" "$source_file" "$work/program.s" "$compiler_dir/runtime.s" "${target[@]}"
fi
cc=${CC:-$default_cc}
"$cc" -c "$work/program.s" -o "$work/program.o"
"$cc" "${link_flags[@]}" "$work/program.o" "$compiler_dir/runtime_support.c" -o "$work/$linked" -lm "${libraries[@]}"
ln -T -- "$work/$linked" "$output"
