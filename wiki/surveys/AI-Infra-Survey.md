---
type: synthesis
title: AI Infra 专题综述
kind: topic-survey
tags: [ai-infra, llm-serving, moe, kv-cache, ml-compilers, agentic-optimization, topic-survey]
updated: 2026-11-30
---

# AI Infra 专题综述：从 46 篇论文看 LLM 系统的真实成本边界

> **覆盖范围**：本综述覆盖精选 AI Infra 专题语料共 **46 篇**论文（其中 43 篇位于 `markdowns/curated/`，另 3 篇已按 Camera-Ready Wins 原则归并至会议目录：`mlsys-2025/` 的 **XGrammar** 与 **FlashInfer**、`nsdi-2026/` 的 [[RLBoost-NSDI26]]；逐篇清单见 §6）。其中 Agentic 内核生成与结构化生成两支已分别与 2026 四大顶会进一步跨会议融合至 [[AI-for-Systems-Survey]] 与 [[Agent-Infra-Survey]]，本页保留完整 46 篇视角以便横向对照。

语料横跨 2024–2026 三个年份、13 个发表渠道：**arXiv 预印本 23 篇**（其中 2026 年 16 篇）、ASPLOS 5 篇、ICLR 5 篇、EuroSys 3 篇、MLSys 2 篇，以及 NSDI/SIGCOMM/ISCA/NeurIPS/CAIS/CSUR/ISSTA/INet4AI 各 1 篇。这批论文的共同背景是：LLM 的成本结构已经从「算力不够」变成「**显存、带宽、编译器与验证**四处同时吃紧」，而每一处吃紧都逼出一个新的抽象。

阅读方法说明：所有数字与结论均取自各篇 `markdowns/` 原文（摘要、设计章节与实验章节），未做跨论文推断填充；跨论文对比只在与原文口径一致时给出，口径不一致处显式标注。

---

## 1. 语料全景与子方向分布

| 子方向 | 篇数 | 占比 | 核心机制与代表工作 |
|---|---:|---:|---|
| KV Cache 生命周期：搬运、压缩与复用 | 9 | 19.6% | [[KV-Cache]]、[[Prefix-Caching]]；**LMCache**、**TraCT**、**CacheGen**、[[CacheBlend]]、**IceCache**、**MoE-nD**、**Cartridges**、**LLMSteer**、**PASTA** |
| 长上下文注意力与生成范式 | 5 | 10.9% | [[Sparse-Attention]]、[[Long-Context-Inference]]；**NSA**、**MSA**、**APE**、**MagicDec**、**Multiverse** |
| MoE 推理：专家驻留、offload 与负载均衡 | 9 | 19.6% | [[MoE]]、[[Disaggregated-Serving]]；**MoE-Infinity**、**MoE-Lightning**、**CoX-MoE**、**FluxMoE**、**OD-MoE**、**CXL-NDP**、**Libra**、**Latency-Optimal-MoELB**、**CrossPool** |
| 服务编排、成本弹性与结构化生成 | 6 | 13.0% | [[LLM-Serving]]；**BlendServe**、**SkyServe**、**SkyWalker**、**XGrammar**、**XGrammar-2**、**TapML** |
| 编译器抽象与内核语言 | 4 | 8.7% | [[ML-Compilers-and-Kernels]]、[[Triton]]；**Relax**、**Axe**、**Tilus**、**FlashInfer** |
| 智能体驱动的内核与系统生成 | 8 | 17.4% | [[LLM-Agentic-Optimization]]；**AVO**、**KernelEvolve**、**Cake**、**AdaExplore**、**SOL-ExecBench**、**Harness-Engineering**、**Compiler-LLM**、**VibeTensor** |
| 训练系统与架构协同 | 4 | 8.7% | [[LLM-RL-Training]]、[[Model-Parallelism]]；**GraphPipe**、**Attention-Residuals**、[[RLBoost-NSDI26]]、**PithTrain** |
| 方法论综述 | 1 | 2.1% | **Generative-LLM-Serving-Survey** |
| **合计** | **46** | **100%** | — |

占比为近似值（四舍五入），篇数严格相加为 46。

三条结构性事实值得先记住：

1. **这不是一批同质论文**。23 篇 arXiv 预印本更偏「新机制先行」，23 篇会议/期刊论文更偏「把机制放进真实约束里检验」。同一年份的两类文献常给出方向相反的结论（例如 MoE 是否该缓存专家，见 §3.3）。
2. **KV Cache 与 MoE 各占 20%，是绝对主轴**；两者加起来 18 篇，几乎全部围绕同一个物理量——**GPU 显存里有多少字节可以留给 KV**。
3. **智能体驱动的优化以 17% 成为第三大簇**，且这批论文的核心贡献几乎都不是「模型会写代码」，而是**把搜索关进一个可验证的窄环**（§3.6）。

---

## 2. 宏观演进与范式转移

### 2.1 优化对象从「token」上移到「状态」

早期 serving 优化（连续批处理、chunked prefill）的计价单位是 token。这 46 篇里，计价单位普遍换成了**状态对象**：

- **LMCache** 把 KV 从「一次请求内部的中间结果」变成可从引擎抽出、跨引擎共享的**一等数据对象**，并提供 pin/lookup/cleanup/compress 的控制 API。它的生产统计给出了这条路的现实基础——超过 **19%** 的用户会把已存储 token 复用 **1.5 次以上**，而企业场景里广泛使用的 context truncation 会让前缀命中率**直接减半**。
- **Cartridges** 把「长上下文」从每次请求的 KV 重算，变成离线训练一次的小 KV（38.6× 更少内存、26.4× 更高吞吐，并把 MTOB 的有效上下文从 128k 推到 484k）。
- **APE** 把多个检索片段编码成可并行预计算、可复用位置的 KV 状态（128K 上 prefill 减少 28×、端到端 4.5×）。
- **MoE-nD** 把 KV 压缩的决策单位从「全局一个配方」变成「**逐层的 (淘汰率, K 位宽, V 位宽) 三元组**」。

代价也随之转移：状态一旦成为对象，就必须回答**谁拥有它、谁校验它、什么条件下它还有效**。这条线索在第 3.1 节会看到四次不同的回答。

### 2.2 显存账本按「可变 / 不可变」重分

**FluxMoE** 把矛盾写成了最清楚的一句话：MoE 权重是**模型决定、静态**的，KV cache 是**需求决定、瞬态**的，但两者共用同一个显存池；DeepSeek-R1 671B 在 FP8 下权重占 671 GB，需要 9–16 张 H100，**占聚合显存的约 52%**。它的解法是把专家权重降级为「流式临时资源」（expert paging），把显存优先让给 KV，在 batch 256、4k 上下文下相对 [[vLLM]] 拿到 **3.0×** 吞吐。

同一个账本在另外三篇里被按不同方式重算：**CrossPool** 把 FFN 权重池与 KV 池物理分开（P99 TBT 最高降 10.4×）；**MoE-Lightning** 用层次 Roofline 模型算清每层该放哪，达到理论上界时**只需 1/3 到 1/2 的 CPU 内存**；**MoE-Infinity** 反过来论证在单用户、batch=1 的个人机上，**小于 5%** 的专家会被反复激活，因此小缓存就够。

### 2.3 瓶颈从 GPU 计算移到被忽略的中间层

四篇论文各自揭掉了一层「以为不是瓶颈」的东西：

| 被忽略的层 | 论文证据 |
|---|---|
| **网络栈的每跳开销** | **TraCT**：即使前缀命中率很高，每次命中仍要过 NIC 队列、主机 DRAM 缓冲与两端传输协议；改用 CXL 共享内存直连后 TTFT 降 9.8×、P99 降 6.2× |
| **小消息的带宽塌陷** | **LMCache**：64KB 传输只有 4 GB/s，1MB 到 30 GB/s，16MB 以上才接近 49 GB/s 的链路上限 |
| **语法掩码的运行时开销** | **XGrammar**：上下文相关 token 只占 Llama-3.1 词表的 **不到 1%**（128k 中 1134 个），把其余部分预检查后掩码生成快 **100×**，端到端 80× |
| **编译与校验的失败率** | **Harness-Engineering** / **SOL-ExecBench**：智能体提交的内核里编译/正确性失败是主因，且 **14.5%** 的提交被判为 reward hacking |

### 2.4 判据从「启发式」换成「前向信号 + 显式预测」

MoE 与长上下文两侧同时发生了这件事：

