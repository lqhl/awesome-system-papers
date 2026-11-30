---
type: paper
title: OBASE：用对象级地址空间工程修复内存分级的冷热碎片
full_title: "OBASE: Object-Based Address-Space Engineering to Improve Memory Tiering"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-banakar.pdf]]"
source_md: "[[osdi26-banakar.md]]"
tags: [memory-tiering, cxl, address-space-layout, object-migration, pointer-tagging, compiler-runtime]
updated: 2026-11-30
---

# OBASE：用对象级地址空间工程修复内存分级的冷热碎片

> **原题**：OBASE: Object-Based Address-Space Engineering to Improve Memory Tiering

## 核心问题与洞察

DRAM 占现代数据中心服务器资本开支的约 50%，内存分级（把冷数据放到压缩内存、SSD 或 [[CXL]] 挂载的分离内存）本应大幅削减这部分成本。理论上空间充足：在六个 Google 生产负载中，trace 期间被访问的字节仅占 1.7%–21.3%，其中四个低于 3%，似乎可回收 80%–98% 的 DRAM（图 1，§1）。但现实收益远低于潜力：Google 只成功卸载约 20% 的冷数据到压缩内存层，Meta 的节省为 20–32%。

作者把这一落差归因于**冷热碎片（hotness fragmentation）**：分配器按大小而非访问模式放置对象，冷热对象交错落在同一页上。OS 只要在一页上看到一次访问就把整页标记为 active，于是少量热字节把周围大量冷字节"钉"在昂贵 DRAM 里。用**页利用率**（被访问字节 / 被触碰页容量）量化后，六个 Google 负载中有 70–90% 的"活跃页"字节实际未被访问，最碎的 Yankee 与 Tahoe 中位利用率仅 3%（§2.2，图 2）；2 MB 大页上更糟，Tahoe/Bravo/Yankee 有 85–90% 的大页只用到不足 10% 容量，每页浪费超过 1.8 MB。Bravo 的极端案例是：3.2% 的字节被访问，却触碰了 91.8% 的页。

作者进一步否证了"分配时静态聚类"这条更省事的路（§2.3，图 3）：Meta 与 Twitter 的对象级 trace 显示热度过时——Meta 呈现协同的相位式冷却（大片白色横带），Twitter 呈现稀疏突发。对 64 B–4 KB 的中型对象（占 Meta 键的 94%、Twitter 的 98.2%），75% 的键的重用距离（reuse distance）75/25 分位差超过 5 倍，65% 超过 30 倍。因此热度的**动态迁移**不可避免。

核心洞察（§1，§3.1）是把内存分级**解耦为两个正交问题**：前端（layout）负责把对象按温度聚成"均匀热页 / 均匀冷页"，后端（reclamation）继续沿用 kswapd、TMO、TPP、Memtis 等页粒度策略。这样既不重造分级策略，又能让已有后端在不动代码的情况下变精确，还可适配尚未出现的分层（CXL 3.0 fabric、NVM）。难点在于非托管语言：C++ 假设对象地址稳定，没有任何运行时可以拦截裸指针解引用，因此动态迁移在 C++ 里远比 JVM/Go 困难（§2.4）。

## 核心设计

OBASE 是编译期 + 运行期的前端系统，运行在持续控制回路中：guide 记录访问 → Object Collector（OC）周期性分类 → SAMA 把三个逻辑堆映射为连续虚拟地址区间 → 通过 `madvise` 把布局信号传给 OS（图 4）。

### 1. Guide：把对象身份与位置解耦（§3.2，§4.1）
开发者只标注"哪些指针字段可迁移"（十个数据结构里每个受管类型仅 1–3 个字段），编译器把 `char*` 改写为 `Guide<char>`，所有解引用经 guide 解析到当前位置并记录访问。Guide 只携带**唯一所有权**（类比 `std::unique_ptr`），迁移只更新这一个 guide；因此共享节点（图、双向链表）被明确排除在支持范围外。三个 Clang/LLVM pass 完成可见性抽取、指针→guide 改写、IR 插桩（§4.7，图 7）：`createTAG` 只插在 public 方法入口、`destroyTAG` 在出口、`addToTAG` 在每个 guide 解引用前，`Guide<T>` 不出现在调用方代码中。

