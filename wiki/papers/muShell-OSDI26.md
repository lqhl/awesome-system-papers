---
type: paper
title: μShell：把微内核原则搬进 FPGA shell，用 IPC 串起可复用硬件模块
full_title: "μShell: A Microkernel-based FPGA Shell Architecture"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-chen-jiyang.pdf]]"
source_md: "[[osdi26-chen-jiyang.md]]"
tags: [fpga, microkernel, capability, partial-reconfiguration, accelerator-composition]
updated: 2026-11-30
---

# μShell：把微内核原则搬进 FPGA shell，用 IPC 串起可复用硬件模块

> **原题**：μShell: A Microkernel-based FPGA Shell Architecture

> 注：原始 PDF 中系统名被替换为占位符 `??Shell`，实际为 **μShell**；开源仓库为 `TUM-DSE/microShell`。

## 核心问题与洞察

云端 FPGAs 的既定架构是"静态 shell（管 I/O 与公共服务）+ 动态区（放用户逻辑）"，而当前最先进的学术 shell（Coyote v2、AmorphOS 等）用部分重配置（PR）把动态区切成多个 vFPGA 做空间共享。**但它们的共同前提是"应用是单体加速器"——一个应用独占一整个 vFPGA**（§2.1）。作者用两组实证说明这个前提与真实负载冲突：

- **模块性**（图 1、表 1）：大数据分析、网络、XR、自动驾驶、可穿戴、安全、语音等 8 个领域的真实应用，本质上都是多个独立任务的组合，每个任务可以落在 CPU 核、ASIC 或 FPGA 逻辑上。
- **可组合性**（图 2）：对 Vitis Vision 库的 HLS 应用做函数调用重叠分析，**最多 93%** 的应用对共享库函数，**>20%** 的应用对相关性 >0.5。也就是说，重复实例化同一套模块是普遍的浪费。
- **直连的价值**（图 3）：模块间走直接数据通路而非 CPU 驱动同步，可带来最高 **2.63×**（§1）/ **3.7×**（§2.2 与图 3 的表述）的收益——这解释了为什么现有 shell 宁愿把模块静态焊成一个单体加速器：性能最优，但代价是模块化与可组合性。

由此推出五条具体病灶，每条都有数字（§2.3）：
1. **灵活性**：改一个子模块要重综合整个加速器；
2. **可扩展性**：逻辑尺寸被单个 vFPGA 容量锁死——Coyote v2 在 U280 上开 8 个 vFPGA 时，每个 vFPGA 只剩 U280 容量的 **10.8%–12.5%**（图 4）；
3. **资源效率**：单体设计必然复制可共享模块——在四个 Vitis Vision 应用里，**共享部分最多占应用总资源用量的 80%**（图 5）；
4. **调度开销**：任务切换要重配整块逻辑，量级是数百毫秒（实测 Coyote 的 PR 约 **58 ms**）；只有"两个应用用的加速器完全相同"时才能躲开（图 6 显示只重配非共享部分可把开销压下来）；
5. **可编程性**：现有 API 对跨 vFPGA 的动态 I/O 支持很弱（表 2：HLS 编译器类方案只会造单体加速器；OpenCL pipes/XRT 支持动态 I/O 切换但不跨 vFPGA；Coyote 能跨 vFPGA 但通路是 shell 的静态函数）。

**核心洞察**：微内核把"应用 = 一组进程 + IPC"这一模型套到 FPGA 上，就是"**加速器 = 一组可共享、可组合的硬件模块 + 硬件级 IPC**"。于是：模块各自占一个 vFPGA、按需动态串联，隔离由 capability 强制（§2.4）。这个映射之所以成立，是因为 FPGA 应用的主流形态本来就是**流水线式流数据流**（pipelined streaming dataflow），与微内核的"服务组合"结构同构。

## 核心设计

三个组件：μShell 硬件（§4.1）、μShell OS（§4.2）、μShell API（§4.3）。

