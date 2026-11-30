---
type: concept
title: CUDA Graph 调度优化
aliases: ["CUDA Graph", "CUDA Graphs"]
tags: [cuda-graph, llm-serving, llm-decoding, cold-start, scheduling, gpu-offloading, kv-cache-offloading, sparse-attention, mobile-inference]
updated: 2026-11-30
---

# CUDA Graph 调度优化 (CUDA-Graph)

**CUDA Graph** 是 NVIDIA CUDA 提供的计算图捕获与重放机制：将一系列 GPU 核函数发射、内存操作及流间依赖事先记录为静态有向无环图，随后由 CPU 通过单次图发射原语整批提交执行，从而摊薄逐核函数调用带来的主机侧调度与驱动开销。在大语言模型（LLM）推理服务中，自回归解码（Decode）与小批量前向传播受限于大量细粒度算子的发射延迟，CUDA Graph 已成为 [[vLLM]]、[[SGLang]] 等主流引擎保障低延迟稳态推理的核心原语（[[IgniteServe-ATC26]] 剖析显示启用 CUDA Graph 可将小批量推理延迟降低最高 **45%**）。

然而，随着 LLM 服务向**异构分层内存卸载（KV-Cache Offloading）**与**弹性冷启动（Serverless / MaaS Autoscaling）**演进，传统“静态固定拓扑 + 启动期全量预捕获”的 CUDA Graph 使用范式暴露出两端的系统性瓶颈：一端是动态控制流与跨设备同步导致**无法成图或图碎片化**，另一端是批量维度静态特化导致的**冷启动物化膨胀与长尾浪费**。ATC 2026 的两项代表性工作 [[DittoCache-ATC26]] 与 [[IgniteServe-ATC26]] 分别从**执行期图完整性重构**与**生命周期效用驱动调度**两个正交切面突破了上述边界。

OSDI 2026 把「图兼容性」从执行期优化提升为**系统接口的设计约束**：[[ECHO-OSDI26]] 要求 KV 管理器元数据全部是 GPU 上的定长整型 tensor 才能把逐层 evict/recall 纳入单张图；[[DirectKV-OSDI26]] 把零拷贝当作「不改变图拓扑」的机制优势；[[Prism-OSDI26]] 的弹性张量须与 CUDA Graph 兼容；[[Sereno-OSDI26]] 则在移动 NPU 上把静态图**按层切开**以换取可抢占性。四条路线共同指向：**图边界就是调度边界**。

---

## 问题空间：静态图语义与动态系统需求的双重冲突

传统 CUDA Graph 要求捕获阶段确定全部核函数拓扑、张量形状、内存地址与控制流依赖。这一刚性前提在现代 LLM 服务中引发两类截然不同却同样致命的代价：

1. **动态异步协作导致的「图破碎」与发射气泡（Launch Bubble）**
   在基于稀疏注意力与主机内存卸载（[[KV-Cache-Offloading]]）的长上下文解码中，每步仅按动态 top-$k$ 索引筛选活跃上下文，并依据缓存命中与否决定是否跨 PCIe 拉取 KV 状态。这类数据相关的异步传输与条件分支直接打断了静态图依赖（[[DittoCache-ATC26]] §3.3）：
   - **完全退化回 Eager**：如 [[FreeKV]] 因依赖动态条件判定与 `cudaMemcpyAsync` 发射而彻底无法使用 CUDA Graph，导致 CPU 侧核函数发射气泡占每步单层延迟的 **29.5%–64.6%**。
   - **分段图串接残余气泡**：如 [[RetroInfer]] 虽可将不含动态调度的局部片段分别捕获为多个 CUDA Graph，但仍需由 CPU 在段间介入管理缓存链表与条件发射，导致每步仍残留 **9.9%–36.3%** 的发射气泡。

