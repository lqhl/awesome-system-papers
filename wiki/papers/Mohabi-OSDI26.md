---
type: paper
title: Mohabi：把 Firefox 的 SpiderMonkey 从浏览器中拆分出来并用 SFI 沙箱化
full_title: "Mohabi: Disaggregating and Sandboxing the Firefox JavaScript Engine"
venue: OSDI
year: 2026
source_pdf: "[[osdi26-sharma.pdf]]"
source_md: "[[osdi26-sharma.md]]"
tags: [sfi, sandboxing, javascript-engine, jit, compartmentalization, web-browser]
updated: 2026-11-30
---

# Mohabi：把 Firefox 的 SpiderMonkey 从浏览器中拆分出来并用 SFI 沙箱化

> **原题**：Mohabi: Disaggregating and Sandboxing the Firefox JavaScript Engine

## 核心问题与洞察

JS 引擎是浏览器 renderer 中内存安全漏洞的稳定源头，而**语言级类型系统救不了它**：真正出问题的往往不是解释器或编译器源码，而是**运行时生成的代码**——JIT 的区间分析一旦判错，就会生成省略边界检查的不安全代码（§1）。因此 Rust 式的类型安全对此无效。浏览器厂商的实际妥协是**关掉 JIT**（Apple Lockdown Mode、Edge Enhanced Security Mode、Android Advanced Protection Mode），代价是 SpiderMonkey 上 JIT 带来 **3.5×–7×** 的加速（§1）；而且这不彻底——Chrome 2025 年的 12 个 JS 引擎 exploit 里有 **5 个**关掉 JIT 也拦不住，另一项研究在 Edge 增强安全模式所用的解释器里找到 **23 个** RCE 漏洞。

进程级隔离在这里不可行：JS 引擎与 DOM 引擎、事件循环等子系统耦合极紧，每次交互都过一次 IPC 的开销不可接受（§2）。学术界此前的 JIT 沙箱工作（NaClJIT、RockJIT、NoJITsu）只沙箱化**独立 JS shell**，不处理分层 JIT（SpiderMonkey 有 **9 个**代码执行引擎）和生产浏览器的拆分问题；工业界的 V8 Ubercage 与 Safari JITCage 都是**部分** SFI，至今被反复绕过（Ubercage 累计 **150+** 个 bug，§7.4）。

**核心洞察**（§3）是三条「现代浏览器的结构性事实」让进程内沙箱成为可能：
1. **站点隔离已经存在**（Site Isolation / Fission）：一个站点的进程里不含其它站点的秘密，因此只需 **write-only 沙箱**——不必限制读，只要禁止沙箱内代码写到沙箱外，就足以阻断提权。
2. **所有 JIT 共享同一个指令发射后端**（MacroAssembler 的 x86-64 backend），且该后端长期稳定（SpiderMonkey 的这个后端上次大改是 10 年前）。它天然是所有 JIT 优化的**收窄点（choke point）**，在这里插 SFI 检查可以无视上层的 IR 与优化差异。
3. **浏览器自动生成胶水代码**：WebIDL → 绑定层代码生成器是唯一必经之路，改生成器即可给所有跨边界数据加净化检查，从而防 confused-deputy 攻击。

## 核心设计

### 1. 拆分（disaggregation，§4）：把「共享什么」编码进类型
拆分的目标是让 SpiderMonkey 独立编译成带私有 libc 的库、在自己的沙箱内存里运行，同时把必须共享的部分形式化。作者的关键判断是：Firefox 十万级函数里，跨边界的模式只有少数几种重复套路，因此可以造类型解决，而不用逐点改。

