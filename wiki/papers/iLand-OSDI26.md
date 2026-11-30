---
type: paper
title: iLand：在无 JIT 的 iOS 沙箱里做指令级动态二进制插桩
full_title: "iLand: An Instruction-Level Dynamic Binary Instrumentation framework for iOS"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-xie-kaitao.pdf]]"
source_md: "[[osdi26-xie-kaitao.md]]"
tags: [dynamic-binary-instrumentation, ios, arm64, sandbox, app-vetting]
updated: 2026-11-30
---

# iLand：在无 JIT 的 iOS 沙箱里做指令级动态二进制插桩

> **原题**：iLand: An Instruction-Level Dynamic Binary Instrumentation framework for iOS

## 核心问题与洞察

App Store 应用基本闭源，iOS 上的动态分析价值极高，但 Apple 的沙箱从两个方向堵死了传统路线（§2.1）：**强制代码签名**由 AMFI 在运行时校验，检测到未签名/被改/被注入的代码就 `SIGKILL`；**运行时硬化**禁止 JIT 与加载未签名库——用 RWX 内存需要 `com.apple.security.cs.allow-jit`，加载未签名库需要 `com.apple.security.cs.disable-library-validation`，两者都是 Apple 私有的 entitlement，第三方无法声明。

现存的替代路径都不可持续（§1，§2.1，表 1）：

- **越狱 + 代码注入**：公开越狱最多到 **iOS 16**（2022 年），**iOS 17 及以后没有可用越狱**；且越狱环境本身会让 app 走不同代码路径，损害结论的外部效度。
- **重打包（repackaging）**：解包 IPA、注入 dylib、改 load commands、重签名。只能做到 **API 级**而非指令级插桩，且破坏二进制完整性，同样会被应用检测。

论文因此主张一条**不依赖越狱**的路线：做真正的 DBI。但传统 DBI（Pin、DynamoRIO、Valgrind、Dyninst）无法移植到 iOS，原因有两层：

1. **架构层**：常规 DBI 的 Code Cache 必须是 **RWX**（图 1），沙箱直接禁止。
2. **资源层**：手机上跑全系统解释不现实。iOS 把所有系统库聚合成 **Dyld Shared Cache（DSC）**，被每个 app 进程映射共享。iPhone 15 / iOS 17（均 2023 年发布）上 DSC 占 **3.3 GB**，而设备只有 **6 GB** RAM；DBI 要为 guest 的 DSC 另行分配大块区域同时保留自己的 DSC 映射，很快触发 iOS 的 OOM killer **Jetsam**（表 2）。

**两个核心决策（§3）**：

- 用**翻译 + 解释**替代 JIT：把 Arm64 指令翻译成预定义**微操作（µ-op）**，由**预编译的原子执行单元**在 **RX 内存**上解释。原始代码与 IR 都放在只读内存，合规；翻译是 **AOT** 的，可反复使用，也回避了「运行时代码生成」这一红线。
- **application-only emulation**：只解释 app 自己的代码，**系统库原生执行**。这既避免了解释 3.3 GB 的 DSC，又把视频解码、密码学这类 CPU 密集任务交给原生实现。副作用是引入了常规 DBI 不存在的难题——**N→I（native→interpreter）回跳**：库代码是不可变的，运行时又不能生成可执行代码，那怎么在库返回到 app 代码/callback 到 app 代码时**夺回控制权**？

## 核心设计

### 1. IR 与 µ-op：用 O(n)+O(m) 避开组合爆炸（§4.1，图 3）
每条 IR = **16-bit opcode** + 可选操作数。opcode 就是对应 µ-op 在解释器代码段中的**偏移**。一条原生指令通常拆成三条 µ-op：
1. `µMOV_src`：把源寄存器搬到固定的保留源寄存器 `X_µsrc`；
2. `µOP`：执行原指令语义，结果放进固定的保留目的寄存器 `X_µdst`（如 `µADD`、`µLDR`）；
3. `µMOV_dst`（有条件）：从 `X_µdst` 搬回真正的目的寄存器。

