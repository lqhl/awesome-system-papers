---
type: paper
title: TokenWeave：分布式 LLM 推理的计算通信重叠
full_title: "TokenWeave: Efficient Compute-Communication Overlap for Distributed LLM Inference"
venue: MLSys
year: 2026
source_pdf: "[[e4da3b7fbbce2345d7772b0674a318d5.pdf]]"
source_md: "[[e4da3b7fbbce2345d7772b0674a318d5.md]]"
tags: [llm-serving, compute-communication-overlap, tensor-parallelism, kernel-fusion, nvsharp, rmsnorm]
updated: 2026-11-30
---

# TokenWeave：分布式 LLM 推理的计算通信重叠

> **原题**：TokenWeave: Efficient Compute-Communication Overlap for Distributed LLM Inference

## 核心问题与洞察

TP 推理每个 transformer 层有两次 AllReduce 落在关键路径上。即使跑在 8×H100 DGX 的 NVLink + NVSHARP 上，vLLM 0.8.5 V1 引擎服务 Llama-3.3-70B、Qwen2.5-72B、Mixtral-8x22B 时，通信仍占端到端延迟的 9–23%（图 1），RMSNorm 另占 4–9%。

已有重叠方案把大计算拆成小块来填通信空隙：tile 级（Flux、TileLink）或 nanobatch 级（NanoFlow）。问题是拆分会引入 wave quantization——300 个 CTA 在 132 个 SM 的 H100 上是 3 个 wave，均分成两批各 150 个 CTA 反而变成 4 个 wave（§4.1.1、图 8）。AllReduce 本身已被优化到只剩 9–23% 余量，经不起这种拆分开销，所以 tile 级重叠只在 8K+ token 的 batch 上有效；而低延迟服务恰恰把每轮 token 数压得很小（vLLM 0.8.5 默认 chunk 2048）。结果是 vLLM、SGLang、TensorRT-LLM 都没有默认开启计算通信重叠。

作者的三步重新定位：

1. **RMSNorm 被低估了**。它不只是 4–9% 的独立开销，而是和通信耦合在一起：vLLM 在 AllReduce 之后做 RMSNorm，N 张卡对同一份 token embedding 重复计算。
2. **拆 AllReduce 为 ReduceScatter + AllGather 能省下 O(N) 的 RMSNorm 计算，但通信本身更慢**。图 4 显示这个拆分最多带来 50% 以上的额外开销，简单重排是净亏（表 1）。
3. **通信不再需要占那么多 SM**。NVSHARP/Multimem 让网络交换机承担归约，图 5 显示 6–8% 的 SM 就能打满通信带宽，4–8 个 SM 已接近最优。这才让"腾出 SM 做计算"从口号变成可执行方案。

这两条线索必须同时成立才有价值。只做 RMSNorm 重排（把 AllReduce 拆成 RS + AG）在 512–8K token 区间是净亏；只做 Multimem 优化 AllReduce 会得到 vLLM-Multimem，也就是本文的主基线。论文的实际贡献是把三者拼起来：融合核让通信加归一化只占 2–8 个 SM，于是才有 SM 余量去做两路 token 切分，而 wave-aware 切分保证这次切分不引入额外的 wave。这也解释了为什么作者强调"在若干设置下优于完全去掉通信的参考基线"——省下的不只是通信时间，还有原本被 RMSNorm 占掉的访存。

## 核心设计

### 1. RMSNorm 重排：在 ReduceScatter 与 AllGather 之间算

AllReduce 拆成 RS + AG 后，每张卡在 RS 结束时持有完整的 1/N 张量。只要 RS 在 token 边界切分，每张卡手上的 token embedding 是完整的，于是可以在本地做 RMSNorm，再由 AG 分发结果，重复计算从 N 份降到 1 份（§4.2）。单独看这一步是赚的，但加上 RS/AG 的通信损失就变亏（表 1 的 "simple fusion" 行在 512–8K token 区间比顺序执行更差）。

### 2. 融合核：把三次 HBM 访问压到零次冗余

