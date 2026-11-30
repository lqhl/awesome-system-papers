---
type: paper
title: SBB：用 User Interrupt 消除用户态网络运行时中的三处集中式瓶颈
full_title: "SBB: Eliminating Centralized Bottlenecks in Userspace Network Runtime"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-hu-kang.pdf]]"
source_md: "[[osdi26-hu-kang.md]]"
tags: [userspace-networking, dpdk, user-interrupt, load-balancing, tail-latency]
updated: 2026-11-30
---

# SBB：用 User Interrupt 消除用户态网络运行时中的三处集中式瓶颈

> **原题**：SBB: Eliminating Centralized Bottlenecks in Userspace Network Runtime

## 核心问题与洞察

µs 级用户态网络运行时必须做三类调度（§2.1）：**请求抢占**（避免长请求队头阻塞短请求）、**CPU 分配**（LC/BE 应用共置时刻度级回收与夺回核）、**请求负载均衡**（做到 work conservation）。三类调度在既有系统里都依赖一个**独立的集中式实体**（图 1）：抢占用中央定时器周期性向所有 worker 发信号（Shinjuku 用虚拟化辅助 IPI、Concord 用编译器插桩、Libpreemptible/Aspen-KB 用 userspace IPI）；CPU 分配用中央 monitor 轮询各 worker 的 NIC 队列（Caladan 的 iokernel、Shenango）；负载均衡用一个专用 dispatcher 线程轮询单一 NIC 队列再分发给空闲 worker。worker 数增加时这些实体必然成为瓶颈。

作者的实测把三种瓶颈分别钉死（§2.3.2，图 3）：**中央定时器**——Shinjuku 的 worker 超过 16 个后吞吐停止增长甚至下降，因为多个 worker 同时需要抢占时定时器无法在 5 µs 间隔内发完 IPI；**中央 monitor**——真实 on-off 模式（每 1 ms 切相位）、SLO 为 p99.9 < 50 µs 时，Caladan 的 iokernel 在 10 µs 调度间隔内来不及把核还给 LC 任务；**中央 dispatcher**——即使 Shinjuku 把单包处理优化到 **200 ns**，只要所有包都过 dispatcher，系统上限就是 1/200 ns = **5 MRPS**（"河道最窄处决定总流量"）。

更关键的是，作者否证了两条被广泛接受的"应对办法"（§2.3.2）：(1) **多 dispatcher 不解决问题**——把 worker 分成每组 12 个并各配一个 dispatcher 后，组间又出现负载不均，组数增加时吞吐**平均反而下降**（图 3d）；(2) **增加核来从事 UIPI 也不解决问题**——user IPI 的发送速率有与核数无关的上限（受单一 NUMA 约束），加核作 sender 仍无法扩展（图 3e）。

**核心洞察**（§3.2）：前两类瓶颈的根因是**缺少合适的硬件能力**。抢占缺的是"不必陷入内核的定时器"；CPU 分配缺的是"轮询与多应用共置的根本冲突"——轮询的语义是"只有正在核上跑才能发现包到了"，一旦被调度出去就彻底失明，于是必需一个外部实体替你看着 NIC。作者把 **UINTR 当作设备中断通路**：把 LAPIC 定时器中断与 NIC 中断都以用户态中断形式投递到 userspace 处理器。作者明确指出这**在 Intel 手册里没有文档记载**，前人对 UINTR 的使用几乎全是 UIPI（核间），SBB 是第一个把它用于 NIC 与定时器通知的（§4.2）。由于每个核自己定时、自己感知包到达，"谁来做中央调度"这个问题就消失了。

**第三个洞察在策略侧**（§3.3）：去中心化负载均衡之所以表现差，不是结构性的，而是因为既有方案只用 RSS + task stealing 应对**两种不同成因**的失衡：RSS 的随机流映射同时会造成**临时失衡**（单条流突发）与**持久失衡**（某些核分到的流太多）。task stealing 只对前者有效，对后者会造成持续、过量的缓存一致性流量。作者的仿真（图 4）给出了机制证据：在 95% 负载下，被偷过的任务占比很高且平均被偷次数多，而这些任务**集中在少数几条流上**——正是持久失衡。用"task stealing 处理临时失衡 + flow migration 处理持久失衡"的两级策略后，分散式方案的性能与集中式最优近似 JBSQ(2) 几乎持平（图 4a）。

## 核心设计

