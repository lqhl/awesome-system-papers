---
type: paper
title: FlashAttention-4：面向 Blackwell 非对称扩展的内核流水线协同设计
full_title: "FlashAttention-4: Algorithm and Kernel Pipelining Co-Design for Asymmetric Hardware Scaling"
venue: MLSys
year: 2026
source_pdf: "[[72b32a1f754ba1c09b3695e0cb6cde7f.pdf]]"
source_md: "[[72b32a1f754ba1c09b3695e0cb6cde7f.md]]"
tags: [attention-kernel, blackwell, tensor-memory, softmax-emulation, pipeline-overlap, kernel-tiling, cuda]
updated: 2026-11-30
---

# FlashAttention-4：面向 Blackwell 非对称扩展的内核流水线协同设计

> **原题**：FlashAttention-4: Algorithm and Kernel Pipelining Co-Design for Asymmetric Hardware Scaling

## 核心问题与洞察

FlashAttention-3 是针对 Hopper H100 写的（warp specialization + 异步执行 + FP8），而产业界已快速转向 B200/GB200。Blackwell 的麻烦不是「更快」，而是**扩展不对称**：FP16/BF16 张量核吞吐从 H100 的 1 PFLOPS 涨到 2.25 PFLOPS（每 SM 每时钟 4096 → 8192 ops），但指数单元（MUFU）仍是每 SM 每时钟 16 ops、共享内存读带宽仍是每 SM 每时钟 128 字节，两者与 Hopper 相同（§2.2）。结果是注意力 kernel 的瓶颈从矩阵乘移到了非 MMA 单元。

论文的 roofline 分析把这个判断量化了（§3.1.1、表 1、表 3）：前向在 `M=N=d=128` 时共享内存 768 周期、MMA 与指数单元各 1024 周期，三者尚算均衡；但到 `M=256, N=d=128` 时共享内存涨到 1536 周期（因为共享内存操作数被多条 MMA 指令重复读取），MMA 与指数单元各 2048 周期。反向更糟：`M=N=d=128` 下共享内存 3328 周期已超过 MMA 的 2560 周期约 30%。引言把结论说得更直接——共享内存流量与指数运算合计超过 MMA 计算时间 **25–60%**。

第二条洞察来自硬件的**新原语**：Blackwell 每 SM 有 256 KB 张量内存（TMEM，按 32 列 16 KB 粒度分配），MMA tile 从 Hopper 的 64×128 变成 128×N，且 MMA 直接异步写 TMEM 而不占用寄存器；此外支持 2-CTA MMA 模式，一对 CTA 协作执行单个 MMA，各自只在本 CTA 的共享内存里暂存一半 B tile（§2.2）。这三点把「寄存器压力」和「共享内存流量」这两个老约束同时松动了，但 Hopper 的 MMA 指令没有前向兼容，简单移植既拿不到收益也可能跑不起来。

于是论文的问题定义是：**在张量核算力翻倍、其他单元不动的硬件上，重新分配「哪些工作交给哪个单元」**——把指数运算挪一部分到 FMA 单元、把共享内存流量挪一部分到 TMEM、把归约原子操作砍一半。

## 核心设计

### 1. 前向流水线：ping-pong + 独立的 correction warpgroup（§3.1.2，图 1）

沿用 FA-3 的 ping-pong 思路（每个线程块算两块输出，一块跑 MMA 时另一块算 softmax），但落地方式随架构变了。Blackwell 的累加器在 TMEM 而不在寄存器，单个累加器 tile 是 128×128（Hopper 是 64×128），因此可以把工作分给两个各 128 线程的 softmax warpgroup，**每个线程负责一整行**——这就消掉了跨 warp 的 shuffle 归约和每线程多份统计量寄存器。

TMEM 分配只有两种可行切法（在 head dim 128 下，两块输出占掉一半 TMEM，剩下一半放 S/P）：一块 S 加两块 P，或两块 S 与 P 重叠。论文选后者，好处是软件流水一上来就能连算两块 S，还能余出空间把 rescale 统计量传给 correction warpgroup。因为 P 经 TMEM 而非寄存器传递，输出的 rescale 可以被拆到独立的 correction warpgroup，**移出关键路径**——这是相对 FA-3 的结构性差别。

