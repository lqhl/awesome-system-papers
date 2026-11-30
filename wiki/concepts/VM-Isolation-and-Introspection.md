---
type: concept
title: 虚拟化隔离边界与自省 (VM Isolation and Introspection)
aliases: [“VM Isolation and Introspection”, “VMI”, “Isolation Boundary Redrawing”, “隔离边界重划”]
tags: [virtualization, isolation, introspection, nested-virtualization, confidential-computing, sandboxing, tcb, access-control]
updated: 2026-11-30
---

# 虚拟化隔离边界与自省 (VM Isolation and Introspection)

**隔离边界与自省（Isolation Boundary & Introspection）**研究两个互相纠缠的问题：**边界画在哪里**——哪些代码与数据进入可信计算基（TCB）、哪些状态对哪一层可见；以及**观察者放在哪里**——观测代码本身属于哪个信任域、付出多少延迟、看到的状态是否一致。传统答案很粗暴：边界 = VM 边界（hypervisor 可信、guest 不可信），观察者 = hypervisor 或另一个 VM。OSDI 2026 的一批工作表明这对默认答案已失效：**嵌套虚拟化把“谁看得见什么”变成可交易的资源，大组件（驱动、JS 引擎）的 TCB 膨胀迫使研究者从“移植进 TEE”转向“复用其交互”，而不透明组件的副作用与推测执行的内存访问又要求把边界从空间维度扩展到时间与语义维度**。与 ATC 2026 侧重机密计算的**证明与密钥**（见 [[Confidential-Computing]]）不同，这批工作的共同货币是**信息可见性**。再往三个方向各推一步就碰到了这条货币的尽头：目标根本不可插桩时（[[GPU-CC-Security-MLSys26]] 面对的是闭源 GPU 固件），观察者只能搬到盒外，用参数空间扫描把「隔离到底隔离了什么」变成可计数的字段；边界本身改成部署开关时（[[OpenHands-MLSys26]] 的 sandboxing opt-in），风险判定只能移到运行时做，并因此与被判定的内容共享上下文；而被管理的对象是策略而非数据时（[[CSLE-MLSys26]]），边界的保真度就退化成整套虚拟化栈（容器、namespace、VXLAN、NetEm）的保真度。

NSDI 2026 的两项工作把讨论再推一步——推到「边界之外还有谁在看」：[[WasmServerless-NSDI26]] 把**容器、Wasm SFI 与线程级 cgroup** 三层边界叠在一个 6.5 GB 的 multiplexer 容器里，用「多付一次容器账」换平台互操作，并**每请求销毁执行上下文**，与「复用沙箱换冷启动」的主流取向正好相反；[[SpareCPU-NSDI26]] 则给出一个反面事实：cgroup 对中断处理完全不可见（容器网络每包穿越 veth 与网桥，**中断量可达裸机 NIC 的 3 倍**，Memcached P99 被抬高 **33%**），所以「我已经隔离了 CPU」这句话的边界只覆盖调度器看得见的那部分时间。

---

## 概念定义与问题空间

### 1. 三层嵌套下“职责 × 信息”的重新分配
安全容器（[[Kata-Containers]]）把容器放进 microVM，但云的现实是实例本身就是 VM，于是形成 $L_0$（宿主）→ $L_1$（云 VM）→ $L_2$（容器）三层，而三层页表必须塞进硬件两层翻译。

- **性能切面（[[Janus-OSDI26]]）**：两条既有路线都让**同一个 hypervisor 同时管 CPU 虚拟化与三级页表**。L1 主导（PVM-on-EPT）要让 `GPT_L2` 只读、每次改动 L1 介入，且影子页表是**进程粒度**；L0 主导（EPT-on-EPT）每次缺映射要 L0→L1→L2 三次世界切换。两者**各自只赢一半**：访问 inactive 内存时 EPT-on-EPT 接近 PVM-on-EPT 的 **2 倍**，访问 active 内存时反而更快——真实应用恰是混合模式。
- **机密性切面（[[NestedSEV-OSDI26]]）**：Microsoft patch 只给 L2 加 SNP（L2 必须信任 L0）；Hecate/OpenHCL 用 VMPL 做嵌套，但 VMPL 不支持 MMU 虚拟化（**只能跑一个 L2**）、L2 与 L1 共用密钥、且 VMPL 被占用后无法再做 vTPM。论文因此拆出两种信任模型：**SEV virtualization**（L0+L1 都不可信 → L2 拿独立 SEV context）与 **SEV passthrough**（L0 不可信、L1 可信 → 共享 context，L1 因此**可以**读写 L2 内存与寄存器，这正是 VM introspection 需要的）。

