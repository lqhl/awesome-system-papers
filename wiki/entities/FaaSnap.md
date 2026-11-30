---
type: entity
title: FaaSnap
kind: system
aliases: ["FaaSnap"]
tags: [microvm, serverless, snapshot-restore, prefetching]
updated: 2026-11-30
---

# FaaSnap

**FaaSnap** 是面向 Serverless MicroVM（基于 [[Firecracker]]）的经典快照恢复（[[Snapshot-Restore]]）优化系统，代表了继 REAP、Catalyzer 之后的快照工作集预取技术路线。其核心机制是通过采集快照恢复阶段的工作集元数据（记录早期大概率访问的客户机物理页、首次访问顺序、快照偏移、权限及写脏情况），在恢复启动时于宿主机侧提前读取并反序列化快照、填充 OS 页缓存，从而将按需磁盘/网络缺页等待移出关键路径。

在 **ATC 2026** 的 MicroVM 快照恢复研究中，FaaSnap 既被用作驱动 L0 地址转换预构建的工作集元数据来源，也被作为嵌套虚拟化与远程分离式内存（[[Disaggregated-Memory]]）场景下的关键对比基线。

在 **OSDI 2026** 的 3 篇引用中，FaaSnap 的定位发生了一次性质变化：ATC 2026 把它当作「可复用元数据源 + 可适配基线」（批判集中在机制实现不佳），OSDI 2026 则把它当作**一个应该被放弃的快照边界**——[[Holmes-ProcessSnapshot-OSDI26|Spice]] 直接将「VM 快照 + 工作集预取 + 依赖 page cache」这套组合的代价拆解为三条互锁的结构性问题。

NSDI 2026 的这批工作**没有直接引用或使用 FaaSnap**，但两处独立证据从两端收窄了「工作集预取」的适用域：[[KubeDirect-NSDI26]] 把冷启动拆到控制面后发现剩余尾巴已不在单实例恢复路径上（消息层就要 **10–35 ms**/对象，而把沙箱管理器做快几乎不提速），[[WasmServerless-NSDI26]] 则用「分配量降 **8.15×–11.55×**、饱和态只赢 **19.31%**」这一对比证明：真正决定资源消耗的是**要保活多少个执行单元**，而不是单个单元恢复得多快。换个说法：FaaSnap 优化的那个量，在端到端延迟与资源占用两个口径下都只占一小块。

---

## 定位谱系：可复用元数据源与两条临界路径的基线

| ATC 2026 论文 | 与 FaaSnap 的关系 | 扩展机制或核心批判 | 关键量化对比数据 |
|---|---|---|---|
| [[PAVE-ATC26]] | 工作集元数据来源与嵌套基线（`FaaSnap-Nested` / `FaaSnap-BM` / `FaaSnap+HT`） | 消费 FaaSnap 导出的首次访问序列与脏页追踪在 L0 预构建并共享 `EPT02`；批判 FaaSnap 仅解决**数据就绪**而保留同步 `EPT02` 缺页瓶颈 | 单 VM 恢复 P99 较 `FaaSnap-Nested` 加速 **3.30×**（距 `FaaSnap-BM` 仅差 **4%**）；64 并发加速 **7.11×**（较 `FaaSnap+HT` 加速 **3.23×**） |
| [[Joseph-ATC26]] | 适配至 200G [[RDMA]] 后端的远程快照预取基线 | 批判其主机侧快照反序列化、页缓存填充与独立预取流在高并发下造成 CPU/I/O 争用及内存线性膨胀，改以 VMM 锚定的内核旁路 `RDMA_READ` 与本地帧池替代 | 7 个负载端到端延迟较 FaaSnap 降 **22%–77%**（均值 **39%**）；64 并发最高提速 **78%**（均值 **72%**）；平均省内存 **58.5%**（最高 **81.1%**） |

---

## 核心技术交互与局限分析

