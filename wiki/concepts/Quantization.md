---
type: concept
title: 模型与 KV Cache 量化
aliases: ["KV Cache Quantization", "Mixed Precision", "FP4"]
tags: [quantization, kv-cache, mixed-precision, fp4, llm-serving, moe, vector-search, gpu-kernel]
updated: 2026-11-30
---

# 模型与 KV Cache 量化 (Quantization)

量化（Quantization）已从早期的离线参数压缩手段，演进为贯穿 **Model Weights（模型权重）、KV Cache（键值缓存）与 Vector Embeddings（向量索引）** 三大核心状态对象的系统级原语。从 ATC 2026 收录的五项代表性系统工作——[[JetFire-ATC26]]、[[HACK-ATC26]]、[[MoE-Lego-ATC26]]、[[TensorBridge-ATC26]] 与 [[UBASE-ATC26]]——可以看到，现代系统级量化的核心命题不再仅是“降低位宽”，而是消除**存储布局、网络/PCIe I/O 带宽、内存容量与异构算力指令集**之间的结构性失配。

OSDI 2026 把这条线索再推一层：[[ADAngel-OSDI26]] 证明「如何量化得准」与「如何把任意 $(W_{bit},A_{bit})$ 组合执行得快」已是两个可分离问题——后者要把**位划分方案**而非 kernel 作为特化单位；[[ECHO-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]] 与 [[Kairox-OSDI26]] 则显示低精度已成为 HBM 容量账本上的**部署级旋钮**，不再是单纯的精度妥协。

再往前一步，最近的系统证据把问题从「压缩格式」与「执行映射」推到**决策本身的时间与粒度**：位宽与缩放因子的分配单元不再停在「层 / 通道」，而是下沉到输出特征（[[MixLLM-MLSys26]]）、块缩放因子的尾数位（[[ScaleSearch-MLSys26]]）、量化块与分片边界的交点（[[veScale-FSDP-MLSys26]]）；精度档位则从部署时冻结的制品变成毫秒级可回退的运行时状态（[[MorphServe-MLSys26]]）。与此同时，精度补偿被搬回训练期，由训练动力学（[[CAGE-MLSys26]]）与数据流结构（[[FP8-Flow-MoE-MLSys26]]）各承担一半。

---

## 问题空间：低比特压缩在系统全链路中的八类断点

单纯压缩数据体积若不与执行路径、网络传输或构建阶段协同，往往会在系统端到端路径上引入新的瓶颈：

1. **长上下文 KV Cache 精度—带宽两难**（[[JetFire-ATC26]] §1–§2.2）：Decode 阶段算术强度为 $I_{\mathrm{dec}} = 2g/b$，严格受限于 HBM 带宽，而长上下文 KV Cache 迅速耗尽显存（例如 2×H100-PCIe 80GB 上 Llama-3.3-70B 的 BF16 KV 在约 52.9k tokens 处 OOM）。单纯依赖 GPU-only 极低比特量化会严重损害长程检索精度（Qwen3-30B 上 BitDecoding-2bit 与 TurboQuant-K3V3 的 NIAH 分别跌至 17.3% 与 66.2%）；单纯做 GPU Token 驱逐则存在不可逆丢弃风险；而常规 Host 卸载又将慢速 PCIe（约 64 GB/s）与 CPU 内存带宽直接暴露在 Decode 关键路径上（NEO 在 128k 时 CPU 注意力耗时占比达 79%）。
2. **分离式推理中“存储压缩、计算反量化”的周期性惩罚**（[[HACK-ATC26]] §1–§2.2）：在 Prefill-Decode 分离架构下，跨节点 KV 传输在低带宽云实例（如 V100 10 Gbps、A10G/L4/T4 40–50 Gbps）上最高可占 JCT 的 42.2%。然而以 CacheGen 和 KVQuant 为代表的“仅面向存储的量化”虽能压缩约 86% 传输量，却必须在每次 Decode 迭代中把全部历史 KV 反量化回 BF16，额外增加 **17.2%–37.9%** 的 JCT 开销；且存量 GPU（V100/A10G/T4/A100）缺少原生 FP4/FP6/FP8 Tensor Core，FP4/FP8 最高仅约 4× 压缩率，传输量仍为 INT2 的 2–4 倍。
3. **紧缩权重格式与 MoE 动态精度的 I/O 冲突**（[[MoE-Lego-ATC26]] §1–§2.1）：MoE 专家卸载的瓶颈在于 PCIe 4.0（32 GB/s）或 SSD I/O，而路由激活兼具全局长尾偏斜（Qwen3-MoE 前 10% 专家吸收绝大多数 token）与 token 级动态波动。GPTQ、AWQ 等**紧缩量化格式（Packed Format）**把不同比特交织在同一张量内，运行时升精度要么在显存同时保留多份副本（4-bit 与 8-bit 并驻比单份 8-bit 多占 50% 显存），要么丢弃旧张量并全量重传（Phi-3.5-MoE 单专家从 39.32 MB 升至 78.64 MB）。
4. **微缩放 FP4 存储格式与 Tensor Core 指令集的代际鸿沟**（[[TensorBridge-ATC26]] §1、§3.1）：线性投影与 FFN GEMM 占 Decode 耗时 70% 以上。NVFP4（4-bit E2M1 + `group-16` E4M3 块缩放 + FP32 全局缩放，均摊约 4.5 bits/权重）已成为生态标准并由 Blackwell 原生支持，但广泛部署的 Hopper GPU（H100/H200）`WGMMA` 仅支持 FP8 操作数。回退至 NVFP4A16（MARLIN）会错失 2 倍 FP8 Tensor Core 算力（1979 vs 989 TOPS）；离线转存 FP8 会使权重流量与显存翻倍；若采用基于查找表（LUT）的 CUTLASS 反量化，在 `group-16` 粒度下 8 项 FP8 LUT 自身即引入额外 4 bits/权重开销，总带宽退化为 8 bits。
5. **非对称向量量化导致万亿级写时构图 DRAM 爆炸**（[[UBASE-ATC26]] §1–§2.2）：面向万亿级向量检索（生产集群达 1.17 万亿向量、5.1 PB），传统量化方案（如 RaBitQ 与 Elasticsearch BBQ）属于**非对称量化**——仅在查询时压缩数据向量，而图索引构建（DiskANN/Vamana）和段合并需高频计算“数据对数据”的成对距离，仍须在 DRAM 中保留全精度向量（Customer E 构图峰值内存高达 27 TB，击穿 13.8 TB 物理 DRAM 预算）。
6. **任意精度组合与边缘加速器的非对称位宽缺口**（[[ADAngel-OSDI26]] §1–§3）：边缘侧 APQ（如 W2A8/W4A8）让权重低比特、激活高精度，GEMM 遂变成两个操作数位宽不同的 mpGEMM；而 Jetson AGX Orin 一类边缘 SoC 的 Tensor Core 只支持 $\{1,4,8\}$ 位的**对称**精度对。三条软件绕道各有代价：padding 把权重上提到 8 bit，M=1 的 decode 上 **93.75%（15/16）** 的计算周期被零填充浪费；LUT 的内存开销随位宽组合爆炸；bit-disaggregation（1-bit 位平面 + BMMA）在 W4A8 下把算术次数放大 $W_b \times A_b = 32$ 倍，且 int32 部分积使每 block 共享内存占用高 32×。更根本的是 prefill/decode 之间、prefill 长度 8、decode batch 16、权重位宽四个维度的交叉点**全部随 shape 移动**（§3，图 4、图 5），因此「选一种静态策略」这一范式在 APQ 下必然次优。
7. **非线性算子成为量化链路上的新主瓶颈**（[[IntAttention-MLSys26]] §2.2）：把 QKᵀ 与 PV 换成 INT8 之后，`dequantize → softmax → requantize` 这段在注意力时间里的占比从 FP32 下的 13%–19% 升到 **57%–65%**——GEMM 加速得越彻底，它越像瓶颈。而商用边缘芯片（Armv8 CPU）只提供高效的整数通路，BF16/FP16/FP8/FP4 既不被普遍支持也不省电，因此这段浮点回退无法靠「换一种低精度浮点」绕开。
8. **精度档位冻结在部署时刻**（[[MorphServe-MLSys26]] §1、[[DriftBench-MLSys26]] §1.1–§1.2）：静态量化把精度损失变成永久代价——INT4+AWQ 在低负载期也持续掉分；KV 压缩与驱逐用固定启发式，且与 GQA/MLA 这类注意力变体兼容性差。反向的问题同样棘手：权重与输入冻结、只把硬件与精度从 H100/FP16 换成 B200/FP8，AdvBench 520 条上有 23.85% 的 prompt 发生功能翻转，而净不安全率只变 +1.15%——平均指标看不出这类漂移，通用的输入输出监控也看不出（Evidently 在同一迁移上只报出 2% 的 embedding 偏移且零告警）。

