# M6 #4（R2 整改版）内核/PPE 只读复验（Round-3）

- 复验人：audit3-kernel（独立内核/PPE 复审，全程只读）。未修改任何被审文件，未 ssh/adb 连真机，未重编内核。仅在本地临时目录下的工作目录内做了复现代码的用户态测试。
- 被审内核补丁与对应 git diff 完全一致，补丁大小 80,455 字节（4 个文件，新增 1069 行、删除 252 行）。镜像大小 14,778,880 字节。两者的精确 sha256 在文末列出，由脚本直接读取文件字节计算并自动填入。
- 真机验证证据为 x3 构建输出树 reports/raw 目录下的 M6 #4 验证日志（共 547 行，已通读，内核版本字符串为 6.18.64 #49 SMP）。
- 下文引用格式为 `airoha_ppe.c`（转发卸载引擎主实现文件）、`airoha_eth.c`（以太网主实现文件）与 `airoha_eth.h`（头文件）的精确行号，行号均经脚本按该行代码内容断言核对。

## 0. 基线事实核对（纠正 Round-2 的一处前提偏差）

Lead 关于基线的说明成立，已做实验核实：把 HEAD（提交号 90c10c1bc，未打 X3 补丁的 fork 基线）的 4 个原始文件导出，应用 M5 补丁后，与 M6 计划目录下的 4 个 M5 备份快照逐一比较，4 个文件全部字节完全相同。

由此确认 Round-2 的一处方法偏差：git diff 比较的是未打 X3 补丁的基线与当前工作区，因此差分中混有 M5 阶段的改动。64 字节表项宽度、L2B 以太类型寄存器表、调试输出文件改动等属于 M5 已有内容。据此说明两点：

1. 撤回 Round-2 NEW-6 中关于子流提交逻辑被 M6 改坏的判断。子流提交逻辑在 M5 快照里就已经是只收 L2 桥接父流并提交软件条目的写法，M5 到 #4 的差分中该函数零改动，保持 M5 逐字节属实。
2. 调试输出文件在 M5 与 #4 之间差分为零行，Round-2 涉及它的改动归因属于 M5 存量。

本轮所有 M5 原行为对照均以 HEAD 加 M5 补丁后的代码为准。M5 到 #4 的完整差分文本保存在临时工作目录 r3 子目录的主差分文件中，共 1255 行差异文本，已逐块审完。

## 1. 总体结论

- R1 的 22 项：已闭环 18 项，明确接受的设计取舍 4 项（P2-3 监控显示、P3-4 TTL stock 对齐、P4-6 观察项、P4-7 内置不卸载），未闭环 0 项（第 3 节逐项列出）。
- R2 的 2 个 P1（NEW-1、NEW-2）与 2 个核心 P2（NEW-3、NEW-4）在 7523 目标平台均已闭环。锁配对、指针生命周期与按块 owner 隔离逻辑在源码层面成立，且与真机证据相符。
- R2 NEW-1 到 NEW-12 整体：NEW-1 至 NEW-11 共 11 项已闭环；NEW-12 部分闭环。IPv4 绑定流查找已从全桶扫描缩到 4 桶并加了节流，但入口未实现单次解析复用，pending 链表的线性扫描仍在。
- 本轮列出 3 个编号项，计数为 P0=0、P1=0、P2=0、P3=2、P4=1：R3-1 为 P3（非目标平台统计字段门控变窄），R3-2 为 P3（入口查找性能残余），R3-3 为 P4（内存不足时跳过块清理）。另附 1 项不计入编号的 P4 小建议（idle 与 state 锁内同源）。
- 按任务规则因仍有列出项，不签 0 未闭环的裸 GO，而签 GO-with-fixes。其中 R3-1 只涉及非目标 SoC 且当前关闭统计配置，R3-3 只在极低概率 OOM 发生，从产品角度均不构成 7523 放行阻塞。修完这三处小改后即可给裸 GO。

## 2. R2 NEW-1 至 NEW-12 逐项复验（行号均按当前 #4）

### NEW-1（原 P1：未绑定方向返回当前 jiffies 致 flowtable 永不超时）→ 核心已闭环

实现位于流统计回调函数 `airoha_ppe.c:4754-4845`（函数名 `airoha_ppe_flow_offload_stats`）。只读逐行核对结果：

1. 先调用 `airoha_ppe.c:4063` 的辅助函数 `airoha_ppe_entry_idle_time`（调用点 `airoha_ppe.c:4800`），该辅助函数内部先执行槽状态更新 `airoha_ppe_foe_flow_entry_update`（定义于 `airoha_ppe.c:4106`）。对 7523/7552 若硬件槽为 UNBIND/INVALID 或与软件流不匹配，更新逻辑在 `airoha_ppe.c:4124-4138` 把 hash 置 0xffff、把缓存 ib1 的 state 改成 BIND，并用 hlist_del_init 加 hlist_add_head 把节点挂回 pending_flows。因此过期流不会被当成绑定流报硬件时间戳。
2. 接着在 `airoha_ppe.c:4803` 的自旋锁内快照 hash（`airoha_ppe.c:4805`）与 ib1（`airoha_ppe.c:4806`）并取出 state（`airoha_ppe.c:4807`）。若快照 hash 为 0xffff（`airoha_ppe.c:4810`），在 `airoha_ppe.c:4811` 解锁后直接返回 0，不修改 f->stats 结构体，lastused 保持零初始化值。
3. nft 下游核对（网络过滤卸载模块中 `flow_offload_work_stats`，即 net/netfilter/ 目录下流表卸载源文件的 :1030-1046）：它用全零的 stats 数组接收两方向结果，取两方向 lastused 最大值，再令 flow->timeout 为原超时值与 lastused 加 `flow_offload_get_timeout` 所得超时之和的较大者。当未绑定方向 lastused 为 0 时，lastused 加超时只是常数 3000 jiffies（默认 30 秒）这个小数值，而 flow->timeout 是此前按绝对 jiffies 写入的时间戳，远大于 3000，所以 max 保留原值不变。结论是 stats 查询既不续期也不提前杀死 flow。
4. 32 位回绕与初始负偏移核对：32 位 ARM 上 jiffies 初值约为 0xFFFF8AD0 的负偏移，flow->timeout 按 u32 绝对值存储，早期开机时远大于常数 3000，max 结果不变。在约 497 天回绕后的极短窗口内也不会产生负的 timeout delta 导致立即过期。R1 的 P1-3 下溢问题不会复发。
5. 已绑定分支（hash 非 0xffff）：`airoha_ppe.c:4822-4829` 对 idle 做上限 max_idle 与下限 0 钳位，非 BIND/FIN 状态且小于 256 时补到 256，`airoha_ppe.c:4830` 计算 lastused 无下溢。
6. 锁配对与不睡眠核对：hash 为 0xffff 的分支在 `airoha_ppe.c:4811` 解锁后返回，其余所有路径统一在 `airoha_ppe.c:4843` 解锁后返回。两个出口互斥，每条路径恰好一对 spin_lock_bh 与 spin_unlock_bh。锁内统计读取 `airoha_ppe_foe_entry_get_stats` 只访问内存或通过 `npu_stats_read` 做 memcpy_fromio（其实现位于 `airoha_eth.c:8963-8970`，纯 IO 内存拷贝不睡眠），`flow_stats_update` 只做整数运算与字段赋值，放在自旋锁内安全。
7. UAF 核对：本函数经 `airoha_ppe_setup_tc_block_cb_owner` 在持有 flow_offload_mutex 下调用（调用包装位于 `airoha_ppe.c:5055-5070`），所有释放流对象 e 的路径（流销毁与块清理）都在同一把 flow_offload_mutex 下执行，NAPI 只改链表和字段不释放 e。因此本函数使用 e 期间不会被并发释放。
8. 附带的非 7523 统计门控回归与锁外 idle 同源小瑕疵单列在第 5 节 R3-1。
9. 真机证据：验证日志 D 段记录单向 UDP 20 秒流量在 15:22:25 停止后，conntrack 剩余 timeout 从 148 稳定倒数（142、137、…、99），至 15:25:29 条目变为 GONE（约 184 秒）。184 秒的来源是 flowtable 对 ct 超时延长策略在 flow 存活期间把 ct 超时拉满、flow 过期后 ct 再按自身协议超时倒数归零的总时长；关键事实是 timeout 持续递减直至回收，证实不再无限续期，同时也没有立即过期。

