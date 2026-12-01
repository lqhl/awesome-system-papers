---
type: synthesis
title: "[Deprecated] Transactional Agent State (TAS)：KV 状态 × 沙箱状态联合推测与原子回滚运行时"
kind: research-proposal
status: deprecated
tags: [research-proposal, deprecated, ai-agent-systems, speculative-execution, snapshot-restore, kv-cache, sandbox, os-abstraction]
updated: 2026-11-30
---

# [Deprecated] Transactional Agent State (TAS)：KV 状态 × 沙箱状态联合推测与原子回滚运行时

> [!WARNING]
> **状态：Deprecated（暂缓 / 归档备忘）**。经复盘评审，本提案存在三大核心硬伤：① **负载假设超前（Gap-driven 过度设计）**：当前真实 Coding/Computer-Use Agent 仍以单线长程迭代或独立 Best-of-N 为主，高频 MCTS 跨分支回滚的 Motivation 偏弱，端到端耗时大头仍在 LLM Decode 与工具执行本身；② **工程体量远超 Small Lab 承受力**：同时耦合 GPU KV RadixCache、OverlayFS/XFS reflink、CRIU lazy-pages、seccomp-BPF、Rust Coordinator 与 TLA+ 形式化验证，易陷入底层调试泥潭；③ **未经 Profiling 证实收益**，硬拼六大热点反而稀释核心抽象。**保留本文档仅作设计空间备忘**，后续仅当在真实 Agentic RL Rollout 火焰图中亲测到占比 >30% 的单一跨层瓶颈时，再抽取该单一痛点做极简原语重启。

> **定位**：冲刺 **OSDI / SOSP** 的 Agent 原生操作系统抽象与运行时研究提案（对应 [[Small-Lab-AI-Infra-Research-2026]] 中的 **方向 5A**）。面向中小规模真机实验台（**1–2 × 8×H20 + L40S/CPU 沙箱节点**），提出将推理侧 [[KV-Cache]] Radix Tree 分支与 OS/沙箱侧执行状态统一为**语义事务单元（Transactional Agent State, TAS）**，在有状态多分支探索与长工具等待窗口中实现**代价驱动的联合推测、原子回滚与二维局部性调度**。

---

## 1. 核心问题与反直觉动机：割裂状态机下的「状态撕裂」与「双重回滚税」

### 1.1 实证背景：有状态 Agent 正在成为双向状态密集型负载

2026 四大系统顶会的实证共同揭示：现代 AI Agent（Coding Agent、Computer-Use Agent、Deep Research、Agentic RL Rollout）的性能瓶颈已彻底离开单次 LLM 前向计算，转向**长程状态演化与跨层等待**：

- **推理与规划等待主导端到端延迟**：[[OSWorld-Human-MLSys26]] 实证表明，规划与反思占计算机使用 Agent 总延迟的 **75%–94%**，领先 Agent 仍比人类最优轨迹多花 **1.4–2.7×** 的步数，且历史累积使后段单步延迟攀升至开头的 **3×**；[[Axon-ATC26]] 测得生产编码会话平均 **24.3 轮**（P95 达 **56 轮**），历史上下文占 **84.1%**。
- **工具执行与环境回滚吞噬关键路径**：[[AgentMesh-ATC26]] 测得外部工具执行占端到端时长的 **33.6%–64.8%**；在 MCTS / Tree-of-Thought / 树形 RL Rollout 等多分支有状态探索中，[[DeltaBox-ATC26]] 揭示相邻检查点间进程内存增量仅占 **12.2%**、文件系统增量仅占 **0.005%**，但传统沙箱快照（如 E2B 检查点 1072 ms、恢复 424.7 ms）仍吞噬 **41.5%–46.3%** 的轨迹时间。
- **搜索屏障与状态膨胀双向夹击**：推理侧的奖励/观测依赖屏障（reward/observation barrier）导致多分支探索并发度坍塌、GPU 掉入 memory-bound（[[Zhong-SpecToT-OSDI26]]）；而一旦放开分支宽度，KV Cache 随路径数线性膨胀（64 beam 时占显存超 **80%**、换入换出占运行时 **85%**，[[LocalityAware-BeamScheduling-MLSys26]]）。

### 1.2 反直觉核心洞察：为什么「分别优化再拼装」会引发系统性退化

当前系统栈将有状态 Agent 的执行强行割裂为两个**彼此盲视的状态机**：
- **认知状态机（Cognitive State）**：位于 GPU HBM / Host DRAM 的 KV Radix Tree 分支，由推理引擎维护（[[SGLang]]、[[MotifAgent-ATC26]]、[[Agentix-NSDI26]]、[[FlashAgents-MLSys26]]、[[Zhong-SpecToT-OSDI26]]）。
- **世界状态机（World State）**：位于 OS / 微虚机沙箱的文件系统层、进程地址空间、打开 FD 与环境变量，由沙箱/快照系统维护（[[DeltaBox-ATC26]]、[[Holmes-ProcessSnapshot-OSDI26]]、[[Arca-OSDI26]]、[[Lamprou-Semisolates-OSDI26]]）。

直觉上似乎只需把最快的推理引擎（如 [[SGLang]] HiCache）与最快的沙箱快照（如 [[DeltaBox-ATC26]]）拼接起来即可。然而，**当系统引入多分支探索（MCTS / Best-of-N / Parallel Rollout）或工具等待期推测执行时，这种割裂会产生三类工程胶水无法根除的本质病灶**：

