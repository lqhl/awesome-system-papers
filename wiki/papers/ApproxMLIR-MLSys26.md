---
type: paper
title: ApproxMLIR：复合 AI 系统精度感知编译
full_title: "ApproxMLIR: An Accuracy-Aware Compiler for Compound ML Systems"
venue: MLSys
year: 2026
source_pdf: "[[a5771bce93e200c36f7cd9dfd0e5deaa.pdf]]"
source_md: "[[a5771bce93e200c36f7cd9dfd0e5deaa.md]]"
tags: [mlir, approximate-computing, compiler, autotuning, rag, compound-ai-systems]
updated: 2026-11-30
---

# ApproxMLIR：复合 AI 系统精度感知编译

> **原题**：ApproxMLIR: An Accuracy-Aware Compiler for Compound ML Systems

## 核心问题与洞察

复合 AI 系统的两部分天然可近似：ML 组件（LLM）是概率模型，非 ML 组件（检索、工具）是启发式算法（§1）。但它们**由完全断裂的工具链编译与部署**——ML 侧走 JAX，非 ML 侧走 C/C++ 与 Polygeist，各有自己的 IR、运行时与优化 pass。结果是：想在端到端系统上统一调精度，找不到任何一个「集中的位置」可以下手。

论文把四条已有路线逐一点破（§2.1、§8）：
- 在 LLVM IR 层统一（ApproxHPVM、ApproxTuner）：太低了，张量运算已变成指针算术，矩阵乘退化成循环嵌套，高层的可优化结构丢失。
- 把近似做成 MLIR 现有 op 的属性：太侵入且表达力不够——tiling、bufferization 这类标准 pass 会静默丢掉属性；属性也无法表达「一块区域的近似作用域」或运行时动态决策。
- 纯静态近似：无法利用输入特征与运行状态，而复合系统的误差会被状态放大或抑制。
- MLIR 自身的空白：多级基础设施已经有了，却没有近似抽象；早期精度感知编译器早就提出过 knob 与源码注解，但这些抽象至今未进入 MLIR，也未跨 ML/非 ML 统一过。

四条缺陷指向同一个结构问题：近似信息没有「家」。它要么寄生在某个具体 IR 的属性上（会被优化 pass 丢弃），要么被压到某个具体后端（丢掉高层语义）。

**关键洞察**：近似需要分成「管理」与「实现」两件事，并且管理必须是一等公民的 MLIR 方言。`approx` 方言只暴露四类操作——`approx.knob`（与外部自动调优器的接口）、`approx.decision_tree`（何时近似）、`approx.transform`（怎么近似）、`approx.try`（try-check-recover 安全网）——于是自动调优器只需理解这个方言，无需理解 `scf.for`、`stablehlo.dot` 等具体 op，搜索问题与编译问题被解耦（§4.1）。副作用是这些操作作为显式 op 会一直存活到被 `approx-opt` 主动 lowering，不会被中间 pass 丢弃。

## 核心设计

### 1. 方言层：把「何时」与「怎么」拆开（§4.2）

`approx.transform` 承载实现细节：`transform_type` 指定策略，`transform_value` 指定强度（如 0 精确、1 温和、2 激进）。它本身不做任何变换，实际改写由对应的 MLIR pass 完成，因此新增一种近似只要加一条 rewrite 规则，不需要新 op。

`approx.knob` 承载搜索接口：`id`、`params`（编码后的调优信息与变换选择）、`transform_types`（可接受的策略集合），是一个带 `approx.yield` 的区域，把待近似的代码圈进作用域。`approx.decision_tree` 承载动态性：`runtime` 指向用户写的状态函数，`thresholds` 与 `decisions` 定义分支，`transform_type` 指定每个分支用哪种策略。因为「管理」与「实现」解耦，decision tree 的 lowering 只需实现一次，与具体策略无关。

`approx.try` 提供安全网：一个用户定义的 check 区域（返回 i1）加一个 `recover` 兜底函数，用来拦截近似结果导致的不合法输出，避免误差跨组件传播（§4.2.2）。

### 2. 工具链：注解 → 调优 → 降级 → 后端（§5）

