---
type: entity
title: SGLang
kind: framework
aliases: ["SGLang"]
tags: [llm-serving, prefix-caching, kv-cache, inference-engine, framework]
updated: 2026-11-30
---

# SGLang

**SGLang** 是广泛用于生产环境与系统研究的开源大语言模型（LLM）推理服务框架。其核心设计以基于基数树的 **RadixAttention** 前缀 KV Cache 复用（配合 `LPM`、`DFS-W` 等调度策略）为中心，结合 **HiCache** 分级主机内存卸载、**SGLang Router** 与 DP 控制器、**FlashInfer** / **CUDA Graph** 执行优化、continuous batching、张量/流水线并行（TP/PP），以及 Prefill–Decode 混部（PD-collocated）与分离（PD-disaggregated）双模式部署，成为当前学术界研究 LLM 推理调度、缓存体系与异构服务的重要实验底座与对照基线。

---

## 在 ATC 2026 论文中的角色总览

| 论文 | 与 SGLang 的关系 | 涉及组件 / 版本 | 核心发现与量化结果 |
| :--- | :--- | :--- | :--- |
| [[CacheFS-ATC26\|CacheFS]] | 生产协同推理框架 | `safetensors` 权重读取路径、FUSE / 原生 SDK | 通过 FUSE 透明加速未修改 SGLang 启动前的 `safetensors` 顺序权重加载，消除冷启 I/O 瓶颈（§2.3、§4.1） |
| [[xMaaS-ATC26\|xMaaS]] | 生产集群支撑引擎之一 | KV Cache 预分配池、PD 混部与 PD 分离 | 支撑超 10 万卡级 MaaS 平台部署，同时暴露多引擎/异构 GPU 混布下的显存预留与算子兼容痛点（§3.1、§7.1） |
| [[CacheSched-ATC26\|CacheSched]] | 底层扩展底座与基线 | `SGLang v0.4.5`（RadixAttention、HiCache）、SGLang Router、DP 控制器 | 指出 HiCache 异步 DMA 停顿占 prefill **9.8%–27.4%**；改造后 1 s TTFT SLO 吞吐达 SGLang 的 **2.58×**（A100 上 **2.61×**，Goodput **2.67×**）（§2.3、§5） |
| [[Feather-ATC26\|Feather]] | 调度插件集成与基线 | RadixAttention（`LPM`、`DFS-W`）、`FCFS` | 20K 前缀下 SGLang CPU 树遍历开销高出 Feather 约 **1,000×**；200-token 生成负载下 Feather 吞吐超 SGLang **3× 以上**（§3.3、§5） |
| [[MotifAgent-ATC26\|MotifAgent]] | 后端改造底座 | `SGLang v0.5.9`、`extra_body` (`sglang_hints`)、Radix-Tree、DFS 评分 | 注入 `StructuredRequestHints` 实现条件前瞻调度与分段 TTL 保护，早驱逐率降至 **0.77%**，高覆盖下 P50 延迟降 **42.6%**（§5、§6） |
| [[KVLite-ATC26\|KVLite]] | 工业界前缀缓存对照基线 | RadixAttention 基数树前缀缓存 | 多智能体与 ShareGPT 负载下因严格前缀树无法跨位复用，KVLite 在 SLO 拐点吞吐超 SGLang **2.3×–4.6×**（均值 **3.5×**）（§2.2、§7.2） |
| [[HYPIC-ATC26\|HYPIC]] | 底层服务框架与路由器底座 | `SGLang`、`sglang_router`、Private/Public 双池 | 为混合注意力模型扩展位置无关缓存与片段并行，1 s SLO QPS 超 Prefix Cache **1.49×–1.85×**，p50 TTFT 降 **2.77×–4.05×**（§4、§6.2） |
| [[DittoCache-ATC26\|DittoCache]] | 底层服务引擎扩展底座 | FlashInfer 定制算子、continuous batching、TP/PP | 集成 GPU 中心 QSAC 与 GDRCopy 卸载后，RULER-8K 在线服务吞吐超原生 FullAttn **2.39×**（Hopper）/ **3.94×**（A40）（§4.6、§5.3） |
| [[Chorus-ATC26\|Chorus]] | 异构扩展底座与纯 GPU 基线 | 全局路由器、Intel AMX CPU 后端（FP8/INT8） | 扩展请求级长解码卸载后，峰值 SLO Goodput 超纯 GPU SGLang **1.07–1.26×**（峰值崩溃点达 **1.3–11.4×**）（§4.4、§6.2） |
| [[BMV-ATC26\|BMV]] | 投机解码服务评测底座 | 批量扩展与开放到达服务管线 | 依托 SGLang 实现分阶段验证准入，8B 12 QPS 与 70B 0.7 QPS 下 p95 延迟分别压低 **3.6×** 与 **2.17×**（§6.1、§6.3–§6.4） |

---

## 核心架构特性与 ATC 2026 研究脉络

### 1. 生产集群部署画像与启动基础设施

