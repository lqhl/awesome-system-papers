---
type: paper
title: BLASST：基于 softmax 阈值的动态分块注意力稀疏
full_title: "BLASST: Dynamic Blocked Attention Sparsity via Softmax Thresholding"
venue: MLSys
year: 2026
source_pdf: "[[d82c8d1619ad8176d665453cfb2e55f0.pdf]]"
source_md: "[[d82c8d1619ad8176d665453cfb2e55f0.md]]"
tags: [sparse-attention, long-context-inference, flash-attention, kernel-optimization, llm-serving, softmax-thresholding]
updated: 2026-11-30
---

# BLASST：基于 softmax 阈值的动态分块注意力稀疏

> **原题**：BLASST: Dynamic Blocked Attention Sparsity via Softmax Thresholding

## 核心问题与洞察

长上下文推理把注意力推到性能主路径上：`O(n^2)` 的计算与访存让 128K 甚至 1M 上下文难以承受，FlashAttention 系列虽优化了 tiling 与算子融合，但仍然算完整注意力矩阵（§1）。稀疏注意力因此成为自然方向，作者指出现有三类做法各有硬伤（§2.1、§2.2）：

1. **需要额外预计算**：MInference、XAttention 要先跑一遍昂贵的 pass 来定位重要块，这部分开销经常吃掉理论加速；静态稀疏模式（StreamingLLM 式）虽免预计算，但在不同任务、不同上下文长度下表现僵硬。
2. **依赖代理分数**：用累积注意力权重或 QK 相似度做重要性估计，估计不准就会漏掉关键 token 交互。
3. **只覆盖 prefill 或只覆盖 decode**：缺少端到端的统一方案。作者把 SpargeAttention 视为最近的对手，并列出三点差异：BLASST 同时优化 prefill 与 decode、跳过判断零额外开销（SpargeAttention 有独立预测步骤）、decode 侧还省掉 Value 加载。

**关键洞察**：FlashAttention 的分块 online softmax 已经在维护**行最大值**（running max），这个数字每处理一个 block 都存在且无需额外计算。若某个 block 的局部最大值比当前 running max 低超过阈值（即 `block max − running max < ln(λ)`），该块经 softmax 归一化后的贡献必然可忽略。于是**跳块判据可以只用已经算完的信息构造**，不需要任何代理分数或预计算（§3.1.1，图 1）。

这一判据只加一次比较，却能同时砍掉三类开销（算法 1 第 7 行）：`exp` 及其伴随的乘法/加法指令与 rowsum 归约（CUDA core）、`P·V` 矩阵乘（Tensor core）、以及从 HBM 载入 Value block。前两项在 compute-bound 的 prefill 上是主要收益，第三项在 memory-bound 的 decode 上是主要收益——同一个判据在两种负载上命中了不同的瓶颈资源，这正是「统一方案」得以成立的原因。

## 核心设计

### 1. 剪枝判据与算法改动（§3.1.2，算法 1）

在标准 FlashAttention 前向中插入两步：先算 block 局部行最大值，再与 running max 比较；不满足条件就 `continue`。为保证数值稳定，running max 的更新与 rescale（`l_i`、`O_i` 按 `exp(m_old − m_new)` 缩放）保持不变，只在跳过的块上省掉后续工作。作者明确写了这个判据的三步近似链条：理想重要性是相对**全局最大值**，但全局最大值实时求出太贵，于是用 running max 作为可控代理，再把 token 级比较降级为 block 级比较。由于 running max 单调不减，判据相对真实全局最大值是偏保守的——不会误跳，代价是收益依赖高分块出现得早不早。

### 2. 阈值标定：λ = a/L（§3.2，算法 2，图 2）

作者先在 Llama-3.1-8B 上测 RULER 的难子集（NIAH MULTI、VT、FWE），上下文 8K–64K，得到两条实证结论：

- **精度损失由稀疏率决定，而非数据集或序列长度**：所有曲线在 60–70% 稀疏率以内基本平稳，之后陡降（图 2 左）。
- **固定阈值不可用**：要达到 75% 稀疏率，8K 上下文需要 λ 约 1e-4，64K 只需要约 1e-5（图 2 右）。

因此应当**固定稀疏率、让阈值随长度自适应**。算法 2 的流程是：对若干标定长度 `L_k`，在候选阈值集合 Λ 中挑出使实测稀疏率最接近目标 S 的 `λ_best`（误差超过容忍度 δ 就丢弃该点），再对 `(1/L_k, λ_best)` 做线性回归得到斜率 `a`，得到 `λ(L) = a/L`。作者给出的理论直觉是：注意力按行归一化后总和为 1，序列越长每个 token 的平均分数越低，阈值理应同比例缩小。实作上从 RULER 采样约 1000 条序列，覆盖 4K/8K/16K/32K/64K。

