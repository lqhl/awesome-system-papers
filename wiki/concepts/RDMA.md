---
type: concept
title: 远程直接内存访问（RDMA）
aliases: ["RDMA", "Remote Direct Memory Access"]
tags: [rdma, networking, kernel-bypass, disaggregated-memory, ai-infra, in-network-computing]
updated: 2026-11-30
---

# 远程直接内存访问（RDMA） (RDMA)

远程直接内存访问（RDMA）允许网络接口卡（RNIC）绕过操作系统内核与远端 CPU，直接在网络与主机（或 GPU）内存之间传输数据，是支撑现代分布式存储、内存解耦、Serverless 冷启动以及大规模 AI 训练/推理集群的核心互连原语。然而，ATC 2026 收录的 11 篇相关系统研究表明：当链路带宽迈向 100–400 Gbps（乃至跨数据中心 800 Gbps）后，**单纯拥有高带宽 RDMA 硬件已不再保证端到端性能**——真正制约系统扩展性的，往往是静态内存固定与缺页异常、硬件原子操作 IOPS 上限、软件“半内核旁路”路径、不可控的丢包回退与拥塞视野盲区，以及受限的云端遥测条件。

OSDI 2026 的 6 篇工作把问题推进到下一层：**“控制面该住在哪儿”**——卡上硬逻辑（[[BALBOA-OSDI26]]）、卡上可编程核（[[DPA-Store-OSDI26]]）、主机用户态（[[UCCL-Tran-OSDI26]]、[[SBB-OSDI26]]）与纯端点算法（[[FARLock-OSDI26]]）四种归属互不兼容，构成 2026 年 RDMA 生态最实质的分歧。

再往下走一层，问题变成**原语本身该是什么形状**：[[fabric-lib-MLSys26]] 指出分片推理、MoE 与异步 RL 的通信都不是集体通信，而 NCCL 的“成员固定、初始化需全局同步、操作顺序一致、buffer shape 统一”四条约束恰好全部踩雷；[[FaaScale-MLSys26]] 用组播加跨节点流水解决模型参数的一对多分发；[[FreeScale-MLSys26]] 从 SM 预算角度指出“重叠”并不免费；[[SAKURAONE-MLSys26]] 则给出 RoCEv2 在中尺度生产集群上的完整织物工程样本。

NSDI 2026 在这一谱系上只补了一篇（[[BURST-NSDI26]]），但它补的位置此前两侧都没覆盖：**端点的第三类关系——非 RNIC ↔ RNIC（NR2R）**。RNIC↔RNIC 与纯软件栈↔纯软件栈已有 Flor/UCCL 与 Snap/Solar 覆盖，而分离式推理的 prefill 节点、存量存储集群里超过 **20%** 的老网卡、以及自研网卡的过渡期，恰恰都要求软件端点与黑盒 RNIC 说话；商用 RNIC 在硬件层直接丢弃非标准 RoCEv2 包，于是这条路此前只能退回内核 TCP，连带丢掉 RDMA 与 GPU Direct 的全部收益。

---

## 核心问题空间

围绕高速 RDMA 在云原生、内存解耦与 AI 基础设施中的落地，现有研究聚焦于解决七类结构性瓶颈：

1. **虚拟内存管理与硬件地址转换僵局**：商用 RNIC 依赖片上静态虚拟-物理地址转换表（MTT），迫使应用在“缓冲拷贝/动态注册高 CPU 开销（39%–97% 延迟惩罚）”、“全局内存固定导致 3–7 倍内存膨胀且不兼容移动式 GC”与“硬件按需分页（ODP）引发同步阻塞和数毫秒至数秒级重传超时”之间艰难权衡（[[SymRDMA-ATC26]]）；同时，高并发容器与 MicroVM 状态恢复场景亦受制于 MTT 容量与按需寄存器注册成本（[[Joseph-ATC26]]）。
2. **宿主机软件“半内核旁路”与重建屏障**：即便底层换装 100–200 Gbps RDMA 网卡，传统虚拟化或容器迁移路径仍需经过宿主机内核缓冲拷贝、多次用户态/内核态切换（如 TrEnv 单次远程缺页仍需 15–24 µs，相对约 3 µs 硬件下限放大 5–8×）或批量导出屏障（`vmsplice`-and-pipe 耗时约 170 ms，CRIU 结构性重建耗时约 350 ms），使软件中介而非网络成为绝对瓶颈（[[Joseph-ATC26]]、[[SwiftBaton-ATC26]]）。
3. **网卡操作预算与并发原语天花板**：现代 100 Gbps ConnectX-6 网卡的小区段 RDMA READ 吞吐可达 150M ops/s，但原子操作 CAS 上限仅约 10M ops/s，远低于多核服务器每秒数亿次本地访存能力；同时跨节点网络放大（如纠删码校验写与粗粒度读放大）极易打满 NIC 带宽预算（[[Breuil-RDMA-KVS-ATC26]]、[[Starfish-ATC26]]）。
4. **大规模网络传输效率、丢包恢复与多路径争抢**：在跨数据中心长距链路（如 400 Gbps、10 ms RTT 下 BDP 约 500 MB）上，PFC 无法跨地域部署且商用 RC RNIC 的 Go-Back-N（GBN）会触发整 BDP 级重传，而 RNIC 片上 Selective Repeat（SR）窗口仅数百个包（[[SAIL-ATC26]]）；在数据中心内部，局部拥塞感知的负载均衡容易导致并发流集体撞向同一“最优路径”（[[CAVER-ATC26]]）；在推荐系统与 LLM 服务中，传统 RC 点对点与双边同步原语（如 NCCL rendezvous、PyTorch 三轮 all-to-all）难以适配异步多对一推理与高扇出嵌入分发（[[InfiniLoRA-ATC26]]、[[EMDedup-ATC26]]、[[CacheFS-ATC26]]）。
5. **公有云隐私约束下的故障可观测性缺口**：在十万卡级裸金属 RoCEv2 AI 集群中，云厂商既无法在租户主机部署探针读取 RNIC 计数器，也难以全网替换为可编程交换机，致使静默丢包、静默报文损坏与持续吞吐退化极难快速定位（[[FACT-ATC26]]）。
6. **固定功能网卡的三重语义赤字**：RoCE 从可信 HPC 域继承而来，本身没有加密与鉴权，商用 RNIC 也不暴露传输层状态供应用补齐访问控制（[[BALBOA-OSDI26]] §2.1）；网卡只内置一两种 CC 且**每连接单流/单路径**，Meta 与 DeepSeek 因此在 LLM 训练与 MoE all-to-all 中关掉网卡 CC、改在应用层调度（[[UCCL-Tran-OSDI26]] §1）；更根本的是 **RDMA 原子操作仅在同一块 RNIC 上执行时才保证原子性**，本地请求者必须绕经本机 RNIC loopback，把约 100 ns 的本地访存放大成 µs 级（[[FARLock-OSDI26]] §2.2）。
7. **集合通信的四条约束与 LLM 新负载形状互克**：集体通信要求成员固定（无法动态扩缩容）、初始化需全局同步（阻塞独立建连）、操作顺序全体一致（额外同步）、buffer shape 统一（点对点也被迫定长）；而分片推理的成员随扩缩容变化、MoE 的流量按 token 稀疏不均、异步 RL 每次只跟一小撮对端换数据（[[fabric-lib-MLSys26]] §2.2）。**原语形状与负载形状不匹配，是比带宽更早碰到的天花板。**

