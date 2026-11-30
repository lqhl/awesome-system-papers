---
type: paper
title: "KubeDirect：绕开 API Server 瓶颈，让原生 Kubernetes 撑住 FaaS 突发扩容"
full_title: "KUBEDIRECT: Unleashing the Full Power of the Cluster Manager for Serverless Computing"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-qi.pdf]]"
source_md: "[[nsdi2026-qi.md]]"
tags: [kubernetes, serverless, control-plane, message-passing, state-consistency]
updated: 2026-11-30
---

# KubeDirect：绕开 API Server 瓶颈，让原生 Kubernetes 撑住 FaaS 突发扩容

> **原题**：KUBEDIRECT: Unleashing the Full Power of the Cluster Manager for Serverless Computing

## 核心问题与洞察

FaaS 平台的冷启动不只取决于容器本身（亚秒甚至亚毫秒级），还取决于集群管理器的控制面。作者在 80 节点 Kubernetes 上做端到端扩容延迟分解（§2.2，图 3a），结论很清楚：**各控制器的内部逻辑只要几十到几百毫秒，但把对象传给下一个控制器要花掉大部分时间**。元凶有三（§2.2）：平均每个对象 **17 KB** 的交换量、序列化/反序列化、以及持久化到 etcd。为避免打爆 API Server 与 etcd，Kubernetes 对每个控制器做 **API 调用限流**；放宽限流会导致稳定性问题，而**批量化只是绕开限流器、并不减少 API Server 与 etcd 的真实负载**。Kubelet 之所以可扩展，是因为它只负责本节点的 Pod 子集。

需求侧的压力（图 3b）：Azure Functions 生产 trace 在保守的 10 分钟实例保活策略下，**一分钟可达 16K 次冷启动**，远超默认 Kubernetes 控制面的能力。而扩容发生在请求处理的关键路径上，多出的请求只能排队等实例就绪。

既有方案（Dirigent 等）选择 **clean-slate 重造 FaaS 平台**，代价是丢掉 Kubernetes 生态：调度与路由要重写，Istio 这类依赖 API pub-sub 的扩展无法开箱集成（§1）。本文的核心主张是**不必二选一**，其立足点是观察到 **narrow waist**（§1、图 1–2）：Autoscaler → Deployment 控制器 → ReplicaSet 控制器 → Scheduler → Kubelet 这五步在 Knative / OpenFaaS / Fission 里 **都必然存在**且拓扑一致；上游是平台特定控制器（离线配置，最终被规约到 Deployment API），下游是只读 Pod API 的数据面负载均衡组件。上游离线、下游只读，意味着 narrow waist 既是**延迟的唯一主要来源**，又是一块可以独立优化而不破坏外部兼容性的干净切面。

**为什么可以不要 API Server**（§2.3，两点洞察）：
1. **它承诺的持久化在 narrow waist 内是多余的**。步骤 ①② 是 level-triggered——每次循环重算期望副本数，不需要记住上次决定；步骤 ③④ 处理的是**尚未实例化的 Pod**，它们只声明资源需求、没有绑定物理资源、没有副作用，故障时天然可被替换。
2. **它承担的冲突消解在串行结构下是多余的**。每一阶段只有**一个写者**、每个对象只传给**一个读者**（一个 Pod 只对应它被分配到的那个 Kubelet），一对一消息传递不会冲突。

第二层洞察针对「绕过之后照原样传对象」这个 strawman：绝大多数 API 调用只改**少数属性**，其余是从父对象模板复制的静态内容。于是把动态属性与静态属性解耦，**消息里只传 delta**，接收端在内存里物化出标准 API 对象——消息从最多 17 KB 降到 **≤64 B**（§3.2，图 5）；消融显示「传完整对象」比这个方案慢 **20%–35%**（§6.3，图 14）。

## 核心设计

集成方式是**给每个控制器加一对 ingress/egress 模块，与原有 API pub-sub 通路平行运行**（§3.1，图 4）：相邻控制器之间建一条 TCP 双向链路，下行链路送期望状态，上行链路回送缓存失效等反馈信号。egress 拦截出站对象并转成 KdMessage，ingress 用动态物化把它合入本地缓存、透明触发原控制循环。**每个控制器改动约 150 行**（§5）。

