---
type: paper
title: "HybridMesh：软硬协同加速 service mesh 入口网关"
full_title: "HybridMesh: A Hardware-software Hybrid Approach for Accelerating Service Mesh Ingress"
venue: NSDI
year: 2026
source_pdf: "[[nsdi2026-you.pdf]]"
source_md: "[[nsdi2026-you.md]]"
tags: [service-mesh, ingress-gateway, smartnic, ebpf, hardware-offload]
updated: 2026-11-30
---

# HybridMesh：软硬协同加速 service mesh 入口网关

> **原题**：HybridMesh: A Hardware-software Hybrid Approach for Accelerating Service Mesh Ingress

## 核心问题与洞察

关于 service mesh 的开销，既有研究几乎都在打 sidecar，本文把镜头转向被忽略的**入口网关**：它是外部流量的**唯一**入口，集中处理全部外部包，并且承担比 sidecar 更广的路由与流量管理策略集（§2.2）。作者在 Istio 上量出的代价很刺眼（图 2，100 并发连接、8 个 Nginx pod、用内核态 sidecar 隔离掉 sidecar 开销）：**即便只有一条 URL 匹配策略，吞吐也掉 4.3×**；5K RPS 下平均延迟涨 1.5×；把策略加到 **256 条**，吞吐掉 6.5×、延迟涨 18×。更关键的一条是图 2(c)：在 1K RPS 下，没有网关时优化 sidecar 能把尾延迟降下来，**一旦引入网关，尾延迟回到 25.66 ms**——网关处的拥塞导致 head-of-line blocking，直接吃掉了 sidecar 优化的全部收益。而处理 128 条规则就让它占掉 **40% 以上 CPU**。

用 `perf` 拆 Istio ingress 的 CPU 周期（表 1），两个根因浮出水面：**流量分析 39.22%**（报文解析 + L3/L4 匹配 + 正则式 L7 匹配），下游/上游处理各约 5.6%、5.96%，流量管理只有 8.78%。也就是说，**网关近四成算力花在「这个包该去哪个服务」这件事上，而真正做流量管理只用了不到一成**。

第二个根因是**转发路径**（§2.2「Complex forwarding path」）：网关跑在独立 pod 里、连到根命名空间的虚拟交换机，于是入向要穿虚拟交换机 + 两次网络栈（root ns、gateway ns），出向到 endpoint pod 又要穿虚拟交换机 + 每个 pod ns 的两次网络栈，响应再镜像一遍。既有的 eBPF sidecar 优化只能治第二段，**第一段（NIC → 网关）无人处理**。

**核心洞察是「按任务性质切分，而不是把整个网关搬走」**。表 1 已经把网关拆成 compute-intensive（流量分析）与 control-intensive（TCP/IP 会话管理、缓冲、错误处理）两类。作者先证伪了「全卸载」这条路：把 HAProxy 整体放到 SmartNIC 上跑，相比放主机 **吞吐掉约 30%**（10,502 → 7,203 RPS，表 2），因为 BlueField-2 的 ARM 核太弱。所以正确做法是**只把 compute-intensive 的分析下沉到 NIC，把 control-intensive 的会话与策略留在 CPU**，两者靠每包 6 字节元数据对接。

## 核心设计

### 1. HM NIC stack：五步流水（§3.2，图 3/4）
1. **AP 匹配**：同一租户下的多个服务常共享同一 IP:port，作者把它定义为 **access point（AP）**。AP 检测器实现在 SmartNIC 的**可编程交换 ASIC** 上，线速查表；不匹配任何 AP 的包直接交还节点内核栈（不进快路径）。
2. **TLS 解密**：用 **kTLS 的 `TLS_HW_mode`** 卸载对称加解密。握手仍由节点内核完成，完成后驱动把会话密钥与 TLS 连接元数据下发到 AP 检测器，由后者按连接识别目标包、用 crypto 加速器线速解密，这样后面的 dispatcher 才能看到明文 payload。
3. **AP-aware RSS**：按 AP 把包分配给**预定义的核集合**；集合内新连接轮转分配，同一连接的后续包**绑定同一核**以保证亲和性与 cache 命中。这让核分配可以按 AP 的流量体量或优先级来定。
4. **服务匹配**：dispatcher 按 AP 专属策略从载荷里抽 L7 字段（HTTP 的 host/path/自定义 header；也支持按字节偏移与 key-value 模式解析 UDP 等其他文本协议）。正则匹配**不占核**——放进每 dispatcher 的 job 队列，由硬件加速器批量处理后回传 policy ID。
5. **元数据嵌入**：把结果压成 **6 字节**写进包的目的 MAC 字段，三个字段：**service ID、subset ID、policy ID**。选 DMAC 是因为改它**不需要重算校验和**、且语义确定易校验——原始 DMAC 必须是本节点 MAC，否则丢包。任一 ID 若为 "out-of-policy"（NIC 侧判断不出），节点栈回落到软件处理。

