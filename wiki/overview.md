---
type: overview
title: 领域全局概览
updated: 2026-11-30
---

# 领域全局概览

本页汇总当前已读入论文所形成的高层认知、主要技术脉络与未解问题，随每次 `/wiki-ingest` 持续演化。完整篇目见 [[index]]。

## 已收录会议与语料

- **[[ATC-2026]]**（135 篇）：全量覆盖 LLM Serving & AI Infra（36）、Security & Verification（24）、OS & Serverless（22）、Networking & RDMA（20）、Storage（14）、AI Agents（7）、Memory/CXL（6）、Compilers & Quantum（6）。

## 当前核心技术脉络

1. **AI 原生系统全栈重构**：围绕 [[LLM-Serving]]、[[AI-Agent-Systems]]、[[MoE]] 与 [[LLM-RL-Training]]，推理引擎（[[vLLM]]、[[SGLang]]）、[[KV-Cache]] 分级管理、[[Disaggregated-Serving]] 与智能体工具底座（[[MCP]]）正脱离通用系统假设，向工作流与阶段感知演进。
2. **异构硬件与跨层契约重塑**：[[CXL]]、[[RDMA]]、可编程交换机（[[Intel-Tofino]] / [[P4]]）、NVMe FDP 与 [[Confidential-Computing]] 推动软件栈通过语义重塑、[[Compute-IO-Overlap]] 与轻量隔离（[[eBPF]]、[[Snapshot-Restore]]）突破带宽墙与尾延迟。
3. **实证驱动与形式化并重**：大规模生产集群与内核策略实证不断暴露合成基准的盲区，同时 [[Formal-Verification]] 与面向结构假设的 [[Fuzzing]] 正在成为复杂并发与编译器底座的标配防线。

## 跨领域关键共识与张力

- **关键路径解耦**：阻塞性状态持久化、校验与加密正全面移出请求关键路径。
- **自适应替代固定粒度**：从张量并行度、内存页阶到精度位平面，跨层动态反馈已成为主流，但引入的控制面复杂度仍在演进。
- **解耦与旁路的边界争议**：资源解耦（Disaggregation）与内核旁路（Kernel-Bypass）虽在特定场景实现数量级加速，但也会带来一致性税、算力闲置或生态割裂；具体权衡详见 [[ATC-2026]]。
