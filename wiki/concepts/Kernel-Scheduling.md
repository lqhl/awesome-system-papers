---
type: concept
title: 内核与系统调度 (Kernel & System Scheduling)
aliases: ["Kernel Scheduling", "CPU Scheduling", "Scheduling Abstraction", "In-Kernel Scheduling"]
tags: [cpu-scheduler, scheduling-abstraction, sched-ext, ebpf, tail-latency, virtualization, kernel-tuning, gpu-kernel]
updated: 2026-11-30
---

# 内核与系统调度 (Kernel & System Scheduling)

**内核与系统调度**是把有限的 CPU 时间与核分配给相互竞争的实体，并为此定义「什么算一个实体」「什么算一次分配」「不公平到什么程度可接受」。OSDI 2026 的七项工作共享一个诊断：**现代系统里的调度器认识的对象错了**——它看到线程与 tick，看不到交互会话、RPC 消息、eBPF 调用、内存停顿、空闲指令与它自己写死的性能常量。于是本届的核心动作不是换算法，而是**重新定义被调度对象与目标**。同一条诊断在 GPU 侧同样成立，只是对象换成了 kernel 与 tile：编译器看到的是 kernel 边界，看不到可重叠的细粒度事件、数据相关依赖，也看不到硬件实际能排多深的队列。

本页与 [[eBPF]] 的分工：[[eBPF]] 讨论 eBPF 作为可编程基础设施的 verifier、安全与多租户治理，本页讨论**被 eBPF 承载的执行片段如何被调度**（[[PeeR-OSDI26]]、[[Xiao-MobileCPUSched-OSDI26]]）；与 [[Serverless-Computing]] 的分工：后者讨论冷启动与资源池化，本页讨论运行期的 CPU 分配与语义传播；与 [[ML-Compilers-and-Kernels]] 的分工：后者讨论内核生成与数据流优化本身，本页讨论**内核内部的调度单位与发射顺序**（[[Event-Tensor-MLSys26]]、[[FlashAttention-4-MLSys26]]）。

---

## 概念定义与问题空间

### 1. 抽象断裂：容器比 VM 慢 80%

高密度部署（Alibaba RunD 单节点 **2,500+** 容器、启动 **200+/s**）里出现反直觉现象：**「轻量」容器的性能反而比完整 VM 差 80% 以上**（[[vBOIDs-OSDI26]] §1）。原因是容器把内部并发直接泄漏给宿主内核——Hotel Reservation（24 微服务）容器化后产生 **500+** 个 host 可见线程，而同负载 VM 只有 **50** 个 vCPU；**跨核迁移率高一个数量级**，Container(Default) 在 **1k RPS 崩塌**而 VM 能撑过 **4k RPS**，且崩塌时**系统 CPU 利用率不到 30%**（§2.1，图 1–3）。

### 2. 语义鸿沟：内核看不见「用户在乎什么」

移动端指标不是吞吐而是 QoE，120 Hz 屏要求每 **8.3 ms** 出一帧（[[Xiao-MobileCPUSched-OSDI26]] §2）。但 EAS 依赖 PELT/WALT 的历史利用率推断任务重要性，对「短命的交互突发」既太慢也不准——一个阻塞在 Binder 回复上的 UI 线程在利用率视角下比后台计算线程更「轻」。更糟的是 Linux 的优先级继承只覆盖本地 futex 与 `rt_mutex`，**不覆盖 Binder IPC 与跨 cgroup 边界**（§2.3）；而典型高端 SoC 只有 **1–2 个** prime 核，调度决策是零和的。

### 3. 归因错误、不可抢占与字节流抽象

[[PeeR-OSDI26]] §2 指出 softirq 里消耗的时间被记在被中断的用户态进程账上，eBPF 程序本身对调度器**不可见**：50/50 公平共享下用户态 KeyDB 被正确限流，Redis-KFlex 却占用 **90% CPU**（配额只有 50%）；不可抢占进一步放大尾延迟，bimodal 负载下其 p99 比「有 5 µs 抢占片」的理想系统差 **7.4×**。静态分析 7 个真实 eBPF 应用证伪了「softirq 里的工作又快又均匀」：单个 Cilium 程序就有 **7,622 条指令、233 个 helper 调用点**（表 1）。

