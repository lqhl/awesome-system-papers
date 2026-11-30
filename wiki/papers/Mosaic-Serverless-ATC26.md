---
type: paper
title: Mosaic：通过延迟硬件绑定实现性能可移植的 Serverless 平台
full_title: "Premature Hardware Binding is the Root of all Evil! Making Serverless Performance-Portable with Lazy Hardware Binding"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857117.pdf]]"
source_md: "[[3828523.3857117.md]]"
tags: [serverless, webassembly, hardware-heterogeneity, lazy-binding, performance-portability]
updated: 2026-11-29
---

# Mosaic：通过延迟硬件绑定实现性能可移植的 Serverless 平台

> **原题**：Premature Hardware Binding is the Root of all Evil! Making Serverless Performance-Portable with Lazy Hardware Binding

## 核心问题与洞察

随着摩尔定律放缓，现代云数据中心呈现出高度的**硬件异构性**（如 x86-64 与 ARM64 跨指令集并存，Intel Sapphire Rapids、AMD Genoa、AWS Graviton 等多代微架构引入 AVX-512、AMX、SVE、片上加速器等专用扩展；AWS 实例类型在 2015–2025 年间增长 **20×**，从 52 种增至 1,057 种，§1、§2.1）。面对异构硬件，现有云平台采用的**过早绑定（eager binding）**打包范式陷入两难（§1、§2.2，图 1）：

1. **CPU-binding（如 IaaS 或指定 `target-cpu=native` 编译）**：能充分利用专用指令集扩展，在部分计算密集型负载上可提升吞吐高达 **40%**（图 2），但在平台侧导致集群资源池严重碎片化、调度受阻与利用率低下，同时将复杂的硬件选型负担转嫁给开发者。
2. **ISA-binding（传统 FaaS / CaaS 仅选择 x86-64 或 ARM64）**：保证了同构指令集内的调度灵活性，却迫使开发者采用保守的通用指令集编译而白白损失硬件加速收益，且依然无法跨 ISA（如将 x86-64 容器调度至空闲 ARM 节点）运行。
3. **现有折中方案的局限**：基于 CPUID 的运行时多路径分发（如 OpenSSL、FFmpeg）维护成本高且膨胀二进制体积；多目标打包（uber-packaging）造成存储成倍增长；部署期按目标机器重新编译（如 [[XaaS]]）则引入不可接受的冷启动延迟（§2.2、§4.4）。

通过对 AWS EC2 三类同规格实例（Intel C7i、AMD C7a、Graviton3 C7g）与 [[SeBS]] 基准套件的深入剖析，作者提炼出两项核心洞察（§2.2–§2.3）：

- **不存在放之四海而皆准的最优硬件配置（表 1、图 2–3）**：跨不同 CPU 机型，同一负载的性价比（requests per dollar）差异可达 **50.8%–61.7%**；纯性能最优配置与性价比最优配置往往并不一致，且部分负载在开启高级向量化后反而因 gather/scatter 或 AVX-512 降频而受损。因此需要允许平台在调度时保持弹性，而非静态锁死单一机型。
- **Serverless 应用在结构上天然“重库轻逻辑”（图 4）**：对 [[SeBS]] 负载的分析表明，外部依赖库平均占据函数总执行时间的 **89.7%** 与部署包体积的 **43.5%**（最高可达 **98.2%**）。用户编写的业务逻辑本身对 CPU 微架构优化并不敏感，真正需要 AVX-512、NEON 等指令优化及手写汇编加速的是通用且高度复用的计算密集型依赖库。

## 核心设计

基于上述洞察，Mosaic 将函数从传统的单一静态二进制/镜像中解耦出来，提出基于 **Tile** 抽象的**延迟硬件绑定（lazy hardware binding）**架构，在保持跨架构可移植性的同时释放底层硬件性能（§3，图 5–7）：

1. **应用拆分与延迟绑定机制（§3.1，图 5）**：
   - 将应用建模为懒加载 **Tile** 依赖图：开发者仅需提交编译为跨架构可移植 **WebAssembly（Wasm）** 的**用户代码 Tile**，以及描述所调用库与函数的 JSON 清单（**Tile Dependencies**）。
   - 平台拥有全局硬件可观测性，由平台维护 **Tile Registry**，为集群中每种机器类型与微架构预先编译并优化常用性能关键库（如 FFmpeg、ONNX 等）作为原生共享**库 Tile**（亦支持开发者上传自定义库 Tile）。
   - 应用真正被调度到某台节点后，由节点上的 Mosaic 运行时在 `/init` 阶段按目标机器硬件拉取对应的原生优化库 Tile，并将其以 **host functions** 形式动态注入 Wasm 引擎（底层基于 Rust、[[Wasmtime]] 与 [[WASI]] 实现，§3.3）。后续 `/run` 调用可复用已初始化的 Wasm 引擎，仅每次重建边界检查的线性 **Wasm Memory** 以清空残留状态并避免内存碎片（§3.1.1）。
