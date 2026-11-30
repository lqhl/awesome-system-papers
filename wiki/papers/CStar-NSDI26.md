---
type: paper
title: "CStar Gateway：为异构 NFV 增强公有云基础设施"
full_title: "CStar Gateway: Augmenting Public Cloud Infrastructure for Heterogeneous Network Function Virtualization"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-li-haonan.pdf]]"
source_md: "[[nsdi2026-li-haonan.md]]"
tags: [nfv, cloud-network, programmable-switch, fpga-offload, multi-tenancy]
updated: 2026-11-30
---

# CStar Gateway：为异构 NFV 增强公有云基础设施

> **原题**：CStar Gateway: Augmenting Public Cloud Infrastructure for Heterogeneous Network Function Virtualization

## 核心问题与洞察

公有云做 NFV 的自然路径是复用既有基础设施：阿里云 CStar 用普通租户 VM 承载 NF，NF VM 与租户 VM 共处同一个 vSwitch、可以自由迁移（§1、§2）。但租户 VM 是**网络端点**，NF VM 是**被多租户共享的中间转发节点**，两者的资源画像完全不同。论文把由此产生的错配归纳为五条，每条都有生产数据（§3）：

1. **vNIC 耗尽（§3 Mismatch 1，图 4、图 5）**：3 个 AZ 里 NF VM 平均占用 **97 个 vNIC**，租户 VM 只有 2 个。VPC NAT 因为要给每个租户需求绑一个 vNIC 维持隔离，很早就撞到配额（单 VM 上限 400），而 CPU/内存/IO 全部空闲。vNIC 稀缺不是硬件做不到，而是经济性设计：SmartNIC 上实现的每个 vNIC 都吃存储与带宽，单服务器 vSwitch 约只能支撑 4K 个 vNIC，给 NF 多分配就直接降低租户 VM 密度。
2. **session 耗尽（§3 Mismatch 2，图 6、图 7）**：LB NF VM 服务的微服务与 IoT 场景会在数秒内产生超百万并发短流，vSwitch session 表打满后新流直接丢，即便 CPU/IO 大量空闲；4 台一组的 LB 里两台已经 100% 占用。
3. **I/O 先饱和而 CPU 闲置（§3 Mismatch 3，图 8）**：Transit Router（TR）是无状态三层转发，实测 IO 接近打满时 CPU 只有 **6%**。VM 的定价把 CPU/内存/IO 绑在一起，为 IO 扩容等于为闲置 CPU 付费。
4. **大象流打爆单核（§3 Mismatch 4，图 9）**：RSS 把持久大象流钉在一个核上，同核上的其他流一起丢包；而 vNIC 的 metering 是聚合级限速，管不住单流。
5. **弹性比租户 VM 复杂得多（§3 Mismatch 5）**：NF 藏在服务 IP 后面，扩缩容要靠 vSwitch 上的一致性哈希减少状态迁移，CPU/内存开销大；且控制器要向上百个分布式租户侧 vSwitch 推规则，一次扩缩容约 **10 s**。

**核心洞察**：这些都是「为一个不匹配的抽象层付税」。与其改 vSwitch 或自研 VM 类型，不如在租户 VM 与 NF VM 之间插一个**无状态可编程网关**，把 vSwitch 原来替 NF 承担的三件事搬走——多租户配置区分（用隧道头里的标识替代 vNIC）、session 聚合（用隧道把多流折叠成一条）、以及弹性哈希（集中到网关做）。

## 核心设计

