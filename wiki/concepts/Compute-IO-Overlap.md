---
type: concept
title: 计算与 I/O 重叠及 GPU 直连存储
aliases: ["Compute-IO Overlap", "GPU-Initiated IO", "GPUDirect Storage"]
tags: [compute-io-overlap, gpu-initiated-io, gpudirect-storage, gpu-ssd, nvme, io-scheduling, anns, gnn]
updated: 2026-11-30
---

# 计算与 I/O 重叠及 GPU 直连存储 (Compute-IO-Overlap)

**计算与 I/O 重叠及 GPU 直连存储** 旨在解决数据密集型 AI 与图计算负载（十亿至万亿级向量近似近邻搜索 [[ANNS]]、核外图神经网络训练 GNN、图遍历以及长上下文 LLM [[KV-Cache]] 卸载）在突破 GPU HBM 与主机 DRAM 容量墙后，如何在 NVMe SSD 驻留存储之上同时榨干硬件算力与存储带宽的核心系统问题。单纯依靠主机侧异步提交或引入 GPU 主动直连存储（GPU-Initiated I/O / GPUDirect Storage）并不足以消除 I/O 停顿：在 SSD 驻留存储这一侧，代表性研究正从**内核态/协程化异步执行重叠**、**面向海量并发的 GPU 端存储栈重构**与**算法—存储粒度协同设计**三个维度重塑端到端数据路径；再往上，重叠对象从 SSD 扩展到**主机内存层级、专家权重流、跨卡通信与流水线阶段**（[[CoPilotIO-OSDI26]] 重审「GPU 直连」，[[TokenWeave-MLSys26]]、[[FarSkip-Collective-MLSys26]] 把通信搬进重叠范围）。

---

## 一、问题空间与核心瓶颈

随着数据集与模型上下文呈数量级膨胀，依赖纯内存驻留不仅面临硬件容量上限，还承受极高的单位成本压力（[[UBASE-ATC26]] 指出 DRAM 与 SSD 存在约 60 倍价格差）。然而，将热路径数据下沉至 NVMe SSD 后，传统执行与存储架构暴露出六类结构性失配：

