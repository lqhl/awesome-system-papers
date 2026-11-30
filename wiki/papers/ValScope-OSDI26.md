---
type: paper
title: ValScope：集合与值语义统一的 DBMS 逻辑错误蜕变测试
full_title: "ValScope: Value-Semantics-Aware Metamorphic Testing for Detecting Logical Bugs in DBMSs"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-lin-li.pdf]]"
source_md: "[[osdi26-lin-li.md]]"
tags: [dbms-testing, metamorphic-testing, test-oracle, sql, logical-bugs]
updated: 2026-11-30
---

# ValScope：集合与值语义统一的 DBMS 逻辑错误蜕变测试

> **原题**：ValScope: Value-Semantics-Aware Metamorphic Testing for Detecting Logical Bugs in DBMSs

## 核心问题与洞察

DBMS 的**逻辑错误（logical bug）**不崩溃、不报错，只静默返回错误结果，危害远大于崩溃类缺陷。检测它的根本障碍是**测试预言（test oracle）问题**：如何判定一条复杂 SQL 的正确输出？在三条路线上——差分测试（依赖跨 DBMS 语义一致、且无法发现单实现独有缺陷）、oracle-guided synthesis（PQS，一次只推一行 pivot row，覆盖面有限）、蜕变测试（MT）——MT 已成为主流，因为它在**成对系统变换的查询之间建立预期语义关系**，无需 ground truth（§2.3）。

作者的洞察是对 MT 现有两代 MR（metamorphic relation）的**表达力缺口**：

- **等价类 MR**（NOREC、TLP）：要求原查询与变换后查询输出严格相等。但变换被约束在「保留全部算子与谓词、只改结构形式」的范围内，两条查询往往**共享同一个错误算子**，于是产生「相同但同样错误」的结果（§2.3）。
- **集合语义近似 MR**（PINOLO）：把谓词放宽/收紧，生成 over-/under-approximation，用结果多重集的包含关系判定。它把可检测空间扩大了一个维度，但**只推理元组是否属于结果集，不推理元组的值是怎么算出来的**（§1）。

于是出现一个盲区：聚合与算术把（多）集塌缩成标量，当**元组集合完全不变、只是值算错**时，集合包含关系仍然成立。论文给出的真实案例是 MySQL Bug #119321（图 1）：原查询 `SUM(DISTINCT t1.c4 * 2)` 返回 72，语义保持地改写为 `SUM(DISTINCT t1.c4)` 后应为 36，MySQL 却返回 **NULL**——`SUM(DISTINCT)` 在聚合中被错误处理。PINOLO 对此完全无感，因为结果集自始至终没变。

因此论文提出**值语义近似（value-semantic approximation）**：用「值的变动方向（单调度）与幅度的可预测性」作为 oracle，与集合语义近似互补，并进一步定义**近似传播（approximation propagation）**——局部 mutation 沿 SQL AST 向父算子传播时，语义层级（set/value）如何翻转、方向（$\sigma=\pm1$）如何累积，最终在根节点物化为一条可校验的全查询级关系。

## 核心设计

### 1. 形式模型：两级近似 + 四类传播（§3）
- **集合语义近似**（定义 3.1）：$q_1 \preceq^s_D q_2 \iff R(q_1,D)\subseteq R(q_2,D)$，对偶地定义 $\succeq^s_D$，构成查询上的偏序格。
- **值语义近似**（定义 3.2）：先确定比较基准 $G$（有 `GROUP BY` 则取 group key，否则按非目标列做确定性排序对齐元组），再对共享目标列集合 $C_t$，逐组要求 $V_{q_1}(g,c)\ge V_{q_2}(g,c)$（或 $\le$）。一个定义同时覆盖「聚合的逐组比较」与「非聚合结果的对齐比较」，比较遵循 SQL 数据类型的全序。
- **近似传播**（定义 3.4）：每个算子 $op$ 由两个属性刻画——输入/输出语义层映射 $\alpha_{in}\to\alpha_{out}$ 与方向 $\sigma(op)\in\{+1,-1\}$。四类规范形式（表 2）：
  - **Set→Set**：`EXISTS` 保序，`NOT`/`NOT EXISTS` 反序；
  - **Set→Value**：`MAX`/`SUM`/`COUNT` 对输入集单调增（$\sigma=+1$），`MIN` 反序（$\sigma=-1$）；
  - **Value→Value**：`x + c`（$c\ge0$）保序，取负反序；
  - **Value→Set**：`x > c` 对增大的 $x$ 更易成立（扩集，$\sigma=+1$），`x < c` 则收缩（$\sigma=-1$）。

  从而一条局部 mutation 的全局效果可以符号化推演。图 4/算法 1 给出完整例子：`MAX(c1)→MIN(c1)` 起始于 value 层、$\sigma=-1$；经 FROM 子查询提升为 set 层（$+1$）→ `WHERE x>100` 过滤（set 层、$-1$）→ 外层 `COUNT(*)` 塌回 value 层（$+1$）。累计符号 $(-1)(+1)(-1)(+1)=+1$，结论是 $q_1\preceq^v_D q_2$。

