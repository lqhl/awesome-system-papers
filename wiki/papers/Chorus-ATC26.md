---
type: paper
title: Chorus：面向长度偏斜解码的 GPU–CPU 协同 LLM 服务系统
full_title: "Chorus: GPU–CPU Cooperative LLM Serving for Length-Skewed Decode"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857065.pdf]]"
source_md: "[[3828523.3857065.md]]"
tags: [llm-serving, heterogeneous-inference, cpu-gpu-offloading, kv-cache, intel-amx, moe, tensor-parallelism]
updated: 2026-11-29
---

# Chorus：面向长度偏斜解码的 GPU–CPU 协同 LLM 服务系统

> **原题**：Chorus: GPU–CPU Cooperative LLM Serving for Length-Skewed Decode

## 核心问题与洞察

在线 LLM 推理工作负载在请求长度上存在显著偏斜：绝大多数请求为短请求，仅少数长尾请求拥有较长上下文或长推理输出（§1, §2, 图 1）。由于长请求需要在大量 Decode 步中持续占用庞大的 [[KV-Cache]]（例如 BF16 精度下 Qwen3-32B 的 16K 上下文即占 4 GB），它们会长时间钉住 GPU HBM 容量，在 HBM 带宽尚未饱和时就迫使系统触发高水位限流（capacity-starved），挤压短请求的准入与批处理空间（§2, 图 2）。

与此同时，生产级 GPU 推理集群中存在大量闲置的宿主机 CPU 与 DDR5 内存资源——在包含 5,800 台 8-GPU 服务器的线上集群追踪中，CPU 利用率长期处于 6%–10%，单台服务器内存容量可达单张 H20 GPU 的 8 倍（§2, 图 3a）——且现代 Intel Xeon 处理器配备了面向矩阵乘的 AMX（Advanced Matrix Extensions）单元。然而，既有的两类 CPU 辅助方案均无法胜任在线长请求卸载（§2, 表 1）：
- **内存分层卸载（Memory-tier offload）**（如 `FlexGen`、`Pie`）：仅将 CPU DRAM 用作被动容量层，无法提供 Decode 算力，频繁搬运状态反使 PCIe 成为瓶颈。
- **算子级卸载（Operator offload）**（如 `NEO`、`KTransformers`、`LIA`）：在每一步 Decode 中于 CPU 和 GPU 间切分 Attention 或 MoE 专家，引入了每 Token 步的同步依赖；实测表明，在专家卸载场景下 GPU 等待 CPU 的 $p_{99}$ 停顿可达 GPU 专家执行时间的 196.3%–215.9%（§2, 图 3b），直接导致在线 TPOT SLO 崩溃。

**核心洞察**：**长请求 Decode 的主导成本是持久的 KV-Cache 驻留时间而非单步计算量，因此应采用「请求级、仅 Decode 阶段、至多一次边界跨越」的异构分工**——将对延迟最敏感的 Prefill 与短请求 Decode 留在 GPU，仅在 GPU 显存受压且 CPU 侧具备安全余量时，将精选长请求的剩余 Decode 状态一次性整请求迁移至分布式 AMX CPU 组独立完成并立即释放 GPU KV 页，从而彻底将 CPU 从 GPU 每 Token 关键路径中移除，同时依靠跨节点张量并行（TP）聚合 DDR5 带宽与 AMX 算力满足交互式 TPOT 要求（§1, §3.3, §4.1）。

---

## 核心设计

基于对 Intel Xeon Granite Rapids（GNR）与 H20/B200 的算子级对比剖析（§3, 表 2–3, 图 4），作者识别出单节点 CPU 解码过慢（DeepSeek-R1 单步外推约 132 ms/token）、核内 AVX-512（Pack-KV 与 Softmax 占 55.4% 时长且阻塞 AMX）与跨核规约（200 µs 占 Attention 29.5%）导致 Attention 慢于 GPU 11–12.8 倍等瓶颈，并围绕三项挑战构建了 **Chorus** 系统（§4, 图 5）：

