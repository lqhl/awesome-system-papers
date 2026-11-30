---
type: concept
title: Serverless 计算与冷启动优化
aliases: ["Serverless Computing", "FaaS", "Serverless Cold Start"]
tags: [serverless, faas, cold-start, isolation, autoscaling, serverless-llm, hardware-heterogeneity, stateful-workflows, elastic-scaling]
updated: 2026-11-30
---

# Serverless 计算与冷启动优化 (Serverless-Computing)

**Serverless 计算（FaaS / Serverless Computing）** 以按需自动扩缩容、毫秒至微秒级粒度资源供给与按实际执行计费为核心范式，将基础设施运维与资源预留从开发者侧解耦。然而，随着工作负载从无状态轻量函数演进为**高并发短生命周期容器、异构硬件/加速器调用、严格可串行化有状态 DAG 工作流以及多模型混部 LLM 推理**，传统 Serverless 栈在**内核创建路径、跨层保活池、沙箱隔离边界、跨架构调度及 GPU 显存/功耗管理**上正面临系统性瓶颈。

围绕 USENIX ATC 2026 收录的 10 项代表性研究——[[Mosaic-Serverless-ATC26]]、[[Faastion-ATC26]]、[[Courier-ATC26]]、[[Unipool-ATC26]]、[[XCG-ATC26]]、[[fRAC-ATC26]]、[[FaaSRep-ATC26]]、[[gKSM-ATC26]]、[[Festina-ATC26]] 与 [[HybridFaaS-ATC26]]（并结合同届聚焦 LLM 引擎启动路径的 [[IgniteServe-ATC26]]）——可以看到，Serverless 系统正从单点“预热缓存（keep-warm）”修补，走向**重构内核/驱动/网络原语、打破栈层黑盒以及全栈软硬件协同调度**的深层演进。

OSDI 2026 的四项工作把这一演进推向一个更根本的追问：**到底什么应该是 serverless 的“实例”**。[[Chai-Serverless-Batch-OSDI26]]（Quark）把 serverless 供需下沉到批处理的**单个 task**，[[Holmes-ProcessSnapshot-OSDI26]]（Spice）证明**进程边界**足以支撑近热启动并主张把“沙箱边界”与“快照边界”解耦，[[Arca-OSDI26]] 干脆把**续延（continuation）**做成系统调用使快照粒度再降三个数量级，而 [[vBOIDs-OSDI26]] 从反方向证明容器需要把宿主可见的**调度单元粗化**才能获得 VM 级性能稳定性。四者共同指向一个新论断：**冷启动、隔离与调度粒度是三个本应正交、却被“VM/容器”这一单一抽象强行耦合的决策**。MLSys 2026 的两项测量工作补上了长期被省略的两把尺子：引擎启动的六步分解（[[Breaking-the-Ice-MLSys26]]）与把权重送达新节点的组播路径（[[FaaScale-MLSys26]]）。

---

## 一、问题空间：全栈视角下的六大结构性矛盾

### 1. 突发冷启动路径上的内核锁竞争与跨层保活浪费
- **Cgroup 架构耦合导致的并发启动崩塌**：Azure Functions 轨迹显示约 80% 的应用每天至少经历一次冷启动、单机常现数千容器并发突发（[[XCG-ATC26]] §3.2）。2,000 个 Alpine 容器并发下，超过 40 线程后吞吐即饱和、200 线程时平均启动延迟达单线程的 **40 倍**，根因是 `cgroup` v2 将“层次化配置”与“运行时资源控制”耦合，`cgroup_mutex` 与 `css_set` 两把全局锁串行化了本相互独立的容器创建。而内核预建池（`kpool`）与用户态保活池（`upool`）仅转移而非消除开销：2,000 槽位分别占 **14.2 GB** 与 **23.7 GB** 闲置内存、准备耗时 4.2–8.1 s，突发超出槽位后仍回退到 8.62–11.35 ms（§3.5）。
- **三层云栈嵌套保活引发的隐性成本膨胀**：云平台普遍堆叠 FaaS → CaaS → IaaS 三层，各层互相屏蔽状态并独立维护预置资源（PPRs），使整体基础设施成本膨胀 **2.6×–4.6×**（FaaS 与 CaaS 层分别高达 **2.1×** 与 **6.9×**，[[Unipool-ATC26]] §1）。而 FaaS 容器生命周期 **50% 小于 3 秒、90% 小于 1 分钟**，**75%** 的同池请求间隔大于 1 分钟，调度器却仍为所有空闲预置容器施加 100% 活跃配额预留（§2.4）。

### 2. 强隔离、高密度与 I/O 性能的“不可能三角”
- **进程内共置（LBI）的原生库盲区**：为压缩冷启动而采用语言级隔离（如 GraalVM isolate、V8 isolate）在同一进程内高密度共置调用，但 [[SeBS]] 剖析显示 9 个代表性负载中有 6 个调用 C/C++ 原生库且占据 **51.79%–99.04%** 的执行时间（[[Faastion-ATC26]] §2）。语言隔离无法跨越 FFI 边界，导致**纵向隔离缺失（VDI）**（如 `igraph` 全局状态引发伪共享、`tensorflow` 单实例初始化阻塞并发、共享堆放大 GC 停顿）与**横向隔离缺失（HDI）**（原生库内存越界可直接读写同进程托管堆与其他租户数据）；而单纯用硬件 PKU-MPK 静态绑定调用又受限于 16（x86）/ 8（ARM）个硬件保护域上限（[[Faastion-ATC26]] §2）。
- **弹性云 VM 内部署安全容器的嵌套网络悬崖**：出于多租户安全考虑，平台广泛采用 [[Kata-Containers]] 等 microVM；同时因公有云大规格裸金属启动慢（232.4 s）而云 VM 快 **10.4 倍以上**（22.4 s，[[Courier-ATC26]] §2.2），安全容器常部署在弹性云 VM 内形成 $L_0$–$L_1$–$L_2$ 三层栈。即使通过 PVM 解决 CPU/内存嵌套，传统半虚拟化网络（`virtio-net` / `vhost-net`）因频繁跨层 VM exit 与多次拷贝导致吞吐较原生 `RunC` 暴跌 **91.7%** 与 **61.4%**，在 1 ms QoS SLO 下 `virtio-net` 4 实例混部 P99 延迟飙升至 **115.3 ms**，而硬件两阶段 IOMMU 在主流 x86 公有云普遍缺位（[[Courier-ATC26]] §3）。

