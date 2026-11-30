---
type: paper
title: Faastion：面向高密度 Serverless 平台的弹性可扩展原生库隔离
full_title: "Faastion: Elastic and Scalable Native Library Isolation for High-Density Serverless Platforms"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857019.pdf]]"
source_md: "[[3828523.3857019.md]]"
tags: [serverless, isolation, pku, mpk, native-library, lbi]
updated: 2026-11-29
---

# Faastion：面向高密度 Serverless 平台的弹性可扩展原生库隔离

> **原题**：Faastion: Elastic and Scalable Native Library Isolation for High-Density Serverless Platforms

## 核心问题与洞察

高密度 Serverless 平台为降低冷启动与内存开销，普遍在同一进程内共置（co-locate）多个并发函数调用，依赖基于语言的隔离（[[Language-Based-Isolation|LBI]]，如 V8 isolate、GraalVM Native Image isolate）保证托管代码间的内存安全。然而，论文通过对 [[SeBS]] benchmark 的分析（表 1）指出，9 个代表性负载中有 6 个会调用 C/C++ 等非托管原生库（native libraries，执行时间占比 51.79% 至 99.04%），而托管语言运行时与编译器的内存安全保证无法跨越 FFI 边界延伸至原生代码。

论文将进程内共置的风险归纳为两类隔离缺失（§1–§2，图 1、图 2）：
1. **纵向数据隔离（Vertical Data Isolation, VDI）缺失**：包括托管-托管干扰（R1，如共享堆导致的 GC 停顿放大）和原生-原生干扰（R3 跨原生库越权访问，R4 同一原生库在 Linux 动态链接器下每进程仅加载一次导致全局状态共享与伪共享）。例如 `igraph` 中的全局随机数状态引发严重 cache-line false sharing，`tensorflow` 每进程只能初始化一次从而阻断并发。
2. **横向数据隔离（Horizontal Data Isolation, HDI）缺失**：原生库中的内存破坏漏洞（如 OpenSSL Heartbleed、zlib/igraph/libjpeg-turbo/libcurl 的堆溢出或越界访存）可直接读写同一地址空间内托管运行时及其他租户函数的数据（R2）。

现有方案均存在明显短板（图 2）：[[Knative]] 无进程内隔离，[[Hydra]] 仅提供托管代码 LBI 隔离，[[OpenWhisk]] 靠独立进程满足 VDI 却仍缺乏 HDI 且冷启动与内存开销高，[[Faasm]] 等 WebAssembly 方案限制原生库兼容性与性能，而单纯依赖硬件内存保护键（[[PKU-MPK]]，如 [[AlloyStack]]、[[Pegasus]]）受限于硬件保护域数量（Intel/AMD MPK 为 16 个、ARM POE 为 8 个），若按调用生命周期静态独占域，单进程最多并发约 15 个沙箱，无法支撑数百并发的高密度部署。

**核心洞察**：函数在托管代码执行期间已受 LBI 保护，无需占用硬件保护域；**仅在控制流真正跨越 FFI 进入原生库执行时才按需动态分配并多路复用 PKU 域**，返回托管代码即释放该域（图 3、图 4）。当高并发原生负载耗尽单进程 PKU 域时，再通过基于 CoW 的子进程回退机制弹性扩容。

## 核心设计

Faastion 提出**软硬件协同隔离（Hardware-Software Based Isolation）**运行时，基于 GraalVM Native Image isolates（Java 17 / GraalVM 23）构建，整体工作流如下（§4–§5）：

### 1. 自动 FFI 拦截与安全调用门（§4.1, §4.3, 图 5–6）
- 部署阶段无需修改应用或原生库源码，Faastion 使用 `Javassist` 进行静态字节码分析，识别带 `native` 修饰符的方法调用并将其重写为安全调用门（call gate，如 `foo_callgate`）。
- 调用门动态申请 PKU 域，将参数序列化至托管线程与工作线程共享的通信区域（arena），随后通知绑定在目标 PKU 域的工作线程通过包装函数（`native_foo_wrapper`）调用原生库；若原生库需回调托管对象，必须经过包装后的运行时 FFI（如 JNI）接口并进行数据清洗。

