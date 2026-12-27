#!/bin/sh
# Builds the server and its scribe for Linux on x86-64 and ARM: dist/uplinkd-linux-*, dist/uplinkd-scribe-linux-*, one static file each.
set -eu
cd "$(dirname "$0")/.."
PATH="$HOME/.blood/bin:$PATH"
musl=1.2.6-2
mkdir -p deps/build/musl dist
get() { # file, sha256, address, folder
  [ -f "deps/build/musl/$1.ok" ] && return
  mkdir -p "deps/build/musl/$4"
  curl -fsSL "https://deb.debian.org/debian/pool/main/$3" -o "deps/build/musl/$1.deb"
  echo "$2  deps/build/musl/$1.deb" | shasum -a 256 -c - >/dev/null
  (cd "deps/build/musl/$4" && ar x "../$1.deb" && tar -xf data.tar.* && rm -f data.tar.* control.tar.* debian-binary)
  touch "deps/build/musl/$1.ok"
}
get musl-amd64 4601fcee854a8efe9d5e3fcca32a671971a290a3106c6f6803e0b896821de9ce m/musl/musl-dev_${musl}_amd64.deb amd64
get gcc-amd64 52e0a455c24d74d7016babb3e137d6f7270a22d000f1c86b831920f5be980820 g/gcc-14/libgcc-14-dev_14.4.0-7_amd64.deb amd64
get musl-arm64 585378c79d19c3bdd0e89f742e1ef67ceff089057d179ea95557444a3649c1dd m/musl/musl-dev_${musl}_arm64.deb arm64
get gcc-arm64 8f62aac98f39081b98a248f26579d9f2b650bba6f6f5705819cea329d0354d3c g/gcc-14/libgcc-14-dev_14.4.0-7_arm64.deb arm64
scripts/scribe.sh linux-x86_64 & scripts/scribe.sh linux-arm64; wait $!
export BLOOD_CPU=generic BLOOD_CC="$PWD/scripts/cross/clang"
build() { # name, target, folder, gcc
  export UPLINK_GCC="$PWD/deps/build/musl/$3/usr/lib/gcc/$4/14" BLOOD_MUSL_SYSROOT="$PWD/deps/build/musl/$3" UPLINK_SCRIBE="$PWD/scribe/lib/linux-$1"
  blood build uplinkd.main --target "$2" -o "dist/uplinkd-linux-$1"
  blood build scribe.main --target "$2" -o "dist/uplinkd-scribe-linux-$1"
}
build x86_64 x86_64-unknown-linux-musl amd64 x86_64-linux-gnu
build arm64 aarch64-unknown-linux-musl arm64 aarch64-linux-gnu
