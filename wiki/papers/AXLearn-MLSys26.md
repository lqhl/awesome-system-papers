---
type: paper
title: AXLearn：模块化、硬件无关的大模型训练系统
full_title: "AXLearn: Modular, Hardware-Agnostic Large Model Training"
venue: MLSys
year: 2026
source_pdf: "[[28dd2c7955ce926456240b2ff0100bde.pdf]]"
source_md: "[[28dd2c7955ce926456240b2ff0100bde.md]]"
tags: [training-system, modularity, hardware-agnostic, xla, moe, production-experience]
updated: 2026-11-30
---

# AXLearn：模块化、硬件无关的大模型训练系统

> **原题**：AXLearn: Modular, Hardware-Agnostic Large Model Training

## 核心问题与洞察

现有 ML 框架几乎都靠**子类型化（subtyping）**扩展：层继承基类、把子层挂成实例属性、重写 forward。把 Transformer 的 FFN 换成 MoE 看起来只是换一个实例属性（DeepSpeed 教程里是 4 行 diff），但实际还必须给 `self.fc3` 的**父层**加子类型，改动沿继承链向上传导，于是「换 FFN」变成「换整条祖先链」。论文给出量化痛点：DeepSpeed 的 QwenV2 与 QwenV2 MoE 两个实现之间，为接入 MoE 需要超过 200 行既有代码改动（两者相差 190 行），且不含 MoE 层本身的实现（§2.1）。作者进一步指出，只比较两个 demo 的 LoC 会低估问题：生产代码库常有同一模型的数十到数百个变体，200 行会放大成数千行。

第二个动机是硬件。Apple 不能押注单一供应商（供货约束与价格波动），需要同时支持 GPU、TPU 与 AWS Trainium；而 Megatron-LM 的优化绑定 NVIDIA GPU，Haiku/Flax/Pax/MaxText 主要面向 TPU，前者无法迁移、后者覆盖不到 Apple 的模型组合（§2.2）。

作者的洞察有两层：

1. **「模块化」缺少可度量的定义**，所以框架「原则上支持」组合，实践中仍退化到改代码。论文提出用 **LoC-complexity** 度量模块化：某次 API 重新参数化（例如新增一种 MoE 能力）所需的**渐进**既有代码改动行数。有了这个量，「应该用组合而不是子类型」从设计口号变成可比较的命题。
2. **把并行化交给编译器**。GSPMD/XLA 让通信由编译器注入，层实现无需感知切分方式；只要层是严格封装的模块，并行策略、重计算、量化都能表达成配置替换而不是代码分支。

问题因此被重新定义为：能否做到「任意模块可替换（含 input pipeline、checkpointer、trainer loop），且新增功能的复杂度不随模块数增长」，同时性能不掉队。

## 核心设计

### 1. 严格封装、分层配置与 config modifier（§4.1）

AXLearn 的开发者接口是**模块树 + 分层配置**：根模块通常是 trainer，子模块是 model、learner、input，每个模块自带一个 `Config` 对象。与 TorchTitan 的「扁平配置」相反，AXLearn 鼓励**分层组合**——子配置独立指定，父层只在自己的 `_init__` 里把 `input_dim` 等少数参数下推给子层，因此父层不需要知道子层超参的分类。

真正的杠杆是**配置遍历**：既然配置是树，就可以写递归的 config modifier，在树上匹配目标类型并整体替换。MoE 的接入因此缩成一段约 10 行的 `replace_config(trainer_cfg, target=FeedForwardLayer, new_cfg=MoELayer...)`，把满足 `target` 的任意配置节点替换掉。这段代码在内部被用于配置**超过 1,000 个实验**的 MoE，而不改动任何其他模块。

### 2. 编译器优先：mesh rules 与 AOT（§4.2）

AXLearn 原生把 FSDP、pipeline、expert、sequence、tensor 五种并行做进层库，由配置声明而非代码实现；重计算点（如 attention QKV 投影与输出）被打上名字标签，用户可按标签选择保存、offload 到 host memory 或重算。

**mesh rules** 是硬件无关性的落点：一条 rule 把一个实例类型正则映射到一组 config modifier。论文附录 A 给出约 10 行的例子——在 `tpu-v5e-256-*` 上用 slice 内 FSDP + slice 间 DP、把 dot 的激活 offload 到 host、开 INT8；在 `gpu-H100-*` 上改成节点内 8 路 TP + 节点间 FSDP、保存 QKVO、开 FP8（`amax` history 长度 128）。同一份训练代码按目标平台自动套用不同策略。

