---
type: paper
title: "BC-EH：基于边界闭包的 Linux SCSI 错误处理机制"
full_title: "Breaking Host-Wide Blocking: Boundary-Closure SCSI Error Handling"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857113.pdf]]"
source_md: "[[3828523.3857113.md]]"
tags: [scsi, error-handling, linux-kernel, storage, fault-isolation, jbod]
updated: 2026-11-29
---

# BC-EH：基于边界闭包的 Linux SCSI 错误处理机制

> **原题**：Breaking Host-Wide Blocking: Boundary-Closure SCSI Error Handling

## 核心问题与洞察

Linux SCSI 子系统采用三层架构（上层驱动、SCSI mid-layer 中间层与底层设备驱动 LLDD），设备按 `<H,C,T,L>`（Host → Channel → Target → LUN）嵌套层级组织（§2.1，图 1）。当命令超时（默认 30 s，表 1）或发生特定故障并进入主流程驱动的错误处理（SCSI EH）时，现有机制存在两大根本局限（§1，§2.2–§2.3）：

1. **主机级全局阻塞（Host-granularity recovery）**：一旦某个设备触发 EH，整个 `Scsi_Host` 即被标记为处于恢复状态并挂起全部后续 I/O，同一主机下完全健康的兄弟设备也被迫卷入阻塞。该设计源于早期并行 SCSI 时代的总线仲裁限制，但在现代串行点对点与交换式互联（如 SAS、iSCSI）及云原生有界响应时间需求下已不再适用（§1）。
2. **僵化的逐级修复与重试升级链（Rigid repair-and-retry escalation chain）**：SCSI EH 沿 `device (LUN) → target → bus (channel) → host` 固定链条依次尝试复位、`TEST UNIT READY`（TUR）验证（默认超时 10 s）及可选 settle 延迟（bus/host reset 各 10 s，表 1；TUR 超时还会进入 TTH 子路径再做逐级清理，图 2）。即便故障作用域早已局限或必须由更高层解决，仍需累积低层复位、超时与等待延迟（图 3）。
3. **局部安全下线的 DMA 收敛约束（§2.3.2，图 4）**：仅知故障局限于某个子设备并不足以直接执行软件下线（offline），因为尚未收敛的硬件 DMA 活动与控制器状态可能在软件资源释放后异步完成并访问失效内存。为此，传统路径常被迫升级至 `host reset`（或传输层 session/connection/link 级复位）以换取硬件静默。

作者在典型超时主导场景中测得，传统 SCSI EH 故障解决耗时达 10.74 s 至 52.72 s（表 7）；在 Kafka JBOD 部署中，单盘故障不仅阻塞同主机健康兄弟磁盘约 41 s，还将上层失效检测延迟拉长至约 72–76 s（§1，§4.4）。

**核心洞察**：现实存储故障往往具有明确拓扑局部性（限定在单个 LUN、Target 或 Channel 内）。若将**故障边界推断（Boundary Inference）**与**恢复执行（Recovery Execution）**彻底解耦——在进入 EH 后借助运行时**前向进度丢失（Forward Progress Loss, FPL）**证据与 SCSI 拓扑自底向上收敛出最小必要恢复边界，并将阻塞、排空、复位、验证与基于 LLDD 显式确认的安全下线封闭在该边界内部（Boundary Closure）——即可避免无谓的跨设备阻塞与逐级升级延迟（§1，§3.1）。

---

## 核心设计

**BC-EH**（Boundary-Closure SCSI Error Handling）实现于 Linux 6.18 SCSI mid-layer，核心增量约 2,600 LOC（主要位于 `scsi_error.c` 及相关头文件），通过 `Scsi_Host` 中的 `eh_mode` 字段启用，且无需修改既有 LLDD 的 `eh_*_handler` 复位回调实现（§3.1，§3.5）。系统由五个协同部分构成（图 5）：

### 1. 基于前向进度丢失（FPL）的拓扑边界推断（§3.2，图 6，算法 1）

