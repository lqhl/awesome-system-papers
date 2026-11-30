---
type: paper
title: HACK：面向分离式 LLM 推理的 KV Cache 同态压缩加速
full_title: "HACK: Homomorphic Acceleration via Compression of the Key-Value Cache for Disaggregated LLM Inference"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857108.pdf]]"
source_md: "[[3828523.3857108.md]]"
tags: [llm-serving, disaggregated-serving, kv-cache, quantization, attention-kernel]
updated: 2026-11-29
---

# HACK：面向分离式 LLM 推理的 KV Cache 同态压缩加速

> **原题**：HACK: Homomorphic Acceleration via Compression of the Key-Value Cache for Disaggregated LLM Inference

## 核心问题与洞察

分离式（disaggregated）LLM 推理将计算密集的 prefill 阶段与访存密集的 decode 阶段解耦：prefill 部署在廉价、算力导向的低端 GPU（如 A10G、V100、T4、L4）上，decode 部署在大显存高端 GPU（如 A100）上，从而在保持高吞吐的同时降低成本（§1）。然而，这一架构引入了跨节点 KV Cache 传输瓶颈，且低端云实例往往缺少高速互联（如 AWS V100 实例仅 10 Gbps、A10G/L4/T4 仅 40–50 Gbps，远低于 A100 的 400 Gbps，表 2）。

作者在 §2 中量化了分离式推理与现有 KV 量化方案的双重痛点：

1. **网络传输、计算与显存三重开销（§2.1、观察 1、图 1）**：在 Llama-3.1 70B 等模型上，KV 传输最高占 JCT 的 **42.2%**（V100 10 Gbps；40–50 Gbps 实例占 19.1%–23.5%），prefill 与 decode 计算最高分别占 JCT 的 **45.6%** 与 **84.3%**，decode 端峰值显存占用高达 **93.7%**（表 5）。即使采用计算-通信流水线重叠，当通信耗时远超 prefill（如 V100，RPS 从 0.06 增至 0.18 时通信占比从 21.4% 升至 39.2%）或 decode 显存不足被迫先将 KV 暂存至 prefill CPU 内存时，流水线同样失效（图 1d）。
2. **「存储压缩、计算反量化」范式的周期性惩罚（§2.2、观察 2、图 2–4）**：以 CacheGen 和 KVQuant 为代表的现有 KV 量化方案虽能将 KV 压缩约 86%（精度保持约 98%）并大幅降低传输时间，但它们属于**仅面向存储的量化**（storage-only quantization）——每个 decode 迭代仍需将全部历史 token 的 KV 反量化回 BF16 后再执行注意力矩阵乘。这不仅无法减少注意力计算量，反而在每次迭代引入高达 **17.2%–37.9%** JCT 的反量化开销（非 V100 实例上平均达 26.4%–37.9%）。
3. **低精度浮点格式（FP4/6/8）的两难（§1、§7）**：A10G、V100、T4、A100 等大量存量 GPU 缺乏原生 FP4/FP6/FP8 Tensor Core；即便在 Hopper/Blackwell 等新卡上，FP4/6/8 相对 FP16 最多仅压缩约 4×（约 75% 压缩率），传输字节数仍是 INT2 的 2–4 倍。

**核心洞察**：KV Cache 的格式应当服务于张量的**全生命周期**，而非单一阶段（§1、§7）。既然分离式推理天然要求对 KV 进行压缩传输，就应该让 KV 从 prefill 生成、网络传输、decode 缓存到注意力矩阵乘全程保持高度压缩的非对称 INT2 形态，通过**同态量化（homomorphic quantization）**直接在压缩域完成矩阵乘，并在算子 epilogue 用与序列长度加头维度之和呈线性关系的轻量级修正替代逐元素反量化，从而一次性同时削减网络传输、HBM 访存、显存容量与注意力计算开销。

## 核心设计

HACK（图 5）集成于 [[vLLM]] 与 FlashAttention-2，由全生命周期精度编排、同态矩阵乘公式、两项免开销优化及融合 Triton 内核组成（§4–§5）：

### 1. 全生命周期非对称位宽配置（§4.1、表 1）
- **KV 采用非对称 INT2 量化**：在 prefill 阶段生成 $K, V$ 后立即量化为 INT2 编码 $K', V'$ 并记录每个分块（partition）的最小值 $m$ 与缩放因子 $s$（BF16），随后直接以 INT2 + 元数据形式通过 NCCL 传输并常驻 decode 端 KV Cache。
- **临时张量 $Q, P$ 采用 INT8 量化**：Query ($Q$) 与 softmax 输出的概率矩阵 ($P$) 在当前注意力计算后即被丢弃，无需持久存储或跨节点传输，因此采用 INT8 量化以兼顾精度并匹配 GPU INT8 Tensor Core。
- **权重与其余激活保持 BF16**：避免破坏模型主体数值精度。

