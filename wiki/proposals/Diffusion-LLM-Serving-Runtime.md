---
type: synthesis
title: "[Deprecated] Diffusion-LLM 与块并行解码原生 Serving 运行时"
kind: research-proposal
status: deprecated
tags: [research-proposal, deprecated, diffusion-language-model, llm-serving, kv-cache, continuous-batching, roofline, speculative-decoding]
updated: 2026-12-01
---

# [Deprecated] Diffusion-LLM 与块并行解码原生 Serving 运行时

> [!WARNING]
> **状态：Deprecated（暂缓 / 归档备忘）**。经复盘评审，本提案的双态页表与 Roofline 弹性块控设计虽较干净，但受制于三大现实硬伤：① **生态与 Timing 未到**：开源界尚缺乏在长程推理/代码任务上对齐主流 AR SOTA 的 Block-Diffusion / Hybrid 模型；② **物理 Compute Wall 严苛**：H20（`T_ridge = 37`）与 RTX 6000D（`T_ridge ≈ 106`）在极低并发即撞算力墙，中高并发下易被 `vLLM + EAGLE-3 / SparseSpec` 反超；③ **与投机解码运行时高度同构且撞车风险高**。**保留本文档仅作设计备忘**，待开源界出现主流级混合 AR-Diffusion 底座后再评估重启。

> **定位**：对应 [[Small-Lab-AI-Infra-Research-2026]] **方向 2B**，瞄准 **MLSys / ATC / OSDI** 的轻量级系统运行时提案。不从零造轮子，而是基于 [[SGLang]] / [[vLLM]] 增量改造，用 **2 个极简核心原语**解决块并行解码（Block-Diffusion 与混合 AR-Diffusion）在多请求高并发 Serving 中的异步收敛气泡、双态 KV 显存失配与大 Batch 算力墙问题。

---

## 1. 诚实审视 Motivation 与生态边界

### 1.1 为什么现在看 [[Diffusion-LLM]]，以及必须切清的生态边界

[[MLSys-2026]] 的三篇代表工作——[[TiDAR-MLSys26]]（1.5B/8B 达 **4.71× / 5.91×** 吞吐，每 NFE 产出 7.45–8.25 token）、[[CDLM-MLSys26]]（去噪步数降 **3.4–7.9×**、延迟降 **3.6–14.5×**）与 [[SpecDiff-2-MLSys26]]（扩散草稿对齐达 **4.22×–5.5×**）——证明了块并行解码在算法侧已越过可用门槛；同时开源社区已有 `LLaDA-8B` / `LLaDA 2.0`、`Dream-7B`、`DiffuCoder-7B` 及商业探索（Inception Mercury、Gemini Diffusion）。

但我们必须**先做最冷酷的生态与物理裁决**，切清「真正有 Serving 价值的形态」，避免掉进伪需求陷阱：

| 形态 | 注意力与 KV 特性 | Serving 价值判断 | 本提案态度 |
|---|---|---|---|
| **纯全局双向 Masked dLLM**（原生 `LLaDA` / `Dream`） | 无精确 KV 复用，每步重算全序列；`bs=1` 算术强度已达 438.9（[[CDLM-MLSys26]] §5.4） | **无通用 Serving 价值**：延迟与算力账本均被同尺寸 AR 碾压，仅能靠 `Fast-dLLM` / `dLLM-Cache` 近似缓解 | **明确排除** |
| **块因果半自回归（Block-Diffusion / Semi-AR）**（如 [[CDLM-MLSys26]]、`BD3LM`、`LLaDA 2.0`） | 跨块严格因果（精确 [[KV-Cache]] 复用），块内双向并行去噪 + 置信度早停 | **核心目标形态**：落在访存受限 AR 与计算饱和原生 dLLM 之间，兼顾精确缓存与块内并行 | **一等公民** |
| **AR + Diffusion 单次前向混合架构**（如 [[TiDAR-MLSys26]]） | 前缀因果 KV + 尾部草稿因果验证 + 预草稿块内双向掩码，拒绝时逐出多余 KV | **核心目标形态**：质量最接近无损 AR，且共享相同的「块内可变状态 + 块间固化 KV」执行抽象 | **一等公民** |