代价是寄存器：BF16 下要整行持有 128 个输入寄存器，加可能 64 个输出寄存器。缓解办法是 P 分四段写出，前三段各写一次并触发对应 MMA，最后一段单独写。

### 2. 指数函数软件模拟：只模拟 10–25%（§3.1.3，式 4–5，表 2）

把 `2^x` 拆成整数部分与小数部分：整数部分通过 IEEE 754 指数位做整数 ALU 移位加法直接得到，小数部分在 `[0,1)` 上用 Cody-Waite 范围缩减 + Horner 法多项式（系数用 Sollya 求最小相对误差）在 FMA 上求值。这样指数运算同时分布在 MUFU 与 FMA 两条通道上。

精度账算得很清楚（表 2，4M 个 `[0,1)` 随机输入对 FP64）：三次多项式 FP32 级最大相对误差 `8.8e-5`，约为硬件的 600 倍；但舍入到 BF16 后量化误差（约 `3.9e-3`）占主导，三次多项式在 99% 输入上与硬件相差不超过 1 个 BF16 ULP。五次多项式能把 FP32 级误差压到 2 倍以内，代价是每次求值多两条 FMA。

关键工程取舍是**部分模拟**：全量模拟会因寄存器与延迟反而造成 spill。论文只对每行 10–25% 的元素做模拟，其余仍走 `MUFU.EX2`，比例按给定 tile 配置下 MMA 与指数吞吐的比值实测调出来。

### 3. 条件式 softmax 重缩放（§3.1.4，式 6）

FA 的在线 softmax 每处理一块就要用 `exp(m_{j-1} - m_j)` 缩放已有输出。论文观察到两点：只有 `m_j > m_{j-1}` 时才需要缩放；而且可以容忍「松弛」——只在 `m_j - m_{j-1} > τ` 时缩放，`τ` 取 `log2(256) = 8.0`（对应缩放因子 256）。跳过的缩放被记录下来，最终用真实 `m_final`、`ℓ_final` 统一归一化，结果仍然正确。实作上为避免 warp 发散，warp 内任一线程需要缩放就整 warp 缩放。

### 4. 反向：2-CTA MMA 把共享内存流量与原子归约同时减半（§3.2.2–3.2.3，图 2、图 3）

反向每次迭代有五个 MMA，TMEM 放不下五个累加器 tile（最多四个 128×128），所以实现里 S 与 P 共用一块 TMEM，dP/dS/dQ 共用另一块。为了在 Blackwell 上同时跑起至少两个 MMA 来遮盖 softmax 延迟，需要用上一轮的 dQ 与 dK MMA 与当前的 dS 计算重叠。

2-CTA 模式解决的是共享内存瓶颈：MMA tile 取 `M=256, N=K=128`，每个 CTA 只暂存一半 B。但 dQ 的归约轴是 KV 方向，2-CTA 只切输出 tile 不切归约轴，于是用 DSMEM 在同一 cluster 内交换一半 dS，把 dS 沿非归约轴重排，使每个 CTA 拥有自己的 `M/2` 行与完整 `2N` 归约；dQ 的 per-CTA tile 变成 `(M/2, 2N)(2N, d)`。副作用是每个 CTA 只写半个 dQ tile，**全局原子归约次数减半**。S、dP、dV、dK 走 `M=256`，dQ 走 `M=128` 但归约加倍的 `2N=256`。

### 5. 确定性反向与 LPT 调度（§3.2.4、§3.3）

反向的跨 CTA 归约引入非确定性，对 RL 训练的可复现性有害。确定性模式用信号量锁把全局归约串行化，代价是内存栅栏与等待。为压低代价，论文做 head/batch 维的 CTA swizzle，并在 causal 下按 KV 块降序启动、query 块从对角线升序、dQ 归约按 query 块索引降序——即 shortest-processing-time-first。调度侧则用 LPT（longest-processing-time-first）：批次作最外层，head 按 L2 容量分段 swizzle，mblock 逆序；varlen 下用预处理 kernel 按最大 worktile 执行时间给 batch 排序并写虚拟到实际索引映射（该元数据可缓存）。