### 1. 动态物化与最小消息（§3.2）
消息是 `{objID, dict[KdKey, KdValue]}`，value 可以是字面量（动态属性）或**指向另一个对象某个静态属性的外部指针**。图 5 的例子是 Scheduler → Kubelet：只带 `spec` → 指向 `replicasetY.spec.template.spec` 的指针，以及 `spec.nodeName: "worker1"`；Kubelet 从本地缓存取 ReplicaSet 模板即可拼出完整 Pod。因为 Kubernetes API 有明确 schema，控制器用反射解码消息，从而保持松耦合；握手协议（§4.2）允许新控制器插入 narrow waist（例如放在 Scheduler 之后设置节点相关的变量）。

### 2. 分层 write-back cache：本文真正的技术核心（§4.2）
没有 API Server 就没有 single source of truth，而控制器又是**异构状态机**（会各自主动改状态、且部分操作非幂等），所以 Chain Replication 的 fast-forwarding 直接照搬会出错。论文给了两个反例（§4.1）：
- **Anomaly #1**：Kubelet 断连期间因资源竞争驱逐了一个 Pod；Scheduler 重连后发现 Pod 不见了，fast-forward 重新下发，Kubelet 于是用一个**不同的 IP** 重新实例化这个已被终止的 Pod——违反 Pod 生命周期约定。
- **Anomaly #2**：Scheduler 崩溃重启后只连上部分 Kubelet，某个 Pod 同时存在于上游 ReplicaSet 控制器与不可达 Kubelet 的缓存中、却不在 Scheduler 里；上游 fast-forward 后 Scheduler 把它调度到另一个节点。

从这两个反例得出关键结论：**状态可以沿 narrow waist 被下游修改，因此下游才是 source of truth**（与 CR 恰好相反）。于是把 narrow waist 建模成**分层 write-back cache**：上游机会式地把写下发（下游确认但不保证落地，可能被主动取消或被动失败），下游的变更则作为**缓存失效**回灌上游。这在实践中可行，因为控制器本来就对异步通知（无论是缓存失效还是 API Server feed）容错，会持续把观测状态 reconcile 到期望状态。

两类失效：
- **Hard invalidation**（图 6 的握手协议）：上游断开重连时触发，**原子地**把上游状态重置为下游状态。下游作为 server 立刻发完自己的状态就算完；上游有两种模式——**recover**（崩溃重启、本地状态为空，直接采用下游状态）与 **reset**（本地非空，需计算 change set：下游也有的对象就覆盖并标脏，下游没有的标为 invalid 但**不立即删除**、只是对控制循环隐藏，等价于已删除）。标记集合随后通过 soft invalidation 向更上游传播；因为 soft invalidation 是尽力而为的，任何上游崩溃时都会「用硬方式」重新拉一遍状态，于是变更必然收敛。reset 模式还做了两轮优化：第一轮只要版本号，第二轮才交换 change set。
- **Soft invalidation**：在线且连通的一对控制器之间增量同步下游状态变化，实现方式与正向消息复用同一套动态物化。实测一跳 **0.5–1.2 ms**（§6.3）。

一对多的特例（Scheduler → 全部 Kubelet）需要额外保证原子性：并发建连 + 一个宽限期，超时未响应的节点被标为 invalid 并排空其上的 KubeDirect 托管 Pod（即 cancellation）。这条设计同时给出**统一的失效恢复**：网络断连在 reset 模式下一轮握手修复；控制器崩溃需两轮（先用 recover 对下游、再用 reset 对上游），按「下游优先」的顺序自然扩展到多点故障。代价是并发故障下可能多跳，作者认为 narrow waist 很浅所以不成问题。

