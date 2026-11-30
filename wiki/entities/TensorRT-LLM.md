---
type: entity
title: TensorRT-LLM
kind: framework
aliases: ["TensorRT-LLM", "TRT-LLM"]
tags: [llm-serving, quantization, gpu-kernel, nvidia]
updated: 2026-11-30
---

# TensorRT-LLM

**TensorRT-LLM**（简称 **TRT-LLM**）是 NVIDIA 推出的大语言模型（LLM）高性能推理框架，构建于 CUDA 软件栈之上，提供针对 NVIDIA GPU 架构深度优化的 GEMM/注意力内核、多种低比特量化执行路径（如 FP8、W4A8、W4A16 及 NVFP4）以及模型部署工具链（[[TensorBridge-ATC26]] §1、§5.1；[[gKSM-ATC26]] §2.2–§2.3）。在 NVIDIA GPU 推理生态中，TensorRT-LLM 与 [[vLLM]] 共同占据主导地位；据 [[gKSM-ATC26]]（§2.2）引用的行业数据，vLLM 与 TensorRT-LLM 的生态采用率分别约为 55% 与 45%。

## 低比特算子基线：被对比的天花板

在 ATC 2026 收录的论文中，TensorRT-LLM 主要作为**低比特算子性能的核心对比基线**与**多框架混部场景下的生态背景**出现：

| 论文 | 涉及版本 / 角色 | 核心结论或批判要点 |
|---|---|---|
| [[TensorBridge-ATC26\|TensorBridge]] | TensorRT-LLM v1.0.0（算子对比基线与 NVFP4 部署生态） | 在 8×H100 上覆盖 40 组 GEMM 配置，TensorBridge 较 TRT-LLM FP8、W4A8 与 W4A16 分别取得 **1.37×**、**1.45×** 与 **1.86×** 的几何平均加速（§5.1、§5.3） |
| [[gKSM-ATC26\|gKSM]] | 多框架 Serverless 生态背景 | 指出 TensorRT-LLM 与 [[vLLM]]、[[SGLang]] 在批处理、Prefill 调度与显存管理上机制迥异，导致运行相同模型的跨框架实例无法在调度层合并批处理或共享权重显存（§2.2） |

## 缓存粒度、执行模型与数值漂移三维下的参照

在 OSDI 2026 的 3 篇直接引用中，TensorRT-LLM 的角色从「低比特算子天花板」**降为缓存策略与执行模型的静态参照**：不再有论文拿它比 kernel，而是拿它比页大小、缓存层次与批处理模型。

| 论文 | 与 TensorRT-LLM 的关系 | 涉及版本 / 配置 | 关键量化结果 |
|---|---|---|---|
| [[Strata-OSDI26\|Strata]] | **分层 KV 缓存基线（TRT-LLM-HiCache）** | v0.17.0，HiCache 走其自动 CPU 内存 offload，**页大小默认 32** | 同 TTFT 下 Strata 吞吐超 TRT-LLM-HiCache **1.9×/1.9×/3.75×**（Llama-8B/Qwen-14B/Llama-70B），ReviewMT 上 8B 达 **2.3×**；TRT-LLM-HiCache 因**不支持预热**而被排除在热缓存稳态实验外 |
| [[BatchGen-OSDI26\|BatchGen]] | 执行模型同罪基线 + 性能参照 | 16×H20，8K-2K 负载 | BatchGen 即便相对 TensorRT-LLM 仍优 **10%**，作者据此论证协程调度与 kernel 优化**正交**；TRT-LLM 与 vLLM/SGLang 同被归为「延迟优先 + 前向原子」 |
| [[MPK-OSDI26\|MPK]] | 直接对标基线之一 | paged attention + continuous batching | 与 SGLang/vLLM 并列作为「CPU 侧调度」代表；Qwen3-8B/A100 上每 token 解码 14.5 → **12.5 ms** |
| [[ADAngel-OSDI26\|ADAngel]] | **低比特算子基线（但口径不对称）** | W8A8 SmoothQuant 与 W4A16 AWQ（Jetson Orin 上**无原生 W4A8**） | Prefill 相对 TRT-LLM **1.17×–2.38×**；Decode M=1 时 **1.95×**、bs 2–8 平均 **1.82×**；属跨精度对比，会系统性放大 ADAngel 优势 |
| [[Hwang-PipelineServing-OSDI26\|Hwang]] | 机制采纳方（非基线） | chunked prefill | 与 vLLM/SGLang/Dynamo 一同采纳 chunked prefill；Hwang 指出既有动态 chunk 只优化 SLO 合规、忽略 PP 结构约束 |
| [[GraCE-OSDI26\|GraCE]] | **缺席者（评测口径空白）** | — | 25 个 workload 全来自 TorchBench/HuggingFace/TIMM，无任何 LLM 服务栈；作者解释 vLLM 只部分兼容 `torch.compile` |
| [[DriftBench-MLSys26\|DriftBench]] | **框架维度的一个取值（1.0.0）+ 可测对象** | 105 配置矩阵中的 1/3 框架维度 | 框架在 PRI 特征重要性中占 **25.1%**；TensorRT 留出集预测 1.8%、实测 **4.2%**，高于可部署阈值而被阻断 |
| [[MixLLM-MLSys26\|MixLLM]] | **W4A16 权重量化基线** | 单层 MatMul，token 1–1024 | 相对 TRT-LLM W4A16，MixLLM 的 W4A8 / W8A8 / W4.4A8 分别 **1.26× / 1.78× / 1.25×**；W4A16 作为参照在同比特宽下仍是速度上界之一 |
| [[OPTIKIT-MLSys26\|OPTIKIT]] | **被封装为可替换后端的推理引擎之一** | `Optimization-Backend` 接口，当前实现对接 vLLM 侧压缩例程 | 其 `fp8_dynamic` recipe 源自 RTN、专为对整数量化敏感的层保留；严格 SLO 下仅调优即 **1.33–1.55×** |
| [[TokenWeave-MLSys26\|TokenWeave]] | 分布式执行层的同类对象 | TP AllReduce + RMSNorm | 其基线为 vLLM-Multimem；论文指出通信占延迟 **9–23%**，把 AllReduce 与 RMSNorm 熔进一个核后仅用 **2–8 个 SM** 即得 **1.28×** |

