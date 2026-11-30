---
type: paper
title: DeltaBox：面向有状态 AI 智能体的毫秒级沙箱检查点与回滚
full_title: "DeltaBox: Millisecond-Scale Sandbox Checkpoint and Rollback for Stateful AI Agents"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857015.pdf]]"
source_md: "[[3828523.3857015.md]]"
tags: [ai-agent, sandbox, checkpoint-restore, overlayfs, os]
updated: 2026-11-29
---

# DeltaBox：面向有状态 AI 智能体的毫秒级沙箱检查点与回滚

> **原题**：DeltaBox: Millisecond-Scale Sandbox Checkpoint and Rollback for Stateful AI Agents

## 核心问题与洞察

LLM 驱动的有状态 AI 智能体（如代码修复、Web/App 导航）在测试时计算扩展（Test-Time Compute，如 MCTS、LATS、SWE-Search、Best-of-N）与强化学习后训练（如 GRPO、Tree-GRPO 的多路 Rollout 扇出）中，需要高频对执行沙箱进行检查点保存（Checkpoint）与回滚/分叉（Restore/Fork）。与早期纯文本任务不同，代码等智能体通过 `rm`、`pip install`、`sed` 等操作直接修改操作系统持久态，且在 MCTS 回溯与树形 RL 中，**检查点保存与恢复操作都直接位于关键路径上**。

现有方案在应对高频状态探索时存在三重瓶颈（§1–§2.3，表 1）：
1. **文件系统 C/R 粒度粗、破坏性强**：目录拷贝（`copytree`）、Docker commit 或块设备快照随目录/层大小线性膨胀；原生 Linux `overlayfs` 虽接近写时复制（CoW）模型，但层栈在挂载时静态固定，运行期调整必须 `umount`/`mount`，会破坏已打开文件描述符与工作目录并冲刷 dentry/inode 缓存，且普通 copy-up 会因小修改复制整个文件。
2. **进程状态全量转储与重建开销高**：现有系统沿用面向 Serverless 冷启动的思路，在检查点时暂停并全量序列化/增量转储 VM 或进程状态（如 E2B 约 4 s/GiB，实测检查点 1072.0 ms；CubeSandbox 检查点 839.8 ms），恢复时需重启/唤醒整个 VM 并等待 guest 代理就绪（424.7–643.9 ms），而仅靠日志重放（`replay+cp`）恢复需 14.2 s。
3. **文件系统与进程内存解耦导致状态不一致**：沙箱状态包含持久的文件系统视图与易失的进程执行上下文（打开的 FD、`mmap`、Python 导入缓存等），单独回滚其中一维会导致内存认知与磁盘状态撕裂，需要面向 `(filesystem, process)` 二元组的原子耦合管理。

**核心洞察**（§2.4，图 2）：在 SWE-Search 的 MCTS 轨迹中，相邻检查点之间仅发生极少变化——每步进程内存增量均值仅占总状态的 12.2%，文件系统增量均值仅占约 0.005%。因此，智能体沙箱不应每次全量复制或重建状态，而应引入操作系统级抽象 **DeltaState**，仅捕获并恢复相邻检查点之间的状态增量。

## 核心设计

DeltaBox 构建在 Firecracker microVM 之上（也可迁移至 Kata Containers 等环境），由负责文件系统的内核模块 `DeltaFS`（约 1.8K LOC C，基于 Linux 6.8 `overlayfs`）、负责进程状态的用户态框架 `DeltaCR`（约 3.8K LOC Python + 约 330 LOC `fork_n` 模块），以及双层 `StateManager` 协调器组成（§3.1，图 3）。在分支隔离模型上（§3.3），DeltaBox 将同一任务的多个搜索分支或 Rollout 隔离在单个 VM 内的进程与私有 `overlay` 上层（upper layer）粒度，共享 guest 内核、只读基础层与网络代理。

### 1. DeltaFS：支持运行期动态切换层的 Overlay 文件系统（§4.1，图 4）

- **原地热切换接口（`hotswitch` `ioctl`）**：消除原生 `overlayfs` 挂载期固定层栈的限制。检查点时若当前可写 upper 变脏，将其冻结为只读 lower 层并在上方插入新可写 upper；回滚时直接将 lower 链重置为目标检查点对应的层链并挂载新可写 upper。切换本身为元数据操作，时间复杂度 $O(1)$（0.19 ms，表 3），无需卸载文件系统或关闭已打开 FD。
- **引用计数与惰性重绑定**：淘汰的旧层栈通过引用计数与 RCU 宽限期安全回收。每个 inode 缓存解析时的全局代数 `checkpoint_gen`；访问文件时若代数匹配则走无锁快路径，不匹配时在 per-inode 互斥锁保护下重新解析——读操作刷新只读引用，写操作通过 copy-up 脱离旧底层并重定向至新 upper。若文件仅存在于被丢弃分支的 upper 中，旧 FD 回退至匿名底层副本，不会令已删除路径在目标分支复活。
- **基于 XFS Reflink 的块级 CoW**：配合开启 `reflink` 的 XFS，使 `overlayfs` copy-up 仅引用克隆未修改 extent，实际写入仅按 4 KiB 块级粒度分配，消除文件大小成比例的写放大（图 9a–b）。