### 6. 实现语言：CuTe-DSL in Python（§4，表 4）

全部用嵌入 Python 的 CuTe-DSL 写成，无 CUDA C++；Python 源码降到 PTX 再由 `ptxas` 出 SASS。与 CUTLASS C++ 同构，并保留直接写 PTX 的逃生口（部分操作 CuTe-DSL 尚未暴露）。编译时间相比 C++ 模板方案的 FA-3 快 **20–30×**。

## 关键证据

测量在单张 B200 上做，BF16 输入，head dim 64/128 以及 DeepSeek V3 用的 `(192, 128)`，序列长度 1k–32k 且总 token 数固定 32k，hidden 2048（§5）。baseline 为 PyTorch、FlashAttention-2、Triton（用 B200 专有指令）、Gluon、cuDNN 9.13。

1. **对 cuDNN 与 Triton**：BF16 下最高 1.3× 于 cuDNN 9.13、2.7× 于 Triton，峰值 1613 TFLOPS/s 约合 B200 理论最大值的 71%（摘要、§5）。前向分项为 1.1–1.3× 于 cuDNN、2.1–2.7× 于 Triton（图 4）。
2. **收益区间**：中长序列（4k 及以上）稳定胜出；causal 情形收益更大，论文归因于 LPT 调度器（§5.1）。序列越短、tile 越难铺满时收益收窄甚至与 cuDNN 持平。
3. **LPT 的单独贡献**：BF16、head dim 128 下，MHA 得 4–8% FLOPS 提升，MQA 8 得 7–14%，且是在 **H200** 上测的（§3.3）——说明该调度改动跨架构有效，作者称也已验证对 Hopper 上的 FA-3 有改善。
4. **确定性反向的代价**：经过 swizzle 与调度优化后，确定性反向能到非确定性 1-CTA 反向的 **75%** 速度（§5.2、图 7）；图 7 同时对比了 naive、LPT、逆序 mblock 的 LPT、SPT 四种顺序。
5. **反向整体**：图 6 显示长序列与 causal 下均有一致加速，论文把功劳归于 2-CTA 反向路径；但正文没有给出反向相对 cuDNN/Triton 的单一倍数上界，只给了曲线。
6. **一个必须读进去的脚注**：图 4 caption 明确写了「自本实现首次发布后，更新版本的 cuDNN 已吸收本文多项技术，性能与 FA4 接近」——即 1.3× 这个数字对应 cuDNN 9.13 这个特定版本，不代表当前 cuDNN。
7. **精度证据的边界**：表 2 只验证了 `2^x` 在 `[0,1)` 上对 FP64 的逼近误差，没有给出端到端模型精度（如 perplexity 或下游任务）的对照实验。

## 隐含假设与批判性分析

1. **整篇结论绑定在一代硬件的非对称比例上。** 所有取舍的正当性都来自「MMA 8192 ops/clock 而 MUFU 16 ops/clock、SMEM 128 B/clock」这组具体数字（§2.2）。论文自己也指出 B300/GB300 已把指数吞吐翻倍到 32 ops/clock/SM，只是「尚未广泛可用」。一旦 MUFU 追平，10–25% 的部分模拟比例、以及模拟本身带来的寄存器压力，收益就会明显缩水甚至转负——而这套方法没有任何自适应机制去重估该比例，作者只说「按 MMA 与指数吞吐的比值实测调出」，即离线常量。

2. **部分模拟的比例是经验常量，不是运行时可推导的。** 10–25% 这个区间的选择依赖给定 tile 配置与输入精度，论文没有给出从硬件参数推导该比例的公式，也没有报告敏感性曲线（例如 5% 或 40% 时会掉多少）。对一个把「非对称硬件比例」当立论基础的工作，这恰恰是最应该被参数化的量。

