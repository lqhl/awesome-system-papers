---
type: paper
title: GhostServe：影子检查点实现容错 LLM 服务
full_title: "GhostServe: A Lightweight Checkpointing System in the Shadow for Fault-Tolerant LLM Serving"
venue: MLSys
year: 2026
source_pdf: "[[1c383cd30b7c298ab50293adfecb7b18.pdf]]"
source_md: "[[1c383cd30b7c298ab50293adfecb7b18.md]]"
tags: [llm-serving, kv-cache, fault-tolerance, erasure-coding, checkpointing, long-context]
updated: 2026-11-30
---

# GhostServe：影子检查点实现容错 LLM 服务

> **原题**：GhostServe: A Lightweight Checkpointing System in the Shadow for Fault-Tolerant LLM Serving

## 核心问题与洞察

百万 token 级 agent 任务把推理从「秒级请求」变成「分钟级长任务」，一旦中断，autoregressive 推理依赖的 KV cache 随之丢失，只能从头重算。作者引用的两个数据给出量级：微软对 156 起高严重度生产事故的分析中约 60% 发生在推理引擎层（KV cache 错误、内存泄漏、崩溃）；405B 模型处理 1M 上下文在单节点 8×H100 上要耗 20 分钟（§3）。所以重算不是理论上的浪费，而是分钟到小时级的真实损失。

现有两条路都不合用。训练侧的并发检查点（PCCheck、ByteCheckpoint 等）假设负载同质、可预测，而真实服务里输入长度与输出长度差异巨大，很难事先 profile（§1）。直接照搬到服务侧有两条硬伤，作者用 LLaMA-3-70B、batch 16、32/64K 输入、chunk 2K、TP=8、8×H200 实测（图 2）：

- **延迟**：把 KV cache 刷到主机内存或磁盘会阻塞 prefill，在 intranode tensor parallelism 下 I/O 无法与计算重叠，prefill 延迟最高增加 113%。
- **内存**：长序列下 KV cache 本身可超过 300 GB，全量副本会把主机内存吃光，反而降低可靠性——而主机内存本来还要充当被抢占请求的 KV 缓冲。

Déjà Vu 用状态复制做并发检查点，但作者指出它面向 pipeline parallelism，在「单机内 TP + 实时服务」这套组合下效果不佳（§2）。

**关键洞察**：不需要保护整个 KV cache，只需要保护**编码后的冗余分片**——N 个数据分片配 K 个校验分片（K 远小于 N），分片放主机内存，故障时用幸存分片重建丢失部分。8:2 的比例相对全量复制把主机内存开销降 75%、检查点延迟降 73%（图 2）。要落地必须解决两个独有问题：纠删码定义在二元域上，与 KV cache 的浮点表示不兼容；分布式服务中每个 worker 独立生成自己的 KV 分片，若让每张卡都存别人的分片就会侵占 HBM，直接压低服务吞吐（§4.2）。

## 核心设计

### 1. 浮点位模式重解释与融合 CUDA 内核（§4.1）

作者把 FP16 张量按 IEEE-754 重解释为等宽整数位模式，这一步完全可逆，因此编码与重建是无损的，同时让 XOR/RDP 这类位运算编码器可以直接作用在 KV 上。Reed-Solomon 还需要把张量当作有限域上的多项式系数，直接写 PyTorch 会因全局访存过多而主导运行时；为此作者自写 CUDA 内核，把 FP16→uint16 打包、校验计算、解包融合进单次 pass，使用 64 位索引、grid-stride 循环与 warp 同步来避免竞争并提高占用率。系统对用户提供三种编码：XOR（仅单点失效）、RDP（行+对角两个校验分片，可恢复两个同时失效）、Reed-Solomon（更高容错、更高延迟与存储成本）。

### 2. chunk 级检查点与轮转负载均衡（§4.2，算法 1）

粒度选在 chunk（一组 token），天然对齐 chunked prefill 的结构：每个 chunk 的 KV 在各 GPU 上并行生成后，用 `torch.dist.gather` 汇聚到指定的一张卡上算校验分片，再异步经 PCIe 写入主机 DRAM，随后全组同步进入下一个 chunk。相比「每卡各自编码并把对端分片常驻 HBM」的朴素方案，这个设计只需要一块固定大小的临时缓冲，不占用持久的 HBM 预留。

