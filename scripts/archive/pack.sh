#!/bin/sh
# pack.sh ROOT ARCHIVE writes ROOT/Games as UPA2. pack.sh --build TOOL builds the client's own unpacker.
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
PATH="$HOME/.blood/bin:$PATH"
stage=$(mktemp -d "${TMPDIR:-/tmp}/upa.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
if [ "$1" != --build ] && [ "$1" != --unpack ]; then
    cc -w -O2 -o "$stage/upa" "$here/codec/upa.c" -lm
    "$stage/upa" "$@"
    exit
fi
cp "$here"/encoder.blood "$here"/../../client/game_archive.blood "$here"/../../client/game_geometry.blood "$stage/"
echo 'Package { name: "archive", entry: "uplink.main", caps: [.Fs, .Env, .Stdio] }' > "$stage/package.blood"
(cd "$stage" && blood build uplink.main --release -o "$stage/upa")
if [ "$1" = --build ]; then cp "$stage/upa" "$2"; else "$stage/upa" "$@"; fi
