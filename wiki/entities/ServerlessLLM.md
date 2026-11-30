---
type: entity
title: ServerlessLLM
kind: system
aliases: ["ServerlessLLM"]
tags: [serverless-llm, llm-serving, cold-start, model-loading, gpu-scheduling]
updated: 2026-11-30
---

# ServerlessLLM

**ServerlessLLM** 是面向 Serverless 大语言模型（LLM）推理的代表性系统与集群调度基线。其核心围绕「降低模型冷启动加载开销」展开设计：通过本地多级存储检查点加载、主机侧内存缓存与流水线传输加速模型权重从存储/主机内存进入 GPU 显存的过程，并在集群层采用利用权重局部性（weight locality）的调度与实时迁移（live migration）策略，减少跨节点冷加载与并发启动延迟。在底层推理执行上，常以 [[vLLM]] 等推理引擎作为执行后端。

在 **ATC 2026** 收录的多篇 Serverless LLM 推理与基础设施论文中，ServerlessLLM 既被广泛用作冷启动加载优化与权重局部性调度的**标准对比基线**，也作为揭示「权重加载之后/之外新瓶颈」的**参照系与互补对象**。

在 **OSDI 2026** 的 7 篇引用中，ServerlessLLM 的角色再次位移：它不再是「被比较的系统」，而是**被吸收的组件**（[[BatchGen-OSDI26|BatchGen]] 直接复用其内存映射检查点格式）与**被加速的对象**（[[Umap-OSDI26|Umap]] 把权重加载推到存储原语层），且唯一给出直接对比的[[Prism-OSDI26|Prism]] 判定它在四个基线中 **TTFT SLO 达成率最差**。

---

## ATC 2026 论文中的对比、批判与演进

| ATC 2026 论文 | 与 ServerlessLLM 的关系 | 核心批判或互补定位 | 关键对比数据 |
|---|---|---|---|
| **[[gKSM-ATC26]]** | 核心调度与显存效率基线 | 指出调度层权重局部性无法跨框架或跨衍生微调模型共享物理显存，导致同节点严重冗余 | 集群 70%（约 2000 GB）重复显存；gKSM 在 4 卡降显存 **59.8%**，2 节点服务率 **99.97%** vs. **26.9%** |
| **[[IgniteServe-ATC26]]** | 冷启动优化基线与互补系统 | 指出权重加载加速后，串行模型编译与 [[CUDA-Graph]] 捕获成为新的冷启动主导瓶颈 | 全冷态平均启动延迟较 ServerlessLLM 降 **65.4%**；缓存驻留状态下仍降 **46%** |
| **[[Festina-ATC26]]** | 能耗与空间共置调度基线 | 指出仅追逐吞吐与延迟、锁定高频点且忽视多模型频率偏斜的共置策略会造成严重能耗浪费 | ServerlessLLM 归一化能耗最高达 Festina 的 **1.56×**；SLO 达成率落后最多 **27%** |
| **[[HybridFaaS-ATC26]]** | 扩缩容谱系参照对象 | 归类为“多级存储加速冷启动 + 纯副本扩缩容”，指出纯 DP 副本在单卡共置多模型时的显存墙局限 | 以最小 TP + 均衡 PP + 突发 DP 替代纯副本换入换出 |
| **[[CacheFS-ATC26]]** | 单机加载 vs. 集群缓存对比 | ServerlessLLM 侧重单机本地多级存储检查点加载，CacheFS 将模型权重缓存拓展至跨节点 P2P 内存协同 | 通过跨节点内存协同与主动 `preload` 降低大规模弹性扩容读耗时 |

---

## 核心讨论与系统局限拆解

### 1. 显存层：权重局部性调度难以消除物理显存冗余（[[gKSM-ATC26]]）
[[gKSM-ATC26]] 基于阿里云真实 Serverless 推理数据集（§2.1–§2.2）指出，即便采用 ServerlessLLM 这类利用权重局部性的集群调度策略，仍会在集群范围内积累高达 **2000 GB（约 70% 重复率）** 的重复显存，暴露出调度层方案的三重结构性局限：
- **无法跨推理框架共享**：运行在 [[vLLM]]、[[SGLang]]、TensorRT-LLM 等不同框架上的同款模型无法在调度层合并批处理或共享权重。
- **无法捕获部分权重重叠**：大量衍生微调或多模态模型共享同一基座模型（如 Qwen3-8B 衍生模型可共享 15.2%–81.6% 权重），按整模型粒度的局部性调度无法感知此类局部冗余。
- **迁移损害隔离与尾延迟**：依赖实时迁移会引入上下文传输停顿并削弱实例间隔离性。