2. **多批量形状特化引发的冷启动「预捕获膨胀」与长尾浪费**
   为适配在线服务中连续批处理（continuous batching）不断变化的活跃 batch size，[[vLLM]] 等引擎通常在冷启动阶段枚举并预捕获数十个批尺寸桶（例如捕获 **67 个** CUDA Graph，[[IgniteServe-ATC26]] §2.1）。随着权重加载与编译优化被逐步加速，CUDA Graph 捕获与串行校验已成为冷启动关键路径的重要组成部分：
   - **启动关键路径占比显著**：在启用编译与 67 个 CUDA Graph 的剖析中，推理优化阶段共占冷启动总延迟的 **48.6%–83.7%**，其中 CUDA Graph 捕获平均占推理优化阶段的 **16.9%**（模型编译占 **75.0%**）；即便在权重与编译产物已驻留缓存的（cache-resident）场景下，基线引擎在 Qwen3-14B 上仍需消耗约 **20 秒** 用于串行产物加载校验与全量图捕获（[[IgniteServe-ATC26]] §2.1、§5.1）。
   - **高度偏斜的运行时效用**：线上请求的批尺寸分布呈现极强的头部集中特性——少数热点 batch size 承载了绝大多数执行命中，而大量预先花费 warmup 与显存代价捕获的长尾图在生命周期内极少甚至从未被触发（[[IgniteServe-ATC26]] §3.2、图 9a）。

3. **KV 管理状态本身成为「不可捕获」的新来源（OSDI 2026）**
   当卸载粒度细化到逐 token / 逐 head 时，每层都要独立 evict/recall，缓存状态全层发散。[[ECHO-OSDI26]] 指出 SGLang 的 allocator 依赖 CPU 侧动态 tensor slicing/concat，**根本不能被图捕获**：一次 alloc+free 约 **12 µs**（graph-friendly 版降到 **6–8 µs**）；真正的代价不是这几十微秒，而是**整个解码路径被排除在图外**。且 **piecewise graph 无效**——每层都会 evict/recall，图会在所有层被切断（§2.3）。

---

## 核心机制分类：从「静态全捕」到 GPU 驻留同步、效用分层与图内元数据

针对上述三类约束，ATC 2026 的两篇工作分别给出**重塑图内同步边界**与**重构图生命周期调度**两条路线（§1–§2）；OSDI 2026 则把图边界推进到 KV 管理与跨模型内存（§3–§4）。

### 1. GPU 中心流内同步与整步图捕获（[[DittoCache-ATC26]]）

[[DittoCache-ATC26]] 的核心思路是**消除图执行期对 CPU 同步等待与动态重绑定的依赖**，使原本跨越 CPU–GPU 边界的异步卸载步骤重新收敛为拓扑与地址完全固定的单个 CUDA Graph（§4.4–§4.5、图 5）：

- **UVA 双标志位流内轮询替代 CPU 阻塞**：在主机内存中分配 GPU 可见的固定地址请求缓冲区与两个标志位（`Flag1` 请求就绪、`Flag2` 写回完成）。GPU 查找核函数写入缺失头索引并置位 `Flag1`；CPU 传输线程写回后置位 `Flag2`；下游注意力流用**仅占单 SM 少数 warp 的轮询核函数**在流内自旋等待 `Flag2` 后直接读缓存。地址、槽位与算子序列均不变，CPU 无需等 PCIe 完成即可连续发射，从而实现**含动态 KV 卸载的整步单图**。
- **固定槽位隐式布局转换**：以 KV-head 级为可替换粒度，用 **GDRCopy**（PCIE BAR MMIO）由多 CPU 线程以 posted writes 把主机侧离散 token 写入非重叠槽位，同时完成布局整理，避开会破坏静态图的 `cudaMemcpyAsync` 与转换核函数。
- **跨层查询预测**：在第 $l-1$ 层计算期间预测第 $l$ 层查询并提前触发 QSAC 判定与 miss 预取，把轮询等待与 PCIe 写入重叠进计算窗口。
- **实测效果**：Hopper（128K 上下文、batch=1）上单层非计算延迟相对 RetroInfer 降 **78.8%–87.3%**，发射气泡降至 **0 $\mu$s**；相对最强卸载基线最高 **2.77× / 2.87×**（Llama3-8B / Qwen2.5-14B），并支撑单卡 1M token 解码（§5.2、§5.4）。

