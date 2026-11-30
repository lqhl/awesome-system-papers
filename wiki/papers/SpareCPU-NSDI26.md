---
type: paper
title: "HarvestContainers：容器系统中安全收割空闲 CPU 核"
full_title: "Harvesting Spare CPU Resources in Container Systems"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-hall.pdf]]"
source_md: "[[nsdi2026-hall.md]]"
tags: [cpu-harvesting, tail-latency, performance-isolation, interrupt-interference, kernel-module, kubernetes]
updated: 2026-11-30
---

# HarvestContainers：容器系统中安全收割空闲 CPU 核

> **原题**：Harvesting Spare CPU Resources in Container Systems

## 核心问题与洞察

延迟敏感服务在容器平台里必然被 over-provision：为了守住 P99，容器按峰值需求配置核数，而真实利用率只有峰值的一小部分。论文的出发点是一张 5 ms 粒度的测量（§1，图 1）：一个 MySQL 容器平均用 4 核、峰值 8 核，**在毫秒尺度上核的占用反复落到 0**——空闲不是「平均意义上有富余」，而是**短暂、反复、可被精确捕捉的窗口**。要利用它，重分配必须在**微秒级**完成。

既有资源控制全部做不到这一点，作者用实验逐个否掉（§2）：

- **cgroups shares/quota**：它按时间片而非整核切分。给 MySQL 容器 8/9 shares 时吞吐容器吃满所有核，MySQL P99 高出 standalone **250%**；改用 6/8 quota 仍有 **225%**；两者合用最好也只能压到 **19%**（§2.1，图 2）。结论是：**任何 shares/quota 组合都无法同时提高利用率和守住尾延迟**。
- **实时调度类**：`SCHED_FIFO`/`SCHED_RR` 要求应用自己优雅让出，云平台不能假设容器实时感知；`SCHED_DEADLINE` 禁止 fork，直接排除了容器（§2.1）。
- **编排层**：Kubernetes 的 requests/limits 映射到 shares/quota，因此继承上面所有缺陷；Guaranteed QoS 能给独占核，但那些核**在空闲时也无法共享**（§2.2）。

第二个、也是本文独有的观察：**中断处理是容器系统特有的干扰源**（§2.3，表 1）。容器网络每个包要穿过一对虚拟网卡与网桥，每穿越一次触发一次软中断，因此**中断量可达裸机 NIC 的 3 倍**；而 CPU 调度器对中断完全不可见——核在手处理中断时，从调度器视角仍是 idle。实测中断干扰让 Memcached P99 从 49.1 µs 涨到 65.5 µs（**+33%**）、MySQL 411→501 µs（**+22%**）、Xapian 2.8→3.4 ms（**+21%**）。既有的 RSS/RPS/`irqbalance`/RFS/FlowDirector 都是为裸机吞吐服务的，跨不过容器的 veth，也不区分哪个容器延迟敏感。

**核心洞察（§1、§3.3）**：不要去「模拟一个好调度器」，而是**让延迟敏感容器（Primary）表现得像独占整机**。做法是永远留一批空闲核当 **Buffer**，Primary 线程一就绪就能立刻落上去、且落在缓存热的核上；Buffer 之外的空闲核才作为 **Harvest** 给吞吐型容器（Secondary）。于是问题被压缩成一个可控的量：**Buffer 该留多大**。留多了浪费，留少了破 SLO，而这个量随负载变化——所以必须在线、无剖析地估出来。

估计的抓手是 **ACBF（All-Cores Busy Fraction）**：在采样窗口内，「Primary 的全部核同时忙」的时间占比，本质上刻画突发性。实测 ACBF 随 RPS 单调上升（图 3：Xapian 在 4k RPS 时 0.13、2k 时 0.01），因此它是一个可在线测量的突发性代理。围绕它设计**观察期/收割期**两态机制，就把「离线剖析」换成了「周期性重新标定」。

## 核心设计

四个操作（§3.1）：**Monitor / Balance / Actuate / Listen**。

**Monitor（§3.2、§4）**：在**内核模块**里做，直接调 `idle_cpu()` 取核状态、读 `kernel_cpustat` 推断中断占用。理由很硬：`/proc` 每次查询是毫秒级（按需生成 + 系统调用切换），而窗口是微秒级。模块钉在一个专用核上跑，核状态变化检测做到 **60 ns 以内**。这一层是本文「非侵入」主张的技术基础——不需要改应用、不需要改内核源码。

