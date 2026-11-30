---
type: paper
title: BEAM：SLO 约束下资源与功耗联合优化的节能 LLM 推理
full_title: "BEAM: Joint Resource–Power Optimization for Energy-Efficient LLM Inference Under SLO Constraints"
venue: MLSys
year: 2026
source_pdf: "[[43ec517d68b6edd3015b3edc9a11367b.pdf]]"
source_md: "[[43ec517d68b6edd3015b3edc9a11367b.md]]"
tags: [llm-serving, energy-efficiency, dvfs, chunked-prefill, pipeline-parallelism, slo]
updated: 2026-11-30
---

# BEAM：SLO 约束下资源与功耗联合优化的节能 LLM 推理

> **原题**：BEAM: Joint Resource–Power Optimization for Energy-Efficient LLM Inference Under SLO Constraints

## 核心问题与洞察

推理和训练的目标不同：训练看吞吐，推理必须满足**逐请求**的 TTFT 与 TBT 约束。"最早可能完成时间"与"截止时间"之间的那段余量（latency slack）就是可以拿去换电的预算（§2.1）。

问题在于现有系统只在一个轴上花这笔预算（§2.2）：

- **资源效率轴（管 Time）**：靠 batching 降低单位 token 的时间占用，代价是把 slack 花在排队等待上。图 1 给出的量级很吓人——约 2000 个输入 token 的批次，单 token 延迟与单 token 能耗都比单 token 批次低 145× 与 144×（Llama 3.3-70B，8 张 A100-80GB，TP=2/PP=4）。
- **功耗效率轴（管 Power）**：靠 DVFS 降频，代价是把 slack 花在执行变慢上。图 2 显示每条负载曲线都存在一个能耗最优的"谷底"频率。

**关键洞察是这两条轴共享同一笔零和预算且强耦合**：改变 batch 就改变了工作负载的计算强度，从而整体平移 DVFS 的最优工作点（图 2 左 16 token 访存受限与右 512 token 计算受限的谷底位置不同）。传统 serving 系统把预算全花在资源轴上、频率固定拉满；节能系统把预算全花在功耗轴上、batch 策略却当成既定条件——两者都只是各自曲线上的局部最优，找不到换一条更优曲线后的全局最优。作者进一步指出，先前唯一同时考虑两轴的工作 DynamoLLM 是在集群级、5 秒粒度上调实例数与模型并行，对突发流量太慢。

于是问题被重新定义为：**在毫秒粒度上，把一笔有限的 slack 同时分配给 chunk size、microbatch 数与 GPU 频率三个 knob，求真正的 Energy = Time × Power 最小点**，同时满足两个互相打架的 SLO（TTFT 给 prefill，TBT 给 decode）。

## 核心设计

### 1. 三条设计原则与两个调度器（§3.1–3.2）

- **P1 事件驱动**：只在两类事件上重新决策——新 prefill 请求到达、任意请求（prefill 或 decode）完成。稳态时零控制开销，突发时立即响应。这直接针对"窗口式周期采样必然滞后"这一缺陷。
- **P2 相位感知**：控制器按当前相位把决策分派给 **S1（prefill 调度器，目标是 TTFT）** 或 **S2（decode 调度器，目标是 TBT）**。理由是 prefill 计算密集、decode 访存受限，两者在同一批 GPU 上争抢 SM 与带宽，一个 knob 很少对两边同时有利。
- **P3 模型驱动**：用离线 profile 得到的轻量预测模型，把三维耦合搜索降成常数时间的有界搜索。

系统嵌在 vLLM 运行时里：状态监控钩子收集队列长度、GPU 利用率与完成事件，触发后由 S1/S2 查表 + 求解，输出动作给 vLLM（改 chunk size / microbatch 数）和 DVFS 控制器（改频率）。

### 2. 降维的离线 profile：只测 (num tokens, frequency)（§3.3）

三个 knob 的联合空间指数爆炸，作者的关键观察是：**chunk size（prefill）与 microbatch 数（decode）对性能与能耗的影响，主要都通过"单次前向处理的 token 数"这一中间量体现**。于是只需刻画单个前向的基本关系 `L(num tokens, f)` 与 `E(num tokens, f)`，profile 维度从 3 降到 2。

采样是稀疏的，依据 GPU 性能对 token 数的 tile 量化特性：小 token 区（decode 相关）只取少量代表点，大 token 区（prefill 相关）只取 S1 可能选到的 chunk size 取值，各频率都要测。给定模型与并行配置，整个 profile 约 30 分钟。因为按 PP 每个 shard 独立刻画，S1/S2 可以解析地把 shard 级 profile 组合成整条流水线的指标——这也是它只 profile 一次就能覆盖多种配置的原因。

