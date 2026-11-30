---
type: concept
title: 分块预填充（Chunked Prefill）
aliases: ["Chunked Prefill"]
tags: [llm-inference, prefill, scheduling, streaming-pipeline, kv-cache, pipeline-parallelism]
updated: 2026-11-30
---

# 分块预填充（Chunked Prefill） (Chunked-Prefill)

**分块预填充（Chunked Prefill）** 最初由 Sarathi / Sarathi-Serve 提出并在 [[vLLM]] 等推理引擎中成为默认机制：将长序列的 Prefill 阶段切分为固定上限的词元块（token chunks），与正在进行的 Decode 步合并批处理（piggybacking），从而在不显著牺牲算力利用率的前提下缓解长提示词对短请求与解码阶段的队头阻塞（Head-of-Line-Blocking）。

在 ATC 2026 的最新系统研究中，Chunked Prefill 的角色正从**引擎内部的批处理计算原语**，进一步演化为打通**上游检索/重排、多智能体数据流与异构多模态调度**的关键执行与控制边界（[[AgentMesh-ATC26]]、[[TwinCache-ATC26]]、[[RPS-Serve-ATC26]]）。

OSDI 2026 又把它推到两个新位置：一是**并行流水线的气泡控制器**——[[Hwang-PipelineServing-OSDI26]] 证明 chunk 直接决定 P-P / P-D / D-D 三类阶段不平衡，且「消除 P-P 不平衡」比「用大 chunk 提高利用率」更关键；二是**全局路由的指标底座**——[[Zhang-SimpleScheduler-OSDI26]] 的 P-token 正是「prompt 长度 − KV 命中 + 已排队 prefill token」，chunk 队列成为跨实例调度输入。[[Strata-OSDI26]] 与 [[Prism-OSDI26]] 则把分块边界扩展为 I/O 组批与仲裁的时间基准。

MLSys 2026 把问题再往上游推了一步：既然切分轴本身就是一个建模选择，那么在 MoE 模型上沿 token 轴切就会把专家权重反复搬（[[LayeredPrefill-MLSys26]]），而 PD 分离之后预填内部仍有「长 vs 短」的同类争抢（[[LAPS-MLSys26]]）。两条工作分别从**换轴**与**换批次角色**回应，与前述块大小调控正交可叠加（§5）。

NSDI 2026 的三篇工作把 chunk 从「引擎内的批组参数」推成**整个系统的预算单位与切分自由度**：[[Libra-NSDI26]] 把切点放到任意 token 位置，于是 chunk 大小与阶段边界由同一套 slover 反解；[[JITServe-NSDI26]] 让 chunk 的**组成**（而不是大小）由长度同质分组决定；[[FastServe-NSDI26]] 则是 chunked prefill 普及前的那一代答案——靠 skip-join 队列让长 prefill 排到低优先级，并明确承认抢占粒度只到一个输出 token、prefill 不可中断。

---

## 问题空间与范式演进

传统单体式推理将每次请求的 Prefill 视为不可分割的原子阶段：只有当全部上下文构造完成且上一请求释放计算资源后，引擎才一次性计算整个上下文的 KV Cache。在现代 LLM 应用管线中，这种粗粒度执行暴露出五类新的系统瓶颈：