### 2. DeltaCR：热模板 Fork 与 CRIU 混合的增量进程 C/R（§4.2，图 5）

- **推理掩蔽检查点与双路径恢复**（§4.2.1）：在智能体完成动作并回到单线程静默控制点时，`DeltaCR` 令工作进程立即 `fork()` 一个 `SIGSTOP` 冻结的进程模板 `template_k` 放入模板池，同时在后台异步触发基于 `soft-dirty` 的增量 CRIU 转储。两者均并发隐藏在等待 LLM 推理响应的 I/O 窗口内（智能体感知阻塞为 0 ms，表 3）。恢复时，若命中驻留模板池的 `template_k`，则杀死当前进程、切换 `DeltaFS` 后直接 `fork()` 模板并以 `SIGCONT` 恢复执行（均值 1.86 ms）；若模板已被逐出（或存在多线程/子进程树），则透明回退至基于 `userfaultfd` 的 CRIU `lazy-pages` 按需缺页恢复（均值 9.29 ms）。
- **面向 RL 扇出的批量原语 `fork_n`**（§4.2.1）：针对链式或树形 RL Rollout 扇出，单次唤醒冻结模板批量 `fork` 出 $N$ 个子进程并重新挂起，省去 $N-1$ 次唤醒/挂起往返；同时为每个子进程预创建共享冻结只读层、独占私有 upper 层的独立 `overlay` 挂载点。
- **深度搜索下的内存有界化**（§4.2.2，图 6）：不加限制时模板池常驻内存会在 28 个检查点内膨胀 4.7 倍。DeltaBox 结合三项机制控制开销：(1) **只读动作轻量跳过**：通过基于白名单的规则分类器识别 `cat`、`grep`、无 `-i` 的 `sed` 等纯读操作（占典型轨迹 77% 的检查点），跳过模板 `fork` 与 CRIU 转储仅写元数据标记，回滚时重放至最近完整祖先；(2) **有界 LRU 模板池**：限制常驻模板数 $N_{\text{tpl}}$，逐出后依赖磁盘/page cache 中的 CRIU 镜像兜底；(3) **可达性感知垃圾回收**：维护与搜索树同构的节点索引，异步清理不可达叶子或子树，且确保不破坏任何可达节点所依赖的 CRIU `--prev-images-dir` 增量链。此外提供默认关闭的 `async-warm` 选项（通过 `/proc/[pid]/mem` 后台预触发 CoW 缺页，但会破坏内存共享导致 5 倍以上内存膨胀）。
- **网络代理守护进程（NPD）**（§4.2.3）：将 LLM SDK、持久 HTTP 连接池及后台网络线程剥离至沙箱内独立进程，智能体仅通过共享目录中的原子 FIFO 令牌（不超过 `PIPE_BUF`）收发请求。由此冻结模板内部不含半开 socket 或死锁风险，且检查点期间进行中的 LLM 请求可在代理内持续推进。

### 3. StateManager 耦合协议与测试隔离（§4.3）

- **静默一致与失败原子性**：宿主机侧 `Sandbox Controller` 维护搜索树镜像索引，Guest 侧 `Guest Daemon` 在控制 FIFO 的单线程静默边界协调 `DeltaFS` 层切换与 `DeltaCR` 状态捕获/恢复。检查点仅在最后注册步骤才对恢复可见，崩溃不会留下半成品；恢复时需待文件系统切换与进程恢复均完成后才下发下一条指令。
- **评估期测试隔离**：针对 MCTS 节点评估阶段运行单元测试产生 `__pycache__`、`pytest` 缓存等污染的问题，DeltaBox 直接将毫秒级耦合 C/R 作为事务括号——测试前做一次检查点、收集结果后立即回滚，从而在不销毁有状态进程的前提下保持环境纯净。

## 关键证据

实验在 4 路 96 核服务器（NVMe SSD）及 4 卡 96 GB GPU 节点（运行 Qwen3-Coder-30B 与 Qwen2.5-7B LoRA）上完成，微虚机配置为 4 vCPU、8 GB RAM 与 XFS 根文件系统（§6.1）：

- **MCTS 单次事件 C/R 延迟**（§6.2.1，表 2，表 3）：在 SWE-bench Verified 四类工作负载（Django、SymPy、Scientific、Tools/Small repos，30 轮深度达 15 的轨迹）下：
  - DeltaBox 检查点平均耗时 10.83 ms（异步增量 CRIU 隐藏于推理延迟下，**智能体感知阻塞 0 ms**），而 `replay+cp`、`FC-Diff+dm`、`CRIU+cp`、`CubeSandbox` 与 `E2B (diff)` 分别为 313.2 ms、647.9 ms、567.6 ms、839.8 ms 与 1072 ms。
  - DeltaBox 快路径恢复事件加权均值 **1.86 ms**（1.46–2.23 ms，其中 `DeltaFS` 切换 0.19 ms 与 `fork` 1.34 ms 重叠执行），CRIU `lazy-pages` 慢路径恢复 **9.29 ms**。相比之下，E2B（424.7 ms，约慢 230 倍）、CubeSandbox（643.9 ms，约慢 350 倍）、FC-Diff+dm（2568 ms，约慢 1400 倍）与 `replay+cp`（14221 ms，约慢 7600 倍）慢两个数量级以上。
