---
type: paper
title: Mosaic：面向长上下文解码的 CPU–GPU 协同块稀疏注意力系统
full_title: "Mosaic: Efficient CPU–GPU Coordinated Block-Sparse Attention for Long-Context Decoding"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857033.pdf]]"
source_md: "[[3828523.3857033.md]]"
tags: [llm-serving, sparse-attention, kv-cache-offloading, cpu-gpu-coordination, long-context]
updated: 2026-11-29
---

# Mosaic：面向长上下文解码的 CPU–GPU 协同块稀疏注意力系统

> **原题**：Mosaic: Efficient CPU–GPU Coordinated Block-Sparse Attention for Long-Context Decoding

## 核心问题与洞察

在长上下文 LLM 推理服务中，受限于 KV cache 显存占用以及 Prefill–Decode 分离架构下由 Prefill 节点向 Decode 节点主机内存传输上下文 KV 的实践，大量历史 KV cache 常驻于 CPU 内存，仅有少量初始 sink token（如前 64 个 token）、局部窗口（如最近 256 个 token）及新生成 token 的 KV 驻留 GPU 显存（§1–§2.2）。尽管块稀疏注意力（[[Block-Sparse-Attention]]）在每步解码仅检索少量关键 KV 块，但现有的两类 CPU 常驻 KV 执行架构均面临显著的异构资源低效问题（§2.2–§2.3，图 1–2）：

1. **GPU 中心化执行（GPU-Centralized Execution）**：在 GPU 上保存块级元数据并计算相关性得分，再通过 Unified Virtual Addressing（UVA）经 PCIe 按需拉取选中的 CPU 常驻 KV 块。每步解码都需要跨 PCIe 搬运 KV 数据，使推理受限于 PCIe 带宽并额外消耗 GPU 元数据显存。
2. **CPU–GPU 分区执行（CPU–GPU Partitioned Execution）**：由 GPU 对 GPU 常驻 KV 执行稠密注意力，同时由 CPU 对 CPU 常驻 KV 执行 top-$k$ 块选择与稀疏注意力计算，最后仅将注意力输出传回 GPU 合并（如 [[KTransformers]]、[[RetrievalAttention]]）。该设计减少了 PCIe 传输，却把 CPU 侧稀疏分支直接置于解码关键路径上。作者对 [[Quest]] 的实测表明（图 2a–b），即使在最小配置下 GPU 空闲比例仍高于 60%，随上下文长度与 batch size 增大更可接近 90%。简单压低全局 KV 预算虽能降延迟，但会重创生成质量（如预算从 15% 降至 2% 时，MK3 准确率由约 97% 暴跌至不足 29%，图 2c）；同时，top-$k$ 选择本身在 block size=8、5% 预算下占据 CPU 侧稀疏分支 57% 的时间（图 2d）。

**核心洞察**（§3）：
1. **KV 预算分配应面向“输出贡献”而非“注意力分数”（§3.1，图 3–4）**：由于 attention sink 现象，初始 token 往往占据极高的注意力分数（图 3c），但其 Value 向量范数很小；深层中其他 token 虽然注意力分数偏低，却具有大得多的 Value 范数（图 3b）。即使保留 95% 的注意力总分，仍有 25% 的注意力头出现超过 20% 的相对输出误差（图 3a）。同时，不同头的输出幅度 $\|o_h\|_2$ 差异显著（图 4），且层内 $\log \|o_h\|_2$ 与经过输出投影 $W_O$ 后的贡献 $\log \|o_h W_h\|_2$ 的回归 $R^2$ 均值达 94.2%（加入 $\log \|W_h\|$ 仅增至 96.7%），因此可用投影前头输出范数作为相对贡献的轻量代理，避免对低贡献头过度分配预算。
2. **头分化与选择粒度–预算耦合（§3.2，图 5）**：在给定输出偏差阈值下，一类头（**streaming heads**）在各块大小下仅需极小且几乎恒定的预算，仅靠 GPU 常驻 KV 即可满足精度要求，完全无需 CPU 侧 top-$k$ 检索；另一类头（**retrieval heads**）所需预算随逻辑块大小 $blk$ 呈系统性增长，且在 $( \log_2(blk), bgt )$ 空间近似线性耦合，因此可按头联合优化检索粒度与预算。
3. **CPU 与 GPU 执行稀疏任务的延迟差距有限（§3.3）**：CPU 常驻 KV 的稀疏注意力受限于数据搬运而非计算。由于稀疏化同比例缩减了 KV 字节数与 FLOPs，GPU 路径并未显著提升相对于 PCIe 传输的有效计算强度。以 Llama-3.1-8B-Instruct（32K 上下文、5% 预算）为例，每层访问约 1.6K token（约 6.4 MB，32 层共 204.8 MB）：经 32 GB/s PCIe 传输至 GPU 需约 6.4 ms，而 CPU 本地 100 GB/s 内存带宽读取仅需约 2 ms。因此不应将稀疏任务静态绑定于单一设备，而应跨 CPU 与 GPU 协同调度与重叠执行。