校验计算的任务按 round-robin 在设备间轮转（GPU 0 算 chunk 0、GPU 1 算 chunk 1…），目的是避免单卡长期承担编码导致的 straggler 与单设备热磨损。作者报告 chunk 之间的空闲时间占比低于 5%，靠的是机内 NVLink 带宽与自写内核的低延迟。

### 3. 混合恢复：部分重算 + 纠删码重构（§4.2，算法 2）

恢复不纯靠纠删码。系统先算出一个应重算的 chunk 数 r：短序列直接全量重算，省掉为重构而 gather 数据的通信开销；长序列则重算前 r 个 chunk，其余 chunk 从幸存 GPU gather 数据分片并异步把校验分片从主机内存搬回，然后按 chunk 用多 CUDA stream 并行重构。这样重算与 I/O 传输重叠，GPU 不必等到全部校验分片到位才开始工作。可容忍的同时失效数等于校验分片数 K。

### 4. 实现与工程优化（§5）

4K 行 Python 加 1.5K 行 C++/CUDA，以 SGLang 0.5.1 为后端做成插件模块，attention 后端用 FlashInfer 0.3.1，栈为 PyTorch 2.8 + CUDA 12.6，机内通信 NCCL 2.21.5。三项内核级优化：kernel fusion（打包、编码、重构各自合成单次 kernel 调用）、CUDA Graph（chunk 大小固定，可捕获并重放编码与重构图）、CUDA Streams（多 chunk 并发重构）。为支持在线服务，另建 CUDA stream 池，每个请求独立维护自己的 parity。

## 关键证据

测试床：8×H200（NVLink Gen 4）、2×48 核 Intel、1024 GB DDR5、PCIe Gen 4 单向 32 GB/s。模型 LLaMA-3-8B/70B、GPT-OSS-20B/120B、DeepSeek-R1-32B，全部 FP16。负载用 Medha 生成器合成，混合长输入短输出与短输入长输出，batch 4–64，序列 4K–1M，到达时间服从泊松分布；故障注入沿用既有文献的故障模型，清空指定 worker 的内存缓冲并挂住其他 worker，故障率在 5%–15% 之间随机注入（§6.1）。基线三个：SGLang-Base（原生重算）、SGLang-SSD（基于 PCCheck 的异步 SSD 检查点）、SGLang-CPU（把 Déjà Vu 的复制方案在 SGLang 上做异步 intra-node TP 实现）。

- **批式推理（图 4）**：prefill 检查点开销相对 CPU 复制平均降 2.7×；对 decode 影响小于 10%，相对 SSD 复制在 decode 上快 47×；I/O 开销相对 CPU 检查点降 13×、相对 SSD 降 132×。
- **恢复延迟**：LLaMA-3-70B、64K 输入下 GhostServe 在 5 秒内恢复，SSD 方案接近 2 分钟；在 GPT-OSS-120B、LLaMA-3-70B 这类大模型上仍保持最低恢复延迟。
- **在线服务（图 5）**：无故障时相比基线把均值与尾延迟降低最多 11%；有故障时 LLaMA-3-70B 相对朴素重算取得 P50 1.2×、P99 1.1× 的加速；EITR 稳定高于 90%，相对复制方案在故障下平均提升 23%。CPU 检查点的收益随模型增大而衰减，在 70B/120B 上因 I/O 开销反而落后于重算基线。
- **百万 token（图 9）**：相对基线开销低于 6%；1M prefill 的检查点开销从 2.6 分钟降到 9 秒（对比 Déjà Vu）。
- **内核微基准（图 6）**：收集与编码开销远小于占主导的 GPU→CPU 传输；kernel fusion 与 CUDA Graph 在编解码上分别最多带来 1.05× 与 1.13× 加速；自写内核显著快于 PyTorch 原生实现。
- **敏感性（图 8）**：提高校验比例只带来边际开销；TP>2 时稳定优于 CPU 检查点，但 **TP=2 时纠删码收益消失**（编码额外开销抵掉了 I/O 传输的减少）；混合恢复相对纯重构最多缩短恢复时间 42.9%。
- **成本指标**：EITR（有效推理时间占总运行时比例）与 MTTR，故障率 5%–15% 扫描下 GhostServe 的 EITR 相对稳定，基线则随故障率上升而恶化（图 7）。

