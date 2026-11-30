---
type: paper
title: "JITServe：在请求信息不精确时做 SLO 感知的 LLM 服务"
full_title: "JITServe: SLO-aware LLM Serving with Imprecise Request Information"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-zhang-wei.pdf]]"
source_md: "[[nsdi2026-zhang-wei.md]]"
tags: [llm-serving, slo-scheduling, goodput-optimization, output-length-prediction, agentic-workloads, preemption]
updated: 2026-11-30
---

# JITServe：在请求信息不精确时做 SLO 感知的 LLM 服务

> **原题**：JITServe: SLO-aware LLM Serving with Imprecise Request Information

## 核心问题与洞察

LLM 应用已经分化出三类互不兼容的响应性需求（§2.1，图 1）：

1. **Latency-sensitive**：以 TTFT/TBT 衡量，流式消费，典型是聊天、客服、实时语音转写；
2. **Deadline-sensitive**：要求整段响应在 deadline 前完成（E2EL），因为下游是工具调用、批处理 API 或云 AIOps 告警，晚到就作废；
3. **Compound**：一次任务包含多个**有依赖关系**的 LLM 调用，要求整条链在 deadline 内跑完，典型是多智能体协作、test-time scaling、deep research。

表 1 的用户调研（550+ 用户与开发者，6 个组织，附录 A 报了 bootstrap 置信区间与卡方检验）给出关键事实：**需求在同一应用内部也分裂**——代码生成里 38.1% 要流式、30.5% 要尽快拿完整结果、31.4% 视场景；deep research 只有 14.3% 是内容相关型。更麻烦的是**单请求内部会换型**：多步推理的「思考」段是 deadline-sensitive（几秒内要出，否则用户觉得卡死），转入正式回答后变成 latency-sensitive（要求平滑 TBT）。所以「按负载类型分集群」既贵又不成立，中途迁移还要搬 KV cache（§2.1）。

**现有调度器为什么错。** 它们优化聚合指标：SJF 变体（LTR 用预测长度排序）、LAS/Autellix 的程序级最小获得服务、Sarathi-Serve 的 chunked prefill 只保 TTFT/TBT。论文用两条互补证据说明这类目标与 goodput 不对齐：

- **理论**（附录 E.1）：对抗构造证明 EDF 与 SJF 相对离线最优的 goodput 竞争比**无界**——对任意 r 都存在输入序列使 OPT/EDF > r（Theorem E.1），SJF 同理（Theorem E.2）。机制很直观：EDF 会被一大批「deadline 仅稍早、价值极低」的请求持续抢占，把高价值请求拖过 deadline。
- **实测**（图 3）：Autellix 相比 Sarathi-Serve 平均 E2EL 更好，但 SLO 违约率 **>90%**；Sarathi-Serve 的 TBT 很低却把 deadline 请求的 TTLT（time-to-last-token）拉得极长；而给 Autellix 喂精确信息后 SLO 达成率能提高 **41%**——说明失配既来自目标函数，也来自信息缺失。

**两类不可消除的不确定性**（§2.2）：长度（图 2b —— 即使拿到完整 prompt，自预测与微调过的 BERT/Llama3 预测器偏差都很大）与依赖结构（图 2a —— 请求内 LLM 调用次数本身高度可变，反思式推理会「想到够信心为止」）。

**核心洞察有两条。** 其一，**解码天然是数百步的渐进过程**，因此「完全已知」与「完全未知」之间存在可用的中间地带：先用保守上界做决策，再随生成推进逐步收紧——这正是作者命名的 Just-in-Time 调度。其二，goodput 是 all-or-nothing 的（deadline 型请求过线即全得、否则为零），所以**超出 SLO 需求的那部分带宽价值为零**：0.5 s 就返回、而下游工具本身要跑 1 分钟，多出来的带宽纯属浪费且本可以给别的请求。由此得到调度目标：给每个请求分配**刚好够**的带宽，把余量留给别人。