这个「把寄存器搬运与运算解耦」的设计是全文最漂亮的一处工程取舍：复杂度和空间都是 $O(n) + O(m)$，而不是 $O(n \cdot m^x)$（$n$ 为助记符数、$m$ 为寄存器数、$x$ 为单指令最大寄存器操作数）。具体收益：`MOV` 从 **1,024 种可能形态压缩到 64 个可复用单元**。带立即数的指令把立即值**编码进 IR 操作数字段**，并用 `µLDR_opnd` 代替 `µMOV_src`，从而不增加 µ-op 种类。

最终 µ-op 集合是 **6,709 个手写汇编执行单元，合计 ≤ 128 KB**，覆盖 Arm64 助记符与操作数的所有组合（Arm64 有 **60+** 通用助记符与 **380+** SIMD 助记符）。

### 2. 选择性寄存器保留：x10–x15（§4.2）
只保留 **x10–x15** 用于模拟，其余寄存器由 guest 直接使用；guest 访问保留寄存器时透明重定向到 **TLS 中的每线程寄存器影子**。这个选择基于对 Apple 工具链编译的 Mach-O 二进制的实测约定分析：`x0–x7` 传参与返回、`x8` 大结构返回（AAPCS64）、`x16` 系统调用号与 `__stub` 长跳、`x17` 是 `objc_msgSend` 的 dispatch 寄存器、`x20` 是 Swift 方法上下文指针、`x20–x28` caller-saved、`x29–x31` 是 FP/LR/SP。选 x10–x15 同时满足两点：**与 iOS 运行时约定冲突最小**（采样中利用率可忽略），且**连续编号**便于 SIMD 操作（如 `LD1 x10-x13, [x15]`）并兼容 ARMv8.4 向量指令要求。

### 3. 无状态控制流管理（§6.2，图 5）
直接分支在**翻译期**解析目标并把 IR 位置编码进操作数；间接分支在**运行期**取寄存器值后经 `Table_IR_offset` 查表。

真正困难的 N→I 由 **trampoline** 解决：每条 guest 指令在 `Section_tpl` 里都有一个对应的 trampoline，因此「从 native 转到 guest 地址 $Addr_x$」在语义上等价于「从 native 转到 iLand 里的 $Tramp_x$」。每个 `Tramp_x` 只有**两条指令**：

```
stp x15, lr, [sp, #-0x10]
bl  L_stub_page
```

先把 x15 与 lr 压栈，然后跳到 stub 页；stub 页的代码用 **LR + TPL Data Page 里的数据**重建出 $Addr$，再跳到统一入口启动解释器循环。关键性质是**无状态**：不需要额外的 per-call 状态，也不覆写任何寄存器，因此适配各种调用约定。

空间上靠**共享页**：每个 trampoline 页组是**3 个代码页 + 1 个数据页**（图 5），相同颜色的页在物理上复用。所以 `Section_tpl` 的虚拟地址空间很大，但**物理内存消耗很小**，且代码永远不可变（合规）。每个 trampoline 定长，于是 $Addr_x \leftrightarrow Tramp_x$ 的转换可以用**位运算**而不是查表。

`pthread_create` 是标准例子：解释器识别原生返回地址 $Addr_{ret}$ 与 `start_routine` 参数 $Addr_{start\_routine}$，两者都替换成 trampoline 地址。返回后调用线程在 $IR\_offset_{ret}$ 恢复解释，新线程在 $IR\_offset_{start\_routine}$ 开始解释。

### 4. 三层机制捕获全部 N→I（§6.3）
application-only emulation 需要处理的路径远不止返回地址与函数指针参数，还包括 C++ 虚函数、ObjC 消息与运行时操作（类创建、method swizzling）、ObjC block、Swift witness table、以及栈展开（异常处理）。

