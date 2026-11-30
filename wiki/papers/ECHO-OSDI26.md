---
type: paper
title: ECHO：原生稀疏注意力 LLM 的无损预取式 KV Cache 卸载服务系统
full_title: "ECHO: Efficient KV Cache Offloading with Lossless Prefetching for Serving Native Sparse Attention LLMs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-liu-guangda.pdf]]"
source_md: "[[osdi26-liu-guangda.md]]"
tags: [llm-serving, kv-cache, offloading, sparse-attention, cuda-graph]
updated: 2026-11-30
---

# ECHO：原生稀疏注意力 LLM 的无损预取式 KV Cache 卸载服务系统

> **原题**：ECHO: Efficient KV Cache Offloading with Lossless Prefetching for Serving Native Sparse Attention LLMs

## 核心问题与洞察

原生稀疏注意力（native sparse attention）在训练阶段就嵌入稀疏模式，因而**不损失精度**——DeepSeek-V3.2 的 DSA 用轻量 indexer（$H_{index}=64, d_{index}=128$，对比 MLA 的 $H=128, d_c=512$，$q^I/k^I$ 用 FP8）为每个 query token 算 index score，选出 top-$k$（$k=2048$）做稀疏 MLA，把注意力从 $O(L^2)$ 降到 $O(Lk)$（§2.2）。但关键反讽是：**稀疏降低了计算，却没降低 KV 体积，甚至让增长更陡**——必须额外持久保存 indexer 的 K cache（§2.4）。

量化证据（图 1）：DeepSeek-V3.2 的 MoE 参数在两种配置下都吃掉 **60% 以上** HBM，剩给 KV 的是 8×H20-96GB（AWQ）约 4.1M token、8×H200-141GB（FP8）约 5.2M token。更致命的是 **MLA 的 KV 无法按 TP 切分**，必须对 MLA 用 DP，于是单 worker 只剩 **511K / 655K** token；再扣掉 CUDA graph 元数据等开销，实测 8×H20 上 SGLang（TP8+DP8）每 DP worker 仅 **380K** token——对 100K 请求意味着 **3–4 个并发**。容量短缺又与 kernel 低效形成正反馈（图 2）：dense FlashMLA 在 batch=8 时就能跑满 64K 上下文，稀疏 kernel 因访存不连续需大得多的 batch；511K token 只够 8 个 64K 请求，利用率仅 **53%**。卸载因此不是可选项而是必需项。

两个阻碍现有卸载方案进入生产的障碍：

1. **缓存管理与 graph 执行不兼容（Challenge 1）**：graph 执行对原生稀疏模型更关键——图 3(a) 显示 CUDA graph 对 DeepSeek-V3.1（dense）带来 **1.2×** 吞吐，对 V3.2（稀疏）则是 **1.5×**。但 SGLang 的 allocator 依赖 CPU 侧动态 tensor slicing/concat，**无法被 graph 捕获**：一次 alloc+free 约 **12 µs**，ECHO 的 graph-friendly allocator 降到 **6–8 µs**（1.6–1.9×），而真正的代价不是这几十微秒，而是「整个解码路径无法纳入一张图」。piecewise graph 在此无效，因为**每一层**都会 evict/recall，图会在所有层被切断。
2. **top-$k$ 的因果依赖堵死预取（Challenge 2）**：host–GPU 带宽比 HBM 低一到两个数量级（测试床 **64 GB/s PCIe Gen5**）；而 indexer 是 $O(L^2)$、recall 只有 $O(Lk)$，两者竞争**不同硬件资源**（GPU 计算 vs PCIe），本可重叠（图 4：约 100K 上下文 + 90% 命中率时 indexer 延迟已超过 recall）。但 top-$k$ 必须等全部 score 算完，recall 只能排在 indexer 之后，PCIe 全程闲置。

**核心洞察**：把 top-$k$ 的选择语义**等价改写为 top-$p$**（阈值形式），从而允许「分数一超过阈值就立刻预取」，而阈值本身用历史 index score 的 **EMA 预测**。作者强调该预取是**无损（lossless）**的——最终仍由 guaranteed recall 补齐真正的 top-$k$，因此不像 InfiniGen（跨层相似性）或 FreeKV（跨步相似性）那样引入额外精度损失（表 1）。这是本文相对既有预取工作的核心差异化主张。

## 核心设计

ECHO 实现在 [[SGLang]] 之上，kernel 基于 DeepGEMM，元数据用 PyTorch tensor、并行更新操作用自定义 Triton kernel（§4.3）——选 Triton 而非 CUDA 是为跨后端兼容，代价是放弃部分性能。

