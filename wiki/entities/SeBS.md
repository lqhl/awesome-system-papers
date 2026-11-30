---
type: entity
title: SeBS
kind: benchmark
aliases: ["SeBS", "Serverless Benchmark Suite"]
tags: [benchmark, serverless, faas, isolation, cold-start, performance-portability]
updated: 2026-11-30
---

# SeBS

**SeBS**（Serverless Benchmark Suite）是一套面向 FaaS / Serverless 平台的代表性基准测试套件，覆盖 Web 应用（如 `dynamic-html`）、多媒体处理（如 `thumbnailer`、`video-processing`、`image-recognition`）、图分析（`igraph` 系列的 `bfs`、`mst`、`pagerank`）、数据压缩与科学计算（如 `compression`、`dna-visualization`）及存储 I/O（如 `uploader`）等典型无服务器负载，原生主要基于 Python 与 Node.js 实现，底层广泛依赖 C/C++ 原生库与命令行工具（如 `igraph`、`tensorflow`、`ffmpeg`、OpenSSL、zlib、libjpeg-turbo、libcurl）。

在 USENIX ATC 2026 的 [[Serverless-Computing|Serverless]] 系统研究中，SeBS 不仅被用于端到端吞吐、内存密度与冷启动延迟评测，更被多篇论文用作**工作负载解剖工具**——独立揭示出“现代 Serverless 函数计算重心高度集中于外部原生库，而非托管业务逻辑”这一关键结构性特征。

---

## 在 ATC 2026 中的核心研究角色

结合当前 Wiki 收录的 ATC 2026 论文（[[Faastion-ATC26]]、[[Mosaic-Serverless-ATC26]]、[[PAVE-ATC26]]、[[Joseph-ATC26]]），SeBS 在系统中承担三类核心用途：

1. **揭示“重原生库、轻用户逻辑”的结构性特征**：[[Faastion-ATC26]] 与 [[Mosaic-Serverless-ATC26]] 均通过对 SeBS 的剖析发现，函数绝大多数运行时间消耗在 C/C++ 原生库或外部依赖库中；前者据此指出语言级隔离（LBI）无法跨越 FFI 边界保护原生代码，后者据此提出将轻量用户代码编译为 WebAssembly 而将性能关键库延迟绑定为本地优化原生代码。
2. **评测跨构架性能可移植性与高密度进程内隔离**：两项工作分别为适配自身原型而重写 SeBS（Java / GraalVM Native Image 或 Rust / Wasm），并在统一底层原生库的条件下对比吞吐、存储去重、尾延迟与内存开销。
3. **配合 MicroVM 快照恢复基准检验冷启动与状态复用**：[[PAVE-ATC26]] 与 [[Joseph-ATC26]] 将 SeBS 与 `FunctionBench` 等套件组合，在 [[Firecracker]] MicroVM 上剖析并评估嵌套虚拟化地址转换预构建及 RDMA 远程快照恢复的端到端延迟与并发密度。

---

## ATC 2026 论文中的剖析、改编与基准结果

