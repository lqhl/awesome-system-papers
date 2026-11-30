---
type: paper
title: "Wallet：把机密虚拟机与函数执行模型真正融合的机密 Serverless"
full_title: "Wallet: Confidential Serverless Computing"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-sabanic.pdf]]"
source_md: "[[nsdi2026-sabanic.md]]"
tags: [confidential-computing, serverless, cvm, tcb-reduction, attestation]
updated: 2026-11-30
---

# Wallet：把机密虚拟机与函数执行模型真正融合的机密 Serverless

> **原题**：Wallet: Confidential Serverless Computing

## 核心问题与洞察

机密虚拟机（CVM）是让 serverless 在不可信云上跑的自然选择：它保护整个 VM 的机密性与完整性，且不需要改应用。但把 serverless 直接塞进 CVM 会同时踩到六个坑（§3），而且这六个坑共享一个根因——**CVM 的设计假设是「一台 VM 一个租户、跑得久」，serverless 的假设是「一个函数一个租户、跑几十毫秒」**：

- **TCB 过大**（§3.1，表 1）：CVM 里那套完整 guest OS 让 TCB 到 4.8M LoC，比 Gramine LibOS 的 2M 还大一倍多。guest OS 在信任边界内，意味着它的任何漏洞都是机密计算的漏洞。
- **启动慢**（§3.2，图 1a）：CVM 启动约 8.3 s，是普通 VM（3.7 s）的 2.2 倍，来自每 VM 密钥生成与内存预加密、启动状态度量、同步签发 report。这个延迟经常比函数寿命还长。
- **网络差**（§3.3，图 1b/1c）：hypervisor 读不到 CVM 内存，只能走 bounce buffer + 加密。SNP VM 的 iPerf 吞吐只有普通 VM 的 17%，跨实例通信延迟比 Gramine/Kata 高最多 59×。函数链式调用把这个代价乘上链长。
- **密度低**（§3.5，图 2b）：加密内存无法被 KSM 去重，单节点 CVM 数量还被加密密钥数卡死（实验环境 509）。500 个并发函数要 168 GB，MicroVM 只要 8.5 GB。
- **调度差**（§3.4，图 2a）：每节点 CVM 少 → 暖实例少 → 冷启动多；Azure trace 仿真里 CVM 在所有分位上都比 VM/microVM 慢。
- **度量贵**（§3.6，图 2c）：量一遍 guest 内核要 1.1 s，对毫秒级函数占比荒谬。

**核心洞察**：CVM 其实已经给了硬件分区（AMD SEV-SNP 的 VMPL 四层、Intel TD-partitioning 三层嵌套），那就把它当「一台机器里的 TrustZone」用——把 guest OS 踢出信任边界降到低特权域，把每个函数放进独立的 trustlet，只让一个极小的 trusted monitor 待在最高特权域。同时，「加密内存导致快照与内存共享不可用」这个前提在**同一个 CVM 内部**被绕开了：页表在 monitor 手里，共享页仍然是同一把密钥。

## 核心设计

**四个角色**（图 3）：

- **trusted monitor**（VMPL-0）：Wallet 唯一永远可信、永远不可变的组件。管内存、管 trustlet 下发、管 attestation、管调度。
- **guest OS**（VMPL-2，不受信）：只做「收请求、转发给 monitor、托管 serverless 框架」。它出漏洞不影响函数。
- **trusted processes**（与 trustlet 同域，内部再用 ring0/ring3 分层）：**zygote** 是预初始化的运行时模板（如 Python），**trustlet** 是由 zygote 经写时复制 fork 出来的执行实例。
- **zygote registry**：发布 zygote 镜像，按 manifest 度量校验。

**五个机制**（§4.4）：嵌套机密执行（硬件分区 + 页表）、解耦 guest OS、可信进程模板、动态可加载 LibOS、数据中心化网络。

**生命周期**（图 4）分三档，这是全文的性能骨架：**cold**（registry 拉 zygote 并度量，含 monitor + 60 MB zygote 度量约 1.1 s）、**lukewarm**（zygote 已在，CoW fork 出 trustlet，10.3 ms）、**warm**（复用 trustlet，<10.3 ms）。monitor 对外只有 8 个系统调用（表 2）。

