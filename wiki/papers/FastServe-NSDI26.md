---
type: paper
title: "FastServe：面向 LLM 推理的迭代级抢占式调度"
full_title: "FastServe: Iteration-Level Preemptive Scheduling for Large Language Model Inference"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-wu-bingyang.pdf]]"
source_md: "[[nsdi2026-wu-bingyang.md]]"
tags: [llm-serving, preemptive-scheduling, mlfq, kv-cache-offloading, head-of-line-blocking]
updated: 2026-11-30
---

# FastServe：面向 LLM 推理的迭代级抢占式调度

> **原题**：FastServe: Iteration-Level Preemptive Scheduling for Large Language Model Inference

## 核心问题与洞察

交互式应用要求低延迟，而现有服务系统用 run-to-completion + FCFS：一个长 job 从入队跑到结束，中间的新 job 只能等。论文先把代价量出来（§1、图 1）：在理想化的等长请求负载上排队延迟可忽略，但 ShareGPT/Alpaca 这类真实负载输出长度长尾，排队延迟能吃掉端到端延迟的 **90%**。结论很硬：只优化执行时间没用，瓶颈在排队。

**核心洞察是「半信息不可知」这个定位**。LLM 推理的输出长度未知（所以 SRPT 用不了），但输入长度已知；而由于自回归 + KV cache 的存在，**第一个迭代（prefill）的耗时远大于后续 decode**（§4.1、图 5，OPT-2.7B 在 A100 上量出来的曲线）。于是输入长度就能定住「这个 job 的首个 token 要占多久」。

这条性质直接改写了经典 MLFQ。原版 MLFQ 让新 job 一律进最高优先级队列，可长 prefill 会一口气吃穿 quantum：要么抢占它（丢掉中间激活、白算重来），要么不抢占（等于退回队头阻塞）。FastServe 的做法是 **skip-join**——按预测的 `t_init` 直接投到满足 `q_i ≥ t_init` 的最低编号队列，跳过那些注定要被降级的层级（图 6 的 ①）。

论文用一个三 job 的例子把差距摆清楚（图 7）：FCFS 平均延迟 4.23、原版 MLFQ 5（更差，因为它反复抢占导致重算）、skip-join 3.3、SRPT（oracle）3。

## 核心设计

**skip-join MLFQ（§4.1、Alg.1）**：n 个队列，quantum 满足 `q_1 < q_2 < … < q_n`，逐级翻倍（与 Tiresias 一致），最高级 quantum 取最小迭代时间。到达时由 profiler（`getNextIterTime`）预测 `t_init`，取最小 i 使 `q_i ≥ t_init` 入队（第 6–9 行）。耗尽 quantum 后按「下一次迭代时间」降 **η** 级（第 16–17 行），而不是固定降一级——这是为了容纳 prefill 与 decode 时间尺度相差一个数量级的事实。

**反饥饿**：skip-join 加降级会让长输入 + 长输出的 job 长期滞留。判据是 `starveTime ≥ α`，α 按用户 SLO 调，默认对应 300 ms 的 SLO（第 19–21 行），被提升的 job 回到 Q1 并清零计时。图 12 的 P95 结果就是这条机制的体检报告。

**主动 KV 换出（§4.2、图 9）**：抢占的第一个后果是显存。KV 大小按 `4·l·h·(s+t)` 估算，OPT-175B（l=96、h=12288）在 s=512 时单请求就要 **2.3 GB**，每多生成一个 token 再加 **4.6 MB**；图 8 显示 OPT-2.7B、输出上限仅 20 的合成负载下，skip-join 的峰值 KV 是 FCFS 的 **7×**。两个朴素方案都被否决：内存不足就推迟新 job（退化成 FCFS），杀掉低优先 job 重算（浪费算力且可能与提升机制形成活锁）。

替代方案是把 KV 的作用域从 GPU 扩到 host。关键不是「换出」而是**提前换出**：不等 job 被抢占或完成才搬，而是预先把即将运行的 job 的 KV 换入，让搬运与当前 batch 的 kernel 执行重叠。搬运顺序由 **ENST**（estimated next scheduled time）决定——换出 ENST 最大的、换入最小的；ENST 取「被提升的时刻」与「所有更高优先级 job 的执行时间之和」的较小值（后者的推导假设高优先 job 不会提前完成）。另外预留一批空闲 slot 专门接突发新 job，避免被动驱逐伤到新来的高优先请求。

**分布式（§4.3）**：TP + PP 混合。KV 按 TP 分片、驻留本地 GPU，因此每张卡只访问自己的分片。PP 下每个 stage 处理不同 job，由第一阶段统一决定换出/换入，指令随中间结果一起下发，于是搬运与 stage 间传输并行（图 10）。

实现约 2.9K 行 Python（前后端 + 调度）加 8.1K 行 C++/CUDA（执行引擎，Ray actor 承载 GPU worker，自实现迭代级调度与 PagedAttention）（§5）。

## 关键证据

平台（§6.1）：端到端实验用两台 AWS p4d.24xlarge（各 8×A100-40GB、NVLink、PCIe 4.0×16），设计选择实验用单张 A100-40GB。模型 OPT-13B / 66B / 175B 加 Llama3-8B（GQA）。负载是 ShareGPT 与 Alpaca，Poisson 到达。SLO 取 0.3 s（单次 decode 迭代时延的 10×）。基线：FasterTransformer v5.3、vLLM v0.6.1、FastServe-FCFS（同一执行引擎但换成 FCFS，用于把「实现效率」与「调度收益」分开）。

