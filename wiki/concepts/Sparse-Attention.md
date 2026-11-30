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

3. **稀疏在并行维度上引入新的不均衡**：稠密注意力的并行切分假设在块状稀疏下失效——Ulysses 按头分发会把「每头自己的 mask」直接变成 GPU 间差异，Ring Attention 每轮迭代处理的 K/V chunk 块数不同，于是从 1 卡扩到 8 卡只拿到 6.09×（Ulysses）与 5.81×（Ring Attention）的延迟下降，稀疏不均衡比 `ρs` 落在 1.159–1.513（[[db-SP-MLSys26]] 表 1）。训练侧同一现象分两层：worker 级（在 95% 稀疏、32 路 CP 下 max/mean 达 3.17，实际加速只有理论值的约一半）与 step 级（计算量一旦被稀疏散到低于通信延迟，计算与通信就无法重叠）（[[MTraining-MLSys26]] §3.3）。

围绕上述矛盾，ATC 2026 的五篇系统研究分别从**硬件稀疏指令映射**、**GPU 中心双粒度缓存**、**CPU–GPU 协同预算调度**、**多 SSD 共激活并行卸载**与**混合线性注意力代数状态组合**五个正交切面给出了系统级解法。这五篇共享一个共同前提：**模型是稠密全注意力，稀疏性由系统在运行时"外部选择"**——因此代价表现为精度预算、元数据开销与检索/传输粒度失配。

另一批工作把问题从「选哪些 token」推到更上游的两处：**判据从哪来**与**收益能不能在并行域里兼现**。判据可以直接取自执行路径的副产品而不付任何预计算（[[BLASST-MLSys26]] 用 online softmax 已有的 running max、[[SparseSpec-MLSys26]] 用验证阶段本就要算的全注意力分数），也可以复用已经算过的结果而不是重新选一种近似（[[MAC-Attention-MLSys26]]）；而一旦稀疏进入序列并行或环注意力，负载均衡就成为收益的一阶项，而不是事后调优（[[db-SP-MLSys26]]、[[MTraining-MLSys26]]）。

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

### 7. 判据来源前移：复用执行路径的副产品

前六节的工作都在「造一个更好的选择器」；下面四篇的共同点是不造选择器，而是把一个**已经算完或已在维护**的中间量解读为判据，于是稀疏判断的边际成本趋近于零：

