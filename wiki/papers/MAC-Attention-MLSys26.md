---
type: paper
title: "MAC-Attention：用匹配–修正–补全复用注意力计算的长上下文解码加速"
full_title: "MAC-Attention: A Match-Amend-Complete Scheme for Fast and Accurate Attention Computation"
venue: MLSys
year: 2026
source_pdf: "[[5ef059938ba799aaa845e1c2e8a762bd.pdf]]"
source_md: "[[5ef059938ba799aaa845e1c2e8a762bd.md]]"
tags: [kv-cache, long-context-inference, attention-reuse, decode-optimization, rope, gpu-kernel]
updated: 2026-11-30
---

# MAC-Attention：用匹配–修正–补全复用注意力计算的长上下文解码加速

> **原题**：MAC-Attention: A Match-Amend-Complete Scheme for Fast and Accurate Attention Computation

## 核心问题与洞察

长上下文解码是 IO-bound：每生成一个 token 都要把不断变长的 KV cache 从 HBM 重新流一遍（§1）。IO-aware kernel（FlashAttention 系列、FlashInfer）与分页 KV 管理（PagedAttention）已经把浪费和局部性做到了相当程度，但"重读并重新处理一大片 KV"这件事本身没有被消除。现有两条削减字节的路线都有内生代价：压缩 KV（低秩投影、量化）改变了信息的表示精度；选择/淘汰 token 或页则限制了模型能访问的范围。作者用图 1 把代价画了出来：在 LongBench v2（至 120K）、LongGenBench（至 16K 连续生成）、RULER（120K）上，随 KV 预算收紧，选择/压缩类方法的精度在不同任务上掉得并不均匀，延迟召回与长文生成受影响最重。

论文的重新定义很干脆：**既不改表示、也不丢 token，而是复用同一解码流里"语义相近的近期查询"已经算过的注意力结果**。这个切入点的依据是一个关于工作负载的观察：在单条流内，query 向量并不是均匀取样的，多轮对话、代码生成、长推理里每步的 query 反复在做类似的"取信息"动作，于是两个相近 query 在共享前缀上诱导出的注意力分布高度相关（§2）。既然分布相关，前缀部分就不必重算。

保真度靠两个具体的算法判断撑住，这也是全文最值得记的两点：

1. **匹配要在 pre-RoPE 空间做**。注意力本身消费的是 post-RoPE 的 query，直觉上在那里比较更自然，而且 Cauchy–Schwarz 确实能给出更紧的 logit 误差界（§3.2.1 式 1）。但 RoPE 的相对旋转 R(m−p) 会随间隔增长把原本相近的 query 推远：块对角的 2×2 旋转让交叉项在频率间相位混叠下衰减，‖Qm−Qp‖ 趋向增大（式 2），匹配率随之下降。改在 pre-RoPE 空间比较，量的是不带位置相位的语义相似度。
2. **复用误差集中在匹配点附近的少数 token**。对 softmax 做一阶展开可知近似误差随 α(p)_k 增大（式 5），而 softmax 质量本就集中在解码游标附近（RoPE/ALiBi 带来的近因偏置）。所以只需重算匹配边界附近一条宽度 r 的窄带，就能把误差压下去，代价是每 head 常数级 O(r)。

## 核心设计

### 1. 分解：把注意力拆成前缀 summary 与后缀

设 ℓ(m)_t = K_t^T Q_m / √d，输出 o_m = S(m)/Z(m)。对任意位置 p 可写成 o_m = (S(m)_{1:p} + S(m)_{p+1:m}) / (Z(m)_{1:p} + Z(m)_{p+1:m})，summary 在不相交集合上按加法合并；p = m−1 的特例正是 FlashAttention 的 online softmax（§3.1）。MAC 的一步就是拿相似 query 的缓存值去近似 S(m)_{1:p} ≈ S(p)_{1:p}、Z 同理。

### 2. Match：pre-RoPE、L2、维度感知阈值、固定窗口

