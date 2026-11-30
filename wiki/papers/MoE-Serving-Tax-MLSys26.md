---
type: paper
title: 解构 MoE 服务的隐性开销税
full_title: "Demystifying the Mixture of Experts Serving Tax"
venue: MLSys
year: 2026
source_pdf: "[[fbd7939d674997cdb4692d34de8633c4.pdf]]"
source_md: "[[fbd7939d674997cdb4692d34de8633c4.md]]"
tags: [moe, llm-serving, prefill-decode, expert-parallelism, performance-characterization, microbenchmark]
updated: 2026-11-30
---

# 解构 MoE 服务的隐性开销税

> **原题**：Demystifying the Mixture of Experts Serving Tax

## 核心问题与洞察

MoE 的商业承诺是「用稠密小模型的成本拿到大模型的质量」：每 token 只激活一部分专家参数。云端定价已经暴露了落差——在 DeepInfra 上，同样每 token 激活 32B–37B 参数的模型里，MoE 的每 token 价格是稠密模型的 2.5–10 倍（图 1）。系统侧实测更直接：相同每 token FLOP 下，MoE 端到端延迟比 FLOP 对齐的稠密模型差 2–3 倍。

论文把参照物显式定义成两个（§2）：**DenseFA** 把每个 MoE 层换成中间维按 top-K 放大的稠密 FFN，代表「稀疏开销完全消失」的上界；**DensePA** 保留与 MoE 相同的总参数量，代表下界。MoE tax 定义为给定 batch size 下相对 DenseFA 的延迟退化倍数 τ（式 1，解析稿中该公式为图片，仅可见编号）。这个换参照物的动作是全文方法论核心：MoE 的问题不是绝对慢，而是相对同等算力多付了多少。

两条关键洞察彼此冲突：

1. **prefill 与 decode 的税来源截然相反**。prefill 计算受限，税来自按专家切分 batch 造成的算术强度下降，以及 token 分布带来的 padding 与 straggler；decode 访存受限，税几乎全部来自「权重放大」——为很小的 batch 载入几乎全部专家权重，使 MoE 的 decode 延迟逼近参数对齐的 DensePA。
2. **负载不均衡在 decode 反而有利**。路由偏斜让单次迭代激活的专家数（Eactive）变少，权重载入量随之下降，收益超过不均衡的代价。这直接否证了「均匀路由永远更好」的工程直觉。

## 核心设计

### 1. 三维修辞空间：phase × parallelism × architecture（§3）

端到端刻画固定三个维度：推理阶段（prefill/decode）、并行策略（attention 用 TP 或 DP、专家用 TP 或 EP）、模型架构（专家数量与粒度）。三个模型覆盖不同设计点：Mixtral-8x7B 与 Qwen2-MoE 跑单机 8×A100，DeepSeek-V3 跑 8×B200，均走 NVLink。软件栈是 vLLM，Mixtral/Qwen 用 Triton FusedMoE，DeepSeek 用 DeepGEMM + DeepEP，并启用 CUDA graphs 压低启动开销；测量时裁掉最快与最慢各 1% 再取均值。输入覆盖 MMLU、HumanEval 与按词表随机生成的 token 三种路由分布，正文报告 HumanEval，并说明三者总体趋势一致。

### 2. 把税拆成可加的分量（§4）

微基准以端到端推理采到的路由 trace 为输入逐项量化：

- **算术强度**：均匀分布下每个活跃专家平均处理 `mK/Eactive` 个 token，而 DenseFA 用单个 K 倍放大的 FFN 处理全部 `m` 个 token，故 MoE 算术强度只有 DenseFA 的 `K/Eactive`（不超过 1）。prefill 表现为 GroupGEMM 达不到稠密 GEMM 的 TFLOPS（batch subdivision），decode 表现为载入 `Eactive/K` 倍权重（weight amplification）。
- **辅助 kernel**：router、top-k、align、local sum 合计占比不大，Mixtral 低于 5%、Qwen 低于 8%。align 在小 batch 显著；local sum 在超大 batch 随激活专家数增长，故 Qwen（K=8）比 Mixtral（K=2）更重。
- **padding**：两种生产 kernel 的补齐方式最坏情况相反——blockwise padding（FusedMoE 与 DeepGEMM prefill）对「铺开」分布最坏，max padding（DeepGEMM decode）对「集中」分布最坏。所以 padding 开销不取决于偏斜本身，而取决于分布与补齐机制的交互；即使完全均匀也可能补齐。
- **straggler**：只在 EP 下存在，由最慢 worker 决定延迟。
- **通信**：TP 下 MoE 与 DenseFA 的 AllReduce 完全同构，没有通信税；DP+EP 下 AllToAll 在 API 层按路由扇出 K 放大（DeepSeek-V3 为 8 倍），扣除本地专家不跨网与 ring AllReduce 的 `2(n−1)/n` 后，网络层比值收窄到约 `K·n/(2(n−1))`，DeepSeek-V3 上约 4.6 倍。

