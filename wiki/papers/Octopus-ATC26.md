---
type: paper
title: Octopus：面向稀疏 KVCache 检索的多 SSD 并行卸载系统
full_title: "Octopus: Unlocking SSD Parallelism for Sparse KVCache Retrieval"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857061.pdf]]"
source_md: "[[3828523.3857061.md]]"
tags: [llm-inference, kv-cache, kv-offloading, ssd-parallelism, sparse-attention]
updated: 2026-11-29
---

# Octopus：面向稀疏 KVCache 检索的多 SSD 并行卸载系统

> **原题**：Octopus: Unlocking SSD Parallelism for Sparse KVCache Retrieval

## 核心问题与洞察

随着长上下文（128K–512K+）与深层模型普及，LLM 推理中的 KVCache 规模按 $O(L \times S \times d)$ 膨胀（例如 GPT-3 326 GB 模型在 512K 序列下可达 2.25 TB，§2.1 表 1），并在 Cache-Augmented Generation（CAG）、文档/视频重复问答及多轮 Agent 交互等场景中呈现出跨请求持久化特征（§1、§2.1 图 2）。由于 GPU HBM 与 CPU DRAM 容量受限且成本高昂，将海量持久化 KVCache 卸载至多块 NVMe SSD 成为必然路径；然而相比 DRAM–GPU 间的 PCIe×16 链路，单块 NVMe SSD 通常仅经 PCIe×4 连接，带宽受限，导致朴素分页卸载严重受限于 I/O 带宽（§2.2）。即便引入稀疏注意力（Sparse Attention）在解码时仅检索部分关键 token（§2.3 图 3），也只是缩减单步传输量而非提升有效 I/O 吞吐，SSD 带宽依然卡在推理关键路径上。

作者通过对真实负载的深度剖析，提出核心洞察与四项系统挑战（§3）：

1. **KVCache 共激活现象（KVCache Co-Activation，§3.1 图 4）**：稀疏激活并非随机分布，而是具有强相关性与稳定性——激活某个 KV 条目时，往往伴随着一组固定且反复共同出现的其他 KV 条目。同一共激活组内的 KV 条目在注意力计算前彼此独立，天然具备并发读取的 I/O 并行性，恰好可以映射到多块独立 PCIe 通道的 NVMe SSD 上聚合带宽。
2. **四大落地挑战（§3.2 图 5）**：
   - **建模（Modeling）**：共激活结构存在高度重叠，部分条目可参与超过 20 组共激活（图 5a），需要有选择地复制以解耦依赖，但完全图最优划分属于 NP-hard 问题；
   - **放置（Placement）**：既要将同簇条目均匀条带化到多块 SSD 上，又要能在不先把全量条目读入 DRAM 的前提下完成在线筛选；
   - **检索（Retrieval）**：多副本引入多条可行读取路径，静态或失衡路由会制造慢盘瓶颈（图 5b），而复杂调度又会增加每步解码开销；
   - **更新（Update）**：解码不断产生新 KV 条目，基于簇大小（`Min-Size`）或嵌入相似度（`Min-Diff`）的朴素更新会迅速破坏共激活概率（图 5c），DRAM 缓存策略也需随访问分布演化。

## 核心设计

Octopus 将存储粒度按模型层独立处理（每个 KV 条目对应单层中一个 token 的 K/V 张量），采用**离线建模放置 + 在线检索更新**两阶段架构（§4 图 6）：

1. **离线相关性感知聚类与选择性复制（§5.1、图 7、算法 1）**：
   - **共激活统计与图抽象**：对持久化前缀利用其自身续写生成（额外解码前缀长度的 5%，§8.2）作为无任务依赖的代理探针，统计成对共激活频次 $f(e_i, e_j)$，计算共激活概率 $P(e_i, e_j) = \frac{f(e_i, e_j)}{f(e_i, e_j) + f(e_i, \neg e_j) + f(\neg e_i, e_j)}$，并定义距离 $d(e_i, e_j) := 1 - P(e_i, e_j)$ 构建完全加权图。
   - **中心点选择与簇扩张**：在半径阈值 $\tau$ 内计算各条目的共激活密度 $\rho(e_i) = |\{e_j \mid j \neq i, d(e_i, e_j) \le \tau\}|$ 并降序选出中心点（medoid）$m_i$；随后按与 $m_i$ 距离升序扫描半径 $\tau$ 内的候选条目 $c_j$，若其到当前簇的平均距离 $\frac{\sum_{e_k \in C_i} d(c_j, e_k)}{|C_i|} \le \tau$ 则纳入簇中。由于候选队列不排除已被其他簇覆盖的条目，跨簇高频共激活条目会自然产生**可控的选择性复制**，避免为兼顾不同共激活分支而引入读放大。

