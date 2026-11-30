---
type: paper
title: DeLFS：面向众核的去中心化日志结构文件系统
full_title: "DeLFS: A Decentralized Log-Structured File System for Manycores"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-ahn.pdf]]"
source_md: "[[osdi26-ahn.md]]"
tags: [log-structured-file-system, scalability, lock-contention, manycore, f2fs, crash-consistency]
updated: 2026-11-30
---

# DeLFS：面向众核的去中心化日志结构文件系统

> **原题**：DeLFS: A Decentralized Log-Structured File System for Manycores

## 核心问题与洞察

日志结构文件系统（LFS）把小的随机写聚成大的顺序写流，在 flash 上写效率极高。但 F2FS、MAX、ScaleLFS、F2FSJ 等现代实现共享同一套**集中式元数据组织 + 全局锁**的保护方式：SIT（segment information table）、NAT（node address table）、SSA、六路 multi-head log 的当前段（curseg）、bio 提交、段链表、discard 控制器全部被跨核共享的粗粒度锁串行化（§2）。

问题的严重性在于**硬件与软件的可扩展性已经完全脱钩**（图 1、图 2）：在 128 核 AMD EPYC 7713 机器上，NVMe SSD（FireCuda 530，2 TB）的裸随机写吞吐随核数线性上升到 **5.24 GB/s**，而所有被测 LFS 到 128 核仍停在**约 1.06 GB/s**；99 分位尾延迟在 64→128 核之间出现明显尖峰。作者做了一个关键的排除法实验（§3.2，表 1）：把已有的可扩展页缓存 ScaleCache（dflush，消除 `io_schedule_timeout()` 节流）叠加上去后，吞吐"几乎没有提升甚至下降"——说明阻塞瓶颈之后还有第二层瓶颈。

逐层剥离后得到一条**瓶颈迁移链**（表 1、表 4）：
1. **walriteback 串行化锁**：per-inode 的 `writepages` 串行化 mutex 使 flusher 必须等前一个持有者提交完才动手。作者指出这个锁其实**不影响正确性**，只是"文件生命周期与段生命周期对齐"的保守设计（§3.2.2），去掉它会让同段内混入多文件页面。
2. **curseg_mutex**：六路日志中温数据日志承担绝大多数写，每个块分配都要拿这把全局锁。MAX 用 mlog round-robin 解决了它，于是瓶颈转移到
3. **io_rwsem**：只有 6 个 bio 结构，合并检查必须在锁内完成。
4. **sentry_lock / seglist_lock / nat_tree_lock+nat_list_lock / cmd_lock**：段级 SIT 条目被一把读写信号量保护、脏段/待回收段位图被一把 mutex 保护、NAT 全局树、discard 命令链表各自一把全局锁——这些"后置瓶颈"只有在前面都解开之后才暴露出来（表 4）。

**核心洞察**（§4）：LFS 的这些锁保护的临界区都很大，硬删不安全；但资源本身可以**切分**。因此把"大资源 + 大锁"拆成 per-core 域，并把**锁的所有权也下放到核**，让"一核对一资源"成为默认路径。真正困难的是跨域访问：覆盖写需要同时更新 SIT（新块置有效）与另一核域内的 SIT（旧块置无效），朴素做法会让两核各持自己的锁等对方，形成环（图 7a）。DeLFS 的答案是**打破"同时持有多把同类锁"这一前提**，而不是再加一层排序。

## 核心设计

### 1. 去中心化组织：per-core 域（§4.3，图 3–6）
deSIT、deNAT、deSSA、curseg-info、free-info、bio-info 全部按核切分，每核只分配/写自己的段。刷页时一个核把一个 inode 的全部脏页**独占**写入自己的段域，因此 inode 的完整 I/O 路径不出核，数据页不会跨核交错。域内空间耗尽时按 round-robin 借用下一核的 free-info（每核一把 `flock`，图 6），保持空间利用率。

### 2. 去中心化解耦锁 DDL（§4.4.3，图 7c、图 8）
对照方案 DFL 采用"按核号升序加锁、降序解锁"的严格排序（类似保守两阶段锁），确无死锁，但两核必须互相阻塞等锁（图 7b），且在无效页多、空间紧张时开销剧增。DDL 的规则是：**任一核同一时刻不持有超过一把同类型锁**。可行性来自两条观察：（1）节点指针只在两个 SIT 条目都更新完毕、且在 node lock 保护下才改为指向新块，因此内存中永远不指向无效块；（2）checkpoint 的 `cp_rwsem` 读/写锁保证所有 DDL 段落在提交记录前后被完整回收或整体回滚。于是覆盖写拆成两次独立的 lock-update-unlock，环依赖自然消失。

