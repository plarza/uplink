#!/bin/sh
# Builds client/lib/libisolation.a, the net that takes everything but the voice out of a microphone's sound, and puts
# its weights in client/lib/voice.q8.
set -eu
cd "$(dirname "$0")/.."
v=6838816e9ea5369f94f64c57d900796aa9e6a2d5
[ -f client/lib/libisolation.a ] && [ -f client/lib/voice.q8 ] && exit
mkdir -p deps/build client/lib && cd deps/build
[ -f "isolation-$v.tar.gz" ] || curl -fsSL -o "isolation-$v.tar.gz" "https://github.com/kdrkdrkdr/faster-enhancer.c/archive/$v.tar.gz"
echo "facca8b5467ceddbb5bf1aac952c719052e3b6a9e95b0e4f8c7c5568b2d75c29  isolation-$v.tar.gz" | shasum -a 256 -c - >/dev/null
rm -rf "faster-enhancer.c-$v" && tar -xf "isolation-$v.tar.gz" && cd "faster-enhancer.c-$v"
flags="-std=c11 -O3 -mcpu=apple-m1 -mmacosx-version-min=15.0 -DNDEBUG -DFE_QGEMM_QUIET -fno-math-errno -fno-trapping-math -ffinite-math-only -fmerge-all-constants -fno-stack-protector -fvisibility=hidden -Iinclude -Isrc -Isrc/internal"
mkdir -p o
for f in src/*.c src/nn/*.c src/qgemm/*.c src/winograd/*.c src/qgemm/arm/*.c src/fft/fft_neon.c; do
    case $f in *i8mm*) x="-march=armv8.6-a+dotprod+i8mm -mcpu=apple-m2" ;; *) x="" ;; esac
    clang $flags $x -c "$f" -o "o/$(basename "$f" .c).o" &
done
wait
libtool -static -o ../../../client/lib/libisolation.a o/*.o
cp weights/fe.q8 ../../../client/lib/voice.q8
