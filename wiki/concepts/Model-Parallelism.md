---
type: concept
title: 模型并行
aliases: ["Tensor Parallelism", "Pipeline Parallelism", "Expert Parallelism", "Context Parallelism"]
tags: [model-parallelism, tensor-parallelism, pipeline-parallelism, expert-parallelism, context-parallelism, llm-serving, distributed-training]
updated: 2026-11-30
---

# 模型并行 (Model-Parallelism)

**模型并行（Model Parallelism）**指将超出单计算设备算力、显存容量或内存带宽的神经网络参数、稀疏专家、激活状态或长上下文序列切分至多台设备协同执行的技术体系，涵盖**张量并行（TP）**、**流水线并行（PP）**、**专家并行（EP）**与**上下文/序列并行（CP/SP）**，并在集群层面常与**数据并行（DP）**组合部署。

随着大模型向长上下文、多轮智能体（Agentic）、强化学习后训练（RL）、稀疏混合专家（MoE）、混合注意力（Hybrid Attention）以及异构/Serverless 平台演进，传统假设“静态均匀切分、同构硬件互联、阶段同步锁步”的 3D/4D 并行范式正发生系统性转向：模型并行不再只是离线固化的计算图划分，而是下沉并融合进**在线调度器、异构内存层级、前缀/片段缓存与容错恢复路径**之中。OSDI 2026 进一步把这一转向推到**并行表达的注解层**（[[Hetu-v2-OSDI26]]）与**通信栈的控制面**（[[UEP-OSDI26]]、[[UCCL-Tran-OSDI26]]）。

---

## 问题空间：静态均质并行的六重结构性张力

在经典预训练与早期在线推理中，TP、PP、EP、CP 与 DP 通常通过离线网格搜索绑定到固定设备组。9 篇 ATC 2026 论文从推理服务、微调、RL 后训练与容错恢复等不同维度揭示了静态均质并行的失效根源：

1. **请求长度偏态与阶段需求的动态分化**：真实交互与智能体负载兼具大量短请求与少量超长请求，且 Prefill 与 Decoding 对 TP 的偏好截然相反。[[ATP-ATC26]] 剖析显示，在 A40 上运行 Llama-3.1-8B 时，512 tokens 短 Prefill 下 TP4 效率跌至 45.0%（TP2 为 75.3%），而 64K 长 Prefill 必须依赖 TP4 将耗时从 TP1 的 22.1 s 压至 6.6 s（效率回升至 83.8%）；长上下文 Decoding 则因大 TP 降低单卡 KV 显存压力、聚合带宽并放大可行批大小，使单卡效率在 64K 时反超 TP1（TP2 达 148.8%、TP4 达 163.9%）。同时，即使按 95 分位静态切分 P/D 比例，时变轨迹中仍有 20.7% 的时间出现单阶段预算溢出。
2. **显存容量膨胀与低速/异构互联瓶颈**：在 GPU Serverless 多模型并发下，纯 DP 副本占用 $O(NM)$ 显存，引发频繁模型换入换出（分别占 [[INFless]] 与 [[Torpor]] 总执行时间的 32% 与 21%，[[HybridFaaS-ATC26]]）；在消费级 GPU（如 24 GB RTX 4090）微调中，PCIe 带宽不足 NVLink 的 20%，使 ZeRO-Offload 类 DP 集合通信耗时高达 70%，而传统 PP 的物理权重绑定与整数倍阶段限制（$S = vN$）造成 30% 的流水线气泡（[[RoundPipe-ATC26]]）；在长尾解码下，长请求持久钉住 HBM 引发显存饥饿，而步内算子级 CPU 卸载的同步停顿可达 GPU 专家计算时间的 196.3%–215.9%（[[Chorus-ATC26]]）。
3. **MoE 稀疏激活偏斜对 EP 推理与容错的双向冲击**：在 MoE 服务中，Decode 受限于 HBM 带宽，单步耗时取决于 batch 内激活的去重专家并集大小（在 MI300X 上固定 batch size 为 64 时，激活专家数从 16 增至 128 会使单层延迟暴增 4.7×，[[ELDR-ATC26]]），且高维 EP 排布若脱离集群路由特征将难以充分复用专家权重；在 MoE 训练中，专家参数与优化器状态占检查点体积的 90% 以上，token 路由偏斜在 EP 架构下直接映射为跨 rank 的专家更新不均与恢复期负载短板（[[MoECatch-ATC26]]）。
4. **分布式上下文状态的碎片化与通信错配**：在多轮智能体 ReAct 会话中，65% 的会话跨越超过 5 个实例，33.5K 历史上下文的 [[KV-Cache]] 散落于全集群；传统序列并行（如 `LoongServe`）跨轮重算，而分布式存储方案（如 `Mooncake`、`LMCache`）将约 17.6 GB KV 全部拉回单实例执行，受限于单机计算与通信瓶颈（[[Axon-ATC26]]）。同样，混合注意力模型在 100K 冷启动请求下即使启用 TP-8 仍需 17.74 s（[[HYPIC-ATC26]]）。
5. **训练侧共享前缀计算图的并行不对称性**：在 GRPO 等 RL 后训练中，共享前缀 $P$ 与 $N$ 条采样后缀 $S^{(i)}$ 构成高度不对称的计算图。将前缀复用耦合进单次计算图或融合算子时，混合前缀（仅提供 KV）与后缀（全量计算）会导致 CP 负载均衡失效，而同组打包会阻塞 PP 1F1B 流水线填充（[[PrefixFlow-ATC26]]）。
6. **异构性从「运行时调度」渗入「并行表达」与「通信栈」**：ATC 2026 假定并行网格一旦确定、设备同构且通信组成员静态，只把弹性留在调度层。OSDI 2026 打破三层假设：(a) **表达层**——Llama 3 在 54 天训练中出现 419 次中断，MLaaS 普遍混用多代 GPU；16×H800+32×H20 混布时 Megatron 从同构 9.54 s/步退化到 10.45–14.46 s，而层级异构注解保持 6.05–7.10 s（[[Hetu-v2-OSDI26]] §9）。(b) **模型层**——Qwen3-Next 每 4 层按 3:1 交错 GDN 与 full attention 并叠加 TopK=10/512 的 MoE，使 2-stage 划分产生 8 种 overlap pair，固定模板的重叠收益差达 3×（[[Tessera-OSDI26]] §2.3）。(c) **通信栈**——EP 通信可占前向 43.6%、训练 32%、服务 47%，而 IBGDA 需 m 种 GPU × n 种 NIC 的 O(m×n) 适配（[[UEP-OSDI26]] §2）。

