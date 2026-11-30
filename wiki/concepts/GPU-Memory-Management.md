---
type: concept
title: GPU 显存管理与共享
aliases: ["GPU Memory Management", "CUDA VMM", "GPU Sharing"]
tags: [gpu-memory-management, cuda-vmm, gpu-sharing, uvm, activation-offloading, memory-deduplication, mps, confidential-gpu]
updated: 2026-11-30
---

# GPU 显存管理与共享 (GPU-Memory-Management)

**GPU 显存管理与共享（GPU Memory Management & Sharing）**涵盖围绕 GPU 高带宽显存（HBM）的虚拟化映射、跨存储层级卸载与重算调度、多租户物理页复用与去重、并发容错状态追踪，以及空间共享（Spatial Sharing）下的算力、频点与异构硬件单元协同治理。

随着大模型向百万级长上下文训练、高性价比消费级多卡微调、多模型混部 Serverless 推理、机密 GPU 计算（Confidential Computing）与多模态视频服务演进，传统的**应用层孤立 `cudaMalloc` 静态预留、粗粒度整层卸载以及硬件默认独占调度**已全面触及瓶颈。来自 ATC 2026 的六篇系统工作——[[HeadFlow-ATC26]]、[[gKSM-ATC26]]、[[FLASH-ATC26]]、[[RoundPipe-ATC26]]、[[Festina-ATC26]] 与 [[FlashCodec-ATC26]]——共同勾勒出 GPU 显存与共享管理向**驱动层透明虚拟化、语义感知异步分层、以及多维资源协同控制**演进的技术图景。OSDI 2026 的三篇则把矛头指向更底层的一处共同病灶：**控制面仍完整地留在 CPU 上**——[[MoonBright-OSDI26]] 指出 `cudaMalloc` 的 1 ms 里有 80%–99% 花在 CPU 串行构建并下发页表，[[Nixie-OSDI26]] 指出 UVM 的 fault 驱动路径先驱逐再取回、双向带宽永不重叠，[[CoPilotIO-OSDI26]] 指出 GPU 自行轮询 I/O 完成会同时吃掉 warp、SM 与显存通道。三者共同把“显存管理”重述为**把控制权与关键路径从 CPU/驱动侧迁移到更合适的执行体**的问题。

---

## 问题空间：传统显存分配与共享模式的六重瓶颈

1. **长上下文训练中的注意力激活驻留危机**（[[HeadFlow-ATC26]] §1–§2）：即便启用 FlashAttention，反向传播仍需保存 $Q/K/V$、归一化中间量与连接输出等状态。单卡训练仅 0.6B 参数的 Qwen3-0.6B 在 14K 上下文下峰值显存即达 75.51 GiB，2K 视频生成（Wan2.1-1.3B）达 76.85 GiB。序列并行（Ulysses SP / RingAttention CP）将高延迟集合通信拉入注意力关键路径（4B 模型 24K 上下文吞吐下降 26.9%–42.3%），而框架级粗粒度整层卸载则产生突发带宽拥塞并延长瞬态显存驻留。
2. **消费级 GPU 的容量墙与 PCIe 带宽剪刀差**（[[RoundPipe-ATC26]] §1–§2）：消费级 GPU（如 24 GB RTX 4090）性价比极高，但 8B 模型仅混合精度 Adam 状态就需 128 GB、单条 16K 序列激活达 68 GB；同时其 PCIe 带宽不足 NVLink 的 20%。数据并行卸载（如 ZeRO-Offload）在集合通信上耗费高达 70% 时间，而传统流水线并行受限于物理权重绑定与阶段数整数倍约束（$S = vN$），在 Llama-3.1-8B 上产生高达 30% 的流水线气泡。
3. **Serverless 多模型混部的海量物理显存冗余与频率冲突**（[[gKSM-ATC26]] §2、[[Festina-ATC26]] §2）：在 Serverless LLM 推理中，权重常驻 HBM 导致集群存在约 50%–70% 的跨实例重复显存（trace 显示积累达 2000 GB）；上层调度器无法跨推理框架（如 `vLLM` 与 `SGLang`）或对仅共享 15.2%–81.6% 权重的微调衍生模型去重。另一方面，共置模型共享**单一设备级全局频点**，高频偏好负载会绑架低频偏好负载导致 10%–16% 额外能耗浪费，而单纯依赖硬件默认高频或静态 SM 划分既浪费 24%–52% 以上的延迟裕量，又在突发负载下造成资源碎片。
4. **机密 GPU 检查点中的加密路径惩罚与粗粒度脏追踪**（[[FLASH-ATC26]] §4）：在 Intel TDX + H100 CC 模式下，PCIe 总线数据须经 GPU Copy Engine AES-GCM 加密并通过非受保护 bounce buffer 传输，导致 D2H/H2D 带宽从 40.81 / 40.88 GB/s 暴跌至 7.37 / 7.31 GB/s（5.5× 惩罚），全量 80 GB 停顿达 10.9 s。同时，GPU 缺乏硬件脏位，缓冲区级追踪导致并发窗口内几乎全量变脏（2.8 GB/s 虚高脏速率），而 PTX 静态分析追踪易在动态内核处退化且增量检查点停顿随间隔逼近全量拷贝。
5. **多模态共置推理下的非算力硬件隐性争用**（[[FlashCodec-ATC26]] §2.4、§3.1）：即便使用独立的 NVDEC 硬件视频解码器，帧映射（`cuvidMap`）与后处理仍需消耗 GPU SM 与显存带宽。与 MLLM 推理共置在同一 GPU 时（无论是否启用 MPS），推理本身几乎不受影响，但视频解码延迟激增 **2.4×–3.1×**；同时，同卡多 NVDEC 受驱动临界区保护必须严格串行初始化，在多卡高并发下反而不如少卡平台。

