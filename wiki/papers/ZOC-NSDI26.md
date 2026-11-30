---
type: paper
title: "ZOC：把通用服务器变成云物理机的弹性虚拟 SmartNIC"
full_title: "ZOC: Elastic and Cost-Efficient Virtual SmartNIC Architecture for Cloud Physical Machines"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-guan-naixuan.pdf]]"
source_md: "[[nsdi2026-guan-naixuan.md]]"
tags: [smartnic, dpu, io-virtualization, service-vm, bare-metal-cloud]
updated: 2026-11-30
---

# ZOC：把通用服务器变成云物理机的弹性虚拟 SmartNIC

> **原题**：ZOC: Elastic and Cost-Efficient Virtual SmartNIC Architecture for Cloud Physical Machines

## 核心问题与洞察

DPU 让「云物理机」成为可能：I/O 卸载到 DPU，主机上既可直接跑裸金属负载，也可切出 VM，主机侧只看得到标准 PCI 功能（PF/VF），underlay 网络对 guest 完全透明（§2.3，图 1）。但论文用三条生产事实说明**只靠 DPU 走不通**（§3.1）：

1. **机队异构**：存量通用服务器改装 DPU 不只是买卡的钱，还要换机架电源、升级 ToR 交换与路由，旧平台还有兼容性问题；私有云里客户自购服务器，据某大 CSP 运营数据，**新采购计算节点中超过 50% 不含 DPU**，于是公有云的 DPU 软件栈无法复用到私有云，运维割裂。
2. **资源不弹性**：DPU 的 CPU、DRAM、FPGA/ASIC 都是固定的。为峰值预留的后果是在某生产集群里，**超过 99% 的时间 DPU 的 I/O 处理能力利用率低于 33%**（§3.1，引 [25]）。
3. **慢路径成为硬顶**：快路径有加速器，但状态迁移、异常处理、每个块 I/O 的服务头/RPC 元数据/拥塞控制仍要走 DPU 的通用处理器。BlueField-3 最多 **16 个 ARM 核 + 32 GB DRAM**，这就是慢路径的物理上限。

**核心洞察**：把「虚拟 SmartNIC」做成一个**专用 service VM**——里面是一张直通网卡 + 从主机动态划拨的 CPU/内存，与主机 OS 完全隔离。这样同时拿到三件事：DPU 上的 IaaS 软件栈可以原样复用（运维一致）、资源可从主机几百核/数 TB 的池子里按需热插拔（弹性）、慢路径可以水平扩展到远超 DPU SoC 的算力。

这个选择也是对 prior art 的直接反驳（§3.2）：用户态 vDPA 方案 vDUSE 能在裸金属主机上暴露 virtio 设备，但 (i) 与主机 OS 耦合，IaaS 层需要厂商可控内核、PaaS 层需要内核自由度，二者会打架；(ii) 同一 OS 里同时跑 underlay 与 VPC overlay，网络配置易错且有安全风险；(iii) 只能做 virtio，做不了 NVMe 的多路径、共享盘、原子写等云盘特性。

真正的难点是一个**语义缺口**：service VM 在另一个执行域里，怎么把寄存器访问、DMA 数据面和中断这三件设备必备能力高效投影到主机或租户 VM。ZOC 用 I/O Proxy / Virtual Bus / I/O Link 三个部件填补（§4.1，图 3）。

## 核心设计

### 1. Service VM 与两种运行模式（§4.2）
service VM 是主机 hypervisor（QEMU + KVM）拉起的标准 VM，但用**独立的 KVM 实例**隔离其生命周期与软件栈。规模可在 2 vCPU/8 GB 到 16 vCPU/64 GB 之间配置，并支持运行期 CPU/内存热插拔。
- **性能模式**：vCPU 绑核（vCPU pinning），保证 I/O 确定性。
- **零成本模式**：vCPU 调度到被托管负载的空闲核上，用连续调度消除执行间隙；无空闲核时对忙核做轮转抢占。
- **混合模式**：一部分 vCPU 绑核、一部分走零成本。

