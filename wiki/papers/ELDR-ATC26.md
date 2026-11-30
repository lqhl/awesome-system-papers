---
type: paper
title: ELDR：面向 PD 分离式 MoE 服务的专家局部性感知解码路由
full_title: "ELDR: Expert-Locality-Aware Decode Routing for PD-Disaggregated MoE Serving"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857077.pdf]]"
source_md: "[[3828523.3857077.md]]"
tags: [moe, pd-disaggregation, decode-routing, expert-locality, prefix-caching, vllm]
updated: 2026-11-29
---

# ELDR：面向 PD 分离式 MoE 服务的专家局部性感知解码路由

> **原题**：ELDR: Expert-Locality-Aware Decode Routing for PD-Disaggregated MoE Serving

## 核心问题与洞察

在 Prefill–Decode（PD）分离式 LLM 服务架构（$xPyD$）中，路由是核心调度决策（§1，§2.2）。现有研究大量聚焦于 Prefill 侧的缓存感知路由以提升 Prefix Caching 命中率（如 [[Preble]]、[[SGLang]]），而 Decode 侧普遍沿用 Round-Robin（RR）、JSQ 或 P2C 等负载均衡策略，隐含假设是“等量请求的 Decode Worker 承担等量工作”。

这一假设在 Dense 模型上成立，但在 **MoE（Mixture-of-Experts）** 模型上彻底失效（§1，§3.1）：Decode 阶段受限于 HBM 显存带宽，每步前向传播的耗时不取决于 batch size，而取决于**该 batch 内所有 token 激活的去重专家集合（active-expert union）大小**。稀疏门控将原本在 Dense 模型中可跨全 batch 摊销的 FFN 权重访存打散，如果同批次内请求的专家选择重叠度低，HBM 专家权重读取量就会急剧膨胀。在单块 AMD MI300X 上测量单层 MoE 耗时（图 1）表明：固定激活专家数时改变 batch size 对延迟影响甚微；而固定 batch size 为 64 时，将 Qwen3-30B-A3B 的激活专家数从 16 增至 128 会使 MoE 层延迟暴增 **4.7×**。

基于上述瓶颈，本文提出两项关键实证洞察：
1. **专家局部性具有显著的领域结构性（§3.2，图 2–3）**：MoE 门控基于隐藏状态路由 token，因此同类任务（Code、Math、Medical、Legal）或同语种（如 WildChat 中的英、中、俄、法语）请求倾向于过激活高度重合的专家子集。在相同 batch size（32–128）下，同域 batch 每步激活的去重专家数比混合域 batch 少 **17–21%**（Task）与 **3–10%**（Language）。
2. **Prefill 激活可提前预测 Decode 专家使用（§3.3，图 4）**：Decode 路由必须在 Prefill–Decode 交接时敲定，此时尚未生成任何 Decode token，但 Prefill 阶段已将 prompt 送入同一组 MoE 门控。在 3 个模型与 2 类负载（每组 1,000 条请求）的实测中，单请求的 Prefill–Decode 层-专家激活皮尔逊相关系数均值达 **0.69**（范围 0.56–0.79），远高于随机错配请求对的 **0.18**。

将这一机会落地为实用路由系统需攻克三大挑战（§3.4）：(1) 如何把原始 Prefill 激活映射为独立于聚类/路由规则即可验证保序性的**专家签名**；(2) 如何在局部性与负载之间取得平衡——纯局部性会让热门领域（如 Language 负载中英中文合计占约 75%，图 5）过载，拉高 Attention/QKV/Norm 等非 MoE 开销与 P99 尾延迟；(3) 如何在开启 **Prefix Caching** 时保持签名完整性，因为前缀命中会跳过对应 token 的 MoE 门控计算。

## 核心设计

ELDR 在 [[vLLM]] 上实现为一个**无损（lossless）**Decode 路由层（约 2,000 行新增 Python 代码，§5），不修改模型权重与门控选定的 token-to-expert 映射，仅通过优化请求在 Decode Worker 间的放置来提升批内专家权重复用（§4.1，图 6）。

