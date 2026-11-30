---
type: paper
title: fabric-lib：面向 LLM 系统的 RDMA 点对点通信
full_title: "fabric-lib: RDMA Point-to-Point Communication for LLM Systems"
venue: MLSys
year: 2026
source_pdf: "[[c51ce410c124a10e0db5e4b97fc2af39.pdf]]"
source_md: "[[c51ce410c124a10e0db5e4b97fc2af39.md]]"
tags: [rdma, point-to-point, moe, disaggregated-serving, kv-cache, rl-training, portability]
updated: 2026-11-30
---

# fabric-lib：面向 LLM 系统的 RDMA 点对点通信

> **原题**：fabric-lib: RDMA Point-to-Point Communication for LLM Systems

## 核心问题与洞察

分片推理（prefill 与 decode 分离）、MoE 路由、异步 RL 微调这三类新负载，通信模式都不是集体通信：成员随扩缩容变化、流量按 token 稀疏不均、每次只跟一小撮对端换数据。而 LLM 框架的通信层几乎全建立在 NCCL / `torch.distributed` 之上，集体通信的四条约束恰好全部踩雷（§2.2）：成员固定（无法动态扩缩容）、初始化需全局同步（阻塞独立建连）、操作顺序必须全体一致（额外同步）、buffer shape 必须统一（点对点也被迫定长）。库虽提供 SEND/RECV，但组合起来达不到可用延迟。

真正的障碍不是「没人做 RDMA 点对点」，而是**硬件碎片化下缺少统一抽象**。NVIDIA ConnectX 走传统 RC 传输、保证按序；AWS EFA 实现私有 SRD 协议、可靠但乱序（§2.1）。现有方案因此各自绑定厂商：DeepEP 依赖只有 ConnectX 才提供的 GPU 发起 RDMA（IBGDA）；NVSHMEM 在 EFA 上严重退化；Mooncake 与 NIXL 对 EFA 缺少支持或仍属初步。

作者的洞察很省力也很关键：**两类硬件真正的公共能力是「可靠但可乱序送达」**——ConnectX 的 RC 可以主动忽略顺序，EFA 的 SRD 本来就不保证顺序。只要完成通知不依赖消息顺序，就能用同一套语义覆盖两者。于是问题被重定义为：构造一个**无顺序假设**的完成通知原语，把点对点通信从硬件特性里解耦出来。

## 核心设计

### 1. WRITEIMM + IMMCOUNTER：无顺序假设的完成语义（§3.1、§3.3）

传输层只暴露少数几个原语：双边 SEND/RECV（RPC 式小消息）、单边 WRITE 与 WRITEIMM（可携带 32 位立即数）、以及在此之上的 `paged write`（按 indirect index / stride / offset 写分页区域）、`scatter`（向一组 peer 各写不同偏移）、`barrier`（仅立即数的通知）。**所有这些操作之间没有任何顺序保证**。

完成通知统一由 IMMCOUNTER 承担：它为每个立即数值维护计数器，事件来自底层设备的 completion queue，只在 payload 完整送达后才递增，因此保证原子性。使用者用 `expect_imm_count` 注册「期望多少个立即数事件」，计数器可经 GDRCopy 与 GPU 同步、直接被轮询，或交给独立回调线程。

这套设计能成立，靠的是一条显式的正确性论证：RDMA 规范要求 WRITEIMM 的 **payload 先于立即数发出**，而 PCIe switch 保证发往同一设备的写有顺序。立即数打到 CPU、数据打到 GPU，看似跨设备，但因为采用 host-proxy 架构，CPU 观测到目标计数后发起的任何 CPU→GPU 操作（启动 kernel、经 GDRCopy 改标志位）都会被 PCIe switch 排在前面的 NIC→GPU 数据写之后，因此 GPU 看到 payload 时它一定已经可见。这是全文最需要读者自己复核的一段推理。

另有一个小的辅助机制：`alloc_uvm_watcher` 在统一虚拟内存中登记一个字，用 GDRCopy 轮询它的变化，回调会同时拿到新旧值。它存在的意义是让 host 能在**CUDA graph 内部**的 kernel 推进时就发起传输——否则分片推理根本不知道某一层何时算完。

### 2. 多网卡透明聚合与 NUMA 亲和（§3.2、§3.4）

