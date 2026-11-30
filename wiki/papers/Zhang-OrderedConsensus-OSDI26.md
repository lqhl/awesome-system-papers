---
type: paper
title: Equal Opportunity：有序共识的公平性正确性条件与 Pompe-SRO 协议
full_title: "Equal Opportunity: A Correctness Condition for Ordered Consensus"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-zhang-yunhao.pdf]]"
source_md: "[[osdi26-zhang-yunhao.md]]"
tags: [ordered-consensus, fairness, mev, randomness, bft]
updated: 2026-11-30
---

# Equal Opportunity：有序共识的公平性正确性条件与 Pompe-SRO 协议

> **原题**：Equal Opportunity: A Correctness Condition for Ordered Consensus

## 核心问题与洞察

区块链上的 SMR 与普通容错复制有一个本质差异：**交易顺序本身就是业务语义**。有序共识（ordered consensus）正是为此在 SMR 规约上追加了一层关于"顺序"的正确性条件，其代表性成果 Pompe 提出的 **ordering linearizability** 保证：若任一正确节点给命令 $c_2$ 的最低排序指示器高于给 $c_1$ 的最高指示器，则 $c_1$ 必在 $c_2$ 之前（§1）。这有效限制了拜占庭节点的影响力，Pompe、Aequitas、Themis 都属于这条线。

本文的出发点是一个尖锐的观察：**限制拜占庭影响并不等于公平**（§1）。ordering linearizability 只约束"时间戳明确分离"的请求，对**同时到达**的请求之间如何排序一言不发——而这恰恰是网络优势发挥作用的空间。作者给出两个有真金白银的实例：

- **抢跑（front-running）**：以太坊上 32 个月内约 **8900 万美元**的清算收益分配受此影响；两个同时发起的清算请求若"欧洲排在前"的概率为 0.75，则 20 万美元利润的期望分配是 15 万 vs 5 万（§2.1）。
- **三明治攻击（sandwich attack）**：需要三条命令出现特定排列 $i_2,i_1,i_3$；以太坊 32 个月内此类攻击提取超过 **1.74 亿美元**（§2.1，图 1）。

作者的核心论证是：**地理偏差本质是"不相关特征"在起作用**，而现有协议（Pompe 的中位数时间戳、Themis 的 γ-batch-order-fairness）根本没区分"相关/不相关特征"，因此无法阻止靠更快网络或更近拓扑系统性偏移结果。

**方法论移植**：作者从法律与经济学的 equal opportunity 文献（Young 的《Equity》与反歧视立法中的 protected class 概念）借来两条公理（§2.2）：**Impartiality**——相关特征完全相同的两个调用，交换其在偏好剖面中的位置不应改变该剖面出现的概率（图 2）；**Consistency**——两条调用的相对顺序只取决于自身特征，加入或移除第三条调用不应改变它（图 3，源自肾移植配对立法）。两者共同指向唯一自然的机制——**积分制（point system）**：只按相关特征打分，同分者**均匀随机**破平。由此得到两个可检验的正确性条件（§2.3）：

- **ε-Ordering Equality**：同一时刻发起、规模为 $n$ 的调用集合 $I$，对任意全序 $\succ$ 有 $|\Pr[\succ] - 1/n!| \le \varepsilon(n)$。$\varepsilon = 0$ 即完全均匀。
- **Δ-Ordering Separation**：若 $i_1$ 比 $i_2$ 早发起至少 $\Delta$，则 $i_1$ 必排在 $i_2$ 前。

理想是 $\varepsilon = \Delta = 0$（定理 2.1：全正确且时间戳精确时可实现），但真实系统只能观测**接收时间**、被网络延迟与地理位置污染，因此必须引入受控随机性——而随机性一旦暴露就能被利用。

## 核心设计

### 1. Secret Random Oracle（SRO，§3.1）

一个只在"协调提交之后"才揭示随机值的抽象，接口三个操作（图 5）：`Reveal(k, s)`（收齐 $s$ 个签名后返回伪随机函数在 $k$ 上的输出）、`Generate(k)`、`Verify(k, p, r)`。四条保证：**Uniqueness**（任意合法 `Reveal(k)` 返回同值，合法 = 至少 $n-f$ 个不同节点的有效签名）、**Secrecy**（未拿到 $n-f$ 个签名则无法区分输出与均匀随机）、**Randomness**（输出是均匀样本）、**Validity**（`Generate` 的证明只能验证唯一正确值）。