---

## 核心机制与技术分类

### 1. 内存语义、内核旁路与远端数据面协同

| 系统 | 场景与带宽基线 | 传统 RDMA 瓶颈 | 核心协同机制 | 关键量化收益 |
|---|---|---|---|---|
| [[SymRDMA-ATC26]] | 对称式原位远程虚拟内存共享（100G ConnectX-5/6） | ODP 缺页触发 QP 阻塞与 2–16+ ms 超时（ConnectX-7 达 8.6 s） | 2 GB 大页旁路 MTT、IOMMU 动态映射、哨兵/黑洞页（<4 KB）与 Remote Seqlock（≥4 KB）+ 服务端反向修复 | Minor fault 读/写 3.5/5.7 µs（比 ODP 快 594×/364×）；Spark 内存降 3–7×，稳态零拷贝齐平固定内存 |
| [[Joseph-ATC26]] | 远程 MicroVM SnapStart（200G ConnectX-6） | 宿主机内核双拷贝与切核使缺页达 15–24 µs，占总延迟 81%–97% | VMM 锚定的网络到客户机放置契约、闭式 GPA 映射、动态窗口 $W$ SGE 聚合、持久 RC QP 池与 `UFFDIO_MAP` | 平均缺页压至 4.5 µs；端到端较 [[FaaSnap]]/TrEnv 降 39%/44%，47 GB 撑 200 并发 |
| [[SwiftBaton-ATC26]] | 有状态容器实时迁移（100G ConnectX-6 限速 25G） | 结构串行重建与批量内存导出屏障（约 520 ms），用户态缺页 70 µs | 依赖感知占位符前移重建 + 稀疏 A/D 位热页分桶 + 按页提取与严格优先级队列（`SwiftBaton-K/U`） | 单页远程缺页 7 µs（K）/ 15 µs（U）；2 GB Redis 停机 40 ms（提速 14.2×） |
| [[Starfish-ATC26]] | 容错远端内存系统（100G IB，RS(4,2)） | 固定页/span 纠删码（Hydra/Carbink）引发换出与访问放大及内存端紧缩 | 对象优先架构：干净换出远端备份复用、重算配方、槽位级部分 EC 更新消除内存端紧缩 | 总网络流量较 Carbink/Hydra 降 8.5×/8.2×，平均吞吐高 1.9×/2.1×，KV-B P99 5.3 µs |

- **解耦硬件地址转换与乐观并发**：[[SymRDMA-ATC26]] 将 NIC MTT 配置为 2 GB 大页恒等映射以消除片上缓存未命中，并把动态 VA→PA 转换下放至受 Linux MMU notifier 同步的 IOMMU 页表；通过为同一缓冲拆分 Read/Write/Version 三逻辑 MR，在无主机-远端缺页竞态时保持纯单边线速，偶发竞态经控制通道由目标端临时固定并发起反向 RDMA 修复兜底。
- **VMM 与内核级直接放置**：[[Joseph-ATC26]] 与 [[SwiftBaton-ATC26]] 均绕过中间 bounce buffer。[[Joseph-ATC26]] 由内核按需以 16 MB 粒度为 VM 注册本地物理帧池，由 RNIC 直接 DMA 写入目标帧后经 `UFFDIO_MAP` 原子发布 EPT；[[SwiftBaton-ATC26]] 的 `SwiftBaton-K` 更进一步把快速路径沉入内核单边 RDMA READ 直写进程空间，并利用独立缓冲区按 `fault > prefetch > transfer` 严格排空以防长批阻塞缺页。
- **语义感知削减远端流量放大**：在 100 Gbps InfiniBand 远端内存池中，[[Starfish-ATC26]] 证明减少冗余 RDMA 写与条带重排比压榨单包延迟更有效：凭借 10% 远端备份预算拦截超过 90% 的干净换出写回，并用计算端增量 2PC 更新取代内存节点紧缩，释放 7.5× 内存节点 CPU 与超 8× 网络流量。