### 1. 纯去中心化架构（§4.1，图 5）
每个 worker 线程绑定一个核，拥有**私有的本地队列、本地定时器、以及 NIC 上专属的一组 Rx/Tx 队列**；全局不存在跨 worker 共享的组件。流程为：包经 RSS 进入某个 Rx 队列 → 触发该 worker 的用户态 NIC 中断 → worker 把包搬进本地队列并处理 → 经 Tx 发出；本地定时器跟踪每包处理时间，超时则触发定时器中断、保存上下文、重新入队、处理下一个；空闲时先尝试 task stealing 或 flow migration，仍无包就把核让给共置应用。

### 2. NIC UINTR：把设备中断送进用户态（§4.2）
UINTR 的两个前提条件里，第一个（中断向量与 `UINV` 匹配）在初始化时读 NIC 队列的向量即可满足；第二个（`PIR` 非零）才是真难点：`PIR` 位在第一次 UINTR 处理周期就被清空，硬件又不提供低开销的用户态重写手段——要么给自己发 SENDUIPI（等于发 IPI），要么陷入内核改 `PIR`，两条路都毁掉内核绕过的收益。作者采用 Aeolia 的办法：初始化时用一个系统调用把 **UPID 映射进用户进程地址空间**，此后应用可在每次处理完 NIC 中断后自行重写 `PIR` 重新武装。

核心机制是**惰性切换**：若 LC 任务正跑在该核上，中断直接投递给用户态处理器，开销接近轮询；若 LC 任务没在跑，中断向量**不匹配 `UINV`**，于是按传统内核中断处理——SBB 为每个 NIC 队列注册了自定义内核处理器，此时唤醒 LC 任务并调用调度器。这正好补上了"轮询在被调度出去后失明"的缺口，而且不需要中央 monitor 存在。

**中断风暴**通过 NIC 的 automask 能力规避（§4.4）：SBB 只在需要收包的那一步 unmask NIC 中断，其余阶段保持 masked（图 6），与中断抑制（interrupt moderation）思路类似。

### 3. 定时器 UINTR：每核自抢占（§4.3）
LAPIC 定时器天然满足"无外部依赖 + 高精度"，但传统路径（Linux `setitimer`）因用户/内核多次切换总开销约 **3 µs**，比现有几种机制都差（表 4）。SBB 让每个 worker 把 LAPIC 定时器配成**与 NIC 中断相同的向量**（即 `UINV`），于是定时器中断直接跳到用户态处理器。每次处理请求前武装一个一次性定时器；请求在片内完成就为下一个重置。编程只需写两个已映射到用户态的寄存器（`APIC_LVTT`、`APIC_TMICT`），实测仅 **50 个周期**。

### 4. 两类 UINTR 共存（§4.4，图 6）——本文最巧的一处工程
Intel 不提供区分中断源的手段：一个核只有一组 UINTR 寄存器（`UIHANDLER`、`UINV`），所有 UINTR 都跳到同一地址；`stui`/`ctui` 只能整体启停。SBB 的解法基于两点观察：(1) 现代 NIC（E810、ConnectX-5）触发中断后会自动禁用直到用户重新武装；(2) 两类中断的活跃期可以做到**不重叠**。于是按"上半部/下半部"把包处理流程细分：NIC 中断处理器只置 pending 标志立即返回，后续出队、协议解析、应用处理、回包都由 worker 线程执行；只在**应用层执行**期间开启定时器 UINTR（请求间的差异主要就在应用层耗时），其余阶段开启 NIC UINTR。任一时刻只有一个中断源可能活跃，于是"识别来源"退化成"知道自己在哪个阶段"。

### 5. 两级负载均衡（§4.5）
- **flow migration**（§4.5.1）：利用商用 NIC 的 flow director 直接为匹配 5 元组的流安装转向规则，规则安装成本约 **10 µs**，适合低频使用。worker 有 Light / Busy / Overloaded 三态，状态跃迁需**连续三轮**满足水位以避免突发抖动误判。进入 Overloaded 后，worker 发布下一个待处理包的流标识，其他 worker 可直接迁移整条流。
- **增强的 task stealing**（§4.5.2）：基线是容量 64 的 FIFO 队列（对齐 DPDK 的 64 包批收），每队列一把锁。五项优化：**O1** 队列前 16 项为 owner 独占块，对 stealer 不可见因而无需加锁（低负载时整批都落在块内，彻底避免偷取）；**O2** 偷到的请求直接处理、不再入自己的队列，消除重复被偷；**O3** 批量出队/批量偷（一次锁一批 16，偷一半）；**O4** stealer 用 try-lock，失败立刻换下一个受害者而不自旋；**O5** 局部性感知的受害者选择——从上一轮偷成功的对象开始扫描，并让每个 worker 的初始扫描起点不同，减少多个 stealer 撞同一队列。