### 2. HM Tunnel：两段路径各治一次（§3.3，图 5）
跑在内核态、由三支 eBPF 程序组成（§4）：
- **元数据搬家**（XDP）：L2 头在内核会被剥掉，用户态的节点栈看不到 DMAC，所以 HMT 先把它**搬到载荷里一个策略定义的偏移**（如 HTTP 的 user-agent 或自定义字段），再交给内核协议栈。
- **接口合并**（TC + SR-IOV）：在节点命名空间里多挂一个**不带 IP 的 VF**，直连 NIC stack；HMT 把它与 `eth0` 当作**一个逻辑接口**统一管理，在两者 Rx/Tx 队列之间搬运带元数据的包。于是节点栈既能通过 VF 与 NIC stack 直连（绕开虚拟交换机），又保留 eth0 到虚拟交换机的连通性。
- **socket 重定向**（`SK_MSG`）：节点栈与 endpoint pod 建连时，HMT 抓住两端 socket 描述符，**在数据被切成包之前**就把数据直接重定向到 pod 的 socket，彻底跳过网络栈与虚拟交换机。跨节点的包则回到 NIC stack 经合并后的接口发出。

### 3. HM node stack：只做流量管理（§3.4，图 6）
用 **HAProxy** 扩出来，加一组自定义 HTTP filter：读出 6 字节元数据 → 选 endpoint pod、取 IP/port → 按 policy ID 执行流量管理。**这一层完全不重复做流量分析**，这是相对所有既有方案的关键差异。示例策略（§5.6，图 10）：**熔断**（限 50 个活跃连接，超了返回 HTTP 503 而不是在 NIC 丢包，做到优雅拒绝）、**加权负载均衡**（canary：4 s 时下发 7:3，9 s 时全切到 V2，切换期间的误路由由节点栈补正）、镜像。

**策略热更新**（§3.4）：节点栈监视 service mesh 控制面的 ingress 策略事件（service 签名 + endpoint 池），变化时或收到 out-of-policy 元数据时重新编译，经**持久 DMA 连接**（`policy-push` / `state-pull`）推给 NIC 侧的 controller，无需重启数据面。

## 关键证据

测试床（§5.1）：**两台物理机**（client / server），各 2 颗 Intel Xeon Silver（每颗 20 虚拟核）、64 GB；client 用 ConnectX-5，server 装 **BlueField-2** 跑 HybridMesh 原型，两者 **40 GbE 直连**；server 上 Istio on Kubernetes，1 个 Kubernetes service、**8 个 endpoint pod**（各 1 核，跑简单 web server），client 用 `wrk2` 压 HTTP；sidecar 全部换成内核态版本以隔离网关开销；网关 CPU 限制在 1–16 核。

