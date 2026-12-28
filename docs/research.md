# 研究依据与路线图

2026-12-29 整理。下表区分上游报告和本项目的 Linux 主机复现结果。设备范围固定为小米 Pad 7 Ultra / O80 / jinghu / 玄戒 O1。个人设备的容量、HyperOS 构建、内核、引导锁和恢复条件均未核实。

## 证据与复用范围

| 来源 | 可借鉴的内容 | 仍需验证 |
| --- | --- | --- |
| [Ultra 移植评估](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/docs/inspection.md) · [路线图](https://github.com/yanghoalin/UniXNU-jinghu/blob/8fd49e15ecb4f781c9b8ce299a19310d1e54d314/ROADMAP.md) | [H1 已独立复现](runs/2026-12-29-H1.md) 5 个组件预检、176 个补丁顺序应用、18 个公共层主机程序及汇顶解析测试 | 尚无完整 XNU 链接、系统卷或首条真机日志。上游以 12 GB 样机资料为基线 |
| [UniXNU](https://github.com/UniXNU/UniXNU) · [O1 公共层](https://github.com/liang1228/UniXNU-xring-o1-common) | 构建框架、DarwinBoot、内核补丁、SoC 公共代码 | 固定依赖版本，检查各组件许可和实际平台依赖 |
| [Mu-XringO1](https://github.com/ayyy7128/Mu-XringO1) | 项目报告 Ultra 的 UEFI、12/16 GiB 动态内存和启动菜单实机验证 | 需要核验传给 DarwinBoot 的配置、内存盘记录、卷和实际设备树 |
| [7S Pro / violin](https://github.com/liang1228/UniXNU-violin) | 同 SoC 的 iPadOS、十核及 Mali Metal 研究。Ultra 上游比对的 GPU 固件摘要相同 | macOS 桌面仍待验证。LCD 和联咏触控不能照搬到 Ultra OLED 和汇顶触控 |
| [OPPO Pad Mini](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release) · [一加 2 Pro](https://github.com/yzddmr6/onepluspad-2pro-macos) | 参考触控界面、更新诊断、API 测试及故障报告设计 | 骁龙 Adreno 驱动不适用于 Mali。跑分、应用结果、功耗均不外推 |
| [小米内核源码](https://github.com/MiCode/Xiaomi_Kernel_OpenSource/tree/dijun-v-oss) | 对照设备树与厂商实现 | 先确认分支与目标固件版本的差异 |

## macOS 主线（唯一主攻方向）

1. **主机构建（M0–M2）**　先完成 [H0–H3](host.md)，分别打通两条独立构建线：内核线完成开源 XNU `arm64e` 编译与链接（M1），固件线补齐匹配的 `Mu-Silicium` 底树与 `jinghu` 配置并完成板级 UEFI / DarwinBoot 链接（M2）。补丁能应用、目标文件能生成、完整内核能链接、真机能启动严格分开记录。
2. **启动交接（M3）**　先核过 [D0 真机准入清单](testing.md#d0-真机准入清单)，验证 UEFI 配置表、内存盘 HOB 交接记录、文件卷、真实保留内存区和物理日志出口。首个真机里程碑是多次重复取得同一版本 XNU 的入口日志。黑屏本身无法定位故障。
3. **系统拼装与基础硬件（M4–M5）**　跨过裸内核阶段，完成预链接 `kernelcache` 与只读系统卷挂接，验证单核、时钟与中断后再扩展多核。Ultra 双路 OLED DSI 命令模式需要在退出 UEFI 启动服务后接管持续刷新。先以外接键鼠和只读系统卷验证控制台与基础桌面，再单独测试汇顶触控、笔和旋转。
4. **图形、外设与可靠性（M6）**　分测 Mali GPU 提交、共享内存、Metal、WindowServer 窗口合成、截图及休眠恢复。逐步验证存储完整性、无线、音频、充电和热保护。未验证热保护前不做持续高负载测试。
5. **日用验收（远期终点）**　浏览器和终端先行。分别记录 ChatGPT 启动、登录、授权、Skydive 屏幕采集和跨应用任务。只使用测试数据。[OPPO PR 181](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release/pull/181) 的接口仿真不等于完整应用实测。Xcode 区分命令行、项目编译、模拟器和真机调试。[OPPO 的模拟器限制](https://github.com/GuangYiDing/OPPO-Pad-Mini-macOS-Release/issues/98)仅作参考。保留独立的云端 iOS 构建流程。

## 阶段门禁与关键断层

从“编出开源 XNU”到“日常运行 macOS 桌面”之间存在明确的工程断层。为避免盲目投入，主线拆分为**研究型里程碑（M0–M3）**与**系统/实用型里程碑（M4–M6）**，跨阶段前先核对前置门禁：

| 断层 / 门禁 | 需要提前核清的核心问题 | 验收判据 |
| --- | --- | --- |
| **裸内核 → 可启动系统** | 开源 XNU 不含用户态、专有 KEXT、APFS 根卷与预链接环境。必须在合规边界内明确 `kernelcache` 预链接与系统卷的私有准备流程 | 能离线验证预链接链条并在私有环境产出可交接的完整启动负载，不将任何专有内容写入仓库 |
| **点亮控制台 → 图形桌面** | 非 Apple SoC 缺乏原生 GPU 驱动；`UniXNU-violin` 同芯片进展目前侧重 iPadOS 与早期图形探索，不能直接外推为完整 macOS WindowServer 合成 | 进入 M6 前先核实上游 Mali Metal / 图形合成生态的真实可用度；若上游尚未打通桌面加速，明确以“无加速/控制台研究”或“跟随上游驱动节点”为当前上限 |
| **UEFI 画面 → 持续显示** | H1 模拟已提示退出启动服务后固件定时器取消、该路径停止提交刷新；Ultra 的双路 OLED DSI 需由内核侧独立接管刷新 | 在真机验证早期入口日志后，单独确认退出启动服务后的帧缓冲/面板续刷方案，再推进桌面层 |
| **能开机 → 可日用** | 无线、蓝牙、音频、电源管理、热保护与休眠均为跨大版本易碎的长周期驱动工程 | 每个子系统独立成卡验收，不因单一模块未通阻断前置内核/启动研究；未通过热保护前禁止长时间高负载压测 |

## Ubuntu / Linux 副线（次要远期研究）

仅作为 macOS 主线之外的独立次要研究，不抢占当前主攻排期；需要推进时在独立 `track/linux` 分支开展，避免与 macOS 实验配置互相覆盖。

- [Droidspaces-Xring-O1](https://github.com/PECABOO/Droidspaces-Xring-O1) 报告 Ultra 上的 Ubuntu ARM64 桌面与 GPU 实验，容器共享 Android 内核。先核对内核、权限和模块要求。免刷 boot 不等于无特权或无风险。
- 原生 Linux 通过独立内核运行。UEFI 菜单出现 Linux 选项只证明存在入口。分别验证根文件系统、显示、输入、网络和休眠。
- 若后续展开评测，对两种方案用相同的浏览器、SSH、代码编辑和待机场景独立记录。