- **把 online softmax 的 running max 当判据**（[[BLASST-MLSys26]] §3.1.1–§3.2）：FlashAttention 的分块 online softmax 本就在维护行最大值，若某块局部最大值比 running max 低超过阈值（`block max − running max < ln(λ)`），该块经归一化后的贡献必然可忽略。这只需一次比较，却同时砍掉三类开销：`exp` 与 rowsum 归约（CUDA core）、`P·V` 矩阵乘（Tensor core）、以及从 HBM 载入 Value 块；prefill 上主要是前两项，decode 上主要是第三项——**同一判据在两种负载上命中了不同的瓶颈资源**，这也是它能做「统一方案」的原因。prefill 侧仍需算完 `QKᵀ` 才知道该不该跳，所以只跳 softmax 与 BMM2、Value 块照常加载（带宽不是瓶颈，且预取流水依赖可预测的访存模式）。阈值不能固定：要达到 75% 稀疏率，8K 上下文需要 `λ` 约 1e-4、64K 只需约 1e-5，固定阈值实测稀疏率在 4K–64K 间从 23% 漂到 75%，改用 `λ = a/L` 后平均误差 1.2%。效果上 0% 稀疏率是基线的 0.99–1.03×（判据本身几乎免费），B200 上 50% 稀疏约 1.24×/1.23×、70% 约 1.40×，H200 prefill 在 74.7% 稀疏下最高 1.62×。
- **把验证阶段的注意力分数留给下一轮草稿**（[[SparseSpec-MLSys26]] §4.1）：验证本就要算全注意力，于是把 logits 与指数和在核内 dump 下来，对 `k` 个 draft token 与同组 query head 求平均取 Top-K，就是下一轮稀疏 draft 的模式（PillarAttn）。识别开销为零、更新频率恰好等于投机步数 `k`，天然跟得上推理语义的漂移。`k = 8` 时平均接受 6.16 个 token（NGram 与 EAGLE3 都不到 2）；同为 5% 稀疏度下接受率 74.20% 对 Quest 的 57.80%。配套三个系统改动同样关键：把 draft 与 verify 混入同一 batch（顺序执行的最坏开销约 2×）、只把验证请求推迟一轮（CPU 时间省 46.5%、代价 1/(k+1) 约 11%）、以及「宁愿搬走也不重算」的 FIFO 卸载（周期时间只延长 0.5%）。
- **不改表示、不丢 token，复用已算过的结果**（[[MAC-Attention-MLSys26]] §2–§3.4）：把注意力写成前缀 summary 与后缀两部分后，拿语义相近的近期 query 的缓存 summary 去近似前缀。两个判断撑住了保真度：匹配要在 **pre-RoPE** 空间做（RoPE 的相对旋转 `R(m−p)` 会随间隔把原本相近的 query 推远，匹配率反而下降），距离要用 **L2** 而非 cosine（模长影响 logit 尺度与 softmax 锐度，cosine 管不住）；而复用误差集中在匹配点附近的少数 token，所以只需重算一条宽度 `r` 的窄带。于是 Match kernel 在 32K/60K/120K 都是 **9.1 µs**（受窗口而非序列长度约束），128K 下每 token 延迟降超 60%。代价是 `O(K)` 的附加状态，K=1024、120K 上下文时约占 KV cache 的 5%。
- **把「搬不搬」押在头的时间稳定性上**（[[FlexiCache-MLSys26]] §2.2–§3.4）：页级 top-K 选择在部分头上缓慢漂移、在另一部分头上每步都变。把相邻解码步 top-K 页集合的随机校正重叠度（RCO，扣除超几何随机基线）当稳定性分数，最不稳定的 25% 判为 unstable，其余 75% 为 stable：**稳定头只把 top-K 页留在 GPU，不稳定头整份 KV 留在 GPU**——稳定头反正不怎么换页，不稳定头每步都在换。这个划分是模型内在的（不同任务的不稳定头集合平均交集达 0.83/0.76/0.81），所以一次离线 profile 可长期复用。两个工程细节决定了它能不能成立：min–max 元数据与页解耦（页搬到主机后仍留在 GPU，因此仍能对已卸载页打分并拉回），以及块表从 `(B, N)` 膨胀到 `(B, L, H, N)` 后用脏追踪 + 物理块复用 + 空块归一压回去。

四篇合起来给出一条新共识：**判据最好不是「额外信号」而是「执行路径的副产品」**——一旦判据要单独预计算，它就会与它想省下的工作争同一份预算。

### 8. 粒度错配的中间解：可召回页聚合（[[OPKV-MLSys26]]）

本节开头「检索粒度与存储粒度冲突」的张力，在可召回稀疏上有一个定量版本：生产框架按页（几十个 token）管 KV，稀疏按 token 选；若按「包含任一被选中 token 的页」召回，在 InfiniGen 第 7 层上稳定有约 **4×** 的 I/O 放大（页 16 token），因为被选中的 token 在各页之间是空间离散的。同时召回开销随 batch 线性增长——batch 为 1 时计算与召回大致相当、靠预取即可重叠，batch 上去后再好的传输也压不住。

[[OPKV-MLSys26]] 的拆分是：只有「选择」是算法，召回应当是框架能力。模型侧只提供五个回调（`register`/`preprocess`/`select`/`fetch`/`recall`），KV 管理侧由一个就地 Sub BM 接管（`transfer`/`realloc`/`free` 三原语，把「iteration 级元数据更新」降到层级）。粒度错配由**两级块**解决：`Ordered Block` 是顺序生成的原始页，`OP Block` 是由关键 token 聚合出的副本页；召回先在 OP Block 命中、剩下的才从 Ordered Block 取并聚合成新 OP Block。形式化目标是「用最少 Ordered Block 覆盖全部选中 KV」，带阈值 `θ = ⌈ρ·ξ⌉` 的集合覆盖仍是 NP-hard，用贪心近似；重复 token 用 `op mask` 在计算时屏蔽。

两个实测结论值得单独记：**淘汰策略上 LRU 表现差**（可复用 token 集中在上一 iteration，LRU 不能及时逐出已不再被召回的页），FIFO 更合适，S3FIFO 最好（低预算下相对 OmniKV 有 33.55% 吞吐提升）；**聚合页不可省**（关掉 OP Block 聚合，InfiniGen 吞吐降 33.06%、OmniKV 降 23.51%）。收益上 InfiniGen + OPT-6.7B 在 batch 2–10 提升 50.27%–77.39%，OmniKV + LLaMA-8B 提升 35.77%–56.44%，甚至在总 GPU 分配略低（约 24% 对 25%）时反超。

