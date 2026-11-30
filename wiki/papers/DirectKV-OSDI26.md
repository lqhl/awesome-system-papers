---
type: paper
title: DirectKV：面向 NVLink-C2C 超级芯片的零拷贝 KV Cache 卸载
full_title: "No Buffer, No Bottleneck: Efficient Zero-Copy KV Cache Offloading for Long-Context LLMs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-luo.pdf]]"
source_md: "[[osdi26-luo.md]]"
tags: [kv-cache, offloading, zero-copy, kernel-fusion, nvlink-c2c]
updated: 2026-11-30
---

# DirectKV：面向 NVLink-C2C 超级芯片的零拷贝 KV Cache 卸载

> **原题**：No Buffer, No Bottleneck: Efficient Zero-Copy KV Cache Offloading for Long-Context LLMs

## 核心问题与洞察

长上下文 LLM 的 KV cache 随序列长度线性增长，128K token 的十亿参数模型可占用数百 GB，远超 HBM 容量。既有卸载方案都接受一个共同前提：**attention kernel 假定所有算子都驻留 HBM**，因此 KV 必须先被 stage 进 GPU 显存。swap 式方案（Pie、FlexGen）为此在 HBM 里分配大块 staging buffer 做异步拷贝；分布式 KV 方案（Infinite-LLM 等）本质仍是「存储与计算分离 + 先搬后算」；另一类方案把 attention 部分或全部搬到 CPU（Neo、FastDecode），则牺牲了 GPU 算力（§1）。

作者把这类设计的代价总结为双重瓶颈：**capacity**（staging buffer 白占本就稀缺的 HBM）与 **bandwidth**（同一份 KV 因 swap-in/swap-out 被搬两次，而 PCIe Gen5 只有 40–60 GB/s，对比 HBM 3–4 TB/s）。另有一个被低估的副作用：swap 式卸载引入地址随解码步变化的 `cudaMemcpyAsync`，**会强制 [[CUDA-Graph]] 更新或重新捕获**，从而吃掉 graph 执行的全部收益（§2.2.1）。

机会来自 GH200/GB200 这类 CPU–GPU 超级芯片：NVLink-C2C 提供最高 **900 GB/s 双向**（**450 GB/s 单向**）带宽，是 PCIe Gen5 的约 **7×**（§1，§2.2.2）。在此平台上零拷贝（GPU kernel 直接解引用 host-pinned 内存）在机制上更优：无 staging buffer、无显式 memcpy，且 KV 块选择的变化只改变 kernel 入参或内部地址解析，**不改变被捕获的图拓扑**，因而与 CUDA Graph 天然兼容。

但**朴素零拷贝性能极差**——这正是本文的出发点。作者用 $10240\times10240$ 的方阵乘法（A、B、C 各 400 MB）做对照（§2.3，图 2）：swap 配置在 PCIe 上只增加不到 10% 开销、在 NVLink-C2C 上约 5%；而零拷贝在 PCIe 上慢 **20× 以上**（1122 ms vs. 56 ms），在 NVLink-C2C 上仍慢 **2×**（106 ms vs. 52 ms）。省显存的效果确实存在（比 Baseline 少 50%、比 Swap 少 33%），但性能不可接受。

原因不只是带宽，还有**缓存局部性坍塌**（图 3）：Baseline/Swap 的 L2 命中率约 **77%**，零拷贝因反复从 CPU 取 B，CPU→GPU 流量升到 **22.7 GB**、L2 命中率跌到 **32.3%**（下降 58%），而 HBM→L2 流量仅 21.1 GB。也就是说，朴素零拷贝**把 $O(n^3)$ 的重复访存全部暴露在低带宽链路上**。

**核心洞察**（§2.4.1）：tiling 决定了「哪个算子被复用」，也就决定了「带宽压力落在哪一层内存」。若让 **CPU 侧的 B 块 stationary**、改为迭代 A 与 C，则 B 的 CPU→GPU 流量从 **33.5 GB 降到 0.4 GB**（$O(n^3)\to O(n^2)$），代价是 C 必须在 HBM 中反复读写（HBM 流量从 33.5 GB 变为 61.8 GB + 33.9 GB，约 2×）。由于 HBM 带宽比互联高一个数量级，这份额外流量可以被吸收：延迟从 **106 ms 降到 54 ms（49%）**，L2 命中率从 32.3% 回到 **75.1%**（图 5）。一句话概括本文立场：**把瓶颈从 CPU–GPU 互联搬回 HBM**。

## 核心设计