### NEW-2（原 P1：owner 用 netdev 指针致跨 block 互清）→ 已闭环

只读逐行核对 Path A、Path B 以及内核 core 生命周期，结论为彻底闭环：

1. Path A 的块私有对象与回调：
   - 每块独立结构体 `airoha_eth_block_priv` 定义于 `airoha_eth.c:7934-7938`（含 dev 与 eth 两个指针），对应 release 回调 `airoha_eth_block_priv_release` 只做 kfree。
   - 回调函数 `airoha_dev_setup_tc_block_cb` 在 `airoha_eth.c:7944-7963` 中从 cb_priv 取回 priv，把 priv 指针本身作为 owner 传给 `airoha_ppe_setup_tc_block_cb_owner`，最终写入流对象 e->owner（赋值行 `airoha_ppe.c:4577`）。
   - 块注册函数 `airoha_dev_setup_tc_block`（`airoha_eth.c:7965-8021`）中：
     - cb_ident 用 f->block（查找调用 `airoha_eth.c:7980`）。nft flowtable 的 f->block 是 flowtable 结构体中的 flow_block 成员（nf_flow_table_offload.c 的块初始化设置），tc clsact 的 f->block 是 tcf_block 内的 flow_block 成员，宿主结构体不同，地址必然不同。
     - refcnt 配对核对：`flow_block_cb_alloc`（net/core/flow_offload.c:263-278）用 kzalloc 使 refcnt 初值为 0。本代码每次 BIND 各做一次 `flow_block_cb_incref`（已有分支 `airoha_eth.c:7982`，新建分支 `airoha_eth.c:8001`），每次 UNBIND 在 `airoha_eth.c:8010` 调一次 `flow_block_cb_decref`（net/core/flow_offload.c:316-319，先自减再返回）。因此 N 次绑定后 refcnt 为 N，第 N 次解绑才减到 0 进入清理分支，既不提前也不残留。
     - UNBIND 顺序（`airoha_eth.c:8011-8016`）：先通过 `flow_block_cb_priv` 取 cb_priv 作为 owner，在移除回调之前调用 `airoha_ppe_flush_owner`（`airoha_eth.c:8014`），然后才调用 `flow_block_cb_remove` 与驱动列表摘除。owner 在整个清理过程中保持有效且从不被解引用。
2. Path B 对照：使用独立的 `airoha_ppe_block_priv` 结构体，每块独立分配 priv，REPLACE 传 priv（`airoha_ppe.c:6884`），UNBIND 取回同一 priv 清理（`airoha_ppe.c:6939-6941` 区域）。Path A 与 Path B 的 priv 均为同时存活的不同 kzalloc 分配对象，地址永不相同。因此 Path A、Path B、不同 flowtable、tc 与 nft 之间的 owner 值互不相同，`airoha_ppe_flush_owner` 在 `airoha_ppe.c:4712` 只按指针相等筛选，绝不会跨 block 误删。
3. core 释放 priv 的时机（均在 flush_owner 完成之后）：
   - `flow_block_cb_remove` 的实现（include/net/flow_offload.h:657-661）只是 list_move 把回调节点移到 offload 的临时链表，既不释放 block_cb 也不调 release。
   - nft 路径：`nf_flow_table_offload_cmd` 在 ndo_setup_tc 返回之后才调用 `nf_flow_table_block_setup`（net/netfilter/nf_flow_table_offload.c:1258-1266）。`nf_flow_table_block_setup` 的 UNBIND 分支（同文件 :1195-1201）在 flow_block_lock 写锁下对临时链表中的节点调 `flow_block_cb_free`，后者（net/core/flow_offload.c:280-286）调用 release(cb_priv) 执行 kfree。此时本驱动的清理早已完成。
   - tc 路径：`tcf_block_unbind`（net/sched/cls_api.c:1685-1701）在 cb_lock 下先执行 `tcf_block_playback_offloads` 再调 `flow_block_cb_free`。播放对已清理的流发送 DESTROY 得到的 -ENOENT 被忽略（cls_api.c:1618 只在 add 方向失败回滚），并且播放发生在 `flow_block_cb_free` 释放 priv 之前。因此整个过程中 priv 存活且不会被回调并发访问。