- **为什么用 L2 而不是 cosine**：cosine 只看方向，两个共线但模长不同的 query 会有相同 cosine，却诱导出不同的 logit 尺度与不同的 softmax 锐度。欧氏距离同时约束角度与幅值，能一致地界定最坏情况下的 logit 误差（§3.2.2）。
- **阈值怎么定**：各向同性假设下 Q̃m − Q̃p 服从 N(0, 2I_d)，于是 ‖Q̃m − Q̃p‖² 服从 2χ²_d、集中在 √(2d) 附近。接受条件是距离按比例低于这条"随机重合基线"，比例由 τ 给出（式 3），τ 跨 head 取固定值。
- **候选集只在最近 K 个 query 的 ring 内**，三个理由：匹配点越靠近当前，可复用的前缀越长、收益越大；窗口固定使匹配的内存与计算都是常数而非随序列增长；相似 query 更可能出现在短时间范围内。匹配器是单趟流式扫描，按 ‖Q̃m‖² + ‖Q̃p‖² − 2Q̃m^T Q̃p 累两个内积，bf16 读、fp32 累加，warp 内 shuffle 归约（§3.2.3）。

### 3. Amend：删掉高 mass 窄带再重算

令 R = {p−r+1, …, p}、ρ = Σ_{t∈R} α(p)_t。修正是从缓存 summary 里**减掉**这条带，得到 AS(p)_{1:p−r}，然后在当前 query 下只重算 [p−r+1, m] 并按式 7 合并。式 8 说明修正后的前缀误差随带外残余质量 (1−ρ) 快速衰减，所以固定的小 r 就够用；关键在于这条带是"在创建时就减掉的"，复用时只是一次常数时间的合并（§3.4）。

### 4. 系统实现：三 kernel 微流水（§4）

每个请求维护两个容量为 K 的 ring：pre-RoPE query ring 与 rectified summary ring（S、Z）。ring 按请求全局长度对 K 取模索引，插入 O(1)。

- **K1 Match**：分块 L2 最近邻扫描，per-tile 求最小，warp-only reducer 取每个 (request, head) 至多一个复用点 p，再套式 3 阈值。reducer 用 shuffle 而非 barrier。
- **K2 Amend & Complete**：不同 head 的复用点与带宽不同，band+tail 跨度因而不同；实现把 (request, head) 轴压平，按各 head 的工作量成比例分配 CTA（图 3b），长跨度拿更多 block。
- **K3 Rectify–append**：为刚生成的 token 造下一个 rectified summary 并写回 ring（query 行、注意力行、ln-LSE 标量三行）。它挂在辅助 stream 上、只有一个 event 依赖，结果要到下一次访问同层才用；实现全就地，所以放主 stream 也几乎无延迟。

经济性上，§3.6 式 9 给出一个粗粒度的 break-even：给定每 token KV 读取字节数、每个候选 query 的匹配字节数、窗口 K 与带宽 r，"跳过的 KV 访问"必须大于"匹配加修正的开销"，阈值与上下文长度无关。实践中 K ≤ 1024、r ≤ 512。

## 关键证据

测试床（§5.1）：SGLang 0.4.9 + FlashInfer 0.2.7 kernel，单机 NVIDIA H100 SXM5，CUDA 12.8.1；temperature 0、固定随机种子，只让 attention 路径不同。基准为 LongBench v2（本实验至 120K）、RULER（固定 120K）、LongGenBench（连续生成至 16K，judge 用 LLaMA-3.3-70B）。默认 K = 1024、r = 256，τ = 0.45（上下文重的任务）/ 0.75（生成重的任务）；只在 decode 启用。

**口径说明**：解析稿里表 1 至表 7 与表 4、表 6 等均为图片，具体单元格数值无法读取，以下只引用正文叙述过的数字。

