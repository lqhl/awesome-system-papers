---
type: concept
title: 可编程数据平面
aliases: ["Programmable Data Plane", "Programmable Switches"]
tags: [programmable-data-plane, programmable-switches, p4, tofino, sketch, in-network-computing]
updated: 2026-11-30
---

# 可编程数据平面 (Programmable-Data-Plane)

可编程数据平面（Programmable Data Plane）以基于 PISA（Protocol-Independent Switch Architecture）/ RMT（Reconfigurable Match Tables）架构的可编程交换机 ASIC（如 Intel Tofino / Tofino2）为核心载体，允许网络开发者通过 P4 等领域特定语言自定义报文解析器、匹配-动作表（Match-Action Table, MAT）与有状态寄存器逻辑，从而在数百 Gbps 至 Tbps 线速下执行测量、负载均衡与网内计算（[[In-Network-Computing]]）。ATC 2026 把「可编程」严格锚定在 Tofino 的 RMT 流水线上；OSDI 2026 出现明显的**载体扩张**：同一套 match-action 思想被移植到 SmartNIC 的 RISC-V 核（[[DPA-Store-OSDI26]]）、CXL 内存控制器（[[NEMO-OSDI26]]）、可编程 FPGA 网卡（[[BALBOA-OSDI26]]）与内核 eBPF（[[PeeR-OSDI26]]、[[vBPF-OSDI26]]），且每一处都重现了「有限片上状态 + 无浮点 + 单次访存预算」这组原始约束。

## 1. 问题空间与 RMT/PISA 硬件约束

与通用 CPU 不同，RMT 可编程交换机为保障每包确定性的纳秒级转发延迟与 Tbps 线速吞吐，在计算、访存与资源隔离上施加了四类刚性硬件约束：

1. **固定流水线深度与单向无循环执行**：报文只能单向依次流经有限数量的物理级（stage）——例如 Intel Tofino1 仅提供 12 个 stage，Tofino2 提供 20 个 stage（[[LifeSketch-ATC26]]、[[Medivh-ATC26]]、[[Resi-DINC-ATC26]]）。程序不支持任意循环，也无法直接回访前序 stage 读写已更新的状态（[[LifeSketch-ATC26]]、[[CAVER-ATC26]]、[[UniSketch-ATC26]]）。
2. **受限的片上访存与硬件对齐开销**：同一寄存器数组在单个 stage 内通常仅允许访问一次，且受单 stage 访问位宽（如 64 B 限制）与最小内存分配粒度制约（[[UniSketch-ATC26]]、[[CAVER-ATC26]]）。例如 Tofino1 总 SRAM 仅约 15 MB、Tofino2 不超过 20 MB，且受 128-bit 寄存器最小分配粒度影响，实际 SRAM 占用可能被放大 3 倍以上（[[CAVER-ATC26]]）。
3. **算子缺失与控制流瓶颈**：交换机 ASIC 缺乏原生浮点运算、对数、除法及复杂条件分支支持，复杂逻辑会迅速耗尽单 stage 的 Meter ALU、VLIW 指令槽、Hash bits 与 Gateway 条件资源（[[LifeSketch-ATC26]]、[[UniSketch-ATC26]]）。
4. **多租户并发抢占与非线性资源耦合**：生产交换机普遍同时运行路由、防火墙、VXLAN、负载均衡等数十个基础网络功能；仅 `switch.p4` 就消耗约 70% 资源，现网实测 stage 利用率已达 100%、SRAM 利用率达 39.5%–98.8%、PHV 占用最高达 85.9%（[[Medivh-ATC26]]）。此外，多应用共存时解析器可共享而有状态寄存器独占，呈现出显著的非线性资源消耗特征（[[Resi-DINC-ATC26]]）。

---

## 2. 核心机制与硬件映射分类

围绕上述物理天花板，ATC 2026 的五篇可编程数据平面研究形成了一套从“单机流水线微架构适配”到“全网资源虚拟化与闭环运维”的系统性方法论：