---

## 核心机制与技术分类谱系

五篇 ATC 2026 工作分别针对前五类断点，在**异构精度解耦、同态/对称压缩域计算、位平面增量混合精度、编码域指令桥接**四个维度形成谱系；[[ADAngel-OSDI26]] 补上第六类断点所需的第五个维度——**位划分参数化与执行策略选择**；第 7、8 类断点则由**分配单元的重排、训练期补偿、分片对齐、非线性整数化与运行时档位**五条新路径回应：

### 1. 异构精度解耦与非对称 KV 修正（[[JetFire-ATC26]]）

[[JetFire-ATC26]] 的核心洞察是**“定位主导 token”与“精确计算输出”对 KV 精度的需求本质不同**，且 Key 与 Value 误差的数学传播路径存在非对称性（§4.3）：
- **重 Key 轻 Value 的非对称压缩（K3V2）**：Key 误差 $\Delta$ 经 Softmax 指数放大并同时影响所有注意力权重与 Top-$k$ 选择（质量下界满足 $M(\hat{T}) \ge e^{-4\Delta} M(T^*)$），而 Value 误差 $\varepsilon_V$ 仅以线性形式进入输出且不影响排序。因此 GPU HBM 采用 **K3V2**（64 元素分组，每 token 仅约 16.5 KiB 级压缩）或 K4V4（128 元素分组）保存全序列近似副本，Host DRAM 保存全精度 BF16 副本，通过逻辑块表索引对齐的双分页 KV 池杜绝状态分歧（§5.2）。
- **Approximate-then-Correct（ATC）与三级流水掩蔽（§4、§6）**：Decode 时 GPU 稠密扫描全部 $S$ 个低精度 token 计算近似输出 $\hat{\mathbf{o}}$ 并选出 Top-$k$（默认 $k=256$）；Host CPU 仅针对选中索引读取全精度 KV 计算局部精确输出 $\bar{\mathbf{o}}_{\mathrm{new}}$，由 GPU 按 $\mathbf{o}_{\mathrm{final}} = \hat{\mathbf{o}} + W(\bar{\mathbf{o}}_{\mathrm{new}} - \bar{\mathbf{o}}_{\mathrm{old}})$ 合并修正并保留低精度尾部。借助 Prefill 异步写回重叠（O1）、CPU 修正与 GPU Value 扫描重叠（O2，45 µs/层被掩蔽在 421.2–777.3 µs GPU Value 窗口内）及 Decode CUDA Graph 融合（O3），将修正代价移出关键路径。

### 2. 全生命周期同态与对称压缩域计算（[[HACK-ATC26]]、[[UBASE-ATC26]]）

这两项工作分别在 LLM KV Cache 与十亿/万亿级向量索引上实现了**无需全精度还原的压缩域直接计算**：
- **KV Cache 同态展开与两项免开销结构优化（[[HACK-ATC26]] §4–§5）**：
  - 将 KV 从 Prefill 生成、NCCL 网络传输、Decode 缓存到注意力矩阵乘全程保持非对称 **INT2**（分区 $\Pi=64$，随机舍入降低偏差），仅对即用即弃的 $Q$ 与概率矩阵 $P$ 采用 **INT8**。在融合 Triton 内核中，将读取的 2-bit KV 于**片上高速内存**解包为 INT8 后交由 INT8 Tensor Core 执行同态矩阵乘展开式，消除每步迭代逐元素反量化回 BF16 的惩罚。
  - **累加消除（SE）**：预计算并缓存固定分区的整数和 $\sum_z b'_{zj}$（仅占 GPU 显存 2.2%–2.7%），将 Decode epilogue 复杂度从 $10(d_h + L_{KV}) + 2 d_h L_{KV}$ 降至线性的 $10(d_h + L_{KV})$。
  - **末块重量化消除（RQE）**：由于 $V$ 沿序列维 $L_{KV}$ 分区，将未凑满 $\Pi$ 个 token 的末尾 $V$ 块留在小型 BF16 缓冲（占显存 0.24%–0.51%）直接计算，满块后再一次性量化为 INT2，避免历史列反复反量化与精度漂移。
