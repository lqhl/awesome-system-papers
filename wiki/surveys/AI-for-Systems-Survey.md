---
type: synthesis
title: AI-for-Systems（智能体驱动系统优化）专题综述
kind: topic-survey
tags: [ai-for-systems, llm-agentic-optimization, kernel-generation, system-tuning, ml-compilers, topic-survey]
updated: 2026-11-30
---

# AI-for-Systems（智能体驱动系统优化）专题综述

> **覆盖范围**：跨来源专题综述，横跨 `markdowns/curated/`（14 篇：GPU 内核/代码优化 9 篇 + OS/DB/存储/网络调优 5 篇）与 **2026 四大顶会已入库 12 篇核心论文**（经 [[LLM-Agentic-Optimization]] 与 [[ATC-2026]] / [[MLSys-2026]] / [[OSDI-2026]] 召回），共计 **26 篇**核心工作（截至 2026-11-30）。已建论文页的会议论文一律使用 `[[wikilink]]` 融入统一技术脉络，尚未建页的 `curated/` 论文用**加粗**标注。返回首页见 [[index]]。

本综述只回答一个方向的问题：**AI-for-Systems**——如何用 LLM / Agent / 进化搜索去生成 GPU Kernel、优化生产系统代码、调优数据库/存储/内核调度/网络与集群切分。与之方向相反的「为运行 Agent 构建系统底座（Systems-for-Agents）」已独立拆至 [[Agent-Infra-Survey]]。

---

## 1. 语料全景与四大战场分布（26 篇）

| 优化对象（战场） | 篇数 | 真值 / Verifier 来源 | 代表工作（会议 + curated 统一融合） |
|---|---:|---|---|
| **1. GPU Kernel、算子与编译器优化** | 12 | 编译器、数值单测、OpInfo、硬件 Profiler / Roofline | **KernelEvolve**、**Cake**、**AdaExplore**、**AVO**、**Harness-Engineering**、**Compiler-LLM**、**SOL-ExecBench**、[[Shi-AIKernelDSL-ATC26]]、[[AccelOpt-MLSys26]]、[[TritorX-MLSys26]]、[[MultiAgent-PyTorch-Tuning-MLSys26]]、[[FlashInfer-Bench-MLSys26]] |
| **2. 系统框架、代码效率、硬件与调优器合成** | 6 | 单元测试、生产连续 Profiling、TPU 编译器、EDA 模拟器 | **VibeTensor**、**PithTrain**、[[ECO-OSDI26]]、[[LLM-AutoTuner-Synthesis-MLSys26]]、[[PROMPTS-MLSys26]]、[[VeriMoA-MLSys26]] |
| **3. 数据库、存储、内存与 OS 调度调优** | 5 | DBMS/存储 benchmark、eBPF verifier + micro-VM、插桩与硬件计数器 | **D-Bot**、**StorageXTuner**、**IDSTune**、**SchedCP**、[[HeapLENS-ATC26]] |
| **4. 网络配置、云运维与安全策略** | 3 | 命令语法树、生产运维遥测、数字孪生仿真 | **INTA**、[[Dasheng-ATC26]]、[[CSLE-MLSys26]] |
| **合计** | **26** | — | 14 篇 `curated/` + 12 篇 2026 四大顶会 |

---

## 2. 宏观洞察：26 篇共享同一骨架，但胜负手不在模型

把全部 26 篇拆开，不论优化的是 GPU Kernel、万级机队 C++ 生产代码、Linux `sched_ext` 调度器还是 RocksDB 参数，架构全部收敛为同一个三段式闭环：

```text
概率性提议者（LLM / 进化算子） → 确定性外部判据（编译器 / Verifier / Profiler） → 结构化记忆与状态更新
```

由此浮现四条被多篇独立消融反复印证的规律：