| 论文 | 使用与改编方式 | 核心剖析发现与关键量化结果 | 揭示的方法论局限与系统洞察 |
|---|---|---|---|
| **[[Faastion-ATC26\|Faastion]]** | 剖析 9 个代表性负载；将原 Python/Node.js 负载重写为 **Java**（保留底层相同原生库，排除调用 CLI `ffmpeg` 的 `video-processing`）在 GraalVM Native Image 上评测，并结合 Azure Trace（200 节点 30 分钟回放）对比 [[Knative]]、Hydra 与 OpenWhisk | 9 个负载中有 **6 个**调用 C/C++ 原生库，执行时间占比达 **51.79%–99.04%**（表 1）；`dlmopen` 隔离消除 `igraph` 伪共享使暖调用吞吐提升 **3.7×**，独立 GC 使 `dna-visualization` 提升 **6.9×**，64 并发内存较 OpenWhisk 低 **47%** | 排除了通过 `fork`+`execve` 启动 `ffmpeg` 的 `video-processing`（暴露单进程 FFI 隔离不覆盖多进程 CLI 依赖）；Java 重写后托管层调用频次与 GC 行为相对原 Python/JS 存在重构偏差（§6.1） |
| **[[Mosaic-Serverless-ATC26\|Mosaic]]** | 在 AWS EC2（Intel `c7i`、AMD `c7a`、Graviton3 `c7g`）剖析负载耗时与性价比；将 **10 项代表性基准**改编至 **Rust**（用户逻辑编译为 Wasm Tile + 平台原生库 Tile）评估单机吞吐、存储与冷启动 | 外部依赖库平均占总执行时间的 **89.7%**、部署包体积的 **43.5%**（最高 **98.2%**，图 4）；跨 CPU 机型同负载性价比差异达 **50.8%–61.7%**；`thumbnailer`/`video-processing` 吞吐较 ISA-binding 提升 **20.2%–40.2%**，`compression` 懒绑定冷启动 **552 ms**（vs. eager-binding 358 ms、XaaS 14.12 s） | `bfs`/`mst`/`pagerank` 等指针追踪图计算有超 **50%** 时间在 Wasm Guest 内构造图数据，叠加 `uploader` 的 I/O 特征后在 x86 上吞吐最高反降 **27.1%**（Graviton3 `uploader` 降 **22.7%**），划定了“重库轻逻辑”收益的适用边界（§4.3、§4.5） |
| **[[PAVE-ATC26\|PAVE]]** | 与 `FunctionBench`、`Sprocket` 组合构成 **11 个 Serverless 负载**（§6.1 表 2），在嵌套虚拟化 L2 [[Firecracker]] MicroVM（1 vCPU / 1 GB）上评估 [[Snapshot-Restore\|快照恢复]] P99 延迟 | 覆盖 `compression` 等代表性负载：单 VM 恢复较 `FaaSnap-Nested` 加速 **3.30×**，64 并发下加速 **7.11×**（`compression` 提速 **8.07×**，64 并发 `PAVE-Full` 达 **113.7 ms**，较 `FaaSnap+HT` 快 **5.19×**） | 结合脏页位图证明恢复期平均 **77%** 的已记录工作集页面保持干净，为跨 VM 共享只读 `EPT02` 提供实证基础；高写脏负载则压缩共享收益（§3.3、§6.2） |
| **[[Joseph-ATC26\|Joseph]]** | 与 `FunctionBench` 共同作为 [[Firecracker]] v0.21.0 + 200 Gbps ConnectX-6 RDMA 网络下的远程 SnapStart 诊断负载（§2） | 诊断显示在网络内存文件系统上缺页处理消耗总运行时间的 **78%–93%**；64 并发下宿主介导预取的 `FaaSnap` 在 `pagerank` 与 `ffmpeg` 上执行时间分别膨胀 **4.88×** 与 **4.36×** | 揭示远程 SnapStart 瓶颈由宿主机软件栈（双拷贝与上下文切换）与高并发 CPU/I/O 争抢主导，而非 RDMA 网络带宽本身（§2.1–§2.3） |

---

## 在 OSDI 2026 论文中的角色总览

检索：136 篇 OSDI 2026 论文中有 **2 篇**引用 `[[SeBS]]`（[[Arca-OSDI26]]、[[Mimesys-OSDI26]]）。与 ATC 2026 四篇的根本差别是：**没有任何一篇用它剖析 SeBS 自身的耗时构成**，且其中一篇根本不执行 SeBS 负载。

| 论文 | 使用的负载 | 角色定位 | 关键量化证据 |
|---|---|---|---|
| [[Arca-OSDI26]] | SeBS 图像缩略图（`thumbnailer`）+ AWS c6a.metal | **跨节点数据局部性负载**：测「把计算搬到数据旁」而非「把数据搬到计算旁」 | 镜像数据在另一节点时：传统做法 **98%** 时间在传数据、**1%** 在缩放，吞吐 **9.42 req/s**；continuation-centric 下 **9%** 传输、**61%** 缩放，**557.3 req/s**（即摘要的 50–60×）；半局部场景 CCC **889.62** vs 传统 **18.21 req/s**（图 6） |
| [[Mimesys-OSDI26]] | 不直接执行 SeBS | **方法论批评对象**：「基准套件更真实但覆盖面有限，且新增类型需人工实现」（§2.1），与 SPEC/DCPerf/Fleetbench 并列 | 自身用 14 个 stressor（从 600 个候选筛出）在 6 个应用上把噪声邻居退化偏差做到平均 **8.3 个百分点**，次优（线性插值）**19.4 pp**，即 **2.6×** 更准（§7.1） |

### 1. 使用维度的迁移：从「语言/隔离」到「数据局部性」与「负载合成」

ATC 2026 的 SeBS 使用集中在两个维度：(a) **语言与隔离**（Java/GraalVM、Rust/Wasm 重写，FFI 边界与伪共享）；(b) **冷启动与快照恢复**（PAVE、Joseph）。OSDI 2026 换成了两个新维度：

