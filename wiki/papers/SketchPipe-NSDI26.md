---
type: paper
title: "SketchPipe：多流水线交换机上的无分割 sketch 放置与异步键搬运"
full_title: "SketchPipe: Toward Accurate Sketch-based Network Measurement on Multi-Pipeline Switches with Splitless Sketch Placement"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-chen-xiang.pdf]]"
source_md: "[[nsdi2026-chen-xiang.md]]"
tags: [sketch-placement, multi-pipeline-switch, programmable-data-plane, network-measurement, tofino]
updated: 2026-11-30
---

# SketchPipe：多流水线交换机上的无分割 sketch 放置与异步键搬运

> **原题**：SketchPipe: Toward Accurate Sketch-based Network Measurement on Multi-Pipeline Switches with Splitless Sketch Placement

## 核心问题与洞察

现代可编程交换机靠堆**复合流水线（compound pipeline）数量**提升吞吐，而不同复合流水线之间的内存与计算资源是**物理隔离、不可共享**的（§2.1）。已有 sketch 部署方案因此采用**数组切分放置（array-split placement, ASP）**：把每个 sketch 数组切成若干等价切片，一片放一条流水线，包到达哪条流水线就由哪一片测量，最后把各切片计数聚合。

论文指出这个「工程上唯一可行」的做法带来两个精度损失来源（§1、§2.2）：

1. **冗余测量**：同一 flow 的包被 ECMP、per-packet 负载均衡分散到多条流水线后，每条切片用自己的哈希函数独立记账，一个 flow 实际占用 $K \times N_{slice}$ 个 counter 而不是理论上的 $K$ 个，有效容量下降、碰撞上升。
2. **测量倾斜**：流量本身倾斜，加上 flow→流水线映射不确定，少数「热流水线」承担绝大部分重键流量；各切片计数口径差异巨大，聚合后直接分析精度崩掉（文中引用既有工作出现 $10^3$ 量级误报，§2.2）。

用 CAIDA 2019 trace（约 26M 包）、CM（3 个哈希）与 ES 两个 sketch，把流水线数从 8 拉到 128、每流水线分 $1/N$ 资源，与理想单流水线放置（1Pipe）对比（图 2）：ASP 的 precision 与 F1 随流水线数增加持续下滑，这就是全文的动机实验。

**核心洞察**（§1、§3）：既然资源隔离是硬件事实，那就不该让「一个数组跨流水线」，而应让**每个数组独占一条流水线（splitless）**——那样每条数组都能看到全部键，等价于理想单流水线放置（目标 G1）。但 splitless 有一个直接的反作用：正常包必须依次经过每条放了数组的流水线，包处理延迟翻数倍。于是第二个洞察是**把测量与包处理解耦**：正常包照常路由，只在 ingress 末尾把 flow key 缓存下来；由交换机自生成的 **state packet** 事后去缓存里取键、捎带在报文头里遍历剩余数组完成测量（图 1(b)、图 4）。这样 key 覆盖完整（G1），而正常包只走入口与出口流水线（G2）。

第三个洞察支撑可行性：**流量倾斜使得「按流缓存」足够小**。CAIDA Equinix-Chicago 一小时 trace 里不同键 8.9M，而包数 1835.1M，差三个数量级；且 sketch 对同一键的所有包做的操作相同，所以缓存里按流累计计数、再以「加 count」代替逐包更新，结果等价（§4.2.1）。

## 核心设计

四块拼在一起（图 3）：

### 1. 编译期：把 splitless 放置写成优化问题（§4.1）
输入是用户的 P4 程序（经 p4c 转成 IR，抽象为 $S=\{\mathbb{A},\mathbb{H},\mathbb{U}\}$ 数组/哈希/更新三类集合）、交换机模型（$N$ 条复合流水线，各含 ingress/egress 各 $K$ 级 match-action stage）与路由规则。输出两组布尔变量 $x(a,p)$（数组放哪条流水线的 ingress/egress）与 $y(a,i,p)$（放第几级）。目标是分层优化的两个量：占用流水线数 $\alpha$（公式 1）与占用 stage 数（公式 2）；关键约束是**公式 3**：每个数组在所有流水线的 ingress/egress 中恰好取一处，这就是 splitless 的形式化。另外保留数组间访问顺序 $D(a,b)$（如 ES 的 heavy 部分必须先于 light 部分）与资源/依赖约束。用 Gurobi 求最优解。

### 2. 运行期：轻量缓存（§4.2.1，算法 1）
用两个 64-bit register 数组实现：一个条目高 32 位存 flow key、低 32 位存该键待测的包数；另一个条目存「哪些数组还没测过这个键」的 bitmap。默认 $2^{16}$ 条，只占 $\mathrm{O}(10^6)$ 量级资源。碰撞时采用**evict-on-collision**（近似 LRU）：直接把旧键换掉——FIFO/LFU 在 ASIC 上无法维护访问序。实测碰撞率（表 2）在 $2^{16}$ 时 CAIDA 3.44%、MAWI 1.63%、IMC 数据中心 trace 约 0；缓存 miss 率（表 3）SketchPipe 11.4%/29.27%/1%，对比 FIFO 99.6%、RR 99.1%、LFU 50.07%、采样 99.4%。

