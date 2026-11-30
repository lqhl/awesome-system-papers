---
type: paper
title: Declarative IO：用声明式接口跨越 HDD 的 IO 墙
full_title: "Scaling the IO wall with Declarative IO"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-athlur.pdf]]"
source_md: "[[osdi26-athlur.md]]"
tags: [declarative-interface, hdd, distributed-storage, maintenance-tasks, io-scheduling, erasure-coding]
updated: 2026-11-30
---

# Declarative IO：用声明式接口跨越 HDD 的 IO 墙

> **原题**：Scaling the IO wall with Declarative IO

## 核心问题与洞察

HDD 容量在 HAMR 推动下继续猛涨（近期 40 TB、2030 年有望 100 TB，十年内每 TB 成本再降 **6×**），但**每设备的 IOPS/带宽基本不变**（§2.2）。于是 IO supply per TB 单调下滑，形成**IO 墙（IO wall）**：在维护任务只能占用 50% 磁盘带宽的常见假设下，命令式 I/O 的系统最多只能部署 **36 TB** 盘（图 1a、图 3）。这不是容量问题，而是"更省的盘用不上"的成本、功耗、机位问题。

作者对六家超大规模厂商的实测给出一个反直觉结论（§3.2）：**缓存之后的 HDD IO 里有 45–70% 来自维护任务**（scrub、GC/compaction、重建、rebalancing、transcoding、geo-replication、fsck、short-stroking）。这些任务不延迟敏感，但**缓存对它们基本无效**——单个任务内部几乎无复用，跨任务的复用距离又太远。

关键量化分析（图 7）来自 Google 2025 年公开 trace：允许在 24 小时窗口内延迟/重排请求时，缓存之后的磁盘读流量中约 **24%** 是冗余的；窗口拉到 7 天则约 **42%**。但若仅靠缓存去吃掉这份复用，用 LRU stack distance 算出的 MRC 指出需要额外 **6% 的集群容量（1 EB 集群中 66.5 PB）**——比典型超大规模厂商的缓存量大一个数量级。也就是说，**复用存在，但缓存的"保持时间"够不到它**。

**核心洞察**：维护任务在三个维度上天然灵活——**顺序**（读哪些块先后无关）、**时间**（deadline 前读完备即可）、**数据**（rebalancing 只需"搬够量"，不必是特定块）。命令式的 `read/write`、`get/put` 把这三个自由度压成"现在读这一块"。更致命的是组织性问题：维护任务来自不同团队、不同层（块级 scrub vs 数据库 GC），跨团队/跨层/跨组织的显式协调不可行。所以解法不是更好的调度器，而是**换接口**：让任务把灵活性声明出来，由存储系统集中编排，把"跨度数周、缓存不中"的复用变成"跨度数分钟、缓存必中"的重叠读。

## 核心设计

### 1. Declarative IO 接口（§4，图 8）
```
void declare(list<BlockSet> read_sets,
             size_t sets_needed,
             time_t deadline,
             void callback(list<BlockSet> sets_selected, bool overloaded));
```
- `BlockSet` 是"同一时刻需要的数据组"（如一个 stripe、一个文件、一个 EC 组），`read_sets` 是组的列表——组内原子、组间自由，这就是**顺序灵活性**。
- `sets_needed` 表达**数据灵活性**：只声明"从这些组挑 N 个即可"（如 capacity balancing 声明整盘候选、只要搬够量）。
- `deadline` 表达**时间灵活性**，可从数小时（高优重建）到数周（scrub）。论文明确指出：**声明越长的 deadline，省得越多**。
- `callback` 只回传 BlockSet 的 ID 列表而**不回传数据**：任务自己再用命令式读去取。这把一致性、权限、失败处理全部复用现有机制（如 lease），而不是让存储替任务搬数据。
- 扩展：可声明**文件段**（path, offset, length）三元组，由元数据服务在声明时刻翻译成块集合——因此声明是**声明时刻的快照**，之后追加的块不包含在内。

