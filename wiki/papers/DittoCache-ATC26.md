---
type: paper
title: DittoCache：从 CPU 编排转向 GPU 中心的 LLM 解码 KVCache 子系统
full_title: "DittoCache: From CPU-Orchestrated to GPU-Centric KVCache for Efficient LLM Decoding"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857042.pdf]]"
source_md: "[[3828523.3857042.md]]"
tags: [kv-cache, llm-decoding, sparse-attention, cuda-graph, gpu-offloading]
updated: 2026-11-29
---

# DittoCache：从 CPU 编排转向 GPU 中心的 LLM 解码 KVCache 子系统

> **原题**：DittoCache: From CPU-Orchestrated to GPU-Centric KVCache for Efficient LLM Decoding

## 核心问题与洞察

自回归解码（autoregressive decoding）是长上下文与高并发 LLM 推理的核心瓶颈，受限于 KVCache 的容量与 HBM 带宽开销（§1、§2.2）：例如在 Qwen2.5-14B-Instruct-1M 上处理 512K token 输入会产生 93.75 GB 的 KVCache，达到其 28 GB bf16 模型参数体积的 3.3 倍。为缓解显存压力，RetroInfer、FreeKV、PQCache、InfiniGen 等 KVCache 子系统普遍采用**两层存储架构**：将完整 KVCache offload 至主机内存（host memory），在 GPU HBM 中仅保留热点缓存，并结合 top-$k$ 稀疏注意力每步只读取最相关的 KV 状态（§2.3、图 1）。

然而，作者在 NVIDIA Hopper GPU（800 TFLOPS）与 A40 上对代表性系统 RetroInfer（基于 LRU 替换策略）和 FreeKV（基于查询相似度复用）的基准测试表明，两者解码吞吐仍显著低于全量 GPU 驻留的 FullAttn（§3、图 2）：在 10% GPU cache 容量与 10% top-$k$ 稀疏度下，RetroInfer 在 A40 上慢 19.5%–64.3%，在 Hopper GPU 上更是慢 54.5%–133.6%；FreeKV 比 RetroInfer 还慢 3.3%–22.2%（A40）与 7.4%–64.8%（Hopper）。

通过将单层解码延迟分解为计算、top-$k$ 检索、缓存管理、数据传输与发射气泡（launch bubble）五个部分（§3.1–§3.4、图 3），作者发现根本原因在于**以 CPU 为中心的协调机制（CPU-centric coordination）引发了四组紧密耦合的权衡**：
1. **缓存管理开销 vs. 命中率（§3.1）**：RetroInfer 在 CPU 侧为每个注意力头维护哈希表与 LRU 链表（128K 上下文、8-token 块下每头含 1.6K 条目），在 128K 时管理开销达 619 $\mu$s（占单层延迟 34.4%）；FreeKV 改用轻量级相似度复用将管理开销降至 80 $\mu$s，但命中率从约 70% 跌至约 60%，导致 16K 起传输延迟反升 2.7%–252.8%。
2. **PCIe 传输效率与暴露延迟（§3.2）**：RetroInfer 在 miss 后才触发拉取，传输直接落在关键路径；FreeKV 虽尝试跨步预取，但对每个 KV 块分别调用 `cudaMemcpyAsync`，DMA 建立开销巨大，在 A40 PCIe 4.0 $\times 16$（实测峰值约 26 GB/s）上有效带宽仅 5.5 GB/s（RetroInfer 为 15.8 GB/s）。
3. **CPU 发射导致的 CUDA Graph 碎片化（§3.3）**：动态 top-$k$ 结果、miss 判定与变长传输打断了静态图依赖。FreeKV 完全无法使用 CUDA Graph，launch bubble 占每步延迟的 29.5%–64.6%；RetroInfer 只能将部分片段分别捕获为 CUDA Graph，由 CPU 串接调度，仍残留 9.9%–36.3% 的 launch bubble。
4. **检索与缓存的粒度失配（§3.4）**：稀疏注意力在 token 粒度选择 top-$k$，但传统子系统为摊销传输开销在块（block）粒度管理与打分（如 Quest 摘要或 RetroInfer 聚类质心）。这不仅带来 19.6–293 $\mu$s 的块打分开销，还会夹带非 top-$k$ token 损害精度（如 FreeKV 块大小从 32 增至 128 token 时，有效带宽从 5.5 GB/s 升至 10.59 GB/s，但 RepoBench-P 精度从 39.56 骤降至 17.16）。

**核心洞察**：在与具体 top-$k$ 稀疏注意力算法（无论是训练无关的 HATA，还是可训练的 DeepSeek Lightning Indexer）正交的前提下，将缓存查找、复用决策与传输同步迁回 GPU 流内，并通过**检索粒度与缓存管理粒度解耦**，即可同步消解上述权衡（§4.1）。

