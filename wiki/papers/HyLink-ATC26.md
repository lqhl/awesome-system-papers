---
type: paper
title: HyLink：协同利用 PCIe 与专用互联的高吞吐集合通信框架
full_title: "Towards High-Throughput Collective Communication via Harnessing PCIe and Dedicated Interconnects"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857136.pdf]]"
source_md: "[[3828523.3857136.md]]"
tags: [collective-communication, pcie, multipath, distributed-training, llm-infra]
updated: 2026-11-29
---

# HyLink：协同利用 PCIe 与专用互联的高吞吐集合通信框架

> **原题**：Towards High-Throughput Collective Communication via Harnessing PCIe and Dedicated Interconnects

## 核心问题与洞察

在分布式 LLM 训练与推理中，Tensor Parallelism（TP）与 Expert Parallelism（EP）在节点内高频触发 `AllReduce`、`AllGather`、`ReduceScatter` 与 `All-to-All` 等集合通信原语，直接位于计算关键路径上（§1，§2.1）。即便在配备 NVLink/NVSwitch 与 InfiniBand 的 DGX-H100 集群上，Megatron-LM 的通信耗时仍占端到端迭代时间的 22%–47%（§2.1）。然而，现有主流集合通信库（如 NCCL、RCCL、HCCL）与调度综合器（如 SCCL、MSCCL、TACCL、TCCL）主要围绕专用高带宽互联（NVLink、xGMI、HCCS）优化，严重低估并浪费了节点内普遍存在的 PCIe 带宽（表 1 显示，从 V100 到 H100/H800、MI300X 与 Ascend 910B，单卡 PCIe 双向带宽可达专用互联带宽的 10.7%–32.0%）。作者指出，现有 CCL 难以榨干 PCIe 带宽源于两大根本缺陷（§1，§2.3）：

1. **PCIe 拓扑抽象失配（Topology Mismatch）**：现有 CCL 将集合通信抽象为扁平的 GPU-to-GPU 通道。但多路服务器上的 PCIe 是以 CPU 为中心的层次化树形结构（含 PCIe switch、CPU Root Complex、跨 Socket 的 Intel UPI / AMD Infinity Fabric 以及半双工的 Host DRAM）。扁平的 GPU-to-GPU 调度（如 Ring）会将多个逻辑 GPU 间传输映射至同一共享 Root Complex 或跨 NUMA 链路，在 PCIe 与 UPI/Infinity Fabric 上产生大量冗余流量（图 2a）。
2. **混合互联聚合缺失与动态干扰（Aggregation Gap）**：在配备专用互联的高端节点上，Megatron-LM 节点内集合通信窗口期间，实测 PCIe 带宽利用率不足峰值的 1%（§2.3）。而少数尝试聚合多路径的先驱系统（如 Blink）通过关闭 GPU Peer Access 暴露 PCIe 路径，切换开销随 GPU 数量增长且仅采用静态切分比例，无法应对异步 Checkpoint、日志 I/O 或混部任务引起的突发 PCIe 流量干扰；FlexLink 的 PCIe 路径仍采用 GPU-to-GPU Ring 调度而受困于拓扑失配；MPCCS 依赖跨节点 NIC 带宽而非节点内 PCIe 树（§1，§2.3）。

**核心洞察**（§2.3，§3）：在层次化 PCIe 拓扑中，应**将 CPU 与 NUMA 本地主机内存（Host Memory）显式纳入集合通信数据面作为主动路由节点**，避免跨 NUMA 重复搬运并缓解半双工内存通道争用；同时采用 **GPU Copy Engine + CPU 线程** 驱动细粒度流水线传输，将计算 SM 资源完全解放给训练算子；在混合互联场景下，通过**事件驱动的 Fork-Join 协调与基于运行时反馈的比例控制**，在专用互联与 PCIe 之间动态切分并平衡单次集合通信负载。

## 核心设计

HyLink 采用双层协同架构（§3，图 3）：面向纯 PCIe 与底层传输的 **PCIe CCL**，以及面向混合互联动态调度的 **Multipath Orchestrator**。

### 1. PCIe CCL：拓扑感知 DSL 与 Copy-Engine 流水线运行时（§3.1）

