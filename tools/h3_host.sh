#!/bin/bash
# Run via the offline jinghu_host h3 sandbox in docs/host.md.
set -eu
umask 077
test "$PWD" = /lab/upstream
test "$(id -u)" != 0
test "$(git rev-parse HEAD)" = 8fd49e15ecb4f781c9b8ce299a19310d1e54d314
test -z "$(git status --porcelain --untracked-files=no)"
test -z "$(ls -A build)"
repos=/lab/jinghu-work/repos
core=$repos/UniXNU
export PATH=/host/usr/lib/llvm-18/bin:/host/usr/bin:/host/bin:$PATH
export LD_LIBRARY_PATH=/host/usr/lib/x86_64-linux-gnu:$LD_LIBRARY_PATH
python3 -X utf8 - <<'PY'
import tomllib
from pathlib import Path
from tools import sources

sources.check()
board = tomllib.loads(Path("board.toml").read_text())["board"]
if board["name"] != "jinghu" or board["example"] is not True:
    raise SystemExit("Expected the unmodified jinghu example")
PY

# Record the actual refusals. Any different outcome needs a new investigation.
expect_block() {
  local name=$1 pattern=$2 rc=0
  shift 2
  "$@" >"build/$name.log" 2>&1 || rc=$?
  echo "$name rc=$rc"
  test "$rc" -eq 1
  grep -F -- "$pattern" "build/$name.log"
}

flags=(-D "$PWD" --out "$PWD/build/h3" --local-module "soc:xring-o1=$repos/UniXNU-xring-o1-common"
       --uefi "$repos/Mu-XringO1" --edk2 "$repos/edk2")
python3 "$core/unixnu" defconfig jinghu_macos_defconfig "${flags[@]}"
for step in kernel firmware; do
  expect_block "$step" "EXAMPLE device repository" python3 "$core/unixnu" build "$step" "${flags[@]}"
done

# Only query the upstream preflights. Do not invoke internal build functions.
python3 -X utf8 - "${flags[@]}" <<'PY'
import sys
from tools.upstream import cli, kernel
from tools.sources import REPOS
from unixnu import firmware
from unixnu.util import Error

ctx = cli.Context(cli.parser().parse_args(["build", "firmware", *sys.argv[1:]]))
firmware.preflight_toolchain(ctx)
for check, args in [(kernel.linux_env, ()), (cli.need_uefi, ()),
                    (firmware.uefi_config, (REPOS / "Mu-XringO1",))]:
    try:
        check(ctx, *args)
    except Error as exc:
        print(check.__name__, exc)
    else:
        print(check.__name__, "available")
PY

CPLUS_INCLUDE_PATH=/host/usr/include:/host/usr/include/x86_64-linux-gnu \
LIBRARY_PATH=/host/usr/lib/x86_64-linux-gnu \
  python3 "$core/scripts/linux/setup-toolchain.py" --check
PATH="$core/scripts/linux:$PATH" make -C "$repos/AvailabilityVersions" install -j2 \
  OBJROOT="$PWD/build/availability" SYMROOT="$PWD/build/availability" DSTROOT="$PWD/build/fakeroot" \
  CMAKE="$(command -v cmake)" NINJA="$(command -v ninja)" >build/availability.log 2>&1
test -x build/fakeroot/usr/local/libexec/availability.pl
cat >build/builtin.c <<'C'
#if !__has_builtin(__builtin_xnu_type_summary)
#error missing __builtin_xnu_type_summary
#endif
C
expect_block clang "error: missing __builtin_xnu_type_summary" clang \
  -target arm64e-apple-macos26.0 -fsyntax-only build/builtin.c
expect_block lld "unknown argument '-kernel'" ld64.lld -arch arm64 -kernel \
  -o build/kernel-probe -platform_version macos 26.0 26.0

# Standalone package only. BaseTools needs its own writable source copy.
export UNIXNU_EDK2=$PWD/build/edk2 UNIXNU_BUILD_DIR=$PWD/build/package JOBS=2
export CLANG_BIN=/host/usr/lib/llvm-18/bin/
mkdir "$UNIXNU_EDK2" "$UNIXNU_BUILD_DIR"
cp -a "$repos/edk2"/{MdePkg,BaseTools} "$UNIXNU_EDK2/"
C_INCLUDE_PATH=/host/usr/include LIBRARY_PATH=/host/usr/lib/x86_64-linux-gnu \
  make -C "$UNIXNU_EDK2/BaseTools/Source/C" -j2 >build/basetools.log 2>&1
bash "$core/package/build.sh" -b DEBUG -t CLANGPDB >build/package.log 2>&1

python3 -I - <<'PY'
from pathlib import Path
import hashlib
import re
import subprocess

root = Path("build/package/Build")
out = root / "Out/AARCH64-DEBUG"
apps = {"HelloPayload", "UniXNU"}
drivers = {"SampleDriver", "UniXNUDxe", "UniXNURamDiskDxe", "XnuTest"}
if {p.stem for p in out.glob("*.efi")} != apps | drivers:
    raise SystemExit("Unexpected EFI output set")
for name in sorted(apps | drivers):
    path = out / (name + ".efi")
    report = subprocess.check_output(["llvm-readobj", "--file-headers", path], text=True)
    subsystem = "EFI_APPLICATION" if name in apps else "EFI_BOOT_SERVICE_DRIVER"
    markers = ["IMAGE_FILE_MACHINE_ARM64 (0xAA64)", "Magic: 0x20B",
               "IMAGE_SUBSYSTEM_" + subsystem + " ", "ImportTableSize: 0x0\n"]
    if not all(marker in report for marker in markers):
        raise SystemExit(f"Unexpected PE header: {name}")
    entry = int(re.search(r"AddressOfEntryPoint: (0x[0-9A-Fa-f]+)", report)[1], 16)
    link_map, = (root / "UniXNU/DEBUG_CLANGPDB/AARCH64").glob(f"**/DEBUG/{name}.map")
    line, = [s for s in link_map.read_text().splitlines() if s.endswith(" _ModuleEntryPoint")]
    if not entry or int(line.split()[0], 16) != entry:
        raise SystemExit(f"Entry mismatch: {name}")
    data = path.read_bytes()
    print(name, subsystem, hex(entry), len(data), hashlib.sha256(data).hexdigest())
PY
