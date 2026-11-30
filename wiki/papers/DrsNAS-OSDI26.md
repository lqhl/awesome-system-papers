---
type: paper
title: Drs.NAS：用零成本代理实现推荐系统的超高效架构搜索
full_title: "Drs.NAS: Ultra-Efficient Neural Architecture Search for Recommendation Systems"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-wang-ruixuan.pdf]]"
source_md: "[[osdi26-wang-ruixuan.md]]"
tags: [nas, recommendation-systems, zero-cost-proxy, ctr-prediction, model-efficiency]
updated: 2026-11-30
---

# Drs.NAS：用零成本代理实现推荐系统的超高效架构搜索

> **原题**：Drs.NAS: Ultra-Efficient Neural Architecture Search for Recommendation Systems

## 核心问题与洞察

深度推荐系统（DRS）是大规模数据中心的主导负载——Meta 的数据中心里 DRS 占全部 AI 推理周期的 **70% 以上**（§1）。它的架构长期靠专家手工设计，而 NAS 已在头部厂商投产（AutoCTR、NASRec）。但现有 NAS 有两处硬伤：

1. **搜索成本不可接受**：weight-sharing NAS 要先训一个超网再对子网逐个验证微调，动辄 **5–18 GPU-hours**；NASRec 在 KDD 上超网训练占 **> 16 GB** 显存、NAS 过程再占 **> 20 GB**（§5.1）。而工业实践表明 DRS 的 NAS 不是一次性投资，而是**随着 baseline 不断演进反复执行的日常工程循环**（§2.3 引 Wen et al.），所以"每次几小时"根本无法嵌入迭代流程。
2. **搜出来的架构重计算重存储**：现有方法只对 Log Loss / AUC 优化，完全不管 #Params 与 #FLOPs，产物部署昂贵。

作者的关键判断是：既然要反复搜索，就必须**彻底去掉"训练+验证"这一环**，而这只能靠能直接估计预测性能的指标。已有 zero-cost proxy 的问题在于：(a) 主要在 CNN / Transformer 上发展（zico、synflow、meco、SNIP 系），对 DRS 特有的 dense/sparse 双塔与特征交互结构基本没被验证过；(b) 单个 proxy 跨任务跨 benchmark 不能稳定泛化（论文引 Abdelfattah 与 Cortês 的负面结论）；(c) 它们只管精度、不管开销。

**核心洞察**：把 proxy 做成**集成**（ensemble）而不是挑一个最好的——七维 superproxy 把"与开销相关"的三个 proxy（#Params、weight norm、gradient norm）当作**模型容量/表达能力的代理**，把"与开销无关"的三个（zico、synflow、meco）当作**可训练性/泛化的正则项**，再用 #FLOPs 显式惩罚成本。作者对"开销相关 proxy 与精度正相关"这一反直觉假设给出了明确立场：在 DRS 域内，参数多确实对应更强表达力，因此**用 #FLOPs 惩罚压制、用 #Params 鼓励**，两者在损失里相互制衡。这一"鼓励规模但惩罚算力"的不对称设计，是全篇最需要在实验中被打脸、也确实被消融部分支撑的地方。

## 核心设计

四阶段流水线（图 1）：

### 1. 七维 superproxy（§3.2）

对算子 `o` 内的每个权重矩阵 `W` 分别计算七个 proxy，在算子内求和得到算子级分量，串联成 `S_o ∈ R^7`：

| 类别 | Proxy | 含义 |
|---|---|---|
| 开销相关 | `S_param`、`S_flops`、`S_wnorm`、`S_gnorm` | 参数量、FLOPs、权重/梯度 Frobenius 范数 |
| 开销无关 | `S_zico`、`S_syn`、`S_meco` | 梯度统计量、权重-梯度 Hadamard 积、特征图 Pearson 相关矩阵的最小特征值 |

候选层（一层 = 一个 dense 算子 + 一个 sparse 算子 + 对应特征融合）的 superproxy 是所含算子 superproxy 的**逐元素求和**；顶点 superproxy 是各候选层串联成 `R^{p×7}`；边（数据流）的 superproxy 是源层与目标层 superproxy 的逐元素求和。

### 2. DAG 搜索空间（§3.3）

