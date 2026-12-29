#!/bin/bash
set -eu
export LC_ALL=C
unset CPLUS_INCLUDE_PATH C_INCLUDE_PATH LIBRARY_PATH
if ! test -e llvm-project; then
  git clone -q --shared --no-checkout /sources/llvm-project llvm-project
  git -C llvm-project sparse-checkout set llvm clang cmake third-party runtimes libc compiler-rt clang-tools-extra
  git -C llvm-project checkout -q --detach 58c46bae21181fb4240cf964461bea738d96d50e
  git -C llvm-project apply /core/scripts/linux/llvm-xnu-builtin-type.patch
fi
git -C llvm-project apply --reverse --check /core/scripts/linux/llvm-xnu-builtin-type.patch
if ! git -C llvm-project apply --reverse --check /patches/llvm/llvm-ptrauth-authenticates-null-values.patch 2>/dev/null; then
  git -C llvm-project apply /patches/llvm/llvm-ptrauth-authenticates-null-values.patch
fi
git -C llvm-project apply --reverse --check /patches/llvm/llvm-ptrauth-authenticates-null-values.patch
cmake -G Ninja -S llvm-project/llvm -B llvm-build \
  -DLLVM_ENABLE_PROJECTS=clang -DLLVM_TARGETS_TO_BUILD=AArch64 \
  -DCMAKE_BUILD_TYPE=Release -DLLVM_ENABLE_ASSERTIONS=OFF \
  -DLLVM_INCLUDE_TESTS=OFF -DLLVM_INCLUDE_EXAMPLES=OFF -DLLVM_INCLUDE_BENCHMARKS=OFF \
  -DCLANG_ENABLE_STATIC_ANALYZER=OFF -DCLANG_ENABLE_ARCMT=OFF -DLLVM_PARALLEL_LINK_JOBS=1 \
  -DCMAKE_C_COMPILER="$(command -v clang)" -DCMAKE_CXX_COMPILER="$(command -v clang++)" \
  -DCMAKE_INSTALL_PREFIX=/opt/unixnu-linux/llvm -DLLVM_USE_LINKER=lld \
  -DCMAKE_CXX_FLAGS_RELEASE="-O2 -DNDEBUG" -DCMAKE_C_FLAGS_RELEASE="-O2 -DNDEBUG"
ninja -C llvm-build -j3 install-clang install-clang-resource-headers