1. **CPU 中介路径的控制面与带宽瓶颈**：传统 `SSD → CPU → GPU` 多跳路径需由主机 CPU 线程经由 OS 内核栈生成并调度请求（即便采用 CPU 发起的 GPUDirect Storage / GDS，控制面仍受限于 CPU 核数与驱动队列开销）。在核外 GNN 训练中，传统 CPU 中介方案（如 `MariusGNN`）的 I/O 耗时占比最高达 **98.2%**（[[DiGiT-ATC26]]）；在 GPU-SSD 向量检索中，Host 驱动多批次复用（如 `GustANN`）虽将 GPU 利用率推至 **95%**，但驱动排队与恢复开销造成单跳 I/O 停顿拖尾达 **300 µs–8 ms**，P99 延迟逼近 **100 ms**（[[GPipeANN-ATC26]]）。端侧与受限显存的账更极端：[[PipelinedSharding-MLSys26]] 在 24 GB 级 GPU 上用亚层切分加 CPU offload 把 TTFT 做到平均 2×（最高 6.7×）、TPS 平均 3.7×（最高 30×），对照物是“逐模型搜最大 `-ngl`”的 llama.cpp 基线；而 [[ProTrain-MLSys26]] 靠分层 chunk 管理与**参数更新重叠**在单张 3090 上训到 34B、单张 A100 上 75B，关掉这层重叠直接慢 1.22×。
2. **缺乏硬件中断下的异步执行与粒度失配**：GPU 硬件缺乏针对存储 I/O 完成的中断机制，传统持久化内核在单上下文原地忙等轮询（如 `FlashANNS`）会将 **58%** 的 GPU 周期浪费在空转等待，吞吐直接腰斩（[[GPipeANN-ATC26]]）。在主机侧 SSD 图遍历中，传统 `mmap` 或 OS 页缓存按整页加载稀疏随机访问的图记录，导致宝贵 DRAM 被大量无关邻近字节占据，形成“高缓存占用 + 高随机读延迟”的双重恶化（[[UBASE-ATC26]]）。同一病根还在 kernel 边界上出现：静态 CUDA Graph 必须为每种形状各捕获一份（vLLM 为 67 个），预热 123 s、SGLang 583 s，而一个形状通用的持久 megakernel 只需 35 s（[[Event-Tensor-MLSys26]]）。
3. **海量并发与静态受限 HBM 引发的 GPU 存储栈病理**：直接绕过 CPU 的早期 GPU-Initiated I/O 栈（如 `BaM`、`AGILE`）仅提供极薄的直通队列，忽视了 GPU 与 CPU 的根本硬件差异——CPU 通常仅约百级线程，而 NVIDIA A100 拥有高达 **221,184 个**并发硬件线程且 HBM 容量静态受限。[[ShaperIO-ATC26]] 揭示了这种极简直通在高压下引发的三大病理：**存储碎片化**（超过 512 个并发写线程交织写入导致 SSD 内部 Page-to-Die 碰撞，后续读带宽骤降最高 **82%**）、**设备过载**（突发请求塞满队列使 P50/P99 延迟飙升至 **74.8 ms / 79.3 ms**）与**驱逐风暴**（静态小缓存触发同步脏页写回，带宽最高下跌 **66%**）。
4. **算法访问粒度与闪存物理页的错配**：即便消除 CPU 中转并启用 128 个 NVMe 队列与 1024 队列深度，GNN 邻居采样产生的亚页级随机读请求（如 `PA` 数据集单节点仅 512 B）在 `GIDS`（基于 `BaM`）上仍仅能利用 PCIe Gen4 SSD 峰值带宽（6.72 GB/s）的 **5.2%**，特征加载依然占据 **77.4%** 以上的训练时间（[[DiGiT-ATC26]]）。
5. **「发起权」与「完成权」被混为一谈（OSDI 2026）**：ATC 2026 把 CPU 中介视为要绕开的瓶颈，但 [[CoPilotIO-OSDI26]] 把 GPU 轮询的代价拆成三层——intra-warp stall 最多 **1.87×**、inter-warp **1.71×**（纯计算 warp stall 率最高 **20%**）、inter-SM 竞争使 I/O 带宽最多降 **50.6%**。真正决定性能的不是谁发起，而是**谁在等待完成**：`cuda::barrier` 让等待 warp 挂起，CQ 放 CPU 内存由 CPU 收尾，两者叠加才消除三类 stall。
6. **重叠还要借用稀缺的执行资源，SM 与 wave 数是新的预算**：重叠不是免费的第三方变量——它会吃掉本就紧张的 SM。[[TokenWeave-MLSys26]] 的量化很直接：TP 推理的通信只占端到端 9–23%，而把计算按 tile 或 nanobatch 切开去填这 9–23%，在 300 个 CTA 于 132 SM 上均分成两半时会把 3 个 wave 变成 4 个，于是 tile 级重叠只在 8K+ token 的 batch 上有效。[[FreeScale-MLSys26]] 从另一侧证明 NCCL 自身占用 SM 就让重叠慢 10%；[[ParallelKittens-MLSys26]] 则把“何时能完全隐藏”先算后验（如 K 约 2197 的阈值）。

---

## 二、核心机制与技术分类学

### 1. 执行层微粒调度：协程化切换与计算–I/O 重叠
此类工作面向高度数据依赖、单跳无法预先批量拉取全路径的随机图遍历负载，通过在单线程或单 CTA 内部复用多条独立查询上下文来掩盖长尾 SSD 读取延迟：

- **GPU 内核态确定性查询切换（[[GPipeANN-ATC26]]）**：利用只读图 ANNS 的**单跳双重可预测性**（固定 1–2 个 4 KB 块读且无写入/GC 干扰；Vamana 饱和建图使节点出度一致、单跳计算波动控制在 10% 以内），在持久化内核内实现跳边界轻量级 `yield` 原语。当查询发出异步 SSD 读后让出 CTA，系统按 FIFO 恢复最早就绪的上下文，并在查询结束时以 **800 ns** 无缝回填新查询。为防止系统抖动破坏确定性，GPipeANN 实施三层加固（锁定 SM 时钟频率、per-CTA 无锁队列、SPDK 旁路内核栈），并将 32 KB PQ 查找表永久固定在 HBM 而仅在片上保留约 1 KB 状态（单跳计算仅从 28 µs 微增至 30 µs，避免 100 µs 的 SRAM–HBM 上下文迁移）。同时推导出完全掩盖 I/O 停顿的并发度下界：$Q_{\min} \triangleq 1 + \frac{t_{\text{io}}}{t_{\text{comp}} + t_{\text{sw}}}$。
- **主机端细粒度记录缓存与协程异步遍历（[[UBASE-ATC26]]）**：针对万亿级向量检索（最高 **1.17 万亿向量**），UBASE 将压缩向量与有界邻居列表封装为单条记录，通过 `VeloCache`（64-bit pointer-swizzling 逻辑指针数组实现 $O(1)$ 无锁映射与 Clock 淘汰）避免整页缓存浪费与多线程重复读冷节点。执行层将每个 ANN 查询封装为协程：优先展开 `candidate-beam` 中已缓存的就绪节点并预取磁盘候选；无就绪候选时主动 `yield`，切换工作线程服务其他查询协程，从而把 SSD 延迟转化为跨查询吞吐重叠。

