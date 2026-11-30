---
type: paper
title: "OPKV：分页 KV 缓存上可召回稀疏的插件化框架"
full_title: "OPKV: A High-Throughput Plugin-Driven Framework for Recallable Sparsity in Paged KV Cache Systems"
venue: MLSys
year: 2026
source_pdf: "[[1afa34a7f984eeabdbb0a7d494132ee5.pdf]]"
source_md: "[[1afa34a7f984eeabdbb0a7d494132ee5.md]]"
tags: [kv-cache, sparse-attention, paged-kv, vllm, cache-eviction, llm-serving]
updated: 2026-11-30
---

# OPKV：分页 KV 缓存上可召回稀疏的插件化框架

> **原题**：OPKV: A High-Throughput Plugin-Driven Framework for Recallable Sparsity in Paged KV Cache Systems

## 核心问题与洞察

KV cache 膨胀是长上下文推理的一阶成本：一个 10k token 上下文的请求，13B 参数、多头注意力、FP16 精度下 KV 单独就能占 8 GB，而专用推理 GPU 普遍不到 48 GB 且大部分要留给权重（§1）。可召回稀疏（recallable sparsity）是目前精度与内存折中最好的一类做法：把非关键 KV 放在 CPU 内存，按需召回并预取。问题在于这些工作停留在算法原型，不是可部署系统。

论文把障碍拆成三条，每条都给了量化证据：

1. **模型、稀疏策略、KV 管理三者结构耦合**。典型实现把"改模型注意力层"、"选关键 KV"、"召回"焊成一块，换一个模型或换一个框架就要重写，且只有"选择"这一部分本质上是算法（§2）。作者的原话式判断是：只有选择是算法，另外两块应当下沉为系统能力。
2. **token 级选择与页级管理的粒度错配导致 I/O 放大**。生产框架按页（几十个 token）管 KV，稀疏按 token 选。图 2 在 InfiniGen 的第 7 层上量了 100 次迭代：如果按"包含任一被选中 token 的页"去召回，相比只召回选中的 token，有稳定约 4× 的 I/O 放大（假设一页 16 token）。图 4a 进一步显示被选中的 token 在页之间呈空间离散分布——InfiniGen 与 OmniKV 都是这样，关键 KV 并不扎堆。
3. **召回开销随 batch 线性增长**。图 4b 的时间占比很能说明问题：InfiniGen 在 batch 为 1 时计算与召回大致相当，靠预取就能重叠掉；batch 上去之后，再好的传输与预取也压不住召回成为瓶颈，吞吐在 batch 增大后趋于平台（图 9）。这不是实现偷懒，而是架构层面的量级问题。

关键洞察由此而来：既然只有"选择"是算法，就应当把稀疏做成插件，把召回做成框架能力；而框架能力的设计依据是两个观测——**空间离散**（选中的 token 分散在各页，所以要做聚合）与**时间局部**（相邻 iteration 选中的 token 高度相似，图 3 显示即使窗口取 1，上一 iteration 的 token 也能满足大部分复用需求）。前一个观测决定"怎么放"，后一个决定"怎么留"。

## 核心设计

### 1. 插件接口：五个回调（§3.2、图 5）

`register` 在注意力层初始化时被调用，插件拿到该层配置完成自初始化，并向 Sub BM 声明补充信息（例如某层 KV 是否必须常驻 GPU、同一 token 是否会连续多层被召回）。`preprocess` 在 prefill 与解码迭代中、attention 前向的多个 stage 之间做 SVD、索引构建等准备，并返回"是否已就绪"的标志。`select` 在解码迭代中给出当前层和/或后续层要召回的 token，支持跨层联合决策。`fetch` 把选中的 token 构造成请求提交给 Sub BM。`recall` 在计算前确认召回是否完成，未完成就阻塞。

