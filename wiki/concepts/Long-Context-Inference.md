---
type: concept
title: 长上下文推理与训练
aliases: ["Long-Context Inference", "Long Context LLM"]
tags: [long-context, llm-serving, long-context-training, attention, kv-cache, sparse-attention, activation-offloading, native-sparse-attention, offloading, kv-reuse, online-softmax, integer-attention, agent-memory]
updated: 2026-11-30
---

# 长上下文推理与训练 (Long-Context-Inference)

**长上下文推理与训练（Long-Context Inference & Training）**关注大语言模型与多模态生成模型在 100K 至 1M+ token 序列尺度下面临的计算复杂度爆炸、显存容量枯竭与带宽受限难题。当上下文长度拉长一到两个数量级时，注意力机制的 $O(N^2)$ 计算开销与 $O(N)$ 状态驻留膨胀会在模型生命周期的不同阶段转化为截然不同的系统瓶颈：**Prefill 阶段的算力与内核粒度墙**、**Decode 阶段的 HBM 容量与访存带宽墙**，以及**Training 阶段的反向激活驻留与序列并行通信墙**。

从 ATC 2026 收录的三项系统工作——[[SptcAttn-ATC26]]、[[JetFire-ATC26]] 与 [[HeadFlow-ATC26]]——可以看出，现代长上下文系统不再依赖“以精度换速度”的粗放剪枝或“以通信换显存”的同步切分，而是通过**发掘注意力结构、误差传播与尺度增长中的内生非对称性**，分别在寄存器指令级、混合内存异构级与计算图生命周期级重构执行路径。

OSDI 2026 补上了被这三条轴共同忽略的**第四条轴：上下文驻留与搬运**。当负载从「单条 128K 请求」变成「多条 100K 请求并发 + 跨实例复用」，约束不再是 $O(N^2)$ 算力，而是**每 worker 能同时驻留多少 token** 与搬回 token 的代价。[[ECHO-OSDI26]] 的数字最刺眼：MoE 参数吃掉 60% 以上 HBM，且 **MLA 的 KV 无法按 TP 切分、必须用 DP**，实测 SGLang（TP8+DP8）每 DP worker 仅 **380K token**——对 100K 请求只有 **3–4 个并发**；稀疏 kernel 又因访存不连续需要大得多的 batch，511K token 只够 8 个 64K 请求、利用率仅 **53%**（§2.4，图 2）。同一现象在 [[Strata-OSDI26]] 里是「40 GB HBM 对 Llama-8B 只装约 **0.3M token**」，在 [[DirectKV-OSDI26]] 里是「**32K** 时 Neo、Pie、SGLang 全部 OOM」。

MLSys 2026 的九篇再从两侧夹住了第四条轴。一侧是**判据成本**——当稀疏、复用与压缩都要先算一遍重要性时，优化自身的开销就成了收益上限：[[BLASST-MLSys26]] 直接把跳块判据藏在 online softmax 已经在维护的 running max 里（零额外预计算），[[MAC-Attention-MLSys26]] 把「哪些 query 可以复用」限制在固定窗口内的 L2 匹配，[[ContextPilot-MLSys26]] 把复用判定抬到上下文块粒度并**主动重排输入**。另一侧是**状态与上下文本身**：[[SkipKV-MLSys26]] 把淘汰粒度从 token 抬到句子并在生成侧抑制冗长，[[IntAttention-MLSys26]] 把整条注意力链整数化，[[Hippocampus-MLSys26]] 则干脆把「装下更多 token」换成「用更便宜的检索取回 token」。两条侧面的共同结论是：**稀疏与复用压缩了计算，却不一定压缩状态，也不一定降低延迟**。

NSDI 2026 的这一批（[[DroidSpeak-NSDI26]]、[[Symphony-NSDI26]]、[[PlanetServe-NSDI26]]、[[Libra-NSDI26]]、[[ServeGen-NSDI26]]）从两侧延伸了第四条轴：一侧是**复用半径从「同一模型的同一序列」扩到「同源变体」与「整个集群」**，另一侧是**驻留决策的判据从容量改为应用行为**（会话间隙、程序边界、切点）。它们与 OSDI 那三条的共同前提一致：长上下文的成本已不在 $O(N^2)$ 的算术里，而在「多少 token 必须同时活着」与「把它们搬到位要多久」。

---

## 问题空间：长上下文全生命周期的五重结构性瓶颈

长上下文工作负载在单次推理（Prefill / Decode）、训练（Forward / Backward）与服务交互（多请求、多轮）三类场景下呈现出完全不同的资源受限特征：

1. **Prefill 计算膨胀与稀疏执行粒度失配（[[SptcAttn-ATC26]] §1–§2）**：在 64K、128K 与 512K 上下文下，$O(N^2)$ 注意力分别占据 Prefill 总执行时间的 **65.9%、78.9% 与 93.7%**。虽然 MInference、FlexPrefill 等稀疏注意力系统利用对角条纹（Vertical-Slash）或滑动窗口（SWA）跳过非重要区域，但存在显著的**粒度失配（granularity mismatch）**：稀疏模式在元素级定义，GPU 核函数却在 $T \times T$ 块（tile）粒度调度，导致与对角条纹部分相交的边缘块仍被当作稠密块执行，通常有约一半甚至更多计算为冗余。同时，直接对分数矩阵做 2:4 剪枝以调用 Sparse Tensor Core（SpTC）则会破坏原始稀疏模式并引发精度下降。
2. **Decode HBM 容量—带宽—精度三角困境（[[JetFire-ATC26]] §1–§2）**：Decode 阶段算术强度为 $I_{\mathrm{dec}} = 2g/b$（$g = H_q/H_{\mathrm{kv}}$，$b$ 为单元素字节数），与序列长度 $S$ 和批大小 $B$ 无关，使其严格受限于 HBM 带宽；同时 KV Cache 随 $S \times B$ 线性膨胀，迅速击穿显存上限（例如在 2×H100-PCIe 80GB 上，即便 $B=1$，Llama-3.3-70B 的 BF16 KV Cache 也在约 52.9k tokens 处 OOM，仅覆盖其 128k 窗口的 41%）。现有单路径方案均陷入两难：
   - **GPU-only 极低比特量化**损及长程检索精度（Qwen3-30B 上 BitDecoding-2bit 与 TurboQuant-K3V3 的 NIAH 分数分别跌至 **17.3%** 与 **66.2%**）；
   - **GPU-only Token 选择/驱逐**存在关键信息不可逆丢失风险（Quest-256 在 Llama-3.1-8B 128k NIAH 仅得 **81.8%**）；
   - **传统 Host 卸载**将慢速 PCIe（约 64 GB/s）或 CPU 内存带宽直接暴露在 Decode 关键路径上（NEO 在 Llama-3.1-8B 128k 时 CPU 注意力耗时占比攀升至 **79%**）。此外，Prefill 期间 QKV 投影与 MLP 的瞬态中间激活也会在低 KV 预算下触发 OOM。
