---
type: paper
title: Ambulance：用「协议操纵的赛跑」替代超时检测，让 BFT 兼具低延迟与抗减速能力
full_title: "Ambulance: saving BFT through racing"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-giridharan.pdf]]"
source_md: "[[osdi26-giridharan.md]]"
tags: [bft, consensus, slowdown, state-machine-replication, failure-detection]
updated: 2026-11-30
---

# Ambulance：用「协议操纵的赛跑」替代超时检测，让 BFT 兼具低延迟与抗减速能力

> **原题**：Ambulance: saving BFT through racing

## 核心问题与洞察

实用拜占庭容错（BFT）状态机复制（SMR）在生产中最大的性能敌人不是崩溃，而是**减速（slowdown）**：副本仍然正确且可用，但服务速率低于基线（§2.1）。硬件层的 fail-slow（磁盘振动降吞吐、内存条接触不良、CPU 掉电降频）、软件层的 I/O 争用与 GC 停顿、网络层的错配与抖动，都会造成数秒级延迟尖峰。作者引用的生产数据相当具体：Sei（运行 Autobahn 的公链）、etcd 与 Neo4j 都报告过 7 秒以上的减速，Sui 观察到数据同步导致最长 5 秒的减速（§1，§2.1）。

现有检测机制被归结为三种，各有致命缺陷（§2.2，表 2）：

- **超时（timeouts）**：让 leader 与时钟赛跑。调得激进则误判健康 leader 并触发昂贵的 leader 更换，且旧 leader 仍存活时会产生并发提案互相干扰（破坏活性）；调得保守则系统空转。生产默认值本身就是证据：Sei 2 s、Microsoft CCF 5 s、Neo4j 7 s、Diem 30 s，而 etcd 官方建议超时至少取 10 倍 RTT。
- **协作式异步协议（cooperative proposing）**：所有副本都提案，减速下鲁棒，但公共路径延迟与通信代价高（SMVBA 公共路径 6 个消息延迟）。
- **Hedging**：给 leader 一个**基于时间的**让步窗口（head start），之后其他副本错峰提案。它仍是阻塞式：慢 leader 下后续副本必须空等完整 hedging delay；ParBFT2 在减速下的共识延迟是"hedging delay + 22 个消息延迟"（对比 SMVBA 的 10 个）。

作者的诊断是：**基于超时的故障检测对 SMR 而言是机制性错误**，因为它是"破坏性的（destructive）"与"阻塞的（blocking）"（§1）。这引出两条判据——减速检测机制必须 **cooperative**（不破坏在途提案）且 **productive**（检测期间做的工作直接推进提交）。超时与 hedging 都不满足第二条。

**核心洞察**（§4）：让副本之间互相赛跑，而不是与时钟赛跑；用**协议消息**而非时间来"操纵（rig）"这场赛跑。具体做法是把共识本来就必需的**防等价（non-equivocation）阶段直接当成赛场**：leader 走 2 个消息延迟的全互联快车道，普通副本走 3 个消息延迟的线性慢车道，于是无减速时 leader 天然先到；一旦 leader 落后，副本在赛跑中形成的证书已经可以直接用于恢复，检测成本为零。

## 核心设计

### 1. 赛道与两类证书（§5.1，图 1、图 2）

每个副本拥有自己的**提案通道（proposal lane）**，leader 同时跑 leader lane 与自己的 replica lane：

- **Sports car certificate（leader lane）**：leader 广播 `SC-PREPARE`，副本回 `SC-PREP-VOTE`，聚合 $n-f=2f+1$ 票即得。共 2 个消息延迟，且天然满足防等价（任意两个 quorum 至少交于一个正确副本）。
- **Truck certificate（replica lane）**：proposer 广播 `TRUCK-PREPARE`，副本**单播**回 `TRUCK-PREP-VOTE`，proposer 聚合后再广播 `TRUCK-CONFIRM`。共 3 个消息延迟——结构上比 leader 慢一跳，这就是"操纵"。

**赛跑终点（race cutoff）**：副本收到 $n-f$ 个 truck certificate 即本地判定比赛结束（§5.1.3）。这个阈值取 $n-f$ 而非更小是刻意的：既不能等超过 $n-f$（可能 f 个拜占庭副本永不响应），也不应小于 $n-f$（否则无谓缩短比赛窗口、抬高误判率）。leader 只要在 cutoff 前形成 sports car certificate 就赢——它**不必第一个冲线**。

### 2. 两种落点与提交规则（§5.1.3，图 3、图 4）

- **赢**：收到 sports car certificate 先于 cutoff → 广播 `SC-COMMIT`（兼作持久化，使恢复期安全），聚合 $n-f$ 个 `SC-COMMIT` 得 leader commit certificate，本地提交并转发证书。即使某副本本地认为 leader 输了，只要收到他人转发的 commit certificate 仍可提交。
- **输**：先见 cutoff → 停止在 leader lane 投票，但继续处理 `SC-COMMIT`（leader 可能已被别人提交）。

公共路径因此是 **3 个消息延迟**，与延迟最优的 PBFT 持平。