### 1. 系统架构与一次性请求级卸载工作流（§4.1, 图 5）
- **四类组件**：`Global Scheduler`（全局调度器，追踪 GPU KV 压力、排队、AMX 负载与近期 TPOT）、`Prefill GPU Groups`、`Decode GPU Groups`（默认 Decode 路径，服务所有短请求）与 `Decode AMX Groups`（多机 CPU 组，独立执行卸载后的长请求 Decode）。
- **双卸载入口与单向迁移**：所有请求均在 Prefill GPU 组完成 Prefill；随后可通过两条路径进入 AMX 组：（1）**Prefill 后直路由**（step 2），当 Decode GPU 显存高占用、请求 KV 较长且 AMX 组有配额时直接卸载；（2）**Decode 中途卸载**（step 4），当活跃请求 KV 随生成不断增长且 Decode GPU 触发高水位时，通过 `Mooncake` over RDMA 一次性迁移其 KV Cache 与采样状态并释放 GPU KV 页。请求至多跨越一次 GPU–CPU 边界，不回迁 GPU，避免卸载抖动。

### 2. 压力感知与 TPOT 保障的自适应卸载策略（§4.2, 算法 1）
Chorus 摒弃静态长度阈值，在 Decode GPU 达到 KV 显存高水位时才触发卸载（算法 1）：
- **TPOT 安全配额动态估算**：针对目标 AMX 组 $A$，调度器按批大小与上下文长度区间滑动统计近期尾部 TPOT，取仍满足 TPOT 目标的最大批大小作为 $B_{\mathrm{safe}}$，计算剩余安全配额 $q = \max(0, B_{\mathrm{safe}} - B_{\mathrm{cur}})$，并优先选择 $q > 0$ 且近期尾 TPOT 最低的 AMX 组。
- **KV 收益最大化排序**：将待进入或驻留于 Decode GPU 的候选集 $Q = Q_{\mathrm{pf}} \cup Q_{\mathrm{dec}}$ 按当前 KV Token 数 $L_{\mathrm{kv}}(r)$ 降序排列，结合最小长度下限 $L_{\min}$ 设定动态阈值 $\tau = \max(L_{\min}, L_{(k)})$（其中 $k = \min(q, |Q|)$），优先卸载（或规避分配）占用 GPU HBM 最多的长请求。

### 3. 分布式 AMX 解码与 SLO 感知的 TP/DP 拓扑选择（§4.3）
- **跨节点张量并行（TP）**：每个 Decode AMX 组由 $N$ 台 AMX 服务器组成，对注意力头、线性投影、稠密 MLP 与 MoE 专家进行 TP 切分（MoE 层约 91% 核内耗时可并行化），每层仅执行两次 AllReduce 同步隐状态；迁移时每台节点仅接收自身分片对应的 KV 头以削减带宽开销。
- **离线 TP/DP 布局寻优**：给定 $P$ 台 AMX 服务器，形成 $\lfloor P/N \rfloor$ 个数据并行（DP）组。Chorus 离线测量不同 $(N, \text{context}, \text{batch})$ 下的 TPOT 表现，剔除超出 TPOT 目标的过窄配置，并在满足 SLO 的可行域内选择聚合吞吐最高的 TP/DP 划分（以初始 TPOT 安全包络作为在线配额 $B_{\mathrm{safe}}$ 的初值）。

### 4. 面向卸载工作负载的 AMX 路径专项优化（§4.4）
针对卸载后形成的「小批大小、混合长度、长缓存前缀」工作负载，Chorus 引入三项底层优化（基于 [[SGLang]]、PyTorch Distributed、`UCC`/`UCX` 与 `Mooncake` 实现约 1.6 万行代码，§5）：
1. **自适应空分复用注意力（Adaptive SDM，图 6）**：为避免静态 SDM 因按请求均分切块造成的长前缀拖尾（straggler）以及 TDM 的批内串行化，按各请求缓存前缀长度比例分配全局切分块数 $s_i = \lceil L_i / N_b \rceil$，并通过在线 Softmax 归并部分输出与对数和指数统计量（log-sum-exp），平衡各核负载且无需实例化完整注意力矩阵。
2. **受保护的路由/共享专家融合（Guarded Routed/Shared Expert Fusion）**：将少量 Token 触发的离散路由专家与共享专家重映射到紧凑的局部专家空间并填充至 AMX 友好的 `BLOCK_M` 分组，以 batch-reduce GEMM 融合 SiLU 门控、路由权重乘与跨专家累加；同时通过离线标定的拐点批大小（crossover batch size）实施保护，批增大后自动回退至分离核以利用更高并行度。
3. **AVX 加速的分块流水化 AllReduce（ACAR，图 7）**：针对 TP 每层关键路径上的小消息隐状态同步，利用单边 RDMA Write 传输 AllGather 数据块，并在分块到达时立即流水化触发 AVX 向量化规约，避免 `UCC` SRA 算法的两阶段通信轮次以及 AR 算法的串行等待。

