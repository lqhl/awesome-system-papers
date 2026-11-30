---
type: paper
title: USEC：以资源为中心、按需开启的 Linux 强制访问控制框架（生产部署 800 万端点）
full_title: "USEC: A User-Requirement-Driven Mandatory Access Control Framework for Operating Systems (Operational Systems)"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-jiang-yu.pdf]]"
source_md: "[[osdi26-jiang-yu.md]]"
tags: [access-control, lsm, selinux, kernel-security, deployment]
updated: 2026-11-30
---

# USEC：以资源为中心、按需开启的 Linux 强制访问控制框架

> **原题**：USEC: A User-Requirement-Driven Mandatory Access Control Framework for Operating Systems (Operational Systems)

## 核心问题与洞察

SELinux 这类主流 MAC（强制访问控制）机制在理论上提供了内核级最强隔离，但在工程实践中被大面积禁用。论文引用的具体佐证：Oracle 明确声明 **ACFS 文件系统不支持 SELinux**，Oracle HSM 客户端与数据库文档同样如此（§1）。三大障碍被逐一定位（§1，§3）：

1. **配置复杂**。管理员必须维护数千条绑定内核资源与操作的低层规则，在多个策略模块间分配 type / attribute / role，改一处要跨模块协同。论文用两个具体场景说明这一点。**摄像头访问控制**（§6.1.1）：SELinux 需要先建 `deepin_app_domain`、`uos_controlled_resource_type`、`uos_camera_resource_type` 等属性，把「摄像头」这个概念拆到 `v4l_device_t` 标签、`.te`/`.if` 文件、设备类里，**最小可工作配置就超过 300 行**；AppArmor 简单些但仍绑定具体设备节点路径；USEC 用 **不到 20 行 JSON** 表达同一语义。**AT-SPI/DBus 方法级控制**（§6.1.2）：SELinux 没有「DBus 接口」或「DBus 方法」这一等概念，必须借 type、attribute、`dbus` class 的 allow 规则、消息类型/对象路径/接口字符串逐项重建，几十个方法就要复制同样的步骤几百行。
2. **开销高**。SELinux 在系统调用与各子系统路径上密集挂 hook，几乎每次访问都进 MAC 引擎。Zhang 等人报告在 Linux 5.3 上仅开启 hook 就让 `open()` 延迟上升最多 **87%**。关键观察（图 2）：一次 `open()` 从进入内核到真正访问文件系统要过多个检查点，而在「粗粒度/全允许」策略下**只有最后一个决策点真正改变结果**，前面那些红框检查每次都被执行却从不改变结论。
3. **兼容性脆弱**。真实企业软件按 DAC 语义编写，SELinux 一 enforcing 就挂。论文举 Dell SDC（Storage Data Collector）：UNIX 权限全对，但 SELinux 的 type 策略挡住它访问启动与运行时需要的设备文件与系统目录，服务直接起不来，只有切 permissive 或禁用才恢复（图 3）。

**核心思路（§4）**：不去改进「全 mediate」的 MAC，而是换成**「声明式保护边界」**——框架只在部署方显式声明的 capability 集合 $C$ 上做强保护。形式化地（§4.1），每个 capability $c \in C$ 对应受保护资源集 $O_c \subseteq O$ 与敏感操作集 $A_c$；USEC 保证 $\bigcup_c O_c$ 上、经 $\bigcup_c A_c$ 中操作的访问被 mediate，**未声明的资源退回 DAC，USEC 零开销**。作者明确写出这条边界：目标不是完全 mediate，而是「对显式声明的高价值资源形成封闭保护边界」。

这个转向带来三重连锁收益：策略从「以进程/域为中心」变为「以资源为中心」，规则数量骤降；运行期开销随声明范围而非内核 mediate 面增长；未声明资源保持 DAC 语义，兼容性问题从「大面积」缩到「局部」。

## 核心设计