### 3. 反序恢复路径（§5.2）

传统 BFT 恢复是"选新 leader → 选值 → 跑共识"，但这在异步模型下会被网络对手反复狙击新 leader。Ambulance **把顺序反转**：所有副本先各自把自己的恢复值推进完防等价与持久化，**直到 quorum 完成后才揭示赢家**，此时对手已来不及干扰。分三步：

1. **选值**：广播 `STATUS := ⟨sc-prep, sportscar-cert⟩`。若任何 STATUS 中出现 sports car certificate，则必须恢复 leader 的值（quorum 交集保证可能已提交）；否则恢复自己赛跑中得到的 truck certificate——这一步正是"productive"的兑现。收到 $n-f$ 个 `⟨⊥_sc⟩` 可形成 **no-commit certificate（nc-cert）**，证明 leader 未提交；收到 $n-f$ 个 `⟨⊥_prep⟩` 可形成 **no-lock certificate（nl-cert）**，证明 sports car certificate 根本不存在。
2. **持久化**：先跑可选的**赛道排除阶段（race exclusion）**，防止拜占庭副本在"可能的 sports car 证书"与"自己的 truck 证书"之间跨赛道等价——持有 nl-cert 时可整段跳过，这是常见的快路径；随后跑标准两阶段持久化（`REC-PREPARE`/`REC-CONFIRM`）。
3. **随机选道**：用阈值签名份额对 view 号签名，聚合 $2f+1$ 份得到唯一 $\sigma$，令 $E = h(\sigma) \bmod n$。两个性质同时被满足：所有副本对 $E$ 一致（安全性），且 $E$ 在份额揭示前**不可预测**（否则对手会定点打击被选中者）。若 $E$ 对应赛道已完成持久化则提交，否则进入下一 view 重跑恢复路径。

恢复期期望延迟为 **9.5 个消息延迟**（leader 未在赛跑中提案）或 **10.5 个**（提案了），首个 view 的恢复只需 7 个消息延迟，与悲观异步协议同档（§4）。

### 4. 多槽流水与马达化（§5.4–§5.5）

多槽沿用了 Autobahn 的流水线策略：一收到上一槽的提案就开新槽，未提交槽数上限为参数 $k$。吞吐则直接复用 Autobahn 的**马达化（motorization）**数据层，把数据分发与共识解耦，用满所有副本带宽。

### 5. 工程折中（§5.6，附录 C）

leader 在同一条消息里用布尔标志同时服务两条 lane，省一半消息；恢复路径默认线性通信，但可切到全互联投票以削减一跳延迟；阈值签名只用于选道（投票也用可把通信量降为 $1/n$，但仅大 $n$ 时值得）。附录 C 承认**局域网场景**下 leader 的一跳优势可能不足，会误判健康 leader，于是提供可配置的"dummy phases"或时间延迟作为额外偏置——但强调即便是 dummy phase，副本仍在生成防等价证书，因此不违反 productivity。

## 关键证据

原型用 Rust 实现，与 Autobahn 开源代码库同源，Tokio TCP 组网、[[RocksDB]] 存 payload、ed25519-dalek 签名（§6）。对比基线为 Autobahn（超时式）、ParBFT2（hedging）、SMVBA（悲观异步）。

**公共路径（图 5，AWS 四区域 m6a.4xlarge，n=4，500 KB 批，60 s）**：

| 系统 | 峰值吞吐 | 延迟 |
|---|---|---|
| Ambulance | 214k tx/s | 205 ms |
| Autobahn | 214k tx/s | 203 ms |
| ParBFT2 | 167k tx/s | 382 ms |
| SMVBA | 50.6k tx/s | 462 ms |

Ambulance 与 Autobahn 双双卡在数据层的序列化/反序列化上，说明多 lane 的元数据开销可忽略。ParBFT2 的 1.3× 吞吐劣势主要来自较弱的 Batched HotStuff 数据层，其 5 个消息延迟的公共路径导致 1.9× 延迟。SMVBA 的低吞吐源于完全不流水的顺序共识。

**减速鲁棒性（§6.2，图 7–11，t=3 s 注入单副本暂停）**：1 s 减速下 Ambulance 峰值延迟 **510.4 ms**，分别优于 Autobahn（500 ms 超时 796.1 ms；2 s 超时 889.5 ms）1.6×/1.7×、SMVBA（731 ms）1.4×、ParBFT2（1.58 s）3.1×。2 s 减速下为 **633.4 ms**，对 Autobahn 的 1 s/5 s 超时配置分别好 2.2×/3.0×，对 SMVBA 1.2×、ParBFT2 2.5×。5/7/10 s 减速下单调度轻微上升到 **787.7 / 810 / 932 ms**，相对 Autobahn 好 3.1–6.3×、6.9–8.6×、7.9–10.8×；ParBFT2 在所有档位都停在 1.58 s（1.7× 更差）。值得注意的是长减速下 SMVBA 追得很近（812 ms、945 ms）——Ambulance 的卖点不是"比异步协议更抗减速"，而是**在公共路径不付异步协议代价的前提下达到接近异步协议的抗减速水平**。

