---
type: paper
title: "EYWA：用 LLM 自动构建协议模型来做模型测试"
full_title: "Eywa: Automating Model-Based Testing using LLMs"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-mondal.pdf]]"
source_md: "[[nsdi2026-mondal.md]]"
tags: [model-based-testing, llm-code-generation, symbolic-execution, differential-testing, protocol-testing]
updated: 2026-11-30
---

# EYWA：用 LLM 自动构建协议模型来做模型测试

> **原题**：Eywa: Automating Model-Based Testing using LLMs

## 核心问题与洞察

模型测试（MBT）的现代形态已被证明有效：SCALE 之于 DNS、MESSI 之于 BGP——用户手写一份可执行的 RFC 语义模型，用符号执行（Klee）系统枚举覆盖模型不同路径的测试，再对多个实现做差分测试。问题在门槛（§1 的 C1–C3）：手工建模型（SCALE 的 DNS 模型花了 3 个多月）；输入合法性要求必须显式建模，否则符号执行产出大量非法测试；有状态协议的测试是「状态 + 输入」对，还得先把实现驱动到目标状态。

LLM 自带 RFC、标准、论坛、博客里的协议知识，可以降低建模成本，但两个新问题接踵而来：让它一次性生成完整协议模型会漏关键细节（C4），而且它会幻觉（C5）。

三条对策（§1）：

- **S1 模块化合成**：用户只给「要测哪些组件、每个组件的输入输出类型与自然语言描述、组件间的依赖图」，LLM 分别实现每个 `FuncModule` 再按图拼接。合法性约束本身就能写成一个模块（`RegexModule`），于是符号执行只会拿到合法输入——C1、C2、C4 一起解决。模块化还让用户保留对模型结构的精确控制（只测感兴趣的几个组件，或隐去二进制编码细节）。
- **S2 状态图**：有状态协议额外让 LLM 生成一张状态转移图，对每个测试用例在图上做 BFS，找出把实现驱动到目标状态的输入序列，前置到测试上。
- **S3 把幻觉当特性**：生成 k 份模型、分别跑符号执行、结果取并集。因为**差分测试下模型不是 oracle**——它只负责产生多样的测试输入，符号执行给出的"期望输出"错了也不影响发现实现之间的不一致。

S3 是全文最关键的工程判断：它把对 LLM 的正确性要求从「模型必须对」降级为「模型必须多样」。

## 核心设计

**架构**（§3.1，图 3）：用户写 EYWA Python 库描述 → **Prompt Generator** 为每个模块生成 user prompt + system prompt，取回 C 实现 → **Symbolic Compiler** 生成带 `klee_make_symbolic` 的 main（即 Symbolic Harness），并为预定义模块（`RegexModule`）生成 C 函数 → 拼成完整模型 → **Test Generator** 用 clang 编到 LLVM bitcode，在 Docker 里跑 Klee → 把结果反序列化回 Python 值。整条链路重复 k 次。

**类型系统**（§3.2，图 4）：`Bool` / `Char` / `String(maxsize)` / `Int(bits)` / `Enum` / `Array` / `Struct` / `Alias` / `Arg`。无界类型必须给上界，否则 Klee 的搜索无法收敛。

**依赖图**（§3.3）：`Pipe` 是顺序组合（一方输出接另一方输入）；`CallEdge` 表示某模块可以调用另一模块——被调方先向 LLM 要原型，另一个独立 LLM 调用生成实现。这条机制把"一个大模块"拆成多次 prompt，正是解决 C4 的手段。

**Prompt 工程**（§3.5，图 5、图 6）：system prompt 明确要求只加 import、不改用户类型定义、不自造 `main()`、不用不适合符号执行的 C 函数，并给一个输入输出范例。实验中发现 LLM 误用 `strtok` 的副作用导致模型出错，最终靠 system prompt 禁用解决（§5.2）。

**有状态协议**（§5.1，图 7）：用第二次 LLM 调用把生成的 SMTP 代码翻译成 `(state, input) → state` 的 Python 字典，BFS 找驱动路径，每个测试后重置服务器。

**实现**：约 2K 行 Python + 200 行 C（§4）；GPT-4（Azure），temperature 0.6、k = 10（附录 B 说明理由）。

## 关键证据

- **模型规模**（表 2）：DNS 8 个模型（CNAME / DNAME / WILDCARD / IPV4 四种单类型匹配、FULLLOOKUP 全流程、AUTH 与 RCODE 只返回部分字段、LOOP 统计查询重写次数）每个只用 21–26 行 Python，LLM 生成 209–510 行 C；BGP 4 个（CONFED、RR、RMAP-PL、RR-RMAP）16–48 行；SMTP 服务端 1 个 26 行。产出的测试数从 36 条（BGP RR）到 31,453 条（DNS LOOP）。
- **速度**（§5.2，RQ1）：每次 LLM 查询不到 20 s；简单 DNS 模型与 SMTP 模型 Klee 5–10 s 出结果，复杂 DNS 模型固定撞 5 分钟超时；BGP 模型都有界，5–10 s 结束。对照 SCALE 的手工建模"3 个月以上"，量级差异是本文最硬的收益。
- **缺陷**（表 3，§5.2，RQ3）：DNS 10 个实现共 37 个 bug，去重后 **27** 个唯一 bug，其中 **12** 个 SCALE 没发现；BGP 5 个唯一 bug（含 3 个新的），且 CONFED、RR 这两个特性在 MESSI 的手写模型里根本没有；SMTP 1 个新 bug。合计与摘要一致：33 个唯一缺陷、16 个此前未知。
- **典型 bug**：Knot 在 DNAME 匹配时把 DNAME 记录的名字替换成查询名，解析器会误判该记录不适用（一周内修复）；Batfish 在 confederation 子 AS 与对端 AS 相同时无法建立 peering（作者推测 Klee 倾向给同类型符号变量相近取值才撞出来）；OpenSMTPD 在 `DATA_RECEIVED` 状态正确拒绝了缺少 RFC 2822 首部的消息，而 aiosmtpd 返回 250（开发者说明前者才是对的）。
- **与手工模型互补**：SCALE 的 22 个唯一 bug 中有 7 个 EYWA 没找到——4 个依赖**非法** zone file（EYWA 默认只生成合法输入），1 个依赖 LLM 模型未实现的 CNAME 处理细节，其余超出用户设定的规模上界。两边的盲区是互补的，不是包含关系。
- **模型质量**（RQ2，§5.2）：FULLLOOKUP 里 LLM 没有实现 DNS 的 closest encloser 语义，退化成对 zone 记录的顺序首匹配——技术上错误，但配合符号执行仍产生有效测试；BGP confederation 的 AS path 更新多轮 prompt 后仍偶有错。全部实验中只有 1 份 C 模型编译失败。

