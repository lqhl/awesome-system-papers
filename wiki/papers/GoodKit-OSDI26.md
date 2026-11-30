---
type: paper
title: GoodKit：把 VMI 观察者做成同 VMM 下的兄弟虚机，从内侧直接看外部
full_title: "Inside Out: A Paradigm Shift In Live VM Introspection"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-teguia.pdf]]"
source_md: "[[osdi26-teguia.md]]"
tags: [vm-introspection, virtualization, firecracker, isolation, cloud-security]
updated: 2026-11-30
---

# GoodKit：把 VMI 观察者做成同 VMM 下的兄弟虚机，从内侧直接看外部

> **原题**：Inside Out: A Paradigm Shift In Live VM Introspection

## 核心问题与洞察

在线虚机自省（live VMI）要同时满足三件事：对高频事件的**低开销**跟踪、对 guest 与云厂商双向的**强隔离**、以及跨越语义鸿沟（把低层内存状态还原成进程/模块等高层抽象）的能力。作者把需求细化成 6 条（§3.1）：灵活性（要能拿到 guest / VMM / hypervisor 三层的事件）、隔离（故障隔离 + 特权隔离）、一致性、速度、资源可计量与可归属、以及**可部署性（不改 hypervisor）**。

现有三条放置路线都不满足（§2.4）：

| 放置位置 | 代表 | 优势 | 硬伤 |
|---|---|---|---|
| **out-of-VMM**（独立 VMM 里的 observer VM） | LibVMI + KVM-VMI | 强隔离、干净计费 | 每次操作都走 KVMI socket（多轮 user–kernel 切换与拷贝）；为取一致快照**暂停整个 VM**，开销随轮询频率线性增长；observer 看不到 VMM 级事件（I/O、VM exit）；每个 observer 一个 VMM 进程，内存开销大 |
| **in-VMM**（编译进 VMM 进程） | 部分商用/研究系统 | 直接读 guest 内存与 VMM 事件、延迟低 | 与 VMM 同特权同地址空间，**没有隔离**；无法模块化多观察者；监控开销无法单独计量 |
| **in-guest**（guest 内核里的 agent） | 各类 agent | 原生性能、无语义鸿沟 | guest 被攻陷即监控失效，且同故障域 |

LibVMI 路线的成本很刺眼：它用 `pause/resume` 换一致性，历史工作报告过多达 **9×** 的减速，作者自己在 14 个 Phoronix 负载上测到 **5.15×–37.6×**（§1、§5.6）；其 observer cache 则在「新鲜度」与「速度」间做交换，对要求状态最新的在线监控基本不可用。

**核心洞察**：把「观察者的放置位置」从**跨 VMM** 挪到**同一 VMM 内的兄弟虚机**。观察者是一个**独立的 guest OS**，由与 target **同一个 VMM 进程**启动，并把 target 选定的内存区域**显式映射**进观察者的 guest 物理地址空间。于是：

- 从观察者看，自省就是**原生内存访问**（无需跨进程、跨 socket 拷贝），而它又保留虚机级隔离与标准 hypervisor 计费——因为 KVM 眼里它就是一台普通 guest，有自己的 EPT。
- 一致性不再靠「冻结世界」，而是**加入 target 内核的锁协议**：观察者去获取保护目标数据结构的**同一把锁**，像 target 里的一个线程那样排队，并发更新自然阻塞。
- 所有机制都在**用户态 VMM + 观察者 guest** 里，**hypervisor 一字不改**——这是「云厂商能快速采纳」与「租户可自带观察者」的分界线，因为 hypervisor 必须由云厂商控制，而 VMM（如 [[Firecracker]]）是每租户一个用户态进程，归属权可以下放。

## 核心设计

### 1. 内存映射：观察者地址空间 = 自己 + target 的若干区域（§4.3）

GKBUILDER 先在 VMM 虚拟地址空间（HVA）里 mmap 一大段连续区域，布局为 `observer1 | observer2 | … | target`；再为每个观察者配置一组 KVM memory slot 组成其 GPA 空间：一部分覆盖它自己的内存（租户分配），一部分映射 target 的选定区域。例：观察者 2 GB + target 10 GB ⇒ 观察者看到 12 GB 物理内存。x86 上约 3.25 GB 处有 MMIO hole，因此单个 target 区域可能要拆成最多 **3 个 slot**（附录 C 列了三种情形）。

### 2. 地址翻译：按内核内存布局分七种情形（§4.4）

