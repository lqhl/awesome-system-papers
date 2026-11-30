---
type: entity
title: Kata-Containers
kind: system
aliases: ["Kata Containers"]
tags: [secure-containers, microvm, serverless-computing, kubernetes, nested-virtualization, resource-management, network-io, confidential-computing]
updated: 2026-11-30
---

# Kata-Containers

**Kata-Containers**（Kata Containers）是开源的轻量级虚拟化**安全容器（Secure Container）**运行时，通过将容器工作负载封装在独立的轻量级虚拟机（microVM，如基于 Cloud Hypervisor 或 QEMU）中，为多租户场景（如 Serverless 函数、不可信用户自定义函数与容器云平台）提供硬件或内核边界级的强隔离，同时无缝对接 `containerd` 与 `Kubernetes` 等云原生编排生态。

在 **ATC 2026** 收录的系统论文中，Kata-Containers 既是支撑跨层预置资源调度与配额动态调控的**生产级安全容器原型底座**（[[Unipool-ATC26]]），也是揭示弹性云虚拟机内嵌套安全容器网络性能悬崖的**核心评测载体**（[[Courier-ATC26]]）。此外，在智能体沙箱状态管理研究中亦被视为可迁移的目标微虚机环境（[[DeltaBox-ATC26]]）。

到 **OSDI 2026**，Kata-Containers 成为「安全容器跑在云 VM 里」这一部署形态的**唯一主战场**：[[Janus-OSDI26]] 直接把 Kata 三种嵌套后端（Kata-KVM / Kata-PVM / Kata-JANUS）拿来对比并在生产 Flink 上验收，[[NestedSEV-OSDI26]] 把机密容器当作 SEV L2 的典型负载，[[GoodKit-OSDI26]] 则把「如何从宿主侧观察安全容器内部」列为驱动需求。三者合起来把 ATC 2026 [[Courier-ATC26]] 发现的「网络悬崖」扩展为一份**嵌套税的三维账单**：CPU 世界切换、内存翻译、机密性传递。

**NSDI 2026** 的这批工作没有直接扩展 Kata，但把它们所代表的「安全容器默认强隔离」这一假设变成了一个可选档位：[[WasmServerless-NSDI26]] 把容器当**粗粒度编排单元**、Wasm 模块当细粒度执行单元，用容器充当第二道墙并给出四种隔离档位（从「跳用户共享」到「同函数独占」）；[[KubeDirect-NSDI26]] 则在 2×2 对照里证明，把安全容器的沙箱管理器做快几乎不提速（`K8s+` 对 `K8s`），真正决定冷启动的是控制面消息。

---

## 一、角色谱系：从运行时底座到嵌套税的评测载体