串起来的工作流是（图 6）：preprocess 取上下文 → select 算关键 KV（可为后续多层一次算出）→ 统一下发 fetch → 计算前 recall。这条流水让 GPU kernel 计算与 KV 召回重叠。模型侧只提供扩展点，插件侧只管索引，KV cache manager 只管执行。

### 2. 分级召回：Ordered Block 与 OP Block（§3.3、Algorithm 1）

- **Ordered Block**：prefill 与解码过程中顺序生成的原始 KV 页。
- **OP Block**：由关键 KV 聚合出的副本页（object aggregation）。

召回分两阶段：先从 OP Block 命中，剩下没被覆盖的再从 Ordered Block 取并聚合成新的 OP Block。形式化目标是"用最少的 Ordered Block 覆盖全部选中 KV"，这类似集合覆盖（SCP），但只要求覆盖子集，且被选中的页必须满足阈值约束——每个入选项与选中集的交集不少于 θ。这个带阈值的变体仍是 NP-hard，所以用贪心（Algorithm 1）。

阈值 θ = ⌈ρ·ξ⌉，其中 ρ 是页命中率阈值、ξ 是页大小。论文的算例很清楚：ξ = 16、共 256 个 token 索引时至少需要 16 页；ρ = 80% 时最多命中 19 页（每页至少含 12.8 个待取 token），再加 1 个新页，最坏情况多出 4 页。候选集的过滤用向量化实现，把与待取 token 交集小于阈值的页直接筛掉。

一个必要的细节是 `op mask`：召回页里可能夹带重复 token（某 token 既在 OP Block 又在 Ordered Block），重复参与 attention 会改变输出，所以记录重复索引并在计算时屏蔽。论文同时指出，多召回一些 KV 通常有益精度，因此屏蔽是可选项而非必须。

复杂度上，检索最多遍历候选 OP Block 与 Ordered Block 各一次，合计 O(O + O′)；聚合成本 O(k + k/页大小)，k 是少量漏掉的 token；总体 O(N)。作者为此刻意限制内存让 O 与 O′ 接近。

### 3. Sub BM：把元数据更新拉进 iteration 内（§3.4）

框架级的问题是时间粒度：连续批处理按 iteration 更新 KV 元数据，而稀疏按层召回，一个 attention 层只有毫秒级，走 RPC 或交给中心 server 处理会直接暴露延迟。解法是每个 worker 内放一个本地 Sub Block Manager，通过三条管理原语接管请求：

- `transfer`：把请求的 block table 控制权从 BM（Block Manager）交给 Sub BM，BM 只保留最后一个 block 并锁定其余地址；Sub BM 把每个 block 映射成最多"注意力层数"份，按插件注册信息绑定 1 到多层物理块（默认 1，若插件在 3–8 层总是召回同一批 token，就只留一份元数据）。
- `realloc`：为 Sub BM 分配 GPU 与 CPU 内存，GPU 池小、CPU 池充裕，用来存 Ordered Block 与 OP Block。过度分配会拉长查找、拖慢无益 OP Block 的驱逐。
- `free`：Ordered Block 还给 BM（之后可继续用于前缀缓存），OP Block 直接销毁，GPU 内存不主动归还而是立刻被其他请求复用。

缓存分一个 GPU 池加两个 CPU 池（Ordered 与 OP 分开）。GPU 池跨请求统一管理，按每请求的页命中率与总页数，优先逐出命中率最低请求的页，并设一个宽松的公平阈值防止饿死。CPU 侧 Ordered Block 保留到请求结束（解码期间必须保证 token 可达），OP Block 走固定分区，饱和时用最大堆挑 OP Block 数量最多的请求逐出。

淘汰策略的实测结论反直觉，值得单独记：**LRU 表现差**，因为可复用的 token 集中在上一 iteration，LRU 不能及时逐出随 query 变化已不再被召回的页；**FIFO 更合适**；**S3FIFO 最好**，它的快速降级能额外留住少量可复用 KV，正适配这种"一次性命中"负载（§3.4.2、§5.3.2）。

## 关键证据

