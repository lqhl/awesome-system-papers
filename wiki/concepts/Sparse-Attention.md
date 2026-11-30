---
type: concept
title: 稀疏注意力与高效注意力
aliases: ["Sparse Attention", "Block-Sparse Attention", "Linear Attention"]
tags: [sparse-attention, linear-attention, hybrid-attention, long-context, kv-cache, llm-serving, native-sparse-attention, prefetching]
updated: 2026-11-30
---

# 稀疏注意力与高效注意力 (Sparse-Attention)

## 概念定义与问题空间

**稀疏注意力与高效注意力（Sparse Attention & Efficient Attention）** 旨在打破标准全注意力（Full Attention）在长上下文大模型推理与服务中的二次方计算复杂度与线性膨胀状态瓶颈，使系统能够高效支撑 128K 至 1M+ token 的上下文窗口与高并发生成。

在现代长上下文 LLM 推理管线中，全注意力机制在 **Prefill** 与 **Decode** 两个阶段面临截然不同但同样严峻的系统瓶颈：

1. **Prefill 阶段的计算与位置复用瓶颈**：在 64K、128K 与 512K 上下文下，复杂度为 $O(N^2)$ 的注意力计算在执行时间中占比分别高达 **65.9%、78.9% 与 93.7%**（[[SptcAttn-ATC26]] §1）。即便采用启发式几何稀疏（如 Vertical-Slash 或 Sliding-Window）跳过非关键区域，元素级稀疏模式与 GPU 块级（$T \times T$）调度之间的**粒度失配**仍会导致边界块内约一半甚至更多计算属于冗余（[[SptcAttn-ATC26]] §1、图 1）。另一方面，面向 RAG 与智能体的混合注意力模型虽将 75% 以上的层替换为线性注意力（Linear Attention）以压缩状态，却丧失了按 token 轴拼接与局部重算 KV Cache 的句柄，导致长上下文位置无关复用与冷启动 Prefill（100K token 在 8×H20 TP-8 下仍需 17.74 s）成为新的 TTFT 瓶颈（[[HYPIC-ATC26]] §2–§3）。
2. **Decode 阶段的 KVCache 容量与多级存储带宽瓶颈**：自回归解码呈显著的访存受限特征，KVCache 体积按 $O(L \times S \times d)$ 膨胀——例如 Qwen2.5-14B-Instruct-1M 在 512K 上下文下产生 93.75 GB KVCache（为模型权重 3.3 倍，[[DittoCache-ATC26]] §1），而 GPT-3 326 GB 模型在 512K 序列下可达 2.25 TB（[[Octopus-ATC26]] §2.1）。当历史 KVCache 被卸载至主机 DRAM 甚至多块 NVMe SSD 并结合 top-$k$ 稀疏注意力按需检索时，系统会集中暴露三类结构性低效：
   - **CPU 中心编排阻塞 GPU**：传统卸载系统由 CPU 管理块元数据或独立执行 CPU 侧稀疏分支，引发高达 34.4% 的缓存管理延迟、CUDA Graph 碎片化（launch bubble 占 9.9%–64.6%）或导致 GPU 空闲率高达 60%–90%（[[DittoCache-ATC26]] §3；[[Mosaic-ATC26]] §2.3）。
   - **检索粒度与存储/传输粒度冲突**：token 级精确检索会放大离散 PCIe DMA 开销与单盘 SSD 读放大；而简单合并为固定块（block）粒度管理或近似打分虽提升有效带宽，却夹带无关 token 损害精度（如 FreeKV 块大小增至 128 token 时 RepoBench-P 精度由 39.56 骤降至 17.16，[[DittoCache-ATC26]] §3.4）或迫使检索头随块大小对数级增加预算（[[Mosaic-ATC26]] §3.2）。
   - **I/O 链路失配**：单块 NVMe SSD 仅通过 PCIe×4 连接，若稀疏读取缺乏并发条带化与负载均衡，SSD 带宽将直接卡在解码关键路径上（[[Octopus-ATC26]] §2.2、§3.2）。

围绕上述矛盾，ATC 2026 的五篇系统研究分别从**硬件稀疏指令映射**、**GPU 中心双粒度缓存**、**CPU–GPU 协同预算调度**、**多 SSD 共激活并行卸载**与**混合线性注意力代数状态组合**五个正交切面给出了系统级解法。这五篇共享一个共同前提：**模型是稠密全注意力，稀疏性由系统在运行时"外部选择"**——因此代价表现为精度预算、元数据开销与检索/传输粒度失配。

