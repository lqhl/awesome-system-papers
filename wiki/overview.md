---
type: overview
title: 领域全局概览
updated: 2026-11-30
---

# 领域全局概览

本页记录跨会议沉淀的系统领域高层地图与核心张力，细节见各会议综述与 [[index]]。

## 已收录语料

| 会议 | 篇数 | 核心主题 |
|---|---:|---|
| [[ATC-2026]] | 135 | AI Infra 与安全为主，面向特定负载设计专用机制 |
| [[OSDI-2026]] | 136 | 方向均衡、生产实证突出，重点检验并修正既有机制的前提边界 |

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
