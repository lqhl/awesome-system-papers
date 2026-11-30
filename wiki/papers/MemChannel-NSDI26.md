---
type: paper
title: "MemChannel：面向交换式 CXL 内存池的 CSFQ 式传输层"
full_title: "Building A CSFQ-Inspired Transport for Switched CXL Memory Pooling"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-guo-zerui.pdf]]"
source_md: "[[nsdi2026-guo-zerui.md]]"
tags: [cxl, memory-pooling, transport-protocol, fair-queueing, congestion-control]
updated: 2026-11-30
---

# MemChannel：面向交换式 CXL 内存池的 CSFQ 式传输层

> **原题**：Building A CSFQ-Inspired Transport for Switched CXL Memory Pooling

## 核心问题与洞察

直连的 CXL Type-3 内存扩展器已被充分研究，但**交换式（switched）内存池**是另一回事：从主机核到远端 DIMM 的数据通路由多条并发内存流共享，而**没有任何端到端的性能控制**。MemChannel 用 XConn Titan 平台（Apollo B2 交换机 + Intel EMR 主机）系统刻画了这条路径，定位出三个互相独立的争抢点（§2.3，图 2）：

1. **主机内争抢**（§2.3.1，图 3）：本地与 CXL 请求共用 uncore（LLC/CHA、FlexBus、M2PCIe），FlexBus 拥塞时 CXL 访问延迟最多涨 **13.4×**（50.1 ns → 669.4 ns），混合流量下 LLC 缺失率与 snoop 暴涨带来最多 **2.9×**；更隐蔽的是 CXL host adapter 内部按**虚拟通道（VL）尽力而为**地调度 FLIT，与核的发射方式无关，导致跨 lane 分布倾斜——总流量才到 **30%** 受害流就开始掉速，接近饱和时受害流带宽被削 **82.6%**（230.2 → 1624.2 ns）。
2. **fabric 内拥塞**（§2.3.2，图 4）：CXL 交换机用**逐跳信用**流控，信用量与上游数据块大小成正比，于是一旦小块流与大块流交织就在上游端口产生队头阻塞。64B 读与 4KB 请求交织时被拖慢 **6.9×/3.8×**；带宽分配几乎只由数据块大小决定——两条 4KB 流各得 10.6/11.0 GB/s，而 4KB 与 64B 竞争时 4KB 拿走 **97.8%** 的链路带宽，即便两者未完成字节数相同。
3. **主机—rDIMM 交互无人管理**（§2.3.3，表 1，图 5）：硬件预取在规则访问模式下会把远超预期的请求隐式注入 adapter，fabric 完全看不见。交换机的下游端口明明不拥塞，目标 adapter 却收到两倍流量、队列堆积。用插入 NOP 扰动预取的对照实验证明，预取退场后远端读写的表现才回到接近本地内存。

由此，论文的立论是：**缺的是一层能按应用需求分配端到端 fabric 带宽的传输层**。难点有三个（§2.4）：(a) 传输是**隐式**的——load/store 是否发射取决于数据局部性、store buffer、预取等微架构状态，响应回来直接唤醒停顿的处理器，没有任何「发送完成」的信号；(b) 交换机与 adapter 数据面**不可编程且不透明**，既没有以太网式的 traffic manager，也没有 PISA 那样的开放模型；(c) 需要把**逐跳链路信用**这种底层信息还原到「每个主机核/线程」的粒度，而无损 fabric 的背压与信用饥饿让 RTT 无法直接测量。

**核心洞察**来自 CSFQ：它用「边缘测速打标 + 核心只维护少量聚合变量」在不保每流状态的前提下逼近 max-min 公平。MemChannel 认为这正好对上 CXL 的三条约束——可扩展（核心只存到达率/接受率/公平份额率）、边缘驱动（几乎不需要网内支持）、数据面轻（只需计数、打标、丢弃）。但 CSFQ 不能照搬：CXL 是**无损**网络（丢包不能当拥塞信号）、交换机**没有丢包原语**、且缺少精确的流速率与链路容量估计。于是三处映射改造构成了全文骨架：**网内丢包 → 端主机准入控制**、**到达率 → 时间片**、**丢包/时延 → device-load 与 QoS telemetry 信号**。

## 核心设计