### 评价轴转移：从 kernel 转向缓存粒度、执行模型与数值行为

ATC 2026 对 TensorRT-LLM 的定位是单维度的：它是低比特算子的性能天花板（[[TensorBridge-ATC26]] 相对其 FP8/W4A8/W4A16 取得 1.37×/1.45×/1.86×），也是多框架混部的生态背景（[[gKSM-ATC26]] 引用的 45% 采用率）。OSDI 2026 把评价轴换了两根，MLSys 2026 又加了第三根：

- **KV 缓存粒度成为新软肋**。[[Strata-OSDI26]] 把 TensorRT-LLM 列为三个典型页大小之一（**TRT-LLM 32 / vLLM 16 / SGLang 1** token），而它自己的实验表明页大小 1→512 会让平均 TTFT 涨 **2×**、P90 涨 **2.9×**。于是一个算子最强的引擎反而拥有最粗的默认缓存粒度：TRT-LLM-HiCache 虽然也用 CUDA kernel 做 KV I/O（与 Strata-IO 同类），但在高请求率下因命中率损失与缺乏带宽感知调度而落后，且因为**不支持预热**，在热缓存稳态实验中直接缺席。这是 ATC 2026 完全没有观察到的结构性权衡（算子效率 ↔ 缓存粒度）。
- **执行模型不能由 kernel 优势偿付**。[[BatchGen-OSDI26]] 在 16×H20 上仍能领先 TRT-LLM **10%**，且它用 `BatchGen*`（换成 SGLang kernel、保留协程运行时）剥离了 kernel 贡献，说明收益来自运行时而非 kernel。换言之，ATC 2026 那种「相对 TRT-LLM 的几何平均加速」度量，已不足以描述服务系统的优劣。
- **低比特优势被限定在数据中心形态**。[[ADAngel-OSDI26]] 在 Jetson AGX Orin 上无法拿到原生 W4A8，只能以 W8A8/W4A16 作参照；这反向限定了 ATC 2026 关于「NVFP4 已进入 Hugging Face / TensorRT-LLM / vLLM 生态」的结论——它成立的范围是 Hopper/Blackwell 数据中心卡，而非边缘 SoC。
- **「换个框架」本身就是一个会改变输出的操作**。[[DriftBench-MLSys26|DriftBench]] 固定权重与输入、只把框架/硬件/精度当自变量，在 105 个配置、23.7 万条问答对上测出：框架维度在 PRI 特征重要性里占 **25.1%**，而硬件低于 **0.3%**；math 类负载的翻转率 **16.74%** 对 code 的 **0.09%**（186×）。它还给出了两个直接针对 TensorRT-LLM 的事实：一是**计划 625 个实验中有 100 个不可行，缺口里 TensorRT-LLM 对 70B+ 的编译限制占 67%、FP4 成熟度占 31%**，这反向说明了该引擎的覆盖边界；二是 TensorRT 留出集上预测漂移 1.8%、实测 **4.2%**，直接高于阈值而被阻断——即**用预测器代替全量实测在框架维度上不成立**。

这三根轴的关系是递进的：kernel 强不代表服务好（轴一、轴二），服务好也不代表“同一个模型”还在做同一件事（轴三）。TensorRT-LLM 在三根轴上的位置分别是：算子层长期领先、缓存粒度与执行模型层落后、数值行为层则是一个**不可忽略的离散变量**。

NSDI 2026 没有给出新的算子级对照，但把轴二往前推了一步：[[Symphony-NSDI26]] 把 vLLM 与 TensorRT-LLM 并列归为“无状态丢弃重算（recompute）”的默认实现，并把这笔默认行为第一次量化成可算的账——在 ShareGPT 里会话超 3 轮后，一半以上的 prefill token 是白算的。对一个会话态负载而言，这不是 “缓存粒度慢一点”的问题，而是**默认执行模型就是对负载的错误假设**；相对地，[[Symphony-NSDI26]] 自己用的是 vLLM 作为宿主，TRT-LLM 之所以缺席，是因为它既没有可扩展的 block manager 接口，也没有“把 KV 交给外部管理”的入口。这与 [[Strata-OSDI26]] 对 TRT-LLM-HiCache 的观察同构：粗页（默认 32）与“不支持预热”共同把它排除在热缓存实验之外。

