---
type: entity
title: Intel-Tofino
kind: hardware
aliases: ["Tofino", "Intel Tofino"]
tags: [programmable-switch, hardware, p4, rmt, network-measurement, in-network-computing]
updated: 2026-11-30
---

# Intel-Tofino

**Intel Tofino**（原 Barefoot Tofino）是面向数据中心与广域网的可编程以太网交换机 ASIC 系列，基于 **PISA / RMT（Reconfigurable Match Tables）** 架构，通过 **P4（P4-16）** 与 P4Studio 工具链允许开发者自定义报文解析器、Match-Action Table（MAT）与有状态寄存器逻辑，在 Tbps 级线速下提供确定性纳秒级转发。系列涵盖第一代 **Tofino（Tofino1）**（12 级流水线、约 15 MB 片上 SRAM、如 3.2 Tbps / 32×100 Gbps 的 Edgecore Wedge 100BF-32X）与第二代 **Tofino2**（20 级流水线、不超过 20 MB 片上 SRAM、支持 32×400 Gbps 及更高队列与回流端口灵活性）。

在 **ATC 2026** 的系统研究中，Intel Tofino / Tofino2 是可编程数据平面测量、稀疏资源虚拟化与分布式网内计算闭环运维的核心硬件验证平台，其刚性的流水线深度、单级单次寄存器访存、无原生浮点/除法算子以及多业务并发资源墙，直接塑造了多篇论文的数据面算法重构与系统抽象。到了 **OSDI 2026**，这一角色几乎退场：136 篇论文里没有任何一篇把它当作被编程对象来度量资源墙，仅有两篇把它写进测试床清单。**NSDI 2026 又把这一判断部分推翻**（§2）：十余篇论文重写 Tofino 数据面，但它几乎不再单独出现——要么与 FPGA 直连成一块混合板卡（[[Fenix-NSDI26]]），要么只当云侧的网关/IGW（[[CStar-NSDI26]]、[[Skyline-NSDI26]]），要么在部署时被自家数据面语言替掉（[[Janus-NSDI26]]）。

NSDI 2026 还补齐了几项前面各页没记到的架构事实，它们直接决定后面的资源预算：Tofino2 有 **4 条复合流水线**（每条 8×400 Gbps ingress + 8×400 Gbps egress + 1×400 Gbps 内部端口）、Tofino 为 **2 条**（[[SketchPipe-NSDI26]] §5.1）；每流水线 **200 Mbit SRAM + 10.3 Mbit TCAM**（[[Fenix-NSDI26]] §6）；TM packet buffer **64 MB**、内部 recirculation 带宽约 **100 Gbps 每流水线**（[[SketchPipe-NSDI26]] §5.1、§4.2.2）；而流水线之间的内存与计算**物理隔离、不可共享**（§2.1）。

---

## 一、核心原型：型号选择与资源预算的实测表

