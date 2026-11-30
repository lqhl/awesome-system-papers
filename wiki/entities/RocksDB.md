---
type: entity
title: RocksDB
kind: database
aliases: ["RocksDB"]
tags: [lsm-tree, kv-store, storage, nvme-fdp, compaction, memory-layout]
updated: 2026-11-30
---

# RocksDB

**RocksDB** 是基于 LSM-Tree 架构的高性能嵌入式键值（Key-Value）存储引擎，广泛用于持久化内存与 NVMe SSD 场景下的高速点查、范围扫描及分布式存储元数据管理。由于其同时具备复杂的内存数据结构（如 Arena、MemTable 与 `HashSkipList`/Inline SkipList）、后台多线程 compaction 机制以及多层级物理存储映射，RocksDB 在 USENIX ATC 2026 多篇系统论文中被作为**核心优化对象**、**分布式存储重构参照**与**并发性能诊断/存储栈评估负载**。到 NSDI 2026，它的重心又向东退了一步：一边被当作**可被拆开重组的存储层**（[[XLL-NSDI26]] 同时改 RocksDB 与 rust-rocksdb 共约 2,200 行，把值载荷移到跨层共享日志），一边继续充当**网卡卸载与迁移场景的负载**（[[Pyrocumulus-NSDI26]]、[[NVMeoF-SAN-NSDI26]]）。

---

## 作为被改造的引擎：四条内部战线

1. **面向 NVMe FDP 的核心优化对象（[[FDP-Rocks-ATC26]]）**：
   RocksDB 原生已支持 NVMe Flexible Data Placement（NVMe-FDP），默认按 LSM-Tree 层级静态映射 placement handle（$L_0/L_1 \to$ MEDIUM，$L_2 \to$ LONG，$L_3$ 及更深层 $\to$ EXTREME）。[[FDP-Rocks-ATC26]] 指出这种静态层级代理在非年龄导向 compaction 选靶（如 `kMinOverlappingRatio`）、跨层被动卷入与归并热冷混杂下会严重失效，并在 RocksDB 内部实现了内存预构建 SSTable 与 XGBoost 寿命推理、正寿命余量最大堆纠偏选靶及双模式自适应反馈控制器。
2. **分布式存储后端瓶颈分析与替代参照（[[SeaStore-ATC26]]）**：
   在 [[Ceph]] 的既有后端 BlueStore 中，RocksDB 被用于存储对象元数据与小对象（omap），但其全局单线程 WAL 刷盘（`bstore_kv_sync`）与后台 `rocksdb:high`/`rocksdb:low` compaction 线程抢占，被 [[SeaStore-ATC26]] 剖析为制约多核扩展与 CPU 效率的关键瓶颈；SeaStore 通过每核独占分片、混合盘上布局与乐观流水线彻底移除了对 RocksDB 的依赖。
3. **多线程内存布局剖析与上游合入优化（[[HeapLENS-ATC26]]）**：
   RocksDB 通过自定义 Arena 大块内存及内部 `placement new` 嵌套构造大量小对象，传统内存分析工具无法穿透其内部布局。[[HeapLENS-ATC26]] 利用分配树森林追踪其 Arena 嵌套对象生命周期，精确定位了 `HashSkipList` bucket 填充浪费与 inline skiplist 高节点缓存行共享问题，相关优化已直接合入 RocksDB 上游代码库（PR #13424）。
4. **性能回归挖掘与存储栈真实负载基准（[[Scalpel-ATC26]]、[[AccFS-ATC26]]）**：
   [[Scalpel-ATC26]] 将 RocksDB 列为 11 个实证调研的开源系统之一，并在其 167 次近期提交上零误报检出 5 例未知真实性能回归；[[AccFS-ATC26]] 则采用 RocksDB + YCSB 作为真实应用基准，验证异步持久内存文件系统对高并发读写与后台任务干扰的支撑能力。

---

## 四条战线的量化结果

