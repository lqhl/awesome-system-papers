---
type: paper
title: Stream2LLM：重叠上下文流式到达与预填充以降低首字延迟
full_title: "Stream2LLM: Overlap Context Streaming and Prefill for Reduced Time-to-First-Token"
venue: MLSys
year: 2026
source_pdf: "[[02522a2b2726fb0a03bb19f2d8d9524d.pdf]]"
source_md: "[[02522a2b2726fb0a03bb19f2d8d9524d.md]]"
tags: [llm-serving, kv-cache, preemption, request-scheduling, rag, anns, prefill]
updated: 2026-11-30
---

# Stream2LLM：重叠上下文流式到达与预填充以降低首字延迟

> **原题**：Stream2LLM: Overlap Context Streaming and Prefill for Reduced Time-to-First-Token

## 核心问题与洞察

上下文检索本身就要花时间：网页抓取含网络往返、DNS、抓取与解析，单文档典型 200 ms 到数秒；DiskANN 这类磁盘型 ANNS 每步遍历都要读盘，检索延迟 100 ms 到数秒。传统路径是把检索做完再 prefill，于是 `TTFT = T_retrieve + T_prefill + T_decode-first`，而 `T_retrieve` 通常占主导——这段时间 GPU 完全空转。另一条路是不等上下文就开始算，代价是答案质量。

已有的流式方案把检索与推理重叠起来，但都停在单请求：PipeRAG 做渐进累积（append mode），AquaPipe 做迭代精化（update mode），两者都在 B=1 下评测，且 PipeRAG 面向带 cross-attention 的 encoder-decoder，与今天主流的因果自注意力模型架构上不兼容。**多租户**一进来，问题性质就变了：每个流式请求都在为自己的增长中 prompt 持有 KV 块，GPU 显存成为被争抢的资源，显存耗尽时必须抢占请求（换出到 CPU 或直接丢弃重算），而调度又必须随「哪一路刚收到新 chunk」实时改判。

以 Llama-3.1-8B 为例（L=32、d=4096、h=32、h_kv=8），32K 上下文在 FP16 下单请求 KV cache 就是约 1.3 GB；B 个并发请求就是 B 倍，内存成为首要瓶颈。

作者的洞察有两条。第一，**两种检索模式的差别落在「序列是怎样演化的」上**：网爬是追加，ANNS 是替换（`[d1,d2,q]` 变成 `[d1',d2,q]`），而替换模式下「哪些 KV 块还有效」可以用最长公共前缀（LCP）判定，于是两种模式能被同一套失效机制覆盖。第二，**调度决策与资源获取必须分开**：单体调度循环里，「内存满了就抢占」是硬编码的，它会与策略自己的优先级判断冲突，也让「先失效还是先分配」这类顺序问题无解。把两者拆成两阶段，抢占就自然服从优先级顺序，且成本模型可以插在中间。

## 核心设计

### 1. 两阶段调度（§4.1）

- **阶段一：优先级排序 + 可行性分析**。调度算法算出所有未完成请求的优先级序，再按当前 token 预算与预估块需求判断哪些「理论上」能调度。**这一阶段不做任何分配、不改请求状态**，放不下的请求进入 not_scheduled 列表并按优先级保序。
- **阶段二：资源获取 + 自适应抢占**。逐个为阶段一选中的请求分配 GPU 块；分配失败就从 not_scheduled 列表按优先级挑抢占候选，再用 §4.3 的成本模型决定重算还是换出。因为分配被推迟，调度器可以在真正提交抢占前套用成本或多目标启发式。

请求生命周期由此分成 waiting / running / finished 三队列：重算型抢占把 token 进度清零，换出型把 KV 块搬到 CPU 保留状态。

### 2. LCP 缓存失效（§4.2）