1. **跨层状态撕裂（Cross-Layer State Tearing）**：若仅在推理侧做树级推测（如 [[Zhong-SpecToT-OSDI26|SPEX]]），多个推测分支会并发操作同一份沙箱环境，导致构建产物、临时文件（如 `__pycache__`、`/tmp` 锁文件）与进程状态互相污染，使推测观测偏离串行语义；反之，若仅在沙箱侧完成毫秒级回滚（如 [[DeltaBox-ATC26]]），推理引擎对「哪条探索分支已被剪枝或回滚」一无所知，废弃分支的私有 KV 仍作为「幽灵 KV」滞留 HBM 并被异步刷入 Host DRAM，挤占活跃共享前缀（[[MotifAgent-ATC26]] 实证粗粒度驻留会使早驱逐率从 **0.77%** 恶化至 **5.13%**）。
2. **生命周期失配引发的「不对称存活」与「双重回滚税」**：推理侧的缓存淘汰（LRU / S3-FIFO）与沙箱侧的热模板 LRU 池（[[DeltaBox-ATC26]] 的 $N_{\text{tpl}}$ 上限）各自独立运行、缺乏共享价值锚点。这导致高频出现**不对称存活（Asymmetric Survival）**：
   - *KV 存活但沙箱淘汰*：分支 KV 仍驻留 HBM，但沙箱热模板已被逐出，恢复被迫退化至 CRIU `lazy-pages`（**9.29 ms**）甚至命令重放（**14.2 s**）；
   - *沙箱存活但 KV 淘汰*：沙箱模板 1.86 ms 即可拉起，但对应 KV 前缀已被 HBM 驱逐，被迫触发数百毫秒的重新 prefill 或慢速主机换入（[[Strata-OSDI26]] 实测加载可占 prefill 的 **74%**）。
   若两层独立缓存的命中率分别为 $p_K$ 与 $p_S$，由于任一层失配都会暴露长尾重建延迟，**联合快路径命中率骤降至 $p_K \cdot p_S$**，且单边保留的资源在另一边已失效时沦为纯浪费。
3. **推测执行屏障与副作用语义真空**：[[hS-OSDI26]] 暴露出通用 OS 级推测的硬伤——一旦脚本触碰网络、IPC 等不可延迟副作用（`U` 状态），就必须**作废全部后续推测**，将整条流水线重新串行化；[[LibDSE-OSDI26]] 同样表明同步 barrier 若直接落在关键路径上会腰斩推测收益。而在 Agent 负载中，一次工具调用往往混合了「纯只读探测」「可隔离的本地文件变更」与「不可回滚的远端 API 写入」，且 LLM 推理与工具执行共享同一个语义上下文。缺乏统一的跨层事务边界，就既无法安全放行工具等待期的推理前瞻，也无法避免错误推测向外部世界泄漏副作用。

> **核心论点（Thesis）**：对于有状态 AI Agent，GPU 显存中的 KV Prefix Branch 与 OS 沙箱中的 `(Filesystem, Process, Env)` 并非两个可独立管理的缓存，而是**同一个计算续延（Continuation）的不可分割两半**——前者是 Agent 的「工作记忆」，后者是 Agent 的「外部堆」（呼应 [[Arca-OSDI26]] 与 [[Lamprou-Semisolates-OSDI26]]）。操作系统与推理运行时必须共同提供一等抽象 **Transactional Agent State (TAS)**，以统一事务语义打通跨层写时复制、共死共活回收、代价驱动的联合推测与二维局部性调度。

---

## 2. OS 级新抽象：Transactional Agent State (TAS)

### 2.1 数据模型与语义事务单元定义

类比 Unix 进程抽象将 CPU 寄存器、虚拟内存与文件描述符绑定为 `fork()`/`exit()` 的原子生命周期单元，**TAS** 将异构硬件上的认知态与世界态绑定为单个可分叉、可推测、可原子提交或撤销的语义事务对象：

```text
TASHandle T = {
    tid        : uint64,          // 全局唯一事务 ID
    parent_tid : uint64,          // 逻辑事务树父节点（构成多分支搜索 DAG/Tree）
    epoch      : uint64,          // 跨层单调因果版本号（原子可见性屏障锚点）
    state      : TASState,        // 六态生命周期状态
    kv_ref     : RadixNodeRef,    // 推理侧不可变前缀句柄（逻辑页表 + HBM/DRAM 层级指针）
    world_ref  : WorldDeltaRef,   // 沙箱侧 CoW 增量句柄 (DeltaFS layer_chain, DeltaCR tpl/CRIU, env_delta)
    eff_log    : EffectSummary,   // seccomp-BPF / 网关捕获的读写路径依赖（含负依赖）与副作用分级
    cost_meta  : CostProfile      // 联合重算/恢复代价估算、共享扇出度、最近访问时间
}
```

**核心不变量（Cross-Layer Consistency Invariants）**：
1. **双态版本原子性（Atomic Dual-State Visibility）**：任意时刻对 Agent 可见的执行视图，其 `kv_ref` 所隐含的观测历史必须与 `world_ref` 对应的文件系统/进程状态严格属于同一 `epoch`。在推理节点（H20）与沙箱节点（L40S/CPU）跨机部署时，`TAS Coordinator` 充当单一权威提交点：双方各自完成写时复制准备（`SPEC_UNCOMMITTED` 在提交前对外不可见）后，由 Coordinator 单步原子翻转持久化 `epoch` 指针发布；若任一侧节点崩溃，重启时按最新已提交 `epoch` 清理未提交的孤儿 KV 与 `upperdir`，绝不留下「KV 已前进、沙箱未提交」的半成品。
2. **外部透明性（Failure Transparency，借鉴 [[LibDSE-OSDI26]]）**：处于 `SPECULATING` 状态的 TAS 事务产生的所有外部不可回滚效应（Class 2）必须被屏障截留，永不提前暴露给外部世界；仅当事务进入 `COMMITTED` 后才按因果序释放。
3. **共死共活回收（Fate-Sharing Reclamation）**：逻辑事务树中任一不可达或 `ABORTED` 节点，其私有 `kv_ref` 后缀页与 `world_ref` 独占层必须同步进入回收路径，消除单边「幽灵状态」。

