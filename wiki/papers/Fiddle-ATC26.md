---
type: paper
title: 面向更快编辑-编译-运行周期的冷补丁技术
full_title: "Cold-Patching for Faster Edit-Compile-Run Cycles"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857125.pdf]]"
source_md: "[[3828523.3857125.md]]"
tags: [cold-patching, binary-rewriting, dynamic-linking, developer-tools, elf]
updated: 2026-11-29
---

# 面向更快编辑-编译-运行周期的冷补丁技术

> **原题**：Cold-Patching for Faster Edit-Compile-Run Cycles

## 核心问题与洞察

在 GCC、LLVM、Firefox、LibreOffice 等大型编译型软件中，开发者在调试、原型验证和探索代码库时高度依赖快速的“编辑-编译-运行”（edit-compile-run）循环。然而在大型项目中，即使仅修改单行代码，重新链接（linking）阶段仍需数秒乃至数百秒，且必须在磁盘上长期保留大量中间目标文件（`.o`、`.a`、`.dwo`、`.rlib` 等），这对 CPU、内存和磁盘空间受限的消费级或老旧机器尤其不友好（§1）。

现有热补丁（hot-patching）工具虽能绕过全量链接并在运行时注入修改，但必须处理复杂且易出错的运行时状态迁移（如结构体字段变更、全局静态变量同步、堆上枚举值语义破坏）以及非静态/长运行函数（如 `main`）无法打补丁的问题（§1.1、§6）。本文提出 **冷补丁（cold-patching）** 范式并实现工具 **Fiddle**：将热补丁的二进制重写技术应用于**程序启动前的离线阶段**，用户重启程序即可看到修改效果。冷补丁在保持与全量重链接语义等价（假设全局非静态对象类型不变且未启用 LTO）的同时，避免了热补丁的状态迁移难题，也摆脱了传统链接器在磁盘写入与内存占用上的瓶颈（§1.2）。

## 核心设计

Fiddle 通过 `fiddle patch exe o5.o o10.o -o exe.patched` 替代常规链接命令，核心架构围绕以下机制展开（§2）：

1. **双产物分离与启动时构造函数打补丁（§2.1）**：Fiddle 并不把新目标代码直接塞入原可执行文件，而是生成一个修改过动态链接器加载指令的 `exe.patched`，令其在启动时加载独立共享库 `exe.patcher.so`。`exe.patcher.so` 由修改后的目标文件（如 `o5.o`、`o10.o`）与自动生成的构造函数代码 `exe.patcher.c` 链接而成。程序启动时，构造函数将原可执行文件中对应函数的前导指令覆写为 13 字节跳转指令（§5.2.2）指向新函数，并将全局数据对象拷贝覆盖；若对象位于只读页，则捕获段错误后临时 `mprotect` 为可写再恢复权限。将补丁代码放入独立 `.so` 不仅天然保留 DWARF 调试信息查找，也使 `exe.patched` 本身在多次迭代中保持稳定。
2. **非导出符号动态化与防冲突（§2.2）**：绝大多数可执行文件出于性能和体积考虑不会将符号导出到 `.dynsym`（且 `-rdynamic` 开销大且无法暴露 `hidden` 可见性符号）。Fiddle 在生成 `exe.patched` 前，仅将修改单元与原可执行文件共享的符号从 `.symtab` 复制到 `.dynsym`（称为 dynamize；早期基于修改 NixOS `patchelf` 实现 `--dynamize-symbols`，后重写为内存占用更低的自研实现）。为避免动态化后的符号覆盖同名动态符号，Fiddle 为其分配 `.fiddle.dynamized...` 形式的全局唯一名称。
3. **跨单元符号消歧、指针一致性与静态函数处理（§2.3–§2.4）**：若多个编译单元存在同名全局符号，Fiddle 借助 DWARF 调试信息中的编译单元来源进行匹配；同时，动态链接器的符号抢占机制保证补丁单元内对全局对象的引用（如 `&bar`）自动解析到原可执行文件地址，确保指针地址一致。对于 `static` 及内联静态函数，因其只能通过同编译单元内的非静态函数间接调用，替换非静态入口函数即可自然覆盖。
4. **缓存优化与无中间文件迭代（§2.5）**：写入体积庞大的 `exe.patched` 是整个流程中最慢的一步。只要修改的编译单元与原 ELF 共享的符号集合不变，Fiddle 即可直接复用缓存的 `exe.patched`，仅重新链接轻量的 `exe.patcher.so`。同时，用户无需保留未修改单元的 `.o`/`.a` 文件即可完成增量补丁。
5. **生态扩展：Fiddlian 发行版与编译期值内省（§4）**：
   - **Fiddlian（§4.1）**：基于 Debian 构建的发行版变体，构建服务器为每个 Debian 软件包保留源码、各编译单元的编译命令与 ELF 产物。用户运行 `fiddle init /usr/bin/vim` 即可直接开始修改系统软件而无需从头编译；`fiddle build` 自动识别改动文件并对其所属软件包中的所有受影响可执行文件及共享库打冷补丁；`fiddle dehydrate` / `rehydrate` 支持将修改导出/还原为轻量文本补丁。
   - **值内省工具（§4.2）**：借助 Fiddle 提供的快速周期，作者鼓励直接编译打印逻辑以避免 GDB 常见的 `optimized out` 错误，并提供了基于 DWARF 类型信息的 `PRETTY_PRINT(expr)` 宏及可视化原型工具 **FiddView**（图 1）。