---

## 核心机制与分类谱系

围绕上述张力，最新系统沿四大核心并行维度展开了机制重构：

### 1. 张量并行（TP）：最小化兜底、异构固定池与跨 CPU 节点扩展

- **两阶段解耦与最小 TP 兜底（[[HybridFaaS-ATC26]]）**：针对 $\text{TP} \times \text{PP} \times \text{DP}$ 组合空间的指数搜索（$O(2^G)$），HybridFaaS 提出仅在单卡无法满足模型延迟 SLO 时启用 TP，并在 Phase 1 直接锁定满足 SLO 的最小 TP 度 $t^*$，将 $t^*$ 张 GPU 封装为一个逻辑放置单元，从而彻底消除 TP 搜索维度，使 Phase 2 能够通过 $O(G^2)$ 动态规划实时求解 PP/DP 扩容方案。
- **固定 TP 异构实例池 + 调度层自适应（[[ATP-ATC26]]）**：ATP 摒弃了 `Amoeba` 等系统在运行期动态重配置 TP 所需的通信组重建与状态重排代价，而在同构 GPU 上维持固定 TP 度的异构实例池（如 16 卡 A40 上的 `P[4,2,2,1,1], D[4,1,1]`）。快路径调度器用统一的 `LogSumExp 池前沿 + 单侧二次 SLO 风险` 排序规则，以 94–310 µs 决策耗时自动将短 Prefill 路由至小 TP、长 Prefill/Decoding 路由至大 TP；慢路径则基于前瞻性长上下文风险信号动态排空并重平衡 PD 角色。
- **跨 AMX CPU 节点的张量并行与拓扑寻优（[[Chorus-ATC26]]）**：为避免步内 CPU–GPU 同步阻塞，Chorus 将长尾 Decode 请求通过 `Mooncake` over RDMA 一次性单向迁移至多台 Intel Xeon AMX 服务器组成的独立 TP 组，对注意力头、线性投影、稠密 MLP 与 MoE 专家实施跨节点 TP 切分（每层仅 2 次 AllReduce，迁移时各节点仅接收本地对应的 KV 头）。系统离线在给定 $P$ 台 CPU 服务器上搜索最优 TP/DP 划分（8 节点测试中，TP=8 通信占比达 32.8%–44.9%，而 **TP=4, DP=2** 兼顾并发与通信，取得全长范围最高聚合吞吐），并利用基于单边 RDMA Write 与 AVX 向量化规约的 **ACAR** 原语将 AllReduce 延迟降低 1.1–2.3×。

