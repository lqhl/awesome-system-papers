---
type: paper
title: PyLO：PyTorch 可用的学习型优化器库
full_title: "PyLO: Towards Accessible Learned Optimizers in PyTorch"
venue: MLSys
year: 2026
source_pdf: "[[c45147dee729311ef5b5c3003946c48f.pdf]]"
source_md: "[[c45147dee729311ef5b5c3003946c48f.md]]"
tags: [learned-optimizer, kernel-fusion, cuda-optimization, distributed-training, memory-bandwidth, training-throughput]
updated: 2026-11-30
---

# PyLO：PyTorch 可用的学习型优化器库

> **原题**：PyLO: Towards Accessible Learned Optimizers in PyTorch

## 核心问题与洞察

学习型优化器（LO）在性能上早就有说服力：VeLO 用 4000 TPU-months 元训练后，在不调超参的情况下超过了精调的 NadamW 加调度基线（§1）。但它几乎没有被真正用起来，论文把原因拆成四条彼此独立的障碍（§2.2）：

- **框架错位**：最强的一批实现（Google 的 `learned_optimization`）是 JAX 写的，且重心在元训练而非部署，PyTorch 侧没有任何兼容层。论文的说法是要把学习型优化器带给剩下约 80% 的 ML 社区。
- **元训练代码污染**：现有库（Learned Optimization、Open-L2O）把元训练与元测试耦在一起，只想用预训练优化器的人被迫读懂整套元学习设施。
- **权重无法共享**：HuggingFace 上模型权重已成惯例，但没有任何机制分享优化器权重、其训练分布与评测结果。
- **单步开销**：LO 每步要为每个参数求一个小 MLP，训练侧对时长极度敏感，任何额外开销都会被直接拒绝。

真正的系统观察在最后一条上。朴素实现会为每个参数张量发起 **74–252 次 kernel launch**，每个中间结果都落到 global memory，等价于产生约「累加器个数 × mn」个字的内存流量，还要额外分配 `mn × d_feat` 的临时张量（§5.1）。而 LO 的算术强度极低：它是对全部参数逐元素跑一个极小的 MLP，属于「几百万个迷你 MLP 并行」的形态，PyTorch 的通用 `nn.Module` 是为批量图像/文本张量设计的，对这种形状天然不友好。

由此得到两条可操作的判断（§5.2）：特征构造可以**只扫一遍**参数张量；MLP 前向可以**融进**特征构造里，从而彻底不物化中间张量。瓶颈因此从「算不动」被重新定义为「访存与启动开销」。

## 核心设计

### 1. 库的切分：只留部署路径（§4）

四个模块：`pylo.optim` 管状态（per-parameter 累加器、特征计算、可配学习率缩放、`state_dict` 续训）；`pylo.models` 放优化器网络参数并接 HuggingFace Hub 做权重分发与版本化；`pylo.csrc` 是 CUDA 内核；评测代码拆到独立仓库 PyLO-Examples。切分的目的是让「用」与「元训练」彻底解耦，接口严格对齐 `torch.optim.Optimizer`，因而能直接叠加解耦权重衰减与学习率调度。

### 2. 两趟融合内核（§5.2）

LO 单步 = 构造特征 → 按均方值归一化 → MLP 前向 → 更新，其中更新量形如 `direction · exp(magnitude · α) · β`，`α, β` 固定为 0.01（§5.1）。

- **Kernel 1（统计）**：一次遍历参数，特征在寄存器里就地算出，只累加平方值；归约分三层（warp 内 shuffle → 共享内存聚合 → 原子加进 global）。每个 block 只需 `O(d_feat)` 共享内存、全局也只需 `O(d_feat)`，**与参数量无关**。
- **Kernel 2（应用）**：把归一化因子读进共享内存广播，重新构造特征，内联求 MLP 前向并写回参数。全程不物化任何中间张量，特征向量（`d_feat` 约 39）与隐层激活都留在寄存器。

代价是特征被算了两遍——用冗余计算换带宽，这正是论文声称的取舍方向。效果是 kernel 数从 74–252 降到 30–114，同时消掉 `mn × d_feat` 的临时分配，并保持与朴素实现数值等价（§5.2）。

图 4 用 [1000×1000] 的单层 MLP（无 bias）做对照：朴素版把每个算术与归约步骤都拆成独立 kernel，累计执行时间与 kernel 数都远高于融合版；按 kernel 类型拆开看，融合版把大量重复的小操作收进少数专用 kernel，small fc lopt 与 VeLO 呈现同样的模式。

### 3. 分布式优化器步（§7）

对 Adam 这类逐坐标优化器，让所有卡冗余算一遍优化器步是合理的；但学习型优化器每步计算很重，冗余就浪费。做法是把一次 all-reduce 拆成三步：**reduce-scatter 梯度 → 各卡非冗余地算自己那份优化器步 → all-gather 参数**（图 7）。论文指出学习型优化器天然适合这个变换，因为它除归一化外都是 per-parameter 的；也正因如此，将来做 ZeRO 式分片状态时，昂贵的 all-to-all 可以用只传 `d_feat` 个标量的分布式归一化替代（§7「Sharded Optimizer States」，留作未来工作）。

## 关键证据

评测硬件是单卡 A100 80GB（除非另注）。**解析稿中的表 2、表 3、表 4 均为图片，此处只引用正文叙述的数字。**