### 2. 观察者的三难：低开销、强隔离、语义一致性
[[GoodKit-OSDI26]] 逐一否定既有三条放置路线：**out-of-VMM**（独立 observer VM，如 LibVMI+KVMI）隔离好、计费干净，但每次操作走 socket 多轮 user–kernel 切换，为取一致快照还要**暂停整个 VM**（作者在 14 个 Phoronix 负载上实测 **5.15×–37.6×** 减速）；**in-VMM** 延迟最低但同特权同地址空间、**没有隔离**、开销无法单独计量；**in-guest** agent 性能原生但 guest 被攻陷即失效。三方都不满足“云厂商不改 hypervisor 也能部署、租户能自带观察者”这一现实约束。

### 3. 大组件使 TCB 膨胀：移植、分区还是复用交互？

[[muUSB-OSDI26]] 的调查很直白：OP-TEE 近十年驱动 commit 已占 **35%**，但 **73%** 集中在简单字符设备，现有 in-TEE 驱动均 **小于 77K SLoC**；而单个 Linux USB audio 驱动就有 **245K SLoC**（整个 OP-TEE-OS 才 300K）、依赖 **600 多个头文件**与额外 **560K SLoC**，足以把一串已知 CVE 带进 TEE。[[Mohabi-OSDI26]] 面对同类问题：未沙箱的 SpiderMonkey 约 **784,000 行**全在 TCB 内，而真正出问题的往往是**运行时生成的代码**——JIT 的区间分析判错就会省略边界检查，故 Rust 式类型安全无效；厂商只能关掉 JIT（代价 **3.5×–7×**），且关掉也不彻底（Chrome 2025 年 12 个 JS 引擎 exploit 里 **5 个**关掉 JIT 也拦不住）。

### 4. 副作用与推测行为：边界的时间与语义维度
Unix 为**标准流**提供了成熟的 pipe-and-filter 抽象，但对**副作用**只有粗糙工具。[[Lamprou-Semisolates-OSDI26]] 的类比很精准：把 Unix 环境当成可执行体，现有抽象只覆盖“入参与返回值”，不覆盖“堆”。后果都是具体事故——LLM 生成的清理脚本 `${0%/*}` 展开出错后 `rm -fr` 删光所有用户可写目录。分野不在“隔离强度”而在**路线**：容器创建**全新环境**，恰恰使组件看不到它需要看到的当前状态；semisolate 主张**部分隔离**——在同一真实环境里执行，只把副作用收进临时目录再让调用者决定如何处理。

当系统为性能去**预测**程序行为时，这一维度进一步收紧。[[Osprey-OSDI26]] 指出安全计算除了已知的 **input-obliviousness（IO）**，还有被忽略的 **content-obliviousness（CO）**——用任意字节覆写密文不改变访问模式；由此所有“纯 CO 页”可**从一开始就别名到同一个 4 KiB 物理页**，于是**在构造上不可能误预测**，推测时还能直接跳过密码学计算。[[USEC-OSDI26]] 给出同构判断：SELinux 被大面积禁用是因为它在**每次访问**上做强检查，而“全允许”策略下**只有最后一个决策点真正改变结果**——边界应落在**显式声明的资源集**上（未声明资源退回 DAC 且零开销）。

### 5. 边界变成部署开关之后，风险判定与被执行内容同源
[[OpenHands-MLSys26]] 的 V0 把「所有工具调用必须在 Docker 沙箱内执行」当成框架不变式，V1 降级为 opt-in：本地执行是默认，只有显式选 `DockerWorkspace`/`RemoteWorkspace` 才进沙箱。拆开的理由是同一条边界同时承担了两个目的——隔离恶意动作（安全）与提供与真实环境一致的工具链（MCP 需要直接访问凭证、文件与 IDE）。代价是安全责任从结构转移到运行时策略：`SecurityAnalyzer` 给每个工具调用打低/中/高/未知风险，`ConfirmationPolicy` 按风险与动作细节决定是否要人批准，内置组合 `ConfirmRisky` 默认拦 high 并让 agent 停在 `WAITING_FOR_CONFIRMATION`。问题在于这层判断由 LLM 做，而它与被执行的内容共享同一个上下文——prompt injection 恰好能影响它，而论文没有给出对注入的量化评估。这与 [[muUSB-OSDI26]]、[[Mohabi-OSDI26]] 的取向相反：那两条路线把边界做成不可协商的结构性事实，OpenHands 把边界做成策略判断，用灵活性换走了「隔离无法被内容影响」这个性质。