### 1. 分层异构的 KV 池布局（§3，图 5）
每个 DP attention worker 同时维护 GPU 池与 host 池，host 池可远大于 GPU 池（实验中 host 池 **1.8M token ≈ 1000 GB** host 内存）。**indexer 的 K cache 常驻 GPU**（因为每步都要全量扫描），而 MLA KV 在 host 与 GPU 双写，GPU 池充当「被选中 token」的缓存。这个非对称布局是全文设计的物理前提。

### 2. Graph-friendly cache manager（§4）
元数据全部是 **GPU 上的定长整型 tensor**（graph 不允许变长 tensor）：`GPUTokenFree`（bitmap）、`GPUTokenPriority`、`GPUIndicesBuffer`、`GPUTokenToHost`、`HostTokenToGPU`（后两者以 ∞ 表示「不在对端」）。存储开销约 $4N_H + 13N_G$ 字节；在 $N_H=2M$、$N_G=200K$ 下约 **10 MB/层，V3.2 合计 610 MB**（§4.1）。

关键结构决策：**GPU 池按层管理、host 池按模型管理**，因为各层 token 选择不同、缓存状态会发散，无法「全层一致地 alloc/free」；代价是每层都要更新元数据。三个基本操作全部实现为**并行 in-graph 更新**（图 6）：
- **allocate**：线程并行读 bitmap，有空位的线程对全局计数器 `atomicAdd`，用返回的旧值决定谁获得槽位；随后提升新分配 token 的优先级并建立 GPU↔host 双向映射。这样避免了变长 tensor。
- **free**：先把**被稀疏 indexer 选中的槽位**优先级抬高以保护它们，再用并行 argtopk 取最低优先级槽位、并行 scatter 更新 `GPUTokenFree`/`GPUTokenToHost`，形成 LRU-like 淘汰。**淘汰时不需回写 host**——所有 token 的 KV 在生成时就已备份到 host。
- **recall**：用 `HostTokenToGPU` 并行 scatter 判定哪些选中 token 不在 GPU 池，再 free/allocate 准备槽位，转移数据。KV 传输由 **GPU kernel 通过 unified virtual memory 直接访问 host 内存**完成，无 host 侧干预，从而保留 graph 执行。

### 3. 解码期与 prefill 期的两套无损预取（§5.1–5.2）
top-$k$ 改写为 top-$p$ 需要一个「当前步第 $k$ 高分数」的估计，而该量**数值上高度可预测**：EMA $s_{t+1} = \alpha \hat{s}_t + (1-\alpha) s_t$（$\alpha=0.5$）即可准确跟踪（图 7，第 3 与第 50 层、20K ShareGPT 请求）。解码时 indexer 边算分边把超过预测阈值的 token 立即预取；图 8 显示候选 token 数多数步接近 $k=2048$。预取量用全局计数器设上界（上限与上下文长度成正比，因为 indexer 耗时也正比于上下文长度），防止预取反噬 indexer。

Prefill 天然有跨 query 块的流水：块 $i$ 的分数算完即可为块 $i$ 预取，同时块 $i+1$ 继续算。但精确 top-$k$ 会严重拖慢 indexer，故用**近似 top-$k$**：基于 radix select 但只做**一轮**粗直方图过滤——按分数最高 8 bit 映射到 256 个 bin，取最高若干 bin 得到 top-$k$ 的**子集**（保证选出量 $> k - S_{255-j}$，其中 bin $255-j$ 是阈值 bin）。阈值 bin 越小越准，所以同样用上一 chunk 末尾 token 的 EMA 预测作**分数偏移**，图 9 显示这显著压缩了阈值 bin 尺寸。

### 5. 融合 kernel 与软件流水（§5.3，图 10–11）
基于 DeepGEMM 的两级流水 indexer kernel 扩展为 **TMA / GEMM / prefetch 三级流水 + warp specialization**：解码时按 **K cache 切分**（query 向量常驻 SMEM，TMA warp 迭代加载 indexer K 块），prefetch warp 消费分数并与预测阈值比较，并分配**更多流水级**以免阻塞 indexer。Prefill 时按 **query 切分**（TMA outer loop 载 Q 块、inner loop 载 K 块，prefetch warp 边扫描边建直方图），当前 Q 块算完即查直方图预取，与下一块的 TMA/GEMM 重叠。

### 6. PD 分离下的卸载开关（§3）
ECHO 支持 PD 分离与混合执行，但**建议** PD 分离部署，且在 **prefill 实例上关闭卸载**：prefill 的选中集合是各 token 独立选择的**并集**，最坏触及全部历史 KV；且 prefill 期间「KV 写回 host」与 recall 争抢 PCIe（实测双向并不独立）。解码实例把 prefill 送来的 KV 全放 host，只 recall 真正选中的部分。