这条路线给出了「token 级精确 vs 块级压缩」之外的第三种答案：**选择仍按 token、传输仍按页，中间用一层聚合页把两个粒度接起来**。

### 9. 稀疏收益的上游变量：查询结构、并行度与负载均衡

前三节优化的是「哪些 KV 要读」；这三篇指出答案还取决于两个更上游的变量——输入的顺序到底有没有语义，以及计算的分配能不能跟上稀疏的形状：

- **顺序是否可交换**（[[SpanQuery-MLSys26]] §4–§5）：推理服务器是按 chat 的形状优化的——只追加的前缀，因此 vLLM 的块哈希链与「遇到第一个 miss 就停」正好合身。RAG 把检索片段换顺序、嵌套生成的裁判阶段前缀不是内层输出，都让块哈希链断掉，命中率渐近到 0%。SpanQuery 把这四类负载统一为带交换性约束的表达式树：`✶` 表示顺序有语义、`+` 表示可交换；于是 chat 与 RAG 只是同一个算子的两种取值，而不是两套系统。落地只改 vLLM 的 **492 行**（块哈希遇到块首 `(` 就暂停累积、`)` 后恢复；命中块的 KV 用 CIDRA 重定位，峰值 500 token/ms），RAG 上 TTFT 降 10–20×、嵌套生成 fan-out 24 时快 12–13×。更意外的一条是：同一套约束可以用来重排**注意力的读取顺序**（把 8 路裁判拆成 3 层 2 路），在 needle-in-the-haystack 上使 2b 模型的准确率高于未优化的 8b——查询结构可以换掉模型规模。
- **让分配对齐稀疏的形状**（[[MTraining-MLSys26]] §4.2–§4.3）：反向稀疏并不是新东西——把 `∂L/∂S` 代回后，反向所有 GEMM 都依赖前向注意力权重 `A`，所以反向稀疏可视为前向稀疏的叠加；而 RoPE 使注意力权重的期望只依赖相对位置，于是稀疏形态天然是 Vertical-Slash。既然如此，均衡就不该靠「均匀切分 FLOPs」，而应让分配方式与斜线方向对齐：query 沿对角线排布使 slash 均匀落到各 worker，粒度取 64 token 条带（token 级会碎片化）；再把全局环拆成节点内与节点间两级，使节点间传输被内环计算遮住。512K 上下文下最高 6×，worker 级与 step 级不均衡分别降 2.4× 与 2.3×，前向注意力时间从 34.10 ms 降到 19.53 ms。
- **并行度本身也成为变量**（[[db-SP-MLSys26]] §4）：视觉 DiT 上稀疏不均衡出现在头级（每头自己的 mask）与块级（mask 里稠密块不规则），实测 `ρs` 1.159–1.513。因为头级与块级单独都能做到 `ρs ≤ 1.1` 与 `≤ 1.05`，联合优化可以拆成两个顺序子问题；块级贪心还要加一个「原地驻留奖励」`Rb`，因为跨卡交换远比卡内重排贵。最后把延迟写成 `L(s, p)` 并在运行时选并行策略（SP 不切权重，所以换策略不需重载）——相对任何单一静态策略再快 1.02–1.27×。

这一节最重要的负面结果来自 [[db-SP-MLSys26]] 对 BurstEngine 的对照：把块再切小以求均匀，但块大小为 256 时只能用 32 的 tile，而 64 的 tile 本身快 1.25×——**均衡不等于加速**，稀疏并行必须把 kernel 效率与负载均衡放在同一个目标里。

### 10. 变体供给、步数与算子域

前几节都假定「稀疏模式确定之后，kernel 就能把它执行好」。这条假设在三处不成立：