### 2. 工作线程隔离与多实例原生库沙箱（§4.2, §5）
- **独立工作线程（Worker Threads）**：由于托管线程（PKU domain 0）的栈和 TLS 位于默认域，直接切换域会导致 TLS/栈访问违例或向恶意原生代码暴露托管栈帧。Faastion 让每个非信任 PKU 域绑定专用工作线程（拥有独立栈与 TLS），调用门在 `wrpkru` 后校验 `PKRU` 寄存器预期值以防 PKU 绕过攻击。
- **命名空间与堆隔离**：使用 `dlmopen` 将同一原生库加载到独立的 link-map 命名空间中，赋予各自独立全局符号地址（消除 R4 的 false sharing 与单实例限制，如 `igraph` 和 `tensorflow`）；同时通过自定义 `dlmalloc` 划分各沙箱原生堆，并为 `__tls_get_addr`、`__cxa_thread_atexit_impl`、`dlsym`、`getenv` 等涉及 `libc` 隐式全局 ABI 状态的符号生成包装器，将动态链接器与 vDSO 映射至只读共享域。
- **系统调用与指令安全**：部署前扫描原生库二进制以禁止不安全 `wrpkru`/`xrstor` gadget；运行时沿用 [[Jenny]] 的 `seccomp` 策略拦截 `mmap`、`mprotect`/`pkey_mprotect`、`mremap`、`munmap`、`madvise`、`pkey_alloc`/`pkey_free`、`fork`、`clone` 及信号相关系统调用，强制 W⊕X、禁用共享内存与 core dump/procfs，并拦截信号投递防止内核重置 PKU 状态。

### 3. PKU 域调度与子进程回退（§4.4, 图 7）
- **本地性与零迁移复用**：调用原生代码时按三层优先级分配域：（1）复用同一沙箱上次使用且仍保留缓存状态的 PKU 域（减少页权限/数据迁移）；（2）分配无残留缓存数据的空闲域；（3）随机挑选可用域。LBI 沙箱内存始终位于 domain 0，无需在每次原生调用时整堆迁移页保护键。
- **基于等待时间估算的子进程回退**：若所有 PKU 域均被占用，请求排队等待；为避免原生密集型高并发下的长尾延迟，运行时持续统计原生调用累计排队等待时间。当估算等待时间低于阈值时留在当前进程 LBI 沙箱执行，超出阈值则派生类似 [[SOCK]] zygote 的 CoW 子进程（自带一组新的 PKU 域）分流后续调用（图 7）。

## 关键证据

实验在 64 核 Intel Xeon Gold 6530（2.1 GHz，关闭 HT 与 Turbo Boost）、128 GB DDR5、Linux 6.12 平台上运行 Java 改写的 [[SeBS]] 负载与真实生产 trace（§6）：