- **FPL 判定谓词**：当设备 `sdev`（`scsi_device`）满足以下三个条件时，判定其失去前向进度：
  $$\text{inflight}(sdev) > 0 \;\land\; (\text{queue\_full}(sdev) \lor \text{recent\_io\_arrival}(sdev)) \;\land\; (\text{now} - \text{active\_epoch\_last\_complete}(sdev) > T(sdev))$$
  其中 `recent_io_arrival` 采用 200 ms 窗口，仅在存在在途 I/O 且持续有请求活跃时生效，避免将天然空闲期误判为故障停滞；`active_epoch_last_complete` 在 idle-to-busy 转换时重置基线，防止前期空闲间隔污染判断。
- **EWMA 动态检测窗口 $T(sdev)$（算法 1）**：每 $N=16$ 次成功完成采样一次完成间隔（取 2 的幂以在完成路径用位运算替代取模，§3.5），在达到最小成熟阈值 $M=8$ 后，按平滑因子 $\alpha = 1/8$、$\beta = 1/4$ 与系数 $k = 4$ 维持均值与偏差估计，输出 $T(sdev) = mean + k \cdot dev$。当 EWMA 尚不成熟时，回退至 LLDD/Host 提供的稳定设备窗口或保守默认值。
- **自底向上边界聚合**：父级节点只要有任意活跃子设备保持前向进度即视为健康；空闲子设备不提供反证；仅当同一父节点下所有活跃子设备均触发 FPL 时，才推断故障已波及该父级边界，从而直接跳过本就无效的低层复位与 TUR 链。

### 2. 渐进式边界收敛与统一恢复状态机（§3.3.1–§3.3.2，表 3，图 7）

- **四状态统一抽象**：为支持跨层级（`Scsi_Host`、`scsi_channel`、`scsi_target`、`scsi_device`）的统一生命周期管理，BC-EH 在 `Scsi_Host` 与 `scsi_target` 之间显式引入 `scsi_channel` 对象（§3.5），并定义四状态机：`NORMAL` → `QUIESCE`（纳入候选恢复域，阻塞新 I/O 并排空在途请求）→ `SCHEDULED`（所有活跃子设备已排空收敛，可下发恢复动作）→ `RUNNING`（执行复位与 TUR 验证）。
- **Checkpoint 与 Reset 协作**：进入 EH 后，异常命令留在各 `sdev` 的本地错误队列 `dev_eh_cmd_q` 中，仅冻结异常 `sdev` 本身。排空就绪后由 `eh_checkpoint` worker 核查同级兄弟设备 FPL：若兄弟仍在推进，则收敛于局部边界；否则逐级增量扩大候选域（仅冻结新纳入的实体，若子设备尚有在途 I/O 则异步延后重调度，不阻塞 worker 队列）。进入 `SCHEDULED` 后由 `eh_process` worker 串行调用 LLDD 复位回调，并对受影响设备并发执行 TUR 验证，恢复正常节点并仅下线持续失败对象。

### 3. EH 工作序列控制与驱动能力感知（§3.3.3–§3.3.4，表 4，图 8）

- **多阶段序列控制（`eh_work_sequence`）**：为防止并发到达的新故障干扰正在收敛的边界或触发冗余复位，每个 `Scsi_Host` 维护 `INIT`、`CHECKPOINT`、`RESET`、`DONE` 四阶段状态控制对象，记录锚点设备与合并资格，使新故障可安全合并入当前序列、进入挂起队列或启动新序列（§3.3.3，图 8）。
- **异构 LLDD 回调适配**：真实 LLDD 回调覆盖存在显著差异（表 4：`mpt3sas` 缺少 `Timeout`/`Bus`；`megaraid_sas` 缺少 `Dev`/`Bus`；`iscsi_tcp` 缺少 `Bus`/`Host`；仅 `scsi_debug` 完整实现全部级别）。BC-EH 在收敛边界内选取 LLDD 暴露的最低代价可执行复位；若该层回调缺失且不支持直接下线，先保守尝试更低级别可用复位，仍失败再重入 checkpoint 收敛至更高边界（§3.3.4）。

### 4. LLDD 辅助的安全直接下线与元数据开销（§3.4–§3.5）

