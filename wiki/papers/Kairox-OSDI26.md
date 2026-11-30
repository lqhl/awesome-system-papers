---
type: paper
title: Kairox：在线神经元再平衡驱动的 GPU–CPU 混合 LLM 推理
full_title: "Kairox: Adaptive GPU-CPU Hybrid LLM Inference via Online Neuron Balancing"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-jiang-yapeng.pdf]]"
source_md: "[[osdi26-jiang-yapeng.md]]"
tags: [hybrid-inference, activation-sparsity, parameter-offloading, cache-policy, edge-inference]
updated: 2026-11-30
---

# Kairox：在线神经元再平衡驱动的 GPU–CPU 混合 LLM 推理

> **原题**：Kairox: Adaptive GPU-CPU Hybrid LLM Inference via Online Neuron Balancing

## 核心问题与洞察

消费级 PC 上跑 LLM 的根本约束是显存：13B 模型 FP16 权重即需 26 GB 以上，超过 RTX 4090 的 24 GB（§1）。业界两条主流路线各有硬伤（§3.1）：

- **GPU-only + 按需取权重**（FlexGen、Deja Vu、Neuralink、LLM-Flash）：I/O 成唯一瓶颈。LLM-Flash 类系统中 I/O 可占生成时间 **75% 以上**，GPU 长时间空转而 CPU 基本闲置。
- **异构静态切分**（llama.cpp 按层 offload、PowerInfer 按激活频次把 FFN 神经元切成 hot/cold）：把热神经元钉在 GPU、冷神经元留给 CPU，消除了运行时加载，但**假设 hot/cold 划分在推理期稳定**。实测该假设不成立：llama.cpp 中 CPU 计算仍占总时延 **90% 以上**；PowerInfer 在 batch 从 1 增至 20 时吞吐几乎不涨，CPU 时延从 **102.8 ms 涨到 551.7 ms**（图 3 左）；即便 batch=1，单条 256-token 解码序列内 TPOT 在 **50–200 ms** 抖动，CPU 计算时间在 30–150 ms 间摆（图 3 右）。语义漂移下 OPT-6.7B Layer 0 的冷神经元激活数在相邻 token 间可从接近 0 跳到 **3000 以上**（图 4）。

问题的本质是**静态放置 + 运行时激活分布漂移 = 计算被错派给慢设备**。作者提出"在线神经元再平衡"（online neuron balancing）：按运行时激活模式把神经元在 GPU 与 CPU 之间持续重分配（图 1）。一个 LRU 级的最小原型已经证明有效——只给 GPU 加 **2000–3000** 个神经元的缓存（对比每层 11008 个神经元的 Prosparse-LLaMA2-7B、16384 个的 OPT-6.7B）就能明显削减 CPU 计算且 PCIe 开销可控（图 5）。但直接做会撞上三个耦合难题（§3.2）：

1. **传输延迟无法隐藏**：稀疏预测器依赖 attention 块输出，预测完才能决定搬谁，严格的层间依赖让 I/O 裸露在关键路径上；异构流水线中 CPU 已在并发执行，插入点更难找。
2. **一次性热点造成 I/O 浪费**：激活模式在数 token 内快速翻转，"one-hit wonder"冷神经元被反复搬运，挤掉真正有价值的常驻神经元。
3. **平衡强度无法静态设定**：搬得多则 PCIe 打满（I/O-bound），搬得少则 CPU 打满（CPU-bound），两个瓶颈方向相反且随负载移动。

作者的实证基础是 **Activation Locality**：从多个模型、多数据集采集 **超过 40 万条** 256 步解码激活序列（§6），测得神经元一旦激活，在随后若干步内被重新激活的条件概率很高，激活形成连续时间簇而非孤立随机事件；且"激活窗口"长度与全局激活频次正相关——底部 **70%** 的冷神经元在 δ>2 时重激活概率已跌破 **0.2**（图 8a）。这一性质同时是 Live Pipeline（跨 token 预取）、TAM 缓存策略与自适应控制三者的共同依据。

## 核心设计

### 1. Live Pipeline：相邻层预测 + 共激活分组（§5）