| 论文 | Tofino 型号与测试规模 | 硬件角色定位 | 核心数据面适配与量化资源表现 |
| :--- | :--- | :--- | :--- |
| [[UniSketch-ATC26\|UniSketch]] | **Tofino1**（3.2 Tbps 单机，12 个 stage） | **单机通用流扩散度 Sketch 原型平台** | TCAM LPM 替前导零、范围查表与右移定点近似替浮点指数、寄存器拆分 + 低频 Resubmission；800 KB（$g=1, b=2$）占 **5.0% SRAM**（单级峰值 47.5%）、2.4% TCAM、6.6% Hash Bit、6.3% VLIW、12.0% Gateway，重提交率 **0.0244%–0.0323%**，吞吐 **2978.81 Mips**（损失低于 0.04%） |
| [[LifeSketch-ATC26\|LifeSketch]] | **Tofino1**（Edgecore Wedge 100BF-32X，32×100 Gbps，11 个 stage） | **生命周期感知活跃流计数硬件测试床** | 原子 `RegisterAction` + 类冒泡跨级指纹比较 + 单级 $(\Delta_{fp}, \Delta_{time})$ 联合键查表 + 选择性 Recirculation；理论线速上限 **9,672 Mpps**；16 KB 平均每级占 **2.500% SRAM**、**12.500% Meter ALUs**（单级峰值 **50.000%**）、5.388% Hash、4.166% TCAM、5.989% VLIW，回流 **0.01%–0.15%** |
| [[Medivh-ATC26\|Medivh]] | **Tofino2**（32×400 Gbps，20 个 stage，≤20 MB SRAM，两层 Leaf-Spine 测试床） | **多跳残余空间稀疏虚拟化原型与资源约束根源** | 行级 sketchlet + 稀疏共享哈希表 + 专用隔离 Recirculation 端口作 TTL 有界二级存储 + Stage Saving + Hash Reuse；CM 增量仅 **2.1% PHV、0.42% SRAM、0% TCAM、1.04% VLIW、2.08% ALU、0.01% Recirc.**；Stage Saving 省 **26%–32%** stage；1 Tbps 下零吞吐损失（+10 ns） |
| [[Resi-DINC-ATC26\|Resi-DINC]] | **Tofino2**（4 台物理交换机测试床）+ P4Studio `Tofino-model` 仿真 | **分布式网内计算监测、并行重编译与闭环恢复平台** | 解析 Tofino 编译日志构建 PHV/SRAM/TCAM/ALU/Map RAM 剩余视图，最小 MAT 注入 32-bit 寄存器作约 500 ms 吞吐锚点，uONOS + Stratum/P4Runtime 并行编译下发；决策仅 **26–44 ms**，但全量重编译与加载决定 **11–13 s** 闭环底线 |
| [[SketchPipe-NSDI26\|SketchPipe]] | **Tofino1 2 条 / Tofino2 4 条复合流水线**（每流水线 8×400G 进/出 + 1×400G 内部端口，64 MB TM buffer） | **把「多流水线」当成一等资源轴**的放置与搬运平台 | 缓存（两个 64-bit register 数组，默认 $2^{16}$ 条）+ 常驻 state packet 经内部 recirculation 逐条流水线访数组；TM buffer 静态切出 $\lambda=k\cdot l$（默认 1 MB）；缓存碰撞用 evict-on-collision 近似 LRU；流水线资源 <10%（SRAM 1.88%、MapRAM 3.12%、mALU 3.75%）；2⁶ 缓存下 TM buffer 0.92%、recirculation 带宽 0.21%；**流水线数越多绝对开销线性上升**（64 线 14.8%） |
| [[SpliDT-NSDI26\|SpliDT]] | **Tofino1**（12 stage、6.4 Mbit TCAM，Edgecore Wedge 100-32X）+ Stratum | **把回流当带内控制通道的时间复用平台** | 每窗口只用 $k=6$ 个特征寄存器，每特征一张 MAT（Tofino1 单 stage 支持 16 张、每张 750 项），窗口边界重发一个包带新 `SID` 回到前端；128 位预算内容纳 **30 个**不同 32 位特征；寄存器占用只由 $k$ 决定（与全树特征数无关）；回流最坏约 50 Mbps（0.05%）|
| [[Queue-Mem-NSDI26\|QUEUE-MEM]] | **Tofino2**（32×400 Gbps Edgecore AS9516-32D，只占一个 pipe） | **把可编程边界推到包缓冲与队列调度** | 用 AFC 的按队列 pause/resume 把 TM buffer 当成可编程 FIFO；头部寄存器数组 16K×15×4B；slice + round-robin 隐藏队列；SRAM **24.3%**、TCAM 0.6%、VLIW 8%、Exact Match Crossbar 8.7%；1.4 Tbps 下丢包 <0.0001%、缓冲峰值不到 9 MB（共 64 MB）|
| [[Fenix-NSDI26\|FENIX]] | **Tofino2** + Xilinx ZU19EG FPGA（自研 22 层 PCB 直连，四条面板 FPGA 口 10G/25G） | **ASIC 只提特征、模型跑在旁边的 FPGA** | Flow Tracker / Rate Limiter / Buffer Manager 拼出前 8 个包的特征与前包 metadata，镜像给 FPGA；结果回环写回 `class`；SRAM **12.9%**（均低于纯 ASIC 方案）、TCAM 4.4%、总线带宽 3.5%、占 **9 级** stage；FPGA CNN 占 38.4% LUT|