TGVA → TGPA 不做无脑页表遍历，而是按 Linux 的 7 个虚拟地址区各用最便宜的方法：**text 段**减 `__START_KERNEL_map`；**direct map** 减 `PAGE_OFFSET`（覆盖 kmalloc/alloc_pages 等连续分配）；**vmalloc 区**（含 modules、ioremap）从 `init_top_pgt` 走目标页表到 PTE；**vmemmap 区**（`struct page` 数组）同样走页表但**只到 PMD**（大页支撑），PMD 给出 memory section 的物理基址再加页内偏移；**per-CPU 区**用 `__per_cpu_offset` 加目标 CPU 偏移后再按 direct map 处理；**fixmap** 查预定义表；**LDT** 作为遗留情形忽略。TGPA → OGVA 只是一条算术：`OGVA = virt_start + (TGPA − target_base)`。实测翻译延迟 **45 ns（direct map）– 85 ns（vmalloc）**（§5.3）。

### 3. 一致性：细粒度、锁感知的「伪线程」接入（§4.5）

观察者要成为 target 锁协议里的合法参与者，但不能影响正常调度：

- **queued spinlock**：MCS 队列节点来自 per-CPU 的 `qnodes` 数组（每 CPU 4 个，对应普通任务 / 硬中断 / 软中断 / NMI）。观察者**把自己当作「又一个嵌套上下文」**，直接取一个 qnode 加入 MCS 队列并参与仲裁；一个 CPU 同时只有一种上下文在跑，四个节点几乎不可能同时争同一把锁，真用完时最后一个上下文自旋等空位。
- **rwlock**：走同样的 queued spinlock 算法在内部 spinlock 上排队，写者置 write-pending 位等独占，语义不变。
- **mutex**：只能用于前可抢占的任务上下文，因此观察者**冒充 target CPU0 的 idle 线程**作持有者/竞争者——操纵 idle 任务不影响正常服务。
- 无竞争时开销与 guest 内部一致：spinlock **29 ns**、rwlock **26 ns**、mutex **36 ns**（§5.3）。
- **不支持 RCU**（§7.2）：读者侧尚可模仿 `rcu_read_lock/unlock`，但写者要等 grace period，外部观察者不在该协议内，稳定性无保证。

### 4. VMM 侧探针 GKPROBE（§4.6）

很多有价值的事件发生在 target 内存之外（VMM 与 hypervisor 边界、VMM 内部的 VirtIO 路径），从内侧看不见。GKPROBE 以**只能由云厂商配置的探针/执行器**形式跑在 VMM 用户态：落到 KVM API 的操作常常就是一个 `ioctl()`；已在 VMM 里可见的事件（如 VirtIO I/O）则挂钩现有代码路径。通信走 VirtIO virtqueue + hypercall，支持异步与批量——勒索软件检测里观察者只在提交一批缓冲与「缓冲满时通知」时各用一次 hypercall。

### 5. 多观察者：mutualizer 与策略强制（§4.2、§4.7）

- **mutualizer**：多个观察者常做同一件事（遍历进程/模块/VMA 列表），重复遍历既浪费 CPU 又放大 target 上的锁竞争。mutualizer 按数据结构类型分 worker：先取一次锁，**按固定批量**遍历；每批后短暂「自旋等待」把新到同类请求合并进工作集；连续 R 轮无新请求就停，轮间 sleep **S≈20 µs**（实验最优）以把锁让给 target。客户端有 per-client 环形缓冲，只用一个共享状态字（Running/Waiting）决定要不要唤醒 mutualizer，从而**避开无谓的 VirtIO 通知与 VM exit**。
- **策略四轴**（YAML manifest）：内存保护（哪些区域、读写权限，由 GKBUILDER 在建 slot 时落实，观察者绕不过）、探针控制（如 `blk_probe` 只收请求类型还是也看读写缓冲，在 VMM 里执行，观察者被攻陷也无效）、API 函数白名单、符号表白名单。作者诚实地说明这些「更像指南而非强隔离墙」；第三方观察者可通过 mutualizer 代执行同样检查。

## 关键证据

实现：VMM 侧在 Firecracker 上加 **3,803 LoC Rust**（GKBUILDER 1,867 + GKPROBE 1,936，占其代码库 **5.1%**）；观察者侧 **4,480 LoC GKMODULE + 1,039 LoC LIBGK**（C）。测试床为 16 核 Intel Xeon Silver 4215 @2.50 GHz、256 GB RAM、Ubuntu 20.04 / Linux 5.4.24+，guest 全为 Alpine + 5.10.198，VMM 为 Firecracker 1.5，默认各 1 vCPU（§5.1）。基线为 LibVMI（KVMI v7）——作者把它**移植到 Firecracker** 并验证与 QEMU 版性能一致，同时开源了该移植。