在大规模云推理集群中，SGLang 构成了从模型权重加载到显存池生命周期管理的关键一环：

- **显存预分配与 PD 双模运行**：[[xMaaS-ATC26]] 对超过 10 万张 GPU 的生产 MaaS 平台进行了 6 个月追踪，记录了包括 SGLang 在内的引擎在启动时预分配 KV Cache 显存池，并同时支撑 PD 混部与 PD 分离模式的真实运行特征（§3.1）。实证同时指出，冷模型变体长驻留导致 50%–65% 显存空转，且多引擎（如 SGLang 与自研引擎）与异构 GPU 共存时存在显存共享和算子生态碎片化的工程挑战（§6.3、§7.1–§7.2）。
- **权重分发与启动优化瓶颈**：[[CacheFS-ATC26]] 利用大模型权重只读与 `safetensors` 近乎顺序读取的 I/O 画像，通过基于 `go-fuse` 的 FUSE 接口直接兼容未修改的 SGLang（或经原生 SDK 加速），在十万卡集群生产中消除冷启动权重拉取瓶颈，并与 SGLang 的 GPU 显存侧 [[KV-Cache]] 管理形成互补；不过两者在宿主机 DRAM 层面存在内存容量竞争（§2.3–§2.4、§4.1、§6.4）。此外，[[IgniteServe-ATC26]] 在冷启动剖析中提到，SGLang 在默认静态编译（`dynamic=False`）下编译 23 种批配置耗时达 3,132.95 s（§2.2）；[[gKSM-ATC26]] 则在运行 SGLang 与 vLLM 实例的 A100 服务器上验证了 CUDA VMM 层的跨框架物理显存页去重（§4）。

### 2. RadixAttention 前缀缓存、分级卸载与路由调度瓶颈

SGLang 的核心标签之一是 **RadixAttention** 与配套的 **HiCache**、**SGLang Router**，但 ATC 2026 多篇论文系统性地揭示了其在分级存储、CPU 开销与智能体工作流中的局限并提出针对性改造：

- **分级缓存下的 PCIe 阻塞与路由热点（[[CacheSched-ATC26]]）**：基于 **SGLang v0.4.5**（`57f99608`）及 SGLang Router、DP 控制器，研究指出 SGLang Router 贪心追求最长前缀匹配（LPM）而忽视 GPU HBM 命中与 Host DRAM 加载的巨大带宽落差，引发粘性负载热点；同时，SGLang + HiCache 采用不可抢占的全量异步 DMA 预取，导致 GPU 等待数据传输的停顿占 prefill 计算时间的 **9.8%–27.4%**（§2.2–§2.3、§5.4.1）。通过引入解析性能模型驱动的 Batch-Matching（超出计算窗口预算的前缀改由 GPU 重计算）和节点间/节点内两级 Router，在 1 s TTFT SLO 下将吞吐提升至原生 SGLang 的最高 **2.58×**（8×L40S）、**2.61×**（8×A100，Goodput **2.67×**）与 **2.17×**（64×A10G）（§5.2–§5.3）。
- **基数树 CPU 遍历开销与批内前缀异构性（[[Feather-ATC26]]）**：在集成并对比 SGLang 调度器时，评测发现在 2K 请求、10K 前缀负载下，SGLang `DFS-W` 与 `LPM` 的 CPU 树遍历分别耗时 92.15 s（占 GPU 执行时间 51.8%）与 46.62 s（31.2%）；在 20K 共享前缀下 CPU 开销高出 Feather 的 $O(\log W)$ Chunked Hash Tree 约 **1,000×**（§3.3、§5.3）。更重要的是，追求全局最深匹配而混入异构前缀请求会破坏 GPU L2 Cache 与硬件预取局部性，使 SGLang（`LPM`/`DFS-W`/`FCFS`）在 200 输出 tokens 解码负载下吞吐落后 Feather **3× 以上**（§3.1、§5.2）。
- **智能体工具间隙的运行时语义透传（[[MotifAgent-ATC26]]）**：基于 **SGLang v0.5.9** 改造推理后端，在 OpenAI SDK 请求的 `extra_body` 中扩展 `sglang_hints` 字段并解析为 `StructuredRequestHints`（§5）。针对 SGLang 原有调度看不到工具执行间隙后的下游调用、且统一 LRU 易过早驱逐共享系统提示的问题，在原 DFS 子树评分上叠加条件前瞻结构感知调度（SAS）加分项，并按页边界切分 Radix-Tree 节点实施分段优先级与 TTL 保护（`Layered`），将早驱逐率从粗粒度 `Soft` 锁定的 5.13% 降至 **0.77%**，在 65% Motif 覆盖率下相比 `LPM` 将任务 P50 延迟降低 **42.6 ± 1.5%**（§4.3–§4.4、§6.5–§6.6）。

### 3. 从位置相关缓存（PDC）向位置无关缓存（PIC）的拓展

