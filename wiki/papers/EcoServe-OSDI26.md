---
type: paper
title: EcoServe：面向廉价以太网 GPU 集群的部分分离式 LLM 服务
full_title: "Efficient LLM Serving on Commodity GPU Clusters with Data-Reduced Cross-Instance Orchestration"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-du.pdf]]"
source_md: "[[osdi26-du.md]]"
tags: [llm-serving, prefill-decode-disaggregation, pipeline-parallelism, cluster-scheduling, goodput]
updated: 2026-11-30
---

# EcoServe：面向廉价以太网 GPU 集群的部分分离式 LLM 服务

> **原题**：Efficient LLM Serving on Commodity GPU Clusters with Data-Reduced Cross-Instance Orchestration

## 核心问题与洞察

集群级 LLM 服务按「Prefill 与 Decode 是否分离」划分为两类：**NoDG**（vLLM、Sarathi 式同实例共置）与 **FuDG**（DistServe 式节点内分离、Mooncake 式跨节点分离）（图 1）。论文的主张是这两类都不适配**商品化（commodity）GPU 集群**——即 PCIe 互联、10–25 Gbps 以太网/RoCE、无 NVLink 与 InfiniBand 的主流存量基础设施。NoDG 在单实例内交替执行两阶段，Prefill 会阻塞 Decode 导致 TPOT 抖动，Decode 批大小又难以累积到饱和 GPU 的规模（§2.4.1）；FuDG 虽消除干扰，但把成本转移到 KV cache 跨实例传输上。

作者给出的量化依据相当直接（表 3）：LLaMA-30B 在 8×A800 节点上做 Prefill 时的 KV cache 生成速率就需 **39 GB/s 出向带宽**，即至少 **400 Gbps** 网络才勉强满足，而这还是忽略 KV block 细粒度与拓扑复杂度的**理论下界**。这解释了为何 FuDG 在商品集群上会「带宽悬崖式」失效，也解释了论文的核心选择：**不搬运 KV cache**。

**核心洞察**（§3.1）：不需要在「实例内部署角色」这一维度上做分离，可以把分离**放到时间维度**上——同一实例在不同时隙扮演 Prefill 或 Decode 角色，KV cache 全程留在本地；再用**跨实例的循环错峰（rolling activation）**保证任意时刻至少有一个实例处于 Prefill 窗口，从而把 TTFT 拉回 SLO 之内。作者称之为**部分分离（PaDG, partially disaggregated）**策略，并强调真正的价值在于「实例内调度（何时执行 Prefill/Decode）」与「实例间调度（请求何时路由到何处）」必须**联合设计**，单看任一层都无法抬高 TTFT/TPOT/吞吐三角的上界。

支撑这一设计的两个观测：
1. **两个阶段的算术强度（AI）截然不同**（表 2）：Prefill 的 AI 依赖序列长度 S 与批大小 B、计算受限；Decode 只依赖 B 且需额外加载 KV cache、访存受限。因此 Prefill 批大小为 1 就能打满 GPU，Decode 却需要数百请求（§2.2）。
2. **Decode 可以「攒时间」**：现代服务前端是打字机式渲染，只要一个时间窗内产出足够 token 即可满足 TPOT，因此快于 TPOT 约束的 Decode 会累积**松弛时间（saved TPOT）**，可被后续 Prefill 打断消耗而不违约（§3.1.1）。这把「Prefill 打断 Decode」从违约行为变成了可预算的资源借贷。

## 核心设计

EcoServe 是三层调度架构（图 5）：**instance scheduler**（实例内 Prefill/Decode 协同与设备编排）、**macro-instance scheduler**（聚合多个实例状态、按剖析与 SLO 派发请求）、**overall scheduler**（按能力把请求分给各 macro instance）。**macro instance** 是系统的基本服务单元。实现上单机运行时用 [[vLLM]]，跨设备用 Ray 控制，实例状态通过 ZeroMQ 上报 macro-instance scheduler（§4）。