## 关键证据

测试床（§6.1）：单节点 8×**H20-96GB**，host 侧 **64 GB/s PCIe Gen5**，224 核 Xeon Platinum 8480+，1.5 TB DRAM。模型为 4-bit AWQ 量化 **DeepSeek-V3.2-Exp**（indexer 与第 0/1/2/60 层不量化以保精度，因原版 FP8 放不进 8×H20）。长上下文负载为 InfiniteBench 采样 **318 个 80K–100K token 请求**（合计约 26M 输入 token）；短上下文为 ShareGPT 100 请求。基线 vLLM v0.11.1（TP8，因不支持 DP+TP 组合）、SGLang v0.5.4（DP8 attention + TP8 MoE，与 ECHO 同构），CUDA 12.9 / PyTorch 2.8，chunked prefill 均设 2048，解码均开 CUDA graph。

- **最大吞吐（图 12a，输出固定 256 token）**：Inf 请求率下相对 SGLang **2.15×**、相对 vLLM **4.1×**，与摘要「最高 2.1×」一致。根因是有效批大小：SGLang 的 325K token GPU 池每卡仅容 3–4 个请求，DP 合计有效批约 **30**；vLLM 纯 TP 因 MLA KV 复制使 8 卡总池仅 **180K** token，有效批约 **1.5**（但 TP 降低单步延迟，吞吐未按比例崩塌）。
- **HBM 更紧张时优势扩大（图 13）**：GPU 池压到 200K token 时相对 SGLang 达 **3.10×**；压到 110K token 时达 **4.12×**。反直觉的是 ECHO 在池更小时自身还略有提升（GPU 池小 → 管理开销更低）。
- **逐任务吞吐（图 14，无限输出长度）**：Code.Debug **+27.07%**、En.QA **+7.11%**、En.MC **+2.83%**，Code.Run **−1.74%**。作者坦承任务级收益不稳：单任务请求数很少（75/160/31/42）填不满 DP worker，且输出更重尾，SGLang 的低 ITL 抵消了 ECHO 的大 batch。
- **延迟代价（§6.3，图 15，ShareGPT 混合 PD）**：TTFT 变化 ≤ **+7.9%**（来自 prefill 期间把生成 KV 备份到 host）；ITL 增加 **+2.7%–+27.8%**，轻载时最差（单步并发少、固定开销难摊薄），请求率 ≥0.3 时降到 2.7–7.7%；端到端在 0.1–0.2 req/s 时增加 **15.9–19.2%**，≥0.3 时 ≤7.2%，0.5 到 Inf 时 **<4.6%**。
- **延迟拆解（图 16）**：prefill 每层 6.82 → **7.42 ms**（+8.8%）；解码全层仅 +**2.8%**，但其中 graph replay 增加 **5.9 ms**（CPU 侧 launch 与元数据），另有约 **6.8 ms** 来自 DP worker 间 ReduceScatter 同步（并发更大引起通信抖动）。**卸载专属开销合计仅 1.15 ms = 全层解码延迟的 0.28%**（allocate 0.167 / free 0.572 / recall 0.145 / KV offload 0.261 ms）；每步平均 recall 37 token、offload 13 token（每 DP worker）。MoE 占全层延迟约 **70%**（含反量化、GEMM、AllReduce）。
- **GPU 池命中率（图 17）**：绝大多数层 **0.97–0.99**，第 12 层 0.95、第 17 层 0.88——与注意力「垂直線」模式及相邻 query 选择相似性一致。高命中率是 recall 流量小的根本原因，**也直接解释了为什么预取收益有限**。
- **预取消融（图 18–20）**：intra-query 预取在命中率 0.5/0.9 时把 indexer+recall 总延迟降低 **1.29× / 1.51×**（0.9 时 recall 几乎完全被隐藏），但 0.97 命中率下收益微弱；端到端吞吐提升**最多 4%**。inter-query prefill 预取最多只有 **1.1×**，因为 prefill 的选中集合可达「query token 数 × $k$」，且作者假设不同 query 的 top-$k$ 随机分布（现实中重叠很大，故该结果**低估**了潜力）。

## 隐含假设与批判性分析

