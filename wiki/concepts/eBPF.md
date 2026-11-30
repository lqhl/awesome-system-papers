---
type: concept
title: eBPF 内核扩展与可观测性
aliases: ["BPF", "eBPF Kernel Extensibility"]
tags: [ebpf, kernel-extensibility, observability, syscall-sandboxing, memory-reclaim, jit]
updated: 2026-11-30
---

# eBPF 内核扩展与可观测性 (eBPF)

eBPF（Extended Berkeley Packet Filter）已从早期的数据包过滤机制演进为 Linux 内核中通用的**安全可编程扩展与可观测性基础设施**：开发者无需直接修改或重编译内核源码，即可在内核验证器（Verifier）与即时编译器（JIT）的约束下向关键内核路径动态注入观测探针、包处理逻辑、安全过滤规则乃至核心子系统调度与内存策略。然而，ATC 2026 收录的六项系统研究（[[Qin-OS-Policies-ATC26]]、[[A2-ATC26]]、[[BPFFoundary-ATC26]]、[[BPF-Ext-ATC26]]、[[ESROS2-ATC26]]、[[IBTpoline-ATC26]]）共同揭示了一个核心现实：**当 eBPF 从单点旁路观测走向核心 OS 策略接管、超大规模多租户共存与进程内安全边界强制执行时，传统的“单程序 Verifier + 简陋 JIT + 孤立 hook”范式正面临接口耦合、性能折损、组合失效与硬件安全协同等多重结构性挑战**。

OSDI 2026 的两项工作把批判推进了一层：问题不再只是“hook 挂在哪里”，而是 **eBPF 自身的执行模型与身份模型**。[[PeeR-OSDI26]] 指出 I/O 路径上的程序仍在 softirq 里按到达顺序 run-to-completion、抢占被禁用、CPU 时间记在被中断进程账上，因而既**不可抢占**也**不可归因**；[[vBPF-OSDI26]] 指出整套机制隐含**单一信任域**前提，一旦让租户装载自己的程序，`struct_ops` 单例、组合语义与全局 hook 惩罚全部失控。两者分别从**时间维度**与**身份维度**把 eBPF 推向“一等运行时”，与 ATC 2026 侧重编译/接口/治理层的工作构成互补的两半。端侧则补上第三条轴——**语义维度**：[[ProfInfer-MLSys26]] 不新增 hook 类型，而是承认“语义本来就在被追踪函数的参数里”，于是 eBPF 在这里变成**二进制 ABI 的解析器**：在 `llama_decode`、`ggml_backend_graph_compute_async`、`ggml_compute_forward_mul_mat_id` 这几个分发函数上挂 uprobe，解析 `ggml_tensor` 参数就能重建算子图与逐算子计时。

NSDI 2026 的两项工作则分别从**权限**与**算法形态**两侧把边界画深了一格：[[KrakenGuard-NSDI26]] 指出 verifier 保证的是「不会坏」而不是「被允许」，于是把权限判定移到加载期；[[SketchVision-NSDI26]] 则是**算法被 eBPF 算力限制反向塑造**的例子——没有浮点、没有 `sqrt`/`sin`/`cos`、循环必须静态有界，于是三角函数改成 BPF map 预计算查表、哈希用单轮 MurmurHash3。

---

## 核心问题空间

围绕 eBPF 在现代操作系统中的深化应用，上述工作将痛点归纳为七个维度：