### 1. mchannel 抽象与接口（§3.2–3.3）
`mchannel` 是主机 OS 视角的系统对象，绑定（主机核 $C_i$，远端 rDIMM$_j$）与应用进程，携带 fabric manager 给出的**端到端数据路径**（host adapter → switches → endpoint adapter）与性能属性（带宽包络、干扰度；不填则为 best-effort）。四个 API：`mchannel_init/open/close/sched`，由 `LD_PRELOAD` + `ptrace` 注入的 DLL 在构造期与 `pthread_create` 拦截点自动调用，因此**应用无需修改**；命令行接口风格类似 `numactl`。

观测用 off-core response（OCR）架构计数器经 `rdpmc` 直接读，把三类 CXL 请求都计入远端带宽：**demand read、read-for-ownership、硬件预取**。控制手段是**时间片**：每个调度窗口 $T_W$ 里让线程跑 $T_R$、睡 $T_W - T_R$，用 POSIX timer 的到期信号（`mchannel_sched` 作为 handler）实现。原型取 $T_W = 100\,\mu s$。

### 2. 把流体模型搬到 CXL fabric（§4.2）
系统建模为有向无环图 $G(V,E)$，点集划分为通道、host adapter、交换机、endpoint adapter 四类，构成完全多部图。与 CSFQ 的两点关键差异：**内存访问速率沿路径不变**（故算的是 demand 而非 flow arrival rate）；**用节点实际链路传输能力而非手册标称带宽**（一个 CXL 端口能处理的 FLIT 数取决于排队与内部状态）。拥塞时公平份额率 $\alpha_\nu$ 是方程 $C_\nu = \sum \min(\alpha_\nu, D_{u\nu})$ 的唯一解（式 2）；无拥塞时 $\alpha_\nu$ 取最大需求。

### 3. 传输算法（§4.3，算法 1）
- **测速与需求**：窗口内 $r_c' = nS/T_W$，$D_c' = nS/T_R$——后者成立的前提是「$T_R$ 期间应用全速运行、未被限速」，这由算法保证不超订来兜住。按 CSFQ 的指数平滑更新（式 3，常数 $K$）。因为 fabric 无损，聚合速率可直接相加，不需要 CSFQ 的到达率估计。
- **公平份额率**：不用式 2（那需要递归求各边需求、误差会累积、且要跨主机同步），改用主机本地可测的聚合速率 $F_\nu$ 迭代：$\alpha_{new} = \min(\alpha_{old}\cdot C_\nu/F_\nu,\ \max D_c)$（式 4）。若该值超过本地最大需求，说明本机内无拥塞，$\alpha$ 直接置为最大需求。**跨主机簿记**只共享一个量——每台主机把本地各硬件组件的速率之和写入一小块**专用共享 CXL 内存地址**，求和即得 $F_\nu$。路径上的 $\alpha_c$ 取各跳最小值。
- **时间片换算**：公平可访问字节数为 $\min(\alpha_c, D_c)T_W$，反解出 $T_R = \min(\alpha_c, D_c)T_W / D_c$（式 5）。带权重版本见式 7（$w_c\alpha_c$）。
- **新拥塞信号**（§4.3）：CXL 3.2 强制内存扩展器在 S2M 响应里带 **2 bit device-internal load**（light / optimal / moderate overload / severe overload），并推荐 QoS telemetry 周期性上报**出端口背压**与 DRAM refresh 期间的临时降速。MemChannel 用 device-load 字段反映 DIMM 内部排队，**关掉**出端口背压信号；背压信息改作**交换机**的拥塞信号（交换机本身不暴露显式拥塞通知）。adapter 的拥塞在主机本地直接查询。
- **容量估计**（式 6，算法 1 L21–26）：维护载荷因子 $l$（EWMA），做延迟型拥塞控制式的乘性减/加性增——拥塞规避区按 $l$ 缩放做乘性降，$l < \delta$ 时按 $\lambda(\delta - l)K$ 加性升，上限为探测到的最大容量。

### 4. 扩展与界（§4.4–4.5）
按树形从根到叶递归套用式 4 即得**多层 HCSFQ**（应用多 mchannel = 两层，租户多应用 = 三层）。定理给出单通道在窗口 $K$ 内最多发出 $w_c\alpha_cK(1 + 2T_W/K)$ 字节，证明用的是「$K$ 内至多 $h+2$ 个调度窗口、每窗上界 $w_c\alpha_cT_W$」的简单计数。

