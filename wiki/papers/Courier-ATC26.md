---
type: paper
title: Courier：云虚拟机中面向安全容器的宿主机透明直接网络 I/O
full_title: "Courier: Host-Transparent Direct Network I/O for Secure Containers in Cloud VMs"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857111.pdf]]"
source_md: "[[3828523.3857111.md]]"
tags: [secure-containers, nested-virtualization, network-io, virtio, shadow-iommu, vfio]
updated: 2026-11-29
---

# Courier：云虚拟机中面向安全容器的宿主机透明直接网络 I/O

> **原题**：Courier: Host-Transparent Direct Network I/O for Secure Containers in Cloud VMs

## 核心问题与洞察

为隔离不可信多租户负载（如 UDF 与 Serverless 函数），云平台广泛采用将容器封装进轻量级虚拟机（microVM）的**安全容器**（如 Kata Containers、RunD，§2.1）。尽管裸金属服务器可借助硬件虚拟化直接运行安全容器，但公有云裸金属交付慢且弹性不足：阿里云实测表明，启动大型裸金属实例（`ecs.ebmg9i.48xlarge`，192 vCPU、768 GiB 内存）需 232.4 s，而同规格云虚拟机（`ecs.g9i.48xlarge`）仅需 22.4 s（快 10.4 倍以上），更小规格 VM 仅需 19 s，且裸金属在部分地域易出现库存短缺（§1，§2.2）。因此，云平台普遍将安全容器部署于按需云 VM 内部，形成“宿主机 $L_0$ — 云 VM $L_1$ — 嵌套 microVM $L_2$”的三层虚拟化栈（图 1）。

针对 CPU 与内存的嵌套虚拟化，现有客体虚拟机监控器（如 [[PVM]]）已在 $L_1$ 内通过软件 switcher 与影子页表（SPT，直接将 $GVA_{L_2}$ 映射为 $GPA_{L_1}$）绕过了 $L_0$ 嵌套支持缺失的限制（§2.2，图 2）。然而，**嵌套网络 I/O 成为核心性能瓶颈**（§3，图 3）：
- **半虚拟化网络（PV）开销高昂**：`virtio-net` 与 `vhost-net` 需跨越 $L_2$ 与 $L_1$ 的前后端分离栈，导致频繁的跨层特权切换（VM exit）与多次内存拷贝。在 PVM 上运行 Kata Containers 的测试中，相比直接在 $L_1$ 运行的原生 `RunC` 容器，`virtio-net` 吞吐最高下降 91.7%，`vhost-net` 最高下降 61.4%（§3，图 3）。
- **传统设备直通在嵌套场景不可用**：单层直通依赖 VFIO 与硬件 IOMMU 限制 DMA 边界，但 $L_2$ 驱动注册的 DMA 缓冲区使用嵌套物理地址 $GPA_{L_2}$，而唯一有权配置硬件 IOMMU 的 $L_0$ 宿主机仅掌握 $GPA_{L_1} \to \text{HPA}$ 映射，无法识别 $GPA_{L_2}$（§1，§3.1）。支持两阶段转换的硬件 IOMMU（如 ARM SMMU）在主流 x86 公有云服务器上普遍缺位；而软件方案（`vIOMMU`、`coIOMMU`、`DVH`、`HyperTurtle`、Xen `PV-IOMMU` 等）均需改造 $L_0$ 宿主机、增加 IOTLB 协同与攻击面，并与内存超售等云特性冲突，难以在公有云落地（§1，§3.1）。

**核心洞察**：虽然 $L_2$ 无法直接借助 $L_0$ IOMMU 实现直通，但 virtio 规范通过软件可见的 virtqueue（由描述符链显式枚举 DMA 缓冲区地址）暴露 I/O 请求，且 $L_2$ 内存本就物理驻留于 $L_1$ 内存之中（§1，§3.2）。因此，**可将 DMA 隔离与地址重映射从 $L_0$ 的 IOMMU/页表层前移至 $L_1$ 的 virtio 提交边界**：在 $L_1$ 内构建结合 VFIO 的**影子 IOMMU（Shadow IOMMU）**与**影子 virtqueue（Shadow vring）**，在 I/O 提交前将描述符中的 $GPA_{L_2}$ 校验并重写为对设备合法的 $GPA_{L_1}$，从而在不修改任何 $L_0$ 宿主机代码的前提下，让直通至 $L_1$ 的 virtio 网卡直接对 $L_2$ 内存执行零拷贝 DMA。

## 核心设计

Courier 全部部署在可信的云 VM（$L_1$）及受控的 $L_2$ 客体前端中（$L_0$ 零修改；原型基于 PVM 与 Linux 5.10/6.6，约 1,700 行代码改动，§1，§4.1，§5，图 4），在不可信 $L_2$（用户态与内核态均视为潜在恶意，§3.3）威胁模型下实现了高吞吐、低延迟的直接网络 I/O：