| ATC 2026 论文 | Kata 版本与部署形态 | 交互与扩展方式 | 关键发现或量化结果 |
|---|---|---|---|
| **[[Unipool-ATC26]]** | Kata `3.19.1` over Cloud Hypervisor（`containerd 2.1.6`、`Linux 6.6.138`、`Cilium 1.16.5`） | 作为安全容器运行时底座，通过 Kubelet 补丁在启动、空闲预置与激活三态间动态调整其 `cgroup` v2 CPU/内存配额 | 25-VM 真实集群削减 **82.0%** 预置 PPR CPU 核时与 **75.2%** 成本（100% PPR 命中率）；激活 P50/P99 延迟为 **91 ms / 461 ms**（较镜像冷启动提速 **49× / 16×**） |
| **[[Courier-ATC26]]** | Kata Containers `3.0`（8 vCPU / 16 GB，嵌套运行于 32 vCPU / 128 GB 的 $L_1$ PVM 云 VM 内） | 作为 $L_2$ 嵌套安全容器主要评测载体，以 $L_1$ 影子 IOMMU 与影子 virtqueue（叠加内核补丁）替代传统半虚拟化网络，对比 `virtio-net`、`vhost-net`、`vIOMMU` 与 `RunC` | 揭示嵌套下 `virtio-net` / `vhost-net` 吞吐较原生 `RunC` 暴跌 **91.7% / 61.4%**；Courier 使 TCP 吞吐较 `virtio-net` 提升 **9.36×**、4 实例混部满足 **1 ms** SLO 且比 `RunC` 优 **31.7%** |
| **[[DeltaBox-ATC26]]** | 可迁移微虚机沙箱目标环境（原型基于 Firecracker） | 提出 `DeltaFS` + `DeltaCR` 毫秒级增量检查点与回滚架构，并指出可直接迁移适配 Kata Containers 等安全容器环境 | 将智能体高频状态探索的分支恢复延迟压低至毫秒级（模板路径均值 **1.86 ms**） |
| **[[Janus-OSDI26]]** | Kata Containers 作为被测运行时；三种嵌套后端 Kata-KVM / Kata-PVM / Kata-JANUS；L0/L1/L2 全层 Linux **5.10.134** | **核心评测载体 + 被改造的嵌套栈** | 实现：客主 KVM **1,662 行**、PVM guest hypervisor **3,702 行**、嵌套客户机内核 **264 行**；100 万次 hypercall 均值：Kata-KVM **16,002** cycles、Kata-PVM **2,681**、Kata-JANUS **2,700**（VMFUNC 切 EPTP 几乎零成本）；多进程负载 +**339.7%** vs PVM、+**51.8%** vs KVM；多线程负载仅 +**37%** / +**13.3%**；Redis +9.7%/+45.1%、Memcached +4.4%/+48.2%；脏页跟踪开启后 Kata-KVM 写开销升 **175.5%**、JANUS 几乎无变化；生产 Flink 上 PVM 使总耗时 +**30%（C++）/ +20%（Java）**，JANUS 方案额外开销 **<5%** |
| **[[NestedSEV-OSDI26]]** | Kata/机密容器作为 SEV L2 的典型负载 | **机密性维度的对照** | 嵌套 SEV 代价区间 **平均 0.9%–30%**，但**高度依赖 L1 hypervisor 形态**：BitVisor 上 **0.4%–6.8%**、KVM 上 **10%–22%**、Xen 上高达 **34%–40%**（半虚拟化 L2 每改一个 PTE 就要 hypercall）；单层 SEV 已使单流 iperf 吞吐掉 **51%–53%** |
| **[[GoodKit-OSDI26]]** | 安全容器是需要被宿主侧观察的对象 | **需求驱动** | 把 VMI 观察者做成同 VMM 下的兄弟虚机；target 侧开销最多 **1.06×**（LibVMI 为 **5.15×–37.6×**）；四个异构观察者平均 **1.16×** |
| **[[vBPF-OSDI26]]** | 容器/微虚机作为隔离谱系的一端 | **隔离强度对照** | MicroVM 提供「完全不可见」硬隔离；vBPF 以与 cgroup 正交的层级命名空间做「效率 + 受控共享 + 层级审计」，高频操作 **0.258–0.319 µs** |
| **[[Lamprou-Semisolates-OSDI26]]** | Firecracker/Kata 一类轻量 VM 作为「完全隔离」基线 | **需求反例** | 以 Docker v28.4.0 全隔离为对照，主张完全隔离无法满足「在真实环境中执行」的需求——安全容器的强边界在此类场景下是过度设计 |
| **[[kSTEP-OSDI26]]**、**[[muShell-OSDI26]]**、**[[Xiao-MobileCPUSched-OSDI26]]** | 无直接实验，工具/类比关联 | **方法学与类比** | kSTEP 的确定性 trace 可用于验证安全容器场景下 CPU 配额与亲和性语义是否真被调度器尊重；μShell 把「信任边界压到最小」引为 capability 强制的类比；MUSCHED 指出跨边界优先级反转（Binder/跨 cgroup）在容器与微虚机场景同样存在，但其传播机制局限在 Binder 与本地锁 |

## 二、核心议题与系统行为剖析

### 1. 预置容器资源超卖与动态 cgroup 调控（[[Unipool-ATC26]]）

在 FaaS → CaaS → IaaS 三层堆叠云平台中，由于下层无法区分“正在处理请求的活跃容器”与“空闲等待激活的预置暖容器（PPR）”，平台被迫为空闲容器保留 100% 请求配额，导致成本膨胀 **2.6×–4.6×**（[[Unipool-ATC26]] §1–§2）。

