---
type: paper
title: Acumen：用累加器与安全 GC 实现加密且可问责的实时协同编辑
full_title: "Acumen: A Platform for Encrypted and Accountable Collaborative Editing"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-cottone.pdf]]"
source_md: "[[osdi26-cottone.md]]"
tags: [crdt, collaborative-editing, cryptography, confidentiality, garbage-collection]
updated: 2026-11-30
---

# Acumen：用累加器与安全 GC 实现加密且可问责的实时协同编辑

> **原题**：Acumen: A Platform for Encrypted and Accountable Collaborative Editing

## 核心问题与洞察

协同编辑器（Notion / Google Docs / Office）把明文文档交给服务端处理，隐私与协作天然对立。已有端到端加密文件系统（SUNDR、Depot）不适用于「多方同时改同一份文档」的场景。去中心化安全协同编辑器（SPORC、Snapdoc、ARDTs）虽然能防窃听，但引入了第二个攻击面：**恶意客户端**可以与其他恶意客户端或恶意网络串通，向不同用户发送不一致的编辑，让诚实用户对「正确编辑历史」产生分歧（§1，§3.1 威胁模型：relay server 主动恶意，最多 **n−1** 个客户端被攻陷，依赖可信 PKI 与安全组播）。

论文把需求形式化为四条（§1）：
1. **机密性**——被动窃听者除了网络流量模式外学不到任何东西，**包括访问模式**（例如「A 在位置 k 插入后又删除」这件事本身）；
2. **完整性**——fork-causal consistency（FCC），诚实用户始终落在全局执行图的因果一致子图上；
3. **性能**——实时处理、密文编辑尺寸小、**存储随当前文档规模而非编辑历史长度线性增长**；
4. **安全动态成员**——新成员加入已有文档时，既拿不到历史内容（edit-history privacy），又能验证收到的快照确实是某个 FCC 执行的产物（snapshot consistency）。

第 4 条是最难的一条，因为它内含一个**循环依赖**（§3.2，§5.2）：新用户要在**没有历史**的情况下验证快照一致；而要做到 edit-history privacy，快照又不能携带已被删除的内容。SOTA 系统 Snapdoc 三处都不达标：泄漏访问模式（其 Treedoc 路径长度随编辑历史增长）、只提供**弱**快照一致性（攻击者可从真状态里挑任意子集，例如把「ABC」变成「AC」，见 §D）、性能随历史长度线性退化。

Acumen 的两个关键点（§1）：

- **把密码学累加器用到两个层次上**。Merkle-tree accumulator 提供常数空间表示、集合抗碰撞、与集合基数无关的增删更新（§2.3）。Acumen 同时维护 **operation set accumulator（acc）**与 **Treedoc accumulator（tacc）**，再加上 7 个元数据字段构成**签名状态描述符（state descriptor）**。作者的关键判断是：把累加器从「操作集合」扩展到「CRDT 内部结构本身」，就同时消掉了 SOTA 里变长的编辑数据——既堵住模式泄漏，也让状态验证变成 O(1) 比较而非重放。
- **安全垃圾回收（GC）**。要让存储随当前文档大小走，就必须删掉历史；但快照一致性要求「每个快照都要足以重建其他所有用户的状态」，于是「只有所有人都删了才能删」构成死锁。论文用**二阶异步 GC**（primary/secondary 双对象 + 二阶最小版本向量 `GCVV`）打破这个循环（§5.3.4）。

## 核心设计

### 1. 基础协议：版本向量 + 每用户哈希链（§4）
三类操作 Insertion / Deletion / AddUser，每条操作携带自身版本向量（version vector）与**所有用户的最新历史哈希** `HH_update`。接收方验证两件事（图 2）：因果依赖已处理；`HH_update` 与本地每个用户在该版本向量处的前缀哈希一致。因为 Acumen 用**每用户一条哈希链**表示整个 DAG（而非 SPORC 那样靠中心服务器做全序），这一步同时完成了「总序化单个用户的操作」与「检测 equivocation」。