- **变体比手写 kernel 多**（[[Flashlight-MLSys26]] §3）：FlashAttention 与 FlashInfer 只覆盖已有形态，FlexAttention 用静态模板换通用性又卡住表达力（differential attention、Evoformer 的按行/按列门控、IPA 都塞不进去）；更隐蔽的障碍在编译器内部——TorchInductor 对 GEMM 有特殊路径，绕开自己的 loop-level IR 改用预写模板或 cuBLAS，于是形成一道**融合边界**。Flashlight 把变体优化转成循环变换问题：用「并行维 p / 归约维 r」的计算骨架统一 GEMM 与逐元素、归约，允许 producer 的 p 维**降级**为融合后的 r 维（用并行度换掉中间张量落全局内存），并用同态 `exp(x−y) = exp(x)/exp(y)` 把 stable softmax 改写成 online 递推。结果：`score_mod` 类变体最多快 1.48×（kernel 比 FlexAttention 模板简单），FlexAttention 表达不了的变体上 Evoformer 类 5× 以上，OpenFold 端到端 6%–9%；`block_mask` 类上则相反——FlexAttention 的 kernel 始终更快，Flashlight 赢的是「省掉建 mask」。
- **步数也是延迟的一阶项**（[[CDLM-MLSys26]] §2.1–§4.3）：扩散语言模型的双向注意力使标准 KV cache 无从谈起（每步重算整段），而高质量生成所需细化步数与序列长度同阶。CDLM 用块因果掩码让学生只依赖 prompt、已完成块与当前块，于是已完成部分的 KV 是**精确复用**而不是近似刷新；再用一致性蒸馏把「块内任意中间状态映到块完成状态」变成训练目标，一次跳跃定稿多个 token。延迟降 3.6–14.5×、步数降 3.4–7.9×，且消融说明两件事必须耦合——单独的一致性训练会坍缩，而纯蒸馏只能收敛到较低精度。它的算术强度定位也解释了吞吐：`bs = 1` 时 AR 约 1.0、原生 DLM 438.9（已过 ridge point）、块式 DLM 在 `B = 32` 时为 31.1，落在两者之间。
- **算子内部的数值路径也是稀疏的一环**（[[IntAttention-MLSys26]] §2.2）：把 QKᵀ 与 PV 换成 INT8 之后，`dequantize → softmax → requantize` 会占到注意力时间的 57%–65%。它不改变稀疏率，而是决定「每个被选中的块怎样被算完」；整数 LUT softmax 把这段压到 14%–22%（数值路径的细节见 [[Quantization]]）。这说明稀疏与量化在同一层上分工：前者管「算多少个块」，后者管「一个块算多快」。

## 跨论文横向对比与演进张力