- **相邻预测（adjacent prediction，§5.1）**：利用残差连接带来的层间隐状态稳定性——相邻层隐状态余弦相似度约 **98%**（跨 2 层降至 85%，跨 4 层降至 65%）。因此用第 *i* 层 attention 块的输出直接预测第 *i+1* 层 FFN 的稀疏模式（图 7c），把搬运窗口扩展到"第 *i* 层 FFN + 第 *i+1* 层 attention"整段，让 I/O 与 CPU 侧 MLP 计算重叠。选择单层前瞻而非多层：单层计算时间与传输时间量级相当，多层前瞻只带来冗余重叠窗口与精度塌陷。
- **Layer 0 特殊处理**：为消除每个解码步开头的停顿，在 CPU 侧采样阶段用"当前 token 的 Layer 0 预测模式"预取下一 token 的 Layer 0 神经元，与最后一个 FFN 计算和采样重叠。
- **附带收益**：图 7(a) 中稀疏预测串行在 FFN 之前，约占 GPU 计算时间 **10%**；改为相邻预测后该开销被 CPU 侧并发计算完全遮蔽。
- **共激活分组与重排（§5.2）**：hidden size 4096 时单个神经元仅约 **8 KB**，单神经元级传输只能达到 PCIe 3.0 / 4.0 峰值带宽的 **21% / 18%**（表 2）。作者把神经元分组建成带容量约束的加权图划分问题（边权 = 共激活频次），用 METIS 近似求解，单层端到端分组 + 重排 **< 10 分钟**。组大小 GS 是核心超参：组大则 PCIe 更连续、但整组过取；组小则数据效率高、带宽利用率低。

### 2. TAM：时间激活动量缓存策略（§6）

LRU 对瞬时噪声过敏（一次偶发激活就把冷神经元提到 MRU 位置，挤掉短暂沉默的热神经元）；LFU 则有历史滞后，语义切换后仍抱住旧上下文。作者借鉴 Hawkes 过程提出 **Temporal Activation Momentum（TAM）**：神经元重要性不是静态计数，而是递归衰减的动量 $S^{(n)}_{t+1} = \lambda S^{(n)}_t + (1-\lambda) A^{(n)}_t$。持续激活时分数快速抬升、进入 GPU 常驻集；语义切换后指数衰减、平滑退场。为过滤"one-hit wonder"，设置阈值 $\tau = (1-\lambda)+\varepsilon$——单次孤立激活只能拿到约 $1-\lambda$ 的动量，因此略高于该基线即可屏蔽一次性尖峰。TAM 从神经元粒度自然推广到组粒度（把二值激活换成组内归一化激活占比），最终保留 top-K 组，K 由显存预算决定（图 8b）。

### 3. Adaptive Neuron Balancer：反馈驱动的平衡强度控制（§7，算法 1）

把 λ 从固定超参变成控制变量：λ 越大惯性越强、越保守；越小越激进。运行时引擎监控流水线停顿来判定主导瓶颈——

- **I/O-Bound**：λ ← min(λ·(1+α), λ_max)，增大惯性、抑制搬运；
- **CPU-Bound**：λ ← max(λ·(1−α), λ_min)，降低惯性、把更多计算搬到 GPU。

λ 初值 0.5，数步内收敛到平衡点。作者强调"静态最优配置几乎不存在"，因此需要持续闭环。决策复杂度 **O(1)**，用定制 CUDA kernel（XOR/AND 融合做组级激活更新与集合差，CUDA argsort 排序打分）实现；由于高效 argsort 在 1024 元素以下最优，**组数 M 被限制在 1024 以内**（§8）。

### 4. 实现（§8）

在 llama.cpp 上增加约 **5700 行** C++/CUDA。三条 CUDA stream：计算流、关键 I/O 流（FFN 结果 merge 等必需传输）、reload 流。I/O Executor 维护异步任务队列，关键 I/O 到达时可抢占排队的 reload 任务，避免流水线停顿。离线阶段从 C4 采集 **40 万+** 激活模式，用于训练相邻预测器并构图分组。

## 关键证据

