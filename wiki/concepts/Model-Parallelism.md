---
type: concept
title: 模型并行
aliases: ["Tensor Parallelism", "Pipeline Parallelism", "Expert Parallelism", "Context Parallelism", "Data Parallelism", "ZeRO Sharding"]
tags: [model-parallelism, tensor-parallelism, pipeline-parallelism, expert-parallelism, context-parallelism, data-parallelism, llm-serving, distributed-training]
updated: 2026-11-30
---

# 模型并行 (Model-Parallelism)

**模型并行（Model Parallelism）**指将超出单计算设备算力、显存容量或内存带宽的神经网络参数、稀疏专家、激活状态或长上下文序列切分至多台设备协同执行的技术体系，涵盖**张量并行（TP）**、**流水线并行（PP）**、**专家并行（EP）**、**上下文/序列并行（CP/SP）**，以及在集群层面承载副本与分片状态的**数据并行（DP）**。

随着大模型向长上下文、多轮智能体（Agentic）、强化学习后训练（RL）、稀疏混合专家（MoE）、混合注意力（Hybrid Attention）以及异构/Serverless 平台演进，传统假设“静态均匀切分、同构硬件互联、阶段同步锁步”的 3D/4D 并行范式正发生系统性转向：模型并行不再只是离线固化的计算图划分，而是下沉并融合进**在线调度器、异构内存层级、前缀/片段缓存与容错恢复路径**之中。OSDI 2026 把这一转向推到**并行表达的注解层**（[[Hetu-v2-OSDI26]]）与**通信栈的控制面**（[[UEP-OSDI26]]、[[UCCL-Tran-OSDI26]]）；随后的一批新系统开始质疑更基础的三件事：**切分点该落在哪里**（[[BOOST-MLSys26]] 把 TP chunk 边界整体右移一个线性层）、**分片是否必须等大**（[[veScale-FSDP-MLSys26]] 的 RaggedShard）、**并行度能否随故障与负载连续变化**（[[RaidServe-MLSys26]]、[[FlexTrain-MLSys26]]）。更晚一批（NSDI 2026）把同一转向推到「逐轮重算」：专家副本按前一迭代热度重排而优化器状态不动（[[Symi-NSDI26]]）、TP 度在 RL 的每个 rollout 轮次重选（[[RollPacker-NSDI26]]）、PP 的调度余量被当成可调用的资源来吸收 straggler（[[PipeMorph-NSDI26]]）、跨集群训练把 AllReduce 换回参数服务器（[[Di-PS-NSDI26]]），以及多租户 PEFT 把「空间 batched + 时间 interleaved」做成任务级复用（[[MuxTune-NSDI26]]）。

---

## 问题空间：静态均质并行的六重结构性张力

在经典预训练与早期在线推理中，TP、PP、EP、CP 与 DP 通常通过离线网格搜索绑定到固定设备组。从推理服务、微调、RL 后训练、容错恢复与异构集群等不同维度看，静态均质并行的失效根源可归为六类结构性张力：

1. **请求长度偏态与阶段需求的动态分化**：真实交互与智能体负载兼具大量短请求与少量超长请求，且 Prefill 与 Decoding 对 TP 的偏好截然相反。[[ATP-ATC26]] 剖析显示，在 A40 上运行 Llama-3.1-8B 时，512 tokens 短 Prefill 下 TP4 效率跌至 45.0%（TP2 为 75.3%），而 64K 长 Prefill 必须依赖 TP4 将耗时从 TP1 的 22.1 s 压至 6.6 s（效率回升至 83.8%）；长上下文 Decoding 则因大 TP 降低单卡 KV 显存压力、聚合带宽并放大可行批大小，使单卡效率在 64K 时反超 TP1（TP2 达 148.8%、TP4 达 163.9%）。同时，即使按 95 分位静态切分 P/D 比例，时变轨迹中仍有 20.7% 的时间出现单阶段预算溢出。这一结论在阶段内部同样成立：[[LLM-Deployment-Configurations-MLSys26]] 扫描百万级配置后确认 70B 模型的最优 Prefill 是「用满 TTFT 余量」的 PP4-TP2，而非延迟最低的 TP4PP2（后者 QPS 低 20%），Decode 侧则要 TP8 配 batch 128，两者最优点不同；405B 稠密模型 TP8→TP16 反而把集群 QPS 从 210 砍到 84。连 chunk 与 micro-batch 数也不能静态定档——[[BEAM-MLSys26]] 证明它们必须与 GPU 频率联合求解，才能在不损 SLO 的前提下把能耗降到 Vanilla vLLM 的 49%。
2. **显存容量膨胀与低速/异构互联瓶颈**：在 GPU Serverless 多模型并发下，纯 DP 副本占用 $O(NM)$ 显存，引发频繁模型换入换出（分别占 INFless 与 Torpor 总执行时间的 32% 与 21%，[[HybridFaaS-ATC26]]）；在消费级 GPU（如 24 GB RTX 4090）微调中，PCIe 带宽不足 NVLink 的 20%，使 ZeRO-Offload 类 DP 集合通信耗时高达 70%，而传统 PP 的物理权重绑定与整数倍阶段限制（$S = vN$）造成 30% 的流水线气泡（[[RoundPipe-ATC26]]）；在长尾解码下，长请求持久钉住 HBM 引发显存饥饿，而步内算子级 CPU 卸载的同步停顿可达 GPU 专家计算时间的 196.3%–215.9%（[[Chorus-ATC26]]）。MLSys 2026 又从两侧补了证据：低秩瓶颈模型在标准 TP 下从 3B 起反而比全秩 TP 慢约 25%，因为省下的 FLOPs 被额外集合通信与低算术强度吃掉（[[BOOST-MLSys26]]）；而**均匀分片**本身也会造墙——FSDP2 式每参数等大分片在 256 卡上训练 GPT-OSS 直接 OOM，128 个专家摊到 256 卡使 padding 把 AllGather buffer 实际翻倍（[[veScale-FSDP-MLSys26]] §6.1）。
3. **MoE 稀疏激活偏斜对 EP 推理与容错的双向冲击**：在 MoE 服务中，Decode 受限于 HBM 带宽，单步耗时取决于 batch 内激活的去重专家并集大小（在 MI300X 上固定 batch size 为 64 时，激活专家数从 16 增至 128 会使单层延迟暴增 4.7×，[[ELDR-ATC26]]），且高维 EP 排布若脱离集群路由特征将难以充分复用专家权重；在 MoE 训练中，专家参数与优化器状态占检查点体积的 90% 以上，token 路由偏斜在 EP 架构下直接映射为跨 rank 的专家更新不均与恢复期负载短板（[[MoECatch-ATC26]]）。MLSys 2026 把「税」拆得更细：同算力下 MoE 服务比稠密模型差 2–3×，其中 Prefill 的 straggler 税让 EP 比均匀分布慢 40–80%、Decode 期几乎消失，padding 税在 TP+FusedMoE 下则随 batch 升至 15–25%（[[MoE-Serving-Tax-MLSys26]]）；反向的失效同样真实——统一复制（每层每卡一份）在低倾斜负载上白做，在 KV 紧张时甚至把吞吐压到「不复制」之下（Kimi-K2 上 KV 被压 75%，[[CRAFT-MLSys26]]）。
4. **分布式上下文状态的碎片化与通信错配**：在多轮智能体 ReAct 会话中，65% 的会话跨越超过 5 个实例，33.5K 历史上下文的 [[KV-Cache]] 散落于全集群；传统序列并行（如 `LoongServe`）跨轮重算，而分布式存储方案（如 `Mooncake`、`LMCache`）将约 17.6 GB KV 全部拉回单实例执行，受限于单机计算与通信瓶颈（[[Axon-ATC26]]）。同样，混合注意力模型在 100K 冷启动请求下即使启用 TP-8 仍需 17.74 s（[[HYPIC-ATC26]]）。长上下文训练还有两个新来源：document packing 让每个 chunk 的注意力算力不再相等，两个 micro-batch 要对齐必须让长度和与长度平方和同时相等（[[DistCA-MLSys26]]）；按长度空间切分则只给 O(L) 的卡承担 O(L²) 的计算，实测失衡最高到 70%（[[FCP-MLSys26]]）。
5. **训练侧共享前缀计算图的并行不对称性**：在 GRPO 等 RL 后训练中，共享前缀 $P$ 与 $N$ 条采样后缀 $S^{(i)}$ 构成高度不对称的计算图。将前缀复用耦合进单次计算图或融合算子时，混合前缀（仅提供 KV）与后缀（全量计算）会导致 CP 负载均衡失效，而同组打包会阻塞 PP 1F1B 流水线填充（[[PrefixFlow-ATC26]]）。稀疏化并不消除失衡，只是把它搬到更细的粒度：动态稀疏注意力训练在 worker 与 step 两个层级同时不均（[[MTraining-MLSys26]]），序列推荐训练的长尾则让 straggler 达到 4–9×（[[FreeScale-MLSys26]]）。
6. **异构性从「运行时调度」渗入「并行表达」与「通信栈」**：ATC 2026 假定并行网格一旦确定、设备同构且通信组成员静态，只把弹性留在调度层。OSDI 2026 打破三层假设：(a) **表达层**——Llama 3 在 54 天训练中出现 419 次中断，MLaaS 普遍混用多代 GPU；16×H800+32×H20 混布时 Megatron 从同构 9.54 s/步退化到 10.45–14.46 s，而层级异构注解保持 6.05–7.10 s（[[Hetu-v2-OSDI26]] §9）。(b) **模型层**——Qwen3-Next 每 4 层按 3:1 交错 GDN 与 full attention 并叠加 TopK=10/512 的 MoE，使 2-stage 划分产生 8 种 overlap pair，固定模板的重叠收益差达 3×（[[Tessera-OSDI26]] §2.3）。(c) **通信栈**——EP 通信可占前向 43.6%、训练 32%、服务 47%，而 IBGDA 需 m 种 GPU × n 种 NIC 的 O(m×n) 适配（[[UEP-OSDI26]] §2）。MLSys 2026 把「异构」与「劣化」分成两类量化：同峰值 FLOPS 的异构集群用非对称 DP/PP/TP 可把 MFU 差距压到 0.3%（最小）/3.5%（平均，[[HexiScale-MLSys26]]）；而**静默降速的灰节点**即使 NCCL 功能测试全绿也会把步时方差推到 20%，要靠在线监控加离线扫描才降到 1%（[[Guard-MLSys26]]，平均步时 17 s→10 s）。NSDI 2026 把通信栈这一侧又推一步：不再靠注解或运行时调度，而是**为给定拓扑直接合成调度**——[[HeteCCL-NSDI26]] 用 chunking 把时间异构投影成并行度、再用反例剪枝，[[ForestColl-NSDI26]] 用瓶颈裁定出吞吐最优的树数；两者都假定并行网格与拓扑先固定，因此与 [[Hetu-v2-OSDI26]] 的注解层正交而非替代。

