---
type: paper
title: vBOIDs：用粗粒度 BOID 抽象为容器重建 vCPU 式的调度稳定性
full_title: "vBOIDs: Taming Chaos via Coarse-grained Scheduling Abstraction for Containers"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-manakkal.pdf]]"
source_md: "[[osdi26-manakkal.md]]"
tags: [container-scheduling, cfs, load-balancing, locality, microservices, cgroups]
updated: 2026-11-30
---

# vBOIDs：用粗粒度 BOID 抽象为容器重建 vCPU 式的调度稳定性

> **原题**：vBOIDs: Taming Chaos via Coarse-grained Scheduling Abstraction for Containers

## 核心问题与洞察

高密度容器部署（Alibaba RunD 单节点 **2,500+** 容器、启动速率 **200+/s**；Junction 在 128 GB 节点上塞 **3,000+** kernel-bypass 实例，§2）里有一个反直觉现象：**「轻量」的容器性能反而比完整 VM 差 80% 以上**（§1）。原因是抽象层次断裂——容器把内部并发直接泄漏给宿主内核。DeathStarBench 的 Hotel Reservation（24 个微服务）容器化后产生 **500+** 个 host 可见进程/线程，而同等 VM 部署只有 **50** 个 vCPU。

作者做了同负载下的容器 vs MicroVM 对照（§2.1，图 1–3，表 1），结论很干净：

- **核内切换率两者相当**——那是由应用 I/O 阻塞/唤醒驱动的，即使 VM 里也有 VM Exit/Entry 把这些事件送到 vCPU；核内切换还保持 L1/L2 热度和 TLB 驻留，代价低。
- **跨核迁移率容器高一个数量级**，且随负载快速上升。每次迁移都要发 TLB shootdown（IPI）、失效 L1/L2、扰动 LLC、破坏分支预测与预取。
- Container(Default) 在 **1k RPS 就崩塌**，而 Container(Pinned) 与两种 Firecracker 配置都能撑过 **4k RPS**；关键细节是崩塌时**系统 CPU 利用率还不到 30%**——不是资源不够，是局部性被打光了。
- CPU 亲和性绑定能把容器迁移减少约 **60%**（1k RPS，图 3），延迟立刻稳定。

于是有了本文的命名现象：**scheduling chaos**——迁移率的小幅上升就会触发硬件局部性的崩溃，调度器搬线程的速度超过硬件重建局部性的速度。

**核心洞察**（§2.3）：要解耦的是「线程级执行粒度」与「宿主级迁移粒度」。VM 天然做对了（少量长寿 vCPU）但付出完整虚拟化代价；容器天然做错了。问题是：**能否让容器只向宿主暴露少量迁移稳定的单元，同时保留灵活性？**

作者还指出 cgroup 的 `cfs_quota_us` **不是**答案（§3）：它只做**时间**隔离，不做**空间**隔离。一个 quota=2.0 CPU 的容器可以合法地在 **100 核上跑 20 ms**（巨大突发）才被 throttle——这种突发恰恰破坏 cache 局部性并给邻居带来尾延迟；缩短 quota period 可以近似，但需按负载调参。

## 核心设计

### 1. BOID：容器级 vCPU（§4.1，图 4）
BOID（Bound Object Integrated Dispatch）是内核**一等调度实体**（`struct boid`），内部维护一张属于它的线程 runqueue，并强制**严格串行不变量**：无论排了多少线程，同一时刻最多一个在物理核上执行。于是：一个容器分到 N 个 BOID，最大并行度就是 N（等价于 N vCPU 的 VM）且**不需要**任何反应式带宽配额；公平性保留在两级——**容器间**按 cgroup 权重在 BOID 粒度按比例分配，**BOID 内**线程仍按标准 CFS vruntime 竞争。

实现上最漂亮的一点是**热路径零改动**：线程被加入 BOID 时（`boids_add_task`）只把 allowed-CPU 掩码限到 BOID 当前所在物理核，于是 `is_cpu_allowed()`（在 `select_task_rq_fair` 里被调用）**自动**完成边界强制（脚注 3）。

