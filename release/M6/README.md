# 雷神 X3（SR3101FA / EN7523）OpenWrt — M6 #5 预编译镜像

> 版本 **M6 #5**（Round-3 复验全量整改终版；2027-01-02 刷入验证；`postcheck` 41/41；five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`）。上一版 = M6 #4（历史参数见 `CHANGELOG`/`pack.log`）、M5（`release/M5/`）。
>
> - `KernelB.pad`：5,242,880 B（= `KernelB.bin` 原样 + 尾部 `0xFF` 填充到 5 MiB 分区大小；`KernelB.bin` 已含 256 B `HDR2` 头与 FIT，不额外含 flag 块），sha256 `0db99339703f70a2bc39d2330e57dc8786631c3c0d4ae751852868298c7a5e51`
> - `RootfsB.pad`：29,360,128 B（= `RootfsB.bin` 原样 + 尾部 `0xFF` 填充到 28 MiB 分区大小；`RootfsB.bin` 已含 204 B FIT 头），sha256 `b8449de3fc65170e142fff9f941768730d1034bc0e5aa133c78981eaced9d234`
> - `flag-A.bin` / `flag-B.bin`：512 B 槽位标志（A=`00..00 842a3990`，B=`0101..00 de01aa3f`）
> - B 槽打包模板：`KernelB` 源自原厂 mtd7、`RootfsB` 源自原厂 mtd10（模板不随目录分发）
> - 校验：`sha256sum -c SHA256SUMS.txt`（公开仓无 pad，仅供哈希核对，不要在公开仓 `sha256sum -c` 报错时强行 flash）；five `0x454950,0x6d5c,0x44d87f,0xcc,0x5d5742`；A 槽完全不改动。
> - 刷机/回退流程见公开仓 `docs/reports/flash_plan.md`、`docs/BACKUP.md`（私有归档 `../../docs/reports/flash_plan.md`、`../../docs/reports/BACKUP.md`）。
