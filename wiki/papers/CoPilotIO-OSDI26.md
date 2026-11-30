---
type: paper
title: CoPilotIO：把 CPU 当作 GPU I/O 的副驾驶以释放 GPU 算力
full_title: "CoPilotIO: CPU as a Co-pilot for GPU I/O to Free GPU Compute"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-chen-guanyi.pdf]]"
source_md: "[[osdi26-chen-guanyi.md]]"
tags: [gpu-io, nvme, polling, asynchronous-io, cuda-barrier, storage-offloading]
updated: 2026-11-30
---

# CoPilotIO：把 CPU 当作 GPU I/O 的副驾驶以释放 GPU 算力

> **原题**：CoPilotIO: CPU as a Co-pilot for GPU I/O to Free GPU Compute

## 核心问题与洞察

HBM 容量长期停留在 40–192 GB（§1），而多 TB 数据集、万亿 token 语料与上百 GB 的 checkpoint 已成常态，GPU 必须持续从存储拉数据。已有的 GPU I/O 引擎被作者归纳成两类，各自撞上一堵墙（§2.2，表 1）：

- **CPU 中心路径（GDS、GPUfs、ActivePointers）**：不占 GPU 算力，但因内核软件栈开销（系统调用、buffer 注册、DMA 映射、NVMe 队列管理）与 CPU 核心并行度有限，无法打满 GPU 的 PCIe 带宽。实测 16 个 CPU 线程时，GDS 连单块 SSD 的带宽都跑不满（图 3a）；要打满 PCIe 4.0 ×16 的约 25 GB/s 需要同时压满 4 块 SSD，GDS 做不到；且 GDS 不支持 GPU 线程直接发起 I/O，只能靠 CPU 预取，带来读放大。
- **GPU 中心路径（BaM、AGILE、CAM、GoFS、GeminiFS）**：把 SQ/CQ、doorbell 全部搬进 GPU 地址空间，GPU 线程自己填命令、敲门铃、轮询完成。吞吐与按需访问都有了，代价是把 SM 变成 I/O 控制器。

论文的贡献是把“轮询”这一动作的代价拆到三个层次上量化（§3，图 1、图 2）：
1. **intra-warp stall**：warp 内联轮询让同 warp 后续独立计算无法发射（SIMT 顺序发射模型），BaM 下 stall 时间最多增加 **1.87×**。
2. **inter-warp stall**：轮询 warp 始终处于 "ready" 状态，硬件调度器无法识别它没有前进，持续抢占发射槽；与纯计算 warp 共跑时总执行时间最多增加 **1.71×**，纯计算 warp 的 stall 率最高达 **20%**。
3. **inter-SM stall**：SQ/CQ 与应用程序数据同在 GPU 显存，应用访存与 CQ 轮询争抢显存通道；竞争 SM 数超过 24 后 I/O 带宽开始下滑，重度竞争下带宽最多下降 **50.6%**。

AGILE 试图用“专用 SM 轮询”化解，但在 A100 上为压满 4 块 SSD 需独占 **32 个 SM**（总共 108 个），且应用 warp 仍需轮询软件锁标志，intra-warp 与 inter-SM stall 一个都没消掉。

**核心洞察（§3，Lesson 3）**：既有 GPU 文件系统（GoFS、GeminiFS）之所以“绕过 CPU”，是基于“CPU 中心 I/O 必然受内核开销拖累”这一假设；但把 NVMe 队列对搬到用户态后，该假设不再成立——作者自实现的 CoPilot-CPUIOLib 用 **16 个 CPU 线程即可在 I/O ≥ 16 KB 时打满单 SSD**（图 3a）。另一方面，把 SQ/CQ 放在 CPU 内存、由 GPU 做 zero-copy 轮询，吞吐与放在 GPU 显存几乎相同（图 3b），因为控制路径每条命令只读写 4 B，相对于数据通路 DMA 可忽略。于是“轮询由谁做”和“队列放在哪”可以解耦：**让 GPU 只发起 I/O，让 CPU 只负责收尾**。

## 核心设计

### 1. Split SQ/CQ：SQ 在 GPU，CQ 在 CPU（§4.3）

SQ 留在 GPU 显存保证低延迟提交；CQ 放到 pinned CPU 内存，GPU 用 zero-copy load/store 跨 PCIe 直接读写，不经过 `cudaMemcpy`，从而**先消掉 inter-SM stall**——轮询流量根本不进 GPU 显存。但作者明确指出这只是必要条件：只要 GPU warp 还要自己等 CQ，intra-warp 与 inter-warp stall 依旧存在，因此需要下面的异步架构。

### 2. 全异步 I/O 架构：cuda::barrier + 无锁 barrier-table（§4.4）

