---
type: paper
title: JetFire：面向长上下文 LLM 推理的混合内存近似—修正注意力后端
full_title: "JetFire: Approximate-then-Correct Attention on Hybrid Memory for Long-Context LLM Inference"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857090.pdf]]"
source_md: "[[3828523.3857090.md]]"
tags: [llm-serving, long-context, kv-cache, quantization, heterogeneous-memory, vllm]
updated: 2026-11-29
---

# JetFire：面向长上下文 LLM 推理的混合内存近似—修正注意力后端

> **原题**：JetFire: Approximate-then-Correct Attention on Hybrid Memory for Long-Context LLM Inference

## 核心问题与洞察

随着长上下文 LLM 应用的普及，KV Cache 随序列长度 $S$ 与批大小 $B$ 线性膨胀，很快超越模型权重成为 GPU HBM 的主要占用项（§1、图 1）。例如在 2×H100-PCIe 80GB 上，即便批大小为 1，Llama-3.3-70B 的 BF16 KV Cache 也在约 52.9k tokens 处耗尽显存，仅能覆盖其 128k 上下文窗口的 41%（§2.1、§7.4）。同时，Decode 阶段的算术强度为 $I_{\mathrm{dec}} = 2g/b$（其中 $g = H_q/H_{\mathrm{kv}}$ 为 GQA 分组大小，$b$ 为单元素字节数），与序列长度和批大小无关，导致 Decode 成为严格受限于访存带宽的阶段（§2.1、式 1）。

现有应对 HBM 预算受限的长上下文推理方案通常陷入「精度—延迟」两难（§1、§2.2、表 1、图 2）：
1. **GPU-only 量化（如 TurboQuant、BitDecoding）**：将全序列以低比特保留在 HBM 中，低比特下检索精度显著退化（如 Qwen3-30B 上 BitDecoding-2bit 与 TurboQuant-K3V3 的 NIAH 分数分别跌至 17.3% 与 66.2%，§7.2.1）。
2. **GPU-only Token 选择（如 SnapKV、Quest、H2O）**：只保留高权重子集并丢弃其余 token，一旦关键信息未被选中或被一次性驱逐即不可恢复（如 Quest-256 在 Llama-3.1-8B 128k NIAH 仅得 81.8%，§2.2.1）。
3. **Host 卸载（存储卸载如 InfiniGen/LMCache，计算卸载如 NEO/FastDecode）**：将全精度 KV 置于主机 DRAM，但把慢速 PCIe（约 64 GB/s）或主机内存带宽置于 Decode 关键路径上；如 NEO 在 Llama-3.1-8B 上的 CPU 注意力耗时占比从 4k 时的 32% 攀升至 128k 时的 79%（§2.2.2、图 2c）。

**核心洞察（§1、§2.3）**：现有方案大多用单一 KV 表示同时承担「定位主导注意力的少数关键 token」与「基于这些 token 计算精确输出」两项任务，但二者对精度的需求存在本质不对称。由于 Softmax 的指数归一化将绝大部分注意力质量集中在极少数 token 上，**即使深度量化的低比特 KV Cache 已无法准确重构输出，仍足以可靠地对主导 token 进行排序定位**。

基于此，JetFire 提出 **Approximate-then-Correct（ATC）** 异构精度注意力机制，将两项职责解耦到混合内存的两个 KV 副本上：GPU HBM 保存全序列的紧凑低精度副本，Host DRAM 保存全精度副本，既不丢弃任何 token，又将高精度修正限制在可与 GPU 计算重叠的少量关键 token 上。

## 核心设计

JetFire 作为可插拔的 Decode 注意力后端集成至 vLLM（§3、§5–§6），由算法层的 ATC 注意力、系统层的双分页 KV 池，以及执行层的三级流水重叠与瞬态显存控制组成（图 3、图 4）：

### 1. Approximate-then-Correct（ATC）注意力与误差特性（§4）