### 2.1 流水线访存重构与环回控制（突破单向无循环限制）
- **跨阶段流水线排布与类冒泡交换**：[[LifeSketch-ATC26]] 面对流指纹 $FP$ 与时间戳 $TS$ 的读写循环依赖，利用“新 $FP$ 更小时无需校验 $TS$ 即可直接替换”的性质，将核心判断封装进原子 `RegisterAction`，并把桶内 $k$ 个 normal cell 映射至相邻 stage，依次比较并将较大指纹向后“冒泡”至尾端 guard cell，避免重复访存同一寄存器。[[UniSketch-ATC26]] 同样将多槽位拆分为独立寄存器数组，并将二维位图（MV2B）与 Heavy Part 的索引计算及读操作合并于同级并行调度。
- **单次访问状态交易（Give-and-Take）**：[[CAVER-ATC26]] 在设计跨流拥塞传播时，为避免单包在单个 stage 多次读写或触发环回，限定每台交换机 `GoodTable` 与每个 ACK 仅各自携带**一条**可接受路径；ACK 经过时先将过期路径替换为 `BestTable` 最优路径，随后双向互换 `GoodPath`，仅需顺序访问 `BestTable` 与 `GoodTable` 两个阶段即实现无循环多路径传播；针对包粒度分流，还将 `DRETable` 与 `RemoteCETable` 拆分为两个子表以实现单遍查表。
- **回流（Recirculation / Resubmission）的分级运用**：
  - **严格零回流**：[[CAVER-ATC26]] 全流程无需环回、镜像或组播；
  - **选择性低频触发**：[[LifeSketch-ATC26]] 仅对极少数需清理或特殊更新的报文从 ingress deparser 触发选择性 recirculation（占比仅 **0.01%–0.15%**）；[[UniSketch-ATC26]] 仅在需修改 Heavy Part 时触发入口 resubmission（占比仅 **0.0244%–0.0323%**，吞吐损失低于 0.04%）；
  - **专用端口二级存储**：[[Medivh-ATC26]] 在 Tofino2 上利用物理隔离的专用 recirculation 端口承载共享哈希表的碰撞旧表项，并附加 1 字节 TTL 限幅与概率采样兜底，在不侵占业务转发端口带宽的前提下将环回转化为“轻量二级存储”（CM 增量仅 **0.01% Recirc.**，1 Tbps 下零吞吐损失）。

### 2.2 硬件算子近似与单阶段查表消分支（克服算术与分支瓶颈）
- **联合键三元/范围单级查表**：[[LifeSketch-ATC26]] 以 $(\Delta_{fp}, \Delta_{time})$ 作为联合 match key，利用 RMT MAT 在单个 stage 内并行执行 ternary 与 range 匹配，消除了复杂的跨阶段嵌套条件分支。
- **TCAM LPM 与线性右移定点近似**：[[UniSketch-ATC26]] 用 TCAM LPM 匹配替代前导零计算 $\phi(\cdot)$、用范围查表映射起始层 $\gamma$，并将非线性指数增量 $\delta$ 线性拟合为 $\alpha(n_f+n_s)+\beta$，再把斜率 $\alpha$ 近似为右移位组合（如 $s=128$ 时以 $2^{-7}+2^{-8}$ 近似 0.011），配合 32 位定点数（低 10 位作小数）彻底消除浮点、对数与除法运算。
- **同级表选择更新原语**：[[Medivh-ATC26]] 在虚拟化槽位元数据中嵌入 1 字节 tag，利用同一 stage 的小型匹配表直接路由至 CM 累加或 MV 多数更新等异构更新函数（Updating Function Selection），避免额外增加流水线级数。

### 2.3 跨跳状态共享与稀疏性虚拟化（突破单机容量与多应用共存瓶颈）
- **跨跳元数据捎带（Piggybacking）与哈希复用**：[[CAVER-ATC26]] 借助 RoCEv2 随路 ACK（额外 +10 B）与数据包头（+4 B）在跨流交换路径拥塞矢量；[[Medivh-ATC26]] 提出 **Stage Saving** 与 **Hash Reuse**，由路径首跳计算流哈希索引并随包头捎带至下游，省去后续交换机重复消耗 stage 计算索引（减少 **26%–32%** stage 占用），并在键域与索引格式一致的 Sketch 间共享哈希计算。
- **基于重尾稀疏性的超额虚拟化**：针对边缘剩余资源不足 1%、非边缘仅约 5% 的生产约束，[[Medivh-ATC26]] 利用真实流量下草图通常超过 75%–95% 为零值的特性，由 **Sketchlet Placer**（两级分组 MILP 加速，求解时间从 26.54 s 降至 1.59 s）将多个 Sketch 拆解为行级 sketchlet 部署至多跳残余空间，并由 **Sketchlet Hypervisor** 映射到同一张共享物理哈希表（必要时按 $\lceil m/\mathcal{U} \rceil$ 跨 stage 拆表），在 5%–25% 资源配额下可多部署 **2×–4.4×** 数量的 Sketch。

