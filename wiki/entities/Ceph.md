---
type: entity
title: Ceph
kind: filesystem
aliases: ["Ceph"]
tags: [distributed-storage, ceph, filesystem, object-storage, nvme, bluestore, seastore]
updated: 2026-11-30
---

# Ceph

**Ceph** 是面向文件（CephFS）、块（RBD）与对象（RGW）统一存储服务的开源分布式存储系统，依托 CRUSH 算法将对象标识（`POOL ID + PG ID + object name`）映射到放置组（Placement Group，PG）与对象存储守护进程（OSD），为多类接口提供强一致性、事务化持久化与故障恢复能力。

在 USENIX ATC 2026 收录论文中，Ceph 既是面向高速 NVMe SSD 与多核 CPU 进行后端存储引擎全面重构的**核心改造对象**（[[SeaStore-ATC26]]），也是面向特定云负载设计专用只读文件系统时的**通用分布式存储参照系**（[[CacheFS-ATC26]]）。到了 OSDI 2026，它的角色发生明显降温：**不再有论文改它的数据路径**，而是把它当作“承载别人插件的成熟平台”与“append-only 存储的谱系坐标”。NSDI 2026 继续这个降温过程，但换了把刀：[[FalconFS-NSDI26]] 把 CephFS 当作元数据架构的反例，质疑的不是它的引擎或接口，而是「路径解析与目录缓存该放在哪一侧」这个分工。

---

## 两种被研究的身份：可改造的引擎与不适用的协议栈

Ceph 在实验系统里出现的身份只有两种：被换掉数据路径的「可改造引擎」（[[SeaStore-ATC26]]，机制见下一节），以及作为「通用强一致 DFS 参照系」被论证不适用的对象（[[CacheFS-ATC26]]，以及 NSDI 2026 的 [[FalconFS-NSDI26]]）。

- **作为改造对象（[[SeaStore-ATC26]]）**：针对 Ceph 经典 OSD 配合 BlueStore 后端在企业级 NVMe SSD 上遇到的严重 CPU 低效与多核扩展瓶颈，该工作基于 Seastar share-nothing 异步框架与新一代 **Crimson** OSD 软件栈，设计并向 Ceph 主线合入了原生后端 **SeaStore**，彻底移除 [[RocksDB]]。
- **作为通用强一致协议栈的参照（[[CacheFS-ATC26]]）**：[[CacheFS-ATC26]] 在剖析云上弹性 LLM 推理的权重加载 I/O 画像时，将 Ceph（连同 JuiceFS、3FS）作为**提供完整读写语义、中心化或强一致元数据服务、写路径日志与锁机制**的通用分布式文件系统代表；指出在只读、全文件顺序加载且多副本同构突发的模型分发场景下，此类通用协议栈会带来不必要的写路径与一致性开销。
- **反过来成为被剖析的缺陷源（[[FalconFS-NSDI26]]）**：NSDI 2026 的 FalconFS 把 CephFS 当作「客户端元数据缓存是负资产」的主要证据：1000 万文件、100 万七层目录、4 MDS + 12 OSD 的 CephFS 上，能装下全部目录的缓存比只能装 10% 的缓存吞吐高 **1.46×**（lookup 请求多 1.50×），即使缓存到 90% 的目录，平均每次 open 仍要 **1.70** 次网络跳转；而 Linux VFS 里一个目录要 800 字节，1000 客户端 × 10 亿目录的 10% 就是每节点 80 GiB。它同时指出 CephFS 的第二个结构性选择——把同目录文件的元数据放在同一个 MDS 上——在标注类负载下会因目录规模超过任务并行度而形成「瞬态倾斜」。FalconFS 的回应是把路径解析整体搬到服务端并让所有 MNode 持有全量目录树副本，大目录树随机遍历比 CephFS 快 **2.92–4.72×**。

---

## BlueStore 瓶颈剖析与 SeaStore 演进（[[SeaStore-ATC26]]）

### 1. 经典 Ceph / BlueStore 的结构性瓶颈