- **安全终止接口契约**：BC-EH 在 `scsi_host_template` 中定义安全终止接口。当需要在局部边界直接下线故障设备时，mid-layer 通过该接口请求 LLDD 执行硬件/传输层特定的终止动作（如写寄存器或下发终止命令）以保证 DMA 与控制器状态收敛；只有在收到 LLDD 显式确认后，BC-EH 才在不升级至 host reset 的前提下完成局部 offline。作者在扩展版 `scsi_debug`（约 580 LOC）中实现了可运行参考路径以验证控制流与语义（§3.4，§4.1）。
- **内存足迹**：各层新增局部状态分别约为 `Scsi_Host` 160 B、`scsi_channel` 88 B、`scsi_target` 72 B、`scsi_device` 384 B。在 1 host、1 channel、128 target、128 device 的 x86_64 原型上，静态稳态元数据共增加 57.2 KiB（传统 SCSI EH 为每主机 96 B 的 $O(1)$ 开销），128 设备并发故障时临时恢复上下文低于 15 KiB（§3.5）。

---

## 关键证据

作者在 Supermicro x86_64 服务器（Intel Xeon Silver 4314、64 GB RAM、Linux 6.18）上评估了 `scsi_debug`（扩展约 580 LOC）、VFIO 直通的 `mpt3sas`（Broadcom 9500-16i + KIOXIA SAS SSD）与 `megaraid_sas`（Broadcom MegaRAID 9560-16i）、`iscsi_tcp`（open-iscsi + LIO）以及三节点 Kafka 4.2.0 KRaft JBOD 集群（§4.1，表 5），围绕 P1–P9 九类故障模型（表 2、表 6）对比传统 SCSI EH：

| 评估维度 | 实验设置与故障场景 | 核心结果 | 来源 |
|---|---|---|---|
| **故障边界收敛与长路径延迟（`scsi_debug`）** | 2×2×2 拓扑（Topology B，含健康兄弟）与无兄弟拓扑（Topology A），`fio` 持续压测 | P1（瞬态单 LUN）从约 1.10 s 降至 **68.9 ms**；P2（持久单 LUN 多级验证超时）从约 40 s 降至 **约 10–11 s**；P5（同 Target 两 LUN 验证超时）从 20.45 s 降至 **约 1.1 s**；短路径（P3/P4/P6/P7）引入约 **1.1 s** 收敛开销 | §4.2.1, 图 10 |
| **多故障连续车队效应（Sequence Convoy）** | 单主机下 8 个独立不可合并 `sdev` 本地故障连续触发（READ/WRITE + TUR 超时） | 总恢复耗时从 SCSI EH 的 327.66 s 降至 **81.93 s**（**4.0×** 加速），避免 8 次四级全链序列化等待 | §4.2.2, 图 11 |
| **稳态热路径与遍历开销** | 裸金属 `SDEBUG_DELAY=0`，40 组配置（1–16 活跃 `sdev`，randread/write，4–256 KiB）各重复 5 次 | 相对 SCSI EH 有符号均值差仅 **+0.04%**（95% CI `[-0.33%, +0.40%]`），绝对均值差 0.81%；检查点遍历每节点仅 **2–5 ns** | §4.2.3, 图 12 |
| **生产级 LLDD 故障恢复时间 $T_{eh}$** | 4 KiB 持续随机读，故障盘与健康兄弟盘共享恢复域（驱动侧注入故障与安全终止响应） | `mpt3sas/P2` 从 52.72 s 降至 **11.32 s**；`mpt3sas/P5` 从 10.74 s 降至 **1.09 s**（**9.9×** 加速）；`megaraid_sas/P2` 从 30.70 s 降至 **11.32 s**；健康兄弟盘吞吐几乎无掉底中断 | §4.3, 表 7, 图 13 |
| **短路径 LLDD 对比** | `mpt3sas/P3`、`megaraid_sas/P3`、`iscsi_tcp/P1` | SCSI EH 仅需 5.31–9.82 ms，BC-EH 因边界收敛耗时 **1.08–1.24 s**（且无兄弟盘受损） | §4.3, 表 7, 图 13 |
| **Kafka 4.2.0 JBOD 端到端影响** | 3 节点 KRaft，每节点 3 块 `scsi_debug` 盘同属一个 `Scsi_Host`，48 分区 3 副本、`acks=all`、600 rps 同步写 | P2 持久单盘故障下，EH 活跃窗口从 **约 41 s** 缩短至 **11 s**（**3.7×**），`log.dir` 失效感知从 **约 72–76 s** 提前至 **42–43 s**；P5 可恢复停顿下 EH 窗口从 **约 25 s** 缩至 **17 s**，健康 `log.dir` 不再遭整机阻塞 | §4.4, 图 9, 图 14 |