### 2.2 TAS 六态生命周期状态机

```mermaid
stateDiagram-v2
    [*] --> ACTIVE : tas_init() / tas_fork(COW_SHARED)
    ACTIVE --> SPECULATING : tas_speculate(pred_obs, budget)
    ACTIVE --> BARRIER_WAIT : tas_barrier(Class2_Effect)
    SPECULATING --> BARRIER_WAIT : 触碰不可延迟外部副作用
    BARRIER_WAIT --> ACTIVE : 前序 epoch 提交并释放外部 I/O
    BARRIER_WAIT --> ABORTED : 前序推测失效 / 取消
    SPECULATING --> VERIFIED : 真实观测到达且依赖/语义验证通过
    VERIFIED --> COMMITTED : tas_commit() 原子双态切换
    COMMITTED --> ACTIVE : 成为新基线继续推进
    SPECULATING --> ABORTED : 验证失败 / 依赖冲突 / 搜索剪枝
    ACTIVE --> ABORTED : tas_rollback() 回退至祖先
    ABORTED --> RECLAIMED : tas_gc() 跨层引用计数归零
    COMMITTED --> RECLAIMED : 被更深祖先合并或会话终结
    RECLAIMED --> [*]
```

### 2.3 六个正交系统原语（TAS API）

TAS 向上层 Agent 框架（OpenHands、SWE-Search、LangGraph、自研 MCTS/RL 编排器）暴露六个极简、语言无关的原语（并可通过轻量代理层对标准 OpenAI API + MCP 工具流透明适配）：

| 原语 | 语义与跨层动作 | 典型延迟目标 |
|---|---|---|
| `tas_fork(parent, mode, hint) -> tid` | **跨层零拷贝分叉**：推理侧递增 `RadixCache` 前缀节点引用计数（零显存拷贝）；沙箱侧执行 `DeltaFS` 层冻结（$O(1)$）与 `DeltaCR` 热模板/XFS `reflink` 绑定（若 `hint` 标记为只读步则跳过模板 `fork`）。 | 约 0.2–1.9 ms |
| `tas_speculate(tid, pred_obs, budget) -> spec_tid` | **受控联合推测**：在工具或奖励尚未返回时，以预测观测 `pred_obs` 派生隔离的 `SPECULATING` 子事务；在临时 Radix 子树上抢占式预填充/预解码，同时在隔离 `upperdir`（Semisolates 模式）内允许无外部副作用的后续本地动作提前执行。 | 异步隐藏于工具等待期 |
| `tas_barrier(tid, eff_class) -> ticket` | **分级语义屏障**：识别到不可延迟外部效应（如 HTTP POST、`git push`、写远端 DB）时，挂起该外部效应的发布而不强制杀死同事务内无依赖的本地只读分析或前缀预热；待前置 `epoch` 提交后原子放行。 | 亚毫秒级拦截开销 |
| `tas_commit(spec_tid, actual_obs) -> status` | **原子验证与提交（含仅限 KV 侧的 Partial Prefix Commit）**：比对 `actual_obs` 与 `pred_obs` 以及 `eff_log` 读写路径依赖；完全匹配则原子将临时 Radix 分支转正并 `hotswitch` 合并 `upperdir`；若观测仅前段匹配（如工具日志前缀一致），则严格执行**跨层不对称回退**：沙箱侧 Class 1 状态遵守 All-or-Nothing 原子语义整步丢弃 `upperdir`（约 0.19 ms，杜绝半提交脏文件），仅在推理侧执行 **Partial Prefix Commit** 保留最长公共 KV 前缀并重算差异后缀。 | 约 0.2–0.5 ms |
| `tas_rollback(cur_tid, target_tid)` | **原子跨层回退**：将沙箱通过 `DeltaFS hotswitch` + 热模板 `fork`（或 `lazy-pages`）回退至 `target_tid`，同时将推理侧活动指针回退至 `target_tid.kv_ref`，并对被抛弃分支的私有 KV 块立即打上 `DEAD` 标记。 | 约 1.9 ms（热路径） |
| `tas_gc(tid)` | **耦合引用计数垃圾回收**：沿逻辑事务树递归递减 `kv_ref` 与 `world_ref` 引用计数；归零分支的 KV 块**跳过 HiCache 写回直接释放**（零 PCIe 浪费），同时安全裁剪不可达的 `overlayfs` 私有层与无依赖的 CRIU 增量镜像。 | 后台异步，0 阻塞 |

### 2.4 跨层 CoW 与「共死共活」分级回收机制

这是 TAS 与「SGLang + OverlayFS 简单拼装」的分水岭之一——将两层原本割裂的存储层次统一到同一张**联合状态价值账本**中：

1. **三层协同存储层级（Joint Tiering）**：
   - **L0（热态 / 亚毫秒级恢复）**：KV 驻留 GPU HBM + 沙箱驻留常驻热模板池（`DeltaCR`）与内核 `dentry` 缓存；
   - **L1（温态 / 毫秒至十毫秒级恢复）**：KV 异步降级至 Host DRAM（[[SGLang]] HiCache / [[Strata-OSDI26]]）+ 沙箱退化至基于 `userfaultfd` 的 CRIU `lazy-pages`（约 9.29 ms）或 [[Holmes-ProcessSnapshot-OSDI26|Spice]] 风格的按需页映射；
   - **L2（冷态 / 零写回丢弃）**：`ABORTED` 或低价值死分支，**双边同时直接丢弃**——既不占用 Host DRAM 带宽，也不刷写 CRIU 磁盘镜像。