---

## 二、角色退化与回摆

检索口径：136 篇 OSDI 2026 论文页中 **0 篇**以 wikilink 引用 [[Intel-Tofino]]，但 **2 篇**在测试床与机制描述中以文字提及 Tofino（这也是本节前半的证据来源）：

| 论文 | 型号与规模 | Tofino 的角色 | 关键量化与定位 |
|---|---|---|---|
| [[PeeR-OSDI26]] | **Tofino 2** 交换机，连接两台服务器（各 28 核 Xeon Gold 5420+、256 GB、Mellanox ConnectX-7 400 Gbps），Ubuntu 24.04 + Linux 6.16 改版 | **纯测试床互连，不编程** | 全部创新在主机侧（Meta `scx_layered` 上扩展的 eBPF 调度器，约 **5,000 行 C**）；Tofino 仅提供 400 G 级互连与可复现的流量/中断环境（§8） |
| [[Soul-OSDI26]] | 32 端口 **6.4 Tbps Tofino** 可编程交换机，5 台服务器（1 内存刀片 2×18 核/384 GB，4 台各承载 2 个 512 MB DRAM、10 核的刀片 VM，共 8 刀片/80 核） | **轻量可编程目录**（本届唯一真正改动交换机数据面的论文） | 在 MIND 目录上增加 queue holder 与版本号，交换机仅在「已转发计数 == 已接收计数」时批准队列转移（§4.1）；每页 4 KB、MIND 目录项 76 位时，交换机 ASIC 开销 **< 8%**、计算刀片内核开销 **< 0.2%** |

### 1. 角色退化：从「被编程对象」到「可信互连」

ATC 2026 的 Tofino 是被测量、被虚拟化、被重构的对象——stage 预算、PHV 预算、recirculation 端口、甚至后端编译日志都被当作一等资源（见下文第二、三节）。OSDI 2026 里它只承担一件事：提供一个可复现的 Tbps 级、可塑造拥塞的互连环境。[[PeeR-OSDI26]] 的 5,000 行改动全在主机调度器上，Tofino 2 只出现在 §8 的测试床清单里，连资源模型都未被讨论。这是硬件成熟期的典型信号：器件成为背景设施，创新上移到软件栈——同一届会议的网络论文批量转向用户态传输（[[UCCL-Tran-OSDI26]]）、用户态运行时调度（[[SBB-OSDI26]]）与内核 TCP 接收路径（[[Rakaia-OSDI26]]），可编程网卡也改用 NVIDIA **DPA/DPU** 而非 P4（[[DPA-Store-OSDI26]]）。

### 2. 反向取舍：把复杂度搬出 ASIC（[[Soul-OSDI26]]）

Soul 是本届唯一真正扩展 Tofino 数据面的工作，但它的取舍方向与 ATC 2026 相反：

- **交换机只做「批准」**：目录加两个字段（queue holder + 版本号），用「已转发数 == 已接收数」这一原子条件判队列转移，形式上就是 ATC 2026 反复使用的「单 stage 顺序单次访存」模式（§4.1）。
- **状态机与策略全部搬到主机**：wait queue 放在当前持有者的计算刀片上（「若把队列放在目录，出队还要多一轮网络往返；这也避开交换机有限的算力与存储」，§4.1），FIFO 之外的优先级策略同样放进计算刀片内核（§7）。
- **对「交换机做锁服务」路线的直接反驳**：论文断言针对 FissLock 类交换机加速锁服务「即便把交换机的全部资源都拨给锁服务也做不到」，因为它无法实现「锁与数据一起搬移」这类需要跨请求数据联动的优化（§2.2、§3.3），这也是 Soul 选择「泛化一致性」而非「旁路一致性」的核心论据之一。

