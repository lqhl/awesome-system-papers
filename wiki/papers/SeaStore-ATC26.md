---
type: paper
title: "SeaStore：面向 CPU 高效 NVMe 性能重构 Ceph 存储后端"
full_title: "SeaStore: Redesigning Ceph’s Storage Backend for CPU-Efficient NVMe Performance"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857112.pdf]]"
source_md: "[[3828523.3857112.md]]"
tags: [distributed-storage, ceph, seastore, nvme, sharding, transaction-processing, cpu-efficiency]
updated: 2026-11-29
---

# SeaStore：面向 CPU 高效 NVMe 性能重构 Ceph 存储后端

> **原题**：SeaStore: Redesigning Ceph’s Storage Backend for CPU-Efficient NVMe Performance

## 核心问题与洞察

以 [[Ceph]] 为代表的通用分布式存储系统必须为文件、块和对象接口提供强一致性与故障恢复能力，因此每个对象写请求都需封装为包含对象数据、对象元数据、PG 日志（PG log）、PG 信息与用户自定义 KV 属性（omap）的完整事务并持久化（§2.1–§2.2，图 1–2）。然而，Ceph 现有存储后端 [[BlueStore]] 在高耐久企业级 NVMe SSD 上遭遇严重的小块随机写瓶颈与 CPU 低效问题（§3，表 1）：在单 OSD 4KiB 随机写基准中，BlueStore 在 8–16 线程下吞吐即饱和于 92.7K–95.8K IOPS，却消耗高达 1,620%–1,630% 的 CPU（相当于要跑满一块企业级 NVMe SSD 超过 300K IOPS 的持续随机写能力需要 51 个逻辑核）。

作者剖析了制约分布式存储后端随机 I/O 性能的三大结构性根因（§3.1）：
1. **异构紧耦合与单线程串行瓶颈（§3.1.1，图 3）**：BlueStore 将元数据与小对象存放在 [[RocksDB]] 中，依赖全局单线程 `bstore_kv_sync`（负责刷新 RocksDB WAL，CPU 占用接近 100%）与 `bstore_kv_final`（串行完成通知），导致前端 `msgr_thread` 与 `osd_thread`（单核利用率不超过 60%）严重空转；同时 RocksDB 后台 `rocksdb:high`/`rocksdb:low` compaction 线程会不定期抢占 OSD 核资源。
2. **缺乏面向单核的轻量级异步流水线事务（§3.1.2）**：即便将后端按核分片，传统 run-to-completion 模型在等待磁盘 I/O 完成期间会阻塞整个核心，但将其拆分为异步流水线又必须在不破坏事务顺序语义的前提下协调跨阶段 I/O 提交与冲突处理。
3. **高并发下的事务冲突与 CoW 开销（§3.1.3，表 2–4）**：单核内多事务并发重叠会显著放大元数据树节点冲突（64 PG 下每秒产生 123.6 次冲突，表 2）；为支持并发而普遍采用的多棵 CoW B+Tree 带来高昂节点复制与内存分配开销（仅额外维护 236 字节对象元数据 CoW 树即令 IOPS 下降 1.4K、每 IOPS 增加 445 次内存分配，表 3）；而将时序追删型的 PG log 放入通用 B+Tree 也会因频繁分裂合并导致 4KB 随机写 IOPS 下降约 20%（12.5K 降至 10.3K，表 4）。

**核心洞察**：在现代企业级 NVMe SSD 上，**减少主机端 CPU 开销的收益远大于适度增加设备端写入的代价**（§1、§4）。与其将整盘视作纯日志结构并承受沉重的主机端垃圾回收（GC）与 compaction 开销，不如围绕“每核独占分片 + 混合盘上布局 + 乐观流水线 + 无结构变更更新”重构后端，在利用 SSD 内部 FTL 吸收随机覆写的同时最大化单核 CPU 效率。

---

## 核心设计

**SeaStore** 完全舍弃了 [[RocksDB]]，与基于 [[Seastar]] 重新设计的 Ceph OSD 软件栈 **Crimson** 深度协同并已合入 Ceph 主线（§4–§5，图 4）。

### 1. 每核分片与混合盘上布局（Sharding with Hybrid Layout，§4.1，图 5）

- **基于 PG ID 的无锁核心分片**：利用 CRUSH 映射嵌入对象 ID（`POOL ID + PG ID + object name`）中的伪随机 `PG ID`，将磁盘分区划分为与逻辑核一一对应的独占分片（shard），每个分片独立运行控制面与数据面微任务（micro-task），彻底消除跨核同步锁。
- **分片化前缀压缩 CoW B+Tree**：每个分片维护独立的 **ONode 树**（变长键存储对象元数据、数据 LBA 与 omap 根）与 **LBA 树**（基于 `POOL ID + PG ID + 局部 LBA` 构成的 64 位定长键值映射 LBA 到 `PBA + 长度`），均采用支持前缀压缩的 CoW B+Tree，保证同 PG 局部性与多版本并发安全。
- **无 CoW 的内存块分配器**：可用物理块（PBA）由内存中的 AVL 树直接管理而不使用 CoW；若事务冲突回滚，仅需将已分配的 PBA 区间重新插回 AVL 树，待日志裁剪时再批量重排持久化为 B-Tree。
- **CBJ + RBA 混合布局**：每个分片包含 Superblock、**Circular Bounded Journal（CBJ）** 与 **Random Block Area（RBA）**。新建对象数据与新树节点直接并发写入 RBA；对 ONode 树与 LBA 树的增量修改（delta）及根节点则顺序追加至 CBJ，之后再通过轻量级的 trim 流程将 CBJ 中的 delta 合并写回 RBA 原位或新块。针对消费级或 [[NVMe-FDP]] 等对随机写敏感的 SSD，SeaStore 亦支持切换为纯追加写入的 journal backend 模式（§7）。

