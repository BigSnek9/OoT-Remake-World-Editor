#!/bin/sh
# Builds oot/navwalk.dll, the walk map's floor cut (native/navwalk.cpp: oot/navbake.py walkable()), with HookshotBuilder's clang.
# Run from map_editor/.
# -ffp-contract=off: no fused multiply-adds, so the sums come out as Python's do (walkable(native=False) gives the same triangles to the bit).
set -e
CXX="$LOCALAPPDATA/HookshotBuilder/versions/v2.0.14/HookshotBuilder/tools/llvm-mingw/bin/x86_64-w64-mingw32-clang++"
"$CXX" -std=c++20 -O3 -ffp-contract=off -shared -static -o oot/navwalk.dll native/navwalk.cpp
echo built oot/navwalk.dll