1. **核心子系统策略-机制紧耦合，缺少可热替换的 eBPF 接口**：[[Qin-OS-Policies-ATC26]] 对 Linux 6.6.42 五大子系统逐行审计，识别 338 项性能相关策略，其中超过 200 项（约三分之二）因隐匿于编译期常量或与机制交织而无法热替换；占总数近 60%（192 项）的 Memory-Management 尤甚，其微决策级联并共享状态结构体。[[A2-ATC26]] 在超 2 亿活跃用户的生产规模上验证了后果：MGLRU 因放置不对称与 `swappiness` 被双层控制流门控旁路而优先驱逐热文件缓存，且稳定内核尚未普及可编程回收 hook。
2. **Verifier 安全模型与原生执行效率的剪刀差**：为保障内存安全与有界终止，eBPF ISA（RFC 9669，共 123 个操作码）刻意保持精简，且内核 eBPF JIT 缺乏全局优化能力。[[BPF-Ext-ATC26]] 在 27 个纯计算微基准上实测表明，直接编译为原生代码的运行速度比 eBPF 流水线快 1.57×（x86-64）和 1.98×（ARM64），其中 93%–94% 的性能损失源自内核 JIT 简陋以及 eBPF ISA 缺失常见硬件惯用法（如循环移位、条件选择、位段提取等）。然而，直接扩充 ISA 或在内核引入优化型 JIT 又会剧烈膨胀可信计算基（TCB）。
3. **单程序 Verifier 无法保障超大规模多租户共存与跨内核演化安全**：[[BPFFoundary-ATC26]] 对 Meta 数百万台主机画像显示，全网共运行 **907 个**不同 eBPF 程序，半数主机同时运行 170–205 个程序，且各团队面临中位数 12 个上游版本与 **50–75 个本地定制内核变体**。五年生产故障复盘表明，传统 Verifier 仅覆盖“单程序在单一内核上的安全”，在多程序组合（占故障 20%，如 `sock_ops` 后写覆盖引发区域级丢包、共享 Map 脏读）与跨内核涌现交互（占故障 50%，如缺失平台 kfunc、卸载竞态）上存在巨大盲区。
4. **纯用户态隔离与高成本内核拦截在系统调用防护上的两难**：`seccomp-bpf` 缺少用户态调用上下文感知，难以区分受信中间件与被劫持业务逻辑发起的同类 `socket`/`fopen`；依赖 DWARF 栈回溯的 eBPF 原型虽能恢复调用链，却在 [[ESROS2-ATC26]] 实测中带来 **100%–150%** 开销与约 325 MB 额外内存；而[[IBTpoline-ATC26]] 指出将拦截下沉至 `seccomp-bpf`/`ptrace` 的上下文切换代价过高，传统用户态二进制重写（`*poline`）又与 Intel CET/IBT 强制的 `endbr64` 着陆检查冲突。
5. **执行模型仍在“fast path 假设”上，既不支持抢占也不支持归因**：[[PeeR-OSDI26]] 用 7 个真实应用证伪了“softirq 里的工作又快又均匀”——单个 Cilium 程序已有 **7,622 条指令、233 个 helper 调用点**，Redis-KFlex 的 p50 与 p99 相差 **500×**。后果双重：bimodal 点查/扫描负载下 p99 比“有 5 µs 抢占量子”的理想系统差 **7.4×**；时间记在被中断进程账上，使 Redis-KFlex 在 50/50 配额下占用 **90% CPU**，共置批作业只拿到公平份额的 **30.9%**。
6. **静态绑定与单信任域使多租户共存无从表达**：[[vBPF-OSDI26]] 将冲突归为**单例冲突**（`struct_ops`/`sched_ext` 替换全局指针，先注册者独占）、**功能冲突**（`tc/ingress` 与 `tc/egress` 上各自正确的两条重定向组成无限转发环）与**性能干扰**（挂载无关程序即让 `getpid` 吞吐“从零到一”断崖下跌）；既有三条绕法均不成立：程序内过滤不可强制且开销随程序数线性增长，cgroup 挂载对 XDP 失效，平台编排器合并巨石会迫使租户改写代码并把复杂度推给 Verifier。
7. **被追踪程序没有稳定 ABI，语义只能从二进制布局反推**：端侧 LLM 引擎用 GGUF 存模型，格式只留权重、丢掉任何结构信息，计算图在初始化阶段才按后端切出来；算子类型、张量维度、源张量地址与 MoE 专家 ID 只在少量函数的 C struct 参数里流过一次（[[ProfInfer-MLSys26]] §3.3–§3.4）。于是探针能拿到多少语义，取决于它把多少个字段布局硬编码进了自己。

---

## 核心机制与技术分类