引擎为每张 GPU 起一个 worker，每个 worker 管理一个 DOMAINGROUP，内含 1–4 个按硬件特化的 DOMAIN（一个 DOMAIN 对应一张 NIC）。指标要求是：单张 ConnectX-7 就给 400 Gbps，而在 AWS p5 上要凑到同样带宽必须把四张 100 Gbps EFA 聚合起来（p5en 是两张 200 Gbps）。因此每次传输都要知道源与目的之间有哪些 NIC，才能做分片与负载均衡。实现是 Rust，worker 线程绑定到设备所在 NUMA 节点的核，与该 NUMA 节点相关的数据结构在绑定之后才分配，跨线程通信用无锁队列。

一个硬性限制被写进设计：**所有 peer 必须使用相同数量的每 GPU 网卡**，否则无法预知对端的 NIC 布局来分片。

### 3. 两张网卡各自的特化（§3.5）

统一接口不等于统一实现，特化部分被压到 DOMAIN 层：EFA 侧通过 libfabric 为每张 NIC 建一个 fabric domain，由于 EFA 对仅含立即数的零长写并不要求有效目标描述符，引擎反过来对所有传输强制提供有效描述符，并对 bulk transfer 与 peer group 采用 work request 模板化，把公共字段预先填好再提交。ConnectX 侧通过 libibverbs：每对 peer 先用一个 UD 队列对交换 RC 握手，然后建两个 RC 队列对，一个专供双边 SEND/RECV，一个专供单边 WRITE / WRITEIMM——必须分开，因为 RECV 与 WRITEIMM 的完成都会按提交顺序消耗 work request。此外还把最多 4 个 work request 用 `next` 指针串成链以减少 doorbell，并开启 relaxed ordering 允许 NIC 与 GPU 显存之间乱序 PCIe 事务。

### 4. 三个生产用例：三种截然不同的通信形状（§4–§6）

- **KV cache 传输（§4）**：全局调度器选好 prefiller 与 decoder，把请求发给 decoder；decoder 先预分配 KV page 并告知 prefiller 该往哪些 page index 写。chunked prefill 期间，每层 attention output projection 之后递增一个 UVM watcher 值（CUDA Graph 兼容），TransferEngine 检测到变化就用 paged write 把该层这一 chunk 的 page 发走；最后一个 chunk 结束后再用单次 write 送 context。decoder 事先就知道要收多少次传输，因此不需要 prefiller 发完成消息，用 `expect_imm_count` 即可开解。MLA 在张量并行下会复制压缩后的 KV 条目，故 prefiller 与 decoder 的 rank 随机配对以均衡副本流量；GQA 则靠 page 级 offset/stride 选片。KV 布局把 head 放在 page 之前，以保证相邻 head 连续、写入次数少且单次够大。错误处理是生产实现里最难的部分：decoder 发起的取消必须由 prefiller 显式确认，因为只要还存在远端写覆盖的可能，这些 page 就不能复用；靠心跳检测传输层故障，超时后在 decoder 侧取消。
- **RL 权重更新（§5）**：现有框架为训练与推理 GPU 建立一个全局集合通信世界，权重先聚集到训练侧 Rank0 再广播，被 Rank0 的 NIC 卡死。这里改成每个训练 GPU 用单边 WRITE 直接写推理 GPU，吃满全集群带宽。控制器在初始化时收集参数元数据（名称、形状、dtype、DTensor 分片），算出一张静态的「哪个训练 GPU 把哪个参数发给哪个推理 GPU、按什么顺序」的传输计划并广播。执行时按 FSDP 的 MeshGroup 分组，每个参数张量拆成四个可重叠的阶段：H2D memcpy（若 offload 到 CPU）、参数准备（`full_tensor()` 反分片、投影融合、按需量化）、零拷贝 RDMA WRITE、以及经以太网 GLOO 的全局 barrier。为避免 `full_tensor()` 的临时显存把 GPU 打爆，只有在飞任务占用的临时显存低于可配置水位线时才启动新任务。
- **MoE dispatch/combine（§6）**：sender/receiver 拆成两个 kernel，由 host proxy 线程用 GDRCopy 轮询 GPU 进度并驱动 TransferEngine。为减少写次数与 buffer 占用，各 peer 先交换路由信息（每专家 token 计数），确定每人在一段连续接收 buffer 中的唯一范围；因为路由信息本身很小，其延迟靠「先投机地把少量 token 打进私有 per-source buffer」隐藏，之后剩余 token 再连续散写到共享 buffer。每个 rank 对每个跨节点 peer 最多发 2 次 WRITE（dispatch）与 1 次 WRITE（combine），combine 复用 dispatch 的路由信息与接收 buffer，故只需一次 scatter。接收 buffer 的上界为 `N · T · max(R, E/N)`（N 个 rank、每 rank T 个 token、每 token 送 R 个专家、共 E 个专家）。节点内改用 NVLink，且写顺序被显式安排：先通知 host、再在 grid barrier 之后发 NVLink 写，以免 NVLink 的 store 拖慢关键路径上的第一次 RDMA 传输。