- **用 GENEVE 里的 fake vNIC ID 替代物理 vNIC（§4.1，图 10）**：网关把 `(tenant VNI, Service IP)` 映射成一个 **fake vNIC ID**（24 bit，放在 GENEVE 的 TLV option 里，外层再套 VXLAN），NF VM 收到后据此索引原本挂在 vNIC 上的 ACL 与限速配置。于是每个 NF VM 只需 **1 个** vNIC 就能服务全部租户需求（原方案要 3 个），vNIC 配额彻底不再是瓶颈；实测单个 VPC NAT NF VM 能服务到 7K 个租户需求。
- **session 聚合（§4.1，图 11）**：所有发往同一 NF VM 的流量都收敛到一条隧道，NF VM 侧 vSwitch 只用「CStar 系统 VNI + GENEVE 五元组」建一条 session。三条不同租户的流只占一个槽位。NF VM 内部则用 `(fake vNIC ID + inner 5-tuple)` 建自己的 session 表，复用 vSwitch 的 fast/slow path 结构，把整个 session 生成与存储的负担从 vSwitch 挪进 VM。
- **ACL 与 metering 搬进 NF VM（§5.1，图 13）**：metering 放在 fast path 最前面，按 fake vNIC ID 预分配漏桶、建 `ID → 桶指针` 快表；ACL 放在 slow path（新流）且先于 NF 逻辑，每个租户一棵 trie，O(k) 前缀匹配。开销被量化：ACL 在高建流速率下把 CPU 从 20% 推到 22–24%，metering 给所有流加约 10% 的稳定基线；内存只多用几 GB（NF VM 的 DPDK hugepage 本来就大量闲置）。
- **FPGA NF 承接 IO 密集与大象流（§4.2，§5.3，图 12、15）**：TR 流量按 `(Service IP, Tenant VNI)` 静态判定后直接送 FPGA；大象流由 NF VM 的逐流计数发现（两级哈希桶先定位桶再定位流），网关把后续包改投 FPGA，并把该流的 session entry 从 VM 迁到 FPGA 以保证状态连续与功能等价，FPGA 再通过控制面把逐流统计回传原 VM 用于计费。session entry 用「所有 NF 动作的并集」编码（enable bit + operand），单条 2 KB；单机 4 张 FM8 卡合并成一个 800 Gbps 逻辑实例，session 表放 DDR、元数据放 BRAM。
- **弹性集中到网关（§4.3）**：租户侧 vSwitch 不再做 ECMP，全部转给网关；网关按 fake vNIC ID 定位 NF VM 组，再做 Maglev 一致性哈希选实例。扩缩容时控制器只改网关里几张集中表，不必向数百个 vSwitch 分发。网关本体是纯表驱动的无状态数据面（表 1 列了 5 张 M/A 表），在 Tofino 上用扁平寄存器数组实现 Maglev（262144 槽 = 256 组 × 1024），总表占用 <20 MB、不到单 pipeline 内存的 20%，四个 pipeline 可并行不折叠。

## 关键证据

**部署形态（§6.1）**：按 AZ 粒度部署，每 AZ 一个 800 Gbps 的 NF FPGA 实例 + 两台 Tofino 网关（active-active，共享 VIP，底层 ECMP 分担），已稳定运行近两年。

- **单 VM 容量（图 17、图 18）**：三 AZ 上每 NF VM 服务的租户需求数分别提升 **11×、11×、5×**（差异来自各 AZ 的 NF VM 类型构成）。单台 L4-LB NF VM 的并发流在部署前被 vSwitch session 表压在约 **15M**，部署后升到 **40M+**，且此时瓶颈已经变成 VM 自身的带宽/内存/CPU——**没有改 VM 规格、没有换硬件**。
- **弹性（图 19）**：4→8 台扩缩容从约 **11 s** 降到 **<2 s**（5×）。
- **网关引入的延迟（图 20）**：端到端从租户 VM 到 VPC NAT NF VM 全程 >290 µs，其中网关处理 **<1.2 µs**，占比不到 0.4%。
- **混合数据面（图 21–23）**：FPGA 的单包 fast-path 延迟比 VM 稳定快 ≥2.5 µs；一周遥测里单 AZ FPGA 流量峰值超 200 Gbps，但 800 Gbps 实例利用率 <25%；单台网关峰值 <250 Gbps（不到其多 Tbps 容量的 10%）；由 FPGA 全额承载的 TR 流量约占全部 NF 流量的 **50%**。
- **吞吐不变量对比（图 24、图 25）**：同为 8 台 VM 的 VPC NAT 组从 <0.7 Gbps 提到 **3.5 Gbps（5×）**；4 台 VM 的 L4-LB 组从 ≤3.0 Gbps 提到 **17.5 Gbps（近 6×）**。
- **资源与成本（图 26–28，表 2）**：三 AZ 的 NF VM 平均 I/O 与 CPU 利用率都提升 **≥5×**，内存只增 **<4.3%**；NF VM 数量从 92/124/127 降到 **18/7/11**，计入网关自身成本后三 AZ 支出分别下降 **71.91%、88.57%、85.69%**。

## 隐含假设与批判性分析

