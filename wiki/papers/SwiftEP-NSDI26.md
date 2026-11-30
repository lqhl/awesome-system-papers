---
type: paper
title: SwiftEP：用 Buffer 融合与 TMA 卸载加速 MoE 推理
full_title: "SwiftEP: Accelerating MoE Inference with Buffer Fusion and TMA Offloading"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-li-xingyi.pdf]]"
source_md: "[[nsdi2026-li-xingyi.md]]"
tags: [moe, expert-parallelism, all-to-all, nvlink, tma]
updated: 2026-11-30
---

# SwiftEP：用 Buffer 融合与 TMA 卸载加速 MoE 推理

> **原题**：SwiftEP: Accelerating MoE Inference with Buffer Fusion and TMA Offloading

## 核心问题与洞察

MoE 用专家并行（EP）把专家摊到多卡上，代价是 dispatch 与 combine 两次 all-to-all。本文只盯**prefill**：它决定 TTFT，且一次要处理成千 token，通信成本被放大（§1）。现在的 SOTA 通信库（`DeepEP`）已经会用 two micro-batch overlap（TBO）把通信与计算叠起来，但作者测出两个病灶：

1. **SM 被通信吃掉太多**（§3.1）。H20 有 78 个 SM，`DeepEP` 默认占 **24 个**来跑通信，计算只剩 54 个——只有理想情况的 **69%**。profile 后发现这些 SM 的 71% warp 在干一件很笨的事：把 tensor compute buffer 里的小而散的数据段**拷贝**到 RDMA send buffer，再把 NVLink buffer 的数据拷回 compute buffer（图 3）。
2. **NVLink 带宽打不满**（§3.2）。以 4096 token、7168 隐维、top-8 的 DeepSeek-V3/R1 配置为输入，作者推出算法带宽上界：EP=16 时 $B_{max}=400\text{ Gbps}\times 15/8 = 750$ Gbps（约 94 GB/s），EP=32 时 $400\times 31/24 \approx 516.7$ Gbps；实测差距显著（图 5）。把 `DeepEP` 的 NVLink 转发换成「按理想时间直接完成」的仿真后，带宽立刻贴到上界——说明瓶颈就在**机内转发**这一环。

根因是 `ld/st` 机制：数据先 load 进寄存器再 store 到远端显存，而单 SM 的 64K 个 32-bit 寄存器即使全用上也只跑出约**峰值一半**的 NVLink 带宽（§3.2）。CE（copy engine）则受 CPU–GPU 同步延迟拖累。

**核心洞察**（§3.3）：既然瓶颈是「多一次搬运」和「用通用线程搬」，那就 (i) 把 compute buffer 与通信 buffer **合成一块**，让张量直接生在可被网卡/NVLink 访问的地址上；(ii) 把机内搬运交给 **TMA** 这类硬件异步引擎，SM 只发指令就走。

## 核心设计

在 `DeepEP` 的 internode kernel 上扩展，约 **2500 行** CUDA/C++，不改推理框架内部逻辑、只暴露融合 buffer 的元数据（基址与内存布局），实现已开源为 `DeepEP` 的 `tencent-zcopy` 分支（§7）。

### 1. 两类 Buffer 融合（§5.1，图 7/图 8/图 9）
- **RDMA buffer fusion**：在**发送端**把 tensor compute buffer 与 RDMA send buffer 合一。attention 层直接把输出写进 RDMA 已注册区，dispatch 无需暂存。
- **NVLink buffer fusion**：在**接收端**把 NVLink receive buffer 与 compute buffer 合一，省掉接收侧的回拷。
- **combine 直接复用 dispatch 阶段预分配的 NVLink buffer**——因为专家输出与 dispatch 时输入布局相同，这一「顺手」的设计让 combine 不需要第二块融合区。