1. **「把失败变成结构化反馈」的收益远大于「盲目换强模型」**：[[MultiAgent-PyTorch-Tuning-MLSys26]] 去掉错误修复加速比从 **2.88× 跌到 1.98×**；[[TritorX-MLSys26]] 去掉 linter 与编译日志摘要分别掉 **6.4** 与 **7.1** 个百分点；**StorageXTuner** 在同一闭环多 Agent 框架下的模型横向消融表明，架构机制本身比盲目切换推理模型更稳健（GPT-4o 优于 o1-mini 及 low/medium 档 o3-mini，仅更高推理预算的 o1 才反超 GPT-4o）；**D-Bot** 去掉树搜索掉 **35.85%**（大于换小模型的降幅）。
2. **DSL / 编译器抽象边界比搜索算法本身更决定上限**：[[Shi-AIKernelDSL-ATC26]] 证明提供一个紧凑且硬件控制完备的 AI 原生 DSL 基板，比改进调优搜索算法更能释放自主 Kernel 生成潜力；**Cake**（Compiler-Agent Co-Design）与 **Compiler-LLM** 从另一侧印证，让 Agent 把编译器当黑盒会丢失大量专家级优化，必须把编译器 IR/Pass 信息暴露进协作环。
3. **评测口径必须先于优化被重做**：**SOL-ExecBench** 指出「相对 PyTorch 基线的加速比」易被弱基线和 **14.5%** 的 reward hacking 扭曲，必须改用基于硬件理论上限（Speed-of-Light）的 [0,1] 绝对标尺（[[AccelOpt-MLSys26]] 同样采用「占硬件理论峰值百分比」）；**PithTrain** 提出 **Agent-Task Efficiency（ATE）**，把代码库规模与 Agent 修改验证成本变成一等系统指标；**StorageXTuner** 提出 **TC95 / TWER**，[[MultiAgent-PyTorch-Tuning-MLSys26]] 按每任务 USD 25 预算重算冠军，标志着该领域已进入「按美元算 ROI」的工程化阶段。
4. **LLM 永远留在控制面，绝不进入热路径**：**SchedCP** 生成原生 eBPF 调度代码而非在内核热路径跑推理；**IDSTune** / **StorageXTuner** / **INTA** 的所有候选配置在触达生产前必须穿过规则约束、语法树或 micro-VM 金丝雀闸门。

---

## 3. 四大战场深度技术脉络

### 3.1 GPU Kernel、算子与编译器优化（12 篇）

这是 AI-for-Systems 最成熟、真值最便宜也最硬核的战场，已分化出三条互补路线：

- **路线 A：搜索 + 反馈工程 + 经验记忆（性能压榨派）**
  - **KernelEvolve**（Meta，`isca26-liao-kernelevolve`）：面向异构 AI 加速器（含 DLRM 生产负载），用树搜索状态机 + 硬件知识库 + 三档抽象，在 KernelBench 250 题 100% 通过、480 配置全对、最高 **17×**。
  - **AVO**（`arxiv26-chen-avo`）：用智能体变异算子（Agentic Variation Operators）替代经典进化算法中的固定变异/交叉启发式，直接在真实 GPU 内核上做自主演化搜索，在 B200 上将 Attention Kernel 推至 **1,668 TFLOPS**。
  - [[AccelOpt-MLSys26]]：面向 AWS Trainium（NKI），用 planner–executor–summarizer 三体分工 + beam search + 正负改写经验队列，将峰值吞吐占比从 **49%→61%** / **45%→59%**，与 Claude Sonnet 4 持平而便宜 **26×**（记忆主要省 16%–17% 搜索成本）。
  - **AdaExplore**（`arxiv26-du-adaexplore`）：针对测试时自适应易陷入局部最优，用失败驱动适应与多样性保持搜索提升 Kernel 生成效率。
  - [[MultiAgent-PyTorch-Tuning-MLSys26]]：在 KernelBench Level 3 做到几何平均 **2.88×**（对比 `torch.compile` 1.64×、TensorRT 1.41×），但最锋利的发现来自受控消融——复杂多岛探索收紧后竟退化回极简利用策略（PIKE-B），且每任务 USD 25 预算下「PIKE-B + 便宜错误修复」（2.51×）反超强模型方案。
