---
type: paper
title: "EZ-SAVE：横向评估易部署源地址验证策略的大规模实效"
full_title: "EZ-SAVE: Evaluation of Easy-to-Deploy Source Address Validation Policies"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-scaglione.pdf]]"
source_md: "[[nsdi2026-scaglione.md]]"
tags: [source-address-validation, bgp, spoofing, routing-security, simulation]
updated: 2026-11-30
---

# EZ-SAVE：横向评估易部署源地址验证策略的大规模实效

> **原题**：EZ-SAVE: Evaluation of Easy-to-Deploy Source Address Validation Policies

## 核心问题与洞察

源地址伪造是反射放大 DDoS、DNS 投毒、TCP 注入、离路攻击的共同底座。问题从 Bellovin 1989 年就提出，可行解也一直存在——ingress filtering：边缘网络丢掉源地址不属于自己前缀的包。如果每个 AS 都做，问题结束。现实是大量 AS 不做，原因很具体：怕误杀客户流量、不想赶走想伪造的客户、缺人缺设备、算不过成本账（§1）。

于是现实的技术路线退一步：让**中间 AS** 也过滤。§1 引用的结论是，只要约 20% 的 AS 在「源到目的的路径不经过来包邻居」时过滤，就能显著减少欺骗。难点在判据本身：AS X 从邻居 Y 收到一个包，怎么知道「源到目的的路径到底经不经过 Y→X 这条边」？BGP 只告诉 X「我到 origin 的路径」，不告诉它「origin 到我的路径」，非对称路由加流量工程让两者经常不同。所以任何基于路由数据的 SAV 都必然在误杀（FP）与漏检（FN）之间权衡，没有免费的解。

论文的动机完全是运维视角（§1、§6）：31 份网络运维调研里，39% 明确把「怕误杀」列为部署 SAV 的第一障碍，13% 说「不知道该选哪个机制」。所以本文的产出不是新机制，而是**第一次把既有的「易部署」SAV 方案放到同一张表上、用真实拓扑与真实导出策略量化**——既给运维选型，也给 IETF SAVNET 提供数据。

**关键洞察**：已有的 BGP 安全仿真几乎全部假设 origin 把所有前缀导出给所有 provider（export-to-all），而真实网络大量使用 selective export 与 AS path prepending。§5 的测量（RIPE + RouteViews，2025-03-01 RIB）显示多宿主边缘 AS 中 export-to-all 与 partial-export-to-some 数量相当，且分别有 23.5% 与 20.4% 使用 prepending。把 TE 从模型里拿掉，会系统性低估误杀率——这一点在 §7.2.3 被量化成一个量级的差别。

## 核心设计

（这是一篇评估论文，「设计」即评估方法与策略集合。）

**被测策略**（§4，表 1）：Strict uRPF、FP-uRPF、EFP-A、EFP-A w/ Bilateral Peers、EFP-B、BAR-SAV w/ Loose、BAR-SAV w/ BSPI；未部署特定策略的接口一律用 Loose uRPF 兜底。表 1 明确标注每个策略作用在 customer / bilateral peer / provider 哪几类接口上——这个「接口组合」实际上就是策略的一半参数。

- **Strict uRPF**：只在「回程走同一接口」时放行。对 stub AS 的 provider 有效（图 1a），但 anycast 让同一前缀被多个 stub 宣告时会误杀（图 1b），多宿主宣告同一前缀时也会误杀（图 1c）。
- **FP-uRPF**：改看「从这个接口是否收到过覆盖该源地址的公告」，能容纳多宿主非对称（图 1c），但在 partial-export-to-some 下又回到误杀。
- **EFP-A / EFP-B**（RFC 8704）：A 先把「所有 customer 接口收到的公告的 origin AS」收集起来，把这些 origin 宣告过的全部前缀放进每个 customer 接口的 RPF 列表；B 进一步把所有 customer 接口收到的前缀与其 origin 在其他接口宣告过的前缀并起来，以容忍 `NO_EXPORT` 造成的缺失（图 2b vs 图 2c）。
- **BAR-SAV**（草案）：用 `Adj-RIBs-In` 里全部 AS_PATH 反复扩张 customer cone（比 EFP-A 更彻底），并借助 RPKI 的 ASPA（谁是谁的 provider）与 ROA（谁被授权宣告哪个前缀）补齐缺失的边。provider 接口另有 BAR-SAV-PI：从 Loose uRPF 的 allow list 里减去「只可能源自本 AS cone 且所有到本 AS 的路由都在该 cone 内」的前缀。图 3 说明 ROA 还能让它支持 Direct Server Return——边缘服务器用不属于自己宣告范围的 CDN 地址回包时不被误杀。