> **关键现状缺口**：[[CDLM-MLSys26]]、[[TiDAR-MLSys26]]、[[SpecDiff-2-MLSys26]] 三篇顶会工作的全部效率数据均测于 **`batch size = 1`、原生 PyTorch**；而 `Fast-dLLM`、`dLLM-Cache` 等加速库也仅聚焦单请求离线推理。一旦放进多请求在线 Serving，现有引擎（[[vLLM]]、[[SGLang]]）的「逐 token 单步自回归 + 严格只追加（append-only）KV」硬编码假设会瞬间失效。

---

## 2. 现有 AR 引擎根本处理不好的两个真系统瓶颈

### 瓶颈 1：异步收敛导致的批内算力空转与 Continuous Batching 失配

AR 引擎的迭代级 Continuous Batching 依赖一个隐含对称性：**同 batch 内每个请求每步精确推进 1 个 token，步耗时齐整**。在块并行解码下，这一对称性彻底破裂：
- **请求间 NFE 异步收敛**：采用置信度阈值并行定稿（如 [[CDLM-MLSys26]] 的 `τ_conf = 0.9`，平均每步定稿 2.2–2.4 token）时，同一 batch 内简单请求 4 步收敛完一个 `B = 32` 的块，复杂请求需 18 步。若按 AR 引擎的锁步批处理，要么对已收敛请求强行 padding 空跑算力，要么拖到全 batch 块边界才能插入新请求，造成严重调度气泡。
- **步内动态收缩与异构块长**：一个块在去噪后期可能仅剩 2–3 个 `[MASK]` 未定稿，但在静态张量排布下仍被迫以完整块长 `B` 参与 GEMM 与注意力计算；混合场景下（Prefill + 不同剩余步数的 Denoising 块 + [[TiDAR-MLSys26]] 的拒绝截断），批内计算密度剧烈抖动，破坏 [[CUDA-Graph]] 捕获。

### 瓶颈 2：块内双向可变状态与跨块因果 KV 的显存/调度失配

块并行解码把序列状态撕裂成两种生命周期完全不同的内存对象，而现有 `PagedAttention` 与 `RadixCache` 全部按「不可变、只追加因果页」设计：
- **活跃可重写块（Mutable Denoising Block）**：长度固定为 `B`（或 TiDAR 的 `2B`），需双向/结构化掩码；每一步去噪都会原地覆写当前块的临时 K/V 与 mask token 状态，且在 [[TiDAR-MLSys26]] 拒绝采样发生时需回滚截断未接受尾部。
- **已固化因果块（Committed Causal Block）**：一旦当前块全部定稿（或经 AR 验证通过），即降级为**只读因果 KV 页**，可被后续块精确复用并参与 [[Prefix-Caching]]。
- **直接后果**：若强行复用 AR 引擎的 `PagedAttention`，要么把未定稿块写入公共 KV 页污染前缀树并在每步反复分配/拷贝页表，要么为草稿块单独维护独立缓冲区并在块提交时做额外前向重算或显存搬运。

---

## 3. 物理边界先算清：Roofline 算力-带宽账本

**本提案最核心的诚实约束**：块并行解码每步为每个请求送入 `B_eff` 个 token（Block-Diffusion 为 `B`，[[TiDAR-MLSys26]] 为 `2B`），在 batch 增大时会比 AR **提前一个数量级撞上 Compute Wall**。

对参数量 `P`、单参数字节数 `b_w`（BF16=2, FP8=1, FP4=0.5）的线性层，单步处理全 batch 总 token 数 `T_step = bs × B_eff` 时，算术强度 `AI = 2 · T_step / b_w`。令 `AI` 等于硬件 Ridge Point（`Peak TFLOPS / BW`），得临界步内总 token 数 `T_ridge = (b_w / 2) · (Peak / BW)`（FP8/FP4 算力翻倍与位宽减半恰好抵消，故同卡各精度 `T_ridge` 基本一致）：