6. **控制面留在 CPU 侧的固定税**（[[MoonBright-OSDI26]] §1–§2、[[Nixie-OSDI26]] §2.2、[[CoPilotIO-OSDI26]] §3）：B200 级 GPU 上许多 kernel 只需几微秒，但一次 128 MB 的 `cudaMalloc` 约 1 ms，其中页表构建与传输占 **80%–99%**——上千条叶子 PTE 的编码本是完全数据并行的活，却被驱动的顺序循环串行化；CUDA/HIP VMM 虽能任意重映射，但每次 `cuMemMap`/`cuMemSetAccess` 都要走 host 驱动 + 保守全局 TLB flush，映射延迟比 kernel 执行高约三个数量级。UVM 侧则相反地把控制权交给 fault：两个 24 GB 模型在 32 GB GPU 上轮转时每步前向至少搬 16 GB，即使 PCIe 5.0 ×16（64 GB/s）也需约 250 ms，而无迁移的前向仅 20–75 ms（**4–12×** 劣化），且 UVM 每个常驻页都要配一块不可交换、不可压缩的 pinned 背存。I/O 侧同理：GPU 中心路径（BaM/AGILE）把 SM 变成 I/O 控制器，三层 stall 分别达 **1.87× / 1.71× / 带宽 −50.6%**。

---

## 核心机制与技术分类谱系

围绕上述痛点，六项工作分别在**驱动层虚拟内存原语、跨层级显存—算力调度、以及空间共享与竞争治理**三个维度构建了系统级机制：

### 1. 基于 CUDA VMM 与 UVM 的驱动层显存虚拟化

传统 CUDA 应用将虚拟地址与物理页框强绑定，使得底层运行时既无法透明共享物理页，也难以精细追踪写脏与回收碎片。以下系统在驱动与运行时边界重构了显存语义：