### 1. 专家签名构建与保序度量（§4.2）
- **独立评估指标 $\rho$（§4.2.1，公式 1）**：记录请求在 Decode 各层各专家的激活步数占比向量 $p_i$，定义签名质量 $\rho = \text{Spearman}(\cos\text{-dist}(s_i, s_j), \cos\text{-dist}(p_i, p_j))$，衡量 Prefill 签名余弦距离与真实 Decode 激活模式距离之间的秩相关性。
- **四步转换流水线（§4.2.2）**：
  1. **离散计数（Count）**：统计 Prefill 阶段各层 $\ell$ 每个专家 $e$ 被选入 top-$k$ 的 token 数 $c_r(\ell, e)$。相比连续 softmax `Gate-prob`（$\rho=0.673$）与二值指示 `Binary`（$\rho=0.470$），离散计数（$\rho=0.749$）与 Decode 权重读取的离散集合语义更吻合（表 1）。
  2. **IDF 去噪加权**：离线校准计算 $w(\ell, e) = \log\frac{|C|+1}{\text{df}(\ell, e)+1}$，抑制几乎所有请求都会触发的通用专家，使全层平均 $\rho$ 提升至 **0.764**（表 1）。
  3. **贪心层选择（Layer Mask）**：离线从空集出发贪心逐层加入使 $\rho$ 增幅最大的层，截取 $\rho$ 达到峰值的前 $N^*$ 层（$N^* < L$，图 7），在去掉冗余层维度的同时将 $\rho$ 再提升 0.005–0.032。
  4. **L2 归一化**：输出 $s_r = x_r / \|x_r\|_2$，使相似度仅反映专家激活轮廓而非 prompt 长度。

### 2. 均衡聚类与局部性带路由（§4.3）
- **Hungarian 均衡 $K$-means（§4.3.1，图 8）**：为 $K$ 个 Decode Worker 各维护一个质心。每轮聚类迭代通过匈牙利算法求解余弦距离最小化匹配，并约束每个质心至多分配 $\lceil N/K \rceil$ 条签名，从签名分区层面防止大流量领域垄断少数 Worker。服务期间，系统每 1 秒在 CPU 后台取最近 5 秒请求签名重拟合质心，并通过最大总余弦相似度将新质心一对一匹配至旧质心以维持各 Worker 的领域稳定性，随后原子切换（8P16D 60 req/s 下单次后台更新平均耗时 12.90 ms 墙钟时间 / 9.99 ms 线程 CPU 时间，§6）。
- **局部性带路由（Locality-Band Routing，§4.3.2，图 9）**：交接时计算签名 $s_r$ 与各质心的余弦相似度 $\sigma_k$ 及最大值 $\sigma^*$，将满足 $\sigma_k \ge \sigma^* - \tau$（默认 $\tau = 0.1$）的 Worker 纳入候选带，在带内挑选当前在途 Decode 请求数最少的 Worker。$\tau$ 在纯 Top-1（$\tau=0$）与纯 JSQ（$\tau=1$）之间动态折中：当请求签名极具指向性时候选带收窄以保局部性；当多质心接近时候选带拓宽以消纳突发负载。

### 3. 前缀缓存协同的块粒度签名缓存（§4.4，图 10）
- **与 KV Cache 块同生命周期共索引**：在 GPU 上预分配与 PagedAttention KV 块数量一致的签名缓存张量，按 `(block, MoE layer, expert)` 维度以 `int8` 存储**未归一化的原始激活计数**。对于 $L \le 48, E=128, \text{TP}=1$ 的模型，每块槽位不超过 6 KiB，总内存占 KV Cache 不足 **1%**。
- **零重算增量合成**：Prefill 写入 K/V 块时顺带累加该块的专家计数；发生部分前缀命中时，直接将复用块的已有计数与新计算块的计数逐元素求和，再做 IDF 加权与层掩码归一化，精确还原完整 prompt 的签名；块被驱逐重用时随 KV 块同步重置，无需单独维护前缀树或淘汰策略。求和后的计数向量直接随既有 KV 传输元数据回传至路由器，不引入额外 RPC 通道（§5）。

### 4. 多卡专家并行（EP）协同放置（§5）
- 针对跨卡 EP 部署，借鉴 [[METRO]] 按激活专家数均衡负载的思路：离线基于校准集估算每个质心聚类在 Decode 阶段的期望专家激活频次，为每个 `(decoder, layer)` 贪心将高活专家放置到当前负载最轻的 EP rank，使各 Decode Worker 拥有与其接收流量相匹配的专属 EP 布局。