操作哈希刻意不使用原始字节串，而是 `H(op) = H(op.metadata, PRF(op.rand, op.data))`，其中 `op.hdata = PRF(op.rand, op.data)` 是中间数据哈希（§4.1.1）。这个设计在 §5.2.3 才显出必要性：tombstone 与 placeholder 直接复用 `op.hdata` 计算哈希，从而**删掉字符数据后哈希值不变**。

### 2. 消除访问模式侧信道：定长路径（§5.1）
Treedoc 节点原本序列化从根到叶的完整路径，路径长度直接反映访问模式——N 次尾插得到长度 N 的链，平衡编辑只有 O(log N)（表 1 用 `bal./WC` 区分这两种情形）。Acumen 把路径换成**只含父节点 disambiguator 的定长路径**（即 Treedoc 原始论文的「树表示」，加上原子本身也以缩减形式发送）。代价是需要 reliable causal broadcast（RCB），但 Acumen 本来就需要 RCB 做哈希链验证，所以是零额外成本。作者明确指出 **Snapdoc 的构造无法做这个改动**——它的快照验证显式依赖每条操作编码完整根到叶路径。

### 3. 强快照一致性 + placeholder（§5.2）
定义 1（强快照一致性）：快照 S 一致，当且仅当存在一个 FCC 执行 E，使得 `S_snapshot = exec(∅_s, E)`——即新用户的状态等价于「一个诚实的 s 处理了直到该点的完整历史」。对比 Snapdoc 的「子集」检查，这里要求**精确相等**。

验证流程（图 3）对快照中每个用户 u：(a) 用签名状态描述符验证重建出的 `S_u`；(b) 从快照操作集按 `VV_o ≤ VV_u` 切出该用户的操作集与 Treedoc 节点集；(c) 计算该用户的 **edit-history private operations**（u 见过插入、但对应删除 u 还没见过）；(d) 把这些节点标成 placeholder；(e) 在 `VV_{u,min}` 上做 GC；(f) 比对 `accumulate(O_u) = acc_u` 与 `accumulate(T_u) = tacc_u`；(g) 把 `O_missing = O_S \ O_u` 应用到重建状态，验证终态与快照终态逐字段相等。

**核心洞察（§5.2.3）**：即将被删除的操作/节点的**原始字符数据对 `exec` 的结果无关**。于是用 placeholder（`data, rand = null`、`tombstone = False`）替代真实节点，配合哈希定义使 placeholder 哈希等于原节点哈希，就把「状态相等」放宽成「相等至 placeholder」（定义 2），而累加器比较仍然严格成立（引理 C.1）。定理 1 保证：只要 `E` 中存在指向每个 edit-history private 插入的删除，`exec(S'_u, E) = exec(S_u, E)`。定义 2 还刻意加了约束——placeholder 集合必须**恰好**是 edit-history private 插入集合，否则恶意快照创建者可以不带删除操作地把节点标成 tombstone。

### 4. 二阶异步 GC（§5.3）
- **因果稳定（causal stability）**：`VV_o ≤ VV_min`（对所有用户版本向量取逐分量最小）。本地版本 `VV_{u,min}` 对每个用户取「u 视角下 v 的最新版本向量」再逐分量取最小。**CST（causally stable tombstone）**= 其删除操作已因果稳定的 tombstone——这类节点永远不会再被并发插入当作父节点引用。
- **flatten 替代分布式共识**：原版 Treedoc 要靠共识把子树拍平成兄弟列表；Acumen 定义一个**异步 flatten**，把一条边压缩（用子节点替换 CST 节点）。充分的**安全性条件只需一条**：节点 N 可被 flatten，当且仅当其父节点 P **也是 CST**（§5.3.2）。这样就不会有未来插入把 P 当父节点，全序不被破坏，因此**不需要分布式提交协议**。
- **保住 SEC**：GC 是非交换操作，而「本地因果稳定」在相同执行下不同用户可能判断不一致（例子：A 插入并删除一个字符，B 处理了这两条，A 认为未稳定不剪、B 认为稳定剪掉）。解法是让 CST 集合按**发送方的本地因果稳定**定义——处理操作时用该操作携带的 `VV_min,op` 作为 `VV_gc`，创建操作时用本地 `VV_min`（§5.3.3，附录 A 给出 GC 之间可交换、GC 与插入/删除可交换两条引理）。
- **二阶 GC（§5.3.4）**：维护 **primary** 与 **secondary** 两份操作集与 Treedoc。操作同时应用到两份；primary 按 `VV_min` 正常回收，状态描述符在 primary 上计算；secondary 只回收到「仍能重建每个用户状态描述符」的程度，即 `(O_v, T_v) = GarbageCollect(O^{(2)}_u, T^{(2)}_u, VV_{v,min})`。为此引入 **GCVV**（对每个用户的 `VV_{v,min}` 再取逐分量最小）作为 secondary 的回收水位。这就是「打破循环」的机制：历史并非永远保留，只需要保留到**所有用户共同见证的最低回收水位**。