**生产部署（§6.3，图 6）**：在 Sei 生产系统中与现网 Autobahn 对跑 24 小时，$n=40$ 个副本分布在 20 个 AWS 区域（北美/南美/亚洲/欧洲），每副本 m6i.12xlarge（48 vCPU、192 GB、18.75 GB/s 网络），负载 180k（峰值 220k），Autobahn 用 2 s 超时。减速约每 1000 个槽出现一次。结果：中位延迟 244 ms vs 242 ms（持平），**p99 662 ms vs 1.27 s（1.92× 改善）**。作者正确的解读是"p99 被减速事件主导"，因此这一项才是抗减速能力在生产中的真实体现。

## 隐含假设与批判性分析

1. **"一跳结构优势"依赖部署的 RTT 分布，LAN 与云内会被噪声吞掉**：赛跑的操纵完全来自 leader 2 跳 vs 副本 3 跳的**协议结构**差。若副本间 RTT 抖动（jitter）与单跳延迟同量级——数据中心内网正是如此——一跳差会被排队与时序噪声掩盖，导致健康 leader 被误判为慢。作者在附录 C 明确承认这点并给出 dummy phase/时间延迟的补丁，但该补丁在语义上离 hedging 只差一层窗户纸：一旦叠加 $m$ 个 dummy phase，恢复路径的有效启动延迟就变成了 $m$ 跳，而论文没有任何实验量化"dummy phase 数量 vs 误判率 vs 减速检测速度"的权衡曲线。
2. **减速模型过于干净：单副本、瞬时、整段暂停**（§6.2 用 `sleep` 实现）。真实 fail-slow 往往是**部分降速**（例如 30% 吞吐衰减持续数分钟）、多副本同时、或间歇性抖动。Ambulance 的 cutoff 机制本质是"相对进度比较"，它对**部分降速**的敏感度取决于 truck certificate 与 sports car certificate 的形成时间差是否大于降速幅度带来的偏移，论文未给出该维度的实验。相比之下，Copilot 的 s-slowdown-tolerance 是形式化性质，本文只用"减速下延迟"这一操作性指标（§7 亦自述此选择）。
3. **恢复路径的通信爆炸未被评估为瓶颈**：每个副本都在自己的 lane 里跑完整的两阶段（`REC-PREPARE`/`REC-CONFIRM`），消息量为 $O(n)$ 个并发实例。论文的评测全部在 $n=4$（以及生产 $n=40$ 但混合真实负载）下进行，且作者自述"仅在大 $n$ 时才需要签名聚合"。$n=40$ 的恢复路径在减速期间的实际消息放大没有任何数字支撑，只有 24 小时生产运行的整体 p99。
4. **乐观路径与恢复路径的负载不均衡**：`SC-COMMIT` 双肩挑"通知"与"持久化"两个职责，若恢复在部分副本已 `SC-COMMIT` 后启动，这些副本既要继续处理 leader lane 消息又要跑自己的恢复 lane。图 7–11 的峰值延迟只报中位数（500 ms 窗口、5 次运行），未报减速期间 CPU/带宽占用，因此无法判断"productive"是否在高负载下退化为"double work"。
5. **安全性证明完整但活性依赖共同硬币与最终送达**（附录 B）：定理 2 给出终止概率 1，每 view 成功概率 $(n-f)/n > 2/3$。但这意味着**期望 view 数约 1.5**，即减速下的额外延迟是"几何分布尾部"而非确定界；对需要硬尾延迟保证的部署（如支付清算），仍需在应用层加超时兜底，这与论文"摆脱超时"的叙事存在张力。

## 关联脉络

- **直接前作与代码基础**：Autobahn（本文复用其数据层与流水策略，也是最主要基线）、PBFT（leader lane 的两阶段全互联取自其防等价阶段）、2PAC / VABA 家族（恢复路径的反序选主与共同硬币思想来源）。
- **被反驳的路线**：QuePaxa 提出的 hedging（时间让步）、ParBFT/Abraxas/Ipotane 等混合 BFT（仍靠异步实例做检测但需跑完多个实例）、Aardvark（基于性能阈值的 leader 监控，只能部分防护）、Ditto/BDT（超时后回落到异步协议）。
- **减速容忍的另一分支**：Copilot（唯一明确形式化 slowdown-tolerance 的 CFT 协议，本文将其扩展到 BFT 并改用延迟指标评估）。
- **同批次相关论文**：[[Zhang-OrderedConsensus-OSDI26]] 讨论有序共识的正确性条件，与本文"提交顺序由哪条 lane 胜出决定"的机制互补；[[Bodega-OSDI26]] 从租约与本地化读的角度降低共识读路径延迟，可与 Ambulance 的写路径优化对照阅读。
- **工程落点**：已在 Sei 生产部署，与 [[RocksDB]] 持久化和云上多区域部署强绑定，其"每 1000 槽一次减速"的观测可作为后续 fail-slow 研究的经验锚点。