| 论文 | 领域定位 | eBPF 角色与挂载点 | 核心机制与关键设计 | 内核 / Verifier 改动 | 关键量化结果 |
|---|---|---|---|---|---|
| [[Qin-OS-Policies-ATC26]] | OS 策略可扩展性 | 巨页压缩/分配各 5 个声明式策略 hook | 解耦遥测采集与动作选择；用代码演化（Claude Opus 4.7）合成巨页压缩策略 | 新增声明式巨页策略接口 | 压缩/分配接口开销仅 **约 1% / 0.7%**；手写与演化策略使巨页分配成功率增 **8–8.5 个百分点**、p99 延迟降 **11%** |
| [[A2-ATC26]] | MGLRU 内存回收治理 | 内核探针校准白盒模型；服务器端挂 `try_to_shrink_lruvec()` | 探测最老匿名代占比 < 10% 时触发按 memcg `try_to_inc_max_seq()` 主动老化（1 s 冷却、至多 3 轮） | 无（复用既有 MGLRU 函数；移动端跨多版内核暂用 vendor hook） | 服务器混部 `fio` `randread` 带宽 **+31.83%**、file refault **-26.04%**、`Memcached` 仅降 **1.17%**；可与 cache_ext 正交叠加 |
| [[BPFFoundary-ATC26]] | 多租户 eBPF 治理 | `BPF_PROG_TYPE_EXT`（`freplace`）挂载至 XDP、`sock_ops`、`cgroup setsockopt` | **BPFWeaver**（20 槽位 Chainer + BPF Token + 三阶段返回值隔离 + Map-Registry）+ **eBPF-CICD** 四阶段验证 | 复用既有 Linux 特性（`freplace`、BPF Token、`bpf_link`、`BPF_PROG_TEST_RUN`，最低 5.5+） | 30 天拦截 **1,227 起**覆盖冲突；90 天拦截 **12.4%/9.8%** 异常发布；故障修复缩至 **2–3 天**；共享 Map 省 **2.62 TB** 内存；Chainer 约 **35.5 ns**/20 槽 |
| [[BPF-Ext-ATC26]] | eBPF 编译与 JIT 优化 | 扩展 eBPF ISA 编译流水线（sidecar + stub `kfunc` `call`） | 解耦“验证形式（标准字节码 proof sequence）”与“执行形式（原生指令）”，离线 Lean 4 证明等价 | **929 行**一次性内核补丁（不改 Verifier 分析逻辑）+ Kinsn 可加载模块（9,765 行） | 27 项微基准加速 **1.242×**（x86-64）/ **1.222×**（ARM64），体积缩至 **0.772× / 0.879×**；Cilium 吞吐 **+7.4%–11.9%**、Katran **+6.5%** |
| [[ESROS2-ATC26]] | 机器人进程内沙箱 | `mmap_file` 自举钩子 + `kfunc` SHA256 校验 + `syscall` 入口终审 | 将 Intel MPK 双域隔离维护的每线程 `InTCB` 标志与内核 eBPF 门禁、Intel CET 及 GOT/PLT 包装层结合 | 需支持计算可信库 SHA256 哈希的自定义内核 `kfunc` | 3 组真实 ROS2 机器人应用开销 **4.16%–6.78%**；LMBench 17 项平均 **3.98%**（UDP/TCP **+1.0%**）；启动增至 < 90 ms |
| [[IBTpoline-ATC26]] | 系统调用拦截框架 | Lockdown 模式 `seccomp-bpf` 过滤器 | `seccomp-bpf` 仅校验 `syscall` 指令指针 `%rip` 是否落在主/影子 trampoline 区间，配合 CET Shadow Stack 验源 | 复用原生 `seccomp-bpf`（整套评估基于打补丁支持用户态 IBT/Shadow Stack 的 Linux v6.17.1） | `#500` 微基准开销 **1.49%**（`zpoline` 为 10.69%）；Redis/Nginx 开销 **0.44%–1.43%**；shadow stack 遍历约 **0.91%/帧** |
| [[PeeR-OSDI26]] | eBPF 执行模型与调度 | native XDP 的 softirq hook（其余 hook 仅设计期审计） | 借 Verifier 在 helper 边界保证的不变式做**协作式抢占**：JIT 前插预算检查 + `XDP_YIELD` + continuation buffer + 每核 PeeR-kthread 微调度器 + `sched_ext` 宏调度 | 约 **5,000 行** C；导出 Verifier 类型信息做指针重定位；每 yield site 生成 `endbr64` trampoline；RCU 指针活跃性分析 | 抢占-恢复 **247 ns**；Redis GET p99 降 **19.8×**；常驻开销每 helper **1 周期** |
| [[vBPF-OSDI26]] | 多租户 eBPF 虚拟化 | 所有物理 hook（kprobe/tracepoint/tcX/`struct_ops`/`sched_ext`） | eBPF **命名空间** + Sniffer 两阶段资源归因 + 每 hook 唯一 Dispatcher（哈希 O(1) 派发与路径扁平化）+ BTF 语义状态覆盖 | 内核侧 **12k LoC** + Clang 插件 **1k LoC**（Linux 6.12 / LLVM 20） | 虚拟化税 syscall **4.81%**/网络 **2.51%**；**160 个** kprobe 时相对原生 **54×**；`scx_central` 与 Redis 共存 |
| [[ProfInfer-MLSys26]] | 端侧 LLM 推理剖析 | 分发函数 uprobe/uretprobe（`llama_decode`、`ggml_backend_graph_compute_async`、`ggml_compute_forward_mul_mat_id`）+ `sched_switch`/`sched_wakeup` tracepoint | 一份 trace 支撑 DAG/时间线/统计三视图；`perf_event_open` 逐线程读 PMC 并在算子边界取差；MoE 专家 ID 两级指针解引用 | 无（用户态 libbpf/BCC + 既有 tracepoint；不重编译引擎） | decode 降 **2.8%–4%**（BCC）/ **1.7%**（libbpf）、只做 token 与 graph 级 **0.1%**；对照 `ggml_graph_dump_dot` **13%**、ONNX Runtime 约 **8%** |

### 1. 可编程 OS 策略接口与旁路触发协同（[[Qin-OS-Policies-ATC26]]、[[A2-ATC26]]）

两项研究从“顶层抽象建模”与“底层生产排障”两个互补视角推进 eBPF 在内存管理中的落地。[[Qin-OS-Policies-ATC26]] 为巨页压缩与分配各设 5 个 hook（压缩侧 `should_compact_zone` 到 `compact_finished`，分配侧 `select_intent` 到 `on_success`），把特征采样、决策与内核兜底安全性分离，因而在仅约 0.7%–1% 开销下支持手写或 LLM 演化的策略热替换。[[A2-ATC26]] 则先用 eBPF 探针以超过 99% 的准确率（MAE 与 ME 均低于 1 页）验证 MGLRU 失衡的白盒模型，再不修改内核回收算法的前提下挂 `try_to_shrink_lruvec()`，当最老匿名代占比不足 10% 时调用 `try_to_inc_max_seq()` 推进老化（每 memcg 1 秒冷却、至多 3 轮），使混部下 `fio` 随机读带宽升 **31.83%**，且因其只修正代际分布而可与 cache_ext 正交叠加。

### 2. 解耦验证形式与执行形式的编译流水线扩展（[[BPF-Ext-ATC26]]）