---

## 核心机制与分类谱系

围绕上述张力，最新系统沿五大核心并行维度展开了机制重构：

### 1. 张量并行（TP）：最小化兜底、异构固定池、跨 CPU 节点扩展与切分点重排

- **两阶段解耦与最小 TP 兜底（[[HybridFaaS-ATC26]]）**：针对 $\text{TP} \times \text{PP} \times \text{DP}$ 组合空间的指数搜索（$O(2^G)$），HybridFaaS 提出仅在单卡无法满足模型延迟 SLO 时启用 TP，并在 Phase 1 直接锁定满足 SLO 的最小 TP 度 $t^*$，将 $t^*$ 张 GPU 封装为一个逻辑放置单元，从而彻底消除 TP 搜索维度，使 Phase 2 能够通过 $O(G^2)$ 动态规划实时求解 PP/DP 扩容方案。
- **固定 TP 异构实例池 + 调度层自适应（[[ATP-ATC26]]）**：ATP 摒弃了 `Amoeba` 等系统在运行期动态重配置 TP 所需的通信组重建与状态重排代价，而在同构 GPU 上维持固定 TP 度的异构实例池（如 16 卡 A40 上的 `P[4,2,2,1,1], D[4,1,1]`）。快路径调度器用统一的 `LogSumExp 池前沿 + 单侧二次 SLO 风险` 排序规则，以 94–310 µs 决策耗时自动将短 Prefill 路由至小 TP、长 Prefill/Decoding 路由至大 TP；慢路径则基于前瞻性长上下文风险信号动态排空并重平衡 PD 角色。
- **跨 AMX CPU 节点的张量并行与拓扑寻优（[[Chorus-ATC26]]）**：为避免步内 CPU–GPU 同步阻塞，Chorus 将长尾 Decode 请求通过 `Mooncake` over RDMA 一次性单向迁移至多台 Intel Xeon AMX 服务器组成的独立 TP 组，对注意力头、线性投影、稠密 MLP 与 MoE 专家实施跨节点 TP 切分（每层仅 2 次 AllReduce，迁移时各节点仅接收本地对应的 KV 头）。系统离线在给定 $P$ 台 CPU 服务器上搜索最优 TP/DP 划分（8 节点测试中，TP=8 通信占比达 32.8%–44.9%，而 **TP=4, DP=2** 兼顾并发与通信，取得全长范围最高聚合吞吐），并利用基于单边 RDMA Write 与 AVX 向量化规约的 **ACAR** 原语将 AllReduce 延迟降低 1.1–2.3×。
- **把切分点当作自由变量（[[BOOST-MLSys26]]）**：低秩瓶颈架构（down-projection 秩 r 远小于 d）在标准 TP 下通信载荷是 `[b,s,d]` 而计算只按 `[b,s,r]` 发生，冗余搬运使 3B 以上反而慢于全秩 TP。BOOST 把 chunk 边界整体右移一个线性层：从 column-parallel 的 up-projection 开始、到 row-parallel 的 down-projection 结束，载荷随之降到 `[b,s,r]`，通信体积甚至低于全秩基线（通信时间比 vanilla 低秩 TP 快 5.3×）。代价是 RMSNorm 落进 chunk 中间、变成「分片不安全」算子，解法是 online-softmax 式的先局部归一化、把 `rms_local` 融进同一次 all-reduce、最后按 `rms_local / rms_global` 校正（与标准 RMSNorm 数学等价），端到端 1.46–1.91×。
- **分片粒度不再等大（[[veScale-FSDP-MLSys26]]）**：块量化参数与非逐元素优化器（8-bit Adam、Muon）要求分片边界对齐到块，而 FSDP 的「每参数等大分片」只能用 padding 硬凑。veScale-FSDP 用 RaggedShard 把分片粒度本身变成一种 placement，再按分组通信规划布局并用零拷贝 DBuffer 批量显存：MoE 模型上比所有基线高 11–66%、峰值显存降 16–30%，padding 开销在行粒度 1× 与 16× 下低于 3%。
- **故障驱动的非均匀 TP（[[RaidServe-MLSys26]]）**：TP 推理里单卡故障会打断全局集合通信并引发 KV 重算。RaidServe 让 TP 度随可用卡数连续变化（70B 最少 3 卡、Mixtral-8x22B 最少 5 卡），配循环 KV 放置、混合注意力与负载感知路由加主动备份：离线吞吐达 fault-scaled 上界的 95% 与 92%（相对标准 TP 分别为 1.28× 与 1.71×），P90 最大 TBT 从 10 s 以上降到 1 s 以下。归因很干净——Prefill 计算受限，compute balancing 独得 25%；Decode 访存受限，memory balancing 独得 34%。
- **通信只占 2–8 个 SM 的 TP（[[TokenWeave-MLSys26]]）**：NVSHARP/Multimem 让交换机承担归约后，6–8% 的 SM 就能打满通信带宽；把 AllReduce 与 RMSNorm 熔成一个核、再做 wave-aware 两路 token 切分，单迭代延迟 1.28×、端到端 1.19×。关键约束是切分不得增加 wave 数——300 个 CTA 在 132 SM 上均分成两半会从 3 个 wave 变 4 个，这也是小 batch 下只开融合核、不做重叠的原因。
- **两阶段各配一套并行映射（[[Pragmatic-PD-Disaggregation-MLSys26]]）**：既然 Prefill 与 Decode 的最优映射不同，就把映射选择本身作为设计维度——分离式运行时在 70B 上吞吐比连续批处理高 1.5–1.8×、405B 高 1.8–2.2×，模型越大收益越明显（可选切分更多）。更关键的是两条边界：更大 NVLink 域一致地改善分离式表现（Decode 侧可选更宽的 EP/TP），而 KV 迁移本身不是带宽瓶颈、拓扑与延迟才是；SLA 感知的动态速率匹配相对最佳静态部署仍有 2× goodput。
- **按训练轮次重选 TP 度（[[RollPacker-NSDI26]]）**：RL rollout 的短轮次因投机超发带来更高并发与更多 KV 抢占（Qwen3-8B / 32k / batch 128 下短轮次抢占是长轮次的 **1.79×**），而加大 TP 能把权重摊开、腾出 KV 空间（抢占降 **21.1%**）——代价是通信开销在受长尾限制的长轮次上反而拖后腿，因此固定 TP 必然次优。策略是离线 profile（≤4 s/配置）+ 在线启发式：抢占计数突增 >1.05× 就翻倍、连续四步零抢占就减半，且 TP 组被约束在单机内以限制跨节点通信。序列从 8k 涨到 32k 时 planner 分步把 TP 提到 2、4，相对固定 TP=1 平均 **1.9×**。它把 [[ATP-ATC26]] 的「异构固定 TP 池路由」推成「同一模型在训练期内自调 TP」，代价是阈值常数没有敏感性分析、且依赖 vLLM 的 `preemption` 计数作信号。