同类错位在 RPC 侧是「字节流 vs 消息」：POSIX 把无结构字节流暴露给用户态（[[Rakaia-OSDI26]] §2.1），排队论仿真（20 核、Poisson 到达）给出边界：**CP**（连接分区 FIFO）即使 **5,000** 连接也难均衡；**CS**（连接共享 FIFO）消除连接间 HOL 但保留连接内；**CS-5,000 几乎等同 MS**（消息共享）——但集中式 MS 的实现开销必须足够低。

### 4. 不可见状态与不可测的调度器

空闲也是干扰源：[[MwaitSched-OSDI26]] §1 报告三个区域 CPU 利用率都很低，超卖率却被卡在 **1%**；以「steal time > 5%」为阈值，同样低利用率下越阈 VM 比例相差**一个数量级以上**——**利用率与干扰解耦**。根因是 `mwait` 在虚拟化下对 hypervisor 不可见：passthrough 的 vCPU 从不做可调度让出，在宿主看来始终 100% 忙。受控实验里，一个只执行 `mwait` 的空闲 vCPU 也能把同核延迟关键负载的尾延迟抬高最多 **3×**（图 4）。

调度器自身也不可测、不可调。[[kSTEP-OSDI26]] §3 对 2020 年以来 `kernel/sched/` 的 **232 个 bug-fix commit** 分类：仅 **15%** 表现为崩溃或挂起，**47%** 是实现与策略错位，**73%** 不产生任何 warning；**90%** 需要特定负载行为，**45%** 在主线潜伏超过一年。[[Xkernel-OSDI26]] 则指出内核遍布性能常量：`BLK_MAX_REQUEST_COUNT` 从 32 抬到 **128** 使 HDD 读提升 **7×**、写提升 **54×**，而在 NVMe 上从 32 降到 **1** 减少 **12%** I/O 等待 CPU——**同一个常量两个方向都是最优**。

### 5. kernel 边界：被强加的调度单位，与看不见的并行
GPU 侧的错位是「kernel 与 tile」：宿主 CPU 顺序发射一次启动需 **5–10 µs**，而最快的 kernel 本身只需 2 µs，一个 decoder 层在 H100 上被切成 10 个 kernel、32 层就是 320 次调用（[[Dataflow-Is-All-You-Need-MLSys26]] 的对照组），启动开销直接主导；更关键的是 kernel 边界强加的隐式同步——后一个 kernel 往往只依赖前一个的部分结果，本该重叠却被边界挡住。已有三条缓解路径各留一半缺口：CUDA Graph 保留 kernel 边界、看不到 kernel 间并行；融合仍以 kernel 为单位；megakernel 方向正确但处理不了动态形状与 MoE 的数据相关控制流，且用全局内存计数器做依赖追踪时同步开销超过 **200 µs**，在亚毫秒推理里占延迟预算 **20% 以上**。这条瓶颈在最具体的运维数字上看得最清：[[Event-Tensor-MLSys26]] 实测同一模型预热需 vLLM **123 s** / SGLang **583 s**，而「编译一个形状通用的持久 megakernel」只需 **35 s** 加载。

---

## 核心机制与技术分类

