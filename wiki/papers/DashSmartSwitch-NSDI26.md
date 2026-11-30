---
type: paper
title: "SONiC DASH SmartSwitch：生产规模卸载云网络服务的软硬协同设计"
full_title: "Offloading Cloud Network Services at Production Scale with SONiC DASH SmartSwitch"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-wu-shaofeng.pdf]]"
source_md: "[[nsdi2026-wu-shaofeng.md]]"
tags: [network-offload, dash, sonic, dpu, programmable-switch, cloud-network]
updated: 2026-11-30
---

# SONiC DASH SmartSwitch：生产规模卸载云网络服务的软硬协同设计

> **原题**：Offloading Cloud Network Services at Production Scale with SONiC DASH SmartSwitch

## 核心问题与洞察

有状态云网络服务（VNET、负载均衡、NAT 网关、Private Link）在超大云上要同时满足吞吐、CPS 与数亿并发流。Azure 十年里换了四代卸载方案（表 1）：VFP（主机侧软件 vswitch）、AccelNet（每主机 FPGA）、Bluebird（ToR 可编程 NPU）、Sirius（把服务解耦到挂在 T1 上的 DPU 池）。每一代都解决了上一代的性能问题，又在别处留下新债。论文的价值不在新技术点，而在把这三笔债讲清楚（§2）：

1. **编程模型过于灵活会毁掉硬件加速**（Lesson I）。VFP 的单条规则支持任意条件列表，`<condition, action>` 空间无界，FPGA/ASIC 无法假设一个固定的小条件集去流水化，最终只能把快路径offload 出去、复杂规则留给主机 CPU，单核 CPS 只有 O(100K)，还挤占用户 VM 的核。反过来，改用厂商 SDK 能跑满线速，却把可移植性丢了。
2. **物理占地是硬约束**（Lesson II）。Sirius 一个 appliance 除了 2×6 DPU，还要额外 2 台 3RU 服务器（走线/供电/散热）与 2 台 1RU ToR 类交换机，且必须占一整机架。Azure 的计算 row 按 2k+1 机架预先设计且已排满，只能把 Sirius 塞到走道旁当「第 2k+2 个机架」——结果每个 zone 只能部署几十台，**绝大多数计算机架拿不到加速**（图 1a）。
3. **厂商中心的开发模型拖慢迭代**（Lesson III）。厂商 SDK 大版本 6–12 个月一发；文档即行为，且会漏（例：Private Link 里 ACL 检查要改包的 Region 字段，厂商文档没写清楚）；Tofino 停供直接影响 Bluebird 的后续支持。

**核心洞察**：三条债对应三个设计维度——编程模型、硬件模型、开发模型——必须一起改，只改一个会互相打架。于是三个答案分别是：**不可变但可配置的 DASH pipeline**（用「够用的灵活性」换线速）、**uni-box SmartSwitch**（把 DPU 塞进 T1 交换机本体，去掉所有辅助设备）、**以 P4 行为模型为社区契约**（用可执行规格替代自然语言文档 + 厂商 SDK）。作者明确写出取舍立场：immutable 而非 flexible 是**故意的**，因为「灵活度」在 L4 服务场景里是过度供给。

## 核心设计

### 1. DASH pipeline：不可变的 MAT 流水线（§4）
起点是 SONiC + SAI：SAI 只覆盖 L2/L3 无状态转发，缺 L4 有状态抽象，于是扩出一组新头文件，即 DASH（Disaggregated APIs for SONiC Hosts）。DASH pipeline 把服务表达为一条 **13 个 stage** 的 match-action 流水线（图 2），immutability 落在五个方面（§4.1）：stage **数量**固定、**拓扑**固定（顺序处理，可条件分支或丢弃）、**entry shape** 固定（字段数/位宽/来源/match 类型与 value 的动作参数都写死）、**动作**固定、只暴露一组**固定的 stage attribute** 供配置。举例：ConnTrack Lookup 的流表 key 只能是 `(VNI, ENI MAC, src IP, dst IP, src port, dst port, protocol)` 或其子集，子集通过 key mask `ENABLED_KEY` 关闭字段，且**表内所有 entry 必须同 shape**——这与 VFP 允许每层规则异构 shape 形成正面对比。

