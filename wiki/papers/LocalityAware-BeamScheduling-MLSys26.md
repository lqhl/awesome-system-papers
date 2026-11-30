---
type: paper
title: "Locality-Aware Beam Scheduling：消费级 GPU 上测试时计算的局部性感知 beam 调度"
full_title: "Locality-Aware Beam Scheduling for Efficient Test-Time Compute with a Consumer-Grade GPU"
venue: MLSys
year: 2026
source_pdf: "[[44f683a84163b3523afe57c2e008bc8c.pdf]]"
source_md: "[[44f683a84163b3523afe57c2e008bc8c.md]]"
tags: [kv-cache, test-time-compute, offloading, consumer-gpu, beam-search, memory-tiering]
updated: 2026-11-30
---

# Locality-Aware Beam Scheduling：消费级 GPU 上测试时计算的局部性感知 beam 调度

> **原题**：Locality-Aware Beam Scheduling for Efficient Test-Time Compute with a Consumer-Grade GPU

## 核心问题与洞察

在消费级 GPU 上做单 batch 推理时，KV cache 长期不是主角：它通常不到模型权重的十分之一，所以已有的 offloading 研究几乎都在压权重（§1）。test-time compute（TTC）把这个前提推翻了。step-wise beam search 每条候选路径各自持一份 KV，内存随路径数线性增长；作者在 RTX 4090、OPT-6.7B、序列长度 2048 上实测（图 4a）：16 条 beam 时 KV 已占总显存 55% 以上，32 条超过 70%，64 条超过 80%。一旦总量越过 24 GB 显存，layer-wise offloading 开始把 KV 换到 host，host–device 搬运的停顿在 64 beam 下占到总运行时的 85%（图 4b）。图 5 进一步确认瓶颈位置：每个 step 的平均延迟原本平稳，在 KV 超过显存容量、触发 offload 之后陡然上升。

替代方案都不对症。KV 稀疏/淘汰（H2O、InfiniGen 一类）建立在"token 重要性随距离衰减"的长上下文假设上，TTC 的序列短、每步都在换候选，失效；数据中心的多卡方案依赖 NVLink/InfiniBand，消费级机器没有；量化与剪枝只缩参数，不解决随路径数增长的状态（§1、§6）。

作者的切入点是把**执行顺序**当成一等优化维度。step-wise beam search 在每个 step 内先对每条 beam 展开多个 token（beam width），再做打分与剪枝（图 3），因此 step 内各 beam 的推进顺序可以任意重排而不改变搜索结果。顺着这个自由度，论文识别出两种局部性（§4.1、图 6）：

- **inter-token 局部性**：同一 step 内，同一条 beam 的连续 token 访问的 KV 几乎完全相同，因为生成第 j 个 token 要用该 beam 之前所有 token 的 KV 累积。
- **inter-beam 局部性**：跨 step 看，共享前缀的 beam 之间存在大量重叠的 KV 段，重复搬运纯属浪费。

一句话概括设计意图：不要减少要用的 KV，而是让同一段 KV 在被驱逐前被尽可能多地用完。

## 核心设计

### 1. beam group：把调度单位从 token 换成 group

核心机制是 beam group：KV 合起来能装进当前显存预算的若干 beam 组成一组，整组一口气推完一个 step 再驱逐（§4.1、图 6c）。论文给的算例是预算 4 GB、每 beam 需 0.6 GB 时可成一组 6 条，12 条 beam 就排成两组。

作者用一个解析模型量化收益（§4.1 式 1–5）。token-by-token 策略下，被驱逐的 KV 每个新 token 都要重载一次；beam scheduling 下每组每 step 只搬一次。图 7 给出该模型的结果：OPT-6.7B、序列 2048、为 KV 预留 7 GB 时，64 beam 的总搬运量从 baseline 的 53,012 GB 降到 step 长 32 / 64 / 128 对应的 2,052 / 1,044 / 540 GB。搬运量随 beam 数与 step 长同时放大，这正是方法的价值区间。

组大小 `#Beam` 无法事先确定：临时张量与预留 buffer 让运行中可用显存一直在变，所以每个 decoding step 都向 GPU runtime 查询当前显存占用，再按剩余预算决定这一轮放几条 beam（§4.1）。

### 2. 组内选谁：贪心最大前缀重叠

组内成员的选择服务 inter-beam 局部性（图 8）。若把前缀相同的 beam 分到不同组，重叠的 KV 段会被重复搬多次。精确最优分组要枚举所有分配，搜索空间随 beam 数指数增长，因此用贪心（Algorithm 1）：从任一未分配 beam 开始，反复加入与当前组前缀 KV block 交集最大的 beam，直到达到组大小上限，然后对剩余 beam 重复。判定重叠用的是 token 级 KV block 索引集合的交集大小。