### 2. 两种 SRO 实现（§3.2–§3.3）

- **TEE 版**：每节点一个 enclave，初始化阶段通过共识确定共享种子 `seed`；`Reveal` 返回 `RAND(seed,k)`，`Generate` 返回 `HASH(RAND(seed,k))`，`Verify` 检查哈希相等。Uniqueness 来自 `RAND` 的确定性，Secrecy 来自 enclave 机密性，零网络通信。
- **TVRF 版**：把阈值可验证随机函数改造成 SRO——给 `Produce(k)` **追加一个签名集合参数**，验签不通过就必须返回错误而非份额。Uniqueness/Validity 来自 TVRF 的 robustness，Secrecy 来自 unpredictability。

### 3. Pompe-SRO（§3.4）

Pompe 把槽位与连续时间区间绑定（如 500 ms 一格），槽内共识的值是一组 $\langle c, \text{ats}\rangle$，`ats` 由 $2f+1$ 个节点给出时间戳后取**中位数**确定（保证落在正确节点给出的时间戳区间内），命令按 `ats` 排序。Pompe-SRO 的改动极小：**在槽 $k$ 共识完成后**，节点用 $k$ 与该槽的 quorum 签名调用 `Reveal` 取随机种子，为每条命令独立采样噪声 $r \sim D$ 于 $[0, \Delta_{noise}]$，改按 $\text{ats} + \text{sample}(D,r)$ 排序。种子在共识定稿前不可知，因而与共识决策**独立**。

