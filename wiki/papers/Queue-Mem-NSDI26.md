---
type: paper
title: "QUEUE-MEM：把交换机的包缓冲队列变成 NF 载荷存储"
full_title: "QUEUE-MEM: Energy-Efficient Hardware Storage for Advanced Network Function Acceleration"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-scazzariello.pdf]]"
source_md: "[[nsdi2026-scazzariello.md]]"
tags: [network-function, programmable-data-plane, p4, energy-efficiency, packet-buffer]
updated: 2026-11-30
---

# QUEUE-MEM：把交换机的包缓冲队列变成 NF 载荷存储

> **原题**：QUEUE-MEM: Energy-Efficient Hardware Storage for Advanced Network Function Acceleration

## 核心问题与洞察

NF 部署的平台选择是一个两难（§1）：ASIC 交换机每包最省电，但 SRAM 与逻辑都太紧，撑不住有状态 NF（Tiara 测得 ASIC 只能存 20 万条连接状态，Ribosome 测得 25.6 Tbps 交换机只能容纳所需流状态的 0.3%）；通用 CPU 灵活但能耗可达 ASIC 的 100×。折中路线是把头部与载荷拆开——头部送 CPU 处理，载荷暂存在别处。这个"别处"通常被当成实现细节，本文把它当成一等设计变量。

作者用一套自己搭建的功耗模型（表 1、附录 A）量化了这件事，1 Tbps / 1.5 KB 包下的估算（图 3）：ASIC-only 134 W、传统 CPU 每端口配一台服务器 5.83 kW、nicmem 937 W、Ribosome 1996 W、Tiara 1402 W、PayloadPark 5662 W。结论很直接：**载荷存得离拆包点越远，能耗越差**——每多引一次出交换机端口、多经一次 NIC、多写一次远端内存，都是白付的电。若载荷能留在交换机内，整条链路的估算降到 517 W，相对 nicmem 少 1.8×、相对 Ribosome 少 3.9×、相对 PayloadPark 少 10.9×。

但"存在交换机里"过去做不到。用 match-table 的 SRAM 存载荷（PayloadPark 的路子）受解析长度限制只能存 160 B，而且要复制一份本来就已在包缓冲里的数据；把 SRAM 扩到能存 40 µs（12.6 Tbps）的规模约需 5000 美元，不划算（§3.1）。作者的洞察是：**交换机早就有大块为拥塞而生的包缓冲**（16 nm 3.2 Tbps 芯片 20 MB，7 nm 12.8 Tbps 芯片 64 MB），只需要 5 MB 就能在 1 Tbps 下存 40 µs 的载荷——正好覆盖数据中心 NF 百微秒级的处理时间。问题只是它没有 API。

第二个洞察是**不需要新硬件，只需要借用已有的 AFC**（Advanced Flow Control，PFC/DCQCN 用的按队列暂停/恢复能力）把这个缓冲变成一个可编程 FIFO（§3.2）：收到包就把对应端口队列 pause 住，载荷留队，头部送外部 NF；处理后的头部回来再 resume 该队列。AFC 的两个限制——只能在 ingress/egress deparser 生效、不能指定出队包数——被"批量（batch）"设计绕开，这是本文的核心工程贡献。

## 核心设计

### 1. 切片 + 轮转，把队列"藏"起来（§3.3，图 5）
每端口的可用队列切成多个 slice，包按 5-tuple 哈希选 slice，slice 内 round-robin 逐队列填充。哈希保持同流同队列，轮转则最大化"某队列被填满后到下次被选中"的时间，让批在等待期不被新包干扰。

### 2. 批与重组标识（§3.3）
每个包分配两个标识：`idx`（处理后头部临时存放的寄存器数组下标）与 `id`（唯一包标识，防止载荷与别人的头部错配）。每端口每队列维护计数 `n_q`；当 `n_q = 1`（批首包）时由 ingress AFC 暂停该队列，其余包只入队不改状态。处理后的头部从 NF 返回，ingress 维护 `n_q^{h'}` 并随头部带到 egress；egress 把头部写入寄存器数组 `idx`，并在 `n_q^{h'}` 等于批大小时 resume 队列释放这一批。载荷出队时读出 `idx` 处的头部、校验 `id`、重组转发。**释放条件是"头部全部返回"，完全不依赖定时器。**

### 3. 头部丢失的恢复（§3.3）
每队列一个状态位 `s_q`（PAUSED / RESUMED）。若一个新批首包到来而 `s_q` 仍是 PAUSED，说明上一批至少有一个头部丢了：清零 `n_q^{h'}`、置 RESUMED、resume 队列把滞留批放掉。由于一条流水线内只能改一次队列状态，这个包不能就地重新 pause，只能 resubmit 当新包重走一遍。