- **精度（表 1 及 §5.3 正文）**：在相同解码设置下与 full attention 持平，个别略好（作者倾向于认为这是 baseline 长上下文计算的噪声），回归很小（例：RULER 在 70B 上）；与选择类 baseline Quest 相比，在相近或更严的 KV 预算下持平或更好。GLM-4-32B 因上下文上限 32K、Phi-4-Mini 在 LongGenBench 上生成质量差，被排除出表。
- **开销结构（表 5 正文）**：Match kernel 在 32K / 60K / 120K 都是 9.1 µs，证明它受窗口而非序列长度约束；load balancer 稳定在 28.6–30.6 µs；attention kernel 在 1%–5% 预算下即使 120K 也约 25 µs，而在 20% 预算下从 32K 的 27.3 µs 涨到 120K 的 65.2 µs。整条 attention 路径在 1% 预算下 32K 63.9 µs、120K 63.6 µs（基本持平），full attention 则从 71.6 µs 涨到 234.2 µs；20% 预算时 MAC 到 120K 也只要 104.5 µs。
- **加速比（图 6）**：MAC-99% 在 batch 32 下 32K 约 13.5×、64K 约 21×、128K 约 34×、256K 约 46×；32K 下 batch 1 只有约 1.1×。低 skip（MAC-60%）叠加小 batch（32K / batch 1）会出现相对 baseline 的小幅回退，这正是"该退回 full attention"的回退点。
- **端到端（图 7）**：在 128K 上每 token 延迟降超 60%，LLaMA 上最多 2.6×；FFN、QKV+RoPE 等非注意力阶段按 Amdahl 定律封顶整体收益。
- **修正带宽度（图 4）**：r ≈ 8 就消掉了大部分误差，r ≥ 256 与 full attention 无法区分；固定 r 时复用间隔越大越敏感，更深的层需要略宽的带。
- **负载均衡（图 8b）**：相对朴素分配把 attention 阶段延迟压 29%–38%，收回约 75%–80% 与完美调度（oracle）的差距；剩下 16%–21% 来自 CTA 粒度与 GQA 组内不均（§5.12、表 6）。
- **MoE（§5.5）**：Qwen3-30B-A3B-Instruct 在同样 τ = 0.45 下命中率 ≥ 99%，精度与 full attention 相当，说明动态专家路由没有破坏语义匹配。
- **逐 step 构成（图 8c–d）**：Match 与 Plan 两段几乎是一条水平线，随上下文长度不变；attention 段随长度增长并随 skip 比例下降，端到端收益因此由"被跳过的 KV 字节"驱动，与式 9 的预算推导一致。
- **配置选择（§A.2、图 10）**：用 KV token 效率 Acc/KV 占比做双重门控（精度不低于 baseline 的 95%）后，可用的膝部集中在 (K, r) 为 (1024, 256)、(1024, 512)、(2048, 256) 这几个点上；窗口太小（K ≤ 128）看似精度没问题但几乎不省字节，窗口变大则会暴露更长的复用间隔、需要更大的带。
- **附加状态（§5.13）**：K = 1024、120K 上下文时额外 HBM 约占 KV cache 的 5%，换来 7.9× 的 attention 阶段加速；即使 K = 2048 也低于 10%，因为附加状态是 O(K) 而 KV 是 O(L)。

## 隐含假设与批判性分析