## 核心设计

DittoCache 采用**双层异构 + GPU 中心控制**架构（§4.1、图 4），在数据面与控制面上由三个核心组件协同构成：

### 1. 双粒度数据管理与 QSAC（§4.2、算法 1）
- **CPU 侧 token 粒度存储 + GPU 侧 KV-head 粒度缓存**：CPU 主存按 token 粒度索引和存储完整 KVCache，确保 miss 时 top-$k$ 检索器（如 HATA）能够精确拉取所需 token，避免块近似带来的精度损失；GPU 侧可替换缓存则以 KV-head 为粒度管理，消除逐 token 在线查表、缺页归并与布局合并开销。
- **Query-Similarity-Based Approximate Cache（QSAC）**：利用自回归解码中相邻步查询向量方向缓变、检索到的 top-$k$ 集合高度重叠的性质（作者在 GLM-4、DeepSeek-V2、Qwen-3、GPT-OSS、Mistral 与 DeepSeek-V4-Flash 六个模型上进一步验证；例如 DeepSeek-V4-Flash 在 CSA 层的相邻查询相似度平均为 0.72，Lightning Indexer 选出的 top-512 集合平均重叠 73%）。QSAC 为每个注意力头仅保存上一次 miss 检索对应的查询向量 $q_c^i$ 作为元数据；解码第 $t$ 步时直接计算余弦相似度 $\text{CosSim}(q_t^i, q_c^i) > \tau_i$（算法 1）。命中则直接复用 GPU 缓存的该头 top-$k$ KV 集合；未命中则执行精确 token 级检索、更新缓存并同步刷新 $q_c^i$（命中时不更新 $q_c^i$，防止查询元数据与缓存 KV 状态逐渐漂移）。此外，QSAC 维护一个存放最近 64 个生成 token 的 **recent-KV buffer**，在命中与未命中时均强制参与注意力计算，避免新生成 token 被跳过。

### 2. 头重要性感知缓存策略（§4.3）
- **GQA Query-Head 粒度重要性画像（式 1）**：扩展 Duo-Attention 至 GQA 的 query-head 粒度，离线量化每层每组第 $i$ 个 query head 对完整注意力的依赖度得分 $s_{l,j,i} \in [0, 1]$。
- **角度域自适应阈值映射（式 2–4）**：设定全局上界阈值 $\eta$，在角度域按 $\theta^* = \arccos(\eta)$、$\theta_i = \lambda_i \theta^* + (1-\lambda_i)\pi$（其中 $\lambda_i = s_i^p$，$p$ 取 2 或 3 放大差异）插值得到各头角度阈值，再映射回 $\tau_i = \cos(\theta_i)$。重要头获得更严格的 $\tau_i$ 以保障精度，次要头获得更宽松阈值以换取更高命中率。
- **难复用重要头的常驻缓存（Resident Caching，式 5–6）**：在 GQA 中多个 query head 共享同一 KV head，作者采用按 query-head 重要性加权的调和平均（式 6）计算 KV-head 级聚合相似度 $sim_i$，对低相似度且高重要性的 query head 保持保守；随后按式 (5) 计算复用难度 $D_i = \arccos(sim_i) - \arccos(\tau_i) + \epsilon$。对于 $D_i > 0$ 的候选头，按 $D_i$ 降序放入常驻 GPU HBM 的 resident cache，避免高频 miss 反复走 PCIe。

### 3. GDRCopy 细粒度传输引擎与跨层预取（§4.4）
- **GDRCopy 零拷贝多线程并发写**：通过 GDRCopy 将 GPU 可替换缓存经 PCIe BAR MMIO 映射为 CPU 可寻址区域。发生 miss 时，多个 CPU 传输线程并发以 posted PCIe writes 直接将 CPU 内存中的离散 token 级 KV 向量写入对应的非重叠 GPU 缓存槽位，同时隐式完成向 GPU 连续布局的转换，省去 `cudaMemcpyAsync` 的 DMA 启动开销与额外的 GPU 布局转换核函数。
- **跨层查询预测预取与两阶段调优**：借鉴 InfiniGen，利用第 $l-1$ 层输入隐状态预测第 $l$ 层查询 $q_{predict}^l = \text{LayerNorm}^l(x^{l-1}) W_Q^l$，在执行第 $l-1$ 层计算时并发完成第 $l$ 层的 QSAC 判定与 miss 预取。调优分为两阶段：第一阶段搜索不损精度的最小 $\eta$ 与最大 $p$ 以尽可能压低 miss 流量；第二阶段测算单层计算窗口可隐藏的预取头数 $n_p$，仅将 $n_c' = \max(n_c - n_p, 0)$ 个超出隐藏能力的难复用候选头纳入常驻缓存，从而节省宝贵的 HBM。

