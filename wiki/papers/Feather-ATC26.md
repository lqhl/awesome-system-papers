---
type: paper
title: Feather：权衡批大小与前缀同质性的强化学习 LLM 推理调度器
full_title: "Requests of a Feather Must Flock Together: Batch Size vs. Prefix Homogeneity in LLM Inference"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857087.pdf]]"
source_md: "[[3828523.3857087.md]]"
tags: [llm-serving, prefix-caching, batching, scheduling, reinforcement-learning, kv-cache]
updated: 2026-11-29
---

# Feather：权衡批大小与前缀同质性的强化学习 LLM 推理调度器

> **原题**：Requests of a Feather Must Flock Together: Batch Size vs. Prefix Homogeneity in LLM Inference

## 核心问题与洞察

大语言模型（LLM）的自回归解码（decode）阶段本质上是内存带宽受限的：每生成一个新 token，注意力计算都必须扫描全部历史 token 的 KV cache，在长上下文场景下形成主要性能瓶颈（§1、§2.1）。在 few-shot 提示词、系统提示词与 RAG 等具有高度前缀共享（prefix sharing）的工作负载中，现有服务系统（如 vLLM、SGLang、BatchLLM）通常采取两种优化思路：一是在显存上限内尽可能增大批大小（batch size）以摊薄算力开销，二是借助前缀缓存（prefix caching）或基数树（radix tree）的深度优先遍历提升 KV cache 复用率、减少显存逐出与重算（§1、§2.2）。

然而，作者通过基于 Llama 3 8B 与 NVIDIA RTX 6000 Ada GPU 的受控实验，揭示了现有前缀感知调度器忽视的三大核心规律（§3）：

1. **前缀同质性（Prefix Homogeneity）强决定 decode 局部性与带宽效率（§3.1）**：
   - 当一个批次内的全部请求共享同一长前缀时，并发注意力计算会同步访问连续的 KV cache 区域。一方面，规律的顺序访问使 GPU 硬件预取器能够将连续缓存行从 DRAM 高效预取至 L2 cache（**空间局部性**）；另一方面，同一缓存行在被逐出前可被邻近请求迅速复用（**时间局部性**），核心收益源于 L2 cache 复用而非仅限于单个 SM 的 L1（图 4）。
   - 在双 10K 前缀组、500 请求的批测试中（实验 1，图 4），纯同质批（$f=0$ 或 $1$）带宽利用率比混合批高出 40% 以上；**哪怕仅混入单个异构前缀请求**（$f=0.002$），访问交错便会破坏局部性，导致 decode 吞吐骤降近 2 倍。
   - 在 1–4 级多层前缀树结构下（实验 3–4，图 7–9），吞吐主要取决于**批内所有请求共同共享的顶层前缀长度**；前缀组数从 $N=1$ 增至 $N=2$ 时性能显著下跌，$N=2$ 至 $N=20$ 期间趋于平稳，直至 $N \ge 50$ 超出 HBM 容量后才因缓存逐出再次暴跌。
2. **批大小与前缀同质性存在根本权衡：适度小的同质批优于大而异构的批（§3.2）**：
   - 在解码阶段受限于内存带宽时，增大批大小很快会遇到吞吐饱和点，且同质负载的饱和吞吐和饱和批大小均高于异构负载（实验 5，图 10）。
   - 对 8 组各 100 条 10K-token 请求进行分组对比（实验 6，图 2、图 11）：当仅生成 1 个 token（prefill 主导）时，`1×800` 的最大异构批因 Tensor Core 利用率高而表现最优；随着解码长度增加至 100 tokens，反复扫过 KV cache 放大了局部性收益，**完全同质的 `8×100` 甚至更小的 `16×50` 批吞吐反超 `1×800` 近 2 倍**；仅当批过小（如 `32×25`）时，算力与占用率不足才会导致性能回落。
3. **动态前缀检测的 CPU 调度开销已成关键路径瓶颈（§3.3、表 1）**：
   - SGLang 的 `LPM`、`DFS-W` 与基于 vLLM 块表的 `PAT` 等方法需要在调度关键路径上执行逐 token 比较、动态节点分裂与树遍历。在 2K 请求、10K 前缀的测试中（表 1），`DFS-W` 调度耗时达 92.15 s（占 GPU 执行时间 51.8%），`LPM` 达 46.62 s（31.2%），`vLLM RadixTree` 达 62.95 s（45.2%）；而在长序列极端条件下，树遍历 CPU 开销甚至可达 GPU 执行时间的数倍至 10 倍（§5.3、图 22）。若显式传入前缀组 ID（`vLLM User IDs`），调度开销仅 0.03 s（0.03%），吞吐可从 `vLLM FCFS` 的 436.25 toks/s 提升至 948.54 toks/s。