## 关键证据

### 本地性能（§6.1，表 6）
工作负载用 Automerge 原论文的**真实编辑轨迹**：**182,315 次单字符插入 + 77,463 次单字符删除**，N = 5 用户轮转（第 k 次编辑由 `k mod 5` 执行并被其余用户立即处理），机器 c2-standard-16（16 vCPU / 64 GB）。

- Acumen 与 Automerge 的本地操作处理都 **< 1 ms**；Snapdoc 的插入/删除耗时正比于编辑历史长度，**仅 850 次编辑后已逼近 200 ms**（表 6）。
- 远端更新处理（图 6）的主要开销是累加器更新，每条操作约 **2λ 次哈希计算 + hashmap 插入**，基本恒定；GC 占比很小（用户都比较新时符合预期）；随编辑数增长的部分主要来自往 Treedoc 及其兄弟列表插入。
- **更新尺寸（图 7）**：Acumen 与 Automerge 恒定；Snapdoc 线性增长，**约 1000 次编辑（约 200 词）后单条更新已达 7 MB**。

### 快照性能（§6.2，图 8）
参数网格：`|users| ∈ [1,10]`，`|ops| ∈ {0,10,50,100,200,400,1000}`，快照前删除剩余字符的 0% 或 90%；因 Snapdoc 内存需求过高，统一跑在 n2-highmem-48（48 vCPU / 384 GB）。

- 加载时间随用户数近似线性（每个用户多一个状态描述符，尺寸影响是加性的、较弱）；Automerge 基本不随用户数变化。
- 编辑历史 / 当前文档规模比值越大，Acumen 优势越大：**0% 删除场景加载时间快约 1 个数量级**；**90% 删除且用户数少时接近 2 个数量级**；尺寸上，**90% 删除 + 1000 次编辑时快 3 个数量级**。原因是 Snapdoc 快照里 Treedoc 路径长度随历史增长，即使能排除大部分已删除节点，剩余节点仍极大。

### 端到端延迟与吞吐（§6.3，表 7）
客户端 c2-standard-8、中央 relay c2-standard-30，每个用户反复键入并删除论文摘要（约 **800 字符**）；基线是同一网络框架但不做本地处理的 200 字节编辑收发。

- 直接 client–server ping RTT 约 **0.125 ms**；Acumen 在大文档下延迟仍在**个位数毫秒**，扣掉基线后协议自身平均开销 **< 1 ms**。
- 吞吐随活跃用户数**反比**下降（每个用户要等 N−1 条更新才发自己的），但在大用户数下仍保持**数百 ops/s**。
- 摘要声称可支撑 **25 用户各以 60 WPM 同时输入**且延迟与可用性退化可忽略——这是论文的 headline 数字，注意它对应的是「本地操作 + 网络轮转」的稳态，而非最坏情形。

## 隐含假设与批判性分析