### 3. 硬件异构化与软件介导调用的效率失配
- **过早硬件绑定的调度与性能两难**：AWS 实例类型在 2015–2025 年增长 **20×** 至 1,057 种，x86-64（AVX-512/AMX）与 ARM64（Graviton/SVE）并存，同负载跨机型性价比差异可达 **50.8%–61.7%**（[[Mosaic-Serverless-ATC26]] §2）。然而，静态 `CPU-binding` 导致集群严重碎片化（偏好紧缺机型时 P90 调度排队达 **286–433 s**）；保守 `ISA-binding` 损失最高 **40%** 硬件加速且无法跨指令集调度；多目标打包则令存储膨胀至数百 GB（[[Mosaic-Serverless-ATC26]] §2.2、§4.2、§4.4）。
- **微秒级函数的宿主机与 PCIe 控制税**：对微秒至毫秒级计算密集型函数引入 FPGA/ASIC 加速时，宿主机 CPU 的 RPC 收包解析、PCIe DMA 搬运（4 KB 即达 50–100 μs）与 XRT/CUDA API 触发开销（如 10.8 μs）往往匹敌甚至超过计算本身；且请求跨越网络 MTU 分片后，若直接喂给无法廉价上下文切换的加速器，网络分片间隙会引发高达 **25%–40%** 的“调用气泡（invocation bubbles）”（[[fRAC-ATC26]] §2、§3.1）。

### 4. 有状态 DAG 工作流的一致性重试风暴
- 当 FaaS 演进为多步骤 DAG 有状态工作流时，弱一致方案（Saga、AFT）会暴露中间脏状态，而强一致事务系统无论是悲观 2PL（Beldi）还是乐观并发控制（OCC），在检测到冲突后均采取**“整条工作流作废并从头盲目重试”**。在热点争用下，Travel Reservation 负载中最终成功提交的那一次执行仅占端到端总延迟的 **14.6%**（OCC）与 **25.7%**（Beldi），约 **26%** 的请求需要超过 **10 轮**尝试才能提交（[[FaaSRep-ATC26]] §2.2）。

### 5. GPU Serverless 推理的显存冗余、换出停顿与能耗浪费
- **单卡显存墙与海量重复权重**：为避开加载冷启动而常驻模型权重，导致单实例平均显存利用率约 **50%**、峰值计算仅约 **20%**；集群即便采用 ServerlessLLM 仍积累高达 **2000 GB（约 70%）**重复显存，SLInfer 合并相同模型后仍超 **50%**（[[gKSM-ATC26]] §2.1–§2.2）。现有调度层无法跨框架（`vLLM`、`SGLang`、`TensorRT-LLM`）或对共享 **15.2%–81.6%** 基座权重的微调衍生模型实现物理显存共享。
- **纯副本扩缩容导致的模型换出风暴**：依赖纯数据并行（DP）副本扩缩容需 $O(NM)$ 显存，单卡容纳不下多模型时不得不频繁从主机内存换入换出，占 INFless 与 Torpor 总执行时间的 **32%** 与 **21%**（[[HybridFaaS-ATC26]] §3.3）。
- **剧烈波峰波谷下的频率锁死与空间共置能耗冲突**：Serverless 推理流量呈极端波动（Azure Conversation 峰谷比 3.3×，Coding 达 **34.6×**），但现有系统将 GPU 频率锁在 TDP 上限（H100 1635 MHz），白白浪费 **24%–52%** 的 SLO 延迟裕量；而多模型空间共置共享单一设备级全局频点时，高频偏好模型会绑架低频偏好模型，造成额外 **10%–16%** 能耗浪费（[[Festina-ATC26]] §1–§2）。此外模型编译与 CUDA Graph 捕获已占现代 LLM 引擎冷启动的 **48.6%–83.7%**（[[IgniteServe-ATC26]] §2.1）。
- **弹性扩张的第三段：把权重送到新节点本身就是瓶颈**：已有优化集中在「快加载 checkpoint、快初始化运行时、快物化状态、流水并行」四类，却把跨节点分发当成免费。[[FaaScale-MLSys26]] 指出组播才是弹性伸缩的临界路径，且分发尾延迟会直接变成尾部 TTFT；它用块化组播与跨节点流水把 TTFT 缩短 2×（对比 FaaSNet），代价是块大小 b 需离线 profiling 选定且依赖稳定 RDMA 网络。
### 6. 实例抽象粒度与调度可见单元的错配

“serverless 的实例应该多大”仍是一个未解问题，四个方向分别暴露了同一根源：
- **批处理侧：executor 粒度使 33% 的已分配资源空转**。[[Chai-Serverless-Batch-OSDI26]] 指出蚂蚁线上服务只用 **22.0%** CPU、通过超卖额外回收 **26.8%**，但批处理自身的“有效计算比”只有 **67%**；浪费被拆为 **Slot Idle**（executor 生命周期内规格固定）、**Gap Idle**（BSP 要求 stage 内 task 同时完成，混部干扰与硬件异构制造 straggler）、**Start/Stop Idle**（executor 启动超 **6 秒**，为摊薄成本把 `executorIdleTimeout` 从 60 秒延长到数分钟）。而 task 粒度化会把调度事件量放大数个量级（单 stage 峰值并行度 **52,383**，超 10% 的 stage 并行度 >184）。
- **进程侧：VM 边界使恢复工作集膨胀 1.2–3.4×**。[[Holmes-ProcessSnapshot-OSDI26]] 显示 VM 边界快照的活跃内存比函数真实私有页多 **1.2–3.4×**，其中 **19%–50%** 是可共享的非私有页；且 VM 挂起的 guest 时钟跳跃制造 deferred housekeeping storm，即便把函数提到 `SCHED_FIFO` 仍可吃掉响应时间的 **22%–79%**（最多 10 ms）。
- **进程模型侧：进程本身携带大量隐式环境状态**。[[Arca-OSDI26]] 实测 CRIU/Firecracker 级捕获需**几百毫秒**，根因是 fd 表、socket 缓冲、共享映射这类既难序列化又难异地恢复的状态；而元数据重建只能靠 syscall replay——光恢复一个 fd 就可能是 `open`+`lseek`+`dup` 三步，大型运行时需数千次。
- **容器/调度侧：抽象层次断裂反而使“轻量”容器比 VM 慢 80% 以上**。[[vBOIDs-OSDI26]] 实测 Hotel Reservation 容器化后向宿主暴露 **500+** 个可见线程而等价 VM 只有 **50** 个 vCPU，跨核迁移率高一个数量级；Container(Default) 在 **1k RPS** 就崩塌，**而崩塌时系统 CPU 利用率还不到 30%**。

