---
type: log
title: Wiki 演化日志
updated: 2026-12-01
---

# Wiki Log

按时间倒序记录所有 `ingest`、`query`、`lint` 操作。

## [2026-12-01] query | Review 提案矩阵：复活重写 4A，统一 2B/3B/5A Deprecated 格式与原因
- 从 Small Lab 与创新性视角复盘 4 篇 Deprecated 提案并同步更新知识库与 Schema：
  - **复活并重写 4A** [[Cross-Gen-GPU-Drift-Guardrail]]：升级为「四代跨架构 RL 漂移第一性原理分解 + 预算受限自动精度锚定（Auto-Anchor）」，将 `TIS/MIS + MoE Router Replay + Actor 重算 + 人工静态白名单` 全部列为 Phase 0 头号强基线，1 周真机定生死；
  - **统一 3 篇 Deprecated 提案格式与原因**：[[Diffusion-LLM-Serving-Runtime]]（2B）、[[PCIe-MoE-Compressed-Communication]]（3B）、[[Transactional-Agent-State-Runtime]]（5A）统一 frontmatter `title: "[Deprecated] ..."`（确保 Quartz 侧边栏可见）、`tags` 含 `deprecated` 与 `> [!WARNING]` 暂缓原因及重启条件；
  - 同步更新 [[index]]、[[Small-Lab-AI-Infra-Research-2026]]，并将相关经验简洁沉淀至 `AGENTS.md` 与 `wiki-lint` skill。

## [2026-11-30] query | 5A 标 deprecated，极简重写 4A 并新增 2B / 3B 提案
- 按「真痛点、极简可验证、反过度设计」原则重构研究提案矩阵并完成一轮逻辑审查与修复：
  - [[Transactional-Agent-State-Runtime]]（方向 5A）：标注 `status: deprecated`（暂缓归档，待真实 Agentic RL Profiling 证实跨层冲突后再按需重启）
  - [[Cross-Gen-GPU-Drift-Guardrail]]（方向 4A 极简版）：彻底砍掉 Serving / 审计 / 4B / Conformal 四组件堆砌，聚焦「跨代/低比特异构 RL 的 Train–Inference Mismatch 训崩」，Review 轮消除杠杆 B 与拷问 1 的自相矛盾（绝不用 BF16 重算假装 $\pi_{\text{rollout}}$）
  - [[Diffusion-LLM-Serving-Runtime]]（方向 2B）：聚焦 Block-Diffusion 与混合 AR-Diffusion（TiDAR），算清四卡 Roofline `T_ridge` 边界，仅用 2 个原语增量改造 [[SGLang]]/[[vLLM]]；Review 轮修复固定块长模型运行时强行缩块导致分布崩塌的逻辑漏洞，并标明 6000D 参数以实机校准为准
  - [[PCIe-MoE-Compressed-Communication]]（方向 3B）：正面建立 NVLink / PCIe Gen5 / PCIe Gen4 三代互联的 PP vs TP vs EP 分水岭，提出阶段自适应融合压缩 + PCIe 域内局部归约；Review 轮统一 6000D 显存规格并消除域内归约叠加 tANS 导致的二次编解码漏洞
- 同步更新 [[index]] 与 [[Small-Lab-AI-Infra-Research-2026]]

## [2026-11-30] query | 新增 5A 与 4A 两篇冲刺 OSDI/SOSP 研究提案
- 基于 [[Small-Lab-AI-Infra-Research-2026]] 与 2026 四大顶会实证，并行调研并经 OSDI/SOSP 审稿视角 review 修订，新增两篇深度研究提案：
  - [[Transactional-Agent-State-Runtime]]（方向 5A）：提出 **Transactional Agent State (TAS)** 跨层语义事务抽象，统一 GPU KV Radix Branch 与 OS 沙箱状态，定义 `tas_*` 原语、跨机 Coordinator 原子提交点、仅限 KV 侧的 Partial Prefix Commit 边界、闭环联合推测与 `(KV Prefix × Sandbox Layer)` 二维局部性调度
  - [[Cross-Gen-GPU-Drift-Guardrail]]（方向 4A，融合 4B）：依托 **A100 + L40S + H20 + RTX 6000D** 四代全齐真机矩阵，构建五维跨架构漂移实证与 **TEBD** 正确性契约，设计敏感层 KV 锚定 + 基于 CUDA Graph Conditional Nodes 的临界单 token 全层微批重算 + 动态近似回退三级护栏（目标开销 <5%）