1. **收益成立的前提是"短程语义重复"确实存在，而这由工作负载而非系统决定**。作者自己把它写成 limitation（§B.5）：注意力全局而平坦、或行为古怪的 head 命中会很少，自然退回 baseline。图 6 里 46× 对应 MAC-99%，也就是 99% 的前缀被跳过；在每步都需要跨全文检索的任务上（RULER 的 delayed recall 恰是这类），skip 比例会掉到几十个百分点，加速随之掉到个位数。论文给了 1%–99% 的完整曲线，但摘要与结论用的是最有利的一端。
2. **τ 与任务强耦合，且直接同时决定精度与加速比**。正文用 τ = 0.45（上下文重）与 0.75（生成重）两组值，τ 松一档就命中更多、skip 更多、也更容易失真。"延迟降超 60%"与"维持全注意力质量"这两个结论共享同一组超参，而超参需要按任务重调；论文把调参写成 guidance（§A.1 的 knee、§B.1 的 τ 与 r 推荐区间），没有给自动选择机制。生产环境里多类请求混跑时，这是一项实际的运维负担。
3. **近似误差只有经验热图，没有形式上界**。式 8 说明误差随带外质量单调下降，但 ρ 依赖数据；图 4 自己就报告了离群点（残余 mass 超出带、query 差接近均匀 logit 缩放），§B.3 的兜底是 Zrect ≈ 0 时退回 full attention。"r ≥ 256 后与 full attention 不可区分"是在 LongGenBench 的特定序列上观察到的，不是对任意输入成立的保证。这与它批评的选择/压缩类方法其实共享同一个弱点：都缺乏逐输出的可靠性证明，只是误差形态不同。
4. **匹配按 query head、KV 按 KV head，这是一个结构性错配**。§5.12 承认同一个 KV 组内不同 query head 可能匹配到不同位置，而实现按 KV 组加载一次 KV 供组内所有 head 使用：只要组里有一个 head 的 skip 率低，整组的活就变多，这部分损失无法通过调度收回（相对 oracle 的 16%–21% 残差）。更麻烦的是 GQA 越激进问题越重：图 8a 显示 40 Q heads / 10 KV heads、窗口 2048 时 match kernel 耗时接近 attention 的 2×。也就是说方法在 KV head 很少的模型上最不划算，而这正是长上下文部署最常见的配置。
5. **评测面窄**：attention 路径加 LLaMA 端到端，硬件只有 H100，batch 与 skip 比例是扫描变量而非真实负载分布。2.6× 是端到端上限，随 batch 与 skip 变化。在被显存容量约束的消费级或边缘设备上，KV 往往根本放不进 HBM，问题从"重读"变成"换入换出"，此时"复用注意力"并不能省下一次 swap，论文未验证这一区间。
6. **只在 decode 生效，对首字延迟没有帮助**。§B.4 明确 decode-only；§A.3 的 prefill 探索显示，即使用全局窗口（inf.）并保持高命中率，整体精度仍落后 full attention，因为 prefill 内后期 token 的复用间隔常常横跨整个 chunk，短修正带补不回来。长上下文服务的 TTFT 往往由 prefill 主导，所以 MAC 优化的是 TBT 而非 TTFT。另外 §5.4 报告 Quest、RocketKV、Multipole 在其复现下"加上额外开销后甚至打不过 full attention 的 FlashInfer"，这类 baseline 复现质量的疑问同样适用于 MAC 自身的实现，但论文没有对自己做同样的怀疑。

## 关联脉络

- **在 [[KV-Cache]] 与 [[Sparse-Attention]] 之间的第三条路**：压缩改表示、选择改可访问集合、MAC 改"是否重算"，三者对 KV 的写操作分别是编码、淘汰、什么都不做。这也解释了它为什么能与前两类叠加：它不占用 KV 的表示自由度。相关地，[[Long-Context-Inference]] 里讨论的"KV 预算"在 MAC 里变成了"跳过比例（skip ratio）"，是一个可以逐 step 波动的动态量，而不是一次性配置。
- **与 [[Prefix-Caching]] 的区别与共性**：前缀缓存按字面前缀重叠跨请求复用，MAC 在单条流内按 query 语义相似度复用，与字面前缀无关。两者共享同一套数学基础——summary 的可加合并；也共享同一个实现前提：合并必须数值稳定，所以走 log 域。
- **实体层**：complete 阶段的合并恒等式直接来自 [[FlashAttention]] 的 online softmax（Milakov & Gimelshein 的 running max/sum 递推）；实验底座是 [[SGLang]] 加 FlashInfer kernel；长程召回能力用 [[RULER]] 度量，而 RULER 恰是它回归最明显的地方（§5.3 提到 70B 的小幅回归）。
- **同批次对照（同攻 IO 瓶颈，层次不同）**：[[BLASST-MLSys26]] 在 kernel 内用在线 softmax 的固定阈值直接跳块（prefill 1.62×、decode 1.48×），[[FlashAttention-4-MLSys26]] 在 Blackwell 上重设异步流水线（1.3×）。前者减"要算的块"，后者减"每块的等待"，MAC 减"要读的前缀"；三者可以叠在同一条 decode 路径上。
- **同批次对照（kv-memory 方向）**：[[OPKV-MLSys26]] 把可召回稀疏以插件方式接进分页 KV 管理（解码吞吐高 1.3–1.8×），[[LocalityAware-BeamScheduling-MLSys26]] 在消费级 GPU 上按局部性重排 beam 以减少 KV 搬运。三篇的共同判断是 KV 字节数决定 decode 成本，分歧在于 MAC 认为可以靠时间维度的复用把字节降到常数，另两篇认为字节必须真的搬、只能把搬运安排得更聪明。