3. **Training 激活驻留危机与序列并行通信税（[[HeadFlow-ATC26]] §1–§3）**：即便采用 FlashAttention 等内存高效算子，反向传播仍必须保留前向产生的 Query、Key、Value、归一化中间量与连接输出，使激活迅速吞噬显存（Qwen3-0.6B 在 14K 上下文下峰值显存达 **75.51 GiB**；Wan2.1-1.3B 升至 2K 5 秒视频时达 **76.85 GiB**）。传统优化均存在错配：激活重计算重算最昂贵的 $O(N^2)$ 注意力；Ulysses SP 与 RingAttention CP 把 All-to-All 或环形 K/V 通信拉入注意力关键路径（4B 模型 24K 上下文 8×A800 上单卡吞吐分别下降 **26.9%** 与 **42.3%**）；而框架层粗粒度张量卸载既产生突发带宽拥塞，也无法感知反向传播对注意力状态的确定性复用序。

---

4. **服务期容量与搬运：装得下不等于服务得起**：前三条轴都假设「上下文装得下」。但长上下文服务的实际形态是**多请求并发 + 前缀复用 + 分级存储**，约束变成 $B \times S$ 的驻留容量与搬运带宽。三条 OSDI 论文给出可比锚点：[[ECHO-OSDI26]] 用 **约 1000 GB** host 池承载 **1.8M token**（相对 GPU 池的 3.5–9 倍放大），把有效批从约 30 提到足以让稀疏 kernel 饱和；[[BatchGen-OSDI26]] 以主机内存为唯一真源，把 671B 模型的批从基线 **8–16 条**推到 **1800+ 条**，并坦承吞吐天花板由主机内存与 PCIe 而非算力决定；[[Wang-Hybrid-MoE-Serving-OSDI26]] 用 1.15 TB DDR5 + 2×RTX 5090 在 **30 s 内 prefill 45K token**、128K 上下文仍 **19 tok/s**，代价是 decode 近似线性正比于可用 DRAM 带宽。成本模型因此从「算力 × 长度²」转为「**每 token 驻留字节 × 并发长度 ÷ 可用带宽**」，斜率由内存层级与互联代际决定（详见 [[KV-Cache]] §三）。

5. **会话级长上下文：延迟由「步数 × 历史重放」决定**：前四条轴都以单次请求为单位。当长上下文出现在智能体循环里，一阶项就不再是 $O(N^2)$ 的注意力，而是**每步都把全部历史（含历史截图）重新放进 prompt**。[[OSWorld-Human-MLSys26]] 把领先的计算机使用智能体逐阶段打点后得到：规划与反思占 **75%–94%** 的总延迟，检索只占 0.7%–8.9%（因为只在任务开头做一次）；prompt token 与单步延迟随步数单调上升，同一任务后段单步可达开头的 **3×**；而 grounding 很便宜（只吃一张截图、输出固定 12 个 token）。更贵的是观测模态本身——Accessibility 树的生成本身要 **3–26 秒**，token 化后每步再多出数千 token。这个视角把长上下文的成本从「一次 prefill 多长」改成了「**总 token 量 = 步数 × 每步重放的上下文**」，也解释了为何 [[ContextPilot-MLSys26]] 能把 prefill 延迟降 63.6% 而墙钟时间只降 20.7%（代码任务上只有 12.4%）——剩下的时间不在 prefill 里。

## 核心机制与技术分类谱系

三项 ATC 工作分别对应**算力微架构级、混合内存架构级与异步生命周期运行时级**三条路径，OSDI 的容量与搬运级是第四条；MLSys 2026 的证据再补上四条，它们共同回答了「跳什么、复用什、少存什么、不喂什么」：

### 1. 算力微架构级：无损几何变换驱动 Sparse Tensor Core（[[SptcAttn-ATC26]]）

[[SptcAttn-ATC26]] 聚焦 **Prefill 稀疏注意力**，关键洞察在于：被对角条纹部分覆盖的边缘块在块内继承了连续几何形态，天然构成**局部带状矩阵**，可在不丢弃任何选中分数的前提下无损映射为硬件原生支持的 2:4 结构化稀疏格式：
- **确定性列置换（§3.1）**：将带宽为 $B$ 的带状区域对齐至 $T \times 2T$ 块对，执行静态列交换 $C_i \leftrightarrow C_{i+B-1}$（$\forall i \le B, i \equiv 0 \pmod 2$），使每对相邻列在每行恰好仅含 1 个有效元素，形成更严格的 **1:2 结构化稀疏**（$1:2 \subset 2:4$，同时兼容 TF32 与 FP16/BF16 的 `mma.sp` 指令）。
- **在线块对选择与边界处理（§3.2、算法 1）**：通过区间扫描将窄条纹（$B < T$）填充至 tile 粒度；将宽条纹（$B > T$）拆分为**内部稠密块**与**互补的上下三角边界稀疏对**以消除重复 $QK^T$ 计算；并用偏移 `-T` 标记的**虚拟块**补全序列越界端（$QK^T$ 加载零且 softmax 前置 $-\infty$）。
- **零通信 FlashAttention 核函数融合（§3.3）**：在寄存器内直接重解释稠密 `mma`（$QK^T$）输出片段，将同线程已持有的非相邻列组合为 4 元素 2:4 压缩组（**零 `__shfl` 通信与零共享内存写回**）；在 `ldmatrix` 加载右操作数 $V$ 时直接调整地址偏移吸收行置换；并以离线预计算的紧凑 2-bit 元数据查表替代循环内动态位计算，消除 warp 分支发散。

### 2. 混合内存架构级：Approximate-then-Correct 异构精度解耦（[[JetFire-ATC26]]）

