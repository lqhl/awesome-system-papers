---
type: paper
title: Duhu：让分布式数据处理框架以 pass-by-reference 直接共享分离式内存
full_title: "Duhu: Shared Disaggregated Memory for Distributed Data Processing Frameworks"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-men.pdf]]"
source_md: "[[osdi26-men.md]]"
tags: [disaggregated-memory, cxl, pass-by-reference, object-store, ray]
updated: 2026-11-30
---

# Duhu：让分布式数据处理框架以 pass-by-reference 直接共享分离式内存

> **原题**：Duhu: Shared Disaggregated Memory for Distributed Data Processing Frameworks

## 核心问题与洞察

分布式数据处理框架（DDF，如 Ray、Spark）用**内存对象存储**在节点间传递不可变的中间数据，以获得调度灵活性、复用与容错。但它采用 **pass-by-value** 范式：任何节点要访问对象，必须先把对象从对象存储拷到本地内存（§2.1）。这笔开销有三重：序列化/反序列化的 CPU 周期、网络带宽，以及**内存膨胀**——作业执行所需内存远超其真实数据足迹（输入 + 输出 + 中间数据），因为同一份不可变对象在集群里存在多份物理副本。

早先的 Ray/Ciel/Distributed PyTorch 已在 RPC 里传"引用"（key）而非值，但因为它们不面向共享分离式内存（SDM），**服务端仍会先 fetch 一份本地副本**，所以既不减少网络传输也不减少内存足迹（§9）。Duhu 的立场是：真正的 pass-by-reference 需要**能够被 load/store 直接寻址的共享内存**，也就是 SDM。

关键设计抉择是**主动放弃硬件全局缓存一致性**（§2.3）。作者把硬件一致性称为 **Coherence Tax**：**落后者惩罚**（MESI 写共享内存要向所有 sharer 收集失效确认，写延迟由最慢 sharer 的尾延迟决定）、**带宽税**（每次 cache line 写/取都带状态更新，对不可变大对象的批量搬运是纯浪费）、**复杂度墙**（PB 级分离内存要为每条 cache line 在片上 SRAM 维护目录/探听过滤状态，不可承受）。因此 Duhu 面向**无全局一致性**的 SDM——具体是 CXL 2.0 Type 3 内存扩展器（只有节点内一致性），这也让它能跑在现成内存刀片上。代价是把一致性责任推给软件，引出两条洞察：

1. **数据与元数据不对称**（§1、§3.1）：对象数据**不可变**（只在创建时写一次），元数据**可变**（每当别的节点取引用就变），且数据访问的频率与体量远高于元数据。于是设计原则是"**共享数据，但不共享元数据**"——数据无需协调，元数据用单点所有权串行化。
2. **无一致性意味着 SDM 不能用来做通知**（§3.1）：一个节点写 SDM 时另一个节点收不到任何信号，连 `MWAIT` 都不能用于 SDM。因此跨节点通知必须走传统网络，而**数据搬运走 SDM**——这一组合正是 Duhu-Channel 的核心。

## 核心设计

### 1. 分段所有权（§4，图 3）
SDM 被划为多个 **segment**，每个有唯一 owner 节点独占其元数据读写权，非 owner 通过 RPC 请求 owner 代为操作（表 2）。作者明说他们**先试过"所有节点并发访问元数据"的方案，结论是在无缓存一致性下开销与复杂度都不可接受**——Duhu 本质上是把这份复杂度收拢进了 Duhu-Channel。

每个 segment 含四区：Duhu-Channel 区、WAL、元数据区（hash map：对象 ID → 地址、大小、**持有引用的节点 bitmap**）、数据区。对象数据与元数据**同段共置**，好处是故障时同生共死，且分配与回收的元数据 + free list 更新都由同一节点完成，无需协调。

### 2. 免协调的数据访问（§4.1）
所有节点把 SDM segment 映射到**相同虚拟地址**，解引用 `DuhuPtr` 无需额外地址翻译。一致性靠两点：创建者用**非临时写指令**（如 `_mm512_stream_si512`）按 cache line 对齐写入 SDM，写完之后从 SDM 必然读到完整一致的版本；`GetObj` 在返回指针前**失效对应 cache line**——这一步不能省，因为对象会被释放、同一 SDM 地址会被新对象复用，节点缓存里可能残留**上一个对象**的脏数据。这是"对象不可变"论证的唯一致命漏洞，作者把问题精确归结到"首次访问前失效"。对象拷贝是**异步**的以形成流水线。

