---
type: paper
title: BatchLLM：全局前缀共享与吞吐导向 token 批处理的大批次 LLM 推理
full_title: "BatchLLM: Optimizing Large Batched LLM Inference with Global Prefix Sharing and Throughput-oriented Token Batching"
venue: MLSys
year: 2026
source_pdf: "[[a97da629b098b75c294dffdc3e463904.pdf]]"
source_md: "[[a97da629b098b75c294dffdc3e463904.md]]"
tags: [llm-serving, prefix-caching, kv-cache, chunked-prefill, token-batching, attention-kernel]
updated: 2026-11-30
---

# BatchLLM：全局前缀共享与吞吐导向 token 批处理的大批次 LLM 推理

> **原题**：BatchLLM: Optimizing Large Batched LLM Inference with Global Prefix Sharing and Throughput-oriented Token Batching

## 核心问题与洞察

目标场景是搜索引擎摘要生成、广告、推荐这类**大批次甚至离线**的信息处理任务：指标是吞吐而非延迟，且不同 prompt 会共享同一段内容（例如同一个网页文档），因此天然存在前缀共享（§1、§3.1）。

现有引擎（vLLM、SGLang）是按流式在线服务设计的，有三处不匹配（§3.2）：

1. **前缀复用靠隐式 LRU 缓存**。运行时哈希匹配 + LRU 淘汰，只看历史请求、不看当前这一大批的全局构成，即将复用的 KV block 会被提前踢掉，没用的 block 反而长期占着。作者用一份产业数据集分析：按数据集本身算出的最优 token 节省比是 58.1%，而 vLLM 的隐式前缀缓存只做到 35.8%。
2. **调度与 token 批处理没有利用"整批已知"这个信息**。请求按到达顺序处理，共享同一前缀的请求不会被聚在一起，前缀 KV 的生命周期被拉长、显存压力更大；同时解码 token 无法与后续 prefill chunk 混批，图 2 显示大量迭代出现 token 数不足的"低谷"。另一个限流器是**请求数阈值**：vLLM 默认把每个 token-batch 的请求数卡在 256，一个解码主导的批次凑满 256 个请求时 token 总数还很小，即使显存富余也塞不进 prefill chunk。
3. **前缀共享 attention 被拆成多个 kernel**：前缀部分走 MatMul、非共享部分走向量-矩阵乘，各自一个 kernel，每多一层前缀再加两个（partial attention + reduction）。多个 kernel 既放大尾效应，又增加启动开销。

**关键洞察**：批次的 prompt 特征在处理前就是已知的。既然不需要为公平性和在线延迟让步，前缀就可以**显式识别、显式复用**，请求也可以**提前重排**去凑更大的 token-batch（§3.3）。

## 核心设计

### 1. 前缀树上的 DP：把多级前缀压成一级（§4.2）

直接用压缩前缀树的第一层做共享前缀是次优的。图 4 的反例：6 条 prompt 里根节点的右子（token `b`）被 5 条共享，只省 4 个 token；而 prompt 4 与 5 共享前 8 个 token，能省 8 个。

Algorithm 1 在树上自底向上做动态规划：先递归解出每个子树的最优第一层复用，再尝试 fork 某个 child 并与兄弟合并，判据是复用收益 `(leaves − 1) × tokens` 是否大于该 child 自带的 `tokens`。合并成功后只保留**一级**前缀，其余层级在 token batching 时当作普通上下文展开。

代价核算：产业数据集上多级前缀省 56%、放大后的一级前缀省 55%，**只丢 1% 复用率**，换来的是调度与 kernel 复杂度的大幅下降；DP 本身开销 <0.01%。

### 2. 前缀共享组调度与三队列（§4.3.1）

请求按"共享同一前缀"聚成 group，**以 group 而非单请求为调度单位**：同组一起开始，整组完成时前缀 KV 立刻释放。实现上维护三个待批队列——公共前缀队列、独有 prompt 队列、解码队列，每轮按 解码 → 独有 prompt → 公共前缀 的顺序取 token（唯一约束是前缀必须先于其对应的独有 prompt）。好处有两条：解码 token 先入批便于与后续 prefill 混批；已部分处理的活跃请求优先于非活跃请求，早日完成早日释放显存。

### 3. 请求重排：按解码/前缀长度比排序（§4.3.2）