### 3. S1：chunk 与频率的联合搜索（§3.4）

每次有新 prefill 到达时触发，目标是在满足**新请求的 TTFT** 与**在跑的 decode 的 TBT** 两个约束下，找能耗最低的 `(chunk size c, frequency f)`。算法就是把候选 `(c, f)` 全枚举一遍（超过 100 个组合）、用式 1 组装出 TTFT/TBT、剪掉违约者、取能耗最小者。由于可行域在 `(c, f)` 平面上是凸的，一旦降频开始违约就可以提前终止。

图 5 的例子很能说明耦合：对 2048 token 的 prefill，配置 B `(256, 810 MHz)` 与配置 A `(384, 1100 MHz)` 都满足 SLO，但 A 用更大 chunk + 更高频率，牺牲一点 TBT 换来 450 J 对 680 J 的能耗差。

### 4. S2：microbatch 数与频率的联合搜索（§3.5）

decode 阶段把 D 个并发请求切成 `1 ≤ m ≤ P` 个 microbatch，每批 `b = ceil(D/m)` 个 token，预估 `TBT ≈ L(b, f) × P`，同样是枚举 `(m, f)`、剪掉违反 TBT 者、取能耗最小。取舍方向很清楚：`m` 大则 microbatch 小、流水线气泡小、延迟好但计算效率低；`m` 小则反之。请求变多时 S2 偏向更大 `m`，请求稀薄时偏向更小 `m` 以找回效率。

### 5. 实现细节里的两个关键工程决定（§4）

- **DVFS 异步化**：NVML 锁频（`nvmlDeviceSetGpuLockedClocks`）需要 7–10 ms，放在后台线程里发，绝不阻塞 vLLM 调度循环。
- **能耗计量**：sidecar 进程每 200 ms 轮询 `nvmlDeviceGetTotalEnergyConsumption`，事后核算，不进关键路径。
- vLLM v0.11+ 上约 1,100 行代码，S1/S2 本身执行 <1 ms。

## 关键证据

硬件为 A100-80GB ×8 SXM4（Llama3.3-70B-Instruct，TP=2/PP=4）与 A100-80GB ×4（Qwen2.5-32B，TP=2/PP=2）。负载取 ServeGen 的 m-small trace，1 小时、聚焦 19:00–20:00 的突发时段、平均 1800 token/s。Baseline 有两个：Vanilla vLLM；以及 **Window-DVFS**——每 5 秒按采样负载重配频率，模型在 600–1400 MHz 与 600–6400 TPS 上 profile 得到，作者明确说它只保留 DynamoLLM 的周期采样 + DVFS 机制，不含其多节点/模型特性。

- **端到端节能**：Llama3.3-70B 上只用 Vanilla vLLM 的 **49% 能耗**（即降 51%），相对 Window-DVFS 再降 **30%**；Qwen2.5-32B 上降到 Vanilla 的 **53%**。
- **SLO 达成率**：Llama3.3-70B 上 TTFT 94.9%、TBT 94.5%，相对 Window-DVFS 只损失 0.1%（TTFT）与 0.9%（TBT）；Qwen2.5-32B 上为 98.2% 与 100.0%。
- **slack 回收的证据**：图 7 的直方图显示 BEAM 把 TTFT 与 TBT 的均值与 P90 都推向 SLO 边界，而不是靠放宽尾部换能耗。
- **突发响应**：Poisson 到达、平均输入 256 / 输出 64，基线 4 req/s（约 1000 tps），60–80 s 注入 20 req/s（约 4800 tps）的突发。BEAM 在突发开始即刻升频并切到 TTFT 友好的 chunk，突发结束即刻降回；Window-DVFS 因依赖历史负载，升频偏慢偏少、突发后还长时间维持高频。
- **负载爬坡**：2 req/s（约 2000 tps）线性升到 6.4 req/s（约 6400 tps）。低载时 BEAM 主动吃 slack，随负载升高逐渐收敛到 Vanilla vLLM；到 6400 tps 时所有方法都违反 TTFT，说明已超出容量。
- **消融**（1 分钟 trace，Poisson 3 req/s，输入 512 / 输出 64）：仅 DVFS 就到 Vanilla 的 73%；加入动态 chunk 选择（S1）再降约 2%；再加入 S2 再降约 19%，且 TTFT/TBT 惩罚可忽略。
- **预测模型保真度**：跨 Qwen2.5-14B/32B、Llama3.3-70B 与 tp2pp4/tp4pp2 配置，TBT 的 MAPE 为 9.2%–18.8%，TTFT 为 11.0%–27.0%。
- **并行配置**：固定 TTFT SLO 1000 ms、TBT SLO 取 160/200/240 ms 时，PP 重的（TP=2/PP=4）比 TP 重的（TP=4/PP=2）更省能，这也是全文主配置的选择依据。
- **开销**：S1/S2 有界搜索 <1 ms；DVFS 动作 7–10 ms 但被移到后台线程。

