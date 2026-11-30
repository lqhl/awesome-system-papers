---
type: entity
title: RULER
kind: benchmark
aliases: ["RULER"]
tags: [benchmark, long-context-inference, llm-serving, kv-cache, sparse-attention, quantization]
updated: 2026-11-30
---

# RULER

**RULER**（*RULER: What’s the Real Context Size of Your Long-Context Language Models?*，COLM 2024）是一个面向大语言模型长上下文能力评测的**合成式、长度可控基准测试集**。针对传统“大海捞针”（Needle-in-a-Haystack, NIAH）仅能检验单一精确匹配检索的局限，RULER 扩展出包含 **13 项任务**的多维评测套件，覆盖检索（retrieval，如多键检索 MK3）、多跳追踪（multi-hop tracing，如变量追踪 VT）、聚合（aggregation，如高频词提取 FWE）以及问答等复杂上下文推理模式，并支持在 8K 至 128K 乃至更长区间内精确合成指定长度的输入序列。

在 USENIX ATC 2026 的 LLM 推理与 KV Cache 系统研究中，RULER 不仅是检验 [[Sparse-Attention|稀疏注意力]] 与低比特 [[Quantization|KV 量化]] 是否“真保精度”的试金石，也因其**精确可控的输入序列长度**而被广泛用作解码 TPOT、端到端 JCT 与在线服务吞吐的标准化压测负载。

---

## 基准定位与在 ATC 2026 中的核心用途

结合当前 Wiki 收录的 ATC 2026 论文（[[Mosaic-ATC26]]、[[HACK-ATC26]]、[[DittoCache-ATC26]]），RULER 在系统评测中承担三重角色：

1. **可控长度的延迟与吞吐压测负载**：相较于输入长度分布固定且参差不齐的自然文本数据集（如 LongBench、L-Eval），RULER 支持在 8K、16K、32K、64K、128K 等档位生成受控序列，既便于系统精确剖析随着上下文长度增长时的计算/访存/通信缩放规律，也便于构造混合长度批处理（mixed-length batching）以检验动态调度策略（[[Mosaic-ATC26]] §2.3、§8.1）。
2. **长上下文质量“压力测试”**：不同于仅依赖局部窗口或少量 sink token 即可蒙混过关的浅层任务，RULER 的多跳追踪与聚合任务要求模型在整个上下文跨度内精确捕捉长程依赖；激进的 KV 裁剪或粗糙近似会在此暴露出断崖式精度下跌（[[Mosaic-ATC26]] 图 2c、[[DittoCache-ATC26]] §5.8）。
3. **跨硬件与分离式推理的端到端标尺**：在超长输入（如 128K）下，Prefill 平方级注意力开销与跨节点/跨 PCIe 的 [[KV-Cache]] 搬运同时成为瓶颈，使得 RULER-128K 成为检验 [[Disaggregated-Serving|分离式推理]] 与异构协同系统端到端收益的理想工作负载（[[HACK-ATC26]] §6.2）。

---

## ATC 2026 论文中的使用、基准对比与发现