### 1. 时间维度分离 + 循环激活（§3.1）
PaDG 把 Prefill/Decode 角色映射到同一实例的不同时隙，每个阶段持续更久，从而降低阶段切换频率、缓解干扰，同时完全消除显式 KV cache 传输。代价是单实例在 Decode 窗口内无法立即接纳新请求，TTFT 会恶化——这正是 rolling activation 要解决的问题：多实例的 Prefill 窗口按循环错峰排布，从单个请求视角看总有一个实例正处于 Prefill，因而可被立即接纳。由于输出长度未知，实例必须持续向 macro-instance scheduler 上报解码进度与显存占用。

### 2. 自适应调度与约束检查（§3.3，算法 1）
Macro-instance scheduler 以 master–worker 方式与实例调度器协作，采用**循环遍历 + 亲和优先**的路由：先尝试把请求发给处理上一个请求的同一实例，若不满足约束再检查下一个。约束检查分三步：
- **TTFT 约束**：把当前 Prefill 窗口内所有待处理 Prefill（按剖析得到的长度-时延曲线预估）累加为 $t_{total}$，要求 $t_{total} \le S_{TTFT}$。
- **TPOT 约束**：仅统计切换前已存在的 Decode 请求，按 $L \times S_{TPOT} - (t_{now} - t_{first\_token})$ 逐请求计算 saved TPOT 并取均值，要求 $\text{mean}(saved\_tpot) \ge t_{total}$。
- **显存约束**：请求 KV 大小不得超过实例剩余显存。

值得注意的是作者刻意**不做长程预测**：松弛量在每次 Prefill–Decode 切换时局部累积、局部消耗，只在短解码区间内估算（§3.3）。这是一个降低对输出长度分布假设依赖的工程选择。

### 3. 有丝分裂式扩缩容（§3.4）
以 macro instance 为粒度扩容会因调度器成为瓶颈而失效，因此 EcoServe 引入**有丝分裂（mitosis）**：先在 macro instance 内增减实例，超过上界 $N_u$ 时分裂出新的 macro instance，低于下界 $N_l$ 时合并（图 7，示例 $N_l=3, N_u=6$）。触发信号是精心挑选的：
- **扩容信号 = TTFT SLO 达成率**：过载时请求因无实例满足约束而排队，TTFT 达成率先于 TPOT 崩落（公式 1）。
- **缩容信号 = saved TPOT**：合理区间设为 $[T_{TTFT}, T_{TTFT}\cdot\frac{n+1}{n}]$，其中 $\frac{n+1}{n}$ 反映「假如从 n 扩到 n+1 个实例，单实例解码负载的下降比例」；超出上界即判定为过配（公式 2）。
- **实例迁移**：设计可序列化的 proxy object（`InstanceHandler`，封装 entrypoint 与公共消息队列），用 pickle 序列化后跨进程转移句柄，使实例能在 macro instance 之间逻辑迁移而**不中断执行、不重初始化模型**（§3.4.3）。

## 关键证据

三套集群（§4.1）：主集群 8 节点 × 8×**L20-48GB**（PCIe，节点间 **10 Gbps 以太网**，共 64 卡）；次集群 2 节点 × 16×**A800-80GB**（PCIe，25 Gbps RoCE）；对照集群 2 节点 × 16×**H100-80GB**（NVLink + 8×400 Gbps IB）。模型为 Llama-30B（MHA）、CodeLlama2-34B / Qwen2-72B（GQA），BF16；数据集 Alpaca-gpt4（短入长出）、ShareGPT（均衡）、LongBench（长入短出），基准 SLO 为 (5 s, 100 ms)，并以 Poisson / Gamma 到达过程对照。基线全部对齐 vLLM 0.7.3。

