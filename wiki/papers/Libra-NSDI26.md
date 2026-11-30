---
type: paper
title: "Libra：以微请求为单位灵活划分与调度 LLM 请求"
full_title: "Libra: Flexible Request Partitioning and Scheduling for Serving Unbalanced and Dynamic LLM Workloads"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-ruan-libra.pdf]]"
source_md: "[[nsdi2026-ruan-libra.md]]"
tags: [llm-serving, request-partitioning, pd-disaggregation, chunked-prefill, goodput]
updated: 2026-11-30
---

# Libra：以微请求为单位灵活划分与调度 LLM 请求

> **原题**：Libra: Flexible Request Partitioning and Scheduling for Serving Unbalanced and Dynamic LLM Workloads

## 核心问题与洞察

目标很明确：在 100 ms P99 TBT 约束下最大化 goodput（SLO 内的输出 token 速率）。两种主流架构各占一头（§2.2、图 2）。**共存式**（prefill 与 decode 同实例，配 chunked prefill）吞吐高，但 prefill 批次会打断延迟敏感的 decode，尾延迟不可控，而且 chunk 大小是静态超参。**分离式**把阶段放到独立 GPU 池，干扰没了，但池间配额固定，一旦 prompt/response 比例漂移就一侧空转一侧排队。

论文先用微型基准把「刚性」量化出来（§2.4、表 1，Qwen-2.5-14B、2×A100、100 ms SLO）。prefill 主导（P-8192, D-32）：分离式达成率 100%、p99 TBT 58 ms，但 prefill 卡 MFU 43.2% 而 decode 卡只有 **0.19%**，吞吐 0.83 rps。同一负载共存式能跑到 1.49 rps，可 p99 TBT 是 **352.9 ms**、达成率 **1.73%**——这个吞吐在线上不可用。decode 主导（P-219, D-1467）反过来，分离式的 prefill 卡 MFU 2.09%。

再看真实负载确实在摆动（§2.3、图 3）：Azure Code（分钟级）与 BurstGPT（天级）的 prompt 与 response 量相对「平衡线」（decode 时间恰好等于 prefill 时间的输出长度）上下大幅穿越，且切换很快。

**核心洞察**：问题不是「分不分离」，而是**划分粒度只有实例边界与 prompt 边界这一档**。把切点放到任意 token 位置后，共存（切点 0 或 L）与分离（切点 P）都成了同一决策空间的两个端点，系统可以逐请求选点，而不必为整个集群选一个配置。第二个洞察是均衡律：图 5 显示 1024/1024 的请求切在 1024 时上游 5.6 rps、下游 1.7 rps，整体被慢的一侧绑死；把切点挪到 1358、两侧各 2.5 rps 时系统吞吐最大。

## 核心设计

**微请求抽象（§3.1、图 4）**：请求 `r = (P, D, L)`，切点 `s ∈ [0, L]` 把它分成 `r^α`（token 1..s）与 `r^β`（s+1..L）。微请求是连续的 token 段，可以是纯 prefill、纯 decode 或两者的混合——这正是纯分离做不到的事。

**全局调度（§4.1、Alg.1）**：对每个请求从 `φ = P/(P+D)`（即纯分离）出发做有界二分（K=6），用解析预测器估两侧完成时间 T1/T2，收敛条件是最小化 |T1−T2|，并施加**吞吐均衡约束** |Thpt(g_i) − Thpt(g_j)| ≤ ε（ε=0.5 rps）。预测器维护一个虚拟队列，按各实例近期批组成、最大并发数、「每个活跃请求每轮至少推进一个 token」的规则模拟通过，产出未来 GPU 活动时间线；查表 + LRU 缓存做到微秒级。冷启动先建 prefill/decode 时钟，之后只模拟 delta，因此每请求 O(1)，作者称与「拥有完美未来信息的离线 oracle」差距在 1% 以内。路由用 least-loaded 加轮转打破平局。

