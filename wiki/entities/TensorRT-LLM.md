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

## 在 ATC 2026 论文中的角色与定位

在 ATC 2026 收录的论文中，TensorRT-LLM 主要作为**低比特算子性能的核心对比基线**与**多框架混部场景下的生态背景**出现：

| 论文 | 涉及版本 / 角色 | 核心结论或批判要点 |
|---|---|---|
| [[TensorBridge-ATC26\|TensorBridge]] | TensorRT-LLM v1.0.0（算子对比基线与 [[NVFP4]] 部署生态） | 在 8×H100 上覆盖 40 组 GEMM 配置，TensorBridge 较 TRT-LLM FP8、W4A8 与 W4A16 分别取得 **1.37×**、**1.45×** 与 **1.86×** 的几何平均加速（§5.1、§5.3） |
| [[gKSM-ATC26\|gKSM]] | 多框架 Serverless 生态背景 | 指出 TensorRT-LLM 与 [[vLLM]]、[[SGLang]] 在批处理、Prefill 调度与显存管理上机制迥异，导致运行相同模型的跨框架实例无法在调度层合并批处理或共享权重显存（§2.2） |

## 详细综合

### 1. 低比特量化生态与 Hopper 算子性能对比（[[TensorBridge-ATC26]]）

- **[[NVFP4]] Checkpoint 生态**：NVIDIA 推出的微缩放格式 NVFP4（4-bit E2M1 负载 + 每 16 个权重共享 1 字节 E4M3 块缩放因子 + 全局 FP32 缩放因子，均摊约 4.5 bits/权重）已进入 Hugging Face、TensorRT-LLM 与 [[vLLM]] 等主流推理生态，并由 [[Blackwell]] 架构提供硬件原生支持（[[TensorBridge-ATC26]] §1、§2.2）。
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
- **相关概念**：[[Quantization]]、[[LLM-Serving]]、[[Serverless-Computing]]、[[GPU-Memory-Management]]
- **相关实体与生态**：[[vLLM]]、[[SGLang]]、[[NVFP4]]、[[CUTLASS]]