| 系统 | 阶段与存储层级 | 核心瓶颈 | 稀疏/高效范式与粒度 | 核心机制 | 关键量化收益 | 主要前提与适用边界 |
| :--- | :--- | :--- | :--- | :--- | :--- | :--- |
| [[SptcAttn-ATC26\|SptcAttn]] | Prefill；GPU SRAM/Tensor Core | 元素级斜线与 $T \times T$ 块级执行粒度失配 | 几何块稀疏（对角条纹/SWA）；块内无损 1:2/2:4 | 奇偶列置换 + 宽条纹拆分/虚拟块 + 零通信寄存器桥接 `mma.sp` | 核函数相对 FA-2 平均 **6.30×**（比 MInference-CUTLASS 快 **1.07×**）；500K prefill 快 **6.58×** | 主要加速 $PV$ 与 softmax，$QK^T$ 仍稠密；仅适用 Prefill 与带状模式；强耦合 Ampere/Ada `mma.sp` |
| [[DittoCache-ATC26\|DittoCache]] | Decode；GPU HBM ↔ CPU DRAM | CPU 编排导致的管理开销、Launch Bubble 与块近似失真 | 动态 top-$k$ 稀疏；CPU token 检索 + GPU KV-head 复用 | QSAC 查询余弦复用 + 头重要性角度阈值 + GDRCopy 并发写 + 单步 CUDA Graph | 相对最优 offloading 快 **2.77×–2.87×**（Hopper）；非计算延迟降 **78.8%–87.3%**；独家跑通 1M 解码 | 强依赖相邻解码步查询缓变；需离线画像与 GDRCopy/UVA；下界仍受制于搭配的 top-$k$ 算法耗时 |
| [[Mosaic-ATC26\|Mosaic]] | Decode；GPU HBM ↔ CPU DRAM | 分数选头误判、动态预算失衡与异构调度 GPU 高空闲 | 块稀疏（Quest 风格）；GQA 组共享 $blk^*$ + 头级 $bgt_h$ | 输出贡献归一化 + 跳过 streaming head + $bgt_h$ 对数线性预测 + 跨设备优先级队列 | 相对 Quest(16, 0.05) TPOT 加速 **1.9×–3.7×**；单层 GPU 空闲缩减最高超 70%；保持 **99.6%** FULL 精度 | 离线标签生成需约 8 小时；不直接适用自带原生 token 索引器模型；128K 高压仍触及内存/PCIe 带宽上限 |
| [[Octopus-ATC26\|Octopus]] | Decode（CAG 长前缀）；DRAM ↔ 多 NVMe SSD | 单盘 PCIe×4 I/O 带宽受限与共激活重叠引起的读放大 | 共激活聚类稀疏（10% 稀疏）；簇内跨盘条带 + DRAM medoid 索引 | 共激活图聚类与选择性复制 + 跨盘轮询 + 副本均衡 `io_uring` 批量读 + 跨层流水线 | 8 盘聚合读带宽达 **37.67 GB/s**；1M 选择延迟降 **6.9×–12.2×**；吞吐超 RAID0 **1.22×** | 强依赖高复用前缀摊销平均 **12.15 分钟** 离线构图；面向高吞吐 CAG，128K P99 TPOT 达 **942.45 ms** |
| [[ECHO-OSDI26\|ECHO]] | Decode（长上下文服务）；GPU HBM ↔ host DRAM | 稀疏降低计算但不降 KV 体积；稀疏 kernel 低效需大 batch；每层 evict/recall 切断 graph | **原生稀疏（DSA）**：indexer top-$k$ + 稀疏 MLA | 定长整型元数据 + in-graph alloc/free/recall；top-$k$→top-$p$ 阈值预取；TMA/GEMM/prefetch 三级流水 | 吞吐相对 SGLang **2.15×**（池更小时 **4.12×**）；卸载开销仅 **0.28%** 解码延迟 | 仅 DSA/indexer 语义；prefill 建议关闭卸载；命中率高时预取收益仅 **4%**；610 MB 元数据占 HBM |
| [[HYPIC-ATC26\|HYPIC]] | Prefill（PIC 复用与冷启动）；GPU/RDMA 集群 | 混合架构线性层不可拼接且朴素状态相加引入结构误差 | 架构级线性注意力（75%+ 层）+ 少数全注意力层；片段级转移算子 | $(T_C, S_{C\|0})$ 常数时间组合律 + $w=8$ 接缝窗口 + LPT/NIXL 片段并行 | 相比 Prefix Cache p50 TTFT 降 **2.77×–4.05×**，1s SLO QPS 增 **1.49×–1.85×**；冷启动 8 卡降 **5.7×** | 标量线性层内 RoPE 可交换性不适用非标量转移算子；MoE 路由翻转致 Ring 模型掉分 3.29–3.44；依赖显式段边界 |
| [[BLASST-MLSys26\|BLASST]] | Prefill + Decode；SMEM/Tensor Core/HBM | 稀疏方法需预计算或代理分数，且难以同时覆盖两阶段 | softmax 阈值跳块；block 级 | running max 判据 + `λ = a/L` 标定 + 双 kernel | 50% 稀疏 B200 prefill 1.24×/decode 1.23×；70% 约 1.40×；H200 prefill 最高 1.62× | 判据相对全局最大值偏保守，收益依赖高分块出现得早；需按模型离线标定斜率 |
| [[SparseSpec-MLSys26\|SparseSpec]] | Decode（推理模型）；GPU HBM ↔ 主存 | memory-bound 长输出，单步 KV 加载占 70% 以上 | 自推测稀疏；同组 query head 共享 top-K | 复用验证阶段分数 + 统一批调度 + 延迟验证 + FIFO 卸载 | 相对 vLLM 2.13×；`k=8` 平均接受 6.16 token；同稀疏度接受率 74.20% 对 57.80% | 依赖推理任务的注意力空间局部性；`s = 0.05` 是实测饱和点 |
| [[FlexiCache-MLSys26\|FlexiCache]] | Decode；GPU HBM ↔ pinned 主机内存 | 长上下文长生成下 KV 撑爆显存 | 按头稳定性分层；页级 top-K，稳定头重排间隔 16 | min–max 元数据与页解耦 + 只传晋升页 + per-head 块表 | TPOT 71.5 → 34.6 ms（0.4 req/s）；单请求显存降约 70%；decode kernel 最高 4× | 稳定性 profile 需按模型离线做；任一时刻约 1/16 batch 在重载 |
| [[MAC-Attention-MLSys26\|MAC-Attention]] | Decode；GPU HBM | KV 重读 I/O；压缩与淘汰损害保真 | 复用相似 query 的注意力 summary | pre-RoPE 匹配 + L2 距离 + 修正窄带 + 补全 | 128K 每 token 延迟降超 60%、LLaMA 最多 2.6×；Match kernel 恒为 9.1 µs | 附加状态约占 KV 5%（K=1024）；`r ≥ 256` 才与 full attention 不可区分 |
| [[OPKV-MLSys26\|OPKV]] | Decode；GPU HBM ↔ CPU DRAM | token 级选择与页级管理错配（约 4× I/O 放大）、召回开销随 batch 线性涨 | 可召回稀疏；token 选择 + 页级聚合 | 五个插件回调 + Sub BM 三原语 + 贪心集合覆盖 + S3FIFO | InfiniGen+OPT-6.7B 解码吞吐 +50.27%–77.39%；关掉聚合 −23.51%/−33.06% | 页大小只适合 16–32；页检索受 Python GIL 限制 |
| [[MTraining-MLSys26\|MTraining]] | Prefill/训练；多节点 CP | worker 级与 step 级不均衡、节点间通信 | Vertical-Slash 动态稀疏；64 token 条带 | 在线预算估计 + Striped 对齐 + 内外双环 Ring | 512K 最高 6×；不均衡降 2.4×/2.3×；前向 34.10 → 19.53 ms | 只做 CP、模型 3B；稀疏索引构建本身占 1.13 ms |
| [[db-SP-MLSys26\|db-SP]] | 视觉生成 DiT；8×A800/H800 | 头级与块级稀疏不均衡（`ρs` 1.159–1.513） | 块状稀疏 + 序列并行 | 头级贪心 + 块级偏置贪心 + 运行时并行策略选择 | 端到端 1.12–1.26×、注意力 1.38×/1.42×；动态策略再 1.02–1.27× | 块级划分只在静态 mask 上验证；单机 ≤8 卡 |
| [[SpanQuery-MLSys26\|SpanQuery]] | Prefill（RAG/嵌套生成）；KV 前缀复用 | 块哈希链假设「只追加前缀」 | 交换性约束的表达式树 | `✶`/`+` 算子 + plus distribution + CIDRA 重定位 | RAG TTFT 10–20×；fan-out 24 时 12–13×；vLLM 改动 492 行 | 需重载既有特殊 token 语义或微调；尾部半块必须裁掉 |
| [[CDLM-MLSys26\|CDLM]] | Decode（扩散 LM）；GPU | 双向注意力无法用 KV cache，且细化步数与长度同阶 | 块因果 + 一致性蒸馏 | 蒸馏/一致性/DLM 三损失 + 置信度阈值并行定稿 | 延迟 3.6–14.5×、步数 3.4–7.9× | 每个 backbone 一次后训练（A100×4 上 8–16 小时）；精度仍低于同尺寸 AR |
| [[Flashlight-MLSys26\|Flashlight]] | Prefill/训练（注意力变体）；GPU | 变体缺专用核、FlexAttention 模板限制表达力 | 编译器循环变换；p/r 维计算骨架 | GEMM 纳入统一归约 IR + 维度降级 + online softmax 代数变换 | `score_mod` 类最多 1.48×；Evoformer 类 5× 以上；OpenFold 端到端 6%–9% | `block_mask` 类上 kernel 不如 FlexAttention；融合降低并行度 |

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

