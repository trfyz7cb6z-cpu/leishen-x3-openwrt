# scripts/ — 构建脚本样例（已脱敏）

这些是当时构建用的脚本/配置样例，路径中的内部工作区被替换为 `<workspace>`（= 导出前的工作目录原始布局，见 `docs/INDEX.md`）。参考即可，按你的环境改写：

- `env.sh.example`：主机工具 sysroot（dtc/swig/gawk/bison/flex/... 解包到本地）的 PATH/CPATH/LIBRARY_PATH 设置示例。**先复制为同目录 `env.sh` 并按你的实际路径修改**，下面两个样例都 `source` 这个 `env.sh`。
- `build.sh.example`：在 OpenWrt 树里 `make -j3`（先 `cp build.sh.example build.sh` 并改 `<workspace>` 路径）。
- `build-ns.sh.example`：在私有 mount namespace（`unshare -rm`，把工作区绑到不含 `@` 的 `/tmp/m3`，绕开 autoconf 对 `workspace` 路径的问题）里构建内核/包。

构建步骤与依赖说明见 `docs/reports/port_build.md`、`patches/openwrt/README.md`、`patches/kernel/README.md`。