### 2. 流水线并行（PP）：无状态分发、非对称切分与重叠感知划分

- **动态 PP 显存压缩与收缩（[[HybridFaaS-ATC26]]）**：利用 PP 将单卡显存从 $O(N)$ 压至 $O(N/M)$ 的特性，HybridFaaS 在高负载下优先通过延长 PP 阶段实现无换出吞吐扩容（高负载扩容事件中 88% 采用 PP，19% 采用 DP，2% 采用 TP），按 GPU 剩余吞吐降序排列候选设备以保证阶段均衡，并用 Batch Generator 编排共置执行序抑制气泡；负载回落时执行流水线收缩与副本合并以整卡释放空闲设备。
- **无状态工作池与非对称轮询流水线（[[RoundPipe-ATC26]]）**：基于 CPU Offloading 下主权重与阶段边界激活原本驻留主机 DRAM 的事实，RoundPipe 提出**无状态执行工作池**范式，彻底打破阶段与物理 GPU 的权重绑定以及阶段数 $S = vN$ 的整数倍限制。系统通过（1）**轮询分发**跨轮连续推进微批次槽位；（2）$O(L^3)$ **非对称阶段切分**（前后向独立划分并在公共末尾阶段 $B_1$ 融合前反向以省去一次重计算）；（3）**逐层模型一致性协议 + Staleness-1 异步更新**消除迭代间预热/排空气泡，配合 4 条独立传输流的 LPT PCIe 调度隐藏参数传输，将模拟气泡率降至 **4.5% 以下**。
- **阶段分离下的逐 Stage 局部切换（[[PrefixFlow-ATC26]]）**：在包含共享前缀（Phase A/C）与独立后缀（Phase B）的 RL 训练中，全局阶段栅栏会造成显著的流水线排空与填充气泡。PrefixFlow 改为**逐 stage 局部切换**：各 PP stage 按常规 send/recv 完成本地前缀前向后，立即在本地转入内部 1F1B 后缀微批次调度，待全部后缀反向累积完成后再按逆序 stage 执行延迟前缀反向，在 $PP=8/16$ 上实测消除约 8.2–9.2 s 固定气泡。
- **重叠感知划分与动态填洞（[[Tessera-OSDI26]]）**：在固定 interleaved 1F1B 模板内，先为每个 overlap pair 合成 task DAG 并在参考卡组**实测** post-overlap 代价，再以「所有被选边的最大 post-overlap 代价」为 MILP 目标做划分（安全剪枝缩小 3–5×）；运行时用 MoE 路由元数据预测空洞并填入 movable task。生产 4,096–12,288 GPU 上 MFU 提升 **20%–33%**、万亿 Qwen3-XL 达 **39.0%**，稳态 PP 气泡约 **3%**；Qwen3-Next-L 隐藏 **73%** 的 EP 通信（总暴露 8.3%），5,120 卡的 -M 只隐藏 26%——收益随算通比缩放。
- **层级异构 SPMD 注解（[[Hetu-v2-OSDI26]]）**：DG Union/DS Union + HDim/HSize 让单个张量表达「GPU 0,3 之间 TP、1 与 5,6 之间 PP、2,4 之间 CP、组间 DP」的非对称布局，通信解析优先用集合通信、必要时退回 batched send-receive。32B、16×H800+16×H20 上 7.10 s/步（Megatron 14.46 s、HexiScale 8.92 s）；故障后 31 张 H20 在线重配置仅 **10.39–14.76 s**，checkpoint-restart 则需 69.63–95.37 s。
- **并行拓扑的成员可变性（[[TrainMover-OSDI26]]、[[Weave-OSDI26]]、[[RobustRL-OSDI26]]）**：TrainMover 利用 rank 对称性（PP 最多 3 种角色）预热 standby，并把 CCL 建立拆成 CPU 侧 prepare 与 RDMA QP 级 switchover，使 CCL 从 51 s 降到 **7 s**、整机迁移 16 s；Weave 用「跨集群 scatter 恰一份 + 集群内 broadcast」把 H800→H20 同步提速 **7.87–8.33×**；RobustRL 用 UCX 点对点取代 NCCL 以支持单角色重连。
- **弹性只动 PP 度（[[FlexTrain-MLSys26]]）**：共享集群里同时调 DP 会改变梯度归约顺序、破坏精度一致性，而只调 PP 度加 No-Op 插入（支持任意 PP 度与 MTP 结构）时 loss 曲线与不扩容逐位一致。在线优先调 PP 的扩容策略把 JCT 降到 1.55–1.73×；弹性作业占 20% 时归一化 JCT 0.578，非弹性作业队列时间仍为 0.997。
- **阶段交织与「PP+DP 胜过 PP+TP」（[[Zorse-MLSys26]]）**：异构集群上把 ZeRO DP 做成流水线（交织 ministage + 交错优化器更新），最大交错下显存降 40%、吞吐只降 20%。更有信息量的是反例：即使在节点内 NVLink 的理想场景，Llama 7B/13B 上 PP+TP 也打不过 PP+DP，因为 gather/reduce 的串行依赖让重叠不完全。
- **模型加载与旁路阶段也进入流水线**：无服务器推理把权重加载做成跨节点流水（PipeCast 组播 + k-way 传输序），k 从 1 到 4 让扩容爬坡从 0.6 s 压到 0.15 s、尾部 TTFT 降 5×（[[FaaScale-MLSys26]]）；端侧显存受限场景则用亚层切分加 CPU offload 的流水化拷贝-计算调度，TTFT 6.7×、TPS 30×，且 105 个配置里三套方案各被选中过（静态 72%、动态 18%、纯 GPU 10%，[[PipelinedSharding-MLSys26]]）。
- **把调度余量当成资源（[[PipeMorph-NSDI26]]）**：同一份 ZB 调度在级间注入 10 ms 延迟只涨到 400 ms、注入 20 ms 就跳到 440 ms，因为延迟一旦超过 slackness 阈值 $\Delta_i$，累积延迟就从 $\Theta(c_i)$ 放大为 $\Theta(Nc_i/(\Delta_i+1))$。于是重调度变成「为每条慢链路重新分配 warm-up 前向配额」，而配套的 CPU 侧 RDMA 代理把 PP 通信从 GPU 队列里摘出去——两个机制各自独立可加（气泡 57.4%→25.3%，相对 ZB **1.76×**；真实 trace 回放 1.11–1.36×）。它反过来限定了 Falcon 式「把慢链路从 DP 挪给 PP」只做了一半：挪完仍要收残局。
- **PEFT 让 backward 拆分失效（[[MuxTune-NSDI26]]）**：骨干冻结后不产生权重梯度，DualPipe、ZB-H2 赖以消气泡的 backward 拆分没有对象——实测硬套 DualPipe 反而比 1F1B 慢 **1.16×**。MuxTune 因此把 N 个任务打成 hTask 后只在 hTask **之间**时间交错、hTask **内**空间 batched，并用统一模板（PEFT 前后向耗时接近，无需每迭代实时调度）。它顺手给出一个饱和点证据：理想地把 8 个任务完全 batch 在一起，吞吐只提升 **1.12×**——空间复用本身有上限，剩下的得靠交错。

