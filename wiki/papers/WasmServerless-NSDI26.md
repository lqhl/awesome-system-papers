---
type: paper
title: "Wasabi：Serverless 中 WebAssembly 的分层集成"
full_title: "Hierarchical Integration of WebAssembly in Serverless for Efficiency and Interoperability"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-baqershahi.pdf]]"
source_md: "[[nsdi2026-baqershahi.md]]"
tags: [serverless, webassembly, resource-efficiency, isolation, overcommitment, knative]
updated: 2026-11-30
---

# Wasabi：Serverless 中 WebAssembly 的分层集成

> **原题**：Hierarchical Integration of WebAssembly in Serverless for Efficiency and Interoperability

## 核心问题与洞察

Serverless 的单价比 IaaS 贵。论文引用的一个价格对照是 AWS Lambda 比 Fargate 贵 **2.43×**、比 EC2 贵 **2.09×**（§2.1），而 Prime Video 从 Lambda 迁回单体后成本降了 90%。贵的机制有两层：**空间上**，函数本身资源需求太小，隔离机制的固定开销占比被放大；**时间上**，执行太短，容器启动（冷启动）与保活（keep-alive）的摊销成本被放大。keep-alive 又直接转化为「为不在跑的请求付钱」——这是密度上不去的直接原因。

已有三条 Wasm 集成路线各有缺陷（§1、§2.2）：(1) 专门造 Wasm 原生 serverless 平台（如 Faasm、Sledge）——放弃了现有平台的 HA 控制面、sidecar 网络与安全策略，也接不住存量容器化应用；(2) 把 Wasm runtime 作为 OCI runtime 塞进容器（如 `runwasi`、Knative+WasmEdge、SpinKube）——最省事，但每个 Wasm 沙箱仍然配一套 pod 与 sidecar，**把 Wasm 想省下的容器开销又原样付回去了**；(3) 全量重写平台——工程上不现实。Table 2 把这一谱系按「隔离粒度 / 扩展单元」两维摆开，Wasabi 的位置是**容器与 Wasm 模块两个扩展单元并存**。

**核心洞察一**：负载聚合会统计性地抵消波动。作者用 Azure Functions、IBM Code Engine、华为 FaaS 三套生产 trace 计算不同聚合规模下的变异系数（§2.1，图 1），确认聚合的应用数越多、相对负载波动越小。这意味着「跨租户共享一个容器」不只是省 sidecar，更是**从源头减少需要被扩缩容的对象**。

**核心洞察二**：Wasm 不该是全有或全无的选择。Wasabi 保留容器作为粗粒度编排单元（平台无感、可跑非 Wasm 负载），把 Wasm 模块当作细粒度执行单元塞进去，形成**两级隔离**（§3.1，图 2）：容器边界给了第二道安全墙，Wasm SFI 给了租户间内存隔离，threaded cgroup 给了 CPU 隔离。相比只做一层隔离的既有系统，它多付了一次「容器」的账，但换来了与既有云平台的全部互操作。

## 核心设计

**WasmBox（§3.1）**：一个 pod 里跑一个 multiplexer 容器 + 一个 sidecar；多个租户的 Wasm 模块共享这个 multiplexer。容器大小是可调参数，直接决定「扩展粒度 vs 碎片」的权衡，默认 **6.5 GB**。

**资源感知的自动扩缩（§3.2）**：不用并发数或实测用量，而用**在飞请求声明的资源需求之和**。每个 WasmBox 的队列实时维护 `R_Running + R_Queued`，autoscaler 每秒轮询、按窗口平滑，再除以单 Box 容量与超卖系数得到目标 Box 数：$n = \sum (R_{Running}^{i}+R_{Queued}^{i}) / (R_{WB}\times(1+r_{OC}))$。理由是并发数对「一个又重又慢的函数」完全不敏感，而 Kubernetes HPA 既不能缩到 0，metrics 采集间隔又只有 10 s（§3.2 明确点出这两条）。

**资源感知排队与安全超卖（§3.3）**：每个 WasmBox 的队列是独立反向代理，入队时把请求的资源需求加进计数器，出队时扣回。准入判据（公式 2）用的是**分配量而非使用量**的差值，因为已在运行的模块在请求期间可能把内存吃到上限；万一同时爆发，swap 作为泄压阀兜底（作者称实验中从未触发）。

