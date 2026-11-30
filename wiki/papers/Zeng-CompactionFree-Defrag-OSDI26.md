---
type: paper
title: INFINIDEFRAG：用「无限 GPA 空间」实现虚拟化环境下的免压缩内存碎片整理
full_title: "Compaction-Free Memory Defragmentation for Virtualization via Infinite Guest Physical Address Space"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zeng.pdf]]"
source_md: "[[osdi26-zeng.md]]"
tags: [virtualization, huge-page, memory-fragmentation, ept, kvm]
updated: 2026-11-30
---

# INFINIDEFRAG：用「无限 GPA 空间」实现虚拟化环境下的免压缩内存碎片整理

> **原题**：Compaction-Free Memory Defragmentation for Virtualization via Infinite Guest Physical Address Space

## 核心问题与洞察

在虚拟化环境中，2 MB 大页的价值比裸机更高：每次访存要经历 GVA→GPA→HPA 两级翻译，大页同时压缩 guest 页表和 EPT 两层结构，把 PTW（page table walk）周期降下来（图 1）。但大页要求物理连续性，长跑的系统必然外部碎片化；当 buddy allocator 无法凑出 order-9 块时，Linux THP 只能回退 4 KB 页，或者调用内存压缩（compaction）搬迁页面。

作者的前期测量给出了本批次最刺眼的一组数字：在 YCSB-Redis 上，无论是反碎片化路线（LLFREE、CBMM）还是反碎片化+压缩路线（Linux THP 的默认 / 激进 / 同步三种配置），都只能达到无碎片基线 NoFrag 的 **49%–72%** 吞吐，延迟高出 **30%–102%**，部分场景甚至不如完全不用大页的 Linux 4 KB（图 3、§3.1）。原因被拆成两条（§3.2）：LLFREE 类反碎片化策略在极端碎片下分配的**大页数量最少**（图 4a），因为其分配策略只在分配时刻做局部最优；THP 类压缩策略虽然能凑出更多大页、PTW 周期也更低，但压缩落在缺页处理路径上，Page Fault 时间反而暴涨（图 5b），把大页的收益全部吃掉。作者把这种两难称为「要更多大页就得付压缩代价，而压缩代价可能超过大页收益」。

**核心洞察**（§3.3）：guest 之所以需要压缩，是因为它沿用了裸机抽象，假设 GPA 空间固定且有限；但 GPA 本质上就是一层虚拟内存，guest OS 相当于宿主机上的一个用户进程。因此完全可以**把 GPA 空间当作（近乎）无限的地址空间**，通过重写 GPA→HPA 映射来「凭空」获得连续区域，从而把 guest 侧压缩彻底从关键路径上移除（图 6）。

这个洞察有两个支撑（§3.3）：
- **地址空间够大**。Intel Ice Lake / Sapphire Rapids 起支持 5 级页表，物理地址宽度从 48 位扩到 57 位（约 $1.44\times10^{17}$ 字节）。以云负载常见的 32 MB/s 脏页率（pre-copy 迁移失效的临界点）计算，一台 VM 每天改写约 2.76 TB，可支撑约 $4.7\times10^4$ 天，即百年量级。
- **GPA→HPA 间接层允许自由重排**。宿主机可以不动 guest 视角地重组物理页，这使「低开销 + 对 guest 透明」同时成立。

## 核心设计

INFINIDEFRAG 以约 **7K LoC** 落在 guest kernel、host kernel、QEMU/KVM 三层（§5），作为 Linux 高阶分配路径的旁路，仅在标准高阶分配失败时触发（图 7 的 ①–⑤）。三个组件对应三个设计目标：

