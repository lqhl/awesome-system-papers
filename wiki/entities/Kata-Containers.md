---
type: entity
title: Kata-Containers
kind: system
aliases: ["Kata Containers"]
tags: [secure-containers, microvm, serverless-computing, kubernetes, nested-virtualization, resource-management, network-io]
updated: 2026-11-30
---

# Kata-Containers

**Kata-Containers**（Kata Containers）是开源的轻量级虚拟化**安全容器（Secure Container）**运行时，通过将容器工作负载封装在独立的轻量级虚拟机（microVM，如基于 Cloud Hypervisor 或 QEMU）中，为多租户场景（如 Serverless 函数、不可信用户自定义函数与容器云平台）提供硬件或内核边界级的强隔离，同时无缝对接 `containerd` 与 `Kubernetes` 等云原生编排生态。

在 **ATC 2026** 收录的系统论文中，Kata-Containers 既是支撑跨层预置资源调度与配额动态调控的**生产级安全容器原型底座**（[[Unipool-ATC26]]），也是揭示弹性云虚拟机内嵌套安全容器网络性能悬崖的**核心评测载体**（[[Courier-ATC26]]）。此外，在智能体沙箱状态管理研究中亦被视为可迁移的目标微虚机环境（[[DeltaBox-ATC26]]）。

---

## 一、ATC 2026 论文中的使用、扩展与评测总览

| ATC 2026 论文 | Kata 版本与部署形态 | 交互与扩展方式 | 关键发现或量化结果 |
|---|---|---|---|
| **[[Unipool-ATC26]]** | Kata `3.19.1` over Cloud Hypervisor（`containerd 2.1.6`、`Linux 6.6.138`、`Cilium 1.16.5`） | 作为安全容器运行时底座，通过 Kubelet 补丁在启动、空闲预置与激活三态间动态调整其 `cgroup` v2 CPU/内存配额 | 25-VM 真实集群削减 **82.0%** 预置 PPR CPU 核时与 **75.2%** 成本（100% PPR 命中率）；激活 P50/P99 延迟为 **91 ms / 461 ms**（较镜像冷启动提速 **49× / 16×**） |
| **[[Courier-ATC26]]** | Kata Containers `3.0`（8 vCPU / 16 GB，嵌套运行于 32 vCPU / 128 GB 的 $L_1$ [[PVM]] 云 VM 内） | 作为 $L_2$ 嵌套安全容器主要评测载体，以 $L_1$ 影子 IOMMU 与影子 virtqueue（叠加内核补丁）替代传统半虚拟化网络，对比 `virtio-net`、`vhost-net`、`vIOMMU` 与 `RunC` | 揭示嵌套下 `virtio-net` / `vhost-net` 吞吐较原生 `RunC` 暴跌 **91.7% / 61.4%**；Courier 使 TCP 吞吐较 `virtio-net` 提升 **9.36×**、4 实例混部满足 **1 ms** SLO 且比 `RunC` 优 **31.7%** |
| **[[DeltaBox-ATC26]]** | 可迁移微虚机沙箱目标环境（原型基于 Firecracker） | 提出 `DeltaFS` + `DeltaCR` 毫秒级增量检查点与回滚架构，并指出可直接迁移适配 Kata Containers 等安全容器环境 | 将智能体高频状态探索的分支恢复延迟压低至毫秒级（模板路径均值 **1.86 ms**） |

---

## 二、核心议题与系统行为剖析

### 1. 预置容器资源超卖与动态 cgroup 调控（[[Unipool-ATC26]]）

在 FaaS → CaaS → IaaS 三层堆叠云平台中，由于下层无法区分“正在处理请求的活跃容器”与“空闲等待激活的预置暖容器（PPR）”，平台被迫为空闲容器保留 100% 请求配额，导致成本膨胀 **2.6×–4.6×**（[[Unipool-ATC26]] §1–§2）。

[[Unipool-ATC26]] 选择基于 **Cloud Hypervisor 的 Kata-Containers（`3.19.1`）** 构建跨层统一预置池原型，利用其标准化的 Linux `cgroup` v2 边界在不改动容器运行时内核、镜像格式或 CNI（Cilium）的前提下实现精细化三态配额管理（§4–§5）：
- **三态配额包络切换**：通过自定义 `PreProvisionPool` CRD 与 Kubelet 补丁，使 Kata Containers 实例在状态流转时动态调整宿主机侧 `cgroup` v2 限制：`booting` 启动阶段分配 **250 millicores、256 MiB** 启动包络以保障快速拉起；进入 `idle` 预置阶段后立即收紧至 **100 millicores、64 MiB** 空闲包络（满足最小资源预留 `MRR` 下界并释放冗余容量供超卖）；请求到达进入 `active` 激活态时再瞬时恢复用户请求的全额物理配额。
- **超卖收益与尾延迟边界**：在 25 台 Azure D16s\_v3 VM（23 个工作节点共 368 核）真实集群回放中，该方案将空闲 PPR 占用从约 224 核压缩至约 40 核，3 小时集群成本从 \$49.50 降至 \$12.29（**-75.2%**），激活命中率保持 **100%**；但由于低到达压力（AP）池承受更高超卖倍率且优先成为腾挪驱逐对象，突发并发下的 cgroup 配额恢复与轻量驱逐使 P99 激活延迟由无超卖基线的 249 ms 升至 **461 ms**（差值在 212 ms 以内，§5.2）。