| 实验室真机 | 架构 | BF16 / FP8 算力 | 显存带宽 | 临界 `T_ridge` (tokens/step) | `B = 32` 撞墙并发 `bs` | `B = 16` 撞墙并发 `bs` |
|---|---|---|---|---|---|---|
| **H20 (96GB)** | Hopper | 148 / 296 TFLOPS | 4.0 TB/s HBM3 | **37** | **`bs ≈ 1–2`**（极易撞墙！） | **`bs ≈ 2–3`** |
| **RTX 6000D (84GB*)** | Blackwell | 约 148 / 296 TFLOPS* | 约 1.4 TB/s GDDR7* | **约 106** | **`bs ≈ 3–4`** | **`bs ≈ 6–7`** |
| **A100 (80GB)** | Ampere | 312 TFLOPS (BF16) | 2.0 TB/s HBM2e | **156** | **`bs ≈ 5`** | **`bs ≈ 10`** |
| **L40S (48GB)** | Ada | 362 / 733 TFLOPS | 0.86 TB/s GDDR6 | **419** | **`bs ≈ 13`** | **`bs ≈ 26`** |
| *H100 SXM (参考)* | *Hopper* | *989 / 1979 TFLOPS* | *3.35 TB/s HBM3* | ***295*** | *`bs ≈ 8–9`*（吻合 [[CDLM-MLSys26]] §5.4） | *`bs ≈ 18`* |

> *注：RTX 6000D 受合规 TPP 约束，具体实测稠密算力与显存带宽以 Phase 0 `M1` 真机 cuBLAS/显存带宽实测校准为准（预期 `T_ridge` 落在 H20 与 A100 之间）。

**这张账本直接决定系统设计的生死线**：
1. **H20 的致命陷阱**：H20 是极端的「高带宽、低算力」卡（`T_ridge = 37`），单请求跑 `B = 32` 就已贴近线性层 Compute Wall；在 H20 上绝不能靠“线性层免费 token 槽”讲大 batch 吞吐故事！
2. **Diffusion-LLM Serving 真正赢过强 AR 基线（[[vLLM]] + 投机解码）的两个合法区间**：
   - **区间 A（低并发交互式延迟优化）**：在算力带宽比高的卡（L40S / RTX 6000D / H100）且 `bs × B_eff ≤ T_ridge`（通常 `bs = 1–16`）时，利用免费 token 槽换取 2–5× TPOT 下降；
   - **区间 B（超长上下文 Attention-Bound 区间）**：如 [[SparseSpec-MLSys26]] 实证，当输出/上下文超过 8K–16K 时，Attention 的 KV 加载占总耗时 **70%+** 成为新瓶颈；此时块内 `B` 个 token **共享一次历史 KV 读取**，即便在 H20 上线性层已接近饱和，只要 KV 带宽仍主导总延迟，块并行依然产生净吞吐与延迟红利。
3. **结论**：静态固定块长（`B = 32`）在高并发下必败给 AR；**原生运行时必须把 `T_ridge` 与实时 Attention/GEMM 占比写进调度器，作为一等反馈信号**。

---

## 4. 极简系统设计（仅 2 个核心原语，增量改造 [[SGLang]] / [[vLLM]]）

严禁堆砌模块。本运行时只需在 [[SGLang]]（或 [[vLLM]]）的调度器与 KV 管理器上增量注入 **2 个正交原语**，即可同时承载 Block-Diffusion（[[CDLM-MLSys26]] / `LLaDA 2.0`）与混合 AR-Diffusion（[[TiDAR-MLSys26]]）：

