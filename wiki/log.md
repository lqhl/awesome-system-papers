---
type: log
title: Wiki 演化日志
updated: 2026-11-30
---

# Wiki Log

按时间倒序记录所有 `ingest`、`query`、`lint` 操作。

## [2026-11-30] ingest | MLSys26-Batch (135 papers)
- 批量读入 MLSys 2026 全部 135 篇论文至 `wiki/papers/`（`*-MLSys26.md`，均为新建，`git status` 新建 149 个 wiki 文件）
- 新建 8 个概念页：[[Agent-Memory]]、[[Diffusion-LLM]]、[[Federated-Learning]]、[[LLM-Agentic-Optimization]]、[[ML-Hardware-Codesign]]、[[ML-Performance-Modeling]]、[[On-Device-Inference]]、[[Generative-Media-Systems]]
- 新建 4 个实体页：[[AMD-CDNA]]、[[Megatron-LM]]、[[PyTorch]]、[[TPU]]
- 融合更新 41 个既有概念页（[[KV-Cache]]、[[LLM-Serving]]、[[Model-Parallelism]]、[[ML-Compilers-and-Kernels]]、[[GPU-Collective-Communication]]、[[Quantization]]、[[MoE]]、[[Speculative-Execution]]、[[Cloud-Production-Operations]] 等）与 17 个实体页（[[vLLM]]、[[SGLang]]、[[FlashAttention]]、[[Triton]]、[[NCCL]]、[[DeepSpeed]]、[[CacheBlend]] 等），按技术维度合入而非外挂会议小节
- 新建 [[MLSys-2026]] 会议全景综述（13 个方向、各方向标注篇数与正文引用篇数闭环，135/135 篇无遗漏）与 [[MLSys-2026-Index]] 全量目录
- 同步更新 [[Concepts-Index]]（47→55 篇）、[[Entities-Index]]（30→34 篇）与 [[index]]（新增 MLSys 2026 一行，收录 406 篇论文）
- `uv run scripts/lint_wiki.py --base HEAD`：0 error（16 条 bolt-on 警告均为本批未触及的 ATC/OSDI 存量页面）

## [2026-11-30] lint | 重构首页与分层目录（catalog/）
- 合并原 `overview.md` 进首页 [[index]]，保持一屏极简的领域地图与导航入口
- 拆分全量索引至 `wiki/catalog/`（[[ATC-2026-Index]]、[[OSDI-2026-Index]]、[[Concepts-Index]]、[[Entities-Index]]），删除冗余的 `overview.md`
- 同步优化 Quartz 首页布局与侧边栏 Explorer 配置，更新 `AGENTS.md`、三个 wiki skill 及 `scripts/lint_wiki.py`

## [2026-11-30] lint | 清理 ATC 2026 存量断链并补齐综述遗漏
- 补全 [[ATC-2026]] 遗漏的 [[AutoTailor-ATC26]] 与 [[KVLite-ATC26]]，实现 135/135 篇全覆盖
- 全库批量清理 178 个文件中的存量空目标 wikilink：将 14 处可解析别名/跨届论文修正指向既有页面，将 1,993 处未建页外部基线降级为普通文本，全库断链归零

## [2026-11-30] ingest | OSDI26-Batch (136 papers)
- 批量读入 OSDI 2026 全部 136 篇论文至 `wiki/papers/`（`*-OSDI26.md`）
- 新建 12 个概念页：[[ML-Compilers-and-Kernels]]、[[Speculative-Execution]]、[[Memory-Observability]]、[[Cache-Eviction]]、[[Kernel-Scheduling]]、[[VM-Isolation-and-Introspection]]、[[Consensus-Protocols]]、[[Graph-Processing]]、[[Storage-Reliability]]、[[Cloud-Production-Operations]]、[[Energy-Efficient-Computing]]、[[GPU-Collective-Communication]]
- 更新 32 个既有概念页（[[LLM-Serving]]、[[KV-Cache]]、[[Memory-Tiering]]、[[RDMA]]、[[Confidential-Computing]]、[[Serverless-Computing]]、[[Model-Parallelism]] 等）与 28 个实体页（[[Linux]]、[[vLLM]]、[[SGLang]]、[[RocksDB]]、[[LLVM]]、[[QEMU]] 等）
- 新建 [[OSDI-2026]] 会议全景综述，并在其中逐节标注与 [[ATC-2026]] 的反转与限定关系
- 更新 overview 与 [[index]]

## [2026-11-30] lint | 拆分 ATC-2026 会议综述与精简 overview
- 新建 [[ATC-2026]]（`wiki/syntheses/ATC-2026.md`），沉淀 ATC 2026 全景综述与统计分布
- 精简 overview 为跨会议高层概览，并更新 [[index]]

## [2026-11-30] ingest | ATC26-Batch (135 papers)
- 批量读入 ATC 2026 全部 135 篇论文至 `wiki/papers/`
- 新建 35 个概念页（`wiki/concepts/`）与 30 个实体页（`wiki/entities/`）
- 更新 overview 与 [[index]]

## [2026-11-27] lint | 初始化 LLM Wiki
- 归档旧版 wiki 至 git tag `archive/v1-wiki`，清空旧页面并重建极简 LLM Wiki 骨架（`index.md`、`log.md`、`overview.md`）。