| 论文 | 涉及模块 / 实验场景 | 关键量化结果 | 核心发现 / 改进方向 |
|---|---|---|---|
| **[[FDP-Rocks-ATC26]]** | RocksDB 7 层 LSM-Tree + WARP 模拟器 / FADU 3.84 TB FDP SSD（合成负载与 CloudPhysics 追踪） | 相对 `RocksDB-FDP` 综合吞吐最高提升 **37%**、DLWA 最高降 **43%**；物理 FDP SSD 上相对 `RocksDB-NoFDP` 吞吐提升 **22.3%**（`RocksDB-FDP` 仅 **7.8%**），DLWA 降 **24.17%** | 按层静态映射无法反映 compaction 导致的寿命跨度重叠；低估寿命的纠偏与按总写放大 $\text{ALWA} \times \text{DLWA}$ 自适应调档是释放 FDP 收益的关键 |
| **[[SeaStore-ATC26]]** | Ceph BlueStore（内嵌 RocksDB）vs. Crimson SeaStore（200 GiB RBD 4KiB 随机写及 5,000 万条 1 KiB YCSB） | BlueStore 随机写 8–16 线程即饱和于 **92.7K–95.8K IOPS**（耗 **1,620%–1,630%** CPU）；SeaStore 24 核达 **174K IOPS**，YCSB 吞吐至少 **2×** 于 BlueStore | 嵌入式通用 LSM-Tree 引擎的全局 WAL 同步与全盘多层 compaction 成为多核 NVMe 时代的主机端 CPU 瓶颈 |
| **[[HeapLENS-ATC26]]** | `HashSkipList`（prefix hash）与 inline skiplist Arena 内部对象布局（95 读 1 写工作负载） | 重排 `HashSkipList` bucket 中 `prev_height_` 与 `prev_`（56B 缩至 48B，消除内外共 16B 浪费）提升读吞吐 **8.4%**；对齐并隔离 inline skiplist 高节点提升 **8.5%** | 重排优化仅改动 2 行代码（`+1, -1`）并已合入 RocksDB PR #13424；同时暴露极高频分配（3 GiB/s 日志）下的观测带宽边界 |
| **[[Scalpel-ATC26]]** | 167 次历史/近期提交的性能回归检测与知识库增量重建（每轮 100 万次操作验证） | 仅触发 **12 次**知识库重建，在 42 个有测试覆盖修改提交上耗时 36 小时检出 **5/5** 真实回归（0 误报），相对官方基准加速 **4.7–5.8×** | 揭示传统静态风险工具（如 PerfScope）因刚性阈值漏报 RocksDB 提交 `ca7367a`（评分 180 低于默认阈值 200）的问题 |
| **[[AccFS-ATC26]]** | RocksDB + YCSB Workload A / B / F / Update-only（64 线程持久内存文件系统基准） | Workload A 达 **5.24 K ops/s**，Workload B 达 **43.1 K ops/s**（超 NOVA-Fortis **1.40×**），Workload F 与 Update-only 均显著领先 | 异步写暂存与去中心化布局有效缓解了 RocksDB 在高并发持久内存下的前台写阻塞与尾延迟抖动 |

此外，在面向大规模集群特征分析的 [[BigData-Storage-ATC26]] 中，作者也将云块存储（EBS）上由 RocksDB GC 等引发的短时午夜脉冲（不足 1 小时）作为对照，反衬出内部大数据存储集群 00:00–08:00 持续满载的特征差异（§3）。

---

## 作为负载发生器与外围瓶颈的暴露面

OSDI 2026 里 RocksDB 的重心发生了一次**外移**：ATC 2026 主要把它当作「被改造的引擎」（FDP 映射、Arena 布局、嵌入式后端），OSDI 2026 则更多把它当作**负载发生器**、**系统成分**与**引擎外部瓶颈的暴露面**（过载控制、内核页回收、文件系统脏页路径）。同一引擎被切成了两套不同的问题。