---

## 二、核心机制与技术分类谱系

围绕上述痛点，ATC 2026 的研究在 Serverless 基础设施的五个关键层面上构建了系统级抽象与机制；OSDI 2026 则动在第六层——**实例抽象本身**（见下节 §6）。

### 1. 内核创建快路径与嵌套虚拟化 I/O 直通
- **控制—配置解耦的内核扁平化（[[XCG-ATC26]]）**：在 Linux v6.7.2 cgroup v2 中引入 **XCG domain** 作为层次树叶子边界，域内绕过全局 `cgroup_mutex` 与 `css_set`，以每目录细粒度锁把进程直接关联到自有控制器实例（Flat Mapping），并配**控制器延迟释放列表**、**按需异步初始化**与合并为单次系统调用的 `XCG_MKDIR`/`XCG_ATTACH` `ioctl`。2,048 容器突发下延迟稳定在 **4.96–7.67 ms**（零池化内存代价），Fn 与 OpenWhisk 无预热压测 P99 分别降 **34.4%** 与 **30.0%**（§4–§5）。
- **客体内影子 IOMMU 透明网络直通（[[Courier-ATC26]]）**：不改 $L_0$ 一行代码，把 DMA 隔离从硬件 IOMMU 前移到可信 $L_1$ 的 virtio 提交边界：$L_1$ 维护 $GPA_{L_2} \to GPA_{L_1}$ 影子 IOMMU，数据面在 kick 时把描述符拷到私有快照校验后写入 shadow vring（防 TOCTOU 并支持零拷贝 DMA）。TCP 吞吐较 `virtio-net` 最高提升 **9.36×**，4 实例 CloudSuite 混部稳守 **1 ms** SLO 且比 `RunC` 高 **31.7%**（§4–§5）。

### 2. 进程内原生库隔离与跨层资源超卖池化
- **LBI + 时分复用 PKU 弹性沙箱（[[Faastion-ATC26]]）**：基于 GraalVM Native Image isolates，用 `Javassist` 在部署期把 `native` 方法重写为安全调用门，**仅在跨 FFI 进入原生代码时动态申请并复用硬件 PKU 域**、绑定专用 worker 线程并在 `wrpkru` 后校验寄存器；靠 `dlmopen` 隔离每沙箱原生符号命名空间（消除 `igraph` 伪共享与 `tensorflow` 单实例阻塞）、定制 `dlmalloc`、`libc` ABI 包装与 `seccomp` 过滤保障 VDI/HDI；PKU 域耗尽且估算等待超阈时派 SOCK 风格 CoW 子进程扩容。相比静态 HFI 平均提速 **27.1%**，Azure trace 99 分位端到端延迟比 OpenWhisk 降 **6.9×**、冷启动降 **38%**（§4–§6）。
- **跨层池整合与到达压力感知超卖（[[Unipool-ATC26]]）**：在 [[Kubernetes]] + [[Kata-Containers]] 上把 FaaS 暖容器池下沉合并至 CaaS、并合并 CaaS/IaaS 的 VM 缓冲池，以活跃态 $\mathbf{R}_{\mathrm{active}}$ 与预置态 $\mathbf{R}_{\mathrm{preprov}}$ 联合扩缩容。核心是**到达压力** $AP(p) := T_p / IAT(p)$：对 `idle` 态预置容器按 $F(p)$ 收缩 cgroup 配额实现安全超卖（受 $MRR(p)$ 封顶与稀缺制动保护），并配池多样性 Best-Fit、最少驱逐激活、紧迫度 $E(p) := S(p)/\max(AP(p), \epsilon)$ 驱逐与 AP 感知对冲缓冲。 25-VM 真实集群削减 **82.0%** PPR 核时与 **75.2%** 成本且保持 **100%** 命中率；仿真浪费比 DROPS-P99 降 **95%**（§3–§5）。

### 3. 延迟硬件绑定可移植性与无主机硬件卸载
- **Wasm 用户逻辑 + 原生优化 Tile 延迟绑定（[[Mosaic-Serverless-ATC26]]）**：外部库平均占 [[SeBS]] 执行时间 **89.7%**、用户逻辑极轻，于是把应用拆为跨架构 Wasm 用户 Tile（平均 **92.69 KB**）与 Tile Registry 中按微架构预编译的原生库 Tile；调度后在 `/init` 阶段注入本地库 Tile 为宿主函数，并经基于线性 Wasm Memory 指针重建的**零拷贝 FFI Trampoline** 调用。在 100 节点异构 trace 下 P90 端到端延迟较 CPU/ISA-binding 分别降 **399×** 与 **604×**，全平台二进制存储从 309.8–893.7 GB 降至 **2.2 GB**，计算密集型负载吞吐提升 **20.2%–40.2%**（§3–§4）。
- **无主机 FPGA 远程加速器调用 RAC（[[fRAC-ATC26]]）**：把主机 CPU 与 PCIe/XRT shell 移出数据面（精简硬件 TCP/IP 栈 EasyNet 约占 **45%** LUT/BRAM），以 64 B 请求头在有序字节流上界定调用；在共享片上 BRAM 池重组多片段并设单分片快车道（消除 25%–40% 调用气泡），就绪后经 Eligible RR 与 AXI-Stream 接口触发 run-to-completion 加速器，基于 **ICAP** 实现 **4.12–9.92 ms** 无中断部分重配置。**90 Gbps** 下峰值延迟 **< 7.8 μs**（框架开销 0.16 µs），较 DPDK CPU 与 BlueField-3 DPU 降延 **46%–98%**，CNN 推理整机功耗从 188–250 W 降至 **28–31 W**（§3–§5）。