**AOT 编译**被当作生产力工具而不是性能工具：因为编译路径与实际训练同源，OOM、sharding 错误等可以在单机上不执行一行就查出来，从而节省稀缺的 TPU 容量。作者还引入「golden configuration」测试，把关键训练配置序列化成人类可读文本随代码提交，用 diff 让配置漂移可审查。

### 3. InvocationContext：在纯函数里保留命令式写法（§4.3，图 3）

JAX 的 `jit`/`grad` 要求纯函数，而训练天然有状态（参数、PRNG、summary、输出聚合）。AXLearn 不要求用户手工传递 side input/output，而是在父模块调用子模块时压入一个 **InvocationContext**：自动切分 PRNG key、为子模块新建 summary/output 数据存储；子模块返回时弹出上下文，把子结果收回父存储。用户按命令式风格写模块，函数式语义由系统保证。

一个关键细节是**单向引用**：上下文引用模块，模块不引用上下文。于是上下文可以从任意函数（包括不理解 AXLearn 状态体系的第三方库，例如 optax 优化器，以及 `custom_vjp` 的反向路径）里访问，而不要求模块实现知道自己处在树的哪个位置。

### 4. 运行时：异步 checkpoint、看门狗与 slice 级热替换（§5）

checkpoint 默认异步写、支持 S3 与 GCS，只在「等待上一次序列化完成」这种罕见情况阻塞，后台 GC 按用户策略清旧 checkpoint。失败检测靠可配置的 watchdog 监控 step time 与硬件利用率，触发重启、告警或 dump 栈。恢复走「从健康的 DP 副本直接读 checkpoint 再经高速互联广播」的路径，并复用持久编译缓存消除重启编译时间。最后在 Kubernetes 上做 **slice 级热替换**：集群内预留冗余副本，故障节点被快速替换，冗余硬件平时跑低优先级任务。

## 关键证据

- **模块化的 asymptotic 结论**（§7.1，表 2）：把 RoPE 与 MoE 接入时，AXLearn 的 LoC-complexity 为 O(1)，不改任何既有接口；其他系统普遍为 O(N·M)（N 为模块数，M 为该功能的变体数）。例外是 Megatron-LM 的 MoE 为 O(N)——每个 MLP 在签名里引入 MoE 专属字段；Praxis 走模板组合，为 O(M)，每个 MoE 变体约 5 行。附录 B 进一步说明 Megatron-LM 在 RoPE 变体下退化到 O(N·M)。表 2 在解析稿中是图片，以上结论取自 §7.1 与附录 B 的正文叙述。
- **生产规模的外推**（§2.1、§7.1）：论文以「20 个模型变体 × 10 个 attention 变体」的设定估算，若采用 DeepSpeed 路线，仅适配不同模型变体就要超过 4,000 行改动；而 AXLearn 侧仍是那段约 10 行的替换代码。这是估算值，不是实测提交记录。
- **同硬件对比**（§7.2，表 3）：对照组在相同集群、相同卡数下跑，模型为 Llama2 7B/70B（dense）与 Qwen-3 30B-A3B（MoE），全局 batch 1024，平台为 256/512 张 H100（32/64 台 AWS P5d）、512 张 B200（64 台 P6）、TPU v5p-512/1024、1024 张 Trainium2（64 台 trn2）。表 3 是图片，正文给出的定性结论是：TPU 上 AXLearn 达到 SOTA、MaxText 略落后（作者归因于重计算策略选择），PyTorch XLA FSDP 因 OOM 完全跑不起来；H100 上 AXLearn 优于 PyTorch FSDP（更细的激活 checkpoint 控制、对 RMSNorm/RoPE 这类访存受限算子支持更好），但**落后于 Megatron-LM**，因为 PyTorch 对 XLA 的调度粒度更细。没有任何 baseline 支持 Trainium，那里只有 AXLearn 自己的数据。
- **弱扩展**（§7.2、图 4）：Model A 为 70B、4,096 上下文，从 256 扩到 4,096 卡时 MFU 从 63.0% 降到 52.4%；Model B 为 150B、8,192 上下文，从 8,192 扩到 32,768 卡时 MFU 从 40.6% 降到 37.6%。论文自述 150B 的 MFU 更低是因为在 32,768 卡规模下必须把全局 batch 限制在 32,768 以保证收敛，且 150B 实验的每卡序列长度只有 70B 实验的 1/16。
- **推理复用**（§6、§7.2，表 4）：同一套代码跑 Llama2 7B/70B 推理，对照 `vLLM`，prompt 取自 ShareGPT；7B 在 TPU v5p-8 上（最大输入 1024、输出 256），70B 在 TPU v6e-8 上（最大输入 1,800、输出 256）。TTFT 快 500 倍、TPOT 快 6 倍，吞吐 7B 快 2.8 倍、70B 快 1.6 倍。作者明确注明 vLLM 的 TPU 支持仍是实验性质，性能差距很可能部分来自这一点。
- **故障恢复**（§7.3、图 5）：在 32,768 张 TPU 上取 1 小时窗口，异步 checkpoint 期间吞吐无下降；故障后 slice 级热替换在 4 分钟内完成，随后 checkpoint 恢复用 9 分钟，合计损失 21 分钟训练时间（含最近一次 checkpoint 之后的进度丢失）。