| 论文 | 调度对象的重定义 | 目标 | 核心机制 | 关键量化 |
|---|---|---|---|---|
| [[vBOIDs-OSDI26]] | 线程 → **BOID** | 稳定性 | 串行不变量 + 零成本层级 PELT + 惰性迁移 | 迁移 **−85%**；5k RPS vs Firecracker **3k**；p95 **>4,000 ms → <500 ms** |
| [[Xiao-MobileCPUSched-OSDI26]] | 线程 → **交互会话** | QoE | RT 与 CFS 之间的 VIP 类 + 依赖链传播 | 冷启动 **−14.8%**；生产异常 **−24.9%–35.7%** |
| [[PeeR-OSDI26]] | softirq 批次 → **单次 eBPF 调用** | 尾延迟/公平 | 验证器不变式导出的协作抢占 | 抢占恢复 **247 ns**；GET p99 **−19.8×** |
| [[Rakaia-OSDI26]] | 连接 → **消息** | 尾延迟 | softirq 内 strparser + P2C + 窃取 | **160 KQPS** vs TCP-CS **40 KQPS**；gRPC-Go **1.56×** |
| [[MwaitSched-OSDI26]] | pCPU 占用 → **空闲语义** | 超卖密度 | 双路径 + 双峰分类器 + mwait-proxy | 超卖 **1.0% → 20.3%**；告警 **−61.5%** |
| [[kSTEP-OSDI26]] | 事件序列 → **带时间戳的事件序列** | 可测性 | `tick_until` + 三噪声源消除 | **≤20 事件/47 LoC**；发现 **4 个**新 bug |
| [[Xkernel-OSDI26]] | 函数 → **临界跨度 CS** | 可调性 | 符号执行 + 合成状态更新 + 安全跨度 SS | 140 常量中 **99.3%** 可控；开销 **<1%** |
| [[Event-Tensor-MLSys26]] | kernel 批次 → **tile 任务 + Event Tensor** | 细粒度并行 | 把 event 提升为编译器 IR 的一等张量（符号形状 + 索引表达式） | MoE 上动态调度比静态高 **4.0%**；预热 **35 s** 对 vLLM **123 s** / SGLang **583 s** |
| [[Dataflow-Is-All-You-Need-MLSys26]] | 内核调用序列 → **外层循环 + 数据可用性** | 消除同步 | KernelLooping 折核 + BatchStreaming 拆层边界批同步 + 硬件图编排 | 几何平均 **1.6×**；每 token 内核调用降到 **4 次** |
| [[DynaFlow-MLSys26]] | 算子 → **micro-batch 级就绪子图** | 通信/计算重叠 | `split` / `get_ready_ops` / `execute` 三原语 + 零拷贝预分配 | NanoFlow 最高 **1.29×**；用静态阈值取代运行时判断跌到 **0.35×** |
| [[FlashAttention-4-MLSys26]] | 线程块 → **LPT 排序后的固定工作量单元** | 尾块负载均衡 | 按工作量排序发射 + 独立的 correction warpgroup | LPT 单独带来 **4%–14%** FLOPS；对 cuDNN 最高 **1.3×** |
| [[SwiftGS-MLSys26]] | 排序 key → **按深度预排后免深度 key** | 冗余消除 | early-sorting + 离线一次自适应选择 + 轴共享光栅化 | 排序复杂度平均降 **28.90%**；整体 **1.11×–1.41×** |

### 1. 抬高抽象粒度以稳定局部性（[[vBOIDs-OSDI26]]）

BOID 是内核一等调度实体，内部维护自己的线程 runqueue 并强制**严格串行不变量**：同一时刻最多一个线程在物理核上执行。最漂亮的一点是**热路径零改动**——线程加入 BOID 时只把 allowed-CPU 掩码限到 BOID 当前所在核，于是 `is_cpu_allowed()`（在 `select_task_rq_fair` 里被调用）自动完成边界强制（脚注 3）。层级负载由成员线程 PELT 信号**差分聚合**得到（O(1)、无需遍历），均衡搜索空间从 **O(T)** 压到 **O(N)**。迁移是两阶段 lazy 协议：均衡路径只对 `boid->new_cpu` 做一次 CAS，物理迁移推到 `finish_task_switch`（§4.2–§4.3）。60 s 内只做约 **600 次** BOID 迁移，而容器内任务重分配约 **16k 次**——全局稳定靠粗粒度放置，局部平滑靠容器内搬任务。

### 2. 语义注入与有界特权（[[Xiao-MobileCPUSched-OSDI26]]）

Android 的 0–139 优先级被切成 RT（0–99）与 CFS（100–139），MUSCHED 在两者之间插入 **VIP**：有 RT 可跑时 RT 优先，否则先服务本核 VIP 队列。为避免「无限特权」，VIP 采用 FIFO + **3 ms** 时间片，并按任务类别设上限（音频 **20 ms**、视频 **10 ms**、WebView **120 ms**、显示 **20 ms**），超限即摘掉标签回到 CFS；tick 上若当前跑 RT 而 VIP 已连续 runnable **超过 4 ms** 就主动迁移。依赖传播是最有价值的机制：在 futex/mutex/rwsem 路径上记录 owner，**只有出现 VIP 等待者时**才把标签瞬时传播给持有者；VIP 线程发起同步 Binder 调用时在远端进程定位服务线程并打标，完成即清除（§4.3）。

