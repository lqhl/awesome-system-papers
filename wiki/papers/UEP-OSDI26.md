---
type: paper
title: UEP：用 CPU 代理打破 GPU 与网卡的垂直绑定，实现可移植的专家并行通信
full_title: "UEP: Portable Expert-Parallel Communication"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-mao-ziming-uep.pdf]]"
source_md: "[[osdi26-mao-ziming-uep.md]]"
tags: [mixture-of-experts, expert-parallelism, rdma, portability, gpu-networking]
updated: 2026-11-30
---

# UEP：用 CPU 代理打破 GPU 与网卡的垂直绑定，实现可移植的专家并行通信

> **原题**：UEP: Portable Expert-Parallel Communication

## 核心问题与洞察

MoE 模型（DeepSeek-V3、gpt-oss、Gemini-3 Pro、Llama 4）依赖**专家并行（EP）**：专家分片到不同 GPU，token 激活以 all-to-all 方式在 GPU 间流转（§2.1，图 2）。EP 通信有三个结构特征使其区别于传统集合通信：（1）**细粒度**——单 token 激活仅约 7 KB（FP8、hidden=7168），单 GPU 在 400G 网络下可达 7 Mops/s；（2）**不规则**——路由目标由 GPU 上的 gating 网络运行时决定，每轮消息量与目的分布都不同，无法预计算通信调度；（3）**在关键路径上**——文献显示 EP 通信可占前向传播 43.6%、端到端训练时间 32%，服务场景中设备间通信占执行时间最高 47%（§2.1）。

当前 SOTA 是 DeepSeek 的 **DeepEP**，其核心是 GPU 主动发起（GPU-initiated）的 token 级通信，靠 NVIDIA **IBGDA** 让 GPU 线程直接写 NIC 的 MMIO 门铃（§2.2–2.3）。这让单个 token 的传输能与数据拷贝（C）、计算（P）流水重叠，并支持**消息去重**（同节点多专家只发一次 RDMA 再节点内转发）与**分层规约**（先节点内加权求和再跨节点规约），是粗粒度 CPU 发起方案（NCCL/RCCL/PPLX）做不到的。

但 GPU 直接操作 NIC 的代价是**可移植性崩塌**（§2.3–2.4）：
- **硬件互操作缺失**：IBGDA 要求 InfiniBand 类、支持 GPUDirect RDMA 的 NIC，且依赖 NVSHMEM + 特定 CUDA/RDMA 驱动栈。设有 m 种 GPU、n 种 NIC，开发者需付出 **O(m × n)** 的适配成本（图 1a）。
- **语义假设错配**：GPU kernel 对网络强加严格投递语义（write-then-atomic 顺序），而 AWS EFA 的 SRD 传输只保证可靠、**不保证有序**，且 EFA 不提供硬件 RDMA atomic（§4.1）。GPU 线程也缺乏做拥塞控制与流控的灵活性。

结果是：撰写本文时 DeepEP **无法在任意 AWS GPU 实例 + EFA NIC 上运行**，也难以跑在 AMD GPU + Broadcom NIC 上——而这恰是第二大 GPU 与第二大 NIC 厂商的组合。

**核心洞察**（§3）：GPU 只需要"发起"细粒度传输以获得流水重叠，**监测与管理传输的责任不必留在 GPU 上**。CPU 是天然的可移植层：通过 CUDA/ROCm 连任何 GPU，通过 Linux 社区的 `libibverbs` 连任何 NIC；且现代 GPU 服务器有数百 CPU 核而利用率仅 20%–45%（某 GPU 厂商内部 Megatron-LM 训练实测平均 14.5%）。于是 UEP 让 GPU 只把**紧凑的控制命令**经 PCIe 发给 CPU 代理线程，由 CPU 代表 GPU 发起 GPUDirect RDMA，数据载荷仍在 GPU 显存中、GPU 间直传。CPU 的另一重价值是**桥接语义鸿沟**：用灵活的软件实现来补齐异构 NIC 缺失的顺序/原子保证。

## 核心设计