### 2. 传输模式、原语选择与 AI 推理/训练通信重构

| 系统 | 传输模式 / 原语 | 目标负载 | 针对痛点与核心设计 | 实测能力边界 |
|---|---|---|---|---|
| [[Breuil-RDMA-KVS-ATC26]] | 单边 READ/WRITE/CAS vs 无原子双 WRITE RPC | 分布式键值存储（100G CX-6 / 56G CX-3） | 同一 C 基座下对比 FaRM+Mu、Fusee、Aceso、Swarm，剖析网卡 IOPS 与 CPU 权衡 | CAS 上限约 10M ops/s 远低于 READ 150M ops/s；写密集下 FaRM 吞吐达 Swarm 10× |
| [[InfiniLoRA-ATC26]] | IBGDA GPU 核函数直发双向 Push-based 单边 WRITE | 解耦式多 LoRA MoE 推理（400G IB） | 弃用需 rendezvous 同步的 NCCL P2P，GPU 持久化内核轮询感知并由主从双向 Push 掩盖于基座计算下 | 4 MB 传输较 Pull 快 2.63×；5 模型平均可服务请求率升 3.05×，P95 TTFT 消融降 11× |
| [[CacheFS-ATC26]] | `coro-rpc`（RoCEv2 128 KiB bounce buffer / TCP 回退） | 云规模 LLM 权重 P2P 分发（200G/400G） | 结合一致性哈希协同淘汰、Serf Gossip 与 C++20 协程数据面，按连接探测 RDMA 并透明降级 TCP | RDMA 单卡 360 Gbps、双卡聚合 485 Gbps；50–100 实例冷启提速 44–56× |
| [[EMDedup-ATC26]] | RDMA UD + 滑动窗口选择性重传 + 交换机硬件组播 | TB 级 multi-hot DLRM 嵌入分发（100G Tofino） | DataLoader 合并三轮输入 all-to-all 为单轮，P4 数据面按 SID 槽位去重、组播 `RESP` 并接管 [[ATP-ATC26\|ATP]] 梯度聚合 | 4 节点物理床训练/推理平均加速 1.74×/1.94×（峰值 2.34×/4.1×）；仿真达 39.05×/8.32× |
| [[fabric-lib-MLSys26]] | 双边 SEND/RECV + 单边 WRITE/WRITEIMM，**操作间无任何顺序保证** | 分片推理 KV 传输、RL 权重更新、MoE dispatch/combine | WRITEIMM 携带 32 位立即数 + IMMCOUNTER 做完成通知；多网卡透明聚合与 NUMA 亲和 | CX-7 与 AWS EFA **均达 400 Gbps**；1T 参数权重 256→128 GPU 单 rank **1.2 s**（既有系统 10–100 s） |
| [[FaaScale-MLSys26]] | 单边 RDMA 组播 + k-way 传输顺序 | 无服务器 LLM 的模型参数一对多分发 | 动态跨节点流水线 + 块级解耦（块先到、推理后行）+ 分层启动 | 组播延迟相对 FaaSNet / NCCL 最多 **1.82× / 1.53×**；TTFT 快 **2× / 1.4× / 8×**（vs FaaSNet / NCCL / ServerlessLLM） |
| [[FreeScale-MLSys26]] | **CPU-RDMA 环**（D2H → 逐跳转发 → H2D）替代 NCCL collective | 序列推荐训练的 embedding AllToAll / AllGather | 碰撞行严格同步 + 独占行异步预取；SM-Free 环把通信撑出 GPU | 气泡减少 **90.3%**；重叠场景下比 NCCL 稳定快 **10%**；straggler 降 **4–9×** |

- **GPU 旁路主机直接驱动 RDMA**：[[InfiniLoRA-ATC26]] 展示了 AI 推理场景下传统主机侧发起 RDMA 或 NCCL 双边同步的局限性——多 LLM 实例向共享 LoRA Server 发起微秒级（数百 µs）细粒度激活传输时，利用 IBGDA 让 GPU Kernel 直接发起单边 Write 并由接收端 GPU Persistent Kernel 忙轮询，可彻底消除主机侧线程唤醒与同步障碍。
- **在业务特性上取舍可靠传输原语**：[[CacheFS-ATC26]] 的只读大块顺序读取使其无需复杂零拷贝，128 KiB 预注册缓冲即可驱动 400G 网卡接近单卡线速；而 [[EMDedup-ATC26]] 为利用可编程交换机的单包复制组播能力并避开 RC 点对点扇出风暴，主动采用 RDMA UD 并在 PyTorch 后端用轻量滑动窗口自行保证可靠交付。

### 3. 交换机数据面协同：负载均衡、长距恢复与诊断

