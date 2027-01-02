# M6 内核 Round-3 剩余项定点只读复验（kernel_v6_recheck）

- 复验人：audit3-kernel（全程只读）。未修改任何被审文件，未连接真机，未重编内核。
- 结论：三个剩余项 R3-1、R3-2、R3-3 以及 idle 同源建议均已闭环，未发现新的锁、越界或逻辑问题。
- 完整性核对说明：所有被审代码行号引用均由脚本检查行存在且非空；文末哈希与文件大小由脚本直接读取文件字节计算填入。

## 1. 产物一致性与编译核对（全部通过）

1. 源码 `airoha_ppe.c` 的 sha256 与 lead 给出的 `b9fbdfa9` 前缀值一致，完整值见文末哈希表。
2. 暂存补丁 `m6-kernel.m6-5.patch` 大小 81,656 字节，sha256 前缀 `b5c323da`；已用 Python 读取暂存补丁字节并与 `git -C src/kernel-git diff HEAD` 输出做直接字节比较，结果为 True，即逐字节一致（大小与 lead 给的 81,656 字节一致）。
3. 新镜像 `Image` 大小 14,778,880 字节，sha256 前缀 `9f9e6e66`，与 lead 给出值一致；完整 sha256 见文末哈希表。
4. 编译日志位于 `/tmp/m6plan/kernel_r3_build.log`，日志显示从 `airoha_ppe.o` 重新编译开始，经过归档、链接 `vmlinux`，最终打印 `arch/arm/boot/Image is ready`。脚本统计日志中 `warning`（不区分大小写）出现次数为 0，与 lead 所述 0 warning 一致。
5. 变更范围：把当前 `airoha_ppe.c` 与复验前保存的 #4 版本副本做全文件 diff，差异仅包含 3 处目标改动（统计函数、入队函数、按 owner 清理函数）加上删除旧包装函数一处与对应注释调整，共 254 行差分文本，无其它夹带修改。

## 2. 逐项复验详情

### R3-1 及 idle 同源建议：已闭环

涉及函数 `airoha_ppe_flow_offload_stats`（定义 `airoha_ppe.c:4763-4858`）与 `airoha_ppe_get_entry_idle_time`（定义 `airoha_ppe.c:4044-4061`）。

1. 副作用保留与同源快照：
   - `airoha_ppe.c:4810` 先调用 `airoha_ppe_entry_idle_time` 并显式丢弃返回值（代码为 void 转换调用）。该函数内部执行 `airoha_ppe_foe_flow_entry_update`，对过期、UNBIND 或失配槽仍会把流的 `hash` 改成 `0xffff` 并挂回 `pending_flows`。
   - 随后在 `airoha_ppe.c:4812` 进入 `spin_lock_bh` 持锁，在同一临界区内读取 `hash`（`airoha_ppe.c:4814`）、`ib1`（`airoha_ppe.c:4815`）并算出 `state`（`airoha_ppe.c:4816`）与 `idle`（`airoha_ppe.c:4817`，直接传入刚读出的局部 `ib1`）。因此 hash、state、idle 三者严格来自同一快照时刻。原顶层的旧 `idle` 变量声明已删除。
2. 锁内不睡眠核对（回应 lead 专项提问）：
   - `airoha_ppe_get_entry_idle_time` 的函数体在 `airoha_ppe.c:4044-4061`，内部唯一外部调用是时间戳读取（定义 `airoha_ppe.c:280-284`）。
   - 该时间戳读取经宏 `airoha_fe_get`（定义在以太网头文件第 1627 行）展开为对 `REG_FE_FOE_TS` 的单次寄存器读加掩码位域提取；底层读函数为 `airoha_rr`（定义在 `airoha_eth.c:72-75`），函数体仅一行 `readl(base + offset)`，无锁、无延时、无轮询。
   - 因此 `airoha_ppe_get_entry_idle_time` 在自旋锁内执行只是 1 次 `readl` 加少量整数移位运算，不会睡眠、不会取其它锁。锁内调用的 `airoha_ppe_foe_entry_get_stats` 与 `flow_stats_update` 也均可在原子上下文运行（`airoha_ppe_foe_entry_get_stats` 内部仅数组有界读取、`rcu_read_lock` 与 IO 内存拷贝，之前轮次已核过）。