### 3. 生命周期：Tombstone 与三种终止（§4.3）
Pod 从 Pending → Running，中途可进 Terminating，而 **Terminating 不可逆**——这与可自由回滚的 provisioning 语义冲突：provisioning 时 reset 丢 Pod 相当于 Pending→Terminating，无害；termination 时 reset 却可能把「已被认为在终止」的 Pod **复活**。反过来说，**终止是幂等的**（要么删掉一个存在的 Pod、要么无操作），恰好符合 CR 的前提。所以引入 narrow waist 内部专用的 **Tombstone** 对象：只含 Pod ID，标记本次会话内尽力终止，并沿机会式转发管道做 CR 式复制；控制器在本地已无该 Pod 时可停止复制，并通过 soft invalidation 触发上游级联 GC。只有「Tombstone 复制到的所有控制器同时崩溃」才会丢失。
- **Downscaling**（异步）：ReplicaSet 控制器建 Tombstone 并向下复制，随后继续处理后续扩容请求，靠 Tombstone 避免抖动。
- **Preemption**（同步）：Scheduler 或 Kubelet 触发；Kubelet 在链尾所以不需 Tombstone。Scheduler 必须**阻塞等待下游失效信号**，因为可能有一个高优先级 Pod 的放置以前一个 Pod 的终止为前提。端到端 **6.2–13.4 ms**，对比标准 API 调用 10–35 ms（§6.3）。
- **Cancellation**：链路已断，只能把对应 **Node API 对象通过 API Server 标为 invalid**，Kubelet 看到标记后排空该节点上所有 KubeDirect 托管 Pod，Scheduler 则可安全假设这些 Pod 已不可逆终止。

### 4. 正确性与工程细节（§4.4、§5）
用 TLA+ 形式化验证（报告在技术报告里）。两条可讲的属性：**Safety**——若某个谓词在控制器序列的某个后缀成立，它最终会在所有上游成立；**Liveness**——narrow waist 无限多次、且足够长地处于全连通状态。独占所有权通过 Kubernetes admission control 守护 `replicas` 字段，外部写入被拒（注解等非关键字段不受影响）；Pod 因为直到最后一步都不可见而天然受保护。这一步顺带把 `Endpoints` 控制器也优化掉了——它只是 Pod 的只读变换，改成直接向 Kube-proxy 流式推送。HA 部署天然兼容（primary-backup 下领导选举保证了串行结构，新 leader 接管时跑一次握手）。

## 关键证据

平台（§6）：CloudLab **80 节点 xl170**（10 核 Xeon E5-2640v4 2.4 GHz、64 GB、25 Gbps）。基线做成 2×2 矩阵（图 8）以分离「控制面」与「沙箱管理器」两个变量：`K8s`/`Kd` 搭配原生 Kubelet，`K8s+`/`Kd+` 搭配 Dirigent 的沙箱管理器；端到端再叠 Knative 与 Dirigent 的编排器，得 `Kn/K8s`、`Kn/Kd`、`Dr/K8s+`、`Dr/Kd+` 四种组合，并与原版 Dirigent 对比。