- **端到端吞吐（§5.2，图 7a）**：直连 pod 的基线是 **63K RPS**。HybridMesh 用 **4 核就到基线的 85%**，5 核以上到 **96.6%**，相对其他网关最高 **4.4×**；Istio 与 Nginx **即便给 16 核也只到基线的 42% 以下**——这个水平只相当于 HybridMesh 用 2 核。
- **延迟（§5.2，图 7b）**：10K RPS、网关各 2 核（Istio 的默认配置）时，P50 **快 2×**、P90 **快 1.6×**；加压到 20K RPS 时 Istio 与 Nginx 直接撑不住，HybridMesh 仍有 **中位 1.1 ms / 尾 1.7 ms**。
- **流量分析加速 vs CPU 侧优化（§5.3，图 8a）**：拿 Envoy + **Hyperscan**（1000 条 path/host 策略，记 EV_HS）对 Envoy + HybridMesh 元数据（EV_HM），同等核数下 **EV_HM 吞吐是 2× 以上**。原因很具体：网关用的 L7 字段都很**短**，Hyperscan 对长串的优化用不上；而硬件加速器并行匹配与串长无关。更能说明问题的是 **wildcard（`.*`）模式让 EV_HS 再掉最多 50%**，而 EV_HM **完全不受模式复杂度影响**。
- **HMT 的独立贡献（§5.3，图 8b/c）**：20K RPS 下开 HMT 带来 **+20% 吞吐、-10% 延迟**；内核态 CPU（`sys`）**降约 25%**——正好对应对齐掉的那几次内核栈穿越与虚拟交换机处理。
- **连接维度（§5.4，图 9a）**：1K 并发连接下 Istio 用 2 核是 **75.39 ms**，即便给 20 核仍有 **28 ms**；HybridMesh 2 核 **3.26 ms**，4 核在 1K 连接下 **<2 ms**。
- **策略维度（§5.4，图 9b/c）**：Istio 2 核在 128 条策略时不到 14K RPS、1K 条时掉到 5.6K；给 20 核在 1K 条时也只有 18K。HybridMesh 2 核在 1K 条策略下 **25.3K RPS（比 Istio 高 4.4×）**，4 核 **60K RPS（比用 5 倍核的 Istio 高 3.3×）**。CPU 占用比 Istio **低 10× 到 34×**，且 Istio 的用户态 CPU 随策略数**线性增长**、HybridMesh 基本持平。
- **SmartNIC 核数（§5.4，图 9d）**：混合与全卸载两版吞吐都随 S-core 数线性上升；但 **<2 个 S-core 时 HybridMesh 打不过 Istio**（dispatcher 仍需管理正则 job，控制逻辑卡住了）。4 个 S-core 就能超过 8 核 Istio，8 个 S-core 差距更大。全卸载版（HM_F）比混合版差，因为它还要在 S-core 上跑节点栈与 TCP/IP；但它不占 CPU 核，8 S-core 时仍比 8 核 Istio 快 2×。
- **成本与能效（§5.5，表 3，1K 条策略）**：以软件网关（Istio 20 核，100W）归一化。全卸载版价格 0.825、功耗 0.585、吞吐 0.87 → 成本效益 **1.06×**、能效 **1.49×**；混合版（4 核 + SmartNIC）价格 0.921、功耗 0.738、吞吐 2.1 → 成本效益 **2.3×**、能效 **2.87×**。

## 隐含假设与批判性分析

1. **4.4× 这个数字建立在「基线很差」之上**：Istio 用 16 核只到直连基线的 42%，而且 20 核下 1K 连接仍有 28 ms 延迟（§5.4）——这不只是「网关架构开销」，也包含 Istio 自身实现的低效。论文没有对照「经过调优的 Envoy/Nginx 配置」或「多副本横向扩展的网关」，而 §2.3 只用一句「横向扩展不解决根本问题」带过。**读者无法区分「硬件卸载赢了」与「基线没调好」。**
2. **核数口径不对等**：HybridMesh 拿到的是 4 个 x86 核 **加** 8 个 ARM 核 **加** 正则加速器 **加** crypto 加速器；软件基线拿的是 20 个 x86 核。表 3 的成本模型直接把混合版按 4/20 折价、再叠加 SmartNIC 零售价（引用自一家转售商的价格页），既没算 ARM 核与加速器的机会成本，也没算空闲功耗与 DVFS。**「2.3× 成本效益」是列表价算术，不是实测 TCO。**
3. **表 3 与 §5.4 的吞吐自相矛盾**：表 3 把软件网关在 1K 策略下的吞吐归一化为 **1K RPS**，而 §5.4 图 9b 里 20 核 Istio 在 1K 策略下是 **18K RPS**。两者差了 18 倍。比值（2.1 : 1）也许仍是那次测量的真实比值，但绝对值不可对齐，说明表格做过某种归一化而未交代——对一个用来支撑 TCO 结论的表，这是硬伤。
4. **收益区间很窄，且是二维的**：<2 个 S-core 打不过 Istio（§5.4），意味着至少需要 4 个 S-core 才划算；同时 §6 自己承认 ARM 核在高连接 churn 或突发下会成为**第一瓶颈**，NIC 内部 PCIe 通路也可能成为限制。也就是说「SmartNIC 卸载」的收益窗口是「S-core 够多、CPU 核受限、策略多」三者同时成立时才打开，论文没有给出这个相图，也没测「策略多 + 连接 churn 高」同时发生的场景。
5. **把元数据写进 DMAC 是安全上的关键让步**：节点栈信任这 6 字节来决定**服务、子集、策略**——这是入口网关最要害的决策。校验方式只是「原始 DMAC 必须等于本节点 MAC」。任何能控制 L2 路径的一方（同交换机上的租户、被攻陷的 VF、ARP 欺骗）都可能伪造元数据把流量导向错误的服务或**绕过 policy ID 对应的熔断/镜像策略**。这是一篇 NSDI 论文在入口安全组件上应当分析而未分析的风险。
6. **元数据还要改写应用载荷**：HMT 把它插进「策略为该服务定义的偏移」——例如 HTTP 的 user-agent 字段。这等于**在包内篡改应用层内容**，依赖每种协议都有可用的空隙；对签名、校验、或严格解析 user-agent 的上游是个隐患，论文只给了「附录里有细节」。
7. **只测了 HTTP/1.x**：gRPC / HTTP/2 / QUIC 全是未来工作（§6），而 HTTP/2 的**连接多路复用**会造成一个连接里混着不同服务的请求流——AP-aware RSS 的「同一连接绑同一核」与「按 AP 分核」都会失效，dispatcher 需要 framer 重建流。这是 service mesh 的主流协议，缺失它让结论的适用范围明显收窄。
8. **mTLS 没测**：service mesh 默认开 strict mTLS，每跳都要验证对端证书，而证书校验是 control-intensive 任务、被明确留在 CPU 侧。kTLS 只卸载对称加解密、且只覆盖能用 `TLS_HW_mode` 的密码套件。论文没有给出 mTLS 开启后的端到端数字，而这可能是真实部署里最先吃掉省下来的 CPU 的部分。
9. **测试床太小且是单节点**：2 台机器、1 个 service、8 个 pod（全在同节点）、40 GbE 直连、无真实网络与丢包、无多租户噪声。§2.2 反复强调的「跨节点上游路径」在实测里根本没被走到，只有文字描述。这也让 HMT 的 +20% 收益落在一个对它最有利的环境——本机虚拟交换机开销占比最高的场景。
10. **没有失败与变更路径的量化**：策略热更新的 DMA 通道只给了 canary 的 4 s / 9 s 墙钟时间点，没有给 policy-push 的延迟、批量更新期间的丢包/误路由率、也测了 out-of-policy 回落到软件时的性能（这条回落路径可能是攻击面：制造无法匹配的包即可把负载推向 CPU）。