**仿真器**（§7.1）：在开源 BGPy 上补齐全部 SAV 策略、数据面回溯（逐包判定在哪一跳被丢）、TE 注入（按测量到的 `r_X,Y` 表示导出概率、`s_X,Y` 表示导出超级前缀的概率）与指标追踪。拓扑用 CAIDA AS 关系（2025-09）标注 peer/customer-provider，路由采用 valley-free + local-preference 模型，采纳率 0–99% 均匀随机，每设置 1000 次独立试验取 95% 置信区间。

**两个指标**（§7.1）：
- **detection rate**：按 (attacker, destination) 对计，口径是「该攻击者发往该目的地的**所有**欺骗包都在到达前被过滤」。
- **false positive rate**：按 (source, destination) 对计，口径是「该源发往该目的地的合法包被误丢」。

两个都是按「对」等权，不按流量加权——这一点很重要，下文会展开。

**攻击者模型**（§3.1）：**Spoofing AS**（恶意 AS，可向所有邻居发欺骗包）与 **Spoofing Host**（只控制主机，只能走 ISP 选定的下一跳）。显式排除控制面攻击（前缀劫持、路径操纵、路由泄漏）。

## 关键证据

- **总体**（图 5、图 6）：Strict uRPF 误杀最高，FP-uRPF 第二；其余策略总体 FP 多数低于 1%。BAR-SAV w/ BSPI 在 origin 部署了 ASPA 时 FP 为零，而 origin 不部署 ASPA 的版本仍有误杀。
- **检出**（图 5b/5c）：两种攻击者模型下策略排序一致，但 Spoofing AS 模型的检出率明显更低——50% 采纳时 EFP-A w/ Bilateral Peers 与 BAR-SAV w/ BSPI 都只有约 40%，而 Spoofing Host 模型下是 62%。原因是恶意 AS 能向每个邻居都发一份，更容易撞到没部署 SAV 的路径；采纳率上升后两者收敛。
- **导出策略是最大的杠杆**（图 7，全文最重要的一张）：export-to-all 下只有 Strict uRPF 有误杀；partial-export-to-some 下 FP-uRPF 也进入高误杀区；no-export-to-some 下**只有 BAR-SAV w/ BSPI（且 origin 带 ASPA）保持零误杀**，EFP-A 峰值 FP 达 22%、包含 bilateral 接口时更差，EFP-B 虽然好于 EFP-A 但全采纳时仍约 14%。这意味着「只仿 export-to-all」的研究会把误杀低估一个量级。
- **prepending 影响很小**（§7.2.2）：prepend 3 次与 8 次、与不 prepend 都没有可见差别。原因清楚——除 Strict uRPF 外所有策略都用收到的全部公告，而不是最优路径，prepending 主要影响后者。
- **DSR 场景**（图 8）：对除 BAR-SAV 外的所有策略，DSR 与欺骗在数据面上不可区分，误杀率与其欺骗检出率相当；BAR-SAV 只有在边缘服务器持有对应 ROA 时才能零误杀，否则同样高误杀。
- **部署现实**（§8）：Cisco、Juniper、Huawei、Arista 都支持 Loose/Strict uRPF；只有 Juniper 支持 FP-uRPF；EFP-uRPF 与 BAR-SAV **无任何主流厂商支持**。这是「推荐 BAR-SAV」与「今天能部署什么」之间的巨大鸿沟。
- **运维调研**（§6，31 份回执）：ACL 81%、Strict uRPF 52%、Loose uRPF 36%，EFP/BAR-SAV 基本为零；77% 已用或计划用 ROA、39% 用 ASPA；只有 17% 完全不用 TE，40% 自称使用 no-export-to-some。

**收益边界**：「BAR-SAV 最优」这个结论的成立条件是 **origin 部署 ASPA 且相关前缀有正确 ROA**。去掉任一条，它就会退化到与其他策略同一水平。论文自己把这条写进了推荐（§8）：使用选择性导出的 AS 应发布 ASPA；用不属于自己宣告范围地址回包的 AS 应申请 ROA。

