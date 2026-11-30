---
type: synthesis
title: MLSys 2026 会议全景综述
kind: conference-summary
tags: [MLSys26, conference-summary, machine-learning-systems, llm-serving, ml-compilers]
updated: 2026-11-30
---

# MLSys 2026 会议全景综述

本综述基于 **MLSys 2026** 全部 **135 篇**已读入论文（`wiki/papers/*-MLSys26.md`），以及为这批论文新建/更新的 **55 个概念页**与 **34 个实体页**，梳理本届会议的领域分布、技术脉络与开放争议。逐篇索引见 [[MLSys-2026-Index]]，返回首页见 [[index]]。

与 [[ATC-2026]]（135 篇）和 [[OSDI-2026]]（136 篇）对照阅读价值最大：三届在同一批技术议题上给出了**不同强度的结论**，本页在末节标注这类印证与反转。

## 方向分布统计

| 研究方向 | 论文数 | 占比 | 核心概念与实体 |
|---|---:|---:|---|
| LLM Serving 与调度 | 22 | 16.3% | [[LLM-Serving]]、[[Disaggregated-Serving]]、[[Chunked-Prefill]] |
| KV Cache 与长上下文 | 7 | 5.2% | [[KV-Cache]]、[[Prefix-Caching]]、[[Long-Context-Inference]] |
| 训练系统与分布式并行 | 15 | 11.1% | [[Model-Parallelism]]、[[GPU-Collective-Communication]]、[[Compute-IO-Overlap]] |
| RL 后训练与推断加速 | 9 | 6.7% | [[LLM-RL-Training]]、[[Speculative-Execution]] |
| 内核、编译与自动调优 | 14 | 10.4% | [[ML-Compilers-and-Kernels]]、[[Kernel-Scheduling]]、[[CUDA-Graph]] |
| 数值格式、量化与压缩 | 6 | 4.4% | [[Quantization]]、[[GPU-Memory-Management]] |
| MoE 与稀疏化 | 5 | 3.7% | [[MoE]]、[[Sparse-Attention]] |
| 智能体、检索与记忆 | 13 | 9.6% | [[AI-Agent-Systems]]、[[RAG]]、[[ANNS]]、[[Agent-Memory]] |
| 隐私、联邦与安全 | 15 | 11.1% | [[Federated-Learning]]、[[Confidential-Computing]]、[[Formal-Verification]] |
| 可靠性、生产运维与基准 | 13 | 9.6% | [[Cloud-Production-Operations]]、[[ML-Performance-Modeling]]、[[Memory-Observability]] |
| 加速器、硬件协同与数据流 | 4 | 3.0% | [[ML-Hardware-Codesign]]、[[Energy-Efficient-Computing]] |
| 端侧与边缘推理 | 5 | 3.7% | [[On-Device-Inference]]、[[Energy-Efficient-Computing]] |
| 图、空间与生成式媒体 | 7 | 5.2% | [[Graph-Processing]]、[[Generative-Media-Systems]]、[[Diffusion-LLM]] |
| **合计** | **135** | **100%** | — |

与另外两届相比，MLSys 2026 的分布有一个结构性差异：**训练与推理两侧几乎对称**（训练 15 篇 + RL 后训练 9 篇 对 Serving 22 篇 + KV 7 篇），而且「内核/编译/量化/MoE」合计 25 篇（18.5%）远超 ATC 与 OSDI 的同类占比。这不是选题偏好，而是会议定位的直接投影——MLSys 把「模型如何映射到硬件」当成一等问题，服务系统只是其中一段。

## 宏观图景：六个同时发生的转移

1. **优化单位持续下沉，直到硬件原语**。serving 侧从「请求与批次」下沉到阶段、层组、模态（[[LAPS-MLSys26]] 在预填内部再按长度分离、[[LayeredPrefill-MLSys26]] 把切分轴从 token 换成层组、[[TriInfer-MLSys26]] 拆成 encode/prefill/decode 三段），kernel 侧则下沉到 SM 与指令（[[Dataflow-Is-All-You-Need-MLSys26]] 把整个 decoder 层折成一个内核，每 token 只需 4 次内核调用）。共同判据是：**同步边界的数量比每个边界内的效率更决定端到端延迟**。

2. **「分离 / 均衡 / 对称」全部从默认前提退为条件最优**。[[Pragmatic-PD-Disaggregation-MLSys26]] 给出 PD 分离的流量条件（prefill 重与大模型受益最大，decode 重时共置加 piggyback 更划算），[[LLM-Deployment-Configurations-MLSys26]] 在生产环境给出支持但带条件的版本；[[FCP-MLSys26]] 直接用任意点对点通信否掉环拓扑的必要性；[[CRAFT-MLSys26]] 与 [[MoE-Serving-Tax-MLSys26]] 更在「均衡是不是目标」上正面冲突——前者证明过度复制会吃吞吐，后者测出 decode 阶段的偏斜反而是有利的。

3. **测量与指标本身成为一等研究对象**。[[ML-Productivity-Goodput-MLSys26]] 指出容量、占用率、占空比可以同时很高而任务没有前进，[[DriftBench-MLSys26]] 指出聚合指标会把 23.85% 的 prompt 翻转掩盖成 +1.15% 的净变化，[[SpecDecode-Bench-MLSys26]] 用生产级实测把投机解码的加速比从「论文上限」拉回 batch 相关的 1.21–1.73×，[[OSWorld-Human-MLSys26]] 用人工最优轨迹证明领先智能体的瓶颈在步数而非单步延迟。这一条与 ATC/OSDI 的「采样偏差」结论同源，但 MLSys 的版本更彻底：**先质疑量，再优化系统**。

4. **决策时机在两端同时移动**。一端推到部署前（离线 profile、编译期特化、[[FlashInfer-Bench-MLSys26]] 的生成—评测闭环），另一端推到运行期（[[MorphServe-MLSys26]] 运行时换入量化层并把精度退化从 2.34%–9.47% 压到 0.51%–3.82%，[[BEAM-MLSys26]] 把 batch 与 DVFS 当成共享同一笔延迟余量的两个轴）。中间地带被 [[LLM-Agentic-Optimization|LLM 智能体]]占据：[[AccelOpt-MLSys26]]、[[TritorX-MLSys26]]、[[CatWild-MLSys26]] 把「人写配置」换成「系统搜索/生成配置」，并且都诚实报告收益主要来自搜索成本而非质量上限。

5. **复用单位的语义化**。[[KV-Cache|KV 复用]]不再以 token 为单位：[[SpanQuery-MLSys26]] 用带交换性约束的表达式树声明可复用片段，[[BatchLLM-MLSys26]] 按整批构成重排请求，[[FlexiCache-MLSys26]] 按注意力头的时间稳定性决定搬不搬，[[AgenticCache-MLSys26]] 复用的是「计划转移」而非内容。语义单元越大，命中判据越要精确——这也是 [[Semantic-Caching]] 一批工作共同收紧到「精确指纹 + TTL」的原因。

6. **精度与带宽的账本被重新排布**。低比特的理论收益已被硬件兑现，于是论文都在处理边界开销：[[FP8-Flow-MoE-MLSys26]] 记录逐 kernel 替换只拿到约 3% 吞吐、重构数据流后到 21%；[[IntAttention-MLSys26]] 发现 INT8 GEMM 之后 softmax 的反量化段从 13%–19% 涨到 57%–65%；[[Shannonic-MLSys26]] 反向证明无损熵编码可以压过 INT4 分组量化（4.38 对 4.50 bit/weight）。[[ScaleSearch-MLSys26]] 的消融顺势给出冷水：格式层微调的单项贡献小于「把 attention-sink 留在全精度」这类结构取舍。

## 十三个方向技术脉络
### 1. LLM Serving 与调度（22 篇）

本节的共同变化是**优化单位持续下沉**：从「请求与批次」下沉到阶段、层、模态，一直到 SM。[[LAPS-MLSys26]] 把 [[Disaggregated-Serving|PD 分离]] 下移一层，指出预填内部「长 vs 短」的干扰不会被跨阶段分离消除；[[LayeredPrefill-MLSys26]] 把切分轴从 token 换成层组；[[TriInfer-MLSys26]] 把 MLLM 拆成 encode/prefill/decode 三段，并直接用图 5、图 6 说明最优分离布局随 SLO 翻转。三篇合起来给出一个判断：分离式服务的收益不来自「分不分」，而来自切在哪一层、按什么轴切。

但「分离一定更好」这个前提正被两份经验研究打折。Meta 的 [[LLM-Deployment-Configurations-MLSys26]] 在生产规模上是支持者：在线严格延迟下 70B 吞吐高 1.5–1.8×、405B 高 1.8–2.2×，并称把大多数在线服务迁到分离运行时换来约 30% 的容量节省。[[Pragmatic-PD-Disaggregation-MLSys26]] 用数据中心级模拟给出条件：prefill 重流量与超过 10B 的模型受益最大，decode 重流量下共置加 piggyback 更划算，而真正吃掉另一半收益的是动态速率匹配（相对最佳静态部署仍有 2× goodput）。两条结果并不矛盾，只是把「分离」从架构结论降级成需逐流量验证的旋钮。

预填侧出现了明确的反转。[[LayeredPrefill-MLSys26]] 用 MoE 的结构性代价否掉 token 轴：chunk 512 时每 token 能耗 60 mJ、chunk 2048 降到 32 mJ，但 p99 TBT 从 48 ms 涨到 129 ms 直接越过 SLO；改走层轴后 SLO 达成率领先 chunked prefill 14–45%，Qwen 上每 token 能耗从 56.6 降到 44.2 mJ。[[LAPS-MLSys26]] 补上另一半：按 prompt 长度双队列后，8 个预填实例上 SLO 违规从带路由 SGLang 的 4.7% 降到 0；同时它诚实报告了负面结果——只开 CUDA Graph 有时反而降吞吐，只有分离带来更集中的长度分布之后图化收益才转正。

缓存路线内部在互相证伪。[[BatchLLM-MLSys26]] 说 vLLM 的 [[Prefix-Caching|隐式前缀缓存]] 靠 LRU 淘汰，只看历史不看整批构成，产业负载 KV 复用率 58.1% 对 35.8%，端到端 1.3–10.8×；[[SpanQuery-MLSys26]] 说块哈希链是为「只追加前缀」的 chat 设计的，RAG 里换一个片段顺序命中率就渐近 0%，改成带交换性约束的表达式树后 RAG 与嵌套生成 TTFT 降 10–20×（CacheBlend 报告的是 3–4×）；[[AIRS-MLSys26]] 站在 [[Semantic-Caching]] 光谱最保守一端，完全不做语义匹配，只用关键字段哈希加模型 ID 与 90 天 TTL 硬失效，拿到 40% 命中率。[[Stream2LLM-MLSys26]] 则把失效判定压到 LCP 粒度，在 QPS 4 时 TTFT 快 10.8–11.0×，但它自己也量出反面：KV 池打满后默认流式调度 P99 掉到 0.19×，流式而调度不当比不流式更差。

第二组张力在「决策何时做出」。[[BEAM-MLSys26]] 把 batch 与 DVFS 看作共享同一笔延迟余量的两个轴，Llama3.3-70B 上只用 Vanilla vLLM 的 49% 能耗，TTFT/TBT 达成率 94.9%/94.5%；[[MorphServe-MLSys26]] 把量化从部署期决定改成运行期可回退，SLO 违规平均降 92.45%、P95 TTFT 改善 2.9–15.7×，精度退化 0.51%–3.82%，而对照的静态 INT4 是 2.34%–9.47%。两篇反对的是同一件事：把峰值条件写死在低负载期。同一条逻辑推到流程层就是 [[OPTIKIT-MLSys26]]（把优化工时从 80–100 小时压到 15–25 小时、吞吐超 2×），推到负载形态层就是 [[Semantic-Job-Search-Serving-MLSys26]]（prefill-only，剪枝加描述压缩把 prompt 从约 900 token 降到 220，单 GPU 达 2000 条目/秒、约 10×，并记录了量化只带来最多 10% 而被否决）。

