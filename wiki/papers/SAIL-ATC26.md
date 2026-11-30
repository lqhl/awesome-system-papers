---
type: paper
title: SAIL：面向跨数据中心 RDMA 的可扩展网内辅助丢包恢复
full_title: "SAIL: Scalable In-Network-Assisted Loss Recovery for Cross-Datacenter RDMA"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857022.pdf]]"
source_md: "[[3828523.3857022.md]]"
tags: [rdma, cross-datacenter, loss-recovery, selective-repeat, programmable-switch]
updated: 2026-11-29
---

# SAIL：面向跨数据中心 RDMA 的可扩展网内辅助丢包恢复

> **原题**：SAIL: Scalable In-Network-Assisted Loss Recovery for Cross-Datacenter RDMA

## 核心问题与洞察

随着分布式 LLM 训练与多区域存储等跨数据中心应用兴起，RDMA 凭借高吞吐、低 CPU 开销成为跨数据中心传输的重要候选技术，但长距链路（long-haul links）普遍存在拥塞丢包与物理链路损伤。将无损以太网常用的 PFC 直接扩展至长距链路在硬件上不可行：例如在 400 Gbps、10 ms RTT 的链路上，BDP 约 500 MB，远超商用交换机 20–200 MB 的片上总缓冲，且 PFC 无法应对随机丢包（§1.1）。同时，商用 RDMA NIC（RNIC）在 Reliable Connection (RC) 模式下默认采用的 Go-Back-N (GBN) 恢复机制会在单个丢包后回退重传最多一个 BDP 的在途数据，严重浪费长距带宽并恶化流完成时间（FCT）（§1.1）。

既有面向跨数据中心 RDMA 的 Selective Repeat (SR) 方案均受制于**单点资源扩展性瓶颈**（§1.2，图 1）：
1. **RNIC 端 SR**（如 IRN、ConnectX-6 Dx / ConnectX-7 / BlueField-3）：受限于网卡片上 SRAM 容量，发送窗口极小（例如 ConnectX-6 Dx 最大窗口仅 512 个包，在 1024 B PMTU 下仅覆盖 512 KB，比 500 MB BDP 低三个数量级）；即便使用按需分配的共享 bitmap 池（MELO、FaSR），硬件状态仍随恢复窗口与并发丢包数增长。
2. **主机软件 SR**（如 Flor、UCCL）：借助 Unreliable Connection (UC) 并在主机软件执行可靠性控制，虽突破了 RNIC bitmap 限制，却使主机 CPU 在无丢包时也必须深度参与逐包或分片调度，消耗大量计算周期；而 SRNIC、OmniDMA 等混合方案则需修改 RNIC 硬件。
3. **网内交换机 SR**（如 NetRT、LR2）：在 ToR 或数据中心互联（DCI）交换机缓存 BDP 规模的乱序包或副本，片上内存开销随 BDP 和并发流数急剧膨胀，集中释放缓存还易引发瞬时拥塞。

**核心洞察**（§1.3）：实现 SR 包含三项核心职责——**丢包检测、乱序包缓存与数据重传**。将其全部压在单一组件上必然撞上该组件的资源天花板。SAIL 提出跨组件解耦协同架构：利用主机充裕的内存直接承载 BDP 级乱序数据落盘，利用数量有限且处于跨数据中心边界的 DCI 可编程交换机执行不随流数扩张的轻量丢包检测，同时让未修改的商用 RNIC 留在无丢包快路径（common-case fast path）中处理绝大多数正常包，主机软件仅在发生丢包和消息完成校验时低频介入。

## 核心设计

SAIL 不修改 ToR 交换机与商用 RNIC 硬件，由发送端/接收端 DCI 交换机（S-DCI / R-DCI）和与原应用同进程运行的用户态代理（S-agent / R-agent）协同完成三阶段恢复流程（§2.1，图 2）。应用仍使用标准 RC data QP 传输数据，Agent 为每条跨数据中心 RC 连接额外建立一条备用 UC QP，用于传递控制信号与精确修复数据。

### 1. 宏流聚合与延迟元数据捎带丢包检测（§2.2）

为消除交换机上的 per-flow 状态开销，S-DCI 将发往同一远端数据中心的单路径跨数据中心流量聚合为单一宏流（macro-flow），在 InfiniBand BTH 之后插入自定义的 Macro-Sequence Header (MSH)，R-DCI 接收后剥离 MSH 还原原始报文（图 3）。