把这一条与 [[Medivh-ATC26]] 的结论并置，可以得到比「资源够不够」更精确的判据。Medivh 证明在现网 `switch.p4` 已占约 70% 资源、stage 利用率 100%、PHV 85.9% 的交换机上，仍能把**每包一次读改写**的遥测草图以 2.1% PHV / 0.42% SRAM 的增量塞进去；而 Soul 要放的是**带队列语义、需要跨请求历史与数据联动**的一致性逻辑。所以 Tofino 残余空间的真实适配边界是「每包 O(1) 单点更新」，而不是「任何可以被写成 match-action 的逻辑」——这与 [[NEMO-OSDI26]] 在内存控制器侧主动砍掉方差/精确 top-K 以换取零数据通路开销是同一条经验律的两侧。

### 3. 批判与证据边界

- **能力闲置**：两篇论文都没有触碰 Tofino 的原子寄存器、专用 recirculation 端口与 INT/telemetry 能力；PeeR 的 Tofino 2 在功能上可被任何一台 400 G 商用交换机替代，其结论（softirq 内 eBPF 程序的协作式抢占、CPU 归因与队头阻塞）与交换机可编程性无关。
- **交换机侧规模未压测**：Soul 的 8 个计算刀片（80 核）在 32 端口 6.4 Tbps 下远未逼近线速，「ASIC 开销 < 8%」是「小规模 + 少量元数据」下的上界。ATC 2026 [[CAVER-ATC26]] 已证明 Tofino 寄存器 **128-bit 最小分配粒度**会把理论 4.5%–5.7% 的 SRAM 需求放大到实际 16.5%–17.4%；Soul 未报告同类粒度放大，因此 < 8% 不可直接外推到 5 万主机级目录。
- **没有新硬件结论**：本节只能作为「Tofino 在 OSDI 2026 缺席」的证据，而不能作为能力边界的更新。真正的边界仍由 ATC 2026 的 12/20 stage、SRAM/PHV 上限、**11–13 s** 重编译与 128-bit 粒度刻画。

### 4. 回摆：作为部件而非系统重新入场

NSDI 2026 直接推翻了「器件成为背景设施」的预言：[[SpliDT-NSDI26]]、[[Queue-Mem-NSDI26]]、[[Fenix-NSDI26]]、[[SketchPipe-NSDI26]]、[[CStar-NSDI26]]、[[MORP4-NSDI26]]、[[OpenOptics-NSDI26]]、[[SyncWise-NSDI26]] 都在写 Tofino 数据面，且全都摸到了资源墙。但它回摆的方式变了：

- **作为混合系统的一半**：[[Fenix-NSDI26]] 的板卡上 Tofino2 与 FPGA 直连，ASIC 提特征、FPGA 跑 INT8 模型；交换机侧 SRAM 12.9%、只占 9 级 stage，比纯 ASIC 方案更低——**资源墙被「不把模型放进去」绕开了**。
- **作为云侧网关/IGW**：[[CStar-NSDI26]] 用扁平寄存器数组实现 Maglev（262144 槽 = 256 组 × 1024）、总表占用 <20 MB 且不到单 pipeline 内存的 20%；[[Skyline-NSDI26]] 在 IGW 上直接改写 ICMP request 为 reply，让探针根本不进数据中心。两者都把交换机当**能对包说谎的边界设备**，而不是通用计算平台。
- **作为结构不变但资源语义被重写的状态机**：[[Queue-Mem-NSDI26]] 不新增硬件，而是借 AFC 把 TM buffer 变成可编程 FIFO（SRAM 24.3%、只用一个 pipe）；[[OpenOptics-NSDI26]] 借 queue pausing + packet generator 把出端口做成 calendar queue（所有资源占用 <13.8%）；[[SyncWise-NSDI26]] 用带专用 EtherType 的以太帧 + packet generator 做同步（四类资源 <6%）。
- **但部署门槛仍由生态决定**：[[Janus-NSDI26]] 在 peering 边缘选择 Trident3 + 内部 NPL 而非 P4；[[DashSmartSwitch-NSDI26]] 直接指出 Tofino 停供影响一代产品的后续支持（§2）。**Tofino 回得来了，但它作为“唯一选择”的时代没回来。**