## 关键证据

平台（§2.3，§5.1）：Intel Emerald Rapids 主机（双 Xeon Gold 6530，32 核 @2.1 GHz，160 MB LLC，1536 GB DDR5），XConn Apollo B2 交换机 + Titan 机箱，单 host adapter 两个 ×8 CXL 口；MLC 测得池化访问 **220.5 ns / 47.2 GB/s**。负载：MICA（8B key/100B value）、Silo（1 KB value）+ YCSB、GAP 图核（BFS/SSSP/PR/CC/BC）、SPEC CPU 2017（Bwaves/Roms）、PARSEC。

- **单 adapter（§5.2，图 7）**：32 线程下几乎无吞吐损失，可给到 **19.6 GB/s**；Silo 平均 CXL 访问延迟降 **28.6%/38.0%/38.4%/38.3%/28.8%**，尾延迟降 **8.7%/28.0%/27.7%/29.3%/5.8%**（五个 YCSB 负载），MICA 类似。双 adapter、64 线程下五应用平均 **225.3 MOPS / 41.0 GB/s**，平均与尾延迟分别降 **23.9% / 19.6%**（图 8）。
- **主机内隔离（§5.3，图 9）**：Bwaves/Roms 在竞争流量升到 100% 时无 MemChannel 分别劣化 **7.0× / 8.8×**，有 MemChannel 只劣化 **2.5×**；重竞争（≥80%）下两应用平均带宽利用率 **96.1%**，平均延迟降 **51.6% / 35.1%**、尾延迟降 **25.8% / 26.3%**。
- **跨主机隔离（§5.4，图 10）**：BC/PR 劣化从 **7.2× / 4.2×** 降到 **3.1× / 2.1×**，重竞争下带宽利用率 **97.2%**。这组数字是摘要「2–3.5× 提升」的实际来源。
- **公平性（§5.5，图 11）**：与不加 MemChannel 相比，重竞争（15 线程）下双应用带宽差从 **8.9 → 1.3 GB/s**（Bwaves+Silo）、**11.5 → 1.8**（Bwaves+MICA）、**3.1 → 0.1**（MICA+Silo）。
- **与 TPP 对比（§5.5，图 12）**：本地:远端容量比 8:1、MICA 跑五种 YCSB。无背景流量时 **TPP 反而快 1.2×、延迟低 16%**（远端带宽充足，page promotion/demotion 更划算）；中等竞争时持平；重竞争下 MemChannel 吞吐 **1.5×**、延迟低 **43%**。收益边界非常清楚：**只在 fabric 真正成为争抢点时才有价值**。
- **开销（§5.6）**：$T_W = 100\,\mu s$ 下定时器中断带来 **1.7%** 开销；每核每窗口只读一个计数器。

## 隐含假设与批判性分析