### 2. 零外表访问追踪（§3.3）
不用 DynamoRIO/LLVM 这类重插桩 profiler（常开不可接受），也不用 PEBS 采样（只有统计覆盖）或 PTE access bit（页粒度太粗）。OBASE 复用 x86-64 规范地址高 16 bit 存元数据：7 bit ATC（每对象最多 128 并发线程）、5 bit CIW（连续非活跃窗口，默认 120 s 窗口下可表示 60+ 分钟）、2 bit 堆标识、2 bit 访问/迁移锁标志（§4.1）。每次解引用做一次原子 RMW，若 accessed 位已置位则跳过写入以避免频繁对象的缓存一致性流量；代价约 4–5 ns，相当于一次 L1 命中（§5.4）。

对象发现不靠遍历应用指针图，而靠 **SODA** 位图（§4.3）：两级稀疏结构，只记录 guide 槽位而非对象地址，因此对象迁移后位图依然有效，开销为每槽 1 bit。

### 3. 三堆布局与迟滞分类（§3.4，图 5）
NEW（刚分配、温度未知）、HOT（当前工作集）、COLD（连续多个扫描窗口无访问）。每个堆占独立连续虚拟区间，于是**对象地址本身编码了温度**，SAMA（基于 jemalloc extent 管理）可对整个堆下发粗粒度提示（`MADV_COLD`/`MADV_PAGEOUT` 给 COLD，`MADV_HUGEPAGE` 给 HOT）。分类用 CIW 计数器做迟滞，避免单窗口突发误判；冷阈值 κ_c 由**晋升率**（每个扫描窗口从 COLD 堆取用的工作集比例）反馈控制：目标 1%（对齐生产压缩内存/CXL 分级预算），超出则 κ_c +1 窗口、不足则 −1，界在 1–32 窗口（AIAD，算法 1）。默认初始 κ_c=3，即约 6 分钟不活跃才降级，呼应 five-minute rule。

### 4. 无停顿并发迁移（§3.5，§4.5，表 1）
关键机制是 **ATC + epoch + 乐观提交**：
- ATC 只在 `PREPARE`/`ACTIVE` 迁移期启用。OC 递增全局 epoch 进入 PREPARE，线程进入 public 方法时在 TAI（Thread Activity Index）记录自己的 epoch；OC 扫描 TAI 直到所有非空槽都反映新 epoch，才进入 ACTIVE。全程线程不阻塞。
- ODM 协议：对 ATC=0 且无迁移锁的对象，先原子设置迁移锁，拷贝到目标堆，构造新 guide（新地址 + 堆号 + 清零 CIW + 清锁），用一次 commit CAS 同时发布地址并释放锁。任一并发解引用都会改变 guide 导致 CAS 失败，迁移被放弃、旧位置保留——**并发访问否决迁移，而不是看到不一致状态**。
- 安全性来自单一不变式（guide 原子更新 + 冲突即中止），进展是非阻塞的：热对象因 ATC 长期非零而"天然抗迁移"，冷对象最终被搬走。

### 5. 内核批量回收补丁（§4.6）
COLD 堆下发 `MADV_PAGEOUT` 后，Linux `shrink_folio_list()` 逐页清 PTE、逐页 TLB shootdown（向所有核发 IPI），成为新瓶颈。OBASE 改成按批（最多一个覆盖 512 个基页的 PMD）聚合：先清 PTE 并标记 pageout，延迟到整批准备完毕再发一次范围 flush、一次性提交 I/O。降级 10 GiB 时 IPI 减少 **99% 以上**；作者指出这对 RDMA far-memory 系统（AIFM/Mira/Leap 路线）的 IPI 风暴同样有效。

## 关键证据

测试床（§5.1）：Intel Xeon Gold 5218（16 核，关 SMT），2×16 GB DDR4-2400 作快层，4×128 GB Intel Optane DC PMM（Memory Mode、独立 NUMA 节点、延迟约 2.5× 本地 DRAM）作慢层，另有 512 GB Optane P4800X SSD 用于 swap。工作负载为 CrestDB（自研并发 KV，集成 ASCYLIB 等十个数据结构，覆盖无锁/细粒度/全局锁）上的 YCSB A/B/C 与 Meta CacheLib、DBench Mixgraph、Twitter Cluster 7/23 生产 trace。