4. 清理与释放顺序：`airoha_ppe_flush_owner` 对每个收集到的 victim 先调 `airoha_ppe_foe_flow_remove_entry`（内部移除链表成员并处理硬件 INVALID，最终在锁内 hlist_del_init 摘除），再调 rhashtable_remove_fast 从流表移除，最后调用 `airoha_ppe_free_flow` 释放内存（调用段见 `airoha_ppe.c:4725-4728`）。所有动作都在 flow_offload_mutex 下执行，与并发 replace/destroy/stats 串行；NAPI 不释放流对象。无 UAF、无二次释放、无残留 hlist 节点。
5. 真机证据评估（含对测试证据强度的客观说明）：
   - 验证日志 K 段是强证据：删除 clsact 成功（del_rc=0）后 2 秒与 5 秒，先前已停止发送的 UDP conntrack 仍带 [HW_OFFLOAD] 标志且 5201 端口硬件流计数保持 1。这直接证明 tc 块解绑没有清掉 nft flowtable 的流。
   - L 段（fw4 reload 前 tc_rule 为 1，reload 后 1 秒与 4 秒仍为 1，iperf 800 Mbps）方向一致。客观说明：tc filter 显示的条数只代表 flower 规则仍在软件控制器中，若驱动流对象 e 被误删，in_hw 字样不会自动清零，因此单靠 L 段不是硬件条目保留的充分证据。但结合上面 per-block priv 隔离的源码铁证，结论成立。若后续想补充零歧义记录，可在 reload 前后抓调试目录下 bind 文件确认对应 5T 的 BND 槽号保持不变。
   - F 段和 I 段早先出现 tc_rule=0 是测试脚本手工添加 tc 规则失败（返回 Invalid argument，rc=2）根本没建成规则所致，后续 K 段与 L 段在有效规则下复测通过，不能据此认为驱动有误清理行为。

### NEW-3（原 P2：IPv6 端口 mangle 错误回填到匹配键）→ 已闭环

- 修改位置：`airoha_ppe_flow_offload_replace` 的动作 mangle 循环内（`airoha_ppe.c:4535-4542`）。TCP 与 UDP 类型的 mangle 遇到 IPv6 地址族时（判断在 `airoha_ppe.c:4539`）直接返回 -EOPNOTSUPP（`airoha_ppe.c:4540`），已去掉原先只在 v1 生效的限制。
- 原循环之后的 IPv6 tuple 回填写入代码已经删除；现在循环后只保留 IPv4 的匹配键重设调用（`airoha_ppe.c:4563` 处的 `airoha_ppe_foe_entry_set_ipv4_tuple` 带 true 参数）。IPv6 的普通初始 tuple 构造仍在前面正常完成，不受此改动影响。
- 位置安全（对应 lead ③）：返回点位于 `airoha_ppe.c:4569` 分配流对象内存之前，也位于硬件提交与哈希表插入之前。它前面执行的 `airoha_ppe_foe_entry_prepare` 只写入栈上局部条目结构体，不修改全局表、不提交硬件。因此拒绝时不留下任何半初始化状态或内存泄漏。
- 影响范围核实：仅带 TCP/UDP 端口 mangle 动作的 IPv6 规则（NAT66 端口映射、端口改写 pedit 等）被拒回 CPU 路径，普通无端口改写的 IPv6_5T 规则不受影响。补充上游事实核实：在 net/netfilter/ 下流表卸载源文件的端口 NAT 函数中（例如 net/netfilter/nf_flow_table_offload.c:500-532 的端口 SNAT 函数及对应 DNAT 函数），只要 SNAT 或 DNAT 标志置位就总是附带生成一个端口 mangle 动作（即使端口数值未改变）。因此“只改 IPv6 地址不改端口”的 NAT66 流也会因携带端口 mangle 动作而一并被拒回 CPU。这是安全的 CPU 回退（转发结果正确，不做错误的硬件改写），而且这类纯地址 NAT66 本来就因 IP6 mangle 在驱动里被拒绝，所以实际部署行为与预期一致，无额外功能损失。

### NEW-4（原 P2：非 xPON VLAN 拒绝守卫为死代码）→ 已闭环

- 修改位置：`airoha_ppe.c:4429-4447`。在 7523、非桥接类型、且非 xPON 入向条件下，直接检查规则里的 VLAN 与 CVLAN 匹配键（`airoha_ppe.c:4431-4432`）以及 VLAN_POP/VLAN_PUSH 动作（`airoha_ppe.c:4437-4441`），同时保留对局部路径字段的检查。任意一项命中即返回 -EOPNOTSUPP（`airoha_ppe.c:4442-4445`）。这绕开了非 xPON 下路径结构体全零的问题，死代码守卫已被真正修复。
- 变量 i 复用安全性（对应 lead ③）：
  - i 声明于 `airoha_ppe.c:4172`。动作遍历宏 flow_action_for_each 定义在 include/net/flow_offload.h:363-366，其宏体第一句就是给循环变量赋 0 再遍历，不依赖进入循环前的变量值。
  - 内层动作检查位于独立的花括号块内（`airoha_ppe.c:4437-4441`），退出后外层后续的动作遍历（例如 `airoha_ppe.c:4525`）同样通过宏自赋初值。中间没有任何代码使用旧的 i 值。因此复用同一个 i 完全安全。
- 返回位置：检查位于 `airoha_ppe.c:4408` 的 `airoha_ppe_vlan_path` 调用之后、`:4451` 的条目准备函数调用之前（代码段见 `airoha_ppe.c:4429-4447`），并且早于 `airoha_ppe.c:4569` 的流对象内存分配和一切硬件写入。vlan_path 计算只读规则与网络设备配置，不写全局流表；命中拒绝时无残留。
- 对 xPON 场景无影响：外层条件排除了 ingress 为 xPON 的路径。
- 真机证据：验证日志 G 段中 protocol 802.1Q 加 vlan_id 100 的 tc flower 规则返回 Not supported（rc=2），同 pref 普通 IPv4 对照返回成功 rc=0，且测试后规则已清理（rules_at_230 为 0）。（前两次 rc=1 是 tc 命令行参数组合语法报错，第三次才是真正的内核拒绝结果，记录清晰。）

### NEW-5（原 P3：按 owner 清理复杂度 O(k·n)）→ 已闭环（OOM 分支小建议见 R3-3）