1. **跨组件「停—等（Stop-and-Go）」数据流屏障**：多智能体系统（MAS）中，外部工具返回（如 WAN 网页抓取占端到端耗时 **33.6%–64.8%**）与上游 Agent 解码输出天然是流式增量，但传统运行时强制等最后一个字节到达才启动下游 Prefill；而固定块大小的静态流式流水线，又会在工具与推理速率波动（CV 0.13–0.75）时陷入饥饿气泡与积压振荡（[[AgentMesh-ATC26]] §3.3–§3.4）。
2. **RAG 生成前重排长尾阻塞 Prefill**：cross-encoder 重排器需对大量 query–chunk 对联合打分，传统管线必须等全部候选重排完毕才能启动 LLM Prefill；实际上前几个高优先级层级已可锁定头部证据，后续低优先级重排几乎不改变头部排序（[[TwinCache-ATC26]] §3.3）。
3. **多模态请求的极端异构与资源效率两难**：多模态大语言模型（MLLM）混合了短文本（约 10–$10^4$ tokens，TTFT 0.01–0.1 秒）、图像（$10^3$–$10^4$ tokens，通常低于 1 秒）与视频/超长文本（$10^4$–$10^5$ tokens 及以上，1–10 秒）。在中等规模共享 GPU 池（如 4× H100）中，FCFS 调度让重型请求垄断算力与显存导致严重队头阻塞；而物理拆分视觉编码与 LLM 节点的分离式部署又导致 60%–70% 甚至高达 60%–80% 的聚合 GPU 算力闲置（[[RPS-Serve-ATC26]] §2.2–§2.3, §4.2）。
4. **并行维度与全局指标带来的新约束**：实例被 PP 切开后，chunk 调整要等一个 microbatch 走完全部 stage（$D_p$ 轮）才生效，反馈被流水深度延迟并被他 stage 污染（[[Hwang-PipelineServing-OSDI26]] §4.1.2）；而全局路由器若把「已排队 prefill token」当作负载信号（[[Zhang-SimpleScheduler-OSDI26]] §5.1），chunk 越大、暴露的 P-token 越多，请求越可能被推向别处——实例内分块与跨实例路由首次出现显式耦合。
5. **MoE 上「沿 token 轴切」本身有结构性代价**：一个 chunk 只走提示的一部分 token，却要走完全部 transformer 层，于是每多一个 chunk 就要把命中的专家权重从 HBM 再搬一次。[[LayeredPrefill-MLSys26]] 给出上界：访存流量最多增加 **39%**；微基准里 chunk 512 时 MoE kernel 占预填运行时间一半以上、预填总时长超过 500 ms，而 chunk 到 4096–8192 时 MoE 加载降到 100 GB 以下、预填回落到约 200 ms。更麻烦的是它与 TBT 约束互相绞紧：chunk 512 时每 token 能耗 60 mJ、可承载 1.3 req/s；chunk 2048 能耗降到 32 mJ、可承载 2.6 req/s，但 p99 TBT 从 48 ms 涨到 129 ms 并越过 SLO——作者称之为**稀疏性侵蚀**：大 chunk 让每迭代批超过 256 而几乎激活全部专家，TBT 又限制 chunk 使落到每个专家的 token 远低于 ridge point（100–300 Op/B），MoE 层始终停在访存受限区。
6. **chunk 的「组成」比「大小」更能决定 TBT**：即使大小固定，同批内输入长度差异也会拖慢每 token 生成（层内各样本负载不均，Flash Decoding 也消不掉），所以「按优先级挑请求」与「按长度同质分组」是必须联合求解的两维问题。[[JITServe-NSDI26]] 的解法是先按 cutoff 保留 priority 不低于 0.95×第 B 高 的候选池，再用大小 B 的滑窗在按输入长度排序后的队列上取总 priority 最大的组，并把调度更新限制在 **50 解码步**（约 300 ms）的帧边界上。它给本页补了一个此前缺席的维度：**chunk 边界不只是时间/带宽单位，也是“批内同质性”单位**。

---

## 核心机制分类与代表系统

围绕上述瓶颈，ATC 2026 三篇论文分别从**块大小闭环控制**、**上游投机流水线重叠**与**块边界调度介入**三个正交方向拓展了 Chunked Prefill；MLSys 2026 则在更上游的位置动手——**换切分轴**（层组）、**换批次角色**（长/短预填分离），并把能耗拉进 chunk 的目标函数（§5）：

### 1. 跨数据流边动态速率均衡（[[AgentMesh-ATC26]]）

[[AgentMesh-ATC26]] 提出 **Dynamic-Equilibrium Streaming（DES）**，将 Chunked Prefill 从引擎内部延伸至 `tool→LLM`（承接 Delta Tool Retrieval 增量条目）与 `agent→agent`（承接上游解码词元流向 Branch-Parallel Prefill）两条跨组件边界（§4.4）：

