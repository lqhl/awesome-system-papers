---
type: paper
title: PeeR：让 softirq 中的延迟关键 eBPF 程序可抢占、可调度
full_title: "PeeR: First-Class Scheduling for Latency-Critical eBPF Applications"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-carin.pdf]]"
source_md: "[[osdi26-carin.md]]"
tags: [ebpf, preemption, sched-ext, tail-latency, scheduling, xdp]
updated: 2026-11-30
---

# PeeR：让 softirq 中的延迟关键 eBPF 程序可抢占、可调度

> **原题**：PeeR: First-Class Scheduling for Latency-Critical eBPF Applications

## 核心问题与洞察

eBPF 正在从"小包过滤器"演变为承载完整应用逻辑的运行时：KV 存储（KFlex）、分布式事务（DINT）、负载均衡（Katran、Cilium）、传输协议（eTran）、存储引擎（XRP）都把逻辑下沉进内核。但它的**执行模型自诞生起几乎没变**：I/O 路径上的程序在 **softirq 上下文**中按到达顺序 **run-to-completion**，抢占被禁用（§2）。这带来两个后果：

1. **CPU 归因错误导致公平性失效**。softirq 里消耗的时间被记在被中断的用户态进程账上，eBPF 程序本身对调度器**不可见**；且 eBPF 在中断处理之后立即执行，会直接打断任何同核进程。作者实测（图 2）：在 50/50 公平共享下，用户态的 KeyDB 被正确限流，而 Redis-KFlex 在负载上升后占用 **90% CPU**（配额只有 50%），把共置的 CPU-bound 作业饿死。
2. **不可抢占导致队头阻塞**。Bimodal 点查/扫描负载（99.5% 短请求 0.2 µs、0.5% 长请求 200 µs）下，Redis-KFlex 的 p99 比"假设有 5 µs 抢占时间片"的理想系统差 **7.4×**（图 1）。退让到 `ksoftirqd` 也无效——它只在**请求批次**粒度推迟，不会在长程序执行中途暂停，且 CPU 时间记在 `ksoftirqd` 本身而非安装 hook 的应用上，调度器仍无法区分租户。

作者称之为 **fast-path assumption** 的失效（§2），即"softirq 里的工作又快又均匀"。静态分析 7 个真实 eBPF 应用（表 1）证伪了它：单个 Cilium 程序就有 **7,622 条指令、233 个 helper 调用点**（整套 33 个 tail-call 程序之一），Katran 有 2,587 条指令与 88 个调用点；Redis-KFlex 的 p50 与 p99 相差 **500×**，XRP 每数据块最坏线性扫描 **2,000** 个条目。

**核心洞察**（§4）：eBPF 的**验证器本身就是抢占点的来源**。验证器在 helper 边界已经证明了严格不变式——没有持有锁、指针类型完整、引用有效、栈使用受约束；而这些边界是"干净的、可重建的状态快照"。因此无需定时器中断（开销大，且在任意点打断会破坏 verifier 假设），只要在这些位置做**协作式抢占**：JIT 编译器在每个 helper 调用点前插入预算检查，超预算者 yield，之后在**每核一个的 PeeR-kthread** 上恢复。粒度由"相邻 helper 调用间的指令间隔"上界决定，实测最大间隔为 Katran **484 条**、eTran **286 条**，基于迭代器的循环（Redis-KFlex 每轮发一个 kfunc）仅 **44 条**——足以支撑 µs 级抢占。

## 核心设计

### 1. 混合执行模型（图 3）
短任务走 softirq 快路径并在 FCFS 下跑完；超预算的任务 yield 到 continuation buffer，由本核的 PeeR-kthread 在晚些时候恢复。表面上像 `ksoftirqd`，但粒度是**单个 eBPF 调用**而非批次，且带有预算检查、控制流转移与两级调度。任务不跨核迁移。

### 2. JIT 插入的预算检查与 yield stub（§5.1，图 5）
每个 helper 调用点前插一小段序言：把**每核抢占标志**读进 `eax`（该寄存器本就会被 helper 覆写，故安全），置位则跳到该 site 专属 stub——把 `site_id` 写进 eBPF 不使用的 `r11`，再跳到共享 yield handler。handler 第一时间把 **11 个寄存器（88 B）+ 512 B 栈 + 程序上下文**连续写成 **600 字节的单次 `memcpy`**，再把控制权交还内核。由于下一跳是"helper 调用之前"，恢复时该 helper 恰好执行一次，helper 副作用因此是精确一次的。