### 2. 流水线并行（PP）：无状态分发、非对称切分与重叠感知划分

- **动态 PP 显存压缩与收缩（[[HybridFaaS-ATC26]]）**：利用 PP 将单卡显存从 $O(N)$ 压至 $O(N/M)$ 的特性，HybridFaaS 在高负载下优先通过延长 PP 阶段实现无换出吞吐扩容（高负载扩容事件中 88% 采用 PP，19% 采用 DP，2% 采用 TP），按 GPU 剩余吞吐降序排列候选设备以保证阶段均衡，并用 Batch Generator 编排共置执行序抑制气泡；负载回落时执行流水线收缩与副本合并以整卡释放空闲设备。
- **无状态工作池与非对称轮询流水线（[[RoundPipe-ATC26]]）**：基于 CPU Offloading 下主权重与阶段边界激活原本驻留主机 DRAM 的事实，RoundPipe 提出**无状态执行工作池**范式，彻底打破阶段与物理 GPU 的权重绑定以及阶段数 $S = vN$ 的整数倍限制。系统通过（1）**轮询分发**跨轮连续推进微批次槽位；（2）$O(L^3)$ **非对称阶段切分**（前后向独立划分并在公共末尾阶段 $B_1$ 融合前反向以省去一次重计算）；（3）**逐层模型一致性协议 + Staleness-1 异步更新**消除迭代间预热/排空气泡，配合 4 条独立传输流的 LPT PCIe 调度隐藏参数传输，将模拟气泡率降至 **4.5% 以下**。
- **阶段分离下的逐 Stage 局部切换（[[PrefixFlow-ATC26]]）**：在包含共享前缀（Phase A/C）与独立后缀（Phase B）的 RL 训练中，全局阶段栅栏会造成显著的流水线排空与填充气泡。PrefixFlow 改为**逐 stage 局部切换**：各 PP stage 按常规 send/recv 完成本地前缀前向后，立即在本地转入内部 1F1B 后缀微批次调度，待全部后缀反向累积完成后再按逆序 stage 执行延迟前缀反向，在 $PP=8/16$ 上实测消除约 8.2–9.2 s 固定气泡。
- **重叠感知划分与动态填洞（[[Tessera-OSDI26]]）**：在固定 interleaved 1F1B 模板内，先为每个 overlap pair 合成 task DAG 并在参考卡组**实测** post-overlap 代价，再以「所有被选边的最大 post-overlap 代价」为 MILP 目标做划分（安全剪枝缩小 3–5×）；运行时用 MoE 路由元数据预测空洞并填入 movable task。生产 4,096–12,288 GPU 上 MFU 提升 **20%–33%**、万亿 Qwen3-XL 达 **39.0%**，稳态 PP 气泡约 **3%**；Qwen3-Next-L 隐藏 **73%** 的 EP 通信（总暴露 8.3%），5,120 卡的 -M 只隐藏 26%——收益随算通比缩放。
- **层级异构 SPMD 注解（[[Hetu-v2-OSDI26]]）**：DG Union/DS Union + HDim/HSize 让单个张量表达「GPU 0,3 之间 TP、1 与 5,6 之间 PP、2,4 之间 CP、组间 DP」的非对称布局，通信解析优先用集合通信、必要时退回 batched send-receive。32B、16×H800+16×H20 上 7.10 s/步（Megatron 14.46 s、HexiScale 8.92 s）；故障后 31 张 H20 在线重配置仅 **10.39–14.76 s**，checkpoint-restart 则需 69.63–95.37 s。
- **并行拓扑的成员可变性（[[TrainMover-OSDI26]]、[[Weave-OSDI26]]、[[RobustRL-OSDI26]]）**：TrainMover 利用 rank 对称性（PP 最多 3 种角色）预热 standby，并把 CCL 建立拆成 CPU 侧 prepare 与 RDMA QP 级 switchover，使 CCL 从 51 s 降到 **7 s**、整机迁移 16 s；Weave 用「跨集群 scatter 恰一份 + 集群内 broadcast」把 H800→H20 同步提速 **7.87–8.33×**；RobustRL 用 UCX 点对点取代 NCCL 以支持单角色重连。