**稳定性（stability）**相应被推迟：设最近定稿槽对应区间 $[t_s, t_s')$，命令 $c$ 只有在 $\text{ats} + \text{sample}(D,r) < t_s'$ 时才进入账本并 stable。

### 4. ε 与 Δ 的基本权衡（§3.5）

这是全文最硬的技术结果。在部分同步模型下（假设 3.1：GST 后，时刻 $T$ 发起的命令，正确节点给出的时间戳落在 $[T, T+\Delta_{net})$）：

- **定理 3.1（分离）**：任意分布在 $[0,\Delta_{noise}]$ 上的 $D$ 都能给出 $\Delta = \Delta_{net} + \Delta_{noise}$ 的订购分离——两周期的误差直接相加。
- **定理 3.2（下界）**：令 $k$ 满足 $k\Delta_{net} \le \Delta_{noise} < (k+1)\Delta_{net}$，把 $[0,\Delta_{noise}]$ 切成 $k+1$ 个宽 $\Delta_{net}$ 的桶。两个样本落入同桶（概率 $\sum p_i^2$）时，**对手可任意决定二者顺序**；由算术平均 ≥ 平方平均得 $\varepsilon(2) \ge 1/(2(k+1))$。
- **定理 3.3（可达）**：取 $D$ 为在 $\{0, \Delta_{net}, 2\Delta_{net}, \dots, k\Delta_{net}\}$ 上均匀的离散分布，恰好达到该下界。
- **定理 3.4（推广）**：$n$ 条同刻调用时 $|\Pr[\succ] - 1/n!| \le \frac{k+n}{(k+1)^n n!}$。

结论是**根本性的**：降低 $\varepsilon$（更多噪声）必然抬高 $\Delta$——公平性与"早期请求先排"之间存在不可消除的张力，而非工程调优问题。

## 关键证据

**实现**（§4）：TEE 版用 Intel SGX，`Reveal` 为 `SHA256(seed + k)`；TVRF 版基于既有 C++ threshold VRF（mcl 库、BN256 曲线），`Reveal` 为合并份额的 SHA512；两者验签均用 secp256k1。作者指出**密码学不是瓶颈**，故优先选实现简单的库。

**测试床**（§5）：CloudLab **12 台 ds430**（Xeon E5-2630、64 GB、Ubuntu 24.04），TEE 版因该 CPU 不支持 SGX 而另跑在 Xeon Silver 4410Y 上。按真实以太坊节点地理分布（US 33%、德 15%、法 6%、芬 6%、新 4%、英 4%、加 3%、日 3%、荷 3%、澳 3%）构造 **80 节点 / 12 城市**拓扑，用 `tc` 注入 WonderNetwork 实测 RTT（最大为堪培拉→奥卢 **296 ms**）；$\Delta_{net}$ 取 **400 ms**（对齐 Solana Alpenglow），按权益折算（如华盛顿机器持 11/80 权益），槽长 **2000 ms**。

| 指标 | 结果 |
|---|---|
| Pompe-SRO 吞吐 | **1893 cmd/s**，Pompe 为 **1842 cmd/s**（未退化） |
| 延迟增幅 | 中位/p99 **1.12×–1.42×**（伦敦客户端 1.29×/1.42×，堪培拉 1.31×/1.12×） |
| 地理偏差消除（$\Delta_{noise}=5\Delta_{net}=2000$ ms） | 最坏 0.55/0.45，即 $\varepsilon(2) = 0.05$ |
| HotStuff 偏差 | $\Pr[M \prec T] = 0.74$（差 0.48），对华盛顿高达 0.83 |
| SRO 延迟 | SGX 计算 SHA256 仅 **3 µs**；TVRF 份额生成 0.4 ms、合并 67 份 6.3 ms（100 节点）、合并 133 份 12 ms（200 节点）；验 200 个签名约 **20 ms** |

**偏差测量（§5.1，图 8–9）**：Pompe 与 Themis 的输出顺序**完全确定性**——Pompe 恒定产出 London ≺ Munich ≺ Washington ≺ Tokyo（反映中位时间戳的城市序）。Themis 在 Washington/London 上因 42/80 接近半数而不强制偏置，但在 London/Munich 上因 62/80 而**被其公平性定义要求**偏向伦敦。HotStuff 轮转 leader 只让东京偶尔领先，$\Pr[M\prec T]$ 仍达 0.74。加入 $[0,\Delta_{net}]$ 噪声即可拉平伦敦与慕尼黑；取 $\Delta_{noise} = 5\Delta_{net}$ 才能在最坏城市对上把偏差压到 $\varepsilon(2)=0.05$（法律语境中"五分之四规则"对应的 45%/55% 阈值）。

**三明治攻击（§5.2，图 10）**：以 AMM 恒定乘积池（常数 1800，状态 $\langle 75,24\rangle$）为例，若攻击者能把命令比受害者早 10 ms 送达全部节点，**所有现有系统都确定性被攻破**（受害者 -500 美元）。Pompe-SRO 下六种排列等概率，受害者期望收益变为 **+\$233**（$=(-500+700+300\times4)/6$），攻击者降为 **+\$67**（$=(800-400)/6$）且伴随 400 美元亏损风险。

**尾延迟代价（§5.4，图 11）**：Pompe-SRO 的 p99 与中位差达 **1672–1816 ms**，远大于 HotStuff 的 **287–592 ms**：共识每 2000 ms 才发生一次（客户端发起后要等），且随机噪声推迟了 stability。前者是 Pompe 的设计选择，后者是本文的固有成本。

## 隐含假设与批判性分析

1. **$\varepsilon(2)=0.05$ 的"可接受"阈值是跨领域借来的，缺乏领域内论证**：作者用美国雇佣/信贷反歧视法中的 four-fifths rule 与机器学习中的 demographic parity 来锚定 5%。但攻击者的收益是**期望值的连续函数**，而 0.55/0.45 的残余偏差意味着在 8900 万美元级别的清算市场上仍有可观的确定性套利空间。论文没有给出"$\varepsilon$ 与攻击者期望收益"的定量曲线，只给了 $\varepsilon \ll 1$ 时收益降一个数量级的单个算例（$10$ ms 网络优势场景）。若攻击者优势为 100 ms 而非 10 ms，需要多大的 $\Delta_{noise}$、代价多大，均未讨论。
2. **$\Delta_{noise} = 5\Delta_{net}$ 意味着 $\Delta = 2400$ ms 的排序分离窗口**：这几乎等于 Pompe 的整槽长度（2000 ms）。也就是说，**同一槽内的命令在排序上几乎完全随机化**，只是被 `ats` 的桶结构勉强保留粗粒度时序。对需要"先到先服务"的应用（限价单撮合、拍卖结算）这个代价可能不可接受，而论文只评估延迟与偏差，没评估**语义正确性**（如 DEX 实际滑点分布）。
3. **SRO 的活性与去中心化假设被 TEE 一站到底**：评估中作者直接选择 SGX 版（延迟低、性能可接受），代价是**必须信任 Intel**——作者自己在 §5.3 明说这是"性能 vs 去中心化的权衡"。而 TVRF 版的端到端延迟数据**完全缺失**：论文只报了 `Reveal` 的分解延迟（合并 6.3–12 ms、验签 20 ms），没有把 TVRF 版本放进 12 城市端到端实验中。考虑到每个槽都要跑一次 `Reveal`，且要验 $n-f$ 个签名，TVRF 版本与 Pompe 的 2000 ms 槽长是否兼容未被验证。
4. **模型是许可链（permissioned）**：$n$、$f$、公钥集合全部已知（§4）。作者辩称转向 PoS 的以太坊与 Solana 也已非无许可，这有道理，但安全论证（$n=3f+1$ ↔ 33% 权益上限）依赖**权益与身份一一对应且静态**；原型不支持节点动态加入/退出，只承诺"可用标准成员变更技术扩展"。而 MEV 攻击者恰恰最擅长在成员变更窗口期动手。
5. **"随机性必须与共识决策独立"这一假设依赖 `Reveal` 的签名集合恰好是**槽的 quorum 签名**：在 Pompe 中这个集合是 `2f+1` 个时间戳提供者，但在 SRO 定义中合法性阈值是 `n-f`，两者数值不同（$2f+1$ vs $2f+1$ 在 $n=3f+1$ 时相等，但语义来源不同）。若实现中把"时间戳 quorum"直接当作"签名 quorum"，就会有 SRO-Uniqueness 与 Pompe-safety 的耦合细节需要额外论证，论文未展开。
6. **攻击者可以换目标而非换顺序**：既然同刻排列被均匀化，攻击者可改为**延迟**受害者命令的提交（destructive front-running，即让受害者落到更晚的槽；论文 §6 提到该概念并批评其他工作未处理）。这完全在 ε/Δ 定义之外——ε-Ordering Equality 只约束"同一时刻发起"的集合，一旦受害者被推到不同槽，条件即不适用。这是本文公平性定义的结构性盲区。

## 关联脉络

- **直接前作**：Pompe（ordered consensus 与 ordering linearizability 的提出者，本文的直接宿主协议）、Aequitas（receive-order-fairness 家族）、Themis（γ-batch-order-fairness，被本文证明"其定义本身要求偏置"）。
- **被批评的公平性路线**：基于"接收顺序"的 first-come-first-served 变体（Aequitas、Themis 等），本文指出它们不区分相关/不相关特征，会**放大**现实世界的系统性偏差；以及仅块内随机化的工作（无法防 destructive front-running）。
- **机制来源**：Fast/HotStuff 家族的 BFT SMR（$n=3f+1$，被 Pompe 复用为共识内核）；阈值 VRF 与共同硬币（用于委员会选举与异步共识的随机性）；TEE 在区块链中的既有应用（Ethereum Sepolia 测试网、Solana BAM）。
- **社会科学根源**：Young 的《Equity》给出"积分制是唯一同时满足 impartiality 与 consistency 的机制"这一结论，本文把它移植到有序共识并**开放**了其逆命题（在有序共识模型中是否唯一，留给未来工作）。
- **同批次相关论文**：[[Ambulance-OSDI26]] 关注 BFT 在减速下的延迟鲁棒性，其"随机选道不可预测"（阈值签名共同硬币）与本文 SRO 的"揭示前不可知"是同一类密码学随机性需求，可对照阅读；[[Jetpack-OSDI26]] 关心顺序承诺跨视图保持，而本文关心同一时刻多条命令的顺序分布，二者共同刻画了"顺序"这一维度的两个正交正确性面；[[Bodega-OSDI26]] 从读路径一致性切入，可与本文"写路径顺序公平性"形成读写两侧的对照。