## 核心设计

Mosaic 由三部分组成（§4，图 6），底层包含约 2K 行 Python 与 3K 行 C++/CUDA 代码（§7）：

1. **轻量级头属性预测器（Head-Property Predictor，§5.2）**：
   - 将每个检索头 $h$ 的粒度–预算耦合关系建模为线性模型（式 3）：
     $$bgt_h(blk) = bgt_{h,0} + k_h \cdot \log_2(blk)$$
   - **输出贡献感知的离线标注（式 4）**：在 $blk \in \{1, 16, 32, 64, 128\}$ 上搜索满足层内最大范数归一化偏差约束的最小预算：
     $$\frac{\|o_h(bgt, blk) - o_h\|_2}{\max_{h'=1}^H \|o_{h'}\|_2} \le \tau$$
     共享分母 $\max_{h'} \|o_{h'}\|_2$ 使高贡献头获得更强保护，低贡献头可容忍更高相对误差从而大幅削减预算。仅靠 GPU 常驻 KV 即满足 $\tau$ 的头标记为 streaming head（$s_h=1$），其余为 retrieval head（$s_h=0$）。
   - **在线预测模型**：提取 41 维特征向量（涵盖结构特征、KV 分布特征、QK 交互特征、注意力贡献特征、查询动态特征与预算估计特征，表 1），其中 CPU 常驻 KV 的统计量在 prefill 阶段预先计算并缓存，解码期仅结合查询状态与 GPU 常驻 KV 更新特征。预测器为共享主干的前馈神经网络（仅 0.112M 参数），联合输出 $(bgt_{h,0}, k_h, s_h)$。
2. **面向 GQA 的在线粒度与预算选择器（Granularity–Budget Selector，§5.3）**：
   - 将 MHA 统一为组大小 $G=1$ 的 GQA 特例。对于包含至少一个 retrieval head 的 GQA 组，组内共享统一逻辑块大小 $blk$，各头独立分配预算 $bgt_h(blk)$。
   - 建立组级访存开销模型（式 5），以 per-head 预算之和作为选定 KV 并集的上界：
     $$T(blk) = 2 \times \frac{L_{\mathrm{cpu}}}{blk} + 2 \times L_{\mathrm{cpu}} \cdot \sum_{h=1}^G bgt_h(blk)$$
     其中首项对应 Quest 风格的 block min/max 元数据访问，次项对应 K/V 数据访问。系统枚举 $blk \in \{16, 32, 64, 128\}$ 选择使 $T(blk)$ 最小的 $blk^*$ 并据此计算各检索头预算。