---

## 核心机制与技术分类

| 论文（被重划的边界） | 核心机制 | 关键量化 |
|---|---|---|
| [[Janus-OSDI26]]（L0/L1/L2 的**职责**） | CPU 世界切换留 L1（switcher + `VMFUNC` 切 EPTP）、内存翻译交 L0；只影子化 PGD 一层 + V-bit；#VE 处理 EPT 故障 | 世界切换 **2,700** cycles（KVM **16,002**）；多进程负载相对 PVM **+339.7%**、相对 KVM **+51.8%**；生产 Flink 额外开销 **<5%** |
| [[NestedSEV-OSDI26]]（L0/L1 的**可见性**） | emulation-less multiplexing（context 只在物理 AMD-SP 内）+ context decoupling（可与多 L2 共享，无需 VMPL）+ 排他 GPA | 嵌套 virtualization 比不带 SEV 的嵌套慢约 **2×**；passthrough 快 **0.5%–28%**；总代价 **0.9%–30%** |
| [[GoodKit-OSDI26]]（**观察者位置**） | target 选定区域显式映射进观察者 GPA；观察者**加入 target 的锁协议**；VMM 侧探针 GKPROBE；mutualizer 合并重复遍历 | 锁 **26–36 ns**、翻译 **45–85 ns**；target 减速 ≤ **1.06×**（LibVMI **5.15×–37.6×**）；rootkit 捕获率 **99%** vs 后者 **0.16%** |
| [[muUSB-OSDI26]]（TEE 与**驱动代码**） | `record → lift → replay`：stage-2 fault 录制 xHCI/DMA/中断；符号化差分 + call-trace 限定污点追踪；重放器静态链进 TEE | driver 可执行体 **15–400 KB**（小 1–2 个数量级）；录制仅让驱动慢 **2.3%**；去掉 call trace 限定则静态分析 **12 小时未完成** |
| [[Mohabi-OSDI26]]（浏览器与 **JS 引擎**） | 类型化拆分 + MH-LFI（256 GiB 沙箱、32 B bundle、write-only）+ JIT 常量与代码分离 | Speedometer **24.43%**、JetStream **24.82%**；SFI 开销 **5.9%**（NaCl **22.3%**）；TCB 从 **784K 行**降到 **6,200 + 991** 行 |
| [[Lamprou-Semisolates-OSDI26]]（组件的**副作用**） | 每顶层目录一个 OverlayFS + user/PID/mount/net namespace（非特权 root 幻觉）+ seccomp 收紧的 strace（只抓路径类调用）+ 按类型回放 upperdir | 相对 vanilla **1.0–8.3×** 慢（dry-run 达 **82.6×**），相对 Docker 快 **1.1×–225.7×** |
| [[USEC-OSDI26]]（**MAC 的 mediate 面**） | 资源中心策略（规则锚定资源描述符 + identity bitmap）+ capability 展开成 hook 并集 + retained-hook 位图过滤 | 11 模块 / 949 KB vs SELinux 320 模块 / 2.1 MB；Nginx 开销 **-4.32%** vs **-12.04%**；**800 万**端点 |
| [[Osprey-OSDI26]]（**内存访问的可预测性**） | CO 分配器（slab data 进 CO 区、metadata 留普通内存）+ 页错误驱动的页粒度 trace + `/dev/aliased` 单 VMA 别名 + MPK 按线程触发缺页 | 相对 OS 换页最好 **12×**；**7/8** 负载不劣于 MAGE；`/dev/aliased` 仅 **124 LoC** |
| [[jwmalloc-OSDI26]]（分配器的**验证边界**） | 统一 4 KB slab + slab 池 + closed sibling tree（R=3 最坏碎片 **25%**）+ 元数据移位（12 B/4 KB） | 分配器指令比 jemalloc 少约 **82%**；P99.99 **1.5 µs**；稳态内存 **29 MB** vs jemalloc **376 MB**；**1,200 万**设备 |
| [[GPU-CC-Security-MLSys26]]（隔离的**实证边界**） | 盒外黑盒解剖：BAR0 逐 4 字节扫 16 MB + 拦截 driver 与引擎通信 + 与专利交叉验证；按时间轴切 Blueprint / Bootstrap / Bridge 三段 | GPU-CC 下 **99.78%** 字段返回 0、**0.02%（1,042 字段）** 非零；1,588 种 RMAPI 命令、129 项 address table、4,394 次 CPU-GSP 传输的双峰耗时 |
| [[OpenHands-MLSys26]]（隔离与灵活性的**部署边界**） | 四包分层（sdk/tools/workspace/agent_server）+ 本地与远端同一套 API + 事件溯源（唯一可变对象是 `ConversationState`）+ 动作级风险分级与确认策略 | SWE-Bench Verified **72%**、GAIA val **67.9%**；V0 的 140+ 字段/15 个类/2.8K 行配置收敛为类型化不可变模型（唯一可变对象是会话状态）；全文无吞吐/并发/恢复指标 |
| [[CSLE-MLSys26]]（训练环境与运营系统的**保真度边界**） | 容器 + namespace + VXLAN + NetEm 做数字孪生；从孪生 trace 辨识 MDP/POMDP/Markov game，在仿真学策略再回孪生验证 | 监控 agent 约 **6%** CPU / **1%** 内存；15 个孪生、50+ 仿真环境、34 个 RL 算法；仿真与孪生曲线接近，但自陈未在生产验证 |