### 1. 硬件：CEU + 数据互连（§4.1，图 8–9）
- 公共部分沿用 shell 惯例：PCIe bridge IP（控制走 AXI4-Lite、数据走 AXI4-Stream）、PR 控制器（经 ICAP 重配某个 vFPGA 而不打断其它）、DMA 请求调度器（轮转）。
- **数据互连**是中央交换：对所有源/目的保持**静态连接**，但实际路由由随数据流携带的 **route ID** 动态决定，因此不需要重编 shell 就能改拓扑；同源/同目的的多条流互不干扰，发往同一 vFPGA 的流按轮转仲裁。
- **CEU（Capability Enforcement Unit）**每 vFPGA 一个，放在**静态区**（这样 PR 无法篡改它），内部三门网关：
  - **send gateway**：从用户逻辑收 port ID，检查对应 send endpoint 是否存在，构造含 port ID + 发送方/接收方 vFPGA ID 的 route ID；
  - **receive gateway**：用 route ID 反查发送方 vFPGA，验证自己是否持有对应 capability，再按 port ID 把数据投给用户逻辑端口；
  - **memory gateway**：校验 memory capability 是否覆盖该地址范围，通过后才发 DMA。
  - **失败处理**：丢弃请求并向 μShell OS 发中断；同时**把入向流排空**以避免挂死或数据泄漏——这一点对"部分模块被拒绝时流水线不卡住"很关键。
- **I/O wrapper**（MUX/DEMUX + 位宽转换）让用户逻辑**无需任何修改**就能部署到 μShell 上。

### 2. OS：把微内核四件套改写为硬件语义（§4.2）
- **Capability**：不可伪造的令牌，分 object capability（授权访问某用户逻辑实例与通信端点）与 memory capability（限定地址范围 + 读/写权限）。CCM（capability control module）为每个应用建独立 capability space，支持 create / delegate / revoke，用**树结构**保证子 capability 权限永不大于父（防提权），引用计数归零即安全退役。语义上比 CPU 微内核更进一步：capability 在这里定义的是**硬件任务之间、任务与内存缓冲之间的严格数据流方向**（图 10 的例子：任务 1 要有任务 2 的写 capability，任务 2 要有任务 1 的读 capability）。
- **地址空间**：为**硬件任务**而非 CPU 进程维护虚拟地址空间。每个应用有独立 MMU + TLB，不共享页表；由于 μShell 保证应用在执行期间独占其 vFPGA，TLB 操作天然本地化，不会波及他人。
- **任务/线程**：这里的"任务"需要 PR 装载 bitstream。两个硬约束：(a) vFPGA **不可互换**，现有 PR 工具链要求每个 (逻辑, vFPGA) 对都有一份专用 bitstream——μShell 的应对是**要求开发者为每个逻辑提供多份 bitstream**，OS 用 bitstream registry 按唯一 ID 选配；(b) 重配是数百毫秒级，因此 **dataflow task scheduler**（算法 1）采用非抢占策略，按"请求的逻辑与**已烧录在 vFPGA 上的逻辑的重叠度**最大"来选应用（L9-11），并对等待超阈值者做**优先级提升**防饥饿（L19-22）。
- **IPC**：硬件 IPC 与 CPU IPC 的根本差异在于它是**非阻塞的直连流式传输**（AXI4-Stream），全程并行、无中断；代价是缺乏上下文切换机制，因此**通道必须在整段执行前建立好**。IPC 模块负责重配 vFPGA、配置 CEU 端点与 MMU 页表、发起 DMA；一旦建立，**任务间通信不再经过 μShell OS**（这是零开销的关键）。

### 3. API：只描述数据流图（§4.3，表 3，Lst. 1）
`create_task()` / `create_buffer()` 造节点，`dataflow()` + `connect()` 造边，`execute()` 提交。边创建自动触发 capability 委派（如把输入缓冲的读 capability 委派给 SHA 任务），库计算每个连接所需的**最小** capability 集合，并向内核驱动发出请求。开发者完全不接触 capability、bitstream、MMU。

### 4. 组件共享的边界（重要且被明确限定）
μShell 目前只支持**无状态加速器**的跨应用共享，因为可靠复位硬件内部状态很难。有状态的模块可把状态放在片上 LUTRAM/BRAM；片外 HBM/DRAM 被当作数据缓冲（类似主机内存）而非应用私有持久状态。切换应用时 shell 只清两类应用上下文——**CEU 端点与 MMU 页表**——并依赖 HLS 提供的 reset pragma / 专用复位口来清残留状态（§4.1 "Component sharing"）。

## 关键证据