原文表 1 与图 2–9 的具体数值在解析稿中为图片，本节数字全部取自正文叙述。

## 隐含假设与批判性分析

1. **只覆盖「可重启的软故障」**。作者在 §8 明确限定：目标是 silent data corruption、内存错误、kernel fault、资源泄漏这类不需要整机重启的故障，且假定坏卡能重启后重新加入。恢复流程之外还要重建 NCCL 连接、GPU warmup、CUDA Graph capture，并行拓扑在启动时固定、无法动态剔除坏卡——也就是说 GhostServe 省下的是 KV 重算时间，不是故障发现与重新组网的时间，后者在真实事故里未必更短。
2. **收益依赖一条具体的带宽阶梯**。8:2 编码的性价比来自「PCIe 32 GB/s 搬校验分片」快于「GPU 重算」；作者自己举出 KV cache 可超 300 GB 的例子，一旦主机内存装不下校验分片、或被迫落到 SSD，这个阶梯就反转（SSD 基线在 70B 上输给重算，正说明 I/O 层级决定胜负）。论文没有给出 host memory 容量压力下的退化实验。
3. **chunk 级 gather 把同步放进关键路径**。每个 chunk 都要 all-to-one gather 加全组同步，作者报告空闲低于 5%，但条件是 2K chunk、TP=8、NVLink；TP=2 时收益直接消失（§6.3）。这说明方法对 N（数据分片数）敏感，而大 TP 本身在服务侧并不总是可选。
4. **故障模型远比生产乐观**。注入方式是「清空缓冲 + 挂住其他 worker」，故障率 5%–15% 是实验参数而非生产观测，且假定故障发生在 chunk 边界附近——若故障落在 parity 半迁移途中（部分 chunk 已写主机、部分未写），恢复点的一致性如何保证，论文未讨论。
5. **负载偏 prefill 密集**。评测以 long-input 合成 trace 为主，作者承认 decode 密集的推理负载与 PD 分离架构下的容错仍是开放问题（§8）。而 decode 阶段每个新 token 都要更新 parity，算法 1 只给了 prefill 的例子，decode 的更新频率与其对 TBT 的影响没有量化。
6. **与训练检查点的类比不完全成立**。训练检查点回滚到最近的迭代一致点，代价可以用「丢失的迭代数」度量；GhostServe 的恢复点粒度是 chunk，但 EITR/MTTR 混合了检查点开销、恢复延迟与故障率三个变量，读者很难从中分离出「多大的 KV 才值得开纠删码」这一决策阈值。

## 关联脉络

- [[KV-Cache]]：把 KV cache 从「性能对象」重新定位为「可靠性对象」，是本篇最本质的视角转换。
- [[Chunked-Prefill]]：检查点粒度直接借用 chunked prefill 的既有边界，因此几乎不需要改动服务引擎的执行结构。
- [[Snapshot-Restore]]：检查点/恢复的通用抽象，这里被约束成「只能存 K 个校验分片」的极简形态。
- [[Storage-Reliability]]：纠删码从磁盘阵列搬到主机内存里的 KV cache，代价模型从「容量」变成「PCIe 带宽 × chunk 同步」。
- [[Mooncake]]：同样把 KV 分层到 CPU/SSD，但目的是扩展容量；GhostServe 用 CPU 存冗余而非副本，目的相反（省内存、保状态）。
- [[SGLang]] 是本文的实现宿主；[[Disaggregated-Serving]] 方向上，作者明确指出 prefill 与 decode worker 的容错仍是待解问题。
- 同批次 [[ML-Productivity-Goodput-MLSys26]] 把机群效率拆成调度、运行时、程序三层，GhostServe 压缩的正是其中「运行时层」里因故障而浪费的那部分芯片时间。
