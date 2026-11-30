---
type: paper
title: ZENO：用无加密映射加速机密数据库
full_title: "Accelerating Confidential Databases with Crypto-free Mappings"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-huang-wenxuan.pdf]]"
source_md: "[[osdi26-huang-wenxuan.md]]"
tags: [confidential-computing, tee, database, tdx, indirection]
updated: 2026-11-30
---

# ZENO：用无加密映射加速机密数据库

> **原题**：Accelerating Confidential Databases with Crypto-free Mappings

## 核心问题与洞察

机密数据库（CDB）用 [[Confidential-Computing]] 硬件（Intel TDX、AMD SEV-SNP、ARM S-EL2）在不可信云上做加密查询，但性能差距惊人：分析型查询相对明文数据库延迟高至 **79.5×**（§1 引 HEDB 测量）。作者把责任归到一个**行业部署的设计选择**上：现代 CDB 不把整个 DBMS 放进 TEE（那会让 DBA 无法备份、调参、排障），只把安全攸关的表达式算子（如数值 SUM）放进 TEE，形成 split architecture（§2.2）。于是每次跨域调用都要同步加解密，开销**随数据量线性增长**——对 N 行表做 SUM 需要 **2N−2 次解密 + N−1 次加密**（§1，图 1）。

第二个放大器是**字段级加密**：为支持任意字段上的计算，每个字段独立加密，4 字节整数膨胀到 **32 字节（8×）**，因为 AES-GCM 需要 12 字节 nonce 与 16 字节认证标签共 **28 字节元数据**。这同时抬高跨域 RPC 的内存拷贝量与存储足迹，进而放大 I/O。

作者自测 HEDB（commit f48742de，§2.3，图 2）给出更细的分解：即便加了批处理，HEDB 相对明文基线整体慢至 **5.3×**；加解密占 **10.5–62.6%**、密文膨胀占 **13.9–25.5%**；存储膨胀 **1.4–3.1×**。I/O 放大占比在"数据集大于内存"时明显高于"能装进内存"时，说明瓶颈构成随数据规模与驻留性迁移。

**核心洞察**（§1，§3）：根源是一个几十年未被检视的假设——**任何离开 TEE 的数据都必须加密**。作者指出，现代 CDB 其实是拿密文当**指针**去引用 TEE 里的明文，一直在做**基于映射的保护**；现有做法把两件正交的事混为一谈：**间接寻址**与**保护**。正因为密文同时充当两者，才被迫在每次 RPC 上做昂贵加解密。ZENO 拆开它们：**FID 负责廉价间接寻址，加密只负责静态数据保护**。

这个拆分是系统领域的经典原则：capability 系统用 OS 隔离保护不可伪造令牌而非密码学，Unix 用文件描述符这种内核内部映射的不透明整数句柄。ZENO 就是把"密文→明文"映射换成"**索引→明文**"映射，安全来自 TEE 地址空间隔离，引用本身简单且快。表 1（ARM 上测量）显示：现有跨域调用约需数千 cycle 的两次解密 + 一次加密，而 ZENO 的 `Put`/`Get` 只需数百 cycle。

## 核心设计

### 1. 映射存储：把 FID 当数组下标（§4.1）
mapping store 是**紧凑排列的线性数组**，每个敏感字段分配一个整数 FID 直接作数组下标，并**隐藏字段实际长度**（对抗者只看到定长槽）。两个收益：**元数据从 28 B 降到 8 B**，减少 **71.4%**；**O(1) 且 cache 友好的数组访问**，消除树/hash KV 的指针追逐与探测。§7.2 实测：hash 表查找 334.9 cycle、插入 2649.4 cycle，而 ZENO 的 `Get` 113.8、`Put` 316.0 cycle。

**定长与变长分开**：定长类型（FLOAT8、TIMESTAMP）的 `Delete` 只把槽标为可复用，`Put` 覆盖或追加；变长类型（VARCHAR、NUMERIC）维护**偏移数组 + 数据数组**，数据数组借鉴 slab allocator，按 size class 分桶、每桶连续紧凑以抑制碎片。

**分区式状态管理**：mapping store 无法自己推断字段生命周期（算子产出的中间结果可能立刻丢弃也可能最终持久化），草率回收会让活跃 FID 指向已释放存储。作者把值分为**临时**与**持久**两分区：临时值以 `TMP_PARTITION_NUM` 放入；若 DBMS 后续要持久化，ZENO 拦截写路径、用永久分区号再 `Put` 一次（分配新 FID、拷贝值）；临时值一旦确知死亡（被聚合消费完或已迁移）立即回收，查询结束时剩余的直接丢弃。持久值只在 DBMS 明确调用 `Delete`（如 PostgreSQL VACUUM）时回收。

