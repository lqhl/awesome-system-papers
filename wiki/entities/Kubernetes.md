---
type: entity
title: Kubernetes
kind: system
aliases: ["Kubernetes", "K8s"]
tags: [container-orchestration, cluster-scheduling, autoscaling, serverless, resource-management, scheduling-granularity]
updated: 2026-11-30
---

# Kubernetes

**Kubernetes**（常简称为 **K8s**）是开源容器编排与集群资源管理平台，提供声明式控制面（CRD / Controller）、节点代理（Kubelet）、调度器扩展框架（Scheduler Plugin）、命名空间隔离及水平自动扩缩容（HPA）等核心原语。它既是云原生预置资源与弹性调度系统的扩展底座及关键对比基线，也是多篇容器隔离、迁移、推理缓存与性能回归研究的核心基础设施语境；在 MLSys 2026 它又多了两个位置──超大模型训练系统的部署底座（[[AXLearn-MLSys26]] 的 slice 级热替换）与**被绕开的编排层**（[[Matrix-MLSys26]] 宁可把控制流序列化成消息也不愿外接 Kubernetes Jobs）。

NSDI 2026 又给它添了三个位置，而且都是「作为被度量的对象」而不是「作为被改造的主体」：**被切断消息层的控制面**（[[KubeDirect-NSDI26]] 直接把控制器之间的 API Server 换成成对直连，并给出「只换快沙箱管理器几乎不提速」的 2×2 对照）、**管理面可靠性的母体**（[[OperatorReliability-NSDI26]] 在 13 个官方或厂商维护的 operator 上手工判读 412 起已关闭 issue，**52.2%** 的故障来自 operator 的对外交互而非内部逻辑）、以及**核级收割的宿主**（[[SpareCPU-NSDI26]] 用自定义调度器与 Harvest QoS class 把「哪些核可被收割」变成可声明的属性）。三者合起来把 OSDI 2026 那句「K8s 的抽象不够用」从判断变成了可计数的量。

---

## 系统定位与扩展切入点

结合 Wiki 相关论文与概念页（Cluster-Scheduling、Autoscaling、Resource-Oversubscription、Serverless-Cold-Start），Kubernetes 在云原生系统研究中的主要切入点包括：

1. **声明式控制面与调度器扩展**：借助自定义资源（CRD）控制器与 Scheduler Plugin 机制，可在不改动核心控制面与 CNI 网络栈的前提下引入跨层资源池管理、超卖感知装箱与自定义 Pod 生命周期状态机。但 OSDI 2026 [[vBOIDs-OSDI26]] 表明，这套扩展点**只能改「把 Pod 放哪个节点」，改不了「Pod 内多少个线程上多少核」**——后者需直接改内核调度器，说明调度器扩展点的层次比通常假设的浅。NSDI 2026 进一步把这条线分成两半：[[SpareCPU-NSDI26]] 证明调度器插件**可以**表达「哪些核可被收割」（Harvest QoS class 声明「类型 / 总核数 / 最多可共享几核」），但真正把整核在 **30 µs** 内改属的活必须靠内核模块与两阶段亲和完成，调度器只能发意图；[[KubeDirect-NSDI26]] 则从另一个方向证实扩展点很浅——narrow waist 上能改的只是**控制器之间怎么传消息**，对象语义、admission、审计这些必须原样保留（一旦绕过 API Server，authentication / authorization / admission 三段同时失效，论文只能把安全边界改成「可信租户」并把 webhook 列为未来工作）。
2. **节点级生命周期与 `cgroup` 资源隔离**：Kubelet 负责 Pod / container 两级 `cgroup` v2 树创建与动态配额下发，其节点侧执行路径直接影响并发冷启动延迟及预置容器的资源隔离精度。但 [[vBOIDs-OSDI26]] 同时指出 `cfs_quota_us` 只有时间维度、没有空间维度（quota=2.0 可在 100 核上跑 20 ms），[[vBPF-OSDI26]] 则选择绕开 cgroup 另建正交命名空间，说明 **cgroup 作为唯一多租户边界的前提正在被放弃**。
3. **单层弹性基线（HPA）与多租户边界**：Horizontal Pod Autoscaler（HPA）常作为标准单层自动扩缩容对比基线；Pod 抽象、Sidecar 模式与命名空间（Namespace）则构成云上弹性服务运行与隔离的基本假设。OSDI 2026 多篇工作（[[SPADE-OSDI26]]、[[PIMS-OSDI26]]、[[RobustRL-OSDI26]]、[[LibDSE-OSDI26]]）进一步把 **replica 数、drain/PDB、容器启动**分别确认为供给、维护与恢复三个维度上的粒度天花板。NSDI 2026 补上两条 HPA 的结构性缺陷：[[WasmServerless-NSDI26]] 直接点名 HPA **既不能缩到 0、metrics 采集间隔又只有 10 s**，于是它绕过并发数改用「在飞请求声明的资源需求之和」每秒重算（并在真实轨迹上把 pod 创建次数压低 **>98%**）；[[Galileo-NSDI26]] 则给出单信号的后果——Autothrottle 在 Alibaba trace 上 **T=32 min** 已破 100 ms SLO，直到 **T=36 min** 才从累计违约样本里「看见」环境变了，说明只看延迟与利用率的控制器在原理上只能事后反应（对策见 [[Microservice-Systems]]）。

