---
type: paper
title: Blowfish：客户机跟踪热度、宿主机搬数据，让 VM 冷内存回收进入微秒级
full_title: "Blowfish: Elastic Virtual Machine Memory for Disaggregated Memory"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zhang-yulong.pdf]]"
source_md: "[[osdi26-zhang-yulong.md]]"
tags: [disaggregated-memory, memory-overcommitment, thp, virtualization, rdma, mglru]
updated: 2026-11-30
---

# Blowfish：客户机跟踪热度、宿主机搬数据，让 VM 冷内存回收进入微秒级

> **原题**：Blowfish: Elastic Virtual Machine Memory for Disaggregated Memory

## 核心问题与洞察

多租户数据中心的 VM 内存超分（overcommitment）研究几乎都在做**空闲内存**的再平衡——Balloon、free page reporting、virtio-mem、V-Probe、HyperAlloc 都是"把空闲页收回再分给别的 VM"，只需改 EPT 一项页表。但真正的大头是**冷内存**（Meta 集群里占 19–62%），而现有做法要么在客户机里 swap（先换出成空闲页再回收）、要么在宿主机侧 swap（客户机不知情），两者都要把数据搬到磁盘——4 KiB 页面的读写可达毫秒级，直接击穿 SLO。所以先前工作普遍**放弃**回收冷内存，尽管收益巨大。

[[Disaggregated-Memory]] 改变了这一点：通过 InfiniBand / RoCE / [[CXL]]，把一个 4 KiB 页发到另一台服务器只需 **<5 µs**，比换到磁盘快 **200× 以上**；而数据中心超过 50% 的内存因装箱效率低而闲置，正好当二级内存（far memory）。但作者发现**软件开销已经成为新瓶颈**（§3.2）：

- **客户机侧 swap** 要同时动三张页表——GPT（guest VA→guest PA）、EPT（guest PA→host PA）、IOPT（IOVA→host PA，为直通设备的 DMA 正确性），软件开销比网络传输高 **3.4×–6.8×**。
- **宿主机侧 swap** 看不到客户机语义，只能靠扫 EPT access bit 跟踪热度，TLB flush 比客户机侧多 **5×**（对 HyperAlloc-G 达 **4.78×**）；且回收对客户机不可见，`khugepaged`/`kcompactd` 等内核服务会去触碰已被回收的页，实测 **26% 的恢复是由这些内核服务触发的无用恢复**。

**THP 让问题雪上加霜**（§3.2.1，图 3）。用同一套 7 个负载、把 PSI 阈值卡在 5% 劣化上测"可回收空间"：关掉 THP 时 **33–49%** 的应用内存可以换出；一打开 THP（虚拟化环境的默认），可回收空间跌到 **16–25%**。两个机制：
- **不公平热度（unfair hotness）**：细粒度释放、权限变更等会让系统里同时存在 2 MB 与 4 KB 页（Linux 用 folio 统一管理），而 2 MB 页聚合了 512 个基页、被访问的概率天然高 512 倍，于是一直显得很热、永远排不进最老代；结果 swap 反而把热的 4 KB 页赶出去。
- **热膨胀（hot bloat）**：少数热的 4 KB 子页让整个 2 MB 页显得热，把它包含的大量冷子页一起锁住。

于是现有机制陷入**粒度两难**：HyperAlloc 按 2 MB 回收以摊销页表开销，但冷内存高度离散（约 43% 的可回收内存只存在于 4 KB 粒度），只能回收**可回收量的 35–47%**；改成 4 KB 粒度（HyperAlloc-4K）覆盖率升到 46–60%，但回收/恢复单个 4 KB 冷页要 **36 µs / 21 µs**（比纯客户机 swap 高 1.7× / 2.1×），吞吐跟不上识别速度、恢复延迟又直接落在应用访存关键路径上。宿主机侧混合方案回收 34–55%，同样受制于跟踪开销。

**两条核心洞察**（§1，§4.1）：
1. **职责分工错位**。合理的划分是：**热度跟踪放客户机**（访问语义天然可见、结合 MGLRU 可零额外页表/TLB 开销），**数据传输与物理内存管理放宿主机**（它才真正掌控内存资源）。这样既省掉重复的页表修改，又保住程序语义。
2. **必须显式面对混合粒度**。要能在热的巨页里找出冷子页、能在不同页大小之间**公平比较热度**、还能在合适时享受 THP 收益。

## 核心设计

