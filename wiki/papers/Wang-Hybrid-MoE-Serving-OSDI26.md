---
type: paper
title: 用 CPU–GPU 混合设计在本地达到云端级 MoE 推理 SLO
full_title: "Achieving Cloud-Grade SLOs for Local Mixture-of-Experts Inference through CPU–GPU Hybrid Design"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-wang-wenxin.pdf]]"
source_md: "[[osdi26-wang-wenxin.md]]"
tags: [moe, cpu-gpu-hybrid, offloading, fp8, prefill, decode, expert-parallelism, slo]
updated: 2026-11-30
---

# 用 CPU–GPU 混合设计在本地达到云端级 MoE 推理 SLO

> **原题**：Achieving Cloud-Grade SLOs for Local Mixture-of-Experts Inference through CPU–GPU Hybrid Design

## 核心问题与洞察

论文把「本地部署」与「云端服务」的差距拆成**四个具体缺口**，而不是笼统的性能差距（§1，§2.2）：

1. **模型质量缺口**：本地受 VRAM 与带宽约束，只能用**量化、蒸馏、改路由（rerouted）**的「容量削减版」模型，拿不到云上那种原始精度的完整模型。KTransformers 的 22 tok/s 是在 **INT4 量化 + 改了路由**的 DeepSeek-V3/R1 上取得的（§1）。
2. **Prefill 延迟缺口**：云服务以 **30 s TTFT** 为目标；而现有本地系统即使动用高端 CPU 的矩阵单元（Intel AMX），在 12K 以上 prompt 上也打不进 30 s——KTransformers 在 8K 约 20 s，12K 估计 30 s+，32K 估计约 100 s（§2.2.2）。
3. **Decode 延迟缺口**：云端每请求 **>20 tok/s** 是基线；本地即使量化模型也只有约 16 tok/s（§2.2.1）。
4. **并发缺口**：本地 prefill 与 decode 通常**互斥**——prefill-first 调度伤害 decode 的 TPOT，decode-first 调度拉长 TTFT；而 batched decode 在小 batch 下会因为「活跃专家集合随并发数成倍膨胀」而抬高带宽压力，**每个请求反而更慢**（§2.2.4）。

作者对根因的量化很到位。Decode 侧用 KTransformers 公布的数字反推：**74% 时间在 CPU、20.4B 激活 MoE 参数**、16 tok/s，得到有效内存带宽约 **221 GB/s**，只达到其双路 Xeon DDR5 系统标称总带宽的**约 50%**（§2.2.1）——这说明瓶颈不是硬件不够，而是**利用不起来**。Prefill 侧则是原理性的：CPU 侧 MoE 的计算吞吐上不去，prompt 超过约 512 token 后 CPU MoE 就饱和，成为 TTFT 主项（§2.2.2）。

**核心洞察**（§1，§2.2）：本地 MoE 推理应当围绕**商品节点上真实存在的资源**重新协同设计——大容量且带宽可观的 CPU DRAM、消费级 GPU 的算力、有限的 VRAM、PCIe 级互连——而不是继承云端的假设。硬件层面的关键支撑事实（图 1）是：现代多路 CPU 的 DDR5 聚合带宽，对于 MoE 这种「每 token 只读少量激活权重」的访问模式，已经与上一代 GDDR/HBM 处于同一量级；而 DDR5 约 **USD 3/GB** 对比 HBM 约 **USD 30/GB**，加上更好的系统级能效，使 CPU 侧部署在低并发场景极具吸引力。作者据此把云端 SLO 当作本地 QoS 的参照点，逐项补齐。

## 核心设计

目标硬件是一个**单节点**：双路 value-tier 服务器 CPU（如 AMD EPYC 9355 级）+ **1–2 张消费级 GPU**（如 RTX 5090 级），模型是权重能完整放进主机 DRAM 的原始精度大 MoE（DeepSeek-V3 级）。

### 1. Stream-Loading Prefill（SLP，§3.1，图 5）

