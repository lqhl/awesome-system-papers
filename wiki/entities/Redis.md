---
type: entity
title: Redis
kind: database
aliases: ["Redis", "Valkey"]
tags: [key-value-store, in-memory-database, container-migration, memory-tiering, memory-layout]
updated: 2026-11-30
---

# Redis

**Redis**（及其开源社区分支 **Valkey**）是系统领域最具代表性的高性能内存键值（KV）与数据结构存储系统。其以单线程事件循环（或局部 I/O 多线程）、基于拉链法（chaining）哈希表的核心索引、`robj` 对象封装与 `rax` 基数树等紧凑数据结构为基础，广泛用于低延迟缓存、有状态微服务以及跨实例会话/状态协调。

在 USENIX ATC 2026 收录的论文谱系中，Redis / Valkey 既是有状态容器与虚拟机实时迁移、CXL 内存分级索引及堆内存布局微架构调优等工作的**核心评估载体与对比基线**，也在内核压缩、系统调用拦截、编译器消毒器优化与回归测试等领域作为标准宏基准反复出现。OSDI 2026 则出现一次角色转变：**几乎没有人再重写 Redis 的索引**，它被当作**标准压力源、干扰受害者与控制通道**——同时，它的尾延迟成为两届最被反复独立测量的量。

---

## 核心系统特征与研究关注点

结合 ATC 2026 相关工作对 Redis 内部实现与运行时特征的剖析，其系统行为主要体现为三个层面：

1. **高内存密度与有状态容器/VM 耦合**：生产中数 GB 至数十 GB 级的内存驻留 KV 数据集（如 2 GB 容器或 60 GiB 虚拟机）以及密集的网络/挂载/TCP 连接状态，使其成为检验有状态工作负载实时迁移停机时间（Downtime）与恢复后吞吐重建速度（TTR）的典型负载（[[SwiftBaton-ATC26]]、[[FM2-ATC26]]）。
2. **拉链法哈希索引与指针跳转访存**：传统全局哈希字典依赖至少 24 字节索引项（key 指针、value 指针、next 指针）与完整 key 存储，引发动态内存碎片、多层解引用以及随机内存访问，导致 2 MiB 大页（THP）与 [[CXL]] 内存分级在原生架构下收益受限（[[CBC-ATC26]]）。
3. **复杂 C 数据结构布局与缓存行敏感性**：内部高频分配的 `robj`、`rax` 基数树节点等 C 结构体容易在多线程与复杂分配器交错下出现跨 64 B 缓存行访问（cache-line crossings），从而在不改动宏观算法的前提下显著影响 L1/LLC 命中率与吞吐（[[HeapLENS-ATC26]]）。

---

## ATC 2026 重点研究交互：使用、扩展与批判

### 1. 有状态容器实时迁移的端到端评估载体（[[SwiftBaton-ATC26]]）

[[SwiftBaton-ATC26]] 将运行 **YCSB-A**（32 线程）的 **2 GB 内存 Redis 容器**作为核心端到端评估与参数消融负载，深入剖析了经 [[RDMA]] 强化的传统 [[CRIU]] hybrid-copy 迁移瓶颈：

- **停机与恢复瓶颈剖析**：在 2 GB Redis 容器迁移中，优化后的 hybrid-copy 仍需 **570 ms** 停机时间（含 checkpoint 116 ms、内存准备屏障 `vmsplice`-and-pipe 166 ms、restore 288 ms）；其中结构性状态串行重建占主导（仅 Network 重建即需 178.77 ms、Mounts dump 需 58.28 ms），且用户态缺页延迟高达约 70 µs。
- **分阶段重建与性能突破**：SwiftBaton 通过占位符松弛将低易变结构重建前移至预暂停（PS）阶段，并以按页提取（`SwiftBaton-K` 单页缺页约 7 µs，`SwiftBaton-U` 约 15 µs）与稀疏 A/D 位热页分桶消除内存导出屏障。在 25 Gbps 限流下，2 GB Redis 容器停机压缩至 **40 ms**，`TTR_50`、`TTR_90`、`TTR_100` 分别达到 **40 ms、72 ms、188 ms**（较优化版 hybrid-copy 分别提升 **14.2×、17.7×、14.6×、6.3×**），且 PS 轻量采样对 Redis 吞吐影响低于 **2%**（p99 延迟升高 5%）。

