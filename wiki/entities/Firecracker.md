---
type: entity
title: Firecracker
kind: system
aliases: ["Firecracker"]
tags: [microvm, serverless, virtualization, snapshot-restore, ai-agent-systems, vm-introspection]
updated: 2026-11-30
---

# Firecracker

**Firecracker** 是面向 Serverless 计算与多租户沙箱的开源轻量级微虚机（MicroVM）虚拟化监视器（VMM），基于 KVM 运行并用 Rust 实现。凭借极小的设备模型与基于快照恢复（Snapshot-Restore / SnapStart）的快速启动能力，Firecracker 在提供硬件级强隔离的同时兼顾低冷启动延迟。

在 **ATC 2026** 的系统研究中，Firecracker 既是 Serverless 基础设施扩展与冷启动优化的核心实验宿主（多基于 `v0.21` / `v0.21.0` 展开内核与 hypervisor 协同改造），也是新一代有状态 AI 智能体沙箱重新审视“整机快照粒度”时的重要参照基线。

到 **OSDI 2026**，Firecracker 的角色发生了性质变化：它不再主要作为「被加速的快照引擎」，而更多作为**VMM 扩展性的样本**（[[GoodKit-OSDI26]] 在其上增加 3,803 行 Rust，占其代码库 **5.1%**）、**快照边界的反面教材**（[[Holmes-ProcessSnapshot-OSDI26|Spice]] 论证 VM 边界使活跃内存膨胀 **1.2–3.4×**）、以及**容器调度优劣的对照基准**（[[vBOIDs-OSDI26]]）。换言之，本届会议对 Firecracker 的讨论重心从「如何把恢复做快」转向「**该不该用 VM 做恢复边界**」。

**NSDI 2026** 的这批工作里 Firecracker 没有被直接改造，但它遭到两记间接测压：[[KubeDirect-NSDI26]] 的 2×2 对照证明「只换更快的沙箱管理器」几乎不提速——端到端冷启动的剩余项全在控制面消息（**10–35 ms**/对象），这意味着把 microVM 启动压到亚毫秒只是把成本向上一层的转移；[[WasmServerless-NSDI26]] 则反向证明「复用沙箱」不是无代价的默认选择，它为了防状态泄露**每请求销毁执行上下文**，用约 1 ms 重建换了边界干净。两条合起来把 Firecracker 的适用域再收窄一格：它是「需要硬件边界 + 能 amortize 启动成本」的组合，而不是兑现冷启动预算的完整方案。

---

## 一、角色谱系：从被加速的快照引擎到被质疑的边界

