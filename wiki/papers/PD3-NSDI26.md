---
type: paper
title: "PD3：用 DPU 在请求执行前预取，消除解耦内存的 cache miss"
full_title: "PD3: Prefetching Data with DPUs for Disaggregated Memory"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-sankhe.pdf]]"
source_md: "[[nsdi2026-sankhe.md]]"
tags: [memory-disaggregation, prefetching, dpu-offloading, rdma, cache-miss-elimination]
updated: 2026-11-30
---

# PD3：用 DPU 在请求执行前预取，消除解耦内存的 cache miss

> **原题**：PD3: Prefetching Data with DPUs for Disaggregated Memory

## 核心问题与洞察

解耦内存架构里，计算节点只用本地内存做缓存，工作集放在远端。一旦 miss，就要走 out-of-core 路径：上下文切换、网络往返、响应轮询——比本地访问慢一个数量级以上。作者用解耦哈希表量化（§1，图 2）：1 GB 本地缓存下，吞吐从 5900 万 ops/s 掉到 200 万 ops/s，p99 尾延迟最多放大 5 倍。且即使叠上 LRU、pinned 元数据、Leap 式预取，miss 率依然很高。

既有缓解手段分三类（§1）：**算通重叠**（Redy 的异步设备抽象、AIFM 的轻量切换）只提吞吐不提响应时间；**计算下沉**（TELEPORT 算子下推、CompuCache 远端指针追踪）只对计算轻的操作有效且不消除 miss；**更好的缓存管理**（两级 LRU、pinned 索引）在冷启动与非规则访问下必然漏。预取方案 Leap 又有假阳性污染 cache 的问题。

**核心洞察**（§1，§4）：DPU 站在网络路径上，能在**主机执行这条请求之前**就看到它，因此可以「确定」而非「预测」miss——只要能从报文里解析出这次请求要访问的 key，再查一份「主机缓存里有什么」的视图，miss 就是确定的集合运算结果，假阳性的根源（猜测）被消除了。而 DPU 同时具备 RNIC，能直接从 NIC 发 RDMA 读，这就是到远端内存的**最短路径**：早发现 + 快取回 = 预防式预取。

## 核心设计

四个部件（图 3）：Request Parser、Prefetcher（含 Host View）、Transfer Engine、Loading Zone。原型 15000 行 C++，基于 NVIDIA BlueField-3 的 DOCA Flow/DMA + ibverbs（§8.1）。

### 1. Request Parser（§5.1）
用户提供 `Parse(PktBuf, PktLen) -> List<Key, Op>`，把报文载荷翻成有序的 `(key, Read|Write|Delete)` 序列。为了不拖慢原有路径，**不做「先过 SoC 再转发」，而是在 NIC 内嵌交换机上按 5-tuple 过滤后镜像一份报文**给 DPU 核，parser 直接引用原报文载荷零拷贝解析。

### 2. Host View：确定 miss（§5.2）
维护**主机已缓存的 key 集合**（而非缺失集合）——因为大部分工作集在远端，这样集合天然小，才装得进 16–32 GB 的 DPU 内存。100 M 个 8 B key、80% 负载下，STL `unordered_set` 只有 370 万 ops/s、Abseil 630 万，远不够。优化叠加（图 4）：bucketized cuckoo hash + 大页 → 980 万；客户端批量请求合并成多 key 查找 → 2340 万；SIMD 比较 + `movemask` → 2700 万；**延迟算第二个 bucket / 延迟搜索**（只在第一桶未命中才做）再 +40%；两线程分片 → **7000 万 ops/s**。

**维护逻辑必须闭合**，否则会出假阳性（表 1）：客户端写、远端读响应回填、主机自行产生三类新增，以及客户端删除、回刷远端、主机自行丢弃三类删除。作者的处理很克制——前两者显式反映，主机自产生的没反映但也确实不在远端，预取会拿到错误返回而不会污染 cache；主机自丢弃只产生假阴性，走常规 miss 路径，无害。传输层在 DMA 写回前加读 key、DMA 读之后删写 key（表 2），并用 in-flight 表去重。

### 3. Transfer Engine：最短路径 + 零拷贝（§6.1，图 6）
两块 DPU 内存同时注册给 DMA 引擎和 RNIC，构成 request/response ring。请求 12 B 紧凑头（2 b op + 14 b id + 2 B region + 4 B offset + 4 B size）；写数据紧接头后。收侧预分配响应空间（6 B×请求数 + Σ读大小）作为远端 RDMA write 的落点，**因此 DPU 上没有任何数据拷贝**，单核就能跑满。批处理是 ring 的自然产物，不牺牲延迟。预取请求只需 `(op, id, key)`，远端服务器用 parser 建好的 key→地址映射取数，回包带 `Size|State|Key`；State 只有 PRODUCED/CONSUMED 两态，供 Loading Zone 用。