- **以主机内存为路由一等公民的 DSL（表 2，图 4）**：PCIe CCL 提供人工参与的路由级 DSL（`Instr(rank, op, src, dst)`），显式建模 `GPU(rank, space, chunk)` 与 `Host(numa, chunk)` 两类位置，支持五类原语操作：`D2H`（上传至指定 NUMA 主机缓冲）、`H2D`（从指定 NUMA 缓冲下载至 GPU）、`H2H`（跨 NUMA 节点接力转发）、`D2DCopy`（本地或同 PCIe switch 下的直接 P2P 拷贝）以及 `D2DReduce`（GPU 本地归约）。例如在双 NUMA 四卡 AllGather 中（图 4），每张卡仅上传 1 份数据到本 NUMA 主机内存并经 `H2H` 转发至对端 NUMA，同 NUMA 内另一张卡直接从本地 Host DRAM 读取，消除重复 D2H 上传与跨 NUMA 传输。
- **自动 Subchunk 数据流流水线（图 4c）**：DSL 保持 Chunk 粒度以维持可读性与可维护性，运行时自动将每个逻辑 Chunk 切分为 Subchunk，并在共享内存中为每个缓冲槽位维护单调递增的进度计数器（Progress Counter）。上游 `D2H` 完成一个 Subchunk 即推进 `NUMA_0` 计数器，触发 `H2H` 线程接力并推进 `NUMA_1` 计数器，随即唤醒下游多卡的 `H2D` 下载，实现跨阶段重叠。
- **无 SM 占用的 Copy-Engine 传输层**：区别于传统 CCL 常驻 CUDA kernel 抢占 SM 资源的做法，PCIe CCL 在独立流上通过 `cudaMemcpyAsync` 提交 `D2H`/`H2D`/`D2DCopy` 并轮询 CUDA event 推进流水线，由 CPU 多线程向量化 `memcpy` 执行 `H2H` 转发。AllGather 等纯搬运原语实现零 SM 占用；ReduceScatter 与 AllReduce 仅在本地归约就绪时启动短生命周期 `D2DReduce` kernel。
- **用户流保序与防死锁机制（图 5）**：
  - **流保序**：利用主机映射变量上的 `cuStreamWriteValue64` 与 `cuStreamWaitValue64`，确保用户流先前计算完成后 CPU 线程才启动传输，且全部传输完成后才释放用户流后续算子。
  - **防死锁**：若框架在异步集合通信后立即调用同步阻塞型 CUDA API（如同步 D2H 拷贝或同步显存分配），该线程会持有 CUDA Driver 锁并等待集合通信完成，而 PCIe CCL CPU 线程提交剩余传输及发布完成信号同样需要该锁，从而形成环路死锁。PCIe CCL 在兼容层拦截此类同步阻塞 CUDA API，在进入 Driver 之前先通过 CPU 侧条件变量排空在途集合通信，在不改变语义与 GPU 执行序的前提下打破死锁。

### 2. Multipath Orchestrator：双域协同与反馈自适应切分（§3.2，算法 1）

- **透明字节区间切分与 Fork-Join 协调**：拦截集合通信调用后，基于共享参数表（按原语类型、消息大小分桶、数据类型、通信域大小索引）读取全局一致的切分比例 $\alpha \in [0, 1]$，将 $\alpha S$ 字节分配给 PCIe CCL，$(1 - \alpha) S$ 字节分配给专用互联上的原生厂商 CCL（如 HCCL/NCCL）。通过事件驱动的 Fork-Join 模型在独立流上并发执行两条路径并同步汇合。
- **带死区的比例反馈控制（算法 1）**：
  - **小消息回退**：当数据量 $S < S_{\min}$ 时受限于 PCIe 启动延迟，直接回退至纯专用互联路径。
  - **动态重平衡**：利用起止设备事件分别测量专用路径耗时 $t_d$ 与 PCIe 路径耗时 $t_p$，计算比值 $r = t_d / t_p$。若落入死区 $(1 - \gamma, 1 + \gamma)$ 则保持 $\alpha$ 不变；若 PCIe 成为瓶颈（$r \le 1 - \gamma$，如遭遇背景 I/O 干扰），则迅速减半 $\alpha \leftarrow \alpha / 2$；若专用路径成为瓶颈（$r \ge 1 + \gamma$），则按 $\alpha \leftarrow \alpha \cdot r \cdot \lambda$（阻尼系数 $\lambda \in (0, 1)$ 且满足 $\lambda(1+\gamma) > 1$）逐步提升 PCIe 负载占比。

## 关键证据

作者在三套不同拓扑的纯 PCIe 平台（平台 A：4× RTX 3090 单 NUMA 无 switch 无 P2P；平台 B：4× V100 PCIe 单 NUMA 成对 PCIe switch；平台 C：4× V100 PCIe 双 NUMA 无 switch）以及一套混合互联平台（平台 D：8× Ascend 910B，4× Kunpeng 920 NUMA，全互联 HCCS + PCIe Gen4 x16）上以 NCCL v2.30.3、MSCCL+SCCL、TCCL 与 CANN 9.0.0 HCCL 为基线开展评估（§4.1，表 3）：