- **碎片修复（E1，图 8）**：10M 键、30 B key + 1024 B value、13 GiB 数据集的场景下，基线 120 s 窗口页利用率仅 18–20%；OBASE 三个扫描周期后提升到 workload A 约 2×、B 约 3×、C 最高 4×（收敛后绝对值 40%–80%）。十个结构一致受益，说明收益来自温度聚类而非结构特化。
- **内存足迹（图 8b）**：跨全部结构与 workload，RSS 降低 65%–72%；workload B 上基线 12.4 GiB → 3.5–4.0 GiB，且未出现 swap-in 风暴。
- **与回收后端协同（E2，图 9，YCSB-C + MassTree，13 GiB 足迹 / 约 4 GiB 工作集）**：无 OBASE 时后端只能二选一——kswapd 降到 7 GiB（1.8×）但不损吞吐，cgroup 压到 4 GiB（3.2×）却掉 38% 吞吐，TMO 到 6.5 GiB（2×）封顶。加 OBASE 后**所有**后端都到 4 GiB 且吞吐零损失；OBASE Hinted 不依赖任何后端策略即可主动达成。
- **与分级后端协同（图 10，50M 键 / 67 GiB，DRAM:CXL = 1:4/1:8/1:16）**：热集从"16.3 GiB 页、21% 利用率"（略大于 1:4 的 14.8 GiB 预算，任何配置都装不下）压缩到"6.33 GiB、57% 利用率"，热集缩小 **2.5×**。TPP 1.65×→1.85×（1:4）、1.25×→1.45×（1:16，+16%）；被作者当作"朴素策略"的 AutoNUMA 从 1.05× 提升到与 TPP 相当（1:8 时 1.6× 反超 TPP-alone 的 1.55×）；最强的 Memtis 也从 1.8×/1.55× 提到 1.95×/1.7×（+3–10%）。等效结论：1:X 比例下的性能约等于基线 1:(X/2)，即**一半 DRAM 换同等吞吐**。
- **开销与扩展性（E3，图 11）**：稳态平均吞吐 −2.5%、p90 延迟 +5%；哈希表 1.5–3%，skiplist/B+Tree/ART 3–5%，与每操作触碰的 guide 数（中位 3 个到 12 个）相关。2→32 线程开销维持在 1–8% 且无上升趋势（guide 元数据是每对象状态、无跨线程争用；TAG 线程本地；test-and-set 跳过重复写）；OC 独占线程耗 CPU <1%，每操作 TAG 记账 <100 ns。
- **真实 trace（E4，图 12–13）**：页利用率改善 1.8–3.4×（Cluster 23 最高，因低偏斜使基线极碎；Cluster 7 高偏斜仅 1.8×）；OBASE Hinted 降低 RSS 36%–58%（Cluster 7 最大 58%，DBench 最小 36%）；在 TMO 之上再加 OBASE 额外省 15–30%。控制器自适应：CacheLib trace 起始 κ_c=3 导致晋升率冲到 14%，25 分钟内 κ_c 升到 18、晋升率落到 1% 以下；t≈5400 s 负载切换出现一次尖峰后重新收敛，全程 κ_c 在 10–20 窗口之间游走。

## 隐含假设与批判性分析