**Buffer 定尺与 CHW（§3.3，图 4）**：Primary 启动先进**观察期**（默认 **60 s**），期间禁止收割，只采样 ACBF，得到一个区间 `[ACBF_Low, ACBF_High]`，称为 **Current Harvest Window（CHW）**。之后进收割期：
- `ACBF_Current > ACBF_High` → 判定 waxing，Buffer **+1 核**；
- 落在窗口内 → 继续采样 **10 s** 建立置信，暂不动；
- `ACBF_Current < ACBF_Low` → 判定 waning，**立即**缩 Buffer。
Buffer 加到上限仍越界，则关闭收割、重新进观察期标定新 CHW。Buffer 增减是**秒级**的低频动作，Harvest 核的回收与再分配是**微秒级**的高频动作——两个时间尺度被有意分开。

**核的挑选（§3.3、§4）**：Buffer 优先给「最近被 Primary 用过」的核（保热缓存），其次给中断最少的核；Harvest 优先给**中断最重**的核，把干扰主动推向 Secondary。

**Actuate 与 Two-Phase Affinity（§4）**：朴素做法是改容器亲和性，但 `sched_setaffinity()` 不会立刻迁移线程，要等调度器下一次 rebalance，**毫秒级**——窗口早过了。2PA 把迁移拆两步：Phase 1 把某个 Secondary 线程的亲和性**单独钉到一个新 Harvest 核**（从原核移除，Linux 会立即迁移），Phase 2 再把它的「真实」亲和性恢复成整个 Harvest 集合，让调度器后续自行均衡。完成一次重分配 **30 µs**。

**中断治理（§3.5）**：三步——把中断 affinitize 到一个与 Primary 不重叠的系统保留核集（保证中断总有地方跑）；Harvest 集合变化时用 `irq_set_affinity()` 让 Secondary 的中断也跟着伸缩；若 Primary 与 Secondary 共享单张 NIC，则退化为「把重中断核标成 Harvest」这一软隔离。

**Listen（§3.6、§4）**：每台机器一个 userspace agent，向编排器上报可用独占核数与可收割余量；作者实现了一个 Kubernetes 自定义 scheduler 与 **Harvest QoS class**，容器声明「类型（Primary/Secondary）、总核数、最多可共享几核」。Listen 与 Kubernetes 解耦，任何编排器都能接。

实现共 **3,004 行 C**（内核模块 + 用户态 daemon），通过共享内存交换控制信号与统计。

## 关键证据

平台（§5.2）：CloudLab 双路 16 核 Xeon Gold 6142 / 384 GB / 10 GbE，**关闭 c-states、p-states、turbo 与 SMT**，频率锁 2.6 GHz，尽量限制在同一 NUMA。Primary 各配 8 核：Memcached（mutilate + Facebook trace）、MySQL（YCSB Zipfian 只读范围扫描，15×250 B）、Xapian（TailBench，15 GB 维基语料），standalone P99 分别为 **96 µs / 715 µs / 2.9 ms**（表 2）。Secondary 为 CPUBully（合成满载）、x264、Dedup（表 3）。

- **主结果（§5.3，图 5）**：三种 Primary 在低/中/高 RPS 下，收割期间 P99 保持在 standalone 的 **4% 以内**，同时 CPUBully 平均拿到 **0.2–6 核**；负载越低、Buffer 越小、收割越多。摘要的「最多收割 **75%** 未用核」即由此而来。
- **动态 vs 静态 Buffer（§5.4，图 6）**：静态按峰值定尺时，负载下降后仍占着大量 Buffer，收割量最多差 **260%**。这是 CHW 机制的核心价值证据。
- **2PA vs cpuset（图 7）**：Memcached 80k RPS 下两者都能守住 P99，但 cpuset 只收回 **0.1 核**（迁移要几毫秒，窗口已过），2PA 收回 **2.4 核**。
- **中断屏蔽（§5.5，图 8）**：用同时吃 CPU 与发网络包的 NetworkBully 施压，不屏蔽时 P99 最多膨胀 **41%**；开启屏蔽后 P99 回到 4% 以内，且**收割核数几乎不变**——说明屏蔽不是靠多留 Buffer 换来的。
- **多 Primary/Secondary 共存（§5.6，图 9）**：MySQL + Xapian 与 x264 + Dedup 同机，两个 Secondary 合计拿到约 **50%** 的空闲核，两个 Primary 均在 SLO 内。
- **对比 cgroups（§5.7，图 10）**：高负载下 cgroups 无法守住 P99；低负载下为了守时延必须下硬 quota，收割趋近于 0。
- **对比 SmartHarvest（§5.8，图 11、图 12）**：因闭源，作者用「把 2PA 换成 cpuset」做仿真替代。Buffer 设为 4–5 核时模拟版 P99 超基线最多 **14%**，且只收到 **0.2 核**；要守住 SLO 需把 8 核里的 **6 核**留作 Buffer，等于收不到东西。其在线学习器还会因一个瞬态尖峰把需求高估到 8 核，导致**下个窗口完全无法收割**；同区间 HarvestContainers 多收 **30%**。

## 隐含假设与批判性分析

