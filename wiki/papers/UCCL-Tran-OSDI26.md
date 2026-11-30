---
type: paper
title: UCCL-Tran：把 RDMA 控制路径搬进软件 CPU，实现可扩展的多路径 GPU 传输层
full_title: "UCCL-Tran: An Extensible Software Transport Layer for GPU Networking"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zhou-yang.pdf]]"
source_md: "[[osdi26-zhou-yang.md]]"
tags: [rdma, gpu-networking, multipath, congestion-control, collective-communication]
updated: 2026-11-30
---

# UCCL-Tran：把 RDMA 控制路径搬进软件 CPU，实现可扩展的多路径 GPU 传输层

> **原题**：UCCL-Tran: An Extensible Software Transport Layer for GPU Networking

## 核心问题与洞察

ML 负载对网络的需求在十年内从 CPU 参数服务器全归约，演进到千卡多级并行、PD 分离点对点、再到数百 GPU 的 MoE all-to-all（§1）。但 **RDMA 网卡上的主机传输层是硬件固化的**，演化速度远慢于软件，造成严重错配。论文给出六个生产级证据（§1，§2.2）：

- **CC 不可用于 ML 流量**：Meta 实测 DCQCN 在低流熵、高突发的 LLM 训练下失效，索性关掉网卡 CC 改在应用层调度；DeepSeek 在 MoE all-to-all 时也关闭 CC。而无 CC 的大规模 RDMA 网络极易死锁、队头阻塞与全局拥塞。
- **单路径导致流碰撞**：阿里观察到 LLM 训练集合通信严重退化，根因是 RDMA 网卡每连接只支持单流/单路径，为避此问题不得不重建 rail-optimized 双平面拓扑。
- **incast 无解**：DeepSeek-V3 671B 的 320 卡部署中，最热专家流量可达平均的 **10×**；EPLB 因搬移代价只能以约 10 分钟量级调整，无法应对瞬时 incast，而商用 RDMA 网卡**没有接收端驱动的 CC**。
- **协同设计与丢包恢复都做不到**：MLT 按梯度重要性做半可靠传输，ConnectX-7 的可编程能力容纳不下；硬件 go-back-N 受限于片上 SRAM，实践上只能靠 PFC 搭无损网络，而 PFC 带来死锁、队头阻塞与 victim flow。
- **异构网卡退化**：跨代/跨厂商网卡互通常使可达带宽下降 **2–33×**（阿里报告）。

已有"可扩展 RDMA"路线同样有硬伤（§2.3）：Falcon SmartNIC 只能编程限速动作与有限路径；Pensando 的 P4 难做高效丢包恢复；AWS EFA 的 SRD 用 ARM 核实现多路径可靠传输，但在 p4d.24xlarge 上做连接密集 all-to-all 很差（归因于 SmartNIC ARM 核算力与 cache 受限）；ZeroNIC 需改网卡硬件且单路径；Flor 用 UC 绕开控制路径但面向 100 Gbps 级 CPU 存储负载、单核单连接、无多路径。

**核心洞察**（§3）：把 RDMA 网卡的**数据路径与控制路径解耦**，控制路径（CC、丢包可靠性、多路径负载均衡）放到主机 CPU 用户态进程里跑。传输协议由此变成普通 C++ 代码，可随时改、随时部署；数据仍走 GPUDirect 由网卡 DMA 直达 GPU 显存。现代 GPU 服务器有数百个强 CPU 核且集群利用率仅 20%–45%（某 GPU 厂商 Megatron-LM 实测 128 核平均利用 14.5%），这笔开销买得起。

## 核心设计

### 1. 用网卡既有原语切分控制与数据（§3.1，图 3–4）
UCCL-Tran 不新增硬件接口，而是**重新利用**既有 QP 类型：支持 UC 的网卡（NVIDIA ConnectX）用 `write_with_imm` over UC，网卡做分段/重组卸载但绕过硬件 CC、丢包恢复与乱序处理（可靠性需自实现）；不支持 UC 的（Broadcom）用 RC + 关闭 CC，仍是 `write_with_imm`（无法自定义包级可靠性，但硬件 ACK 更快、RTT 更准）；SRD 类（AWS EFA）无 RC 且不能关 CC，只能用 UD + scatter-gather：发送侧 `sg_list` 两项（CPU 上的 64 B 控制头 + GPU 上的载荷）由网卡合并成单包，接收侧预投 `sg_list` 再按固定头长切分（代价是 CPU 做分段/重组）。UC 之所以首选，是它同时具备 UD 没有的分段重组卸载与 RC 没有的控制路径绕过。