### 2. 利用数据局部性（§4.2）
DBMS 与 mapping store 的访问模式不匹配会在关键路径上引发 major fault。三点设计：
- **时间局部性**：DBMS 先从存储取 FID、再经 mapping store 解析明文，这个**依赖关系造成天然时间对齐**，并带来**免锁**——对同一已分配 FID 的访问已被 DBMS 的并发控制协调好，故 ZENO **只在 FID 分配时同步**，读与槽复用无需额外加锁。
- **空间局部性**：按底层存储布局切分分区，策略可定制——PostgreSQL 每张表是一个 heap file、字段无序放置，就**每 heap file 一分区**；InnoDB 数据在全局有序的固定页（如 16 KB）内字段无序，就**每页一分区**。分区号编码在 FID 高位。
- **预取**：一次随机查找可能涉及**两次串行 I/O**（取 FID + 取明文）。ZENO 拦截 DBMS 的磁盘读、识别目标分区后主动向 proxy 发 RPC，mapping store 于是**与 DBMS 的 I/O 并行预取**该分区。

### 3. 跨域一致性：external synchrony（§5）
DBMS 只能通过 FID 与隐私域交互、看不到 mapping store 内部状态，因此正确性退化为**单向不变量**：DBMS 持有的每个 FID 都映射到有效且最新的明文；反向映射根本不需要存在。mapping store 里的孤儿明文是允许的，因为从 DBMS 可见状态不可达。这正是 **external synchrony**：内部状态（mapping store）与外部可见状态（DBMS 的 FID 集合）区分对待。

由此精确定位出需要协调的时刻——**DBMS 可见 FID 集合变化**与**此可见性需跨故障保持**：

- **Abort**：回滚会让旧 FID 重新可见，故必须保留其映射。ZENO 用类 MVCC 手法：更新时**原地保留原映射**、新值**离位插入**；中止后 DBMS 照常访问原值，被中止的值最终由 DBMS 的 off-path GC 回收（图 4a）。
- **Commit**：隐私域崩溃可能丢掉新建明文而 DBMS 仍能恢复出已提交状态，产生"有 FID 无明文"的破损。核心约束是：**若某 FID 崩溃后可恢复，其明文也必须可恢复**。因两侧都从 WAL 恢复已提交状态，这化简为一条提交时 WAL 顺序规则：mapping WAL 必须先于 PostgreSQL 持久化其 WAL。朴素做法是维护独立 mapping WAL 并同步刷盘——正确但昂贵（同步提交下多一次串行 I/O，还要为它维护一套独立全局顺序、重复 PostgreSQL 的 WAL 排序并加剧提交争用）。ZENO 改为**把 mapping WAL 记录嵌入 PostgreSQL 的 WAL 流**：提交时调 `SealLog()` 生成一条**块粒度加密**记录（含本事务新暴露的映射），在 PostgreSQL 写出提交记录**之前**插入其 WAL 流，之后 PostgreSQL 按 LSN 顺序用原生机制刷盘；块加密进一步**流水线化、并行化**。净结果：关键路径上只多**一次 RPC + 残余块加密**。
- **Recovery**：由 PostgreSQL 的标准 WAL 重放驱动，ZENO 识别嵌入的 mapping 记录并调 `ReplayLog()` 重建。三种结果（图 4b）：① 崩在刷 WAL 前，两类记录都丢，无新 FID 可见；③ 提交记录已持久，则按顺序其前的 mapping 记录也已持久，可完整重建；② 崩在刷盘中间是唯一中间态——可能重建出映射但 PostgreSQL 不暴露这些 FID，且恢复出的映射不会覆盖既有可见数据（按 abort 协议，只在 DBMS 已 GC 掉旧引用后才复用 FID），故只是孤儿。

### 4. 接口与实现（§3，§6）
五个 API：`Put(partition_num, secret) → FID`、`Get(FID) → secret`、`Delete(FID)`、`SealLog(records) → encrypted_records`、`ReplayLog(encrypted_records)`。对算子接口，现有现代 CDB **只需把逐字段加解密换成 `Put`/`Get`**（Listing 1），表达式算子代码完全不变。实现基于 **PostgreSQL 15.5、6.1K 行 C/C++**，运行在 CVM 上；跨域 RPC 采用**免上下文切换**实现（完整域写安全共享内存，隐私域轮询派发）。完整域用 `dm-integrity` 做损坏检测，隐私域用 `dm-crypt` + HMAC-SHA256 做透明 I/O 加密认证，mapping store 后端为 mmap 数组。64 位 FID 编码可配置的 **16 位分区前缀 + 48 位偏移**。

## 关键证据