**局部调度（§4.2、Alg.2、图 6）**：先无条件放入全部 decode（延迟关键），据此算出平均上下文长度与 decode 数，反查 profile 表 `(plen, ctx, dnum, time)` 得到「还能塞多少 prefill token」的预算 M，再按到达顺序贪心填充。判据是 **LCU（Latency-Constrained Utilization）点**：延迟曲线与 SLO 线的交点，其横坐标是能安全并发的 decode 数，向上读到的就是对应吞吐。图 6 显示 LCU 点随 prefill 长度显著移动——这就是「批组成而非批大小才是旋钮」的证据。

**chunk 级 KV 传输（§4.3、图 7）**：微请求会带来比粗粒度分离更频繁的跨实例搬运（正文举了推理任务里 3× 的例子）。技巧是利用 KV 的 append-only 性质：完成的 chunk 不可变、无需一致性，可以边算下一个 chunk 边 DMA 推给对端。传输走 NCCL/Mooncake 这类 RDMA 库，放置用 ZeroMQ 轻量控制。相比层/迭代级方案粒度更细，非重叠传输降低 **94%**。

**多切分推广（§4.4）**：CoT 请求的 think 段不对用户可见，可以给更松的 SLO，于是切成 prefill / think / decode 三段分别调度。

实现是在 vLLM 上约 4K 行 Python（§5）。输出长度预测不追求准：调度只看相对执行时间，并留 20 token 的保守余量。

## 关键证据

平台（§6.1）：两台服务器各 4×A100-80GB、4×200 Gbps ConnectX-6 RoCE、机内 NVLink 600 GB/s；Qwen-2.5-14B/32B/72B；Poisson 到达；Azure Code、BurstGPT、arXiv Summarization、Mini Reasoning。基线是 vLLM v0.7.2 的两种配置：共存式用 chunked prefill（chunk 在 256–2048 间按负载调优）与 PD 分离（v1）。

- **goodput（§6.2、图 8）**：全设定优于两条基线，最高 **+91%**（相对共存）与 **+61%**（相对分离）。Mini Reasoning 上共存式本身就很强（prefill 占比小），Libra 的相对优势收窄——这是最重要的收益边界。
- **TTFT（表 2）**：prefill 型负载上 12.6 vs 23.8 ms（BurstGPT，-47%）、68.5 vs 83.9 ms（arXiv，-18%）；decode 型负载反而略差（0.088 vs 0.058 ms），仍远低于 SLO。
- **服务容量（§6.3、图 9）**：平均 **2.37×** 共存、**1.37×** 分离；AzureCode 上最多 **3×**。
- **混合负载（§6.4、表 3）**：50% BurstGPT + 50% Azure Code，容量 7.4 vs 4.6 / 5.9 rps，goodput 473.84 vs 316.32 / 399.31 token/s（相对共存 +49%、相对分离 +20%）。
- **消融（§6.5、图 10、表 4、表 5）**：关掉 SLO 感知批组成后 TBT 最坏破 175 ms、只有 **52%** token 落在 SLO 内；打开后达成 **99%**。调度开销 <**0.51%**（<18 ms/请求）。输出长度预测在 σ=100 时 goodput 只降 **2.9%**。
- **非对称 TP（§6.6、表 6）**：per-GPU goodput 86.8 vs 4P1D 68.8 / 2P1D 73.2 / 1P1D 65.1 / 1P4D 33.1，提升 **18.6%–74.2%**。
- **CoT 三切分（§6.7、表 7）**：260.01（分离）→ 336.16（两切）→ 366.43（三切），合计 **+41%**。
- **H100 与严格 SLO（§6.8、表 8）**：DP 对照下 Azure 712.4 vs 587.5、Mini Reasoning 7090 vs 6014.2；50 ms SLO 下 Azure 608.0 vs 259.7（共存）/ 397.2（分离），即 **+134% / +53.1%**。

## 隐含假设与批判性分析