核心做法：**prefill 完全放在 GPU 上**，用细粒度流式加载把专家权重传输与 kernel 执行在**子层粒度**上完全重叠。三条线程 + 三个 CUDA stream：**loader**（从 DRAM 主动搬运模块权重进 GPU 显存，置 ON 事件）、**model**（等 ON、执行模块、置 OFF 事件）、**unloader**（等 OFF、驱逐权重释放显存）。每个事件元组把 CUDA event（设备侧）与线程 event（CPU 侧）配对。关键工程难点是**张量数量爆炸**：DeepSeek-V3 有 **58 层 × 256 专家 × 3 个 FP8 线性模块 = 44.5K 个张量**，朴素 malloc/free 会被 `cudaMalloc`/`cudaFree` 开销淹没。解法是跨层共享、手工管理的**专家环形缓冲**，其长度随计算-通信平衡与长上下文峰值显存自适应：短 prompt（传输主导）时长度设为一层专家数，最大化预取前瞻以打满 host–device 带宽；超过某个 prompt 长度拐点（如 **50K**）后计算成为瓶颈、中间张量主导显存，长度缩到 **2**（ping-pong）以维持重叠同时封顶显存。非环形缓冲的张量（如 QKV 投影，数量少、形状不规则）用一个约 **1 GB** 的固定预算暂存一层 dense 权重。

与 CUDA Unified Virtual Memory / `cudaMemPrefetchAsync` 的对比是刻意的：显式编排换来**可预测的显存用量与精确的重叠控制**，代价是工程复杂度——但复杂度被限制在可复用的环形缓冲与同步原语里，因此容易迁移到其他大 MoE 模型。

### 2. Distributed SLP 与 SmallEP（§3.2，图 2、图 6）

少量 GPU 上用**上下文并行（CP）+ 专家并行（EP）**组合：attention 用 zigzag `StripedAttention`（CP=2，Pass-KV，一轮 ring 交换剩余 KV），MoE 用 EP。但标准 EP 的 per-link 通信量是 $\frac{N\cdot A\cdot D}{S}$（$N$ 总 token、$A$ 每 token 激活专家数、$S$ 为 EP 规模、$D$ 隐层维），在**小 $S$** 场景下每链路流量高度集中，传输压倒重叠。实测（图 3，20K token 单层）：标准 CP2+EP2 相对单 GPU 降低层延迟 **21%**，但 **Dispatch + Combine 约占层时间的 31%**（因为没有 GPU–GPU P2P，只能走 PCIe）。

**SmallEP** 的重构：先 **All-Gather 未排序 token**，让每 rank 持有全部 token 的完整副本；在副本上本地做 gate 与排序，只保留分配给本地专家的 token（其余丢弃）；专家算完做**每 rank 部分加权和**得到 $[N, D]$ 的张量，再对这一部分结果做 All-to-All，最后本地完成归约。这样 All-Gather 流量固定为每链路 $N\cdot D$，All-to-All 也限制在部分归约的 $N\cdot D$ 张量上。推导可知当 $S \le A$ 时 SmallEP 降低峰值每链路带宽。代价是每 rank 冗余做了全量 gating 与排序，但剖析显示这部分（图 3 的 misc）**每层 <10 ms（<5% 端到端）**。作者还给出一个反直觉的论证：在小 EP 场景下每个设备持有**较多**专家，路由偏斜会被更有效地平均掉，因此专家负载失衡带来的 straggler 远不如大 EP 严重。

### 3. 并发：双批 Attention–MoE 交错与节点内 PD 分离（§3.3）

**双批交错（图 7）**：混合推理本质上是 CPU 段与 GPU 段**交替却因数据依赖无法重叠**——CPU 算 MoE 时 GPU 闲着，反之亦然。实测每层 attention 约 **350 µs**、MoE 约 **450 µs**，两者相加即为每 token 的主要成本（61 层约 **50 ms/token**）。作者用两条线程 + 两个 CUDA stream 跑两个 batch，把「A 的 attention（GPU）」与「B 的 MoE（CPU）」交错成紧耦合流水线；只有 embed 与 lmhead 这类 GPU 独占操作需要同步，开销 **<5 ms**。

**节点内 PD 分离（§3.3.2）**：因为 SLP 把 prefill 计算完全推到 GPU、几乎不占 CPU，就可以在**单节点内**做分离：一张 GPU 专供 prefill，另一张做 decode 或 chunked prefill。为免 DRAM 里存两份权重，prefill 与 decode 共享**同一份常驻权重**与 SLP/DSLP 流水线，进程间通过专家环形缓冲实现**零拷贝**。权重仍需经 PCIe 5.0 x16 在 CPU–GPU 间往返，但相对 >1 TB/s 的 DRAM 带宽代价很小。

