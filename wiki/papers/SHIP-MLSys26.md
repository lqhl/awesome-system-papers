---
type: paper
title: SHIP：基于 SRAM 的超大推理流水线
full_title: "SHIP: SRAM-Based Huge Inference Pipelines for Fast LLM Serving"
venue: MLSys
year: 2026
source_pdf: "[[7647966b7343c29048673252e490f736.pdf]]"
source_md: "[[7647966b7343c29048673252e490f736.md]]"
tags: [llm-serving, sram, pipeline-parallelism, memory-capacity-management, interconnect, prefix-caching]
updated: 2026-11-30
---

# SHIP：基于 SRAM 的超大推理流水线

> **原题**：SHIP: SRAM-Based Huge Inference Pipelines for Fast LLM Serving

## 核心问题与洞察

LLM 服务分成两个物理性质相反的区间：prefill 计算受限，decode 访存受限（§2.2）。GPU 路线把权重和 KV cache 放在 HBM，于是 decode 被 HBM 带宽钉住。论文用 roofline 把这件事量化：HBM 型加速器要把 OI（每字节访存的 FLOP 数）推到数百才接近算力饱和，但 decode 阶段的 self-attention 矩阵乘 OI 与 batch 无关，随上下文增长反而主导计算（图 3a，Qwen3-32B），形成效率天花板；MoE 更糟，专家选择是数据相关的，batch 内的 token 无法整齐映射到全部算力，batch 带来的 OI 提升被摊薄（图 3b，gpt-oss-120B，按 token 均匀分布假设）。

Groq 的切入点是换掉这条前提：LPU 用片上 SRAM 存权重与 KV cache，memory-to-compute 带宽比 GPU 高一个数量级以上（论文给出「over 10×」），因此**低 batch 就能达到高利用率**，吞吐来自「把延迟压到极小」而不是「把 batch 堆到极大」。代价是容量：LPUv1（GlobalFoundries 14 nm）只有 230 MB SRAM。于是一个模型必须切成横跨数百到数千颗芯片的流水线，限制因素从带宽变成容量——而容量可以通过规模换。这三个支柱（Low-Batch、Scale、Memory Capacity Efficiency）构成了全篇的组织方式。

真正让这套东西成立的关键洞察是**确定性**（§2.1）：指令延迟静态已知、片上 SRAM 访问确定且无需刷新、片间是有向无仲裁总线，编译器因此对整个程序的跨芯片数据移动有 cycle-accurate 视角，可以静态调度计算与网络流量。低 batch 下没有独立工作可以掩盖集合通信，所以「把通信排进编译期」不是优化而是前提。

## 核心设计

### 1. QuadFour 拓扑与同步 C2C（§4.1）

网络是节点的线性序列：节点内 8 颗 LPU 全互联成 K8 clique，节点间每个节点用 32 条外部链路均匀连到前 4 和后 4 个邻居。这个设计同时服务 TP 与 PP：同一 partition 内的链路聚合出 853 GB/s 二等分带宽供 TP 集合通信用，partition 之间的链路只需承载流水线传递。低直径是硬指标——72 颗 LPU 的 TP partition（16.56 GB SRAM）直径只有 3 跳，每跳 300 ns；扩到 136 颗（31.28 GB）直径 5 跳。作为容量参照，这样一个 72-LPU partition 用于 Qwen3-235B-A22B 的单层流水级时，可存下 1,380 个并发用户、每人 4,096 token 上下文的权重与 KV。

同步靠「传播式同步」：一个 partition 同步并计算，下一个 partition 加入同步域并接收中间张量，第一个 partition 退出并开始下一次推理。分区可以在物理拓扑上滑动，不需要感知 72 颗的机架边界；某节点故障时分区可以跳过最多三个相邻故障节点继续跑（表 1：跳得越远，分区间带宽越低），瞬时错误重放受影响 token。

### 2. 小张量集合通信与计算重叠（§4.2）