Ceph 要求每个对象写请求封装为包含对象数据、对象元数据、PG 日志（PG log）、PG 信息与用户自定义 KV 属性（omap）的完整事务（§2.1–§2.2）。在基于 AMD Threadripper 7960X 与 Solidigm PS1030 1.5 TiB 企业级 NVMe SSD（Ceph Tentacle）的评估中，经典 `Original`（OSD + BlueStore）在单 OSD 200 GiB RBD 4KiB 随机写基准下于 8–16 线程即饱和在 **92.7K–95.8K IOPS**，却消耗 **1,620%–1,630% CPU**（推算跑满单盘超过 300K IOPS 持续随机写需 51 个逻辑核）。论文将其归因为三大根因：

- **异构紧耦合与单线程串行阻塞**：BlueStore 将元数据与小对象存入嵌入式 [[RocksDB]]，受制于全局单线程 `bstore_kv_sync`（刷新 RocksDB WAL，CPU 占用近 100%）与 `bstore_kv_final`（串行完成通知），导致前端 `msgr_thread` 与 `osd_thread`（单核利用率不足 60%）严重空转；同时 RocksDB 后台 `rocksdb:high`/`rocksdb:low` compaction 线程会抢占 OSD 核资源。
- **缺乏面向单核的异步流水线事务**：传统 run-to-completion 模型在等待磁盘 I/O 时阻塞核心，拆分为异步流水线又需在不破坏同 PG 事务顺序的前提下协调跨阶段冲突。
- **高并发元数据冲突与 CoW 放大**：单核内多事务重叠会触发大量树节点冲突（64 PG 下每秒 123.6 次冲突）；多棵 CoW B+Tree 带来高昂节点复制与内存分配代价；而将时序追删型的 PG log 放入通用 B+Tree 也会因频繁分裂合并导致 4KB 随机写 IOPS 下降约 20%（12.5K 降至 10.3K）。

### 2. SeaStore 在 Ceph 中的核心架构设计

围绕“用适度增加设备端写入换取主机端低 CPU 开销”的设计哲学，[[SeaStore-ATC26]] 在 Crimson OSD 中为 Ceph 引入了四项关键机制：

- **基于 PG ID 的无锁每核分片与混合布局（CBJ + RBA）**：直接复用 CRUSH 映射中的伪随机 `PG ID` 将磁盘划分为与逻辑核一一对应的独占分片，分片内各自维护前缀压缩 CoW **ONode 树**与 **LBA 树**，物理块空闲区间由无 CoW 的内存 AVL 树管理。新建数据与树节点直接并发写入 **Random Block Area（RBA）**，元数据 delta 与根节点顺序追加至 **Circular Bounded Journal（CBJ）** 并通过有界 trim 回写 RBA（另为消费级或 NVMe-FDP SSD 提供纯日志后端模式）。
- **五阶段协同乐观流水线**：通过 `Prepare Transaction (PT)` → `RBA Write (RBAW)` → `Prepare Record (PR)` → `CBJ Write (CBJW)` → `Post-Processing (PP)` 微任务流水线，让出等待 I/O 的核心；在 `PR` 阶段检测并回退冲突事务，在 `CBJW` 阶段批量协同提交以摊薄串行写延迟。
- **无结构变更更新与低冲突优化**：以链表式日志布局（Linked Log Layout）将 PG log 作为 delta 直接追加到 CBJ 尾节点，剥离出 CoW B+Tree；利用预分配提示（默认 4 MB）实施 **Delta-Overwrite**，将小块覆写暂存 CBJ 并在 trim 时就地覆写 RBA，减少 LBA 树修改与冲突。
- **核保持策略**：I/O 完成后短暂保留当前核心（小于 0.4 ms 窗口）以吸收后续请求，降低调度切换开销。

### 3. 量化对比与当前演进边界