3. 数值类型与钳位正确性：
   - `max_idle` 为无符号 32 位（`airoha_ppe.c:4818`），在 32 位平台下 `jiffies / HZ` 最大值约 4,295 万，远小于 `INT_MAX`，所以后续整数转 `int` 不会溢出。
   - 钳位顺序为：先非 BIND/FIN 补到最小 256（`airoha_ppe.c:4831-4833`），再负值归零（`airoha_ppe.c:4834-4835`），最后以无符号比较上界并截断到 `max`（`airoha_ppe.c:4836-4837`）。因为执行到最后比较前 `idle` 已被保证为非负，无符号转换安全；且 `state` 来自同一快照 `ib1`。
   - `lastused` 计算（`airoha_ppe.c:4838`）使用 `(u32)idle * HZ`，`idle` 非负且不超过秒级上限，乘法在无符号域进行且回绕模 2 的 32 次方语义自洽，不会向下借位出异常大值。
4. 锁配对与统计更新：
   - `unbound` 分支（`airoha_ppe.c:4821-4830`）在 `airoha_ppe.c:4822` 位置解锁并在该分支末尾返回 0，不修改 `f->stats`（保留上一轮已验证的 flowtable 正常过期语义）。
   - 其余路径统一在 `airoha_ppe.c:4856` 解锁，`airoha_ppe.c:4857` 返回。每条路径恰一次加锁一次解锁，无遗漏或重复解锁。
    - 统计分支条件已恢复为非哨兵判断（源码为 `hash` 不等于 `0xffff`，见 `airoha_ppe.c:4844`）。`airoha_ppe_foe_entry_get_stats`（`airoha_ppe.c:2395-2430`）内部先检查统计表数量非正即返回，再做索引换算并经 `airoha_ppe.c:2410-2411` 的上界检查，之后才读取统计数组与 NPU 内存映射统计区，不会越界。R3-1 全部解决。

### R3-2（单次解析与前置候选过滤）：已闭环

涉及入队查找函数（定义于 `airoha_ppe.c:3828-3854`）及原包装函数删除区段。

1. 变量 `tuple` 声明在函数顶部 `airoha_ppe.c:3837`（栈上固定大小结构体，整个函数执行期有效），进入路径时未初始化。在 7523 分支（`airoha_ppe.c:3862-3874`）：
   - `airoha_ppe.c:3867` 先调用 `airoha_ppe_skb_find_tuple` 写入 `&tuple`，随后同一 if 条件中调用 `airoha_ppe_skb_tuple_is_candidate` 做候选检查；两者任一不满足时在 `airoha_ppe.c:3869` 执行 `goto unlock` 直接跳到函数末尾的解锁标签（标签位置在 `airoha_ppe.c:3991-3992` 的 `unlock` 段）。
   - `unlock` 标签块只做 `spin_unlock_bh(&ppe_lock)` 后函数结束，完全不读取 `tuple`。因此跳过解析或候选失败的路径不存在读取未初始化 `tuple` 的情况。
   - 所有能继续向后执行到使用 `tuple` 的语句的路径，都必然先成功通过 `airoha_ppe.c:3867` 的解析与 `airoha_ppe.c:3868` 的候选过滤。所以 `tuple` 在每次被读取时都已完整填充。
2. 单次解析与复用：
   - 非候选、非 5T、多播等非目标报文在 `airoha_ppe.c:3867-3869` 阶段就一次解析后退出，**既不进入待绑定链表扫描，也不进入哈希桶扫描**。非候选包在扫描桶之前就被排除，消除了上一轮的重复解析扫描开销。
   - 待绑定查找在 `airoha_ppe.c:3870-3871` 先做 `hlist_empty` 空表短路（链表为空时直接得到空指针，耗时 O(1)），非空时调用 `airoha_ppe_find_pending_flow_by_tuple` 并传入已经过滤过的 `&tuple`。候选过滤保留在调用点 `airoha_ppe.c:3868`，而 `airoha_ppe_find_pending_flow_by_tuple` 定义体（`airoha_ppe.c:3521-3540`）本身不做候选检查，因此保留调用点过滤是必要的，实现也完全正确。
