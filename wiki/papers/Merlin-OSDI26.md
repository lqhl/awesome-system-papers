---
type: paper
title: Merlin：以细粒度对象刻画驱动的自适应缓存淘汰算法
full_title: "Merlin: An Efficient Adaptive Cache Eviction Algorithm via Fine-Grained Characterization"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-li-liujia.pdf]]"
source_md: "[[osdi26-li-liujia.md]]"
tags: [cache-eviction, adaptivity, hit-rate, count-min-sketch, fifo-queues]
updated: 2026-11-30
---

# Merlin：以细粒度对象刻画驱动的自适应缓存淘汰算法

> **原题**：Merlin: An Efficient Adaptive Cache Eviction Algorithm via Fine-Grained Characterization

## 核心问题与洞察

论文从一个反常现象切入：**自适应淘汰算法在实践中系统性劣于静态算法**（§3.2）。作者在 11 个真实数据集、5,423 条 trace 上评测 16 个算法，结论是没有任何自适应算法（ARC、CAR、Cacheus、LeCaR）能在任何一个数据集上取得最高命中率，也无一能在所有数据集上追平 S3-FIFO 或 LIRS。这与调度、资源分配、fuzzing 领域“自适应普遍优于静态”的经验形成鲜明反差（§3.2 称之为 systems research 中的 anomaly）。

为了量化前提，作者提出 **object change rate** 指标（相邻窗口内新出现唯一对象的比例）：以 trace 长度 1% 为窗口，所有数据集都有高变化率、**最高约 45%**（图 1）；图 2 显示四种原始模式（LFU-friendly、LRU-friendly、Churn、Scan）在同一 trace 内频繁交替。

作者归因于三条具体缺陷（§3.3），每条都配了反例 trace：

1. **只对少数典型模式自适应**。Cacheus 显式假设访问序列能由四种原始模式覆盖；ARC/CAR 则隐含假设访问由短期局部性主导，**完全放弃长期局部性**。图 4（Alibaba 742 号 trace）给出 ARC 的结构性失败：Part A 的对象被反复访问但间隔超过缓存容量，ARC 先放入 one-hit list、在第二次访问前就淘汰，因此**无论怎样划分两个 list 的尺寸都无解**。作者换算出：若缓存为 100 ns 的 DRAM、后端为 10 µs 的 SSD，该 trace 上 Merlin 比 ARC 快 **8×**。
2. **基算法/数据结构相互对抗**。图 5（Alibaba 269 号 trace）中四种模式同时存在于一个窗口内，两个基算法都失效，权重怎么调都没用；更糟的是空间自适应（ARC）会盲目改分区尺寸引发 thrashing、策略自适应（Cacheus）会让一个算法淘汰另一个刚缓存的有用对象。证据：只保留单一基结构（ARC-fix）或单一基算法（Cacheus-fix）反而优于完整算法。
3. **跨缓存尺寸鲁棒性差**（图 11）：ARC 与 Cacheus 在 Cloudphysics、Systor、FIU、TencentPhoto 上随缓存尺寸剧烈波动。

**核心洞察**：问题不在“是否自适应”，而在**刻画的表达力**。作者提出四条刻画要求（表 1 对比 ARC / Cacheus / Merlin）：① 粒度要细，不能停在访问序列级（一个序列可能含多种模式）；② 要灵活，不能假设固定的模式集合；③ 必须同时反映短期局部性（recency=hotness）与长期局部性（frequency=popularity）；④ 必须**感知缓存尺寸**——同一访问序列在小于/大于工作集时行为完全不同（反复访问 5 个对象，容量 <5 时 LRU 命中率归零）。

由此得到的方法论转变：**不再靠切换基算法来“自适应”，而是靠动态调整分类阈值来自适应**。这是 Merlin 能避开基算法互相干扰的根本原因。

## 核心设计

### 1. 对象级四分类刻画（§4）
把访问序列切成 **epoch**，每个 epoch 含“与缓存容量等量”的唯一对象访问量。对每个对象计算两个指标：
- **hotness**：当前 epoch 内的访问次数（短期局部性）。
- **popularity**：历史上（不含当前 epoch）访问过该对象的 epoch 数（长期局部性）。

