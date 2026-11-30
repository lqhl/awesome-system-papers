---
type: paper
title: "XLL：用跨层共享日志消除共识存储中的跨层数据写放大"
full_title: "XLL: Cross-Layer Logging for Data Deduplication in Consensus-Based Storage"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-shawger.pdf]]"
source_md: "[[nsdi2026-shawger.md]]"
tags: [cross-layer-deduplication, shared-log, key-value-separation, raft, write-amplification]
updated: 2026-11-30
---

# XLL：用跨层共享日志消除共识存储中的跨层数据写放大

> **原题**：XLL: Cross-Layer Logging for Data Deduplication in Consensus-Based Storage

## 核心问题与洞察

分层构建是管理分布式系统复杂度的标准手段（CockroachDB 47.7 万行 Go、Ceph 160 万行 C++、Postgres 160 万行 C），但严格隔离有代价。作者命名了一个新问题：**跨层数据重复写（cross-layer data duplication）**（§1）。在基于共识的分布式 KV 里，一份 Put 先被 Raft 追加到共识日志（RaftWrite），提交后再被状态机反序列化、写入本地 `RocksDB`（KV-Write）。于是同一条逻辑写要落盘两次，客户端也要等两次磁盘写（图 1）。

在 TiKV 上这实际是**四份**（§3.2，图 3 之一）：Raft-LSM 一份 WAL + 一份 SSTable，KV-LSM 再一份 WAL + 一份 SSTable，值载荷 v 在整个链路里被写 4 次。这不是孤例：TiKV/RocksDB、Cockroach/Pebble、etcd/BoltDB、Spanner/Tablet 都是「两个存储层或同一库的两个实例」（表 1）。

既有去重手段都不适用（§2.3）：**离线去重**不减前台写；**在线文件系统去重**（Rabin 指纹、块索引）要在关键写路径上算指纹并维护指纹索引，同步写延迟承受不了；**应用级消除冗余写**（PASV 去掉 MyRocks 的 binlog 与 WAL 之一、SMARTER 观察到可以用 log-structured 做到单次关键路径写但未深挖）只去掉同一层内的一次写，没有消掉跨层的载荷重复。

**核心洞察**：跨层重复之所以能被安全消除，是因为数据在层次之间有**固定的时间流向**——Raft 层先写，状态机层后引用。因此不需要通用去重的「指纹比对」，只需要让后者拿到前者的**位置**。作者把键值分离推到跨层：Raft 层把序列化命令写进共享日志并返回 byte offset，状态机层只把 16 字节 locator（8 B offset + 8 B 长度，§4.1）写进自己的 LSM 树。载荷一次落盘，两棵 LSM 树都只存引用。设计目标三条（§3.1）：对客户端完全透明、尽量少写、读写关键路径上不引入额外计算。

## 核心设计

三个技术对应写、读、崩溃一致性三个挑战（§3.3）：coordination-free write sharing、compiler-assisted targeted reads、consensus-directed crash recovery。XLL 本体 537 行、TiKV 改动 1896 行、RocksDB 1073 行、Rust-RocksDB 1104 行、Rust-Protobuf 编译器 137 行（表 3）。

### 1. Coordination-free write sharing（§3.4.1）
在 nameless write（存储返回写入位置）基础上提出 **nameless append**：Raft 层 `Append` 后拿到 offset，把它登记进内存 `KeyManager`（Raft 条目内每个 key → 条目在 XLL 中的 offset），写完一条目内所有命令后删除。因为 Raft 一定先写、状态机一定后读，**无需任何跨层同步或空间预留**，也无需 consensus 层维护排序状态——日志头由 XLL 内部状态串行化，这与 Corfu/Scalog 用 sequencer 或延后绑定位置的做法不同（§6：XLL 的写入同属一个本地进程，且数据已被共识协议容错）。

### 2. Compiler-assisted targeted reads（§3.4.2，图 4）
难点在：值藏在序列化 Protobuf 里，而 Protobuf 变长编码不支持随机读，朴素做法是整条反序列化再取 v。作者改 `Rust-Protobuf` 编译器，为每个 string/bytes 字段生成一个 offset 成员和 `get_FIELD_offset()`。状态机执行命令时本来就要反序列化这条 Raft 条目，于是**复用这次反序列化的副产品**：值在日志中的偏移 = 条目偏移 + 字段偏移，把 locator 写进 KV-LSM，读时按 locator 直接定位——零额外反序列化。