### 2. 协同乐观流水线处理（Cooperative Optimistic Pipeline Processing，§4.2，图 6）

SeaStore 采用基于微任务的五阶段乐观并发流水线，同 PG 事务严格按序完成，但在 I/O 等待时主动让出核心以提升单核吞吐：
1. **Prepare Transaction（PT）**：检索 ONode 与 LBA 树，分配新 LBA/PBA 并生成元数据 delta。
2. **RBA Write（RBAW）**：并行下发目标为 RBA 的新分配数据块与树节点写请求，无须等待前序事务排序（因每次分配的 PBA 唯一且冲突后可安全回收）。
3. **Prepare Record（PR）**：检查当前事务修改的 LBA/ONode 节点是否与在途事务发生冲突；若冲突则回滚并重新入队后续冲突事务（如图 6 中 TW 3 时刻 PG #1 的 Trans. D 因 Trans. A 冲突被回退），否则将 delta 打包为单条 CBJ 记录。
4. **CBJ Write（CBJW）**：顺序写入 CBJ 并更新尾指针；一旦进入此阶段即不再产生冲突，写完成即宣告事务提交。
5. **Post-Processing（PP）**：替换内存中的已修改树节点，定期将 CBJ 头指针刷入 Superblock，并在达到阈值时触发 trim。

- **协同批量提交（Cooperative Submission）**：当 `CBJW` 阶段正在处理前序写时，完成 `RBAW` 的后续事务记录（如图 6 TW 4 中的 Trans. B 与 Trans. C）会汇入待处理队列，待 CBJ 空闲或显式 flush 时批量顺序提交，有效摊薄串行写入延迟。
- **受控 Journal Trim**：trim 作为普通事务走同一流水线，读取（或直接命中内存缓存中的）CBJ delta 并合并更新回写至 RBA；因 CBJ 容量有界，最坏情况下的重写代价显著低于 RocksDB 全盘多层 compaction。

### 3. 基于无结构变更更新的降冲突机制（§4.3）

- **链表式日志布局（Linked Log Layout）**：每个 PG 使用一个保留 ONode 指向链表尾节点，将时序 PG log 条目（时间戳-事件内容）直接作为 delta 追加到 CBJ 尾节点中；仅当尾节点写满时才创建新节点并记录前向指针。从而把高频 log 追加与顺序裁剪彻底剥离出 CoW B+Tree 路径，免除树分裂合并与冲突重试。
- **Delta-Overwrite 就地覆写优化**：借助写请求附带的预分配提示（默认 4 MB）提前建立 LBA–PBA 映射，后续小块覆写不再修改 LBA 树，而是先将覆盖数据作为 delta 追加至 CBJ 并跟踪偏移，待 trim 时再覆写回 RBA 原物理地址，同时改善空间局部性与读性能。
- **读事务与核保持策略（§5、§6.3）**：读请求同样作为事务进入 `PT` 阶段取回元数据与数据，若在 `PT` 阶段与并发写共享数据/元数据冲突则取消重试；数据按可配置分块大小附带独立校验和。此外，Crimson+SeaStore 在 I/O 完成后短暂保留当前核心（小于 0.4 ms 窗口）以吸纳后续请求，减少频繁让核与调度开销。

---

## 关键证据

实验在单节点（AMD Threadripper 7960X、128 GB DRAM、Solidigm PS1030 1.5 TiB NVMe SSD、Ubuntu 24.04、Ceph Tentacle）上对比传统 `Original`（OSD + BlueStore）与 `SeaStore`（Crimson + SeaStore，除 §6.6 外默认单副本，§6）：