最后一组把瓶颈从算法搬到硬件、互联与可靠性。[[TokenWeave-MLSys26]] 说 TP 推理通信仍占端到端 9–23%，把 AllReduce 与 RMSNorm 熔成用 NVSHARP 的核后只占 2–8 个 SM、单迭代 1.28×；[[SuperInfer-MLSys26]] 指出 GH200 上 vLLM 的卸载引擎实际只跑到约 10 GB/s，而 C2C 可达约 200 GB/s，差距在软件栈，补齐后 TTFT 达标率提升 74.7%；[[SHIP-MLSys26]] 干脆换掉 HBM 前提，用 230 MB 片上 SRAM 的 LPU 搭 TP=16/PP=95 的流水线，代价是 388 W/LPU 对 1788 W/GPU 的功耗口径下峰值效率仍不及 GPU；[[RaidServe-MLSys26]] 提醒可靠性账单：TP 域内单卡故障要重算超过 20 秒的 KV，承认「不规则的卡数」并用循环 KV 放置后吞吐 1.28–1.71×、从主机恢复备份 KV 比重算快 41.5×。[[fabric-lib-MLSys26]] 补上通信原语层，用无顺序假设的 WRITEIMM 同时覆盖 ConnectX 与 EFA，两端都到 400 Gbps，1T 参数权重传输 1.2 s 对既有系统报告的 10–100 s。冷启动这条线上，[[Breaking-the-Ice-MLSys26]] 把 vLLM 启动拆成六步发现是 CPU 主导（Llama3.2-3B 20.32 s，H100 相对 L40S 几乎无加速），[[FaaScale-MLSys26]] 则绕开「传完再服务」，用组播加流水线推理把 TTFT 相对 FaaSNet 快 2×、相对 ServerlessLLM 快 8×。

- [[AIRS-MLSys26]] — 配额受限的 autorater 推理：优先级调度加客户端指纹缓存（命中 40%），TPU duty cycle 贴近 1。
- [[BEAM-MLSys26]] — 把延迟余量同时分给 chunk、microbatch 与 DVFS，Llama3.3-70B 能耗降到 vLLM 的 49%。
- [[BOUTE-MLSys26]] — 模型路由与异构部署联合做多目标贝叶斯优化，同质量下成本平均降 39.7%。
- [[BatchLLM-MLSys26]] — 显式识别整批共享前缀并重排请求，KV 复用率 58.1% 对 vLLM 的 35.8%。
- [[Breaking-the-Ice-MLSys26]] — 把 vLLM 启动拆成六步，发现由 CPU 主导；解析模型预测的 MSE 为 2.42 s。
- [[FaaScale-MLSys26]] — 组播分发与流水线推理重叠，TTFT 相对 FaaSNet 快 2×、相对 ServerlessLLM 快 8×。
- [[Helios-MLSys26]] — 多早退模型互补切换并按需加载层，吞吐 1.48×、批大小最多 15.14×。
- [[LAPS-MLSys26]] — 在预填内部再按 prompt 长度分离，预填延迟降超 30%、SLO 违规减 28%。
- [[LLM-Deployment-Configurations-MLSys26]] — Meta 生产经验：分离式运行时 70B 吞吐高 1.5–1.8×，约省 30% 容量。
- [[LayeredPrefill-MLSys26]] — 用层组代替 token 分块，MoE 上 SLO 达成率领先 chunked prefill 14–45%。
- [[MorphServe-MLSys26]] — 运行期换入量化层并联动扩 KV 缓存，SLO 违规平均降 92.45%。
- [[OPTIKIT-MLSys26]] — 把量化与调优编排成流水线，单次优化工时从 80–100 小时压到 15–25 小时。
- [[Pragmatic-PD-Disaggregation-MLSys26]] — 数据中心级测绘：prefill 重流量与大模型受益最大，动态速率匹配最关键。
- [[RaidServe-MLSys26]] — 承认不规则卡数并用循环 KV 放置与主动备份，吞吐 1.28–1.71×、恢复快 41.5×。
- [[SHIP-MLSys26]] — 以 SRAM 片上存储搭 TP=16/PP=95 的流水线，用确定性换低延迟。
- [[Semantic-Job-Search-Serving-MLSys26]] — LinkedIn 职位排序：剪枝加描述压缩，单 GPU 达 2000 条目/秒，约 10×。
- [[SpanQuery-MLSys26]] — 用交换性约束统一 RAG 与嵌套生成，两类负载 TTFT 降 10–20×。
- [[Stream2LLM-MLSys26]] — 两阶段调度把检索与预填充重叠，QPS 4 时 TTFT 快 10.8–11.0×。
- [[SuperInfer-MLSys26]] — SLO 感知轮转调度加 NVLink-C2C 全双工 KV 引擎，TTFT 达标率提升 74.7%。
- [[TokenWeave-MLSys26]] — 把 AllReduce 与 RMSNorm 熔成 NVSHARP 核，只占 2–8 SM，单迭代 1.28×。
- [[TriInfer-MLSys26]] — 把 MLLM 拆成 encode/prefill/decode 并按 SLO 搜索布局，goodput 高 2.0–7.9×。
- [[fabric-lib-MLSys26]] — 用无顺序假设的 WRITEIMM 统一 ConnectX 与 EFA，两端均达 400 Gbps。

### 2. KV Cache、长上下文与显存（7 篇）

这 7 篇的共同前提是：[[Long-Context-Inference|长上下文]] 下 [[KV-Cache]] 已是显存与带宽的第一成本，而「按重要性分数丢 token」这条主流路线正在被集体质疑。[[MAC-Attention-MLSys26]] 说压缩与淘汰损害保真，且代价随任务不均匀（延迟召回与长文生成受影响最重）；[[ContextPilot-MLSys26]] 说近似 KV 匹配在三个模型与三个数据集上准确率掉 9–11%（约 60% 掉到 50%），误差还会在多轮交互里累积；[[SkipKV-MLSys26]] 说 H2O、SnapKV、R-KV 在 CoT 上全部失准，且逐 token 淘汰会让模型生成得更长而不是更短。三篇否定的对象相同，给出的替代路径完全不同。

第一条替代是**复用已算过的结果，而不是重建信息**。[[MAC-Attention-MLSys26]] 不改表示也不丢 token，而是复用同一解码流里语义相近的 query 已经算出的注意力，并给出两个可核对的工程判断：匹配必须在 pre-RoPE 空间做（RoPE 的相对旋转会随间隔把相近 query 推远），复用误差集中在匹配点附近，只需重算宽度 r 的窄带；128K 上每 token 延迟降超 60%、LLaMA 上最多 2.6×。[[ContextPilot-MLSys26]] 则改输入而不是改注意力：把复用判定从 token 粒度抬到上下文块粒度，主动重排去重来制造可复用前缀，SGLang + Qwen3-32B 的命中率从 8.49% 经对齐与调度两段升到 33.97%，MultihopRAG 上相对 LMCache 3.08×。两篇的分歧在于谁让步：一个让注意力让步，一个让输入顺序让步。

第二条是**精度与容量在更细粒度上再分配**。[[Kitty-MLSys26]] 的切入点是设计空间扫描得到的一个非对称结论：2-bit 前提下抬高 Key 比抬高 Value 收益大得多，而通道级敏感度极不均匀，于是只把约 25% 的高敏感 Key 通道留 4-bit（[[Quantization|量化]] 粒度从整份缓存收窄到通道） 就能接近 FP16——Qwen3-8B 上比 KIVI-K2V2* 平均高 5.17，KV 内存降近 8×，同显存预算下 batch 大 8×、吞吐达 FP16 的 2.1–4.1×。这与「整体降到几位」的问法正交，也和 KVQuant 的离群值保留、MiniKV 的层间位宽分配不冲突。

第三条是**在存储层级上重排，但决策依据互相相反**。[[FlexiCache-MLSys26]] 在 [[Memory-Tiering|存储层级]] 上按头的**时间稳定性**决定搬不搬：稳定头只把 top-K 页留在 GPU、不稳定头整份留在 GPU，显存省约 70%，0.4 req/s 时平均 TPOT 从 71.5 ms 降到 34.6 ms。[[OPKV-MLSys26]] 按**时间局部性**决定留什么，并指出更根本的病灶是粒度错配——token 级选择配页级管理会带来约 4× 的 I/O 放大，而召回开销随 batch 线性增长使算法原型无法上生产；做成插件后 InfiniGen + OPT-6.7B 解码吞吐提升 77.39%。[[LocalityAware-BeamScheduling-MLSys26]] 把同一思路推到极端：TTC 在 64 beam 下 KV 占总显存 80% 以上、I/O 占运行时间 85%，它不减少要用的 KV，而是重排 step 内执行序让同一段 KV 在被驱逐前被用完，搬运量降到 step 128 时的 0.9%、端到端 3.39–9.72×。

第四条是**把干预挪到生成侧**。[[SkipKV-MLSys26]] 发现 token 级淘汰会让模型靠「重新推导」补偿被切碎的上下文，于是把淘汰粒度抬到句子、同时用引导向量抑制非执行性思考：AIME-24 上用低 6.7 倍的 KV 达到与 FullKV 相同精度，总生成长度相对 FullKV 最多减 28%、相对 R-KV 减 32%–48%，吞吐最高 9.6×。这条与前三条的差别在于它承认「KV 里该留什么」受生成行为影响，而不只是受注意力分数影响。

- [[ContextPilot-MLSys26]] — 上下文块级去重与重排制造可复用前缀，SGLang 命中率从 8.49% 升到 33.97%。
- [[FlexiCache-MLSys26]] — 按 KV 头的时间稳定性决定搬或不搬，显存省约 70%、平均 TPOT 快 2.1×。
- [[Kitty-MLSys26]] — 只把敏感 Key 通道抬到 4-bit，KV 内存降近 8×，同显存下 batch 大 8×。
- [[LocalityAware-BeamScheduling-MLSys26]] — 用 token 内与 beam 间局部性重排 TTC 执行序，搬运量降到 0.9%。
- [[MAC-Attention-MLSys26]] — 复用相近 query 已算出的注意力，128K 上每 token 延迟降超 60%。
- [[OPKV-MLSys26]] — 把稀疏做成插件、召回下沉为框架能力，解码吞吐提升 1.3–1.8×。
- [[SkipKV-MLSys26]] — 淘汰粒度抬到句子并在生成侧抑制冗长，KV 少 6.7 倍而精度不降。

### 3. 训练系统与分布式并行（15 篇）

本节最强的共同结论是：**「对称」与「固定切分」本身是最大的浪费来源**，这条结论直接落在 [[Model-Parallelism]] 的搜索空间上。[[HexiScale-MLSys26]] 把这一点量化得最干脆：Llama-2 13B 在三类异构机器上，纯 PP 的气泡超过 22%、跨机 TP 单层通信估计 1.88 s（NVLink 上只要 0.01 s）、折中 DP 方案 9.90 s，而允许非对称切分后 Megatron 估计的 41.52 s 降到 25.55 s；在与同构以太网基线对齐峰值 FLOPS 的前提下，MFU 差距最小 0.3%、平均 3.5%。[[Zorse-MLSys26]] 指出根因是把「参数是否常驻」与「取参数的频率」绑死了，用 ministage 交错把这个二选一变成连续区间，相对所有 baseline 最高 3×。[[FlexTrain-MLSys26]] 则从另一头给出约束：只有 PP 度是改变并行度时不改浮点累加顺序的那一维，所以弹性要保精度就必须以 PP 为主，只调 PP 时 JCT 提速 1.55–1.73×，放宽一致性用 DP+PP 能到 2.27× 但曲线就分离了。

顺这条线往下，切分轴本身成了搜索变量。[[DistCA-MLSys26]] 把无参数的 core attention 从线性层里切出来，按 token 粒度重批到独立 attention server，靠「无状态 + 可组合」同时解决算力与显存均衡，端到端 1.35×，并报告容差从 0 调到 0.15 可把显存需求降 20–25% 而时延不变。[[FCP-MLSys26]] 更进一步，直接否定环拓扑的必要性：Hopper 配 50 GB/s 的 ConnectX-7 时只需 22 GB/s 就能藏住通信，于是把序列切成与长度无关的定长块、用任意 P2P 装箱，attention MFU 提升 1.13–2.21×，计算与通信不均衡都低于 5%，而 ByteScale 因为只给 O(L) 的卡承担 O(L²) 的计算，失衡最高到 70%。[[MTraining-MLSys26]] 处理的是稀疏模式下的同类问题：95% 稀疏、32 路 CP 时 worker 级 imbalance degree 达 3.17，实际加速只有理论值的三分之一；把稀疏的斜线形态与环 attention 的分层通信对齐后，512K 上下文吞吐最高 6×。

