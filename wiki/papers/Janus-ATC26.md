---
type: paper
title: JANUS：面向机密云服务的实用负载均衡架构
full_title: "JANUS: Practical Load Balancing for Confidential Cloud Services"
venue: ATC
year: 2026
source_pdf: "[[3828523.3857052.pdf]]"
source_md: "[[3828523.3857052.md]]"
tags: [confidential-computing, tee, remote-attestation, tls, load-balancing, delegated-credentials]
updated: 2026-11-29
---

# JANUS：面向机密云服务的实用负载均衡架构

> **原题**：JANUS: Practical Load Balancing for Confidential Cloud Services

## 核心问题与洞察

机密计算（Confidential Computing）通过 Intel SGX/TDX、AMD SEV-SNP、ARM CCA 与 NVIDIA Confidential GPU 等硬件级 [[Confidential-Computing|TEE]]，使第三方云上的敏感负载免受不可信 Hypervisor 与 OS 窥探。然而，现有将远程证明（Remote-Attestation）绑定至 TLS 的方案（如 `RA-TLS`、`RA+TLS`、`HTTPA/2`、`Oak`）均隐含「客户端直连单一受证服务器」的假设，无法直接适配现代云服务普遍采用的「**前端负载均衡器 + 弹性后端服务器池**」架构（§1, §2.2）：

1. **逐连接证明开销高昂**：每次客户端建连都生成新的 TEE Quote 并经 Attestation Service（AS）校验，将 85–100 ms 甚至秒级的证明延迟直接打入客户端首包关键路径（§6.2）。
2. **多后端身份与证书签发不可扩展**：在重定向模式下，若为动态扩缩的每个后端向公共 CA 申请独立 X.509 证书，将遭遇 CA 速率限制与约 7.0 s 的 ACME 签发延迟（表 1）；若改用私有 CA，则要求客户端带外安装受信任根证书；若共享前端长期私钥，则会破坏密钥机密性（§4.3）。
3. **协议与生态兼容性差**：修改 TLS 握手扩展或在其上嵌套自定义应用层/加密信道（如 `HTTPA/2`、`OHTTP+KMS`、`Oak`）往往要求定制客户端，无法直接运行在未经修改的标准浏览器与现行 PKI 体系中（§1, §6.4）。

**核心洞察**：将「面向客户端的单一服务身份与外部证明」同「后端服务器池的动态准入与身份投影」解耦（§4.1）。由一个代码极简、同样运行在 TEE 中的**前端**持有唯一的 CA 签发 X.509 证书（证书扩展中嵌入 AS 签名的证明 JWT），并在**后端注册时**对其执行一次性的远程证明；随后借助标准化的 **RFC 9345 Delegated Credentials (DC)** 将前端的受证 TLS 身份短期授权给后端池，从而在不修改 TLS 协议的前提下将耗时的 CA 签发与 TEE 证明彻底移出客户端建连关键路径，同时支持代理（Proxy）与重定向（Redirection）两种标准负载均衡模式。

---

## 核心设计

Janus 由运行在 TEE 中的前端（Frontend）、运行应用逻辑的 TEE 后端池（Backend Pool）、标准证书颁发机构（CA）与证明服务（AS）共同构成（图 1），核心流程分为三个阶段（§4）：