原型：**AMD Alveo U280**，宿主 EPYC 7413 @2.65 GHz，NixOS 23.0 / Linux 6.9，配置最多 **8 个 vFPGA**（与 SOTA shell 对齐）。实现方式是在 **Coyote v2** 上扩展：用 Xilinx AXI4-Stream Switch 做互连（16 对主从口，故支持**最多 15 个 vFPGA**），per-vFPGA CEU 建在静态区，CCM 实现为内核模块（capability 表 + MMIO 编程 CEU 寄存器），调度器实现在 Coyote 的用户态系统服务里。五个应用（表 4）：数字签名（SHA256+RSA）、安全存储（AES-CTR）、签名压缩（RLE+RSA）、音频处理（FFT）、语音识别（FFT+量化）；数据量 8 KiB / 256 KiB / 1 MiB，10 次平均（§5、§6）。

| 维度 | 结果 | 定位 |
|---|---|---|
| 端到端吞吐 | 平均比 Coyote v2 低 **3.3%**（音频 2.9%、语音 3.9%、数字签名 2.9%、安全存储 4.2%、签名压缩 2.8%）；标准差多数 **<3.4 MB/s**，最大 10.2 MB/s | §6.1，图 11 |
| 开销归因 | `μShell_mono`（同样跨 vFPGA 架构但部署单体加速器）与基线差 **±1.4%** 以内，证明**内存网关开销可忽略**；3.3% 主要来自 CEU 端点验证与跨 vFPGA 动态路由的额外延迟 | §6.1 |
| 调度（8/12/16 实例，每 20 ms 注入，3 个优先级随机分配） | 端到端延迟降 **24–35%**；平均响应时间降 **21–33%**；p95 尾延迟降 **28–39%**；**deadline miss 降 46–64%** | §6.2，图 12 |
| 重配次数 | μShell 稳定在 **5–7 次**且不随实例数增长；Coyote v2 为 **3–5×** 更多 | §6.2，图 12(b) |
| 部署开销 | 组件已就位时 μShell 只需更新缓冲分配与 capability（每次 object/memory 更新 **2–3 µs**），而 Coyote 单次 PR 约 **58 ms**——快 4 个数量级 | §6.3，图 13 |
| 可编程性 | 环复杂度降 **25.0–51.2%**；源码行数变化 **−2.0% 到 +23.4%**（API 多了组合调用） | §6.4，表 5 |
| 资源开销 | 3 个 vFPGA 时 CEU + 互连只占 **1.4% LUT、0.9% 寄存器**；8 个 vFPGA 时占总量 **6.6%**（CEU/MMU 线性增长，互连**近似二次**增长，因为要任何 vFPGA 都能与任何 vFPGA 建链） | §6.5，表 6 |

## 隐含假设与批判性分析

