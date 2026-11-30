---
type: log
title: Wiki 演化日志
updated: 2026-11-30
---

# Wiki Log

按时间倒序记录所有 `ingest`、`query`、`lint` 操作。

## [2026-11-30] ingest | OSDI26-Batch (136 papers)
- 批量读入 OSDI 2026 全部 136 篇论文至 `wiki/papers/`（`*-OSDI26.md`）
- 新建 12 个概念页：[[ML-Compilers-and-Kernels]]、[[Speculative-Execution]]、[[Memory-Observability]]、[[Cache-Eviction]]、[[Kernel-Scheduling]]、[[VM-Isolation-and-Introspection]]、[[Consensus-Protocols]]、[[Graph-Processing]]、[[Storage-Reliability]]、[[Cloud-Production-Operations]]、[[Energy-Efficient-Computing]]、[[GPU-Collective-Communication]]
- 更新 23 个既有概念页（[[LLM-Serving]]、[[KV-Cache]]、[[Memory-Tiering]]、[[RDMA]]、[[Confidential-Computing]]、[[Serverless-Computing]]、[[Model-Parallelism]] 等）与 20 个实体页（[[Linux]]、[[vLLM]]、[[SGLang]]、[[RocksDB]]、[[LLVM]]、[[QEMU]] 等）
- 新建 [[OSDI-2026]] 会议全景综述，并在其中逐节标注与 [[ATC-2026]] 的反转与限定关系
- 更新 [[overview]] 与 [[index]]

## [2026-11-30] lint | 拆分 ATC-2026 会议综述与精简 overview
- 新建 [[ATC-2026]]（`wiki/syntheses/ATC-2026.md`），沉淀 ATC 2026 全景综述与统计分布
- 精简 [[overview]] 为跨会议高层概览，并更新 [[index]]

## [2026-11-30] ingest | ATC26-Batch (135 papers)
- 批量读入 ATC 2026 全部 135 篇论文至 `wiki/papers/`
- 新建 35 个概念页（`wiki/concepts/`）与 30 个实体页（`wiki/entities/`）
- 更新 [[overview]] 与 [[index]]

## [2026-11-27] lint | 初始化 LLM Wiki
- 归档旧版 wiki 至 git tag `archive/v1-wiki`，清空旧页面并重建极简 LLM Wiki 骨架（`index.md`、`log.md`、`overview.md`）。
