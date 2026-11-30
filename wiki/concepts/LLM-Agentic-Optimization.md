---
type: concept
title: LLM 驱动的系统优化 (LLM-Agentic Optimization)
aliases: ["LLM-Agentic Optimization", "Agentic Auto-Tuning", "LLM for Systems Optimization", "Multi-Agent Kernel Search", "Agentic Operator Generation"]
tags: [agentic-optimization, llm-agent, auto-tuning, kernel-generation, multi-agent-system, error-fixing, evolution-search, agentic-security, hdl-generation]
updated: 2026-11-30
---

# LLM 驱动的系统优化 (LLM-Agentic Optimization)

**LLM 驱动的系统优化**指把「改系统」这件事交给一个带评测回路的智能体：它读 profiling 或测试反馈，产出一个候选（内核、切分配置、调优算法、检测策略），再由真实工具链判定好坏。它与「LLM 写代码」的分水岭在于**判据必须是外部的**——编译器、模拟器、OpInfo 测试、benchmark 或生产遥测，任何一个环节让 LLM 自己打分，回路就退化成自我确认。

这一族的现状可以用一句话概括：**收益的大头不在搜索策略，而在「把失败变成结构化反馈」**。[[MultiAgent-PyTorch-Tuning-MLSys26]] 去掉错误修复就从 2.88× 掉到 1.98×，[[TritorX-MLSys26]] 去掉 linter 与日志摘要各掉 6.4 与 7.1 个百分点——这三个模块都不产生新想法，只负责让不合法、不编译、不通过的候选不被浪费。

---

## 一、问题轴

| 问题 | 量化锚点 | 谁在回答 |
|---|---|---|
| 新兴加速器的内核优化依赖稀缺专家经验 | Trainium 上峰值吞吐占比 **49% → 61%**，与 Claude Sonnet 4 持平而便宜 **26×** | planner–executor–summarizer + beam search + 经验记忆（[[AccelOpt-MLSys26]]） |
| 新 ASIC 需要完整算子覆盖，人工移植跟不上 | 481 个通过的 ATen 算子、占 MTIA 兼容 OpInfo 的 **84.7%**，单次运行只有 **55.3%** | 状态机 + linter + JIT 编译 + OpInfo 测试（[[TritorX-MLSys26]]） |
| 自动调优的优化器本身靠人设计且难泛化 | 24 个搜索空间上聚合分数比 GA 高 **0.126**，折算「比人设计好 **72.4%**」 | 用 LLM 进化生成调优算法（[[LLM-AutoTuner-Synthesis-MLSys26]]） |
| 多智能体调优 PyTorch 的机制不透明 | KernelBench Level 3 几何平均 **2.88×**，对照 torch.compile 1.64×、TensorRT 1.41× | 五段式流水线 + 受控消融（[[MultiAgent-PyTorch-Tuning-MLSys26]]） |
| 集群切分配置手工搜索，跟不上模型演进 | 只调一次即 top-1 命中 **87.5%**，平均每次省 **50.25** 次实验 | 分析器 + 提案器 + RAG 知识库（[[PROMPTS-MLSys26]]） |
| EDR 看不到智能体的推理与因果链 | ADR-Bench precision **1.000**、recall 0.667、F1 0.800 | 端点遥测 + 两级在线检测 + 进化红队（[[ADR-MLSys26]]） |
| 安全 RL 策略难迁移到真实系统 | 平台规模 15 个孪生 / 50+ 仿真环境 / 34 个 RL 算法，**未在生产验证** | 数字孪生辨识 + 仿真学习 + 回孪生验证（[[CSLE-MLSys26]]） |
| 多智能体 HDL 生成易传播噪声 | VerilogEval 2.0 上 Pass@1 **73.31%** 对 VeriMaAS 的 56.67% | 质量引导缓存 + 多路中间表示（[[VeriMoA-MLSys26]]） |