实现（§4）：vLLM v0.7.2 之上约 7,000 行 Python 加少量 CUDA；扩展 PagedAttention backend 以接受 op mask（屏蔽关闭时保留原路径）；Cache Engine 增加两类原语，把"iteration 级管理"改为分层管理、把"请求级 KV 搬运"改为页级 swap；对象聚合用 PyTorch 实现。为公平比较关闭了 CUDA Graph 等编译级优化。测试床：单卡 NVIDIA L40（48 GB）+ 256 GB host；模型 OPT-6.7B、LLaMA-8B、Yi-9B；数据集 ShareGPT；默认页大小 16、页命中率 ρ = 60%、KV 预算 25%（预算 = 当前 GPU 占用 / 原始 KV cache 大小）。

- **InfiniGen + OPT-6.7B（图 9a，batch 2–10）**：解码吞吐提升 77.39%、50.27%、60.74%、68.46%、75.73%。
- **InfiniGen + LLaMA-8B（图 9b，batch 2–10）**：提升 77.38%、37.12%、57.83%、39.44%、38.44%，说明收益跨模型架构成立。
- **参数敏感性（图 10，OPT-6.7B、batch 8）**：页大小影响最大，降到 8 时吞吐骤降（检索与元数据管理开销上升），页变大则 I/O 放大上升（细粒度复用减少）；合理区间 16–32。页命中率更低有利于复用但带来 I/O 放大。即使只给 10% 预算，仍比原型高 46.47%。
- **GPU 页命中率（图 11，OPT-6.7B 的 32 层）**：整体 77.64%；首末层命中率与选中 token 数更高，中间层命中率低但召回量小、开销有限。预热 28 次迭代，统计随后 100 次。
- **召回各阶段耗时（图 12）**：batch 小时对象聚合与原方法的 KV 选择是瓶颈；页检索时间随 batch 线性增长，且受 Python GIL 限制只能按 batch 串行，作者提出用 C++ 重写这一部分。
- **OmniKV + LLaMA-8B（图 13a，batch 2–10）**：提升 35.77%、51.08%、52.22%、56.44%、55.62%。此时 OPKV 的总 GPU 分配是 (5 + 27 × 0.1)/32 ≈ 24%，略低于 OmniKV 的 25%，即在更小预算下反超。
- **OmniKV + Yi-9B（图 13b）**：提升 40.86%、39.04%、32.94%、51.73%、44.99%。
- **淘汰策略（图 14，LLaMA-8B、batch 8）**：把普通层预算压到 2%（总预算约 17%）时，S3FIFO 相对 OmniKV 有 33.55% 的吞吐提升，而 LRU 在低预算下明显退化。
- **消融（图 15，batch 8）**：关掉 OP Block 聚合，InfiniGen 吞吐降 33.06%、OmniKV 降 23.51%；关掉热页复用降 14.25% / 12.02%；改成"覆盖全部选中 KV 的全量预取"降 19.66% / 20.16%——后者证明 token 级选择性不可替代。

## 隐含假设与批判性分析