**第三个洞察在批组成上**（§4.2，图 8）：即使有 Flash Decoding，同一 batch 内输入长度差异仍会拖慢每 token 生成（层内各样本负载不均）。所以「按优先级挑请求」与「按长度同质分组」是**必须联合求解的两维问题**，不能像既有系统那样只做前者。

## 核心设计

三段流水（图 4）：Request Analyzer 估计并精化请求信息 → SLO-aware Scheduler 用 GMAX 分配带宽与组批 → SLO Tracker 回灌实测生成速度、驱动准入与抢占。

### 1. Request Analyzer：长度上界 + 依赖图匹配（§4.1）

**长度用分位数回归森林（QRF）估上界。** 选择 QRF 的理由是对比 range classification（需要预设分桶）：QRF 能为**每个请求单独定制分位区间**，跨 prompt 与跨模型更灵活。它只输出高分位上界，对应「最大可能需要多少带宽」。单次预测仅 **7 ms**，比微调 BERT 预测器快 **7×**（图 5a）。这个轻量性是关键：Request Analyzer 把**已生成的 token 追加到 prompt 后周期性重新调用 QRF（每 50 token）**，从而逐步放松保守性。两个副带好处：适应同 prompt 因采样产生的输出差异；通过增量吸收模型自身行为来跨模型泛化。图 5b 显示微调 BERT 与 Llama3 预测器经常**低估**（红线 ratio=1 之下），而 QRF 稳定给出会随生成收缩的上界。配置为 300 棵树、最大深度 150（§6.1）。

**依赖用 pattern graph 匹配。** 图 6：node 是一次 LLM 或 tool 调用（LLM 节点标 input/output 长度，tool 节点标执行时间，都带模型/tool 身份），edge 是依赖。新请求到达后只保留**部分图**，随着新调用出现增量扩展，剪掉前缀结构已经分叉的历史图，再对剩余候选按**高斯核相似度**比较节点（输出长度）与边（输入长度）属性。命中最相似历史图后，把总 deadline **按累积份额分摊**到各阶段：$D_s = \phi(s)\cdot D$，其中 $\phi(s)=t_{\le s}/t_{\text{total}}$。作者说这个形式比 $t_s/t_{\text{total}}$ 与 $t_s/t_{\ge s}$ 都更准（附录 B、图 22），理由是它把前序阶段的信息聚合在一起、更鲁棒。工程上：历史图用 **K-medoids 离线聚类**，按复用频率每小时 **0.9 衰减**淘汰；每张图通常 **<0.2 KB**；500 张图时匹配延迟仍 **<5 ms** 且精度已饱和（图 7a）；下一阶段比例的估计误差随信息增多单调下降（图 7b）。

### 2. GMAX：分组边际 goodput 最大化（§4.2，算法 1）