- **端到端 goodput（摘要与图 8）**：在 32-GPU L20 以太网集群上服务 30B–70B 级模型，相对 vLLM、Sarathi、DistServe、Mooncake 分别提升 **1.96×、1.99×、2.51×、2.40×**。按 P90 达成率平均：对 NoDG 为 **2.01×**（vLLM）/ **1.87×**（Sarathi），对 FuDG 为 **3.43×**（DistServe）/ **3.41×**（Mooncake）（§4.2.1）。
- **高端互联上仍有优势**：H100 集群上 P90 相对 vLLM **1.34×**、Sarathi **1.25×**、DistServe **1.75×**、Mooncake **1.24×**（§4.2.1）。作者的解释颇为反直觉——H100 算力强、干扰小，且 SLO 相对宽松，PaDG 与 NoDG 的常规瓶颈都不暴露；Mooncake 在 CodeLlama2-34B 上甚至反超，但作者观察到 Prefill 实例仍间歇停顿、传输 buffer 迅速耗尽，说明负载不均依旧存在。
- **模型/集群/数据集三个维度的差异结构（§4.2.2–4.2.4）**：对 NoDG 提升 1.59×（30B）/1.83×（34B）/1.76×（72B），对 FuDG 则为 4.82×/2.15×/1.79×——Llama-30B 因 MHA 的 KV cache 最大而受传输拖累最重，GQA 模型与更大模型（KV/compute 比更低）缓解了 FuDG 的带宽压力。按集群对 FuDG 的增益为 L20 **2.45×**、A800 **4.21×**、H100 **1.50×**，作者归因于 **compute-to-bandwidth 比**：A800 相对 L20 算力提升 4× 以上而带宽仅 2.5×，网络因此成为更尖锐的瓶颈。按数据集对 NoDG 为 1.19×（Alpaca）/1.26×（ShareGPT）/2.72×（LongBench），对 FuDG 为 1.70×/4.00×/2.53×。
- **SLO 收紧的鲁棒性（§4.3，图 10，A800 + CodeLlama2-34B + ShareGPT）**：SLO 从 (5 s,100 ms) 收到最严的 (1 s,50 ms) 时，EcoServe P99 吞吐 42→**18 rps**（−57.1%），vLLM 16→6.4 rps（−60.0%），Sarathi 28→7.6 rps（−72.9%）；DistServe 与 Mooncake 仅降 26.9%/23.9%，但那是因为它们在宽松 SLO 下**已被传输与不均衡压住**，无从再降。
- **突发鲁棒性（§4.4，图 11）**：Gamma 到达 CV 从 1.2 升到 2.0，P99 吞吐退化 EcoServe **17.3%**、vLLM 19.5%、Sarathi 35.7%、DistServe 12.6%、Mooncake 17.1%；P50 几乎不受影响。
- **扩展性（§4.5）**：静态粗粒度上，从 1 实例（4 卡）扩到 4 实例（16 卡），CodeLlama2-34B 得到 **4.96×**、Qwen2-72B 得到 **5.47×** 的**超线性**加速——因为单实例时 PaDG 退化为 NoDG、干扰严重，加实例同时缓解了干扰并提高算术强度。动态细粒度实验中取 $N_l=6$、$N_u=11$，请求率 20→50 req/s、每 2 分钟一档，第 12 个实例处触发分裂为两个 6 实例的 macro instance，性能仅轻微抖动；对比之下，从 L20 本地盘重初始化一个 CodeLlama2-34B 实例需约 **3 分钟**（远程权重更久）。
- **流水线并行兼容性（§4.6，图 14）**：固定 TTFT SLO 5 s、TPOT 从 100 ms 放宽到 500 ms，比较 TP=2/PP=2 与 TP=4/PP=1，高 PP 配置在**更紧的 TPOT** 下即开始胜出，且 PP 吞吐平台显著高于 vLLM——这直接验证了「降低阶段切换频率能缓解 pipeline bubble」的论点（图 4）。
- **消融（§4.7，A800 + ShareGPT）**：将循环激活替换为随机选择实例，所有模型在更高 SLO 达成率下的差距被放大（因为高达成率下留给 Prefill 的松弛更少）；自适应调度优于把请求按 TTFT SLO 的 1/4、1/2、3/4、1/1 固定间隔路由的所有变体（图 16）。

此外，作者在 §3.2 提出一个易被忽视的度量问题：请求进入 Decode 前存在**阶段切换等待**（PaDG/NoDG 是他人 Prefill 的排队，FuDG 是 KV 传输），既有工作常把它排除在 TTFT 之外。EcoServe 把这段时间**计入 TTFT**，且 TPOT 从切换完成后才开始计时，因而其报告的 SLO 是**更严格的定义**。

## 隐含假设与批判性分析