1. **控制手段是「让应用睡觉」，不是「让请求排队」**：整个算法唯一的执行器是把线程挂起 $T_W - T_R$（式 5、§3.3）。这意味着 MemChannel 只能**削减**带宽、无法提升；所有「隔离」收益都建立在「受害方本来会被打到 7×，现在只被打到 2.5×」之上，绝对性能仍是下降的（§5.3）。同时降速会改变应用自身的访存局部性与预取行为，而 $D_c = nS/T_R$ 这个「未限速需求」的估计恰恰假设 $T_R$ 内应用行为不受扰动——一旦应用对 sleep 有反馈（例如自适应调整并发度），需求估计会与真实需求脱钩。
2. **依赖的拥塞信号与实测评测平台存在代际落差**：§4.3 说 device-load 的 2 bit 与 QoS telemetry 来自 **CXL 3.2** 规范，而 §2.1 描述的 Apollo B2 / Titan 平台是 **CXL 2.0**（128 条 CXL 2.0 lane）。论文没有交代这些 3.2 信号在 2.0 硬件上如何取得或如何模拟，这是复现该工作最大的不确定点，也让「不改硬件即可部署」的隐含前提变得可疑。
3. **式 4 是启发式，不是可证明的 max-min**：为了避开式 2 的递归需求，算法用实测聚合速率 $F_\nu$ 代替需求 $D_{u\nu}$，作者自己承认「递归依赖容易导致误差累积」（§4.3）。式 4 实际上是一个带「不超过本地最大需求」上限的比例迭代，并没有收敛性证明。§4.5 的定理只界定了**给定固定 $\alpha_c$ 时单通道最多多发多少**，完全不涉及多主机、多跳下 $\alpha$ 是否收敛到公平点。
4. **「网内不做数据面操作」与实测中的网络假设**：论文把丢包翻译成端主机准入、把速率计算推到边缘，但它仍然需要：(a) 每台主机写共享 CXL 内存来汇总 $F_\nu$，(b) 交换机侧提供 QoS telemetry 背压。前者把一部分「控制面」放进了被测的远端内存（自己也在争抢这条路径），后者的时延与粒度论文未量化。跨主机同步的可见性/一致性开销也没有数据。
5. **主机—rDIMM 交互只是被「计账」，没有被「治理」**：问题 #3 说预取带来 fabric 看不见的额外流量；解决办法是在 OCR 计数器里把硬件预取也算进带宽（§3.3）。这让**公平性**的度量包含了预取，但预取量本身没有被控制——预取激进的应用仍然可以靠计数器上的合法额度挤占别人，而 host adapter 的 VL 倾斜（问题 #1 的另一半）也没有被任何机制直接修复，只是通过减少总注入量间接缓解。
6. **规模与负载面偏窄**：全部实验在单机架、少量主机、单层/两层交换上完成，作者在 §5.7 明说「rack scale rather than cluster scale」，并指出 PBR 与 bundled port 都还没考虑。负载是 MICA/Silo/GAP/SPEC —— 都是带宽/吞吐型，没有严格的延迟 SLO 场景（例如 p99 必须 < 1 μs 的在线服务），而这类负载恰恰最不能容忍「让线程睡一会儿」。
7. **与 TPP 的对比其实是一次反向证据**：无竞争时 TPP 快 1.2×、延迟低 16%（§5.5）。这说明在没有争抢时引入传输层是有代价的；论文把它归因于 TPP 的 page demotion/promotion 在带宽充足时更有效，但没有量化 MemChannel 自身在空载时的损失来源（1.7% 定时器开销不足以解释）。

## 关联脉络

- **协议谱系**：CSFQ（Stoica 等）与 HCSFQ 是算法骨架，本文相当于把它们从「有丢包、可编程核心」的互联网搬到「无损、不可编程、隐式发射」的 load-store fabric；延迟型容量探测借鉴 DCTCP / TIMELY 的思路，把 ECN 概率换成 device-load 比例。
- **CXL 内存系统**：Pond（云上内存池化架构）、Melody / PathFinder（CXL.mem 性能刻画工具，本文的 M2PCIe 与 OCR 观测依赖 PathFinder）、DirectCXL（直连扩展器）、TPP（分层内存的 page placement，本文的直接对照基线）。与 [[Octopus-NSDI26]] 的「稀疏拓扑改造 CXL 内存 pod」互补：Octopus 改的是**拓扑形态**，MemChannel 改的是**拓扑之上的共享治理**。
- **同批的相关工作**：[[PD3-NSDI26]] 用 DPU 在请求到达前把远端数据预取过来，从源头消掉计算侧 cache miss——它和本文的问题 #3 是同一现象的两面（预取既能伤害别人也能帮助自己）；[[OneSidedMW-NSDI26]] 在远端用 RNIC 卸载做内存管理，属于「把控制逻辑放到对端」的另一条路；[[Symphony-NSDI26]] 在 LLM 服务里把 KV cache 存储从 GPU 解耦出去，其远端带宽分配问题与本文同构，可视为上层应用。
- **跨层的判据**：本文与 [[Sandook-NSDI26]] 共享同一条设计原则——**波动的时间尺度决定控制环放在哪一层**。Sandook 把慢变（异构/磨损）交给集中控制器、毫秒级 GC 交给客户端；MemChannel 把 100 μs 级的时间片控制放在主机边缘，把慢变的容量探测放在逐跳节点。两者都把「集中决策、边缘执行」当作可组合性的前提。
- **技术族归属**：[[Congestion-Control]]（从 TCP 到 DCTCP/TIMELY 再到 fabric 内的信用机制）、[[CXL]] 与 [[Disaggregated-Memory]]（远端内存的容量与带宽解耦）、[[Memory-Tiering]]（分层内存里「哪一层放什么」与本文的「哪条流拿多少」是同一资源的不同切面）。