### 2. 跨域设备抽象（§4.3，图 4）
- **I/O Proxy**（service VM 内）：一个只模拟必要设备的定制 QEMU 实例，提供 NVMe、virtio-blk、virtio-net，通过标准 vhost-user 协议与存储/网络栈对接。
- **Virtual Bus**（主机内核模块）：注册自定义 MMIO 总线，遵循 Linux Bus-Device-Driver 模型。为 NVMe 实现 `nvme_ctrl` 与 `blk_mq_ops`、为 virtio 实现 `virtio_config_ops`、并注册 `vfio_device_ops` 让设备能被 VFIO 透传给租户 VM。
- **I/O Link**：转发控制面 MMIO（共享内存 ring buffer + 异步通知），承载数据面 DMA 与中断。

这样一来，同一批虚拟设备既可以被主机原生驱动直接 probe（服务裸金属负载与容器），也可以被 VFIO 认领后直通给 VM——这正是 DPU 节点「一套抽象两种服务模型」的复刻。

### 3. DMA：二维页表（§4.4，图 5）
用硬件 `L0` 页表（Intel EPT / AMD NPT）把**整个主机物理地址空间**映射进 service VM 的 GPA，映射位置带一个**固定的保留偏移（如 1 TB）**，于是 HPA X 恒等于 GPA X + offset，地址转换是常量的。对分配给主机的设备，再把这段空间经 guest 页表（`L1`）映射进用户态数据面，数据面可直接用 I/O 虚拟地址发起 DMA。设备改派给 VM 时，Virtual Bus 取到该 VM 的内存布局，I/O Link 为其建立独立 I/O 地址空间并复用 `L0` 完成解析——多个虚拟设备可共享同一地址空间以省元数据。

### 4. 中断：ICR 直通 + Posted Interrupt（§4.5）
朴素做法用 hypercall 跨域通知，但每次触发都要付 VM Exit。ZOC 把**物理中断命令寄存器（ICR）映射进 service VM**，写该寄存器即触发主机上的一个特殊 IPI，走预注册处理器，**无反向前 VM Exit**；对支持 Intel Posted Interrupt 的平台，再映射租户 VM 的虚拟中断控制器，用 `POSTED_INTR` 完成接收侧注入，两侧都不产生 VM Exit。

### 5. 可维护性与热升级（§5.1，表 2）
用户态组件用保状态进程替换；内核态组件用**双层结构 + RCU 式指针原子切换**（wrapper 层 + 可替换实现层）。停机时间：内核部分 **0**，I/O Proxy **10 ms 量级**（随设备数增长，只影响控制面），整个 service VM **50 ms**（同时影响控制面与数据面）。这正是论文对「DPU 固件打补丁要冷重启」的对位批评（§6.5）。

## 关键证据

平台（§6）：双路 Xeon Platinum 8369B（128 逻辑核，3.5 GHz turbo）+ 1 TB DRAM，直通 Mellanox ConnectX-5（双口 25 GbE），服务 VM 与主机均跑 Linux 5.10。对手是 **BlueField-3 P-Series**（16× Arm Cortex-A78AE + 32 GB DRAM + ConnectX-7 双口 200 GbE），用官方 DOCA SDK。