2. **零拷贝 FFI Trampoline 跨界机制（§3.1.2，图 6）**：
   - 解决 Wasm 宿主函数原生仅支持 32/64 位整数与浮点数原语（C1）、以及动态加载共享库缺乏编译期类型检查（C2）两大难题。
   - 每个库 Tile 对外暴露单一的 FFI 分发入口（**trampoline facade**），接收目标函数标识与参数数组。用户代码调用库函数时，仅将位于线性 Wasm Memory 中的对象（如字符串、数组、图像缓冲区）指针与长度作为整数传入；trampoline 从 Wasm Memory 原地重建高层数据结构指针并直调原生库，避免跨边界深拷贝与序列化开销（图 6）。
   - 对于包含复杂 `struct` 参数的接口，作者指出目前仍需轻量序列化/适配胶水代码（基准适配的 14 个库函数中 9 个需手工转换，平均仅 24 行代码，其余可自动生成指针重建逻辑，§3.3）。
3. **软偏好驱动的异构全局调度平台（§3.2，图 7）**：
   - 平台由 **Global Scheduler**、各节点 **Node Manager**（管理本地运行时生命周期，并将实例隔离在容器或 [[Firecracker]] microVM 中保障多租户安全）与 **Tile Registry** 构成。
   - 开发者可附带一个有序的偏好机器类型列表作为**软调度提示（soft scheduling hints）**。当首选机型资源饱和时，调度器不再强制排队，而是顺延回退至列表中次优可用节点（甚至跨 ISA 调度），由目标节点加载本地优化的库 Tile；若未指定偏好，调度器默认以最大化集群全局利用率为目标。同时，通用库 Tile 在跨应用间天然实现平台级存储去重。

## 关键证据

作者将 [[SeBS]] 10 项代表性基准改编至 Rust，在 AWS EC2（`c7i.4xlarge` Intel Xeon、`c7a.4xlarge` AMD EPYC、`c7g.4xlarge` Graviton3，均为 16 vCPU / 32 GB DDR5）以及本地 Xeon Gold 6530 节点上，与 CPU-binding、ISA-binding、[[XaaS]] 和 uber-packaging 进行对比评估（§4）：

- **真实 Trace 下的调度尾延迟与利用率（§4.2，图 8，表 2）**：
  - 回放 Azure Functions 公开 trace 第 2 天第 15 小时（1 小时共 **42,376,709** 次调用、**23,598** 个函数），按 Cloudspecs 比例构建 100 节点异构虚拟集群（53% C7i、17% C7a、30% C7g）。
  - 在 **Cost Preference** 场景（4 项负载偏好仅占 30% 的 ARM C7g）下，CPU-binding 与 ISA-binding 因集群分区迅速耗尽 ARM 资源而出现严重排队，P90 调度延迟达 **286–433 s**；Mosaic 保持亚毫秒级调度延迟，P90 端到端延迟较 CPU-binding 和 ISA-binding 分别降低 **399×** 和 **604×**（图 8）。
  - 在 **Performance Preference** 场景（Intel 与 AMD 各偏好 5 项，17% AMD 成为瓶颈）下，CPU-binding P90 调度延迟达 **404 s**，Mosaic 端到端 P90 延迟较 CPU-binding 降低 **595×**，并凭借原生库 CPU 优化比同为亚毫秒级调度的 ISA-binding 快 **1.4×**。
  - 跨机型回退使总执行成本相对理想 CPU-binding 上浮 **1.16×**（Cost Preference）与 **1.36×**（Perf Preference，同期 ISA-binding 为 1.67×，表 2），但避免了漫长排队导致的 SLA 违约。
