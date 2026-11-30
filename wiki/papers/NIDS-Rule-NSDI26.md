---
type: paper
title: "NIDSFUZZ：系统化验证 NIDS 规则的「意图」与「执行」差距"
full_title: "From Intention to Practice: Towards Systematic Validation of NIDS Rule Enforcement"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-liu-huan.pdf]]"
source_md: "[[nsdi2026-liu-huan.md]]"
tags: [nids, rule-enforcement, differential-fuzzing, snort, suricata]
updated: 2026-11-30
---

# NIDSFUZZ：系统化验证 NIDS 规则的「意图」与「执行」差距

> **原题**：From Intention to Practice: Towards Systematic Validation of NIDS Rule Enforcement

## 核心问题与洞察

规则型 NIDS（Snort2/3、Suricata）靠规则匹配检测攻击，但"规则写对了"不等于"按意图执行"。论文把差距拆成两端（§1）：

- **规则侧**：语法细节就能毁掉检测能力（匹配模式里的空白、关键字作用域）；签名设计过宽会被构造的报文规避；规则之间存在重叠与冲突——一个包可以同时触发多条规则，攻击者借此制造海量误报做 squealing attack，把运营者淹没。
- **实现侧**：即使规则语法与语义都正确，NIDS 也可能因为正则的最坏复杂度、字符串归一化缺陷，或与通信端点不一致的协议解析（NIDS 判为非法丢弃、端点却正常处理并被打穿）而失效。

现有工作都不对齐这个问题：静态规则分析（冗余/冲突检测、形式化验证）看不见实现缺陷；实现测试多集中在包头解析或单个协议，与规则无关；单类变异工具只验证一种失效形式，缺乏系统方法论。而 NIDS 对端点透明、只在旁路看流量，意味着**告警是唯一可观测信号**——这决定了 oracle 只能造在告警上。

**核心洞察**：把**被测规则集本身当作模糊测试的种子**，而不是按协议随机变异。这样既保证覆盖（每条规则都会被构造成能触发它的流量），又能用一组有针对性的变异策略去撞规则与实现的边界。

## 核心设计

四阶段流水线（§4.1，图 2）：Preprocessing（Rule Parser / Rule Selector）→ Generation（Rule Mutator / Packet Render）→ Injection（Tunable Initiator / Responder）→ Sanitization（Alert Monitor / Differential Checker）。

**Rule Parser**（§4.2.1）：把规则拆成 **buffer constraint** 字典——键是 sticky buffer（`http_uri`、`http_raw_body` 等，决定在报文哪一段匹配），值是 payload detection options 列表。只解析未被注释的激活规则。

**四种变异策略**（§4.3.1，图 3、图 4）：
- **Pass-Through**：原样渲染，检验"规则至少能被自己的正常流量触发"。
- **Obfuscation**：字符编码替换（`:` → `%3A`）与路径偏移（在 URI 的每个 `/` 前后插入 `/.` 和 `./`），检验归一化鲁棒性。
- **Repetition**：element-wise 与 block-wise 两种重复签名，把匹配推到最坏情况。
- **Blending**：把多条规则中 key 相同的 buffer constraint 合并成一条新约束（同类项按顺序拼接），用来暴露跨规则的重叠与冲突。

**Packet Render**（§4.3.2，图 5）：从 RFC 抽 HTTP 请求/响应模板，把 buffer constraint 按 key 映射到报文对应位置，再按三类限制（长度、数据、填充）对齐其余字段，保证报文对协议合法、对规则语义正确；正则匹配值用 `exrex` 生成。

**双向注入**（§4.4，图 6）：Initiator 先通过**旁路**（NIDS 不监视的路径）把预生成的 response 发给 Responder；再沿 NIDS 监视的路径发 request；Responder 收到后把 response 回送。这样不需要真实 HTTP 程序处理请求，注入延迟低、响应内容完全可控。端口从 1024–65535 的池里顺序选取，避免短期复用。

**差分清洗器**（§4.5）：同一规则集部署到多个 NIDS、注入相同流量，用**端口对齐**把告警关联回具体报文（带延迟窗口以容纳乱序到达的告警）。两条 oracle 任一成立即记为规则执行问题：① 触发了本轮未被选中的规则；② 两个 NIDS 的告警不一致（数量不同也算）。被标记的规则从后续迭代中剔除，避免重复测试。

## 关键证据