### 3. 专家并行（EP）：路由协同、容错均衡与可移植通信

- **集群级解码路由与单解码器 EP 排布协同设计（[[ELDR-ATC26]]）**：ELDR 首先通过 Prefill 阶段的块粒度激活计数、IDF 去噪与 Hungarian 均衡 $K$-means 聚类（配合 $\tau=0.1$ 局部性带）将同领域/同语种请求聚拢至特定 Decode Worker，在单卡部署下使平均每步激活专家数减少 22.0%。当扩展至跨节点大参数 MoE 的多卡 EP 部署时，ELDR 借鉴 METRO 按激活专家数均衡负载的思路，离线估算每个聚类质心在 Decode 阶段的期望专家激活频次，为每个 `(decoder, layer)` 贪心将高活专家放置在负载最轻的 EP rank 上，使每个 Decode Worker 拥有与其接入流量特征相匹配的专属 EP 专家排布，从而将收益扩展至 40 张 MI300X 跨 5 节点运行的 Qwen3-235B-A22B（`TP=4/EP=4`）。
- **EP 架构下的选择性检查点与跨 Rank 恢复短板（[[MoECatch-ATC26]]）**：针对 MoE 检查点 I/O 瓶颈，MoECatch 在各 EP rank 本地零通信累积专家路由 token 计数 $D^c$ 与连续跳过计数 $D^p$，通过 AGES 算法按预算 $\beta$ 选择性持久化高价值及超期专家，并在故障后通过 VCU 冻结主干、路由器和已对齐专家，仅重放缺失区间追赶陈旧专家（归一化 $L_2$ 偏差 $\le 0.001\%$，恢复浪费时间降 14.19%–22.86%）。作者同时揭示了 EP 与选择性检查点间的关键耦合瓶颈：按层选优可能将大量陈旧专家集中到少数 EP rank 上，在 VCU 阶段迫使该 rank 承载更多优化器状态与梯度计算，从而成为限制全集群 `MaxReplayBatch` 放大与前向同步的木桶短板，因此跨 EP rank 的持久化预算均衡是大规模 EP 容错的核心演进方向。
- **非侵入式 EP 前缀缓存复用（[[PrefixFlow-ATC26]]）**：由于 PrefixFlow 将训练期复用界定在无参数的 SDPA 算子边界，各 EP rank 可直接捕获和复用本地分片的前缀 $K/V$ 并累加本地 $gK/gV$，无需改动任何 All-to-All 通信协议；前提是通过 Rollout Routing Replay 固定前缀的 top-$k$ 路由掩码并采用 dropless MoE 以维持梯度线性叠加性质。
- **CPU 代理的可移植 EP（[[UEP-OSDI26]]）**：GPU 只把 128-bit `TransferCmd` 写入无锁 FIFO，由每 GPU 最多 4 个绑核 CPU 线程代为 post GPUDirect RDMA，载荷仍在显存；用 immediate data 在接收侧软件模拟「部分完成栅栏 / 部分顺序」，摆脱 NVSHMEM 与硬件 atomic 依赖。适配成本从 O(m×n) 降到 O(m)（移植到 AMD GPU + AWS EFA 仅 **3 人月**）。EP=32 下 SGLang 输入吞吐 **74K tok/s**（NCCL 已无法运行），Qwen3-235B-A22B-FP8 为 62K vs 44K（约 **+40%**），训练 TFLOPS 超 RCCL **7–36%**；代价是 PCIe 小消息延迟略高于 DeepEP。
- **传输层控制面外移（[[UCCL-Tran-OSDI26]]）**：把 CC、丢包恢复与多路径从网卡搬到主机 CPU 用户态，数据仍走 GPUDirect；UC + `write_with_imm`、256 QP 多路径、32 KB 控制合并。CX_ETH 上 all-to-all 提升 **1.79/3.82/4.54×**、allreduce **2.32/1.60/1.24×**，DeepSeek-V2-Lite 训练 **+7.5%**；代价是大规模 MoE 只用 trace 仿真，32 KB 合并假设与 EP 的 7 KB token 冲突。
- **小 EP 的通信重构（[[Wang-Hybrid-MoE-Serving-OSDI26]]）**：标准 EP 的每链路流量为 $N A D / S$，小 $S$ 时传输压倒重叠。SmallEP 先 All-Gather 未排序 token、本地 gating 后只留本地专家、再对部分和做 All-to-All，使峰值每链路带宽在 $S \le A$ 时下降；代价是每 rank 冗余 gating（端到端 <5%）。
- **副本分配从统一复制改为按层收益驱动（[[CRAFT-MLSys26]]）**：统一复制（EPLB 每层每卡一份）在低倾斜负载上几乎白做，在 KV 紧张时甚至拖到不复制之下（Kimi-K2 上 KV 被压 75%）。CRAFT 按层离线重放得到「副本数 → 均衡度增益」矩阵，用多选择背包加动态规划分配：goodput 比 EPLB 平均高 1.15×，副本数少 7.25×，推理期零额外开销。
- **量化改写 EP 通信的账（[[FP8-Flow-MoE-MLSys26]]）**：FP8 通信理论上把传输量减半，但要同时传 FP8 张量与 scale，缓冲区与同步次数翻倍，实测只有约 1.6×；一对 Q/DQ 就把这份收益从 0.6× 削到 0.4×，而一次前反向约有 3 对。真正的解因而是重构数据流（把转换从 12 个降到 2 个），EP32 上吞吐 +21%、显存省约 8 GB。
- **改模型结构而不是更努力地重叠（[[FarSkip-Collective-MLSys26]]）**：阻塞式 all-to-all 无法与 attention 重叠，FarSkip 改成远跳残差连接——attention 子块只吃 shared-expert 输出、MLP 子块吃 outdated 输入，于是 dispatch 与 combine 各自能并行于 attention。训练重叠率 88.4%（前向 87.6%、反向 89.0%，EP8 端到端 +11%），代价是精度要靠自蒸馏补回，全层转换后 11 个下游评测平均最多降 2.5%。
- **点对点取代集合通信（[[fabric-lib-MLSys26]]）**：分片推理与 MoE 需要的是任意点对点而非规整集合通信，fabric-lib 用 WRITEIMM 加 IMMCOUNTER 表达「不假设有序」的完成语义，在 ConnectX-7 与 AWS EFA 上都达到 400 Gbps（细节见 [[GPU-Collective-Communication]]）。
- **但 EP 的重叠收益并不自动兑现（[[ParallelKittens-MLSys26]]）**：token dispatch 加第一层专家 MLP 做到 0.92–1.22×、非重叠通信降到 15%，只与手写 Comet 打平——EP 的小消息重叠远比 TP 难做。
- **逐迭代重排副本、把优化器状态留在宿主内存（[[Symi-NSDI26]]）**：专家热度能在 3 个迭代内波动 16×，而搬一次优化器状态（按 GPT3-175B 口径每专家 **27 GB**）与一次迭代同量级，因此现有自适应复制只能每 50–100 迭代重平衡一次。Symi 的观察是优化器步之后本来就要把新权重发给专家槽位——发旧专家的还是新专家的，数据量完全一样——于是把优化器状态均匀切到宿主机内存、副本按上一迭代热度逐迭代重排，通信只多 $\Delta T/T\approx\textbf{1.52\%}$，`capacity_factor` 随之失去意义（丢弃量比基线少 **43–69%**）。这与 [[CRAFT-MLSys26]] 是同一判据的两种代价模型：CRAFT 花显存，Symi 花宿主机内存与重排。