2. **面向卸载的 DRAM–SSD 两级分层布局（§5.2、图 8）**：
   - **Tier 1（DRAM）**：常驻三类数据：（1）各簇 **medoid** 及其 SSD 路由表，作为轻量级内存索引直接与当前 query 计算相关性；（2）**局部窗口**条目（如最近 256 个 tokens 的滑动缓冲区），保障上下文连续性；（3）**热点簇**，按性价比得分 $S(C_i) = f_i \cdot \frac{T_{\mathrm{base}} + s_i \cdot T_{\mathrm{transfer}}}{s_i}$ 降序缓存（兼顾激活频次 $f_i$、簇大小 $s_i$ 与 SSD 寻址开销 $T_{\mathrm{base}}$）。
   - **Tier 2（SSD）**：以簇为单元执行全局轮询放置（round-robin），维护全局指针 $p_{\mathrm{global}}$，簇 $C_i$ 从 $\mathrm{id}_i = p_{\mathrm{global}} \bmod N_{\mathrm{SSD}}$ 开始依次跨盘环绕写入，并更新 $p_{\mathrm{global}} \gets p_{\mathrm{global}} + |C_i|$，使任意簇的读取均可并发打满多盘带宽。

3. **在线负载均衡检索调度（§6.1、图 9）**：
   - **去重与过滤**：先对当步激活簇求并集并剔除 DRAM 中已命中的条目，得到净 I/O 集合 $\mathcal{E}_{\mathrm{I/O}} = (\bigcup_{C_i \in C_{\mathrm{activated}}} C_i) \setminus \mathcal{E}_{\mathrm{DRAM}}$，消除多副本重复读取。
   - **副本度升序分桶**：按副本数量（所在 SSD 盘数）升序排列 $\mathcal{E}_{\mathrm{I/O}}$ 中的条目：无副本条目直接入对应 SSD 桶；多副本条目则路由至当前待读负载最小的 SSD 桶，避免局部热点。随后从各 SSD 桶头部提取条目聚合为单次批量系统调用（基于 Linux `io_uring`）提交内核，减少用户态/内核态切换。

4. **簇对齐的在线自适应与流水线预取（§6.2–§6.3、图 10）**：
   - **在线簇维护**：新生成的 KV 条目在 DRAM 的 $W$ 步局部窗口期内持续统计与各簇 medoid 的共激活距离 $d(e_{\mathrm{new}}, C_i) = 1 - \frac{f(e_{\mathrm{new}}, m_i)}{W}$；若小于 $\tau$ 则追加至对应簇（支持落入多个符合阈值的簇）并写入该簇轮询序列的下一块 SSD；暂未归簇的条目置于小容量 DRAM FIFO 缓冲区继续观察，仅当缓冲区满被逐出时强制归入最近簇。
   - **动态缓存替换与跨层流水线**：DRAM 热点簇激活时频次 $f_i$ 加 1、未激活则减 1，由基于 $S(C_i)$ 的最小堆维护淘汰（§6.2）。解码时利用相邻层嵌入相似性，在 GPU 计算第 $L$ 层注意力的同时，CPU 并行完成第 $L+1$ 层的簇预测、`io_uring` 异步读取至锁页内存（pinned memory，经 NVMe DMA 零拷贝），并通过独立 CUDA stream 流式传回 GPU HBM（§6.3、§7）。

## 关键证据

作者基于 HuggingFace Transformers 与自研 C++ `io_uring` I/O 后端实现 Octopus（§7），在配备 Intel Xeon Gold 6530 CPU、8× NVIDIA H20（96 GB HBM）、1 TB DDR5 DRAM 以及最多 8 块 NVMe SSD（高端 Samsung PM9A3 与低端 Intel Optane 900P）的平台上，针对 Qwen3-S（14B）、Qwen3-M（32B）、Llama3.1（70B）、GPT-OSS（120B）及 Qwen3-L-MoE（235B）五款 GQA 模型与 WikiText、LongBench、InfiniteBench、SCBench 四类长上下文数据集（10% 稀疏度）展开评测（§8.1 表 2–3）：

- **端到端吞吐、带宽与质量（§8.2、图 11、表 4）**：
  - 在 128K 可复用前缀 + 512-token 查询、平均到达间隔 10 s 的负载下，Octopus 平均服务吞吐达 **11.24 tokens/s**，分别超越 InfLLM、PQCache 与同检索集下的 RAID0 条带化 **1.42×**、**1.23×** 与 **1.22×**；有效 SSD 带宽利用率分别超出三者 **2.67×**、**1.50×** 与 **1.25×**（平均簇大小 80.7 个条目）。
  - 在 8 块 SSD 扩展配置下，Octopus 聚合读取带宽最高达到 **37.67 GB/s**（§1），接近 GPU HBM 与 CPU DRAM 间的传输带宽水平；同时与 RAID0 检索完全相同的 KV 子集，保持了优于 InfLLM 与 PQCache 的下游任务质量。
  - 128K 前缀的离线画像与建模总耗时在五款模型上为 430.2 s 至 923.8 s，平均 **12.15 分钟**（表 4），可在后续多轮请求中摊销。
