---
type: paper
title: SuperInfer：超级芯片上 SLO 感知的轮转调度与内存管理
full_title: "SuperInfer: SLO-Aware Rotary Scheduling and Memory Management for LLM Inference on Superchips"
venue: MLSys
year: 2026
source_pdf: "[[8f14e45fceea167a5a36dedd4bea2543.pdf]]"
source_md: "[[8f14e45fceea167a5a36dedd4bea2543.md]]"
tags: [llm-serving, kv-cache, slo-aware-scheduling, memory-tiering, nvlink-c2c, superchip]
updated: 2026-11-30
---

# SuperInfer：超级芯片上 SLO 感知的轮转调度与内存管理

> **原题**：SuperInfer: SLO-Aware Rotary Scheduling and Memory Management for LLM Inference on Superchips

## 核心问题与洞察

高请求率下 KV cache 会迅速吃满显存，未到达的请求堆在等待队列里，形成 head-of-line（HOL）阻塞。已有的 SLO 感知调度器（Sarathi-Serve、LTR、SOLA 等）靠优先级重排压缩排队延迟，但它们最终受限于片上显存容量——装不下的请求无论怎么排都进不了 GPU。于是有了卸载（offloading）路线，把 KV cache 或部分权重换到 CPU 内存。

论文把这条路线上的两个缺陷量化了（§3）：

1. **卸载策略是 SLO 无感知的**。生产框架里常见两种静态策略：Waiting-First（新到的优先，抢占正在跑的）与 Swapped-First（把换出的请求立刻捞回来）。图 1 显示 WF 压低了 TTFT 但把 TBT 拉得很长（运行中的请求被长时间暂停），SF 保护了 TBT 却退化成 FCFS、换出空间利用率低。两者都是「用一个 SLO 换另一个」。
2. **PCIe 带宽从根本上不够**。图 2 表明换出带宽一旦超过 PCIe Gen5x16 单向上限，TTFT 与 TBT 的尾部都会显著下降；也就是说尾部延迟的两大来源——等待队列积压与请求在换出态停留过久——都被 PCIe 带宽直接钉住。带宽不足造成两个后果：积压清不快（新请求继续排队，TTFT 违约），以及换出队列里出现新的 HOL 阻塞（恢复太慢，TBT 违约）。

GH200 这类 Superchip 用 NVLink-C2C 把 GPU 与 CPU 紧耦合，双向 900 GB/s，比 PCIe 高一个数量级。但直接移植 PCIe 时代的卸载机制会得到反直觉的结果：vLLM 的卸载引擎在 GH200 上实际只跑到约 10 GB/s，不到理论峰值的 5%（图 4，三个模型一致，与总传输 token 数无关）。细粒度全双工带宽刻画（图 5）显示 C2C 在约 200+200 GB/s 饱和——瓶颈不是 C2C，而是 Grace DRAM：每个 NUMA 节点 384 GB/s，且 DRAM 是半双工的，所以并发 D2H 与 H2D 合计被压在约 384 GB/s。**可达 200 GB/s、实得 10 GB/s，差距在软件栈**。

作者的重新定义是：把 LLM 服务栈看成 GH200 上的一个操作系统（图 7）——请求是线程，Hopper HBM 是片上 cache，Grace DRAM 是主存，KV cache 是线程数据。于是问题从「静态分配显存」变成「动态调度 GPU 执行」，抢占从事后补救变成主动的时间片轮转，而轮转的判据是 SLO 进度而不是固定量子。

## 核心设计

### 1. RotaSched：从被动抢占到主动轮转（§4.2.1）

现有系统的被动抢占只在 KV 需求超过显存时才触发；只要显存够跑当前请求，即使等待队列里一堆请求快要违约也什么都不做。SuperInfer 引入 **rotary 状态**：请求在 GPU 上的进度暂停、KV 换到 CPU、等待下一次轮转。由此形成一个由 SLO 驱动而非固定量子驱动的分时结构。

### 2. 虚拟滞后时间 VLT（§4.2.2）

直接套用 EEVDF 的 lag 不可行：OS 的上下文切换是轻量的（由硬件负责 cache 填充），而 LLM 的轮转要付 GPU-CPU 的 KV 传输；且 LLM 要同时管两个敏感度不对称的目标（TTFT 与 TBT）。

VLT 度量请求相对其 SLO 进度的偏离，是整个调度器的「通货」：VLT 越正越该优先执行，越负越该被换出。运行中的请求 VLT 为负并随运行递减（越负表示越「超前」）；等待与轮转中的请求在容差内 VLT 为 0，超出容差转正并随等待时间增长（越正表示越「滞后」）（图 8）。三个可调参数：

