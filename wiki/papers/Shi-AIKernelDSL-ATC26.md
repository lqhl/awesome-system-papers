---
type: paper
title: 面向自主内核调优的 AI 原生 GPU 内核编程语言
full_title: "A Novel AI-Native GPU Kernel Programming Language for Autonomous Kernel Tuning"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857041.pdf]]"
source_md: "[[3828523.3857041.md]]"
tags: [gpu-kernel, dsl, autonomous-tuning, compiler, ai-infra]
updated: 2026-11-29
---

# 面向自主内核调优的 AI 原生 GPU 内核编程语言

> **原题**：A Novel AI-Native GPU Kernel Programming Language for Autonomous Kernel Tuning

## 核心问题与洞察

尽管 2025–2026 年间出现了大量基于 LLM 的自主 GPU 内核调优系统（如 Astra、STARK、AutoKernel、CudaForge 等），但在 NVIDIA Hopper GPU 上，尚无任何自主调优器能在厂商库深度优化的核心算子（如 cuBLAS GEMM 或 cuSPARSELt 2:4 稀疏 GEMM）上追平厂商性能（§1）。现有方法报道的加速多集中在未受厂商库优先优化的融合算子（如 RMSNorm、SwiGLU 或消除 PyTorch eager dispatch 开销的逐元素融合），而在核心 GEMM 上，基于 Triton 的自主调优甚至仅能达到 H100 峰值的 28%（§1）。

本文指出，这一性能上限并非源于 Agent 推理能力不足，而是源于**编程基板（programming substrate）与 AI 调优机制的不匹配**（§2.2–§2.3）：
1. **结构性天花板**：现有调优系统要么将 Agent 限制在人类预设骨架内调参，要么依赖 Triton、TileLang、Helion 等高抽象块级 SPMD DSL。后者虽压缩了代码体积，却以隐藏 warp 专职化（warp specialisation）、流水线深度、持久化模式和 TMA swizzle 等底层结构杠杆为代价，使搜索在触及硬件瓶颈前就遇到能力天花板。
2. **上下文与编辑的复合惩罚**：以 CUDA/CuTe 为代表的 SIMT 基板虽保留完整硬件控制，但违背了作者提出的**体积–质量反向原则（volume–quality reverse principle）**——内核源码与报错占用越多上下文窗口，留给历史性能轨迹的空间就越少。同时，优化轴高度耦合：为 CUDA GEMM 添加 TMA 异步拷贝需要同步修改描述符配置、swizzle、`cp.async.bulk`、`mbarrier` 初始化与到达通知等 5 处分散站点（图 1），漏改一处即导致静默数据损坏或 GPU 挂起。

为此，本文提出核心设计原则：**压缩编程抽象，而非抬高硬件抽象**（§3.1），并凝练出 AI 原生内核 DSL 的四项硬性需求（§2.3）：**R1 局部化修改**（每次结构改动控制在 1–3 处代码站点）、**R2 编译期拦截**、**R3 紧凑表示**与 **R4 解耦原语**。

---

## 核心设计

本文所提出的语言（文中以 `.co` 源文件与 `__co__` 内核限定符标识，未另行给出专有品牌名）由四部分协同构成：语言表面（§3.1）、语法–上下文协同设计（§3.2）、编译器–调优器协同设计（§3.3）以及单智能体自主结构调优系统（§3.4）。

### 1. Shape-First 与 Movement-First 的五类解耦原语（§3.2, 图 3–4）

语言以**带形状、存储类别与类型的张量（shaped tensor）**而非裸指针作为基本计算单元。通过如 `global f8_e4m3 [M, PACKED_K] lhs` 的声明，符号维度沿整条编译流水线自动传播，派生缓冲区大小、步长与对齐要求。语言提供五类相互正交的原语（表征于图 4 的 2:4 稀疏 GEMM 示例）：