为在不膨胀 Verifier TCB 的前提下突破 ISA 性能上限，[[BPF-Ext-ATC26]] 提出 **Proof-Carrying 式指令扩展**：字节码层复用一条携带 52 位载荷的 `sidecar` 指令与一条调用 BTF stub `kfunc` 的 `call` 指令表示扩展操作（不改 ISA 解码器），把架构相关的模式识别器留在非可信用户态；Verifier 静态分析前将扩展操作展开为标准 eBPF 编写的“证明序列”并校验其满足单入口单出口（SESE）且不借用临时寄存器/栈槽，分析通过后恢复原操作对、在 JIT 阶段回调可加载模块 **Kinsn**（Rotate、Conditional select、Bit extract、Byte swap、Prefetch、Bulk copy、LEA 共 7 类惯用法）发射原生指令；等价性由 9,047 行 Lean 4 模型离线证明。

### 3. 超大规模多租户组合安全与测试闭环（[[BPFFoundary-ATC26]]）

[[BPFFoundary-ATC26]] 把防线拆为运行时隔离与发布前测试两层。**BPFWeaver（约 2,400 行）** 用 **Chainer** 把分散挂载于 XDP、`sock_ops` 与 `cgroup setsockopt` 的程序统一改造为 `BPF_PROG_TYPE_EXT`（`freplace`），按显式优先级填入 20 槽位骨架，用 **BPF Token** 从内核权限上封堵绕过，并以三阶段隔离协议强制“高优先级写入胜出”（单月拦截 1,227 起覆盖冲突，20 槽位开销仅 **35.5 ns ± 0.6 ns**）；**Map-Registry** 强制 populate-before-pin、集中式 `map_info.h` 版本演进（约 80% 依赖预留扩展字段、约 20% 走三步双写迁移）与进程退出清理，全网省 **2.62 TB** 内存。**eBPF-CICD（约 3,100 行）** 则面向 Verifier 无法捕捉的跨版本/硬件/流量涌现故障，依次做单元测试（`BPF_PROG_TEST_RUN`、对全局 `struct_ops` CCA 重命名并绑 `bpf_link` 隔离测试流量）、基于 `Antlir` 的在役内核 VM 矩阵（含跨命名空间非对称 MTU `veth`）、生产栈物理机 `packetdrill` 与分级灰度，拦截约 **10%–12.4%** 的异常发布。

### 4. 混合式系统调用拦截与硬件辅助安全门禁（[[ESROS2-ATC26]]、[[IBTpoline-ATC26]]）

在安全沙箱领域，两项研究分别规避“全量内核态检查过重”与“纯用户态隔离易被绕过”。[[ESROS2-ATC26]] 针对 SROS2 可经直接系统调用绕过 pub/sub ACL 的漏洞，用 Intel MPK 在进程内划 `A-Dom` 与 `S-Dom`（`ESROS2-TCB`、包装层与每线程 `InTCB` 标志），结合 Intel CET 防止跳过包装层；进程启动时由 eBPF `mmap_file` 钩子调自定义 `kfunc` 对可信库做 SHA256 校验，运行时在内核 `syscall` 入口核验 `InTCB == TRUE`，既堵住纯 PKU 沙箱的 confused-deputy 绕过，又把 LMBench 平均开销从 DWARF 栈展开式沙箱的 100%–150% 压到 **3.98%**。[[IBTpoline-ATC26]] 则把 `syscall` 与前序编号加载指令改写到低 2 GB 地址空间内以 `endbr64` 开头的 128 B 局部 trampoline；Lockdown 模式下 `seccomp-bpf` **不做参数或上下文过滤，仅核验 `%rip` 是否落在主/影子 trampoline 区间**，并借助 `rdsspq` 回溯 Shadow Stack 验证来源，零 `#CP` 异常的同时把 Redis/Nginx 开销控制在 **0.44%–1.43%**。

### 5. 把“抢占点”交给 Verifier：执行模型的第一等化（[[PeeR-OSDI26]]）

PeeR 的关键洞察是**不引入新机制、而是复用既有证明**：Verifier 在 helper 边界已证明了“无锁、指针类型完整、引用有效、栈用量受限”，这些边界因此是干净、可重建的状态快照。作者据此拒绝了定时器中断（可能在两个 helper 之间打断）与 `ksoftirqd` 退让（只在请求批次粒度推迟，时间还记在 `ksoftirqd` 账上）。JIT 在每个 helper 调用点前插序言，把每核标志读进“helper 本就会覆写”的 `eax`；置位则经 site 专属 stub 把 `site_id` 写进 eBPF 不用的 `r11` 跳共享 handler，一次 `memcpy` 保存 **88 B 寄存器 + 512 B 栈 + 上下文**（共 **600 字节**），恢复时下一跳恰为“helper 调用之前”，副作用因此**精确一次**。三处纯 eBPF 难题各有工程解：XDP 上下文只含仅在当前 NAPI poll 周期有效的驱动 buffer 指针，故把包重绑到引用计数的 `xdp_frame` 并新增判决值 **`XDP_YIELD`**；恢复的间接跳转与 Intel IBT 冲突，故每 site 生成 `endbr64` trampoline；XDP 隐含处于 RCU 读临界区，故用 Verifier 类型追踪 + **活跃性分析**只在无 RCU 值活跃处插检查。调度分两级：外层 `sched_ext` 决定 kthread 与普通进程的 CPU 分配，内层 kthread 内的微秒级微调度器按 `enqueue()`/`requeue()` 返回的优先级选下一个 continuation（Fig. 7 给出 SRPT 实现）；归因靠每核 `runtime_event` 环形缓冲导出逻辑属主并异步聚合闭环。