- **纯 PCIe 集合通信微基准（§4.2，图 6）**：在平台 A–C 上测试 AllGather、ReduceScatter 与 AllReduce，对于 64 MB 及以上大消息，PCIe CCL 的平均总线带宽较 NCCL 提升 **26.2%**、较 TCCL 提升 **12.0%**；其中 AllGather 收益最为显著，平均超越 NCCL **44.2%**、超越 TCCL **24.4%**。
- **混合互联微基准（§4.2，图 7）**：在平台 D 的 8 颗 Ascend 910B NPU 上，Multipath Orchestrator 全尺寸平均带宽较原生 HCCL 提升 **6.2%**，在 128 MB 及以上大消息下平均提升 **10.4%**。
- **端到端 Megatron-LM 训练（§4.2，图 8）**：在平台 A–C 上训练 3.05B GPT 类模型（TP=4），PCIe CCL 将单步迭代时间较 NCCL 缩短 **6.1%–6.6%**；在平台 D 上训练 7.00B 模型（TP=2/PP=4 与 TP=4/PP=2），HyLink 较 HCCL 缩短迭代时间 **2.3%–4.6%**。
- **推理场景外延验证（§5）**：在平台 D 上使用 `vLLM Ascend` 部署 Qwen3-32B（TP=4/PP=2），HyLink 较 HCCL 降低端到端 Batch 延迟 **5.4%**。
- **机制拆解与干扰消融（§4.3，表 4，图 9–11）**：
  - **NUMA 感知路由收益**：在平台 C 上同一 PCIe CCL 运行时下对比 Ring 与 Host Staging 算法，后者将单卡 D2H 流量与总跨 NUMA 流量双双降低 **33.3%**（1 GB AllGather 时单卡 D2H 由 768 MB 降至 512 MB），AllGather 带宽平均提升 **9.8%**。
  - **Subchunk 流水线收益**：在平台 C 上开启运行时自动流水线较非流水线基线平均提升 AllGather 带宽 **11.4%**。
  - **计算干扰抑制**：在平台 C 上与 GEMM 并发执行时，GEMM 使 NCCL 带宽下降 **13.6%**，而 PCIe CCL 仅下降 **3.1%**；反向来看，NCCL 导致 GEMM 吞吐平均下降 **9.4%**，而 PCIe CCL 至多导致 **2.4%** 下降。
  - **运行时 PCIe 干扰自适应**：在平台 D 上使用 `aclrtMemcpyAsync` 注入周期性背景 PCIe 突发流量，Multipath Orchestrator 在 AllGather 上取得较无干扰最优固定切分比例基线（类 Blink 策略）高出 **30.9%** 的吞吐。

## 隐含假设与批判性分析

1. **手工编写拓扑路由 DSL 的扩展成本**：尽管 DSL 屏蔽了 Subchunk 流水线与同步细节，但面向不同 PCIe 拓扑（不同 NUMA 数量、PCIe switch 层级与 P2P 能力）的调度程序目前仍依赖人工设计调优（§4.2），尚未集成基于拓扑探测的自动路径综合器；在异构多代 GPU 混插或非对称 PCIe 拓扑集群中，手工维护路由表的工程成本较高。
2. **多节点扩展与 CPU Offloading 场景下的 PCIe 争用边界**：当通信跨越节点边界时，RDMA NIC 的 DMA 流量与 PCIe CCL 的主机内存路径共享同一根 PCIe 总线及 Root Complex，因此论文在多节点训练中仅建议将 HyLink 限缩至节点内 TP/EP 通信域（§5）。此外，§2.3 观测到的低于 1% 的 PCIe 空闲前提是不存在激活/优化器状态 CPU Offloading；若同时启用激进的 CPU Offloading（如 ZeRO-Offload），两条路径将在 PCIe 与 Host DRAM 带宽上直接竞争。
3. **Host-Side `H2H` 转发的内存带宽折衷与布局对齐开销**：三跳路由（`D2H` + `H2H` + `H2D`）虽减少了 1 次 PCIe 上传，但由于 DMA 绕过 CPU Cache，CPU 执行 `H2H` 需从半双工 Host DRAM 重新读取数据再写回，在内存通道受限的服务器上未必始终优于双跳多播上传（§5）。另一方面，在 Multipath Orchestrator 中，非逐元素原语（AllGather / ReduceScatter）若对接仅支持紧凑连续输出的厂商 CCL，仍需一次额外的设备内内存拷贝来合并离散偏移布局（§5）。
4. **实验平台覆盖范围与大消息尺度依赖**：混合互联的评估仅在华为 Ascend 910B（HCCS）单机平台上开展（表 3 平台 D），未能在 NVIDIA NVLink/NVSwitch（如 H100/H800）或 AMD xGMI 节点上实测 Multipath Orchestrator 与 NCCL/RCCL 的协同收益；同时，显着带宽增益集中在 64 MB–128 MB 以上的大张量消息，对于小 Batch 推理 Decode 阶段的小消息集合通信增益有限。

## 关联脉络

- **核心对比与前驱通信库**：[[NCCL]] / [[HCCL]]（厂商原生专用互联集合通信库基线）、[[TCCL]]（基于剖析的 PCIe 集群 Ring 路径发现）、[[MSCCLang]] / [[TACCL]]（Chunk 级集合通信 DSL 与草图式调度综合思想）、[[SCCL]]。
- **多路径与通信优化系统**：[[Blink]]（基于生成树打包的 NVLink+PCIe 静态多路径聚合）、[[FlexLink]]（NVLink+PCIe+RDMA 自适应聚合）、[[MPCCS]]（专用互联与 Scale-out NIC 聚合）、[[Centauri]] / [[Concerto]] / [[Chimera]]（计算通信重叠与算子融合）。
- **上层训练与推理框架**：[[Megatron-LM]]（端到端 TP/PP 训练验证基准）、[[vLLM]]（`vLLM Ascend` 推理延迟验证平台）。