### 1. 前端启动与持久化（§4.2, 图 2）
- **TEE-TLS 密码学绑定**：前端启动时在 TEE 内部生成 TLS 密钥对，并将公钥的 SHA-256 摘要写入 TEE 证明 Quote 的 `REPORTDATA` 字段（此阶段无需外部 nonce，因为 TEE 内随机生成的新鲜密钥对本身可防跨实例重放，而连接新鲜性与前向保密由后续 TLS 握手保证）。
- **双根信任合并签发**：前端将 Quote 提交给 AS 获取包含代码度量（如 `MRENCLAVE`）、平台版本与 `REPORTDATA` 的签名 JWT；随后构造 ACME CSR，参照 IETF LAMPS 草案将 AS JWT 嵌入 X.509 证书扩展（若启用重定向模式，还需附带 RFC 9345 的 `DelegationUsage` 扩展），由公共 CA 签发为整个云服务的唯一对外 TLS 身份。
- **状态封装（Sealing）与高可用**：前端将证书、JWT 与私钥通过 TEE Sealing 机制加密落盘。崩溃或重启时仅需同一物理机上的相同 TEE 度量直接解封恢复，无需重新向 AS 证明或向 CA 申请证书，且已签发给后端的所有 DC 依然有效（§4.2）。此外，前端不包含任何业务应用逻辑，TCB 极小且代码开源可审计；需要更高可用性时，可在标准 L4 TCP 负载均衡器后部署多个独立前端（§4.5）。

### 2. 后端一次性注册与 DC 身份投影（§4.3, 图 3）
- **带挑战的注册证明**：新后端上线时在 TEE 内生成新鲜 TLS 密钥对，向前端索取挑战 nonce，并将 `Hash(nonce || pubkey)` 写入自身 Quote 的 `REPORTDATA`，随 CSR 一并提交前端。前端核验 nonce 新鲜性并调用 AS 完成 Quote 校验，此开销仅在后端入池时发生一次。
- **双负载均衡模式适配**：
  - **代理模式（Proxy Mode）**：注册至此完成，前端掌握所有已证明后端的 TLS 与 TEE 信息。
  - **重定向模式（Redirection Mode）**：前端在本地直接用自身私钥为后端公钥签发短期有效的 **RFC 9345 Delegated Credential（DC，最长 7 天）**，连同前端证书一并下发给后端。该操作仅需一次本地 ECDSA 签名（0.03 ms），完全绕过 CA。
- **弹性缩容与异常处置**：下线后端无需显式吊销证书，停止续签 DC 等待其短周期自然过期即可；若发现后端被攻破，前端立即将其移出路由池并停签 DC；前端证书续期时主动为在役后端重签 DC。

### 3. 客户端建连与 AS 公钥缓存（§4.4, 图 4）
- **前端校验四步曲**：客户端与前端 TEE 建立标准 TLS 1.3 连接时依次完成：（1）校验标准 PKI 证书链；（2）提取证书扩展中的 JWT 并用 AS 公钥验签；（3）核对 JWT 中 `REPORTDATA` 与前端证书公钥 SHA-256 一致；（4）依据本地信任策略校验 TEE 代码度量与平台版本。
- **双模式数据路径**：
  - **代理模式（图 4a）**：前端通过已建立或新建的内部 TEE-to-TEE TLS 连接将请求转发至选定后端，对客户端透明。
  - **重定向模式（图 4b）**：前端返回目标后端地址，客户端直接向后端 TEE 发起第二次 TLS 握手。后端在 TLS 1.3 `Certificate` 消息中携带前端证书与自身 DC，客户端仅需用已验证的前端公钥校验 DC 签名即可将信任锚定回现有 PKI，无需对后端再次查验 JWT 或联系 AS，前端完全退出数据面。
- **AS 签名公钥缓存**：客户端在首次建连后缓存（或预置主流云厂商的）AS 签名公钥，使后续连接的客户端验证完全在本地完成，不产生额外 AS 网络往返。

### 4. 原型实现（§5）
- 前端基于 Python/Flask 实现，运行于 Intel SGX + Gramine Library OS；后端部署在 AMD SEV-SNP CVM 中，重定向模式下在 TEE 内使用基于 BoringSSL 的 C 反向代理终结含 DC 的 TLS 流量，再经 Unix Domain Socket 转发至未修改的 Flask 应用。客户端实现包括 Firefox 扩展（复用浏览器原生 DC 能力）与基于 NSS 的 C 客户端；CA 采用打了约 50 行补丁以保留 CSR 扩展的 Let's Encrypt Pebble v2.9.0。

---

## 关键证据