1. **"组件共享"被限定在无状态加速器，这恰好排除了最有价值的一类模块**。§4.1 明说只支持无状态共享，有状态模块靠 HLS reset 清残留。但真实流水线里的高价值模块往往有状态（FFT 的重排序缓冲、编解码器的上下文、ML 加速器的权重缓存）。而"共享"的收益证据全部来自 SHA256/RSA/RLE/FFT 这类**天然无状态或可重置**的库函数（表 4）。因此 93% 的模块重叠率（图 2）能否转化为实际共享还需打折：**重叠的是库函数，不一定是可以省下重配的无状态逻辑**。
2. **调度评测的 PR 是模拟出来的**。为了跑通对比，作者遇到"Coyote 声称支持 PR 但多 vFPGA 下因中断处理复杂无法启用"的问题，于是**预先实例化两份每个组件、只把四个当'活跃'，在需要时注入预先测得的重配延迟**（§6.2）。这让对比公平性可议：注入的 58 ms 是常量延迟，而真实 PR 的延迟会随 vFPGA 位置、bitstream 大小、ICAP 带宽争用而变（尤其当多个请求并发重配时）。更重要的是，**μShell 自己在这一组实验里也完全没做 PR**（"ideal case where all application components are already deployed"，§6.3），所以"重配次数少 3–5×"与"部署快 4 个数量级"都是**在没有真实重配成本模型下**得到的比较。
3. **vFPGA 不可互换是一个未被解决的架构性约束**。作者在 §8 承认：部署两个不同逻辑到两个 vFPGA 需要**四份** bitstream；原型采用**统一尺寸**的 vFPGA 划分来简化管理。这意味着 bitstream 存储量与 (逻辑数 × vFPGA 数) 成正比，随规模二次膨胀；论文把它推给"最近有工作解耦编译与物理放置"（引 [96,133]）作为未来工作，但在当前原型上，这条约束直接限制了"任意模块到任意 vFPGA"的调度自由度——而那正是组件感知调度的前提。
4. **互连的二次增长是规模化的隐性天花板**。§6.5 明确指出互连资源近似按 vFPGA 数**平方**增长，8 个 vFPGA 已占 6.6%；而 §5.1 说硬件只支持到 15 个 vFPGA。也就是说 μShell 的"可扩展性"论证（"可以串任意多个 vFPGA"）在资源上其实是一条陡峭曲线，论文没有给出 15 个 vFPGA 时的资源占比与可否布通（place & route）的结论。
5. **性能基线单一，且缺少与"非 PR 的动态组合"方案对比**。作者说明其它开源 FPGA 系统（AmorphOS、Nimblock 等）不支持同一硬件平台、移植工作量超出范围，因此只有 Coyote v2 一个基线（§6）。这使"3.3% 开销"这一核心数字缺少交叉验证；同时"直连可带来 3.7× 收益"（图 3）是**应用侧**的既有性质，而 μShell 的贡献是"在不牺牲模块化的前提下保住这个收益"——但论文的评测里没有给出"μShell 相对 CPU 驱动同步"的端到端对比，只有"μShell 相对单体 shell"的对比。
6. **隔离的安全论证缺少对抗实验**。capability 检查全在硬件（CEU 静态区）执行，方向正确；但失败路径只描述了"丢请求 + 排空 + 中断"，没有测**恶意模块**（例如伪造 route ID 尝试跨应用连接、用合法 capability 但越界偏移访问）能否在流不排空的情况下造成信息泄漏或 DoS。也没有报告能力检查对吞吐的影响随流数增长的曲线（只有总体 3.3%）。
7. **应用规模偏"kernel 级"**。作者自述"不包含完整端到端应用，只包含有代表性的 dataflow 组件"（§6.1）。五个应用都是 1–3 级流水线的小内核，这与"数千个模块、跨应用大规模共享"的目标场景差距明显。

## 关联脉络

- **基座与对比**：**Coyote v2**（直接扩展对象，也是唯一性能基线）、AmorphOS（PR + 分区）、Nimblock（overlay 虚拟化的细粒度共享）、Nyx（虚拟 FIFO 的数据流虚拟化）、DrawerPipe（组件共享但需重配整个 shell）、FOS/Harmonia（模块化 shell 但应用仍单体）、Rosebud（可动态配置直连 I/O，面向网络处理）、ReconOS / Hthreads（把硬件逻辑当 OS 线程）。
- **思想来源**：微内核谱系——Mach、seL4、[[Linux]] 之上的 L4 家族，尤其是 **M³**（其 DTU 与 μShell 的 CEU 功能相近，但 M³ 面向 NoC 众核、CEU 面向 FPGA 流式架构）；capability 系统（seL4、M³、CHERI 一系）。运行时链式加速器的另一支是 ASIC 侧工作（如 host-free 的加速器链、数据重构），μShell 的差异在于对象是**可重配的流式硬件**。
- **概念关联**：[[Serverless-Computing]] 的"模块化组合 + 按需装载"思想在 FPGA 上的对应物；[[Kata-Containers]] / [[Firecracker]] 一侧的隔离思路可类比其 capability 强制边界（均为"把信任边界压到最小、把检查放到硬件/特权层"）。
- **同期 OSDI'26 硬件/加速器侧**：[[TileLoom-OSDI26]]（面向空间数据流加速器的自动 dataflow 规划——与 μShell 的"模块级 dataflow 组合"恰好在不同抽象层解决同一类问题）、[[Nixie-OSDI26]]（消费级 GPU 的时间复用，与 vFPGA 的时间共享/重配开销问题同构）、[[Soi-WarpSpecialization-OSDI26]]（warp 专用化与软件流水，同样关心流水线各级负载均衡——μShell 则把均衡责任交给开发者，§4.2 末）。