- `α ≥ 0`：TBT 相对 TTFT 的敏感度权重。TBT 对短延迟更敏感（100 ms 对 TBT 是大事，对 TTFT 尚可），所以通常 `α ≥ 1`。
- `β_B, β_F`：TTFT 与 TBT 的容差系数，越大表示对违约越宽容。

### 3. Largest-VLT-First（LVF，§4.2.3）

每次引擎迭代四步（算法 1、图 10）：

1. **争用检查**：若 HBM 装得下所有请求的 KV，直接回落 FCFS。
2. **排序**：算全部请求的 VLT 并降序排列，脆弱于违约的等待/轮转请求在队头，运行中的抢占候选在队尾。
3. **优先**：给定传输预算 `B_xfer` 与空闲 HBM 块数 `B_HBM`，从队头取 VLT 非负且块数放得下的请求，直到 `B_xfer + B_HBM` 用完。
4. **抢占**：还差 `B_swap` 块就从队尾往前抢占 VLT 为负的运行中请求，凑够为止。

关键在 `B_xfer`：它限制每次迭代能换多少块，直接对应该平台的换出带宽。NVLink-C2C 让 `B_xfer` 可以取得很大，这正是积压能被快速清空的原因（图 21 显示更大的 `B_xfer` 显著降低 P99 TTFT 与 TBT）。

### 4. DuplexKV：让 C2C 跑满全双工（§4.3）

**为什么利用率低**（§4.3.1）：PagedAttention 把每个请求的 KV 打散成固定大小块（如 16 token），每层各自成块，于是同一层同一块内的 KV 构成最大的连续区间，称为 segment，`S_seg = P × C`。以 Qwen2.5-32B 为例（`N_L=64`、`P=16`），单 segment 只有 64 KB，而完整一块跨 64 层是 4 MB。每个 64 KB segment 都要一次独立的 `cudaMemcpyAsync`；图 5 显示 C2C 只有在传输量 ≥ 8 MB 时才跑到约 200 GB/s 单向，低于该阈值急剧下降，≤ 64 KB 时不足 10 GB/s。此外 `cudaMemcpyAsync` 内部就是一个轻量 kernel，`S_seg ≤ 4 MB` 时其启动时间已经超过传输时间（图 12）。**PagedAttention 高效利用了显存，却把 C2C 卡在低效区间**。

三项机制：

- **eager block rotation（消除数据竞争）**。朴素做法是开两条 CUDA stream 并发 H2D 与 D2H，但换入的目标 HBM 块可能正是换出要释放的源块（图 13 左），于是必须串行化。DuplexKV 利用「KV 是增量生成」这一事实把块分成 **dirty**（部分填充、生成中会继续写）与 **synced**（已填满、请求结束前不再写）：synced 块在**抢占发生之前**就后台提前换出到 DRAM，并标记为已同步；真正被抢占时只剩最后一个 dirty 块需要换出，HBM 里的 synced 块可以直接丢弃（DRAM 已有有效副本，靠 CPU 侧复制保证正确性，所以不额外增加 HBM 压力）。一个轻量 block table 跟踪每块的状态与驻留位置。
- **block-first 布局 + 批量传输**。把 KV 存储从 layer-first 改成 block-first，使同一块的所有层连续，`N_L` 个小 segment 合并成一块大区间（Qwen2.5-32B 上 64 KB 变成 4 MB）；同时扩展 PagedAttention kernel 支持新布局与步长（块 i 到 j 的跨度从 `(j-i)·S_seg` 变成 `(j-i)·N_L·S_seg`），并把同方向的多次拷贝合并成一次 `cudaMemcpyBatchAsync`，消掉逐 kernel 的启动开销。
- **跨迭代流水**。第 t 次迭代 GPU 执行第 t-1 次准备好的 batch，同时 host 侧调度器与 DuplexKV 准备第 t+1 次的 batch，把传输与调度延迟藏到模型执行后面（图 15）。

## 关键证据

测试床 GH200 NVL2（每 Superchip 144 GB HBM + 480 GB DRAM，用 numactl 固定 NUMA 亲和），实现在 vLLM v0.6.6.post1 上（Python + C++）。模型 LLaMA-3-8B、Qwen2.5-32B、Mixtral-8x7B；数据集 ShareGPT 与 LMSYS-Chat-1M；到达间隔按泊松分布。基线：vLLM（V1 引擎）、TensorRT-LLM v1.1.0、LightLLM、LTR、NEO（不支持 MoE）。RotaSched 参数 `α=3, β_B=0, β_F=0.5, B_xfer=2400`，TTFT SLO 5 s、TBT SLO 100 ms，480 GB DRAM 中划 400 GB 给 KV 卸载、留 80 GB 给 OS 与运行时。