- **全量化域对称向量原语 SymRaBitQ（[[UBASE-ATC26]] §4）**：
  - 相对聚类质心对归一化残差进行正交旋转并编码为 $B$-bit 整数格点码 $z_x = (\bar{\pmb{x}}, \bar{\pmb{x}}_0, \gamma_x, \rho_x)$，通过编码域内积公式直接估计任意两存储向量间的内积与平方 $L_2$ 距离（1-bit 版本以高概率满足 $O(1/\sqrt{D})$ 误差界，Theorem 1）。
  - 基于 $B=5$ 的 $\mathrm{SymDist}_5$，DiskANN/Vamana 构图、段合并与 IVF $k$-means 聚类全部在量化域完成，彻底移除写时全精度 DRAM 副本；在线检索采用 **1-bit `vpopcntq` 粗筛前沿 + 5-bit 精排**，并与记录级无锁缓存 VeloCache 及协程异步 SSD 遍历协同。

### 3. 位平面粒度渐进混合精度（[[MoE-Lego-ATC26]]）

[[MoE-Lego-ATC26]] 将“目标精度”提升为一等系统执行维度，构建了围绕共享嵌套位平面制品的全栈协同：
- **路由对齐与嵌套位平面量化器（PAQ，§4）**：先统计 256 条长序列上的专家激活频率先验 $r_{\ell,e}$，剔除极冷尾（$r_{\ell,e} < 5 \times 10^{-4}$）并以 $r_{\ell,e}^{0.5}$ 加权筛选校准集，避免冷专家梯度退化为噪声；随后按权重敏感度 $h_i$ 沿二叉树加权二分逐位追加 LSB 构建**严格嵌套（nested）**聚类 LUT，并转置为按 MSB 到 LSB 连续存储的 plane-major 位平面（同平面内交织 SwiGLU 的 gate/up 权重），使精度升级变为零重复的增量扩展传输。
- **分级精度调度与真降级（GPS，§5）**：利用相邻层残差相关性做 Lookahead 路由预测，通过基于排名的配额分配（RQA，如 `2/2/4` 分配至 8/6/4-bit）优先预取基础平面；显存受压时执行**真降级（True Demotion）**——仅释放尾部扩展平面、保留基础平面（零 PCIe 写回）；真实路由产出后触发位平面级 JIT 增量补偿。
- **VMM 显存管理与 GPU 端精度桶执行（PGE，§6）**：利用 CUDA VMM 将非连续物理页映射为连续虚拟视图防止碎片；由 GPU 核函数直接通过前缀和压缩构建各层各精度桶（Precision Buckets），按“专家当步最高请求精度”聚合执行融合 SwiGLU 内核，使内核启动数仅随活跃精度档位数而非活跃专家数增长。

### 4. 寄存器编码域指令桥接与微架构调度（[[TensorBridge-ATC26]]）

[[TensorBridge-ATC26]] 在保持磁盘上标准 NVFP4 checkpoint 不变的前提下，把反量化彻底移出关键路径：
- **编码域浮点乘法近似（FPMA）与次正规数转换（SNC，§3.3、§4.2）**：利用正规数满足 $\log_2(1+M) \approx M$ 的性质，将 E2M1 负载与 E4M3 缩放因子的乘法近似转化为 32-bit CUDA Core 整数加法器单指令并行的 4 通道字节整数加法 $\widetilde{s}_{\text{FP8}} + (q_w \ll 2)$。加载时将除 6 防溢出偏置与 FPMA 偏置合并为常数 $\Delta = \text{0x1C}$ 预折叠进 E4M3 缩放因子（因子 6 吸收进全局 FP32 缩放因子；极少数低于 `0x1C` 的缩放组置零，测试模型均低于 1%）；通过 **SNC** 重编码次正规数 `0.5` 与真零标记，运行时配合 `prmt` 直接在紧缩 32-bit 字上生成零掩码。
- **转置映射、Dual-MMA 布局与三级流水掩蔽（§4.3–§4.6）**：因 Hopper `WGMMA` 仅允许 $A$ 操作数来自寄存器、要求 $B$ 来自共享内存，在 CTA 层将逻辑乘法重写为 $Y^T = W X^T$，使寄存器内构造的 FP8 权重绑定至 $A$ 操作数；加载期按 **Dual-MMA** 预交织相邻两个 `k=32` 子迭代的半字节使 S2R 指令减半；Consumer Warp Group 采用 **Issue-First** 错峰调度（$k$ 发射 `WGMMA`、$k+1$ 执行 FPMA、$k+2$ 执行 S2R），并基于波次填充率 $f$ 在 Data-Parallel 与 Stream-K 调度间自适应切换。

---

### 5. 位划分参数化与离线穷举查表（[[ADAngel-OSDI26]]）

[[ADAngel-OSDI26]] 不提出新的量化格式，而是把「给定 $(W_{bit}, A_{bit})$ 组合如何落到硬件」变成可穷举的参数空间：
- **DPR 三段模型（§4.2）**：Decomposition 按位划分方案 $P_A=(q_1,\dots,q_m)$ 把矩阵按比特切成逻辑分量，再上提到最小可容纳它的原生位宽（Orin 上 $H=\{1,4,8\}$）；Partial Product 让所有分量落到同一类原生指令，但每个部分积都是 int32；Reconstruction 用分配律合并。于是「策略设计」降维为「选位划分方案」：$P=(A_{bit})$ 是 padding，$P=(1,\dots,1)$ 是 bit-disaggregation（1-bit BMMA），$P=(4,4)$ 是 Split（INT4 Tensor Core，一次 $(2M,N,K)$ GEMM）。
- **中间态就是成本函数**：Bitwise 需 $4\cdot(8W_b)\cdot T_M T_N$ 字节 int32 中间态，Split 只需 $4\cdot 2\cdot T_M T_N$，W4A8 下**减少 16×**——这解释了 Split 为何只在「中间 M」区间胜出。
- **有界空间 ⇒ 穷举可行（§4.4）**：Llama-3-8B 全模型只有 **4 种** $(N,K)$，只有 M 随序列长度与 batch 变化。对 $M\in[1,8192]$ 离线 profile 每个候选 kernel，得到 `workload → 函数指针` 的 Oracle Policy Map（4 类型 × 8192 个 M × 8 B ≈ **256 KB**），运行时零决策开销（调度总计 **< 3 ms**）。
- **效果与代价**：相对 ABQ-LLM 的 prefill 峰值 **448.69×** 对应对手撞共享内存墙的退化（TTFT 约 39.4 分钟），信息量低于相对 TensorRT-LLM 的 1.17–2.38× 与 decode bs=1 的 **1.95×**；代价是离线 profile **约 5.7 小时、1.7 GB 峰值内存**，且所有分解后的权重都物化在全局内存（峰值 18.80 GiB ≈ Orin 的 31.5%）。