端到端流程（图 4）：
- GPU 侧库 **CoPilot-GPUIOLib** 暴露 `async_read/async_write` 类 POSIX 接口。每次请求分配一个 NVMe Command ID（`cid`，16 位），并为该请求创建一个硬件 `cuda::barrier`；应用只需把 barrier 放在依赖该数据的计算之前。关键点是 `cuda::barrier` 让**等待中的 warp 挂起而非自旋**，硬件调度器可立即发射其它 ready warp，从而消掉 inter-warp stall。
- 提交前，GPU 用 8 B 的 zero-copy 写把 `(cid, cuda::barrier)` 写进 CPU 内存里的 **barrier-table**；每个 barrier-table 绑定一个 warp 私有实例，因此天然无锁、无竞争。
- CPU 侧 **CoPilot-CPUIOLib** 是 SPDK 风格用户态引擎，专用核持续轮询 CQ；命中 CQ entry 后取 `cid` 直接索引 barrier-table 拿到 barrier 并 trigger，唤醒 GPU warp。不支持硬件 barrier 的平台可退化为 GDRCopy 写完成标志。
- **cid 回收**：CQ entry 一到即标记 `cid` 可用，纯索引重置、无需同步；NVMe 报错时仍回收并在表中置错误位，由被唤醒的 warp 检查后重试或上抛，保证不外泄。
- **内存开销**：`8 B × 1024 (queue depth) × 128 CQ × 4 SSD = 4 MB`，相对压满 PCIe 的带宽可忽略（§4.4）。

### 3. CQ 驱动的自适应 CPU–GPU 协同轮询（§4.5，算法 1）

CPU 并行度有限这一现实约束无法回避：小 I/O（< 16 KB）即使 16 核也不够，而打满一条 PCIe 链路理论上需要 64 个以上专用核。CoPilotIO 因此引入 **GPUAgent**：每个 SM 在 kernel 启动时预置**恰好一个**轮询 warp，默认休眠，只在需要时激活。

判据是**每个 CQ 的 pending entry 数**——它直接反映 CPU 是否跟得上。当 `p_i > T_high` 切到 GPU 模式，`p_i < T_low` 切回 CPU 模式（双阈值迟滞），每 `R_i` 次请求做一次决策。三个设计细节值得注意：
- **不迁移线程**，只改变“新 CQ entry 被插入哪个队列”，因此切换开销极小；
- GPUAgent 激活后 **CPUAgent 不关闭**，两者各自轮询自己的队列，形成真正的 co-polling，无共享状态同步；
- GPUAgent 每 SM 仅一个 warp 且与应用同 SM 共置（不像 AGILE 把轮询 warp 集中到专用 SM），既避免多轮询 warp 互相干扰，又省下整个 SM；CQ 始终留在 CPU 内存，即便 GPU 轮询也不引入显存竞争。

## 关键证据

实现约 **5K 行代码**，集成 GoFS 只需改 **< 20 行**。测试床：双路 Xeon Gold 6530（每路 32 核）、256 GB DDR5、A100 40 GB 与 H800 80 GB、4× Samsung 990 Pro 1 TB NVMe（PCIe 4.0 ×4）、Ubuntu 22.04 / CUDA 12.4（§5.1）。

- **Stall 消除（图 6）**：intra-warp 微基准（32 warp，FMA 与随机读交错）中 CoPilotIO 与 AGILE 均优于 BaM，但在 compute-to-I/O 比 > 1.0 后 CoPilotIO 优势更稳，因为 AGILE 仍要轮询软件锁标志；inter-warp 上 CoPilotIO 相对 BaM 减少 stall 最多 **18.6%**；inter-SM 上 BaM 与 AGILE 在竞争 SM > 24 后带宽下滑，CoPilotIO 基本持平。摘要给出的综合数字是 I/O 引发 stall 最多降低 **55.5%**。
- **纯 I/O 与 GDS 对比（图 7、8，表 2）**：4 KB 随机读写、96 SM×32 warp 下 CoPilotIO 在吞吐与平均延迟上均超过 BaM 与 AGILE；对 GDS（16 线程）在**所有 I/O 尺寸**上都领先，且 4 KB 小请求即可接近峰值带宽，体现内核旁路的收益。
- **可扩展性与 SM 占用（图 10a）**：8 KB 随机读跨 4 块 SSD 时，CoPilotIO 用 **24 个 SM** 即压满 PCIe 4.0 ×16 的 25 GB/s，BaM 与 AGILE 需 **> 72 个 SM**，即 SM 用量减少约 **3×**。注意摘要与引言写的是“SM 减少 50%”“最多 55.5% stall 降低”，与 §5.4 的 24 vs 72（约 67% 缩减）口径不一致，读者应以图 10a 的绝对值（24 / 72 / 108）为准。
- **自适应轮询（图 9）**：IOPS 波动负载下 CoPilotIO-cpu-only 吞吐剧烈抖动，adaptive-polling 稳定；CQ 处理从 CPU 逐步迁移到 GPU（图 9b）；CPU 轮询核数从最高的 16 个降到 **3–4 个**，稳态中等负载常见 **4–8 核**（图 9c）。
- **真实应用（图 11）**：GoFS 随机读（4 KB）提升最多 **17.4%**；MoE 推理（FlashMoE 改造，2048 experts、hidden 2048、Top-2、seq 8192，每 expert 32 MB TFloat32，共 64 GB 落盘，108 队列 × depth 128）加速 **1.44×**，作者归因于 GEMM+GPU 轮询约占执行时间 32%，剩余为存储 I/O；DLRM（Criteo 1TB，batch 2048，2 GB 软件 cache，128 队列 × depth 256）加速 **1.85×**，高于 AGILE 的 1.41×，差距来自 AGILE 独占 4 个 SM 轮询 + 残余软件锁轮询。

