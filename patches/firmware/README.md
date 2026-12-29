# 固件线最小上游补丁（`patches/firmware/`）

本目录维护面向固定上游提交的最小离线编译兼容补丁，严禁静默修改上游仓或混入其他机型参数。

| 补丁 | 目标上游与固定提交 | 根因 | 验证命令 | 退场条件 |
| --- | --- | --- | --- | --- |
| [`0001-o1acpidxe-cfb93724-nondiscoverable-api.patch`](0001-o1acpidxe-cfb93724-nondiscoverable-api.patch) | `ayyy7128/Mu-XringO1` `d2056215c99dee6fc2facd9a0a2dd2490889603b`（配对 `microsoft/mu_basecore` `cfb93724a06ff86ff5ba971413368a7809ee42a5`） | `mu_basecore` 于 `65ac5db1fa7906ac0a02b5e0c932c0dd652d170a`（2026-10-05，随 `Mu-Silicium` `42fe5637` 引入）为 `RegisterNonDiscoverableMmioDevice()` 新增首参 `UniqueId`；而 `UniXNU` (`ef97191f`) / `UniXNU-jinghu` (`8fd49e15`) 锁定的 `mu_basecore` 为早 3 天的 `cfb93724`（无 `UniqueId` 参数），导致未修补编译在 `O1AcpiDxe.c:2301-2306` 失败。`jinghu` 上 `PcdO1EnableUefiUsbBoot` 默认 `FALSE`，移除首参 `0,` 不改变 `jinghu` 运行语义 | `H3_BASE=~/jinghu-h3.zI19NN0C FW_LAB=~/jinghu-fw.<id> bash tools/firmware/run.sh probe` | 当 `UniXNU` 与 `UniXNU-jinghu` 将锁定的 `edk2`（`mu_basecore`）升级至 `>= 65ac5db1`（对应 `Mu-Silicium >= 42fe5637`）后移除 |