- **气泡—积压误差建模**：将流水线停顿延迟建模为 $\mathcal{L}_{stall} = \sum_{i=2}^{N}\max(0, \delta_i)$，其中 $\delta_i$ 为第 $i$ 个块到达时刻与第 $i-1$ 个块消费完成时刻之差（$\delta_i > 0$ 为消费者饥饿气泡，$\delta_i < 0$ 为积压）。
- **双侧边际敏感度闭环调控**：增大块大小 $\theta$ 会同时改变生产/传输时间与消费 Prefill 效率，单侧流控（如 AIMD）无法判定调参方向。DES 通过相邻块有限差分在线估算生产侧敏感度 $\hat{S}_{pro,i} = \Delta(T_p + T_t)/\Delta \theta$ 与消费侧敏感度 $\hat{S}_{con,i} = \Delta T_c / \Delta \theta$，以瓶颈极性 $\rho_i = \hat{S}_{pro,i} - \hat{S}_{con,i-1}$ 识别当前瓶颈位于生产侧（$\rho_i > 0$）还是消费侧（$\rho_i < 0$），再按 Newton-Raphson 步长 $\Delta \theta_i = -\delta_i / \rho_i$（裁剪至离线标定区间 $[\theta_{min}, \theta_{max}]$）驱动 $\delta_i \to 0$。
- **实测效果**：在 `vLLM v0.13.0` 上叠加 DTR 与 BPP 后，DES 额外贡献 **6%–17%** 加速（三者组合实现最高 **2.1×** 加速、Deep Research 端到端平均耗时降低 **40.6%–62.4%**），且在回放公有云速率波动轨迹时吞吐持续优于非流式（NS）与任意固定块大小静态流式方案（SS）（§5.2–§5.3）。

**流式 chunk 的成本边界（[[FlashAgents-MLSys26]]）**：当 chunk 的上游是另一个 agent 的 decode 输出时，每个增量 prefill 都要重新扫一遍历史 KV。实测把 1024 token 切碎后总 GPU 计算时间是单次 prefill 的**最多 3×**（chunk 128），chunk 升到 512 时回落到约 **1.2×**；历史 KV 访问本身反而很便宜（最长 chunk 只比无历史的首个 chunk 慢 **4.6%–7.9%**）。这给 AgentMesh 的边际敏感度调块补上了一条下界：块太小会把服务从计算受限推进到「反复重载权重」的区间。

### 2. RAG 优先级重排与投机式分块预填充（[[TwinCache-ATC26]]）

[[TwinCache-ATC26]] 在 `vLLM 0.15.1` 上将缓存构造的紧凑候选集 $C(q)$（默认预算 $B=30$）划分为 $m=5$ 个优先级层级 $P_1 \cup \cdots \cup P_m$，实现**增量重排与 LLM Chunked Prefill 的双向重叠与投机早停**（§4.3, Alg. 1）：

- **分层触发与流水线重叠**：每完成一层 $P_i$ 的重排即合并更新当前 top-$k$ 证据列表 $T_i^k(q)$。第 1 层结束后立即调用 `StartChunkedPrefill` 启动 LLM Prefill；在 LLM 为当前证据构建 KV Cache 的同时，重排器并行处理下一优先级层。
- **局部 KV 失效与无损衔接**：当后续层级 $P_i$ 更新了尚未被 Prefill 消费的尾部证据时，系统直接替换待预填充输入而不丢弃已完成的前缀 KV Cache；若新发现的高分证据推翻了已经完成 Prefill 的头部位置，则调用 `InvalidateErrorKVCache()` 仅丢弃受影响位置之后的错误 KV Cache，并通过 `ContinueChunkedPrefill` 从变更处重算。
- **头部稳定性早停**：每层结束检查 top-$r$ 证据是否收敛（$T_i^r(q) = T_{i-1}^r(q)$，默认 $r=3$），稳定即终止剩余低优先级层重排。
- **实测效果**：在 8 个 QA 数据集上减少 **32.5%–52.6%** 的重排计算对数并保持回答质量无损，稳态吞吐最高达到标准 vLLM RAG 的 **2.44×**；在 50 ms 通信延迟的云边协同仿真中，完成第 3 层后即向端侧传输并启动分块预填充，实现了重排、网络传输与预填充的三重重叠（§5.2–§5.5）。

### 3. 复用分块边界进行多模态优先级穿插（[[RPS-Serve-ATC26]]）

[[RPS-Serve-ATC26]] 不修改 [[vLLM]]（`0.21.1` V1 引擎）默认的 Chunked Prefill 切分机制，而是直接将 **chunk 边界用作细粒度抢占与调度介入点**（§3.5–§3.7, §4.1）：