- 同步更新 [[index]] 与 [[Small-Lab-AI-Infra-Research-2026]] 互链

## [2026-11-30] lint | 独立 Review 全量修复与研究路线归位融合
- 采纳独立 `research` subagent 评审报告，全量修复 4 类 P0 事实/计数问题与全部 P1/P2 一致性问题：
  - [[Agent-Infra-Survey]]：修正篇数算术（31 篇 = 26 篇 2026 顶会 + 4 篇 `curated/` + 1 篇 `mlsys-2025`，并入 [[DroidSpeak-NSDI26]] 至表与正文，补齐 `Evolving Infra` 背景说明，修正 `coefect` → `coeffect`）
  - [[AI-for-Systems-Survey]]：补入遗漏的 **AVO**、[[ECO-OSDI26]] 与 [[FlashInfer-Bench-MLSys26]]（23 → 26 篇），修正 [[HeapLENS-ATC26]] 机制描述（移除误写的 NUMA）、修正 **StorageXTuner** 消融表述、修正 AVO 归属错误
  - [[AI-Infra-Survey]]、[[AutoResearch-Survey]]、[[Quant-Finance-Survey]]、[[Time-Series-Survey]]：修正因批量替换导致的「`markdowns/curated/` 下全部 N 篇」口径偏差，修正 `AI-Infra-Survey` 将 [[DroidSpeak-NSDI26]] 误归 [[OSDI-2026]] 的矛盾并统一 `nsdi-2026/` 前缀
  - 清理磁盘上遗留 `.mineru-api.log` 的 5 个旧 `markdowns/` 专题目录；补齐 `AGENTS.md`、三个 wiki skill 中的 `Curated-Index.md` / `overview` 清理 / 检查项分层；增强 `scripts/lint_wiki.py`（新增 `catalog-duplicate` 与 `stale-raw-path` 门禁）
- 将 6 篇专题综述（[[AI-Infra-Survey]]、[[Agent-Infra-Survey]]、[[AI-for-Systems-Survey]]、[[Quant-Finance-Survey]]、[[AutoResearch-Survey]]、[[Time-Series-Survey]]）拆入独立目录 `wiki/surveys/`，并在 `quartz/quartz.layout.ts` 侧边栏将「会议综述（`syntheses/`）」与「专题综述（`surveys/`）」独立分栏展示
- 将 [[Small-Lab-AI-Infra-Research-2026]] 从 `wiki/syntheses/` 迁至 `wiki/proposals/`（与 [[Harness-Free-Agent-KV-Lifecycle]] 并列为「研究路线与提案」），并补链 [[AI-Infra-Survey]]（MagicDec / FluxMoE / CrossPool / CoX-MoE）、[[Agent-Infra-Survey]]、[[AI-for-Systems-Survey]]、[[Quant-Finance-Survey]] 与 [[AutoResearch-Survey]]
- 同步更新 [[index]]；`uv run scripts/lint_wiki.py --base HEAD`：670 页，0 error、0 新增 warning

## [2026-11-30] query | Small-Lab-AI-Infra-Research-2026
- 综合 [[OSDI-2026]]、[[MLSys-2026]]、[[ATC-2026]]、[[NSDI-2026]] 四篇会议综述与既有提案 [[Harness-Free-Agent-KV-Lifecycle]]，面向四代异构小集群（2×8×H20 + 8×L40S + 8×A100 + 临时 8×RTX 6000D）梳理五大 AI Infra 研究方向与双轨组合打法，沉淀为 [[Small-Lab-AI-Infra-Research-2026]]（`wiki/syntheses/`，`kind: research-agenda`）
- 同步在 [[index]] 知识图谱导航区添加专题入口