### 1. 嵌套虚拟化：数据就绪不等价于转换就绪（[[PAVE-ATC26]]）
当运行在 L1 客户机 hypervisor 中的 L2 [[Firecracker]] MicroVM 部署于 L0 宿主机之上时，[[PAVE-ATC26]] 基于 `Firecracker` v0.21 与 FaaSnap 揭示了纯数据预取在三层嵌套栈下的结构性盲区：
- **元数据复用与扩展**：PAVE 在 L1 侧修改 `Firecracker` 与 FaaSnap，将工作集描述符（L2 GFN 范围、快照字节偏移、权限、可共享标记及首次访问顺序）经 hypercall 与共享内存环流式导出至 L0 KVM（绝不传递 HPA），使 L0 后台线程得以在不等待建表完成的情况下预先构造只追加、非可写的共享 `EPT02` 层级树。若上层 VMM 未收集 FaaSnap 式工作集记录，PAVE 仍可通过 L0 本地缺页兜底保证正确性，但会退化为反应式路径而失去延迟隐藏优势。
- **同步 `EPT02` 缺页瓶颈**：对比 L1 预取（`FaaSnap-Nested`）与全快照预驻留内存（`Cache-Nested`）发现，即使快照数据已提前就绪，EPT 处理耗时仍几乎不变（150 ms vs. 149 ms），占 `Cache-Nested` 恢复时间的约 40%。在 64 并发同快照恢复突发下，`json` 负载在 `FaaSnap-Nested` 上的尾延迟暴涨 **36×**，11 个负载的几何均值比裸金属 `FaaSnap-BM` 慢 **14.66×**。
- **对比收益**：通过预构建与跨 VM 共享 `EPT02`，PAVE 将单 VM 恢复软件可见 EPT 缺页总数从 `FaaSnap-Nested` 的 665.9K 降至 **309.4K**（**2.15×**，对比 `FaaSnap+HT` 为 525.9K），几何平均单次缺页耗时从 8.47 µs 降至 **2.42 µs**（**3.50×**）；64 并发下将嵌套额外开销从 14.66× 收敛至 **2.06×**（`hello`、`compression`、`chameleon`、`image`、`json` 提速 **10.35×–27.99×**）。

### 2. 远程分离式内存：主机侧预取争用与页缓存膨胀（[[Joseph-ATC26]]）
在基于 200 Gbps ConnectX-6 [[RDMA]] 的远程 MicroVM SnapStart 场景中，[[Joseph-ATC26]] 将 FaaSnap 适配至 RDMA 存储后端进行评测，指出其主机侧预取架构的三方面局限：
- **高并发下的 CPU 与网络争用**：在 64 并发恢复下，FaaSnap 在 `pagerank` 与 `ffmpeg` 上的执行时间分别膨胀 **4.88×**（文中并发曲线亦作 4.8×）与 **4.36×**，源于主机侧快照反序列化、OS 页缓存填充及多实例并发预取流对 CPU 与共享网络带宽的激烈争抢。
- **独立预取流与高单次缺页延迟**：FaaSnap 独立发起的预取流易受工作集预测误差影响；在 `chameleon` 微观缺页拆解中，FaaSnap 产生 6,290 次缺页，平均单次缺页耗时达 **24.8 µs**，总时间 **251 ms**。Joseph 改以围绕当前缺页地址的向前局部性窗口 $[p, p+W)$ 搭便车预读（结合 SGE/链式 `RDMA_READ` 与 `UFFDIO_MAP` 零拷贝发布），将平均单次缺页压至 **4.5 µs**，总时间降至 **127 ms**（快 **2×**）。
- **每 VM 页缓存线性膨胀挤压并发密度**：FaaSnap 依赖主机页缓存预取导致内存随并发度急剧增长（64 并发相对单并发增长超 **63×**），在 `chameleon` 上 96 GB 内存仅支撑 **96 个**活跃实例；Joseph 通过按需扩展的 16 MB 本地钉扎帧池与 RNIC 直接 DMA，仅用 47 GB 内存即支撑 **200 个**实例（并发密度为 FaaSnap 的 **2.1×**），内存占用平均节省 **58.5%**（最高 **81.1%**），且在 Azure / Huawei 生产工作负载轨迹下将 P99 尾延迟分别压低 **1.72×** 与 **1.71×**。

## 边界选择层的证据：快照边界本身被质疑

