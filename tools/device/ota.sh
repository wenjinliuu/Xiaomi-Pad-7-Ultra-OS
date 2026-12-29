#!/usr/bin/env bash
# Offline only. Bind four private OTA ranges and two pinned Ubuntu packages.
set -euo pipefail
lab=$(realpath "${1:?expected private OTA range directory}")
here=$(cd "$(dirname "$0")" && pwd)
base=${H3_BASE:-"$HOME/jinghu-h3.zI19NN0C"}
mu="$base/jinghu-work/repos/Mu-XringO1"
test "$(id -u)" != 0
test "$(git -C "$mu" rev-parse HEAD)" = d2056215c99dee6fc2facd9a0a2dd2490889603b
mounts=()
for name in bn.d.miui.com.meta boot.bin vendor_boot.bin dtbo.bin \
    python3-libfdt_1.7.0-2build1_amd64.deb python3-protobuf_3.21.12-8.2ubuntu0.4_amd64.deb; do
    test -f "$lab/$name" && test ! -L "$lab/$name" || exit 2
    mounts+=(--ro-bind "$lab/$name" "/input/$name")
done
env -i PATH=/usr/bin:/bin "$base/local/usr/bin/bwrap" \
  --unshare-all --die-with-parent --new-session --ro-bind /usr /usr \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp --chdir /tmp "${mounts[@]}" \
  --ro-bind "$base/local/usr" /tools --setenv LD_LIBRARY_PATH /tools/lib/x86_64-linux-gnu \
  --ro-bind "$mu/Platforms/Xiaomi/jinghuPkg/jinghu.dsc" /src/jinghu.dsc \
  --ro-bind "$here/reserved.py" /src/reserved.py --ro-bind "$here/ota.py" /src/ota.py \
  -- bash -eu <<'SH'
sha256sum -c <<'SUMS'
110e972725c555dfd0b5ef31ed91cb6e6422bd056f5cf762368def9eaad15b43  /input/python3-libfdt_1.7.0-2build1_amd64.deb
cf2105bd65e41d6a2554dc75110df767b1522320e56a4dab19d81594bb075a0b  /input/python3-protobuf_3.21.12-8.2ubuntu0.4_amd64.deb
30b4b05aa71f7444fa800a52e7d9e8a08d69242bee3b1be78adeb7382e9a31e0  /src/jinghu.dsc
SUMS
for pkg in /input/*.deb; do dpkg-deb -x "$pkg" python; done
export PYTHONPATH=/tmp/python/usr/lib/python3/dist-packages
export PROTOCOL_BUFFERS_PYTHON_IMPLEMENTATION=python
python3 -B /src/ota.py
SH