### 2. GPU 端存储 I/O 栈全栈重构
针对直通 NVMe 架构在大规模并发与受限显存下的失控，[[ShaperIO-ATC26]] 保留与 `BaM` 兼容的接口（`read`/`write`、`asyncRead`/`asyncWrite` 及 `array<T>`），在 GPU 内部重构了三层 I/O 栈：

- **读写解耦并行调度（`ShaperIO-scheduler`）**：分配 2 个专用 SM 分别常驻读写调度器，通过约 14 MB 无锁 Ring Buffer 承接高达 221K 线程请求。写路径采用 **64 ns–512 ns 自适应积累窗口**捕获突发流，随后执行 **128 线程协作并行 48-bit LBA 基数排序**，将跨线程连续 LBA 合并为最高 **2 MB**（MDTS 上限）的 NVMe PRP 请求并单次敲响 Doorbell；读路径则跳过等待窗口并采用多队列并行提交以压低延迟。
- **零拷贝驱逐缓冲（`ShaperIO-cache`）**：将静态 GPU Page Cache 默认 1:1 划分为 `RWCache` 与 `Victim Buffer`。脏页驱逐仅需交换二者指针并将异步写回推入调度器队列即可立即返回，把同步写回彻底移出读缺失关键路径，同时借助引用计数与 LBA 标签作废保障读写一致性。
- **带宽感知写准入控制（`ShaperIO-control`）**：每 100 ms 在线探测写入带宽饱和点 $K$，当增加并发写不再提升吞吐而仅推高延迟时对提交端进行动态节流，同时允许后台调度器继续排空并排序合并批次。

### 3. 算法—存储粒度协同与跨层数据压缩
为解决底层存储并发充足但上层请求过碎、带宽利用率极低的问题，系统需打破算法与存储层之间的抽象壁垒：

- **离线图重组与组感知原子采样（[[DiGiT-ATC26]]）**：构建于 `GIDS`/`BaM` 之上，在离线阶段按度数降序扫描邻接表，将共同邻居聚合成大小接近闪存页对齐的固定分组 $g$（默认 $g=2$），并利用有界复制预算 $B = \lfloor r \cdot |V| \rfloor$（默认 $r=20\%$）兼顾跨父节点共享邻居，将重排后的分组连续落盘。训练时，内层采样展开组节点以保持原采样分布，最外层采样将组节点视为不可分割的原子单元（仅引入有界聚合偏差 $\|\mathrm{Bias}\|_2 \le \sqrt{C}(g-1)\|\mu_G - \mu_R\|_2$，实测准确率变化小于 0.005），使单次 SSD 读天然匹配页粒度。
- **动静分离的三级分层缓存与对称量化**：[[DiGiT-ATC26]] 利用 CPU 内存与 GPU 显存的访问特性差异，由离线预采样（dry-run）静态填充 CPU 热点缓存以避免跨总线锁同步开销，GPU 端则用动态 FIFO 缓存配合训练集 BFS 序重排捕获短期局部性，Warp 通过 UVA 依次穿透 `GPU 缓存 → CPU 缓存 → 直连 NVMe SSD`。而在数据表示维度，[[UBASE-ATC26]] 提出对称量化 `SymRaBitQ`（$B=5$ 保留超 98% 精度），直接在量化域完成构图、合并与缓存存储，将单条记录及构图峰值内存压缩 **80%**，从源头扩大了有限缓存可覆盖的工作集比例。

### 4. 主机内存层级的换出与重聚集：HBM 装不下但主机装得下

当工作集刚好超出 HBM 而不超出主机 DRAM 时，问题从“读盘”变成“什么时候搬、搬多少、能不能被计算盖住”：