## 关键证据

作者在 3 台不同档次的机器上评估了 4 个带调试符号的大型项目——GCC（修改 `c/c-parser.cc`）、LLVM（修改 `clang/lib/Lex/Preprocessor.cpp`）、Firefox（修改 `js/src/jsmath.cpp`）和 LibreOffice（修改 `sc/source/core/data/drawpage.cxx`），取三次运行最优值，对比基线为 GNU `ld` 2.44 与高性能并发链接器 `mold` 2.37.1（§3，基线结果保守地未计入重建 `.a` 静态归档的时间）：

- **硬件配置（§3）**：Machine A（Core i9-13900 / 64 GiB RAM）、Machine B（Core i7-6820HQ / 32 GiB RAM）、Machine C（二手市场约 100 美元的 Core i5-2520M / 8 GiB RAM）。
- **链接与端到端提速（表 1）**：
  - 在资源受限的 Machine C 上编译链接 LLVM 时，GNU `ld` 直接发生 OOM，`mold` 耗时 256.5 s，而 `fiddle cached` 仅需 2.1 s（链接时间减少 99%，编译+链接总时间减少 96%）；在 Machine A 和 B 上，LLVM 的 `fiddle cached` 链接时间分别从 `mold` 的 2.8 s 和 39.3 s 降至 0.6 s（提速 78%）和 3.6 s（提速 90%）。
  - 在 Firefox 上，`fiddle cached` 相比 `mold` 将链接耗时在 A/B/C 三台机器上分别压低了 81%（1.1 s 降至 0.2 s）、89%（4.9 s 降至 0.5 s）和 96%（23.1 s 降至 0.8 s），总周期缩短 28%–68%。
  - 在 GCC 与 LibreOffice 上，`fiddle cached` 相对 `mold` 同样实现 50%–92% 的链接时间削减（耗时 0.1–0.4 s）。
- **磁盘空间节省（表 2）**：删除 `.o`、`.a`、`.dwo` 和 `.rlib` 中间目标文件后，GCC（总计 9.1 GiB）节省 41.5%，LLVM（149.2 GiB）节省 14.9%，Firefox（31.0 GiB）节省 29.1%，LibreOffice（31.3 GiB）节省高达 64.3%。
- **运行时开销（§5.1）**：在每轮外层循环都跨编译单元调用被补丁 `add` 函数的极端微基准测试（100 亿次循环）中，启动耗时为原程序的 1.2×，运行耗时为 1.5×；而在真实 `vim` 文本替换基准测试中，补丁位于最热函数 `utfc_ptr2len` 所在编译单元时运行耗时为 1.08×，补丁非热点编译单元时开销不可测。
- **实际应用案例（§4.3）**：作者已使用 Fiddle 定制 `ncdu` 和 `evince` 快捷键、修复 `mutt` 长 URL 换行断行问题、为 `evince` 增加演示文稿/文档自动检测，并在低功耗笔记本上为 GCC 原型开发新编译警告。

## 隐含假设与批判性分析

1. **首次非缓存补丁收益有限（§5.3、表 1）**：首次运行 `fiddle` 时需要改写并写出完整的 `exe.patched`，在 Machine A 的全部 4 个项目上耗时均略高于 `mold`（如 LLVM 为 4.2 s 对比 2.8 s，Firefox 为 1.9 s 对比 1.1 s）。Fiddle 的性能优势高度依赖于“在同一批编译单元上反复调试修改”的使用模式。
2. **语义等价性的结构性边界（§5.2）**：
   - **不支持 LTO**：Link-Time Optimization 打破了编译单元间的局部性假设，Fiddle 会对 LTO 目标文件直接报错拒绝（作者指出交互式调试场景通常本就关闭 LTO）。
   - **全局非静态对象类型不可变**：若跨编译单元共享的结构体、全局对象类型布局发生变更，单单元冷补丁会破坏内存布局一致性。
   - **`.text` 末尾小函数与地址敏感代码**：若 `.text` 节末尾最后一个函数小于 13 字节且后接非 16 字节对齐的节，13 字节跳转指令可能越界（当前仅检测并提示重编译）；内联汇编或读取 `jmp_buf` / 原始 PC 的代码也会因补丁函数执行地址变化而表现不同。
3. **生态依赖与分发成本（§4.1）**：Fiddlian 虽免除了用户侧从头构建的成本，但把构建元数据（源码、每文件编译参数及符号记录）的存储与维护负担转移到了发行版构建服务器侧，对于闭源或非 Debian 打包体系的任意构建系统仍需用户自行集成。

## 关联脉络

- 概念脉络：[[Cold-Patching]]、[[Hot-Patching]]、[[Binary-Rewriting]]、[[Dynamic-Linking]]
- 相关系统与工具：[[mold]]、[[GNU-ld]]、[[patchelf]]、[[Ksplice]]、[[zpoline]]、[[DWARF]]、[[GCC]]、[[LLVM]]