| 论文 | 使用方式与评测配置 | 关键量化结果 | 揭示的系统洞察与基准角色 |
|---|---|---|---|
| **[[Mosaic-ATC26\|Mosaic]]** | 全量 13 项任务（每项采样 100 例），覆盖 8K–128K 固定与混合长度批处理；并用于 §2.3 动机剖析（FWE/VT/MK3）与 §8.4 全套消融 | `Qwen2.5-7B` 平均 **72.53**（FULL 74.07），`Llama-3.1-8B` **85.03**（FULL 85.81）；相对 `Quest(16, 0.05)` 取得 **1.9×–3.7×** TPOT 加速，混合长度加速约 **2.3×–2.6×**；110B MoE `GLM-4.5-Air` 128K 达 **80.18**（FULL 81.27） | 利用 RULER 揭示全局静态压低 KV 预算会导致 MK3 从约 97% 暴跌至不足 29%，并验证 `StreamingLLM`（仅约 16%–17% FULL 精度）与 `MagicPIG`（Qwen 上受异常值影响跌至 49.78）在可控长上下文下的失效边界 |
| **[[HACK-ATC26\|HACK]]** | 采用 **RULER-128K**（涵盖检索、多跳追踪、聚合）评测分离式推理（A10G Prefill PP=4 + A100 Decode PP=2）及 5 款模型精度与异常值敏感性消融 | `Llama-3.1 70B` 在 128K 下平均 JCT 比 BF16 基线降低约 **50%**、比 `CacheGen`/`KVQuant` 降低约 **44%**；5 款模型下 $\Pi=64$ 平均仅低基线 1.0–1.3 个百分点（如 `Qwen3 32B` 84.5% vs. 85.6%），全面高于 `CacheGen`（83.7%）与 `KVQuant`（83.2%） | 验证同态 INT2 量化压缩在 128K 超长上下文下可兼顾端到端加速与高精度；通过 RULER-128K 消融证明累加消除（SE）可避免约 12% 的 JCT 膨胀，且 BF16 保留 sink/最大值可缓解粗分区（$\Pi=128$）精度退化（表 15） |
| **[[DittoCache-ATC26\|DittoCache]]** | 离线精度涵盖 **RULER 16K–128K**（§5.8 表 3）及 RULER-128K 消融（图 9b）；在线高并发服务采用 **RULER-8K** 构建 [[SGLang]] 压测负载（§5.3 图 7） | 128K 精度上，`Qwen2.5-14B` 达 **88.94**（FullAttn 88.85），`Llama3-8B` 达 **73.44**（FullAttn 72.96），全长度降幅不超过 0.26/0.42；SGLang + RULER-8K 在并发 64 下吞吐达 **1,353 tokens/s（2.39×）**（Hopper）与 **1,226.63 tokens/s（3.94×）**（A40） | 对比暴露 `FreeKV` 的块级检索夹带与复用漂移在 64K RULER 跌至 59.20/19.72（128K 仅 3.93）；同时借助 RULER-8K 低并发测试诚实刻画出显存充裕时 top-$k$ 检索固定开销略逊于 FullAttn 的性能边界 |

---

## 系统评测视角的共性发现与使用边界

综合三篇 ATC 2026 论文在 RULER 上的实证结果，可提炼出围绕该基准的两点关键方法论认知：

- **精确区分“真实长程保留”与“伪稀疏保真”**：在 LongBench 等部分自然任务中，粗粒度的窗口丢弃或低预算近似有时仍能维持看似体面的平均分；但在 RULER 尤其是 MK3、VT、FWE 与 64K–128K 跨度下，`StreamingLLM`（保留约 16%–17% FULL 精度）、过低静态预算的 `Quest` 以及块级近似的 `FreeKV` 均出现剧烈坍塌，使其成为检验稀疏注意力与低比特量化保真度的核心筛选器。
- **合成长度特性与真实工作负载的互补关系**：RULER 的核心优势在于剥离自然语料长度分布偏差，精确控制序列长度与混合批处理比例；但其输入为合成构造，输出相对较短，且缺乏真实生产流量的前缀共享与请求到达偏态。因此各论文普遍将 RULER 与 L-Eval、LongBench、InfiniteBench 或 `LongBench-v2` 联用（[[Mosaic-ATC26]] 仅在 LongBench V2 上训练预测器并零样本迁移至 RULER），以兼顾系统缩放可控性与真实语义多样性（[[Mosaic-ATC26]] §8.1、[[HACK-ATC26]] §6.1、[[DittoCache-ATC26]] §5.1）。

---

## 关联页面

- **核心论文**：[[Mosaic-ATC26]]、[[HACK-ATC26]]、[[DittoCache-ATC26]]
- **相关系统/框架**：[[SGLang]]
- **相关概念**：[[Long-Context-Inference]]、[[KV-Cache]]、[[Sparse-Attention]]、[[Quantization]]、[[Disaggregated-Serving]]、[[LLM-Serving]]