## 关键证据

- **带宽**：在 ConnectX-7 与 AWS EFA 上都达到 400 Gbps 峰值（§7.1）。评测平台是 8×H200 节点配每 GPU 2×200 Gbps EFA，以及 8×H100 节点配每 GPU 400 Gbps ConnectX-7；端到端实验跑在基于 PyTorch 的自研推理引擎上。
- **饱和点差异**：单次 WRITE 需要至少 16 MiB 消息才能打满带宽，而 paged WRITE 在 TransferEngine 上 32 KiB、在 NIXL 上 64 KiB 即可饱和；EFA 需要更大消息，这解释了 MoE 路由场景的差距。256 KiB 单次 WRITE（MoE 路由的典型尺寸）下，TransferEngine 在 EFA 上 54 Gbps、在 ConnectX-7 上 116 Gbps；64 KiB 的 paged WRITE（KV page 典型尺寸）在两种硬件上都能打满。两者与 NIXL 的性能相当接近，TransferEngine 略快。
- **KV 传输**：Qwen3-235B、H200 TP4、每 GPU 2×200 Gbps EFA，KV page 32 kB（128 token）、chunk-prefill 最长 16384 token，开启 CUDA Graph；1024 个 32 kB page 本身打不满 RDMA 带宽，但逐层传输仍被计算完全掩盖，观测到的 TTFT 变慢主要来自推理引擎为最后一个输入 token 多做一次 decode。UvmWatcher 回调尾延迟在 Rust 下仅略高于 2–5 µs 的 PCIe 延迟。
- **RL 权重**：Kimi-K2 量级（1T 参数）从 256 张训练 GPU（BF16，FSDP/PP/EP = 16/2/8）传到 128 张推理 GPU（FP8，EP=32），单 rank 总计 1.2 s，比既有系统报告的 10–100 s 快一个数量级；DeepSeek-V3-671B 与 Qwen3-235B 的日志显示 1.2–2 s。拆分显示关键路径被 `full_tensor()` 反分片（518 ms）与跨 rank 同步（357 ms）占据，真正落在流水线重叠之外的 RDMA 传输只有 42 ms，提交 1144 个 work request 的 CPU 开销 26 ms。
- **MoE decode**：DeepSeek-V3 + MTP（草稿长度 1、接受率 80%）、EP=DP=64 端到端下，EFA 上比 pplx-kernels 高 3–6×；ConnectX-7 上所有 batch 都追平或略超 DeepEP。微基准按 DeepSeek-V3/R1 配置（7168 宽 fp8 token 加 56 个 fp32 缩放因子、combine bf16、decode batch 128、prefill chunk 4096、每 token 8 个随机专家，10000 次预热加 10000 次计时）。
- **边界与反例**：节点内 8 rank 时比 DeepEP 慢约 2 µs（交换路由信息占用了 NIC）；64 rank 时 combine 仍领先但 dispatch 落后，原因是向 56 个跨节点 peer 逐个入队的微秒级开销累积。EFA 上 decode 延迟只落后 ConnectX-7 约 30%。私有 buffer 尺寸的敏感点：节点内至少约 32 个 token、跨节点 ConnectX-7 约 24 个 token 才够隐藏路由交换，EFA 在 32 个 token 以下就开始掉性能。
- **代理开销拆解**：从应用调用到第一条 RDMA WRITE 的 CPU 开销在 p50 下低于 1.5 µs；主要成本在提交 WRITE 本身，EP64 下一轮 scatter 的提交时间在 ConnectX-7 上 p50 低于 10 µs、在 EFA 上低于 28 µs。
- **kernel 与传输的相对量级**：send/recv 两个 kernel 的执行时间加起来不到传输时间的 15%，代理在 send kernel 执行到一半时已经开始发 RDMA，shuffle 引入的空闲只有约 15 µs（§7.4.5）。

## 隐含假设与批判性分析