### 1. 资源中心策略模型（§4.2，图 4）
每条策略规则**锚定在一个资源描述符上**（文件路径前缀、设备节点、挂载点、socket endpoint），并列出允许的主体与操作。主体用 **identity bitmap** 表示，因此一条规则可以直接写成「允许带 AGENT 或 SECADMIN 位的进程写这个资源」，其余隐式拒绝。策略是**紧凑 JSON**，编译后产出 identity-bitmap 布局与一张紧凑规则表。

执行期语义很关键（图 4）：LSM hook 提取资源的**规范描述符**（绝对路径、设备标识、socket 元组），在规则表中查找；**有匹配规则才做 bitmap 与操作检查**，无匹配则整条链路直接退回 DAC。所以「厂商没在 JSON 里提过的资源」既不受约束，也不付代价。对受保护的文件对象，USEC 尽量按**内核对象状态**而不是用户可见名字来判断，因此 hard link / symlink / rename / fd 传递这些别名路径同样被覆盖（§4.1）。

### 2. 按需执行与 retained-hook bitmap（§4.3，图 5，表 1）
这是全文最核心的机制，流程是**编译期能力展开 + 运行期位图过滤**：

- 策略编译时，每个 capability 查**capability dictionary** 展开成 (i) TE 权限、(ii) 依赖的 mediate hook。例如 `FILE_READ` → 权限 `read/open/getattr` + hook `file_open, inode_permission, mmap_file, file_read, file_close`；`SOCK_CONNECT` → `socket_connect`；`PROC_FORK` → `task_create`。
- 所有 capability 的 hook 集合取**并集**，物化成一张**全局 hook 位图**（每位对应目标内核 hook 清单里的一项）。
- 运行期每个 hook 先做**常数时间成员测试**：位未置则立即返回、不进 MAC 引擎；位已置才调用 `check_usec_perm()`，查 UAVC 缓存 / 策略库。
- 映射是**内核感知**的：同一 capability 在不同内核版本/子系统下可能是不同 hook，因此维护 per-kernel hook inventory 并在物化位图前校验编译器的 hook 版本，版本不匹配就**拒绝编译**而不是静默用旧映射。
- 表 1 的例子把「保护文件完整性」展开为 `file_open`、`file_permission`（普通写路径）、`mmap_file`（内存映射写）、`inode_setattr`（元数据变更）、`inode_link`、`inode_rename`（别名相关更新）；`task_kill`、`socket_sendmsg` 不在集合内，被剪掉。作者强调剪枝是**能力展开的直接结果**，不是按 profile 手工挑选的优化。

### 3. 兼容性接口（§4.4，图 6，表 2）
两条要求：**opt-in + permissive 模式**、与 SELinux **完全可栈叠**。

- **hook 级不兼容的根治**：传统上 SELinux 等模块直接接在 LSM hook 点上，第三方加安全逻辑必须打补丁重编内核，prototype 或调用顺序不匹配就出隐性故障。USEC 在「系统执行」与「厂商代码」之间插一层**运行期 dispatcher**：LSM 把控制权交给 USEC，dispatcher 查 hook 映射表，有匹配就跑对应 hook 链，无匹配立即返回、LSM 继续默认行为。厂商注册时必须通过 `registration function` 校验参数列表、返回类型、函数指针与原 LSM 原型一致，不合格的 hook 被拒绝且永不生效。
- **状态隔离**：遵循上游 LSM stacking 的 blob 模型，自己维护 `struct usec_state` → 独立的 `usec_policy`、`upolicydb`、`usec_uavc`、`usidtab`，与 SELinux 的 `selinux_state / policydb / selinux_avc / sidtab` 一一对应但**不共享内存**。加载/更新 USEC 策略不影响 SELinux 的策略库与 AVC 缓存，反之亦然。
- **mount 路径的特殊处理**：老式 mount hook 仍共享 `fs_context.security` 字段，USEC 干脆**不往该字段写**，而是把自己 mount 选项记在按调用 task 索引的私有内核链表里，在 mount 完成时应用。
- **格式复用**：移植 SELinux 的策略层代码到重命名结构（`upolicydb`、`usidtab`），裁掉超出范围的特性，标签沿用 SELinux 约定与 xattr，因此已有 SELinux 部署可**增量引入 USEC**，磁盘标签方案不变。