OSDI 2026 引入第三种范式：**原生稀疏注意力（Native Sparse Attention）**。DeepSeek-V3.2 的 DSA 在训练阶段就嵌入稀疏模式（轻量 indexer，$H_{index}=64$、$d_{index}=128$，$q^I/k^I$ 用 FP8，每 query token 选 top-$k$、$k=2048$ 做稀疏 MLA），把注意力从 $O(L^2)$ 降到 $O(Lk)$ 且**不损失精度**。[[ECHO-OSDI26]] 是第一个把它当作**服务系统**问题完整处理的论文，随之而来的结论相当反直觉：稀疏性消除了 ATC 五篇工作的精度顾虑，却**没有消除 KV 容量压力，甚至抬高了它**（详见 §6 与"共识与张力"第 4 条）。

---

## 核心机制与技术分类

### 1. 面向 Prefill 的结构化硬件原语映射：[[SptcAttn-ATC26]]

针对长上下文动态/静态对角条纹稀疏注意力（如 MInference 的 Vertical-Slash 与 Sliding-Window Attention）中「元素级斜线模式 vs. GPU $T \times T$ 稠密块执行」的粒度失配，[[SptcAttn-ATC26]] 提出不丢弃任何被选分数的**无损几何变换 + 融合核函数方案**：

- **确定性列置换与 1:2/2:4 无损映射（§3.1）**：利用边缘重叠块中有效元素构成规则**局部带状矩阵**的几何特征，将带宽为 $B$ 的条纹嵌入 $B \times 2B$（块对选择中对齐为 $T \times 2T$）区域，通过静态奇偶列交换 $C_i \leftrightarrow C_{i+B-1}$（$\forall i \le B, i \equiv 0 \pmod 2$）将块内天然存在的 50% 冗余空白转化为严格 **1:2 结构化稀疏**（同时兼容 TF32 1:2 与 FP16/BF16 2:4 硬件约束）。
- **在线块对切分与边界虚拟块（§3.2）**：针对真实条纹宽度不一的场景，在窄条纹（$B < T$）维持 tile 填充；对宽条纹（$B > T$）拆分为**内部全覆盖稠密块**与**两端互补的边界稀疏对**，消除共享块 $QK^T$ 重复计算；序列越界边缘则以偏移 `-T` 的虚拟块补齐并将对应分数在 softmax 前置为 $-\infty$。
- **FlashAttention 零通信寄存器桥接（§3.3）**：将 `mma` 计算得到的稀疏概率作为 LHS 送入 NVIDIA Sparse Tensor Core（`mma.sp`）加速 $PV$。通过线程内逻辑重解释直接拼合 4 元素压缩组，避免 `__shfl` 通信或共享内存写回；将 $V$ 矩阵的行置换吸收至 `ldmatrix` 共享内存加载地址偏移中，并利用静态布局特性离线预计算 `mma.sp` 2-bit 元数据查找表以消除 warp 分支发散。

### 2. 检索与缓存解耦的 GPU 中心稀疏解码：[[DittoCache-ATC26]]

针对 top-$k$ 稀疏注意力（与 HATA 或可训练 DeepSeek Lightning Indexer 正交）在 DRAM 卸载场景下因 CPU 编排引发的四重耦合权衡，[[DittoCache-ATC26]] 将控制面与同步面迁回 GPU，并实施**检索粒度与缓存粒度解耦**：

- **CPU Token 级索引 + GPU KV-Head 级 QSAC 缓存（§4.2）**：CPU 主存保持精确 token 粒度存储与检索，彻底消除块近似精度损失；GPU 侧可替换缓存则以 KV-head 为粒度复用整组 top-$k$ 结果。利用自回归解码相邻步查询方向缓变特性，**QSAC** 为每个头保存上次 miss 检索的查询向量 $q_c^i$，每步以 $\text{CosSim}(q_t^i, q_c^i) > \tau_i$ 判定复用（命中时不刷新 $q_c^i$ 以防状态漂移），并维护 64-token 的 recent-KV buffer 保障新生成 token 必被覆盖。
- **头重要性感知角度阈值与常驻缓存（§4.3）**：将 Duo-Attention 扩展至 GQA query-head 粒度，在角度域按 $\theta_i = \lambda_i \theta^* + (1-\lambda_i)\pi$（$\lambda_i = s_i^p$）为高重要度头收紧阈值 $\tau_i$、为次要头放宽阈值提升命中率；同时按加权调和平均筛选复用难度 $D_i > 0$ 的高频 miss 头常驻 GPU HBM。
- **GDRCopy 零拷贝与单 CUDA Graph 整步捕获（§4.4–§4.5）**：利用第 $l-1$ 层隐状态预测第 $l$ 层查询发起跨层预取，并通过 GDRCopy 将 GPU 缓存槽位经 PCIe BAR MMIO 映射给多线程 CPU，以 posted PCIe writes 直接把离散 token 级 KV 写入连续 GPU 槽位（隐式完成布局重排并规避 `cudaMemcpyAsync` DMA 启动开销）；借助 UVA 内存中的双标志位（`Flag1`/`Flag2`）与单 SM 轻量 GPU 流内轮询核函数，将整个解码步完整捕获进单一 CUDA Graph。