2. **耦合驱逐定价（Coupled Eviction Utility）**：
   每个活跃叶节点 $T$ 的单位空间保留价值定义为联合重建代价除以加权资源足迹：
   $$U_{\text{joint}}(T) = \frac{P_{\text{reuse}}(T) \cdot \left( C_{\text{prefill}}(T) + C_{\text{world\_restore}}(T) \right)}{\lambda_{\text{HBM}} \cdot M_{\text{KV}}^{\text{priv}}(T) + \lambda_{\text{DRAM}} \cdot M_{\text{world}}^{\text{priv}}(T)}$$
   其中 $M_{\text{KV}}^{\text{priv}}(T)$ 与 $M_{\text{world}}^{\text{priv}}(T)$ 仅统计该分支的**独占增量**（共享祖先按扇出度分摊，吸收 [[MotifAgent-ATC26]] 的 `Layered` 分段思想与 [[Harness-Free-Agent-KV-Lifecycle]] 的 S3-FIFO 抗扫描骨架）。当 HBM 或模板池任一侧触发水位线时，**按 $U_{\text{joint}}$ 同步对最低价值分支执行 L0 → L1 协同降级**，从根本上消灭「KV 在 HBM、沙箱已掉盘」或「沙箱在热池、KV 已被踢」的不对称存活现象。

---

## 3. 代价驱动的联合推测、语义屏障与二维局部性调度

### 3.1 落实 OSDI 2026 推测执行判据：闭环收益模型

[[Speculative-Execution]] 综合 [[OSDI-2026]] 七篇系统层推测论文提炼出核心判据：**推测是否划算，不取决于孤立的命中率，而取决于「把失败代价做成设计不变量」以及「净收益三项账」**：

$$\text{NetGain}(T) = P_{\text{hit}}(T) \cdot \Delta T_{\text{wait}}(T) - \left(1 - P_{\text{hit}}(T)\right) \cdot \left(C_{\text{rb}}^{\text{KV}} + C_{\text{rb}}^{\text{world}}\right) - C_{\text{tax}}$$

TAS 从三个维度将该判据工程化为在线闭环准入控制器：

1. **结构性压低回滚代价 $C_{\text{rb}}$**：
   - 推理侧：推测生成的 KV 写入临时 Radix 子树且标记为 `SPEC_UNCOMMITTED`，失败时仅释放页表引用、零写回（$C_{\text{rb}}^{\text{KV}} \approx 0$，与 [[Zhong-SpecToT-OSDI26|SPEX]] DFS 侧及 token 级草稿同构）；
   - 沙箱侧：对只读探测命令（占 Coding Agent 轨迹约 **77%**，[[DeltaBox-ATC26]]）跳过进程模板 `fork`，对本地写命令使用 `DeltaFS` 隔离 `upperdir`（丢弃仅需元数据回收，约 **0.19 ms**），彻底避开 [[hS-OSDI26]] 每命令 **217 ms**（含 120 ms 沙箱建立）的高昂通用隔离税。
2. **闭环抑制常驻税 $C_{\text{tax}}$（修复 SPEX 与 hS 的开环缺陷）**：
   [[Zhong-SpecToT-OSDI26|SPEX]] 依赖一次静态 roofline 计算全局推测预算 $k_{\text{total}}$，在并发波动时存在推入 compute-bound 的风险；[[hS-OSDI26]] 的固定窗口在 LogAnalysis 上甚至倒退 **33%**。TAS 引入**在线闭环预算控制器**：每 $W$ 个 decode step 采样实时 TPOT、HBM 剩余水位与 CPU 沙箱池利用率，仅当 GPU 处于 memory-bound 空闲窗口（或工具等待导致批大小骤降）且预计等待 $\Delta T_{\text{wait}} > \gamma \cdot C_{\text{tax}}$（如工具延迟 $> 100\text{ ms}$）时才分配推测槽位；一旦主路径（Primary Branch）到达或 TPOT 逼近 SLO 阈值，立即抢占挂起推测任务（借鉴 [[Sereno-OSDI26]] 将推测工作作为可随时让路的弹性预算）。
3. **三类高价值联合推测源**：
   - **工具等待期结果推测（Outcome Speculation，严格区分可预测与不可预测分支）**：在运行耗时编译/测试（`pytest`、`cargo test`、长时构建）期间，针对输出高度模板化的「测试通过（PASS）」分支推测其下一步清理/总结或收尾命令并提前预填充；而对 stderr traceback 高度多变的「测试失败（FAIL）」路径，**不强行猜测完整报错文本**，而是退化为基于已产出 stdout 的流式增量 Prefill 与只读源码/上下文预加载，避免低命中率空耗算力；
   - **局部 Motif 与计划转移推测（Plan/Motif Speculation）**：融合 [[MotifAgent-ATC26]]（**44.7%–69.4%** 任务共享三工具片段）与 [[AgenticCache-MLSys26]]（2-gram 计划转移概率达 **59.7%**），在当前工具执行间隙预填充下一阶段稳定工具 schema 与上下文前缀；
   - **有状态搜索树前沿推测（Stateful Tree-Frontier Speculation）**：将 [[Zhong-SpecToT-OSDI26|SPEX]] 的临时树 UCB 模拟推广至有状态沙箱——在当前 rollout 等待测试评估或奖励打分时，对预测下一步将被扩展的候选节点提前执行 `tas_fork`、挂好 `DeltaFS` 层链并预生成下一 thought 的 KV。

### 3.2 非幂等外部副作用的分级拦截与语义屏障

面对现实 Agent 必然涉及的网络请求、外部数据库与远端 API，TAS 拒绝 [[hS-OSDI26]]「一遇不可延迟副作用即全盘作废推测」的粗暴做法，也补齐 [[DeltaBox-ATC26]] 对外部世界失明的短板，将全部工具调用与系统调用划分为**三级效果类**：