### 4. 实现（§5）
五个组件：`usecd` / `libusec`（用户态策略管理）、`usecfs`（运行期策略注入内核接口）、LSM hooks、**UAVC**（USEC 专用 AVC）、策略引擎。可加载 LSM 模块、支持 stacking、复用 security blob 与 hook dispatch，不需要侵入式改内核子系统。

代码量：**内核新增 19,223 LoC**（18,765 行全新 + 458 行 `#ifdef CONFIG_SECURITY_USEC`）；**用户态 63,189 LoC**（permission-manager 37,787、usecpolicy 5,333、libusec 17,524、libsemanage 2,545）；**总计 82,412 LoC**。

## 关键证据

### 策略复杂度（§1，§6.1）
在 UOS V25 的实际部署策略上：USEC **11 个策略模块、949 KB 策略文件**；对应 SELinux 策略 **320 个模块、2.1 MB**。`file_contexts` 规则从 **5,428 降到 1,577**，`homedirs` 规则从 **408 降到 65**。在「等价安全需求」下，USEC 的策略代码行数**最多少 10×**。

### 运行开销（§6.2）
环境：HONOR NBLK-WAX9X 笔记本，AMD Ryzen 7 3700U（4 核 / 8 逻辑处理器），UOS Desktop 20 Professional，**Linux 4.19.0-amd64-desktop**，16 GB DDR4，512 GB Toshiba KXG60ZNV512G SSD。每个配置跑 **10 次**，报告均值、标准差与波动度。四组对照：SELinux、USEC、AppArmor、**LSM Disabled**（零开销基线），三者配置为**保护同一类资源、mediate 同一组高层操作**。

| 工作负载 | LSM Disabled | USEC | SELinux | AppArmor |
|---|---|---|---|---|
| UnixBench 综合指数（表 3） | 3,993.15 | −2.96% | −7.80%（3,681.53） | −3.21% |
| Filebench 五负载聚合（表 4） | — | −6.87% | −10.86% | −9.51% |
| Nginx 吞吐 req/s（表 5） | 96,357（推算） | 92,185.08（−4.32%，95.68%） | 84,748.05（−12.04%，87.96%） | 81,774.77（−15.13%，84.87%） |

细粒度数字：Filebench `webserver` USEC **88,908.51** vs 基线 91,029.30 vs SELinux 84,359.23；`fileserver` USEC **56,510.22** vs 基线 58,267.98 vs SELinux 53,391.44；fsync 密集的 `varmail` USEC **27,000.82** vs 基线 27,643.02、SELinux 24,334.93、AppArmor 25,715.50。Nginx 延迟：USEC **P50 3.569 ms / P99 12.140 ms**；SELinux **P50 3.710 / P99 12.990**；AppArmor P75 8.333、P90 9.526、P99 12.120（尾延迟最差）。

论文把 headline 表述为「相对 SELinux 降低 **3.4%–17.1%** 的运行开销」——这组区间跨 UnixBench（温和，因为 Dhrystone/Whetstone 这类 CPU 密集子项几乎不触发 MAC 路径）与 Nginx（最敏感）两端。作者也主动澄清了动机章的 87% 与自己的 7.8%–12% 之间的落差：87% 来自 Linux 5.3 上一个**远比现实更 MAC 密集**的压力设定，应视为上限而非普遍事实。