### 3. 输出贡献感知与 CPU–GPU 协同块稀疏执行：[[Mosaic-ATC26]]

针对注意力分数筛选受 attention sink 与 Value 范数差异误导、以及固定将稀疏分支绑定 CPU 或 GPU 导致设备严重失衡的问题，[[Mosaic-ATC26]] 在训练无关块稀疏注意力（如 Quest 风格元数据）上提出联合优化：

- **面向输出贡献的头分化与粒度—预算线性模型（§3.1–§3.2、§5.2）**：实验证实即使保留 95% 注意力分数，仍有 25% 的头产生超 20% 输出误差，而投影前输出范数 $\|o_h\|_2$ 与最终贡献 $\|o_h W_h\|_2$ 的对数回归 $R^2$ 均值达 94.2%。Mosaic 以层内最大范数 $\max_{h'} \|o_{h'}\|_2$ 为统一分母标注偏差约束，识别可仅凭 GPU 常驻 sink+局部窗口（无需 CPU 检索）满足精度的 **streaming heads**；对 **retrieval heads** 则揭示其所需预算与块大小对数呈线性耦合 $bgt_h(blk) = bgt_{h,0} + k_h \log_2(blk)$，并训练仅 0.112M 参数的前馈网络基于 41 维特征在线预测 $(bgt_{h,0}, k_h, s_h)$。
- **GQA 组级联合访存优化（§5.3）**：GQA 组内共享块大小 $blk$ 而各检索头独立分配预算 $bgt_h(blk)$，通过访存代价模型 $T(blk) = 2 \cdot \frac{L_{\mathrm{cpu}}}{blk} + 2 \cdot L_{\mathrm{cpu}} \cdot \sum_{h=1}^G bgt_h(blk)$ 联合搜索使元数据与 KV 读取之和最小的 $blk^* \in \{16, 32, 64, 128\}$。
- **优先级驱动的 CPU–GPU 动态协同调度（§6–§7）**：跳过全 streaming head 的 GQA 组，将剩余组按估算成本 $T(blk)$ 降序排入全局优先级队列。CPU 工作线程（FBGEMM BF16 + AVX2）与 GPU 调度核心（通过 UVA 直读主机内存 + 定制 FlashDecoding）从同一队列原子抢占任务，大任务优先、小任务填缝，跨多卡亦共享统一队列消除静态分工倾斜。

### 4. 基于历史共激活的多 SSD 并行稀疏卸载：[[Octopus-ATC26]]

当长前缀扩展至 TB 级且呈现跨请求持久化特征（如 Cache-Augmented Generation、文档/视频多轮问答）时，KVCache 必须下沉至多块 NVMe SSD。[[Octopus-ATC26]] 揭示了稀疏激活在多盘 I/O 调度中的关键结构：

- **KVCache 共激活图聚类与可控选择性复制（§3.1、§5.1）**：稀疏检索中某些 KV 条目常作为固定组合共同激活，但单个高频条目可能同时参与超 20 个共激活组。Octopus 离线以续写 5% 前缀作为探针统计成对共激活概率 $P(e_i, e_j)$ 并定义距离 $1 - P(e_i, e_j)$，从高密度中心点（medoid）出发扩张建簇；因不互斥排除已覆条目，跨簇桥梁条目获得**可控的选择性复制**（在 Qwen3-M 128K 上仅增 13% SSD 空间），消除跨组读放大。
- **DRAM–SSD 两级分层与全局轮询放置（§5.2）**：DRAM（Tier 1）仅常驻三类数据——极轻量的簇 **medoid 索引及路由表**（1M 上下文仅占 0.412 GB、选择延迟 0.999 ms）、最近 256-token 局部窗口、以及按 SSD 寻址分摊性价比 $S(C_i)$ 排序的热点簇；SSD（Tier 2）以簇为单位维持全局指针 $p_{\mathrm{global}}$ 跨全部 NVMe 盘轮询条带化写入。
- **去重分桶调度与跨层流水线（§6）**：在线检索对激活簇求并集并减去 DRAM 命中集后，按副本度升序分桶，优先将多副本条目路由至当前待读任务最少的 SSD 桶，聚合为每盘单次 `io_uring` 批量读；新生成 token 在局部窗口观测共激活距离后动态追加至所属簇及下一轮询盘，并利用相邻层嵌入相似性在计算第 $L$ 层时异步预取第 $L+1$ 层条目至锁页内存。

