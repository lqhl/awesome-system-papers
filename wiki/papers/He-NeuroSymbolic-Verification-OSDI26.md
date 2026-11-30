---
type: paper
title: Neuro-Symbolic Proof Search：用微调小模型 + ITP 工具链把 seL4 证明自动化率推到 77.6%
full_title: "Neuro-Symbolic Proof Generation for Scaling Systems Software Verification"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-he-baoding.pdf]]"
source_md: "[[osdi26-he-baoding.md]]"
tags: [formal-verification, interactive-theorem-proving, llm, proof-search, isabelle]
updated: 2026-11-30
---

# Neuro-Symbolic Proof Search：用微调小模型 + ITP 工具链把 seL4 证明自动化率推到 77.6%

> **原题**：Neuro-Symbolic Proof Generation for Scaling Systems Software Verification

## 核心问题与洞察

系统软件的形式化验证（ITP）能给出最强保证，但成本结构极端失衡：seL4 的验证耗约 **20 人年**，产出 **超过 100K 行证明脚本**，而其 C 实现只有约 **10K 行**、最简抽象规约仅 **3K 行**（§1）。论文聚焦这条流水线中最昂贵的一环——**证明构造**（proof generation），而非规约书写。

作者先用两组数据说明「现成 LLM 直接生成整段证明」不可行（§2，图 1）：

- LLM4FSCQ 在 Rocq 的 FSCQ 文件系统项目上，GPT-4o / Gemini 1.5 Flash 只达到 **38%** 证明覆盖率。
- Selene 在 seL4 上 GPT-4 仅解决 **20%** 的基准定理，尽管其中近 **40%** 只需一行证明。
- FVEL 用 Mistral-7B-Instruct / Llama-3-8B-Instruct 系统微调后，测试集 1,077 条定理中只成功 **88 条（<10%）**。
- 作者自己的对照实验：Gemini 3 Pro 与 GPT-5.1 在关闭联网的条件下面对 `cap_swap_valid_objs`，即使内部推理约一分钟，也无法正确使用 seL4 领域特有的 `wp`（weakest precondition）策略，并**幻觉出不存在的引理**（如 `hoare_seq_ext`）；反馈 ITP 错误迭代修复仍不收敛。

两个根因（§1）：❶ **缺乏领域专业知识**——`wp` 这类策略与数千条 `*_inv`、`set_cap_valid_objs` 引理承载了领域语义；❷ **可用训练数据稀缺**——seL4 全项目仅约 **20K** 条定理/引理，且证明几乎都是**过程式（procedural）**写法，真正语义隐含在 ITP 的内部证明状态里，不在脚本文本中，因此「学脚本」信号极弱。

**核心洞察**（§3）：把证明搜索重新表述为**在细粒度证明状态上的 best-first 树搜索**，而不是整段证明生成。一个 5 步证明可以切成 5 个「状态–步」训练样本，把 26,081 条训练定理放大成 **181,887 个 state–step 对**（平均每定理约 7 个，§4.2），数据效率被结构性提升。在此表示之上，符号工具可以嵌入到搜索的每个环节，而不是只当最后兜底。

## 核心设计

整体流水线（图 2，算法 1）：从根状态出发，循环「LLM 生成候选步 → 规则修复 → ITP 执行得新状态 → 符号过滤 → LLM 打分排序 → 取 top-k 展开」，失败后调用 Sledgehammer 收尾。

### 1. 步生成与规则化修复（§3.1）
- **生成**：以证明状态（假设 + 目标）为唯一输入，提示模板极简，**一次只预测一步**（作者称一步预测比多步更可靠，§3.1.1）。采样温度 **1.0**、top-p **0.95**、最大生成 **2,048 tokens**，关闭模型内部 thinking 以提升吞吐。
- **修复（算法 2）**：ITP 拒绝的步并不丢弃，按错误类型两路改写。**tactic repair**：抽出失败步引用的前提，与训练语料中最常见的 **12 个 tactic** 重新组合；**premise repair**：针对 "undefined fact" 错误，用编辑距离在候选前提中取最近的前 3 个替换，候选集由 Sledgehammer 的 **MePo** 相关性过滤缩到 **128 条**事实。这一步把「幻觉引理」从死路变成了可挽救的候选。

### 2. 符号化状态过滤（§3.2.1）
- **QuickCheck**（随机属性测试）+ **Nitpick**（把高阶公式翻译成有限关系模型，用 Kodkod/SAT 找反例）用于**剪掉存在反例的不可证明状态**。
- 改造 **SolveDirect**：把两个证明状态都形式化为定理并**双向**互推，以判定语义等价，从而去重。
- 例证：seL4 的 `sofl_test`（有符号溢出定理）上，LLM 提出 **8,445** 个候选步，其中 **44.2%** 落到重复状态、剩余状态中又有 **52.3%** 被反例判为不可证（§3.2.1）。过滤把搜索预算从「枚举」拉回到「定向」。