| 原语类别 | 关键语法（图 3） | 核心职责与解耦效果 | 对应底层硬件映射 |
|---|---|---|---|
| 命名张量声明 | `[addrsp] dtype [shape+] id` | 显式区分 `global`/`shared`/`local`，编译期校验跨空间搬运与 SM 228 KB 容量上限 | 全局/共享/寄存器空间及静态偏移 |
| 并行与迭代分离 | `parallel ... : block \| group-K` vs. `foreach` | 将物理线程拓扑绑定与逻辑顺序循环正交拆解；切换 1P2C warp 专职化仅改一处 `parallel` 与 `inthreads.async` | CTA 网格、4-warp group 谓词执行 |
| 声明式事件同步 | `shared event` / `wait` / `trigger` | 显式定义软件流水线屏障，编译器静态检查顺序与阶段深度 | Hopper 硬件 `mbarrier` 指令 |
| 单语句数据搬运 | `tma.copy.async<ev>.swiz<N> src => dst` | 将描述符构造、swizzle 配置、异步传输与屏障绑定聚合为单条箭头语句（CUDA 需 4–6 处调用） | `cp.async.bulk` 与自动 `arrive` |
| 四阶段张量计算 | `mma.fill` / `mma.row.row[.sp][.scale]` / `mma.commit` / `mma.store` | 隐藏繁琐的寄存器布局与 lane 分配，同时保留 `.sp` 稀疏与 `.scale` 量化单点修饰符 | 一对一映射至 Hopper WGMMA |

### 2. 源码到源码零开销编译流水线（§3.1.1, 图 2）

`.co` 文件中的 `__co__` 函数在前端不到 10 ms 内完成解析，依次经过 `sema`（语义声明）、`valno`（符号值编号传播，将 tile 尺寸与传输长度解析为维度符号的仿射函数）、`infer`（类型与缓冲区推导）和 `check`（静态约束检查），最终由 `Codegen` 降级为 CUDA/CuTe C++ 交由 `nvcc` 编译，并与 `clang` 编译的宿主 C++ 链接为单一二进制（图 2）。由于 tile 形状在编译期全特化为 PTX 立即数、流水线循环完全展开、swizzle 与 TMA 描述符在编译期组合，语言实现了零运行时抽象开销，且确定性地生成一致的 PTX。

### 3. 编译器–调优器协同设计：353 条规则、占用率剪枝与结构化诊断（§3.3）

- **353 条静态编译检查（表 2）**：分布在 7 个模块中，除 189 条常规语义与形状推导外，包含 164 条 GPU 领域专属检查——硬件约束与对齐（65 条）、TMA/DMA 兼容性（38 条）、WGMMA 形状/精度/稀疏性（27 条）、异步屏障死锁与顺序分析（19 条）、共享内存布局与 bank conflict（10 条）及静态越界分析（5 条）。对于包含动态维度的内核，编译器将其谓词分类为 `static-true`、`static-false` 或 `runtime`（仅在最窄作用域插入运行时 guard；例如 block-scaled GEMM 中 74/86 项检查在编译期完全消解）。
- **零成本占用率估计与剪枝（§3.3.2, 式 1–4）**：在生成 PTX 并调用 `ptxas` 后，编译器提取每线程寄存器数 $R(c)$，并基于已知常量的多级缓冲尺寸计算共享内存 $S(c)$，据此算出理论占用率 $O(c)$ 与 Roofline 评分 $\text{Score}(c)$。所有 $O(c)=0$（如超过 255 寄存器或 228 KB 共享内存）的候选在任何 GPU 启动前即被淘汰，幸存配置按 $\text{Score}(c)$ 排序，引导搜索直奔高占用率、计算受限区域。
- **Agent 友好的 XML 诊断信封（§3.3.3, 图 5–6）**：所有编译拒绝均包装为不超过 100 tokens（图 6 示例仅 74 tokens）的四段式 XML：`constraint`（违背规则与符号谓词）、`observed`（实际/期望值与合法范围）、`location`（精准行号与源码片段）和 `repair`（包含 `Do`/`Why`/`Alt` 的可行动修复指令），彻底取代动辄数千 token 的 CUDA 嵌套模板报错。

### 4. 单智能体六阶段自主结构调优（§3.4, 图 7）

