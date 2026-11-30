---
type: paper
title: "GPU 改变了一切：大规模并发下 GPU I/O 栈的重构"
full_title: "The GPU Changes Everything: Rethinking GPU I/O Stack at Massive Scale"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857013.pdf]]"
source_md: "[[3828523.3857013.md]]"
tags: [gpu-io, nvme, io-scheduling, page-cache, admission-control, storage]
updated: 2026-11-29
---

# GPU 改变了一切：大规模并发下 GPU I/O 栈的重构

> **原题**：The GPU Changes Everything: Rethinking GPU I/O Stack at Massive Scale

## 核心问题与洞察

随着图分析、大规模 GNN 训练与带 KV-Cache Offloading 的 LLM 推理等数据密集型负载兴起，GPU 需要直接按需访问 NVMe SSD 上的海量数据。以 GPUDirect Storage (GDS) 为代表的 CPU-initiated I/O 仍需由 CPU 线程经由 OS 内核栈生成并调度请求，控制面开销大且并发受限于 CPU 核数；而以 [[BaM]]、[[AGILE]] 及在其之上构建的 GPU 文件系统（如 GeminiFS、GoFS）为代表的 GPU-initiated I/O，虽然允许 GPU 线程直接通过内存映射队列向 NVMe SSD 提交命令，却只提供了一个极薄的直通 I/O 栈，普遍缺失 **I/O 调度、缓存驱逐管理与准入控制** 三大存储栈核心能力。

作者指出，CPU 存储栈的经典机制无法直接照搬到 GPU 上，根本原因在于两项硬件架构差异（§2.2）：
1. **海量并发鸿沟**：服务器 CPU 通常只有数十至约 100 个硬件线程（例如双路 32 核支持 128 线程），而 NVIDIA A100 GPU 拥有 108 个 SM，每 SM 可驻留高达 2,048 个活跃线程，整卡并发线程可达 221,184 个。
2. **受限且静态的 GPU 显存**：HBM 容量通常仅数十 GB 且需与模型参数、激活值共享，GPU 端 Page Cache 往往在 Kernel 启动前静态预分配、无法像主机 DRAM 那样动态扩展。

这种硬件差异在 GPU-initiated I/O 中引发了三种典型病理（图 1）：
- **存储碎片化（Storage Fragmentation）**：即使每个 GPU 线程各自顺序写入连续区间（如 64 KB），数万个并发线程独立发起写入仍会在 SSD 接口处交织成高度乱序的写入流。实验表明超过 512 个并发写线程后，逻辑连续页在 SSD 内部被映射到同一 Flash Die，导致后续读带宽骤降高达 82%（图 1a–b）。而传统 CPU 调度器（如基于红黑树串行插入和短 FIFO 期限的 `mq-deadline`）既无法在 GPU 并发下扩展，观测窗口也只有数十个请求，无法恢复顺序性。
- **存储设备过载（Storage Device Overload）**：GPU Kernel 瞬时突发大量 I/O 请求，极易超过 SSD 服务能力并塞满软硬件队列，吞吐不再提升而 P50/P99 尾延迟分别飙升至 74.8 ms 与 79.3 ms（图 1c）。
- **驱逐风暴（Eviction Storm）**：小容量固定 Page Cache 在高并发读写下迅速填满，读缺失与新写入同时触发同步脏页写回，引发写回流量尖峰与严重停顿；在 40 GB 工作集测试中，缓存缩减最高导致 66% 的带宽下降（图 1d）。

**核心洞察**：GPU-initiated I/O 不能只追求“绕过 CPU”，必须在 GPU 端从头重构与海量并发及受限 HBM 相匹配的 I/O 调度、缓存与准入控制三层栈——通过异步收集、并行排序与合并恢复 SSD 友好的写入顺序，利用零拷贝 Victim Buffer 将脏页驱逐移出关键路径，并通过在线探测带宽饱和点来动态节流写并发。

---

## 核心设计

**ShaperIO**（约 3K 行代码）沿用与 [[BaM]] 兼容的编程接口（同步 `read`/`write`、异步 `asyncRead`/`asyncWrite` + `wait()` 以及透明缓存抽象 `array<T>`），可在极少改动下替换底层 I/O 栈（§3.1，图 2）。系统由三个核心层次构成：

### 1. ShaperIO-scheduler：读写解耦的 GPU 端并行 I/O 调度器（§3.2）

- **专用 SM 与无锁环形队列**：为读路径与写路径各分配一个专用 SM 运行常驻调度 Kernel，避免与应用线程块争夺计算资源，并允许读写采用截然不同的策略。应用线程通过无锁 Ring Buffer（每条目 64 字节，即使为 221K 个硬件线程各配 1 个槽位也仅占约 14 MB）与调度器通信。
- **自适应 I/O 累积与并行基数排序（写路径，§3.2.1，算法 1）**：
  - 写调度器采用**自适应 I/O 累积**策略，在排空一轮请求后主动探测等待窗口 $w \in [W_{\min}, W_{\max}]$（默认 $W_{\min} = 64\text{ ns}, W_{\max} = 512\text{ ns}$）。若下一次排空捕获的新增请求数 $n' \ge \alpha \cdot n$（$\alpha = 0.1$），说明突发流仍在持续，窗口倍增 $w \gets \min(2w, W_{\max})$ 以扩大排序视野；否则减半 $w$ 并立即进入排序阶段（或在累积量达到 $B_{\max}$ 时截断）。
  - 累积后的批量请求直接原地执行 **128 线程协作并行基数排序（Radix Sort）**（按 48-bit LBA 每次处理 8-bit、共 6 趟），以 $O(n)$ 复杂度恢复 LBA 顺序，避免串口比较排序瓶颈。
