---
type: paper
title: EMDedup：基于在网嵌入层去重的 DLRM 加速
full_title: "EMDedup: Accelerating DLRM via In-Network EMbedding Layer Deduplication"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857124.pdf]]"
source_md: "[[3828523.3857124.md]]"
tags: [dlrm, in-network-computing, p4-switch, rdma, deduplication, multicast]
updated: 2026-11-29
---

# EMDedup：基于在网嵌入层去重的 DLRM 加速

> **原题**：EMDedup: Accelerating DLRM via In-Network EMbedding Layer Deduplication

## 核心问题与洞察

深度学习推荐模型（DLRM）的容量与效果高度依赖嵌入层（EML，由多个 $N \times d$ 嵌入表 EMT 构成）。随着稀疏特征与类别数增长，TB 级 EML 远超单 GPU HBM 容量，生产级 GPU-only DLRM 通常采用混合并行（EMTs 按模型并行 MP 切分到多节点 GPU，MLP 按数据并行 DP 复制）并通过 RDMA 或 CXL 执行两阶段 all-to-all 通信（Input all-to-all 发送稀疏特征索引，Output all-to-all 返回池化后的嵌入向量，§2.1）。在 Criteo 数据集上，跨节点 all-to-all 通信分别占据训练和推理总迭代时间的 60% 和 65%（§2.1，图 2）。

现有研究主要通过细粒度混合并行（细粒度 MP 均衡负载 + DP 热嵌入缓存）缓解通信瓶颈，但在 TB 级 **multi-hot** 稀疏特征场景下面临三大根本局限（§2.2）：
1. **高昂的 HBM 冗余成本**：将 4 个公开数据集扩展至 1.6 TB 后按 HugeCTR 策略评估（图 3），Criteo Multi-hot 单次特征访问需缓存数百个嵌入；要达到 80% 命中率需消耗 32 GB HBM（占 80 GB GPU 的 40%），且耗尽全部 HBM 仍无法达到 90% 命中率。
2. **额外的梯度同步通信**：训练阶段 DP 缓存的嵌入必须在全 GPU 间通过 AllReduce 同步梯度，使单步训练时间增加 20%。
3. **非微小的 Profiling 开销**：细粒度切分与缓存决策依赖离线或在线统计动态访问偏斜，multi-hot 特征的索引组合语义进一步放大统计成本。

**核心洞察**（§2.3–2.4）：
1. **请求去重在大全局 Batch Size 下逼近理想缓存效果**：由于稀疏特征访问呈强幂律偏斜（Criteo、Alibaba、Avazu 约 90% 访问集中于 1% 嵌入），全局 batch size 增至 16,384 时，跨批唯一特征比例降至仅 10%（图 4b）。在批内做请求去重可获得与理想 DP 缓存相近的远程流量削减，同时几乎不占 HBM 冗余、无需梯度 AllReduce、也无需 profiling。
2. **端侧（GPU）去重存在盲区与算力开销**：GPU 本地去重无法识别跨节点重复请求——扩展到 64 节点（每节点 16 GPU）时，跨节点重复请求占总请求的 20%–40%（图 5）；同时随着 multi-hot 池化规模增大，GPU 去重 kernel 耗时占前向计算时间的 10%–45%（图 4a）。
3. **在网去重（In-Network Deduplication）**：可编程交换机（如 Barefoot Tofino）位于网络汇聚中心，具备跨节点全局视野，能在数据面以线速完成去重与组播，并复用 ATP 在网梯度聚合加速训练。

## 核心设计

EMDedup 采用主机-网络协同设计，由运行在可编程交换机上的 P4 数据面逻辑（4,000 LoC）与通过 PyTorch `ProcessGroup` 扩展接口透明接入的 C++ 通信后端（5,000 LoC，基于 RDMA UD 与滑动窗口选择性重传）组成（§3、§5）。

1. **网络拓扑适配（§3.1，图 7）**：
   - 直接部署于单机架 ToR 交换机，或扩展至大规模 AI 集群常用的 **rail-optimized** 多交换机拓扑：每节点第 $i$ 块 GPU 经专用 $NIC_i$ 连至独立叶子交换机 $L_i$，同一 local rank 跨节点互连等效于一个独立 ToR 域，在各叶子交换机独立运行在网去重与组播逻辑。

