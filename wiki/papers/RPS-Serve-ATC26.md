---
type: paper
title: RPS-Serve：面向多模态大语言模型推理的模态感知调度
full_title: "Rocks, Pebbles and Sand: Modality-aware Scheduling for Multimodal Large Language Model Inference"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857088.pdf]]"
source_md: "[[3828523.3857088.md]]"
tags: [multimodal-llm, inference-serving, scheduling, gpu-utilization, hol-blocking]
updated: 2026-11-29
---

# RPS-Serve：面向多模态大语言模型推理的模态感知调度

> **原题**：Rocks, Pebbles and Sand: Modality-aware Scheduling for Multimodal Large Language Model Inference

## 核心问题与洞察

多模态大语言模型（MLLM，如 LLaVA、InternVL、Gemma、Qwen）在输入进入 LLM 后端之前，还需经历视觉预处理与视觉编码（vision encoding）阶段（§2.1，图 1）。与同质化的纯文本负载不同，多模态推理请求在时间与空间维度上呈现跨数量级的极端异构性、突发性与重尾特征（§2.2，图 2）：
- **显存占用（KV Cache token 数）**：文本请求通常仅占约 10 至 $10^4$ tokens；图像请求由于视觉编码器采用固定分辨率切分/patch 化，高度集中于 $10^3\text{–}10^4$ tokens；视频请求由多帧图像构成，可达 $10^4\text{–}10^5$ tokens 甚至更高。但不同模态之间存在交叠，例如超长文本可接近图像或视频开销，短视频也可能与图像相当。
- **TTFT 延迟与阶段构成**：文本请求 TTFT 通常为 0.01–0.1 秒，图像通常低于 1 秒，视频则达 1–10 秒且视觉模态均存在明显长尾。更重要的是，prefill 阶段耗时中视觉编码与 LLM prefill 的占比高度依赖具体模型架构（图 3）：InternVL-38B 与 Gemma-31B 拥有较高的视觉编码开销（Gemma-31B 甚至以编码为主导），而 LLaVA-72B 与 Qwen-27B 的视觉编码占比极小，主要由 LLM prefill 主导。

这种极端异构性使现有服务系统陷入「性能与资源效率难以兼得」的两难境地（§2.3，图 4）：
1. **单体式部署（如 [[vLLM]] 默认 FCFS）**：在 4 张 H100 上采用全卡 TP4 可将 GPU 空闲率压低至约 1–18%，但体积庞大的图像/视频请求会垄断 GPU 计算与显存，导致严重队头阻塞（[[Head-of-Line-Blocking]]），破坏轻量级文本请求的低延迟体验。
2. **分离式架构（[[Disaggregated-Serving]]，如 [[ModServe]]、[[EPD]]、[[ElasticMM]]）**：将视觉编码器与 LLM prefill/decode 拆分到独立 GPU 上执行。虽然在大规模集群（如多达 128 张 GPU）中可行，但在更常见的中等规模部署（如 4-GPU 节点采用 `2E + 2P/D` 切分）下会造成严重资源碎片化——跨阶段资源无法动态共享，导致约 60–70% 的聚合 GPU 算力长期闲置，且仅对编码主导模型（如 InternVL-38B）带来收益，在 LLM prefill 主导模型（如 LLaVA-72B）上反而使归一化延迟恶化最多 50%。

**核心洞察**：在中等规模共享 GPU 池中，消除队头阻塞未必需要物理隔离硬件阶段；可以将异构多模态请求抽象为**巨石（Rocks，高延迟大内存，如视频/超长文本）、卵石（Pebbles，中等开销，如图像/短视频）与沙砾（Sand，轻量且延迟敏感，如短文本）**。只要依据与「模型–模态」强相关的实际 GPU 准入成本（而非仅靠原始输入模态）进行聚类分层，并利用优先级调度、动态老化（aging）以及 chunked prefill 边界让「沙砾」迅速穿流过「卵石」与「巨石」之间的缝隙，即可在单一共享 GPU 集群上同时实现高 GPU 利用率与低延迟响应。

---

## 核心设计