## 核心设计

基于上述洞察，作者设计了调度层系统 **Feather**（§4、图 12），以纯调度层插件形式集成于 vLLM 与 SGLang，核心由 **Chunked Hash Tree（CHT）** 与 **强化学习（RL）自适应成批停止策略** 两部分构成：

### 1. Chunked Hash Tree（CHT）：$O(\log W)$ 低开销前缀检测（§4.2、图 13）

为避免 radix 树的逐 token 比较与树遍历（最坏 $O(W \times T)$，$W$ 为等待请求数、$T$ 为序列长度），CHT 将前缀匹配转化为集合重叠与最小缺失数检索问题：

- **累积块哈希向量**：将请求 token 序列切分为固定大小 $K$ 的不重叠块（chunk），利用增量 `xxHash-64` 计算每个块边界处的累积前缀哈希，生成长度为 $C = \lceil T/K \rceil$ 的哈希向量（图 13a）。任何两请求在层级 $l$ 哈希相等，即等价于共享前 $lK$ 个 tokens；单条请求入队 `Insert` 仅需 $O(T)$ 扫描并写入哈希到请求的反向索引。
- **核心运行状态**：
  - **Working Set**：维护当前活跃批所覆盖的 `(level, hash)` 集合及引用计数。
  - **Shared Prefix Tip**：增量记录当前所有活跃请求共同共享的最深前缀层级与哈希（对应活跃请求在前缀树上的最近公共祖先 LCA）。
  - **Min-Heap**：以等待请求中不在 Working Set 内的块数（**missing count**）为键建立最小堆；当 missing count 相同时，按请求 ID（到达顺序）排序以防止冷门请求饿死（§5.2）。
- **核心操作与优化**：
  - `FindBest`：直接从 min-heap 顶部跳过过期项弹出缺失数最小的候选请求，复杂度 **$O(\log W)$**，并同时提取加入该请求后的公共前缀损失 $\Delta$ 及在该新深度下可零损失伴随入批的等待请求数 $w$。
  - `AddToBatch` / `Finish`：请求入批（逆序遍历哈希向量）或完成（正序遍历并借助引用计数淘汰废弃哈希）时，通过反向索引增量更新相关等待请求的 missing count 并前/后向移动 Shared Prefix Tip，单次复杂度分别为 $O(C \cdot W_h \cdot \log W)$（$W_h \ll W$）与 $O(C \cdot W \cdot \log W)$。
  - **工程优化**：采用缓存复用未变更状态下的 `FindBest` 结果、以惰性删除取代堆内原地更新、增量维护 Shared Prefix Tip（从 $O(A \cdot C)$ 降至最坏 $O(C)$）以及预分配数据结构消除动态重哈希开销。

### 2. 基于强化学习的批停止决策（§4.3、图 12）

CHT 负责选出“与当前批最契合”的候选请求，而何时停止扩容并立即下发 GPU 执行则交由自适应停止策略决定，以随硬件配置与负载强度动态平衡算力利用率与前缀局部性：

- **MDP 建模与状态/奖励设计**：
  - 每步调度观察离散化状态 $\hat{s} = (\hat{b}, \hat{\Delta}, \hat{w})$（$b$ 为当前批大小、$\Delta$ 为公共前缀损失、$w$ 为新深度下同前缀等待数；$b$ 与 $w$ 采用指数分箱，$\Delta$ 采用粗阈值），输出动作 $a \in \{\text{ADD}, \text{STOP}\}$。
  - 奖励直接采用实际测得的 **decode 吞吐量**（$\mathscr{R} = \mathrm{throughput}_{\mathrm{decode}}$）。论文指出，直接最小化 TBT 会退化为仅调度单请求（`batch_size = 1`）而饿死吞吐，TTFT 则混杂了 prefill 计算与排队噪声；以 decode 吞吐作为奖励可在不暴露底层硬件与模型参数给状态空间的前提下，隐式适配不同 GPU 与模型架构。
