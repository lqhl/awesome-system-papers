---
type: paper
title: HYPIC：面向混合注意力大模型服务的位置无关缓存系统
full_title: "HYPIC: Position-Independent Caching for Hybrid-Attention LLM Serving"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857127.pdf]]"
source_md: "[[3828523.3857127.md]]"
tags: [llm-serving, hybrid-attention, linear-attention, position-independent-caching, kv-cache]
updated: 2026-11-29
---

# HYPIC：面向混合注意力大模型服务的位置无关缓存系统

> **原题**：HYPIC: Position-Independent Caching for Hybrid-Attention LLM Serving

## 核心问题与洞察

在检索增强生成（RAG）、文档摘要、代码迁移与长程智能体（long-horizon agent）等大模型服务场景中，提示词（prompt）通常由固定模板与多个相互独立的文本片段（如检索文档、技能说明、记忆或代码文件）动态拼接而成，总上下文可达数万至数十万 token，使 prefill 成为主要的计算开销与长尾 TTFT 来源（§1）。现有两类上下文缓存范式均无法直接满足混合注意力（hybrid-attention）大模型的需求（§2、§3）：

1. **位置相关缓存（PDC / Prefix Caching）命中率受限**：vLLM、SGLang 等系统采用严格前缀匹配复用 KV cache，一旦共享片段出现在不同前缀或位置之后便无法命中（§2.1）。
2. **现有位置无关缓存（PIC）无法迁移到混合注意力栈**：MiniMax-M1、Ring-linear-2.0、Qwen3.5、Kimi-Linear 等生产级混合注意力模型将 75% 以上的层替换为线性注意力（linear attention），将无界 KV 压缩为固定大小的 per-request 循环状态（如 Qwen3.5-35B-A3B 中 30/40 层为线性层，单请求每层仅占 1 MiB 状态，相比 128k 上下文下全注意力层每层 256 MiB KV cache 缩小 256 倍，§2.2）。而现有 PIC（如 CacheBlend、CacheSlide、EPIC、KVCOMM 等）均依赖按 token 轴拼接 KV cache（splice）与按重要 token 重算修复（correction）两个原语（图 1），在混合注意力模型上面临三重障碍（§3）：

- **障碍 1：线性注意力层缺乏可拼接的逐 token 句柄，且朴素状态相加引入结构性误差（§3.1）**：现代线性注意力（RetNet、Lightning-2、Mamba2、GLA、DeltaNet、GDN、KDA）可统一表示为 $S_i = T_i S_{i-1} + u_i,\ o_i = q_i^\top S_i$（式 2、表 1）。若仅缓存各片段零初态终点状态 $S_{C|0}$ 并直接相加，会遗漏后缀片段的**段累积转移算子** $T_{C_2} := \prod_{t \in C_2} T_t$，导致结构误差 $\Delta = (\prod_{t \in C_2} T_t - I) S_{C_1|0}$（式 4–5）。在 RetNet 上，即便衰减最慢的头（$\gamma = 1 - 2^{-10}$）在 256 token 时归一化误差已达 $0.221$，最快衰减头（$\gamma = 1 - 2^{-5}$）更直接饱和至 $1.000$（表 2）。
  - **核心洞察 1**：$T_{C_2}$ 与 $S_{C_2|0}$ 均仅由片段 $C_2$ 内部 token 决定，与前缀 $C_1$ 无关；左乘 $T_{C_2}$ 再加 $S_{C_2|0}$ 即可实现**代数精确且常数时间**的状态组合（§3.1）。
- **障碍 2：全注意力层的跨段修复受阻于线性层不保留中间 token 状态（§3.2、图 2）**：对混合栈中少数全注意力层执行任意 token 重算，需要前序层为该 token 提供前向隐状态与各线性层对应的中间状态 $S_{i-1}^{(\ell)}$。若在 prefill 时保存逐 token 循环状态，存储开销将达到全注意力 KV 的 $d_k d_v / (d_k + d_v)$ 倍（在 $d_k=d_v=128$ 时高达 64 倍）；若从零初态重新递推，单 token 重算退化为全前缀重算。
  - **核心洞察 2**：对 Qwen3.5-35B-A3B 的诊断表明，拼接引起的全注意力偏差高度集中在每个复用片段的**起始位置**（源于段内 attention sink），其余部分几乎不受影响（图 3）。因此无需支持任意位置重算，仅在片段开头维护一个很小的固定**接缝窗口（seam window）**进行前向传播与重算即可（§3.2）。