### 5. 混合与线性注意力的位置无关状态组合：[[HYPIC-ATC26]]

当模型架构自身通过 **Linear Attention**（如 RetNet、GLA、DeltaNet、GDN、KDA 等，以 $S_i = T_i S_{i-1} + u_i$ 将 KV 压缩为固定大小的循环状态）替代 75% 以上的全注意力层时，[[HYPIC-ATC26]] 解决了混合架构下位置无关上下文缓存（PIC）的代数与结构难题：

- **转移算子二元组与常数时间组合律（§3.1、§4.2）**：针对仅累加零初态终点状态 $S_{C|0}$ 遗漏后缀衰减/擦除项导致的结构性误差 $\Delta = (\prod_{t \in C_2} T_t - I) S_{C_1|0}$（RetNet 快衰减头误差达 1.000），HYPIC 为每个片段缓存二元组 $(T_C, S_{C|0})$（通过 FLA 内核两次递推求得），利用 $S_{S C_1 \cdots C_n} = (\prod_{i=n}^1 T_{C_i}) S_S + \sum_{i=1}^n (\prod_{j=n}^{i+1} T_{C_j}) S_{C_i|0}$ 实现相对片段长度 $O(1)$ 的精确状态组合。该公式统一覆盖 **Scalar**（$T_C$ 仅 2 B）、**Diagonal**（256 B）与 **Dense 外积擦除**（32 KB）三大家族（在 Qwen3.5-35B-A3B 全部 30 层线性层单片段共占 31.4 MB，比 128K 下 10 层全注意力 KV 小 85 倍以上），并配套了因果 conv1d 尾部状态热身与标量层的零起点 RoPE 可交换重旋转。
- **全注意力层边界接缝窗口（§3.2、§4.3）**：混合架构线性层不保存逐 token 中间状态（保存代价高达全注意力 KV 的 64 倍），无法支持任意位置重算。HYPIC 实证跨段拼接偏差高度集中于片段开头的段内 attention sink，因此在构建与复用时跳过并仅在各中间片段开头在线前向重算固定 $w=8$ token 的**接缝窗口（Seam Window）**，同时顺带满足 $w \ge k-1$ 的 conv1d 热身条件。
- **片段并行冷启动加速（§3.3、§4.4）**：利用片段表示的自包含性，针对未命中长请求引入 Scatter–Combine 集群并行架构，按 LPT 策略将冷片段分发至多个空闲实例并发 prefill 后，经 NIXL 单边 GPUDirect RDMA 流水线回传 Combine Worker 完成状态组合。

---

### 6. 原生稀疏注意力的服务系统化：[[ECHO-OSDI26]]

当稀疏性由训练固化（DSA）而不是运行时选择时，系统的优化对象从"选得准不准"变成"**算得动不算得动、装得下装不下**"。[[ECHO-OSDI26]] 的两个观察都指向容量与执行形态：

- **稀疏降低计算但抬高容量门槛（§2.4，图 1–2）**：MoE 参数吃掉 60% 以上 HBM，MLA 的 KV 又**无法按 TP 切分、必须用 DP**，于是单 DP worker 只剩 511K/655K token；再扣掉 CUDA graph 元数据等开销，8×H20 上 SGLang（TP8+DP8）实测每 worker 仅 **380K token**——对 100K 请求只有 **3–4 个并发**。更关键的是**kernel 效率**：dense FlashMLA 在 batch=8 就能跑满 64K 上下文，稀疏 kernel 因访存不连续需要大得多的 batch，511K token 只够 8 个 64K 请求、利用率仅 **53%**。稀疏因此不是"更省资源"，而是"**需要更大的 batch 才能不浪费资源**"。
- **控制面与预取（§4–§5）**：indexer 的 K cache 必须常驻 GPU（每步全量扫描），MLA KV 在 host/GPU 双写、GPU 池只缓存被选中的 token（host 池 **1.8M token ≈ 1000 GB**）。元数据全部改成 GPU 上的**定长整型 tensor**（`GPUTokenFree` 位图、优先级、双向映射，约 $4N_H+13N_G$ 字节，$N_H$=2M/$N_G$=200K 时 **10 MB/层、全模型 610 MB**），使 allocate/free/recall 三者都能在 **graph 内并行执行**——`free` 会先把被 indexer 选中的槽位提优先级，且淘汰时无需回写（生成时已备份到 host）。预取侧把 top-$k$ 改写为 top-$p$（阈值由历史 index score 的 EMA 预测，$\alpha=0.5$），分数一越过阈值就预取；prefill 侧用单轮 8-bit radix 直方图做**近似 top-$k$**（保证选出量 $>k-S_{255-j}$），与该 chunk 的 TMA/GEMM 三级流水（warp specialization）重叠。