- **Delayed-piggyback 机制**（图 4）：S-DCI 维护一个大小为常量 $M$（$M > 1$）的元数据槽位数组。当宏序号（M-SN）为 $seq$ 的数据包到达时，S-DCI 读取第 $(seq \bmod M)$ 号槽位中保存的包 $seq - M$ 的恢复元数据（23 字节，包含五元组、目的 QPN、opcode、PSN、payload length；若为 `RC_WRITE_FIRST` / `RC_WRITE_ONLY` 等写首包则附加 VA 与 R_Key），将其写入当前包的 MSH，再用当前包的元数据覆盖该槽位（图 4(a)）。
- **$O(1)$ 精确丢包识别**：R-DCI 同样维护 $M$ 个槽位追踪各模数位置最近到达的 M-SN。当包 $seq$ 到达时，若发现对应槽位记录的 M-SN 发生跳跃（例如图 4(b)-(c) 中在 $M=4$ 下槽位 1 从 33 跳变到 41），R-DCI 即可立即判定 $seq_m = seq - M$（37）丢失，并直接依据当前包 MSH 中捎带的元数据识别丢失包所属流与具体 PSN。
- **突发容错与扩展**：单槽位机制可容忍最多 $M$ 个连续突发丢包，空间与时间复杂度均为 $O(1)$。在高丢包环境下，SAIL 支持增大 $M$ 或启用 multi-slot piggybacking（由 $seq + k \times M$ 多包冗余捎带），以少量带宽代价指数级降低元数据丢失概率。

### 2. 基于 Dummy 包注入的乱序包接收（§2.3）

为在不修改 RNIC 的前提下保留丢包之后的合法载荷，R-DCI 将接收端主机目标内存直接用作乱序缓冲区，通过构造并注入假包（dummy packet）使送达接收端 RNIC 的包流在 PSN 上保持严格连续，从而避免触发 RNIC 的 GBN 回退。

- **Dummy 包构造与有序释放**：一旦获得丢包元数据，R-DCI 构造协议合法、具有相同五元组、QPN、opcode、PSN、payload length（写首包还还原 RETH 字段）的 dummy packet。R-DCI 维护两个逻辑队列 $Q_{normal}$ 与 $Q_{dummy}$ 以及寄存器 $Seq_{next}$，持续比对两队列队头并按 M-SN 递增顺序释放报文，保证每个流内部 PSN 有序。
- **不可恢复空洞检测与安全回退**：若发生超过 $M$ 个连续丢包导致 $seq_m$ 与 $seq_m + M$ 同时丢失，R-DCI 无法获取丢包元数据，等待会导致 $Seq_{next}$ 阻塞。为此 R-DCI 维护界限寄存器 $Seq_{bound} = \max(\text{observed M-SN}) - M$；当 $Seq_{bound} > Seq_{next}$ 时，表明 $Seq_{next}$ 已超出检测窗口且不可能再收到对应元数据，R-DCI 立即将 $Seq_{next}$ 推进至 $\min(Seq_{bound}, \text{head}(Q_{normal}), \text{head}(Q_{dummy}))$（并辅以超时兜底释放）。此时缺失 PSN 暴露给接收端 RNIC，由其安全回退至原生 GBN 恢复。

### 3. 精确数据修复与完成校验（§2.4）

- **零拷贝精确修复**：R-DCI 检测到丢包后通过镜像通道向 R-agent 发送丢包通知；R-agent 将缺失 PSN 记入 loss queue，经备用 UC QP 向 S-agent 发送软件 NACK（对于双边 `SEND`/`RECV` 操作，NACK 中附带匹配的接收缓冲区上下文）。S-agent 结合连接起始 PSN、固定 PMTU 与 WQE 中的 payload length 计算源内存偏移，通过备用 UC QP 下发 `WRITE_WITH_IMM`（immediate value 携带被修复的 PSN），直接覆盖接收端被 dummy packet 填充的对应内存区域，全程无需额外内存拷贝与内核介入，且多处丢包修复可并发重叠执行。
- **异步完成校验与正确性保障**：由于 RNIC 感知不到被掩盖的丢包，且单边 `WRITE` 没有接收端 CQE，同时控制通知与数据面处于不同路径，R-agent 不能直接信任 RNIC 产生的 CQE。SAIL 让 R-DCI 在消息最后一个包通过时，沿与丢包通知相同的有序路径生成 message-end 通知，确保该消息所有已检测丢包都在 message-end 之前上报。R-agent 收到 message-end 通知后核对 loss queue，待该消息所有缺失 PSN 均修复完毕才向上层应用暴露 CQE（或通知 S-agent 触发发送端 CQE）。即便在罕见回退 GBN 的情形下，RNIC 在重传完成前也不会生成 CQE，且多次向同一目标内存写入相同正确数据仍保持最终一致性。