### 2. CXL 与大页时代的 KV 索引基线批判（[[CBC-ATC26]]）

[[CBC-ATC26]] 以 Redis（及 Memcached）作为现代内存 KV 存储的典型代表与核心对比基线，对其拉链法哈希索引在内存效率、大页利用与 [[Memory-Tiering|异构内存分级]] 下的结构性短板提出系统批判：

- **微架构缓存与 TLB 瓶颈**：在本地 DRAM 对比剥离元数据的精简版 Redis 时，GET 操作中 Redis 最高产生 **10 次 LLC miss/op**（CBC 为 4.5 次）；由于指针跳转导致访存高度随机，启用 2 MiB 大页仅能为 Redis 带来 **5%–10%** 的性能提升（CBC 为 13%–22%），而在社区运维实践中通常还需规避透明大页（THP）带来的内存膨胀与延迟抖动。
- **吞吐与内存占用对比**：在 YCSB A/B/C/D/F（100 万条记录，23 B key / 1000 B value）测试中，单线程 Redis 吞吐为 **10–18 KTPS**，而采用无键 128 位双哈希指纹 + 2-ary 4-slot Blocked Cuckoo 索引的 CBC 单线程即达 **1500–4000 KTPS**，并在多线程（最高 80 线程，读密集负载逼近 10000 KTPS）下持续保持对 Redis **30 倍至约两个数量级**的领先，同时端到端总内存占用比 Redis 降低 **40%–62%**。
- **功能边界反向对照**：文章亦指出无键指纹索引（CBC）因不存储原始 key 字符串，无法像 Redis 一样原生支持遍历真实 key 或范围扫描（如 YCSB Workload E）。

### 3. LLM 引导下的 Valkey 堆内存布局自动调优（[[HeapLENS-ATC26]]）

[[HeapLENS-ATC26]] 针对 Redis 的开源分支 **Valkey**（string cache 负载，80% GET / 20% SET）验证了基于类型感知堆内存布局剖析与大语言模型（GPT-5.5 / Codex 0.137）协同调优的有效性：

- **低开销布局剖析与前端导航**：通过 Clang 源码插桩收集带类型信息的分配历史（Valkey 日志收集吞吐开销为 **5.6%**），并利用模块化组计数（MSC）与时间桶前缀和（BPS）预计算加速前端导航（将 Valkey 52 页视图切换延迟从 805 ms 降至 **79 ms**）。
- **定位 `robj` / `rax` 跨缓存行与 39 行补丁收益**：将 HeapLENS 导出的 8 个时间点代表页布局摘要文本输入 GPT-5.5 后，模型准确定位到 Valkey 中 `robj` 对象与 `rax` 基数树节点跨越 64 B 缓存行的问题，生成仅 **+39 / -3 行（LOC）** 的对齐补丁。实测在 80% GET / 20% SET 负载下将 Valkey 平均吞吐提升 **4.2%**（95% 置信区间 3.7%–4.7%，cache misses/op 降 3.2%，DTLB misses/op 增 1.6%，RSS 因对齐填充增加 9.4%）。
- **对照组反衬**：在无 HeapLENS 引导的情况下，LLM 最初生成了破坏 `APPEND` 语义正确性的对象复用补丁，人工修正逻辑错误后吞吐反而下降 **1.2%**。

---

## 更广谱的 ATC 2026 基准与架构关联

除上述三项核心深度交互外，ATC 2026 多篇论文亦在内存池化迁移、系统安全、编译检测与分布式协调中使用或评述了 Redis：