- **近似阶段（GPU 稠密低精度扫描，§4.1）**：GPU HBM 以分组（per-group）量化保存全序列 KV 副本（如 K4V4 采用 128 元素分组，K3V2 采用 64 元素分组）。Decode 时 GPU 稠密扫描全部 $S$ 个低精度 token，计算近似输出 $\hat{\mathbf{o}} = \sum_{t=1}^S \hat{a}_t \tilde{\mathbf{v}}_t$，并按低精度注意力权重 $\hat{a}_t$ 选出 Top-$k$ 集合 $\hat{T}$（默认 $k = 256$，§4.1、§7.1）。依据式（5），量化引起的分数偏移上界为 $\Delta$，仅对 Softmax 权重产生 $[e^{-2\Delta}, e^{2\Delta}]$ 的乘法扰动，因此选中集合捕获的真实注意力质量满足 $M(\hat{T}) \ge e^{-4\Delta} M(T^*)$（§4.3、式 10）。
- **修正阶段（CPU 稀疏高精度修复，§4.2）**：Host 侧仅针对选中的 $t \in \hat{T}$ 从 DRAM 读取全精度 $\mathbf{k}_t, \mathbf{v}_t$，计算局部精确输出 $\bar{\mathbf{o}}_{\mathrm{new}}$（式 6）。随后 GPU 按式（8）–（9）执行加权修正：
  $$\mathbf{o}_{\mathrm{final}} = \hat{\mathbf{o}} + W\left(\bar{\mathbf{o}}_{\mathrm{new}} - \bar{\mathbf{o}}_{\mathrm{old}}\right) = W\bar{\mathbf{o}}_{\mathrm{new}} + \sum_{t \in \hat{T}^c} \hat{a}_t \tilde{\mathbf{v}}_t$$
  其中 $W = \sum_{t \in \hat{T}} \hat{a}_t$ 为选中集合的低精度质量估计。该公式保留了未选中尾部 token $\hat{T}^c$ 的低精度贡献，避免了硬驱逐导致的骤降；同时跨 PCIe 仅传输查询 $\mathbf{q}$、$k$ 个索引与 $\bar{\mathbf{o}}_{\mathrm{new}}$，通信量与 CPU 计算量均为 $O(kd)$，与序列长度 $S$ 无关。
- **Key/Value 精度不对称性（§4.3）**：Key 误差通过指数项放大并同时影响所有权重与 Top-$k$ 选择（$e^{-4\Delta}$），而 Value 误差仅以 $\varepsilon_V$ 线性进入输出且不影响选择。因此 JetFire 采用「重 Key 轻 Value」的非对称压缩布局（如 **K3V2**），用 2-bit Value 压缩显存占用，再依靠 Top-$k$ 修正消除低比特 Value 误差。

### 2. 双分页 KV 池与服务框架集成（§5）

- **无侵入替换接口（§5.1）**：仅替换 vLLM 的 Decode 注意力算子；模型权重、Prefill 注意力（保持全精度保证首 token 准确）以及投影/FFN 层均不修改。
- **索引对齐的双分页 KV 池（§5.2）**：将 PagedAttention 扩展为 GPU 低精度池与 Host 全精度池，二者共享同一套逻辑块表映射（同一步完成分配与释放），从机制上杜绝副本状态分歧；vLLM 启动时的块预算按压缩倍率放大。所有块释放经由调度器单写者块管理器执行，CPU 修正工作线程对 Host 页持有只读租约（read lease），保证驱逐与并发修正不发生竞态或死锁。
- **GPU–CPU 协同与 GQA 感知（§5.3–§5.4）**：CPU 工作线程池按 `(request, KV head)` 分片并通过工作窃取队列调度，对 GQA 共享同一 KV 头的查询头复用同一份 Host 页读取，将结果写入映射的锁页内存（pinned buffer）并置位完成标志，由 GPU 在合并前执行流序等待与 Host 端同步。针对超大容量并发批次，JetFire 采用容量感知准入与串行微批调度（micro-batching）替代 chunked prefill；在张量并行（TP）下各 rank 保持页映射、Top-$k$ 与修正控制流一致，避免集合通信挂起（§5.4）。

### 3. 三级流水重叠优化与瞬态显存控制（§6、图 4）

- **O1：Prefill KV 写回重叠（§6.1、图 4a）**：在计算受限的 Prefill 阶段，融合核函数将每层新生成的 KV 在线量化写入 GPU 池，同时通过可复用的锁页缓冲池异步流式写入 Host DRAM，与下一层前向计算重叠，避免拉长 TTFT；Decode 阶段同样使用融合写路径同步更新双池。
- **O2：修正阶段与 GPU Value 阶段重叠（§6.2、图 4b）**：GPU Score 阶段扫描低精度 Key 并产出 Top-$k$ 索引后，立即触发 CPU 修正与 PCIe 传输，与 GPU 扫描低精度 Value 计算 $\hat{\mathbf{o}}$ 并行执行。只要满足 $T_{\mathrm{transfer}} + T_{\mathrm{CPU}} \le T_{\mathrm{value}}$（式 11），CPU 修正即可被掩盖在关键路径之外。
- **O3：Decode-Only CUDA Graph 与算子融合（§6.3）**：将 Score 阶段（反量化、点积、Top-$k$）与 Value 阶段（反量化、加权、累加）各自融合为单核函数，并将整个 Decode 步捕获为单一 CUDA Graph 循环回放，消除小核函数发射与调度开销；Prefill 因提示词长度可变且受激活显存主导，保持 Eager 执行。
- **Token 级激活分块（§6.4）**：即便压低了 KV Cache 占用，长上下文 Prefill 时 QKV 投影、MLP 与 Embedding 的瞬态中间激活仍可能触发 OOM。JetFire 在这些层内局部采用固定大小 token 分块与单块复用缓冲区计算，在不改变任何层数学等价性与注意力全序列可见性的前提下，将激活峰值封顶于块大小。