DirectKV 基于 CUDA 12.4 + CUTLASS + 扩展 FlashAttention-3，约 **5300 行** CUDA/C++，带 PyTorch 2.2 绑定（§7.1）。架构四组件（图 8）：

### 1. Kernel Generator / Kernel Adaptor（§4）
CUDA kernel 必须按精度与 tile 形状特化，故离线用 C++ 模板实例化预编译候选池（`template<typename T, int Dim, int N>`，prefill 与 decode 各一套），运行时 Adaptor 按 $\langle T, Dim, N\rangle$ 匹配最近的实例派发，**无运行时编译开销**。SMEM 是硬约束：GH200 的 L1/SMEM 统一池为 **256 KB**，默认只划 **α=80%** 给 SMEM，默认 **2 级流水**（缓冲需求翻倍），因此约束中带因子 3（projection 与 attention 各缓冲三个张量），由此反解可行的最大 tile 尺寸 $N$（公式 1）。

### 2. SMEM 分区与复用（§4.1）
SMEM 被逻辑划分为 projection 区（$X$、$W_k$、$W_v$ 的 tile）与 attention 区（中间 $K$、$V$、$Q$、$O$）。为缓解压力，两区**交叠复用**：$K$ 复用原属 $W$ 的缓冲、$V$ 复用 $W_v$ 的缓冲；decode 阶段 $O$ 直接从寄存器写 HBM，prefill 阶段 $O$ 复用 $W_v$ 的 SMEM。这是「在固定硬件上限下开更大 tile」的关键手段。

### 3. CPU-memory-aware GEMM（§5.1，算法 1）
两种 tiling 的对照是全文骨架：

| 策略 | stationary | CPU→GPU 流量 | HBM 流量 |
|---|---|---|---|
| NativeTiling | $C$（寄存器/SMEM） | B 反复取，$O(n^3)$，实测 33.5 GB | A、B 各 10.6 GB，写 C 0.4 GB |
| CpuAwareTiling | $B$（每个 $(k,j)$ 只取一次） | **0.4 GB** | C 累积读写 61.8 + 33.9 GB |

注意作者**按阶段选择不同的迭代方向**，这是一个容易忽略的工程判断（§5.1）：**prefill 迭代 Q**（对应 CpuAwareTiling），因为 KV 在 CPU、重载代价高，而 Q 已在 HBM 中预计算好；**decode 只迭代 (K,V)**（对应 NativeTiling），因为 query 只有一个 token、每个 KV 块只需遍历一次，避免反复读写中间输出分数。为了让不同 SM 不争抢同一 head–batch 对的 $O_i$ 写读依赖，prefill kernel 把不同 head 与 batch 分派到不同 SM，并依赖「head 数（如 8）× batch（如 32）> SM 数（GH200 为 132）」这一经验不等式保证无冲突。

### 4. Warp 级流水（§5.2）
在 Hopper 上把 CTA 内 warp 分为 producer / consumer / storer 三组，配 TMA 做异步搬运。微基准显示：数据量几乎不变的前提下，流水把 HBM 吞吐从 **0.3 TB/s 提到 1.3 TB/s（4.3×）**，延迟降 **11%**（48 ms vs. 54 ms）（图 6）。

### 5. 融合 projection 与 attention（§5.3–5.4）
传统实现里「投影 kernel 生成 K/V → 写回 CPU 更新 KV cache → attention kernel 再读回」造成冗余往返。融合后 K/V tile 留在 SMEM 直接被 attention 消费。微基准：分离式 design 的 HBM 吞吐低 **15.8%**，融合后达 **1.9 TB/s**，延迟 **85 ms → 57 ms（49%）**（图 7）。RoPE 可以逐 K tile 独立施加（只依赖位置的正余弦），因此不破坏跨 SM 并行。
- **Prefill kernel**（算法 2）：三组 warp（producer 取 HBM、consumer 算、storer 零拷贝写回 CPU），投影阶段内层按 $D$ 分块，attention 阶段按 $S/B$ 分块迭代 Q，用 streaming softmax 维护 $m,\ell,O$。
- **Decode kernel**（算法 3）：只需两组 warp（新生成的一个 KV 对由 consumer 自己写回），producer 零拷贝把 CPU 侧的 $(K_j,V_j)$ tile 拉进 SMEM，consumer 边算边流式更新 softmax；随后投影当前 token 的 $k_t,v_t$ 并 append 到 CPU 侧 cache。

### 6. KV Cache Manager（§6）
用 `cudaHostAlloc` 分配 **pinned** host 内存，GPU 通过 device-visible 指针直接访问；生成的 KV 一次写入后跨解码步复用，不重算、不重复搬运。作者明确指出**不依赖 GH200 的 UPT（统一页表）**——因为 KV 块不会被 CPU 并发修改，无需一致性，只用标准 pinned 内存即可打满 NVLink-C2C 带宽（§8.2）。这让方案能移植到非 UPT 平台。

