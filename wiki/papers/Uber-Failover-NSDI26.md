---
type: paper
title: "UFA：Uber 面向超大规模微服务的分级容灾架构"
full_title: "Uber's Failover Architecture: Reconciling Reliability and Efficiency in Hyperscale Microservice Infrastructure"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-bansal.pdf]]"
source_md: "[[nsdi2026-bansal.md]]"
tags: [failover, capacity-oversubscription, tiered-sla, microservices, dependency-safety, production-experience]
updated: 2026-11-30
---

# UFA：Uber 面向超大规模微服务的分级容灾架构

> **原题**：Uber's Failover Architecture: Reconciling Reliability and Efficiency in Hyperscale Microservice Infrastructure

## 核心问题与洞察

Uber 长期采用双 Region active-active：每个 Region 都按「独立承接全球 100% 流量」配置算力，于是稳态容量天然是 2×（§2，图 1）。代价是全局约 400 万 CPU 核里近一半常年空转，机群平均利用率只有约 20%（§3，图 11 起点）。更麻烦的是可靠性策略是**同质**的：从打车主链路到开发者测试负载共用同一套 SLA，任何服务要「高可用」，就必须让它的整条依赖闭包一起高可用——这才是 2× 难以压缩的真正原因（§1）。

作者用四年留存数据把「必须 2×」这个前提推翻（§3，图 2、图 3）：真正 justifying 2× 的「full-peak failover」（在途用户数 > 周峰值 85% 且 > 50% 城市切换）年均不到 **20 小时**，占全年 **0.23%**，且 Region 级 failover 次数从 2020 年的 25 次降到 2023 年的 13 次。于是缓冲容量在 99.7% 的时间里是纯浪费。

第二个问题来自结构：约 6,000 个微服务、16,000 个环境、按重要性分 T0–T5 + NP 七层（表 1，单 Region 基线约 200 万核）。一周 62 万亿次 RPC 里有 **约 32 万亿（50%）是高优先级层调用低优先级层**（表 2，如 T1→NP 达 18.6T），这些「tier-inverted」边一旦 fail-close——下游挂了就向上抛错——关键服务会跟着非关键服务一起挂。

**核心洞察是「一个程序，两个目标」**（§3）：系统性地消灭跨层 fail-close 依赖，同时把低优先级负载塞进高优先级的冗余缓冲里，并在罕见的 full-peak failover 里把低优先级抢回去。前者改善爆炸半径，后者改善利用率，两者是同一件事的两面——但顺序不能反：**只有先让关键服务 fail-open，抢占才是安全的**。这也解释了为什么本文一半篇幅不在调度器上，而在依赖分析工具链上。

## 核心设计

**失败行为分四类（§4，表 4）**，而不是按服务层级一刀切：Always-On（原容器原地扩容，秒级 RTO）、Active-Migrate（先在 batch 集群起来再切流，秒级）、Restore-Later（立即终止，1 小时内恢复到 batch/云）、Terminate（终止且不恢复，只给非生产）。T0/T1 落在 Always-On，T2 是 Active-Migrate，T3–T5 与 NP 分别落在后两类。

**编排（§4.1）**：Outage Mitigator（OMG）先做模式判定——若 failover 时刻流量 ≥ 阈值 × 周峰值流量则进入 peak 模式，只有 peak 模式才触发完整的抢占与恢复流程。随后依次：锁住非 Always-On 服务防止期间变更 → 准备 burst 容量 → 关停 Restore-Later/Terminate 并压制告警 → batch→burst 转换与 Active-Migrate 迁移 → 恢复 Restore-Later。

**流量隔离（§4.2）**：L7 service mesh 的限流被扩展成 caller/callee 维度的策略，配置管道加了 zonal/regional 隔离但保持约 30 秒全局收敛；安全 overlay 增加「全局策略」，在 failover 期间阻断所有进入 Restore-Later/Terminate 的连接。两件事分别对应「让关键服务优雅处理下游缺席」与「防恢复时的惊群」。