架构（§4.2，图 4）：客户机跑轻量热度跟踪器，把冷页的 guest physical address 推给共享内存通道；宿主机守护线程据此**只改 EPT** 完成回收与恢复。

### 1. Fair MGLRU：修正巨页的"热度通胀"（§4.3.1）
原始 MGLRU 在 PTE/PMD 被扫到 accessed 时把该页提升到最年轻代；2 MB 页因接触概率高 512× 而被不成比例地厚待。Fair MGLRU 的思路是**给 2 MB 页的每次访问打折**：4 KB 页保持原行为（一次访问直达最年轻代），2 MB 页改为**逐代增量提升**（每次观察到访问只升一代）。由于回收只从最老代抽取，真热的巨页仍会通过反复访问爬到年轻代，而只是"温"的巨页会逐渐漂到最老代变得可回收。前提是代数 ≥3——Linux 默认 4 代，所以有效；两代 LRU 下两者行为相同（§6 也承认这一点，并给出"加访问计数门控"的近似方案）。

### 2. Subpage Tracker：只在页表上"切开"巨页（§4.3.2）
周期性 epoch（每 **100 ms**）从**次年轻代**（热膨胀页天然聚集处）挑一小批巨页（每批 **≤32** 个），把 PMD 映射临时降为 PTE 映射以暴露每个 4 KB 子页的 access bit，观察 100 ms 后按偏斜分类：
- 被访问子页 **<20%** → 判定为热膨胀，把冷子页报告给宿主机回收；
- **>80%** 子页被访问（均匀热）→ 标记为 balanced，下一个 epoch 跳过；
- 无论哪种情况都**重新合并映射**，避免留下额外细粒度页表项。

关键创新点：**只切页表映射，不切物理巨页**，因此完全避开 `struct page` 元数据更新的重开销（作者指出这是 HugeScope 等方案的主要成本），也不需要依赖 EPT 状态瞬态不一致这种脆弱手段，更不像 PEBS 采样那样有精度–开销折衷。

### 3. 宿主机回收后端：绕开 GPT 与 IOPT（§4.4，图 5）
两条依据：VM 的内存隔离边界由 **EPT** 而非 GPT 保证，所以 GPT 可以完全不动；把 RDMA 数据路径搬到宿主机侧，就不会触发直通网卡带来的 IOPT 更新。

- **回收**：客户机从最老代选出冷页、移入隔离链表（防重复回收）并把 guest PA 推进共享通道 → 宿主机守护线程 polling（空则睡眠、可由 hypercall 唤醒，不占专用核）→ 失效对应 EPT 项并 flush TLB（此后任何访问都会触发 EPT violation，从而既能拦截访问、也能防止在途修改）→ 从被失效的 EPT 项取出 host PA，分配 far-memory 地址、经 RDMA 传输 → 传输完成后把 far-memory 地址**编码进 EPT 项的高位**（present 位已清时这些位被忽略）。全程不碰 GPT、不碰 IOPT。
- **恢复**：访问触发 EPT violation → 宿主机 handler 取出嵌在 EPT 项里的 far-memory 地址、分配空闲 host 页、RDMA 读回、重建 EPT 项，并把 guest PA 放进共享缓冲让客户机在例行维护时把该页重新插回 MGLRU。一次远端读 + 一次 EPT 更新即完成。
- **空闲页**：沿用 HyperAlloc 思路——扫客户机分配器元数据、失效 EPT、用原子更新同步状态；客户机分配被标记为已回收的页时发 hypercall 让宿主机重建映射。

### 4. 热度感知的内核服务（§4.5）
- `khugepaged`：扫描候选 2 MB 区域时检查所有 PTE 的 access bit，若超过一半未近期访问则跳过提升——既抑制热膨胀式合并，也避免触碰已回收页。
- `kcompactd`：扫描时检查页所在 MGLRU 代，跳过最年轻代（视为热）与已回收页（已从 MGLRU 移除）；在 direct compaction 等激进路径上则显式向宿主机发恢复请求，保证压缩仍有效。

### 5. 自动策略与协议健壮性（§4.6–§4.7）
默认先回收空闲内存到水位（100 MB），再在 PSI 调控下回收冷内存：PSI 低于阈值就继续回收，超过则暂停并主动恢复。协议健壮性上，对客户机上报的非法 guest PA 逐项用 EPT 校验后忽略；客户机不合作时**安全回退到非合作式宿主机 swap**（可防宿主 OOM，但损失性能）；用 LRU 锁、共享通道的原子索引、per-EPT-entry 锁处理并发；轮询在所有 VM 间均衡，防止单个 VM 的过量提交影响隔离性。