- 修改后位于 `airoha_ppe.c:4685-4752`：在持 mutex 状态下先单遍遍历 rhashtable（使用 `airoha_ppe.c:4707-4720` 的 `rhashtable_walk_enter`、`rhashtable_walk_start`、`rhashtable_walk_next`、`rhashtable_walk_stop`、`rhashtable_walk_exit` 配对），把 owner 匹配的指针收集进临时数组（`airoha_ppe.c:4712-4714`），walk 结束后再统一删除（`airoha_ppe.c:4722-4729`），避免了每删一条重走全表的平方级开销。
- 遇容量估计不足时的兜底循环在 `airoha_ppe.c:4733-4750`，能继续删除剩余匹配项直到全部清完；由于整个清理过程持 flow_offload_mutex，并发 REPLACE 不会同时插入同 owner 的流，正常估计量足够，溢出分支只是额外保护。
- 遇 rhashtable 返回错误的迭代项（-EAGAIN）时用 continue 继续下一次遍历读取，符合 rhashtable walker 协议；walk_enter/stop/exit 调用次数配对平衡，未在持自旋锁期间分配内存（kvmalloc_array 在 mutex 下用 GFP_KERNEL，允许睡眠）。
- 分配失败直接返回的极边界问题见第 5 节 R3-3（P4）。

### NEW-6（原 P3：非 7523/7552 SoC 回归）→ 已闭环

- `airoha_ppe_foe_flow_entry_update` 的第一分支条件（`airoha_ppe.c:4124`）严格限定为 7523 或 7552，只有它执行摘链并挂回 pending_flows（`airoha_ppe.c:4135-4136`）。
- 第二失配分支（`airoha_ppe.c:4140-4145`）对非 7523/7552 SoC 只设置 hash 为 0xffff 后直接退出，不摘链表、不改缓存条目状态，与 M5 原行为一致。7580/7581 等平台的入队扫描仍能在原 foe_flow 桶中找到该流。
- 关于子流提交函数：第 0 节已说明它与 M5 逐字节相同，Round-2 对它的批评基于错误基线，已正式撤回。

### NEW-7（原 P3：keepalive 刷新写死 GEM_NONE）→ 已闭环

- 头文件声明在 `airoha_eth.h:1882` 起，签名增加了 ingress_gem 参数。以太网接收路径调用点位于 `airoha_eth.c:2661-2670`：当 gpon_metadata 开启、对应设备带 XPON 管理标志且模式为 ITU 时（判断条件 `airoha_eth.c:2664-2666`，含 `airoha_xpon_mode_is_itu` 模式判断），从描述符首字提取 GEM 作为参数（`airoha_eth.c:2667`），否则传入无 GEM 常量值。
- 变量有效性核对：dev 指针在本帧解析描述符后早已赋值并通过错误指针检查（接收函数前部，使用于 OAM 路径），不是空指针；调用处读取的 msg0 是本描述符的外层局部变量（`airoha_eth.c:2472` 读取），中间 DSA 代码块里声明的同名局部 msg0（`airoha_eth.c:2618` 所在块）只在那个块内有效，不影响后面的 GEM 取值。
- 刷新函数 `airoha_ppe_7523_keepalive_refresh`（定义 `airoha_ppe.c:3794`）在限频前先解析一次 tuple 并做候选过滤，非候选包（例如多播新头副本）不会消耗全局的 ka_last_try 限频时间戳；随后把传入的 ingress_gem 交给 `airoha_ppe_7523_find_bound_flow`（`airoha_ppe.c:3815` 调用），内部通过 `airoha_ppe_vlan_match`（调用点 `airoha_ppe.c:3763`）用真实 GEM 做 VLAN 路径匹配。xPON 入向流现在可以命中刷新；非 xPON 路径维持原行为不变。

### NEW-8（原 P3：统计回调在锁外读 hash/ib1）→ 已闭环（附 1 个小建议）

- 锁内快照 hash 与 ib1 及 state（`airoha_ppe.c:4803-4807`），统计读取和 e->stats 基准更新也都在同一把 ppe_lock 下完成，消除了原先锁外读 hash 的竞态。
- 附带小建议（列入 R3-1 的顺手修改，不单列编号）：`airoha_ppe_entry_idle_time`（调用点 `airoha_ppe.c:4800`）在返回前内部释放了 ppe_lock，然后读缓存 ib1 计算 idle；随后代码才再次进入 ppe_lock 快照。因此 idle 与锁内 state 理论上可隔一次 NAPI 重绑，但 idle 有上下界钳位不会下溢。可在保留调用副作用的前提下在锁内用快照 ib1 调 `airoha_ppe_get_entry_idle_time` 重新算一次 idle 即可完全同源。

### NEW-9（原 P4：check_lro 死代码与空调用）→ 已闭环

- `airoha_ppe_check_lro`（定义 `airoha_ppe.c:3383-3440` 区域，入口段见 `airoha_ppe.c:3383-3401`）只保留面向非 7523 芯片的掩码宏，并保留 7523 入口早退（`airoha_ppe.c:3400-3401`），函数内原有的 7523 特判分支已清理干净。
- 以太网接收调用点 `airoha_eth.c:2607-2611` 加了非 7523 短路判断，7523 上不再做每包空调用。

### NEW-10（原 P4：compare 函数漏比较 VLAN/PPPoE 位）→ 已闭环

- `airoha_ppe_foe_compare_entry` 比较掩码在 `airoha_ppe.c:2675-2679` 加入了 PPPOE、VPM 和 VLAN_LAYER 三位（`airoha_ppe.c:2677`、`airoha_ppe.c:2678`、`airoha_ppe.c:2679`），与 `airoha_ppe_7523_foe_bind` 选槽时的同键掩码一致。真机 BND 条目正常维持，说明没有把硬件自己保留的同流条目误判成不匹配。

### NEW-11（原 P4：多播 hash 桶修正分支不可达）→ 已闭环（可接受保留）

- `airoha_ppe_7523_foe_bind` 中保留了与原厂 FoeHashFun 一致的多播异或修正及说明注释。由于候选过滤已在源头拒绝多播目的地址，该分支实际不可达但保留公式完整性与可读性，属于合理取舍。与下面 IPv4 四桶查找使用的函数 `airoha_ppe_7523_ht0_v_from_tuple` 也不冲突，因为候选 IPv4 只含非多播目的地址。

### NEW-12（原 P2：7523 每包重复解析与全表扫描）→ 部分闭环（残余性能项见 R3-2）

已做对且核对无误的部分：