- **自省周转时间**（图 3，P1–P9 微基准 + 空观察者）：GOODKIT 全面更快。空观察者一栏隔离出纯同步成本——**加解锁比 pause/resume 快 17×**；P2（只读稳定的 syscall 表、无需同步）仍显著更快，说明收益来自原生速度内存访问而非仅锁；P5（嵌套循环放大 `vmi-read` 次数）上 LibVMI 慢达 **110×**。
- **捕获率**（图 4，猫鼠实验）：rootkit 每秒改 150 次以上时 LibVMI 捕获率跌到约 **50%**，200 次/秒时跌到 **0.16%**；GOODKIT 在同样范围保持 **99%**，即使到**每秒 1000 万次**仍有 **80%**。
- **target 侧开销**（图 5，14 个 Phoronix 负载、target 14 vCPU）：单观察者 P3 最多 **1.06×** 减速（OpenSSL），LibVMI 对应 **5.15×–37.6×**；DefPunk 观察者下勒索软件 trace 回放达 **874 IOPS**（与无观察者持平），LibVMI 为 747（慢 1.17×），更 I/O 密集的 FIO-IOPS 上 LibVMI 慢 **1.87×**；**四个异构观察者**同时运行平均只 **1.16×**。LibVMI 无法做此对比——多进程 observer 的 pause/unpause 会互相冲突。
- **启动开销**（§5.6.1）：1 个观察者并行启动使 target 启动变 **1.08×–1.11×**（ioctl 翻倍 + 内核侧同步），5 个达 **1.57×**（每多一个约 +1.13–1.14×）；「target 之后再启动」只需 **1.02×–1.04×** 且**不随观察者数量增长**；「target 之前启动」因要先完整初始化观察者，target 启动时间几乎**翻倍**。
- **mutualizer 效果**（§5.7）：target 持续 pthread 创建/终止，**无 mutualizer 时只要有超过一个观察者，target 就卡死**——每个观察者紧循环持有 rwlock 读锁，而 Linux 的 rwlock 不在读写间保证公平，写者（target）饥饿。加上 mutualizer 后 target 稳定在约 **35K 线程创建/秒**、每个观察者约 **38K 次迭代/秒**，与「单观察者无 mutualizer」时相同；无观察者基线约 40K。
- **21 个真实用例**（表 3）：4 个 rootkit 检测器（Diamorphine、Adore-ng、Spy、Sutekh）全部检出；勒索软件检测复现 DefPunk（RanSAP 数据集上训练线性 SVM，**F1 = 0.76**，良性负载零告警、每个勒索样本至少一次告警）；MySQL 存活监控（找不到 `mysqld` 就让 GKPROBE 重启 target）；CPU runqueue 监控。**观察者代码比等价的 LibVMI 实现短 3–6×**。最常翻译的是 direct-map 与 per-CPU 区；最常用的同步原语是 mutex 与读侧 rwlock（15 条策略中各 5 条）。

## 隐含假设与批判性分析