八条轴分成三种形态，判据的可靠性依次下降：**闭环优化器**（有廉价可重复的真值：benchmark 延迟或测试通过率）、**覆盖式生成**（判据是测试套件的覆盖率，越全越可信）、**运维与安全**（没有可重复真值，必须靠编译器拒绝、孪生或红队构造代理判据）。

---

## 二、机制谱系

### 1. 闭环优化器：真值便宜时的搜索设计

[[AccelOpt-MLSys26]] 的三体分工值得当作模板：planner 只读 profiling 与历史经验、每个 plan 只允许一步优化；executor 把 plan 具体化为 NKI 代码；summarizer 对比慢/快 kernel 对，写出一句话级策略并抽成伪代码。候选选择函数是设计要点——先在**每个 plan 组内**取最快的正确 kernel（保证每条探索方向都贡献出自己的最佳结果），再在代表池里按实测延迟取 top-B，正确 kernel 不足时用上一轮候选补位，等于把采样预算倾斜给「怎么改都没提升」的难题。

它的记忆把**负改写**也收进来（生成的更慢 kernel → baseline），用加速比阈值 `tpos = 1.04`、`tneg = 1.15` 把关。而作者对记忆价值的定性结论很克制：记忆主要在**成本效率**（同样 speedup 从 16 轮降到 13 轮、省 16–17% 成本），采样足够多时 beam search 单独也能达到相近最好成绩。

[[MultiAgent-PyTorch-Tuning-MLSys26]] 的价值不在分数而在**把框架变成可测量坐标系**：islands 数、`ε`（探索比例）、交叉 vs 变异、并行评估度——四个旋钮全指向「探索多少」。它随后做了单向收紧的消融（默认 2.17× → 只给单种子 2.15× → 关并行 1.99× → 单 island 2.75× → exploit 拉满 2.38× → 再缩解库 2.81×），最后那个变体「事实上等价于 PIKE-B」——这本身就是结论：**复杂的探索机制在收紧后回到了最简单的利用型策略**。注意 `EO` 单独加是负收益，必须配小解库才转正。

[[LLM-AutoTuner-Synthesis-MLSys26]] 把「调优器表现」压成一个可对照标量（等时间点上相对 random search 的改进，基线为 0、立刻找到全局最优为 1），这一步是整篇能被自动化的**前提**——没有适应度函数就没有进化循环。它的边界同样清楚：8 个定向生成的算法里 5 个明显受益（平均 +30.7%），但两个 hotspot 定向算法与带信息的 convolution 定向算法**反而更差**。

### 2. 覆盖式生成：把测试套件当唯一判据

[[TritorX-MLSys26]] 刻意不用推理式 agent，而用固定状态链（`Generate → Linter → JIT 编译 → 测试 → 反馈`）：理由是生产基础设施里要能定位「到底执行了什么」。两个决定成败的部件都不是生成能力——linter 挡两件事（产物符合 Triton JIT 接口约定、wrapper 里不许偷偷调用尚未实现的 ATen 算子或退回主机），日志摘要用独立 LLM 压缩数千 token 的编译器日志以免主会话上下文被吃掉。

它的测试编排值得单独记：主测试集是 PyTorch 原生 OpInfo（覆盖各 dtype、形状、参数组合），另加一层**生产输入**测试——用 `__torch_dispatch__` 拦下 NanoGPT、DLRM 与内部推荐模型的单次前向/反向，记录每个算子实际收到的张量形状，解决「测试集覆盖不到真实分布」。这条是「判据要贴着部署分布」的直接实现。

[[VeriMoA-MLSys26]] 解决的是同一形态里的另一个问题：多智能体的噪声如何不累积。它的形式化卖点是全局缓存 `C` 单调增长（`C_{<i+1} ⊃ C_{<i}`，从更大集合取 top-n 不会降低最小值也不会降低平均值），于是「单调知识累积」成立。质量分不交给 LLM 打分，而走模拟器分层评判并把复位信号、信号驱动冲突、时序约束写成显式评分项——等于给通用 LLM 注入 HDL 领域的反馈。消融显示缓存是主项（28.86% → 40.79%），两阶段中间表示单独只有 +2.60 点、叠在缓存上才发挥 +11.27 点。