**重部署（§4.3）**：Restore-Later 用 break-before-make，Active-Migrate 用 make-before-break；预热的 key 是 P2P 镜像分发（Kraken），在 batch 转换阶段预先拉取数 TB 镜像，把服务启动时间最多压低 **30%**，并支持 2,000 个环境并行迁移。

**智能超卖（§4.4）**：每台机器的 CPU 被切成 `stateless.cpu` 与 `overcommit.cpu` 两个池，通过 Kubernetes extended resources 表达（100 核物理机 advertise 150 核）。以内存/核比反解超卖上限 $O_{max} = (M_h/M_s)\times(\alpha_m/\alpha_c)$，在 8 GB/核、4 GB/核、0.75、0.9 的实测参数下得 **1.66×**，模拟器推荐落到 **1.5×**。隔离靠 cgroups 分级 shares/limits；安全网是 QoS 控制器在节点 CPU >75% 时驱逐 pod 并冷却到 70% 以下。

**batch 转换与云爆发（§4.5、§4.6）**：failover 时抢占 batch 作业把集群改造成 burst 集群，异步 spawner 在 20 分钟内提供多达 **240K 核 / 2,000 台**；云上按需扩容只当最后兜底。

**依赖治理（§6）**：运行时分析（每天数万亿 RPC，把「callee 失败时 caller 是否稳定报错」判为 fail-close）、Go/Java 全服务静态分析、以及 canary 阶段的回归闸门（对 Restore-Later/Terminate 断流 5 分钟），再加 GenAI 驱动的端到端 App 测试做体验层验证。

## 关键证据

全部是生产数据（§8），不是 testbed。

- **一次真实 17 小时 failover（2026-01-26 8:15 起，图 7、图 9、图 10）**：8:22 即完成容量转换（约 8 分钟）；RegionB 承接 peak failover 期间平均利用率 **50.2%**；Top 100 城市核心打车的可用性在 failover 前后与 failback 全程稳定在 **99.97%**，包括容量转换的头 10 分钟（图 8）。
- **机群利用率**：11 个月从均值 20%（P99 30%）升到 **31%（P99 42%）**，累计释放 **1.025M 核**；拆分来看 **54%（约 550K）来自 break-before-make、46%（约 475K）来自 make-before-break**（图 11）。
- **分阶段返还（表 5）**：Terminate 263K、T4/T5 Restore-Later 62K、T3 Restore-Later 159K、T2+ Active-Migrate 92K、T1+ Active-Migrate 455K——注意**收益最大的一笔来自 T1+ 的 Active-Migrate**，不是最容易的非生产负载。
- **依赖缺陷规模（表 6）**：共 4,155 处 fail-close 违反，运行时发现 3,041、静态发现 1,114；其中 Always-On→Restore-Later 1,120、Active-Migrate→Restore-Later 1,757。canary 闸门在 45 天里每周分析约 8,000 次部署，只抓到 **3** 次回归——说明前置静态分析已经把大部分拦在 CI。
- **验证强度（§5）**：约 **43 次生产演练 + 70+ 次 staging 演练**，依赖安全认证要求把流量从 0% 逐级阻断到 100%；AI 端到端测试 47 条核心流程、发现 23 个会影响到用户的韧性风险，回归通过率 99.27%（传统用例 98.39%）。
- **收益边界**：抢占期间节点超 75% 触发的驱逐率峰值 **312/小时**，约为常态峰值 160/小时的 2 倍，且集中在 failover 首小时（约 85 万 pod 规模下）。

## 隐含假设与批判性分析

