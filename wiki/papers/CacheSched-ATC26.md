---
type: paper
title: CacheSched：面向分级前缀缓存的高效 LLM 请求调度系统
full_title: "CacheSched: Efficient LLM Request Scheduling for Hierarchical Prefix Caching"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857048.pdf]]"
source_md: "[[3828523.3857048.md]]"
tags: [llm-serving, prefix-caching, kv-cache, request-scheduling, hierarchical-caching]
updated: 2026-11-29
---

# CacheSched：面向分级前缀缓存的高效 LLM 请求调度系统

> **原题**：CacheSched: Efficient LLM Request Scheduling for Hierarchical Prefix Caching

## 核心问题与洞察

在多轮对话与 Agent 等有状态（stateful）LLM 应用中，前缀缓存（prefix caching）通过复用共享前缀的 KV cache 来消除重复的 prefill 计算。由于单 token KV cache 占用极大（如 Llama-3.1-70B 在 bfloat16 下约 320 KB/token），现代推理引擎普遍构建了跨越 **GPU 显存**与**主机 DRAM** 的分级前缀缓存（如 SGLang HiCache、LMCache），将较冷的前缀卸载至主机内存并在需要时加载回 GPU（§1、§2.1）。

然而，当服务扩展到多 worker 集群时，现有的路由与单机调度在分级缓存下存在两重严重低效（§2.2–§2.3）：
1. **集群级路由忽视存储层级异构性与传输拥塞**：以 Preble、SGLang Router 为代表的路由器贪心地追求**最长前缀匹配（longest prefix match）**，将 GPU 显存命中与需要通过慢速 PCIe 从主机 DRAM 加载的命中同等对待（图 2）。同时，多轮会话的请求不断被粘性路由到同一 worker，导致少数节点过载、集群尾延迟恶化。
2. **Worker 级全量预取引发 GPU 流水线停顿**：现有引擎（如 SGLang + HiCache）在 GPU 执行当前批次时异步从主机 DRAM 加载下一批次所需的全部匹配前缀。由于 PCIe DMA 传输不可抢占且前缀长度波动大，一旦传输耗时超出当前计算窗口，GPU 就会被迫空等（图 3）。实测中此类停顿占 SGLang GPU prefill 计算时间的 **9.8%–27.4%**（§2.3、§5.4.1）。

**核心洞察**：尽管自回归解码的输出长度不可预测，但 Transformer 计算图结构高度确定，给定批次构成与模型配置后，GPU 的**批次执行时间**与主机 DRAM 的 **PCIe 传输时间**均具有高度可预测性（§2.4）。只要基于实测有效硬件带宽（而非厂商标称峰值）建立轻量级解析性能模型，即可在集群路由与单机批构造两个层面协同开展成本感知调度：路由层将目标从“最大化匹配长度”转为“最小化预测 prefill 成本并兼顾负载均衡”，单机层则将当前计算窗口作为严格传输预算，动态切分“加载”与“重计算”。

## 核心设计

CacheSched 构建于 SGLang 之上，围绕一个共享的解析性能模型（§3.2），协同集成集群级的 **CacheSched Router**（§3.4）与单机级的 **CacheSched Worker**（§3.3），形成连续状态反馈闭环（§3.1、图 4）。

### 1. 轻量级 LLM 推理与加载性能模型（§3.2、表 1）
模型分别刻画计算受限的 prefill、访存受限的 decode 以及主机到 GPU 的缓存加载时间，每个新模型/GPU/TP 配置需约 10 分钟离线剖析以获取有效参数（§3.2.2）：
- **Prefill 执行时间（§3.2.1、图 5）**：在总长 $L_{seq}$ 与未缓存 token 数 $L_{uncached}$ 下，忽略因果注意力的二次修正项 $u^2/2$，将其简化为基于离线剖析分摊单 token 延迟 $\tau(L_{seq})$ 的线性式（式 2）：
  $$T_{prefill} = \tau(L_{seq}) \times L_{uncached}$$
- **Decode 迭代时间（§3.2.1、图 6）**：读取全部模型权重 $P_{model}$ 与批内总 KV cache（$\Sigma L_{seq} \times M_{KV}$），由**实测有效显存带宽** $BW_{GPU\_MEM}$ 决定（式 3）：
  $$T_{decode} = \frac{P_{model} + \Sigma L_{seq} \times M_{KV}}{BW_{GPU\_MEM}}$$
  使用实测有效带宽（显著低于硬件标称峰值）能够隐式吸收 kernel 启动、attention 非连续访存以及张量并行（TP）中 all-reduce 通信等开销；对于 Chunked Prefill 混合批次，则直接将 prefill 计算分量与 decode 访存分量叠加估算。
- **主机前缀加载时间（§3.2.2、图 7）**：以实测有效 PCIe 传输速率 $BW_{load}$ 计入分页 KV 碎片传输与 kernel 启动开销，估算加载尺寸为 $S_{prefix}$ 的缓存耗时 $T_{load} = S_{prefix} / BW_{load}$（式 4）。

