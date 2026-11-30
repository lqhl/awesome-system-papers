---
type: paper
title: "Iceberg：用即时摘要自动验证 DNS 权威引擎"
full_title: "Iceberg: Automated Verification of DNS Authoritative Engines via Just-in-Time Summarization"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-xiang-iceberg.pdf]]"
source_md: "[[nsdi2026-xiang-iceberg.md]]"
tags: [dns, formal-verification, symbolic-execution, refinement-proof, program-summarization]
updated: 2026-11-30
---

# Iceberg：用即时摘要自动验证 DNS 权威引擎

> **原题**：Iceberg: Automated Verification of DNS Authoritative Engines via Just-in-Time Summarization

## 核心问题与洞察

DNS 权威引擎把查询与本地 zone 记录匹配成响应，一个 bug 就足以造成大面积不可达。要在实现级保证正确性很难：RR 类型繁多、应用层定制普遍、单实现规模可达上万行（Bind 9 中名字解析相关约 10,000 行，§1）。

测试（SCALE）覆盖不全；自动化验证靠精化证明（refinement proof）分层，但每层都要人工抽象域与人工规范。

最强的已有方案 DNS-V 只把部分层换成前言式（ahead-of-time, AOT）摘要，仍要为其余层写规范：论文估算需要人工的函数占比在 CoreDNS 为 38%、Bind 9 高达 64%、PowerDNS 为 44%（§3.2，表 1）。

**核心洞察**（§3.3）：AOT 摘要必须为一个层的每条路径、每种依赖状态组合都给出效果，于是把大量实际不可达的「错误路径」也展开进摘要，摘要在底层反而最臃肿。而 DNS 引擎恰好自带两类不动点——zone 数据作为**固定实参、常量内存、良构数据结构**出现的类型与状态不变量，以及只对「查询名 vs zone 内名字」做比较这一调用上下文约束。于是只需**沿实际执行上下文即时生成摘要**（just-in-time summarization）：不预设任何上下文，而在摘要被取用的现场把符号状态切成具体值，把切分点记为 `Specialize` 节点，从而用更少的路径换来覆盖所有层的自动摘要，人工只保留顶层规范。

图 1 把三种路线画成对比：(a) 测试只覆盖部分模块；(b) AOT 摘要覆盖全部但需要成片人工规范；(c) JIT 摘要主动「减少不必要的覆盖」而达到全自动。论文的立场很明确：**降低覆盖不是妥协，而是把不可能的路径先排除掉**。

## 核心设计

三段式架构（§4.1，图 4）：LLVM IR 前端（同时接受自研 `spec` 语言写的规范）、摘要中间端、Z3 后端。后端只编码标量与指针（位向量、算术、比较），刻意回避未解释函数与数组，避免求解器性能崩塌（§4.1）。

1. **统一状态模型**（§5.1，图 6）：内存是一组互不相交的 region 加整数偏移，且 region 布局精确到标量级（借助 LLVM data layout），比 KLEE 的字节可寻址更省、比 DNS-V 的类型化内存更能容忍 LLVM 的别名与非类型化寻址。区分 Stack / Global / Const / Heap 四类 region 并跟踪生命周期，从而能建模悬垂指针与自定义分配器。
2. **摘要 = Effects 树**（§5.2，表 2）：`Root / Assume / Specialize / Panic / Return / Store / Malloc / Free`。DFS CFG 时进入可行分支长出 `Assume`，返回时写出 `Return` 与内存效果，越界等错误操作长出 `Panic`。
3. **JIT 状态切分**（算法 1）：递归调用直接内联并合并 CFG；函数调用处若摘要不存在则用当前状态建（算法 1 第 17 行），存在则应用。切分只在四条规则命中时发生：状态被用作指针偏移或数组下标、被解引用为指针、在应用摘要时与 `Specialize` 求值冲突、或被 stub 显式标记 `specialize`。前两条正是「符号地址访存」这一路径爆炸主因的启发式封堵。
4. **应用与重摘要**（§5.3，算法 2）：应用摘要时逐个 `Specialize` 校验「当时与此刻上下文一致」；全部通过就直接绑定返回值交回调用者。若所有兄弟 `Specialize` 都失配，说明遇到未探索的上下文，于是对被调函数重做摘要并 DFS 合并进已有摘要树，再从新节点继续。
5. **符号 region**（§6.1）：按精确指针值切分会让摘要只对某个栈变量地址有效（`&@f::%name`），于是把栈/堆 region 替换成匿名 `[1]` 一类的符号 region，应用时再一一绑定到具体 region，绑定失败就走重摘要。
6. **摘要优化**（§6.2）：`MinimizeAssume` 删掉被蕴含的分支条件，`MergeAssume` 合并效果相同的子树。作者明说：**没有这两个 pass，第 7 节没有一个验证过程能终止**——这说明摘要规模才是真正的瓶颈，而非求解能力。
7. **可插桩验证**（§6.3，图 7）：stub 与被插桩函数同参数、返回 bool，被当作额外路径约束。它同时承担三件事：补不变量、用 `specialize` 强制切分、以及**缩小验证范围**（PowerDNS 的 stub 直接排除 `qtype` 为 EMPTY/META 的取值）。
8. **语言特性支撑**（§7.2）：为 PowerDNS 完整模拟 C++ 异常（`invoke` / `landingpad` / `resume` + Itanium ABI 的 `__cxa_*`），并给 Effects 增加 `Throw`；为 HickoryDNS 依靠切分只在 tokio 状态机的可达状态上探索，剩余状态迁移交给 stub。

