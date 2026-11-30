---
type: paper
title: SkipKV：选择性跳过 KV 生成与存储的推理模型加速
full_title: "SkipKV: Selective Skipping of KV Generation and Storage for Efficient Inference with Large Reasoning Models"
venue: MLSys
year: 2026
source_pdf: "[[92cc227532d17e56e07902b254dfad10.pdf]]"
source_md: "[[92cc227532d17e56e07902b254dfad10.md]]"
tags: [kv-cache, kv-eviction, chain-of-thought, reasoning-models, batch-scheduling, inference-efficiency]
updated: 2026-11-30
---

# SkipKV：选择性跳过 KV 生成与存储的推理模型加速

> **原题**：SkipKV: Selective Skipping of KV Generation and Storage for Efficient Inference with Large Reasoning Models

## 核心问题与洞察

大型推理模型（LRM）的瓶颈不在单次前向的算力，而在 CoT 长度：`DeepSeek-R1-Distill-Llama-8B` 解一道复杂数学题可能生成超过 32K token，batch size 为 10 时 KV cache 内存约为模型权重的 2.5 倍（§1）。KV 淘汰看似对症，但作者先做诊断，指出三类现成做法在 CoT 上都不成立：

- `H2O` 依累积注意力分淘汰，只看注意力大小、忽略多步推理的语义连贯性；
- `SnapKV` 在 prefill 后一次性按注意力重要性压缩，长上下文有效但 CoT 上精度明显下跌；
- `R-KV` 引入 token 级冗余评分，单 batch 下可在超过 80% 压缩率保持精度，但多 batch 下失准。

作者用一个反直觉现象重新定义了问题：**在固定 KV 预算下，token 级淘汰会让模型生成得更长而不是更短**（Observation 2，图 3 右，`R1-Qwen-7B`、batch=10、MATH-500）。原因链是逐级的：

1. 多 batch 下序列长度差异带来 padding token，padding 既占预算又扭曲注意力分布，使有效 KV 预算低于名义预算（Observation 1，图 3 左、中；MATH-500 单 batch 内 prefill 长度极差可超过 400 token）。
2. 注意力被稀释后 token 重要性估计不稳，淘汰掉的关键 token 让上下文残缺，模型靠「重新推导」补偿，于是更长（图 4 的例子：`6+12i-3i` 被切碎成 `+2i`，模型反复自检）。
3. 碎片化保留本身有害：token 级评分常留下答案的残片（如 `(6, 9)` 只剩 `(, 9)`），误导模型重新验证。

由此得出两个设计判断。**其一，淘汰粒度应上升到句子**：作者用 BERT sentence-transformer 做了句子级统计（Observation 4/5），错误回答中高相似句（PSS ≥ 0.95）比正确回答多最多 1.7 倍，非执行性思考（non-execution thoughts）在 `R1-Qwen-7B` 与 `R1-Llama-8B` 上分别多约 2.6 倍与 1.8 倍——冗余句子与空转思考正是失败的标志，可作为淘汰与抑制的信号。**其二，只做淘汰不够，还要在生成侧抑制**：既然冗长是「生成出来的」，就在解码时把隐状态往执行性思考方向推。二者合起来构成「跳过存储 + 跳过生成」。

## 核心设计

### 1. 句子级冗余打分（§4.1）

- **句子切分与句向量**：按标点/换行分隔把序列切成句段，句向量取该句范围内最后一层隐状态 `H` 的均值（式 2）。作者明确不用 sentence-transformer，因为解码期在线编码开销过大——这是一个「用便宜代理替代语义编码器」的关键取舍。
- **PSS 与冗余集**：两句余弦相似度 ≥ 阈值 `τ`（0.95–0.99）时，较早的句子 `i` 标记为冗余、较晚的 `j` 保留（式 3）。
- **与 token 分数融合**：最终淘汰分是 token 重要性（SnapKV 式观察窗口 `α` 上的注意力，GQA 下按 KV head 分组 softmax-maxpool）、token 冗余分（R-KV 式键状态相似度）与句子相似度 `λ` 的组合，`σ` 调节重要性与冗余的权重（式 6）。作者给的数量级理由是：冗余句的相似度比 token 级分数（约 0.1）高一个数量级，因此高冗余整句会先于 token 级淘汰被移除——这也是「不做 token 级精细裁剪」的正当化。