- **障碍 3：长冷请求（cache-miss）仍是尾延迟瓶颈（§3.3、图 4）**：即便在 8×H20 NVLink 节点上，Qwen3.5-35B-A3B 对 100k token 冷请求在 TP-1 下仍需 45.34 s，TP-8 下仍需 17.74 s。现有 PIC 仍把整条冷请求放在单个实例上串行 prefill（$O(n \cdot |C|)$），未利用 PIC 本身赋予每个片段的**自包含性（self-containment）**。
  - **核心洞察 3**：将 $n$ 个冷片段分发到 $m$ 个实例并行 prefill 再聚合，可将冷启动 prefill 复杂度降至 $O(\lceil n/m \rceil \cdot |C| + c)$（§3.3）。

## 核心设计

HYPIC 基于 SGLang 实现（约 14k 行 Python 与 Triton 代码，§5），由 **Hypic Router**、**Hypic Store** 与 **Hypic Assembler** 三大组件协同构成（§4.1、图 5）：

### 1. 基于缓存转移算子的线性注意力状态组合（§4.2、图 6、表 3）

- **二元缓存与组合律**：在片段首次 prefill 时，HYPIC 利用 FLA（Flash Linear Attention）内核执行两次递推（第一次置 $S_0 = 0$ 得 $S_{C|0}$，第二次置 $S_0 = I$ 且 $u_t = 0$ 得 $T_C$，§5），将二元组 $(T_C, S_{C|0})$ 存入缓存。在命中复用时，给定前缀终点状态 $S_S$ 与 $n$ 个后缀片段 $C_1, \dots, C_n$，Hypic Assembler 按式（6）在常数时间（相对于片段长度 $|C|$）内完成组合：
  $$S_{S C_1 \cdots C_n} = \left(\prod_{i=n}^{1} T_{C_i}\right) S_S + \sum_{i=1}^{n} \left(\prod_{j=n}^{i+1} T_{C_j}\right) S_{C_i|0}$$
- **不同线性注意力家族的存储与计算特征（表 3，$d_k=d_v=128$、FP16、单头单层）**：
  - **Scalar 家族**（RetNet、Lightning-2、Mamba2）：$T_C$ 退化为标量（2 B），累积复杂度 $O(|C|)$，应用复杂度 $O(d_k d_v)$；
  - **Diagonal 家族**（GLA）：$T_C$ 压缩为对角向量（256 B），累积 $O(|C| d_k)$，应用 $O(d_k d_v)$；
  - **Dense 家族**（DeltaNet、GDN、KDA）：因存在低秩外积擦除项 $I - \beta_t k_t k_t^\top$，迭代乘积成为稠密矩阵 $T_C \in \mathbb{R}^{d_k \times d_k}$（32 KB），累积 $O(|C| d_k^2)$，应用 $O(d_k^2 d_v)$（仍与 $|C|$ 无关）。在 Qwen3.5-35B-A3B 上，全部 30 个线性层的稠密转移算子单片段共占 31.4 MB，比 128k 上下文下 10 个全注意力层的 2.68 GB KV cache 小 85 倍以上；按 128k 切分为 32 个 4k 片段计算，在 public+private 总缓存中仅占约 13.6%，且因 $T_C$ 在公共池跨请求共享，该占比不随并发度上升而膨胀（§4.2）。