### 3. 惰性锁协调 deLLC（§4.5，图 9–10）
DDL 仍会在跨核失效处理上阻塞关键路径。deLLC 在每个核放一个协调器，应用线程只做本地"置有效"，把"置无效"**委托**给目标域所属核的 deLLC 异步执行并立即返回。委托期间的短暂"双有效块"是安全的，因为没有节点指向旧块；checkpoint 线程在拿到 `cp_w` 后**协作式清空所有 deLLC 的待办**再写 commit record。

### 4. 去中心化 GC（§4.6，图 11）
放弃全局段扫描：应用线程在空闲段低于阈值时自发参与 GC，先拿共享的 `gc_r`，再拿自己的 `slock`/`sllock` 在**本地**段链表中选 victim；本地无脏段则按 round-robin 去帮别的核。最早完成者升级为 `gc_w`，等其他线程全部释放后负责把 pre-segment 转为 free 并落 checkpoint。作者承认局部 victim 选择弱于全局最优，但用 WAF 实测证明代价可忽略。

## 关键证据

实现基于 F2FS + ScaleCache，Linux 6.6.8 内核，源码开源（§1）。测试床为 2×64 核 EPYC 7713、96 GB DRAM、FireCuda 530 NVMe（裸随机写/读/混合 5.3/3.2/3.5 GB/s），FIO 默认每线程 2.2 GB 文件、4 KB 请求，128 线程共 **281.6 GB**（§5.1–5.2）。

| 维度 | 结果（128 核） |
|---|---|
| 随机写 vs F2FS/MAX/ScaleLFS/F2FSJ | **4.34× / 4.29× / 4.10× / 4.50×** |
| 叠加 SC+SF 后 vs 四者 | **3.70× / 6.41× / 3.05× / 3.89×** |
| P99 尾延迟（对最优变体） | 低 **3.73× / 2.75× / 3.5× / 2.75×** |
| GC 阶段（30 GB 分区、128×228 MB≈28.5 GB 覆写） | 应用执行时间低至 **2.77×**，设备带宽高 **2.32×**，持续性能超 ScaleLFS **2.00×** |

- **宏基准**（filebench，表 3、图 13）：fileserver **2.34× / 2.40× / 2.22× / 2.43×**、varmail **1.66× / 1.86× / 1.18× / 1.73×**、videoserver **1.31× / 1.55× / 1.36× / 1.32×**（对 F2FS/MAX/ScaleLFS/F2FSJ）。varmail 的收益主要来自删除路径上 `sentry_lock` 争用的消失。
- **RocksDB + YCSB**（1000 万记录、每字段 4 KB、128 核）：Workload A **1.78× / 1.60× / 1.81× / 1.62×**、B **1.19× / 1.26× / 1.77× / 1.22×**、F **1.98× / 1.95× / 1.71× / 1.96×**、update-only **2.24× / 2.14× / 2.54× / 2.20×**。三种读写混合负载都正向，说明脏页路径的拥塞会外溢到读。
- **锁方案消融**（表 5）：先把 SSD 填到 1.8 TB 再覆写 281.6 GB，触发约 **7300 万**个无效页。deLLC 相对 DFL 提升 **89.63%**、相对 DDL 提升 **43.83%**，而委托总耗时仅 **1.32 s**。
- **开销与老化**（§5.6）：额外内存最多 **1.1 MB**（1121.67 KB），checkpoint 额外磁盘开销 **11.9 KB**。做 300 次 Linux git pull + 递归 grep 老化后，DeLFS 仍比 F2FS 快至多 **1.96×**；空间压力 75%/50%/25%/10% 可用时分别快 **2.37× / 1.93× / 1.63× / 1.17×**，但 **1% 可用空间时两者几乎持平**。
- **WAF 代价**：F2FS 1.088 → DeLFS 1.101（+1.2%），GC 引入的 WAF 为 0.036 对 0.023，最终只贡献 0.013 的总增量。
- **崩溃一致性**：CrashMonkey 的 `checkpoint_example` 与 `create_delete` 工作负载全部通过（§5.7）。

## 隐含假设与批判性分析