### 2. 生成空间到缓存空间的句子区间映射（§4.1，图 7）

多次压缩后，缓存下标与生成下标不再一致，必须显式维护映射 `Φ`：句子在生成空间为 `(b_gs, e_gs)`，在缓存空间为 `(b_cs, e_cs)`；淘汰前追加新句区间（式 9、10），淘汰后按存活的 token 下标把区间重新收缩（式 11），无 token 存活的句区间直接丢弃。实现为一次淘汰后重建查找表（Algorithm 1），并在每 `128` 个解码步执行一次压缩。

### 3. 自适应引导向量（§4.2）

引导向量 `V = H_E − H_O`，即执行性思考与非执行性思考平均隐状态之差，用 MATH 训练集 500 条样本构造（沿用 SEAL 的做法）。注入形式为 `H_k ← H_k + α_t·V`，插在单个层：`R1-Qwen-7B` 与 `R1-Llama-8B` 为第 20 层，`R1-Qwen-14B` 为第 35 层。与 SEAL 的固定强度不同，强度随观测到的非执行思考计数 `N_o` 递增：`α_t ← α_0 + γ·N_o`，`α_0` 取 1 或 1.25，`γ = 0.02`（§A.2）。

### 4. 批内分组压缩 padding（§4.3）

有效预算 `B' = B − Δ_pad`，而 `Δ_pad` 取决于 batch 内 prefill 长度极差。策略极简：按 prefill 长度升序排序后重新分组，使 `N_p` 与 `N_max` 接近、padding 变少、`B'` 回升。图 12 给出排序前后的批内长度分布对比。

## 关键证据

测试床为单张 `A100 40GB`；模型 `DeepSeek-R1-Distill-Qwen-7B/14B`、`R1-Distill-Llama-8B`；数据集 MATH-500、AIME-24、GSM8K、LiveCodeBench；生成上限分别为 8192（GSM8K/MATH-500）、10000（LiveCodeBench）、16384（AIME-24）；7B/8B 默认 batch=10。基线为 `FullKV`、`H2O`、`R-KV`，以及只缩短生成长度的 `SEAL`。

- **精度-内存**（图 9）：AIME-24 上 SkipKV 用低 6.7 倍的 KV 内存达到与 FullKV 相同精度（`R1-Qwen-14B`），所有模型上均保持 4 倍以上更低 KV 占用；图 9 caption 称在 AIME-24 上即使把预算压到 15% 仍维持全精度。
- **反超 FullKV**：LiveCodeBench 上 `R1-Qwen-7B` 用 2 倍更少 KV 提升 5.2% 精度；AIME-24 上 `R1-Qwen-14B` 用 2.5 倍更少 KV 提升 10%（§5.2）。
- **生成长度**（图 10）：相对 FullKV 总 token 数最多减少 28%（图 10 caption 写最多 30%）；相对 R-KV 在 7B/14B/8B 上分别少 32%、39%、48%，对应 1.5–2 倍生成延迟下降；MATH-500 上 `R1-Qwen-7B` 少约 15% token 且 KV 少 3 倍。
- **对 SEAL**（图 11）：SEAL 只缩短约 10% 输出长度、几乎不省 KV（其 KV 占用按平均活跃 token 数估计）；SkipKV 相对 SEAL 精度最高提升 13.3%、KV 内存降低 6.6 倍。
- **吞吐**（表 1，正文叙述）：GSM8K、`R1-Qwen-7B`、KV 预算 512、全程启用 FlashAttention-2，淘汰类方法可撑起最多 2.8 倍更大 batch；R-KV 相对 FullKV 最高 7.6 倍加速，SkipKV 进一步到 9.6 倍；相同 batch 下 SkipKV 比 R-KV 快最多 1.7 倍。**注意**：表 1、表 2、表 3 在解析稿中都是图片，只能引用正文叙述的数字。
- **消融**（表 2，正文叙述）：句子打分 → 自适应引导 → 批分组依次加入，AIME24（`R1-Qwen-7B`）上精度相对 R-KV 最多 +20%、总长度最多 −30%。§A.4 补充：正确/错误样本上的非执行思考分别比 FullKV 少约 4 倍与 8 倍，比 SEAL 分别少 1.8 倍与 1.3 倍；R-KV 对错误回答中相似句最多只降 11%，SkipKV 降幅是其 2 倍以上。