标准 RMSNorm 要两次全张量 HBM 读（一次算方差，一次缩放）加一次写。融合核（§4.3、附录 A.1 图 18）直接在 SM 寄存器里对 Multimem ReduceScatter 的结果求方差，跳过第一次读；归一化后的值直接写入 Multimem 地址交给交换机广播，省掉第二次写；残差加法也一并融进去。实测 64 到 32K token 区间稳定 1.34–1.39×，几乎追平纯 AllReduce 的耗时（表 1）。代价是只用 2–8 个 SM 即可（图 10 显示 8 个 SM 之后收益很小），当前实现只支持 BFloat16。

### 3. wave-aware 两路 token 切分

只切两路：两路才能构成流水，超过两路只会增加分解开销而没有新的重叠机会（§4）。切分不是均分，而是让两路的 wave 总数不超过不切分时的 wave 数——上例中切成 132 CTA（整一个 wave）加 168 CTA（一个整 wave 加一个不完整 wave）。这样一路的 AllReduce+RMSNorm 与另一路的注意力/FFN 交错执行（图 7b），用 CUDA stream 的 wait 做轻量同步。

token 级切分对注意力有个约束：后缀 split 的注意力依赖前缀 split 的 token。论文用 chunked attention 实现，并保证所有部分序列的前缀都落在前缀 split 里（§4.1）。

### 4. 分离式部署下的两条路径

PD 分离场景里 prefill 与 decode 在不同实例上：decode-only 的小 batch 没有足够计算去填通信时延，切分只会亏，因此直接用融合核（1.34–1.39× 那一档）；prefill-only 的大 batch 则走完整的两路重叠，收益更大（§5.2.1、§5.2.2）。这也是论文把"阈值 + 融合核"设计成统一回落路径的原因：同一套代码在 co-located 与 disaggregated 两种部署下都成立，不需要两套调度器。

### 5. 选择性启用：小 batch 只开融合核

split offset 无法解析求出（矩阵乘走闭源 cuBLAS），改为离线 profile 一张 `(batch, seq_len) → offset` 表，候选 offset 取 {0, 64, 128, 192, 256, 512}（附录 A.2 Algorithm 1）。当原始 kernel 只有一个 wave 时，smart-splitting 会把所有 token 分给前缀 split，等于自动关闭切分。运行时再用 token 阈值兜底：8×H100 上 dense 模型 1K、Mixtral 4K 以下只跑融合核不做重叠（图 3）。

## 关键证据

- **端到端吞吐**：ShareGPT trace 上最高 1.19×、arXiv 上 1.15×；chunk size 从 1024 变到 8192 时稳定在 1.14–1.26×（图 11、图 12）。端到端用 chunked prefill 加 prefill/decode 混合批，dense 模型 chunk 取 2K（vLLM 默认），Mixtral 取 4K。
- **单迭代延迟**：相对 vLLM-Multimem 最高 1.28×，1K token 时仍有 1.2×；4K 以上优于"完全去掉通信"的 vLLM-nocomm 参考基线，说明收益不只来自通信回收，还来自 RMSNorm 优化（图 2、图 13）。
- **对 TileLink**：batch 1 单层实验中 TokenWeave 在 1K token 就有 1.20×，最高 1.35×；TileLink 在短序列上是净开销，4K 以上才有效且饱和在 1.2× 附近（图 14）。注意这是单层微基准，端到端数字更低（有 embedding、采样等额外开销）。
- **对 NanoFlow**：作者把 NanoFlow 适配到 H100 后只测到 1.04–1.09×，与其论文自报的 1.07× 通信收益吻合；因为 NanoFlow 未集成 vLLM，只能做相对比较（§5.2.4、图 15）。
- **消融**：只开融合核（fuseonly）1.04–1.09×，加上重叠才到 1.19× 量级；去掉 smart-splitting 后收益随序列长度抖动，加上后抖动基本消失（图 16、图 17）。
- **失效区间**：4×H100 增益低于 8×H100（通信占比本身更小）；Mixtral 在 1K/2K 上是净开销，因为 MoE 把 MLP 的 token 打散到 8 个专家、小请求下 FFN 变访存受限（§5.2.2）。
- **B200 附录**：融合核 1.24–1.38×，8–16 个 SM 之后延迟不再明显下降（表 2、图 25）；B200 上未锁 TDP 频率，因为共享机器没有 root 权限（附录 C）。
- **测量口径**：H100 实验把 GPU 时钟锁到 TDP 基频（`nvidia-smi --lock-gpuclocks=tdp,tdp`），微基准做 warm-up、刷 L2、用 cudaEvents 计时，端到端用 `time.perf_counter()`；关闭 prefix caching、忽略 detokenization。这些选择让数字可复现，但也把"前缀命中后的真实请求"排除在外（§5.1）。