结果：最大吞吐相对 SGLang **2.15×**、相对 vLLM **4.1×**（GPU 池压到 200K/110K token 时 **3.10×/4.12×**）；卸载专属开销仅 **1.15 ms = 全层解码延迟的 0.28%**；代价是 ITL 增加 **2.7%–27.8%**（轻载最差）。但预取本身在命中率 0.97–0.99 时只贡献 **4%** 端到端——真正兑现收益的是 graph 化的控制面。

## 跨论文横向对比与演进张力

| 系统 | 阶段与存储层级 | 核心瓶颈 | 稀疏/高效范式与粒度 | 核心机制 | 关键量化收益 | 主要前提与适用边界 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| [[SptcAttn-ATC26\|SptcAttn]] | Prefill；GPU SRAM/Tensor Core | 元素级斜线与 $T \times T$ 块级执行粒度失配 | 几何块稀疏（对角条纹/SWA）；块内无损 1:2/2:4 | 奇偶列置换 + 宽条纹拆分/虚拟块 + 零通信寄存器桥接 `mma.sp` | 核函数相对 FA-2 平均 **6.30×**（比 MInference-CUTLASS 快 **1.07×**）；500K prefill 快 **6.58×** | 主要加速 $PV$ 与 softmax，$QK^T$ 仍稠密；仅适用 Prefill 与带状模式；强耦合 Ampere/Ada `mma.sp` |
| [[DittoCache-ATC26\|DittoCache]] | Decode；GPU HBM ↔ CPU DRAM | CPU 编排导致的管理开销、Launch Bubble 与块近似失真 | 动态 top-$k$ 稀疏；CPU token 检索 + GPU KV-head 复用 | QSAC 查询余弦复用 + 头重要性角度阈值 + GDRCopy 并发写 + 单步 CUDA Graph | 相对最优 offloading 快 **2.77×–2.87×**（Hopper）；非计算延迟降 **78.8%–87.3%**；独家跑通 1M 解码 | 强依赖相邻解码步查询缓变；需离线画像与 GDRCopy/UVA；下界仍受制于搭配的 top-$k$ 算法耗时 |
| [[Mosaic-ATC26\|Mosaic]] | Decode；GPU HBM ↔ CPU DRAM | 分数选头误判、动态预算失衡与异构调度 GPU 高空闲 | 块稀疏（Quest 风格）；GQA 组共享 $blk^*$ + 头级 $bgt_h$ | 输出贡献归一化 + 跳过 streaming head + $bgt_h$ 对数线性预测 + 跨设备优先级队列 | 相对 Quest(16, 0.05) TPOT 加速 **1.9×–3.7×**；单层 GPU 空闲缩减最高超 70%；保持 **99.6%** FULL 精度 | 离线标签生成需约 8 小时；不直接适用自带原生 token 索引器模型；128K 高压仍触及内存/PCIe 带宽上限 |
| [[Octopus-ATC26\|Octopus]] | Decode（CAG 长前缀）；DRAM ↔ 多 NVMe SSD | 单盘 PCIe×4 I/O 带宽受限与共激活重叠引起的读放大 | 共激活聚类稀疏（10% 稀疏）；簇内跨盘条带 + DRAM medoid 索引 | 共激活图聚类与选择性复制 + 跨盘轮询 + 副本均衡 `io_uring` 批量读 + 跨层流水线 | 8 盘聚合读带宽达 **37.67 GB/s**；1M 选择延迟降 **6.9×–12.2×**；吞吐超 RAID0 **1.22×** | 强依赖高复用前缀摊销平均 **12.15 分钟** 离线构图；面向高吞吐 CAG，128K P99 TPOT 达 **942.45 ms** |
| [[ECHO-OSDI26\|ECHO]] | Decode（长上下文服务）；GPU HBM ↔ host DRAM | 稀疏降低计算但不降 KV 体积；稀疏 kernel 低效需大 batch；每层 evict/recall 切断 graph | **原生稀疏（DSA）**：indexer top-$k$ + 稀疏 MLA | 定长整型元数据 + in-graph alloc/free/recall；top-$k$→top-$p$ 阈值预取；TMA/GEMM/prefetch 三级流水 | 吞吐相对 SGLang **2.15×**（池更小时 **4.12×**）；卸载开销仅 **0.28%** 解码延迟 | 仅 DSA/indexer 语义；prefill 建议关闭卸载；命中率高时预取收益仅 **4%**；610 MB 元数据占 HBM |
| [[HYPIC-ATC26\|HYPIC]] | Prefill（PIC 复用与冷启动）；GPU/RDMA 集群 | 混合架构线性层不可拼接且朴素状态相加引入结构误差 | 架构级线性注意力（75%+ 层）+ 少数全注意力层；片段级转移算子 | $(T_C, S_{C\|0})$ 常数时间组合律 + $w=8$ 接缝窗口 + LPT/NIXL 片段并行 | 相比 Prefix Cache p50 TTFT 降 **2.77×–4.05×**，1s SLO QPS 增 **1.49×–1.85×**；冷启动 8 卡降 **5.7×** | 标量线性层内 RoPE 可交换性不适用非标量转移算子；MoE 路由翻转致 Ring 模型掉分 3.29–3.44；依赖显式段边界 |