## 三、跨论文硬件约束映射与设计演化

### 1. 12-stage 单机极限压榨与算子替代（[[UniSketch-ATC26]]、[[LifeSketch-ATC26]]）

第一代 Tofino 仅有 12 个物理流水线 stage，不支持浮点、对数、除法或任意循环，且单 stage 对同一寄存器数组至多访问一次（单次访存限 64 B）：

- **[[UniSketch-ATC26]] 的近似与并行合并**：为将 MV2B 位图与 Heavy Part 在线更新压缩进 12 个 stage，论文用 **TCAM LPM 匹配**替代前导零计算 $\phi(\cdot)$、用**范围查表**替代起始层 $\gamma$ 计算、将 Martingale 增量拟合为线性形式并把斜率近似为右移位组合（32 位定点数，低 10 位作小数），同时拆分多槽位寄存器并将 MV2B 与 Heavy Part 索引计算及读操作合并于同级并行调度。对极少数需要修改 Heavy Part 的数据包执行入口 resubmission，最终将重提交率压至 **0.0244%–0.0323%**（相对 2980 Mips 理论峰值仅降至 2978.81 Mips，约软件实测吞吐的 47.18×）。但论文也指出，受限于 Tofino 硬件资源配置（$g=1, b=2$），硬件版 HSCD 任务的 $F_1$-Score 退化为 **0.4000–0.5446**（低于软件版 $g=4, b=4$ 时的 64.85%–79.86%）。
- **[[LifeSketch-ATC26]] 的类冒泡跨级映射与深度受限**：在 32×100 Gbps Wedge 100BF-32X 上，LifeSketch 将桶内 $k$ 个 normal cell 映射到相邻流水线 stage 依次比较并将较大指纹向后“冒泡”至尾端 guard cell，同时将 $(\Delta_{fp}, \Delta_{time})$ 作为联合 match key 在单个 stage 内完成 ternary 与 range 并行匹配，仅在清理或特殊处理时触发 **0.01%–0.15%** 选择性 recirculation。尽管程序以 11 个 stage 达到 9,672 Mpps 理论线速上限，但受 12-stage 深度及单 stage Meter ALU 峰值已达 **50.000%** 的限制，硬件版 `LifeSketch(p4)` 被迫将每桶槽位数从软件默认的 $k=8$ 压缩至 $k=2$。

### 2. 从“单机独占”到“Tofino2 并发残余空间虚拟化”（[[Medivh-ATC26]]）

[[Medivh-ATC26]] 通过生产交换机实测揭示了 Tofino 平台在现网落地中的严峻共置冲突：运行转发、防火墙、负载均衡、CDN、VXLAN 等并发功能时，仅基础 `switch.p4` 就占用约 70% 资源，生产节点实测 stage 利用率已达 **100%**、SRAM 利用率达 **39.5%–98.8%**、PHV 占用最高达 **85.9%**。在此背景下，单机占用 11–12 个 stage 的方案无法直接部署。