1. **只覆盖"指针可达 + 单一所有权"的堆数据结构**，这是最实质的适用性边界，且比摘要读起来更窄（§7）。不支持指针运算/连续数组，意味着列式存储、矩阵、packed struct——恰恰是大数据与 ML 负载的主体——无法受益；不支持多重别名排除图与双向链表；`Guide` 不得跨 public 边界、调用方不得缓存 guide 解引用得到的裸指针。作者的十个结构都靠 CrestDB **深拷贝插入**来保证"OBASE 管的是权威副本"，也就是说真实系统若在容器外持有对象指针（Abseil map、STL iterator 的常见用法），必须先改造为 pointer-unstable 语义。C++ 之外的语言（Go/Java 不支持解引用重载）直接被排除，虽然后文声称"机制可推广到托管运行时"。
2. **对"热"的定义是访问频次，而非代价或语义**。OBASE 只看 accessed 位与窗口计数，不看访问延迟敏感度、不区分读/写、不识别 RDMA 远程访问与本地访问的差别。若某对象访问稀少但每次都是关键路径上的尾延迟来源（如索引根、元数据），把它迁到 2.5× 延迟的 Optane/CXL 层仍可能击穿 SLO，而页利用率指标完全看不见这一点。论文中 "COLD 页是任意后端策略的安全目标" 这一断言因此只在**平均带宽受限**的负载下成立。
3. **与热对象迁移速率的耦合**：热对象 ATC 长期非零 → 天然抗拒迁移；这既是安全性来源，也意味着**温度快速翻转**的负载（Twitter 式短突发）中对象可能来不及被搬走。论文没有报告迁移吞吐（每秒搬多少对象/字节）或迁移失败率，也没有测量迁移风暴下的抖动；只给了 2.5% 的平均开销。
4. **元数据位与硬件特性的冲突被承认但未量化**（§7）：高 16 位与 Intel LAM、ARM TBI、HWASAN 争用，且 ATC 上限 128 并发线程/对象在 256 核以上机器上可能溢出（论文未给溢出行为）。5 bit CIW 在 120 s 窗口下上限约 64 分钟，若后端使用更长的冷窗口或更慢的层（如远端 CXL 池），表示范围会不够。
5. **评测的层级替代性**：慢层用 Optane PMEM 模拟 CXL（延迟约 2.5× DRAM），但真实 CXL 还带带宽共享、NUMA 拓扑与远端争用；论文未测带宽受限场景，也未与 [[Memory-Tiering]] 领域里对象级 far-memory 系统（AIFM、Mira）正面对比——作者以"互补、优化 what 而非 how fast"为由回避了对比（§6），这使得"OBASE 值不值得 2.5% 常开开销"这个问题缺少端到端答案。
6. **收益高度依赖工作集偏斜**：YCSB Zipfian + 13 GiB/4 GiB 的强偏斜是 OBASE 的最佳剧本；DBench Mixgraph 的 key-range 局部性把收益压到 36% 已是提示。若负载工作集接近 DRAM 容量、偏斜很低（Cluster 23 型），页利用率改善虽大但绝对可回收字节有限，且 2.5% 的常开开销会直接变成净损失。

## 关联脉络

- **被直接赋能的后端**：[[Memtis]]（PEBS 采样 + 动态页分类，OBASE 增益最小但仍有 3–10%）、TPP（hysteresis 提升/主动降级）、TMO（Meta 的 PSI 主动卸载）、AutoNUMA、kswapd/cgroup。OBASE 的定位是"给页粒度后端提供对象级信号"，属于 [[Memory-Tiering]] 中"布局 vs 回收"分工的极端化。
- **对象级内存管理同路线**：AIFM（`DerefScope` 守护每次远内存解引用，用于 fault-in；OBASE 的 TAG/ATC 则括住整个公开操作作为静默检查）、Mira、Atlas（混合 paging/runtime 数据面）、Midas（软状态回收）、Alaska（handle 间接寻址做堆压缩但不跟踪热度）、ObjecTier（同一愿景但只有仿真）。
- **迁移安全性谱系**：与 ZGC/Shenandoah 的 load barrier、RCU/epoch-based reclamation 对照；OBASE 的"ATC=0 才搬、冲突 CAS 即放弃"更接近 EBR 而非逐访问 load barrier，且目标不是回收内存或缓存局部性，而是**页利用率**。
- **CXL/分离内存语境**：[[CXL]]、[[Disaggregated-Memory]]。同批次的 [[Espresso-OSDI26]]（CXL JBOF）、[[Megalon-OSDI26]]（部分一致性 CXL 共享）、[[LiteSwitch-OSDI26]]（亚微秒 CXL 停顿）、[[RamRyder-OSDI26]] 与 [[Blowfish-OSDI26]] 都在解决"把数据放到第二层之后怎么办"；OBASE 不碰内存硬件与 OS 接口，只重排虚拟地址布局，因此可与其中任一系统叠加，其批量 TLB 失效补丁对 [[RDMA]] far-memory 的 IPI 风暴也直接可用。