- **静态分析驱动的初始化优化**：iLand 定制 loader 在 app 启动**之前**做三件事——按 ASLR 重定位信息识别数据段中的代码指针并修正（未识别的落到信号兜底，只影响性能不影响正确性）；对系统库里 `extern` 修饰的全局函数指针做专门处理；**ObjC 预初始化**——在类注册前把所有 ObjC 方法函数指针换成 trampoline 包装器。
- **运行期拦截**：拦截外部 C/C++/ObjC/Swift 函数调用，替换返回地址、函数指针参数、ObjC block 参数。栈展开需特殊处理——instrument libunwind 的私有函数指针，使其能识别 trampoline 点并正确回溯。
- **信号兜底 + 复制内存布局**：iLand 保留 guest 原始的只读代码段。若某个 N→I 未被捕获，控制流会进入原只读代码区触发 `SIGSEGV`/`SIGBUS`，iLand 用 POSIX 信号处理夺回控制。代价惨重（**比原生慢最多 1000 倍**），只作兜底。不过信号处理本身带**惰性优化**：每次信号里用 `X0`（`this` 指针）与 vtable 元数据解析出 C++ 虚表指针、按 ObjC 对象布局识别 hybrid callback 模式，一次性开销换来后续调用的最优路径。
- **解释库代码作为最后手段**：在库频繁回调 guest 的场景（典型是 `libswiftcore`，Swift 对象的变长元数据里含大量压缩函数指针，无法静态枚举所有 callback 目标），iLand 干脆把该库也解释掉，以规避信号风暴。

### 5. 虚拟环境管理（§7）
- **文件系统虚拟化**：guest 的 sandbox 由 data container 与 bundle container 组成。data container 直接复用 iLand 自己的（iLand 不在其中存数据）；bundle container 被重定向到私有 app group 路径下的干净目录，靠拦截所有文件相关库调用与系统调用实现路径劫持。
- **进程内隔离内存**：guest 被加载到指定内存区。iOS app 访问内存有三条路——库 API（如 `mach_vm_read`）、SVC（Mach syscall）、访存指令（`LDR`）。前两条靠拦截库调用与 syscall 覆盖；第三条**刻意不覆盖**（虽然执行单元已扩展该能力，默认关闭以保性能），理由是 iLand 自身内存被聚成一段连续区域、位于 guest 视图区域的**更低虚拟地址**且中间留了随机空隙，guest 用裸 load/store 探测不可用地址通常会触发 `SIGSEGV` 而终止。

### 6. 实现与经验性优化（§8）
**300+ KLOC** C++/ObjC，含 **6,709 个**手写汇编执行单元（每个通常 1–3 条汇编），交叉编译成 iOS 动态框架。三处刻意的「用空间换延迟」：立即数专用 µ-op（省一次内存读）、高频寄存器操作专用 µ-op（如 `STP X29,X30,[SP,#-0x10]!` 在函数序言里极常见，专用单元省两次寄存器搬运）、**trampoline 预计算**（把预计算的 trampoline 编码进 `BL`/`BLR` 的操作数，把多次访问的运算降为一次内存读）。

## 关键证据

### 性能（§9.2，表 4）
SPEC CPU 2017（v1.1.7，在 M1 Pro 上交叉编译到 iOS；原 19 个基准中排除 11 个——8 个用 Fortran 无法过 iOS 工具链、3 个无法在 iOS 上原生执行，剩 8 个），输入用缩小规模的 **train** 而非 ref，并在相邻测试间留足冷却时间以防降频。Valgrind 与 iLand 都在**不插桩**状态下测。

| 系统 | 相对原生执行时间 | 平台 |
|---|---|---|
| Valgrind 3.24.0（作者自移植到 iOS） | **5–10×** | iPhone X / iOS 16.7.7 + Palera1n v2.0（越狱） |
| iLand | **15–90×** | 同上（无需越狱） |
| qemu-jit | — | 对照 |
| qemu-tci | **100–600×** | ECS |