### 4. Loading Zone：把命中路径做到内存速度（§7，图 7、图 9）
`CheckAndReturn(Key, DestBuf)` 非阻塞：在预留的 ring buffer 里扫到就拷走，否则返回 0，绝不等待在飞的预取。关键设计是**消费者各持一份 LocalHead**（复制 Head），扫描到 Tail 为止，因此**彻底消除 head contention**；同 key 竞争退化成对单个二值状态的一次 CAS。16 线程下达到 **1.5 亿次调用/s**（相对自旋锁基线 224 倍、无锁基线 35 倍），而常规无锁 ring 只到 500–1000 万，够做 I/O 但不够追上内存执行。

## 关键证据

平台（§8.1）：BF-3（200 Gbps、8× ARMv8 A78、32 GB DDR4）作计算节点 NIC；主机 EPYC 9254 24 核 + 128 GB DDR5；客户端与内存服务器经 200 Gbps ConnectX 连接。三个应用：开放寻址哈希表（YCSB，10 亿 key，95% 读）、数据库 page server（10 M × 4 KB 页，随机读）、微软生产 KV 缓存 Garnet（RESP benchmark，4.25 亿 key）。基线为同步 RDMA、Redy、Leap。DPU 侧只用 4 核（1 DPDK + 1 Transfer Engine + 2 Host View 分片），**主机侧 0 核**，PD3 缓冲区共 128 MB。

- **小对象（图 10、图 11，§8.2）**：均匀访问下哈希表 2600 万 ops/s，比同步 RDMA 高 **26 倍**、比 Redy 高 **2.2 倍**；Leap 在均匀访问上完全无收益（防污染而不预取），在 Zipfian（q=0.99）上只有 15%。Redy 相对同步 RDMA 最多快 9.5 倍。
- **大对象（图 12）**：page server 是带宽受限的最坏情形，PD3 相对同步 RDMA **+65%**、相对 Redy **+33%**——增益明显收窄，因为此时瓶颈已不在 miss 处理而是链路。
- **生产服务（图 13）**：Garnet 因 RESP 协议禁止单线程多请求在飞，Redy 的批处理反成负担（比同步 RDMA 还差，同步反而高 1.4 倍）。PD3 把 RDMA 优化挪到后台 DPU、前台只留 `CheckAndReturn`，因此比同步 RDMA/Leap 高 **6 倍**、比 Redy 高 **8.5 倍**。
- **延迟（图 14–17）**：中位延迟降低 1.5–11 倍，p99 降低 1.8–10 倍。Garnet 阶段拆解（图 19）：命中路径 process+respond 共 500 ns，PD3 的 consume 只加 38 ns，而所有远端方案都要付 request+transfer 的 5.3 µs（同步 RDMA/Leap）或 6.1 µs（Redy）。
- **预取是主因（图 18，§8.3）**：关掉预取、仅保留 DPU 卸载 RDMA，性能不优于既有方案，相对完整 PD3 低 **12.7 倍**。开预取后与本地内存差距 **<10%**。
- **省下的主机核可用（图 20，§8.4）**：Redy 默认每应用线程配一个 I/O 线程，吞吐在 8 个应用核就饱和；PD3 可以开到 16 线程，哈希表 7300 万（+30%）、page server 140 万（+54%）、Garnet 530 万（+35%）。
- **内存下限（图 21–24，§8.5）**：Garnet 只需 **128 MB** 本地缓存（不到库大小的 1%）即追平本地内存性能；既有方案要缓存全库才行。降到 64 MB 明显退化，根因是 Loading Zone（<64 MB）里未消费的预取项被新预取挤掉——这是**解耦程度与性能之间无法回避的权衡**。
- **单点优化收益（§6.2、附录 A）**：DPU 直取相对「先转发主机再发远端」快 **24%**；Transfer Engine 传 64 B 记录达 **9400 万 ops/s 且不耗主机核**，主机发起的 RDMA 只有 6300 万 ops/s 且要 16 核。

## 隐含假设与批判性分析

