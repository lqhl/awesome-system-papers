---
type: paper
title: Zorse：异构 GPU 集群上的 LLM 训练效率优化
full_title: "Zorse: Optimizing LLM Training Efficiency on Heterogeneous GPU Clusters"
venue: MLSys
year: 2026
source_pdf: "[[26657d5ff9020d2abefe558796b99584.pdf]]"
source_md: "[[26657d5ff9020d2abefe558796b99584.md]]"
tags: [heterogeneous-clusters, pipeline-parallelism, zero-redundancy, cpu-offloading, auto-parallelism, distributed-training]
updated: 2026-11-30
---

# Zorse：异构 GPU 集群上的 LLM 训练效率优化

> **原题**：Zorse: Optimizing LLM Training Efficiency on Heterogeneous GPU Clusters

## 核心问题与洞察

同构集群在很多组织那里根本不可得：GPU 按代际增量采购，云端新卡难订、旧卡也常常订不到 32 张以上，于是把不同代际的卡拼起来是唯一能凑出算力的办法（§1）。但这带来三个必须同时处理的问题：算力与显存差异（要按每张卡的能力切活）、网络差异（节点内/跨节点、区域内/跨区域带宽差一个量级以上）、以及弱卡显存不足。

论文把现有方案的失败归到一处：**它们把「参数是否常驻」和「取参数的频率」绑在一起了**（§1、§2）。

- `PP + ZeRO-3` 省显存，但每个 microbatch 的每一层都要 AllGather 一次参数，通信量随 microbatch 数线性放大，这正是 PP 交错调度的基本形态。
- `PP + ZeRO-2` 每层每趟只取一次参数，吞吐高，但每个 stage 的完整参数常驻显存。图 1 在 8×V100 + 8×T4 上给出直接后果：模型变大时 V100 虽然算力是 T4 的三倍多、显存却相同，无法按算力比例分到工作，整条流水线被它的显存卡住（乃至 OOM）。
- `TP` 在层内切分，需要频繁 all-to-all；图 2 在常见 AWS VM 上显示 TP 的 GPU 利用率普遍低于 DP，只有带 NVSwitch 高带宽的 8×A100 才可比。

作者的洞察是一个调度层面的解耦：**取参数的频次不必与 microbatch 数绑定**。把每个 stage 再切成多个更小的 ministage，并采用「先把一个 ministage 的所有 microbatch 前向做完再进入下一个」的顺序交错，就能做到每层每趟只 AllGather 一次；同时因为同一时刻只需要当前 ministage 与正在预取的下一个，参数也不必全量驻留。于是通信量贴近 ZeRO-2、显存占用随 ministage 数增加趋近 ZeRO-3——把一个二选一变成了可调的连续区间（表 1）。

## 核心设计

### 1. 流水线高效的 ZeRO DP：交织 ministage（§3.1.1，图 3）

图 3 的例子是 20 层模型、3 个 microbatch、3 个 GPU group（每 group 4 个 ministage），层数按各组算力分到 8/4/8。梯度与优化器状态照旧在各 DP group 内分片。运行时不活跃的 ministage 参数下放到 CPU，GPU 上只保留当前与预取的两个 ministage。这与传统交错流水线（1F1B 调度）不同：后者按 microbatch 交错，若参数是分片的就必须为每个 microbatch 重新聚合。

### 2. 交错优化器更新（§3.1.2，图 4）

每个 ministage 的反向一结束就立刻做它的优化器步，而不是等整个反向传播跑完。两个收益：反向过程中刚用完的梯度可以立即释放，峰值显存下降；优化器步需要的组内梯度平均（通信）可以塞进下一个 ministage 的计算窗口，而在「全部算完再统一更新」的调度里这段通信无处可藏。

### 3. 激活检查点与下放（§3.1.3）

逐层做激活检查点，层间激活丢弃后重算。但顺序执行「所有前向再所有反向」意味着**所有 microbatch、所有层的层边界激活都要同时驻留**：对 batch `B`、`L` 层、序列长 `S`、隐层 `H`、每参数 `D` 字节，这部分就是 `B × L` 个 `S × H × D` 字节，小规模训练也能到数 GB。因此 Zorse 把层边界激活也下放到 CPU，前向时写回、反向时预取，GPU 上只保留当前与预取 microbatch 的激活。

这项设计对宿主内存是有硬要求的：论文最大模型需要 **130 GB** host memory，其 AWS 8×A100 机器提供 **1152 GB**；每卡 PCIe 上行 **16 GB/s**，作者据此认为 CPU-GPU 传输不会成为瓶颈。