LPU 的 C2C 单跳 300 ns，对 1–10 µs 量级的 GPU 集合通信（NCCL、NCCLX、UCCL）是一个数量级差；代价是带宽低得多（LPUv1 C2C 235 GB/s 对 B200 NVLink 1,800 GB/s）。这在 SHIP 上是划算的，因为推理期集合通信张量尺寸通常只有 32–256 KiB。编译器按尺寸切换算法（AllReduce 用 RedBcast、TiledRedBcast 或 PAARD，详见附录 B）：AllReduce 在 32 KiB 达到 50% 带宽饱和，80 KiB 达到 90%。图 6b 显示 MatMul 与 AllReduce 的重叠——C2C 传输几乎覆盖整个 MAC 时段，但仍残留暴露的 C2C 周期，这是算力与 C2C 带宽不匹配的结构性代价，论文明确把它列为下一代 LPU 的重点改进项。

### 3. 容量受限下的内存管理（§5）

- **PagedAttention**：按需分配 SRAM 页。生产样本显示 92%（reasoning）与 97%（non-reasoning）的请求总 token 数少于 8Ki，所以预留整段上下文是浪费。跨流水级内存对称，只有流水线前端的 host CPU 发一个 mask encoding 描述哪些页活跃，然后逐级转发；页越大 mask 越小但碎片越多，常用 128–512 token。
- **前缀缓存**：两级（片上 SRAM + 主机 DRAM）。一个 gpt-oss-120B 实例横跨 72 个 LPU 节点，每节点挂 1 TB DDR4，于是 DRAM 层能把缓存 TTL 做到小时级；实测 DRAM 缓存命中率 50–75%（图 7）。索引结构是 BlockTrie，用固定大小 token 块的滚动哈希建前缀树，块大小与页大小对齐以压缩表示；SRAM 命中即 prefill 完成，DRAM 命中则先把页拉回 SRAM 再补算未命中部分；淘汰用 LRU。跨组织严格隔离，不做跨租户命中。
- **推测解码**：draft 作为额外流水级插入，必须配够资源否则成为瓶颈。收益取决于接受率与 draft-target 配对：Llama3.3-70B 上用 Llama3.1-1B 或 3B 做 draft 有明显加速，用 Llama3.3-8B 即使接受长度 ω 很高也难跑赢无 SD（图 8，speculation length 6、CL 4096、P:D 4）。SD 的额外价值是「每个 KV cache 产出多个 token」，直接缓解容量约束。

### 4. 动态且平衡的流水线（§6）

高度 PP 的系统里，token 级不均衡会变成流水线气泡（bubble）。三个手段：

- **动态 chunked prefill**：chunk 可以小到 1 个 token。能这么做是因为 SRAM 带宽高，1–2 token 的 prefill chunk 已足以打满 self-attention 计算；需要压 TTFT 时再放大 chunk。调度器可以从运行时收 task ID，把同一任务的 token 融合成大 chunk，attention mask 现场生成。
- **fused context-batch**：把 batch 维 B 与最大上下文维 C 融合后切成 N 块，N 是所有上下文长度下的最大 batch；运行时给一个 N×N mask 指定把哪些块融合成统一上下文。效果是用「给短上下文 token 补 batch」填掉长上下文造成的空闲，靠硬件确定性保证各级延迟一致。
- **capacity-filling prefill**：默认 decode 优先。原因是 decode 受 KV 容量限制，腾出来的算力空位可以用 prefill token 填（prefill 能共享 KV cache）；反过来 prefill 优先会在 decode 为主的流量下饿死计算并让 TPOT 抖动。
- **专家不均衡**：小 batch 下按 token 独立执行专家（OI 降到 1）反而能保住流水线平衡，第一代 LPU 上这个收益大于专家权重复用损失；下一代容量变大后需要换策略，论文自己标注了这一点。

### 5. 功耗与成本（§7.1）

用 RTL 仿真得到的指令级功耗模型（对硅片实测校准）静态推导 cycle-accurate 功耗曲线，编译器在选调度时既能最大化算力/IO 利用率又不超功耗预算，还能靠重排独立指令或插 NOP 平滑电流突变。系统侧去掉 HBM、CoWoS 与 scale-up 交换机，8 颗 LPU 摊一套 host，整机预置功耗 388 W/LPU，对比 B200 DGX 的 1,788 W/GPU。

## 关键证据

