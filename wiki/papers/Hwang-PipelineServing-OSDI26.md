---
type: paper
title: Hwang：重新审视流水线并行在 LLM 服务中的流水气泡
full_title: "Revisiting Pipeline Parallelism for LLM Serving"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-hwang.pdf]]"
source_md: "[[osdi26-hwang.md]]"
tags: [pipeline-parallelism, chunked-prefill, llm-serving, scheduling, goodput]
updated: 2026-11-30
---

# Hwang：重新审视流水线并行在 LLM 服务中的流水气泡

> **原题**：Revisiting Pipeline Parallelism for LLM Serving

## 核心问题与洞察

在单节点多卡场景，**张量并行（TP）已成为在线服务的默认选择**：它切分权重矩阵与 attention，配合 NVLink 高带宽把 all-reduce 的开销藏住，而且每张卡每步执行相同算子、负载天然均衡。但它有两个前提常被忽略：高带宽互联，以及可预测的负载。大量公有云 GPU 服务器、AMD GPU 与 NPU 只有 PCIe，TP 的通信量会立刻变成瓶颈（§1）。

**流水线并行（PP）** 按层深切分，通信量极小（仅相邻 stage 的点对点），理论上更适合带宽受限部署。但在线服务引入了训练中不存在的变量：请求到达时间与输入长度的剧烈波动，使各 stage 的计算量失衡，产生大量 **pipeline bubble**。作者的做法是把 PP 从「被 TP 压制的备选」重新做成一等公民，代价是必须解决调度复杂度。

论文先给出两类并行度的直接对照（§2.3，图 1，Qwen2.5-32B / 4×A100 / PCIe 4.0 / Azure Conversation）：PP 的 **TTFT 更低**（流水化 prefill 的重叠加速首 token），但 **TPOT 显著更高**，且随请求率上升 bubble 加剧直至违反 TPOT SLO。按 MLPerf 的 TTFT 2000 ms / TPOT 200 ms 预算，**TP 能支撑比 PP 高约 1.2× 的请求率**。

作者把气泡归因为**三类阶段间计算不平衡**（§3.1.1，图 2）：

| 类型 | 触发条件 | 后果 |
|---|---|---|
| **P-P**（Prefill-Prefill） | 同迭代内不同 microbatch 的输入长度差异大 | 处理长提示的 microbatch 拖住整条流水；实测把长度 2048 与 128 的两次 prefill 顺序发出，P-P 不平衡造成约 **627 ms** 气泡 |
| **P-D**（Prefill-Decode） | 一个 microbatch 全是 decode 请求、另一个全是 prefill 请求 | 一侧算完即空闲，另一侧仍在跑 prefill |
| **D-D**（Decode-Decode） | 所有 microbatch 都只含 decode，但请求条数不同 | 因为 linear 层耗时呈**阶梯函数**，batch 从 128 增到 129 就可能突然多出约 **31%** 的空闲时间 |

第三个成因值得展开（§3.1.2，图 3c）：batch 96→128 的耗时差只有 **5%**，但 128→160 差 **31%**。也就是说，与硬件高效边界错位的 batch size 几乎不换来任何吞吐，却制造了成比例的 D-D 不平衡。这直接推出一个设计约束：**decode-only 的 microbatch 应取 128 的整数倍**。

## 核心设计

三项技术全部实现在 [[SGLang]] 0.4.1 之上，共享同一目标函数：在 TTFT/TPOT SLO 约束下选**最小可行 chunk（或最均衡的 microbatch）**以压低气泡，只在必要时放大以提升利用率。

### 1. 贪心式动态 chunked prefill（§4.1.1，算法 1）
把 [[Chunked-Prefill]] 的固定 chunk 变成带反馈的控制环。每 $D_p$ 个调度迭代（$D_p$ = 流水深度，因为改 chunk 要等一个 microbatch 走完全部 stage 才生效）读取 `TTFT_slack`、`TPOT_slack`、`KV_free`，按四条规则调整：
1. **显存兜底**：若 `KV_free < θ_mem`，立刻把 chunk 设为「大于当前运行请求数」的最小候选值，优先排空在飞请求回收 KV，避免 OOM 与额外气泡；
2. **TPOT 即将违约 或 TTFT 松弛充裕**：chunk 减 δ（如 128）。前者削减 prefill 造成的气泡，后者在轻载下几乎不损吞吐却能显著改善 TPOT；
3. **TTFT 紧张且 TPOT 宽裕**：chunk 加 δ，加快排空等待队列。