| 论文 | Firecracker 版本 / 形态 | 定位与扩展机制 | 关键量化结果或对比发现 |
|---|---|---|---|
| [[DeltaBox-ATC26]] | MicroVM 运行时底座与 `FC-Diff+dm` 对比基准（4 vCPU / 8 GB RAM） | 放弃每分支独立 VM 快照克隆；在**单个运行中 Firecracker microVM 内部**以进程（`DeltaCR`）与 `overlayfs`（`DeltaFS`）粒度隔离多条 AI 智能体分支 | `FC-Diff+dm` 检查点 647.9 ms、恢复 2568 ms；DeltaBox 检查点感知阻塞 0 ms、快路径恢复 **1.86 ms**（提速约 1400 倍） |
| [[PAVE-ATC26]] | L1 侧修改版 `Firecracker` v0.21 + `FaaSnap`，恢复 L2 MicroVM（1 vCPU / 1 GB） | 保持 L2 客户机内核完全无修改；L1 将工作集元数据流式导出至 L0 KVM，结合 DAX `virtiofs` 共享快照并预构建/共享 `EPT02` | 单 VM 恢复 P99 较 `FaaSnap-Nested` 加速 **3.30×**（距裸金属 `FaaSnap-BM` 仅差 **4%**）；64 并发加速 **7.11×** |
| [[Joseph-ATC26]] | `Firecracker` 0.21.0 + Linux 5.15 内核补丁（1 vCPU / 1 GB，约 2K Rust hypervisor 改动） | 在 VMM 中集成用户态 RDMA 数据面，以闭式地址映射、聚合 `RDMA_READ`、本地帧池直接 DMA 与 `UFFDIO_MAP` 零拷贝发布支持远程 SnapStart | 7 个 FunctionBench 负载较原生 Firecracker 降延迟 **57%–96%**（均值 **77%**）；64 并发 `chameleon` 消融降 **55%** |
| [[Mosaic-Serverless-ATC26]] | Node Manager 多租户隔离外壳 | 作为容器之外的强隔离运行时载体，承载按目标机器延迟绑定的 Wasm 用户代码与原生共享库 Tile | 解决单运行时内部原生库（host code）缺乏租户间强隔离的边界问题 |
| **[[GoodKit-OSDI26]]** | Firecracker **1.5** 作为被扩展的用户态 VMM | **被扩展对象（新架构属性）** | 把 VMI 观察者做成**同 VMM 下的兄弟虚机**：VMM 侧新增 **3,803 LoC Rust**（GKBUILDER 1,867 + GKPROBE 1,936，占代码库 **5.1%**），观察者侧 4,480 + 1,039 LoC C；加载/解锁比 LibVMI 的 pause/resume 快 **17×**；LibVMI 在 14 个 Phoronix 负载上减速 **5.15×–37.6×**，GoodKit 单观察者最多 **1.06×**、四观察者平均 **1.16×**；rootkit 每秒写 200 次时 LibVMI 捕获率跌到 **0.16%**，GoodKit 保持 **99%**（每秒 1000 万次仍有 **80%**） |
| **[[Holmes-ProcessSnapshot-OSDI26]]**（Spice） | VM 边界快照路线的批判对象（对照 FaaSnap\*/REAP\*） | **冲突：快照边界被解耦** | VM 边界使活跃内存膨胀 **1.2–3.4×**、**19%–50%** 工作集是可与他人共享的非函数私有页；guest 时钟跳跃引发 deferred housekeeping storm，即使函数进程设为 `SCHED_FIFO` 仍可被抢占最多 **10 ms**（占端到端 **22%–79%**）；Spice 相对 FaaSnap\* 降低 **17%–96%**、相对 REAP\* 降低 **18%–95%**，相对热调用仅慢 **1.01–6.34×**（0.6–18 ms） |
| **[[vBOIDs-OSDI26]]** | Firecracker Default / Pinned，vCPU 数与分配核数严格对齐 | **对照基准（双刃）** | 容器在 **1k RPS** 崩塌时系统 CPU **<30%**，而 Firecracker(Pinned) 能撑过 **4k RPS**——证实少量长寿 vCPU 的局部性优势；但在扇出更深的 Social Network 上两种 Firecracker 只到约 **3k RPS**，而容器绑核可达近 **5k RPS**——**固定 vCPU 数在高扇出下反成刚性上限** |
| **[[Arca-OSDI26]]** | 启动/快照延迟基线 | **量级对照** | Firecracker 启动 Linux 需 **64 MiB** 内存 + **512 KiB** 磁盘，快照/恢复需**数百毫秒**；Arca 续延捕获恒定 **2.55 µs**、地址空间可小到 **12 KiB**；128 路沙箱创建 Arca **30 µs**（退化 6×）vs WASMTIME **200 µs**（退化 133×）、FCKVM 约 **30 ms** |
| **[[Janus-OSDI26]]** / **[[NestedSEV-OSDI26]]** | 与 Kata 路线并列的另一条轻量隔离路线 | **路线抉择对照** | Janus 让安全容器在生产 Flink 上额外开销 **<5%**（PVM 则 +30% C++ / +20% Java）；Nested SEV 将 Firecracker 列为「常与机密虚机并列选择」的替代路线——即「极简设备模型」与「嵌套虚拟化」是两条互斥取舍，而非可叠加优化 |
| **[[vBPF-OSDI26]]** | 隔离范式的一端 | **范式对照** | MicroVM 提供「完全不可见」的硬隔离，代价是每个租户一份内核与 IO 路径；vBPF 主张「效率 + 受控共享 + 层级审计」，高频 eBPF 操作 **0.258–0.319 µs**（比原生全局 hook 快 **3.7–3.9×**） |
| **[[Lamprou-Semisolates-OSDI26]]** | 轻量 VM 作为「完全隔离」基线之一 | **需求反例** | 以 Docker v28.4.0 全隔离为对照，主张「**完全隔离解决不了『在真实环境中执行』这一需求**」——把 Firecracker 所代表的强隔离范式定位为与 semisolate 正交的目标 |
| **[[muShell-OSDI26]]**、**[[kSTEP-OSDI26]]** | 无直接实验，仅思想/工具关联 | **类比与方法学** | μShell 把 Firecracker/Kata 的「把信任边界压到最小、把检查放到硬件/特权层」作为 capability 强制的类比；kSTEP 的 `tick_until` + 确定性 trace 提供了「验证 Firecracker 场景下 CPU 配额与亲和性语义是否真被调度器尊重」的基础设施 |