- **主结果（图 16）**：高请求率下 TTFT SLO 达标率比 SOTA 系统最高提升 **74.7%**，同时 TBT 达标率持平或更好、吞吐相当。LTR 的 TTFT 达标率最高但明显牺牲 TBT（其静态 deadline 优先级无法兼顾两者）；TensorRT-LLM 的 TBT 达标率有竞争力但 TTFT 在高请求率下显著退化（依赖惰性抢占，且显存压力下会拖延新请求的 prompt 处理）。
- **带宽账本（表 1，正文叙述数字）**：双向传输 16 GB（每方向 8 GB，对 Qwen2.5-32B 即 32,768 token）时，朴素逐 segment 拷贝只跑到理想带宽的 **5.6%**，端到端时间是指标下限的 **37.4×**；合并 segment 后降到 3.6×、再合并 kernel 后 1.4×（受数据竞争限制仍只能单向串行）；完整 DuplexKV 达到 **1.1×**，接近理想的全双工 DRAM 带宽（半双工 384 GB/s，即每方向 192 GB/s 并发）。
- **模块消融（图 17）**：只开 RotaSched、用小预算（`B_xfer=300`，对应旧引擎的带宽不足）也能明显减少 TTFT 违约且 TBT 持平；但强行用大预算配旧引擎（`B_xfer=2400`）会让 TBT 达标率显著下降，因为慢传输成为关键路径、无法与计算重叠；完整版才同时吃到两者的好处。也就是说**调度器与传输引擎是配套的**，单独拿一个都会打折。
- **重叠有效性（§5.3.4）**：全部实验中因重叠未完成而导致执行停顿的迭代只占 **0.021%**；平均调度 7.63 ms、KV 传输 15.8 ms、模型执行 69.82 ms，前两者远小于后者，所以开销被有效隐藏。
- **吞吐（图 23）**：与 vLLM 相当或略好，高请求率下最多 **29.2%** 提升。解释是常规卸载下「长请求长时间霸占显存」会让新请求失去 chunked prefill 的并发机会，而快速轮转给 prefill 请求更多拼批机会。
- **多卡（图 22）**：TP=2（NVLink 900 GB/s）下 Qwen2.5-32B 与 Mixtral-8x7B 两个模型、两个数据集都保持领先，因为 RotaSched 与 DuplexKV 不引入额外的 GPU 间流量。
- **参数敏感性（图 18–20）**：`α` 越大 TBT 越好、TTFT 越差，`α=3` 是平衡点，`α ≤ 1` 适合 TTFT 敏感任务，继续增大 TBT 收益递减而 TTFT 明显恶化；`β_F ≥ 2` 会让 P99 TTFT 陡增而 TBT 几乎无收益；`β_B` 增大会恶化 P99 TBT，因为轮转请求的 VLT 变小、恢复优先级降低。

## 隐含假设与批判性分析