### 3. 把调度单元下沉到内核内部（[[PeeR-OSDI26]]、[[Rakaia-OSDI26]]）

**PeeR** 的核心洞察是「验证器本身就是抢占点的来源」：helper 边界上验证器已证明没有持锁、指针类型完整、引用有效，因而是**干净可重建的状态快照**。JIT 在 helper 调用点前插预算检查，超预算者把 **88 B 寄存器 + 512 B 栈 + 上下文**写成 **600 字节的单次 `memcpy`** 后 yield，恢复时从「helper 调用之前」继续，副作用因此精确一次；粒度上界为相邻 helper 间隔（Katran **484 条**、Redis-KFlex **44 条**）。指针重定位靠**导出验证器的类型信息**，CFI 安全靠每个 site 的 `endbr64` trampoline，RCU 安全靠活跃性分析（§5.2–§5.3）。一次抢占-恢复 **247 ns**（抢占 77、恢复 170），常驻开销每 helper 调用 **1 个周期**。

**Rakaia** 把消息与连接解耦：消息重建后把指向 `rakaia_psock` 的指针塞进第一个 skb 再入队，调度层为每核维护一条 FIFO，用 **P2C** 采样两条队列投到较短者，空队列则**直接递送**，本地队列耗尽则用位图 + P2C **窃取**；因为粒度是消息，负载均衡对连接数不敏感。发送侧用 `virt_queue` + `tx_in_use` 标志做两阶段委派，入队**不触碰** `sk_lock`（§3.4）。用户态每 worker 线程只建**一个** socket（只多一个 `rakaia_attach` ioctl），gRPC-Go 的 goroutine 数从 5,000 连接下的约 **17,000** 个降到**几十个**（§5.3）。

### 4. 让不可见状态可见（[[MwaitSched-OSDI26]]）

两条路径按空闲模式分流：活跃 vCPU 保持 1:1 绑定 + passthrough（零退出），被判为**稳定空闲**后聚合到共享 1:N pCPU，由 hypervisor 定时器（1:2）或多地址 proxy（1:4）模拟 mwait，恢复活跃即去聚合。切片长度是唯一自由度且方向随负载反转：I/O 与同步密集负载在 **20–50 µs** 下 P99 最低（Redis get/set 改善约 **4–5×**），CPU 密集的 super-pi 则要拉到 **400 µs** 才降 **2.5×**。机制解释很硬：I/O 型 vCPU 每秒只进 mwait **19 次**、每次闲置 **53 ms**；CPU 型每秒 **6,900 次**、平均 **110 µs**（图 8）。分类器只用 PMU 采样的 **IOPS/利用率比值**（I/O 型中位 **840**、CPU 型 **20**，**42×** 间隔），T=100 时误分类 **0.21%**（§5.1）。

### 5. 把调度器本身变成被控对象（[[kSTEP-OSDI26]]、[[Xkernel-OSDI26]]）

kSTEP 论证调度器的输入不是「事件序列」而是「带时间戳的事件序列」，因此必须同时具备事件时机的细粒度控制与无噪声确定性重放；它只消除三个具名噪声源（时钟、噪声活动、初始状态），而不做全系统录制——因为全系统重放会「连噪声一起录下来」。`tick_until(predicate)` 让测试者能在**瞬态状态上精确停住**再插事件；Bug #2 的「30 天、25 封邮件、未复现」因此压缩到 **20 个事件**。

Xkernel 把常量问题转化为**结构**问题：常量的影响在确定位置进入机器状态且只通过一小段指令体现，故可静态识别**临界跨度 CS**（单入口单出口），把「替换指令」变成「在 CS 末尾合成状态更新代码 + 间接跳转」——二进制一字未改；再用由传递数据依赖构成的**安全跨度 SS** 把「何时切换安全」从时间问题转成空间问题（§3.4–§3.5）。140 个常量映射到 **367 个 CS / 300 个 SS**，SS 中位 **10 条**指令、尾部最大约 **8K 条**。

