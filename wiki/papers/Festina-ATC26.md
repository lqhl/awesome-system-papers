---
type: paper
title: Festina：共享 GPU 上无服务器 LLM 推理的能耗感知调度
full_title: "Energy-Aware Scheduling for Serverless LLM Serving on Shared GPUs"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857091.pdf]]"
source_md: "[[3828523.3857091.md]]"
tags: [llm-serving, serverless-llm, energy-efficiency, dvfs, gpu-sharing, sm-partitioning]
updated: 2026-11-29
---

# Festina：共享 GPU 上无服务器 LLM 推理的能耗感知调度

> **原题**：Energy-Aware Scheduling for Serverless LLM Serving on Shared GPUs

## 核心问题与洞察

无服务器（Serverless）LLM 推理平台通过弹性扩缩容与多模型共享单块 GPU（spatial sharing）来应对剧烈的流量波峰波谷（如 Azure Conversation 峰值达均值的 1.7×、谷值的 3.3×，Azure Coding 峰值更达谷值的 34.6×，§1）。随着推理规模扩大，GPU 在接近 TDP 上限（如 NVIDIA H100 高达 700 W）的高功耗区间运行导致集群能耗急剧攀升（§1）。现有推理系统主要面向吞吐量、显存利用率或 SLO 达成率优化，通常将 GPU 频率交由默认硬件策略控制，导致以下实证发现与深层耦合矛盾（§2）：

1. **观测一——充裕的 SLO 裕量（slack）被默认高频策略白白浪费（§2.1, 图 1–2）**：在 8 卡 H100 上运行 `MuxServe` 与 `Aegaeon` 时，GPU 频率几乎全程锁定在 TDP 上限附近的 1635 MHz（图 1），但请求实际延迟远低于 TTFT/TBT SLO 上限——`MuxServe` 中最重的 Mistral-24B 最坏情况下仍保有至少 24% 的延迟裕量，而 PD 分离的 `Aegaeon` 更保有超过 52% 的裕量（图 2）。
2. **观测二——U 形能耗曲线的最优频点随模型、阶段与负载动态漂移（§2.2, 图 3）**：基于 $Energy = Power \times Time$（式 1），单模型在 prefill（至少省 16%）与 decode（至少省 27%）阶段均存在中间能耗最优点（sweet spot）。然而该最优点对**工作负载强度**（输入越长越偏好高频）、**执行阶段**（计算密集型 prefill 偏好高于访存受限型 decode 的频率）与**模型规模**（大模型偏好更高频）高度敏感。当多模型共置在同一块仅暴露**单一设备级全局频点**的 GPU 上时，高频偏好负载会绑架低频偏好负载——例如强制 Qwen2.5 与 Llama2 运行在 Mistral 的最优频点上会导致额外 10%–16% 的能耗浪费。
3. **观测三——单独调频不足，必须与 SM 划分及集群缩容协同（§1, §2.3, 图 4）**：在 GPU 共享环境下，SM 分配比例直接决定各并发任务的执行时间，进而改变每个频点的能耗收益。实测表明：在延迟最优的 SM 划分下仅做频率调优（S2）比性能优先基线（S1）节能 17%；而**联合重构 SM 划分与频率（S3）可额外再降低 8% 能耗**（例如 1024 输入 / 128 输出下，最优配置从 S2 的 30-30-40 SMs @ 1155 MHz 迁移至 S3 的 20-40-40 SMs @ 1065 MHz）。此外，低负载下的集群主动缩容（scale-in）若仅做常规装箱，可能破坏共置模型的频率亲和性或引入高昂迁移开销。

**核心洞察**：共享 GPU 场景下的无服务器 LLM 节能无法退化为单机/单实例 DVFS，而是一个涵盖**请求分发（空间对齐）、阶段感知批调度与 SM/频率联合控制（时间适应）、以及频率亲和型工作负载整合（集群缩容）**的多时间尺度耦合调度问题（§1, 表 1）。据此，作者基于 `vLLM` 构建了两层能耗优先控制面 **Festina**。

---

## 核心设计

Festina 采用「离线一次剖析 + 全局轻量化分发 + 本地阶段感知调度 + 周期性 EWR 感知整合」的两层架构（§3.1, 图 5）：

### 1. 一次离线剖析与长度预测（§3.2, 图 6–7）