`write_with_imm` 的 **32 bit imm_data** 就是控制头预算：8 bit 连接 ID（每 NIC 对 256 连接）、7 bit 消息 ID（每连接 128 inflight）、8 bit chunk 序号、1 bit 末块标记、8 bit 留给接收端驱动 CC。

**UD 的重组难题**是本文最巧的工程（§3.1）：UD 只支持 MTU 级 send/recv，发送方无法指定接收端 GPU 地址，乱序包会落错位置。UCCL-Tran 不额外起 kernel，而把**散拷贝融合进集合库已有的规约 kernel**——先按接收 CPU 给出的顺序把乱序载荷散拷进传输缓冲，再规约。额外开销仅为显存带宽占用，被网络带宽上界约束（A100 的 1.6–2.0 TB/s 下可忽略）。该路径仅改动 NCCL 约 **170 行**（散拷贝 kernel + `irecv_scattered`/`irecv_free_ptrs` 两个 net plugin 接口）。

### 2. 256 QP 多路径与 QP 扩展性的反直觉结论（§3.2，图 5–6）
RoCE/IB 的 ECMP 以源-目的 QP 号为哈希输入，故多 QP 即多路径。UC/RC 默认 **256 QP**（256 条路径）；UD 用 16 源 × 16 目的 = 256 条路径。**同一 NIC 对之间的所有连接共享这组 QP**，避免多 GPU 共享一卡时 QP 爆炸。

既有工作（SRNIC 报告 RC QP 从 256 增至 512 带宽掉约 23%、到 16k 掉 46%）普遍认为 QP 上下文换出是灾难。UCCL-Tran 测得**集合通信下从 60 增到 60k QP 仅掉约 17%**，UC 几乎无衰减。两个原因：（1）ML 消息大、包基本为 MTU 大小，换出开销被摊薄；（2）GPUDirect 使 GPU↔NIC 流量只过 PCIe switch 而**不经过连 CPU 的 root complex**，故不与 NIC 换 QP 上下文、CPU post verb 的流量争抢 PCIe。60k QP 这一档正是刻意模拟"241 GPU × 256 路径"或"961 GPU × 64 路径"，已覆盖已知最大集合通信规模（Meta 256 卡、DeepSeek-V3 320 卡）。

### 3. 让软件传输跑到线速（§3.3）
目标：**1 个 CPU 核跑满 400 Gbps 单向**（对比 Google Snap 单核 80 Gbps）。单机已有 8×400 Gbps = 3.2 Tbps。四项技术：**run-to-completion + DRR**（每 engine 线程串行执行一组连接的 RX/TX/pacing/超时/重传，Deficit Round Robin 公平复用）；**connection splitting**（放弃 Flor 的"一核一连接"，把一条连接的 256 QP 均分给该 NIC 的多个 engine 线程并各持子连接状态，用 **SRQ/SCQ** 降低轮询开销；不开时 allreduce/all-to-all 最高总线带宽仅 **45.7 / 39.9 GB/s**，开启后 **48.9 / 48.5 GB/s** 跑满线速）；**control coalescing**（以 **32 KB chunk** 而非逐包决策；图 14a 显示需 ≥16 KB 即 4 个 MTU 才能饱和，拥塞加剧时可自适应切小）；**chained posting**（UD 无分段卸载、MMIO 写更多，用 WQE 的 next 指针链起 **32 个** send/recv verb 一次提交）。

### 4. 拥塞信号与三个可扩展性案例（§3.4，§4）
网卡消费掉含 ECN 标记与 packet trimming 状态的包头，只把载荷交给软件，故软件传输天然信号受限。UCCL-Tran 只用**每路径 RTT（网卡硬件 TX/RX 时间戳，100 µs 同步间隔，按 Swift 做法剔除 ACK 往返时延）+ 丢包**；ACK 走专用高优先级 QP（DSCP）且优先轮询。其上实现三个案例：**包喷洒多路径**（软件维护每路径 RTT，Power-of-Two 采样选最低 RTT 路径，默认全局 CUBIC/Swift CC，亦支持每路径独立 cwnd）；**接收端驱动 CC**（完整 EQDS：每 NIC 一个 pacer 线程按 NIC 带宽恒定速率分配 credit，维护 rtx/active/idle 三级发送者链表，因无 trimming 用 timeout + RTS 替代）；**选择性重传**（GPU 显存维护重排序缓冲，`std::map` 跟踪任意数量乱序包，SACK + bitmap 优于最新 NVIDIA 网卡基于 NACK 的小窗口方案）。

