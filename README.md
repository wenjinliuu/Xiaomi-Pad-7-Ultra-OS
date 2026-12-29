# Xiaomi-Pad-7-Ultra-OS

> **状态：已封存归档（Archived · 2026-12-29）**
> 本项目已完成 Linux 主机端 M0–M2 离线研究与 D0 真机前离线准备，但因目标设备（国行独占 Xiaomi Pad 7 Ultra / `jinghu`，出厂澎湃 OS）目前缺乏官方合规的 Bootloader 解锁路径、无法进入真机启动（M3），现决定停止推进并在 GitHub 封存归档。详见[项目封存归档记录](docs/runs/2026-12-29-archive.md)。

小米 Pad 7 Ultra（玄戒 O1，代号 `jinghu`）的个人系统适配研究。主线是 macOS 启动与驱动，副线是 Ubuntu / Linux，仅面向这一款平板。全程在隔离 Linux 主机完成离线构建与验证，**从未连接平板、未解锁或刷写设备、未包含专有固件或苹果系统文件，保持 `example = true` 保护。**

## 为什么封存（原因与复盘）

1. **国行独占、无海外宽松解锁渠道**：Xiaomi Pad 7 Ultra（`jinghu`）仅发售中国大陆国行版本（`WOXCNXM`），不存在官方国际版，无法走海外社区的宽松解锁流程。
2. **国行澎湃 OS 官方 BL 解锁通道实质受阻**：截至 2026-12-29 核查，出厂即搭载澎湃 OS 的国行机型官方小米社区解锁路径（5 段成长值 + 答题审核）已收紧至名存实亡，多方 2026 年实测反馈常规申请与答题入口已下线或长期不可见；公开考题追踪库（`MlgmXyysd/Xiaomi-BootLoader-Questionnaire`）自 2025 年中起已无持续更新。
3. **无官方合规的免解锁引导方案**：上游 `Mu-XringO1` 报告玄戒 O1 机型不支持 `fastboot boot` 临时引导（上游报告，本机未实测）；各上游实机移植均以已解锁 Bootloader 为前置条件。本项目不采用非官方付费强解、漏洞提权或未经授权的绕过手段。
4. **前期调研复盘**：项目前期重点验证了上游源码、交叉工具链与离线编链可行性，默认将“能否解锁 BL”延后至进入 [D0](docs/testing.md#d0-真机准入清单) 再处理，未把**目标具体 SKU 的官方 BL 解锁可行性**设为 Phase 0 一票否决门禁。现及时止损归档，并将已完成的可复现离线工程成果完整保留供社区参考。

## 已完成并保留的阶段成果

- **M0 · 主机基线与三层分支治理（[`m0-host-baseline`](docs/runs/2026-12-29-H3-2.md)）**：完成 [H0 内存实验](docs/runs/2026-12-29-H0.md)、[H1 主机检查](docs/runs/2026-12-29-H1.md)、[H2 局部交叉编译](docs/runs/2026-12-29-H2.md)、[H3 通用 UEFI 包](docs/runs/2026-12-29-H3.md) 与 [H3 Linux 侧 XNU 专用工具链](docs/runs/2026-12-29-H3-2.md)（Clang 24、`ld64-956.6`、`mig`、`iig` 等）。
- **M1 · 开源 `arm64e` XNU 完整链接（[`m1-xnu-arm64e`](docs/runs/2026-12-29-M1.md)）**：落地 [`patches/llvm/llvm-ptrauth-authenticates-null-values.patch`](patches/llvm/llvm-ptrauth-authenticates-null-values.patch) 补齐 Clang 24 四参数 `__ptrauth` 前后端支持（[H3 续 2](docs/runs/2026-12-29-H3-3.md)），在 Linux 断网编通 176 补丁基线的 `xnu-12377.121.6` 并完成 `arm64e` 开源内核链接与独立核验（[H3 续 3 第二轮](docs/runs/2026-12-29-H3-4-2.md)，成品 `22,310,600 B`，不含苹果专有组件与预链接）。
- **M2 · `jinghu` 板级 UEFI 与 DarwinBoot 离线编链（[`m2-firmware-uefi`](docs/runs/2026-12-29-FW3.md)）**：锁定 `Mu-Silicium` + `Mu-XringO1` 底树，接入 `UniXNUPkg` + `DarwinBootPkg`，屏蔽 Windows EBS/ReadyToBoot 钩子并适配 `bootimg.py` XRING O1 ARM64 头部校验（[FW1](docs/runs/2026-12-29-FW1.md) / [FW2](docs/runs/2026-12-29-FW2.md) / [FW3](docs/runs/2026-12-29-FW3.md)）；双轮冷启动断网编出逐字节一致的 4 MiB `SILICIUM_UEFI.fd`、15 份核心 ARM64 `.efi` 与合成 `v0`/`v4` `boot.img` 回环。
- **D0 · 真机前离线准备（完整保留于 `track/device` 分支，未合入 `main`）**：保留 `D0` 至 `D0 续 7` 及封存记录（9 份记录），涵盖脱敏设备基线核查、Bank 1 FDT 保留区独立审计、候选 OTA 与 Android `pmsg` 冲突排查、早期 RAM 日志隔离补丁 `0005`、O1 命令模式 GOP 有限恢复补丁 `0006` 及全套断网主机回放验证。

## 分支与标签总览

| 引用 | 说明 |
| --- | --- |
| `main` / `archive-2026-12-29` | 归档主干：含已过离线门禁的 M0–M2 全部成果、补丁、工具脚本与归档文档 |
| `m0-host-baseline` | 里程碑标签：M0 主机基线与三层分支规范 |
| `m1-xnu-arm64e` | 里程碑标签：M1 开源 `arm64e` XNU 完整链接与核验 |
| `m2-firmware-uefi` | 里程碑标签：M2 板级 UEFI / DarwinBoot 离线编链与加固 |
| `track/kernel` | 内核线集成分支（已合入 `main`） |
| `track/firmware` | 固件线集成分支（已合入 `main`） |
| `track/device` | 设备准入线集成分支（保留 D0 至 D0 续 7 全部离线补丁与脚本，止步于 D0 解锁阻塞） |

## 仓库导航

| 想了解什么 | 从哪里开始 |
| --- | --- |
| 归档结论与终态快照 | [项目封存归档记录](docs/runs/2026-12-29-archive.md) |
| 各阶段历史状态与验收汇总 | [当前任务与交接](STATUS.md) |
| 协作边界与安全规范 | [协作约定](AGENTS.md) |
| 目录布局与三层分支规范 | [仓库规划与分支规范](docs/workflow.md) |
| 上游证据与原定路线图 | [上游证据与路线图](docs/research.md) |
| 如何在 Linux 上复现主机实验 | [主机实验步骤](docs/host.md) |
| 测试设计与 D0 真机准入清单 | [运行与测试设计](docs/testing.md) |

## 公开范围

仅提交有权公开的原创工作、合规引用和脱敏结果。上游各自保留其许可。本项目与小米、Apple 及所列上游项目无隶属关系。请先阅读[许可与安全边界](docs/testing.md#公开与许可)。