### 4. 工作流协调驱动的严格可串行化状态管理
- **两阶段工作流协调与函数级选择性重放（[[FaaSRep-ATC26]]）**：构建于 FaaSFlow，把冲突发现与消解分离。第一阶段 OCC 乐观执行并收集函数读写集与 sidecar 端点；校验器以每访问 $O(1)$ 的 `writers` 字段延迟构建**函数级依赖图**并生成有序重试计划，以双边界就绪条件 `Ready(R)`（`PBD` + `PTD`）防上游中止破坏依赖，中止时仅触发至多一轮 `pessimisticRetry`（P99 尝试严格封顶 **3 轮**）；执行层跳过 clean 函数、只重跑 dirty 函数并经限定 **gRPC 快速路径**直推结果。吞吐超 Concord **1.33–8.81×**、Beldi **4.06–41.35×**，Zipf $\theta=1.25$ 下吞吐仅从 104.9 微降至 99.14 rps（§4–§7）。

### 5. GPU Serverless 推理：去重、混合并行与能耗协同
- **CUDA 驱动层透明 2 MB 显存去重（[[gKSM-ATC26]]）**：拦截 `cudaMemcpy`，用主机侧缓存权重算 `xxHash3` 并精确校验，命中后 `cuMemMap` 重映射物理句柄实现**零拷贝加载去重**；周期性卸载稳定页哈希到 GPU CUDA kernel（A100 上 **167.70 GB/s**，比 CPU 快 16.9×），对连续多轮不变的 KV Cache/运行时页纳入 **2 MB** 共享，并在 UVM replayable fault 路径插入轻量钩子由用户态 COW 线程分配私有页。配单卡内复用感知放置（最小化 $\Delta M$）后，4 卡节省 **59.8%** 显存，单卡 4 实例吞吐达原生 vLLM 的 **2.05–2.15×**，2 节点仿真服务率 **99.97%**（vs. SLInfer 78.2%、ServerlessLLM 26.9%）（§3–§4）。
- **DP/PP/TP 混合自动扩缩容（[[HybridFaaS-ATC26]]）**：在 Knative 上用最小 TP 度 $t^*$ 满足 SLO、用负载均衡 PP 压缩单卡显存消除模型换出、留 DP 副本吸收突发；PAController 以 $O(G^2)$ 动态规划在“新增完整副本”与“延长 PP”间求解，配基于剩余可持续吞吐的上限保护路由与三阶段缩容（空闲回收 → 流水线收缩 → 副本合并），底层靠主机常驻副本与 **CUDA IPC**/P2P 加速迁移。换出时间占比压至 **3.5%**，吞吐超 AlpaServe/Torpor/INFless **74%–97%**，P99 降 **99×–147×**（§4–§7）。
- **多时间尺度能耗感知调度（[[Festina-ATC26]]）**：离线构建 `(频率, SM%, 输入长度)` 三维 LUT 并以 5% 缓冲预测输出长度；全局调度器以低于 1 ms 分发到满足 SLO 且预估能耗最低的 GPU，本地调度器以 **Slack Consumption Ratio** 联合无 HOL 乱序组批、每轮以 $O(|\mathcal{F}| \cdot N)$（约 0.1 ms）协同求解 MPS SM 划分与设备频点，集群级在 keep-alive 过期时按 **EWR** 做同频亲和替换与主动缩容。EWR 从 `Aegaeon` 的 5.18 降至 **0.71**（降幅超 85%），相对五种 SOTA 基线最高 **1.56×** 能耗比且维持相近 SLO（§3–§4）。
- **把启动时间变成可预测白盒（[[Breaking-the-Ice-MLSys26]]）**：把 vLLM 启动切成框架自举、tokenizer 初始化、模型加载、`torch.compile`、KVCache profiling、CUDA graph capture 六步，逐项量出各自的标度律（tokenizer 与文件大小 PCC **0.99**、权重加载与模型体积 PCC **1**、CUDA graph 捕获与 batch size 数量 PCC **1**），再为每步单独拟合一个线性回归相加。两个反直觉结论直接可用：Llama3.2-3B 启动 **20.32 s** 中**只有最后两步是 GPU-bound**，换 H100 相对 L40S 在绝大多数步无可测加速（仅图捕获 **1.2×**）；而权重加载只占 **7–10%**，强制从 SSD 读也只让端到端变 **1.04×**。容器化、PyTorch/Python 版本、`--max-model-len` 均未测出差异（负面结果）。
- **把权重分发也纳入弹性路径（[[FaaScale-MLSys26]]）**：PipeCast 把模型切成细粒度 block，基于 binomial pipeline 在超立方体拓扑上组播，每个节点把收到的 block 转给邻居；核心抽象是**动态执行流水线**——节点集合在运行时才确定，凑齐完整模型的节点共同做流水并行，中间结果交换只发生在流水线内部，**完全不搬 KV cache**。k-way 传输顺序让各子组并发传互补 block，凑齐第一个完整模型只需 b/k 个时间步。30 分钟 BurstGPT 片段上累计 GPU 时间比 FaaSNet / NCCL / ServerlessLLM 少 **17.8% / 18.1% / 31.3%**，距「零加载开销」理想仅差 **4.3–18.6%**。

---

## 三、横跨系统栈的技术对比矩阵：从栈内路径到实例抽象