2. **统一三类包格式与全流程协同（§3.2、§4.2、§4.5–4.6，图 8、图 9、图 11）**：
   - 交换机为每个键槽位在流水线阶段维护两个 32 位寄存器数组：`key bitmap`（存储首个请求的键）与 `state bitmap`（每位映射一个交换机端口/rank，记录哪些节点请求过该键），使用键的低 16 位索引寄存器（低 16 位碰撞率实测约 1%，碰撞时跳过当前键检查并直接放行以保证正确性，§4.5）。
   - **Input all-to-all**：端侧发出携带稀疏特征与键的 `REQ` 包；交换机线速查表，首个到达的键原样转发并记录 `state bitmap`，后续重复键在包头 `DedupTag` 位图置无效标记。接收 GPU 丢弃无效条目后重建输入并执行查表与池化。
   - **Output all-to-all**：目标 GPU 仅为有效键回传一次 `RESP`；交换机按 `state bitmap` 索引控制面预下发的目的 IP / QP number / QP key 查找表（§5.1），在单次流水线转发内将唯一嵌入线速**组播（multicast）**至所有请求节点。训练模式下同时把 `state bitmap` 填入 `RESP` 的 `Bitmap` 字段。
   - **Gradient all-to-all（训练反向，§4.6，图 11d）**：由于梯度远大于请求（如 256 B 对比 4 B），GPU 先本地预聚合所有重复访问的梯度；若对应 `RESP` 曾被组播（带有有效 `Bitmap`），则更新 ATP 包头 `Bitmap` 并交由交换机执行 [[ATP-ATC26|ATP]] 在网梯度聚合。

3. **解决三大落地挑战的关键机制（§3.3、§4.1、§4.3–4.4）**：
   - **单轮兼容 PyTorch 三轮输入 All-to-All（C1，§4.1）**：原生 PyTorch/TorchRec 通过 `Split` → `Length` → `Value` 三轮顺序 all-to-all 预先协商接收缓冲大小，在网去重会破坏接收长度一致性。EMDedup 引入 **backend-aware dataloader**，在 batch 加载时提前向后端暴露特征缓冲以预先算键，并将三轮合并为单轮 input all-to-all；接收端将 `DedupTag` 标为无效的键对应 `Length` 置 0、丢弃索引后，在本地还原标准 `Split`/`Length`/`Value` 结构，对 table-wise、row-wise、column-wise 并行完全透明。
   - **Multi-hot 组合整体哈希键（C2，§4.3，图 6）**：将 multi-hot 特征拆分按单索引发包会极大增加报文数与聚合延迟。作者观测到不仅单索引访问偏斜，multi-hot 的**索引组合（index combinations）**同样存在强共现偏斜（图 6），因此将完整索引集合连同逻辑表 ID（TID）整体哈希为单键。由于有效去重集合仅限单个 batch 内的活跃特征（Avazu 与 Kaggle 去重后全局唯一比例仅 1% 与 2.78%，§4.7），Criteo Multi-hot 与 DigixCTR 上实测哈希碰撞率低于 0.01%（§4.3）。
   - **位置感知多键编码与 SID 机制（C3，§4.1、§4.4，图 10）**：Single-hot 下载荷仅约 16 B 而 RDMA 包头达 60 B，为此单包聚合 $P$ 个键（实验 P4 交换机单遍流水线无重循环可解析 $P=8$ 个键）。为防止同一键在不同报文处于不同数组位置而被分到不同流水线阶段导致漏去重（图 10a），EMDedup 在初始化阶段提取全局分片计划，为每个逻辑 EMT（包括按 row/column 切分出的子表）分配全局 TID，将每张卡上的有序逻辑表按大小 $P$ 切分为切片并赋予全局唯一 **SID**；数据包内键槽位严格按 TID 升序固定对齐，接收端通过 `SID + 槽位索引` 还原 TID，省去逐键携带 TID 的元数据开销（图 10b）。

## 关键证据

作者在 4 节点物理测试床（每节点 1 块 80 GB PCIe GPU、双路 32 核 CPU、双端口 100 Gbps RNIC，连接 1 台 32×100 Gbps Barefoot Tofino 交换机）以及 NS3 + MAD-Max 大规模仿真平台上，基于 Kaggle、Avazu、Criteo、Criteo Multi-hot、DigixCTR 五个公开数据集（表 1）对比原生 PyTorch（over RoCEv2）开展评估（§6）：

- **物理测试床端到端加速（§6.2，图 12–13）**：
  - 跨并行策略与 batch size，EMDedup 在物理测试床上相比 PyTorch 实现**训练平均 1.74 倍、推理平均 1.94 倍**的端到端加速（摘要）。
  - **推理性能（图 12）**：在 batch size 512–8192 下，table-wise、row-wise 与 column-wise 并行均获得加速，峰值达 **4.1 倍**。Row-wise 增益最为显著（因为行切分导致大量跨 rank 无效查表请求被去重）；column-wise 随 batch size 提速 1.3–2.9 倍；table-wise 下 DigixCTR 因 EMT 数量众多提速 1.4–2.3 倍。小 batch（128–256）受限于固定计算与 kernel 启动开销，加速不明显。
  - **训练性能与耗时拆解（图 13a–b）**：受限于交换机流水线资源（物理原型机仅聚合梯度前 16 B 透传后 240 B，而支持联合去重与聚合的 Tofino 2 最高支持 Dim=64，PyTorch column-wise 要求 Dim≥128 故训练仅测 table-wise 与 row-wise，§6.1–6.2），峰值训练加速达 **2.34 倍**；阶段拆解表明前向与反向 all-to-all 通信被显著压缩，密集计算与查表池化耗时基本不变。