## 关键证据

实验在 5 节点集群（每节点 8× AMD MI300X 192 GB + 8× ConnectX-7 400 Gb/s NDR InfiniBand）上基于 vLLM 0.21.0rc1 + ROCm 7.2 + [[NIXL]] 展开（§6）。主评估采用 8P16D（TP=1，24 GPU），覆盖 Qwen3-30B-A3B、GPT-OSS-120B、Gemma-4-26B-A4B，对比 Random、RR、JSQ、P2C 及持有真实域标签的 Oracle `Domain` 基线（Prefill 统一采用 PrefixHash）：

- **端到端性能（§6.1，图 11–13）**：在 20–100 req/s 泊松到达（输出截断 512 tokens，`ignore_eos`）下，RR 是四种负载均衡基线中 P50 TPOT 最低者。相对 RR：
  - **Task（12 个公开基准混合，11,668 条请求）**：ELDR 平均降低 P50 TPOT **8.6–14.5%**（峰值 **17.8%**），平均降低 P99 TPOT **3.4–5.6%**（峰值 **9.2%**）；相比 Oracle `Domain` 仍平均降低 P50 TPOT **1.4–4.6%**。
  - **Language（WildChat 14,000 条多语言请求）**：ELDR 平均降低 P50 TPOT **5.4–9.8%**（峰值 **11.9%**）；P99 TPOT 在 Qwen 和 Gemma 上平均降低约 **3.3%**，GPT-OSS 上升 **1.2%**（峰值 P99 降幅 **7.5%**）。相比依赖粗粒度语种标签的 `Domain`，ELDR 将 P50 和 P99 TPOT 分别平均降低 **2.9–7.9%** 和 **4.6–7.0%**。
  - **专家复用与 TTFT**：Qwen3-30B-A3B（Task，8P16D）约 5 万步 Decode 采样显示，相同 batch size 下 ELDR 平均每步激活专家数比 RR 减少 **22.0%**（图 13）。P50 TTFT 几乎不变（Qwen/Gemma 仅增 0.4–0.8 ms 即 0.7–1.3%，GPT-OSS Task 降 3.0%）。在 GPT-OSS-120B Language 60 req/s 的 10 组配对复现实验中，ELDR 10 次均胜出，P50 TPOT 平均降幅 **5.60%**（95% 置信区间 4.63–6.53%）。
- **设计消融验证（§6.2，图 14–17）**：
  - **签名方案（图 14）**：`count·idf` 在全部 6 组模型-负载组合上相对 RR 的 P50 TPOT 降幅超越 `gate-prob` **0.5–12.7 个百分点**。
  - **聚类均衡（图 15）**：普通 $K$-means 导致 P99 TPOT 恶化 **8.8–39.0%**，而均衡 $K$-means 在 5 组设置上降低 P99 **2.7–5.6%**（GPT-OSS Language 增 2.3%）。
  - **局部性带（图 16）**：纯 Top-1（$\tau=0$）使全部 6 组 P99 TPOT 恶化 **0.8–9.9%**；默认 $\tau=0.1$ 在每组中均取得最佳 P50 降幅（5.4–14.1%）。
  - **Prefix Cache 协同（图 17）**：在 GPT-OSS-120B（1P16D，100 req/s）上无论关闭还是开启前缀缓存，ELDR 均相对 RR 降低 P50 TPOT **13.8–14.3%**、P99 TPOT **2.2–2.7%**，且启用缓存额外将 ELDR 的 P50 TTFT 降低 **19.0%**。
- **泛化与扩展性（§6.3，表 2–3，图 18–19）**：
  - **单域负载（表 2）**：Qwen3-30B-A3B 上，签名紧凑的 Math-only 仅降 P50 TPOT **1.5%**，而内部分化丰富的 English-only 仍可降低 **8.3%**。
  - **负载漂移（图 18）**：100 req/s 下将 code/math 占比从 49% 拉升至 80% 后恢复，漂移稳态期（50–80 s）在线重拟合 ELDR 的 P50 TPOT 比静态 ELDR 低 **14.4%**、比 RR 低 **11.9%**。
  - **规模与大参数 EP（表 3，图 19）**：Decode 池从 8P8D 扩至 8P16D、8P24D 时，P50 TPOT 降幅由 **8.0%** 增至 **9.8%** 和 **10.2%**；在 **Qwen3-235B-A22B（2P8D，TP=4/EP=4，40 张 MI300X 跨 5 节点，24–56 req/s）**上，ELDR 相对 RR 稳定降低 P50 TPOT **2.7–4.3%**、P99 TPOT **0.6–2.0%**。

