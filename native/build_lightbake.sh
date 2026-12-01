#!/bin/sh
# Builds oot/lightbake.dll (the light baker's ray tracer, native/lightbake.cpp, and the block-picture codec, native/texcodec.cpp) with
# HookshotBuilder's clang. Run from map_editor/.
set -e
CXX="$LOCALAPPDATA/HookshotBuilder/versions/v2.0.14/HookshotBuilder/tools/llvm-mingw/bin/x86_64-w64-mingw32-clang++"
"$CXX" -std=c++20 -O3 -shared -static -o oot/lightbake.dll native/lightbake.cpp native/texcodec.cpp
echo built oot/lightbake.dll