- **准入成本聚类而非静态模态映射**：针对不同模型视觉编码与 LLM Prefill 耗时占比的巨大差异，前端结合线性回归（文本）与 90 分位回归（图像/视频）预测 `(latency, memory)` 准入成本，并通过 $k=3$ 聚类将请求动态划分为 **Sand（沙砾，轻量延迟敏感）**、**Pebbles（卵石，中等开销）** 与 **Rocks（巨石，重型长序列）**，避免超长文本被误判为轻量或短视频被过重惩罚（§3.3–§3.4）。
- **老化优先级与块边界穿插**：Scheduler 每次迭代按跨队列动态优先级（静态层级权重 + 有界指数老化项，防止 Rocks 饥饿）计算调度分值，借助 vLLM Chunked Prefill 边界让刚到达的轻量 `Sand` 请求直接穿插进长 `Rock` 请求各 chunk 之间执行；若显存受限则复用 vLLM 基于重计算的抢占机制（§3.5, §4.1）。
- **实测效果**：在 4× H100 单节点上相比全卡 TP vLLM 将归一化延迟降低 **5%–30%** 同时维持 **1%–15%** 低空闲率；相比分离式基线 ModServe，跨模型平均提升 GPU 利用率 **65%**、平均 TTFT 最高降低 **9.3×**（LLaVA-72B 从 28 秒降至 3 秒）（§4.2）。

### 4. 并行流水线、全局指标与批次构成作为 chunk 的约束
**对 ATC 的定位：演进 + 印证。** ATC 已把 chunk 边界当作调度介入点（RPS 的抢占边界、AgentMesh 的流控变量）；OSDI 2026 证明它在 PP 流水线与全局路由中同样是第一类控制变量。
- **PP 感知的动态 chunk（[[Hwang-PipelineServing-OSDI26]]）**：在 4×A100 PCIe 4.0 上把固定 chunk 变成反馈环：每 $D_p$ 个迭代读 TTFT/TPOT slack 与 `KV_free`，TPOT 将违约或 TTFT 松弛则减 $\delta$、TTFT 紧张则加 $\delta$；预测版把迭代延迟拆成离线线性项与在线 attention 项，用 RLS 校准。32B 上 TPOT/E2E 相对 PP_static 降 **19%/18%**（greedy）与 **35%/31%**（pred），P99 迭代延迟从 **51.68 降到 21.53 ms**；SLO 从 1.0 收到 0.4 时相对 PP 的提升从 **2.7× 升到 5.4×**（§5.2）。两条可迁移结论：**decode-only microbatch 取 128 的整数倍**（128→160 跳 **31%**）；**消除 P-P 不平衡比用大 chunk 提高利用率更关键**。
- **I/O 感知组批（[[Strata-OSDI26]]）**：以聚合 load/compute 比作 `loading_bound`（默认 **100**），超限请求移入降级列表，并优先补入有 bundle hit 的请求；仍为 loading-bound 时先发 decode 批与加载并发（§4.3）——chunk 边界从算力单位变成 PCIe/HBM 带宽配平单位。
- **仲裁与路由的时间基准（[[Prism-OSDI26]] / [[Zhang-SimpleScheduler-OSDI26]]）**：Prism 的 Moore-Hodgson 仲裁以「每步都有 prefill 在跑」为前提，才能用 $e_r=p_r/c_r$ 估时；LMETRIC 的 P-token 要求引擎上报队列实时 token 数。**反例是 [[OpenTela-OSDI26]]：其放置模拟器未建模 chunked prefill，而生产推理前缀复用率 >90%，成本被系统性高估。**
- **批次内 token 的分配权（[[RaidServe-MLSys26]]）**：传统 chunked prefill 每个 batch 只允许一个请求的 chunk，长上下文下若输入超过 prefill token 预算（vLLM 2K、SGLang 8K）就退化成「只有一张卡在算 DP attention、其余空转」。RaidServe 改为多请求 chunk 同批，用全局 prefill token 预算 $N$ 约束、token 逐个分给当前负载最低的 rank，成本模型取 $O(N^2 + NL + N)$。
- **wave 量化与 token 切分（[[TokenWeave-MLSys26]]）**：低延迟服务把每轮 token 数压得很小（vLLM 0.8.5 默认 chunk 2048），于是 tile 级计算-通信重叠反而因 wave 量化而亏本（300 个 CTA 在 132 SM 上均分成两批会从 3 wave 变 4 wave）。TokenWeave 改成 wave-aware 的两路 token 切分 + 融合 RMSNorm 的 AllReduce 核，单迭代最高 **1.28×**、端到端 **1.19×**，并在 1K token 以下自动退回只开融合核。
- **轮转让 prefill 多拼一批（[[SuperInfer-MLSys26]]）**：常规卸载下长请求长时间霸占显存，新请求失去 chunked prefill 的并发机会；RotaSched 的快速轮转让 prefill 请求获得更多拼批机会，高请求率下吞吐最多 **29.2%**。这说明 chunk 队列不只是一个引擎内部结构，也是与驱逐/换出策略耦合的公共资源。
- **切点即 chunk 边界（[[Libra-NSDI26]]）**：本页前面各系统把「切多少」当参数、把「切在哪」当常量（实例边界或 prompt 边界）；Libra 把两者统一——切点可落在任意 token 位置，于是 chunk 大小、阶段归属与实例分配是**同一个解**。它对 SLO 的处理顺序也不同：先无条件放入全部 decode（延迟关键），再根据 profile 表反查「还能塞多少 prefill token」（LCU 点）。代价是 chunk 频率上升带来更多跨实例搬运（正文举了 **3×**），但 append-only 语义使这些 chunk 可边算边推送（非重叠传输降低 **94%**）。
- **chunk 大小要跟着负载分布走（[[ServeGen-NSDI26]]）**：输入长度分布 4 个月内最多漂移 **1.63×**、输出 **1.46×** 且两者独立，因此任何离线调好的 chunk 下界都会过期；反过来它也说明本页许多「离线调参」的结论有自己的时效期。
- **不让路而是换队列（[[FastServe-NSDI26]]）**：在不允许切 prefill 的前提下，正确做法不是拉大 chunk 而是**把请求直接投到 quantum 够大的队列**（skip-join），否则长 prefill 会把 quantum 一口吃穿、反复触发抢占与重算；它与 chunked prefill 的正面比较只做了图 18 一个（最多 **1.5×**），而那 1.5× 就是「prefill 不可中断」这一假言的代价。
- **档位即 chunk size（[[PipelinedSharding-MLSys26]]）**：端侧规划器把「每迭代新处理 token 数」离散成 `{1, 4, 16, 32, 64, 512, 1K, ..., 16K}` 的档位，每档预生成三套 CPU/GPU 放置方案并查表；对处于 context 阶段的请求，档位大小顺带充当 chunk size，因此这套机制天然兼容混合批次。

