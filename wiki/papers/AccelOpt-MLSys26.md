---
type: paper
title: AccelOpt：自我改进的加速器内核优化智能体
full_title: "AccelOpt: A Self-Improving LLM Agentic System for AI Accelerator Kernel Optimization"
venue: MLSys
year: 2026
source_pdf: "[[19ca14e7ea6328a42e0eb13d585e4c22.pdf]]"
source_md: "[[19ca14e7ea6328a42e0eb13d585e4c22.md]]"
tags: [kernel-optimization, llm-agent, beam-search, agent-memory, ai-accelerator, test-time-scaling, trainium]
updated: 2026-11-30
---

# AccelOpt：自我改进的加速器内核优化智能体

> **原题**：AccelOpt: A Self-Improving LLM Agentic System for AI Accelerator Kernel Optimization

## 核心问题与洞察

内核优化的收益极高但门槛也极高。论文给出的量化锚点是：NVIDIA 2022 年发布 H100 后，attention kernel 花了约一年才到理论峰值的约 37%，又花了一年到约 85%（§1）。GPU 尚且如此，新兴加速器更糟——Amazon Trainium 用 Python 内嵌的 NKI 编程，硬件与编程模型都还很新，开发者既没有成熟的优化 recipe，也没有足够的性能直觉。而一旦铺到大集群，一个次优 kernel 就是持续的算力与金钱浪费。

作者据此把问题重定义为两个约束下的搜索问题（§1）：其一，设计空间覆盖内存布局、并行方案与调度策略，极其庞大，而每次 LLM 查询都真金白银，因此探索必须**有策略地花预算**；其二，系统要能在探索过程中**自主积累优化洞见**，越跑越强，而不是每次从零开始。第二条是「self-improving」的实质含义，也是它与「让 LLM 反复采样写 kernel」的分水岭。

关键洞察写得很直白：**让智能体在自己的优化经验上学习**（§2.1）。两个机制支撑它——beam search 维护候选前沿、把最好的 kernel 顶到下一轮；optimization memory 把「慢 kernel → 快 kernel」的代码改动与可泛化策略蒸馏出来，注入后续轮次。这也是论文强调「不需要专家提供硬件相关优化知识、不需要预定义优化 recipe」的立足点。

另一个容易被忽略的洞察在评测侧：以往 LLM 写 kernel 的工作只报相对 baseline 的 speedup，而 baseline 选谁会让数字天差地别。NKIBench 因此为每个任务算出硬件的**理论峰值性能**，用「达到峰值的百分比」这一绝对标尺来定位系统在整个优化空间中的位置（§3.3）。

## 核心设计

### 1. planner–executor–summarizer 三体工作流

模仿人类专家的问题处理方式（§2.1，图 1、图 2）：

- **Planner** 读 ML 算子、baseline kernel、profiling 结果与历史经验，产出优化 plan（每个 plan 只允许一步优化）；
- **Executor** 把 plan 具体化为 NKI 代码并实际改写 kernel；
- **Summarizer** 对比慢/快 kernel 对，写出一句话级的通用优化策略，并抽取能代表该策略的代码片段（伪代码形式）。

图 3 给出一条真实 trace：planner 从 profiling 中判定访存是瓶颈→提出消除冗余计算→executor 做多层循环变换与张量布局调整→summarizer 蒸馏出「复用预计算结果」。

### 2. beam search：把「候选前沿」当作状态（§2.2，算法 1）

每轮迭代持有 B 个候选 kernel。对每个候选采样 N 个 plan，每个 plan 再采样 K 次执行尝试，一轮共生成 `B × N × K` 个 kernel。多 plan 保证策略多样性，多 attempt 则是对语法/语义错误做冗余，提高 plan 落地成功率。

候选选择函数 `β` 是设计要点：先在**每个 plan 组内**取最快的正确 kernel（保证每条探索方向都贡献出自己的最佳结果），再在这个代表池里按实测延迟取 top-B；若正确 kernel 不足 B 个，则用上一轮候选补位——这等于把更多采样预算动态倾斜给「怎么改都没提升」的难题。

### 3. optimization memory：正负改写都收（§2.3，算法 2）

记忆是一个容量为 `ExpN` 的队列，每轮最多追加 `TopK` 条经验，满了就丢最老的。每个经验项 = 慢/快 kernel 对 + summarizer 给的通用策略；为防止无关代码干扰 planner，代码片段被抽成伪代码。