3. **条件重缩放的 `τ = 8.0` 只做了正确性论证，没做精度实证。** 论文的论据是「最终会用真实最大值归一化，所以仍然正确」，这在实数上成立；但浮点上「跳过中间缩放」意味着中间输出可以比最终值大 256 倍，BF16/FP16 的动态范围与累加误差是否仍可接受，只用一句话带过（「maintaining numerical accuracy」）。而且 rescale 判定是 warp 级 OR，实际跳过率取决于行内最大值分布的尾部，论文没有报告实际跳过比例，读者无法判断这项优化在真实注意力分布上到底省了多少。

4. **确定性模式的 75% 是相对自己的非确定性实现，而非绝对可用性。** 论文没给出确定性反向相对 cuDNN 或 Triton 的对照，也没报告锁竞争在不同 batch/head 形状下的方差。既然目标场景是 RL 训练的可复现性，缺一个「确定性 vs 非确定性」的端到端训练吞吐对比（含优化器步）就难以判断该模式是否可以默认开启。

5. **评测集中在单卡、单次前向/反向的 kernel 时延。** 全部实验在单张 B200 上、固定总 token 数 32k、hidden 2048（§5）。没有 TP/CP 切分下的表现，没有 paged/ragged KV 的 decode 形态，也没有端到端 serving（TTFT/TPOT）或训练 step time。而 LPT 的 varlen 分支恰恰是为 decode 与 continuous batching 设计的，正文只在 §3.3 描述了机制，没有给出对应的 varlen 实验数字。

6. **「最大 71% 利用率」的分子分母需要留意。** 1613 TFLOPS/s 对 2.25 PFLOPS 的比值是约 71%，但 2.25 PFLOPS 是 dense BF16 峰值；论文没有说明是否使用了结构化稀疏或其它加速路径，也没有给出达到该峰值的具体 shape。作为对比，表 1 的 roofline 预测在 `M=N=d=128` 下三个单元都在 768–1024 周期，理论加速上限本就受指数单元限制——这意味着即便 kernel 完全理想，注意力的可达利用率也会被 MUFU 卡在七成附近，而论文把 71% 表述为工程成就而非硬上限。

## 关联脉络

- **对 [[FlashAttention]] 实体页的世代推进**：FA1 靠 tiling 与融合消除 HBM 往返，FA2 靠序列维并行提升 occupancy，FA3 靠 warp specialization 吃 Hopper 的异步性，FA4 的立足点换成了「非 MMA 单元成为瓶颈」，因此第一次把优化对象从「访存」扩展到「指数单元与共享内存带宽」。
- **与 [[ML-Compilers-and-Kernels]] 的交叉**：本文的 CuTe-DSL 路线（Python 前端 + PTX 逃生口 + 20–30× 编译提速）与同批次 [[Wave-MLSys26]]（Python 内嵌符号 DSL 自动算地址）、[[Flashlight-MLSys26]]（在 PyTorch 编译栈里自动生成融合注意力核）构成三种不同的「降低写核成本」策略：手写 DSL、自动地址推导、编译器自动融合。
- **对 [[Kernel-Scheduling]] 的具体贡献**：LPT 与 SPT 两个调度规则把 makespan 最小化的经典结论落到注意力网格上，并且论文强调它跨架构有效（在 H200 上也测了），这是本文少数不依赖 Blackwell 特性的部分，也是最容易迁移到其它 kernel 的经验。
- **与 [[Compute-IO-Overlap]] 的关系**：ping-pong、correction warpgroup、2-CTA 反向重排本质上都是「把不同单元的工作排进同一段时间」，本文提供了一个极端案例——当张量核算力翻倍后，重叠的对象从「计算与访存」扩展到「MMA 与 softmax 与 rescale 统计」。
- **同批次同类工作**：[[BLASST-MLSys26]] 走的是减少注意力计算量的路线（按 softmax 阈值跳块），与本文「把同样的计算摊到更多单元上」的路线正交；两者都寄生在 FlashAttention 的分块 online softmax 上，但一个减工作量、一个提吞吐。
- **可复现性这条支线**：确定性反向与同批次 [[Hawkeye-MLSys26]]（GPU 级非确定性复现）指向同一个痛点——GPU 归约顺序的非确定性正在成为训练可复现与审计的障碍，只是一个在 kernel 内做串行化，一个在系统层做刻画。
