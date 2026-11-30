---
type: paper
title: "OpenOptics：用 time-flow table 解耦光数据中心网络的软硬件"
full_title: "OpenOptics: Enabling Open Research and Implementation of Optical Data Center Networks"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-lei-optical.pdf]]"
source_md: "[[nsdi2026-lei-optical.md]]"
tags: [optical-dcn, time-flow-table, programmable-switch, queue-management, research-framework]
updated: 2026-11-30
---

# OpenOptics：用 time-flow table 解耦光数据中心网络的软硬件

> **原题**：OpenOptics: Enabling Open Research and Implementation of Optical Data Center Networks

## 核心问题与洞察

OCS 是无缓冲的物理层器件，只负责在电端点之间建立独占光路，并周期性重配形成不同拓扑（§2.1，图 1）。因此「光路什么时候存在」这件事必须由电端点侧的缓冲与调度去对齐。现实后果是：每个光 DCN 架构都长成一个闭环生态——专用光硬件 + 为其定制的网络系统，系统方案被硬件绑死（§1）。研究者要么进不去（没有实验环境），要么只能用主机侧的玩具模拟器（至多 8 个 ToR、10 Gbps，Etalon / ExReC，§8）。

**核心洞察一：光 DCN 的「窄腰」应该放在路由上，而路由必须显式携带时间。** 传统 flow table 无法表达「这包不能在当前时隙发、要等两个时隙后的直连光路」（§2.2 的 Req.1/Req.2）。作者把 arrival time slice 设成 match 字段、departure time slice 设成 action 字段，得到 **time-flow table**（§3，图 3）。它有两种退化/扩展形态：两个时间字段都置通配时就是普通 flow table（因此兼容 TA 架构与传统静态 DCN）；把整条路径写成 `<egress port, departure ts>` 序列时就是源路由（图 3d）；再加一个可选的 path hashing 字段即支持逐包/逐流多路径。

**核心洞察二：TA（traffic-aware）与 TO（traffic-oblivious）被人为割裂，是设计空间被压缩的主因。** TA 靠流量矩阵重配拓扑，控制环毫秒到秒；TO 用固定光学日程快速轮转，时隙短到微秒甚至亚微秒。两者工作流完全不同，于是混合设计（如半 oblivious、分层 TA+TO）几乎无法实现。OpenOptics 用统一的 time-flow table + 一套 API 把两者合到一个编程模型里（§4.1、§4.3 图 5）。

**核心洞察三：只加字段不够，必须改造队列管理。** time-flow table 要求「按时间查表 + 按时间缓冲 + 按时间放行」，这超出传统优先级队列的能力，也正是多数 TO 提案停在仿真阶段的原因（§1、§5.1）。

## 核心设计

- **Calendar queue 化的队列管理（§5.1，图 6）**：每个出端口建一组 calendar queue，每个时隙对应一个队列，rank = departure ts − arrival ts。靠可编程交换机的 queue pausing 能力，用片上 packet generator 每个时隙起点触发一次队列轮转，暂停当前活跃队列、恢复下一时隙的队列。设计不绑定原生 pause 能力，用优先级队列也能近似。
- **编程模型（§4，表 1）**：`connect()/topo()/deploy_topo()` 负责拓扑，`routing()/add()/deploy_routing()` 负责路由（支持 LOOKUP 的 per-hop 与 source routing、MULTIPATH 的逐包/逐流），`buffer_usage()/bw_usage()/collect()` 负责监控。TA 算法（Edmonds、BvN、Jupiter 渐变、ECMP、WCMP、k-shortest）与 TO 算法（round-robin 日程、VLB、Opera、UCMP、HOHO）都物化为同一个抽象函数的不同实现。用户用 Python 脚本十几行就能写出 RotorNet、Jupiter、半 oblivious、乃至分层 TA+TO（图 5）。
- **基础设施服务（§5.2）**：① 拥塞检测——在 ingress pipeline 用寄存器数组估算 calendar queue 占用，因为商用交换机在入队前看不到出队占用；每 50 ns 用 packet generator 触发一次「按线速扣减」更新（附录 A）。② traffic push-back——队列满时向上游 ToR/主机广播带时隙的退让消息。③ flow pausing——用 libvma 拦截 socket 发送，把大象流挂起直等到直连光路（同时兼作 TA 的流量采集手段）。④ buffer offloading——把远期时隙的包寄存在主机上，临近时再取回。
- **三种可用的后端（§5.3）**：真实 OCS；用 P4 设备模拟的 emulated optical fabric（把多种 OCS 结构抽象成单个逻辑 OCS，开 cut-through，电路通断用按时间索引的 lookup table 表示，断链即丢包，重配期建模成一个特殊时隙）；以及 BMv2 上的 Mininet 教学版本（为它手工补了 queue pausing）。
- **实现**：Intel Tofino2 + Mellanox ConnectX-5 上的 libvma；host-centric 的 Corundum FPGA 版本仍在开发中（§5）。