## 关键证据

实现：Linux 6.1 + QEMU 8.2.1，宿主机内核约 **6000** 行、客户机约 **1700** 行 C 代码；RDMA 数据面借自 Hermit。集群为 CPU 服务器 + 内存服务器，各 2× Intel Xeon Gold 6342、256 GB，100 Gbps Mellanox ConnectX-5 InfiniBand；关 Turbo/降频/SMT，vCPU 与物理核 1:1。基线为 HyperAlloc 与 HyperAlloc-4K，分别配 guest paging（-G）与 host paging（-H），全部装上 Hermit 支持 paging，并采用与 Blowfish 相同的策略（PSI 阈值 0.04，per-VM cgroup 级 PSI 以覆盖宿主机缺页）。

- **单页微基准（§5.3，图 11a）**：Blowfish 单页回收 **14.5 µs**、恢复 **9.8 µs**，比 HyperAlloc-4K-G 低 **53% / 60%**（对应摘要的 **2.48× / 2.14×** 加速）。EPT 处理占总开销的 **41–57%**，成了唯一的软件主项——正是"绕开 GPT 与 IOPT"的直接结果。
- **回收比（§5.1.1，图 6，约束 5% 性能劣化）**：相对 HyperAlloc-4K-G / HyperAlloc-H / HyperAlloc-G，Memcached **3.1× / 5.3× / 3.2×**、Cassandra **2.1× / 4.0× / 3.3×**、GAPBS TriangleCount **2.1× / 2.8× / 2.4×**、GraphChi PageRank **3.4× / 6.1× / 3.9×**、Liblinear **2.0× / 2.9× / 2.2×**、KMeans **3.0× / 5.6× / 3.7×**、602.gcc_s **1.6× / 3.2× / 1.9×**——整体落在摘要所称的 **1.6×–6.1×**。诊断细节很能说明问题：Cassandra 超过 80% 的可回收空闲页不连续；PageRank 在 HyperAlloc-H 下多回收了 48% 的短命 page cache 页（导致 32% 的 VM exit，共 296 M 次）；gcc 在 HyperAlloc-H 下换出的页有 52% 是 page cache；Memcached 在 HyperAlloc-H 下有 27% 的已被回收页在 1 s 内就被恢复。
- **尾延迟（§5.1.2，图 7）**：在 5% 吞吐劣化点，Blowfish 把 Memcached 的 p95 延迟劣化降低 **2.8× / 4.7× / 3.9×**（对三个基线），Cassandra 为 **1.9× / 2.5× / 2.1×**。CPU 占用上 Blowfish 只用 VM 配额的 **11% / 14%**（Memcached / Cassandra），而 HyperAlloc-4K-G 要 **24% / 26%**。
- **多 VM 再平衡（§5.2，图 8）**：六个负载配对下 Blowfish 的归一化性能劣化稳定在 **1.06×–1.25×**，基线明显更差。
- **消融（§5.3，图 9–10）**：Fair MGLRU 把回收比提升 **7.2%**（Memcached）与 **6.5%**（KMeans）；Subpage Tracker 的性能代价仅 **3.1%**（Cassandra）与 **0.9%**（TriangleCount）——因为它只切映射、且在受控速率下进行。
- **后端可扩展性（图 11b）**：单回收线程在约 **170K pages/s** 出现排队拐点；2 线程与 4 线程分别带来 **2.0×** 与 **3.9×** 的处理能力。

## 隐含假设与批判性分析

