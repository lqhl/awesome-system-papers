---
type: concept
title: 前缀缓存 (Prefix Caching)
aliases: ["Prefix Caching", "Prompt Caching"]
tags: [prefix-caching, kv-cache, llm-serving, llm-rl, hybrid-attention, scheduling]
updated: 2026-11-30
---

# 前缀缓存 (Prefix Caching) (Prefix-Caching)

## 概念定义与问题空间

**前缀缓存（Prefix Caching / Prompt Caching）** 旨在识别并复用跨请求、多轮对话、智能体轨迹或同一提示词多采样（rollout）之间共享的上下文前缀状态（最典型为注意力机制的 KV Cache），从而消除重复的 Prefill 前向乃至训练期反向计算开销。随着 [[vLLM]] 的块级前缀哈希与 [[SGLang]] 的 RadixAttention 将显存内前缀复用确立为推理引擎标配，ATC 2026 的多篇系统研究进一步揭示，**“只缓存不重算”的朴素前缀缓存范式在生产部署与新兴工作负载中正面临五重结构性瓶颈**：

1. **分级存储异构与贪心最长匹配的传输阻塞**：单 token KV Cache 体积庞大（例如 Llama-3.1-70B 在 bfloat16 下约 320 KB/token），迫使引擎将冷前缀卸载至主机 DRAM 形成分级缓存（[[CacheSched-ATC26]] §1、§2.1）。然而，现有路由器（如 Preble、SGLang Router）贪心追求**最长前缀匹配（LPM）**，将 GPU 显存命中与慢速 PCIe 主机加载同等对待，引发少数节点热点过载与不可抢占 DMA 导致的 GPU 停顿（停顿占 SGLang GPU prefill 计算时间的 **9.8%–27.4%**，[[CacheSched-ATC26]] §2.2–§2.3）。
2. **批内前缀异构破坏硬件局部性，且树索引成 CPU 瓶颈**：自回归解码受限于 HBM/DRAM 带宽。实验表明，哪怕往 10K 同质前缀批中仅混入单个异构前缀请求（$f=0.002$），也会破坏 GPU 硬件预取与 L2 Cache 复用，使 decode 吞吐骤降近 2 倍；同时，`LPM`、`DFS-W` 与 RadixTree 逐 token 对比和树遍历在 2K 请求、10K 前缀下可消耗 GPU 执行时间 **31.2%–51.8%**（极端长序列下甚至高达 10 倍）的 CPU 开销（[[Feather-ATC26]] §3.1–§3.3、表 1）。
3. **PD 分离 MoE 与智能体多轮间隙引发的跨层/跨阶段耦合失配**：
   - 在 PD 分离式 MoE 推理中，开启前缀缓存会跳过命中 token 的 MoE 门控计算，使交接时刻无法直接获取完整 prompt 的专家激活轮廓来指导 Decode 侧专家局部性路由（[[ELDR-ATC26]] §3.4）。
   - 在工具调用智能体中，控制权频繁在模型与工具间隙（tool gaps）间切换，纯 token 视角的统一 LRU 极易在显存压力下提前驱逐后续仍需复用的系统提示与 Motif 稳定前缀（[[MotifAgent-ATC26]] §3.3、§4.4）。
4. **RL 后训练中的单图绑定失效**：在 GRPO 等每条提示词采样 $N$ 条回复的 RL 训练中，前缀占比在 RAG/长上下文等负载下高达 **75.8%–99%**（[[PrefixFlow-ATC26]] 表 1）。既有图内或算子内复用将前缀激活生命周期与全部后缀强绑定，阻塞了激活卸载、上下文并行（CP）均衡与流水线并行（PP）的 1F1B 调度（[[PrefixFlow-ATC26]] §2.2–§2.3）。
5. **位置依赖（PDC）与混合注意力（Hybrid Attention）的适配鸿沟**：严格前缀匹配无法复用非前缀位置的共享片段；而当生产模型（如 Qwen3.5、Ring-linear-2.0）将 75% 以上层替换为线性注意力（循环状态每层仅占 1 MiB）时，线性层既缺乏可拼接的逐 token KV 句柄，朴素状态相加又会遗漏后缀转移衰减（导致 **66.9%** 质量崩溃），且少数全注意力层的跨段修复受限于线性层不保存中间状态（[[HYPIC-ATC26]] §2–§3）。