作者在 Microsoft Azure 上对 Janus 进行了端到端评估（SGX `DC4s_v3` 前端，最多 32 台 SEV-SNP `DC2ads_v5` 后端，LLM 场景使用 SEV-SNP + NVIDIA H100 TEE `NCC40ads_H100_v5`，AS 为 Azure MAA，用 `tc-netem` 注入 WAN RTT，§6.1）：

- **启动与注册开销（表 1）**：前端启动总耗时约 7.1 s，主要由 ACME CA 域名验证与签发（7.0 s，含 40 ms 模拟 RTT）主导，SGX Quote 生成仅 19 ms；后端单次注册总耗时约 2.0 s，主要由获取 SEV-SNP VCEK 证书链生成 Quote（1.9 s，缓存证书链后降至 140 ms）主导，签发 DC 仅需 0.03 ms。两者均完全脱离客户端建连路径。
- **客户端建连延迟（表 2, 图 5）**：
  - **LAN（0 ms RTT）**：Vanilla TLS 为 2 ms，`JANUS-proxy` 为 **6 ms**（仅增加 4 ms，较 `RA+TLS` 的 105 ms 快 **17.5 倍**），`JANUS-redirection` 为 **14 ms**（增加 12 ms，较 `RA+TLS` 快 **7.5 倍**）；`HTTPA/2`、`Oak` 与 `OHTTP+KMS-cold` 分别为 107 ms、126 ms 与 210 ms。
  - **WAN（40/80/120 ms RTT）**：`JANUS-proxy` 分别为 86 / 167 / 247 ms（相对 `RA+TLS` 加速 3.2× / 2.6× / 2.5×），本地 JWT+DC 验签耗时稳定在 0.6–0.8 ms；`JANUS-redirection` 因需建连两次（前端+后端）延迟为 217 / 417 / 617 ms（可通过单次前端返回多个后端并缓存摊销）。
- **AS 密钥稳定性与带宽代价（§6.2, 表 3）**：对三大生产 AS 为期 1 个月的观测显示，Azure MAA 与 Intel Trust Authority 均实现 **0 次密钥轮换**，Google Confidential Space 每 8 天轮换一次且提供约 19 h 双密钥重叠期。每条连接的额外带宽开销为 **+4,872 B**（主要来自证书扩展中的 AS JWT +4,697 B，以及握手中的 DC +175 B）。
- **后端池扩展性与信道吞吐（§6.3, 图 6）**：在单后端上限 10 req/s 的合成负载下，`RA+TLS`（8.5 req/s）、`HTTPA/2`（7.2 req/s）与 `Oak`（7.2 req/s）因不支持负载均衡被锁死在 $N=1$；`JANUS-proxy` 在 $N=16$ 前同步扩展，至 $N=32$ 时受限于 SGX 前端转发能力在 **162 req/s** 处饱和；`JANUS-redirection` 随后端数量线性扩展至 **318 req/s**（$N=32$）。稳态传输吞吐与 Vanilla TLS 持平（0.13 GiB/s），而 `HTTPA/2` 的双层嵌套加密存在约 22% 吞吐损失（0.10 GiB/s）。
- **典型机密应用端到端表现（40 ms RTT，§6.4, 图 7）**：
  - **Web 浏览（未修改 Firefox + 扩展）**：仅 Janus 可直接在现成浏览器运行，`JANUS-proxy` 与 `JANUS-redirection` 分别比 Vanilla TLS 增加 20 ms 与 136 ms（其余基线因协议不兼容无法运行）。
  - **LLM 推理（`vLLM` + Llama-3.1-8B-Instruct on H100 TEE，ShareGPT）**：`JANUS-proxy` 首 Token 延迟（TTFT）匹配 Vanilla TLS（156 ms），`JANUS-redirection` 为 285 ms，显著优于 `Oak`（348 ms）、`RA+TLS`（425 ms）、`OHTTP+KMS-cold`（463 ms）与 `HTTPA/2`（560 ms）。
  - **隐私敏感微服务（`DeathStarBench` HotelReservation，22 服务）**：`JANUS-proxy` 耗时 139 ms（Vanilla TLS 131 ms），`JANUS-redirection` 为 263 ms，均明显低于 `HTTPA/2`（370 ms）、`Oak`（371 ms）、`RA+TLS`（406 ms）与 `OHTTP+KMS-cold`（526 ms）；且 Janus 消除了逐连接证明导致的 1.2–1.5 s 长尾尖峰。