| 系统 | 交换机硬件假设 | RDMA 传输假设 | 关键网络机制 | 规模与开销验证 |
|---|---|---|---|---|
| [[CAVER-ATC26]] | Tofino P4 可编程交换机（无环回/无镜像） | RoCEv2（兼容流粒度与包粒度 LB） | 跨流 ACK 矢量共享（`BestTable` + Give-and-Take `GoodTable`）搜寻多条可接受轻拥塞路径并防并发冲突 | 80% 负载平均/P99 FCT 降 12%/20%；Tofino1 平均 FCT 降 11%–49%；ToR SRAM 占用 <18% |
| [[SAIL-ATC26]] | 边界 DCI 部署 Tofino P4 交换机（ToR/RNIC 不改） | 标准 RC 数据流 + 备用 UC 修复 QP | 宏流聚合 + 延迟 MSH 捎带 $O(1)$ 检漏 + R-DCI 注入 dummy packet 保序欺骗 RNIC + UC `WRITE_WITH_IMM` 修复 | 1% 丢包下 goodput 达 RNIC-GBN 的 8.8×；仅需 31.2 KB 缓冲与 360 B SRAM（对比 LR2 约 2.5 GB） |
| [[FACT-ATC26]] | 商用芯片交换机（ACL / 计数器 / ERSPAN） | RoCEv2 RC + PFC 无损 + 静态按流 ECMP | 镜像 RC NAK 与 First/Last 报文计算流有效吞吐（FET）；双值交替染色实现无损包守恒；Tier 2 实时流路径关联 | 约 12,000 NPU 生产集群 100% 召回、99% 精确；99.95% 故障 10 分钟内定位（90%+ <1 分钟） |

### 4. 控制面归属的谱系

ATC 2026 把 RNIC 当不可修改的既成事实，只在端侧算法（[[Breuil-RDMA-KVS-ATC26]]）、内存映射（[[SymRDMA-ATC26]]）或交换机（[[CAVER-ATC26]]）上做文章；OSDI 2026 直接争夺**控制面（CC、重传、多路径、交付语义）的归属权**：

| 系统 | 控制面归属 | 数据面 | 关键机制与量化边界 |
|---|---|---|---|
| [[BALBOA-OSDI26]] | 卡上可编程传输层（FPGA + HLS） | AXI-Stream 512 bit @ 250 MHz（=128 Gbps） | 解耦状态架构（双端口 BRAM 状态表）+ 三流接口 + 三类卸载槽；与 ConnectX-5/7 互操作同达 100G，AES-CTR 仅加 **44 ns**、**3.4% LUT**、满速 **1.745 W**；只实现 RC + 单边动词 |
| [[FARLock-OSDI26]] | 端点算法层（verbs 语义不变） | RDMA 原子 + 远端 CPU 本地原子 | 票据锁全局序 + MCS 队列交接 + Peterson 锁维护双队列头互斥 + 分组（组大小 5）；本地尾延迟比其它**公平**锁低至 **62×**、比 ALock 低 **8×**，本地吞吐最高 **891×** |
| [[DPA-Store-OSDI26]] | SmartNIC 可编程核（BlueField-3 DPA，189 线程） | DPA 直读 NIC 缓冲 + DMA 主机 | 索引树全驻卡上、值留主机副本、只叶层 DMA；GET **33 MOPS** 但 INSERT 仅 **1.7 MOPS**（host→DPA **120 MB/s**）、DPA 访存 **465 ns**；无 TCP、无 exactly-once |
| [[UCCL-Tran-OSDI26]] | 主机 CPU 用户态 | GPUDirect RDMA（复用 UC/RC/UD） | 控制/数据解耦 + 256 QP 多路径 + 连接切分 + 32 KB 控制合并 + EQDS 接收端 CC；**单核 400 Gbps**，allreduce **2.32×**、all-to-all **4.54×**，QP 60→60,000 仅掉 **17%** |
| [[SBB-OSDI26]] | 每核自裁决（无中央实体） | 商用 100G E810 + DPDK | NIC 与 LAPIC 定时器中断以 **UINTR** 投递用户态 + 两级负载均衡；**9.7 MRPS**，打破 200 ns/包 dispatcher 的 **5 MRPS** 天花板 |

- **卡上可编程不与线速互斥，但与“功能子集”强绑定**：[[BALBOA-OSDI26]] 证明线速、严格互操作、数据通路可扩展三者此前“对立”只因开源栈把状态查询与数据搬运串在同一关键路径；代价是 SEND/RECV、原子与内存窗口全在范围外（§4.1，表 2），这与 [[FARLock-OSDI26]] 必须在“原子语义不可改”前提下做算法恰成互补。
- **软件控制面已能追平硬件，赢的是策略自由度**：[[UCCL-Tran-OSDI26]] 在无拥塞场景与 ConnectX-7 内建路径几乎持平（>128 MB allreduce 仅低 <4%）；[[SBB-OSDI26]] 拆掉集中式 dispatcher 后吞吐从 5 跳到 9.7 MRPS。而 [[DPA-Store-OSDI26]] 提醒：把权威状态搬上卡，代价是它落在最易失的部件上，并与主机之间只剩 120 MB/s 的缝合带宽。

### 5. 原语形状：点对点、无顺序完成与组播

上节的分争在“谁执行控制面”，本节的分争在“原语是什么”。[[fabric-lib-MLSys26]] 的关键观察是一句硬件免竞争：**两类硬件真正的公共能力是“可靠但可乱序送达”**——ConnectX 的 RC 可以主动忽略顺序，AWS EFA 的 SRD 本来就不保证顺序。因此只要完成通知不依赖消息顺序，就能用同一套语义覆盖两者；它的做法是 WRITEIMM（payload 先于立即数发出）+ IMMCOUNTER（每个立即数值一个原子计数器），并在 host-proxy 架构下靠 PCIe switch 的写有序性把“立即数打到 CPU、数据打到 GPU”这两条路径缝起来（§3.1、§3.3）。代价写得很清楚：多网卡聚合要求**所有 peer 使用相同数量的每 GPU 网卡**，且 host proxy 的入队开销在 64 rank 处已经显形（dispatch 落后 DeepEP）。