关键判断是：**TTFT_slack 同时充当负载指示器**。队列积压意味着新请求可能违约 TTFT，于是放大 chunk 提吞吐；TTFT 松弛则说明轻载，缩小 chunk 消气泡。

### 2. 预测式动态 chunked prefill（§4.1.2，图 6）
贪心的两个结构性缺陷被作者自己点明：一是**反应式反馈的滞后**（需多轮收敛，负载快变时永远追着跑），二是**反馈被流水深度延迟并被他 stage 的大 chunk 污染**——在 PP 下观测到的 TPOT 反映的是几轮之前、且混合了别的 chunk 的决策。

因此改用轻量延迟预测模型，把每迭代延迟拆成离线与在线两部分：

$$T_{iter} = \underbrace{\alpha_0 N_{tokens} + \alpha_1}_{T_{offline}\text{：linear 层}} + \underbrace{\beta_0 L_{past}L_{pre} + \beta_1 L_{pre}^2 + \beta_2 L_{dec} + \varepsilon}_{T_{online}\text{：attention 层}}$$

这个分解的依据来自图 3：**linear 层主导迭代延迟且只随总 token 数（即 chunk 大小）线性变化**，所以可以离线在 128–2048 token 区间剖析得到确定性曲线；attention 部分占比小但动态，取决于三个量（累积的 past context、当前 prefill chunk、decode 请求的上下文长度）。系数 $\beta$ 用 **RLS（递归最小二乘）** 在线校准：作者给出两条理由——RLS 内部协方差矩阵能自动适配特征量纲的巨大差异（$L_{pre}^2$ 与 $L_{dec}$ 差几个数量级），而梯度下降对尺度敏感；遗忘因子则让模型快速跟踪 prefill–decode 干扰这类动态变化。这个「离线定量 + 在线定性」的混合结构还有一个隐式优点：自回归推理下批组成逐迭代渐变，所以在线校准不会震荡。

在线决策流程（图 6）：①取系统状态（`KV_free`、上轮实测延迟、等待队列、运行批）并做内存安全检查（同贪心）→ ②用上轮实测更新预测器，对每个候选 chunk 估计迭代延迟与吞吐 → ③把「预测延迟 × 流水深度」作为端到端延迟，剔除超过 TPOT_SLO 的候选 → ④用滑动窗口内的到达率与 token 分布算出**到达匹配吞吐**，再加上「超过新鲜度阈值的等待请求所需的额外吞吐」（其提示长度 ÷ 剩余时间预算 = TTFT_SLO − 平均已等待时间），得到满足 TTFT 的最小必需吞吐，据此定出 chunk 下界 → ⑤在可行域内**取最小 chunk**以最小化气泡；若无可行解则判定过载，取满足 TPOT 的最大 chunk 以最大吞吐排空队列。

### 3. Delay scheduling：跨 stage 动态再平衡（§4.2，图 7）
前两项对 **decode-only 迭代无效**（没有 prefill 可调），而 D-D 不平衡恰恰是 decode 重负载的顽疾。既有系统（vLLM、SGLang）一旦把请求放进某个 microbatch，**归属在整个生命周期内固定**，于是不平衡逐迭代反复放大。

Delay scheduling 在每个调度迭代检查各 microbatch 的请求数，按计算需求从最重迁往最轻，并对齐硬件高效边界（128/256/384）：若某 microbatch 刚超过边界且溢出量在阈值内，**临时抢占溢出部分**、把批压回最近边界；若溢出超过阈值，则把所有 microbatch 拉到平均值，并恢复此前挂起的请求填补空缺。

抢占谁由当前状态决定，策略翻转很精妙：**TPOT_slack 不足时优先抢占更老的请求**（老请求更能容忍额外延迟），保护新请求的 TPOT 并降低整体 TPOT；**TPOT_slack 充裕时反而抢占更新的请求**，因为此时主要风险变成 KV 耗尽与 TTFT 违约，让老请求早完成可更快释放 KV、提升 goodput。

## 关键证据

测试床（§5.1）：4×**A100 40GB**（**PCIe 4.0**）、128 核 EPYC 9754、768 GB 内存、PyTorch 2.5.1 / CUDA 12.4 / FlashInfer，实现于 **SGLang 0.4.1**。模型 Qwen2.5-32B/14B（BF16）。负载：Azure Conversation、ShareGPT、CNN/DailyMail 三个真实 trace，外加把 CNN 输入输出分布反转得到的 **CNN-Reversed**（decode 重）。指标：goodput = **P90 TTFT 与 P90 TPOT 同时满足 SLO 的最高请求率**，SLO 取 MLPerf 的 2000 ms / 200 ms。基线：TP、PP、PP_static（离线搜出的最优固定 chunk）、DCP_greedy、DCP_pred、DCP_pred+DS。