### 2. 融合带来的三个新问题与对策（§4.1，§5.2）
- **问题：段太小太散**。融合后没有 gather 机会，top-k 权重一段只有约 32 字节；且融合 buffer 变大，超出 RNIC 片上 MTT cache 可缓存范围，每次 DMA 都可能多级页表走查。对策是 **WQE post coalescing**（图 10）：一个 WQE 挂多条 SGE 组成链表，把散段打包进一次提交。消融显示该项单独带来最高 **50.4%** 带宽提升（FP8 更敏感，因为量化 scale 让它更碎）。
- **问题：单 QP 串行**。所有 channel 共用一个 QP，多级寻址延迟被串起来放大（图 11）。对策是 **QP transmission parallelization**（图 12）：融合 buffer 按 channel 切成多段，各绑独立 QP，一个 QP 卡在页表走查时其他 QP 继续发。该项是收益最大的单项，带宽提升 **2×–5.8×**。而**只做 RBF 不做 QTP 会让带宽下降最多 85%**——这是全文最诚实的一条负结果。
- **问题：接收端无法预知落点**。融合后发送方必须直接写到最终地址，而地址取决于动态 token 数。对策是改写 **notify**：把完整的 token 分布**广播给机内所有 GPU**，让每个发送方自己算出目标偏移（§5.3）。combine 则改用 **pull**：接收方本来就从 dispatch 阶段知道远端 buffer 地址、数据在 combine 开始时必定就绪、且 TMA 支持逐元素累加，只用自己的 SM 就能把多个专家的输出 reduce 进来。

### 3. TMA 卸载到跨 GPU（§6，图 13）
TMA 原本只服务机内 global↔shared。作者用 **CUDA Context IPC**（`cudaIpcGetMemHandle` 把 NVLink buffer 的 handle 广播给机内其他 GPU）让 TMA 获得远端显存访问权限。传输被组织成「load 到 shared memory → 再 store 到对端 global」的组合：multicast 用 push（必须等 RDMA 到达），reduce 用 pull 并配 store-with-accumulate。两个补充优化：**动态 shared memory + 按 token 隐状态粒度对齐**（让一次指令搬完一个 token），以及 **数据传输重叠**（先异步发起大块隐状态的 load，同时把小的 scale/index/weight 的 load 与 store 做完，图 14）。

## 关键证据

平台（§8.1）：**2 节点 × 8×H20**（EP=16）与 **4 节点 × 8×H20**（EP=32），机内 900 GBps 双向 NVLink/NVSwitch，跨节点 RoCEv2 + 每卡双口 2×200 Gbps CX7 + TH5 交换机；端到端另有一台 2 节点 × 8×Hopper 集群。基线是 `DeepEP`。

- **SM 占用（表 1）**：dispatch 与 combine 每卡从 **24 → 12**（EP=16，−50%）、**24 → 8**（EP=32，−66.7%），FP8 与 BF16 相同。
- **算法带宽（图 17）**：相对 `DeepEP` 提升 dispatch FP8 **101.8%**、BF16 **107.5%**、combine **119.7%**，且工作点贴住 §3.2 的理论上界。
- **单项消融**：QTP **2×–5.8×**、WPC 最高 **50.4%**（图 16）；TMA 卸载 multicast 最高 **+92.6%**，但**朴素地把 reduce 也交给 TMA 反而掉带宽**——因为 reduce 时每个 SM 要同时处理多 token，静态 shared memory 不够；换成动态分配后 combine 侧回升 **1.7×–2.5×**（图 18）。
- **端到端（§8.4）**：DeepSeek-R1，EP=16 + attention 侧 DP=16，SGLang + TBO + FP8 dispatch，batch 32、输入 1024、**输出长度设为 1**、上下文 64K、chunked prefill 32K，每卡输入吞吐（ITPS）提升 **21.2%**。
- **机制边界（§9）**：训练阶段因为要保留中间激活做反向，无法直接复用同一块 buffer，需多 buffer 交替预注册；WQE 聚合在 SGE 过多时会被 PCIe 头开销反噬，经验阈值在 CX7 上是**数百条 SGE**；QP 数量受专家数上界约束（当前开源模型最多 384 专家、每 RNIC 对 4 QP → 192 QP），远低于网卡容量。

## 隐含假设与批判性分析