Medivh 在 32×400 Gbps Tofino2（20 个 stage、不超过 20 MB SRAM）上提出了四项针对性架构利用：
- **专用 Recirculation 端口二级存储**：Tofino2 配备独立隔离的回流端口，Sketchlet Hypervisor 将共享物理哈希表碰撞驱逐的旧表项打包发送至该专用端口做 **TTL 有界回流**，在不抢占正常转发端口带宽的前提下突破片上物理表容量限制（在 1 Tbps 40 倍速压测下吞吐损失为 **0**，平均延迟仅增 **10 ns**）。
- **跨跳 Stage Saving 与同级分发**：利用首跳计算哈希并在包头 piggybacking 传递索引减少 **26%–32%** stage 占用；在槽位中附加 1 字节 tag，借助同 stage 小型匹配表实现异构更新逻辑切换；当虚拟化条数超过单 stage 可用有状态 ALU 更新函数上限 $\mathcal{U}$ 时，按 $\lceil m/\mathcal{U} \rceil$ 跨 stage 拆表（Table Disaggregation）。

### 3. 分布式网内计算中的全链路监控与编译时墙（[[Resi-DINC-ATC26]]）

[[Resi-DINC-ATC26]] 在 4 台 Tofino2 物理交换机与 P4Studio `Tofino-model` 仿真中考察了多应用共享 Tofino 集群的 Day-2 运维挑战：
- **非线性的并发资源模型与日志驱动感知**：多应用共存时，Tofino 的解析器（parser）可共享而有状态寄存器独占，呈现出显著的非线性资源竞争。Resi-DINC 通过解析 Tofino 后端编译器日志精确构建各节点 PHV 与各级 SRAM、TCAM、ALU、Map RAM 的剩余资源视图 $G_{res}$，并为每个应用选取资源消耗最小的 MAT 注入单个 32-bit 寄存器，以约 500 ms 间隔由控制面拉取实现逐应用吞吐级 SLA 监控。
- **毫秒级决策 vs. 十秒级重载**：尽管 GNN-PPO 多专家仅需 **26–44 ms** 即可输出重部署解，但在端到端闭环恢复中，将重生成的 P4-16 代码经 uONOS + Stratum/P4Runtime 并行分发至各 Tofino2 交换机触发本地重编译与流水线重载仍需要 **11–13 s**（相对于人工与串行下发基线的数十分钟至 1.74 小时已加速 **150–480×**），暴露出当前 Tofino 生态在亚秒级无中断热重构上的工程瓶颈。

### 4. 新资源轴：复合流水线之间不可共享（[[SketchPipe-NSDI26]]）

前三节都在同一维度上加压：**单条流水线内**能塞多少状态与算子。NSDI 2026 指出今年真正的约束换了一根轴：现代芯片靠**堆流水线**提吞吐，而流水线间的内存与计算**物理隔离、不可共享**（Tofino 2 条、Tofino2 4 条）。后果是「数组切分放置」（ASP）让同一 flow 在每条切片上各自占用 counter，一个 flow 实际占 $K \times N_{slice}$ 个表项，再被流量倾斜放大；流水线数从 8 加到 128 时精度持续下滑。解法是把每个数组**独占一条流水线**（splitless），用常驻 state packet 事后补回全局视图。

这条轴与已有的两条硬件约束形状相同：**ATC 2026 是「128-bit 最小分配粒度把理论 4.5% 放大到 16.5%」（[[CAVER-ATC26]]），NSDI 2026 是「每多加一条切片就多一份重复状态」**——两者都是「逻辑结构 → 物理分区」时的放大税。它也预告了「横向堆流水线」不能无限持续：[[SketchPipe-NSDI26]] 的绝对开销 4 线 0.92% → 64 线 14.8% TM buffer，到 128 条流水线时仅缓冲就逼近 30%。

---

## 四、补充原型：零环回负载均衡、在网去重与跨域恢复

除上述核心论文外，还有一组工作以 Tofino / Tofino2 为载体展开原型验证与硬件边界评估：