三个生产用例的拆解比峰值带宽更有信息量：KV 传输靠“逐层递增 UVM watcher + `expect_imm_count` 预先知道要收几次”让每层传输被计算完全掩盖，观测到的 TTFT 变慢主要来自最后一个输入 token 多做一次 decode；RL 权重更新在 Kimi-K2 量级（1T 参数、256 张训练 GPU → 128 张推理 GPU）单 rank **1.2 s**，而关键路径是 `full_tensor()` 反分片 **518 ms** 与跨 rank 同步 **357 ms**，真正落在重叠之外的 RDMA 传输只有 **42 ms**——**这说明该场景的上限不在网络**；MoE decode 在 EFA 上比 pplx-kernels 高 **3–6×**、在 CX-7 上追平或略超 DeepEP。

[[FaaScale-MLSys26]] 则回答“一对多”该怎么做：k → N 扩容被建模为 k 个源节点向其余 N − k 个目标分发，节点切成 k 个子组、每组做 1 → L 扩散，配合循环移位使**第一个完整模型实例只需 b/k 个时间步就能凑齐**，于是 2 → 8 的扩容里两侧节点很早就各自开始两路流水推理（§4.2）。代价是块大小 b 成为一个需要离线调参的肘点，且完全押在“稳定、支持 RDMA 的网络”上。

### 6. SM 预算：通信到底该跑在哪里

[[FreeScale-MLSys26]] 提供了一个反直觉的事实：**“重叠”本身不免费**。NCCL 用 GPU Direct RDMA，但它不是自主的——每个 collective 被切成若干 channel、每个 channel 是一个跑在独立 SM 上的 CUDA block；NCCL 2.28 的 Copy Engine collective 仅在单个 NVL domain 内有效，跨 domain 就回落到占 SM 的实现（§3.3）。所以重叠的代价是把算力从计算挑给通信。

它的解法是把通信彻底搎出 GPU：AllGather 与 AllToAll 都无规约，因此可以 D2H 到主机内存、沿一条跳主机 RDMA 环逐跳转发、再 H2D 回显存。**单看通信 NCCL 一定更快**（GPU 资源更多、拷贝更少），只有在“通信与计算重叠”的整体视角下 SM-Free 才赢——实测在重叠场景下稳定快 **10%**，且调整 NCCL 的 channel 数上下限后这个差距不变（§5.3）。整条路线的收益上限由负载形状定：正常路径的暴露通信相对 TorchRec 降约 **90%**、straggler 降 **4–9×**，而在短序列或小集群下三件套的收益会变薄。

### 7. 织物工程：GPU–NIC 亲和、轨优化与双平面隔离

[[SAKURAONE-MLSys26]] 把“用 RoCEv2 也能达到 HPC 互连效率”拆成了可核对的工程条件：逐口用 `nvidia-smi topo -mp` 确认 NIC–GPU 映射，让 8 条 400 GbE 中的 6 条专供跨节点集合通信、另两条绑为 `mlx5_bond_0` 专供存储，于是**训练平面与存储平面物理隔离**；轨优化叶脊里每个节点把 8 条链路铺在同一 pod 的叶交换机集合上，让 NCCL 的层级算法能按轨打散突发（§5.2）。结果层面：784 卡 HPL Rmax **33.95 PFLOP/s**（每 GPU **43.31 TFLOP/s**、单卡峰值利用率约 **78.3%**），HPL-MxP 达 **339.86 PFLOP/s**，MLPerf 式 GPT-3 175B 预训练 MFU **38.3% → 41.2%**（64 节点），96 节点扩 TP 后降到 **35.9%**。

真正值得引用的反而是它的不均衡证据：单口峰值 **19–23 GB/s**，但 Job B 里六个口约 **18.9 GB/s**、两个口约 **8.0 GB/s**，同一时刻该节点两卡 PCIe 只有约 **8.5 GB/s**、其余六卡约 **20.3 GB/s**，NVLink 每 GPU 全双工均值 **502.0 vs 114.5 GB/s**——**“每 GPU 配多少带宽”与“每 GPU 真能用多少”之间差一整个数量级**。故障侧三个月 **21 起**事件：GPU 相关 **42.9%**、互连交换机 **23.8%**、NVLink/NVSwitch/PCIe 交换机 **19.0%**；**10 起**靠节点级重启解决，**3 起**需厂商换件且交期从数天到数周。

---

### 8. 软件端点：硬件的功能赤字与 NR2R 互通

[[BURST-NSDI26]] 是一个**独立用户态进程**而非 LibOS（应用仍用未修改的 Verbs API），它在本页坐标里的四个技术点各有含义：

- **把控制面搬进主机内存换规模**：QPC 从网卡板载资源移到主机内存对象池，于是连接建立时间随连接数增加**下降**而非上升（8+8 线程下 **24,792 conn/s**，为原生 RDMA CM 的 **12×**；单线程省 33%–36.7%）。这直接印证了 [[UCCL-Tran-OSDI26]] 「主机有富余核、真正的瓶颈是控制面算力不足」的立论，也把 [[BALBOA-OSDI26]] 的卡上可编程边界收窄到**状态规模不敏感**的场景。
- **软件版 GDR 是此前所有 soft-RDMA 都缺的能力**（连 Snap 也没有）：经 `peer_mem` 拿到 GPU 的 User_VA→GPU_PA 映射，绕开厂商私有的 GPU 虚拟内存与驱动 API。这使软件栈从「备胎」变成分离式推理的必需品（KV cache 传输 16.9 → 4.26 ms、P99 111 → 24.2 ms）。
- **互通靠逆向黑盒而非靠协议**：BF3mini 走 CM 接口用 ZTRCC、走 socket 用 DCQCN，而 CM 包里 24 bit 的 `vendor_id` 能左右这一选择——BURST 把它置 0 逼对端回落 DCQCN；重传默认选 GBN 而非选择性重传，只在确认对端是 SRNIC 类设备时才开 SACK。这是「抽象统一的代价总落在某一类部署形态上」的硬件版本：**异构混跑时最保守的一侧决定重传效率**。
- **适用域被单 QP 天花板收窄**（附录 A.7）：DPDK 的 run-to-completion 把单 QP 绑死单核，1 MB 消息下单 QP 只有 **121.9 Gbps** 而 BF3mini 达 385.4 Gbps；正文那 **98.7%** 的线速全部来自 16 QP 聚合。对「一条大流」形态（单个大 KV 传输、单连接备份）软件栈仍不如硬件，这类场景应留在硬件 RDMA 上（如 [[Starfish-ATC26]] 的内存池）。

