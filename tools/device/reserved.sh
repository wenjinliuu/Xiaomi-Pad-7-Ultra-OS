#!/usr/bin/env bash
# Run the independent inventory and Mu adapter on synthetic DTBs only.
set -euo pipefail
base=${H3_BASE:-"$HOME/jinghu-h3.zI19NN0C"}
mu="$base/jinghu-work/repos/Mu-XringO1"
here=$(cd "$(dirname "$0")" && pwd)
deb=${1:?expected path to python3-libfdt_1.7.0-2build1_amd64.deb}
test "$(id -u)" != 0
test "$(git -C "$mu" rev-parse HEAD)" = d2056215c99dee6fc2facd9a0a2dd2490889603b
test "$(git -C "$base/upstream" rev-parse HEAD)" = 8fd49e15ecb4f781c9b8ce299a19310d1e54d314
env -i PATH=/usr/bin:/bin "$base/local/usr/bin/bwrap" \
  --unshare-all --die-with-parent --new-session --ro-bind /usr /usr \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp --chdir /tmp \
  --ro-bind "$base/local/usr" /tools --ro-bind "$(realpath "$deb")" /libfdt.deb \
  --ro-bind "$mu/Silicon/Xring/O1Pkg/Include/O1DynamicRam.h" /src/O1DynamicRam.h \
  --ro-bind "$base/upstream/tests/ram_adapter.c" /src/ram_adapter.c \
  --ro-bind "$here/reserved.py" /src/reserved.py \
  --ro-bind "$here/test_reserved.py" /src/test_reserved.py \
  --setenv LD_LIBRARY_PATH /tools/lib/x86_64-linux-gnu -- bash -eu <<'SH'
sha256sum -c <<'SUMS'
110e972725c555dfd0b5ef31ed91cb6e6422bd056f5cf762368def9eaad15b43  /libfdt.deb
46ec3d2471bb413e69e8efb176585ae523a9cb552d597b4b6dc1009f1c75f319  /src/O1DynamicRam.h
5263353a798e8f95a8a2ae09c5fc036a73b18e3c9ecf20782c6009e7224ee859  /src/ram_adapter.c
SUMS
dpkg-deb -x /libfdt.deb python
gcc -std=c11 -Wall -Wextra -Werror /src/ram_adapter.c -o adapter
PYTHONPATH=/tmp/python/usr/lib/python3/dist-packages python3 -B /src/test_reserved.py -v
SH