[[JetFire-ATC26]] 面向 **Decode 内存墙**，核心洞察在于**“定位主导注意力质量的少数关键 token”与“精确重构输出”对精度的需求高度不对称**，且 Key 误差通过 Softmax 指数项放大并影响 Top-$k$ 排序（捕获质量满足 $M(\hat{T}) \ge e^{-4\Delta} M(T^*)$），而 Value 误差仅线性进入输出（§4.3）：
- **双副本非对称压缩与 ATC 流水线（§4–§5）**：在 vLLM PagedAttention 之上建立**逻辑块表索引对齐的双分页 KV 池**——GPU HBM 保存全序列分组非对称低精度副本（如 **K3V2** 采用 64 元素分组、K4V4 采用 128 元素分组），Host DRAM 保存全精度 BF16 副本。Decode 时 GPU 稠密扫描全部 $S$ 个低精度 token 得到近似输出 $\hat{\mathbf{o}}$ 并选出 Top-$k$（默认 $k=256$）；Host CPU 仅针对 $t \in \hat{T}$ 读取全精度 KV 计算局部精确输出 $\bar{\mathbf{o}}_{\mathrm{new}}$（跨 PCIe 传输与 CPU 计算均降至 $O(kd)$，与序列长度 $S$ 无关），由 GPU 通过 $\mathbf{o}_{\mathrm{final}} = \hat{\mathbf{o}} + W(\bar{\mathbf{o}}_{\mathrm{new}} - \bar{\mathbf{o}}_{\mathrm{old}})$ 合并修正并保留尾部低精度贡献。
- **三级流水重叠与瞬态激活封顶（§6）**：**O1** 在 Prefill 层间将在线量化与异步锁页写回重叠于下层计算；**O2** 在 GPU Score 阶段产出 Top-$k$ 后立即并发触发 CPU 修正与 GPU 低精度 Value 扫描，将约 **45 µs/层**的传输与 CPU 修正开销掩蔽在 **421.2–777.3 µs/层**的 Value 扫描窗口内（隐藏 47%–71% 修正延迟）；**O3** 融合 Score/Value 核函数并将 Decode 捕获为 CUDA Graph。此外，针对 QKV 投影、MLP 与 Embedding 采用**Token 级激活分块**，在不改变数学等价性的前提下将 Prefill 瞬态激活峰值封顶于单块缓冲区。

### 3. 生命周期运行时级：头组粒度激活驻留规划（[[HeadFlow-ATC26]]）

[[HeadFlow-ATC26]] 解决 **Training 激活驻留瓶颈**，核心洞察源于长上下文训练的两项定量特征（§3）：其一，注意力在 256K 上下文下占训练步骤耗时的 **93.5%–96.6%**；其二，各注意力头在 `OutProj` 前相互独立，固定头组大小后，**单组激活随序列长度呈线性增长，而注意力计算呈平方增长**（Qwen3-8B 单头组从 4K 升至 256K 时，FlashAttention 耗时从 1.8 ms 飙升至 6148.0 ms，而 GPU–CPU 拷贝仅从 1.4 ms 增至 91.0 ms，GPU–SSD 直传仅从 10.0 ms 增至 596.6 ms），且 256K 下 2/4 头一组切分开销仅 **2.0% / 0.5%**。
- **语义激活槽位与头组原语（§5）**：按层、microbatch、语义角色（`hidden`、`qkv`、连接输出 `c` 等）与 GQA/MQA 感知的头组索引命名激活槽位，在头组边界发出 `save`、`load`、`prefetch`、`recompute` 原语，直接封装兼容 FlashAttention-2/3 而无需修改核心核函数。
- **暴露代价导向的 ILP 驻留规划（§6）**：基于 Autograd 生命周期图刻画每个槽位的保存/加载掩盖窗口 $W_s^{\mathrm{sv}}, W_s^{\mathrm{ld}}$，对动作 $a \in \{\mathrm{RECOMP}, \mathrm{CPU}, \mathrm{GDS}, \mathrm{TWO}\}$ 最小化**关键路径暴露时间** $E_s(a) = \max(0, T_s^{\mathrm{sv}}(a)-W_s^{\mathrm{sv}}) + \max(0, T_s^{\mathrm{ld}}(a)-W_s^{\mathrm{ld}})$，在硬性 GPU、锁页 CPU、SSD 与有界暂存通道容量约束下求解模板化二元 ILP，并降级为离线 JSON 可执行合约消除在线调度开销。
- **异步运行时与 CUDA VMM 工作区租约（§7–§8）**：采用统一 `waiter` 延迟同步与钩子预取；`TWO`（GPU–CPU–SSD）路径通过**有界暂存通道**以少量锁页内存支撑百 GB 级 NVMe 容量；借助 **CUDA VMM** 为每阶段提供单一字节级工作区租约隔离瞬态碎片；在多卡下结合低度序列并行、FFN 按 token 分块卸载/重算，并正交兼容 DeepSpeed / FSDP / ZeRO。

---

### 4. 容量与搬运级：分层驻留 + 无损预取 / 零拷贝执行

OSDI 2026 追加了一条**不改精度、只改搬运与调度**的路径，三家构成互斥的硬件前提（对照表见 [[KV-Cache]] §三）：

- **[[ECHO-OSDI26]]**：把 top-$k$ 改写为 top-$p$（阈值 + 历史 index score 的 EMA 预测），使**分数越过阈值就立即预取**，与仍在计算的 indexer 重叠（indexer 为 $O(L^2)$ 吃算力、recall 为 $O(Lk)$ 吃 PCIe，资源正交）；无损性来自最终仍做 guaranteed recall。真正兑现收益的却是**控制面**：元数据改为 GPU 定长整型 tensor 后可进 CUDA graph，卸载专属开销降到 **1.15 ms = 全层解码延迟的 0.28%**，最大吞吐相对 SGLang **2.15×**（GPU 池压到 110K token 时 **4.12×**）。
- **[[DirectKV-OSDI26]]**：attention kernel 直接解引用 host-pinned KV 以取消 staging buffer，关键是 **CPU-memory-aware tiling**（让 CPU 侧 B 块 stationary，把互联流量从 $O(n^3)$ 降为 $O(n^2)$：33.5 GB → 0.4 GB），把瓶颈搬回 HBM；GH200 上 32K 仍稳定而其余系统全 OOM，平均显存 47 GB vs SGLang 92 GB。
- **[[Strata-OSDI26]]**：用 GPU 小 kernel 做 I/O（128 B 粒度、48 GB/s、prefill 损失 <5%）并以 transient node 延迟化 delay hit，同 TTFT 下 70B 吞吐达 SGLang-HiCache 的 **5×**。

三者都**拒绝在长上下文下再牺牲精度**（与 [[JetFire-ATC26]] 的 K3V2、[[SptcAttn-ATC26]] 的近似稀疏形成对照），分歧只在把代价放在哪一层：HBM 带宽、PCIe 利用率，或 CPU 侧图执行与管理。

