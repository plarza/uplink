#!/bin/sh
# Builds libscribe.a: the speech engine, the Opus decoder and the C++ they need, in one library for each place the scribe runs.
#   scripts/scribe.sh linux-x86_64 | linux-arm64 | macos
# "model" fetches what it listens with to dist/scribe.gguf: Parakeet, 0.6 billion weights, English, four bits each.
set -eu
cd "$(dirname "$0")/.."
for=$1
if [ "$for" = model ]; then
  sha=$(sed -n 's/.*"model": "\(.*\)".*/\1/p' server/scribe.json)
  [ -f dist/scribe.gguf ] && exit
  mkdir -p dist && curl -fsSL -o dist/scribe.part "$(sed -n 's/.*"url": "\(.*\)".*/\1/p' server/scribe.json)"
  echo "$sha  dist/scribe.part" | shasum -a 256 -c - >/dev/null && mv dist/scribe.part dist/scribe.gguf
  exit
fi
top=$PWD
out=$top/scribe/lib/$for
v=fcdf11ce393741db1bf7a84c9d3b6d74c6684866
stamp="$v $(cat scribe/engine.c scripts/scribe.sh | shasum -a 256 | cut -c1-16)"
[ "$(cat "$out/stamp" 2>/dev/null)" = "$stamp" ] && exit
mkdir -p deps/build "$out"
(
  cd deps/build
  get() { [ -f "$2" ] || curl -fsSL -o "$2" "$1"; echo "$3  $2" | shasum -a 256 -c - >/dev/null; }
  get "https://github.com/handy-computer/transcribe.cpp/archive/$v.tar.gz" "transcribe-$v.tar.gz" 2549f11a50447b95db742844b0c1f7c9eb4a9fa9408aa23ff800e34aa7a1a8a2
  get https://downloads.xiph.org/releases/opus/opus-1.6.1.tar.gz opus-1.6.1.tar.gz 6ffcb593207be92584df15b32466ed64bbec99109f007c82205f0194572411a1
  rm -rf "scribe-$for" && mkdir "scribe-$for" && cd "scribe-$for"
  tar -xf "../transcribe-$v.tar.gz" --strip-components 1 && mkdir opus && tar -xf ../opus-1.6.1.tar.gz -C opus --strip-components 1
  # Of the two dozen kinds of model it reads, the one that is used here.
  awk '/k_archs\[\] = \{/ { print; print "        &parakeet::arch,"; skip = 1; next } skip && /\};/ { skip = 0 } !skip' src/transcribe-arch.cpp > a.cpp && mv a.cpp src/transcribe-arch.cpp
  grep -vE '^ *arch/(cohere|cohere_v2|canary|qwen3_asr|voxtral|voxtral_realtime|canary_qwen|moonshine|moonshine_streaming|sensevoice|funasr_nano|gigaam|granite|granite_nar|medasr|moss|granite5_ctc|ecapa_tdnn|smart_turn|sava|nemotron3_diar)/' src/CMakeLists.txt > a.txt && mv a.txt src/CMakeLists.txt
  case $for in
    linux-x86_64) triple=x86_64-linux-musl; cpu=haswell; os="-DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=x86_64 -DGGML_AVX2=ON -DGGML_FMA=ON -DGGML_F16C=ON -DGGML_BMI2=ON" ;;
    linux-arm64) triple=aarch64-linux-musl; cpu=cortex_a76; os="-DCMAKE_SYSTEM_NAME=Linux -DCMAKE_SYSTEM_PROCESSOR=aarch64" ;;
    macos) triple=; os="-DGGML_METAL=OFF -DTRANSCRIBE_METAL=OFF -DGGML_BLAS=OFF" ;;
  esac
  mkdir bin
  if [ -n "$triple" ]; then
    for t in cc c++; do printf '#!/bin/sh\nexec zig %s -target %s -mcpu=%s "$@"\n' $t $triple $cpu > bin/$t; done
    for t in ar ranlib; do printf '#!/bin/sh\nexec zig %s "$@"\n' $t > bin/$t; done
    chmod +x bin/*
    os="$os -DCMAKE_C_COMPILER=$PWD/bin/cc -DCMAKE_CXX_COMPILER=$PWD/bin/c++ -DCMAKE_AR=$PWD/bin/ar -DCMAKE_RANLIB=$PWD/bin/ranlib"
    export CC="$PWD/bin/cc" AR="$PWD/bin/ar" RANLIB="$PWD/bin/ranlib"
    host="--host=$triple"
  else host=; fi
  # shellcheck disable=SC2086
  (cd opus && CFLAGS="-O3 -DNDEBUG -ffunction-sections" ./configure $host --disable-shared --enable-static --disable-doc --disable-extra-programs >/dev/null 2>&1 && make -j8 >/dev/null 2>&1) &
  # shellcheck disable=SC2086
  cmake -B b -DCMAKE_BUILD_TYPE=Release -DCMAKE_C_FLAGS="-ffunction-sections -fdata-sections -g0" -DCMAKE_CXX_FLAGS="-ffunction-sections -fdata-sections -g0" $os -DGGML_NATIVE=OFF -DGGML_OPENMP=OFF -DTRANSCRIBE_USE_OPENMP=OFF \
    -DTRANSCRIBE_USE_SYSTEM_BLAS=OFF -DTRANSCRIBE_BUILD_TESTS=OFF -DTRANSCRIBE_BUILD_EXAMPLES=OFF >/dev/null 2>&1
  cmake --build b -j8 > build.log 2>&1 || { grep -m8 error build.log >&2; exit 1; }
  wait
  ${CC:-clang} -O2 -ffunction-sections -Iinclude -c "$top/scribe/engine.c" -o engine.o
  libs="b/src/libtranscribe.a b/ggml/src/libggml.a b/ggml/src/libggml-cpu.a b/ggml/src/libggml-base.a opus/.libs/libopus.a"
  roots="-u scribe_open -u scribe_run -u scribe_idle -u opus_decoder_create -u opus_decoder_destroy -u opus_decode_float"
  if [ -n "$triple" ]; then
    # C++ comes with Zig; it makes its libraries when something is linked.
    printf '#include <string>\n#include <stdexcept>\nint main() { try { throw std::runtime_error("a"); } catch (...) {} }\n' > x.cpp
    cxx=$(zig build-exe x.cpp -lc++ -target $triple -mcpu=$cpu -O ReleaseFast --verbose-link -femit-bin=x 2>&1 | tr ' ' '\n' | grep -E '/(libc\+\+|libc\+\+abi|libunwind|libcompiler_rt)\.a$' | sort -u)
    # shellcheck disable=SC2086
    zig ld.lld -r -o scribe.o engine.o $roots --start-group $libs $cxx --end-group
    rm -f "$out/libscribe.a" && zig ar rcs "$out/libscribe.a" scribe.o
  else
    # shellcheck disable=SC2086
    ld -r -arch arm64 -o scribe.o engine.o $(for r in $roots; do [ "$r" = -u ] && printf -- '-u ' || printf '_%s ' "$r"; done) $libs
    rm -f "$out/libscribe.a" && ar rcs "$out/libscribe.a" scribe.o
  fi
)
rm -rf "deps/build/scribe-$for"
echo "$stamp" > "$out/stamp"