### 3. 运维与安全：用代理判据替代真值

[[PROMPTS-MLSys26]] 的关键设计是**把合法性交给编译器**：切分是否可行不靠 agent 自证，TPU 编译器会直接拒绝非法 mesh（不兼容网格、内存违规），零额外插桩、天然 fail-fast——Case 4 正是靠它在执行前挡掉会 OOM 的提案。它的上下文与推理引擎解耦：换模型、换硬件、换负载都不改 agent 架构，只往知识库里加文档；这条设计直接对应「8 个 case 中 7 个在历史数据库里没有精确匹配、靠 first-principles 推理给出方案」。

它还有一个不常见的工程取舍：产出**三个带引用的候选**而不是一个答案，于是可编译率只有 **69%** 仍能当场解决问题。

[[ADR-MLSys26]] 的起点是一个结构性空白：网关方案在网络边界拦流量更容易实现，但需要改 MCP host、不兼容流式响应、只拿到片段而丢掉环境与上下文。于是它改在端点侧解析 Cursor、Cline、Claude Code 的本地 SQLite 与 JSONL，把分散日志关联成完整 session（prompt → reasoning → tool call → 结果），单次运行平均 **0.182 秒**。

检测分两级：tier 1 用轻量 LLM 做高召回筛分（存疑就升级，只有明确无害才短路），tier 2 按事件特征自适应选择查哪些 MCP provider。分层本身有成本证据——triage 在 USD 0.017 / 2.3 s 下处理 **40.7%** 任务，只有余下部分才付 USD 0.029 / 29.7 s。

[[CSLE-MLSys26]] 是这一族里最诚实也最受限的一篇：它把目标系统虚拟化成孪生（Docker + OVS + netns + NetEm），从孪生采集 trace 辨识出 MDP/POMDP/Markov game，在仿真里学策略再回孪生验证。动机是执行时间——孪生里执行一次攻击或一次防护重配置要几分钟，仿真里对应动作被抽象成 MDP 的一步、耗时降到毫秒级。它给出的可引用硬数字只有平台规模、代码行数与监控开销（约 6% CPU / 1% 内存），并明确写出未在生产环境评估学到的策略。

---

## 三、判据与边界

**判据一：成本必须与质量一起报，否则冠军会换人**。[[MultiAgent-PyTorch-Tuning-MLSys26]] 按每任务 USD 25 预算重算，冠军变成「PIKE-B + 便宜的错误修复」（**2.51×**），优于两个用强模型做修复的变体；预算低于 USD 10 时 torch.compile 反而更有竞争力。[[AccelOpt-MLSys26]] 的「便宜 26×」与 [[ADR-MLSys26]] 的 USD 0.024/任务都是同一类口径——这一族里**贵不等于好**已经是共识，但只有把美元写进表格的论文才能被比较。

**判据二：报告的覆盖率常常是集成上界，不是单次水平**。[[TritorX-MLSys26]] 的 84.7% 是「多次运行 + 多配置 + 集成」的结果，单配置只有 **55.3%**，两次运行简单取并集就把 55% 提到 64%。同理 [[VeriMoA-MLSys26]] 的 73.31% 需要 4×6 的 agent 规模与 n=10 的采样，[[AccelOpt-MLSys26]] 的 61% 是被选定主配置下的平均。**读这一族的数字时必须先问「是什么被聚合了」**。

**判据三：专用化不是免费收益**。[[LLM-AutoTuner-Synthesis-MLSys26]] 里定向生成的算法反而在两个应用上更差；[[MultiAgent-PyTorch-Tuning-MLSys26]] 的 exploit 拉满是负收益；[[AccelOpt-MLSys26]] 去掉记忆后最好成绩几乎不变。三篇从不同角度支持同一个结论：**在当前证据下，「更聪明的搜索」的边际收益低于「更好的反馈与更稳的落地」**。