- **最优静态 chunk 本身就依赖负载**：32B 上 AzureConv/CNN/ShareGPT 的最佳 chunk 是 **512**，而 CNN-Reversed 是 **256**；14B 的 AzureConv 变成 **1024**。这既说明「固定 chunk 不可迁移」，也说明**只要 chunk 调对，PP 的 goodput 就已超过 TP**（§5.2.1）。
- **端到端延迟（32B，vs PP_static）**：AzureConv 上 DCP_greedy 把 TPOT / E2E 降低 **19% / 18%**，DCP_pred 降低 **35% / 31%**（摘要口径）；CNN 上 greedy 为 **27% / 28%**、pred 为 **42% / 36%**；ShareGPT 上 pred 为 **36% / 24%**。代价是 TTFT 略微升高，对 goodput 影响可忽略。14B 上 greedy / pred 的 TPOT 降幅最多达 **40% / 50%**。
- **延迟分布而非均值（§5.2.2，图 11，AzureConv @4 req/s）**：P90 迭代延迟从 PP_static 的 **51.68 ms** 降到 greedy 的 **29.56 ms**、pred 的 **21.53 ms**；**P99 从 65.34 ms 降到 30.94 ms，改善 2.11×**。CNN-Reversed @8 req/s 上三种 chunk 方案差别很小（prefill 太少、可控空间小），但加 DS 后 P90 迭代延迟从 **28.94 ms 降到 24.53 ms**。
- **SLO 越紧收益越大（§5.2.3，图 12）**：SLO scale 从 1.0 降到 0.4 时，DCP 相对 PP 的提升从 **2.7× 升到 5.4×**（32B），14B 从 **1.7× 升到 2.4×**。反之在 32B 的最严 scale 0.2 下，**连最小 chunk 也违反 TPOT，所有 PP 系统 goodput 归零**——这是方法的天花板。decode 重的 CNN-Reversed 上 baseline 的 goodput 对 SLO 从 1.0 收到 0.6 几乎不变（违约由 KV 耗尽引发的 TTFT 突刺驱动），DS 带来最多 **1.4×** goodput 提升（两个模型都是），但 SLO 收到 0.6 以下后 DS 迅速失效，因为系统在攒够触发所需的请求之前就已撞上 TPOT 上限。
- **合成负载的机理验证（§5.2.4，图 13）**：prefill 重负载（输入 512–1024、输出 32–64）下，DCP_pred 相对 greedy 把 **P99 TPOT 降 25%、E2E 降 13%**；作者由此得到一条重要结论——**消除 P-P 不平衡比「用大 chunk 提高 GPU 利用率」更关键，即便小 chunk 牺牲了批处理效率**。decode 重负载（输入 32–64、输出 512–1024）下 PP 相对 TP 的均值 TTFT / TPOT / E2E 分别低 **2.82× / 1.30× / 1.38×**；DS 相对 DCP_pred 平均降低 E2E **4,062 ms**、P99 降低 **8,088 ms**，但代价是 P99 TPOT **恶化 15%**——因为被抢占的请求确实承受了额外延迟。
- **真实 trace（§5.2.5，图 14，AzureConv 前 15 分钟，速率按 0.9× 缩放使 PP_static 达成率约 90%）**：**TP 只有 1.9% SLO 达成率、默认 chunk 2048 的 PP 只有 1.6%**，而离线搜出的 PP_static 达 **92.5%**——在 PCIe 上，并行度或 chunk 选错都会让系统完全失效。TPOT SLO 收紧到 150 ms 后，DCP_greedy / DCP_pred 的达成率分别是 PP_static 的 **3.06× / 4.14×**，60,000 ms 内完成请求数为 **1.3× / 1.6×**。原因是真实 trace 的高负载是**短时突发**，按峰值离线选固定 chunk 在平时低载时反而制造气泡。
- **预测模型准确性（§5.2.6，表 1）**：逐项加入 prefix / prefill / decode attention 项与残差项后 MAPE 单调下降；与 LightGBM、两层 DNN 相比，ALP 的 MAPE **仅高 0.70 个百分点**，且这一差距不带来可观测的 TTFT/TPOT 收益，而 ALP 无需离线训练。

## 隐含假设与批判性分析