**使用流程**（§4.2，六步）：写顶层 `spec` → 编译出 LLVM IR → 写库模拟与 stub → 用 JSON 内存 dump 注入 zone 不变量 → 一键摘要入口函数 → 检查入口摘要里的规范违反。为降低阅读成本，用户可以写一个「理想模型 vs 实现」的 wrapper 当入口，bug 就表现为两条返回值不相等的分支。

**把 zone 变成不变量**（§7.1）：CoreDNS 用 Go 运行时反射直接 dump 与 zone 相关的内存；其余三个实现对 IR 里的类型定义生成 per-type dumper 再编译进去，以保证布局精确。Bind 9 因为编译产物不含 malloc 布局信息，需要人工补 **7 处类型注解**。LLVM 15 起的不透明指针改变 IR 形态，Iceberg 的解析器与内存模型直接按不透明指针设计，两种 IR 都能吃。

## 关键证据

四个开源引擎、四种语言与四套核心数据结构：CoreDNS（Go，红黑树）、Bind 9（C，多索引容器）、PowerDNS（C++，hashmap）、HickoryDNS（Rust，B 树）。

实现约 **16,000 行 Rust**（§8），验证对象是核心 lookup 逻辑，排除文件 I/O、网络、并发与限速（§7）。

- **发现的 bug**（§8.1，表 4）：12 个新 bug，其中 CoreDNS 8 个、PowerDNS 2 个、HickoryDNS 2 个；摘要称 7 个被开发者确认。类型集中在 additional 段的胶水记录缺失/多余、authority 段多余 SOA、DNAME/CNAME 重定向后的 rcode 与 answer 错误。Bind 9 未发现新 bug，但论文称首次验证了其自定义分配器内存管理 API 的健全性。
- **与测试的覆盖差**（§8.1）：在同样 zone 下用 SCALE 生成查询，12 个 bug 中只有 2 个能被触发；bug #2 是 SCALE 曾报过、但修复不完整、测试用例覆盖不到的新触发路径。
- **人工成本**（§8.2，表 5）：顶层规范 731–860 行、库模拟 108–849 行、stub 192–752 行；规范/代码比 CoreDNS 9.6%、Bind 9 7.5%、PowerDNS 5.8%、HickoryDNS 7.8%，全部低于 10%。首次移植合计约一人周，跨版本改造低至一人小时。
- **zone 规模**（表 3）：1000 个 simple zone（2–4 个名字，取自 SCALE）、100 个 complex zone（10–12 个名字）、2 个真实 zone（137 与 393 个名字，来自 CZDS）。
- **验证时间**（§8.3，图 10，阿里云 `ecs.c9i.4xlarge`）：simple/complex 全部在半小时内结束；真实 zone 需要数小时。Bind 9 最贵（C 代码冗长），PowerDNS 时间「长而稳定」（C++ 对象特性导致 IR 函数数暴增 + 异常模拟开销）。
- **哪些东西是共用的**（表 5 口径）：顶层规范与库模拟被算作「Iceberg 自身」而非使用成本，因为它们在同语言或全实现间共享；剩下真正 per-implementation 的只有 stub（192–752 行）与 per-type dumper。

## 隐含假设与批判性分析