测试床（§9.1）：**PC-Low** = RTX 3080 Ti（12 GB，136 TFLOPs）+ Xeon E5-2680 v4（限 12 线程）+ 64 GB 主机内存 + PCIe 3.0（16 GB/s）；**PC-High** = RTX 4090（24 GB，330 TFLOPs）+ EPYC 7542（限 16 线程）+ 128 GB + PCIe 4.0（32 GB/s）。覆盖 OPT-6.7B/13B/30B-Q8/Q4/66B-Q4、Prosparse-LLaMA2-7B/13B、Bamboo-7B、SparseQwen2-7B、ReLUFalcon-40B-Q8 共 10 个稀疏模型族；负载为 ShareGPT 采样的真实 prompt，输出上限 512 token、上下文 1024 token，**生成 batch = 1**。

- **端到端吞吐（图 9，标准解码）**：相对 llama.cpp 最高 **7.53×**（PC-Low）/ **7.57×**（PC-High），几何平均 **4.45× / 5.00×**；相对稀疏基线几何平均 2.08–3.06×（PC-Low）与 2.36–2.58×（PC-High），最佳 case 分别达到 PowerInfer **3.70×**、Neuralink **6.35×**、Q-Infer **3.76×**。收益在 OPT 系最大，因其冷神经元激活窗口更短，TAM 过滤 one-hit wonder 更有效。
- **推测解码（5 个 draft token，图 9 下半）**：相对 llama.cpp 几何平均 **2.23× / 2.91×**，相对稀疏基线 1.53–2.11×。OPT-30B-Q4 on PC-Low 上达到 5.40× / 2.44× / 1.34× / 2.97×（对 llama.cpp / PowerInfer / Neuralink / Q-Infer）。作者如实记录了 llama.cpp 偶尔胜过 PowerInfer 与 Neuralink 的现象——batch 变大时稠密 GEMM 可能压过不规则稀疏 kernel。
- **组件消融（图 15）**：PowerInfer 基线 1.43×/1.61× → +Live Pipeline **1.91×/1.39×** → +固定 λ=0.5 的 Neuron Balancing **3.32×/2.88×** → +ANB **3.70×/3.46×**。动态重载是主要增益来源，流水线重叠只是地基。
- **缓存策略对比（图 10）**：朴素 Top-K 把大量冷组无差别搬上 GPU，重载延迟造成的停顿抵消全部收益；静态 TAM 把重载延迟压低 **约 1.8–2.2×**；TAM-T（反馈调优）在 I/O-bound（Bamboo-7B on PC-Low）与 CPU-bound（Prosparse-LLaMA2-13B on PC-Low）两种场景下分别选对方向。
- **控制收敛（图 11）**：第 31 层前 7 步 λ 单调上升（I/O-bound），随后在 layer 16/31 稳定于 **0.85** 附近，重载强度稳定在**每步 75 次以下**；layer 0 的 λ 更低、搬运更激进。轨迹中可观察到 λ 在阈值附近的微振荡，即系统在寻找临时最优点。
- **GPU 利用率（图 12，Nsight Systems）**：最高比基线高 **5.35×**（PC-Low）与 **2.98×**（PC-High）；llama.cpp 在 OPT-13B on PC-Low 上利用率低于 20%，在 Prosparse-LLaMA2-13B on PC-High 上可达 68%。作者承认受不可重叠 I/O、跨设备同步与 CPU 调度限制，实际利用率上限约 **70%**。
- **显存预算敏感性（图 13）**：Bamboo-7B（权重约 14 GB）在 PC-Low 上只给 **7 GB** 显存仍保持约 **25 tokens/s**；PC-High 上 **14 GB** 预算的 Kairox 超过所有基线在满 24 GB 时的表现。
- **精度（§9.6，表 4）**：预测器 recall 稳定在 **90%–99%**，precision 较低（作者刻意 recall 优先）；预测器单独计时占每层推理 **5%–10%**，但因 Live Pipeline 遮蔽，端到端有效开销仅 **1%–2%**；下游任务平均精度退化 **< 0.5%**，落在统计方差内。非 ReLU 架构（GeLU 类）上仍全面领先基线（表 3）。