- **split-allocation 类型**（§4.2）：一个逻辑对象被拆到两处——部分字段放沙箱内（允许沙箱代码写），部分字段留在沙箱外（保完整性）。典型用例是 GC 根类型 `Rooted<T>`（图 2）：移动式 GC 必须能改 `ptr` 字段以搬迁 JS 对象，但绝不能改 LIFO 链表指针。同类的 `Heap<T>` 也迁移过来，这些类型被应用到浏览器中**数千个**位置。
- **sandboxed reflector 类型**（§4.3）：改 WebIDL 代码生成器，为 1,075+ 个自动生成的 DOM reflector 类型生成「沙箱感知」版本；首次实例化时自动把暴露给 JS 的浏览器函数注册为合法回调。理论最大回调数 **15,700**（每个 reflector 类型至少实例化一次时）。
- **stub library 生成器**（§4.4）：JSAPI 暴露 **2,250 个**函数，Firefox 里的引用点还要多一个数量级。生成器把每个符号的调用静态解析到一个 **springboard**（进沙箱时切栈、保存 callee-saved 寄存器、设置保留寄存器），配一张运行期填充的间接跳转表；反向用 **trampoline**。
- **virtual trampoline / virtual springboard 类型**（§4.5）：解决 vtable 由 C++ 编译器自动填充、无法显式注册回调的问题（Promise 的 `JobQueue`、Proxy、外部 DOM 字符串、GC tracing 等约 **20 个** JSAPI 类）。
- **DOM pointer table**（§4.6）：绑定层自动生成净化代码，把沙箱传来的 `void*` 换成 `MC::OpaquePointer<void*>`，用指针表 + 类型检查 + 引用计数校验（图 4）。

### 2. 沙箱（MH-LFI，§5）：为「大内存 + JIT」重做的 SFI
六条硬性要求（§5）排除了几乎所有现存工具链：不能有 4 GiB 上限（ArrayBuffer/Wasm 需要）、要支持并发 JIT 代码生成、要支持二进制验证、要用**原生 ABI**（不能用 sandbox-relative 偏移，否则 retrofit 极难）、不能依赖硬件扩展、不能 hard-fork 编译器。

MH-LFI 建立在 LFI 之上，是一个作用于汇编输出的**独立重写器**（§5.4）。方案要点：
- 三个保留寄存器：**r14** 沙箱基址、**r15** 掩码、**r11** scratch。沙箱连续、二次幂大小且同幂对齐，Mohabi 用 **256 GiB**（§5.1）。
- **数据访问策略**：所有写前先算有效地址到 scratch、掩掉高位（限制到 256 GiB）、再加 64 位基址；`%rsp` 每次更新时即校验指向沙箱内存，靠前后 guard region 让溢出立刻 fault。
- **控制流策略**：间接跳转前做同样的掩码，并额外**强制 bundling**——每条（宏）指令必须落在单个 **32 字节** bundle 内，掩码把目标低 5 位置零，从而不可能跳到指令中间；`ret` 改写成 pop-maskjump（直接掩栈上的返回地址会被并发线程改写）。
- **系统调用策略**：syscall 全部改写成对可信 runtime 的函数调用，只放行不影响沙箱的子集。
- **优化**（§5.3）：prefix padding（用 `cs` 段前缀摊掉 NOP，最多 5 个避免解码开销）、用未使用的 **GS 段**做 TLS（原先走 runtime 调用在浏览器里极慢）、必要时用 `pext` 代替 `and` 以保留 flags。合计带来 **6%–8%** 提速（图 9）。
- **编译器补丁只有约 600 行**，新 tripe `x86_64_mohabi-linux-musl`；项目从 LLVM 19 迁到 LLVM 22 只花了不到 3 天（§5.4）——这是对「不 hard-fork 编译器」这一目标最直接的证明。

### 3. JIT 沙箱（§6）：确定性与代码页更新的两难
改 MASM 的 x86-64 后端：把 r14/r15 标为不可分配、改写访存与间接控制流、插 bundle 对齐 NOP；因为 SpiderMonkey 的 JIT 自己用 r11 做 scratch，这里改为 JIT 与 SFI 共用。另外要**把 JIT 生成的常量与代码分离**：浮点常量、重定位表若留在可执行页会成为 gadget，解决办法是把常量放在 32 字节 bundle 的第 1–31 字节、第 0 字节固定为 `HLT`。