分片格式这一层出现了两种互补的「重新结构化」。[[veScale-FSDP-MLSys26]] 说 FSDP 的病根是分片格式被写死——元素级切分丢形状、行级切分对不齐量化块，于是把粒度提升成 DTensor 的新 placement，MoE 上相对所有 baseline 高 11–66%、峰值显存降 16–30%，并顺手把 FSDP2 交错拷贝的 14% 开销去掉。[[BOOST-MLSys26]] 说低秩模型的病根是同步点位置，把 TP chunk 边界挪一个线性层、让集合通信作用在 `[b,s,r]` 而不是 `[b,s,d]` 上，提速 1.46–1.91×，通信比朴素低秩快 5.3×、甚至低于全秩基线。[[ProTrain-MLSys26]] 走的是相反方向：为了让代价模型可解析，主动**限制**内存策略的自由度（预分配 buffer、固定淘汰序列），换来四卡 3090 上比其余框架高 1.77–2.71×、单张 3090 可训 34B。

模拟与放置这一对给出了两种对立但都成立的粒度答案。[[Charon-MLSys26]] 认为精度只能来自算子级建模加实测锚点，并用消融证明纯解析后端在 FlashAttention-3 上 MAE 达 31.84%、而 prediction 引擎是 2.22%，整体误差低于 5.35%。[[NEST-MLSys26]] 认为网络不必按设备对建模，聚成 3–5 个离散 level 就够，把显存可行性写进 DP 状态转移后相对 Alpa-E 2.43×、相对 Phaze 1.19×，搜索从 Alpa 的 48 小时压到 3 分钟到 1.5 小时。一个往下细到算子，一个往上粗到拓扑层，两者都在同一份证据上说明「粒度选错才是主要误差源」。

最后两篇处理的是抽象层与领域差异。[[AXLearn-MLSys26]] 把「模块化」变成可度量命题（LoC-complexity），接 RoPE 与 MoE 是 O(1) 改动而其他系统为 O(N·M)，并给出 256 到 4096 卡 MFU 从 63.0% 降到 52.4% 的弱扩展曲线；[[PyLO-MLSys26]] 把学习型优化器的瓶颈从「算不动」重定义为访存与启动（朴素实现每步 74–252 次 kernel launch），融合后单步时间降 86–88%。[[FreeScale-MLSys26]] 与 [[DreamDDP-MLSys26]] 分别代表推荐与地理分布两个极端：前者用均衡采样加 SM-Free 通信重叠把气泡减少 90.3%，后者把一次全模型同步拆成按层的软同步点、迭代时间提速 1.73–5.22×，并顺手给出一个反直觉结论——部分同步的测试精度曲线快于全同步。

- [[AXLearn-MLSys26]] — 用严格封装把新增功能压到 O(1) 改动，接 RoPE 只需约 10 行。
- [[BOOST-MLSys26]] — 把 TP 同步点挪到低秩激活上，提速 1.46–1.91×，通信比朴素低秩快 5.3×。
- [[Charon-MLSys26]] — 算子级模块化统一训练与推理模拟，总体预测误差低于 5.35%。
- [[DistCA-MLSys26]] — 把无参数的 core attention 切成 token 任务重批，训练吞吐 1.35×。
- [[DreamDDP-MLSys26]] — 把一次全模型同步拆成按层的软同步点，迭代时间提速 1.73–5.22×。
- [[FCP-MLSys26]] — 用定长块与任意点对点通信替代环，attention MFU 提升 1.13–2.21×。
- [[FlexTrain-MLSys26]] — 只调 PP 度以保住逐位一致的精度，JCT 提速 1.55–1.73×。
- [[FreeScale-MLSys26]] — 均衡采样加 SM-Free 通信重叠，推荐训练气泡减少 90.3%。
- [[HexiScale-MLSys26]] — 支持非对称 TP/PP/DP 并用层次图划分分配，异构件 MFU 差距 0.3%。
- [[MTraining-MLSys26]] — 让稀疏环 attention 与斜线形态对齐，512K 上下文吞吐最高 6×。
- [[NEST-MLSys26]] — 把显存可行性放进 DP 状态转移、拓扑聚成少数 level，吞吐 2.43×。
- [[ProTrain-MLSys26]] — 用确定性内存策略换可解析的代价模型，吞吐提升 1.77–2.71×。
- [[PyLO-MLSys26]] — 把学习型优化器的特征构造与前向融成一遍，单步时间降 86–88%。
- [[Zorse-MLSys26]] — 用 ministage 交错解耦参数驻留与取参频次，吞吐最高 3×。
- [[veScale-FSDP-MLSys26]] — 用 RaggedShard 让分片边界对齐量化块，吞吐高 5–66%。

### 4. 强化学习后训练与推断加速（9 篇）

这一节的起点是一个共同测量：**RL 后训练的时间已经被 rollout/生成吃掉**。[[DAS-MLSys26]] 测得 rollout 占总训练时间超过 70%，且因为是同步 barrier，整个 step 的 makespan 由少数长轨迹决定；[[ReSpec-MLSys26]] 在 7B、8K 最大响应长度下测得 generation 占墙钟最高 86%（code 模型 75%）。[[HetRL-MLSys26]] 从资源侧补上另一半：PPO 一个 workflow 就有四个模型六个任务，而现有 RL 系统（verl、OpenRLHF）的调度搜索空间里根本没有硬件异构这一维，它把联合调度写成约束优化并证明 NP-hard，跨区域异步场景相对 verl 最高 9.17×。

[[Speculative-Execution|投机解码]] 因此被整体搬进 [[LLM-RL-Training|RL 训练循环]]，但落地时撞上和 serving 不同的三个约束。[[ReSpec-MLSys26]] 的消融把问题拆得很清楚：大 batch 下独立序列已接近高利用率，SD 的额外并行没有边际收益而 draft 开销照付（同一配置 batch 2 是 1.46×、batch 32 掉到 0.76×）；drafter 随 actor 更新迅速陈旧；验证路径的数值非确定、探索收窄与接受概率方差叠加会把奖励拉下来。[[SparseSpec-MLSys26]] 从负载形态补上第三个前提（[[Sparse-Attention|稀疏注意力]] 在此处成了加速器而非压缩器）：推理模型输出极长（Qwen3-14B 在 AIME 上平均 13542 token，非推理的 Qwen-2.5-32B 只有 2593），Qwen3-8B 在 H100、batch 128、输出 8192 时单步 KV 加载 21 ms、占端到端 70% 以上，这才是 SD 真正对症的地方。

「drafter 该多新鲜」这个问题上出现了本节最干净的对立。[[DAS-MLSys26]] 认为 policy drift 使任何离线训练的 drafter 都会过期，连 EAGLE-2 的 confidence 校准也会漂移，所以正确形态是**无参数、按历史索引、按滑动窗口刷新**的 suffix tree，rollout 时间降超 50%（math）与约 25%（code），且与 VeRL 的 reward 曲线一致。[[ReSpec-MLSys26]] 认为 drafter 必须在线更新，用 rollout 自带的 target logits 与标量 reward 做奖励加权蒸馏，组件分解显示单是 Reward-Weighted KD 就到 1.48×、加 Adaptive Server 再 12%、加 Async Overlap 到 1.78×。值得注意的是 ReSpec 报告「直接接 EAGLE-3」的验证分掉到 0.15–0.2，正是 DAS 所说校准漂移的实测版本——两条路线在同一个失败模式上取得一致，只是修法相反。

草稿器本身有三条互不重叠的改进方向。[[PRISM-MLSys26]] 观察到草稿难度在同一轮里逐 step 上升，于是把不同 draft step 的计算分散到不同参数集上，容量随 step 增长而单步激活不变，相对 SGLang 超 2.6×，同激活参数量下接受长度比 EAGLE-2 高 14.09%。[[SpecDiff-2-MLSys26]] 认为并行草稿的瓶颈在**对齐**而非容量——扩散草稿器把联合分布写成各位置边际之积，AR 验证器按前缀条件逐 token 判定，于是它用 streak distillation 优化整窗而非只对齐首位，全配置平均 4.22×、相对 EAGLE-2 提升超 30%。[[TiDAR-MLSys26]] 认为两个分解能在同一次前向里同时发生：用因果掩码做链式联合分布的拒绝采样，同时对拒绝采样的所有可能结果并行预生成下一段草稿，1.5B 上 4.71×、8B 上 5.91×，并声称这是扩散路线首次在效率上超过投机解码。

两篇非系统论文给整节降温。[[SpecDecode-Bench-MLSys26]] 在生产级 vLLM 上测四种变体，发现验证占执行时间 42%–95%、加速比随 batch 单调下降（Llama3.1-8B 从 batch 1 的 1.73× 降到 batch 128 的 1.21×）、树式验证在 batch 64 时 k=21 跌破 1×，并用 oracle 模拟器指出上界（InstructCoder 上约 2.75×）与最好实测（约 2.1×）之间仍有明显空间。[[Learning-from-Less-MLSys26]] 则质疑整个 RLVR 叙事的前提：在程序化数据上，Mixed 100 条与 Easy 500 条效果相当（约 5× 样本效率），难度多样性可以替代数据量，单纯增加同难度样本反而退化；Graph 域被最大生成长度压死（奖励分量里提取失败占 59%–73%），说明「数据少」有时不是数据问题。

- [[DAS-MLSys26]] — 用滑动窗口的 suffix tree 当 drafter，rollout 时间降超 50% 且 reward 曲线一致。
- [[HetRL-MLSys26]] — 把多模型多任务调度写成约束优化，跨区域异步场景相对 verl 达 9.17×。
- [[Learning-from-Less-MLSys26]] — 程序化数据上难度多样性可替代数据量，样本效率达 5×。
- [[PRISM-MLSys26]] — 按 draft step 分散参数，接受长度比 EAGLE-2 高 14.09%、相对 SGLang 超 2.6×。
- [[ReSpec-MLSys26]] — 在线维护 SD 配置与草稿新鲜度，端到端峰值 4.53×、稳态约 1.8×。
- [[SparseSpec-MLSys26]] — 复用验证阶段算出的注意力分数做稀疏草稿，吞吐最高 2.13×。
- [[SpecDecode-Bench-MLSys26]] — 生产级实测：验证占 42%–95%，batch 128 时加速降到 1.21×。
- [[SpecDiff-2-MLSys26]] — 用离散扩散草稿器并对齐整窗而非首位，全配置平均 4.22×。
- [[TiDAR-MLSys26]] — 同一次前向既做因果拒绝采样又并行预生成草稿，吞吐 4.71–5.91×。

### 5. 内核、编译与自动调优（14 篇）

这一节最一致的方法论（也是 [[ML-Compilers-and-Kernels]] 的核心议题）是：**先算出瓶颈该落在哪个单元，再决定谁做什么**。[[FlashAttention-4-MLSys26]] 给出硬件的扩展不对称——Blackwell 的 BF16 张量核每 SM 每时钟从 4096 涨到 8192 ops，而 MUFU 仍是 16 ops、共享内存读带宽仍是 128 字节，于是共享内存流量与指数运算合计超过 MMA 计算时间 25%–60%，解法是把指数运算分一部分给 FMA、把共享内存流量分一部分给 TMEM、用 2-CTA MMA 把归约原子操作砍半；结果在 BF16 上最高 1.3× 于 cuDNN 9.13、峰值 1613 TFLOPS 约合 B200 理论上限的 71%。[[ParallelKittens-MLSys26]] 在 [[Compute-IO-Overlap|计算通信重叠]] 这个维度上算同一个账：从 A100 到 B200，张量核算力涨 7.2×、HBM 带宽 5.1×，而 NVLink 只涨 3×、PCIe/IB 只涨 2×，于是重叠从优化项变成必选项，八个原语加统一模板能把非重叠通信压到数据并行 1% 以下、序列并行 9%、专家并行 15%。[[HipKittens-MLSys26]] 则说明「算出来」不等于「迁移得动」：抽象可迁移但第三层的具体调度必须重写，因为 AMD 静态划分寄存器（producer wave 占着寄存器却不产出，wave specialization 在 MI355X 上只有峰值 BF16 GEMM 的 80%）、没有 TMA 式搬运单元、矩阵指令布局不具组合性；重写后 GEMM 比 Triton 快 1.3–3.0×、GQA 反向快 1.8–2.5×。