| 论文 | 交互角色 | 核心内容与量化结果 |
|---|---|---|
| [[SwiftBaton-ATC26\|SwiftBaton]] | **容器迁移核心负载** | 2 GB Redis（YCSB-A，32 线程），停机从 570 ms 降至 **40 ms**（提速 **14.2×**），`TTR_100` 188 ms（提速 6.3×） |
| [[CBC-ATC26\|CBC]] | **KV 索引核心基线** | 本地 DRAM 与 YCSB-A/B/C/D/F 下对比精简版 Redis，CBC 吞吐领先 **30× 至约两个数量级**，内存降 **40%–62%** |
| [[HeapLENS-ATC26\|HeapLENS]] | **布局剖析与 LLM 优化对象** | 引导 GPT-5.5 对 Valkey `robj` 与 `rax` 节点打入 **39 行**对齐补丁，80/20 负载吞吐提升 **4.2%** |
| [[FM2-ATC26\|FM2]] | **CXL 共享池 VM 迁移负载** | 60 GiB Redis VM（YCSB-A）在 0.8 s 内完成迁移（较 `QEMU-Hybrid` 快 **20–68×**），停机低于 150 ms；直连 CXL 性能损失约 16% |
| [[Scalpel-ATC26\|Scalpel]] | **性能回归测试靶标** | 分析 Redis 1.5 年内 485 次提交（耗时 160 h，提速 7.2–8.4×），发现 **20 个**回归（7 个确认、3 个修复，如 `165afc5` 提交 3% 慢化） |
| [[ZswapBoost-ATC26\|ZswapBoost]] | **内存压缩延迟基准** | 单线程 Redis（256 B value）SET/GET 换入延迟降低 **59.77% / 58.97%**；1024 B 吞吐分别提升 **13.7% / 4.5%** |
| [[Courier-ATC26\|Courier]] | **虚拟化网络宏基准** | `redis-benchmark` 读密集负载（256 B）较 `virtio-net` 在 1/16 客户端下吞吐分别提升 **24.5%** 与 **95.93%** |
| [[IBTpoline-ATC26\|IBTpoline]] | **系统调用拦截宏基准** | Redis v8.6.3（`memtier_benchmark` 10:1）开销仅 **0.49%–1.43%**，优于 `zpoline`（2.18%–2.32%） |
| [[SubSan-ATC26\|SubSan]] | **内存消毒器开销基准** | Redis GET/SET 吞吐下降控制在 **6.5% / 7.8%**（各分位延迟增幅低于 9%） |
| [[Paznikov-TSanOpt-ATC26\|TSanOpt]] | **数据竞争检测优化对象** | 原版 TSan 使 Redis 慢 6.2×；`DynSTC` + 内联优化实现 **1.47×** 加速，运行时插桩调用减少 **91%** |
| [[FaaSRep-ATC26\|FaaSRep]] / [[HybridFaaS-ATC26\|HybridFaaS]] | **工作流/调度本地缓存与队列** | 作为工作节点本地状态缓存与 `RUNNING_STATE` 协调存储（FaaSRep），或与 Flask 配合构成 GPU 本地请求队列（HybridFaaS） |
| [[MCPGateway-ATC26\|MCPGateway]] / [[CacheFS-ATC26\|CacheFS]] | **中心化状态瓶颈批判** | MCPGateway 指出依赖中心化 Redis 会话存储导致 4 实例下 P99 延迟飙升约 8 倍（6.81 ms 至 55.61 ms）；CacheFS 采用 Serf gossip 省去 Redis 等中心依赖 |

---

## 在 OSDI 2026 论文中的角色总览