平台（§7）：ARM 为 **HiSilicon Kunpeng-920 @ 2.6 GHz**（S-EL2、1 TB SSD、Ubuntu 22.04、两个 Secure-EL2 VM 跑 Linux 6.8.0）；x86 为 **Intel Xeon Platinum 8581C @ 4.0 GHz**（TDX、4 TB SSD、Ubuntu 24.04）。两域放在隔离 VM 中，总预算 **32 vCPU + 64 GB**，每个实验扫描两域切分取最优；基线明文 PostgreSQL 用同样预算，客户端 16 vCPU/32 GB，全部固定同一 NUMA 节点。TDX 侧因 CVM 间无安全通道，用 **TD Partitioning** 做"微内核式"部署：隐私域在 L1 VM、DBMS 在 L2 VM、由 L1 控制 RPC 共享内存。

- **TPC-C（图 5，W=100、tmpfs、60 s 预热 + 300 s 测量）**：ZENO 把 HEDB 相对明文 PostgreSQL 的吞吐损失缩小 **18.1–49.8%**（ARM S-EL2）与 **51.5–73.8%**（x86 TDX）。
- **TPC-H（图 6，SF=3、6 GB 内存预算；ZENO 切为 4.5 GB + 1.5 GB）**：HEDB 平均慢 **10.0×**（ARM）/ **23.8×**（TDX），ZENO 压到 **2.3×** / **4.5×**，即相对 HEDB 平均快 **4.4×** / **5.3×**，单查询最高加速 **53.1×**（ARM）与 **94.7×**（TDX）。TDX 上 I/O 密集查询更吃亏，原因是 Linux SWIOTLB bounce buffer。
- **工业负载（图 7，9 条真实复杂查询、schema 匿名化、每表 100 万行、所有列敏感）**：平均加速 **4.6×**（ARM）与 **2.9×**（TDX）；把 HEDB 的 **48.4×** 平均慢降为 **10.5×**（最高 6.0×，ARM），把 **27.6×** 降为 **9.4×**（最高 3.6×，TDX）。
- **存储（表 3）**：三个负载上分别减少 **38.9% / 52.8% / 42.4%**，因为每值只加 8 字节 FID，而现代 CDB 每字段挂 28 字节密码学元数据。
- **因素分解（图 8，TPC-H，累加式，相对前一变体）**：`+Batching`（每 RPC 256 字段）降 5.8%、单查询最高 1.6×；`+Decryption cache`（`boost::unordered_flat_map` + XXH3_64bits、512 MB 跨语句共享）降 21.8%、最高 2.4×；`+O(1) FID lookup`（用 28 字节**补齐** FID 与 HEDB 密文足迹对齐，把"直接索引"与"减少膨胀"两个收益解耦）降 25.7%、最高 **24.7×**；`+Reduced expansion`（换紧凑 8 字节 FID）降 **53.0%**、最高 11.5×；`+Partition` 降 16.6%、最高 6.4×。
- **提交与恢复开销**：开启 mapping WAL 使 TPS 只降 **2.6%**；一次产生 997 字节加密载荷的调用只给提交延迟增加 **18.3 µs**。崩溃恢复实验中 2.6 GB WAL 重放共 **26.3 s**，其中 mapping 记录重放 **4.1 s（15.6%）**。
- **敏感性（图 9，Sysbench、32 表 × 100 万行、明文 7 GB / ZENO 10 GB / HEDB 12 GB、全内存）**：Zipf 0.8 下相对 HEDB 快 **1.1–5.8×**，达到明文吞吐的 **46.6–95.0%**；write-only 模式快 **4.6×**（消除 decrypt-compute-re-encrypt 循环）。均匀分布（局部性差）下仍快最高 **2.3×**；总内存压到 **1 GB**（ZENO 数据集的 10%）时平均仍快 **1.9×**、最低 **2.2×**。

## 隐含假设与批判性分析