编译器的位置在本节被重新划定。[[Flashlight-MLSys26]] 指出现代编译器对 GEMM 走特例路径（直接绕开 loop-level IR 去调 Triton 模板或 cuBLAS），反而形成**融合边界**；它的解法是把注意力变体降级成通用的循环变换问题——按 p 维/归约维描述计算骨架、允许把 producer 的 p 维降级为 r 维、并把 online softmax 看成 `exp` 同态的代数改写，Evoformer 的门控自注意力上快 5× 以上、端到端 6%–9%。[[Event-Tensor-MLSys26]] 攻的是 [[Kernel-Scheduling|kernel 边界]] 本身：把 event 提升成 IR 里的符号张量，用符号形状覆盖动态形状、用索引表达式表达数据相关依赖，于是能离线编译一个形状通用的持久 megakernel（Qwen3-32B 预热 35 s，而 vLLM 需 123 s、SGLang 需 583 s），计算通信融合最高 1.40×；但它自己承认多卡是弱点（4 路 TP 时只有 0.99×–1.06×）。[[DynaFlow-MLSys26]] 把同一问题放到框架层：在 SGLang 里手写 dual-batch overlap 花了两个多月、约 1.3K 行且只针对一个模型，而把算子执行从模型实现里解耦后，六种策略平均只需 11 行切分规则加 31 行调度逻辑；它最有说服力的证据是反证——同一套切批策略缺少运行时判断时，吞吐从 1.19× 直接掉到 0.35×。

「判据能不能只用手上已有的信息」是本节另一条干净的分野。[[BLASST-MLSys26]] 说能：FlashAttention 的分块 online softmax 本来就在维护运行最大值，某块局部最大值低于阈值就必然可忽略，判据只加一次比较，0% 稀疏率下相对基线 0.99–1.03×（零惩罚），70% 稀疏率下 prefill 与 decode 都到约 1.40×，H200 上 prefill 最高 1.62×。这与 MInference、XAttention 需要额外预计算形成直接对照。[[ApproxMLIR-MLSys26]] 把同一个思路推到编译层：近似的「管理」与「实现」必须分开，`approx` 方言只暴露四个操作（knob、decision_tree、transform、try），让自动调优器不必理解 `scf.for` 或 `stablehlo.dot`，显式 op 也不会被中间 pass 静默丢弃；LLM + RAG(kb) 上取得 2.64–3.04×，同时诚实地报出调优集与评测集之间 18.6% 与 19.5% 的泛化差距。

LLM 进生产这条线上，四篇分别卡在不同的窄口。[[FlashInfer-Bench-MLSys26]] 说正确性瓶颈是编译而非算法——32 次正确性错误里 30 次是编译失败，且 GEMM、GQA、GQA Paged Decode 上超过一半 workload 达不到 SOTA 的一半性能，GEMM（CUDA）表现好只是因为智能体学会了调库；它的闭环证据是上线开销每次 1–2 us、端到端小于 0.8%。[[TritorX-MLSys26]] 干脆换掉目标函数：为 MTIA 生成 481 个通过的 ATen 算子（占 OpInfo 的 84.7%、通过测试超 20000），但单次运行只有 55.3%，Shape Manipulation 类 96.0% 而 Deep Learning 类明显更低，且性能被明确排除在范围外。[[LLM-AutoTuner-Synthesis-MLSys26]] 把 LLM 限制在「只生成优化算法」这一个边界内，最优两个生成算法在 24 个搜索空间上平均比人设计算法高 72.4%（归一化分数，不是运行时加速），附带搜索空间信息注入带来 14.6% 提升，而「为某应用定向生成」在 8 个算法里有 3 个反而更差。[[MultiAgent-PyTorch-Tuning-MLSys26]] 的结论最反直觉：重利用加错误修复最优，去掉错误修复从 2.88× 掉到 1.98×，而换成便宜模型做修复能把单次成本从 USD 0.15 压到 USD 0.04、但五次内修好率从 79.3% 降到 71.1%。四篇收敛到同一判断：收益不来自「LLM 会写代码」，而来自把它关进一个可验证的窄环。

最后，[[CatWild-MLSys26]] 提供了与上述全部工作不同的成本模型：困难不在搜索算法而在闭环治理。它覆盖约 70% 的每日 TPU 训练 chip-time，graph 级 flag 调优平均 5%–15%、op 级 tile 选择 10%–25%，80% 的总 chip 节省来自前者而约 20% 来自后者，持续 profiling 对训练 step 的开销小于 0.1%，节省成本比 8:1 到 30:1。它同时给出两条只有生产规模才看得见的证据：四个 fused op 的 tile 变更叠加能造成 20% 精度损失（远大于各自影响之和），以及 90 天样本里 20%–60% 的每日命中都指向被 validator 更新过指纹的配置——说明「一次性调优」在这种环境里根本不成立。

- [[ApproxMLIR-MLSys26]] — 用 approx 方言分离近似的管理与实现，复合系统加速 2.64–3.04×。
- [[BLASST-MLSys26]] — 用 online softmax 已有的运行最大值跳块，70% 稀疏率下约 1.40×。
- [[CatWild-MLSys26]] — 在 Google 机群闭环搜索编译配置，覆盖约 70% 的每日训练 chip-time。
- [[DynaFlow-MLSys26]] — 把算子执行从模型实现里解耦，缺运行时判断时吞吐会跌到 0.35×。
- [[Event-Tensor-MLSys26]] — 把 event 提升为 IR 中的符号张量，支持动态形状的 megakernel。
- [[FlashAttention-4-MLSys26]] — 针对 Blackwell 的单元失衡重分配工作，最高 1.3× 于 cuDNN 9.13。
- [[FlashInfer-Bench-MLSys26]] — 用统一 Trace 模式闭环生成与上线，端到端开销低于 0.8%。
- [[Flashlight-MLSys26]] — 在 PyTorch 编译里把注意力变体转成循环变换，Evoformer 快 5× 以上。
- [[HipKittens-MLSys26]] — 把 tile 抽象迁到 CDNA 但重写第三层调度，GEMM 比 Triton 快 1.3–3.0×。
- [[LLM-AutoTuner-Synthesis-MLSys26]] — 让 LLM 只生成调优算法，聚合分数比人设计算法高 72.4%。
- [[MultiAgent-PyTorch-Tuning-MLSys26]] — 拆解多智能体搜索动力学，重利用加错误修复最优，几何平均 2.88×。
- [[ParallelKittens-MLSys26]] — 用八个原语写重叠内核，非重叠通信降到 1%–15%。
- [[TritorX-MLSys26]] — 把目标换成算子覆盖率，为 MTIA 生成 481 个通过的 ATen 算子。
- [[Wave-MLSys26]] — 用符号化地址去掉寻址算术，attention 比 Triton 快 37.8%（调和平均）。
### 6. 数值格式、量化与压缩（6 篇）

这一节的六篇可以按「在哪一层动手」排成三级：格式与数据流（FP8-Flow-MoE、ScaleSearch）、量化算法与训练动力学（CAGE、MixLLM）、把表示整个换掉（IntAttention 的全整数流水线、Shannonic 的无损压缩）。共同的背景前提是低比特的理论收益已经被硬件兑现——int8 Tensor Core 624 TOPS 对 FP32/INT32 SIMT 的 19.5 TFLOPS、Blackwell 上 NVFP4 相对 FP8 的 2×——所以文章都在处理同一类问题：收益被边界开销吃掉了。参见 [[Quantization]]。

系统层的两篇论证方式几乎一致：收益来自重构数据流，而不是把某个 kernel 换成低精度版本。FP8-Flow-MoE 记录了一个很硬的对照——逐 kernel 替换成 FP8 的 naive 做法只拿到约 3% 吞吐、显存收益接近零甚至为负；重构后显式 cast 从 12 次降到 2 次，EP32 下相对 NVIDIA Transformer Engine 风格的 blockwise 配方多 21% 吞吐，且 EP=32 时 BF16 与 blockwise 双双 OOM 而它跑完。它给出的定量依据是「一对 Q/DQ 就把 FP8 通信本来 0.6× 的收益削到 0.4×，而一次 MoE 前反向约有 3 对」。ScaleSearch 是同一条逻辑的微观版：NVFP4 是唯一把缩放因子存成 E4M3 浮点的微缩放格式，工程实践却只用 `absmax/6` 定标，把一段已经付过钱的尾数精度白扔掉；按 E4M3 位模式做整数偏移搜索后，块内 MSE 从 0.0990 压到 0.0066，NVFP4 的误差降 27%，而纯幂次缩放的 MXFP4 只能降 8%。

但 ScaleSearch 自己的消融给出了本节的第一个反转：完整配置 PPL 5.4977，去掉混合精度 KV cache 退化到 5.5768（单项贡献最大），去掉 ScaleSearch 只到 5.5024（单项贡献最小）。格式层微调的价值，小于「把 attention-sink 那几块留在全精度」这种表示结构上的取舍。MixLLM 则从另一个方向限制了低比特的想象空间：它实测 SOTA W4A16 kernel 在 batch 512、hidden 4096 时只有 fp16 kernel 的 83%，并算出把激活从 8-bit 压到 4-bit 只把计算强度抬高 5.88%，而权值从 8 到 4 能抬 80%——所以低比特的收益在权值与激活两个维度上极不对称，最终配置是 W4.4A8（10% 通道 8-bit）而不是均匀 4-bit。

训练侧与系统侧构成一对方法论对照。CAGE 把 STE 从启发式改写成多目标 Pareto 条件，只往优化器更新之后加一项 `λ_t·e_t`，就做到 W3A3 优于 QuEST 的 W4A4、4-bit 有效参数效率相对此前 SOTA 提升超过 10%、2-bit 超过 20%；但它对「计算代价相近」只有结构性论据（每次更新一次逐元素运算），全文没有训练吞吐或墙钟数字。FP8-Flow-MoE 反过来：21% 吞吐、16.5 GB 显存对 blockwise、200B token 的 loss 曲线与 BF16 不可区分，但精度只证到 8-bit 浮点与原 BF16 一致。低比特训练的「算法层数字」与「系统层数字」至今没有落在同一张表上，这是本簇最明显的空白。

IntAttention 与 Shannonic 是两条更边缘也更彻底的路线，而且都以「反直觉的瓶颈转移」立论。IntAttention 指出 GEMM 一旦换成 INT8，softmax 的反量化—归一化—再量化段就从 FP32 下的 13%–19% 涨到 57%–65%，成为注意力的主导开销；IndexSoftmax 用反向符号的行内 max 减法加固定裁剪、再用 UINT8 LUT 替代浮点 exp，把这段压到 14%–22%，RK3588S2 上相对 FP16 提速 2.1×–3.7×、能耗只需原来的 39.18%，并且在同样 32 字节预算下 UINT8 的 32 项表比 EXAQ 的 INT3 高 4 倍分辨率。Shannonic 干脆不降 bit：分区 tANS 只用 530 B 状态、CSR 0.693 距熵极限 0.689 只差 0.6%，状态比标准 tANS 少 12.6×，在联邦学习里把每轮 11 MB 上传压到 3.3–4.8 MB。它最锋利的一条是对「更低 bit」的直接否证——INT8 加 Shannonic 得到 4.38 bit/weight，在体积和精度上都赢过 4.50 bit/weight 的 INT4 分组量化，即无损压掉有损量化留下的残余冗余，性价比高于继续往下压位宽。

- [[CAGE-MLSys26]] — 把 STE 改写成 Pareto 多目标条件，W3A3 反超 W4A4 的 QuEST
- [[FP8-Flow-MoE-MLSys26]] — 缩放感知转置把显式 cast 从 12 降到 2，EP32 吞吐 +21%
- [[IntAttention-MLSys26]] — 整数 LUT softmax 消掉反量化往返，边缘设备提速至 3.7×
- [[MixLLM-MLSys26]] — 按输出通道全局分配位宽，W4.4A8 把 PPL 增量压到 0.2 内
- [[ScaleSearch-MLSys26]] — 在 E4M3 位模式上搜缩放因子，NVFP4 块内 MSE 降 27%
- [[Shannonic-MLSys26]] — 分区 tANS 用 530 B 状态逼近熵极限，无损压过 INT4

### 7. MoE 与稀疏化（5 篇）

五篇把 MoE 的问题切在不同层次：显存与内核（MoEBlaze）、通信与模型连接（FarSkip-Collective）、部署期的副本与负载（CRAFT）、把开销本身做成可分解模型（MoE-Serving-Tax），以及 MoE 之外的另一条稀疏路线（Attribution-Sparse-Activation）。参见 [[MoE]] 与 [[Model-Parallelism]]。