## 关键证据

**Testbed（§6）**：Polatis 6000 MEMS OCS、4 台 EdgeCore DCS810 Tofino2、4 台双口 100 G 服务器；2 台交换机切成 8 个逻辑 ToR，第 3 台模拟光学 fabric，第 4 台作电交换网络。负载为 Memcached（mice，4.2 KB SET）与 Gloo ring allreduce（elephant，0.8–20 MB）。

- **通用性（§6 Case I，图 8）**：实现了 c-Through、Jupiter、Mordia（TA）与 RotorNet、Opera（TO）再加 Clos 基线，FCT 趋势与各自原文一致。Mice 流上 c-Through 近似 Clos，Mordia 在光路即时可用时很低但有长尾；RotorNet（VLB）长尾最差，Opera 用「更长但始终可达」的路径反而低，UCMP 再降一档。Elephant 流上 TA 系与 Clos 相当，RotorNet/Opera 因光路只有一半时间可用而 FCT 翻倍。
- **传输层反常（§6 Case II，图 9）**：Clos 上 iperf3 只有 40 Gbps（CPU 瓶颈）。直连光路路由拿到约一半（光路 50% 可用），符合预期；但 VLB 与「光 100 G + 电 10 G」的混合 RotorNet 都远低于预期。作者定位到**重排序**：把 TCP dupack 阈值从 3 提到 5 后混合 RotorNet 回到约 25 Gbps。这一个案例是全文最有价值的方法论示范——同一套代码可以顺手做传输层诊断。
- **光硬件选型的量化（§6 Case III，图 10）**：给 RotorNet 换上四种 OCS（不同最小时隙），VLB 的 mice 长尾随时隙单调变化；而 UCMP 在 100 µs 时隙最优、200 µs 几乎无差，2 µs 反而变差（错过计划时隙被推迟）。结论是「更短时隙更好、但不必最短」，直接给出性价比拐点。
- **108-ToR 大规模 benchmark（§7）**：只在一台真实 ToR 上装满 108-ToR 的完整 time-flow table，光学 fabric 用第二台交换机全规模模拟，回放 RPC / Hadoop / KV-store 三条生产 trace 到 40% 核心链路利用率。时隙轮转抖动实测 1287–1324 ns（图 11），即 34 ns 空窗；队列占用估算误差 <725 B（图 12，50 ns 更新间隔，1.3% pipeline 开销）；同步误差 15 ns（引自 [[SyncWise-NSDI26]]）。三者合成 guardband 122 ns，取 200 ns，按 duty cycle 90% 推出最小 2 µs 时隙。Tofino2 上所有资源占用 <13.8%（表 2）。VLB 的 99.9 分位缓冲占用最高 12.78 MB（上限 64 MB），offloading 后降到 1.26–1.56 MB（表 3）。
- **拥塞检测 + push-back 的代价（附录 B 表 4）**：HOHO 在 70% 利用率、300 µs 时隙下，单开检测只把丢包从 1.1%/1.0%/2.1% 降到 1.1%/1.0%/2.0%；两者都开才降到 0%，但吞吐从 67/69/64 Gbps 掉到 50/54/49 Gbps。收益边界清晰：零丢包是用吞吐换的。

## 隐含假设与批判性分析