9. **判据的边际成本必须接近零**

   [[BLASST-MLSys26]] 在 0% 稀疏率下对基线是 0.99–1.03×（判据只加一次比较），[[SparseSpec-MLSys26]] 的识别开销为零（分数本来就要算），[[FlexiCache-MLSys26]] 只对 75% 的稳定头每 16 步打一次分、全稳定头的层可以整层跳过。对照之下，需要独立预计算 pass 的方法（MInference、XAttention）在 [[BLASST-MLSys26]] §2.1 的叙述里「经常吃掉理论加速」。这把「稀疏率」之外的第二个指标——判据开销——提到一阶：一个稀疏度 60% 但判据要跑一遍全量分数的方法，可能比 50% 但判据免费的方法更慢。

10. **显存节省与 I/O 放大方向相反，且节省有下限**

    [[OPKV-MLSys26]] 量到约 4× 的页级 I/O 放大（页 16 token 时），[[FlexiCache-MLSys26]] 的晋升量占稳定头 top-K 预算的 23%–35%。两者的解法结构相同：**把元数据留在 GPU、只搬页**——FlexiCache 的 min–max 向量与页解耦（页搬到主机后仍可打分），OPKV 的块表留在 Sub BM。因此显存节省永远到不了「把元数据也搬走」的程度；这与 [[ECHO-OSDI26]] 花 610 MB 元数据换 in-graph 控制面是同一个取舍的两个方向。