- **三维查找表（LUT）构建（§3.2.1）**：针对每种 GPU SKU 与模型，一次性网格遍历 **GPU 频率**（795–1635 MHz，步长 90 MHz；下界取自 `EVeREST`，低于 795 MHz 降压收益趋零；90 MHz 粗粒度相对 15 MHz 细粒度带来约 5% 能耗偏差但可削减约 6× 剖析开销）、**SM 分配比例**（10%–100%，步长 10%）与**输入序列长度**（256–8192 tokens），记录 TTFT、TBT、平均功耗及模型权重单次加载耗时，未覆盖长度通过多项式回归插值。单卡单模型剖析可在 40 分钟内完成。
- **输出 Token 长度预测（§3.2.2, 图 7）**：复用现有响应长度预测器预估 decode 时长。实测绝大多数样本相对误差在 5% 以内（仅 2% 误差超过 +5%），因此调度器统一预留 **5% 显存安全缓冲**，无需大量过度预留。

### 2. 全局调度器：频率感知的轻量级请求分发（§3.3, 图 6）

在 10,000 卡规模下分发延迟低于 1 ms，包含三阶段：

1. **轮询式 SLO 可行性检查**：根据输入长度与加 5% 缓冲的预测输出长度算出显存需求 $Req_{mem}$；轮询各本地调度器获取满足 $Req_{mem}$ 的最早可用时间戳 $T_{avail}$ 及届时空闲 SM 比例 $SM_{free}$；查 LUT 判断 GPU 在当前频率 $F_{curr}$ 下从 $T_{avail}$ 起以 $SM_{free}$ 执行是否满足 TTFT/TBT SLO，过滤出可行集 $C$。
2. **能耗最小化 GPU 选择（式 2–3）**：对每个 $GPU_k \in C$ 查表计算预期能耗 $E^k = Power(f_k) \times Latency(f_k, S_k, Req_{in}, Req_{out})$ 并选择最小者。由于能耗对频率呈 U 形凸函数，该目标天然促使请求落到当前频率与其最优频点最匹配的 GPU 上。当多个候选能耗差距在 2% 以内时，依次按最大空闲显存、最大 $SM_{free}$ 打破平局。
3. **回退与扩容（Fallback & Scaling）**：若 $C$ 为空，按 $T_{avail}$ 升序评估将候选 GPU 升频至 TDP 上限 $F_{max}=1635$ MHz 后是否可行；若仍无解，则触发 scale-out 激活新 GPU，并查 LUT 为其设定该负载下的最节能初始频点。

### 3. 本地调度器：阶段感知批处理与 SM–频率联合适配（§3.4, 图 8）

为避免长 prefill 阻塞短 decode（两者截止期分处秒级与毫秒级），本地调度器在单卡上实现乱序交错执行：

- **统一紧迫度评分（Slack Consumption Ratio，式 4）**：
  $$\mathrm{Score}_{task} = \frac{\mathrm{Latency}(task)}{\mathrm{Slack}_{task} - \beta \cdot \mathrm{Age}_{task}}$$
  其中 decode 任务设 $\beta=0$（持续活跃、每步重评），prefill 任务设 $\beta=1$（随等待时间 $\mathrm{Age}_{task}$ 老化，避免饥饿）。
- **无队头阻塞的任务组批**：按 $\mathrm{Score}_{task}$ 降序从统一就绪队列选取任务；当剩余 SM 或显存不足以容纳队首大任务（如 P1 需 50% SM 而仅剩 40%）时，跳过并继续调度后续可容纳任务（如 P3），兼顾资源碎片回收与 HOL 阻塞缓解。
- **轻量级联合频率–SM 扫描**：利用 GPU 离散合法频点较少（通常少于 10 档）的特点，每轮遍历全部候选频点 $f \in \mathcal{F}$，查 LUT 计算批次内每个任务满足各自截止期所需的最小 SM 比例；若总需求小于 100% SM，则估算总能耗并选出能耗最低的 `(频率, SM 划分)` 组合（通过 CUDA MPS 执行）。整体复杂度仅 $O(|\mathcal{F}| \cdot N)$，运行时开销约 0.1 ms。
- **低估纠偏机制**：若因输出长度低估触发 OOM，立即将该请求提升至最高优先级；若仍缺显存，则驱逐重计算代价最小的运行中请求。

### 4. 集群级整合：EWR 感知的负载替换与主动缩容（§3.5, 图 9, 算法 1）

针对低负载时期 HBM 等静态功耗占比攀升的问题，Festina 在某实例 keep-alive 定时器过期时检查并执行基于 **Energy Waste Ratio (EWR)** 的整合：