| 论文 | RocksDB 的角色 | 配置 / 测试床 | 关键量化 | 揭示的张力 |
|---|---|---|---|---|
| [[Svalinn-OSDI26\|Svalinn]] | 过载控制应用（$R_{\text{mem}}$ 饱和型负载） | Shenango，45 逻辑核、约 180 GB/s；应用侧改造 1668 LoC | 80/20 混载下 $R_{\text{cpu}}$ goodput **7.62×**（SETUPA）/ **2.65×**（SETUPB）；p99 改善 2.95× / 1.47× | 饱和并发只有 **13–14 个**（合成负载仅 6 个）——管住个位数并发就能回收几十个核 |
| [[MAC-OSDI26\|MAC]] | CXL 大内存下的尾延迟主负载 | 2.5 TiB 只读、2.0 TiB 50/50 读写；DDR:CXL = 1:2–1:8 | 只读 p99.99 降 **97% / 98%**；50/50 读写 p99.99 降 **52%**；1.8 TiB 库 + 24 GiB DDR + 96 GiB CXL 下元数据达 **5.7 GiB** | 瓶颈不在引擎内部而在 Linux **page descriptor 与 Xarray 遍历**；compaction 期脏页写回本身不受益 |
| [[Arctic-OSDI26\|Arctic]] | 被替换内部索引的真实系统 | 替换默认无锁并发 skiplist memtable，1 亿 20 B key + 400 B value，关 WAL | 吞吐最高 **1.40×**（Turso 对照仅 1.12×） | 高线程数下收益被其它瓶颈稀释；并发扫描 + 写入的可见性异常未测 |
| [[DeLFS-OSDI26\|DeLFS]] | 真实应用载荷（写入放大与 LFS 的 WAF 直接耦合） | 1000 万记录 × 4 KB，128 核 | Workload A **1.78×**、F **1.98×**、update-only **2.24–2.54×** | 文件系统脏页路径的锁争用会**外溢到读**，反吃掉引擎侧优化空间 |
| [[LogDrive-OSDI26\|LogDrive]] | 生产本地库（Conflux 每服务器一个单机库） | 每区域 3 类 Conflux 服务、每分片 3–5 服务器 | — | 定序上移为共享日志后，RocksDB 退化成纯本地物化层 |
| [[DeclarativeIO-OSDI26\|DeclarativeIO]] | LSM compaction 作为「写新删旧」型维护任务的**原型** | HDFS 原型 10 节点 / 3 TB HDD / 2 GB per TB 缓存比 | 每逻辑字节只读 **0.74 字节**（降 **26%**）；其中 **26% 的 scrub 读是不必要的** | compaction 与 scrub 的 IO 跨团队、跨层，更好的调度器不可协调 |
| [[Xkernel-OSDI26\|Xkernel]] | 内核常量在线调优的应用 | Toshiba XG3 NVMe + DBbench multiread-random（32 GB、2048 B value、io_uring MultiGet） | `BLK_MAX_REQUEST_COUNT` 32→1：I/O 等待 CPU **−12%**、吞吐 **1.2×**、P50/P75 改善 **1.37× / 1.41×** | 同一常量在 7200-RPM SAS HDD 上要 32→128（读 **7×**、写 **54×**）——「魔法数字」注定一半次优 |
| [[SBB-OSDI26\|SBB]] | 用户态网络运行时的真实应用负载 | **关闭日志、全内存态** | 同 SLO 下吞吐高 **20%–80%** | 该配置恰好抹掉了 compaction 与 write stall——用 RocksDB 做尾延迟评测时「是否关日志」并未形成共识 |

除上表外，RocksDB 还以更轻的方式出现：[[Ambulance-OSDI26]] 在 Sei 生产 BFT 部署中用它存 payload（§6）；[[DPA-Store-OSDI26]] 只借用 YCSB 的 Zipf 偏斜作为假设来源；[[Espresso-OSDI26]] 拿它做 NUMA 交叉验证（db_bench 下比 `Shrunk` 高 **24.8%**，图 19）；[[BALBOA-OSDI26]]、[[FARLock-OSDI26]]、[[WriteGuards-OSDI26]]、[[ValScope-OSDI26]] 则把它当作「解耦 KV / 引擎侧改动载体 / 另一条测试谱系」的坐标。