1. **证明是「针对某份 zone 配置」的，不是对任意 zone 成立**。zone 数据被 dump 成初始内存的具体值（§4.2 第 4 步），不变量来自这份 dump，因此结论是「对任意 query、给定该 zone 配置」成立。这正是论文声明的目标，但标题式的「automated verification of DNS engines」很容易被读成更强的命题；而真实 zone 只测了两个、且只有数百个名字，远小于生产 zone（百万级记录）的规模。
2. **验证对象是被改造过的程序**：Bind 9 的哈希函数在编译前被替换成 identity（§7.2，理由是 SMT 难处理哈希），CoreDNS 的 Go map 用「直接比 key」的抽象哈希表代替。被替换掉的代码里若有 bug，Iceberg 看不到；这两处恰好是大型引擎的核心数据结构。
3. **「减少覆盖」与「缩小验证范围」在实现上是同一把刀**。JIT 摘要是正当的（只跳过不可达路径），但 stub 直接排除输入空间（如排除 `qtype` 为 EMPTY/META），两者都用 `Specialize` 表达，读者难以区分「不可达」与「未验证」。论文也没有给出被 stub 排除的 query 空间的量化边界。
4. **层间功能正确性没有证明**（§9 Soundness）：用 JIT 摘要替代低层人工规范，意味着低层不推理功能正确性，只保 safety。所谓「correctness guarantee」严格等于「相对顶层规范的等价性」，而顶层规范是**按实现分别撰写**的（§7.1 承认 RFC 不完备、各引擎在未覆盖情形下行为不同）。这既削弱跨实现一致性对比，也留下「把实现现状写进规范」的风险。
5. **bug 产出偏窄**：12 个 bug 的分布是 5 个 answer 段错误、5 个 additional 段胶水记录问题、1 个 authority 段多余 SOA、1 个 rcode 错误——大多数集中在「胶水记录该不该带」这类语义上，而部署最广的 Bind 9 一个也没发现。作为「取代测试的保证手段」，这既可能是覆盖优势未兑现，也可能是 zone 集合太小。
6. **未覆盖的时间性行为**（§9）：DNS UPDATE、缓存（negative caching）、DNSSEC 全部排除；限速与缓存失效这类时序行为论文明确说做不了。也就是说它是一个**无状态单次查询**的验证器，而这恰好是被验证对象最简单的部分。
7. **与 SCALE 的对照是改造后的对照**：作者给 SCALE 的符号引擎加了「固定 zone、只输出 query」的约束后才比。这是必要的控变量，但也意味着比较的是「同 zone 下测试生成器的触达率」，不是 SCALE 的原始能力。
8. **人工成本的统计口径偏乐观**：stub 行数占已验证代码的比例被明说为「每个案例都是高估」，因为只统计了直接相关代码；同时 `spec` 语言、库模拟、异常模拟这些一次性投入被算作 Iceberg 自身而非使用成本。真实团队要复现，需要先具备形式化方法与 LLVM IR 的复合能力——这正是 DNS-V 被批评的那道门槛，只是被推到了更少的层。

## 关联脉络

- **精化证明谱系**：Serval（用 Rosette 编码 ISA 语义生成可复用验证器）、Jitterbug / ucheck / Timepiece / Ellsberg（把精化证明推到微服务、控制面、协议），以及本文的直接前作 DNS-V（Alibaba 闭源引擎的 AOT 摘要）。Iceberg 的定位是「把摘要从 AOT 改成 JIT，从而把人工规范压到只剩顶层」。
- **与符号执行的关系**：底层沿用 KLEE 式符号执行与状态切分，但用途相反——动态符号执行用具体值**生成测试**，Iceberg 用具体值当作「安全兜底」来**剪掉不可能路径**并支撑证明（§10 明确区分）。
- **同批工作的对照**：[[Eywa-NSDI26]] 同样想降低形式化建模门槛，但走的是用 LLM 从 RFC 等自然语言源自动构建协议模型并抑制幻觉；Iceberg 则完全不碰自然语言，靠 zone 不变量把建模成本转移到「已有数据」上。[[MetaEase-NSDI26]] 直接分析启发式源码、用符号引导搜索找最坏输入，与本文「从源码而非模型出发」的取向一致，但输出是测试输入而非证明。[[Fest-NSDI26]] 用反馈引导的调度生成来测分布式系统形式模型，仍是测试路线。[[FIDEX-NSDI26]] 与本文共享「先精确判定、再定位到具体代码位置」的两段式目标，只是对象从内核实现换成了网页存档的重写逻辑。
- **可迁移的判据**：本文最有复用价值的一点是「**不变量越强的层次越适合自动摘要**」。同一判据可用来判断 [[Formal-Verification]] 在其它「配置驱动 + 无状态查询」系统上的可行性——论文自己在 §9 用 Open vSwitch 的路由查表举例，并指向 NFV 与数据库查询引擎。