1. **「访问模式」只被部分隐藏，作者自己也承认**。§3.2 明确说 edit-history privacy **不隐藏快照创建前的访问模式**，因为 Treedoc 对象结构本身必然泄漏先前操作的因果顺序。定长路径只消掉了「路径长度」这一个侧信道，而**操作数量、时序、以及 tombstone 的空间分布在结构上仍可见**。§3.1 的 non-goals 又排除 DoS 与**时序攻击**——这恰好是协同编辑最实用的侧信道（谁在什么时候打了字）。所以机密性主张的边界应当理解为「内容 + 路径形状」，不是「编辑行为」。
2. **placeholder 机制的安全性完全押在「哈希不变」这一构造上**。定理 1 的成立依赖「删除是幂等的」以及 placeholder 被删除后与真节点不可区分。但这也意味着：**任何能构造出相同 `hdata` 的路径都会破坏区分性**——前缀 `PRF(op.rand, ·)` 的抗碰撞性成为新的可信基，而 `rand` 被置为 null 之后（`data, rand = null`），placeholder 与「原本就是空字符且被随机化」的节点在哈希上不可区分。作者用定义 2 的「恰好相等」约束挡住「无故标 tombstone」，但这是一个**结构性约束而非密码学约束**，其强度需要靠验证器实现来保证（图 3 第 4 步只检查「最终 Treedoc 中不存在 placeholder」）。
3. **GC 的正确性依赖「所有用户都比较同步」**。论文说 GC 占比小是「用户都比较新时符合预期」（§6.1），而 secondary 对象只能回收到 `GCVV` 水位。**一个长期离线或故意不确认的成员会永久钉住回收水位**（恶意客户端可以一直不推进自己的版本向量），使存储退化为历史线性——这正是 GC 想解决的问题。论文没有讨论这个「恶意惰性成员」攻击，威胁模型里也无对应机制。
4. **规模天花板很明确**。评测最多 10 用户 / 1000 次操作；headline 是 25 用户 × 60 WPM，约等于 25 × 5 字符/秒 = 125 ops/s。但快照验证要对快照中**每个用户**做一次重建 + 重放 + GC + 累加器比对（图 3 第 5 步是一个 O(|users|) 循环，每轮内含一遍 `O_missing` 重放），因此快照加载成本随**用户数 × 历史长度**双线性增长。对「百人协作文档」「长期运行的 wiki」这类真实协同场景，论文没有给出外推依据。
5. **表 1 的对比把用户数当 O(1)**。这是形式化的便利，但也意味着 Acumen 相对 Snapdoc 的「几个数量级」优势是在小用户数下取得的；用户数一多，状态描述符与逐用户重建的常数项会主导，而 Snapdoc 的劣势（变长路径）反而可能被摊薄。
6. **威胁模型假设可信 PKI 与安全组播**，且「至少有一个快照中的用户是诚实的」（§5.2.1 脚注 2）。若快照创建者本人恶意且**快照内所有用户串通**，验证退化为「内部自洽」——这与 Snapdoc 的问题同源，只是 Acumen 收紧了「子集 vs 精确相等」这一层。

## 关联脉络

- **直接对比基线**：Snapdoc（首个实现 CRDT 快照一致性、但弱一致性 + 泄漏访问模式 + 历史线性开销）、Automerge（无安全保证的 CRDT 库，性能上界参照）、ARDTs（对称加密 + 半诚实服务器）、SPORC（OT 路线 + 中心服务器全序）。
- **不可信存储血脉**：SUNDR、Depot（签名版本向量 + fork-causal consistency 的原始提出者），本文的 FCC 定义与证明结构直接沿用 Depot。
- **CRDT 与 GC 文献**：Treedoc（本文的 Treedoc 定长路径改动即其「树表示」）、Logoot、Peritext、Yjs、RGA 类工作；树形 CRDT 的异步 GC 前作（Kleppmann 等人的 move 操作、Zawirski 等人的两阶段 rebalancing）只处理元数据或叶子，本文声称是**首个覆盖内部节点的完整 Treedoc GC**。
- **密码学构件**：Merkle-tree accumulator（Camacho 等人）、Benaloh–de Mare / Baric–Pfitzmann 累加器、PRF、安全群组消息（Signal、Matrix、Weidner 等人的去中心化密钥协商）。
- **概念页**：[[Confidential-Computing]]、[[Memory-Safety]]；与本批次的 [[Osprey-OSDI26]]（安全计算中的虚拟内存）同属「把密码学原语塞进系统数据结构」的路线，但 Acumen 保护的是**协作状态的一致性**而非计算过程的隐私。