- **Pod 维度扩容（§6.1，图 9）**：M=80、K=1、N 从 100 到 800。**Kd 比 K8s 快 3.7–16.9×**，**Kd+ 比 K8s+ 快 11.9–40.0×**。分解看：ReplicaSet 控制器提升**两个数量级**，Scheduler **一个数量级**；KubeDirect 的消息传递自身是**亚毫秒**，而 Kubernetes 的对应环节是 **10–35 ms**，因此控制面开销被压到只剩内部逻辑的 **≤10%**。一个反直觉的对照：`K8s+` 只比 `K8s` 快一点点——说明**沙箱管理器再快也没用，瓶颈在控制面**；只有控制面变快之后（`Kd+`）才能达到 Dirigent 那种亚秒级。
- **函数维度扩容（§6.1，图 10）**：K 从 100 到 800、每函数一个 Pod。Kd 比 K8s 快 **7.4–32.8×**，Kd+ 比 K8s+ 快 **22.7–59.8×**；单独看 **Autoscaler 提升 39.5–70.3×、Deployment 控制器 31.2–50.1×**。反面：ReplicaSet 控制器延迟反而**增加 60–350 ms**，因为按函数逐个扩容使批量化失效——但对端到端影响不大，被控制器间的流水掩盖。
- **节点维度扩展（§6.1，图 11）**：M 从 500 到 4000（Kubelet 用模拟器伪造），每节点 5 个 Pod，即 **20K Pod 在 30 秒内扩起来**；Scheduler 因要考察更多节点而显著变慢，KubeDirect 消息传递本身**只增加 ≤6%** 开销。注意沙箱管理器此时变慢，因为约 20K 并发 API 调用仍走 API Server——这是大集群 Kubernetes 的固有问题（官方建议上限 5000 节点）。
- **端到端 FaaS 负载（§6.2，图 12–13）**：与 Dirigent 相同的 trace（Azure Functions 30 分钟片段、500 函数、168K 次调用，用 `SQRTSD` 忙等模拟执行时长）。`Kn/Kd` 相对 `Kn/K8s`：**median（p99）slowdown 提升 3.5×（19.4×）**，**median（p99）调度延迟提升 26.7×（10.3×）**。`Dr/Kd+` 相对 `Dr/K8s+`：slowdown **2.0×（10.4×）**、调度延迟 **6.6×（134×）**，**与 Dirigent 性能相当**。附带效应：**冷启动次数减少 67%**——扩容变快减少了排队，Autoscaler 不再基于 inflight 请求数疯狂加副本。
- **失效与终止开销（§6.3，图 15）**：Autoscaler 与 Deployment 控制器因为 level-triggered 且幂等，**可以完全跳过缓存回滚**，开销可忽略；ReplicaSet 控制器与 Scheduler 都是次线性（前者批量交换 Pod、后者并行与 Kubelet 握手）。
- **Downscaling（§6.1 末）**：消息数量与扩容近似，因此特征类似，K 维度上 Kd 比 K8s 快 6.9–30.3×、Kd+ 快 16.8–45.2×。

## 隐含假设与批判性分析

1. **摘要的 26.7× 口径被抬高了**：§6.2 明确写着 26.7× 是 **median 调度延迟**（invocation 到被某实例开始处理的间隔），而用户感知的是 slowdown（端到端延迟/请求执行时长），那只有 **3.5×（median）/ 19.4×（p99）**。摘要写成 "reduce serving latency by 26.7×" 属于把最好看的那个指标套上了最宽的名词。
2. **对 Dirigent 的结论是「打平」而非「胜出」**：`Dr/Kd+` 与 Dirigent 性能相当。所以本文的实际贡献不是更快，而是**在保留 Kubernetes 生态的前提下达到 clean-slate 的性能**——这依然有价值，但摘要里 "similar performance as the state-of-the-art clean-slate platform" 容易被读成 KubeDirect 更强。
3. **节点维度的证据是模拟的**：M=500–4000 的实验中 Kubelet 用**模拟器代替**（§6.1），也就是 20K Pod / 30 s 这个最有冲击力的数字，其沙箱侧行为并不真实。真实 80 节点上的结论只到 800 Pod。
4. **只有 Knative 一个真实平台**：narrow waist 的普适性论断基于对 Knative、OpenFaaS、Fission 三个平台架构的分析（§2.1），但实现与评测只做了 Knative（外加移植 Dirigent 的编排器）。若某平台在 narrow waist 中插入额外控制器或让某一阶段变成多写者，串行假设就破。
5. **安全边界被整体绕过，作者自己划定为「可信租户」**（§7）：绕过 API Server 也就绕过了 authentication、authorization、admission control 三个阶段，唯一守卫是 admission control 对 `replicas` 字段的独占。此外，控制器之间是**裸 TCP 双向链路**，论文没有讨论 mTLS 与审计日志——在真实云里这会是安全评审的第一道关。Webhook 明确留作未来工作，意味着任何基于 webhook 的策略（配额、注入、校验）在快路径上都不生效。
6. **可观测性有缺口**：临时 Pod 在退出 narrow waist 前对外部控制器不可见，基于 API 的监控工具看不到 Pod 创建与调度这些中间事件（§7）。对一个被用来做**容量与弹性决策**的系统，这是实质功能缺失——自动扩缩容的策略常常依赖这些事件。
7. **Tombstone 的丢失只是「概率很低」而非有界**：终止是尽力而为的，只有当复制链上所有控制器同时崩溃才会丢，作者据此论证成功概率高，但**没有给多控制器并发故障下的 Pod 泄漏率**，也没有泄漏后的回收机制（可能靠上游 reconcile 兜底，但那依赖新 Pod 总是上游创建这个前提）。
8. **Liveness 假设偏强**：「narrow waist 无限多次、且足够长地处于全连通」——一次长期不愈合的分区就会让某段链路的状态无限期陈旧。论文把不规则失效的兜底归给上层 reconcile，但没测分区持续期间的扩缩容行为。
9. **评测口径未用标准化基准**：只用了一条 Azure Functions trace，没有用 [[SeBS]] 这类可复现的 serverless 基准，也没有测多资源（GPU/大内存）函数的调度、gang scheduling、或带依赖的函数链——而真实 FaaS 的这些形态会让 Scheduler 阶段的非幂等性更尖锐。
10. **成本与运维视角缺失**：没有量化 API Server / etcd 负载实际下降多少（只间接从 Kubelet 仍受限流推断「稳定性未受损」），也没讨论运维复杂度——部署不能作为 bolt-on 附加组件，必须按 narrow waist 逆序逐个替换控制器（§7），灰度期间两套控制面共存的一致性未做分析。

