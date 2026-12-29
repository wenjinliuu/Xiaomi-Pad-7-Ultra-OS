#!/usr/bin/env bash
# Run only the reviewed Mu writer on synthetic bytes, with private tmpfs and no network.
set -euo pipefail
base=${H3_BASE:-"$HOME/jinghu-h3.zI19NN0C"}
mu="$base/jinghu-work/repos/Mu-XringO1"
src="$mu/Silicon/Xring/O1Pkg/Library/O1RamLogLib/O1RamLogLib.c"
here=$(cd "$(dirname "$0")" && pwd)
test "$(git -C "$mu" rev-parse HEAD)" = d2056215c99dee6fc2facd9a0a2dd2490889603b
test "$(id -u)" != 0
env -i PATH=/usr/bin:/bin "$base/local/usr/bin/bwrap" \
  --unshare-all --die-with-parent --new-session --ro-bind /usr /usr \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp --chdir /tmp \
  --ro-bind "$src" /src/O1RamLogLib.c \
  --ro-bind "$here/writer_host.c" /src/writer_host.c \
  --ro-bind "$here/test_replay.py" /src/test_replay.py \
  --ro-bind "$here/ramlog.py" /src/ramlog.py \
  -- bash -eu <<'SH'
echo '3d10996c90b7513aca5428ccc703a9c28287948521d7065d8d88311e685ad077  /src/O1RamLogLib.c' | sha256sum -c -
mkdir Library
touch Base.h Library/{ArmLib,BaseLib,CacheMaintenanceLib,PcdLib,SerialPortLib}.h
for flags in 00 01 10 11; do
    gcc -I. -std=c11 -Wall -Wextra -Werror -Wno-unused-parameter \
        -DZERO_BASE="${flags:0:1}" -DZERO_SIZE="${flags:1:1}" /src/writer_host.c -o "writer-$flags"
done
D0_WRITER=/tmp/writer python3 -B /src/test_replay.py -v
SH