1. **1.3–1.8× 是装配收益，不是算法收益，因此它的上界由 baseline 原型的低效程度决定**。OPKV 自己不做 KV 选择，全部收益来自把已有方法的召回路径重写得更省：InfiniGen 是 HuggingFace 风格实现、缺页级管理，OmniKV 靠"每个 filter 层后多留一层全注意力"做缓冲。一旦 baseline 自己补上页级 Sub BM，剩余收益会缩小。论文没有给出"若把同样的工程优化写进 baseline"的分析，读者无法区分"架构性收益"与"原型欠优化带来的补偿"。
2. **评测底座是 Python + vLLM v0.7.2，且关掉了 CUDA Graph，这会系统性放大高频调度方案的劣势**。约 7,000 行 Python；页检索受 GIL 限制只能按 batch 串行（图 12 的瓶颈正是它），作者自己说应当用 C++ 重写。于是"高 batch 下召回开销线性增长"这一核心动机里，有相当一部分其实是实现语言的开销，而不是页级召回架构的固有开销。§5 的吞吐数字因此是"当前 Python 原型"的下界对比。
3. **batch 与上下文规模都偏小，也就没有真正压到显存墙**。核心动机是"高 batch 召回线性涨"，但实验最多做到 batch 10、模型 6.7B–9B、数据集 ShareGPT（多为短对话），既没有 100K 级 prompt，也没有让 KV 真的逼近 48 GB。论文的定位是"让稀疏与分页兼容"，但压力测试停留在能跑通的量级；长上下文才是 KV 膨胀最严重的地方，恰恰没被测。
4. **完全不测精度**。全文指标只有解码吞吐、GPU 页命中率、召回开销三项。op mask 会屏蔽召回页里夹带的重复 token，而"未被选中的 token 可以屏蔽、但多召回通常有益精度"这句话隐含了一次未经测量的取舍：多召回的 token 参与 attention 会改变输出分布。既然论文的卖点是"让稀疏方法可部署"，缺少精度验证就无法确认页级改造对算法语义是中立的——尤其它按页召回，必然引入 baseline 逐 token 召回时没有的额外 KV。
5. **ρ 这个旋钮没有系统评估**。算法 1 里 θ = ⌈ρ·ξ⌉ 直接决定"一页值不值得命中"，是带宽与精度的实际旋钮；默认取 60%，图 10 只给了它对吞吐的曲线。推荐值随负载（页大小、命中分布、KV 预算）如何变化，论文没有给出依据，也没有给出跨负载的调参规则。
6. **成本没有归一**。OP Block 是复制出来的页，Sub BM 还要私有 GPU 池与两个 CPU 池，因此 OPKV 与 baseline 处在不同的显存/内存预算上。论文的说法是"合理的额外缓存"下划算，但没有报告每 token 的额外字节占用或 GB 搬运量的绝对值，跨系统比较时会高估自身优势。

## 关联脉络

- **在 [[KV-Cache]] 与 [[Sparse-Attention]] 之间补上系统层**：稀疏注意力研究的是"哪些 token 重要"，本篇研究"选出来之后怎么在分页系统里把字节搬回来"。这条分工与 [[Memory-Tiering]] 的分层思想一致，只是层级被限定在 GPU/CPU 两档，且换入换出由层内选择驱动而非固定策略。
- **对 [[Cache-Eviction]] 的一个反例**：LRU 在这种负载上失效、S3FIFO 最优，原因在于可复用对象集中在紧邻的上一个 iteration（一次性命中），而不是"最近被访问过的将来还会被访问"。这为"通用缓存策略不能直接照搬到 KV 召回"提供了具体证据。
- **实现底座是 [[vLLM]]**：扩展 PagedAttention backend 接受 mask、给 Cache Engine 加页级原语，同时保持原有调度命令可用；`free` 把 Ordered Block 还给 BM 后可继续用于前缀缓存，因此与 [[Prefix-Caching]]、[[CacheBlend]] 的跨请求复用处在不同层次（本篇处理请求内的细粒度召回），可以叠加。
- **同批次对照（都在 attention 层省字节，但尺度不同）**：[[BLASST-MLSys26]] 在 kernel 内按在线 softmax 的固定阈值跳块（prefill 1.62×、decode 1.48×），不做任何 KV 迁移；OPKV 的插件位点正好可以承载这类 block/token 级选择，两者的边界是"页在不在显存里"。
- **同批次对照（kv-memory 方向的另两条路）**：[[MAC-Attention-MLSys26]] 反向从"重读"入手，复用相似查询的已算注意力（128K 延迟降超 60%）；[[LocalityAware-BeamScheduling-MLSys26]] 则利用 token 内与 beam 间局部性重排执行顺序以减少搬运（3.4–9.7×）。三篇姿态各不相同：一个减少重读、一个重排搬运顺序、一个让搬运走页级快路径。