- **用代价模型代替人工调参（[[ProTrain-MLSys26]]）**：检查点、换出、重算三者的组合本质上是显存与时间的兑换率，人工调参很快失控。ProTrain 把模型状态按分层 chunk 管理、激活按交错 block 管理，再用内存感知 profiler 与自动配置搜索：单张 3090 可训 34B、四张 37B（相对 DeepSpeed 2.47×），单张 A100 75B（相对 FSDP 7.5×），吞吐高 1.77–2.71×。最有信息量的反而是消融的自诚：取消交错 block 管理只慢 1.04%，因为 PCIe 3.0 的 15.8 GB/s 已被参数预取吃满，换出激活根本没有空间可重叠。
- **把存储卸载当成缓存层次而非旁路（[[GriNNder-MLSys26]]）**：全图 GNN 训练不是顺序读，而是要在邻域上反复重聚集。GriNNder 用 cache–(re)gather–bypass 三分法把每个分区归到主机驻留、需要重聚集器或完全旁路三类之一，再叠分区级图缓存与梯度重聚集（activation regathering）：相对主机内存卸载基线快 6.97×/9.78×、主机内存峰值降 5.75×，相对 16 卡分布式基线单卡仍快 1.52×/1.38×。它与 [[DiGiT-ATC26]] 同源——上层访问模式不配合时，直连存储或卸载通道只是把瓶颈往后推一步。

---

## 三、跨论文对比与关键设计张力

下表从数据路径架构、重叠与调度机制、核心假设以及量化收益四个维度对比 SSD 驻留存储这一侧的六项工作：

| 论文 | 数据与控制路径 | 计算–I/O 重叠与存储优化机制 | 适用负载与核心前提 | 代表性量化收益 |
|---|---|---|---|---|
| **[[GPipeANN-ATC26]]** | CPU 经 per-CTA SPDK 队列中继 SSD I/O；调度决策下沉 GPU 持久化内核 | CTA 内跳边界 `yield` + FIFO 唤醒 + 800 ns 回填；32 KB LUT 常驻 HBM；锁 SM 时钟 | 纯只读图 [[ANNS]]；饱和均匀出度、固定块长与无 GC 干扰 | SIFT/DEEP-1B 较 `FlashANNS` 峰值吞吐 **+28%–55%**、P99 降 **47%–68%**；较 `GustANN` P99 降 **81%–87%**；GPU 利用率达 **95.0%** |
| **[[UBASE-ATC26]]** | 主机 CPU 协程调度 + 异步 SSD I/O（OpenSearch 兼容分片引擎） | `VeloCache` 64-bit 逻辑指针记录级缓存 + 候选束优先展开 + 协程 `yield` + `SymRaBitQ` 对称量化 | 万亿级混合向量检索与持续流式写入；单分片约 100M–120M 水平扩展 | 32 线程异步协程吞吐达同步缓存约 **1.8×**、`DiskANN` 约 **2×**；GIST 20% 缓存命中 **97.7%**；1.07T 向量 0.5% 缓存较 `mmap` 加速 **221.6×** |
| **[[ShaperIO-ATC26]]** | GPU 线程经专用 SM 与无锁环形队列直接提交 NVMe SQ（兼容 `BaM`） | 读写解耦调度（自适应等待 + 并行基数排序 + 2 MB 合并）+ 零拷贝 `Victim Buffer` + 饱和点 $K$ 准入控制 | 高并发读写混合负载（图计算、GNN、LLM KV Offload）；单 GPU 独享盘 | 4K 并发写后读带宽最高达 `AGILE` **7.51×**（`BaM` **7.2×**）；P99.9 读/写延迟降 **1.6× / 1.5×**；`vLLM` KV 卸载加速 **1.58×–2.54×** |
| **[[DiGiT-ATC26]]** | GPU Warp 经 UVA 穿透 GPU/CPU 缓存，未命中直连 NVMe SSD（基于 `GIDS`/`BaM`） | 离线图排序分组与有界复制（$r=20\%$）+ 最外层组感知原子采样 + 静态 CPU/动态 GPU 分层缓存 | 核外静态大图 GNN 训练；图拓扑全量可驻留主机 DRAM | epoch 耗时较 `MariusGNN` 最高降 **93.4%**，较 `GIDS` 降 **31.71%–47.63%**；`IG` SSD 带宽利用率从 **60.7%** 升至 **87.4%**；3% epoch 内回本 |
| **[[GriNNder-MLSys26]]** | GPU 直接访问主机内存/SSD 上的分区图缓存（cache、regather、bypass 三分法） | 分区级图缓存 + 梯度重聚集（activation regathering）+ 切分感知分区 | 全图 GNN 训练；图拓扑静态且可分区 | 相对主机内存卸载 **6.97×/9.78×**、主机内存峰值降 **5.75×**；相对 16 卡分布式单卡仍快 **1.52×/1.38×** |
| **[[ProTrain-MLSys26]]** | PCIe 上换出与预取：分层 chunk 管参数状态、交错 block 管激活 | 内存感知 profiler + 代价模型自动选检查点/换出 + 参数更新重叠 | 消费级 GPU 上的微调与预训练；PCIe 带宽为瓶颈 | 单张 3090 训 34B、A100 训 75B；吞吐 **1.77–2.71×**；代价：PCIe 3.0 下换出激活无空间可重叠 |