### 3. Duhu-Channel（§5，图 5）
一个 channel 连接一对 client/server Duhu-RM，在 SDM 中放一个**环形缓冲**：n 个 64 B（cache line 大小且对齐）的 slot，可同时有 n−1 个在途请求。单个 channel 同时承载请求与响应，以**最小化工作集、降低节点 cache 压力**。slot 内含消息长度、`OBit`（所有权位）与 `V Bit`（版本位，供故障恢复判断是否可重放）。消息限制在 **63 B** 以内——作者称当前所有跨节点请求都小于 63 B，更大负载可通过传 SDM 引用解决。
- **client 提交**（算法 1）：用 CAS 预留 slot（`CHead`/`CTail` 保证不覆盖在途 slot），打包消息、置 OBit 给 server，然后用非临时写 + store fence 原子写入 SDM；收到响应时翻转 V Bit。
- **server 派发**（算法 2）：轮询 `SHead` 指向 slot 的 OBit，读前必须先 `InvalidateCacheline`（否则可能读到本地缓存旧值，并需 memory fence 防 load 重排）。两个工程细节：**退避**——用 Timer 跟踪距上次收到请求的时间，超时则把 channel 标为 IDLE 并阻塞轮询，client 在 IDLE channel 上发请求时额外发一条网络消息唤醒（避免频繁轮询干扰其它节点访问 SDM）；**派发到固定线程**——RPC 带 object ID，dispatcher 用它选线程，保证同一对象的操作按 WAL 顺序执行。

### 4. 引用计数与 GC 安全（§4.2）
pass-by-value 下每个节点独立 GC 自己的副本是安全的；pass-by-reference 下多节点共享一份，框架原有 GC 逻辑会**误删**。Duhu 要求 DDF 在丢弃引用时调用 `DropRef`（并在 `DuhuPtr` 析构函数里自动触发以减少集成工作量），引用计数归零才回收——这是为"不改变 DDF 逻辑"所付的最小代价：**API 语义上仍要求 DDF 显式表达"我不再用了"**。

### 5. 故障恢复（§6）
三条不变量：① 所有 RPC 执行前先写 WAL；② `Alloc()` 返回引用前必须已用非临时写 + `sfence` 把元数据更新刷到 SDM（防止恢复后把在用内存重新分配）；③ channel 最多 k 个在途请求以保证重放幂等。**内存刀片故障**：数据与元数据一起丢失，交给 DDF 的 lineage 重算；新增复杂度只是节点可能持有指向已失效刀片的指针，Duhu 要求 OS 在访问时产生 **SIGBUS** 并捕获后调用 DDF 的"对象不可用"例程。
- **节点故障**：orchestrator 重分配该节点的 segment，新 owner 遍历元数据 hash map 重建分配器状态，再按时间戳**倒序**扫描 WAL 为每个 channel 找出最后 k 条重放（channel 至多 k 个在途，更老的必已被处理）。正确性靠 **V Bit 比对**：重放前重载 slot，版本位与 WAL 一致说明 client 未复用该 slot（最多重放 k 条而版本位在 k 条内至多变一次）。幂等性：`GetRef`/`DropRef` 是 bitmap 位操作天然幂等，`CreateId` 重放返回记录的 key，`Alloc` 先查对象 ID 是否已存在。最后广播失效消息让其它节点清理失效节点的引用位。恢复时间由 SDM 访问主导，主要成本是元数据字典扫描与 WAL 重放。

### 6. 与 Ray 的集成（§7）
只改 Ray 的 object manager 一个模块：`PushLocalObject` 改为惰性分配并移入 Duhu SDM、`GetRef` 不再构造本地副本而是取 SDM 指针、`FreeObject` 改调 `DropRef`。一个重要优化是**惰性拷贝**——很多 Ray 对象只被创建者访问，故 `Alloc` 延迟到"远程节点要访问"或"创建者遇到内存压力"时才执行。

## 关键证据

