---
type: concept
title: GPU 集合通信与专家并行通信 (GPU Collective Communication)
aliases: ["GPU Collective Communication", "Collective Communication", "Expert-Parallel Communication", "GPU Networking"]
tags: [collective-communication, gpu-networking, rdma, expert-parallelism, moe, tail-latency]
updated: 2026-11-30
---

# GPU 集合通信与专家并行通信 (GPU Collective Communication)

GPU 集合通信指在多 GPU / 多节点集群上完成 `AllReduce`、`AllGather`、`ReduceScatter`、`All-to-All` 与点对点传输的软硬件栈,事实标准是 NVIDIA 的 [[NCCL]](AMD 侧对应 RCCL)。MoE 成为主流后,通信的主导形态从"规整的大块集合通信"转向 **专家并行(EP)的细粒度、不规则 all-to-all**,核心问题也从"如何打满带宽"变成 **"控制面(CC、重传、多路径、调度)该由谁、以什么粒度执行"**。OSDI 2026 的四篇工作([[UEP-OSDI26]]、[[UCCL-Tran-OSDI26]]、[[SBB-OSDI26]]、[[Rakaia-OSDI26]])从不同层次指向同一答案:**把控制面从硬件与集中式实体里取出来,放进可编程的 CPU 侧**;而 [[BALBOA-OSDI26]]、[[DPA-Store-OSDI26]] 与 ATC 2026 的 [[InfiniLoRA-ATC26]] 代表相反的"把更多逻辑压进网卡"路线。两条路线的张力是本页主线。

沿同一问题再往下走一层，“控制面放哪”之外又出现了两个变量：**发起与回收通信要吃掉多少执行资源**（SM、copy engine、CPU 核）与**通信是否还必须是集合通信**。随后的一批系统分别把控制面放进 kernel 内的 warp/SM 调度器（[[ParallelKittens-MLSys26]]、[[Event-Tensor-MLSys26]]）、把通信压到 2–8 个 SM（[[TokenWeave-MLSys26]]），或干脆用任意点对点取代集合通信（[[fabric-lib-MLSys26]]、[[FCP-MLSys26]]）；[[DirectComputeAccess-MLSys26]] 则把组播与归约直接做进片上网络，把“下沉”推到晶粒内部。

---

## 1. 概念定义与问题空间

集合通信的性能由三个互相耦合的量决定：**带宽**（能否打满 400G/800G 网卡）、**尾延迟**（incast 与队头阻塞）、**语义**（交付顺序、原子性、可移植性）。2026 年的实践表明，三者的瓶颈都不在 GPU 算力侧，而在**控制面的位置与粒度**：