1. **一处数字对不上**：摘要与 §1 写「EP=16/EP=32 分别提升 **93.8%/119.7%**」，但 §8.3 给的三个数是 101.8%（dispatch FP8）、107.5%（BF16）、119.7%（combine），93.8% 在正文任何实验里都没再出现。读者无法判断它对应哪个操作。
2. **「SM 占用降低 50%/66.7%」有一半是配置结论**：§8.2 明确说 SM 数是**手工配置**的，「通常设为打满带宽所需的最小值」。所以这不是「同样的 kernel 变省了」，而是「达到同等带宽现在只需 8–12 个 SM」。作者写清楚了，但这个口径与「通信开销减半」的直觉不同——真正的收益是**同样的带宽占用的 SM 更少**，从而 TBO 下留给计算的 SM 更多。
3. **端到端只测了 prefill**：输出长度被设为 1，等于把 decode 完全排除。而 decode 阶段的 all-to-all 是「消息极小、延迟主导」的另一类负载，buffer fusion 省下的拷贝在总时间中占比很小，TMA 的 shared memory 中转反而可能成为新瓶颈。论文用「prefill 主导 TTFT」为这个选择辩护，但没有给出 decode 下的任何数字，因此不能推断 MoE 服务整体提升 21.2%。
4. **只有 H20**：H20 是「弱算力 + 强 NVLink」的极端配置，24/78 的 SM 税在 H100/H200（132+ SM、算力高得多）上占比更小，而在 AMD/国产加速器上 `DeepEP`+TMA+IBGDA 这套组合根本不可用。§8.4 的 Hopper 集群只用于端到端、没有重复微基准，无法判断结论的可迁移性。
5. **「零拷贝」是有限度的**：TMA 路径仍然是 global → **shared memory** → 远端 global，收益来自「SM 少干预」而非「不经过片上存储」。图 18(b) 的负结果正好暴露了这一点：shared memory 容量直接决定 reduce 的可用并发。
6. **融合 buffer 的复用与层间流水冲突**：buffer 预注册后「跨层复用」（§4 与 §9）。若同一块 send buffer 被相邻两层复用，两层的 dispatch 就无法重叠，这与 TBO 的 2-micro-batch 重叠目标部分矛盾。论文没讨论 buffer 数量与重叠深度的取舍。
7. **布局契约外溢到框架**：融合要求 attention 输出直接写进 RDMA 区、MoE 输入直接从 NVLink 接收区读，意味着**层间的张量布局变成跨组件契约**。任何框架侧的改动（融合算子、chunked prefill 的切分方式、量化格式变化）都要重新对齐，作者以「只改内存地址参数」一句带过。

## 关联脉络

- **通信库谱系**：`DeepEP`（NVLink multicast + TBO，本文直接基线与实现载体）、`NCCL`（ring allreduce，为对称集合通信设计）、`TCCL`（机内优化）、`MegaScale-Infer` 的 `M2N`（面向 decode、借 CPU 做跨节点）。SwiftEP 的位置是「prefill 段 + 直接 GPU-GPU + 融合 buffer」。
- **概念归属**：这是 [[GPU-Collective-Communication]] 在 [[MoE]] 上的具体化；核心手段（省 SM、打满互联、与计算重叠）属于 [[Compute-IO-Overlap]]；TMA + shared memory 的中转属于 [[ML-Compilers-and-Kernels]] 的算子工程范畴；跨节点侧的 QP/RDMA 细节与 [[RDMA]] 直接相关。
- **同批次的 all-to-all 视角**：[[FAST-NSDI26]] 从**调度器**角度处理 All-to-All(v)（机内重平衡抗倾斜、跨层约束抗 incast），[[HeteCCL-NSDI26]] 从**拓扑合成**角度生成近优调度。三者互补：SwiftEP 优化单次 all-to-all 的实现效率，FAST 优化并发流的排布，HeteCCL 优化异构拓扑上的算法选择。
- **上游/下游**：端到端依赖 [[SGLang]] 的 TBO 与 chunked prefill；EP 的负载不均与专家放置属于 [[Model-Parallelism]] 的另一半话题，本文完全不碰（它假定 token 分布已由框架给出）。