### 2. 面向矩阵乘的同态量化与分块（§4.2–§4.3、式 4、图 6–7）
- **非对称随机舍入量化**：将矩阵内维度划分为长度为 $\Pi$（16 的倍数，默认 $\Pi=64$）的分区。在每个分区内计算 $m_i = \min$、$s_i = (\max_i - m_i)/(2^2 - 1)$，并采用随机舍入（stochastic rounding）$x' = \mathrm{round}((x - m_i)/s_i)$ 降低低位宽偏差。
- **同态展开（式 4）**：利用 $a_{iz} \approx s_{a_i} a'_{iz} + m_{a_i}$ 与 $b_{zj} \approx s_{b_j} b'_{zj} + m_{b_j}$，矩阵乘 $C = AB$ 可在量化域展开为：
  $$\sum_z a_{iz} b_{zj} \approx s_{a_i} s_{b_j} \sum_z a'_{iz} b'_{zj} + m_{b_j} s_{a_i} \sum_z a'_{iz} + m_{a_i} s_{b_j} \sum_z b'_{zj} + Z m_{a_i} m_{b_j}$$
  其中核心的 $\sum_z a'_{iz} b'_{zj}$ 直接由 INT8 Tensor Core 加速完成；若内维度包含多个分区，则分块执行式（4）后累加（图 6b）。
- **注意力维度映射（图 7）**：对于 $Q K^T$，内维度为固定的头维度 $d_h$（典型值 128），因此沿 $d_h$ 划分分区；对于 $P V$，内维度为随 decode 增长的序列长度 $L_{KV}$，因此沿 $L_{KV}$ 划分分区。

### 3. 两项关键开销消除优化（§4.3、图 8）
若在每次 decode 迭代（$M = L_Q = 1$）直接执行式（4），epilogue 近似计算复杂度为 $10(d_h + L_{KV}) + 2 d_h L_{KV}$，其中 $\sum_z b'_{zj}$ 仍会带来与 $d_h L_{KV}$ 成正比的逐元素累加开销。HACK 引入两项结构优化：

- **累加消除（Summation Elimination, SE）**：历史 token 的 $K'$ 与 $V'$ 分区固定后，其整数和 $\sum_z b'_{zj}$ 在后续迭代中完全不变。HACK 在生成时预计算并缓存该分区和——对于 $b$-bit 量化与分区大小 $\Pi$，每分区和最多需 $b + \lceil \log_2 \Pi \rceil$ bit（如 $b=2, \Pi=64$ 仅需 8 bit；$\Pi=128$ 需 9 bit，为满足 GPU 内存对齐采用 INT16，§5）。该额外存储仅占 GPU 显存的 **2.2%–2.7%**（§6.4），却将 decode 步的 epilogue 开销压缩至 **$10(d_h + L_{KV})$**，当 $L_{KV} > 31$ 时比常规逐元素反量化（$4 d_h L_{KV}$）低一个数量级以上。
- **末块重量化消除（Requantization Elimination, RQE，图 8）**：由于 $K$ 沿固定 $d_h$ 分区，新生成 token 的 $K$ 自成完整分区，不会改变历史 $[\min, \max]$；但 $V$ 沿序列维度 $L_{KV}$ 分区，若末尾块 token 数不足 $\Pi$，新 token 的 $V$ 可能超出当前范围并迫使整列旧值反量化后再重量化，既增延迟又累积误差。HACK 将 $V$ 未满 $\Pi$ 的最后一个块（至多 $\Pi - 1$ 个 token）单独保存在一个小型 BF16 缓冲区（仅占 GPU 显存 **0.24%–0.51%**，§6.4），直接以 BF16 计算末块 $P V$；仅当凑满 $\Pi$ 个 token 时才一次性量化为 INT2 并移入量化 KV Cache。