## 二、机制剖析与跨批次张力

### 1. 有状态 AI 智能体沙箱：从“整机 MicroVM 快照”下沉至“VM 内增量分支”（[[DeltaBox-ATC26]]）
在 MCTS 测试时搜索与树形强化学习（RL）Rollout 中，智能体需要高频对沙箱执行检查点保存与回滚。[[DeltaBox-ATC26]] 指出，直接沿用 Serverless 思路在 Firecracker 之上做整机或块设备级差异快照（`FC-Diff+dm`）及整机快照克隆（如 E2B、CubeSandbox），会在关键路径上暴露严重开销：
- **整机级 C/R 开销**：`FC-Diff+dm` 单次检查点需 647.9 ms、恢复高达 2568 ms；基于 VM 快照的 E2B 与 CubeSandbox 恢复也分别需要 424.7 ms 与 643.9 ms。
- **VM 内双层增量解耦**：DeltaBox 将 Firecracker 作为外层任务隔离容器，把同一任务的多个探索分支收拢至单台运行中 microVM 内部——文件系统侧通过内核态 `DeltaFS`（$O(1)$ 约 0.19 ms `hotswitch` 层切换 + XFS `reflink` 块级 CoW）隔离各分支 `overlay` 上层，进程侧通过 `DeltaCR` 在 LLM 推理延迟窗口内热 `fork` 冻结模板并异步执行 CRIU `soft-dirty` 增量转储。该设计在保持外层 VM 强隔离的同时，将 MCTS 轨迹的状态管理开销压低至 1%–2%（总耗时为纯基准的 1.01–1.02 倍），RL 扇出较 E2B/CubeSandbox 提速 10.4–24.7 倍；但同时也指出，同一任务内共享 guest 内核会使跨分支隔离强度弱于每分支独立 microVM。

### 2. 嵌套虚拟化云栈：解决“数据就绪但 `EPT02` 转换未就绪”（[[PAVE-ATC26]]）
当云厂商在 IaaS 虚拟机（L1）内部运行 Firecracker microVM（L2）以托管多租户 Serverless 函数时，L0 宿主机必须把 L1 的 `EPT12` 与自身的 `EPT01` 合成为最终 `EPT02`。[[PAVE-ATC26]] 基于 `Firecracker` v0.21 与 `FaaSnap` 诊断出传统嵌套 KVM 恢复的核心症结：
- **懒惰 `EPT02` 建表主导恢复延迟**：即便快照字节已完全预驻留内存（`Cache-Nested`），每次首次访存仍需走五步嵌套 vmexit 路径，EPT 处理耗时仍达 149 ms（占总恢复执行时间的约 40%）；在 64 并发突发下，`FaaSnap-Nested` 在 11 个负载几何均值上比裸金属 `FaaSnap-BM` 慢 14.66×。
- **L0/L1 协同预构建与跨 VM 只读共享**：PAVE 修改 L1 侧 Firecracker + `FaaSnap` 导出工作集元数据（不传递 HPA），由 L0 后台线程消费元数据提前合成**只追加、不可写**的共享 `EPT02` 层级树，并对各 L2 VM 的后续写入采用局部路径分叉的按 VM CoW 覆盖层（仅约 5.06% 的候选干净页会在运行时分叉）。在保持 L2 客户机完全无修改的前提下，PAVE 将 64 并发下的嵌套额外开销从 14.66× 收敛至 2.06×，且每快照共享 EPT 仅占均值 291 KB（每 VM 覆盖层均值 420 KB）。