1. **通信已在关键路径上,且消息越来越细**。EP 通信可占前向传播 **43.6%**、端到端训练时间 **32%**,服务场景中设备间通信占执行时间最高 **47%**([[UEP-OSDI26]] §2.1)。单 token 激活(FP8、hidden=7168)仅约 **7 KB**,单 GPU 在 400G 网络下可达 **7 Mops/s**;且路由目标由 GPU 上的 gating 网络运行时决定，**无法预计算通信调度**。这条账可以按阶段与并行维度拆开：DeepSeek-V3 decode 在每 rank 128 token 时，p95 combine 开销是 dispatch 的 2.7 倍（combine 走 BF16、dispatch 走 FP8，单 token 传输量几乎翻倍）；而 NCCL 的 AllToAll/AllReduce 单节点延迟比在 decode 约 2×、到大 prefill batch 升到 3–4×、跨两节点达到 7–15×（[[MoE-Serving-Tax-MLSys26]]）。
2. **控制面被钉死在网卡硬件里**。RDMA 网卡每连接只支持单流/单路径；Meta 实测 DCQCN 在低流熵、高突发的 LLM 训练下失效并直接关闭网卡 CC，DeepSeek 在 MoE all-to-all 时同样关闭；商用 RDMA 网卡**没有接收端驱动的拥塞控制**；硬件 go-back-N 受片上 SRAM 限制，实践上只能靠 PFC 搭无损网络（[[UCCL-Tran-OSDI26]] §1）。而 MoE 的最热专家流量可达平均的 **10×**，EPLB 因搬移代价只能以约 10 分钟量级调整，无法应对瞬时 incast。
3. **垂直整合带来 O(m×n) 的适配成本**。GPU 主动发起（GPU-initiated）通信依赖 IBGDA，要求 InfiniBand 类且支持 GPUDirect RDMA 的网卡，并绑定 NVSHMEM + 特定 CUDA/RDMA 驱动栈；m 种 GPU × n 种 NIC 意味着 **O(m×n)** 的适配工作量（[[UEP-OSDI26]] 图 1a）。更棘手的是语义错配：GPU kernel 对网络强加 write-then-atomic 顺序，而 AWS EFA 的 SRD 只保证可靠、**不保证有序**，且不提供硬件 RDMA atomic。
4. **集中式调度实体有硬天花板**。微秒级运行时里，抢占、核分配与负载均衡三类调度都依赖一个中央实体：只要所有包都过一个 200 ns 的 dispatcher，系统上限就是 **5 MRPS**（[[SBB-OSDI26]] §2.3.2）。NCCL 的 CPU proxy / 单点 rendezvous 与内核 KCM 的 `T×C` socket 膨胀（[[Rakaia-OSDI26]] §2.4）是同一结构在通信栈里的两个化身。
5. **商品集群是常态,而它的正确解法可能是不通信**。在 PCIe 互联、10-25 Gbps 以太网/RoCE、无 NVLink/IB 的存量集群上,LLaMA-30B 做 Prefill 的 KV 生成速率就需 **39 GB/s 出向带宽**(≥400 Gbps),而这还是忽略细粒度与拓扑复杂度的理论下界([[EcoServe-OSDI26]] 表 3)。因此本主题的所有机制都必须标明其**网络代际前提**。
6. **发起与回收通信本身要吃掉执行资源**。集合通信库的常驻 kernel 与 CPU proxy 会占走本就紧张的 SM 与核——训练时无所谓，推理时直接减吞吐：[[FreeScale-MLSys26]] 的 SM-Free 通信在重叠场景下稳定比 NCCL 快 10%；[[TokenWeave-MLSys26]] 把 AllReduce 与 RMSNorm 熔成一核后只用 2–8 个 SM 就能打满带宽（6–8% 的 SM 已是饱和点）；[[Event-Tensor-MLSys26]] 则把 ring All-Gather 交给 copy engine，不占 SM。反过来看，执行资源少到极致反而能赢：LPU 式方案的 64 卡 AllReduce 在 32–256 KiB 区间反超 8×B200 + NCCL，而它的 C2C 带宽只有后者的约 1/8——每跳 300 ns 的固定开销在这个尺寸区间比带宽更决定成败（[[SHIP-MLSys26]]）。

---

## 2. 核心机制与技术分类

按“控制面放在哪、数据面怎么走”可分成五类——库内垂直整合、主机 CPU 侧、去中心化运行时、内核路径、硬件内建（含片上 NoC 与 LPU 级互连）；[[NCCL]]/RCCL 是垂直整合基线：