1. **「4% 以内」是在一个被净化的实验环境里得到的**。关闭 turbo、SMT、c-states/p-states、锁频、同 NUMA、负载生成器与目标同机——这消掉了真实集群里最常见的两类抖动（SMT 兄弟核争抢与频率漂移）。生产环境里这两个因素会直接吃掉 4% 的余量，论文没有做「开启 SMT / 允许 turbo」的对照。
2. **Primary 的核数是人工离线定的**。8 核是作者「经验证」得出的、峰值下满足 SLO 的最小配置（§5.2）。整套机制只回答「空闲核怎么分」，不回答「Primary 该配几核」；把这两件事混在一起时，Buffer 与 Provision 的边界会变得模糊。
3. **「75%」的分母是可收割的空间，不是总算力**。低 RPS 时未用核本来就多，75% 变得容易；论文最有信息量的数字其实是图 5 的「0.2–6 核」与多 Primary 场景的 50%，而不是这个百分比。
4. **中断隔离依赖特权与全局视图**。affinitize 所有中断、写 `irq_set_affinity()` 都需要 root 级控制，而且会与设备插件、SR-IOV、DPDK 轮询模式、以及云厂商自身的中断策略冲突。§3.5 的「保证一批核专门处理中断」在多租户共享 NIC 的环境里未必可行。
5. **2PA 是侵入式的**。它直接改写 Secondary 线程的亲和性，绕过了调度器的意图；如果 Secondary 自己也设亲和性（MPI、数据库线程池、绑核优化的推理引擎），两者会互相破坏。论文没有讨论这种冲突，也没有测 Secondary 侧的稳定性。
6. **观察期是一段「必须放弃收割」的时间**。60 s 观察 + 每次越界重标定，意味着负载频繁切换时收割率会周期性归零。作者称成本可在 Primary 生命周期内摊销（§3.7），但没有给出 churn 型负载（如 serverless 或短生命周期容器）下的实测。
7. **只做 CPU 与中断**。页缓存、LLC、内存带宽、NUMA 远端访问都没有隔离，论文把这一点列为「可与 CAT 之类机制并存」（§3.7）——但在共享 LLC 的场景里，Secondary 的 streaming 访问会先把 Primary 的缓存挤掉，而本文的「暖缓存优先」策略恰恰假设缓存能留住。
8. **Secondary 侧只有吞吐指标，没有 SLO**。评价是「progress 相对 standalone」，没有公平性、没有尾延迟、也没有多 Secondary 之间的干扰测量。收割策略在最坏情况下可以让某个 Secondary 长期拿到 0 核。
9. **单一服务器、无跨机验证**。所有实验在同一台机器上、负载生成器同机；没有集群级调度的效果评估，也没有节点失效、cgroup 层级变动、容器迁移下的行为。

## 关联脉络

- **性能隔离谱系**：PerfIso（裸机 + Windows 机制 + 离线剖析 + 静态 Buffer）、SmartHarvest（VM + hypervisor 改造 + 在线学习）、Caladan / Shenango / Arachne（自定义线程库、需改应用）、HardHarvest（硬件支持）。本文的定位是「**不改 OS、不改应用，用内核模块 + 启发式**」，介于 syscall 方案（太慢）与 OS 改造方案（太重）之间。判据很清楚：**能否在微秒级重分配整核**。
- **同批工作的对照**：[[Uber-Failover-NSDI26]] 也在做超卖，但时间尺度是小时级 failover 事件与机群级缓冲池，靠 cgroups 分级 + QoS 驱逐兜底；本文是微秒级、单机内的核粒度。两者的保护对象一致（延迟敏感服务），失效边界完全不同——把它们叠起来恰好覆盖「慢变容量规划 + 快变核收割」两个尺度。
- **平台侧的互补**：[[WasmServerless-NSDI26]] 通过提高共享粒度降低 keep-alive 浪费，本文通过收割空闲核降低预留浪费；一个减少「需要被预留的量」，一个回收「已预留但没用上的量」。
- **技术归属**：属于 [[Kernel-Scheduling]] 里「调度器旁路/协作」这条线——不与 CFS 对抗，而是在它之上补一层 Buffer/Harvest 的核集合划分。内核态观测部分与 [[eBPF]] 的思路相同（避免 `/proc` 的毫秒级开销），但本文为了 ns 级判定选择了硬模块而非探针程序；`idle_cpu()` + `kernel_cpustat` 这个组合也是 [[Memory-Observability]] 类工作可以直接借用的低开销信号源。
- **可迁移的判据**：本文最值得复用的一条是「**先测量干扰的真实来源，再决定隔离什么**」——中断这条线索完全来自容器网络栈的实测（3× 中断量、+33% P99），而不是从隔离机制出发的推演。同样的问法可以拿去审 [[Cloud-Production-Operations]] 里任何声称性能隔离的系统：它到底隔离了哪几种干扰，剩下的那些凭什么不算。