- **单机计算吞吐与可移植性开销（§4.3，图 9；§4.5，图 11）**：
  - 在 1 CPU / 2 GB 内存 Docker 容器中测试，Mosaic 对计算密集型负载达到与 CPU-binding 持平的吞吐：在 Intel/AMD 上 `thumbnailer` 与 `video-processing`（调用含手写 SIMD 汇编的 FFmpeg）较 ISA-binding 提升 **20.2%–38.8%**（CPU-binding 为 28.9%–38%）；在 Graviton3 上 `video-processing` 提升 **40.2%**（CPU-binding 为 41.5%）。
  - 运行时执行剖析表明，Wasm Memory 初始化与 trampoline 跨界开销在绝大多数负载中几乎可忽略不计（图 11）。但对于指针追踪为主的图计算（`bfs`、`mst`、`pagerank` 有超过 50% 时间直接在 Wasm Guest 中构造图数据）以及 I/O 密集型 `uploader`，由于缺乏向量化收益且叠加 Wasm/FFI 边界及 x86 AVX-512 降频与 gather/scatter 开销，吞吐相比 ISA-binding 在 x86 上最高下降 **27.1%**、在 Graviton3 上 `uploader` 下降 **22.7%**。
- **存储去重与冷启动代价（§4.4，图 10）**：
  - 对 1 小时 trace 中 23,598 个函数统计总二进制存储空间：uber-packaging 需 **893.7 GB**，ISA-binding 需 **658.9 GB**（通用 FFmpeg 平均 67.01 MB），XaaS 需 **567.1 GB**（需随函数存放依赖源码），CPU-binding 需 **309.8 GB**（定制 FFmpeg 平均 21.38 MB）；Mosaic 通过共享平台库 Tile 与紧凑 Wasm 用户代码（平均仅 **92.69 KB**），将总存储压至 **2.2 GB**，**缩减超过两个数量级**（图 10a）。
  - 在 `compression` 基准冷启动测试中（图 10b），eager-binding 平均耗时 **358 ms**，XaaS 因部署期编译高达 **14.12 s**，Mosaic 懒加载平均耗时 **552 ms**（引入 **约 194 ms** 一次性绑定开销）。

## 隐含假设与批判性分析

- **对“轻用户代码 + 标准库边界”的假设依赖**：Mosaic 的性能收益前提是 80%–90% 以上的计算位于可被平台预先打包的原生库中，且跨界数据以基础类型和线性缓冲区为主。当应用逻辑本身包含大量数据构造或非库计算（如 `bfs`/`mst`/`pagerank` 超半数耗时在 Wasm 侧），或需频繁传递复杂嵌套 `struct` 时，Wasm 沙箱执行损耗与 FFI 适配成本会显著放大（§3.3、§4.3、§4.5）。此外，Python/Java 等托管语言生态的集成在文中仅停留在设计展望阶段（§3.3）。
- **宿主侧原生库的多租户与同进程安全边界**：Mosaic 依赖容器或 microVM 实现租户间强隔离，但在单个运行时实例内部，动态注入的原生库以 host code 身份直接运行在 Wasm 沙箱之外并可访问线性 Wasm Memory（§3.1.2、§3.2）。一旦允许开发者上传自定义库 Tile（§3.1、§3.3），原生库中的内存安全漏洞仍可能危及宿主运行时进程及跨调用复用的引擎状态；这一结构性隐患与同届专注进程内原生库隔离的 [[Faastion-ATC26]] 形成直接互补。
- **194 ms 冷启动增量与在线画像机制留白**：相比 eager-binding 的 358 ms，Mosaic 552 ms 的冷启动（多出约 194 ms，§4.4）在极短毫秒级高频冷启动场景下仍不可忽视，并发拉取 Tile、本地库缓存预热及 Wasm 引擎加速初始化等关键工程优化尚未实现。同时，调度器依赖的各机型性能/性价比软偏好列表（表 1）在真实生产中如何自动探测、收敛并结合预算约束（§4.2.4）进行 SLA–成本联合调度，仍有待系统化机制补全。

## 关联脉络

- **核心技术与机制**：[[Serverless-Computing]]、[[WebAssembly]]、[[Lazy-Binding]]、[[Hardware-Heterogeneity]]、[[Performance-Portability]]。
- **对比与支撑生态**：[[XaaS]]（部署期源码/IR 编译容器）、[[SeBS]]（Serverless 基准套件）、[[OpenWhisk]]、[[Wasmtime]]、[[WASI]]、[[Firecracker]]。
- **同届与相关 Serverless 系统**：[[Faastion-ATC26]]（同样基于 [[SeBS]] 揭示原生库主导 Serverless 执行时间，但专注解决原生库越界与宿主/跨调用隔离问题）、[[HybridFaaS-ATC26]]（面向异构 GPU Serverless 的并行策略混合自动扩缩容）。
