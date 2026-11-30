---
type: entity
title: Firecracker
kind: system
aliases: ["Firecracker"]
tags: [microvm, serverless, virtualization, snapshot-restore, ai-agent-systems]
updated: 2026-11-30
---

# Firecracker

**Firecracker** 是面向 Serverless 计算与多租户沙箱的开源轻量级微虚机（MicroVM）虚拟化监视器（VMM），基于 KVM 运行并用 Rust 实现。凭借极小的设备模型与基于快照恢复（Snapshot-Restore / SnapStart）的快速启动能力，Firecracker 在提供硬件级强隔离的同时兼顾低冷启动延迟。

在 **ATC 2026** 的系统研究中，Firecracker 既是 Serverless 基础设施扩展与冷启动优化的核心实验宿主（多基于 `v0.21` / `v0.21.0` 展开内核与 hypervisor 协同改造），也是新一代有状态 AI 智能体沙箱重新审视“整机快照粒度”时的重要参照基线。

---

## 一、ATC 2026 论文中的交互与演进全景

| 论文 | Firecracker 版本 / 形态 | 定位与扩展机制 | 关键量化结果或对比发现 |
|---|---|---|---|
| [[DeltaBox-ATC26]] | MicroVM 运行时底座与 `FC-Diff+dm` 对比基准（4 vCPU / 8 GB RAM） | 放弃每分支独立 VM 快照克隆；在**单个运行中 Firecracker microVM 内部**以进程（`DeltaCR`）与 `overlayfs`（`DeltaFS`）粒度隔离多条 AI 智能体分支 | `FC-Diff+dm` 检查点 647.9 ms、恢复 2568 ms；DeltaBox 检查点感知阻塞 0 ms、快路径恢复 **1.86 ms**（提速约 1400 倍） |
| [[PAVE-ATC26]] | L1 侧修改版 `Firecracker` v0.21 + `FaaSnap`，恢复 L2 MicroVM（1 vCPU / 1 GB） | 保持 L2 客户机内核完全无修改；L1 将工作集元数据流式导出至 L0 KVM，结合 DAX `virtiofs` 共享快照并预构建/共享 `EPT02` | 单 VM 恢复 P99 较 `FaaSnap-Nested` 加速 **3.30×**（距裸金属 `FaaSnap-BM` 仅差 **4%**）；64 并发加速 **7.11×** |
| [[Joseph-ATC26]] | `Firecracker` 0.21.0 + Linux 5.15 内核补丁（1 vCPU / 1 GB，约 2K Rust hypervisor 改动） | 在 VMM 中集成用户态 RDMA 数据面，以闭式地址映射、聚合 `RDMA_READ`、本地帧池直接 DMA 与 `UFFDIO_MAP` 零拷贝发布支持远程 SnapStart | 7 个 FunctionBench 负载较原生 Firecracker 降延迟 **57%–96%**（均值 **77%**）；64 并发 `chameleon` 消融降 **55%** |
| [[Mosaic-Serverless-ATC26]] | Node Manager 多租户隔离外壳 | 作为容器之外的强隔离运行时载体，承载按目标机器延迟绑定的 Wasm 用户代码与原生共享库 Tile | 解决单运行时内部原生库（host code）缺乏租户间强隔离的边界问题 |

---

## 二、三大技术方向下的深度剖析

### 1. 有状态 AI 智能体沙箱：从“整机 MicroVM 快照”下沉至“VM 内增量分支”（[[DeltaBox-ATC26]]）
在 MCTS 测试时搜索与树形强化学习（RL）Rollout 中，智能体需要高频对沙箱执行检查点保存与回滚。[[DeltaBox-ATC26]] 指出，直接沿用 Serverless 思路在 Firecracker 之上做整机或块设备级差异快照（`FC-Diff+dm`）及整机快照克隆（如 E2B、CubeSandbox），会在关键路径上暴露严重开销：
- **整机级 C/R 开销**：`FC-Diff+dm` 单次检查点需 647.9 ms、恢复高达 2568 ms；基于 VM 快照的 E2B 与 CubeSandbox 恢复也分别需要 424.7 ms 与 643.9 ms。
- **VM 内双层增量解耦**：DeltaBox 将 Firecracker 作为外层任务隔离容器，把同一任务的多个探索分支收拢至单台运行中 microVM 内部——文件系统侧通过内核态 `DeltaFS`（$O(1)$ 约 0.19 ms `hotswitch` 层切换 + XFS `reflink` 块级 CoW）隔离各分支 `overlay` 上层，进程侧通过 `DeltaCR` 在 LLM 推理延迟窗口内热 `fork` 冻结模板并异步执行 CRIU `soft-dirty` 增量转储。该设计在保持外层 VM 强隔离的同时，将 MCTS 轨迹的状态管理开销压低至 1%–2%（总耗时为纯基准的 1.01–1.02 倍），RL 扇出较 E2B/CubeSandbox 提速 10.4–24.7 倍；但同时也指出，同一任务内共享 guest 内核会使跨分支隔离强度弱于每分支独立 microVM。