1. **"客户机配合"既是信任前提也是部署风险**。热度信息全来自客户机上报的 guest PA，宿主机只做 EPT 校验与丢弃非法项。§4.7 讨论了偏离协议的情形，但保底手段是**退回非合作宿主机 swap**——即退回它在 §3.2.3 证明低效的那条路。在"客户机可以是任意镜像甚至恶意"的公有云里收益不保证；而 1700 行客户机内核补丁正是云厂商最难推动的部分（HyperAlloc 的客户机改动更小）。
2. **依赖 MGLRU 的多代结构**。Fair MGLRU 的增量提升在两代时与原始策略完全等价（作者自己指出），Linux 默认 4 代才有效；对经典双链表 LRU 只能近似（"多次访问才提升"），效果打折。这把一个看似通用的洞察绑定到了具体内核实现。
3. **THP "always" 是隐含前提**。全部实验开着 THP，而 §3 的机会分析显示关 THP 有 33–49%、开 THP 只剩 16–25%——Blowfish 的一大半价值来自"把 THP 吃掉的回收空间抢回来"。若集群用 `madvise` 模式或不用 THP，收益结构会改变（子页跟踪与 Fair MGLRU 价值下降，4 KB 路径的页表开销重新主导）。论文没有 THP 关闭、也没有 arm64 contpte 等其它巨页机制的敏感性分析。
4. **参数全靠经验**：Subpage Tracker 的 100 ms epoch、32 页批、20%/80% 阈值，以及 100 MB 空闲水位、100 ms 扫描间隔都是固定常数，没有参数扫描或自适应。在访存相变更快（毫秒级突发）或更慢（长批处理）的负载上，固定窗口可能既漏检又浪费。
5. **远端内存被当作充足且便宜**：假设网络上有低延迟（<5 µs）、800 Gbps 级的 far memory，且 RDMA 传输本身不是瓶颈——正是因为"软件开销比传输高 3.4–6.8×"，优化软件才有意义。在多租户共享的分离内存池里，远端争用会同时抬高延迟与带宽成本，这一前提可能反转，优化重心需回到数据面。
6. **只处理 4 KB / 2 MB 两档，恢复仍在关键路径上**：EPT violation 处理虽压到 9.8 µs，但仍在应用访存路径中；延迟只给 p95（Memcached、Cassandra），未给 p99.9，也未在 GC/JIT 造成的大面积抖动下测试。`kcompactd` 的 direct compaction 仍需显式恢复页，说明"宿主机完全不打扰客户机"并不成立。
7. **最相关工作的比较停留在概念层**：Memtis（裸机分级、PEBS 采样）与 Demeter（客户机侧连数据迁移一起做、2 MB 粒度）只用 §7 辨析，没有在同一测试床、同一目标（VM 超分）下端到端对比，说服力弱于与 HyperAlloc 系列的硬碰硬。

## 关联脉络

- **VM 内存超分谱系**：Balloon、free page reporting、virtio-mem、V-Probe、HyperAlloc（本文主基线，唯一同时做空闲页与冷页的统一后端）、hugepage-balloon。Blowfish 的定位是"把 HyperAlloc 的空闲页框架向下延伸到冷页，并让它对 THP 与混合粒度友好"。
- **分离内存数据面**：Hermit（多 swap 线程缓解远端访问尾延迟，本文直接复用其 RDMA 后端）、AIFM/Mira 类应用级 far memory、[[RDMA]] 语境下的远端内存系统。Blowfish 与它们的区别是把数据面搬进宿主机以避开 IOPT，而不是在客户机/应用里做。
- **THP 热度问题谱系**：[[Memtis]]（PEBS 采样 + THP 感知的热页分类与动态页大小，裸机分级场景）、HugeScope（切 EPT 项拿子页 access bit，依赖 EPT 瞬态，在高频 EPT 更新的超分场景不可用）、Demeter（客户机侧解耦跟踪但与数据迁移同侧）、以及各类"选择性拆分热偏斜巨页"的工作。Blowfish 的"只切映射不切物理页"是对这一类问题的关键简化。
- **虚拟化与分级内存的交叉**：[[Memory-Tiering]]（TPP、Memtis 单机内热页上移）、[[Disaggregated-Memory]]（跨机内存池）。同批次 [[RamRyder-OSDI26]] 从"内存通道"粒度解耦容量/带宽、[[OBASE-OSDI26]] 用地址空间布局改善"哪些页值得下沉"、[[MAC-OSDI26]] 把内核元数据遍历卸载到 CXL、[[Megalon-OSDI26]] 解决部分一致性 CXL 的共享元数据、[[Espresso-OSDI26]] 做 CXL JBOF、[[Soul-OSDI26]] 与 [[Ichnaea-OSDI26]] 分别从广义缓存一致性与内存对象追踪切入。Blowfish 是其中唯一把"客户机语义 + 宿主机 EPT 操作"分工画得如此彻底的工作。
- **被挑战的默认设置**："按 2 MB 大页回收"（HyperAlloc）、"THP 整体换出、4 KB 换入"（Linux 默认）、"一次访问即最年轻代"（MGLRU）——三个既有事实各得一处小而精准的修改。
