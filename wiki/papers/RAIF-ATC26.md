---
type: paper
title: RAIF：面向基于 IPC 的操作系统服务的资源状态感知模糊测试
full_title: "Fuzz Testing on IPC Based OS Services with Resource State Awareness"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857101.pdf]]"
source_md: "[[3828523.3857101.md]]"
tags: [fuzzing, ipc-services, resource-state, openharmony, android, syzkaller]
updated: 2026-11-29
---

# RAIF：面向基于 IPC 的操作系统服务的资源状态感知模糊测试

> **原题**：Fuzz Testing on IPC Based OS Services with Resource State Awareness

## 核心问题与洞察

现代操作系统越来越多地将图形、输入、媒体等核心子系统移出内核，实现为通过进程间通信（IPC）对外提供接口的常驻系统服务（如 OpenHarmony `RenderService`、Android `SurfaceFlinger`、`InputFlinger`、`MediaCodec` 以及 Linux `D-Bus`）（§1，§2.1，图 1）。这类服务普遍采用**持久资源 + 批量事务提交**的执行模型：客户端先创建或引用持久化服务端资源（如 Layer、Display、Surface、Codec 实例），在各自客户端上下文中累积更新，直到调用 `commit`、`flush` 或 `RequestNextVSync` 等提交（submit）接口才将挂起状态集中应用到全局服务管线中（§2.1）。

以 Android `SurfaceFlinger` 的历史堆 UAF 漏洞（issue 160631698）为例（§3，图 3）：`SurfaceFlinger` 内部集合 `mOffscreenLayers` 保存离屏图层对象；主线程在提交路径中执行 `commitOffscreenLayers()` 遍历该集合，而 Binder 线程可能同步处理图层销毁请求并释放其中的 `Layer*`。触发此类缺陷不仅需要请求到达对应的 IPC handler，还必须满足三项条件：创建合法图层进入 `mOffscreenLayers`、后续更新/销毁持续命中同一服务端资源实例、并将相关跨客户端操作紧邻 `commit` 边界提交。

然而，现有系统调用与 IPC 模糊测试工具（如 `Syzkaller`、`BinderCracker`、`FANS`、`NASS`、`MachFuzzer`）主要对消息格式、接口约束或输入侧生产者—消费者关系建模，旨在提高单条请求的合法性与 **handler 可达性（handler reachability）**（§1，§3）。作者在 `SurfaceFlinger` 上的预实验表明：基于相同 IPC 封装与权限的 `Syzkaller` 风格基线发送了约 40K 次请求，但仅约 10K 次被服务端接受、仅触发约 1K 次资源状态转换——大量请求因引用不存在的资源被早早拒绝，或因未经过提交接口而无法触及深层状态逻辑（§3）。

**核心洞察**：对于有状态 IPC 服务，有效的测试单元不是孤立的 IPC 消息，而是**围绕共享服务端资源组织、以提交 API 为边界的客户端事务块（client transaction）**；同时，模糊器不能仅依据输入端“意图使用的标识符”做变异，必须在 IPC 反序列化与资源查表**之后**采集服务端实际接受并执行的资源行为反馈，以此约束多客户端调度与后续变异（§1，§4）。

## 核心设计

RAIF 构建于 `Syzkaller` 之上，围绕“资源工作负载生成—资源感知事务调度—资源行为引导变异”三大组件形成闭环（§4，图 4，Algorithm 1）。

1. **基于资源的工作负载生成（§4.1，图 4–6）**：
   - **API 角色标注（IPC API List）**：借助 LLM 从服务接口头文件与开发文档中提取伪调用签名与资源注解，再经人工校验（§4.1，§5）。每个接口标注其资源角色——`create`（创建资源，如 `CreateDisplayNode()`）、`operate`（消费或修改已有资源，如 `SetBounds()`）或 `submit`（提交挂起更新形成事务边界，如 `Commit()`）——以及携带资源标识符的参数位置，并映射为带类型的资源占位符（例如 `RSBaseNodeAddChild` 中的 `parent -> R1`、`child -> R2`，图 5）。
   - **资源中心事务块与多客户端组装**：不再独立随机拼接 IPC 调用，而是以共享占位符（`R1`、`R2`）为骨架，在同一客户端上下文下构建以 `submit` API 结尾的短事务序列（图 4）。随后将共享同一占位符的事务块分配至不同客户端序列（图 6），在保留各客户端独立上下文的同时建立跨客户端资源关联，最后再实例化具体参数。

2. **资源感知事务调度（§4.2，Algorithm 1）**：
   - **客户端上下文保持**：每个客户端序列绑定稳定的客户端标识，且在一个事务块执行至 `submit` 边界前不切换客户端，确保服务端基于客户端本地事务状态累积的更新能被正确提交。
   - **提交边界邻近调度**：调度器 `SelectNextBlock` 以事务块为粒度交替执行不同客户端的队列：每当一个事务块在 `submit` API 处结束，调度器优先挑选另一个共享同一资源占位符的客户端待执行块（若无则回退至下一未完成客户端）。该策略虽不直接控制服务端内部线程调度（如 Binder 线程池与渲染线程交织），但可在请求序列层面缩短跨客户端相关操作与提交点之间的距离，提升相关更新落入同一更新窗口的概率。