| 论文与对比场景 | Ceph 基线与测试配置 | 关键量化结果 | 遗留局限 / 洞察 |
|---|---|---|---|
| **[[SeaStore-ATC26\|SeaStore]]**（4KiB 随机写） | `Original`（OSD+BlueStore）vs. `SeaStore`（Crimson+SeaStore），200 GiB RBD，1–24 线程 | 1T 时 SeaStore 13.5K IOPS @ 100% CPU（Original 47.2K @ 约 800% CPU，5.9K/核）；24T 达 **174K IOPS @ 2,400% CPU**（单核 IOPS 提升最高 60%，随机写峰值提升最高 70%） | 24 核扩展未完全线性，因通用 TCP/IP 协议栈无法感知 Ceph PG 映射，请求需跨核转发；4 线程以下 ONode 冲突与设备端重写导致平均延迟与 p99 略偏高 |
| **[[SeaStore-ATC26\|SeaStore]]**（4KiB 随机读） | 近零缓存，32 iodepth，1–16 线程 | 1T/2T 下 Original 耗 290%/600% CPU（约为 SeaStore 的 3×）；16T 下 SeaStore 达 **270K IOPS**（超 Original **2×**，平均节省 **25%** CPU） | 小于 0.4 ms 的核保持空转窗口引入约 0.4 ms 基础延迟开销 |
| **[[SeaStore-ATC26\|SeaStore]]**（YCSB 混合负载） | 5,000 万条 1 KiB 记录（约 950 GiB），32 线程，2 GiB 缓存（SeaStore 12 核 vs. Original 不限核，均耗 1,250% CPU） | Workload A/B/C/D/F 下 SeaStore 吞吐至少达 Original **2×**，并显著降低 p99 尾延迟 | 消除了 RocksDB 存 1 KiB 小对象导致的 SSTable 多层查找与 compaction 干扰 |
| **[[SeaStore-ATC26\|SeaStore]]**（三副本顺序 I/O） | 3 个 OSD（replication=3），512 KiB–4 MiB 块，同机环回 | 顺序写达 Original 的 **93%–99%**；顺序读达 **63%–90%**（表中 512 KiB–4 MiB 为 65%–90%） | SeaStore 尚缺少顺序预读（read-ahead）拉低大块顺序读；多节点真实跨网络集群及 PG 分裂/合并下的端到端表现仍待实测 |
| **[[CacheFS-ATC26\|CacheFS]]**（架构定位对照） | 弹性 LLM 推理权重分发（只读、全文件顺序加载） | 未做直接基准对比，仅作架构对照；CacheFS 在突发扩容中较 NFS/对象存储提速 **44–56×** | Ceph 面向通用强一致读写与中心化/强一致元数据，重型写路径与一致性协议不适合纯只读突发分发负载 |

---

## 作为插件宿主与被集成的底座

| 论文 | Ceph 的角色 | 具体形态 | 关键量化 / 定位 |
|---|---|---|---|
| [[WiseCode-OSDI26\|WiseCode]] | **纠删码插件宿主**（唯一真正跑在 Ceph 上的 OSDI 2026 工作） | 包成 Ceph 纠删码插件，仅 **400 行** C++ 胶水接入 Ceph **v17.2.5**；161 台 `ecs.hfg6.large`（其中 120 个存储节点各 100 GB ESSD、约 170 MB/s、**1 Gbps** 网、512 个 PG、YCSB 预塢 1.46 TB） | 正常写与降级读差异在 **5%** 以内；块大小向上取整到 $\alpha\times$4 KB 引发 Ceph 补零，仅两组配置多出 **6%–7%** 延迟；$4^2\le\alpha\le4^7$ 区间修复流量比 RS-ET / HashTag+ 低 **19.3%–25.3%**（图 6） |
| [[DeclarativeIO-OSDI26\|DeclarativeIO]] | 同类 **append-only 对象/块存储路线**的坐标 | 仅概念对照（真正原型在 HDFS） | 与 HDFS 并列作为“sealed block 不可变”前提的适用面 |
| [[Umap-OSDI26\|Umap]] | DFS 后端族之一 | POSIX-only 运行时，原型跑 GPFS | 未直接测量；但 umap 明确**放弃了** DFS 的块级语义提示 |
| [[DiTing-OSDI26\|DiTing]] | 对象存储备份层的下层 DFS 背景 | 内部 DFS 上的对象存储备份层 | 与 HDFS 式直写形成成本对比 |
| [[Chen-Pretrain-DataPipeline-OSDI26\|Chen-Pretrain]] | 通用分布式存储路线的对照 | — | 作者以数据引力与生态兼容拒绝 3FS/AIStore，而非 Ceph |