- **CUDA VMM 阶段工作区租约（[[HeadFlow-ATC26]] §7.4）**：针对 PyTorch 缓存分配器在长上下文训练中保留短生命周期临时缓冲区（投影输出、加载目标区、重算缓冲）导致的显存滞留与碎片，HeadFlow 在每个执行阶段内提供单一的基于 **CUDA Virtual Memory Management（VMM）** 的字节工作区租约（workspace lease），并在阶段结束时统一回收，使瞬态工作区与长生命周期激活彻底解耦。
- **CUDA VMM 2 MB 物理去重与跨特权级 COW（[[gKSM-ATC26]] §3）**：利用 `cuMemCreate` / `cuMemMap` / `cuMemSetAccess` 的 2 MB 粒度虚拟—物理映射解耦特性，gKSM 在 CUDA 驱动层构建了透明去重框架：
  - *零拷贝权重入驻*：拦截 `cudaMemcpy()` / `cuMemcpyHtoD`，直接在 CPU 侧对主机内存中的模型权重计算 `xxHash3` 并逐字节校验；命中全局表后直接将虚拟地址重映射至 GPU 已有物理句柄并释放新分配物理页，消除加载期 PCIe 传输与显存尖峰。
  - *CPU–GPU 协同哈希与稳定页扫描*：将批量 `xxHash3` 卸载至 GPU CUDA kernel（A100 上达 167.70 GB/s，较 CPU 提升 16.9×），对连续 $N$ 次扫描哈希不变的 KV Cache 与运行时页才纳入 2 MB 共享，避免频繁写入触发抖动。
  - *轻量内核钩子 + 用户态 COW*：将共享页设为只读，在开源 UVM replayable fault 路径插入轻量钩子把缺页描述符写入字符设备等待队列；用户态 COW 线程批量读取并分配私有 2 MB 物理页拷贝数据后调用 `cuMemMap()` 恢复写权限。
- **UVM 写错误驱动的 2 MB 脏页追踪与静态剔除（[[FLASH-ATC26]] §5.3–§5.4）**：为避免修改推理框架源码或依赖脆弱的 PTX 静态分析，FLASH 通过 `LD_PRELOAD` 将 `cudaMalloc` 替换为 `cudaMallocManaged` 并立即 `cudaMemPrefetchAsync` 驻留 HBM（实现约 1 ms 波动内的零常规开销），从而接管 UVM 页权限控制：
  - *主动升级抑制缺页放大*：检查点启动时将受管页设为只读（RO）并开启并发拷贝，内核写入触发写错误时由驱动记入脏位图并恢复 RW。由于原生 UVM 需 512 个连续 4 KB 页缺页才合并，FLASH 在某 2 MB 区域首次发生 4 KB 写错误时**主动升级为单个 2 MB 页错误**（往返延迟约 25 µs），虽引入约 1.9× 过标记但高度契合 [[vLLM]] [[PagedAttention]] 连续块特征，使脏速率相对缓冲区级追踪降低 3.6×。
  - *静态分配分类与混合密钥直存*：推理中永不写入的模型权重在首次捕获后保持 RO 权限且后续检查点全量跳过（仅意外写入才晋升动态页）；同时直接从 bounce buffer 提取已由 GPU Copy Engine 加密的 $K_{D2H}$ 密文与 IV/认证标签落盘，省去热路径二次加解密，经多区域聚合 IOCTL 将有效 D2H 带宽提升至 8.9 GB/s。

### 2. 跨存储层级显存扩展与“卸载 vs. 重算”调度

当单卡 HBM 容量无法容纳训练或长上下文状态时，系统必须在主机 DRAM、NVMe SSD 与 GPU 重计算之间进行精细权衡：

- **头组生命周期规划与暴露代价 ILP（[[HeadFlow-ATC26]] §3–§7）**：HeadFlow 洞察到长上下文下注意力耗时占比在 256K 时高达 93.5%–96.6%，且固定头组（head group）的激活体积随序列长度线性增长而计算时间呈平方增长（Qwen3-8B 单头组在 4K→256K 间 FlashAttention 耗时从 1.8 ms 增至 6148.0 ms，而 GPU–CPU 拷贝仅从 1.4 ms 增至 91.0 ms）。系统据此以语义化的**激活槽位（Activation Slots）**发出 `save`/`load`/`prefetch`/`recompute` 原语，由离线模板化二元 ILP 规划器在 `RECOMP`、`CPU`（锁页内存）、`GDS`（GPUDirect Storage 直连 NVMe）与 `TWO`（借助有界 CPU 暂存通道 Staging Lanes 完成 GPU–CPU–SSD 两段迁移）四种动作间求解，直接最小化**无法被计算窗口掩盖的关键路径暴露时间** $E_s(a)$。在 8×H20-96G 上首次实现 Mistral-24B 的 **1M 上下文**训练；在 4×A800 256K 训练 Qwen3-8B 时，单卡占用 67.2 GiB GPU / 94.5 GiB CPU / 216.75 GiB SSD，将 CPU 与 SSD 暴露停顿压低至 **0.62%** 与 **0.0007%**。
- **无状态工作池与重计算主导的流水线卸载（[[RoundPipe-ATC26]] §3–§4）**：面向多消费级 GPU（RTX 4090）微调，RoundPipe 基于主权重与阶段边界激活原本驻留主机 DRAM 的事实，彻底解除流水线阶段与物理 GPU 的权重绑定，将所有 GPU 抽象为**无状态执行工作池（Stateless Execution Worker Pool）**。由于实测在 4090 上重计算全部层内激活比从主机重载快 **2.37–5.75×**，系统默认采用全激活重计算，并通过 $O(L^3)$ 非对称阶段切分（前后向独立切分并在公共末尾阶段 $B_1$ 融合前反向，省去一次重计算）。针对低速 PCIe 4.0，为每卡配备 4 条独立传输流并使用 LPT 算法将大参数/梯度分块填充至微批次激活传输间隙，结合逐层模型一致性协议支撑 Staleness-1 异步更新，将模拟气泡降至 **4.5% 以下**，在 8× RTX 4090 上端到端吞吐超越基线 **1.48–2.16×**、最大序列长度扩展 **4.7–7.3×**。