MoEBlaze 的洞察最干净：路由只需要索引，不需要数据副本。它用四个 `O(L×K)` 级的索引结构取代 `O(L×K×d)` 的路由缓冲，专家 MLP 直接在未置换的原始激活上按需 gather，再配 epilogue 融合的 SwiGLU 与激活重算，单张 H100 上 conf4 的峰值激活 6,100 MB 对 MegaBlocks 的 22,000 MB，SwiGLU 场景加速 2×–6.2×。口径需要收紧：摘要的「4× 加速、50% 显存」与结论的「6.2×」是跨配置上界，不是任一单配置同时达到，且基线只有 MegaBlocks、只测单层前反向。

通信与负载这一侧出现了本节最实质的分歧。FarSkip-Collective 选了最激进的一层——改模型连接：让下一个子块用「已经存在但不完整」的激活先算起来，把 Dispatch 与 Combine 挪到不再被依赖的位置，于是 all-to-all 重叠率 88.4%（前向 87.6%、反向 89.0%）、单节点 EP8 端到端 11%，vLLM 推理侧 all-reduce 重叠率 97.6%、SGLang 上 671B 的 prefill 最高 1.34×。代价是它必须先破坏再修复：Qwen-3-30B 全层转换而不训练时 MMLU 掉到随机基线、HumanEval+ 归零，靠 KL 自蒸馏才把 11 个下游评测的平均损失压到 2.5% 以内、转换成本比从头训练低约 100–1000 倍。这是全节唯一需要额外训练预算（不超过 10B token）的方案，也是唯一改数学的；MoEBlaze 与 CRAFT 都是「不动模型」。

CRAFT 与 MoE-Serving-Tax 表面上都在处理负载不均衡，结论却互相抵消。CRAFT 认为统一复制（EPLB 每层每 GPU 一个副本）必然对平坦层过配、对倾斜层欠配，改成按层定价后 goodput 高 1.15×（最高 1.2×）而副本数少 7.25×，并给出「过度复制吃吞吐」的硬证据——EPLB 在 Kimi-K2 上把 KV cache 压掉 75% 后吞吐反而低于不复制。MoE-Serving-Tax 则测出 decode 阶段的偏斜是有利的：单次迭代激活的专家数变少、权重载入随之下降，单请求时 Mixtral 的税只有 1.05×，中等 batch 才见顶到 2.08×。两者并不真冲突，因为测的不是同一阶段：CRAFT 的主指标是 prefill 主导的 goodput 与 TTFT（相对仅放置降 29%），而它自己报告各配置的解码 ITL 稳定。但这恰恰说明「均衡」不是全局目标，而是分阶段的局部目标——把 EPLB 式的均衡套到 decode 上，理论上会推高权重放大。

MoE-Serving-Tax 的方法论价值超出本节：它拒绝对绝对延迟下判断，改用 DenseFA（每层换成按 top-K 放大的稠密 FFN，代表稀疏开销归零的上界）与 DensePA（同总参数量，代表下界）两个参照物定义税，于是「DeepSeek-V3 decode 峰值接近 3×（batch 128）」「prefill 最低 1.28×」这类数字才可比，也解释了 DeepInfra 上同激活参数量的 MoE 每 token 价格是稠密模型 2.5–10 倍的落差来源。Attribution-Sparse-Activation 提醒稀疏不只有 MoE 一条路，但同时给出两条反直觉约束：Llama-3、Phi-2、Gemma 换成 GeLU/SiLU 之后几乎没有零输出神经元，OPT 时代那种无损稀疏直接失效；而端到端加速要到激活比 60% 才出现，更低的稀疏度下 CSR/COO 的索引维护会吃掉收益，激活比从 100% 降到 80%–90% 时部分模型精度反而略升（Cor-GxO 保留归因符号不取绝对值，等于裁掉负分噪声）。

- [[Attribution-Sparse-Activation-MLSys26]] — 给归因分数加层间误差修正，达 70% 稀疏且掉点小于 5%
- [[CRAFT-MLSys26]] — 按层估计复制收益，goodput 高 1.15× 且副本少 7.25×
- [[FarSkip-Collective-MLSys26]] — 改残差连接加自蒸馏换异步重叠，all-to-all 重叠率 88.4%
- [[MoE-Serving-Tax-MLSys26]] — 把 MoE 的税拆成 padding、straggler 与权重放大，指出 prefill 与 decode 来源相反
- [[MoEBlaze-MLSys26]] — 用索引取代路由缓冲，SwiGLU 训练显存降约 4×、加速至 6.2×

### 8. 智能体、检索与记忆（13 篇）

十三篇可以按「延迟落在谁身上」分成四簇：智能体运行时的编排与交接（FlashAgents、AgenticCache、Matrix、OpenHands）、记忆与检索的存储基底（Hippocampus、Ontology-Guided-Agent-Memory、LEANN、Terminus、TELERAG）、把 LLM 放进搜索回路的自我改进系统（AccelOpt、PROMPTS、VeriMoA），以及把延迟本身变成度量对象的基准（OSWorld-Human）。参见 [[AI-Agent-Systems]]。

OSWorld-Human 提供了一把标尺，也顺手排了优先级：在 Agent S2 上，规划与反思占单任务延迟的 75%–94%，检索只占 0.7%–8.9%（只在任务开头发生一次），grounding 因为输出固定 12 个 token 而便宜到可忽略；而领先 agent 仍比人工最优多花 1.4–2.7× 步数，按有效步数折算，OSWorld 上 41.4% 的成功率掉到 28.2%（单动作 WES+）。这意味着「减少 LLM 调用次数」的天花板高于「加速每次调用」。AgenticCache 正打在主项上：plan locality 让 2-gram 转移缓存替代大部分规划调用（执行完「go grasp target」后下一步有 59.7% 是「put into container」），后台 LLM 异步校验并在必要时中途替换在途计划，12 个配置平均成功率 +22%、模拟延迟 −65%、token −50%，TDW-COOK 上延迟从 12.86 小时降到 1.75 小时。FlashAgents 打的是另一个主项——交接空档：下游 prefill 与上游 decode 按 token 流重叠，240 个微基准配置全部胜出（1.05×–3.52×），MapReduce 单并发降 40.3%。它的边界同样写得很清楚：fan-in 拓扑下只有位置稳定的片段能增量 prefill，且 chunk 取 128 时增量 prefill 的总计算可达单次 prefill 的 3×（chunk 512 才回落到约 1.2×）。

检索侧出现一个真正的路线对立。Hippocampus 主张去掉 embedding：token-ID 流加二进制签名共索引进 Dynamic Wavelet Matrix，检索退化成 rank/select 位运算，LoCoMo 上平均 1.08 秒对 MemGPT 的 33.6 秒，每查询读 1.3K token 对 16.9K，建库 6.70 分钟且零 LLM token（比最快的基线 A-Mem 快 5.3×）。Ontology-Guided-Agent-Memory 走完全相反的方向——在稠密检索之上长一张本体图：每句话同时写入图与向量两侧，Tag2Graph-Learner 用标注器加关系分类器抽三元组、只让受限 LLM 做校验与规范化，把隐式召回从稠密检索的 0.580 拉到 0.706（nDCG 0.410 到 0.514），归一化成本只有 1.31×、P95 185 ms 仍在守卫内。两者被同一个失败模式驱动：稠密 Recall@10 从第 1–20 轮的 0.61 掉到第 60 轮以后的 0.28，个性化查询上图与稠密的 top-10 平均只重叠 3.2 条。分歧在取舍——Hippocampus 用弱语义（只有滑动窗口共现）换极低延迟，Ontology 用学习成本换召回，而两者的对手不是彼此：Hippocampus 比的是 MemGPT/MemoryOS 这类全 LLM 记忆管线，Ontology 比的是 HippoRAG/MemoRAG 这类图增强 RAG。参见 [[Agent-Memory]] 与 [[RAG]]。

LEANN 与 Terminus 共享一个前提，而这个前提恰好是 TELERAG 的反面。LEANN 指出 RAG 的端到端时延由生成主导（RTX 4090 上超过 20 秒，检索是毫秒级），于是敢把时间预算花在存储上：查询时按需重算嵌入、两级检索交错使用近似距离决定「谁不必重算」、按度数分层剪枝保枢纽，索引从 173 GB 嵌入加 15 GB 图压到约 4 GB，端到端只多不到 20% 时延而 EM 相对 BM25 最高 +11.8%、与 HNSW 在同等召回下持平。Terminus 同理：图检索找到高排名结果后继续读盘是浪费（取第 19 名所需 I/O 约是取第 0 名的 2 倍），改用排名加权的效用判定终止，同精度下吞吐最高 1.4×，对比「把 k 降到 10 的 Starling」最高 3.2×。但 TELERAG 的测量是 CPU 检索占 41.1%（batch 1）到 60.5%（batch 4）的总延迟，所以它必须把 CPU 到 GPU 的簇预取藏进查询改写那段窗口，batch 8 时吞吐才到 1.98×。分野就在 batch 与生成长度：单查询长生成时检索可以牺牲，批量服务时检索回到关键路径。参见 [[ANNS]]。

自我改进这一簇的自陈比摘要诚实得多。AccelOpt 在 Trainium 上把 NKIBench 的平均峰值吞吐占比从 49% 提到 61%（Trainium 2 上 45% 到 59%），比 Claude Sonnet 4 的重复采样便宜 26×，Mamba 从 28.4% 的同一 baseline 做到 54.6%、反超最好的人工版本。但它自己说 memory 的价值主要在成本效率——同样效果只要 13 轮而非 16 轮；而把候选多样性压掉（B=1、N=72）后，带记忆反而低于不带记忆。PROMPTS 更彻底：top-1 与生产配置一致 87.5%，平均每次省下 50.25 次实验，但它的平均性能提升与黑盒搜索相同（115.61%），省的是搜索而不是上限。VeriMoA 的消融指向同一件事：Q-Cache 单项带来 +11.93 点，而 Two-stage 单独只有 +2.60 点，Q-Cache 是后者生效的前提。三篇的共识是，知识库或经验库先解决「别在噪声上继续叠加」，再谈探索。注意 VeriMoA 相对微调模型仍有缺口：Qwen2.5-Coder-32B 的 73.31% 虽比 VeriMaAS 高 16.64 点，7B 档 60.96% 仍低于微调的 VeriRL-DeepSeek-Coder 的 64.57%。

Matrix 与 OpenHands 代表系统形态的两端。Matrix 把控制流序列化进一条消息、让 agent 无状态，于是调度粒度可以从 batch 降到 row：Coral 上 token 吞吐 6.8×、Tau2-bench 上 15.4×、对 Ray Data 批处理基线 2.1×，并给出消息卸载这种实务细节（512 B 阈值下约 12% 对话被卸载，集群峰值网络从约 1 GB/s 降到 760 MB/s）。OpenHands 把 V0 的四个结构性矛盾（沙箱强制、配置膨胀到 140+ 字段与 2.8K 行、monorepo 污染、缺可组合性）改写成四包分层加事件溯源，SWE-Bench Verified 达 72%、GAIA 67.9%，代价是全文没有任何延迟、并发或恢复数据——它证明了架构重构没牺牲能力，没有证明架构重构带来了系统收益。

- [[AccelOpt-MLSys26]] — 用 beam search 加优化记忆自改进内核，Trainium 峰值占比 49% 到 61%
- [[AgenticCache-MLSys26]] — 计划转移缓存加后台异步校验，延迟 −65%、成功率 +22%
- [[FlashAgents-MLSys26]] — 下游 prefill 与上游 decode 按 token 流重叠，交接延迟降至 1.05×–3.52×
- [[Hippocampus-MLSys26]] — token-ID 与二进制签名共索引，检索 1.08 秒对 MemGPT 的 33.6 秒
- [[LEANN-MLSys26]] — 按需重算嵌入加保枢纽剪枝，索引从 188 GB 压到约 4 GB
- [[Matrix-MLSys26]] — 控制流塞进可序列化消息做点对点编排，同硬件吞吐高 2×–15×
- [[OSWorld-Human-MLSys26]] — 标注人工最优轨迹，测得领先 agent 多花 1.4–2.7× 步数
- [[Ontology-Guided-Agent-Memory-MLSys26]] — 本体图加混合检索，隐式召回 Recall@10 升至 0.706
- [[OpenHands-MLSys26]] — 四包分层加事件溯源重构 SDK，SWE-Bench Verified 达 72%
- [[PROMPTS-MLSys26]] — 诊断加检索生成分片提案，专家解命中 87.5% 且省 50 次实验
- [[TELERAG-MLSys26]] — 把簇预取藏进查询改写窗口，batch 8 时吞吐升至 1.98×
- [[Terminus-MLSys26]] — 按排名转移的效用判终止，同精度吞吐最高 1.4×
- [[VeriMoA-MLSys26]] — 质量引导缓存加双跳中间表示，Pass@1 比 VeriMaAS 高 16.64 点