## 关键证据

实现为 **28.4K 行 C++**，作为 NCCL/RCCL 的 net plugin（`libnccl-net.so`）即插即用，支持 NVIDIA（RC/UC）、Broadcom（RC）、AWS EFA（UD/SRD）、AWS ENA（AF_XDP）；仅用 `libibverbs` 与内核 AF_XDP。测试床：CX_ETH（跨机架、制造流碰撞）、AMD（rail-optimized + Thor-2）、EFA（AWS p4d.24xlarge）、CX_IB（同机架无拥塞，纯压软件实现）；部分实验关闭 NVLink/SHM 把单机 8 卡"虚拟化"为 16 台 400G 虚拟服务器。

- **集合通信（图 7–10）**：CX_ETH 上对比 ConnectX-7 内建 RC，UCCL-Tran 在 4/8/16 QP 下 allreduce 提升 **2.32/1.60/1.24×**、all-to-all 提升 **1.79/3.82/4.54×**（根因是 fat-tree 流碰撞触发 CX-7 硬件 CC 指数退避，软件可做更好的 LB/CC）；AMD + Thor-2 上 allreduce 相当、all-to-all 提升 **1.68/1.61/1.78×**；CX_IB 无拥塞场景与 ConnectX-7 几乎持平，仅 UC 在 >128 MB allreduce 上低 <4%，证明软件控制路径可达 ASIC 硬件性能。
- **EFA（图 9，附录 C）**：allreduce 最高 **1.27×**、all-to-all 最高 **3.27×** 优于 SRD；allgather **1.68×**、reduce-scatter **2.18×**，多集合通信 1.22–1.54×，开启 NVLink+SHM 后仍 1.57×/2.14×。作者归因于"胖 CPU 核决策快于 p4d 上的 wimpy ARM 核"，且 CUBIC 意外好用——数百条路径已避开拥塞，CC 多数时候不介入；>256 MB 后的落后源于额外控制头（SRD 复用 UDP 头）。
- **应用级**：DeepSeek-V2-Lite（16B、64 routed expert、AMD Primus/Megatron-LM、EP）端到端训练提速 **7.5%**，零代码改动；DeepSeek-V3 式服务 trace 仿真中 prefill 与 decode 延迟分别降 **1.13×** 与 **1.42×**（图 11）。
- **incast（图 12）**：15→1 incast 与 16 卡 permutation 流量共置，EQDS 相比 ConnectX-7 的 IB CC 把 incast 的 P99/P99.9 降 **1.73×/1.72×**，permutation（victim flow）降 **4.50×/4.88×**。
- **丢包（图 13）**：1/16384、1/4096 丢包率下性能仅掉约 **1%**（Flor 报告硬件传输掉 26%–42%）；1/1024、1/256 下掉 6%–30%（硬件 59%–76%）。
- **开销与保真（表 2、表 4、图 14b）**：默认每 GPU 2 核（NCCL）+ 每 NIC 再 2 核（engine），接收端驱动 CC 再加 1 个 pacer 核；实测 2 核即可饱和 400G 双向（单核单向仅 29 GB/s）；CC 决策与 ACK 往返延迟轻载 P50/P99 均 ≤10 µs、重载 P99 达 **36 µs**，与数据中心 10–40 µs RTT 同量级。AF_XDP 路径在 AWS 50 Gbps ENA 上比内核 TCP 高 **4.1×/2.3×**（有 PPG）/ **2.7×/2.1×**（无）。

## 隐含假设与批判性分析