### 3. 用 LLM 自身似然做状态排序（§3.2.2）
状态分数为路径上各步对数概率的累积和，除以长度归一化项 $L^{\alpha}$（默认 $\alpha=1$）以抵消对长证明序列的偏置。每次迭代最多选 **5 个**状态展开，每个状态生成 **128 个**候选步。这是「神经」与「符号」真正耦合的地方：同一个微调模型既当生成器又当价值函数。

### 4. Sledgehammer 作为末段收尾（§3.3）
关键设计判断是**不在每步调用 hammer**（代价过高），仅在树搜索预算耗尽后，对分数最高的 **16 个**状态各跑一次 Sledgehammer：MeSh 选 **2,048** 条前提，交给 Z3 / CVC5 / E / SPASS / Vampire，每个求解器 **60 s** 上限。理由很实在——树搜索常把原目标化简成 hammer 能处理的形状，但 hammer 单独面对原始目标无能为力；同时坚持主体证明留在 kernel 检查范围内，避免把可信基推向外部 ATP。

### 5. 新 Isabelle REPL（§4.1）
基于 scala-isabelle + Py4J 实现 Gateway Server，相对 PISA 支持更新的 Isabelle 版本并暴露 ML 级能力：可直接调用 Sledgehammer / Nitpick / QuickCheck，读取目标变量与假设、已证定理依赖、Sledgehammer 选中的事实；支持对 Isabelle 进程施加强制时限、克隆/恢复/切换证明状态。针对大项目里 theory 依赖导致的编译灾难（CRefine 中**单个证明步耗时超过 1 分钟**）实现了跳过无关定理的缓存机制。

## 关键证据

硬件为 AMD EPYC 9654（96 核）+ 6 张 GPU 的单机 Docker 环境；数据集 FVELER 共 **29,125** 条 seL4 定理，切分为 train 26,081 / val 1,115 / test 1,077 / test-hard 852。test-hard 特意取自 SysInit、SysInitExamples、LibTest 三个**训练中完全不出现**的 session。微调对象是 Qwen3-1.7B 与 Mistral-7B（全参数 SFT，Llama-Factory + DeepSpeed ZeRO-2，global batch 16、3 epoch、lr 1e-5、bf16）。所有方法统一 **120 分钟**时限（§4.2）。

- **端到端成功率（表 1）**：Mistral-7B 版共证成 **2,167** 条定理（val 788 / test 811 / test-hard 568），总成功率 **77.6%**，比最强基线 Sledgehammer 的 1,124 条高出 **37.3 个百分点**；Qwen3-1.7B 也达 **1,965 条 / 70.4%**。基线：Selene 156、FVEL 219、Auto（`by simp/auto/fastforce` 集合）164、Sledgehammer 1,124。相对最佳神经基线高 **69.8 个百分点**。
- **多步证明是主要增量**：按 ground-truth 证明长度分层（图 3），长度上升成功率自然下降，但对 **393 条**证明超过 10 行的定理仍保持约 **20%** 成功率——这正是此前工作（Selene 只选集 1–5 步证明）未覆盖的区域。
- **跨 session 泛化（图 4）**：在完全未见的 SysInitGroup 上仍有 **67.6%** 成功率。
- **省人力（§4.3.2，表 2，图 5）**：全自动证成的定理对应 **6,235 行** seL4 证明，占评测语料证明行数的 **36.2%**，相对基线翻倍以上。在「人先写前 σ 比例、AI 续写」的协作设定下，平均人力节省 **η = 79.8%**。
- **时间**：平均每个成功证明 **139.1 分钟**（被长尾拉高），但 **58.4%** 在 10 分钟内、**73.4%** 在 30 分钟内、**80.8%** 在 2 小时内完成。
- **非记忆验证（图 6）**：生成证明与 ground-truth 的序列相似度与 Jaccard 相似度都低，且**随证明变长进一步下降**；1–2 行的短证明中也只有 **16.7%** 与原文完全相同。§5.1 的两个案例更直接：C1 在 `same_object_as_commute` 上选择了与 seL4 相反的 `case_tac c'` 分解后用 `blast/meson/force` 收尾；C2 把 `hv_inv_ex` 的单行复合 tactic 展开成 **29 步** `wp/wpsimp` 脚本、做了 4 次 `hoare_post_imp` 后置条件弱化，全程未用 Sledgehammer。
- **其他项目（图 7）**：AFP 的 X86 Semantics 上比基线高 **32.5%**（该域与 seL4 同源）；对 hammer 友好的 IEEE Floating Point、SATSolverVerification 与由 Code2Inv 循环不变式翻译来的 Isabelle 定理，平均相对提升 **36.9%**。
- **消融（表 3、表 4）**：仅用 DeepSeek/GPT-4o API 做步生成时成本约 **$4.1/定理**，故消融只在随机 **200 条**定理上做。RAG 与树搜索逐步叠加能提升，但仍远低于完整框架；同样的树搜索配置下**不做微调**，Mistral-7B / Qwen3-1.7B 几乎证不出定理，微调后两者都到约 **60%**。修复模块在「模型一个有效步都提不出」的最难 **77 条**定理上救回 **24.7%**，在「有效率 <5%」的 **220 条**上救回 **11.8%**。反例检测平均为每条定理识别 **1.3** 个反例，在含反例的搜索轨迹上平均 **11.1** 个。