[[Unipool-ATC26]] 选择基于 **Cloud Hypervisor 的 Kata-Containers（`3.19.1`）** 构建跨层统一预置池原型，利用其标准化的 Linux `cgroup` v2 边界在不改动容器运行时内核、镜像格式或 CNI（Cilium）的前提下实现精细化三态配额管理（§4–§5）：
- **三态配额包络切换**：通过自定义 `PreProvisionPool` CRD 与 Kubelet 补丁，使 Kata Containers 实例在状态流转时动态调整宿主机侧 `cgroup` v2 限制：`booting` 启动阶段分配 **250 millicores、256 MiB** 启动包络以保障快速拉起；进入 `idle` 预置阶段后立即收紧至 **100 millicores、64 MiB** 空闲包络（满足最小资源预留 `MRR` 下界并释放冗余容量供超卖）；请求到达进入 `active` 激活态时再瞬时恢复用户请求的全额物理配额。
- **超卖收益与尾延迟边界**：在 25 台 Azure D16s\_v3 VM（23 个工作节点共 368 核）真实集群回放中，该方案将空闲 PPR 占用从约 224 核压缩至约 40 核，3 小时集群成本从 \$49.50 降至 \$12.29（**-75.2%**），激活命中率保持 **100%**；但由于低到达压力（AP）池承受更高超卖倍率且优先成为腾挪驱逐对象，突发并发下的 cgroup 配额恢复与轻量驱逐使 P99 激活延迟由无超卖基线的 249 ms 升至 **461 ms**（差值在 212 ms 以内，§5.2）。

### 2. 云虚拟机嵌套部署下的网络 I/O 悬崖与直通方案（[[Courier-ATC26]]）

由于公有云大规格裸金属实例交付慢（阿里云实测 192 vCPU 实例启动需 **232.4 s**，同规格云 VM 仅需 **22.4 s**，快 10.4 倍以上）且部分地域库存受限，云厂商广泛将 Kata Containers 部署于弹性云 VM（$L_1$）内部，形成“宿主机 $L_0$ — 云 VM $L_1$ — 嵌套 microVM $L_2$”的三层虚拟化栈（[[Courier-ATC26]] §1–§2.2）。

[[Courier-ATC26]] 以 **Kata Containers 3.0** 作为核心基准，量化暴露并解决了嵌套架构下的网络瓶颈（§3–§5）：
- **半虚拟化网络（PV）性能退化**：即使通过 PVM 绕过了 $L_0$ 对嵌套 CPU/内存硬件虚拟化支持的缺失，`virtio-net` 与 `vhost-net` 仍需跨越 $L_2$ 与 $L_1$ 前后端产生高频 VM exit 与多次内存拷贝。在 PVM 上运行 Kata Containers 3.0 时，相比直接在 $L_1$ 运行的 `RunC`，`virtio-net` 与 `vhost-net` 的网络吞吐分别最高下降 **91.7%** 和 **61.4%**；在 1 ms QoS SLO 的 CloudSuite Data Caching 4 实例混部场景下，`virtio-net` 的 P99 延迟从 10.08 ms 恶化至 **115.3 ms**，`vhost-net` P99 同样违约（§3，§5.3）。
- **客体内影子 IOMMU 透明直通**：由于主流 x86 公有云缺少两阶段硬件 IOMMU，$L_0$ 无法识别 $L_2$ 的嵌套物理地址 $GPA_{L_2}$。Courier 在 $L_1$ 引入结合 VFIO 的**影子 IOMMU** 与**影子 virtqueue**，在不修改 $L_0$ 宿主机代码的情况下校验并重写描述符地址（配合约 297 行 $L_2$ 内核补丁、Direct Kick、Used-Ring Passthrough 与 Shadow Flags Passthrough），使直通至 $L_1$ 的网卡直接对 Kata Containers 的 $L_2$ 内存执行零拷贝 DMA。
- **实测效果与硬件配额权衡**：在双路 Intel Xeon Platinum 8369B 平台（$L_1$ 挂载 4 个 VFIO 直通 `virtio-net` 设备）上，Kata Containers 3.0 启用 Courier 后 Netperf TCP 吞吐较 `virtio-net` 提升最高 **9.36×**、较 `vhost-net` 提升 **96.7%**（与 $L_0$ 辅助的 `vIOMMU` 差距在 **3%** 内）；Redis（16 客户端）与 Memcached（64 客户端）吞吐较 `virtio-net` 分别提升 **95.93%** 与 **3.76×**；CloudSuite 4 实例混部在强隔离下比 `native` `RunC` 表现高出最高 **31.7%**。但其代价在于每个直通安全容器需占用宿主机暴露给 $L_1$ 的独立 ENI/PCI 接口，单 VM 高密度混部数百个低流量 Kata 实例时需采用“NIC 感知的混合放置”（仅网络密集型容器启用 Courier，其余回退 PV 网络），且内存回收遇在途 DMA 描述符时需直接终止 $L_2$ 容器以保障安全（§4.4、§6）。