收到新 prompt chunk 时，计算新旧 token 序列的 LCP，只失效 LCP 之后的块，把 `num_computed_tokens` 设为 LCP 长度，迫使系统只重算变化部分。例：`[d1,d2,q,o1,o2]` 变成 `[d1,d2',q,o1,o2]` 时 LCP 只有 `[d1]`，失效 1 号 token 之后的全部块。与抢占的交互需要小心排序：被换出的请求收到更新时，先在 CPU 侧从 LCP 往后失效并释放这些 CPU 块；恢复时先把 LCP 之前的块换回 GPU，再从 LCP 往后重算。这样既不会漏掉已失效的块，也不会把「马上要换回来的块」提前释放。

论文也直说 LCP 的适用边界：**当更新是追加或替换后缀时最优，当更新频繁或影响到靠前的 token 时收益锐减**。

### 3. 成本驱动的抢占（§4.3）

离线在每类目标平台上标定两个延迟函数：

- **重算延迟** `recomp(T)`：按 token 数预测 prefill 时间，在 A40、H100、H200 上测 1K–128K token 的分段线性拟合（分段是为了刻画显存带宽饱和）。
- **换出延迟** `swap(C)`：按块数预测 GPU-CPU 传输时间，以 2 MB 块（Llama-3.1-8B、块大小 16 token）实测，计入 PCIe 带宽约束；有 NVLink 时换出成本相应更低。

抢占时比较 `C_recomp(r)` 与 `2·C_swap(r)`（双向传输），取预测延迟更低者。成本函数是硬件相关的（H100 上 50 ms 的重算在 A40 上可能是 200 ms），论文说明当前实现用空载系统的静态 profile，函数本身可在线更新。

### 4. 四种调度策略（§4.4）

- **DEFAULT vLLM**：等待队列按到达时间 FIFO，运行队列保持现有顺序，显存耗尽时 LIFO 抢占最后一个，被抢占者插回等待队列最前。它同时忽略「chunk 何时到」和「序列是否被更新」。
- **FCFS**：分两层——输入已完整的请求按到达序调度，仍在收 chunk 的请求机会式调度；逆调度序抢占。
- **MCPS**（Most Chunks Processed）：按 `num_computed_tokens` 降序，抢占计算量最少的。append mode 下合理，update mode 下致命：序列被更新且 LCP 很短时进度清零，一个刚算了很多 token 的请求瞬间掉到最低优先级。
- **LCAS**（Last Chunk Arrival）：两层结构 + 两层内部都按「最近 chunk 到达时间」降序，抢占到达时间最早的。新 chunk 一到就提到最高优先级，趁上下文还热立刻处理；代价是到达稀疏的请求可能被无限期推迟（论文承认有饥饿风险）。

### 5. 实现与接口（§5）

在 vLLM v1 引擎上改核心调度器，并给 KV 管理器加 GPU/CPU 双块池。对外新增 `EngineCoreRequest` 三个标志：`is_streaming_prompt`（输入未完整）、`is_streaming_prompt_finished`（流结束）、`is_prompt_update`（切换 append/update 模式）；驱动侧提供 `new_stream` / `append` / `update`。调度算法通过 `SCHEDULER_TYPE` 环境变量在 DEFAULT_VLLM / FCFS / MCPS / LCAS 间切换。事件追踪记录 QUEUED、SCHEDULED、KV_ON_GPU、PREEMPTED_SWAP、PREEMPTED_RECOMPUTE、FINISHED 以支持延迟分析。

## 关键证据

测试床 H200（141 GB）与 H100（80 GB），模型 Llama-3.1-8B-Instruct，TP=2，显存利用目标 80%，每调度步 token 预算 2048–8192。所有实验只针对 prefill-decode 分离部署中的 prefill 实例，不测 TPOT。两条 trace：

- **update mode**：FineWeb-edu 语料（索引 372 GB、向量 279 GB）+ SQuAD 查询，e5-base-v2 编码，DiskANN 建 L2 索引，beam width W=8、list size L=10000（用大 L 换召回率，从而制造出目标的高延迟 I/O 场景），并实现 AquaPipe 的 recall 感知预取。
- **append mode**：crawl4ai 抓取，深度 2，BM25 过滤，查询来自 SimpleQA（4,327 条事实性问题）。