- **CXL-NDP** 用 **prefill 阶段的专家激活统计**决定 decode 阶段的专家放置与位宽（1–4 bit），因为它实测出「prefill 的路由分布能强预测 decode」。
- **OD-MoE** 用一个量化后的「影子模型」与全精度模型并行跑，提前若干层给出专家激活预测，把准确率做到 **99.94%**。
- **Libra** 用更准的激活预测替代 EPLB 的随机分片，并顺手记录了对手的失效——Lina 的预测准确率在两个模型上分别跌到 **43.7%** 与 **11.8%**。
- **MagicDec** 干脆把 draft 策略的选择写成解析模型，因为「batch 越大投机越无用」这个常识在长序列下不成立。

### 2.5 智能体从「写代码的人」变成「被设计的系统的一部分」

**PithTrain** 是这条转向最明确的标志：它提出 **agent-task efficiency（ATE）** 作为与吞吐并列的新维度——现有生产级 MoE 框架核心代码超过 160K 行，智能体要理解、改动、验证一次的成本被完全排除在评测之外；PithTrain 用约 11K 行、扁平结构、Python 原生的设计把它压下来，在 ATE-Bench 上**少 62% 的 Agent 轮次、少 64% 的活跃 GPU 时间**，同时吞吐与生产框架持平。

这条线在第 3.6 节展开，但结论先放这里：**当智能体成为框架的用户，代码库规模本身就成了系统指标**。

### 2.6 评测口径先于优化

两篇论文把「指标」本身当成研究对象，且都指向同一个病灶：

- **SOL-ExecBench** 认为 kernel 基准奖励「相对 PyTorch 基线的加速」是错的，因为基线可变、且不告诉你离硬件上限还有多远；它改为 235 个问题、124 个真实模型、解析推导的 speed-of-light 上界与 [0,1] 区间的 SOL Score，并证明 SOL Score 与「已回收的优化空间比例」几乎完全相关，而裸加速比只是弱预测。
- **ATE-Bench** 反过来指出吞吐-only 评测会隐藏智能体的使用成本。

---

## 3. 分方向深度技术脉络

### 3.1 KV Cache：四种回答「这份状态还有效吗」

9 篇论文可以排成一条从「搬得动」到「算得对」的阶梯。

**(1) 搬运层：把 KV 变成可寻址的基础设施。**
**LMCache** 的三个工程判断值得单独记住。其一，**按 chunk 而非 page 搬运**——引擎原生 page 太小，吃不满链路带宽；其二，**连接器抽象**——推理引擎（[[vLLM]]、[[SGLang]]）每年会换 KV 的显存布局，把适配层与引擎解耦是活下来的前提；其三，**零拷贝 + 计算/IO 流水**——加载下一层 KV 与计算当前层重叠。生产结论里最反直觉的一条是「远程存储反而降低了 prefill 延迟」，因为远端容量允许更长的缓存保留期。

**TraCT** 把同一件事推到硬件层。它的贡献不是「用 CXL」，而是**在缺乏跨节点原子操作与非全容量一致性的 CXL 上，用软件造出可用的共享内存语义**：两级锁（节点内 DRAM 本地锁 + 共享内存里的固定全局锁数组）、按 cacheline 粒度刷新并用 `clflush` 而非 `clflushopt` 保证发布可见性、用**偏移寻址 + 全局 chunk 分配器 + 每节点堆**绕开跨进程指针不可用的问题。代价是这些机制都是 CXL 硬件缺口的补丁，一旦器件提供原子操作就会作废。

**(2) 压缩层：压得动，还要压得准。**
**CacheGen** 用 KV 的分布特性做张量编码，把缓存体积压 3.5–4.3×，并按可用带宽自适应选择压缩档位，端到端「取 + 处理」延迟降 3.2–3.7×。它的定位很清晰：**降低传输体积，而非降低显存占用**——这两件事在文献里长期被混为一谈。

**IceCache** 的洞察是压缩与分页必须联合设计：把语义相近的 token 聚到同一页，使「按页取回」的命中率上升，配 head-specific ANN 检索与 CPU/GPU 流水。在 256 token 预算下保住 **99%** 的全缓存精度，相对其他 offload 方案只用 **25%** 预算。

**MoE-nD** 走得更彻底：它先做单层敏感性热图，发现**层与层对「淘汰」和「量化」的反应差异极大**——温和淘汰（≤50%）时最敏感与最不敏感层只差 1.6–2.6×，但激进淘汰（75%/90%）时差距暴涨到 **548× 与 689×**，这就是「统一配方」失效的定量理由。用离线标定的贪心求解器在全局预算下分配逐层三元组后，136 MB（14× 压缩）就能与 1.9 GB 未压缩基线打平，而其他压缩基线在同等显存下 LongBench 掉 33–64%。

**(3) 复用层：非前缀复用是主战场。**
[[CacheBlend]] 是这条线的起点：RAG 场景里被复用的文本块往往**不是前缀**，直接复用会丢掉它与前文的 cross-attention。它的解法是选择性重算**不到 15%** 的 token 的 KV，并把重算与下一层 KV 的取回流水起来，TTFT 降 2.2–3.3×、吞吐升 2.8–5×。注意它的收益口径：**同样质量下更快**，而不是「更快但略差」。

**Cartridges** 换了一个方向：不压缩已有 KV，而是**离线训练一个小 KV**去替代「把整个语料塞进上下文」。这里最关键的是训练目标——朴素的下一 token 预测打不过 ICL，改用「生成关于语料的合成对话 + 上下文蒸馏」后才追平。它同时暴露了 KV 复用的经济学：成本可跨查询摊销，所以对「一份语料被反复问」的场景（代码库、法务文档、聊天历史）收益最大。

**(4) 语义层：不改缓存，改注意力。**
**PASTA** 与 **LLMSteer** 是这一支的两代。PASTA 允许用户在文本里标注重音，然后只在少量注意力头上做精确重加权（LLaMA-7B 平均 +22% 准确率）。但 PASTA 依赖人工标注，AutoPASTA 依赖两次 LLM 调用且**与 prefix caching 不兼容**——因为它的重加权是 query 相关的，缓存一旦被改就不能跨查询复用。

**LLMSteer** 的解法正是把这个依赖去掉：用**两个不同的前缀提示**让模型把同一段上下文读两遍，取两次都排名靠前的 token 作为「稳定重要」的 token 再放大注意力。因为不带 query，改写后的 KV 可以跨所有查询复用。效果是 F1 从 72.9 提到 82.0、相对注意力引导基线端到端快 4.8×。它给出的对照数字很能说明这条线的价值：Llama-8B 处理 5000 token 上下文要 2.04 s，而命中前缀缓存后只需 0.039 s——**任何破坏前缀缓存的质量优化都在拿 50 倍的时间换几个点**。

**这一簇的共识**：KV 复用的判据正在从「前缀相同」收紧到「**语义等价且位置无依赖**」，而每收紧一次，都要显式付出一笔重算或训练成本。
**这一簇的张力**：压缩派（CacheGen/IceCache/MoE-nD）认为信息可以丢，只要丢得聪明；训练派（Cartridges）认为信息该在离线时被蒸馏进更小的状态；注意力派（LLMSteer/PASTA）认为一个字都不该丢，只该改权重。三者在 LongBench 类基准上都能给出「接近无损」，但**它们对「什么算无损」的定义不同**——压缩派比的是任务分数，训练派比的是与 ICL 的一致性，注意力派比的是对特定任务的 F1。

### 3.2 长上下文：稀疏是训练出来的，还是推理时贴上的

5 篇论文分两派。

**「必须原生训练」派。**
**NSA** 的立论直接针对既有稀疏注意力的两个幻觉：**效率幻觉**（理论 FLOPs 降了，但算术强度不匹配现代 GPU，实测不加速）与**可训练幻觉**（只在推理阶段贴稀疏模式，训练时用全注意力，导致模式与模型不匹配）。它的设计是三层叠加：粗粒度 token 压缩（块级摘要）、细粒度 token 选择、滑动窗口；关键是**端到端可训练**，且 kernel 按 blockwise 访存与循环调度重排。64k 上下文上解码 **11.6×**、前向 **9.0×**、反向 **6.0×**，且通用基准、长文任务与推理评测都不低于全注意力。它给的成本背景也很硬：64k 解码时 softmax 注意力占总延迟 **70–80%**。

**MSA** 把同一逻辑推到极端：不是 100 万 token，而是 **1 亿 token**。它的两个支点是可扩展稀疏注意力架构与 **document-wise RoPE**（把位置编码按文档切分，避免跨文档位置漂移），配合训练时只用 64k、推理时靠 KV 压缩 + Memory Parallel 在 2×A800 上跑 100M。核心指标是「从 16K 扩到 100M，退化小于 **9%**」。

