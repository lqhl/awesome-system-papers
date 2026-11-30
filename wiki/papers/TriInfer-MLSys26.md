---
type: paper
title: TriInfer：多模态大模型服务的混合分离式调度
full_title: "TriInfer: Hybrid Disaggregated Scheduling for Multimodal Large Language Model Serving"
venue: MLSys
year: 2026
source_pdf: "[[6974ce5ac660610b44d9b9fed0ff9548.pdf]]"
source_md: "[[6974ce5ac660610b44d9b9fed0ff9548.md]]"
tags: [llm-serving, disaggregated-serving, multimodal, stage-level-scheduling, goodput, kv-cache]
updated: 2026-11-30
---

# TriInfer：多模态大模型服务的混合分离式调度

> **原题**：TriInfer: Hybrid Disaggregated Scheduling for Multimodal Large Language Model Serving

## 核心问题与洞察

MLLM 推理有三段：encode（视觉塔 + projector 出图像 token）、prefill（图像 token 拼文本 prompt 出首 token 与 KV cache）、decode（逐 token 生成）。一张图会被展成数百到上千个 token，因此三段在算力、访存、SLO 上的需求差别很大。

现有系统按纯语言模型架构设计，有三层不适配（§3）：

- **并行度不够**。vLLM、SGLang、TGI 在实例内串行跑视觉与语言，无法利用跨模态并行。
- **调度粒度太粗**。continuous batching、chunked prefill、stall-free 调度都是为 LLM 设计的，不感知图像编码延迟，因此 TBT SLO 经常被打破（图 4）。
- **分离方式写死**。EPDServe 用 E+P+D、DistServe 用 EP+D，无论负载与 SLO 如何都只有一种布局，goodput 次优。

作者用三组测量把问题量化：

1. **算力/访存特性居中**。encode 的算术强度位于 prefill（compute-bound）与 decode（memory-bound）之间；token 少时提高 batch 里图像数能提升算术强度，token 多时把 encode 与 prefill 混批反而降低算术强度（图 2）。
2. **三段的 batch 饱和点完全不同**：encode 约 6、prefill 单个请求就饱和、decode 约 512。超过饱和点后再加 batch 只线性抬高延迟（图 3）。
3. **最优分离方式取决于 SLO**。TTFT 约束严时 E+P+D 明显占优，其余场景 EP+D 与 ED+P 更好；同一方法下实例配比也会翻转结论（图 5、图 6）。

洞察因此是：把 encode / prefill / decode 当成一等公民（stage-centric abstraction），让实例角色可配置、分离方式可搜索，而不是把某一种布局当默认。

还有一条工程观察支撑这套拆分：调度本身是 CPU 密集型工作（生成控制参数、组 batch、算预算），图像预处理又是 I/O 密集型，两者与 GPU 上的自回归循环争 CPU。把预处理前置到独立组件能把这段开销从关键路径上抹掉（§4.1）。

## 核心设计

### 1. Stage-level 批调度（§4.2、Algorithm 1）

所有实例共用一套按 stage 迭代组批的算法。预算由 SLO 反推：E/EP/P 实例把每批执行时间限制在 `α × TTFT_max`，取 α = 0.5，因为一个请求至少要两轮迭代才出首 token（先 encode、后 prefill）；ED/EPD/D/PD 实例限制在 `TBT_max`。由于执行时间随 batch 单调增，图像预算 τe 与 token 预算 τt 用二分在系统初始化时 profile 出来。每轮迭代的顺序是：先装入全部进行中的 decode 请求，再补齐未完成的 chunked prefill 与 encode 任务，最后用新请求填满剩余预算。这个顺序保证 decode 永远不被新到的编码任务挤掉。

### 2. 双流并行与请求迁移（§4.2、§4.3）

实例内开两条 CUDA stream：vision stream 跑图像编码，language stream 跑 prefill 与 decode，让 decode 阶段的低算力占用与 prefill 阶段的低带宽占用互补（图 12 对比串行与并行）。

