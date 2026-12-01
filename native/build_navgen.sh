#!/bin/sh
# Builds oot/navgen.dll, the walk map generator's native code: its cutting and floods (native/navgen.cpp), its simplification
# (native/navsimp.cpp), the gap pass's search (native/navgap.cpp) and the clusters (native/navcluster.cpp), with HookshotBuilder's clang.
# Run from map_editor/.
# -ffp-contract=off: no fused multiply-adds, so the sums come out as numpy's do (oot/navgen.py's numpy version gives the same pieces).
set -e
CXX="$LOCALAPPDATA/HookshotBuilder/versions/v2.0.14/HookshotBuilder/tools/llvm-mingw/bin/x86_64-w64-mingw32-clang++"
"$CXX" -std=c++20 -O3 -ffp-contract=off -shared -static -o oot/navgen.dll native/navgen.cpp native/navsimp.cpp native/navgap.cpp native/navcluster.cpp
echo built oot/navgen.dll