- **数据局部性（[[Arca-OSDI26]]）**：`thumbnailer` 在 SeBS 里原本是「重原生库（libjpeg-turbo）」的典型样本，Arca 却用它测「镜像与计算分居两节点」——同一负载被用到第二个正交维度上，并给出本页最干净的局部性数字（传输占比 98% → 9%，吞吐 9.42 → 557.3 req/s）。这反过来印证了 ATC 2026 的结构性发现：正因为 `thumbnailer` 的时间几乎全在原生库里，「把库里做的工作搬到数据旁」才有 50–60× 的空间。
- **负载合成方法论（[[Mimesys-OSDI26]]）**：SeBS 并未被执行，而是作为「公开基准」这一类的代表被批评——「更真实但覆盖面有限，且新增类型需人工实现」。这条批评与 ATC 2026 的观察直接互证：[[Faastion-ATC26]] 与 [[Mosaic-Serverless-ATC26]] 都必须把 SeBS 负载**手工重写成 Java / Rust** 才能评测，正是「新增类型需人工实现」的成本实证。

### 2. 两届会议共同的缺口：没有兼顾到达过程与加速器的 Serverless 基准

- Arca 的评测被作者自己限定为「单机闭环 + 两节点手工编排」，SeBS 在此只提供负载体，不提供调度与到达过程（§批判 7）；ATC 2026 的做法是把 Azure Functions trace 当回放输入外挂。
- Mimesys 的 14 个 stressor 明确不含 GPU/NPU/CXL 内存/RDMA，作者承认「当前版本对现代加速器密集的负载基本无能力」；SeBS 自身也没有这类负载。
- 合起来：两届会议都没有一个 Serverless 基准能同时覆盖（a）真实到达过程、（b）加速器（NPU/GPU/CXL）、（c）数据局部性维度。SeBS 中原本最接近加速器侧的两个负载（`video-processing`、`image-recognition`）在 ATC 2026 里恰恰被排除或降级：[[Faastion-ATC26]] 因它调用 CLI `ffmpeg` 而排除 `video-processing`，[[Mosaic-Serverless-ATC26]] 在 `bfs`/`mst`/`pagerank` 上因 Wasm 内建图开销使 x86 吞吐最高反降 **27.1%**。

### 3. 批判：核心结论在 OSDI 2026 未被检验

- **证据强度低于 ATC 2026**：2 篇引用，其中 1 篇不执行负载、另 1 篇只用单一负载。本页的核心论断「重原生库、轻用户逻辑」在 OSDI 2026 **既未复现也未推翻**——属于未被检验，而不是被确认。
- **单点负载的外推风险**：Arca 只用 `thumbnailer` 一个负载就得出 50–60×，而 ATC 2026 已证明 SeBS 各负载的原生库占比从 **51.79% 到 99.04%** 差异极大；局部性收益能否外推到 `compression`、`uploader` 这类 I/O 主导负载完全未测。

---

## 跨论文共性洞察与评测使用边界

综合 ATC 2026 四篇 Serverless 论文对 SeBS 的使用方式与实证观察，可归纳出两点重要认知：

- **同一基准折射“双面”系统矛盾**：[[Faastion-ATC26]] 与 [[Mosaic-Serverless-ATC26]] 基于 SeBS 得出了高度一致的定量基线——原生/外部依赖库主导函数耗时（51.79%–99.04%，均值 89.7%）。但二者由此走向互补的架构命题：Mosaic 利用轻量级用户逻辑 + 宿主机原生优化库 Tile 换取跨 ISA 性能可移植性与存储百倍压缩，却假设宿主机加载的库可信；而 Faastion 正是针对同进程原生库越界与伪共享隐患提供软硬件协同的 FFI 沙箱隔离。
- **跨语言移植与混合套件配合的必要性**：由于 SeBS 原生以 Python/Node.js 为主，面向 GraalVM（[[Faastion-ATC26]]）或 Rust/Wasm（[[Mosaic-Serverless-ATC26]]）的新运行时通常需按语义手动移植负载，这在保留原生库行为的同时可能改变托管侧序列化、内存分配与 GC 特征；而在冷启动与状态恢复研究中（[[PAVE-ATC26]]、[[Joseph-ATC26]]），SeBS 常需与 `FunctionBench`、`Sprocket` 及生产调用轨迹（如 Azure Functions trace）搭配，以补齐纯微基准在函数规模、输入偏态与突发到达模式上的不足。

---

## 关联页面

- **相关 ATC 2026 论文**：[[Faastion-ATC26]]、[[Mosaic-Serverless-ATC26]]、[[PAVE-ATC26]]、[[Joseph-ATC26]]
- **OSDI 2026 相关论文**：[[Arca-OSDI26]]（局部性负载）、[[Mimesys-OSDI26]]（基准覆盖有限的批评）、[[Chai-Serverless-Batch-OSDI26]]（共置批处理下的 Serverless 范式）、[[Holmes-ProcessSnapshot-OSDI26]]（进程快照路线）
- **相关系统与平台**：[[Firecracker]]、[[Knative]]
- **相关概念**：[[Serverless-Computing]]、[[Snapshot-Restore]]