## 隐含假设与批判性分析

1. **锁频权限把适用范围压到自有集群。** 实现依赖 `nvmlDeviceSetGpuLockedClocks`，artifact 还要求容器以 `--privileged` 运行。这个前提在公有云多租户、MIG 切分、或托管推理服务里通常拿不到；而且 GPU 时钟是**设备级**而非进程级，BEAM 的毫秒级调频会与同卡邻居互相干扰，论文没有讨论这一点——而这恰恰是本方法在实际部署里最先撞到的墙。

2. **能耗计量的粒度与控制粒度不匹配。** 所有能耗数字来自 NVML 累计能耗计数器、200 ms 一次轮询。1 小时 trace 的总量对比是可用的，但毫秒级决策的收益归因（尤其是突发实验里"及时降频省了多少"）无法用 200 ms 采样分辨；论文对突发场景只给了定性时间线，没有给能量差值，这个缺口与该计量方式是自洽的。

3. **headline 数字的对照对象是被裁剪过的 baseline。** 30% 这个最醒目的节能幅度是对 Window-DVFS 的，作者明确写出该 baseline 只保留 DynamoLLM 的周期采样 + DVFS，不含其重配置、模型分片缩放、请求长度池化等能力。因此这个数字不能读作"比 SOTA 省 30%"，只能读作"在同为单节点 DVFS 的条件下，事件驱动优于 5 秒窗口"。ThrottleLL'em 与 GreenLLM 也未进入实验对照。

4. **SLO 达成率与预测误差合起来看余量很薄。** TTFT 预测 MAPE 高达 27%，而达成率 94.9% 只比 Window-DVFS 好 0.1%。也就是说约 5% 的请求仍然违约，优势主要来自 slack 更贴近边界而不是更安全。作者没有给出"预测误差分布尾部 × 违约率"的联合分析，也没有在更紧的 TTFT SLO 下做达成率扫描（只扫了 TBT）。

5. **knob 集合是部署时固定的，且只测了非分离架构。** 并行度 TP/PP 在部署时确定，BEAM 只调 chunk size、microbatch 数与频率；作者把"扩展到 prefill-decode 分离架构"写成"只需小幅修改"，但全文没有任何分离部署的实验——而在分离部署里 TBT 约束的归属会变，S1 的问题结构也随之变化。

6. **节能只在未饱和区间被证明。** 6400 tps 时所有方法都违反 TTFT，说明实验刻意停在容量以下；而数据中心里能耗问题最尖锐的恰恰是高利用率区间。此时 batch 已经足够大、DVFS 的能耗谷底趋于平坦，本文"用 batching 换出降频空间"的机制还有多少余量，论文没有回答。

## 关联脉络

- [[Energy-Efficient-Computing]]：本文把这条线从训练侧（Zeus、EnvPipe、Perseus 调频保性能）搬到推理侧，差别在于约束从"聚合吞吐"变成"逐请求 TTFT/TBT"，因此控制粒度必须从秒级降到毫秒级。
- [[Chunked-Prefill]]：chunk size 被当作**资源效率旋钮**而不是延迟旋钮来用——大 chunk 提效但放大 PP 气泡，这一取舍在本文里直接由 TTFT SLO 定价，是与 chunked-prefill 文献不同的使用方式。
- [[Model-Parallelism]]：microbatch 数这个 knob 只存在于 PP 场景（把 decode batch 切成至多 P 份），因此本文的方法论天然绑定 PP；§5.7 给出的"PP 重比 TP 重更省能"是全文主配置选择的实证依据。
- [[LLM-Serving]]：与同批次 [[ML-Productivity-Goodput-MLSys26]] 的问题意识相邻——后者认为利用率类指标掩盖真实瓶颈，本文则认为通过率类指标掩盖了能耗余量，两者都在拆解"单一指标"的失真。
- [[CORE-MLSys26]]：同批次该工作也在做频率协同，但对象是移动端 CPU/GPU/内存多级调频，目标是最小化首 token 延迟且不多耗能；BEAM 是数据中心侧把频率与批处理一起优化以最小化能耗，两者构成"端侧降延迟"与"云侧降能耗"的对照。
- [[vLLM]]：BEAM 是调度器层面的改造（v0.11+ 的 V1 scheduler），1,100 行代码全部落在调度与调频回路里，runtime 与 kernel 完全未动，这决定了它能与其他 kernel 级优化正交叠加。
