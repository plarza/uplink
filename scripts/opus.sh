#!/bin/sh
# Builds deps/build/lib/libopus.a: Opus 1.6.1 with its neural loss concealment, DRED and bandwidth extension.
set -eu
cd "$(dirname "$0")/.."
v=1.6.1
[ -f client/lib/libopus.a ] && exit
mkdir -p deps/build && cd deps/build
[ -f "opus-$v.tar.gz" ] || curl -fsSLO "https://downloads.xiph.org/releases/opus/opus-$v.tar.gz"
echo "6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1  opus-$v.tar.gz" | shasum -a 256 -c - >/dev/null
rm -rf "opus-$v" && tar -xf "opus-$v.tar.gz" && cd "opus-$v"
CFLAGS="-O3 -mcpu=apple-m1 -mmacosx-version-min=15.0 -DNDEBUG" ./configure --prefix="$PWD/.." --disable-shared --enable-static --disable-doc --disable-extra-programs --enable-dred --enable-osce --enable-deep-plc >/dev/null
make -j8 >/dev/null 2>&1 && make install >/dev/null
cd ../../.. && mkdir -p client/lib && cp deps/build/lib/libopus.a client/lib/