- **三种策略实现**：
  - **Heuristic Policy**：静态规则基线（零前缀丢失必加，小批容忍更大丢失，批较大时按阈值结合 $w$ 放宽）。
  - **Contextual Bandit（UCB，主力策略）**：将每步视为独立上下文臂选择，依据式 $\mathrm{UCB}(\hat{s}, a) = \frac{\mu(\hat{s}, a)}{n(\hat{s}, a)} + c\sqrt{\frac{\ln S}{n(\hat{s}, a)}}$ 在利用高回报动作与探索未充分采样状态间权衡。
  - **Q-Learning**：将单次成批过程建模为回合制 RL，采用 $\varepsilon$-greedy 策略与 Bellman 更新。

## 关键证据

作者在 NVIDIA RTX 6000 Ada（48 GB GDDR6，96 MB L2，最大批大小 500）与 A100-80GB 上，基于 Qwen 0.5B/1.5B/8B、LLaMA 3 8B 与 LongChat 13B，以及 L-Eval（2.7K–210.5K tokens）和 LongBench（4K–10K tokens）数据集进行了系统评测（默认配置为 5 个 5K-token 前缀组、100 req/s 泊松到达、200 输出 tokens、32K token budget，采用 UCB Bandit 策略，§5.1–§5.2）：

- **端到端吞吐与延迟（§5.2、图 14–18、图 23）**：
  - **到达率对比（图 14）**：在 100 req/s 下，Feather（vLLM）端到端吞吐约为 `vLLM (FCFS)` 的 **4 倍**，且平均批大小更小（高负载下自动收敛为完全同质批）；TBT 远低于除 `SGLang (FCFS)`（因其极小批大小）外的全部基线，同时 TTFT 也显著低于全部 vLLM 与 SGLang 基线（因同质批加速完成并快速释放槽位，图 23）。
  - **前缀组扩展性（图 15）**：`vLLM (FCFS)` 在 1 至 2 组时即剧烈掉速，超过 20 组后因显存溢出引发缓存逐出与重算；在 100 个前缀组下，Feather 吞吐达到 `vLLM (FCFS)` 的 **10 倍**。
  - **生成长度敏感性（图 16）**：在 1–20 输出 tokens 的 prefill 主导区间，各策略表现接近；超过 20 tokens 后 Feather 持续扩展，在 200 tokens 时达到约 3,800 toks/s，超过 SGLang（`LPM`/`DFS-W`/`FCFS`）**3 倍以上**。
  - **模型规模与共享树深度（§5.2、图 17–18）**：模型越大（注意力开销占比越高），Feather 相对收益越显著，在 LongChat 13B 大前缀组场景下最高取得相比 `vLLM (FCFS)` **22 倍**的吞吐提升；在 1–4 级 radix 树负载下保持稳定高吞吐，而不像 `vLLM (FCFS)` 在引入分支后明显退化。
  - **无共享负载回退与防饿死（图 20–21、图 23）**：当请求间无任何共享前缀时，Feather 的吞吐与 TBT 表现自动与 `vLLM (FCFS)` 持平，不会引入额外性能回退。
- **硬件无关性与前缀感知内核对比（图 19）**：在 A100-80GB 上，纯调度层的 Feather 在全到达率区间均追平或超越专门针对 A100 优化的内核级方案 `PAT`；将两者简单叠加的性能与单用 Feather 接近。
- **CPU 调度开销、DRAM 访存与参数敏感性（§5.3、图 22、图 24–25）**：
  - 在 20K tokens 共享前缀下，SGLang `LPM` 与 `DFS-W` 的 CPU 调度耗时比 Feather 高出约 **1,000 倍**（在更长序列下最高超出 Oracle GPU 执行时间 10 倍），而 Feather 始终保持在 GPU 执行时间的 **1% 以下**（图 22）。
  - DCGMI 监控证实 Feather 取得了最高的平均 DRAM 带宽利用率与最低的总 DRAM 访问量（图 24）。
  - Chunk size $K$ 敏感性测试（图 25）表明，即使将 $K$ 设为等价于精确基数树的细粒度 1，CHT 吞吐也几乎不变且 CPU 开销仍远低于传统基数树。