### 3. 双 kernel：prefill 省算力，decode 省带宽（§4，图 3、图 4）

跳块判断的实现只需三条指令：按线程设置谓词、用 `VOTE` 让一个 warp 内所有线程确认、由每 warp 一个线程向 shared memory 发一次 `ATOMIC` 完成 warpgroup 级协调，作者称这些指令被隐藏在既有操作之后。

- **Prefill kernel**：compute-bound，因此保留 QK^T（BMM1）照算——只有算完分数才知道该不该跳——但跳过 softmax 与 BMM2。Value 块**仍然从 HBM 加载**，作者给了三条理由：prefill 不是带宽瓶颈、预取流水线依赖可预测的访存模式、条件加载的延迟会超过省下的收益。效果是把 4 个 loop 迭代的调度从 18 个时间单位压到 14（50% 稀疏率示例）。
- **Decode kernel**：memory-bound，所以核心是**跳掉 V tile 的 HBM 加载**，同时省 BMM2，让其他 TMA 流水级未完成的加载更快结清；示例中 V 加载总时长从 30 个时间单位降到 23。对 MLA 这类即使 decode 也偏 compute-bound 的变体，额外再跳过 softmax。

### 4. 稀疏感知训练（§3.3，图 6）

把同一个阈值判据放进微调前向：被跳过的块在反向里天然没有梯度，模型因此被推着把重要信息集中到能通过阈值检验的块里。无需改架构或加辅助 loss，训练课程沿用 ProLong 的做法。这是纯推理优化的「自然延伸」，不是部署前提。

## 关键证据

测量对象是 `flashinfer` 集成的自研 kernel，加速比一律对照 FlashAttention-3 BF16 基线；硬件为 B200（Blackwell）与 H200（Hopper）（§5.3，表 4，图 5）。

1. **近无损区间**：约 50% 稀疏率下 B200 上 prefill 约 1.24×、decode 约 1.23×；升到约 70% 稀疏率时两者都到约 1.40×。H200 上 prefill 在 74.7% 稀疏率下最高 1.62×；摘要口径下 decode 在 73.2% 稀疏率下为 1.48×（H200/B200 这代 "modern GPUs"）。
2. **零稀疏率无惩罚**：0% 时相对基线 0.99–1.03×，说明判据本身的常驻开销可以忽略——这是「drop-in」主张的核心证据。
3. **精度对比（表 1、表 2）**：Llama-3.1-8B 上 BLASST 的 RULER 平均 92.87、LongBench 31.8，dense 基线是 93.21 / 31.4，即长文档任务上基本持平而 LongBench 略高；同为 prefill 稀疏方法的 MInference 只有 84.15（RULER）、FlexPrefill 87.72。
4. **decode 侧（表 3）**：Qwen3-8B 在约 50% 稀疏率下 MATH500 96.23 对 dense 95.87、AIME 2024 76.50 对 75.00，作者归因为「长上下文里信息本就稀疏，剪掉低分块等于隐式去噪」。作为参照，KV 压缩路线代表 RocketKV 是 RULER 87.89 / LongBench 30.60。
5. **标定的价值（表 5）**：目标 50% 稀疏率时，用固定阈值实测稀疏率在 4K–64K 之间从 23% 漂到 75%，完全不可部署；改用 `λ = a/L` 后平均误差仅 1.2%。
6. **极长序列（表 7）**：Qwen3-Coder-30B 在 200K 上下文、RepoQA 上 prefill 稀疏率约 58% 且精度下降很小。
7. **稀疏感知训练（图 6）**：在 50–75% 目标区间内，训练时启用稀疏相比训练后再套稀疏，精度退化幅度最多缩小到原来的约 1/1.7（论文表述为 1.7× 改善）。
8. **失效/边界区间**：tile row 重排的实验（图 8）呈数据集依赖——VT 上几乎无差异、FWE 上有可见提升；与 XAttention 在高稀疏率（70–90%）对比时 BLASST 退化更平缓（图 9），但论文没有给出反向证据，即没有哪个区间 BLASST 明显劣于对手。

## 隐含假设与批判性分析

1. **「约 50% 稀疏率换来 1.24×」暴露了 skip 的收益杠杆偏低。** prefill 必须算完 QK^T 才知道该不该跳，因此 BMM1 全程无法省；剩下的 softmax 与 BMM2 只占注意力时间的一部分。稀疏率翻倍（50%→70%）加速比才从 1.24× 涨到 1.40×，说明这条路径的上限被「必须算满 QK^T」锁住，稀疏率再往上（论文自己也只做到 74.7%）不会线性兑换成延迟。