NSDI 2026 在这一层另加了两条子路线，都不改精度也不靠 PCIe：

- **按层与按提示驻留（[[Symphony-NSDI26]]）**：长上下文会话的真正约束不是单次 prefill 多长，而是 KV 要在两次请求的不可预测间隔里一直活着（单留不重算时 **54 个并发**就能打满 8B 模型）。解法是把优先级从会话维度降到**层维度**（低层块必被先用、高层可淘汰）并以最慢层保留全量副本换取 O(1) 覆写代价，再用应用侧 advisory request 平均 **11.3 秒**的提前量把搬运移出关键路径。**与 [[ECHO-OSDI26]] 的关系是对照而非重叠**：ECHO 用预取消除 recall 延迟，Symphony 用提示消除「什么时候需要 recall」的不确定性；两者都指向同一结论——长上下文的高效依赖**信息提前量**而非更快的 DMA。
- **搬请求而不搬 KV（[[PlanetServe-NSDI26]]）**：在无中心、网络差的志愿者 overlay 上（Long-Doc QA 平均 10,985 token），跨节点搬 KV 直接不可行，于是让持有可复用前缀的节点自己去服务这个请求，索引则由 cuckoo-filter 式的 **HR-tree** 分布式维护（每节点存增量、5 秒同步）。相对**不做 KV 共享**的中心式基线，重负载场景 TTFT 降 **40%–50%**。它给本页补上第四种「不让数据移动」的答案——前三种（[[DirectKV-OSDI26]]、[[Strata-OSDI26]]、[[ECHO-OSDI26]]）都在改搬运方式，这一种改的是**谁执行计算**。

### 5. 在线判据级：用已经算完的信息决定跳过什么

- **[[BLASST-MLSys26]]**：前几代的稀疏注意力 要么要额外预计算（MInference/XAttention 先跑一遍昂贵 pass），要么依赖代理分数（累积注意力权重、QK 相似度），要么只覆盖 prefill 或只覆盖 decode。它的洞察是：FlashAttention 的分块 online softmax 本来就在维护**行最大值**，于是「block 局部最大值 − running max < ln(λ)」就是一个零额外开销的跳块判据。一个比较同时砍掉三类工作：`exp` 及其伴随的 rowsum 归约（CUDA core）、`P·V` 矩阵乘（Tensor core）、以及从 HBM 载入 Value block——前两项在 compute-bound 的 prefill 上是主要收益，第三项在 memory-bound 的 decode 上是主要收益，**同一个判据在两种负载上命中了不同的瓶颈资源**。阈值不能固定：要达到 75% 稀疏率，8K 上下文需 λ 约 1e-4、64K 只需约 1e-5，固定阈值下实测稀疏率会在 4K–64K 间从 **23% 漂到 75%**；改用 `λ = a/L` 后平均误差降到 **1.2%**。精度在 RULER 上 92.87 vs dense 93.21、LongBench 31.8 vs 31.4（MInference 84.15、FlexPrefill 87.72）；H200 上 prefill 在 74.7% 稀疏率下 **1.62×**、decode 在 73.2% 下 **1.48×**，而 **0% 稀疏率时为 0.99–1.03×**——这条「零稀疏零惩罚」是 drop-in 主张的核心证据。它还包含一个与训练侧闭环的证据：把同一判据放进微调前向（被跳过的块在反向里天然无梯度），精度退化幅度最多缩到原来的约 1/1.7。
- **[[Flashlight-MLSys26]]**：它回答的是这一层的前置问题——**这个判据能不能被写成 kernel**。新注意力变体（differential attention、Evoformer 的按行/按列门控、IPA、Rectified Sparse Attention）既没有手写核，也塞不进 FlexAttention 的 `score_mod` 模板；而 TorchInductor 对 GEMM 走特殊路径，形成一道融合边界。它的解法是把张量计算的维度只分成 `p` 维与 `r` 维，让 GEMM 重新回到同一条循环级 IR，再用「p 维降级为 r 维」换掉中间张量的全局内存往返，并把 stable softmax → online softmax 当成一条代数事实（`exp` 是同态）来证。结果是 Evoformer 门控注意力快 **5× 以上**、OpenFold 端到端提升 **6%–9%**。但它也给了一个诚实的边界：对 `block_mask` 类变体，FlexAttention 的 **kernel 执行始终更快**（因为它整块跳过），Flashlight 赢的是省掉建 mask 的时间。

### 6. 复用级：不重算已经算过的