为严格隔离编程语言基板本身的效用并显式控制 token 成本，系统采用单一顺序 Agent 执行「Profile（Nsight Compute 采集）→ Propose → Implement → Compile → Measure → Decide（`keep`/`discard`/`pivot`）」闭环（图 7）。系统通过**两层 Skill 架构**消除针对具体工作负载的人工工程：外层循环协议 Skill 固定六阶段流程，内层 DSL 契约 Skill 通过确定性脚本将硬件计数器分类为 `memory-bound`、`compute-bound`、`latency-bound` 或 `launch-bound`，并索引至对应优化菜单（idea menu）。当连续 $N=5$ 次 `keep` 的 TFLOPS 增益均低于 $\delta=2\%$ 时，系统将当前最优内核作为动态参考（dynamic reference）注入提示词，使搜索从跨架构探索平稳收敛至寄存器与操作数复用微调。

---

## 关键证据

全部实验在 NVIDIA H800 PCIe GPU（SM90 Hopper，80 GB HBM2e，114 SMs，CUDA 12.4，cuSPARSELt v0.8.1）上完成。6 种 DSL 共享同一个 Agent（Claude Sonnet 4.6）、相同的每形状 10 小时墙钟上限，以及完全相同的“零手写 starter kernel”标量循环起步协议（§4.1）。

### 1. 跨 DSL 基准对比：唯一平均超越厂商库的编程基板（§4.2, 表 3, 图 8–9）

| 工作负载 | 厂商基准（TFLOPS） | 本文语言（TFLOPS / 对比） | CUDA | Triton | TileLang | Helion |
|---|---|---|---|---|---|---|
| Dense GEMM FP16 | 409（cuBLAS） | **423**（+3.4%） | 166（-59%） | 384（-6.1%） | 302（-26%） | 303（-26%） |
| Dense GEMM FP16→FP32 | 413（cuBLAS） | 300（-27%） | 160（-61%） | **345**（-16%） | 329（-20%） | 330（-20%） |
| Blockscale E4M3 | 611（CUTLASS） | **739**（+21%） | – | 298（-51%） | 408（-33%） | 167（-73%） |
| 2:4 Sparse GEMM E4M3 | 933（cuSPARSELt） | **1,128**（+21%） | 38（-96%） | – | – | 1,000（+7.2%） |
| Fused MoE FP8 | 7.1（vLLM） | **14.0**（+97%） | 8.5（+20%） | 10.8（+52%） | 9.2（+30%） | 7.8（+10%） |

在全部带厂商参考的工作负载上，本文语言平均达到 **1.23×** 厂商库性能，是唯一均值超过 1× 的 DSL（Triton 0.95×、TileLang 0.87×、Helion 0.80×、CUDA 0.51×）。同等 GEMM 在本文语言中仅需 36 LOC（CUDA/CuTe 需 182 LOC，CUTLASS 需 280 LOC，§3.2.1）。

### 2. 上下文效率、编辑局部性与编译可靠性（§4.2, §4.4, 图 9–11, 表 5）

- **修改站点局部性（图 10）**：覆盖全部 10 项硬件能力（含 swizzle、sparse MMA、warp 专职化、double buffering），本文语言每特性仅需 **1–3 处**修改站点；CUDA 与 CuTe DSL 需 2–8 处；Triton 和 TileLang 则直接缺失其中 3–4 项底层特性。
- **Token 开销（§4.2, 图 11）**：在保留底层控制权的 DSL 中，本文语言中位数源码为 885 tokens（比 CUDA 的 1,426 和 CuTe DSL 的 1,490 紧凑 1.6×）。在 8K 工作集参考尺度下，静态形状每轮总占用约 2,370 tokens（CUDA 约 4,480、CuTe DSL 约 4,660）；切换至动态形状时，本文语言仅膨胀 5%（其他 DSL 因显式 guard 膨胀 16–28%），为历史记录腾出最高达 CUDA 2.4× 的空间。
- **一次编译通过率与弱模型鲁棒性（图 9, 表 5）**：静态形状下 pass@1 达 **85.7%**（pass@5 达 95.6%）；动态形状下仅下降 4 个百分点至 **82.1%**，而 Triton 暴跌至 48%、TileLang 跌至 52%、Helion 跌至 45%、CUDA 为 35%/25%。在中等能力模型 MiniMax M2.5 下，本文语言仍维持 **82.3%** pass@1（Triton 65.8%、TileLang 63.4%、CUDA 37.5%）。

### 3. 生产级算子案例与组件消融（§4.3–§4.4, 图 12–14, 表 4）