```mermaid
flowchart LR
    Req["多请求到达队列"] --> Sched["原语 1：Block-Level Continuous Batching<br/>+ Roofline 弹性块控 (动态调 B_eff)"]
    Sched -->|"按剩余活跃 token 紧凑拼接<br/>(消除 padding 气泡，分桶复用 CUDA Graph)"| Exec["统一块执行内核<br/>(FlexAttention / Triton 块因果+块内双向)"]
    Exec <-->|"原位读写 / 零拷贝固化"| Cache["原语 2：双态分页块缓存<br/>Mutable Denoising Page ↔ Committed Causal Page"]
    Cache -->|"块定稿 / 验证通过：仅改页表状态位"| Radix["只读因果 KV 池 (兼容 Prefix Caching)"]
```

### 原语 1：Block-Level Continuous Batching 与 Roofline 弹性块控

- **异步块收敛调度（Zero-Bubble Slot Recycling）**：将调度最小单元从「整请求步」改为「活跃块槽位（Active Block Slot）」。任一请求一旦触发块内全定稿或 `<eot>` 早停，下一迭代**立即**提交该块并切入下一块或腾出槽位接纳新请求，彻底消除跨请求 NFE 差异导致的等待气泡。
- **紧凑打包与分桶 [[CUDA-Graph]]**：同一批内不同请求处于不同块状态（Prefill 块 / 满载去噪块 / 仅剩少量 mask 的尾块 / TiDAR 验证+预草稿块）。运行时复用 [[Chunked-Prefill]] 的 Ragged Tensor 打包路径，将所有活跃 token 紧凑拼成一维序列（无 padding），按总 token 数 `T_step` 分桶（如 32/64/128/256）命中预捕获的 [[CUDA-Graph]]。
- **Roofline 感知弹性并发/块控（Compute-Aware Elastic Throttling）**：实时监控当前并发 `bs`、上下文长度 `L` 与目标卡的 `T_ridge`。**严格区分两类模型的合法降载方式，绝不破坏训练分布**：
  - 对**原生支持多块长/双模式的模型**（如 [[TiDAR-MLSys26]] 或多块长训练的 Block-Diffusion）：当 `bs × B` 越过 Compute Wall 且未进入 KV 带宽主导区时，按请求优先级动态收缩草稿块长（或平滑退化为纯因果 AR 解码）；
  - 对**固定块长 `B` 训练的 Block-Diffusion 模型**（不可随意篡改 `B` 否则质量崩塌）：改用**活跃槽位准入限流（Active-Slot Admission）+ 块内已定稿 token 剪枝压缩（仅对未定稿 `[MASK]` 位置做前向）**，将步内有效总 token 数 `T_step` 锚定在 `T_ridge` 附近，防止大 batch 盲目堆高算力排队延迟。

### 原语 2：双态分页块缓存（Dual-State Paged Block Cache）

在现有 `PagedAttention` / `RadixCache` 物理页池上，仅给每个物理页增加一个 **1-bit 状态标记（`MUTABLE` vs `COMMITTED`）**，页面大小与模型最小块粒度对齐（如 16 或 32 token）：
- **去噪/草稿期（`MUTABLE`）**：为每个活跃请求绑定 1 个（Block-Diffusion）或 2 个（TiDAR）`MUTABLE` 物理页。块内双向注意力直接读所有 `COMMITTED` 前缀页 + 原位覆写 `MUTABLE` 页的 K/V，**不向公共 Radix Tree 注册**，避免污染前缀缓存。
- **提交/回滚期（Zero-Copy Promotion / Eviction）**：
  - Block-Diffusion 块全部定稿后，用最后一步（或单次因果重算）的精确 KV **原位将页状态翻转 `MUTABLE → COMMITTED`** 并挂入前缀树，**零显存拷贝**；
  - [[TiDAR-MLSys26]] 验证后若仅接受 `k < B` 个 token，直接截断逻辑长度、回收多余槽位并原位固化前 `k` 个精确因果 KV（不重算任何已接受 token 的 KV，零回滚放大）。