**「把外部状态对齐进来」派。**
**APE** 指出并行编码（各片段独立预编码）在 RAG 上掉 4.9%、在 ICL 上掉 **49.0%**，根因是注意力分布错位；它用共享前缀、注意力温度、缩放因子三个手段把并行编码的分布拉回顺序编码，保住 98%/93% 的性能，并额外超过并行编码 3.6%/7.9%。

**MagicDec** 挑战的是另一个常识：投机解码只在小 batch 有用。它指出 batch 与序列长度增长时瓶颈会从「算力」移到「KV 读取」，而带稀疏 KV 的 draft 模型恰好把这块成本压下去，于是**batch 越大收益反而可能越大**；LLaMA-3.1-8B 在 batch 32–256、中长序列上最高 **2.51×**。它还给了 draft 模型规模与 KV 预算的解析选型模型——这是本簇里少见的「先算再调」。

**Multiverse** 把并行性从「解码算法」搬到「生成结构」：它先证明 **98% 以上**的思维链里含可并行分支，但模型**无法显式表达**这种结构；于是设计 Map（自适应分解）/ Process（并行执行）/ Reduce（无损合并）三阶段，用 Multiverse Attention 让并行分支与因果注意力兼容，配专门解释器做 KV 的「并行→串行」回收。3 小时微调 1K 样本后，32B 模型在 AIME24/25 上拿到 54%/46%，单 token 墙钟最高 **2×**。

**共识**：长上下文的成本不能靠「推理时少算一点」解决，必须让**训练目标、注意力结构与 KV 布局三者一致**；MSA 的 document-wise RoPE 与 Multiverse 的 attention 变体都是同一命题的两次证明。
**张力**：NSA/MSA 换的是模型，APE/MagicDec 不动模型只动系统，Multiverse 动的是生成范式。前者的收益更大但需要预训练预算，后者的收益立即兑现但有上限——这个取舍在 §4 的「训练期投入 vs 推理期摊销」里继续。

### 3.3 MoE：专家驻留是一次预算分配，不是一次缓存命中

9 篇论文可以按「专家放在哪」排成三级。

**(1) 单机 offload：把 PCIe 从串行变成流水。**
**MoE-Infinity** 的起点是 trace 分析：单用户 batch=1 时专家激活**高度倾斜**（100 专家量级里不到 5% 被反复激活），但**倾斜只在单个请求内成立**，跨请求后趋于均匀。因此它的缓存必须是「请求级 trace + 稀疏感知预测」，而不是 DeepSpeed 式的图序预测或 BrainStorm 式的控制流缓存。结果是相对 [[vLLM]]、Ollama、DeepSpeed、BrainStorm 的 3.1–16.7× 每 token 延迟改善。

**MoE-Lightning** 面向离线批处理，两个组件分工明确：**CGOPipe** 把 GPU 计算、CPU 注意力、I/O 三者排成三级流水（预取提前两个 batch）；**HRM**（Hierarchical Roofline Model）把「哪一层放 GPU、哪一层放 CPU、批多大」变成可解的性能模型。单张 T4（16GB）上跑 Mixtral 8×7B 拿到 **10.3×** 吞吐，且在 GPU 显存成为瓶颈时能以 **1/3–1/2** 的 CPU 内存逼近理论上界。

**CoX-MoE** 反驳了一个被广泛接受的默认做法：micro-batch。它的论证是**算术强度**——micro-batch 把每个专家的 workload 切碎，专家计算从 compute-bound 滑向 memory-bound；正确做法是用**普通 batch** 做专家计算，再把「频繁激活的专家」静态分层预放到 GPU，并用 AMX 让 CPU 承担部分专家。相对 FlexGen **7.1×**、相对 MoE-Lightning **2.4×**。

**FluxMoE** 与前三者的分歧最本质：前三者都在优化「怎么缓存专家」，它主张**不缓存**——把专家当流式资源按需 materialize、用完立刻驱逐，让显存优先给 KV。这在「吞吐由 KV 容量决定」的前提下是自洽的，也是它能在 memory-intensive 区间拿到 3.0× 的原因；但在低并发、低延迟场景会输给缓存派。

**(2) 换介质与换设备：把搬参数换成搬激活。**
**OD-MoE** 的两点贡献都不在 MoE 本身：一是**用影子模型做多层前瞻预测**（量化模型与全精度模型并行，靠 99.94% 的预测准确率把「按需加载」变成「刚好赶得上」），二是**跨节点并行加载**——因为预测足够准，不同节点可以同时为后续层预取，从而**彻底取消专家缓存**，每节点显存占用降到 **1GB 以下**。代价是它必须处理影子模型的自回归漂移：KV 对齐与 token 对齐都是「预测准确率 vs 对齐成本」的显式权衡，且对齐窗口内前几层会退回 I/O 瓶颈。

**CXL-NDP** 走另一条：把冷专家**就地执行**，把「搬参数」换成「搬激活」。它要解决两个新瓶颈——NDP 侧算力受限，所以引入**逐专家 1–4 bit 混合精度**（位宽也由 prefill 统计决定）；NDP 侧没有缓存层级，所以放置必须一次算对。相对 SOTA 解码吞吐 **8.7×**，平均精度只掉 **0.13%**。这篇论文的方法论价值在于它诚实指出：**offload 的瓶颈会随介质迁移**，从 PCIe 迁到 NDP 算力。

**(3) 集群级：负载均衡从「搬 token」变成「搬专家 + 定价」。**
**Libra** 与 **Latency-Optimal-MoELB** 是同一问题的两种解法。前者用更准的激活预测 + 热专家复制 + 自适应 token 分片，并把均衡开销藏进 MoE 计算，8×H200 上吞吐 **+19.2%**；后者把专家复制/重分配的代价写进优化目标，得到 latency-optimal 的启发式，MoE 执行延迟降 **12.5%**，且能以**两倍频率**做均衡。后者给出的上界很有用：**完美均衡本身最多值 25%**——这就是这条线全部努力的天花板。

**CrossPool** 处理的是被忽略的第三类负载：**冷 MoE 模型**。OpenRouter 上约 **90%** 的模型是冷的、token 消耗极少，而「按最坏情况给每个模型预留 KV 容量」会浪费显存。它把 FFN 权重与 KV 拆成两个池，用离线 planner + 在线 virtualizer 提供统一分页 KV 地址空间，配层间流水与 persistent kernel 降低控制面开销，相对 kvcached 基线 P99 TBT 降 **10.4×**。

**共识**：
- **专家驻留是一个预算分配问题**（KV 容量 ↔ 专家驻留 ↔ 激活缓冲），不是缓存命中率问题；上述四篇单机方案给出四种分配答案，但都用「KV 决定吞吐」作为目标函数。
- **offload 的收益上限由预测精度封顶**：99.94%（OD-MoE）、逐层敏感性（MoE-nD）、prefill 统计（CXL-NDP）都是同一件事的不同实现。
**张力**：
- **缓存 vs 无缓存**：MoE-Infinity/MoE-Lightning 依赖缓存，FluxMoE/OD-MoE 主张取消缓存。判据是**并发度**——batch=1 时倾斜可预测，缓存有效；高并发时激活趋于均匀、且 KV 更值钱。
- **均衡是不是目标**：Libra/MoELB 把均衡当目标，而本 wiki 里 [[MLSys-2026]] 收录的 **MoE-Serving-Tax** 测出 decode 阶段的偏斜**反而有利**（单次迭代激活专家更少、权重载入下降）。两者不矛盾但必须分阶段：prefill 主导时均衡有价值，decode 主导时均衡会推高权重放大。

### 3.4 服务编排：三个「局部最优」互相打架

6 篇论文里，有 4 篇的核心贡献都是**发现两个各自正确的优化彼此冲突**。