评测模型 Qwen3-235B-A22B，SHIP 配置 TP=16、PP=95、最大并发 380；对照组是 B200 DGX + SGLang v0.5.8（TP=8，mixed-batch token budget 取 16Ki 与 2Ki 两档）。除受控实验外还回放两段 Groq Cloud 生产流量（non-reasoning 样本平均 1.4Ki、最大 24.3Ki 上下文；reasoning 样本 3.4Ki、98.9Ki）。

- **端到端延迟（图 1）**：2025-09-26 至 10-26 一个月窗口内，Groq 平均端到端请求延迟优于各模型上次快的两家供应商；云上每天服务数千亿 token。
- **集合通信（图 6）**：64-LPU AllReduce 在小张量区间反超 8×B200 + NCCL，尽管 LPUv1 的 C2C 带宽只有后者的约 1/8，原因是每跳 300 ns 的低延迟开销；这正是 32–256 KiB 这个推理主用区间。
- **前缀缓存（图 7）**：两级缓存下 DRAM 命中率 50–75%，在强制跨组织隔离的前提下仍然拿到的数字。
- **decoder 稳定性（图 10b/10e）**：SGLang 侧 prefill 优先导致 TPOT 随 MBTB 与 P:D 强烈漂移；SHIP 的 decode 优先 + capacity-filling prefill 让 ot/s/u 在受控与生产流量下都保持稳定，且绝对 ot/s/u 明显高于 SGB200。
- **TTFT（图 10c/10f）**：SHIP 在所有实验里平均 TTFT 都低于 SGB200，包括 reasoning 样本；但 reasoning 样本上 SHIP 的 it/s/u 出现明显下降，原因是长上下文请求既留洞又快速吃掉算力，压缩了放大 prefill chunk 的空间。
- **吞吐的失效区间**：SHIP 在 moderate-to-high P:D（大于 8）维持吞吐，低 P:D 时只有 CL 小于 4Ki 才好看；随 CL 增长容量压力让吞吐下降，低 P:D + 高 CL 是论文自己承认要靠下一代 SRAM 容量与更大 TP 才能改善的区间。
- **功耗（§7.1.1）**：388 W/LPU 对 1,788 W/GPU 是预置功耗口径；论文同时承认 SHIP 的峰值 FLOP/s 效率不及 GPU 系统，perf/W 与 TCO 的差距只能靠省掉内存、scale-up、scale-out 三块开销来缩小。

## 隐含假设与批判性分析

1. **全部证据来自自家硅片与自家云，且图 10 的对照是「各自归一化到自身峰值」**。论文原文写明图 10 的相对结果是 normalized to the peak measured on each respective system，因此这张图不能用来比较两套系统的绝对吞吐与绝对延迟，只能看形状（谁随 P:D 与 CL 更平坦）。真正的绝对比较只剩图 1 的第三方聚合数据与几句定性描述（「higher absolute ot/s/u」「lower mean TTFT」）。没有 artifact，没有可复现路径，这是回顾型论文（作者自称延续 TPU 论文传统）的结构性局限。
2. **「容量换规模」把成本从芯片转移到了集群规模，而论文没有给出规模经济性的数字**。评测配置是 TP=16、PP=95，而 SHIP 的规模区间本就是数百到数千颗 LPU；一个 72-LPU partition 只够放 Qwen3-235B-A22B 的一个流水级。这意味着一个模型实例的利用率必须长期饱和才划算，而论文讨论的只有单实例内部的调度，没有多模型共享同一批 LPU 的复用策略（前缀缓存按实例组织，表 2 里 SRAM/DRAM 预算是静态划分的）。
3. **确定性既是能力也是约束：所有动态结构都必须压成静态形状 + 运行时 mask**。§7.2 明确说可变上下文长度、专家执行、前缀缓存的 PCIe 传输都要靠 mask、gather/scatter 与重同步来兜住；功耗模型还需要对片间差异与实时温度做大量校准与保守裕量，作者称这「created some deployment headaches」。换句话说，GPU 上靠动态调度吸收的抖动，在这里变成了编译期与标定期的固定成本，模型/负载一变就要重新平衡流水线。
4. **低 batch 是设计前提，因此对「单请求低延迟」之外的指标不友好**。论文自述峰值 FLOP/s 效率不及 GPU，且图 6b 的暴露 C2C 周期在带宽不匹配下无法完全消除。对吞吐密集型负载（大 batch 离线批处理、prefill 占绝对多数），SRAM 的高带宽优势被浪费，而每颗芯片只有 230 MB 的容量反而成为负担；§7.3 提出的 GPU 做 prefill + LPU 做 decode、以及 attention/FFN 拆分的混合方案，实际上是在承认单一 LPU 系统覆盖不了全部负载形态，但这些都留给「future retrospectives」，没有数据。
5. **SLO 结论绑在特定的 P:D 与上下文分布上**。生产样本只给了两段（reasoning 与 non-reasoning 各一个模型实例），而 reasoning 样本正是 SHIP 唯一出现明显退化的场景；论文对此的解释是长上下文「quadratic cost」吃算力，但没有给出 P:D 与 CL 的联合分布敏感性分析。结论「state-of-the-art latency while maintaining efficiency」成立于这条被采样到的流量带上，超出这个带（低 P:D + 高 CL）作者自己列为下一代才能改善的区间。
6. **推测解码与流水线深度是耦合的，但收益核算被简化**。SD 降低 TPOT 与 KV 占用，却要多占一个流水级（draft 的权重与 KV 也在 SRAM 里），而 §3.2 已经指出每增加一个 PP 级就需要额外一份在途 KV —— SD 恰好是缓解后者的手段，所以两者是互相绑定的。图 8 只有 Llama3.3-70B 一个 target 与三个 draft 的组合，没有给出「SD 的净收益随流水线深度与 P:D 变化」的曲线，而这恰恰是决定该不该开 SD 的实际依据。