### 3. Balanced Grouping 与预取（§4.2）

预取本身有代价，这是设计里最实在的取舍。要预取就得留显存做 prefetch buffer，留了显存每组能装的 beam 就变少，组数变多。而按组执行意味着同一层序列的 kernel 要启动 m 次（每组各有自己的输入张量），并且 CUDA 每个 kernel 结束后片上 cache 与寄存器释放，后一组必须从 DRAM 重新加载同一批权重。组越多，这两项开销越重。

因此论文不去最大化每组装载量，而是保持最少轮数 ⌈N/B⌉ 不变、把 beam 尽量平均分配：GPU 一轮能装 7 条、共 16 条 beam 时，最少 3 轮，于是分 [5, 5, 6] 而不是贪婪的 [7, 7, 2]。这样轮数不变（kernel 启动次数不变），每组都留出 B − |Gi| 的空间用来预取下一组的 KV。作者承认均匀分组会略微削弱组内局部性，但实测预取收益更大（§4.2）。

offloading 按组触发：组内新生成的 KV 在解码过程中持续写回 host，保持两侧同步，一组跑完再切换。

值得一提的克制之处：全文没有做 KV 量化、没有做 token 淘汰、也没有改 attention kernel。改动面只有「谁先跑、和谁一起跑、何时预取」，因此它与任何降低单条 KV 体积的方法都正交，这也是它能在三种不同模型架构上都拿到一致加速的原因。

## 关键证据

测试床（§5.1）：Intel i9-14900KF + NVIDIA RTX 4090（24 GB）+ 128 GB DDR4，PCIe Gen4 x8；模型 OPT-6.7B、LLaMA-2-7B、Qwen-7B（三者权重都能装进显存）；prompt 固定 128 token、生成 1920 token；总 beam 4–64，beam width 2、beam size 2–32；step 长 32 / 64 / 128。对比三条路径：In-GPU（全驻显存，部分配置 OOM）、layer-wise offloading（baseline）、本法。

- **端到端加速（图 9，对 layer-wise offloading）**：OPT-6.7B 3.39×–9.72×，LLaMA-2-7B 3.60×–8.74×，Qwen-7B 4.17×–7.99×。小 beam 时各方案几乎重合，因为 KV 还装得下、不触发 offload；收益随 beam 增大单调放大。
- **step 长的影响**：更长 step 让每组在被驱逐前推进更远，收益更大；三个 step 长度里 128 最好（图 9、图 10a）。
- **搬运量削减（图 10a）**：OPT-6.7B、64 beam，只利用 inter-token 局部性就把搬运量压到 baseline 的 3.7% / 1.8% / 0.9%（step 32 / 64 / 128），整体超过 95% 的削减，与图 7 的解析模型趋势一致。
- **前缀复用（图 10b）**：单独打开 inter-beam 局部性带来超过 2× 的搬运量下降。
- **I/O 占比（图 11）**：layer-wise offloading 下 I/O 占 70%–90%；本法把它压到 15% 以下，计算重新成为主导。OPT-6.7B、64 beam 时从 86% 降到 10%。
- **消融（图 12，step 长 32）**：只用 inter-token 局部性即把 I/O 时间降到 baseline 的 5%–10%；加预取进一步下降；再加 inter-beam 后部分配置降到 2% 以下。
- **换硬件（图 13）**：RTX 3080 Ti（12 GB）上换 OPT-2.7B 与 Qwen-4B，最高 6.85× 与 3.52×。OPT-2.7B 收益更大，因为模型更小、留给 KV 的显存更多，分组与预取的空间更宽。
- **数字的对照对象**：所有加速比的分母都是 layer-wise offloading，In-GPU 只是不触发 OOM 时的理想参考，不能读成相对全驻显存的增益；图 10 与图 12 的搬运量、I/O 时间同样归一化到 baseline，绝对 GB 与秒只出现在柱状图标注里。

## 隐含假设与批判性分析