1. **摘要里的「2× → 1.3×」是目标态而非已达成态**。§5 与 §7 明确：Phase 1（2024，非生产 + T3–T5）只做到 **2.0× → 1.65×**，Phase 2（2025）扩到 T2 并「will include」选择性 T1 超卖才到 1.3×。而 1.025M/4M ≈ 26% 的核回收也对应不到 35% 的削减。摘要把已部署数据与路线图目标并置，容易读成「1.3× 已经上线」。
2. **利用率提升的归因不干净**。20%→31% 是 11 个月里全机群的整体曲线，同期还有别的基础设施效率工作；UFA 贡献只有 1.025M 核这个总量口径，没有做「同等负载下有无 UFA」的对照。
3. **99.97% 缺反事实**。图 8 只证明「failover 期间可用性没有掉」，没有证明「旧 2× 架构在同一次事件里会更好或更差」。缺少这个对照，就无法判断 31% 利用率是否已经逼近安全边界——而这恰是本文最核心的权衡。
4. **依赖治理存在「升级逃逸」**。§9 承认约 **200 个原本低优先级的服务被重新划进 Active-Migrate**。这既是合理的产品决策，也意味着 4,155 处违反里有一部分不是被修好，而是被移出可抢占集合——它会直接吃掉超卖空间，但论文没有量化这部分对 1.3× 的影响。
5. **batch 的代价被外部化**。把 analytics/ML 训练作业直接驱逐，省下来的核不计 batch 侧的 SLA 损失与重启成本。作者在 Open Problems 里承认这一点，但仍把 1.025M 核全额记为收益。
6. **云兜底的口径偏保守但也偏乐观**。§4.6 说云上能在严格 RTO 内提供「数万核」，而 §3 说峰值需求是「数十万到一百万核」——差一个数量级，所以云只是象征性兜底；同时「与云厂商协作的异步供给流程」没法被第三方复现。
7. **人类在环的 failover 触发**。§1 与 §10 明确是人工确认后触发 failback，作者以「复杂度与成本」为由选择人工。这意味着 MTTR 里有人类反应时间，而 99.97% 的口径按城市可用性算，未必能暴露个别长尾城市的人工延迟。
8. **覆盖面被刻意收窄**。只做无状态服务（约占 75% 的核），有状态服务（数据库、缓存）留作未来工作。剩下 25% 的核仍按旧模型配置，因此端到端的容量削减上界其实低于 2×。

## 关联脉络

- **同批工作的对照**：[[OperatorReliability-NSDI26]] 研究的是「谁来看守看守者」——operator 程序的可靠性。UFA 在这里恰好是一个反面提醒：本文把大量正确性押在 OMG、Compute、Up 这些**自动化控制程序**上（§4.1、§4.4 的 failover controller 甚至直接绕开 Kubernetes 正常流程把 replicas 置零），而这类程序的缺陷正是那篇论文统计出的主要故障来源。两者可以拼成一个完整的风险图景：UFA 放大自动化面，operator 可靠性研究告诉你怎么测它。
- **资源超卖的谱系**：两级 CPU 池 + 分级 shares 的思路与 [[SpareCPU-NSDI26]] 互补——后者在**同一台机器的核粒度**上保护尾延迟并收割瞬时空闲核，UFA 在**机群粒度**上把整块缓冲容量让给低优先级层。差别在于时间尺度：UFA 的抢占周期是小时级 failover 事件，HarvestContainers 是微秒级。
- **概念归属**：属于 [[Cloud-Production-Operations]] 这一类「大规模生产系统经验论文」；其中「失败分级 + 差异化 SLA」与 [[Serverless-Computing]] 里的分级恢复（Terminate / Restore-Later）在语义上同源，只是粒度从函数换成了服务。
- **相邻的可用性工作**：[[Harp-NSDI26]] 用轻量软件故障检测与快速重路由提升 VPC 网络可用性，是本文 §4.2 流量隔离在**网络层**的对应物；UFA 则在**服务层**做隔离，两者关注的失效域不重叠。
- **可迁移的判据**：本文最有价值的方法论是「**先统计罕见事件的实际占比，再决定要不要为它付恒定成本**」。这个判据可以直接拿去审 [[Disaggregated-Memory]] 里的远端内存冗余度、以及任何按峰值配置的缓冲设计。作者也把同一思路指向了存储解耦（§10）。