### 3. 空间共享下的算力、频点与异构资源竞争治理

提升单卡显存利用率与混部密度，必然带来共享 GPU 内部多维硬件资源的显性与隐性竞争：

- **显存复用感知的实例聚集放置（[[gKSM-ATC26]] §3.5.3）**：由于本地 HBM 带宽（H100 约 3.35 TB/s）远高于跨卡互联，gKSM 将去重边界限定于单卡内部，并在集群调度器中显式将实例显存拆分为可共享与私有部分（$M_i = S_i + P_i$），优先将同家族/跨框架实例调度至增量显存成本 $\Delta M(i, g)$ 最小的 GPU，从而主动释放局部重叠潜力。在单卡混部 4 个 Llama3-8B vLLM 实例时，原生 vLLM 退化为 KV Cache CPU Offloading 导致吞吐跌半，gKSM 保持全卡驻留并取得 **2.05–2.15×** 吞吐，5 实例时仍稳定服务而不 OOM。
- **SM 划分与全局频点的能耗感知协同控制（[[Festina-ATC26]] §3）**：在基于 CUDA MPS（10% 粒度）的 Serverless 多模型空间共享下，Festina 首先离线构建 `(频率, SM%, 输入长度)` 三维查找表（LUT）并结合仅 5% 显存缓冲的响应长度预测。运行时，全局分发器优先将请求路由至当前频率与其 U 形能耗最优点最匹配的 GPU；本地调度器采用 **Slack Consumption Ratio** 统一评分与无队头阻塞（HOL）乱序组批（跳过队首因 SM/显存不足阻塞的大任务），每轮以 $O(|\mathcal{F}| \cdot N)$ 复杂度（约 0.1 ms）联合扫描最优 `(频率, SM 划分)` 组合；集群级则周期性以 **Energy Waste Ratio（EWR）** 驱动同频亲和替换与主动缩容，将 EWR 从 `Aegaeon` 的 5.18 降至 **0.71**（降幅超 85%），相对五种 SOTA 基线节省显著能耗并维持相近 SLO 达成率。
- **解耦 SM/带宽依赖与缓解驱动初始化争用（[[FlashCodec-ATC26]] §4.4–§4.5）**：针对共置 MLLM 推理对视频解码的 SM 与显存带宽抢占，FlashCodec 构建了三层缓冲协同：（1）建立按 6 项视频参数索引的**三级 NVDEC 缓存**，其中全等 **Reuse** 耗时仅 **0.8–1.3 ms**、**Reconfig** 耗时 **5.6–7.1 ms**（较 **Recreate** 的 43–51 ms 降低 5–6×），并结合跨卡轮询消除同卡多 NVDEC 串行初始化锁竞争；（2）实施**延迟映射（Lazy mapping）与管线解耦**，仅对采样目标帧调用 `cuvidMap` 拷贝至 `output_surfaces`（参考帧留在 `decode_surfaces` 原位复用），并将 NVDEC 硬件解码与依赖 SM 的映射异步重叠；（3）借助依赖隔离的 GOP 动态任务池，在 GPU 受共置推理干扰变慢时自动由 CPU 线程组抢占更多 H.264 GOP，将开启 MPS 时的共置解码慢化从基线的 1.63–3.01× 压缩至 **1.18×**（仅增 18%）。