在实验对比中（4× A100 80 GB，§4.2.1 & §4.4）：ServerlessLLM 的显存占用达 **96%–97%**，而驱动层 2 MB 页面去重方案 `gKSM reuse-aware` 在 2 卡与 4 卡配置下分别减少 **59.0%** 与 **59.8%** 显存占用；在 2 节点（每节点 8× A100）集群仿真中，ServerlessLLM 的请求服务率仅为 **26.9%**（gKSM 达 **99.97%**），资源均衡比（计算利用率 / 显存利用率）随节点增加滑落至 **0.150**（gKSM 保持在 **0.436–0.472**）。

### 2. 启动路径：解决权重加载后暴露出推理优化瓶颈（[[IgniteServe-ATC26]]）
[[IgniteServe-ATC26]] 将 ServerlessLLM（结合 BlitzScale、HydraServe 等）定位为解决「让模型可运行（权重加载）」阶段的正交互补工作（§1、§7），并在基于 `vLLM` V1 后端的 8× A100（40 GB）九模型测评中将其设为关键冷启动基线（§5.1，图 14）：
- **全冷态（Uncached）**：IgniteServe 较 ServerlessLLM 平均降低 **65.4%** 的启动延迟。
- **缓存驻留（Cache-resident）**：即使模型权重已驻留主机内存且存在编译产物，IgniteServe 较 ServerlessLLM 仍可降低 **46%** 的启动延迟。原因在于权重加载瓶颈被压低后，串行的编译元数据恢复与校验、运行时绑定以及全量 [[CUDA-Graph]] 捕获等推理优化阶段仍暴露在启动关键路径上（如 Qwen3-14B 上此类残余开销仍达约 20 秒）。

### 3. 能耗、并行与跨节点扩展定位（[[Festina-ATC26]]、[[HybridFaaS-ATC26]]、[[CacheFS-ATC26]]）
- **能耗与 SLO 权衡（[[Festina-ATC26]]）**：在 8× H100 多模型共置实验中，作为不感知 DVFS 与频率偏斜的共置基线，ServerlessLLM 的端到端归一化能耗最高达到 Festina 的 **1.56×**（对应 Festina 相对其节能约 35.9%），且 SLO 达成率最高落后 **27%**（§4.2.1–§4.2.2，图 10–11）。
- **弹性并行与集群存储边界（[[HybridFaaS-ATC26]]、[[CacheFS-ATC26]]）**：[[HybridFaaS-ATC26]] 指出仅靠本地加速加载与纯数据并行（DP）副本扩缩容受限于单卡显存容量，需引入动态流水线并行（PP）与张量并行（TP）协同压缩单卡占用；[[CacheFS-ATC26]] 则进一步对比指出，ServerlessLLM 聚焦单机本地多级存储检查点加载，而面对集群级突发扩容时仍需跨节点 P2P 内存协同缓存消除远端回源瓶颈。

---

## OSDI 2026 论文中的角色总览

| 论文 | 与 ServerlessLLM 的关系 | 涉及机制 | 核心发现与关键数据 |
|---|---|---|---|
| [[Prism-OSDI26\|Prism]] | **唯一直接对比基线**（时间共享/换入换出路线代表） | 无服务器式换入换出 + 按 checkpoint 局部性选择最快启动节点 | 四基线中 **TTFT SLO 达成率最差**，因为「完整冷启动仍主导请求延迟」；且允许无界 batch 使 P99 TPOT 最差。Prism 在 18 个 1B–8B 模型场景只用 **4/5 张 GPU** 就达 99% TTFT+TPOT，而所有基线 8 卡仍不达 99% TTFT（§7.2） |
| [[BatchGen-OSDI26\|BatchGen]] | **组件复用（非基线）** | 复用其内存映射检查点格式以适配 spot 实例寿命，另加 2 MB 大页 | TB 级 KV 池初始化从**分钟降到秒**；该组合仅作为工程积木出现，不再是被批判对象（§5.6） |
| [[Umap-OSDI26\|Umap]] | **上游加速对象（正向）** | 文件后端矩阵 mmap（vLLM 权重初始化的默认姿势） | vLLM 权重加载比 mmap-IO 快 **2.3×**、接近纯内存；作者明确点出这正是 ServerlessLLM 那类冷启动优化的落地场景 |
| [[Nixie-OSDI26\|Nixie]] | 互补关系（非对抗） | 应用感知的组件卸载 | Nixie 明确二者互补：ServerlessLLM/Prism/Aegaeon 走 KV 级选择性重载，Nixie 覆盖无 KV cache 的扩散/修图/视频负载 |
| [[RollArt-OSDI26\|RollArt]] | 只作为血缘引用 | — | 仅被引为「serverless 推理的低延迟先例」，**无任何量化对比** |
| [[Murakkab-OSDI26\|Murakkab]] | 只作为血缘引用 | 单模型弹性与抢占 | 被列为其动态资源可用性实验的相关工作，**无直接对比** |
| [[GraCE-OSDI26\|GraCE]] | 谱系参照 | 预捕获图 + 物化/恢复 | 关注 CUDA Graph 的**持久性**，与 GraCE 的「更广、更高效地部署」互补，无量化对比 |

