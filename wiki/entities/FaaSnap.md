---
type: entity
title: FaaSnap
kind: system
aliases: ["FaaSnap"]
tags: [microvm, serverless, snapshot-restore, prefetching]
updated: 2026-11-30
---

# FaaSnap

**FaaSnap** 是面向 Serverless MicroVM（基于 [[Firecracker]]）的经典快照恢复（[[Snapshot-Restore]]）优化系统，代表了继 [[REAP]]、[[Catalyzer]] 之后的快照工作集预取技术路线。其核心机制是通过采集快照恢复阶段的工作集元数据（记录早期大概率访问的客户机物理页、首次访问顺序、快照偏移、权限及写脏情况），在恢复启动时于宿主机侧提前读取并反序列化快照、填充 OS 页缓存，从而将按需磁盘/网络缺页等待移出关键路径。

在 **ATC 2026** 的 MicroVM 快照恢复研究中，FaaSnap 既被用作驱动 L0 地址转换预构建的工作集元数据来源，也被作为嵌套虚拟化与远程分离式内存（[[Disaggregated-Memory]]）场景下的关键对比基线。

---

## ATC 2026 论文中的定位、扩展与对比

| ATC 2026 论文 | 与 FaaSnap 的关系 | 扩展机制或核心批判 | 关键量化对比数据 |
|---|---|---|---|
| [[PAVE-ATC26]] | 工作集元数据来源与嵌套基线（`FaaSnap-Nested` / `FaaSnap-BM` / `FaaSnap+HT`） | 消费 FaaSnap 导出的首次访问序列与脏页追踪在 L0 预构建并共享 `EPT02`；批判 FaaSnap 仅解决**数据就绪**而保留同步 `EPT02` 缺页瓶颈 | 单 VM 恢复 P99 较 `FaaSnap-Nested` 加速 **3.30×**（距 `FaaSnap-BM` 仅差 **4%**）；64 并发加速 **7.11×**（较 `FaaSnap+HT` 加速 **3.23×**） |
| [[Joseph-ATC26]] | 适配至 200G [[RDMA]] 后端的远程快照预取基线 | 批判其主机侧快照反序列化、页缓存填充与独立预取流在高并发下造成 CPU/I/O 争用及内存线性膨胀，改以 VMM 锚定的内核旁路 `RDMA_READ` 与本地帧池替代 | 7 个负载端到端延迟较 FaaSnap 降 **22%–77%**（均值 **39%**）；64 并发最高提速 **78%**（均值 **72%**）；平均省内存 **58.5%**（最高 **81.1%**） |

---

## 核心技术交互与局限分析

### 1. 嵌套虚拟化：数据就绪不等价于转换就绪（[[PAVE-ATC26]]）
当运行在 L1 客户机 hypervisor 中的 L2 [[Firecracker]] MicroVM 部署于 L0 宿主机之上时，[[PAVE-ATC26]] 基于 `Firecracker` v0.21 与 FaaSnap 揭示了纯数据预取在三层嵌套栈下的结构性盲区：
- **元数据复用与扩展**：PAVE 在 L1 侧修改 `Firecracker` 与 FaaSnap，将工作集描述符（L2 GFN 范围、快照字节偏移、权限、可共享标记及首次访问顺序）经 hypercall 与共享内存环流式导出至 L0 KVM（绝不传递 HPA），使 L0 后台线程得以在不等待建表完成的情况下预先构造只追加、非可写的共享 `EPT02` 层级树。若上层 VMM 未收集 FaaSnap 式工作集记录，PAVE 仍可通过 L0 本地缺页兜底保证正确性，但会退化为反应式路径而失去延迟隐藏优势。
- **同步 `EPT02` 缺页瓶颈**：对比 L1 预取（`FaaSnap-Nested`）与全快照预驻留内存（`Cache-Nested`）发现，即使快照数据已提前就绪，EPT 处理耗时仍几乎不变（150 ms vs. 149 ms），占 `Cache-Nested` 恢复时间的约 40%。在 64 并发同快照恢复突发下，`json` 负载在 `FaaSnap-Nested` 上的尾延迟暴涨 **36×**，11 个负载的几何均值比裸金属 `FaaSnap-BM` 慢 **14.66×**。
- **对比收益**：通过预构建与跨 VM 共享 `EPT02`，PAVE 将单 VM 恢复软件可见 EPT 缺页总数从 `FaaSnap-Nested` 的 665.9K 降至 **309.4K**（**2.15×**，对比 `FaaSnap+HT` 为 525.9K），几何平均单次缺页耗时从 8.47 µs 降至 **2.42 µs**（**3.50×**）；64 并发下将嵌套额外开销从 14.66× 收敛至 **2.06×**（`hello`、`compression`、`chameleon`、`image`、`json` 提速 **10.35×–27.99×**）。

### 2. 远程分离式内存：主机侧预取争用与页缓存膨胀（[[Joseph-ATC26]]）
在基于 200 Gbps ConnectX-6 [[RDMA]] 的远程 MicroVM SnapStart 场景中，[[Joseph-ATC26]] 将 FaaSnap 适配至 RDMA 存储后端进行评测，指出其主机侧预取架构的三方面局限：
- **高并发下的 CPU 与网络争用**：在 64 并发恢复下，FaaSnap 在 `pagerank` 与 `ffmpeg` 上的执行时间分别膨胀 **4.88×**（文中并发曲线亦作 4.8×）与 **4.36×**，源于主机侧快照反序列化、OS 页缓存填充及多实例并发预取流对 CPU 与共享网络带宽的激烈争抢。
- **独立预取流与高单次缺页延迟**：FaaSnap 独立发起的预取流易受工作集预测误差影响；在 `chameleon` 微观缺页拆解中，FaaSnap 产生 6,290 次缺页，平均单次缺页耗时达 **24.8 µs**，总时间 **251 ms**。Joseph 改以围绕当前缺页地址的向前局部性窗口 $[p, p+W)$ 搭便车预读（结合 SGE/链式 `RDMA_READ` 与 `UFFDIO_MAP` 零拷贝发布），将平均单次缺页压至 **4.5 µs**，总时间降至 **127 ms**（快 **2×**）。
- **每 VM 页缓存线性膨胀挤压并发密度**：FaaSnap 依赖主机页缓存预取导致内存随并发度急剧增长（64 并发相对单并发增长超 **63×**），在 `chameleon` 上 96 GB 内存仅支撑 **96 个**活跃实例；Joseph 通过按需扩展的 16 MB 本地钉扎帧池与 RNIC 直接 DMA，仅用 47 GB 内存即支撑 **200 个**实例（并发密度为 FaaSnap 的 **2.1×**），内存占用平均节省 **58.5%**（最高 **81.1%**），且在 Azure / Huawei 生产工作负载轨迹下将 P99 尾延迟分别压低 **1.72×** 与 **1.71×**。

---

## 关联概念与系统

- **核心技术概念**：[[Snapshot-Restore]]、[[Nested-Virtualization]]、[[EPT]]、[[RDMA]]、[[Disaggregated-Memory]]、[[Kernel-Bypass]]
- **底层平台与同类基线**：[[Firecracker]]、[[TrEnv]]、[[HyperTurtle]]、[[REAP]]、[[Catalyzer]]
- **ATC 2026 相关论文**：[[PAVE-ATC26]]、[[Joseph-ATC26]]