- **平台**（§5.1，表 1，图 8）：Snort 3.6.0 / Suricata 7.0.8 / Snort 2.9.20，配最新 Snort 社区规则集；HTTP 4033 条、FTP 297、DNS 112、SIP 219。AMD EPYC 7742 / 128 GB，Docker Compose 三子网拓扑，三个 NIDS 以混杂模式镜像网关流量。
- **规模与产出**：共报告 **10,873** 个唯一规则执行问题（§5.2），按根因分 rule-induced（intra-rule / inter-rule）与 implementation-induced（protocol parsing / rule matching）两大类共 18 种（表 2），并按可利用性分 H/M/L。单一伪造报文可同时触发多达 **9** 条规则（§5.2.2）。
- **高危实例**：Snort3 不检查带非法状态码（如 `302302`）的 HTTP 响应，而真实客户端按 RFC 7230 容忍——攻击者可绕过检测同时打通端点；Suricata 遇到畸形 `Content-Length` 会持续等待，攻击者周期性滴少量数据可把告警延迟到数十小时；三个平台的检查上限分别是 1452 / 1464 / 1448 字节应用层载荷，超出即不检查（作者指出与国家级审查系统、以及 CVE-2025-29915 的现象一致）；Suricata 对含复杂 pcre（交替子模式）的规则直接漏报。
- **规则侧缺陷**：Suricata 对含重复 sticky buffer 的规则完全不生效（Snort2/3 正常）；`isdataat:5000` 这类超限选项使规则事实上失效；Snort2 的 SIP 规则误用了只对 HTTP 头生效的 pcre 修饰符 `H`。
- **覆盖对比**（表 3）：NIDSFUZZ 达 **94.45% / 91.72% / 94.15%**（Snort3 / Suricata / Snort2）；Geneva 为 0.02% / 0% / 0.02%，Boofuzz-HTTP 约 1.2%，真实攻击流量集 CICIDS2017 为 1.18–1.54%、CICIDS2018 为 2.61–2.92%。差距主要来自规则导向构造与双向流量（响应侧规则此前完全没被覆盖）。
- **性能**（图 9）：生成 20,000 个包，pass-through 最快 6.54 s、repetition 最慢 89.71 s（选项被放大到数百个）；注入阶段耗时远大于生成，Tunable Responder 明显快于真实 Apache。

## 隐含假设与批判性分析

1. **差分 oracle 只说"有差异"，不说谁错**：两个 NIDS 告警不一致只能证明至少一方错；根因归类靠事后人工分析（约一周），并把问题划到"规则 vs 实现"两类也需要人工判断。因此 10,873 是**差异信号数**，不是已确认缺陷数——表 2 用实心/空心标记区分"已确认"与"官方调查中"。
2. **覆盖率分子是自我定义的口径**：分母扣掉了不可触发的规则（§5.3），94% 说明构造能力，不说明每条规则被检验的彻底程度（同一条规则可能只被 pass-through 触发过一次）。
3. **规则集"语义等价"依赖人工适配**：三平台要部署"语义相同"的规则，实际做法是按需适配以保证兼容（§5.1）。适配改动本身会引入差异，而差异恰好会被差分 oracle 当成缺陷；论文没报告适配的改动规模与核对过程。
4. **协议面偏窄且偏文本**：设计以 HTTP 为例，正式评测覆盖 HTTP/FTP/DNS/SIP，全是明文文本协议；对加密之后的流量、二进制协议（QUIC、gRPC）以及有状态特性（flowbits、TCP 重组、分片）没有方法。§4 用"NIDS 部署在代理/负载均衡之后的明文段"作理由，但这不是普遍部署形态。
5. **Blending 的搜索有偏**：两两全组合、三 triplet 用 24 小时随机采样（§5.1），高维组合基本靠抽样；"一个包触发 9 条规则"是存在性证明，不是冲突密度的估计。
6. **严重性分级无法复现**：Low 的定义是"包在端点上不生效"，判定需要构造真正能打通端点的攻击载荷，而这一步是手工的、依赖 CVE 参考（§5.2.1 第 2 步）。因此 H/M/L 分布（表 6）不可自动化重放。
7. **结果时效性未追踪**：规则集与 NIDS 版本演进很快，10,873 个问题里有多少已被上游修掉没有统计，只提到一次与 CVE 的巧合命中。而这类工具的价值恰恰在于持续跑在 CI 里。
8. **根因归类是全流程最贵的一环**：目前是半自动脚本 + 人工，LLM 辅助只在 §6 作为 future work 提出，没有实测。

## 关联脉络

- **两条既有路线**：规则侧静态分析（签名冗余、规则重叠、squealing attack 研究、IDS stimulator 把开源签名机械翻译成合成流量）与实现侧 DPI 规避发现（Geneva、SymTCP、Pryde、StateDiver、DPIFuzz）。NIDSFUZZ 把两者接起来——用规则生成流量、用多实现差分判定。相对 Geneva（只动 TCP 层、不看规则）与单协议工具的增量正在这里。
- **与 IDS stimulator 的分歧**：后者生成的合成数据集不平衡、覆盖低、且不针对被评估规则集；rule-as-seed 构造是对这一缺陷的直接回应，表 3 把差距量化到两个数量级。
- **同批次对照**：[[FIDEX-NSDI26]] 追踪重写过程判断存档系统是否违反保真度并定位到具体 bug，与本文同为"意图 vs 实现"的系统化验证，只是一个在 Web 存档层、一个在包检测层；[[Iceberg-NSDI26]] 用即时摘要自动验证 DNS 权威引擎、[[CrossCheck-NSDI26]] 在 SDN 控制器输入进入网络前做合法性校验，同属"在错误进入生产前拦住"。另一侧，[[OTMPSI-NSDI26]]、[[SketchVision-NSDI26]] 关心的是检测/协作系统怎么建，与本文"检测器本身对不对"正好互补。
- **概念页**：[[Fuzzing]]（覆盖导向变异与 oracle 设计）、[[Programmable-Data-Plane]]（DPI 与检测逻辑的落地位置）。