### 3. 远端分离式内存 SnapStart：以 VMM 为锚点的内核旁路 RDMA 协同（[[Joseph-ATC26]]）
当快照存储于远端分离式内存池时，传统方案（包括原生 Firecracker 搭配网络文件系统或经由内核 swap 的 TrEnv）沿 `RNIC → 宿主机内核 → VMM → 客户机` 路径分页，受限于双拷贝、用户态–内核态切换与并发预取争用（单次远程缺页 15–24 µs，远高于约 3 µs 的硬件下限）。[[Joseph-ATC26]] 基于 Firecracker 0.21.0 与 Linux 5.15 内核补丁提出突破方案：
- **网络到客户机放置契约**：作者指出用户态 VMM 是恢复路径上唯一同时掌握 RDMA 元数据、客户机物理地址（GPA）与内存可见性的层级。Joseph 在 Firecracker VMM 内引入闭式地址映射 $\text{remote\_addr} = \text{remote\_snap\_base} + (\text{GPA}\ \&\ \text{0x3FFFFFFF})$（针对 1 GB 对齐快照）、按需扩展的 16 MB 每 VM 钉扎本地帧池以及跨 VM 复用的持久 RC QP 池。
- **RNIC 直接写入与零拷贝发布**：缺页时内核预分配池帧，VMM 直接发起带本地 `lkey`/IOVA 的聚合 `RDMA_READ` 将远端快照 DMA 写入该物理帧，并搭便车预读动态窗口 $[p, p+W)$；用户态 CQ 轮询确认完成后，再调用定制的 `UFFDIO_MAP` 无拷贝发布 EPT 映射。在保持未修改客户机 OS 的前提下，平均单次缺页降至 4.5 µs，47 GB 内存即可支撑 200 个并发实例，内存占用较 `FaaSnap` 与 `TrEnv` 分别平均节省 58.5% 与 34.6%。

---

## 三、跨论文暴露的共性约束与前沿演进

综合上述研究，当前基于 Firecracker `v0.21` 系列展开的系统优化普遍呈现三项共性约束：
1. **1 GB / 4 KB 规格假设与大内存扩展挑战**：[[PAVE-ATC26]] 与 [[Joseph-ATC26]] 的原型均围绕 1 vCPU / 1 GB DRAM、4 KB 页粒度的经典 Serverless MicroVM 展开评测（例如 Joseph 的位掩码映射与 PAVE 的 4 KB `EPT02` 共享路径）；面向更大内存的推理型或智能体 MicroVM 时，如何演进至分段地址索引与 2 MB 大页混合 CoW 仍是开放问题。
2. **数据面下沉与信任边界重划**：无论是 [[PAVE-ATC26]] 将 `EPT02` 构造权委托给 L0 并依赖同 L1 共置共享，还是 [[Joseph-ATC26]] 为复用持久 QP 池令同一恢复 VMM 下的多实例共享 host-wide PD（依赖 VMM 软件校验传输组归属而非硬件 PD 隔离），提升恢复性能均伴随对信任边界或调度的显式假设。
3. **沙箱粒度的双向分化**：在通用 Serverless 函数隔离中，Firecracker 仍作为每函数/每租户的强隔离边界持续深化底层虚拟化与网络协同（[[PAVE-ATC26]]、[[Joseph-ATC26]]、[[Mosaic-Serverless-ATC26]]）；而在高频率分支探索的 AI 智能体场景中，[[DeltaBox-ATC26]] 则将其定位为外层任务容器，把高频分支回滚收敛至 VM 内部。

### 1. 从「快照边界」到「最小 TCB」：三条结构性张力