### 2. 层级负载跟踪与原子迁移（§4.2, §4.3.1）
BOID 的 `load_avg` 由成员线程的 PELT 信号**差分聚合**得到：每次线程 load 变化时把 delta 原子加到父 BOID 上（`atomic_long_add`），O(1) 且永远不需要遍历成员线程——这是「zero-cost hierarchical PELT」。负载均衡的搜索空间因此从 **O(T) 个线程压缩到 O(N) 个 BOID**（N ≪ T）。

迁移是**两阶段 lazy 协议**：均衡路径（`detach_tasks`）不搬线程，只对 `boid->new_cpu` 做一次原子 CAS；物理迁移推到上下文切换路径，在 `finish_task_switch` 里插 `boids_post_migrate` 钩子，线程被换入时检查 BOID 状态并更新自己的 `cfs_rq` 与 `current_cpu`。效果是 **BOID 从调度器视角原子地移动，线程异步增量跟上**——不需要同时持有多个核的 runqueue 锁。图 5 把这种集体移动称为「flock-like」。

三个防抖细节（算法 1）：
- **cache-hot 过滤**：BOID 在源核的驻留时间 `t_res` 小于阈值 θ（例如 **500 µs**）就跳过。
- **拓扑感知**：只在同 NUMA 节点或 BOID 的 preferred node 内迁移。
- **elephant 判定与委派**：若 `L(b) > θ_imbalance`（BOID 比整个不平衡缺口还重），迁移它只会**反转**不平衡引发 ping-pong。这不是简单跳过，而是被读作「容器内部有倾斜」的信号——若该 BOID 有 ≥2 个可运行线程且容器有 ≥2 个 BOID，就委派给容器内均衡器（算法 1 第 7–8 行）。

### 3. 容器内任务均衡（§4.3.2，算法 2）
默认按初始化/线程创建轮转分配，但线程阻塞与唤醒的差异会让负载漂移，破坏容器级的 work conservation。容器内均衡器把可运行任务从 elephant BOID 搬到最空的 BOID，条件是 `IB(E,S) > θ_imbalance` 且 `L(t) ≤ IB(E,S)`（避免搬过头）。关键是**重分配严格限制在容器自己的 BOID 集合内**，所以不会重新引入调度混沌。这也让 vBOIDs 在**宿主内核内**完成了 VM 需要 guest 调度器才能做的事。

### 4. 可调参数与运行时缩容（§5）
两组 per-cgroup 参数：`boids_migrate_cooldown`（防止快速交互时 BOID 在多核间弹跳）与 `boids_balance_cooldown`（避免对短时尖峰过度反应），默认都为 0。N 可通过写 cgroup 文件 `cpu.boids` 在**运行时**改变（重分配 BOID 数组 + RCU 重钉线程，无需重启容器）——N 从部署期常量变成可动态调优的运行时参数，即原地垂直扩缩容。

实现是 Linux 6.15 上约 **2,000 行**补丁，触及 `fair.c`、`pelt.c`、`cgroup.c`；`task_struct` 加一个指向 BOID 的指针并由 **RCU** 管理以保持热循环无锁。

## 关键证据

测试床：双路 Intel Xeon Gold 6430、64 GB DDR5、Micron 7450 NVMe（ext4），关超线程后 **64 物理核**（每 NUMA 节点 32），Ubuntu 22.04 + 自改 Linux 6.15.0；容器用 Docker，VM 用 Firecracker，BOID 数与 vCPU 数/分配核数严格对齐（§6）。负载用 wrk2（指数到达、20 线程、60 连接、跑 60 s）。基线五种：Container(Default)、Container(Pinned)、Firecracker(Default)、Firecracker(Pinned)、vBOIDs。