### 共识、分化与系统张力

1. **核心共识：打破「算法稀疏粒度」与「系统执行/存储粒度」的强行绑定**
   早期系统普遍让其中一端迁就另一端——例如 [[SptcAttn-ATC26]] 指出的块级内核浪费一半斜线算力，或 [[DittoCache-ATC26]]、[[Mosaic-ATC26]] 指出的固定块大小检索以精度换带宽。ATC 2026 的共同突破在于**通过轻量变换或结构解耦弥合两层粒度**：[[SptcAttn-ATC26]] 用静态列置换把连续几何斜线变为硬件友好的 1:2 结构；[[DittoCache-ATC26]] 通过 GDRCopy 将「CPU token 级精确存储」与「GPU KV-head 级连续槽位」无缝连接；[[Mosaic-ATC26]] 在 GQA 组内动态选择使访存代价最小的 $blk^*$ 并按头独立分配预算；[[Octopus-ATC26]] 则放弃空间顺序分块，改用语义共激活聚类并跨盘条带化对齐多 NVMe SSD 并行通道。

2. **核心共识：利用注意力头与网络层的异构分化消除「一刀切」开销**
   这批工作一致拒绝均匀对待所有注意力头或网络层：[[Mosaic-ATC26]] 利用 $\max_{h'} \|o_{h'}\|$ 识别出对输出贡献极低或仅依赖局部窗口的 streaming head 并直接跳过 CPU 检索，在消融实验中将 Llama TPOT 从 54.60 ms 降至 32.28 ms；[[DittoCache-ATC26]] 基于 Duo-Attention 扩展出 query-head 重要性权重，在角度域拉大重要头与次要头的容忍阈值差距，并将高风险头纳入常驻 HBM；而在架构层面，[[HYPIC-ATC26]] 针对混合模型中「75%+ 线性层 + 25% 全注意力层」的异构性，分别设计了代数转移算子组合与边界接缝窗口传播，避免将全注意力的高存储成本或线性层的重算盲区泛化到全栈。

3. **设计张力一：Token 级精确检索 vs. 块级元数据压缩**
   - [[DittoCache-ATC26]] 坚决反对在检索阶段采用块粒度摘要近似，用实测数据证明将块扩大至 128 token 会使 RepoBench-P 精度暴跌超过 22 个百分点，因而宁愿承受 CPU 端精确 token 检索耗时，借助 GDRCopy 并发写消除离散传输惩罚。
   - [[Mosaic-ATC26]] 则指出块稀疏仍具有极低的元数据比对成本，其关键缺陷在于使用「固定静态块大小 + 固定全局预算」；一旦将 $blk$ 纳入对数耦合模型并按输出贡献动态调控各头预算，即使块大小在 16–128 间浮动，仍能保持 FULL 注意力 99.6% 的质量并节省 57% 的检索开销。
   - 两者在检索算法上的定位差异也很清晰：[[DittoCache-ATC26]] 作为缓存/传输子系统与具体选择器正交（可搭载 HATA 或原生稀疏索引器），而 [[Mosaic-ATC26]] 直接优化块稀疏选择器本身，但其输出感知预算策略并不直接适用于自带原生 token 索引器的模型（[[Mosaic-ATC26]] §10）。

