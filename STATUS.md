# 当前任务与交接

更新于 2026-12-29（北京时间）· **本地 `main` 已合入 M0 主机基线（`m0-host-baseline`）、M1 开源 arm64e XNU 链接（`m1-xnu-arm64e`）与 M2 固件离线编链及加固（`m2-firmware-uefi`）。** 两条线均已通过各自主机门禁。尚未预链接专有组件、验证内核与固件交接或连接平板，进入真机阶段前须通过 [D0](docs/testing.md#d0-真机准入清单)。

[M1 合并预检](docs/runs/2026-12-29-M1.md)将 `track/kernel@7f34656` 合入已有 M2 的 `main@11df7cc`。内核侧限定只加载四份 UniXNU 补丁。合并前后 `kernel-stage` 均退出 0，私有脚本目录逐文件一致，成品核验通过。本次只在本地合并和打标签。

[H3 续 3 首轮](docs/runs/2026-12-29-H3-4.md)从 `track/kernel@c62de10` 拉出 `kernel/xnu-arm64e-bootstrap`。优化版 Clang 24、`check` 与 `prep` 通过。176 补丁基线编齐链接清单的 1,086 个 arm64e 对象，ld64 首次缺 4 个符号，五份外部归档编通后另缺休眠钩子。[第二轮](docs/runs/2026-12-29-H3-4-2.md)逐项修复后，`mach.development.bcm2837.unstripped` 通过入口、架构、未定义符号和默认状态核验。复测入口 `9e6e495`，独立核验器 `9642616`。修复后无归档 bootstrap 和带归档最终链接均返回 0，成品 22,310,600 B，SHA-256 `85296cf3…`。保留只读底树 `~/jinghu-h3.zI19NN0C` 与内核独占目录 `~/jinghu-h3-tools.R33IhOty`，最终结果在其 `work/kernel-4ggk1h3m`。

[FW3 实机前固件加固与 `bootimg.py` XRING O1 离线打包记录](docs/runs/2026-12-29-FW3.md)（`track/firmware`）完成固件线离开 Linux 主机前的最后一批离线加固与打包验证：① 在 [`patches/firmware/`](patches/firmware/) 新增 `0004`（引入 `PcdO1DisableWindowsBootHooks`，`-D UNIXNU_ENABLE=1` 时编译期裁除 `O1AcpiDxe` 的 `O1InstallEbsHook()` Windows 内存扫描钩子与 `O1OnReadyToBoot()` XHCI/ACPI 路径，保留 `O1ClearPanAndSpan()` 与 `O1UfsDxe`/`O1GopDxe` 退出清理，`O1AcpiDxe.efi` 从 37,376 B 缩减至 11,264 B）；② 核实 `jinghu.fdf` 的 `FVMAIN` 使用 `NumBlocks=0` 自动伸缩且 `Sec.c` 解压至 128 MiB `DXE Heap`（`FVMAIN_COMPACT` 仅占 `11%`），无需硬改上限；③ 在 [`patches/unixnu/`](patches/unixnu/) 新增 `0001` 放行 `bootimg.compile_shim()` 对 XRING O1 标准 Linux ARM64 头部（`text_offset=0`）的校验，跑通上游全部 13 项 `test_boot_template.py` 单测、4 组接受/拒绝矩阵，并以本轮编出的 4 MiB `SILICIUM_UEFI.fd`（`fd210e86...`）与合成空 FDT 跑通 `v0`/`v4` `bootimg.build()` + `bootimg.verify()` 离线回环。在 `~/jinghu-fw.3z9MTlzp` 执行 [`tools/firmware/run.sh`](tools/firmware/run.sh) `preflight` 与两轮冷启动断网 `fw3`（`JOBS=2`，`PYTHONHASHSEED=0`）全部以 `rc=0` 通过且两轮产物逐字节同哈希（保持 `example = true` 保护）。固件线主机离线侧已准备就绪，已合入 `main` 并打 `m2-firmware-uefi` 标签同步远端，进入真机阶段仍需通过 D0。

[FW2 板级 UEFI + UniXNUPkg + DarwinBootPkg 集成与整卷可复现编链记录](docs/runs/2026-12-29-FW2.md)（`track/firmware`）在保留 `example = true` 保护且不借用其他机型真机内存参数的前提下，在 [`patches/firmware/`](patches/firmware/) 新增 `0002`（`Mu-Silicium` `Sec` 保存入口 `x0` 并发布 `gSiliciumEntryArgHobGuid`）与 `0003`（`jinghuPkg` 通过 `-D UNIXNU_ENABLE=1` 条件接入 `UniXNU` / `UniXNUDxe` / `UniXNURamDiskDxe` / `UniXNULib` 与 `DarwinBoot` 并切换 `PlatformBootManagerLibNull` 解耦 `O1MultiBootMenuLib`），同时定位并消除 FW1 整卷哈希差异根因（未固定 `PYTHONHASHSEED` 导致 `PcdDxe.efi` 的 `RSDS` PDB GUID 漂移 8 字节）。在独立目录 `~/jinghu-fw.3z9MTlzp` 执行 [`tools/firmware/run.sh`](tools/firmware/run.sh) `preflight` 回归及两轮独立冷启动断网 `fw2` 构建（`JOBS=2`，`PYTHONHASHSEED=0`）全部以退出码 `0` 通过，产出 4 MiB `SILICIUM_UEFI.fd`（`847b6cec...`）、`FVMAIN.Fv`、`BootShim` 验证样例（4096 B，标准 Linux ARM64 头部 `text_offset=0`）及 15 份核心 ARM64 PE32+ `.efi`（含 `Sec`、`UniXNU`、`UniXNUDxe`、`UniXNURamDiskDxe`、`DarwinBoot` 与全部 7 份 `O1Pkg` 模块），**两轮冷构建 `diff` 为空、逐字节完全一致**。另确认 `O1AcpiDxe` 的 `O1InstallEbsHook()` Windows 内存扫描钩子与 `bootimg.py` 的 `text_offset` 校验需在 FW3 / M3 前处理；离线编链已达 M2 口径，暂留 `track/firmware` 待审阅确认后再决定是否合入 `main` 与打 `m2-firmware-uefi`。

[FW1 固件底树与首个阻塞记录](docs/runs/2026-12-29-FW1.md)（`track/firmware`）锁定了与 `UniXNU`/`UniXNU-jinghu` 既有 `mu_basecore`（`cfb93724`）精确对齐的 `Project-Silicium/Mu-Silicium` 提交 `2bd31664`（含 `mu_plus` `b8d46c71`、`mu_oem_sample` `b70b4b7b` 与 5 个 `mu_basecore` 子模块，稀疏拉取 379 MB 置于独立目录 `~/jinghu-fw.3z9MTlzp`）。断网沙箱实测确认：叠加 `Mu-XringO1`（`d2056215`）后 `cli.need_uefi` 与 `preflight_toolchain` 通过（保留 `example = true` 保护），`Resources/MuPatches/` 5 份补丁全部通过 `git apply --check`，并梳理出 `jinghu` 缺失的 `[firmware]`、`Resources/Configs/jinghu.toml`、`Sec` FDT HOB、`BootShim.S` 头部校验冲突与 BDS 交接 4 类缺口。未修补源码在 `CLANGPDB`（`-j2`）下命中首个真实编译阻塞：`O1AcpiDxe.c:2301-2306` 调用 `RegisterNonDiscoverableMmioDevice()` 时传入 `mu_basecore 65ac5db1` 新增的首参 `UniqueId`，与锁定的 `cfb93724` 签名冲突（退出 1）。在 [`patches/firmware/`](patches/firmware/) 维护 1 行兼容补丁并在 [`tools/firmware/`](tools/firmware/) 跑通两轮冷启动断网复测后，原版 `jinghu.dsc` 编出 4 MiB `SILICIUM_UEFI.fd` 且 10 份核心 ARM64 PE32+ `.efi` 两轮逐字节同哈希；但该卷尚**不含** `UniXNUPkg` 与 `DarwinBootPkg`，未跨过 M2 门禁，暂不合入 `main`。

[H3 续 2 实验记录](docs/runs/2026-12-29-H3-3.md)记录了 [`patches/llvm/llvm-ptrauth-authenticates-null-values.patch`](patches/llvm/llvm-ptrauth-authenticates-null-values.patch) 的落地与实测：补丁同时接通 Clang 24 前端（`Attr.td` / `ParseDecl` / `SemaType` / `TypePrinter`）与关键后端 CodeGen（`CGPointerAuth::emitPointerAuthResign` 与 `CGExprConstant::tryEmitAbsolute`，消除空指针 PAC 绕过与常量折叠为裸 `0` 的隐患），并补充沙箱 `/bin/csh`（`tcsh`）映射。两轮 `run.sh check`（含 6 函数汇编校验与 3 组负例）与 `run.sh prep` 均通过：`arm64e` `build-firehose.sh` 产出 35,448 字节 `arm64e` `libfirehose_kernel.a`；在打完 176 补丁的 `xnu-12377.121.6` 上连续编出 55+ 个 `CPU_SUBTYPE_ARM64E` 内核对象及 6 个精准核心目标（`kern_credential.o` 检出 27 处 `0x8b90` 无条件 `autda`、`startup.o`、`arm_init.o`、`start.o`、`pcb.o`、`KernelConfigTables.cpo`），期间零编译错误。该轮只验证了代表目标。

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
| H3 | 分开检查 XNU 与固件构建依赖，定位第一个实际失败目标。只有验证最终链接产物后才标记已链接 | [内核 M1 已链接并核验](docs/runs/2026-12-29-H3-4-2.md)（[工具链](docs/runs/2026-12-29-H3-2.md) · [首轮](docs/runs/2026-12-29-H3.md)） |
| FW1 | 固件线（`track/firmware`）：锁定 `Mu-Silicium` 底树与 `SiliciumPkg`，梳理 `jinghu` `[firmware]` 缺口，断网定位首个固件编译阻塞 | [底树已锁定（`2bd31664`），`O1AcpiDxe` 阻塞已定位并以 1 行补丁验证原版 FD 离线编链；尚未集成 `UniXNUPkg`/`DarwinBootPkg`](docs/runs/2026-12-29-FW1.md) |
| FW2 | 固件线（`track/firmware`）：在 `jinghu` 板级 DSC/FDF 集成 `UniXNUPkg` + `DarwinBootPkg`，补齐 `Sec` `gSiliciumEntryArgHobGuid` 与整卷可复现编链 | [通过，两轮冷启动断网编出逐字节一致 4 MiB `SILICIUM_UEFI.fd` 与 15 份核心 `.efi`（含 `UniXNU`/`DarwinBoot`），已随 FW3 合入 `main`（`m2-firmware-uefi`）](docs/runs/2026-12-29-FW2.md) |
| FW3 | 固件线（`track/firmware`）：屏蔽 `O1AcpiDxe` Windows EBS/ReadyToBoot 钩子、核查 `FVMAIN` 伸缩与适配 `bootimg.py` XRING O1 ARM64 头部离线打包 | [通过，固件线主机离线阶段全部就绪（双轮冷构建 FD/15 份 `.efi`/合成 `v0`+`v4` `boot.img` 逐字节一致），已合入 `main` 并打 `m2-firmware-uefi` 标签](docs/runs/2026-12-29-FW3.md) |
| D0 | 核对 [D0 准入清单](docs/testing.md#d0-真机准入清单)（本机参数、真机 DTB/内存图、早期日志出口、Windows 备用机恢复路径）并确认授权 | [续 7](docs/runs/2026-12-29-D0-8.md) O1 命令模式四次失败后，新写入可获一次恢复机会。离线通过，真机显示和 XNU 入口未验证，D0 仍阻塞 |
| L0 | 调研 Ubuntu 容器、原生 Linux 的机型与内核要求 | 次要远期副线，暂不改机 |

## 下一次会话可直接复制

> 阅读 AGENTS.md、STATUS.md、docs/workflow.md、docs/host.md、docs/testing.md 和 M1、FW3 实验记录。先核对当前工作树、分支及里程碑标签。遵守三层分支与并行隔离规范。
> - **当前主线 D0**。[续 5](docs/runs/2026-12-29-D0-6.md) 禁用可能覆盖 Android pmsg 的 RAM 日志。[续 7](docs/runs/2026-12-29-D0-8.md) 从 `track/device@b9a10d0` 开出 `device/d0-gop-recovery`，被测 `e2ae956`。用 `bash tools/device/gop.sh` 只读复用 `~/jinghu-h3.zI19NN0C`、`~/jinghu-fw.3z9MTlzp/repos/mu_basecore`。设备轨道 FW2、FW3 已集成恢复逻辑，阶段标记和完成判断仍只在主机模拟。原 M2 不含这两项修复。下一轮从最新 `track/device` 开短分支，离线验证最终内存图之前的完成查询和超时处置，另查 XNU 独立入口证据。Windows 暂不可用，保持设备现状。
> - **内核线下一棒**：先按 [H3 续 3](docs/host.md#h3-续-3--断网构建-jinghu-的-arm64e-xnu) 用 `verify_kernel.py` 核验仓外成品。若继续做主机实验，从 `track/kernel` 开短分支，核对原生内核与预链接所需输入及 ABI 边界。当前无专有输入，不下载 IPSW 或组装设备镜像。
> - **固件线**（`m2-firmware-uefi` 已封板合入 `main` 并同步远端，复用只读 `~/jinghu-h3.zI19NN0C` 与独立固件目录 `~/jinghu-fw.3z9MTlzp`，随时可用 `tools/firmware/run.sh preflight` / `fw3` 离线复测）：主机离线侧已准备就绪；真机配置 `board/jinghu/` 与 `Resources/Configs/jinghu.toml` 留待在 `track/device` 通过 D0 真机准入清单后再填写。
> 保持 `example = true` 保护，每次只改单个变量，记录命令、退出码、首个失败目标与最小复现。更新 `docs/runs/` 与 `STATUS.md`。未经明确要求不合入 `main` 或打标签。不运行 `--full`，不连接平板，不启用 Actions，不改其他服务，未经要求不推送。

## 交接记录格式

每次在 `docs/runs/YYYY-MM-DD-H0.md` 这样的新文件中记录，重试可加序号。只写脱敏摘要。

- 任务、日期、分支、被测代码提交、上游 SHA、主机架构和工具版本
- 输入来源（合成 / 授权的本地输入 / 真机）、命令、退出码、预期与实测
- 最后成功步骤、首个失败目标和最短错误片段、已排除原因
- 修改文件、复测结果、未验证项、下一条可执行动作

回写本页时链接记录，注明通过、部分通过、失败或阻塞。未运行不能写成失败。切换代理前说明尚未提交的改动，避免两个会话重复工作。