RPS-Serve 采用前后端协同的模态感知调度框架（§3.1，图 5），对应两项核心设计目标：**[O1] 高性能多模态推理**（优先保障延迟敏感的轻量请求，同时对重型请求实行受控调度）与 **[O2] 高资源效率**（最大化现有 GPU 利用率，避免因阶段拆分导致算力闲置）。

### 1. 前端输入处理：画像、准入成本估计与聚类分层（§3.2–§3.4）

- **Workload Profiler（离线性能画像，§3.2）**：在模型注册时单请求无干扰运行一次，针对每种「模型–模态」组合采集不同长度文本、不同尺寸图像与视频的 GPU 视觉编码耗时、LLM prefill 耗时及生成的视觉/文本 token 数量，为估计器和分类器提供训练数据。
- **Impact Estimator（GPU 准入成本估计，§3.3，图 6）**：用请求在 prefill 阶段的（GPU 延迟, 显存占用）二元组刻画准入成本（排除 CPU 侧预处理）。其中显存占用以 prefill token 数代理 KV Cache 规模；GPU prefill 延迟则因模型和模态差异采用差异化轻量模型——文本使用线性回归，图像与视频则使用 **90 分位回归（quantile regression）** 以避免低估高开销视觉请求带来的阻塞风险（图 6 验证各模型各模态 MAE 相对于图 3 总耗时保持在较低水平）。
- **Request Classifier（基于准入成本的轻量聚类，§3.4，图 7）**：不采用「text→Sand、image→Pebbles、video→Rocks」的静态映射，而是对标准化后的 `(latency, memory)` 预测特征在离线阶段执行 $k=3$ 的 $k$-means 聚类，按质心 `latency + memory` 升序赋予 Sand、Pebbles、Rocks 标签；线上根据欧氏距离将新请求分派至最近质心。图 7 展示了该机制能正确将超长文本划入 Rocks、将短视频划入 Pebbles，避免模态内部重尾导致的误判。

### 2. 后端请求调度：分队列优先级调节与动态批组装（§3.5–§3.7）

- **Queue Manager（多队列管理，§3.6）**：为 Sand、Pebbles、Rocks 分别维护独立队列，解耦类别划分与调度顺序，并持续跟踪各队列长度、请求等待时间等实时状态。
- **Priority Regulator（带队列压力的老化优先级，§3.5）**：在每次调度迭代 $i$，按如下公式动态更新请求 $r$（所属类别 $c \in \{\text{Sand}, \text{Pebbles}, \text{Rocks}\}$）的优先级：
  $$\text{Priority}_r(i) = \text{StaticPriority}_c + \left(1 - e^{-k_c(i) \cdot \text{waiting\_time}_r(i)^{p_c}}\right)$$
  其中 $\text{StaticPriority}_c$ 确立 $\text{Sand} > \text{Pebbles} > \text{Rocks}$ 的基础层级；老化项取值落在 $[0, 1)$ 且随等待时间 $\text{waiting\_time}_r(i) = t_i - t_{\text{arrival}}(r)$ 单调递增（天然在同类别内维持 FCFS 顺序）；$k_c(i)$ 反映队列长度与平均等待时间构成的队列压力；$p_c$ 控制老化增长速率（$\text{Sand} > \text{Pebbles} > \text{Rocks}$）。由于老化项上界趋近于 1，长期等待的 Pebbles 与 Rocks 最终也能超越新到达的 Sand，防止饥饿（§4.1 给出的实验配置参数为 Sand `(0.1, 3.5, 0.05)`、Pebbles `(0.05, 2.5, 0.003)`、Rocks `(0, 1.1, 0.00075)`）。
- **Scheduler 与 vLLM 集成实现（§3.7，§4.1，图 8）**：每次迭代按全局跨队列优先级从各队首挑选请求进入执行批次，支持准入（prefill 或恢复 decode）、延迟或抢占。系统基于 [[vLLM]] 0.21.1（V1 引擎）实现，将上述优先级转化为 vLLM 调度器分值 $\text{Score}_r(i) = -\log(\text{Priority}_r(i))$；沿用 vLLM 默认的基于重计算（recomputation）的抢占机制与 [[Chunked-Prefill]] 配置，从而直接借助 chunk 边界让轻量级 Sand 请求穿插进长 Rock 请求的 prefill 过程执行（图 8）。