NSDI 2026 里这三种用法同时出现，且多了一条新的：**被拆开重组成引用层**。

| 论文 | RocksDB 的角色 | 配置 / 测试床 | 关键量化 | 揭示的张力 |
|---|---|---|---|---|
| [[XLL-NSDI26\|XLL]] | **内部被拆开**：KV-LSM 去掉 WAL、值载荷外移到跨层共享日志 | TiKV 5.4 + RocksDB（共 1,073 行改动）+ rust-rocksdb 1,104 行；CloudLab 5 节点、三副本、NVMe、`ext4` | 前台写放大相对 TiKV 降 **73%**；1 KB / 16 KB Load 吞吐约 **2.9× / 3.2×**；去掉 targeted read 会多读 **7×** 数据、多耗 **36×** CPU | `PutExternal` 必须与 group commit 对齐（按线程维护 offset 状态），GC 必须先 flush memtable；写放大的测量避开了 compaction |
| [[Pyrocumulus-NSDI26\|Pyrocumulus]] | 迁移窗口内的共跑负载 | db_bench `readwhilewriting`，30 B key / 30 KB value | 迁移期间 p99.99 只升 **1.4%**（Host Controlled 升 **9.8%**） | 主机侧污染会直接从数据库尾延迟里显现——RocksDB 在这里是「主机资源争抢的放大器」 |
| [[NVMeoF-SAN-NSDI26\|NVMe-oF SAN]] | 真实应用（BlobFS + RocksDB） | 2 存储节点 / 8 块 NVMe / 4 客户端共 8 实例；YCSB 1000 万 1 KB、Zipf 0.99 | 无交换 SAN 吞吐与交换式几乎相同，但平均 / 99.9 分位延迟低 **28.3% / 25.0%** | 存储栈的网络路径会直接改写“引擎性能”——同一引擎在不同 fabric 上得到不同结论 |

### 印证、演进与一次口径反转

- **印证「引擎外部瓶颈」（演进）**：ATC 2026 的 [[SeaStore-ATC26]] 用「彻底移除嵌入式 LSM」解决多核 CPU 瓶颈；OSDI 2026 的 [[DeLFS-OSDI26]] 与 [[MAC-OSDI26]] 证明同一件事的两种外因——**文件系统锁**（1.78×）与**内核元数据遍历**（p99.99 −97%/−98%）可以在完全不碰引擎的前提下再造同量级瓶颈。三者合起来把「RocksDB 慢」重新定义为「RocksDB 所在路径慢」。
- **从「单机数据结构」到「资源竞争主体」（演进）**：[[Svalinn-OSDI26]] 把 RocksDB 变成显式的 $R_{\text{mem}}$ 消费者：13–14 个并发就吃满 180 GB/s，同时把 CPU 周期浪费在 stall 上，使 CPU 利用率成为**假瓶颈**。这与 ATC 2026 [[HeapLENS-ATC26]] 的 Arena/缓存行工作恰成上下游：HeapLENS 让每次访存更值钱，Svalinn 让每次访存更少浪费。
- **「RocksDB 负载」的口径分裂（冲突）**：[[SBB-OSDI26]] 自认关日志 + 全内存恰好消掉了 compaction 与 write stall；[[Ambulance-OSDI26]] 只把它当 payload 存储；[[DPA-Store-OSDI26]] 只用它的 YCSB 偏斜。OSDI 2026 里至少存在**四种互不可比的「RocksDB 负载」**。与 [[Scalpel-ATC26]] 的提交粒度回归合看，结论是：RocksDB 作为基准必须携带**版本 + 配置指纹**。NSDI 2026 又添了两种配置：[[Pyrocumulus-NSDI26]] 用 `readwhilewriting` 测主机争抢，[[NVMeoF-SAN-NSDI26]] 用 Zipf 0.99 测 fabric 路径——两者都未关日志，与前四种同样不可比。
- **从「被改造的引擎」退回「被引用的存储层」（演进）**：[[XLL-NSDI26]] 是 ATC 2026 内部战线的延伸，也是它的反面：它不再优化 compaction 或内存布局，而是让状态机层只存 16 字节 locator，值载荷由共识日志兼任——引擎从「数据的家」降级成「引用的索引」。代价是可行域极窄：它需要层次之间有固定时间流向（Raft 先写、状态机后引用）、需要编译器能生成字段 offset，且依赖 `ext4` 前缀一致性兜住部分写入。
- **FDP 线索中断（空白）**：本届无一篇 FDP/ZNS 论文——[[Espresso-OSDI26]] 只把 OCSSD/ZNS 当可扩展性反例（16 核 DPU 挂到 **4 块**即饱和），[[DeLFS-OSDI26]] 明言未在 ZNS 上验证。因此 [[FDP-Rocks-ATC26]] 的「按层静态映射 vs 寿命跨度重叠」问题在 OSDI 2026 **既未被复现也未被推翻**。