### 兼容性（§6.3）
- **Case 1：修复 SELinux 引起的失败**。用 `g_policy_template[MAX_ID_TYPE]` 模板表 + `APPID_TYPE` 条目，把 `@n` 占位符替换为 app identifier（如 DBus 名），自动生成 SELinux 兼容的 `.te` 片段并装入 `upolicydb`/`usidtab`。管理员只需通过管理 DBus 提供一个标识符。用 `net.poettering.Calculator` 测试服务验证：把 calculator 对象与 `d-feet`/`busctl`/`dbus-send` 主体写进 JSON，选 `readwrite` 或 `deny`，即可在不触发 SELinux 式失败的前提下保护私有文件与 DBus 接口。
- **Case 2：复用现存 SELinux 策略**。先 `DisableSecurity` 进 permissive，把编译好的 `usec_test.pp` 从 `/etc/selinux/targeted/policy/` 拷到 `/etc/usec/policy/`，用 `usec-policy-load` 加载（填充自己的 `upolicydb`/`usidtab`/`usec_uavc`），再 `EnableSecurity`。结论：被导入策略覆盖的对象上，两个模块的 allow/deny 结果**完全一致**，且栈叠不引入额外拒绝；其他对象 USEC 提前返回，交 DAC 与 SELinux 处理。

### 生产规模
**超过 210 家安全厂商**接入（含 QiAnXin、360、NSFOCUS），由 UAPP 生态（生态适配）协作推广；截至 2025 年初已在**超过 8,000,000 台企业端点**上部署，覆盖金融、能源、交通等关键基础设施客户。

## 隐含假设与批判性分析

1. **「等价安全需求」这一前提是整个评测的地基，也是最脆弱的一环**。§6.2 说三套 MAC 被配置为「保护同一类资源、mediate 同一组高层操作」，但**没有给出验证方法**——没有用攻击载荷测阻断率（而论文自己在 §8.1 引用的嵌入式固件研究显示，Smack 等在默认配置下**无法阻断** SELinux 能阻断的全部攻击阶段）。因此「USEC 提供 SELinux 级保护」这句话在证据上是**未闭合的**：策略行数少 10× 与开销低 §3–17%，这两条都可以在保护更弱的前提下成立。
2. **opt-in 模型把最大的风险留给了部署方**。§4.1 明说「不尝试自动推断缺失的安全关键资源；确保 $C$ 的完整性是部署方责任」。$C$ 一旦漏项，受保护资源之外的路径**完全没有 MAC**——这比 SELinux「过度 mediate 导致应用挂掉」是性质不同的问题：前者是**静默的漏洞**，后者是**可见的故障**。论文没有给出「如何审计 $C$ 是否完备」的任何机制（虽然 §3.1 提出了「自动化冲突/缺失规则检查」这一需求，§4 的实现里并没有对应的工具）。
3. **retained-hook 剪枝的正确性论证有一个隐含的封闭性假设**。整个机制依赖「capability 展开出的 hook 并集足以覆盖该 capability 的所有 mediate 点」。这个假设的正确性依赖 **capability dictionary 的完备性**，而 dictionary 是人工维护的（§5 承认「唯一的手工组件是不同内核版本/配置下的 capability-to-hook 绑定维护」）。所以安全边界实际上取决于一张**人工维护的字典表**，而不是某个可验证的证明——这正是 USEC 与形式化方法（如同批次 [[He-NeuroSymbolic-Verification-OSDI26]]）的路线差异。作者用「版本不匹配就拒绝编译」缓解了内核漂移问题，但缓解不了字典本身漏项。
4. **评测硬件与生产环境差异巨大**。全部开销数据来自一台 **AMD Ryzen 7 3700U 笔记本、16 GB DDR4、Linux 4.19**（2019 年的内核与移动端 CPU）。而宣称的部署是「800 万台企业端点 + 金融/能源/交通关键基础设施」。服务器侧的多路 EPYC/Xeon、NUMA、高频中断、以及现代内核（6.x 的 LSM 与 VFS 路径已有变化）下的开销特征**没有被测**。4.19 内核的选择本身也值得注意——它是 UOS 20 的基线，并非通用结论的载体。
5. **Filebench 结果的物理解释削弱了因果归因**。作者自己承认在 random write 与 single stream read 上，「USEC 与 AppArmor 的相对排序不够一致，且 LSM-disabled 基线并不总是明显高于 MAC 配置」——这被归因于文件系统内部行为、缓存、同步与 I/O 调度（§6.2）。这说明 6.87% vs 10.86% 的差异里，有相当部分**不是 MAC 机制本身的差异**。只有 Nginx 那条（4.32% vs 12.04%，且 P50/P99 同步变化）是相对干净的因果证据。
6. **策略兼容 ≠ 语义兼容**。Case 2 证明「同一 SELinux 二进制策略装入 USEC 后 allow/deny 一致」，但这只说明**策略引擎行为一致**；USEC 的默认路径是「无匹配规则就退回 DAC」，而 SELinux 的默认路径是「无 allow 则拒绝」。所以对**未被显式保护**的资源，两者行为相反——迁移后系统会**变宽松**。论文把这描述为「保持 DAC 语义、提升兼容性」，这在工程上合理，但在安全上是一次实质性的语义削弱，而论文没有量化「原 SELinux 策略中有多少 allow/deny 决策在 USEC 里退化为 DAC」。
7. **permissive / shadow 模式被列为兼容性设计，但没有给出评估**。§3.3 的需求里提出「learning 或 shadow-enforcement 模式，观察真实部署、报告 would-be denial」，§4.4 提到 permissive 模式用于验证策略，但 §6.3 的两个 case 都是「直接切 enforcing」，没有报告 shadow 模式下发现的策略缺陷数量或误报率——而这恰是 SELinux 落地时最耗人力的环节。