### 6. 把“身份”推到运行期：晚绑定虚拟化（[[vBPF-OSDI26]]）

vBPF 的三个支点构成完整论证链：**中断事件总与某个在进程上下文中创建的资源相连**（故追踪资源而非不可靠的 `current`）；**程序组织可以是哈希而非线性表**（kprobe 链表、tracepoint 数组的线性派发必然退化）；**eBPF 只通过有界 helper/kfunc 接口触碰内核状态**（故隔离可在这些边界上做）。Sniffer 在 `bind()`/`connect()` 上记录 socket 5 元组 → 命名空间，中断到来时从 `xdp_md`/`sk_buff` 提取同一标识查表，其要点是把**匹配机制**与**数据提取策略**分离，并实例化 `network`/`request`（以 bio 解析块层合并）/`task`（销毁前固化映射）三类；Dispatcher 让每个物理 hook 只装一个多路复用器，按命名空间哈希到租户的**连续程序数组**，并把“租户 → root”链在挂载时**预编译成静态数组**以支持父命名空间审计与否决；状态隔离则靠**默认拒绝**的 Clang 插件（取 `bpf_func_proto`/BTF 原型做指针分类以压误报）与 **BTF 反射生成精确补丁**的“语义状态覆盖”（apply/restore **42–44 ns**、update **52–56 ns**）。

### 7. 把语义锚在运行时 ABI 上（[[ProfInfer-MLSys26]]）

前面六项工作的语义来自两种“正规”渠道：内核提供的 hook 上下文，或 Verifier 与 BTF 能证明的类型。ProfInfer 走的是第三条路——**承认引擎不会为观测提供接口**。llama.cpp 用 GGUF 存模型，格式只留权重；计算图在初始化阶段才按后端切出来；于是算子类型、张量维度、源张量地址与 MoE 的 k 个专家 ID 全部以 C struct 形式流经少数几个分发函数。在这几个函数边界挂 uprobe/uretprobe 并解析参数，就能重建 DAG 与逐算子计时，既不改源码也不重编译（§3.3）。

一份 trace 支撑三种视图（拓扑、时间线、统计），开销从“额外跑一遍 forward”换成“每次算子调用多几条 perf 事件”：decode 降速 **2.8%–4%**（BCC）与 **1.7%**（libbpf），只做 token 与 graph 级时降到 **0.1%**，而对照对象是 `ggml_graph_dump_dot` 的 **13%** 与 ONNX Runtime profiler 的约 **8%**（§5.1）。两个副产品值得单独记下：其一，PMC 可以绑到算子与线程上（`l3d_cache_refill` 差值乘 64 B 即该算子从 DRAM 取回的量），启 BLIS 后 prefill 提速 **2×** 且访存降 **75%**；其二，MoE 专家 ID 可被读出，于是能把“激活专家距上次激活的平均距离”与 major page fault 对上，判定端侧 MoE 的瓶颈在磁盘 I/O 而非内存带宽。

代价写在同一段里：这套探针与引擎内部实现强绑定；它的降级开关（decode 跌到 5 tokens/s 就关探查）恰好会在系统最慢、最需要细粒度信息时丢掉信息，而 trace 里没有标记“这段是采样缺失”，后续分析容易把缺失误读为“该算子很快”（§3.1）。

---

## 跨论文深度对比：共识、分歧与架构张力

### 1. 突破 Verifier 表达力与性能局限的三条路径

面对内核 Verifier“既要保绝对安全、又限制循环复杂度/指令集/跨版本一致”的结构性束缚，上述研究采取了截然不同的技术路线：
- **语义等价替换 + 离线形式化证明（[[BPF-Ext-ATC26]]）**：不要求 Verifier 理解新硬件指令或复杂优化，而把验证形式还原为标准有界 proof sequence、将等价性证明外包给离线 Lean 4。优势是核心 Verifier 零膨胀且无需信任用户态编译器，局限是难以跨越双槽位的局部作用域做全局寄存器分配或跨基础块优化。
- **把复杂原语下沉至 `kfunc`（[[ESROS2-ATC26]] vs. [[BPFFoundary-ATC26]]）**：[[ESROS2-ATC26]] 为在启动阶段算动态库 SHA256 以绕开 Verifier 复杂度，在内核引入自定义 `kfunc`，实现了低于 90 ms 的自举验证但折损了“零内核改动”的便携性；[[BPFFoundary-ATC26]] 的生产复盘恰好警示另一面——依赖特定架构或版本的 `kfunc` 是高达 **40% 加载崩溃**的首要元凶。

### 2. eBPF 在系统调用防护中的职责边界：状态核验 vs. `%rip` 边界门禁