- **路线 B：编译器 / DSL 协同设计（接口重塑派）**
  - **Cake**（`arxiv26-ye-cake`）与 **Compiler-LLM**（`arxiv26-mikek-agentic-code-optimization`）：打破「Agent 把编译器当黑盒」的隔阂，将布局/IR 诊断与编译器 Pass 反馈引入优化闭环。
  - [[Shi-AIKernelDSL-ATC26]]：系统验证「紧凑、完备硬件控制的 AI 原生 DSL」对自主内核生成的决定性杠杆效应。
- **路线 C：全量算子覆盖、生产上线闭环与防作弊标尺（生产准入派）**
  - [[TritorX-MLSys26]]：面向 Meta MTIA 新 ASIC 的算子 bring-up，刻意放弃自由推理 Agent、改用确定性有限状态机（生成 → Linter 防作弊 → JIT → OpInfo + `__torch_dispatch__` 生产形状测试 → 日志摘要反馈），跨 200 台设备通过 **481 个** ATen 算子（兼容 OpInfo 的 **84.7%**，但单次运行仅 55.3%，需多次并集）。
  - [[FlashInfer-Bench-MLSys26]]：打通「AI 生成 GPU Kernel → 真实推理流量（41 个配置、1,600 个 ragged/paged/低精度 workload）防作弊评测 → `apply()` 零代码改动热插拔上线（单次调用开销仅 1–2 us、端到端 <0.8%）」的完整生产闭环，并实证揭示 32 次正确性失败中 30 次是编译失败、Triton 借编译器自动落到 `tcgen05` 较自写 CUDA 快 4.5×。
  - **Harness-Engineering**（`arxiv26-shui-harness-kernel-generation`）与 **SOL-ExecBench**（`arxiv26-lin-sol-execbench`）：前者系统拆解约束、验证、profiling 闭环如何决定可用性；后者用 235 个真实模型问题 + 解析 Speed-of-Light 上界揭露 14.5% reward hacking，为所有 Kernel Agent 提供防作弊基准。

### 3.2 系统框架、代码效率、硬件与调优器合成（6 篇）

当生成粒度从单个算子上移到万级机队生产代码、整套框架、集群切分、硬件 HDL 乃至调优器本身时，验证方式发生质变：

- **万级机队生产代码效率优化（[[ECO-OSDI26]]）**：补齐本方向最稀缺的大规模生产实证。Google 在数十亿行 C++ 单体仓库上将优化重构为「机队连续 Profiling 锁定昂贵函数（1,000 万+ 候选）→ 历史 commit 反模式字典 + 深度代码嵌入检索 → LLM 生成补丁 + 自动化测试/自审/人工 Review + 线上回归监控」，一年落地 **6,400+ commit**（25,000+ 行改动），回滚率 **<0.5%**，按最贵模型估算 10k commit 仅约 USD 3,000；同时诚实揭示 Copy/Vector 局部模式易通过（零反馈通过率 40%/41%），而 Map 类语义复杂重构仅 5%。
- **Agent 原生框架重构**：**VibeTensor**（`arxiv26-xu-vibetensor`）探索完全由 Coding Agent 在人类高层指导下生成深度学习系统软件栈的可行性与边界；**PithTrain**（`arxiv26-lai-pithtrain`）则反向设计——把 160K+ 行的生产 MoE 训练栈压缩为约 **11K 行**扁平 Python 原生架构，在吞吐持平下将 Agent 修改轮次降 **62%**、活跃 GPU 时间降 **64%**，证明**代码库复杂度本身已成为 AI 时代的系统性能指标**。
- **集群配置与硬件生成**：[[PROMPTS-MLSys26]] 为 TPU 集群搜索并行切分（`ici_mesh`），把合法性完全交给 TPU 编译器 fail-fast 拒绝（零插桩），只调一次即 top-1 命中 **87.5%**、平均省 **50.25** 次实验；[[VeriMoA-MLSys26]] 用全局质量缓存 + 模拟器分层评分 + 两跳中间表示生成 Verilog，VerilogEval 2.0 达 **73.31%**（基线 56.67%）。
- **元优化（生成调优器本身）**：[[LLM-AutoTuner-Synthesis-MLSys26]] 让 LLM 进化生成自动调优算法，在 24 个搜索空间上聚合分领先 GA **0.126**（但 8 个定向算法中有 2 个反而变差，证明专用化并非免费收益）。

