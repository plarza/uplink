#!/bin/sh
# tool.sh OUT builds the client's own unpacker and decoders as a command, see tool.blood.
set -eu
here=$(CDPATH='' cd "$(dirname "$0")" && pwd)
PATH="$HOME/.blood/bin:$PATH"
stage=$(mktemp -d "${TMPDIR:-/tmp}/upa.XXXXXXXX")
trap 'rm -rf "$stage"' EXIT
cp "$here/tool.blood" "$here"/../../client/game_archive.blood "$here"/../../client/game_geometry.blood "$here"/../../client/game_image.blood "$stage/"
echo 'Package { name: "archive", entry: "uplink.main", caps: [.Fs, .Env, .Stdio] }' > "$stage/package.blood"
(cd "$stage" && blood build uplink.main --release -o "$stage/upa")
cp "$stage/upa" "$1.part"
mv "$1.part" "$1"