| 维度 | [[ESROS2-ATC26]] | [[IBTpoline-ATC26]] | 传统纯 `seccomp-bpf` / DWARF eBPF |
|---|---|---|---|
| **核心防线分工** | 用户态 MPK + CET 维护 `InTCB`；内核 eBPF 校验状态与库完整性 | 用户态二进制重写 + CET IBT/Shadow Stack；内核 `seccomp-bpf` 仅校验 `%rip` 区间 | 全量策略检查与上下文恢复均在内核/旁路拦截器完成 |
| **对异步与多线程的约束** | 需插桩信号处理器、ROS2 回调与 C++ `__cxa_begin_catch` 同步切换 `PKRU`/`InTCB` | 通过 `dlmopen` 隔离 hook 依赖；若 hook 派生新线程则 Shadow Stack 回溯难以区分 | 原生随线程内核态生效，但跨调用链区分应用与库代码极其困难 |
| **性能与兼容权衡** | 无需打补丁修改内核 IBT（但需 SHA256 `kfunc`），真实应用开销 4.16%–6.78% | 依赖用户态 IBT/Shadow Stack 内核支持，宏基准开销仅 0.44%–1.43%，无需 `LD_PRELOAD` 外源码侵入 | `seccomp-bpf` 无法识别调用栈来源；DWARF eBPF 开销达 100%–150% |

这一对比表明：**将 eBPF 用作“跨边界终审/区间守卫”而非“全路径数据面解析器”**，并把高频上下文跟踪交给 Intel MPK/CET 等用户态硬件原语，是兼顾低开销与强隔离的共性收敛方向。

### 3. 理想的可编程接口 vs. 现实的内核碎片化妥协

- **前瞻接口与现实机群的落差**：[[Qin-OS-Policies-ATC26]] 倡议面向 Learned-OS-Policies 构建清晰的声明式策略接口；但[[A2-ATC26]] 指出商用手机机群跨越 Linux 5.15–6.12、`reclaim_ext` 尚未进入稳定版内核，工程上只能在移动端退回轻量 vendor hook，仅服务器端使用挂载于 `try_to_shrink_lruvec()` 的 eBPF hook。
- **基础设施层的主动“二次虚拟化”**：面对上游与本地 50–75 个定制内核变体，[[BPFFoundary-ATC26]] 不在内核里等待标准化，而是以 BPFWeaver 对内建 hook 语义（`sock_ops` 覆盖、XDP 单挂载）统一封装与强约束隔离。

### 4. “微优化覆盖率陷阱”与非指令瓶颈

[[BPF-Ext-ATC26]]、[[BPFFoundary-ATC26]] 与 [[Qin-OS-Policies-ATC26]] 共同提醒避免陷入“唯 eBPF 指令/局部重写数论”的误区：[[BPF-Ext-ATC26]] 的 RQ3 发现重写站点数与端到端增益**非单调**（Cilium 减站点反升、Katran ARM64 加站点反退化，见下表），而剖析显示 Cilium 每包 CPU 时间仅约 **10%** 消耗在 BPF 指令，**26%** 在 Map 访问，其余在内核协议栈——与 [[BPFFoundary-ATC26]] 优先治理共享 Map 冗余与冲突隔离、[[Qin-OS-Policies-ATC26]] 指出系统级策略决策才是主导尾延迟的结论一致。

### 5. 两条扩展路径：指令集精度 vs 执行模型可调度性

| 维度 | [[BPF-Ext-ATC26]]（扩展指令） | [[PeeR-OSDI26]]（扩展执行模型） |
|---|---|---|
| 改动点 | JIT 发射原生指令（Kinsn 模块），Verifier 分析逻辑不动 | JIT 插预算检查与 yield stub，Verifier 语义不动 |
| TCB 成本 | **929 行**内核补丁 + 9,047 行离线 Lean 4 模型 | 约 **5,000 行** C + 导出 Verifier 类型信息 + 新 ABI `XDP_YIELD` |
| 收益口径 | 微基准 **1.242×/1.222×**；Cilium **+7.4%–11.9%**、Katran **+6.5%** | Redis GET p99 **19.8×**；吞吐比默认 eBPF **+10.3%** |
| 隐藏代价 | 覆盖率陷阱：Cilium 关掉 `bulk copy`（站点 4,086→3,512）后增益反从 +7.4% 升至 **+11.9%**；Katran ARM64 站点 21→62 反而退化 | **语义破坏性变更**：程序可能读到 map 条目、yield、恢复后值已变，既有隐含“原子”的程序须显式加锁 |

两者共同印证 JIT 是唯一可行落点（一个为性能、一个为可调度性），但收益都受制于覆盖假设：BPF-Ext 的 27 个微基准不代表端到端，PeeR 的抢占粒度由“相邻 helper 调用的指令间隔”上界决定（Katran **484 条**、eTran **286 条**、迭代器型循环仅 **44 条**），而对**循环体内无 helper 调用**的纯计算程序（XRP 每块扫描约 100 条指令、最多迭代 2,000 次）抢占粒度退化为整个循环——恰是最需要抢占的形态。

### 6. 多租户治理：基础设施层封装 vs 内核层虚拟化