按阈值把对象划入四类：hot-popular、hot-rare、cold-popular、cold-rare。**阈值由缓存尺寸决定**：hotness 阈值取“当前第 S 热的对象的 hotness 值”，popularity 阈值取“第 S 流行的对象的 popularity 值”（S = 缓存容量），理由是“缓存应装最热最流行的对象”。阈值从计数器分布上从高到低累加直到超过 S 求得（图 10，L24–36）。

访问模式不再靠固定集合表达，而是**四类对象数量的分布**——一个连续谱，因此满足要求②。图 6 给出容量为 3 的例子：模式从 Epoch 2 末的 LFU-friendly 变为 Epoch 4 末的 LRU-friendly，对象 A 从 hot-popular（hotness 1 / popularity 1）变为 cold-popular（hotness 0 / popularity 3），分类变化本身编码了模式变化。图 7 的玩具例子（容量 2、序列 `ABABCABD`）中，ARC 因不看长期局部性而退化为 LRU，命中率 **25%**；Merlin 保留 B，命中率 **50%**。

### 2. 单一内聚架构（§5.2，图 8）
放弃“互补基算法”路线，改用职责严格单一的多 FIFO 队列组合，继承 S3-FIFO 骨架并做三处推广：
- **filter queue**（缓存 10%）：快速淘汰疑似 cold-rare 对象，扮演 S3-FIFO small queue 的角色。
- **core queue**（85%）：存 hot 和/或 popular 对象，是主力空间。
- **staging queue**（5%）：两用——对来自 core 的对象起 FIFO-reinsertion 作用；对来自 ghost 的对象在最终淘汰前再验证一次类型。
- **ghost queue**：只存元数据，容量 = 一个 epoch 的对象量，用于纠正 filter 的误判（small queue 会错误过滤掉 hot/popular 对象）。
- **popularity recorder**：count-min sketch 实现，记录过去 **16 个 epoch** 的流行度。

关键不变量：四个 FIFO 队列保证每个对象至少被观察满一个 epoch。

**淘汰协议**（图 9）：hot-popular 优先，其次 hot 或 popular，cold-rare 直接出局。core 队列尾部的 hot&popular 对象**重插入队头**；其余进 staging；staging 尾部对象若仍非 cold-rare 则升级回 core，否则若原自 ghost 就插回原位置、否则彻底淘汰。关键正确性论证：重插入会**递减**（而非清零）hotness 并记录新 epoch 的 popularity，因此对象必然退化为 cold-rare，淘汰循环必然收敛（实测很少迭代超过几次）；清零被明确避免——剧烈降级会引发 thrashing。

### 3. 低开销实现（§6）
- **元数据仅 5 bit/对象**：3 bit hotness 计数器 + 1 bit “来自 ghost” 标记 + 1 bit 访问标记。
- **ghost queue 用哈希表**，每项 8 字节（fingerprint + hotness + 序列号）；序列号支持**惰性删除**（序列号小于 `global - ghost_size` 即为已离开）。
- **popularity recorder 用 count-min sketch**（W-TinyLFU 路线）：**单一 sketch** 而非每 epoch 一个，全局计数器达到 16×缓存容量时整体减半以近似滑动窗口；平均 **1 字节/对象**，误判率 1%。
- 典型 4 KB 对象时总空间开销为缓存容量的 **0.31%**；阈值每 **64** 次插入才更新（`ADJUST_INTERVAL`）。
- 支持变长对象：epoch 按唯一对象的**总字节数**推进，阈值按总尺寸匹配容量求得。
- 多核可扩展：全 FIFO 队列，无 LRU 式整表加锁，元数据更新用原子操作。
- 省事优化：promote 到 staging 时**不**从 ghost 删除，因此无需记录 ghost 内位置；陈旧项不影响正确性——只在 miss 时查 ghost，而此时对象必不在 staging。

## 关键证据