| 系统 | 控制面位置 | 数据面与传输假设 | 关键机制 | 代表性量化 |
|---|---|---|---|---|
| [[NCCL]] / RCCL（基线） | 库内 + 网卡固件 | GPUDirect RDMA（RC），单路径、硬件 CC | 拓扑感知 ring/tree、常驻 kernel、CPU proxy 发起 | 被 [[HyLink-ATC26]] 在纯 PCIe 大消息上超越 **26.2%**；EP=32 时在 [[UEP-OSDI26]] 的负载下已无法运行 |
| [[UEP-OSDI26]] | **CPU 代理线程**（每 GPU ≤4 个） | GPUDirect RDMA，载荷仍在 GPU 显存间直传；RC 或 SRD 均可 | GPU 只写 **128-bit `TransferCmd`**；无锁 FIFO（head 在主机、tail 在显存）；immediate data 模拟投递语义与原子；`kMaxInflight` 反向限速 | 相对 PPLX dispatch **2.1×**、combine **1.6×**；SGLang 上 Qwen3-235B EP=32 达 **62K tok/s** vs NCCL **44K**；训练 TFLOPS 超 RCCL **7–36%**；代理开销 **3–5 µs** |
| [[UCCL-Tran-OSDI26]] | **主机 CPU 用户态**（每 GPU 2 核 + 每 NIC 2 核） | 复用既有 QP 类型：UC `write_with_imm`（首选）/ RC 关 CC / UD + scatter-gather | 控制与数据解耦；**256 QP = 256 路径**；connection splitting + SRQ/SCQ；32 KB 控制合并；32 WQE 链式提交；EQDS 接收端 CC；SACK 选择重传 | **单核 400 Gbps 单向**；allreduce **2.32×**、all-to-all **4.54×**（ConnectX-7，跨机架）；1/4096 丢包仅掉 **1%**（Flor 报硬件传输 26%–42%）；DeepSeek-V2-Lite 端到端 **7.5%** |
| [[SBB-OSDI26]] | **每核自裁决**（无中央实体） | 商用 100G E810 + DPDK 轮询 | NIC 与 LAPIC 定时器中断以 **UINTR** 投递用户态；flow migration + 增强 task stealing | **9.7 MRPS**（基线 **1.7×–5.2×**）；UINTR 相对轮询仅多 **0.49 µs（4.7%）** |
| [[Rakaia-OSDI26]] | **内核 softirq**（TCP 接收路径内） | 未修改的 Linux TCP 栈 | 消息与连接解耦；每核 FIFO + P2C + 窃取；连接无关的消息 API | 20 连接 bimodal 下相对 TCP-CS 约 **4×**；gRPC-Go 5,000 连接 **1.56×**；Silo/TPC-C 在 500 µs 约束下 **350 KQPS** |
| [[fabric-lib-MLSys26]] | 库内（点对点原语层，主机侧提交） | GPUDirect RDMA 单边 WRITE，**不假设有序完成** | WRITEIMM + IMMCOUNTER 计数完成语义；多网卡透明聚合与 NUMA 亲和；按网卡特化 | CX-7 与 EFA 均达 **400 Gbps**；1T 参数权重同步单 rank 仅 **1.2 s**（既有系统 10–100 s）；EFA 上 MoE decode 比 pplx **3–6×** |
| [[ParallelKittens-MLSys26]] | **kernel 内的 inter-SM / intra-SM 调度** | 只用设备发起；TMA / copy engine / NVSHARP 按形状选择 | 一个数据结构 + 八个原语 + 统一模板；先算隐藏点再验证 | 相对不重叠 **1.06–1.68×**，非重叠通信降到 **1%/9%/15%**；代价：部分形状仅 **0.90–0.97×** |
| [[DirectComputeAccess-MLSys26]] | **片上 NoC 路由**（集合操作 AXI 化） | 众核加速器 mesh / fat-tree，包在沿途归约 | 并行归约路由器 + 地址映射 + AXI4 兼容 | 组播 **2.9×**、归约 **2.5×**；面积在 5.6 MGE tile 上增加 **<1%** |
| [[SHIP-MLSys26]] | LPU 内建（C2C 直连，无主机中介） | SRAM 驻留权重 + 数千芯片同步流水线 | 逐跳归约 + 容量受限调度 | 32–256 KiB 区间反超 8×B200 + NCCL；云上日服务数千亿 token |

### 2.1 控制面软件化：把 CC、重传与多路径搬进主机 CPU（[[UCCL-Tran-OSDI26]]）
关键不是"用 CPU 发包"（那会丢掉内核绕过），而是**只把控制面搬走、数据面仍是网卡 DMA 直达显存**。手段是复用既有 QP 类型：支持 UC 的网卡用 `write_with_imm` over UC，网卡仍做分段/重组卸载但绕过硬件 CC 与丢包恢复；32 bit `imm_data` 切成 **8 bit 连接 ID / 7 bit 消息 ID / 8 bit chunk 序号 / 1 bit 末块 / 8 bit 留给接收端 CC**。上限靠四项工程：run-to-completion + DRR、connection splitting（把一条连接的 256 QP 分给多线程并各持子连接状态，用 SRQ/SCQ 降轮询；不开时 allreduce/all-to-all 仅 **45.7 / 39.9 GB/s**，开启后 **48.9 / 48.5 GB/s**）、**32 KB 粒度**控制合并、UD 路径上 32 WQE 链式提交。

