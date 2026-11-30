---
type: paper
title: "CAVER：通过搜寻较轻拥塞路径增强 RDMA 负载均衡"
full_title: "CAVER: Enhancing RDMA Load Balancing by Hunting Less-Congested Paths"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857047.pdf]]"
source_md: "[[3828523.3857047.md]]"
tags: [rdma, load-balancing, programmable-switches, data-center-networks, p4]
updated: 2026-11-29
---

# CAVER：通过搜寻较轻拥塞路径增强 RDMA 负载均衡

> **原题**：CAVER: Enhancing RDMA Load Balancing by Hunting Less-Congested Paths

## 核心问题与洞察

在数据中心网络（如 RoCEv2）中，RDMA 流量通常以线速突发发送，链路拥塞状态在单个 RTT 内即可剧烈波动。然而，现有 RDMA 负载均衡（Load Balancing, LB）机制受限于有限的拥塞视野，难以充分利用多路径带宽：
- **无感知或仅依赖局部信号的方案**（如 ECMP、STELLAR、DCP 以及应用层 QP-scaling 轮询）无法感知下游路径拥塞，在链路故障或非均匀背景流量导致的网络不对称场景下性能显著退化（§1、§2.1）。
- **基于在途流反馈的方案**（如 ConWeave、Proteus、FLB、MP-RDMA、STrack、CONGA）只能观测当前已有流量经过的路径拥塞状态，对未使用的潜在空闲路径缺乏可见性（§2.1、§2.2）。
- **主动探测与控制面方案**（如 HULA、Hermes、SGLB）要么因高频探测带来显著带宽开销，要么因依赖交换机控制面聚合而无法及时追踪亚 RTT 级拥塞变化（§2.2）。
- **仅追逐单一最优路径的并发冲突**：类似 HULA 仅收集“拥塞最轻路径”的做法，在短时间窗口内多流并发到达时，由于状态传播延迟，所有并发流会被同时导向同一条最优路径，引发严重的路径竞争与拥塞（§2.4）。

**核心洞察**：
1. **跨流 ACK 矢量共享**：RoCEv2 网络中大量 ACK 报文（经由 ECMP 路由）几乎时刻流经全部链路（§1、§2.3）。若在数据面通过类似矢量路由协议（RIP/BGP）的机制让不同流的 ACK 在交换机中交换路径片段的拥塞信息，就能以极低开销推断出未经当前流探测的多条路径状态，打破单流单路径观测限制。
2. **搜寻“可接受路径”而非仅盯紧最优路径**：在数据中心常见的高并发场景下，只需筛选出残余带宽不低于最优路径一定比例的“较轻拥塞路径（Acceptable Paths）”并分散选择，即可兼顾避开拥塞与消除并发流冲突（§2.4）。

## 核心设计

CAVER 是一个完全运行在交换机数据面的拥塞感知 RDMA 负载均衡框架，包含**路径信息收集（Path Information Collection）**与**路由决策（Routing Decision）**两大模块（图 2），可同时增强包粒度（Packet-level）与流/流片/子流粒度（Flow/Flowlet/Subflow-level）的 LB 方案（§3）。

### 1. 路径信息收集与 Give-and-Take 策略（§3.1）

- **端口拥塞度（CE）估算**：每个交换机端口维护 32-bit 的 `DRETable`（Discounting Rate Estimator，类似 CONGA），随发送数据包累加字节数并按固定周期 $T_{\text{DRE}}$ 以因子 $\alpha$ 衰减（等效时间窗 $W = T_{\text{DRE}}/\alpha$），再归一化为 8-bit 拥塞度 $CE = \frac{DRE}{C \cdot W} \times 255 \in [0, 255]$（§3.1）。
- **最轻拥塞路径发现**：交换机维护 `BestTable`（以目的主机 IP 为键，记录 32-bit 路径端口链、8-bit 路径最大 CE 与 32-bit 时间戳）。沿 ECMP 转发的 ACK 报文携带 `BestPath` 与 `BestCE`，逐跳与本地 `DRETable` 结合并取路径最大 CE，通过跨流共享不断刷新各目的端的最轻拥塞路径（图 3）。针对包粒度 LB，还维护以 `(目的 IP, 出端口)` 为键的 `RemoteCETable` 以记录各出端口下游最轻拥塞路径的 CE。
- **可接受路径判定与 Give-and-Take 传播**：若路径 $p$ 满足残余带宽比例 $255 - ce_p > \beta \times (255 - ce_{best})$，则视为可接受路径（§3.1）。由于可编程交换机流水线单阶段内对同一寄存器数组仅能访问一次（如 Tofino1 仅 12 级），在单个 ACK 中携带并读取多条路径会导致流水线级数超限或包循环（Recirculation）降速。为此，CAVER 设计了 **Give-and-Take 交易机制**（图 4）：
  - 每台非 ToR 交换机为每个目的端在 `GoodTable` 中仅保存**一条**可接受路径；每个 ACK 除 `BestPath/BestCE` 外，仅额外携带**一条** `GoodPath/GoodCE`。
  - 当 ACK 经过交换机时，先将 ACK 或 `GoodTable` 中已不再满足可接受阈值的过期路径替换为当前 `BestTable` 中的最优路径，随后双方互换 `GoodPath`（ACK 将携带的路径“给”交换机，并“取”走交换机原存路径）。该过程仅需顺序访问 `BestTable` 和 `GoodTable` 两个阶段即可完成，且同一流的不同 ACK 会自然带回多样化的无重复路径。