### 3. 嵌套税的三笔账：内存翻译、机密性传递与可观测性（[[Janus-OSDI26]]、[[NestedSEV-OSDI26]]、[[GoodKit-OSDI26]]）

ATC 2026 的 [[Courier-ATC26]] 从**网络数据面**切入，用影子 IOMMU + 影子 virtqueue 把 `virtio-net`/`vhost-net` 相对 `RunC` 的 **91.7% / 61.4%** 吞吐暴跌拉回到 **9.36×** 提升。OSDI 2026 的三篇工作说明：网络只是嵌套税的一个分项，而且**三个分项的根因与解法互不相同**。

- **内存翻译税（[[Janus-OSDI26]]）**：三层页表要塞进硬件两层翻译，现有两条路线（L1 主导的 PVM-on-EPT、L0 主导的 EPT-on-EPT）**各自只赢一半**——访问从未触碰的 inactive 内存时 EPT-on-EPT 耗时接近 PVM-on-EPT 的 **2 倍**，访问已建好映射的 active 内存时反而更快；真实应用是混合访问，所以两者都只能算半成品。Janus 的解法是**按信息可见性重切职责**：CPU 世界切换全留 L1（switcher + VMFUNC 切 EPTP，不 trap 到 L0），内存翻译全交 L0（唯一同时看得见 GPA 与 HPA 的层），只新增**一个** hypercall。结果：多进程负载相对 PVM **+339.7%**、相对 KVM **+51.8%**；但**多线程负载只有 +37% / +13.3%** —— 这是该工作最容易被摘要口径（平均 +144% / +28.6%、最高 3×/6×）掩盖的分布事实。
- **机密性传递税（[[NestedSEV-OSDI26]]）**：与 Janus 目标相反——Janus 为性能让 L0 看得见 L2 的物理布局，Nested SEV 为机密性让 L0 绝不能看见 L2 的密钥与状态。它把「嵌套 SEV」拆成两种信任模型（L0+L1 都不可信 → SEV virtualization 给 L2 独立 SEV context；L0 不可信、L1 可信 → SEV passthrough 共享同一 context 以支持 VM introspection），并用 **emulation-less multiplexing**（SEV context 永远只存在于物理 AMD-SP 内，L0 只做参数翻译）与 **SEV context decoupling**（从 VM 对象上剥离 context，从而不需要 VMPL 也能共享）两项技术实现。代价区间 **0.9%–30%**。
- **可观测性税（[[GoodKit-OSDI26]]）**：安全容器的价值恰恰是不信任容器内任何东西，因此 in-guest agent 路线自相矛盾；而 out-of-VMM 路线（LibVMI 式 pause/resume）要付 **5.15×–37.6×** 的减速。GoodKit 的解法是把观察者放成同 VMM 下的兄弟虚机，并让观察者**加入 target 内核的同一把锁**来获取一致性——代价是观察者进入了 target 关键路径（两个观察者就能让 target 因 rwlock 写者饥饿而卡死，需 mutualizer 才能解决）。

### 4. 跨批次的印证、演进与冲突

- **印证（嵌套税真实且可分项）**：[[Courier-ATC26]] 观察到「CPU 密集几乎无衰减、内存密集可退化两个数量级」，[[Janus-OSDI26]] 用同一句表述作为动机并在 8 个内存密集型应用上复现（多进程负载相对 KVM 提升 **51.8%**）。两者独立把矛头指向 **L0/L1/L2 三层职责划分**而非 Kata 本身——这是对「安全容器在裸金属上几乎无损失」这一前提的强确认。
- **演进（从「绕开」到「重切」）**：[[Courier-ATC26]] 的策略是**在不修改 L0 宿主机代码的前提下**在 L1 侧做直通（影子 IOMMU + 297 行 L2 内核补丁），本质是**绕开**嵌套；[[Janus-OSDI26]] 则动到 L0（**1,662 行** KVM 改动，新增一个 hypercall），本质是**重新分配职责**。两条路的运维含义不同：前者不动宿主但要求每个直通容器占一个独立 ENI/PCI 接口（需 NIC 感知的混合放置），后者不需要额外硬件资源但要带着 L1/L0 补丁升级。
- **冲突（「同一份嵌套开销数字」不存在）**：[[NestedSEV-OSDI26]] 显示同一负载在 BitVisor 上开销 **0.4%–6.8%**、在 Xen 上 **34%–40%**、在 KVM 上 **10%–22%**。这直接挑战 [[Courier-ATC26]] 与 [[Janus-OSDI26]] 隐含的「KVM 家族 L1」单一基线——**Kata 的嵌套代价是 L1 hypervisor 形态的函数，而不是一个可引用的常数**。
- **冲突（网络直通 vs 页表重切的哲学不兼容）**：[[Courier-ATC26]] 的收益建立在「每个安全容器一套硬件队列」上（安装密度与网络密度强耦合），[[Janus-OSDI26]] 的收益建立在「L0 托管 `EPT_0→2`」上（不消耗额外 PCI 资源，但 L0 因此看得见 L2 的物理布局）。两者都能把网络/内存开销拉回个位百分比，但一条路线把成本推向**硬件配额**，另一条把成本推向**信任边界**——在机密容器场景下后者与 [[NestedSEV-OSDI26]] 的威胁模型直接冲突。