---

## 跨论文深度对比：共识、演化与架构张力

### 1. 共识：性能瓶颈已从“链路带宽”迁移至“软件路径与网卡微观预算”
跨越存储、虚拟化与网络的多篇工作共同揭示了一个关键事实：**物理链路升级（56G → 100G → 200G → 400G）会自动放大软件控制面与网卡内部结构的短板**。
- [[Joseph-ATC26]] 指出在 200 Gbps 网络下，`[[TrEnv]]` 等内核介导路径因双拷贝与切核使远程缺页停留在 15–24 µs，软件占比高达 81%–97%；[[SwiftBaton-ATC26]] 也印证在高速 RDMA 下，容器停机时间由数百毫秒的内核结构重建与批量导出主导。
- [[SymRDMA-ATC26]] 则进一步暴露了网卡硬件机制本身的隐蔽退化：在 ConnectX-5/6 上硬件 ODP 缺页已放大至 2–16+ ms，到新一代 ConnectX-7 上一次 32 KB 远程 ODP Read 甚至出现 8.6 s 的极端卡顿。
- [[Breuil-RDMA-KVS-ATC26]] 从硬件代际演化角度补充了令人警醒的实证：从 56 Gbps ConnectX-3 升级到 100 Gbps ConnectX-6 时，RDMA READ/WRITE 吞吐大幅跃升，但原子 CAS 的处理能力受限于网卡内部锁与流水线并未同步扩展，导致**依赖 CAS 的解耦系统相对无 CAS 服务端中心协议的性能劣势在更先进网卡上反而扩大**。

### 2. 张力一：极简去中心单边（Client-Driven）vs 服务端协同（Server-Assisted）
在“应否让远端 CPU 介入数据路径”这一经典问题上，这批论文呈现了鲜明的场景分化与直接交锋：
- **坚定去中心/纯单边派**：[[Joseph-ATC26]]（纯单边 `RDMA_READ` 读不可变快照）、[[InfiniLoRA-ATC26]]（IBGDA 双端单边 `WRITE` 彻底绕过主机与服务端控制协调）证明，当数据只读共享或交互模式高度规整且可预分配缓冲区时，消除远端 CPU 同步能带来数倍延迟与密度优势。
- **反直觉的实证修正**：[[Breuil-RDMA-KVS-ATC26]] 推翻了“内存解耦总能节省集群总 CPU”的常见论断。在需要并发索引协调的分布式 KVS 中，解耦式客户端为完成一次更新需执行多次 RDMA READ、代价高昂的 CAS 与密集轮询，其耗费的客户端 CPU 最高可达服务端中心 FaRM+Mu 全集群总核数的 5.7 倍，且在无客户端缓存时平均读延迟（7–9 µs）亦落后于服务端中心（7 µs）。
- **折中混合模式**：[[SymRDMA-ATC26]] 采用了“热路径纯单边 + 缺页/非幂等原子退回双边”的动态分流策略——不仅用服务端反向修复化解了缺页阻塞，其转由远端 CPU 通过 `lock cmpxchg`/`lock xadd` 批处理执行的 CAS/FAA 在高流水线深度下吞吐反而超出原生 RDMA 原子操作 10%–60%。

### 3. 张力二：无损静态单径假设（RC+PFC+ECMP）vs 多路径动态性与有损传输
交换机网络侧的三篇论文直接映射了当前 RoCEv2 架构演进中的核心路线冲突：
- **诊断假设与动态负载均衡的直接冲突**：[[FACT-ATC26]] 能够在十万卡公有云做到零主机侵入的 100% 丢包召回，完全建立在“RC 模式按流静态 ECMP 保序 + 无损无组播包守恒”两条铁律之上；一旦网络启用包喷洒（packet spraying）或自适应多路径重路由，乱序就会立即诱发接收端虚假 NAK，并瓦解以流为单位的 FET 路径归因。而 [[CAVER-ATC26]] 恰恰指出静态 ECMP 在不对称故障与高负载下会严重恶化尾延迟，积极推动基于 ACK 矢量的流粒度与包粒度动态分流。
- **跨城有损链路与组播重构**：在无法部署 PFC 的长距链路中，[[SAIL-ATC26]] 没有像 Flor 那样全面退回主机 UC 软件重传，而是用 DCI 交换机注入 dummy packet 欺骗并保留未修改 RC RNIC 的常见快路径；而 [[EMDedup-ATC26]] 面对 DLRM 多播需求，则反其道彻底放弃 RC，借助可编程交换机与 UD 滑动窗口完成在网去重和一对多硬件组播。