### 2. 路由决策与无冲突路径选择（§3.2）

- **包粒度切分（Split Ratio）**：在支持逐包自适应路由的交换机上，利用本地 `DRETable` 与 `RemoteCETable` 执行 **Power-of-Two Choices**：每次随机采样两个可用出端口，比较两者的 $\max(\text{本地 CE}, \text{远端 CE})$ 并选较轻者（过期 `RemoteCE` 置 0 以鼓励探索）。两张表均被拆分为两个子表以实现单遍查表。
- **流粒度无冲突选路**：源端 ToR 维护容量为 $K$ 的环形缓冲区 `PathTable`（默认 $K=4$）和缓存流选路结果的 `FlowTable`（图 5）。新流首包到达时，ToR 从 `PathTable` 中选取**最新到达且尚未被使用、未超过新鲜度阈值 $T_{\text{exp}}$** 的可接受路径（每条候选路径至多被一条流使用），并将其编码进 4 字节源路由包头；若无可用路径则回退至 ECMP。后续同流数据包命中 `FlowTable` 直接沿既定路径转发，避免乱序。
- **兼容性与增量部署**：可直接替换 QP-scaling、MP-RDMA/STrack 的随机路径分配，或为 ConWeave/FLB 提供重路由目标路径；在部分部署场景下，核心交换机无需支持 CAVER，只需由前置 CAVER 交换机压入 MPLS 出端口标签即可透明转发（§4.2）。

### 3. 硬件实现与开销（§3.3、§3.4）

- 全部状态以 Tofino SRAM 寄存器数组实现，无需报文循环、镜像或组播。在 5 万主机规模下，流粒度 LB 在非 ToR/ToR 交换机分别消耗 0.9 MB 和 6.6 MB SRAM；包粒度 LB 约消耗 8.5 MB/交换机。
- 数据包头增加 4 字节路径字段（1.5KB MTU 下仅占 0.27%），ACK 增加 10 字节（相对 62 字节 RoCE ACK 增加 16%）。
- 默认参数为 $\beta = 0.8$、$K = 4$、$T_{\text{exp}} = 50\text{ us}$、$\alpha = 0.2$、$T_{\text{DRE}} = 10\text{ us}$（$W = 50\text{ us}$）。

## 关键证据

作者在 NS3 仿真（基于 ConWeave 增加约 1300 行 C 代码，主拓扑为 256 主机 3 层 Fat-Tree，2:1 收敛比，DCQCN + PFC，默认 ACK ratio 为 1）与 Tofino1 硬件测试床（双 Tofino1 虚拟化为 2 Leaf + 2 Spine，2:1 收敛比）上进行了全面评估（§4）：

- **整体 FCT 降低（§4.1、图 6）**：在 AliCloud Storage 80% 高负载下，相比各基线最优者，CAVER 将平均 FCT slowdown 降低 12%（小流 <20KB 降 9%，大流 >100KB 降 18.75%）、p99 尾延迟降低 20%；相比 ConWeave（高负载下因重排序缓冲区引发 PFC 扩散），平均和 p99 FCT slowdown 分别降低 47% 和 32%（摘要报告相比 SOTA 最高提升达 46.0% 与 32.2%）。
- **多拓扑与高并发表现（§4.1、图 7、图 8、表 1）**：
  - 在 2 层 CLOS（70% 负载）与双上行 Bonding 3 层 Fat-Tree（60% 负载，32 条等价路径）下，分别优于 ECMP 44.4% 与优于 ConWeave 50%。
  - 在强并发流场景下，相比最强基线将平均 FCT slowdown 降低最高 42.2%（全文本摘要提及高并发下最高提升 55.6%），有效缓解 CONGA/HULA 的路径争抢。
  - 在混跑 30% 云业务流量的 LLM 训练负载（表 1）中，CAVER 取得最低的平均（5.25）与小流（3.10）FCT slowdown，而 ConWeave 虽大流略优（26.44 vs 30.44）却明显拖累小流（4.68）。