- **消融实验与在线收敛（§5.4、图 26–29）**：
  - 将 CHT 替换为 Radix Tree 会因 CPU 阻塞导致 GPU 空转、吞吐暴跌与 TBT 激增（图 26）；移除 RL（仅保留 CHT 并不断凑满批上限）在 5 req/s 以上中等负载下吞吐明显落后于完整 Feather（图 27）。
  - 每次更换模型或硬件时 RL 均从零在线学习：在 5 req/s、5 前缀组场景下，UCB Bandit 约 **100 秒**即完成探索并从近 500 的异构批收敛至小同质批（图 28），且在 5→10→20 req/s 阶梯变化负载下能动态放大批大小（图 29）。

## 隐含假设与批判性分析

1. **单卡局部性红利的假设边界与多卡扩展缺失**：论文的全部推理吞吐、DRAM 带宽与 L2 复用验证均限定在单张 GPU（RTX 6000 Ada 或 A100-80GB，§5.1）上，依赖单卡内部的 L2 cache 跨 SM 共享与硬件预取机制（§3.1）。在生产环境常见的张量并行（TP）、流水线并行（PP）以及 Prefill-Decode 分离（PD disaggregation）集群中，KV cache 跨卡切分、节点间路由与通信延迟将介入调度闭环，单机 CHT 与纯基于本地 decode 吞吐奖励的 RL 策略如何扩展尚未得到验证（§6 亦将其列为未来工作）。
2. **均等负载下的尾部公平性与在线探索冷启动开销**：尽管作者通过 `request ID` 打破堆平局及 RL 定期探索来缓解饥饿问题（§5.2），但主评测仅报告了均等前缀分布下的平均 TTFT 与平均 TBT（图 14c、图 23），缺乏高度偏态分布（如少数热门长前缀与大量低频冷门前缀共存）下的 P99 TTFT 或 SLO 违约率量化分析。此外，RL 策略每次冷启动需要约 100 秒的探索期来远离高异构大批（图 28），在短周期突发流量或弹性扩缩容实例上可能造成初期性能抖动。
3. **非严格前缀复用与超参数披露的局限**：CHT 依赖从序列起始位置计算的累积块哈希，只能捕获严格公共前缀；对于多智能体协作或 RAG 中常出现的「系统提示词不同但中后段上下文片段相同」的位置无关 KV 复用（如 [[KVLite-ATC26]] 所关注的多智能体复用场景），CHT 无法识别。同时，论文未给出状态分箱边界、UCB 探索系数 $c$ 及默认块大小 $K$ 的具体取值，也未系统评估同一批内输出长度高度异构时频繁触发 `Finish` 对全局吞吐的影响。
4. **调度层与内核层尚未形成深度协同**：在图 19 中，作者将 Feather 与内核级前缀注意力优化 `PAT` 简单叠加后，性能并未超越单用 Feather。这意味着批内前缀同质后内核层的部分收益与调度层的局部性收益存在重叠，如何围绕同质批重新协同设计注意力内核仍留待探索（§5.2）。

## 关联脉络

- **LLM 推理批调度与干扰消除**：在 [[LLM-Serving]] 与 [[Batch-Scheduling]] 脉络中，Feather 与通过 chunked prefill 缓解 PD 干扰的 `Sarathi-Serve`、通过 PD 分离消除干扰的 `DistServe`、按序列长度分桶的 `BucketServe` 以及动态调批的 `DynamicBatching` 正交（§2.2、§5.1）；其独特性在于将**批内前缀同质性**确立为独立于批大小和显存占用的调度一等信号。
- **KV Cache 前缀复用与低开销索引**：围绕 [[KV-Cache]] 与 [[Prefix-Caching]]，Feather 直接对标 [[vLLM]]（Merkle 式前缀块哈希与 FCFS）及 [[SGLang]]（RadixAttention 及其 LPM / DFS-W 策略），同时呼应面向离线大批量同源处理的 `BatchLLM` 与 `BlendServe`（§2.2），并证明纯调度层 CHT 在无需重写 CUDA 内核的前提下即可击败 `PAT`、`Fast-Tree`、`DeFT`、`ChunkAttention` 等硬件感知内核方案（§2.2、§5.2）。
- **与位置无关 KV 复用的互补**：与同期从语义重算和工作流 DAG 切入的 [[KVLite-ATC26]] 或 [[DAG-KV-ATC26]] 不同，Feather 专注于纯标准前缀共享工作负载下 GPU L2/DRAM 硬件预取局部性与 CPU 树遍历瓶颈的系统级消除，二者分别覆盖「非前缀语义复用」与「大规模同质前缀调度」两类典型场景。