**XDP 的上下文保存**（§5.1）最麻烦：`struct xdp_md` 只含包的起止指针，而包来自驱动的 buffer pool、**仅在当前 NAPI poll 周期内有效**。PeeR 把包重绑到引用计数管理的 `xdp_frame`（不拷贝数据，元数据放 headroom），返回新判决 **`XDP_YIELD`**；驱动按"包已消费"继续 poll，快路径不阻塞。恢复时从同一 buffer 重建包视图，完成后减引用计数归还。

### 3. 恢复时的指针重定位（§5.2，图 6）
隐患是：yield 时保存在栈上的指针指向**旧内核栈地址**，在 worker 上直接恢复会造成内存破坏；而 64 位值可能是指针也可能是整数，运行时无类型信息。PeeR **导出验证器的类型信息**：在 JIT 之前拦截 `PTR_TO_STACK`（由 `r10` 派生）与 `PTR_TO_CTX`（由 `r1` 派生）的追踪结果，在每个 helper site 生成 **patch descriptor**，恢复时按类型把各位置 rebase 到新基址（例中 `PTR_TO_CTX` 加 `+0x1000`、`PTR_TO_STACK` 减 `0x1000`，标量不动）。多控制流汇聚到同一 yield 点若类型不一致，采用**交集语义**：只有所有路径都同意才写入描述符——这是安全的，因为验证器强制被解引用的值类型一致，冲突指针必然已降级为标量。

### 4. CFI 安全的控制流转移（§5.2）
恢复需要间接跳转，而现代 CPU 的 IBT 要求间接跳转只能落在 `endbr64` 标记的合法入口，否则触发硬件异常。PeeR 为每个 yield site 在 JIT 时生成一个 trampoline：以 `endbr64` 开头，后接相对跳转到对应 helper 调用；trampoline 连续存放、地址按 `site_id` 索引。

### 5. RCU 指针安全（§5.3）
XDP 等 softirq hook 隐含处在 RCU 读临界区中，helper 返回的 map value 无需加锁即可解引用。若在持有这类指针时 yield，内核会退出保护段，其他程序可能更新甚至释放该对象，恢复后即 use-after-free。PeeR 用验证器对 `PTR_TO_MAP_VALUE`、`MEM_RCU` 的类型追踪与**活跃性分析**（值在最后一次解引用后即 dead，即使仍在栈上），只在**无 RCU 值活跃**的 site 注入检查。该限制很少生效——常见模式是"查到就立即解引用"，到下一个 helper 边界指针已 dead。持有 BPF spinlock 的区域不可能 yield（验证器禁止持锁调 helper），PeeR 查询 `active_locks` 后在那少数 kfunc 处不插检查。sleepable RCU 可彻底解除该限制，留作未来工作。

### 6. 两级调度（§7，表 2，图 7）
外层是 **sched_ext 作为宏调度器**（毫秒级）决定 PeeR-kthread 与普通进程之间怎么分 CPU；内层是运行在 kthread 里的**微调度器**（微秒级）决定下一个恢复哪个 continuation。
- **归因**：PeeR 导出每核 `runtime_event` 环形缓冲，每条记录含逻辑属主（进程/cgroup）、CPU、执行时长、完成或 yield 标志；用户态守护进程异步聚合成每应用 CPU 用量，闭环反馈给 sched_ext——超配额就降低该 kthread 的调度机会。
- **预算**：`set_budget()` 配置抢占量子（默认 **5 µs**）。调度器每个量子推进一次每核 epoch 计数器，程序开始执行时记录当前 epoch，每个 helper 点比较 epoch 是否变化，变化则 yield。这是"量化的预算执行"，避免读精确时钟。
- **顺序**：`enqueue()` / `requeue()` 两个回调返回优先级（数值小者先跑），相同优先级用序号保 FIFO。Fig. 7 给出 SRPT 实现：首次入队用应用提供的剩余工作量估计作优先级，再次被抢占时减去已执行时间。工作量的估计对这批负载是可行的——程序本来就要解析请求来分派，可从请求类型（扫描范围、事务类别）导出 hint。

## 关键证据

测试床（§8）：两台服务器（应用 + 客户端）各 28 核 Xeon Gold 5420+、256 GB RAM、Mellanox **ConnectX-7 400 Gbps**，经 **Intel Tofino 2** 交换机互联；Ubuntu 24.04 + Linux 6.16（PeeR 修改版），关闭超线程、自适应中断合并、IOMMU。调度器在 Meta 的 **scx_layered** 上扩展。实现约 **5,000 行** C。压测用 open-loop Poisson 到达的 `loadgen`（UDP/TCP），并用 NIC flow steering 均匀分发。

