---
type: paper
title: SYMPHONY：多轮会话 LLM 服务的算存解耦 KV Cache 管理
full_title: "SYMPHONY: Enabling Compute-Memory Disaggregation in LLM Serving Systems"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-agarwal.pdf]]"
source_md: "[[nsdi2026-agarwal.md]]"
tags: [llm-serving, kv-cache, disaggregated-memory, prefetching, load-balancing]
updated: 2026-11-30
---

# SYMPHONY：多轮会话 LLM 服务的算存解耦 KV Cache 管理

> **原题**：SYMPHONY: Enabling Compute-Memory Disaggregation in LLM Serving Systems

## 核心问题与洞察

多轮会话与 Agent 工作负载是**有状态**的：一个会话的 KV cache 必须在两次请求之间的不可预测间隔里一直活着。现有系统只有两条路（§2.2）：**retain**（留在 HBM 里，54 个并发请求就能把 LLaMA-3-8B 的显存打满）、**recompute**（vLLM/TensorRT-LLM 式丢弃重算，ShareGPT 里超过 3 轮后有一半以上的 prefill token 是白算的，图 5）、**swap**（卸载到 host 内存，InferCept 在 LLaMA-7B 上把 prefill 缩短 4.9×、decode 缩短 1.68×，图 4）。

作者的切入点不是「哪种更快」，而是 swap 带来的两个结构性病灶（§2.2）：**(i) 会话粘性**——cache 在哪个节点，整个会话的后续请求就只能路由到哪个节点，于是出现 3.1× 中位负载的倾斜（图 1 中 1024 用户下最忙与最闲 GPU 相差 300 个请求）；**(ii) 迁移不可行**——把一个会话的 KV 在 GPU 间搬家本身要等传输，图 6 显示在 8 卡分布式下，带 KV 迁移的 InferCept 吞吐还不如直接 recompute。这构成一个悖论：**为了不重算必须粘住，粘住就必然不均衡**。

**核心洞察**（§3.1）：交互式负载本身携带关于未来的信息。用户在聊天框里敲下第一个字符时，就产生了一个 **advisory request（建议请求）**；在 ShareGPT 上这类信号平均比对应推理请求早 **11.3 秒**到达，MetaGPT 在 4×A100 上平均早 **5.8 秒**。Agent 负载更结构化：调用图（图 8）给定后，上游 agent 一执行就可以对下游所有可能被调用的 agent 发建议请求。有了这个提前量，KV cache 的搬运就可以**移出关键路径**，卸载不再意味着粘性，调度也终于可以回到「按请求」的粒度——这正是数据库/Serverless 里 compute–state 解耦带来的同一类红利（§2.3）。

但作者最诚实的一段是 §3.2：建议请求**只说了可能来、没说何时来、更没说要多长**。它没有长度信息（显存占用无法预估）、没有顺序保证（早到的建议不等于早到的请求）、还可能纯属噪声（用户打了字又删掉）。全文的工程难度全部来自这三个信息缺口。

## 核心设计

两个组件（图 9）：**global scheduler**（对外三个接口：inference / advisory / invalidation）与**每节点 node manager**。实现约 2400 行 Python，用 gRPC 连接，并与 vLLM 的 block manager 对接做协作式显存管理（§4.1）。

### 1. 分层内存 + 惰性放置（§3.4）
请求按「advisory 触发 → 落到最可能命中的节点 → 逐层上提」的顺序流动。作者给出三种情形的完整推演（§3.4 末）：显存充裕时一次拷到 GPU/host/disk 三层；压力上升时按优先级淘汰；显存为零时只放 host+disk，靠 layer-wise 读取在推理时逐步上提。

### 2. 优先级式 KV 管理（§3.4）
既然无法判断「哪个会话先来」，作者把优先级从**会话维度降到层维度**：LLM 逐层计算，低层的 KV 一定先被用到，于是**低层块优先级更高**、高层的块可被淘汰。多个建议请求同时到达时，先把两边的低层 cache 都放进 HBM，高层延后。默认淘汰策略是「先丢最近最少使用请求的最后一层」。消融显示这一项在峰值负载下贡献 **21.7%** 吞吐（图 17）。