- **吞吐（§6.2、图 11）**：相对 vLLM **2.1–6.1×**（ShareGPT）、**2.75–3.5×**（Alpaca）；相对 FasterTransformer **31.5–74.9×** / **9.5–15.8×**。FastServe-FCFS 也快过 vLLM（C++ 实现 + 算子融合），但仍比 FastServe 慢 **2–4×**，说明收益主要来自调度而非实现。
- **尾延迟（图 12）**：P95 约束下相对 vLLM 最多 **8.1×**、相对 FasterTransformer **59.8×**；OPT-175B 上相对 FastServe-FCFS **1.5×**，13B/66B 上 **2–2.8×**。作者据此论证「优先短 job 不会伤长 job，因为长 job 的排队也被压缩」。
- **goodput（图 13）**：P95 goodput 相对 vLLM **1.66–1.82×**、相对 FastServe-FCFS **1.46–1.64×**（SLO 取 5× / 10× / 20× 三档）。
- **大 batch（图 14）**：BS=64 时 **1.43× / 1.29×**，BS=128 时 **1.51× / 1.17×**（对 vLLM / FastServe-FCFS）。
- **GQA（图 15）**：Llama3-8B 上 ShareGPT **2.1× / 1.6×**、Alpaca **3.0× / 1.4×**，说明结论不依赖 MHA 的 KV 尺寸假设。
- **调度器消融（图 16）**：扫描输入/输出长度比例后，skip-join 相对 FCFS **8.9×**、原版 MLFQ **1.87×**、固定优先级 **13.9×**；后两者分别在低比例与高比例区间崩掉，正是「半信息」的两种误用。
- **KV 管理（图 17）**：主动换出相对「杀掉重算」**2.7×**、相对响应式换出 **1.7×**；延迟拆解显示换出时间占端到端 **<5%**。
- **对 chunked prefill（图 18）**：最多 **1.5×**。这是本文与后来主流方案唯一的一次正面比较。

## 隐含假设与批判性分析

1. **抢占粒度只到「一个输出 token」，prefill 不可中断**。长输入 job 一旦开跑就要占满整个 prefill；skip-join 只是把它放进低优先级队列，不能把它切开。这个缺口正是 chunked prefill 填的，而本文只用一个对比图（图 18，最多 1.5×）带过，没有再往下做组合。
2. **`t_init` 的预测假设过强**。profiler 假设模型与硬件固定、迭代时间可离线刻画；但真实 batch 组成每轮都在变，prefill 时间随同批 token 数一起变，图 5 是单请求测量。论文没给 `t_init` 误差的敏感性分析，而 skip-join 的正确性完全押在这个估计上。
3. **ENST 的推导是保守近似**，正文自己也承认假设「更高优先级的 job 不会提前完成」。突发流量下预留 slot 数按历史到达率定，是纯超参，没有自适应机制。
4. **基线都是 2023–2024 年的状态**（vLLM v0.6.1、FasterTransformer v5.3）。6.1× 是「相对未抢占的 FCFS」，而现在的 vLLM 默认已带多种抢占与 chunked prefill；把它当作今天的 SOTA 对比会高估收益。
5. **SLO 只有 300 ms 一档，且只报 P95**。没有 P99、没有多租户权重、没有按请求类的公平性；`α` 是唯一与 SLO 挂钩的旋钮。
6. **规模停在 16 卡单实例**。跨实例的负载不均（Llumnix 那类迁移）不在范围内，而实际部署里跨实例不均衡往往比实例内队头阻塞更贵。
7. **KV 换出的算术随上下文线性放大**。2.3 GB/请求、4.6 MB/token 是 512 上下文的数字；长上下文模型（32K+）下换出量按比例涨，PCIe 带宽不变，论文没有在该区间测过换出开销（GQA 实验只看了端到端吞吐）。
8. **反饥饿与性能是同一个旋钮**。`α` 调小则长 job 尾延迟改善但抢占收益下降；论文给了默认值与 P95 曲线，但没有 α 的扫描或与 SLO 的理论关系。

## 关联脉络

- **调度谱系**：Orca 引入迭代级调度但仍是 FCFS；vLLM 的 PagedAttention 解决碎片但不解决排队；Tiresias 把 MLFQ 用于 DL 训练集群，本文把它搬到 LLM 推理并加入 skip-join；PipeSwitch / REEF 提供 GPU 级抢占的原语。这条线上，信息量从「完全不可知」（LAS/MLFQ）走到「部分可知」（输入长度），是本文的定位。
- **技术族归属**：[[LLM-Serving]] 的抢占分支、[[KV-Cache]] 的换出与容量估算、[[GPU-Memory-Management]] 的显存与 host 内存分层、[[Chunked-Prefill]] 的对照面、[[Model-Parallelism]] 下 TP/PP 与 KV 分片的耦合。
- **同批对照**：[[Agentix-NSDI26]] 明确把本文当作 baseline 并往前推了一步——同样的 MLFQ 骨架，但优先级算子是「程序已完成服务量」而不是「输入长度决定的首个迭代时间」，并在实例内之外加了跨引擎路由；[[Libra-NSDI26]] 从另一个方向解决同一个队头阻塞问题（把请求切开跨实例），二者是「让长请求让路」与「让长请求拆开」两种答案；[[JITServe-NSDI26]] 研究的正是本文回避的前提——长度信息不精确时如何做 SLO 感知调度。
- **可迁移判据**：当一个系统只有部分先验（知道输入规模、不知道输出规模）时，正确的做法不是猜总量，而是把先验用在**能定住单步成本**的地方，再用反馈队列补剩下的部分。这条思路同样适用于 [[Cache-Eviction]] 里的在线替换策略与 [[Kernel-Scheduling]] 的短任务优先。