## [2026-11-30] query | 跨会议拆分 Agent-Infra 与 AI-for-Systems 专题综述
- 更新 `AGENTS.md` 与 `.agents/skills/wiki-query/SKILL.md`，明确专题综述（`kind: topic-survey`）按逻辑主题跨 `curated/`、`foundation/` 与各会议论文召回融合，不再绑定单一物理目录
- 退役原混放两条相反方向的 `Agent-Systems-Survey`，拆分为两篇跨 2026 四大顶会 + `curated/` 的正交专题综述：
  - [[Agent-Infra-Survey]]（28 个独立系统 / 30 篇文献 + [[Harness-Free-Agent-KV-Lifecycle]]）：覆盖 Systems-for-Agents 六层技术栈（运行时/沙箱/组合、程序级调度/KV/XGrammar、工具网关/边界缓存/记忆、Agentic RL、安全/检测/归因、效率/稳健性评价）
  - [[AI-for-Systems-Survey]]（23 篇核心论文）：覆盖 AI-for-Systems 四大战场（GPU Kernel/算子/编译器、系统框架/硬件/调优器合成、DB/存储/内存/OS 调度、网络配置/云运维/安全策略）
- 同步更新 [[index]]（专题综述表更新为 6 篇）及姊妹专题综述的互链；`uv run scripts/lint_wiki.py --base HEAD`：0 error

## [2026-11-30] lint | 重构非会议原始语料为扁平 curated/ 目录
- 合并原 5 个非会议专题目录（`ai-infra`、`agent-systems`、`finance`、`autoresearch`、`time-series`）至统一的扁平目录 `papers/curated/` 与 `markdowns/curated/`（保留 17 个会议目录与 `foundation/` 不动），实现 Raw 层「去主题化、永不搬家」，多标签专题分类完全由 `wiki/` 层承载
- 去重删除 3 篇已存在于会议目录的重复副本（`nsdi26-wu-rlboost` → `nsdi-2026/nsdi2026-wu-yongji`、`mlsys25-dong-xgrammar` → `mlsys-2025/5c20ca4b0b20b0bd2f1d839dc605e70f`、`mlsys25-ye-flashinfer` → `mlsys-2025/dbf02b21d77409a2db30e56866a8ab3a`），`curated/` 保留 **100 篇**唯一非会议论文 + 100 份 MinerU 解析稿
- 规范化 11 个纯 arXiv ID / 非标准文件名（如 `2407.16741v3` → `arxiv24-wang-openhands`、`funsearch` → `nature24-romeraparedes-funsearch`）为 `{prefix}{year}-{firstauthor}-{keyword}` 格式
- 同步更新 `AGENTS.md`、`.agents/skills/wiki-ingest/SKILL.md`、`.agents/skills/wiki-lint/SKILL.md`、`README.md`、`scripts/run_mineru_colab.py`（补齐新增 `curated/` 规范与整届会议入库时的 Camera-Ready Wins 去重/升级规则）及 5 篇专题综述路径引用；`uv run scripts/lint_wiki.py --base HEAD`：0 error

## [2026-11-30] query | Five-Domain-Topic-Surveys (103 papers)
- 基于 `markdowns/{ai-infra,agent-systems,finance,autoresearch,time-series}/` 全部 **103 篇**已解析语料，经 `pi + magpie/deepseek-flash` 并行生成初稿并完成人工逐篇覆盖核验与事实修复，新建 5 篇专题综述（`wiki/syntheses/`，`kind: topic-survey`）：
  - [[AI-Infra-Survey]]（46/46 篇）：KV Cache、长上下文、MoE、服务编排、编译器抽象、Agentic 内核生成与训练协同
  - `Agent-Systems-Survey`（8/8 篇，后拆分升级为 [[Agent-Infra-Survey]] 与 [[AI-for-Systems-Survey]]）：Agent 运行时/技能虚拟机（3 篇）与 AI-for-Systems 自主调优（5 篇）两条主线
  - [[Quant-Finance-Survey]]（14/14 篇）：经典量化与实证、金融时序基础模型、自主 Alpha 挖掘、Quant Agent 评测与对抗可靠性
  - [[AutoResearch-Survey]]（33/33 篇）：进化/反思/形式化算法发现、端到端 AI Scientist、长程科研评测与过程有效性
  - [[Time-Series-Survey]]（2/2 篇）：PatchTST → GTM 演进脉络及接入 TimesFM-Fin 金融实证