### 3. 运行期：state packet 管理与开销隔离（§4.2.2）
用交换机 ASIC 的两项能力：**C1 合成包生成器**、**C2 内部再循环（recirculation）端口**。state packet 总数等于缓存条目数 $k$，**只创建一次、反复复用**：它按 index 定位缓存条目，取走 key 与 count 塞进自己的报文头，按条目里的 bitmap 翻转「待访问数组」位，然后按 $D$ 规定的顺序逐条流水线访问数组、每访问一处就清一位，全清零后再 recirculate 回原流水线去排空下一条条目。开销控制两招：所有 state packet 只走内部 recirculation 带宽（每流水线约 100 Gbps，与正常包处理带宽隔离）；TM buffer 里按 $\lambda = k \cdot l$ 静态切出一块专供 recirculation（默认 1 MB，占 64 MB TM buffer 的 1.5%）。

### 4. 实现（§5.1）
Tofino（64×100 Gbps，2 条流水线）与 Tofino2（32×400 Gbps，4 条流水线）双平台，P4_16 + SDE 9.12.0；放置求解在 C++ + Gurobi；缓存用两个 register array 加 stateful ALU/metadata 实现；不同流水线编译成不同 binary 各自加载。

## 关键证据

平台（§5.1）：Tofino2 交换机 4 条复合流水线（每线 8 个 400 Gbps ingress + 8 个 400 Gbps egress + 1 个 400 Gbps 内部端口，64 MB TM buffer），8 台服务器用 Pkt-Gen 每流水线注入 200 Gbps（合计 800 Gbps）；控制面在独立服务器上用 DPDK 收事件。基线三类：**ASP**（FR/UM/SL/ES/CocoSketch/NZE/FlightPlan/P4All/Sketchlib/Sketchovsky 全体按切片放置）、**PipeCache**（原文开源实现）、**1Pipe**（理想单流水线，仿真所得上界）。测八个 sketch、五个应用（HH/SS/DF/GI/EE），10 秒一个测量 epoch。

- **主结果（§5.2，Exp#1–4，图 5）**：HH/SS/DF/GI 四个应用上 SketchPipe 逼近 1Pipe，相对 ASP/PipeCache **最高 81% 精度提升**；PipeCache 因只把 sketch 放在 egress（ingress 全用于转发 key），可用 stage 只有一半，结果次优。
- **熵估计（Exp#5，图 6）**：相对误差比基线**降低 60%**；32 条流水线的仿真下误差差距拉到约两个数量级（摘要的「two orders of magnitude」即来自这类误差口径）。
- **倾斜鲁棒性（Exp#8，图 9）**：按 $(X,Y)$ 制造极端倾斜（$X$ 条流水线收 $Y$ 倍流量），CM 与 HP 精度几乎不退化。
- **多应用共存（Exp#7，图 8）**：HP 占 2 条流水线、UM 占另 2 条同时部署，精度比基线高 30%。作者同时诚实解释了一个反常点：UM 的 recall 反而低于 ASP，因为 ASP 碰撞严重、计数被放大、false negative 少——这是精度被系统性夸大的伪影。
- **流水线规模（Exp#9，图 10）**：仿真把复合流水线从 8 增到 128（总资源不变），ASP 明显退化，SketchPipe 保持近理想；PipeCache 仍次优。
- **资源效率（Exp#10，图 11）**：达到同等精度**至少省 20% 交换机资源**。
- **对正常转发的影响（Exp#11，图 12）**：snake test 50% 负载下吞吐无可见下降，**每包延迟仅增 175 ns**；流水线资源占用 <10%（表 4：SRAM 1.88%、MapRAM 3.12%、mALU 3.75%，与 PipeCache 同占 15% stage）。缓存 $2^{16}$ 时 TM buffer 消耗 0.92%、recirculation 带宽 0.21%（表 5）；碰撞率从 2% 人为抬到 10%，HH 的 F1 仅从 0.99 掉到 0.94（表 7）。

**收益边界**：state packet 数量随缓存条目数固定，但**每流水线各有一份**，所以各流水线的 buffer 开销随流水线数**线性增长**（表 6：4 线 0.92%、16 线 3.68%、64 线 14.8%，bandwidth 3.45%）——流水线越多，开销占比越高。

## 隐含假设与批判性分析

