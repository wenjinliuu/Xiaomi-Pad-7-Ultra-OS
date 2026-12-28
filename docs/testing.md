# 运行与测试设计

以下是目标方案，尚未创建工作流、安装应用或接入设备。优先减少对常开 Windows 电脑的依赖。

## 云端分工与成本

| 环境 | 用途 | 约束 |
| --- | --- | --- |
| 手机 + T3 Code | 选择远程工作区、发起任务、查看交接 | 切换 Codex / Antigravity 时明确 `track/*` 轨道、短分支和任务编号 |
| 私有 Linux VPS | 源码分析、隔离构建、日志整理 | 不把常驻个人服务器挂到公开仓库当自托管 Runner，不执行未经审查的外部 PR；及时清理已归档仓外目录 |
| GitHub 托管 Linux | 复现合成测试，输出短摘要 | 本地稳定后再增加手动触发，后续按相关路径触发 |
| GitHub 托管 macOS | 验证 Linux 无法满足的工具链依赖 | 有明确输入需求再手动启动，先测工具版本与磁盘。不要复用带签名凭据的 iOS 发布流程 |
| 备用 Windows 主机 | 解锁、完整分区备份、底层救砖与早期 USB 诊断 | 仅用于真机高风险维护与早期引导观察，日常开发迭代不依赖其常开 |
| 平板本机 | 真实硬件测试 | 云端与主机模拟结果不能代替 USB 或真实设备证据 |

按 2026-12-29 查阅的 [GitHub 计费](https://docs.github.com/en/billing/concepts/product-billing/github-actions)、[限制](https://docs.github.com/en/actions/reference/limits)及[使用条款](https://docs.github.com/en/site-policy/github-terms/github-terms-for-additional-products-and-features)，公开仓库的标准托管运行器计算免费，大型运行器另计。单个托管任务上限 6 小时，存储、缓存、并发另有规则。启用前复核账户预算和超额停止选项。

建议初期仅手动运行、只读仓库权限、第三方 Action 固定提交、设置超时及取消过时任务。只上传脱敏测试摘要。禁止将 Actions 用作远程桌面或无关项目算力。参见 [GitHub 安全使用指南](https://docs.github.com/en/actions/reference/security/secure-use)。

## 日常脱离 Windows 与真机观测

日常开发、代码分析、隔离构建与结果归档尽量在远程 Linux VPS 和手机/T3 Code 上完成，不要求常开 Windows 电脑；**同时明确保留现有 Windows 主机用于解锁、完整分区备份、底层救砖与早期 USB 诊断**，不强求所有底层恢复工具都在 Linux 上替代。

1. 主机阶段完全不连接设备。进入真机准备前先完成下方 D0 准入清单，序列号与原始转储不出私有环境。
2. Android 运行时，计划由本机工具采集可读指标、展示测试版本、保存本地队列。仅向经过身份验证的私有服务回传脱敏摘要，离线时保留，恢复联网后去重重试。
3. 早期引导时 Android 服务已停止。先研究能否通过支持的日志出口保存 UEFI、DarwinBoot、XNU 三段进度。先做模拟回放，再验证重启后记录是否真的保留。[ramoops](https://docs.kernel.org/admin-guide/ramoops.html) 仅为 Linux 设计参考，不假设 XNU 已支持或预留内存可用。
4. 若能安全回到 Android，再读取上次记录。若桌面和网络已就绪，由目标系统独立采集。自动化范围限于收集、分析与生成候选版本。每次涉及改写启动环境的真机操作另行确认。
5. 如无日志、屏幕或网络，标记“无法观察”，停止重复启动。外部 Windows USB 主机用于早期观察与恢复；[Android 平台工具](https://developer.android.com/tools/releases/platform-tools)支持跨平台辅助诊断，厂商专用底层刷机与救砖流程统一在备用 Windows 主机核对执行。

### D0 真机准入清单

在解除 `example = true` 或执行任何真机写入前，须在 `track/device` 逐项确认以下 4 项条件：

1. **脱敏设备基线**：核实并记录本机实际内存容量（12 / 16 GiB）、HyperOS 构建号、原厂内核版本与 Bootloader 状态；序列号、IMEI 与标识信息不出私有环境。
2. **真机 DTB 与真实内存图**：在私有仓外保存原厂关键分区备份并提取真机 DTB / 内存布局，用 H0 动态内存解析逻辑核验连续可用上界，禁止直接把合成用例地址写进真机配置。
3. **早期物理日志出口**：明确 UEFI → DarwinBoot → XNU 阶段采用哪条可观测通道（帧缓冲 early console、USB 串口或经重启实测保留的内存区），确保不会陷入“黑屏无证据”。
4. **恢复路径与授权**：在备用 Windows 主机确认原厂救砖/回退路径可用，并由设备所有者单独确认当次测试范围与边界。

最小记录包含实验编号、代码提交、构建摘要、输入类别、启动阶段、最后成功点、错误码、时间、是否恢复。没有日志时不猜测故障原因。先用虚构事件测试丢包、重复上报和断网恢复。禁止默认采集屏幕内容、账号、定位、网络名称和密钥。

## 公开与许可

- 公开范围为有权发布的源码、测试与脱敏文档。新增第三方内容前核对许可、保留来源与声明。引用上游 MIT 不会自动为本仓库或其他组件授权。
- [Apple macOS 27 许可协议](https://www.apple.com/legal/sla/docs/macOS27.pdf)限制在非 Apple 品牌电脑安装、运行及帮助他人运行相关软件。开源内核与专有系统适用不同许可。公开或私有托管均不产生额外授权。涉及专有输入或实际部署前确认适用许可，未确认时限于有权开展的开源研究与合成测试。
- 不分发专有系统、SDK、固件、分区转储、含受限组件的镜像和个人凭据。原始日志、构建缓存和备份放在仓库之外。检查 Git 暂存区、Actions 输出及附件，不能只依赖 .gitignore。参考 [GitHub 版权处理政策](https://docs.github.com/en/site-policy/content-removal-policies/dmca-takedown-policy)。