**Dual Mapping**（§6.2）是本文最实用的工程技巧。安全更新代码页的标准三步（RW→改→validator 全页复查→RX）在多线程下极慢，作者改为：可写时在沙箱外建立指向同一物理页的**影子映射**；可信 runtime 调用把沙箱内页设为只读 → 只通过影子映射写入新代码并**只验证新代码** → 恢复可执行。页权限变更从 3 次降到 2 次，验证范围从整页降到增量——作者说这一步把「安全代码更新的开销从翻倍降到可忽略」。

**验证器不只是合规检查，它抓到了真 bug**（§6.3）：① Wasm/JS JIT 未填满的执行页用 `0x00` 填充，会解码成 `addb %al,(%rax)`，违反隔离，改为用 `0xcc` 填充；② 某些地方 JIT 绕过 MASM 直接用底层汇编发间接跳转，**漏掉了掩码**；③ Wasm 的 trap 恢复会保存/恢复它用过的寄存器，等于允许不可信代码恢复 `r14` 沙箱基址。三例都是验证器发现的。

## 关键证据

测试环境：Intel Raptor Lake i9-13900K、32 GiB、Ubuntu 24.04 / Linux 6.14，Firefox ESR-115，浏览器与 JS 基准绑两个隔离核、固定 2.2 GHz、关超线程（§7）。

- **端到端浏览器开销（表 2，§7.1）**：Speedometer 3.1 上 **24.43%**，JetStream 2.2 上 **24.82%**（各 15 次运行取中位数）。作者强调这在「关掉 JIT 换部分安全」的路线面前是很划算的交换；日常站点（YouTube、Reddit）无感。逐项拆解（图 5）显示**后向边控制流检查是主要开销来源**。
- **MH-LFI 的 SFI 开销（图 6，§7.2）**：在 NaCl 可支持的 SPEC 2017 子集上，同为 4 GiB 沙箱且读写都受限时，MH-LFI 为 **6.6%** 而 NaCl 为 **22.3%**；Mohabi 实际用法（大内存 + write-only）只要 **5.9%**。作者据此称其为「目前最快的 x86-64 SFI 工具链」。
- **对比前人（图 8，§9）**：NaClJIT 开销 **51%–60%**，RockJIT **14%**（但只有 4 GiB 且是 2015 年前的单 JIT V8），Ubercage 约 **1%** 但是不完整的部分方案。
- **TCB 对比（§7.3）**：未沙箱的 SpiderMonkey 约 **784,000 行**（约 50% 是 JIT 编译器与 Wasm 运行时，全部在 TCB 内），外加所有运行期生成的代码；Mohabi 的 TCB 是 MH-LFI runtime **6,200 行 C** + validator **991 行 C**（依赖 Fadec 的 **1,894 行**生成的编码查找表 + 1,276 行 C）+ 边界净化层 **650 行 C++ 定义 + 80 行 C++**。
- **安全性论证（§7.3）**：逐项覆盖代码指针劫持（前/后向）、覆写可执行内存、JIT spray、并发线程 TOCTOU、危险 syscall；并分析 2026 年 4 月 Anthropic **Mythos LLM** 在 Firefox 一次性报出的一批 SpiderMonkey bug（JIT、GC、inline cache、JS runtime 各一例），结论是 Mohabi 都能把破坏限制在沙箱内，只剩边界检查缺失导致的 confused-deputy 路径。
- **编译器合规**：改后的 AOT 与 JIT 编译器分别通过 **LLVM 与 SpiderMonkey 的全部测试**（§1）。artifact 已开源于 UT-Security/jitsbx-root。

## 隐含假设与批判性分析