### 4. 张力三：内存固定（Pinning）与可编程交换机依赖的工程边界
- **MTT 资源税的不同应对**：[[SymRDMA-ATC26]] 通过 2 GB 大页恒等映射彻底绕开硬件 MTT 条目瓶颈，将碎片与换页压力转移给系统 IOMMU（依赖 1024 项左右的设备端 ATC 局部性）；[[Joseph-ATC26]] 则坚持原生 per-VM 16 MB MR 池方案，虽保证了无额外 Seqlock 开销的直接 DMA，但明确面临高并发下 RNIC MTT 耗尽即阻塞且无缓冲拷贝降级路径的硬约束；[[CacheFS-ATC26]] 采用预注册 bounce buffer 换取实现简单与 TCP 回退兼容性，但在 400G 双卡聚合下因内存页未 pre-fault 停滞于 485 Gbps。
- **可编程 ASIC vs 商用交换机**：[[CAVER-ATC26]]、[[SAIL-ATC26]]、[[EMDedup-ATC26]] 依赖 Tofino 系列可编程交换机的 P4 寄存器与线速改写能力，但也共同撞上了硬件资源墙——包括 Tofino1 仅 12 级流水线迫使 [[SAIL-ATC26]] 借助数据包环回消耗翻倍带宽、[[CAVER-ATC26]] 在 5 万主机规模下包粒度 SRAM 突破 15 MB 限制、以及 [[EMDedup-ATC26]] 在网去重与梯度聚合联合部署时受限于 Dim=64。[[FACT-ATC26]] 则选择立足现有商用交换机存量，仅将可编程交换机作为可选的前置镜像截断卸载器（对比纯 CPU 采集可节省约 90% 成本）。

---

### 5. 张力四：卡上可编程 vs 主机软件

[[BALBOA-OSDI26]] 立论“主机软件实现会丧失 RDMA 的性能与 CPU 绕过收益”，[[UCCL-Tran-OSDI26]] 立论“主机有数百富余核，2 核换 400 Gbps 划算”，[[SBB-OSDI26]] 则明确拒绝 SmartNIC 卸载路线（§7）。三者在各自测试床上都成立，分歧的实参是**CPU 预算的会计口径**：训练集群利用率 14.5%–45%，而推理节点已被请求调度与 KV 管理吃紧（[[UEP-OSDI26]] 实测把 CPU 从 8% 抬到 22%）。[[BURST-NSDI26]] 给这笔会计添了第三条腿并暴露了它的盲区：软件栈把**全部租户的 MR 都 mmap 进同一个用户态进程**，省下的 CPU 代价是一条新的隔离边界（论文没有威胁模型），而它的单 QP 上限说明「主机软件够快」只在多 QP 聚合口径下成立。卡上可编程的隐性优势是不占这份预算，代价是 120 MB/s 级卡内写带宽（见 [[In-Network-Computing]]、[[Programmable-Data-Plane]]）。同一条线索也放大了 ATC 2026 的单路径批判：[[UCCL-Tran-OSDI26]] 报告跨代/跨厂商网卡互操作可使可达带宽退化 **2–33×**，并指出现有可扩展 RDMA 尝试（Falcon 只能编程限速动作、Pensando 的 P4 难做丢包恢复、EFA/SRD 的 ARM 核在连接密集 all-to-all 下很差）都卡在“控制面算力不足”——这与 [[CAVER-ATC26]] 的静态 ECMP 失配、[[SAIL-ATC26]] 的 RC GBN 重传放大是同一枚硬币的三面：**控制面被固定在错误的层级**。

### 6. 张力五：单边原语的语义赤字

[[Breuil-RDMA-KVS-ATC26]] 用“CAS 约 10M ops/s vs READ 150M ops/s”解释了客户端 CPU 膨胀到服务端中心方案的 5.7 倍；[[FARLock-OSDI26]] 把它推到语义层：**RDMA 原子的原子域是本机 RNIC，不是内存**。于是本地请求者为保正确性必须自我 loopback（µs 级 vs 约 100 ns），ATC 2026 的 [[SymRDMA-ATC26]] 与 [[Joseph-ATC26]] 都在为同一件事付复杂度税；而非对称优化必然吃公平性——ALock 式双队列交替授予使等待时间与到达序号完全不相关。**“单边 RDMA 消除远端 CPU”因此是被过度简化的叙事**：它消除的只是每次请求的远端参与，代价是把介入点聚集到语义未定义的**锁交接**时刻；[[DPA-Store-OSDI26]] 的“无 TCP、只对‘被投递的请求’负责”与之同构。

---

### 7. 张力六：抽象统一的代价总落在某一类部署形态上

四条路线都在“统一”与“特化”之间选了一个折中，代价的位置各不相同：

- [[fabric-lib-MLSys26]] 用 **host proxy** 换跨厂商可移植（IBGDA 只在 ConnectX 上可用），代价在 rank 数大的地方现形——节点内 8 rank 时比 DeepEP 慢约 **2 µs**、64 rank 时 dispatch 因逐 peer 入队而落后；而它最有说服力的 EFA 场景（decode 只落后 ConnectX-7 约 **30%**）恰是硬件演进最快、最可能被 GB200 NVL72 这类宽 NVLink 域“搬离 RDMA”的场景（§8）。
- [[FreeScale-MLSys26]] 用 **SM-Free 环**换算力不被通信抢占，代价是多两跳拷贝：作者自己承认**单看通信 NCCL 一定更快**，只有放在“重叠”这个整体视角下才赢——一旦通信量本身很大（长 UIH、高碰撞率），这份额外拷贝会不会反超，论文只给了一个 **10%** 的点估计。
- [[FaaScale-MLSys26]] 把收益完全押在“稳定、支持 RDMA 且带宽充足”上：公有云上大量无服务器 GPU 实例并不提供 400 Gbps 级 RDMA 与 GPUDirect，而块大小 b 也依赖网络稳定。
- [[SAKURAONE-MLSys26]] 干脆不追求通用：PIX 亲和、双平面隔离与轨优化都是针对 8 卡 H100 节点 + SONiC 的具体选型，换成其他节点形态就要重新推。