- **应用内抢占（§8.1.1，图 8）**：Redis-KFlex 在 99.5%/0.5% 点查/扫描混合下，GET 的 p99 比默认 eBPF 降低 **19.8×**，吞吐比用户态 KeyDB 高 **3.77×**、比默认 eBPF 高 **10.3%**（抢占长扫描让接收队列保持被抽干，避免填满后丢包）；1000 krps 以下扫描之间也不再互相阻塞。Memcached（50/50、0.2 µs / 30 µs）GET p99 降 **4.5×**，KFlex 吞吐比用户态高 **3.46×**，但此处 PeeR 总吞吐略低于默认 eBPF——混合更均衡、查询更短时队列堆积较轻，抢占开销换不回减少丢包的收益（作者如实报告）。**cpumap 基线**证明"应用自己分块"不够：1.5 Mrps 时 GET p99 为 **403 µs**（默认 eBPF 581 µs、PeeR **31 µs**），且最先饱和（3.1 Mrps），近饱和时扫描 p99 达 **350 ms** 而 PeeR 为 **4 ms**。峰值口径：Redis 3.6 Mrps = **9 Mpps / 12 Gbps**，Memcached 1.5 Mrps = 3.0 Mpps / 3.1 Gbps。
- **策略表达力（§8.1.2，图 9–10）**：以 echo server 模拟 TPC-C 五类事务（Payment 5.7 µs 占 44%、OrderStatus 6 µs 4%、NewOrder 20 µs 44%、Delivery 88 µs 4%、StockLevel 100 µs 4%）。300 krps 下 SRPT 的平均延迟比无抢占基线低 **3×**；短事务（Payment）在全负载区间都受益，长事务（StockLevel）在 300 krps 以下与基线持平——即"不饿死长请求"。
- **共置隔离（§8.2，图 11）**：50/50 公平共享下，无 PeeR 时 BMC 使批处理作业只能拿到公平份额的 **30.9%**，Memcached 场景下批处理 CPU 直接崩塌到 **7%**；有 PeeR 后批作业守住份额。加权分配（Redis-KFlex 的批作业目标从 0% 扫到 75%）下 PeeR 的跟踪误差在 **6%** 以内。
- **开销（§8.3，图 12–14）**：一次抢占-恢复总成本 **247 ns**——抢占 77 ns（读 sched_ext 标志的 L1 miss 17 ns + 检查/跳转/存状态 60 ns），恢复 170 ns（批量唤醒摊薄后 kthread 激活 46 ns + DSQ 选任务 80 ns + 恢复上下文 44 ns）。常驻开销（序言预算检查）每 helper 调用 **1 个周期**，调度器正在写标志时 **2 个周期**。预算扫描：XDP echo（5 µs 请求、均匀负载）在 500 ns 预算下饱和于 **275 krps**，10 µs 预算下无需抢占、达 **330 krps**（与无抢占基线持平）；bimodal（95% 0.5 µs + 5% 100 µs，20 krps）下短请求 p99 随预算呈 **U 形**：500 ns–1 µs 因频繁抢占升至 110–190 µs，**2 µs 时最优为 31 µs**，200 µs 时因队头阻塞回升到 565 µs。
- **诚实的代价项**：点查/扫描负载中扫描的 p99.9 低负载时与基线相当（946 vs 924 µs @1 Mrps），近饱和升到 **2.3×**（5952 vs 2562 µs @3.1 Mrps）；TPC-C 的 StockLevel p99.9 高 **1.5–1.7×**，而 SRPT 把代价集中到最长类、同时改善次长类（Delivery p99.9 在 SRPT 下 **1145 µs**，无抢占基线 **2042 µs**）。

## 隐含假设与批判性分析