---

### 4. 控制面下移：页表、调度与完成通知的归属重排

三篇 OSDI 工作分别把三类控制权从默认执行体上移走，共同手法是**把串行化点改成并行点、把同步点改成可延迟点**：

- **页表归属设备（[[MoonBright-OSDI26]]）**：把多级页表的物理页映射到连续虚拟区间 `VA(gPGT)`，让页表成为 GPU kernel 可直接读写的扁平数组；host 只提供物理帧列表，PTE 生成即退化为对独立页的数据并行写（128 MB 页表更新从毫秒级降到 **32 µs**）。真正消除 flush 的是 **Always-Fresh VA** 不变量——新装上的映射绝不复用可能被缓存过有效翻译的 VA，于是常见路径完全跳过 shootdown，把一次全局失效换成一次注定发生的冷 miss（A100 上多 956 cycles，保守 flush 却要 26.8 µs）。它还顺带解锁“免搬数据的碎片整理”：直接分配新的连续 VA 贴不连续物理页，零搬移零 flush。代价是安全边界——页表可写意味着恶意 kernel 能重写任意映射。
- **调度与内存放置联合决策（[[Nixie-OSDI26]]）**：消费级场景的合理抽象不是分页而是**时间复用**——任一时刻只有一个应用的 working set 完整驻留，从根上消除 demand paging 抖动，再用调度信息预取下一个应用，把切换变成一次全双工、多层级联的成批搬运。关键工程选择是 **planner/orchestrator 分离**：planner 预先算出各层最终状态，只驱逐“为容纳下一个应用所必需”的块，并为下行块预留 pinned 暂存窗口使上下行重叠。与 ATC 2026 路线相比，Nixie 主动放弃语义：不区分权重与 KV cache、不理解 prefill/decode，切换以整 chunk（≤128 MB）为单位，无法像 [[Prism-OSDI26]] 那样只重载即将运行的请求。
- **完成通知归属 CPU（[[CoPilotIO-OSDI26]]）**：SQ 留在 GPU（低延迟提交）、CQ 移到 pinned CPU 内存（zero-copy 轮询不进显存），先消掉 inter-SM stall；再用 `cuda::barrier` 让等待数据的 warp **挂起而非自旋**，由 CPU 侧 SPDK 式引擎触发 barrier，从而消掉 intra/inter-warp stall。小 I/O（<16 KB）所需 CPU 并行度超出可得核数，于是引入 CQ-pending 驱动的 co-polling：CPU 跟不上时由每 SM 一个休眠轮询 warp 接管，切换只改“新 CQE 插入哪个队列”。

## 横向对比与权衡矩阵