1. **TCB 里新增了一个「每租户一个 VMM」，隔离强度取决于外部 sandbox**：威胁模型（§3.2）把 VMM 与 hypervisor 都放进 TCB，又允许租户观察者代码「可能有故障甚至恶意」。对策是把观察者当普通 guest（同 KVM 隔离），并指出实践可用 namespace / seccomp-bpf / cgroup 再包一层沙箱（§3.3）。但这论证是**借来的**：论文没有实际测量「恶意观察者能对 VMM 进程做什么」（VirtIO 后端攻击面、GKBUILDER 的映射配置逻辑）。相对 in-VMM 方案它确实更安全；相对 out-of-VMM（LibVMI）它把隔离边界从「两个 VMM 进程」缩到「同一进程内两个 guest」，这个降级未被量化。
2. **「加入 target 的锁协议」是双刃剑，失败模式很硬**：观察者取锁意味着它进入 target 关键路径。作者自己的活例子是 §5.7——**两个观察者就能让 target 卡死**（rwlock 写者饥饿），需额外 mutualizer 才能解决；§7.1 又承认观察者持锁后崩溃会让 target 永久阻塞，缓解方案（在共享缓冲里记录锁操作、崩溃后由 VMM 重启并代释放锁、「watcher」监控持锁超时）**仍停留在 future work**。这意味着当前原型的可用性依赖观察者不崩。另外作者把「是否遵循完整加锁顺序」推给观察者开发者（§6.1），等于把死锁风险转移给租户。
3. **一致性只覆盖锁保护的路径，RCU 是明确的空洞**：现代内核越来越多结构走 RCU（进程列表、VMA、dentry 缓存），而 GOODKIT 不实现 RCU 同步（§7.2）——这是**结构性缺口**而非边角：作者自己的「遍历进程列表」用例在高版本内核上正是 RCU 保护的。15 条策略跑在 target 与 observer **同一 kernel image**（§3.4）且以锁语义实现，因此在 5.10 上尚可成立，但对「RCU 化更彻底的内核」的可迁移性未验证；而依赖同构内核这一实现约束，恰恰削弱了「观察者 guest OS 无关」的卖点。
4. **性能基线的中立性**：①LibVMI 原本不支持 Firecracker，作者自行移植后再比（虽然验证了与 QEMU 版一致，§5.4），但移植质量直接影响所有倍数；②两套 in-VMM 系统因源码不可得而**完全没有对比**（§5.1），而它们才是「低延迟」轴上的真正竞争者；③「110×」这类数字主要来自 `vmi-read` 次数被循环结构放大（P5）的微基准，宏负载上的真实差距是 **1.06× vs 5.15–37.6×**，区间宽达 7 倍，说明 LibVMI 的代价高度依赖目标行为而非单一常数。
5. **成本模型只有 CPU 时间，缺内存与能耗**：R5（精确计费）是卖点之一，但全文没有观察者的内存占用/带宽数字，也没有 `mmap` 一大段连续 HVA 对宿主碎片与 NUMA 放置的影响。对一个要在云上大规模部署的系统，这两点比 CPU 开销更可能成为采纳障碍。
6. **用例广度掩盖了深度**：21 个用例听起来很广，但核心机制只被少数几个压测过（rootkit 检测用 P1–P9、勒索软件用 GKPROBE、进程列表用 mutualizer）。per-CPU 用例（CPU runqueue）只有功能描述、无开销数据；也没有在**检测质量**（而非速度）上与成熟 VMI 工具对比——作者明确把「新检测策略/更好的分析算法」列为非目标（§3.1），这是诚实的边界声明，但也意味着本工作无法回答「更快是否等于更安全」。

## 关联脉络

- **VMI 谱系**：LibVMI/KVMI（pause/resume + socket 转发）→ mmap 变体（把 target 内存映射进观察者 VMM，但仍需改 hypervisor、仍有 per-observer VMM 膨胀）→ in-VMM instrumentation（延迟最低但无隔离）→ **GoodKit（同 VMM 内的兄弟 guest + 锁感知一致性 + 用户态探针）**。另一条支线是 TxIntro 用 Intel HTM 做事务式一致性（依赖 HTM 可用性、受限于 read/write set 容量、且需改 hypervisor），以及 BlueGuard 用 SmartNIC + DMA（受限于专用硬件与 DMA 一致性）。GoodKit 的位置很清楚：**在不改 hypervisor 的前提下，把「隔离」与「原生速度」第一次同时拿到**。
- **与同批虚拟化工作的对照**：[[Janus-OSDI26]] 与 [[NestedSEV-OSDI26]] 处理 L0/L1/L2 三层的职责切分（性能与机密性），GoodKit 处理的是**同一层内的观测量**——三者共同构成 OSDI 2026 对「虚拟化栈里谁看得见什么」的系统性回答。值得并读的是 Nested SEV 的 **SEV passthrough**：它刻意让 L1 hypervisor 读 L2 的内存与寄存器以支持 VM introspection，GoodKit 则给出「不改 hypervisor、用兄弟虚机 + 显式映射 + 锁协议」的通用替代路径。[[Zeng-CompactionFree-Defrag-OSDI26]]、[[M3U-OSDI26]] 这类内存管理工作的正确性论证也需要类似的观测能力。
- **概念关联**：[[Firecracker]]（本文的 VMM 底座与最小化设计前提）、[[Confidential-Computing]]（VMI 与 TEE 的张力：机密虚机恰恰不允许 hypervisor 读内存，GoodKit 的映射模型在 SEV/TDX 下需重新设计——论文未讨论，是明显延伸问题）、[[Memory-Safety]] 与 [[Formal-Verification]]（一个会持有 target 锁的外部组件，其崩溃语义需形式化的隔离论证）、[[Kata-Containers]]（安全容器同样需要从宿主侧观察容器内部）。
- **可迁移的方法学**：「冒充 guest 内的一个合法上下文来借用其同步协议」是一个非常可复用的技巧——它把「跨 VM 的一致性」问题化归为「同一把锁的排队问题」，代价只是一个额外的竞争者。同类思路可用于跨进程/跨沙箱的观测（如 [[Mohabi-OSDI26]] 之类拆分式沙箱的外部监控）、也可用于内核态旁路工具（对照 [[kSTEP-OSDI26]] 用确定性重放换取可观测性的另一条路线）。