### 3. Consensus-directed crash recovery（§3.4.3，图 5）
去掉了 KV-LSM 的 WAL，意味着已 apply 的数据只在 memtable 里是「内存持久」的。安全性论证：Raft 只要求「较晚条目提交则较早条目已持久」，所以每条 Raft entry 追加到 XLL 并 `fsync` 后才插入 Raft-LSM；部分写入靠文件系统的 **prefix consistency**（如 `ext4` ordered 模式）兜底。恢复分两阶段：Phase 1 用 tail 指针从 Raft-LSM 之后继续回放日志（不重放整条日志）；Phase 2 读回每个条目的 key 重建 `KeyManager`，从 `I_app` 之后重执行命令重建 KV-LSM。关键不变量是 **`I_app` 与 KV 数据原子落盘**，从而保证每条命令只被 apply 一次。

### 4. 集成细节与 GC（§4.2）
`PutExternal` 必须与 `RocksDB` 的 group commit 对齐：单 key 写会被内部转成 batch 写，故返回 offset 向量；group commit 里线程不确定，故**按线程维护 XLL offset 状态**，否则写入方可能拿到空向量。范围扫描 `XllDBIterator` 要额外一次日志读（相当于随机读，NVMe 上可接受，作者承认可借用 Wisckey 的多线程预取）。GC 用顺序扫描：把仍 live 的条目前移到日志头、`fallocate` 截断尾部、删 Raft-LSM 中无用 key、更新 KV-LSM 的引用；判活是「比对 XLL 中条目 key 与**已落盘的** `I_app`」——纯整数比较，不查 LSM，且必须先 flush memtable，否则会 GC 掉仅内存持久的条目。当前实现只是每 2 秒后台跑一次。

## 关键证据

平台（§5）：CloudLab r6615 五节点，AMD 9354P 32 核 / 192 GB / 2×800 GB NVMe / 100 GbE，三节点组成 TiKV 复制组，两节点做 go-ycsb 客户端；数据在 `ext4` 分区上。基线为 TiKV 5.4 与消融 **TiKV-XLL-SO**（两棵 LSM 树各用一份独立 XLL 做键值分离，等于图 3 第二种形态），从而把「键值分离的收益」和「跨层去重的额外收益」分开。

- **写放大（图 6，§5.1）**：用 `strace` 统计单节点前台字节数，加载 64/128/256 MB、1 KB 记录（避开 compaction）。TiKV、CockroachDB 写放大 ≥2 倍；XLL 只有 **1–2%** 开销，相对 TiKV 降低 **73%**。
- **阶段延迟（图 7，§5.2）**：16 KB 写、加载 50 GB 库。propose 由 leader 排队主导，XLL 无改善；**commit-disk 与 apply 都变快**——前者受益于键值分离，后者因为不再重写载荷。
- **吞吐（图 9，§5.3）**：YCSB 归一化到 TiKV，1 KB 记录 Load 约 **2.9 倍**、16 KB 记录 Load 约 **3.2 倍**；Load/A/F 等写密集负载全面提升。workload E（范围扫描）的收益被作者归因于**首个 key 的 seek 更快**，而非扫描路径本身。
- **读写混合（图 8、图 12）**：100% 写、50 GB 库下，同吞吐时 XLL 延迟最低、峰值吞吐最高；混合负载里写比例越高，XLL 相对 XLL-SO 优势越大，且因为「严格按比例」施加读写，写瓶颈缓解会连带抬高读吞吐。
- **读路径（图 10、图 11）**：均匀随机只读下，只要保留 targeted read，去重不影响读性能。去掉该优化的 XLL-SR **多读 7 倍数据、多耗 36 倍 CPU**。键值分离带来的「LSM 树变小、缓存变好」在本平台**看不到**（100 GbE + NVMe 下内存并不比盘快），但换到单节点 SATA SSD 后差距明显——这是一个诚实的负面结论。
- **崩溃一致性（表 4，§5.4）**：6 个注入点（Raft 追加前/中/后、Apply 前、回调前、Apply 后）各重复 10 次，先载 10 万 key 再随机写 10–60K 后注入故障，重启后校验全部可读回，与 TiKV 语义一致。
- **GC（图 13，§5.5）**：写密集 16 KB 负载下，即使 GC 命中率 100%（全部数据仍 live，需要锁日志头搬家），吞吐仍**明显高于 TiKV**；延迟不变。
- **与通用去重对比（图 14–16，§5.6）**：作者自建 FUSE 文件系统 LPFS + LevelDB 复现在线去重。分块本身每次写要加 **80 µs（AppHint）到 150 µs（Rabin-1 KB）**；而在 TiKV 写路径上注入 **10 µs** 合成延迟就让端到端延迟涨 **500 µs**，注入 100 µs 涨 **1.3 ms**。静态分块因为两份副本被头部和元数据错位而**找不到重复**；Rabin 越细分越准但越慢；应用提示有效但要 80 µs 且依赖格式知识。

## 隐含假设与批判性分析

