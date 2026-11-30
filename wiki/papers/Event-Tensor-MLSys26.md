---
type: paper
title: Event Tensor：动态 Megakernel 编译
full_title: "Event Tensor: A Unified Abstraction for Compiling Dynamic Megakernel"
venue: MLSys
year: 2026
source_pdf: "[[07e1cd7dca89a1678042477183b7ac3f.pdf]]"
source_md: "[[07e1cd7dca89a1678042477183b7ac3f.md]]"
tags: [megakernel, persistent-kernel, gpu-scheduling, ml-compiler, dynamic-shapes, mixture-of-experts]
updated: 2026-11-30
---

# Event Tensor：动态 Megakernel 编译

> **原题**：Event Tensor: A Unified Abstraction for Compiling Dynamic Megakernel

## 核心问题与洞察

常规 GPU 调度模型有两处结构性开销（§1，图 1）：一是 **kernel 启动**，宿主 CPU 顺序发射，LLM 单次自回归解码可能包含数百到数千个细粒度算子，而每次启动约 5–10 µs，最快的 kernel 只需 2 µs，启动开销直接占主导；二是 **kernel 边界强加的隐式同步**，后一个 kernel 往往只依赖前一个的部分结果，本可重叠或流水化，边界却把这种细粒度并行挡住。

已有的三条缓解路径都不彻底：CUDA Graphs 靠捕获重放削减启动开销，但保留 kernel 边界，暴露不出 kernel 间并行；`torch.compile` 一类的垂直/水平融合仍以 kernel 为单位；megakernel 把多个算子融进一个持久 kernel、按 tile 粒度的 task graph 用轻量信令协调，方向是对的，但落地有两类难题：

- **动态性**：continuous batching 带来变长输入，在单个 megakernel 里支持动态形状通常要为每种形状重新生成或重新编译 kernel，启动延迟不可接受，形状空间一大就直接不可行；MoE 的专家路由还引入**数据相关控制流**，需要运行时才知道谁依赖谁。作者顺带指出这不是 megakernel 独有的问题——生产 LLM 服务里反复重捕获 CUDA Graph 本身就是痛点。
- **可编程性**：手写 megakernel 要求开发者自己推理海量细粒度依赖，易错且难维护；而且静态调度（启动前给每个 SM 预分配任务队列）与动态调度（GPU 上的调度器在运行时派发就绪任务）各有适用场景，理想情况是能自由选择或组合，而不必重写整个 kernel。

**关键洞察**：把并行系统里惯用的 **event（SM 粒度上「一组任务已完成」）提升为编译器 IR 中的一等张量**。因为 megakernel 把算子切成大量 tile 任务，这些同步事件天然构成多维结构，和 data tensor 同构；一旦写成 Event Tensor，就能直接复用编译器已有的**符号形状**支持，用一个张量紧凑表示成千上万个事件（对比之下，传统 task graph 要把每个事件和边都物化成节点）。数据相关的动态性则用**索引表达式**表达：把任务坐标映射到事件坐标（§1，§2.2）。

这一步同时解决了两件事：符号维度让同一份产物覆盖多形状，实现真正的 AOT 而非 JIT；索引表达式让「哪个任务通知哪个事件」「一个事件触发多少个消费者」变成运行时数据可以决定的事。

## 核心设计

### 1. 语言构造（§2.1，图 3）

三种构造：

- **device function**：定义一个并行启动的任务网格，每个多维坐标对应一个在某个 SM 上执行的 tile 任务，任务内部可以带 warp specialization、tensor core 调用等专用逻辑。
- **Event Tensor**：多维事件数组，每个元素带一个初始 wait count（它依赖多少个任务），支持 `E[i].notify()`（标记完成）与 `E[i].wait()`（阻塞直到触发）；动态调度下事件还能直接触发下游任务。
- **graph function**：由 `call_device` 组成的计算图，与常规计算图的区别是它同时含 data tensor 与 Event Tensor；每次启动可以标注显式的输入/输出依赖，以及追踪细粒度任务关系的坐标映射。

写法上等价于把 task graph 写成「producer task → event → consumer task」的紧凑形式：用 lambda 表达事件与任务的关系，依赖注解隐式映射成生产者任务末尾的 notify 与消费者任务开头的 wait；也允许 device function 显式接收 Event Tensor 参数、在任务内部手动 notify/wait，以覆盖更高级的用法。