---

## 核心机制与技术分类

围绕上述挑战，ATC 2026 的六篇核心论文（以及系统底层的 [[gKSM-ATC26]]）将前缀缓存从单一的“GPU 显存前缀表”演进为涵盖**调度成本建模、索引结构革新、生命周期协同、元数据伴生、训练态图解耦与代数精确组合**的多维技术体系：

### 1. 成本与负载感知的分级前缀调度（[[CacheSched-ATC26]]）

[[CacheSched-ATC26]] 指出，给定模型与批次构成，prefill 计算时间 $T_{prefill} = \tau(L_{seq}) \times L_{uncached}$、decode 时间与主机加载时间 $T_{load} = S_{prefix} / BW_{load}$ 均可通过实测有效硬件带宽准确预测（§3.2）。以此为基础，系统打破“有缓存必加载、匹配越长越好”的定式：
- **Worker 级 Batch-Matching（§3.3）**：以当前在途 GPU 批次的预测执行时间 $T_{budget}$ 作为异步 DMA 传输预算，折算最大可加载的主机前缀 token 数 $L_{load} = (T_{budget} \times BW_{load}) / M_{KV}$；匹配的主机前缀若超出 $L_{load}$，**超出部分放弃加载、交由 GPU 直接重计算**，彻底消除长传输导致的 GPU 空等。
- **集群级两级异构路由（§3.4）**：节点间基于周期快照近似未缓存成本，节点内通过实时探测精确区分 GPU 显存命中与主机 DRAM 加载（若目标主机通道满载则将加载等价计为全量重计算）。路由器以预测 prefill 成本构建可调候选池（$cost_i \le \theta \times min\_prefill\_cost$，默认 $\theta=1.1$），再从池内选队列最轻的 worker，同时消除传输拥塞与粘性热点。

### 2. 前缀同质性驱动的低开销批调度（[[Feather-ATC26]]）

[[Feather-ATC26]] 将**批内前缀同质性（Prefix Homogeneity）**确立为一等调度信号，以纯调度层插件形式同时解决 L2/DRAM 局部性破坏与树遍历 CPU 瓶颈：
- **Chunked Hash Tree（CHT，§4.2）**：将请求按固定块大小 $K$ 切分并计算累积 `xxHash-64` 向量，维护活跃批的 `Working Set`、所有活跃请求公共前缀最深节点 `Shared Prefix Tip`（LCA），以及以不在 `Working Set` 内的块数（missing count）为键的最小堆。借助反向索引增量更新与惰性删除，将候选查询 `FindBest` 复杂度压至 **$O(\log W)$**（$W$ 为等待请求数），CPU 调度耗时恒定在 GPU 执行时间的 **1% 以下**（比 SGLang `LPM`/`DFS-W` 低约 **1,000 倍**，§5.3）。
- **RL 自适应成批停止策略（§4.3）**：在离散状态 $(\hat{b}, \hat{\Delta}, \hat{w})$（当前批大小、加入候选导致的公共前缀损失、同深度可零损失入批等待数）上运行 Contextual Bandit（UCB），直接以实测 **decode 吞吐量**为奖励动态决策 `ADD` 或 `STOP`，无需硬件参数即可在“算力利用率（大异构批）”与“L2/DRAM 预取局部性（适度小同质批）”间在线收敛。

### 3. 运行时语义透传与分段 TTL 保护（[[MotifAgent-ATC26]]）