### 1. 128-bit TransferCmd 与无锁 FIFO 通道（§3.1，图 6）
GPU 线程作为生产者把定长 **128 位（16 B）** 的 `TransferCmd` 入队到无锁 FIFO；16 B 可用单条 GPU 指令加一次 MMIO doorbell 写出，对齐 PCIe 的事务与载荷粒度（借鉴 MSCCL++）。命令内含目的 peer、源/目的 buffer 偏移、长度、序列号，**不含数据本身**——这就把"通信发起"（GPU）与"通信执行"（CPU post RDMA）解耦。

- **头尾分离放置**：FIFO 的 head 放主机内存（GPU 写、CPU 轮询），tail 放 GPU 显存（CPU 写、GPU 轮询），让每一侧只轮询自己最常读的那一半，避免忙等时反复穿越 PCIe。
- **多通道抗争用**：单 FIFO 会被同 SM 大量线程打爆，UEP 用每 GPU 多条 FIFO 并把需要保序的命令映射到同一通道（通道内保序、跨通道不保序）。
- **`kMaxInflight` 作为背压**：缓冲区满则 GPU 入队阻塞，从而让 CPU 反向限速 GPU 发送速率（对 IBGDA 难以实现的 pacing 至关重要）。
- **一致性**：GPU 侧访问通道绕过硬件 cache，CPU 侧 flush 写至主机内存；在 GH200 的 NVLink-C2C 缓存一致互连上此问题自然缓解（图 13）。

四类 `TransferCmd` 覆盖训练与服务的全部需求：**Write**（可 piggyback 一个 atomic 完成信号）、**Atomics**（远程门铃 + 按专家计数）、**Drain**（排空 RDMA 完成队列，可指定排到某个 Idx）、**Barrier**（支持全 peer barrier 与 rail-optimized 拓扑下的 same-rail barrier）。

### 2. 多线程 CPU 代理（§3.2）
每 GPU 一个代理、每代理最多 **4 个绑核 CPU 线程**；第 i 号线程只与远端第 i 号线程建连（连接数有界）。代理维护**对称内存**语义：初始化时注册 MR 并交换基址，之后命令只需传偏移——2 GB 传输缓冲区 + 16 B 对齐下 **27 bit 偏移足够**，而完整虚拟地址需 64 bit，显著压缩命令位宽；同时**摆脱 NVSHMEM/rocSHMEM 依赖**。QP 方面，LL 模式下每目的 rank 一个 QP，HT 模式下每通道多个 QP，并按 NUMA 分组管理多个 NIC（如 AWS H200 每卡 2×200G EFA），把多块低带宽 NIC 聚合成等效 400G。

### 3. 用 immediate data 模拟投递语义（§3.3，图 5）
UEP 只需网络提供两件最小保证：RDMA 可靠投递（RC 或 SRD 均可）+ 能携带少量控制元数据（immediate data，已标准化进 RoCEv2 包头）。CPU 代理把**序列号/专家编号**塞进 32-bit immediate data，接收侧把乱序到达的 atomic 暂存进 **control buffer**，等前置写全部到达后再应用——即软件实现的"部分完成栅栏"与"部分顺序"。

- **LL 内核需部分完成栅栏**：atomic 表示"某专家已收到 X 个 token"，必须等这 X 个写到达才能生效；但写之间的顺序无关，且只对同一专家生效。
- **HT 内核需部分顺序**：每个通道多个 ring buffer，写后跟一个推进 head/tail 的 atomic；若 atomic 乱序，接收 GPU 可能读到尚未写入的 slot。UEP 只做**通道级**保序（把同通道消息塞进同一 FIFO），不做全局保序。
- **为什么在接收侧而非发送侧实施**（图 7）：发送侧方案需等写完成 CQE 才能发 atomic，多付一个 RTT，token 累积下延迟惩罚明显；接收侧 buffering 性能更优。