| 论文 | Redis 的角色 | 配置 / 测试床 | 关键量化 |
|---|---|---|---|
| [[FORGE-OSDI26\|FORGE]] | **分离式内存缓存的动机负载**（Redis/Memcached 类） | 3 CN + 3 MN，每台 2× Xeon Gold 6230R、256 GB、100 Gbps CX-5；YCSB + 真实 trace | 单机内务任务在 DM 上从“顺手做”变成主角：LRU 下 **hotness 57.4% + eviction 29.2%**，真正 Get/Set 只 **13.4%**（变长对象下 GC 另占 18.3%–38.2%）；FORGE 吞吐高 **2.0–8.7×**、P99 低 **3.9–13.3×** |
| [[Zeng-CompactionFree-Defrag-OSDI26\|INFINIDEFRAG]] | 大页碎片化基准（YCSB-Redis） | — | 反碎片化（LLFREE、CBMM）与反碎片化+压缩（THP 默认/激进/同步）都只能达到无碎片基线 NoFrag 的 **49%–72%** 吞吐、延迟高 **30%–102%**，部分场景甚至不如完全不用大页的 4 KB |
| [[PeeR-OSDI26\|PeeR]] | 用户态 eBPF 数据面载体（Redis-KFlex） | 99.5%/0.5% 点查/扫描；峰值 **3.6 Mrps = 9 Mpps / 12 Gbps** | 无 PeeR 时 Redis-KFlex 在 50% 配额下占用 **90% CPU**；p99 比“假设 5 µs 抢占”的理想系统差 **7.4×**；PeeR 使 GET p99 降 **19.8×**、吞吐比用户态 KeyDB 高 **3.77×** |
| [[M3U-OSDI26\|M3U]] | post-copy 迁移的 guest 负载 | 1 线程、**24 GB** 工作集、随机 SET；50 Gbps | VM 已恢复后仍出现 **>15 秒**网络中断，PCT 达 **24 秒**，而传统剩余 24 GB 理论上只需 **3.84 秒**（图 3） |
| [[RamRyder-OSDI26\|RamRyder]] | 带宽敏感的延迟型 VM 负载（与 Memcached 并列；YCSB，6000 万 KV） | 双路 96 核 | Redis 在 YCSB-D 下吞吐 **+9%**（Ideal 为 16.2%）；最坏情形（YCSB-A）延迟 +5%，而共享方案高达 **+42.7%** |
| [[MwaitSched-OSDI26\|mwait-sched]] | 同步密集负载 | 20–50 µs 短切片 | Redis get/set 从 0 到 20 µs 切片改善约 **4–5×**；P99 降 **30%–50%** |
| [[Janus-OSDI26\|Janus]] | 机密容器内的 in-memory KV 基准 | 0–8 个恶意共置 guest 压测新 hypercall | Redis 吞吐相对 Kata-PVM **+9.7%**、相对 Kata-KVM **+45.1%**（Memcached 为 +4.4% / +48.2%） |
| [[Mimesys-OSDI26\|Mimesys]] | **尾延迟复现的反例** | CloudLab c220g2（20 核），最多 6 个共置 VM | 吞吐退化只差 **5.3 pp**，但 **p99 退化可相差 9×**——聚合压力器无法复现尾延迟放大 |
| [[Xkernel-OSDI26\|Xkernel]] | 内核常量探针的开销基准（Redis 8.4 + YCSB/ETC） | — | 挂 **32 个** SIE kprobe 吞吐降 ≤**4%**；**128 个**时降 **7–14%**、IPC 降约 6% |

更轻级的引用则分三类：**提出被超越的旧路线**（[[DPA-Store-OSDI26]] 把 Redis/Memcached 的内核路线归为“被网络栈与 NIC–主机 PCIe 边界限制”）、**直接搭配的组件**（[[WriteGuards-OSDI26]] 的 CRINK-L 把值与版本分层，Redis 作为可直接搭配的值层；[[Prism-OSDI26]] 的前端队列；[[Weave-OSDI26]] 的控制通道）、**项目基线**（[[Aletheia-OSDI26]] 的 7 个微服务应用后端；[[vBPF-OSDI26]] 中原生 `scx_central` 使 Redis 退化 **18%**，vBPF 后回到接近 vanilla；[[TypeCraft-OSDI26]] 的 Redis 8.4 实测对象）。

### 印证、降温与一次读数陷阱