### 2. Worker 级批匹配前缀缓存复用（Batch-Matching，§3.3、算法 1）
为消除非抢占式 DMA 造成的 GPU 停顿，CacheSched 放弃“有缓存就全量加载”的策略，改为在计算窗口内做动态部分加载：
- **计算窗口即传输预算**：在构造下一个 prefill 批次时，先用性能模型预测当前正在 GPU 上运行批次的执行时间 $T_{budget}$，由此折算出本轮可异步加载的最大主机前缀 token 数（式 5）：
  $$L_{load} = \frac{T_{budget} \times BW_{load}}{M_{KV}}$$
  若匹配的主机侧前缀超出 $L_{load}$，则**超出部分放弃加载、交由 GPU 直接重计算**。设计上倾向于允许对 $T_{budget}$ 做适度高估（§3.3），以充分利用实际计算重叠窗口，未被完全掩盖的少量余量还可通过逐层异步加载部分隐藏。
- **贪心批构造与防饥饿（算法 1、图 8）**：将等待队列 $W$ 中的请求按可用缓存长度降序排列（主机加载部分受剩余 $L_{load}$ 截断，并按排队时长线性提升长等待请求优先级）。调度器迭代挑选请求入批并实时扣减剩余 $L_{load}$、重排队列，直到触及请求数、chunk token 上限或显存上限。

### 3. 集群级异构自适应请求路由（§3.4、算法 2）
CacheSched Router 将路由决策从“最长前缀”转向“最小预测 prefill 延迟”，同时解决冷热存储差异与热点不均：
- **可调阈值候选池与负载均衡（§3.4.1、算法 2）**：剔除过载 worker 后，计算每个 worker $w_i$ 上的预测 prefill 成本 $cost_i$（综合未缓存重计算开销、主机加载传输代价与当前传输拥塞），并筛选满足 $cost_i \le \theta \times min\_prefill\_cost$ 的候选池，从中选择队列负载最轻的 worker。实验统一取 $\theta = 1.1$（在表 3 轨迹回放中，$\theta$ 在 1.05–1.5 间变化仅影响约 1% 的落点，而退化为 $\theta = 1.0$ 会改变约 10%）。
- **两级分层路由框架（§3.4.2、图 9）**：
  - **节点间路由（Inter-node）**：构建于 SGLang Router 之上，依赖 worker 周期上报的轻量历史缓存快照，仅以未缓存 token 数近似 prefill 成本，避免跨节点实时探测带来的数毫秒网络与同步开销。
  - **节点内路由（Intra-node）**：实现于 SGLang 的 DP（data parallel）控制器中，利用高速节点内 CPU 互连执行实时缓存状态探测，精细区分前缀位于 GPU 显存还是主机 DRAM；若目标 worker 的主机传输通道已满载，则将主机加载成本等价计为全量重计算（图 9），从而绕开传输拥塞节点。

## 关键证据

作者基于 **SGLang v0.4.5**（`57f99608`，含 RadixAttention 与 HiCache）及 SGLang Router 实现了 CacheSched（§4），在 L40S、A100 与 64 卡 A10G 集群上围绕 1s TTFT SLO 进行了系统评估（§5）：