### 2.2 GPU 发起 + CPU 执行：把"发起"与"执行"解耦（[[UEP-OSDI26]]）
DeepEP 式 GPU 发起让单个 token 的传输能与拷贝、计算流水重叠，但把可移植性锁进 O(m×n)。UEP 的观察是：GPU 只需要**发起**细粒度传输以获得重叠，**监测与管理传输的责任不必留在 GPU 上**。于是 GPU 线程只把 16 B 命令入队（一条 GPU 指令 + 一次 MMIO doorbell），CPU 代理代表它 post GPUDirect RDMA。三个设计点值得记住：FIFO 的 **head 放主机、tail 放显存**（每侧只轮询自己常读的一半，避免反复穿越 PCIe）；**`kMaxInflight` 兼作背压**（缓冲满则 GPU 入队阻塞，从而让 CPU 反向给 GPU 限速，这在 IBGDA 上很难做到）；用 **immediate data 承载序号/专家编号**，在接收侧 `control buffer` 里做"部分完成栅栏"与"部分顺序"，从而在无序的 SRD 上模拟 write-then-atomic（发送侧实施要多付一个 RTT）。

### 2.3 宿主运行时去中心化：把调度从中央实体手里拿走（[[SBB-OSDI26]]）
集合通信库最终跑在用户态运行时之上，而这类运行时的三类调度（请求抢占、核分配、负载均衡）原本都靠中央实体。SBB 用 **UINTR 把 NIC 中断与 LAPIC 定时器中断都投递到用户态**，使"谁来做中央调度"这个问题消失；其两级负载均衡还区分了**临时失衡**（RSS 单流突发，用 task stealing）与**持久失衡**（某些核分到的流太多，用 flow migration，规则安装约 10 µs）。对通信栈的直接含义是：**NCCL 的 CPU proxy 线程池与包级 dispatcher 属于同一类瓶颈**，一旦核数上去就必须去中心化。

### 2.4 内核侧的反例：消息级调度可以留在内核（[[Rakaia-OSDI26]]）
与 SBB 的"搬出内核"相反，Rakaia 证明把**消息切分与调度放进 TCP 接收 softirq** 也能消掉连接内/连接间 HOL：消息与连接解耦后用每核 FIFO + P2C + 窃取逼近集中式 MS 模型，且用户态只看到一个与连接无关的 socket。它对本主题的价值是边界提醒——**"控制面软件化"不等于"控制面用户态化"**，内核路径在 gRPC/Thrift 这类仍复用 TCP 的生产负载上更可部署，但它同时继承了 TCP 的传输层 HOL 与发送端驱动 CC。

### 2.5 把集合通信融进计算：SM、copy engine 与片上互连成为发起资源

前四类的分歧都在“谁来发命令”，第五类的观察则是：**在推理场景下，发起通信占用的执行资源本身就是瓶颈**——常驻通信 kernel 与 SM 一旦占用，decode 的 token 预算就被扣掉。

- **用交换机归约换 SM（[[TokenWeave-MLSys26]]）**：NVSHARP/Multimem 让交换机承担求和后，Tensor Parallel 的每层 AllReduce 只需 2–8 个 SM 就能打满带宽（图 5 显示 6–8% SM 已接近最优），腾出的 SM 才能拿去做两路 token 切分。论文还量化了另一条常被忽略的账：把 AllReduce 拆成 ReduceScatter + AllGather 能把 RMSNorm 的重复计算从 N 份降到 1 份，但拆分本身最多带来 50% 以上额外开销，因此必须把归一化直接融进通信核才能转为净收益。
- **用 copy engine 与持久 megakernel 消掉 kernel 边界（[[Event-Tensor-MLSys26]]）**：静态可判定依赖的 GEMM + Reduce-Scatter 用 multimem PTX 走动态调度，All-Gather + GEMM 则用 copy engine 的 ring 算法走静态调度，相对 cuBLAS + NCCL 的顺序基线最高 1.40×；MoE 层用数据相关事件打破基线的全局同步屏障，1024 token 时最高 1.23×。代价是多卡 TP 场景只剩 0.99–1.06×，因为服务引擎 CPU 侧开销与 GEMM tile 不如 cuBLAS 细。
- **把重叠写成原语组合（[[ParallelKittens-MLSys26]]）**：一个数据结构 + 八个原语 + 一个统一模板，让开发者自己决定 inter-SM 与 intra-SM 调度；非重叠通信从基线降到 1%（数据/张量并行）、9%（序列并行）、15%（专家并行）。论文的方法论值得单独记住：先用代价模型算出隐藏点（如 K 约 2197），再用实测验证。它也坦白了抽象税可以由编译器不稳定造成——为 H800 调优的 Triton Distributed 移植到 H100 后有时跑不过不重叠基线。
- **把通信搬出 SM 预算（[[FreeScale-MLSys26]]）**：SM-Free 通信在重叠场景下稳定比 NCCL 快 10%，且调 NCCL 的 channel 数上下限后这个 10% 不变——差额就是 NCCL 自己占用的 SM。