顶点 = 层，每个顶点有 `p` 个候选层；边 = 允许任意层对之间的连接（NASRec 式）。算子集合：
- dense：FC、sigmoid gating、summation、dot-product；
- sparse：Embedded FC、transformer；
- 特征融合：dense→sparse（FC 变换后与 sparse 张量拼接）与 sparse→dense（经 FM 投影后与 dense 张量相加）。

### 3. Gumbel-Softmax 松弛（§3.4）

在候选层与候选入边两个维度上分别做 Gumbel-Softmax 松弛（温度 `%` 控制平滑度），获得可微采样；离散化时，顶点取 `argmax_v(w_v)`，边按权重取 **top-`d`，`d = 50%`** 作为阈值。作者强调该采样方式**不需要额外的图级约束**就能保证前向路径有效。

### 4. 复合损失与梯度搜索（§3.5，算法 1）

`L_A = λ_1·L_vertex + λ_2·L_edge + λ_3·L_cost`：
- `L_vertex`：以开销相关 `R_v = {S_param, S_gnorm, S_wnorm}` 为主项鼓励容量，以开销无关 `I_v = {S_syn, S_zico, S_meco}` 为正则；
- `L_edge`：只取 `R_e = {S_gnorm}` 与 `I_e = {S_syn, S_zico}`，聚焦数据流与梯度流；
- `L_cost`：`degree(v)` 归一化后，**#Params 给予正向鼓励、#FLOPs 给予惩罚**，两者等权。

`λ = [λ_1, λ_2, λ_3]` 与 `ω = {ω_v, ω_e}` 都是**可训练权重**，经 softmax 归一化以避免任一损失项被完全忽略（无需手工调超参）；用 Adam 做梯度下降，无早停，统一跑 **N = 10,000** 次迭代。

搜索空间的两个刻意设计（§4.2）：隐藏维**不用** {16, 32, 64, 128} 这种粗粒度集合，而取 **4–32 的连续整数**（低值高粒度，空间更大但更灵活）；深度 `D ∈ {5,6,7,8,9}`；两套配置 —— *Small*（2 dense + 1 sparse）与 *Full*（4 dense + 2 sparse），均含两种融合算子。

## 关键证据

Benchmark：Criteo、Avazu、KDD（CTR 预测三大公开基准，表 2）。搜索在 **AMD Ryzen 5975WX CPU** 上完成，训练与推理评测在 **NVIDIA A6000**；superproxy 的梯度相关项用训练集随机 **2,048 个样本（一个 batch）** + BCE 损失算一次前反向；#FLOPs 用 DeepSpeed 与 FvCore 统计；#Params/#FLOPs 取对数、其余 proxy 做 z-score（§4.2）。所有对比都**排除 embedding table**，只比 backbone。