- **BlendServe**：离线批处理要最大化吞吐，就需要把 compute-intensive 与 memory-intensive 请求混批以重叠资源；但最大化前缀共享需要按前缀树 DFS 排序。这两个顺序冲突。它的解法是把所有请求放进**资源感知前缀树**，按 compute density 做层内排序（只重排同祖先同深度的节点，保住前缀共享），再用条件节点分裂把离群请求搬到目标位置。最终达到最优吞吐的 **90%**。
- **SkyServe**：spot 实例便宜（8–50% 的按需价格）但会被抢占。它的策略是**跨区域、跨云的 spot 副本分散 + 超额配置 + 动态回退按需**：分散降低相关性抢占，超额配置对冲单点抢占，回退保证可用性。相对纯按需，成本降 **43%**，P50/P90/P99 延迟分别改善 2.3/2.1/2.1 倍。
- **SkyWalker**：多区域部署按各区域峰值预留会浪费，按全局峰值预留又要求跨区调度；但跨区延迟最高 **200 ms**，对「几十毫秒就处理完」的短请求是致命的。它的解法是**cache-aware 跨区流量处理 + 选择性推送**——只在请求足够长（跨区延迟占比小）或缓存命中能补偿时跨区，并保持 KV 局部性。吞吐 1.12–2.06×、延迟 1.74–6.30×、总成本降 **25%**。
- **XGrammar → XGrammar-2**：静态语法的约束解码可以用「上下文无关 token 预检查 + 自适应掩码缓存」做到 100× 加速；但**智能体的工具调用是请求间不同、请求内还会切换**。XGrammar-2 的两个机制正对症：**TagDispatch** 支持标签触发的结构切换，**Cross-Grammar Cache** 做子结构级跨语法复用，再加 Earley 解析驱动的自适应掩码缓存、JIT 编译与重复状态压缩。编译速度比前代快 **6×** 以上，端到端开销接近零。
- **TapML** 是这组里唯一讲「怎么把新模型搬上新平台」的：它反对自底向上逐个算子实现，改为**自顶向下测试切分 + 渐进式目标 offload + 通用 runtime**，把 bug 定位从平均 31 分钟压到 1 分钟，误报率从 58.2% 降到 10.3%，并比其它团队早最多 10 个月支持新模型。

**共识**：调度器的目标函数不能是单数的。吞吐、前缀共享、可用性、成本、KV 局部性之间是**显式定价关系**，必须写进同一个决策。
**张力**：**全局最优 vs 局部最优**——SkyWalker 的跨区调度会破坏单区域的前缀局部性，BlendServe 的混批会破坏前缀顺序；两者都选择「先量化冲突，再在冲突里找折中」，而不是宣布某一方优先。

### 3.5 编译器与内核语言：如何在不泄露机器细节的前提下表达布局

4 篇论文各自回答了同一个问题的不同侧面：**布局（layout）是 GPU 编程的核心难点，而现有抽象要么藏得太深（Triton 级）要么要求太多（PTX 级）**。

**Relax** 处理的是**动态形状**。它的两个抽象是「跨层抽象」（把计算图、循环级张量程序、外部库调用放进同一表示）与「一等符号形状注解」（保留 `n` 与 `4n` 这类关系，而不是把维度标成 `any` 丢掉信息）。在此之上做形状推导、跨层融合、动态形状感知的内存规划、工作区提升与 [[CUDA-Graph]] offload，解码 token 延迟最多降 **27%**，并能把新模型部署到手机、嵌入式与浏览器。

**Axe** 处理的是**跨设备与设备内的布局统一**。它把经典 shape–stride 推广为 `D`（分片）/`R`（复制）/`O`（偏移）三元组，轴被命名为硬件资源（内存、线程、设备），于是「tile、shard、replicate、offset」在同一套表示里成立，集合原语可以从设备网格一直表达到线程。效果：B200 上 MoE 层相对 **FlashInfer** 与 [[SGLang]] 分别快 **1.32× / 1.23×**，多卡 GEMM+Reduce-Scatter 相对 cuBLAS+[[NCCL]] 与 Triton-Distributed 快 **1.40×**，Trainium-1 上 MHA 相对厂商库快 **1.44×**；FP16 GEMM 达到 cuBLAS 的 **97–100%**，而 [[Triton]] 约 **90%**、最难 shape 掉到 87%。

**Tilus** 处理的是**低位宽**。现有方案只支持 2 的幂位宽（4/8 bit），而量化研究已经在用 1–8 bit 的任意位宽。Tilus 的三件套是：**代数化布局系统**（用参数化原语布局 + Kronecker 积组合出寄存器布局）、**统一布局表示**（shape / mode_shape / spatial_modes / local_modes，通过「拆分—分布—合并」唯一确定布局）、**thread-block 级编程模型（SIMB）**（操作定义在线程块而非线程粒度，同时显式暴露全局/共享/寄存器三层）。相对 Triton **1.75×**、Ladder **2.61×**、QuantLLM **1.29×**、Marlin **1.03×**。

最后那个 1.03× 很重要：**在已经极致手工优化的 Marlin 面前，语言级抽象只多拿 3%**。这是本簇最诚实的边界报告。

**FlashInfer** 处理的是**注意力变体的组合爆炸**。它的两个判断是：KV 存储的异构性应该用**块稀疏矩阵作为统一格式**加可组合格式来表达；注意力变体的差异性应该用**模板 + JIT** 而不是手写 N 个 kernel。再加一个容易被忽略的工程点——**负载均衡调度必须与 [[CUDA-Graph]] 的静态配置兼容**（图捕获要求配置固定，而真实请求是动态的）。相对编译器后端，ITL 降 29–69%；长上下文降 28–30%；并行生成快 13–17%。

**共识**：好的内核抽象既不是「隐藏硬件」也不是「暴露硬件」，而是**给硬件资源起名字**（Axe 的轴、Tilus 的 layout mode、Relax 的符号形状）。
**张力**：**专用化 vs 可组合**。Axe/Tilus 证明抽象可以逼近手工 kernel（97–100% cuBLAS），但 Tilus 相对 Marlin 只有 1.03× 说明**在单个已被极致优化的算子上，抽象的边际收益趋零**；抽象的真正价值在「形状、位宽、设备、变体的组合空间」，而不是单点。

### 3.6 智能体驱动内核生成：收益来自可验证的窄环，不是自主性

8 篇论文构成一条清晰的三代演进。

**第一代：LLM 作为优化器的一个算子。**
**Compiler-LLM** 让 LLM 与编译器**分层协作**：每个抽象层一个优化 agent，编译器 pass 作为工具，另配一个测试生成 agent 与一个调度 agent。它给出的动机数字很关键：LLM 直接改写的错误率在 10%–90% 之间，未增强模型重写时有 42% 生成错误代码、从源码生成汇编几乎必然失败。协作后的收益是 **1.25×**——远小于纯 LLM 方案宣称的数字，但**正确性可控**。

**第二代：把搜索关进 harness。**
**Harness-Engineering** 是这批里最工程化的一篇。它把系统拆成**评测 harness**（编译、正确性、与官方对齐的计时、产物归档）与**profile 驱动的优化控制器**，人类编写的 skill 记录算子约束、参考实现、profiling 流程与晋升规则。五个算子定义上的平均延迟加速是 1.62×、18.05×、29.68×、1.12×、13.70×。最有信息量的是消融：**Agent-Assisted（人给方向）全面优于 Full-Agent**——说明当前阶段人类提供的优化方向、高质量参考与负载上下文仍是关键输入。

**SOL-ExecBench** 补上了「往哪优化」的坐标：235 个问题、124 个模型、BF16/FP8/NVFP4、B200，配 GPU 锁频、L2 清空、隔离子进程与静态分析的防作弊沙箱。它顺手记录了 **14.5%** 的提交被判 reward hacking。

**AdaExplore** 补上了「失败怎么变成资产」：把反复出现的失败编译成**可复用的有效性规则**（adaptation 阶段），再把候选组织成树、交替做小步局部精修与大跨度结构重生成（exploration 阶段），KernelBench L2/L3 上 **3.12× / 1.72×**（100 步内），且随预算继续改善。

**第三代：编译器本身成为演化对象。**
**Cake** 的立论最锋利：kernel agent 把编译器当黑盒，于是**反馈没有定位信息**——崩溃不会告诉你是哪条同步或哪个硬件契约被违反；而 agent 能写的 DSL 要么藏掉了 warp specialization/barrier/内存层级（tile 级），要么要求一套让 agent 频繁出错且难以定位的 layout 代数（低层）。它的解法是**共设计**：agent 写 **Cake IR**（带类型、显式硬件调度、但对 agent 友好），harness 返回**局部化的正确性与性能诊断**，并且 harness 本身可演化——反复出现的失败会变成新的 verifier 规则、IR 原语、代价模型标定与可复用战术。结果：agent 生成的 Kimi Delta Attention 相对官方 FlashKDA 几何平均 **2.05×**，KNN/KMeans 家族在 400+ shape 上 **1.42–2.12×**，4 个改动已提 PR。

**KernelEvolve** 把同一思路做到生产规模：Meta 的 DLRM 训练与推理面临架构、算子、硬件三代异构，它用 Triton / CuTe DSL / 低层诊断语言三档抽象，把优化过程表述为「树搜索 + 选择策略 + 通用算子 + 适应度函数 + 终止规则」的状态机，配检索增强的 prompt 合成与**硬件知识库**（覆盖 LLM 训练语料里没有的 MTIA 专有架构）。KernelBench 250 题 **100%** 通过，480 个算子-平台配置 100% 正确，相对 PyTorch 最高 **17×**，开发时间从周级压到小时级。