### 2. 云虚拟机嵌套部署下的网络 I/O 悬崖与直通方案（[[Courier-ATC26]]）

由于公有云大规格裸金属实例交付慢（阿里云实测 192 vCPU 实例启动需 **232.4 s**，同规格云 VM 仅需 **22.4 s**，快 10.4 倍以上）且部分地域库存受限，云厂商广泛将 Kata Containers 部署于弹性云 VM（$L_1$）内部，形成“宿主机 $L_0$ — 云 VM $L_1$ — 嵌套 microVM $L_2$”的三层虚拟化栈（[[Courier-ATC26]] §1–§2.2）。

[[Courier-ATC26]] 以 **Kata Containers 3.0** 作为核心基准，量化暴露并解决了嵌套架构下的网络瓶颈（§3–§5）：
- **半虚拟化网络（PV）性能退化**：即使通过 [[PVM]] 绕过了 $L_0$ 对嵌套 CPU/内存硬件虚拟化支持的缺失，`virtio-net` 与 `vhost-net` 仍需跨越 $L_2$ 与 $L_1$ 前后端产生高频 VM exit 与多次内存拷贝。在 PVM 上运行 Kata Containers 3.0 时，相比直接在 $L_1$ 运行的 `RunC`，`virtio-net` 与 `vhost-net` 的网络吞吐分别最高下降 **91.7%** 和 **61.4%**；在 1 ms QoS SLO 的 CloudSuite Data Caching 4 实例混部场景下，`virtio-net` 的 P99 延迟从 10.08 ms 恶化至 **115.3 ms**，`vhost-net` P99 同样违约（§3，§5.3）。
- **客体内影子 IOMMU 透明直通**：由于主流 x86 公有云缺少两阶段硬件 IOMMU，$L_0$ 无法识别 $L_2$ 的嵌套物理地址 $GPA_{L_2}$。Courier 在 $L_1$ 引入结合 VFIO 的**影子 IOMMU** 与**影子 virtqueue**，在不修改 $L_0$ 宿主机代码的情况下校验并重写描述符地址（配合约 297 行 $L_2$ 内核补丁、Direct Kick、Used-Ring Passthrough 与 Shadow Flags Passthrough），使直通至 $L_1$ 的网卡直接对 Kata Containers 的 $L_2$ 内存执行零拷贝 DMA。
- **实测效果与硬件配额权衡**：在双路 Intel Xeon Platinum 8369B 平台（$L_1$ 挂载 4 个 VFIO 直通 `virtio-net` 设备）上，Kata Containers 3.0 启用 Courier 后 Netperf TCP 吞吐较 `virtio-net` 提升最高 **9.36×**、较 `vhost-net` 提升 **96.7%**（与 $L_0$ 辅助的 `vIOMMU` 差距在 **3%** 内）；Redis（16 客户端）与 Memcached（64 客户端）吞吐较 `virtio-net` 分别提升 **95.93%** 与 **3.76×**；CloudSuite 4 实例混部在强隔离下比 `native` `RunC` 表现高出最高 **31.7%**。但其代价在于每个直通安全容器需占用宿主机暴露给 $L_1$ 的独立 ENI/PCI 接口，单 VM 高密度混部数百个低流量 Kata 实例时需采用“NIC 感知的混合放置”（仅网络密集型容器启用 Courier，其余回退 PV 网络），且内存回收遇在途 DMA 描述符时需直接终止 $L_2$ 容器以保障安全（§4.4、§6）。

---

## 三、关联概念与系统脉络

- **核心概念**：[[Serverless-Computing]]、[[Nested-Virtualization]]、[[Snapshot-Restore]]、[[AI-Agent-Systems]]
- **底层协同组件**：[[PVM]]（为嵌套场景中的 Kata-Containers 提供 $L_1$ 软件 CPU/内存嵌套虚拟化底座）
- **ATC 2026 相关论文**：[[Unipool-ATC26]]、[[Courier-ATC26]]、[[DeltaBox-ATC26]]