1. **成本口径是厂商内部账，不是可复现的单位经济学。** 71.91%–88.57% 的降幅来自内部采购价与 AZ 实际配比（表 2 的 VM 台数），论文没有给出「每 100 Gbps 的网关成本 vs VM 成本」这类可比指标，也没有把 FPGA 实例的资本开支单独摊到 TR 流量上。换个云或换个流量构成，这个数字完全可能不成立。
2. **ACL 搬进 NF VM 是一次安全边界的位移，而论证只有一句「CSP 是可信基础设施实体」。** §4.1 说 NF VM 由云厂商独占管理，所以把租户 ACL 搬进去不破坏隔离。这在阿里云的信任模型下成立，但它意味着网关不再按租户做策略——策略执行点从「平台管控的 vSwitch」变成「跑在租户共享宿主上的软件」。文中未讨论 NF VM 镜像被篡改、或 NF 代码有漏洞时的横向量级影响。
3. **共享 vNIC 的入向限速漏洞是作者自己踩过的坑，且修补方案不可扩展。** §7 承认上线后出现过单一租户打满聚合 vNIC、饿死其他租户的故障；补救是网关按 fake vNIC ID 做漏桶，但「每个 ID 一个漏桶」会吃光 Tofino 寄存器，作者自己写下「不可扩展」，只能留作未来工作。也就是说聚合带来的隔离退化问题**尚未真正解决**，只是被资源余量挡住了。
4. **另一处被自己记录的性能退化：GENEVE 封装后 vSwitch 的 RSS 全落到同一个核。** §7 记载部署后单核热点事件变多，根因是解封装后按统一的外层五元组做 RSS；补救是随机化 GENEVE 的 UDP 源端口。这暴露出「把所有流折叠成一条隧道」在数据面负载均衡上的副作用——聚合的代价会出现在它没打算影响的层。
5. **CPU 余量是全部收益的前提。** ACL 增加 10–20%、metering +10% 的开销之所以「无感」，是因为 NF VM 之前被 vNIC/session 卡住、CPU 长期低位（§5.1）。一旦某类 NF 本身已接近 CPU 饱和，这套迁移就是纯增本；论文没有给出「NF VM CPU 利用率超过多少时该方案失效」的门槛。
6. **FPGA 的弹性缺口被绕开而不是解决。** 逻辑是「FPGA 处理大象流与 TR，其余交给弹性 VM」，但大象流是按生命周期中段识别的（前几个包已在 VM 上处理），且迁到 FPGA 后沿用「流开始时的应用策略」。若策略在中途变更或大象流并不短（文中称 90% 的大象流 <10 s），这条路径会与 VM 侧行为分叉。
7. **单厂商、单代际、无对照组。** 全部结论来自阿里云一套已上线系统，没有与 Azure 的 SmartNIC 共享资源池、Google Andromeda 的「每租户独占 VM」做同条件对比（§8 只做定性区分）。「5× 利用率」衡量的是「拆掉自建瓶颈后能跑多满」，不是「比别家架构好多少」。

## 关联脉络

- **NFV 三大家族的折中位置（§8）**：硬件中间盒（性能好、无弹性）→ SmartNIC/DPU 内联（Azure 路线，弹性差、易资源闲置）→ 纯软件 VM（Andromeda 路线，每租户独占 VM，不支持多租户共享同一 NF VM）。CStar Gateway 的定位是「保持 VM 的可迁移与可弹性，同时用可编程交换机把它最不擅长的两件事（大表查找 + 无状态哈希）拿回来」。
- **与同批的交换机卸载工作同构**：[[Janus-NSDI26]] 在互联网 peering 边缘把主机服务器承担的路由搬回可编程交换机以降本，CStar 则是在 NFV 场景把 vSwitch 承担的租户区分与 session 搬进 NF VM、把 IO 密集流搬进 FPGA——两者都是「按资源画像重新分配职责」，只是搬运方向相反。[[DashSmartSwitch-NSDI26]] 用 uni-box SmartSwitch 替换膨胀的 DPU 池，是同一族「用交换机收敛加速器碎片」的做法；[[ZOC-NSDI26]] 的虚拟 SmartNIC 则处理另一端的抽象问题——怎么把通用服务器变成云物理机。
- **技术族归属**：隧道头携带租户元数据 + 集中式一致性哈希，属于 [[Programmable-Data-Plane]] 里「把控制信息放进包头、把决策留在一个点上」的经典范式；实现落点是 [[P4]] + [[Intel-Tofino]]，与 [[HybridMesh-NSDI26]] 的软硬协同入口网关卸载可直接对照。
- **可复用的判据**：本文最有迁移价值的一句是 §7 末尾的「木桶效应」——不改 VM 规格，只消除最短的那块板，容量就由次短的板决定。这个判据可直接用来诊断 [[Serverless-Computing]] 里函数容器的并发上限、[[Disaggregated-Serving]] 里 KV 传输的瓶颈定位，以及 [[Cloud-Production-Operations]] 中「资源在配额而非容量上耗尽」的一类故障。