---

## 关键证据

论文在配备 4× NVIDIA H100（96GB）、双路 Intel Xeon Platinum 8592+ 与 1TB 主存的服务器上，使用 5 个不同家族与规模的 MLLM（LLaVA-7B、LLaVA-72B、InternVL3.5-38B、Gemma4-31B、Qwen3.5-27B），构建了包含 40% 短文本、30% 长文本（>1K tokens）、20% 图像与 10% 视频的 Poisson 混合负载（数据源自 ShareGPT、LLaVA-Instruct 与 LLaVA-Video），并与 [[vLLM]]（全卡 TP）、[[ModServe]]（基于 vLLM disaggregated encoder 复现，按表 1 均分 GPU 为 E 与 P/D）及 `ModServe & RPS` 展开对比（§4.1–§4.4）：

| 评估维度 | 实验条件与对比对象 | 核心量化结论 |
|---|---|---|
| **性能–利用率权衡（§4.2，图 9）** | 4× H100，覆盖全部 5 个模型，对比 vLLM 与 ModServe | RPS-Serve 处于 Pareto 最优前沿：相比 vLLM 归一化延迟降低 **5–30%** 且 GPU 空闲率保持在 **1–15%**；相比 ModServe（60–80% GPU 空闲率，且在 LLaVA-72B 上慢最多 50%），跨模型平均提升 GPU 利用率 **65%**，平均 TTFT 最高降低 **9.3×** |
| **与分离式架构解耦对比（§4.2，图 9）** | 为 ModServe 加入 RPS-Serve 调度（`ModServe & RPS`） | `ModServe & RPS` 相比原 ModServe 提速 **25–40%**（LLaVA-72B/Gemma-31B 最多 40%，InternVL-38B 约 25%），但 GPU 利用率仍受制于物理拆分，证明模态感知调度是性能提升的主因 |
| **负载与 GPU 扩展性（§4.2，图 10）** | LLaVA-7B（1/2/4 GPU）与 LLaVA-72B（2/4 GPU）随请求率上升 | LLaVA-7B 在不同 GPU 预算与高负载下归一化延迟较所有基线降低最多 **70%**；LLaVA-72B 在 2 GPU 高负载下比 vLLM 快 **40%**，在 4 GPU 下比 ModServe 快 **40%** |
| **尾延迟与分模态 TTFT（§4.2，图 11–12）** | LLaVA-72B on 4× H100，统计均值与 P90/P95/P99 | 平均 TTFT 较 ModServe 降低 **9.3×**（28 秒降至 3 秒），尾部 TTFT 维持在 3–18 秒（ModServe 达 48–82 秒）；文本 TTFT 均值 **1.96 秒**、P99 **3.7 秒**（ModServe 超 25 秒）；图像 TTFT 较 vLLM 降 **3–10 秒**；视频 TTFT 有意识地比 vLLM 略增约 1.5–3 秒 |
| **Goodput 与 SLO 违约（§4.2，图 13）** | LLaVA-72B on 4× H100，基准 SLO 为 text 0.53s / image 0.69s / video 1.58s（缩放 1×–4×） | RPS-Serve 在所有 SLO 尺度下取得最高 goodput，并将 SLO 违约严重度较分离基线降低 **2–3×** |
| **消融实验（§4.3，图 14）** | LLaVA-7B 单卡，对比朴素模态分类、纯静态优先级、纯老化与 EDF | 成本感知聚类比朴素模态分类平均降低 TTFT 最多 **1.8 秒**、P99 降低最多 **2.8 秒**；结合静态优先级与老化显著优于所有单因素及显式 deadline 的 EDF（图像 P99 较 EDF 降最多 **3.5 秒**，文本均值低于 700 ms） |
| **敏感性分析（§4.4，图 15–16）** | 变化多模态比例与负载（图 15）；调整聚类数 $k=2\text{–}5$（Qwen-27B 单卡 P95 TTFT，图 16） | 随图像/视频占比上升，文本 TTFT 始终保持最低；$k=3$ 为最优平衡点（$k=2$ 将文本与图像混为一类导致文本恶化，$k=4,5$ 细分无益于文本且推高视觉请求延迟） |