---

## 3. 跨论文对比与演进张力

### 3.1 控制面软件化 vs 硬件 offload
- **软件派已能用 1–2 个核跑满 400G**：[[UCCL-Tran-OSDI26]] 单核 400 Gbps 单向、2 核饱和双向，并在**无拥塞**的同机架 IB 场景与 ConnectX-7 内建路径几乎持平（>128 MB allreduce 仅低 <4%）。它赢的是**策略自由度**（包喷洒、接收端 CC、SACK）而非原始能力。
- **硬件派在另一维度赢**：[[BALBOA-OSDI26]] 把逐 beat 的 AES/DPI 压到 **44 ns** 且对端到端零影响，[[DPA-Store-OSDI26]] 把有序索引放进卡上换来 **33 MOPS** 的 GET。共同点是**不占主机 CPU 预算**，共同代价是功能子集收窄。
- **决定分歧的是会计口径而非技术上限**：训练集群 CPU 利用率 14.5%–45%，于是"每 GPU 2 核"很便宜；但推理节点的 CPU 已被请求调度、tokenize 与 KV 管理占用，[[UEP-OSDI26]] 的 SGLang 实测把 CPU 利用率从 **8% 抬到 22%**。**同一设计在训练集群免费、在推理集群昂贵**，这是本方向上最被低估的变量。会计口径还能再细一层：[[FreeScale-MLSys26]] 测出 NCCL 因自身占用 SM 而在重叠场景固定慢 10%，而 [[TokenWeave-MLSys26]] 证明 6–8% 的 SM 就能打满带宽——同一份带宽在不同实现里的执行资源价格相差一个量级。

### 3.2 垂直整合 vs 可移植
- **直接对立**：DeepEP/IBGDA 用"GPU 直接写网卡门铃"换流水重叠与消息去重/分层规约，代价是 O(m×n) 适配与对 NIC 语义的强假设；[[UEP-OSDI26]] 用 CPU 代理把适配成本降到 **O(m)**——迁移到 AMD GPU + AWS EFA 仅耗 **3 人月**，且 CPU 侧代码对所有 NIC 通用。
- **不是简单反转，而是拆分**：UEP 保留"GPU 发起"（DeepEP 的核心收益），只把"执行与监测"交给 CPU，因此相对 DeepEP 的损失很小（CX7+IB 上 HT 模式 dispatch 差距 **<5%**），但在普通 PCIe 的 LL 模式下延迟**略高于** DeepEP 与 PPLX——**可移植性是用小消息延迟换来的**，论文未给出跨 PCIe / NVLink-C2C 的分界。
- **相对"可移植但慢"的方案则是压倒性的**：相对 PPLX dispatch **2.1×**、combine **1.6×**；SGLang EP=32 上 Qwen3-235B 吞吐 **62K vs 44K tok/s**，训练 TFLOPS 超 RCCL **7–36%**——**可移植路线没有牺牲"比厂商 CCL 快"这一条**。[[fabric-lib-MLSys26]] 补出第三条路线：不做完整传输层，只把「最小原语 + 完成语义」做对（WRITEIMM + IMMCOUNTER），把多网卡聚合与 NUMA 亲和做进库内透明层；代价是必须为 MoE 的 256 KiB 与 KV 的 64 KiB 分别选传输形态，且 EFA 上 256 KiB 单次写只能跑到 54 Gbps。

### 3.3 集中式调度实体 vs 去中心化
- [[SBB-OSDI26]] 把 5 MRPS 天花板归因于"河道最窄处"：即使单包处理优化到 200 ns，只要所有包都过一个 dispatcher，上限就是 1/200 ns。它还否证了两条常见绕法——**多 dispatcher** 会引入组间不均（组数增加时吞吐平均反而下降），**加核做 UIPI** 受单一 NUMA 约束而与核数无关。
- 通信栈里的对应现象是 [[UCCL-Tran-OSDI26]] 的 **connection splitting**（放弃 Flor 的"一核一连接"，把一条连接的 256 QP 分给多线程）与 [[Rakaia-OSDI26]] 的**每核 FIFO + 窃取**（不设全局队列）。三者手法一致：**把"谁决定下一个干哪个"从单一实体变成局部信息 + 概率选择（P2C / stealer 扫描起点错开）**。
- 代价也同样一致：[[SBB-OSDI26]] 在 48 核以上已观察到 16→48 只有 **2.8×**（跨核协调开销），作者自认瓶颈从"一个看得见的中央实体"迁移成"O(N) 的分布式协调摊薄"。