## 关联脉络

- **同一 LSM 生态的对照物**：SELinux（FLASK 模型、type enforcement + RBAC + MLS，本文的主要对照与**策略格式来源**）、AppArmor（pathname profile，更轻但表达力较弱，本文在 Nginx 上明显优于它）、Smack（嵌入式/IoT 简化版）、TOMOYO（调用历史域模型 + 路径策略）、Yama（补充性限制）。
- **LSM 框架本体**：Wright 等人的 LSM 论文（OSDI/ Security '02，hook 机制的原始设计）、上游 **LSM stacking** 模型（本文状态隔离的实现基础）。
- **虚拟化层的 MAC**：sHype（Xen hypervisor 级 MAC，STE + Chinese Wall）、**XSM/FLASK**（SELinux 式细粒度 MAC 进入 hypervisor 对象）、Shamon（TPM 度量 + 安全 VM 做分布式 MAC）、Win 等人的 MAC + VMI 组合。USEC 与它们在栈上位置不同（guest 内核内、资源中心、opt-in、本地执行），但共享「label-based + 参考监视器」的骨架。
- **开销归因的关键引用**：Zhang、Liu、Jaeger 的「Analyzing the overhead of file protection by Linux security modules」（ASIACCS'21），提供了 87% 这个数字，也是本文「大部分开销来自穿越与结论无关的通用 hook」这一论断的实证来源。
- **概念页**：[[Linux]]、[[Memory-Safety]]、[[eBPF]]（USEC 未用 eBPF，但其「用最小内核扩展实现策略可编程性」的取向与 eBPF 生态同构）。
- **同批次对照**：[[Mimesys-OSDI26]]（从资源使用轨迹还原可执行环境，与 USEC 的「资源描述符」在建模粒度上互补）、[[iLand-OSDI26]]（指令级插桩，与 USEC 的 hook 插桩点选择问题同源）、[[Acumen-OSDI26]] 与 [[Osprey-OSDI26]]（同属「在系统里划出一条显式的保护/信任边界」的思路，但用密码学而非访问控制实现）。
