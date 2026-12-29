# 当前任务与交接

更新于 2026-12-29（北京时间）· **`main` 保持在 M0 基线（`m0-host-baseline` / `427b4a5`）；`track/kernel` 已清除 `arm64e` 4 参数 `__ptrauth` 阻塞，打通 `arm64e` `libfirehose_kernel.a` 与 XNU 四大子系统代表目标编译**。VPS `/` 剩余 22 GB，保留 `~/jinghu-h3.*` 与 `~/jinghu-h3-tools.*`。按 [仓库规划与分支规范](docs/workflow.md) 分轨沉淀，待跨过 M1（完整 `arm64e` XNU 链接）后再合入 `main`。未连接平板、未启用 CI 或部署日志服务。

[H3 续 2 实验记录](docs/runs/2026-12-29-H3-3.md)记录了 [`patches/llvm/llvm-ptrauth-authenticates-null-values.patch`](patches/llvm/llvm-ptrauth-authenticates-null-values.patch) 的落地与实测：补丁同时接通 Clang 24 前端（`Attr.td` / `ParseDecl` / `SemaType` / `TypePrinter`）与关键后端 CodeGen（`CGPointerAuth::emitPointerAuthResign` 与 `CGExprConstant::tryEmitAbsolute`，消除空指针 PAC 绕过与常量折叠为裸 `0` 的隐患），并补充沙箱 `/bin/csh`（`tcsh`）映射。两轮 `run.sh check`（含 6 函数汇编校验与 3 组负例）与 `run.sh prep` 均通过：`arm64e` `build-firehose.sh` 产出 35,448 字节 `arm64e` `libfirehose_kernel.a`；在打完 176 补丁的 `xnu-12377.121.6` 上连续编出 55+ 个 `CPU_SUBTYPE_ARM64E` 内核对象及 6 个精准核心目标（`kern_credential.o` 检出 27 处 `0x8b90` 无条件 `autda`、`startup.o`、`arm_init.o`、`start.o`、`pcb.o`、`KernelConfigTables.cpo`），期间零编译错误。尚未跑完 XNU 全树编译与最终内核链接（当前 `-O0 +assertions` Clang 编译过慢，下一步先切 `-O2` 关 assertions 再推全树与外部归档）。