**边界与已知失效**：
- [[TritorX-MLSys26]] 的类别难度差异极大：Shape Manipulation 类达 **96.0%**，Deep Learning 类显著更低（涉及精确数值与归约顺序）。它能在 QEMU 模拟器上单次拿到 **73.1%**，把 bring-up 前移到流片之前，但这是在「有 OpInfo 可依」的前提下。
- [[PROMPTS-MLSys26]] 的边界是内存硬约束：Case 4 在 8×16 拓扑上首选 `{data:2, model:4, seq:16}` 直接 OOM——降低序列并行使每芯片激活内存翻倍，最终可用的 `{data:2, model:2, seq:32}` 保住了序列并行、接受了更高通信成本。
- [[ADR-MLSys26]] 的战术覆盖极不均衡：Security Control Bypass 5/5、Operational Impact 4/4，但 Permission Abuse 只有 **1/5**。它的分层也不总是正收益——去掉 triage 反而把 recall 升到 0.805、F1 升到 0.868，代价是引入 2 个误报。
- [[CSLE-MLSys26]] 的结论止于孪生，且模型误设的实证结论很微妙：仿真的**预测性能**对误设敏感，但学到的策略在孪生里的**实际性能**变化很小。

**显式冲突：agent 形态该不该收敛**。[[TritorX-MLSys26]] 明确说推理式 agent 在生产基础设施里更难调试，因此选固定状态机；[[ADR-MLSys26]] 的 tier 2 恰恰是可自适应选择查询路径的推理 agent；[[AccelOpt-MLSys26]] 用三体分工但把每步 plan 限死为「一步优化」。三者对自由度的态度完全相反，而它们都没有给出「自由度与成功率」的同条件对照——这是本族最缺的一类实验。

**方法论的共同弱点**：多数论文的主结果建立在单次调用或少量 case 上（[[PROMPTS-MLSys26]] 每个负载只调一次、[[AccelOpt-MLSys26]] 的 14 个 NKI kernel），统计功效有限；[[CSLE-MLSys26]] 则几乎没有可引用的数值结论，全部落在图中。跨论文的「谁更好」目前只能靠成本口径与可编译率这类间接指标判断。

---

## 四、关联

- [[AI-Agent-Systems]]：本页是那个概念页在「优化回路」这一侧的展开——被优化的是内核、切分配置、调优算法与安全策略，而不是任务本身。
- [[Agent-Memory]]：[[AccelOpt-MLSys26]] 的经验队列与 [[PROMPTS-MLSys26]] 的案例/文档双库是记忆在离线优化回路里的两种形态；[[MultiAgent-PyTorch-Tuning-MLSys26]] 的解库则是记忆在搜索空间里的等价物。
- [[ML-Hardware-Codesign]]：[[TritorX-MLSys26]] 为新 ASIC 生成算子内核、[[RocketPPA-MLSys26]] 预测 PPA，两者把 LLM 分别放在内核侧与设计侧。
- [[ML-Compilers-and-Kernels]]：[[AccelOpt-MLSys26]] 与 [[MultiAgent-PyTorch-Tuning-MLSys26]] 的产物都是内核，判据是编译器与 benchmark。
- [[TPU]]、[[PyTorch]]、[[Megatron-LM]]：[[PROMPTS-MLSys26]] 的 ici_mesh 切分、[[MultiAgent-PyTorch-Tuning-MLSys26]] 的推理优化、以及集群级并行配置分别以这三个实体为落点。
- [[MCP]]：[[ADR-MLSys26]] 的遥测对象正是 MCP 工具调用序列，它的核心指控是「网关拿到的是片段而丢掉上下文」。
- [[Cloud-Production-Operations]]：[[ADR-MLSys26]] 与 [[CSLE-MLSys26]] 都属于运维回路，前者有生产遥测支撑、后者只有孪生。
- [[Formal-Verification]]：[[VeriMoA-MLSys26]] 把硬件设计原则写成显式评分项，是把「规格约束」搬进搜索回路的轻量做法。
- [[MLSys-2026]]：本页证据的出处索引。