- **跨线程合并与批量提交（§3.2.2）**：
  - 排序后将 LBA 连续的请求（即便来自不同 GPU 线程）合并为单个大 NVMe 命令（Merge Group，上限为设备 MDTS 2 MB），并利用 NVMe PRP（Physical Region Page）Scatter-Gather 列表聚合非连续的 GPU 物理页。
  - 多个 Merge Group 写入 Submission Queue 后仅**敲响一次 NVMe Doorbell**；写路径采用单提交线程以严格维持排序后的 LBA 顺序到达 SSD。
- **低延迟读路径**：由于读操作不改变 SSD 物理布局，读调度器跳过自适应等待，仅对当前已排空请求做轻量批内排序与机会性合并，并通过并行多队列立即提交以压低读延迟。

### 2. ShaperIO-cache：基于 Victim Buffer 的驱逐解耦缓存（§3.3）

- **两级分区与零拷贝驱逐**：将固定大小的 GPU Page Cache 划分为 **RWCache**（常规缓存与热点命中）和 **Victim Buffer**（暂存最近被驱逐的脏页，不直接从 SSD 加载新数据），默认按 1:1 划分容量。当发生脏页驱逐时，不复制页面数据，而是直接**交换 RWCache 槽位与 Victim Buffer 空闲槽位的内存地址指针**，并将异步写回请求推入 `ShaperIO-scheduler` 的 Ring Buffer 立即返回，使关键路径上的驱逐开销降为一次指针交换加轻量入队。
- **一致性与生命周期管理**：SSD 读缺失前会先查询 Victim Buffer，命中则直接提供最新数据；每个条目维护引用计数，直到后台写回完成且所有并发读者退出后才释放；若同一页面在旧写回完成前再次被驱逐，系统通过 LBA 标签检测重复并作废旧条目，确保只有最新版本落盘。索引沿用原子 Ticket 轮转分配与 LBA 标签 $O(1)$ 查找，并在 Page ID 中嵌入 1-bit 标志位区分所属区域。

### 3. ShaperIO-control：带宽感知的写准入控制（§3.4）

- **动态饱和点探测**：将刚好打满 SSD 峰值带宽的并发请求数定义为带宽饱和点 $K$。由于合并后平均 I/O 大小会随负载阶段变化，$K$ 并非固定常数。`ShaperIO-control` 每 100 ms 监测一次写吞吐与完成延迟：当增加在途写请求不再提升吞吐而仅推高延迟时，将当前并发度锁定为 $K$ 并对写提交进行节流。
- **解耦节流与后台预处理**：写提交被暂时限流期间，`ShaperIO-scheduler` 仍继续从 Ring Buffer 排空请求、排序与合并，确保限流放宽时已就绪的有序批次可立即下发。

---

## 关键证据

作者在 AMD EPYC 7702（64 核）、512 GB DRAM、NVIDIA A100-40GB PCIe GPU 与三款 PCIe 4.0 企业级 NVMe SSD（Samsung PM9A3、Intel D5-P5530、KIOXIA CD6-R）上对比了 GDS、[[BaM]] 与 [[AGILE]]，所有系统默认配置 4 GB GPU 缓存（ShaperIO 为 2 GB RWCache + 2 GB Victim Buffer）（§4.1）：