| 测试场景 | 基线设置与负载 | 核心量化结果 | 来源 |
|---|---|---|---|
| **4KiB 随机写扩展性** | 200 GiB 预填充 RBD，FIO 1–24 线程 | 1T 时 SeaStore 13.5K IOPS @ 100% CPU（Original 47.2K @ 约 800% CPU，即 5.9K/核）；8T 时 76K IOPS @ 800% CPU（9.5K/核）；24T 达 **174K IOPS @ 2,400% CPU**（逼近 SSD 持续上限，较 Original 约 95.8K 峰值显著提升；单核 IOPS 提升最高达 60%，随机写峰值提升最高达 70%） | §1, §6.1, 图 7 |
| **逐项技术消融** | 单逻辑核，FIO 1 job / 32 iodepth | 仅 `SHARD` 无冲突（TC=0）但低于 Original；引入 `+SP` 后 IOPS 达 9.5K（超 `SHARD` **2×**，TC=2,258/s）；`+DELTA` 使 TC 骤降至 262/s 且 IOPS 再升 **约 20%**；`+LOG` 将 TC 降至 221/s、MA 从 1,001 降至 498，总 IOPS 较 Original 提升 **约 50%** | §6.2, 图 8, 表 5 |
| **4KiB 随机读** | 关闭内部缓存近零，32 iodepth | 1T/2T 下 Original 虽达 62K/118K IOPS 但耗 290%/600% CPU（约为 SeaStore 的 3×）；4T 后 Original 饱和，SeaStore 随核扩展并在 16T 达 **270K IOPS**（多核超 Original **2×**，且平均节省 **25%** CPU） | 摘要, §6.3, 图 9 |
| **最坏场景鲁棒性** | 50 MiB 极小缓存 + 300 MiB CBJ，3,000s 4KiB 随机写 | 单核前 200s 缓慢回落并稳定在 **7.4K IOPS**（正常 13.5K），因频繁未命中读取元数据校验产生超 60 MB/s 读流量与高频未对齐 RBA 重写 | §6.4, 图 10 |
| **YCSB 混合负载** | 5,000 万条 1 KiB 记录（约 950 GiB），32 线程，2 GiB 缓存；SeaStore 用 12 核 vs. Original 不限核（均耗 1,250% CPU） | Workload A/B/C/D/F 下 SeaStore 吞吐至少达 Original **2×** 且显著降低 p99 尾延迟（避免 RocksDB 存 1 KiB 小对象引发的多层 SSTable 查找与 compaction） | §6.5, 图 11 |
| **三副本顺序读写** | 3 个 OSD（replication=3），FIO 1 job / 8 iodepth（512 KiB–4 MiB） | 顺序写达 Original 的 **93%–99%**；顺序读达 **63%–90%**（表中 512 KiB–4 MiB 为 65%–90%，因 SeaStore 尚未实现 read-ahead） | §6.6, 表 6 |

---

## 隐含假设与批判性分析

1. **核心前提依赖高耐久企业级 NVMe SSD**：SeaStore 的混合布局与 delta-overwrite 主动用设备端随机写与覆写换取主机端低 CPU 开销（§4、§6.4）。虽然作者指出 §7 已提供兼容消费级与 [[NVMe-FDP]] SSD 的纯日志模式，但全文核心评估均在企业级 Solidigm PS1030 上完成，未给出日志模式下或消费级/QLC SSD 上的 WAF 与寿命对比数据。
2. **微基准与单节点评估的边界**：为隔离存储后端瓶颈，§6.1–§6.5 主要采用单机单 OSD 单副本测试，且 §6.6 也仅在同机环回网络运行 3 个 OSD。真实多节点跨网络集群中，PG 分裂/合并引发的跨分片迁移同步（§7）及多副本网络扇出下的端到端性能尚缺乏实测验证。
3. **网络协议栈与分片不对齐限制线性扩展**：如 §6.1（图 7）所示，24 核下 IOPS 尚未达到完全线性，主因是通用 TCP/IP 网络栈无法感知 Ceph PG 映射，请求常先落入非归属核再转发至目标 shard，额外消耗 CPU。
4. **ONode 级冲突与小缓存回退敏感性**：Delta-overwrite 消除了大部分 LBA 树冲突（表 5），但并发写同一对象的 ONode 冲突依然存在，导致 4 线程以下平均延迟略高于 BlueStore，且小线程下因设备端重写导致 p99 尾延迟偏高（§6.1）；同时在极小缓存与极小 CBJ 配置下（§6.4），元数据和校验和重读会使性能从 13.5K 跌至 7.4K IOPS；此外，当前缺少顺序预读（read-ahead）拉低了大块顺序读性能（§6.6），且随机读空转等待（小于 0.4 ms 核保留窗口）引入了约 0.4 ms 基础延迟开销（§6.3）。

---

## 关联脉络

- **Ceph 存储引擎演进**：直接接替 [[Ceph]] 中的 [[BlueStore]]，消除其对 [[RocksDB]] 与内核/全局同步线程的依赖，并与面向高速 NVMe 重构的 [[Crimson]] OSD 协同成为 Ceph 下一代默认后端路径。
- **异步每核存储与日志设计**：承袭 [[Seastar]] 的 share-nothing 每核异步框架，与 [[DAOS]] 同属去中心化分片后端架构，但不同于 DAOS 早期依赖 PMem 作为元数据加速层，SeaStore 完全基于通用 NVMe SSD 实现（§8）；其融合日志与就地更新的混合设计亦与 [[Z-Journal]]、[[CJFS]] 及 [[FastCommit]] 等高性能日志系统一脉相承，进一步结合了乐观流水线与无结构变更更新以削减冲突。