1. **「73% 写放大降低」的口径要看清**：图 6 的测量避开了后台 compaction（§5.1 明确用 64–256 MB 小库「避免 compaction」），而 LSM 的真实写放大主要来自 compaction。XLL 只削掉了前台那一次冗余写，**没有触及 compaction 放大**；同一个数字放在长期运行的库上会明显变小。
2. **最多 5.5 倍与 YCSB 的 2.9–3.2 倍不是一回事**：摘要给的是「写密集工作负载最多 5.5 倍」，§5.3 的归一化结果是 2.9/3.2 倍，图 8 的峰值吞吐对比另算。引用时应指明是哪一种口径，否则容易把峰值当成常态。
3. **恢复正确性依赖文件系统语义，且假设单一顺序日志**：整个方案建立在 prefix consistency（`ext4` ordered 模式）之上；作者说校验和「可选」但未测。更关键的是 XLL 是**每个节点上单实例的追加日志**，日志头是共享临界区——§5.5 已承认 GC 搬数据要锁头，`PutExternal` 也要小心处理多线程 group commit（§4.2.1）。这种中心化日志头在多核高并发下的扩展性没有单独压测。
4. **只验证了 TiKV + RocksDB + Raft + Protobuf 这一条路径**：表 1 里的 Cockroach（Pebble）、etcd（BoltDB + 自定义 CLog）、Spanner（Tablet）、Cassandra（CommitLog/SSTable）都需要重写扩展接口；尤其 etcd 的 CLog 和 Cassandra 的自定义序列化格式下「编译器辅助定位」这条前提不成立。论文的通用性论证停留在「可以另写扩展集」的层面。
5. **崩溃测试规模偏小**：10 万 key + 最多 6 万新 key、每个注入点 10 次。这足以验证不变量，但不足以暴露「`I_app` 与数据原子落盘」在 memtable 大小边界、多列族、GC 与恢复并发时的窗口问题——而 GC 必须在 flush 之后才动 `I_app` 之前的条目，这个耦合在论文里只描述、未做故障注入。
6. **读侧的收益被环境抹平**：NVMe 上键值分离的缓存收益为零，只有慢盘才有；范围扫描还额外付一次随机读。也就是说 XLL 本质是**纯写优化**，作者自己也是这么定性的（§5.3），不要把它当成通用的 KV 引擎改进。
7. **未测**：多租户/多 region 副本共享同一日志的隔离；日志与数据分区放在不同设备时的性能；GC 与前台写在真实长期运行下的稳态（只跑了「GC 命中率」的合成参数扫描）；以及 XLL 与 ZNS/Open-Channel 这类能进一步消除设备内写放大的接口组合（§6 提到但未做）。

## 关联脉络

- **同族问题谱系**：log-on-log（写在日志结构文件系统之上）、journal-on-journal（下层文件系统/journal/FTL 再写一遍）、double-write（PASV 在 MyRocks 里去掉 binlog 与 WAL 之一）。XLL 的定位是把这类「层间冗余写」从**同一节点内的两层**推广到**共识层与存储层**，并给出载荷级（不是字节级指纹）的解法。
- **键值分离谱系**：Wisckey、Titan、Badger、WiscSort 把 value 放到外部日志、LSM 树只存引用；XLL 的关键差异是**让两个独立的 LSM 实例共享同一份外部日志**，并用 locator 把跨层引用打通。
- **共享日志谱系**：Corfu（sequencer 排序）、Scalog（可重配置全序）、LazyLog（延迟绑定位置）。XLL 与它们的区别是不需要为每次追加付排序开销——因为下单的是同一进程内的两层，而容错已由 [[Consensus-Protocols]] 层提供，这是「共识已经付过一次代价，就不要在日志层再付一次」的直接推论。
- **与同批工作的关系**：本片里 [[Sandook-NSDI26]] 在**设备层**统一治理 SSD 波动，XLL 在**软件层**减少落到设备上的字节数——两者都是「少写 / 写得更聪明」的不同抓手，可以叠加。[[ZipLLM-NSDI26]] 处理的是模型权重的去重与压缩，与 XLL 的载荷级去重同源（都靠内容/结构复用），但目标域（LLM 存储）与判据（模型感知）完全不同。
- **技术族归属**：归入 [[Storage-Reliability]]（崩溃一致性与恢复协议）与 [[Consensus-Protocols]]（Raft 复制状态机的持久化边界）的交叉；工程实现上深度依赖 [[RocksDB]] 的 WAL/group commit 语义与 [[ext4]] 的 ordered 模式前缀一致性，是「把上层协议的安全论证下沉到下层文件系统性质」的一个典型例子。
- **可迁移的判据**：**「跨层去重的前提是层次之间有确定的时间流向」**。凡是有固定 producer→consumer 顺序的多层持久化（数据库 + binlog、文件系统 + 块层、训练 checkpoint + 数据加载器）都可套用这个判据判断能否零协调地共享一份载荷。
