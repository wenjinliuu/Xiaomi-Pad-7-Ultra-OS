# Linux 主机实验

目标是在远程 Linux 上复现 Ultra 上游的 Windows 基线。下面是拟执行的命令，尚未由本项目跑通。无需连接平板。原始输出保存在仓库外，执行前确认磁盘、内存、网络与依赖，不在共享主机上直接安装系统软件。

## H0 · 动态内存实验

基线为 [UniXNU-jinghu 固定提交](https://github.com/yanghoalin/UniXNU-jinghu/tree/8fd49e15ecb4f781c9b8ce299a19310d1e54d314)。需要 Git、Python 3.11+、GCC 和 dtc（设备树编译器）。下载依赖与本机执行分开记录。先在无密钥的隔离环境审阅上游脚本。

```bash
set -eu
umask 077
git --version
python3 --version
gcc --version
dtc --version
lab=$(mktemp -d "$HOME/jinghu-h0.XXXXXXXX")
cd "$lab"
git clone --no-checkout https://github.com/yanghoalin/UniXNU-jinghu.git upstream
cd upstream
rev=8fd49e15ecb4f781c9b8ce299a19310d1e54d314
git checkout --detach "$rev"
test "$(git rev-parse HEAD)" = "$rev"
# 审阅 tools/sources.py、tools/ram.py 及其依赖后继续
python3 -X utf8 tools/sources.py --ram-only
python3 -X utf8 -m tools.ram > ../ram.json
python3 - <<'PY'
import json
from pathlib import Path
result = json.loads(Path("../ram.json").read_text())
cases = result["synthetic"]
checks = [
    len(cases) == 10,
    result["live_map_verified"] is False,
    cases["12-gib"]["total_gib"] == cases["cuts-test-window"]["total_gib"] == 12,
    int(cases["12-gib"]["end_exclusive"], 16) == 0x2FFFFE000,
    int(cases["cuts-test-window"]["end_exclusive"], 16) == 0x1E8000000,
    cases["oversized-bank"]["rejected"] is True,
]
if not all(checks):
    raise SystemExit(f"Unexpected synthetic results: {checks}")
print("H0 synthetic checks passed. Live map unverified.")
PY
```

[测试源码](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/tools/ram.py)给出的两组 12 GiB 输入有不同的保留区。第二组可用上界降低，说明只看总容量可能选错内核内存区域。即使全部通过，也不知道用户设备的真实内存布局。不要把上述地址写进真机配置。

若拉取失败，先区分权限、网络与固定版本缺失。若编译失败，保存首条有效报错和编译命令。Windows 路径、可执行文件名或工具差异仅作为待验证假设。保留原样基线，在独立分支尝试最小改动，使用相同输入复测。

## H1–H3 · 后续独立任务

按[上游复现文档](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/docs/reproduce.md)逐步执行。不要让 H0 一次拉取所有依赖。

| 阶段 | 动作 | 证据 |
| --- | --- | --- |
| H1 | 在上游目录运行 `python3 -X utf8 tools/sources.py`，再运行 `python3 -X utf8 check.py` | 核对退出码和本次 `build/results.json` 中的 passed 状态。每次运行会覆盖结果，先在私有位置留存 |
| H2 | 核实 Zig 0.14.1 的 Linux 路径后执行 `python3 -X utf8 check.py --cross` | 检查 ARM64e 对象、EFI 诊断程序及其架构。它们无法证明 XNU 整体链接成功 |
| H3 | 对照锁定的 UniXNU 工具链核查编译器、ld64、mig、iig、开发文件和目标依赖。固件与内核分别记录 | 提交可复现的首个失败案例或已验证的链接结果、符号与架构。缺少有权使用的输入时仅记录缺口 |

`--full` 包含本地原厂数据核验，与完整内核构建是两回事。当前不需要获取 OTA。不得公开原始构建目录。按 [交接格式](../STATUS.md)记录结论。