---

## 扩展点的层次：非侵入式控制面与 Kubelet 补丁
### 核心实现与基准对比：[[Unipool-ATC26]]

[[Unipool-ATC26]] 直接基于 **Kubernetes** 与 [[Kata-Containers]]（Azure Linux 3 VM、containerd 2.1.6、Kata 3.19.1、Cilium 1.16.5）实现跨层统一预置资源（PPR）管理系统，并在仿真评估中将 Kubernetes HPA 作为代表性单层对比基线：

- **三处非侵入式原型扩展（§4）**：Unipool 无需修改 CNI 网络、容器运行时内核、镜像格式或其他控制面组件，仅对 Kubernetes 栈做三项扩展：
  1. **PPR Controller**：监听自定义资源 `PreProvisionPool`（CRD），通过注解驱动 Pod 在 `pending → booting → active` 三态间流转，负责池规模计算、驱逐感知激活及 VM 扩缩容。
  2. **Kubelet Patch**：在状态切换时动态更新 [[Kata-Containers]] 的 Linux `cgroup` v2 配额——`booting` 阶段分配启动包络（250 millicores、256 MiB），`idle` 预置阶段收紧为空闲包络（100 millicores、64 MiB）以满足最小资源预留（MRR），`active` 激活时恢复用户请求的完整配额。
  3. **Scheduler Plugin**：基于到达压力（AP）感知的超卖视图而非原始 Pod 请求进行装箱调度，将调度记账与运行时 cgroup 执行彻底解耦。
- **单层 HPA 局限与量化对比（§2.3–§2.4、§5.3）**：论文回放生产轨迹指出，Kubernetes HPA 等单层方案无法感知上下层间的空闲预置状态，难以跳出“部署延迟 vs. 资源浪费”的权衡困局；在 24 小时 FaaS + CaaS 混合轨迹大规模仿真中，Unipool 相比 Kubernetes HPA 将 FaaS 平均部署延迟降低 **20.9%**、冷启动次数减少 **24.4%**，将 CaaS 平均部署延迟降低 **71.4%**、冷启动次数减少 **72.4%**。

### 其他集成位置：拓扑、Sidecar、迁移与回归样本
| 论文 | 关联方式 | 核心内容 |
| :--- | :--- | :--- |
| [[XCG-ATC26\|XCG]] | **Pod 两级拓扑支持与 Kubelet 适配** | 将 XCG domain 深度设为 2 以支持 Kubernetes **Pod / container** 两级 `cgroup` v2 组织（域根对应 Pod 边界、子目录对应容器）；同时指出由于 XCG 改用目录 `ioctl` 配置且不生成传统属性文件，Kubelet 需适配新接口或回退原生路径 |
| [[HybridFaaS-ATC26\|HybridFaaS]] | **Serverless 执行底座与 Sidecar** | 基于 Knative 构建 GPU Serverless 推理系统，并将每卡本地调度器中的 Batch Generator 作为 Kubernetes **sidecar** 容器运行 |
| [[SwiftBaton-ATC26\|SwiftBaton]] | **调度驱动的迁移需求背景** | 以 Kubernetes、Borg 等调度器为提升资源利用率或应对维护缩容而频繁迁移有状态容器的云平台场景为研究动机 |
| [[CacheFS-ATC26\|CacheFS]] | **多租户基础设施隔离边界** | 其云推理缓存集群内部控制面与数据面采用明文传输，当前依赖 VPC 与 Kubernetes 命名空间提供多租户基础设施隔离边界（§6.3） |
| [[Scalpel-ATC26\|Scalpel]] | **开源回归实证样本** | 将 Kubernetes 纳入 11 个主流开源服务端项目的 98 例真实性能回归实证调研，并指出其完整基准套件动辄耗时 4 至 24 小时以上，难以在每次提交后执行 |