| 论文 | 与 FaaSnap 的关系 | 涉及机制 | 关键量化结果 |
|---|---|---|---|
| [[Holmes-ProcessSnapshot-OSDI26\|Spice]] | **主要对手与首要基线（`FaaSnap*`，作者按其思路重实现并调到峰值性能）** | VM 快照边界 + 按预测访问顺序重排页 + 依赖 host page cache 预取 | Spice 端到端比 `FaaSnap*` 降 **17%–96%**；相对「热调用」`FaaSnap*` 差 **3.6–1197 ms**、Spice 仅 **0.6–18 ms**；重排使 VMA 数最多放大 **32×**（每 VMA ≈ 300 B 内核内存）；整 VM 边界使活跃内存膨胀 **1.2–3.4×**、**19%–50%** 工作集是可共享的非函数私有页；guest 时钟跳跃引发的 housekeeping storm 最多吃掉 **22%–79%** 响应时间；慢盘下单读 163 µs vs 快盘 58 µs，`FaaSnap*` 因恢复期已有大量 major fault 而延迟**超比例放大** |
| [[Chai-Serverless-Batch-OSDI26\|Quark]] | 冷启动技术谱系的坐标（仅引用，无量化对比） | 快照恢复 → 自家 `sfork` + SKernel 安全容器 | Quark 以 task 级 fork 把启动从 Spark 的 **6078 ms** 降到 **626.53 ms（−89.7%）**，但明确承认因 Spark 的 monolithic 状态（driver/shuffle 连接、task 级 codegen 与插件加载）「尚未进入 10 ms 级」 |
| [[SBB-OSDI26\|SBB]] | 背景引用（µs 级系统的调度语境） | — | 无对比；FaaSnap 与 [[Linux]] 调度器同被列为「µs 级系统」的排队论背景 |

### 从「被适配的基线」到「被否定的边界」

ATC 2026 的两篇批判都停留在**机制层**：[[PAVE-ATC26]] 说 FaaSnap 只解决数据就绪、不解决 `EPT02` 转换就绪（数据已就绪时 EPT 处理耗时仍为 150 ms vs 149 ms）；[[Joseph-ATC26]] 说它主机侧预取争用、页缓存随并发线性膨胀。OSDI 2026 的 [[Holmes-ProcessSnapshot-OSDI26|Spice]] 把批判提升到**边界选择**层，并证明三个选择互相锁死、无法局部修复：

1. **为 I/O 效率重排页 ⇒ 恢复时必须段连续映射**：`mmap()` 是段导向的，访问序重排后需要成千上万个不连续的小 `mmap`，VMA 数最多放大 **32×**。
2. **整 VM 边界 ⇒ 工作集不可共享且内存膨胀**：活跃内存 1.2–3.4×，且 **19%–50%** 的工作集是与他人可共享的非函数私有页；配合同样线性的 page cache 预取，内存随并发急剧增长。
3. **guest 内核存在 ⇒ 时钟跳跃后 housekeeping storm**：即使把函数进程提到 `SCHED_FIFO`，关键 guest 内核线程仍可抢占并延迟执行最多 **10 ms**，占端到端响应时间的 **22%–79%**。

值得注意的是，这三条恰好是 ATC 2026 两篇论文各自局部修补的那三处：PAVE 补「地址转换就绪」、Joseph 补「远端预取与内存膨胀」。OSDI 2026 的结论因此是一个**演进而非推翻**：这些不是工程缺陷，而是边界代价；正确的做法不是继续优化预取器，而是把快照的**物理存储布局与进程虚拟内存布局解耦**（SHELF 格式 + `spliceVMA` + `reexec()`），并改以 LibOS 对象序列化批量重建元数据。

**印证与反转**：