- **搜索效率（表 1，§5.1）**：整个搜索在商用 CPU 上 **2 分钟内**完成，对比 SOTA NAS 的 5–18 GPU-hours，平均加速 **461×（PROFIT）、692×（AutoCTR）、193×（NAS-CTR）、230×（NASRec）**，即近三个数量级。且**全程不需要 GPU**：NASRec 在 KDD 上要 >16 GB + >20 GB 显存，Drs.NAS 完全不占。
- **精度（§5.2，图 4a–4f）**：相对手工设计基线（DeepFM / AutoInt / DLRM），Criteo / Avazu / KDD 上平均 Log Loss 降低 **0.0028 / 0.0078 / 0.0046**，AUC 提升 **0.0022 / 0.0137 / 0.0211**；相对 SOTA NAS 基线，Log Loss 降低 **0.0011 / 0.0022 / 0.0026**，AUC 提升 **0.0004 / 0.0043 / 0.0121**（三基准平均 AUC 合计 +0.0056）。论文强调 CTR 任务里 0.001 级的 AUC 变化就有实质影响。
- **效率（§5.3，图 4g–4l）**：相对手工基线，Criteo / Avazu / KDD 的 #Params 减少 **131.6× / 80.5× / 112.9×**（平均 **108.3×**），#FLOPs 减少 **111.1× / 62.5× / 92.8×**（平均 **88.8×**）；相对 NAS 基线，#Params 减少 **54.8× / 36.7× / 13.3×**（平均 **34.9×**），#FLOPs 减少 **25.2× / 10.2× / 8.7×**（平均 **14.7×**）。
- **真实延迟（表 3，§5.3）**：D = 7 同深度下对比 NASRec，CPU 单样本推理时间平均降低 **60.8%**、GPU 降低 **24%**，说明 #FLOPs 的下降确实转成了延迟下降（而非纸面指标）。
- **鲁棒性（§5.4，图 5）**：跨深度 `D∈{5..9}` 的 AUC 变异系数仅 **0.0002 / 0.0006 / 0.0004**；跨学习率的 #FLOPs 与 #Params CV 为 **0.05** 与 **0.02**；低学习率（0.02/0.05）比高学习率（0.2/0.5）的 AUC 高 **0.02% / 0.05% / 0.03%**，且不增加开销；*Small* 空间比 *Full* 空间 AUC 高 **0.17% / 0.33% / 0.1%**，而 *Full* 空间带来 **56% / 58% / 64%** 的 #Params 下降与 **17% / 21% / 14%** 的 #FLOPs 下降——这是一个清晰的"精度换效率"旋钮。
- **proxy 集成的必要性（§5.4 末）**：作者报告，把 #Params 或 #FLOPs **单独**作为选择准则时，在跨深度/学习率/搜索空间的各种配置下**并不能稳定地找到精度更好的架构**；这既复现了前人的负面结论，也成为"必须用 superproxy 而非单 proxy"的直接论据。

## 隐含假设与批判性分析

1. **"开销相关 proxy 正相关于精度"这一假设是整套损失函数的支点，而它只在三个 CTR 基准、一种超网结构上被验证**。`L_vertex` 鼓励高 #Params / 高梯度范数，`L_cost` 惩罚高 #FLOPs，二者的平衡点完全依赖这个相关性成立。在 DRS 里它或许是可信的（更多参数 → 更强特征交叉），但一旦换到"参数量与精度弱相关甚至负相关"的域（作者在 §6 自己点名 LLM），这个支点就会失效，而论文没有给出任何刻画该假设边界的实验——只留了一句"未来会系统刻画适用边界"。
2. **零成本 proxy 只用了一个 batch（2,048 样本）和一次前反向，与最终指标之间的相关性没有被单独量化**。整个方法的核心卖点是"superproxy 能预测精度"，但论文的评价方式是**端到端**的：搜出来的架构 AUC 好，就推断 proxy 好。缺少的是直接的相关性分析（例如 proxy 排序与真实训练后 AUC 排序的 Spearman / Kendall 系数，跨多少条采样架构）。图 3 只是三条"损失下降、AUC 上升"的曲线，样本量极小（6 个里程碑迭代点），无法支撑"proxy 是可靠指示器"的强结论。这是本文方法论上最薄弱的一环。
3. **“两分钟搜索”的对比没有隔离变量，且不含最终训练成本**。对比对象是“训练超网 + 演化/可微搜索 + 子网验证”的完整流程；Drs.NAS 之所以快，是因为它把“搜索阶段的训练”整段删掉了（最终架构仍需训练后才能测 AUC，但这不计入 Table 1 的 search cost）。而 NASRec 的 5–18 GPU-hours 里有多少是不可复用的超网训练、多少是可摊销的环节？若最终架构的训练成本两者相当，则“692×”衡量的是一个在实践中本来就占比不高的环节。论文没有给出“搜索 + 最终训练”的端到端成本对比，这会让加速比看起来比实际收益更戏剧化。
4. **#FLOPs 的下降幅度（14.7×）远超真实延迟下降（GPU 仅 24%）**，说明 #FLOPs 作为效率代理在 DRS backbone 上已明显失真。原因是 DRS 推理的真实瓶颈常在 embedding 查表与访存（而搜索空间**明确排除**了 embedding table，§4.1），以及小算子的 kernel launch 开销。作者诚实地同时报了 #FLOPs 与实测延迟，但没有据此调整 `L_cost`（仍等权惩罚 #FLOPs 与鼓励 #Params）。在一个以延迟为 QoS 目标的系统里，用一个已失真的代理做优化目标，是可以被直接质疑的设计选择。
5. **搜索空间依赖 NASRec 的超网初始化，且 proxy 值是从该初始化算出来的**，因此"选定候选层"这件事在相当程度上被初始化的随机性决定。论文用 CV 证明了跨配置的稳定性（0.0002–0.0006 的 AUC 变异），但**没有报告跨随机种子的方差**——CV 是跨**深度/学习率/搜索空间**这些结构化配置算的，恰恰漏掉了最能暴露随机性的一项。
6. **规模与工业现实的距离**。三个基准都是公开的中等规模 CTR 数据集，模型深度上限 9、隐藏维上限 32。真实生产的 DRS backbone 常有数十层、上千维、异构多任务（multi-task / multi-modal），且 embedding 占据绝大部分参数量与显存。**在 backbone 已经被压到极小的区间后继续压 backbone，边际收益可能远小于论文的 34.9× 所暗示的**——因为端到端成本由 embedding 主导。这一点论文在 §4.1 用"公平比较"的理由排除了 embedding，但也因此回避了"这些效率改进对生产部署到底值多少"的问题。
7. **表格中"5–18 GPU-hours"覆盖四个方法，但 Table 1 的可读性受限**（原文为图片），逐方法的绝对时间无法从正文交叉核验；只能依赖 461×/692×/193×/230× 四个相对倍数。另外搜索成本只做两分钟，意味着**超参搜索空间（学习率 5 选 1、深度 5 选 1、空间 2 选 1）理论上可以全枚举**，论文却仍按常规只报单点结果，没有利用这一独特优势做更彻底的多配置联合优化——这是被"超高效"本身解锁却未被利用的机会。