---

## 关键证据

论文在配备两台 8-H20 GPU 服务器（2P+1D 服务 Qwen3-32B；8P+8D 服务 GLM-4.5 与 DeepSeek-R1）及八台 120 核 Intel Xeon 6979P AMX 服务器（每台保留 20% 核心后以 96 核参与解码，768 GB DDR5，RoCE v2 200 Gbps DPU 互联）的测试平台上，回放 **ServeGen** 与加倍输出长度的 **AzureLLM** 生产衍生负载，设定动态 TTFT 目标 $\min(\max(0.5, L/512), 10)\text{ s}$ 与 TPOT 目标 **75 ms**（§6.1），核心实证结果如下：

| 评估维度 | 对比对象 / 条件 | 关键量化结果 | 关键出处 |
| :--- | :--- | :--- | :--- |
| **端到端 SLO 达标 Goodput** | 对比 `SGLang`（纯 GPU） | 六组模型/负载均最高，峰值 Goodput 提升 **1.07–1.26×**（平均 **1.17×**；如 DeepSeek-R1 在 AzureLLM 从 397.3 升至 470.4 tok/s）；在 Chorus 峰值负载点因 `SGLang` 发生 TTFT 崩溃（平均 TTFT 超 116–230 s），同负载下 Chorus 达其 **1.3–11.4×** | §6.2, 图 8–9 |
| **端到端对比 CPU 卸载基线** | 对比 `NEO`（Qwen3-32B）与 `KTransformers`（MoE） | 峰值 Goodput 较 `NEO` 高 **23.6%**（ServeGen）与 **67.5%**（AzureLLM）；较 `KTransformers` 最高提升 **89.7%–428.5%**（可达 **4.3×**），因二者的步内 CPU 同步导致高负载下 $\mathrm{TPOT}_{P95}$ 严重超标（如 `NEO` 达 5.65 s，`KTransformers` 在 DeepSeek-R1 最低已达 89.4–120.8 ms） | §6.2, 图 8–9 |
| **TPOT 感知准入控制** | GLM-4.5（0.6 RPS, $L_{\min}=4\text{K}$）对比固定配额 | 自适应策略达 **74.7 tok/s**（平均 BS=5.0），$\mathrm{TPOT}_{P99}=68.7\text{ ms}$ 实现 **0% 违约**，吞吐为保守固定上限（Policy C, 45.1 tok/s）的 **1.7×**；激进固定上限（Policy B）虽达 90.2 tok/s 但 $\mathrm{TPOT}_{P95}$ 升至 98.2 ms（6.6% 违约） | §6.3, 图 11 |
| **分布式 AMX 微基准** | 4K–24K 上下文，BS 扩展 | BS=1 时上下文从 4K 增至 24K 仅增 TPOT 8%–25%（Qwen3-32B: 30.3→32.8 ms；GLM-4.5: 35.7→39.0 ms；DeepSeek-R1: 32.1→40.1 ms）；24K 下 BS=4 均满足 75 ms 目标（45.1 / 68.1 / 73.2 ms），MoE 模型受离散专家访存影响安全批上限小于稠密模型 | §6.4, 图 10 |
| **TP/DP 拓扑权衡** | Qwen3-8B-FP8（8 节点，$\mathrm{TPOT}_{P99}\le 50\text{ ms}$） | TP=8 单副本吞吐最高但通信占比达 **32.8%–44.9%**；**TP=4, DP=2** 在并发度与通信开销间取得最优平衡，全长范围聚合吞吐最高（4K 达 643.7 tok/s，16K 达 275.2 tok/s） | §6.5, 图 12 |
| **AMX 路径单项优化** | DeepSeek-R1 混合长度/小批/8 节点通信 | **Adaptive SDM** 将混合长批 MLA 延迟从 509.8–940.0 µs 降至 221.6–329.2 µs（**1.9–3.2×** 加速，较静态 SDM/TDM 快至多 **1.5×**）；**专家融合**在 BS=1–2 降低延迟 **6.0%–17.5%**（BS=4 反转慢 3.6%–5.1%）；**ACAR** 在 5–100 KB 消息将 AllReduce 延迟从 26.5–74.9 µs 降至 11.6–67.3 µs（**1.1–2.3×** 加速） | §6.6, 图 13–15 |