[H3 工具链实验记录](docs/runs/2026-12-29-H3-2.md)和[复测步骤](docs/host.md#h3-续--xnu-专用-linux-工具链与准备链路)记录了初始隔离工具链（补丁版 Clang 24、`ld64-956.6`、`libtool`、`mig`/`migcom`、`iig`、`xnu-host-cc`、`lzfse` 与全套 shim）的构建与 `make installhdrs` 过程。

[H3 首轮实验记录](docs/runs/2026-12-29-H3.md)和[复测步骤](docs/host.md#h3--构建依赖与独立-uefi-包)记录了两个板级命令均因 `example=true` 在编译前退出，固件侧缺匹配的 `Mu-Silicium` 底树和 `jinghu` `[firmware]` 配置；通用 UniXNUPkg 三轮构建的 6 个 ARM64 EFI 文件逐一同哈希，入口与链接映射一致。尚未链接 DarwinBoot 或完整板级固件。

[H2 实验记录](docs/runs/2026-12-29-H2.md)包含四轮离线构建和独立核验，33 份产物逐一同哈希。汇顶 ARM64e 静态库已生成，独立 ARM64 EFI 诊断程序已链接。18 个上游固件对象仍有 93 个外部符号需要链接环境提供。完整固件和 XNU 均未链接。

[H1 实验记录](docs/runs/2026-12-29-H1.md)包含三次相同的离线结果及候选补丁冲突分析。28 项单元测试、18 个 SoC 主机程序、176 个选定补丁均通过。仅有设备树配置表时，模拟内存盘驱动能返回成功但没有发布内存盘。后续须单独验证交接记录和实际发布。未链接 XNU。

[H0 实验记录](docs/runs/2026-12-29-H0.md)包含固定版本、命令和逐组退出码。三次运行的 JSON 完全一致。两组同为 12 GiB 的合成输入因保留区不同，Bank 1 可用上界分别为 `0x2FFFFE000` 和 `0x1E8000000`。真机布局仍未验证。

| 编号 | 工作与验收 | 状态 |
| --- | --- | --- |
| H0 | 在隔离的 Linux 目录复现固定版本的动态内存实验。记录 10 组输入、关键反例和退出码，或最小失败案例 | [通过，8 组接受、2 组按预期拒绝](docs/runs/2026-12-29-H0.md) |
| H1 | 默认主机检查，核对依赖、主机回放和补丁序列 | [通过，已归档](docs/runs/2026-12-29-H1.md) |
| H2 | 验证局部交叉编译，列出真实产物、架构和未覆盖项 | [通过，已核验产物](docs/runs/2026-12-29-H2.md) |
| H3 | 分开检查 XNU 与固件构建依赖，定位第一个实际失败目标。只有验证最终链接产物后才标记已链接 | [4 参数 `__ptrauth` 已清除，XNU 核心 `arm64e` 对象编通](docs/runs/2026-12-29-H3-3.md)（[工具链](docs/runs/2026-12-29-H3-2.md) · [首轮](docs/runs/2026-12-29-H3.md)） |
| D0 | 核对 [D0 准入清单](docs/testing.md#d0-真机准入清单)（本机参数、真机 DTB/内存图、早期日志出口、Windows 备用机恢复路径）并确认授权 | 尚无设备授权 |
| L0 | 调研 Ubuntu 容器、原生 Linux 的机型与内核要求 | 次要远期副线，暂不改机 |

## 下一次会话可直接复制

> 阅读 AGENTS.md、STATUS.md、docs/workflow.md、docs/host.md 和 H3 实验记录（2026-12-29-H3-2.md、2026-12-29-H3-3.md）。先核对工作树、分支与 `track/kernel` HEAD，遵守三层分支规范（不污染 `main`），复用 VPS 隔离目录 `~/jinghu-h3.*` 与 `~/jinghu-h3-tools.*` 继续推进 macOS 主线 M1（`arm64e` XNU 内核链接）：
> - **内核线下一棒**（从 `track/kernel` 拉短分支，如 `kernel/xnu-arm64e-bootstrap`）：① 先评估并将 `tools/h3_toolchain/llvm.sh` 的 Clang 24 切为 `-O2 -DNDEBUG` 且 `-DLLVM_ENABLE_ASSERTIONS=OFF` 重编安装（注意先核查 VPS `/` 剩余空间，必要时清理旧 `llvm-build` 中间物）；② 在 `patches/unixnu/` 落地 `kernel.linux_env()` / `prepare-xnu.py libs` 的 `arm64e` 适配补丁；③ 在断网沙箱对打完 176 补丁的 `xnu-12377.121.6` 跑完 `XNU_BOOTSTRAP=1` 全树编译，定位首个真实编译或 `ld64` 链接阻塞，随后推进 `jinghu` 的外部内核归档（`build-corecrypto-14.py`、`ArmDTPlatform`、`ArmCpu`、`build-libpthread-kernel.py`）；验收后合回 `track/kernel` 并清理短分支。
> - **固件线**（如需并行或切换，从 `track/firmware` 拉短分支 `firmware/mu-silicium-pin`）：独立核对与 `Mu-XringO1` `d2056215` 匹配的 `Mu-Silicium` 版本、`SiliciumPkg` 及 `jinghu` `[firmware]` 配置来源。
> 保持 `example = true` 保护，每次只改单个变量，记录命令、退出码、首个失败目标与最小复现。更新 `docs/runs/` 与 `STATUS.md`。整条轨道跨过 M1 门禁前不合入 `main`。不运行 `--full`，不连接平板，不启用 Actions，不改其他服务，未经要求不推送。

## 交接记录格式

每次在 `docs/runs/YYYY-MM-DD-H0.md` 这样的新文件中记录，重试可加序号。只写脱敏摘要。

- 任务、日期、分支、被测代码提交、上游 SHA、主机架构和工具版本
- 输入来源（合成 / 授权的本地输入 / 真机）、命令、退出码、预期与实测
- 最后成功步骤、首个失败目标和最短错误片段、已排除原因
- 修改文件、复测结果、未验证项、下一条可执行动作

回写本页时链接记录，注明通过、部分通过、失败或阻塞。未运行不能写成失败。切换代理前说明尚未提交的改动，避免两个会话重复工作。
