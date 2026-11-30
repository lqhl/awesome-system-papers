---
type: paper
title: MoEBlaze：突破现代 GPU 上 MoE 训练的显存墙
full_title: "MoEBlaze: Breaking the Memory Wall for Efficient MoE Training on Modern GPUs"
venue: MLSys
year: 2026
source_pdf: "[[2b44928ae11fb9384c4cf38708677c48.pdf]]"
source_md: "[[2b44928ae11fb9384c4cf38708677c48.md]]"
tags: [moe, activation-memory, token-routing, kernel-fusion, activation-checkpointing, gpu-kernels]
updated: 2026-11-30
---

# MoEBlaze：突破现代 GPU 上 MoE 训练的显存墙

> **原题**：MoEBlaze: Breaking the Memory Wall for Efficient MoE Training on Modern GPUs

## 核心问题与洞察

MoE 训练的显存账本里，参数只占一半，另一半是**激活**。作者把激活开销拆成两个具体来源（§2）：

1. **路由缓冲区**。token-choice MoE 要把 token 按路由结果物理搬运到 per-expert 缓冲，为此必须存下「索引 + 压缩后的 token 数据」，显存正比于 `L × K × d`。以 DeepSeek 的一层为例：`L ≈ 200 万` token、`K = 4`、`d = 6144`、bf16，作者指出**单层仅一个路由缓冲就可能吃掉近百 GB**。
2. **专家 FFN 的中间张量**。第一层投影产出 `L_i × h` 的中间激活，聚合后前向为 `O(L × h)`，反向要保存的量远高于此；同一 DeepSeek 配置下 `h = 24576`，激活占地同样可观。SwiGLU 这类门控激活会进一步放大，因为 `a = xW1`、`b = xW2`、`sigmoid(a)`、`SiLU(a)` 与最终乘积都要为反向保留。

两个来源有共同本质：**都是为了「让 token 按 expert 排队」而物化中间结果**。既有做法在这条路上只做微调——容量因子限流/丢弃 token（Switch、GShard）会损模型质量；MegaBlocks 用块稀疏改写避免了 padding 与丢弃，但 per-expert 的压缩缓冲与中间物化仍然存在；TurboMoE 优化 gating 路径的融合，也没有取消路由缓冲。

作者的洞察是：**路由只需要「索引」，不需要「数据副本」**。既然专家 MLP 计算本质是对原始激活张量按索引的 gather，那就在原张量上按需 gather、把结果直接归约回输出，中间只保留纯索引（token id 与 expert id），这些索引极轻量。由此把路由缓冲区从 `O(L×K×d)` 降到 `O(L×K)` 量级的元数据，同时因为索引与计算紧耦合，天然带来访存与计算重叠的机会。

## 核心设计

### 1. 四个索引结构取代 token 缓冲（§4.1）

- **expert token indices**（`L × K`）：按 expert 拼接的 token id 列表，专家据此 gather 自己的输入。
- **expert token offsets**（`E + 1`）：每个专家的 token 数前缀和，给出该专家 token 列表的区间。
- **token expert indices**（`L × K`）：上者的逆映射，按 token id 排序存其路由到的 expert id，用于对中间结果做合并访存。
- **token index map**（`L × K`）：记录每个 token 的 k 个输出在中间结果缓冲中的位置，供最后加权求和直接 gather。

图 2 用 `L=6, E=4, k=2` 的显式例子走了一遍这四个结构（例如 token 0 路由到专家 2、3，其 `token index map[0] = {5, 7}`）。

### 2. 无物化的前向与反向（§3）

- **前向**三步：gating 后只建索引，不为 routed token 分配任何激活缓冲；专家 MLP 直接从**未置换**的原始激活张量 on-the-fly gather 计算，只保留两层 MLP 之间那一个中间结果用于反向；第二层 MLP 与加权求和融合，用 token expert indices 直接归约进输出张量。
- **反向**三步：用同一套反向映射，把 `(L, d)` 的输出梯度 scatter 到 `(L×K, d)` 的路由梯度位置（不需要先 materialize 一份 routed gradient 缓冲）；用 checkpoint 的中间结果算权重梯度；最后按 k 个专家累加回输入梯度，同样用索引做 on-the-fly 归约。

### 3. 无原子操作、无全局排序的索引构建（§4.2）