11. **并行度不再是静态配置**

    [[db-SP-MLSys26]] 把 `ρs` 写进延迟模型 `L(s, p)` 并按 mask 逐层逐步选并行策略（SP 不切权重，所以换策略不需重载），[[MTraining-MLSys26]] 让条带方向与斜线对齐。反例同样清楚：BurstEngine 把块再切小以求均匀，但块大小 256 时只能用 32 的 tile，而 64 的 tile 快 1.25×——**均衡不等于加速**，稀疏并行必须把 kernel 效率与负载均衡放进同一个目标函数。

12. **限定：缓存复用依赖输入是否可交换**

    既有的块哈希链式前缀缓存隐含「顺序总是重要」。[[SpanQuery-MLSys26]] 用一个 `✶`/`+` 的代数区分把 chat、RAG 与嵌套生成统一起来，并指出 RAG 换片段顺序后命中率渐近到 0%。这给本页所有「按块/页复用」的机制加了一个上游前提：复用粒度再细，也要先回答「这段输入的顺序有没有语义」。

## 开放挑战与未解问题

1. **高昂的离线画像/构图门槛与在线分布漂移**：[[DittoCache-ATC26]] 需离线标定头重要性与阈值，[[Mosaic-ATC26]] 为每款新模型生成输出偏差标签需约 8 小时，[[Octopus-ATC26]] 构建 128K 前缀共激活图的平均离线耗时达 12.15 分钟。在高频更新模型、单次长文档请求或连续批处理多任务混合负载下，如何消除离线预热门槛并在运行期在线自适应调整阈值与聚类结构，仍有待突破。
2. **跨层近似与结构假设的失效边界**：[[DittoCache-ATC26]] 的 QSAC 与跨层预取依赖自回归解码查询方向平滑演化；[[Octopus-ATC26]] 依赖相邻层嵌入相似性预测激活簇但尚未量化误预测代价；[[HYPIC-ATC26]] 的固定 $w=8$ 接缝窗口假设偏差集中在片段开头，在全线性层累计约 8.7%–8.9% 隐状态漂移后仍导致对路由敏感的 Ring MoE 模型质量下降 3.29–3.44 分，且其标量 RoPE 重旋转公式尚无法直接覆盖带线性层内部 RoPE 的对角/稠密转移算子（[[HYPIC-ATC26]] §4.2、§6.2–§6.3）。
3. **底层硬件微架构耦合与物理链路触顶**：[[SptcAttn-ATC26]] 仅加速了 $PV$ 与 softmax（$QK^T$ 仍稠密），且强绑定 Ampere/Ada `mma.sp` 寄存器布局，迁移 Hopper `wgmma.sp` 或非 NVIDIA 加速器需重写布局映射；[[DittoCache-ATC26]] 依赖 GDRCopy PCIe BAR MMIO 与 UVA；[[Mosaic-ATC26]] 在 128K 长度下即便完成最优协同调度，GPU 空闲占比仍因 CPU/PCIe 物理带宽饱和回升至 73.14%–75.45%；[[Octopus-ATC26]] 面向吞吐优化的 SSD 路径在 128K 下 P99 TPOT 仍达 942.45 ms，与交互式低尾延迟 SLO 之间存在物理介质鸿沟。
4. **原生稀疏、混合注意力与多级分层引擎的统一抽象**：随着 MLA、DeepSeek 原生稀疏索引器以及 Qwen3.5 等混合线性注意力架构成为主流，如何将**Prefill 位置无关转移算子缓存**、**GPU–DRAM–NVMe SSD 多级稀疏卸载**与**Decode 阶段实时调度**整合进生产推理引擎（如 [[vLLM]]、[[SGLang]]）的统一执行图与内存管理器中（[[ECHO-OSDI26]] 已证明这条路可行但要付出 610 MB 元数据与每层独立池的代价，且 prefill 期只能关闭卸载），并处理多租户并发下的资源竞争（如 [[HYPIC-ATC26]] 集群实验中尚未验证的长生成阶段网络与显存争抢），是下一代高效注意力系统亟需回答的架构命题。
5. **稀疏与并行的联合搜索仍是一阶难题**：[[db-SP-MLSys26]] 的块级划分只在静态 mask（PAROAttention）上验证过，[[MTraining-MLSys26]] 只做 CP 且模型 3B，[[Mosaic-ATC26]] 的双端队列只在单机多卡上验证——「给定 mask 分布与集群拓扑，最优的（头划分、块划分、并行度、条带方向）」至今没有统一模型。当 kernel 效率与均衡度取舍时（BurstEngine 的 1.25× 反例），目前只能靠实测。
6. **判据的语义边界没有被系统刻画**：[[BLASST-MLSys26]] 的 running max 是相对全局最大值的保守代理（所以「不会误跳」但收益依赖高分块出现得早），[[MAC-Attention-MLSys26]] 的 pre-RoPE 匹配依赖 RoPE 的相对旋转性质（对 ALiBi 一类位置编码未验证），[[FlexiCache-MLSys26]] 的头稳定性 profile 需按模型重做。三个判据都只在自己的模型族与任务上验证过，而它们失效的条件——换位置编码、换架构、换注意力变体——恰好是当前模型迭代最快的维度。
7. **「不丢 token」与「不重算」之间还缺第三条路**：[[MAC-Attention-MLSys26]]（不丢 token、复用结果）与 [[OPKV-MLSys26]]、[[FlexiCache-MLSys26]]（可召回、不永久丢）都把保真度放在压缩率之前，代价是元数据、附加状态与重定位开销；而 [[CDLM-MLSys26]] 反过来承认「少步数必须靠训练而不是推理期截断」。两条路线如何在同一个服务里共存，目前没有任何工作给出统一的容量与状态账本。