3. **基于优先级的 CPU–GPU 动态调度器（Priority-Based Dynamic Scheduler，§6–§7）**：
   - 以每个检索 GQA 组为调度任务单元（全为 streaming head 的组直接跳过），在解码 batch 粒度生成任务并按估算访存成本 $T(blk)$ 降序放入共享优先级队列——大开销任务优先发射，小开销任务动态填充执行空隙。
   - **异构并行实现（§7）**：CPU 工作线程（基于 FBGEMM BF16、AVX2 向量化与 OpenMP 并行）与 GPU 调度核心（每卡专用 1 个 CPU 核负责调度，利用多 CUDA stream、定制 FlashDecoding 与 top-$k$ 内核并通过 UVA 直读 CPU 内存）从同一优先级队列原子领取任务；多卡场景下所有 GPU 共享同一优先级队列，避免静态绑定导致的负载失衡。CPU/GPU 侧稀疏输出最后与 GPU 侧稠密输出融合生成最终注意力输出（图 6 步骤 ④）。

## 关键证据

作者在四套不同 CPU–GPU 与 PCIe 平衡的硬件平台（P1–P4，表 2；默认实验使用 P1 单张 A100 80GB + 24 核 CPU，其中 20 核用于稀疏注意力）上，使用 Qwen2.5-7B-Instruct、Llama-3.1-8B-Instruct 及 110B MoE 模型 GLM-4.5-Air（4× A100 专家并行）评估 Mosaic（§8）：

- **长上下文生成质量（§8.2，表 3–5）**：
  - 在 L-Eval（13 项开放式任务，表 3）与 LongBench（14 项 >8K 非重叠任务，表 4）上，Mosaic 平均分在 4 组模型–基准测试中达到 FULL 注意力的 99.6%（L-Eval 仅落后 0.24/0.26，LongBench 分别为 -0.13 与 +0.02），显著高于 StreamingLLM（约 72%）与 MagicPIG（约 98%），且与最高质量固定配置 Quest(16, 0.05) 仅差 0.03。
  - 在 RULER（8K–128K，13 项任务，表 5）上，Mosaic 在 Qwen2.5-7B 与 Llama-3.1-8B 上的平均准确率分别为 72.53（vs FULL 74.07）与 85.03（vs FULL 85.81），略高于 Quest(16, 0.05)（72.41 与 84.55），而 MagicPIG 在 Qwen2.5-7B 上因 Q/K 异常值影响骤降至 49.78（FULL 的 67.2%）。
- **解码效率与 GPU 空闲缩减（§8.2，图 7–9，表 6）**：
  - 相比最佳质量固定配置 Quest(16, 0.05)，Mosaic 在 Llama-3.1-8B 上实现 **2.5×–3.7×** TPOT 加速，在 Qwen2.5-7B 上实现 **1.9×–3.4×** TPOT 加速（如 BSZ=4 时随序列从 32K 增至 128K，加速比从 1.9× 升至 3.4×），且比最快的 Quest(32, 0.02) 更快、比 MagicPIG 快 **1.9×–3.1×**。
  - 在混合长度 batch 负载下（图 9），Llama 上的中位 TPOT 加速比在均匀采样 $[16K, 64K]$ 与 $[32K, 128K]$ 上分别约达 2.3× 与 2.6×。
  - 单层平均 GPU 空闲时间大幅下降（表 6）：在 `(BSZ=4, 32K)` 下，Qwen 的空闲时间由 2.33 ms（70.65%）降至 0.78 ms（45.78%），Llama 由 4.06 ms（85.83%）降至 1.00 ms（52.16%）；在 `(4, 128K)` 下空闲时间分别由 8.24 ms 与 11.61 ms 降至 2.07 ms 与 3.12 ms。
- **跨硬件平台与多卡大模型泛化（§8.3，表 7，图 10）**：
  - 在 CPU 有效带宽占优（P1/P2）与 PCIe GPU 路径占优（P3/P4）的四种平台上（表 7），Mosaic 相比纯 CPU 与纯 GPU 中的较快者均取得 **1.48×–1.71×** 加速（接近理想负载均衡理论上限 1.65×–1.95×）。
  - 在 4× A100 部署 110B MoE 模型 GLM-4.5-Air 时（图 10），Mosaic 在 128K RULER 保持 80.18 准确率（FULL 为 81.27），并在 8K–128K 实现 **1.7×–3.3×** TPOT 加速。