### 4. 批大小的取舍（§3.4）
大批能更充分利用缓冲，但批首包要多等后续头部；小批延迟低，却会让队列更快回到轮转中，把"正常等待"误判成"头部丢失"。作者建议按更高的预期吞吐保守设定。给出的算例：100 Gbps、1 KB 包、NF 40 µs → 约 500 个载荷在途，30 个队列时批大小为 16 KB，批首包的附加延迟约为批长乘以包间隔（16 × 80 ns，量级在微秒）。

### 5. 适用面与部署（§3.4）
只支持 shallow stateful NF——按头部判定、且必须维护状态的那一类（L4 负载均衡、限速器、NAT、头部加解密、包调度）。NF 处理时间受交换机缓冲容量硬约束：若某 NF 要 1 s，1 Tbps/100 Gbps 下需 11 GB 缓冲，远超现有交换机。它不需要任何外部共享资源，因此不像 Ribosome 那样要求交换机是 ToR，可以把"交换机 + 一台 NF 服务器"当自包含机箱放在任意位置（附录 B）。

### 6. 实现（§4，表 3）
P4_16 约 1420 行，编译到 Intel Tofino 2（P4 Studio 9.11.1），只占一个 pipe；SRAM 24.3%、TCAM 0.6%、VLIW 8%、Exact Match Crossbar 8.7%。头部寄存器数组 16K × 15 × 4B，足以支撑评测中的 1.4 Tbps。拆包复用交换机的镜像与截断能力，控制面通过 P4Runtime 暴露端口开关、队列/slice 数量、批大小等配置。

## 关键证据

测试床（§5、附录 C）：32×400 Gbps Edgecore AS9516-32D（Tofino 2），其中 14 个 100 Gbps 端口接到 32×100 Gbps Tofino 1 交换机作为负载放大器（14× multicast）。外部 NF 处理器有两种：返回式 Tofino 交换机（约 3 µs，模拟 FPGA 型 NF）与 FAJITA 服务器（2×Xeon Gold 6346 + 2×CX6 Dx，约 15 µs，模拟 CPU 型 NF）。

- **可变流量下的稳定性（Q1，图 6）**：增量、随机、突发、CAIDA、MAWI 五种负载，1.4 Tbps 下丢包 < 0.0001%；缓冲占用峰值不超过 9 MB（共 64 MB）；平均延迟 < 30 µs、P99 < 60 µs。约 1.3 Tbps 时缓冲占用陡增，单端口利用率 > 90%。
- **丢包鲁棒（Q2，图 7；附录 D 图 16、图 18）**：人为在 NF 侧丢头部，输出吞吐与丢包比例同步下降（1.4 Tbps、丢 50% → 700 Gbps）；把每个批的最后一个头都丢掉（占总包 20%）时输出降到 1.12 Tbps。30% 丢包下缓冲占用反而下降（回流包变少）。
- **单机 > 1 Tbps（Q3，图 8）**：单台 CPU 服务器跑两条有状态 NF 链（流计数 + 有状态 LB + 每流限速；LB + 6 B AES 头部指纹加密），处理约 100 Mpps 头部，吞吐超过 1 Tbps。
- **不干扰旁路流量（Q4 图 9、Q5 图 10）**：100 Gbps 背景 TCP 吞吐全程不变，拥塞窗在 NF 流量出现时短降后恢复；NF 与非 NF 流量之和等于输入。非 NF 流量延迟不受影响，被拆包流量的中位延迟 12–15 µs，即 QUEUE-MEM 自身只加 2–5 µs。
- **乱序可忽略（Q6，图 11）**：1 Tbps 下按 RFC 4737 度量，SLF 到 20 时 reordering extent 约 10，乱序包比例最差仍 < 0.01%。
- **真实 TCP（Q7，图 12）**：TRex 注入 5 M 连接 HTTP 与 All-Reduce，重传约 0.4% / 0.8%；iperf 4 KB 包 100 Gbps 约 0.2%。
- **对比不上报文的旧方案（附录 D 图 15）**：不拆包的基线被 NIC 100 Gbps 卡死，PayloadPark 式（只存 160 B）约 115 Gbps，QUEUE-MEM 撑住 1.4 Tbps 输入且只向 NF 送约 76 Gbps 的头部。

**收益边界**：一是负载形态必须是 shallow header-only NF；二是 NF 处理时间要落在百微秒内，否则所需缓冲超出片内 SRAM；三是规模上测试床只用了 1/4 端口容量、两条 pipe、两台外部处理器，1.4 Tbps 靠 multicast 放大得到，而非真实 32×400G 线速。

## 隐含假设与批判性分析