---

## 隐含假设与批判性分析

1. **单机中等规模共享池的适用边界**：全文评估集中在单节点 1–4 张 H100 环境（表 1）。当部署规模扩展至数十或上百张 GPU，或超大模型需要跨节点流水线/张量并行时，分离式架构（如 [[ModServe]]、[[EPD]]）能够按节点池弹性配比、避免跨节点 TP 通信瓶颈的优势会重新凸显，此时共享池调度与跨节点分离架构的权衡尚未得到实证。
2. **重计算抢占带来的尾 TPOT 代价**：RPS-Serve 直接复用 [[vLLM]] 的重计算式抢占（§4.1）。实验（图 11）已反映出：为了压低 Sand 的 TTFT，被抢占的 Rocks/Pebbles 请求在平均与尾部（尤其对比分离基线）承受了更高的 TPOT 延迟。在高并发视频负载下，频繁中断并重算长上下文 KV Cache 可能引入额外算力浪费，后续有待结合显存卸载（offloading）或选择性挂起策略缓解。
3. **离线静态画像与手工超参数的分布敏感性**：Impact Estimator 与 Request Classifier 依赖离线单请求画像数据集（§3.2–§3.4），Priority Regulator 的三组 `(StaticPriority, p, k)` 也为手工经验配置（§4.1）。若线上出现显著分布漂移（如超高分辨率多图交错输入或新模态接入），或不同客户存在差异化 SLO 权重，静态质心与固定老化参数可能出现偏差，需要引入在线反馈校准。
4. **未对解码生成长度进行显式建模**：准入成本仅估计 prefill 阶段的延迟与初始 token 显存（§3.3），未预测输出序列长度。尽管这避免了复杂长度预测器开销并在对比中优于 EDF（§4.3），但若某一轻量级输入触发极长文本生成，其持续膨胀的 KV Cache 仍可能推高后期抢占概率。
5. **仅覆盖视觉–文本输入与文本输出，且部分基线为复现实现**：系统目前聚焦文本、图像与视频输入以及纯文本输出，尚未验证音频、3D 输入或 any-to-any 多模态输出场景（§4.5）；此外，由于 ModServe 未开源，对比基线是通过 vLLM disaggregated encoder 机制自行构建（§4.1），未直接与 [[ElasticMM]] 等具备全阶段弹性扩缩容能力的原生代码库同台对比。

---

## 关联脉络

- **从文本长短混合调度到多模态异构调度**：[[Sarathi-Serve]] 与 [[vLLM]] 的 [[Chunked-Prefill]] 缓解了长文本 prefill 对解码的阻塞，[[FastServe]]、Tempo、SOLA 等探索了抢占或 SLO 感知队列调度；RPS-Serve 指出纯文本长度代理指标在视觉编码开销差异巨大的 MLLM 中失效，因而引入模型与模态感知的准入成本估计及三层聚类抽象（§3.3–§3.4，§5）。
- **与分离式多模态服务架构的互补与替代**：[[DistServe]]、[[Splitwise]] 与 [[Mooncake]] 将 prefill/decode 分离理念引入文本推理，[[ModServe]]、[[EPD]] 与 [[ElasticMM]] 进一步将视觉编码分离出来。RPS-Serve 揭示了分离方案在中等 GPU 规模下的低利用率陷阱，同时通过 `ModServe & RPS` 实验表明其调度层既可独立替代硬件分离，也可叠加以提升分离系统本身的性能（§2.3，§4.2）。
- **与多模态负载刻画及显存优化的协同**：Workload 设计承接了 ServeGen 对生产多模态突发特征（视频作为帧突发）的刻画（§4.1）；而与视觉 token 剪枝或弹性缓存等模型相关优化（如 Elastic Cache、Inf-MLLM）以及作者前作视频帧采样优化相比，RPS-Serve 作为纯调度层正交于模型压缩技术，且保留了完整模型精度（§5）。