### 2. 两类动态性的表达（§2.3、§2.4，图 4、图 5）

- **形状动态**：Event Tensor 的维度可以是符号变量（batch size、序列长度）。带符号形状的 Event Tensor 图是一个**模板**，运行时用具体形状值实例化——batch 1 得到 1×2 的依赖图，batch 2 得到 2×2，无需重编译或重复 graph capture。
- **数据相关动态**：以 MoE 为例，两条机制。**数据相关事件更新**：每个专家的 event 计数器初始化为路由到它的 token 数，这个初始化在运行时与 topk 的计算一同完成，因此「哪个 grouping tile 更新哪个 event」由 topk 决定。**数据相关任务触发**：每个专家需要多少 GroupGEMM tile 由 `exp indptr`（每专家 GroupGEMM tile 数的前缀和）给出，专家 i 激活区间 `(exp indptr[i], exp_indptr[i+1])` 内的 tile。
  作者特别澄清依赖链仍严格前馈：Attention Output → TopK → Token Grouping → GroupGEMM，TopK 只依赖前一步的静态依赖，数据相关机制只作用于后段。

### 3. 静态调度变换（§3.1，算法 1，图 6、图 7）

三步：宿主侧构造每 SM 的执行队列；生成持久主循环让每个 SM 不重启动地连续取任务；把 Event Tensor 依赖下降成显式 `notify()`/`wait()`。以 TP 的 GEMM + Reduce-Scatter 为例，每个 RS tile 依赖两个 MM tile，因此初始计数为 2；SM0 的 MM0 完成把计数减到 1，紧随其后静态排定的 RS 任务进入 spin-wait，期间 SM1 继续算 MM0，直到第二个完成把计数归零才放行。

静态调度对动态性的处理是**保守的**：形状上采样一组代表形状，未见形状复用下一个更大采样值的执行队列；数据相关上按最坏情况重写，把相关 notify/wait 退化为 `E[0].notify()` / `E[0].wait()`，也就是一道全局屏障。队列构造用轮转（round-robin）策略。

### 4. 动态调度变换与最小运行时（§3.2、§3.3，图 8、图 9、图 10）

动态调度用一个 GPU 上的轻量调度器：事件被触发（所有依赖任务完成）后原子地把关联的消费者任务推入调度器，任意空闲 SM 原子地弹出一个就绪任务执行。实现是**全局内存里的集中式队列**，作者明确说是为简单起见，并承认大规模下可能有争用。由于 tile 执行序在运行时才定，形状值与运行期数值都已被解析，两类动态性天然被支持。

**下降**：每个 Event Tensor 下降成一个整型张量（复用既有张量结构，不引入专用运行时数据结构），`notify()` 用硬件原子减法实现、`wait()` 自旋等待计数归零。运行时状态只剩这些整型张量和调度器队列——对比传统 task graph 要把整张图物化在内存里并由通用执行器遍历（图 10）。

### 5. 编译流（§3.4）

入口是已切成 CTA 级 tile 的计算图，device function 用基于 TVM 的 DSL 写（作者强调 Event Tensor 抽象与 DSL 无关，可接入 Triton、CuteDSL 等）。经图级优化（含内存规划）与 tile 级优化后，走静态或动态调度 pass，产出 persistent-kernel 风格的 GPU 代码；随后一个预取 pass 依据用户注解为 tile 算子生成权重预取函数，使每个 tile 在输入激活到达前就开始取权重；静态调度下最后再把每 SM 的任务序物化成执行队列。

## 关键证据

测试床为 8×B200（NVLink）、Ubuntu 24.04、PyTorch 2.8.0、CUDA 13.0、驱动 580.82.07（§4）。作者自陈的定位是：现有 megakernel 框架只面向单 batch 推理，因此在动态形状或数据相关负载下无法公平比较，故未纳入对照。

