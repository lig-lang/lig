#!/usr/bin/env bash
set -euo pipefail

if [[ $# -ne 2 ]]; then
    printf 'Usage: %s lig-binary output-directory\n' "$0" >&2
    exit 2
fi

root=$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)
version_output=$("$1" --version)
if [[ ! "$version_output" =~ ^lig\ ([0-9]+\.[0-9]+\.[0-9]+(-dev)?)$ ]]; then
    printf 'Unexpected LIG version: %s\n' "$version_output" >&2
    exit 1
fi
version=${BASH_REMATCH[1]}
test "$(dpkg --print-architecture)" = amd64
mkdir -p -- "$2"
stage=$(mktemp -d)
trap 'rm -rf -- "$stage"' EXIT
install -d "$stage/DEBIAN" "$stage/usr/share/lig" "$stage/usr/share/doc/lig"
# mktemp creates a private directory. The installed package root must be readable by users.
chmod 755 "$stage"
install -Dm755 "$1" "$stage/usr/bin/lig"
install -m644 "$root/LICENSE" "$stage/usr/share/doc/lig/copyright"
install -m644 "$root/THIRD-PARTY-NOTICES" "$stage/usr/share/doc/lig/"
cp -R -- "$root/stdlib" "$root/examples" "$stage/usr/share/lig/"
find "$stage/usr/share/lig" -type f \( -iname readme -o -iname 'readme.*' \) -delete
cat > "$stage/DEBIAN/control" <<CONTROL
Package: lig
Version: $version
Architecture: amd64
Maintainer: lig-lang <208101979+ebinoshippo@users.noreply.github.com>
Depends: libc6 (>= 2.36), libgcc-s1, gcc, libc6-dev
Section: devel
Priority: optional
Description: LIG interpreter and native compiler
 Run LIG source files directly or compile them to Linux executables.
CONTROL
dpkg-deb --root-owner-group --build "$stage" "$2/lig_${version}_amd64.deb"