- **Hotel Reservation（图 1–3）**：Container(Default) 在 **1k RPS 前就饱和**；vBOIDs 稳到 **4k RPS**，吞吐高 **3× 以上**，与 Container(Pinned)、Firecracker(Pinned) 持平——**且不需任何手工绑核**。总体 CPU% 只有 Container(Default) 的 **40%**、Container(Pinned) 的 **80%**（表 1）。
- **Social Network（图 6–8，表 3）**：服务图更深、扇出更大、可运行线程更多。Container(Default) 在约 **2k RPS** 饱和；vBOIDs 与 Container(Pinned) 都撑到近 **5k RPS**，而两种 Firecracker 只到 **3k RPS**——这是论文里最有力的一条：**粗粒度内核抽象同时超过了手工绑核与 MicroVM**。1k RPS 时 vBOIDs 把迁移砍掉 **85%**。
- **Media Services（图 9–11）**：CPU 密集、RPC 少、快速 fork 大量短命线程。这里 vBOIDs 反而**主动多发跨核迁移**，性能与最快的非绑定配置持平并优于两种绑定配置——说明它不是一个只会「压制迁移」的机制，而是按负载需要调节迁移量。
- **稳定性（图 12、15）**：vBOIDs 在**每核** CPU 利用率上呈 VM 式的自然不均（可调度单元少），但在**整机总量**上呈容器式的平滑，没有 VM 的振荡。60 s 内只做约 **600 次 BOID 迁移**，而容器内细粒度任务重分配约 **16k 次**——两级分工被数据确认：全局稳定靠粗粒度放置，局部平滑靠容器内搬任务。多数核稳定聚在 50% 附近，无持久热点。
- **灵敏度（图 13）**：RPC 密集的 Social Network 对**容器内均衡冷却**极敏感（关掉或设大就退化，因为长命线程会让 BOID 逐渐失衡），对迁移冷却几乎不敏感；CPU 密集的 Media Services 对两者都不敏感（新 fork 默认给最空的 BOID 已足够，且 elephant BOID 天然抑制迁移）。
- **可扩展性（图 14）**：Social Network 固定 2k RPS，背景加入最多 **1,000 个噪声容器**（每个 1 BOID、1–2% 单核利用率）。vBOIDs 与 pinned 配置都能维持目标吞吐，直到 1,000 个时 vBOIDs 的平均延迟开始上升。
- **Kubernetes 实测（§6.4，图 16）**：Google Online Boutique 标准容器部署暴露 **359 个调度可见单元**，vBOIDs 把它降到 **31 个 BOID**（2 BOID/pod）。128 并发用户线性加压到 2k：平均延迟三者相当，但**未绑定的 p95 超过 4,000 ms**，vBOIDs 与手工绑核（2 CPU/pod）都保持 **p95 < 500 ms**——「免手工干预达到绑核级稳定性」这一主张在这里得到端到端验证。

## 隐含假设与批判性分析