调度策略是三段式：短请求（<2K）走 chunked prefill；长 prefill 若在短窗口（如 **5 分钟**）内没有 decode 请求则走 DSLP 打满吞吐，否则走分离式 SLP 保护 decode 延迟；prefill 按 FCFS，decode 动态批到目标大小（如 **Y=6**）。

### 4. AVX-512 FP8 GEMV kernel（§3.4，图 8–10）

CPU 没有原生 FP8 单元，现有混合系统要么量化、要么上采成 BF16 再算 SGEMM——后者让 DRAM 容量与流量**翻倍**。DeepSeek-V3 用 E4M3FN（1 符号 + 4 指数 + 3 尾数，无 NaN）。基线做法（借鉴 Chitu 引擎）是「FP8→FP32 展开、应用 scale 逆与指数偏置修正、截断到 BF16、再做 BF16 点积」，超过 15 条向量指令，且 FP32 寄存器密度（每 512 位寄存器仅 16 个 FP32）造成流水压力，估计延迟 **约 36 cycle**、每 16 元素 **12 cycle/迭代**。

作者的**post-scaling** 优化把 FP32 移出热路径：FP8 直接展开为 BF16 → 载入 `__m512bh` → 用 `vdpbf16ps` 融合 BF16-BF16 点积到 FP32 累加器 → 最后对累加结果统一 post-scale。向量槽利用率从 16 个 FP32 提到 **32 个 BF16**，估计延迟 **27 cycle**、每 32 元素 **4.96 cycle/迭代**。再叠加三级循环重构（M 轴的 Tiling 不跨 scale-block；K 轴按 **128 元素**一个 scale-block 迭代，把一个 scale 只应用一次从而比基线 post-scale kernel 少 **4×** 乘法；块内 SIMD 展开累加），带宽从 815 GB/s 提到 **947 GB/s**。数值上，端到端 GEMV 相对 PyTorch GPU 参考 BF16 GEMV 的 **L1 差异 95 分位仅 0.0017**。

### 5. 细粒度 CPU 并行（§3.5，图 11–12）

每个专家的 gate / up / down 三投影中，gate 与 up 完全并行、结果同步后才做 down。KTransformers 的 CPU 后端把 GEMV 沿输出维 $M$ 切成 $m$ 段（加深 gather 轴上的张量并行），把激活专家均匀分到 NUMA 节点内的核上；因为 gate+up 必须先合并再进 down，朴素做法需要昂贵的全局 barrier，作者改用**per-expert 细粒度 barrier**并把 combine 融进第一阶段。量化路径（Q4_K_M：gate/up 用 Q4_K、down 用 Q6_K）需要在 FP32 / Q8_0 / BF16 间转换以保 SiLU 与专家聚合的精度，这些转换被融进相邻 kernel，使每个 MoE 层只剩**两个全局 barrier**（gate/up 合并后、down 后）。

## 关键证据

平台：**双路 AMD EPYC 9355**，24 条 DDR5-6400 48 GB（24 通道），总容量 **1.15 TB**、理论聚合带宽 **1228 GB/s**；**2×NVIDIA RTX 5090**（32 GB GDDR，FP8 峰值 419 TFLOPS 含 FP32 累加）。基准模型为完整 FP8 DeepSeek-R1（671B）与 Kimi-K2（1T），并对比 Q4_K_M 量化的 R1（仅需 **404 GB** 内存）（§4.1）。