## 关联脉络

- **集群管理器谱系**：Borg / Omega / Twine / vSphere 到 [[Kubernetes]] 一路都是 state-centric API + 松散耦合控制器，但它们是为**长生命周期工作负载**设计的，编排开销可以摊薄——FaaS 的突发与短命正好相反。KubeDirect 的定位是把这条谱系延伸到 FaaS，而不是另起炉灶（对照 Dirigent 的 clean-slate 路线）。
- **共识与复制**：直接借用了 Chain Replication 的串行结构，但指出控制器是**异构、会主动改状态的机器**而备份只是复制，因此必须改用分层 write-back cache + 主动失效。这套「把全局一致性问题降为成对一致性问题」的思路与 [[Consensus-Protocols]] 里按拓扑削减协调范围的路线同源；Tombstone 则是把「终止的幂等性」当作可 CR 复制的特例来利用。
- **与同批工作的结构性对照**：[[Fractal-NSDI26]] 面对同一个「模块化 vs 效率」张力，但接缝选在数据流的**子图边界**上，用字节级进度换取 exactly-once；KubeDirect 的接缝是控制流的 **narrow waist**，用成对失效换取消息传递自由。两者共同的方法论是**先找到一个足够窄、且与外部语义解耦的接缝，再在那里做最小改造**，而不是 clean-slate 重写。
- **Serverless 栈的其他层次**：[[WasmServerless-NSDI26]] 解决的是函数运行时的隔离效率与互操作，[[HydraServe-NSDI26]] 用模型预分发与冷启动阶段重叠压低 Serverless LLM 的冷启动——两者优化的是**单个实例从创建到可服务**的路径，KubeDirect 优化的是**从「决定要 N 个实例」到「N 个实例被创建出来」**的这段控制面路径。三者叠加才能覆盖完整的冷启动链路；这也说明为什么 KubeDirect 的收益在 `K8s+`（沙箱已优化但控制面没优化）上几乎为零——优化错了层次就没有收益。
- **可靠性视角**：[[OperatorReliability-NSDI26]] 用 412 起真实故障刻画了 Kubernetes operator 的可靠性来源，正好为 KubeDirect「把 operator 之间的协调从 API Server 挪到直连」这一改动提供了风险参照面——控制面语义一旦偏离 Kubernetes 约定（例如 Terminating 不可逆），会被生态里大量既有 operator 放大成真实故障；本文为此专门设计 Tombstone，是这类工作的必要动作。
- **可复用的判据**：本文最有迁移价值的一点是 §7 末尾给出的两个前提——**分离式集群状态**与**控制面依赖是串行的**。前者让状态可以被分片持有，后者让协调退化成成对问题。任何想做「去中心化控制面」的系统都可以先用这两条筛一遍：如果不满足串行依赖，write-back cache 的失效语义就不再成立。