## 隐含假设与批判性分析

1. **整套设计押在 NVSHARP/Multimem 上**。融合核的正确性与性能都依赖 PTX 的 multimem ld/st 与交换机内归约，只有 Hopper、Blackwell 起步的机器有；A100 与 AMD 路径完全不适用，论文只能写"expect such support to become standard"（§2.2）。B200 结果放在附录且未锁频，可比性弱于 H100 主表。
2. **只管 intra-node TP 的 AllReduce**。跨节点 all-to-all、专家并行的通信形态完全不在设计内；论文自己指出 DeepSeek 型部署通信占比约 50%，与 TP 的 20% 不是一个问题，切分开销在那里不构成瓶颈（§3）。反过来说，TP 通信占比越低的场景（4 卡、MoE）收益就越薄。
3. **smart-splitting 依赖离线 profile 表**。因为矩阵乘用闭源 cuBLAS，offset 只能按 `(batch, seq_len)` 扫出来；换 GPU、换 kernel 库、换模型结构都要重扫。这张表与 1K/4K 的经验阈值都是 8×H100 上的产物，论文没有给跨硬件的重标定成本。
4. **基线选择放大了收益**。所有增益相对 vLLM 0.8.5 的默认与 Multimem 两条实现；作者自陈自家 vLLM-V1 基线在 H100 上已强于 NanoFlow 的定制栈，因此对 NanoFlow 只做相对比较（1.04–1.09×），对 TileLink 只做单层比较。跨系统的绝对优劣没有被证明。
5. **指标是单迭代延迟与吞吐，不含 SLO**。评测关闭 prefix caching、忽略 detokenization，trace 是 ShareGPT/arXiv 加合成定长输入输出；没有 goodput、P99 TBT 之类的服务级指标，也没有多租户或 PD 分离部署下的端到端验证（只讨论了"小 decode batch 直接受益于融合核"）。
6. **收益下限被摘要数字掩盖**。摘要里的 1.28× 与 1.19× 都是上限；真正的短请求（数百 token）拿到的是只开融合核的 1.04–1.09×。论文开篇"首次支持 1024 token 的重叠"指的是 1K 起（1.2×），与"1K 以下不开重叠"是两件事，引用时容易混用。

## 关联脉络

- [[Compute-IO-Overlap]]：本文把重叠粒度从 tile 级（Flux、TileLink 在内核内部编排通信）挪到层间 token 级，并论证 tile 级拆分在 AllReduce 已被优化的情况下不划算。
- [[GPU-Collective-Communication]]：Multimem 把归约搬进 NVSwitch，改变了"集合通信必须占 16–20 个 SM"的前提，是 2–8 个 SM 这个数字的来源。
- [[Model-Parallelism]]：TP 每层两次 AllReduce 是结构性成本；论文的所有优化都在这个结构约束下做文章，而不是换并行策略。
- [[Chunked-Prefill]]：切分在 token 维度，因此与 chunked prefill、prefill/decode 混合批天然兼容，这也是它能直接嵌进 vLLM V1 执行路径的原因。
- [[vLLM]]、[[SGLang]]、[[TensorRT-LLM]]：三者默认都不开计算通信重叠，这一现状正是论文的立论起点；[[vLLM]] 同时是唯一被改写的载体。
- [[FarSkip-Collective-MLSys26]]：同批次论文同样把分布式执行里的阻塞通信改成异步重叠，说明"通信不再是免费项"是训练与推理两侧的共同判断。[[MoE-Serving-Tax-MLSys26]] 则从另一侧印证 TokenWeave 在 Mixtral 上收益变小的观察——MoE 服务的瓶颈不只在通信。