4. **设计张力二：控制权收归 GPU（GPU-Centric） vs. 跨设备动态协同（CPU–GPU Coordinated）**
   - [[DittoCache-ATC26]] 将复用决策、传输触发和流内轮询全数移入 GPU，以此消除 CPU 发射引起的 9.9%–64.6% CUDA Graph launch bubble；代价比重转向 GDRCopy 写入期间的主机 CPU 线程占用与单步 PCIe 传输流量。
   - [[Mosaic-ATC26]] 则从计算强度角度提出相反论证：由于稀疏化同比例削减 FLOPs 与 KV 字节数，GPU 经 PCIe 拉取 KV 相对 CPU 本地内存访问并不具备明显延迟优势，单一设备执行只会拉高另一端的闲置率；因此 Mosaic 保留 CPU 侧 AVX2 稀疏算子与 GPU 侧 UVA 直读并共享全局优先级队列，在 CPU 强或 PCIe 强的四类硬件平台上均取得 1.48×–1.71× 的跨端均衡加速。
   - 这一张力的本质在于**工作集容量与硬件拓扑**：当单步命中率高（[[DittoCache-ATC26]] QSAC 命中率达 80.4%–86.6%）且大多数头无需跨 PCIe 搬运时，GPU 中心化可彻底榨干 CUDA Graph 收益；而当大量历史 KV 常驻主机内存且每步必须大比例检索时，跨设备算力–带宽协同池化更为有效。

5. **设计张力三：推理期动态稀疏 vs. 架构级混合线性化**
   [[SptcAttn-ATC26]]、[[DittoCache-ATC26]]、[[Mosaic-ATC26]] 与 [[Octopus-ATC26]] 均围绕传统全注意力 Transformer 的 KV 冗余展开「运行时裁剪与分层调度」；而 [[HYPIC-ATC26]] 揭示了工业界正在兴起的另一条正交演进路径——在训练架构中直接用线性注意力（DeltaNet/GDN/Lightning-2 等）取代绝大多数全注意力层，从源头将 128K 上下文每层 KV 从数百 MiB 压缩至 1 MiB 固定循环状态。两类路线在系统栈上产生了直接交汇：混合模型保留的少数全注意力层在长上下文下仍可受益于稀疏/卸载优化，而全栈缓存系统则必须同时容纳「可切片的 KV 张量」与「不可切片、需带转移算子 $T_C$ 组合的循环矩阵」。

---

6. **【OSDI 2026 反转】「稀疏节省算力、故释放容量」在原生稀疏上不成立**

   ATC 五篇工作的共同叙事是"先把注意力的有效工作量降下来，系统就能服务更长上下文"。[[ECHO-OSDI26]] 给出反例：DSA 把 $O(L^2)$ 降到 $O(Lk)$，**KV 体积不变**，还要额外持久保存 indexer 的 K cache；同时稀疏 kernel 访存不连续，使 dense 上"batch=8 即饱和"的经验在稀疏上失效（511K token 只够 8 个 64K 请求、利用率 **53%**）。于是稀疏注意力把系统推向"**容量受限的小 batch**"，而这恰是 [[JetFire-ATC26]]、[[DittoCache-ATC26]]、[[Mosaic-ATC26]] 想缓解的同一状态。这一反转也解释了 [[CacheSched-ATC26]] §6 的预测——"稀疏与线性注意力压低 prefill 访存计算比后，用计算窗口掩盖加载的收益会收窄"——[[ECHO-OSDI26]] 用实测兑现了它：命中率 0.97–0.99 时无损预取的端到端收益只剩 **4%**（MoE 另占解码时间约 70%）。

7. **【OSDI 2026 冲突/限定】「外部选择 + 稠密 KV」与「训练内嵌稀疏」是两套不可互换的系统假设**

   ATC 的选择器类工作（[[Mosaic-ATC26]] 的输出贡献预算、[[DittoCache-ATC26]] 的 QSAC 近似缓存、[[Octopus-ATC26]] 的共激活聚类）都以"系统可以在运行时重排/近似 KV 访问"为前提；原生稀疏把选择权收回模型后，这些机制失去了作用点：[[ECHO-OSDI26]] 明确说预取框架依赖 DSA indexer 的两个性质（跨步可预测的选择边界、prefill 暴露的 query 块序列），block-wise 稀疏（NSA、MoBA、InfiniLLM-v2）或 GQA 需改元数据粒度与 kernel，**框架本身不可直接迁移**；反向的印证同样存在——[[Mosaic-ATC26]] §10 早已自承其输出感知预算不适用于自带原生 token 索引器的模型。两条路线的系统工作量因此分布在不同层：前者在**选择器精度与元数据成本**，后者在**图执行、kernel 流水与批效率**。

8. **【跨向并列】"两阶段资源共享"是稀疏/投机类系统的通用结构**

   [[ECHO-OSDI26]] 的 indexer（$O(L^2)$，吃 GPU 算力）与 recall（$O(Lk)$，吃 PCIe）资源正交，故可重叠；[[Sereno-OSDI26]] 的 draft（B=1、访存密集）与 verify（计算密集）同样正交，故可"让路"。两者的差别在**利用方式**：ECHO 用重叠把预取藏进计算，Sereno 用抢占把 draft 阶段变成可让路的调度原语（draft 中间结果可丢弃，故让路只损失试探性工作）。共同前提是**阶段边界足够细且可中断**——这条原则与 ATC 的 [[SptcAttn-ATC26]]（块级粒度失配）和 [[Mosaic-ATC26]]（CPU/GPU 双端共享队列）讨论的是同一件事，只是粒度从"块"下探到"阶段"。