1. **「saved TPOT 借贷」依赖前端缓冲与输出长度可观**：整个 TPOT 预算的前提是打字机式渲染允许窗口内 token 数达标即可（§3.1.1）。若下游是严格的逐 token 流式消费者（如实时语音、逐字上屏的低延迟交互），或前端不做缓冲，则 Decode 一旦被 Prefill 打断就是可见的卡顿；此时 PaDG 的可用松弛窗口会大幅收缩。论文未给出前端缓冲深度的敏感性分析。
2. **算法 1 的 TPOT 判据是均值而非尾部**：约束检查用 `mean_saved_tpot` 与 $t_{total}$ 比较（算法 1 第 14–15 行），而评估指标是 P90/P99 达成率。均值判据在请求间长度分布重尾时（如少量超长输出请求恰好是 saved TPOT 的贡献者）可能系统性高估可用松弛，尾部违约风险被平均掉。这与 EcoServe 在 P99 上优势小于 P90 的观察方向一致，但论文未做该归因。
3. **固定 SLO 与统一 Prefill/Decode 时隙长度的隐含耦合**：PaDG 要求每个阶段「持续更久」才有收益，而窗口长度又必须匹配 TTFT SLO；三个数据集的 SLO 只按应用设定、与模型规模无关（§4.1），这一设置使跨模型比较更干净，但也意味着论文未验证「同一集群内混合多种 SLO 等级负载」的场景——此时统一的循环错峰节律将难以同时满足全部请求类。
4. **对比基线存在实现层面的不对称**：作者明确提到 DistServe 原型缺乏维护（§4.2.1）、Mooncake 在 H100 上出现 Prefill 停顿且 buffer 不足。这些是真实的工程状态，但也意味着 3.43×/3.41× 这类 FuDG 增益不能完全归因于策略本身；作者自己在 H100 上给出 Mooncake 在 CodeLlama2-34B 反超的反例，算是坦诚。
5. **作者自述的边界（§5，表 5）**：NoDG 适合 7B/13B 小模型（干扰可忽略）；30B–130B 是 PaDG 的甜区；**超大模型或极紧 SLO 下 PaDG 也不够**，需叠加 chunked prefill 等轻量插件或干脆改用 FuDG + 专用硬件。这条自述比多数系统论文的「我们全面更优」更克制，但也说明 PaDG 的适用面被夹在中间一段。
6. **一个未被讨论的对照维度**：EcoServe 的 macro instance 内不做前缀缓存亲和性路由，路由策略是「循环遍历 + 上请求亲和」。在系统提示词高度共享的多轮对话负载下，[[Prefix-Caching]] 命中带来的 Prefill 缩短会与 saved TPOT 预算交互，可能进一步扩大收益，也可能因实例频繁轮换而落空；论文未评估。

## 关联脉络

- **策略三角对照**：NoDG 代表 [[vLLM]]（分离批处理 + Prefill 优先）与 [[Sarathi-Serve]]（混合批处理 + decode 优先 + [[Chunked-Prefill]]）；FuDG 代表 [[DistServe]]（节点内分离）与 [[Mooncake]]（跨节点 + 集中式 KV 池）。EcoServe 的 PaDG 在三者之间占据「不搬 KV、但分时隔离」的位置。
- **负载不均问题**：Adrenaline 指出 FuDG 的计算/显存双重不均衡并重排 Prefill/Decode 计算；EcoServe 通过实例级（而非两类实例）扩缩容从结构上回避该问题（表 5）。
- **并行度选择**：与 [[Model-Parallelism]] 中的 PP vs TP 权衡直接相关——EcoServe 论证 PaDG 低切换频率使 PP 的 bubble 代价下降，而「最小化数据移动」也降低 PCIe 上 TP 集合通信的争用，这对商品节点（无 NVLink）尤为关键。
- **同批次相关工作**：[[DirectKV-OSDI26]] 与 [[ECHO-OSDI26]] 走的是相反路线——承认 KV 需要跨层/跨实例搬运，转而把 offload/prefetch 的搬运代价压到零拷贝或无损预取；[[Strata-OSDI26]] 与 [[Prism-OSDI26]] 则在多实例场景下重排上下文缓存与显存占用。EcoServe 的立场可作为这些工作的「反题」：如果集群网络足够差，正确做法是**不搬**。
- **上游依赖**：[[SGLang]]/vLLM 生态中的 PagedAttention 式 KV 分块管理是 EcoServe 显存约束检查的前提。