| 论文 | 所在系统层 | 核心抽象 / 粒度 | 关键机制与控制面设计 | 核心量化收益 | 主要适用边界与代价 |
|---|---|---|---|---|---|
| **[[XCG-ATC26]]** | OS 内核（cgroup v2） | XCG domain 扁平映射 + 单系统调用 `ioctl` | 绕过 `cgroup_mutex`/`css_set` 全局锁；控制器延迟释放与按需初始化；深度 1/2 可配 | 2,048 突发稳定 **4.96–7.67 ms**（零额外内存）；Fn/OpenWhisk P99 降 **34.4% / 30.0%** | 需作为传统树叶子；容器运行时/监控工具需适配 `ioctl` 接口 |
| **[[Courier-ATC26]]** | 嵌套虚拟化 I/O（$L_1$ VM） | 影子 IOMMU + 影子 Virtqueue（页钉住与快照） | $L_1$ 内核态 Direct Kick、只读 Used-Ring/Flags 透传、增量描述符清理 | $L_0$ 零改动，TCP 吞吐较 `virtio-net` 增 **9.36×**；4 实例混部稳守 **1 ms** SLO | 受限于分配给 $L_1$ 的 PCI/ENI 数量；强耦合 virtio 1.0 split queue；回收遇在途请求终止 $L_2$ |
| **[[Faastion-ATC26]]** | 进程内运行时（GraalVM LBI） | 按需时分复用 PKU 域 + `dlmopen` 沙箱 | FFI 字节码调用门、独立 worker 线程、`seccomp` 拦截、超时派 CoW 子进程 | 较静态 HFI 增 **27.1%**，128 并发 `pagerank` 提至 **70%**；Azure P99 降 **6.9×** | 原型仅限 JVM；Python C 扩展需改头文件，CLI 多进程不适用；高频系统调用约降 **24%** 吞吐 |
| **[[Unipool-ATC26]]** | 集群跨层控制面（K8s/Kata） | 到达压力 $AP(p)$ 感知的统一 PPR 池 | 合并 FaaS/CaaS/IaaS 池；仅超卖 `idle` 容器（`MRR` + 稀缺制动 + 紧迫度驱逐 + 对冲） | 真实集群 PPR 核时 **-82.0%**、成本 **-75.2%**（100% 命中）；仿真浪费降 **95%** | 依赖一云多态信号可信与差异计费对齐；冷池突发有约 200 ms cgroup 恢复与重调度风险 |
| **[[Mosaic-Serverless-ATC26]]** | 编译打包与异构调度 | Wasm 用户 Tile + 原生优化库 Tile | `/init` 懒加载本地库并经零拷贝 FFI Trampoline 注入；软偏好跨 ISA 回退调度 | 100 节点 P90 延迟降 **399×–604×**；总存储从数百 GB 压至 **2.2 GB**；计算提速 **20.2%–40.2%** | 假设重标准库轻逻辑；图遍历等重 Wasm 计算慢高达 **27.1%**；原生 Tile 与宿主共享地址空间 |
| **[[fRAC-ATC26]]** | 无主机硬件数据面（FPGA） | 远程加速器调用（RAC）+ 共享 BRAM 重组池 | 去主机/PCIe 精简硬件 TCP 栈、64 B 请求头、单分片快车道、4.12–9.92 ms ICAP PR | **90 Gbps** 下延迟 **< 7.8 μs**；较 CPU/DPU 降延 **46%–98%**；整机功耗降 **6–8×** | 限定于无状态片上流式算子；依赖持久 TCP 与自定义头部；扩缩与路由依赖外部控制面 |
| **[[FaaSRep-ATC26]]** | 分布式事务工作流引擎 | 校验期函数级依赖图 + `Ready(R)` 双边界 | 首次 OCC 采集读写集、有序并发重试、最多一轮悲观回退、跳过 clean 函数 + gRPC 快速路径 | 吞吐超 Concord/Beldi **1.33–8.81× / 4.06–41.35×**；P99 尝试 **$\le 3$ 轮** | 依赖稳定静态访问集与无不可逆副作用；低负载高应用中止率下批串行提交增延迟 |
| **[[gKSM-ATC26]]** | CUDA 驱动层与节点放置 | 2 MB VMM 物理页去重 + 复用感知调度 | `cudaMemcpy` 零拷贝去重、GPU 批量 `xxHash3`、UVM 钩子 + 用户态 COW、最小化 $\Delta M$ 放置 | 4 卡降显存 **59.8%**；单卡 4 实例吞吐 **2.05–2.15×**；2 节点服务率 **99.97%** | 限单卡内去重与连续 2 MB 对齐权重；6–8 并发 COW 触锁瓶颈；跨租户共享存侧信道风险 |
| **[[HybridFaaS-ATC26]]** | GPU Serverless 集群扩缩容 | 最小 TP + 均衡 PP + 突发 DP 混合配置 | $O(G^2)$ 动态规划扩缩、容量上限负载感知路由、三阶段缩容、CUDA IPC/P2P 权重重配置 | 换出时间占比从 21%–32% 降至 **3.5%**；吞吐超三基线 **74%–97%**；P99 降 **99×–147×** | 提前锁定最小 TP；需主机 DRAM 常驻模型副本；未显式编码跨节点拓扑与变长 KV 波动 |
| **[[Festina-ATC26]]** | GPU 共享与能耗控制面 | 3D LUT + Slack 评分 + EWR 整合 | 全局最低能耗分发（< 1 ms）；本地无 HOL 组批与 SM–DVFS 联合扫描；keep-alive 触发 EWR 替换 | EWR 降 **> 85%**（至 **0.71**）；相对五基线最高 **1.56×** 能耗比，维持相近 SLO | 聚焦单卡可容纳多模型（3B–14B）；MPS 不隔离 HBM 带宽/L2；离线 LUT 难覆全动态批特性 |
| **[[Chai-Serverless-Batch-OSDI26]]** | 批处理调度平面（Spark Core + 集群） | **task 即函数**：1 核/3 GB 的短命实例 | Slots Ring 把调度退化为 O(1) 入队/出队；QuotaManager 先谈判后调用；`sfork` 模板 + 字节码随 payload 下发 + 非关键组件懒加载 | 冷启动 **6078 ms → 626.53 ms**（降 **89.7%**）；TPC-H 资源降均值 **56.01%**；24 h 回放 CU **-26.5%** | 冷启动仍差 6 倍；≤1K CU 的轻量 job 有 **3.4%** CU 回退；QM 仍是单 leader |
| **[[Holmes-ProcessSnapshot-OSDI26]]** | OS 原语（快照格式 + VMA + LibOS） | 进程边界 + **页级稀疏 overlay**（SHELF） | `reexec()` 并入地址空间；`spliceVMA` + 离线预平衡 B⁺ 区间树；replay 改为对象级批量重建 | 端到端 **0.6–18 ms**（比 FaaSnap\* 低 17%–96%）；元数据恢复 **0.9–7.5 ms**（CRIU\* 最差 **749 ms**） | 元数据批量恢复靠 Junction LibOS；file-backed 页依赖静态路径假定；并发只测到 25 |
| **[[Arca-OSDI26]]** | OS 结构（过程导向内核） | **continuation**（唯一新增系统调用 `call_cc`） | 无 fd 表、只剩内存与寄存器的 Process；effect handler + 每云厂商一个 API adapter；functional-but-in-place 避免拷贝 | 捕获**恒定 2.55 µs**（与内存无关）；256 路创建 **30 µs**（Wasmtime **200 µs**）；局部性吞吐 **9.42 → 557.3 req/s** | 需复制时随内存线性增长；禁共享内存线程；socket 状态无法装进续延 |
| **[[vBOIDs-OSDI26]]** | 内核调度器（CFS 补丁） | **BOID**：容器级 vCPU（同 BOID 内线程严格串行） | 差分聚合 PELT + 两阶段 lazy 迁移 + elephant BOID 委派；`cpu.boids` 运行时改 N | Social Network **5k RPS**（Firecracker 3k）；迁移减 **85%**；K8s 可见单元 **359 → 31** | N 需按容器并发手工选定；N=1 的容器遇 elephant 无法调；绑定 CFS 难维护 |
| **[[Breaking-the-Ice-MLSys26]]** | 推理引擎内部（vLLM 启动路径） | 六个可独立标度的启动步骤 | 逐步线性回归的**白盒可加预测器**（而非黑盒端到端拟合） | Llama3.2-3B 启动 **20.32 s**，预测 MSE **2.42 s**；权重加载仅占 **7–10%** | 仅覆盖非 MoE 模型；需数小时采样；不提供加速手段只提供尺子 |
| **[[FaaScale-MLSys26]]** | 无服务器视图的集群分发面 | 运行期才确定的**动态执行流水线** | 块化组播（binomial pipeline）+ k-way 传输顺序 + 跨节点流水并行 | 扩缩容比 FaaSNet 快 **2×**；累计 GPU 时间少 **17.8%–31.3%**；距零加载仅差 **4.3%–18.6%** | 块大小 b 需离线选定；依赖稳定 RDMA；只测了 Llama-2 7B/13B/70B |