## 关键证据

测试平台（§7.2）：**NVIDIA GH200 Grace–Hopper**，Hopper GPU + **96 GB HBM3** + LPDDR5X CPU 内存，CUDA 12.4 / PyTorch 2.3 / CUTLASS 3.0+（CuTe）；对照平台用 **H100（PCIe Gen5）** 以量化 C2C 的收益（二者 GPU 架构相同，故差异可归因于互联）。模型 Llama-3.1-8B、OPT-13B、OPT-30B；数据集 ShareGPT、Alpaca，Poisson 到达，主实验请求率至 **30 req/s**、上下文 **1k–32K**。基线：SGLang（HBM 常驻，作为性能上界）、Pie（GH200 上的 staging-buffer swap）、FlexGen（GPU/CPU/disk 三层 + 4-bit）、Neo（部分 attention 与 KV 卸载到 CPU）。

- **端到端 token 延迟（§7.3.1，图 10）**：SGLang 在模型与 KV 全放得下时最快，但 Llama-3.1-8B 之外很快 OOM（OPT-13B 在最高请求率 OOM、OPT-30B 仅在低请求率可用）。DirectKV 是所有卸载系统中最低延迟：Llama-3.1-8B 在 **30 req/s** 下把延迟从其他卸载系统的 **1.55–2.95 s 降到 0.75 s**；OPT-13B 在同负载下同样为 **0.75 s**（对照 1.55–3.95 s）并仍能支撑 30 req/s，而 SGLang 已 OOM。
- **显存占用（§7.3.2，图 11b）**：序列长度变化下的平均 GPU 显存——SGLang **92 GB**（逼近 96 GB 上限）、Pie 88 GB、Neo 86 GB、FlexGen 74 GB、DirectKV **47 GB**；平均省下 **35 GB**，即 **43%** 的降幅（摘要口径一致）。这是「无 staging buffer」最直接的证据。
- **上下文长度扩展（图 11a）**：DirectKV 在所有被支持的长度上延迟最低，平均 **1.2×** 加速；16K token 时比 Neo/Pie 快约 **1.3×**、比 FlexGen 快约 **1.7×**；**32K** 时 Neo、Pie、SGLang 全部 OOM，DirectKV 仍稳定，FlexGen 延迟大幅劣化。
- **CPU-aware 矩阵乘的贡献（§7.4.1，图 12）**：相对朴素零拷贝，CPU–GPU 传输量最多降 **50%**，推理延迟最多降 **70%**（跨 Llama-8B / OPT-13B / OPT-30B）。
- **融合 kernel 的贡献（§7.4.2，图 13）**：HBM 吞吐最高 **3.5×**，端到端延迟降低 **2.5–3.0×**。
- **互联的决定性作用（§7.4.3，图 14，512 序列长度）**：NVLink-C2C 相对 PCIe 把 attention 延迟降低最多 **4.2×**。作者据此给出定性结论：**在纯 PCIe 平台上，DirectKV 应被看作「容量扩展机制」而非性能优化**——它能消掉 staging buffer，但吞吐受互联带宽硬限。

## 隐含假设与批判性分析