### 5. 换切分轴、换批次角色、换目标函数

ATC 与 OSDI 的工作都在「沿 token 轴切多少」的框架内做优化；MLSys 2026 的三项工作分别质疑这个框架的三个部分。

- **换轴：层组替代 token 分块（[[LayeredPrefill-MLSys26]]）**：decoder-only 的各层同构且严格顺序执行，因此「这一迭代让哪一段垂直切片推进预填」同样是一个切分轴。把层栈切成 $G$ 个层组、每迭代只让一个层组同时处理预填与在跑的解码批后，预填分摊到恰好 $G$ 个迭代、任一层对提示只遍历一次，权重加载与 KV 扫描都不再重复。$G$ 由输入长度反解（8192 取 16、512 取 1，准则是让每迭代预填量约等于基线里的一个 512 chunk）。两条 SLO 的达成率都贴近 100%，差别几乎全在 TTFT：arXiv 负载上 Qwen 以约 100% 达成率撑到 1.7 req/s（chunked prefill 在 1.5 处崩塌），整体领先 **14%–45%**，专家权重流量降 **12%**（ShareGPT）与 **39%**（arXiv），每 token 能耗从 56.6 降到 44.2 mJ（−**22%**）。层轴与 token 轴正交：chunk 放大后每专家有效批可超过 ridge point，MoE 层转为计算受限。
- **换批次角色：预填内部再切一刀（[[LAPS-MLSys26]]）**：PD 分离解决了预填与解码的争抢，但预填内部「长 vs 短」的干扰被批处理重新引回。作者把预填时延拆成计算项与访存项，得到计算/访存分界点 $L_m$（实测落在 **150–512 token**），再用双队列让每个预填实例任一时刻只服务一类；短预填的形状稳定（重预填只编码新增输入），于是可以补 padding + 分桶对齐到少数几档并重新启用 CUDA Graph。竞争越激烈收益越大：RPS 最高提升 **20%**（单实例）与 **33%**（8 实例），SLO 违规减少 **28%**。最诚实的负面结果也在这一节：只开 CUDA Graph 有时反而降低吞吐，只有在分离提供更集中的长度分布后才转正。
- **换目标函数：能耗进 chunk 决策（[[BEAM-MLSys26]]）**：把「延迟 slack」看成一笔零和预算——花在 batching 上就抬高排队，花在 DVFS 上就拉长执行，而两轴强耦合（改变 batch 就平移 DVFS 的最优工作点）。BEAM 只在事件（新 prefill 到达、任一请求完成）上重决策，把 $(\text{chunk size}, \text{frequency})$ 与 $(\text{microbatch}, \text{frequency})$ 分别枚举求能耗最小点，离线只 profile 单个前向的 $L(\text{num tokens}, f)$ 与 $E(\text{num tokens}, f)$。相对 Vanilla vLLM 只用 **49%** 的能耗（Llama3.3-70B）、相对 5 秒粒度的 Window-DVFS 再降 **30%**，TTFT/TBT 达成率 94.9%/94.5%。chunk 由此第一次成为「能耗 × SLO」联合约束下的解，而不是吞吐的调参项。
- **边界：层的同构假设与 1-token chunk 的另一极**：LayeredPrefill 的全部论证以「decoder-only 各层代价相近」为前提，作者自己也指出了失效区（GPT-OSS-20B 在 ShareGPT 高负载下两种调度的 TBT 都违约）；而 [[SHIP-MLSys26]] 从另一头给出 chunk 的下界——在 SRAM 带宽下 **1–2 个 token 的 prefill chunk 已足以打满 self-attention 计算**，于是 chunk 可以小到 1 个 token 来消流水线气泡，需要压 TTFT 时再放大。同一维度在两个硬件层级上被推到几乎相反的取值，说明「chunk 大小」本身没有物理含义，它只是「受哪个资源约束」的代理。