## 隐含假设与批判性分析

1. **LoC-complexity 只度量接口扰动的行数，不度量认知与维护成本。** 论文明确把「新功能本身的实现行数」排除在统计之外，只数既有模块的改动。因此 O(1) 说明的是「接线成本与模块数无关」，而不是「MoE 更容易写对」或「组合式实现更少出错」。一个反例是：config modifier 靠 Python 递归遍历配置树完成匹配替换，这种「隐式全局替换」的可读性成本没有被指标捕捉，论文自己也只能靠新增 golden configuration 测试来兜住配置漂移。
2. **硬件无关性在实践中退化为「每个后端一套手写 kernel」。** GPU 上 FlashAttention 走 cuDNN、不支持时回落 Pallas；Trainium 用 AWS Neuron 的 NKI kernel；TPU 用 SplashAttention。作者在 §7.4 直接承认，要在每个后端达到峰值利用率就需要后端专属实现与随硬件演进的持续维护。也就是说，O(1) 的模块化收益集中在装配层（sharding、remat、量化、并行策略），kernel 层的 N 份实现成本并没有被消除。
3. **单平台性能是这套选择的既定代价，但代价大小没有被量化。** H100 上 Megatron-LM 更快，论文用「PyTorch 对 XLA 调度粒度更细」解释，并写成「愿意接受的 trade-off」。可对照的是表 3 是图片，正文没有任何 AXLearn 与 Megatron-LM 的差距数值或百分比区间，读者无法判断这个 trade-off 是 3% 还是 30%。
4. **弱扩展结论受「缩小每卡负载」保护。** 150B 实验的每卡序列长度只有 70B 实验的 1/16，全局 batch 还被压到 32,768。在这种设置下 MFU 从 40.6% 掉到 37.6% 确实接近线性，但它测的是「每卡负载变小时仍近线性」，不能等价于「同等每卡负载下 32,768 卡仍近线性」。论文把这条边界写在正文，但摘要式结论容易被读成后者。
5. **推理对比的 500 倍数字对照对象偏弱。** 500 倍 TTFT 与 6 倍 TPOT 的对手是 TPU 上「仍属实验性」的 vLLM，作者自己也承认了这一点。这两个数字衡量的是对手在 TPU 后端的不成熟程度，而非 AXLearn 推理架构的优越性；能站住的结论只有吞吐 2.8 倍/1.6 倍这一组。
6. **生产经验段落不可复现。** 10,000 个以上在研实验、数十个硬件集群、golden configuration 测试、与 Google/Amazon/Nvidia 协同排查的 opaque failure，都是经验陈述，没有给出故障率、平均恢复时间分布或好人天数等可核对指标。这部分价值在于工程启示，不能当作被验证的设计结论。

## 关联脉络

- [[Model-Parallelism]]：AXLearn 的贡献不是新的并行算法，而是把五种并行策略做成「配置可声明、由 XLA 生成」的形态；这与该概念页里「并行策略如何与模型定义解耦」的线索互为印证。
- [[MoE]]：论文把 MoE 当作模块化的试金石（FFN 的 drop-in 替换，1,000 个以上实验复用同一段配置代码），是该概念页里「MoE 的系统接入成本」一类问题的直接案例。
- [[LLM-Serving]] 与 [[vLLM]]：§6 表明训练框架的子集（封装的 attention 层 + KV cache 组件）可以承载 continuous batching、paged KV cache 与 prefill/decode 解耦；这条「训练与推理统一」的路径与专用推理引擎路线构成对照，但论文的推理成绩需要按上面的第 5 条打折看。
- [[Kubernetes]]：slice 级热替换直接构建在原生 Kubernetes 能力之上，是「训练容错复用通用编排层」的一个实例。
- [[ML-Productivity-Goodput-MLSys26]]：同批次这篇论文把 TPU 舰队的效率拆成调度、运行时、程序三层来定位瓶颈；AXLearn §5 的 watchdog、异步 checkpoint 与整体 job goodput 指标正落在它所说的运行时层。
- [[MLSys-2026]]：本页归入 MLSys 2026 的训练系统方向，与同会议里讨论并行策略、模拟器与容错的论文同列。