定义为 `r = 解码长度 / 前缀长度`，`r` 大的组先调度。这样长 prompt 被推到后面，正好与前面已经进入解码阶段的 token 混在同一批里，把批填满（图 1 的三请求例子）。难点是输出长度事先未知；作者分析了多个信息处理任务的输出长度分布，发现**每个任务的分布相对集中**，于是假设输出长度是常数、把分母归一化为 1，组的排序键退化为前缀长度。

### 4. 以显存为中心的 token batching（§4.3.3）

把限流器从"请求数"换成"KV 显存"：预设 `mem_threshold` 作为 KV 显存上界，每轮只判断加入一个 prefill chunk 后是否超过该上界，不再看请求数；同时保留一个固定的 chunk size 上界（与 vLLM 对齐）来让 token 数在迭代间分布均匀。作者明确说明单纯调大 vLLM 的请求数阈值不解决问题——过度放大 batch 会导致更频繁的 swap 与重算。

### 5. 横向融合的 prefix-shared attention（§5）

把前缀与非共享上下文两段 partial attention **融进同一个 kernel**，不同段放在不同 thread block，因两段问题形状不同而使用各自的 tiling 配置，由 Triton autotuner 搜出。用 Triton 而不是 CUDA 的取舍是显式的：Triton 版 FlashAttention 性能追不上 CUDA 版（观察到更多 shared memory bank conflict），但能同时跑 NVIDIA 与 AMD。前缀识别实现为独立 Python 预处理脚本，输出 `(前缀 token 列表, [各独有 prompt token 列表])` 元组；调度改动挂在 vLLM v0.6.4 的 batching 函数上。

## 关键证据

硬件为 NVIDIA A100 80GB（CUDA 12.1）与 AMD MI200（ROCm 6.1），CPU 为 EPYC 7V12。模型 Llama-3.1-8B、Qwen-2.5-14B、Llama-3.1-70B（4-bit GPTQ），产业负载用 Qwen-2.5-7B。baseline 为 vLLM v0.6.4（开启 prefix-caching 与 chunked-prefill，token-batch 设 2048）与 SGLang v0.4.1。微基准的前缀/独有长度为 2000/200、2000/1000、1000/1000，生成长度 100，共享度 4 与 16，6400 个请求（70B 为 800）。产业负载按图 7 分布合成：平均共享度约 3、平均前缀约 1570 token、平均独有 prompt 约 30 token，8000 条查询。

- **端到端**：相对 vLLM + prefix-caching + chunked-prefill，A100 上 1.4–3×、MI200 上 1.8–4.1×；相对 SGLang，A100 上 1.2–2.5×、MI200 上 1.3–2.8×。整体区间 1.3–10.8×，7B 到 70B 稳定。
- **共享度与前缀长度的影响**：共享度 2、前缀 2000 时加速仅 1.7×/1.5×（对 vLLM/SGLang）；前缀 16000、共享度 16 时，vLLM 与 SGLang 的归一化吞吐降到 0.49 与 0.56，BatchLLM 达到 10.8×/9.5×。
- **KV 复用率**（图 8）：前缀 2000、共享度 16 时 BatchLLM 达到 85.2%（该场景理论上界），vLLM 为 40.1%；产业负载 58.1% 对 35.8%；前缀 16000、共享度 16 时 vLLM 6.3%、SGLang 5.2%、BatchLLM 92.6%。
- **产业负载**：相对 vLLM 最优配置 A100 上约 1.3×、MI200 上 1.26×。
- **公平对照**：给 vLLM 加一步 `python.sorted()` 把所有同前缀请求排到一起后，vLLM 吞吐从 6 提升到 13.02，BatchLLM 为 18。作者给出的原因是 vLLM 每步遇到多个公共前缀时无法简化 attention 计算，且 token batching 仍差一截。
- **预处理开销**：8000 请求的前缀识别共 1.51 秒，而端到端执行 919.54 秒。
- **kernel 对照**：BatchLLM 的 Triton kernel 与 Cascade-Inference 及各类 CUDA 实现相比"相当或更好"，但作者明确指出**共享前缀远长于独有部分（长 KV）时是坏例**，需要 split-k 才能打满算力，留作后续工作。

## 隐含假设与批判性分析