### 6. 分配单元的迁移：输出特征、块缩放因子与 KV 通道（[[MixLLM-MLSys26]]、[[ScaleSearch-MLSys26]]、[[Kitty-MLSys26]]）

前五节的分配单元始终是「层」或「张量」；下面三篇把单元继续拆细，且各自找到了一处**已经付过钱、却没被使用的自由度**：

- **输出特征（输出通道）维**（[[MixLLM-MLSys26]] §3.1.1–§3.2）：高显著权重在很多线性层里沿输出通道成簇而非随机散落，于是混合精度可以做成结构化的——8-bit 与 4-bit 通道是不相交的子问题，可并行发射、各自写回同一输出张量。显著度按**对模型最终 loss 的影响**全局排序（保留一阶项，二阶用 blocked Fisher），因此同一预算下各层拿到不同的 8-bit 比例。最终配置 W4.4A8（10% 的 8-bit 通道 + 8-bit 激活）的理由是计算强度 `I = 2MNK / (M·K·B_act + K·N·B_weight)`：激活从 8 降到 4 位只把 `I` 提升 5.88%，权重从 8 降到 4 位提升 80%。系统侧靠两步反量化（先把权值反量化成 `(Wq − z)` 与 int8 激活在 int8 Tensor Core 上乘，再乘逐组 `sa·sw`）与快速 I2F（以 `0x4b400000` 为 bias 覆盖 2^23 个连续 int32，`k` 上限 128 恰好对上 group 128）把非对称 + group-wise 的组合压回 int8 通路；Llama 3.1 70B 的 PPL 增量从约 0.5 压到 0.2 以内，相对 torch float16 平均 1.90×（W4A8）。
- **块缩放因子的尾数位**（[[ScaleSearch-MLSys26]] §4）：NVFP4 是唯一把缩放因子存成 8-bit E4M3 浮点的微缩放格式，而工业界默认取 `s = absmax(x)/6`，只保证最大幅值项可表示。把 `s` 的位模式当整数加偏移 `f ∈ [-2, +6]` 就能在同一块上搜索更优缩放：块内 MSE 在 NVFP4 上降 27%、MXFP4 上只降 8%（UE7M0 的可表示缩放值太稀疏，多数块选 0 偏移）。代价是量化本身慢 1.74×（2048×2048 上 0.0258 → 0.0449 ms），注意力量化后吞吐仍是基线的 98.3%（非因果）/97.5%（因果）。它的消融还给出一条排序：混合精度 KV cache 是单项最重要，缩放搜索的单项收益反而最小。
- **KV 的通道维**（[[Kitty-MLSys26]] §3.1–§4.1）：2-bit KV 掉点的原因不是整份缓存均匀退化，而是少数通道——Key 的通道间幅度极不均匀，且逐通道量化到 INT2 时少数通道一量化就引入大误差。于是把 12.5%（Kitty）或 25%（Kitty-Pro）的通道抬到 INT4、其余保持 INT2。系统难点是混合精度页的访问模式：同页里既有 2-bit 又有 4-bit 通道会退化成散读，解法是把每个混合页拆成 `Tensor_2bits`（全部通道的低 2 位）与 `Tensor_High 2bits`（被提升通道的高 2 位）两张统一 2-bit 张量，再用 `Boost_IDX` 做逻辑通道到物理偏移的映射（未提升通道填空哨兵）。相对 KIVI-K2V2* 平均高 5.17 分，同显存预算下 batch 放大 8×、吞吐达 FP16 基线的 2.1–4.1×。

### 7. 精度补偿移入训练动力学与数据流（[[CAGE-MLSys26]]、[[FP8-Flow-MoE-MLSys26]]）

前六节都在推理侧处理「压缩后如何执行」，这两篇把精度损失的处理放回训练期，且处理对象不同——一个改更新的动力学，一个改数据流的格式：

- **把量化误差写进更新方向**（[[CAGE-MLSys26]] §3）：STE 把量化算子的 Jacobian 换成单位阵，等价于一个 error-feedback 过程，只在 Hessian 为单位阵时精确。CAGE 的判断是 QAT 的目标本身写错了——量化不可逆，`∇f(Q(x)) = 0` 对任何量化点都不成立，正确提法是 λ-Pareto：`∇f(x*) = λ·(Q(x*) − x*)`，即梯度方向与「朝格点走」的方向互相抵消。落地就是把 `λ_t (x_t − Q(x_t))` 加在优化器更新之后（解耦而非耦合，避免 Adam 二阶统计量把 Pareto 平稳方向预条件掉），并配静默期与线性斜坡（`s ∈ [0.8, 0.95]`、`λ ∈ [1, 2.5]`）。效果是 **W3A3 的 CAGE 优于 W4A4 的 QuEST**，4-bit 参数效率相对此前 SOTA 提升超过 10%、2-bit 超过 20%。
- **把 scale 的取值约束变成位操作的前提**（[[FP8-Flow-MoE-MLSys26]] §3.1）：二次量化误差的根源是同一批数值被按行与按列映射到两套互不重合的格点。若 scale 被约束成 2 的幂，行列两种量化只差一个**指数偏移** `D = T′ − T`，转置退化为改写 FP8 编码的指数位（再把块内 scale 统一到最大值防溢出）。于是整条专家路径可以一路留在 FP8，显式 cast 从 12 次降到 2 次（只在第一层分组线性与激活之间、以及反向第二层与 combine/dispatch 之间回落 BF16）。相对 BF16 基线 +6%/8%/16%（EP8/EP16/EP32），相对 blockwise 配方最高 +21%；EP32 时两种基线都 OOM 而本方案仍能跑完；显存比 BF16 少约 8 GB、比 blockwise 少 16.5 GB。
- 两篇的边界恰好互补：CAGE 的收敛保证依赖「量化误差是光滑势函数梯度」这一假设，真实 round-to-nearest 处处不连续，必须代之以带退火的光滑替代，且预训练只测到 800M 参数；FP8-Flow-MoE 所有端到端实验都**关闭了计算-通信重叠**以隔离计算效率，而生产 MoE 训练恰恰靠 1F1B 把 AllToAll 藏进计算里，这会让 6%–16% 的端到端提升偏乐观。

### 8. 分片格式与量化块边界的对齐（[[veScale-FSDP-MLSys26]]）

量化在分布式训练里会被**分片格式**卡死，这一点在前几节的单卡视角下看不到：块量化（DeepSeek-V3 的 FP8、8-bit Adam）要求一个量化块完整落在单卡上，否则各设备的块缩放因子要跨设备交换；而 FSDP 只有两种粒度——元素级（丢掉形状与步长，Muon/Shampoo 这类矩阵优化器直接失效）与行级均匀切分（无法保证与量化块边界对齐）。[[veScale-FSDP-MLSys26]] 把分片粒度提升为 DTensor 的一个 placement：RaggedShard 有两个自由维度（不可再分的原子块形状、每设备持有的块数），取量化块形状时块边界与分片天然重合——8-bit Adam 用 32×32 块、矩阵参数按 32 行粒度，每卡在自己 local shard 上独立量化、零通信。