### 4. 上下文与片段并行（CP/SP）：非对称查询计算、阶段解耦与冷启动散列

- **非对称查询上下文并行 AQCP（[[Axon-ATC26]]）**：面向智能体“短新增提示词（约 3.7K）+ 长历史上下文（约 33.5K）”结构，Axon 打破 `RingAttention` 等全节点同步推进线性层与注意力层的对称 CP 范式，提出主从非对称模式：每个请求选定一台 **AxonMaster** 承担全部线性层与本地注意力计算，每层仅向持有分布式 KV 碎片的 **AxonLet**（通过 NVIDIA MPS 复用节点算力）广播轻量的 Query 张量；AxonLet 原位执行分片注意力并回传部分输出 $(O^i, LSE^i)$，由 Master 通过融合内核完成在线 Softmax 归并。在 LLaMA-7B BF16 下，通信量从全量 KV 聚合的 17.6 GB 降至约 1.8 GB（降幅约 9.8 倍），且两阶段 min-max 调度令 Master 本地计算尽量掩盖远端通信。
- **阶段分离的 CP 负载均衡与层间异步预取（[[PrefixFlow-ATC26]]）**：通过确立前向 $K/V$ 与反向 $gK/gV$ 的紧致边界，PrefixFlow 将混合前/后缀计算拆分为纯前缀阶段（Phase A/C）与纯后缀阶段（Phase B），使 Ulysses 或 RingAttention 的序列负载均衡能够分别独立作用于两类均质阶段；同时在计算第 $\ell$ 层后缀时于独立通信流异步 all-gather 预取第 $\ell+1$ 层前缀 $K/V$ 并异步归约 $gK/gV$，在 $CP=16$ 下将暴露通信时间从 43.77 s 降至 13.66 s（降幅 68.8%），all-gather 次数从 1024 次降至 32 次。
- **跨实例 Scatter–Combine 片段并行（[[HYPIC-ATC26]]）**：针对混合注意力模型长冷启动请求在单实例串行 prefill 的瓶颈，HYPIC 利用 PIC 片段的自包含性与线性注意力段累积转移算子 $(T_C, S_{C|0})$ 的代数精确组合律，将未命中冷片段按**最长处理时间优先（LPT）**策略分发至多台空闲 Scatter Worker 并行 prefill，并在每段（$\ge 1024$ tokens）完成后立即通过 **NIXL** 单边 GPUDirect RDMA Write 回传 Combine Worker 进行状态组合与 8-token 接缝窗口修复。该实例间并行与实例内 TP/SP 正交，在 8 实例下将冷启动 TTFT 从 2.83 s 降至 0.49 s（**5.7×** 加速），LPT 相比 RR 将非均匀片段 TTFT 从 1.26 s 降至 0.84 s。
- **小规模 CP 的通信代价（[[Wang-Hybrid-MoE-Serving-OSDI26]]）**：标准 CP2+EP2 相对单 GPU 只降层延迟 21%，且 dispatch+combine 占层时间 **31%**——1–2 张消费级 GPU 间没有 P2P、只能走 PCIe。CP/EP 的收益高度依赖 NVLink 域与规模。
- **定长块加任意点对点（[[FCP-MLSys26]]）**：变长序列下按长度空间切分（ByteScale 式）只给 O(L) 的卡承担 O(L²) 的计算，失衡最高 70%；按序列集合通信切（MagiAttention 式）只均衡计算，通信量失衡最高 17%。FCP 改为切定长块、用 LPT 装箱分配、再以无拥塞点对点通信计划搬运：计算与通信的不均衡比始终低于 5%，attention MFU 稳定在 90% 以上、最多 256 卡近线性扩展，相对全部基线 1.13–2.21×。
- **把无参数注意力整体迁出主干（[[DistCA-MLSys26]]）**：document packing 下注意力算力随文档长度平方增长，与 DP/PP 的显存均衡条件冲突。DistCA 把无参数的核心注意力切成 token 级任务派给独立注意力服务器，用 ping-pong nano-batch、融合前后段与分层重叠（NVLink 的 TP 通信与 IB 的解耦通信）把通信基本藏住——不重叠会多出 10–17% 延迟；端到端 1.35×，容差从 0 调到 0.15 可把显存需求降 20–25%。
- **稀疏注意力下的条带均衡（[[MTraining-MLSys26]]）**：动态稀疏注意力让对角线负载不再均匀。MTraining 用条带把对角线摊平、再叠内外双环的层次稀疏 Ring Attention，CP=32 下把 512K 上下文的端到端吞吐做到 6×（相对稠密），worker 级与 step 级不均衡分别改善 2.4× 与 2.3×。
- **双层划分与运行时并行度选择（[[db-SP-MLSys26]]）**：DiT 稀疏注意力的不规则 mask 下，头级贪心加块级贪心（带偏置奖励）分别消除不同粒度的失衡，运行时再按输入 mask 选并行策略：端到端 1.25×、注意力 1.40×，运行时切换比任何单一静态策略再快 1.02–1.27×。
- **反例：扩散视频的序列并行（[[StreamDiffusionV2-MLSys26]]）**：DeepSpeed-Ulysses 与 Ring Attention 在视频 DiT 上拿不到吞吐增益，跨设备通信 40–120 ms；去掉通信的理论曲线显示序列并行只在高分辨率有意义，中低分辨率会把负载推进访存受限区间，四卡 H100 上 14B 模型 58 FPS 靠的是跨步/层流水编排而非序列并行。
- **按请求选并行度（[[Charon-MLSys26]]）**：zigzag 式 SP 均衡在短序列上过度切分、all-gather 开销超过收益；用统一模拟器按请求分配 SP 配置后，注意力块延迟平均降 15%（在 PCIe 类慢互联上收益更大）。

### 5. 数据并行（DP）：分片粒度、部分同步与弹性边界

DP 长期被当成「无需额外设计」的维度——副本扩起来即可。但一旦参数量超过单卡、集群变为共享或地理分布，DP 的分片粒度、同步节奏与副本放置就都变成真问题，而且它与隐私、拓扑、编译器表达层的耦合会直接决定可行性：