- **最小服务带宽**：$bw(r)=t_{\text{gen}}(r)/t_{\text{rem}}(r)$，其中 $t_{\text{gen}}=len_{\text{rem}}\times \nu_{\text{token}}$ 是剩余生成时间的上界估计，$t_{\text{rem}}$ 是距 deadline 的剩余时间；latency-sensitive 请求的 TBT 本身就定义了每 token 带宽。
- **帧化摊还**：把执行切成长度 $\Delta$ 的帧，帧内提供 (时间 × batch 大小) 的 token 生成容量。每个请求是一个占一个 batch slot、帧带宽 $bw_\Delta = bw(r)\cdot\Delta$ 的矩形；潜在 goodput 同样摊还为 $goodput_\Delta = goodput(r)/t_{\text{rem}}(r)\cdot\Delta$。compound 请求的 $len_{\text{rem}}$ 与 $bw_\Delta$ 在当前 stage 内**跨子请求汇总**，因为完成单个子请求并不推进阶段。
- **优先级**：$Priority(r) = goodput_\Delta/bw_\Delta = goodput(r)/t_{\text{gen}}(r)$——即「回报/带宽」，$\Delta$ 被消掉，因此对帧长不敏感。这一形式天然偏好低带宽需求高回报的请求。
- **防饥饿**：每帧给已判定 goodput 加一个小常数 $\delta$，久等请求最终会浮上来；无显式 SLO 的 best-effort 请求给默认 deadline。
- **分组**（这是相对 SJF 的关键增量）：先按 cutoff $p$（默认 0.95）只保留 priority ≥ $p\cdot$第 B 高 priority 的候选池，再按输入长度排序、用大小 B 的滑窗遍历，取 $Priority(\mathcal{G})=\sum_{r\in\mathcal{G}}Priority(r)$ 最大的组。$p$ 小则长度更同质但掺入低优先级请求，$p$ 大则 goodput 好但长度异质；因为服务是长期运行的，$p$ **在线自动探索**并收敛。
- **按代价抢占**：抢占能纠错但有代价，模型为 $goodput\_loss = stall\_duration \times token\_generation\_speed$，只有预计收益超过它才抢占。stall 时长本身取决于策略：KV reload 受内存 I/O 带宽约束，重算受 FLOPs 约束，二者随硬件而变；实现时离线 profile I/O 带宽、运行期只监测迭代级时间（§7）。调度更新被限制在 $\Delta$ 帧边界（默认 **50 解码步，约 300 ms**）。
- **保证**：复杂度 $O(N\log N)$（算带宽 $O(N)$、排序 $O(N\log N)$、滑窗组批 $O(N)$）；图 9 显示千级并发能在 **20 ms** 内排完；Theorem 4.1 给出 $G_{GMAX}\ge \frac{1}{8.56}G^\star$ 的摊还竞争比；最优调度的 NP-hard 性由多重背包归约得到（附录 D.1）。

### 3. 设计空间的延伸（§4.3）

- **多模型副本**：用 power-of-K——为每个请求生成 K 个 dummy 副本（各带该副本特定的 priority），派发后删掉其余 dummy，K 可等于副本数 M，复杂度只乘 $O(K)$，且不触发真实执行。
- **公平**：$\text{priority}'(r)=(1-f)\cdot\text{priority}(r)+f\cdot\text{Fair}(r)$，$f\to 1$ 时公平获得低的请求优先级被抬高，用于抵御恶意提交极严 SLO 以垄断带宽。

### 4. 实现（§5）

基于 vLLM 约 **2,800 行**，保留其 API 与 chunked-prefill 执行效率，继承 prefix caching 与共享机制；维护紧凑的 priority cache，仅在请求到达或抢占时更新。QRF 预测器与图匹配器**放到独立异步进程走 gRPC**，每次事件只传几字节。OpenAI API 扩展出 `deadline / target_tbt / target_ttft / waiting_time` 参数；`waiting_time`（如 5 s）用作准入控制，超时直接丢弃以防过载。

## 关键证据

平台与负载（§6.1）：**16×A100**；Llama-3.1-8B、Qwen2.5-14B、Qwen3-30B-MoE-A3B、Llama-3.1-70B（覆盖 dense 与 MoE）。四个应用：Chatbot（Alpaca + LMsys-chat）、Deep Research（Search Arena）、Agentic CodeGen、Math Reasoning；请求按表 1 的调研比例打 SLO 标签。到达用微软真实 LLM 服务 trace 缩放到集群规模，另做 Poisson 消融。SLO 取 1K 次 DeepSeek API 调用的 P95：latency-sensitive 约 **2 s TTFT / 100 ms TBT**，deadline-sensitive **E2EL 20 s**，compound 按 stage 数取 **20×stages 秒**。默认三类 **1:1:1**；每次跑 >10K 请求、在线 ≥1 小时，结果 5 次平均。基线：Autellix、LTR、vLLM（FCFS）、Sarathi-Serve、SLOs-Serve。