### 3. 专家并行（EP）：路由协同、容错均衡与可移植通信

- **集群级解码路由与单解码器 EP 排布协同设计（[[ELDR-ATC26]]）**：ELDR 首先通过 Prefill 阶段的块粒度激活计数、IDF 去噪与 Hungarian 均衡 $K$-means 聚类（配合 $\tau=0.1$ 局部性带）将同领域/同语种请求聚拢至特定 Decode Worker，在单卡部署下使平均每步激活专家数减少 22.0%。当扩展至跨节点大参数 MoE 的多卡 EP 部署时，ELDR 借鉴 [[METRO]] 按激活专家数均衡负载的思路，离线估算每个聚类质心在 Decode 阶段的期望专家激活频次，为每个 `(decoder, layer)` 贪心将高活专家放置在负载最轻的 EP rank 上，使每个 Decode Worker 拥有与其接入流量特征相匹配的专属 EP 专家排布，从而将收益扩展至 40 张 MI300X 跨 5 节点运行的 Qwen3-235B-A22B（`TP=4/EP=4`）。
- **EP 架构下的选择性检查点与跨 Rank 恢复短板（[[MoECatch-ATC26]]）**：针对 MoE 检查点 I/O 瓶颈，MoECatch 在各 EP rank 本地零通信累积专家路由 token 计数 $D^c$ 与连续跳过计数 $D^p$，通过 AGES 算法按预算 $\beta$ 选择性持久化高价值及超期专家，并在故障后通过 VCU 冻结主干、路由器和已对齐专家，仅重放缺失区间追赶陈旧专家（归一化 $L_2$ 偏差 $\le 0.001\%$，恢复浪费时间降 14.19%–22.86%）。作者同时揭示了 EP 与选择性检查点间的关键耦合瓶颈：按层选优可能将大量陈旧专家集中到少数 EP rank 上，在 VCU 阶段迫使该 rank 承载更多优化器状态与梯度计算，从而成为限制全集群 `MaxReplayBatch` 放大与前向同步的木桶短板，因此跨 EP rank 的持久化预算均衡是大规模 EP 容错的核心演进方向。
- **非侵入式 EP 前缀缓存复用（[[PrefixFlow-ATC26]]）**：由于 PrefixFlow 将训练期复用界定在无参数的 SDPA 算子边界，各 EP rank 可直接捕获和复用本地分片的前缀 $K/V$ 并累加本地 $gK/gV$，无需改动任何 All-to-All 通信协议；前提是通过 Rollout Routing Replay 固定前缀的 top-$k$ 路由掩码并采用 dropless MoE 以维持梯度线性叠加性质。
- **CPU 代理的可移植 EP（[[UEP-OSDI26]]）**：GPU 只把 128-bit `TransferCmd` 写入无锁 FIFO，由每 GPU 最多 4 个绑核 CPU 线程代为 post GPUDirect RDMA，载荷仍在显存；用 immediate data 在接收侧软件模拟「部分完成栅栏 / 部分顺序」，摆脱 NVSHMEM 与硬件 atomic 依赖。适配成本从 O(m×n) 降到 O(m)（移植到 AMD GPU + AWS EFA 仅 **3 人月**）。EP=32 下 SGLang 输入吞吐 **74K tok/s**（NCCL 已无法运行），Qwen3-235B-A22B-FP8 为 62K vs 44K（约 **+40%**），训练 TFLOPS 超 RCCL **7–36%**；代价是 PCIe 小消息延迟略高于 DeepEP。
- **传输层控制面外移（[[UCCL-Tran-OSDI26]]）**：把 CC、丢包恢复与多路径从网卡搬到主机 CPU 用户态，数据仍走 GPUDirect；UC + `write_with_imm`、256 QP 多路径、32 KB 控制合并。CX_ETH 上 all-to-all 提升 **1.79/3.82/4.54×**、allreduce **2.32/1.60/1.24×**，DeepSeek-V2-Lite 训练 **+7.5%**；代价是大规模 MoE 只用 trace 仿真，32 KB 合并假设与 EP 的 7 KB token 冲突。
- **小 EP 的通信重构（[[Wang-Hybrid-MoE-Serving-OSDI26]]）**：标准 EP 的每链路流量为 $N A D / S$，小 $S$ 时传输压倒重叠。SmallEP 先 All-Gather 未排序 token、本地 gating 后只留本地专家、再对部分和做 All-to-All，使峰值每链路带宽在 $S \le A$ 时下降；代价是每 rank 冗余 gating（端到端 <5%）。