- **异构模块与双池管理**：
  - **因果卷积热身（Causal conv1d warm-up）**：针对 Qwen3.5 等在 QKV 投影前接入宽度为 $k$ 的因果 conv1d 的模型，缓存片段末尾卷积状态，并将片段前 $k-1$ 个 token 排除出 $(T_C, S_{C|0})$ 累积，在组合时结合前序片段尾部重新计算前导 $k-1$ token（§4.2）。
  - **线性层内部 RoPE 重旋转**：对于在线性层对 $K$ 施加 RoPE 且转移算子为标量的模型（如 Ring-linear-2.0），利用标量矩阵与旋转矩阵的可交换性得 $S_{C|b} = R(b-a) S_{C|a}$（式 7），公共池统一存储零起点 $S_{C|0}$，复用时按全局起始偏移 $p_i$ 旋转为 $R(p_i) S_{C_i|0}$（§4.2）。
  - **Public / Private 双池协同**：Public Pool 按片段粒度存放共享的 $(T_C, S_{C|0})$ 与本地位置 KV；Private Pool 存放组合完成后的单请求运行状态 $S$ 与已重旋转的全注意力 KV（均采用 LRU 淘汰）。请求结束后 Private Pool 不立即释放，使多轮对话与智能体连续调用可继续优先命中 PDC 前缀路径，剩余片段再走 PIC 公共池路径（§4.1–§4.2）。

### 2. 面向全注意力层的接缝窗口对齐（§4.3、图 7–8）

- **边界锚定接缝窗口（Seam Window）**：对每个中间片段，HYPIC 将其前 $w$ 个 token（默认 $w = 8$）划定为接缝窗口。缓存构建阶段，全注意力层仅缓存后段可复用的后缀 KV，不缓存前 $w$ 个 token；首片段（如位于位置 0 的 system prompt）全量缓存且无需修复；末片段（user query）端到端在线计算不缓存（§4.3、图 7）。
- **线性层协同前向传播（图 8）**：为给上层全注意力提供接缝 token 的输入隐状态，线性注意力层在缓存构建时同样跳过每个中间片段的前 $w$ 个 token；复用时在线计算这 $w$ 个 token 自身的 $(T, S)$ 并通过式（6）推进运行状态，同时逐 token 输出隐状态传给上层全注意力。当模型包含因果 conv1d 时，只要满足 $w \ge k - 1$，接缝重算便自动完成卷积状态热身，两种机制零额外代价统一（§4.3）。
- **RoPE 相位对齐（式 8）**：公共池按 0 起始局部位置缓存 $K$ 与原始 $V$；命中时通过 $K_b = R(b-a) K_a$ 将 $K$ 旋转至当前请求的全局位置并写入该请求的 Private Pool 槽位中，确保多并发请求在不同位置复用同一片段时互不干扰（§4.3）。

### 3. 基于片段并行的冷启动加速（§4.4、图 9、式 9）

- **两阶段 Scatter–Combine 并行架构（图 9）**：Router 通过 `PIC_SEPARATOR` 切分请求并探测全局缓存索引后，选定一台空闲实例作为 Combine Worker，并将所有未命中的冷片段并行派发至多个 Scatter Worker 执行独立 prefill，随后汇总至 Combine Worker 完成状态组合与接缝窗口重算，最后按正常的 prefill–decode 分离路径送往 Decode 实例（§4.1、§4.4、§5）。为防止跨节点拷贝导致副本泛滥，HYPIC 优先淘汰从远端拉取的副本，保留本地生成的缓存（§4.4）。
- **LPT 负载均衡与计算–传输流水线**：针对片段长度不均导致的木桶效应，Router 采用最长处理时间优先（LPT）贪心策略，按 $|C_i|$ 降序将冷片段分配给当前累计 token 最少的 Worker（式 9）。同时，Combine Worker 预先分配所有片段槽位并将句柄发给 Scatter Worker；Scatter Worker 每完成一个片段（针对 $\ge 1024$ token 的片段，§4.4）即通过 **NIXL** 发起非阻塞单边 GPUDirect RDMA Write，将网络传输与下一个片段的计算流水线重叠，消除同步突发拥塞（§4.4、§5）。该实例间并行与实例内 TP/SP 并行正交叠加。

## 关键证据

作者在配备 8× NVIDIA H20-3e GPU（单卡 141 GB HBM、18-link NVLink）、双路 Intel Xeon 6759P-C（120 核）、2 TB DDR5 与 6× Mellanox ConnectX RDMA 网卡（200 Gbps HDR / 400 Gbps NDR）的平台上，基于四款生产级混合注意力模型与五个负载进行评测（§6.1）：