---

## 抽象检验：Pod、配额与 drain 的三重不够用

OSDI 2026 里 Kubernetes 的出现频率高于前一批，但**角色发生了降级**：它几乎不再是被改造的智能主体，而主要作为**部署外壳（deployment substrate）**、**调度性能上限的替身**或**被绕开的抽象**。这一转向本身构成最明确的判断——**K8s 提供的三个核心抽象（Pod、`cfs_quota_us` 配额、node drain）在 2026 年的规模与粒度下都已不够用**。

| 论文 | 关系 | 涉及组件/形态 | 核心发现与量化结果 |
|---|---|---|---|
| **[[vBOIDs-OSDI26]]** | 抽象粒度批判 + 端到端验证平台 | Google Online Boutique，Docker 容器 vs Firecracker，Linux 6.15 | 标准部署暴露 **359 个**宿主机可见调度单元，vBOIDs 降到 **31 个 BOID**（2 BOID/pod）；未绑核时 **p95 超过 4,000 ms**，vBOIDs 与手工绑核都保持 **p95 < 500 ms**；并指出 `cfs_quota_us` 只做时间隔离，quota=2.0 的容器可在 100 核上跑 20 ms |
| **[[Chai-Serverless-Batch-OSDI26]]** | 调度基线 / 被绕过的编排层 | Spark-on-K8s **3.2.0**，30 节点 Xeon Platinum 8163（96 核） | 把 task 粒度细化的直接障碍是「会把集群调度器（K8s）打爆」，因此用 Slots Ring 把调度关键路径从 $O(M\cdot N)$ 降为 $O(1)$ 并**用环大小充当全局并行度旋钮**；生产回收蚂蚁集群 **26.8%** CPU |
| **[[Li-Heterogeneity-Hyperscale-OSDI26]]** | 被替代的驱逐机制 | 阿里 ASI 生产 AI 集群调度器 | 自研 IPC 已稳定运行数年、决策 <2 分钟，两月回放使未满载节点数降 **20.2%**，**替换了会随机扩散被驱逐任务的 K8s 原生 eviction** |
| **[[PIMS-OSDI26]]** | 维护域粒度批判 | K8s `drain` + PodDisruptionBudget | K8s 的 drain/PDB 是**单集群视角**下的同一问题；PIMS 把它抬到车队与故障域粒度并引入跨团队契约，将维护容量缓冲压到 **3%** |
| **[[SPADE-OSDI26]]** | 「供给」语义错配的典型案例 | Kubernetes **v1.31** + Spark 3.5.3，51 台 `m1.xlarge`（50 worker × 2 executor = 100 executor） | 在 Spark-on-K8s 中「供给」不是改机器数而是**改 stage 并行度上限**；并记录 K8s 上 **Spark dynamic allocation 有挂起 bug**，所以每作业硬限 25 executor——编排层的缺陷直接变成调度器的结构性约束 |
| **[[OpenTela-OSDI26]]** | 被判定不可用的联邦方案 | 生产对比：Slurm（Bristen/Clariden）vs Kubernetes（Breithorn，GH200） | 「换成 Kubernetes 不现实」：既有作业依赖拓扑感知调度与原生 MPI 启动；另开 K8s 分区能避开干扰，但会把稀缺 GPU **刚性二分**，一边闲置一边排队。三子集群行政独立、同属一个 OpenTela 网络（集群内延迟 <1 ms） |
| **[[RobustRL-OSDI26]]** | 恢复延迟的归因对象 | K8s 调度 + 容器启动 + 依赖安装 | 重启分解显示 **restart instance（容器启动、依赖安装、K8s 调度）**是主要成本，RobustRL 直接省掉这一段，整体重启效率为 ByteRobust 的 **1.5–1.7×** |
| **[[LibDSE-OSDI26]]** | 故障恢复的瓶颈位置 | AWS/自建 K8s，kill 一个事件节点 | 真实故障下推测与非推测恢复都约 **10 s**，**瓶颈是容器编排而非协议**；模拟故障（不重启容器）下延迟尖峰仅数百毫秒，2PC 中止率仅提高 **0.3%** |
| **[[LogDrive-OSDI26]] / [[WriteGuards-OSDI26]]** 等 | 纯部署外壳 | AWS EC2 m6g.xlarge + K8s + EBS；TiKV 集群滚动升级 | LogDrive 的跨 AZ/跨区域实验（us-east-1 约 60 ms、eu-east-1 约 120 ms）与 WriteGuards 的滚动升级均以 K8s 为默认载体，**K8s 的调度语义未参与任何设计决策** |