### 4. 上下文与片段并行（CP/SP）：非对称查询计算、阶段解耦与冷启动散列

- **非对称查询上下文并行 AQCP（[[Axon-ATC26]]）**：面向智能体“短新增提示词（约 3.7K）+ 长历史上下文（约 33.5K）”结构，Axon 打破 `RingAttention` 等全节点同步推进线性层与注意力层的对称 CP 范式，提出主从非对称模式：每个请求选定一台 **AxonMaster** 承担全部线性层与本地注意力计算，每层仅向持有分布式 KV 碎片的 **AxonLet**（通过 NVIDIA MPS 复用节点算力）广播轻量的 Query 张量；AxonLet 原位执行分片注意力并回传部分输出 $(O^i, LSE^i)$，由 Master 通过融合内核完成在线 Softmax 归并。在 LLaMA-7B BF16 下，通信量从全量 KV 聚合的 17.6 GB 降至约 1.8 GB（降幅约 9.8 倍），且两阶段 min-max 调度令 Master 本地计算尽量掩盖远端通信。
- **阶段分离的 CP 负载均衡与层间异步预取（[[PrefixFlow-ATC26]]）**：通过确立前向 $K/V$ 与反向 $gK/gV$ 的紧致边界，PrefixFlow 将混合前/后缀计算拆分为纯前缀阶段（Phase A/C）与纯后缀阶段（Phase B），使 Ulysses 或 RingAttention 的序列负载均衡能够分别独立作用于两类均质阶段；同时在计算第 $\ell$ 层后缀时于独立通信流异步 all-gather 预取第 $\ell+1$ 层前缀 $K/V$ 并异步归约 $gK/gV$，在 $CP=16$ 下将暴露通信时间从 43.77 s 降至 13.66 s（降幅 68.8%），all-gather 次数从 1024 次降至 32 次。
- **跨实例 Scatter–Combine 片段并行（[[HYPIC-ATC26]]）**：针对混合注意力模型长冷启动请求在单实例串行 prefill 的瓶颈，HYPIC 利用 PIC 片段的自包含性与线性注意力段累积转移算子 $(T_C, S_{C|0})$ 的代数精确组合律，将未命中冷片段按**最长处理时间优先（LPT）**策略分发至多台空闲 Scatter Worker 并行 prefill，并在每段（$\ge 1024$ tokens）完成后立即通过 **NIXL** 单边 GPUDirect RDMA Write 回传 Combine Worker 进行状态组合与 8-token 接缝窗口修复。该实例间并行与实例内 TP/SP 正交，在 8 实例下将冷启动 TTFT 从 2.83 s 降至 0.49 s（**5.7×** 加速），LPT 相比 RR 将非均匀片段 TTFT 从 1.26 s 降至 0.84 s。
- **小规模 CP 的通信代价（[[Wang-Hybrid-MoE-Serving-OSDI26]]）**：标准 CP2+EP2 相对单 GPU 只降层延迟 21%，且 dispatch+combine 占层时间 **31%**——1–2 张消费级 GPU 间没有 P2P、只能走 PCIe。CP/EP 的收益高度依赖 NVLink 域与规模。

---

## 横向对比与权衡矩阵

