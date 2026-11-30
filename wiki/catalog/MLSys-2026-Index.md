---
type: catalog
title: MLSys 2026 论文目录（135 篇）
updated: 2026-11-30
---

# MLSys 2026 论文目录（135 篇）

本页收录 MLSys 2026 全部 135 篇论文笔记索引。领域全景、跨方向技术脉络与争议见 [[MLSys-2026]]，返回首页见 [[index]]。

## LLM Serving 与调度 (22)

- [[AIRS-MLSys26]] — AIRS：受限资源下扩展在线推理
- [[BEAM-MLSys26]] — BEAM：SLO 约束下资源与功耗联合优化
- [[BOUTE-MLSys26]] — BOUTE：异构模型与 GPU 上的多目标贝叶斯优化服务
- [[BatchLLM-MLSys26]] — BatchLLM：大批量 LLM 推理前缀共享优化
- [[Breaking-the-Ice-MLSys26]] — Breaking the Ice：vLLM 冷启动延迟剖析
- [[FaaScale-MLSys26]] — FaaScale：无服务器推理的快速 LLM 弹性扩展
- [[Helios-MLSys26]] — Helios：自适应模型与早退选择的高效推理服务
- [[LAPS-MLSys26]] — LAPS：长度感知预填的 LLM 服务系统
- [[LLM-Deployment-Configurations-MLSys26]] — Llama 推理部署配置优化：挑战与经验
- [[LayeredPrefill-MLSys26]] — 分层预填充：以层组替代 token 分块的无停顿调度
- [[MorphServe-MLSys26]] — MorphServe：运行时量化换层与 KV 缓存伸缩
- [[OPTIKIT-MLSys26]] — OPTIKIT：企业 LLM 自动化优化平台
- [[Pragmatic-PD-Disaggregation-MLSys26]] — 大规模推理中预填充-解码分离的务实探索
- [[RaidServe-MLSys26]] — RaidServe：高可用的容错张量并行服务
- [[SHIP-MLSys26]] — SHIP：基于 SRAM 的超大推理流水线
- [[Semantic-Job-Search-Serving-MLSys26]] — LinkedIn 语义职位搜索 LLM 服务扩展
- [[SpanQuery-MLSys26]] — 用 Span Query 优化缓存与注意力局部性
- [[Stream2LLM-MLSys26]] — Stream2LLM：流式上下文与预填充重叠降低首字延迟
- [[SuperInfer-MLSys26]] — SuperInfer：超级芯片上的 SLO 感知轮转调度
- [[TokenWeave-MLSys26]] — TokenWeave：分布式 LLM 推理的计算通信重叠
- [[TriInfer-MLSys26]] — TriInfer：多模态大模型服务的混合分离式调度
- [[fabric-lib-MLSys26]] — fabric-lib：面向 LLM 系统的 RDMA 点对点通信

## KV Cache、长上下文与显存 (7)

- [[ContextPilot-MLSys26]] — ContextPilot：基于上下文复用的长上下文推理加速
- [[FlexiCache-MLSys26]] — FlexiCache：利用注意力头时间稳定性管理 KV 缓存
- [[Kitty-MLSys26]] — Kitty：动态通道级精度提升的 2-bit KV 缓存量化
- [[LocalityAware-BeamScheduling-MLSys26]] — 消费级 GPU 上测试时计算的局部性感知 beam 调度
- [[MAC-Attention-MLSys26]] — MAC-Attention：匹配–修正–补全的注意力计算
- [[OPKV-MLSys26]] — OPKV：分页 KV 缓存可召回稀疏插件框架
- [[SkipKV-MLSys26]] — SkipKV：选择性跳过 KV 生成与存储

## 训练系统与分布式并行 (15)

- [[AXLearn-MLSys26]] — AXLearn：模块化、硬件无关的大模型训练系统
- [[BOOST-MLSys26]] — BOOST：低秩大模型的瓶颈优化可扩展训练框架
- [[Charon-MLSys26]] — Charon：细粒度 LLM 训练推理统一模拟器
- [[DistCA-MLSys26]] — DistCA：核心注意力解耦的长上下文训练
- [[DreamDDP-MLSys26]] — DreamDDP：分层调度的部分同步加速 DDP
- [[FCP-MLSys26]] — FCP：面向预训练的可扩展上下文并行
- [[FlexTrain-MLSys26]] — FlexTrain：精度一致的弹性混合并行训练
- [[FreeScale-MLSys26]] — FreeScale：低扩展代价的序列推荐分布式训练
- [[HexiScale-MLSys26]] — HexiScale：异构环境下的 LLM 训练
- [[MTraining-MLSys26]] — MTraining：面向超长上下文训练的分布式动态稀疏注意力
- [[NEST-MLSys26]] — NEST：网络与内存感知的分布式训练设备放置
- [[ProTrain-MLSys26]] — ProTrain：LLM 训练自动内存管理
- [[PyLO-MLSys26]] — PyLO：PyTorch 可用的学习型优化器库
- [[Zorse-MLSys26]] — Zorse：异构 GPU 集群上的 LLM 训练效率优化
- [[veScale-FSDP-MLSys26]] — veScale-FSDP：灵活高性能的 FSDP 系统