- **[[MAC-Attention-MLSys26]]**：既不压缩 KV、也不淘汰 token，而是复用**同一条解码流里语义相近的近期 query**已经算过的注意力。两个算法判断值得记住：匹配要在 **pre-RoPE 空间**做（RoPE 的相对旋转会随间隔增长把原本相近的 query 推远，虽然 Cauchy–Schwarz 在 post-RoPE 上能给更紧的界）；阈值用 **L2 而非 cosine**（两个共线但模长不同的 query 有相同 cosine，却诱导不同锐度的 softmax）。修正侧只需重算匹配边界附近一条宽度 `r` 的窄带（实测 `r ≈ 8` 就消掉大部分误差，`r ≥ 256` 与 full attention 无法区分）。经济性很硬：Match kernel 在 32K/60K/120K 都是 **9.1 µs**（受窗口而非序列长度约束），attention 路径在 1% 预算下 32K 与 120K 基本持平（**63.9 / 63.6 µs**），而 full attention 从 71.6 涨到 **234.2 µs**。端到端 128K 上每 token 延迟降超 **60%**、最多 **2.6×**；但 **32K + batch 1 只有约 1.1×**——低跳过率叠加小 batch 会出现回退，这正是「该退回 full attention」的边界。
- **[[ContextPilot-MLSys26]]**：把复用判定从 token/文档粒度抬到「上下文块集合」粒度，然后**主动改造输入去制造可复用的前缀**。两侧对照很有说服力：精确前缀匹配保质量但命中率极低（MultihopRAG + Qwen3-32B 只有 **4.6%**，因为检索结果按 query 相关性重排，文档顺序一变就整段失效），近似 KV 匹配命中率上去了但准确率降 **9–11%**。它用层次聚类树（按位置对齐加权的上下文距离）+ 顺序注解 + 位置注解把命中率从 8.49% 推到 20.56%（加对齐）再到 **33.97%**（加调度），最高 **3.08×** TTFT 加速。代价同样是结构性的：收益依赖负载里存在真实的文档重叠（三个 RAG 数据集上分别 **79.2% / 57.4% / 49.6%** 的问题取自被访问最频繁的前 20% 文档），而改变输入顺序必须付语义补偿——作者先复现了「现代模型对顺序已远不敏感」（SST2、SNLI、SUBJ、CR 上近乎零方差），这个前提才站得住。
- **[[SparseSpec-MLSys26]]**：把「复用」推到 KV 加载这一层——一次验证读一遍 KV 就能出多个 token。它先把长输出的病灶量化：Qwen3-14B 在 AIME 上平均生成 **13542** token（非推理的 Qwen-2.5-32B 只有 2593，约 7×），Qwen3-8B 在 H100、batch 128、输出 8192 时单步 KV 加载平均 **21 ms**、占端到端延迟 **70% 以上**，计算利用率全程低于 50%。它的判据与本节前两条同构：**稀疏模式取自验证阶段本来就已算出的注意力分数**（成本为零，更新频率恰好等于投机步数 k），而不是再跑一个代理估计。真正值得记的是它给出的收益表达式——KV 访存下降比为 `(ks+1)/(kα+1)`，分子由稀疏度 s 决定、分母由接受率 α 决定，因此**收益的前提是接受率远大于稀疏度，而不是单纯增大 k**。
- **[[DroidSpeak-NSDI26]]**：把「重算哪一部分」的粒度从 token 换成 **layer**——同源微调变体间的 KV 直接搬运会丢 **>50%** F1，但平均只有约 **11% 的层**是 critical，且这些层**不因输入而变**，于是只需重算一掘**连续**层组，其余直接复用（相对完整 prefill 降 **1.7–3.1×**、质量不降）。代价在过渡点：每个「复用→重算」边界都要一份 E cache，而 E cache 可达同层 KV 的 2–4 倍，所以必须是**连续层组**而不是最小 critical 集合。它给长上下文复用开了一个新维度：**跨模型的长前缀复用不再靠“重算全部”或“搬完整 KV”二选一**。

### 7. 状态压缩级：少存一点，但把代价补在别处

- **[[SkipKV-MLSys26]]**：它的诊断是一个反直觉现象——**在固定 KV 预算下，token 级淘汰会让模型生成得更长而不是更短**。因果链有三步：多 batch 下 padding token 既占预算又扭曲注意力，使有效预算低于名义预算；注意力被稀释后 token 重要性估计不稳，淘汰掉的关键 token 让上下文残缺，模型靠「重新推导」补偿；碎片化保留本身留下答案残片（如 `(6, 9)` 只剩 `(, 9)`）误导自检。于是它把淘汰粒度抬到**句子**（PSS ≥ 0.95 时较早句标为冗余），并在生成侧加自适应引导向量抑制非执行性思考。结果是本页少见的「压缩比提高、精度也提高」：AIME-24 上用低 **6.7 倍**的 KV 达到与 FullKV 相同精度，相对 R-KV 精度最多 **+20%**、总长度最多 **−30%**，相同 batch 下比 R-KV 快最多 1.7×。机制上它并不是「压缩更好」，而是**同时削减了冗余生成本身**——这与 [[JetFire-ATC26]]「只压表示、不动生成」是两条完全不同的降低 KV 压力路径。
- **[[IntAttention-MLSys26]]**：边缘芯片（Armv8）只提供高效的整数通路，于是 INT8 动态量化是现实选择；但它实测出一个恶性棘轮：FP32 下 dequantize → softmax → requantize 只占注意力的 13%–19%，GEMM 换成 INT8 后这段反而占到 **57%–65%**，成为主导开销。解法是全整数化：行内 max 减法反向算（`m − A` 使指数参数非负、落在 `[0, c]`）、固定区间裁剪、固定分辨率 UINT8 LUT、整数归一化；概率用 UINT8 按 255 缩放而非 INT8 按 127（把动态范围全给正数）。速度相对 FP16 为 **2.1×–3.7×**、每次注意力迭代能耗只剩 **39.18%**；换掉 softmax 段后，GEMM 之外的路径占时从 58%–65% 降到 14%–22%。最值得引用的工程结论是：**3 个语言模型与 3 个视觉模型共用同一套固定超参** `(b, c) = (5, 6.6)`，说明它不需要量化感知训练或校准。

### 8. 上下文获取级：把「更长窗口」换成「更便宜的检索」

- **[[Hippocampus-MLSys26]]**：它先把瓶颈钉死——在 LoCoMo 上评六个 SOTA 记忆模块，没有一个能同时占住「高 F1 + 低 token + 低延迟」，而延迟拆解显示 **search 阶段主导**（85% / 81% / 48% / 47%），且会在 observe–plan–act–learn 循环里复合放大。结论是换表示而不是调索引参数：LLM 原生就在整数 token-ID 上工作，那就不要先转成浮点稠密向量——无损 token-ID 流用于精确重建、二进制语义签名用于近似搜索，两条流由 Dynamic Wavelet Matrix 共索引，检索被压到压缩域的 rank/select 与 POPCOUNT。量化的收益很直接：LoCoMo 上平均延迟约 **1.08 s** vs MemGPT 约 **33.6 s**，每查询只读约 **1.3K** token vs MemGPT 的 16.9K，建库 **6.70 分钟**且 **零 LLM token**（ingest 路径完全不调 LLM）。
- **这一层与前几层的关系**：[[MAC-Attention-MLSys26]] 与 [[ContextPilot-MLSys26]] 复用**已驻留的 KV**，[[Hippocampus-MLSys26]] 重取**原始 token**——前者要求上下文已在显存里，后者恰恰假设它不在。两者在端侧与个人助手的组合还未被验证。

**两类方案的精度分野**：本节前四层里有三组明确宣称无损——[[BLASST-MLSys26]]（无损于所选稀疏模式）、[[MAC-Attention-MLSys26]]（与 full attention 持平）、[[ContextPilot-MLSys26]]（质量不降反升）；而 [[SkipKV-MLSys26]] 与 [[IntAttention-MLSys26]] 是有损的，只是把损失补在了别处（生成更短、或 Q/K/V 量化而非 softmax）。这与 [[JetFire-ATC26]]、[[SptcAttn-ATC26]] 的分野相同：**精度不丢失是靠「抽走冗余」还是「改变表示」，决定了它能不能泛化到下一个模型**。

## 跨论文显式对比与设计张力