**隔离怎么落地**（§5.1）：VMPL 只有 4 层，装不下「monitor + guest OS + N 个 trustlet」。做法是分区之上再叠常规 ring 保护——函数代码跑 ring3、monitor 管理代码跑 ring0、guest OS 在 VMPL-2。trustlet 的页表只能由 monitor 改，所以「同一 VMPL 域内互相看不见」是靠页表而不是靠硬件域实现的。这个设计同时解锁了页共享，也就是 CoW 与数据对象的前提。

**数据对象**（§5.4，表 3，图 6）：`createObject` / `getObject` / `getInputObject` / `setOutputObject`。传数据不走网络栈，而是 monitor 改页表把同一块物理页授权给生产者（写）与消费者（读），**一个对象最多挂两个 trustlet**。函数链因此退化成共享内存传递；跨宿主时回落到标准 CVM I/O，接口对用户透明。

**差分 attestation**（§5.5）：冷启动时按策略核对 zygote 与函数度量；之后的每次调用只度量可变部分（函数、输入、输出），monitor 与 zygote 的度量复用缓存；链式调用把前序函数的度量串进最终报告。协议用 Tamarin Prover 在 Dolev-Yao 模型下证了 secrecy 与 authenticity（§6），但证明的是协议本身，不含实现。

## 关键证据

平台：AMD EPYC 7713P（64 核）+ SEV-SNP，1 TB DDR4，NixOS 24.11，VM 内 Ubuntu 22.04 + VMPL 内核 6.5。基线：Native / Gramine LibOS / Kata / KVM-Linux VM / SEV-SNP CVM。

- **SeBS 端到端**（图 7）：cold/lukewarm 平均比 CVM 快 93.44%，比 KVM 快 83.99%、Kata 51.04%、Gramine 32.85%；最冷的 cold（无 zygote）比 CVM 快 85.10%，但比 Kata 慢 11.25%、比 Gramine 慢 52.57%。**warm 只快 14.97%，且比 Gramine 慢 15.63%**——收益几乎全部集中在建立环境这一段。
- **调用延迟**（图 8a）：lukewarm p50/p99 = 0.019/1.06 s，cold = 1.57/12.34 s；对比 CVM 21.25/22.10 s、VM 7.5/8.0 s、Kata 1.93/2.10 s。
- **CoW 是 lukewarm 的关键**（§7.3.1）：trustlet 创建从 66 ms 降到 0.11 ms，代价是运行期页错误，warm 场景下约 1%。
- **内存与密度**（图 2b、图 8c）：500 个并发函数的 CVM 需要约 168 GB，Wallet 是「147 MB 基线 zygote + 每函数 60 KB」，论文据此给出最高 907×；trustlet 平均与 zygote 共享 170 MB。
- **通信**（图 1b、图 9）：同宿主函数间延迟比 CVM 低 1.4–27×；函数链比 CVM 低 16.7–30.2×，比 Kata 低 11.8–20.9×，比 KVM 低 15.2–30.1×，且链越长差距越大。
- **规模仿真**（§7.6，图 10）：Azure Functions trace，30 分钟 / 4k 函数 / 410 万次调用，100 节点 × 32 槽。p50/p99 调用延迟 Wallet 5 ms / 1.5 s，VM 1.3 s / 33 s，CVM 489 s / 881 s；per-function slowdown p50/p99 分别为 1.02/7.06、13.98/8658、2682/391257。
- **度量**：cold 下 1.1 s 降到 lukewarm 下 0.5 ms 以内（图 2c）；原型未启用 SHA 硬件加速。

**收益边界**：I/O 一旦超过一页就退化——`dna-visualisation` 的 112 MB 输出要约 122 ms 传输，`image-recognition` 的 100 MB 输入反而比基线更慢（§7.2、§7.3）。内存预分配能带来 49.22%（cold）/4.72%（warm）的提升，但预分配 16 GB 会让启动多花 238 s（§7.3.1）。

## 隐含假设与批判性分析