剩下的代价从「能不能量化」变成「变长分片怎么塞进等长通信 buffer」：该布局规划可从 Partition 问题归约，因而是 NP-hard，论文用 DP 启发式（复杂度 `O(|T|²m log E log(|T|m))`）在初始化时算一次、耗时少于 0.3 秒。端到端在 MoE 上比所有基线高 11%–66%、峰值显存降 16%–30%。消融最能说明性质——关掉 RaggedShard 不是变慢，而是**写不出 8-bit Adam**。代价是 padding 的阶梯：1×/16× 行粒度下全程低于 3%，128× 粒度时 GPT-OSS 因把所有专家融成单个张量而出现最高 18% 的尖峰。

### 9. 非线性路径的整数化与量化的无损后缀（[[IntAttention-MLSys26]]、[[Shannonic-MLSys26]]）

前八节压缩的都是线性层的位宽，这条链路的两端却各留了一段未处理的空间：

- **压缩区间内部的非线性算子**（[[IntAttention-MLSys26]] §2.2、§3）：`dequantize → softmax → requantize` 在 INT8 GEMM 下占注意力时间 57%–65%。IndexSoftmax 把它彻底整数化：先算 `m − A` 而非 `A − m`，让指数参数非负并落进 `[0, c]`，裁剪后用一个固定 32 项 UINT8 LUT 查表，再按 UINT8（255 缩放，而非 INT8 的 127）做整数归一化。与 EXAQ 的差别是**不需要按张量动态定裁剪**：固定 `(b, c) = (5, 6.6)` 在 3 个语言模型与 3 个视觉模型上通用，同样 32 字节预算下 UINT8 的 32 项表比 INT3 的 8 项表分辨率高 4 倍。RK3588S2 上相对 FP16 2.1–3.7×、相对 quant-only 1.6–2.0×，每次注意力迭代能耗降到 39.18%；被替换的那段占比从 58%–65% 降到 14%–22%。
- **压缩之后仍然存在的残余冗余**（[[Shannonic-MLSys26]] §3–§4）：量化到 INT8 之后离散符号分布仍高度不均——Llama-3.1-8B 一个 420 万元素的 INT8 权重张量熵只有 5.307 bit/symbol。tANS 能逼近熵，但表随状态数与字母表一起涨（8-bit 符号要 L ≥ 1024、4–16 kB）；Shannonic 改为「256 个值切成 16 个连续区间 + 128 状态 tANS 编码区间下标 + 定长偏移」，编解码状态合计 530 B，同一张量上给出 5.336 bit/symbol（比 tANS 的 5.592 低 4.6%，量化损失从 0.285 bit 降到 0.013 bit）。这一层是**无损**的，因此与前面所有位宽决策正交并可叠加：INT8 + Shannonic 得到 4.38 bit/weight，在体积与精度上都胜过 4.50 或 5.00 bit/weight 的 INT4 分组方案。
- 合起来的含义是量化收益不再只由「位宽」定价，而由「位宽 × 熵 × 链路速度」共同定价——Shannonic 的判据 `CSR/R_link + 1/R_enc + 1/R_dec < 1/R_link` 说明只要链路比编解码器慢，压缩就赚；IntAttention 的判据则是「整数通路之外是否还有浮点回退」。

### 10. 精度档位的时间维度：可逆切换、自动编排与跨栈判据（[[MorphServe-MLSys26]]、[[OPTIKIT-MLSys26]]、[[DriftBench-MLSys26]]）

第 8 类断点由三篇分别从「能不能回退」「谁来编排」「怎么判定能不能上线」三个角度回应：

- **让压缩可逆**（[[MorphServe-MLSys26]] §4）：MorphServe 把粒度压到 token 级——在一次请求的解码过程中临时替换若干层，前面的 token 仍由全精度层生成，压力过去再换回，精度损失因此被限制在单请求的一小段 token 上。换层顺序由离线 LIS（层自身变换强度 LTS、替换后输出偏移 LRS、模型级退化 MDS，权重 `α1 = α2 = 0.25`、`β = 0.5`）排序，运行期只查表；执行上是**同地址原地替换**（Llama 2 7B 单层 FP16 0.4 GB / INT4 0.1 GB，PCIe Gen4 的 26–28 GB/s 下含重构约 6 ms，可被解码完全覆盖）。省下的显存直接变成 KV 块（KVResizer 只扩不缩），两个杠杆于是联动。相对全精度 SLO 违规降 92.45%、P95 TTFT 快 2.9–15.7×，精度只退 0.51%–3.82%（静态量化是 2.34%–9.47%）。
- **让编排可复现**（[[OPTIKIT-MLSys26]] §3–§4）：企业侧的瓶颈是流程而非算法——量化 recipe 本身是公开的，稀缺的是「在给定 GPU 预算下把压缩、精度校验、性能基准、运行时调参串成可审计流水线」。OPTIKIT 把一次优化建模成六个有序 stage，用稳态回归（`r_i = α + β·c_i`，`|β − 1| ≤ τ_β`、`τ_β` 取 0.02–0.05 判稳态）搜索最高可持续速率，用带 SLO 罚函数的 TPE 调部署参数。最能说明问题的是四档归因：仅调优（不动权重）在严格 SLO 下就有 **1.33–1.55×**，而端到端最多 2.8×——相当一部分收益此前被混算进「压缩」。
- **让上线判据可测**（[[DriftBench-MLSys26]] §1.1–§4.3）：把权重与输入冻结、只换硬件/精度/框架，输出仍会变。DriftBench 用 105 个配置 × 2,257 条 prompt（236,985 条问答对）测**翻转率**而不是准确率：生产案例里 23.85% 的 prompt 翻转，而净不安全率只变 +1.15%——这个差就是「量化后平均指标没掉」这句话掩盖的部分。负载选择本身也是结论：math 16.74% 对 code 0.09%，相差 186×。它把配置分成系统性（硬件/精度，漂移可学可外推）与特异性（框架/模型，只能逐配置实测）两类，PRI 的留出维 R² 从硬件的 0.909 掉到模型的 0.118。

三者叠起来的含义是：MorphServe 的 token 级回退兑现了本页「开放挑战」里「在线闭环位宽调节器」的一半，DriftBench 说明这种调节需要一条上线判据，OPTIKIT 说明判据的每一圈都有实打实的 GPU 小时成本。

