---
type: paper
title: "LifeSketch：面向可编程交换机的生命周期感知活跃流计数"
full_title: "LifeSketch: Lifecycle-aware Active Flow Counting on Programmable Switches"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857021.pdf]]"
source_md: "[[3828523.3857021.md]]"
tags: [programmable-switches, network-telemetry, sketch, cardinality-estimation, P4, Tofino]
updated: 2026-11-29
---

# LifeSketch：面向可编程交换机的生命周期感知活跃流计数

> **原题**：LifeSketch: Lifecycle-aware Active Flow Counting on Programmable Switches

## 核心问题与洞察

在 DDoS 防御（如 SYN flood 检测）与数据中心负载均衡等场景中，网络系统需要实时掌握当前处于**活跃状态（active）**的网络流数量（§1）。然而，传统基数估计 sketch（如 HyperLogLog、HLL-tailcut）和滑动窗口 sketch（如 SHE、TardySketch）均以固定或滑动时间窗口近似活跃流，存在两类系统性偏差：
- **低估长寿命低速率流**：固定窗口会丢弃跨窗口持续存在但发包间隔较长的活跃流；
- **高估短寿命或已终止流**：流标识符被高度压缩到共享寄存器甚至单比特中，无法在连接显式关闭（`FIN` 握手或 RDMA QP 释放）或超时后精确删除单条流记录，导致大量过期流残留（§1、§2、§7）。

**核心洞察**：要兼顾可编程交换机的线速/低内存约束与流生命周期语义，必须在 sketch 中显式建模流的 `active` / `timeout` / `closed` 三态转移（§2），并通过**流指纹自适应采样**把“全量流追踪”转化为“在固定容量桶内精确维护高采样质量的子集生命周期”。只要保证各桶仅保留指纹最小的 $k$ 条活跃流并由 guard 阈值记录采样边界，就能同时实现 $O(1)$ 插入/显式删除与无偏基数估计（§3）。

## 核心设计

LifeSketch 围绕四项约束设计：区分单流（`[R1]`）、按生命周期细粒度删除（`[R2]`）、紧凑内存（`[R3]`）与全操作 $O(1)$ 复杂度（`[R4]`）（§3.1，图 1），包含三大算法组件与三项面向 RMT 可编程交换机的硬件优化：

1. **流级自适应采样（Flow-wise Adaptive Sampling，§3.2，图 2）**
   - 将流指纹空间 $[0, 2^{|FP|})$（满足 $2^{|FP|} \gg N$）抽象为“飞镖盘”面积切分过程：右侧为受监控区（monitored area），左侧为非监控区（unmonitored area）。
   - 随着活跃流数量逼近存储上限，系统驱逐监控区中指纹最大的流并将分界线向右收缩，从而在不溢出内存的前提下动态调低采样率；查询时只需将活跃采样计数除以当前采样率即可得到无偏估计。

2. **虚拟桶数组与生命周期操作（Virtual Bucket Array，§3.3–3.5，图 3–4、算法 1）**
   - 逻辑上共 $m$ 个虚拟桶 $B[i]$，每桶包含 1 个 guard cell 与 $k$ 个 normal cell；物理上拆分为独立的 $m \times 1$ 数组 $G$（仅存阈值指纹）与 $m \times k$ 数组 $C$（存指纹 $FP$ 与时间戳 $TS$），以适配 P4 流水线布局。
   - **插入**：计算 $i = H_B(f) \bmod m$ 与 $FP_f = H_{FP}(f)$。若 $FP_f \ge G[i]$ 直接忽略；否则扫描桶内 $k$ 个 normal cell——命中同指纹则刷新 $TS$，存在空槽（$\infty$）或超时槽（$t_{cur} - TS \ge T$）则直接写入；若均满，则找出桶内最大指纹 $C[i]_{\max}.FP$，保留较小者并把较大者（或 $FP_f$）更新至 $G[i]$（图 4a–4c）。
   - **生命周期感知删除**：收到 `delete` 事件（如 TCP 四次挥手）时定位 $B[i]$ 并扫描 $k$ 个槽位，命中 $FP_f$ 即将其重置为 $\infty$ 并更新 $TS$（图 4d）。若终止信号丢失，则由超时阈值 $T$ 在后续插入或估计阶段自然淘汰。
   - **估计器（式 1）**：单桶估计为 $\widehat{n_i} = \frac{2^{|FP|} \sum_{j=0}^{k-1} 1\{C[i][j].FP \neq \infty\} 1\{t_{cur} - C[i][j].TS < T\}}{G[i]}$，总活跃流数为 $\widehat{n} = \sum_{i=0}^{m-1} \widehat{n_i}$。理论分析给出相对标准误差为 $SE(\hat{n}/n) = \sqrt{\frac{N}{n(k-1)m}} = 1/\sqrt{(1-\theta)m(k-1)}$，其中 $\theta = 1 - n/N$ 为峰值删减比（§5.1，Theorem 1–3）。