此外，[[vBPF-OSDI26]] 明确选择**不复用 cgroup** 而另建与 cgroup 正交的层级命名空间（遵守 `clone`/`unshare`/`setns` 惯例并与 runc、K8s 集成），理由正是「安全控制与资源管理解耦后才能表达 sidecar 与应用各用不同 tracing 规则」——这是对「K8s 的 cgroup 层级是唯一的多租户边界」这一假设的直接否定。[[MwaitSched-OSDI26]] 从更底层解释了超卖为何做不上去：K8s 对 CPU 的声明是 vCPU 粒度的名义量，而超卖的真实约束是 `mwait` 空闲在宿主不可见所造成的干扰，与利用率解耦。[[kSTEP-OSDI26]] 则给出了一个反向提醒：以 K8s 为底座的实验结论会被调度器策略 bug 污染（CoreOS 报告 50% Web 应用性能损失、某生产 Hadoop 集群每周 30% 节点挂起，§1），其 `tick_until` + 确定性 trace 可用于验证「CPU 配额与亲和性语义是否真被调度器尊重」。[[Janus-OSDI26]] 与 [[Mimesys-OSDI26]] 分别在安全容器部署形态与 VM 共置轨迹合成中把 K8s 当作不言自明的前提。

### 四个结构性缺口

1. **Pod 是「部署单元」却不是「调度单元」**：Pod 内并发线程数由应用决定，宿主机看到的是 500+ 个可调度线程（[[vBOIDs-OSDI26]]），而 K8s 只能通过 `cfs_quota_us` 与 CPU manager 静态绑核两个粗糙旋钮干预——前者缺空间隔离，后者在数千短命线程下不可运维。
2. **「供给」语义只有「机器数/副本数」一种**：[[SPADE-OSDI26]] 需要的「stage 并行度」与 [[Chai-Serverless-Batch-OSDI26]] 需要的「task 槽位旋钮」都必须自建在 K8s 之上，说明 K8s 的 replica 抽象无法表达**非单调的并行度供给**。
3. **驱逐/维护语义的粒度错位**：[[Li-Heterogeneity-Hyperscale-OSDI26]] 发现 K8s eviction 会把被驱逐任务随机扩散，反而加剧碎片；[[PIMS-OSDI26]] 指出 drain/PDB 是单集群视角，无法表达车队级维护契约。
4. **编排层自身成为延迟与可组合性的上限**：[[RobustRL-OSDI26]] 的 restart instance、[[LibDSE-OSDI26]] 的 10 s 恢复、[[OpenTela-OSDI26]] 的 GPU 刚性二分，三处都把 K8s 列为**性能或架构天花板的成因**而非解法。[[Matrix-MLSys26]] 把这条从「延迟」扩到「工程负担」：现有领域框架要并发大量任务，只能起海量独立工作流实例或外接 Kubernetes Jobs / Airflow / 分布式任务队列，多一层并发协调就多一层负担。它的判定是问题不在编排逻辑而在「**控制流必须由一个中心进程持有**」这个假设——把编排状态序列化进一条消息在 agent 间点对点传递后，行级调度相对 Ray Data 批处理基线的 token 吞吐高 **2.1×**（官方 Collaborative Reasoner 6.8×、Tau2-bench 15.4×）。它的容错也是同一思路的延伸：给 Ray 节点打 permanent / opportunistic 标签、只把 agent 调度到永久节点，**用「避开」替代「恢复」**。NSDI 2026 的 [[KubeDirect-NSDI26]] 把这个天花板的**位置**量化了：80 节点上对象平均 **17 KB**、要串行穿过五个控制器并每次落 etcd，控制面消息段是 **10–35 ms**，而各控制器内部逻辑只要几十到几百毫秒——「段间传递」比「段内计算」贵一个量级；换成 **≤64 B** 的 delta 直连后，Pod 维度扩容快 **3.7–16.9×**、函数维度 **7.4–32.8×**，端到端早已不是调度器而是消息层在决定。