1. **"CPU 核免费"是全文最脆弱的假设**。论文以 14.5%–45% 的集群 CPU 利用率论证开销可接受，并算出"用 16 核换 7.5% GPU 效率"。但这 16 核**必须是独占、关中断、绑核的高优先级核**，而 ML 集群调度器本就为 NCCL CPU proxy 预留核；再叠加 per-NIC engine、pacer、以及 MoE 服务侧的请求调度/tokenize/KV 管理，推理节点的 CPU 预算会紧张得多。§7 只给出"预留额外核 + 关中断"的定性方案，无 CPU 受限（如 8–16 核/节点）配置下的实测。
2. **只验证 RTT + 丢包两种信号，绕不过的物理限制被轻描淡写**。ECN 与 packet trimming 是数据中心低延迟 CC 的核心信号（DCTCP、NDP、Homa 均依赖），拿不到就退回延迟驱动。作者以"ML 是 bulk 传输、容忍噪声"辩解，但这恰好**抹掉了它对延迟敏感负载的适用性**：同一网络若要承载 MoE 服务的点对点 hidden state 交换（本文 §6.2 自己就这么做），RTT 噪声与丢包作为唯一信号在微秒级尾延迟目标下会明显吃亏。
3. **控制合并与丢包恢复精度存在结构性张力**。丢包实验自述"任何包丢失会导致整个 chunk 丢失"，即 32 KB 粒度下丢一个 4 KB 包的代价被放大到 8 倍。实测 1/4096 下仅掉 1%，但该实验**用单 QP、关闭 CC、16 inflight**，且作者无法在真实 CX_IB 网卡上注入丢包，硬件对照数字全部**引用 Flor 的论文**而非自测；chunk 粒度在真实高丢包叠加多路径乱序时的行为缺少证据。
4. **可扩展性论证依赖"大消息"负载特性，部分证据靠合成放大**。QP 扩展性、control coalescing、connection splitting 的收益都建立在"包基本为 MTU 大小"上。MoE 细粒度 EP 通信恰是 7 KB 级小消息（参见 [[UEP-OSDI26]]），此时 QP 换出与每 chunk 控制面开销都会被放大。本文对 MoE 的处理是"用 DeepSeek-V3 trace 在 PyTorch/NCCL 上仿真"，而非真实 320 卡部署。
5. **证据完整性与故障语义有缺口**：图 15（QP 数-带宽归因）自述"camera ready 时已无法访问任何测试床，只能从旧日志取 CX-7 至 128 QP 的数据"；CX_IB 的 baseline 是"关闭 NVLink/SHM 模拟大集群"，与实际多机 all-to-all 的 QP 数与拥塞形态不同。用户态 transport 又意味着 CC 状态、重排序缓冲、pacer 全随进程生死——进程崩溃或核被抢占时，网卡上残留的 in-flight 写如何不越界、如何与 QP 状态机对齐，论文未涉及。
6. **与 GPU 发起通信的兼容方案代价未闭合**：论文提出经 CPU-assisted IBGDA 把 UCCL-Tran 塞进 CPU proxy，却直接引用 NVIDIA 数据说该模式**损失 10% 性能**并列为 future work——而 GPU 发起恰是 MoE EP 的主流方向，这 10% 会吃掉本文不少收益。

## 关联脉络

- **RDMA 与集合通信底座**：[[NCCL]]（本文作为其 net plugin 落地，改约 170 行即支持 UD 路径）、RCCL、[[RDMA]]（UC/RC/UD QP 语义是全文机制基础）。
- **前作与协议谱系**：Flor、ZeroNIC、Google Falcon / Snap、AMD Pensando P4、SCR、MRC 各自覆盖「可扩展 RDMA」的一角；UEC 标准化的两条多路径路线（发送端 SMaRTT-REPS / STrack、接收端 EQDS）本文均实现，MLT 启发其按需丢包恢复定制。
- **同批次姊妹工作**：[[UEP-OSDI26]] 与本文同作者群、互补——UEP 把**专家并行的 token 级 GPU 发起通信**控制面交给 CPU 代理以换取跨厂商可移植性，UCCL-Tran 把**集合通信的传输控制面**交给 CPU 以换取协议可演化与多路径；两者都在论证"GPU 服务器的富余 CPU 核 + libibverbs 是最佳可扩展层"。UEP 在 related work 中把本文列为"保留 CPU 驱动设计、做软件包喷洒等传输优化"的正交工作。
- **负载驱动方**：[[MoE]]（专家并行 all-to-all 与 incast）、[[Model-Parallelism]]（多级并行的 gather/reduce-scatter）、[[Disaggregated-Serving]]（PD 分离的点对点）；上游 Megatron-LM / AMD Primus，下游 [[SGLang]]、[[vLLM]] 均可直接挂该插件。
