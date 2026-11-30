---
type: overview
title: 领域全局概览
updated: 2026-11-30
---

# 领域全局概览

本页汇总当前已读入论文所形成的高层认知、主要技术脉络与未解问题，随每次 `/wiki-ingest` 持续演化。完整篇目见 [[index]]。

## 已收录会议与语料

- **[[ATC-2026]]**（135 篇）：LLM Serving & AI Infra（36）、Security & Verification（24）、OS & Serverless（22）、Networking & RDMA（20）、Storage（14）、AI Agents（7）、Memory/CXL（6）、Compilers & Quantum（6）。
- **[[OSDI-2026]]**（136 篇）：Cloud Ops & Datacenter（15）、Networking/RDMA/Consensus（14）、LLM Serving（13）、LLM Training & RL（12）、Training Reliability & Energy（12）、GPU & Compilers（12）、Storage（12）、GC/ANNS/Graph（12）、OS & Virtualization（12）、Memory/CXL（11）、Verification & Security（11）。

两届会议构成一组对照实验：**ATC 2026 为特定负载设计专用机制，OSDI 2026 检验这些机制的生产前提**，并大面积反转后者。

## 当前核心技术脉络

1. **AI 原生系统全栈重构**：围绕 [[LLM-Serving]]、[[KV-Cache]]、[[MoE]] 与 [[LLM-RL-Training]]，推理引擎（[[vLLM]]、[[SGLang]]）、[[Disaggregated-Serving]] 与 [[Prefix-Caching]] 正脱离通用系统假设。但 OSDI 2026 把「解耦」从默认最优退为条件最优——[[EcoServe-OSDI26]] 给出 **39 GB/s ≈ 400 Gbps** 的带宽判据，[[BatchGen-OSDI26]] 用序列协程直接否定阶段拆分。
2. **控制面软件化取代硬件固化**：[[UEP-OSDI26]]、[[UCCL-Tran-OSDI26]]、[[SBB-OSDI26]]、[[MoonBright-OSDI26]]、[[CoPilotIO-OSDI26]] 五条独立路线共同把决策搬回 CPU，代价仅 0.5–5 µs，远低于硬件控制面的可移植性与迭代成本（详见 [[GPU-Collective-Communication]]、[[RDMA]]）。
3. **单元从「固定粒度」转向「语义上不可分」**：调度单元（BOID / 交互会话 / 单次 eBPF 调用 / 消息）、内存单元（对象而非页）、快照单元（续延而非 VM）、缓存单元（对象而非块）。[[Kernel-Scheduling]]、[[Memory-Tiering]]、[[Snapshot-Restore]] 三条线独立收敛到同一结论；[[OBASE-OSDI26]] 测出活跃页中 **70–90%** 字节其实是冷的，直接推翻「页是冷热单位」。
4. **观测有效性成为独立研究问题**：[[Cloud-Production-Operations]] 记录了大量「信号本身失真」的案例——超卖卡在 1.0%、维护缓冲降到 3%、2.5% 请求吃 93% core-hour、采样剖析对扁平负载失真。[[Memory-Observability]] 与 [[Network-Telemetry]] 则给出机理证据：采样机制存在系统性选择偏差（三种硬件独立复现）。
5. **异构硬件与跨层契约重塑**：[[CXL]]、[[RDMA]]、可编程交换机（[[Intel-Tofino]] / [[P4]]）、NVMe FDP 与 [[Confidential-Computing]] 推动软件栈通过语义重塑、[[Compute-IO-Overlap]] 与 [[GPU-Memory-Management]] 突破带宽墙与尾延迟。
6. **实证驱动与形式化并重**：[[Formal-Verification]] 的成本重心从求解器转向规约侧（[[Spain-OSDI26]] 约束数减少 **32× 到 17,000×**、[[TimelockDrive-OSDI26]] 把 TCB 压到约 **400 行 Dafny**），同时 [[Fuzzing]] 与 [[Static-Program-Analysis]] 在动态语言与无类型环境里复兴。

## 跨领域关键共识与张力

- **关键路径解耦**：阻塞性状态持久化、校验与加密正全面移出请求关键路径。
- **自适应替代固定粒度**：从张量并行度、内存页阶到精度位平面，跨层动态反馈已成为主流，但控制面复杂度仍在演进。
- **解耦与旁路的边界争议**：资源解耦（Disaggregation）与内核旁路（Kernel-Bypass）虽在特定场景实现数量级加速，但也会带来一致性税、算力闲置或生态割裂；[[OSDI-2026]] 已把这类「税」逐项量化，具体权衡见两篇会议综述。
- **推测执行的新判据**：从命中率转向回滚代价，净收益 = 命中×节省等待 − 失败×回滚 − 常驻税（见 [[Speculative-Execution]]）。