---

## 综合洞察与局限归纳

结合 ATC 2026 各研究对 RocksDB 的剖析与改造，可以提炼出当前嵌入式 LSM-Tree 引擎在现代硬件与系统栈中的三类典型张力：

- **写放大耦合与硬件语义错配**：RocksDB 的通用层级策略围绕空间放大与 ALWA 设计，直接对接 NVMe-FDP 等物理隔离硬件时会出现严重的寿命错配；只有将 compaction 选靶与物理设备回收单元解耦协同，才能同时压低总写放大（[[FDP-Rocks-ATC26]]）。
- **共享同步路径与多线程内存局部性瓶颈**：无论作为分布式后端的嵌入式引擎（BlueStore 中的 WAL 同步与 compaction 抢占，[[SeaStore-ATC26]]）还是单机高并发数据结构（Arena 内部嵌套节点的缓存行对齐与 padding 浪费，[[HeapLENS-ATC26]]），共享状态与细粒度内存布局都会在高速 NVMe 与多核 CPU 上被急剧放大。
- **性能回归隐蔽且依赖特定负载触发**：RocksDB 代码库演进频繁且配置/工作负载路径复杂，通用基准常遗漏特定输入路径触发的慢化，亟需提交粒度的路径敏感回归检测机制辅助持续集成（[[Scalpel-ATC26]]）。
- **瓶颈层级在两年间整体上移（跨届综合）**：ATC 2026 的战场在引擎内部（compaction 选靶、Arena 布局、WAL 同步），OSDI 2026 的战场则在引擎**外围四层**——资源准入（[[Svalinn-OSDI26]]）、内核回收元数据（[[MAC-OSDI26]]）、文件系统脏页锁（[[DeLFS-OSDI26]]）、块层常量（[[Xkernel-OSDI26]]）。这意味着单点优化 LSM 引擎的边际收益正在被外围栈稀释；反过来说，**把引擎当负载而不是当对象**，反而是 OSDI 2026 更有效的取证方式。

---

## 关联页面

- **核心论文**：[[FDP-Rocks-ATC26]]、[[SeaStore-ATC26]]、[[HeapLENS-ATC26]]、[[Scalpel-ATC26]]、[[AccFS-ATC26]]、[[BigData-Storage-ATC26]]
- **OSDI 2026 相关论文**：[[Svalinn-OSDI26]]、[[MAC-OSDI26]]、[[Arctic-OSDI26]]、[[DeLFS-OSDI26]]、[[LogDrive-OSDI26]]、[[DeclarativeIO-OSDI26]]、[[Xkernel-OSDI26]]、[[SBB-OSDI26]]、[[Ambulance-OSDI26]]、[[DPA-Store-OSDI26]]、[[Espresso-OSDI26]]
- **NSDI 2026 相关论文**：[[XLL-NSDI26]]、[[Pyrocumulus-NSDI26]]、[[NVMeoF-SAN-NSDI26]]
- **核心概念与关联系统**：LSM-Tree、NVMe-FDP、Write-Amplification、Compaction-Policy、Data-Placement、Memory-Layout、Cache-Locality、[[Ceph]]、BlueStore、[[CXL]]、[[Redis]]