1. **"每个任务的输出长度是常数"是排序策略的支点，却没有任何误差分析。** §4.3.2 承认输出长度事先不可知，用"分布相对集中"作为理由把 `r` 的分母归一化为 1。这个假设一旦在混合任务队列或多轮对话上失效，排序键就退回成"按前缀长度排序"，与作者论证的"让解码 token 先跑起来"这个目的脱钩。论文没有给出误估输出长度对吞吐的影响曲线。

2. **整批已知是硬前提，因此系统无法在线服务。** 6400 个请求常驻、前缀识别在调度前一次性完成，意味着缓存与调度决策是离线一次算定的。对到达式流量、部分可见批次、或带 per-request 截止时间的场景，论文没有给出退路——而这三类恰恰是前缀共享最常出现的线上形态。吞吐导向本身是明确取舍（会拉高解码延迟），但论文没有量化这个代价。

3. **"一级前缀够用"的结论挂在一个数据集上。** 56% 对 55% 的 1% 差值只来自一份 snippet 生成数据。它的论证是"新模型推理能力更强 + 任务微调把指令写进权重，所以前缀长度由文档主导"。如果工作负载回到长 system prompt、工具 schema、few-shot 示例占主导（这些正是当下增长最快的形态），单级简化就会系统性丢复用率。

4. **部分加速来自 vLLM 的实现局限，而非算法优势。** 在 sorted-vLLM 对照里，vLLM 输掉的直接原因是"每步有多个公共前缀时无法简化 attention 计算"；这是 vLLM 那版实现的能力缺口，BatchLLM 补上它属于工程补齐。作者把 6 → 13.02 与 18 的差距归给两个原因（前者的能力缺口 + 自己更好的 batching），但没有把两者拆开计量。

5. **kernel 贡献是有条件的，且自评承认在最关键的形状上不利。** 作者的 Triton FlashAttention 打不过 CUDA 版（bank conflict），而 kernel 比较里唯一被点名的坏例——共享前缀远长于独有部分——恰好就是产业负载的实际形状（1570 对 30）。端到端 1.3× 的产业数字因此主要由复用率与 batching 撑起，kernel 部分在该形状上是负资产或勉强持平，论文没有给出该场景下的 kernel 级数据。

6. **新的限流器仍然是静态超参。** memory-centric batching 用 `mem_threshold` 和固定 chunk size 两个预设值替换了请求数阈值，但没有任何敏感性实验说明这两个参数的取值区间与失效条件；而"显存驱动"的批处理在半真实显存压力下（碎片、block 表开销）行为是否稳定，也未讨论。

## 关联脉络

- [[Prefix-Caching]]：本文是对隐式 LRU 前缀缓存的直接批评与替代——把"运行时哈希命中"换成"离线全局识别 + 分组调度"，并用 58.1% 对 35.8% 的 token 节省比给出量化差距。同批次 [[ContextPilot-MLSys26]] 也在做跨请求 KV 复用以压低 prefill 延迟，方向一致。
- [[KV-Cache]]：三队列调度和 group 粒度调度的真实目的都是缩短公共前缀 KV 的生命周期，从显存侧换取更大 batch；与同批次 [[FlexiCache-MLSys26]]、[[SkipKV-MLSys26]] 从"少存"入手不同，本文是"存得更集中、释放得更早"。
- [[Chunked-Prefill]]：把 prefill chunk 塞进解码批次以提升计算强度是本文 batching 策略的基础，本文的增量是把 prefill chunk 的插入时机按"解码/前缀长度比"重排，并用显存而非请求数来限流。
- [[vLLM]] 与 [[SGLang]]：两者既是实现底座也是主 baseline。本文落在 vLLM v0.6.4 的 batching 处，说明其改动面集中在调度层而非 runtime 层。
- [[Triton]]：选择 Triton 换来的跨平台（NVIDIA + AMD MI200）能力是本文能在 MI200 上拿到更大加速（1.8–4.1×）的前提，代价是 kernel 单点性能不及 CUDA 实现。
- `Cascade-Inference`、`Hydragen`、`ChunkAttention`：这些工作把前缀 attention 拆成多段多 kernel 计算，本文的横向融合正是针对它们的尾效应与启动开销；按 §7 的相关工作定位，本文与它们是同一坐标系下的不同实现选择。