### 4. 原型实现（§3）

- **交换机数据面与控制面（§3.1）**：在 Barefoot Tofino 1 可编程交换机上以约 1600 行 P4 代码与约 130 行 C 控制面代码实现。由于 Tofino 1 缺乏直接可编程队列管理，原型利用数据包环回（recirculation）配合递增队列标签与 head tag 寄存器模拟 $Q_{normal}$ 与 $Q_{dummy}$，并用固定环回预算实现超时机制（Tofino 2 等具备更灵活队列管理能力的交换机可避免该环回模拟）；通过组播克隆足够载荷长度的当前包（或预先循环的 PMTU 模板包）并重写包头生成 dummy packet；通过镜像截断生成紧凑控制通知。
- **主机软件代理（§3.2）**：基于 Verbs 接口实现约 1600 行 C 用户态原型，生产环境中可进一步集成至 RDMA 用户态驱动或运行时 shim，以实现应用透明部署。

## 关键证据

论文结合硬件测试床实验（2 台 Tofino 1 交换机、配备双口 NVIDIA ConnectX-6 Dx 的服务器并限速 25 Gbps、DPDK 长距链路模拟器，默认单向延迟 5 ms、丢包率 0.1%、Websearch 流量分布，§4.1）与大规模 NS-3 仿真（双数据中心 $k=4$ FatTree、100 Gbps 域内链路、400 Gbps 接 DCI、800 Gbps 长距链路、10 ms 单向延迟、0.1% 丢包、DCQCN + 域内 PFC + 50% 域内背景流，§4.5）验证了设计：

- **饱和吞吐与 CPU 开销（§4.2，图 5）**：在 1% 随机丢包率下的单对流饱和测试中，SAIL 的 goodput 达到 RNIC-GBN 的 **8.8 倍**，比纯软件方案 Flor-1KB 高 **13%**（RNIC-SR 因 512 包发送窗口远小于 BDP 而吞吐最低）；与此同时，SAIL 将双端总 CPU 占用率相比 Flor-1KB 和 Flor-4KB 分别降低了 **92%** 和 **74%**。
- **突发丢包适应性（§4.2，表 1）**：在 0.1% 总丢包率下测试突发长度 $B=8, 16, 24$，扩大检测窗口至 $M=16$ 并采用 two-slot piggybacking，在 $B=24$ 时将 goodput 从默认配置的 18.19 Gbps 提升至 22.34 Gbps。
- **多流 FCT 与参数敏感性（§4.3，图 6–图 9）**：在默认多对流设置下，针对大于 5 MB 的大流，SAIL 相比 RNIC-GBN 降低平均 FCT **86%**、P95 FCT **90%**，P95 FCT 比 Flor-1KB 低 **39%**；在 1% 丢包率下（图 7），SAIL 相比 RNIC-GBN 将平均与 P95 FCT slowdown 分别降低 **93%** 和 **97%**，P95 较 Flor-1KB 降低 **48%**；在 0.8 负载下（图 8）平均/P95 slowdown 较 RNIC-GBN 降低 **76% / 89%**；在 20 ms RTT 下（图 9）平均/P95 FCT 较 RNIC-GBN 降低 **77% / 89%**。
- **交换机硬件资源消耗（§4.4，表 2）**：在 Tofino 1 上（$M=8$），SAIL 仅占用 9.38% Gateway、7.81% VLIW、21.62% ALU、12.22% Hash 与 8.13% SRAM，且不随并发流数或 BDP 增长。
- **大规模仿真与网内资源对比（§4.5，图 10–图 12）**：
  - **跨数据中心 FCT（图 10）**：SAIL 的 FCT CDF 几乎与理想无限窗口的 IRN-Ideal 重合；60% 负载下 P99 FCT 较 GBN、IRN 和 LR2 分别降低 **77.6%**、**81.2%** 和 **74.6%**，80% 负载下分别降低 **86.9%**、**79.4%** 和 **85.5%**。
  - **域内背景流与长距放大（图 11、图 12）**：由于不向发送端数据中心注入冗余回退流量，SAIL 在 60%/80% 负载下将发送端域内背景流 P99 FCT 较 GBN 降低 **82.7% / 91.4%**，较 LR2 降低 **82.1% / 81.8%**；长距链路字节放大开销较 GBN 降低 **92.5% / 90.6%**，较 LR2 降低 **76.5% / 82.8%**，且 60% 负载下零 PFC 暂停。
  - **缓冲与状态对比（§4.5）**：在 60%/80% 负载下，LR2 分别需要 **2469 MB / 2875 MB** 额外交换机缓冲和 **3.5 MB / 4.6 MB** SRAM，而 SAIL 在两种负载下均仅需 **31.2 KB** 额外缓冲和 **360 B** SRAM。