1. IPv4 四桶扫描：
   - 查找函数 `airoha_ppe_7523_find_bound_flow`（定义 `airoha_ppe.c:3724`）对 IPv4 调用 `airoha_ppe_7523_ht0_v_from_tuple`（`airoha_ppe.c:3702`）由 tuple 计算哈希基址 V，只遍历该组 4 个桶（循环与槽位索引见 `airoha_ppe.c:3734-3742`，槽位计算为基址加偏移后按 0x1ff 取模）。
   - 与绑定选槽完全对齐：`airoha_ppe_7523_foe_bind` 选槽遍历的也是基址加 j（j 为 0 到 3）按 0x1ff 取模得到的 4 个槽，绑定成功后把流挂到对应槽位桶 foe_flow 下（`airoha_ppe.c:3691`）。哈希基址 V 是 4 的倍数且最大为 508，因此基址加 3 最大为 511，取模回绕不会跨组。四桶集合与选槽集合严格相等，无漏桶。
   - 哈希输入等价性实验：我用用户态程序（保存在临时工作目录 r3h 子目录下）对 100,000 组随机 IPv4 地址和端口做对比测试，一组按软件流条目 orig_tuple 的 32 位字计算 `airoha_ppe_7523_foe_bind` 同款哈希，另一组按接收报文解析出的 tuple 调 `airoha_ppe_7523_ht0_v_from_tuple` 计算，结果不一致数为 **0**（端口字节序也逐字相同，因为 skb 解析端口时做了 be16_to_cpu 转成主机序）。
   - IPv4 组内若有其他 IPv6 流占用桶链：循环里会先按条目类型过滤（`airoha_ppe.c:3751-3759`），IPv4 组只返回 IPv4 流，IPv6 流不会被 4 桶扫描误命中。
2. 节流参数与 jiffies 处理：节流变量 neg_scan_ts（判断位于 `airoha_ppe.c:3925-3928`）有非零守卫（避开开机前 300 秒初始负 jiffies 窗口使 time_before 误判的问题），使用 time_before 处理 32 位回绕。在目标配置 HZ=100 下，除以 50 等于 2 个 jiffies（20ms），即全局最多每秒 50 次扫描（源码注释写的每秒 20 次与实际代码的每秒 50 次不一致，以代码为准，数值本身合理）。IPv6 仍需扫全部 512 桶，但它受这个 50 次/s 全局节流保护。每个流自己的 last_rebind 0.5 秒节流在扫描命中之后照旧执行，未被取消。
3. P3-5 顺带闭环：`airoha_ppe_foe_entry_match_skb_tuple`（定义 `airoha_ppe.c:3491`）的 IPv4 NAT 类型分支在 `airoha_ppe.c:3505-3510` 只匹配 orig_tuple，已去掉原先同时匹配 new_tuple 的逻辑，不会把目的地址碰巧等于某流新地址的无关报文误认成该流。

仍未完成的部分（构成“部分闭环”判定与 R3-2 的依据）：

1. 解析次数未降到一次：入口入队函数在 `airoha_ppe.c:3872` 调用的是 `airoha_ppe_find_pending_flow_by_skb`，后者在 `airoha_ppe.c:3545-3554` 内部自己调用一次 `airoha_ppe_skb_find_tuple` 解析 skb 并做候选过滤；当 pending 没找到匹配流时，流程走到 `airoha_ppe.c:3925` 节流判断，通过后又在 `airoha_ppe.c:3929` 调用 `airoha_ppe_7523_find_bound_flow_skb`，而 `airoha_ppe_7523_find_bound_flow_skb`（`airoha_ppe.c:3772-3781`）内部又调用了一次 `airoha_ppe_skb_find_tuple` 重新解析同一个 skb。因此未命中 pending 的路径实际解析了 **2 次** tuple，未实现 lead 摘要所述的“解析一次并传给按 tuple 查找的接口”。代码里其实已经写好了 `airoha_ppe_find_pending_flow_by_tuple` 这个按已解析 tuple 查找的函数（定义 `airoha_ppe.c:3521`），只是入口没有直接调用它。
2. pending 链表线性扫描无节流：`airoha_ppe_find_pending_flow_by_tuple`（循环体在 `airoha_ppe.c:3527-3540`）遍历整个 pending_flows 链表逐条比较 tuple。由于它通过 `airoha_ppe_find_pending_flow_by_skb` 在 `airoha_ppe.c:3925` 的节流判断**之前**被调用，任何通过候选过滤的 TCP/UDP 报文只要不在 pending 链表中，就会**每个包都完整扫描一遍当前 pending 链表**，不受 neg_scan_ts 限制。
3. 非 TCP/UDP 或非 5T 报文的解析开销：`airoha_ppe_skb_find_tuple`（定义 `airoha_ppe.c:3129-3163`）为了兼容特殊 tag 偏移，依次尝试 4 个固定偏移、网络头偏移，再逐字节遍历从 0 到 min(报文长度, 96) 减 1 的全部偏移位置（循环在 `airoha_ppe.c:3155-3160`），每个位置各尝试 IPv4 与 IPv6 解析（IPv6 解析还包含最多 8 层扩展头循环）。对非 TCP/UDP 报文通常要跑完整个回退循环才返回 false。虽然候选过滤会拦住它们、保证**不会错误匹配或绑定**到已有流（正确性没问题），但只要在到达 `airoha_ppe.c:3925` 节流之前通过 `airoha_ppe_find_pending_flow_by_skb` 执行，每来一个这样的报文都要付一次完整解析开销。

量级与触发条件的公平评估：NEW-1 修好后，pending_flows 中的条目会被 nft 超时正常回收，链表长度不再无限增长。在一般稳态下 pending 队列只有几条到几十条，链表扫描开销很小，四桶 bound 查找加上节流后总开销相比 #3 已大幅下降。明显开销主要出现在 pending 队列积压较长（例如大量并发流超出 512 个 SRAM 槽容量而暂时无法绑定）且未命中报文速率很高的场景。因此评级从 Round-2 的 P2 降为 **P3（性能残余）**，修复建议见第 5 节 R3-2。

## 3. R1 的 22 项在 M6 #4 的闭环汇总

状态计数：已闭环 18 项，明确可接受的设计取舍 4 项，未闭环 0 项。