## 关键证据

作者在双卡 NVLink 互联的 **H100-PCIe-80GB**、**AMD EPYC 9654** CPU 与 **1.1 TiB DDR5 DRAM**（单卡 PCIe Gen5 x16，约 64 GB/s）平台上，评测了 **Llama-3.1-8B-Instruct**（128k）、**Qwen3-30B-A3B-Instruct-2507**（MoE，256k）与 **Llama-3.3-70B-Instruct**（128k，2×H100 TP）三款模型（§7.1）：

- **近无损精度（§7.2.1、表 3）**：在 LongBench v1（10 项任务共 1,950 样本）上，JetFire-K4V4 与 JetFire-K3V2 在三款模型上均与 BF16 全注意力保持在 **0.3 分**与 **0.4 分**以内。在长程检索 NIAH 测试中，JetFire-K3V2 在 Qwen3-30B 上取得 **96.5%** 平均精确匹配率（同期 TurboQuant-K3V3 为 66.2%、BitDecoding-4bit 为 82.9%、BitDecoding-2bit 为 17.3%），在 Llama-3.1-8B（128k）与 Llama-3.3-70B（128k）上分别达到 **99.1%** 与 **100.0%**。
- **显存容量与占用拆解（§7.2.2、§7.4、图 5、表 7）**：
  - 在 Llama-3.1-8B 64k、$B=16$ 下，JetFire-K3V2 GPU 峰值显存为 **41.22 GB**（比 K4V4 低 22.3%，Host DRAM 约占 140 GB），而 SnapKV、Quest 与 InfiniGen 均因激活或 KV 驻留发生 OOM。
  - 在 Qwen3-30B-A3B 上（表 7），K4V4 的 GPU KV 副本增长率为 **24.8 KiB/token**，仅为 Host 全精度 BF16 副本（96 KiB/token）的约 1/3.9；在 256k 上下文下单卡 HBM 总计 **76.58 GiB**（权重 56.93 + KV 副本 6.06 + 运行时 1.88 + 激活峰值 11.72 GiB），K3V2 进一步将 256k GPU KV 降至 **4.0 GiB**；70B 模型亦可在 2×H100 上跑通全批大小（$B \in \{1, 4, 16\}$）的 128k 推理（表 4）。
- **端到端执行时间加速（§7.3、表 4–6）**：生成 128 tokens 的端到端（Prefill + Decode）评测显示：
  - 同在 vLLM 内对比（表 4），在共同可运行的最大上下文处，JetFire-K3V2 相比 TurboQuant-K4V4 与 TurboQuant-K3V3 取得 **1.3×–3.0×** 加速（仅在极短上下文或小批如 8B $B=1$ 且 $\le 32\text{k}$ 时略慢）。
  - 跨框架对比 GPU-only 基线（表 5），在最大共同上下文处相比 BitDecoding 与 SnapKV 快 **1.0×–1.7×**，相比 Quest-256 在 8B 上快 **1.2×–1.4×**、在 70B 上快 **4.1×**。
  - 对比卸载基线（表 6），在最大共同上下文处相比 NEO 快 **1.4×–2.7×**，相比 MagicPIG 在 8B 上快 **1.9×–2.4×**（70B 上 **5.6×**），相比 InfiniGen 在 8B 上快 **13×–25×**（70B $B=1, 16\text{k}$ 下达 **180.5×**）。