- **Prefill（§4.2，图 13–14）**：20–32K 区间 SLP 相对 CPU AVX 基线**超过一个数量级**，相对 KT AMX 的估计值 **2.8×**；DSLP 再在 SLP 基础上提升 **1.64×**，达到 **>1,800 tok/s**，可用 **两张 RTX 5090 在 30 s 内 prefill 45K token**（SLP 单卡为 1,200 tok/s / 32K）。4K 以下 SLP 因权重传输与流水建立占主导而无优势，因此 ≤4K 走 AVX FP8 kernel；CPU-only 配置在 4K 以上迅速越过 30 s 阈值。作者还构造了「KT AMX estimated upper」（假设 attention 与 MoE 时间都随长度线性缩放的乐观投影），仍远低于 SLP/DSLP——即**即使 AMX 实现理想也无法追平**。
- **完整精度 decode（§4.3，图 15–16）**：FP8 DeepSeek-R1 短 prompt 下 **21.5 tok/s**，32K 上下文仍约 **20 tok/s**；Kimi-K2（1T）**22.4 tok/s**。双流并发总吞吐 **33.6 tok/s**（32K 时 31.1），每请求仍约 **16 tok/s**。批大小扩展（归一化到 batch=1）：**1.56× / 1.58× / 1.61×**（batch 2/4/6）；每请求速度在 batch=2 时为 **16.8 tok/s**（降 **21.7%**），而 KT 从 22.7 掉到 13.6 tok/s（降 **40.0%**）。
- **量化 decode（§4.4，图 17）**：Q4_K_M R1 上短序列（1K–8K）**28 tok/s**，约为 ik_llama.cpp（14 tok/s）的 **2×**、比 KTransformers（22 tok/s）高 **25%**，即相对 KTransformers 的 **1.25×** 改进；128K 时 KT 掉到约 15 tok/s 而本文仍保持 **19 tok/s**。值得注意的是「KTransformers 跑 INT4 的速度约等于本文跑原始 FP8 的速度」。
- **并发（§4.5，图 18）**：decode 侧 TPOT 相对 1D 基线的最大涨幅，本文 **1.54×** 而 KT 达 **2.45×**；总完成时延最坏情况本文 **1.67×**、KT **2.53×**。prefill 侧 TTFT 在 1P 与 1P+1D 下都稳定（分离生效），1P+2D 下因双批的额外 DRAM 流量挤占 SLP 权重流而上涨 **18%**。
- **FP8 kernel（§4.6，表 1）**：延迟 **15.5 µs / 947 GB/s**，优于自家标准 kernel（**21.7 µs / 678 GB/s**），并在延迟上显著优 OpenBLAS 与 AOCL-BLAS 的 FP32/BF16 实现、带宽持平或更高；是**唯一原生支持 FP8**的。摘要归纳为 **4–5×** CPU 延迟下降。
- **端到端质量（§4.7，表 2）**：DeepSeek-V3.1 与 Kimi-K2-Instruct 在 MMLU-Redux 与 MMLU-Pro 上的 Exact-Match 相对官方公布结果下降在 **1–1.2 个百分点**以内，作者归因于生成配置的细微不一致而非系统性能力损失。

## 隐含假设与批判性分析

1. **「云端 SLO」被简化成三个阈值（30 s TTFT、20 tok/s TPOT、能并发），而不是分布**。全文用 30 s / 20 tok/s 作为参照点，但云服务的实际契约是 **P95/P99 尾延迟**与达成率。本文报告的是平均值与单点测量（如图 15 的曲线），并发实验（图 18）虽有上限刻画，却未给出任何请求延迟分布的尾部。以「cloud-grade SLO」为标题而缺少 tail latency 证据，是这篇论文最明显的论证缺口。
2. **平台配置极其特定，作者的敏感性分析承认了脆弱点**。1.15 TB DRAM + **1228 GB/s** 的 24 通道 DDR5-6400 是相当顶配的服务器内存子系统，与「commodity」的措辞有张力。§6 自己指出：decode 性能**≈线性正比于可用 DRAM 带宽**（因为 CPU 侧 MoE 占总 decode 时间约 **60%**，而瘦 GEMM 的算术强度只有约 $2\times$ batch size，远低于 CPU 的约 50 FLOPs/byte），因此换成单路或低带宽 SKU 会成比例退化——这意味着本文的核心结论（21.5 tok/s）在单路平台上大概率保不住。GPU 侧则指出默认设计需要 **11.3–16.9 GB** 的环形缓冲（双卡时每卡 5.6–8.5 GB），低 VRAM 卡会削弱中长 prompt 的重叠效果。这些都被放在「Discussion」而非评测里，因此正文的加速比是**该配置下**的加速比。
3. **KTransformers 的对比存在跨平台与跨精度两重不对称**。图 13 的 KT AMX 数据引自其论文（**不同平台**），且 >8K 的值是**线性外推的估计**（作者明确标注 estimated / estimated upper）；图 16、18 则拿本文的 **FP8 原始精度**对比 KT 的 **INT4 量化 + 改路由**模型。后者对本文有利（模型质量更高还能更快），但也意味着「1.25×」这类数字不是同精度对比——作者在图 17 里其实给了一个更公平的对照（本文 FP8 ≈ KT INT4），这个结论比摘要里的 1.25× 更能说明问题。
4. **双批交错与小 batch 的矛盾未被完全消解**。论文正确指出 batched decode 在本地会因为活跃专家集合膨胀而抬高带宽压力，因此用「双批 + attention/MoE 交错」把闲置的 CPU 与 GPU 时段填满。但双批同样会让每请求速度下降（batch=2 时 **-21.7%**）。作者的 decode 批目标设为 **Y=6**，却只测到 batch 6 的**总吞吐**（1.61×），没有给 batch 6 下**每请求** tok/s 是否仍满足 20 tok/s 基线——而后者才是「响应性」的定义。按 batch=2 的衰减率外推，batch 6 的每请求速率很可能已跌破 20 tok/s。
5. **「零拷贝共享权重」掩盖了 PCIe 上的稳定流量**。分离式 SLP+decode 下权重仍要经 PCIe 5.0 x16 反复流入 GPU，作者称「相对 >1 TB/s DRAM 带宽代价很小」，但真正与之竞争的是同一条 PCIe 上的 SLP 权重流——1P+2D 时 TTFT 已上涨 **18%**，作者也预期并发 decode 越多越明显。也就是说分离带来的隔离是**部分隔离**，在 decode 数继续增长时需要一个未被给出的拐点分析。
6. **FP8 kernel 的收益依赖 AVX-512 与特定 bit-trick，且「BF16 中间精度足够」只是经验观察**。L1 差异 95 分位 0.0017 是针对 GEMV 单算子的度量，端到端只验证了两个模型的 MMLU 类任务（1–1.2 pp）。对于对数值更敏感的任务（长链推理、需要精确计数的任务），BF16 累加中间态的影响未必可忽略；论文未做此类压力测试。
7. **SmallEP 的理论收益被 $S \le A$ 条件约束**。作者推导出 SmallEP 在 EP 规模 $S$ 不大于激活专家数 $A$ 时才有通信优势。DeepSeek-V3 的 $A$ 通常是 8 量级，因此 $S \le 8$ 是有效区；虽然这正好覆盖「1–2 卡」的目标场景，但也说明 SmallEP **不能随本地节点规模平滑扩展**——一旦用户想用 4–8 卡以上的节点，反而要退回标准 EP。论文未讨论这个过渡点。