| 效果分级 | 典型操作 | 沙箱/网关处理机制 | 对推测执行的影响 |
|---|---|---|---|
| **Class 0（Pure / Read-Only）** | `cat`, `grep`, `ls`, `git diff`, 只读工具查询、本地静态分析 | 基于白名单 + seccomp-BPF 路径读追踪（含 `ENOENT` 负依赖）；**跳过进程模板 `fork`** | **无约束推测**：自由并发与前瞻执行，回滚代价近零 |
| **Class 1（Contained / Deferrable）** | 本地文件编辑、`sed -i`, `pip install`, 编译构建、`pytest` 单元测试 | 归入 `DeltaFS` 隔离 `upperdir`（XFS `reflink` 4 KiB 块级 CoW）+ Semisolates 风格路径写集记录；支持多层**效果堆叠（Effect Stacking）** | **受控推测**：允许推测链连续推进，提交时校验读写依赖与真实观测 |
| **Class 2（External / Non-Deferrable）** | `git push`, 公网 HTTP `POST/PUT/DELETE`, 写远端 DB、发消息/交易 API | 在独立网络代理（NPD）与 MCP 网关边界由 `tas_barrier` 强制截留 | **精准挂起而非全局作废**：仅阻塞该外部副作用的发布（进入 `BARRIER_WAIT`），不打断同事务内无数据依赖的本地分析与下游前缀预热；待前置 `epoch` 提交后原子释放 |

> **与 [[Lamprou-Semisolates-OSDI26|Semisolates]] 的关键区别**：Semisolates 面向命令行日常交互，明确声明其效果堆叠「不是事务」（允许不一致的部分应用）；TAS 则通过 `epoch` 版本号与 `eff_log` 依赖校验，将 Class 1 效果纳入严格的全有或全无（All-or-Nothing）事务提交，并将 Class 2 外部调用统一收口到 MCP / 网络代理屏障，避免 [[hS-OSDI26]] 因单次网络探测而摧毁整条流水线。

### 3.3 二维局部性感知的执行序重排（Joint 2D-Locality Scheduling）

在 MCTS、SWE-Search 或多分支 Best-of-N 探索中，并发活跃分支数往往轻易超过单机 HBM 与沙箱热模板池容量。[[LocalityAware-BeamScheduling-MLSys26]] 在纯文本 Beam Search 上证明，仅重排同 step 内的执行顺序就能将 KV 搬运量压至基线的 **0.9%**（端到端提速 **3.39–9.72×**）。然而在有状态 Agent 中，**仅按 KV 前缀聚类仍会导致沙箱层栈频繁切换与模板池抖动**。

TAS 将执行序重排推广为**二维联合局部性调度（2D-Locality TAS Grouping）**：
1. **联合亲和度度量**：定义两个待执行分支 $T_i, T_j$ 的二维重叠收益为：
   $$\text{Overlap}(T_i, T_j) = w_{\text{KV}} \cdot |\text{PrefixKV}(T_i) \cap \text{PrefixKV}(T_j)| + w_{\text{world}} \cdot |\text{LayerChain}(T_i) \cap \text{LayerChain}(T_j)|$$
2. **Balanced TAS Grouping + 双通道异步预取**：在每个调度窗口内，按剩余 HBM 与模板池双重预算动态划定组大小，采用贪心最大二维重叠聚类，并保持最少批轮数下的**均匀分组（Balanced Grouping）**。当第 $g$ 组分支在 GPU 上执行 decode 与本地工具步时，利用预留的显存/内存 headroom 通过双通道并发预取第 $g+1$ 组——PCIe DMA 通道将第 $g+1$ 组 KV 从 Host DRAM（HiCache）拉入 HBM，CPU 侧同步将第 $g+1$ 组被换出的沙箱镜像通过 `lazy-pages` 预热为常驻热模板。
3. **流式工具交接叠加**：对于同组内耗时较长的日志型工具（如测试框架持续输出 stdout）或并行子 Agent 的位置稳定输出，叠加 [[FlashAgents-MLSys26]] / [[AgentMesh-ATC26]] 的增量 prefill，进一步隐藏工具尾延迟。

---

## 4. 与现有工作的深度定位对比

下表横向对比推理侧状态系统、沙箱快照与效果控制系统、系统层推测执行系统、工作流编排系统与 **TAS Runtime** 的本质差异：

| 系统类别 | 代表工作 | 管理的状态域 | 跨层原子提交/回滚 | 推测对象与回滚税 | 非幂等外部 I/O 处理 | 调度局部性维度 |
|---|---|---|---|---|---|---|
| **推理侧状态系统** | [[SGLang]] / [[MotifAgent-ATC26]] / [[Agentix-NSDI26]] / [[FlashAgents-MLSys26]] | 仅 GPU/Host KV Cache 与请求队列 | 无（对沙箱状态盲视，易产生幽灵 KV） | 仅流式重叠或前瞻路由，无副作用回滚 | 不感知 | 一维（KV 前缀 / 程序亲和） |
| **沙箱与效果控制** | [[DeltaBox-ATC26]] / [[Holmes-ProcessSnapshot-OSDI26\|Spice]] / [[Arca-OSDI26]] / [[Lamprou-Semisolates-OSDI26\|Semisolates]] | 仅 OS 文件系统、进程内存或续延 | 仅沙箱内部原子（与 KV 生命周期割裂） | 无主动推测调度（仅被动响应 C/R） | 阻断、忽略或交由用户态手动处理 | 仅单机沙箱模板 LRU / 页局部性 |
| **系统层推测执行** | [[Zhong-SpecToT-OSDI26\|SPEX]] / [[hS-OSDI26\|hS]] / [[LibDSE-OSDI26\|libDSE]] | SPEX 仅搜索树 KV；hS 仅本地脚本 FS；libDSE 仅微服务持久日志 | 单域回滚（SPEX 不管 OS；hS 不管 GPU） | SPEX 仅纯文本树；hS 沙箱税 217 ms/命令 | hS 遇 `U` 全清空；libDSE 靠关键路径 barrier | 无跨层局部性重排 |
| **工作流编排系统** | [[Murakkab-OSDI26]] / [[AgentMesh-ATC26]] | 静态/半静态 DAG 配置与数据流边 | 无事务回滚语义 | 无分支级推测回滚（侧重资源配比与流式传输） | 外部模型/检索 API 缓存与路由 | 跨工作流复用 / 分支并行预填充 |
| **本方案（TAS）** | **TAS Runtime** | **统一 `(KV Radix Branch, World Delta)` 语义事务** | **强保证（`epoch` 原子切换 + 共死共活 GC）** | **联合推测（KV 零写回 + 沙箱亚毫秒隔离，闭环控税）** | **三级效果分类 + `tas_barrier` 精准挂起不清空流水线** | **二维联合局部性（KV 前缀 × 沙箱层链）** |