## 隐含假设与批判性分析

1. **句子边界依赖 CoT 的排版习惯**。整个方法建立在「标点/换行切分出的句段 ≈ 一个推理步骤」之上。R1 蒸馏系列的输出高度格式化，一旦模型输出长段落或代码块（LiveCodeBench 场景最接近），句子粒度会退化成近似 token 粒度，句子级淘汰的理论优势随之消失；论文对切分失败的情形没有给出退化分析。
2. **句向量是弱语义代理，阈值是经验标定**。作者弃用 sentence-transformer 换用最后一层隐状态均值（式 2），省了开销但也把「语义冗余」降级为「表示接近」。`τ` 在 0.95–0.99 之间扫，`σ = 0.1` 为固定值，而 Observation 4 的 1.7 倍差距本身就是用 BERT 编码器在 AIME24 上量出来的——诊断工具与在线判据并不是同一个度量。
3. **「提精度」与「缩短长度」被混在一个指标里**。AIME-24 上 SkipKV 在 2.5 倍更少 KV 下比 FullKV 高 10%，说明引导向量改变的不只是长度，也改变了答案分布；在奖励简洁性的 benchmark 上这表现为精度上升，但在需要长链验证的任务（多步形式化证明、长 horizon 代码修复）上，抑制「非执行思考」可能直接砍掉必要的中途检查。论文的评测集以数学为主，唯一的代码集是 LiveCodeBench。
4. **压缩率的定义对「会缩短输出的方法」天然有利**。§5.2 沿用 R-KV 的定义：预算比 = 分配预算 / FullKV 下平均生成长度。既然 SkipKV 本身把输出变短，同一绝对预算就会折算成更大的压缩比，6.7 倍、4 倍这些数字里混着「输出更短」的贡献，与纯淘汰方法（H2O、R-KV）不完全可比。
5. **批分组假设可以离线重排请求**。§4.3 按 prefill 长度排序再切 batch，这在离线批处理下可行，但在连续批处理（continuous batching）的在线服务里，请求到达顺序与延迟目标约束了重排自由度；论文所有实验都是固定 batch=10 的离线设定，未测 TTFT 与排队行为，`Δ_pad` 缩减带来的收益在真实服务中可能被调度代价吃掉。
6. **引导强度的无界增长与不可逆淘汰**。`α_t = α_0 + γ·N_o` 单调递增，没有上限也没有回落机制：一次判定失误导致 `N_o` 累积，会持续加大引导强度。句子淘汰同样是永久性的（作者明确只考虑「evicted tokens 不再可访问」的永久淘汰），早期被整句删除的引理无法被后续步骤重新取回。

## 关联脉络

- [[KV-Cache]]：SkipKV 属于「永久淘汰」分支，与量化（正交）、可召回稀疏（不同分支）并列；它把淘汰单元从 token 提升到句子，是这条线上粒度层面的演进。
- [[Long-Context-Inference]]：LRM 的 CoT 把「长上下文」从 prefill 问题变成 decode 期的持续增长问题，本文的预算按平均生成长度定义，正是这一变化的直接后果。
- [[Chunked-Prefill]] / batch 调度：批分组压缩 padding 的思路与分块 prefill 面对的「批内长度不齐」是同一类问题，但本文只在离线固定 batch 下验证。
- 同批次 [[Kitty-MLSys26]] 走 KV 量化路线（按敏感度给关键 Key 通道保留 4-bit），与本文的淘汰路线互补而非竞争：量化保留全部 token 但降精度，淘汰丢 token 但保精度。
- 同批次 [[FlexiCache-MLSys26]] 用「头稳定性」决定哪些页留在 GPU，同属「按重要性/稳定性做取舍」的族系，但它的取舍对象是注意力头与页，本文是句子。
- 同批次 [[MAC-Attention-MLSys26]] 与 [[OPKV-MLSys26]] 都在解码侧降低 KV 重读成本，可作为「不做淘汰、改访存」的另一条对照路线。
