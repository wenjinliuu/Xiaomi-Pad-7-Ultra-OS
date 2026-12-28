# Linux 主机实验

目标是在远程 Linux 上复现 Ultra 上游的 Windows 基线。[H0 已在 Ubuntu x86_64 复现](runs/2026-12-29-H0.md)，H1–H3 尚未执行。无需连接平板。原始输出保存在仓库外，执行前确认磁盘、内存、网络与依赖，不在共享主机上直接安装系统软件。

## H0 · 动态内存实验

基线为 [UniXNU-jinghu 固定提交](https://github.com/yanghoalin/UniXNU-jinghu/tree/8fd49e15ecb4f781c9b8ce299a19310d1e54d314)。需要 Git、Python 3.11+、GCC 和 dtc（设备树编译器）。下载依赖与本机执行分开记录。先在无密钥的隔离环境审阅上游脚本。

```bash
set -eu
umask 077
git --version
python3 --version
gcc --version
if command -v dtc >/dev/null; then dtc --version; fi
lab=$(mktemp -d "$HOME/jinghu-h0.XXXXXXXX")
cd "$lab"
git clone --no-checkout https://github.com/yanghoalin/UniXNU-jinghu.git upstream
cd upstream
rev=8fd49e15ecb4f781c9b8ce299a19310d1e54d314
git checkout --detach "$rev"
test "$(git rev-parse HEAD)" = "$rev"
# 先审阅 tools/sources.py、tools/ram.py、其导入模块和 tests/ram_adapter.c
cd "$lab"
```

已有隔离环境及全部工具时，可直接在 `"$lab/upstream"` 运行下面的 Python 命令，省略 `h0 fetch` 和 `h0 test` 前缀。共享 VPS 上若缺少 dtc，可按本次 Ubuntu 24.04 amd64 的做法，仅下载并解包到实验目录。需允许非特权用户命名空间，系统已有 libyaml。软件源若不再提供同版包，应另记实际版本。

```bash
mkdir -p "$lab"/{deb,local,jinghu-work}
(
  cd "$lab/deb"
  apt-get download device-tree-compiler=1.7.0-2build1 libfdt1=1.7.0-2build1 bubblewrap=0.9.0-1ubuntu0.3
  for pkg in *.deb; do dpkg-deb -x "$pkg" "$lab/local"; done
)

# 仅下载阶段允许联网并写入依赖目录。测试阶段两个源码目录只读。
h0() {
  local -a mounts
  case "$1" in
    fetch) mounts=(--ro-bind /etc/resolv.conf /etc/resolv.conf --ro-bind /etc/ssl/certs /etc/ssl/certs
                   --bind "$lab/jinghu-work" /lab/jinghu-work) ;;
    test)  mounts=(--unshare-net --ro-bind "$lab/jinghu-work" /lab/jinghu-work) ;;
    *) return 2 ;;
  esac
  shift
  env -i PATH=/usr/bin:/bin timeout 180s nice -n 10 "$lab/local/usr/bin/bwrap" \
    --unshare-user --unshare-pid --unshare-ipc --unshare-uts --die-with-parent --new-session \
    --ro-bind /usr /usr --symlink usr/bin /bin --symlink usr/lib /lib --symlink usr/lib64 /lib64 \
    --dev /dev --proc /proc --tmpfs /tmp --dir /tmp/home \
    --ro-bind "$lab/local/usr" /tools --ro-bind "$lab/upstream" /lab/upstream \
    "${mounts[@]}" --chdir /lab/upstream \
    --setenv HOME /tmp/home --setenv GIT_TERMINAL_PROMPT 0 --setenv PYTHONDONTWRITEBYTECODE 1 \
    --setenv PATH /tools/bin:/usr/bin:/bin --setenv LD_LIBRARY_PATH /tools/lib/x86_64-linux-gnu \
    -- "$@"
}
h0 test dtc --version
```

分开记录下载和离线测试的退出码。下载后先检查 Mu 的固定提交与头文件，再继续。

```bash
cd "$lab/upstream"
h0 fetch python3 -X utf8 tools/sources.py --ram-only
mu="$lab/jinghu-work/repos/Mu-XringO1"
test "$(git -C "$mu" rev-parse HEAD)" = d2056215c99dee6fc2facd9a0a2dd2490889603b
cat "$mu/Silicon/Xring/O1Pkg/Include/O1DynamicRam.h"
```

确认适配器只调用合成设备树解析逻辑后执行。上游脚本还会校验头文件摘要、每个预期输出和拒绝用例的返回码。

```bash
h0 test python3 -X utf8 -m tools.ram > ../ram.json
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

## H1–H3 · 后续独立任务

上面的 `h0` 函数只用于 H0。H1 的 `check.py` 需要写入上游的 `build/`，请在独立实验目录中为它准备可写挂载，避免覆盖上次结果。

按[上游复现文档](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/docs/reproduce.md)逐步执行。不要让 H0 一次拉取所有依赖。

| 阶段 | 动作 | 证据 |
| --- | --- | --- |
| H1 | 在上游目录运行 `python3 -X utf8 tools/sources.py`，再运行 `python3 -X utf8 check.py` | 核对退出码和本次 `build/results.json` 中的 passed 状态。每次运行会覆盖结果，先在私有位置留存 |
| H2 | 核实 Zig 0.14.1 的 Linux 路径后执行 `python3 -X utf8 check.py --cross` | 检查 ARM64e 对象、EFI 诊断程序及其架构。它们无法证明 XNU 整体链接成功 |
| H3 | 对照锁定的 UniXNU 工具链核查编译器、ld64、mig、iig、开发文件和目标依赖。固件与内核分别记录 | 提交可复现的首个失败案例或已验证的链接结果、符号与架构。缺少有权使用的输入时仅记录缺口 |

`--full` 包含本地原厂数据核验，与完整内核构建是两回事。当前不需要获取 OTA。不得公开原始构建目录。按 [交接格式](../STATUS.md)记录结论。