### 1. Infinite Address Manager（§4.2）
核心机制是 **memory trade**：guest 用碎片化的 base page 向 host「换」一块新的连续 GPA 区域，通过 VirtIO 协商，按 **1 GB 块**粒度分配，整个过程只更新 EPT，不搬迁任何数据。等式 (1) 约束被回收的 base page 总量与扩张块数守恒。三个配套优化：
- **Guest Reclaimer**：借 buddy allocator 的分配接口把空闲碎片页「预留」下来（逻辑回收），再与 Host Memory Guard 协作把对应 HPA 解映射并归还宿主 allocator，思路接近 memory ballooning。
- **Fast Reclaim**：绕开 buddy allocator 的 zone 锁与簿记开销，用全局 bitmap 记录每页状态（空闲/分配 + 在线/离线共 2 bit）。常规 alloc/free 只在 bitmap 上做一次检查；因为新扩张页被插到 free list 头部，bitmap 检查很少失败（图 8）。
- **Reserved region**：启动时预留并初始化 **96 GB** 区域但保持 offline（耗时不到 1 s），扩张按 **4 GB**（四个 memory block）粗粒度在线化，把 hotplug 的元数据初始化与 QEMU memory-backend 开销摊薄。只有 GPA 无法再扩张时才回退到 Linux THP。

### 2. Host Memory Guard（§4.3）
扩张需要「解映射旧 HPA + 为新 GPA 分配 HPA」，难点是在 VM 配额内完成且不进 VM-exit 关键路径：
- **Self-hosted remap**（host 用 4 KB 页时，图 9b）：不在 VM-exit 处理程序里阻塞等待解映射完成，而是把 fragment 页的 PFN 记进 Page Dispatcher；后续访问新扩张区域触发 EPT violation 时，直接从队列里取一帧填上，绕过宿主 buddy allocator，把昂贵的 unmap 摊到异步路径。
- **Batch unmapping**（host 用大页时）：4 KB 粒度的 self-hosted remap 对大页会引发海量系统调用，因此退回常规重分配；由于回收请求是散乱到达的，先用 bitmap 汇总，再对每段连续范围只发一次 `madvise`/`munmap`，避免逐页的地址空间锁、页表遍历与跨核 TLB shootdown。

### 3. Scalability Optimizer（§4.4）
- **Optimized Fast Reclaim**：用纯硬件原子指令维护 bitmap，不同线程命中不同条目时无 cache-line 争用。order ≤ 6（至多 64 个 base page）的复合页用 `atomic64_try_cmpxchg` 一次性 test-and-set，失败就换 free-list 条目重试；order > 6 的分配退化为按 order-6 子块顺序获取、失败则回滚的粗粒度事务。
- **In-kernel remap with delayed TLB flush**（图 10）：作者依次否掉了 `mremap`（16 线程时约 **270 µs**，因需切分 vma 且互斥）、`userfaultfd`（16 线程 **63 µs**，单线程也要 **9 µs**，对比常规匿名缺页约 **1 µs**）、以及朴素 in-kernel remap（`move_pages` + 同步 TLB flush，受 KVM MMU 锁 / 页表锁与其引发的 shootdown 拖累）。关键论点是：被回收的 GPA 页在 guest 内已被逻辑标记为不可访问，不可能被他人访问，因此同步 TLB flush 完全没必要，可以异步延迟，从而消灭锁争用（Listing 1 对比）。
- **Hybrid paging**（图 11）：新扩张区域按大页对齐并由宿主大页背书；无法回收的旧碎片页（多为内核对象、page cache 等冷区）继续用 base page 映射，交给宿主后台压缩。这样 guest 侧免压缩的洞察得以保持，宿主侧碎片化也被限制在非性能关键区域。

## 关键证据

测试床（§6.1）：双路 Intel Xeon Gold 6330（28 核 @2.0 GHz，每路 128 GB DRAM）、Ubuntu 22.04、QEMU 8.2.94 + KVM、host kernel Linux 6.10.0；guest 为 Ubuntu 20.04，16 vCPU / 64 GB。对照包括 CBMM、LLFREE、Linux THP（默认 1.6 MB/s 提升率、THP Aggr 16 MB/s、THP Sync 缺页同步提升）、Linux 4 KB 与 NoFrag，并区分 host 用大页/用 base page 两种配置。碎片注入分三档：极端（每个 2 MB 区域随机触碰 256 个 4 KB 页，回收后只剩 order-0/1 空闲）、中等 50%、无碎片。