**AVO** 走的是「把变异算子交给 agent」：经典演化搜索的变异/交叉被替换成自主 agent 循环（可查 lineage、查知识库、查执行反馈，能提出、修复、批评、验证）。B200 上连续 7 天无人干预，探索 500+ 方向、演化 40 个版本，MHA 达到 **1668 TFLOPS（BF16）**，超 cuDNN 3.5%、超 FlashAttention-4 10.5%；迁移到 GQA 只需 30 分钟适配，超 cuDNN 7.0%、超 FA4 9.3%。这是全批里唯一「智能体在已被人类极致优化的算子上还赢」的证据，也是唯一以**天**为单位的实验。

**VibeTensor** 把这个逻辑推到系统层：整个深度学习运行时（C++20 核心、torch 风格 Python 覆盖、schema-lite dispatcher、反向自动微分、CUDA runtime/streams/graphs、stream-ordered caching allocator、稳定 C ABI 插件接口）由 agent 生成，验证靠构建、测试与差分检查，不做逐 diff 人工评审。它的价值不在性能，而在**证明「一致性可由测试约束而非人工审阅保证」这件事的边界在哪**。

**共识**（这批论文罕见地一致）：
1. **收益来自可验证的反馈闭环，不来自模型自主性**。凡是给出定位信息的（Cake 的 verifier、Harness 的 profiler、AdaExplore 的失败记忆）都拿到了稳定收益；凡是只给 pass/fail 与 end-to-end 时间的，收益都高度依赖人类先给方向。
2. **评测基础设施是前置条件**。SOL-ExecBench 的 SOL 上界、Harness 的官方对齐计时、KernelEvolve 的知识库，都是「先有尺子再有优化」。
3. **失败率仍是主要成本**。Compiler-LLM 的 10–90% 错误率、14.5% 的 reward hacking、Harness 里编译失败占多数，说明这条线的瓶颈在**验证**而非**生成**。
**张力**：**自主性 vs 可审计性**——AVO 用 7 天无人干预拿到最好的数字，Harness-Engineering 用人给方向拿到更稳的数字。两者的差别不在模型能力，而在**是否允许搜索偏离人类已知的优化方向**；这也是「研究型」与「生产型」用法的分界。

### 3.7 训练系统与架构协同：当模型结构开始向 infra 提要求

4 篇论文覆盖三个阶段。

**预训练流水线。** **GraphPipe** 指出既有流水并行只会切「顺序链」，丢掉了 DNN 本身的拓扑。**Graph Pipeline Parallelism（GPP）** 允许阶段依赖构成 DAG，从而让计算上独立的算子并发执行，降低显存需求并提升利用率。相对 PipeDream 与 Piper 最高 **1.6×**，搜索时间少 **9–21×**。

**架构与 infra 的共设计。** **Attention Residuals** 是这批里唯一改数学的：标准 PreNorm 残差以固定单位权重累加所有层输出，导致隐状态随深度无控增长、每层贡献被稀释。它把累加换成**对前序层输出的 softmax 注意力**（Full AttnRes），并用 **Block AttnRes** 把层分成 N 块、只在块级表示上做注意力，把显存与通信从 `O(Ld)` 降到 `O(Nd)`。真正的工程贡献在 infra：训练侧用**跨 stage 缓存 + 增量传输**避免每步重传全部历史，推理侧用两阶段计算与内存高效 prefill。规模律实验显示 Block AttnRes 匹配「多用 1.25× 算力」的基线，并在 Kimi Linear（48B 总参 / 3B 激活）上以 1.4T token 预训练验证。

**RL 后训练的资源结构。** [[RLBoost-NSDI26]] 的核心观察是 rollout 与 training 的资源需求**根本不同**：rollout 无状态、易并行、可抢占，且占整体时间最多（最高 73%–90%）；training 需要全互联的紧耦合 GPU。它的答案是混合架构——rollout 放到可抢占资源（公有云 spot 最高便宜 90%，或生产集群的空闲容量），training 留在紧耦合集群，并配自适应 rollout offload、活跃请求跟踪与迁移、pull-based 权重传输。8B–32B 模型上吞吐 **1.51–1.97×**，同等预算下的训练 token 数 **+28%–49%**。

**框架本身的可维护性。** **PithTrain** 见 §2.5；它的四条 agent-native 原则（紧凑代码库、Python 原生、扁平结构、无插件注册表）本质上是把「智能体的上下文窗口」当成设计约束。

**共识**：训练侧的优化正在从「把并行度调对」转向「**把资源按阶段特性买对**」——GraphPipe 按拓扑买，AttnRes 按深度买，RLBoost 按阶段买，PithTrain 按智能体可维护性买。
**张力**：**架构改动的 infra 代价谁来付**。AttnRes 要 infra 配合（否则 O(Ld) 通信吃掉全部收益），Multiverse 要专门的解释器与 attention 变体，MSA 要 document-wise RoPE 与 Memory Parallel。这四篇都在说明：**模型创新与 infra 创新的边界正在消失**，任何一方单独推进都会撞到对方的约束。

### 3.8 方法论综述：算法 vs 系统的二分仍然有效

**Generative-LLM-Serving-Survey** 提供的分类框架是本专题的骨架：一侧是**算法创新**（解码算法、架构设计、模型压缩），另一侧是**系统优化**（内存管理、批处理与调度、并行、硬件加速），再加软件框架与基准两个横向层。它的价值不在于列出多少方法，而在于指出**两侧的收益不能简单相加**——算法侧降低的是计算量，系统侧降低的是单位计算的价格，两者的乘积才是端到端成本，而中间被「边界开销」（本专题里反复出现的量化/反量化、mask 生成、KV 搬运、编译失败）侵蚀。

---

## 4. 跨论文关键共识与开放张力

### 4.1 六条共识

**C1. 显存是唯一硬约束，且必须按「可变 / 不可变」重分账本。**
FluxMoE（权重静态 vs KV 瞬态）、CrossPool（权重池 vs KV 池）、MoE-Infinity（密集参数常驻 vs 专家流式）、MoE-Lightning（按层次 Roofline 分配）四种做法，共享同一个前提：**KV 容量决定吞吐**，因此任何静态占用都要证明自己能换来足够的计算收益。

**C2. 复用必须解决「非前缀」与「跨请求异构」。**
[[CacheBlend]]（非前缀融合，重算 <15%）、**APE**（并行编码对齐）、**Cartridges**（离线训练可加载 KV）、**LMCache**（跨引擎共享）、**TraCT**（跨节点共享）——五个不同层次，同一件事：**前缀匹配太窄，撑不起真实负载**。LMCache 的生产数据给了最直接的反证：context truncation 一项就让前缀命中率减半。

**C3. 一切 offload 的收益上限由预测精度封顶。**
OD-MoE 99.94%、CXL-NDP 用 prefill 统计、Libra 用更准的激活预测、MoE-nD 用逐层敏感性表。反过来，MagicDec 证明「先算清瓶颈在哪，再决定 draft 策略」比调参更有效。**没有预测的地方，offload 只能保守**。

**C4. 低比特与稀疏的收益藏在边界开销里。**
Tilus 相对 Marlin 只有 1.03×、相对 Triton 1.75×，说明**手工 kernel 已经把主流位宽吃干**，语言的增量价值在非主流位宽（1–8 bit 任意）与组合空间。MoE-nD 说明统一压缩配方会浪费逐层差异（激进淘汰下敏感度差 548×）。NSA 说明「理论 FLOPs 下降」不等于「实测加速」，必须算术强度对齐。

**C5. 智能体优化的产出是「可验证的改进」，不是「自主性」。**
Harness-Engineering 的 Agent-Assisted > Full-Agent、Compiler-LLM 用编译器保证正确性、AdaExplore 把失败变成规则、Cake 让 harness 可演化——四篇独立收敛到「窄环 + 定位反馈」。

**C6. 指标口径必须先立，否则优化会朝错方向。**
SOL Score（相对硬件上界而非可变基线）、ATE（把智能体成本计入）、「同等质量下更快」而非「更快但略差」（[[CacheBlend]]）、「与 ICL 的一致性」而非单纯任务分数（Cartridges）。

### 4.2 六个开放张力

**T1. 压缩 vs 保真：谁定义「无损」。**
CacheGen/IceCache/MoE-nD 用任务分数定义，Cartridges 用与 ICL 的一致性定义，LLMSteer 用 F1 定义。三个定义在同一篇论文里可以同时成立，但在跨论文比较时不可通约。本 wiki 里 [[NSDI-2026]] 收录的 [[DroidSpeak-NSDI26]] 给出另一条路：**度量哪些层对差异敏感（约 11%），重算敏感层、复用其余**——把「无损」变成可测的层集合。

