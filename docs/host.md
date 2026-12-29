# Linux 主机实验

目标是在远程 Linux 上复现 Ultra 上游的 Windows 基线。[H0](runs/2026-12-29-H0.md)、[H1](runs/2026-12-29-H1.md) 和 [H2](runs/2026-12-29-H2.md) 已在 Ubuntu x86_64 通过。[H3](runs/2026-12-29-H3.md) 已定位板级阻塞，并独立链接通用 UEFI 包。无需连接平板。原始输出保存在仓库外，执行前确认磁盘、内存、网络与依赖，不在共享主机上直接安装系统软件。

## H0–H3 共用准备

基线为 [UniXNU-jinghu 固定提交](https://github.com/yanghoalin/UniXNU-jinghu/tree/8fd49e15ecb4f781c9b8ce299a19310d1e54d314)。需要 Git、Python 3.11+、GCC 和 dtc（设备树编译器）。下载依赖与本机执行分开记录。先在无密钥的隔离环境审阅上游脚本。

```bash
set -eu
umask 077
project=$(git rev-parse --show-toplevel)  # 从本项目工作树启动
git --version
python3 --version
gcc --version
if command -v dtc >/dev/null; then dtc --version; fi
lab=$(mktemp -d "$HOME/jinghu-host.XXXXXXXX")
cd "$lab"
git clone --no-checkout https://github.com/yanghoalin/UniXNU-jinghu.git upstream
cd upstream
rev=8fd49e15ecb4f781c9b8ce299a19310d1e54d314
git checkout --detach "$rev"
test "$(git rev-parse HEAD)" = "$rev"
# 先审阅 tools/sources.py、tools/ram.py、其导入模块和 tests/ram_adapter.c
cd "$lab"
```

每个阶段用新的 `lab`，在同一个 Bash 会话执行共用准备，再选要运行的阶段。以下按本次 Ubuntu 24.04 amd64 的做法，仅下载并解包到实验目录。需允许非特权用户命名空间，系统已有 libyaml。软件源若不再提供同版包，应另记实际版本。

```bash
mkdir -p "$lab"/{deb,local,jinghu-work}
(
  cd "$lab/deb"
  apt-get download device-tree-compiler=1.7.0-2build1 libfdt1=1.7.0-2build1 bubblewrap=0.9.0-1ubuntu0.3
  for pkg in *.deb; do dpkg-deb -x "$pkg" "$lab/local"; done
)

# 仅下载阶段允许联网并写入依赖目录。测试阶段两个源码目录只读。
jinghu_host() {
  local -a mounts
  case "$1" in
    fetch) mounts=(--ro-bind /etc/resolv.conf /etc/resolv.conf --ro-bind /etc/ssl/certs /etc/ssl/certs
                   --bind "$lab/jinghu-work" /lab/jinghu-work) ;;
    test)  mounts=(--unshare-net --ro-bind "$lab/jinghu-work" /lab/jinghu-work) ;;
    h3) mounts=(--unshare-net --ro-bind "$lab/jinghu-work" /lab/jinghu-work
                --ro-bind "$lab/host" /host --bind "${run:?}/build" /lab/upstream/build) ;;
    standard|cross) mounts=(--unshare-net --ro-bind "$lab/jinghu-work" /lab/jinghu-work
                      --bind "${run:?}/build" /lab/upstream/build) ;;
    *) return 2 ;;
  esac
  shift
  env -i PATH=/usr/bin:/bin timeout 900s nice -n 10 "$lab/local/usr/bin/bwrap" \
    --unshare-user --unshare-pid --unshare-ipc --unshare-uts --die-with-parent --new-session \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --dev /dev --proc /proc --tmpfs /tmp --dir /tmp/home \
    --ro-bind "$lab/local/usr" /tools --ro-bind "$lab/upstream" /lab/upstream \
    "${mounts[@]}" --chdir /lab/upstream \
    --setenv GIT_ALLOW_PROTOCOL https --setenv HOME /tmp/home --setenv GIT_TERMINAL_PROMPT 0 --setenv PYTHONDONTWRITEBYTECODE 1 \
    --setenv PATH /tools/bin:/usr/bin:/bin --setenv LD_LIBRARY_PATH /tools/lib/x86_64-linux-gnu \
    -- "$@"
}
jinghu_host test dtc --version
```

## H0 · 动态内存实验

分开记录下载和离线测试的退出码。下载后先检查 Mu 的固定提交与头文件，再继续。

```bash
cd "$lab/upstream"
jinghu_host fetch python3 -X utf8 tools/sources.py --ram-only
mu="$lab/jinghu-work/repos/Mu-XringO1"
test "$(git -C "$mu" rev-parse HEAD)" = d2056215c99dee6fc2facd9a0a2dd2490889603b
cat "$mu/Silicon/Xring/O1Pkg/Include/O1DynamicRam.h"
```

确认适配器只调用合成设备树解析逻辑后执行。上游脚本还会校验头文件摘要、每个预期输出和拒绝用例的返回码。

```bash
jinghu_host test python3 -X utf8 -m tools.ram > ../ram.json
python3 -I - <<'PY'
import json
from pathlib import Path
result = json.loads(Path("../ram.json").read_text())
cases = result["synthetic"]
checks = [
    len(cases) == 10,
    result["live_map_verified"] is False,
    result["stock_o80"] is None,
    cases["12-gib"]["total_gib"] == cases["cuts-test-window"]["total_gib"] == 12,
    cases["12-gib"]["bank1_gib"] == cases["cuts-test-window"]["bank1_gib"] == 8,
    int(cases["12-gib"]["end_exclusive"], 16) == 0x2FFFFE000,
    int(cases["cuts-test-window"]["end_exclusive"], 16) == 0x1E8000000,
    {k for k, v in cases.items() if v.get("rejected") is True} == {"too-little-main", "oversized-bank"},
]
if not all(checks):
    raise SystemExit(f"Unexpected synthetic results: {checks}")
print("H0 synthetic checks passed. Live map unverified.")
PY
```

[测试源码](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/tools/ram.py)给出的两组 12 GiB 输入有不同的保留区。第二组可用上界降低，说明只看总容量可能选错内核内存区域。即使全部通过，也不知道用户设备的真实内存布局。不要把上述地址写进真机配置。

若拉取失败，先区分权限、网络与固定版本缺失。若编译失败，保存首条有效报错和编译命令。Windows 路径、可执行文件名或工具差异仅作为待验证假设。保留原样基线，在独立分支尝试最小改动，使用相同输入复测。

## H1–H3 源码准备

执行共用准备，无需先运行 H0。额外需要 G++。核对 `sources.json`、锁文件、下载脚本和 `check.py`。只在获取固定版本时联网。

```bash
jinghu_host test g++ --version
mkdir -p "$lab/upstream/build"
jinghu_host fetch python3 -X utf8 tools/sources.py
```

审阅实际调用的 UniXNU 脚本、主机测试、C/C++ 源码与固件摘取逻辑。确认示例板限制开启。以下函数为每次离线检查创建新目录，即使失败也保存退出码和已有结果。缺少结果文件时检查标准错误。

```bash
jinghu_check() {
  local rc=0
  local -a args=()
  case "$1" in
    standard) ;;
    cross) args=(--cross) ;;
    *) return 2 ;;
  esac
  run=$(mktemp -d "$lab/$1.XXXXXXXX")
  mkdir "$run/build"
  jinghu_host "$1" python3 -X utf8 check.py "${args[@]}" >"$run/stdout" 2>"$run/stderr" || rc=$?
  printf '%s\n' "$rc" >"$run/exit"
  if test -f "$run/build/results.json"; then
    cp "$run/build/results.json" "$run/results.json"
  fi
  tail -n 15 "$run/stdout" "$run/stderr"
  return "$rc"
}
```

## H1 · 默认主机检查

```bash
jinghu_check standard
python3 -I - "$run/results.json" <<'PY'
import json, sys
from pathlib import Path
r = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
if not all((
    (r["status"], r["mode"], r["scope"]) == ("passed", "standard", "offline-only"),
    r["configuration"]["name"] == "jinghu" and r["configuration"]["example_guard"] is True,
    all(r[k] is False for k in ("xnu_linked", "flashable", "device_booted")),
    len(r["sources"]["revisions"]) == 15 and len(r["sources"]["submodules"]) == 5,
    r["guard_tests"] == 28 and r["soc"]["passed"] == 18,
    r["patches"]["applied"] == 176 and r["patches"]["tree"] == "92d3fe2fd2d37f5e404d34058d090300fcba8cfd",
)):
    raise SystemExit("Unexpected H1 result")
print("H1 standard checks passed")
PY
sha256sum "$run/results.json"
```

## H2 · 局部交叉编译

在新的实验目录执行共用准备和 H1、H2 源码准备。可跳过单独的 H1 默认检查，`--cross` 会重跑这些用例。先审阅上游 `check.py`、`tools/cross.py`、`tools/compiler.py` 和 `tools/firmware_objects.py`。以下命令使用 Python 3.12 的 venv 和 GNU ar。只下载交叉编译需要的四个固定版本 wheel，缺包时停止并记录。

```bash
cd "$lab"
python3 -m venv venv
grep -E '^(ziglang|capstone|pyelftools|lief)==' upstream/requirements-full.txt >cross.txt
test "$(wc -l <cross.txt)" -eq 4
venv/bin/python -I -m pip --isolated --disable-pip-version-check download \
  --only-binary=:all: --no-deps -r cross.txt -d wheels
sha256sum wheels/*.whl >wheels.sha256
venv/bin/python -I -m pip --isolated install --no-index --find-links wheels \
  --no-deps --no-compile --target jinghu-work/pkgs -r cross.txt
jinghu_host test ../jinghu-work/pkgs/ziglang/zig version
```

确认 Zig 为 0.14.1。核对实际文件头及静态库成员，重复两次并比对报告和产物。核验脚本只读取产物，不执行 EFI 程序。

```bash
for attempt in 1 2; do
  jinghu_check cross
  python3 -I "$project/tools/verify_h2.py" "$run/build" >"$run/verified"
  sha256sum "$run/results.json" "$run/verified"
  if test "$attempt" = 1; then
    first=$run
  else
    cmp "$first/results.json" "$run/results.json"
    cmp "$first/verified" "$run/verified"
  fi
done
```

## H3 · 构建依赖与独立 UEFI 包

在新目录完成共用准备和 H1–H3 源码准备即可。审阅固定版本的 UniXNU 命令入口、Linux 预检、AvailabilityVersions、EDK II BaseTools、独立包构建脚本和[本项目复测脚本](../tools/h3_host.sh)。保留示例板保护。扩展本次私有的 EDK II 稀疏检出，子模块提交由父仓库锁定。

```bash
cd "$lab"
jinghu_host fetch bash -ec '
  cd ../jinghu-work/repos/edk2
  git sparse-checkout set --cone MdePkg BaseTools
  git submodule update --init --checkout --depth=1 -- \
    MdePkg/Library/MipiSysTLib/mipisyst BaseTools/Source/C/BrotliCompress/brotli
'
```

以下为 Ubuntu 24.04 amd64 本机配方，依赖系统已有的 GCC、G++、make、gawk、zlib 开发文件和 LLVM 18 运行库。仅解包到实验目录。缺少列出的运行库时按主机版本补齐，不要改系统链接。上游安装模式会修改系统，本实验只执行 `--check`。

```bash
mkdir -p "$lab/host" "$lab/host-deb"
(
  cd "$lab/host-deb"
  apt-get download m4 flex bison libclang-common-18-dev clang-18 libjsoncpp25 librhash0 \
    cmake-data cmake libmd-dev libbsd-dev libclang-18-dev libssl-dev lld-18 libpfm4 \
    llvm-18 llvm-18-dev mtools ninja-build tcsh unifdef uuid-dev pkgconf pkgconf-bin libpkgconf3
  for pkg in *.deb; do dpkg-deb -x "$pkg" "$lab/host"; done
)
for f in libclang-18.so.18 libssl.so.3 libuuid.so.1.3.0 libmd.so.0.1.0; do
  test -f "/usr/lib/x86_64-linux-gnu/$f"
  ln -s "/usr/lib/x86_64-linux-gnu/$f" "host/usr/lib/x86_64-linux-gnu/$f"
done
ln -s /usr/bin/gcc host/usr/bin/cc
ln -s /usr/bin/g++ host/usr/bin/c++
ln -s /usr/bin/gawk host/usr/bin/awk
```

离线复测时保留每轮日志。脚本检查两个板级入口仍被拒绝，复现普通 LLVM 的两项限制，再构建通用包并核对六份 PE 文件和链接映射。退出 0 仅表示本组检查完成。若以后更换工具链或板级配置，应重新评估预期。

```bash
run=$(mktemp -d "$lab/h3.XXXXXXXX")
mkdir "$run/build"
rc=0
jinghu_host h3 bash -s <"$project/tools/h3_host.sh" >"$run/report" 2>&1 || rc=$?
printf '%s\n' "$rc" >"$run/exit"
tail -n 25 "$run/report"
test "$rc" -eq 0
```

`--full` 包含本地原厂数据核验，与完整内核构建是两回事。当前不需要获取 OTA。不得公开原始构建目录。按 [交接格式](../STATUS.md)记录结论。

## H3 续 · XNU 专用 Linux 工具链与准备链路

基于上一节的 `H3_BASE`（已完成 H3 依赖准备和私有主机开发包解包的隔离目录），另建空白私有目录 `H3_LAB`。先审阅 [`tools/h3_toolchain/`](../tools/h3_toolchain/) 中的锁文件与脚本，仅在 `fetch` 阶段联网拉取 9 个公开仓库；随后在断网的 Bubblewrap 沙箱内将 `/opt/unixnu-linux` 绑定到 `$H3_LAB/out`，把 `xcrun`/`plutil`/`codesign` 映射到沙箱 `/usr/bin`，不修改宿主机系统目录。

```bash
H3_BASE=$lab  # 指向已完成 H3 源码与 host-deb 准备的隔离目录
H3_LAB=$(mktemp -d "$HOME/jinghu-h3-tools.XXXXXXXX")
export H3_BASE H3_LAB
bash "$project/tools/h3_toolchain/run.sh" fetch
bash "$project/tools/h3_toolchain/run.sh" tools
bash "$project/tools/h3_toolchain/run.sh" llvm
```

说明：[`llvm.sh`](../tools/h3_toolchain/llvm.sh) 在稀疏检出 `llvm-project` 时显式包含 `libc`（规避 CMake 路径校验失败），叠加上游 `llvm-xnu-builtin-type.patch` 与本项目最小补丁 [`patches/llvm/llvm-ptrauth-authenticates-null-values.patch`](../patches/llvm/llvm-ptrauth-authenticates-null-values.patch)，从 H3 续 3 起以 `-O2 -DNDEBUG`、`-DLLVM_USE_LINKER=lld` 和 `-DLLVM_ENABLE_ASSERTIONS=OFF` 构建，限制 `-j3` 和 `LLVM_PARALLEL_LINK_JOBS=1`。重配旧构建目录前先检查 `df -h /`。[`run.sh`](../tools/h3_toolchain/run.sh) 同步在沙箱 `/usr/bin` 映射 `csh -> /host/bin/tcsh` 以满足 XNU `SETUP/config/doconf` 的 `#!/bin/csh -f`。

离线联测与真实 XNU 准备验证各跑两轮并核对摘要。`check` 同步核验 4 参数 `__ptrauth("authenticates-null-values")` 的 `arm64e` 汇编生成与 3 组负例；`prep` 保留 `board.toml` 的 `example = true` 保护，仅向 `HOST_CC` 包装注入私有 `/host/usr/include` 与 `/host/usr/lib/x86_64-linux-gnu`（防止宿主头文件泄露到目标交叉编译），验证 `xnu-12377.121.6` 的 `make installhdrs`、`arm64e` `build-firehose.sh` 与 `arm64`/`arm64e` 支持库：

```bash
for i in 1 2; do
  bash "$project/tools/h3_toolchain/run.sh" check >"$H3_LAB/logs/check.$i" 2>&1
  bash "$project/tools/h3_toolchain/run.sh" prep  >"$H3_LAB/logs/prep.$i"  2>&1
done
grep -E '^(arm64|arm64e)\.macho |^ptrauth4 ' "$H3_LAB/logs/check.1" "$H3_LAB/logs/check.2"
grep -E '^(Patched XNU|Kernel\.framework|ARTIFACT )' "$H3_LAB/logs/prep.1" "$H3_LAB/logs/prep.2"
```

详见 [H3 工具链实验记录](runs/2026-12-29-H3-2.md)与 [H3 续 2 补丁验证记录](runs/2026-12-29-H3-3.md)。

## H3 续 3 · 断网构建 jinghu 的 arm64e XNU

复用上述只读 `H3_BASE` 和内核线独占的 `H3_LAB`。先完成优化版 `llvm` 和 `check`。审阅 [UniXNU 补丁](../patches/unixnu/) 与 [内核实验脚本](../tools/h3_toolchain/xnu_kernel.py) 后执行下列命令。每次使用新的私有副本，`kernel-stage` 只核对输入、配置、补丁树与准备环境，可单独运行。

```bash
bash "$project/tools/h3_toolchain/run.sh" kernel-stage
bash "$project/tools/h3_toolchain/run.sh" kernel
```

在输出的 `Results: /work/kernel-…` 对应的 `$H3_LAB/work/kernel-…` 查看 `bootstrap.log`、`archive-1.log` 至 `archive-5.log` 和 `link.log`。首轮 `XNU_BOOTSTRAP=1` 省略外部归档，必须在 ld64 重现[基线的四个未定义符号](runs/2026-12-29-H3-4.md)，随后核对编译记录与 `link.filelist` 中的每个对象。ArmCpu 使用[玄戒公共层的私有副本及可选休眠补丁](../patches/xring-o1/01-optional-sleep.patch)。在 XNU 副本应用[三个本地补丁](../patches/xnu/)后，先复测无外部归档的 `XNU_BOOTSTRAP=1`（`bootstrap-fixed.log`）。再按 `board.toml` 顺序构建归档，执行 `XNU_BOOTSTRAP=0`。核对成品与 bootstrap 哈希不同、入口正确且 `link.map` 含实际归档成员后才算通过。全程保留示例板保护，不制作预链接镜像。

另可用纯 Python 对同一次运行的产物做[独立只读核验](../tools/h3_toolchain/verify_kernel.py)。将 `stage` 设为该轮输出中 `Results:` 后的沙箱路径。

```bash
obj="$H3_LAB${stage:?}/tree/build/xnu/ios-obj/DEVELOPMENT_ARM64_BCM2837"
python3 -I "$project/tools/h3_toolchain/verify_kernel.py" "$obj/mach.development.bcm2837.unstripped"
```

[第二轮记录](runs/2026-12-29-H3-4-2.md)列出了具体修复、各阶段退出码与验证边界。
