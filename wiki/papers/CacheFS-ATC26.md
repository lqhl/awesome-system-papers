---
type: paper
title: "CacheFS：云规模 LLM 权重分发的 P2P 协同缓存文件系统"
full_title: "CacheFS: Peer-to-Peer Cooperative Caching for LLM Weight Distribution at Cloud Scale"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857016.pdf]]"
source_md: "[[3828523.3857016.md]]"
tags: [llm-serving, model-distribution, p2p-caching, distributed-file-system, cold-start, rdma]
updated: 2026-11-29
---

# CacheFS：云规模 LLM 权重分发的 P2P 协同缓存文件系统

> **原题**：CacheFS: Peer-to-Peer Cooperative Caching for LLM Weight Distribution at Cloud Scale

## 核心问题与洞察

云上弹性 LLM 推理面临剧烈的流量波动（生产租户 24 小时 trace 显示活跃实例数在 29–155 之间波动 5.3×，单日触发 92 次扩容事件，单个 2 分钟窗口最多新增 12 个实例），要求平台在数分钟内拉起数十个 GPU 实例（§2.1，图 1）。冷启动流程中权重拉取占总延迟的约 87%（§2.2，图 2）：例如在生产默认 1–5 Gbps/客户端的网络存储带宽下，单节点从 NFS 拉取 Qwen2.5-72B（136 GB）需约 9 分钟，而 50 实例突发扩容会因共享上游带宽退化为 $O(N)$ 争用，端到端耗时达约 28 分钟；从对象存储单节点加载 DeepSeek-R1 亦需约 19 分钟。为吸收突发流量而维持相当于峰值 30–40% 的空闲热备 GPU 池（warm standby），造成了极高的算力浪费。

论文的核心洞察在于利用 **LLM 权重加载高度受限的 I/O 画像**（§2.3）与**集群闲置资源的不对称性**（§2.4）：
1. **受限的 I/O 画像**：模型权重文件发布后完全**只读**、必须**全文件加载**才能开始服务、以 **safetensors 近乎顺序读取**、且同一次突发扩容中的多个副本访问**高度同构重复**（迭代版本间字节复用少，真正有价值的是同一扩容波次内跨副本复用）。因此，系统可以彻底舍弃通用分布式文件系统（如 Ceph、JuiceFS、3FS）所需的写路径、日志、锁与强一致性协议。
2. **核心机制洞察（Hash-Aware Cooperative Eviction）**：单机 Host DRAM 通常为 GPU 显存的 2–8×（1–2 TB 对 640 GB），且正日益与 KV-Cache 卸载竞争内存容量；当单个节点无法完整缓存 400–650 GB 级别的大模型（生产中 $N \cdot C < B$ 的 pod-hour 占比已从早期低于 5% 上升至超过 60%，§5.10）时，如何让各节点的部分缓存协同等价为一个集群级完整缓存？CacheFS 让各节点在内存受压时依据一致性哈希环优先保留自己负责的块，无需中心协调或逐块协同即可使集群局部缓存的并集收敛至全模型覆盖。

## 核心设计

CacheFS 采用极简的分层只读架构（约 30k 行 Go 主体代码 + 约 500 行 C++20 协程 RPC shim，§4.4），将控制面与数据面彻底解耦（§3.1，图 3）：