### 3. 协作式显存管理（§3.4）
node manager **机会式**填满空闲 HBM；一旦 serving 框架急需显存，可以直接覆盖这些页——因为 host 侧有完整副本，purge 是零传输代价的。同时后台线程持续把新生成的 cache 写到最慢层（disk/blob），并以用户设定的过期阈值做最终淘汰。最慢层永远保留**完整副本**，从而保证任何上层都可以安全地按需丢弃。这一项是全部机制里最关键的一条：去掉它，吞吐下降 **7× 以上**（图 17 左）。

### 4. 层内异步读写（§3.4）
借用 CachedAttention 的思路，把「加载下一层」与「计算当前层」流水化；去掉它，重压吞吐掉 **18.4%**。

### 5. 应用侧集成（§3.5，图 10）
聊天机器人只需三行 JavaScript，在输入框 `input` 事件里调用 `symphony.advisory_request(session)`；Agent 场景先跑一个小规模 profile 得到调用图，运行时对**所有**下一个可能 agent 都发建议请求（允许一部分假阳性），并保留 invalidation API 供应用主动撤回。

## 关键证据

平台（§4）：**2 节点 × 4×A100-80GB**，256 GB DRAM，4 TB SSD，节点间 **100 Gbps 以太网**；模型 LLaMA-3.1-8B（128K 上下文）与 LLaMA-2-13B（32K）；ShareGPT 与 BurstGPT 各取 1000 条会话，到达时间由「阅读速度 + 打字速度」模型合成；Agent 用 MetaGPT 在 8 卡上跑。基线：vLLM、InferCept、Llumnix，以及作者自行拼装的 **Llumnix+InferCept** 强基线。

- **TPOT（图 11a/12a）**：相对 vLLM 降低 **1.4–1.9×**（8B）与 **1.31–1.9×**（13B）；相对 InferCept 最高 **2.5×**，相对 Llumnix 最高 **1.8×**，相对 Llumnix+InferCept 最高 **1.6×**（其中 0.2× 来自 InferCept 本身省掉的重算）。
- **TTFT（图 11b/12b）**：最高 **2.4×** 改善——摘要里的「2.4× 端到端延迟」实际对应的是这一项。
- **并发能力（图 11c/12c）**：vLLM 服务 64 用户时 TPOT 18 ms，SYMPHONY 服务 **512 用户**时 TPOT 20.5 ms（正文措辞为「最高 8× 用户数」）；相对 InferCept 在 1024 用户下 **4.2×**，相对 Llumnix+InferCept **1.9×**。
- **负载均衡（图 15）**：256 并发用户下，InferCept 单实例负载超过中位数的 **3.1×**；SYMPHONY 与 vLLM 一样接近平坦（因为两者都是无状态路由）。
- **Agent 场景（图 16）**：MetaGPT 生成 4/8/12 个代码文件，相对 vLLM 总时间降低 **2.8×**、相对 Parrot-Serve **1.7×**；profiling 成本约 12 分钟/10 条 prompt（4×A100）。
- **鲁棒性**：60% 假阳性建议请求下吞吐仅掉 **2.1%**（图 20）；10% 建议请求缺失时每 token 延迟 21.3 ms → 24.4 ms（+6%），100% 缺失则退化到与 InferCept 同级（图 19）。
- **与压缩方案叠加（图 14）**：相对 LMCache/CacheGen 式有损压缩流式方案高 **35%**，再叠加其压缩算法还能再提 **47%**。
- **预填重型负载（图 18）**：把请求全换成 1024 token 输入 + 1 token 输出后，InferCept 仍因负载不均吃亏，Llumnix+InferCept 因只有一个 decode step 而无法完成迁移——这是「粘性」最纯粹的反证。

## 隐含假设与批判性分析