## 强化学习后训练与推断加速 (9)

- [[DAS-MLSys26]] — DAS：面向 RL 训练的分布感知投机解码
- [[HetRL-MLSys26]] — HetRL：异构环境下的高效 LLM 强化学习
- [[Learning-from-Less-MLSys26]] — Learning from Less：低数据低算力下的 RLVR 有效性
- [[PRISM-MLSys26]] — PRISM：草稿模型的参数化重构推理
- [[ReSpec-MLSys26]] — ReSpec：优化强化学习系统中的推测解码
- [[SparseSpec-MLSys26]] — SparseSpec：稀疏注意力自推测加速推理
- [[SpecDecode-Bench-MLSys26]] — 投机解码实测：性能提升还是幻觉？
- [[SpecDiff-2-MLSys26]] — SpecDiff-2：扩散草稿器对齐加速投机解码
- [[TiDAR-MLSys26]] — TiDAR：扩散草稿与自回归输出的混合架构

## 内核、编译与自动调优 (14)

- [[ApproxMLIR-MLSys26]] — ApproxMLIR：复合 AI 系统精度感知编译
- [[BLASST-MLSys26]] — BLASST：基于 softmax 阈值的动态分块注意力稀疏
- [[CatWild-MLSys26]] — CatWild：TPU 生产负载编译器自动调优
- [[DynaFlow-MLSys26]] — DynaFlow：可编程算子调度的设备内并行框架
- [[Event-Tensor-MLSys26]] — Event Tensor：动态 Megakernel 编译
- [[FlashAttention-4-MLSys26]] — FlashAttention-4：面向 Blackwell 的内核流水线协同设计
- [[FlashInfer-Bench-MLSys26]] — FlashInfer-Bench：AI 生成 GPU 核闭环评测
- [[Flashlight-MLSys26]] — Flashlight：PyTorch 编译器加速注意力变体
- [[HipKittens-MLSys26]] — HipKittens：面向 AMD GPU 的高性能内核框架
- [[LLM-AutoTuner-Synthesis-MLSys26]] — LLM 自动生成自动调优优化算法
- [[MultiAgent-PyTorch-Tuning-MLSys26]] — 用 LLM 多智能体系统优化 PyTorch 推理
- [[ParallelKittens-MLSys26]] — ParallelKittens：简化多 GPU 内核开发
- [[TritorX-MLSys26]] — TritorX：为 ML ASIC 自动生成算子内核的智能体系统
- [[Wave-MLSys26]] — Wave：高性能 ML 的符号化 Python DSL

## 数值格式、量化与压缩 (6)

- [[CAGE-MLSys26]] — CAGE：面向量化感知训练的曲率感知梯度估计
- [[FP8-Flow-MoE-MLSys26]] — FP8-Flow-MoE：无转换 FP8 训练配方
- [[IntAttention-MLSys26]] — IntAttention：全整数注意力流水线边缘推理
- [[MixLLM-MLSys26]] — MixLLM：输出特征全局混合精度的 LLM 量化
- [[ScaleSearch-MLSys26]] — ScaleSearch：块浮点缩放因子搜索
- [[Shannonic-MLSys26]] — Shannonic：面向 ML 负载的熵最优压缩

## MoE 与稀疏化 (5)

- [[Attribution-Sparse-Activation-MLSys26]] — 基于归因的 LLM 稀疏激活
- [[CRAFT-MLSys26]] — CRAFT：细粒度逐层估计的专家副本分配
- [[FarSkip-Collective-MLSys26]] — FarSkip-Collective：解除 MoE 阻塞通信
- [[MoE-Serving-Tax-MLSys26]] — 解构 MoE 服务的隐性开销税
- [[MoEBlaze-MLSys26]] — MoEBlaze：突破现代 GPU 上 MoE 训练的显存墙

## 智能体、检索与记忆 (13)

- [[AccelOpt-MLSys26]] — AccelOpt：自我改进的加速器内核优化智能体
- [[AgenticCache-MLSys26]] — AgenticCache：缓存驱动的异步规划
- [[FlashAgents-MLSys26]] — FlashAgents：多智能体流式预填充重叠加速
- [[Hippocampus-MLSys26]] — Hippocampus：面向智能体的高效可扩展记忆模块
- [[LEANN-MLSys26]] — LEANN：低存储开销的向量索引
- [[Matrix-MLSys26]] — Matrix：点对点多智能体合成数据生成框架
- [[OSWorld-Human-MLSys26]] — OSWorld-Human：计算机使用智能体效率基准
- [[Ontology-Guided-Agent-Memory-MLSys26]] — 本体引导的对话 RAG 长期智能体记忆
- [[OpenHands-MLSys26]] — OpenHands：可组合的生产级软件智能体 SDK
- [[PROMPTS-MLSys26]] — PROMPTS：多智能体规划优化 LLM 训练与推理
- [[TELERAG-MLSys26]] — TELERAG：前瞻检索加速 RAG 推理
- [[Terminus-MLSys26]] — Terminus：向量检索的排名感知提前终止
- [[VeriMoA-MLSys26]] — VeriMoA：规格到 HDL 的免训练混合智能体框架