### 2. 一致性边界（§4.4，图 11）
面向 **append-only、sealed block 不可变**的分布式存储（超大规模厂商的主流形态）。于是只需推理 rename/append/delete/权限变更：
- **删除**：回调可能给出已被删的块，任务继承命令式读的既有保证；若一个 BlockSet 全被删则做 **callback elision**。
- **追加**：声明不知道后续追加，任务必须发新声明（这与命令式迭代器遇到新文件是同类问题）。
- **权限变更**：回调后任务重新取元数据做权限检查，只会减少节省、不影响正确性。
- 三类边角：**相关磁盘故障**（高优重建应直接用命令式）、**算力不可用**（最坏只是多一次 IO）、**IO 尖峰与 metastable failure**（作者承认存在，但认为风险不高于"用超大缓存"）。

### 3. DINGO 的 IO Planner（§5，图 12–13）
声明不发给存储节点而发给 **IO Planner**；每个调度 quantum 决定履行哪些 BlockSet，并 dispatch 回调。
- **rate-based 调度**：为每个声明算出"按时完成所需 IO 速率"，按速率从高到低调度，直到本 quantum 的 IO 配额用尽。已被调度过的块记为 "saved"、不占配额；**全 saved 的声明也照样调度**（成本为零）。声明内部优先选"本 quantum 剩余 free block 最多"的 BlockSet——于是**数据灵活性越大，能拿到的免费块越多**。优先级明确：**保 deadline 优先于找复用**（找复用是 NP-hard，而错过 deadline 会退化成命令式读，代价更大）。
- **dispatch 解耦缓存空间与调度周期**：为保持"同 quantum 内每块只读一次"的假设，缓存必须容下该周期所有 saved 块；而调度器复杂度是 O(BlockSets)，quantum 不能太短。于是把已调度的 IO 再切成若干**重叠 dispatch group**，在 quantum 内均匀触发回调，缓存只需容下一个 group 的 saved 块。剩下的配额默认不排（留给更高优 IO）。
- **EC 组索引的 dispatcher**：朴素找 group 是 O(已调度 BlockSet²)，不可行。DINGO 为每个 EC 组维护"访问它的在途 BlockSet 列表"，把复杂度降到 **O(已调度 BlockSet)**。
- **显式缓存管理**：不干预时实际省下的 IO 少于规划值（块被驱逐或根本没进缓存），且短时间重复读还会污染缓存（误判为热块）。于是每轮 dispatch 发 **cache directive**，把块钉进一小块**专用缓存区**整个 dispatch round。容量估算：2 MB/s/TB 维护读、悲观到"零重叠 + 派发后 1 分钟才发读"只需 **120 MB per TB**，钉 2 分钟需 240 MB per TB——1 EB 集群的悲观上界 **240 TB**，比"纯缓存要 66.5 PB"低两个数量级。

### 4. 写法指导（§4.3，图 9–10）
- **scrub**：错误写法是"按命令式的节奏逐次声明"，只暴露极少时间灵活性、零顺序灵活性；正确写法是"一次性声明全部块 + 一个月 deadline"。
- **capacity balancing**：应声明**所有可能搬的块**（可能整盘）并只要求搬够 N 个——盘越大候选越多，数据灵活性越大，这是"大容量盘反而更省 IO"的反直觉推论。

## 关键证据

**HDFS 原型**（§6.1）：10 台 SuperMicro 4042G-6RF（64 核、128 GB、3 TB HDD、40 GbE IB），每盘限 10 GB 内存即 **2 GB per TB**（模拟大容量系统的缓存/容量比），初始 80% 占用（18 TB，25% 三副本 + 75% RS-3-2-1024k）。维护负载按 hyperscaler A 分布裁到 4 个 HDFS 任务（rebalance、reconstruction、scrub、transcode），容量与时间各缩 1/8，跑 **81 小时**（相当于缩小规模的一个月），调度配额 **120 MB/s**。