[[BPFFoundary-ATC26]] 选择**不动内核**，用 `freplace` 把分散程序改造成 20 槽位 Chainer、`BPF Token` 封堵绕过、Map-Registry 强制 populate-before-pin，再配 eBPF-CICD 的全内核矩阵测试；其上限是只能治理**已存在的 hook 语义**，对 `perf_event`/`kprobe`/`tracepoint` 这类上下文敏感点因中间转发层干扰而难以纳入。[[vBPF-OSDI26]] 选择**改内核**，用命名空间定义身份、用晚绑定覆盖 kprobe/tracepoint/`struct_ops` 这些前者无法触及的面，并给出跨租户的选择性派发（160 个 kprobe 时 **54×** vs 原生、**11.4×** vs 手工内联过滤）；代价是把成本转给内核开发者：`vbpf_safe` 是人工断言，污点分析只能校验传播规则、无法证明标注本身正确。一组尖锐的反讽是：BPFFoundary 的经验是 **40% 加载崩溃**来自 `kfunc`/版本不匹配，而 vBPF 的隔离恰好建立在给 helper/kfunc 逐条标注之上——前者在治理层回避内核耦合，后者在虚拟化层主动加深耦合。评估覆盖面亦互补地暴露共同缺口：BPFFoundary 有 907 个程序与五年故障复盘但局限于单一公司，vBPF 有隔离语义却**没有任何对抗性实验**，且明确把**资源耗尽**排除出威胁模型——而那正是 PeeR 用预算与归因治理的另一半。

---

### 7. 语义锚点：内核类型系统 vs 运行时函数签名

同一件事——“拿到算子/对象的语义”——在这批工作里有三种锚点，它们的稳定性与开销排序恰好相反：

- **BTF 与内核类型**（[[vBPF-OSDI26]]）：拿 BTF 原型做指针分类与状态补丁，语义最完整，代价是内核侧 **12k LoC** 加 Clang 插件 **1k LoC**，且隔离建立在给 helper/kfunc 逐条标注之上——而 [[BPFFoundary-ATC26]] 的经验是 **40% 加载崩溃**来自 `kfunc`/版本不匹配。
- **Verifier 的类型追踪**（[[PeeR-OSDI26]]）：不新增类型，直接把“helper 边界已证明过的不变式”当抢占点用，语义可靠且内核改动仅约 **5,000 行**；代价是它只能安赃在已有证明边上，做不了“这个张量是什么形状”这类事。
- **运行时函数签名**（[[ProfInfer-MLSys26]]）：零内核改动、零重编译，但语义完全靠字段布局硬编码，引擎一次重构就失效。

三者不构成递进关系，而是同一条轴上的三个点：**语义从哪里来、花费多少 TCB、能坧多久**。现有工作都只验证了一个点，而没有任何一个能让同一份探针程序同时享用三种锚点——这与本文下面第 5 条的「时间预算 + 身份权限 + 状态版本」一样，是 eBPF 生态缺少统一资源与语义模型的另一个切面。

### 8. 两条新约束：加载期的权限，与内核算术对算法的反向塑造

前七条都在讨论 eBPF 如何改内核；这两篇讨论**内核如何反过来限定 eBPF**，而且限定的方式完全相反——一个是制度性的（谁被允许），一个是算术性的（能算什么）。

**权限从 capability 下移到「程序 + 钩子 + 策略」（[[KrakenGuard-NSDI26]]）**。动机是三条现实：`CAP_BPF` 无法被 namespace 化，一旦授予就能向任意钩子装程序、用 `bpf_probe_read_user` 一类 helper 读任意内存；CVE-2022-42150 用 `bpf_override_return` 改返回值配合 `bpf_probe_write_user` 直接完成容器逃逸；而 CVE-2022-23222 / 2021-4204 / 2020-8835 说明**过了 verifier 的程序不再被沙箱化**。设计上它把可约束交互分成四类：helper 允许列表、返回值（可整类禁掉 `XDP_DROP`/`XDP_TX`）、map 按名字而非类型限定 R/W/RW、以及输入内存的相对区间（翻译成 SMT 约束追加进 KLEE）。两个工程量得记住：跨程序干扰检测必须**逐路径比较读写集**（取并集会大量误报），代价是成对分析把亚秒级变成一分钟级（Katran × Electrode 62.69 s / 2881 条组合路径）；helper 模型语义按内核实现手写，因此**一个实例绑一个内核版本**，版本不匹配直接中止。三条边界也写得很直：拒绝即失败（无法输出「只在某些路径上可疑」）、干扰定义只覆盖同一 map key 或同一次输入的同一批字节、策略本身写错就全盘失守。
把三篇多租户工作并排看，分工恰好互补：[[BPFFoundary-ATC26]] 管已存 hook 的覆盖冲突与 Map 共享（不动内核），[[vBPF-OSDI26]] 管租户身份与全局 hook 惩罚（改内核，定位在 namespace），KrakenGuard 管「这个程序能碰什么」（不改内核，定位在加载期）。三者叠在一起，eBPF 的共享内存才第一次同时有了**所有权、身份与权限**三层语义。