### 轴 A：边界重划的七种手法

1. **重新分配职责，让每层只做它独占信息的事（[[Janus-OSDI26]]）**。L0 是唯一同时看见 GPA 与 HPA 的层，就把内存翻译全交给它；L1 靠近 L2，就把世界切换留在它手里。副作用反而是红利——GPA 分离让 L2 的 GPA 落在专属不重叠区间，硬件 PML 可直接用于脏页跟踪（KVM 下只能写保护式跟踪，内存修改开销上升 **175.5%**）。
2. **把敏感状态留在硬件里，让不可信层只做参数翻译（[[NestedSEV-OSDI26]]）**。其“emulation-less multiplexing”原则可迁移到任何 TEE 嵌套设计：L2 的 SEV context 与 RMP 条目**始终只存在于物理 AMD-SP 与处理器内**，绝不在不可信层“模拟一个安全组件”。代价是共享内存要由 L2 自己兜底加密，且同步式 shadow NPT 会让**连读都触发 #VC**。
3. **换观察者的位置而不是换监控逻辑（[[GoodKit-OSDI26]]）**。兄弟虚机里的自省退化为原生内存访问，同时保留虚机级隔离与标准计费。一致性不靠“冻结世界”而靠**加入目标内核的锁协议**：spinlock 直接取 per-CPU qnode 参与 MCS 仲裁，rwlock 走同一算法排队，mutex 则**冒充 target CPU0 的 idle 线程**当持有者。
4. **不移植组件而重放它的交互（[[muUSB-OSDI26]]）**。正确性论证类比 duck typing：USB 的 FSM 由协议规定为确定性且基本与数据无关，因此**只需复用驱动/设备的低层交互事件**；技术上最关键的是 **call-trace 限定的污点追踪**——以 call trace 作 path qualifier，只走 trace 指示的分支。
5. **把可写面收窄成可验证的不变式（[[Mohabi-OSDI26]]）**。三条“结构性事实”让进程内沙箱成为可能：站点隔离已保证本进程无其它站点秘密（于是**只需 write-only**）；**所有 JIT 共享同一个指令发射后端**（MacroAssembler x86-64 backend 上次大改是 10 年前），它天然是所有 JIT 优化的收窄点；WebIDL 代码生成器是跨边界数据的唯一必经之路。
6. **把硬边界换成策略判断（[[OpenHands-MLSys26]]）**。隔离从「框架强制」降为「部署选项」，与之交换的是组件不再需要为真实环境开例外（V0 里为此出现了本地版 MCP 与原生工具的重复实现）；代价是安全判定变成一次模型调用——判据与被判定的内容同源，且判定失败不告警、只是少了一道拦截。这是本轴唯一一个**把边界变弱以换可组合性**的手法，其余六种都在重新分配已有的隔离能力。
7. **把多个不同强度的边界垂直叠加（[[WasmServerless-NSDI26]]）**。Wasabi 不选边，而是三层同时用上：Wasm SFI 管租户间内存、线程级 cgroup 管 CPU、外层容器充当「第二道墙」并保留与平台控制面的互操作，并给出四种可部署档位（跨用户共享 / 同组织 / 同应用 / 同函数）。两个细节值得单独记下：一是**边界在时间维度上被收紧到极短**（每请求重建执行上下文与 cgroup，约 1 ms 固定开销），这与 [[Holmes-ProcessSnapshot-OSDI26]]「复用整个 VM 快照」、[[Arca-OSDI26]]「把续延当作可廉价重建的对象」在方向上一致——都把「状态泄露」当成比「重建成本」更大的风险；二是**共享反而扩大了 TCB**：多个租户的模块共享同一个 multiplexer，一个 runtime 0-day 就是跨租户事件，而论文只给了设计层面论证（无 red-team、无攻击实验），与 [[Mohabi-OSDI26]] 把 TCB 从 784K 行压到 7.2K 行的取向正好相反。