## 隐含假设与批判性分析

1. **「证明状态可切片」是一个未经辩护的语义假设**。整条流水线的数据来源是把 seL4 已有脚本重放、在每个 tactic 前抓取状态。但状态本身携带了该定理之前所有上下文；一旦基准把定理单独抽出（FVEL 的做法），关键假设可能被丢掉。论文自己撞上了这个边界：241 条 validation 失败中有 **23 条（9.5%）**的搜索节点带真实反例，作者将其归为「benchmark 侧问题」（§5.2）。这意味着 **77.6% 的分母本身有约 10% 是环境构造的产物**，而真实项目里这些假设是存在的——成功率的真实含义需要在「完整 session 上下文」下重测。
2. **`wp` 类领域策略的自动化仍然靠人**。方法并未学会 `wp` 的语义，而是靠 **12 个高频 tactic 白名单 + MePo 128 条前提**绕过去。C2 案例里 29 步全 LLM 生成确实漂亮，但这也说明模型倾向把 `wpsimp` 一行拆成几十行低层步骤——搜索成本换来的鲁棒性，在需要 `wp` 组合爆炸的位置（CRefine 这类 refinement 证明）可能直接失效。作者在 §7 承认对长证明性能下降，但没量化「长度 >50 行」的悬崖位置。
3. **成本模型被平均化掩盖**。139.1 分钟/定理的均值与 58.4% 在 10 分钟内并存，说明分布长尾极重；而对一条卡住的定理，128 步 × 5 状态 × 迭代 × Isabelle 执行的开销是纯浪费。论文提出「状态缓存、并行展开、代价感知搜索策略」但都没有实现。若按 GPU 小时计价，77.6% 的自动化率与「20 人年」的对比并不在同一量纲上。
4. **1.7B 模型可用这一点被过度解读**。Qwen3-1.7B 的 70.4% 很亮眼，但它依赖的修复策略表、前提过滤、Sledgehammer 兜底都是 seL4 特化的；跨域测试只到 AFP 的 1 个相近域（X86 Semantics，+32.5%）和 3 个「对 hammer 友好」的域。后者本就是 SMT 能打的题，36.9% 的相对提升更像是把 hammer 的失败案例用 LLM 引导到 hammer 能打的位置，而非学会新领域。
5. **Sledgehammer 兜底关闭了 0/241**。这条负面结果很重要：失败集中在「缺失前提」与「目标形状不匹配」两类（分别占错误 **61.1%** 与 **17.9%**，合计 **79%**），说明瓶颈是**前提接地（premise grounding）**而非算力。作者也把「更好前提接地」和「长程规划」列为未来工作，但没有给出任何机制性方案。

## 关联脉络

- **同一评测基准与前置系统**：FVEL/FVELER（提供 29,125 条 seL4 定理切分与 <10% 的基线）、Selene（GPT-4 提示式整段生成，只覆盖 1–5 步证明）、LLM4FSCQ（Rocq/FSCQ 上 38% 覆盖率）、Rango（RAG 式证明，本文在消融中复现其检索思路作为对照）。
- **符号一侧的血脉**：Sledgehammer（MeSh/MePo/MaSh 前提选择 + Z3/CVC5/E/SPASS/Vampire）、Nitpick（Kodkod/SAT 反例）、QuickCheck（随机属性测试）、SolveDirect（状态等价判定）、PISA（前代 Isabelle REPL）。
- **共享「LLM + hammer/ATP」路线的同期工作**：Thor、ProofAug、Strat2Rocq、LIPS、Baldur、PALM、Goedel-Code-Prover——本文的差异点是**只在末段调用 ATP**，把可信基保持在 kernel 检查内，并靠符号工具做**搜索期剪枝**而非事后修补。
- **系统验证侧的成本基线**：seL4（20 人年 / 100K 行证明）、CompCert、CertiKOS、FSCQ、SeKVM。降低人力这一目标上直接可比的是 Spoq（Coq 上约 **70%** 人力削减）与 Spoq 2（四系统上最多 **80%**），本文的 **79.8%** 与之同量级但作用于 Isabelle/seL4 生态。
- **概念页**：[[Formal-Verification]]、[[Static-Program-Analysis]]；与本批次 [[Incr-OSDI26]]（重执行加速）、[[UCSan-OSDI26]]（约束求解执行引擎）、[[Spain-OSDI26]]（数值计算简洁证明）同属「把形式化/符号方法工程化」的谱系。
