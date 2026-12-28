# Xiaomi-Pad-7-Ultra-OS

小米 Pad 7 Ultra（玄戒 O1，代号 `jinghu`）的个人系统适配研究。主线是 macOS 启动与驱动，副线是 Ubuntu / Linux。仅研究这一款平板。

**2026-12-29 · M0 主机基线封板，建立三层分支治理（[仓库规划与分支规范](docs/workflow.md)）**　[H0 内存实验](docs/runs/2026-12-29-H0.md)、[H1 主机检查](docs/runs/2026-12-29-H1.md)、[H2 局部交叉编译](docs/runs/2026-12-29-H2.md)、[H3 通用 UEFI 包](docs/runs/2026-12-29-H3.md)与 [H3 XNU 工具链](docs/runs/2026-12-29-H3-2.md)已完成并归档。Linux 主机已建成补丁版 Clang 24、`ld64-956.6`、`mig`、`iig` 等 XNU 专用工具链并跑通 `xnu-12377.121.6` 的 `make installhdrs`，定位到 `arm64e` 下 4 参数 `__ptrauth` 阻塞。后续按 `track/kernel`、`track/firmware` 分轨推进。示例板保护仍开启，XNU 与 jinghu 完整固件均未链接。未做真机测试，没有可刷镜像。

| 想了解什么 | 从哪里开始 |
| --- | --- |
| 今天接着做什么，如何验收 | [当前任务与交接](STATUS.md) |
| 在 T3 Code 中交给 Codex 或 Antigravity | [协作约定](AGENTS.md) |
| 长期目录布局与三层分支规范 | [仓库规划与分支规范](docs/workflow.md) |
| 能复用什么，哪些问题还没解决 | [上游证据与路线图](docs/research.md) |
| 如何在 Linux 上复现主机实验 | [主机实验步骤](docs/host.md) |
| GitHub Actions、费用、日志和真机恢复 | [运行与测试设计](docs/testing.md) |

## 研究目标

1. 先在 Linux 主机复现已有实验，找出完整构建 XNU 和固件的实际阻塞点。首个真机目标是重复获得内核入口日志。
2. 再验证持续显示、输入、存储和桌面，逐步测试 Mali 图形加速、网络、音频、温控与休眠。
3. 最终用真实任务评估浏览器、终端、AI 桌面工具及开发环境的可用性。Ubuntu 容器与原生 Linux 单独记录。

尽量通过手机、远程开发环境和平板完成日常工作。保留外部电脑用于早期诊断和故障恢复。项目不承诺支持其他机型或提供安装服务。

## 公开范围

仅提交有权公开的原创工作、合规引用和脱敏结果。上游各自保留其许可。本项目与小米、Apple 及所列上游项目无隶属关系。请先阅读[许可与安全边界](docs/testing.md#公开与许可)。