## 关联脉络

- **被对比/被超越的 NAS 方法**：PROFIT（渐进可微 NAS + 低秩近似空间）、AutoCTR（演化算法 + 图搜索空间）、NAS-CTR（可微 NAS 联合架构与参数学习）、NASRec（weight-sharing + 异构算子如 sigmoid gating 与 transformer 模块，本文搜索空间的直接来源）。手工基线为 DeepFM（FM 与 NN 融合）、AutoInt / AutoInt+（self-attention 特征交互）、DLRM（dense + sparse 双路，Meta 生产模型）。
- **技术谱系**：zero-cost proxy 一支（zico、synflow、meco、SNIP/GraSP 系），作者明确引用了"单 proxy 不可靠"的负面结论（Abdelfattah、Huang、Cortês）作为集成的动机；可微 NAS 一支（DARTS 系 + Gumbel-Softmax 松弛）；hardware-aware NAS 一支（把延迟纳入目标，但依赖 profile 或延迟预测模型，且仍要训大超网）。
- **与训练系统的接口**：[[DeepSpeed]] 被用于统计 #FLOPs；PyTorch 是唯一实现框架。搜索产物的训练与推理走常规路径，因此这篇工作可以与 [[LLM-RL-Training]] 那类"如何训得更快"的工作正交叠加，但本身不涉及并行策略。
- **问题域相邻的 OSDI 工作**：同批次的 [[CoPilotIO-OSDI26]] 与 [[ADAngel-OSDI26]] 同样在"DRS/LLM 这类真实负载的算子与资源映射"上做文章——[[CoPilotIO-OSDI26]] 的 DLRM 实验用的正是 Criteo 1TB 数据集，与本文的 Criteo 基准同源，二者可以拼成一条"从架构搜索到 I/O 通路"的完整 DLRM 优化链；[[ADAngel-OSDI26]] 的"离线 profile + 在线零开销查表"与本文的"离线算 proxy + 在线零成本搜索"在方法论上高度同构，都是**用一次性离线成本换运行时/搜索时的零开销**，也都面临"离线条件与在线条件不一致"的同类风险。
- **概念页关联**：[[Quantization]]（DRS backbone 的量化与本文的效率目标同向，但本文的搜索空间未纳入位宽作为可选维度）；[[ANNS]] 与本文同属"用轻量代理/索引替代昂贵精确计算"的思路。注意本文与 [[GPU-Memory-Management]]、[[Memory-Tiering]] 无关——它不在系统层做内存管理，只在模型结构层压缩规模。
