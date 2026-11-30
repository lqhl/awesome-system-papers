---
type: paper
title: Hippocampus：面向智能体的高效可扩展记忆模块
full_title: "Hippocampus: An Efficient and Scalable Memory Module for Agentic AI"
venue: MLSys
year: 2026
source_pdf: "[[d645920e395fedad7bbbed0eca3fe2e0.pdf]]"
source_md: "[[d645920e395fedad7bbbed0eca3fe2e0.md]]"
tags: [agent-memory, succinct-data-structures, wavelets, hamming-search, anns, rag, long-context-inference]
updated: 2026-11-30
---

# Hippocampus：面向智能体的高效可扩展记忆模块

> **原题**：Hippocampus: An Efficient and Scalable Memory Module for Agentic AI

## 核心问题与洞察

智能体需要跨会话的持久记忆，而 LLM 的上下文窗口有限，且存在「Lost-in-Middle」式的长 prompt 精度衰减（§1）。现有外部（contextual）记忆系统无论走 RAG 稠密向量、知识图谱，还是两者的混合，都在读写两端付代价：写入要做 embedding 生成与预处理（摘要、改写），检索要做高维相似度计算或多跳图遍历。

论文先用测量把「瓶颈在哪」钉死（§2.2，图 3、图 4）：在 LoCoMo 上评了 ReadAgent、MemoryBank、MemGPT、A-Mem、MemoryOS、MemOS 六个 SOTA 模块，结论是**没有系统能同时占住「高 F1 + 低 token + 低延迟」**——MemGPT/A-Mem 精度好但慢且贵，MemoryBank 快但精度崩掉。延迟拆解指出根因：**search 阶段主导总时延**，ReadAgent 的向量相似度搜索占 85%，MemoryBank 占 81%，A-Mem 与 MemoryOS 也分别占 48% 与 47%。换句话说，不管上层架构怎么设计，**检索基底本身就是瓶颈**，而且在 observe–plan–act–learn 反复读写时会复合放大。

洞察因此是「换表示」而不是「换索引参数」：LLM 原生就在整数 token-ID 序列上工作，那就别把它先转成浮点稠密向量再检索。论文用两条并行流替换掉 embedding：**无损 token-ID 流**用于精确重建内容，**二进制语义签名**用于近似语义搜索；两条流由同一个数据结构——Dynamic Wavelet Matrix（DWM）——共索引，从而把检索压到压缩域上的位运算（§1、§3.1）。这是一个明确反对「embedding-heavy」的设计宣言：不追求语义表示的最优，而追求「近似够用 + 可以在压缩态直接算」。

## 核心设计

### 1. 双流共索引架构（§3.1，图 5、图 6）

构建侧：原始文本做内容序列化得到规范 token 序列，同时抽元数据（LoCoMo 上是说话人/角色、时间戳、该话语在 token 列表中的起止下标 `α`、`β`）。token 序列的每个 token-ID 转成二进制并按位纵向堆叠成 **Content DWM**；并行的 Random Indexing 模块为每个 token 算出低维二进制哈希，形成 **Signature DWM**。Content DWM 的第一行兼作入口级索引，标记每条记忆的 `α`/`β`。

这套拆分的直接后果是 ingest 路径上**没有任何 LLM 调用**：不需要为写入生成 embedding，也不需要摘要或记忆改写，这是它能把建库做到零 token 的原因（附录 E）。代价是语义信号只能来自「token 在滑动窗口内的共现」这一层，比稠密 embedding 的表达力弱，需要靠后面的重排与元数据验证补精度。

查询侧：先用轻量 LLM prompt 从自然语言 query 里抽关键词，关键词经同一套 Random Indexing 变成签名，在 Signature DWM 上做 Hamming 距离近似搜索，得到候选元数据块；再用候选里的 `α`、`β` 作为直接指针回 Content DWM 取出全分辨率 token 并 detokenize。即「**先用便宜签名做粗筛，再用精确下标做无损重建**」，两级结构把一个高维近邻问题拆成「位运算过滤 + 整数定位」。

### 2. Dynamic Wavelet Matrix：把静态结构改成 append-only（§3.2）

经典 Wavelet Matrix 是静态的、单序列的：重建成本在长程部署下不可接受，也没有原生的异构序列共索引能力。DWM 的改动是支持增量 append。给定字典大小 `σ`，每个符号用 `⌈log2 σ⌉` 位表示，于是 DWM 是一个 `⌈log2 σ⌉ × n` 的位矩阵，第 k 行 `Bk[i]` 存符号 `S[i]` 的第 k 位。

append 一个符号是自上而下走 `l` 层：把最高位写到 `B0[Pos]`；若这一位是 0 就到下一层的「零侧」，位置由 `rank0` 给出；若是 1 则位置为 `Z1 + rank1(...)`（`Z1` 是该层 0 的总数，即「一侧」的起始偏移）；逐层重复到最低位。单次 append 是 `O(l)` 即 `O(log σ)`，位向量上的 rank 是常数时间。rank/select/access 三个原语都保持对数复杂度。