### 4. 融合 Triton 内核与显存管理（§5）
- 基于 OpenAI Triton 修改 FlashAttention-2 并接入 [[vLLM]]（补全了 DistServe/Splitwise 的以太网传输支持），实现 `attn_prefill` 与 `attn_decode` 两个融合内核：将 QKV 生成、量化、$K'/V'$ 拼接及同态注意力计算融为一体。
- 由于 Triton 当前最低支持 INT8 计算，内核在读取 2-bit KV 后于**片上高速内存（on-chip memory）**中将其解包拓宽为 INT8 再送入 Tensor Core，避免在全局 HBM 上放大带宽开销。

## 关键证据

作者在 AWS 异构集群（decode 采用 2 台 `p4de.24xlarge` 16× A100，400 Gbps；prefill 分别评测 A10G 40 Gbps、V100 10 Gbps、T4 50 Gbps、L4 40 Gbps 及 A100，表 2）上，使用 6 个模型（Mistral-v0.3 7B、Phi-3 14B、Qwen3 32B、Yi 34B、Llama-3.1 70B、Falcon 180B，表 3）和 6 个主数据集（IMDb、arXiv、Cocktail、HumanEval、GSM8K、RULER-128K，表 4）以及 LongBench、WikiText-2，对比了 BF16 基线及融合 Triton 反量化内核的 CacheGen、KVQuant（§6.1）：

- **端到端 JCT、TTFT、TPOT 与尾部/SLO 表现（§6.2、图 9–14、表 5）**：
  - **平均 JCT**：在 Llama-3.1 70B + Cocktail 跨 5 种 prefill GPU 上，HACK 比 BF16 基线降低 **59.3%–70.9%**（V100 10 Gbps 网络下最高达 70.9%，A100 400 Gbps 下仍达 60.5%），比 CacheGen 降低 **37.4%–48.5%**，比 KVQuant 降低 **41.7%–52.3%**（图 13）。跨 6 个模型对比，平均 JCT 最高比 KVQuant 降低 **53.5%**（Qwen3 32B）、比 CacheGen 降低 **44.8%**（Yi 34B，图 12）。
  - **TTFT 与 TPOT（图 10）**：在长上下文 arXiv 与 Cocktail 上，HACK 相比基线与存储量化方案将 TTFT 降低约 **30%–40%**、TPOT 降低约 **50%**。
  - **尾部延迟与 SLO 达成率（图 13）**：P99 JCT 相比基线降低 **65%–76%**、相比 CacheGen 降低 **42%–57%**、相比 KVQuant 降低 **47%–60%**；在 5 倍空载延迟 SLO 定义下，HACK 在所有 GPU 配置均达到 **98%** SLO 达成率（基线 57%–71%、CacheGen 76%–80%、KVQuant 72%–77%）。
  - **超长上下文（RULER-128K 与 LongBench，图 14）**：在 128K 输入上，HACK 利用 INT8 注意力将 prefill 缩短约 41%，并将 CacheGen/KVQuant 的 17–18 s 反量化降至约 2 s 近似计算，JCT 比 CacheGen/KVQuant 降低约 **44%**、比基线降低约 **50%**；在 LongBench 上比基线降低约 **57%**。
  - **Decode 显存占用（表 5）**：将峰值显存占比从基线的 65.3%–93.7% 降至 **51.4%–63.0%**（因额外存储分区和与末块 BF16 缓冲，仅比 CacheGen/KVQuant 高 0.6–2.9 个百分点）。
- **推理精度（§6.3、表 6–12）**：
  - 默认 $\Pi=64$ 相比 BF16 基线平均精度仅下降 **1.24%**（$\Pi=32$ 仅降 **0.80%**），优于 CacheGen（下降 1.85%）和 KVQuant（下降 1.94%），并在全部 34 组模型×数据集测试中均超越 CacheGen 与 KVQuant。
  - 在 Qwen3 32B 的 WikiText-2 PPL（7.9 vs. CacheGen 8.2 / KVQuant 8.3 / 基线 7.6）、arXiv ROUGE-L（79.6%）与 HumanEval pass@1/pass@10（85.3%/91.9%）上同样全面领先对比基线（表 12）。
- **消融、敏感性与扩展性（§6.4–§6.6、图 15–17、表 13–14）**：
  - 移除 SE（`HACK/SE`）在短序列上使 JCT 上升 13.8%–17.3%，在长序列上上升 **22.1%–25.9%**（128K 上升约 12%）；移除 RQE（`HACK/RQE`）在短序列上使 JCT 上升 **15.6%–21.7%** 并造成 0.14%–0.29% 精度下降。
  - 缩放 prefill-to-decode 副本比例 $p$ 从 1 到 8（图 17），基线平均 JCT 激增 **127%**，而 HACK 仅增长 **31%–43%**。