- **访问接口与零拷贝宿主机 Daemon（§4.1–§4.2）**：提供 FUSE（基于 `go-fuse`，兼容未修改的 vLLM、SGLang、Transformers）、原生 C/Python SDK（绕过内核 VFS 往返）及宿主机共享 Daemon。同机多容器通过 UDS/VSock 连接 Daemon，借助 `memfd_create()` + `SCM_RIGHTS` + `mmap` 实现跨地址空间零拷贝共享，避免重复缓存与重复加入集群。VFS 对所有写入口直接返回 `EROFS`。
- **五层严格查找链（§3.1、§3.4，图 3）**：读请求依次经过 ① 本地缓存（默认 128 GiB `memfd` 内存或磁盘，块大小 4–128 MiB，生产用 128 MiB）→ ② `metaMap` 中的 P2P peers（最多尝试 10 个候选节点，单节点 30s 超时、失败后拉黑 15s）→ ③ 持有完整副本的 Seeders → ④ 跨部署预热层 CacheRoot → ⑤ 远端上游存储（NFS / 对象存储网关 / 本地 FS）。节点内部通过 `PendingOpsManager` 合并并发同块请求，但跨节点尚无 single-flight 协调。
- **Gossip 元数据与 gRPC Tracker 同步（§3.3、§6.1）**：使用 Serf（SWIM）维护去中心化成员发现、秒级故障检测及按 Serf-group tag 划分的多租户/多部署逻辑隔离，并通过 `announce`/`revoke` 事件广播块归属，省去 etcd、ZooKeeper 或 Redis。针对新节点突发加入时 Serf 事件在重负载下易丢消息导致回源激增的问题，改为在入群时通过**直连 gRPC Tracker Exchange** 从现有 peer 拉取全量视图，并每 120s 周期性与随机节点对账。
- **哈希感知协同淘汰（Hash-Aware Cooperative Eviction，§3.4）**：所有节点共享一致性哈希环（每物理节点 100 个虚拟节点）以确定块 $b$ 的责任节点 $R(b)$。节点 $i$ 触发内存淘汰时执行五轮渐进策略：第 1–3 轮优先淘汰 $R(b) \neq i$ 的非责任块（先两两比较再直接淘汰）；仅当空间仍不足时，第 4–5 轮才对所有块回退为 2-random 淘汰。关键区分在于：**哈希环仅决定驻留保留（retention），数据路由仍由 Gossip 驱动的 `metaMap` 决定**（§7），从而使缓存覆盖率与环视图短暂不一致解耦。
- **无源分发与 CacheRoot 破除冷启悖论（§3.2、§3.6）**：
  - *无源模式（Sourceless）*：针对无上游存储访问权限的场景（如微调产出直推推理节点），由提供者扫描目录并广播就绪事件，消费者通过单次 `LoadMeta` 获取 inode 树并呈流行病式 $O(\log N)$ 扩散；满足 $N \cdot C \geq B$ 时尽力保证可用性（缺失则报错不回源）。当前生产因容灾考量主要使用有源路径。
  - *CacheRoot*：为解决首个波次集群全空时的“冷启悖论（bootstrap paradox）”，在每个云区域部署常驻预热集群，对外暴露 gRPC Tracker（5s 本地缓存、2s 超时）和可选独立 NIC 隔离的数据通道；用户集群预热完成后，CacheRoot 流量降至零。
- **主动预加载与高性能数据面（§3.4–§3.5、§4.3）**：除默认 24 块顺序预读外，利用推理框架启动与 CUDA/shard 初始化期间 30–60s 的 I/O 空窗期发起 `preload`（支持 `--broadcast` 广播全集群）。数据面 `coro-rpc` 通过 CGo 桥接 C++20 协程网络库，消除 Protobuf 序列化开销并支持单连接多路复用与带宽上限控制（防止挤占同机推理流量），同时提供基于 RoCE v2 的可选 RDMA 路径（128 KiB 预注册 bounce buffer，按连接探测并透明回退 TCP）与入缓存前 CRC32 校验。缓存页全部通过 `memfd_create()` + `mmap` + `madvise(MADV_HUGEPAGE)` 分配在 Go 堆外并配手动引用计数，同时将 `GOMEMLIMIT` 调高至 1 GiB，避免 `GOGC=100` 引发 2× 内存膨胀与 OS OOM kill（§6.1）。

## 关键证据

CacheFS 已在大型云推理平台跨四个区域、十万卡级 GPU 集群中连续运行超过 18 个月（2024 年 11 月上线，2025 年 9 月引入 CacheRoot），核心实测与微基准结果如下（§5，表 1）：

| 测试场景与对比基线 | 关键性能提升 | 对应章节 |
|---|---|---|
| Qwen2.5-72B（50 实例突发 vs. 云 NFS） | 约 28 分钟降至 30s（56×） | §5.2 |
| Qwen2.5-72B（100 实例突发 vs. 对象存储） | 6,666s 降至约 150s（44×） | §5.2 |
| DeepSeek-R1（单节点加载 vs. 对象存储） | 约 19 分钟降至 200s（降幅 82.5%，5.7×） | §5.2 |
| Qwen3-235B（约 470 GB，含配套快启运行时 vs. 对象存储） | 6 分钟降至 60s（6×，权重加载约 5.5 分钟降至约 45s） | §5.2 |
| CacheRoot 首波冷启与后续 P2P 扩容（vs. 对象存储） | CacheRoot 提速 3.1–4.6×；P2P 提速 3.6–6.4×（DeepSeek-V3.2 达 43.6 Gbps） | §5.3 |
| 突发规模扩展性（Qwen2.5-32B，Node-16G / Node-10G） | 预热后完成时间几乎与 $N$ 无关：50→100/100→200/200→400 为 12.4s/13.6s/14.5s（约 0.3% 回源）；10G 节点 100→200 从 485s 降至 55s（8.8×） | §5.4 |
| 数据面吞吐（`coro-rpc` TCP 200G / RDMA 400G） | TCP 达 140 Gbps（为 gRPC 29 Gbps 的 4.8×）；RDMA 单卡 360 Gbps、双卡聚合 485 Gbps | §5.5 |
| 访问接口吞吐（40 GiB 顺序热读） | 原生 SDK 达 18.4 GiB/s（为 FUSE 5.9 GiB/s 的 3.1×，接近 tmpfs 的 19.3 GiB/s） | §5.5 |
| 60s 主动 `preload`（Qwen2.5-72B 8 波次扩容） | 读耗时降低 7–41%（均值 27%，热集群波次稳定降 35–41%；200s 窗口使 10→100 从 128.4s 降至 29.5s） | §5.6 |
| 内存受压淘汰对比（60 GiB 缓存 vs. 136 GB 模型） | 冷启 0→3 读耗时减半（247.6s vs. 474.8s）；3→4 扩容实现 **0 次回源**（113.7s vs. 2-random 的 831 块/节点回源、260.2s） | §5.8 |
| 集群日均 GPU 节流收益（含配套快启运行时） | 减少峰值热备池规模，日均节省超过 7,700 GPU 卡时 | §5.10 |