**为何绝非「SGLang + OverlayFS 工程胶水」的三点本质分野**：
1. **状态机耦合而非接口串联**：胶水方案保留两套独立淘汰策略与生命周期，必然遭受 $p_K \cdot p_S$ 不对称存活退化与跨层状态撕裂；TAS 用统一 `TASHandle`、单调 `epoch` 原子发布协议与联合价值函数 $U_{\text{joint}}$ 从内核与引擎两层重构了状态一致性边界。
2. **跨层代价闭环而非单侧硬猜**：胶水方案既无法在工具等待期安全发起跨层推测，也无法区分 Class 0/1/2 副作用；TAS 将 [[Speculative-Execution]] 的三项净收益判据落地为跨 GPU–OS 闭环控制器，并引入可部分提交（Partial Prefix Commit）与非清空式语义屏障。
3. **二维调度自由度**：胶水方案按到达顺序或单一前缀调度，无法利用多分支搜索的执行序重排自由度；TAS 首次将 [[LocalityAware-BeamScheduling-MLSys26]] 的重排思想升级为 `(KV Prefix × Sandbox Layer)` 二维聚类与双通道预取。

---

## 5. 面向小 Lab 硬件的分阶段验证路线与评测设计

本方案充分利用实验室现有异构真机配置（见 [[Small-Lab-AI-Infra-Research-2026]]）：**1–2 台 8×H20**（大 HBM + NVLink + 大容量 Host DRAM，运行 32B–70B 稠密模型或 200B+ MoE 模型与 [[SGLang]] HiCache）+ **1 台 8×L40S / 多核 CPU 节点**（承载高频沙箱微虚机/容器池、轻量 Reward/Verifier 模型与 MCP 效果网关）。

### Phase 0：真实轨迹摸底、回滚税定量拆解与 Go/No-Go 判据（第 1–2 周）

在投入重型内核与引擎改造前，先在真实有状态轨迹上用轻量化探针与回放模拟器完成上界摸底：

- **三类真实基准与轨迹**：
  1. **SWE-bench Verified / SWE-Search**（代码修复 MCTS / Best-of-N）：高频文件编辑、编译与 `pytest` 单元测试等待、深树回溯；
  2. **OSWorld**（GUI / 计算机使用，对标 [[OSWorld-Human-MLSys26]]）：超长视觉/文本上下文累积、动作分组失败回滚；
  3. **Tau2-bench / AppWorld**（多轮工具调用）：混合只读查询、本地状态更新与外部非幂等 API 调用。
- **量化三组核心前置数据**：
  1. 搭建 **Glue-Baseline（独立 SGLang HiCache + 独立 DeltaBox 策略回放）**，实测不同并发度与显存/内存压力下的**不对称存活率**、**幽灵 KV 引发的额外 prefill token 与 HiCache 写回量**；
  2. 统计工具等待期与搜索屏障期的 **GPU 空闲窗口分布**，并用 Oracle 预测器测算联合推测的理论端到端加速上界；
  3. 剖析三类基准全部工具调用的 **Class 0 / Class 1 / Class 2 占比**，验证可隔离副作用的真实覆盖面。
- **硬性 Go / No-Go 决策门槛**：
  - **Go 判据 1（协同收益）**：中等并发显存压力下，Glue-Baseline 的不对称存活与幽灵 KV 导致端到端延迟或 goodput 损失 $\ge 15\%$，或 Oracle 联合推测相对 Glue-Baseline 的加速比 $\ge 1.4\times$；
  - **Go 判据 2（可隔离度）**：真实轨迹中 Class 0 + Class 1 操作占比 $\ge 70\%$，确保分级屏障不会退化为全局串行；
  - **降级预案（Pivot）**：若实测显示高并发下 GPU 长期处于满载 compute-bound、无空闲算力可供推测，则主动收缩联合推测模块，将主力贡献聚焦于**「跨层共死共活事务缓存 + 二维局部性执行序重排」**（依然构成高完整度的 OSDI/ATC 系统论文）。

### Phase 1：TAS 核心事务协调器与双层 CoW 原型（第 3–6 周）