### 核心演进脉络与架构张力

1. **「CPU 轻量中继」vs.「GPU 彻底直连 NVMe」的控制面权衡**
   - [[GPipeANN-ATC26]] 虽然将查询切换状态机下沉到 GPU 持久化内核，但仍保留 CPU 通过 per-CTA SPDK 队列向 SSD 收发请求，借此规避了在 GPU 侧维护复杂 NVMe 驱动栈的工程代价，并维持了极低抖动的有序完成特性；代价是向多 GPU 或高带宽 SSD 阵列扩展时，CPU 轮询核数与 PCIe 控制面往返可能成为新瓶颈。
   - [[ShaperIO-ATC26]] 与 [[DiGiT-ATC26]] 选择沿 `BaM` / `GIDS` 路线由 GPU 直接写 NVMe 提交队列以彻底旁路 CPU。但事实证明“去掉 CPU 并不自动带来高性能”：[[ShaperIO-ATC26]] 不得不在 GPU 内部用 2 个专用 SM 重建原本属于 OS 内核的排序、合并、缓冲与拥塞控制栈；[[DiGiT-ATC26]] 则进一步证明即使底层并发打满队列，若上层采样不配合重组，直连路径仍会被亚页读放大拖垮。
2. **「时间维度延迟掩盖」vs.「空间维度粒度重组」的协同分化**
   - 在按需图遍历场景（[[GPipeANN-ATC26]]、[[UBASE-ATC26]]）中，下一跳节点依赖当前跳的距离计算结果，访问模式无法在批次开始前预知，系统只能依托**时间维度重叠**——即保持高并发在途查询协程数（如 $Q_{num}=4\text{–}8$），用其余查询的计算周期填补单次 I/O 停顿。
   - 相反，核外 GNN 采样（[[DiGiT-ATC26]]）的拓扑静态已知且存在跨轮次重复访问，得以在**空间维度**上预先对齐物理页粒度；而 [[ShaperIO-ATC26]] 则位于二者之间，在存储层通过 **64–512 ns** 的极短异步时间窗口聚合跨线程请求，在不改动上层算法的前提下透明地将空间离散写流重塑为顺序大块 I/O。
3. **「固定可预测状态机」vs.「动态自适应反馈控制」**
   - [[GPipeANN-ATC26]] 建立在“纯只读 + 均匀出度 + 固定块读”的强假设之上，得以彻底省去运行时并发探测，仅凭离线标定 $Q_{\min}$ 与 FIFO 唤醒即可逼近 **95%** GPU 利用率。
   - 一旦进入存在并发写入、缓存淘汰或流式更新的场景，固定延迟与保序假设随即瓦解：[[ShaperIO-ATC26]] 必须引入每 100 ms 周期性重探测饱和点 $K$ 与动态加倍/减半等待窗口的反馈闭环；[[UBASE-ATC26]] 则必须依赖记录级无锁状态位与非严格保序的候选束就绪唤醒，以应对缓存命中与盘面延迟的动态波动。
4. **「稀缺片上/HBM 资源的放置与切分哲学」**
   - 这些工作均对“缓冲怎么切、元数据放哪里”做出了极具针对性的取舍：[[GPipeANN-ATC26]] 宁愿承受 HBM 读取 LUT 带来的 **2 µs** 计算微增，也不占用宝贵的 SM 共享内存以免压低线程块占用率；[[ShaperIO-ATC26]] 牺牲 **50%** 静态缓存容量作为 `Victim Buffer` 来换取零拷贝写回隔离；[[DiGiT-ATC26]] 宁愿接受静态 CPU 缓存无法实时追踪热点的轻微滞后，也要消除 GPU–CPU 跨总线的动态索引同步锁；[[UBASE-ATC26]] 则通过 64-bit 逻辑指针与压缩记录格式，实现了纯内存、混合与纯盘模式无需重建索引的平滑比例调节。