### 印证、降温与一次“平台反向绑架研究设计”

- **两条正交的可扩展性路线（印证）**：ATC 2026 [[SeaStore-ATC26]] 走的是“**单机数据路径**”——删掉 BlueStore/[[RocksDB]]、按 PG ID 每核分片，代价是要换整个 OSD 栈；OSDI 2026 [[WiseCode-OSDI26]] 走的是“**集群冗余布局**”——只改编码数学，**400 行插件**就接入主线。两者共同承认 Ceph 的可扩展性瓶颈不在“编码不够快”而在“数据路径太重”，但工程代价完全不在一个量级（一个 **400 行**插件 vs 整条 OSD 栈）。有趣的是 WiseCode 依旧跑在原生 OSD 路径上，说明 SeaStore 的 CPU 效率批判**至今未被 Ceph 主线默认吸收**。
- **平台假设反向绑架了研究设计（新证据）**：WiseCode 自己报告：UCLRC 在 Ceph 上**只能用 4 MB 块**，因为 Ceph 按整条带粒度做客户端 I/O，宽条带下 8 MB 块会触发 **OSD OOM**；而调度实验里 UCLRC 用 64 MB。这与 ATC 2026 SeaStore 指出的“通用 TCP/IP 栈无法感知 Ceph PG 映射”**同构**：Ceph 的既有抽象把可探索的配置空间压成了硬约束，而不是参数。
- **“替代 Ceph”这条路线在本届停止（降温）**：ATC 2026 [[CacheFS-ATC26]] 用“只读突发分发场景下通用强一致 DFS 不划算”来论证绕开 Ceph；OSDI 2026 没有一篇继续这个方向，反而 [[DeclarativeIO-OSDI26]] 把 Ceph 与 HDFS 并列为“已成熟的 append-only 接口对象”。也就是说 Ceph 在 OSDI 2026 从“被重构的瓶颈”降为“被集成的底座”——**评价标准从“引擎快不快”转成了“接口能不能被上层改”**。
- **元数据职责的归属成为新靶子（演进）**：NSDI 2026 [[FalconFS-NSDI26]] 是这条线的下一个相位——它既不换引擎（[[SeaStore-ATC26]]）也不加插件（[[WiseCode-OSDI26]]），而是质疑 CephFS 把路径解析与目录缓存放在**客户端**这个分工本身。判据很硬：DL 集群客户端/服务器比超过 **40:1** 且数据集全共享，同一份 dentry 放服务端能被上百个客户端复用，而 VFS 的 dentry 是 800 字节、服务端自定义格式不到 100 字节。于是 Ceph 的角色从“可改造的引擎”变成“分工错误的例子”——这是比接口问题更彻底的一层。

---

## 关联页面

- **核心论文**：[[SeaStore-ATC26]]、[[CacheFS-ATC26]]
- **OSDI 2026 相关论文**：[[WiseCode-OSDI26]]、[[DeclarativeIO-OSDI26]]、[[Umap-OSDI26]]、[[DiTing-OSDI26]]、[[Chen-Pretrain-DataPipeline-OSDI26]]
- **NSDI 2026 相关论文**：[[FalconFS-NSDI26]]（把 CephFS 作为元数据架构的反例）、[[StreamBus-NSDI26]]（仅以元数据/数据分离作谱系对照）、[[XLL-NSDI26]]（以 Ceph 160 万行 C++ 作为分层构建的成本例证）
- **关联系统与组件**：[[RocksDB]]、BlueStore、Crimson、Seastar、JuiceFS、3FS
- **核心概念与硬件**：NVMe-FDP、Consistent-Hashing