- **成本模型（§6.1.1）**：BF3 比基础网卡贵约 **USD 2,500**，作者按 RISC-V 核与 RegEx/加密/压缩 look-aside 加速器未被自身负载用上而乘 **0.6 的保守折价系数**，得有效增量成本 **USD 1,500**；ZOC 按每逻辑核 USD 95、每 GB 内存 USD 4 计，控制面 2c4g 合计 USD 206，由网络与存储各摊销 **USD 103**。
- **网络（图 6a）**：BF3 用 eSwitch 加速的 fast path 上限约 **22 Mpps**（按半资源 USD 750 归一化为 1.0×）；ZOC 在 4c8g 给 **6 Mpps**，成本 USD 515，约为 BF3 的 **69%**。ZOC 成本更优的区间一直延伸到目标吞吐约 **9.5 Mpps**，之后 DPU 加速更划算。这是全文最重要的收益边界。
- **存储（图 6b）**：BF3 上限约 **0.5 M IOPS**（被 ARM 通用核的慢路径掐住）；ZOC 4c8g 达 **0.55 M IOPS** 且成本低于 70%，8c16g 超 **1.06 M IOPS**，是 BF3 的两倍以上。带宽口径下 4c8g 给 **38 Gbps** 网络或 **4 GB/s** 盘带宽，而 BF3 是双口 200 GbE 线速。
- **Nginx（图 6c，wrk）**：BF3 峰值约 **4 M QPS**；ZOC 8c16g 达其约 **75%**，低于 2 M QPS 的需求用 4c8g 更省。
- **慢路径（图 8）**：CPS 上 BF3 上限 **0.2 M**，ZOC 16c8g 达 **0.72 M（3.6×）**；最大并发连接 BF3 受片上内存限为 **4 M**，ZOC 拨 32 GB 主机内存后达 **16 M**。
- **零成本模式的最坏情况（图 7）**：4 个零成本 vCPU 调度在 96 个被合成负载占满的物理核上，**150 µs** 时间片下控制面达基线 **82%**、存储数据面仅约 **60%**（受核迁移与 cache 抖动影响）；时间片加长到 300 µs 收益有限；但主负载的**毫秒级抖动概率低于 10^-7**（一千万次网关 ping 采样）。按「允许 3% CPU 开销」折算，128 核主机约可安全分配 4 个零成本 vCPU（§5.3）。
- **虚拟化开销（表 1）**：即使极限负载，峰值网络 PPS 保留 **98%**、峰值存储 IOPS 保留 **96.5%**。

## 隐含假设与批判性分析

1. **成本对比是列表价加上一个人为折价系数**：USD 95/核、USD 4/GB 是建议零售价，DPU 的 0.6 折价系数更是作者自定的口径（§6.1.2）。更关键的是，§3.1 自己指出改装 DPU 要**换机架电源、升级 ToR**，但这些成本没有进入对照，而 ZOC 的成本只算了 CPU 与内存，**没算它从主机里拿走的那部分算力本可以卖出去的机会成本**——在售罄的机队里，4c8g 的机会成本远高于 USD 515。
2. **对比对象是严重非对称的两张网卡**：BF3 是 ConnectX-7 双口 200 GbE，ZOC 是 ConnectX-5 双口 25 GbE。20 Mpps 与 6 Mpps 的差距里有多少来自可编程加速、多少来自端口速率与 PCIe 代数，论文没有拆开；带宽结论（BF3 线速 200 GbE vs ZOC 38 Gbps）更是直接由网卡型号决定，与架构优劣关系不大。
3. **零成本模式的干扰评估口径偏弱**：只用「毫秒级抖动概率」这一个指标，且基线是合成 CPU 负载 + ping 采样（图 7）。共享 LLC、内存带宽、PCIe 争抢带来的**微秒级尾延迟抬升**完全没有测；对 Redis 一类 ping-pong 服务，毫秒级阈值基本测不到伤害。而「3% CPU 开销」这条运维规则本身也是在合成负载下反推的。
4. **完全没测 I/O 延迟**：全部指标是 PPS、IOPS、带宽、CPS、连接数，没有一个 p50/p99 I/O 延迟数字。架构上 ZOC 比 DPU 多了一整个 service VM 与一次跨域中断投递，云盘延迟敏感业务（数据库、分布式文件系统）最关心的恰恰是这条路径的固定开销。表 1 只给了吞吐保留率，不能替代延迟数据。
5. **`L0` 页表把整个 HPA 映射进 service VM 是巨大的信任集中**：§5.2 只排除了内核 text/data 与 reserved 区域，也就是说**任何租户 VM 的内存对 service VM 都是可读写的**。论文承认 service VM 属于 root of trust（§8），缓解手段只有对 Virtual Bus 的 MMIO 频率限流，以及「可以用 TDX 进一步加强」的表述——而 confidential computing 在这里没有任何实测。同批的 [[VM-Isolation-and-Introspection]] 类工作表明，这种「全物理内存可见」的组件一旦被攻破，隔离承诺即刻归零。
6. **高可用被回避了**：§7 明确说 service VM 引入新的故障点（独立 OS），但除了「可热升级、能及时打补丁」，没有给出 service VM 崩溃/重启对已分配设备与在跑 I/O 的影响，也没有主备或快速重启的设计。对一个承载裸金属主机全部 I/O 的组件，这是部署上最直接的问题。
7. **VM 热迁移只有实现描述、没有评估**：§5.2 说支持带虚拟 I/O 设备的迁移、且按 per-domain I/O 地址空间而非 per-device 做脏页跟踪，但全文没有迁移停机时间或迭代收敛的数据。在 DPU 场景下迁移能力是卖点之一，这里只是「声称支持」。
8. **弹性是「向上」的**：论文展示了从 1c2g 扩到 16c32g 的吞吐曲线，但没有测**缩容**时在跑的 I/O 会怎样（热拔 CPU/内存对进行中的 DMA 与队列的影响），也没有测同一主机上多个 service VM 并存时的相互争抢。