### 4. 异构平台落地（§4.1–4.2）
- **EFA**：无硬件 atomic，UEP 用"写载荷 + 携带 immediate 的小写"在主机侧 `cudaMallocHost` 计数器上做**软件原子**，并保证 GPU 能观测到主机内存中的计数器。
- **AMD**：PTX 内建换 ROCm、WARP_SIZE 32→64、TMA 拷贝换 CU（CU）拷贝、wavefront specialization（HT 内核把 coordinator wavefront 合并进 receiver wavefront，因 AMD wavefront 数少而线程多）。关键收益是**只需移植 GPU 侧 kernel**，CPU 侧代码对所有 NIC 通用——这正是 O(m) 取代 O(m×n) 的机制来源。迁移到 AMD GPU + AWS EFA 仅耗 **3 人月**。

## 关键证据

实现为在 DeepEP 上扩展 **20.8K 行 C++（含 2.4K 行 CUDA/ROCm）+ 1K 行 Python**，API 与 DeepEP 兼容，可作为 drop-in 替换接入 vLLM、SGLang、Megatron-LM、AMD Primus（§4）。测试床全部租自公有云（表 2）：NV_EFA3（32×H200 + EFAv3，p5en）、NV_EFA4、NV_IB（CX7 + IB）、AMD_IB、AMD_BRC（AMD GPU + Broadcom Thor-2）、GH200（NVLink-C2C）。

- **应用级收益**：SGLang v0.5.3 预填密集负载（in=4096，out=5）下，DeepSeek-R1 EP=16 输入吞吐 **46K tok/s**（比 NCCL 高约 5%），EP=32 提升至 **74K tok/s**（自身 1.6×，此时 NCCL 已无法在 EP=32 运行）；Qwen3-235B-A22B-FP8 在 EP=32 达 **62K tok/s** vs NCCL 44K tok/s，**约高 40%**（图 9）。CPU 利用率仅从平均 8% 升到 22%。
- **训练收益**：16 节点 AMD + Broadcom 上 DeepSeek-V3（缩至 32 层、379B 参数）训练，TFLOPS 超 RCCL **7–36%**、token 吞吐超 **7–45%**（图 8）。32×H200 + EFAv3 的 Megatron-LM 上，三个配置（Qwen3-235B 长序列 seq=49152/GBS=8/EP=16/TP=4/PP=2/CP=2、Qwen3-235B 大 batch GBS=128、DeepSeek-V3 截断 12 层 EP=32）TFLOPS 超 NCCL **12–24%**（表 3），且不改模型代码。
- **微基准**：EP32 中大批量下，UEP 的 dispatch 延迟比 PPLX 低约 **2.3×**、combine 低 **1.1–1.5×**（图 10–11）；在 CX7+IB 上 HT 模式 dispatch 与原生 DeepEP 差距 **<5%**，同时优于 PPLX dispatch **2.1×**、combine **1.6×**（图 12）；摘要层面的"优于最佳现有 EP 方案 **2.1×**"即由此而来。
- **代理开销可忽略**：CPU 代理单次开销 **3–5 µs**，相对 LL dispatch 约 200 µs、HT 逾 2000 µs 可忽略；FIFO 延迟比网络延迟低一个数量级，可扩展到 **8 Mops**（图 15）。代理线程数从 1 增至 4 时 LL/HT 均显著改善（图 17）。
- **模拟原子几乎免费**：8 B–4 KiB 载荷区间，UEP 的 piggyback 路径贴近纯写基线，而"写 + RDMA atomic"要多付约 **1 µs**（图 18）。LL 内核加入 best-effort per-expert token batching 后，2 节点上从 216.6 µs 降到 **177.7 µs**。

## 隐含假设与批判性分析