面向 LLM Agent 的重复工具调用间隙，[[MotifAgent-ATC26]] 基于**结构—语义分离**由运行时接管确定性局部工具图（Motif），并通过 `sglang_hints` 将结构状态透传给改造后的 SGLang 后端：
- **条件前瞻结构感知调度（SAS，§4.3）**：利用显式 Motif 阶段与连接表推断潜在下游调用 $B$，评估提前调度当前调用 $A$ 释放的 $B$ 与队列请求间的预期前缀共享净收益（扣除竞争兄弟子树的局部性折损），作为有界加分项叠加至 SGLang 原有 DFS 子树评分中（严格模式下仅当下游匹配真实排队请求才计分）。
- **分段优先级与 TTL 保留（`Layered`，§4.4）**：将提示词按页边界切分为稳定上下文（系统指令、工具 schema、Motif 稳定前缀）与任务特有动态证据（用户输入、单次工具观测），在 Radix-Tree 上按层级赋予权重与过期时间（如 2 秒 TTL）。显存受限时优先驱逐低优先级动态观测区间，既跨工具间隙护住高复用前缀，又避免粗粒度请求级锁定（`Soft`）引发的早驱逐恶化（早驱逐率从 `Soft` 的 5.13% 降至 **0.77%**，§6.6）。

### 4. 元数据伴生：PD 分离 MoE 的块粒度签名协同（[[ELDR-ATC26]]）

在 PD 分离式 MoE 服务中，[[ELDR-ATC26]] 解决了 Prefill 侧前缀缓存与 Decode 侧专家局部性路由的冲突（§4.4）：
- **与 PagedAttention KV 块同生命周期共索引**：在 GPU 预分配 `(block, MoE layer, expert)` 维度的 `int8` 张量存储未归一化专家激活计数（每块不超 6 KiB，占 KV Cache 不足 **1%**）。
- **零重算增量合成**：Prefill 写入 K/V 块时顺带累加激活计数；发生部分前缀命中时，直接将复用 KV 块的已有计数与新计算块逐元素相加，再经离线 IDF 加权、贪心层掩码与 L2 归一化重构完整 prompt 专家签名，随 KV 传输元数据回传路由器。块被驱逐重用时随 KV 块同步重置，无需单独维护前缀树或淘汰策略，使前缀缓存与局部性带路由（$\tau=0.1$）完全正交叠加。

### 5. 架构外延：训练时前缀缓存（[[PrefixFlow-ATC26]]）与混合注意力位置无关缓存（[[HYPIC-ATC26]]）

两篇工作分别沿**计算阶段（推理 $\to$ 训练）**与**匹配及模型范式（PDC 全注意力 $\to$ PIC 混合注意力）**拓展了前缀缓存的边界：
- **调度级训练时 KV 缓存（[[PrefixFlow-ATC26]] §3–§4）**：证明因果掩码下前缀与后缀的耦合边界由前向 $(K_1, V_1)$ 与反向梯度 $(gK_1, gV_1)$ 完备且紧致地刻画，且前缀反向对上游伴随量呈线性（梯度叠加原理）。系统据此将同组 rollout 拆解为 **Phase A（1 次前缀前向）$\to$ Phase B（$N$ 组独立后缀微批次并累加 $gK_1/gV_1$）$\to$ Phase C（1 次延迟前缀反向）**。Phase B 期间，非 KV 前缀激活 $\mathcal{A}_1$ 处于严格休眠态，可通过 `saved_tensor_hooks` 异步卸载至 pinned host 内存并在 Phase C 预取；结合 Rollout Routing Replay（MoE）、序列均衡分离与层间异步 pre-fetch（CP）及逐 stage 局部切换（PP），在实数域保持数学等价并将共享前缀正/反向从 $N$ 次降至 1 次。
- **混合注意力位置无关缓存（[[HYPIC-ATC26]] §4）**：针对线性层循环状态与全注意力层混合的模型，提出三项协同机制：（1）对每个片段双次递推缓存零初态终点状态与**段累积转移算子二元组 $(T_C, S_{C|0})$**，以常数时间按公式左乘累加精确合成任意片段链（仅增 **5.2%–6.7%** 首次前向开销，§6.3）；（2）诊断发现跨段全注意力偏差集中于片段起始 attention sink，仅在每个中间片段开头维护默认 $w=8$ 的**边界接缝窗口（Seam Window）**在线重算传播隐状态（同时顺带完成因果 `conv1d` 热身）并对全注意力 $K$ 做 RoPE 相位旋转对齐；（3）利用 Private/Public 双池协同，请求结束后保留 Private Pool 以优先延续传统 PDC 前缀路径，剩余冷片段则通过 **Scatter–Combine** 与 LPT 调度跨实例并行 prefill。