## 跨论文显式对比与设计权衡

| 维度 | [[JetFire-ATC26\|JetFire]] | [[HACK-ATC26\|HACK]] | [[MoE-Lego-ATC26\|MoE-Lego]] | [[TensorBridge-ATC26\|TensorBridge]] | [[UBASE-ATC26\|UBASE]] |
|---|---|---|---|---|---|
| **压缩对象** | LLM KV Cache | LLM KV Cache | MoE 专家权重 | 稠密/MoE 线性层权重 | 十亿/万亿级向量数据 |
| **核心瓶颈** | HBM 容量与 Decode 带宽 vs 长上下文检索精度 | 分离式推理 KV 跨网传输与逐迭代 BF16 反量化 | Host–GPU / SSD 专家卸载 I/O 与动态精度切换 | Hopper `WGMMA` FP8 执行与 NVFP4 存储代际鸿沟 | 写时全精度构图 DRAM 爆炸与 SSD 缓存粒度失配 |
| **量化格式与位宽** | 分组非对称量化（如 K3V2 / K4V4）+ Host BF16 | 存算全程非对称 INT2（$\Pi=64$）+ $Q,P$ INT8 | 嵌套梯度感知位平面 + 聚类 LUT（动态 4/6/8-bit） | 标准 NVFP4（约 4.5 bits/权重）编码域转 FP8 | 对称正交格点码 SymRaBitQ（1-bit 粗筛 + 5-bit 精排） |
| **关键系统/内核协同** | 索引对齐双分页池、ATC Top-$k$ CPU 修正、O1–O3 重叠 | 矩阵乘同态展开、SE 缓存和、RQE 末块 BF16、片上解包 | Plane-major 布局、True Demotion、CUDA VMM、GPU 精度桶 | $Y^T=WX^T$ 转置、Dual-MMA 预交织、Issue-First、Stream-K | 编码内积构图、SIMD `vpopcntq`、VeloCache 与协程异步 |
| **精度/召回表现** | LongBench 降 0.3–0.4 分；NIAH 96.5%–100% | 平均精度降 1.24%（$\Pi=64$），全 34 组测试胜过 CacheGen/KVQuant | 动态平均 5.5 bits（`2/2/4`）PPL 优于静态 6-bit | 零样本均分 71.98%（仅比 BF16 低 0.28 个百分点） | $B=5$ 保留超 98% 距离精度，Recall 损失小于 0.01 |
| **代表性性能收益** | 较 TurboQuant 快 1.3×–3.0×、较 NEO 快 1.4×–2.7× | 平均 JCT 较 BF16 降 59.3%–70.9%、较 CacheGen 降 37.4%–48.5% | 动态切换较 GPTQ 快 2.63×–9.76×；端到端 Decode 2.83× | GEMM 较 Marlin 快 2.62×、较 cuBLAS BF16 快 1.91× | Cohere 100M 构图内存降 80%、提速 48%；1.07T 延迟降 221.6× |

### OSDI 2026 增量证据：从「压缩格式」到「执行映射 + 部署档位」

| 维度 | [[ADAngel-OSDI26\|ADAngel]]（执行映射） | 部署侧低精度证据（[[ECHO-OSDI26]] / [[Wang-Hybrid-MoE-Serving-OSDI26]] / [[Kairox-OSDI26]]） |
|---|---|---|
| **关键机制** | DPR 位划分 + 离线 Oracle Policy Map + 查表 | 分层豁免量化（indexer 与首尾层保 FP8/BF16）、FP8 GEMV post-scaling、与 CPU/GPU 分工联合决策 |
| **可量化账本** | Llama-3-8B 仅 4 种 $(N,K)$；profile 5.7 h；表 256 KB | DeepSeek-V3.2 的 MoE 参数占 HBM **60% 以上**；8×H20（AWQ）剩 4.1M token、8×H200（FP8）剩 5.2M token |

**印证与演进**：ATC 2026 的「非对称精度」原则（[[JetFire-ATC26]] 的 K3V2）在 OSDI 2026 被抬到**层粒度**——[[ECHO-OSDI26]] 用 4-bit AWQ，但把 indexer 与第 0/1/2/60 层排除在量化之外（§6.1），「哪些部分绝不能低精度」成为逐层标定的变量。量化同时进入**容量账本**阶段：稀疏注意力降低计算却**不降低 KV 体积**（还多出 indexer 的 K cache），量化省下的容量直接决定有效 batch（GPU 池压到 110K token 时 ECHO 相对 SGLang 的收益从 2.15× 升到 4.12×）；[[Wang-Hybrid-MoE-Serving-OSDI26]] 的「KTransformers 跑 INT4 ≈ 本文跑 FP8」则说明低比特不再免费，要与 CPU/GPU 分工联合定价。

**冲突与反转**：(a) [[Kairox-OSDI26]] 指出量化把瓶颈从 I/O 推向 compute——权重已可驻留、算力受限时继续降位宽不再有收益，与 ATC 2026 中「低比特 = 释放带宽」的单向叙事相反；(b) 「位平面」在 [[MoE-Lego-ATC26]] 是**存储格式**（嵌套位平面 + plane-major，换取运行时零重传），在 [[ADAngel-OSDI26]] 里却是**执行分解**（$P=(1,\dots,1)$ 的 Bitwise），而后者证明它在长 prefill/大 batch 下因 int32 中间态撞上共享内存墙（占用 32×、每 SM 仅 3 个 block）——同一概念在存储维度成立、在执行维度有明确反例；(c) ADAngel 对 Marlin 式静态特化的批评也适用于 ATC 2026 各篇的**离线静态标定**（`2/2/4` 配额、$f\le0.75$ 切换阈值），只是它把静态性搬到了「按 M 查表」，并未闭环。

### 精度决策的落点矩阵

前两张表按「一篇工作一组列」比较机制；把上面十节按**决策落在数据的哪一部分**重新排列，会看到一条更连贯的迁移路径——从「整个张量一个位宽」到「每个输出通道、每个缩放因子、每个分片边界都有自己的位宽」：