**观察者的位置谱系**：独立 VMM（LibVMI/KVMI，**5.15×–37.6×**）→ 同 VMM 兄弟虚机（[[GoodKit-OSDI26]]，≤ **1.06×**）→ 被授权的上层 hypervisor（[[NestedSEV-OSDI26]] passthrough，快 **0.5%–28%**，代价是“L1 必须可信”）→ 同 VMM 进程内插桩（无隔离）→ guest 内 agent（同故障域）→ 盒外黑盒扫描（[[GPU-CC-Security-MLSys26]]，既无隔离也无内部可见性，只能靠 16 MB BAR0 逐 4 字节的返回模式推断边界）。其中 passthrough 本质是“由架构提供的 VMI 原语”，GoodKit 则是“不改 hypervisor”的通用替代路径。

---

## 跨论文对比与演进张力

### 1. 共识：信息可见性是嵌套虚拟化的基本货币
[[Janus-OSDI26]] 让 L0 看见 L2 的物理布局（换来 PML 与零中间页表），[[NestedSEV-OSDI26]] 让 L0 **绝不**看见 L2 的密钥与状态，[[GoodKit-OSDI26]] 让观察者看见 target 的选定区域（换来原生速度）。目标互不相容，但**手法惊人相似**：Janus 的 **GPA 分离**与 Nested SEV 的**排他 GPA 分配**都是“给某类访问划出专属、不重叠的地址区间”——一个为让 PML 把 `GPA_L2` 反查成 `GPA_L1`，另一个为让 RMP check 在 ASID 相同时仍能区分页归属。**用地址空间结构编码信任关系**可能是嵌套虚拟化最可复用的设计模式。

### 2. 张力一：观察者一旦进入关键路径，可用性就依赖观察者不崩
GoodKit 的活例子很刺眼：**两个观察者就能让 target 卡死**——每个观察者紧循环持有 rwlock 读锁，而 Linux 的 rwlock 不在读写间保证公平，写者（target）饥饿；必须加 mutualizer（按数据结构分 worker、批量遍历、轮间 sleep **20 µs**）才恢复到约 **35K 线程创建/秒**。作者又承认观察者持锁后崩溃会让 target 永久阻塞，缓解方案仍是 future work，并把“是否遵循完整加锁顺序”推给观察者开发者；[[NestedSEV-OSDI26]] 则干脆把 DoS 与**控制流操纵显式排除出威胁模型**。两者都说明：**当隔离是为了“看得见”时，观察者的故障语义必须与 target 的可用性一起设计**。