> **补充视角（驱动层透明去重）**：除上述引擎与调度层的显式前缀/片段复用外，[[gKSM-ATC26]] 在 CUDA 驱动层以 2 MB CUDA VMM 粒度通过“GPU `xxHash3` 稳定页扫描 + 跨特权 COW”透明消除单卡跨框架/跨实例物理显存冗余（在双 Qwen3-8B 实例中除 16.40 GB 权重外，额外捕获 **5.76 GB** 稳定 KV Cache 冗余，§4.3），从最底层与上层逻辑前缀缓存形成互补。

---

## 跨论文对比与演进张力

| 系统 / 论文 | 目标场景与阶段 | 诊断的核心瓶颈 | 核心机制与索引/状态原语 | 关键取舍维度 | 代表性量化收益 |
|---|---|---|---|---|---|
| [[CacheSched-ATC26\|CacheSched]] | 分级缓存集群推理（GPU + Host DRAM） | LPM 忽略 PCIe 加载代价引发传输阻塞与热点不均 | 解析性能模型；Batch-Matching（$T_{budget}$ 截断）；两级分层 Router（$\theta=1.1$） | 主机加载 vs. GPU 重计算；局部性 vs. 负载 | 吞吐超 SGLang 最高 **2.61×**；Goodput 超 Preble **4.30×**；消除 **9.8%–27.4%** GPU 停顿（§5） |
| [[Feather-ATC26\|Feather]] | 高前缀共享推理批调度（单卡 Decode 主导） | 异构混批破坏 L2/DRAM 预取；RadixTree CPU 遍历过慢 | $O(\log W)$ Chunked Hash Tree；UCB Bandit 自适应 `ADD/STOP` | 批大小 vs. 批内前缀同质性；CPU 开销 | 相对 `vLLM (FCFS)` 吞吐提 **4×–22×**；CPU 调度降约 **1,000×**（占 GPU **< 1%**，§5） |
| [[MotifAgent-ATC26\|MotifAgent]] | LLM Agent 工具调用与 Serving 协同 | 工具间隙被统一 LRU 误驱逐；无下游前瞻信息 | `sglang_hints` 透传；条件前瞻 SAS；Radix-Tree `Layered` 分段+TTL | 保护稳定前缀 vs. 显存早驱逐与并发周转 | `Layered` 将早驱逐率从 5.13% 降至 **0.77%**；覆盖率 65% 下 P50 延迟降 **42.6%**（§6） |
| [[ELDR-ATC26\|ELDR]] | PD 分离式 MoE 服务（Prefill 缓存 + Decode 路由） | 复用前缀跳过门控计算，破坏 Decode 专家签名重构 | 与 PagedAttention KV 块共索引 `int8` 激活计数；部分命中求和合成 | 签名重构零开销 vs. 块结构绑定与单块计数上限 | 激活专家少 **22.0%**；P50 TPOT 降 **5.4%–14.5%**，开缓存再降 TTFT **19.0%**（§6） |
| [[PrefixFlow-ATC26\|PrefixFlow]] | LLM RL 后训练（GRPO 等多采样 rollout） | 单图/单算子绑定前缀激活，阻碍卸载与 CP/PP 并行 | Phase A/B/C 三阶段分离；$K/V$ 与 $gK/gV$ 边界；休眠 $\mathcal{A}_1$ 卸载 | 调度解耦灵活性 vs. eager/拼接拷贝开销 | 长前缀 RL（约 95%）actor 加速 **6.1×**、端到端 **1.90×**；HBM 降 **20.3%–59.1%**（§5） |
| [[HYPIC-ATC26\|HYPIC]] | 混合注意力大模型服务（RAG / 长上下文 PIC） | 线性状态无法按 token 拼接，全注意力缺中间态修复，冷启动慢 | 二元组 $(T_C, S_{C|0})$ 组合；$w=8$ 接缝窗口；Scatter–Combine 并行 | 常数时间状态复用 vs. 接缝重算精度与双池内存 | 较 Prefix Cache p50 TTFT 降 **2.77×–4.05×**（均值 **3.25×**）；SLO QPS 提 **1.49×–1.85×**（§6） |