- **总节省**：DINGO 每逻辑字节只从盘上读 **0.74 字节**，即字节读量降 **26%**（规划期内的 saved IO 为 28%，被缓存 miss 与元数据噪声吃掉 2 个点）。
- **前台影响**：客户端平均吞吐 6.36 → **6.82 MB/s**；P50 读延迟均值 **86 vs 167 ms**、最差 **423 vs 587 ms**；P99 均值 **832 vs 1181 ms**、最差 **4969 vs 6877 ms**。命令式基线的尖峰来自小时 20 与 60 附近的重建事件（无集中限速）；DINGO 的尖峰来自小时 40 附近密集 transcoding 的**写**IO——作者承认调度器只限读带宽，是需要未来整合写/CPU/网络的局限。
- **100 PB 模拟器**（§6.1）：7.5 GB 文件、256 MB 块、80% 占用、3 副本 + 6-of-9 + 30-of-33 EC、维护读需求 **2.0 MBps/TB**、30 天、3 小时步长。模拟器与 HDFS 实测的节省率差异在 **5%** 以内。
- **IO 墙**：48 TB 盘下命令式需 **64%** 磁盘时间，DINGO 把 Cluster A 压到 **34.8%**（识别出至多 **45%** 冗余字节）。由此 Cluster A 可部署 **64 TB** 盘（**1.7×**），Cluster B 到 **58 TB**（**1.5×**）。
- **接近下界**：与"知道全部未来声明、无配额、无 deadline"的 Optimal 下界相比，两个集群都在 **5%** 以内。
- **可扩展性**：1 EB 集群、2 MBps/TB、1 小时 quantum，在单台 PowerEdge R640（240 GB 内存）上 **15 分钟内**找到全部 dispatch group，峰值内存 **205 GB**。
- **节省归属**（图 17）：reconstruction 因 deadline 最短、常驱动 quantum 选块，其他任务搭便车；**rebalancing 做到完全免费**——它时间灵活性不如 transcoding/GC/fsck，但数据灵活性最好（声明多于所需、每次只要一块）。另有 26% 的 scrub 声明读是**不必要的**：那些块随后被 GC/transcoding 删掉了，命令式系统则无差别全读。
- **敏感性**（§6.4）：1 MBps/TB 时维护读占盘时 **22%**，命令式到 3 MBps/TB 就超 **90%**（物理上已无法服务前台 IO）。盘时降幅在 Cluster A 为 **39–51%**、Cluster B 为 **28–46%**，**需求越高省得越多**。deadline 从 1 天放到 7 天使盘时再降 **7%**。额外工作量几乎免费：Cluster B 可多 scrub **4×** 数据、两集群多跑 **2× GC**、Cluster A 多 rebalance **4×** 而总 IO 仍低 **45%**；昼夜配额波动下实际用 IO 始终低于阈值。

## 隐含假设与批判性分析