---

## 横向对比：共识、分化与系统张力

| 维度 | [[AgentMesh-ATC26]] (DES) | [[TwinCache-ATC26]] | [[RPS-Serve-ATC26]] | [[LayeredPrefill-MLSys26\|LayeredPrefill]]（层轴） |
|---|---|---|---|---|
| **核心定位** | 跨 `tool→LLM` / `agent→agent` 边动态平衡流水线 | RAG 增量重排与 LLM Prefill 重叠 | 共享 GPU 池多模态请求跨块边界调度 | 用层组替代 token 分块，消除 MoE 权重重读 |
| **Chunked Prefill 角色** | 端到端数据流主动流控执行底座 | 上游分层事件驱动的投机消费端 | 引擎内既有的抢占与批穿插边界 | 被质疑的对象：切分轴本身是建模选择 |
| **切分轴** | token 轴，块大小是流控变量 | token 轴，块由优先级层与预算决定 | token 轴，直接复用 vLLM 默认边界 | 层轴，每迭代恰好一个层组做预填，其余层组只做解码 |
| **块大小调控机制** | 在线闭环动态调优（边际敏感度 + Newton-Raphson） | 由上游重排优先级层级与预算 $B$ 隐式决定 | 静态复用 `vLLM` 默认 chunk 配置（不修改） | 层组数 $G$ 由输入长度反解（8192 取 16、512 取 1），chunk 反而可以放大 |
| **投机性与回滚语义** | 消费已产出确定增量，无 Prefill 回滚 | **有投机**：尾部变化直接替换，头部推翻触发 `InvalidateErrorKVCache()` | **无内容投机**：请求 token 确定，显存紧张时触发重计算抢占 | 无回滚；层边界天然对齐 MoE 专家加载单元与 KV 扫描单元 |
| **主要收益指标** | 端到端耗时降 **40.6%–62.4%**（MAS Deep Research） | 吞吐最高 **2.44×**，重排对数降 **32.5%–52.6%** | 相比 vLLM 延迟降 **5%–30%**，相比分离基线 TTFT 最高降 **9.3×** | SLO 达成率领先 **14%–45%**；每 token 能耗降 **20%–22%**；专家权重流量降 **12%** / **39%** |
| **主要代价 / 风险** | 敏感度估计依赖局部线性假设与边界裁剪 | 论文未量化实际回滚率与高 QPS 下重算开销 | 被穿插/抢占的 `Rocks` 在均值与尾部承受更高 TPOT | 依赖 decoder-only 各层代价相近的同构假设；高 P:D 或高 CL 时 SLO 将违约 |
| **跨层约束对照（流水线 / I/O / 全局指标 / 角色）** | [[Hwang-PipelineServing-OSDI26]]：PP 内动态/预测式 chunk + microbatch 再平衡，TP 达成率 1.9% vs PP_static 92.5% | [[Strata-OSDI26]]：`loading_bound` 组批 + delay hit + decode 气泡填充；[[Libra-NSDI26]]：切点即 chunk 边界，append-only 片段边算边推 | [[Zhang-SimpleScheduler-OSDI26]]：P-token 把排队 prefill token 暴露为全局指标；[[JITServe-NSDI26]]：长度同质分组 + 50 步帧边界 | [[LAPS-MLSys26\|LAPS]]：长/短预填双队列 + CUDA Graph 分桶（RPS 最高 +33%）；[[BEAM-MLSys26\|BEAM]]：chunk 与频率由能耗与双 SLO 联合反解 |

