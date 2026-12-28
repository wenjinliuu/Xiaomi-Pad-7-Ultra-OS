# 仓库规划与分支规范

本项目是围绕 Xiaomi Pad 7 Ultra（玄戒 O1 / O80 / `jinghu`）的长期系统适配研究，以 macOS 移植为主攻方向，Ubuntu / Linux 保留为独立次要副线。本页定义从“上游基线复现”演进到“自有工程维护”的目录布局、三层分支治理与里程碑节奏。

## 长期目录架构

目录按阶段按需启用，不提前创建空目录；任何目录均不得提交专有固件、镜像、原始转储或个人凭据。

| 路径 | 状态 | 职责与边界 |
| --- | --- | --- |
| `docs/` | 已启用 | 路线图、主机复现、测试设计与工作流文档；`docs/runs/` 仅追加不可篡改的脱敏实验记录 |
| `tools/` | 已启用 | 离线核验脚本、隔离工具链构建与辅助脚本；规模扩大后按链路归档为 `tools/host/`、`tools/kernel/`、`tools/firmware/` |
| `patches/<component>/` | 按需启用 | 本项目维护的最小上游补丁（如 `patches/llvm/`、`patches/unixnu/`、`patches/xnu/`）。每个补丁必须注明目标上游固定提交、根因、验证命令与上游吸收后的退场条件 |
| `board/jinghu/` | 按需启用 | 脱离上游 `example = true` 示例模板后，存放本项目维护的脱敏板级配置（`board.toml`、defconfig、ADT/DTS 覆写、固件配置）。禁止写入个人序列号或未经真机核实的内存地址 |
| `drivers/` | 远期启用 | 自研或适配的 `jinghu` 专属驱动源码（如汇顶触控、双路 OLED DSI 持续刷新等），需附明许可与独立测试入口 |
| `.github/workflows/` | 按需启用 | 手动触发或路径触发的脱敏离线复测工作流，仅在对应本地阶段稳定后引入 |

**仓库外隔离区（严禁入库）**：上游源码镜像、LLVM/XNU 构建目录、原厂 OTA/IPSW/固件、真机 DTB 与分区转储、原始构建日志均存放在仓库目录外（遵循 `.gitignore`，提交前仍须逐项检查 `git status` 与暂存区）。VPS 等远程主机的临时实验目录在阶段归档且可复现后及时清理，仅保留当前活跃链路所需缓存，避免磁盘耗尽。

## 三层分支模型

为避免多条技术链路互相干扰、半成品污染主干，统一采用 **`main` + 链路集成分支 `track/*` + 单任务短分支 `<domain>/<topic>`** 三层结构：

| 层级 | 命名 | 定位与允许操作 |
| --- | --- | --- |
| **稳定主干** | `main` | 唯一稳定基线与公开展示面。仅接纳已通过复测或阶段门禁、附 `docs/runs/` 记录并同步 `STATUS.md` 的成果。**禁止直接在 `main` 上做探索性修改或堆叠未验证补丁** |
| **链路集成分支** | `track/kernel`<br>`track/firmware`<br>`track/device`<br>`track/linux` | 按技术领域隔离的长期/阶段集成分支，承接跨多轮迭代的已验证中间进度。<br>• `track/kernel`（活跃）：macOS 主线 · XNU 工具链补丁、内核编译/链接与预链接边界<br>• `track/firmware`（活跃）：macOS 主线 · UEFI、`Mu-Silicium`、DarwinBoot 与板级固件配置<br>• `track/device`（进入 D0 后创建）：macOS 主线 · 真机准入核查、早期日志出口与真机驱动<br>• `track/linux`（按需创建）：远期副线 · Ubuntu 容器或原生 Linux 独立调研，不与 macOS 混配置 |
| **单任务短分支** | `<domain>/<topic>` | 单次实验或治理任务分支，例如 `kernel/clang-ptrauth4`、`firmware/mu-silicium-pin`、`device/d0-checklist`、`linux/l0-survey`、`chore/repo-governance`。每次只改一个核心变量 |

## 合并、标签与远端同步

1. **短分支合并**：技术短分支从对应 `track/*` 拉出，复测并写入实验记录后合回该 `track/*` 并删除短分支；纯文档、目录或流程治理短分支（`chore/*`、`docs/*`）从 `main` 拉出，核对无误后以 `git merge --no-ff` 合回 `main` 并删除。
2. **轨道合入主干**：仅当整条 `track/*` 跨过对应阶段门禁（见 [研究依据与路线图](research.md#阶段门禁与关键断层)）时，使用 `git merge --no-ff` 合入 `main` 并打轻量里程碑标签，保留清晰的阶段边界。各 `track/*` 之间不直接互合并；需要同步公共文档或基线时，统一从 `main` 向下合并。
3. **里程碑标签命名**：采用 `m<阶段>-<简短标识>`，如：
   - `m0-host-baseline`：H0–H3 隔离工具链与通用 UEFI 基线封板
   - `m1-xnu-arm64e`：开源 XNU `arm64e` 内核完成链接
   - `m2-firmware-uefi`：`jinghu` 板级 UEFI 与 DarwinBoot 完成链接
   - `m3-first-boot-log`：真机重复取得首条 XNU 入口日志
4. **失败探索处理**：实验未通过或路线放弃时，在 `docs/runs/` 记录最小复现、首个失败目标和已排除原因后清理短分支，不保留长期废弃的僵尸分支。
5. **上游锁定与远端推送**：所有上游依赖必须锁定精确提交 SHA（记录于锁文件或实验记录），禁止静默漂移。默认在本地完成验证与合入，仅在收到明确要求时向远端推送 `main`、标签或指定 `track/*`；严禁强推或改写已公开历史。

## 多代理与 Worktree 协作

- **单写约束**：同一工作树任意时刻仅允许一个代理（Codex、Antigravity 或人工）写入。
- **并行隔离**：同时推进多条链路（如并行跑 `track/kernel` 与 `track/firmware`）时，必须各自使用独立分支、独立 `git worktree` 以及独立的仓外构建/下载目录，互不共享临时缓存。
- **交接信息**：每次会话结束前在 `STATUS.md` 与对应 `docs/runs/` 明确当前轨道、分支名、提交号、仓外复用目录路径及下一条可执行动作。