### 2.4 编译时冗余消减与闭环运行时重配置（从 Day-0 静态映射到 Day-2 弹性保障）
- **多范式前端与跨应用 MAT 合并**：[[Resi-DINC-ATC26]] 整合 [[Lucid]]（精确状态机）、[[P4RROT]] 与手写 P4，经标准 P4-16 与 [[SPEED]] 风格静态程序分析合并跨应用等价 MAT，削减 SRAM 与 TCAM 占用。
- **数据面轻量化状态感知通道**：[[Resi-DINC-ATC26]] 通过解析 Tofino 后端编译日志精确重构各节点 PHV、SRAM、TCAM、ALU 与 Map RAM 的剩余资源视图 $G_{res}$，并为每个网内计算应用选取资源消耗最小的 MAT 作为锚点，注入单个 32-bit 寄存器累计报文长度，由控制面每约 500 ms 拉取以监测吞吐级 SLA 违约。
- **ILP 引导的快速重规划与并行下发**：结合 GNN-PPO 多专家决策引擎（配合硬/软两层动作掩码在 **26–44 ms** 内给出接近全局 ILP 最优解的重部署方案，归一化成本 NC 为 1.00–1.08）与 uONOS + Stratum/P4Runtime 并行编译下发，将故障恢复与 SLA 保障端到端耗时从人工/串行基线的数十分钟至 1.74 小时压缩至 **11–13 s**。

---

### 2.5 OSDI 2026：可编程性外溢到 DPU 核、内存控制器与内核

ATC 2026 的五篇工作都在回答「如何在 12/20 级流水线里塞下更多状态与算子」；OSDI 2026 不再加长流水线，而是**换载体**：

| 系统 | 可编程载体与接口 | 重现了哪条 RMT 约束 | 关键机制 | 量化边界 |
|---|---|---|---|---|
| [[DPA-Store-OSDI26]] | BlueField-3 **DPA**：16×16 线程（**189** 可用）、1.8 GHz，C 程序 + 硬件 packet matching | 无浮点（全定点 + 128 位中间量）：「单次访存预算」→ 每节点至多 **2** 条卡内 line / **3** 条 DMA line | 索引树全驻卡上 + 主机侧 RCU 缝合 + Bloom 热缓存 | GET **33 MOPS**、DPA 访存 **465 ns**；INSERT 仅 **1.7 MOPS**（host→DPA **120 MB/s**） |
| [[BALBOA-OSDI26]] | Alveo U55C FPGA + Vitis HLS，**512-bit AXI-Stream @ 250 MHz** | 与交换机同源的「流式、定长、逐 beat」，但状态表改双端口 BRAM 解耦 RX/TX | 解耦状态架构 + 三流接口 + 两类协议增强槽 | 100G 与 ConnectX-5/7 互操作；AES-CTR 与 ML-DPI 各仅 **44 ns**，被流水线完全掩盖 |
| [[NEMO-OSDI26]] | **CXL 内存控制器**内旁路流水线，接口直接借 RMT/P4 的 match→update→notify | 单次、单地址更新（等价「单 stage 单次寄存器访问」）+ **8192** 项转译表 | OS 用 bitmask/shift 定义区域粒度；跨 MC 按结合律归约 | 每流水线约 **150 KiB**、占 FPGA **4.4% M20K**；热集收敛 **67 s vs 324 s**，CPU 0.89% |
| [[PeeR-OSDI26]] | 内核 **eBPF + sched_ext**：JIT 在 helper 点插预算检查 | 「不可回访前序状态」→「不可在任意点打断」，抢占点限于验证器证明干净的边界 | 协作式抢占 + continuation + 指针/RCU 重定位 | 抢占-恢复 **247 ns**；GET p99 降 **19.8×**；常驻 1–2 周期/helper |
| [[vBPF-OSDI26]] | 内核 eBPF **晚绑定**：物理 hook 降格为 interposition point | 「单应用独占流水线」→「多租户共享 hook」 | 命名空间 + 两阶段 Sniffer 归因 + 每 hook 单 Dispatcher | 共置税 syscall **4.81%**；160 个 kprobe 程序下相对原生 eBPF **54×** |