1. **「边界净化完整」是最大的未证前提，作者自己承认没做到**：§8 明确说当前数据净化层「只实现了有限的边界检查，尚未覆盖完整 JSAPI」，并指出这条边界**在设计时并非为隔离而生**——暴露底层接口、大量隐式信任的共享数据结构。这意味着 24.43% 的开销买到的是一半保证：沙箱内内存破坏被关住，但把一个伪造的 DOM 指针送进 Firefox 的 confused-deputy 通道仍然敞着。相较之下 Ubercage 的 150+ bug 中相当一部分恰恰源于此类净化缺失——Mohabi 走的是同一条钢丝，只是边界选得更窄、更可自动生成。
2. **站点隔离是 write-only 沙箱的前提，这是个外部依赖而非系统保证**：整篇的读不设防依据是「本进程无其它站点秘密」（§3）。一旦部署形态变化（同一进程承载多个站点的非隔离模式、扩展进程、或把 JS 引擎用于非浏览器宿主如 Node 式 embedding），write-only 假设失效，必须退回读写都限制的模式——那时开销曲线是否仍在 24% 量级，论文没有对应数据。
3. **只做了 x86-64**：§8 承认 ARM64/RISC-V 未覆盖，而 Firefox 在移动端正是 ARM64 为主。虽然 RISC 定长编码理论上更适合 SFI，但「4 GiB 之外的大沙箱」在那些 ISA 上同样没有现成方案，等于把最难的部分留给未来工作。
4. **评测口径的可比性有限**：作者自己承认与 NaClJIT/RockJIT 无法做严格 apples-to-apples（引擎版本、基准套件、浏览器版本都在演化），只能给「大致趋势」（图 8 脚注）。SPEC 上 5.9%/6.6% 与浏览器上 24% 的落差也说明：**SFI 的真实成本高度依赖工作负载的间接跳转密度**，SPEC 这类基准对浏览器代表性有限。
5. **JIT 相关的性能与安全张力未完全展开**：TLS 改 GS 段、r11 共用、`pext` 保 flags 都是针对 x86-64 寄存器紧张的补丁，且 JIT 侧因不保留 r11 而**增加了寄存器压力**——对寄存器敏感的优化型 JIT 层级（Ion 一类的寄存器分配）可能有未被基准捕捉的溢出代价。
6. **「sound」的强度依赖验证器正确性**：验证器本身是 991 行 C + 生成的解码表，作者提到 SFI runtime 与 validator 已被前人形式化验证过（RockSalt、WaVe 等），但本文并未验证自己的版本，Fadec 解码器也只是一个「快」的第三方实现。解码器出错 = 验证器静默放行。

## 关联脉络

- **同一条研究线**：LFI（本文 rewriter 的基础）、Segue & ColorGuard（本文多项优化的来源）、RockSalt（x86 SFI 的经典）、WaVe / 「Доверяй, но проверяй」（SFI runtime 与 validator 的可验证性）、Retrofitting fine-grain isolation in the Firefox renderer（同一作者群在 renderer 内做 SFI 的前作，其类型系统思路在本文 §4.6 复用）。
- **被取代的对手**：NaClJIT（首次沙箱化 JIT，但 51%–60% 开销、4 GiB 上限）、RockJIT（细粒度 CFI，14%，但只针对单 JIT 的独立 V8）、NoJITsu（用 Intel MPK 分池，非完整 SFI）、Ubercage（V8 部分沙箱，约 1% 开销但 150+ bypass）、JITCage / Gigacage（Safari 的部分缓解，全部可绕）。
- **概念关联**：[[Memory-Safety]]（本文正是「类型系统之外的第二条路」的强论证）、[[Static-Program-Analysis]]（二进制验证器与 bundle 校验属于静态检查的工程化形态）、[[Formal-Verification]]（前人已验证 SFI runtime/validator，本文未做）。
- **同批次相关**：[[muUSB-OSDI26]] 用「录制-重放」把驱动从内核 TCB 中剥离，Mohabi 用「拆分 + SFI」把 JS 引擎从浏览器 TCB 中剥离——两者共同点是**通过重划隔离边界来消灭大段不可信代码**；[[Lamprou-Semisolates-OSDI26]] 关心的是不透明组件的副作用，与 Mohabi 关注的「不可信组件能写到哪里」恰好是同一问题的两端；[[Janus-OSDI26]] 与 [[NestedSEV-OSDI26]] 则在虚拟化层做类似的边界重划。