- **“索引元数据比数据更贵”被从单机推到分布式（印证）**：ATC 2026 [[CBC-ATC26]] 从单机侧量到 Redis GET 最高 **10 次 LLC miss/op**（CBC 为 4.5）；OSDI 2026 [[FORGE-OSDI26]] 把同一批判升到分布式：内务（hotness + eviction）吃掉 **86.6%** 的 RDMA 流量。两边同一根源：Redis 类系统把 key 存在索引里（Twitter **50% 的 key ≥38 B**），而 FORGE 的 OFM 用**每对象 1 字节**，一个 **1 GB** 表就能追踪 **10 亿**对象。跨届结论是：Redis 的元数据开销不是常数项，而是随容量线性放大的项。
- **角色降温：从“被重写”到“被当作尺子”（演进）**：ATC 2026 三篇核心工作都在改 Redis 本体（CBC 换索引、[[HeapLENS-ATC26]] 改 `robj`/`rax` 布局、[[SwiftBaton-ATC26]] 迁容器）；OSDI 2026 **没有一篇重写 Redis 索引**，连 [[PeeR-OSDI26]] 改的也是 eBPF 运行时而非 Redis。这意味着“向上重写一个成熟 KV”的边际叙事已经谈完，研究重心转到了它**周边**的栈（eBPF、VM 迁移、切片、大页、NUMA 通道）。
- **尾延迟成了两届唯一可继承的“共同标尺”（共识）**：四个不同机制测出四个不同数字——[[Zeng-CompactionFree-Defrag-OSDI26]] 的 **49%–72%** 吞吐、[[PeeR-OSDI26]] 的 **7.4×** p99、[[Mimesys-OSDI26]] 的 **9×** p99 偏差、[[MwaitSched-OSDI26]] 的 **4–5×** 改善。它们互不可比，但方向完全一致：**Redis 的 p99/p50 比值是系统栈的放大器**而非 Redis 自身的常数。
- **一个读数陷阱（冲突）**：[[Janus-OSDI26]] 说机密容器下 Redis 只慢 **+9.7%**，[[M3U-OSDI26]] 却说 Redis 在 post-copy 中出现 **>15 秒**断流。两者不矛盾——前者量的是**稳态 CPU/路径开销**，后者量的是**状态传输路径的失效模式**——但常被合起来误读为“虚拟化对 Redis 影响不大”。另有 ATC 2026 已指出的张力在 OSDI 2026 **未被修正**：中心化 Redis 作会话存储会放大 p99（[[MCPGateway-ATC26]] 实测 **8 倍**），而 [[Prism-OSDI26]]、[[Weave-OSDI26]] 仍然用它做队列与控制通道——**运维便利性仍然压过性能**。

---

## 关联页面

- **核心相关论文**：[[SwiftBaton-ATC26]]、[[CBC-ATC26]]、[[HeapLENS-ATC26]]
- **OSDI 2026 相关论文**：[[FORGE-OSDI26]]、[[PeeR-OSDI26]]、[[M3U-OSDI26]]、[[RamRyder-OSDI26]]、[[Zeng-CompactionFree-Defrag-OSDI26]]、[[Janus-OSDI26]]、[[MwaitSched-OSDI26]]、[[Mimesys-OSDI26]]、[[Xkernel-OSDI26]]、[[DPA-Store-OSDI26]]、[[WriteGuards-OSDI26]]
- **其他关联论文**：[[FM2-ATC26]]、[[Scalpel-ATC26]]、[[ZswapBoost-ATC26]]、[[Courier-ATC26]]、[[IBTpoline-ATC26]]、[[SubSan-ATC26]]、[[Paznikov-TSanOpt-ATC26]]、[[FaaSRep-ATC26]]、[[HybridFaaS-ATC26]]、[[MCPGateway-ATC26]]、[[CacheFS-ATC26]]
- **相关概念与机制**：[[Container-Live-Migration]]、[[Memory-Tiering]]、[[CXL]]、[[Huge-Pages]]、[[Memory-Layout]]、[[Cache-Locality]]、[[RDMA]]