- Review 修复内容：纠正 [[Time-Series-Survey]] 与 [[Quant-Finance-Survey]] 中 TimesFM-Fin Table IV 加密日频 Sharpe（0.26 vs AR(1) 0.17）表述偏差；纠正 [[Quant-Finance-Survey]] 对 UPSA/News 与 LLM 关系的误判；纠正 [[AI-Infra-Survey]] 渠道统计误列 ATC；纠正原 `Agent-Systems-Survey` 载体计数（5→6 篇 arXiv）与年份差（3→2 年）；纠正 [[AutoResearch-Survey]] 对 [[RLBoost-NSDI26]] 定位偏差；补全专题综述之间的交叉互链（消除全部 `orphan-page` 警告）
- 同步更新 [[index]] 新增「专题综述」导航表；`uv run scripts/lint_wiki.py --base HEAD`：0 error、0 新增 warning

## [2026-11-30] query | Harness-Free-Agent-KV-Lifecycle
- 综合 [[Prefix-Caching]]、[[Cache-Eviction]]、[[AI-Agent-Systems]] 与 [[SGLang]] 等 2026 四大顶会实证，重构无 Harness 依赖的自适应 KV 生命周期管理研究提案，沉淀为 [[Harness-Free-Agent-KV-Lifecycle]]（`wiki/proposals/`，`kind: research-proposal`），并更新 [[index]]

## [2026-11-30] ingest | NSDI26-Batch (150 papers)
- 批量读入 USENIX NSDI 2026 全部 150 篇论文至 `wiki/papers/`（`*-NSDI26.md`，均为新建）；`git status` 显示本批共新建 157 个 wiki 文件、修改 65 个既有文件
- 新建 5 个概念页：[[Traffic-Engineering]]、[[Datacenter-Network-Design]]、[[Real-Time-Media]]、[[Wireless-Networks]]、[[Microservice-Systems]]
- 融合更新 39 个既有概念页（[[LLM-Serving]]、[[KV-Cache]]、[[Congestion-Control]]、[[RDMA]]、[[Traffic-Engineering]]、[[Programmable-Data-Plane]]、[[In-Network-Computing]]、[[Network-Telemetry]]、[[Formal-Verification]]、[[Fuzzing]]、[[Static-Program-Analysis]]、[[Concurrency-Bug-Detection]]、[[Consensus-Protocols]]、[[Confidential-Computing]]、[[Serverless-Computing]]、[[CXL]]、[[Disaggregated-Memory]]、[[Memory-Tiering]]、[[Storage-Reliability]]、[[Generative-Media-Systems]]、[[Cloud-Production-Operations]]、[[ML-Performance-Modeling]] 等）与 24 个实体页（[[vLLM]]、[[SGLang]]、[[NCCL]]、[[Megatron-LM]]、[[DeepSpeed]]、[[PyTorch]]、[[Kubernetes]]、[[Firecracker]]、[[WebRTC]]、[[Ceph]]、[[HDFS]]、[[RocksDB]]、[[P4]]、[[Intel-Tofino]] 等），一律按技术维度合入而非外挂会议小节；顺带清掉 14 处存量 `## <会议> 2026` 外挂标题（bolt-on 警告 17 → 3）
- 新建 [[NSDI-2026]] 会议全景综述（13 个方向，各方向标注篇数与正文实际引用篇数逐一对应，150/150 篇无遗漏）与 [[NSDI-2026-Index]] 全量目录（150 篇）
- 同步更新 [[Concepts-Index]]（55 → 60 篇）与 [[index]]（新增 NSDI 2026 一行，收录 556 篇论文、60 个概念、34 个实体、4 篇会议综述）
- `uv run scripts/lint_wiki.py --base HEAD`：0 error、0 新增断链、0 KaTeX 冲突、0 新增 bolt-on 警告（剩 3 条均为本批未触及的 [[Redis]]、[[SeBS]]、[[SurfaceFlinger]] 存量警告）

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