数据集规模：11 数据集 / **5,423 条 trace**，跨 KV、对象 CDN、块缓存三类，时间跨越 2008–2023，合计 **3,380 亿请求、330 亿对象、11 PB 流量（1,837.2 TB）**，对象大小 1 B–4 GB；作者共执行 **38.5 万亿请求、约 100 万 CPU 小时**（§7.1，表 2）。测试机为双路 **192 核 AMD EPYC 9965**，Debian 12 / Linux 6.13.8，关超线程与 turbo。命中率用 libCacheSim，吞吐用 CacheLib。

- **命中率（图 11，§7.2）**：缓存为工作集 10% 时，Merlin 相对 LRU 平均提升 **10.4%**，而 S3-FIFO、Cacheus、ARC 分别只有 **7.1%、6.8%、6.1%**。在 11 个数据集中排名第一的有 **6 个**，另外 3 个排名第二且与最优仅差 **0.5%**；S3-FIFO 作为次优者只在 3 个数据集上第一。
- **相对 dominant algorithm 的鲁棒性（图 13）**：以 Tencent CBS（10% WSS）为例，在 P1（1% CDF）点 Merlin 约为 **88%**，即 99% 的 trace 上至少达到该 trace 最优算法的 88% 命中率；S3-FIFO 约 83%，Cacheus 与 ARC 均约 76%。在 4,611 条 Tencent CBS trace 的 P3 点，Merlin 达 **92.5%**，Cacheus/ARC 只有 87%（约 138 条 trace 落在该点以下）。
- **吞吐与多核扩展（图 14，§7.3）**：在合成的 2 亿请求 / 200 万对象 / 10 µs 后端延迟混合 trace 上，32 线程时比其它算法高 **1.4×–7.8×**。拆分看：相对 S3-FIFO 的约 1.4× 主要来自更高命中率减少后端访问；**移除后端延迟**后（纯管理开销）Merlin 仍比 S3-FIFO 高 **16%**。Merlin 与 S3-FIFO 在有后端延迟时吞吐高 2–3×，说明缓存操作本身不是瓶颈；LRU 与 ARC 持续受 LRU 链表锁竞争拖累。
- **Flash 友好性（图 15，§7.4）**：把 filter 队列与元数据放 DRAM、core/staging 放 flash。相对 ARC 与 Cacheus，Merlin **减少 70% 的写入字节**且绝对命中率提升 **1–2%**；相对 S3-FIFO 写入量几乎相同但绝对命中率提升 **1%**。Flashield 虽省写但命中率大幅下降。
- **参数敏感性（§7.5）**：filter 5–15%、staging 1–10%、ghost 50–200% 范围内命中率稳定，仅少数 trace 波动 >1%；epoch 长度 4–128、CMS 误判率 0.1%–5% 同样稳健。仅 **8%** 的 trace 对 epoch 长度与 sketch 尺寸敏感 >1%（CloudPhysics 约 25%、Alibaba 17%、Tencent CBS 5%）。
- **为什么有效（图 20，§7.6）**：从 ghost 提升的对象的**精度**（提升后再次被访问的比例）与**平均后续命中数**两项上，Merlin 均明显优于 ARC 与 Cacheus——不只是提升得多，而是提升对了。

## 隐含假设与批判性分析