### 3. 解析税模型与 balls-bins-buckets（§5）

模型由四类硬件参数构成：每专家权重载入 `α = We/BW_HBM`、每 token-专家激活 I/O `αact`、每 token-专家计算 `β = Fe/FLOPS_peak`、每 token 网络传输 `γ`。按 TP+TP、TP+EP、DP+EP 三种部署分别写延迟式（式 2–7），结构性结论是落进三个区间：访存受限区 `T_MoE/T_DenseFA ≈ Eactive/K`、计算受限区退化为 padding 开销 `η`、以及随 batch 增大的过渡区。

padding 用 blockwise 与 max 两种解析式建模，blockwise 模型对微基准 kernel 延迟拟合 R² > 0.99（§5.1）。token 分布用增强的 balls-bins-buckets 模型：token 是球、专家是箱、GPU 是桶，两级不均衡分别用 balls-and-bins 的最坏界约束，再叠 padding 的非线性，用 Monte Carlo 模拟（每点 1000 次平均，图 10）。模型定位被作者限定为「分解主导税源」而非精确延迟预测器：在 A100-40GB（`BW_HBM = 1500 GB/s`、`FLOPS_peak = 312 TFLOPS` BF16）上与实测对比，多数 batch 点误差 10–30%（图 11）。

### 4. 按税源对症下药（§6，表 4）

prefill 侧目标是最小化 straggler 与 padding：负载感知路由、热门专家复制（DeepSeek-V3 的 EPLB）、把补齐 token 数纳入 batching/router/kernel 设计，甚至让 router 训练时惩罚会制造税的路由决策。decode 侧目标是压权重放大：让路由更偏斜、按专家集合对请求做共置批处理、加宽并行度、对权重做量化。跨阶段手段是 DP attention（把更大的 token batch 喂给 MoE 层）与 disaggregated 部署（prefill 用 MoE、decode 用稠密架构）。

## 关键证据

测试床：Mixtral-8x7B 与 Qwen2-MoE 在 8×A100，DeepSeek-V3 在 8×B200，计算与通信微基准在 8×H200，全部单节点 NVLink。所有数字的对照对象都是同并行度的 DenseFA/DensePA。

- **prefill 税随 batch 下降**：Mixtral 在 batch 1024、Qwen 在 batch 2048 取到最低约 1.28×；DeepSeek 在 1024 token 取到最低 1.7×。DeepSeek 在 batch 到 1024 之前基本贴着 DensePA 走——专家更多更细粒度反而更差，因为每专家 batch 更小、补齐机会更多。
- **decode 税是钟形**：batch 32 时 Mixtral 2.08×、Qwen 2.57×；DeepSeek 峰值接近 3×，出现在 batch 128。单请求时 Mixtral 可低至 1.05×（激活专家少、权重载入少），中等 batch 激活几乎全部专家使税见顶，更大 batch 才开始转向计算受限。
- **padding 税**：TP + FusedMoE 下 prefill 随 batch 增长到约 15–25%，Qwen 高于 Mixtral（专家更多、补齐机会更多）；decode 影响小。**straggler 税**：EP prefill 下比均匀分布慢 40–80%，Qwen 因专家多而更轻；decode 几乎消失，因为单 GPU 时间由启动开销与权重载入决定，取决于该 GPU 上活跃专家数 Eg 而非 token 数 Rg。
- **通信不均衡**：DeepSeek-V3 decode 在每 rank 128 token 时，p95 combine 开销 2.7×、dispatch 1.9×；combine 更敏感是因为 dispatch 用 FP8、combine 用 BF16，单 token 传输量近乎翻倍。NCCL 的 AllToAll/AllReduce 单节点延迟比在 decode 约 2×，大 prefill batch 升到 3–4×，跨两节点达到 7–15×。
- **并行策略的分野**：prefill 下 Mixtral 与 Qwen 普遍 TP 优于 EP，DeepSeek 两者接近；根因是 TP 下 MoE 与 DenseFA 的通信结构完全同构（没有通信税），EP 则要额外付 straggler 与 AllToAll。到 decode 阶段结论反过来——加宽 EP 能提高总可用带宽，是压权重放大的主要手段（§6.2）。
- **模型验证**：以常数 `η_decode = 1.05`、`η_prefill = 1.25` 与均匀分布的 Eactive 公式实例化后，能复现 decode 钟形与 prefill 递减两条定性趋势，误差 10–30%；残差归因于常数化 padding、模型未覆盖的固定启动延迟、以及 GroupGEMM 与稠密 GEMM 的达成效率差异。