### 四条判断：印证、演进与冲突

- **演进（改造深度）**：ATC 2026 [[Unipool-ATC26]] 的核心论证是**非侵入式**——「无需修改 CNI、容器运行时内核、镜像格式」，只做 PPR Controller + Kubelet 补丁 + Scheduler Plugin 三处扩展。OSDI 2026 [[vBOIDs-OSDI26]] 则直接进入内核 `fair.c`/`pelt.c`/`cgroup.c` 修改调度实体，说明 **Kubelet 级别的配额下发已被判定不足以修复粒度问题**：ATC 的「不改运行时」主张在容器抽象层成立，在调度抽象层失效。
- **印证（HPA 的单层局限）**：[[Unipool-ATC26]] 用生产轨迹回放指出 HPA 无法感知上下层空闲预置（相对 HPA 将 FaaS 平均部署延迟降 **20.9%**、冷启动 −**24.4%**，CaaS 部署延迟 −**71.4%**、冷启动 −**72.4%**）；[[SPADE-OSDI26]] 与 [[PIMS-OSDI26]] 从时变信号与维护域两个方向复现了同一判断——**K8s 的自动扩缩容是单层、单集群、单信号的**，而 [[AXLearn-MLSys26]] 在 32,768 张 TPU 上给出第三种复现：弹性缓冲只能靠集群内预留的冗余副本（见下一节）。
- **冲突（「K8s 即云原生默认」的普适性）**：ATC 2026 把 K8s 当作云原生系统的通用底座（[[Scalpel-ATC26]] 甚至以其基准套件耗时 4–24 小时为回归难点的证据）；OSDI 2026 [[OpenTela-OSDI26]] 给出反例——HPC 环境里「换成 Kubernetes 不现实」，生产系统最终是 **Slurm + K8s + 自研联邦层**的混合体，K8s 只承担长期专用服务那一个分区。
- **演进（瓶颈与代价的位置）**：三个批次把 K8s 的问题所在越推越高：ATC 2026 把问题放在 cgroup 与运行时（[[Unipool-ATC26]]、[[XCG-ATC26]]），OSDI 2026 把问题放到调度实体与 Pod 抽象（[[vBOIDs-OSDI26]]、[[SPADE-OSDI26]]），NSDI 2026 则把问题放到**控制器之间的消息与 operator 程序的正确性**（[[KubeDirect-NSDI26]]、[[OperatorReliability-NSDI26]]）。与之同时发生的是代价位置的迁移：K8s 把管理逻辑变成长期在线的 reconcile 程序，消除了人工误操作，但也把可靠性要求转给了一个几乎没人测的地方——412 起真实故障中交互缺陷占 **52.2%**、其中 **62.3%** 造成灾难性后果（**50.2%** 整体宕机），而 **43%** 的 bug 只能靠用户手写的应用专属 oracle 才能捕获。换句话说，**K8s 把「谁来操作」的问题解决了，把「谁来验证操作程序」的问题留下了**。

---

## 闲置容量的四种用法：预置池、冗余副本、超卖池与核级收割

四个不同来源的工作各自独立地得出了同一条工程结论：**在 K8s 上做弹性，实际做法是把「闲置」显式变成一种资源形态**，而不是让调度器去猜。

- **Pod 级预置池（[[Unipool-ATC26]]）**：PPR Controller 监听自定义资源让 Pod 在 `pending → booting → active` 三态流转，Kubelet 补丁在状态切换时把 [[Kata-Containers]] 的 cgroup v2 配额在 250 millicores / 256 MiB（启动包络）与 100 millicores / 64 MiB（空闲包络）之间改写，Scheduler Plugin 再按到达压力感知的超卖视图装箱。相对 HPA：FaaS 平均部署延迟降 **20.9%**、冷启动次数减 **24.4%**；CaaS 部署延迟降 **71.4%**、冷启动次数减 **72.4%**。
- **Slice 级冗余副本（[[AXLearn-MLSys26]]）**：在集群内预留冗余副本，故障节点被快速替换，而冗余硬件平时跑低优先级任务；恢复走「从健康的 DP 副本直接读 checkpoint 再经高速互联广播」并复用持久编译缓存。在 32,768 张 TPU 上取 1 小时窗口，异步 checkpoint 期间吞吐无下降；故障后 slice 级热替换 **4 分钟**完成、checkpoint 恢复 **9 分钟**，合计损失 **21 分钟**训练时间（含最近一次 checkpoint 之后的进度丢失）。