1. **「两个数量级」与实测口径不一致**：正文最直接的端到端数字是「精度提升最高 81%」（Exp#1–5）与「熵误差降 60%」（Exp#5），两个数量级只出现在误差指标与 32 线仿真上（§5 开头、§5.2）；摘要把后者抬成普适结论，读者容易高估。
2. **1Pipe 是仿真上界，不是可部署基线**：理想单流水线交换机不存在，所以「近理想」的参照系本身是构造出来的；而 ASP 与 PipeCache 都是在作者同一套 switch 基质上复刻的，差距衡量的是「放置策略」而非「SketchPipe vs 那些系统的真实部署」。
3. **没有做满负载测试**：Exp#11 只跑 50% 负载，作者在 §5.3 明写「plan to include the maximum load testing in our future work」。而 state packet 走 recirculation、与正常包共享同一份 SRAM/ALU（§2.1「流水线内资源共享」），满线速下 mALU 与寄存器端口的争抢恰恰是最该测的地方。
4. **开销随流水线数线性增长，与「低开销」目标冲突**：附录 2 用「资源随流水线数等比放大，所以相对开销仍小」来回应，但表 6 给的是**绝对占比**随 $N$ 线性上升（64 线已吃掉 14.8% buffer）。若下一代交换机到 128 条复合流水线，仅 buffer 一项就逼近 30%，此时静态预留 $\lambda$ 的做法会反过来挤压正常流量。
5. **倾斜假设在攻击场景下反向成立**：缓存按流聚合的前提是「键远少于包」。论文自己在附录 2 承认，突发、flash crowd 与 DDoS 会让不同流数量激增，碰撞→evict→更多在途 state packet，可能来不及排空；给出的两个补救（把在途键顺延到下一 epoch，或把它们上报控制面）本质是**放弃当前 epoch 的精度**。而 DDoS 流检测正是本文评测的五个应用之一——最需要精度的时刻恰是假设最弱的时候。
6. **缓存 miss 被当成「多发包」，其实是「丢测量」**：算法 1 在碰撞时用新键覆盖旧键，旧键若还没被 state packet 取走就**永久丢失**；而 §5 Exp#16 的表述又写成「SketchPipe drops new keys (§4.2.1)」，与算法 1 的方向相反——文中对到底丢谁前后不一致。表 3 里 CAIDA 的 miss 率 11.4%、MAWI 29.27% 并不算低，这部分精度损失没有单独量化，只用「碰撞率 2%–10% 时 F1 ≥0.94」间接覆盖。
7. **按 count 聚合隐含「计数器可加」**：对 CM/CS/UM 这类纯加法 sketch 等价，但 HP/MARC/Space-Saving 这类带替换与衰减的算法，批量加 count 与逐包更新并不严格等价。论文把所有依赖包序的 sketch 划出 scope（§3），却仍把 HP、MARC 放进评测，二者之间没有交代。
8. **单交换机、离线求解**：放置由 Gurobi 在编译期解 MILP，求解时间与规模敏感性未报告；运行时只支持「增量放置到剩余资源」或在设备维护窗口整体重算（附录 1）。跨多交换机的协同明确留作 future work，而真实部署里 sketch 放置本身是全网问题。

## 关联脉络

- **技术族**：属于 [[Programmable-Data-Plane]] 里「把测量逻辑编译进 ASIC 流水线」的一支，直接对标 Sketchlib、Sketchovsky、P4All、FlightPlan、PipeCache 这些放置/编译器工作；本文的新意不在 sketch 算法，而在**放置层**——作者自己也这么定位（§3 Scope 第 3 条）。在此意义上它与 [[Network-Telemetry]] 是同一目标（用有限片上资源换全网可视性）的两条路：本文压 ASIC，[[PrvTel-NSDI26]] 压留存侧的隐私与成本。
- **机制借用**：state packet 完全建立在 P4 交换机的**合成包生成 + recirculation** 能力上，与 [[In-Network-Computing]] 中「用包本身承载控制信息」的做法同源；缓存用 evict-on-collision 近似 LRU，属于 [[Cache-Eviction]] 里「资源受限下用最笨的替换策略反而最优」的经典结论在 ASIC 上的复现。
- **同批工作的位置**：[[MuView-NSDI26]] 把 sketch 搬到贴近业务的 IPU 上以绕开主机侧开销，与本文「把 sketch 摊到多条流水线并解决放置」是同一「sketch 该跑在哪」问题的两种答案；[[SketchVision-NSDI26]] 用 sketch 编码包级时序、再用扩散模型推断 slow-and-low 威胁，属于本文 sketch 数据之上的下游分析，若其编码依赖包序则会落在本文 scope 之外；[[Iris-NSDI26]] 关注数百个流量分析应用并发时的冗余逻辑消除，与本文「多 sketch 共存时如何省资源」（Exp#7、Exp#10）互补。
- **一个可以带走的判据**：本文最有迁移价值的不是 splitless 本身，而是「**当硬件资源被物理切分、而算法需要全局视图时，用一条异步的低优先级旁路把状态搬运补齐**」。同一思路可用于多 chiplet/多 die GPU 上的全局计数器、多 DPU 上的遥测聚合；其代价上界也很清楚——旁路带宽与缓冲必须显式预留，且预留量随「切片数」线性膨胀（表 6）。