- **孤立内核微基准（§6.7、图 18）**：在 H200 上对比基于 Triton 的 BF16 FlashAttention-3 风格 decode 内核，HACK 从 HBM 搬运的数据量减少约 **7×**，全程处于计算受限（compute-bound）而非访存受限状态，128K 长度下端到端核函数延迟快约 **2×**（76 $\mu$s vs. 149 $\mu$s）。

## 隐含假设与批判性分析

1. **计算加速高度依赖 INT8 Tensor Core 与算子底层实现（§5、§7）**：虽然 INT2 传输压缩与去反量化收益适用于所有 GPU，但注意力矩阵乘加速要求硬件具备 INT8 Tensor Core。在缺乏 INT8 Tensor Core 的 V100 上，HACK 的 prefill 无法加速，导致其相对 CacheGen/KVQuant 的增益在五种卡中最小（§6.2）。此外，受限于 Triton 最低仅支持 INT8 计算（§5），当前未能直接调用 GPU 的 INT4 算力，这也在一定程度上限制了算力利用上限（作者将其列为未来 CUDA 实现方向，§7）。
2. **Min-Max 量化的异常值敏感性与精度折中（§6.5、§7、表 15）**：非对称 2-bit min-max 量化对注意力沉降（attention sink）与通道离群值敏感。虽然默认 $\Pi=64$ 通过局部化异常值取得了优于 CacheGen/KVQuant 的精度，但相对 BF16 仍有 1.24% 的平均损失；若调大至 $\Pi=128$ 虽可再降 5.1%–9.2% JCT（表 14），精度却会跌破对比基线（表 6–11）。论文在表 15 中验证了借助 $V$ 末块 BF16 缓冲保留 $k=4$ 个 sink token 或最大值可缓解粗粒度下的精度退化，但未与旋转变换类无损离群值抑制方法（如 QuaRot）做端到端对比。
3. **短序列场景下末块 BF16 缓冲区的摊销局限（§6.2、图 11）**：RQE 机制将不足 $\Pi$（默认 64）个 token 的末尾 $V$ 块保留在 BF16 执行。当输入与输出长度较短（如 IMDb 平均输出 37 token，HumanEval 输入 204/输出 139 token，表 4）时，大量计算仍落在 BF16 末块上，削弱了 INT2 压缩与 INT8 注意力的相对收益。
4. **FP4/FP6/FP8 对比基于模拟而非实卡测量（§7）**：由于实验主集群（A100/A10G 等）不支持 FP8/FP4，论文在 §7 中对 FP4/6/8 的对比采用「将 KV 转为 FP16 并将矩阵乘时间减半」的模拟方式（而非在 Blackwell/Hopper 上跑完整的分离式推理集群实验），尽管 H200 上的单内核微基准（§6.7）有力佐证了 INT2+INT8 相对 BF16 FA-3 的访存与算力优势。

## 关联脉络

- **分离式 LLM 推理与 KV 传输优化**：在 [[Disaggregated-Serving]] 范式下，HACK 延续了 [[DistServe-OSDI24]]、[[Splitwise-ISCA24]]、[[Mooncake-FAST25]] 与 `DejaVu` 对 prefill-decode 解耦与流水线调度的探索，同时针对低带宽异构云实例场景，从「压缩格式与计算合一」的角度解决了与 [[CacheGen-SIGCOMM24]]、[[KVQuant-NeurIPS24]] 等方案伴生的逐迭代反量化瓶颈。
- **压缩域/同态计算与低比特注意力内核**：HACK 将面向分布式梯度聚合的张量同态压缩 [[THC-NSDI24]] 扩展至注意力矩阵乘；与仅作用于单机推理的 W4A8/W4A4 低比特方案（如 `QServe`、`Atom`、`QuaRot`、`TurboAttention`，§8）相比，HACK 坚持「存储即计算操作数」且无需每步重建对称 INT8 码，实现了 2-bit（约 87.5% 压缩率）下的直接乘加，与 [[KV-Cache]] 驱逐（eviction）方法形成正交互补。
- **系统生态与同期工作**：HACK 直接基于 [[vLLM]] 与 [[FlashAttention]]-2 Triton 后端构建；在同届 ATC 2026 中，与聚焦多智能体或工作流级 KV 复用的 [[KVLite-ATC26]]、[[DAG-KV-ATC26]] 相比，HACK 专注于底层张量表示与注意力核函数协同，二者在算子层与调度层具有潜在结合空间。