| 维度 | [[SptcAttn-ATC26\|SptcAttn]] | [[JetFire-ATC26\|JetFire]] | [[HeadFlow-ATC26\|HeadFlow]] | [[BLASST-MLSys26\|BLASST]] | [[MAC-Attention-MLSys26\|MAC-Attention]] |
|---|---|---|---|---|---|
| **目标阶段** | 长上下文 **Prefill** 稀疏注意力 | 长上下文 **Decode**（及 Prefill 瞬态激活） | 长上下文 **Training**（前向 + 反向激活驻留） | 长上下文 **Prefill 与 Decode 统一** | 长上下文 **Decode**（单流多轮与长生成） |
| **主导瓶颈** | $O(N^2)$ 算力与块级稀疏计算冗余 | HBM 容量上限与 Decode 访存带宽墙 | 注意力激活 GPU 显存爆炸与 SP/CP 通信墙 | 块级稀疏判定的预计算与代理分数开销 | KV 重读 I/O，且不许改表示也不许丢 token |
| **切分与计算粒度** | $T \times 2T$ 块对 + 静态 1:2/2:4 元素置换 | GPU 全序列 $O(S)$ 扫描 + Host Top-$k$（$k=256$）+ Token 级激活分块 | 注意力按**头组**切分 + FFN 按 Token 分块 | $T \times T$ 块 + `λ = a/L` 自适应跳块阈值 | pre-RoPE query ring（$K \le 1024$）+ 边界修正窄带 $r$ |
| **异构内存与硬件利用** | 纯 GPU（Ampere/Ada `mma.sp` 稀疏张量核 + 寄存器融合） | GPU HBM（K3V2/K4V4）+ Host DRAM（BF16）双分页池 | GPU HBM + 锁页 CPU DRAM + 本地 NVMe SSD（GDS / `TWO`） | 纯 GPU（prefill 跳过算力与 V 加载，decode 只跳 V 加载） | 纯 GPU；附加状态 $O(K)$，120K 下约占 KV cache 的 **5%** |
| **核心掩蔽策略** | 寄存器重解释与 `ldmatrix` 偏移吸收重排开销，离线元数据查表 | O1 写回掩蔽于下层计算；O2 CPU 修正掩蔽于 GPU Value 扫描 | 基于 $O(N^2)$ 计算窗口的异步传输、钩子 `prefetch` 与暴露代价 ILP | 复用 online softmax 已有的 running max，只加一次比较 | K3 rectify 挂辅助 stream；Match 与序列长度无关（恒 **9.1 µs**） |
| **精度 / 数学保真度** | **无损于所选稀疏模式**（InfiniteBench 37.75 vs Dense 38.2） | **近无损**（LongBench 降 0.3–0.4 分，NIAH 96.5%–100%） | **数学完全等价**（Loss 重合 0.420，梯度余弦相似度 99.99%） | **近无损**（RULER 92.87 vs dense 93.21；LongBench 31.8 vs 31.4） | **与 full attention 持平**（个别略好；MoE 模型命中率 ≥99%） |
| **代表性收益与测试上限** | 100K–500K Prefill 较 FA-2 快 **1.74×–6.58×**（5× 长度仅增 **5.1×**） | 256k（30B 单卡 H100）/ 128k（70B 2×H100）；较 TurboQuant 快 **1.3×–3.0×** | 4×A800 512K；8×H20 首次跑通 24B **1M** 全参训练（较 SP 快 **1.33×**） | H200 上 prefill 74.7% 稀疏率 **1.62×**、decode 73.2% 下 **1.48×**；**0% 稀疏率 0.99–1.03×** | 128K 每 token 延迟降超 **60%**、最多 **2.6×**；256K batch 32 约 **46×**；**32K batch 1 仅约 1.1×** |

### 核心共识（Agreements）

1. **利用结构非对称性而非均匀降级**：三项工作均未对注意力施加均质近似或均匀切分——[[SptcAttn-ATC26]] 利用边缘块的局部带状几何实现无损 1:2 映射；[[JetFire-ATC26]] 利用 Softmax 质量高度集中与 Key/Value 误差敏感度差异实施 K3V2 非对称量化与 Top-$k$ 修复；[[HeadFlow-ATC26]] 利用计算平方增长与单头组激活线性增长的速率差将“显存危机”转化为“延迟掩盖窗口”。
2. **以关键路径暴露最小化为第一优化目标**：单纯缩减操作次数或总搬运字节数不足以兑现端到端加速。[[SptcAttn-ATC26]] 通过无通信寄存器桥接避免把转换耗时暴露于循环内；[[JetFire-ATC26]] 允许 GPU+Host 总 KV 存储增加 17%–26%，换取将修正代价移出 Decode 关键路径；[[HeadFlow-ATC26]] 在 ILP 目标中直接建模超越窗口的暴露时间 $E_s(a)$ 并把主机锁页内存设为硬约束，而非最小化总 I/O 流量。
3. **精细划分切分维度以保护跨序列 Softmax 完整性**：跨全序列的 QK 归约是长上下文最脆弱的依赖边。[[JetFire-ATC26]] 与 [[HeadFlow-ATC26]] 均对注意力保持全序列可见性——前者仅在 QKV/MLP 线性层按 token 分块，后者在注意力内按独立**头组**切分并在 FFN 按 token 分块——避免引入昂贵的跨设备环形 KV 传输或损及数学等价性。
4. **判据必须由运行时已有的信息构造**：这是后续四层共同的工程底线。[[BLASST-MLSys26]] 的跳块阈值来自 online softmax 已在维护的 running max（因此 **0% 稀疏率时仍为 0.99–1.03×**），[[MAC-Attention-MLSys26]] 的复用候选来自固定窗口内的 pre-RoPE query（因此 Match kernel 恒 **9.1 µs**，与序列长度无关），[[ContextPilot-MLSys26]] 的复用判定来自上下文块 ID（因此索引开销约 0.7 ms/请求），[[SkipKV-MLSys26]] 的句子相似度直接用解码期隐状态而不是一个额外的 sentence-transformer。反面例子同样清楚：MInference 一类要「先跑一遍昂贵 pass」才会被拿来做对照，而 [[SpecDecode-Bench-MLSys26]] 在另一条线上把这一点总结成「提议阶段的成本不重要，重要的是验证阶段」。
5. **收益的条件性比机制本身更具预测力**：本页所有已量化的失效都发生在「条件被打破」而非「机制有缺陷」——[[MAC-Attention-MLSys26]] 在 32K + batch 1 只剩约 1.1×，[[BLASST-MLSys26]] 的收益完全取决于高分块出现得早晚（running max 单调不减，偏于保守），[[ContextPilot-MLSys26]] 依赖负载里真实的文档重叠，[[SkipKV-MLSys26]] 的收益取决于模型会不会冗长。