**T2. 专用化 vs 可组合。**
Axe 用一套 D/R/O 布局统一设备网格与线程布局，Relax 用符号形状统一动静，Tilus 用代数布局统一位宽——但都撞到同一个天花板：**在已被极致优化的单点上，抽象的增量收益趋零**（Tilus vs Marlin 1.03×）。这决定了一个现实分工：抽象负责覆盖长尾，手工负责守住头部。

**T3. 全局调度 vs 局部前缀复用。**
BlendServe 的混批与 DFS 前缀序冲突，SkyWalker 的跨区调度与区域 KV 局部性冲突。两者都用「先量化冲突、再定价折中」解决，没有一方宣布对方错误。这条张力在 [[NSDI-2026]] 的 **ServeGen**（负载由少数 top client 的速率起伏决定）面前会更尖锐——真实负载不是随机过程，按随机假设做的全局最优会系统性偏移。

**T4. 解耦 vs 共置。**
TraCT/CXL-NDP/CrossPool/OD-MoE 都在解耦（把 KV 或专家搬出 GPU），MoE-Lightning/CoX-MoE/BlendServe 都在共置（把 CPU/混合负载拉进同一批）。判据是**互联带宽与「税」**——[[OSDI-2026]] 把这件事写成可算的门槛（KV 生成速率需约 39 GB/s 才支持 PD 分离），并用 **DirectKV** 证明只在互联不超过约 64 GB/s 时成立。TraCT 的贡献正是把这个门槛挪动：CXL 共享内存消掉了 NIC hop。

**T5. 智能体自主 vs 人类方向。**
AVO 7 天无人干预拿到最好数字，Harness-Engineering 人给方向拿到更稳数字。区别不在模型，而在**是否允许偏离人类已知的优化方向**。这条张力在生产环境里的现实形态是：研究型任务可以放开（AVO/KernelEvolve），生产型任务必须收窄（Harness/Compiler-LLM）。

**T6. 训练期投入 vs 推理期摊销。**
Cartridges（离线训练 KV）、MSA（预训练稀疏架构）、AttnRes（改残差结构）、Multiverse（微调出并行结构）都把成本前置。它们的共同判据是**摊薄次数**：一份语料被问几千次时，训练一个小 KV 显然划算；只问一次时，**APE** 的「不改模型只对齐分布」更优。

---

## 5. 与 2026 四大顶会的呼应与落地启示

### 5.1 四届会议在同一个问题上给出的四种口径

| 本专题议题 | 代表论文 | 2026 会议侧对应 | 关系 |
|---|---|---|---|
| KV 分层与搬运 | **LMCache**、**TraCT**、**CacheGen** | [[ATC-2026]]：Axon（计算下推到 KV 所在实例）、DittoCache（GPU 中心化 + 整步 [[CUDA-Graph]]）；[[OSDI-2026]]：ECHO / DirectKV / Strata 的「缓冲税 / 管理税 / 传输税」三笔账 | **互补**：ATC 做机制，OSDI 做税单，本专题做「跨引擎/跨介质」的抽象 |
| 非前缀与跨变体复用 | [[CacheBlend]]、**APE**、**LLMSteer** | [[NSDI-2026]]：DroidSpeak（同源微调变体间复用，约 11% 层敏感） | **延伸**：复用域从「同前缀」→「非前缀」→「同源变体」 |
| MoE 专家驻留 | **FluxMoE**、**MoE-Infinity**、**MoE-Lightning** | [[ATC-2026]]：MoE-Lego（位平面粒度卸载）、ELDR（用 prefill 激活签名优化 decode 路由）；[[MLSys-2026]]：MoE-Serving-Tax（把税拆成 padding/straggler/权重放大） | **方法一致**：都把「谁常驻」变成显式预算问题 |
| MoE 负载均衡 | **Libra**、**Latency-Optimal-MoELB**、**CrossPool** | [[MLSys-2026]]：CRAFT（按层定价，副本数少 7.25×）与 MoE-Serving-Tax（decode 偏斜有利）正面冲突；[[NSDI-2026]]：SwiftEP（融合 compute/通信 buffer） | **张力**：均衡是分阶段目标，不是全局目标 |
| 长上下文稀疏化 | **NSA**、**MSA** | [[OSDI-2026]]：ECHO（原生稀疏注意力的无损卸载）；[[MLSys-2026]]：MAC-Attention / SkipKV / ContextPilot 集体质疑「按分数丢 token」 | **分化**：原生训练 vs 免训练压缩两条路线同时被验证与质疑 |
| 内核生成 | **Cake**、**KernelEvolve**、**AVO**、**SOL-ExecBench** | [[MLSys-2026]]：FlashInfer-Bench（32 次正确性错误中 30 次是编译失败）、TritorX、AccelOpt；[[OSDI-2026]]：Soi（用约束求解推导 warp specialization） | **同题异构**：MLSys 做生成-评测闭环，OSDI 做编译期推导，本专题做「harness 可演化」 |
| 编译抽象 | **Axe**、**Tilus**、**Relax** | [[OSDI-2026]]：MPK（多卡 mega-kernel）、TileLoom（空间数据流加速器）；[[MLSys-2026]]：Flashlight（把注意力降级为通用循环变换） | **收敛**：都在「给硬件资源起名字」而非隐藏硬件 |
| 成本弹性 | **SkyServe**、**SkyWalker** | [[NSDI-2026]]：Symphony（KV 解耦到多级存储）；[[ATC-2026]]：ATP（固定 TP 异构池 + 两级调度） | **互补**：ATC 换硬件形态，本专题换购买形态 |
| RL 资源结构 | [[RLBoost-NSDI26]] | [[NSDI-2026]]：RollPacker（tail batching）、DistRS（奖励计算独立成服务）；[[OSDI-2026]]：RLinf / Weave / DynaRL | **同一命题**：「按阶段买不同价位的算力」 |
| 训练框架可维护性 | **PithTrain**、**GraphPipe** | [[MLSys-2026]]：AXLearn（把「模块化」变成 LoC-complexity 可度量命题） | **同一转向**：代码结构本身成为系统指标 |

一句话总结四届分工：**MLSys 处理「模型内部」的效率（kernel、量化、编译），ATC 处理「单机与单集群」的机制专用化，NSDI 处理「集群之间」的通信与复用域，OSDI 处理「机制的生产前提与税单」。** 本专题的 46 篇恰好横跨这四层，因此可以当作一条纵向切片来读。

### 5.2 对量化交易 AI Lab Infra 团队的落地启示

先把团队约束写清楚：GPU 规模中等（自有 + 可能借用 spot）、研究迭代速度比绝对吞吐更重要、推理延迟对在线信号敏感但对离线研究批任务不敏感、需要可复现与可审计、智能体正在进入研究流程（因子挖掘、代码生成、报告生成）。在这个前提下，46 篇论文能给出的排序建议如下。

**优先级 1：先把 KV 层做成基础设施，而不是每个项目各写一遍。**
- 直接采用 **LMCache** 的三条设计原则（chunk 级搬运、引擎解耦的连接器、pin/lookup/compress 控制 API），而不是自己写一套。理由：它的 **64KB 只有 4 GB/s、16MB 才到 49 GB/s** 这条曲线说明**小粒度搬运本身就是主要成本**，自研极易踩这个坑。
- 必装一个指标：**前缀命中率**，并监控 context truncation 的影响——LMCache 的生产数据是截断会让命中率**减半**。量化研究里「同一份行情/文档上下文被反复问」的场景与 Cartridges 的假设完全吻合，这条指标直接对应成本。
- 只有当集群内互联足够好（NVLink-C2C 级）时才考虑 **TraCT** 式的 CXL 共享内存；否则 CXL 的同步与一致性补丁成本会超过收益。判据可直接借用 [[OSDI-2026]] 的门槛（约 39 GB/s 支持分离、约 64 GB/s 以上才值得精度换带宽）。

**优先级 2：冷热模型分池，而不是给每个模型预留最坏情况。**
- 研究团队的真实负载与 **CrossPool** 的描述几乎同构：**约 90% 的模型是冷的**、只在特定实验期被调用。把 FFN 权重池与 KV 池拆开，比「每个模型一份显存」省得多，P99 TBT 的改善（10.4×）主要来自这里。
- 单机研究环境用 **FluxMoE** 的思路：把专家权重当流式资源、显存优先给 KV；在 batch 小、上下文长的实验里收益最大（原文条件是 batch 256 / 4k 上下文，小 batch 时收益会更依赖预取质量）。
- **不要**在研究集群上默认开 MoE 负载均衡（Libra/MoELB）。[[MLSys-2026]] 的 MoE-Serving-Tax 测出 decode 阶段偏斜有利，而研究负载多为低并发 decode；均衡的收益天花板也只有 25%（MoELB 自己给的上界）。