## 关联脉络

- **service mesh 优化谱系**：Cilium mesh、Istio Ambient 走「把 sidecar 挪进内核、只在需要 L7 时才起用户态代理」的软件路线；本文走硬件路线，并且明确指出**只优化 sidecar 不够**——网关是集中点，HOL blocking 会把 sidecar 的收益整段吃掉（图 2c 是这条论断最有力的证据）。这个「集中点比分布式点更值得优化」的判断可以推广到任何分层数据面。
- **SmartNIC 卸载谱系**（表 4）：Speedo（HW-only，只做 L3/L4 dispatch）、FlatProxy（HW-only，硬件 sidecar，需改内核）、QingNiao（Hybrid，L3–L7，但**需要改应用协议**）。HybridMesh 的差异点被归纳为「L3–L7 分发 + 路径优化 + 流量管理 + 对应用透明」四项俱全。这与 [[Programmable-Data-Plane]] 里「哪些功能该下沉到可编程硬件、哪些必须留在通用核」的经典分界完全一致：**有状态、要缓冲、要发错误响应的事留在 CPU**。
- **技术构件归属**：AP 检测器跑在可编程交换 ASIC 上，与 [[Intel-Tofino]] 一类可编程交换芯片的使用方式同族（[[P4]] 式 match-action 流水）；正则与 crypto 走 DOCA 加速器；隧道侧用 XDP + TC + `SK_MSG` 三支 [[eBPF]] 程序（其中接口合并靠 SR-IOV VF + TC 队列搬运，socket 直连靠 `SK_MSG` 在切包前重定向）。这套组合是「用户态数据面绕过内核但仍对应用透明」的一个完整样本，可对照 [[In-Network-Computing]] 里其他在网计算形态。
- **与同批工作的关系**：[[Net-P4ct-NSDI26]] 把 WAN 带宽公平与 QoS 下沉到 P4 交换机，与本篇同属「把网络功能搬到可编程硬件」；差别是它处理的是**统计型、无状态**的带宽分配，而本篇要处理 **L7 语义 + 每包打标 + 有状态流量管理**，因此必须做混合切分。[[MuView-NSDI26]] 则把观测面搬到 IPU——三篇合起来说明「靠近网卡的可编程算力」正在被同时用于转发、策略与观测三条路径。
- **与微服务侧研究的互补**：[[Slowpoke-NSDI26]] 的吞吐模型把每个服务当作一个资源约束项；如果网关本身成为新的约束项，就需要把它作为一个服务纳入调用图——当前实现没有这么做。[[Galileo-NSDI26]] 关心的是尾延迟对扰动的敏感度，而网关 HOL blocking 正是一种把局部拥塞放大成全局尾延迟的机制，属于它那套扰动模型里未被显式建模的一类来源。
- **可复用的判据**：本文最有迁移价值的方法不是 6 字节元数据这个具体技巧，而是**「先测一次全卸载，用它证伪『整体搬走』，再据任务性质切分」**这条设计流程。表 2 那个 30% 的性能倒退是整个设计的前提，而多数卸载类工作会跳过这一步直接假设「硬件更快」。