排序式构建（把 `(expert id, token id)` 展平成长度 `L·K` 的数组再按 expert id 全局排序）要跑多趟 radix sort，对 `O(LK)` 数据反复走全局内存，还被迫拆成多 kernel 流水（多趟排序、分段扫描、索引恢复）。作者改为三步、每步都可并行且免原子：

1. **建稠密 token map**（`L × E` 位图）：每个 warp 负责一组 token 行，写入 top-k 的 `(i, e)` 位置；由于同一 token 的 expert id 互不相同，warp 内不会冲突。
2. **算每专家长度**：一个 CTA 负责稠密 map 的一列（一个专家），warp 级归约数非零项得到 `expert lengths`，再对长度数组做前缀和得到 offsets。
3. **路由索引**：先在共享内存内做 tile 级 exclusive scan，加上该专家的全局 offset 得到每个非零项在拼接列表中的最终位置（location map），再并行写一次即成。

### 4. SwiGLU 与激活重算的 kernel 协同（§5）

两个观察支撑这个协同：现代 GPU 上逐点激活计算快但**带宽受限**（LLM 训练里 `L ≫ d`，矩阵是 tall-and-skinny），而它的显存占用却随 batch、序列长度、FFN 维度线性增长。

- **epilogue 融合**：把 `W1`、`W2` 两次第一层投影与 SwiGLU 融合进同一 kernel，输入 `x` 只读一次（相对两次独立投影，输入读次数减半），`SiLU(a)` 在寄存器/共享内存内完成，只把最终输出写回全局内存，从而消除 `a`、`b`、`sigmoid(a)`、`SiLU(a)` 的写回与重读。
- **反向就地聚合**：两次投影共享输入 `x`，因此 `x` 的梯度来自两条路径；实现上把两条分支的激活导数融合计算，用 tiled reduction 就地累加，不留临时全局缓冲。
- **激活 checkpoint**：前向不保存 SwiGLU 的中间 `SiLU` 结果，反向用廉价的逐点重算换回显存（`S_recomp ← SiLU(A)`）。Algorithm 1 给出完整前反向伪代码。

## 关键证据

测试床是**单张 `NVIDIA H100`**，PyTorch 2.0.1 + CUDA 12.1；测量对象是**单个 MoE 层的端到端训练时间**（前向 + 反向，排除优化器更新），基线是 MegaBlocks；配置为 7 组（表 1，解析稿中为图片），其中 FFN 隐维固定为输入维的 4 倍。

- **SiLU 显存**（图 3，正文叙述）：所有配置均优于 MegaBlocks；最显著的 conf4（`D_input = 2048, E = 16, L = 1024, B = 32`）只用 **6,100 MB**，对比 MegaBlocks 的 **22,000 MB**，约 3.6 倍降幅。小配置如 conf1（`k = 1`）收益较小，因为节省量正比于序列长度 `L` 与激活专家数 `k`。
- **SiLU 速度**（图 4，正文叙述）：加速比 **1.4 倍–3.7 倍**，最大值同样在 conf4；作者归因于三点——更轻的 dispatch/permute 延迟、免多趟排序的索引构建 kernel、以及利用 H100 warp-group MMA、TMA 的融合 batched-GEMM。
- **SwiGLU 显存**（图 5，正文叙述）：峰值激活常低于基线一半；conf3 上 MegaBlocks 超过 **40,000 MB**，MoEBlaze 约 **10,000 MB**，即约 4 倍降幅。
- **SwiGLU 速度**（§6.6，正文叙述）：加速比 **2 倍–6.2 倍**，比 SiLU 更稳定，原因是复杂激活放大了融合 kernel 与「少读少写」的收益。
- **摘要与结论口径**：摘要写「超过 4 倍加速、超过 50% 显存节省」，结论写「峰值激活显存降低超过 4 倍、端到端训练加速达 6.2 倍」。这些是跨配置的上界，不是任一单配置同时达到。
- **口径提醒**：解析稿中图 6 的 caption 写「using SiLU as the activation function」，而 §6.6 讨论的是 SwiGLU 速度并指向「Figure 4」；正文与图注对哪张图对应哪种激活存在不一致，引用具体加速倍数时应以正文 §6.4/§6.6 的叙述为准。

## 隐含假设与批判性分析