## 隐含假设与批判性分析

1. **数字口径自相矛盾**：摘要说「33 个唯一 bug，其中 16 个新」，贡献列表说「32 个唯一 bug，其中 15 个新」，结论说「45 个 bug，其中 21 个是既往 MBT 漏掉的」（§7）。按 §5.2 的分项（DNS 27 + BGP 5 + SMTP 1 = 33；新 12+3+1 = 16），只有摘要那一组自洽。读者应只信分项表。
2. **「SCALE 没发现」不等于「新」**：SCALE 只测了 7 个 DNS 实现的特定版本，EYWA 又加了 Technitium、Twisted、Yadifa 三个实现。表 3 里大量 bug 落在新增实现上，「16 个新」里有相当部分来自「拓宽了被测对象」而非「模型更好」。论文用标记区分了"SCALE 未覆盖该实现"，但摘要没有区分。
3. **差分 oracle 的固有盲区**（§5.2 Discussion 自述）：所有实现一致地偏离规范时不会报。对 DNS 这种实现众多的协议可接受；对只有两三个实现的协议（SMTP）、乃至只有一个私有实现的系统，方法直接失效。
4. **「合法性优先」同时是卖点与缺口**：EYWA 默认只生成合法输入，因此 SCALE 靠非法 zone file 找到的 4 个 bug 天然漏掉。这是模块化建模解决 C2 的代价，论文没有给出"把非法输入也建模"的路径。
5. **规模上界是人为且关键**：`String(maxsize=5)`、域名限 5 字符、`Int(bits=5)`——上界直接决定 Klee 能否终止（无界即撞 5 分钟超时），也决定能覆盖多少真实形态（真实域名远超 5 字符）。论文没有做「放大上界后收益如何变化」的对照。
6. **「幻觉当特性」有隐性成本**：k = 10 份模型各跑一遍 Klee，等于把符号执行成本乘 10；但论文没报总 token 开销、总 Klee 时间，也没有 k 的敏感性分析（为什么是 10 而不是 3 或 30）。
7. **状态图完全靠 LLM 单次生成**（图 7），没有与真实实现做一致性校验。SMTP 状态机简单所以没暴露问题；附录里 TCP 只是"可行性演示"。对有并发状态、超时、重传的协议，一次 LLM 调用产出的状态图很难可用，BFS 找到的驱动序列也可能在真实实现上走不通——论文没有报告这类失败率。
8. **「最小用户投入」只覆盖建模阶段**：差分结果仍要人工对照文档判断是否真 bug，bug 去重靠（实现, 组件, 期望, 实际）元组人工核验（§5.1.2）。triage 成本没有被自动化，而这往往是长期维护里更贵的一半。

## 关联脉络

- **MBT 谱系**：SCALE（DNS）与 MESSI（BGP）是直接前作，都靠手写模型 + 符号执行 + 差分测试；XM 提出"轻量、一次性模型"的理念，EYWA 把建模型的负担从人转给 LLM。相对前作最大的结构变化是"通用工具"——SCALE 与 MESSI 各锁定一个协议，EYWA 通过模块化抽象覆盖多个协议。
- **与 fuzzing 路线的分野**：Pulsar、AFLNet、ChatAFL 从执行轨迹**反向学习**协议状态机并继续做变异；EYWA 让 LLM 从规范**正向**写模型，再交给符号执行做系统性路径枚举。前者覆盖靠反馈，后者覆盖靠路径枚举，两者互补而非替代。
- **与 N-version programming 的关系**：都靠多实现比对，但 NVP 是运行时容错（多数表决），EYWA 是离线找 bug。差分测试既是本文的 oracle，也是它的天花板。
- **同批次对照**：[[Iceberg-NSDI26]] 用即时摘要自动验证 DNS 权威引擎——同一个协议上给了另一条路径（不建模型，直接对实现做推理），两者可互相校验；[[CrossCheck-NSDI26]] 在配置进入网络前做输入合法性校验、[[NetNomos-NSDI26]] 把生成式 ML 的输出用 SMT 约束住，都是"让生成式方法产出可被机器检验的东西"；[[MetaEase-NSDI26]] 则是相反取向——不要求形式化模型，直接从源码做符号引导搜索。
- **概念页**：[[Formal-Verification]]（符号执行在轻量形式方法里的位置）、[[Fuzzing]]（与覆盖导向变异路线的分工）、[[RAG]]（§7 提出对小众协议用文档检索补 LLM 知识，本文未实测）。