结论：iLand 比 Valgrind 慢一个量级（可解释——Valgrind 执行 JIT 出来的原生指令，iLand 解释 µ-op 且没有 RWX），但相对另一个**解释器**基线 qemu-tci 有 **5–15×** 优势（尤其在浮点基准上），摘要里表述为「**10× speedup over qemu-tci**」。这个优势来自紧凑的解释循环：dispatch 头只有三条指令（从 X12 取 opcode、与执行单元基址相加、跳转）。

### 插桩能力（§9.3，表 5）
三个维度：指令级、库调用级、系统调用级，外加「插桩透明性」。只有 DBI 类工具与 QEMU 能同时做到三维；QEMU 虽能力等价但**不支持闭源 iOS**；Valgrind 即使在越狱下也受内存限制只能支持基本功能的 GUI 应用；Pin **不支持 Arm64**。与静态二进制插桩（SBI）比：iLand 可在**任意指令**处无长度约束地插桩，而 E9Patch 在特定指令序列上失败、**ARMore 对超过 256 MB 的二进制失败**。与 iOS 生态的 Frida / Cydia Substrate 比：Substrate 的 inline hook 需要若干指令的空间且只在越狱设备上工作；Frida 依赖重打包，只能做到基于 GOT 修改的库调用 hook，**不支持 syscall 拦截**。

### 真实兼容性（§9.4，附录表 A.1）
iPhone 14 Pro / **iOS 17.3.1**（当时无公开越狱），2025 年 4 月美国 App Store Top Free 榜单取 **64 个** app，用 `trolldecrypt` 解密。二进制规模 **40–400 MB**，覆盖 **16 个**类别。

- **49 个（77%）** 核心功能完整可用：包括登录、浏览、搜索、视频。Gmail 登录与浏览邮件正常；YouTube 视频流畅无卡顿；X、Threads、Discord 登录与实时刷帖正常。定性上 49 个可用 app 手动测试时**无可感知延迟**——因为 UI 渲染与媒体解码都由原生系统库完成，这正是 application-only emulation 的红利。
- **11 个**部分功能丢失（典型表现：检测到环境异常拒绝登录）。
- **4 个**异常终止（典型：watchdog 超时）。
- 合计 **60 个**达到可用于后续分析的可用状态。

失败归因很具体：**主要是 app 检测到 iLand 的监控**。一个典型例子是某 app 尝试删除自己 bundle 目录下的文件——这在真实 iOS 上被禁止并会失败，但在 iLand 的虚拟化环境里**成功了**，导致后续执行行为分叉。

### App 审查研究（§9.5，表 6、表 7）
在 iLand 上实现指令级动态追踪插件，采集四类互补证据：二进制中的静态 SVC 指令、运行期实际执行的 SVC 与系统调用（含参数）、运行期 `dlsym` 参数、以及**跳入 DSC 中非导入符号的间接跳转**（先滤掉已导入符号与已知 callback，再解析剩余目标）。