消融实验（§5.9，图 11）进一步表明：在 Node-10G 的 100→200 扩容中，引入 gRPC Tracker Exchange 将完成时间由 83s 降至 55s（缩短 34%），并将每实例 2.1 GiB 的回源降至 0。尾延迟测试（§5.7，图 9）显示预热波次 P90/min < 1.2，即使全冷启到 $N=100$ 也没有长尾（P90 与最大值相差在 5% 以内）。

## 隐含假设与批判性分析

1. **安全与多租户隔离边界**：集群内部控制面与数据面均采用明文传输，仅依赖 VPC 与 Kubernetes 命名空间基础设施隔离；Serf-group tag 可防误串群但无法防御恶意节点（§6.3）。作者将 mTLS 与受认证的 Serf join 列为后续工作。
2. **对比实验与归因局限**：论文未在相同硬件条件下与 3FS 或 Dragonfly 做端到端头对头基准测试（§6.3）；Qwen3-235B 的 6× 加速及日均 7,700+ 卡时的生产收益均与“配套快启运行时（companion fast-startup runtime）”耦合，论文未完全剥离两者及不同上游存储路径的独立贡献（§5.2、§5.10）。
3. **跨节点并发回源缺失与容错验证不足**：节点内有 `PendingOpsManager` 合并请求，但跨节点缺乏 single-flight 机制，在 Gossip 传播完成前多个节点仍可能重复向冷上游拉取同一块（§3.1、§6.3）；对故障优雅降级的结论来自生产观察而非受控故障注入（§6.3）。
4. **负载泛化限制与 KV-Cache 内存竞争**：系统依赖强只读、全文件顺序读取假定，明确不适用于碎片化或随机小块读取负载（如 LoRA adapters，§6.3），且同一挂载生命周期内不支持原地更新（§3.7）。更值得注意的是，在长上下文推理场景下，CacheFS 与 Mooncake、vLLM CPU offload 等 KV-Cache 卸载系统争夺同一块宿主机 DRAM 池，目前两者内存上限仍独立静态配置，尚未实现动态协同调度（§6.4）。
5. **物理层面与运营启示**：RDMA 双网卡以上扩展停滞在 485 Gbps（作者推测与内存页未 pre-fault 有关，§3.5、§5.5）；此外即使有 CacheRoot，新模型首波依然较慢，生产中仍需靠运维预先调度 3–5 个实例的 priming wave（§5.10），说明“零冷启运维干预”尚未完全消除。

## 关联脉络

- 与推理引擎及冷启动系统互补：[[vLLM]] 与 [[SGLang]] 负责显存与计算侧的 [[KV-Cache]] 管理，而 CacheFS 专注消除其启动前的权重 I/O 瓶颈；[[ServerlessLLM]] 侧重本地多级存储检查点加载，CacheFS 则将优化拓展至跨节点集群级 P2P 内存协同。
- 与分布式缓存及存储对比：[[Ceph]]、[[JuiceFS]] 与 [[3FS]] 提供完整读写语义与中心化/强一致元数据服务，而 CacheFS 依托 [[Consistent-Hashing]] 协同淘汰与 [[Gossip-Membership]]（SWIM/Serf）专攻只读突发分布；[[Dragonfly]] 与 Kraken 聚焦 OCI 镜像层 HTTP P2P 与中心调度器，CacheFS 则直接提供无中心协调器、兼容 POSIX 的文件接口。
- 未来协同演进方向：文中指出将探索与 [[Mooncake]] 等 KV-Cache 卸载池协同划分宿主机内存（§6.4），以及引入 generation-tagged 键扩展至可共享的 KV-Cache 前缀复用与 GPUDirect RDMA 直传。