1. **"45–70%"是把未识别 IO 全算作应用 IO 的下界，且六家厂商数据不可复核**：论文明确说这是 lower bound。但 §3.2 又指出 hyperscaler B 的 Cluster 1 里**大容量存储层自己只贡献 43.9%** 的维护 IO——超过一半发生在别的层、由别的团队产生。这意味着 DINGO 要拿到全部收益，必须让**跨层跨组织的所有任务都改用声明接口**，而 HDFS 原型只覆盖一个存储层。§1 说"显式协调不可行"，那"让所有团队改写维护任务"的组织成本同样不容忽视，只是被推到了接口层。
2. **收益高度依赖 append-only + sealed block 不可变这一强前提**：可变的原地更新（数据库页、cow 之前的 inode）无法纳入。LSM compaction 与对象存储 transcoding 恰是"写新 + 删旧"，能套进来；而本地文件系统、可写块设备与中小规模集群不在适用范围内。
3. **26% 的"scrub 读是不必要的"暗示了一个更激进的替代方案**：若 GC/transcoding 写入时能主动通知 scrub"这些块即将消失"，这 26% 的读可以完全不发。DINGO 靠"延迟到 deadline 前才读、让删除先发生"实现，本质是用**延迟**换"跳过已删块"。这引出未讨论的风险：**deadline 拖到接近末尾时，若那段时间 IO 供给骤降（如前台突发），就会大批量违约**。作者说实践中没违约，但敏感性实验里配额变化是平滑昼夜曲线，不是阶跃或故障。
4. **`sets_needed` 的数据灵活性对正确性有隐性要求**：capacity balancing 声明"整盘候选、只要搬 N 块"是安全的，因为它对数据无偏好。但如果一个任务**有**偏好却声明了超出实际的灵活性（例如想让新数据优先分层），DINGO 会挑"最方便复用"的块，可能长期恶化分层效果。论文只给了两个正面例子（scrub、rebalancing），没有讨论"错误或过度使用数据灵活性"的后果，也没给出如何审计声明真实性的机制。
5. **缓存 directive 把系统绑在一个可被指令控制的缓存上**：作者自己观测到"不干预时省得比规划少"，即收益依赖缓存尊重 pin。真实超大规模缓存（CacheLib、Kangaroo、Baleen）有自己的准入策略与多租户配额，"预留一小块专用空间"在**多租户共享缓存**里要与别的租户争——论文的 120–240 MB/TB 估算没把这块挤占成本计入。
6. **单点 IO Planner 与 metastable failure**：全部声明集中在 Planner，1 EB 规模峰值 205 GB 内存、15 分钟算一次 1 小时 quantum——余量只有约 4×，且这是**单机**。若 Planner 慢一拍或内存不足，声明积压会退化成命令式读；作者承认可能出现类似缓存的 metastable failure 却不认为风险更高，但缓存的失效是**渐进**的、Planner 失效是**集中式**的，爆炸半径不同。
7. **与作者自述局限的差异**：作者列的是"只限读带宽""未来可整合写/CPU/网络指标""deadline 需匹配 SLO"。本文认为更关键的是**收益的组织前提**：DINGO 的技术设计（rate-based 调度、EC dispatcher、cache directive）扎实且接近 Optimal 下界，但 26–51% 的收益要求**全数据中心所有层的维护任务统一改接口**，更像生态迁移问题而非系统问题。论文最有说服力的反而是那个**不需任何人改接口**的观察：36 TB 的 IO 墙是真的，缓存救不了。

## 关联脉络

- **思想先驱**：Duet（用 page event 告知本地维护任务"新数据在缓存里"）与 Quartet（把 map-reduce 子任务的 IO 重叠调度到一起）——两者都只在**单机 / 单一作业族**内重叠，DINGO 提升为**跨任务、跨层的分布式接口**。
- **互补而非竞争**：盘内 freeblock scheduling 与 unobtrusive disk maintenance（重排低优 IO，声明式读仍会经过它们）、semantically-smart disks（推断文件系统结构做放置/安全删除，改了"盘的智能"却没改接口）、数据库 shared scans（更高层合并请求，覆盖不到块级维护）、以及针对单个维护任务减 IO 的工作（Morph 的文件生命周期冗余管理、Okapi 的解耦条带与冗余分组）。
- **IO 墙的上游成因**：Pacemaker（磁盘自适应冗余）与 HeART（磁盘可靠性异构利用）都指出"维护策略必须随盘变化"，DINGO 补的是"维护 IO 必须随盘变化"。
- **同期存储侧工作**：[[DeLFS-OSDI26]]（内核文件系统的多核可扩展性）、[[Oxbow-OSDI26]]（把 journaling 下推到 CSD）、[[WiseCode-OSDI26]]（宽条带向量码——其 EC 布局正是本文 dispatcher 依赖的"EC 组"抽象的现实来源）、[[LogDrive-OSDI26]]（可组合持久性）。
- **系统与实现基础**：[[HDFS]]（append-only 原型基座与基线）、[[RocksDB]]/LSM（compaction 是最典型的"写新删旧"型维护任务，也是 26% 无谓 scrub 读的来源）、[[Ceph]]（同为 append-only 的对象/块存储路线）。