### 3. 检索：最小频签名驱动 + Hamming ball（§3.2.2、§3.3，算法 1–3）

给定查询签名集合 `{c1, …, cm}`，先用 `rank(ci, n)` 挑出**出现次数最少的签名 `cmin`**，枚举它的每一次出现（`select(cmin, j)` 得到全局位置 `i`），用元数据区间 `[α, β]` 定位到所属记忆条目，再用 `rank(ck, β) − rank(ck, α) > 0` 快速验证其余关键词是否落在同一 span 内。这样只扫最稀有的那个词，避免对每个关键词都全表扫描。

`access(i)` 用来重建内容：从顶层开始读 `B0[i]` 得最高位，按 0/1 把位置映射到下一层的 `rank0` 或 `Zk + rank1`，逐层下降收集 `l` 位，最后 `SymbolFromBits` 还原 token-ID；对 `[α, β]` 区间逐位置 access 后 detokenize 就得到原文。

另一个原语 `select(c, j)` 是 rank 的逆运算：先用 rank 全程走到 `i = n` 拿到 `occ = pR − pL`，把 j 映射成最低层的位置 `p = pL + (j − 1)`，再逐层向上「提回」——第 k 位为 0 时 `p ← select0(Bk, p + 1)`，为 1 时 `p ← select1(Bk, (p − Zk) + 1)`，最终得到该签名在 `S` 中的全局位置。检索只枚举最稀有签名的出现，正是靠这两个原语在压缩域内完成。

签名本身怎么来（§3.3）：每个 token 初始化一个稀疏随机基向量 `rv ∈ {−1, 0, +1}^D`，恰好 `t` 个非零（一半 +1 一半 −1），全程固定。随着对话流到达，对每个 token 取其滑动窗口 `W(i)` 内所有基向量求和得到上下文 embedding `ei = Σ rS[j]`，于是同一个 token 在不同上下文中处于不同语义状态。为省成本不哈希全部 `D` 维，只取激活最强的 `d` 个分量（`d ≪ D`）：`Ii = Top-d(|ei|)`，由此形成 `d` 位二进制签名。查询时对候选签名做 XOR 再 `POPCOUNT`（CPU 原生指令，常数时间）得到 Hamming 距离，只保留距离不超过阈值 `r` 的候选——即在一个 Hamming 球 `{si | HammingDist(sq, si) ≤ r}` 内搜索。

## 关键证据

平台：HPE DL380a Gen11，2× Intel Xeon Platinum 8470、4× NVIDIA H100、1 TB DDR4，Ubuntu 22.04.5 / Python 3.10.12 / PyTorch 2.7.0 / CUDA 12.9（§4.1）。benchmark：LoCoMo（单跳、多跳、时序、开放域四类任务，单条对话可达约 32 个 session、约 600 轮、平均约 16K token）与 LongMemEval-S / -M（500 条问题、多 session 历史）。指标：F1、BLEU-1、LLM-as-a-Judge（1–5）、每查询平均 token 消耗、平均总时延及其中的纯 search 时延。

- **时延**：LoCoMo 上平均约 **1.08 秒**，而 MemGPT 约 **33.6 秒**——即摘要里的「最多 31×」（图 8）。而且 Hippocampus 自身时延里 search 只占很小一部分，对照系统的 search 常占总时延 80% 以上。
- **token 开销**：每查询平均只读约 **1.3K** token，对比 MemGPT 约 **16.9K**、MemoryOS 约 **8.1K**（图 9）。来源是它扫的是紧凑位签名，只在命中后才重建 token-ID。
- **LoCoMo 精度**：时序推理 F1 约 **38.3**（MemGPT 26.5）；开放域 F1 **48.4**（MemoryOS 41.5）；LLM-as-a-Judge 在所有类别里最高（约 3.0–3.3）；而走「牺牲搜索开销换速度」的 MemoryBank 各任务 F1 均低于 10（表 1）。
- **LongMemEval-S**：六个任务（单 session 偏好、单 session 助手、时序推理、多 session、知识更新、单 session 用户）上精度均为最高或接近最高，同时端到端检索时间贴近图 10 的下沿、每查询 token 预算远小于基线（表 2、图 10、图 11）；LongMemEval-M 趋势一致（附录 C，表 3）。
- **构建成本**（附录 E，表 5）：LoCoMo 上建库只要 **6.70 分钟**、**零 LLM token**；比该表里最快的基线 A-Mem 快 **5.3×**，因为 ingest 路径完全不调 LLM（token-ID 流 + 二进制签名）。
- **参数敏感性**（附录 D，图 12、表 4）：扫 `D ∈ {256, 512, 1024, 2048}`、`d ∈ {16, 32, 64, 128}`。搜索时间随 `d` 大致线性（`d` 翻倍时间约翻倍），`D` 影响弱；而 `D` 与 `d` 增大都会提升 F1/BLEU/Judge，但边际收益递减——作者据此把 `D`、`d` 描述为一个容量与延迟的折中旋钮。

## 隐含假设与批判性分析