| 落点 | 决策单元 | 代表工作 | 关键机制 | 可量化收益 | 边界与代价 |
|---|---|---|---|---|---|
| 权重/激活位宽 | 输出通道 × 全局 loss | [[MixLLM-MLSys26\|MixLLM]] | 全局显著度排序 + 两步反量化 + 快速 I2F | PPL 增量 0.5 → 0.2 内；W4A8 相对 float16 1.90× | 单层微基准，无端到端 serving；只测到 batch 1024 |
| 块缩放因子 | 块（16/32 元素）的 E4M3 位模式 | [[ScaleSearch-MLSys26\|ScaleSearch]] | 位模式整数偏移搜索 `f ∈ [-2, 6]` | 块内 MSE −27%（NVFP4）；注意力量化吞吐 97.5%–98.3% | 量化本身慢 1.74×；无 Blackwell 实测数字 |
| KV 通道精度 | 通道级 top-κ | [[Kitty-MLSys26\|Kitty]] | 混合页拆两张 2-bit 张量 + `Boost_IDX` | 相对 KIVI-K2V2* 平均 +5.17；batch 8× | 重要性只用平均幅值启发式 |
| 训练期梯度 | 优化器更新项 | [[CAGE-MLSys26\|CAGE]] | λ-Pareto 修正 + 静默期斜坡 | W3A3 优于 W4A4 QuEST；2-bit 参数效率 +20% | 理论依赖光滑替代；预训练封顶 800M |
| 数据流格式 | 阶段边界 | [[FP8-Flow-MoE-MLSys26\|FP8-Flow-MoE]] | 2 的幂 scale + 位操作转置 | cast 12 → 2；相对 BF16 +6%–16% | 关闭重叠；EP32 一档是对手 OOM |
| 分片边界 | shard × 量化块 | [[veScale-FSDP-MLSys26\|veScale-FSDP]] | RaggedShard + 布局规划 DP | 峰值显存 −16%–30%；MoE 端到端 11%–66% | 不对齐则「写不出 8-bit Adam」 |
| 非线性算子 | softmax/归一化 | [[IntAttention-MLSys26\|IntAttention]] | 整数裁剪 + 32 项 UINT8 LUT | 2.1–3.7×；注意力量化段 65% → 22% | 需离线选定 `(b, c)`；依赖整数通路硬件 |
| 量化后的残余熵 | 区间下标 + 偏移 | [[Shannonic-MLSys26\|Shannonic]] | 16 区间 + 128 状态 tANS | INT8 + 4.38 bit/weight 胜过 INT4 的 4.50 | 增益依赖链路慢于编解码器 |
| 运行时档位 | 层 × token | [[MorphServe-MLSys26\|MorphServe]] | 同地址原地换层 + KV 扩缩 | SLO 违规 −92.45%；精度退化 0.51%–3.82% | 需预载全部精度变体到 pinned 内存 |
| 上线判据 | 配置级 | [[DriftBench-MLSys26\|DriftBench]] | 翻转率 + PRI 回归 | 硬件留出 R² 0.909 | 确定性解码前提；留出维样本量小 |

### 核心共识与技术演进

1. **分级精化（Progressive Refinement）成为 I/O 与精度两难的通用解法**：[[JetFire-ATC26]] 用 K3V2 扫描定位 Top-$k$ 后在 CPU 端全精度修正（64.1% 索引召回即达 97.7% 质量召回）；[[UBASE-ATC26]] 用 1-bit `vpopcntq` 扩展前沿后再以 5-bit $\mathrm{SymDist}_5$ 精排；[[MoE-Lego-ATC26]] 则优先保证 MSB 基础位平面驻留并按预测权重按需补拉扩展位平面。三者共同证明了在带宽或容量受限系统中，“极低成本粗排/兜底 + 稀疏或增量高精度精化”远优于全局统一位宽。
2. **物理数据布局由计算与传输微架构反向定义**：五篇工作均打破“先定数学量化格式、再适配系统执行”的分层边界。[[TensorBridge-ATC26]] 用 Dual-MMA 半字节预交织与 $Y^T=WX^T$ 转置适配 Hopper `WGMMA` 寄存器约束；[[MoE-Lego-ATC26]] 用 plane-major + gate/up 交织对齐单次 DMA；[[HACK-ATC26]] 沿 $d_h$ 切 $K$、沿 $L_{KV}$ 切 $V$ 以配合 SE/RQE 避免旧列重算；[[UBASE-ATC26]] 把首比特投影嵌入紧致记录结构体 $z_x$ 以对齐 VeloCache。
3. **位宽已不是自由变量：分配单元与缩放因子本身成为优化对象**：[[ScaleSearch-MLSys26]] 用缩放因子的尾数位、[[MixLLM-MLSys26]] 用输出通道、[[Kitty-MLSys26]] 用 KV 通道、[[veScale-FSDP-MLSys26]] 用分片边界——四者都没有提出新的数值格式，收益全部来自「把预算放到哪一部分数据上」。这与 ATC 2026 的位平面与位划分路线同源：位平面把「攒到哪个精度」变成增量传输，这里把「攒到哪些元素、通道或分片」变成分配问题。
4. **量化的收益必须与执行映射、乃至链路速度联合定价**：同一个压缩率在不同链路上可以反号。[[Semantic-Job-Search-Serving-MLSys26]] 实测 SmoothQuant 的静态 W8A8 在 0.6B cross-encoder 上质量基本保持，吞吐却只提升最多 10%，于是被明确否决（小模型的瓶颈不在线性层）；[[Privatar-MLSys26]] 指出权重量化不改 MAC 数，因此在本地算力受限的 VR 卸载里是最弱一档（Privatar 相对它 2.27×）；[[MoE-Serving-Tax-MLSys26]] 把 MoE 的账拆开——decode 的税几乎全部来自权重放大，量化正对症，而 prefill 的税来自 padding 与 straggler，量化无能为力。

### 关键分歧与设计张力

1. **消除反量化开销的三条路径及其硬件前提**：
   - [[HACK-ATC26]] 走**同态代数展开**路线，依赖 INT8 Tensor Core 与片上解包，无需全精度副本即可把 2-bit KV 收益同时兑现到网络、HBM 与计算；但 V100 一类无 INT8 Tensor Core 的老卡上 Prefill 不加速，且受 Triton 限制暂未能直用 INT4 算力。
   - [[TensorBridge-ATC26]] 走**寄存器编码域算术近似（FPMA）**路线，在 FP8 `WGMMA` 流水线阴影内完成 NVFP4→FP8 转换，但深度耦合 Hopper `m64nNk32` ISA 与 $S=132$ SM 拓扑。
   - [[JetFire-ATC26]] 保留**标准低精度扫描 + 稀疏全精度 Host 修正**，不改模型权重与计算图，但在 Host DRAM 增加 17%–26% KV 内存占用，且 O2 掩蔽窗口强依赖 PCIe Gen5（约 64 GB/s）与高端多核 CPU 的裕度。