### 6. 越过 kernel 边界：event、tile 与数据流作为调度单位
这是同一场「重定义被调度对象」在 GPU 内的展开：kernel 边界既太粗（藏不住并行）又太细（启动开销主导），于是新的调度单元被造在两者之间。
- **event 作为一等 IR 对象（[[Event-Tensor-MLSys26]]）**：把并行系统里惯用的 event（SM 粒度上「一组任务已完成」）写成多维张量，与 data tensor 同构，于是能直接复用编译器的**符号形状**支持——一个张量紧凑表示成千上万个事件，同一份产物覆盖多形状（AOT 而非 JIT）；MoE 的数据相关依赖用**索引表达式**表达（每个专家的 event 计数初始化为路由到它的 token 数）。实现上每个 Event Tensor 下降成一个整型张量，`notify()` 是硬件原子减法、`wait()` 自旋等零。它同时提供**两种调度变换**：静态调度把每 SM 的执行队列物化、对动态性保守处理（未见形状向上采样、数据相关退化为全局屏障）；动态调度用一个片上集中式队列，事件触发即把消费者任务原子入队、空闲 SM 弹出就绪任务。
- **用数据可用性替代调用序列（[[Dataflow-Is-All-You-Need-MLSys26]]）**：KernelLooping 把可融合的连续内核调用折成**外层循环**（H100 上一个 decoder 层 10 个 kernel、32 层 320 次调用，在 SN40-16 上开启后每个输出 token 只需 **4 次**调用）；BatchStreaming 在 decoder 层间插非阻塞通道，把「整批跑完上一层才能进下一层」的人工屏障拆成按样本的 read-after-write 依赖。关键对比不在算法而在**完成语义的实现位置**：软件 megakernel 用全局内存计数器追踪依赖需 **>200 µs**，而硬件握手是纳秒级且完全流水化。
- **就绪子图作为调度单位（[[DynaFlow-MLSys26]]）**：不做新的 DSL，而是把「哪些 micro-batch 的哪些算子控制依赖已满」暴露成 `get_ready_ops(i)`，由用户写的几行策略决定 `execute` 顺序；切分粒度取在**逻辑粗粒度算子**（一个 RMSNorm、一个 Attention）而非其内部的 `sqrt`/`div`，因为重叠目标本来就是逻辑块。接入成本被压到「框架本来就支持 `torch.compile`」这一前提上（vLLM 侧 **75 行**）。
- **把不变量移出关键路径（[[FlashAttention-4-MLSys26]]）**：Blackwell 的累加器在 TMEM、单个 tile 是 128×128，于是可以让两个各 128 线程的 softmax warpgroup **每个线程负责一整行**，既消掉跨 warp shuffle 归约，又把输出的 rescale 拆到独立的 correction warpgroup；再加上 LPT（最长处理时间优先）排序后固定每个线程块的工作量，尾巴块不再拖平构。LPT 单独贡献 **4%–14%** FLOPS，说明**排序本身就是调度**。
- **把策略选择做成一次离线测量（[[SwiftGS-MLSys26]]）**：early-sorting 把排序 key 从 64 bit 压到 32 bit（复杂度从 `O(64m)` 变 `O(32(n+m))`），但间接寻址会丢失访存合并，在某些场景（RTX 3090 室外）反而慢 **28.39%**。作者的处理不是在线自适应，而是在训练最后一轮抽 20% 数据、一半跑新排序一半跑旧排序、**取快的那个写成配置**：把策略判断变成一次可复现的测量。同类做法是 [[PyLO-MLSys26]] 把「构造特征 → 归一化 → MLP → 更新」压成**两趟融合内核**，kernel 数从 74–252 降到 30–114、单步时间降 **86%–88%**；以及 [[MoEBlaze-MLSys26]] 用四个索引结构替掉 token 缓冲，把「物化后再排序」变成「按索引 on-the-fly gather」。
- **调度权从编译器收回到开发者（[[HipKittens-MLSys26]]）**：AMD 侧 HIPCC 不允许 AGPR 作为矩阵指令输入，编译器会插冗余的 `v_accvgpr_read`；HK 提供**显式寄存器 pinning**，让开发者自己把 tile 绑到具体寄存器，同时保留编译器管理路径并存。GEMM 相对 Triton 快 **1.3–3.0×**、注意力反向快 **1.8–2.5×**。它与 [[PeeR-OSDI26]] 的“把控制粒度做细”同向，但手段相反：不换抽象，而是让上层能手写约束。