### 关键分歧与设计张力（Trade-offs & Tensions）

1. **计算密集假设的反面脆弱性**：[[SptcAttn-ATC26]] 与 [[HeadFlow-ATC26]] 的收益均强依赖特定计算密度区间，一旦偏离便迅速收敛或反转。对于 [[SptcAttn-ATC26]]，由于 $QK^T$ 仍走稠密 `mma`，当对角条纹很宽（$B \gg T$，内部稠密块占主导）或上下文较短时，SpTC 相对精调后的 MInference-CUTLASS 仅维持 **1.06×–1.08×** 端到端增量收益；对于 [[HeadFlow-ATC26]]，当任务采用小窗口线性复杂度注意力（如 512K 下窗口仅为 1K 的滑动窗口），平方计算掩盖窗口消失，暴露拷贝立刻回弹至 **11.0%**（§9.9）。
2. **异构内存带宽与容量的空间换时间代价**：[[JetFire-ATC26]] 的 O2 重叠（$T_{\mathrm{transfer}} + T_{\mathrm{CPU}} \le T_{\mathrm{value}}$）建立在 PCIe Gen5 x16（约 64 GB/s）与 128 核级 EPYC CPU 裕度之上，一旦底层 GPU 算力继续提升压缩 $T_{\mathrm{value}}$ 或部署于 PCIe Gen4/多租户共享带宽节点，重叠窗口便可能失效，且总 KV 占用上升 17%–26%；[[HeadFlow-ATC26]] 则以单节点约 **378 GiB 主机内存与 867 GiB 本地 NVMe SSD**（Qwen3-8B @ 256K 4×A800 推算）换取昂贵 GPU/跨机互联扩展，在主机内存或存储受限节点仍会出现残留 SSD 停顿（如 512K 在 A800 上残留 52.0 s）。
3. **Decode 线性扫描上限 vs 稀疏算子约束**：[[JetFire-ATC26]] 虽将跨 PCIe 修正降至 $O(kd)$，但 GPU 近似阶段每步仍须对 HBM 中压缩后的全序列执行 $O(S)$ 扫描，在超大并发（$B \times S$ 极高）下仍会撞及 HBM 带宽与容量上限；而 [[SptcAttn-ATC26]] 虽在 Prefill 实现近线性（5× 上下文仅增 5.1× 耗时），却严格局限于可形成带状的斜线/SWA 模式，既无法覆盖纯垂直列（vertical bars），也无法泛化至算力受限以外的 Decode 阶段。
4. **稀疏化压缩了算力却没有压缩状态，反而抬高了服务期容量门槛**
   ATC 三项工作都隐含「省下算力/显存就能服务更长上下文」。[[ECHO-OSDI26]] 给出反例：原生稀疏注意力（DSA）把注意力从 $O(L^2)$ 降到 $O(Lk)$，**但 KV 体积不变、还要额外持久保存 indexer 的 K cache**（§2.4）；稀疏 kernel 访存不连续，dense FlashMLA 在 batch=8 就能跑满 64K，稀疏 kernel 却需要大得多的 batch——511K token 只够 8 个 64K 请求、利用率 **53%**（图 2）。「稀疏 → 更长上下文」于是在服务系统里被**容量与批效率**截断。这对 [[SptcAttn-ATC26]] 的 6.58× prefill 加速是明确限定：它加速的那一段在长上下文服务里可能只占 26%（[[Strata-OSDI26]] 实测 **74% 的 prefill 时间**在等 KV 传输）。MLSys 2026 的三条独立证据把这条反转补成了完整矩阵：[[MAC-Attention-MLSys26]] 的附加状态是 $O(K)$ 而非 $O(L)$，因此它只省带宽不省容量；[[SkipKV-MLSys26]] 反过来只省容量（KV 降到 1/6.7）而不改变单步注意力复杂度；[[ContextPilot-MLSys26]] 省的是**跨请求**的重复 prefill，前提是引擎缓存里碰巧还留着那段前缀。三者共享同一个瓶颈：**只要 batch × 序列长度乘起来超过驻留容量，继续抬稀疏率就只是在换一个瓶颈**。
5. **「用计算掩盖搬运」的窗口随注意力变便宜而收缩**
   ATC 的 [[HeadFlow-ATC26]] 把「单头组激活线性增长、注意力平方增长」当作掩盖窗口，并在小窗口 SWA 下观测到暴露时间回弹到 **11.0%**；[[JetFire-ATC26]] 的 O2 重叠同样依赖 Value 扫描足够长。OSDI 的两条独立证据复现同一趋势：[[Strata-OSDI26]] 即便把 I/O 打满到 75% 带宽仍有 **24%** prefill 在等加载；[[ECHO-OSDI26]] 在命中率 0.97–0.99 时无损预取的端到端收益只有 **4%**。三家在不同层位得出同一结论：**掩盖式优化正被「算力变便宜、状态变贵」系统性挤压**。
6. **静态编译/离线契约 vs 运行时自适应性**：[[SptcAttn-ATC26]] 通过静态列置换与离线 2-bit 元数据表换取零分支开销，代价是强绑定 Ampere/Ada `mma.sp` 片段布局（迁移 Hopper `wgmma.sp` 等需重写）；[[HeadFlow-ATC26]] 通过离线 ILP 静态合同消除运行时调度费，却无法在线感知多租户 PCIe/存储抖动（§9.8）；[[JetFire-ATC26]] 依靠在线 Top-$k$ 动态捕获上下文焦点，但为配合整序列近似不得不以微批准入替代 vLLM 通用的 chunked prefill 调度（§5.4）。
7. **「无损复用」与「有损压缩」的真实分界线是「抽走什么」**：[[BLASST-MLSys26]]、[[MAC-Attention-MLSys26]]、[[ContextPilot-MLSys26]] 与 [[ECHO-OSDI26]] 都在无损一侧，它们抽走的是冗余（低分块、重复前缀、相似 query），不改变任何 token 的表示；[[SkipKV-MLSys26]] 与 [[IntAttention-MLSys26]] 抽走的是状态与精度，代价必须补在别处——前者把补偿放在**生成侧**（抑制非执行性思考，于是总长度 −30%），后者把补偿放在**其他地方**（Q/K/V 量化而非 softmax，残差主要来自量化而非 softmax）。这条线也解释了为何 [[SkipKV-MLSys26]] 会出现「压得越狠、精度反而越高」：它同时削减了冗余生成本身。
8. **观测模态与步数是智能体长上下文的真正乘数**：[[OSWorld-Human-MLSys26]] 把「长上下文成本」从 $O(N^2)$ 重写为「步数 × 每步重放量」：规划/反思占 **75%–94%** 延迟且它们的延迟由 **prefill 主导**，后期单步可达开头的 **3×**；领先智能体比人工最优多花 **1.4–2.7×** 的步数，换成按有效步数折算的 WES+ 后，一个榜单上 41.4% 的系统只剩 **28.2%**（分组动作后 **17.4%**）。这与 [[ContextPilot-MLSys26]] 的「prefill 降 63.6% 而墙钟时间只降 20.7%」是同一个观察的两端：**降低单次 prefill 不等同于降低任务延迟**。