### 2. 效用感知的分层物化与成本驱动批适配（[[IgniteServe-ATC26]]）

[[IgniteServe-ATC26]] 不改变单个 CUDA Graph 内部的算子构造，而是通过 **Graph Manager** 将静态全量预捕获拆解为**「热点先验预捕获 + 运行时按需异步捕获 + 失配批形变适配」**三段式生命周期调度（§4.5、图 13）：

- **热点批尺寸最小集预捕获**：基于代表性工作负载的一次性离线剖析（1–10 RPS 下平均约 612 秒），筛选覆盖前 **99%** 出现频次且达到 `warmup_threshold`（默认 10）的最小 batch size 集合在启动期预捕获，并与 [[IgniteServe-ATC26]] 的状态感知启动 DAG 中其他编译/加载节点并行推进，直接剪除长尾图捕获耗时。
- **需求触发的异步后台流捕获**：运行时由本地 Hotspot Analyzer 统计未捕获 batch size 的出现频次（每 10K 次批执行汇总至全局热点表），仅当某尺寸越过阈值时触发捕获。系统将所需 warmup 隐藏在同尺寸真实请求的前向执行中，再由后台工作线程在**独立的 capture stream 上隔离显存与 RNG 状态**执行子图粒度流捕获并原子发布（图 13 步骤 5–6），将对在线请求的干扰压低至**数毫秒**内。
- **成本感知的图失配适配（Padding / Splitting / Eager）**：当请求批尺寸 $B$ 尚未被已有图覆盖时，Graph Manager 依据运行时执行代价模型选择最优替代路径（图 13 步骤 1–4）：
  1. **有界填充（Padding）**：尝试填充至更大的已捕获图尺寸 $B'$，需同时满足填充冗余上限 $\frac{B'-B}{B} \le R_{\max}$（默认 0.2，显存紧张时收紧）且预期图执行耗时严格低于 eager 模式 $G(B') < E(B)$（式 3）。
  2. **子批拆分（Splitting）**：若填充不划算，则按模型规模约束将大 batch 拆分为若干已捕获小图子批执行至 logits 阶段后拼接并统一采样，仅当总预期开销满足 $\sum_{b \in \mathcal{B}} G(b) + C_{\text{cat}} + C_{\text{sam}} < \gamma \cdot E(B)$（式 4，安全裕度 $\gamma = 0.9$）时启用。
  3. **Eager 兜底**：上述两条路径均无净收益时安全回退至原生 eager 执行。
- **实测效果**：结合 DAG 编排与并行子图编译后，IgniteServe 在 8× A100 上跨 9 个模型将全冷态启动延迟平均降低 **69.3%**（对比 vLLM）与 **65.4%**（对比 [[ServerlessLLM]]），缓存驻留启动延迟平均降低 **56%**（对比 vLLM）；突发负载下 P99 TTFT 平均降低 **69%**，冷启动期请求 TPOT 较 vLLM 与 vLLM-eager 分别降低最高 **43.8%** 与 **98.4%**（§5.1–§5.2）。

### 3. 图内 KV 管理：从流内轮询到定长元数据（[[ECHO-OSDI26]]）
ECHO 把 KV 管理变成**图内并行算子**：元数据全为 GPU 上的定长整型 tensor，V3.2 上合计 **610 MB**（§4.1）。allocate 用 bitmap + `atomicAdd` 并行占位；free 先保护被 indexer 选中的槽位、再用 argtopk 做 LRU-like 淘汰且**不回写** host；recall 由 GPU kernel 经统一虚拟地址直接读 host 内存，无 host 干预。
**（印证）** 与 [[DittoCache-ATC26]] 一样证明动态 offload 可折叠进单张图；**（演进）** DittoCache 靠 UVA 双标志位 + 轮询 + GDRCopy 把主机同步藏进图内，ECHO 则彻底取消主机协调，代价是 610 MB 元数据与「GPU 池按层、host 池按模型」的非对称布局。收益：CUDA graph 对稠密 V3.1 为 **1.2×**、对稀疏 V3.2 为 **1.5×**；卸载开销仅 **1.15 ms = 全层解码延迟的 0.28%**，graph replay 自身增加 **5.9 ms**（§6.3 图 16）。

### 4. 零拷贝、内存气球与「图拓扑不变」假设（[[DirectKV-OSDI26]] / [[Prism-OSDI26]]）
- **零拷贝（DirectKV）**：swap 式卸载的 `cudaMemcpyAsync` 地址随解码步变化，**强迫图更新或重捕获**；零拷贝只改 kernel 入参而不改拓扑，因此「天然兼容」。但论文**没有 graph on/off 消融**，而同届 ECHO 已量化出 **1.5×** 图收益——该承诺仍停在机制论证层。
- **弹性张量（Prism）**：`kvcached` 的 eTensor 抽象物理页分配，attention kernel 零改动且与 CUDA graph 兼容，集成 SGLang 只需 **22 行**；换模型时只需把预留虚拟空间对齐到新布局——从「重捕获图」变成「重映射页」。
- **移动端反向取舍（Sereno）**：把 draft 模型按单层编译成 subgraph，在任意 subgraph 边界可抢占；作者拒绝动态图，因为那会让 prefill/decode 吞吐降 **90%/50% 以上**（§4.1）。**图粒度在这里用来买可抢占性，而不是吞吐。**

---

## 横向对比：共识、演进脉络与设计张力

| 维度 | [[DittoCache-ATC26]] | [[IgniteServe-ATC26]] |
|---|---|---|
| **核心切入阶段** | **单步执行期**：消除动态卸载下的图碎片化与发射气泡 | **启动与生命周期管理**：消除多批尺寸全量预捕获导致的冷启动阻塞 |
| **破除的静态假设** | 打破「CPU–GPU 异步条件同步必须交还控制权给 CPU 发射端」 | 打破「所有候选 batch size 必须在接收流量前一次性完成同步捕获」 |
| **核心调度机制** | UVA 固定地址双标志位 + 单 SM 轻量轮询核函数 + GDRCopy 零拷贝写回 | 离线 99% 热点预捕获 + 独立异步 capture stream 按需捕获 + 成本感知填充/拆分 |
| **未命中/动态波动处理** | 流内条件分支由固定轮询核函数 + 静态缓存槽位吸收，拓扑零变化 | 有界填充（$R_{\max}=0.2$）→ logits 拼接拆分（$\gamma=0.9$）→ Eager 回退 |
| **核心量化收益** | Launch bubble 归零（**0 $\mu$s**），非计算延迟降 **78.8%–87.3%**，吞吐最高 **2.87×** | 推理优化相关冷启动大幅缩减（总启动均降 **69.3%** / 缓存态降 **56%**），P99 TTFT 降 **69%** |
| **主要开销与硬件/假设边界** | 依赖 NVIDIA GDRCopy（BAR MMIO）与 UVA；消耗部分主机 CPU 线程与单 SM 轮询 warp | 依赖离线分布画像（约 612 s）；独立流捕获需隔离显存与 RNG；跨节点全局热点同步未覆盖 |
| **OSDI 2026 对照：[[ECHO-OSDI26]]** | **图内 KV 管理**：定长整型元数据 + 并行 allocate/free/recall，GPU kernel 直接读 host 内存 | 610 MB 元数据常驻 HBM；每层独立池；稀疏模型图收益 1.5× |
| **OSDI 2026 对照：[[DirectKV-OSDI26]] / [[Prism-OSDI26]]** | **拓扑不变**：零拷贝避免地址变化导致的重捕获；eTensor 弹性页映射与图兼容 | 依赖 NVLink-C2C（900 GB/s）；DirectKV 缺 graph on/off 消融 |

### 核心共识（Agreements）

1. **CUDA Graph 并非「一劳永逸」的零代价加速**：两项工作共同揭示了原生 CUDA Graph 在现代 LLM 系统中的隐性成本——在 [[DittoCache-ATC26]] 中，未经重构的异步卸载会把原本的整图撕裂成带有 9.9%–64.6% 发射气泡的碎片；在 [[IgniteServe-ATC26]] 中，无差别全量捕获使 CUDA Graph 占去推理优化冷启动耗时的 16.9% 并在缓存驻留态形成残余瓶颈。
2. **用「轻量级运行时协调」换取「核心热路径纯图执行」**：双方均拒绝因存在局部动态性而整体退回 eager 执行。[[DittoCache-ATC26]] 通过在图内嵌入微小的流内轮询开销换取全步单图无气泡执行；[[IgniteServe-ATC26]] 则在图外引入微秒/毫秒级的形状代价判定与异步捕获，把 99% 以上的主流请求稳定锁在图执行轨道内。
3. **「图拓扑不变」是跨系统的一致判据（OSDI 2026 印证）**：[[ECHO-OSDI26]]、[[DirectKV-OSDI26]]、[[Prism-OSDI26]] 三条独立路线都把「是否改变被捕获图」当作方案可行性的第一道门槛；CUDA Graph 由此从可选加速变成**接口契约**——任何在解码步内改变地址、形状或算子序列的机制都必须自带图适配层。

### 路线分化与潜在张力（Trade-offs & Tensions）

1. **「固定拓扑吸收动态性」vs.「多图实例适应动态形状」**：[[DittoCache-ATC26]] 面向特定批量（如离线解码或固定图桶）下的**内部控制流/数据流动态性**，利用双缓冲地址固定化与 GPU 侧轮询把动态行为“折叠”进单张静态图；[[IgniteServe-ATC26]] 面向服务层并发波动导致的**外部张量形状（batch size）动态性**，通过按需生成多张特化图并配合形变适配控制图数量爆炸。两者分处图内部与图集合两个抽象层级。
2. **启动异步重叠 vs. 图内硬件资源驻留的争用**：[[DittoCache-ATC26]] 的整步捕获依赖主机多线程 GDRCopy 写入以及占用单 SM 少数 warp 的 GPU 轮询核函数；而 [[IgniteServe-ATC26]] 的异步按需捕获需要在独立 capture stream 上与主计算流并发运行并隔离显存。若将两者叠加于高并发弹性副本中，后台捕获流所需的 SM 调度与主机 CPU 编译/捕获线程可能与 GDRCopy 传输及轮询核函数产生资源争用，导致轮询等待窗口拉长或捕获干扰超出毫秒级预期。
3. **「图内协调」与「图外协调」的元数据代价（OSDI 2026 新张力）**：DittoCache 把协调放在图内但保留主机传输线程与 GDRCopy，ECHO 把一切收进图内却付出 **610 MB/worker** 元数据常驻。在多模型混部（[[Prism-OSDI26]] 的 58 模型轨迹）或大 TP/DP 部署下，这两类开销会直接与 KV 容量竞争——**图内化的每一字节都是不能用来放 KV 的 HBM**。
4. **图粒度 = 抢占粒度**：服务端把整步捕获以摊薄发射开销，移动端（[[Sereno-OSDI26]]）把静态图按层切开以换取亚毫秒让路；而 [[ECHO-OSDI26]] 指出逐层 evict/recall 会让 piecewise graph 在所有层被切断。三者合起来意味着：**可抢占性与图重放效率在图粒度上不可同时最优**。

---

## 开放挑战

1. **稀疏控制流下「多批量捕获」与「整步卸载图」的协同冷启动**：[[DittoCache-ATC26]] 证明了单批尺寸下可将动态 KVCache 卸载纳入单一 CUDA Graph，但未展开讨论该类包含自定义 UVA 指针、GDRCopy 缓冲区与跨层预测核函数的复杂图在多 batch bucket 下的捕获延迟与显存膨胀；反之，[[IgniteServe-ATC26]] 的异步捕获隔离机制（显存与 RNG 隔离）如何安全作用于包含跨主机 UVA 标志位与外部 CPU 传输线程协同的图结构，仍有待工程与语义界定（如避免在未激活的捕获流中意外触发主机侧状态标志翻转）。
2. **更高维动态轴下的组合爆炸**：当前 [[IgniteServe-ATC26]] 主要沿 batch size 维度做效用分级；但在多租户混合服务（如同时结合不同长度上下文、多模态视觉编码或 MoE 动态激活专家路由）中，图特化维度从一维批大小扩展至多维形状与通信路径组合（参见 [[Model-Parallelism]] 中动态并行与静态图捕获的冲突），离线剖析（如 612 s 画像）与局部线性代价模型可能失效。
3. **跨异构加速器与非 NVIDIA 生态的语义可移植性**：[[DittoCache-ATC26]] 的流内轮询与零拷贝通道高度耦合 CUDA Graph、UVA 与 NVIDIA GDRCopy（PCIe BAR MMIO）；如何在 ROCm HIP Graph、NPU 计算图下沉机制或不支持主机直接写设备内存的互连拓扑中复现同等的“主机–设备异步无气泡图执行”，尚缺乏统一的跨硬件抽象。
4. **跨节点分布式集群中的全局图状态同步**：[[IgniteServe-ATC26]] 将评估边界限定于单机单卡及单机 TP/PP（§6），随着服务实例扩展至跨节点大规模集群，全局热点图统计同步、分布式集合通信（AllReduce/AllGather）在异步 capture stream 下的通信域死锁规避以及图产物跨机复用仍是开放难题。
5. **图内元数据与多模型/多租户共享的冲突**：[[ECHO-OSDI26]] 的 **610 MB/worker** 元数据与 [[Prism-OSDI26]] 的跨模型页共享争用同一块 HBM；多模型共享图池时，元数据需按模型版本与 KV 布局重新对齐，而图捕获缓存又必须随模型切换失效——**图缓存与模型缓存的失效域如何统一**尚无方案。
6. **图执行的可观测性与静默退化**：[[StriaTrace-OSDI26]] 显示 CUDA Graph 被误关的**持续性退化**会逃过基于历史学习的 roofline（基线本身在退化态学出），而 kernel 模板变更导致 FlashAttention 静默回退会改变每步 **70 µs** 耗时。当前追踪只记 kernel 时间戳，对 graph replay 元数据、图内分支与模板选择缺乏可见性。

---

## 相关页面

- [[DittoCache-ATC26]] — 借助 UVA 双标志位、流内轮询核函数与 GDRCopy 消除发射气泡，实现动态卸载下的整步 CUDA Graph 捕获
- [[IgniteServe-ATC26]] — 通过效用感知分层物化、后台异步流捕获与成本感知批填充/拆分加速含 CUDA Graph 的冷启动
- [[ECHO-OSDI26]] — 用定长 GPU 元数据把逐层 KV evict/recall 变成图内并行算子
- [[DirectKV-OSDI26]] / [[Prism-OSDI26]] / [[Sereno-OSDI26]] — 分别从零拷贝、弹性页映射与移动端分层子图重划图边界
- [[KV-Cache-Offloading]] / [[KV-Cache]] / [[LLM-Decoding]] / [[Model-Parallelism]]
- [[vLLM]] / [[SGLang]] / [[ServerlessLLM]]