| 评估维度 | 核心设置 | 关键结果 | 来源 |
|---|---|---|---|
| **防写入碎片化（微基准）** | 1–4,096 个写线程各写 4 KiB 连续区，随后 32 读线程测 64 KiB 读带宽 | 在三款 SSD 上均维持峰值读带宽；4K 写线程下 PM9A3 写后读带宽最高达 AGILE 的 **7.51×** | §4.2, 图 3 |
| **常规读写吞吐（微基准）** | 64 KB 顺序/随机读写，变化并发线程数 | 低并发顺序读写最高提升 **2.3×**；高并发打满 SSD 带宽；随机负载与基线持平 | §4.2, 图 4 |
| **尾延迟抑制（微基准）** | 512 并发线程发起 64 KB 读写 | 均值延迟相当下，P99.9 写延迟较基线降低最高 **1.5×**，P99.9 读延迟较 BaM 降低最高 **1.6×** | §4.2, 图 5 |
| **调度器消融实验** | PM9A3，4,096 写线程，64 KB I/O 测写后读带宽 | BaM 仅 0.75 GiB/s；仅加 Accum 微降；+Sort 跃升至 5.18 GiB/s；+Merge 5.35 GiB/s；全栈达 **5.41 GiB/s** | §4.3, 图 6a |
| **自适应累积 vs 固定窗口** | 4,096 写线程对比固定 64 ns 窗口与自适应窗口 | 固定窗口仅收集 46 请求（合并率 1.8，写后读跌至 1.32 GiB/s）；自适应捕获 3,872 请求（合并率 **20.2**，提升 11×，写后读稳定在 **>5.4 GiB/s**） | §4.3, 图 6b |
| **缓存容量与配比敏感性** | 40 GB 工作集，4,096 线程突发随机 64 KB 读 | 缓存缩至 1 GB 时仍保持 **3.62 GiB/s**（BaM 的 **2.55×**）；Victim Buffer 占比从 0% 增至 50% 使读带宽从 2.58 升至 **4.35 GiB/s** | §4.4, 图 7b–c |
| **BFS 图遍历（端到端）** | GAP 基准集（road 920 MB、web 15 GB、kron 32 GB） | 分别取得 **1.2×**、**1.4×**、**1.5×** 加速；超缓存工作集（kron）收益最大 | §4.5, 图 8a |
| **GNN 训练（端到端）** | 2 层 GraphSAGE 训练 3.2 TB WebGraph（约 3 亿点、27 亿边） | Batch Size 1,000 与 6,000 下训练吞吐分别提升 **1.35×** 与 **1.45×** | §4.5, 图 8b |
| **LLM 推理 KV-Cache Offload** | [[vLLM]] + ShareGPT 长上下文（4096 输入 + 512 输出），泊松到达 | 相对 BaM，Llama-3.1-8B 加速 **1.58×**，显存更紧张的 Qwen3-14B 加速 **2.54×** | §4.5, 图 8c |

---

## 隐含假设与批判性分析

1. **多 GPU 共享单盘的协调假设（§5）**：当前设计在单 GPU 独享 SSD 时无需跨卡协调；若多 GPU 共享同一块 NVMe SSD，论文提出将其请求转发至设备所属 GPU 的 ShaperIO 实例集中调度，但未实现跨卡转发开销与一致性评估，大规模多卡同盘场景的扩展性仍有待验证。
2. **静态资源预留的代价（§3.1, §3.3, §5）**：系统常驻占用 2 个 SM 分别运行读写调度器，在 A100（108 SM）上占比不足 2%，但在 SM 数量较少的 GPU 或全卡算力饱和的密集计算 Kernel 中可能带来不可忽视的算力挤占；同时 `RWCache` 与 `Victim Buffer` 采用静态 1:1 切分，对纯读只读或极端写密集负载无法动态让渡容量（例如纯读场景下 50% 缓存闲置为 Victim Buffer）。
3. **单线程提交与 PCIe 5.0/多盘瓶颈（§3.2.2）**：写路径依赖单一提交线程向 NVMe SQ 提交命令以维持 LBA 顺序。在单块 PCIe 4.0 SSD 上配合 2 MB 合并与 Doorbell 批处理可以打满带宽，但面对未来高 IOPS 的 PCIe 5.0/6.0 SSD 或多盘条带化阵列时，单提交线程可能成为新的控制面瓶颈。
4. **准入控制偏向写节流（§3.4）**：`ShaperIO-control` 主要通过检测写吞吐饱和点来限制在途写数量；当大量并发读与写交织、或纯粹海量细粒度随机读导致队列拥塞时，缺乏面向读路径或读写混合 QoS 的显式准入调控。
5. **一致性与崩溃语义继承简化模型（§3.1）**：ShaperIO 沿用了 BaM 的弱一致性模型（不同线程并发 I/O 无顺序保证，需显式 `wait()` 或全局 Barrier），并且因 Victim Buffer 异步延迟写回，系统断电或 Kernel 异常退出时已“逻辑完成”但尚在 Victim Buffer 中的脏页缺乏持久化/崩溃恢复语义。

---

## 关联脉络

- **直接前序工作**：[[BaM]] 率先提出 GPU-initiated NVMe 直通栈与 `array<T>` 缓存抽象；[[AGILE]] 在其上扩展了计算-I/O 异步重叠原语；GeminiFS 与 GoFS 则在 BaM 之上构建 GPU 文件系统。ShaperIO 保持了与 BaM 完全兼容的接口，直接补齐了该技术路线长期缺失的中间 I/O 栈层。
- **存储底层原理呼应**：本文对并发交织写导致 SSD 内部 Page-to-Die 碰撞与后续读退化的根因定位，直接延续并放大了传统闪存研究中对文件碎片化影响的认识（如 Jun et al., FAST '24）。
- **上层 AI 基础设施联动**：在 [[vLLM]] 的 [[KV-Cache]] SSD Offloading 场景中，ShaperIO 通过消除并发换出（Swap-out）引发的 SSD FTL 碎片，显著加速了后续换入（Swap-in）阶段；在超大规模 [[GNN]] 训练与图计算中，也与 [[GPUDirect-Storage]] 等 CPU-initiated 方案形成鲜明对比。