### 6. 实例抽象的四级下移与一次反向上移

ATC 2026 的十项工作几乎全部在**保留原有实例形态**（容器/microVM/函数/GPU 实例）的前提下优化栈内路径，而 OSDI 2026 的四项工作直接改写了“实例”本身，构成一条粒度谱系并末端出现一次**反向上移**：

- **executor → task（[[Chai-Serverless-Batch-OSDI26]]）**：关键不在“变小”而在**控制面不被小粒度打爆**。**Slots Ring** 只保存“当前允许被调度的 task”并在有空位时 refill，把关键路径从 $O(M\cdot N)$ 的 task–executor 匹配退化为每事件 $O(1)$，环大小直接充当全局并行度旋钮；**QuotaManager** 用“先谈判后调用”省掉大量“因资源不足被拒”的失败调用；**全异步三段解耦**让 refill（500 ms）、grant（3 s）与 invoke（500 ms）独立。快速供给靠 **`sfork` 模板**（先把模板 VM 收敛到单线程可运行，规避多线程 `fork()` 陷阱）、**字节码随 payload 下发**与非关键组件懒加载。调度的目标函数也是反直觉的：最小化各节点“已分配/有效容量”的**方差**而非单节点装箱率，因为 BSP 要求 stage 内 task 同时完成。
- **VM → 进程（[[Holmes-ProcessSnapshot-OSDI26]]）**：两个内核原语把快照文件变成“进程快照的 ELF”。**SHELF** 把工作集页按**访问局部性**紧随头部连续排布，每个 program header 可声明主 backing 来自另一文件、并描述文件内**不连续**的 overlay 区间；**`spliceVMA`** 表示混合来源映射，每个 header 配一棵离线预平衡的 **B⁺ 区间树**（连续数组存放，内核可直接当只读结构用）——本质是“应用原始页表的压缩只读表示”。`reexec()` 同步路径只做三步（发私有工作集读、在读在飞时批量建 spliceVMA、按 trace 预置首批 PTE），且**主动预置 PTE 而非依赖 minor fault**；元数据借 Junction LibOS **按对象序列化**，恢复路径跑在 LibOS 的“内核侧”，无需像 CRIU 在已运行进程内错开自身布局。
- **进程 → 续延（[[Arca-OSDI26]]）**：Process 只剩 `page_table`、`register_file` 与 `descriptors`——**没有 fd 表**；新增原语只有 `call_cc`；副作用改为返回 **effect**，由用户态 API adapter 翻译成云厂商原生调用。因为 `call_cc` 借用 Koka 的 **functional but in-place**，把续延当回调立刻用的场景是**原地**的且**不复制**——这正是 2.55 µs 常数时间的来源。
- **反向上移：线程 → BOID（[[vBOIDs-OSDI26]]）**：BOID 内部维护自己的 runqueue 并强制“同时最多一个线程在物理核上执行”，于是 N 个 BOID 等价于 N vCPU 的 VM 且**无需**反应式带宽配额。最漂亮的是**热路径零改动**：线程加入 BOID 时只把 allowed-CPU 掩码限到 BOID 当前所在核，`is_cpu_allowed()` 自动完成边界强制；搜索空间从 $O(T)$ 压到 $O(N)$，迁移用“均衡路径只对 `boid->new_cpu` 做一次 CAS、物理迁移推到 `finish_task_switch`”的两阶段 lazy 协议，并以 **elephant BOID 委派**把“容器内部有倾斜”的信号交回容器内均衡器。

四者其实在解同一个问题：**应用内部并发与宿主可见单元之间的抽象泄漏**。Quark 泄漏为调度事件爆炸，Spice/Arca 泄漏为“快照必须包含整台机器”，vBOIDs 泄漏为迁移风暴；四条路径分别是“加大控制面带宽”、“换快照格式”、“换进程模型”与“减少可见单元”。

---

## 四、跨论文深度对比：共识、演进与架构张力

### 1. 共识：告别黑盒“盲目池化与重试”，全面转向语义与状态驱动
多项不同层面的研究得出了高度一致的否定性结论：**依赖历史均值的黑盒缓存、静态预留或盲目全量重试已不再适用高突发异构 Serverless**。
- 在资源保活维度，[[Unipool-ATC26]] 实证传统基于历史访问的 LRU/LFU/GD（FaasCache）在三层嵌套下导致高达 6.9× 冗余，提出以融合冷启动窗口与到达间隔的 $AP(p)$ 驱动主动超卖与驱逐；[[XCG-ATC26]] 定量拆解证明 `kpool`/`upool` 在 2,000 槽位时浪费数十 GB 内存且突发溢出即失效，唯有消除内核全局锁才能治本；[[Festina-ATC26]] 则在实例 keep-alive 过期时刻用 EWR 频率亲和整合替代被动的静态保活。
- 在状态与模型管理维度，[[FaaSRep-ATC26]] 打破 OCC/2PL“全废重跑”惯性，把首次失败执行转为构建函数级依赖图的精准线索；[[gKSM-ATC26]] 与 [[HybridFaaS-ATC26]] 共同揭示“完整副本常驻 + 换入换出”在多模型场景会引发 50%–70% 显存冗余与 21%–32% 换出空转，必须转向驱动层页去重或跨卡并行切分。