**因此“可移植”在这批工作里不是一个免费属性，而是一种选择：你选择让哪一类集群承担额外代价。**

## 开放挑战与演进趋势

1. **细粒度多路径负载均衡与零侵入网络诊断的协同**：随着 AI 集群从静态 ECMP 迈向包粒度自适应路由（如 [[CAVER-ATC26]]）与更大规模动态拓扑，如何在支持乱序容忍（或交换机端重排序）的同时不破坏类似 [[FACT-ATC26]] 的协议原生可观测性，以及如何扩展 [[SAIL-ATC26]] 以支持跨多路径的宏流有序检测与 `RDMA READ`/原子操作恢复，是传输与运维交汇处的关键难题。
2. **多租户隔离边界与共享 RDMA 状态安全**：为极致压缩延迟，多项系统弱化了硬件隔离边界——[[Joseph-ATC26]] 让同机多个 MicroVM 共享同一可信保护域（PD）与持久 RC QP 池，IOMMU 无法阻止同 PD 跨租户帧访问，安全性完全托付给用户态 VMM；[[SymRDMA-ATC26]] 全局统一的魔数哨兵页在共享 MR 时可能暴露页面换出侧信道；[[CacheFS-ATC26]] 集群内部 RDMA/TCP 数据面尚缺 mTLS 等加密认证。如何在纳秒/微秒级快路径下重建多租户加密与硬件级域隔离仍待探索。
3. **跨异构内存（GPU HBM / Host DRAM / CXL）的统一 RDMA 抽象与容错**：[[InfiniLoRA-ATC26]] 高度依赖每卡独享 400 Gbps NIC 与 IBGDA 硬件生态，在共享网卡或跨节点容错场景仍较脆弱；[[CacheFS-ATC26]] 与 KV-Cache 卸载池正陷入对同一块宿主机 DRAM 与 RDMA 网卡的静态资源争夺；而 [[Starfish-ATC26]] 面向未来无本地 CPU 的 CXL 交换机挂载内存池设计的“零内存端计算”容错框架，其与 RDMA 在同一数据中心混部时的跨节点一致性与共享协调尚未完全打通。
4. **突破网卡原子操作与 MTT 硬件微架构上限**：[[Breuil-RDMA-KVS-ATC26]] 表明只要商用 RNIC 的原子操作 IOPS（约 10M ops/s）与普通单边读写（150M ops/s）仍差一个数量级，纯单边分布式并发数据结构就难以在总资源效率上战胜精心设计的服务端协调方案；[[FARLock-OSDI26]] 进一步指出原子域被钉在单块 RNIC 上，本地访问因此被迫 loopback。真正的出路是**扩展内存语义本身**（跨 RNIC 的原子域、可组合的公平交接原语），而不是继续在端点算法里打补丁。
5. **“卡上可编程”的带宽与状态预算尚未闭合**：[[DPA-Store-OSDI26]] 用 FlexIO 反证 host→DPA 的 **120 MB/s** 是硬件缺陷而非实现选择（192 MB 树装载耗时 1,643 ms，INSERT 因此只有 1.7 MOPS）。把服务语义放进网卡的前提，是先解决**状态供给带宽**这一被长期忽视的资源。
6. **交付与公平语义的正式化**：[[FARLock-OSDI26]] 的正确性论证是消息传递式的非形式推理，未讨论 RDMA WRITE 的可见性/重排与必要 fence，也未做模型检验；[[DPA-Store-OSDI26]] 的“被投递的请求”口径同样回避了丢包重试路径。**“哪些语义在什么条件下仍然成立”需要可检验的规范**。另外，本批次测试床横跨 56 Gbps FDR、100G 与 400G/BlueField-3 三代，读“本地 vs 远端”的收益比时须连带读测试床。
7. **原语抽象与集群同构假设的冲突**：[[fabric-lib-MLSys26]] 的统一接口以“所有 peer 使用相同数量的每 GPU 网卡”为前提，这与滚动升级、EFA 与 ConnectX 混布的现实需求直接矛盾；[[SAKURAONE-MLSys26]] 的织物规格同样是一次性选型。**下一代 RDMA 运行时要回答的，不是“支持哪些硬件”，而是“在异构、代际参差的集群上如何声明能力与降级”。**
8. **互通性靠未文档化字段维持，而非靠规格书**：[[BURST-NSDI26]] 的拥塞控制协商依赖 `vendor_id=0 → 回落 DCQCN` 这一仅在 BF3mini 上验证过的私有行为，选择性重传也只在确认对端是 SRNIC 类设备时才启用。**「能不能互通」实际上由最保守的一侧决定**，而没有任何规格书描述这条边界——这与 [[UCCL-Tran-OSDI26]] 报告的跨厂商可达带宽退化 **2–33×** 是同一问题的两面。
9. **故障与降级路径普遍未被测量**：[[fabric-lib-MLSys26]] 花了相当篇幅讲 KV page 的取消、心跳、超时与复用约束，但评测里没有任何故障注入或稳态长跑；[[SAKURAONE-MLSys26]] 则明确不报 MTTF/MTTR，因为记录来自人工 Slack 日志、时间戳不精确。“能跑多快”已经有很好的证据，“出事了会怎么样”在 RDMA 这一层仍然几乎空白。