- **[[CAVER-ATC26]]（Tofino1 零环回 RDMA 负载均衡）**：在双 Tofino1 虚拟化为 2 Leaf + 2 Spine 的测试床上验证 **Give-and-Take** 双阶段路径交易，通过 `BestTable` 与 `GoodTable` 顺序单次访存消除循环依赖，实现 **0 环回/镜像/组播**，1 万主机下 ToR SRAM 仅占 **16.5%–17.4%**；但同时揭示 Tofino 寄存器 **128-bit 最小分配粒度**会将理论 4.5%–5.7% SRAM 需求放大至实际 16.5%–17.4%，5 万主机包粒度状态（约 25 MB）已超过 Tofino1 的 15 MB 上限。
- **[[EMDedup-ATC26]]（Tofino 在网 DLRM 嵌入去重与组播）**：在 32×100 Gbps Barefoot Tofino 上实现 4,000 LoC P4 数据面，单遍流水线无环回可解析 $P=8$ 个位置对齐键并实现线速去重与组播，物理测试床训练平均加速 **1.74×**、推理平均加速 **1.94×**；受限于 Tofino1 流水线容量，原型仅对梯度前 16 B 执行部分聚合而透传后 240 B（联合去重与聚合即便在 Tofino2 上也仅最高支持 Dim=64，无法满足需要 Dim≥128 的 PyTorch column-wise 训练）。
- **[[SAIL-ATC26]]（Tofino1 跨数据中心 RDMA 丢包恢复）**：在 2 台 Tofino1 上以约 1,600 行 P4 实现延迟元数据捎带与组播克隆 dummy 包构造（$M=8$ 时仅占 **8.13% SRAM**、21.62% ALU、12.22% Hash、9.38% Gateway、7.81% VLIW，且不随流数或 BDP 增长）；但因 Tofino1 缺乏原生可编程队列管理，原型不得不借助 recirculation 模拟 $Q_{normal}$ 与 $Q_{dummy}$ 有序队列（长距满载时平均每包环回一次），并指出可迁移至队列管理更灵活的 Tofino2 消除该环回税。
- **[[OpenOptics-NSDI26]]（Tofino2 上的光 DCN 可编程性）**：用 queue pausing 把出端口做成 calendar queue，用片上 packet generator 在每个时隙起点触发队列轮转，并在 ingress 用寄存器数组估队列占用（每 50 ns 按线速扣减）；108-ToR 规模下所有资源占用 <13.8%，队列占用估算误差 <725 B、轮转抖动 1287–1324 ns。
- **[[MORP4-NSDI26]]（Tofino1 上的动态网络望远镜）**：约 430 行 P4 + 两张寄存器数组（LTS/STS）与一张 TCAM 前缀表；/32 粒度下两张表分别占 Tofino-1 单 stage 状态对象上限的 **91.43%**、Tofino-2 的 69.6%（Tofino2 上因此把数组减半）；IPv6 的 /56 粒度要多用 **6 个 stage**，挤掉了原本用于 IBR 限速的空间。
- **[[SyncWise-NSDI26]] 与 [[CStar-NSDI26]]（把交换机当边界设备）**：前者在 Tofino2 上用带专用 EtherType 的以太帧跑单报文同步，四类资源占用均 <6%（比 DPTP 多花一点 crossbar/SRAM 存参数）；后者用两台 Tofino 网关作 active-active，把 `(tenant VNI, Service IP)` 映射成 24 bit fake vNIC ID 写进 GENEVE TLV，并用扁平寄存器数组实现 Maglev。两者的共同点是**交换机只做表查询与少量改写，状态与策略留在别处**。

---

## 五、关联页面

- **核心 ATC 2026 论文**：[[UniSketch-ATC26]]、[[LifeSketch-ATC26]]、[[Medivh-ATC26]]、[[Resi-DINC-ATC26]]
- **其他 ATC 2026 相关论文**：[[CAVER-ATC26]]、[[EMDedup-ATC26]]、[[SAIL-ATC26]]
- **OSDI 2026 相关论文**：[[Soul-OSDI26]]（唯一扩展交换机数据面）、[[PeeR-OSDI26]]（纯测试床）
- **核心概念与技术领域**：[[Programmable-Data-Plane]]、[[Network-Telemetry]]、[[In-Network-Computing]]、[[RDMA]]