3. **资源行为引导的反馈与变异（§4.3，图 7，Algorithm 1）**：
   - **反序列化后源码级插桩**：在服务端完成 IPC 反序列化并查表定位具体资源对象之后插桩（如 `RenderService` 的 `RSCommand` 解包后、`SurfaceFlinger` 的图层/显示事务路径、`InputFlinger` 的分发器/窗口事件路径、`MediaCodec` 的编解码生命周期路径，§4.3，§5），记录紧凑事件 `(operation name, resource kind, resource identifiers, state category)`，其中状态类别涵盖 `create`、`update`、`remove`、`submit`（对于不暴露稳定标识符的服务回退至资源类型级操作反馈）。
   - **双标准种子留存与两类定向变异**：若工作负载触发了新分支覆盖（`NewCoverage`）或新的服务端资源行为（`NewResourceBehavior`，包括新资源标识符或跨客户端资源依赖），即存入语料库（Algorithm 1 第 17–19 行）。变异阶段执行两项策略（图 7）：（1）**已执行资源保持（Executed Resource Preservation）**：对反馈中确认被多个事务共同操作的服务端资源标识符 `N`，在变异时保持其在各处一致或统一改写为同一新标识符，避免破坏已生效的跨事务依赖；（2）**资源行为扩展（Resource Behavior Extension）**：依据观测到的资源 `N` 的类型，从 API 列表中检索同类操作并插入兼容事务块（如观测到 `SetBounds(N)` 后插入围绕同一节点 `N` 的 `RemoveFromTree(N)`）。

4. **实现与目标适配成本（§5）**：
   - 复用 `Syzkaller` 的语料管理、执行框架、崩溃检测与覆盖率采集，所有目标共享一套 379 行反馈运行时。
   - 目标适配需提供三部分目标相关代码：校验后的 API 列表、伪调用封装（marshaling 胶水代码）以及反序列化后反馈钩子。4 个核心目标共校验 415 条 API（`SurfaceFlinger` 71、`InputFlinger` 27、`MediaCodec` 102、`RenderService` 215）；LLM 直接生成 394/415 条完整伪调用（仅 21 条嵌套结构需人工修正）及 410/415 条正确资源注解（每服务提取耗时约 1–2 小时，每条约 260–520 tokens）。目标适配分别新增 704 / 295 / 1,006 / 7.8K 行代码与 3 / 2 / 1 / 2 个插桩点，每个 Android 服务耗时约 1 人天、`RenderService` 耗时 7 人天；`D-Bus` 适配新增 1,642 行（38 个伪调用）及 1,597 行执行封装。

## 关键证据

作者在 64 核 AMD / Ubuntu 22.04 环境下对 OpenHarmony `RenderService`、Android `SurfaceFlinger` / `InputFlinger` / `MediaCodec` 以及 Linux `D-Bus` 开展 1 周缺陷挖掘（结合 ThreadSanitizer 排查数据竞争）与 5 次重复 24 小时对比/消融实验（§6）：

1. **真实缺陷发现（§6.2，表 1，图 8）**：
   - RAIF 共发现 **23 个缺陷**：OpenHarmony `RenderService` 14 个（全部已确认并修复）、AOSP 7 个（`SurfaceFlinger` 4 个、`InputFlinger` 3 个，已上报）、`D-Bus` 2 个数据竞争（已上报），涵盖栈溢出、逻辑错误、数据竞争、致命断言与空指针解引用；相同时间预算下 `Syzkaller`、`NASS`、`FANS` 均未触发上述 14 个 OpenHarmony 缺陷与 7 个 AOSP 缺陷。
   - **案例分析（Bug #1，图 8）**：客户端 A 创建两个 Display 与表面 `r2`、附着至 Display 1 并提交；客户端 B 修改 Display `r0` 偏移、将 `r2` 跨屏迁移至 Display 2 并调用 `RequestNextVSync()` 与 `Commit()`。由此触发 `RSSurfaceRenderNodeDrawable` 共享状态字段（`offsetX_`、`offsetY_`、`curDisplayScreenId_`）在 `OnDraw()` 写入与 `ApplyCrossScreenOffset()` / UIFirst 缓存读取之间出现管线状态不一致。去除资源创建、跨事务保留 `r2` 或提交边界中的任一环节，该缺陷均无法复现。

2. **分支覆盖率与资源状态转换对比（§6.3，表 2–4，图 9）**：

