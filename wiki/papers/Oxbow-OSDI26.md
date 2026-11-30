---
type: paper
title: Oxbow：内核、用户态与计算型 SSD 三方协同的文件系统架构
full_title: "Oxbow: A Coordinated Architecture for Multi-component File Systems"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-kim-jongyul.pdf]]"
source_md: "[[osdi26-kim-jongyul.md]]"
tags: [file-system, kernel-bypass, computational-storage, journaling, fsync, vfs]
updated: 2026-11-30
---

# Oxbow：内核、用户态与计算型 SSD 三方协同的文件系统架构

> **原题**：Oxbow: A Coordinated Architecture for Multi-component File Systems

## 核心问题与洞察

存储设备已跨过 14 GB/s（PCIe 5.0 可达 63 GB/s），但文件系统架构被迫做三选一（图 1）：用户态文件系统（Strata、µFS、OmniCache）延迟低却丢掉内核的 page cache、readahead、权限检查与 `sendfile` 等零拷贝原语；内核文件系统（Ext4）功能完整却在高速盘上变成 CPU 瓶颈；设备内文件系统（DevFS、CrossFS）省主机 CPU 但受限于 PCIe 往返与"弱核"（2.0 GHz ARM 对 4.0 GHz x86）。

作者用一组数据把这个三角具体化（图 2，Varmail）：µFS 吞吐是 Ext4 的 **2.4×**，但 CPU 周期消耗是 **3.4×**，其中 **超过 50%** 花在文件系统层——即用户态文件系统把内核的软件开销换成了自己更高的软件开销。而 CSD 上的算力天生适合**异步、并行、可容忍延迟**的工作，不适合延迟敏感的前台路径。

**核心洞察**：把这四个目标（高性能、内核互操作、低 CPU 消耗、快开发迭代）拆成"按操作粒度分工"而非"按层选边"。关键三条（§3）：
1. **内核对读与写的价值是不对称的**——读走 page fault 能白拿 page cache 与 readahead（内核对顺序读的收益是几十年工程），写则被系统调用与数据搬运拖慢。于是"读穿内核、写旁路内核"（semi-kernel-bypassing I/O）。
2. **元数据不必整块归属某一组件**——把 inode 属性分组，每组只有一个写者（oxLib 写 size/mtime，内核写 uid/gid），就从常规路径上删掉跨组件同步，且**单写者比粗粒度失效/租约更便宜**（对比 µFS 依赖的 lease 撤销/续租开销）。
3. **crash consistency 与文件语义可以解耦**——把 journaling 当作"只认块地址与 extent 的后台工作"下推到设备，就不需要在前台路径做任何 host–device 协商。这是 Split Journaling 的前提。

## 核心设计

四个组件共 53K 行代码（§5）：

| 组件 | 位置 | 职责 |
|---|---|---|
| **oxLib** | 每应用链接的用户库 | 拦截 POSIX 调用，把 read/write 换成 mmap 的 load/store；持有 per-file 脏页与页锁位图；把 fsync 与命名空间操作转给 H-Server |
| **illuFS** | 6.2 内核中的薄 shim | 对 VFS 表现为普通内核文件系统（参与 mount、page cache、readahead、eviction），实际把 I/O 与元数据请求通过 epoll 事件接口转给 H-Server |
| **H-Server** | 受信用户态文件服务器 | 独占存储设备，实现 on-disk 布局、块/inode 分配、索引；准备事务、暂存 fsync 数据、与 D-Server 协调 |
| **D-Server** | CSD 上 | 后台 journaling 与 checkpointing，只认块地址，不理解文件语义 |

### 1. 半内核旁路 I/O（§4.3，图 5–6）
读：oxLib 把 read 变成 mmap 区域的 load → 首次访问触发 page fault → 内核调 illuFS → illuFS 向 H-Server 发用户态读请求 → H-Server 算出块号并用用户态驱动提交 I/O → 回填 page cache。顺序读因此白拿内核 readahead。写：应用 store 到 mmap 页，oxLib 置脏位与页锁位；fsync 时 H-Server 快照元数据、把脏页解析为块地址（必要时分配）、写入独立的 **staging area**，**staging 落盘即返回**，不等设备侧后台提交。