3. 绑定后重学查找（`airoha_ppe.c:3916-3946`）：
   - 只有在 `e == NULL`（待绑定查找没找到）且未走跳过时才会到达此处。
   - `airoha_ppe.c:3918` 的 `if (airoha_is(…, 7523))`（条件展开为 7523 判断）只有 7523 才进入；此时 `tuple` 已在上面解析成功。查找改为直接调用 `airoha_ppe_7523_find_bound_flow`（调用位置 `airoha_ppe.c:3932`）并传入同一个 `&tuple`，**不再二次解析 skb**。
   - 节流 `neg_scan_ts` 判断（`airoha_ppe.c:3928`）与更新（`airoha_ppe.c:3931`）以及命中后每流 `last_rebind` 半秒节流（`airoha_ppe.c:3934-3936`）均保持原有正确语义。注释（`airoha_ppe.c:3925-3927`）已写明每秒 50 次，与 `HZ` 为 100 时 `HZ / 50 = 2` jiffies 一致。
4. 非 7523 路径保持不变：
   - 7552 走 `airoha_ppe.c:3872-3874` 的 `else` 分支，仍调用 `airoha_ppe_find_pending_flow_by_skb`（该函数自行解析局部 tuple 并做候选过滤，不读写外层 `tuple`）；7552 的提交分支（`airoha_ppe.c:3899-3914`）与之前一致。
   - 7552 在 `airoha_ppe.c:3918` 的 7523 判断为假，不会走到 `airoha_ppe.c:3932` 读 `tuple`；继续到 `airoha_ppe.c:3948` 的 7552 判断为真继续走原遗留路径，所需 `hwe` 与 `state` 已在函数开头 `airoha_ppe.c:3845-3852` 的非 7523 分支初始化。
   - 其它非 7523/7552 平台在 `airoha_ppe.c:3854` 外层条件为假直接跳过整块，走下方原路径，不触碰 `tuple`。



#### R3-2 删除包装函数核查

- 已用脚本在整个 `drivers/net/ethernet/` 目录搜索被删除的旧包装函数名字符串（即名字以 `find_bound_flow_skb` 结尾的那个包装函数），结果**零命中**，没有任何残留调用者或声明；编译日志无未使用函数告警与此吻合。
- 源码中 keepalive 刷新直接调用 `airoha_ppe_7523_find_bound_flow`（之前轮次已确认），也不依赖该已删包装函数。因此删除安全，R3-2 闭环。

### R3-3（OOM 不提前 return）：已闭环

涉及函数 `airoha_ppe_flush_owner`（关键代码区间 `airoha_ppe.c:4695-4761`）。

1. 三种路径逐一核对（lead 重点问题）：

- 路径一：`!list`（内存分配失败）：
  - `if (list)`（`airoha_ppe.c:4702`）为假，整个收集块被跳过，**不会对 NULL 指针做任何解引用，也不会调用 `kvfree` 后误用**；直接落到下方公共兜底循环 `airoha_ppe.c:4741-4759`。
  - 兜底循环在锁仍持有的状态下逐项找出 owner 匹配的流并删除释放，直到没有匹配项后跳出循环，最后统一在 `airoha_ppe.c:4760` 执行一次 `mutex_unlock`。
- 路径二：`list` 非空且 `n < cap`（正常常见路径）：
  - 收集到的前 `n` 项在 `airoha_ppe.c:4721-4728` 中全部删除释放，`kvfree(list)` 在 `airoha_ppe.c:4729` 执行一次；随后 `airoha_ppe.c:4730` 判断 `n < cap` 为真，在 `airoha_ppe.c:4731` 执行 `mutex_unlock` 并在 `airoha_ppe.c:4732` `return` 退出函数，**不会进入下方兜底循环，因此不会走第二次解锁**。该路径只解锁一次。
- 路径三：`list` 非空但 `n == cap`（溢出边界）：
  - 数组中收集到的 `n` 个条目先被全部删除释放并 `kvfree(list)`（`airoha_ppe.c:4721-4729`），因 `n < cap` 不成立，流程继续走出 `if (list)` 块进入下面的公共兜底循环。
  - 兜底循环只通过外部链表（rhashtable）查找剩余同 owner 条目，**完全不触碰已经 `kvfree` 掉的指针变量 `list`**（变量值本身不被读取）。删完剩余项后统一在 `airoha_ppe.c:4760` 解锁一次。