1. **所有能耗数字都是模型推算，不是实测**。表 1 只有 ASIC 的基准 108 W 与 26 mW/Gbps 来自公开基准，其余靠两点线性外推（1.5 KB / 64 B）、FPGA 假设从 0 线性涨到 75 W、RNIC 假设恒定 24.9 W。这样一来，1.8–10.9× 的比值是同一套假设下不同拓扑的相对值——比绝对值可信，但仍不是"实测省了 10.9 倍电"。
2. **517 W 里最大的单项不是载荷存储**。按附录 A 的公式，QUEUE-MEM 一侧仍含一台 NF 服务器的约 200 W 固定 idle 功耗。也就是说相对 baseline 的巨大优势，很大一部分来自"只让 CPU 处理 64 B 头部"这件事本身（nicmem 已经实现），QUEUE-MEM 的边际贡献是把载荷从 NIC 内存或 RDMA 服务器搬回交换机。论文没有做这个拆解。
3. **"full throughput" 的宣称需要更多限定**（表 2）。被暂停的队列属于真实出端口，pause 期间该队列承载的其它流量怎么办？论文只用 Q4/Q5 的小规模 TCP 实验说明旁路流量不受影响，没有给出"被暂停队列数 × 端口速率 × NF 延迟"的容量边界公式——而这正是运维最需要的配置依据。
4. **整个设计建立在厂商 AFC 的实现细节之上**：只在 deparser 生效、每次只能改一个队列、不保证出队包数。批机制与 resubmit recovery 都是针对这些限制的规避手段。§3.4 只用一句话断言 Juniper / Broadcom / Mellanox 也有等价能力，没有实测第二家芯片。
5. **头部丢失时被提前释放的载荷去向没有被说明**。§3.3 的恢复路径会把整批载荷放出去，而这一批里既有已处理完的载荷、也有头部已丢的载荷。图 7/18 的口径是"输出吞吐随丢包比例下降"，但没讲被提前释放的载荷最后是被丢弃、还是带着错配/半成品头部转发了。这是安全性上最值得追问的一点。
6. **资源占用只报了贪心指标**。表 3 里 SRAM 24.3%、TCAM 0.6% 是相对整芯片的占用，没有与一个真实生产级 P4 程序共存测试；而 LANZ/INT 这类测量逻辑才是与 NF 抢资源的常见对手。
7. **规模与真实线速的差距**：14 个 100 Gbps 端口、两条 pipe、单一 FAJITA 服务器（2 NUMA 节点各跑一实例）。若扩到 32×400 Gbps，头部流量会同步放大到 Tbps 量级，外部 NF 服务器数量与状态表的同步开销都没有讨论。

## 关联脉络

- **拆分式 NF 谱系**：`nicmem`（载荷存 NIC 内存）、Ribosome（载荷机会式存数据中心任意 RDMA 服务器）、PayloadPark（交换机 SRAM 只存可解析的 160 B）、TurboSwitch（用 recirculation / multicast 缓冲载荷但引入拥塞）、Tiara（FPGA fast path + CPU slow path）、TEA / ExoPlane / Flightplan（用远端内存扩交换机状态）。QUEUE-MEM 的独特位置是**不修改硬件、不引外部资源，直接复用已有但未暴露 API 的包缓冲**。
- **与同批工作的对照**：[[MORP4-NSDI26]] 同属"用 P4 在数据面改造交换机既有资源"的路线（它复用 SRAM 存子网活跃状态），但目标是在网测量与过滤；QUEUE-MEM 的目标是在途数据搬运。[[CStar-NSDI26]] 从相反方向处理多租户 NFV（把 NF 支持从 vSwitch 迁到 NF VM 并做混合卸载），与本文的"载荷留在交换机"可以叠加成两级卸载。[[Net-P4ct-NSDI26]] 则示范了另一类"下沉到数据面"的收益（把 WAN 带宽公平分配与 QoS 执行放进 P4 数据面、消掉主机侧盲区流量），两者共同的约束都是交换机片内 SRAM 与流水线深度。
- **技术族归属**：[[Programmable-Data-Plane]] 的可编程边界（本文的贡献是把这个边界从 match-action 推到包缓冲与队列调度）；[[In-Network-Computing]] 中的在网存储分支；实现平台属 [[P4]] + [[Intel-Tofino]]；能耗建模方法（按 Mpps 而非 Gbps 线性化）与 [[Energy-Efficient-Computing]] 中的数据中心能效讨论同源；AFC 本身是 [[Congestion-Control]] 里 PFC / DCQCN 的原语，被挪用为存储控制。
- **可复用的判据**：本文最有迁移价值的一点可能不是 QUEUE-MEM 这个系统，而是**"数据放在哪一层"本身就是能耗的一等变量**这一建模框架——同一个框架可以直接用来审视 [[Disaggregated-Memory]] 的远端内存读写、[[Memory-Tiering]] 的分层放置，以及推理卸载中 KV 放在 HBM / 主机内存 / 远端池的代价对比。