| 目标服务 | RAIF 分支覆盖 | 对比 Syzkaller | 对比 NASS | 对比 FANS | RAIF 资源状态转换（Transitions） |
|---|---:|---:|---:|---:|---:|
| **SurfaceFlinger** | 49,493.4 | +48.1% | +19.7% | +23.4% | 35,385.2（1.4K–14.4K 基线） |
| **InputFlinger** | 133,906.6 | +41.5% | +16.1% | +21.1% | 244,461.4（75.9K–160.6K 基线） |
| **MediaCodec** | 14,249.8 | +27.2% | +15.9% | +19.2% | 9,642.2（8.2K–8.6K 基线） |
| **D-Bus** | 3,169.2 | +6.7% | — | — | — |

   - 在 3 个 Android 服务 × 3 个基线的 9 组对比中，RAIF 平均实现 **25.8% 的分支覆盖率提升**（Mann-Whitney U 检验 $p = 0.007937$）与 **3.5× 的资源状态转换次数提升**，并在全部目标上取得最高的 `Attempted`、`Accepted` 与 `Same-Res` 资源复用次数（表 4）。值得注意的细节是：在 `InputFlinger` 上 `Syzkaller` 与 `NASS` 触及的去重 `Resource State` 数高于 RAIF，但 RAIF 的 `Transitions` 与 `Tran/S`（3.7 vs 0.6/1.1）显著更高，说明 RAIF 倾向于围绕已激活资源持续驱动多步状态跃迁而非浅层枚举状态标签（§6.3）。

3. **消融实验与开销评估（§6.4，表 5–7，图 10）**：
   - **三组件缺一不可**：仅保留生成器的 `RAIF-Resource` 找到 11 个缺陷，加入调度的 `RAIF-Guide` 找到 14 个，保留生成与反馈但去掉调度的 `RAIF-NoDispatch` 找到 9 个，而完整 RAIF 发现全部 21 个 OHOS+Android 缺陷；其中 #1、#6、#19 必须三者协同才能触发。完整 RAIF 相对三个变体在 4 个服务上的覆盖率分别提升 6.7%–20.8%、12.5%–18.2% 与 11.8%–20.0%（$p = 0.007937$），且资源转换次数全面领先（表 5–6）。
   - **API 列表人工校验的价值**：直接使用未经人工校验的 LLM 生成列表，会导致 4 个服务的分支覆盖率下降 3.0%–7.5%（`SurfaceFlinger` 降 7.5%、`RenderService` 降 7.0%）。
   - **插桩与日志开销**：开启反序列化后钩子使吞吐量从 1,175.4 → 620.6 inputs/s（`SurfaceFlinger`）、213.2 → 132.2（`InputFlinger`）、122.8 → 50.4（`MediaCodec`）、110.4 → 78.6（`RenderService`），日志生成速率为 0.46–12.90 MB/小时（§6.4）。

## 隐含假设与批判性分析

- **只控请求提交序，不控服务端内部线程调度（§8）**：RAIF 通过提交边界邻近调度提高请求局部性，但请求进入服务后仍由 Binder 线程池、主线程、渲染线程与回调队列异步处理。因此，依赖精确内部线程交错的并发缺陷仍可能漏报；文中数据竞争主要靠后续结合 ThreadSanitizer 检出，而非靠调度器确定性复现。
- **异步管线完成时机与插桩时序扰动（§8，§6.4）**：对于渲染任务入队、UI 缓存刷新等提交后异步延续的管线，反序列化后钩子只能确认请求已被接受并进入操作，无法观测下游异步任务是否完成，且插桩带来的吞吐下降（如 `SurfaceFlinger` 从 1,175.4 降至 620.6 inputs/s、`MediaCodec` 从 122.8 降至 50.4 inputs/s）可能扰动高度时间敏感路径的竞争窗口。
- **人工适配门槛与源码可见性前提（§4.3，§5，§6.4）**：尽管 LLM 自动生成了 94.9%（394/415）的伪调用签名，适配新服务仍依赖源码/头文件可见性、人工识别 `submit` API 与插桩点（复杂服务如 `RenderService` 需 7 人天及 7.8K 行封装代码）；并且运行时反馈可以剔除无效资源依赖，却无法修复 API 列表漏标或误标导致的覆盖缺口（§5）。
- **基准对比边界（§6.1，§6.2）**：由于 `NASS` 与 `FANS` 不支持 OpenHarmony ZIDL / `RSCommand` 协议，OpenHarmony 上的对比仅覆盖 `Syzkaller`；而 `D-Bus` 上虽验证了跨平台可行性（覆盖率 +6.7%），但发现的 2 个数据竞争尚未证明可导致服务拒绝服务或功能损坏（§6.2）。

## 关联脉络

- **核心技术概念**：[[OS-Service-Fuzzing]]、[[Resource-State-Awareness]]、[[IPC-Fuzzing]]、[[Feedback-Guided-Mutation]]。
- **相关系统与工作**：本文基于 [[Syzkaller]] 构建，在端侧系统服务领域与面向 Android 原生服务的接口分析模糊器 [[FANS]]、[[NASS]] 以及早期协议/资源感知模糊器（`BinderCracker`、`MachFuzzer`、`SyzGen++`、`FUZZNG`）形成直接对比；与同届面向异步消息竞争检测的 [[NosRacer-ATC26]] 相比，二者共同关注跨组件/跨客户端状态交互与消息顺序敏感缺陷，但 `NosRacer` 聚焦无源码中间件改造约束下的生产测试套可控延时扰动，而 `RAIF` 则聚焦覆盖导向灰盒模糊测试中从“到达 handler”向“驱动有状态资源管线跃迁”的跨越。