- **P1-1（keepalive 刷新风暴）：已闭环**。副本默认直接丢弃，仅保留低频安全刷新：全局扫描受时间戳节流，单流提交受 last_ka 二十秒节流，提交前核对槽状态与流键（`airoha_ppe.c:3794-3840`，接收侧丢包与计数在 `airoha_eth.c:2655-2673`）。
- **P1-2（槽位归属错写与列表滞留）：已闭环**。清硬件 INVALID 前先读回并比对流键（`airoha_ppe.c:2828-2834`）；绑定前按实时 SRAM 状态选槽并摘除同槽旧主（`airoha_ppe.c:3615-3622` 与 `airoha_ppe.c:3656-3670`）；7523/7552 的槽更新失配时摘链回 pending（`airoha_ppe.c:4124-4138`）；比较掩码补充了 VLAN/PPPOE 位（`airoha_ppe.c:2675-2680`）。
- **P1-3（未绑定时间戳下溢）：已闭环**。见 NEW-1 结论：未绑定不再报当前时间，已绑定 idle 有上下限钳位，真机停流后超时正常递减并回收。
- **P2-1（按 RX hash 节流键饥饿）：已闭环**。7523 在报文检查入口 `airoha_ppe.c:5079` 直接调用入队函数，跳过按接收 hash 的百毫秒节流（`airoha_ppe.c:5089-5096`），改由每流 last_rebind 的半秒节流控制。
- **P2-2（UNBIND 八位时间戳模回绕）：已闭环**。过期条目在槽更新中被重置为 BIND 状态并转入待绑定，不再用八位 UNBIND 时间戳直接当 lastused；统计侧也保留非 BIND/FIN 状态下小于 256 补到 256 的保护（`airoha_ppe.c:4823-4825`）。
- **P2-3（每流 packets/bytes 显示为 0）：可接受设计取舍（监控面）**。根因是配置未开按流统计且 7523 没有统计表，无功能缺陷。调试输出中仍显示 0 而未加 n/a 字样属可选美化，不阻塞。
- **P2-4（7523 LRO 误用 RX hash 写槽）：已闭环**。LRO 检查对 7523 早退（`airoha_ppe.c:3400-3401`），接收侧调用点短路（`airoha_eth.c:2607-2611`），7523 硬件特性里也不含 GRO 硬件卸载位。
- **P2-5（IPv6 端口 mangle 静默丢弃仍报卸载）：已闭环**。见 NEW-3。
- **P2-6（非 xPON 带 VLAN 规则半匹配卸载）：已闭环**。见 NEW-4，直接拒绝带 VLAN 匹配或动作的规则。
- **P3-1（部分掩码 mangle 与未校验匹配掩码）：已闭环（7523 范围）**。端口与 IPv4 改写掩码校验、7523 精确端口/IP 掩码校验保留未回退（端口匹配掩码检查见 `airoha_ppe.c:4471-4477`）。
- **P3-2（非 v1 未强制重定向设备）：已闭环（7523）**。7523 非桥接规则没有出接口时直接拒绝（`airoha_ppe.c:4402-4406`）。
- **P3-3（非 v1 块解绑不清流）：已闭环**。见 NEW-2，per-block owner 隔离加解绑清理已生效。
- **P3-4（硬件卸载不递减 TTL）：可接受设计取舍**。见下面第 4 节第④问的最终判断。
- **P3-5（NAT 类型同时匹配新五元组）：已闭环**。只比原方向五元组（`airoha_ppe.c:3505-3510`）。
- **P3-6（SMAC_ID 位掩码折返）：已闭环**。源 MAC 编号超出范围时回落到 0x10，无低位掩码折返，代码未回退。
- **P4-1（误导性注释）：已闭环**。以太网驱动注释已改为说明原厂处理函数只还原报文头、不写 PPE 表（见 `airoha_eth.c:2337`）；PPE 初始化段旧 80 字节注释已改为 64 字节说明（`airoha_ppe.c:580-585`）。以太网初始化块结尾注释行略有长句排版，但内容正确，不算未闭环。
- **P4-2（丢弃开关参数描述不清）：已闭环**。模块参数说明已写明 0 为对照测试用途（见 `airoha_eth.c:2350`）。
- **P4-3（槽位桶哈希表分配过大）：已闭环**。7523 只分配 512 个桶头（2 KB），分配点见 `airoha_ppe.c:7093`，并在按无线虚接口清理的循环处同步桶数上界（`airoha_ppe.c:5416`）。下面给出专项越界审计结论。
- **P4-4（未用 flow_stats_update）：已闭环（对 7523）**。7523 绑定路径使用标准更新接口（`airoha_ppe.c:4835`）；非 7523 计数分支门控问题见 R3-1。
- **P4-5（调试文件 IPv6 布局说明）：已闭环/无变化**。调试文件与 M5 完全一致，相关说明已在 M5 中存在。
- **P4-6（有线出口 ethertype 观察项）：可接受设计取舍**。原行为未变，属于观察项，实测工作正常。
- **P4-7（哈希表销毁不逐元素释放）：可接受设计取舍**。驱动内置进内核不卸载，正常卸载/错误回收路径不会走到。

P4-3 专项越界审计（针对 7523 只分配 512 桶核对全部桶数组索引，结论为无越界）：

1. 桶数组按指针在 `airoha_ppe.c:3660`、`airoha_ppe.c:3691` 索引时，索引值小于 512。
2. 绑定查找函数 `airoha_ppe.c:3740-3742` 使用的桶下标由四桶循环或小于 512 的循环变量给出，均小于 512。
3. 入队函数里按接收哈希桶查找的代码在 7523 提前跳转退出之后才能到达，7523 不会走到（7523 分支在 `airoha_ppe.c:3915-3938` 内各路径均退出或跳转）。
4. 流挂链时 7523 与 7552 走独立待绑定链表（`airoha_ppe.c:4032-4033`），xPON 更新路径同样把 7523 的流放回待绑定链表而非桶数组。
5. 按虚接口失效函数的上界在 7523 被限定为 512（`airoha_ppe.c:5416`），迭代范围是 0 到 511。
6. 其余按哈希值直接索引桶数组的访问点属于 V1 专用函数（如 `airoha_ppe.c:2794`），只由 V1 分支调用，7523 为 V2 硬件不会进入。
综上，桶数组在 7523 上从 0x8000 桶缩减到 512 桶后没有越界访问风险。

## 4. Lead 五个重点问题的直接回答

**第①问（NEW-1 与 NEW-2 锁、指针、生命周期、owner 隔离）**：结论为正确。
- owner 为每块独立的 priv 指针；按块清理只做指针值相等比较（`airoha_ppe.c:4712`），从不解引用。解绑时先取 priv 指针、调用清理、再做回调摘除，释放 priv 的动作由 core 在驱动回调返回后执行。tc 的卸载回放发生在释放 priv 之前，且不传播 -ENOENT 错误。
- 引用计数由零开始，绑定加一、解绑减一，最后一次解绑归零时才触发清理，不多清不残留。
- Path A 与 Path B 的 priv 来自两个不同的独立堆分配对象，只要两个块同时存活它们的地址就不同；不同 nft flowtable 的块地址也不同。因此 Path A、Path B、不同 flowtable、tc 与 nft 之间的 owner 指针互不相同。
- 流统计回调的锁配对平衡，锁内统计读取不睡眠；流对象生命周期由统一互斥锁保护，不存在并发释放导致的 UAF。