### 2. 共识：“重库轻逻辑”与“多阶段分离”成为运行时重构的共同前提
[[Mosaic-Serverless-ATC26]]（外部库占 89.7% 执行时间、43.5% 包体）与 [[Faastion-ATC26]]（原生库占 51.79%–99.04% 执行时间）均独立基于 [[SeBS]] 基准得出同一结构性发现：**现代 Serverless 函数的计算重心在原生依赖库，而非用户业务逻辑**。这一共识直接驱动两类机制将用户逻辑与原生库解耦以分别施治。同样在 AI/工作流侧，[[FaaSRep-ATC26]] 在工作流内部区分 clean 与 dirty 节点消除冗余计算，[[Festina-ATC26]] 与 [[HybridFaaS-ATC26]] 则围绕 Prefill/Decode 访存特征分化与并行策略刚性差异实施分层调度。

### 3. 张力一：原生库加速的“跨界安全性”与“可移植性”二选一（[[Mosaic-Serverless-ATC26]] vs. [[Faastion-ATC26]]）
面对相同的“重原生库”问题，两篇同届工作在架构边界上走向了截然相反的权衡：
- **[[Mosaic-Serverless-ATC26]] 优先性能可移植性与存储密度**：将用户代码放入 Wasm 沙箱、把原生优化库作为宿主机函数动态注入，换来跨 x86/ARM 调度与存储缩减百倍的红利；但原生库 Tile 以 host code 运行在 Wasm 沙箱之外并直接读写线性内存（§3.1.2），进程内缺乏隔离防线，自定义库 Tile 的内存漏洞可穿透宿主进程，只能依赖外层容器或 microVM 兜底。
- **[[Faastion-ATC26]] 优先同进程原生库隔离**：通过 LBI + 时分复用 PKU + `dlmopen` 把原生库关进硬件内存域，消除跨库伪共享与越界读写（VDI/HDI），却与宿主指令集与 JVM 运行时强绑定，高频跨 FFI 时仍付约 24% 吞吐代价，且不兼容跨 ISA 调度或 `fork+exec` 型 CLI 依赖（如 `ffmpeg`）。二者高度互补，直指“Wasm 用户代码 + PKU 沙箱化原生库 Tile”的融合方向。

### 4. 张力二：隔离强度、启动弹性与 I/O 效率的梯度光谱（[[Faastion-ATC26]] vs. [[Courier-ATC26]] vs. [[fRAC-ATC26]]）
三项工作在“用什么硬件边界隔离多租户”上代表三个量级的取舍：**单进程硬件域**（[[Faastion-ATC26]]，内存占用比 OpenWhisk 降 47%、亚毫秒扩展，但信任内核与语言运行时且不防微架构侧信道）；**嵌套虚拟化强隔离**（[[Courier-ATC26]]，坚持 microVM 内核独立边界与弹性云 VM 快速交付，以 $L_1$ 影子 IOMMU 恢复近原生网速并保证 1 ms SLO，但受制于宿主暴露给 VM 的 ENI/PCI 配额与回收在途页时的容器强制终止惩罚）；**物理无主机卸载**（[[fRAC-ATC26]]，靠物理 FPGA PRR 槽位与非抢占式完整请求队列得到 **< 7.8 μs** 与强性能隔离，但剥离了 OS 与通用软件栈，仅适用片上可容纳的无状态流式算子）。

### 5. 张力三：GPU Serverless 的三重维度碰撞——显存密度、跨卡切分与能耗约束（[[gKSM-ATC26]] vs. [[HybridFaaS-ATC26]] vs. [[Festina-ATC26]]）
三项面向 GPU Serverless 推理的工作既彼此增益又存在隐含张力：
- **单卡共享（[[gKSM-ATC26]]）vs. 跨卡切分（[[HybridFaaS-ATC26]]）**：[[gKSM-ATC26]] 在驱动层以零框架修改消除单卡内同族/跨框架模型冗余，但止步于单卡，无法解大模型单卡装不下或微调变体全异构时的容量墙，且对不同 TP 切分后的权重布局命中率会下降；[[HybridFaaS-ATC26]] 以动态 PP/TP 突破单卡容量并把换出降至 3.5%，却引入跨卡通信耦合，也未利用跨衍生版本的显存页重叠。
- **高密度打包与频率绑架冲突（[[gKSM-ATC26]] / [[HybridFaaS-ATC26]] vs. [[Festina-ATC26]]）**：前两者的复用感知放置与优先饱和时间共享都致力于把更多实例紧致共置到更少 GPU；但 [[Festina-ATC26]] 实证指出，缺乏频点感知与阶段协调的盲目共置会让高频模型绑架低频模型并产生高达 5.18 的 EWR 浪费（额外 10%–16% 能量）。因此理想的 GPU Serverless 调度器需同时优化**显存去重亲和（$\Delta M$）、并行拓扑弹性（TP/PP/DP）与能耗频率亲和（EWR）**，且这些集群级工作均依赖 [[IgniteServe-ATC26]] 的引擎编译与图捕获优化来压低“权重就绪之后”的残余长尾。

### 6. 张力四：同一届会议对“粒度该往哪走”给出相反答案（[[Chai-Serverless-Batch-OSDI26]] / [[Holmes-ProcessSnapshot-OSDI26]] / [[Arca-OSDI26]] vs. [[vBOIDs-OSDI26]]）