### 3.4 与生产训练/推理栈的印证、修正与反转
- **印证**：[[InfiniLoRA-ATC26]] 在多 LoRA 实例向共享 LoRA Server 做数百 µs 级细粒度激活传输时，弃用需要 rendezvous 的 NCCL P2P、改用 IBGDA 双向 push-based 单边 WRITE（4 MB 传输较 Pull 快 **2.63×**）。这与 [[UEP-OSDI26]] 的结论一致——**粗粒度、CPU 发起的集合通信不适合 EP 形态**；UEP 的不同只是把"谁来执行"从 GPU 换成 CPU 代理。
- **反转**：ATC 2026 的网络侧工作（[[CAVER-ATC26]]、[[SAIL-ATC26]]）默认"硬件 CC + 单路径 + PFC 无损"是可用的前提，并在其上做交换机侧增强；[[UCCL-Tran-OSDI26]] 却报告生产环境**直接关闭网卡 CC**（Meta、DeepSeek），因为低流熵高突发的训练流量让 DCQCN 失效。这解释了为何 [[CAVER-ATC26]] 必须绕过硬件 CC 自己维护路径拥塞度——**不是硬件 CC 不够好，而是它在 ML 流量上不可用**。
- **直接的量化冲突**：既有工作（SRNIC）报告 RC QP 从 256 增至 512 带宽掉约 **23%**、到 16k 掉 **46%**，据此认为 QP 上下文换出是灾难；[[UCCL-Tran-OSDI26]] 在集合通信下测得 **60 → 60,000 QP 仅掉约 17%**，UC 几乎无衰减。归因是两条组合：ML 消息包基本为 MTU 大小（换出开销被摊薄）+ GPUDirect 使 GPU↔NIC 流量只过 PCIe switch 而不经 root complex。**同一现象在两个负载假设下结论相反**，这正是本领域最需要标注前提的地方。
- **尚未闭合**：[[UCCL-Tran-OSDI26]] 承认其与 GPU 发起通信的结合方案（经 CPU-assisted IBGDA 把软件传输塞进 proxy）**损失约 10% 性能**，而 GPU 发起恰是 MoE EP 的主流方向——这一 10% 会吃掉本文不少收益。
- **再次印证（推理侧）**：[[FarSkip-Collective-MLSys26]] 在 MI300X 上把 MoE 的 dispatch/combine 与 attention 重叠到 88.4%（EP8 端到端 +11%，EP=32 强扩展 1.22×），推理侧 all-reduce 重叠率高达 95.3%–97.6%；做法不是改通信栈，而是改残差连接为远跳形式——**当通信无法被隐藏时，也能去改模型结构让它可被隐藏**。
- **对“通信必须是集合通信”的修正**：[[fabric-lib-MLSys26]] 发现分片推理、MoE 与 RL 权重同步需要的是**任意点对点**，用 WRITEIMM + IMMCOUNTER 表达完成语义而不假设有序；[[FCP-MLSys26]] 则用定长块加无拥塞点对点计划取代 all-gather/all-to-all，把 CP 的不均衡比压到 5% 以下。集合通信 API 在 MoE 与变长序列下已经不再是最小必要抽象。
- **以太网集群可用的证据与代价**：[[SAKURAONE-MLSys26]] 用 800 GbE 全开放网络建成 800 卡集群，MLPerf 训练上 32 节点（PP=16）MFU 38.3%、64 节点 41.2%，代价是跨 pod 通信占比 16.4%→19.3%、重叠率 72.3%→67.2%。
- **可观测性缺口被补上一块**：[[Guard-MLSys26]] 指出 NCCL 自带测试只验功能正确性，查不出静默降速的灰节点——一条降级通信路径修复后步时就从 8.7 s 降到 8.4 s，整机群步时方差从 20% 降到 1%。集合通信的正确性测试与性能可观测性需要分开建设。
- **规模化收益的上界**：[[ML-Productivity-Goodput-MLSys26]] 的生产数据显示，1024 张 TPU 上跑 500B 参数模型时 FLOPS 利用率 72%，通信计算重叠带来的吞吐提升最高 1.38×——重叠能拿到的增量已经被压到两位数百分比，这与 [[TokenWeave-MLSys26]] 在 8×H100 上测到的通信占 9–23% 是同一量级。