1. **"权重常驻"是被显式写进结论的边界条件**。§7 直接写明本工作假设模型权重装得进显存。这恰恰是 3.4–9.7× 成立的关键：7B 级 FP16 权重占掉约一半的 24 GB，剩下不到 10 GB 给 KV，才让 KV offload 成为唯一矛盾。一旦权重也要 offload（PowerInfer、llama.cpp 的路线），组大小、预取 headroom、甚至"每步查一次剩余显存"的决策频率都要重做。论文把权重与 KV 的联合显存分配列为未来工作。
2. **按组执行的计算效率损失没有被单独计量**。一个组是整条层序列跑一遍，意味着跨 beam 的 batch 维度被拆散：原本 24 条 beam 可以合成一次大 GEMM，现在被切成若干组各做一次小 GEMM，算术强度下降，权重还要重复从 DRAM 加载。论文用 balanced grouping 把组数压到最少来缓解，但 3.39–9.72× 是"少搬 KV"与"计算模式变差"两件事的净结果，文中没有把后者拆出来。读者无法判断在 PCIe 更快、显存更大的机器上这个净收益还剩多少。
3. **负载形状偏窄，且固定得过于整齐**。prompt 恒为 128 token、输出恒为 1920 token、beam 4–64、step 32/64/128。TTC 的另一半形态是长题干加短输出（数学/代码推理题），或者多次重打分（verifier、PRM）。那时 prefill 的权重带宽会重新变成主项，本方法的适用面会收窄。作者也把集成 verifier/PRM 写进未来工作。
4. **图 7 的 GB 数是解析模型输出，不能当作实测**。caption 明确写的是 theoretical，且固定了 OPT-6.7B、2048 序列、7 GB KV 预留。53,012 GB → 540 GB 的对比建立在"搬运量正比于字节数、且按顺序整段搬"的假设上，忽略了 PCIe Gen4 x8 只有约 16 GB/s 峰值、小块分散 DMA 的达成率远低于峰值这些现实。实测只给了归一化比例（图 10），两类证据不能互相顶替。
5. **前缀重叠的判定假设了 token 索引与物理页的一致对应**。贪心分组比较的是 token 级 KV block 集合的交集。这要求底层 KV 分配（paged KV、共享页、写时复制）在 token 索引层就能准确反映出哪些物理页真能省下一次搬运。若框架层做了页共享或惰性复制，索引层的重叠可能高估实际可复用字节。论文没有给出这一层的实测校验。
6. **baseline 只有 layer-wise offloading**。图 9 里的 In-GPU 是上界参考，不算竞争方法。同为 TTC KV 优化的并发工作 FastTTS（基于 vLLM，§6 提及）没有进实验；论文论证 KV 稀疏不适配 TTC 短序列，但同样没有实验对照。因此"首个系统性指出并处理 TTC 的 KV 瓶颈"成立，"已知方案里最优"仍未被跨范式验证。

## 关联脉络

- **在 [[KV-Cache]] 的问题谱系里的新位置**：既有工作把 KV 当作"随上下文变长"的负担，本篇指出 TTC 让它变成"随探索宽度变宽"的负担，管理手段从压缩/淘汰转为调度。这条线索与显存层级管理直接相关：[[Memory-Tiering]] 里的搬运代价模型（带宽 × 字节数）在本篇里被替换成"每 step 每组的往返次数"，性质从容量问题变成次数问题。
- **与数据中心侧的对照**：[[LLM-Serving]] 的优化目标是吞吐与显存复用（连续批处理、分页、前缀共享），本篇的约束是单 batch 低延迟加 PCIe 带宽，所以"少搬一次"比"多塞一条请求"重要得多。同样的局部性观测在数据中心会被批处理掩盖，在端侧才成为主收益。
- **同批次对照（端侧显存受限）**：[[PipelinedSharding-MLSys26]] 同样是"按显存预算调度搬运"，但它切的是权重与激活的亚层流水（TTFT 6.7×、TPS 30×），本篇切的是 beam 组的执行顺序。两者的问题结构相同（预算内重排搬运），对象互补：一个管权重，一个管 KV，正好对应第 1 条批判指出的联合优化缺口。
- **同批次对照（kv-memory 方向）**：[[MAC-Attention-MLSys26]] 从另一侧降低 KV 重读（复用相似查询的注意力结果，128K 延迟降超 60%），[[OPKV-MLSys26]] 把可召回稀疏以插件方式接进分页 KV 管理（高批次召回开销线性涨，解码吞吐高 1.3–1.8×）。三篇共享同一个判断：KV 字节数是端侧与长上下文服务的一阶成本；差别在于本篇不动 KV 内容，只动搬运顺序。
- **[[Prefix-Caching]] 的微观版本**：前缀缓存复用跨请求的字面前缀，本篇的 inter-beam 局部性复用同一 step 内跨 beam 的字面前缀，机制上都是"按重叠度做分组"，但粒度在 token block 级、生命周期只有一个 step。