- **内核极简落地**：注意力后端直接复用 [[Triton]] / `FlexAttention` 的块级混合掩码（前缀页全因果、尾部 `MUTABLE` 页块内双向），无需手写底层 PTX/SASS 算子。

| 阶段 / 形态 | `MUTABLE` 页行为 | 块提交 / 拒绝动作 | 额外 KV 重算 / 拷贝 |
|---|---|---|---|
| **Block-Diffusion**（[[CDLM-MLSys26]] / `LLaDA 2.0`） | 块内 `B` 个 token 双向注意力，每步原位覆写 K/V 与 mask 状态 | 全定稿或命中 `<eot>` 后，原位翻转 `MUTABLE → COMMITTED` 并挂入前缀树 | **0 显存拷贝**；仅尾步固化一次精确因果 KV |
| **混合 AR-Diffusion**（[[TiDAR-MLSys26]]） | 2 个活跃块：前块因果验证上轮草稿，后块双向预草稿 | 接受前 `k` 个 token 后原位固化前 `k` 槽，直接截断释放多余 `B - k` 槽 | **0 显存拷贝、0 已接受 KV 重算** |
| **高并发限载态**（`bs × B > T_ridge`） | 多块长/TiDAR 弹性缩块至 AR；固定块长 dLLM 启用活跃槽位限流，压低 `T_step` | 退化为标准因果页或分批提交，不破坏固定块长模型分布 | **0 额外开销** |

> **工程边界**：两项原语均作为 [[SGLang]] / [[vLLM]] 调度器与 KV 管理器的增量插件实现（不改模型权重、不重写底层张量并行与网络层），核心改动集中在请求状态机、Ragged 打包分桶与页表 1-bit 状态切换，保持代码侵入面极小，适合小 Lab 快速迭代与维护。

---

## 5. Phase 0（1–2 周）真机验真与硬性 Go / No-Go 止损线

依托实验室单台 **8×H20**、**8×RTX 6000D** 与 **8×L40S**（对照三档 `T_ridge = 37 / 106 / 419`），用 1–2 周跑完最硬的现实核验，**不写一行复杂调度器之前先定生死**：

1. **开源模型与强基线矩阵**：
   - **dLLM 被测对象**：`LLaDA-8B-Instruct`（加 `Fast-dLLM` 块缓存与 [[CDLM-MLSys26]] 块因果配方）、`Dream-7B-Instruct`，以及若开源权重可用则纳入 `TiDAR-8B` / `LLaDA 2.0`；
   - **强 AR 对照基线（绝不打弱基线）**：同尺寸 `Qwen3-8B` / `Llama3.1-8B` 运行于最新 [[vLLM]] / [[SGLang]]（开启 [[Chunked-Prefill]]、[[CUDA-Graph]]、FP8 与 EAGLE-3 / N-gram 投机解码，参考 [[SpecDecode-Bench-MLSys26]] 生产配置）。
2. **两周三项必测微基准（快速定生死）**：
   - **Week 1 · M1（跨卡 Roofline 实测曲线）**：在 H20 / RTX 6000D / L40S 上扫描 `bs ∈ {1, 2, 4, 8, 16, 32, 64}` × `B ∈ {4, 8, 16, 32}` × `L ∈ {1K, 4K, 16K}`，实测端到端 TPOT 与吞吐交叉点，验证 `T_ridge` 理论预测并绘制三张卡的真实胜负相图。
   - **Week 1 · M2（异步收敛气泡测绘）**：用 GSM8K / HumanEval / LiveCodeBench 真实混合请求流，统计同 batch 内请求级 NFE 分布方差，量化强锁步批处理下的算力空转占比（预期 >30%）与弹性块控的理论回收空间。
   - **Week 2 · M3（双态 KV 原型与内核开销）**：在 [[SGLang]] 或 [[vLLM]] 上用 `FlexAttention` / [[Triton]] 搭出最小双态页表原型，对比「原位翻转固化」与「独立草稿区拷贝/重算」的延迟和显存带宽占比，并验证分桶 [[CUDA-Graph]] 的捕获成功率。