迁移用 pull 模型防止接收端缓存溢出，四步：源端把控制信息（KV 页表、图像 cache 页表）发给目标端并入队首；目标端被调度时建新页表并向源端索取 cache 块；源端异步传输；完成后通知释放。默认 round-robin，可换成 least-load 或优先高前缀命中率的实例。跨节点时优先把 EP 迁移放出去，因为图像 cache 比 KV cache 小得多；部署时也尽量把不同角色放在同一节点（§5.5）。

### 3. Request Processor：把预处理挪出关键路径（§4.1）

收到的请求先做 tokenization 与图像处理，再由 Stage Processor 拆成任务序列（encode / prefill / decode / migrate），并预先构造好后续推理需要的控制参数，最后交给批调度器。这样组批与参数生成的 CPU 开销可以并行化，也在结构上给后续加 stage 留了口子。

### 4. Hybrid EPD 分离的部署搜索（§4.4、Algorithm 2）

实例由参数（KV cache 块数、图像 cache 块数）配置成 E、P、D、EP、ED 五类，再组合成三种布局。profiler 先按历史 trace 累计各 stage 的 token 量，二分出 τe、τp、τd（α = β = 0.5），并按内存利用率 γ = 0.9 估算 D 实例的最大并发，再 profile 满负载吞吐，按三段执行时间比例切分实例数（每段至少一个），最后用历史 trace 回放三种布局，取 goodput 最高者。搜索空间是 `2·C(N-1,1) + C(N-1,2)`，实测吞吐估算约 1 分钟、整体几分钟，与模型权重重载同量级。

系统默认跑在一个通用 EPD 实例上先收集 trace，检测到负载模式明显漂移才重跑搜索（§4.4 Redeploy）。实现约 10K 行 Python 加 3K 行 C++/CUDA，实例用 Ray actor 承载，cache 传输走 CUDA IPC 与 NCCL。

## 关键证据

- **goodput（90% SLO 达成下的最大请求率）**：相对 SGLang，Qwen2-VL-7B 上高 2.0–7.9×；相对 vLLM，LLaVA-1.5-7B 高 1.3–3.7×、LLaVA-NeXT-7B 高 1.2–2.1×（§5.2、图 9）。引言另给分数据集的数字：MME 1.2×、POPE 1.5×、TextCaps 2.4×、TextVQA 1.8×、VizWiz 1.7×。
- **最弱的一档是 MME**：该数据集输出 token 极少，TBT 优化空间小，只剩分离架构与多流的吞吐收益，与调度策略的作用点一致。
- **消融（TextCaps + LLaVA-NeXT-7B）**：完整系统 3.9 req/s；关掉 hybrid 分离、改成三段均分的 E+P+D 降到 2.6；再关掉 stage-level 调度降到 2.2（图 10）。
- **迁移开销可忽略**：95% 的图像 cache 迁移在 2 ms 内完成、95% 的 KV 迁移在 8 ms 内完成，合计不到总延迟的 1%；每个多模态请求最多发生一次 EP 迁移与一次 PD 迁移（§5.5、表 4）。
- **启发式的质量**：在 8 实例、35 种候选布局的小规模集群上穷举排序，搜索选出的布局平均排名靠前，且在多种 SLO 设定下都稳定（§5.4、表 3；表体为图片，正文只给结论）。
- **测试床**：4 台服务器各 8×H20（141 GB）、2×200Gbps InfiniBand、NVLink、96 核、2TB 内存；基线是 vLLM 0.11.0 与 SGLang 0.5.3 的 32 实例 round-robin，EPDServe 配 4E8P20D、DistServe 配 12EP20D。
- **负载构造**：五个数据集（TextCaps、POPE、MME、TextVQA、VizWiz），先跑一轮记录 decode token 数，再固定 max tokens 与 ignore eos 以保证各基线负载一致；请求到达时间按生产 trace 缩放成不同请求率（图 8）。
- **延迟分布**（LLaVA-1.5-7B + TextCaps + 1E3P4D）：请求生命周期按 encode 排队/执行、EP 迁移、prefill 排队/执行、PD 迁移、decode 排队/执行拆开后，耗时主要在 decode，其次是 prefill 与 encode（图 11）。这解释了为什么 decode 侧的 TBT 控制是 goodput 的主导变量。
- **配置**：KV 块 16、图像 cache 块 576、全 fp16；为公平关闭 prefix cache 与 CUDA Graph；每个数据集取 1/10 作历史 trace，其余用于评测。