严格前缀匹配（PDC）在 RAG 与多智能体场景下面临命中率天花板，两篇论文以 SGLang 为对照或改造底座突破这一边界：

- **作为 PDC 对照基线（[[KVLite-ATC26]]）**：在多智能体协作与 ShareGPT 在线负载中，下游 Agent 复用的上游输出往往跟在不同的系统提示词之后，导致 SGLang 的基数树前缀匹配失效。KVLite 借助头感知选择性重算与 RoPE 位置恢复，在各模型端到端 SLO 拐点处取得相比 SGLang **2.3×–4.6×**（平均 **3.5×**）的吞吐优势（§2.2、§7.2）。
- **混合注意力 PIC 与路由器扩展（[[HYPIC-ATC26]]）**：基于 SGLang（约 14k 行 Python 与 Triton 代码）扩展 `sglang_router` 与双缓存池架构——请求私有 **Private Pool** 在请求结束后保留以延续 SGLang 原生 PDC 前缀路径，公共 **Public Pool** 则以片段粒度缓存线性注意力转移算子二元组 $(T_C, S_{C|0})$ 与局部位置全注意力 KV，结合 $w=8$ 接缝窗口与基于 NIXL 的 Scatter–Combine 片段并行（§4、§5）。在 Qwen3.5 与 Ring-linear-2.0 等混合注意力模型上，相比 Prefix Cache 基线将 1 s TTFT SLO 可持续 QPS 提升 **1.49×–1.85×**（均值 **1.66×**），p50 TTFT 降低 **2.77×–4.05×**（均值 **3.25×**）（§6.2）。

### 4. 解码子系统、异构硬件卸载与投机解码扩展

除前缀调度外，SGLang 的高可扩展执行引擎也使其成为解码内存架构、CPU 异构卸载与投机验证系统的首选实现载体：

- **GPU 中心稀疏 KV 解码子系统（[[DittoCache-ATC26]]）**：直接在 SGLang 上扩展（4,025 行 CUDA/C++、8,726 行 Python），借助 FlashInfer 定制算子与 FlashAttention-2 混合注意力核函数统一消费常驻缓存、GDRCopy 驱动的可替换缓存与 recent-KV buffer，并完整兼容 continuous batching、按命中率均衡映射注意力头的 TP 以及 PP 并行（§4.6）。在 SGLang + RULER-8K 在线服务下，相比 SGLang 原生 FullAttn，Qwen2.5-14B（Hopper）可扩展至 batch 64 达 **1,353 tokens/s（2.39×）**，Llama3-8B（A40）并发 64 达 **1,226.63 tokens/s（3.94×）**（§5.3）。
- **GPU–CPU 协同长解码卸载（[[Chorus-ATC26]]）**：基于 SGLang、PyTorch Distributed、`UCC`/`UCX` 与 `Mooncake` 扩展约 1.6 万行代码，在保留 SGLang GPU 路径处理 Prefill 与短请求的同时，扩展其路由器与 Intel AMX CPU 解码后端（使用 SGLang CPU 最快低精度路径：Qwen3-32B 为 FP8，GLM-4.5 与 DeepSeek-R1 为 INT8），并新增 Adaptive SDM、受保护 MoE 专家融合与 ACAR 集合通信（§4.4、§5、§6.1）。相比纯 GPU SGLang 基线，ServeGen 与 AzureLLM 负载下峰值 Goodput 提升 **1.07–1.26×**（平均 **1.17×**），并在纯 GPU SGLang 发生 TTFT 崩溃的高负载点达到其 **1.3–11.4×**（§6.2）。
- **投机解码分阶段验证服务评测（[[BMV-ATC26]]）**：依托 SGLang 实现批量扩展（RQ2）与泊松开放到达流（RQ3）服务评测，验证 `S1 (Drafting) → S2 (Pruning) → S3 (Verification)` 三阶段流水线准入（§6.1）。在 SGLang 上，Llama-3.1-8B 于 batch=2 获得 **2.84×** 峰值加速（EAGLE-3 为 2.20×），在 12 QPS 下将 p95 延迟从 32.3 s 压低至 **9.0 s（3.6×）**；Llama-3.3-70B 在 0.7 QPS 下吞吐达 **2.62×** AR（EAGLE-3 为 1.93×），p95 延迟从 406.8 s 降至 **187.7 s（2.17×）**（§6.3–§6.4）。

---

## 关联脉络

- **核心技术概念**：[[LLM-Serving]]、[[Prefix-Caching]]、[[KV-Cache]]、[[Disaggregated-Serving]]、[[Memory-Tiering]]、[[GPU-Memory-Management]]、[[CUDA-Graph]]、[[Sparse-Attention]]、[[Model-Parallelism]]、[[Long-Context-Inference]]、[[AI-Agent-Systems]]
- **同类与配套系统**：[[vLLM]]（PagedAttention 生态核心对照系统）、[[Mooncake]]（常与 SGLang 配合用于跨节点 KV 传输与卸载池）、[[FlashInfer]]（SGLang 底层核心注意力算子库）