- **小粒度不是单调收益**。Quark 的 task 级供给把冷启动从 **6078 ms** 降到 **626.53 ms**，但 24 小时回放里仍有 **3.4%** 的 job 出现 CU 回退，且集中在 ≤1K CU 的轻量档（作者以“该档只占总 CU 的 1.0%”淡化，但在以 BI/adhoc 小查询为主的租户中它可能是主体）。这与 ATC 2026 侧 [[Unipool-ATC26]]、[[XCG-ATC26]] 对“池化 + 细粒度化”的乐观结论构成对冲：**粒度下移有一个由固定开销决定的下界，而不同层次的下界相差三个数量级**——Quark **626 ms** ≫ Spice **0.6–18 ms** ≫ Arca **2.55 µs**。
- **轻量抽象未必更快**。[[vBOIDs-OSDI26]] 的核心反例是“容器反而比 VM 慢 80% 以上”且崩塌时系统 CPU 不到 30%，直接挑战“容器 = 轻量 = 更适合 serverless”的默认假设；与 [[XCG-ATC26]] 把 2,048 容器启动压到 **4.96–7.67 ms** 并列可看出：XCG 治**创建**开销、vBOIDs 治**运行期**稳定性，容器作为 serverless 载体的问题从来不在“启动慢”一项。vBOIDs 还明确指 cgroup `cfs_quota_us` 不是答案——quota=2.0 CPU 的容器可合法地在 **100 核上跑 20 ms**，突发恰好打碎局部性。
- **快照边界与沙箱边界应当解耦**。Spice 的论点最锋利：用 VM 做隔离不意味着用 VM 做快照边界。这与 ATC 2026 侧把嵌套 microVM 快照恢复到极限的 [[PAVE-ATC26]]（`EPT02` 预构建，单 VM 快 3.30×）、[[Joseph-ATC26]]（RDMA 零拷贝，缺页 **4.5 µs**）形成**路线级分歧**：后者把 VM 边界当既定前提做极致工程，前者主张换掉这个前提。短期二者共存（PAVE/Joseph 无需改应用与运行时），长期看 Spice 的“**0.6–18 ms** + 共享 19%–50% 非私有页”论证更难被反驳。
- **Arca 与 Spice 对“进程边界是否可救”给出相反答案**。Arca 以“CRIU 级捕获需几百毫秒”为立论前提，Spice 却把同一边界的元数据恢复做到 **0.9–7.5 ms**，部分削弱了这一前提（Arca 的三个数量级优势仍成立）。更值得比较的是成本位置：Spice 把成本放进**内核与格式**（7.1 KLoC 内核模块 + 7.4 KLoC 工具链），Arca 把成本放进**程序模型**（禁共享内存线程、socket 装不进续延、WASI shim 需两周人力）——“改系统”与“改程序”的经典对立。

---

## 五、开放挑战与演进趋势

1. **构建“Wasm 可移植逻辑 + 硬件沙箱化原生 Tile”的统一安全运行时**：结合 [[Mosaic-Serverless-ATC26]] 的跨架构 Tile 延迟绑定与 [[Faastion-ATC26]] 的 PKU 时分复用及命名空间隔离（以及扩展至 Python/Node.js C 扩展），既消除原生库 Tile 越界危及宿主进程的安全隐患，又保留百倍存储去重与跨 ISA 调度弹性。
2. **高密度安全容器控制面与无主机数据面的全栈融合**：把 [[XCG-ATC26]] 的内核扁平化路径、[[Unipool-ATC26]] 的跨层 AP 感知超卖（配防虚报的差异化计费），与 [[Courier-ATC26]] 的可信客体直通（突破单 VM 的 ENI/PCI 配额并平滑处理超售回收）及 [[fRAC-ATC26]] 的无主机硬件加速闭环打通，实现从微秒级硬件函数到通用安全容器的无缝分层供给。
3. **跨租户物理共享下的侧信道防御与工作流动态性扩展**：在 [[gKSM-ATC26]] 等驱动层物理页去重系统中，如何兼顾跨租户显存复用红利与 KV Cache 提示词侧信道/写时延隔离仍待突破；而在有状态 Serverless 领域，如何让 [[FaaSRep-ATC26]] 的工作流协调机制应对高度动态的数据依赖分支，并在低负载高应用中止率下避免跨批串行提交拖累延迟，是下一步重点方向。
4. **“显存去重 × 混合并行 × 能耗调频 × 引擎快启”四维一体的 GPU Serverless 调度平面**：当前 [[gKSM-ATC26]]、[[HybridFaaS-ATC26]]、[[Festina-ATC26]] 与 [[IgniteServe-ATC26]] 分别攻克了单卡页去重、跨卡 DP/PP/TP 扩缩容、MPS+DVFS 能耗调度与引擎启动 DAG 并行化。未来亟需统一控制平面，在感知长上下文动态 KV Cache 波动、跨节点 NVLink/网络拓扑以及 PD 分离链路的前提下，联合求解显存、算力、能耗与冷启动延迟的全局最优解。
5. **把“隔离 / 快照 / 调度”三个决策真正拆开**：[[Holmes-ProcessSnapshot-OSDI26]] 已把进程边界恢复做到 **0.6–18 ms**，[[vBOIDs-OSDI26]] 已让容器获得 VM 级调度稳定性，但两者尚未组合——「进程边界快照 + 粗粒度调度单元 + 独立沙箱边界」在当前文献里仍是空白。具体障碍有三：Spice 的元数据批量恢复靠 Junction LibOS，在 runc/[[Firecracker]] 上需重写内核 per-process 数据结构的恢复路径；vBOIDs 的 N 需人工选定，而按需函数根本没有人来选；两者组合还需要一个能同时表达“这个函数要 2 个 BOID、一个进程快照、一个 microVM 隔离域”的部署接口。
6. **小粒度化的负收益区间与自动调参**：[[Chai-Serverless-Batch-OSDI26]] 的 **3.4%** CU 回退与 [[Holmes-ProcessSnapshot-OSDI26]] 相对热调用仍慢 **1.01–6.34×** 共同说明粒度存在由负载特征决定的最优点；但 Quark 靠人工选定 1 核/3 GB 槽位、vBOIDs 靠“运维会像选 vCPU 那样选 N”、Spice 的预取 trace 靠迭代到稳定，都把调参留给了人。**如何从部署期负载轨迹自动推导实例粒度与快照策略**，是 serverless 平台下一个真正的控制面课题。
7. **冷启动预算应如何跨层分配**：[[Breaking-the-Ice-MLSys26]] 把引擎启动拆成六步后发现 **90% 以上时间与 GPU 无关**（Llama3.2-3B 的 **20.32 s** 里只有 KV profiling 与 CUDA graph capture 是 GPU-bound），而 [[FaaScale-MLSys26]] 把分发压到了距「零加载」仅 **4.3%–18.6%**。两者叠加意味着优化重心应按层重排：先治引擎内部的 CPU 路径（编译、图捕获、框架自举），再治集群分发，最后才治权重 I/O；而目前只有单层测量，缺一张跨越内核/运行时/集群三层的启动预算表。