- **分片粒度**：除前文的 RaggedShard（[[veScale-FSDP-MLSys26]]）外，统一分片还会因专家数不整除而放大 padding，这是 FSDP 在大规模 MoE 上的可行性边界。
- **同步节奏**：跨数据中心做 DDP 时通信远大于计算，Local SGD 降通信却无法重叠。DreamDDP 把全局同步点拆成层级软同步点、只允许通信与后续层的反向重叠（零额外显存），并按三条性质剪枝搜索调度：迭代时间相对 ASC-WFBP 1.73–5.22×，到达目标精度的 wall-clock 最高 3.91×，且部分同步的收敛曲线快于全同步（[[DreamDDP-MLSys26]]）。
- **副本内的均衡与通信**：序列推荐的长尾让 DDP 出现 straggler 与阻塞通信气泡。FreeScale 用三阶段 ID 重排（固定或可变 batch size 两套分区）、优先 embedding 更新与 SM-Free 通信，把计算气泡减少 90.3%；其中 SM-Free 通信在重叠场景下稳定比 NCCL 快 10%，说明「通信占用 SM」本身就是一笔常被忽略的税（[[FreeScale-MLSys26]]）。
- **隐私与分片的相容性**：DP 训练一度比非隐私慢 2–9×。DP-ZeRO 把 ghost clipping 等 DP 机制直接嵌入 ZeRO 分片而不改数学：DP-ZeRO3 达到标准 ZeRO 的 95–97%，并首次以纯 DP 训练出 GPT-100B 与 ViT-10B（[[DP-ZeRO-MLSys26]]）。
- **DP 与拓扑、内存的联合**：设备放置若把通信与内存分开处理就会过度分片。NEST 用层级网络抽象把设备对压成少数离散 level、内存模型按需升级 ZeRO，动态规划联合决定并行度、拓扑与内存：相对 Alpa-E 2.43×，且搜索从「枚举最长 48 小时」降到分钟级；代价是 128 卡以内 Alpa-E 仍相当甚至高 3%（[[NEST-MLSys26]]）。
- **并行表达的上移**：[[AXLearn-MLSys26]] 把分片决策交给编译器的 mesh rules 与 AOT，只要求严格的模块封装，因此接入一个新算子（如 RoPE）是 O(1) 的十行改动，而非沿继承链的 O(N·M) 扩散；代价是 H100 上仍落后于 Megatron-LM（PyTorch 对 XLA 的调度粒度更细）。
- **跨集群：把 AllReduce 换回参数服务器（[[Di-PS-NSDI26]]）**：跨集群带宽比集群内低约 100×，两阶段优化（集群内 H 步、集群间聚合伪梯度）天然应走去中心化 AllReduce，但 3/4 个集群链路退化就把平均通信时间钉死。Di-PS 改回 leader-follower PS，使慢集群不再阻塞快集群（相对同步 DiLoCo **1.27–4.67×**、异步 DiLoCo **1.00–1.60×**），并用 EWMA 标准化的伪梯度范数剔除离群集群、按实际消耗 token 数加权。它同时暴露出 PS 的代价：leader 是单点，31.7–40.5 min 的检测期内外优化被跳过，而这期间陈旧度的增长没有量化。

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
| [[BOOST-MLSys26]] | TP（切分点） | 低秩瓶颈模型训练（A100 + Slingshot） | 打破「TP 只调切分度、不调切分位置」 | 边界右移一层的 BTP + online RMSNorm + 层分组 + 无通信检查点 | 相对全秩 **1.46–1.91×**、通信体积低于全秩；代价：绑定低秩架构、无序列并行 |
| [[veScale-FSDP-MLSys26]] | DP 分片（FSDP） | 稠密与 MoE 大模型训练（1K–8K 卡） | 打破「每参数等大分片」 | RaggedShard + 分组通信布局 + 零拷贝 DBuffer | MoE **+11–66%**、峰值显存 **−16–30%**、padding **<3%**；代价：无块粒度则无法用块量化/Muon |
| [[RaidServe-MLSys26]] | 非均匀 TP + KV 放置 | 容错 TP 推理（8×H100） | 打破「TP 度固定且整除」 | 循环 KV 放置 + 混合注意力 + 主动备份 + 负载感知路由 | 吞吐最高 **2×**、P90 最大 TBT 从 10 s 降到 1 s 以下；代价：需主动备份 KV |
| [[FCP-MLSys26]] | CP | 变长序列预训练（最多 256 GPU） | 打破「CP 按序列长度切分并用集合通信」 | 定长块 + LPT 装箱 + 无拥塞 P2P + 透明重排 | 不均衡比 **<5%**、attention MFU **>90%**、**1.13–2.21×**；代价：依赖块长 4K 与重排内核 |
| [[DistCA-MLSys26]] | 注意力解耦 + DP/PP | 长上下文 document packing 训练（512×H200） | 打破「注意力必须与主干同卡同步推进」 | CA-task 切片 + ping-pong + 分层重叠 + 通信感知贪心调度 | **1.35×**、消除 DP/PP straggler；代价：需独立注意力服务器池与单独 profiler |
| [[MTraining-MLSys26]] | CP（稀疏） | 512K 上下文稀疏训练（CP=32） | 打破「CP 均衡只靠序列条带」 | 条带摊平对角线 + 两级环 + 稀疏模式在线估计 | 端到端 **6×**、不均衡改善 **2.3–2.4×**；代价：依赖平均稀疏度 0.95 的负载 |
| [[HexiScale-MLSys26]] | 非对称 DP/PP/TP | 异构 GPU 训练（3080Ti/3090/4090/A800） | 打破「对称并行 + 单一拓扑假设」 | 层次图划分定流水线 + 单流水线内布局 + 迭代代价模型 | MFU 差距 **0.3%/3.5%**、对 Galvatron **2.5×**；代价：需实测机器间带宽（约 0.7 GB/s） |
| [[NEST-MLSys26]] | DP + 设备放置 | 64–1024 加速器训练 | 打破「通信与内存分开处理」 | 层级网络抽象 + ZeRO 按需升级 + 子图/全局两类策略 | 对 Alpa-E **2.43×**、搜索快 **90×**；代价：128 卡以内不占优 |
| [[FlexTrain-MLSys26]] | 弹性 PP | 共享集群弹性训练 | 打破「弹性必须改 DP 度」 | PP 执行 DAG + No-Op 插入 + Poisson 收益预测 | JCT **1.55–1.73×**、loss 逐位一致；代价：只调 PP 的上限低于 DP+PP（2.27×） |
| [[CRAFT-MLSys26]] | 专家副本 + DP/EP | MoE 服务（DeepSeek-R1 671B / Kimi-K2） | 打破「每层每卡一律复制」 | 逐层收益矩阵 + 多选择背包动态规划 | goodput **1.15×**、副本数少 **7.25×**；代价：需离线重放负载分布 |
| [[Symi-NSDI26]] | EP（自适应复制）+ DP | MoE 训练（16×A100 实测，论证到 2048 节点） | 打破「优化器状态必须跟着专家副本走」 | 优化器状态均分到宿主机内存 + 逐迭代按热度重排 + rank 内再跨 rank 归约 | 达 loss 4.0 快 **30.5%**、丢弃少 **43–69%**；代价：单专家须能放进一张 HBM 卡、实测仅 16 卡 |
| [[PipeMorph-NSDI26]] | PP | 有 straggler 的 PP 训练（128×H800） | 打破「气泡率由调度模板决定」 | slackness 重分配 + CPU 侧 RDMA 代理 + 离散时间仿真编排 | 注入 30 ms 时相对 ZB **1.76×**、真实 trace 回放 1.11–1.36×；代价：全走 CPU 时最多慢 **16.4%** |
| [[RollPacker-NSDI26]] | TP（逐轮重选）+ rollout/training 缩容 | 同步 GRPO（128×H800） | 打破「TP 度在训练期固定」 | 抢占计数驱动的 TP 倍增/减半 + tail batching + GPU 动态缩容 | 相对 `veRL` **2.03–2.56×**；代价：TP 限在单机内、阈值常数无敏感性分析 |
| [[Di-PS-NSDI26]] | 跨集群（外优化器） | 万卡级跨集群训练（10,112 NPU） | 打破「去中心化同步必须等最慢集群」 | leader-follower PS + 贪心 follower 映射 + 伪梯度离群剔除 | 相对同步 DiLoCo **1.27–4.67×**；代价：leader 单点、检测 31.7–40.5 min |

---

## 演进趋势、共识与张力

### 核心共识（Agreements）

