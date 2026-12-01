---
type: index
title: Awesome System Papers Wiki
updated: 2026-11-30
---

系统领域顶会论文的 **LLM Wiki** 知识库：当前收录 **556 篇会议论文**、**60 个核心概念**、**34 个系统实体**、**4 篇会议综述**、**6 篇专题综述**与 **6 篇研究路线/提案**（含 1 篇已归档）。

## 已收录会议

| 会议 | 篇数 | 深度综述 | 全量目录 | 核心特点 |
|---|---:|---|---|---|
| **ATC 2026** | 135 | [[ATC-2026\|会议综述]] | [[ATC-2026-Index\|论文目录]] | AI Infra 与安全为主，面向特定负载设计专用机制 |
| **MLSys 2026** | 135 | [[MLSys-2026\|会议综述]] | [[MLSys-2026-Index\|论文目录]] | 训练与推理近乎对称，编译/内核/量化占比最高；先把指标口径重做，再谈优化 |
| **OSDI 2026** | 136 | [[OSDI-2026\|会议综述]] | [[OSDI-2026-Index\|论文目录]] | 方向均衡、生产实证突出，重点检验并修正既有机制的前提边界 |
| **NSDI 2026** | 150 | [[NSDI-2026\|会议综述]] | [[NSDI-2026-Index\|论文目录]] | 网络系统主战场：AI 集群网络、可编程数据面与存储/内存解耦并重，重「跨域契约」 |

## 专题综述

| 专题 | 篇数 | 深度综述 | 覆盖范围与核心聚焦 |
|---|---:|---|---|
| **AI Infra** | 46 | [[AI-Infra-Survey\|专题综述]] | `curated/` + 去重会议版：KV Cache、长上下文、MoE、服务编排、ML 编译器与训练协同 |
| **Agent Infra** | 31 | [[Agent-Infra-Survey\|专题综述]] | 跨 2026 四大顶会 + `curated/`：运行时、沙箱、程序级调度、工具网关、记忆与安全 |
| **AI-for-Systems** | 26 | [[AI-for-Systems-Survey\|专题综述]] | 跨 2026 四大顶会 + `curated/`：GPU Kernel/算子生成、生产代码效率、框架合成与系统调优 |
| **量化金融与 Quant Agent** | 14 | [[Quant-Finance-Survey\|专题综述]] | `curated/`：经典 Alpha/组合优化、自主因子挖掘、回测保真度与对抗可靠性 |
| **AutoResearch** | 33 | [[AutoResearch-Survey\|专题综述]] | `curated/`：进化搜索、端到端 AI Scientist、证据图与长程科研评测基准 |
| **时序建模** | 2 | [[Time-Series-Survey\|专题综述]] | `curated/`：PatchTST → GTM 通用时序基础模型及在金融低信噪比序列上的边界 |

## 知识图谱导航

- **概念图谱**：[[Concepts-Index|全部 60 个核心概念与机制]]
- **系统实体**：[[Entities-Index|全部 34 个系统、框架与 Benchmark]]
- **研究路线与提案**：[[Small-Lab-AI-Infra-Research-2026|2026 顶会后的小 Lab AI Infra 选题分析]] · [[Harness-Free-Agent-KV-Lifecycle|无 Harness 依赖自适应 KV 生命周期管理方案]] · [[Cross-Gen-GPU-Drift-Guardrail|跨代低比特异构 RL 漂移第一性原理诊断与极简对齐（4A）]] · [[Diffusion-LLM-Serving-Runtime|Diffusion-LLM Serving 运行时（2B，Deprecated）]] · [[PCIe-MoE-Compressed-Communication|PCIe 压缩式 MoE 通信栈（3B，Deprecated）]] · [[Transactional-Agent-State-Runtime|TAS（5A，Deprecated）]]
- **演化日志**：[[log|Ingest / Query / Lint 记录]]

## 核心技术主线

1. **AI 原生系统全栈重构**：推理调度、显存与后训练正脱离通用系统假设，围绕阶段特性与工作流重构（[[LLM-Serving]]、[[KV-Cache]]、[[LLM-RL-Training]]）。
2. **控制面软件化与跨层契约重塑**：决策逻辑回归 CPU/软件层换取可移植性，数据面通过跨层语义协同突破带宽墙（[[RDMA]]、[[GPU-Collective-Communication]]、[[CXL]]）。
3. **资源抽象走向语义不可分单元**：调度、内存、缓存与快照全面告别固定粒度，向对象/会话/续延等语义单元收敛（[[Kernel-Scheduling]]、[[Memory-Tiering]]、[[Snapshot-Restore]]）。
4. **观测有效性与生产实证一等化**：采样偏差与信号失真本身成为研究对象，生产轨迹持续修正学术假设（[[Cloud-Production-Operations]]、[[Memory-Observability]]、[[Network-Telemetry]]）。
5. **规约驱动的验证与轻量安全边界**：形式化验证重心向规约与小 TCB 迁移，并与动态测试互补（[[Formal-Verification]]、[[Confidential-Computing]]、[[Fuzzing]]）。

## 开放张力

- **解耦 vs. 共置**：资源解耦（[[Disaggregated-Serving]]、[[Disaggregated-Memory]]）从默认最优退为受互联带宽与一致性税约束的条件最优。
- **专用智能 vs. 极简启发式**：模型化/学习式调度在复杂异构放置中占优，但在同构路由层正被极简统计量正面挑战。
- **内核旁路 vs. 内核演进**：用户态旁路换来极低延迟，却带来隔离、生态与控制面割裂，两者的边界仍在拉锯（[[eBPF]]、[[VM-Isolation-and-Introspection]]）。
- **推测收益 vs. 回滚代价**：系统级推测执行的判据正从命中率转向回滚成本与常驻税（[[Speculative-Execution]]）。