## 隐私、联邦与安全 (15)

- [[ADR-MLSys26]] — ADR：企业 MCP 智能体安全检测响应
- [[BOA-MLSys26]] — BOA：求解越狱预言机问题
- [[CSLE-MLSys26]] — CSLE：自主安全管理的强化学习平台
- [[DISAGG-MLSys26]] — DISAGG：联邦学习高效安全聚合协议
- [[DP-ZeRO-MLSys26]] — DP-ZeRO：零冗余的差分隐私分布式训练
- [[FLoRIST-MLSys26]] — FLoRIST：用奇异值阈值的高效联邦微调
- [[G-HEMP-MLSys26]] — G-HEMP：多 GPU 同态加密 GCN 隐私推理
- [[GPU-CC-Security-MLSys26]] — NVIDIA GPU 机密计算的安全剖析
- [[Hawkeye-MLSys26]] — Hawkeye：复现 GPU 级非确定性
- [[PARROT-MLSys26]] — PARROT：LLM 谄媚鲁棒性基准
- [[PLayer-FL-MLSys26]] — PLayer-FL：分层个性化的跨孤岛联邦学习
- [[Privatar-MLSys26]] — Privatar：隐私保护的多用户实时 VR 安全卸载
- [[ProToken-MLSys26]] — ProToken：联邦大模型的 token 级归因
- [[SONAR-MLSys26]] — SONAR：去中心化学习拓扑评测框架
- [[ZK-APEX-MLSys26]] — ZK-APEX：可执行证明的零知识近似个性化遗忘

## 可靠性、生产运维与基准 (13)

- [[Acela-MLSys26]] — Acela：数据中心软件升级的成本感知时长预测
- [[Catur-MLSys26]] — Catur：大规模 VM NUMA 放置的学习与尾延迟防护
- [[Chakra-MLSys26]] — Chakra：标准化执行迹的性能基准与协同设计
- [[DriftBench-MLSys26]] — DriftBench：LLM 服务基础设施漂移的测量与预测
- [[GhostServe-MLSys26]] — GhostServe：影子检查点实现容错 LLM 服务
- [[Guard-MLSys26]] — Guard：大规模训练的慢节点检测与节点健康管理
- [[ML-Productivity-Goodput-MLSys26]] — MPG：规模化 TPU 集群的 ML 生产力有效吞吐量
- [[ProfInfer-MLSys26]] — ProfInfer：基于 eBPF 的细粒度 LLM 推理剖析器
- [[QBL-MLSys26]] — QBL：亚线性运行时的实用对抗多臂老虎机
- [[SAKURAONE-MLSys26]] — SAKURAONE：开放以太网 AI HPC 系统与负载观测
- [[Sparing-Strategies-MLSys26]] — 大模型训练集群备件策略优化
- [[Uncertainty-Aware-Fallback-MLSys26]] — 拥抱不确定性：构建更韧性的 ML 计算机系统
- [[XPROF-MLSys26]] — XPROF：现代 ML 栈的可扩展剖析系统

## 加速器、硬件协同与数据流 (4)

- [[Dataflow-Is-All-You-Need-MLSys26]] — 数据流即一切：RDU 上的解码优化
- [[DirectComputeAccess-MLSys26]] — 面向大规模 ML 加速器的集合通信片上网络
- [[RocketPPA-MLSys26]] — RocketPPA：从硬件代码预测 PPA 的统一 LLM
- [[Spira-MLSys26]] — Spira：利用体素结构特性的稀疏卷积引擎

## 端侧与边缘推理 (5)

- [[CORE-MLSys26]] — CORE：移动 LLM 联合能效调频调度
- [[EarthSight-MLSys26]] — EarthSight：低延迟卫星智能分布式框架
- [[ExecuTorch-MLSys26]] — ExecuTorch：PyTorch 原生端侧部署框架
- [[HyperTinyPW-MLSys26]] — HyperTinyPW：TinyML 的生成式权重压缩
- [[PipelinedSharding-MLSys26]] — pipelined sharding：显存受限的端侧大模型推理

## 图、空间与生成式媒体 (7)

- [[CDLM-MLSys26]] — CDLM：一致性扩散语言模型加速采样
- [[GriNNder-MLSys26]] — GriNNder：用存储卸载突破全图 GNN 训练内存墙
- [[OutOfCore-UMAP-MLSys26]] — GPU 上大规模核外 UMAP
- [[Reparo-MLSys26]] — Reparo：抗丢包的生成式视频会议编解码
- [[StreamDiffusionV2-MLSys26]] — StreamDiffusionV2：动态交互式视频生成的流式系统
- [[SwiftGS-MLSys26]] — SwiftGS：GPU 上 3D 高斯泼溅的算法系统协同优化
- [[db-SP-MLSys26]] — db-SP：双维度负载均衡的稀疏注意力序列并行

---

合计 135 篇。