**第②问（NEW-12 四桶与阈值是否覆盖所有流量模式）**：
- 命名核对：代码中的节流字段名是 neg_scan_ts（`airoha_ppe.c:3925` 处引用），采用非零守卫加 time_before。在 HZ 为 100 的目标上，节流间隔是 2 个 jiffies 即 20ms，对应每秒最多 50 次扫描（代码注释写每秒 20 次是注释文字与数值不一致，不影响代码行为）。
- IPv4 四桶查找经过哈希公式与桶下标对拍验证，与绑定选槽范围完全一致，无漏桶。IPv6 五元组查找仍扫全部桶，但有全局节流限制频率。
- 非候选与非 5T、ICMPv6 报文：候选过滤保证它们**不会匹配或绑定到硬件流**，功能安全；但这些报文在到达节流判断之前会先做一次完整解析，非 TCP/UDP 报文会触发逐字节范围搜索，且每包都执行、不受节流。
- 待绑定链表扫描仍在每包路径且无节流，但由于 NEW-1 已闭环，链表长度受正常超时限制而不再无限增长。综合判定为部分完成（P3 性能残余）。

**第③问（NEW-3 与 NEW-4 的拒绝位置与循环变量 i）**：
- 两处拒绝都在为流对象分配内存（`airoha_ppe.c:4569`）和修改流表/硬件之前返回，前置准备函数只写局部变量，无副作用。
- 动作遍历宏第一步即给循环变量赋零初始化，内层块与外层块互不依赖进入前的旧值，复用同一个 int 变量完全安全。

**第④问（TTL 作为 stock 对齐的已知限制是否可接受）**：
- 最终判断：**可以接受，归类为明确的设计取舍，不需要本轮改代码**。依据：原厂在网 BND 条目的首字实测值中 bit 24 为零，与代码清除该位的行为一致；代码注释（`airoha_ppe.c:3679-3681`）与设计文档第 23.7 节已书面记录。
- 需在面向用户的说明中写明：被 7523 硬件卸载的路由流不递减 IP TTL，因此 traceroute 在该路径会少显示一跳，TTL 为一的防环保护不覆盖硬件转发流；走 CPU 路径的流量不受影响仍正常递减。若以后需要改变这一行为，可在 NAT 类型里单独保留该位并做真机对比测试。

**第⑤问（原先标为部分闭环的条目是否仍残留）**：
- R2 汇总表中列为部分闭环的四个 R1 条目：P1-3 与 P3-3 随 NEW-1、NEW-2 已闭环；P4-1 的实质注释已修正；P2-3 保持为可接受的监控面显示限制（非功能错误）。
- R2 中未闭环的其他条目 P2-5、P2-6、P3-5、P4-3 在 #4 均已闭环；P3-4 按第④问归为设计取舍。
- 本轮唯一仍属部分闭环的是 Round-2 新增第 12 项性能优化条目 NEW-12，其残余见第 5 节 R3-2。另有 R3-1、R3-3 两个新发现的小边角项列出。

## 5. 仍成立项明细（按“级别 标题 | 文件:行号 | 问题描述 | 证据/复现 | 修复建议”格式）

### R3-1

- **[P3] 统计累加被 hash 小于 0x200 条件收窄，非 7523 平台流计数缺失（不影响 7523）**
  - 文件:行号：`airoha_ppe.c:4831-4841`（门控判断在 `airoha_ppe.c:4831`），辅助函数 `airoha_ppe_foe_entry_get_stats` 位于 `airoha_ppe.c:2395` 起的区间。关联小建议位于 `airoha_ppe.c:4800` 与 `airoha_ppe.c:4803-4807`。
  - 问题描述：非 V1 分支在已经排除了 hash 为 0xffff 的情况后，又要求 hash 小于 512 才进入统计累加分支。对 7523 而言，绑定流的 hash 只会是小于 512 的 SRAM 槽号或 0xffff，故 7523 完全不受影响。对非 7523 的 V2 SoC（例如 7552、7580、7581、7583），流对象的 hash 存的是软件索引 sw_idx，许多流的 sw_idx 大于等于 512，这些流将跳过 `airoha_ppe_foe_entry_get_stats` 与 `flow_stats_update`，导致 packets 和 bytes 增量恒为 0、基准 e->stats 也不更新；lastused 在分支外计算（`airoha_ppe.c:4830`），因此超时回收不受影响。另外附一个小建议：变量 idle 在锁外 `airoha_ppe.c:4800` 计算，而 state 在 `airoha_ppe.c:4803` 锁内快照，并发重绑时两者可能差一拍（受钳位保护不会下溢或越界，只影响瞬时精度）。
  - 证据/复现：对照 M5 快照同一函数，原门控条件是 e->hash 不等于 0xffff（可在 M5 到 #4 差分中直接看到原条件行）。在非 7523 SoC 且开启按流统计配置时，让流绑定到软件索引大于等于 512 的位置即可复现统计计数不增。当前目标机是 7523 且配置未开启按流统计，因此真机零影响。
  - 修复建议：把 `airoha_ppe.c:4831` 的条件改为 hash 不等于 0xffff（或删除这层冗余条件判断，`airoha_ppe_foe_entry_get_stats` 内部自身已有索引范围检查）。顺手将 `airoha_ppe.c:4800` 的 idle 赋值改为只保留函数调用副作用，在锁内快照后改用 `airoha_ppe_get_entry_idle_time` 从快照 ib1 重新计算 idle。

### R3-2