---

## 跨论文对比与演进张力

### 1. 共识：调度单元应当等于「语义上不可分的执行片段」

七个系统各自独立地把被调度对象换了五次：线程 → BOID（[[vBOIDs-OSDI26]]）、线程 → 交互会话（[[Xiao-MobileCPUSched-OSDI26]]）、softirq 批次 → 单次 eBPF 调用（[[PeeR-OSDI26]]）、连接 → 消息（[[Rakaia-OSDI26]]）、pCPU 占用 → 空闲语义（[[MwaitSched-OSDI26]]）。统一表述：**调度单元应当是「中间不能被有意义地打断、也不应当被公平地切割」的最小片段**。这条原则解释了两个反面案例：`ksoftirqd` 只在**批次**粒度推迟而不在程序中途暂停，故救不了队头阻塞；`cfs_quota_us` 只做时间隔离不做空间隔离，一个 quota=2.0 CPU 的容器可以合法地在 **100 核上跑 20 ms** 再被 throttle（[[vBOIDs-OSDI26]] §3）。同一条原则在 GPU 内部同样成立，只是换成了另一组对象：kernel 批 → tile 任务与 event（[[Event-Tensor-MLSys26]]）、内核调用序列 → 数据可用性（[[Dataflow-Is-All-You-Need-MLSys26]]）、算子 → micro-batch 就绪子图（[[DynaFlow-MLSys26]]）。

### 2. 印证：跨上下文交付成本 > 调度收益（本届最强的量化规律）

所有成功案例都把决策放在**产生工作的那个上下文**里：PeeR 在 helper 边界就地 yield（**247 ns**）、Rakaia 在接收 softirq 内联调度、mwait-sched 把唤醒当**VM 内同步事件**（一次标记 48 个 vCPU 仅 **20 µs**）、vBOIDs 靠 `is_cpu_allowed()` 做到热路径零改动。反例同样量化：SkyByte 用设备中断抢占 CXL-SSD 停顿，交付路径约 **600 ns** 而可收割窗口只有 200 ns（[[LiteSwitch-OSDI26]] §2.2）；KCM 为每连接每线程各建 socket，$T\times C$ 个 socket 在高连接数下二次爆炸（[[Rakaia-OSDI26]] §2.4）；`hlt`-passthrough 要为每次唤醒付 IPI trap 与注入（[[MwaitSched-OSDI26]] §2.2）。GPU 侧把这条规律变成可测的量级差：软件 megakernel 用全局内存计数器做依赖追踪需 **>200 µs**，而 SN40 的硬件图编排把它压到纳秒级并完全流水化（[[Dataflow-Is-All-You-Need-MLSys26]]）；反面则是 [[DynaFlow-MLSys26]] 实测的 **0.35×**——同样的切批策略，只因用静态阈值代替运行时判断就从 **1.19×** 跌到 **0.35×**。

### 3. 张力一：抢占与语义原子性不可兼得

[[PeeR-OSDI26]] §6 明确写出「允许 eBPF 调用之间交错」：程序可能读到 map 条目、yield、恢复后值已变，原本隐含「原子」的既有程序必须显式加锁，per-core 完成顺序也不再保证——这是**语义破坏性变更**，而论文没有给出「多少现存程序会因此产生竞态」的测量。同类让步反复出现：[[vBOIDs-OSDI26]] 强制同 BOID 串行，等于把容器线程**静态划分**成 N 组；[[Xiao-MobileCPUSched-OSDI26]] 允许 VIP 线程**跳过严格 FIFO** 唤醒。µs 级调度与既有语义保证存在结构性冲突，而无人给出形式化的让步边界。