| 论文 | 主要并行维度 | 适用场景 / 硬件域 | 打破的传统假设 | 核心调度与通信机制 | 关键量化收益与核心代价 |
|---|---|---|---|---|---|
| [[HybridFaaS-ATC26]] | TP + PP + DP | Serverless 多模型推理（GPU 集群） | 打破纯 DP 副本扩缩容与静态 PP 划分 | 最小 TP $t^*$ 锁定 + $O(G^2)$ DP 选路 + CUDA IPC/P2P 重配置 | 吞吐高出基线 **74%–97%**，换出降至 **3.5%**；代价：锁死 $t^*$ 舍弃高 TP 联合最优、需 CPU 常驻权重 |
| [[ATP-ATC26]] | 异构固定 TP + PD 分离 | 长度偏斜与时变 LLM 在线服务（GPU） | 打破运行时 TP 重配置与同构 TP 池 | 异构固定 TP 池 + LogSumExp 前沿/SLO 风险选路 + 前瞻性排空 | Goodput 达 Static-Opt **1.82×**、LoongServe **2.27×**；代价：忽略前缀缓存、D→P 中位排空 **15.62 s** |
| [[Chorus-ATC26]] | 跨节点 TP + DP | 长度偏斜解码（GPU + AMX CPU 集群） | 打破纯 GPU 驻留长 KV 与步内算子级 CPU 卸载 | 整请求单向 RDMA 迁移 + 离线 TP/DP 寻优 + ACAR 流水化 AllReduce | 峰值 Goodput 达 `SGLang` **1.07–1.26×**、`KTransformers` **4.3×**；代价：TP=8 通信高需折中 TP=4/DP=2、CPU 降精度 |
| [[RoundPipe-ATC26]] | 无状态 PP | 多消费级 GPU 大模型微调（PCIe） | 打破 PP 权重绑定与阶段数为卡数整数倍限制 | 无状态工作池轮询 + $O(L^3)$ 非对称切分 + Staleness-1 逐层一致性 + LPT 多流 | 模拟气泡 **<4.5%**，4090 吞吐超基线 **1.48–2.16×**；代价：全激活重计算增约 1/3 FLOPs、需 **20×** 主机 DRAM |
| [[ELDR-ATC26]] | EP 排布协同 + 解码路由 | PD 分离式 MoE 在线服务（GPU 集群） | 打破 Decode 无状态均匀路由与全集群同构 EP 放置 | Prefill 专家签名 + 均衡聚类/局部性带 + 每解码器定制 EP rank 放置 | 单卡 P50 TPOT 降 **5.4%–14.5%**，40 卡 235B（TP4/EP4）降 **2.7%–4.3%**；代价：EP 排布离线固定、All-to-All 稀释单卡收益 |
| [[MoECatch-ATC26]] | EP 选择性持久化与恢复 | MoE 大模型容错训练（NPU/GPU 集群） | 打破全专家同频持久化与单全局版本检查点语义 | 本地零通信 AGES 预算选优 + 冻结重放 VCU + 异步优化器预取 | 检查点频率最高 **2.50×**，恢复浪费时间降 **14.19%–22.86%**；代价：未做跨 EP rank 均衡时冷专家聚集会限制 `MaxReplayBatch` |
| [[Axon-ATC26]] | 非对称 CP（AQCP） | 多轮智能体长上下文服务（分布式 GPU） | 打破全节点对称 CP 与“数据向计算移动” | Master 集中线性层 + 仅广播 Query 原位算 Attention + min-max 分片 | 通信量降约 **9.8 倍**，TTFT 容量拐点推高 **1.67–2.25×**；代价：需短提示词与本地注意力掩盖、双解码共置极端 ITL 退化 **43.0%** |
| [[PrefixFlow-ATC26]] | CP + PP + TP/EP/DP | LLM RL 后训练（共享前缀 rollout 组） | 打破前缀-后缀耦合进单图与全局阶段栅栏 | 阶段分离解耦 CP 均衡 + 层间异步预取 $K/V$ + 逐 stage 局部 PP 切换 | actor 更新加速 **6.1×**、CP 暴露通信降 **68.8%**；代价：Phase A/C 留于 eager 模式、依赖前缀主导与 dropless MoE |
| [[HYPIC-ATC26]] | 跨实例片段并行（SP） | 混合注意力模型冷启动推理（分布式 GPU） | 打破冷长请求在单实例按顺序串行 prefill | PIC 自包含片段 Scatter–Combine + LPT 均衡 + NIXL 异步 RDMA | 8 Worker 冷启动 TTFT 降 **5.7×**，集群压测 p50 TTFT 从 58.41 s 降至 **0.84 s**；代价：依赖显式边界与 $w=8$ 接缝假设 |
| [[Tessera-OSDI26]] | PP + EP | 万亿参数异构 MoE 训练 | 打破「按串行代价均衡划分」与固定重叠模板 | 实测 post-overlap + MILP 划分 + DBO 填洞 | MFU **+20–33%**；代价：收益随算通比衰减 |
| [[Hetu-v2-OSDI26]] | DP/TP/PP/CP 层级注解 | 异构/不稳定设备、混合长度训练 | 打破「SPMD 必须对称切分」 | DG/DS Union + HDim/HSize + 图切换 | 异构 32B **2.0–2.3×**、重配置 **10.39–14.76 s**；代价：仅 48 卡、同构慢约 3% |
| [[UEP-OSDI26]] | EP（token 级 all-to-all） | 跨厂商 GPU/NIC 的 MoE 训练与服务 | 打破「EP 必须 GPU 直控网卡」 | 128-bit 命令 + CPU 代理 post RDMA | 较 PPLX dispatch **2.3×**、较 NCCL **+40%**；代价：PCIe 小消息延迟、CPU 核 |
| [[Syncopate-OSDI26]] | TP/SP/HP 算子内重叠 | 单节点 8×H100 NVLink | 打破「kernel 粒度重叠」 | chunk 抽象 + tile swizzling + 五后端调优 | 平均 **1.3×**、最高 **4.7×**；代价：仅单节点、无 MoE |