---

## 开放挑战

1. **稀疏/线性注意力下的混合内存掩蔽失效问题**：随着长上下文训练与推理广泛转向块稀疏、对角稀疏或线性/混合注意力，Attention 算子的时间复杂度正从 $O(N^2)$ 向 $O(N)$ 收敛。[[HeadFlow-ATC26]] 在小窗口 SWA 下已观测到 11.0% 暴露传输回弹，未来在极高速下一代 GPU 上，当注意力计算窗口进一步缩小而内存/PCIe 带宽增速滞后时，计算掩盖 I/O 的“算力红利”将如何重构仍待突破。
2. **打通“稀疏 Prefill + 分层异步写回 + 亚线性 Decode”的统一服务闭环**：[[SptcAttn-ATC26]] 专注 Prefill 而无法加速 Decode，[[JetFire-ATC26]] 保留稠密 BF16 Prefill 而 Decode 仍做全序列 $O(S)$ 扫描。如何将 Prefill 稀疏模式或语义筛选直接与分层 KV 池联动，同时保留 chunked prefill 调度弹性与基于 Host 副本的抢占零换出恢复（[[JetFire-ATC26]] §9 提及尚未集成），是长上下文在线服务的关键工程缺口。
3. **面向硬件异构与运行时抖动的在线闭环控制**：当前方案普遍依赖离线预设——[[SptcAttn-ATC26]] 强耦合 `mma.sp` 寄存器映射，[[HeadFlow-ATC26]] 依赖一次性离线画像与固定 JSON 规划，[[JetFire-ATC26]] 依赖固定的 K/V 位宽与 $k=256$ 超参。构建能够跨越 Ampere/Hopper/Blackwell 稀疏与低精度指令代差、并在 PCIe/NVMe 争抢时动态调节位宽、$k$ 值或卸载层级的在线自适应运行时，仍属尚未解决的难题。
4. **百万级上下文下权重、KV 池与训练状态的联合内存编排**：在 1M+ 长度的 MoE 推理、多轮 Agent 长历史服务或 24B+ 百万上下文 RL 后训练中，模型权重/专家缓存、双副本 KV 池、头组激活槽位与 CUDA VMM 暂存工作区共同争夺有限的 HBM、主机 DRAM 与本地 NVMe 带宽。建立跨越推理与训练边界的统一分层内存管理与成本模型，将是下一代长上下文系统的核心演进方向。
5. **无损复用的命中率上限依赖负载结构，而负载结构不可控**：[[ContextPilot-MLSys26]] 靠**重排输入**制造可复用前缀，命中率从 8.49% 推到 33.97%，但这要求上游愿意接受顺序改变并附带语义注解；[[MAC-Attention-MLSys26]] 靠 query 语义相近，但它明确只在 decode 启用且单流多轮场景才有收益。两者都指向一个未被回答的问题：**长上下文服务的「可复用比例」能不能在调度层被主动提升**，而不是等负载偶尔命中。
6. **边缘与低精度通路上的「量化即加速」假设不成立**：[[IntAttention-MLSys26]] 实测出 INT8 GEMM 一加速，dequantize→softmax→requantize 就从 13%–19% 升到 **57%–65%**；这与 [[JetFire-ATC26]] 在主 GPU 上用 K3V2 换取 Top-$k$ 修复的策略是镜像——同一份「精度不对称」在不同硬件上的最优利用方式完全相反（GPU 上靠低精度扫描 + 高精度修正，边缘上靠全整数流水线）。而现有长上下文系统几乎没有为「无浮点通路」的设备设计过 kernel。

7. **「驻留多久」与「复用半径」缺少统一的成本模型**：[[Symphony-NSDI26]] 把会话 KV 的驻留从容量问题变成预取问题，[[DroidSpeak-NSDI26]] 把复用半径从单模型扩到同源变体，[[PlanetServe-NSDI26]] 干脆把计算搬到持有前缀的节点——三者优化的是同一个量（让 $N$ 个 token 在 $T$ 内可取），但报账口径完全不同（TPOT、prefill 延迟、TTFT 百分比且基线被刻意削弱）。在长上下文下，还没有一条像「每 token 驻留字节 × 并发长度 ÷ 可用带宽」那样的式子能把会话驻留、跨模型复用与远端计算放进同一个预算。

---

## 关联页面

- **核心论文（ATC 2026）**：[[SptcAttn-ATC26]]、[[JetFire-ATC26]]、[[HeadFlow-ATC26]]
- **核心论文（OSDI 2026）**：[[ECHO-OSDI26]]、[[DirectKV-OSDI26]]、[[Strata-OSDI26]]、[[BatchGen-OSDI26]]、[[Wang-Hybrid-MoE-Serving-OSDI26]]
- **核心论文（MLSys 2026）**：[[BLASST-MLSys26]]、[[MAC-Attention-MLSys26]]、[[ContextPilot-MLSys26]]、[[SkipKV-MLSys26]]、[[IntAttention-MLSys26]]、[[SparseSpec-MLSys26]]、[[Hippocampus-MLSys26]]、[[Flashlight-MLSys26]]、[[OSWorld-Human-MLSys26]]
- **核心论文（NSDI 2026）**：[[Symphony-NSDI26]]、[[DroidSpeak-NSDI26]]、[[PlanetServe-NSDI26]]、[[Libra-NSDI26]]、[[ServeGen-NSDI26]]
- **关联概念**：[[KV-Cache]]、[[Sparse-Attention]]、[[Chunked-Prefill]]、[[Prefix-Caching]]、[[LLM-Serving]]、[[Quantization]]、[[Speculative-Execution]]、[[AI-Agent-Systems]]、[[ML-Compilers-and-Kernels]]