- **推理侧扩展（基于 [[SGLang]]，承接 [[Harness-Free-Agent-KV-Lifecycle]] 底座）**：实现 `TASRadixAdapter`，在 `RadixCache` 节点扩展 `tid`/`epoch`/`SPEC_UNCOMMITTED`/`DEAD` 标记；支持 `tas_fork` 零拷贝引用、`tas_commit` 原子转正与 Partial Prefix Commit、`DEAD` 分支跳过 `HiCache` 写回直接释放，以及基于 $U_{\text{joint}}$ 的耦合驱逐回调。
- **沙箱侧与屏障实现**：在 Linux 6.8 + XFS `reflink` 节点上集成 `DeltaFS` 风格动态层切换（初期可用用户态 OverlayFS + Semisolates 追踪快速跑通端到端正确性，随后下沉 `hotswitch` 压低切换至亚毫秒级）与 `DeltaCR` 热模板池；在 NPD/MCP 网关层实现 seccomp-BPF 路径依赖追踪与 Class 2 `tas_barrier` 拦截器。
- **协调器与形式化验证**：用 Rust 编写轻量 `TAS Coordinator`（单核微秒级元数据路由），管理逻辑事务树与六态状态机；同步编写 300 行量级的 **Alloy / TLA+ 形式化模型**（对标 [[hS-OSDI26]]），对「原子双态可见性」「无状态撕裂」「无外部副作用泄漏」三条核心安全性质做有界模型检验。

### Phase 2：代价驱动联合推测调度器与二维局部性重排（第 7–10 周）

- 实现在线闭环 Roofline 监控器与推测准入控制器，实时追踪 GPU TPOT、HBM 水位与沙箱模板池命中率，动态调节推测深度 $k_{\text{spec}}$ 与抢占优先级；
- 接入三类推测器（测试通过率二值预测、局部 Motif/2-gram 转移预测、MCTS 临时树 UCB 模拟）；
- 实现 `2D-Locality TAS Grouping` 调度器与双通道异步预取（HiCache → HBM 与 CRIU `lazy-pages` → 热模板并行预热）。

### Phase 3：全栈评测、严格消融与敏感性分析（第 11–14 周）

- **强对比基线矩阵（6 组）**：
  1. `Vanilla`（[[SGLang]] 默认 LRU + 标准容器重放/快照）；
  2. `Glue-Baseline`（**核心靶子**：[[SGLang]] HiCache + [[DeltaBox-ATC26]] 独立运行，无跨层协调与联合推测）；
  3. `Spec-Inference-Only`（[[Zhong-SpecToT-OSDI26|SPEX]] 风格树级推理推测 + 顺序沙箱执行）；
  4. `Spec-OS-Only`（[[hS-OSDI26|hS]] 风格子进程推测重排 + 标准推理）；
  5. `TAS (Full)` 及逐层消融：`+Coupled-GC`（仅共死共活缓存）、`+2D-Locality`（叠加二维重排）、`+Joint-Spec`（叠加闭环联合推测）；
  6. `Oracle`（上帝视角完美预测与驱逐上界）。
- **核心评测指标**：
  - **端到端性能**：单任务完成时间（P50 / P95 / P99）、多并发任务 Goodput（给定端到端延迟 SLO 下的吞吐）；
  - **跨层效率诊断**：不对称存活率（Asymmetric Miss Rate）、幽灵 KV 节省的额外 Prefill Token 与 PCIe 写回字节数、误推测浪费算力占比（Mis-speculation Waste %）、沙箱与协调器常驻税占比；
  - **正确性与任务质量**：文件系统树逐字节校验和等价性（对标 [[Lamprou-Semisolates-OSDI26]]）、SWE-bench Verified pass@1、OSWorld 成功率与 WES+（对标 [[OSWorld-Human-MLSys26]]），证明加速不以牺牲任务正确性为代价。

---

## 6. OSDI / SOSP 审稿人潜在攻击点与硬核防线（Threats to Validity & Q&A）

### Q1：「这本质上是不是 SGLang + DeltaBox / OverlayFS 的工程胶水？」

- **攻击点**：审稿人最容易质疑跨层系统只是把两个已有 SOTA 工具通过 RPC 粘在一起，缺乏独立的操作系统研究贡献。
- **硬核防线**：
  1. **把胶水设为第一强基线并正面击穿**：评测中专门构造 `Glue-Baseline (SGLang HiCache + DeltaBox)`，用真机数据量化胶水方案在高并发/多分支下的两大硬伤——**不对称存活（$p_K \cdot p_S$ 乘性退化）**与**幽灵 KV 污染 HiCache**，证明仅拼装无法解决状态生命周期耦合问题；
  2. **OS 级抽象与形式化安全保证**：TAS 定义了跨异构存储器（GPU HBM + Host DRAM + OS 沙箱）的事务状态机、`epoch` 原子可见性协议与 `tas_*` 原语集，并用 Alloy/TLA+ 形式化证明无跨层状态撕裂与外部透明性；
  3. **不可单侧表达的协同机制**：耦合价值函数 $U_{\text{joint}}$、Partial Prefix Commit 以及 `(KV Prefix × Sandbox Layer)` 二维执行序重排，在任何单侧系统上都缺乏必要信息而无法实现。

### Q2：「真实 Agent 充斥着非幂等外部工具调用（写 DB、发 HTTP、调第三方 API），推测与回滚岂不是在真实场景失效？」

- **攻击点**：如果大量步骤不可回滚，推测执行就会被 barrier 频繁打断，甚至引发外部数据污染。
- **硬核防线**：
  1. **实证拆解而非拍脑袋假设**：Phase 0 先在 SWE-bench、OSWorld、Tau2-bench 上精确统计 Class 0/1/2 占比，展示编码与桌面 Agent 的主要耗时集中在本地编译/测试/文件操作/只读检索（均属 Class 0/1），而外部只读检索还可与 [[Cortex-NSDI26]] / [[AgentMesh-ATC26]] 的边界缓存正交叠加；
  2. **非清空式语义屏障**：遇到 Class 2 外部写入时，TAS 仅通过 `tas_barrier` 在代理层挂起该写入动作的发布，而不像 [[hS-OSDI26]] 那样作废整条推测链，允许无数据依赖的本地前瞻继续推进；
  3. **严格界定正确性承诺**：明确不宣称回滚物理世界副作用，而是借由 `tas_barrier` + 独立网络命名空间严格保证 **Failure Transparency**——未提交的推测事务在构造上绝无可能向外发送 Class 2 副作用。