配套的四个组件：
- **Packet Parser**（§4.2）：不用 MAT，交给 ASIC 的可编程状态机；**最多两层封装**（underlay0 用于 VxLAN/NVGRE，underlay1 用于多一跳路由，如把 VM→Private Link 流量拉到 NSG 设备），以限制流水线延迟。
- **Slow Path Policy**（§4.3）：首包走慢路径推导动作并插入流表。为避免 VFP 式自定义策略难以硬件化，论文**预定义若干 pipeline profile**，每个 profile 按固定拓扑串起「IP 最长前缀匹配 + IP 精确匹配 + 端口范围匹配」三类 Matching Stage；图 2 展示的是 VNET-to-VNET 的 CA-PA 映射所用 profile。
- **Flow Actions**（§4.4）：VxLAN/NVGRE 封装、MAC/IP 改写、SNAT/DNAT、IPv4-IPv6 转换。关键约束是**动作彼此独立（修改字段不重叠）并由 Action Apply stage 集中执行**，前面各 stage 只往 metadata bus 发布动作、不碰包，从而支持并行执行降延迟，也避免中途改包导致的状态不一致。
- **服务落地**（表 2）：VNET-to-VNET、VNET Peering、Private Link、Load Balancer、NAT Gateway 五个服务被拆成各 stage 的 key 字段与动作组合；`{}` 表示仅出向、`()` 仅入向。

### 2. SmartSwitch：把 DPU 塞进 T1（§5）
一台 SmartSwitch = 一个 NPU + 多块 DPU，经背板以太或 PCIe 互联（图 1b、图 3）。**分工原则是「按资源特性切」**（§5.2）：NPU 独占 underlay（其 O(10Tbps) 带宽 + 片上表容量刚好够），DPU 承担**整条 DASH pipeline，含快慢两条路径**——快路径要存 O(10M) 流状态、正对 DPU 的大 SRAM/DRAM；慢路径要在线改状态，ASIC 流水线做不了，DPU 上的 ARM 核可以做，且单核约几百 Kop/s，靠**增减 DPU 数量**来 scale-up/down 慢路径能力。

控制面如何把流量引到对的 DPU：SmartSwitch 通过 BGP 宣告一个虚拟数据面 IP（VIP），需要卸载服务的 VM 把包用**硬编码保留 VNI + SmartSwitch VIP** 封起来送来；NPU 靠封装头区分 overlay/underlay，再用 **VIP + ENI MAC** 定位 DPU（而非给每块 DPU 分配唯一 VIP——后者在规模化部署下地址开销太大，也会让 ENI 的物理位置对用户不透明）。选择 MoR(T1) 而非 T0/T2 的理由也很实在：T1 能被同机房任意 VM 到达、服务放置灵活，且任意两台 T1 间都有冗余路径（经 T0 或 T2）可做 stand-by 副本与状态同步。

### 3. 社区开发模型：P4 作为唯一可执行真相（§6）
用 V1model P4 写 DASH pipeline 的 **behavior model**（§6.2），定位是 **Golden Model 而非可部署代码**——厂商自己用 target-specific P4、微码或 RTL 实现，只要功能等价。它同时是「下限」（保证主流硬件都实现得了，防止把 stage 设计得硬件做不出来）和「上限」（够表达服务需求）。两个自动化收益：
- **自动生成控制 API**（§6.2.1）：P4 编译出 P4 Info（JSON 中间表示）→ 模板渲染出符合 SAI 数据模型的 DASH-SAI 头文件，含表与数据结构的 CRUD 原型，新增特性走同一条路。
- **shift-left 测试**（§6.2.2）：native BMv2 用 P4Runtime 作控制面，直接写的测试无法用于非 P4 硬件；论文自动生成 **libsai**，把 SAI 的 CRUD 翻译成 P4Runtime RPC，于是同一套测试可在 BMv2 与各厂商硬件上复用。另有 conformance 测试与 **hero test targets**（Azure 生产级性能与策略规模的具体指标）作为厂商优化目标。

## 关键证据