## 关键证据

测试床（§6.1）：RFC 2544 双机直连。服务器 2 个 NUMA、每 NUMA 64 核 Xeon Platinum 8592 @1.9 GHz（关闭 TurboBoost、idle state、调频、THP）；客户端 144 核 Xeon 6780E @3.0 GHz；两侧均为 **100 Gbps Intel E810**。Caladan 因在 Intel 网卡上性能退化而按其官方建议改用 ConnectX-5。实现规模：内核补丁 **2,095 行**（基于 Linux 6.12.20）、运行时 **4,343 行**（基于 DPDK 25.07.0）、压测客户端 2,067 行。

- **低离散负载（§6.2，图 8a）**：Fixed(1) 下在 p99.9 slowdown **50×** 的 SLO 内可持续 **9.7 MRPS**，比 TQ、Concord、Shinjuku 高 **90% 以上**——因为不存在中央 dispatcher 的 5 MRPS 天花板。
- **高离散负载（图 8b–c）**：High-Bimodal 达 **260 KRPS**（超出基线 30% 以上），Extreme-Bimodal 达 **3.4 MRPS**（提升 40% 以上）；16 核规模下即已领先，说明收益不只来自扩展性。
- **真实应用（图 8d–e）**：RocksDB（内存态、关闭日志）轻尾与重尾模式下同 SLO 吞吐高 **20%–80%**。
- **共置与 CPU 效率（§6.3，图 9）**：Memcached（LC）+ swaptions（BE）各 16 线程，p99.9 < 100 µs 下 SBB 比两个 Caladan 变体分别高 **28%** 与 **15%**；BE 侧利用率与 Caladan-DL 相当，但尾延迟最低——即同时拿到效率与延迟。Skyloft 仍被 5 MRPS 的 dispatcher 上限卡住。多 LC 共置（Memcached + 合成应用）同样成立（图 10）。
- **扩展性（§6.4，图 11）**：Fixed(1) 在同 SLO 下 16/32/48 worker 分别 **9.5 / 19 / 26.5 MRPS**，16→32 近乎线性翻倍，16→48 为 **2.8×**；High-Bimodal 从 260 到 520 KRPS（16→32，完美线性），Extreme-Bimodal 从 3.4 到 6.8 MRPS，48 核时仍比 32 核高 35% 以上。共置场景下 SBB 从 **8 到 16 MRPS** 扩展，Caladan 仅 6→10.2 且在 32 核后加核反而略降。作为对照，Shinjuku/Concord/TQ 从 16 到 32 核几乎无提升。摘要给出的总口径是 **1.7×–5.2×**。
- **拆解（§6.5，图 12，表 4）**：链路传播 9 µs、协议栈解析 0.3 µs、应用 1 µs 的基线下，UINTR 相比轮询多出 **0.45 µs** 通知延迟 + **0.04 µs** 协议栈开销（归因于中断带来的 cache 效应），合计 **0.49 µs，占端到端 4.7%**；在 ConnectX-5（基线 4.7 µs）上为 **8.1%**。传统内核中断的通知开销是 **3.4 µs**，是 UINTR 的 7 倍多。负载均衡消融：无均衡时 RSS 最重 worker 决定容量；朴素 task stealing 吞吐上升但**低负载下尾延迟反而更差**（无谓偷取引入同步开销）；增强版提升 **30%**；两级策略再进一步。

## 隐含假设与批判性分析