### 2. 生成–变异–验证流水线（§4，图 2）
- **原始查询生成**（§4.2，图 3）：在 PINOLO 的语法基线上扩展出 JOIN 全类型与条件、`WITH` CTE、`FOR UPDATE` 行锁、`GROUP BY ... HAVING`、`ORDER BY`、带类型转换的嵌套函数与 `CASE`。关键差异是**支持聚合**：PINOLO 因模型限制无法生成含 `GROUP BY`/`HAVING` 的查询，而值语义近似正是在这里才有意义。
- **26 个近似 mutator**（§4.3，表 1）：17 个集合语义 + 9 个值语义，覆盖关系（`UNION→UNION ALL`、`INTERSECT→UNION`）、谓词（`TRUE/FALSE` 常量、`<`→`<=`）、聚合（`COUNT(DISTINCT c)→COUNT(c)`、`AVG(c)→MAX(c)`）、表达式（加减/乘常数）。
- **传播分析**（§4.4）：自底向上遍历从变异点到根的祖先链，每步先用 `DEPENDSON(parent, child)` 剪掉语义不依赖该子节点的父节点，再查表更新语义层与累积符号。
- **结果校验**（§4.5）：按预测关系检查子集/超集或逐组单调不等式，违背即为疑似逻辑错误。

### 3. 工程实现（§5）
Python 实现 **13,455 行**。数据库填充在 PINOLO 基础上按列类型生成合法值并注入边界值（极大/极小数字、大小写混排文本），并显式指定部分列的符号以激活算术类 mutator；AST 由 SQLGLOT 解析；报告先用 SQLESS 做 delta-debugging 化简，再按「最早可复现的 bug-involved 版本」去重，最后人工复核。跨方言适配可借 QTRAN 自动化。

## 关键证据

评测跑在 104 核 Xeon Gold 6230R + 500 GB 内存、Ubuntu 20.04，覆盖 6 个 DBMS（MySQL 9.4.0、MariaDB 12.0.2、Percona 8.0.43-34、TiDB 8.0.11、OceanBase 5.7.25、PolarDB X-Cluster 8.0.32），整个实验持续约一个月（§6.1）。

- **新发现量（表 4）**：共 **67** 个此前未知的逻辑错误 —— MySQL 23、MariaDB 10、OceanBase 7、Percona 10、PolarDB 12、TiDB 5；其中 **57 个已被确认**，10 个待定。MySQL 有 1 个被标为 serious，MariaDB 全部 10 个被标为最高的 "Major" 级别（§6.2）。
- **错误的形态分布**（§6.2）：57 个确认错误中 **45 个涉及子查询**、17 个与聚合函数相关、6 个源于表达式中的数值计算；19 个涉及 JOIN、22 个涉及 `GROUP BY`/`HAVING`（类别不互斥）。
- **确实是「值语义」带来的收益**：所有报告都源自近似框架，其中 **43 个最终违背的是值语义关系**，**32 个必须跨维度传播推理**（set↔value 互相转换）才能判定。
- **mutator 谱偏斜（图 5）**：Top-10 里 `R1（删除 DISTINCT）` 与 `R18（COUNT(DISTINCT c)→COUNT(c)）` 贡献最大，说明**去重与聚合语义**是当前 DBMS 的高发错误源；谓词放宽（R5）、JOIN 变换（R17）也稳定出活。
- **吞吐与成功率**：生成速率 1960–2000 查询/秒（六个 DBMS），执行成功率 87%–93%，PolarDB 例外仅 **72%**；**67 个错误中 61 个（>90%）在头 24 小时内被发现**（§6.2）。
- **对比实验（表 5，24 小时同条件）**：在双方都支持的 DBMS 上，ValScope 比 PQS 多 28、NOREC 多 10、TLP 多 20、DQP 多 36、PINOLO 多 40、EET 多 23 个错误。对 24 小时内发现的 61 个错误，人工改写为各 baseline 的 oracle 形式后，PINOLO 只能检出 12、DQP 6、TLP 4、NOREC 2，**48 个（78.9%）是 ValScope 独有**（§6.3）。
- **长期潜伏性（表 6）**：57 个确认错误中 **48 个的引入版本早于 2020 年**（即 2020 年后所有方法在其大规模评测中都没发现），另 5 个引入于 2020–2023 之间；每个被测 DBMS 都至少有一个潜伏超过 3 年的错误，**最长潜伏 20 年**。