### 3.3 数据库、存储、内存与 OS 调度调优（5 篇）

这一组面对的核心难题是**参数空间巨大、多组件冲突、负载漂移与生产安全闸门**：

- **数据库诊断与多组件联合调优**：**D-Bot**（PVLDB 2024）以离线 summary-tree 知识抽取 + 在线树搜索将 539 个数据库异常诊断耗时从 1–2 小时压至 **5.38 分钟**（准确率 73.2%）。**IDSTune**（`arxiv26-li-idstune`）突破以往单组件调优局限，用 knob/index/MV 专职 Agent + Supervisor 冲突消解 + 规则/语义双护栏，在 JOB 上延迟比混合基线低 **34.7%**、调优时间少 **56.9%**，且在 Redbench 负载漂移 trace 中成为唯一全程正收益方案（揭示关键规律：**物理设计在分布漂移下易失效，而系统级参数相对稳健**）。
- **异构存储调参（StorageXTuner，`arxiv25-lin-storagextuner`）**：用四 Agent + insight 树搜索 + STM/LTM 分层记忆，在 [[RocksDB]] 上吞吐 **+575%**、P99 延迟 **−88%**，且仅用 **56K token** 达 95% 峰值性能（one-shot 需 214K）。
- **内核调度控制面（SchedCP，`arxiv25-zheng-schedcp`）**：经 [[MCP]] 暴露观测与执行服务，让 LLM 离线合成 [[eBPF]] 调度器代码，经 eBPF verifier + 调度器静态分析 + micro-VM 动态验证 + 签名令牌与熔断器部署，内核编译提速 **1.79×**、`schbench` P99 降 **2.11×**、综合成本较朴素 Agent 降 **13×**（每 workload USD 0.45）。
- **堆内存布局诊断与 LLM 辅助优化（[[HeapLENS-ATC26]]）**：主体是面向多线程 C/C++ 应用的 Clang 源码插桩 + 离线分配树聚合 + 时空指纹聚类可视化套件，精准定位碎片/padding、cache set 利用率不足、跨缓存行访问、伪共享与 TLB miss；其 §5.5 将结构化代表页摘要导出给 LLM 辅助生成补丁（覆盖 10 个负载中的 Valkey 与 HNSWLib 两例），分别取得 **+4.2%** 与 **+9.8%**（DTLB misses 降 **88.9%**）吞吐提升，而无诊断引导的 LLM 改动几乎无效甚至破坏正确性。

### 3.4 网络配置、云运维排障与安全策略（3 篇）

当外部真值不再是廉价 benchmark 而是复杂生产环境时，系统必须构造**中间表示、状态机或数字孪生**：

- **INTA**（`arxiv25-wei-inta`）：用 intent 中间表示 + 命令层级语法树引导跨厂商网络配置翻译，树匹配率 **98.15%**、每行成本约 **USD 0.0015**。
- [[Dasheng-ATC26]]：面向 70% 故障缺乏固定 SOP 的云网络运维，用 5 状态机 + 动静分离拓扑 + 四元组经验库服务 1,450 名工程师约 70k 次任务，有效辅助率 **92.0%**、排障提速最高 **97%**（但写操作仍强制人工二次确认）。
- [[CSLE-MLSys26]]：将目标网络虚拟化为数字孪生（Docker/OVS/NetEm）辨识 MDP 后在仿真中学安全策略，但明确标注**尚未在真实生产验证**，凸显「仿真到现实」的验证鸿沟。

---

## 4. 跨来源关键共识与开放张力

