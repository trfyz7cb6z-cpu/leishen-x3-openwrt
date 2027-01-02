# MaoFan 第三方包哈希记录

本目录只有 `SHA256SUMS.txt`（上游 MaoFan 第三方 ipk / STUN 工具的 sha256 清单），**有意不随本目录分发 ipk/stun 二进制**（第三方包请自行从上游获取）。因此在本目录直接执行 `sha256sum -c SHA256SUMS.txt` 会因缺少二进制文件报 `No such file`——这是预期行为，不是清单损坏；放入对应上游文件后校验即通过。