1. **「PP 优于 TP」的结论被硬件强绑定**：全部实验在 **PCIe 4.0** 的 4×A100 上完成。若换到 NVLink 域，TP 的 all-reduce 代价大幅下降而 PP 的固有气泡不减，胜负可能反转。作者已给了一个内部反例——32B 在 AzureConv 上 PP 也未全面胜过 TP（「高计算成本削弱了 PP 在通信上的优势」）——但未系统扫过互联带宽这一维度。同时 4 卡、Qwen2.5 32B/14B 的规模远小于生产（流水深度越大，气泡与反馈延迟问题越严重）。
2. **goodput 指标对单一百分位敏感**：goodput 定义为 P90 TTFT 与 P90 TPOT 同时达标的最高请求率。而 delay scheduling 明确**牺牲部分请求的 TPOT** 换取尾部 E2E，导致 P99 TPOT 恶化 15%（§5.2.4）。也就是说，**该系统的收益与代价恰好落在 goodput 指标看不见的地方**；若指标改为 P99 或最差延迟，DS 的净收益需重新评估。
3. **预测模型隐含「linear 层主导」且可离线剖析**：$T_{offline} = \alpha_0 N_{tokens} + \alpha_1$ 隐含 batch 内 token 数决定一切、无 MoE 路由发散、无变长 kernel 选型跳变。Qwen2.5 是稠密模型；对 MoE 或 speculative decoding 这类负载线性假设会失效，而论文完全未涉及；模型只覆盖 chunk 128–2048，超出需外推。
4. **RLS 遗忘因子与阈值参数未做敏感性分析**：α、β、γ（TTFT/TPOT 容差边界）、θ_mem（KV 水位）、δ（步长）、抢占阈值、$D_p$ 共同决定行为，论文只给默认值；真实 trace 实验也只有一条 15 分钟样本。
5. **DS 的抢占与 KV 释放存在张力**：抢占 decode 请求意味着其 KV 必须保留或恢复，而 decode 重负载恰恰是 **KV 最紧张**的场景（§5.2.3 也指出此时违约由 KV 耗尽引发）。挂起请求占着 KV 不放，与「抢占以释放资源」的初衷矛盾；论文以「恢复先前挂起的请求填补空缺」带过，未给出挂起期的 KV 驻留开销。
6. **与 P-D 分离路线的取舍被一句话打发**：相关工作中提到 phase-disaggregated serving 能消除干扰但引入权重复制与高带宽 KV 传输需求，因此「unified serving + chunked-prefill 仍是务实选择」。这个判断在 PCIe 集群上成立，但它同时把本文限定在「单节点、共置、无 KV 迁移」的设计空间里。对 [[EcoServe-OSDI26]] 那类跨实例编排或 [[DistServe]] 式分离方案，本文的技术（动态 chunk + microbatch 再平衡）与其说是替代，不如说是**共置路线内部的补丁**。
7. **一个未展开的观察**：图 4a 显示在请求率 ≥5 req/s 时两种 chunk 都几乎不产生气泡（每 stage 都被足够多的 token 填满）。这意味着本文的收益区间集中在**低到中载**；高载下瓶颈转移到算力本身，动态 chunk 的价值让位于容量扩张。论文没有明确画出这条边界，但它是判断何时该用这套技术的实用依据。

## 关联脉络

- **chunked prefill 谱系**：[[Chunked-Prefill]] 由 [[Sarathi-Serve]] 提出以缓解 prefill 对 decode 的阻塞，此后被 [[vLLM]]、[[SGLang]]、TensorRT-LLM、Dynamo 采纳。本文的贡献是把「固定 chunk」变成「PP 感知的动态 chunk」，并明确指出既有动态 chunk 工作只优化 SLO 合规、忽略了 PP 的结构性约束。
- **并行度选择**：与 [[Model-Parallelism]] 中的 TP/PP/EP 权衡直接相关；AlpaServe（统计复用 + 动态分配）与 ExeGPT（约束感知调度）代表「按负载选并行度」的另一条路线，本文则在**固定 PP 拓扑内做调度**。
- **调度基础**：ORCA 的 iteration-level scheduling 与 selective batching 是所有机制的前置条件；请求动态进出使 microbatch 组成不断变化，正是 D-D 不平衡的根源。
- **同批次互补工作**：[[EcoServe-OSDI26]] 论证降低 Prefill/Decode 切换频率可缓解 pipeline bubble，其图 14 显示高 PP 度在更紧 TPOT 下胜出；本文从另一侧（chunk 与 microbatch 动态调整）达到类似目标，两者可视为「PP 复兴」的两条互补证据链。[[Zhang-SimpleScheduler-OSDI26]] 讨论请求调度是否真需要复杂模型，与本文「贪心 vs 预测」形成方法论互文。