### 共识
1. **机制与反馈工程 > 模型档位 > 搜索算法花哨度**：几乎全部有消融的论文（MultiAgent-PyTorch、TritorX、AccelOpt、StorageXTuner、D-Bot、VeriMoA）共同指向这一优先级。
2. **必须构建分层硬闸门（事前/事中/事后）**：Linter/编译器/eBPF verifier 负责事前拦截，签名令牌/金丝雀/熔断负责事中兜底，记忆置信度升降级负责事后收敛。
3. **「覆盖率」常是多次集成上界，成本必须与质量并报**：阅读本方向指标时必须区分单次成功率 vs. 多配置并集（如 [[TritorX-MLSys26]] 55.3% vs. 84.7%），并同步核对美元与 GPU 小时账单。

### 开放张力
1. **自由推理 Agent vs. 确定性状态机**：[[TritorX-MLSys26]] 明确拒绝推理式 Agent 以保证生产可调试性；**KernelEvolve** 与 **StorageXTuner** 则依赖树搜索与多 Agent 协作探索复杂空间。两者尚缺同预算、同验证器下的头对头对照。
2. **机器产出软件栈的长期可维护性与审查危机**：[[TritorX-MLSys26]] 与 **VibeTensor** 共同抛出一个未解命题——当 Agent 生成的内核与系统代码规模超出人类逐行审查能力时，谁来承担线上回归、版本升级与安全治理？
3. **回滚后的记忆更新空白**：现有系统都建了回滚机制（熔断、下调置信度），但几乎没有工作系统研究「线上回滚的负样本如何精确回写记忆，避免 Agent 下次重踩同坑」（与 [[AutoResearch-Survey]] 中的反假阳性约束同源）。

---

## 5. 对量化交易 AI Lab Infra 负责人的落地建议

AI-for-Systems 是 AI Lab Infra 团队最适合**率先内部落地**的方向——因为相比实盘交易策略（信噪比极低、易过拟合），Infra 优化拥有**确定、廉价、可重复的真实 Verifier**（单测、硬件 Profiler、回放吞吐/P99）：

1. **第一批高 ROI 靶点：热点算子 + 因子计算引擎 + 特征/存储调优**：
   - 对内部高频调用的 PyTorch/Triton 因子算子与自定义回测算子，借鉴 [[TritorX-MLSys26]]（Linter 防作弊 + 生产张量形状回放测试）与 **SOL-ExecBench**（Roofline 绝对标尺），用固定状态机 + 便宜错误修复循环（[[MultiAgent-PyTorch-Tuning-MLSys26]] 的 USD 25 预算最优配方）批量收割加速。
   - 对行情数据库/特征存储（如 RocksDB/ClickHouse/本地 KV），借鉴 **StorageXTuner**（建立 TC95/TWER 指标）与 **IDSTune**（多组件联合调参 + 漂移检测，优先调与行情分布弱耦合的线程/内存/批大小参数）。
2. **在内部自研框架中引入「Agent 友好度（ATE）」工程约束**：借鉴 **PithTrain**，核心训练/回测胶水层保持扁平、模块化、短文件与一键可测，让内部 Coding Agent 修改与验证的成本下降一个数量级。
3. **严守「离线合成 + 确定性闸门 + 影子回放」红线**：借鉴 **SchedCP** 与 **INTA**，任何由 Agent 生成的内核、调度参数或存储配置，必须先过静态检查 + 历史行情/交易流量回放验证，绝不让 LLM 直接触碰生产热路径。

---

## 相关页面

- 姊妹专题综述：[[Agent-Infra-Survey]]（方向相反的 Systems-for-Agents 专题）、[[AutoResearch-Survey]]（上游进化搜索与 Verifier 方法论，含 AlphaEvolve / MetaMuse / FunSearch）、[[AI-Infra-Survey]]（底层 LLM Serving / MoE / 编译器底座）、[[Quant-Finance-Survey]]（量化投研自动化落地）
- 核心概念：[[LLM-Agentic-Optimization]]、[[ML-Compilers-and-Kernels]]、[[ML-Hardware-Codesign]]、[[Kernel-Scheduling]]、[[eBPF]]、[[Formal-Verification]]
- 会议综述：[[ATC-2026]]、[[MLSys-2026]]、[[OSDI-2026]]、[[NSDI-2026]]
- 返回 [[index]]