### 2. 嵌套虚拟化云栈：解决“数据就绪但 `EPT02` 转换未就绪”（[[PAVE-ATC26]]）
当云厂商在 IaaS 虚拟机（L1）内部运行 Firecracker microVM（L2）以托管多租户 Serverless 函数时，L0 宿主机必须把 L1 的 `EPT12` 与自身的 `EPT01` 合成为最终 `EPT02`。[[PAVE-ATC26]] 基于 `Firecracker` v0.21 与 `FaaSnap` 诊断出传统嵌套 KVM 恢复的核心症结：
- **懒惰 `EPT02` 建表主导恢复延迟**：即便快照字节已完全预驻留内存（`Cache-Nested`），每次首次访存仍需走五步嵌套 vmexit 路径，EPT 处理耗时仍达 149 ms（占总恢复执行时间的约 40%）；在 64 并发突发下，`FaaSnap-Nested` 在 11 个负载几何均值上比裸金属 `FaaSnap-BM` 慢 14.66×。
- **L0/L1 协同预构建与跨 VM 只读共享**：PAVE 修改 L1 侧 Firecracker + `FaaSnap` 导出工作集元数据（不传递 HPA），由 L0 后台线程消费元数据提前合成**只追加、不可写**的共享 `EPT02` 层级树，并对各 L2 VM 的后续写入采用局部路径分叉的按 VM CoW 覆盖层（仅约 5.06% 的候选干净页会在运行时分叉）。在保持 L2 客户机完全无修改的前提下，PAVE 将 64 并发下的嵌套额外开销从 14.66× 收敛至 2.06×，且每快照共享 EPT 仅占均值 291 KB（每 VM 覆盖层均值 420 KB）。

### 3. 远端分离式内存 SnapStart：以 VMM 为锚点的内核旁路 RDMA 协同（[[Joseph-ATC26]]）
当快照存储于远端分离式内存池时，传统方案（包括原生 Firecracker 搭配网络文件系统或经由内核 swap 的 [[TrEnv]]）沿 `RNIC → 宿主机内核 → VMM → 客户机` 路径分页，受限于双拷贝、用户态–内核态切换与并发预取争用（单次远程缺页 15–24 µs，远高于约 3 µs 的硬件下限）。[[Joseph-ATC26]] 基于 Firecracker 0.21.0 与 Linux 5.15 内核补丁提出突破方案：
- **网络到客户机放置契约**：作者指出用户态 VMM 是恢复路径上唯一同时掌握 RDMA 元数据、客户机物理地址（GPA）与内存可见性的层级。Joseph 在 Firecracker VMM 内引入闭式地址映射 $\text{remote\_addr} = \text{remote\_snap\_base} + (\text{GPA}\ \&\ \text{0x3FFFFFFF})$（针对 1 GB 对齐快照）、按需扩展的 16 MB 每 VM 钉扎本地帧池以及跨 VM 复用的持久 RC QP 池。
- **RNIC 直接写入与零拷贝发布**：缺页时内核预分配池帧，VMM 直接发起带本地 `lkey`/IOVA 的聚合 `RDMA_READ` 将远端快照 DMA 写入该物理帧，并搭便车预读动态窗口 $[p, p+W)$；用户态 CQ 轮询确认完成后，再调用定制的 `UFFDIO_MAP` 无拷贝发布 EPT 映射。在保持未修改客户机 OS 的前提下，平均单次缺页降至 4.5 µs，47 GB 内存即可支撑 200 个并发实例，内存占用较 `FaaSnap` 与 `TrEnv` 分别平均节省 58.5% 与 34.6%。

---

## 三、跨论文暴露的共性约束与前沿演进

综合上述研究，当前基于 Firecracker `v0.21` 系列展开的系统优化普遍呈现三项共性约束：
1. **1 GB / 4 KB 规格假设与大内存扩展挑战**：[[PAVE-ATC26]] 与 [[Joseph-ATC26]] 的原型均围绕 1 vCPU / 1 GB DRAM、4 KB 页粒度的经典 Serverless MicroVM 展开评测（例如 Joseph 的位掩码映射与 PAVE 的 4 KB `EPT02` 共享路径）；面向更大内存的推理型或智能体 MicroVM 时，如何演进至分段地址索引与 2 MB 大页混合 CoW 仍是开放问题。
2. **数据面下沉与信任边界重划**：无论是 [[PAVE-ATC26]] 将 `EPT02` 构造权委托给 L0 并依赖同 L1 共置共享，还是 [[Joseph-ATC26]] 为复用持久 QP 池令同一恢复 VMM 下的多实例共享 host-wide PD（依赖 VMM 软件校验传输组归属而非硬件 PD 隔离），提升恢复性能均伴随对信任边界或调度的显式假设。
3. **沙箱粒度的双向分化**：在通用 Serverless 函数隔离中，Firecracker 仍作为每函数/每租户的强隔离边界持续深化底层虚拟化与网络协同（[[PAVE-ATC26]]、[[Joseph-ATC26]]、[[Mosaic-Serverless-ATC26]]）；而在高频率分支探索的 AI 智能体场景中，[[DeltaBox-ATC26]] 则将其定位为外层任务容器，把高频分支回滚收敛至 VM 内部。

---

## 四、关联概念与脉络

- **核心技术领域**：[[Serverless-Computing]]、[[Snapshot-Restore]]、[[Disaggregated-Memory]]、[[RDMA]]、[[AI-Agent-Systems]]、[[LLM-RL-Training]]
- **ATC 2026 相关论文**：[[DeltaBox-ATC26]]、[[PAVE-ATC26]]、[[Joseph-ATC26]]、[[Mosaic-Serverless-ATC26]]