集群为 4 台服务器 + CXL 外接内存池（§8.1）。每台 **4× Intel Xeon Gold 6530、512 GB 内存**、Linux 6.6.0、服务器间 **100 Gbps**；SDM 是 **FPGA 早期原型，128 GB、约 10 GB/s、600–800 ns 延迟**。内存池划为 **16 个 segment**，每 segment 预留 65,536 个 WAL slot、WAL + 元数据占 8 MB，合计约 128 MB。容器切分（每容器 12 核 / 30 GB，8 核用于计算）并落在不同 NUMA 节点；服务器内用 `tc` 把容器间带宽限到 5 Gbps，使网络总带宽等于 SDM 带宽（10 GB/s ≈ 80 Gbps）以保证公平。基线为未改动的 Ray，对比 Exoshuffle。

- **FlexShuffle 端到端（图 6、图 7）**：4 阶段 shuffle（32 map + 32 reduce，8/16/32/64 GB 数据配 0.75/1.5/3/6 GB 本地对象存储），JCT 最高改善 **3.39×**；逐阶段看，第一个 reduce 阶段因要把全部中间数据拷进 SDM 反而更慢，后续阶段快 **3.59–13.81×**。64 GB 场景下首次拷贝成为主导，FlexShuffle 反而比 Exoshuffle **慢 1.01×**——作者如实报告了这个负结果。
- **FlexShuffle 离不开 SDM（图 8）**：把 FlexShuffle 放到无 SDM 的本地对象存储上，单阶段 shuffle 的 JCT 高 **13.34–24.69×**（数据必须 spill 到 SSD 再读回）。
- **未来更快的 SDM（图 9）**：用单机 NUMA 模拟（节点 0/1 当服务器、节点 2 的 100 GB 当 SDM，最多 32 GB reduce 数据），NUMA 版 FlexShuffle 比 CXL 版再快 **1.10×**，且始终优于 Exoshuffle **2.43–5.79×**。这为"随 SDM 硬件成熟收益会变大"提供了量化依据。
- **Modin + TPC-H（图 10、图 11）**：SF10、3.4 GB Parquet 输入、每节点对象存储 5 GB。整体平均 **1.08×** 提升；在中间数据量大的"大查询"上提升最明显，最好的 4 条查询平均 **1.26×**、最高 **1.30×**；但小而快的查询（<10 秒、数据能装进本地对象存储）反而**慢 1.2×**，因为对象默认放 SDM，多付了访问延迟。作者据此提出应做"小对象/高频复用对象留在本地"的混合策略。
- **Duhu-Channel 微基准（图 12）**：延迟 **3.8 µs** 且支撑 **300 万 RPS**；作为对比，RDMA（WriteImm，一次一个在途请求）在 100 万 RPS 时延迟 **11.74 µs**，TCP 更差。
- **对象传输（图 13）**：fan-out 基准（生产者建 200 MB float 数组、4 个消费者各在一台服务器上求和，其中 3 个远端），16/32/64 个 task group 对应 3.2→12.8 GB。Duhu-Ray 平均阻塞时间比 Ray 小 **2.80–4.29×**，因为 Ray 需搬运 3× 的数据（每服务器一份副本）。阻塞时间分解：生产者写入 SDM 占 **18.83%**，消费者取引用与获得访问权限占 **10.96%**。
- **部分访问（图 14、图 15）**：6.4 GB 数组、128 个任务各随机读 1/100 或 1/1000 并求和。读 1/1000 时 JCT 比读全集小 **4.45×**，而 Ray 几乎不变（其传输开销始终占主导）。代价是计算时间：Ray 的 compute time 约为 Duhu-Ray 的 **0.29×**——SDM 的延迟与带宽劣势真实存在，只是被省下的传输时间抵消了。

## 隐含假设与批判性分析