**算法被算术限制反向塑造（[[SketchVision-NSDI26]]）**。slow-and-low 检测需要在 CDN 边缘保留包级时序，但 per-flow 哈希表的内存没法随边缘流速率增长（2012 年 10K flows/s → 2024 年 50K flows/s），选择性采样又让低活动度攻击直接不可见。可落地的方案只能是 sketch：所有流共享同一面 `N × N` 网格，每格 24 bit（13 bit 碰撞计数 + 11 bit 平均包长，恰好覆盖 1500 B MTU），per-flow 元数据只剩 tuple、首包时间与包数（约 **14 MB / 百万流**）。一旦接受「像素是共享的」，像素值就不可反解，于是下游改成**按流的基准点裁一个 64×64 框当图像**；碰撞噪声交给扩散模型去噪——而这正是本文最硬的必要性论证：带噪声直接分类时 AUC 塌到 **0.5**（F1 = 0），去噪后各类 AUC > 0.98。
对 eBPF 自身的意义有两层。其一，内核限制确实在塑造算法：`sqrt`/`sin`/`cos` 全部预计算成查找表走 BPF map，因为 eBPF 既无浮点也无这些函数；循环必须静态有界，于是编码规则被设计成一遍扫描。其二，**状态有界性本来就是 verifier 的硬要求**，所以「把每流状态压成共享 sketch」既是算法选择也是合规选择——这与 [[SketchPipe-NSDI26]] 在多流水线交换机上的放置问题、[[Canopy-NSDI26]] 把「只卸载解析与压缩」当作生产变更风险的答案，共属同一条「数据面预处理 + 下游推断」的分工轴。

## 开放挑战与演进趋势

1. **内存管理与跨子系统 eBPF 策略的统一协调**：继 CPU 调度（`sched_ext`）与页缓存（cache_ext）之后，面向内存回收（`reclaim_ext`）、巨页分配与压缩的标准化 hook 仍在演进（[[Qin-OS-Policies-ATC26]]、[[A2-ATC26]]）。但单子系统局部最优会引发隐蔽的跨层冲突（如激进回写干扰 `ext4` 日志提交并挤占块层延迟预算），跨子系统的统一权衡协调尚无落地范式。
2. **观测类 Hook 的低干扰组合与多写者状态回收**：[[BPFFoundary-ATC26]] 的 Chainer 仅覆盖网络控制面/数据面，对延迟与寄存器上下文敏感的追踪类 hook 因中间转发层干扰难以纳入；内核亦缺乏共享 Map 条目的引用计数或使用状态跟踪原语，多写者 Map 无法安全回收过期条目。生态还急需在构建期检出跨内核版本语义不兼容的静态分析工具，以降低对昂贵 VM 矩阵的依赖。
3. **微架构感知的 eBPF 编译代价模型**：[[BPF-Ext-ATC26]] 暴露出局部原生指令替换会因流水线、预取与寄存器压力产生非单调收益，目前依赖开销随操作数指数增长的离线穷举；构建融合运行时 profile 与微架构特征的轻量代价模型，并在不膨胀内核 TCB 的前提下缩小剩余约六成（全局寄存器分配与跨基本块调度）的差距，是下一代 eBPF 编译器的突破口。
4. **协作式抢占的语义契约与生态可迁移性**：[[PeeR-OSDI26]] 只在 native XDP 上完成端到端验证，`tc`/LWT/netfilter/XRP 均为未来工作，每条 hook 都要人工论证“输入存活、调用方不急需结果、不持锁”；更关键的是它对既有程序引入了**语义破坏性变更**（调用之间可交错、per-core 完成顺序不再保证），却未给出“多少现存程序会因此产生竞态”的测量或检测工具。其预算参数亦需按负载手调（图 14 的 U 形曲线：500 ns–1 µs 时短请求 p99 升至 **110–190 µs**，2 µs 最优 **31 µs**，200 µs 因队头阻塞回升到 **565 µs**）。
5. **多租户 eBPF 的配额、对抗性与组合语义**：[[vBPF-OSDI26]] 有隔离语义但没有配额机制（租户程序可在 softirq 里长时间运行、灌爆 map，Sniffer 注册表已达约 **39 MiB**），且状态覆盖隐含“helper 调用是唯一写入点”的强假设、未处理 RCU 读者——本质是给共享内核对象做多版本并发控制却没有版本号。三者（含 [[BPFFoundary-ATC26]] 未解决的多写者 Map 回收）的共同空缺是：**eBPF 生态缺少一个能统一表达“时间预算 + 身份权限 + 状态版本”的资源与语义模型**。
6. **与动态运行时及硬件控制流安全的无缝协同**：[[ESROS2-ATC26]] 与 [[IBTpoline-ATC26]] 在生产级落地中均面对 `dlopen` 延迟加载、JIT 生成代码、静态链接二进制、跨语言运行时（如 Python/Java）以及多线程派生下的上下文/栈校验挑战。未来需要进一步打通内核 eBPF、`seccomp-bpf`、用户态链接器及原生硬件隔离特征（Intel MPK、CET IBT/Shadow Stack）之间的生命周期联动协议。
7. **端侧与观测场景的 ABI 契约与降级语义**：[[ProfInfer-MLSys26]] 证明了“不改一行引擎代码”就能拿到算子级归因，但也把可维护性押在 `ggml_tensor` 字段布局上；它的在线降级开关（decode 跌到 5 tokens/s 就关探针）还会在最慢的时刻丢掉最需的细粒度信息，而 trace 里没有“此处采样缺失”的标记。要让 eBPF 成为默认诊断手段，需要两件事：一是引擎侧给稳定、版本化的观测 ABI（而不是让工具挖结构体），二是 trace 自身能表达**观测能力的边界**。