两个来源都被收进来：baseline → 生成的更快 kernel（正改写），以及生成的更慢 kernel → baseline（负改写）。后者把「失败的尝试」也表达成一次性能提升，提供平衡信号。质量由加速比阈值 `tpos = 1.04`、`tneg = 1.15` 把关，多样性则由「按来源候选与 plan 分组、每组内挑性能离群点」保证。

需要注意作者自己的定性结论：记忆的价值主要在**成本效率**（同样效果少迭代），而不是把最优解推得更高——采样足够多时，beam search 单独也能达到相近最好成绩（§4.4）。

### 4. NKIBench：任务、profiling 服务与峰值模型（§3）

- **任务**：14 个来自真实 LLM 负载的 NKI kernel，初始版本主要由官方 Neuron 编译器生成，其中 4 个编译器没有实现的手写补齐。覆盖单算子（Matmul、BatchMatmul）、多算子链（Matmul+others、LoRA）与更大构件（GQA、Mamba block），含推理与训练两侧。
- **profiling 服务**：正确性用多个随机种子下 `||output − cpuref|| < tol × ||cpuref||` 检查（tol 逐任务单独设定）；性能只计执行时间、排除编译时间，多轮预热取平均并选波动最小的一轮；利用 Trainium 的 core 级与 machine 级并行，支持任务级与样本级（最多 `B × N × K` 个 kernel 同时 profile）并发，靠共享网络文件系统 + 中心化 manager 调度。
- **峰值模型**：基于 roofline，`TrafficMin` 取所有输入与输出张量字节数之和，matmul 的 FLOPs 记为 `FLOPsMM`、其余记为 `FLOPsVec`；非 matmul 指令被认为可以在 vector 与 scalar 引擎上并行，于是 `PeakVec` 直接取两个引擎峰值之和，「假设最好情况」（§3.3）。

## 关键证据

测试床：Trainium 1 用 `trn1.32xlarge`、Trainium 2 用 `trn2.48xlarge`（图 4）。主配置使用 Qwen3-Coder-480B-A35B-Instruct-FP8 作 executor，其余 agent 用 gpt-oss-120b；`tpos = 1.04`、`tneg = 1.15`、`TopK = 8`、`ExpN = 16`、`B = 6`、`N = 12`、`T = 16`（§4.1）。对照方法是 Claude Sonnet 4 的重复采样（test-time scaling 常规做法）。

- **总体**：NKIBench 上平均峰值吞吐占比从 **49% 提升到 61%**（Trainium 1）、从 **45% 提升到 59%**（Trainium 2），与 Claude Sonnet 4（thinking 模式）持平而**便宜 26×**（图 6、§4.1）。把 Claude Sonnet 4 装进 AccelOpt 也能比重复采样省 3.3×（表 3）。
- **对人类的对照**：Mamba 的 NKI tutorial 有三档人工版本（28.4%、30.1%、52.7% 峰值），AccelOpt 从 28.4% 的同一 baseline 出发做到 **54.6%**，是最好人工版本的 1.04×，且循环顺序与人类不同；RoPE 从 21.1% 做到 **29.6%**，相对人工参考 1.4×（§4.2）。
- **泛化到课程之外**：Stanford CS149 Fall 2025 用 AccelOpt 优化一个 NKIBench 之外的 Conv2D，从去年的参考实现 9.54% 峰值做到 **48.8%**，131 支学生队里 33.6% 做出了据其改造的加分题（§4.2）。
- **消融（图 13、图 14）**：beam search 单独优于重复采样；加上 memory 后达到同样 speedup 只需 13 轮（原 16 轮），省 16–17% 成本。Reflexion 风格 baseline 为 1.137×（USD 178.37），AccelOpt 为 1.235×（USD 139.00）——差距来自 Reflexion 对每个生成 kernel 都反思，而 AccelOpt 只对筛选后的组反思。
- **多样性是前提**：把 `B` 压到 1、`N` 提到 72 保持采样量不变时，带记忆 1.204× 反而低于不带记忆 1.229×，作者据此推断候选不够多样时记忆会限制优化（§4.4）。
- **饱和的三种成因（图 9–图 11）**：其一，第 7 轮就已到约 82% 峰值，探索仍在变（traffic efficiency 分布在第 10 轮还发生位移）但没空间；其二，baseline 已约 83% 峰值；其三，问题本身难——数据全部能放进片上、traffic efficiency 接近 100%，且归约维 `K = 64` 只有硬件原生归约维 128 的一半，用现有 NKI API 很难喂满 tensor engine。
- **跨平台**：在 H100 上对 FlashInfer-Bench 的 24 个 Triton kernel，用 gpt-oss-120b 取得相对最优 Triton baseline **1.27×** 平均加速，GQA decoding kernel 上峰值 **3.19×**（§4.6）。