---

## 隐含假设与批判性分析

1. **RFC 9345 DC 缺乏细粒度即时吊销能力**：如论文所承认（§4.3, §4.5），RFC 9345 未定义针对单个 DC 的吊销机制。若某个持有有效 DC（最长 7 天）的后端节点在证书有效期内失陷，前端虽可立即将其移出负载均衡池，但若攻击者结合网络/DNS 劫持截获仍缓存该后端地址的客户端流量，该 DC 在到期前依然可验证通过；紧急全局吊销只能通过轮换前端 TLS 证书或重启新前端实现，对活跃后端池造成波及。
2. **对 CA 扩展保留与客户端 DC 支持的生态前提**：Janus 依赖公共 CA 在签发证书时原封不动保留 CSR 中的远程证明扩展（当前正由 IETF LAMPS 草案推进，原型中需对 Pebble CA 做 50 行补丁），且客户端侧虽可复用 Firefox/NSS/BoringSSL/Fizz 对 RFC 9345 DC 的原生支持，仍需应用或浏览器扩展额外执行 JWT 验签与 `REPORTDATA` 校验（§5, §6.4），尚未达到「零客户端代码」的完全透明部署。
3. **前端在信任边界与代理性能上的中心化权衡**：前端不运行业务逻辑虽保持了小 TCB，但依然承担全池后端准入仲裁权（§4.5）；一旦前端代码存在漏洞导致准入失效，恶意后端即可获颁合法 DC。同时，在 Proxy 模式下前端需终止并重加密全量流量，实验表明其在 $N=32$ 节点时已于 SGX 中出现 162 req/s 的吞吐上限（§6.3）。
4. **重定向模式在广域网下的双握手延迟惩罚**：在 40–120 ms WAN 场景中，`JANUS-redirection` 需要客户端依次与前端和后端完成两次完整 TLS 握手，使其单次首连延迟达到 217–617 ms（在 120 ms RTT 下甚至略高于 `RA+TLS` 的 608 ms，表 2）。该模式高度依赖长连接复用或「前端批量下发候选后端并由客户端缓存」的摊销策略。
5. **预期代码度量分发与运行时攻击假设**：Janus 将预期 TEE 度量值（`MRENCLAVE` 等）的安全分发假定交由 Sigstore Rekor 或透明日志等外部机制解决（§3.2），并将物理攻击、侧信道与状态回滚攻击视为与平台正交的假设前提。

---

## 关联脉络

- **远程证明与 TLS 绑定**：本文针对 [[Confidential-Computing|TEE]] 环境下的 Remote-Attestation 与 TLS 通道绑定问题，突破了 `RA-TLS`、`RA+TLS` 与 `HTTPA/2` 的单机假设，并将 IETF LAMPS 的 X.509 证明扩展草案与 Delegated-Credentials（RFC 9345）组合落地为多机负载均衡方案（§7）。
- **云机密计算系统对比**：相比为每个后端签发自建私有根 CA 证书并缺乏明确负载均衡设计的 `Contrast`（Edgeless Systems），以及依赖 KMS 与自定义 HPKE/OHTTP 封装且终止于不可信前端的 `OHTTP+KMS`（Azure Confidential Inferencing）或自定义 Noise 通道的 `Oak`，Janus 首次在标准 PKI 与 TLS 1.3 框架下统一了弹性后端池与双模式负载均衡（§6.1, §7）。
- **机密 AI 推理基础设施**：在 `NVIDIA H100` 机密 GPU 与 `vLLM` 构成的隐私大模型服务栈中（§6.4），Janus 为前后端协同的弹性推理集群提供了近乎零稳态开销的端到端安全建连底座。