- **[P3] NEW-12 残余：待绑定链表无节流线性扫描与入口重复解析 tuple**
  - 文件:行号：`airoha_ppe.c:3872`、`airoha_ppe.c:3521-3540`、`airoha_ppe.c:3545-3554`、`airoha_ppe.c:3925-3929`、`airoha_ppe.c:3772-3781`、`airoha_ppe.c:3129-3163`。
  - 问题描述：入队查找在节流判断前调用 `airoha_ppe_find_pending_flow_by_skb`，每个通过候选过滤的 TCP/UDP 报文都会线性遍历一次待绑定链表，无速率限制；若链表未命中，通过节流后又在 `airoha_ppe_7523_find_bound_flow_skb` 内第二次调用 `airoha_ppe_skb_find_tuple` 解析同一 skb，形成双次解析。对于非 TCP/UDP 报文（如 ICMPv6、NDP、GRE 等），虽然候选过滤保证不会误绑，但 `airoha_ppe_skb_find_tuple` 会为它们尝试全部固定偏移和 0 到 95 的逐字节偏移（每处均试 IPv4 与 IPv6，含扩展头遍历），只要这类报文以检查类原因上送，就会在节流前每包执行一次。
  - 证据/复现：源码调用链直接可证。我编写的用户态测试在临时工作目录下的 r3h 子目录中，测得平铺缓冲解析非 TCP 流量走满偏移循环每次约 113 到 204 纳秒（不含非线性 skb 头部拷贝与 IPv6 扩展头循环，内核实际更高）；指针链遍历 1600 个节点热缓存约 2.6 微秒每次（ARM 小核冷缓存更高）。在链表很短的一般稳态下影响很小，主要是大量流同时积压待绑定且报文速率很高时的软中断开销。
  - 修复建议：在入队函数的 7523 分支入口只做一次 `airoha_ppe_skb_find_tuple` 和 `airoha_ppe_skb_tuple_is_candidate` 候选过滤，不满足候选条件则直接跳至解锁退出；满足则把同一个解析结果指针传给 `airoha_ppe_find_pending_flow_by_tuple` 与 `airoha_ppe_7523_find_bound_flow`。注意 `airoha_ppe_find_pending_flow_by_tuple` 函数体内（`airoha_ppe.c:3527-3540`）本身**没有**候选过滤，所以候选过滤判断必须保留在调用点或移入 `airoha_ppe_find_pending_flow_by_tuple` 函数开头，切勿绕过。若希望进一步压低长链表未命中时的开销，可仅在待绑定查找未命中时加一个 10 到 20 毫秒的短节流（命中待绑定流的查找不节流），或将待绑定链表按哈希桶分组存放。

### R3-3

- **[P4] 块清理函数在临时数组内存分配失败时跳过全部清理**
  - 文件:行号：`airoha_ppe.c:4698-4702`；调用方顺序见 `airoha_eth.c:8014-8015`。
  - 问题描述：`airoha_ppe_flush_owner` 用 kvmalloc_array 分配临时指针数组，若返回 NULL 就直接解开互斥锁并返回，不删除该 owner 名下的任何流。随后调用方继续摘除 block_cb，core 回调释放回调 priv 内存。那些仍留在 flow_table、pending_flows 或槽位桶链表中的旧流，其 owner 字段成为指向已释放内存地址的数值：后续新块的 priv 一般分配在不同地址，无法再通过按 owner 匹配清理它们；这些残留流还会继续参与报文 tuple 匹配并占用槽位，违背按块解绑清理的设计目的。
  - 证据/复现：分配失败直接返回的分支在 `airoha_ppe.c:4699-4702` 清晰可见；调用方在 `airoha_eth.c:8014` 调用清理后紧接 `airoha_eth.c:8015` 回调移除，core 随后释放 priv（第 2 节 NEW-2 已给出 core 释放点）。由于该分配有 vmalloc 后备且大小通常仅数 KB 至数十 KB，触发概率极低，故定为 P4。
  - 修复建议：分配失败时不要返回，改为执行无内存分配的单遍查找删除兜底。现成的兜底循环就在 `airoha_ppe.c:4734-4750`：可以把那段循环抽成一个内部辅助函数，在数组分配失败时直接调用它；或在主流程用标签跳转到该循环段，同时确保已收集进数组的前若干项不重复删除（最简单做法是在分配失败时直接走纯循环逐项查找删除路径，跳过数组收集阶段）。

---

## 6. 机器校验哈希与产物路径

- m6-kernel.patch sha256：7fb70d508c7c8507a5749008d86e3c6f3753c9b5c716594d537365e1a8d2819e
- m5-kernel.patch sha256：dcec428b10820c21cdc8f5566ef2aacf003d6d5c6f2d43a294dbf010291f8481
- Image sha256：9f4194fe428f3af424703ac3746465a140a139d576ee5c4de4e311e9d206371c
- 基线重建差分工作目录：/tmp/audit3_kernel_work/r3/（主差分 m6_delta_all.diff 与分文件差分保存在该目录；另外其中重建的 M5 目录含 HEAD 加 M5 补丁后的四个源文件）。
- 本轮自测程序目录：/tmp/audit3_kernel_work/r3h/（包含哈希等价性对拍与扫描开销测试源码及可执行文件）。

## 7. 最终结构化结论

VERDICT: GO-with-fixes

ROUND1_CLOSURE: 已闭环 18/22，可接受设计取舍 4/22（P2-3、P3-4、P4-6、P4-7），未闭环 0/22。R1 的 22 项对应关系见第 3 节；R2 报告的 P0/P1 全部闭环，P2 核心问题全部闭环。

R2_NEW_CLOSURE: NEW-1 至 NEW-11 已闭环（11/12），NEW-12 部分闭环（1/12）。

未修改被审文件声明：本轮复验前后被审四文件与 git diff 未发生任何改动，diff 与 m6-kernel 补丁字节一致且 sha256 与文首核对值一致；未进行任何真机连接。

NEW_ISSUES: P0=0, P1=0, P2=0, P3=2, P4=1

编号问题清单（本轮仍成立的全部 P0 至 P4 项，共 3 个）：

1. R3-1（P3）：非目标 SoC 平台流统计计数门控过窄（对 7523 无影响），位置见 `airoha_ppe.c:4831-4841`。
2. R3-2（P3）：待绑定链表无节流线性扫描与双次解析的性能残余，位置见 `airoha_ppe.c:3872`、`airoha_ppe.c:3925-3929`。
3. R3-3（P4）：临时数组分配失败时跳过块清理，位置见 `airoha_ppe.c:4698-4702`。

再次说明给 lead 的取舍建议：如果 lead 把上述第 1 项（非目标 SoC 的统计计数，当前配置也未开）和第 3 项（OOM 极边界）作为书面接受的已知边界，仅把第 2 项按性能建议记录留待后续优化，则从 7523 产品功能与稳定性角度可直接放行；若需满足严格的 0 列出项格式，这三处都只需很小的代码改动即可完成，我随时可以再跑一次快速只读确认。