5. **「GPU 彻底直连」并非终点，「谁收尾」才是（OSDI 2026）**：[[CoPilotIO-OSDI26]] 与 [[ShaperIO-ATC26]]/[[DiGiT-ATC26]] 构成一次局部反转——后者把 SQ/CQ、doorbell 全部搬进 GPU，前者保留 GPU 发起却把 CQ 放到 pinned CPU 内存、用 CPU 专用核收尾。结果用 **24 个 SM** 就把 PCIe 4.0 ×16 的 25 GB/s 压满，而 `BaM`/`AGILE` 需 **>72 个 SM**；MoE 专家卸载与 DLRM 上分别 **1.44×/1.85×**。
6. **重叠的时间账与能耗账开始分离（OSDI 2026）**：[[Kareus-OSDI26]] 证明「重叠一定省能」是错的——Nanobatching 缩短迭代时间、降低静态能耗，却因更多访存与逐 nanobatch 梯度累加使动态能耗**上升**；同一总工作量在不同「启动时机 + 通信 SM 数 + GPU 频率」组合下，时间与能耗差异可达 **3.29×**。能量最优调度还会随频率改变，因此重叠必须与频率、SM 分配联合求解，而不是单独优化 makespan。
7. **重叠的收益先被 wave 与 tile 效率吃掉**：[[TokenWeave-MLSys26]] 的 wave 量化（300 个 CTA 均分两半会把 3 个 wave 变 4 个）与 [[db-SP-MLSys26]] 的 tile 反例（块切到 256 时只能用 32 的 tile，而 64 的 tile 本身快 1.25×）指向同一件事——切得越细越能填缝，但切分本身降低内核效率。[[FCP-MLSys26]] 用「定长块」把粒度固定在 4K 附近（2K 与 6K 只差约 7%）回避这个权衡，[[ParallelKittens-MLSys26]] 则主张先用代价模型算出隐藏点（如 K 约 2197）再实现，并诚实报告部分形状只有 0.90–0.97×。

---

## 四、重叠对象的上移：从权重流、跨卡通信到算子内部的流水线

一旦工作集装得下、只是放不下或搬不动，重叠对象就从 SSD 扩展到**专家权重**（DRAM → GPU）、**跨卡通信**、**流水线阶段**，乃至算子内部的 MMA 与 softmax；再往外还有一类极端形态，重叠对象是**星上计算与下行链路**——[[EarthSight-MLSys26]] 用多任务共享主干加地面站查询调度，把高优先级影像的 P90 端到端延迟从 51 分钟降到 21 分钟，说明“先传回地面再算”与“先在轨算再传”之间的取舍就是一次跨层重叠决策。共同结论是：重叠收益取决于「被搬运对象的产生节奏」与「接收侧的可等待粒度」是否匹配——与 ATC 2026 的「时间掩盖 vs 空间重组」同源，只是介质不同。