1. **影子 IOMMU 与影子 Virtqueue（§4.2，图 5–6）**：
   - **控制面（图 5）**：拦截 $L_2$ 的 `create_virtqueue` 与 PCI BAR 写操作，在 $L_1$ 内存通过 QEMU 与 VFIO `ioctl` 分配对应的 shadow vring（含描述符表、可用环、已用环），作为唯一对设备可见的 DMA 契约；同时截获按需 DMA 映射请求 `pvdma_map`，钉住（pin）对应页面并调用 `vfio_dma_map`，在影子 IOMMU 中维护 $GPA_{L_2} \to GPA_{L_1}$ 映射表（G2H）。
   - **数据面与防 TOCTOU（图 6）**：$L_2$ 驱动仍操作原生 vring，但在 kick 时由 Courier 将描述符复制到 $L_1$ 私有快照（snapshot）后再做边界、对齐、结构一致性及 G2H 写权限校验，杜绝 $L_2$ 并发篡改引发的 TOCTOU 攻击。校验通过后将 $GPA_{L_2}$ 改写为 $GPA_{L_1}$（若跨越非连续 $L_1$ 物理页则自动拆分为多个连续影子描述符）并写入 shadow vring，设备直接对 $L_2$ 内存零拷贝 DMA。
2. **数据面与控制流加速（§4.3，图 7–8）**：
   - **Direct Kick（图 7）**：传统 virtio kick 需经“$L_2 \to L_1$ 内核 $\to L_1$ 用户态 VMM $\to L_1$ 内核”三次世界切换才写入 PCI BAR。Courier 在 $L_1$ 客体 Hypervisor 地址空间中建立 PCI BAR 的冗余映射，使 Hypervisor 拦截 $L_2$ kick 后直接在内核态上下文完成 shadow virtqueue 翻译与 BAR 写入，彻底绕过用户态 VMM，将路径压缩为单次 $L_2 \to L_1$ 退出。
   - **Used-Ring Passthrough（图 8）**：由于 virtio 要求描述符表、可用环与已用环物理连续，无法直接将 $L_2$ 已用环复用为影子已用环，而每次中断拷贝又会引入退出开销。Courier 观察到已用环仅包含完成索引而无敏感地址或载荷，遂通过 $L_1$ 内存虚拟化页表将 shadow used ring 以**只读**权限映射给 $L_2$ 并重指其引用，使 $L_2$ 无需陷入即可直接感知完成状态且无法伪造完成记录。
   - **Shadow Flags Passthrough**：将 shadow available ring 的 `flags` 字段以**只读**方式暴露给 $L_2$ 驱动。驱动在批处理前若检测到队列为空或中断抑制标志已清除，可直接跳过冗余写入，消除无效的中断抑制 VM exit。
3. **内存弹性管理与软件 IOTLB 刷新（§4.4，图 9）**：
   - 面对云平台内存超售回收（`pvdma_unmap`）且缺乏硬件 IOTLB 的场景，Courier 先从影子 IOMMU 移除 G2H 映射阻断新请求，再通过**增量描述符清理（descriptor sanitization）**在写入新描述符前将已被 shadow used ring 消费的旧槽位清零。
   - 回收扫描仅需检查 `[used_index, available_index]` 区间内的在途（in-flight）非零描述符（在设备预取与并发完成下仍保守安全）。若发现任何在途描述符指向待回收页，Courier 拒绝 `pvdma_unmap`、终止 $L_2$ 容器并阻断后续 kick，保持相关页面钉住直至设备复位或确认静默后再释放。

## 关键证据

作者在双路 Intel Xeon Platinum 8369B（128 核，256 GB RAM，Linux 5.10，THP 开启）上使用 32 vCPU / 128 GB 的 $L_1$ VM（挂载 4 个经宿主机 VFIO 直通的 `virtio-net` 设备）与 Kata Containers 3.0（8 vCPU / 16 GB）对比了 `native`（$L_1$ `RunC`）、`virtio-net`、`vhost-net`、`vIOMMU`（基于 4 个 `virtio-IOMMU` 设备的 $L_0$ 辅助性能上限参照）与 `Courier`（所有数据取 10 次均值，§5）：

- **微基准吞吐与延迟（§5.1，图 10–11）**：
  - Netperf（TCP 4–64 KB、UDP 1 B–1 KB）：Courier 的 TCP 吞吐较 `virtio-net` 提升最高 **9.36×**、较 `vhost-net` 提升最高 **96.7%**，与 $L_0$ 辅助的 `vIOMMU` 差距在 **3% 以内**（因 kick 路径同步 shadow vring，较 `native` 最多低 19.4%）；UDP 延迟较 `virtio-net` 和 `vhost-net` 分别降低最高 **28.5%** 和 **20.7%**。
  - `iperf3` 多线程测试（受单线程服务端限制在 2 线程达峰值）：在 2 并发线程下，Courier 带宽较 `virtio-net` 高 **119.2%**、较 `vhost-net` 高 **35.3%**，达到与 `native` 及 `vIOMMU` 相当的水平。
- **真实内存键值存储应用（§5.2，图 12–13）**：
  - Redis（`redis-benchmark` 读密集，256 B value）：相比 `virtio-net`，Courier 在 1 客户端与 16 客户端下吞吐分别提升 **24.5%** 与 **95.93%**；在 16 客户端下较 `vhost-net` 高 **26.4%**。
  - Memcached（`memaslap`，get/set 比 0.9，64 B key / 1 KB value，8 worker）：相比 `virtio-net`，Courier 在 8 与 64 客户端下分别提升 **53.6%** 与 **3.76×**；在 64 客户端下较 `vhost-net` 高 **30.7%**。