2. 兜底循环本身的正确性与终止性：
   - 每轮循环开头重置 `e = NULL`（见 `airoha_ppe.c:4742`），然后调用 `rhashtable_walk_enter`、`rhashtable_walk_start`、`rhashtable_walk_next`、`rhashtable_walk_stop`、`rhashtable_walk_exit` 做完整的一对 walk_enter / start / stop / exit 迭代器生命周期（严格一一配对，且在 `remove` 之前已完成 `exit`，即**不在迭代器存活期间删除表项**）。
   - 内层 `while` 通过每轮重新赋值 `e` 判断退出：扫到表末尾时返回值为 NULL 赋给 `e`；只有遇到非错误指针且 `e->owner == owner`（`airoha_ppe.c:4748`）才 `break`。因此循环出口处 `e` 只可能是 NULL、已确认命中的有效流对象指针（错误指针会在 `if (IS_ERR(e))` 被 `continue` 掉）。后面的 `airoha_ppe.c:4753` `if (!e || IS_ERR(e)) break;` 作为防御判断完全覆盖两种情况。
   - 终止性：删除与遍历都在 `flow_offload_mutex` 保护下进行，新流不会并发插入；每轮循环体若未 `break` 就一定删除并释放了一个匹配项，匹配的有限集合严格缩小，故循环必定在有限步内终止并走到解锁。
   - 加锁/解锁配对：函数在进入 `airoha_ppe.c:4699` 的 `mutex_lock` 之前只有两个提前 `return`（`airoha_ppe.c:4695` 与 `airoha_ppe.c:4697` 附近，均在加锁之前），加锁之后到函数结束的所有路径只有 `n < cap` 分支内的一次 `unlock` 加末尾一次 `unlock`（两者互斥不会同时执行），没有任何路径漏解锁或二次解锁。

## 3. 对 lead 提出的具体复验问题逐项总结

1. 锁内调用 `airoha_ppe_get_entry_idle_time` 是否只读寄存器不睡眠：
   - 是，不会睡眠。它只调用时间戳获取函数（定义 `airoha_ppe.c:280-284`），后者只执行一次 `readl` 读 FoE 时间戳寄存器（底层读函数定义在以太网源文件第 72 至 75 行，纯 `readl`），其余全部为非阻塞位运算。在 `spin_lock_bh(&ppe_lock)` 下完全合法。
2. `flush_owner`（`airoha_ppe_flush_owner`）在 `n == cap`、`n < cap`、`!list` 三种路径下的解锁与释放配对：
   - 三种路径均已逐行验证：无泄漏、无重复 `kvfree`、无对已释放数组指针的解引用、无漏解锁或重复解锁。`mutex_lock` 仅在 `airoha_ppe.c:4699` 一处，解锁分别在 `n < cap` 早退分支（`airoha_ppe.c:4730-4733`）和函数末尾公共出口（`airoha_ppe.c:4760`），二者互斥。
3. `insert_entry` 中 `tuple` 生命周期与未初始化读取：
   - 栈变量声明于 `airoha_ppe.c:3837`，生命周期覆盖整个函数。所有跳过解析或候选失败的分支都直接跳到函数末尾 `airoha_ppe.c:3991` 的 `unlock` 标签只解锁退出，绝不读 `tuple`；所有读取 `tuple` 的分支都在同一函数执行路径中先通过了 `airoha_ppe.c:3867-3868` 的解析与候选检查。
4. TTL 文档化：
   - lead 确认接受上一轮关于 TTL 的结论，并将按说明在硬件设计说明文档第 23.7 节及文档中写明影响（traceroute 跳数少一跳、TTL 为 1 防环对硬件卸载流不生效，CPU 路径正常）。内核代码无需因此再做改动。

## 4. 最终结论

VERDICT: GO

以上 R3-1（含锁内同源小建议）、R3-2、R3-3 全部闭环，无 P0、P1、P2、P3、P4 未闭环项遗留。

产物精确 sha256（脚本直接计算，64 位十六进制完整值）：

- `airoha_ppe.c`：`b9fbdfa91e782235008aeaf8824cced84421e7183394e6115b875ed71e1d8f67`（216250 字节）
- `m6-kernel.m6-5.patch`：`b5c323dace594b0841dfaf3d63cdb2bbbd14fdda0f759e676ec80f6dd49e2f07`（81656 字节）
- 新 `Image`：`9f9e6e6622181d6750415fe7704f3082fb5c9f5a9758e9419accc330539c5c44`（14778880 字节）