| 论文 | 重叠对象 | 发起/完成路径 | 核心机制 | 量化收益 | 关键边界 |
|---|---|---|---|---|---|
| [[CoPilotIO-OSDI26]] | NVMe ↔ GPU 显存 | GPU 发起（SQ 在显存）、CPU 收尾（CQ 在主机内存） | 拆分 SQ/CQ + `cuda::barrier` 挂起 + `GPUAgent` 自适应 co-polling | stall 最多 **−55.5%**、SM 用量约 **1/3**；MoE **1.44×**、DLRM **1.85×** | 需 4–8 个专用 CPU 核；写路径未验证 |
| [[Wang-Hybrid-MoE-Serving-OSDI26]] | 专家权重（DRAM → HBM） | 三线程 + 三 stream，CUDA event 配对 | 子层流式加载 + 自适应专家环形缓冲（44.5K 张量） | 20–32K prefill 较 CPU AVX **>10×**、较 KT AMX **2.8×**；DSLP **1.64×** | 需 1.15 TB DRAM；≤4K 无优势 |
| [[Kairox-OSDI26]] | 神经元权重（DRAM ↔ HBM） | 相邻层预测驱动的异步 reload | 层 i attention 预测层 i+1 FFN（余弦约 98%）+ TAM 动量缓存 | 较 llama.cpp **7.53×**；预测器有效开销 **1–2%** | batch=1、仅稀疏模型 |
| [[Syncopate-OSDI26]] | 算子内计算 ↔ 通信 | kernel 内 chunk 级异步传输 | chunk 抽象 + tile-scheduler swizzling + 五后端自调优 | 平均 **1.3×**、最高 **4.7×**；copy engine 400 GB/s、TMA 300+ GB/s@16 SM | 仅单节点 8×H100；未覆盖 MoE all-to-all |
| [[Tessera-OSDI26]] | 流水线阶段 ↔ EP/PP 通信 | 静态计划 + 运行时 movable task | 实测 post-overlap 代价 + 重叠感知划分 + DBO 填洞 | MFU **+20–33%**；稳态 EP 暴露 **4.7%**（-M 为 18.2%） | 收益随算通比衰减；依赖专用卡组剖析 |
| [[Kareus-OSDI26]] | 计算 ↔ 通信 + GPU 频率 | 运行时按分区配置启动时机与 SM 数 | 分区重叠 + 多目标贝叶斯优化 | 同等时间省能 **28.3%**；1,350 MHz 再省 **10.7%** | 仅 1.7B/3B 实测；微批内统一频率 |
| [[TokenWeave-MLSys26]] | 通信（AllReduce）↔ 归一化与计算 | NVSHARP Multimem + 融合核，2–8 个 SM | RS 与 AG 之间算 RMSNorm + wave-aware 两路 token 切分 | 单迭代 **1.28×**、端到端 **1.19×** | 需 NVSHARP、仅 BF16；1K token 以下只开融合核 |
| [[FreeScale-MLSys26]] | embedding 集合通信 ↔ 前反向计算 | 独立 CUDA stream；SM-Free 通信 | 优先 embedding 更新 + 三阶段 ID 重排 | 气泡 **−90.3%**、SM-Free 比 NCCL 快 **10%** | 需按碰撞率校准；VBS 要改本地 batch 与 loss 缩放 |
| [[FarSkip-Collective-MLSys26]] | MoE dispatch/combine ↔ attention | 异步 all-to-all（训练）/ 异步 all-reduce（推理） | 远跳残差让两个子块的输入互不依赖 | 训练重叠 **88.4%**、EP=32 强扩展 **1.22×** | 精度需自蒸馏补回（最多 −2.5%）；改模型结构 |
| [[PipelinedSharding-MLSys26]] | PCIe 拷贝 ↔ 计算（端侧） | CPU offload + 流水化拷贝-计算 | 亚层切分 + token tier 查表 + 三套方案规划 | TTFT **6.7×**、TPS **30×** | 需跨 4–5 TPS 可用性门槛；PCIe gen3 收益更小 |
| [[FlashAttention-4-MLSys26]] | 算子内：MMA ↔ softmax / exp | 异步流水线 + ping-pong warpgroup | 软件模拟 10–25% 的 exp + 条件重缩放 + 2-CTA MMA | 对 cuDNN **1.3×**，峰值 1613 TFLOPS（B200 约 71%） | 4K 以下收益收窄；确定性反向只有 **75%** 速度 |
| [[Event-Tensor-MLSys26]] | kernel 边界 ↔ 计算 | 动态 megakernel + 片上最小运行时 | Event Tensor 编码依赖 + 静态/动态调度变换 | 融合核 **1.40×**、MoE **1.23×**、预热 35 s | 多卡 TP 仅 **0.99–1.06×** |
| [[Dataflow-Is-All-You-Need-MLSys26]] | 内核调用、层边界与调度 ↔ 计算 | 硬件异步数据流（RDU） | KernelLooping + BatchStreaming + ScheduleOffloading | roofline **75%+**、KernelLooping 几何均值 **1.6×**、投机解码 **>6×** | 绑定 SambaNova RDU；收益随计算访存比上升 |
| [[HipKittens-MLSys26]] | 算子内：访存与 MMA ↔ 计算（AMD CDNA） | 开发者控制的寄存器调度 + 三档内存 | tile 抽象 + 两种 AMD 专用重叠模式 + chiplet 感知 swizzle | 注意力前向对 AITER **1.0–2.1×**、GEMM 追平汇编级基线 | 需手写 tile；MHA 反向仅与最强汇编基线持平 |

