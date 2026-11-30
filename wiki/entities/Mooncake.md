---
type: entity
title: Mooncake
kind: system
aliases: ["Mooncake"]
tags: [llm-serving, disaggregated-serving, kv-cache, rdma, distributed-cache]
updated: 2026-11-30
---

# Mooncake

**Mooncake** 是面向大语言模型推理的以 [[KV-Cache]] 为中心（KV-centric）的分布式存储与跨节点传输系统，同时确立了经典的 $xPyD$ Prefill–Decode（PD）分离式推理架构，并开源了代表性的生产级 Agent 与 Conversation 推理轨迹数据集。在当前 Wiki 收录的 ATC 2026 论文谱系中，Mooncake 既作为底层跨后端 RDMA KV 状态迁移引擎被直接集成，也常作为「数据向计算移动（data-to-computation）」分布式 KV 缓存池及 PD 分离架构的代表性对比基线与研究语境参照。

---

## 系统定位与核心能力

结合 Wiki 中多篇论文与概念页（[[Disaggregated-Serving]]、[[KV-Cache]]、[[LLM-Serving]]）的引用与实践，Mooncake 的核心角色体现在三个层面：

1. **以 KV-Cache 为中心的 PD 分离架构**：与 `DistServe`、`Splitwise` 共同确立了将算力受限的 Prefill 阶段与显存带宽/容量受限的 Decode 阶段拆分为独立资源池（$xPyD$）的范式，并通过前缀缓存复用与分布式 KV 池化提升资源利用率。
2. **基于 [[RDMA]] 的跨节点 KV 迁移与缓存池化**：提供高效的跨实例/跨设备 KV Cache 传输与全局池化能力，支持在不同执行实例或异构计算后端之间搬运 KV 状态。
3. **生产级工作负载轨迹基准**：其公开的 **Mooncake Agent** 与 **Mooncake Conversation** 轨迹被广泛用于刻画真实长短请求偏态及验证面向 SLO 的调度算法（[[ATP-ATC26]]）。

---

## ATC 2026 论文中的使用、扩展与批判

| 论文 | 交互角色 | 核心内容与量化发现 |
| :--- | :--- | :--- |
| [[Chorus-ATC26\|Chorus]] | **底层迁移组件集成** | 基于 [[SGLang]]、`UCC`/`UCX` 与 **Mooncake**（over RDMA）构建 GPU–CPU 协同解码系统；在 Prefill 后直路由或 Decode 触发 HBM 高水位时，通过 Mooncake 在 Prefill GPU、Decode GPU 与分布式 Intel AMX CPU 组之间**一次性单向迁移**长请求的 KV Cache 与采样状态（按 TP 分片仅接收本地对应 KV 头），随后立即释放 GPU KV 页，使峰值 Goodput 较纯 GPU `SGLang` 提升 **1.07–1.26×** |
| [[Axon-ATC26\|Axon]] | **范式对比与带宽批判** | 将 Mooncake 与 `LMCache` 归为「**数据向计算移动**」分布式 KV 存储系统代表；指出在多轮智能体（约 65% 会话跨超 5 个实例）场景下，Mooncake 仍需将远端 KV 碎片全量聚合到接纳请求的单个实例上串行执行（LLaMA-7B BF16 下 33.5K 上下文需搬运 **17.6 GB** KV），而 Axon 的 AQCP 仅传输轻量 Query 并在远端原位计算注意力，将远端传输降至 **1.8 GB**（减少约 **9.8×**） |
| [[ATP-ATC26\|ATP]] | **轨迹基准与架构参照** | 直接采用 Mooncake Agent 与 Conversation 生产轨迹开展集群评估：指出 Agent 轨迹中 89.3% 请求输入低于 16K tokens，仅 10.7% 超 16K 却贡献 **26.3%–61.2%** 输入 token（Conversation 达 **48.5%–81.6%**）；同时讨论了忽略前缀缓存局部性对与 Mooncake 对比的潜在影响 |
| [[CacheFS-ATC26\|CacheFS]] | **宿主机 DRAM 争用与协同展望** | 指出在长上下文推理场景下，模型权重缓存 CacheFS 与 Mooncake 等 KV-Cache 卸载系统会争夺同一宿主机 DRAM 池，当前二者内存上限仍需静态独立配置，并将「与 Mooncake 协同划分宿主机内存」列为后续演进方向（§6.4） |

### 分离式推理演进谱系中的参照定位

除上述直接集成、对标或资源耦合的工作外，多篇 ATC 2026 论文在定位自身贡献时亦以 Mooncake 作为经典的纯 GPU PD 分离或全局 KV 池化参照系：

- **生产适用边界校准（[[xMaaS-ATC26]]）**：通过超 10 万卡集群 6 个月追踪，划定了类似 Mooncake 的 PD 分离架构在生产中的实际覆盖范围（多集中于大于 235B 参数模型及 4/8 卡高端同构交换域内，约占在线工作负载不足 10%）。
- **低带宽异构链路与中等规模瓶颈（[[HACK-ATC26]]、[[RPS-Serve-ATC26]]）**：针对传统 PD 分离在低带宽云实例上的跨节点 KV 传输阻塞（最高占 JCT 的 42.2%），[[HACK-ATC26]] 引入全生命周期同态 INT2 压缩；[[RPS-Serve-ATC26]] 则在多模态场景揭示了中等规模下硬拆分阶段的 GPU 空闲率陷阱（60%–80%）。
- **解耦维度外延（[[ELDR-ATC26]]、[[InfiniLoRA-ATC26]]、[[Mosaic-ATC26]]）**：[[ELDR-ATC26]] 在 $xPyD$ 架构下补齐 MoE 激活专家局部性感知的 Decode 路由；[[InfiniLoRA-ATC26]] 将分离理念延伸至 MoE 多租户 LoRA 适配器；[[Mosaic-ATC26]]、[[WorkflowPage-ATC26]] 与 [[MCPGateway-ATC26]] 则分别在主机侧 KV 缓存生态、语义工作流分页抽象及 Agent 基础设施栈中将其作为核心参照。

---

## 关联页面

- 核心论文：[[Chorus-ATC26]]、[[Axon-ATC26]]、[[ATP-ATC26]]、[[CacheFS-ATC26]]
- 相关概念：[[Disaggregated-Serving]]、[[KV-Cache]]、[[LLM-Serving]]、[[Model-Parallelism]]、[[RDMA]]、[[AI-Agent-Systems]]