| 论文 | 管理与共享对象 | 核心底层机制 / 接口 | 关键粒度与延迟开销 | 关键量化收益 | 主要代价与适用边界 |
|---|---|---|---|---|---|
| [[HeadFlow-ATC26]] | 长上下文训练注意力激活与瞬态工作区 | 语义激活槽位 + 暴露代价 ILP + `TWO` 暂存通道 + **CUDA VMM** 工作区租约 | 头组（head group）粒度；256K 下 2–4 头一组额外开销仅 0.5%–2.0% | 8×H20 实现 24B **1M 上下文**；单卡 512K；CPU/SSD 暴露停顿仅 **0.62% / 0.0007%** | 强依赖注意力计算平方增长窗口与大容量主机 DRAM（94.5 GiB/卡）及本地 NVMe；离线静态计划对运行时 I/O 抖动敏感 |
| [[RoundPipe-ATC26]] | 多消费级 GPU 训练权重、激活与优化器状态 | 无状态工作池 + 全激活重计算 + $B_1$ 融合 + 4 流 LPT + 逐层一致性协议 | 层/阶段粒度（$O(L^3)$ 自动切分耗时 2.6–5.0 ms）；微批次传输重叠 | 8×4090 吞吐超基线 **1.48–2.16×**；序列长度扩 **4.7–7.3×**；模拟气泡 **< 4.5%** | 默认全激活重计算增加约 1/3 量级 FLOPs；刚性依赖约参数量 **20×** 的主机 DRAM（32B 峰值 752.3 GB）；多节点扩展尚未实测 |
| [[gKSM-ATC26]] | Serverless 推理权重、KV Cache 与运行时显存 | 驱动拦截 + CPU 零拷贝校验 + GPU `xxHash3` + **CUDA VMM** 重映射 + UVM 钩子 COW | **2 MB**（对齐 CUDA VMM 分配粒度）；COW 单页处理 565.44 µs、上限约 8300 events/s | 2/4 卡降显存 **59.0% / 59.8%**；单卡 4 实例避免卸载吞吐达 **2.05–2.15×** | 限单卡内去重，依赖 2 MB 对齐连续权重；6–8 并发 COW 触及队列锁瓶颈；存在跨实例共享侧信道约束 |
| [[FLASH-ATC26]] | 机密 GPU（TDX + H100 CC）推理并发检查点显存 | `LD_PRELOAD` 替换 `cudaMallocManaged` + **UVM** RO/RW 写错误追踪 + 混合密钥密文直存 | **2 MB**（首次 4 KB 写错误主动升级，约 25 µs/次，过标记约 1.9×） | stop-and-copy 平均 **1.2 s**（较 PhOS/GCR 降 **9.4× / 7.8×**）；有效 D2H 带宽 **8.9 GB/s** | 依赖 bounce buffer 机制（Trusted I/O 普及后混合密钥失效）；小模型高 RPS 缺“计算缓冲”时暴露追踪延迟；仅单卡评估 |
| [[Festina-ATC26]] | 共享 GPU 多模型实例的 SM、频点与显存容量 | **CUDA MPS**（10% 步长）+ `pyNVML` 调频 + 3D LUT + Slack 乱序批调度 + EWR 整合 | 请求/步调度粒度（联合扫描约 **0.1 ms**）；5% 显存预测安全缓冲 | EWR 降超 **85%**（降至 0.71）；相对五基线省显著能耗（比最高达 1.56×），SLO 逼近或反超 | 依赖单卡多模型共置（3B–14B）；MPS 不隔离 HBM 带宽与 L2 Cache，存在 1%–2% PD 混部干扰；在线活跃 KV 迁移未闭合 |
| [[FlashCodec-ATC26]] | 共置 MLLM 推理下的 NVDEC、SM 与显存带宽 | 三级 NVDEC 缓存 + **延迟 `cuvidMap`** 与管线解耦 + GOP 跨 CPU/GPU 动态拉取 | **GOP** 粒度；Reuse **0.8–1.3 ms**、Reconfig **5.6–7.1 ms**（相比 Recreate 43–51 ms） | 开启 MPS 共置解码慢化降至 **1.18×**；单视频提速高达 **25.7×**；端到端 P99 TTFT 降 **4.9–7.7×** | 依赖稀疏采样（1 FPS）以发挥延迟映射红利；假设封闭 GOP 与静态 H.264/H.265 二分亲和策略 |
| [[MoonBright-OSDI26]] | 显存分配器与页表：权威页表驻留设备、由设备写 | `gPGT` 线性化页表视图 + 五个可组合原语（`alloc_va`/`alloc_pfn`/`pgt_create`/`pte_pop`/`tlb_flush`） | 2 MB 页；VA 按 32 MB 对齐 | Always-Fresh VA + 设备侧 kernel 并行写 PTE + 延迟 TLB 一致性 | 2 GB 映射 36 ms → **14 µs**（4 卡 12,700×）；Memory Efficiency 57.6%→97.7%；前缀缓存 TTFT 低 **8.2×** |
| [[Nixie-OSDI26]] | 消费级 GPU 时间复用（UVM/nvshare 的替代） | 100 ms 无 CUDA API 即判空闲；MLFQ 式优先级推断（8 s / 4 s） | chunk（≤128 MB）/ block（2 MB） | 同一时刻只驻留一个应用的 working set + planner/orchestrator 分离的双向成批搬运 + 层级唯一副本（无 pinned 背存） | TTFT 降 **29.7%–82.3%**；双向带宽约 UVM 的 **2×**；pinned 内存仅 UVM 的 **33.2%–40.2%** |
| [[CoPilotIO-OSDI26]] | GPU I/O 通路：SQ 在 GPU、CQ 在 CPU | 每 CQ 的 pending entry 数（双阈值迟滞） | 每个 SM 一个可休眠轮询 warp | `cuda::barrier` 让等待 warp 挂起 + barrier-table 经 zero-copy 写 CPU 内存 + CPU/GPU co-polling | I/O 引发 stall 最多降 **55.5%**；压满 PCIe 只需 **24 SM**（BaM/AGILE 需 >72）；MoE 1.44×、DLRM 1.85× |