| 评测维度 | 评测设置与基线 | 核心量化结果 | 出处 |
| :--- | :--- | :--- | :--- |
| **精度–延迟端到端权衡** | Ring-mini-linear-2.0（4:1）、Ring-flash-linear-2.0（7:1）、Qwen3.5-35B-A3B（3:1）、Qwen3.5-122B-A10B（3:1）；HotpotQA、TriviaQA、MultiNews、GovReport（全预热）；对比 Full Recompute、Prefix Cache、Naive Addition | 相比 Full Recompute，p50 TTFT 降低 **2.94×–4.67×**；相比 Prefix Cache，p50 TTFT 降低 **2.77×–4.05×**（四模型平均 **3.25×**）；16 组配置平均质量仅落后 Full Recompute **1.71 分**（Qwen3.5-35B 反超 0.47 分，122B 仅差 0.56 分；Ring 模型因 MoE 路由翻转差距约 3.29–3.44 分），而 Naive Addition 损失 **66.9%** 分数 | §1、§6.2、图 10 |
| **真实生产负载吞吐与 QPS** | 真实内容平台 RAG 追踪 **Prod-RAG**（平均输入 12k token、含约 2k 系统提示词，10 分钟预热），稳态扫频 QPS | 在 1 s TTFT SLO 下，可持续 QPS 相比 Prefix Cache 提升 **1.49×–1.85×**（平均 **1.66×**），相比 Full Recompute 提升 **2.01×–3.65×**；单卡峰值 token 吞吐相比 Prefix Cache 提升 **1.30×–1.50×**，相比 Full Recompute 提升 **1.86×–1.89×** | §1、§6.2、图 11 |
| **状态组合扩展性与构造开销** | 固定 4 片段将单段从 1k 增至 4k（总长约 4k–16k）；固定 1k 段长将段数 $n$ 从 4 增至 16 | 4k 增至 16k 时 Full Recompute TTFT 从 0.141 s 升至 0.624 s，HYPIC 仅从 0.103 s 增至 0.127 s（加速从 **1.37× 扩大至 4.91×**）；每增 1 个 1k 片段仅增 **2.3 ms**（vs. 40.7 ms，$n=16$ 达 **4.80×**）；Qwen3.5-35B-A3B 首次构造线性状态二元组仅增加 **5.2%–6.7%** 主前向开销 | §6.3、图 12–13 |
| **线性层组合保真度** | HotpotQA（两段 536 token + 24 token query）：第 0 层 FP64 与全线性层无全注意力消融 | 第 0 层相对 $L_2$ 误差为 **$1.55 \times 10^{-15}$**（Qwen3.5-35B）与 **$1.60 \times 10^{-15}$**（Ring-flash）；全线性层平均状态漂移为 **8.92% / 5.11°**（Qwen3.5-35B）与 **8.69% / 4.98°**（Ring-flash） | §4.2、§6.3、表 4 |
| **接缝窗口敏感性** | 扫描 $w \in \{4, 8, 16, 32, 64, 128\}$（16 组均值） | $w=8$ 取得最高平均任务分 **0.371**（$w=4$ 为 0.358，$w=16$ 为 0.368），平均 p50 TTFT 为 **0.158 s**（仅比 $w=4$ 慢 1.3%）；$w=128$ 延迟上升 11.4% 且无稳定收益 | §6.4、图 14 |
| **片段并行与集群长稳压测** | 32k 均匀 8 段扩至 2–8 Worker；32k 非均匀 8 段（4 Worker）；7-prefill / 1-decode TP-1 集群回放 Prod-RAG（6–30 QPS，限 1 output token，无预热） | 8 Worker 冷启动 TTFT 从 2.83 s 降至 **0.49 s**（**5.7×** 加速，传输仅 12–15 ms，combine 约 120 ms）；4 Worker 不均匀段下 LPT 将 TTFT 从 RR 的 1.26 s 降至 **0.84 s**（**3.6×**）；30 QPS 集群压测下 p50 TTFT 从 Prefix Cache 的 58.41 s 降至 **0.84 s**（w/o SP 为 11.52 s，SP-RR 为 3.24 s） | §6.5、图 15–16 |