1. **“过去反映未来”这一前提在 2.9% 的 trace 上直接失效，而论文把这归为不可解**。作者分析了相对最优算法差 5% 以上的 adversarial trace，占 **2.9%**，列出三类模式（长期热后骤冷、整体换工作集、scan 与轮换热集交替）。问题在于：这三类恰是现代弹性/多租户环境中**最常见**的负载变化形态——工作集迁移不是异常而是常态。论文的辩护是“这也让静态算法与其它自适应算法失效”，但缺少一个关键对照：在这些 trace 上 Merlin 相对**纯 FIFO/LRU** 是否仍然安全？如果否，则“鲁棒”只成立于相对同类算法。
2. **阈值语义对缓存尺寸的依赖被承认却未闭环**。§6.2 列出两条自述局限：容量极小（对象被迅速淘汰，短期行为不可依赖）与容量极大（单个 epoch 跨越多个模式阶段，hotness 陈旧）时性能退化，并只给出“在 20% WSS 下 5 个数据集第一、0.3% WSS 下 7 个数据集前二”的口头声明而**未展示数据**。更严重的是**动态内存预算**：阈值直接由容量 S 定义，租户弹性伸缩或缓存被回收时阈值语义立刻失效，作者明确留作 future work。
3. **queue 尺寸仍是手工固定值，与“自适应”主张有张力**。filter/core/staging = 10%/85%/5% 由敏感性分析选出后被写死（§5.2、§7.5）。§6.2 承认“如何自适应尺寸仍是 open challenge”。于是 Merlin 的自适应是**只调阈值、不调空间**；它批评 ARC“盲目改分区尺寸”，但自己的替代方案是“完全不改尺寸”——负载极端偏向 scan 或 churn 时的空间浪费未被评估。
4. **count-min sketch 误判构成第二类结构性失败**（1.1% trace）。把不流行对象误判为 popular 会污染分类与阈值计算。缓解手段是 1% 误判率、1 字节/对象，但这是**平均**指标；对象命名空间高度倾斜或哈希碰撞友好的负载下（如攻击者可控 key 的 KV 缓存），CMS 的对抗性退化未讨论。
5. **语义相关性被明确排除，且无法量化**。§7.2 指出“相关负载”（访问个人主页时连带访问头像、帖子、好友列表）无法被任何无语义算法处理，但也承认无法人工统计其占比。这意味着 2.9% 这个 adversarial 比例可能是**低估**，评估存在不可测的系统性盲区。
6. **与 [[LAH-OSDI26]] 的路线对立**：Merlin 用精细在线刻画换取表达力与零训练，代价是组件复杂度与 5 个耦合参数（队列尺寸、epoch 长度、CMS 尺寸、调整间隔）；LAH 用离线预训练换取零在线决策，代价是离线标签与一次性预测。两者提升幅度口径不同（Merlin 对 LRU 10.4%，LAH 对 FIFO 锚定），不可直接比较。更实际的问题是：Merlin 的 per-access 元数据更新在超低延迟场景（L1/LLC 级软件缓存）是否可接受——论文只在 10 µs 后端延迟下测吞吐，未测后端为 DRAM 时的管理开销占比。

## 关联脉络

- **继承与推广的对象**：S3-FIFO（Merlin 直接继承其三队列骨架与 filter/core 分工，并推广为自适应；且更精确地区分 one-hit wonder——S3-FIFO 把所有单次访问对象一并淘汰，Merlin 区分“永不回来”的 cold-rare 与“下个 epoch 会回来”的 cold-popular）、LIRS（IRR 策略次优，高 IRR 对象也可能高频，Merlin 将其归为 cold-popular 并保留）。
- **被批评的自适应路线**：ARC（只对“仅近期访一次”与“仅近期访多次”两类短期模式做空间自适应，且在混合模式下改分区反而引发 thrashing）、CAR（ARC 的 FIFO 版）、Cacheus（策略自适应 SOTA，两个基算法加权切换 + ML 控制权重变化率，在四模式共存的 trace 上必然震荡）、LeCaR（专家权重 + 遗憾最小化）。
- **被区别对待的学习派**：GL-Cache（group 级周期预测，本文基线之一）、LRB 与 HALP（对象特征 + 在线训练推理，本文认为其管理开销与复杂度超过 Merlin）。
- **同批次的对照工作**：[[LAH-OSDI26]]（学习增强启发式，把“学什么”放在 cache-level 参数而非对象刻画上，与本篇形成在线刻画 vs 离线配参的镜像）；本篇则在缓存淘汰层面与 [[FORGE-OSDI26]]（分离式内存缓存的同步放大）、[[Duhu-OSDI26]]（共享分离内存给分布式数据处理）构成“缓存机制—远端内存—同步开销”三层相邻问题。
- **正交工作**：Talus、Cliffhanger（分段缓存消除命中率 cliff，不改底层算法）、SHARDS / Miniature / Kosmo（小规模模型估计缓存配置性能）。