1. **计算-通信融合（§4.1，图 11、图 12）**：TP size 固定为 8、token 数 8192，对 GEMM + Reduce-Scatter 与 All-Gather + GEMM 两种基本融合 kernel，相对 `cuBLAS`+`NCCL` 的顺序基线（无融合）最高 **1.40×**。Reduce-Scatter 用 multimem PTX 实现、走动态调度；All-Gather 用 copy engine 的 ring 算法、走静态调度。相比之下 TP-Async 的粗粒度切分要么 chunk 太小喂不饱 SM、要么太大藏不住通信延迟，Triton-Distributed 对 B200 的实验性支持也拖了后腿，以至于无融合基线有时都能与之持平——这条反证说明高效融合本身很难。
2. **MoE 层（§4.2，图 13）**：Qwen3-30B-A3B、128 专家、top-k 8，动态调度下相对最好的基线（Triton 3.4.0 与 FlashInfer 0.2.14.post1）在 **1024 token 时最高 1.23×**。作者归因于两点：数据相关 Event Tensor 打破了基线的全局同步屏障，让 MoE 的两级 GroupGEMM 形成细粒度流水并缓解 wave quantization；以及片上动态调度器对不规则路由做了负载均衡。
3. **端到端解码（§4.3，图 14）**：合成数据、prefill 512、输出 100 token、batch 1–128，指标 TPOT。Qwen3-30B-A3B 在 batch 1 时相对 vLLM **1.48×**、相对 SGLang **1.20×**；Qwen3-32B 相对 vLLM 最高 **1.15×**（batch 1）、相对 SGLang 最高 **1.09×**（batch 64）。
4. **多卡场景是弱点（图 14 右）**：Qwen3-32B 做 4 路 TP 时，ETC 与 vLLM 相比只有 **0.99×–1.06×**，且 ETC 与 vLLM 的延迟都高于 SGLang，原因是 SGLang 高度优化的 CPU 调度器带来的分布式运行时开销更低。作者把偶发的落后归为工程因素（编译器生成的 GEMM tile 在某些配置下不如 `cuBLAS` 调得细、服务引擎 CPU 侧开销偏高），而非抽象本身的限制。
5. **预热开销（§4.4，表 1）**：Qwen3-32B，vLLM 需 **123 s**、SGLang 需 **583 s** 预热，ETC 仅 **35 s**。机理是基线必须在运行时捕获大量静态 CUDA Graph 覆盖不同形状（vLLM 为 67 个），而 ETC 离线编译**一个形状通用的持久 megakernel**（Qwen3-32B 编译耗时 107 s），运行时只需加载。
6. **静态 vs 动态（§4.5，表 2、表 3）**：对照对象是「同一个 kernel，但不同算子阶段之间只用一个全局 event 做屏障」的未融合 megakernel，因此这些数字纯由细粒度依赖带来的 kernel 间并行产生。MoE 上动态调度除单 batch 外全面优于静态，batch 1024 时比静态高 **4.0%**、比未融合基线高 **8.1%**；而规则密集的 dense transformer（TP=4）上静态调度明显更优，相对未融合版本稳定有 **6–8%** 提升，动态调度在分布式下因往远端队列推任务开销变大而显著变差。

## 隐含假设与批判性分析

1. **「统一支持两类动态性」在静态调度路径上其实是退化为全局屏障。** §3.1 明确写了静态调度处理数据相关动态性的办法是把 notify/wait 保守重写成 `E[0].notify()`/`E[0].wait()`，也就是回到它想取代的顺序语义。因此「统一抽象」的收益是不对称的：只有动态调度真正兑现数据相关并行，而 §4.5 自己的消融显示动态相对静态在 MoE 上只多 **4.0%**。形状动态的处理同样是采样 + 复用下一个更大形状的队列，对未见形状可能给出偏大的调度，论文没有量化这一惩罚。

2. **动态调度的集中式队列把适用规模写死了。** 实现是全局内存里一个所有 SM 共享的队列，作者自己承认大规模下可能争用；§4.5 又记录动态调度在分布式场景下「往远端任务队列推任务」的开销变得很大，这正是 dense TP=4 上必须改用静态调度的原因。两条合起来意味着动态调度基本只在**单卡、MoE 层这个局部**成立——而 MoE 层恰恰是任务最不均匀的地方。至于任务数（几十万事件级）与设备数增长时队列何时成为瓶颈，论文没有给出扩展性曲线。