### 3. 张力二：证据强度与工程量之间没有免费午餐
本批工作为“我的边界是对的”提供了六种强度不同的证据，按从强到弱排列（代价并不与强度单调对应：最强的要求把组件解耦成标准接口，最弱的只需扫一遍寄存器）：**形式化/有界模型检验**（[[jwmalloc-OSDI26]] 用 VSync 在弱内存模型下探索所有交错，能秒级复现“根节点无兄弟却被当兄弟访问”的越界读，但只在缩小参数与测试 client 内成立，且需先把组件解耦成标准 `malloc/free` 接口）> **指令级验证器**（[[Mohabi-OSDI26]] 的 991 行 validator + 1,894 行生成解码表，但验证器自身未被验证、Fadec 是第三方解码器）> **录制—重放等价**（[[muUSB-OSDI26]] 的 duck typing 式轨迹等价，上限等于被录制的 gold driver 质量，变异录制自认“不 sound 但够用”）> **声明式声明 + 部署验证**（[[USEC-OSDI26]] 的 opt-in capability 集，零额外开销但审计责任全转移给部署方）> **仿真—孪生迁移**（[[CSLE-MLSys26]] 在孪生里辨识模型、在仿真里学策略、再回孪生验证，但孪生由作者自己搭、网络参数由作者自己取定）> **参数空间穷举扫描**（[[GPU-CC-Security-MLSys26]] 扫完 16 MB BAR0 得到 1,042 个非零字段，但这只是「可访问性计数」，不是「可利用性」证据）。后两者代表另一类证据：它们证明的不是「边界是对的」，而是「边界被观测到了」——一个把参照系换成自己搭的孪生环境，另一个把安全判断降级成可复现的计数。

[[USEC-OSDI26]] 的取舍最需被点名：它把“过度 mediate 导致应用挂掉”（可见故障）换成“漏声明导致完全无 MAC”（静默漏洞）。工程上理性（Oracle 明确声明 ACFS 不支持 SELinux，一 enforcing 就挂），但这意味着“USEC 提供 SELinux 级保护”在证据上**未闭合**——策略行数少 10× 与开销低 3.4%–17.1% 都能在保护更弱的前提下成立。

### 4. 冲突：五个“非对抗”前提正在被市场当作安全边界使用
- [[Lamprou-Semisolates-OSDI26]] 明确声明目标是“日常错误与事故”，不是“主动恶意且了解 try 的组件”；但它在 agentic workflow 场景里极易被理解成安全边界，而 root 幻觉、`user.overlay.opaque` 处理、whiteout 语义、mergerfs 压平路径都可能成为绕过点。
- [[Mohabi-OSDI26]] 的 write-only 沙箱依赖**站点隔离**这一外部前提；一旦部署形态变化（同进程承载多站点、扩展进程、嵌入非浏览器宿主），假设失效就必须退回读写都限制，而 24% 量级的开销曲线是否仍成立没有数据。
- [[Osprey-OSDI26]] 的“零误预测”依赖 CO 这一**密码学性质**，而系统没有任何运行时检查能发现 CO 违反——一旦某个库违反，推测出的 trace 是错的，但系统**静默运行**（不崩，只是性能退化甚至失步）。
- [[OpenHands-MLSys26]] 的风险分级同样把“非对抗”当日用假设：默认为本地执行等同于可控环境，而真正需要隔离的场景（恶意代码、被工具输出注入的 agent）恰恰是它默认不隔离的那一类；更弱的一环是判定器——让 LLM 给动作打风险分，等于把判据放在与 payload 同一上下文里，注入一旦成功就同时改掉了动作与对它自己的评级。
- [[WasmServerless-NSDI26]] 把“非对抗”换成另一种形式：它的四种隔离档位（跨用户共享 / 同组织 / 同应用 / 同函数）把“跨用户共享是否安全”当作平台可声明的配置，而安全性实际上取决于 Wasm runtime 自身没有 0-day——共享的 multiplexer 一旦被突破，SFI、threaded cgroup 与外层容器三道墙同时失效；论文只给了设计层面论证（无 red-team、无攻击实验），也没有量化“一个 runtime 0-day 的影响半径”。

共同结构是：**把关键假设外包给上游（内核、部署形态、密码学库），自己只保证“假设成立时正确”**。这不算缺陷而是必然交换，问题在于评估普遍缺少“假设失效时会发生什么”的曲线；相对地，GoodKit 虽把 VMM 与 hypervisor 都放进 TCB，却至少把隔离边界的降级（从“两个 VMM 进程”缩到“同进程内两个 guest”）摆在了台面上。

### 5. 与机密计算证明路径的对照：从“证明可信”到“划定可见”
ATC 2026 的机密计算工作集中在**证明与密钥路径**——同名但不同事的 [[Janus-ATC26]] 处理弹性后端下远程证明的接入延迟（逐连接 RA-TLS 需 85–100 ms）；OSDI 2026 的 [[Janus-OSDI26]] 处理的是**跑起来之后谁看得见什么**。两者是一条栈的两端，都指向同一现实：机密计算的瓶颈正从“密码学开销”转向“信任域与可见性配置”。一个具体交汇点是 GoodKit 未讨论的延伸问题——**其映射模型在 SEV/TDX 下直接失效**（机密虚机恰恰不允许 hypervisor 读其内存），此时出路只有 Nested SEV passthrough 那种“由架构显式授予可见性”的机制，或让观察者本身也进入同一 TEE。