1. **「无损」的定义边界很窄**：指「最终仍做 guaranteed recall、不改变 top-$k$ 结果」，是**模型输出无损**而非**性能无损**。但它同时**替换了 eviction 语义**——GPU 池按 `GPUTokenPriority` 做 LRU-like 淘汰并保护当前步选中的 token（§4.2）；在第 17 层命中率 0.88 时仍有 12% 的选中 KV 需从 host 拉。
2. **收益高度依赖 GPU 池命中率，而命中率高又削弱预取价值**——这是全文最强的一处内部张力。§6.4.1 报告命中率 0.97–0.99，于是 §6.4.2 的预取端到端只有 4%，作者自己承认「MoE 占 70% 解码时间」。换言之，**第 5 章（预取）在本文自己的评测里并非主要收益来源，第 4 章（graph-friendly manager）才是**，而摘要把两者并列宣传。若换到命中率更低的工作负载，预取才成为主角，但那时 PCIe 带宽又成为硬墙。
3. **单一硬件、单一互联**：所有实验都在 1 台 8×H20 + 64 GB/s PCIe Gen5 上。作者在 §7 承认 NVLink-C2C 在 Grace 上为 900 GB/s、Vera 上预期 1.8 TB/s，这会**同时**削弱 recall 代价（好）与预取的相对价值（坏），并改变 indexer/recall 的交叉点位置（图 4 的前提）。缺少多节点与 H200/B200 对照。
4. **PD 分离 + 预计算 KV 的评测口径**：§6.2 的吞吐实验用「预先算好 KV、解码实例直接加载」的方式，且明确说 **inter-query prefill 预取没有端到端消融**，因为该设置不走 prefill。这意味着最亮眼的 2.15×/4.1× 是**纯解码侧**数字，端到端（含 prefill 与 KV 传输）未验证。同时 prefill 实例被建议**关闭卸载**，把「长上下文服务」的一半问题交给了「HBM 装得下一个 128K 请求」这个假设（§3）。
5. **与 DP 负载不均的耦合**：图 12(b) 显示长尾生成会让部分 DP worker 空闲，vLLM 的纯 TP 反而免疫。ECHO 的卸载是**放大有效 batch** 的手段，也就同时放大了 DP 不均衡的暴露面；论文未给出调度侧缓解（如请求迁移），真实 trace 下可能吃掉相当部分收益。
6. **对 DSA/top-$k$ 语义的强依赖（作者自述）**：§7 明确说预取依赖 DSA indexer 的两个性质——跨步可预测的选择边界、prefill 暴露的 query 块序列。block-wise 稀疏（NSA、MoBA、InfLLM-v2）或 GQA 需改元数据粒度与 kernel，**预取框架本身不可直接迁移**，使 ECHO 更像「DSA 专用系统」，而 cache manager 才是通用基底。
7. **元数据 610 MB 的机会成本**：per-layer 元数据占 610 MB HBM，约相当于数十万 token 的 KV，恰好落在它要解决的瓶颈资源上；GPU 池压到 110K（图 13b）时其相对权重上升，论文未讨论该二阶效应。

## 关联脉络

- **卸载系统谱系（表 1）**：静态请求级（[[Strata-OSDI26|Strata]]，KV 常驻 HBM，只优化 TTFT 不提升并发）、动态 token 级非服务系统（ArkVale、InfiniGen、FreeKV、CLO——不支持 continuous batching 与多卡）、SparseServe（支持动态卸载但不支持 graph）。ECHO 的位置是「动态 token 级 + 完整服务系统 + graph 可捕获」。
- **预取路线对比**：InfiniGen（跨层相似性）、FreeKV（跨步相似性）、CLO 都以**近似**换取预取能力，从而引入精度损失；ECHO 用 top-$p$ 改写 + EMA 阈值做到**不近似选择结果**，这是最锋利的方法论区别。
- **算子优化**：依赖 [[CUDA-Graph]] 消除解码期 launch 开销（对稀疏模型 1.5×），并复用 warp specialization + 软件流水（与 [[Soi-WarpSpecialization-OSDI26]]、[[MPK-OSDI26]]、[[Syncopate-OSDI26]] 同族）把预取藏进 indexer。
- **同批次互补工作**：[[DirectKV-OSDI26]] 用零拷贝消除 offload 的**中间缓冲**税，ECHO 用 graph 化消除**管理**税、用预取消除**传输**税——两者共同刻画了「KV offload 的三类税」。[[Strata-OSDI26]] 走分层上下文缓存，[[EcoServe-OSDI26]] 论证弱网络集群上根本不该搬 KV。
- **底层依赖**：[[KV-Cache]]、[[GPU-Memory-Management]] 的分配器语义、[[Sparse-Attention]] 与 [[Long-Context-Inference]]；[[MoE]] 参数占用是容量瓶颈的另一半成因。
