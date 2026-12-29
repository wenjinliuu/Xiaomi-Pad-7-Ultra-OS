# `UniXNU` 构建驱动最小上游补丁（`patches/unixnu/`）

本目录维护针对固定 `UniXNU` 上游提交的最小离线适配补丁，严禁静默更换上游版本或在未过 D0 准入清单前解除 `example = true` 保护。

| 补丁 | 目标上游与固定提交 | 根因与用途 | 验证命令 | 退场条件 |
| --- | --- | --- | --- | --- |
| [`0001-bootimg-xring-o1-linux-arm64-header.patch`](0001-bootimg-xring-o1-linux-arm64-header.patch) | `UniXNU/UniXNU` `ef97191f9624513d043f72de91f778d8e3f4f3d3` | `scripts/unixnu/bootimg.py:40-41` 原先仅接受 Qualcomm/Mu-Silicium 约定（`text_offset == FD_BASE` 且 `image_size == len(shim) + FD_SIZE`），拒绝 XRING O1 ABL 所需的标准 Linux ARM64 Image 头（`text_offset == 0` 且 `image_size == FD_SIZE + 0x10000 >= len(shim) + FD_SIZE`）。补丁在保留既有 Qualcomm 校验及损坏头/短头拒绝逻辑的前提下放行标准 Linux ARM64 `text_offset=0` 布局，避免为了迎合脚本而破坏 XRING O1 `BootShim.S` | `H3_BASE=~/jinghu-h3.zI19NN0C FW_LAB=~/jinghu-fw.<id> bash tools/firmware/run.sh fw3` | 上游 `UniXNU` 的 `bootimg.compile_shim()` 原生支持 `text_offset == 0` 标准 ARM64 Linux Image 头部后移除 |