2. **加速比只在 kernel 级、并且在窄配置下测得。** 表 4 的配置是 batch 148、序列 32K、128 head dim，prefill 取 1 Q head / 1 KV head、decode 取 32 Q head / 4 KV head。这既不是 agentic 交互式编码的低 batch 场景，也没有给出端到端 TTFT/TPOT 或吞吐数字。而 decode 收益的主要来源是省 V 加载，在真实 serving 中 V 读取常被 batch 内多请求共享或已被前缀缓存改写，kernel 级的 1.23× 未必传导到系统级。

3. **精度结论被采样策略削弱。** 推理类基准（MATH500、AIME 2024、GPQA、LiveCodeBench）用 temperature 0.6 / top-p 0.95，每题采 10 个样本、AIME 采 20 个，再报 best-of-N（多数投票或自洽）。在这个噪声水平下，96.23 对 95.87、76.50 对 75.00 这类差距不足以支撑「偶尔超过 dense」的解释；把增益归因为「隐式去噪」也缺少针对性的对照实验（例如固定采样种子只改稀疏率）。

4. **标定常数 `a` 的可迁移性没有验证。** 标定流程与 `λ = a/L` 的关系式全部在 Llama-3.1-8B 与 RULER 的难子集上拟合，标定数据也来自 RULER（约 1000 条，4K–64K），但最终被用到 LongBench、MATH500、RepoQA（16K/200K）。论文没有报告换模型（Qwen3-8B、Qwen3-Coder-30B）时 `a` 需要重新拟合的程度，也没有说明 200K 这种超出标定区间的外推误差。换句话说，「自动标定」仍是一次按模型、按数据集的离线调参，不是免调参。

5. **跳块决策的粒度与 warp 一致性被隐藏了。** 判据由 `VOTE` + `ATOMIC` 协调到一个 warpgroup 的共识，因此片内实际可得的稀疏率被取整到最粗的判断单元：attention 分布在一个 block 内部分化时，只要 block max 够高就整块保留。图 7 显示层间/头间稀疏率差异极大，而实现只允许全局单一 λ，等于放弃了对这种异构性做 per-head 细化的机会——论文把「自动适配异构性」当作优点，但实际是「统一阈值 + 粗粒度取整」的折中。

6. **它减少的是算力与带宽，不是显存占用。** 整篇方法不驱逐、不压缩 KV cache，200K 上下文下 KV cache 容量与 dense 完全相同。因此它缓解的是「算得慢」，不是「放不下」；与 RocketKV 这类 KV 压缩方法组合（表 6）时二者确实正交，但也说明单独部署 BLASST 无法解决长上下文服务的内存容量约束。

## 关联脉络

- **与 [[Sparse-Attention]] 的定位差异**：概念页记录的主流路线是「先用某种分数选出重要块」，BLASST 反过来把判据建在 online softmax 已经算出的 running max 上，属于**零预计算、零代理分数**这一类，为「稀疏判据本身必须便宜」提供了一个干净的实证点。
- **对 [[FlashAttention]] 的依赖关系**：方法完全寄生在 FlashAttention 的分块 online softmax 与 warp specialization 调度上（图 3、图 4 直接对比了 FA 与 BLASST 的流水），可以看作 FA kernel 的一个可选扩展而非替代，这也解释了为什么 0% 稀疏率时几乎无开销。
- **收敛进 [[Long-Context-Inference]] 的成本结构**：它把长上下文的瓶颈明确切分为 prefill 的算力与 decode 的 HBM 带宽，并针对两者写了不同的 kernel，与 [[KV-Cache]] 压缩路线形成互补（前者省算，后者省存）。
- **评测落点**：长上下文精度全部依托 [[RULER]] 与其难子集，与 [[LLM-Serving]] 语境下的推理类基准（MATH500、AIME、GPQA）分开报告，这种「长文任务 + 推理任务」双轨评测值得其他稀疏注意力工作沿用。
- **同批次对照**：[[Event-Tensor-MLSys26]] 走的是另一条降开销路径——把多个算子融成单个 megakernel 以消除 launch gap；两者都在 kernel 层削开销，但 BLASST 削的是**块级冗余计算与访存**，互补而非竞争。
- **概念归属**：本页的「跳过判据要能用已算出的统计量」这一原则，与 [[ML-Compilers-and-Kernels]] 里讨论的「让编译器/运行时复用已有中间量以避免额外 pass」是同一思路在注意力层的体现。