源码注解有三种形态：C/C++ 的结构化注释 `// @approx:decision_tree {...}`、等价语义的 `#pragma approx`（支持反斜杠续行）、以及 ML 侧的 Python API `approx.Knob(kernel=..., decision_tree=approx.DecisionTree(...))`。注释字段统一为四项：runtime 函数名、threshold 区间、decision 值、transform type。

编译流程是四步：注解转成 `approx.knob` 并把目标区域 hoist 进其 body；解析所有 knob 组成配置数组交给 OpenTuner，试出的配置编码回 `params`；解码 `params` 生成 decision tree 并降级为标准 MLIR 控制流（`scf.index_switch` 一类的分支）；最后在分支内应用具体近似。非 ML 侧的 `approx.transform` 由 rewrite 规则就地改写父区域（如修改循环步长做 loop perforation），ML 侧则为每个近似版本编译出独立 artifact，由 `approx-runtime` 在运行时分派。后端分别是 LLVM（非 ML 部分）与 IREE（ML 部分，产出 Python artifact）。

实现里落地了三种近似策略：loop perforation、function substitution、task skipping——覆盖了论文例子中四个 knob 的形态：语料子集化与打分跳过用 function substitution、上下文截断用 task skipping、LLM 侧用 kernel 替换（§2）。

### 3. 运行时与调优闭环（§5.4）

`approx-runtime` 干两件事：绑定用户写的状态函数（把 decision tree 里的调用链到用户 runtime 库中的同名函数），以及驱动自动调优。用户只需继承一个 OpenTuner driver 类并实现 `run_application`——返回工作负载的准确率与耗时；MLIR 文件的解析、knob 匹配、编码解码都由默认 driver 完成。于是用户既不需要懂 `approx` op，也不需要懂 MLIR。

### 4. 与既有精度感知编译器的关系（§8）

knob 抽象与源码注解不是本文发明的：它们来自 2010 年代早期的精度感知编译工作（loop perforation、task skipping、function substitution 也都是那批工作的产物）。本文的增量在于把三者搬进 MLIR 并**做成可组合的方言**，使同一个注解机制同时作用于 JAX 与 C/C++ 两条前端。反过来，近似安全性与准确性的分析工作（概率精度界、抽象解释验证）在这套 IR 上有了清晰的插入点，但本文没有实现它们。

## 关键证据

- **测试床**：5 个 kernel（kmeans、lavaMD、pagerank、bm25、kb）+ 3 个复合系统（LLM + RAG(bm25)、LLM + RAG(kb)、LLM + 工具调用）。LLM 用 Gemma 3 的 1b 与 4b 变体；数据用 NQ（语料 90011 篇文档）与面向工具调用增广的 augmented-NQ；调优集与评测集不重叠，评测集规模是调优集的 5 倍（§6）。
- **端到端加速（图 6，相对精确版本，按 3% / 6% / 9% 的 QoS 损失档位）**：LLM + RAG(kb) 取得 2.64×、2.64×、3.04×，是全文反复引用的主数字。
- **动态 vs 静态**：动态近似（带 decision tree）的 Pareto 前沿整体优于静态近似的 Pareto 前沿，并在多数档位提供更多可选点（图 7、图 8）。作者明确承认有部分档位上动态没有超过静态。
- **粒度一致性**：作者强调收益不只出现在端到端复合系统上，单个 kernel 同样能搜到更优的 Pareto 前沿（图 8），因此这套机制在「整系统」与「单算子」两个粒度上都成立。
- **泛化差距被量化**：调优集与评测集之间的加速比分差在 LLM + bm25、LLM + kb、LLM + tool 上分别达 18.6%、19.5%、3.7%（§7.1）。
- **编译与搜索开销**：ML kernel 平均编译 120 秒（参数化 ML kernel 占显存），非 ML kernel 平均 5 秒；自动调优预算对复合系统设 12 小时、对单 kernel 设 2 小时（§7.3）。

## 隐含假设与批判性分析