## 关联脉络

- **与 [[LLM-Serving]] 的主线对照**（KV 复用在两种路线里的地位也不同：这里是 [[KV-Cache]] 直接驻留片上，[[Prefix-Caching]] 只是它的二级延伸）：主流路线（continuous batching、[[Chunked-Prefill]]、prefill-decode 分离）都在「batch 越大越划算」的前提下做优化，SHIP 反过来把 batch 压到极小、把并行度全部投到跨芯片流水线。两种路线的 SLO 稳定性来源不同：前者靠调度器重排，后者靠确定性编译与硬件同步。
- **对 [[Memory-Tiering]] 的一个极端化样本**：常规分层是 HBM/DRAM/SSD 向下扩容量，SHIP 是 SRAM/主机 DRAM 向上收缩延迟，且主机 DRAM 只作为前缀缓存与权重暂存的二级层。它与 [[Mooncake]] 这类以 KV 为中心的分层设计目标相反：后者用容量换复用率，SHIP 用带宽换低延迟。
- **[[Prefix-Caching]] 在超大实例上的形态变化**：因为一个实例横跨 72 个节点、每节点 1 TB DRAM，前缀缓存的 TTL 能做到小时级，命中率 50–75%；论文也指出 HBM 系统要靠数据并行加大 DRAM 容量才能达到同等 TTL，代价是前缀放置与路由的协调（即 [[Cache-Eviction]] 与负载均衡问题）。这与单机 vLLM/SGLang 的块级复用是完全不同的规模层次。
- **[[Model-Parallelism]] 与 [[GPU-Collective-Communication]]**：QuadFour 是少见的「拓扑为小张量集合通信而设计」的例子，与 [[NCCL]] 生态里靠 kernel 融合与 device-initiated 通信掩盖延迟的思路形成对照——后者在大 batch 下可用大张量摊薄开销，前者只能靠低跳数与静态调度。
- **同批次可对读**：[[SuperInfer-MLSys26]] 同样把 SLO 达标率作为首要目标、同样让 KV 在两級存储间轮转，差别是它在 GH200 上纵向用 CPU DRAM 扩容量，而 SHIP 横向用更多芯片扩容量；两者对 [[Disaggregated-Serving]] 的态度也一致——都把它当成缓解 prefill/decode 冲突的补充手段而非主路径。[[SpanQuery-MLSys26]] 从另一个方向处理「上下文变长后缓存与注意力局部性下降」，可与 SHIP 的前缀缓存章节对读：前者优化跨请求复用，后者优化单实例内的页与缓存层级。