1. **非对称化与阶段解耦取代均质锁步**：无论计算流（[[Axon-ATC26]] 的 Master/Let 角色分离、[[RoundPipe-ATC26]] 的前后向非对称阶段切分、[[PrefixFlow-ATC26]] 的前缀/后缀三阶段解耦）还是资源池排布（[[ATP-ATC26]] 的异构固定 TP 池、[[Chorus-ATC26]] 的 GPU/AMX 异构分工、[[ELDR-ATC26]] 的每解码器专属 EP 放置），系统设计一致通过打破“各卡同构、各阶段等分”消除木桶效应与冗余计算。更晚的证据把非对称推到更底层——[[BOOST-MLSys26]] 移动切分位置、[[veScale-FSDP-MLSys26]] 放弃等大分片、[[RaidServe-MLSys26]] 让 TP 度随健康卡数连续变化、[[HexiScale-MLSys26]] 让 DP/PP/TP 三轴同时非对称。
2. **结构化降维替代暴力组合搜索**：多维并行联合优化往往呈指数级规模（[[ATP-ATC26]] 中联合放置空间达 $10^{216}$，[[HybridFaaS-ATC26]] 面临 $O(2^G)$）。上述系统普遍利用时间尺度分离或两阶段解耦，将 NP-hard 决策化简为微秒级启发式（[[ATP-ATC26]] 的前沿/风险评分、[[Axon-ATC26]] 的 min-max 拉平、[[HYPIC-ATC26]] 与 [[RoundPipe-ATC26]] 的 LPT 贪心）或低阶多项式动态规划（[[HybridFaaS-ATC26]] 的 $O(G^2)$、[[RoundPipe-ATC26]] 的 $O(L^3)$）。同一时期补充了两条新降维路线：一是**让模型自己产出配置**——[[PROMPTS-MLSys26]] 用分析器 + 提案智能体结合 RAG，在 8 个生产负载（2 到 2048 芯片、四代 TPU）上 top-1 命中工程师最终配置 87.5%、平均每例省下 50.25 次实验；二是**用模拟器代替实测**——[[Charon-MLSys26]] 把配置搜索压到两分钟内（误差低于 5.35%），[[NEST-MLSys26]] 用层次图划分把「枚举 48 小时」降到 50 分钟；同一模拟器还能反过来做按请求的 SP 规划（注意力块延迟平均降 15%）；[[HetRL-MLSys26]] 把多模型多任务的 RL 调度建成约束优化，用五级搜索加嵌套逐次减半分配预算，在跨洲异构环境下的同步训练比 verl 高 4.07–9.17×（消融显示只做模型内交换反而更差，异构感知代价模型必须配上预算分配才有用）。
3. **通信原语与执行流的细粒度重叠**：跨设备并行引入的通信壁垒普遍依赖单边异步原语与层级流水线化解，包括单边 RDMA Write 流水化规约与回传（[[Chorus-ATC26]] ACAR、[[HYPIC-ATC26]] NIXL）、层间独立流异步预取与归约（[[PrefixFlow-ATC26]]）、多流 LPT 填隙隐藏 PCIe 传输（[[RoundPipe-ATC26]]）以及本地计算掩盖远端通信（[[Axon-ATC26]]）。同一时期的工作还把「重叠要付多少执行资源」变成可调量：[[TokenWeave-MLSys26]] 把通信压到 2–8 个 SM、[[FreeScale-MLSys26]] 的 SM-Free 通信稳定比 NCCL 快 10%、[[DistCA-MLSys26]] 用 ping-pong 让不重叠时多出的 10–17% 延迟消失。
4. **并行拓扑与通信组成员从「静态」变为「可声明、可重建、可迁移」**：[[Hetu-v2-OSDI26]] 在注解层表达非对称，[[TrainMover-OSDI26]] 在 RDMA QP 层做 delta 重连，[[RobustRL-OSDI26]] 用 UCX 绕开 NCCL 的静态成员，[[DynaRL-OSDI26]] 在运行时迁 worker——「并行度」正从编译期常量变成运行时变量。后续工作把这个变量又拆成三个新维度：**成员健康**（[[Guard-MLSys26]] 的灰节点检测、[[RaidServe-MLSys26]] 的故障下 TP 度重算）、**备件拓扑**（[[Sparing-Strategies-MLSys26]] 显示备件块大小减半能让块间备用需求从 8.6% 降到 4.7%，但 scale-up 域变小又把模型增益从 1.18× 压到 1.12×）以及**弹性本身的精度代价**（[[FlexTrain-MLSys26]] 证明只有只调 PP 时才不破精度）。NSDI 2026 又添两维：**重排频率**（[[Symi-NSDI26]] 把专家副本做到每迭代重排，代价被「反正要发权重」吸收）与**调度余量**（[[PipeMorph-NSDI26]] 证明 slackness 是可存储、可调用的量，而 DP 的 AllReduce 环没有任何余量——这是「把慢链路挪给 PP」能成立的结构原因）。
5. **算通重叠形成流水级 / 算子内 / 全模型三层谱系**：[[Tessera-OSDI26]] 在 inter-microbatch 层、[[Syncopate-OSDI26]] 在 kernel 内部、[[MPK-OSDI26]] 直接消灭 kernel 边界；三者的共同敌人都是 kernel/阶段边界处的全局同步。更细粒度的证据把这条谱系又往前推一格：[[ParallelKittens-MLSys26]] 用八个原语在 kernel 内直接写重叠、[[Event-Tensor-MLSys26]] 用动态 megakernel 把多个 kernel 折成一个、[[FlashAttention-4-MLSys26]] 则在算子内部重排异步流水线。
6. **均衡不再等于加速：内核效率成为第二约束**：[[FCP-MLSys26]] 用定长块在一个固定粒度上同时买到均衡与效率（attention MFU 稳定在 90% 以上），而 [[db-SP-MLSys26]] 给出反例——把块切小以求均匀会让 tile 从 64 降到 32，而 64 的 tile 本身就快 1.25×，均衡收益被内核效率吃掉；[[TokenWeave-MLSys26]] 的 wave-aware 切分是同一约束在 TP 侧的体现（不得增加 wave 数）。

### 路线分化与内部张力（Trade-offs & Tensions）

- **静态异构路由 vs. 动态重配置 vs. 无状态逐步分发**：[[ATP-ATC26]] 认为运行时重建 TP 通信组代价过高，应把弹性完全留在调度层；[[HybridFaaS-ATC26]] 在 Serverless 分钟/秒级多模型切换中保留 CUDA IPC/P2P 重配置；[[RoundPipe-ATC26]] 则在 CPU 卸载微调中彻底剥离设备上的持久化阶段状态。三者分别对应**极低切换延迟敏感的准稳态在线服务**、**多模型显存受限弹性扩缩**与**计算受限型离线微调**的不同最优解区间。
- **跨节点数据流向的三重抉择**：在长上下文与异构协同中，[[Axon-ATC26]] 选择“计算向数据移动”（仅广播轻量 Query 至 KV 所在实例）、[[HYPIC-ATC26]] 选择“独立计算后回传紧致转移状态”（仅聚合 $(T_C, S_{C|0})$ 与接缝 KV）、而 [[Chorus-ATC26]] 选择“整请求状态单向迁移至更廉价内存/算力层”。最优路线取决于新增计算量与历史状态体积之比，以及异构节点间的带宽/显存价格比。
- **局部最优与全局协同间的挤压**：[[MoECatch-ATC26]] 与 [[ELDR-ATC26]] 从正反两面印证了高层调度/选择与底层 EP 拓扑协同的必要性——若忽略 EP rank 维度的空间分布，检查点节省的持久化带宽会在恢复期转化为单 rank 显存短板；而反过来，跨卡 `TP=4/EP=4` 的 All-to-All 通信也会稀释单卡局部性路由的端到端延迟收益（从 TP=1 的 5.4%–14.5% 收敛至 2.7%–4.3%）。类似地，[[ATP-ATC26]] 与 [[HybridFaaS-ATC26]] 为换取极低在线求解延迟，分别放弃了前缀缓存亲和性建模与高 TP 联合搜索空间。
- **表达层 vs 调度层（OSDI 2026）**：[[Hetu-v2-OSDI26]] 把异构性下推到 SPMD 注解、让调度器变薄，[[Tessera-OSDI26]] 则在固定模板内让调度器接管划分与重叠。前者同构场景慢约 **3%**、最大只验证 48 卡；后者收益随算通比衰减，且依赖专用卡组剖析（理论代价平均低估实测约 5%、尾部 15%）。
- **可移植 vs 性能（OSDI 2026）**：[[UEP-OSDI26]] 用 CPU 代理换来 O(m) 适配，但 PCIe 小消息延迟略高于 DeepEP；[[UCCL-Tran-OSDI26]] 用软件控制面换来多路径与可演化，却在 MoE 的 **7 KB** 小消息上只用 trace 仿真。两者都要额外 CPU 核，在推理节点上与业务线程争抢。[[PipeMorph-NSDI26]] 提供了第三条「把通信从 GPU 上搬走」的实例，且代价项完全不同：D2H 0.6–1.2%、H2D 2.6–4.4%、CPU RDMA 5.7–10.5%，全走 CPU 时端到端最多慢 **16.4%**——它买的不是可移植性而是**发射顺序自由**。
- **重排/重构的代价决定它能有多频繁**：[[Symi-NSDI26]] 能做到每迭代重排专家副本，前提是被搬的数据量本来就要搬；[[CRAFT-MLSys26]] 与 EPLB 停在 10 分钟级，因为搬副本直接改显存布局；[[PipeMorph-NSDI26]] 的重调度只在迭代边界发生，作者自认与最优解仍差约 **5%**；[[RollPacker-NSDI26]] 的缩容还要遵守「TP 组不能拆」。四者共同说明：**并行度的可动频率不是一个设计选择，而是搬运数据量除以带宽的结果**。
- **改模型结构 vs 更努力地重叠**：[[FarSkip-Collective-MLSys26]] 直接改残差连接让 dispatch/combine 与 attention 并行（重叠率 88.4%），代价是精度要靠 10B token 级自蒸馏补回（最多 −2.5%）；[[TokenWeave-MLSys26]] 则在不动模型的前提下靠融合核把通信压到 2–8 个 SM、零精度损失。前者换来彻底解耦，后者换来通用性——两者不可能同时要。
- **TP 与 EP 的最优点随阶段反转**：[[MoE-Serving-Tax-MLSys26]] 显示 Prefill 下 TP 普遍优于 EP（TP 下 MoE 与稠密注意力的通信结构同构，没有通信税），Decode 下加宽 EP 才是压权重放大的手段；[[LLM-Deployment-Configurations-MLSys26]] 用 405B 稠密与同参数 MoE 复现同一反转（TP8→TP16 稠密 QPS 210→84，MoE 改 EP 则由 344 升到 400）。这与 [[ATP-ATC26]] 的 P/D 异构 TP 池是同一结论的两个层次：**并行度是阶段的函数**。
- **代理模型 vs 真实剖面**：[[BOUTE-MLSys26]] 用多目标贝叶斯优化在线协同「路由（模型级并行）+ 异构部署」，同预算下性能最多高 157%，但离线准备要几十分钟；[[Charon-MLSys26]] 用算子级混合后端换来 5.35% 以内的误差，残余误差被归因于网络抖动与数据相关的核随机性。代理模型的精度就是决策质量的上限。