## 隐含假设与批判性分析

1. **支持的 RDMA 原语受限（§5）**：当前设计与评估仅覆盖具有单向数据传输特征的 RDMA `WRITE` 和 `SEND`/`RECV`。对于 `RDMA READ` 与原子操作（Atomic），需要在请求与响应两个方向上扩展元数据字段、对称部署恢复逻辑并维护额外的保序与完成语义，论文将其留作未来工作。
2. **同路径保序假设与多路径状态扩张（§5）**：SAIL 的宏流检测假设同一宏流内的数据包沿同一长距路径按序到达 R-DCI。若跨数据中心采用多路径负载均衡，S-DCI 需将流量按路径拆分为独立宏流，使交换机状态随长距路径数量（而非连接数）线性增长；若单路径内部发生轻量乱序，则必须增大 $M$ 来避免误报丢包，进而增加有序释放的等待延迟与临时缓冲。
3. **持续性拥塞与回退路径的耦合风险（§5）**：SAIL 旨在降低随机丢包与中等突发丢包的惩罚，而非消除拥塞根因，仍依赖 DCQCN 等拥塞控制机制协同。当发生长时持续拥塞或连续丢包超过窗口 $M$ 导致元数据不可恢复时，控制面不仅可能使备用 UC QP 自身成为瓶颈，还会触发部分连接回退至 GBN；此外，R-DCI 到接收主机的通知报文若在域内丢失，也需引入类似 LR2 的轻量可靠通知（序列号 + ACK/NACK 重传）。
4. **Tofino 1 队列模拟的环回带宽代价（§3.1、§4.4）**：由于 Tofino 1 硬件缺乏原生可编程队列，原型通过 recirculation 模拟有序队列，长距链路满载时平均每个数据包需环回一次，额外消耗等同长距链路速率的交换机处理带宽，高吞吐部署需预留专用环回端口或迁移至 Tofino 2 等新型交换机。
5. **主机端协同与高速硬件验证边界（§3.2、§4.1、§5）**：尽管保持了 RNIC 硬件不变，SAIL 仍要求通信双方同时运行软件代理以接管备用 UC QP 与 CQE 暴露（单边部署时需通过 R-DCI 上的 IP 白名单表旁路）；同时，受限于测试床服务器的 PCIe 3.0 x8 与 DPDK 模拟器性能，硬件实测仅验证了 25 Gbps 端口速率，400/800 Gbps 下的高并发真实表现仅由 NS-3 仿真支撑。

## 关联脉络

- **核心技术概念**：[[RDMA]]、[[Selective-Repeat]]、[[In-Network-Computing]]、[[Cross-Datacenter-Networking]]
- **相关系统与框架**：[[Flor]]（纯主机 UC 软件恢复基线，SAIL 借鉴其备用 UC QP 思路但将常见数据路径卸载回未修改的 RC RNIC）、[[IRN]]（受限于片上 SRAM 窗口的 RNIC 端 SR 方案）、[[LR2]]（同样基于 DCI 交换机的跨数据中心恢复方案，但依赖 BDP 级交换机乱序缓冲与 per-flow SRAM 状态）、[[DCQCN]]（SAIL 大规模仿真中所采用的拥塞控制协议）
- **硬件与评估基础设施**：[[Tofino]]（SAIL 数据面原型实现平台）、[[NS-3]]（用于 800 Gbps 跨数据中心与域内背景流耦合仿真）