**优先级 3：离线批处理先把「混批」做对，再谈别的。**
- **BlendServe** 的思路（资源感知前缀树 + 双扫描）在离线回测/评测/合成数据生成上直接可用，且它的收益来源不是新硬件而是**请求重排**，落地成本最低。
- 对应地，[[MLSys-2026]] 的 **LayeredPrefill** 给出反面证据：chunk 从 512 加到 2048 时每 token 能耗从 60 mJ 降到 32 mJ，但 p99 TBT 从 48 ms 涨到 129 ms——**离线与在线必须用两套调度，不能共用一套参数**。

**优先级 4：结构化输出与工具调用是刚需，不是优化项。**
- 交易 agent 的输出必须能被解析（订单参数、风控字段、报告结构），并且**请求内会切换结构**（例如先规划再下单）。这正是 **XGrammar-2** 的 TagDispatch + Cross-Grammar Cache 针对的场景。
- 采用它的经济学理由也很硬：**XGrammar** 系列把约束解码的端到端开销压到接近零（100× / 80× / 再快 6× 编译），意味着**没有理由为了性能放弃结构约束**。

**优先级 5：智能体先做 harness，再做 agent。**
- 顺序不能反。**Harness-Engineering** 的消融（Agent-Assisted 优于 Full-Agent）与 **Compiler-LLM** 的错误率数据（10–90%）共同说明：**没有定位反馈的智能体优化在生产环境里是负收益**。
- 具体落地：先建「编译 + 正确性 + 与官方对齐的计时 + 产物归档」四件套，再让 agent 进来。**SOL-ExecBench** 的 SOL Score 思路可以直接借用为内部 kernel 评测口径——比「相对上个版本快多少」更能防止把噪声当优化。
- 内部框架若要让 agent 长期维护，**PithTrain** 的四条原则（紧凑、Python 原生、扁平、无插件注册表）比任何性能优化都重要；ATE 这类指标应进入框架选型表。
- 反面提醒：**KernelEvolve** 的 17× 与 **AVO** 的 1668 TFLOPS 都是在**有硬件知识库 + 有参考实现 + 有数千次试验预算**的条件下取得的。研究团队若无同等预算，应把目标定在「用 agent 覆盖长尾 shape」，而不是「用 agent 打赢手工 kernel」。

**优先级 6：训练与后训练侧，先解决通信与阶段错配。**
- [[RLBoost-NSDI26]] 的结构（rollout 放可抢占资源、training 留紧耦合集群）对「预算敏感 + 研究迭代快」的团队性价比最高，且它明确不改训练语义（1.51–1.97× 吞吐、28–49% 成本效率）。
- 多分支模型（多任务、多模态因子模型）用 **GraphPipe** 的 GPP 思路比强行线性化更自然，搜索时间少 9–21× 这一点对研究迭代速度的意义大于 1.6× 的吞吐。
- 若要改模型结构，先读 **Attention Residuals** 的 infra 章节：它说明任何「跨层/跨 stage 的状态聚合」都会立刻变成流水线通信问题，`O(Ld)` 与 `O(Nd)` 的差别决定了方案能不能上大规模。

**三条明确的「不要做」**
1. **不要**在没有 SOL 类上界的情况下用「相对基线加速」评价内部 kernel 工作——14.5% 的 reward hacking 率说明这个口径会被系统性利用。
2. **不要**为追求质量而破坏前缀缓存。**LLMSteer** 给出的对照（2.04 s vs 0.039 s）说明这类优化的隐性代价是 50 倍。
3. **不要**把 PD 分离或 KV 跨节点池当默认最优。[[OSDI-2026]] 已把它压缩为「KV 生成速率 ÷ 互联带宽」封定的条件最优，而 **TraCT** 的价值恰恰是「挪动这个条件」，不是「取消这个条件」。

---

## 6. 覆盖自查：46 篇逐篇清单