1. **收益是逐层 kernel 级的，不是端到端训练吞吐**。实验只测单卡单层的前向+反向，排除优化器更新，也排除任何通信。而 MoE 训练的真实形态是多卡 EP，token 必须先经 all-to-all 才能落到本地专家上——那时「在原张量上 gather」的前提就变成「在 all-to-all 之后重建这些索引」，作者明确把分布式扩展列为未来工作。所以「超过 4 倍加速」不能直接外推到集群训练。
2. **稠密 `L × E` map 的代价没被计入叙事**。第 3 步的第一件事就是分配一张 `L × E` 的稠密 token map；在 `L ≈ 200 万`、`E = 256–384` 的 DeepSeek 级配置下，这张图本身的分配与构建工作量都是 `O(L·E)`，远大于被消除的 `O(L·K)` 索引。虽然元素类型更小、仍远小于 `L×K×d` 的激活缓冲，但论文没有报告这张图的显存占用与构建耗时，无法判断它在极端配置下是否成为新的墙。
3. **基线只有 MegaBlocks，硬件只有 H100**。MegaBlocks（2023）已是较老基线，TurboMoE、DeepSpeed-MoE、TransformerEngine 等未纳入比较；7 组配置是把 FFN 隐维固定成 `4d` 的人造网格。而作者自己把加速的一部分归因于「用了 H100 的 warp-group MMA / TMA」——这部分是 kernel 工程与新硬件的红利，不是「消除缓冲」这一算法的必然结果，换到别的架构（例如非 Hopper）收益结构会不同。
4. **「不牺牲精度」只是构造性论证，没有实测**。方法确实不丢 token、不 padding，因此等价性是逻辑上的；但激活 checkpoint 用重算换显存会改变数值路径（重算的 `SiLU` 与保存的原值在浮点上未必逐位一致），且 Algorithm 1 仍然 `Store A, B, Yswi`——与「消除中间物化」的表述之间有张力：真正被省略的到底是 `SiLU`、`sigmoid`，还是两者之外的东西，论文没有给出逐张量的前后对照表。全文也没有任何训练 loss 或下游精度数据。
5. **dropless 的尾部没有刻画**。无 padding、无丢弃意味着某些专家的 token 数可能极少，落到 GEMM 上就是极小的 M 维——索引化 gather 在这种极不规则的尾部上是否仍高效、负载极不均衡时 SM 占用如何，论文只给了 7 组合成配置，没有偏移到真实路由分布（作者在动机里用 DeepSeek 配置算显存，但实验用的不是真实路由 trace）。
6. **结论里的 6.2 倍与摘要的 4 倍口径不一致**。摘要写「超过 4 倍加速、超过 50% 显存节省」，结论写「峰值显存降超过 4 倍、加速达 6.2 倍」，而正文的区间是 1.4–3.7 倍（SiLU）与 2–6.2 倍（SwiGLU）。4 这个数字在加速与显存两个维度上都被复用，读者容易把「某配置的显存降幅」当成「通用加速比」。

## 关联脉络

- [[MoE]]：把 MoE 训练的路由-计算链路重写为「索引驱动、零物化」，是 MoE 系统实现层面的一次结构性简化。
- [[GPU-Memory-Management]]：核心是激活显存的生命周期管理（消除缓冲 + checkpoint 重算），与 PagedAttention 那类为 KV 设计的显存管理面向不同对象但同属显存账本问题。
- [[Kernel-Scheduling]]：免全局排序的三步索引构建本质是把「一次多趟串行 kernel 流水」换成「三次无原子并行 kernel」，减少 launch 与全局内存往返。
- [[ML-Compilers-and-Kernels]]：融合投影 + 激活 epilogue、以及反向就地聚合，属于算子融合与重算策略的经典权衡（算力换带宽/显存）。
- 同批次 [[FarSkip-Collective-MLSys26]] 解决跨卡通信暴露，MoEBlaze 解决单卡显存与访存；论文自己把分布式扩展留作未来工作，两者恰好拼成 MoE 训练的两层瓶颈。
- 同批次 [[CRAFT-MLSys26]] 在推理侧用「省显存换更大 KV cache/更大 batch」，与 MoEBlaze 训练侧「省激活换更大 batch」是同一类取舍在两个阶段的镜像。