- **60 个** app 中 **24 个**二进制里嵌了 SVC，共 **2,914 处**。
- **15 个** app 用文件系统相关 syscall（如 `SYS_lstat64`、`SYS_unlink`）访问系统目录。
- 间接跳转侧：滤掉 **1,078 个**合理调用（Swift 元数据访问器、ObjC callback 等）后人工验证剩余目标，识别出 **13 个（21%）** app 调用私有 API。其中 `SecTaskCopyValueForEntitlement` 与 `iokit_user_client_trap` 是 **reject API**——作者专门写了一个调用这些 API 的测试 app 上传 TestFlight，确认其中 **2 个**调用被自动审查明确拒绝。
- **15 个（25%）** app 用**直接 SVC 调用**偷偷采集敏感信息（例如用 `SYS_open`/`SYS_read` 读 `/private/var/containers/...` 下某个意外含设备指纹的系统文件）。这是论文声称的**新发现**。
- 揭示的四种规避手段（§2.3，均由 iLand 实际观测到）：**运行期拼接符号名 + `dlsym`**（App_a，top 40，把 `SecTaskCopyVa` 与 `lueForEntitlement` 拼成 `NSString` 再解析）；**内联汇编直接发 SVC** 调用与 `_dyld_get_shared_cache_range` 等价的 `SYS_shared_region_check_np`（App_b，top 50）；**在 DSC 里搜索 `SVC RET` gadget**（如 `mach_msg_trap` 的第二、三条指令）并构造 ROP 链合成调用点（App_c，top 10）；**用 SVC 调 `SYS_open`/`SYS_write` 在磁盘上生成二进制再 `dlopen`**（App_d，top 60，作者判断这是越狱检测——生成的二进制无有效签名，只有沙箱被绕过的设备上 `dlopen` 才会成功）。
- 动机三分类：**(A) 设备指纹**（跨账号跨 app 追踪）、**(B) 环境证明与反篡改**（如 `SYS_csops` 取签名信息，或用 `vm_region` 枚举注入代码，或对比「语义等价的 API 与 syscall」结果来检测 API 被打桩）、**(C) 性能/能力收益**（使用未文档化的低层接口）。作者判定 (A)(B) 对用户构成隐私风险，(C) 则给 app 自身带来跨 OS 版本升级的稳定性风险。
- 一个尖锐的发现：`SecTaskCopy*` 三个 C API 是 reject API、会被 TestFlight 自动审查拒绝，但**功能等价的 `SYS_csops` syscall 却绕过了审查**。syscall 路线之所以隐蔽，一是系统调用号通过**寄存器**传递、静态分析难见，二是一条 syscall 是否可疑**取决于参数**（`SYS_open` 打开沙箱内路径是良性的，尝试打开系统目录才可疑）。

## 隐含假设与批判性分析

1. **性能数字与「可用性」之间存在张力**。15–90× 的减速，而 §9.4 说 49 个 app「手动测试时无可感知延迟」。这两者能同时成立，靠的是 application-only emulation 把 UI 渲染与媒体解码留在原生路径——也就是说，**被解释的只是 app 自己的业务代码，而那部分通常很短**（启动、网络回调、状态机）。但这也意味着 iLand 对**计算密集的 app 逻辑**（图像处理、自定义编解码、端上推理、游戏引擎）几乎不可用，论文的 64 个 app 恰好都是「UI + 网络」型。这个适用边界没有被明确陈述。
2. **「透明」的失败被轻描淡写地归因于「app 检测到监控」**。11 个部分失效 + 4 个终止，共 15/64 ≈ **23%**。作者承认典型案例是「app 删自己 bundle 下的文件在真实 iOS 上会失败，在 iLand 里成功了」。这不是「app 恶意反分析」，而是 **iLand 的虚拟化语义不忠实**——它把一次**应该失败的操作变成了成功**。这个 bug 类的根因是文件系统虚拟化没有模拟 iOS 的只读 bundle 保护。把它归为「检测到监控」并说「如何找到并隐藏痕迹超出本文范围」，实际上**把一个正确性缺陷定义成了外部问题**。
3. **AOT 翻译 + 解密 IPA 的供应链假设**。§8 明说「app 主二进制在 App Store 分发后统一加密」，研究者需要 `trolldecrypt` 或 `decrypt.day` 之类工具或公开渠道拿**已解密的 IPA**。这有两个后果：其一，iLand 的可用性依赖于**灰产解密渠道**，而不是一个自洽的技术路径；其二，AOT 翻译所有二进制（主二进制 + 内嵌 framework）意味着**每个 app 都要离线批处理**，这排除了「装个 iLand 就能现场分析任意 app」的使用模式。论文没有讨论翻译耗时。
4. **信号兜底的成本（1000×）实际上定义了正确性边界**。三层机制里，只有前两层是「正常工作」，第三层是「出问题时能力还在但性能崩了」。而 §6.3 又说 Swift witness table「多样性使得静态枚举所有 callback 目标不可行」，于是 `libswiftcore` 只能整库解释。这意味着**Swift 生态越重、性能越差**——但 iOS 上 Swift 已是主流语言，64 个 app 里 Swift 占比论文没给。这是一个可能随时间恶化的架构性风险。
5. **App 审查结论的样本量与外部效度**。60 个 app 来自 2025 年 4 月的美国 Top Free 榜，都是**免费榜前列**——这类 app 的商业模式（广告、追踪）本身就更倾向于采集设备指纹，因此「21% 调用私有 API、25% 用 SVC 采集信息」这两个比例**不能外推到整个 App Store**。另外，「私有 API」的判定依赖作者人工验证，而论文自己指出「Apple 既不公布权威的私有 API 清单，也不说明究竟哪些调用会触发拒绝」——所以 13 这个数字的定义边界是作者自己划的。
6. **覆盖率问题被明确承认但未缓解**。§9.5 的 Limitation 说「与其他动态分析一样，实现完整路径覆盖很难」，实验里靠**手工完成注册与登录流程**来驱动深层逻辑。这意味着 21% 与 25% 是**下界**，且下界的紧度取决于人工走了多深——不可复现。作者提出「按前作 [15] 的做法用强制执行（forced execution）提升覆盖率」，但没有实现。
7. **一个未被讨论的威胁模型转移**。iLand 作为「标准沙箱 iOS app」运行，即它自己不越狱。但它要**执行另一个 app 的代码**（哪怕是解释执行），并虚拟化文件系统与内存。论文没有说明 Apple 的**运行时硬化是否会把「解释执行另一个 app 的代码」本身视为违规**——技术上它不生成代码，合规；但政策上 App Store 审核是否接受这样一个「通用 app 模拟器」是另一回事。以 Alibaba 的三位作者身份看，这更像是内部安全研究工具而非可分发的产品。