- **同一组稀缺资源换了计量单位**：交换机稀缺 stage 与 SRAM（生产残余不足 1%–5%），DPA 稀缺**每节点 cache line 数**与 465 ns 访存延迟——于是学习索引（PLA + 连续窗口扫描）取代 B⁺-树成为必然（[[DPA-Store-OSDI26]] §2.2）；内存控制器稀缺转译表项与计数器位宽（$T_{sweep} \propto M\tau/|SRAM|$，[[NEMO-OSDI26]] §6.1）。**可编程数据平面的工程内核其实是同一件事：把有限状态按访问概率重新分配到可编程的最小单元里。**
- **新瓶颈是「状态供给带宽」，新代价是「语义」**：交换机方案的状态由数据包驱动更新、无 provisioning 成本；DPA-Store 却要从主机推 192 MB 索引树上卡，host→DPA 只有 **120 MB/s**（装载 1,643 ms，FlexIO 反向推流同样差，证明是硬件路径）——**在网计算的收益上限由「状态灌进数据面的速度」决定，而非数据面算力**。同时 [[PeeR-OSDI26]] 让 eBPF 调用之间可交错（既有程序须自行加锁，§6）、[[vBPF-OSDI26]] 的隔离依赖「helper 调用是唯一写入点」这一强假设（§8）：ATC 2026 的冲突全是资源冲突，OSDI 2026 开始出现**语义冲突**。

---

## 3. 跨论文对比、演化与权衡

### 3.1 五篇 ATC 2026 研究横向对比

| 论文 | 目标平台与部署范围 | 针对的硬件核心约束 | 关键数据面映射机制 | 实测资源 / 流水线代价 | 核心性能与收益指标 |
|---|---|---|---|---|---|
| [[LifeSketch-ATC26]] | Intel Tofino1（11 stages，单机） | 单向无循环、循环依赖、分支开销、12 级深度 | 原子 `RegisterAction` + 类冒泡跨级比较 + 单级 ternary/range 查表 + 选择性环回 | 16 KB：单级峰值 **50.0% Meter ALU**、22.115% Hash、8.333% TCAM、7.5% SRAM；环回 **0.01%–0.15%** | 理论线速 **9,672 Mpps**；MRE 较 HLL 降 **68.03–73.53×**，较 SHE 降 **41.67–46.73×** |
| [[CAVER-ATC26]] | Intel Tofino1（全网交换机协同） | 单级单次访存、12 级限制、128-bit 寄存器对齐 | Give-and-Take 双阶段路径交易 + 拆分双子表 + ACK/包头源路由捎带 | **0 环回/镜像/组播**；1 万主机 ToR SRAM **16.5%–17.4%**（ALU/TCAM <20%）；包头 +4 B、ACK +10 B | 较 [[ConWeave]] 平均/p99 FCT slowdown 降 **47%/32%**；冷启动 2–3 RTT（20 μs） |
| [[Medivh-ATC26]] | Intel Tofino2（20 stages，多跳残余空间） | 并发功能抢占（stage 100%/SRAM 98.8%）、单级 ALU 数量上限 | 行级 sketchlet + 稀疏共享哈希表 + 专用端口 TTL 有界回流 + Stage Saving + Hash Reuse | CM 增量仅 **2.1% PHV、0.42% SRAM、0% TCAM、0.01% Recirc.**；Stage Saving 省 **26%–32%** stage | 严苛残余配额下精度提升 **24.4%–88.7%**；1 Tbps 零吞吐损失（+10 ns） |
| [[UniSketch-ATC26]] | Intel Tofino1（12 stages，单机） | 无浮点/对数/除法/循环、单级 64 B 访存限额、12 级深度 | TCAM LPM 替前导零 + 范围查表 + 右移定点近似 + 寄存器拆分 + 低频重提交 | 800 KB（$g=1,b=2$）：5.0% SRAM（单级峰值 47.5%）、2.4% TCAM；重提交 **0.0244%–0.0323%** | **2978.81 Mips**（吞吐损失 <0.04%，较软件提速 **47.18×**）；4 类扩散度任务统一 |
| [[Resi-DINC-ATC26]] | 多台 Intel Tofino2 + uONOS/Stratum | 单机资源天花板、多应用非线性竞争、运行时拓扑与流量漂移 | [[SPEED]] MAT 合并 + 编译日志解析 + 最小 MAT 32-bit 锚点 + ILP 引导 GNN-PPO 并行重部署 | 每应用 1 个 32-bit 寄存器（500 ms 采样）；DRL 推理 **26–44 ms** | 故障/SLA 恢复成功率 **100%**（NC 1.00–1.08）；闭环 **11–13 s**（提速 **150–480×**） |