### 共识与演进脉络
1. **从「保 Decode」走向「消屏障与压 TTFT」**：Sarathi-Serve 最初用 Chunked Prefill 解决长 Prefill 拖垮同批 Decode 延迟（TPOT）；而在 ATC 2026 这批系统中，Chunked Prefill 的首要价值扩展为**打破跨阶段等待屏障**（[[AgentMesh-ATC26]]、[[TwinCache-ATC26]]）与**在共享集群中为高优先级轻量请求切出低 TTFT 缝隙**（[[RPS-Serve-ATC26]]）。
2. **与非顺序语义/分支重构正交**：Chunked Prefill 本质上仍沿着因果前缀（causal prefix）按顺序增量推进计算；而当上下文由多个独立子任务组成时，[[AgentMesh-ATC26]] 进一步指出纯线性分块不足以消除掉队分支等待，需与 **Branch-Parallel Prefill（BPP）** 结合——先对各分支独立流式预填充，再在解码前通过不到 1 ms 的 RoPE 原地旋转完成位置重对齐（§4.3）。
3. **从「实例内私有参数」到「跨层控制变量」（OSDI 2026 演进）**：Hwang 让 chunk 受流水深度约束（调一次等 $D_p$ 轮），Strata 让它受 I/O 比值约束，LMETRIC 把它暴露为全局路由指标；Hwang 在可行域内取最小 chunk，也与 AgentMesh 的边际敏感度调块、TwinCache 的优先级层触发同向——**块大小应由下游约束反解**。MLSys 2026 把这条共识推广到「切分轴」：[[LayeredPrefill-MLSys26]] 让层组数由输入长度反解，[[LAPS-MLSys26]] 让队列边界由计算/访存分界点 $L_m$ 反解，[[BEAM-MLSys26]] 让 $(\text{chunk}, f)$ 由能耗与双 SLO 联合反解，[[PipelinedSharding-MLSys26]] 干脆把档位（=chunk size）预先查表。四者都是同一句话的不同投影：**调度参数不应该手调，而应由它对资源与 SLO 的约束式解出**。

### 设计分化与潜在张力
1. **单请求闭环流控 vs. 跨请求抢占干扰**：[[AgentMesh-ATC26]] 的 DES 假设消费端敏感度主要由当前块大小决定，从而将 $\delta_i \to 0$；但在 [[RPS-Serve-ATC26]] 的多租户共享池中，高优先级 `Sand` 会在 chunk 边界随时插入甚至抢占重型流式请求，使下游有效消费速率产生外部阶跃抖动。如何区分「自身块大小不当」与「被其他租户抢占」，是两者叠加时尚未解决的控制律张力。
2. **投机重叠的浪费边界**：[[TwinCache-ATC26]] 依赖绝大多数查询在前 3 层即收敛头部证据，从而掩盖重排延迟；但一旦低优先级层出现高分文档推翻已预填充前缀，不仅产生 `InvalidateErrorKVCache()` 的重算损失，在饱和负载下还可能放大队列排队抖动（[[TwinCache-ATC26]] §7 批判分析指出实际回滚率尚待实测量化）。相比之下，[[RPS-Serve-ATC26]] 仅在显存不足时被动触发重计算抢占，但在其评估中也同样观察到重计算对 `Rocks` 尾 TPOT 的负面影响（§4.2 图 11）。
3. **固定 / 动态 / 取消前向原子性 / 换轴四条路线（冲突）**：[[BatchGen-OSDI26]] 绕过 chunked prefill，用序列协程在模块边界 yield——不是「更好的 chunk」，而是取消「一次前向原子性」；而 [[LayeredPrefill-MLSys26]] 给出第四条：保留原子性但**换切分维度**。若协程运行时成熟，chunk 这一维可能整体消失；若 MoE 与长上下文成为主流，层轴会把 token 轴从主旋钮降为微调项；但在线服务仍需要 chunk 提供的确定性批大小与 KV 生命周期，因此短期内更可能是「层轴分大块 + token 轴分小块」的两级切分。第四条路线也自带一个新约束：层轴下每迭代必须有一个层组在做预填，这与 Prism 式「每步都有 prefill 在跑」的仲裁前提兼容，但对纯 decode 负载是空转。
4. **全局可见性 vs 局部最优**：LMETRIC 需要 P-token 全局可比，Hwang 的 chunk 却按本实例局部调优；实例为消气泡缩小 chunk 会抬高自身 P-token 而被路由抛弃——ATC 阶段尚未出现的「指标博弈」。