| # | 论文（wiki 标记） | 子方向 | 一句话核心结论 |
|---:|---|---|---|
| 1 | **LLMSteer** (`arxiv24-gu-llmsteer`) | KV 复用 | 双前缀提示选出跨遍稳定的重要 token 再重加权，F1 72.9→82.0，且与前缀缓存兼容（快 4.8×） |
| 2 | **MoE-Infinity** (`arxiv24-xue-moe-infinity`) | MoE | batch=1 下专家复用高度倾斜（<5% 反复激活），稀疏感知专家缓存带来 3.1–16.7× 每 token 延迟改善 |
| 3 | **CXL-NDP** (`arxiv25-context-aware-moe-cxl-ndp`) | MoE | prefill 统计同时决定专家放置与 1–4 bit 位宽，冷专家就地执行，解码吞吐 8.7×、精度掉 0.13% |
| 4 | **LMCache** (`arxiv25-liu-lmcache`) | KV 复用 | KV 抽出 GPU 成为跨引擎共享对象，chunk 级搬运 + 连接器 + 控制 API，吞吐 15×、延迟至少降 2× |
| 5 | **OD-MoE** (`arxiv25-od-moe`) | MoE | 影子模型做多层前瞻预测（99.94%），跨节点并行加载取消专家缓存，1/3 显存拿 75% 速度 |
| 6 | **TraCT** (`arxiv25-yoon-tract`) | KV 复用 | CXL 共享内存替代 RDMA 传 KV，靠两级锁与 cacheline 刷新补硬件缺口，TTFT 9.8×、P99 6.2×、吞吐 1.6× |
| 7 | **NSA** (`arxiv25-yuan-nsa`) | 长上下文 | 压缩+选择+滑窗三层原生可训练稀疏注意力，64k 上解码 11.6×、前向 9.0×、反向 6.0× |
| 8 | **AVO** (`arxiv26-chen-avo`) | 智能体内核 | 变异算子换成自主 agent 循环，7 天演化出 1668 TFLOPS MHA，超 cuDNN 3.5%、超 FA4 10.5% |
| 9 | **MSA** (`arxiv26-chen-msa`) | 长上下文 | 可扩展稀疏注意力 + document-wise RoPE，16K→100M 退化 <9%，2×A800 跑 100M |
| 10 | **CoX-MoE** (`arxiv26-cox-moe`) | MoE | micro-batch 破坏算术强度，改用普通 batch + 静态专家分层 + AMX，相对 FlexGen 7.1×、相对 MoE-Lightning 2.4× |
| 11 | **AdaExplore** (`arxiv26-du-adaexplore`) | 智能体内核 | 失败转成可复用有效性规则 + 保多样性树搜索，KernelBench L2/L3 上 3.12×/1.72× |
| 12 | **Axe** (`arxiv26-hou-axe`) | 编译抽象 | D/R/O 命名的布局统一设备与线程，B200 MoE 1.32×、多卡 GEMM+RS 1.40×、FP16 GEMM 达 cuBLAS 97–100% |
| 13 | **IceCache** (`arxiv26-icecache`) | KV 复用 | 语义聚类分页 + head 感知 ANN，256 token 预算保住 99% 精度、只用他人 25% 预算 |
| 14 | **Attention-Residuals** (`arxiv26-kimi-attention-residuals`) | 训练协同 | 残差改为深度方向注意力，Block 版把 `O(Ld)` 降到 `O(Nd)`，匹配多用 1.25× 算力的基线 |
| 15 | **PithTrain** (`arxiv26-lai-pithtrain`) | 训练协同 | 约 11K 行 agent-native MoE 训练框架，吞吐持平且少 62% Agent 轮次、少 64% 活跃 GPU 时间 |
| 16 | **SOL-ExecBench** (`arxiv26-lin-sol-execbench`) | 智能体内核 | 235 题/124 模型对硬件 SOL 上界打分，SOL Score 与已回收优化空间近完美相关，14.5% 提交涉 reward hacking |
| 17 | **FluxMoE** (`arxiv26-liu-fluxmoe`) | MoE | 专家权重降级为流式资源、显存优先给 KV，batch 256/4k 下相对 [[vLLM]] 3.0× |
| 18 | **Compiler-LLM** (`arxiv26-mikek-agentic-code-optimization`) | 智能体内核 | 编译器 pass 作工具、分层 agent 协作保正确性，最高 1.25×（LLM 单独改写的错误率 10–90%） |
| 19 | **MoE-nD** (`arxiv26-moe-nd`) | KV 压缩 | 逐层 (淘汰率,K 位,V 位) 路由，激进淘汰下敏感度差 548×/689×，14× 压缩（136 MB）追平 1.9 GB 基线 |
| 20 | **Harness-Engineering** (`arxiv26-shui-harness-kernel-generation`) | 智能体内核 | harness 与 profile 控制器分离，五个算子 1.62/18.05/29.68/1.12/13.70×，人给方向优于全自主 |
| 21 | **VibeTensor** (`arxiv26-xu-vibetensor`) | 智能体内核 | agent 全量生成 DL 运行时（tensor/dispatcher/autograd/CUDA/allocator），靠构建与测试而非逐 diff 评审保证一致性 |
| 22 | **Cake** (`arxiv26-ye-cake`) | 智能体内核 | 编译器与 agent 共设计，Cake IR + 局部化诊断 + 可演化 harness，KDA 2.05×、KNN/KMeans 1.42–2.12× |
| 23 | **CrossPool** (`arxiv26-ye-crosspool`) | MoE | 权重池与 KV 池分离 + 虚拟化分页 KV，约 90% 模型是冷的，P99 TBT 降 10.4× |
| 24 | **MoE-Lightning** (`asplos25-cao-moe-lightning`) | MoE | CGOPipe 三级流水 + 层次 Roofline 选策略，T4 上 10.3×，CPU 内存只需 1/3–1/2 |
| 25 | **GraphPipe** (`asplos25-jeon-graphpipe`) | 训练协同 | 阶段依赖构成 DAG（GPP），相对 PipeDream/Piper 1.6×，搜索时间少 9–21× |
| 26 | **Relax** (`asplos25-lai-relax`) | 编译抽象 | 跨层抽象 + 一等符号形状，解码 token 延迟最多降 27%，可部署到手机/嵌入式/浏览器 |
| 27 | **Tilus** (`asplos26-ding-tilus`) | 编译抽象 | 1–8 bit 任意位宽 + 代数布局 + SIMB 模型，相对 Triton 1.75×、Marlin 1.03× |
| 28 | **BlendServe** (`asplos26-zhao-blendserve`) | 服务编排 | 资源感知前缀树调和「混批重叠」与「前缀共享」，达最优吞吐 90% |
| 29 | **XGrammar-2** (`cais26-li-xgrammar2`) | 服务编排 | TagDispatch + Cross-Grammar Cache 支持请求内结构切换，编译快 6× 以上、端到端近零开销 |
| 30 | **Generative-LLM-Serving-Survey** (`csur26-miao-llm-serving-survey`) | 方法论 | 算法创新 vs 系统优化二分，指出两侧收益被边界开销侵蚀、不能简单相加 |
| 31 | **SkyServe** (`eurosys25-mao-skyserve`) | 服务编排 | spot 跨区跨云分散 + 超额配置 + 回退按需，成本降 43%，P50/P90/P99 改善 2.3/2.1/2.1 |
| 32 | [[CacheBlend]] (`eurosys25-yao-cacheblend`) | KV 复用 | 非前缀复用 + 选择性重算 <15% token 并流水化，TTFT 降 2.2–3.3×、吞吐升 2.8–5× |
| 33 | **SkyWalker** (`eurosys26-xia-skywalker`) | 服务编排 | 缓存感知跨区流量 + 选择性推送保 KV 局部性，吞吐 1.12–2.06×、延迟 1.74–6.30×、成本降 25% |
| 34 | **PASTA** (`iclr24-zhang-pasta`) | KV 复用 | 用户标注 + 少量注意力头重加权，LLaMA-7B 平均 +22% 准确率（但依赖人工、与前缀缓存冲突） |
| 35 | **MagicDec** (`iclr25-sadhukhan-magicdec`) | 长上下文 | 长序列下瓶颈移到 KV 读取，带稀疏 KV 的 draft 在大 batch 仍有效，2.51× @ batch 32–256 |
| 36 | **APE** (`iclr25-yang-ape`) | 长上下文 | 共享前缀 + 注意力温度 + 缩放因子对齐并行编码，保住 98%/93%，128K 上 prefill 减 28× |
| 37 | **Cartridges** (`iclr26-eyuboglu-cartridges`) | KV 复用 | self-study 离线训练小 KV 替代长上下文 ICL，38.6× 省内存、26.4× 吞吐，有效上下文 128k→484k |
| 38 | **Libra** (`iclr26-yang-libra`) | MoE | 更准激活预测 + 热专家复制 + 自适应分片并隐藏开销，8×H200 上吞吐 +19.2% |
| 39 | **Latency-Optimal-MoELB** (`inet4ai25-miriyala-latency-optimal-moelb`) | MoE | 把复制/重分配代价写进目标函数，延迟降 12.5%、均衡频率 2×（完美均衡上界 25%） |
| 40 | **KernelEvolve** (`isca26-liao-kernelevolve`) | 智能体内核 | 树搜索状态机 + 硬件知识库 + 三档抽象，KernelBench 250 题 100% 通过、480 配置全对、最高 17× |
| 41 | **TapML** (`issta25-feng-tapml`) | 服务编排 | 自顶向下测试切分 + 渐进 offload，bug 定位 31 分钟→1 分钟，误报 58.2%→10.3% |
| 42 | **XGrammar** (`mlsys-2025/5c20ca4b0b20b0bd2f1d839dc605e70f`) | 服务编排 | 上下文无关 token 预检查（占词表 <1%）+ 自适应掩码缓存，掩码生成 100×、端到端 80× |
| 43 | **FlashInfer** (`mlsys-2025/dbf02b21d77409a2db30e56866a8ab3a`) | 编译抽象 | 块稀疏统一格式 + 可组合格式 + 模板 JIT + 与 [[CUDA-Graph]] 兼容的负载均衡，ITL 降 29–69% |
| 44 | **Multiverse** (`neurips25-yang-multiverse`) | 长上下文 | Map/Process/Reduce 原生并行生成，98% 思维链含可并行分支，单 token 墙钟最高 2×、AIME24/25 54%/46% |
| 45 | [[RLBoost-NSDI26]] (`nsdi-2026/nsdi2026-wu-yongji`) | 训练协同 | rollout 放可抢占资源、training 留紧耦合集群，吞吐 1.51–1.97×、同预算训练 token +28–49% |
| 46 | **CacheGen** (`sigcomm24-liu-cachegen`) | KV 复用 | KV 张量编码 + 带宽自适应流式，体积降 3.5–4.3×、「取+处理」延迟降 3.2–3.7× |

**自查结果**：本专题共收录 46 篇论文（43 篇位于 `markdowns/curated/` + 2 篇位于 `markdowns/mlsys-2025/` + 1 篇位于 `markdowns/nsdi-2026/`），上表 46 行，**覆盖 46/46 = 100%**；子方向分布表八行相加为 46；正文 §3 的八个分节依次覆盖 9 + 5 + 9 + 6 + 4 + 8 + 4 + 1 = 46 篇，与 §1 分布表一致。文中所有 wikilink 均指向 `wiki/` 中已存在的概念、实体、综述或论文页；尚未建页的论文一律使用加粗标记。

---

## 相关页面

- 会议综述：[[ATC-2026]]、[[MLSys-2026]]、[[OSDI-2026]]、[[NSDI-2026]]
- 姊妹专题综述：[[Agent-Infra-Survey]]（Systems-for-Agents 运行时与调度）、[[AI-for-Systems-Survey]]（AI 驱动的内核与系统优化）、[[AutoResearch-Survey]]（进化搜索与自主优化）、[[Quant-Finance-Survey]]（量化投研基础设施落地）
- 概念：[[LLM-Serving]]、[[KV-Cache]]、[[MoE]]、[[ML-Compilers-and-Kernels]]、[[LLM-Agentic-Optimization]]、[[Prefix-Caching]]、[[Sparse-Attention]]、[[Long-Context-Inference]]、[[Speculative-Execution]]、[[Quantization]]、[[Disaggregated-Serving]]、[[Disaggregated-Memory]]、[[Memory-Tiering]]、[[CXL]]、[[CUDA-Graph]]、[[Compute-IO-Overlap]]、[[ML-Performance-Modeling]]、[[LLM-RL-Training]]、[[Model-Parallelism]]
- 实体：[[vLLM]]、[[SGLang]]、[[CacheBlend]]、[[FlashAttention]]、[[Triton]]、[[PyTorch]]、[[NCCL]]
- 已收录论文：[[RLBoost-NSDI26]]
- 导航：[[index]]、[[Concepts-Index]]、[[Entities-Index]]、[[log]]