1. **UINTR 是 Sapphire Rapids 起才有的特性，且本文依赖一个未文档化的设备中断用法**。整个工作的地基是"把 NIC 中断与 LAPIC 定时器中断当成用户态中断投递"，这在 Intel SDM 中没有记载（作者自述，§1）。风险有三：可移植性为零——AMD、ARM 服务器与绝大多数公有云实例上不可用，而论文恰在 §7 用"适用于数据中心与公有云 VM"对比 SmartNIC 卸载方案；依赖未文档化行为意味着可能在下一代微码/固件里失效；`PIR` 需靠定制内核系统调用重新武装，进一步绑死内核版本。
2. **"消除集中式瓶颈"在 48 核以上并不成立，作者自己承认**（§7）。16→48 核只有 2.8×（而非 3×），归因于跨核通信（task stealing 与 flow migration）的同步开销。换言之，瓶颈从"一个看得见的中央实体"迁移成了"O(N) 的分布式协调摊薄"，这在 48 核已开始显现；论文给出的三条出路（卸载到 SmartNIC、改进 stealing 以满足 commutativity rule、用 Intel DLB）都还只是方向。考虑到评估只到 48 核而测试床有 128 核可用，"至少能扩到 64 核"是推测而非测量。
3. **两级策略的阈值全部硬编码且未做敏感性分析**。三态水位、连续三轮跃迁、owner 独占块 16 项、批大小 16、偷一半、flow 规则安装约 10 µs——均作为设计直接给出，没有任何扫描实验。而 flow migration 的收益高度依赖"持久失衡持续时间 > 规则安装成本"以及流粒度是否够粗；在**短连接为主**的负载（典型 HTTP/gRPC 短 RPC，一个连接只承载一个请求）中"流"与"请求"一一对应，flow migration 退化为"以 10 µs 迁移一个包"，第二级基本失效——而论文的四个合成负载与 RocksDB 都是长连接/固定服务时间模型。
4. **评估偏向合成负载，"真实应用"只有一个**。RocksDB 被配置为关闭日志、全内存态，恰好消除了它最典型的抖动来源（compaction、write stall）。真实重尾 RPC 服务往往有应用层排队与多阶段扇出，抢占时间片与水位的交互会复杂得多。
5. **NIC UINTR 的 4.7%（或 8.1%）开销与"中断优于轮询"的适用边界**。中断比轮询慢，作者以"50× slowdown 的 SLO 下 0.49 µs 可接受"辩护（§6.5）。但这只在**核被共享**时成立：不共享时轮询延迟严格更优。因此 SBB 做了一个**全局策略选择**——为 CPU 效率给所有请求路径增加约 0.5 µs；在延迟极敏感且长期饱和的服务里这笔固定税可能不划算，而论文没给出"何时退回纯轮询"的自适应机制。
6. **公平性与隔离性未讨论**。SBB 的 CPU 分配是"包到就抢占、空闲就让出"，没有配额、优先级或防饿死；多 LC 应用共置时（图 10）只看尾延迟，不看**应用间公平性**与互扰。Caladan 至少有一个全局视图可实施配额，纯去中心化的代价正是失去这个全局裁决者。
7. **基线公平性**：Caladan 被迫跑在不同网卡（ConnectX-5）、不同内核（5.15 vs SBB 的自定义 6.12）上，Shinjuku/Concord 跑在 Ubuntu 18.04 + kernel 4.4。作者声明"用户态运行时下这不影响结论"，但 200 ns 的 dispatcher 成本、中断开销等都强依赖内核与网卡，跨代比较的绝对数值应谨慎对待。

## 关联脉络

- **被对比的三类集中式设计**：Shinjuku（中央定时器 + 中央 dispatcher 的代表）、Concord（编译器插桩抢占）、Libpreemptible / Aspen-KB（userspace IPI 抢占）、TQ（尾部延迟优化的运行时）、Shenango 与 Caladan / Caladan-DL（中央 iokernel 做核分配，Caladan-DL 用 Delay Range 换效率）、Skyloft（共置与 CPU 分配）。见 [[Programmable-Data-Plane]]。
- **UINTR 生态**：Aeolia（UPID 映射到用户态重写 `PIR`，SBB 直接沿用）、xUI、Intel UINTR 内核补丁。SBB 的差异化在于**第一个把 UINTR 用于设备（NIC/定时器）通知并让两类中断共存**。
- **调度理论**：JBSQ(2) 作为集中式最优近似、Single queue 作为排队论最优（[[Linux]] 调度器与 [[FaaSnap]] 类 µs 级系统的共同背景）、commutativity rule（作者提出的未来改进方向）。
- **同批次工作**：[[PeeR-OSDI26]] 面对同一"µs 级调度该由谁裁决"问题，但答案是内核侧（eBPF + sched_ext）；[[Rakaia-OSDI26]] 关注内核内 TCP RPC 调度；[[UCCL-Tran-OSDI26]] 与 [[BALBOA-OSDI26]] 从传输层软件与可编程 NIC 硬件两侧逼近"把调度/协议逻辑放到最合适的层"——SBB 的立场很明确：留在商用硬件 + 内核补丁，不碰 SmartNIC（§7）。