> **评测口径提醒**：Janus 的实验室部分只与 Kata-KVM / Kata-PVM 比，与 `RunC` 的对比只出现在生产 Flink（<5%）；Nested SEV 没有 L2 数量扩展性实验，且 BitVisor 恰好只支持单 VM，无法展示其「多 L2」核心卖点。引用「Kata 嵌套开销」时应同时给出 L1 hypervisor 与工作负载形状（多进程 vs 多线程）。

### 5. 档位化：安全容器从默认隔离降为可选档位

NSDI 2026 的两项工作没有与 Kata 直接对比，但它们把 ATC / OSDI 两个批次默认的「多租户 = 上安全容器」拆成了两个独立选择：

- **隔离强度可以按租户关系分档（[[WasmServerless-NSDI26]]）**。Wasabi 把容器降为**粗粒度编排单元**（默认 6.5 GB 的 WasmBox），细粒度隔离交给 Wasm SFI 与线程级 cgroup，并给出四种可部署档位（跨用户共享 / 同组织 / 同应用 / 同函数）。容器在这里不再承担「租户间不可信代码」这一唯一职责，而是承担两件不同的事：提供第二道墙，以及保留与平台控制面、sidecar 网络、既有容器化应用的互操作。代价是把 TCB 扩到「宿主 OS + 共享 runtime」——一个 WasmEdge 0-day 就是跨租户事件（且论文无攻击实验）。
- **安全边界不提供性能隔离（[[SpareCPU-NSDI26]]）**。即使 Kata 给出了内核级边界，容器内的 CPU 共享仍然靠 cgroups，而后者已被证明无法同时提高利用率与守住尾延迟（MySQL P99 高出 standalone **250%** / **225%**），中断更是完全不可见（容器网络**中断量达裸机 NIC 的 3 倍**）。要真做性能隔离，需要内核模块、私有 Buffer 集与两阶段亲和（**30 µs** 完成一次核转移）——这与「换个运行时」是两条正交的工作。
- **对 Kata 的直接含义**：它的适用域从「多租户默认」被收窄为「**不可信租户代码 + 需要内核/硬件边界 + 不需要性能隔离**」三者同时成立；KubeDirect 又提醒，**容器启动快不等于服务就绪快**——沙箱管理器再快也拉不动五段串行控制面（`K8s+` 对 `K8s` 几乎无差异）。

## 三、关联概念与系统脉络

- **核心概念**：[[Serverless-Computing]]、Nested-Virtualization、[[Snapshot-Restore]]、[[AI-Agent-Systems]]、[[Confidential-Computing]]
- **底层协同组件**：PVM（为嵌套场景中的 Kata-Containers 提供 $L_1$ 软件 CPU/内存嵌套虚拟化底座）、[[QEMU]]（Kata 的设备后端）、[[Firecracker]]（与 Kata 并列的轻量隔离路线）
- **ATC 2026 相关论文**：[[Unipool-ATC26]]、[[Courier-ATC26]]、[[DeltaBox-ATC26]]
- **OSDI 2026 相关论文**：[[Janus-OSDI26]]、[[NestedSEV-OSDI26]]、[[GoodKit-OSDI26]]、[[vBPF-OSDI26]]、[[Lamprou-Semisolates-OSDI26]]
- **NSDI 2026 相关论文**（均为档位与预算口径的旁证，无直接实验对比）：[[WasmServerless-NSDI26]]、[[KubeDirect-NSDI26]]、[[SpareCPU-NSDI26]]