**内存预分配（§3.4）**：Wasm 的内存分配比 native 更依赖 CPU，亚核级 per-request 限额会让小函数被不成比例地拖慢。WasmBox 维护内存池，按限额的 **20%** 预分配——这是实测出来的折中点，全量预分配反而浪费且更慢。

**安全模型（§4）**：TCB 是宿主 OS + Wasm runtime，不防被攻陷的内核。除 SFI 外，Wasabi 比 Cloudflare Workers（V8 isolate）多一层线程级 cgroup、比 Faasm 多一层容器级 cgroup，并且**每请求销毁执行上下文**（Wasmtime Engine / WasmEdge VM / threaded cgroup）以防状态泄漏——这与「复用沙箱换冷启动」的主流做法相反。论文给出四种可部署的隔离档位（跨用户共享 / 同组织 / 同应用 / 同函数）。

**实现（§5）**：multiplexer 约 **1.55K 行 Go**，对 Knative 的 Queue-Proxy / Autoscaler / Activator 改动约 **1.7K 行**，相对 Knative Serving 约 200 万行是 **<0.1%**；Wasm 二进制放在 CephFS 共享卷，cgroup 限额靠 `runtime.LockOSThread` 把 goroutine 钉到固定 TID 再写 `cgroup.threads`。

## 关键证据

平台（§6.1）：1 控制节点 + 7 工作节点（16 vCPU Xeon E5-2680 v4 / 32 GB），Azure Functions trace 随机抽 300 个应用、>125K 次调用、每轮 2 小时；基线为 Knative（conc=1 / conc=2）、Knative+WasmEdge、Spin（SpinKube + KEDA）。

- **分配量（图 5）**：相对四个基线，memory-seconds 低 **10.47× / 11.55× / 9.75× / 8.15×**，CPU-seconds 低 **13.54× / 13.73× / 12.62× / 9.67×**。主因是 pod 创建次数下降 **>98%**，keep-alive 浪费随之消失。
- **实测用量**：内存用量低 9.91× / 7.88× / 19.89× / 12.7×；CPU 用量与基线相当（Spin 更差）。**注意 Knative+WasmEdge 的内存反而比 Knative 更差**——pod 初始化更慢、keep-alive 摊得更久（§6.2 自己的解释）。
- **解耦两种收益（§6.3，图 7）**：把负载固定在饱和吞吐、禁止扩缩容后，Wasabi 相对 Knative+WasmEdge 只赢 **19.31%**（几何均值）；而跑真实 trace 时赢了 **8.98×**。这个对比很重要：**绝大部分收益来自跨租户共享消掉 keep-alive，而不是「Wasm 比容器轻」**。同时 GB-per-rps 低 **1.95×**（图 8）。
- **灵敏度（§6.4）**：WasmBox 超过 6.5 GB 后服务时间右移（内存分配/释放 syscall 过多），小于 6.5 GB 则 pod 创建与 keep-alive 变多（图 9）；超卖率 **40%** 时内存分配显著下降而 P99 几乎不动，200% 时明显劣化（图 11）；预分配 0.2 是拐点（图 12）。
- **排队的作用（§6.4）**：默认 Knative queue-proxy 在 5 秒突发里让 **193/450（42%）** 请求失败，Wasabi 的资源感知队列 **0 失败**。
- **复用真实代码时的代价**：multiplexer 中位开销约 **1 ms**，其中 cgroup 增删约 500 µs 占大头（表 1）。
- **异构共存（§6.2）**：一半跑容器、一半跑 Wasm 时，memory/CPU-seconds 只降 **13.7% / 15.2%**，平均服务时间改善 1.63×——**收益被「留在容器的部分」稀释**，这是本文最重要的收益边界。
- **可复现性坑**：Faasm 在作者的部署下 98%（默认 slots）与 94%（按平均 CPU 设 slots）失败，因此完全无法纳入对比（§6.2）。

## 隐含假设与批判性分析