### 9. 隐私、联邦与安全（15 篇）

十五篇分成五簇：把密码学协议的成本重新分配（DISAGG、DP-ZeRO、ZK-APEX、G-HEMP）、联邦训练里的效率与归因（FLoRIST、PLayer-FL、ProToken）、闭源硬件栈的可审计性（GPU-CC-Security、Hawkeye）、端侧隐私卸载（Privatar），以及安全评测与运维（ADR、BOA、CSLE、PARROT、SONAR）。

前几篇的共同手法是把开销从「对称摊在每一方」改成「集中到承受得起的一方」。DISAGG 把求和本身挪到客户端组成的 Aggregator 委员会，用 Lagrange 编码的秘密分享让委员会直接在分片上做加法，于是既不需要两两密钥交换、也不需要同态加密，M=N=100k 时比 OPA 快 4.56×。但置换的代价很具体：M=N=10^6、A=1607、ρ=1331 时每个 Aggregator 每轮要下 12 GB 以上，同设定的 OPA 约 32.2 MB，用遗传算法才压到约 269 MB——它是用巨量下行换掉上行与服务器重建，成立条件是不对称带宽假设。DP-ZeRO 的重新分配更漂亮：DP 只改反向传播、ZeRO 只改模型状态的分布，两者作用在正交维度，于是把 ghost clipping 与 layer-wise 裁剪嵌进 ZeRO 分片后，DP-ZeRO3 能做到标准 ZeRO 的 95–97%（ZeRO1 只有 83%）——通信占比越高，DP 那份开销越被稀释，这与「开销应该均匀摊薄」的直觉相反。它还给出一个反直觉的操作细节：必须永久关掉 loss scaling，因为 per-sample 裁剪因子已经是按 sensitivity 归一化的缩放，再缩一次会把梯度缩没；理由被一句话说透——下溢只掉精度，上溢是 NaN。参见 [[Model-Parallelism]]。

ZK-APEX 与 G-HEMP 分别代表「缩小证明范围」和「重新摆放数据」。ZK-APEX 放弃证明「模型忘了」，改成证明「提交的 θ_u 恰好等于约定算子作用于提交的 θ_p 的输出」——电路只验证稀疏线性 KKT 证书，没有任何非线性激活或查找表，于是 ViT-B/16 上保住约 99% 的个性化精度（纯掩码会掉 3.4 个点），证明约 2 小时、峰值内存低于 0.7 GB、证明 400 MB，比基于重训练的验证快 10^7 倍以上。G-HEMP 的起点是一条 HE 语义约束：key switching 需要整条密文的所有分量参与，所以多卡切分的最小粒度必须是一条完整密文——limb 级切分实测只到单卡的 0.3×，而块对角打包加图划分（GP-X）在 4 卡上拿到 3.63×–3.88×、每卡显存约减半，旋转数从 feature-wise packing 的 4064 降到 189。参见 [[Confidential-Computing]] 与 [[Formal-Verification]]。

联邦训练这一簇的分歧在「省什么」。FLoRIST 只在 r×r 的中间空间做 SVD、从不构造 ΔW，再用能量阈值 τ 把结果截到真实内在秩：服务端算力比 FlexLoRA 少约 350×（6.18B 对 2200B FLOPs），通信相对 FLoRA 省 39×，TinyLlama 上 MMLU 43.63% 对 FLoRA 41.99%。它的反直觉处是 τ 从 1.0 下调会先涨精度再跌（峰值在 τ=0.99），作者归因于低秩噪声起 dropout 式正则——截断不只是省通信。但它没有全面赢：同构 Wizard-Alpaca 下 FFA-LoRA 反而更高（32.59%、37.26%），代价是在 Dolly 上崩到 0.70%。PLayer-FL 把选层从架构知识换成可计算度量，用剪枝的 `|g·w|` 敏感度在第 1 个 epoch 后一次性定界，跨七个数据集 Friedman 平均秩最高、激励参与率检验 p=0.043；它顺手记录了一个不利于本簇叙事的事实：在高度 non-IID 的跨孤岛设定下，纯本地训练本身就打过多款 FL 算法。ProToken 则往另一个方向——用聚合的线性把前向拆成客户端分量、再用梯度做相关性过滤，16 个配置平均归因准确率 98.62%，6 到 55 个客户端仍有 92% 以上，而且它明确限定自己是模型级而非样本级归因。

GPU-CC-Security 与 Hawkeye 是方法论上最互补的一对。GPU-CC 按时间轴把闭源栈切成 Blueprint / Bootstrap / Bridge 三段逐段拦截与测量：BAR0 的 16 MB 空间在 GPU-CC 下 99.78% 返回 0、只有 0.02%（1,042 个字段）返回非零，被解出 1,588 种 RMAPI 命令编码、129 项 physical address table 与 32 把派生密钥；最终结论是「payload 保住了、元数据没保住」——RPC 的地址表全明文且首项存自身物理地址，可被唯一定位，UVM 的 SEC2 channel 其 GPFIFO 与 GPPUT 既未签名也未加密。Hawkeye 反过来不求约束服务方，而是把 mma 的数值语义逆向成可在 CPU 精确重放的函数：10 万组 16×16 矩阵乘在 Ampere/Hopper/Lovelace 与 FP16/BF16/FP8 上 100% 比特一致，并测出 Ampere 是「累加器加前 8 个乘积」的两级金字塔、Hopper 是单级、内部尾数 24 位对 25 位，代价是 4096×4096 一次要 40.6–52.5 秒。两篇的结论方向一致——黑盒不等于不可审计——但一个证明系统里存在可测的缺口，一个证明系统的行为可以被外部完整刻画。参见 [[VM-Isolation-and-Introspection]]。

最后五篇几乎都在说同一件事：现有的安全数字不可信，因为测量方式错了。BOA 把越狱形式化成概率预算内的可达性判定，改用采样解码评测后 greedy 口径被系统性证伪：AdvPrefix 在 Llama 3.1 上从 25% 涨到 39.06%，TAP 在 Qwen 3 上从 13.28% 到 46.88%，128 个 prompt 里有 30 个在默认解码下抵抗而改任一参数即可越狱。PARROT 用双盲对照加八态分类拆开同一个 high follow rate：GPT-5 只有 4% 而 Qwen2.5-1.5B 达 94%（准确率从 44% 掉到 4%），GPT-4o-mini 的 12% 是 stubborn error 而不是稳健，跨模型看全球事实类从 57% 掉到 2%、虚假断言采纳率 98%。ADR 把 SOC 流程搬进 MCP 智能体：两级检测在 ADR-Bench 上 F1 0.800、AgentDojo 0.962，10 个月 7,200 台主机、每天 10,000+ session 的生产环境里 shift-left 预防层精确率 97.2%（212 个唯一凭据命中 206）。SONAR 与 CSLE 的成熟度差得很远：SONAR 用统一运行时测出结构化协作在域偏移数据上 AUC 高 14%（68.1 对 59.8）、36 节点 4 个恶意节点时稀疏 ring 维持约 60% 而稠密图接近 0，并命名了「协作者坍缩」；CSLE 搭了 15 个数字孪生与 34 个 RL 算法，但作者明确写没有在生产环境验证过学到的策略。Privatar 单独提醒了硬件敏感性：Quest Pro 上并发用户 2.37×、重建 loss 只涨 5.7%–6.5%，换到本地算力 4.1× 的 Quest 3 就只剩 1.34×，瓶颈从算力变成通信。参见 [[MCP]]。

- [[ADR-MLSys26]] — 遥测记录意图到工具的因果链，生产凭据外泄检测精确率 97.2%
- [[BOA-MLSys26]] — 把越狱形式化为概率预算可达性，证伪 greedy 口径低估漏洞
- [[CSLE-MLSys26]] — 用虚拟化孪生辨识系统模型再在仿真学策略，止步于孪生验证
- [[DISAGG-MLSys26]] — 让客户端委员会秘密分享分片求和，M=N=100k 时比 OPA 快 4.56×
- [[DP-ZeRO-MLSys26]] — 把 DP 机制嵌进 ZeRO 分片，效率达标准 ZeRO 的 95–97%
- [[FLoRIST-MLSys26]] — 在 r×r 中间空间做 SVD 并阈值选秩，服务端算力省约 350×
- [[G-HEMP-MLSys26]] — 块对角打包加图并行，4 卡加速 3.88× 且显存减半
- [[GPU-CC-Security-MLSys26]] — 逆向 GPU 机密计算蓝图，指出 payload 保住而元数据未保
- [[Hawkeye-MLSys26]] — 逆向 mma 数值语义在 CPU 重放，10 万组矩阵乘 100% 比特一致
- [[PARROT-MLSys26]] — 双盲权威压力加八态分类，拆出同一 follow rate 背后的不同病因
- [[PLayer-FL-MLSys26]] — 用剪枝敏感度单轮定界选层，跨数据集 Friedman 平均秩最高
- [[Privatar-MLSys26]] — 只卸载 DCT 低频并加分布感知噪声，并发用户提升 2.37×
- [[ProToken-MLSys26]] — 用梯度加权把前向拆成客户端分量，归因准确率 98.62%
- [[SONAR-MLSys26]] — 统一拓扑与遥测的去中心化学习框架，揭示稀疏拓扑的鲁棒性优势
- [[ZK-APEX-MLSys26]] — 只证明线性 KKT 证书，保住约 99% 个性化精度且证明约 2 小时
### 10. 可靠性、生产运维与基准（13 篇）

这一节的共同问题不是「系统会不会坏」，而是「用什么量才能看见坏」。[[ML-Productivity-Goodput-MLSys26]] 与 [[DriftBench-MLSys26]] 从机群与输出两侧给出同一个诊断：主流指标在结构上掩盖损失。前者指出容量、占用率、占空比三者都可以很高而任务没有前进，于是把效率拆成调度 × 运行时 × 程序三层、用「已经落进 checkpoint 的进度」定义生产力，调优后各规模任务的调度有效吞吐都超过 95%；后者发现 Llama-3.1-8B 从 H100/FP16/SGLang 迁到 B200/FP8 后 23.85% 的 prompt 发生翻转，而净不安全率只动了 +1.15%，同一场景里 Evidently 类统计监控只报出 2% embedding 偏移与零失败告警。一个换指标、一个换指标口径，动机相同：聚合量把分布差异吃掉了。

度量之后是归因，[[SAKURAONE-MLSys26]]、[[XPROF-MLSys26]] 与 [[ProfInfer-MLSys26]] 补上了机群、单次运行、单算子三个尺度。SAKURAONE 的 800 卡 800GbE 全开放网络集群里，86.4% 的作业在 4 节点以内却只占 4.6% 的 GPU 时间，3.3% 的 17 节点以上作业吃掉 73.3%，17–32 节点作业中位 GPU 利用率 98.4% 而 1–2 节点只有 23.4% 与 17.7%；73.5% 的 GPU 占用时间挂在 CANCELLED 作业上。这正是 MPG 所说「中等任务被优先驱赶」在单租户中尺度集群上的另一个切面。XPROF 把 TPU 主机开销压到 0.3% 以下、GPU 路径实测约 2.3%，靠 GTC 硬件时钟把跨芯片 collective 拼进同一条时间线；[[ProfInfer-MLSys26]] 更进一步，在 llama.cpp 分发函数上挂 [[eBPF]] 探针把语义直接从参数里读出来，decode 只掉 1.7%–4%，对照 `ggml_graph_dump_dot` 的 13% 与 ONNX Runtime profiler 的约 8%。

学习型运维决策分成两派：改模型去适应漂移（[[Acela-MLSys26]]、[[Catur-MLSys26]]），与不改模型只决定信不信（[[Uncertainty-Aware-Fallback-MLSys26]]）。Acela 自愿在 MAE 上比 L1/L2/Huber 差 1.2–2.4×，因为只有分位数损失把过预测率做到 95%，换来升级窗口利用率 1.25×、取消率降 2.4×；Catur 的奖励塑形把 ticket ratio 从 0.48% 压到 0.08%，平均 resource defect 比最强启发式低 34.2%–50.0%，可纠正异常从 222K（Xen）到 383K（Nova-Pack）降到约 17K。这两篇的共同结构是：尾部保护必须是一个独立模块（投机屏蔽、取消率约束），而不是让损失函数自己去学；第三个案例则用串联/并联回退把违规降 2%–16%，其价值不在打赢最强启发式，而在同一份资源预算下换到更低的违规。