---

## 演进趋势、共识与路线张力

### 核心共识（Agreements）

1. **驱动层与虚拟内存原语成为透明系统创新的主战场**：不再要求上层修改模型或推理引擎源码，而是通过拦截 CUDA 分配/拷贝接口（[[gKSM-ATC26]]、[[FLASH-ATC26]]）或利用 CUDA VMM 租约（[[HeadFlow-ATC26]]）和 NVDEC 参数缓存（[[FlashCodec-ATC26]]），直接将物理显存映射、页权限控制与硬件单元复用下沉到驱动/运行时边界。
2. **2 MB 成为显存管理的架构甜点粒度**：无论是 [[gKSM-ATC26]] 的 VMM 物理页去重，还是 [[FLASH-ATC26]] 在 UVM 写错误路径的主动页升级，均不约而同地收敛到 **2 MB**。它既天然匹配 LLM 大张量与 [[PagedAttention]] 连续块分配特性，又将元数据表开销与缺页风暴摊薄至可接受水平（数十至数百微秒量级）。
3. **以计算掩盖搬运、以阶段解耦消除阻塞**：所有涉及跨 PCIe/NVMe 或跨硬件模块协作的系统都采用细粒度异步重叠——[[HeadFlow-ATC26]] 的 `waiter` 延迟等待与提前 `prefetch`、[[RoundPipe-ATC26]] 的 4 流 LPT 填隙、[[FLASH-ATC26]] 的生产者—消费者环形异步落盘、以及 [[FlashCodec-ATC26]] 将纯硬件解码与 SM 相关的 `cuvidMap` 解耦重叠，本质都是将同步停顿转化为并发流中的隐藏窗口。

4. **控制面数据面化，而不是继续加厚抽象层**：ATC 2026 的六篇在“驱动/运行时层拦截与重映射”上收敛（CUDA VMM 租约、`cuMemMap` 去重、UVM 写错误追踪）；OSDI 2026 的三篇则把控制面本身搬走——页表交给设备写（[[MoonBright-OSDI26]]）、调度与放置合并决策（[[Nixie-OSDI26]]）、完成通知交给 CPU 而发起权留给 GPU（[[CoPilotIO-OSDI26]]）。三者都在减少 CPU 在关键路径上的串行决策次数，而非给 CPU 更多信息。

### 路线分化与内部张力（Trade-offs & Tensions）