---

## 开放挑战

1. **多维并行、缓存局部性与分层互联拓扑的统一建模**：[[ATP-ATC26]] 尚未将前缀缓存命中率纳入异构 TP 放置估计器；[[HybridFaaS-ATC26]] 的 DP 排序未显式编码机内 NVLink 与跨节点网络带宽差；[[Axon-ATC26]] 的负载估计尚未刻画 MPS 共置下 HBM 带宽的非线性争抢。如何在一个轻量在线调度器内协同权衡并行度、KV/PIC 局部性与分层网络拓扑仍是开放难题。而为拓扑现算的集合通信调度（[[HeteCCL-NSDI26]]、[[ForestColl-NSDI26]]）也还没有与并行度选择放进同一个搜索——它们假定并行网格已定，而 [[PipeMorph-NSDI26]] 又证明拓扑的**抖动**（而非静态形状）才是 PP 的敌人。MLSys 2026 的尝试只部分闭合了缺口：[[NEST-MLSys26]] 把拓扑与内存纳入同一动态规划，但自述 128 卡以内仍不比 Alpa-E 优（后者甚至高 3%）；异构并行方案则依赖实测机器间带宽（约 0.7 GB/s）作为输入（[[HexiScale-MLSys26]]）；[[PROMPTS-MLSys26]] 用智能体绕开建模，但命中率依赖 RAG 上下文的完备性。
2. **稀疏 MoE 架构对精细并行与动态状态的敏感性**：多篇论文暴露了 MoE 与新型并行协同的脆弱边界——[[PrefixFlow-ATC26]] 依赖无 token 丢弃与 Rollout Routing Replay 锁死前缀路由以保证数学等价；[[HYPIC-ATC26]] 发现在 Ring 模型中微小的浮点状态漂移即可诱发专家翻转（expert flips），导致任务分下降 3.29–3.44 分；[[Chorus-ATC26]] 中 MoE 的离散访存大幅压低了 CPU TP 的安全批上限；而 [[MoECatch-ATC26]] 则指出跨 EP rank 恢复预算不均会制约重放批大小放大。MLSys 2026 又添三条：[[MoE-Serving-Tax-MLSys26]] 指出 Prefill 与 Decode 的税来源截然不同（前者是 padding 与 straggler，后者是权重放大），因此任何单一并行选择都无法同时压两边；[[CRAFT-MLSys26]] 说明复制收益必须逐层估计，否则在 KV 紧张时反而变负；[[FP8-Flow-MoE-MLSys26]] 则证明量化与 EP 通信是耦合的——FP8 通信减半的收益被 scale 传输与 Q/DQ 边界吃回去。
3. **动态并行与全图编译（`torch.compile` / CUDA Graph）的冲突**：[[PrefixFlow-ATC26]] 因 autograd 钩子将 Phase A/C 留在 eager 模式而损失部分编译优化红利；[[Axon-ATC26]] 的动态请求分组与 [[ATP-ATC26]] 的异构路由切分均要求高度动态的张量形状与通信路径管理，如何在不破坏内核融合与静态图捕获的前提下实现细粒度并行调度亟待突破。MLSys 2026 给出两个具体阻力点：[[ParallelKittens-MLSys26]] 发现为 H800 调优的 Triton Distributed 移植到 H100 后有时跑不过不重叠基线；[[Event-Tensor-MLSys26]] 则直接相反地证明「一个形状通用的持久 megakernel」可以把预热从 vLLM 的 123 s、SGLang 的 583 s 压到 35 s，代价是多卡场景下只剩 0.99–1.06×。[[DynaFlow-MLSys26]] 则把设备内并行做成 `torch.compile` 后端：`split`、`get_ready_ops`、`execute` 三个原语就能让 DBO 与 TokenWeave 式策略各用约 20 行实现，在 6 个系统上最高 1.29×，代价是逻辑模型与物理调度必须解耦。编译器的稳定性本身已成为并行方案能否部署的变量。
4. **超大规模集群下的跨层级扩展与动态重构验证**：[[RoundPipe-ATC26]] 的多节点 3D 混合扩展、[[MoECatch-ATC26]] 在跨多机 PP/TP/EP 组合下的异步恢复竞争、[[Axon-ATC26]] 在数百实例下的全集群恢复队列与组播开销、以及 [[ATP-ATC26]] 在小时级剧烈负载反转下的无中断池重组机制，目前大多仍处于中小规模实测或仿真阶段，尚需更大规模生产集群验证。MLSys 2026 同时提供了两个方向的样本：[[veScale-FSDP-MLSys26]] 在 1K–8K 卡上做弱扩展、[[Guard-MLSys26]] 在整机群上做前后对比（但缺同集群同时段对照组），而 [[Charon-MLSys26]]、[[Chakra-MLSys26]] 与 [[SAKURAONE-MLSys26]] 则把「缺少可共享的可复现基准」本身当成问题——[[Chakra-MLSys26]] 的仿真扫描显示，同一并行方案在带宽足够时计算主导、带宽不足时暴露通信可达计算时间的 128 倍，这类结论只有靠统一的执行迹基准才能横向比较。就「规模」本身而言，生产侧的度量口径也需要分层：[[ML-Productivity-Goodput-MLSys26]] 把效率拆成调度（SG）、运行时（RG）、程序（PG）三层，并给出 1024 张 TPU 上 500B 参数模型 72% FLOPS 利用率、通信计算重叠带来最高 1.38× 吞吐的生产数据。