## 隐含假设与批判性分析

1. **「self-improving」是 per-problem 的，不是系统级的。** 记忆按单个 kernel 的优化过程建立，论文在 §2.3 明确写道「把从一个 kernel 积累的记忆迁移到另一个 kernel，值得未来探索」。因此 49% → 61% 是 14 次相互独立的重启的平均值；系统本身并没有在跑完 NKIBench 后变得更强，这与「自主积累优化洞见、越跑越强」的叙事存在落差。

2. **峰值模型是手搭的 roofline，与被优化对象并不对齐。** `TrafficMin` 只计输入/输出张量字节，不计中间张量；`PeakVec` 直接把 vector 与 scalar 引擎峰值相加并声称「假设最好情况」。而 agent 在 prompt 里根本看不到峰值占比（§3.3 说直接给原始 profiling 结果）。于是 49% → 61% 是一个事后评分：AccelOpt 自己在 BatchMatmul+Softmax 上曾经为了消除 spilling 而额外插入一次 matmul（图 8 的 kernel b），这类改写正是会撞上「不可达的流量下限」的类型。

3. **正确性只有数值容差这一道关。** 判定标准是多随机种子下与 CPU 参考的相对误差小于逐任务手设的 `tol`，既不检查语义等价，也不报告 tol 的取值与敏感度。对本文展示的那类代数改写（`θ_{t−1} − γλθ_{t−1}` 化简、`reciprocal(sqrt(·))` 变 `rsqrt`）这或许够用，但一旦 agent 发现的是改变精度的路径，容差就成了唯一的守门人。

4. **超参是在成本约束下定的，而记忆的收益对此敏感。** 论文自陈「由于成本限制，广泛的超参调优被限制了」（§4.5），同时 `B = 1` 的实验显示记忆可能反而变差。这意味着 `TopK = 8`、`ExpN = 16`、`B = 6`、`N = 12` 这组配置是「在看到的曲线里挑的」，而「记忆提升成本效率」的结论只在候选足够多样的搜索预算区间内成立。

5. **范围被收窄到单核 kernel，成本口径也只算 token。** §4.6 明说本文只做单核 kernel、不含跨芯片通信，因此 61% 这个数字不对分布式训练/推理中占大头的 collective 说话。成本侧同样只按输入+输出 token 乘单价计费（Claude 的内部推理 token 不可见故不计），而支撑 240 组并发 profile 的 `trn1.32xlarge` / `trn2.48xlarge` 机队是另一笔持续开销，未被纳入「26× 更便宜」的对比。

## 关联脉络

- [[ML-Compilers-and-Kernels]]：这篇把「编译器/自动调优如何搜 kernel 空间」换成「LLM 迭代改写 + 记忆」，并用「峰值占比」这一绝对标尺替代传统的相对 speedup，是该概念页里评测口径演进的一个节点。
- [[Kernel-Scheduling]]：优化对象落在单 kernel 内部的 tile 尺寸、循环顺序、张量布局与流水，属于该概念页中「布局与调度搜索」这条线，而非跨 kernel 的图级融合。
- [[AI-Agent-Systems]]：planner/executor/summarizer 的分工与「经验记忆」是典型的智能体系统结构；本文的特殊之处是把 test-time learning 用在代码优化而非任务求解上。
- [[Hippocampus-MLSys26]]：同批次论文同样把「记忆」当成系统一等公民，原文里它是一座面向智能体的记忆模块，收益体现为检索延迟降 31×、token 用量降 14×，而 AccelOpt 的记忆是跨轮次传递的优化经验。
- [[FlashAgents-MLSys26]] 与 [[AgenticCache-MLSys26]]：这两篇分别从多智能体交接的 token 级流式重叠、以及计划转移的缓存复用入手压低每步 LLM 开销，与 AccelOpt「把 LLM 调用当稀缺预算来花」的取向同源，但作用层一个是 serving 运行时、一个是离线 kernel 生成。