---

## 开放问题与批判

1. **观察者的故障语义缺少形式化**。GoodKit 需要“观察者崩溃后由 VMM 代释放锁”，Nested SEV 把 DoS 排除出威胁模型，μUSB 用“失败即安全（halt → reset → 重试一次）”回避恢复逻辑。没有任何工作给出“一个会持有 target 锁、会读 target 内存、自身可能被攻陷的外部组件”的**隔离与故障原子性证明**——这是 [[Formal-Verification]] 与系统设计之间最明显的空白。
2. **记录式与声明式边界都缺少完备性判据**。μUSB 的变异录制只要求“变异轨迹同构”（N≥10），USEC 不做 capability 集的完备性推断，Mohabi 的净化层“只实现了有限的边界检查”。三者提示同一需求：**边界完备性的可度量指标**，而目前连“应该测什么”都未统一。
3. **同构内核假设限制了 VMI 的可迁移性**。GoodKit **不实现 RCU 同步**——现代内核越来越多结构走 RCU（进程列表、VMA、dentry 缓存），而它自己的“遍历进程列表”用例在更高版本内核上正是 RCU 保护的；15 条策略跑在 target 与 observer **同一 kernel image** 上这一事实，恰削弱了“观察者 guest OS 无关”的卖点。
4. **性能结论对 L1 hypervisor 形态高度敏感**。同一负载在 BitVisor 上开销 **0.4%–6.8%**、Xen 上 **34%–40%**、KVM 上 **10%–22%**；而 BitVisor 只支持单 VM，无法展示 Nested SEV 最重要的“多 L2”能力，论文也**没有 L2 数量的扩展性实验**。
5. **硬件绑定即战略风险**。Janus 的 VMFUNC、#VE、PML 在 AMD/NPT 体系上没有一一对应物；Nested SEV 的 VMSA 反向 CRC-32C 依赖**逆向出的未公开硬件行为**，AMD 一旦改算法就会以“启动直接失败”崩掉。两者都把可移植性押在单一厂商的指令集演进上。
6. **隔离边界的“经济性”尚未被建模**。观察者的 CPU 开销被反复量化，但内存占用与带宽几乎没有（GoodKit 未报告观察者内存与连续 `mmap` 对宿主碎片、NUMA 放置的影响）；USEC 只有单一笔记本数据却宣称 **800 万**端点。对大规模部署而言，“每隔离域的成本”比“单次操作延迟”更可能成为采纳障碍。
7. **“可访问”与“可利用”之间没有桥**。[[GPU-CC-Security-MLSys26]] 把隔离强度量化成 99.78% 归零，但剩下 1,042 个字段的语义未知（且归零本身也构成混淆，分不清“未映射”还是“被保护”）；而它的计时信道证据也只停在 4,394 个样本的双峰分布上，没有端到端信息恢复实验。[[CSLE-MLSys26]] 同理：仿真到孪生只差一点，而孪生本身是作者按经验参数搭的。两者共同说明，当目标不可插桩时，我们能拿到的只是“边界被观测到了”而不是“边界按预期工作了”——中间差的正是这套方法尚未提供的定量判据。
8. **边界只覆盖「记录在案」的资源类型**。[[SpareCPU-NSDI26]] 把一个被长期忽略的缺口量出来了：cgroup 按时间片计费、调度器也只看就绪线程，于是**在替别人处理中断的核，从隔离机制视角仍然是 idle**；而容器网络每包穿越一对 veth 与网桥，使中断量达裸机 NIC 的 **3 倍**，直接兑现成 Memcached P99 **+33%**、MySQL **+22%**。这意味着「已隔离」与「未被隔离」之间缺一张**资源类型清单**：CPU 时间、内存、页缓存、LLC、中断、带宽各自归属于哪个边界、由谁记录。现有工作要么假设“资源就那几类”（cgroup / microVM 体系），要么只能事后靠延迟膨胀反推（本文的 ACBF），没有一份可审计的归属表。