---

## 演进趋势、共识与张力

### 核心共识（Agreements）

1. **非对称化与阶段解耦取代均质锁步**：无论计算流（[[Axon-ATC26]] 的 Master/Let 角色分离、[[RoundPipe-ATC26]] 的前后向非对称阶段切分、[[PrefixFlow-ATC26]] 的前缀/后缀三阶段解耦）还是资源池排布（[[ATP-ATC26]] 的异构固定 TP 池、[[Chorus-ATC26]] 的 GPU/AMX 异构分工、[[ELDR-ATC26]] 的每解码器专属 EP 放置），系统设计一致通过打破“各卡同构、各阶段等分”消除木桶效应与冗余计算。
2. **结构化降维替代暴力组合搜索**：多维并行联合优化往往呈指数级规模（[[ATP-ATC26]] 中联合放置空间达 $10^{216}$，[[HybridFaaS-ATC26]] 面临 $O(2^G)$）。上述系统普遍利用时间尺度分离或两阶段解耦，将 NP-hard 决策化简为微秒级启发式（[[ATP-ATC26]] 的前沿/风险评分、[[Axon-ATC26]] 的 min-max 拉平、[[HYPIC-ATC26]] 与 [[RoundPipe-ATC26]] 的 LPT 贪心）或低阶多项式动态规划（[[HybridFaaS-ATC26]] 的 $O(G^2)$、[[RoundPipe-ATC26]] 的 $O(L^3)$）。
3. **通信原语与执行流的细粒度重叠**：跨设备并行引入的通信壁垒普遍依赖单边异步原语与层级流水线化解，包括单边 RDMA Write 流水化规约与回传（[[Chorus-ATC26]] ACAR、[[HYPIC-ATC26]] NIXL）、层间独立流异步预取与归约（[[PrefixFlow-ATC26]]）、多流 LPT 填隙隐藏 PCIe 传输（[[RoundPipe-ATC26]]）以及本地计算掩盖远端通信（[[Axon-ATC26]]）。
4. **并行拓扑与通信组成员从「静态」变为「可声明、可重建、可迁移」**：[[Hetu-v2-OSDI26]] 在注解层表达非对称，[[TrainMover-OSDI26]] 在 RDMA QP 层做 delta 重连，[[RobustRL-OSDI26]] 用 UCX 绕开 NCCL 的静态成员，[[DynaRL-OSDI26]] 在运行时迁 worker——「并行度」正从编译期常量变成运行时变量。
5. **算通重叠形成流水级 / 算子内 / 全模型三层谱系**：[[Tessera-OSDI26]] 在 inter-microbatch 层、[[Syncopate-OSDI26]] 在 kernel 内部、[[MPK-OSDI26]] 直接消灭 kernel 边界；三者的共同敌人都是 kernel/阶段边界处的全局同步。

### 路线分化与内部张力（Trade-offs & Tensions）