### 共识、演进与张力

1. **共识一：从“唯命中率论”转向“端到端成本与硬件微架构感知”**
   传统前缀缓存默认“命中即收益、越长越好”。[[CacheSched-ATC26]] 率先量化了当主机 PCIe 加载耗时超越计算窗口时的负收益，将部分匹配前缀降级为 GPU 重计算；[[Feather-ATC26]] 进一步证明即使 KV 已常驻 HBM，为了多凑一个前缀匹配而把同质批混为异构批，也会因 L2 Cache 失效和 DRAM 预取退化令吞吐腰斩；[[MotifAgent-ATC26]] 则证实无差别的请求级保留锁定（`Soft`）反而将任务 P50 延迟从 LRU 的 9.89 s 恶化至 10.07 s，唯有精细分段的 `Layered` 策略才能在保护关键前缀的同时维持显存周转（降至 9.61 s）。
2. **共识二：跨系统边界的元数据显式协同成为必经之路**
   前缀缓存不再是推理引擎内部封闭的哈希表：[[MotifAgent-ATC26]] 通过 OpenAI `extra_body` 将上层运行时状态与分段 TTL 边界下传给 Serving 层；[[ELDR-ATC26]] 将 MoE 门控计数嵌入 KV 块生命周期并在 PD 交接元数据中随 KV 传回路由器；[[PrefixFlow-ATC26]] 通过 Rollout Routing Replay 从推理采样阶段记录并向训练阶段透传前缀专家路由掩码，从而支撑无损的阶段级梯度复用。
3. **张力一：严格前缀（PDC）索引效率 vs. 位置无关（PIC）灵活性**
   [[Feather-ATC26]] 的 CHT 通过前缀起点累积块哈希将检测复杂度压至 $O(\log W)$，[[MotifAgent-ATC26]] 依赖 Radix-Tree 精确前缀路径做分段切分，二者在严格前缀场景下均极轻量，但面对系统提示微调或 RAG 多文档重排等非前缀位置复用场景完全失效。[[HYPIC-ATC26]] 以 $(T_C, S_{C|0})$、RoPE 旋转与 $w=8$ 接缝窗口彻底打通混合注意力的 PIC 路径，但代价是需由应用层显式插入 `PIC_SEPARATOR`、维护 Public/Private 双池（Dense 线性层如 Qwen3.5 的 $T_C$ 在公开/私有总缓存中占约 13.6%，§4.2），且小片段仍需回退至传统 PDC 路径。