3. **阈值再生机制（Rejuvenation，`LifeSketch+RE`，§3.6–3.7，图 5–6）**
   - 原生 LifeSketch 的 $G[i]$ 只降不升：流量高峰消退后大量 normal cell 被释放，但过低的 $G[i]$ 仍会拒绝大部分新流，导致误差按 $\sqrt{N/n}$ 放大（图 5）。直接抬高 $G$ 又会造成先前已存在但未被采样流的状态缺失（visibility gap）。
   - `LifeSketch+RE` 引入二级候选阈值 $Z$ 与等待起点 $TS_Z$：当存在空闲/过期 cell 且新流满足 $fp > Z \ge G$ 时，临时接纳该流并更新 $Z \gets fp$，开启时长为 $T$ 的等待期 $[TS_Z, TS_Z + T)$。等待期内仍按保守规则允许新小指纹替换最大 cell 并同步下调 $Z$；待完整过期窗口 $T$ 结束后，旧低阈值下的不可见流已全部超时失效，系统安全执行 $G \gets Z$（图 6）。

4. **Intel Tofino P4 数据面实现与优化（§4，图 7）**
   - **消除循环依赖（§4.2）**：$FP$ 与 $TS$ 存在相互依赖（超时需清理 $FP$，匹配 $FP$ 需更新 $TS$）。利用“新 $FP$ 更小时无需检查 $TS$ 即可直接交换”的性质，将读与条件更新封装进原子 `RegisterAction`，仅对极少数需清理或特殊处理的报文从 ingress deparser 选择性 recirculation 回 ingress 流水线。
   - **类冒泡比较策略（§4.3）**：将 $k$ 个 normal cell 映射至相邻流水线 stage 依次比较并把更大指纹向后“冒泡”交换，最后在尾端与 guard cell 比较（跳过空标记 $\infty$），避免跨 stage 重复访存同一寄存器。
   - **单阶段查表消分支（§4.4）**：以 $\Delta_{fp}$ 与 $\Delta_{time}$ 作为联合 match key，利用 RMT match-action table 在单个 stage 并行完成 ternary 与 range 匹配，取代复杂跨阶段条件分支。

## 关键证据

论文在 Edgecore Wedge 100BF-32X（Intel Tofino，32×100Gbps）交换机、Xeon 服务器及真实（CAIDA-2016 264.3M 包、CAIDA-2019 283.7M 包，以源 IP 为流标识）与合成数据集上进行了评估（§6，超时期 $T = 150\text{s}$，软件默认 $k=8$，硬件 `LifeSketch(p4)` 受 12-stage 限制设 $k=2$）：