1. **吞吐口径在文内自相矛盾**：摘要写「4× more requests」，§4.2 正文写「up to 8× the number of users」（64 → 512），而图 11 的 caption 又写「4× the users (64 vLLM and 256 for SYMPHONY)」，并且 caption 的平均 TPOT 是 18.5 ms 而正文是 18 ms。三个数字互不一致，读者无法确定 8× 是否只是在更宽松的 TPOT 容差下取得。
2. **建议请求不是免费的，它要求改应用**：三行 JS 很轻，但意味着**只有被改造过的前端才能受益**，且系统对「100% true positive rate」的定义依赖于「所有推理请求都经过这个前端」。缺失 10% 只掉 6% 的说法是在他们自建的读/打字速度 trace 上得到的；真实场景里粘文本、语音输入、API 调用都不产生建议请求。
3. **11.3 秒这个关键数字是合成出来的**：ShareGPT 没有到达时间（§4 trace generation 自述），作者用阅读 + 打字速度模型反推，并「承认」假设用户读完立刻发下一条。因此「提前量足够隐藏搬运」既是设计前提也是评测前提，二者无法互相验证。
4. **基线不完全对等**：vLLM 被接上了 SYMPHONY 自己的全局调度器（§4 baselines），而 InferCept/Llumnix 保留原生调度。这让「vs vLLM 的 1.4–1.9×」更干净地隔离了预取收益，但也意味着「vs InferCept 的 2.5×」里混入了调度器差异。
5. **只有 8B/13B、8 卡、单集群**：motivating example 用的是 LLaMA-3.1-405B 需要多层存储，但实测没有超过 13B，也没有 TP/PP 下的评估。而按层的优先级淘汰在张量并行下要跨卡协调（每卡各持 head 分片），在多节点流水下低层与高层分居不同节点，这套「按层淘汰」的语义会变形。
6. **基线命名混乱**：§1 把参考文献 [21] 称为 CacheGen，§4 与图 14 却写成 LMCache，同一引用被赋予两个不同系统的名字，读者无法确认对比对象究竟是哪一个。
7. **对抗面被显式排除**：§3.6 承认恶意用户可以灌入大量假建议请求打垮系统，只给出「可以借 DDoS 缓解手段限流」的定性说明，未做任何实验。这与它把假阳性当作良性噪声的整套论证是一个明显缺口。

## 关联脉络

- **同族的「有状态服务」路线**：[[Prefix-Caching]] 解决的是*同一模型内*前缀复用，SYMPHONY 解决的是*跨时间*的会话驻留；[[CacheBlend]] 处理的是非前缀 KV 的拼接重用，两者正交且可叠加（作者实测与压缩流式方案叠加还有 47%）。
- **调度维度上的近邻**：[[Libra-NSDI26]] 用微请求为单位在共存式与分离式部署间切换；[[JITServe-NSDI26]] 直接面对「输入/输出长度不精确」，与本文 §3.2 的「建议请求没有长度信息」是同一问题的另一种解法（不精确信息下做 SLO 感知调度）；[[FastServe-NSDI26]] 用逐 token 抢占消掉队头阻塞，可与「按层淘汰」组合成两级回收。
- **算存解耦与分层的上下游**：[[Disaggregated-Serving]] 把 prefill/decode 拆到不同实例，[[Mooncake]] 把 KV 做成以 cache 为中心的中心化池；SYMPHONY 的差异是**保留分层（含磁盘/远端 blob）且不要求粘性**。与 `DirectKV`（OSDI26，零拷贝卸载）走的是相反取舍——后者坚持不搬第二份，前者承认要搬、但把搬移到关键路径之外。
- **相邻的冷启动问题**：[[HydraServe-NSDI26]] 关心「没有 worker 时多快能起来」，SYMPHONY 关心「有 cache 时多快能把它接上」，两者合起来才是完整的无状态化路径；对应概念页 [[Serverless-Computing]]。
- **实体依赖**：[[vLLM]] 的 paged block manager 是「协作式显存管理」得以实现的接口基础，对照组还涉及 [[SGLang]] 式的调度优化思路。