## 隐含假设与批判性分析

1. **均匀随机采纳**是全文最强也最可疑的假设。真实部署高度相关——同一 transit 的客户会被同一个运维团队按同一标准处理，区域性的 IXP 成员也会同步。相关性采纳会同时改变两个指标，而论文没有做采纳相关性的敏感性分析。
2. **指标按「对」等权，不按流量加权**。真实伤害是流量加权的：少数大象目的地的误杀会造成可观的客户损失，而长尾网站误杀几乎没人察觉。因此「FP 低于 1%」推不出「可以上线」，论文的推荐口径比运维的风险口径乐观。
3. **no-export-to-some 的比例是全文最脆弱的一环**：§5 测到约 2%，§6 调研里 40% 自称在用，§9 自己承认 CAIDA 拓扑会把这种策略「藏起来」——不发公告的边根本不在图里。而 BAR-SAV 的核心优势恰恰建立在这个场景上，结论方向依赖一个可能被低估二十倍的分母。
4. **拓扑是 AS 级、无 IXP 建模**（§9 承认）。IXP 上的 route server 与多边 peer 正是选择性导出最容易发生、也最容易被 AS 级图抹平的地方。
5. **策略被建模成纯静态规则**：路由器上 ACL、uRPF 与 FIB 的真实交互（多表转发、RPF 与 ECMP、硬件表项容量）不在模型内。因此「FP 为零」是模型内的结论，不是设备上的结论。
6. **BAR-SAV 依赖 RPKI 生态完整**，而 ASPA 部署率只有约三成（§6）。论文推荐一个「需要别人先部署」的机制，等于把问题从「运维愿不愿意配 SAV」推迟成「整个生态愿不愿意配 ASPA 与 ROA」。
7. **攻击者被限定为不发控制面攻击**。真实世界里 IP 欺骗常与劫持、路由泄漏混用——后者恰恰会让基于路由数据的 SAV 判据失效，这是被显式排除的最有威胁的一类。
8. **没有端到端验证**：全部是控制面仿真，没有在真实路由器或可编程数据面上验证这些规则能否落成可承受的表项规模（FP-uRPF 的 RPF 列表、BAR-SAV 的 cone 展开都可能很大）。

## 关联脉络

- **uRPF 家族谱系**：RFC 2827/3704（Strict / Loose / Feasible-Path）→ RFC 8704（EFP-A / EFP-B）→ SAVNET 的 BAR-SAV。本文把这条标准化路线第一次量化对比，并顺带验证了 RFC 8704 推荐 EFP-B 只用 customer 接口的合理性（因为 EFP-B 更宽松、误杀更低）。UniSAV 走的是小拓扑仿真/仿真器路线，与本篇互补（§2）。
- **与 RPKI 的关系值得单独记一笔**：ROA 原本是防前缀劫持的，ASPA 原本是防路由泄漏的。BAR-SAV 把它们「挪用」成 SAV 的输入——这解释了为什么 RPKI 部署率直接决定 SAV 的效果上限，也解释了为什么这篇评估的结论对生态进度如此敏感。
- **同批工作对照**：[[Canopy-NSDI26]] 在云内做 100 Tbps 级的 DDoS 检测与缓解，本文在域间做「不让伪造包产生」——一个是事后发现并清洗，一个是事前抑制，正好是同一防御链的两端。[[Securitas-NSDI26]] 关心的是包长与时序这类侧信道而非源地址真伪，同属流量层信任但不同维度。[[AnyPro-NSDI26]] 系统化地利用 AS-path prepending 做 anycast 引流，与本篇「prepending 对 SAV 影响很小」的结论互为印证——prepending 影响最优路径选择，不影响路由公告集合，而 SAV 只看后者。[[BayWatch-NSDI26]] 与 [[MORP4-NSDI26]] 提供拓扑与地址空间的测量能力，可用于补齐本文承认的两处测量缺口（no-export 低估、IXP 缺失）。
- **工具与方法的可复用性**：扩展后的 BGPy（含 SAV 策略、数据面回溯、TE 注入）是开源产物，同一套方法可以直接用来评估其他「基于路由数据的安全判据」——例如出口过滤、prefix filter、ASPA 校验本身的效果。这条「先测真实导出行为，再做安全仿真」的方法论，比任何单个结论都更值得迁移。