### 4. OSDI 2026：从「冷启动基线」退化为「一个组件」

ATC 2026 对 ServerlessLLM 的使用方式是「给出百分比」（gKSM：服务率 26.9% vs 99.97%；IgniteServe：启动延迟 −65.4%；Festina：能耗 1.56×）。OSDI 2026 把这个模式拆成了三件不同的事：

- **被吸收为格式**：[[BatchGen-OSDI26]] 直接复用它的内存映射检查点格式（并配 2 MB 大页把 TB 级池初始化从分钟降到秒），说明「权重 mmap + 快速加载」已经从系统卖点沉淀为通用积木。
- **被下推到存储原语**：[[Umap-OSDI26]] 在分离式存储上重建 mmap，令 vLLM 权重加载比 mmap-IO 快 **2.3×**；作者本人把「ServerlessLLM 的 vLLM 权重加载冷启动优化」列为该 2.3× 的落地场景。即 ATC 2026 的瓶颈层在 OSDI 2026 又被向下推开了一层。
- **被判定为错误的时间共享**：[[Prism-OSDI26]] 唯一的直接对比结论是「因为完整冷启动仍主导延迟」，ServerlessLLM 的 TTFT 达成率在四基线中最差，且无界 batch 抬高 P99 TPOT。它与 ATC 2026 的 [[IgniteServe-ATC26]] 结论互为补充：IgniteServe 证明权重加载被压低后，编译与 CUDA Graph 捕获会成为启动新主项；Prism 则证明即使只看「换入换出」本身，在 TTFT SLO 低至 **0.04–0.13 s** 的场景下也根本不可行。

### 5. 与 ATC 2026 结论的印证与反转

ATC 2026 对 ServerlessLLM 的三条批判在 OSDI 2026 全部**未被反驳**（跨框架显存不可共享、加载后仍有优化阶段瓶颈、能耗不感知），但**问题域被绕开了**：Prism 用显存气球（kvcached）把「是否换出模型」从一个调度决策降为一个物理页回收动作，模型本身常驻引擎池的虚拟地址空间与分布式上下文，激活 1B–8B 只需 **0.7 s**；BatchGen 则把加载降级成格式问题。

由此出现一个值得记录的反转：ServerlessLLM 的两大核心机制——**权重局部性调度**与**实时迁移**——在 OSDI 2026 没有任何一篇论文复用或与之对比；真正被继承的是最不起眼的一项（检查点文件格式）。对照 ATC 2026 中 gKSM 对「实时迁移损害隔离与尾延迟」的批判，可以给出一个较强的解读：**调度层的权重局部性假设已被 runtime 层的显存虚拟化取代**。但需保留两点限定：（1）Prism 的评测是 58 个 ≤70B 模型、全部可装入单卡或 TP=4/8 的集合，未覆盖 cross-node 模型迁移；（2）ServerlessLLM 在真实 serverless 平台（函数级、无状态、请求稀疏）仍可能是更自然的形态，而 OSDI 2026 的 Prism/BatchGen 都是常驻服务场景。

---

## 关联概念与系统

- **领域概念**：[[Serverless-Computing]]、[[CUDA-Graph]]、[[LLM-Serving]]
- **底层引擎与相关系统**：[[vLLM]]、[[SGLang]]
- **ATC 2026 相关论文**：[[gKSM-ATC26]]、[[IgniteServe-ATC26]]、[[Festina-ATC26]]、[[HybridFaaS-ATC26]]、[[CacheFS-ATC26]]
- **OSDI 2026 相关论文**：[[Prism-OSDI26]]、[[BatchGen-OSDI26]]、[[Umap-OSDI26]]、[[Nixie-OSDI26]]