2. **查找表（LUT）在缩放粒度上的适用分水岭**：[[MoE-Lego-ATC26]] 为非均匀权重分布保留了每专家聚类 LUT，因单个聚类表由较大权重块共享且可邻近交织进位平面，开销可控；而 [[TensorBridge-ATC26]] 明确指出在 `group-16` 超细粒度微缩放下，8 项 FP8 LUT 会带来额外 4 bits/权重开销并彻底抵消 4-bit 压缩收益，必须转向无表 FPMA；[[HACK-ATC26]]（`min-max` $\Pi=64$）与 [[UBASE-ATC26]]（正交旋转对称内积）同样避开查表以保证全链路吞吐与访存效率。
3. **制品兼容性、加载延迟与运行时灵活性的权衡**：[[TensorBridge-ATC26]] 坚守磁盘标准 NVFP4，把重编码与 Dual-MMA 重排推到加载期（Qwen3-14B 约 0.50 s），在频繁冷启动的 Serverless 场景留下额外开销；[[MoE-Lego-ATC26]] 为换取运行时零重传的位平面增量升级，彻底重构了离线制品格式；[[UBASE-ATC26]] 虽把全精度向量逐出主内存，仍需远端冷存储保留原始向量以应对质心重算或位数调整。
4. **极低比特下的异常值与边界脆弱性**：[[HACK-ATC26]] 的 2-bit min-max 对注意力沉降敏感（分区扩至 $\Pi=128$ 可再降 5.1%–9.2% JCT，但精度跌破基线）；[[TensorBridge-ATC26]] 为防字节溢出的 $\text{0x1C}$ 截断会把极小缩放组静默置零；[[UBASE-ATC26]] 的 $O(1/\sqrt{D})$ 误差界依赖高维条件，低维强各向异性或 99%+ 召回下全量化构图仍有不可逆剪枝风险。
5. **「更低比特」与「更强的非线性近似」是两条独立的天花板**：[[IntAttention-MLSys26]] 的收益不来自位宽，而来自把 GEMM 之外那段浮点回退消掉——GEMM 换成 INT8 后它占 57%–65%。这把量化研究的目标函数拆成两半：线性层的位宽，与非线性路径的实现代价。[[Shannonic-MLSys26]] 又加了第三半：位宽之后仍有约 5.3 bit/symbol 的熵没被利用，而这一层是无损的、可与任何位宽决策叠加。
6. **静态特化与在线回退各自缺一块**：ATC/OSDI 一侧（[[MoE-Lego-ATC26]] 的 `2/2/4` 配额、[[ADAngel-OSDI26]] 的离线 Oracle Policy Map、[[TensorBridge-ATC26]] 的 `f ≤ 0.75` 阈值）把最优性压在离线标定上；[[MorphServe-MLSys26]] 反过来把粒度做到 token 级，并证明可逆切换的代价可被解码掩盖（相对 LLM-PQ 弥补其 41.3% 的精度差距）。但 MorphServe 的触发阈值与 LIS 权重仍是离线标定，回退的**时机**没有闭环；[[OPTIKIT-MLSys26]] 的 30 个 trial 与 [[DriftBench-MLSys26]] 的每配置 4.8 GPU-hour 说明闭环的每一圈都有真实成本。

---

## 开放挑战

1. **权重与 KV Cache 量化的联合显存/带宽协同调度**：现有工作多将一侧视为静态背景——[[MoE-Lego-ATC26]] 与 [[TensorBridge-ATC26]] 专注压缩权重，[[JetFire-ATC26]] 与 [[HACK-ATC26]] 专注压缩 KV（后者仅默认搭配 FP8 KV）。在长上下文 MoE 服务中，专家缓存与膨胀的 KV Cache 直接争夺同一块 HBM 与 PCIe 带宽，如何建立联合精度与显存配额优化仍是空白。
2. **从静态离线标定走向在线闭环自适应控制**：[[MoE-Lego-ATC26]] 的 RQA 配额（`2/2/4`）、[[JetFire-ATC26]] 的修正窗口假设、[[HACK-ATC26]] 的分区大小（$\Pi=64$）、[[TensorBridge-ATC26]] 的 Stream-K 切换阈值（$f \le 0.75$）与 [[UBASE-ATC26]] 的过滤阈值均依赖离线静态设定；面对并发突变与 SLO 抖动，仍缺乏基于实时队列深度与带宽观测的闭环位宽调节器。
3. **profile 驱动的位宽调度存在「模型 × 芯片 × shape」的乘积债务，而位宽正在变成服务级旋钮**：[[ADAngel-OSDI26]] 对单个模型、单块芯片就需约 5.7 小时 profile，而 LoRA 热插拔、多模型共存与 SoC 碎片化会把该成本乘上模型数与芯片数，论文只给出「同平台同 $(N,K)$ 可复用」的定性说法。[[ECHO-OSDI26]] 已把「哪些层不量化」当作精度保险，[[Wang-Hybrid-MoE-Serving-OSDI26]] 把 Q4_K_M 与 FP8 当作可切换部署档位，二者都需要在线回答「当前 HBM 余量与 SLO 下用哪一档」。把查表扩展到 (模型, 硬件, 档位, 并发) 四维的在线策略仍属空白。
4. **跨硬件代际统一抽象与超高压在线演化**：一方面，在 Hopper（FP8）、Blackwell（原生 NVFP4）与老旧卡（V100/A100）混部的集群中，需要编译器与算子层对编码域近似（如 FPMA）、同态 INT2/INT4 乘加与位平面解码提供统一中间表示；另一方面，面向万亿级向量在 100K–700K+ vectors/s 峰值写入下的高频段升级（`raw → IVF → graph`），如何在不回溯远端全精度副本的前提下实现量化码本在线演化与缓存平滑切换，仍是尚未充分验证的工程前沿。
5. **量化档位、部署参数与 SLO 的三向联合搜索缺乏可复用代价模型**：[[MorphServe-MLSys26]] 用「KVC 占用超过 85% / 排队延迟超过 100 ms」这类阈值触发换层、[[ADAngel-OSDI26]] 对单个模型单块芯片需约 5.7 小时 profile、[[MixLLM-MLSys26]] 的显著度搜索在 7B/8B 上 7 分钟而 70B 上 60 分钟——三个数字分别在秒、小时与分钟量级，却都不可跨模型或跨芯片复用。
6. **「压缩后是否可上线」缺少统一判据**：[[DriftBench-MLSys26]] 的留出维 R² 在硬件上是 0.909、在模型上只有 0.118，且整个数据矩阵只有 4 GPU × 3 精度；[[Semantic-Job-Search-Serving-MLSys26]] 的「W8A8 只提升 10% 故否决」与 [[Privatar-MLSys26]] 的「量化不改 MAC 数」属同类判断，但目前都是个案结论，尚未形成「给定链路与 SLO，该不该量化」的可计算准则。