## 隐含假设与批判性分析

1. **单调度假设是全部值语义 oracle 的前提，而它排除的恰是现实中常见的函数**：`SIN`、`ABS`、`ROUND`、复杂 `CASE` 都不单调，作者只给了一条部分补救——把非单调但确定性的表达式视作原子 `exp`，再用 `exp + 2`、`exp * k` 这类单调外层变换去测（§7）。这意味着**值级错误的检测能力在非单调算子上退化为「只能测外层」，无法判定内部计算是否错**。更严重的是非确定性函数（`RAND()`、`NOW()`）被判为 out of scope，因为它违反「同一次执行可比」的稳定性假设——而现实查询里这两个函数并不罕见。
2. **浮点容差与 NULL 语义的「规范依赖」被当作假阳性处理，可能同时漏报与误报**：作者用 $\varepsilon_{abs}/\varepsilon_{rel}$ 容差吸收 `SUM`/`AVG` 的舍入误差，用 NULL-aware 规则避免把三值逻辑差异当 bug，且 vendor-specific 行为靠**人工验证**（§7）。但真正的逻辑错误完全可能表现为「精度偏差略超容差」或「在某个 NULL 组合下才出现的错误聚合」，这类错误会被容差与人工判断悄悄吃掉。文中「实践中未观察到持续的假阳性」是自述而非量化度量，论文没有给出误报率的数字。
3. **基线对比的条件不对称**：60 个错误的「增量」只在双方共同支持的 DBMS 上计算（表 5 注），而 78.9% 独有率是通过**人工把每个错误改写成各 baseline 所需的变换形式**得到的（§6.3）。人工改写可能无意识地选择了对 baseline 不利的形态；反过来，baseline 若有自己的 mutator 组合，或许能覆盖另一些错误。缺少「同等人工预算下的交叉验证」这一对照。
4. **「未知错误」的确认口径依赖开发者归类**：57/67 已确认、PolarDB 执行成功率仅 72%、MySQL 的 23 个中有 1 个 serious——这些数据同时暗示生成器在部分方言上的语义保持较弱（大量被自身判为非法/不可执行的查询被丢弃），有效测试密度可能被 1960–2000 q/s 的表观吞吐高估。
5. **没有覆盖并发与事务语义**：本文聚焦 DQL 的 `SELECT`（§2.1），完全不涉及事务隔离、MVCC 可见性、并发下的聚合（这些是 OSDI'23 图 oracle 工作的领域）。因此 ValScope 与「事务性逻辑错误」检测是正交的，其 67 个错误的数量不能代表 DBMS 逻辑错误的整体分布。

## 关联脉络

- **蜕变测试谱系**：PQS（OSDI'20，pivot row）→ NOREC（FSE'20，优化/非优化等价）→ TLP（OOPSLA'20，谓词分区）→ DQP（SIGMOD'24，差分查询计划）→ EET（OSDI'24，等价表达式变换）→ **PINOLO（ATC'23，集合近似）** → ValScope（集合 + 值近似）。ValScope 的定位是**唯一跨 set/value 两级推理**，并首次让 MT 支持 `GROUP BY`/`HAVING`。
- **DBMS 测试输入生成**：SQLSMITH、SQUIRREL、GRIFFIN、DynSQL、SQLRIGHT（覆盖率引导）、QPG（查询计划引导）、QTRAN（跨方言改写）——与 ValScope 正交互补，可作为高质量查询来源。
- **方法论关联**：与 [[Fuzzing]]、[[Static-Program-Analysis]]（用 AST 上的传播规则做符号推理）、[[Formal-Verification]]（近似关系的偏序结构本质上是一种抽象解释）共享思想；对 [[RocksDB]] 等存储引擎的测试则属于另一条崩溃/一致性 bug 谱系。
- **同批次相关工作**：[[Ote-OSDI26]] 从 Web 应用提取数据库访问控制策略，二者共同关注「数据库语义层的正确性推理」但在不同层（策略 vs 查询结果）。