### 4. 张力二：用「预算」替代「优先级」

七个系统都在把无界特权换成可验证上界：MUSCHED 的 **3 ms** 片 + 分类上限、mwait-sched 的「恶意 guest 不能占住 pCPU 超过一个 timer slice」、PeeR 的可配预算量子（默认 **5 µs**）、vBOIDs 的容器间 cgroup 权重。理由很具体：RT 类在移动端会威胁稳定性、造成热降频与全局饥饿（[[Xiao-MobileCPUSched-OSDI26]] §2），在云上则是 DoS 与计时侧信道入口（[[MwaitSched-OSDI26]] §2.2）。**「预算」可被形式化检查，「优先级」不能**。

### 5. 张力三：策略归谁所有（以及「不改内核」的真相）

工程现实把策略往上推：商用设备不能频繁改内核，MUSCHED 必须绕开 Android「只允许 bpfloader 在开机阶段加载 eBPF」的限制，并为 `struct_ops` 只能更新一次改用 `BPF_F_LINK` 间接触发状态迁移（§5）。但上浮有天花板：verifier 对复杂控制流不可扩展，绕法是「eBPF 做薄控制面 + 复杂逻辑塞进 kfunc」——**最终仍要在内核里加代码**，「不改内核」准确讲是「不做需要重启/OTA 的内核改动」。反方向，vBOIDs 直接改 `fair.c`/`pelt.c`/`cgroup.c`（约 **2,000 行**）。与 [[eBPF]] 页结论一致，但多一层：**被调度的对象越靠近协议语义，策略就越被迫下沉到内核**。

### 6. 张力四：魔法数字的大迁徙

本组新增常量至少十余个：MUSCHED 的 3/4/20/10/120/20 ms，vBOIDs 的 θ（例 **500 µs**）与两个 cooldown，PeeR 的预算量子（**U 形最优在本例为 2 µs**，默认却是 5 µs），mwait-sched 的 20–400 µs 切片与阈值 T=100，kSTEP 的不变量判据。这与 [[Cache-Eviction]] 同构：**Xkernel 提供了「可安全在线调参」的机制，却不提供「调什么值」的策略；而所有策略型工作都把自己的常量写死。** 新增两篇把「写常量的人」也换掉的例子：[[LLM-AutoTuner-Synthesis-MLSys26]] 用 LLM + 进化框架**生成**自动调优算法本身（以等时性能曲线为适应度），在 24 个搜索空间上最优两个生成算法比 Kernel Tuner 的 GA 高 **0.126**、比 SA 高 **0.282**，折算为「平均比人设计的算法好 **72.4%**」，但生成失败率约 **25%**；[[AccelOpt-MLSys26]] 用 planner–executor–summarizer 三体 + beam search 把人类调核经验蒸馏成可复用总结，使 Trainium 上的峰值吞吐占比从 **49% 提升到 61%**（Trainium 2 上 45%→59%），与 Claude Sonnet 4 持平而便宜 **26×**。

### 7. 演进：稳定性与利用率已经解耦

[[vBOIDs-OSDI26]] 的「崩塌时 CPU 利用率不到 30%」与 [[MwaitSched-OSDI26]] 的「低利用率下超卖卡在 1%」是同一发现的两面：**平均利用率不是安全的调度信号**。

### 8. 张力五：静态调度的可预测性 vs 动态调度的适应性
GPU 侧的四篇工作把这对矛盾量化得很清楚，而且结论按工作负载的形状分裂：
- **不规则性高时动态赢**。[[Event-Tensor-MLSys26]] 在 MoE 上动态调度除单 batch 外全面优于静态（batch 1024 时比静态高 **4.0%**、比未融合基线高 **8.1%**），因为片上调度器能对不规则路由做负载均衡。
- **规则密集时静态赢**。同一个 kernel 在 dense transformer（TP=4）上静态调度稳定优 **6%–8%**，而动态调度因「往远端队列推任务」的开销变大而显著变差。这是少见的、在**同一抽象内部**给出的适用边界划分。
- **静态化的代价是保守**。Event Tensor 的静态路径对未见形状只能向上采样、对数据相关依赖退化为全局屏障；而 [[SHIP-MLSys26]] 用硬件同步把这种保守性换成可预测的分区迁移。
- **另一种解法是把选择本身离线化**。[[SwiftGS-MLSys26]] 用小规模抽样选排序策略、[[LocalityAware-BeamScheduling-MLSys26]] 每步向 runtime 查可用显存再定组大小——都不是「静态 vs 动态」二选一，而是「**把动态决策的频率降下来**」。