ATC 2026 的三篇核心论文（[[PAVE-ATC26]]、[[Joseph-ATC26]]、[[DeltaBox-ATC26]]）都在**接受 VM 快照边界**的前提下做优化，分别把嵌套恢复、远端内存分页、VM 内分支各自推进一步。OSDI 2026 则从三个更靠上的层面挑战了这个共同前提：

- **快照边界与沙箱边界应当解耦（[[Holmes-ProcessSnapshot-OSDI26]]）**：这是本届对 Firecracker 最直接的挑战。它量化了 VM 边界的**两笔结构性税**：活跃内存膨胀 **1.2–3.4×**（其中 **19%–50%** 是可跨函数共享的非私有页），以及 guest 时钟跳跃导致的 housekeeping storm（抢占执行最多 **10 ms**，占端到端 **22%–79%**）。这与 ATC 2026 把优化全部投在「快照字节如何预取/预构建 EPT」上是**正交且部分否定**的：如果边界选错，边界内的恢复工程做到极致也只能拿到 0.6–18 ms 这个量级的下限。Firecracker 的应对方向是把 VM 用于隔离、把进程/`spliceVMA` 用于恢复——[[Arca-OSDI26]] 从另一侧（换掉进程模型）到达同一结论。
- **「最小 TCB」可转化为「租户可扩展」（[[GoodKit-OSDI26]]）**：ATC 2026 把 Firecracker 的极简设备模型当作**性能优势**（更少退出、更确定的内存足迹）；GoodKit 把它读成**归属优势**——hypervisor 必须由云厂商控制，而 VMM 是**每租户一个用户态进程**，归属权可下放，因此租户可以带自己的观察者进来，只需 3,803 行 Rust（库的 **5.1%**）。这是一个 ATC 2026 未讨论过的新架构属性：Firecracker 的小体积不只是快，而是**允许在不碰 hypervisor 的前提下改变虚拟化栈的功能边界**。
- **vCPU 抽象是优点也是天花板（[[vBOIDs-OSDI26]]）**：ATC 2026 的嵌套与快照工作都默认「1 vCPU / 1 GB、4 KB 页」的经典 MicroVM 规格；vBOIDs 则从调度侧给出该规格的反面：固定 vCPU 数在 RPC 扇出深的负载上把 MicroVM 锁在 **3k RPS**，反而输给容器绑核的近 5k RPS。这与 ATC 2026 侧的「1 GB 规格假设与大内存扩展挑战」构成同一约束的两个投影——**规格的刚性不只拖累内存扩展，也拖累调度弹性**。

### 2. 规格刚性、恢复口径与隔离默认值：三处印证与三处冲突

- **印证（1 GB / 4 KB / 1 vCPU 规格仍是主流）**：OSDI 2026 没有任何一篇扩展 Firecracker 内存规格；[[GoodKit-OSDI26]] 甚至进一步把默认配置压到 **1 vCPU**、guest 全为 Alpine + 5.10.198，证明「微型规格」在可观测性场景下同样成立。
- **演进（从「恢复更快」到「恢复边界该选谁」）**：ATC 2026 的指标是恢复延迟（[[PAVE-ATC26]] 3.30×/7.11×、[[Joseph-ATC26]] 4.5 µs/缺页、[[DeltaBox-ATC26]] 1.86 ms），OSDI 2026 的指标变成**相对热调用的倍数**（[[Holmes-ProcessSnapshot-OSDI26]] 1.01–6.34×）与**相对手工绑核的稳定性**（[[vBOIDs-OSDI26]] p95 <500 ms）——评价口径从「绝对值」转为「与不做虚拟化的差距」。
- **冲突（MicroVM 是容器稳定性的上界这一假设）**：ATC 2026 与业界直觉都把 MicroVM 视为调度稳定性的参照（vBOIDs 的动机测量部分成立）；但 [[vBOIDs-OSDI26]] 的 Social Network 结果与「用容器达到 vCPU 式稳定」的目标一起说明：**MicroVM 的稳定性来自『暴露的单元少』而不是『用了虚拟化』**，这一因果拆解直接启发了用内核 BOID 取代 VM 抽象。
- **冲突（隔离强度的默认选择）**：[[Lamprou-Semisolates-OSDI26]]、[[vBPF-OSDI26]] 与 [[vBOIDs-OSDI26]] 三篇都把「一律上 MicroVM」当作过度反应：分别以 semisolate（可撤销、可堆叠的用户态隔离）、eBPF 命名空间（受控共享）与 BOID（内核粗粒度实体）作为轻量替代。Firecracker 的适用域因此在本届被收缩为「**多租户不可信代码 + 需要硬件边界**」，而不是通用默认。