- **端到端吞吐（图 12–14，§6.2）**：极端碎片下 INFINIDEFRAG 在所有工作负载、两种 host 配置下均最高；host 用大页时基本贴合 NoFrag 上界，host 用 base page 时因 2 MB guest 区域需拆成最多 512 个 EPT 条目而有可见差距。摘要给出的总体区间是相对 LLFREE / Linux THP / Linux 4 KB 提升 **21%–105%**。中等碎片下优势收窄（基线仍能靠 512 KB–1 MB 块恢复大页）；无碎片场景下各家性能趋同，说明 INFINIDEFRAG 在正常分配路径上**没有引入额外开销**。同时论文指出**不存在对所有负载都最优的 THP 配置**——THP Sync 在 load 阶段延迟最高，THP Aggr 在 run 阶段抖动最严重（图 15）。
- **碎片整理效率（图 16，§6.4）**：把「每秒产生的连续物理内存量」作为指标，Linux THP 压缩为 **0.91 GB/s**，INFINIDEFRAG（Fast Reclaim + Self-hosted Remap）接近 **20 GB/s**，约 **19×**。
- **大页供给与 PTW（图 17–19，§6.5）**：极端碎片下 CBMM/LLFREE 在多数负载中**一个 2 MB 大页都分配不出**，THP 系列远低于工作集，INFINIDEFRAG 逼近上界；剩余差距来自异步 memory trade 期间回退到 base page 分配。PTW 周期与吞吐强相关，说明收益确实来自翻译开销下降而非其他副作用。
- **扩展性（图 20–21，图 23，§6.6）**：多线程下各并发度均领先；THP Sync 在 Redis / Graph500 上因缺页路径压缩而不随线程扩展。三 VM 并发时性能与单 VM 接近，说明**几乎无跨 VM 干扰**；每台 VM 只需 **30–40 GB** 宿主大页（扩张区域已覆盖工作集）。Hybrid paging 使吞吐贴近 Ideal，避免退化为 Worst（宿主完全碎片化）。
- **开销（图 22、图 24，§6.8）**：Gups 时间分解显示 INFINIDEFRAG 压缩了缺页路径耗时（图 22a）；optimized in-kernel remap 在 8 线程下只剩 KVM MMU 锁一项，几乎消除锁争用（图 22b）。CPU 占用低于所有对照（THP 因压缩与后台线程、LLFREE/CBMM 因精细放置决策而更耗核）。内存开销为 bitmap 的每页 2 bit，加上每 4 KB 页 **64 字节**（约 **1.6%**）的 per-page 元数据。

## 隐含假设与批判性分析