- **机群级超卖池（[[Uber-Failover-NSDI26]]）**：把每台机器的 CPU 切成 `stateless.cpu` 与 `overcommit.cpu` 两个池，**用 Kubernetes extended resources 表达**（100 核物理机 advertise 150 核），超卖上限由内存/核比反解（实测参数下 **1.66×**、模拟器推荐 **1.5×**），安全网是 QoS 控制器在节点 CPU >75% 时驱逐 pod 并冷却到 70% 以下。这等于给 K8s 用现有扩展点加了一种新的资源类型，但代价是**弹性缓冲的用途只写在运营流程里**：真正触发切换的是自研的 Outage Mitigator，它甚至直接绕开 K8s 正常流程把 replicas 置零。
- **核级收割（[[SpareCPU-NSDI26]]）**：Buffer 与 Harvest 两个集合用一个内核模块静态划分，K8s 侧只看到「一类可共享核」与一个 **Harvest QoS class**。两者都停在「声明哪些核闲置」这一层，没有能力声明「什么时候可以收回、收回时对谁负责」。

对照看，四者的差别只在粒度与语义：Unipool 的池由 K8s 的三个扩展点（CRD 控制器 + Kubelet 补丁 + Scheduler Plugin）承载，因此「部署延迟 vs 资源浪费」这个权衡是可观测、可调参的；AXLearn 的冗余副本在调度语义上就是普通 Pod（跑低优先级任务），K8s 只看到「已占用的容量」，看不到「这部分容量是弹性缓冲」。两者合起来给出一条判据：**K8s 能表达「预留」，表达不了「预留是干什么用的」**——谁能把这部分闲置的用途写进契约（Unipool 写进 CRD 状态机，AXLearn 写进集群运营流程），谁就能把它当弹性缓冲。四个批次的例子则把这条判据又推一格：Uber 用 extended resources 能声明「这台机器可超卖到 1.5×」，但声明不了「超卖的那部分只为 failover 事件服务，平时给 batch」；SpareCPU 能声明「这几核可被收割」，但声明不了「只对每秒重新标定的 CHW 负责」。**K8s 的表达力停在「资源量」上，而弹性真正需要的是「资源的用途与回收条件」。**这也解释了为什么在这些批次里 K8s 的角色始终是「提供 cgroup 与 Pod 生命周期的执行面」，而真正的调度语义总是在它之上另建一层。

## 关联页面

- 核心论文：[[Unipool-ATC26]]
- MLSys 2026 相关论文：[[AXLearn-MLSys26]]（slice 级热替换与冗余副本）、[[Matrix-MLSys26]]（被绕开的编排层与行级调度）
- 相关论文：[[XCG-ATC26]]、[[HybridFaaS-ATC26]]、[[SwiftBaton-ATC26]]、[[CacheFS-ATC26]]、[[Scalpel-ATC26]]
- NSDI 2026 相关论文：[[KubeDirect-NSDI26]]（narrow waist 直连与 write-back cache）、[[OperatorReliability-NSDI26]]（operator 作为 managing plane）、[[SpareCPU-NSDI26]]（Harvest QoS 与自定义调度器）、[[WasmServerless-NSDI26]]（Knative 上自造资源感知 autoscaler）、[[Galileo-NSDI26]]（控制器信号滞后）、[[Uber-Failover-NSDI26]]（extended resources 超卖池）
- OSDI 2026 相关论文：[[vBOIDs-OSDI26]]、[[Chai-Serverless-Batch-OSDI26]]、[[SPADE-OSDI26]]、[[PIMS-OSDI26]]、[[Li-Heterogeneity-Hyperscale-OSDI26]]、[[OpenTela-OSDI26]]、[[RobustRL-OSDI26]]、[[LibDSE-OSDI26]]、[[vBPF-OSDI26]]、[[MwaitSched-OSDI26]]
- 相关系统与概念：[[Kata-Containers]]、[[Firecracker]]、Knative、Borg、Linux-Cgroup、Cluster-Scheduling、Autoscaling、Resource-Oversubscription、Serverless-Cold-Start、[[Microservice-Systems]]