---

## 相关页面

- [[SptcAttn-ATC26]] — 利用确定性列置换将对角条纹稀疏块无损映射为 1:2/2:4 格式并在 Sparse Tensor Core 上融合加速
- [[DittoCache-ATC26]] — 解耦 CPU token 检索与 GPU KV-head QSAC 缓存，结合 GDRCopy 与流内轮询消除解码期管理与发射气泡
- [[Mosaic-ATC26]] — 基于输出贡献与线性对数粒度耦合模型，结合 GQA 联合选优与 CPU–GPU 优先级动态协同调度
- [[Octopus-ATC26]] — 面向持久化长前缀，利用历史共激活图聚类与可控复制解锁多 NVMe SSD 并发稀疏检索带宽
- [[HYPIC-ATC26]] — 面向混合注意力模型，提出缓存段转移算子 $T_C$ 的常数时间组合律、接缝窗口修复与片段并行冷启动
- [[ECHO-OSDI26]] — 原生稀疏注意力（DSA）的服务系统化：定长整型元数据进图、top-$k$→top-$p$ 无损预取、TMA/GEMM/prefetch 三级流水
- [[BLASST-MLSys26]] — 用 online softmax 已有的 running max 做跳块判据，阈值按 `λ = a/L` 随长度自适应，prefill 省算力、decode 省带宽
- [[SparseSpec-MLSys26]] — 把验证阶段本就要算的注意力分数留给下一轮稀疏草稿，并配套统一批调度、延迟验证与 FIFO 卸载
- [[MAC-Attention-MLSys26]] — 在 pre-RoPE 空间匹配语义相近的 query，用修正窄带与补全把「复用已算结果」做成无损近似
- [[FlexiCache-MLSys26]] — 按注意力头的时间稳定性决定「搬不搬」：稳定头只留 top-K 页在 GPU，不稳定头全量驻留
- [[OPKV-MLSys26]] — 把可召回稀疏拆成插件（选择）与框架能力（召回），用聚合页消解 token 选择与页管理的粒度错配
- [[MTraining-MLSys26]] — 训练期分布式动态稀疏：让条带方向对齐 Vertical-Slash，并用内外双环隐藏节点间通信
- [[db-SP-MLSys26]] — 视觉 DiT 稀疏注意力的头级与块级双维度负载均衡，外加运行时并行策略选择
- [[SpanQuery-MLSys26]] — 用交换性约束统一 chat / RAG / 嵌套生成，并顺带重排注意力读取顺序以缓解 lost-in-the-middle
- [[CDLM-MLSys26]] — 用块因果掩码换取精确 KV 复用，用一致性蒸馏换取少步数定稿
- [[Flashlight-MLSys26]] — 把注意力变体的加速交给编译器的循环变换（GEMM 纳入统一归约 IR + 维度降级 + online softmax 代数化）
- [[KV-Cache]] / [[Long-Context-Inference]] / [[Prefix-Caching]]