## 隐含假设与批判性分析

1. **短输出截断下的 Prefill–Decode 相关性假设**：所有服务评估均将生成长度截断在 **512 tokens**（§6）。在长思维链推理（Long-CoT）或超长多轮对话中，后期生成 token 的语义可能偏离初始 prompt，导致解码后期激活的专家与 Prefill 签名产生漂移；而 ELDR 仅在交接时刻做一次性静态路由，不像 [[STAR]] 支持解码中途迁移请求。
2. **签名投影空间与 EP 排布的离线固化**：虽然质心每秒在后台动态重拟合，但 **IDF 权重、贪心选择的层掩码以及各 Decoder 的 EP 专家放置**均在离线校准阶段固定并在服务期间保持不变（§4.3.1，§5，§6）。若线上持续涌入校准集未覆盖的全新任务/语种分布，固定层掩码与固定 EP 排布可能出现次优匹配；此外 $\tau=0.1$ 为全局静态超参，尚未根据实时批内非 MoE/MoE 耗时比自适应调节。
3. **高同质负载收益天花板与尾延迟残余张力**：当请求本身在专家空间高度聚集时（如 Math-only 仅降 1.5% P50 TPOT，表 2），不同请求本就共用相近专家，路由聚拢的边际空间有限。同时，在重度长尾偏斜负载（如 GPT-OSS-120B Language）下，即便启用均衡聚类与 $\tau=0.1$，P99 TPOT 仍有 **1.2–2.3%** 的轻微上升（§6.1，§6.2），表明突发流量的非 MoE 计算排队与专家局部性之间仍存在微弱张力。
4. **块粒度缓存假设与多卡 EP 收益稀释**：`int8` 块计数（上限 127）默认常规 KV 块大小不会发生单块同专家激活溢出，且依赖于常规未做 Token 级稀疏裁剪的 PagedAttention 块结构；此外在 TP=4/EP=4 大模型配置下，跨卡 All-to-All 通信与分片摊薄了单卡 HBM 权重加载占比，使端到端 P50 TPOT 收益从单卡 TP=1 的 5.4–14.5% 收敛至 2.7–4.3%（§6.3）。

## 关联脉络

- **PD 分离与缓存感知调度**：[[DistServe]]、[[Splitwise]]、[[Mooncake]]（确立 $xPyD$ 分离式推理架构）、[[Preble]] / [[SGLang]]（专注 Prefill 侧 Prefix Caching 局部性调度，与 ELDR 正交互补）、[[STAR]]（预测剩余长度并在解码期迁移均衡负载）、[[MemServe]] / [[OasisKV]]（面向分离式架构的池化缓存与远程稀疏预取）。
- **专家并行与批内专家优化**：[[METRO]]（面向内存带宽受限的解码阶段，按激活专家副本而非 token 数均衡 EP rank 负载，ELDR 借鉴其思想实现每 Decoder 专属 EP 排布）、[[Sem-MoE]]（联合调度专家放置与请求/token 减少跨设备通信）、[[Lynx]] / [[XShare]] / [[SERE]]（通过近似重映射专家选择在单 Worker 内部缩减激活专家，与 ELDR 无损跨 Worker 路由形成层级互补）。
- **MoE 专家卸载系统对比**：[[MoE-Infinity]]、[[MoE-Lego-ATC26]]、[[Pre-gated-MoE]]、[[Fiddler]]（针对显存受限场景优化 Host–GPU 间权重传输；ELDR 则面向 GPU 常驻场景削减每步 HBM 专家权重访存流量，其签名缓存存储激活计数而非模型权重）。
- **核心机制概念**：[[MoE-Serving]]、[[PD-Disaggregation]]、[[Expert-Locality]]、[[Prefix-Caching]]、[[Expert-Parallelism]]、[[KV-Cache]]。