1. **激活重计算 vs. 异构分层卸载的算力—带宽反转**：[[RoundPipe-ATC26]] 与 [[HeadFlow-ATC26]] 在训练显存管理上走向看似相反却互补的端点——[[RoundPipe-ATC26]] 在 24 GB RTX 4090 上用全激活重计算替代主机重载（快 2.37–5.75×），仅通过 $B_1$ 融合省去一次重算；而 [[HeadFlow-ATC26]] 在长上下文训练中将注意力激活（QKV、连接输出）优先卸载至 CPU 锁页内存与 GDS/TWO，仅重算廉价的 RMSNorm 等小状态。这一分歧源于**工作负载的算术强度缩放规律**：常规长度微调中线性层与短注意力重算仍廉价而 PCIe 重载昂贵；而在数十万至百万上下文下，注意力重算呈平方级爆炸，反过来为异步卸载提供了充裕的掩盖窗口。
2. **粗粒度页合并的“开销摊薄 vs. 放大/锁竞争”张力**：2 MB 粒度虽好，但 [[FLASH-ATC26]] 指出主动 2 MB 升级会引入约 1.9× 脏数据过标记，且在高并发、小参数模型（如 Llama-1B @ 30 RPS）缺乏“计算缓冲”时，25 µs 缺页与 TLB 失效仍会推高 TTFT；而 [[gKSM-ATC26]] 的 2 MB 共享则通过“稳定页连续 $N$ 次哈希不变”来规避 COW 抖动，代价是无法即时去重高频更新的活跃 KV 状态，且高并发写入下仍会遭遇约 8300 events/s 的缺页队列锁上限。
3. **空间共享下的显性隔离 vs. 隐性通道竞争**：[[Festina-ATC26]] 与 [[FlashCodec-ATC26]] 均运行于 NVIDIA MPS 空间共享之上，但揭示了其不完备性：MPS 仅按比例隔离 SM 计算单元，却对 **HBM 带宽、L2 Cache 与设备级全局时钟域**缺乏硬件强隔离。[[Festina-ATC26]] 被迫在调度层应对 PD 混部访存干扰及单一设备频点冲突；[[FlashCodec-ATC26]] 则进一步表明，若不从管线内部削减 `cuvidMap` 的 SM/带宽开销并引入 CPU 动态分流，即便拥有独立解码硬件也会在共享 GPU 上遭受最高 3.1× 的慢化。
4. **离线静态画像规划 vs. 在线自适应调度**：[[HeadFlow-ATC26]]（模板化 ILP）与 [[Festina-ATC26]]（三维 LUT）以离线一次剖析换取极低在线决策开销（零决策或 0.1 ms 扫描），但在存储带宽波动或多模型复杂共置干扰下缺乏即时纠偏弹性；[[RoundPipe-ATC26]] 采用前若干轮在线逐层画像与 $O(L^3)$ 毫秒级切分，[[FlashCodec-ATC26]] 则干脆摒弃静态切分，利用无预分配的动态 GOP 任务池自动吸收共置推理导致的 GPU 降速。

---

5. **透明性 vs 语义：省实现复杂度还是省带宽**：[[Nixie-OSDI26]] 为全透明而不利用“权重不可变、无需回写”的语义，在所有无需回写的场景仍付一半双向搬运成本（§8）；[[CoPilotIO-OSDI26]] 相反地为省 GPU 算力牺牲“绕过 CPU”的纯粹性（需借 4–8 个专用核并 `isolcpus` 隔离）；[[MoonBright-OSDI26]] 用“把页表暴露给设备”换低延迟，代价是 TCB 与多租户可部署性。三者把代价放在不同位置，说明 GPU 栈尚无“既保语义、又不侵入且多租户安全”的统一原语。

## 开放挑战

1. **全硬件资源的正交强隔离与统一 QoS 抽象**：当前 GPU 空间共享缺乏对 HBM 带宽、L2 Cache、Copy Engine、NVDEC 与独立频点/电压域（如未来 HBM 动态调频，[[Festina-ATC26]] 估计可再省 16% 静态功耗）的细粒度硬件分区接口，如何在多租户混部下消除跨子系统隐性干扰仍是关键缺口。
2. **多卡互联与下一代机密计算（Trusted I/O）下的统一内存语义**：[[gKSM-ATC26]] 目前仅限单卡去重且面临跨卡张量并行（TP > 1）及异构量化布局下的 2 MB 对齐失效问题；[[FLASH-ATC26]] 指出多卡 NVLink 对等写入会绕过目标卡 GMMU 从而破坏 UVM 脏追踪，同时新一代 Blackwell TEE-I/O 等平台取消主机侧 bounce buffer 后，加密检查点数据面与零修改恢复机制（含控制流/框架状态）亟需重新设计。
3. **安全边界与多租户资源复用的矛盾**：[[gKSM-ATC26]] 的物理页去重在跨租户场景下存在写时延/去重探测侧信道隐患，将共享严格限制在同租户可信域会显著压缩复用密度；[[FLASH-ATC26]] 的增量检查点分布亦会暴露粗粒度静/动态工作集特征，同时驱动 IOCTL 扩展了 CVM 的 TCB；[[MoonBright-OSDI26]] 的可写页表与 [[Nixie-OSDI26]] 的共享 pinned 区同样只在单租户下成立。
4. **异构海量主机内存池与运行时动态适应**：[[HeadFlow-ATC26]] 与 [[RoundPipe-ATC26]] 均以数百 GB 主机 DRAM（及高速本地 NVMe）换取昂贵 HBM 容量，未来需要面向 CXL 内存池与共享网络存储的带宽感知动态重规划机制，以抵御多租户存储抖动而不必中止任务重新画像。