| 对比维度 | 基线系统 | 关键量化结果 | 原因归因与出处 |
|---|---|---|---|
| 暖调用吞吐（原生伪共享负载） | [[Knative]] / [[Hydra]] | `igraph` 系列（`bfs`/`mst`/`pagerank`）平均提升 **3.7×** | `dlmopen` 隔离全局随机数状态，消除 false sharing（§6.2, 图 8） |
| 暖调用吞吐（托管 GC 负载） | [[Knative]] | `dna-visualization` 提升 **6.9×**，`dynamic-html` 提升 **2.9×** | 每 isolate 独立 GC，避免全局共享堆停顿（§6.2, 图 8） |
| 暖调用吞吐（无干扰原生负载） | 最优不隔离基线 | `thumbnailer`、`image-recognition` 降低约 **24%** | 系统调用与 `libc` 包装拦截开销，但支持同进程并发 `tensorflow`（§6.2, 图 8） |
| 内存占用（64 并发、6.4 万请求） | [[OpenWhisk]] / [[Hydra]] | 比 OpenWhisk 平均低 **47%**（`igraph` 省 **2.7×**）；`igraph` 下比 Hydra 高至 **2.3×** | 进程内共置共享运行时；高争用触发子进程带来适度增幅（§6.3, 图 9） |
| Azure Trace 尾延迟与冷启动 | [[OpenWhisk]] | 99 分位端到端延迟降低 **6.9×**；99 分位每函数冷启动减少 **1.38×**（38%） | 200 节点 30 分钟回放（17,154 次调用、1,328 个函数），进程内共置消除并发冷启动（§6.4, 图 10） |
| PKU 多路复用消融 | HFI-only 静态分配 | 整体平均吞吐提升 **27.1%**（`pagerank` +35.4%、`compression` +15%、`dynamic-html` +59.2%） | 非原生阶段释放域资源；纯托管函数完全不占 PKU 域（§1, §6.5, 图 11） |
| 子进程回退消融 | Faastion（无子进程） | 128 并发下 `pagerank` 吞吐提升至 **70%**（动态使用约 50 个域 vs 单进程 14 个可用域） | 避免 32 并发以上原生密集型负载在 PKU 队列空转等待（§6.5, 图 11） |

## 隐含假设与批判性分析

- **信任边界与语言迁移代价**：威胁模型假定硬件、内核、语言运行时及编译器完全可信，且未防御侧信道攻击（§3）。虽然作者讨论了向 V8、CPython、Wasmtime 扩展的可行性（§5），但目前原型仅实现于 JVM / GraalVM Native Image；对于依赖 `Python.h` 宏或 `static inline` 函数紧耦合调用解释器的 Python C 扩展，必须修改头文件并重编译原生库，无法完全“零改动”接入。
- **评估负载的重构偏差**：为适配 GraalVM 原型，原属于 Python/Node.js 的 SeBS 负载被重写为 Java 版本（§6.1），虽然底层保留了相同原生库，但托管层调用频率、对象序列化与 GC 行为可能与原生 Python/JS 负载存在差异；此外被排除的 `video-processing`（`fork`+`execve` 启动 `ffmpeg`）恰说明多进程 CLI 型原生依赖不在该模型覆盖范围内。
- **跨沙箱并发性能与资源折中**：`thumbnailer` 与 `image-recognition` 约 24% 的吞吐折损表明，频繁跨越 FFI 边界或高频系统调用/分配场景下，调用门切换（含线程通知与 `seccomp` 拦截）与 `libc` 包装仍有不可忽视的成本；而在高原生争用负载（如 `igraph`）下退化为子进程，会使内存占用相对纯 LBI 的 Hydra 反弹至 2.3×。

## 关联脉络

- **同源隔离体系**：与 [[Hydra]] 共享同一研究团队基于 GraalVM Native Image isolates 的 LBI 基础设施，Faastion 补齐了 Hydra 缺失的原生库 VDI 与 HDI 隔离短板。
- **硬件 PKU 沙箱谱系**：继承了 [[ERIM]] 与 [[Jenny]] 的 `wrpkru` 扫描及 `seccomp` 系统调用过滤安全模型，针对 [[Faastlane]]、[[AlloyStack]]、[[Pegasus]] 等 HFI-only 方案受限 15 域的瓶颈，给出了不同于 [[Libmpk]]（软件虚拟化换键）和 [[EPK]]（EPT 扩展）的 LBI+PKU 时分复用与 [[SOCK]] 风格子进程弹性路径。
- **关联概念与基准**：[[Serverless-Isolation]]、[[Language-Based-Isolation]]、[[PKU-MPK]]、[[FFI-Sandboxing]]、[[SeBS]]。