- **一小时在线（§6.2，图 11）**：token 级 goodput 比 LTR 高 **1.3–1.7×**、比 Autellix 高 **5.3–6.1×**；vLLM 与 Sarathi-Serve 随时间累积队头阻塞，goodput 持续下滑。request 级 goodput 比 LTR 高 **2.3–4.5×**（图 12）。
- **近 oracle（图 13）**：JITServe\* 掌握精确响应长度与执行图，JITServe 在 3–9% 以内，说明调度策略本身对预测误差不敏感。
- **吞吐不亏（图 14）**：相对「无抢占 FIFO、近似吞吐上界」的 Sarathi-Serve 达到 **96–98%**。
- **分请求类型（图 16）**：latency-sensitive 的 TTFT 最低且不牺牲 TBT；deadline 与 compound 的 P50 E2EL 好，P95 也优于 SJF/Autellix——即没有拿尾部换平均。反例是 LTR：按设计在 deadline 请求上 E2EL 很强，但它对这类请求超额供带宽，整体 goodput 反而被拖垮。
- **组件消融（图 17）**：去掉 Request Analyzer（退回平均长度估计）或把 GMAX 换成基于同样估计的 SJF，goodput 都明显下降，两者都不可省。
- **敏感性（§6.4）**：多副本 **1.34–2.42×**（图 18）；SLO 整体缩放 0.8×/1.5× 时 request 与 token goodput **2.3–2.8×**（图 21）；组成上，33% latency + 66% deadline 时 **1.8×**；即使只剩 latency-sensitive（Sarathi 的主场）仍高 **1.72×**（图 20）。与同为 SLO 感知的 SLOs-Serve 对比，轻载两者都稳，RPS 升高后 JITServe 因 DP 搜索复杂度与刚性分配而明显领先（图 21）。
- **摘要口径**：goodput 提升 **1.4×–6.3×**，或在同等 goodput 下省 **28.5%–83.2%** 资源。

**收益边界**：goodput 定义是 all-or-nothing。当 SLO 普遍很松（带宽不再稀缺）或负载类型单一、长度分布很窄（分组无收益、预测误差无影响）时，增益会收窄到同质基线附近；论文对此的实测上限只到「纯 latency 场景 1.72×」。

## 隐含假设与批判性分析

1. **数字口径在不同图之间不一致**。摘要写 1.4–6.3×，但一小时在线实验里对 LTR 只有 1.3–1.7×、对 Autellix 才有 5.3–6.1×。6.3× 的上界几乎必然来自 Autellix 长时运行后的持续劣化；如果读者关心的是「相对最强基线」，真实数字是 1.3–1.7×。摘要的单区间写法掩盖了这个差别。
2. **多数基线在定义上就该输**。vLLM 是 FCFS、Sarathi-Serve 只优化 TTFT/TBT，这些正是论文自陈的「设计点错位」。真正同类的对手只有 SLOs-Serve，而它只出现在图 21 的一个 RPS 缩放实验里，没有任何一小时的在线对照。
3. **1/8.56 的竞争比基本不起作用**。它只保证离线最优的 11.7%，实际靠「近 oracle 3–9%」兜底。但要注意 JITServe\* 用的**仍是 GMAX 调度器**，只是喂了精确信息——所以这个实验证明的是「调度对预测误差鲁棒」，而不是「调度本身接近最优」。两个结论被放在同一段里叙述，容易混读。
4. **SLO 数值的可迁移性未验证**。约 2 s TTFT / 100 ms TBT / 20 s E2EL 来自单一供应商（DeepSeek）1K 次调用的 P95，单一时段；compound 的 20×stages 秒更是纯粹的人为线性外推。三类请求 1:1:1 也是设定值，图 20 的组成实验虽做了覆盖，但主结论都建立在等比例上。
5. **QRF 的分位水平没有被交代**。既然上界是「保守 vs 浪费」的总开关，分位设置就是最关键的隐藏超参；论文报了树数与深度，却没有报分位值，也没有报**上界被突破的比例**（违约只作为端到端结果出现）。跨模型泛化依赖「把模型自身响应增量喂进去」，这意味着新模型上线初期必然不保守。
6. **pattern graph 只在有模板复用的负载上成立**。deep research 有固定阶段结构，所以历史匹配有效；对一次性、创造性任务（每个请求的图都不同）匹配不到候选，会退化成均匀分摊——论文的匹配实验（图 7b、附录 B）明确使用 deepresearch 请求轨迹，没有在「图结构持续新鲜」的负载上测。
7. **帧长 $\Delta=50$ 步（约 300 ms）绑死硬件与 batch 配置**。抢占只在帧边界发生，意味着帧内到达的紧急请求要等一整个帧；论文声称抢占开销 <1%，但没有给出 $\Delta$ 的敏感性扫描。
8. **丢弃是被计入「正常行为」的**。§5 的准入控制在等待超过 `waiting_time`（如 5 s）时直接丢请求。丢弃的请求在 goodput 分母里如何处理并未说明，因此过载场景下的高 goodput 有可能部分是靠丢弃换来的——这与它批评 SJF「牺牲一部分请求换平均」的立场存在张力。
9. **不做运行期 GPU profiling**（§7）。抢占成本靠「离线 profile I/O 带宽 + 运行期迭代级时间」的粗估，论文自己承认多节点、多副本、混卡环境下需要引入运行期 profiling；而这恰好是它宣称要支持的「强扩展」场景。
10. **用户调研的样本量偏小且自选**。附录 A 报 550+ 人、65.1% 使用者 / 34.9% 开发者、74.4% 每天多次使用，并用 bootstrap 与卡方支撑异质性结论。但这是匿名自选样本，且「Real-Time / Direct Use / Content-Based」三分类本身就是在引导受访者接受论文的三类划分；表 1 的百分比被用来生成负载标签，等于用调研假设喂实验。