平台（§7.1）：Cisco 8102-28FH-DPU-O，12.8T Silicon One Q200L NPU + 16 核 x86/128GB 跑 SONiC，4 个可插拔 sled × 2 块 200G AMD Pensando Elba DPU（每 DPU 16 ARM 核 + 32GB），共 8 DPU、1.6T DPU 服务能力；前端 28×400G，其中 4 口内部接 DPU（故 underlay 11.2Tbps）。用 IXIA 打满线速 VxLAN 流量，业务配 VNET-to-VNET（论文称它覆盖当前全部 stage）。

- **单 DPU（§7.2，图 6）**：撑住 32M 并发流；64/128/256B 下 49.3/49.1/48.8 Mpps，512/1024/1500B 下 193.2/196.4/197.5 Gbps——分别撞到 DPU 的 pps 与 bps 上限；平均时延 **5.8–7.2 µs**，其中 NPU 占 1.0 µs。
- **多 DPU 线性扩展（图 7、图 8）**：8 DPU 时小包 **391.02 Mpps**、大包 **1.53 Tbps**，NPU 不成为瓶颈；CPS 从 2.47M（1 DPU）线性到 **19.22M**（8 DPU）；每 DPU 32M 背景流时因流表哈希碰撞降到 **16.82M**。
- **生产数据（图 9）**：两个 Azure Zone、两个 ENI 一周的吞吐与活跃连接；峰值 ENI 达 **约 160 Gbps 与约 2M** 连接，SmartSwitch 在预留增长容量后仍能覆盖均值与峰值。
- **效率与占地（§7.3，附录表 6）**：功耗 0%/100% 负载下 **958.83 W / 1040.83 W**，比 Sirius 低 **365.82 W**；功率效率 **1.81×**、空间效率 **2.68×**、成本效率 **1.33×**；因为复用/替换原 T1，额外占地仅 **1 RU + 448.72 W** 且不需额外布线。
- **多源化收益（§7.4，图 10）**：一次性的行为模型投入已省下 **约 144 个工作周**；社区每周 10–25 个 PR；Cisco 交付 6 个月、另一家厂商 9 个月且达到 hero targets；累计 841 名社区成员、13 家硬件厂商。

**收益边界**：所有线性扩展结论都建立在「流量在 8 块 DPU 上均匀分布」的注入方式上（§7.1 特意如此，称这是对 DPU 内存层次压力最大的模式）；一旦负载倾斜，单 ENI 的吞吐就被单块 DPU 的约 197 Gbps 钉住。

## 隐含假设与批判性分析