### 2. 共享所有权元数据（§4.2，图 4）
inode 属性切成小组，每组单写者、多读者、放在 POSIX 共享内存区，权限继承文件权限并由内核强制。oxLib 被视为**不可信**：它不拥有的字段（uid/gid）只读映射，因此被攻破的 oxLib 最多伪造自己有写权限文件的 size/mtime，且 H-Server 在使用时重新校验（虚增 size 会在块解析阶段失败而不是泄露未分配块）。脏页位图与页锁位图**只由 oxLib 与 H-Server 使用、内核完全不参与**——这相当于把内核原本的 page-cache 记账工作搬到用户态，省掉模式切换。

### 3. Split Journaling（§4.4，图 7–8）
传统元数据 journaling 中 fsync 与后台提交共享一条日志、必须保序，于是 fsync 被后台提交串行化（图 7a）。逻辑 journaling（iJournaling、FastCommit）解耦了这一点，但仍留下两条细依赖：**in-place 更新依赖**（fsync 的原地写要等于同一文件进行中的后台原地更新完成）与 **POSIX 排序依赖**（fsync 要等该文件之前所有事务提交）。把日志下推到设备只会让这两条依赖变成频繁的 PCIe 协调（图 7c）。

Split Journaling 的做法是给**两条路径都用 data journaling**，从而彻底消除 in-place 依赖，再用 staging 消除 POSIX 排序依赖：
- staging 事务**自包含**：若文件存在任何在途 journal 事务，H-Server 把该文件相关的数据与元数据**重新记入** staging，并记下最新已提交 journal 事务的 ID。于是 fsync 不必等待任何后台提交。
- **DMA 快照兼作影子副本**（图 8）：把事务的所有页拷进一块连续 DMA buffer 一次性搬运，这次"额外拷贝"被重新利用为 page cache 的影子副本——页面只锁到拷贝完成，后续写立刻可继续（对比 JBD2 的 frozen buffer 是懒创建、I/O 在途时冲突写必须阻塞）。同时把全局锁粒度从"每页插入事务"降到"每文件"，而 data journaling 的插入次数远多于 metadata journaling，这个降级尤其关键。
- 后台提交比内核 journaling **更激进**（更短间隔），因为跑在 CSD 核上、搬运靠 DMA，主机侧只感受到 fsync 变小。
- 恢复不变式只有一条：**每个已 fsync 的文件 = 它自包含的 staging 事务 + 该事务记录的 journal 前缀**。悬空 staging 事务可安全叠加在重放后的 journal 状态之上；空闲位图不依赖快照（快照滞后于实际分配），而是扫描事务里的 extent 重建。

### 4. 故障模型（§4.5）
假定 fail-stop。主机侧（oxLib/illuFS/H-Server）崩溃只丢未 fsync 数据，H-Server 重启重连即可，D-Server 不必重启；D-Server 崩溃则两者都重启并跑恢复；CSD 算力失效但存储仍可作为块设备访问时，D-Server 可退回主机运行保可用性。

## 关键证据

测试床（§6.1）：双路 Xeon Gold 5218 @2.30 GHz、128 GB DRAM、3.2 TB Samsung PM1735 NVMe（6.1 GB/s 读、3.6 GB/s 写，支持 SR-IOV 与 NVMe Namespace Sharing）。CSD 用 **BlueField-2 DPU**（8× 2.0 GHz ARMv8 A72、16 GB DRAM、100 Gbps 以太网）加 NVMe-oF/RDMA 暴露同一命名空间来仿真。基线：Ext4（data journaling、39 GB 大日志、关闭 lazy init）、µFS（SPDK、零拷贝分配器模式、server 线程数=客户端数、最多 10 客户端）、OmniCache（移植到真实 CSD）。