干预侧的数个量级差最值得注意。[[Guard-MLSys26]] 用七类在线信号加离线扫描，把 MTTF 从 8.1 h 提到 16.7 h、MFU 从 10% 到 17%、步时方差从 20% 降到 1%，三个分组件消融各自可归因；[[Sparing-Strategies-MLSys26]] 用闭式模型得到的最优配置只多做 1.024× 工作量（块内备用）与 1.034×（功耗再分配），且这些参数被作者两次注明「不反映真实硬件」，真正有信息量的是「块大小减半同时让备用需求降 3.9%、stranded 增 3.9%、模型增益从 1.18× 掉到 1.12×」这三项相互抵消。[[GhostServe-MLSys26]] 走第三条路：保护编码后的冗余分片而非全量 [[KV-Cache]]，8:2 让主机内存开销降 75%、检查点延迟降 73%，1M token 的 prefill 检查点从 2.6 分钟降到 9 秒，边界是 TP=2 时纠删码收益消失。

两处例外值得单列。[[Chakra-MLSys26]] 不提供任何加速比，它的价值是把负载抽象成可交换的执行迹，为 [[ML-Performance-Modeling]] 提供统一输入格式；最有信息量的结论还是定性的：MLP-MP 在最低带宽组合下暴露通信是计算时间的 128 倍，而 Transformer 在 4 NPU 时计算是通信的 25 倍，所以「加 NPU 不一定更快」。[[QBL-MLSys26]] 几乎是本节的反例——它明确没有遗憾界，在平稳的 Mod2、k=1000 时输给 Exp3，只有在 k 到 10^4、Exp3 被 k 本身拖死时才反超，且在索引调优上相对 DBAbandit 与 HMAB 也只有约 10% 的利用率差距。它的贡献是把「每轮 O(k) 在 k 上千时不可用」当成一等问题，而不是把遗憾界再收紧一档。

- [[Acela-MLSys26]] — 用非对称代价的分位数回归与自定义评分，把升级窗口利用率提 1.25×、取消率降 2.4×，代价是 MAE 变差 1.2–2.4×
- [[Catur-MLSys26]] — 奖励塑形 + 四原语动作空间 + 投机屏蔽，resource defect 比最强启发式低 34.2%–50.0%，可纠正异常降到约 1/13
- [[Chakra-MLSys26]] — 用五个关键字段的执行迹 schema 加合成工具，让同一份负载在不同仿真器间搬运，而非报告加速比
- [[DriftBench-MLSys26]] — 23.7 万问答对量化基础设施漂移：math 翻转率 16.74% 对 code 0.09%，净准确率却只动 +1.15%
- [[GhostServe-MLSys26]] — 把 KV cache 重解释为整数位模式做纠删码，检查点开销降 2.7×，1M token 的 prefill 检查点从 2.6 分钟到 9 秒
- [[Guard-MLSys26]] — 以步时为唯一主信号查「灰节点」，MTTF 8.1 h 到 16.7 h、MFU 10% 到 17%、步时方差 20% 到 1%
- [[ML-Productivity-Goodput-MLSys26]] — 把机群效率拆成调度 × 运行时 × 程序，用「已落盘进度」定义生产力，揭示占用率掩盖真实损失
- [[ProfInfer-MLSys26]] — 在 llama.cpp 分发函数上挂 eBPF 探针取语义，decode 只掉 1.7%–4%，对照自带 dot dump 的 13%
- [[QBL-MLSys26]] — 只更新「领导者」权重把组合老虎机压到 O(m log k)，无遗憾界，仅在 k 到 10^4 时反超 Exp3
- [[SAKURAONE-MLSys26]] — 800 卡 800GbE 全开放网络集群的完整规格与九个月遥测：73.5% GPU 时间消耗在取消作业上
- [[Sparing-Strategies-MLSys26]] — 用闭式模型把备件决策变成 MTBF–MTTR 平面上的区域划分，最优配置仅多做 1.024× 工作量
- [[Uncertainty-Aware-Fallback-MLSys26]] — 运行时估不确定性、超阈拒绝并降级到回退，三个案例把 QoS 违规降 2%–16%，天花板是原启发式
- [[XPROF-MLSys26]] — 以编译器元数据为锚点缝合主机与加速器时间线，TPU 开销 0.3% 以下，GPU 路径实测约 2.3%

### 11. 加速器、硬件协同与数据流（4 篇）

这一节有两篇在论证同一件事：瓶颈在执行模型的同步结构，而不在单个内核写得好不好。[[Dataflow-Is-All-You-Need-MLSys26]] 的量化最刺眼——8×H100 上跑到 300 tokens/s 的 Llama3.1-8B 只用到 24 TB/s 总 HBM 带宽的 21%，GPU 从 2 张加到 8 张只换来 1.42×；它把这些归因为内核边界的强制同步与不可重叠的集合通信（[[GPU-Collective-Communication]]），于是把整个 decoder 层折成一个内核、把批同步与调度一并搬到数据流语义里，最终每输出 token 只需 4 次内核调用，在 SN40-16 上达到自身 roofline 的 45%–78%，Llama 3.1 70B 投机解码比 DGX H100 快 1.7×。

[[DirectComputeAccess-MLSys26]] 把同一条论断推到芯片内：二十年里峰值 FLOPS 涨约 60000 倍而 DRAM 带宽只涨约 100 倍，256×256 mesh 上的 GEMM 已经掉到 50% 利用率以下。它的反直觉之处在方向——不是往互连里塞更多算力，而是让互连「借用」tile 里已有的 FPU 做归约，路由器只保留 2 输入归约并靠地址掩码做对数级的目的集合编码；组播 2.9×、归约 2.5× 的 geomean 加速只花掉路由器 +16.5% 面积，摊到 5.6 MGE 的 cluster tile 上不到 1%。这等于反驳了「片上算术归约面积不可接受」这条长期共识。

另两篇把领域先验压进数据流或模型侧。[[Spira-MLSys26]] 从体素的三条结构性质（整数性、有界性、几何连续性）推出「全网络零预处理」与逐偏移混合数据流，端到端平均 1.68×、最高 3.04×，映射阶段最高比 TorchSparse++ 快 9.49×，而混合数据流的最优点被量化成 t=3 时 1.13×／1.11× 对两种纯策略。[[RocketPPA-MLSys26]] 把「工艺节点 + 优化目标」当条件 token 显式喂给模型，delay 的 pass@10% 比 Llama3-MetRex-8B 高 9.4 点，单设计 0.12 s 对 CircuitFusion 与 MetRex 的 300 s；但它同时否掉了自己的零样本叙事：leave-one-regime-out 只降 1.8%，换到 45 nm 数据加少量校准后仍有 2.7%–4.2% 的损失。

真正需要提防的是证据形态的不对等。Dataflow 与 Spira 的数字来自真实芯片、真实网络与三个公开数据集；DirectComputeAccess 的 1.1×–3.8× GEMM 加速是把 5×4 mesh 的实测塞进 `T = α + n·β` 的解析模型后外推到 256×256 得来的，而它自己也量出了软肋——跨多行时第一列路由器收到 3 个输入超过 2 输入限制，32 KiB 传输因此慢 1.9×。RocketPPA 的结论则依赖 20,953 个可综合设计的语料构成。四篇被并列在同一节里，读者得自己判断哪条结论能承受一次拓扑、工艺或数据分布的变更。

- [[Dataflow-Is-All-You-Need-MLSys26]] — 把同步式执行的「结构税」换成数据流语义，decoder 层折成一个内核，70B 投机解码比 DGX H100 快 1.7×
- [[DirectComputeAccess-MLSys26]] — 让互连借用 tile 的 FPU 做归约、用地址掩码编码目的集合，组播 2.9×、归约 2.5×，tile 面积增加不到 1%
- [[RocketPPA-MLSys26]] — 把工艺节点与优化目标当条件 token 做 PPA 预测，delay pass@10% 高 9.4 点，单设计 0.12 s 对 300 s
- [[Spira-MLSys26]] — 依体素的整数性与连续性做到全网络零预处理并逐偏移混合数据流，平均 1.68×、最高 3.04×

### 12. 端侧与边缘推理（5 篇）

五篇的共同点是：真正的约束都不是算力，而是一种不对称的稀缺资源——VRAM 预算（[[PipelinedSharding-MLSys26]]）、flash 字节（[[HyperTinyPW-MLSys26]]、[[ExecuTorch-MLSys26]]）、频率与能耗（[[CORE-MLSys26]]）、下传带宽与可见窗口（[[EarthSight-MLSys26]]）。pipelined sharding 把「给定 VRAM 预算求最优 TTFT/TPS」直接做成命令行参数，按 sub-layer 切图生成三套方案、再用 profile 驱动的成本模型选一套，105 个配置上 105 次都选中真正最优；交互模式 TTFT 平均 2×（最高 6.7×）、TPS 平均 3.7×（最高 30×），并明确把量化判为最后手段。这是本节唯一拒绝用精度换空间的方案。

与它相对，HyperTinyPW 与 CORE 都在低比特（[[Quantization]]）与低频率里找空间。HyperTinyPW 用共享微型生成器替换 1×1 pointwise 权重、把「生成」搬到加载时一次，225.46 kB 匹敌 1422.00 kB 的 `regularcnn1d`（6.31× 压缩），Apnea-ECG 上保留 95.4% macro-F1，PTB-XL 上的差异落在 bootstrap 95% CI 内；CORE 则发现 Android 三个调频器会互相拖低频率——实测 trace 里 GPU 在 250–338 ms 内从 848 MHz 分四步降到 510 MHz、CPU 随后触底 500 MHz，而把 GPU 钉在 848 MHz 就能把 TinyLlama 的 TPOT 从 215.1 ms 降到 126.9 ms 且能耗基本不变。

ExecuTorch 与 HyperTinyPW 从两侧压同一个量：真正烧进设备的是字节，不是参数量。ExecuTorch 的选择性构建把 FP32 Portable 配置从 1322 KiB 压到 253 KiB、int8 CMSIS-NN 从 1248 KiB 压到 203 KiB，运行时本身只占 13–26 KiB；对照 TorchScript 的 PyTorch Mobile Interpreter，反序列化快 5.3×、初始化快 37.4×。它的代价方向相反——产物普遍更大（XNNPACK 不支持 tied embeddings 导致 embedding 表重复），于是「省运行时还是省存储」变成一个要按设备型号决定的问题，这正是 CORE 已经承认的事（同一模型在 Pixel 7 与 Pixel 7 Pro 上必须分别 profile）。

EarthSight 是唯一把端侧推理放进分布式决策的一篇：它不追求单图算得快，而是让地面站做粗规划、卫星做可截断推理。多任务共享主干把内存降 55.7% 而精度掉不到 0.5%，高优先级影像 P90 从 51 分钟降到 21 分钟，单图优先化时间约 1.85×–1.9×。这里的反转是正确性目标被重新定义——不丢影像、只调下传顺序，因此模型误判退化为带宽浪费而非数据丢失；也正因如此，它的头条收益不在那 1.9×，而在尾延迟与「算力该省在哪一张图」的决策权上移。

- [[CORE-MLSys26]] — 联合搜 GPU 再搜 CPU 频率以破解调频器互相拖低的螺旋，同能耗下 TTFT 降 8.5%–17.7%、TPOT 降 27.8%–39.6%
- [[EarthSight-MLSys26]] — 地面规划加星上可截断推理，多任务共享主干省 55.7% 内存，高优先级影像 P90 从 51 分钟到 21 分钟
- [[ExecuTorch-MLSys26]] — 用 torch.export 与 AOT 图级编译保持「实验一致性」，选择性构建把 MCU 代码从 1322 KiB 压到 253 KiB
- [[HyperTinyPW-MLSys26]] — 用共享微型 MLP 在加载时合成 pointwise 权重，225.46 kB 匹敌 1422.00 kB CNN，保留 95.4% macro-F1
- [[PipelinedSharding-MLSys26]] — 把 VRAM 预算做成一等参数，按 sub-layer 切图并三方案择一，TTFT 最高 6.7×、TPS 最高 30×