## 关联脉络

- **直接对比基线**：KTransformers（SOSP'25，量化 + 改路由 + AMX + NUMA 感知编排，本文的主要参照点）、llama.cpp、ik_llama.cpp、OpenBLAS、AOCL-BLAS；云的参照系是 vLLM / SGLang / TensorRT-LLM 与 DeepSeek 的线上系统概览（30 s TTFT、20 tok/s）。
- **卸载与混合推理谱系**：Fiddler（CPU-GPU 编排，面向中小模型）、MoE-Lightning（显存受限 GPU 上的高吞吐 MoE）、ExpertFlow / Pre-gated MoE / ProMoE / Hobbit / LLM-in-a-flash（预测式预取、量化压缩、重排流水，本文批评它们**为延迟而非吞吐优化**，因此不适合大 MoE 的 compute-heavy prefill）、ES-MoE（面向**训练**的顺序专家处理，本文指出其路由依赖的同步点无法与 pre-MoE 计算重叠，而后者在 20K prefill 上占每层执行时间 **>40%**）。
- **并行与通信**：`StripedAttention` / ring-flash-attention（zigzag CP 的实现基础）、DeepEP、DeepSpeed-Ulysses、Ring Attention、GSHard、Megatron-LM（EP/TP 的经典来源）、NanoFlow（kernel 级吞吐优化）。
- **同批次相关**：[[BatchGen-OSDI26]]（同样以 MoE 专家级批大小为纲，但走的是「把序列协程化、把状态放主机」的**离线批处理**路线，与本文的「本地在线低并发」正好构成 MoE 服务的光谱两端）、[[Kairox-OSDI26]]（在线神经元均衡的 GPU-CPU 混合推理，与本文的静态算术强度划分形成方法对比）、[[Prism-OSDI26]]（跨模型显存弹性，本文则是跨设备层级的容量弹性）、[[CoPilotIO-OSDI26]]（用 CPU 释放 GPU 的 I/O 负担，与本文 §3.1 的 loader 线程思路同源）。
- **概念页**：[[MoE]]、[[Quantization]]、[[LLM-Serving]]、[[Model-Parallelism]]、[[Compute-IO-Overlap]]、[[KV-Cache]]、[[Chunked-Prefill]]、[[Memory-Tiering]]。