- **机制验证与消融实验（§7.5–§7.6、表 8–9、图 6–9）**：
  - **选择质量与修正收益（表 8、图 6–8）**：在 Llama-3.1-8B 上，$k=256$ 时 K3V2 的索引召回率（index recall）虽仅 64.1%，但**质量召回率（mass recall）达 97.7%**，印证无需精确复原全部索引即可捕获主导质量；开启 $k=256$ 修正后，K3V2 在 Llama-3.1-8B 与 Qwen3-30B 上的 LongBench 均分分别从 36.69 跃升至 43.69、从 15.50 跃升至 45.64（图 7）；9 种 K/V 比特组合消融（图 6）证实 Key 至少需 3-bit 才能稳住选择质量。
  - **优化拆解（图 9、表 9）**：在 Llama-3.1-8B（K3V2、$B=1$）上，O1 将 32k/64k TTFT 分别降低 **2.9×**（5.53 s 至 1.91 s）与 **2.2×**（11.40 s 至 5.17 s）；O2 阶段 $T_{\mathrm{transfer}}+T_{\mathrm{CPU}}$ 约 45 µs/层，远低于 $T_{\mathrm{value}}$（32k 下 421.2 µs，64k 下 777.3 µs），隐藏了 **47%**（32k）与 **71%**（64k）的约 1.25–1.30 ms/token 修正开销；O3 使 TPOT 再降 12%（32k）与 6%（64k），三者合力实现单请求端到端 **2.6×**（32k）与 **2.1×**（64k）加速。

## 隐含假设与批判性分析

1. **重叠窗口依赖 PCIe 带宽与 Host CPU 算力裕度（§9）**：实验硬件配备了 PCIe Gen5 x16（约 64 GB/s）、128 核级高端 AMD EPYC 9654 CPU 与 1.1 TiB DDR5 DRAM。在 PCIe Gen4、CPU 核数较少或高并发多租户共享 Host 内存带宽的场景下，$T_{\mathrm{transfer}} + T_{\mathrm{CPU}} \le T_{\mathrm{value}}$（式 11）的安全裕度可能收窄乃至失效，使修正重新暴露在 Decode 关键路径上；且随着 GPU 计算变快或更低比特带宽需求下降，$T_{\mathrm{value}}$ 缩短也会压缩重叠窗口。
2. **用 Host DRAM 冗余换取 HBM 空间（§7.4、§9）**：JetFire 并非减少总内存，而是将全精度 KV 保留在 Host DRAM 并将 GPU 低精度副本留在 HBM，使系统总 KV 存储量比单份 BF16 增加 **17%–26%**（§9）。当服务节点的主机 DRAM 容量受限或需要高并发驻留海量会话时，Host DRAM 将成为新的并发上限瓶颈。
3. **Decode 仍为 GPU HBM $O(S)$ 全序列扫描**：与仅在索引匹配页上执行注意力的稀疏检索方案不同，JetFire 的近似阶段每步 Decode 仍需扫描 HBM 中全部 $S$ 个低精度 token（§4.1、§6.2）。因此其收益来自将 HBM 访存字节数按 K3V2/K4V4 倍率线性缩减，而非将计算复杂度降至亚线性；在极大规模并发（$B \times S$ 极大）下，压缩后的 GPU KV 副本仍会触及 HBM 上限。
4. **调度语义取舍与抢占恢复尚未完整闭环（§5.4、§9）**：JetFire 为配合整序列近似与局部激活分块，采用微批准入替代了 vLLM 通用的 chunked prefill（§5.4），可能对混合长短请求并发下的首 token 排队与抢占粒度产生影响；此外，作者在 §9 指出利用 Host 全精度副本直接重建被抢占 GPU 页（避免 GPU-to-Host 换出）的机制尚未集成至当前评估实现中。

## 关联脉络

- **核心技术概念**：[[KV-Cache]]、[[KV-Cache-Quantization]]、[[Long-Context-Inference]]、[[Heterogeneous-Memory]]
- **核心关联系统/框架**：[[vLLM]]（JetFire 作为其可插拔 Decode 注意力后端并扩展 PagedAttention）、`TurboQuant`、`BitDecoding`、`SnapKV`、`Quest`、`NEO`、`InfiniGen`、`MagicPIG`
- **技术脉络定位**：在 [[LLM-Serving]] 内存墙问题上，JetFire 处于「全序列低比特量化（如 `KIVI`、`KVQuant`、`TurboQuant`、`GEAR`）」与「CPU–GPU 协同卸载（如 [[NEO]]、`FastDecode`、`HGCA`、`ShadowKV`、`A2ATS`、`TailorKV`）」的交汇点（§8）。相比在缓存条目级补残差的 `GEAR` 或依赖离线校准/分层策略的 `A2ATS` / `TailorKV`，JetFire 无需离线训练或修改模型，通过在线双副本近似—修正与子算子级重叠，将全精度修正的延迟代价从 Decode 关键路径中剥离。