- **吞吐（图 10）**：写吞吐最高为 Ext4 的 **4.8×**、比 µFS 高 **86%**；分模式看 append/seq/random 写分别是 Ext4 的 **2.7–4.6× / 1.4–4.5× / 1.3–4.8×**。顺序读吞吐是 µFS 的 **10.5–18.5×**，但比 Ext4 低 **0.2–24%**（readahead 窗口由 32 页调到 128 页即可全面反超）。随机读最优。
- **延迟（图 9）**：append/seq/random 写延迟比 Ext4 低 **2.1–3.5× / 1.2–1.8× / 1.2–1.9×**；但 µFS 比 Oxbow 低至多 **43%**，代价是 Oxbow 多两次内存拷贝（应用→page cache、page cache→SPDK buffer）——这是复用 VFS 的显式代价。4 KB 顺序读延迟比 µFS 低 **18.2×**（靠内核 readahead），比 Ext4 高 **3–29%**；4 KB 随机读比 Ext4/µFS 低 **5.5× / 7.7×**。
- **fsync 时间（表 1）**：单客户端比第二名低 **16.8–19.2×**；10 客户端时差距收窄到 **2.0–2.2×**，因为 I/O 带宽饱和后后台提交没有领先空间了。
- **主机 CPU（图 11）**：写路径能效是 µFS 的 **1.8–3.9×**、Ext4 的 **1.3–4.7×**；绝对占用上 10 客户端时 µFS 要 **7.6 核**（文件服务器约占 80%）、Ext4 只要 **2.9 核**、Oxbow **5.4 核**（其中 H-Server 2.7 核，后台 journaling 线程仅 **0.1 核**）。相对 µFS 主机 CPU 最高降 **55%**。
- **消融（图 12–13）**：`host-jnl`（D-Server 搬回主机）吞吐低至 **21%**、主机 CPU 高 **44%**；`no-stg`（关 staging，fsync 走后台日志路径）延迟 **7.8×**；`no-bg-jnl` 吞吐低 **33%**、fsync 时间 **8.8×**——但它仍优于 Ext4，说明内核旁路写路径本身有效。
- **真实负载**：LevelDB+YCSB（1000 万条 16B key/80B value、10 万操作）在 B/C 类随机读负载上比 µFS 高 **83%/89%**（1 进程）、**34%/37%**（8 进程），E 类比 Ext4 高 **41%**（1 进程）/ **17%**（8 进程），但 D 类（几乎全缓存命中）比 µFS 低 **20%**（同为拷贝开销）。RAG 检索（20 GB 向量库、768 维 3072B + 1024B payload、400 客户端）I/O 延迟比 Ext4 低 **50%**、尾延迟低至多 **45%**。LLM checkpoint（4 GB tensor × 5 轮、每轮 fsync）吞吐高 **58%**、延迟低 **46%**。Nginx 开 `sendfile` 后吞吐是关闭时的 **3.3×**（Ext4 为 3.6×）——零开发成本拿到内核零拷贝。
- **元数据（附录 B，图 16）**：10 客户端时 `stat`/`statall` 是 µFS 的 **19×/10×**、Ext4 的 **57×/30×**（oxLib 直接从共享内存读 inode，零跨界）；`listdir` 反超 µFS 达 **1.5×**；`rename` 绕过 VFS 的粗粒度 rename mutex 用 H-Server 细粒度锁，1→10 客户端扩展 **5.5×**；`create`/`unlink` 因必经 H-Server 与内核，单客户端反而三者最低，10 客户端才追上 µFS（unlink 最高 **1.6×**）但仍落后 Ext4。

## 隐含假设与批判性分析