1. **"CPU 核富余"这一前提在推理集群未必成立**：论文以 20%–45%（乃至 14.5%）的低 CPU 利用率论证代理线程免费。但该数据来自训练集群，而 LL 内核面向 decode 型小 batch 高 QPS 服务，此时宿主侧还需承担请求调度、tokenize、KV 管理与网络栈。UEP 在 SGLang 上的实测已把 CPU 利用率从 8% 抬到 22%；若在每 GPU 只配 8–16 核的边缘/推理优化机型，或 QPS 再上台阶，代理线程与业务线程的争抢会直接侵蚀 margin。论文自己的结论"可扩展到 8 Mops"也只是**未做批处理的单 FIFO 压测**，作者承认 800G 时代需靠 batching 才够。
2. **PCIe 往返在超低延迟场景是结构性劣势**：GH200 上 UEP 因省掉一条消息而优于 DeepEP，这是 C2C 缓存一致互连的红利；但在普通 PCIe 上，每次 token 的控制路径多了一次 GPU→host 内存可见性跨越。图 12 已显示 LL 模式下 UEP 延迟**略高于** DeepEP 与 PPLX。对于 TPOT 极敏感的 decode 服务（LL 模式的主战场），这意味着"可移植性"是用小消息延迟换来的，论文并未给出跨 PCIe/NVLink-C2C 的量化分界。
3. **软件语义模拟把复杂度转移到了接收侧内存与状态**：control buffer 需按（通道 × 专家 × 源 rank）维护乱序暂存与条件检查，规模随 EP 度与专家数乘积增长；论文只测到 EP=32（16 节点），而生产 MoE 服务常用 EP=64/128 甚至跨 rail 部署。乱序窗口在 incast 场景下会显著变长，暂存深度与内存占用的最坏情况未分析。
4. **原子语义在 EFA 上是"软件近似"**：用 immediate 写 + 主机侧计数器模拟 atomic，需保证 GPU 能观测到主机内存计数。这依赖 CPU-GPU 一致性与 flush 时序的正确性，而这类跨设备内存序推理在论文中只以一句"UEP carefully ensures"带过，缺少形式化说明或压力测试下的正确性证据。相比之下硬件 atomic 的语义是 NIC 保证的。
5. **评测规模偏小且部分实验被租期截断**：最大规模为 16 节点/32 GPU，作者明确写出因 AWS VM 租期耗尽，无法在 EP=32 上测 best-effort token batching 等优化（§5.3.1 脚注）。与 DeepEP 的对比也因平台限制多为"跨平台近似对比"（DeepEP 根本跑不了 EFA），而非同硬件同负载的严格对照。
6. **失败语义未真正解决**：论文论证 CPU 与 GPU fate-share（NCCL 也靠主机线程），因此不引入新失败域；但把 error handling 与弹性伸缩列为 future work 意味着当前实现仍继承"RDMA 永远成功"的假设，节点故障或扩缩容下仍需重启集群。

## 关联脉络

- **直接对比与替代对象**：DeepEP（IBGDA/GPU-initiated 的事实标准，LL/HT 两模式与去重、分层规约均沿用其设计）、PPLX / Perplexity Kernels（GPU 打包 + CPU 发起的粗粒度方案，作为"可移植但慢"的对照）、NCCL / RCCL（传统 CPU 发起集合通信）、MORI-EP 与 ROCm-DeepEP（分别绑定 AMD GPU + NVIDIA NIC、AMD GPU + rocSHMEM 的专用栈）、CPU-assisted IBGDA 与 NVSHMEM EFA transport（同为 CPU 代理但单线程、且假设 NIC 保序）。
- **机制来源**：MSCCL++ 提供了 16 B 描述符与 GPU 发起集通信的抽象，但 UEP 需额外解决多线程代理与异构 NIC 语义；immediate data 的用法与 [[RDMA]] 生态中 write-then-atomic 保序问题同源。
- **正交工作**：[[UCCL-Tran-OSDI26]] 同属通信层但不重叠——UCCL-Tran 保留 CPU 驱动设计、优化集合通信传输（软件包喷洒），UEP 针对专家并行的 GPU 发起 token 级路径；NCCLX 的拓扑感知、零拷贝、SM-free 传输亦与本文正交。
- **上层受益系统**：[[SGLang]]、[[vLLM]]（服务侧）、Megatron-LM / AMD Primus（训练侧）；与 [[MoE]] 的大规模部署、以及 [[Mooncake]] 生态中的 Mooncake-EP 同处一系。对 [[Model-Parallelism]] 而言，本文把 EP 这一并行维度的可用硬件面显著拓宽。