- **印证 PAVE 的嵌套结论**：PAVE 已证明「数据就绪 ≠ 转换/元数据就绪」（EPT 处理耗时几乎不变）；Holmes 的 guest 干扰结论是同一现象在单层 VM 内的另一种表现——两者共同说明 VM 边界把成本从页加载转移到了内核态活动。
- **印证 Joseph 的内存结论**：Joseph 测得 64 并发相对单并发内存增长 **>63×**、单机 96 GB 只能支撑 96 实例；Holmes 测得整 VM 边界内存膨胀 1.2–3.4× 且 25 并发仅达理想吞吐的 **76%**。同一缺陷在三个不同评测环境（PAVE 的嵌套 VM、Joseph 的 200G RDMA 远程内存、Holmes 的单机 NVMe）上被独立复现。
- **反转**：ATC 2026 默认「先预取数据、再建映射」这个顺序是对的、只是不够快；OSDI 2026 判定该顺序本身就是瓶颈——正确顺序是「发起私有工作集连续读的同时批量建 VMA、并预置 PTE」，三者与执行重叠。

**仍然成立的部分**：[[Chai-Serverless-Batch-OSDI26]] 沿用的是「fork 预初始化模板」而非快照品牌化方案，[[SBB-OSDI26]] 仍把它当作 µs 级系统的调度背景——即 FaaSnap 的**工作集预取思想**在函数级 fork/容器生态中仍被间接继承，被否定的是 **VM + page cache + 访问序重排**这一组合。另需保留口径限定：Holmes 的 `FaaSnap*` 是重实现版本，17%–96% 是跨 FunctionBench 十余函数的区间，且 Spice 的元数据侧优势依赖其 Junction LibOS 底座（0.9–7.5 ms 的元数据恢复默认了函数跑在 LibOS 里）。

---

## 冷启动预算重排：快照恢复在两个口径下都被稀释

两项 NSDI 2026 的工作没有测 FaaSnap，但分别从**延迟口径**与**分配量口径**给出了它的份额上限：

- **延迟口径：恢复之后还有一层控制面（[[KubeDirect-NSDI26]]）**。80 节点 Kubernetes 上的分解显示，每个对象要串行穿过 Autoscaler → Deployment → ReplicaSet → Scheduler → Kubelet 五段，段间消息（**10–35 ms**/对象、平均 **17 KB**）比段内逻辑贵一个量级；而只换更快的沙箱管理器（`K8s+`）几乎不提速，必须同时把消息换成 **≤64 B** delta 直连（`Kd+`）才有效。这意味着 ATC 2026 两篇把恢复压到 **1.86 ms** / **4.5 µs 缺页**之后（[[DeltaBox-ATC26]]、[[Joseph-ATC26]]），继续优化预取器的边际收益已经很低。
- **分配量口径：被保活的对象数量比单次恢复更决定成本（[[WasmServerless-NSDI26]]）**。Wasabi 相对四个基线把 memory-seconds 降到 **1/8.15–1/11.55**、pod 创建次数降 **>98%**，但把负载固定在饱和吞吐后只剩 **19.31%**；而它为了防状态泄露**每请求销毁执行上下文**（约 **1 ms**），恰好是「不复用快照」的极端选择。两个数据点合起来是一条对 FaaSnap 不利但很重要的结论：**快照复用解决的是「保留了多少个睡眠实例」的成本，而不是「该不该有这么多实例」的成本**。
- **仍然成立的部分**：只要实例数确实由延迟 SLO 决定（而不是由 keep-alive 策略决定），快照恢复就仍是唯一能把单实例启动从秒级拉到毫秒级的机制；Spice 的反例只否定「VM 边界 + page cache + 访问序重排」这个组合，不否定「重建时按工作集预置 PTE」这个思想。

## 关联概念与系统

- **核心技术概念**：[[Snapshot-Restore]]、Nested-Virtualization、EPT、[[RDMA]]、[[Disaggregated-Memory]]、Kernel-Bypass
- **底层平台与同类基线**：[[Firecracker]]、TrEnv、HyperTurtle、REAP、Catalyzer
- **ATC 2026 相关论文**：[[PAVE-ATC26]]、[[Joseph-ATC26]]
- **OSDI 2026 相关论文**：[[Holmes-ProcessSnapshot-OSDI26]]、[[Chai-Serverless-Batch-OSDI26]]、[[SBB-OSDI26]]
- **NSDI 2026 相关论文**（无直接对比，仅预算口径上的旁证）：[[KubeDirect-NSDI26]]、[[WasmServerless-NSDI26]]