1. **「可移植」是用 host proxy 换来的，而这一交换的窗口正在关闭。** 论文反复说明 IBGDA 只在 ConnectX 上可用、多数云实例尚不支持 GPU 发起通信，因此用 CPU 代理线程驱动。代价在 64 rank 处已经显形：dispatch 因每个 peer 的入队开销而落后于 DeepEP。作者自己指出 GB200 NVL72 这类宽 NVLink 域会把 MoE 通信整体搬离 RDMA（§8）。换句话说，本文最有说服力的场景（EFA 上的 MoE）恰是硬件演进最快、最可能消失的场景。
2. **IMMCOUNTER 的正确性依赖一条很窄的 PCIe 路径假设。** 论证成立的前提是立即数与 payload 最终都经同一个 PCIe switch 抵达同一设备域。一旦数据跨 NUMA 节点、或 payload 落在经 NVLink 映射的 peer 显存上（§6 里节点内正是这么做的），这条「payload 先于立即数 + PCIe 写有序」的链条就不再被正文覆盖；论文对节点内 NVLink 路径另用 release-acquire 标志同步，说明作者自己也认为 IMMCOUNTER 不能直接外推到那条路径。
3. **集群同构是被写死的前提。** 「所有 peer 必须使用相同数量的每 GPU 网卡」加上「一张 ConnectX-7 等于四张 EFA 的带宽」，意味着同一集群内不同代际、不同网卡数的机器无法混跑同一份传输。对需要滚动升级、或者把 EFA 机器与 ConnectX 机器混布在同一个推理集群里的运营者，这个约束比论文标题里的「避免锁定」更硬。
4. **RL 权重的 1.2–1.3 秒主要不在网络上，因此上限不在 fabric-lib 手里。** 拆解显示关键路径是 FSDP 的 `full_tensor()` 反分片 518 ms 与 GLOO/以太网全局 barrier 357 ms，RDMA 传输只有 42 ms 落在重叠之外。这说明该用例的收益天花板由参数准备与集合同步决定；论文把这个数字作为库的卖点，但它更像是对「现有 RL 框架通信拓扑冗余」的一次否定证明。
5. **MoE kernel 是为 decode 定制的，prefill 侧自认不如 DeepEP。** 作者承认 decode 优化带来的显存开销「限制了可用模型集合」（§7.4.3 prefill 段），并且在 prefill 上 DeepEP 通过 NVLink 预聚合同节点 token 减少网络字节、combine 侧发送端部分和还能把累加精度降到 bf16，因而延迟明显更低。这构成一个明确的能力缺口：本方案在 prefill 主导的负载里不是更优解。
6. **生产部署的验证落在一个自研推理引擎上，而三个用例的故障路径只被描述、未被测量。** 端到端评测用的是基于 PyTorch 的自建引擎（§7），作者在相关工作里主张可接入 vLLM、SGLang、TensorRT-LLM、FlashInfer，但没有给出接入后的开销与回归数据。同时，§4 用了相当篇幅讲取消、心跳、超时与 page 复用约束，评测里却没有任何故障注入或稳态长跑结果——对生产系统而言，这部分的可信度只能靠代码而非实验支撑。

## 关联脉络

- [[RDMA]]：把「点对点」从集体通信库的附庸变成一等原语，并给出跨 ConnectX / EFA 的可移植实现路径，是这个概念页里少见的「抽象层」而非「机制优化」贡献。
- [[Disaggregated-Serving]]：KV cache 逐层传输 + 事先知情的非阻塞完成通知，是分片推理里 prefill/decode 解耦的通信底座；与 [[Mooncake]] 这类以 KV 池为中心的系统互补（后者连 EFA 都还不支持）。
- [[MoE]]：dispatch/combine 的 buffer 上界公式与「路由信息先交换、payload 后散写」的顺序，是 MoE 专家并行通信的一个具体工程答案。
- [[GPU-Collective-Communication]]、[[NCCL]]：本文的立论建立在「集体通信不适合动态成员与稀疏流量」之上，揭示了 LLM 推理栈里集合通信原语的边界。
- 同批次 [[FaaScale-MLSys26]] 用组播（一对多）解决模型分发，本文用点对点解决细粒度交换：两者共同说明 RDMA 原语的形状必须跟着负载形状走，而不是统一交给集合通信。
- 同批次 [[FarSkip-Collective-MLSys26]] 从算法侧削弱 MoE 训练对阻塞通信的依赖（远跳残差连接加异步重叠），与本文从原语侧降低单次通信延迟是两条可叠加的路线。