chunk 到达特征：ANNS 中位 4 个 chunk、中位间隔 37 ms（100% 在 1 s 内）；爬虫中位 8 个 chunk、中位间隔 701 ms（P95 3.1 s，尾部超过 10 s），相差 19 倍。

- **append mode 的 TTFT**：QPS 0.5–1.0 时流式中位延迟比非流式快 3.9–4.3×；QPS 4.0 时快 **10.8–11.0×**。这就是摘要里「up to 11×」的出处——它对应最高负载点，而不是全区间。
- **调度器分化只在「页到达率接近 prefill 率」时出现**：QPS 2 时 FCFS 相对默认流式基线 P95 快 1.44×、LCAS 1.32×，而 MCPS 退化到 0.73×（因为它把刚拿到新内容的请求降级）；QPS 4.0 时 FCFS 3.16×、LCAS 2.64×，MCPS 0.71×。QPS 4.0 之后 GPU 利用率饱和、排队主导，所有方案收敛。
- **update mode 的 TTFT**：QPS 1.0 时所有流式调度器紧密收敛在 P95 比非流式快 2.49–2.63×；QPS 2.0 时分化，FCFS 2.26×、LCAS 1.81×、MCPS 1.53×（P95），三者在 P50 都保持 1.30–1.42× 优势。所有负载下都有超过 10% 的请求累计失效超过 10,000 token。
- **吞吐不受影响**：trace 完成时间在所有调度器间差异在约 1% 以内（附录图 11），即延迟收益没有换来吞吐损失。
- **内存压力下尾部会崩**：把 chunk 延迟乘 10×（爬虫）/ 30×（ANNS）以打满 KV 池后，默认流式调度在 P99 掉到 **0.71×（爬虫）/ 0.19×（ANNS）**，即流式但调度不当比完全不流式更差；FCFS 在爬虫上 P99 达 10.03×（仅重算）/ 6.69×（仅换出）/ 8.62×（成本驱动），LCAS 为 9.23× / 4.80× / 9.14×；ANNS 上 FCFS 为 1.84× / 1.26× / 2.04×。
- **抢占统计**：爬虫 779–12,564 次，成本驱动策略把 17–21% 判给换出、79–83% 判给重算；ANNS 只有 35–385 次，且成本驱动 98–100% 选重算——正是 update mode 下「失效后有效 KV 变小，重算更便宜」的直接证据。
- **调度开销**：50 个并发请求时排序 15–16 µs（FCFS/LCAS）、12–13 µs（MCPS）；500 请求时 P99 仍低于 165 µs。离线 profile 每 GPU 配置约 5 分钟，存成 JSON，无运行时开销。

## 隐含假设与批判性分析