| 评估维度 | 实验配置与对比基线 | 关键量化结果 | 出处 |
| :--- | :--- | :--- | :--- |
| **单节点 PCIe 吞吐** | 8× L40S 48GB（PCIe 4.0），Llama-3.1-8B 与 DeepSeek-R1-Distill-Qwen-14B；1s TTFT SLO | SGLang 多轮基准（W1）比 SGLang 快最高 **2.58×**、比 vLLM Production Stack 快最高 **3.16×**；ShareGPT4（W2）分别快最高 **1.26×** 与 **2.55×**，同等吞吐下 TBT 无退化 | §5.2、表 2、图 10–11 |
| **A100 泛化与 Goodput** | 8× A100 80GB（NVLink），多轮对话基准；TTFT≤1s，TBT≤30ms（Llama）/ 60ms（Mixtral-8x7B, TP=2），90% 联合 SLO | Llama 吞吐 **28.03 req/s**（SGLang 10.72 的 **2.61×**，Preble 7.63 的 **3.67×**），Goodput **16.90 req/s**（SGLang 的 **2.67×**，Preble 的 **4.30×**）；Mixtral 吞吐 **2.53×**、Goodput **2.70×**（vs. SGLang） | §5.3.1、表 3 |
| **性能模型误差** | 8× A100 上 Llama-3.1-8B 真实硬件误差 | 单步 decode 预测 P90 绝对误差 **6.3 ms**（占中位 prefill 批时间 8.3%，且略偏高估）；Chunked Prefill 混合迭代 P90 相对误差 **15.9%**；常规竞争下加载耗时 P90 相对误差 **< 20%** | §5.3.1 |
| **多节点扩展性** | 64× A10G 24GB（8 节点），Llama-3.1-8B 多轮基准；对比 SGLang 及“节点间 SGLang Router + 节点内 CacheSched”混合方案 | 1s TTFT SLO 下吞吐比 SGLang 提升 **2.17×**，比混合方案提升 **1.90×**；基于轨迹的模拟器推演至 256 GPU 时达到理想线性扩展（8 卡基准）的 **89%** | §5.3.2、图 12–13 |
| **组件消融与 GPU 停顿** | 依次在 SGLang 上叠加 Batch-Matching 与 CacheSched Router（8×A100 Llama / Mixtral 与 64×A10G Llama） | 仅 Batch-Matching 获 **1.31× / 1.32× / 1.14×**，叠加 Router 后达 **2.67× / 2.70× / 2.17×**（Router 贡献总提升的约 81%–88%）；Batch-Matching 消除了 SGLang+HiCache 下占 prefill 计算 **9.8%–27.4%** 的传输停顿 | §5.4.1、图 14 |
| **调度开销与偏斜鲁棒性** | 路由路径时延测量；对话轮次标准差 $\sigma \in [0, 8]$ 敏感性测试 | 缓存探测均值约 **4 ms**（中位 **3 ms**），端到端路由调度中位约 **5 ms**；$\sigma$ 增至 8 时性能无退化，超过 **90%** 请求命中缓存潜力 top-1 worker（least-load 基线仅 34%–48%） | §5.4.2–§5.4.3、图 15 |

## 隐含假设与批判性分析

1. **主要收益来自路由器而非单机批匹配**：消融实验（§5.4.1、图 14）非常坦诚地揭示，CacheSched Router 贡献了总性能提升的约 **81%–88%**，而单机 Batch-Matching 仅带来 1.14×–1.32× 的增量。这意味着在节点内路由已绕开传输拥塞实例、工作负载缓存局部性较高时，单机传输停顿本身已被大幅缓解；两者的价值在于“路由避免把请求送往传输受阻节点，worker 保证单机计算窗口不被偶发长传输拖垮”。
2. **仅针对 PD 共置（Colocated）部署评估，未覆盖分布式 KV 池化与 EP**：实验均关闭了 Prefill-Decode 分离（§5.1），虽然作者在 §6 论证性能模型与批匹配可直接迁移至 PD 分离的 prefill 池，但未提供实际数据验证；同时，对于跨节点**专家并行（Expert Parallelism, EP）**，由于需要全专家跨节点同步构建 FFN 批处理，与 CacheSched 独立为单请求分配 worker 的路由假设冲突（§6）。
3. **假设标准稠密 MHA 与稳定的 PCIe/显存竞争环境**：Chunked Prefill 下未显式建模同一迭代内 prefill 与 decode 的微架构资源竞争，导致混合迭代的 P90 预测相对误差达 15.9%（§3.2.1、§5.3.1）；此外，随着 **Sparse Attention** 与 **Linear Attention**（如 §6 所述）大幅压低 prefill 的访存计算比、削弱主机传输瓶颈，批匹配动态重计算的收益空间也将随之收窄。
4. **节点间依赖周期快照的扩展折损与剖析成本**：多节点扩展至 256 GPU 时与理想线性扩展存在约 11% 的差距（89%，§5.3.2），根源正是节点间路由器无法承受跨节点实时探测、只能依赖周期性历史快照（§3.4.2）。此外，系统对每个新模型、GPU 型号及 TP 组合均需约 10 分钟的离线剖析来标定有效带宽参数，在频繁扩缩容或异构 GPU 混布集群中存在一定的运维适配成本。

## 关联脉络

- **核心技术概念**：[[Prefix-Caching]]、[[KV-Cache]]、[[Hierarchical-Caching]]、[[Request-Scheduling]]
- **核心关联系统/框架**：[[SGLang]]（CacheSched 直接基于 SGLang v0.4.5 及其 RadixAttention、HiCache 与 SGLang Router 构建）、[[vLLM]]（及 vLLM Production Stack / LMCache）、[[Preble]]
- **技术脉络对比**：不同于 [[Preble]] 仅在“缓存命中 token 多于未命中”与“最轻负载”间做二元抉择（忽略了 GPU 与主机 DRAM 的层级代价差异，§5.3.1），也不同于 [[HCache]] 与 [[Pensieve]] 依赖静态离线硬件切分或固定缓存驻留规则决定恢复路径（§7），CacheSched 将基于实测有效带宽的性能模型同时贯通集群路由与单机批构造，在每轮批次执行窗口内动态权衡“PCIe 加载”与“GPU 重计算”，并与 [[Llumnix]] 的运行时迁移形成“事前成本感知放置 + 批内预算重计算”的互补。