## 开放挑战与未解问题

1. **高昂的离线画像/构图门槛与在线分布漂移**：[[DittoCache-ATC26]] 需离线标定头重要性与阈值，[[Mosaic-ATC26]] 为每款新模型生成输出偏差标签需约 8 小时，[[Octopus-ATC26]] 构建 128K 前缀共激活图的平均离线耗时达 12.15 分钟。在高频更新模型、单次长文档请求或连续批处理多任务混合负载下，如何消除离线预热门槛并在运行期在线自适应调整阈值与聚类结构，仍有待突破。
2. **跨层近似与结构假设的失效边界**：[[DittoCache-ATC26]] 的 QSAC 与跨层预取依赖自回归解码查询方向平滑演化；[[Octopus-ATC26]] 依赖相邻层嵌入相似性预测激活簇但尚未量化误预测代价；[[HYPIC-ATC26]] 的固定 $w=8$ 接缝窗口假设偏差集中在片段开头，在全线性层累计约 8.7%–8.9% 隐状态漂移后仍导致对路由敏感的 Ring MoE 模型质量下降 3.29–3.44 分，且其标量 RoPE 重旋转公式尚无法直接覆盖带线性层内部 RoPE 的对角/稠密转移算子（[[HYPIC-ATC26]] §4.2、§6.2–§6.3）。
3. **底层硬件微架构耦合与物理链路触顶**：[[SptcAttn-ATC26]] 仅加速了 $PV$ 与 softmax（$QK^T$ 仍稠密），且强绑定 Ampere/Ada `mma.sp` 寄存器布局，迁移 Hopper `wgmma.sp` 或非 NVIDIA 加速器需重写布局映射；[[DittoCache-ATC26]] 依赖 GDRCopy PCIe BAR MMIO 与 UVA；[[Mosaic-ATC26]] 在 128K 长度下即便完成最优协同调度，GPU 空闲占比仍因 CPU/PCIe 物理带宽饱和回升至 73.14%–75.45%；[[Octopus-ATC26]] 面向吞吐优化的 SSD 路径在 128K 下 P99 TPOT 仍达 942.45 ms，与交互式低尾延迟 SLO 之间存在物理介质鸿沟。
4. **原生稀疏、混合注意力与多级分层引擎的统一抽象**：随着 MLA、DeepSeek 原生稀疏索引器以及 Qwen3.5 等混合线性注意力架构成为主流，如何将**Prefill 位置无关转移算子缓存**、**GPU–DRAM–NVMe SSD 多级稀疏卸载**与**Decode 阶段实时调度**整合进生产推理引擎（如 [[vLLM]]、[[SGLang]]）的统一执行图与内存管理器中（[[ECHO-OSDI26]] 已证明这条路可行但要付出 610 MB 元数据与每层独立池的代价，且 prefill 期只能关闭卸载），并处理多租户并发下的资源竞争（如 [[HYPIC-ATC26]] 集群实验中尚未验证的长生成阶段网络与显存争抢），是下一代高效注意力系统亟需回答的架构命题。

---

## 相关页面

- [[SptcAttn-ATC26]] — 利用确定性列置换将对角条纹稀疏块无损映射为 1:2/2:4 格式并在 Sparse Tensor Core 上融合加速
- [[DittoCache-ATC26]] — 解耦 CPU token 检索与 GPU KV-head QSAC 缓存，结合 GDRCopy 与流内轮询消除解码期管理与发射气泡
- [[Mosaic-ATC26]] — 基于输出贡献与线性对数粒度耦合模型，结合 GQA 联合选优与 CPU–GPU 优先级动态协同调度
- [[Octopus-ATC26]] — 面向持久化长前缀，利用历史共激活图聚类与可控复制解锁多 NVMe SSD 并发稀疏检索带宽
- [[HYPIC-ATC26]] — 面向混合注意力模型，提出缓存段转移算子 $T_C$ 的常数时间组合律、接缝窗口修复与片段并行冷启动
- [[ECHO-OSDI26]] — 原生稀疏注意力（DSA）的服务系统化：定长整型元数据进图、top-$k$→top-$p$ 无损预取、TMA/GEMM/prefetch 三级流水
- [[KV-Cache]] / [[Long-Context-Inference]] / [[Prefix-Caching]]