1. **本论文实测的是"最快消费级 NVMe"，不是数据中心 SSD 或 ZNS**：FireCuda 530 是单盘、5.3 GB/s 写上限。DeLFS 的收益全部来自锁争用的消除；当设备本身成为瓶颈（多盘聚合到 20 GB/s 以上、或 ZNS SSD 需要 zone 与段严格对齐）时，per-core 段域的"核数 = 域数"映射会与设备的并行单元数量不匹配，round-robin 借域也会破坏 zone 顺序写的语义。论文 Related Work 提到 Z-LFS，但没有在 ZNS 上验证。
2. **"核数即域数"的静态划分在核数变化或 CPU 配额受限时缺乏弹性**：128 核机上 128 个域、每域一个 curseg 与一组 bio。容器化部署（cgroup 只给 8 核）下会有大量域长期空转，元数据与 checkpoint 空间浪费；论文只测了"域数 = 核数"，没测域数远小于或远大于核数的配置。额外 11.9 KB 存储与 1.1 MB 内存在 128 域下微不足道，但这是**线性随域数增长**的量。
3. **依赖"checkpoint 不频繁"这一前提**：DDL 与 deLLC 的正确性论证都建在 `cp_rwsem` + roll-forward recovery + checkpoint 稀疏之上（§4.4.3 明确写"checkpoint 因 roll-forward recovery 而不频繁"）。F2FSJ 的整篇动机恰恰是 F2FS checkpoint 太慢。对于元数据密集（大量小文件 create/delete）或需要更频繁 checkpoint 的负载，LFS 尾部需要反复"等待并协作清空 deLLC"，惰性化收益会被吞掉——作者自己把"集成 F2FSJ 式 journaling"列为未来工作（§6），等于承认这一情形未覆盖。
4. **WAF 结论只在一个非常特定的 GC 场景下成立**：30 GB 分区、28.5 GB 覆写、单次运行，WAF 从 1.088 涨到 1.101。局部 victim 选择的代价取决于**脏段在核间的偏斜度与稳态占用率**。论文自己也观察到 1% 可用空间时优势归零、10% 时只剩 1.17×，正好对应"跨域失效 + 借用空间"变成主路径的区间。长期 90% 以上占用率下的 WAF 漂移未被测量。
5. **读路径"不受影响"是保守结论而非优势**：图 12b 显示读吞吐与其他 LFS 持平。作者解释是读路径本就允许多线程并发。但这意味着 DeLFS 在读密集或写比例极低的场景里几乎没有增益（videoserver 的 1.31× 也已接近噪声下限），性能叙事完全依赖写密集与 SSO 空间充足。
6. **与作者自述局限的差异**：作者列出的局限是"局部 victim 选择可能次优，但 WAF 影响很小"以及"未集成 journaling"。本文认为更关键的是**负载/硬件耦合**：单盘消费级 NVMe + 写密集 + 空间充裕 + checkpoint 稀疏，这四个条件同时成立才有 4× 量级的收益。

## 关联脉络

- **直接对手**：F2FS（OSDI 生态中最主流的 LFS，DeLFS 的实现基座）、MAX（用 mlog round-robin 缓解 curseg 争用，但把瓶颈推给 bio 提交）、ScaleLFS（并行 GC 与并发 victim 选择，DeLFS 在其上进一步去中心化整条常规 I/O 路径）、F2FSJ（去中心化 epoch journaling，压 checkpoint 时间）。
- **文件系统可扩展性谱系**：SpanFS（微服务式组合）、ScaleFS（内存态与磁盘态解耦以减锁争用）、CJFS 与 Z-Journal（并发/每核 journaling）、uFS（半微内核 + 分区数据结构 + inode 迁移）、ScaleCache（并发 XArray + dflush，本文的关键对照组件）。DeLFS 的定位差异在于它是**第一个把 LFS 的元数据、数据、GC 三条路径统一按核域去中心化**的工作。
- **同期存储侧工作**：可与 [[WiseCode-OSDI26]]（宽条带向量码的可扩展性）、[[LogDrive-OSDI26]]（云共享日志的可组合持久性）、[[TimelockDrive-OSDI26]]（存储内时间基防御）并读，观察 OSDI 2026 在"存储层可扩展性 vs 存储层语义扩展"两条线上的分野。
- **系统与实现基础**：[[Linux]]（6.6.8 内核实现）、[[ext4]]（对照的传统日志文件系统路线）、[[RocksDB]]（真实应用评测载体，其写入放大与 LFS 的 WAF 直接耦合）。