四条线索：(1) **对象上移**——ATC 2026 关心「HBM 装不下的数据」，OSDI 2026 关心「装得下但放不下的权重/激活」，瓶颈从 SSD 随机读变成 PCIe/DRAM 带宽与 CPU 核预算；(2) **等待粒度下移**——从 kernel 级到 chunk 级（[[Syncopate-OSDI26]]）、barrier 级（[[CoPilotIO-OSDI26]]）直到寄存器与指令级（[[HipKittens-MLSys26]] 用寄存器 pinning 与 chiplet 感知 swizzle，同一套 8-wave 调度覆盖全部 GEMM 形状），粒度越细越能填缝，但同步与元数据开销随之上升；(3) **控制面软件化**——[[UEP-OSDI26]]/[[UCCL-Tran-OSDI26]] 把通信控制交给 CPU 用户态，与 [[CoPilotIO-OSDI26]] 的「CPU 收尾」同向；(4) **预算从 CPU 核扩到 SM 与 wave**——[[CoPilotIO-OSDI26]] 用 4–8 个专用 CPU 核换取 24 个 SM 压满 PCIe，[[TokenWeave-MLSys26]] 反过来用 2–8 个 SM 换出计算空间，[[FreeScale-MLSys26]] 则把通信完全移出 SM；三者回答的是同一个问题：这次重叠到底花掉了谁的预算。

---

## 五、开放挑战

1. **动态更新与读写混合负载下的跨层鲁棒性**：[[GPipeANN-ATC26]] 的 FIFO 唤醒高度依赖只读无 GC 干扰，在支持实时增删改的动态向量库中可能遭遇队头阻塞；[[DiGiT-ATC26]] 的离线图重组与静态预采样热点缓存假设图拓扑静态不变，难以直接迁移至动态演化的图数据；而 [[ShaperIO-ATC26]] 的准入控制目前偏重写入节流，在纯海量随机读或读写并发抢占场景下尚缺乏双向 QoS 协同调控。新增的两个样本都偏静态：[[GriNNder-MLSys26]] 的切分感知分区依赖图拓扑静态，[[ProTrain-MLSys26]] 的自动搜索也假设访问模式在若干迭代内稳定。
2. **多 GPU 共享多 NVMe SSD 与下一代总线扩展瓶颈**：随着单机配置迈向 PCIe 5.0/6.0 SSD 阵列与多卡互联，[[GPipeANN-ATC26]] 的 CPU SPDK 中继、[[ShaperIO-ATC26]] 写路径的单一提交线程（为维持 LBA 顺序）及尚未实测的跨 GPU 同盘转发开销，以及 [[DiGiT-ATC26]] 在超过 2 块 SSD 时撞上的单卡 PCIe 入口带宽天花板（§5.5.1），均暴露出单点控制面或互联拓扑的扩展局限。[[PipelinedSharding-MLSys26]] 则把这条曲线压到端侧：PCIe gen3 换到 gen5 时 TTFT 加速比从 1.2× 升到 2.4×，而 TPS 只变 4–6%，说明「拷贝主导」与「计算主导」的切换点会随总线代际整体移动。
3. **跨异构层次的自适应资源让渡与崩溃一致性**：[[ShaperIO-ATC26]] 中 `RWCache` 与 `Victim Buffer` 采用静态 1:1 切分，在纯读负载下会造成一半高速显存闲置，且异步延迟写回缺少断电/异常退出时的崩溃持久化语义；如何将静态缓存切分、动态 $Q_{num}$ 调节、以及跨 GPU HBM / 主机 DRAM / CXL / NVMe SSD 的多维资源统一纳入动态代价优化器（如与 [[UBASE-ATC26]] 的混合查询代价模型或 [[HeadFlow-ATC26]] 式的暴露代价模型结合），仍有待系统性突破。[[ProTrain-MLSys26]] 的自动搜索提供了一个可参照的形态（代价模型 + 内存感知 profiler），但它的消融同时暴露了乐观估计的风险：PCIe 3.0 的 15.8 GB/s 被参数预取吃满后，换出激活根本没有重叠窗口。
4. **跨节点重叠与 CPU 核争抢尚未验证**：[[Syncopate-OSDI26]] 只在单节点 8×H100 NVLink 域内，[[UCCL-Tran-OSDI26]] 对 MoE all-to-all 只用 trace 仿真，而真实 EP 通信是 **7 KB** 级小消息；[[CoPilotIO-OSDI26]]、[[UEP-OSDI26]] 与 [[UCCL-Tran-OSDI26]] 都依赖 2–8 个独占 CPU 核，CPU 超卖时重叠收益会先被争抢吃掉。推理侧的同类预算叫 SM：[[TokenWeave-MLSys26]] 只需 2–8 个 SM，[[FreeScale-MLSys26]] 干脆把通信移出 SM，[[ParallelKittens-MLSys26]] 则把 inter-SM 与 intra-SM 调度交给开发者——**「通信/搬运用谁的执行资源」已经取代「用不用 GPU 直连」成为新的设计变量**，而它与 CPU 核预算的关系仍无人系统测量。