## 隐含假设与批判性分析

1. **“CPU 核可以借到”是整套设计的隐含前提，而它恰恰是数据中心最紧俏的资源**。作者在 §6.2 承认 CPU 紧张时会退化成类 GPU 中心轮询，但该风险被低估：评测机是双路 32 核（共 64 核）的独占服务器，稳态仍要 4–8 个专用核，压满带宽时最多 16 核。在 CPU 超卖（如 1:4 vCPU 超额订阅）或与 DLRM/MoE 服务同机部署的场景，CoPilot-CPUIOLib 的自旋轮询会与业务线程直接争抢，且这些核通常需要 `isolcpus` 隔离——这与云上“CPU 与 GPU 按需共置”的调度模型冲突。论文没有给出 CPU 被抢占时的性能曲线。
2. **依赖硬件 barrier（`cuda::barrier`）与 GPU 侧 zero-copy 写 CPU 内存的语义**。回落路径（GDRCopy 写标志）在 §4.4 只用一句话带过，未评测；而 GDRCopy 写完成标志意味着 GPU 侧又要自旋，intra-warp stall 会部分回归。论文也未讨论 Hopper/Blackwell 上 MPS、MIG、SR-IOV 分区对 barrier 与 SM 内 co-residency 假设的影响。
3. **自适应判据只用了 CQ pending 数，缺少对 GPU 端 stall 代价的感知**。算法 1 是纯开环阈值控制：一旦 CPU 跟不上就开 GPUAgent，但此时若应用正处于高 SM 占用（寄存器/共享内存压满），插入的轮询 warp 反而可能引发新的 inter-warp 干扰。论文没有把“开 GPUAgent 的机会成本”写进决策，也没有给出 `T_high`/`T_low`/`R_i` 的敏感度分析。
4. **收益与 compute-to-I/O 比强绑定，且评测口径偏乐观**。§6.2 自述纯计算负载与大顺序传输收益有限；MoE 的 1.44× 解析为“32% 时间花在 GEMM+轮询上”，但该 32% 里真正属于轮询的比例未单独拆出，1.44× 的上界来自把这一整块都视为可消除。此外 MoE 实验的 64 GB experts 用合成负载、单一访问模式，未见真实 routing 热点随时间漂移时的表现；DLRM 用了 2 GB 软件 cache 才让 I/O 占比落到与 MLP 相当的量级。
5. **只覆盖“读”为主的场景**。评测以随机读为主，随机写仅在图 7b 出现；而 cid 回收、barrier 复用与写后读一致性（例如 KV cache 换出再换入）在论文中没有端到端验证。§6.2 提到的 KV offload 场景（FlexGen 式换入换出）实际包含大量写，属于“作者声称受益但未实测”的区域。

## 关联脉络

- **直接对标的 I/O 引擎**：BaM（同步 GPU 发起 I/O，本文主要 baseline）、AGILE（专用 SM 异步轮询，SC'25）、CAM（CPU 管理 SSD、两级提交）、GDS（CPU 中心 P2P DMA）。CoPilotIO 的定位是在 BaM 的“按需访问”与 GDS 的“不占 GPU”之间取第三条路：**发起权给 GPU，收尾权给 CPU**。
- **受益的上层系统**：GoFS（SOSP'25，把整个文件系统推进 GPU，本文将其 I/O 层替换后 +17.4%）、GeminiFS（FAST'25，companion 文件系统）、GPUfs、ActivePointers。这条脉络的共同前提是“必须绕过 CPU”，CoPilotIO 用用户态 SPDK 式轮询直接反驳该前提。
- **与存储/内存分层工作的关系**：[[Memory-Tiering]] 与 out-of-core 图分析（Emogi、GIDS）面对的是同一类显存不足问题；CoPilotIO 提供的是数据通路层面的解，可与 [[KV-Cache]] 换出、[[RAG]] 的向量索引落盘、[[MoE]] expert offload 等上层策略叠加。同批次的 [[DirectKV-OSDI26]]、[[ECHO-OSDI26]] 处理 KV cache 的零拷贝/无缓冲落盘，若与 CoPilotIO 的异步完成通知结合，可进一步把 KV 迁移的轮询开销从 GPU 上摘掉。
- **同批次可对读的 GPU 运行时工作**：[[MoonBright-OSDI26]]（显存分配器与 TLB 一致性）、[[Nixie-OSDI26]]（消费级 GPU 时间复用）、[[ADAngel-OSDI26]]（任意精度量化映射）、[[DrsNAS-OSDI26]]、[[SANI-OSDI26]] 分别是显存管理、空间共享、算子映射与移动端 CPU 调度层面的“释放算力”手段，与 CoPilotIO 的“释放 SM 给计算”形成互补视角。