---

## 隐含假设与批判性分析

1. **宿主机空闲资源与独立 AMX 池部署的假设**：测试中 Chorus 使用了 **8 台独立的 Granite Rapids AMX 服务器**作为专用 CPU 池（屏蔽其板载 GPU，每台开放 96 核与 768 GB DDR5 并配 200 Gbps DPU），而生产中 GPU 服务器的随附 CPU（如文中 GPU 测试机配备的是不支持同等高带宽/最新指令集的 Xeon 8469 + DDR4）在代际、通道数与跨机 RDMA 网络上未必与实验中的 GNR 池一致（§6.1）。这意味着利用旧代 GPU 节点本地宿主机 CPU 组成分布式 AMX 组时，其 TPOT 安全包络与可行 TP 宽度可能明显收窄。
2. **精度不对等与长上下文精度验证缺失**：评估中 GPU 路径统一运行 **BF16**，而 AMX 路径采用 SGLang CPU 最快低精度格式（Qwen3-32B 用 **FP8**，GLM-4.5 与 DeepSeek-R1 用 **INT8**，§6.1）。虽然这是业内 CPU 推理常见做法，但长请求与短请求分走不同数值精度路径，论文未评估长尾复杂推理任务在跨设备精度切换后生成质量（如推理准确率、长程一致性）是否出现偏差，也未对比 GPU 在同样 FP8/INT8 量化下释放出的 HBM 收益（直接量化同样可缩小 KV 与权重占用）。
3. **一次性卸载不可逆与冷启动迁移成本的边界**：设计明确放弃将已卸载请求迁回 GPU（§4.1），在长请求完成前若 GPU 负载骤降，该请求仍以相对较高的 CPU TPOT（约 30–73 ms）运行，且跨节点 RDMA 迁移大 KV Cache（如 24K 上下文的百亿级模型）本身的传输耗时与短时带宽竞争在突发重尾到达时对首步卸载后延迟的影响未单独量化拆解。
4. **多租户干扰与通用性边界**：MoE 模型在 AMX 上的安全批大小极小（24K 上下文下 DeepSeek-R1 在 BS=5 即超 75 ms，§6.4），意味着当大量极长请求并发突增时，即便 8 台高端 Xeon GNR 构成的 CPU 池也可能很快耗尽配额，系统仍会退化为 GPU 侧排队；此外，测试仅关闭板载 GPU 并预留 20% 核心模拟共存（§6.1），尚未在 GPU 侧同时发生高强度 Prefill/Decode 宿主调度开销或其它宿主机混部服务争抢 LLC/DDR5 带宽的场景下验证尾延迟稳定性。

---

## 关联脉络

- **[[LLM-Serving]] 与 [[Disaggregated-Serving]]**：与 `DistServe`、`Splitwise`、`Mooncake` 等聚焦 GPU 内部 Prefill–Decode 分离的工作，以及 `CascadeInfer`、`Dual-Pool` 等采用独立 GPU 池隔离长短请求的工作相比，Chorus 将长请求 Decode 的隔离边界进一步拓展至**异构 CPU 资源池**，利用 `Mooncake` 实现跨异构后端的状态迁移，避免为长驻留 KV 预留昂贵 GPU HBM（§2, §7）。
- **[[Heterogeneous-Inference]]（异构 CPU–GPU 推理）**：本文通过严谨剖析划清了算子级卸载（`NEO`、`KTransformers`、`MoE-Lightning`、`LIA`）与内存分层卸载（`FlexGen`、`Pie`）的本质局限——前者受困于每步同步停顿，后者受困于 PCIe 往返带宽——确立了**请求级一次性整请求迁移**的新范式（§2, §7）。
- **[[KV-Cache]] 内存管理与 [[Intel-AMX]] 内核优化**：从架构上把 KV 容量问题重定义为「驻留时间 × 容量」的乘积问题（式 1），并借助 Adaptive SDM（面向 GQA/MLA 长前缀与混合批）、受保护的 MoE 专家融合与面向 [[RDMA]] 的 `ACAR` 集合通信，将 [[SGLang]] 与 `UCC` 的 CPU 分布式解码推入交互式 TPOT 可用区间（§3, §4.4, §5）。