1. **安全保证从"密文不可伪造"退化为"FID 不可被外部构造"，而后者最终托付给完整性保护**。§8 论证 FID 对用户不透明、恶意用户无法伪造 FID 访问他人数据；但这要求 FID 绝不泄漏到用户可见接口，而实际实现中 FID 出现在 `dm-crypt` 加密前的块里、PostgreSQL 的堆文件与索引里、也出现在 WAL 流里。作者的防线是"完整域做全盘完整性（`dm-integrity`）以防跨记录交换 FID"——即把 FID 的安全性最终托付给认证加密而非不可伪造性。这与 capability 类比有微妙差别：真正的 capability 由硬件/内核**强制**不可伪造，FID 只是普通整数。
2. **FID 泄漏的元数据比密文更结构化**。作者诚实列出泄漏：FID 含**分区号**（暴露位置）且**单调分配**（暴露分配顺序）。缓解建议是"批量预分配 + 批内随机置换"，但这**未实现也未测量**，且随机置换会直接破坏 §4.2 依赖的空间局部性——这是一个未被评估的真实冲突。
3. **"crypto-free" 这个名字容易过度承诺**。加解密并未消失，而是被推迟并粗化到块级：静态数据仍由 `dm-crypt` + HMAC-SHA256 保护，提交时仍要对 WAL 记录做块加密。ZENO 真正消除的是**字段级的、在查询热路径上的**同步加解密。
4. **最大收益来自"减少字节数"而非"去掉密码学"，论文没有正面强调**。因素分解显示 `+Batching` 只有 5.8%，而 `+Reduced expansion` 一项占 **53.0%**；反过来，用 28 字节**补齐 FID** 的 `+O(1) FID lookup`（最高 24.7×）才是"去掉密码学运算"的净效应，两者量级差一个数量级。推论是：若 AES-GCM 的元数据能压到很小（更短 tag、确定性加密），ZENO 的核心优势会被削弱——论文没有讨论这一点。
5. **一致性论证深度绑定 PostgreSQL 的具体行为**。§5 的正确性建立在 PostgreSQL 的 off-path VACUUM、WAL 按 LSN 刷盘、`synchronous_commit` 语义上；§4.2 提到 InnoDB 的分区策略却**未在 InnoDB 上实现或验证**。更关键的"孤儿明文总是安全的"依赖"只在 DBMS 已 GC 掉旧引用后才复用 FID"——一旦上层提前释放 FID 槽，孤儿就会变成覆盖可见数据的破坏，论文没有给出对这种误用的检测手段。
6. **侧信道被明确排除，但 ZENO 实际上扩大了长期驻留明文的暴露面**。§8 承认有状态隐私域会把明文长期留在 TEE 内存（直到换出到存储），"可能增大数字侧信道的攻击窗口"，理由是"现代 CDB 本来就把密钥长期放在 TEE 内存里，密钥泄漏就等于全部泄漏"。这个类比并不对称：密钥泄漏需要一次精确提取，而长期明文驻留使得**任何**内存访问模式或 cache 时序侧信道都能直接读到数据，门槛低得多；论文对此没有任何定量评估。
7. **对比基线只有 HEDB 一族**。§9 提到 TrustedDB、EnclaveDB、DBStore、SecuDB（整库入 TEE）、纯密码学数据库、oblivious 数据库，但评测中均未出现。因此"ZENO 快"的参照系是"同样有 split 架构的现代 CDB"，而非"机密数据库"这一大类。

## 关联脉络

- **直接基线**：HEDB（modern CDB 代表，双 TEE 区设计——integrity zone 放 DBMS、privacy zone 放算子，用安全信道阻断 DBA 对算子接口的直接访问以防 smuggle attack，并把跨区调用记为密文以便 DBA 重放调试）。ZENO **直接建立在 HEDB 的安全基础上**，只替换值在域间的流动方式。
- **同架构族的工业系统**：AlwaysEncrypted、GaussDB、Operon。作者指出它们**都可把 ZENO 的映射抽象当作 drop-in 性能优化**，但仍需 HEDB 式隔离才能达到同等安全；且 ZENO 的主要性能技术**已集成进 GaussDB**——这是全文最强的落地证据。
- **整库入 TEE 的路线**：TrustedDB、EnclaveDB、DBStore、SecuDB（安全性更强，但黑盒 TEE 破坏 DBA 可维护性，这正是 split 架构存在的理由）。**正交路线**：纯密码学数据库（无需可信硬件）与 oblivious 数据库（隐藏访问模式）；ZENO 的泄漏函数明确接受访问模式、搜索模式、时序、结果规模与比较结果的泄漏。
- **间接寻址与保护分离的思想源头**：capability 系统（不可伪造令牌 + OS 隔离）、Unix 文件描述符（内核映射的不透明整数句柄）。作者还指出 compartmentalization-based confidential analytics 系统（在算子之间于 TEE 边界加密）同样会受益于这一抽象。
- **同批次的对照工作**：本篇与 [[Duhu-OSDI26]] 共享同一个方法论母题——**用地址空间/映射技巧替代数据搬运与密码学开销**：Duhu 用"共享数据但不共享元数据"减少跨节点拷贝，ZENO 用"FID 做间接、加密只护静态数据"消除跨域加解密。[[FORGE-OSDI26]] 与 [[Arctic-OSDI26]] 则在另一轴（同步放大、无锁进展保证）上处理"元数据小而热、数据大而冷"这一同构的不对称性；[[Confidential-Computing]] 与 [[Memory-Safety]] 提供背景概念。