- **大规模仿真性能（§6.3，图 14–15a）**：
  - 在 rail-optimized 拓扑下模拟 8、16、32 台 DGX 节点（每节点 8 GPU、每 GPU 100 Gbps NIC，采用 Tofino 2 完整联合聚合能力与可扩展性最佳的 row-wise 并行），EMDedup 在不同配置下**训练与推理平均加速分别达到 39.05 倍与 8.32 倍**（摘要）。集群规模与 batch size 越大，组播扇出越宽且通信占比从 4-rank 测试床的 78.1% 升至仿真的 99.24%（Avazu 最热 0.1% 嵌入集中了 87.2% 访问），加速比随之大幅放大。消融拆解（图 15a）证实跨节点去重+组播与在网梯度聚合各自贡献独立显著增益。
- **精度、缓存系统对比与丢包鲁棒性（§6.4，图 15b–d）**：
  - **精度无损（图 15b）**：Kaggle 单 GPU 实测哈希碰撞率 <0.001%，AUC 与训练 loss 曲线与基线几乎完全一致；即使人为注入 0.01%–1% 碰撞率，收敛迭代数与模型质量仍无明显退化。
  - **对比缓存系统（图 15c）**：在 1.6 TB Criteo Multi-hot 上，HugeCTR/OPER 需 32 GB HBM 作 DP 缓存以维持 80% 命中率（共需 48 块 80 GB GPU）；EMDedup 仅用 **24 块 GPU** 即可实现 **1.3 倍训练 / 1.1 倍推理**加速，同等 GPU 预算下加速比升至 **1.7 倍 / 1.4 倍**。模型扩至 10 TB 时，32 GB 缓存命中率降至 40% 以下。
  - **丢包敏感性（图 15d）**：组播 `RESP` 丢包率低于 0.1% 时性能损耗微弱；即便在 1% 极端丢包率下性能下降约 50%，仍高于原生基线。

## 隐含假设与批判性分析

- **可编程交换机资源约束与高维嵌入受限**：在网去重与在网梯度聚合共同争夺交换机流水线阶段与寄存器容量。当前原型 Tofino 无法在单流水线容纳 256 B（Dim=64）全量梯度聚合与去重（测试床不得不截断为前 16 B 部分聚合来验证）；即便采用更高规格的 Tofino 2，联合模式也仅支持最高 Dim=64，导致需要 Dim ≥ 128 的 PyTorch column-wise 训练无法启用（§6.1–6.2）。向更大嵌入维度（128/256 及以上）扩展仍面临硬件资源墙。
- **单跳 Rail 域汇聚假设与低位寄存器冲突**：系统要求同一通信域的节点通过单台 ToR 或 rail-optimized 叶子交换机互连以共享全局请求状态（§3.1），跨多层 Clos 交换机时的状态一致性尚未展开。此外，受限于硬件表项，采用键的低 16 位索引寄存器会有约 1% 的索引碰撞率；碰撞时交换机直接放行跳过检查以保正确性（§4.5），在键分布较均匀的负载下可能削弱去重收益。
- **Multi-hot 整体哈希的统计前提与 DataLoader 侵入性**：将整个 multi-hot 索引集合哈希为单键依赖于“批内活跃集合小且存在组合级偏斜”的假设，若遇到低偏斜、超大局部 batch 负载，可能需额外引入 64 位到 32 位无碰撞映射避免精度漂移（§4.7）。同时，将三轮 all-to-all 压为单轮需要修改 DataLoader 暴露批次缓冲（§4.1、§5.2），与复杂异步特征预处理流水线集成存在一定工程耦合。
- **物理测试床规模与仿真加速比差距**：物理集群仅在 4 节点（每节点 1 GPU）上完成验证，而 39.05 倍与 8.32 倍的平均加速比来源于 NS3 + MAD-Max 仿真；该仿真通过复制扩展使通信时间占比升至 99.24%（§6.3），在真实计算更重或网络配置不同的生产集群中，实际收益会按通信占比相应折算。

## 关联脉络

- **与在网聚合及智能网卡卸载的演进关系**：EMDedup 直接复用了 [[ATP-ATC26|ATP]] 的在网梯度聚合协议（并对比了仅在单端口侧串行复制、无法缩减跨节点发送时延且单 rank 成本高昂的 SmartNIC/DPU 卸载方案，§4.7），将“在网计算”从静态稠密集合通信拓展至稀疏动态的 DLRM 嵌入层（[[In-Network-Computing]]）。
- **与分布式 DLRM 缓存及并行框架的对比**：针对 [[TorchRec]]、[[HugeCTR]]、[[OPER]] 等依赖热嵌入复制与细粒度混合并行的方案，EMDedup 在 [[DLRM-Embedding]] 场景下证明了基于 [[In-Network-Deduplication]] 与 [[RDMA]] 组播的无缓存路径，在 multi-hot TB 级模型上能同时规避 HBM 冗余与 AllReduce 同步税。
- **与同类在网 KV 去重及缓存系统的联系**：不同于面向低延迟存储受限于片上 SRAM 容量的 NetCache、FarReach 或 CableCache（§7），EMDedup 不在交换机中持久化存储庞大的嵌入数据，仅在单批生命期内维护轻量级键/端口位图，实现了交换机内存占用与模型规模解耦。
