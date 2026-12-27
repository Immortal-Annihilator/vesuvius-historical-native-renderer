#!/bin/sh
set -eu
cd "$(dirname "$0")"
bundle=${1:-../../../grand/sprint02/runtime/VC3D.app/Contents/Frameworks}
frameworks=$(cd "$bundle" && pwd -P)
output=${2:-./historical-layers}
test ! -e "$output"
test ! -L "$output"
pin=e6bad5eb5d93aeec600dc9de89df627f5c502916b27e3f920362026d59a8d64d
actual=$(shasum -a 256 "$frameworks/libvc_reader_native.dylib" | cut -d ' ' -f 1)
test "$actual" = "$pin" || { echo "Wrong native library" >&2; exit 1; }
shasum -a 256 --quiet -c HEADERS.sha256
/usr/bin/clang++ -std=c++20 -O2 -ffp-contract=off -fno-fast-math -Wall -Wextra -Iinclude src/checked.cpp \
    -L"$frameworks" -lvc_reader_native -Wl,-rpath,"$frameworks" -o "$output"
"$output" --help