1. **"不改变 DDF 逻辑"的宣称略强于事实**。Duhu 要求 DDF 显式调用 `DropRef`（§4.2），并依赖 OS 产生 SIGBUS 触发失效处理（§6.2）；Ray 的三个方法语义都被改写。更关键的是，**不做惰性拷贝优化的 DDF 会退化为"所有对象先落 SDM"**——这正是 TPC-H 小查询慢 1.2× 的原因。
2. **对象不可变假设与"地址复用"补丁间存在残余竞争窗**。§4.1 的链条是：非临时写 → 写完全局一致 → `GetObj` 失效 cache line → 首次读必来自 SDM。但若对象跨多个 cache line 而失效只覆盖部分行（论文说"对象按 cache line 对齐"但未说清失效范围），或 `GetObj` 与首次读之间发生部分访问，仍可能读到复用前的旧数据。论文没有反复 alloc/free 同一地址并立即读的压力测试。
3. **故障恢复开销完全用"SDM 访问次数"估算而非实测**。§6.3.2 明说用访问次数作估算手段，主要成本是元数据字典扫描与 WAL 重放。真实恢复时间（有并发负载、cache 争用、orchestrator 传播延迟时）**未被测量**，而它恰恰是共享内存系统最敏感的用户指标（一次节点故障要暂停整个 segment）。且 16 个 segment 全在一个 128 GB 池里，元数据扫描量随 segment 大小线性增长，扩到 PB 时会恶化。
4. **评测的带宽配置把 SDM 的相对劣势人为抹平了**。§8.1 用 `tc` 把容器间带宽限到 5 Gbps，使"网络总带宽 = SDM 带宽 = 80 Gbps"，保证公平的同时也系统性**压缩了 Duhu 的收益**（现实中 100 Gbps NIC 快于 10 GB/s 的 FPGA SDM）。反向看，若 SDM 真是 10 GB/s，写密集的 shuffle 第一阶段就以 SDM 为新瓶颈——这正是 64 GB 场景慢 1.01× 的机制，但论文未做写带宽利用率分析。
5. **硬件外推与 Coherence Tax 都缺量化**。10 GB/s / 600–800 ns 相对本地 DRAM 是 4–16× 带宽劣势、3–6× 延迟劣势；所有核心收益（3.39×、13.81×）都在该 FPGA 原型上取得，"更好 ASIC 会更好"只靠一个 NUMA 模拟（1.10×）间接支撑——而 NUMA 有硬件一致性、延迟低得多，**无法暴露无一致性带来的软件开销**。另一方面 §2.3 三条税只有机制描述，没有"若用 CXL 3.0 硬件一致性会慢多少"的对照实验，读者只能接受转引 Hong 等 2025 的 coherence conundrum；相比之下 [[FORGE-OSDI26]] 之类工作在分离式缓存上量化了同步放大。

## 关联脉络

- **目标框架与新方案**：Ray（对象存储为 Plasma，直接基线）、Spark、Exoshuffle（基于 Ray 的 SOTA 分布式 shuffle，本文对比对象）、Modin（跑 TPC-H 的 dataframe）、Ciel 与 Distributed PyTorch（同样传引用但仍本地拷贝）。
- **SDM / CXL 谱系**：内存池化（Pond、Gouk 等）——chunk 至多分配给一台主机、**不共享**；内存分层（[[Memory-Tiering]]：Memtis、TPP、NOMAD、NeoMem）——把 CXL 当慢层而非共享介质；CXL 性能刻画（DirectCXL、ASIC-based CXL）。它们的共同点是**没有一个把 CXL 内存当作跨主机共享数据的介质**，这正是 Duhu 的空位。
- **无一致性共享的先行者**：Pasha（用 CXL shared memory 搭数据库）、Jain 等的混合一致性模型设计、更早的硬件不一致多处理器（Runnemede）。它们假设 CXL 内存同时具备一致与非一致区，且不面向具体的 DDF。
- **RDMA 上的分离式对象/KV 存储**：FaRM、FUSEE、Outback、Sherman、Deft、HERD、DrTM 系。作者在 §9 给出三条机制差异：RDMA 需提交 IO（无客户端 cache 一致性问题）、小传输（64 B）性能差、RDMA 内存服务器通常有算力可跑 RPC；而 SDM 只能被 load/store 访问、不能在内存端运行代码。与 [[Arctic-OSDI26]] 中 SMART/DART 的取向一致——那篇论文也明确排除 RDMA 索引。
- **far memory 与 DSM**：AIFM、Eden、Carbink、Fastswap/Infiniswap；经典 DSM（Alewife、TreadMarks、Munin、Shasta）。作者定位很锋利：**"我们的目标不是造共享内存，而是用共享内存"**。
- **同批次的相邻问题**：[[FORGE-OSDI26]]（内存分离缓存系统的同步放大，与本文的"元数据单点所有权"是同一枚硬币的两面）；[[Merlin-OSDI26]] 与 [[LAH-OSDI26]]（缓存淘汰层的数据面/控制面解耦，与 Duhu 的"共享数据、不共享元数据"在思想上同构：都是把易变的小状态集中、把不变的大数据分散）；[[Huang-CryptoFree-DB-OSDI26]]（机密数据库的地址映射优化，同属"用地址空间/映射技巧消除数据搬运"的思路）。