- **核心组件消融（§8.3、图 12–15、表 5–7）**：
  - **离线聚类与复制（图 12）**：相比仅考虑 medoid 半径的 `Medoid Only` 与禁止副本的 `No Replica`，分别降低 I/O 延迟 **1.33×** 与 **1.14×**；在 Qwen3-M 128K LongBench 上，选择性复制仅增加 **13%**（4.1 GB）SSD 存储开销。
  - **多 SSD 放置与负载均衡（图 13）**：相比 `No Cluster (RAID0)` 与单盘起点的 `No Balance`，I/O 延迟分别降低 **2.63×** 与 **3.17×**；单步检索最繁忙 SSD 相对均值的超额负载（mean / P99）从 RAID0 的 4.41% / 8.93% 降至 **0.09% / 0.19%**。
  - **DRAM 索引与检索调度（表 5、图 14、表 6）**：medoid 索引在 128K–1M 上下文将选择延迟加速 **6.9×–12.2×**（1M 时仅耗 0.999 ms 与 0.412 GB DRAM）；联合去重与副本均衡调度比静态/无均衡/无去重基线平均降低 **2.57×** 延迟与 **1.24×** I/O 量，128K 负载下 P99 检索延迟由 25.74 ms 降至 **23.09 ms**，P99 TPOT 由 1039.04 ms 降至 **942.45 ms**。
  - **在线更新与缓存（表 7、图 15）**：32 步解码内簇内平均归一化距离维持在 **1.001–1.012**，较 `Min-Size` 与 `Min-Diff` 分别优化 **8.0×** 与 **2.3×**，且低于 **0.5%** 的新条目触发 FIFO 强制驱逐；性价比缓存策略相比 LRU 平均提升命中率 **74%**、降低单层延迟 **13.6%**。
- **敏感性与工作负载泛化（§8.4、图 16–19、表 8）**：在 PM9A3 与 Optane 900P 两种异构 SSD、1–8 盘扩展、不同批大小与跨数据集 $\tau$ 迁移下均保持稳定领先；相比相同 DRAM 预算下仅缓存离线静态高频条目的 `Static-DRAM`，DRAM 命中率提升 14.8–17.2 个百分点，吞吐提升 **1.35×–1.43×**（表 8）。

## 隐含假设与批判性分析

- **强依赖高复用长前缀以摊销离线构图开销**：离线阶段需先对长前缀额外解码 5% 长度再构建完全图聚类，128K 场景下五款模型平均耗时 12.15 分钟（Llama3.1-70B 达 923.8 s，表 4）。尽管 §9 提出了与首请求解码并行重叠的工程设想，但评测并未验证该在线重叠路径；对于单次长文分析或前缀复用率极低的负载，离线构建成本难以回收。
- **面向高吞吐 CAG 场景，尾部单 token 延迟仍偏高**：作者在 §8.1 明确声明在 SSD 卸载场景下优先优化 I/O 效率与吞吐而非严格单 token 延迟 SLO。表 6 显示在 128K 负载下 Qwen3-M 的 P99 TPOT 仍高达 **942.45 ms**（约每秒 1 个 token 的尾部间隔），说明多盘并行虽大幅拉高平均吞吐，但 SSD 路径本身仍难以满足交互式强实时对话的严格 TPOT SLO。
- **跨层预取与逐层独立建模的适用边界**：§6.3 依赖“相邻层隐藏状态相似度”用第 $L$ 层 embedding 预测第 $L+1$ 层的激活簇，然而论文未单独汇报跨层预测准确率与误预测惩罚，在注意力分布发生剧烈层间跳变的特定层或新型注意力结构（如 MLA）上的稳定性有待检验；同时每层独立维护 medoid 与调度在超深模型（如 94 层的 Qwen3-L-MoE）下也会带来线性增长的管理开销。
- **实验基线隔离性强但缺乏完整服务引擎端到端对标**：§9 解释选用 InfLLM、PQCache 与 RAID0 旨在隔离存储组织与并行调度的净收益，未在同等硬件上与集成了 SSD 卸载的生产级推理引擎（如 [[vLLM]] / [[SGLang]] + [[LMCache]] 或 [[IMPRESS-FAST25]]、[[SolidAttention-FAST26]]）直接对比端到端调度、批处理与内存管理开销。

## 关联脉络

- **多级 KVCache 卸载与 SSD 存储优化**：与面向单盘优化的 [[SolidAttention-FAST26]]（交错布局与投机预取）、面向云端分层前缀存储的 [[IMPRESS-FAST25]]、[[CachedAttention-ATC24]] 以及系统级 KV 卸载层 [[LMCache]]、[[FlexGen-ICML23]] 相比，Octopus 补足了“多 NVMe SSD 聚合并行 I/O”这一关键维度，并与 [[vLLM]]、[[SGLang]] 等服务框架形成正交互补（§9–§10）。
- **稀疏注意力与语义聚类组织**：[[Quest-arXiv24]]、[[RetrievalAttention-arXiv24]]、[[InfLLM-NeurIPS24]]、[[ClusterKV-arXiv24]] 与 [[PQCache-SIGMOD25]] 主要依据向量相似度或启发式分块筛选重要 KV 条目；Octopus 则首次将**历史共激活概率**作为图聚类与多盘条带化布局的一等指标，将算法层稀疏性转化为实打实的多盘硬件并行带宽（§3.1、§10）。