1. **最相关的基线被排除在评测之外**。Pie 是唯一已发表的、在 GH200 上做 GPU-CPU KV 溢出的系统，也是本文最近的前作，但因为「缺乏公开代码」未被测；HeteGen 与 Select-N 同样缺席，FlexGen 因缺 PagedAttention 与 chunked prefill 被排除，NEO 不支持 MoE。于是「state-of-the-art」的比较集是「能跑起来的那些」，而真正共享同一硬件前提的那个工作没有数字。74.7% 这个数字的参照对象因此不是最贴近的对手。
2. **SLO 阈值固定为 TTFT 5 s 与 TBT 100 ms，全文只在这一个点上比较达标率**。5 s 的 TTFT 门槛相当宽松，而这项工作的核心主张是「高请求率下保持响应性」；如果换成 1 s 或 500 ms，RotaSched 那种「把运行中的长请求换出去」的激进策略会立刻在 TTFT 与 TBT 之间暴露更尖锐的取舍。论文没有做 SLO 紧度扫描，也没有报 absolute P99 秒数（图表以达标率为主），读者无法判断「达标」到底意味着多快。
3. **参数是手工设定的，且敏感性曲线很陡**。`α`、`β_B`、`β_F`、`B_xfer` 四个参数全部由部署者给定，论文明确说「SuperInfer 不尝试关联或预测查询分布」，参数只控制「观察到压力后反应多激进」。图 18–20 显示 β_F ≥ 2 时 P99 TTFT 陡增、β_B 增大时 P99 TBT 恶化——也就是说这套调度把调参负担转嫁给运维，而参数错配的代价直接落在尾部延迟上。
4. **eager rotation 在「不抢占」的情况下也要付传输成本**。synced 块在抢占发生之前就提前换出，如果请求最终没被抢占，这些传输就是纯开销；论文的辩护是平均传输 15.8 ms 远小于计算 69.82 ms。但这个平均值掩盖了尾部：报告的是「0.021% 的迭代发生停顿」这一按迭代统计的比例，而不是 P99 TBT 的分解，无法判断传输峰值与计算峰值重合时的行为。此外这条路径依赖 CPU 侧复制来保证正确性，隐含前提是 Grace DRAM 容量充裕（评测里给了 400 GB 专用）。
5. **收益的可移植性受限于封装形态**。C2C 全双工、半双工 DRAM、384 GB/s per NUMA 都是 GH200 封装级的性质；PCIe 型 GPU 与跨节点部署拿不到这套收益，而论文的 TP=2 实验仍在同一台 NVL2 机箱内（NVLink 900 GB/s）。更关键的是，DuplexKV 的收益本质是「把 segment 从 64 KB 放大到 4 MB」，这对任何有传输粒度阈值的互连都成立，但阈值位置不同、能拿到的绝对带宽比也不同——论文没有给出「离开 C2C 后收益如何衰减」的曲线。
6. **负载与模型集不含长上下文**。三个模型（8B、32B、8x7B）配 ShareGPT 与 LMSYS-Chat-1M，这两个数据集的对话长度中等；而 KV 容量压力随上下文长度超线性增长，长上下文恰恰是卸载最该发挥作用的场景。同时评测全部是单机单/双卡，没有跨 Superchip 的多实例负载均衡，也没有与真正的前缀缓存共享机制结合——在有多轮对话复用的情况下，轮转掉的 KV 未必需要重算。

## 关联脉络

- **[[Memory-Tiering]] 在封装级互连上的一个新样本**：常规分层把 HBM 当唯一快层、靠 PCIe 往下搬；这里把 Grace DRAM 当作「主存」，代价带宽比接近 1:2 而不是 1:20，于是「频繁换入换出」第一次成为可行策略，而不是最后手段。这也解释了为什么 [[Cache-Eviction]] 的经典取舍（淘汰还是换出）在这里要重写为「轮转」。
- **与 [[KV-Cache]] 管理主线的分工**：压缩类工作（量化、剪枝、逐出）减少 KV 体积，本篇不减体积而是改驻留位置与调度时序，二者可叠加。同批次的 [[FlexiCache-MLSys26]] 走的是按注意力头稳定性筛选、只留稳定头在 GPU 的路线（显存降 70%），[[SkipKV-MLSys26]] 走句子级删除冗余的路线，[[OPKV-MLSys26]] 走可召回稀疏插件并报告解码吞吐提升，它们都在「少放一点 KV」这一维度，与 SuperInfer 的「放远一点、但搬得快」正交。
- **对 [[LLM-Serving]] 调度谱系的位置**：SSJF / LTR 靠长度预测近似 SJF、SOLA 把达标率当优化目标、FastServe 做抢占式优先级，它们都在单卡显存内腾挪；SuperInfer 把调度空间扩展到 GPU-CPU 两级，判据从「剩余时间」换成「相对 SLO 的滞后」。EEVDF 的 lag 思想被保留但改造过——因为 LLM 的上下文切换太贵，而且有两条不对称的延迟目标。
- **[[Disaggregated-Serving]] 的对立面与互补面**：prefill-decode 分离是把两类工作放到不同硬件池，SuperInfer 是在同一颗 Superchip 内部把同一类工作在两級存储间轮转。论文的判断是二者不冲突（RotaSched 与并行策略正交、不增加 GPU 间流量），但这也意味着它没有回答「分离部署下 prefill 池还需要卸载吗」这个问题。
- **[[Chunked-Prefill]] 的连带收益**：吞吐提升 29.2% 的解释值得单独记一笔——快速轮转让 prefill 请求有更多拼批机会，而常规卸载下长请求霸占显存会让 chunked prefill 失去并发对象。这说明「内存调度」与「批构成」在 KV 受限区间是同一个问题。
- **可观测性需求**：这套机制的正确性依赖对「每块状态（dirty/synced）、驻留位置、传输预算消耗」的精确跟踪，任何观测盲区都会变成数据竞争或错误复用。同批次 [[ProfInfer-MLSys26]] 提供的 eBPF 级算子与硬件计数器剖析（开销低于 4%）正好是验证这类假设所需的手段。