1. **「线性可扩展」既是卖点也是上限。** 附录 F 自陈 Hamming 球搜索要对每条已存签名逐一做 XOR + popcount，代价 `O(n · d / w)`，**对 n 是线性的**；对比之下它明确写出 HNSW 这类图的平均查询是 `O(log n)`。因此「随记忆规模线性扩展」的含义是**每查询成本随历史长度线性增长**，而不是索引让查询变亚线性。评测用的 LoCoMo 单条对话约 16K token、LongMemEval 是 500 条问题，离生产环境动辄数月、多用户共享的历史差好几个数量级，线性项还没开始咬人。

2. **检索锚在一个 LLM 抽出的关键词上，对无词面锚点的查询天然不友好。** 查询路径是「LLM 抽关键词 → 关键词转签名 → 用最稀有签名枚举 → 同 span 验证」。这套流程依赖 query 里存在能对应到记忆词面的关键词。聚合类问题（「我一共提过几次」）、纯改写式提问、需要跨 span 组合的时序算术，都缺少可以枚举的稀有锚点。此外 §4.1 把 `Avg. Total` 定义为「从触发记忆召回到检索上下文交付完成」，关键词抽取的 LLM 调用是否落在计时窗口内，文中没有交代，而这一步在真实部署里可能和检索本身同量级。

3. **基线里缺一个「现代稠密检索」的强对照。** 被比较的六系统要么是 prompt 工程的记忆管理机制（MemGPT、MemoryOS、MemoryBank），要么是用 ChromaDB / FAISS 但配置未明示的实现（A-Mem 用 ChromaDB）。论文的立论是「dense vector 检索慢」，但慢的实测对象是这些系统整体，而不是一个调好的 embedding + 重排流水线。附录 F 的理论对比也只说稠密检索常数更大，未给出同硬件同数据的等条件对照。

4. **存储是 append-only 的，没有任何遗忘/覆盖机制。** DWM 只支持 append（§3.2.1 的构造过程只有 `append(s)`，`n` 单调递增），签名与 token 位置写进去就不动。可是 LongMemEval 明确包含 knowledge-update 任务，智能体的记忆里必然存在「这件事后来变了」的情形。论文只靠元数据（时间戳）区分类别，没有描述失效、覆盖或分级淘汰的路径，这与它自己在 §2.2 批评的对象（MemoryOS 的分层替换、MemoryBank 的遗忘曲线）形成反差。

5. **绝对精度并不高，「保持精度」的实际含义是不比基线差。** 时序推理 F1 约 38.3、开放域 48.4，在 0–100 的 F1 尺度上都不算强；LLM-as-a-Judge 约 3.0–3.3（满分 5）。所以摘要里的「maintaining accuracy」应理解为「在把延迟降一个数量级、token 降一个数量级的同时没有掉到基线以下」，而不是「检索质量足够支撑长程可靠记忆」。附录 G 的理论分析也只给出 Hamming 球与余弦相似度的近似等价性（角度 `θ0` 内的向量以不超过 `e^{−O(d)}` 的概率被漏掉），不覆盖多跳组合与时序推理。

6. **内存占用这个最该量化的指标恰恰没有直接报。** 论文反复强调压缩率与存储可扩展性，但报告的是延迟、token 与构建时间；签名与位矩阵在真实规模下的字节数（对比向量库的 `O(nD)`）没有作为一张表给出。`d` 每加一位都线性加检索成本、也线性加存储，这个 trade-off 的绝对数值缺位，读者无法判断「1 TB DRAM 能装下多大的历史」。

## 关联脉络

- [[ANNS]]：这是一个把 ANN 从「浮点近邻」改写成「汉明球内近似成员」的实例——用 LSH 式的随机索引换掉内积，用 CPU 原生 popcount 换掉向量距离计算，代价是查询退化为线性扫描。
- [[RAG]]：检索基底从「chunk + embedding + 向量库」换成「token-ID 流 + 位签名」，同一个「检索后拼 prompt」的外壳下，省掉的正是 RAG 最贵的两段（embedding 生成与相似度搜索）。
- [[Long-Context-Inference]]：论文的动机链条是「上下文窗口有限 + Lost-in-Middle 精度衰减 ⇒ 外部记忆必需」，属于「不扩窗口、而是把窗口外的东西做成可检索基底」这一支。
- [[KV-Cache]]：与 KV cache 形成对照——KV cache 缓存的是注意力中间态、绑定在单次推理内；Hippocampus 缓存的是跨会话的原始 token 与语义签名，两者的生命周期与失效语义完全不同（后者恰恰缺少失效机制）。
- [[AgenticCache-MLSys26]]：同批次论文也在给智能体造缓存，但它缓存的是短程「计划转移」并靠异步 LLM 校验保鲜（原文给出成功率提升 22%、延迟降 65%），与本篇「长期内容记忆 + 位级检索」在同一系统里可能是上下两层。
- [[AccelOpt-MLSys26]]：同样把「记忆」当成能力来源，区别是它存的是优化经验、服务于离线 kernel 生成，而本篇存的是对话内容、服务于在线召回。