### Q3：「推测误判会不会在集群高负载时争抢 GPU/CPU，导致主路径尾部延迟（P99 TPOT）失控？」

- **攻击点**：[[Zhong-SpecToT-OSDI26|SPEX]] 已在静态预算下暴露出最高 15% 的 TPOT 上升，[[hS-OSDI26]] 也在过宽推测窗口下出现 33% 性能倒退。
- **硬核防线**：
  1. **绝对可抢占的弹性分级**：所有 `SPECULATING` 事务的 GPU 推理批与 CPU 沙箱进程均被标记为严格低于 `ACTIVE`（Primary）的抢占优先级（呼应 [[Sereno-OSDI26]] 的让路范式），保证主路径绝不被推测阻塞；
  2. **在线闭环回退至零推测**：闭环控制器按实测 TPOT 与 HBM 水位动态调节 $k_{\text{spec}}$；当系统进入高并发 compute-bound 时，$k_{\text{spec}}$ 自动收敛至 0，系统零开销退化为纯「共死共活事务缓存 + 二维局部性重排」，实验需显式汇报满载区间的 P99 TPOT 劣化上界（目标控制在 **<3%–5%**）。

### Q4：「只在 1–2 台 8×H20 上评测，这套设计如何外推到大规模分布式集群与多租户安全边界？」

- **攻击点**：OSDI/SOSP 审稿人常质疑单机/小集群原型的分布式扩展性与多租户隔离强度。
- **硬核防线**：
  1. **单机真机的代表性与亲和性依据**：1–2 台 8×H20 已具备承载 70B 稠密与 200B+ MoE 生产级模型的完整显存与 NVLink 拓扑；且 [[Agentix-NSDI26]] 已实证同一 Agent 程序内的前缀命中率 **>90%** 而跨实例骤降，因此**同一搜索树/会话的分支天然应亲和在同一推理节点内调度**，单机/双机正是高频分叉回滚的最热执行域；
  2. **清晰的分布式演进路径**：`TAS Coordinator` 维护的逻辑事务树与 `epoch` 版本协议天然同构于 [[LibDSE-OSDI26]] 的无状态协调者，跨节点部署时只需将 `kv_ref` 泛化为 RDMA 共享 KV 池句柄（如 [[Axon-ATC26]] / [[Strata-OSDI26]]）并将 `world_ref` 映射至远端快照池（如 [[Joseph-ATC26]]）；
  3. **隔离与回滚边界解耦（诚实声明信任模型）**：遵循 [[Holmes-ProcessSnapshot-OSDI26|Spice]]「用 VM 做安全隔离、用更细粒度做快照边界」与 [[DeltaBox-ATC26]] 的原则——同租户同一任务的多个探索分支共享 Guest 内核以换取毫秒级回滚，跨租户仍维持独立 MicroVM / 机密 Realm 隔离，不混淆「同任务探索事务」与「跨租户对抗性防逃逸」。

---

## 7. 投稿定位与系列研究衔接

| 目标会议 | 定位与叙事重心 |
|---|---|
| **OSDI / SOSP（首选冲刺）** | 突出 **OS 级新抽象（TAS）**、**跨异构存储器（GPU KV × OS 沙箱）的事务一致性与形式化验证**，以及**代价闭环联合推测 + 二维局部性调度**的端到端真机实证（直接呼应 [[OSDI-2026]] 的 [[Zhong-SpecToT-OSDI26]]、[[hS-OSDI26]]、[[LibDSE-OSDI26]]、[[Lamprou-Semisolates-OSDI26]]、[[Holmes-ProcessSnapshot-OSDI26]] 与 [[Arca-OSDI26]] 六篇脉络） |
| **USENIX ATC / EuroSys（强备选）** | 若 Phase 0 表明核心收益更偏向工程系统落地（如共死共活缓存 + 二维局部性重排主导），可快速切入 ATC/EuroSys 范式，对标 [[DeltaBox-ATC26]]、[[MotifAgent-ATC26]] 与 [[AgentMesh-ATC26]] |

**与团队其他研究线的协同**：本提案与短平快稳发线 [[Harness-Free-Agent-KV-Lifecycle]] 形成天然的上下游复利——前者在 3–4 个月内先沉淀 [[SGLang]] `RadixCache`/`HiCache` 的低侵入改造与真实跨 Harness 多轮轨迹资产，本提案直接在其引擎底座上叠加沙箱事务化、语义屏障与二维局部性调度，并在 6–9 个月周期内整合 [[Small-Lab-AI-Infra-Research-2026]] 中的方向 5A 与 5B，冲击 OSDI / SOSP 顶会。

---

## 相关页面

- **全景规划与姊妹提案**：[[Small-Lab-AI-Infra-Research-2026]]、[[Harness-Free-Agent-KV-Lifecycle]]、[[Agent-Infra-Survey]]
- **核心概念底座**：[[Speculative-Execution]]、[[Snapshot-Restore]]、[[KV-Cache]]、[[Prefix-Caching]]、[[AI-Agent-Systems]]
- **直接对话的核心论文**：[[DeltaBox-ATC26]]、[[Zhong-SpecToT-OSDI26]]、[[hS-OSDI26]]、[[LibDSE-OSDI26]]、[[Lamprou-Semisolates-OSDI26]]、[[Holmes-ProcessSnapshot-OSDI26]]、[[Arca-OSDI26]]、[[LocalityAware-BeamScheduling-MLSys26]]、[[MotifAgent-ATC26]]、[[Agentix-NSDI26]]、[[FlashAgents-MLSys26]]、[[AgentMesh-ATC26]]、[[OSWorld-Human-MLSys26]]、[[Murakkab-OSDI26]]