两处保留：一是 Strata 自己也承认「SGLang 引擎在 8B/70B 上因 kernel 差异略逊于 vLLM/TRT-LLM，已把这部分扣除」，即 TRT-LLM 的算子优势被承认为真实存在，只是不足以抵偿缓存与调度层的差距；二是截至 MLSys 2026，**没有任何论文在 H100/B200 上与 TRT-LLM 做性能级或 NVFP4 级对照**，故 ATC 2026 的算子结论既未被推翻也未被复现，只是被绕过了。MLSys 2026 唯一的间接对照来自 [[MixLLM-MLSys26|MixLLM]]：它把 TRT-LLM W4A16 当速度参照，拿到 1.26× 左右，并开着自己的 8-bit 激活；这属于跨配置对比，不足以支撑算子层结论。

## 详细综合

### 1. 低比特量化生态与 Hopper 算子性能对比（[[TensorBridge-ATC26]]）

- **NVFP4 Checkpoint 生态**：NVIDIA 推出的微缩放格式 NVFP4（4-bit E2M1 负载 + 每 16 个权重共享 1 字节 E4M3 块缩放因子 + 全局 FP32 缩放因子，均摊约 4.5 bits/权重）已进入 Hugging Face、TensorRT-LLM 与 [[vLLM]] 等主流推理生态，并由 Blackwell 架构提供硬件原生支持（[[TensorBridge-ATC26]] §1、§2.2）。
- **Hopper 架构上的基准对比**：[[TensorBridge-ATC26]] 在 8×H100 节点（CUDA 12.8、PyTorch 2.11.0）上使用 TensorRT-LLM v1.0.0（commit `ae8270`）作为核心算子基线，在来自 Qwen3-8B、Llama3-70B 与 DeepSeek-V3 的 10 种 GEMM 形状与 4 档批量维度 $M \in \{16, 128, 512, 4096\}$（共 40 组配置）上评测中位延迟（§5.1、§5.3，图 11）。结果显示，TensorBridge 较 **TRT-LLM FP8** 取得 **1.37×**、较 **TRT-LLM W4A8** 取得 **1.45×**、较 **TRT-LLM W4A16** 取得 **1.86×** 的几何平均加速。
- **既有量化路径的系统权衡**：[[TensorBridge-ATC26]] 将 TensorRT-LLM 等框架在 Hopper（H100/H200）上的既有量化方案归纳为三类受限的折衷路径（§3.1、§5.1）：
  1. **FP8 路径**：可利用 Hopper `WGMMA` 两倍于 FP16 的算力（1979 vs 989 TOPS），但权重访存与显存占用相比 4.5-bit NVFP4 翻倍；
  2. **整数 W4A8 路径**：依赖较粗粒度的整数缩放，损失 NVFP4 的细粒度浮点缩放精度，且需额外维护专用量化模型制品；
  3. **W4A16 路径**：保留了 4-bit 权重紧凑性，但激活保持 16-bit 宽度，无法利用 Hopper 高吞吐 FP8 Tensor Core 路径。

### 2. 多框架 Serverless 混部中的显存隔离限制（[[gKSM-ATC26]]）

- **跨框架显存孤岛**：在面向多租户、多模型的 Serverless GPU 推理集群中，相同模型常因服务团队或性能偏好而同时运行在 TensorRT-LLM、[[vLLM]] 与 [[SGLang]] 等不同引擎上（[[gKSM-ATC26]] §2.2）。
- **调度层共享失效**：由于 TensorRT-LLM 与其他推理框架在连续批处理（batching）、Prefill 调度及内部显存池管理实现上互不兼容，基于调度层的权重聚合与批合并方案（如 SLInfer）无法跨框架消除相同模型权重的物理显存重复；这促使 [[gKSM-ATC26]] 将显存去重下沉至所有框架共同依赖的 CUDA 驱动层（[[GPU-Memory-Management]]、[[Serverless-Computing]]）。

## 关联页面

- **相关论文**：[[TensorBridge-ATC26]]、[[gKSM-ATC26]]
- **OSDI 2026 相关论文**：[[Strata-OSDI26]]、[[BatchGen-OSDI26]]、[[ADAngel-OSDI26]]、[[MPK-OSDI26]]
- **MLSys 2026 相关论文**：[[DriftBench-MLSys26]]、[[MixLLM-MLSys26]]、[[OPTIKIT-MLSys26]]、[[TokenWeave-MLSys26]]
- **NSDI 2026 相关论文**：[[Symphony-NSDI26]]（将 vLLM/TRT-LLM 的“丢弃重算”默认行为成本化）
- **相关概念**：[[Quantization]]、[[LLM-Serving]]、[[Serverless-Computing]]、[[GPU-Memory-Management]]
- **相关实体与生态**：[[vLLM]]、[[SGLang]]、NVFP4、CUTLASS