4. **张力二：计算特征演进对“加载 vs. 重计算”与“前缀 vs. 后缀”红利的双向挤压**
   [[CacheSched-ATC26]] §6 前瞻指出，随着 Sparse Attention 与 Linear Attention 大幅压低 Prefill 访存计算比，从慢速主机 DRAM 加载大块 KV 对比 GPU 直接重计算的收益空间将收窄。然而 [[HYPIC-ATC26]] 的实测（§3.3）表明，即便在 75% 线性层、状态缩小 256 倍的 Qwen3.5-35B-A3B 上，100k token 冷请求在 TP-8 下仍耗时 **17.74 s**，前缀/片段缓存在超长上下文下依然是消除 TTFT 瓶颈的核心手段，只是缓存内容从全量 KV 浓缩为轻量的线性状态算子与少层接缝 KV。而在训练端，[[PrefixFlow-ATC26]]（§2.1、§5.4）揭示了另一种负载敏感性边界：在 RAG/视频理解等前缀占比 80%–99% 的任务中可获最高 **6.1×** actor 加速，但在长思维链数学/代码（Open-R1，前缀占比 2.3%–8.0%）与 SWE Agent（12.8%）等后缀主导任务上，任何前缀缓存均逼近 Amdahl 定律天花板。

---

## 开放挑战与局限

1. **分布式多卡与 PD 分离下的全链路联合建模缺失**：[[Feather-ATC26]] 的 L2 局部性红利与 RL 策略目前仅在单卡上验证，尚未延伸至 TP 跨卡切分与 PD 集群路由（§6）；[[CacheSched-ATC26]] 仅针对 PD 共置评估，未覆盖跨节点 EP 与 PD 分离场景，且多节点依赖周期快照导致 256 GPU 扩展时出现约 11% 的线性折损（§5.3.2、§6）；[[HYPIC-ATC26]] 的集群长稳压测限制输出 1 个 token，在长 Decode 并发场景下，Scatter–Combine 的跨节点 RDMA 流量与 Decode KV 传输及显存池间的资源竞争仍有待实证（§6.5）。
2. **离线校准假设与在线动态漂移适应不足**：多项系统仍依赖静态先验参数——[[CacheSched-ATC26]] 需对每个模型/GPU/TP 配置进行约 10 分钟离线带宽剖析（§3.2.2）；[[ELDR-ATC26]] 将 IDF 权重、层掩码与各 Decoder EP 排布固化于离线校准，且评估截断在 512 输出 tokens（§6）；[[MotifAgent-ATC26]] 依赖离线冻结的 Motif 库与固定 2 s TTL；[[Feather-ATC26]] 的 UCB Bandit 每次更换硬件或模型需约 100 秒冷启动探索，且在高度偏态前缀分布下的 P99 SLO 保证尚未充分量化（§5.4）。
3. **内核级与编译态的深度融合缺口**：[[Feather-ATC26]] 将纯调度插件与内核级前缀注意力 `PAT` 简单叠加后性能未能超越单用 Feather，同质批下内核算子如何重新协同设计尚未明朗（§5.2）；[[PrefixFlow-ATC26]] 原型将 Phase A/C 留在 eager 模式且在 Phase B 存在一次前缀/后缀 $K/V$ 拼接拷贝，限制了小 $N$ 短后缀场景收益，亟待与 `DualKV` 类原地读缓存融合算子结合（§5.4、§6）。
4. **新型模型结构边界与多租户安全隔离**：[[HYPIC-ATC26]] 的线性层内部 RoPE 重旋转公式仅适用于标量转移算子（对角或稠密转移算子与旋转矩阵不可交换，§4.2），且稀疏 MoE 路由器对跨段深层隐状态约 8.7%–8.9% 漂移引发的专家翻转敏感（在 Ring 模型上造成 3.29–3.44 分质量下滑，§6.2–§6.3）；[[PrefixFlow-ATC26]] 的梯度等价性依赖无 token 丢弃的 dropless MoE（§4.4）。此外，若在多租户云环境下尝试结合底层跨实例物理去重（如 [[gKSM-ATC26]] §5），包含用户 Prompt 的稳定 KV 页共享仍存在侧信道隐私风险，限制了可共享池的跨租户合并规模。