## 隐含假设与批判性分析

1. **线性层内部 RoPE 重旋转公式对非标量转移算子的适用边界**：式（7）证明 $S_{C|b} = R(b-a) S_{C|a}$ 的前提是 $T_i = \gamma I$ 与旋转矩阵 $R$ 可交换（§4.2）。若未来模型在采用对角或稠密线性注意力（GLA、DeltaNet、GDN、KDA）的同时在线性层内部对 $K$ 施加 RoPE，则 $T_i$ 与 $R$ 不再可交换，式（7）将无法直接用于零起点状态旋转，需在公共池或重算侧重新设计位置编码处理机制。
2. **MoE 路由对深层输入漂移的敏感性放大**：在 §6.2 与 §6.3 中，Ring 模型尽管在 BF16 核函数上拥有比 Qwen3.5 更小的单步组合相对误差（$3.23 \times 10^{-5}$ vs. $2.57 \times 10^{-4}$），但端到端任务分数相对 Full Recompute 仍下降 3.29–3.44 分（Qwen3.5 仅在 0.56 分以内）。论文将其归因于 Ring 的 MoE 路由更容易因微小状态扰动发生专家翻转（expert flips）。结合全线性层约 8.7%–8.9% 的跨层隐状态 $L_2$ 漂移（表 4），对于稀疏 MoE 路由器敏感的模型，孤立 prefill 带来的深层隐藏状态差异仍是潜在精度隐患。
3. **固定边界接缝窗口与显式片段切分假设**：HYPIC 依赖应用层通过 `PIC_SEPARATOR` 显式提供语义片段边界（§4.1、§5），且假设跨段注意力偏差主要集中在各片段前 $w=8$ 个 token（§3.2、§6.4）。对于长代码库跨文件引用、高度交织的多轮推理等跨段依赖可能发生在片段中后段的场景，固定 8-token 开头窗口未必能充分修复语义，而盲目增大 $w$ 又会损失 TTFT 收益（§6.4）。此外，短于准入门槛的片段（如 $< 1024$ token 的流水线传输阈值或全局准入阈值）不参与公共缓存与片段并行，而是回退至前缀缓存或按需重算（§4.2、§4.4）。
4. **集群长稳评测对 Decode 阶段干扰的隔离假设**：§6.5 的 7-prefill/1-decode 集群实验将输出长度限制为 1 个 token，专门隔离 prefill 性能（§6.5）。在真实长输出服务中，Private Pool 中需为每个并发请求保留逐请求运行状态与重旋转后的全注意力 KV，且 Scatter–Combine 跨节点 RDMA 流量与 Decode 阶段 KV 传输共享网络和显存资源；在全集群高饱和负载下，拿空闲 Worker 当 Scatter Worker 也会与正常排队请求产生资源竞争。

## 关联脉络

- **核心技术概念**：[[Position-Independent-Caching]]、[[Linear-Attention]]、[[Hybrid-Attention]]、[[KV-Cache]]、[[Segment-Parallelism]]
- **关联系统与框架**：[[SGLang]]（HYPIC 直接基于 `SGLang` 与 `sglang_router` 扩展实现）、[[FLA]]（底层 Triton 线性注意力内核库，用于双次递推构造 $(T_C, S_{C|0})$）、[[NIXL]]（GPUDirect RDMA 跨实例异步传输引擎）、[[vLLM]]
- **技术演进与对比**：区别于仅面向纯全注意力 Transformer 的位置无关缓存方案（如 [[CacheBlend]]、[[KVLite-ATC26]]、[[DAG-KV-ATC26]]、`EPIC`、`KVCOMM`、`CacheSlide` 等），HYPIC 首次补齐了线性注意力循环状态的代数精确组合原语（段累积转移算子 $T_C$）与混合架构全注意力层的边界接缝传播机制，并将 PIC 片段的自包含性进一步转化为冷启动阶段的跨实例片段并行加速手段。
