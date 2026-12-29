#!/usr/bin/env bash
# Replay the reviewed GOP path on synthetic memory. No firmware or device access.
set -euo pipefail
test "$(id -u)" != 0
here=$(cd "$(dirname "$0")" && pwd)
base=${H3_BASE:-"$HOME/jinghu-h3.zI19NN0C"}
repos="$base/jinghu-work/repos"
mu=${MU_BASECORE:-"$HOME/jinghu-fw.3z9MTlzp/repos/mu_basecore"}
db="$repos/UniXNU/drivers/DarwinBoot"
o1="$repos/Mu-XringO1"
test "$(git -C "$o1" rev-parse HEAD)" = d2056215c99dee6fc2facd9a0a2dd2490889603b
test "$(git -C "$db" rev-parse HEAD)" = 28bf7aead2e1aa5db8433c58db5d3c9bad8bc71d
test "$(git -C "$mu" rev-parse HEAD)" = cfb93724a06ff86ff5ba971413368a7809ee42a5
changes=$(git --no-optional-locks -C "$mu" status --porcelain -uall -- MdePkg/Include MdeModulePkg/Include)
test -z "$changes"
env -i PATH=/usr/bin:/bin timeout 45s "$base/local/usr/bin/bwrap" \
  --unshare-all --die-with-parent --new-session --ro-bind /usr /usr \
  --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
  --proc /proc --dev /dev --tmpfs /tmp --chdir /tmp \
  --ro-bind "$mu/MdePkg/Include" /mde --ro-bind "$mu/MdeModulePkg/Include" /module \
  --ro-bind "$mu/MdeModulePkg/Library/FrameBufferBltLib/FrameBufferBltLib.c" /src/FrameBufferBltLib.c \
  --ro-bind "$o1/Silicon/Xring/O1Pkg/Drivers/O1GopDxe/O1GopDxe.c" /src/O1GopDxe.c \
  --ro-bind "$db/DarwinBootPkg/Driver/BootVideo.h" /src/BootVideo.h \
  --ro-bind "$db/DarwinBootPkg/Driver/DarwinBoot.c" /src/DarwinBoot.c \
  --ro-bind "$here/gop_host.c" /src/gop_host.c \
  -- bash -eu <<'SH'
sha256sum -c <<'SUMS'
aed3a9b0203b20eb9c3fe7d505c015c8bf92e0fff07b3b11a5d4c4d7da090b4f  /src/O1GopDxe.c
3c4ef872faa7e042bcd2199a225c28ae50afe6768363734210f73645e683fb53  /src/FrameBufferBltLib.c
8d25e85a166b272a1cbc0a5238288670e2707303f4cd97aef180ebf0c42246c4  /src/BootVideo.h
c69b5d21d7e0d837b1a74bd9c22ac71d473d4edf66b2e2cdb28a7784dc5a8ceb  /src/DarwinBoot.c
SUMS
# Constants, state, O1DpuPresent, O1GopRefresh, O1GopBlt and ReadBootVideo.
# Exclude device discovery, the physical EBS handler and all loader entry paths.
sed -n '18,48p;71p;73p;76,78p;88,159p;224,251p' /src/O1GopDxe.c > o1.inc
sed -n '71,86p' /src/DarwinBoot.c > video.inc
gcc -std=c11 -O1 -g -fshort-wchar -fno-strict-aliasing -DMDEPKG_NDEBUG \
    -Wall -Wextra -Werror -Wno-unused-parameter -I. -I/mde/X64 -I/mde -I/module \
    -no-pie -fsanitize=address,undefined -fno-sanitize-recover=all /src/gop_host.c -o probe
./probe
SH