### 4. 异构流水线并行（§3.2，图 5）

stage 之间允许 GPU 数量与型号不同。图 5 的例子是跨两个 region 的 3 节点（分别 1、2、4 张不同类型卡）：把区域 1 的两个节点并成一个 3 卡 stage、区域 2 的一个节点作 4 卡 stage，只需两个 stage，且把高带宽留给区域内 DP、把 PP 通信压到跨区域链路上；传统 PP 为保持等长则要切成 6 个单卡 stage。

代价是 stage 间通信从一对一变成多对多重排。Zorse 按「本 stage 各 microbatch 的预计完成时间」与「下个 stage 各卡的剩余计算时间」配对：第 i 个完成的 microbatch 交给剩余运行时间第 i 高的卡，从而把工作量压向更空的卡。

### 5. 规划器：先切集群，再切模型（§3.3，图 6）

**剖析**：测量节点内/节点间带宽、在每张卡上剖析小 batch 的层运行时并拟合成线性模型预测未见 batch；按 ring 实现建模 AllGather/ReduceScatter 延迟。为加速，节点内剖析并行化，跨节点只测不重复的 VM 组合。

**Phase 1 集群切分**：把集群看成带权完全图（边权为带宽），求 min-k cut，使组间带宽最小、组内走快链路。精确算法复杂度 `O(N^k)`，改用 SPLIT 贪心（保证 2−2/k 以内），单次 min 2-cut 为 `O(N³)`、跑 N 次，整体 `O(N⁴)`。

**Phase 2 模型配置**：层按各 group 聚合处理速度（每卡层速之和）成比例分配，再等分成 ministage 并以轮转方式铺到各 group；group 顺序按组内带宽降序排，以缩短首个 ministage 无法重叠的启动开销。随后枚举 batch size 与每 group 的 ministage 数，共 `O(B · L)` 个组合，用轻量延迟/显存模型挑最快且不超显存的解。

延迟模型为 `L_total = (L_fwd + L_bwd) · N_ministages + L_startup`，显存模型为 `M_params + M_grads + M_optim + M_activations`，并把参数/激活下放与 FP16 混合精度的两份参数副本都计入。

### 6. 实现要点（§4）

基于 PyTorch FSDP 改造：前向结束后立即 reshard 并下放 ministage 参数、反向时再取回；把 FSDP 在「第一个 microbatch 反向结束就 reshard」的默认行为推迟到所有 microbatch 完成；预取器只取下一个 ministage；为每个 ministage 建独立优化器。通信上，DP 用 NCCL，PP 跨 group 用非阻塞的 GLOO P2P——NCCL 的阻塞式 P2P 在异构 PP 的环形依赖下会死锁；GLOO 用不了 NVLink，但 PP 通信主要在跨 group 且多在流水线启动阶段发生。重叠方面按**层**而非 ministage 分片取参数，使首层就绪即可开始计算；下放/预取走独立 CUDA stream 不阻塞计算，优化器步在 GPU 上完成后才下放。

## 关键证据

三套集群、最多 128 卡、模型最大 65B，全局 batch 固定 100 万 tokens、FP16 混合精度并启用激活检查点（§5.1）。Cluster A：4×H100 + 16×A100（节点内 NVSwitch、节点间 50 Gbps）；Cluster B：8×A100 + 16×A10G + 16×V100 + 24×T4；Cluster C：跨两个 AWS region 的 128 卡（区域内 16×A10G + 48×T4，另一区域 16×V100 + 48×T4），单卡显存不超过 24GB。序列长度分别为 4096/1024/512。baseline 为 TorchTitan-Het、HexiScale、Cephalo。**表 3（TFlops 与 HFU）在解析稿中是图片，此处只引正文叙述的相对倍数。**

1. **总体**：相对所有 baseline 最高 **3×** 训练吞吐；Cluster B 上 **1.5×–4×**；Cluster C 在高延迟跨区域、单卡显存受限的条件下仍稳定保持 **1.5×** 优势（§5.2）。
2. **与同构训练对照（图 8）**：在「最大可训练模型」这一设置下，用整个异构集群训练时每类 GPU 的 HFU 与只用该类型同构子集训练时**相当**，即拼卡没有牺牲效率。
3. **交错因子扫描（图 9，两个同构集群 16×A100 / 16×A10G 以隔离异构因素）**：从 1 个增到 2 个 ministage 因流水开销有小幅吞吐下降，继续增加吞吐基本持平而显存持续下降；最大交错下显存降 **40%**、吞吐只降 **20%**；下放开销在所有工作负载上 **低于 3%**。
4. **规划器**：全部工作负载 **3 分钟内**完成规划；延迟模型误差 **低于 10%**、显存模型误差也在 10% 以内（图 12）。剖析时间占大头，但通过并行化与去重使随卡数呈次线性增长。
5. **PP+DP vs PP+TP（图 11，Cluster A 这种节点内 NVLink 的 TP 理想场景）**：Llama 7B 与 13B 上 PP+TP 都打不过 PP+DP，原因是 gather/reduce 的串行依赖使重叠不完全。
6. **baseline 失效模式的具体数字（Cluster B）**：HexiScale 把 Llama 33B 切成 16 个以上 stage，而模型只有 40 层；A100 的 TFlops 是 T4 的 5 倍，按算力平衡需要成比例的层数。V100 与 T4 显存相同但前者快 2 倍，A10G 与 V100 算力接近而显存多 1.5 倍（§5.2）。