1. **「2 µs 最小时隙」是推导值，不是端到端实测的系统能力。** §7 明确说该分析「假设 OCS 硬件不是限制因素」，从 guardband 与 90% duty cycle 反推；论文并未展示一个真实 OCS 以 2 µs 时隙长期稳定运行的结果。真实 OCS 的重配延迟（测试台上的 MEMS 是毫秒级）根本跟不上，§6 里 Mordia/RotorNet/Opera 全部跑在**模拟**光学 fabric 上。所以「创纪录的 2 µs」应当读作「系统侧 guardband 允许 2 µs」，而不是「已实现 2 µs 光 DCN」。
2. **验证口径是「趋势一致」而非「数值复现」。** §1 与 §6 都承认对比对象「要么闭源、要么只被部分实现」，作者只能推断趋势并在可比设置下复现有限结果。因此图 8 的说服力限于「实现方向没搞反」，不能作为架构间的量化排序。
3. **模拟 fabric 把光层损伤抹平了。** §3 开头就设定「底层光器件满足必要的物理层要求」，模拟 fabric 用通断 lookup 表表示电路，断链=丢包。于是误码率、插损、串扰、以及重配期间的瞬态行为全部缺失。真正决定光 DCN 可用性的恰恰是这些物理层指标，OpenOptics 不能替代光层评估。
4. **规模证据是「单 ToR 真机 + 其余全模拟」。** 108-ToR 结论来自一台真实交换机装满全表 + 一条被模拟的 fabric，主机侧只有 6 个逻辑 host。控制器的可扩展性、多 ToR 之间队列轮转的相位一致性、以及跨交换机的时间同步在大规模下如何退化，都没有直接测量。
5. **基础设施服务并非全部实测。** buffer offloading 的收益只在附录给了 RTT 稳定性（95% 的 RTT 偏差在 ±0.25 µs，图 14）与缓冲占用量，没有端到端 FCT 影响；traffic push-back 的代价（吞吐下降 25%）在正文里被淡化，只在附录表 4 露出。
6. **Queue occupancy 估算依赖「线速出队」假设。** 附录 A 用「带宽 × 更新间隔」扣减占用，一旦真实出队速率低于线速（上游拥塞、pause 期间），估算会系统性偏高，而论文只在 50 ns 这个尺度上报告了 <725 B 的误差，没有给出负载极低或极高时的偏差。
7. **未测试的维度**：多租户/多应用共存、控制面在拓扑频繁变化下的稳定性、以及 TA 与 TO 混合设计的真实收益（§4.3 的半 oblivious 与分层示例只是代码示例，没有评测）。

## 关联脉络

- **抽象层谱系**：time-flow table 之于光 DCN，位置等同于 OpenFlow 之于 SDN、以及 [[Matryoshka-NSDI26]] 试图补上的「逻辑设计 → 可下发配置」那一环——后者面向电 DCN 的设计物化，OpenOptics 面向光 DCN 的软硬件接口，两者缺的其实是同一件事：一个不绑定具体硬件的中间表示。时间同步这一前置依赖由 [[SyncWise-NSDI26]] 提供，本文的队列轮转精度直接建立在它的纳秒级同步之上。
- **可编程数据面的能力边界**：calendar queue、寄存器占用估算、packet generator 触发轮转，全部是 [[Programmable-Data-Plane]] 与 [[Intel-Tofino]] 能力的组合拳；`libvma` 拦截 socket 做 flow pausing 是用户态协议栈可透明替换的又一例证。
- **与光网络其他工作的互补**：[[Hedge-NSDI26]] 把光层波长故障建模为概率容量做韧性设计，[[OpticalWAN-Tuning-NSDI26]] 在 ISP 光骨干上做放大器增益调优——它们解决的是光层的可靠性与信号质量，OpenOptics 解决的是光层之上的系统可编程性，三者恰好覆盖「物理层—系统层—运营层」。
- **传输层启示**：图 9 的重排序结论与 [[Congestion-Control]] 里「多路径/动态路径下的乱序治理」直接相连；reTCP、TDTCP、Flare 这类专为光 DCN 设计的传输协议，此前只能在 Etalon 上验混合架构，现在有了能跑 TO 架构的载体。
- **可复用的判据**：本文最值得迁移的方法论是「**先定义接口的时间语义，再让队列管理去实现它**」。同一思路可用于评估任何「资源按时间片可用」的系统——时分复用的 CXL 内存池、时间敏感网络里的门控列表、乃至 GPU 上按 SM 时间片调度的抢占式推理。