3. **多卡服务的端到端收益基本消失，而作者把原因归给工程细节。** TP=4 的 Qwen3-32B 上 ETC 对 vLLM 只有 0.99×–1.06×，对 SGLang 全程落后。作者的归因是「GEMM tile 不如 `cuBLAS`、服务引擎 CPU 开销高」，属于可修的工程问题；但也存在另一种解释——低 batch 多卡场景的主导成本是通信启动与 CPU 侧调度，megakernel 削掉的 kernel launch 与边界同步在这条路径上占比本来就小。论文用同一段文字排除了后一种解释，却没有做对照实验（例如把 ETC 的 GEMM 换成 `cuBLAS` 的 tile 配置后重测）。

4. **预热优势部分来自基线选择的形状覆盖策略。** 35 s 对 123 s / 583 s 的前提是基线需要捕获 67 个静态 CUDA Graph 才能覆盖形状区间；如果基线改用更少的图或别的动态形状方案，差距会收窄。同时 107 s 的离线编译并不是消失了——它被移出关键路径，但在模型或 kernel 变更时会重新付出一次。真正可迁移的结论是「形状通用性把重复代价变成一次性代价」，而不是「预热快 3.5×」这个比值本身。

5. **所有加速比都建立在「算子实现相同、只改依赖粒度」这一对照设定上。** §4.5 说得清楚：未融合基线用的是**同一份算子代码**，所以表 2、表 3 的收益纯粹来自 kernel 间并行。这是个严谨的消融，但也意味着对外报告的 1.40×、1.23×、1.48× 里混合了两部分：依赖抽象带来的并行收益，以及 ETC 自己生成的 tile 实现相对 `cuBLAS`/Triton 的差距（作者承认某些配置下不如 `cuBLAS`）。论文没有把这两部分拆开，读者无法判断抽象本身的贡献上限。

6. **表达力的前提是「依赖链严格前馈」被明确写下。** §2.4 特意声明整体依赖链保持前馈：Attention Output → TopK → Token Grouping → GroupGEMM。这个假设排除了带环或迭代的图结构——投机解码的验证-回退、beam search 的跨步依赖、以及需要反复迭代的循环结构都不在这套事件语义的舒适区内。抽象号称「unified」，但它的统一性是在前馈 DAG 之内成立的。

## 关联脉络

- **对 [[CUDA-Graph]] 的能力补齐**：概念页里 CUDA Graph 解决的是启动开销，代价是静态性；Event Tensor 用符号形状 + 索引表达式把「覆盖多形状」这件事从运行时重捕获变成编译期一次生成，是同一问题上「保留削减启动开销、放弃静态性代价」的路线。
- **对 [[Kernel-Scheduling]] 的粒度讨论**：本文把调度对象下推到 tile 任务，并显式对比静态（宿主预排、spin-wait）与动态（GPU 上 push/pop）两种调度，给出了清晰的分界——任务不均匀时动态赢、任务规则且分布式时静态赢，这条经验对任何做细粒度调度的系统都直接可用。
- **对 [[GPU-Collective-Communication]] 的融合实例**：GEMM + Reduce-Scatter / All-Gather + GEMM 是 TP 的两个基本融合形态，本文用同一个抽象分别选了动态与静态调度，说明「选择哪种调度」本身取决于集合通信算法的可预测性（multimem vs ring）。
- **对 [[MoE]] 的编译侧解法**：MoE 的数据相关路由一直是「必须运行时才知道依赖」的典型，本文的 topk / `exp indptr` 双机制给出了一个纯编译期可表达的方案，与概念页里调度侧、容量侧的 MoE 优化构成互补。
- **与 [[DynaFlow-MLSys26]] 的正面对照**：同批次 [[DynaFlow-MLSys26]] 把算子调度做成运行时可编程的 Python 前端，Event Tensor 则把它编译进产物、运行时只剩整型张量与队列。前者换适应性与易表达，后者换零运行时开销与 AOT，两条路线在「决策该放在编译期还是运行期」上互为反例。
- **与 [[CatWild-MLSys26]] 的共性**：同批次 [[CatWild-MLSys26]] 同样把决策前移到离线阶段以换取可复现与低运行时开销，与本文「离线编译、运行时零编译」的取舍同向，只是对象一个是编译器配置库、一个是任务依赖图。
- **落地形态**：论文自述已被集成进一个主流开源系统，可作为 [[LLM-Serving]] 引擎的后端优化层，与 [[ML-Compilers-and-Kernels]] 里讨论的图级/tile 级优化流水线正交互补。