## 隐含假设与批判性分析

1. **「税」是相对量，低税可能掩盖低利用率**。作者在 §7 自认：小 batch 下税低只是因为推理本来已经访存受限，绝对效率可能极差。以 τ 作唯一指标，容易把「MoE 不如稠密」误读成「MoE 已接近硬件上限」。
2. **端到端只测单节点 NVLink，而通信税恰在多节点爆发**。多节点端到端刻画被列为 future work；微基准已显示跨两节点 AllToAll/AllReduce 比达到 7–15×，而真实千亿级 MoE 部署必然跨节点。因此 2–3× 这个头条结论在集群规模上更像下界。
3. **batch 是静态固定 token 数，没有请求级动态性**。实验按固定 batch 跑单次前向，未建模 continuous batching 的到达过程、变长混批与 prefix/KV 复用，也明确排除 JIT 编译造成的延迟尖峰（§7）。prefill/decode 分开测对应 disaggregated 部署，但 PD 混部系统的税需要重新定义。
4. **「偏斜路由对 decode 有利」把系统结论写成了模型侧能力假设**。该收益要求 Eactive 仍小于 E 且权重放大仍主导；一旦用 EPLB 复制热门专家或加宽并行度改变主导项，偏斜可能反过来放大通信与 straggler。给出的实现路径（训练 router 使 batch 内少激活专家、按共享专家集合共置请求）都需要模型或调度器侧改动，不是部署时可以免费拨动的开关。
5. **结论绑定在两组 kernel 的补齐机制上**。padding 解析模型只覆盖 blockwise 与 max 两种方案，straggler 分析依赖 FusedMoE/DeepGEMM 的实现细节。作者声称税源「架构无关、量级随 GPU 世代变化」，但只在 A100/B200（端到端）与 H200（微基准）上验证，且未覆盖更大 scale-up 域（GB200/GB300）。
6. **成本模型不含计算-通信重叠**。§5 明确不建模 compute-communication overlap；而生产系统普遍用 dual-batch overlap 把 AllToAll 藏到计算后面。在一个把通信时间完整计入的成本模型里，「按扇出 K 放大」会被读成硬成本，而实际可被重叠吸收一部分；这也会让「加宽并行度换带宽」这类建议的代价被高估。

## 关联脉络

- [[MoE]]：本文为概念页补上「同一算力下 MoE 服务要多付多少」的量化视角，是 prefill/decode 差异一节最直接的实证来源。
- [[LLM-Serving]] 与 [[Disaggregated-Serving]]：按 phase 分别定义税，并指出 disaggregated 部署可以让 prefill 用 MoE、decode 用稠密架构，为 PD 分离补上一个此前少见的模型架构层面的理由。
- [[Model-Parallelism]] 与 [[GPU-Collective-Communication]]：TP 下无通信税、DP+EP 下 AllToAll 按扇出 K 放大且跨节点急剧恶化的结论，是这两个概念页判断「何时 EP 反而更贵」的关键证据。
- [[Quantization]]：论文把权重量化列为 decode 侧压权重放大的首选手段（§6.2），与量化方向的多数工作形成动机上的印证。
- 同批次 [[MoEBlaze-MLSys26]] 从训练侧消除路由缓冲与中间张量以突破显存墙，本文从服务侧把开销拆成 padding、straggler 与权重放大等分量；两者合起来覆盖 MoE 的「训练贵」与「服务贵」两个面向。