- **消融、不对称性与 ACK 比例敏感性（§4.2、图 9–图 14）**：
  - 与 MP-RDMA 和自适应路由（AR）结合时，在非均匀背景流量下分别带来最高 45.4% 和 31.2% 的性能提升；在链路带宽减半不对称故障下提升 AR 最高 15.8%。
  - 60% 负载下，关闭跨流信息共享或关闭可接受路径机制分别导致性能下降 38.3% 与 18.8%；80% 的 50 us 窗口内 CAVER 可找全所有可接受路径。
  - 在 Mellanox 默认 ACK ratio = 52 时仍能取得至少 8.6% 的 FCT 改善（1:10 时达 25.0%）；部分部署（Partial deployment）相比 ECMP 仍有 19.2% 的提升（§1、图 12b）。
  - 冷启动仅需 2–3 个 RTT（20 us）即可为 80% 的流找到优于 ECMP 的路径，稳态覆盖率达 87%，所选路径与真实零延迟最轻拥塞路径的 CE 差距控制在 20% 以内。
- **硬件测试床与资源占用（§4.3、图 15、表 2）**：在 Tofino1 测试床 60% 负载下，相比 ECMP 平均 FCT 降低 11%–49%，尾延迟降低最高 86.5%。1 万主机规模下，流粒度与包粒度实现的 ALU、Gateway、SRAM、TCAM 占用均低于 20%（ToR SRAM 分别仅 16.5% 和 17.4%）。

## 隐含假设与批判性分析

1. **对 ACK 报文频率与对称转发假设的依赖**：CAVER 的视野广度高度依赖网络中活跃 ACK 的覆盖率与 ECMP 分散度。虽然论文验证了 ACK ratio = 52 时仍有 8.6% 增益，但在单向突发、极稀疏短连接或同步冷启动（如 LLM 集体通信 barrier 后的首批同步流，§5）阶段，路径表仍会陷入“无历史 ACK 可用、短暂回退 ECMP”的冷启动拥塞窗口。
2. **不主动重路由长流（Elephant Flows）的权衡**：从 LLM 训练实验（表 1）可见，CAVER 专注于优化新流的初始选路，而不像 ConWeave 那样在流生命周期内动态重路由已有大流；当两条以上长流在路径选定后才因外部突发发生冲突时，大流自身无法在流中途迁出（只能让后续小流绕行）。
3. **路径编码长度与交换机硬件对齐开销**：4 字节路径头假定网络跳数不超过 4 跳（3 层 Fat-Tree），跨地域或更深层级拓扑需扩大包头与寄存器位宽；此外，受限于 Tofino 寄存器最小 128-bit 分配粒度，理论约 4.5%–5.7% 的 SRAM 需求在实际部署中放大至 16.5%–17.4%（表 2），在 5 万主机规模下包粒度方案（约 25 MB）已超出 Tofino1 的 15 MB 上限，需依赖 Tofino2 或多条目位打包优化（§4.3）。
4. **评估基线在硬件测试床上的局限**：由于缺乏公开 P4 实现或受限于 Tofino2 特性依赖，硬件测试床（§4.3）仅对比了 ECMP，未能与 ConWeave、FLB 等最新硬件方案做实机同台对比。

## 关联脉络

- **直接对比与基线系统**：[[CONGA]]（引入 DRE 估算链路 CE）、[[HULA]]（可编程数据面主动探测最优路径）、[[ConWeave]]（ToR 乱序重排与流重路由）、[[ECMP]]、[[MP-RDMA]]、[[STrack]]、[[FLB]]、[[SGLB]]。
- **核心网络技术**：[[RDMA-Load-Balancing]]、[[In-Network-Telemetry]]、[[Programmable-Switches]]、[[Data-Center-Networking]]。
- **典型应用场景**：[[Distributed-LLM-Training]]、云存储与高并发 RPC（AliCloud Storage、Solar RPC）。
