#!/bin/sh
# Builds oot/mc.dll from third_party/MeshCodec (and its zstd) with HookshotBuilder's clang. Run from map_editor/.
set -e
CXX="$LOCALAPPDATA/HookshotBuilder/versions/v2.0.14/HookshotBuilder/tools/llvm-mingw/bin/x86_64-w64-mingw32-clang++"
CC="$LOCALAPPDATA/HookshotBuilder/versions/v2.0.14/HookshotBuilder/tools/llvm-mingw/bin/x86_64-w64-mingw32-clang"
M=third_party/MeshCodec; Z=$M/lib/zstd/lib
O=native/obj; mkdir -p $O
for f in $Z/common/*.c $Z/decompress/*.c; do
  "$CC" -O2 -c -DZSTD_DISABLE_ASM -DZSTD_STATIC_LINKING_ONLY -DZSTD_MULTITHREAD=0 -I$Z -I$Z/common "$f" -o $O/z_$(basename "$f" .c).o &
done; wait
for f in $M/src/*.cpp native/mc_wrap.cpp; do
  "$CXX" -std=c++20 -O2 -c -include cstddef -include algorithm -include cstring -include cstdlib -mavx2 -mbmi -mbmi2 -mlzcnt -mpopcnt -DZSTD_STATIC_LINKING_ONLY -I$Z -I$M/src/include -I$M/src -I$M/lib/float16 "$f" -o $O/c_$(basename "$f" .cpp).o &
done; wait
"$CXX" -shared -static -o oot/mc.dll $O/*.o
echo built oot/mc.dll