- **显著优于固定/滑动窗口基线（§6.4，图 13–14）**：在 8KB 内存、120–300s 窗口对比中，LifeSketch 相对 HyperLogLog 系列平均降低 MRE 达 `68.03×`，相对滑动窗口框架 SHE 降低 `41.67×`；`LifeSketch+RE` 进一步将 MRE 降幅扩大到相对 HLL 系列的 `73.53×` 与相对 SHE 的 `46.73×`。时间序列曲线（图 14）证实 60s 窗口会系统性低估、150s 窗口会系统性高估，而 LifeSketch 始终紧贴真实活跃流数量。
- **高删减比例与突发负载下的稳定性（§6.2–6.3，图 10、图 12）**：在删减比 $\theta = 0.9$（90% 流已删除）的极端场景下，仅用 8KB 内存 MRE 仍保持在约 `0.1`，128KB 时降至约 `0.02`，CPU 吞吐稳定在 `11`–`13 Mops`（图 10）。在 150s 注入脉冲流量后逐步删除的消融实验中，标准 LifeSketch 的 RSE 持续偏高，而 `LifeSketch+RE` 在经历一个 $T=150\text{s}$ 窗口（300s 之后）成功恢复 $G$，使 RSE 显著回落（图 12）。
- **Tofino 线速部署与轻量级资源消耗（§6.5–6.6，表 1）**：`LifeSketch(p4)` 成功编译为 11-stage P4 程序，理论线速上限 `9,672 Mpps`；在 CAIDA-2016 上，至多 128KB 内存配置下的 recirculation 比例仅 `0.01%`–`0.15%`。16KB 内存配置的硬件资源占用如下（表 1）：

| 硬件资源 | 平均每 Stage 占用 | 最大单 Stage 占用 |
|---|---|---|
| Hash bits | 5.388% | 22.115% |
| TCAM | 4.166% | 8.333% |
| Meter ALUs | 12.500% | 50.000% |
| VLIW | 5.989% | 12.500% |
| SRAM | 2.500% | 7.500% |

## 隐含假设与批判性分析

1. **硬件深度严重受限（$k=2$ vs. $k=8$）**：Tofino-v1 仅 12 个 stage，每个 normal cell 需独立占级及配套 Meter ALU（单 stage 峰值已达 `50.000%`，表 1），迫使 `LifeSketch(p4)` 将每桶槽位数压缩到 $k=2$，导致实测精度略低于软件版（§6.1、§6.4）。在已承载路由、ACL 与其他遥测任务的多租户交换机上，11-stage 的占用是否过重仍需进一步压缩或借助折叠/虚拟化设计。
2. **仅支持基数估计，不支持成员查询**：作者在 §6.1 明确指出 LifeSketch 不保证单流成员查询（未评测 precision/recall），只能回答“当前有多少活跃流”，无法替代流表或 Bloom filter 回答“某流是否仍活跃”（如 SmartCookie、SetD4 所做）。
3. **再生延迟与缺失删除信号的滞后**：当连接无显式关闭信号（如 UDP/静默断连）时，流状态需等待完整超时 $T$ 才能释放；`LifeSketch+RE` 也必须等待一个完整 $T$（实验中为 150s）才敢提升 $G$（§3.7、§6.3）。这意味着若网络在短于 $T$ 的周期内频繁出现剧烈峰谷震荡，`Z` 会持续被压低，再生机制可能长期无法完成晋升。
4. **评估流粒度偏粗**：真实轨迹评估（§6.1）以源 IP 作为 flow label（主机级活跃数），而数据中心连接负载均衡与状态监测通常需要 5-tuple 级流计数；高并发 5-tuple 场景下的绝对基数 $N$ 更大，对指纹位宽 $|FP|$、时间戳精度与碰撞容忍度要求更高。

## 关联脉络

- **核心技术概念**：[[Cardinality-Estimation]]、[[Adaptive-Sampling]]、[[Programmable-Data-Plane]]、[[Flow-Lifecycle-Management]]
- **核心实体与基线系统**：[[Intel-Tofino]]、[[P4]]、[[HyperLogLog]]、[[SHE]]、[[SmartCookie]]
- **学术谱系**：继承了指纹采样与轻量驱逐思想（如 HeavyKeeper、Elastic Sketch），同时弥补了经典插入型基数估计（[[HyperLogLog]]、HLL-TC）与滑动窗口流测量（[[SHE]]、TardySketch）缺乏单流删除语义的空白；与面向硬件数据平面的可删集合结构（SetD4、[[SmartCookie]]）形成互补——后者侧重成员判断，LifeSketch 侧重无偏活跃基数估计。