1. **8–13× 是「分配量」而非「用量」**。分配量衡量的是「被预留但别人用不了」的容量，这正是 serverless 计价的基础，所以口径本身合理；但读者容易把它当成同等硬件的吞吐提升。作者自己在 §6.3 把真实密度收益降到 19.31%，这个数字应该被引为主要结论。
2. **基线是被自己挑出来的弱版本**。Knative 的 conc=2 意味着每个 pod 资源翻倍且不跨应用共享，这几乎必然导致 keep-alive 浪费最大化；论文没有做「Knative + 更聪明的 keep-alive 预测（如 Icebreaker / 预暖）」的对照，因此 8.98× 里有多少是 Wasabi 的架构功劳、多少是基线策略太笨，无法分离。
3. **trace 回放的是「模拟函数」**。Azure trace 不含真实代码，作者用 workload-emulating functions 复现 CPU/内存/时长（§6.1）。这能验证密度与干扰，但**验证不了真实 Wasm 编译产物**（WasmEdge 对 Go/C# 的 GC、异常、线程支持）在共享 multiplexer 里的行为，也验证不了真实镜像/模块加载时间分布。
4. **「每请求销毁上下文」与「快速启动」是矛盾的**。为防状态泄漏，每请求重建 WasmEdge VM 与 cgroup，这在表 1 里已经被量化为约 1 ms 固定成本。对毫秒级函数（本文正 targeting 的场景）这不是小数目；论文只在「相对平台延迟可忽略」的口径下淡化了它。
5. **没有攻击实验**。§4 的隔离是**设计层面**的论证（SFI + cgroup + capability-based WASI + 四种共享档位），既没有 red-team 也没有对 WasmEdge 已知漏洞的讨论。共享 multiplexer 意味着一个 runtime 0-day 直接跨租户，这个风险转移没有被量化。
6. **粒度与碎片的内在冲突没有解**。6.5 GB 的 WasmBox 意味着最小调度单位是 6.5 GB 内存 + 约 3.25 核，对「小函数高密度」的目标是相当粗的。论文承认调大调小都有代价，把调参推给「provider 用离线仿真定期调」（§3.1），等于把问题留给了运维。
7. **只做 CPU 与内存**。网络与 I/O 没有任何隔离或计费讨论，sidecar 是共享的，页缓存、磁盘带宽、连接数都是噪声邻居的潜在通道。
8. **规模很小且无故障场景**：7 个工作节点、单集群、无跨节点/NUMA 实验，也没有节点失效、驱逐、descheduling 对 WasmBox 的影响——而真实平台里这些才是 keep-alive 与密度的主要对手。

## 关联脉络

- **Serverless 效率谱系**：[[Serverless-Computing]] 里的两条主线——降低隔离成本（[[Firecracker]] microVM、[[Kata-Containers]] 轻量 VM、unikernel）与降低冷启动（预暖、快照）——Wasabi 走的是第三条：**不改隔离原语，改共享粒度**。与 [[Snapshot-Restore]] / [[FaaSnap]] 这类「把冷启动做没」的路子正交，可叠加。
- **相邻的同批工作**：[[HydraServe-NSDI26]] 同样在公有云 Serverless 上压缩冷启动，但它针对的是 LLM 服务的模型加载阶段；Wasabi 针对的是函数本身的容器化开销。一个在模型权重上做文章，一个在模块装载与队列上做文章，二者的目标（更少冷启动、更高密度）一致而手段不重叠。
- **与平台控制面的关系**：因为坚持「Knative 只改 0.1%」，Wasabi 天然继承 [[Kubernetes]] 的调度、探针与 [[Kubernetes]] QoS 语义；代价是它必须在 HPA 不能缩到 0、metrics 10 s 间隔这些约束下自己重造 autoscaler，这正是 §3.2 动机的来源。
- **资源超卖的判据迁移**：本文的「按声明需求而非实测用量做准入 + swap 兜底」与 [[Uber-Failover-NSDI26]] 的 overcommit 池是同一类取舍的两个尺度——一个在单容器内按请求算，一个在机群内按服务层算。两者都依赖「用户会 overconfigure」这条经验事实。
- **可复用的实测结论**：图 1 的「聚合降波动」曲线可以直接用来评估任何多租户共享设计的密度上界；§6.3 的「把扩缩容收益与打包收益分离」实验设计，则是评审任何声称高密度收益的论文时应问的第一个问题。