### 3.5 负载形态决定机制选择
- **大消息假设支撑了一整套优化**：UCCL-Tran 的 QP 扩展性、32 KB 合并、connection splitting 都建立在"包基本为 MTU 大小"上；一旦落到 MoE 的 **7 KB** 级激活，QP 换出与每 chunk 控制面开销都会被放大，而论文对此只用 DeepSeek-V3 trace 仿真、非 320 卡实测。
- **小消息假设支撑了另一套**：UEP 的全部设计围绕 16 B 命令与"命令数 ≫ 字节数"展开，其 FIFO 延迟比网络延迟低一个数量级、可扩展到 **8 Mops**（未批处理的单 FIFO 压测）。
- 二者并非互斥而是分层：**token 级走 GPU 发起 + CPU 代理，节点/rank 级走软件传输层**。但这条分界线目前没有被任何一篇工作系统验证，"一个集群里同时跑两套控制面"的干扰（CPU 核争用、QP/路径争抢、CC 相互干扰）仍是空白。

### 3.6 小消息区间里，「低延迟互连」比「高带宽互连」更决定成败

本页开头把带宽、尾延迟与语义列为三个量，但 32 KiB 到 256 KiB 这个推理主力区间已经明显倒向延迟：

- [[SHIP-MLSys26]] 的 64 卡 AllReduce 反超 8×B200 + NCCL，而 C2C 带宽只有后者的约 1/8，每跳 300 ns 的固定开销才是主导项；同页给出的预警是 32–256 KiB 恰好是推理主用区间，也是 NVLink 与 PCIe 差距被固定开销抹平的区间。
- [[fabric-lib-MLSys26]] 的饱和点测量是同一结论的工程版：单次 WRITE 需 16 MiB 才能打满带宽，paged WRITE 在 32 KiB（TransferEngine）与 64 KiB（NIXL）即可饱和；256 KiB 单次 WRITE（MoE 路由典型尺寸）下 EFA 只有 54 Gbps、CX-7 116 Gbps，而 64 KiB 分页写两种硬件都能打满。**同一份代码在不同网卡上要换传输形态**。
- [[TokenWeave-MLSys26]] 与 [[MoE-Serving-Tax-MLSys26]] 则给出反面约束：小 batch 下 AllReduce 已只剩 9–23% 余量，拆成 RS+AG 或按 tile 切分只会引入 wave 量化损失；EP 的 p95 combine 在 128 token/rank 时已是 dispatch 的 2.7 倍。
- 这条线索对现有分类的含义：以带宽为第一目标的机制（ring/tree 调优、大块合并、QP 扩展）与以延迟为第一目标的机制（逐跳归约、immediate 完成、SM 内直接发起）正在分裂成两套设计，而不是同一套参数的两种配比。

---

## 4. 开放问题与批判