1. **最大假设写在 §4 末尾：能从网络包解析出数据访问**。要求应用上报 key 语义，且只适用于 KV 存储、对象缓存、块/页存储这类「请求即若干 key 操作」的接口。复杂 SQL 查询直接不成立，作者自己承认需要应用协同设计（co-design），通用性弱于 Leap/AIFM 这类应用无关预取器——这是用一个尚未实现的「DPU 上通用 fallback 预取器」的承诺换来的。
2. **Host View 的一致性只是「尽力」**：主机自行产生的数据既不入 Host View 也只是假阴性；主机崩溃而 DPU 存活时会留下陈旧 key（§5.2 Failure Discussion，作者明说留给未来工作）。也就是说「零假阳性」的论证依赖「主机的静默变更在远端不存在」这一巧合，一旦应用在本地生成并同时写远端数据，就会出现假阳性污染。论文没有测这类应用。
3. **规模与并发都很小**：单计算节点、单内存服务器、200 Gbps 一条链路；Host View 只演示到 100 M key / 2 个分片核（BF-3 有 8 核），但附录只给了 2 线程数据，多分片扩展性与「亿级 key 真实工作集」的元数据开销没有实测。真实线上动辄数百亿条目，100 M 的演示规模不足以支撑「可扩展到云数据系统」的论断。
4. **收益高度依赖访问分布与协议约束**：均匀随机访问是 PD3 最有利的场景（因为它是确定预取），page server 的增益就掉到 65%/33%，说明**带宽一旦成为瓶颈，预取只能提前发起而不能变出带宽**。Garnet 上 Redy 反而变差，也提示基线对协议差异很敏感，横向倍数不宜直接外推。
5. **前提是「有 nominal 本地内存」**：128 MB 追平本地内存这个结论是在 Garnet 的 8 B key/8 B value 语义下取得的。100 亿 key 的场景里 Host View 自身就要吃掉可观 DPU 内存，Loading Zone 也要 64 MB 以上才不塌，二者与真正的「零本地内存」目标仍有距离。
6. **未测的内容**：没有冷启动阶段（Host View 冷、Loading Zone 空的瞬态）单独刻画；没有多租户/多应用共享一个 DPU 时的 parser 与 Host View 隔离（作者只提了一致性靠单核串行）；没有与 CXL 内存池这类 load/store 式解耦的对照，而在那种形态下「从 NIC 取数」这条最短路径根本不存在；也没有预取放大（一个请求带很多 key 时把远端打爆）的流量分析。
7. **口径提醒**：正文里大量「N faster / N lower」是原文 `×` 被解析丢失后的结果（见解析瑕疵），引用时不要当作「N 个百分点」。

## 关联脉络

- **解耦内存谱系**：Redy（远端内存作异步设备，本文主要基线）、AIFM（应用集成 far memory）、Leap（Boyer-Moore 投票式预取，本文的直接对手）、Cowbird（把解耦搬运算卸载到 SmartNIC）、TELEPORT / Farview（算子下推）、Sherman / DEX / CHIME / SMART / dLSM（解耦内存上的索引结构）。PD3 的差异化是**把预取器放到网络路径上，用「确定 miss」替代「猜 miss」**。
- **DPU/SmartNIC 卸载谱系**：LineFS（文件系统）、DDS/DPDPU（远端存储读）、SmartShuffle（shuffle）、Gimbal（多租户 JBOF）、Xenic（事务并发控制）。PD3 与 DDS 同门（同一作者组），但对象从存储变成内存，路径也从读盘变成 RDMA 读。
- **与同批工作的关系**：[[OneSidedMW-NSDI26]] 同样把 RNIC 当作解耦内存的控制点，但它在**远端内存侧**做内存管理（分配/回收/权限），PD3 在**计算侧 NIC** 做预取；两者正交且可叠加——PD3 负责「早点把数据拉过来」，OneSidedMW 负责「远端那份内存怎么高效安全地管」。[[MemChannel-NSDI26]] 处理的是交换机式 CXL 内存池的传输层与拥塞，PD3 的路径假设是 RDMA 而非 CXL fabric，可互补地看「解耦内存的数据通路到底卡在哪一层」。[[Sandook-NSDI26]] 把存储侧的延迟不稳定性收进一个逻辑集中的控制面，与本文「把 miss 从关键路径搬走」是同一类延迟治理思路的不同层。
- **技术族归属**：属于 [[Disaggregated-Memory]] 与 [[RDMA]] 交叉的「计算侧缓存治理」支线，同时可放进 [[Cache-Eviction]] 讨论的「避免 eviction/miss 而非优化 eviction」范式，以及 [[Programmable-Data-Plane]] 的「在 NIC 上做应用语义解析」谱系（parser 的思路和 P4 的可编程解析同源，只是解析对象从报文头变成请求语义）。