1. **「无限 GPA」被偷换成「够用一世纪」的容量论证**。§3.3 用 32 MB/s 脏页率推出百年寿命，但该推算只约束**扩张速率**，没有约束**同时驻留的 GPA 范围**。真正决定成败的是 guest 侧 VMA/页表项与 per-page 元数据的线性增长：作者自陈每 4 KB 页要 64 字节元数据（约 1.6%，§6.8），而 5 级页表下 guest 页表本身的放大同样随 GPA 跨度线性增长。对 64 GB guest 这只是几 GB 的额外内存；但对 TB 级 guest 或长跑数月不重启的 VM，这部分元数据是持续增长的**不可回收税**，论文 §7 只把它列为 future work。
2. **96 GB 预留区域是隐性容量约束**。Reserved region 只有 96 GB、扩张按 4 GB 一块（§4.2-3），即最多约 24 次免 hotplug 扩张。对 64 GB guest 的评测规模足够，但工作集逼近 guest 内存上限、或碎片持续再生的负载（如反复 alloc/free 的数据库 buffer pool）会在数小时内耗尽预留区并开始付 hotplug 元数据初始化代价——论文没有给出预留区耗尽后的吞吐曲线。
3. **回退路径的存在削弱了「免压缩」的绝对性**。§4.1 明确说 GPA 无法扩张时回退到 Linux THP；§4.4-3 说宿主大页模式**仍需宿主侧后台压缩**处理旧碎片页。因此在 host-huge 配置下，作者实际论证的是「压缩不在 guest 关键路径、且被限制在冷区」，而不是「系统中不存在压缩」。这与摘要的强表述存在张力，也是 host-base 配置仍有可见差距（最多 512 个 EPT 条目）的根源。
4. **依赖 EPT violation 作为扩张页的填充时机**。self-hosted remap 把 HPA 供给推迟到第一次访问（图 9b）。对首次触碰即密集扫描的负载（Gups、Graph500 这类随机访存基准恰好是论文主选），一次 fault 只换一页，会触发与工作集同量级的 EPT violation；这批开销被算进「缺页时间」而非「remap 时间」，跨系统对比时容易与 THP 的压缩时间混淆统计口径。
5. **碎片注入方法偏向「可被 bitmap 精确识别的碎片」**。极端设置是「每个 2 MB 区域随机触碰 256 个 4 KB 页后回收」（§6.1），产生的空洞高度规整、几乎全部落成 order-0/1 空闲块——这正是 Fast Reclaim 最擅长的形态。对由**不可搬迁页**（pinned、DMA、KSM 共享、device-mapped）造成的不规则碎片，论文没有单独测量；相关工作中 Illuminator 与 Contiguitas 恰恰针对这一类，作者只称其为互补（§8）。
6. **NUMA 与多租户配额只给了方案性论述**。§7/§8 提到 memory trade 可按 NUMA node 粒度实施，Host Memory Guard 承诺「不超配额」，但没有量化在 3 VM 以上（论文最多测 3 台，图 21）或超卖比偏高时，Page Dispatcher 的延迟回收是否会与宿主全局回收器形成抖动耦合。

## 关联脉络

- **被直接对标的碎片治理路线**：LLFREE（可扩展 page-frame allocator，反碎片化代表）、CBMM（自适应压缩时机策略）、Linux THP 的三种提升配置；三者构成本文 §3 的「两难」论证。
- **虚拟化侧的内存弹性机制**：memory ballooning 与 HyperAlloc（hypervisor 共享 page-frame allocator 的 VM 内存增减）是 Host Memory Guard 与 Fast Reclaim 的直接思想来源（§4.2、§4.4-1）；同批次的 [[Blowfish-OSDI26]] 讨论分离式内存下 VM 内存弹性、[[RamRyder-OSDI26]] 讨论内存池弹性，与本篇的「把 GPA 当虚拟地址」形成对照：前者扩的是宿主可用容量，本篇扩的是 guest 可见地址空间。
- **大页与翻译开销谱系**：Ingens（协同式大页管理）、HawkEye、Illuminator（永久碎片）、Trident / Contiguitas / Perforated Page（架构级支持）。作者把 Contiguitas 视为**互补**：宿主若用 Contiguitas 保证 HPA 连续，本篇的 host-huge 模式与 hybrid paging 就能拿到更多 2 MB–2 MB 映射（§8）。
- **同批次虚拟化/内核内存议题**：[[M3U-OSDI26]]（post-copy 迁移中的内核内存管理）、[[Ichnaea-OSDI26]]（内存对象追踪）、[[OBASE-OSDI26]]（对象级地址空间工程改进分级内存），三者分别从迁移、观测、分层三个角度处理「GPA/HPA 与对象生命周期」这同一组底层结构；[[Sepia-OSDI26]] 则从 DDIO 与 page coloring 角度说明宿主侧物理布局仍会显著影响性能，可与本文「host 用大页 vs base page」的取舍（§7）互读。