1. **CPU 核预算是最脆弱的隐含假设**。[[UCCL-Tran-OSDI26]] 默认每 GPU 2 核 + 每 NIC 2 核 + 接收端 CC 再加 1 个 pacer 核；[[UEP-OSDI26]] 每 GPU 最多 4 个代理线程。两者都以"训练集群 CPU 利用率 14.5%–45%"论证开销可接受，但这些核必须**独占、关中断、绑核**。**单节点 8–16 核配置下的重测是本方向最缺失的一组实验**，尤其在推理节点。而且这笔预算在推理侧还要算上 SM 与 copy engine：[[TokenWeave-MLSys26]] 的融合核只需 2–8 个 SM、[[FreeScale-MLSys26]] 的 SM-Free 通信比 NCCL 快 10%、[[Event-Tensor-MLSys26]] 把 All-Gather 交给 copy engine——「通信占多少执行资源」与「通信占多少 CPU 核」是同一笔账的两面，但目前没有工作把两者放进同一代价模型。
2. **失败语义与弹性几乎全员留白**。[[UEP-OSDI26]] 以 CPU/GPU fate-share（NCCL 亦靠主机线程）论证不引入新失败域，但 error handling 与弹性伸缩仍是未来工作；[[UCCL-Tran-OSDI26]] 的用户态传输意味 CC 状态、重排序缓冲、pacer 全随进程生死，崩溃后网卡残留 in-flight 写如何不越界未被讨论。**在 32 卡以上规模，这已不是边角问题。** [[fabric-lib-MLSys26]] 的 IMMCOUNTER 与 [[RaidServe-MLSys26]] 的循环 KV 放置都属于“假定失败可以局部收尾”的方案，而它们都没给出失败时的通信栈重建时间上界。
3. **软件模拟的语义缺少形式化保证**。[[UEP-OSDI26]] 在 EFA 上用"写载荷 + 携带 immediate 的小写 + 主机侧计数器"模拟硬件 atomic，需保证 GPU 能观测到主机内存计数，论文只以一句"UEP carefully ensures"带过。类似地，其 control buffer 需按（通道 × 专家 × 源 rank）维护乱序暂存，规模随 EP 度与专家数乘积增长，而实验只到 **EP=32**，生产常用 EP=64/128。[[fabric-lib-MLSys26]] 同样用计数模拟完成语义（IMMCOUNTER），回调尾延迟在 Rust 下仅略高于 2–5 µs 的 PCIe 延迟，但同样没有跨网卡的语义等价性证明。
4. **评测规模与租期约束削弱了可比性**。[[UEP-OSDI26]] 最大规模为 **16 节点/32 GPU**，并明确写出因 AWS VM 租期耗尽无法在 EP=32 上测完整优化；与 DeepEP 的对比多为跨平台近似对比（DeepEP 在 EFA 上跑不起来）。[[UCCL-Tran-OSDI26]] 的 QP 扩展性图自述"camera ready 时已无法访问测试床"，丢包对照数字则**引用 Flor 的论文**而非自测。
5. **控制面拆分出的新缺口：信号与观测**。软件传输拿不到 ECN 与 packet trimming 状态（包被网卡消费），[[UCCL-Tran-OSDI26]] 只能用每路径 RTT + 丢包，这抹掉了它对延迟敏感负载的适用性——而它自己在 §6.2 就用该栈承载 MoE 服务的 hidden state 交换。同时**用户态控制面绕过内核 socket 统计**，使 [[FACT-ATC26]] 那类零主机侵入的协议原生遥测与 [[CORESEC-OSDI26]] 的弃权式归因都需要重新定义信号来源。[[XPROF-MLSys26]] 给出了一条可行路径：把主机侧收集开销压到 TPU 上低于 0.3%、H100 上约 2.3%，再把执行时间线与功耗/散热遥测对齐，据此定位到同步操作是功率尖峰与温度摆动的驱动因素，插入低影响算子后功率波动下降近 50%、片上温度摆幅减半而性能损失低于 1%；[[Guard-MLSys26]] 则证明 NCCL 自带测试只验功能正确性，静默降速必须靠独立的信号层发现。
6. **与内核路径的竞争关系尚未澄清**。[[Rakaia-OSDI26]] 证明在内核 TCP 路径内做消息级调度可拿到接近集中式最优的尾延迟，[[SBB-OSDI26]] 主张留在商用硬件 + 内核补丁并**拒绝 SmartNIC 卸载**，而 [[UCCL-Tran-OSDI26]] 与 [[UEP-OSDI26]] 都要求用户态 `libibverbs` 直通。三条路线无法在同一份流量上共存，**谁该承载哪一类通信目前只有经验判断，没有设计准则**。
7. **对照关系失衡**：硬件侧对照（[[BALBOA-OSDI26]]）停在 **100G**，而软件侧（[[UCCL-Tran-OSDI26]]、[[DPA-Store-OSDI26]]）已在 **400G/BlueField-3** 上验证。因此"软件 vs 硬件控制面"还没有同代际、同负载、同拓扑的公平对照——**这是本方向 2026 年最大的实验空白**。更麻烦的是对照层次已经分成了三层：晶粒内的片上集合通信（[[DirectComputeAccess-MLSys26]] 报组播 2.9×、归约 2.5×、面积增加 <1%）、节点内的 NVLink/SM 级融合（[[TokenWeave-MLSys26]]、[[ParallelKittens-MLSys26]]）、以及集群级网卡路径（[[UCCL-Tran-OSDI26]]、[[UEP-OSDI26]]），三层之间没有任何共享基线或工作负载；[[Chakra-MLSys26]] 把执行迹定义为可交换的最小共享单元（消息大小分布用高斯混合拟合、collective 类型用生成器约束），是目前最接近"共享基准"的尝试，但它本身仍不是基准。