### 3. 冷启动预算的层次、前提与粒度

NSDI 2026 的三项工作没有直接测 Firecracker，但分别从层次、前提与粒度三侧，把它所代表的「快照复用」路线放回了端到端链路里：

- **层次：microVM 启动慢不是端到端慢的主因（[[KubeDirect-NSDI26]]）**。控制面消息段就要 **10–35 ms**/对象，而每个对象要串行穿过五个控制器并每次落 etcd；把沙箱管理器换成快速实现后，端到端几乎无变化（`K8s+` 对 `K8s`），只有同时把控制面换成 **≤64 B** delta 直连（`Kd+`）才达到亚秒级。对 Firecracker 的含义很直接：**ATC 2026 把恢复压到 1.86 ms（[[DeltaBox-ATC26]]）或 4.5 µs/缺页（[[Joseph-ATC26]]）之后，剩下的尾巴已经不在 VMM 里**，而在它上方那五段串行结构上。
- **前提：复用沙箱不是免费默认值（[[WasmServerless-NSDI26]]）**。为防状态泄露，Wasabi **每请求销毁 WasmEdge VM 与 threaded cgroup**，用约 **1 ms** 重建成本换「无跨请求残留」，并明说这与「复用沙箱换冷启动」的主流做法相反。这不是否定快照路线，而是给出了它的**适用前提**：只有当恢复本身足够便宜且状态残留可接受（如无状态函数）时复用才成立；一旦共享同一个执行环境，就多了一条跨租户泄露路径（Wasabi 的共享 multiplexer 又把该风险换成了 runtime 0-day）。
- **粒度：栈内优化不包含核级隔离（[[SpareCPU-NSDI26]]）**。cgroups 的 shares/quota 无论如何组合都守不住尾延迟（MySQL P99 高出 standalone **250%** / **225%**），而 Firecracker 的固定 vCPU 数在另一侧也已被 [[vBOIDs-OSDI26]] 判定为高扇出下的刚性上限。两篇合起来：**microVM 提供的是隔离边界与可预测的暴露单元，不提供性能隔离**，后者必须另做。

---

## 四、关联概念与脉络

- **核心技术领域**：[[Serverless-Computing]]、[[Snapshot-Restore]]、[[Disaggregated-Memory]]、[[RDMA]]、[[AI-Agent-Systems]]、[[LLM-RL-Training]]、[[Confidential-Computing]]
- **ATC 2026 相关论文**：[[DeltaBox-ATC26]]、[[PAVE-ATC26]]、[[Joseph-ATC26]]、[[Mosaic-Serverless-ATC26]]、[[FaaSnap]]
- **OSDI 2026 相关论文**：[[GoodKit-OSDI26]]、[[Holmes-ProcessSnapshot-OSDI26]]、[[vBOIDs-OSDI26]]、[[Arca-OSDI26]]、[[Janus-OSDI26]]、[[NestedSEV-OSDI26]]、[[vBPF-OSDI26]]、[[Lamprou-Semisolates-OSDI26]]
- **相关实体**：[[Kata-Containers]]、[[QEMU]]、[[Kubernetes]]、[[Linux]]
- **NSDI 2026 相关论文**：[[KubeDirect-NSDI26]]（控制面层次与冷启动预算）、[[WasmServerless-NSDI26]]（每请求重建 vs 复用沙箱）、[[SpareCPU-NSDI26]]（核级隔离不在 VM 边界内）