---

## 开放挑战

1. **多租户并发下的端到端联合调度**：[[AgentMesh-ATC26]] 聚焦单请求内部各边的速率平衡，[[RPS-Serve-ATC26]] 聚焦跨请求多队列优先调度；当集群同时承载 Agentic DAG、投机 RAG 与多模态请求时，如何在「单流自适应分块」与「跨流优先级抢占」之间建立联合稳态控制，仍待系统级建模。
2. **非 LLM 阶段对分块边界的「硬阻断」**：[[RPS-Serve-ATC26]] 揭示对于视觉编码占主导的 MLLM（如 Gemma-31B、InternVL-38B），视觉编码阶段本身无法直接套用 LLM token 级 Chunked Prefill，仍会形成粗粒度占用块（§2.2, §4.5）。如何在视觉编码、跨网络检索与 LLM Prefill 之间构建统一的细粒度可抢占/可流式抽象，是全栈服务系统的难点。
3. **投机/抢占重计算的显存卸载与成本感知**：无论 [[TwinCache-ATC26]] 的局部失效重算还是 [[RPS-Serve-ATC26]] 的 vLLM 重计算抢占，都在高算力压力下以额外 GPU FLOPs 换取 TTFT。结合选择性 KV 卸载（offloading）、部分前缀保留（prefix/position-independent attention）或动态关闭投机重叠（高负载降级策略）是极具价值的改进方向。
4. **跨实例的 chunk 协同**：在路由器可见的 P-token 与实例内最小 chunk 之间建立稳定不动点，避免「缩 chunk → P-token 升高 → 被迁走 → 队列变空 → chunk 放大」的振荡。
5. **非 token 阶段的分块化**：[[RPS-Serve-ATC26]] 指出视觉编码不可直接分块，[[Strata-OSDI26]] 指出 I/O kernel 与 prefill 争 SM，[[Wang-Hybrid-MoE-Serving-OSDI26]] 的长 prefill 直接切 DSLP——如何为视觉编码、KV 加载与 MoE all-to-all 建立统一的可分块/可让路抽象。
6. **切分轴之间缺少联合模型**：现在「token 轴」「层轴」「角色轴（长/短预填）」三个维度各自有自己的反解公式，但两两组合的效果只有零星证据——[[LayeredPrefill-MLSys26]] 正交叠加 token chunk 只是给出“可以叠加”的定性判断，[[LAPS-MLSys26]] 的 $L_m$ 分界点是否随层组数漂移完全未测，[[BEAM-MLSys26]] 的 $(\text{chunk}, f)$ 枚举也没有把层组数当自变量。一个统一形式——给定 SLO、（硬件、模型、负载）三元组，输出三个轴上的切分方案——目前不存在。
7. **chunk 边界作为故障与一致性边界仍是空白**：[[GhostServe-MLSys26]] 靠 chunk 大小固定而能捕获并重放编码/重构图，[[RaidServe-MLSys26]] 则在故障后按块重新分布 KV；如果未来的 chunk 是由能耗/SLO 在线解出的连续变量，CUDA Graph 捕获与检查点对齐都会失效。可变的 chunk 与可重放的执行图如何共存，是上述动态化路线的共性隐患。

---

## 相关页面

- [[AgentMesh-ATC26]] — 提出 DES 动态平衡流式分块预填充，打通工具与 Agent 间速率波动管道
- [[TwinCache-ATC26]] — 提出优先级分层重排与投机式分块预填充重叠及局部 KV 失效机制
- [[RPS-Serve-ATC26]] — 复用 vLLM Chunked Prefill 边界实现多模态请求的模态感知抢占与穿插调度
- [[Hwang-PipelineServing-OSDI26]] — 在 PP 流水线内把固定 chunk 变成预测式控制环
- [[LayeredPrefill-MLSys26]] — 用层组替代 token 分块，以切分轴换 MoE 权重重读
- [[LAPS-MLSys26]] — 在预填内部再切一刀：长/短双队列 + CUDA Graph 分桶
- [[BEAM-MLSys26]] — 把 chunk 与频率当作能耗与双 SLO 下的联合变量
- [[Strata-OSDI26]] — 以 loading_bound 把分块边界变为 I/O 配平单位
- [[vLLM]] / Sarathi-Serve / [[KV-Cache]] / Head-of-Line-Blocking