## 隐含假设与批判性分析

1. **「3×」里混着「能训」与「更快」。** Cluster A 上 TorchTitan-Het 在大模型上 OOM，HexiScale 则因显存压力退到次优切分（H100 得不到充分利用）；对这些配置报出的 TFlops 差距不是同等可行方案间的效率差。论文把 OOM 与勉强可跑的基线并排列出，读者容易把可行性收益读成性能收益。
2. **baseline 的调优预算不对等。** TorchTitan-Het 是作者自己为异构场景改造的适配版（「试了不同 DP(ZeRO-2)/PP/TP 组合并报最好」），而 Cephalo 只有 ZeRO-3 + 梯度累积一种形态，却被放进它最吃亏的多 region 场景；这两者的对比强度并不相同。
3. **用 CPU 显存换带宽有两个外部前提。** 所有 ministage 参数与层边界激活都要放进宿主内存，最大模型需 130 GB；而「低于 3%」是在 16×A100 与 16×A10G 两套同构集群上测的，16 GB/s 是这批 AWS VM 的每卡 PCIe 上界。算力更高的卡「算得快、传得慢」，相对下放开销会上升，所以这个结论不宜直接外推到 H100 级集群。
4. **跨 group 的 PP 走 GLOO 是一条实现级的妥协。** 它避开了 NCCL 阻塞 P2P 的死锁，但用不上 NVLink；论文依赖「流水线跑满后计算能盖住 GLOO 开销」，这意味着启动与气泡阶段必须暴露这部分成本——pipeline 越浅、集群越小，这项越不利，而这恰恰是异构小集群的常见形态。
5. **明确不支持 TP，边界因此是人为划定的。** 单层装不下的模型（远超 65B 评测范围）不在覆盖内，作者把 DP+TP/上下文并行列为未来工作。所以「异构集群上可训练的最大模型」这一维度尚未开量，65B 也远小于动辄百 B 以上的前沿规模。
6. **规划器的抽象可能把差异抹平。** 集群被建模成 pair-wise 带宽的 min-k cut（2−2/k 近似），层运行时用线性模型外推；延迟误差低于 10% 是在它自己枚举出的候选集上验证的。当两个候选的预测差小于模型误差时，选错不会被察觉，而线上代价是整轮训练。

## 关联脉络

- [[Model-Parallelism]]：Zorse 的贡献是在 PP × DP 这个二维平面上重画调度。表 1 说明「参数驻留量」与「取参数频次」可以被调度解耦，这一条对任何 PP 组合都成立，也是它对 3D 并行框架（如 HexiScale）最直接的反驳。
- [[GPU-Collective-Communication]]：把通信量从「每 microbatch 一次 AllGather」降到「每层每趟一次」，等于把 collective 的**频率**当成设计变量，而不只是靠 overlap 去隐藏固定开销。
- [[Compute-IO-Overlap]]：交错优化器更新把 DP 的梯度平均塞进下一个 ministage 的计算窗口，是把非计算工作填进流水线空隙的典型手法。
- [[Memory-Tiering]]：参数与层边界激活下放到 CPU、GPU 上只留当前与预取的两份；下放开销低于 3% 是这个分层策略能被接受的前提。
- [[DeepSpeed]]：ZeRO-2 与 ZeRO-3 的取舍（显存 vs 每次计算都要 AllGather）是全文的坐标原点，Zorse 要的是两者之间可连续调节的中间点；跨 group PP 之所以换用 GLOO，也起因于 NCCL P2P 的阻塞语义。
- [[veScale-FSDP-MLSys26]]：同批次工作同样以 ZeRO 分片为基座，但走「灵活分片格式 + 结构感知规划」路线；两者都把分片边界当作一等设计对象，只是一个为结构感知、一个为异构负载均衡。