1. **单步吞吐**：ViT-B/16、batch 32 下，small fc lopt 从 39.36 升到 205.59 samples/s，VeLO 从 49.73 升到 191.18 samples/s（摘要）。对照对象是本论文自己实现的朴素 PyTorch 版本。
2. **单步时间降幅**：相对朴素实现，small fc lopt 的单步时间在 ViT-B/16 上降 86%、在 GPT-2（355M）任务上降 88%（§6，结论段给出 86–88% 的区间）。
3. **对 JAX 原始实现（图 5）**：在 80GB A100 上，JAX 版训练 1B 参数 transformer 直接 OOM，PyLO 可跑；在两者都能跑的规模上单步时间约差 2×（§6）。也就是说 1B 那一点证明的是「显存装得下」，不是吞吐领先。
4. **分布式步（4×H100，125M transformer）**：改用 reduce-scatter 后，small fc lopt 省 31.86 ms、VeLO 省 18.96 ms，相对 Adam 的单步开销降到 9% 与 13%（§7）。
5. **H100 上的大矩阵（8192×8192，对应 70B 模型 hidden size）**：追加 tensor core/WGMMA、异步拷贝与减少 MLP 全局读的 PyLO-CUDA++ 比 PyLO-CUDA 快 2.1×（附录 A，图 9）。
6. **收敛质量（ViT-B/16，ImageNet-1K，480 epoch / 150k step，batch 4096，H100）**：VeLO 78.45% top-1，Adam 77.22%；µLO 因只有 1000 步元训练视野，在 65k step 后发散，峰值 62.14%（§8.1）。加上 cosine 调度后 µLO 能稳定跑满 150k step、达到 71% top-1（§8.3）。
7. **语言建模（GPT-2 355M，FineWeb-EDU 10B tokens，batch 512，seq 1024）**：VeLO 取得最低最终 loss（§8.2）。
8. **合成 MLP 扫描（图 6）**：朴素实现单步常驻 400 ms 以上，CUDA 版把单步时间压下一个数量级；宽度扫描中朴素版本比 CUDA 版本差一个数量级。作者也承认 CUDA 版仍慢于传统优化器。
9. **数值正确性（附录 E）**：在 ImageNet 缩到 64×64、3 层 MLP（宽度 128）上跑 5000 步，PyLO 与原始 JAX 实现的 5 次训练曲线几乎重合，残余差异被归因于 PyTorch 与 JAX 的梯度计算方式不同。

## 隐含假设与批判性分析

1. **整套设计押在 `d_feat` 很小上。** 寄存器驻留 + 「重算换带宽」只有在特征维度约 39 时才成立。若学习型优化器演进到几百维特征、或引入跨参数交互（不再是纯逐元素 MLP），寄存器会溢出、重算的性价比也会翻转工程结论，而论文没有给出这个边界的敏感性分析。
2. **对照组是两个「非最优参考实现」。** 86–88% 的降幅是对本论文自写的朴素 PyTorch 版，2× 的差距是对未做系统调优的 Google JAX 参考实现；有多少来自布局/编译决策、多少来自库本身，原文未拆解。JAX 在 1B 模型 OOM 也只说明其内存管理更保守。
3. **规模离目标场景还差一截。** 端到端收敛实验最大到 355M，分布式实验是 125M/4 卡，而 LO 的相对开销随 batch 与模型增大而摊薄（图 1 正是这条曲线）。因此 9%/13% 的「相对 Adam 开销」不能外推到 7B 以上的真实预训练，而那正是学习型优化器最想赢的区间。
4. **元训练成本被当成外部给定。** VeLO 的 4000 TPU-months 由前作承担，PyLO 只降低部署侧门槛。对没有社区共享权重的任务，用户仍需自付元训练，这部分成本在论文的「可及性」论述中完全不可见。
5. **收敛证据强度有限。** ViT 与 GPT 各一套超参、一次 LR/权重衰减扫描；把 µLO 的发散归因于其 1000 步元训练视野是推断而非受控实验（换初始化或调度都可能改变结论）。µLO 加调度后仅到 71% top-1，也说明「调度能救回多少」本身高度依赖具体配置。
6. **分布式步的收益边界未刻画。** 只有当「单卡冗余计算」比一次 reduce-scatter + all-gather 更贵时该变换才划算，论文在 125M 模型 + 4 卡上验证，未给出不等式失效的临界点；同时分片优化器状态尚未实现，显存侧收益仍为空。

## 关联脉络

- [[ML-Compilers-and-Kernels]]：论文自述借鉴 FlashAttention 的 IO-aware 思路，把「中间结果不落 global memory」做成两趟融合内核，是同一类「以带宽模型指导 kernel 划分」的复用，只是对象从注意力换成了优化器 MLP。
- [[Kernel-Scheduling]]：kernel 数从 74–252 降到 30–114 说明在极小算子场景里启动与调度开销本身即主矛盾，这与面向大 GEMM 的调度优化是互补而非重叠的问题。
- [[GPU-Memory-Management]]：朴素实现需要 `mn × d_feat` 的临时张量，融合后归零；这同时解释了为什么 JAX 版在 1B 模型上 OOM 而 PyLO 能跑。
- [[DeepSpeed]]：分布式步的 reduce-scatter + 非冗余更新 + all-gather 正是 ZeRO 切分的第一层，作者明确把「分片优化器状态 + 只传 `d_feat` 标量的分布式归一化」列为后续工作。
- [[DreamDDP-MLSys26]]：同批次工作同样把优化与通信的顺序重排当作吞吐杠杆——它按层解耦同步并做细粒度调度以重叠通信与计算。
- [[DP-ZeRO-MLSys26]]：同批次工作把 DP 机制嵌进 ZeRO 分片，说明分片边界是可以承载额外语义的位置；PyLO 将来做分片学习型优化器会遇到同一类障碍（跨分片的归一化统计）。