### 3.2 核心共识、演化趋势与设计张力

1. **硬件一代代际跃迁下的“避环回”与“借环回”分化**：
   - 在 12-stage 的 Tofino1 上，[[CAVER-ATC26]] 通过协议语义裁剪坚持**严格零环回**；而 [[LifeSketch-ATC26]] 与 [[UniSketch-ATC26]] 均达成共识——依靠原子状态过滤将 recirculation/resubmission 严格压制在 **0.01%–0.15%** 区间，便能以可忽略的吞吐折损换取原本无法单遍表达的逻辑（如生命周期清理与重流表替换）。
   - 到 20-stage 的 Tofino2，[[Medivh-ATC26]] 进一步把物理隔离的专用 recirculation 端口重构为与主业务解耦的**二级溢出存储**，将回流从“万不得已的补丁”演化为支持多租户超额虚拟化的基础设施。

2. **单应用功能最大化 vs. 并发共存下的精度/维度妥协**：
   - 独立设计时，单应用倾向吃满流水线深度以换取精度：[[LifeSketch-ATC26]] 占用 11 stages、[[UniSketch-ATC26]] 占用 12 stages，均逼近 Tofino1 上限。即便如此，受制于单级 Meter ALU（峰值 50%）与 SRAM 分布，[[LifeSketch-ATC26]] 仍需将每桶槽位从软件版的 $k=8$ 压缩至 $k=2$，[[UniSketch-ATC26]] 需将参数压缩至 $g=1, b=2$，导致硬件版 HSCD 任务的 $F_1$ 分数从软件版的 64.85%–79.86% 退化为 **0.4000–0.5446**。
   - [[Medivh-ATC26]] 与 [[Resi-DINC-ATC26]] 则分别代表了**纵深复用**与**横向分布**两条演进路径：前者放弃单点完整占用，通过行级拆解与稀疏共享挤入生产交换机不足 5% 的碎片空间；后者通过跨应用 MAT 合并与全网多交换机分布式切片编排，绕开单机物理天花板。

3. **对齐放大与 PHV 稀缺带来的隐性硬件税**：
   - 理论内存预算与实际 ASIC 分配之间存在显著落差。[[CAVER-ATC26]] 指出，Tofino 寄存器最小 128-bit 分配粒度使流/包粒度实现原本仅 4.5%–5.7% 的理论 SRAM 需求被放大至 **16.5%–17.4%**，在 5 万主机规模下包粒度表项（约 25 MB）已超出 Tofino1 的 15 MB 上限。
   - 同时，跨跳协议捎带（如 [[CAVER-ATC26]] 的 4 B 路径头与 [[Medivh-ATC26]] 的 Stage Saving 索引捎带）虽然节省了计算 stage，但会直接消耗生产交换机极为紧缺的 PHV 资源（现网实测可达 85.9%，[[Medivh-ATC26]]）。

4. **静态编译优化 vs. 运行时敏捷重配置的时间尺度张力**：
   - 现代可编程交换机依赖复杂的静态后端编译来排布 PHV、TCAM 与 MAT 依赖。[[Resi-DINC-ATC26]] 将智能决策时间压至 **26–44 ms**，但整个闭环恢复仍存在 **11–13 s** 的硬性底线——绝大部分耗时卡在全量 P4 重编译与通过 Stratum 重载 ASIC 流水线上。数据平面规划的“毫秒化”与编译下发面的“十秒化”之间仍存在两个数量级的鸿沟。

