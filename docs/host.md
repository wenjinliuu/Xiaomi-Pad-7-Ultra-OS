# Linux 主机实验

目标是在远程 Linux 上复现 Ultra 上游的 Windows 基线。[H0](runs/2026-12-29-H0.md)、[H1](runs/2026-12-29-H1.md) 和 [H2](runs/2026-12-29-H2.md) 已在 Ubuntu x86_64 通过，H3 尚未执行。无需连接平板。原始输出保存在仓库外，执行前确认磁盘、内存、网络与依赖，不在共享主机上直接安装系统软件。

## H0–H2 共用准备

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

## H1、H2 源码准备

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

## H3 · 后续独立任务

按[上游复现文档](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/docs/reproduce.md)逐步执行。不要让 H0 一次拉取所有依赖。

| 阶段 | 动作 | 证据 |
| --- | --- | --- |
| H3 | 对照锁定的 UniXNU 工具链核查编译器、ld64、mig、iig、开发文件和目标依赖。固件与内核分别记录 | 提交可复现的首个失败案例或已验证的链接结果、符号与架构。缺少有权使用的输入时仅记录缺口 |

`--full` 包含本地原厂数据核验，与完整内核构建是两回事。当前不需要获取 OTA。不得公开原始构建目录。按 [交接格式](../STATUS.md)记录结论。