- **95 形状 2:4 稀疏 GEMM（图 12）**：在 80/95（约 84%）形状上战胜 cuSPARSELt，几何平均加速 **1.16×**（decode 小形状提升 1.46–1.76×，prefill 形状 1.15–1.42×），Agent 跨形状自主发现了至少 6 类截然不同的内核结构家族。
- **因果 Flash Attention（表 4）**：在短序列（SEQ=512–1024）以 80.2–176.7 TFLOPS 显著领先 FlashAttention-3（26.2–103.7，但低于带有自动 tile 调度的 TileLang 126.2–213.6）；在长序列（SEQ=8192–16384）以 **431.1–456.7 TFLOPS** 反超 FA3（416.0–429.7）。
- **结构发现 vs. 参数微调（图 13–14）**：在 $4096 \times 8192^2$ 稀疏 E4M3 GEMM 轨迹上，68 轮中 58 轮（85%）被编译器剪枝，仅 10 轮上机实测即从 671 升至 1,128 TFLOPS。其中 TMA 元数据预取、消除冗余屏障、1P2C warp 专职化与三级流水线等**结构性演进贡献 +437 TFLOPS**（671→1,108），而最终寄存器调优仅增加 +20 TFLOPS（1,108→1,128）。另一组 480 候选扫描中，编译期静态检查直接淘汰 79% 非法配置（图 14）。
- **消融实验（图 13b）**：关闭结构化报错损失 168 TFLOPS（-14.9%），关闭编译期剪枝损失 123 TFLOPS（-10.9%），两者合计损失 -25.8%，其影响力超过调优算法组件本身（关闭动态参考注入 -7.1%，关闭占用率估计 -4.9%）。

---

## 隐含假设与批判性分析

1. **匿名化与生态复现性**：论文正文通篇以“our proposed language”及 `.co`/`__co__` 指代该语言，未给出正式语言命名且伴随工作（参考文献 [2]）亦处于匿名状态；在系统完整开源与生态工具链公开前，独立复现与跨项目引用存在一定门槛。
2. **对 Hopper 架构与 nvcc 工具链的强耦合**：虽然前端独立，但 `Codegen` 直接输出 CUDA/CuTe C++ 交由 `nvcc` 编译，且 353 条静态检查与五类原语（`tma.copy.async`、WGMMA、`mbarrier`、228 KB SM 共享内存上限）均围绕 NVIDIA SM90A（Hopper）定制。迁移至 Blackwell（SM100）或 AMD/国产加速器时，静态验证规则与代码生成后端需要重新适配。
3. **非全覆盖的胜出边界**：在 Dense GEMM FP16→FP32 累加中仍落后 cuBLAS 27%（表 3）；在 15/95 个 L2 饱和的稀疏 GEMM 形状上因 wave quantisation 仍不及 cuSPARSELt（§4.3）；在中等长度序列（2048–4096）的 Flash Attention 上落后于手工极致调优的 FA3（表 4）。这说明自主结构调优在长尾与非标形状上优势显著，但尚未在所有厂商甜点区间全面替代手工库。
4. **调优时间与隐藏思考 token 成本**：实验允许每个形状最高 10 小时墙钟预算，且上下文统计（约 2,370–2,490 tokens/轮，图 11）明确排除了 Claude 4.6 内部的 extended thinking 输出 token 开销（§4.2）。实际生产中针对海量形状逐一搜索的经济性仍有赖于进一步的跨形状泛化或历史经验迁移。

---

## 关联脉络

- **GPU 内核编程 DSL 与编译框架**：对比 [[Triton]]、[[TileLang]]、[[Helion]]、[[CuTe]] / [[CUTLASS]] 的抽象层次权衡，以及早期算法–调度分离工作 [[Halide]]、[[TVM]] 和布局自动综合工作 [[Hexcute]]。
- **自主内核生成与调优系统**：与基于外层搜索工作流改进的 [[AutoKernel]]、[[STARK]]、[[Astra]]、[[CudaForge]]、[[KernelEvolve]] 形成正交互补；评测与基准生态关联 [[KernelBench]] 与 [[TritonBench]]。
- **底层硬件算子与参考库**：评估直接对标 Hopper 生态的核心算子库 [[cuBLAS]]、[[cuSPARSELt]]、[[FlashAttention-3]]、[[DeepGEMM]] 与推理引擎 [[vLLM]]。