1. **协作式抢占把正确性负担转嫁给了应用作者**。§6 明确写出 PeeR "允许 eBPF 调用之间交错"：程序可能读到 map 条目、yield、恢复后值已变；原本在 softirq 中隐含"原子"的既有程序必须显式加锁，per-core 完成顺序也不再保证。作者把这处理为"既有可抢占上下文的程序本来就要这样做"，但这是一次**语义破坏性变更**：论文没给出"多少现存 eBPF 程序会因此产生竞态"的测量或检测工具。对以 safety 为核心卖点的 eBPF 生态，这是最实质的风险。
2. **只实现了 native XDP，其余 hook 仅做"设计时审计"**。表 3 把兼容性列为兼容/需改/不兼容，并声明 PeeR "不在运行时检查 hook"——它只为自己事先审计过的 hook 构建，tc、LWT、netfilter、XRP 均列为未来工作。所有结论都建立在单一 hook 上，且每条 hook 都要人工论证三个条件（输入存活、调用方不急需结果、调用方不持锁），扩展到 `tc` 或存储路径（需 sleepable 语义）的成本不可低估。
3. **抢占粒度受"helper 间隔"约束，而最坏情况恰恰在纯计算循环里**。作者自己指出 XRP 的数据块扫描是约 100 条指令的循环体、最多迭代 2,000 次**且中间没有 helper 调用**。这意味着在最需要抢占的 CPU-bound 长循环中，PeeR 只能在循环之间等待 helper——若循环体内无调用，抢占粒度退化为整个循环。表 1 报告的是"最大间隔"（484/286/44 条指令），但**没有报告间隔的分布尾部**，而 p99 延迟正是由最坏间隔决定的。对纯计算型 eBPF 程序（论文 §9 期望的 file-serving 等）这个约束更紧。
4. **预算参数需要按负载调，且论文没有给出自动调节机制**。图 14 的 U 形曲线说明最优预算随负载而变（本例 2 µs），而默认值是 5 µs；500 ns 与 200 µs 两端都显著劣化（275 vs 330 krps；31 µs vs 565 µs）。"操作者可调"是诚实的，但把调参负担交给了运维，而论文的评估在每个场景都用了合适的固定预算。
5. **`XDP_YIELD` 是新增的判决值，需要驱动配合**。这是对内核 ABI 的实质修改（虽然论文声明开源）。`XDP_YIELD` 的语义是"包已被消费但结果未定"，因此**丢包/转发/重定向的实际动作被推迟**；在 PeeR-kthread 落后于到达速率时，帧引用计数会持续累积，而论文没有给出这种积压下的内存占用上界或背压行为。评估中 Redis 峰值 9 Mpps，若持续 yield，pending frame 的数量与 pool 耗尽风险未被量化。
6. **评估负载以 KV 点查/扫描为主，共置场景只有一个批处理作业，且"替代内核绕过"的主张证据不足**。TPC-C 是用 echo server 按事务时长**合成**的，不是真实 OLTP 栈；多租户实验都是"一个 LC + 一个 CPU-bound BE"，没有多 LC 竞争、没有 cgroup 层级，也未与 ghOSt/Syrup 直接对比（§10 只做定性区分）；`runtime_event` 由守护进程异步聚合，聚合延迟对公平性收敛的影响未测量。§9 进一步主张 eBPF + sched_ext 可替代 Shinjuku/Shenango 的用户态抢占，但 [[SBB-OSDI26]] 那类工作已能 48 核 9.7 MRPS，而 PeeR 只到 28 核、最高约 3.6 Mrps，该主张目前仍属愿景。

## 关联脉络

- **被改造的执行模型与既有退让机制**：`ksoftirqd`、eBPF timer、workqueue、XDP `cpumap` redirect（本文的"无内核改动"基线，证明应用自解只能搬移阻塞）。见 [[eBPF]]、[[Linux]]。
- **依赖 fast path 的真实系统**：KFlex / Redis-KFlex（本文主要实验载体）、BMC、DINT、eTran、XRP、Electrode、Katran、Cilium——它们的共同痛点正是本文量化的队头阻塞与归因缺失。
- **协作式/编译插桩抢占的同族工作**：Wasmtime 的 epoch 检查、Go 1.14 的信号抢占、Concord（轮询 cache line）、Compiler Interrupts、TinyQuanta，以及"协作 + 定时器兜底"的混合设计（[52]，PeeR 明确拒绝：定时器可能在 helper 之间打断，那里没有干净状态）。用户态侧低开销抢占见 [[SBB-OSDI26]]。
- **可编程调度框架**：sched_ext / `scx_layered`（本文集成点）、ghOSt、Syrup、FlexNet。PeeR 的定位是把**被调度对象**从线程/包变成内核内的 eBPF 调用。
- **同批次与相邻批次**：[[SBB-OSDI26]]（用户态网络运行时的去中心化调度，与 PeeR 构成"µs 级调度该在内核还是用户态裁决"的对照）、[[Rakaia-OSDI26]]（内核内 TCP RPC 调度）、[[Arca-OSDI26]]（续体中心计算，与 PeeR 的 continuation buffer 在抽象上同源）。论文引用的 SchedBPF（[46]，面向周期性 eBPF 程序的可抢占调度）与 PeeR 的事件驱动 softirq 场景互补，但文中未给出两者的量化对比。