---

## 开放问题与批判

1. **并发与竞态被结构性放弃**。[[kSTEP-OSDI26]] 的事件串行化使「两个 CPU 同时做均衡决策」这类竞态无法覆盖（作者以「并发类根因只占 12%」辩护），而其确定性机制（中断重定向到 CPU 0、逐 CPU 排空 tick）与真正的并发原语本质冲突。[[vBOIDs-OSDI26]] 的实验全部关闭超线程，BOID 串行不变量在 SMT 下对应物理核还是逻辑核未交代；[[PeeR-OSDI26]] 的多租户实验只有一个 LC + 一个批作业。
2. **「策略正确性」缺少 oracle**。kSTEP 提供的是「可控 + 可复现」而非「可判定」：每个目标 bug 都需要作者手工编码一个不变量再人工判断（§6.1）。Xkernel 的正确性保证只是「与用新值重编译的观察等价」，**没有形式化证明，也没有差分 fuzz**——而它要把任意常量交给用户/agent 在生产内核上设值。两者可以互补，但目前没有交叉。
3. **语义标注的人工成本与正确性未量化**。[[Xiao-MobileCPUSched-OSDI26]] 的收益完全建立在「哪些线程该打 VIP」这一先验上，而论文**没有报告误标率/漏标率**，也没有做「打乱部分 VIP 名单」的对照来界定标签精度与收益的关系。[[Rakaia-OSDI26]] 要求服务端具备长度自描述协议并修改 gRPC 运行时。
4. **生产数字的可归因性**。[[Xiao-MobileCPUSched-OSDI26]] 的 24.9%–35.7% 异常下降没有对照组、置信区间或人群分层，在多机型滚动升级中可能与内存/IO/热策略优化混叠；[[MwaitSched-OSDI26]] 的「超卖 1.0% → 20.3%（约 **60 万**可售 vCPU）」是推算而非实测售出。两篇都属 Operational Systems，这类口径缺失在全届运营论文中普遍存在。
5. **CPU 调度已无法孤立定义**。[[Lyu-DisaggregatedGC-OSDI26]]（GC 与应用的 CPU 争抢）、[[LiteSwitch-OSDI26]]（用内存停顿驱动核心复用）、[[kSTEP-OSDI26]]（调度器 bug 污染上层实验）共同说明：调度决策的正确性取决于内存、IO 与虚拟化的可见性。一个未被回答的问题是 **BOID/VIP 与 NUMA、内存带宽、CXL 延迟的交互**——vBOIDs 只限制同 NUMA 迁移，mwait-sched 把 guest 限制在单 NUMA 节点。
6. **值得独立建页的主题**：① **sched_ext / 用户态调度**（ghOSt、Syrup、Caladan 与商用分发限制）；② **空闲语义与超卖**（mwait/hlt/C-state + steal time 计价）；③ **调度器差分测试**（kSTEP 式确定性重放，可服务 [[Firecracker]]、[[Kata-Containers]]、[[Kubernetes]] 的 CPU 配额语义验证）。
7. **kernel 级调度的可测性与可信边界**。[[Event-Tensor-MLSys26]] 的静态/动态切换目前仍是人工选择，[[DynaFlow-MLSys26]] 的运行时判断条件也是手写的 `batch size` 检查；而 [[LLM-AutoTuner-Synthesis-MLSys26]] 与 [[AccelOpt-MLSys26]] 已开始自动生成策略与内核，但**生成失败率约 25%**、且没有任何工作给出“生成的调度策略为什么对”的验证手段。这与开放问题 2 是同一个缺口：策略能自动写出来，却没有对应的 oracle。