- **EWR 指标定义（式 5–7）**：基于动态功耗近似立方律（$P \propto f^3$），将多模型共置导致的频率偏斜浪费量化为 $E_{waste} = \sum_g \sum_{l \in g} t_l \cdot (F_g^3 - F_l^3)$（$F_g$ 为卡上共置模型最高频点，$F_l$ 为模型 $l$ 的理想频点），并定义理想无偏斜能耗 $E_{optimal} = \sum_g \sum_{l \in g} t_l \cdot F_l^3$，进而得到归一化指标 $\mathrm{EWR} = E_{waste} / E_{optimal}$。
- **三阶段替换算法（算法 1, 图 9）**：
  1. *资源画像*：统计过去 $\Delta=5$ 分钟平均输入/输出长度，查 LUT 得 prefill/decode 最优配置后按时间加权计算统一 $SM_l$（式 8），并由 Little's Law（$N_{conc} = \lambda \cdot \mathcal{W}$）推导显存需求 $M_l = \mathrm{Weights} + N_{conc} \cdot \mathrm{Size}_{KV}$。
  2. *容量规划*：在 SM 与显存上分别预留 $\delta=5\%$ 防抖动安全裕量（$SM_{eff}, M_{eff}$），通过 Best-Fit Decreasing 求解所需最少 GPU 数下界 $N_{min} = \max(N_{sm}, N_{mem})$。仅当 $N_{min} < N_{active}$ 时执行整合以停用多余 GPU。
  3. *EWR 最小化放置与交换*：将模型按 $F_l$ 排序，优先直放频率最接近的目标 GPU（Direct Placement）；若目标 GPU 资源满载，则评估将其上 $F_l$ 最低的“离群”驻留模型 $l_{out}$ 迁移至次近候选 GPU（EWR-Driven Swapping），仅在资源满足且降低总 $E_{waste}$ 时执行交换；若均不可行则顺延回退或激活新卡。

---

## 关键证据

作者在 **8× NVIDIA H100（NVLink 互联，MPS 隔离）** 集群上基于 `vLLM`、`asyncio` 与 `pyNVML` 实现 Festina（约 2,800 行 Python 与 CUDA/C++），使用 3B–14B 规模的 Qwen、Llama、Yi、Mistral 模型与 ShareGPT 及其缩放变体，遵循 `DynamoLLM` 的 TTFT/TBT SLO 标准（表 2）展开评估（§4）：

| 对比维度 / 实验场景 | 核心对比基线 | 关键量化结果 | 出处 |
| :--- | :--- | :--- | :--- |
| **端到端归一化能耗** | `ServerlessLLM`, `MuxServe`, `Dilu`, `Aegaeon`, `AegVoltana` | 基线能耗最高达 Festina 的 **1.56×**（ServerlessLLM）、**1.37×**（MuxServe）、**1.36×**（Dilu）、**1.31×**（Aegaeon）、**1.30×**（AegVoltana）；高负载下至少省 **22%**；模拟 HBM 调频/关停的 `Festina+` 最高省 **48%** | §4.2.1, 图 10 |
| **频率偏斜（EWR）** | `Aegaeon`, `AegVoltana`（32 LLMs, RPS=2.5） | Festina 平均 EWR 为 **0.71**，相较 `AegVoltana`（4.96）和 `Aegaeon`（5.18）降低超过 **85%**（逾 7×） | §4.2.1, 图 12 |
| **SLO 达成率** | 全量 5 个 SOTA 基线 | 优于 `ServerlessLLM` 最多 **27%**、优于 `MuxServe` 最多 **16%**、优于 `Dilu` 最多 **4%**；与 PD 分离的 `Aegaeon` / `AegVoltana` 差距分别控制在 **2%** 与 **1%** 以内 | §4.2.2, 图 11 |
| **模块消融贡献** | Stage-1 至 Stage-6 渐进启用（归一化至 Stage-5） | 频率感知分发 **降约 12%** → 运行时 SM/频率联合调节 **再降 25%** → 传统 SLO 放置 **降 2%** → EWR 感知放置 **再降 11%** → 模拟空闲降频/关停 **再降 16%** | §4.3, 图 14 |
| **极端偏斜负载** | `Aegaeon`（`ShareGPT-ix2` / `ShareGPT-ox2`） | Prefill 偏重（`ix2`）节能 **18%–30%** 且 SLO 持平；Decode 偏重（`ox2`）节能 **28%–35%**，且高负载（32 LLMs @ 2.5 RPS）下因弹性利用空闲 SM 而反超 `Aegaeon` SLO 达成率 | §4.4, 图 13 |
| **PD 分离架构扩展** | PD 混部（PD-A）vs. PD 分离（PD-D） | PD-D 因隔离阶段频点冲突**额外节能 7%**，但受限于实验床未优化的 KV Cache 传输开销，SLO 达成率小幅下降约 **1.5%** | §4.4, 图 15 |