- **静态异构路由 vs. 动态重配置 vs. 无状态逐步分发**：[[ATP-ATC26]] 认为运行时重建 TP 通信组代价过高，应把弹性完全留在调度层；[[HybridFaaS-ATC26]] 在 Serverless 分钟/秒级多模型切换中保留 CUDA IPC/P2P 重配置；[[RoundPipe-ATC26]] 则在 CPU 卸载微调中彻底剥离设备上的持久化阶段状态。三者分别对应**极低切换延迟敏感的准稳态在线服务**、**多模型显存受限弹性扩缩**与**计算受限型离线微调**的不同最优解区间。
- **跨节点数据流向的三重抉择**：在长上下文与异构协同中，[[Axon-ATC26]] 选择“计算向数据移动”（仅广播轻量 Query 至 KV 所在实例）、[[HYPIC-ATC26]] 选择“独立计算后回传紧致转移状态”（仅聚合 $(T_C, S_{C|0})$ 与接缝 KV）、而 [[Chorus-ATC26]] 选择“整请求状态单向迁移至更廉价内存/算力层”。最优路线取决于新增计算量与历史状态体积之比，以及异构节点间的带宽/显存价格比。
- **局部最优与全局协同间的挤压**：[[MoECatch-ATC26]] 与 [[ELDR-ATC26]] 从正反两面印证了高层调度/选择与底层 EP 拓扑协同的必要性——若忽略 EP rank 维度的空间分布，检查点节省的持久化带宽会在恢复期转化为单 rank 显存短板；而反过来，跨卡 `TP=4/EP=4` 的 All-to-All 通信也会稀释单卡局部性路由的端到端延迟收益（从 TP=1 的 5.4%–14.5% 收敛至 2.7%–4.3%）。类似地，[[ATP-ATC26]] 与 [[HybridFaaS-ATC26]] 为换取极低在线求解延迟，分别放弃了前缀缓存亲和性建模与高 TP 联合搜索空间。
- **表达层 vs 调度层（OSDI 2026）**：[[Hetu-v2-OSDI26]] 把异构性下推到 SPMD 注解、让调度器变薄，[[Tessera-OSDI26]] 则在固定模板内让调度器接管划分与重叠。前者同构场景慢约 **3%**、最大只验证 48 卡；后者收益随算通比衰减，且依赖专用卡组剖析（理论代价平均低估实测约 5%、尾部 15%）。
- **可移植 vs 性能（OSDI 2026）**：[[UEP-OSDI26]] 用 CPU 代理换来 O(m) 适配，但 PCIe 小消息延迟略高于 DeepEP；[[UCCL-Tran-OSDI26]] 用软件控制面换来多路径与可演化，却在 MoE 的 **7 KB** 小消息上只用 trace 仿真。两者都要额外 CPU 核，在推理节点上与业务线程争抢。

---

## 开放挑战

1. **多维并行、缓存局部性与分层互联拓扑的统一建模**：[[ATP-ATC26]] 尚未将前缀缓存命中率纳入异构 TP 放置估计器；[[HybridFaaS-ATC26]] 的 DP 排序未显式编码机内 NVLink 与跨节点网络带宽差；[[Axon-ATC26]] 的负载估计尚未刻画 MPS 共置下 HBM 带宽的非线性争抢。如何在一个轻量在线调度器内协同权衡并行度、KV/PIC 局部性与分层网络拓扑仍是开放难题。
2. **稀疏 MoE 架构对精细并行与动态状态的敏感性**：多篇论文暴露了 MoE 与新型并行协同的脆弱边界——[[PrefixFlow-ATC26]] 依赖无 token 丢弃与 Rollout Routing Replay 锁死前缀路由以保证数学等价；[[HYPIC-ATC26]] 发现在 Ring 模型中微小的浮点状态漂移即可诱发专家翻转（expert flips），导致任务分下降 3.29–3.44 分；[[Chorus-ATC26]] 中 MoE 的离散访存大幅压低了 CPU TP 的安全批上限；而 [[MoECatch-ATC26]] 则指出跨 EP rank 恢复预算不均会制约重放批大小放大。
3. **动态并行与全图编译（`torch.compile` / CUDA Graph）的冲突**：[[PrefixFlow-ATC26]] 因 autograd 钩子将 Phase A/C 留在 eager 模式而损失部分编译优化红利；[[Axon-ATC26]] 的动态请求分组与 [[ATP-ATC26]] 的异构路由切分均要求高度动态的张量形状与通信路径管理，如何在不破坏内核融合与静态图捕获的前提下实现细粒度并行调度亟待突破。
4. **超大规模集群下的跨层级扩展与动态重构验证**：[[RoundPipe-ATC26]] 的多节点 3D 混合扩展、[[MoECatch-ATC26]] 在跨多机 PP/TP/EP 组合下的异步恢复竞争、[[Axon-ATC26]] 在数百实例下的全集群恢复队列与组播开销、以及 [[ATP-ATC26]] 在小时级剧烈负载反转下的无中断池重组机制，目前大多仍处于中小规模实测或仿真阶段，尚需更大规模生产集群验证。