## 隐含假设与批判性分析

1. **"稀疏性可用"是整套设计的前置条件**：所有评测模型均是激活稀疏版本（OPT 系 ReLU、Prosparse-LLaMA2 FatReLU、Bamboo dReLU 等）。论文在 §9.5 展示了非 ReLU 模型上的相对优势，但那是**同一稀疏框架内部**的对比；对原生 GeLU/SwiGLU 稠密模型，稀疏率可能低到让分组搬运失去意义。作者把"面向非稀疏架构的推理优化"列为未来工作，实际上把适用范围收窄了一个数量级。
2. **batch=1 的评测口径掩盖了吞吐型场景**：主实验固定 batch=1、输出 ≤512 token、上下文 ≤1024 token。这与"本地个人使用"叙事一致，但与 [[Prism-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]] 这类面向服务端的 GPU–CPU 混合方案不可直接比较。作者用推测解码（batch≈6）作为唯一的批量代理，且承认低接受率会削弱绝对收益。
3. **组数上限 1024 与"组粒度过取"的双重粒度损失**：M ≤ 1024 是为适配 argsort kernel 的实现约束，而非由负载推导；配合较大的 GS，实际传输的数据量可能远超真实激活神经元量。论文未给出"预测召回率 × 组粒度过取"的联合 I/O 放大系数，这一项在 hidden size 更大（如 8192）的模型上会显著恶化。
4. **λ 的负反馈是单变量控制，且以停顿为唯一观测量**：控制器只动 λ 一个旋钮，用 pipeline stall 归因区分 CPU-bound / I/O-bound。multi-tenant 或与其他进程共享 PCIe 的消费级 PC 上，停顿归因会混入外部干扰，可能导致 λ 长期停在错误方向。图 11 中 λ 在阈值附近持续微振荡，也暗示该控制律没有真正的稳态。
5. **相邻预测的 98% 相似度是平均量**：跨层相似度在模型深层与长上下文场景通常下降，论文只给了 2 层/4 层的平均衰减，未按层深与上下文长度分解。若某些层对相似度低于阈值，相邻预测的 recall 会掉，而 recall 直接决定精度（§9.6 中漏掉的多为幅值近零神经元，这一论证本身依赖"漏掉的都不重要"）。
6. **与 MoE 的关系被显式回避**：作者承认未优化 expert routing 与 expert 级放置，只把"在选中 expert 内部再做神经元级平衡"列为 future work。这与 [[MoE]] 服务系统的正交性是真话，但也意味着 Kairox 无法直接用于当前主流的大模型形态。

## 关联脉络

- **直接对比基线**：llama.cpp（层粒度静态 offload）、PowerInfer（离线 hot/cold 神经元切分）、Neuralink（端侧激活稀疏、急切加载全部激活神经元）、Q-Infer（面向高端 GPU 大 batch 的稀疏感知动态调度）。Kairox 的定位差异在于明确回答"**该不该搬、搬多急**"，而 Q-Infer 只回答"搬谁"。
- **同族技术与概念**：[[GPU-Memory-Management]]（权重 offload 与显存预算）、[[MoE]]（expert 级稀疏 vs 神经元级稀疏）、[[Quantization]]（正交手段，Kairox 已集成 INT8/INT4；量化降低 I/O 体积但计算量不变，会把瓶颈从 I/O 推向 compute）、[[vLLM]] 与 [[Mooncake]]（KV 中心的服务系统，假设基座模型全量驻留 GPU，故不适用于本场景）。
- **同批次可互链**：[[Sereno-OSDI26]] 同样处理端侧资源竞争（但争的是内存带宽而非 PCIe）、[[StriaTrace-OSDI26]] 提供在线推理的追踪与诊断视角、[[Wang-Hybrid-MoE-Serving-OSDI26]] 是另一条 CPU–GPU 混合路线（面向云端 SLO 而非消费级单机）、[[Prism-OSDI26]] 用显存 ballooning 在多个 LLM 间腾挪显存，与 Kairox 的"显存不够就搬神经元"构成互补的资源腾挪谱系。