- **云负载与尾延迟隔离（§5.3，图 14–15）**：
  - 在模拟社交网络缓存的 CloudSuite Data Caching（Twitter trace，1 ms QoS SLO）单实例与 4 实例混部场景中，`virtio-net` 全部延迟指标均未达标（4 实例下 P99 延迟从 10.08 ms 飙升至 115.3 ms），`vhost-net` 的 P99 同样越过 1 ms 红线。
  - `native` `RunC` 在 4 实例扩展时因容器间干扰导致 P99 延迟恶化 60%；Courier 不仅在单实例下稳定满足 1 ms SLO，在 4 实例下更凭借强隔离与低开销比 `native` 表现高出最高 **31.7%**，与 `vIOMMU` 持平。
- **消融实验、开销拆解与长稳测试（§5.4，表 1–2）**：
  - 优化项消融（Netperf 16 KB TCP / 1 B UDP，表 1）：在基础 shadow IOMMU + used-ring passthrough（`base`：9962.9 Mbps，112.2 µs）上叠加 `kick` 使吞吐增至 24248.8 Mbps（+143.4%）、延迟降至 67.0 µs（-40.2%）；单独叠加 `intr`（shadow flags passthrough）使吞吐提升 20.9%、延迟降低 13.9%；二者协同（`base + kick + intr`）达到 26543.3 Mbps（+166.4%）与 62.8 µs（-44%）。
  - 发送端逐包延迟拆解（1 B UDP，表 2）：总开销 `Courier` 为 2732 ns，相比 `native`（1816 ns）与 `vIOMMU`（2248 ns）仅增加不足 1 µs，同时较 `virtio-net`（6988 ns）和 `vhost-net`（6613 ns）分别降低 **61%** 与 **58.7%**。
  - 24 小时内存弹性压测：持续运行 Netperf 并周期性在 4 GB 与 16 GB 间动态扩缩容，24 小时内 $L_1$ 与 $L_2$ 零故障。

## 隐含假设与批判性分析

- **硬件 PCI/ENI 接口配额限制**：直接设备访问意味着每个启用 Courier 的安全容器需占用宿主机暴露给 $L_1$ VM 的独立虚拟网络接口（如 ENI，§6）。当单台大规格云 VM 混部数百个低流量密集型安全容器时，PCI 设备数量将成为硬约束，因此实践中必须依赖“NIC 感知的混合放置”（仅网络密集型容器走 Courier，其余回退至 PV 网络），架构复杂度有所增加。
- **对 Virtio Split Virtqueue 与客体环境的耦合**：核心机制高度依赖 virtio 1.0 split virtqueue 的显式描述符链及三段连续内存假设（§2.3，§4.3），若面向 virtio 1.1 packed virtqueue 或非 virtio 硬件网卡（如直接透传的专有 RDMA/SR-IOV 网卡驱动）需要重新设计影子协议。同时方案仍需向 $L_2$ 内核合入轻量补丁（约 297 行，§5）并深度集成于 [[PVM]] 客体虚拟机监控器，无法对完全未改造的通用客户机镜像做到“零改动即插即用”。
- **软件 IOTLB 刷新下的内存回收惩罚**：当触发 `pvdma_unmap` 且发现设备队列尚存引用待回收页的在途描述符时，由于硬件缺乏对嵌套域的异步 IOTLB 失效能力，Courier 只能选择直接终止 $L_2$ 容器并冻结队列直到设备复位（§4.4）。在高频内存超售回收场景下，这种粗粒度的安全保底策略可能比硬件 IOMMU 更易引发业务容器被动重启。

## 关联脉络

- **Nested Virtualization 与客体虚拟机监控器基座**：Courier 直接建立在 [[PVM]]（SOSP 2023）的软件嵌套虚拟化与影子页表之上，解决了 PVM 仅解决 CPU/内存嵌套而遗留的网络 I/O 短板；与依赖 $L_0$ 改造的 [[vIOMMU-ATC11|vIOMMU]]、coIOMMU、DVH（ASPLOS 2020）以及 [[HyperTurtle-ATC25|HyperTurtle]] 形成鲜明对比，属于纯客体内（in-guest）演进路线。
- **安全容器 I/O 优化脉络**：承接了 [[RunD-ATC22|RunD]]、FastIOV（EuroSys 2025）与 SKernel（EuroSys 2026）对微虚机安全容器启动密度与 I/O 路径的探索（§2.1，§7），将裸金属上的设备直通性能引入了弹性云 VM 嵌套部署形态，并可自然延伸至 `virtio-blk` 与 `virtio-nvme` 存储直通（§6）。
- **核心概念与实体**：[[Nested-Virtualization]]、[[Shadow-IOMMU]]、[[Device-Passthrough]]、[[Virtio]]、[[Serverless-Isolation]]、[[Kata-Containers]]、[[PVM]]。