### 4. CUDA Graph 友好的 GPU 中心同步与并行集成（§4.5–§4.6）
- **双标志位流内轮询（§4.5、图 5）**：利用 Unified Virtual Addressing（UVA）在主机内存中建立 GPU 可见的请求缓冲区及两个状态标志（`Flag1` 表示传输请求就绪，`Flag2` 表示数据写入完成）。GPU 核函数将 miss 索引写入请求缓冲区并置位 `Flag1`；CPU 传输线程通过 GDRCopy 写完数据后置位 `Flag2`；下游 GPU 流通过一个仅占用单 SM 少数 warp 的轻量级轮询核函数等待 `Flag2` 后直接执行注意力计算。由于标志地址与算子拓扑固定，CPU 发射线程无需等待传输完成即可连续发射，整个解码步可被单个 CUDA Graph 完整捕获（图 5b）。
- **SGLang 集成与并行化（§4.6）**：基于 SGLang 实现（4,025 行 CUDA/C++、8,726 行 Python），使用 FlashInfer 定制算子与基于 FlashAttention-2 的混合注意力核函数直接消费 resident cache、replaceable cache 与 recent-KV buffer；并将查询更新与 lookup 融合为单核函数。支持 **TP**（按命中率均衡将注意力头映射至各 rank 以消除负载不均）与 **PP**（除每个 stage 首层无前驱窗口可预取外，其余层均启用跨层预取）。

## 关键证据

作者在 **NVIDIA Hopper GPU (800 TFLOPS, 80 GB, PCIe 5.0 $\times 16$)** 与 **NVIDIA A40 (40 GB, PCIe 4.0 $\times 16$)** 上，以 Llama3-8B-Instruct-1048K 和 Qwen2.5-14B-Instruct-1M（主实验搭配 256-bit HATA、10% top-$k$ 稀疏度，$\eta=0.8, p=3, \epsilon=0.01$）对比 FullAttn、RetroInfer、FreeKV 与 InfiniGen（§5）：

| 评估维度 | 实验配置与对比对象 | 关键量化结果 | 出处 |
| :--- | :--- | :--- | :--- |
| **离线解码吞吐与扩展长度** | Hopper GPU 与 A40；Llama3-8B / Qwen2.5-14B 对比 RetroInfer、FreeKV、InfiniGen 及 FullAttn | Hopper 上相对最强 offloading 基线提速最高 **2.77$\times$ / 2.87$\times$**，A40 上最高 **1.52$\times$ / 1.59$\times$**；短序列（$\le$ 32K）持平 FullAttn，长序列最高快 **1.28$\times$**；在 Hopper 上独家支持 **1M token** 解码、A40 上支持 **512K token** 解码（其他基线均 OOM/报错） | §5.2、图 6 |
| **在线高并发服务** | SGLang + RULER-8K，对比 FullAttn | Qwen2.5-14B（Hopper）下 FullAttn 在 batch 16 即受限于显存上限，DittoCache 扩展至 batch 64 达 **1,353 tokens/s（2.39$\times$）**（中位 ITL 54.01 ms vs. 28.07 ms）；Llama3-8B（A40）在并发 64 下达 **1,226.63 tokens/s（3.94$\times$）** 且中位 ITL 更低（48.96 ms vs. 49.95 ms） | §5.3、图 7 |
| **单层延迟分解** | Hopper GPU，128K，batch=1（Llama3 / Qwen2.5） | 非计算部分总延迟相对 RetroInfer 降低 **78.8%–87.3%**；缓存管理从 408/420 $\mu$s 降至 **3.1/3.7 $\mu$s**；数据传输从 RetroInfer 的 306/313 $\mu$s（FreeKV 841/1778 $\mu$s）降至 **53.39/58.66 $\mu$s**；launch bubble **完全消除（0 $\mu$s）** | §1、§5.4、图 8 |
| **缓存命中率与显存占用** | Hopper GPU，batch=1，不同上下文长度 | Llama3-8B（32K–512K）命中率达 **84.3%–86.6%**，显著高于同容量量级的 RetroInfer 10%（65.8%–68.4%）与 FreeKV（61.5%–74.7%）；Qwen2.5-14B 128K 仅用 5.0 GB 获 **80.4%** 命中率（RetroInfer 30% 需 9.0 GB 达 93.1%） | §5.5、表 1、表 2 |
| **消融实验** | Qwen2.5-14B，8K，batch 16/64 | 相对朴素 HATA offloading 基线（198.5 / 640.7 ms），完整六项优化栈将延迟分别降至 **22.0 / 47.0 ms（降幅 88.9% / 92.7%）**；各步累积相对原 HATA 精度变化绝大多数 $\le 1$ | §5.6、图 9 |
| **多卡并行与 PCIe 带宽** | 2$\times$A40（NVLink）PP/TP=2；A40 PCIe 4.0 $\times 16$（128K） | PP=2 在 64K–256K 提速 FullAttn **1.08$\times$–1.47$\times$**，TP=2 在 8K–256K 提速 **1.06$\times$–1.24$\times$**（512K FullAttn 均 OOM）；PCIe 实测有效带宽达 **20.97 GB/s（实际峰值 26 GB/s 的 80.7%）**，远超 RetroInfer（15.8 GB/s）、InfiniGen（11.35 GB/s）与 FreeKV（5.48 GB/s） | §5.7–§5.8、图 10 |
| **长上下文与量化精度** | LongBench、RULER（16K–128K）、InfiniteBench、LongBench-v2、AWQ | LongBench 与 RULER 相对 FullAttn 精度降幅分别不超过 **0.26**（Qwen2.5-14B）与 **0.42**（Llama3-8B）（FreeKV 在 64K RULER 分别跌至 59.20 与 19.72）；InfiniteBench（56.56 vs. 57.39）、LongBench-v2（38.17 vs. 37.57）及结合 AWQ（53.68 vs. 54.14）均紧贴 FullAttn | §5.8、表 3 |