---

## 隐含假设与批判性分析

1. **单卡多模型容纳假设与更大模型边界**：实验仅覆盖 3B–14B 参数量的单卡模型（§4.1），因为 Festina 的核心前提是单块 H100 可同时共置多个模型实例。对于需要跨多卡张量并行（TP）或流水线并行（PP）的超大模型（以及 MoE 路由通信同步），多卡间的时钟同步与 SM 隔离语义会大幅复杂化，本文并未验证。
2. **MPS 静态粒度的隔离开销与非均匀干扰**：实验依赖 NVIDIA MPS 进行 SM 划分（10% 步长）与 `pyNVML` 调频。MPS 仅隔离计算流处理器，对共享的显存带宽、L2 Cache 与 PCIe/NVLink 互连缺乏强隔离；在混部高并发 prefill 与 decode 时（§4.2.2 亦承认 PD 混部存在批内干扰导致比 `Aegaeon` 低约 1%–2% SLO 达成率），离线 LUT 单模型剖析值与真实多模型共置时的访存争用延迟可能出现偏差。
3. **离线 LUT 维度爆炸与连续批处理动态性**：§3.2.1 称“服务器商 GPU SKU 与模型种类有限”，但实际生产环境中存在大量微调变体（LoRA/量化版本）、不同 batch size 与混合上下文长度。本文 LUT 以 `(Frequency, SM%, Input Length)` 为三维索引并用单任务特征叠加估算（§3.2–§3.4），面对多请求混合 continuous batching 时的非线性访存冲突或 KV Cache 命中率变化，依赖 5% 显存缓冲与回退降频/升频纠偏，在极高突发度下仍有触发保守升频而损失节能空间的风险。
4. **“最多节能 56%”的口径细节与迁移实现缺口**：Abstract 与 §1/§6 宣称“reduces energy consumption by up to 56%”，但 §4.2.1 正文给出的指标是归一化能耗比 $\mathrm{Baseline} / \mathrm{Festina}$ 最高为 **1.56×**（即相对 `ServerlessLLM` 实际节能约为 $(1.56 - 1)/1.56 \approx 35.9\%$），这与 `Festina+` 在高负载下提到的 48% 节能需区分阅读。此外，§3.1 概要中提及“利用图算法构建传输规划并选择性保留临近完成请求避免迁移”，但 §3.5 与算法 1 实际以 keep-alive 定时器过期后的无请求残留替换为触发时机，并未给出活跃请求（含 KV Cache）在线图规划迁移的具体算法与带宽开销评测。

---

## 关联脉络

- **与能耗感知 [[LLM-Serving]] 系统的承接与超越**：在 `DynamoLLM`、`GreenLLM`、`VoltanaLLM` 等探索单实例/静态池 [[DVFS]] 节能的工作之后，本文（与同属资源池化节能方向的探索一道）首次系统刻画了**多模型空间共享（[[GPU-Sharing]]）**下“单一设备级频点”与“异构负载/阶段漂移”之间的根本冲突，通过把频率控制从单卡外置插件推进到全球分发—本地联合调度的控制面核心，消除了单纯叠加 DVFS（如 `AegVoltana`）时的 EWR 浪费（§5, 表 1）。
- **与空间复用及 [[Disaggregated-Serving|PD 分离]] 架构的关系**：相较于只追逐吞吐与延迟的共置系统（`ServerlessLLM`、`MuxServe`、`Dilu`）及 PD 分离系统（`Aegaeon`），Festina 在混部模式下通过动态 SM 借用克服了静态 P/D 分区在 decode 突发时的刚性瓶颈（§4.4），同时在扩展实验（图 15）中证明 **PD 分离与频率控制具有天然互补性**（可额外降耗 7%），这为后续将精细 [[KV-Cache]] 传输优化与 EWR 调度结合指明了方向。
- **与 [[vLLM]] 生态的工程融合**：Festina 直接建立在 [[vLLM]]（PagedAttention / FlashAttention）之上，通过 `pyNVML` 与 CUDA MPS 在不改动底层算子内核的前提下实现毫秒级细粒度能耗闭环，也为未来硬件支持动态 HBM 调频或更深层极速休眠（即文中 `Festina+` 所指出的 16% 额外静态功耗收益）预留了调度接口（§4.3）。