- **MCTS 端到端轨迹时间**（§6.2.1，图 7）：回放 12 条 Qwen3-Coder-30B 轨迹，DeltaBox 总耗时仅为纯 LLM+动作耗时基准的 1.01–1.02 倍（状态管理开销降至 1–2%），而 E2B 达 1.64–1.86 倍（C/R 占 41.5%），CubeSandbox 达 1.74–2.04 倍（C/R 占 46.3%）。
- **RL Rollout 扇出吞吐与 GPU 利用率**（§6.2.2，图 8）：
  - `fork_n` 在 $N \le 64$ 时单子进程生成耗时 0.55–5.1 ms；从 64 MiB 内存源进程端到端扇出并校验读取的耗时比 CubeSandbox 和 E2B 快 **10.4–24.7 倍**。
  - 在 $N \in \{16, 64\}$ 的同步 RL 训练（vLLM 生成 + Qwen2.5-7B 训练）中，DeltaBox 维持 95–97% 的同步 GPU 利用率，对比 CubeSandbox（47–57%）与 E2B（66–67%）显著提升；在异步 RL 中，$N=64$ 时策略陈旧度 $S$ 降至 0.81（满足 $S < 1$ 目标），而 CubeSandbox（2.71）与 E2B（1.58）均未达标。
- **写放大与正确性**（§6.3.2–§6.3.3，图 9）：开启 XFS+reflink 后，4 KiB 覆写的 copy-up 物理 I/O 不再随文件大小线性增长；真实 SWE-Search 编辑在 1–8 KiB 文件上物理 I/O 从 136 KiB 降至 27 KiB，在 128–256 KiB 文件上从 320.5 KiB 降至 174 KiB。61 项 `DeltaFS` 集成测试全部通过，层链支持至 `overlayfs` 的 500 层上限。

## 隐含假设与批判性分析

1. **进程单线程静默假设与多线程退化**：热模板快路径要求工作进程在控制点收敛为单线程，若智能体在检查点边界保留存活线程或子进程（如部分多进程工具链），DeltaBox 必须放弃模板快路径而回退至 CRIU 全进程树恢复，延迟由约 1.86 ms 退化至约 9.29 ms 乃至更高（随增量链增长，图 9d）。
2. **LLM 推理窗口掩蔽的前提**：检查点延迟“零感知”依赖单次 LLM 调用时间远大于 10.83 ms 的 `fork` 与异步 CRIU 转储窗口。若后续推理速度极大加快（如极小模型或推测解码下的超短动作）或测试隔离等**无推理间隔的纯本地连续检查点**，异步 CRIU 转储尾延迟仍可能暴露或累积。
3. **外部世界与跨 VM 强隔离的边界**：DeltaBox 仅回滚单微虚机内的进程与受管文件系统状态（§3.3），对远程数据库写入等非幂等外部副作用无能为力；同时，同一任务的所有搜索分支共享同一 guest 内核，若不可信代码触发内核级污染或逃逸，跨分支隔离强度低于 E2B/CubeSandbox 的每分支独立微虚机。
4. **`overlayfs` 层深度与只读分类器启发式局限**：`DeltaFS` 路径查找延迟随活跃层深度增长且受限于 `overlayfs` 500 层上限（§4.1，图 9c，§6.3.3），超深搜索或高频脏写仍需异步层合并支持；轻量跳过策略依赖基于规则的命令白名单解析，复杂 shell 脚本或自定义二进制的误判保守回退会削弱其内存节流收益。

## 关联脉络

- **直接对比基准**：[[E2B]]、[[CubeSandbox]]（基于 reflink + soft-dirty 的 VM 级快照）、[[Firecracker]]、[[DSec]]（DeepSeek 大规模智能体训练沙箱，仅创建期组合 overlayfs 层而无运行期回滚）、[[ZeroBoot]]（KVM 级 CoW VM 分叉）。
- **底层机制与相关探索**：[[OverlayFS]]（运行期 `hotswitch` 扩展基础）、[[CRIU]]（增量转储与 `userfaultfd` lazy-pages 兜底）、[[XFS-Reflink]]（块级 CoW 消除写放大）、[[BranchFS]]（面向智能体探索的 FUSE 文件系统分支原语）、[[Crab]]（基于 eBPF 的语义感知检查点粒度控制，与 DeltaBox 机制优化互补）。
- **上层工作负载与框架**：[[SWE-bench]] / [[SWE-Search]]、[[SWE-agent]]、[[OpenHands]]、[[LangGraph]]、[[vLLM]]（RL 生成引擎）、[[verl]] / [[OpenRLHF]]。