## 关联脉络

- **DBI 正统血脉**：Valgrind（本文自移植到 iOS 作为唯一可比的 DBI 基线）、Pin（PLDI'05，本文指出其**不支持 Arm64**）、DynamoRIO、Dyninst、DBILL、Instrew；D'Antras 等人的 ARM 低开销 DBT、SPIRE 的间接分支重定向、VBIW，正是 iLand 在「间接控制流」上要解决的问题域。
- **解释器 / 模拟器路线**：QEMU（TCI 后端是效率对照）、Bochs、DECAF、NVBit（GPU DBI）、以及 Trinity（OSDI'22）——Trinity 与 iLand 共享「移动端模拟必须剥离重活」的哲学（Trinity 投影图形，iLand 把系统库留在原生）。
- **iOS 生态的具体对手**：Cydia Substrate（越狱 + inline hook）、Dobby（多平台 hook 框架）、fishhook（Mach-O 符号重绑定）、Frida（重打包 + GOT hook）；SBI 侧的 E9Patch（本文实测其在特定指令序列上失败）、ARMore（Security'23，对 >256 MB 二进制失败）。
- **iOS 安全分析前作**：iRiS（CCS'15，私有 API 滥用审查，也是「用强制执行提升覆盖率」建议的来源）、PiOS（NDSS'11）、CydiOS（ISSTA'23）、Tang 等人的网络服务审查（Security'20）、MAD-iOS（非越狱设备漏洞分析）、越狱检测有效性研究（Kellner 等，EuroS&P'19）。
- **运行时基础设施**：Apple 开源 **dyld**（loader 直接构建其上，并调用私有的 `notifyObjCMapped` 与 `_dyld_find_unwind_sections`）、**libobjc**、**libunwind**、**AMFI**、以及 JetSam OOM killer。
- **概念页**：[[Fuzzing]]、[[Static-Program-Analysis]]、[[Memory-Safety]]、[[LLVM]]、[[Linux]]；同批次的 [[USEC-OSDI26]]（同样在「内核/平台的强制机制」边缘做取舍，但方向是访问控制而非插桩）、[[Mimesys-OSDI26]]（同样需要「观测真实执行」但目标是合成负载）、[[Incr-OSDI26]]（重执行加速，与 iLand 的 AOT 翻译 + 解释在「用预计算换运行时开销」上同构）。