## 隐含假设与批判性分析

1. **强依赖相邻解码步的查询相似性（§7）**：QSAC 的缓存命中率与跨层预取效果建立在 Transformer 自回归解码相邻查询方向连续演化的经验规律之上。如果未来模型架构脱离注意力机制、采用跃变型位置编码，或在特定复杂推理步骤出现查询向量剧烈突变，QSAC 的命中率会明显下滑并退化为高频检索；不过即使如此，GDRCopy 细粒度传输与 GPU 中心同步仍能发挥作用。
2. **一次性离线画像与超参数的泛化前提（§4.3、§5.1、§7）**：接入新模型需要集成对应的 top-$k$ 选择器，并离线完成各 query head 重要性得分 $s_i$ 及阈值参数（$\eta, p, \epsilon$）的标定。论文默认这组静态画像可跨任务与上下文长度通用，但在高度异构的多任务混合批处理（continuous batching）中，不同请求对注意力头的敏感度差异可能无法被单一静态配置充分捕捉。
3. **低并发/短序列与流水线首层仍存在固定开销（§5.3、§5.7）**：在低并发或短上下文且显存充裕的场景下（如 RULER-8K 低并发），top-$k$ 检索本身的固定耗时使 DittoCache 吞吐略逊于全显存驻留的 FullAttn；在 PP 部署下，每个流水线阶段的首层因没有前置层提供隐状态预测窗口，其 miss 传输仍暴露在关键路径上，限制了短上下文下的并行加速比。
4. **底层硬件特性与 CPU 算力开销约束（§4.4–§4.5）**：DittoCache 的低延迟传输和无气泡同步依赖 NVIDIA GDRCopy（PCIe BAR MMIO 映射）、UVA 统一虚拟地址与 CUDA Graph，迁移至不支持 BAR 直接写、PCIe 拓扑受限或非 NVIDIA 加速器时需重构数据通道；此外，多线程 GDRCopy 并发写入与轮询机制在满载时会持续消耗可观的主机 CPU 线程资源。
5. **总延迟下界仍受限于所选 top-$k$ 检索器（§5.4）**：在 DittoCache 将管理、传输与同步压缩到微秒级后，top-$k$ 检索（如 HATA 的 122.8 / 60 $\mu$s）反而成为剩余延迟中占比最大的环节。DittoCache 自身并不加速 top-$k$ 选择计算，其绝对延迟上限仍受制于所搭配稀疏注意力检索算法的效率。

## 关联脉络

- **核心技术概念**：[[KV-Cache]]、[[Sparse-Attention]]、[[KV-Cache-Offloading]]、[[CUDA-Graph]]、[[LLM-Decoding]]
- **核心关联系统/框架**：[[SGLang]]（DittoCache 直接构建其上并支持 continuous batching、TP 与 PP）、[[RetroInfer]]、[[FreeKV]]、[[InfiniGen]]、[[HATA]]、[[FlashInfer]]、[[FlashAttention]]
- **技术脉络对比**：与 [[RetroInfer]]（CPU 侧块级 LRU 链表管理 + 分段 CUDA Graph）和 [[FreeKV]]（跨步相似度复用 + 块级摘要近似 + `cudaMemcpyAsync`）相比，DittoCache 首次通过“CPU token 级存储 + GPU head 级 QSAC 缓存”解耦粒度矛盾，并借助 [[GDRCopy]] 与 GPU 流内标志轮询打通了 offloading 下的整步 [[CUDA-Graph]] 执行；与同样利用相邻层查询预测的 [[InfiniGen]] 不同，DittoCache 仅对 QSAC 判定 miss 的头发起 token 级精准预取，避免了无缓存全量预取带来的 PCIe 带宽浪费。