## 关联脉络

- **与 [[ServeGen-NSDI26]] 构成一对**：后者量化了输入长度最多漂移 1.63×、输出 1.46×、输入输出相关性弱，这恰好是 JITServe「必须用上界 + 在线收紧、不能一次性精确预测」的实证前提；反过来 JITServe 的 QRF 可看作在这类漂移分布上做在线的分位估计。两者共享同一个问题域，但一个输出负载模型、一个输出调度器。
- **同批的「SLO 即货币」这一波**：[[Libra-NSDI26]] 以微请求为单位灵活划分与调度以应对不平衡动态负载；[[FlexLLM-NSDI26]] 在 token 粒度共服务推理与微调并保两类 SLO；[[Symphony-NSDI26]] 把 KV 存储从 GPU 解耦并用预取提示把搬运移出关键路径、顺带做请求级负载均衡。JITServe 的差异在于它把定价做到**请求内部的分阶段 deadline 分摊**这一层。
- **与 [[Agentix-NSDI26]] 的对偶**：两者都把 Agent 程序当一等对象、都要消除两级队头阻塞，但 Agentix 走程序语义感知的调度，JITServe 走 goodput 定价 + 长度同质组批。pattern graph 是这一族共同需要的抽象（Parrot 提供过提取依赖的 API，§8）。
- **技术族溯源**：优先级 = 价值/带宽这一形式与网络里的 deadline-aware 流调度（Karuna）、用 QRF 预测流量**下界**的 QCLIMB 同构，论文自己也把这条线写进 §8；NP-hard 归约来自多重背包，竞争比用摊还分析。这让它成为「应用感知调度」从网络/存储迁到 LLM 的一个完整样本（可对照 [[LLM-Serving]] 与 [[Kernel-Scheduling]] 两条线）。
- **被它直接驱动的底层机制**：请求排序与长度分组决定 [[Chunked-Prefill]] 的 chunk 组成；抢占决定 [[KV-Cache]] 的换入换出与重算成本；prefix caching 由 vLLM 继承（§5）。[[AI-Agent-Systems]] 与 [[LLM-Agentic-Optimization]] 提供 compound request 的现实形态，[[ML-Performance-Modeling]] 的模拟器若要模拟多 SLO 负载，需要这类带定价的调度模型而不能只做 FIFO。