1. **N 的选择被类比为 vCPU 数，但类比的成立条件没验证**：§5 说「N 设为容器预期并发 CPU 需求，就是运维给 VM 选 vCPU 会选的那个值」。这在 VM 里成立，因为 guest 内线程数远多于 vCPU 数、guest 调度器会自己排队；但容器里 N 直接是**并行度上限**——设小了就把能打满 64 核的批处理任务锁死，设大了就退回混沌。论文把 N 的自适应策略明确留作 future work，当前实验里 N 都是按已知最优（= 分配核数）配好的。
2. **elephant BOID 的处理只在容器内部有救**：算法 1 的委派要求 `NRTasks(b) ≥ 2 且 NRBoids ≥ 2`。一个 N=1 的容器——正是 §6.3 里那 1,000 个噪声容器的形态——遇到 elephant 就完全无法调整。作者在 §8 承认这类局限：对「执行时间太短、来不及摊销放置与 cache-warming 成本」或「预置 BOID 数显著少于瞬时并行度」的负载，收益会打折。
3. **共享内存/线程间同步的语义没有讨论**：BOID 强制同 BOID 内线程串行，相当于把容器的线程集合**静态划分**成 N 组、组间不共享核，既改变了「哪些线程可能真正并发」的语义，也引入 BOID 间的人为**伪共享噪声**。评测全是 RPC 微服务（阻塞式 handler、线程间几乎不共享状态），这类风险自然不显现；公平性由 CFS vruntime 保证没问题，但**性能可预测性**在共享内存密集的负载上未被检验。
4. **对比基线里 PINNED 是「理想但不可行」的替身**：作者反复强调手工钉几千个短命线程在真实部署中不可行，所以 pinned 只是上界参照。这也意味着 vBOIDs 的真正对手是**自动化的亲和性/分区方案**（Heracles、PARTIES、Paragon/Quasar 一类反馈式分区），而论文没把它们纳入对照。
5. **评测规模与「高密度」主张有落差**：现实动机是单节点 2,500–3,000 容器，而主实验是 3 个 DeathStarBench 应用跑在 64 核机器上；唯一接近高密度的实验是 1,000 个轻噪声容器，且 vBOIDs 在此延迟已开始上升（§6.3）。真正的 2,500 容器 × 数百线程的迁移风暴未被直接复现。
6. **实现绑定在 CFS 上**：实现是 6.15 内核上触及 `fair.c`/`pelt.c`/`cgroup.c` 的 2,000 行补丁——这些是历史上最难维护的文件；作者在 §8 提到探索 eBPF/sched_ext 重做，是对长期可维护性的自我承认。另外所有实验都关闭超线程，而生产普遍开 SMT——BOID 的串行不变量在 SMT 下对应物理核还是逻辑核，论文未交代。
7. **缺失对照组：cgroup quota 的正面比较**：§3 用「100 核跑 20 ms」的例子论证 `cfs_quota_us` 无法替代 vBOIDs，但实验里没把「短 period 的 cgroup quota」作为基线跑一遍——这是逻辑论证而非实证。

## 关联脉络

- **同问题的其他解法**：[[Kubernetes]] 生态里的 CPU manager / 静态绑核策略、Heracles 与 PARTIES（反馈式资源分区）、Paragon/Quasar（用协同过滤识别争用）、Bolt（在线学习干扰）、Rubik/Ubik（功耗与 cache QoS）。
- **用户态/可扩展调度**：Caladan（微秒级尾延迟的用户态调度，报告 **230,000 次核重分配/秒**）、Shinjuku（抢占式）、Arachne、Google **ghOSt**、Linux **sched_ext**（eBPF）。作者把自己定位成「中间路线」：保留内核调度器的透明可替换性，降低采用门槛——这是对「用户态调度需要改应用或运维复杂 agent」这一现实壁垒的直接回应。
- **轻量虚拟化对照**：[[Firecracker]]、[[Kata-Containers]]、RunD（安全容器高密度启动）、Junction（kernel bypass 高密度）、PVM（安全容器影子分页）。这些系统天然只暴露固定 vCPU 集合，是 vBOIDs 想「用容器达到的效果」。
- **Linux 调度器的既有病**：Lozi 等的「Wasted Cores」指出 CFS 负载均衡的 group imbalance 问题，本文的 elephant BOID 与 O(T) 搜索空间批评可视为该谱系延续；PELT 的 32 ms 半衰期、约 15%（NUMA 内）/30–50%（跨 NUMA）的不平衡阈值是其参数依据。参见 [[Serverless-Computing]]（Azure Functions 50% 函数执行不足 1 秒，是同一混沌的更细粒度版本）。
- **同批次相关**：[[Xiao-MobileCPUSched-OSDI26]] 在移动端重审 CPU 调度的「不可能三角」，与本文「稳定性 vs 利用率」的张力同构；[[kSTEP-OSDI26]] 做 Linux CPU 调度器 bug 的确定性测试，其对象正是本文修改的这套代码；[[Xkernel-OSDI26]] 讨论内核性能可调性；[[Arca-OSDI26]] 则从「换掉进程模型」的方向解决同一类调度粒度问题。