1. **端到端对比里刻意排除了度量时间**（§7.2 明写"Wallet does not include the time of measurement calculation for a fair comparison"）。但差分 attestation 正是本文的两大卖点之一。把成本从对比中摘掉后，93% 的加速里有多少属于「不度量」、多少属于「不启 guest OS」，论文没有拆开。
2. **原型不支持外部网络与 `fork()`**，因此 SeBS 里 `uploader`、`crud-api`、`video-processing` 被排除（§7.1）。而「网络是 CVM 的痛点」正是动机之一，被排除的恰好是走网络的那三类。剩下 6 个函数里，表现弱势的 `image-recognition` 反而暴露了跨 VMPL 数据搬运的问题。
3. **抽象跨平台只给了架构论证**：实现与评测全部在 SEV-SNP 的 VMPL + ring 组合上；Intel 侧的 TD-partitioning 最多三层嵌套，是否够「monitor + guest + trustlet」这个布局，没有实验。
4. **monitor 是单点**：既承载信任又承载性能（内存管理、调度、attestation、页错误全走 monitor call）。CoW 把启动开销换成了运行期页错误，而页错误处理是 monitor 的关键路径——论文只给了一个「约 1%」的 warm 数字，没有给不同工作集大小下的页错误率曲线。
5. **侧信道被明确排除**（§4.2），但「同一 CVM 内多个 trustlet 共享物理核、共享 CoW 页」恰恰是新引入的跨租户侧信道面。reuse-based attack 的应对是「不同用户请求就重建 trustlet」，成本没有量化。
6. **907× 的算法值得推敲**：比值是「147 MB + 60 KB×N」对「168 GB」。168 GB 里包含每个 CVM 实例的完整 guest OS 内存，因此 N 很小时这个倍数会急剧缩小。论文只给了 N 到 500 的一段曲线，没有给交叉点或函数平均语义。
7. **zygote 镜像很大**：60 MB 到 691 MB（`image-recognition`），因为把 numpy、pytorch 全打进了基础镜像。这与「瘦 TCB」的目标存在张力——一个 691 MB 的度量对象本身就是攻击面与启动成本。
8. **循环函数链不支持**：§5.4 承认链可以成环导致永远不出结果，当前原型不检测，只留作未来工作。这在生产中会表现为静默挂起而不是报错。

## 关联脉络

- **CVM 侧的瘦 TCB 谱系**：SeveriFast 压 SEV 微 VM 的信任根、Gramine-TDX 把 LibOS 搬进 TD、Veil 与 NestedSGX 用 VMPL 在 CVM 内部署受保护服务、Erebor 做内核内特权隔离。Wallet 的独特之处是把 serverless 惯用的三件套（进程模板、CoW 冷启动、链式数据传递）整体搬进了 CVM 内部。并发工作 COFUNC 走的是「容器 + 微内核、把容器管理卸载到宿主」的另一条路。
- **与 [[Confidential-Computing]] 的主线一致**：TEE 的成本不在算力，而在启动、I/O、度量这三笔固定开销上。所以有意义的优化必然是把这三笔开销移出关键路径，而不是加速它们——Wallet 分别用 zygote 模板、数据对象、差分度量对应这三笔。
- **serverless 一侧的血缘**：zygote/CoW 来自 Android 进程模型与 Catalyzer / SEUSS / SOCK 这一系 fork-based 冷启动优化；数据对象共享内存来自 Pheromone / Nephele / CAP-VM 的数据中心化调度。Wallet 的贡献是让这两条线在「不可信 guest OS + 硬件分区」的约束下重新成立。
- **同批工作对照**：[[WasmServerless-NSDI26]] 在 Serverless 栈里分层集成 Wasm 换取隔离效率与互操作，与本篇「用硬件分区换隔离」是两种正交手段；[[KubeDirect-NSDI26]] 解决原生 Kubernetes 扛不住 FaaS 突发扩容，恰好是 Wallet 想接入的那层编排器的瓶颈；[[HydraServe-NSDI26]] 用模型预分发压低公有云 Serverless LLM 冷启动，与 zygote 预初始化思路同源但对象不同。基础设施侧可对照 [[Firecracker]]、[[Kata-Containers]]、[[QEMU]]、[[Kubernetes]]；评测负载来自 [[SeBS]]；快照路线参见 [[Snapshot-Restore]] 与 [[FaaSnap]]，而 Wallet 明确论证了在加密内存下「快照不可行、模板 + CoW 才可行」。隔离模型的边界讨论可参考 [[VM-Isolation-and-Introspection]]。