## 关联脉络

- **SmartNIC/DPU 卸载谱系**：AWS Nitro、Azure Boost、阿里 CIPU、Intel IPU、AMD Pensando、NVIDIA BlueField。这些工作的共同问题是「卸载什么、怎么卸载得快」；ZOC 换了个问题：**在没有 DPU 的机器上如何得到 DPU 的用户体验**，以及**DPU 的固定资源形态本身是否合理**。
- **service VM 的血统**：Xen 的 Domain 0 是这个模式的原型，但它不是为「与可售卖的裸金属主机共存」设计的；后续有用独立 service VM 跑 NFV、IDS 的工作（§9）。ZOC 的增量在于把 service VM 做成**可弹性伸缩、可热升级、且能向主机暴露 NVMe** 的 I/O 加速平台。
- **直接的竞争对手是 vDUSE**：同样用软件数据面把设备暴露给裸金属主机，但 ZOC 靠「独立 OS 域 + NVMe 支持 + 不绑定 virtio 框架」把自己和它区分开（§3.2）。这篇论文的可信度很大程度上取决于这个定性论证，因为**全文没有与 vDUSE 的任何量化对比**。
- **与同批工作的关系**：[[Bifrost-NSDI26]] 把多路径可靠传输逻辑放进 CIPU 这样的专用 SmartNIC；ZOC 恰好是它的镜像命题——当机器上只有普通网卡时，用主机 CPU 顶替 SmartNIC 的算力。两者的共同前提是「虚拟化层是 I/O 语义的正确落点」，分歧是那块算力来自专用 SoC 还是主机。[[Harp-NSDI26]] 讨论 VPC 的故障检测与重路由，处在 ZOC 暴露的 virtio-net 之下。
- **上游组件**：[[QEMU]] + KVM 提供 service VM 与 VFIO 通道，vhost-user 是数据面对接协议，[[Firecracker]] 一类轻量 VM 是「主机侧同时跑裸金属与微 VM」这一部署模型的另一条实现路径。
- **技术族归属**：跨域 MMIO/DMA/中断投影属于 [[VM-Isolation-and-Introspection]] 的经典题目，`L0`+`L1` 二维页表是 [[RDMA]] 与 [[CXL]] 内存共享里同构的地址转换技巧；「零成本模式抢占空闲核」与 serverless 平台的空闲资源收割（见 [[Serverless-Computing]]）是同一类资源复用思路，代价也同样体现在尾延迟上。
- **可复用的判据**：本文最有迁移价值的是「**固定资源形态的加速器，在利用率长期低于 1/3 时应该被弹性资源替代**」——这条判据可直接用来质疑任何「为峰值预留专用硬件」的设计，也可反向用于判断什么场景该保留硬件加速（本文自己承认：延迟/带宽关键路径、inline 加密仍然该用 DPU，§8）。