1. **测的是「一个厂商的一台机器」，结论却是「多源化可行」**。全部基准跑在 Cisco + Pensando Elba 上；Vendor1 只出现在时间线里（图 10：9 个月交付、达到 hero targets），论文没有给它的任何测量数字，也没有跨厂商的功能一致性结果。因此「P4 行为模型保证多厂商等价」目前只有**流程证据**（自动生成 API、libsai 复用测试、conformance 测试存在），没有**结果证据**。
2. **性能上限是按定义构造出来的**。8 DPU 的 391 Mpps 恰好是 8×49 的单 DPU 值，说明瓶颈处在 DPU 而非架构，这验证了「NPU 不成瓶颈」的设计意图，但也意味着**服务容量等于 DPU 数量 × 单 DPU 能力**。论文说「DN 可增减」是优势，却没讨论一台 SmartSwitch 只能插 8 块 DPU 这一形态上限带来的容量天花板——正好对应它批评 Sirius 时说的「单设备上限」问题，只是这次上限从「一台 appliance」挪到了「一台 T1」。
3. **共享池的过载与公平性完全没测**。§5.2 明确说扩展性是「DPU 数 × 单 DPU 能力」，暗示 ENI 被绑在特定 DPU 上。生产图 9 显示单个 ENI 峰值已达约 160 Gbps，接近单 DPU 197 Gbps 的上限——那么两个高负载 ENI 落到同一块 DPU 会怎样？没有 hotspot、没有 oversubscription、没有跨 DPU 迁移或限速的实验。这是把 Sirius 的「池化调度」换成「静态落位」后必须回答的问题。
4. **占地与功耗对比不是同等工作量**。Sirius 是 2×6=12 块 DPU，SmartSwitch 是 8 块；论文说 SmartSwitch 在同功耗下吞吐/CPS/连接数高 33%，但原始对比（低 365.82 W、省 2 RU）没有在文中做归一化，细节放在附录表 6。另外「额外仅 1 RU」的口径依赖**替换既有 T1**，若新建机房或 T1 已满载，边际成本会显著不同——而这恰是它批评 Sirius 时用的同一把尺子。
5. **只测了 1/5 的服务**。表 2 列了五个服务，基准只有 VNET-to-VNET，理由是它「覆盖全部 stage」。但 Table 2 显示 Private Link 需要 `nat46`/`nat64`、NAT Gateway 需要 SNAT/DNAT，这些动作组合对流水线的压力（尤其双栈转换）并未单独测量。
6. **延迟只报了均值**。5.8–7.2 µs 的平均值在微秒级系统里信息量有限，生产排障场景（论文 §8 自己提到「silent drops 与 latency bumps」）需要 P99/P999；而 slow path 首包要落到 DPU 的 CPU、经 veth 重注入 ASIC，这条路径的尾延迟没有数据。
7. **不可变性的代价没有量化**。immutability 是核心论点，但没有一个「哪些需求表达不出来」的反面实验：附录 B 只描述 13 个 stage 的用途。新增 stage 需要社区共识 + 改行为模型 + 各厂商实现，而厂商实现周期是 6–9 个月（§7.4）——也就是说对**未预见的**服务需求，迭代速度反而可能比 VFP 更慢。省下的 144 工作周是「多平台复用」的收益，不是「新特性上线更快」的证据。
8. **未讨论**：从 VFP layer rules 迁移到 stage 配置的一次性成本；DPU 固件/微码的可信性与供应链审计（论文只说避免厂商 SDK，但 DPU 上的 DASH 实现仍是闭源硬件）；多租户下 DPU 侧的状态隔离与侧信道；以及 §8 提到用 T0 传输批量流同步（理由是 T2 超订、同 T0 同时故障概率已很低）——这是**概率论证而非隔离论证**，与它自己主张的 HA 目标存在张力。

## 关联脉络

- **Azure 卸载谱系（表 1 本身就是最有用的一张表）**：VFP（主机 SDN，灵活但吃核）→ AccelNet（每主机 FPGA，CAPEX 高）→ Bluebird（ToR NPU，受单设备资源限）→ Sirius（DPU 池，占地与厂商 SDK 双输）→ SmartSwitch（uni-box）。四代演进的判据是**「灵活性 / 性能 / 占地 / 可移植性」四者的帕累托前沿在移动**，而不是单纯追吞吐。
- **与同批工作的对照**：[[MirSwitch-NSDI26]] 是这条线的镜像面——它把白盒交换机（NOS + ASIC + 外设）忠实**复现**出来以便排障，本文则改造交换机本体去**承载服务**；两者都依赖 SONiC + SAI 这一层稳定抽象，正好构成「先有可信的抽象，才有可组合的硬件」这一因果链。[[ZOC-NSDI26]] 讨论用软件定义虚拟 SmartNIC 把通用服务器变成云物理机，与本篇「把 DPU 收进交换机」是同一动机（减少辅助设备、复用既有基础设施）在不同位置的两种解法。
- **技术族归属**：DASH pipeline 属于 [[Programmable-Data-Plane]] 里「受限可编程性换线速」的一支，可与 P4 的通用可编程、以及固定功能 ASIC 排成一条灵活性递减的谱系；行为模型 + libsai + shift-left 测试是 [[Formal-Verification]] 思路的轻量工程版（不做证明，做可执行的等价性契约）；「慢路径首包 + 快路径流表」直接继承 VFP 与 OpenFlow 系的 [[Cache-Eviction]] 式流状态管理。
- **可迁移的判据**：论文最有普适价值的两条——(a) **「只在纸上能扩展的设计不是真扩展」**（§2 Lesson II），把物理占地/供电/走线当成一等指标，这在 [[Cloud-Production-Operations]] 的系统评价里长期缺位；(b) **把规格写成可执行代码**（P4 而非自然语言文档），使接口契约可自动生成、可提前测试，这与 [[Confidential-Computing]] 里「用可测量的 attestation 替代供应商声明」是同一种「用可验证物替代信任」的思路。