1. **只测 prefill 实例，TTFT 之外的延迟全被排除在结论外**。论文明确把 TPOT 交给 decode 实例、不评测，也不计 prefill 到 decode 的 KV 传输。而流式方法恰恰会让 KV cache 的产生时间变得碎片化——prefill 实例在多个 chunk 之间反复改写同一请求的 KV，这会改变向 decode 实例传输的时序与批量机会。说「不牺牲吞吐」时用的是 trace 完成时间，那个指标覆盖不到跨实例的 KV 搬运成本。
2. **内存压力是人为制造的，且压力强度由一个自造公式决定**。为了让 H200 上 80% 显存被占满，作者把 chunk 延迟乘 10×（爬虫）与 30×（ANNS），乘数定义为 `总 KV token 容量 / 平均每查询 token × 平均查询时长 × QPS`。也就是说最惊悚的那批数字（0.19×、10.03×）来自「把间隔拉长 10 到 30 倍」这个假设，真实系统在同等 QPS 下是否会出现这种压力、压在哪个区间，论文没有独立证据。
3. **成本模型是空载系统上的静态 profile**。§4.3 自己写明当前实现用 idle-system 基准得到的静态曲线，虽然声称可在线更新。抢占决策的正确性完全建立在 `C_recomp` 与 `2·C_swap` 的可比性上；在并发抢占、PCIe 带宽被争用、CPU 侧也被其他容器占用时，这两条曲线的相对关系会翻转，而这正是抢占最频繁的时刻。
4. **update mode 下「流式」的收益基本不来自缓存复用**。成本驱动策略在 ANNS 上 98–100% 选重算，且超过 10% 的请求在每个负载点都失效上万 token——说明 LCP 机制在迭代精化负载上几乎只在做「少算一点」，主要收益来自检索与 prefill 的时间重叠。论文摘要把「LCP 缓存失效」与「两阶段调度」并列为贡献，但实验数据并不支持在 update mode 上把功劳分给 LCP。
5. **调度器比较与 trace 的到达统计强耦合，且不测公平性**。LCAS 的优势直接来自「按最近 chunk 到达时间排序」，而爬虫 trace 的到达是时间上成簇的（中位间隔 701 ms 但 P95 3.1 s），成簇越明显这种策略越占优；论文也承认它对到达稀疏的请求有饥饿风险。全文没有报告任何公平性指标（如各请求等待时间的分布或最差请求延迟），也没有 SLO 达标率——只有 TTFT 分位数与完成时间。
6. **只有一个模型、一种并行度、两种负载**。全部主实验是 Llama-3.1-8B-Instruct + TP=2；MoE、长上下文模型、以及 decode 侧真正成为瓶颈的场景都未覆盖。B=1 之外的扩展性（并发数从几十到几百）也没有单独扫。考虑到这四类调度策略在多模型混合流量下的表现可能完全不同（尤其 MCPS 依赖「进度单调」这一假设，MoE 下 token 计算成本本身就不均匀），结论的外推范围有限。

## 关联脉络

- **对 [[Prefix-Caching]] 的一次语义扩展**：传统前缀缓存假设请求到达后 prompt 固定不变，这里把「prompt 在整个生命周期内可变」变成一等公民，并给出可计算的失效粒度（LCP + 块）。相比 [[Cache-Eviction]] 里淘汰「哪些块留着」，这里回答的是更基础的问题——「哪些块还有效」。
- **与 [[ANNS]] 的系统级耦合**：检索质量参数（DiskANN 的 list size L、beam width W）直接决定了检索延迟分布，也决定了流式收益的上限。论文把 L=10000 当作制造高延迟的手段，反过来说明：检索侧一调快，Stream2LLM 的收益空间就被压缩。这与同批次 [[Terminus-MLSys26]] 的方向正好相反——后者用排名感知的提前终止把图检索的读盘砍掉。
- **[[Disaggregated-Serving]] 约束下的产物**：正因为把 prefill 与 decode 分开，prefill 实例才会把「检索在等」的空转看得如此致命，也才能只优化 TTFT 而不担心 TPOT。换回聚合式部署，这套调度需要重做——那时抢占会同时影响 TTFT 与 TBT，两阶段划分的必要性反而更强。
- **同批次可对读**：[[TELERAG-MLSys26]] 同样用「检索与生成重叠」来压延迟，区别是它在检索侧做前瞻预取，Stream2LLM 在服务侧做流式接纳与抢占，两者可叠加；[[SpanQuery-MLSys26]] 从接口层声明片段的顺序自由，正好可以替代这里靠 LCP 猜测「哪些部分还有效」的启发式；[[ContextPilot-MLSys26]] 的长上下文 KV 复用与本篇的 append/update 失效机制在同一个问题上给出两种答案——前者做去重对齐，后者做前缀截断。
- **与 [[vLLM]] 生态的关系**：改动落在 vLLM v1 引擎的 scheduler 与 KV 管理器上，公开 artifact 是 vLLM 0.8.1 的修改版（MIT，含 pre-computed run logs 与 trace，artifact-only 路径约 5 分钟可复现图表）。这种「在主流引擎上小改并公开数据」的形态，与 [[SGLang]] 侧另起 DSL 的路线不同，可移植性更好但受限于 vLLM 的抽象。