### 3.3 OSDI 2026 补正的两条判断

1. **「专用 ASIC 的固定功能不可绕」被证伪，但只在很窄的功能子集上成立**。[[BALBOA-OSDI26]] 用 HLS 在 FPGA 上同时拿到 100G 线速、严格互操作与数据通路可扩展，说明 ATC 2026 反复引用的「没有浮点/没有循环」并非物理极限，而是**RMT 为确定性转发付出的架构代价**；目标从「每包纳秒级」放宽到「每 beat 数十纳秒」后算子预算立刻宽裕。但它只做 RC + 单边动词——**可编程性的边界最终由协议语义而非硬件资源决定**。
2. **「多应用共存」在别的载体上同名重现**。ATC 2026 用 [[Medivh-ATC26]]（稀疏 sketchlet 挤入 5% 残余）与 [[Resi-DINC-ATC26]]（跨交换机切片）解决交换机侧共存；vBPF 在内核侧用命名空间 + 晚绑定解决同一问题；[[DPA-Store-OSDI26]] 把 189 个线程硬切成 **176 traverser + 4 stitcher**（混用使 INSERT 掉 **14%**，因硬件调度器优先处理 NIC doorbell）。**共存调度的形式一致：把互斥功能分到物理不相交的资源上。**

---

## 4. 开放挑战

1. **有状态数据平面迁移的状态连续性缺失**：[[Resi-DINC-ATC26]] 在跨交换机迁移应用时仅重下发静态配置表项，无法在交换机间实时迁移或同步由数据包驱动更新的寄存器可变状态；类似地，[[Medivh-ATC26]] 在广域网异步链路时延（10–50 ms）下的跨节点窗口边界精确对齐，以及 [[UniSketch-ATC26]] 从单交换机向全网多点协同聚合的扩展，均仍是未决问题。
2. **打破十秒级 P4 重编译墙**：对于微秒至亚毫秒级的链路保护倒换或剧烈微突发，11–13 s 的重编译重载路径依然过长（[[Resi-DINC-ATC26]]）。未来需要探索预编译备用流水线、增量局部 MAT 热补丁或无中断数据平面热切换机制。
3. **非偏斜/对抗流量与高频震荡下的退化边界**：依赖数据分布假设的机制在边界条件下仍会退化——例如 [[Medivh-ATC26]] 在非偏斜或高密度突发下上送控制面的碰撞条目会显著攀升（CAIDA 100 K 窗口下已记录 **62,229** 条）；[[LifeSketch-ATC26]] 的阈值再生机制在短于超时期 $T$ 的高频峰谷震荡中可能长期无法晋升；[[UniSketch-ATC26]] 的线性近似在高度倾斜哈希冲突下会放大替换误差；[[CAVER-ATC26]] 在同步冷启动或极稀疏 ACK 下仍需短暂回退 ECMP，且不主动重路由已在途的大流。
4. **状态供给带宽**：[[DPA-Store-OSDI26]] 暴露的 **120 MB/s** host→DPA 写路径、[[NEMO-OSDI26]] 中 1 TiB 内存层需约 **90 MiB** SRAM 才能维持 500 ms 级时效，都说明瓶颈已转移到**控制面如何持续供给状态**；尚无工作给出 provisioning 带宽、状态规模与查询时效的联合设计空间。
5. **可编程载体的语义与安全契约**：[[PeeR-OSDI26]] 把抢占点绑在 helper 边界却不检查 hook 兼容性，[[vBPF-OSDI26]] 的隔离依赖人工 `vbpf_safe` 标注且无对抗性评估，[[DPA-Store-OSDI26]] 直接放弃 TCP 与 exactly-once。ATC 2026 批判的是「资源够不够」，此后必须回答「**换了载体之后哪些语义还成立**」。
6. **细粒度可观测性与多任务硬隔离**：[[Resi-DINC-ATC26]] 当前仅以 500 ms 周期采样单锚点字节计数来监测吞吐级 SLA，尚未覆盖包级时延、抖动等细粒度指标；而在高度紧张的单机多租户环境中，如何为并发遥测与核心转发建立严格且可预测的硬件资源隔离与跨代硬件（Tofino1/Tofino2/新代可编程 ASIC）自动缩放抽象，仍需进一步研究。