## 隐含假设与批判性分析

1. **分离方式的搜索假设负载平稳**。论文明确写"under the assumption of a stable workload"，靠周期性重跑与几分钟的权重重载来跟随漂移，并承认突发漂移期会短暂做出次优决策（§4.4）。真实多模态流量（用户上传图片数、分辨率、prompt 长度都在抖动）是否能撑住这个假设，论文没有给漂移幅度与 goodput 损失的曲线。
2. **三个经验常数没有敏感度分析**。α = β = 0.5 用来把 SLO 折半成每批时间预算，γ = 0.9 是 cache 内存利用率上限。α = 0.5 的论证是"至少两轮迭代出首 token"，但这是在 E→P 串行的布局下成立；在 E+P+D 里 encode 与 prefill 分居不同实例，这个"两轮"的口径并不严格对应同一条关键路径。
3. **对手被统一到自己系统里复现**。EPDServe 与 DistServe 因为开源实现难以统一评测，作者在其框架内实现各自的分离方式作为基线（§5.1）。这保证了一致性，却也让"按数据集最高 2.4×"部分变成"相对自己实现的对手"；而 vLLM/SGLang 用的是非分离配置，天然吃亏在 TBT 干扰上。
4. **评测规模与精度都偏保守**。三个 7B 级模型、H20、fp16、单集群 32 GPU；为公平关掉了 prefix cache 与 CUDA Graph，于是分页图像 cache 与跨请求复用的潜在收益没有被测出来。更大的模型（视觉 token 占比下降）与 FP8 下结论是否保持，论文未验证。
5. **"通用 stage 抽象"只是论断**。§4.4 声称抽象不限于图像-文本、可容纳视频与音频，但评测全是三 stage 图像模型；视频的 encode 是变长多段、音频带流式，都会让 Algorithm 1 的单轮预算模型失效。
6. **SLO 阈值按模型-数据集单独设定**（附录表 5，表体为图片），外部无法复核某条曲线对应的具体 TTFT/TBT 要求；这意味着"2.4×"这一数字的绝对含义依赖一组不可见的配置。另外，图 5 的实例配比实验只在一个数据集（TextCaps）、固定 8 req/s 下做，"配比敏感"这一结论的普适性也有限。

## 关联脉络

- [[Disaggregated-Serving]]：本文把 P/D 两级分离推到 E/P/D 三级，并进一步把"选哪种分离方式"从部署期静态决定变成运行时按 SLO 与 trace 搜索的决策。
- [[Chunked-Prefill]]：stall-free 调度加 chunked prefill 在 MLLM 下不感知编码延迟，是本文的直接批判对象；TriInfer 保留 chunk 预算的思想但按 stage 拆分预算。
- [[KV-Cache]]：KV 与图像 cache 都用分页管理，迁移按页表做拉取式搬运，两条 cache 的尺寸差异还决定了跨节点迁移的优先级。
- [[Mooncake]]：请求到达时间戳取自其生产推理 trace，再按不同请求率缩放构造负载。
- [[vLLM]]、[[SGLang]]：既是主基线，也是"E/P/D 混布在同一实例"的代表；本文的实验结论直接针对它们的默认配置。
- [[LLM-Serving]]：目标是 90% SLO 达成下的每 GPU goodput，而非裸吞吐，这个指标口径决定了它必须同时管 TTFT 与 TBT。