1. **「统一」落在近似管理，而不是近似实现。** 实现里只有三条 rewrite 规则（loop perforation、function substitution、task skipping）：前两者改循环步长与分支、一个替换函数调用，没有一种触及张量算子内部；LLM 侧的近似是「编译出多个 artifact 再运行时选一个」（图 5），并不是在 kernel 内部做量化或稀疏化。论文用 FP16、量化、剪枝来铺陈「近似的丰富性」（§3），但那些能力并不在本工具链里——它们只是可以被替换进来的外部实现。这让「跨 ML 与非 ML 的统一近似」在证据上偏向前者弱、后者强。
2. **QoS 指标是人为代理，而调优器正好在优化这个代理。** 复合系统的准确率定义为「NQ 短答案是否出现在生成答案中」，kernel 侧用 L2 误差（kmeans、lavaMD）或 RBO（p=0.95，深度截断到 1000）。这些都是可自动计算但粗糙的代理；自动调优器在没有额外约束的情况下最大化它们，很容易学到「骗过代理」的配置。论文报告调优集与评测集的差距最高 19.5%，可以读作这种过拟合的直接证据。
3. **搜索预算决定了结论的强弱。** 论文把「某些档位没有超过静态」归因于动态配置空间远大于静态、12 小时预算内搜不到最优点（§7.1）。这意味着「稳定取得更高加速」这一结论在给定预算下成立、在更小预算下未必；而 12 小时的调优成本对快速迭代场景并不便宜，尤其当模型或语料一更新就要重调。
4. **没有精度保证，只有经验通过率。** `approx.try` 是 try-check-recover 模式：check 区域与 recover 函数都要用户手写，官方没有提供「如何构造 check」的通用方法；组件间的误差放大/抑制现象（§4.1）也只被用来论证「需要动态近似」，而没有给出误差上界或安全条件。与形式化验证路线的差距在这里是结构性的。
5. **使用门槛被低估。** 一个可用的系统需要：源码注解（标出可近似区域）、每个 knob 的 runtime 状态函数、QoS 评测器与带标签的调优数据集、以及一个实现 `run_application` 的 OpenTuner driver。这些全是应用特定的手工投入，而评测只有 3 个复合系统与 5 个 kernel，且非 ML kernel 的输入是随机生成的（§6）。「可复用工具链」的复用性目前体现在近似基础设施上，不体现在「开箱即用」。
6. **多 artifact 的存储与切换成本未被计入。** ML 侧为不同近似强度各编译一份产物并由 runtime 选择；每份 ML kernel 编译约 120 秒，artifact 数量随 knob 档位增长，显存/磁盘占用与运行时切换开销都没有量化。对一个以「降延迟降成本」为目标的系统，这部分成本不该只出现在架构图里。

## 关联脉络

- 概念层：这是 [[ML-Compilers-and-Kernels]] 里「精度—性能权衡」这一支在复合系统尺度上的延伸，把早期 approximate computing 的 knob/配置抽象搬进了 MLIR 多级 IR，解决了「高层语义已丢失」（如 LLVM 层）这一老问题。
- 与 [[RAG]] 的关系是互证：论文的三个基准里两个是 RAG 流水线，说明检索侧的近似（语料子集化、打分跳过、上下文截断）比 LLM 侧近似更便宜也更容易被接受——这与同批次 [[TELERAG-MLSys26]] 把检索预取与生成重叠起来的取法形成对照：一个直接减少检索工作量，一个把检索延迟藏到生成之后。
- 同批次 [[PROMPTS-MLSys26]] 也是「把智能体/LLM 放进编译器调优回路」：用分析器加提案智能体结合 RAG 生成分片配置。两者的差别在于 ApproxMLIR 的调优器仍是传统 OpenTuner，LLM 只是被动元件。
- 同批次 [[Uncertainty-Aware-Fallback-MLSys26]] 处理的是同一类风险的另一面：运行时量化不确定性并拒绝不可靠输出、降级到安全回退。它相当于把 `approx.try` 的 check 与 recover 从「用户手写」变成「默认机制」，可视为本文安全网思路的下一步。
- 同批次 [[OPTIKIT-MLSys26]] 也是「自动完成压缩/近似调优」的路线，用动态资源分配与分阶段流水线编排完成调优；两者可以对照看「把调优器放在编译链内（本文）」与「把调优器做成外部编排器」的差别。
- 实体层可对照 [[LLVM]]：Polygeist 把 C/C++ 抬到 MLIR 再降到 LLVM，正好是本文论证「为什么必须在高层 IR 做近似管理」的那条路径。