---

## 隐含假设与批判性分析

1. **生产硬件固件级安全下线仍属接口验证而非硬件实装（§3.4，§4.1，§4.2.1）**：LLDD 辅助安全终止仅在 `scsi_debug` 上实现了真实控制流；针对 `mpt3sas`、`megaraid_sas` 与 `iscsi_tcp` 的局部下线评估依赖驱动侧模拟注入 DMA 静默状态与确认返回。真实 HBA/RAID 控制器固件能否普遍在不执行整卡复位的前提下保证细粒度安全 DMA 终止，仍需硬件厂商落地支持。
2. **短路径故障下的约 1.1 s 固定收敛税（§4.2.1，§4.3）**：当故障无需等待 TUR 超时且原 SCSI EH 可在数毫秒内完成（如 `mpt3sas/P3` 的 6.93 ms、`iscsi_tcp/P1` 的 5.31 ms）时，BC-EH 仍需等待状态排空与活跃兄弟 FPL 观测，使恢复延迟增至 1.08–1.24 s，构成“保护健康兄弟、消除长尾阻塞”与“瞬时小故障快速复位”之间的权衡。
3. **局部性推断依赖活跃兄弟设备流量（§3.2，§3.3.2）**：FPL 只能由“有在途 I/O 或持续新到请求”的活跃兄弟设备提供反证；若同主机下其余磁盘恰好处于空闲状态，BC-EH 将缺乏局部性证据而偏保守扩界（若整机仅异常盘活跃，则会直接收敛而不额外扩及无关活跃设备）。
4. **参数固定与适用驱动模型受限（§2.2，§3.2）**：`recent_io_arrival`（200 ms）与 EWMA 参数（`N=16, M=8, α=1/8, β=1/4, k=4`）在全实验中固定未调优，面对延迟方差极高的混合工作负载或异构介质时是否存在误判风险尚未系统探讨；同时 BC-EH 仅覆盖 mid-layer 驱动型 LLDD，不适用于完全绕过中间层链条的 `eh_strategy_handler` 自管模型。
5. **EH 入口前 30 s 命令超时仍主导端到端感知延迟（§2.2，图 10，§4.3）**：BC-EH 保留了现有的命令超时预算与 LLDD `eh_timed_out` 语义，因此从故障发生到进入 EH 仍需经历约 30 s 等待（如 Kafka 检测耗时仍达 42–43 s），若追求更严苛的亚秒级故障切换，仍需与较短 I/O 超时或上层 [[Fail-Slow]] 检测机制协同。

---

## 关联脉络

- **Linux SCSI 社区演进**：2023–2025 年间 `linux-scsi` 邮件列表曾多次提出 LUN/Target 级细粒度 SCSI EH 补丁（如华为提交的 `[PATCH 00/14] scsi: scsi_error: Introduce new error handle mechanism` [17]），但因升级语义复杂、缺乏局部安全下线保障及高层故障仍需遍历低层而未合入主线（§5）。BC-EH 通过“先借助 [[Forward-Progress-Loss]] 推断边界、再执行封闭恢复”的两阶段解耦回应了这一痛点。
- **存储故障检测与局部恢复谱系**：上层系统如 [[IASO]]、[[Perseus]] 侧重于分布式存储或 NVMe SSD 的 [[Fail-Slow]] 异常检测与上层绕行（如多路径 [[Multipath]] 切换或 [[Kafka]] JBOD 副本隔离），但无法消除内核块层/SCSI 栈内部的主机级阻塞；Controller 级微恢复（Log-based Micro-Recovery）与 [[Speculative-Recovery]]、[[Shadow-Filesystems]] 则在控制器固件或文件系统层缓解故障影响，与 BC-EH 在 Linux [[SCSI-EH]] 中间层实现的拓扑边界闭环形成互补。