### 13. 图、空间与生成式媒体（7 篇）

七篇可以按「被调度的是哪种稀缺资源」排开：SSD 与主机内存（[[GriNNder-MLSys26]]、[[OutOfCore-UMAP-MLSys26]]）、帧 deadline（[[StreamDiffusionV2-MLSys26]]、[[db-SP-MLSys26]]）、上行带宽与丢包（[[Reparo-MLSys26]]）、GPU 内的指令与排序冗余（[[SwiftGS-MLSys26]]）、去噪步数（[[CDLM-MLSys26]]）。前两篇的共识是 SSD 该被当作 [[Memory-Tiering]] 的第三层内存而不是慢速 swap：GriNNder 在 IGBM 上相对主机内存卸载的 HongTu 快 9.78×、相对无存储的 Betty 快 30.98×，同时把每个 epoch 在 Papers 上的写流量从 2.35 TB 压到 647.2 GB；OutOfCore-UMAP 把 all-neighbors kNN 拆成可独立求解的簇内子图再缝合，单卡 22.7×、按幂律外推到最大规模为 74×。

这两个收益都建立在一次被显式量化的反转上。GriNNder 证明反向传播不该读快照而该重新 gather，判据是主机带宽与 SSD 带宽之比要大于 `2(α+1)/(α+3)`，α 取 2–8 时约 1.2–1.6，常见 PCIe 配置正好落在这一侧；OutOfCore-UMAP 则放弃「为全量数据做一次全局 search」，理由是 all-neighbors 是吞吐问题而不是延迟敏感的在线查询。两者也都把元数据开销当成一等问题：GriNNder 的分区比 METIS 快 10.51×、内存低 7.10–24.37×，OutOfCore-UMAP 在 8 卡时 CPU 侧多线程操作占了 kNN 构建时间的 13%，这正是它强扩展次线性的主因。

视频生成的两篇在「要不要序列并行」上直接对立。StreamDiffusionV2 认定短 chunk 下负载是访存受限，于是把 T 压到几帧、用 batch 换利用率、沿去噪步与网络层做流水，在 4×H100 上 1.3B 达 42.26 FPS（480p）与 61.57 FPS（512×512）、14B 达 39.24 FPS，TTFF 0.37 s；它实测 DeepSpeed-Ulysses 与 Ring-Attention 的跨设备通信 40–120 ms，比自己的方案高 20–40×。db-SP 反过来承认 SP 必须用，只是把块状 [[Sparse-Attention]] 造成的不均衡量化为 ρs（实测 1.159–1.513），用头级与块级两级贪心把端到端做到 1.25×、注意力 1.26–1.42×。

这个对立不是谁错，而是算术强度的分水岭。StreamDiffusionV2 的「SP 无益」发生在 T 只有几帧、通信与计算同阶的区间；db-SP 的收益发生在 14B、81 帧 1280P、稀疏度 0.414–0.683 的计算受限区间，而它自己给出的反例正是同一逻辑的另一面——BurstEngine 把块切到 256 以求均匀，于是只能用 32 的 tile，而 64 的 tile 快 1.25×，均衡度上去了、kernel 效率掉了。两边都指向同一个判据：先确认自己在 roofline 的哪一侧，再决定是优化均衡还是优化重叠。

剩下三篇各自推翻一个默认假设。CDLM 把「少步数」从推理期截断改成一次性后训练（4×A100 上 8–16 小时），延迟降 3.6–14.5×、细化步数降 3.4–7.9×，并诚实报告对 AR 的精度差距（MBPP 53.0 对 81.7）；它最有价值的负面结果是纯一致性训练会直接崩，必须与教师蒸馏耦合。Reparo 用逐帧独立编码加码本索引，把压缩能力从帧间冗余换成码本先验，最差 10% 帧的画质比 VP9+Tambur 高 11.5–16.4 dB，未渲染帧比例 0.2%–2.0% 对 8.0%–29.2%，代价是编解码从专用 ASIC 搬到了 GPU 上的 Transformer（单次推理 45.5 ms）。SwiftGS 则指出 3DGS 的冗余已下沉到线程映射：16×16 块里 α 计算有 66.67% 的指令是行列重复，先排高斯再建相交表把排序复杂度平均降 28.90%，整体 1.20×（RTX 3090）、最高 1.41×（L40S），而 0.13 dB 的画质损失全部来自共享项的半精度。

- [[CDLM-MLSys26]] — 用一致性蒸馏加块因果掩码让块内多 token 定稿，延迟降 3.6–14.5×、步数降 3.4–7.9×，精度仍落后 AR
- [[GriNNder-MLSys26]] — 把 SSD 当第三层内存并改存快照为反向重 gather，IGBM 上比 HongTu 快 6.97×–9.78×，写流量降 3.6×
- [[OutOfCore-UMAP-MLSys26]] — 用负载均衡 IVF 加 spilling 把全邻图拆成簇内子图再合并，单卡 22.7×、外推最大规模 74×
- [[Reparo-MLSys26]] — 逐帧独立 token 化编码加时空 ViT 补全，最差 10% 帧画质比 VP9+Tambur 高 11.5–16.4 dB
- [[StreamDiffusionV2-MLSys26]] — 以访存受限为前提做 SLO 感知批调度与跨步流水，4×H100 上 14B 达 39.24 FPS、TTFF 0.37 s
- [[SwiftGS-MLSys26]] — 先排高斯再建相交表并共享行列项，平均 1.20×、最高 1.41×，画质损失 0.13 dB 来自半精度
- [[db-SP-MLSys26]] — 把头级与块级不均衡量化为 ρs 再两级贪心均衡，端到端 1.25×、注意力 1.26–1.42×

## 开放争议与未解张力

- **投机解码：加速还是幻觉？** [[TiDAR-MLSys26]]、[[SpecDiff-2-MLSys26]]、[[PRISM-MLSys26]] 在干净配置上报告 4.2–5.9×，而 [[SpecDecode-Bench-MLSys26]] 在生产级 vLLM 上测到验证阶段占执行时间 42%–95%、加速比随 batch 单调下降（Llama3.1-8B 从 batch 1 的 1.73× 降到 batch 128 的 1.21×），并把 oracle 上界（约 2.75×）与最好实测（约 2.1×）之间的差距显式量化。同时 [[DAS-MLSys26]] 与 [[ReSpec-MLSys26]] 在「草稿器该多新鲜」上给出相反的修法：一个用无参数 suffix tree 回避 policy drift，一个用奖励加权蒸馏在线更新，却在同一个失败模式（EAGLE 式校准漂移）上取得一致。结论尚不可合并：**加速比是负载函数，不是系统常数**。

- **均衡是不是目标？** [[CRAFT-MLSys26]] 给出过度复制吃吞吐的硬证据（副本少 7.25× 而 goodput 高 1.15×），[[MoE-Serving-Tax-MLSys26]] 测出 decode 阶段的专家偏斜反而降低权重载入（单请求税仅 1.05×，中等 batch 才到 2.08×），[[db-SP-MLSys26]] 也记录了「均衡了并行度反而慢 1.25×」的 32 tile 反例。目前唯一站得住的表述是分阶段的局部均衡，而不是全局均衡。

- **学习型决策的收益上限在哪？** [[Acela-MLSys26]] 自愿让 MAE 比 L1/L2/Huber 差 1.2–2.4×，只为把过预测率做到 95%；[[Uncertainty-Aware-Fallback-MLSys26]] 承认自己只是「同预算下更低的违规」，没打赢最强启发式；[[PROMPTS-MLSys26]] 的收益是省 50.25 次实验而非更高上限；[[QBL-MLSys26]] 明确没有遗憾界，只在 k 到 10^4 时才反超 Exp3。**本届的共识是「学习负责尾部，启发式负责均值」**，但两者的接口还没有人形式化。

- **无损还是有损？** [[Shannonic-MLSys26]] 证明无损压掉的残余冗余性价比高于继续降位，而 [[Kitty-MLSys26]]、[[Attribution-Sparse-Activation-MLSys26]] 用更激进的损失换容量与算力。分歧的实质是「谁来承担误差」：量化把误差摊给每个 token，稀疏激活把误差摊给被裁掉的神经元，压缩不引入误差但要求下游接受编码开销。

- **证据强度不对等**。[[DirectComputeAccess-MLSys26]] 的 1.1×–3.8× 是把 5×4 mesh 实测塞进解析模型后外推到 256×256 的结果；[[LLM-Deployment-Configurations-MLSys26]] 与 [[Pragmatic-PD-Disaggregation-MLSys26]] 的关键结论来自厂商自研模拟器而非真机；[[Chakra-MLSys26]] 的正文自带 MLBench'23 workshop 版本信息且评测全部是仿真。这些都是有价值的工作，但**把它们与 [[HexiScale-MLSys26]]、[[ML-Productivity-Goodput-MLSys26]] 这类真机/生产测量并列时，权重必须不同**。

- **端侧的约束到底是什么？** [[PipelinedSharding-MLSys26]] 把 VRAM 预算当一等参数并拒绝量化，[[HyperTinyPW-MLSys26]] 与 [[IntAttention-MLSys26]] 则直接拥抱低比特，[[ExecuTorch-MLSys26]] 指出真正烧进设备的是字节而非参数量（运行时 13–26 KiB，而产物因 XNNPACK 不支持 tied embeddings 反而更大）。三者都成立，因为约束分别是 VRAM、flash、运行时体积——**「端侧」不是一个硬件，而是一组不同的稀缺资源**。

## 与 ATC 2026、OSDI 2026 的对照

| 议题 | MLSys 2026 | ATC / OSDI 2026 |
|---|---|---|
| PD 分离 | 条件最优，收益来自切在哪一层（[[Pragmatic-PD-Disaggregation-MLSys26]]、[[LAPS-MLSys26]]） | 同样被下修为条件最优（判据是 KV 生成速率 ÷ 互联带宽，见 [[OSDI-2026]]） |
| 投机解码 | 被搬进 [[LLM-RL-Training\|RL 训练循环]]（[[ReSpec-MLSys26]]、[[DAS-MLSys26]]），同时被生产实测降温 | 主要作为内存带宽让路或端侧加速手段（见 [[OSDI-2026]] 的移动端路线） |
| 调度器复杂度 | 联合寻优（batch × DVFS × 量化档位 × 部署拓扑），并开始用 LLM 智能体替代人工调参 | ATC 偏学习式路由，OSDI 用极简统计量反驳（见 [[ATC-2026]]、[[OSDI-2026]]） |
| 可观测性 | 指标口径重构（goodput、漂移、税），[[ML-Performance-Modeling]] 作为独立概念成形 | 关注采样偏差与信号失真（[[Memory-Observability]]、[[Network-Telemetry]]） |
| 端侧 | VRAM 预算 / flash 字节 / 频率三套约束分别建模（[[On-Device-Inference]]） | 侧重 jank 与带宽让路 |

一句话概括三届的分工：**ATC 看「系统怎么部署」，OSDI 看「假设怎么被生产推翻」，MLSys 看「模型怎么映射到硬件」**。同一批结论在三届之间并不冲突，只是被放在不同的约束集里检验。

## 阅读路径建议

- **做推理服务**：[[LLM-Serving]] → 第 1 节（22 篇）→ [[KV-Cache]] 与第 2 节 → [[Disaggregated-Serving]]
- **做训练与后训练**：[[Model-Parallelism]] → 第 3 节（15 篇）→ [[LLM-RL-Training]] 与第 4 节
- **做内核与编译**：[[ML-Compilers-and-Kernels]] → 第 5 节（14 篇）→ [[Quantization]] 与第 6 节
- **做 MoE 与稀疏**：[[MoE]] → 第 7 节 → [[Sparse-Attention]]
- **做智能体与检索**：[[AI-Agent-Systems]]、[[Agent-Memory]] → 第 8 节 → [[RAG]]、[[ANNS]]
- **做隐私与安全**：[[Federated-Learning]]、[[Confidential-Computing]] → 第 9 节
- **做运维与研究方法论**：[[Cloud-Production-Operations]]、[[ML-Performance-Modeling]] → 第 10 节（这一节的「先质疑量」方法论对其它方向同样适用）
- **做硬件协同与端侧**：[[ML-Hardware-Codesign]]、[[On-Device-Inference]] → 第 11、12 节
- **做生成式媒体**：[[Generative-Media-Systems]]、[[Diffusion-LLM]] → 第 13 节