1. **微基准与正式实验的基线强度不同**。表 1 里共存式的「1.73% 达成率」用的是 2048 静态 chunk、2 卡；正式实验把 chunk 在 256–2048 间逐负载调优过。读者很容易把微基准的极端数字当成系统级结论，而真实差距要小。
2. **两处表格引用错位**。§6.7 正文写「As shown in Table 6」，但 CoT 数据在表 7（表 6 是非对称 TP）；§6.5 里「sensitivity analysis（Table 5）」与前文的表 4 引用也交错。这是原文的编号疏漏，核对数字时必须按内容而非编号。
3. **「近最优」依赖离线查表**。预测器查表的维度是 (prefill 长度, decode 数, 上下文长度)，换模型/换硬件/换 TP 度都要重扫；论文只给了输出长度预测误差的敏感性，没给「批组成落在查表未覆盖区间」时如何退化。
4. **均衡约束的 ε 是绝对值**。0.5 rps 在小集群上合理，但在几十卡规模下相对误差极小、二分步数 K=6 可能不足以收敛；ε 与集群规模、与二分预算的耦合没有讨论。
5. **对手都是「静态配置」**。分离式的 1P:1D 是两卡唯一选择，非对称 TP 给了更强的对手但仍落后；最强的对手应该是「按负载在线伸缩 P:D 比例的自动扩缩容」，论文只用「改并行策略有额外开销」一句带过，没有实测。
6. **KV 传输的适用面被 NVLink/RDMA 限定**。作者称「传输延迟比计算小 1–2 个数量级」，这是 C2C/RDMA 的量级；跨机架、跨区域或高并发时 chunk 频率上升，这笔成本会放大，论文只有同机与同集群两机的结果。
7. **规模与租户维度缺失**。最大 8 卡、两机；没有多租户优先级与配额，也没有讨论切分后前缀缓存归属谁——微请求 `r^β` 落到另一实例时，它的 prefix KV 需要重算还是搬运，没有任何说明。
8. **goodput 的收益有一部分来自 TTFT 而不是 TBT**。局部调度把 decode 无条件先放，prefill 只能吃剩余预算；在 prefill 占比高的负载里这会拉长 TTFT（表 2 证实 prefill 型负载 TTFT 是改善的、但那是全局均衡带来的），缺少对「prefill 饥饿」的单独分析。

## 关联脉络

- **阶段调度谱系**：Orca 的迭代级调度是共同底座；chunked prefill（Sarathi-Serve）与 POD Attention 是共存式一侧的极致；DistServe / Splitwise / Mooncake 是分离式一侧的代表。折中派有 TaiChi（按 P-heavy/D-heavy 分实例）、WindServe（CUDA stream 级共享）、Semi-PD（SM 级控制）、Adrenaline（把 decode attention 卸载到 prefill 实例）——它们的共同上限是「切点在 prompt 边界或实例边界」，Libra 的差别就在把这个限制拆掉。
- **技术族归属**：[[Disaggregated-Serving]] 的粒度之争、[[Chunked-Prefill]] 的静态 chunk 缺陷、[[KV-Cache]] 的 append-only 与跨实例搬运、[[RDMA]] 与 [[NCCL]] 的传输层、[[LLM-Serving]] 的 goodput 度量。
- **同批对照**：[[FastServe-NSDI26]] 在实例内用抢占消除队头阻塞，Libra 在实例间用切分消除不均衡，两者作用于不同层、可以叠加；[[Agentix-NSDI26]] 把优先级提到程序级，与 Libra 的请求内切分正交；[[Symphony-NSDI26]] 处理算存解耦下的 KV 搬运提示，与本文的 chunk 级传输是同一类「把搬运移出关键路径」问题；[[JITServe-NSDI26]] 面对的是本文回避的那部分——长度信息不精确。
- **可迁移判据**：「先找均衡点、再谈调度策略」这条对任何流水线式系统都成立：多阶段流水线的吞吐由最慢阶段决定，因此划分点应使各阶段完成时间相等，而不是按逻辑角色划分。这条判据同样适用于 [[Model-Parallelism]] 的 PP 切分与 [[Disaggregated-Memory]] 的计算/内存配比。