1. **摘要的 1.2× 与正文的 2.5–3.0×/70% 存在口径落差**：1.2× 是与**含 SGLang** 的所有系统比的平均端到端加速（§7.3.2），而 2.5–3.0× 与 70% 都是**相对朴素零拷贝或分离 kernel** 的微基准数字（§7.4）。真正有意义的系统级对照是「vs Pie/Neo/FlexGen 在 30 req/s 下 0.75 s vs 1.55–3.95 s」，即约 **2–5×**，但摘要淡化了它。且收益很大一部分来自**基线实现较旧**（FlexGen、Neo 为 PCIe 时代设计，Pie 在 C2C 上仍走 staging buffer）。
2. **「无 buffer」是相对于 KV staging buffer 而言，而非零额外显存**：SMEM 复用与 80% 的 L1/SMEM 划分（§4.1）意味着它把成本转嫁给了 L1 cache 容量与 tile 尺寸上限；而 $O$、$m$、$\ell$ 在 prefill 阶段的反复 HBM 读写被作者以「相比 CPU–GPU 传输仍然很小」带过，未给出该部分 HBM 流量的绝对数值。当 HBM 带宽本身成为瓶颈时（例如与 MoE 权重加载竞争），这笔账可能翻过来。
3. **单机、单模型的适用范围**：整套评测在 **1 台 GH200**、3 个 8B–30B 模型上完成，没有 70B+ 模型、没有 MoE、没有多节点/TP/PP 的实测（§8.3 只做了文字论证：TP 下每卡各自持有 head 分片与本地 CPU-pinned 池；PP 下按层切分）。而「MLA 的 KV 无法 TP 切分」这一在同期工作中反复出现的约束（见 [[ECHO-OSDI26]]）恰恰会让 DirectKV 的 TP 假设失效。
4. **host 内存容量与带宽被当作免费**：所有 KV 放 pinned host DRAM，而 pinned 内存不可换出、且与 CPU 侧负载争抢；论文未报告 host 侧带宽占用与「多实例共享同一 Grace CPU」的表现，也未讨论 GB200 上两个 GPU 同时打 C2C 的争抢——而这正是标题里 GB200 的隐含场景。
5. **对 attention 结构的强假设**：融合 kernel 把 K/V 投影与 attention 合并，前提是 **MHA/GQA 式的显式 K/V 张量**。MLA（低秩压缩，只缓存 latent $C$）与线性注意力/稀疏注意力（按需 recall 部分 token）都不是「顺序扫描全部 KV」的模式，CPU-aware tiling 的 stationary-B 结构需要重写。论文完全没有提及这些主流长上下文模型结构。
6. **作者自述的边界相当坦诚**（§8.1–8.3）：DirectKV **不替代** vLLM/SGLang，只提供「KV 已在 CPU 时如何高效执行 attention」这一执行路径，调度、批处理、前缀复用、淘汰策略全部交回上层；PCIe-only 平台上吞吐收益有限；context-parallel 扩展与多级 KV 层次需要额外运行时支持；一旦访问回落到 pageable 或磁盘层，零拷贝收益消失。这些自我限定比多数系统论文更克制，也说明 DirectKV 的定位是**一个 kernel/内存协同的执行原语**，而非完整服务系统。
7. **一个未被验证的关键承诺**：§2.2.2 强调零拷贝与 CUDA Graph 天然兼容（避免 swap 式 memcpy 地址变化导致的图重捕获），这是相对 Pie 的重要机制优势，但评测中**没有 graph on/off 的消融**。考虑到同期工作已经量化出 CUDA graph 对稀疏模型有 1.5× 吞吐影响（见 [[ECHO-OSDI26]]），这个缺失使「零拷贝更适合生产服务」的论断停留在机制论证层面。

## 关联脉络

- **卸载系统谱系**：Pie（staging buffer + swap，最直接对手）、FlexGen（三层 offload + 压缩 + 线性规划放置）、Neo（非对称 GPU–CPU 流水、把部分 attention 放 CPU）、Infinite-LLM（跨数据中心编排 KV）、FastDecode（整个 attention 搬到 CPU 规避 PCIe）、HeteGen（异构并行 + 异步重叠）。DirectKV 的独特位置是「**kernel 直接消费 CPU 侧 KV，且不改变 attention 数值结果**」。
- **与同批次工作构成「offload 三类税」的完整图景**：[[ECHO-OSDI26]] 用 graph-friendly 管理器消掉**管理税**、用无损预取消掉**传输税**；DirectKV 用零拷贝消掉**缓冲税**（staging buffer 的容量与双倍搬运）。[[Strata-OSDI26]] 在分层上下文缓存层面做取舍，[[EcoServe-OSDI26]] 则主张在弱网络集群上根本不搬 KV。
- **kernel 技术族**：CPU-aware tiling 与 warp specialization + 软件流水同属 Hopper 时代的算子工程范式，可与 [[Soi-WarpSpecialization-OSDI26]]、[[MPK-OSDI26]]、[[Syncopate-OSDI26]] 对照；[[CUDA-Graph]] 兼容性是本文与 ECHO 共同强调的生产化门槛。
- **上游依赖与下游整合**：[[FlashAttention]]-3 是 kernel 骨架，CUTLASS/CuTe 提供 tile 抽象；整合路径是扩展 [[vLLM]]/[[SGLang]] 的 KV allocator 以支持 CPU-pinned 存储，从而让 [[Prefix-Caching]]、淘汰与分层 KV 管理**无需回拷 HBM** 即可受益。
- **硬件趋势**：[[CXL]] 与 NVLink-C2C 属同一族「把远端内存变成可编程容量」的方向；DirectKV 的结论（性能由**持续带宽**而非单次访问延迟决定，因为 KV tile 约 100 KB、上百 SM 并发，聚合流量达 MB 级）为判断 CXL 内存池能否承载 KV 提供了可复用的判据。