- **消融实验（§8.4，图 11–12，表 8）**：
  - **预算标准**：相比仅按单头自身相对偏差 10% 分配的 `Output(10%)`，引入头贡献感知将 Llama（32K, BSZ=4）的 TPOT 从 54.60 ms 进一步降至 32.28 ms（图 11a）；增加 streaming head 跳过将 TPOT 从 38 ms 降至 32 ms（图 11b）。
  - **动态优先级调度**：在混合长度负载下（表 8），Mosaic TPOT（145.20 / 192.72 ms）显著优于静态长度分配（170.32 / 237.28 ms）、均匀分配（193.52 / 274.16 ms）与无并行方案（218.56 / 312.08 ms）。
  - **预测器精度与开销**：仅在 LongBench V2 离线训练后直接迁移至其余基准测试，预测器在 Llama/Qwen 上对 $bgt_{h,0}$ 的 $R^2$ 达 0.797/0.824、对 $k_h$ 达 0.663/0.557，streaming head 分类 F1 达 0.945/0.921；在线预测仅占解码延迟 1.9%–8.2%（随 batch 与序列增大进一步摊薄，图 12a）；误差阈值 $\tau = 0.10$ 取得最佳精度–延迟折中（图 12b）。

## 隐含假设与批判性分析

- **离线特征标注成本与任务分布泛化边界**：尽管 0.112M 预测器本身训练仅需 2–4 分钟，但为每款新模型生成离线输出偏差标签需约 8 小时（§7），且预填期需额外统计并缓存 CPU 常驻 KV 的范数与分布特征。此外，对于需要全局极高召回的极少数任务（如论文提及的 SciQA、HotQA、NewsSum、LCC，表 3–4），动态稀疏配置仍可能带来 1–2 个百分点的质量回退。
- **极长上下文下 PCIe/CPU 带宽饱和仍会暴露异构停顿**：在 128K 长度下，尽管绝对空闲时间大幅削减，GPU 空闲占比仍回升至 73.14%–75.45%（表 6），表明当总访问 KV 量压满 CPU 内存通道与 PCIe 链路时，单纯依靠任务级重叠已接近物理带宽上限。
- **模型原生稀疏注意力的适用范围限制**：正如作者在 §10 指出，对于自带原生稀疏索引器（如 MLA/原生 token-level indexer）的模型架构，Mosaic 当前的输出感知预算与块粒度选择并不直接适用（仅跨设备任务调度机制保持通用），其主要收益集中在推理期引入块稀疏注意力的全注意力模型及混合注意力架构中的全注意力层。
- **GQA 并集上界估计的保守性**：粒度选择器以各检索头预算之和 $\sum_{h=1}^G bgt_h(blk)$ 近似估计组内选定 KV 并集（式 5），当组内头高度重叠时可能高估数据访问量并影响 $blk^*$ 与优先级排序的精确性。

## 关联脉络

- **核心技术与机制**：[[Block-Sparse-Attention]]、[[KV-Cache]]、[[KV-Cache-Offloading]]、[[CPU-GPU-Coordination]]、[[GQA]]。
- **直接对比与前驱工作**：[[Quest]]（块级 min/max 元数据检索基线）、[[StreamingLLM]]（attention sink + 局部滑动窗口）、[[MagicPIG]]（基于 LSH 采样的 CPU–GPU 异构稀疏注意力）、[[InfLLM]]、[[RetrievalAttention]]、[[KTransformers]]。
- **相关系统级异构与 KV 管理研究**：[[Neo-MLSys25]]（请求/子批粒度的 CPU–GPU 解码卸载协同）、[[MoE-Lightning]]、[[TwinPilots]]、[[LMCache]] 与 [[Mooncake-FAST25]]（Prefill–Decode 分离与主机侧 KV 缓存生态）。