3. **硬性 Go / No-Go 止损判据**：
   - **Go 条件（全部满足方立项）**：① 在 L40S / RTX 6000D 的 `bs = 1–16` 交互区间，块并行原型相对强 AR+SD 基线取得 **≥1.5× TPOT 加速**，且同 batch 异步调度消除 **≥25%** 的气泡损耗；② 弹性降块策略在高并发（`bs ≥ 32`）下能平滑贴合强 AR 基线（吞吐退化 **<5%**）；③ 在 16K+ 长上下文区间（含 H20）验证到 KV 共享读取带来的正收益。
   - **No-Go / 转向条件**：若实测显示（a）在 `bs ≥ 4` 时即便开弹性块控，现有开源 dLLM 的端到端质量-延迟帕累托前沿仍**全面劣于** `vLLM + EAGLE-3 / SparseSpec`；或（b）开源块因果模型在 >1K 输出上质量严重崩塌（重演 [[CDLM-MLSys26]] `Lg = 256` 局限），则**立即止损**：不再包装成通用高并发 Serving 引擎，转而聚焦 **2A（长 CoT 稀疏投机解码 [[SparseSpec-MLSys26]] 路线）**，或将 2B 收缩为「低并发高 SLA 代码补全 / 局部 Infilling 专用加速引擎」。

---

## 6. 审稿人最致命的三个灵魂拷问

1. **生态质疑：今天生产界到底谁在跑 Diffusion-LLM？这是不是在给没人用的模型写系统？**
   - **诚实回应**：纯全局双向 dLLM 确实没有生产 Serving 价值，因此我们**显式排除**它们。本运行时的核心抽象（**可变草稿页 ↔ 固化因果页 + 异步步长连续批处理**）并非绑定某一个短命模型，而是统一了 **Block-Diffusion（`LLaDA 2.0` / [[CDLM-MLSys26]]）**、**混合 AR-Diffusion（[[TiDAR-MLSys26]]）** 以及广义**多 token 并行草稿/块解码**三大演进方向；即便未来胜出的是混合 AR-Diffusion 而非纯 dLLM，这两个系统原语依然成立。但我们同时在 Phase 0 设下严格止损线，绝不强行鼓吹不成熟的纯 dLLM 生态。
2. **大 Batch 算力墙质疑：块并行吃光算力后，大 Batch 下岂不是比 AR 更慢？你们怎么自圆其说？**
   - **诚实回应**：完全正确——这正是我们专门列出 H20（`T_ridge = 37`）与 RTX 6000D（`T_ridge = 106`）精确 Roofline 账本的原因。本提案**绝不宣称**固定大块（`B = 32`）能在全并发区间打赢 AR；相反，这正是需要「原生 Serving 运行时」而非静态脚本的根本理由——单请求算法论文只看 `bs = 1`，而系统运行时通过 **Roofline 感知弹性块控**在低并发/长上下文吃满块并行红利，在算力饱和区自动缩块或退化，把「大 batch 反而变慢」的灾难变成有界平滑退化。
3. **增量价值质疑：已有 `Fast-dLLM`、`dLLM-Cache` 以及 [[SGLang]] 对 dLLM 的初步接入，你们的本质区别是什么？**
   - **诚实回应**：`Fast-dLLM` 与 `dLLM-Cache` 属于**单请求、无状态近似缓存算法**（复用陈旧 KV 并周期性刷新，不处理多请求并发调度与前缀复用）；而现有 [[SGLang]] / [[vLLM]] 对 dLLM 的实验性适配仍套用 AR 的锁步批处理与静态页表，既未解决同 batch 异步 NFE 收敛气泡，也未做硬件 `T_ridge` 感知的弹性块长调控与 `MUTABLE ↔ COMMITTED` 零拷贝原位固化。我们的贡献清晰切在 **多请求高并发 Serving 运行时层**，且直接复用它们的模型与内核生态，而非另起炉灶。