1. **"CSD 后台工作"的收益靠 DPU + NVMe-oF 仿真，ROM 里没有真正的计算型 SSD**：设备侧用 BlueField-2 的 8 核 ARM + RDMA 访问主机 SSD 来近似，作者声明"RDMA 直接把数据放进主机 DRAM 并刷到 SSD，不消耗主机 CPU，与真 CSD 接近"。但这跳过了真实 CSD 的关键约束：设备内 DRAM 只有 16 GB、SSD 内部带宽与设备核的竞争、以及 SSD 固件对 FTL/GC 的独占。真实 CSD（SmartSSD 一代二代）的 ARM 核往往还要同时跑 FTL，D-Server 的 CPU 预算不会像仿真中那样"独占 8 核且只做 journaling"。
2. **两处拷贝是硬成本，且在低并发/小 I/O 下无法被摊薄**：图 9 显示单客户端小写时 µFS 延迟比 Oxbow 低 43%，D 类 YCSB 也落后 20%。这说明 Oxbow 的胜利条件是"有足够并发把 fsync 的节省摊到拷贝开销之上"。µFS 的零拷贝是通过向应用暴露 SPDK buffer 换来的（牺牲透明性），Oxbow 明确选择了透明性——但论文没有量化"如果不牺牲透明性、µFS 也做拷贝"这一对照，因此 43% 的差距不能全部归因于架构。
3. **staging 区域是一个未建模的新故障域**：staging 与 journal 各自有 superblock，checkpoint 由"哪个区域先缺空间"触发。论文给出恢复不变式与 fail-stop 论证，但没有做 CrashMonkey/ALICE 类的崩溃注入测试，也没有讨论 staging 区域写满时的背压路径（对比 Ext4 用 39 GB 大日志 + 调 checkpoint 阈值来避免日志耗尽，Oxbow 同样"预置足够空间"）。在一个以 crash consistency 为核心贡献的系统里，缺少系统化崩溃测试是显著空白。
4. **POSIX 语义被"按路径选择性放弃"**：staging 事务自包含意味着同一文件的数据可能被**重复记录**（in-flight journal 事务中的数据要重新 log 进 staging），实际写放大在"频繁 fsync + 大文件"时会上涨。论文只在 LLM checkpoint（4 GB 顺序写、一轮一次 fsync）与 LevelDB（很少 fsync）两个极端场景测了写放大，缺少"每写一次 fsync 一次"的中间地带。
5. **共享所有权的权限模型有隐含信任边界**：模型把内核与 H-Server 视为可信、oxLib 不可信，但**共享内存区本身**是三者共写的。若 oxLib 被攻破并恶意不置脏位，会造成数据丢失（不是越权读写）；若它反复置位同一页，会把 H-Server 拖入无效拷贝。论文讨论的是"不能越权"，没有讨论"可用性攻击"。
6. **与作者自述局限的差异**：作者承认拷贝开销与"readahead 窗口需调大"，并把 create/unlink 的性能落后归因于跨界。本文认为更根本的风险是**收益对并发的强依赖**：所有正向结果都出现在 ≥4 客户端或大 I/O 场景，而 Oxbow 的元数据路径单客户端三者最慢、`no-stg` 消融又证明"把 fsync 推给设备"会灾难性变慢（7.8×）——这条边界正好是很多真实负载（编辑器、单线程构建、小文件服务）的默认状态。

## 关联脉络

- **直接对手**：µFS（半微内核用户态文件系统，SPDK、零拷贝分配器、租约式共享，本文最主要的性能与架构对照）、OmniCache（整文件系统跑在 CSD 上 + 主机/设备选择性缓存，代表"设备中心"路线，与 Oxbow 的"只把后台搬上设备"形成清晰对照）、Ext4（内核路线基线，用 data journaling + 大日志避免干扰）。
- **架构谱系**：Strata（跨介质文件系统，租约共享）、DevFS 与 CrossFS（真直连、跨层直连的设备内文件系统）、FusionFS（固件文件系统里的 CISCOps 融合）、λ-IO（统一计算存储 I/O 栈）、TriCache（把缓存搬出内核但丢掉跨进程共享）、SplitFS 与 BypassD（用户态直通 SSD）、RFUSE 与 Aeolia（用户态文件系统通信栈现代化）、Bento 与 Labstor（高速内核文件系统与模块化 I/O 栈）。
- **journaling 谱系**：iJournaling 与 FastCommit（细粒度/低成本的逻辑 journaling，本文把思路**改造到 data journaling 上**以支持设备卸载）、JBD2 的 frozen buffer（DMA 快照的对照物）。
- **同期存储侧工作**：[[DeLFS-OSDI26]]（同样以"把大锁拆到 per-core 域"化解内核文件系统瓶颈，与本篇"跨组件分工"是两种正交的可扩展性路线）、[[LogDrive-OSDI26]]（可组合持久性）、[[DPA-Store-OSDI26]]（网络数据路径上的有序 KV）。
- **实现基础**：[[Linux]]（6.2 内核里的 illuFS）、[[ext4]]（lwext4 提供的 on-disk 逻辑）。
