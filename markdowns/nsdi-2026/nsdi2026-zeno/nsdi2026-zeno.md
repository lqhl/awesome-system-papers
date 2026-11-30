USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# In Link We Trust: BFT at the Speed of CFT using Switches

Lior Zeno, Naama Ben-David, and Mark Silberstein, Technion – Israel Institute of Technology https://www.usenix.org/conference/nsdi26/presentation/zeno

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# In Link We Trust: BFT at the Speed of CFT using Switches

Lior Zeno Naama Ben-David Mark Silberstein

Technion – Israel Institute of Technology

## Abstract

We introduce SwitchBFT, a novel BFT consensus protocol for data centers that matches the performance and fault tolerance guarantees of the fastest Crash Fault Tolerance (CFT) protocols. We take advantage of several unique properties of the trusted network that have emerged in modern data centers. SwitchBFT leverages packet source authentication to eliminate the overheads of cryptographic signatures, thus speeding up the fault-free scenario, and utilizes network switch programmability to enforce agreement decisions and to verify that safety is not violated, thereby offering robust performance even when some replicas are faulty. Designing a practical BFT that makes the most of these properties requires solving several challenges, such as packet losses and switch crash faults, all within the tight switch resource budget. We show that SwitchBFT outperforms state-of-the-art BFTs in scalability and performance, attaining the speed of NOPaxos, an in-switch CFT implementation.

## 1 Introduction

Byzantine Fault Tolerant (BFT) consensus protocols are a fundamental building block of modern data center systems. They are broadly used in traditional State Machine Replication [7, 10, 34, 35, 43], as well as in emerging blockchain applications [4, 42]. Moreover, resilience to Byzantine failures is an appealing approach to a system design, not only for defending against an active adversary but also for surviving complex failures.

Handling Byzantine failures is known to be inherently more costly than crash failures, however. In general, BFT consensus tolerating 𝑓 failures can be solved with 3 𝑓 + 1 replicas, i.e., about 50% more than $2 f + 1$ for the crash-only case, and imposes significant communication overheads. Furthermore, for many BFT protocols, even a single faulty replica might cause a dramatic performance drop compared to a normal (good-case) execution [13]. Thus, achieving BFT consensus at the cost of Crash Fault Tolerant (CFT) consensus is an unsolved challenge.

BFT protocols that assume the presence of trusted components [5, 9, 16, 19, 20, 35] make significant steps toward that goal. Such components can run simple code or maintain a limited state outside of the reach of an adversary, and can be either collocated with each replica (e.g., TrInc [16], A2M [9]), or centralized, e.g., in a network switch (NeoBFT [20]). A key advantage of trusted components is that they can prevent Byzantine parties from equivocating, i.e., sending conflicting messages, thereby allowing BFT solutions that, like CFT, only require 2𝑓 + 1 replicas.

However, many such protocols still suffer from low performance in the presence of faults, where a single faulty replica triggers a costly recovery mode (slow path), leading to drastic performance degradation. Most popular BFT protocols suffer from this phenomenon, and others give up fast-path performance to avoid it [13].

Additionally, all protocols with trusted components employ costly cryptographic primitives, such as signatures. These are used to provide the powerful transferable authentication property, allowing parties to verify that a message originates from a known source. This property together with a nonequivocation mechanism were proven to be necessary to reach CFT-level fault tolerance of $N \leq 3 f$ replicas [12].

The signature verification, however, is a well-known obstacle to achieving high performance even in the fault-free fast path [3,10,35] due to its computational cost. We measured that verifying a 64-byte ECDSA signature is up to 3× longer than the network round-trip. These overheads are hard to avoid. Batching improves throughput but affects latency [10, 19, 43]. The recent uBFT [35] protocol removes verification from the critical path, but pays in latency for an extra communication round to commit. NeoBFT [20] gains speed via hardware acceleration but relaxes security guarantees.

In this paper, we introduce SwitchBFT, a practical BFT consensus protocol for data centers that achieves the performance of CFT: it obviates the need for cryptographic signatures, tolerates 𝑓 failures among 2 𝑓 + 1 replicas, and offers robust performance in the presence of failures. While SwitchBFT might seem to contradict the aforementioned impossibility result of Clement et al. [12], we claim that achieving these benefits is possible due to unique properties ofmodern data center networks which can be harnessed to improve the performance ofBFTprotocols.

First, we propose to use programmable switches [39] to verify BFT participants’ behavior and enforce consensus decisions entirely in the data plane. This extends the trusted switch model from prior work beyond packet routing [35] or sequencers [20] tofull data plane programs. A trusted switch that verifies and enforces participants’ decisions in the data plane significantly simplifies the BFT protocol without introducing performance bottlenecks, as switch programs can operate at line rate. While a switch may fail due to hardware malfunctions, we believe it can be trusted to securely run data plane programs because they cannot be hijacked via the data plane, ensuring strong isolation from network adversaries such as data center tenants. Furthermore, switch programs can be further secured against control-plane modifications, en suring execution integrity even in the presence of a privileged adversary (we explain our trust model in §2).

Second, we seek to leverage the inexpensive source authentication for every packet naturally provided in modern networks. This hinges on the fact that production networks prevent spoofing, that is, injecting packets with a forged source address.<sup>1</sup> Anti-spoofing has been shown to provide source authentication before [26], but we are the first to use it in the BFT context. Thus, a switch and replicas can verify the origin of a message by relying on the network links instead of cryptography.

Building a fast BFT using a trusted switch and in-network source authentication might seem trivial: A switch would store all the messages from the clients, and forward them to the replicas in order (i.e., as in [20]) for redundancy. The replicas then verify that the switch is the source, and recover any missed messages from the switch.

This solution is obviously impractical, however, as it would require a switch to have very large memory to store the messages. In reality, the switch memory is too small, and the switch program cannot access more than the first 160 bytes in a packet without costly recirculation [48]. Instead, SwitchBFT design is guided by the following principles:

Switch as a trusted leader. The trusted switch plays a central role in coordinating agreement. It executes the protocol entirely in the data plane to maintain trust.

Minimal in-switch computations. We restrict the protocol on the switch to perform only simple operations without costly cryptographic hashes [20] which otherwise require special hardware or offer weaker security guarantees.

Minimal in-switch state. We limit the state stored on the switch. In particular, the switch does not store the client messages, and the in-switch state does not grow indefinitely as the execution progresses.

Packet loss as a first-class concern. Packet losses are handled explicitly in the protocol. While in most BFT protocols packet loss is assumed to be rare, or handled by the transport protocol, switches do not run transport protocols and do not buffer packets for retransmission. Relying on a lossless link layer would constrain our deployment options.

Resiliency to switch failures. To ensure uninterrupted operation in the face of crash failures, the switch state must be replicated among multiple trusted switches. The replication protocol runs entirely in the data plane.

SwitchBFT upholds all of these design principles to yield a BFT protocol that is as fast as CFT. A switch maintains a global centralized view of the protocol decisions, preventing rollbacks of committed decisions. It sequences and relays messages between the participants, while maintaining a log of client-provided collision-resistant hashes [44] of every message. This allows replicas to retrieve missed messages from other replicas and verify their integrity. The log is periodically trimmed, keeping only a digest of the message history. Packet losses are handled in one additional round-trip, and only for a small subset of messages initiated by the switch. Clients and replicas use retransmissions as they can buffer the messages. With our design, a faulty replica does not affect the progress of non-faulty replicas. Last, we employ the ChainPaxos repli cation protocol [17] among multiple trusted switches entirely in the data plane [15, 27, 32] to withstand switch failures. A switch failure may invoke the ‘slow path’ in the BFT, but we show this to impose minimal overheads.

We formally prove that SwitchBFT is correct (§6), and implement it in P4 for Intel Tofino switches (1800 LOC), as well as the client and replica library in Rust. We run on up to four switches to evaluate crash fault tolerance among them.

We compare SwitchBFT with multiple state-of-the-art BFT protocols, as well as one of the fastest in-switch CFT consensus implementations, NOPaxos [31].

SwitchBFT matches the throughput and latency of NOPaxos for messages of up to 256 bytes and is within 14% of its throughput for larger messages, while supporting the same proportion of faulty replicas. Compared to NeoBFT [20], which also relies on a trusted switch, SwitchBFT achieves 6.6× lower tail latency (5.3× lower average) at the same throughput, and 10% higher overall throughput, despite NeoBFT using an FPGA-equipped switch. Compared to the less-secure HMAC-based version of NeoBFT, SwitchBFT achieves 3× lower tail latency (1.9× lower average) at the same throughput, with 10% higher overall throughput, all while supporting more faulty replicas. Under packet loss, SwitchBFT maintains the throughput of a loss-free execution for the realistic loss rate of up to 0.01%, and then gradually degrades by up to 33% and 27% at an extreme 1% loss rate with 2 and 3 non-faulty replicas, respectively. Finally, we analyze SwitchBFT’s scalability, showing it can fully utilize the switch capacity, achieving 300Mop/sec request rate and scaling to replica groups as large as 8K.

## 2 Trust Model

SwitchBFT assumes that the switch may serve as a trusted component in the BFT protocol. While switches are not failproof, we believe they are a useful trust boundary. This is in line with several prior works: NeoBFT [20] explicitly assumes that switches and their data-plane programs are trusted. uBFT [35] implicitly trusts switches to not alter unsigned messages.

SwitchBFT further extends this assumption to trust data plane programs executed by the switch. Specifically, in a practical threat model that assumes adversarial data center tenants connected via network, data plane programs running in switches are harder to subvert than host software and offer protection against such an adversary, thus enabling the execution of trusted BFT logic.

“Air-gapped” control-plane network. Data-plane programs can only be installed via control plane operations. Notably, SwitchBFT participants are data center tenants that do not have access to the control plane. Moreover, the control plane network is isolated from the tenant network traffic, effectively creating an “air-gapped” in-switch execution environment to run trusted switch programs.

Firmware locking for trusted in-switch programs. To guarantee that the switch runs only authorized programs, data plane programs as well as switch firmware can be secured and locked by vendors. They require vendor authorization and/or physical access for updates.

Data plane vulnerabilities are difficult to exploit. We are unaware of attacks that engineer network traffic to adversar ially modify in-switch data or cause control flow integrity violations in data plane programs. Data plane packets cannot modify in-switch tables or hijack the match-action pipeline executing data plane programs, as the code and data are segregated, and there are no potentially exploitable elements like stacks or branches. Thus, SwitchBFT data plane logic is protected from the protocol participants (clients and replicas).

We follow the common assumption that the trusted BFT components are implemented correctly, but we make no such assumption about the software running on replicas or clients. In addition, beyond the switches running SwitchBFT, we assume that ToR switches are trusted, as they are essential for source authentication.

## 3 Switch Programming Constraints

SwitchBFT uses protocol-independent switch architecture (PISA) switches. PISA switches are programmed using the P4 language [50], which provides access to switch memory through tables and stateful objects such as registers, meters, and counters. Registers are particularly powerful in P4 as they support both read and update operations (via RMW actions) in the data plane. But, each packet program is limited to one access to each register array. With recirculation, packets can traverse the pipeline multiple times, albeit with lower throughput reduced proportionally to the number of recirculations.

These constraints put significant restrictions on the programmer. First, the switch is incapable of executing complex cryptographic operations. For instance, even generating four low-security HalfSipHash HMACs [24] requires 12 pipeline passes [20]. Second, due to its restricted memory and inability to access the entire packet payload (Intel Tofino is limited to 160 bytes without recirculation [48]), storing complete messages in the data plane is not an option.

## 4 Design

We first discuss the main protocol assuming no switch failures, and then explain how to handle them in §4.8.

## 4.1 Overview

There are three main actors in SwitchBFT: clients, replicas, and a trusted switch. We assume that all communication goes through the switch and that up to 𝑓 < 𝑛/2 replicas, and any number of clients, may be Byzantine. The actors and their communication links are shown in Figure 1. We assume a partially synchronous model with message losses. Clients initiate their operations by sending their message to the switch. The switch then assigns a sequence number to the message and distributes it to all replicas. Replicas store the received messages in a log, and then execute them in the order of their sequence numbers, eliminating the need for inter-replica communication. Once executed, the replica issues an acknowledgment to the client, including the response from the application.

However, the protocol is more subtle due to the possibility of packet loss. Sequence numbers allow replicas to recognize when they have missed a message, but do not help them to recover the lost message’s contents. It is therefore possible that some replica has a gap in its message log, while another received all messages, leading to divergence in application state. Since we cannot prevent message loss, we must implement a way for replicas to recover lost messages, or agree on log gaps. We therefore allow replicas to execute speculatively, and, upon detecting inconsistencies, roll back their state, re-execute diverging operations, and send a new acknowledgment to the client. The client then considers an operation committed once it receives 𝑓 + 1 acknowledgments with an identical application response.

We present the protocol in two parts; in the first, we define a new primitive, we call Verifiable Unreliable Authenticated Broadcast (VUAB), which ensures that replicas receive client messages in order, though possibly with some gaps, and allows them to check whether a message value was received by some replica in a given log slot. This helps prevent Byzantine actors from inventing fake client messages.

![](images/c8ed081782c1a254ba664d9ee5f4bf6e381afe77d50b40315e570a3f98ec037f.jpg)  
Figure 1: SwitchBFT deployment model: SwitchBFT is executed on any switch(es). ToRs provide packet source authentication. The switch processes all protocol messages. It broadcasts client requests to all replicas (purple), and unicasts acknowledgments to the requestor (green).

The second part of the protocol builds on VUAB and allows replicas that lost messages to recover message values (which they can then verify using VUAB), or agree that a certain log slot will be left blank in all replicas.

## 4.2 Verifiable Unreliable Atomic Broadcast

VUAB consists of three operations, broadcast(m), deliver(), and verify(m, k), intuitively allowing a client to broadcast a message to all replicas, a replica to deliver that message, and a replica to check whether the message 𝑚 was the 𝑘th message to be delivered by other replicas. More specifically, the following properties define VUAB:

• Validity: In executions without message loss and message reordering, if a non-faulty client broadcasts a message 𝑚, then all non-faulty replicas deliver 𝑚.

• Integrity: For any broadcast message 𝑚, every nonfaulty replica delivers 𝑚 at most once.

• Lossy Total Ordering: For any two non-faulty replicas, if the 𝑘-th deliver() invocation returns a message, it is the same message.

• Loss Detection: If a message 𝑚 is broadcast by a correct client then either (1) none of the correct replicas delivers 𝑚 or ⊥ or (2) every correct replica delivers 𝑚 or ⊥.

• Verifiability: verify(m, k) returns true if some nonfaulty replica delivered 𝑚 as its 𝑘-th delivery. Furthermore, if verify(m,k) returns true, then no non-faulty replica can ever deliver any non-⊥ message other than 𝑚 in its 𝑘th delivery.

Unlike reliable broadcast, VUAB does not ensure the eventual delivery ofmessagesfrom correct clients. Instead, VUAB delivers ⊥ to signify message loss and guarantees that if at least one correct replica detects a message loss, all non-faulty replicas either receive the message or detect its loss.

The VUAB protocol. Just like the rest of our BFT protocol, the VUAB protocol relies on a trusted switch through which all messages are routed. Its pseudocode is presented in Appendix B. At a high level, the switch’s job is to (a) assign a sequence number to each message that is broadcast, (b) store a collision-resistant digest [44] attached to each message to facilitate later verification, and (c) broadcast the message with its sequence number and digest to all replicas. Notably, the switch never computes the digest by itself, and never stores the entire broadcast message.

To broadcast a message, a client first calculates a digest, 𝐷 of its message 𝑚, by using a hash function $h ( m ) = D$ . It then sends a combined message $M = \langle m , D \rangle$ , containing both the original message and its digest, to the switch.

Once the switch receives 𝑀, it stores the digest of the message and its assigned sequence number, 𝑆, in a local digests array, before sending ⟨𝑀, 𝑆⟩ to all replicas. Each replica, upon receiving 𝑀 from the switch, stores the message in a pending buffer, to be used for delivery. Before placing a message in the buffer, the replica compares its sequence number to the last sequence number it has seen, and appends ⊥ messages to the buffer if it observes a gap. The replica also keeps track of the number of messages it has already delivered, and corrects the pending buffer if it received an out-of-order message and has not yet delivered a ⊥ for that sequence number.

Before delivering, a replica first calculates the digest 𝐷<sup>′</sup> = ℎ(𝑚), and compares it to the received digest 𝐷 to ensure its validity. If the digests do not match, the replica discards the message and delivers ⊥; otherwise, it delivers 𝑚.

To verify that a message 𝑚 was the 𝑘-th message to be delivered by some replica, a replica retrieves the digest of the message with that sequence number from the switch, and checks if the digest of 𝑚 matches the provided one.

## 4.3 Normal Operation Mode

Figure 2 shows SwitchBFT’s fast path. The client uses VUAB to broadcast its messages, and replicas maintain a log with the messages they delivered through VUAB, in the order they delivered them. Once a replica delivers a client message, it executes the operation on the application, and sends back an acknowledgment to the client, along with the resulting application state. If a client receives 𝑓 + 1 acknowledgments with the same application state, it can consider its operation to be committed. Note that this solves BFT SMR if packets cannot be lost. This highlights the power of the VUAB primitive, and in turn, the power of a trusted central switch.

To handle packet loss, our protocol also keeps track of the protocol execution even during normal operation. In particular, the switch tracks the number of acknowledgments from different replicas for each message, and replicas report the number of missing messages in their log when they send an acknowledgment. This information is used to ensure consistency when packets are lost, as we explain next.

![](images/b9bf221fd98837e1c5069e4189661b7a0212d03216dd2f006ed77c2b03059b26.jpg)  
Figure 2: The flow of a client request (fast path).

## 4.4 Handling Packet Loss

When considering packet loss, we focus on one type of message: those forwarded by the switch from the client to the replicas. These messages pose a unique problem; since the switch has limited memory and cannot store the contents of such messages, it also cannot retransmit them in case of packet loss. We therefore implement a recovery protocol that allows replicas to agree on the content of log entries for which some (but maybe not all) replicas have not received the client message forwarded by the switch. We note that all other messages transmitted in our protocol can be stored and retransmitted, because their senders have a larger memory capacity.

If a replica delivers ⊥ for some sequence number 𝑆, it triggers the recovery protocol (Figures 3 and 4) to try to retrieve the missing message. The replica buffers all other messages while executing the recovery protocol, deferring the processing of messages with larger sequence numbers until the missing message is resolved. Since the switch does not store any client messages, the recovery request, denoted ⟨RECOVER, 𝑆⟩, is sent to all replicas. Upon receiving a ⟨RECOVER, 𝑆⟩ message, a replica replies with a ⟨RECOVER, 𝑆, NOP/𝑚⟩ message, sending its own value for the requested sequence number: either the message 𝑚 if it received it, or NOP otherwise. In principle, if the initiating replica receives at least one copy of a non-NOP message, then it can verify its authenticity using the verify operation of VUAB, and if valid, adopt that mes sage. Otherwise, it waits to hear at least 𝑓 + 1 NOP replies, and then adopts a NOP value for that sequence number.

However, the protocol is in fact more complex, since we must ensure that all replicas agree on the same value (either NOP or the client’s original message), despite asynchrony and potential equivocation. For this purpose, we rely on the switch, through which all messages are routed, to maintain transient state for the recovery protocol of each sequence number.

More specifically, the state maintained by the switch is used for two key purposes, outside of the state maintained for VUAB; first, it prevents equivocation by tracking which replicas have already replied to each request, and secondly, it stores the outcome of the recovery of each message and prevents any replica from deciding differently in the future.

Note that the equivocation is prevented in a lazy manner, i.e., the replica will succeed in sending an incorrect message, but it will not affect the protocol execution, making it more resilient in the presence of faulty replicas.

![](images/1e0d6d6452470dbf1b7c5a99b53d95be3f2c29823edcc5fb26f3ba1c279ed2d0.jpg)  
Figure 3: The flow for recovering a message #𝑆.

![](images/fb763c75f0be09337f4c9f8a50d9d419dfa5ec4050cdae30c73b0038ef688b1d.jpg)  
Figure 4: The flow for deciding a NOP.

We now discuss each of these in more detail. The pseudocode of the protocol is found in Appendix B.

Mitigating equivocation and enforcing decisions. At a high level, to mitigate equivocation, the switch stores, for each replica 𝑟 and message 𝑚, whether 𝑟 has already replied to 𝑚, and if so, it drops any further replies to the same message 𝑚 from the same replica 𝑟. More specifically, we consider three types of messages; client requests, recovery requests, and commit requests (which will be described in the next subsection). These are the messages for which the switch stores non-equivocation metadata.

In particular, for each client message 𝑚 with sequence number 𝑆, the switch maintains a bit per replica, indicating which replicas sent an acknowledgment to the client for 𝑚. Once the switch sees at least 𝑓 + 1 acknowledgments from different replicas, it sets a flag indicating that the message with sequence number 𝑆 has been decided, and that its decision is not NOP. The decision flag is stored in a History array, indexed by sequence number. Once such a decision is reached, if any replica initiates a recovery protocol for sequence number 𝑆, the switch drops any recovery-response messages with a NOP value; that is, the only possible outcome of the recovery is for the initiating replica to discover the value of the original message. This is guaranteed to eventually happen since there must have been at least one non-faulty replica that acknowledged the message, and that replica will eventually respond to the recovery request with the correct message.

Recovery messages are handled similarly, but require three states for each replica; no-reply, NOP-reply, or messagereply, with the latter two corresponding to whether the ⟨RECOVER, 𝑆, ∗⟩ message from replica 𝑟 contained a NOP or a non-NOP message, respectively. The state of all replicas starts as no-reply, and can only change once. Once 𝑓 + 1 repli cas have sent a NOP response (are in the NOP-reply state) for the recovery of sequence number 𝑆, the switch marks a NOP decision for that sequence number in the History array. Any further recovery request for that sequence number will receive a reply from the switch indicating the NOP decision, without forwarding the request to other replicas. It is possible that some replica 𝑟 manages to recover the original message and completes its recovery operation, but in the meantime, the switch receives $f + 1$ NOP responses and marks a NOP decision. This means that 𝑟 will have an incorrect value in its log; however, this value will be corrected later, when 𝑟 verifies its log’s consistency, either when sending its next acknowledgment to the client, or when executing a log commit as described next. NOP decision delays. Since packets can take time to arrive, initiating and replying to a recovery operation immediately after delivering a ⊥ in the VUAB protocol may lead to many NOP decisions even without many packet drops. Thus, we add a timeout mechanism that prevents replicas from initiating or responding to a ⟨RECOVER, 𝑆⟩ operation before a certain amount of time has elapsed since they delivered sequence number 𝑆. Furthermore, replicas do not respond to ⟨RECOVER, 𝑆⟩ re quests if they have not received either message 𝑆 or message $S + 1$ . This is important for liveness for executions in which all messages arrive within a Δ delay.

## 4.5 Verifying Log Consistency

If a replica does not observe a dropped packet (never delivers a ⊥ in the VUAB protocol), it never triggers the recovery protocol. It is thus possible that this replica has a message in slot 𝑆, whereas the other replicas agreed on a NOP in 𝑆 (i.e., there were at least 𝑓 + 1 ⟨RECOVER, 𝑆, NOP⟩ messages from different replicas). Such a case is not prevented because we rely on a simple majority to make decisions. The same problem may occur if the replica successfully recovered a message, but the final recovery decision was still NOP, as discussed above. As a result, the application state will diverge from the others, leading to incorrect responses to the client.

To prevent such outcomes, we implement a simple log consistency verification protocol. To verify its log’s consistency, a replica sends a message to the switch indicating the number, $N _ { \mathrm { N O P } }$ , of NOP decisions it is aware of so far in its log since the last trimming (discussed below). Note that the switch records all NOP decisions, and therefore the NOP decisions any replica is aware of is a subset of the NOP decisions on the switch. Thus, if the size of the set of NOP decisions is the same on the switch and the replica, the sets themselves are the same. Thus, if $N _ { \mathrm { N O P } }$ matches the number of NOP decisions recorded in the switch, then the replica’s log is consistent. Otherwise, the switch replies with the list of slots for which there have been NOP decisions, allowing the replica to correct its log, roll back and reapply operations on its application.

Client acknowledgments with log verification. To ensure that the client receives correct responses from the replicas, and that once it receives 𝑓 + 1 acknowledgments with identical state, its operation is committed and the response will not change, we must ensure that non-faulty replicas only acknowledge client messages if their logs are consistent. We thus piggyback log verification on acknowledgment messages; when sending an acknowledgment to a client message, a replica 𝑟 also sends the number, $N _ { \mathtt { N O P } }$ , of NOP decisions it is aware of. The switch only forwards the acknowledgment to the client if $r { \mathrm { : } } s$ log is consistent. Otherwise, if $N _ { \mathrm { { N O P } } }$ does not match the number of NOP decisions on the switch, the switch drops $r { } _ { \mathrm { ~ s ~ } }$ acknowledgment to the client, and instead sends a logconsistency-verification reply to 𝑟.

![](images/888f572d7a3b728f862d964f12ac6ee63294d15753de1f8fd2741fbcbcc66f15.jpg)  
Figure 5: The message flow of the commitment protocol.

Furthermore, if replica 𝑟 sends an acknowledgment for the message with sequence number 𝑘, the switch considers this to be an acknowledgment for all messages with smaller sequence numbers for which a NOP decision has not yet been reached. It updates all acknowledgment counts of messages with smaller sequence numbers accordingly, and, if any reach 𝑓 + 1 acknowledgments, updates the decision to non-NOP.

Together, the log-consistency-verification and acknowledgment updates ensure that if a client receives 𝑓 + 1 identical acknowledgments for some message with sequence number $k ,$ all messages with smaller sequence numbers have been decided, and therefore the log will not be rolled back.

## 4.6 Commitment and Log Trimming

As described so far, the protocol requires the switch to maintain state for every client message in the whole execution history, which can quickly become unsustainable. We now describe a simple way to allow the switch to trim its log, called the commitment protocol, which replicas execute periodically. The flow of the commitment protocol is shown in Figure 5.

Once a replica has filled 𝑘 log entries since its last commit (or since the beginning of the execution), reaching sequence number 𝑆, a replica 𝑟 initiates the commit protocol. Intuitively, the replica does two things simultaneously: first, it verifies the consistency of its log, and secondly, it calculates a digest of its entire log to allow storing it more compactly. In more detail, when initiating the commit protocol, 𝑟 calculates the digest of its history of messages up to 𝑆, 𝐻, and the number of NOPs, $N _ { \mathtt { N O P } }$ , in the last 𝑘 slots (since its last commit), and sends a $\langle \mathrm { C O M M I T } , S , H , N _ { \mathrm { N O P } } \rangle$ to the switch. The switch first verifies that $N _ { \mathrm { N O P } }$ matches the number of NOP decisions it has logged in its History array in the entries $S - k \ldots S ,$ , and if so, forwards the commit message to all replicas. Otherwise, it sends 𝑟 the log-consistency-verification reply; it sends a message to 𝑟 indicating that its commit is rejected, with the sequence numbers at which there is a NOP decision.

Upon receiving a commit message $\langle \mathrm { C O M M I T } , S , H , N _ { \mathrm { N O P } } \rangle$ each replica independently calculates the digest of its own history, and if in agreement (i.e., its own history digest matches 𝐻), sends a $\langle \overline { { \mathrm { C O M M I T } } } , S , H , N _ { \tt N O P } \rangle$ back to the switch. Note that if the history digests match, then necessarily the number of NOP entries matches as well. Upon receiving matching $\langle \overline { { \mathrm { C O M M I T } } } , S , H , N _ { \tt N O P } \rangle$ messages from $f + 1$ different replicas, the switch replaces its History array for all entries up to 𝑆 with the history digest 𝐻, and broadcasts this $\langle \overline { { \mathrm { C O M M I T } } } , S , H , N _ { \tt N O P } \rangle$ message to all replicas. Upon receiving a $\langle \overline { { \mathrm { C O M M I T } } } , S , H , N _ { \tt N O P } \rangle$ message from the switch, a replica checks whether 𝐻 matches its log’s digest up to 𝑆. If not, the replica queries the switch for the indices of the NOP decisions it missed, and executes a recovery protocol for any message it missed. For any recovery protocol triggered for some sequence number $S ^ { \prime } \leq S$ at any point after the switch trims its log, the responding replicas send their entire log $\mathrm { { h i s t o r y } } ^ { 2 }$ and the switch sends the digest of the entire history 𝐻 to verify the log’s validity. Replicas can also query the switch to find the locations of NOP decisions that have been trimmed and the latest committed sequence number.

## 4.7 Optimizations

The protocol as presented so far solves BFT SMR using a central trusted switch despite packet drops. We now present a couple of optimizations that we implemented on top of it.

Overwrite messages. To minimize log divergences among the replicas, the switch can announce when a NOP decision is made for a certain sequence number. That is, it can send an ‘overwrite(S)’ message to all replicas, letting them know that sequence number 𝑆 should be overwritten to a NOP. Additionally, when a non-NOP ⟨RECOVER, 𝑆, 𝑚⟩ is received by the switch, it can forward it, along with that message’s digest, not only to the replica that initiated the recovery, but to all replicas. If the digest matches the message itself, this gives all replicas another chance to hear it. Furthermore, the replicas can then reply with an acknowledgment, speeding up the time until the message is committed, and reducing the chance that a NOP decision will be made.

Acknowledgment tracking. One of the main limitations of a P4 switch is that a P4 register can only be accessed once per packet. Therefore, accessing multiple indices of the same P4 register requires recirculation which leads to significant overhead, since they cannot be executed at line rate. In our protocol, all the calculations and updates that the switch executes only involve one update, and are therefore fast. The only exception is that, when processing an acknowledgment from a replica 𝑟 to a client for sequence number 𝑆, the switch must update the state of all messages with sequence numbers smaller than 𝑆. However, this can be implemented in one memory update by keeping track of the maximum sequence number for which 𝑟 sent an acknowledgment.

## 4.8 Handling Switch Failures

As the switch is trusted, it is not susceptible to Byzantine failures; however, it may crash and lose its state. To address this, we replicate the protocol state in the switch using chain replication [52] across multiple trusted switches arranged in a chain and reconfigure the chain via Paxos upon switch failures similar to ChainPaxos [17]. The inter-switch replication and reconfiguration are implemented entirely in the data plane.

Packets that modify the state are directed to the head of the chain and subsequently propagated through the chain to the tail. Packets that read the state, access it from the tail switch. This approach ensures linearizability, i.e., any state update externalized $( \mathrm { i . e . }$ , reaching clients or replicas) is fully replicated across all switches in the chain. While the switches in the chain may be in different states at a given time, this discrepancy does not violate safety because only the state of the tail switch is known to clients or replicas. Furthermore, all the switches in the chain possess the state of the tail switch plus some new updates that have not yet reached it.

SwitchBFT implements chain replication and Paxos entirely in the data plane, following the approach of NetChain [27], SwiSh [32], and P4xos [15], as follows. All the messages from the replicas and clients are sent to the head switch, they traverse through the chain and update the state in each switch, and then the tail switch sends them to their destination. This design allows for seamless failover to another switch replica in case of a head switch failure, without any loss of state, at the expense of slightly increased per-request latency as we show in the evaluation.

Chain reconfiguration is done via Paxos. Each switch monitors its successor in the chain through timeouts. When a failure is suspected, the monitoring switch sends a reconfiguration request to the head switch, which coordinates agreement among all switches on the new chain configuration. In the event of a head switch failure, the switches first run a leader election phase before reconfiguring the chain.

Note that reconfiguration can also be done via an external coordination service run by switches that are not part of the chain. When the chain self-reconfigures, $2 f _ { s } + 1$ switches are needed to tolerate $f _ { s }$ switch crash failures, where $f _ { s }$ is the switch failure and is unrelated to the number $f$ of faulty replicas participating in the BFT protocol.

Adding switches to the chain is also performed in data plane and done similarly to prior work [17, 32]. Switches can rejoin the chain by sending a reconfiguration request to the leader. Once the new configuration is decided, the switch is added to the tail of the chain, where it requests the history from the previous switch. During synchronization time, the switch can participate and forward replication requests.

## 5 Analysis

Why source authentication is necessary. We rely on packet source authentication to establish mutual trust between the switch and replicas. Without this key primitive, Byzantine replicas may forge messages on behalf of other replicas or a switch. Thus, it allows replicas and the switch to authenticate the source of messages before they act on them. Note that anti-spoofing is not semantically different from any other authenticated BFT protocol, which is usually provided via digital signatures or MACs. In particular, it does not weaken or limit Byzantine behavior such as equivocation.

In-switch space and compute requirements. The switch only performs lightweight computations and never executes cryptographic primitives. Specifically, it only compares or performs simple arithmetic on integers.

The switch maintains two distinct types of state: the message digest history and the recovery/commit state. We give the breakdown of the size of the state, using the following variables:

• 𝐷 – size of the digest (bits),

• 𝑅 – number of replicas,

• $H _ { L }$ – history length before trimming (messages),

• 𝑆 – sequence number or NOP count size.

The total history data is $( D + R + 1 ) H _ { L } + ( D + S )$ . The first factor is the number of bits required to store the digest and the bitset for each sequence number, plus a single bit for the NOP flag. The second factor is for the latest digest of the message history with the latest committed sequence number. We can reduce this further to: $( D + 1 ) H _ { L } + ( D + S ) + R S$ by replacing bitsets with per-replica message counters. For recovery and commit states, we require a tristate array of size 𝑅, the sequence number to commit/recover, the NOP count and the commit block digest. This sums up to: $3 R + D + 2 S$

The total space is expressed as: $( D + 1 ) H _ { L } + ( D + S ) + R S +$ $3 R + D + 2 S$ For the following values $H _ { L } = 6 4 K , D = 2 5 6 .$ $R = 8 K , S = 3 2$ , the total space requirement is: ∼16Mbits. This fits within the switch data plane (§9.2).

The dominant factor here is the message digest history. We choose $H _ { L }$ such that it is big enough to hide the commitment latency, i.e., replicas always have requests to process during log trimming. This is because when replicas cannot finish the commit procedure and the switch runs out of space, it stops accepting requests as switches do not support dynamic allocations. In our experiments, we achieved full system throughput with a message digest history of size $H _ { L } = 5 1 2$

Scalability. A single Tofino switch pipeline can handle up to 1.2 billion packets per second [21], surpassing the throughput of a commodity CPU by several orders of magnitude. Therefore, SwitchBFT is designed to run on a single switch pipeline. The switch becomes a scalability bottleneck only with extremely large replica groups, where space or bandwidth constraints become the limiting factor. For instance, achieving such bottleneck conditions would necessitate a replica group of about 5K replicas if each processes packets at a rate of 220Kop/sec as we measure in our evaluation.

Replicas process a linear number of messages for commitments and recoveries, but handle only one packet in the fast path, regardless of the number of replicas. Further, the switch strives to reduce the message burden by aggregating responses during the recovery and commit phases, e.g., a replica only hears from the switch after 𝑓 + 1 NOP votes.

Read operations. SwitchBFT does not use cryptographic signatures, and therefore arbitrary reads need to be performed as quorum reads as outlined in §4.3. Reads may be optimized further by utilizing the switch, but we do not explore it in this work.

Slow path behavior. In SwitchBFT, the slow path can be seen as the need to recover lost packets, since that increases a replica’s time to commitment by a round trip. However, only the replica that lost the packet is affected. The recovery takes a little longer if many non-faulty replicas all lost the same message, in which case the switch needs to wait to aggregate enough NOP votes before the recovery completes. Even in this scenario, this process is significantly faster than the multiround view change protocols [10, 43], or even the message recovery protocol in other BFT algorithms [20].

Effect of Byzantine replicas. Byzantine replicas in SwitchBFT cannot trigger the slow path. Their only recourse is to attempt to diminish system throughput by consistently voting for NOP during recoveries. However, this tactic is equivalent to a Denial-of-Service attack, from which BFT protocols do not protect today. Fortunately, these irregularities may be readily identifiable by the switch, which can swiftly mitigate suspected malicious behavior from any replica.

Interplay between switch failures and BFT performance. When a non-head switch fails, replicas may face extra work post-recovery due to gaps in sequence numbers. These numbers continue to get increased by the chain head, but packets are not forwarded to the replicas during the failure. As a result, replicas would have to agree on many NOPs. To minimize this overhead, we propose two optimizations. First, reducing the message digest history length can limit the number of NOPs replicas must agree on. The minimal length of the message digest history is 512, which translates into about 33msec to recover the protocol in the worst case assuming 65𝜇s per NOP decision. We measure the NOP decision latency in §9.2. In addition, the recovery protocol could be extended to support sequence number ranges, allowing replicas to batch recovery messages. This is left for future work.

## 6 Correctness Proof Sketch

In this section, we briefly sketch the correctness argument for our protocol. The full proof is in Appendix C.

Theorem 1 (Safety (Informal)). Once a client receives 𝑓 + 1 identical acknowledgments, (1) the acknowledgment value represents the application state immediately after executing its most recent operation (2) the application will never be rolled back beyond this state.

We begin by arguing that our VUAB protocol is correct.

Lemma 1. The VUAB implementation is correct.

Sketch. Since the switch is correct by assumption, it always forwards the message it receives from the broadcaster, with a unique sequence number and having stored the digest that the broadcaster sent. Note that non-faulty processes only deliver non-⊥ values that were received from the switch and whose digest matches their locally computed hash. Furthermore, a correct broadcaster always sends its message with a correctly calculated digest that corresponds to the message’s hash. Therefore, validity and integrity are maintained. Due to the way the switch assigns sequence numbers, loss detection and lossy total ordering are maintained as well. Finally, due to digest verification before delivering each message, the verification property is also guaranteed. □

Note that a non-faulty replica 𝑟’s acknowledgement for a message with sequence number 𝑆 contains the result of applying the message in 𝑟’s 𝑆’th log slot to the application. By the correctness of VUAB, the message that 𝑟 applied to the application is the client’s original message. Since the client waits for 𝑓 + 1 identical acknowledgments, at least one of them must be from a non-faulty replica. Therefore, part (1) of the safety property holds.

To see why part (2) holds, consider the state of each message with ≤ 𝑆 in the switch, after a client receives 𝑓 + 1 identical acknowledgements for 𝑆. We define a message 𝑚 with sequence number 𝑆 to be decided if the switch has seen either (a) at least 𝑓 + 1 acknowledgments for 𝑚 from different replicas (called message-decision) or (b) at least 𝑓 + 1 ⟨RECOVER, 𝑆, NOP⟩ replies (NOP-decision). Note that once a message is decided, its decision cannot be reversed, and any replica that either tries to recover it or executes a log consistency verification will discover its decided value.

Recall that an acknowledgment for 𝑆 is considered by the switch as an acknowledgment for every message before 𝑆. Thus, at the time at which the client receives 𝑓 + 1 identical acknowledgments, all messages with sequence number ≤ 𝑆 have been decided (potentially a NOP-decision). Recall also that when acknowledging a message, replicas also execute a log-consistency verification, and the acknowledgment is dropped if the verification fails. Therefore, at least one of the 𝑓 + 1 acknowledgments received by a client must have arrived from a non-faulty replica with a consistent log, and therefore no message before 𝑆 will be rolled back in that replica’s log.

Theorem 2 (Liveness (Informal)). If no packets are dropped and all replicas receive a client message 𝑚 within a timeout Δ, then 𝑚 will be committed.

The liveness of the protocol stems from the way that the recovery protocol is implemented. In particular, if no messages are lost and all arrive within Δ timeout, no non-faulty replica will initiate a recovery operation for any message, and any non-faulty replica that responds to a recovery operation for any sequence number 𝑆 will send the message value (non-NOP). Thus, at most 𝑓 NOP responses can be collected for any recovery, and therefore no NOP decision will be reached.

## 7 Discussion

Deployment model. As depicted in Figure 1, SwitchBFT does not assume replicas are physically connected to the switch(es) running SwitchBFT. It only requires observing all protocol traffic among the replicas, and between them and the clients. This is enforced via source authentication, because replicas reject the protocol messages not originating at the SwitchBFT switch. Thus, network-wide anti-spoofing ensures that the switch address is unique and cannot be forged.

For the design of network-wide source authentication,<sup>3</sup> we take a similar approach to that proposed in previous work [47, 57]. Given that the physical topology within the datacenter changes infrequently [46], we maintain an accurate mapping between ingress ports and corresponding server IP addresses at each ToR switch. When a packet arrives with an IP address that does not match the mapped server, the switch discards it, effectively preventing packet spoofing across the network.

Since SwitchBFT does not rely on reliable broadcast, the VUAB mechanism can be realized entirely by the switch’s multicast engine. VUAB is scalable due to its best-effort nature, with no packet delivery guarantees. From the control plane perspective, the switch can maintain large multicast groups and large number of such groups (up to 64K) [22]. From the data plane perspective, VUAB is unreliable and as discussed in §5, lost messages only stall a specific replica, while the slow path is triggered only if many replicas lose the same message.

Virtualized environments. SwitchBFT will function without modifications in virtualized environments but requires several minor additions to the system for correct operation.

To work properly, SwitchBFT poses the following additional requirements. First, the physical switch should implement anti-spoofing at the virtual network layer, as the hypervisor is untrusted. Second, the switch must expose a virtual IP to be accessible to the VMs. Last, each physical machine may only run a single SwitchBFT replica, as a Byzantine hypervisor may compromise the network among the VMs, turning the replicas on the same host to Byzantine all at once. In fact, this requirement also applies to CFT, since co-locating replicas on the same physical resources does not improve fault tolerance. Accelerating signatures on SmartNICs. Accelerating signature logic is challenging due the inherently sequential computations. While it is possible to trade power and area for additional throughput, lowering the latency of modern x86 CPUs running at high clock frequencies is hard [2, 18]. A recent effort, TNIC [18], proposes a trusted NIC architecture that supports HMAC offload and implements a BFT consensus protocol. However, the latency of HMAC computation on TNIC is 2× higher than an x86 implementation. Even with further optimization, the TNIC protocol still requires crossreplica communication to commit messages and remains vulnerable to Byzantine behavior due to its leader-based design.

<table><tr><td rowspan="2">Platform</td><td colspan="3">Hardware capability</td></tr><tr><td>Deep parsing</td><td>Packet replication</td><td>Stateful operations</td></tr><tr><td>Intel Tofino [21]</td><td>160B</td><td>Yes</td><td>Yes</td></tr><tr><td>NVIDIA Spectrum [40]</td><td>512B</td><td>Yes</td><td>Yes (needs locking)</td></tr><tr><td>Juniper Trio [56]</td><td>200B</td><td>Yes</td><td>Yes (needs locking)</td></tr><tr><td>Xsight Labs X2 [54]</td><td>256B</td><td>Yes</td><td>Yes (needs locking)</td></tr></table>

Table 1: Comparison of switch platforms by support for SwitchBFT’s key data plane features.

Comparison to NOPaxos. The key design differences between SwitchBFT and NOPaxos stem from the failure model. In NOPaxos, replicas are assumed correct, so a lost message can be retrieved directly from a replica without additional verification. In contrast, because replicas in SwitchBFT may be Byzantine, their responses cannot be trusted without validation. To ensure correctness, we introduce the verifiable property to our VUAB protocol. Furthermore, since replicas may equivocate and we do not rely on signatures, the trusted switch orchestrates the recovery protocol. Finally, because the switch maintains digests of client messages, a log trimming mechanism is required. To this end, we introduce the commit ment protocol, which is executed periodically by replicas and enables the switch to trim its log while preserving correctness.

SwitchBFT on other switch architectures. SwitchBFT’s data plane requires three key hardware capabilities: (1) deep packet parsing and header modification, (2) stateful memory operations, (3) packet replication for multicast. To understand how these requirements map to other platforms, we analyze several switch architectures, including NVIDIA Spectrum [40], Juniper Trio [56], and Xsight Labs X2 [54]. The capabilities of each platform, as relevant to SwitchBFT, are summarized in Table 1.

All analyzed platforms support deep packet parsing and multicast replication. For example, the Xsight Labs X2 switch can parse up to 256B of headers and replicate a packet up to 8K times [53].

![](images/404875cf97789f7ba41782764a4ff8f850e633bec791f101aee06ece10746824.jpg)  
Figure 6: Logical pipeline view of the SwitchBFT P4 implementation.

Stateful operations are also supported on all switches, but performance may vary due to memory locking. In SwitchBFT, the most critical flow involves incrementing the sequence number, which requires a read-modify-write on the same memory location per client request. Yet, this operation runs at the rate that is determined by a single replica performance, which in our system is approximately 220Kop/sec. This rate is rather low for a switch increment operation even with locking, therefore unlikely to become a bottleneck. Updates to the digest store can be parallelized, since they involve independent writes to different memory locations distributed across different memory banks. The recovery and commit protocols execute at relatively low rates and do not impose significant load on the switch.

## 8 Implementation

We prototype SwitchBFT’s switch, packet source authentication and all the optimizations from Appendix §4.7, on a Tofino programmable switch in P4 [50] (∼1800 LOC). The client and replicas are implemented in Rust by extending NeoBFT’s publicly available code [20]. We replicate the switch’s state using chain replication and Paxos for reconfigurations, with no control plane involvement, as demonstrated by previous work [15, 27, 32]. Additionally, we implement NOPaxos [31] in P4, and the client and replica code in Rust.

The implementation presents challenges due to several factors, including the significant register footprint of storing 256-bit digests on the switch, which consumes a third of the available stages, and the extended data dependencies between protocol messages.

Our implementation avoids blocking during the COMMIT procedure. Specifically, when initiated by a replica, we opt not to block recoveries for sequence numbers within the committed digest block. Instead, we validate the initial state of the COMMIT procedure at decision time. For instance, if a NOP decision was made for a sequence number before commit completion, the commit fails upon receiving the 𝑓 +1th COMMIT by the switch. This optimization not only facilitates implementation but also prevents Byzantine replicas from obstructing recovery procedures by issuing spurious COMMITs.

P4 implementation details. As shown in Figure 6, the core data structure is the digest store, comprising of 8 register arrays, each with 32-bit elements. This width is the maximum that can be read and written in a single stateful ALU operation. The digest store can hold up to 64K entries, distributed across four pipeline stages—double the size of the commit block. We logically divide the register store into two windows: one stores the digests of incoming client requests, while the other is used for commitment by the replicas. If the digest store becomes full, the switch blocks new client requests. Upon completion of the commit protocol, the windows are swapped.

<table><tr><td>CPU</td><td>2× Intel Xeon Silver 4216 CPU @ 2.10GHz (16 cores per socket)</td></tr><tr><td>NIC</td><td>2× Intel E810 100Gbps NIC</td></tr><tr><td>Switch</td><td>2× EdgeCore Wedge 100BF-32X (Intel Tofino 1)</td></tr><tr><td>OS/Kernel</td><td>Ubuntu Server 20.04 LTS / 5.4.0-131-generic</td></tr></table>

Table 2: Hardware and software details of the testbed.

![](images/5b653c138454180be1297181a2c508acd4bdac66872382dc1cdf33011df3d14e.jpg)  
Figure 7: Testbed topology.

To address the dependency between commit and sequence number allocation, since each register can be accessed once by each packet, the final commit packet is recirculated to update the latest committed sequence number, which is stored at the beginning of the pipeline.

Each client request is assigned the next available sequence number, and its digest is stored in the digest store at the corresponding indexed entry. The request is then sent via multicast to all replicas using the switch’s multicast engine. Finally, generated packets are updated with per-replica routing infor mation in the egress pipeline.

Switch resource utilization. We report the switch resource utilization of our prototype on a Tofino switch in Appendix A. Limitations. The current prototype supports up to 8K replicas, a digest store size of up to 64K, and digests of up to 256 bits. In addition, for simplicity, we assume FIFO ACK delivery from replicas, so we replace bitsets with a single counter per-replica to track unique ACKs from replicas.

## 9 Evaluation

Setup. Table 2 and Figure 7 summarize the hardware and network topology used in the experiments. We run all the replicas and clients on a single machine, each in its own network namespace, while forcing all communications through the switch.<sup>4</sup> Each replica is pinned to two physical cores on the server. There are two physical switches, each with two independent processing pipes, thus each acts as two switches. The switches are configured to form a replication chain. Since in the topology, the head switch is the only one connected to the clients and replicas, each packet traverses it twice, the first time running SwitchBFT logic, and the second only to forward to the destination.

Unless stated otherwise, we configure the system to tolerate the failure of a single switch. To achieve this, we use two pipes from the first switch and one pipe from the second switch as three independent switches. In total, the system operates with three switch replicas in a self-reconfiguring chain.

Baselines. We compare SwitchBFT against the following baselines: Unreplicated (a single replica), PBFT [10], Zyzzyva [43], Zyzzyva with one Byzantine replica (Zyzzyva-F), MinBFT [19] (with emulated SGX overhead, as done in NeoBFT [20]), HotStuff [34], and Neo-HM (with a lowsecurity HMAC) and Neo-PK (that requires an FPGA in a switch) which run code in a switch [20]. Since we do not have the switch with an FPGA necessary to run Neo-PK, we use a fixed signature for every client request, let replicas verify it to emulate the associated CPU overhead, but always assume a success. Batching is supported by all baselines, except for Neo-HM and Unreplicated. Unless stated otherwise, we run all protocols using the minimum number of replicas to tolerate a single Byzantine failure.

SwitchBFT configuration. We set the commit block size to 32K. Thus, a single experiment at the maximum message rate encounters about 7 in-switch digest log trimming/sec. Trimming is performed in all the experiments.

## 9.1 End-to-end Performance

Protocol performance. We run a replicated Echo server where each replica sends back the message received from the client, thus highlighting the performance without applicationrelated CPU load.

Figure 8 shows the throughput vs. 99th percentile latency. SwitchBFT reaches the same maximum throughput as NOPaxos. Its latency is within the measurement error (1%) compared to NOPaxos when approaching the maximum throughput at 213Kop/sec, and about 3% higher at low load. This is expected: it adds digest verification per message and the overhead of switch replication, both only a few 𝜇sec.

Compared to Neo-HM, SwitchBFT has 20% lower latency under light load, as Neo-HM requires packet recirculations for computing HMAC in a switch. This also translates to 10% higher throughput at the latency at which SwitchBFT reaches ∼220Kreq/sec. We note that Neo-HM uses a low-security hash function and requires 3 𝑓 + 1 replicas.

Neo-PK incurs much higher latency because it buffers multiple messages before processing them. Without batching, verifying every request would limit the maximum throughput to ∼15Kop/sec given the 2 CPU cores we allocate for each replica. Zyzzyva and MinBFT also use batching to offset the signature overhead. Finally, HotStuff, PBFT, and Zyzzyva-F are much slower, as they require more communication rounds in the fast path and incur signature-related overheads.

![](images/196233b6395fc8aa297f1fa531d941a24e6df0335e82b8130971b45f43fcbadb.jpg)  
Figure 8: 99p Latency-throughput of all evaluated systems for the replicated Echo server. SwitchBFT outperforms all BFT baselines, and matches the performance of NOPaxos.

![](images/0ad9daa671f5dd9a95679e6bb925a68e32cf92956f35fb36e3f7850e0f21b6d8.jpg)  
Figure 9: The maximum throughput of a replicated KV store.

Key-Value store. We run a BTree-based Key-Value (KV) store as in NeoBFT [20], with 32B/128B keys/values, 1:1 GET to SET ratio, and 100K distinct keys. As shown in Figure 9, SwitchBFT’s throughput is the same as NOPaxos, and only 1% lower than Unreplicated. Neo-HM and Neo-PK outperform the other baselines, but the rest are slower because batching is less effective for larger payloads.

## 9.2 Analysis

Scalability. The scalability of a BFT system is typically evaluated along two dimensions: increasing the number of clients and their request rates, and increasing the replica group size. The former highlights the maximum throughput of the BFT core mechanisms, and the latter demonstrates the efficiency of the I/O substrate. Ideally, we would like to characterize how SwitchBFT behaves across both dimensions. However, a full end-to-end scaling experiment cannot sufficiently stress the switch hardware, since the maximum throughput is inherently limited by the single-threaded CPU performance of an individual replica. As we show below, saturating the switch would require thousands of CPU replicas.

Therefore, to evaluate SwitchBFT under stress, we implement replicas directly on the switch. In this experiment, SwitchBFT logic is unchanged, but replicas are implemented in P4 and execute a simple Echo server on a switch. This setup allows us to measure the maximum throughput SwitchBFT can reach with unrealistically fast replicas. One switch pipeline executes the SwitchBFT protocol, while the other pipeline runs the replicas. The client is executed on the switch too, by sending requests using the switch’s packet generator. It transmits minimum-sized requests (78B) at line rate (100Gbps). We use another switch to double the request rate.

The switch has a fixed processing capacity, which is shared among client requests, per-replica requests, and their acknowledgments. This creates a tradeoff: allocating bandwidth to maximize the client request rate requires fewer replicas, whereas increasing the replica group size stresses the multicast engine but reduces the achievable request rate.

To explore both dimensions, we evaluate two configurations: (1) 3 replicas, the minimum for BFT with one failure, and (2) 8K replicas, the maximum supported by our prototype. In the 3-replica experiment, two clients generate load while each replica receives requests through four distinct ingress ports. This setup introduces out-of-order arrivals, and to stress-test SwitchBFT’s in-switch logic, we configure replicas to acknowledge requests without necessarily processing all preceding ones, while still enforcing in-order commit triggers. This design makes replicas respond faster, thereby increasing the load on SwitchBFT. Under this workload, SwitchBFT reaches a throughput of 300Mop/sec, fully utilizing the switch’s packet-processing capacity.

In the 8K-replica experiment, SwitchBFT also saturates the switch’s processing capacity, achieving the throughput of 135 Kops/sec. This experiment shows that SwitchBFT can easily scale to such large replica group sizes, and is constrained by the available in-switch bandwidth alone.

Finally, we validate our scalability analysis (§5) by fixing the request rate at 220Kop/sec and measuring the maximum replica group size the switch can sustain without packet loss. We find that the system supports up to 5K replicas, matching our analysis, and the throughput degradation observed when scaling to 8K replicas follows the expected linear trend, consistent with the bandwidth tradeoff discussed above.

Performance vs. message size. We measure performance while varying client message sizes, and also evaluate the performance impact of different hash functions for producing the message digest. These include 2 SHA256 implementations – the standard SHA256 [51], and an optimized SHA256 implementation utilizing AVX instructions – as well as BLAKE3 [23, 45]. The results are shown in Figure 10. For messages under 256B, all the implementations achieve similar throughput. However, for larger messages, SwitchBFT is up to 14% slower than NOPaxos with the fastest BLAKE3 hash function. This highlights that SwitchBFT works with any hash function as switches do not execute one, unlike NeoBFT. Latency overhead of multi-switch state replication. We vary the number of switches in the data plane state replication chain from 1 (no redundancy) to 4 and measure the latency of a single client request. To achieve strong consistency, all the messages from the clients and replicas traverse all switches in the chain from the head to the tail, and only then reach their destination. Table 3 shows that each switch in the chain introduces an additional latency of 2𝜇sec at 90p.

![](images/d049ee21a50f9572980e2d3eec6673fb7a5176f744a29d3ffe9b68880b8c2e13.jpg)  
Figure 10: Throughput vs. message size for different hash algorithms to compute message digest. Higher is better.

<table><tr><td>#switches</td><td>1</td><td>2</td><td>3</td><td>4</td></tr><tr><td>Latency [µsec] (90/95/99p)</td><td>56/60/72</td><td>58/62/72</td><td>60/63/73</td><td>62/66/76</td></tr></table>

Table 3: Client-observable latency for a different number of switches in the data plane state replication chain. Adding three switches to the chain adds only 6 𝜇sec.

Performance under switch failure. We run a chain with 4 switches and measure the performance when the head switch fails. Recovering from a leader switch failure requires electing a new leader and running Paxos to agree on the new chain con figuration. We set the heartbeat timeout between the switches to 50msec and the client retransmission timeout to 10msec.

We start with four active switches in the chain. We run SwitchBFT at maximum throughput, and then simulate a failure by reconfiguring the head switch to function solely as a forwarding switch. The results are shown in Figure 11. When the head switch fails, throughput immediately drops to zero, as expected. After the timeout, the tail switch detects the failure, and the switches run the leader election protocol and agree on the new chain configuration. During this period, client requests are not forwarded to replicas by the chain. The recovery process completes right after the failure is detected. We validate this result by rerunning the experiment with a 30msec heartbeat timeout between the switches.

We also evaluate the worst-case scenario where the head switch fails after a middle switch failure. In this simulation, the failed head switch continues to increment sequence numbers, leading to gaps that require replicas to agree on NOPs after recovery. This added overhead doubles the duration of zero client-observable throughput. Replicas had to agree on 535 NOPs, taking 35ms (averaging 65𝜇s per NOP agreement). This occurs because the process is fully serial, and can be reduced by batching recovery requests.

![](images/8b3eb8a4e39e64182704ffaf79f8a26f663ce9b4d8e568e294758411d0e25cc7.jpg)  
Figure 11: SwitchBFT’s worst-case throughput under the chain head or middle switch failure for different timeout values.

![](images/bdf6f28adcb603eb97e799e7e0c41fe521288a11f5119c8297411becf8eb07c5.jpg)  
Figure 12: Throughput vs. packet drop probability, with two and three replicas in SwitchBFT compared to NeoBFT.

Resilience to packet drops. We vary the drop probability from 0.001% to 1% and report the throughput with one or two failures, denoted as SwitchBFT-2R (2 replicas), and SwitchBFT-3R (3 replicas).

The results are shown in Figure 12. SwitchBFT maintains consistent throughput irrespective of the replica group size. It retains ∼93% of its throughput even at drop probabilities as high as 1:1000. However, at a drop ratio of 1:200, the throughput is reduced by approximately 20%. In addition, as expected, SwitchBFT-3R performs better at larger drop rates, because with more replicas, the probability of losing the same message in all replicas is lower, so the are fewer periods in which replicas are blocked while deciding on NOP.

Neo-HM’s throughput cannot be measured beyond the drop probability of 1:1000, as the requests were dropped by all replicas and deemed unrecoverable due to the lack of the consensus recovery protocol in the author’s implementation.

At a drop ratio of 1:1000, Neo-HM throughput suffers a 12% decline. In contrast, Neo-PK exhibits significant throughput degradation with more drops because replicas need to verify the signatures of lost messages before resuming operation.

## 10 Related Work

BFT consensus with trusted components. Utilizing trusted components to mitigate equivocation has been a longstanding line of research [5, 6, 8, 16, 18–20, 28, 33, 36, 55]. TrInc [16] and MinBFT [19] utilize trusted counters for message sequencing, A2M [9] utilizes append-only logs, TNIC [18] utilizes trusted NICs for message authentication. NeoBFT [20] and uBFT [35] leverage central trusted components, using a network switch and disaggregated memory respectively. However, none of the above reach the performance of CFT protocols in the fast path, and all suffer from a significant performance drop in the slow path.

Comparison with in-switch BFT. NeoBFT relies on a trusted network switch similar to SwitchBFT. It has two versions: a less secure one with a low-security HMAC computed in the switch, and a secure one with a trusted FPGA for computing signatures. The following table shows the benefits of SwitchBFT, in particular, support for more failures, faster NOP agreement, and no verification costs. Further, SwitchBFT is more resilient to Byzantine failures because it has no leader replica hence no costly view changes.

<table><tr><td></td><td>NeoBFT [20]</td><td>SwitchBFT</td></tr><tr><td>Replicas</td><td>3f+1</td><td>2f+1</td></tr><tr><td>NOP agreement</td><td>PBFT</td><td>2 message rounds</td></tr><tr><td>Crypto-based authentication</td><td>Yes</td><td>No</td></tr><tr><td>Fast-path com. rounds</td><td>1</td><td>1</td></tr><tr><td>View change triggered by</td><td>Switch failure Byzantine leader</td><td>No</td></tr></table>

BFT without signatures. PBFT [10] proposed an optimization for their protocol that uses authenticators, HMACs vectors, instead of signatures. Still, it requires more replicas and communication rounds than SwitchBFT to commit a request.

Other works have studied the information-theoretic setting, in which no cryptography is used at all [1,14,38]. Most remain theoretical and require 3 𝑓 + 1 replicas to tolerate 𝑓 failures.

Clement et al. [13] showed that both signatures and equivocation prevention are needed to solve BFT agreement with 2 𝑓 + 1 replicas. However, it only considers local trusted components. SwitchBFT shows that neither is necessary with a central trusted component, even with limited resources.

Accelerating the slow path. Aardvark [13] proposed a design for BFT protocols by avoiding optimizations that decrease the slow-path performance. There has been a recent surge of interest in leaderless protocols that avoid the slowdown due to leader failure [29, 37, 49, 58]. SwitchBFT achieves similar robust performance by relying on the trusted switch to coordinate agreement, without a leader. Thus, Byzantine failures do not affect the system’s performance. Despite using a switch as a lightweight leader, the switch failover time is extremely quick.

In-network primitives. Strengthening network guarantees through in-network primitives has been extensively studied. For instance, NOPaxos [31] and Eris [25] demonstrated the efficacy of in-network sequencing in developing faster CFT and distributed transaction systems. Additionally, NeoBFT [20] illustrated the integration of in-network sequencing with message authentication. SwitchBFT builds upon this line of work and leverages another in-network primitive, packet source authentication, in its design.

## 11 Conclusions

SwitchBFT achieves performance that matches the state-ofthe-art CFT protocols while tolerating Byzantine faults. By leveraging trusted switches and in-network packet source authentication, largely overlooked in prior BFT protocols, SwitchBFT offers robustness and efficiency in data center environments. Formal proofs and extensive evaluations demonstrate SwitchBFT’s correctness, superior performance, and resilience to packet loss and switch failures.

## Acknowledgments

We thank the anonymous reviewers and our shepherd, Vincent Liu, for their insightful comments and constructive feedback. We gratefully acknowledge support from Israel Science Foundation (grants 1998/22 and 3673/25).

## References

[1] Ittai Abraham, Naama Ben-David, and Sravya Yandamuri. Efficient and Adaptively Secure Asynchronous Binary Agreement via Binding Crusader Agreement. In Proceedings ofthe 2022 ACM Symposium on Principles of Distributed Computing, pages 381–391, 2022.

[2] Rashmi Agrawal, Ji Yang, and Haris Javaid. Efficient FPGA-based ECDSA Verification Engine for Permissioned Blockchains. In 2022 IEEE 33rd International Conference on Application-specific Systems, Architectures and Processors (ASAP), pages 148–155. IEEE, 2022.

[3] Aguilera, Marcos K and Ben-David, Naama and Guerraoui, Rachid and Papuc, Dalia and Xygkis, Athanasios and Zablotchi, Igor. Frugal Byzantine Computing. In 35th International Symposium on Distributed Computing, 2021.

[4] Amazon. Blockchain on AWS. https://aws.amazon .com/blockchain/.

[5] Johannes Behl, Tobias Distler, and Rüdiger Kapitza. Hybrids on Steroids: SGX-Based High Performance BFT. In Proceedings ofthe Twelfth European Conference on Computer Systems, pages 222–237, 2017.

[6] Naama Ben-David and Kartik Nayak. Brief Announcement: Classifying Trusted Hardware via Unidirectional Communication. In Proceedings of the 2021 ACM Symposium on Principles of Distributed Computing, pages 191–194, 2021.

[7] Alysson Bessani, João Sousa, and Eduardo EP Alchieri. State machine replication for the masses with bft-smart. In 2014 44th Annual IEEE/IFIP International Conference on Dependable Systems and Networks, pages 355– 362. IEEE, 2014.

[8] Alysson Neves Bessani, Miguel Correia, Joni da Silva Fraga, and Lau Cheuk Lung. Sharing Memory between Byzantine Processes using Policy-Enforced Tuple Spaces. IEEE Transactions on Parallel and Distributed Systems, 20(3):419–432, 2008.

[9] Byung-Gon Chun, Petros Maniatis, Scott Shenker, and John Kubiatowicz. Attested Append-Only Memory: Making Adversaries Stick to their Word. ACM SIGOPS Operating Systems Review, 41(6):189–204, 2007.

[10] Miguel Castro and Barbara Liskov. Practical Byzantine Fault Tolerance and Proactive Recovery. ACM Transactions on Computer Systems (TOCS), 20(4):398–461, 2002.

[11] Cisco. Port ACLs (PACLs) and VLAN ACLs (VACLs). https://www.cisco.com/c/en/us/td/docs/swit ches/lan/catalyst6500/ios/12-2SX/configura tion/guide/book/vacl.html, 2023.

[12] Allen Clement, Flavio Junqueira, Aniket Kate, and Rodrigo Rodrigues. On the (Limited) Power of Non-Equivocation. In Proceedings of the 2012 ACM symposium on Principles of distributed computing, pages 301–308, 2012.

[13] Allen Clement, Edmund Wong, Lorenzo Alvisi, and Mirco Marchetti. Making byzantine fault tolerant systems tolerate byzantine faults. In 6th USENIX Symposium on Networked Systems Design and Implementation (NSDI 09). USENIX Association, April 2009.

[14] Tyler Crain. Two more algorithms for randomized signature-free asynchronous binary byzantine consensus with $t < n / 3$ and $o ( n ^ { 2 } )$ messages and 𝑜(1) round expected termination. arXiv preprint arXiv:2002.08765, 2020.

[15] H. T. Dang, P. Bressana, H. Wang, K. S. Lee, N. Zilberman, H. Weatherspoon, M. Canini, F. Pedone, and

R. Soulé. P4xos: Consensus as a Network Service. IEEE/ACM Transactions on Networking, pages 1–13, 2020.

[16] Dave Levin, John R. Douceur, Jacob R. Lorch, and Thomas Moscibroda. TrInc: Small trusted hardware for large distributed systems. In 6th USENIX Symposium on Networked Systems Design and Implementation (NSDI 09), Boston, MA, April 2009. USENIX Association.

[17] Pedro Fouto, Nuno Preguiça, and Joao Leitão. High Throughput Replication with Integrated Membership Management. In 2022 USENIX Annual Technical Conference (USENIX ATC 22), pages 575–592, Carlsbad, CA, July 2022. USENIX Association.

[18] Dimitra Giantsidi, Julian Pritzi, Felix Gust, Antonios Katsarakis, Atsushi Koshiba, and Pramod Bhatotia. TNIC: A Trusted NIC Architecture. In Proceedings of the 30th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 2, ASPLOS ’25, page 1282–1301, New York, NY, USA, 2025. Association for Computing Machinery.

[19] Giuliana Santos Veronese, Miguel Correia, Alysson Neves Bessani, Lau Cheuk Lung, and Paulo Verissimo. Efficient Byzantine Fault Tolerance. IEEE Transactions on Computers, 62(1):16–30, 2011.

[20] Guangda Sun, Mingliang Jiang, Xin Zhe Khooi, Yunfan Li, and Jialin Li. NeoBFT: Accelerating Byzantine Fault Tolerance Using Authenticated In-Network Ordering. In Proceedings ofthe ACM SIGCOMM 2023 Conference, pages 239–254, 2023.

[21] Intel. Tofino. https://www.intel.com/content/ww w/us/en/products/network-io/programmable-e thernet-switch/tofino-series/tofino.html.

[22] Intel. Tofino Native Architecture. https://github.c om/barefootnetworks/Open-Tofino.

[23] Jack O’Connor, Jean-Philippe Aumasson, Samuel Neves, Zooko Wilcox-O’Hearn. BLAKE3. https: //github.com/BLAKE3-team/BLAKE3.

[24] Jean-Philippe Aumasson and Daniel J. Bernstein. SipHash: A Fast Short-Input PRF. In International Conference on Cryptology in India, pages 489–508. Springer, 2012.

[25] Jialin Li, Ellis Michael, and Dan R. K. Ports. Eris: Coordination-Free Consistent Transactions Using In-Network Concurrency Control. In Proceedings ofthe 26th Symposium on Operating Systems Principles, pages 104–120, 2017.

[26] Jiarong Xing, Kuo-Feng Hsu, Yiming Qiu, Ziyang Yang, Hongyi Liu, and Ang Chen. Bedrock: Programmable Network Support for Secure RDMA Systems. In 31st USENIX Security Symposium (USENIX Security 22), pages 2585–2600, 2022.

[27] Xin Jin, Xiaozhou Li, Haoyu Zhang, Nate Foster, Jeongkeun Lee, Robert Soulé, Changhoon Kim, and Ion Stoica. NetChain: Scale-Free Sub-RTT Coordination. In 15th USENIX Symposium on Networked Systems Design and Implementation (NSDI 18), pages 35–49, Renton, WA, April 2018. USENIX Association.

[28] Rüdiger Kapitza, Johannes Behl, Christian Cachin, Tobias Distler, Simon Kuhnle, Seyed Vahid Mohammadi, Wolfgang Schröder-Preikschat, and Klaus Stengel. CheapBFT: Resource-efficient Byzantine Fault Tolerance. In Proceedings of the 7th ACM european conference on Computer Systems, pages 295–308, 2012.

[29] Karolos Antoniadis, Julien Benhaim, Antoine Desjardins, Poroma Elias, Vincent Gramoli, Rachid Guerraoui, Gauthier Voron, and Igor Zablotchi. Leaderless consensus. Journal ofParallel and Distributed Comput ing, 176:95–113, 2023.

[30] kernel.org. IPVLAN Driver HOWTO. https://docs .kernel.org/networking/ipvlan.html.

[31] Jialin Li, Ellis Michael, Adriana Szekeres, Naveen Kr. Sharma, and Dan R. K. Ports. Just Say NO to Paxos Overhead: Replacing Consensus with Network Ordering. In Proceedings of the 12th USENIX Symposium on Operating Systems Design and Implementation (OSDI ’16), Savannah, GA, USA, November 2016. USENIX.

[32] Lior Zeno, Dan R. K. Ports, Jacob Nelson, Daehyeok Kim, Shir Landau-Feibish, Idit Keidar, Arik Rinberg, Alon Rashelbach, Igor De-Paula, and Mark Silberstein. SwiSh: Distributed Shared State Abstractions for Programmable Switches. In 19th USENIX Symposium on Networked Systems Design and Implementation (NSDI 22), pages 171–191, 2022.

[33] Dahlia Malkhi, Michael Merritt, Michael K Reiter, and Gadi Taubenfeld. Objects shared by Byzantine processes. Distributed Computing, 16:37–48, 2003.

[34] Maofan Yin, Dahlia Malkhi, Michael K. Reiter, Guy Golan Gueta, and Ittai Abraham. HotStuff: BFT Con sensus with Linearity and Responsiveness. In Proceedings of the 2019 ACM Symposium on Principles of Distributed Computing, pages 347–356, 2019.

[35] Marcos K Aguilera, Naama Ben-David, Rachid Guerraoui, Antoine Murat, Athanasios Xygkis, and Igor

Zablotchi. uBFT: Microsecond-Scale BFT using Disaggregated Memory. In Proceedings ofthe 28th ACM International Conference on Architectural Supportfor Programming Languages and Operating Systems, Volume 2, pages 862–877, 2023.

[36] Miguel Correia, Nuno Ferreira Neves, and Paulo Verissimo. How to Tolerate Half Less One Byzantine Nodes in Practical Distributed Systems. In Proceedings of the 23rd IEEE International Symposium on Reliable Distributed Systems, 2004., pages 174–183. IEEE, 2004.

[37] Iulian Moraru, David G Andersen, and Michael Kaminsky. There Is More Consensus in Egalitarian Parliaments. In Proceedings of the Twenty-Fourth ACM Symposium on Operating Systems Principles, pages 358– 372, 2013.

[38] Achour Mostéfaoui, Hamouma Moumen, and Michel Raynal. Signature-Free Asynchronous Binary Byzantine Consensus with $t < n / 3 , O ( n ^ { 2 } )$ Messages, and 𝑂(1) Expected Time. J. ACM, 62(4), September 2015.

[39] NextPlatform. Hyperscalers ready to run barefoot in the datacenter. https://www.nextplatform.com/2017/ 01/30/hyperscalers-ready-run-barefoot-dat acenter.

[40] NVIDIA. NVIDIA Spectrum-4. https://nvdam.wi den.net/s/pjlcwnrdbn/ethernet-switches-spe ctrum-4-asic-datasheet-us.

[41] NVIDIA. HowTo Configure Filtering Rules on Mellanox Ethernet Switches (ACLs, IP Filtering). https: //enterprise-support.nvidia.com/s/article/ howto-configure-filtering-rules-on-mellano x-ethernet-switches--acls--ip-filtering-x, 2022.

[42] Ji Qi, Xusheng Chen, Yunpeng Jiang, Jianyu Jiang, Tianxiang Shen, Shixiong Zhao, Sen Wang, Gong Zhang, Li Chen, Man Ho Au, and Heming Cui. Bidl: A High-throughput, Low-latency Permissioned Blockchain Framework for Datacenter Networks. In Proceedings of the ACM SIGOPS 28th Symposium on Operating Systems Principles, SOSP ’21, page 18–34, New York, NY, USA, 2021. Association for Computing Machinery.

[43] Ramakrishna Kotla, Lorenzo Alvisi, Mike Dahlin, Allen Clement, and Edmund Wong. Zyzzyva: Speculative Byzantine Fault Tolerance. In Proceedings of twentyfirst ACM SIGOPS symposium on Operating systems principles, pages 45–58, 2007.

[44] Phillip Rogaway and Thomas Shrimpton. Cryptographic Hash-Function Basics: Definitions, Implications, and Separations for Preimage Resistance, Second-Preimage Resistance, and Collision Resistance. In Fast Software Encryption: 11th International Workshop, FSE 2004, Delhi, India, February 5-7, 2004. Revised Papers 11, pages 371–388. Springer, 2004.

[45] Markku-Juhani O. Saarinen and Jean-Philippe Aumasson. The BLAKE2 Cryptographic Hash and Message Authentication Code (MAC). RFC 7693, November 2015.

[46] Alan Shieh, Srikanth Kandula, Albert Greenberg, Changhoon Kim, and Bikas Saha. Sharing the Data Center Network. In 8th USENIX Symposium on Networked Systems Design and Implementation (NSDI 11), 2011.

[47] Alan Shieh, Srikanth Kandula, and Emin Gun Sirer. SideCar: Building Programmable Datacenter Networks without Programmable Switches. In Proceedings of the 9th ACM SIGCOMM Workshop on Hot Topics in Networks, Hotnets-IX, New York, NY, USA, 2010. Association for Computing Machinery.

[48] Swati Goswami, Nodir Kodirov, Craig Mustard, Ivan Beschastnikh, and Margo Seltzer. Parking Packet Payload with P4. In Proceedings ofthe 16th International Conference on Emerging Networking EXperiments and Technologies, pages 274–281, 2020.

[49] Adriana Szekeres, Michael Whittaker, Jialin Li, Naveen Kr Sharma, Arvind Krishnamurthy, Dan R. K. Ports, and Irene Zhang. Meerkat: Multicore-scalable replicated transactions following the zero-coordination principle. In Proceedings of the Fifteenth European Conference on Computer Systems, pages 1–14, 2020.

[50] The P4 Language Consortium. P4<sub>16</sub> Language Specification. https://p4.org/p4-spec/docs/P4-16-v1. 2.0.html.

[51] Tony Hansen and Donald E. Eastlake 3rd. US Secure Hash Algorithms (SHA and SHA-based HMAC and HKDF). RFC 6234, May 2011.

[52] Robbert van Renesse and Fred B. Schneider. Chain Replication for Supporting High Throughput and Availability. In Proceedings ofthe 6th Conference on Symposium on Operating Systems Design and Implementation, OSDI’04, page 7, USA, 2004. USENIX Association.

[53] Xsight Labs. X-Switch ISA (XISA). https://xsig htlabs.com/wp-content/uploads/2025/03/XISA\_ Public-.pdf.

[54] Xsight Labs. X2 Programmable Ethernet Switch. http s://xsightlabs.com/products/.

[55] Sravya Yandamuri, Ittai Abraham, Kartik Nayak, and Michael K Reiter. Communication-Efficient BFT Using Small Trusted Hardware to Tolerate Minority Corruption. In 26th International Conference on Principles of Distributed Systems (OPODIS 2022). Schloss-Dagstuhl-Leibniz Zentrum für Informatik, 2023.

[56] Mingran Yang, Alex Baban, Valery Kugel, Jeff Libby, Scott Mackie, Swamy Sadashivaiah Renu Kananda, Chang-Hong Wu, and Manya Ghobadi. Using Trio - Juniper Networks’ Programmable Chipset - for Emerging In-Network Applications. In Proceedings of the ACM SIGCOMM 2022 Conference, SIGCOMM ’22, page 633–648, New York, NY, USA, 2022. Association for Computing Machinery.

[57] Lior Zeno, Ang Chen, and Mark Silberstein. In-Network Address Caching for Virtual Networks. In Proceedings of the ACM SIGCOMM 2024 Conference, ACM SIG-COMM ’24, page 735–749, New York, NY, USA, 2024. Association for Computing Machinery.

[58] Irene Zhang, Naveen Kr Sharma, Adriana Szekeres, Arvind Krishnamurthy, and Dan R. K. Ports. Building Consistent Transactions with Inconsistent Replication. ACM Transactions on Computer Systems (TOCS), 35(4):1–37, 2018.

## A Switch Resource Utilization

Table 4 summarizes the average per-stage resource utilization for the 64K history register size and up to 8K replicas configuration.

<table><tr><td>Resource</td><td>Utilization</td><td>Resource</td><td>Utilization</td></tr><tr><td>Match Crossbar</td><td>12.76%</td><td>TCAM</td><td>1.74%</td></tr><tr><td>Meter ALU</td><td>62.50%</td><td>VLIW Instruction</td><td>18.49%</td></tr><tr><td>Gateway</td><td>35.42%</td><td>Hash Bits</td><td>8.77%</td></tr><tr><td>SRAM</td><td>27.19%</td><td></td><td></td></tr></table>

Table 4: The average per-stage resource utilization with a 64K register and up to 8K replicas support.

## B Pseudocode for SwitchBFT

The pseudocode for VUAB is presented in Algorithm 1, and the pseudocode for SwitchBFT is provided in Algorithm 2.

## C Correctness Proof

In the proof, we refer to the switch as a sequencer to signify its role in the protocol. We make the following assumptions for the proofs, all of which have been discussed and justified in the body of the paper.

(A1) The sequencer is correct and does not fail.

(A2) The hash function used for computing digests is a perfect hash function.

(A3) Messages are source authenticated by the network, i.e., the id of the sender of a message is always known.

(A4) Replicas and clients only receive messages directly from the sequencer.

Assumption (A1) is made solely for the purpose of the proof. We explicitly relax this assumption using a well-known state replication mechanism (chain replication) in §4.8. Assumption (A2) states that the cryptographic hash function is collision resistant, as is standard in BFT protocols [10,20,34,43].<sup>5</sup>

Note that Assumption (A4) can be enforced by having nonfaulty replicas or clients ignore any message not received from the sequencer (by Assumption (A3), a receiver knows if a given message is from the sequencer).

## C.1 Correctness of VUAB

We begin by proving the correctness of the VUAB protocol, with pseudocode provided in Algorithm 1.

Lemma 2 (Validity). In executions ofAlgorithm 1 without message loss or reordering, if a non-faulty process broadcasts a message 𝑚, then all non-faulty processes deliver 𝑚.

Proof. If a non-faulty process broadcasts a message 𝑚, then it calculates a correct digest $D = h ( m )$ and sends $\langle m , D \rangle$ to the sequencer. In an execution in which there is no message loss, this eventually reaches the sequencer. Since, by assumption, the sequencer is correct (A1), it adds a new sequence number, larger than any used before, stores 𝐷 and sends it to all processes on line 7. If messages are not lost, all non-faulty processes eventually receive this message and handle it on line 42. The condition of the while loop on line 43 is not met, and, since last only gets updated to the largest sequence number ever seen, in execution with no message reordering, $\langle m , s e q \rangle$ has 𝑠𝑒𝑞 = 𝑙𝑎𝑠𝑡 + 1 on line 46. Therefore, 𝑚 is appended to the pending set of each non-faulty process, and since the hash function is assumed not to generate collisions (A2) and since messages are unique, 𝑚 is eventually delivered. □

Lemma 3 (Integrity). For any broadcast message 𝑚, every non-faulty process executing Algorithm 1 delivers 𝑚 at most once.

Proof. Note that since the sequencer is correct (A1), it only ever forwards each message it receives once. Therefore, each process receives each broadcast message at most once. When a process receives a message, it places it in its pending list at most once, and therefore delivers it at most once. □

Observation 1 (Uniqueness). If 𝑚<sub>𝑖</sub>, 𝑆 and 𝑚 <sub>𝑗</sub>, 𝑆 are messages received by non-faulty processes, where both have the same sequence number, then $m _ { i } = m _ { j }$

Proof. By assumptions (A3) and (A4), sequenced messages are only received from the sequencer. Moreover, since the sequencer is correct (A1) and assigns monotonically increasing sequence numbers to messages, two different messages cannot be assigned the same sequence number. □

Lemma 4 (Lossy Total Ordering.). For any two non-faulty processes executing Algorithm 1, if the 𝑘-th deliver invocation returns a message, it is the same message.

Proof. Consider two non-faulty processes $p _ { i }$ and $p _ { j }$ and assume that $p _ { i }$ delivers message $m _ { i } \neq \perp$ and $p _ { j }$ delivers message $m _ { j } \neq \perp$ via the 𝑘-th deliver() invocation. Note that the number of entries in the pending list, and therefore the number of deliver() invocations, exactly matches the last variable. Furthermore, a non-⊥ message is only placed in the pending list if its sequence number is equal to last. Consequently, both share the same sequence number, 𝑘. Therefore, by line 1, they are the same message. □

𝑚 and 𝑚<sup>′</sup> such that $D ( m ) = D ( m ^ { \prime } )$ . These assumptions are probabilistic, but they are believed to hold with high probability for the cryptographic primitives we use. Therefore, we assume that they hold with probability one in the rest of the text.”.

## Algorithm 1: The VUAB Protocol

1 Sequencer:   
2 upon Init:   
3 seq = 0   
4 digests = [ ]   
5   
6 on receive ⟨𝑚, 𝐷⟩:   
7 seq = seq + 1   
8 digests.𝑖𝑛𝑠𝑒𝑟𝑡 (seq) = 𝐷   
9 send ⟨𝑚, 𝐷, seq⟩ to all processes   
10   
11 on receive ⟨𝑉𝐸𝑅𝐼𝐹𝑌, seq⟩ from 𝑝:   
12 send ⟨digests.𝑓𝑖𝑛𝑑 (seq), seq⟩ to 𝑝   
13   
14 on receive ⟨𝑞𝑢𝑒𝑟 𝑦⟩:   
15 return 𝑠𝑒𝑞   
16   
17 Replica:   
18 upon Init:   
19 last = 0; count = 0; pending = [ ]   
20   
21 def broadcast(𝑚):   
22 𝐷 = ℎ𝑎𝑠ℎ(𝑚)   
23 send ⟨𝑚, 𝐷⟩ to sequencer   
24   
25 def deliver():   
26 count = count + 1   
27 ⟨𝑚, 𝐷 ⟩ = pending. <sub>𝑝</sub>𝑜 <sub>𝑝</sub> ( )   
28 digest = ℎ𝑎𝑠ℎ(𝑚)   
29 if digest ≠ 𝐷 | | 𝑚 == ⊥:   
30 return ⊥   
31 else:   
32 return 𝑚

## Algorithm 2: Acknowledgement and Recovery

1 Sequencer:   
2 upon Init:   
3 𝑠𝑡𝑎𝑡𝑒𝑠[𝑠𝑒<sub>𝑞</sub>, 𝑅] = ⊥   
4 NOP\_𝑣𝑜𝑡𝑒𝑠[𝑠𝑒<sub>𝑞</sub>] = 0   
5 𝑎𝑐𝑘𝑠[𝑠𝑒<sub>𝑞</sub>, 𝑅] = 0   
6 𝑚𝑠<sub>𝑔</sub>\_𝑣𝑜𝑡𝑒𝑠[𝑠𝑒<sub>𝑞</sub>] = 0   
7 𝑟𝑒𝑐𝑜𝑣𝑒𝑟𝑖𝑛<sub>𝑔</sub> = []   
8 𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛𝑠[𝑠𝑒<sub>𝑞</sub>] = ⊥   
9   
10 on receive ⟨RECOVER, 𝑆⟩ from 𝑟 :   
11 if 𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛𝑠[𝑆] == NOP:   
12 send ⟨NOP\_𝐷𝑒𝑐𝑖𝑠𝑖𝑜𝑛, 𝑆⟩ to 𝑟   
13 return   
14 𝑟𝑒𝑐𝑜𝑣𝑒𝑟𝑖𝑛 [𝑆].𝑎𝑑𝑑(𝑟 )   
15 send ⟨RECOVER, 𝑆⟩ to all replicas   
16   
17 on receive ⟨RECOVER, 𝑆, 𝑋⟩ from 𝑟 :   
18 if 𝑠𝑡𝑎𝑡𝑒𝑠[𝑆, 𝑟 ] ≠ ⊥ or (𝑋 == NOP and   
𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛𝑠[𝑆] == 𝑚𝑠<sub>𝑔</sub>):   
19 return   
20 if 𝑋 == NOP:   
21 𝑠𝑡 𝑎𝑡𝑒𝑠[𝑆, 𝑟<sub>2</sub> ] = NOP\_𝑟 𝑒 <sub>𝑝</sub>   
22 NOP\_𝑣𝑜𝑡𝑒𝑠[𝑆] + +   
23 if NOP\_𝑣𝑜𝑡𝑒𝑠 ≥ 𝑓 + 1:   
24 𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛[𝑆] = NOP   
25 send ⟨NOP\_𝐷𝑒𝑐𝑖𝑠𝑖𝑜𝑛, 𝑆⟩ to all replicas   
26 else:   
27 𝑠𝑡 𝑎𝑡𝑒𝑠[𝑆, 𝑟<sub>2</sub> ] = 𝑚𝑠<sub>𝑔</sub>\_𝑟 𝑒 <sub>𝑝</sub>   
28 send ⟨RECOVER, 𝑆, 𝑋, 𝑑𝑖𝑔𝑒𝑠𝑡𝑠.𝑓𝑖𝑛𝑑(𝑆) ⟩ to   
all replicas in 𝑟𝑒𝑐𝑜𝑣𝑒𝑟𝑖𝑛𝑔[𝑆]

29   
30 on receive ⟨𝐴𝐶𝐾, 𝑆, 𝑟𝑒𝑠, 𝑁 ⟩ from 𝑟 :   
31 if 𝑁 ≠ 𝑁 :   
32 NOP\_𝑠𝑒<sub>𝑞</sub>𝑠 = {𝑆|𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛𝑠[𝑆] == NOP}   
33 send ⟨𝑟 𝑒 𝑗𝑒𝑐𝑡, NOP\_𝑠𝑒𝑞𝑠⟩ to 𝑟<sub>1</sub>   
34   
35 else:   
36 for 𝑖 = 0;𝑖 <= 𝑆;𝑖 + +:   
37 if 𝑎𝑐𝑘𝑠[𝑖, 𝑟 ] == 0:   
38 𝑎𝑐𝑘𝑠[𝑖, 𝑟 ] = 1   
39 𝑚𝑠<sub>𝑔</sub>\_𝑣𝑜𝑡𝑒𝑠 + +   
40 if 𝑚𝑠𝑔\_𝑣𝑜𝑡𝑒𝑠 ≥ 𝑓 + 1 and   
𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛𝑠[𝑆] == ⊥:   
41 𝑑𝑒𝑐𝑖𝑠𝑖𝑜𝑛𝑠[𝑆] = 𝑚𝑠<sub>𝑔</sub>   
42 send ⟨𝐴𝐶𝐾 𝑆 𝑟𝑒𝑠⟩ to client of msg 𝑆   
43   
44 Replica:   
45 upon Init:   
46 𝑙𝑜<sub>𝑔</sub> = [ ]; 𝑁<sub>NOP</sub> = 0   
47   
48 on deliver 𝑚 with seq num 𝑆:   
49 start timer for 𝑆   
50 log.append(m)   
51 res = application.apply(m)   
52 send ⟨𝐴𝐶𝐾, 𝑆, 𝑟 𝑒𝑠, 𝑁<sub>NOP</sub> ⟩ to sequencer   
53   
54 on deliver ⊥ with seq num 𝑆:   
55 start timer for 𝑆   
56 send ⟨RECOVER, 𝑆⟩ to sequencer   
57

58 on receive ⟨RECOVER, 𝑆⟩:   
59 while timeoutfor 𝑆 not elapsed:   
60 wait   
61 send ⟨RECOVER, 𝑆, 𝑙𝑜𝑔[𝑆]⟩ to sequencer   
62   
63 on receive ⟨RECOVER, 𝑆, 𝑚, 𝐷⟩:   
64 𝑑𝑖<sub>𝑔</sub>𝑒𝑠𝑡 = ℎ𝑎𝑠ℎ(𝑚)   
65 if 𝑑𝑖𝑔𝑒𝑠𝑡 == 𝐷:   
66 𝑙𝑜<sub>𝑔</sub>[𝑆] = 𝑚   
67 if 𝑙𝑜𝑔.𝑙𝑒𝑛𝑔𝑡ℎ > 𝑆 + 1:   
68 redo(𝑆)   
69   
70 on receive ⟨NOP\_𝐷𝑒𝑐𝑖𝑠𝑖𝑜𝑛, 𝑆⟩:   
71 𝑁 ++   
72 𝑙𝑜<sub>𝑔</sub>[𝑆] = NOP   
73 if 𝑙𝑜𝑔.𝑙𝑒𝑛𝑔𝑡ℎ > 𝑆 + 1:   
74 redo(𝑆)   
75   
76 def redo(𝑆):   
77 rollback application to log entry 𝑆   
78 for 𝑖 = 𝑆;𝑖 < 𝑙𝑜𝑔.𝑙𝑒𝑛𝑔𝑡ℎ;𝑖 + +:   
79 application.apply(𝑙𝑜𝑔[𝑖])   
80 send ⟨𝐴𝐶𝐾, 𝑖, 𝑟𝑒𝑠, 𝑁<sub>NOP</sub> ⟩

Lemma 5 (Loss Detection). If a message 𝑚 is broadcast in Algorithm 1 by a non-faulty process, then either (1) none of the non-faulty processes deliver 𝑚 or ⊥ or (2) every non-faulty process delivers 𝑚 or ⊥.

Proof. If 𝑚 is lost before reaching the sequencer, the sequence number remains unchanged. In this situation, none of the non-faulty processes can detect the loss, resulting in the non-delivery of the message or ⊥.

On the other hand, if the sequencer processes the message and assigns it a sequence number 𝑆, then eventually, for every non-faulty process $p , p$ receives a message with sequence number $S ^ { \prime } \geq S ;$ if 𝑝 doesn’t receive one, it queries the sequencer until it receives a reply. Once 𝑝 receives a message with sequence number $S ^ { \prime } \geq S .$ , it appends messages to its pending list until last $\mathrm { ~  ~ \omega ~ } = \mathrm { ~  ~ \mathsf { S } ~ } ^ { \prime }$ . Eventually, 𝑝 will pop the 𝑆-th message from the list and deliver either a message value or ⊥. □

Lemma 6 (Verifiability). In Algorithm 1, verify(m,k) returns true when executed by a non-faulty process if some non-faulty process delivered 𝑚 as its 𝑘th delivery. Furthermore, ifverify(m,k) returns true, then no non-faulty process delivered any message 𝑚<sup>′</sup> ≠ 𝑏𝑜𝑡 where 𝑚<sup>′</sup> ≠ 𝑚 as its 𝑘th delivery.

Proof. Let 𝑝 be a non-faulty process that delivered 𝑚 in its 𝑘th delivery. Then in particular, 𝑚 must have had sequence number 𝑘, since otherwise 𝑝 would not have put it in the 𝑘th position in its pending list. Furthermore, before delivering, 𝑝 computed the digest of 𝑚 and compared it to the digest 𝐷 sent by the sequencer (line 28). Thus, $D = h ( m )$ was the digest stored by the sequencer in line 8 for sequence number 𝑘. Therefore, if any non-faulty process 𝑞 calls verify(m, k), this is also the digest that the sequencer replies with in line 12. 𝑞 then successfully confirms that the digest is correct in line 37, and returns true. Furthermore, if 𝑞 successfully confirms that $D = h ( m )$ , no other non-faulty process can ever deliver a different message in its 𝑘th delivery, since all nonfaulty processes also calculate the digest of a message before delivering it, and by Assumption (A2), no other message will have the same digest. □

Theorem 3. Algorithm 1 is a correct implementation of VUAB.

Proof. This follows directly from Lemmas 2, 3, 4, 5, and $6 .$ □

## C.2 The SwitchBFT Protocol’s Safety

The main safety guarantees of an 𝑓 -resilient BFT SMR algorithm are validity, agreement andfinality. To formally define these, we start by defining what commitment means. For this, we make use of the notion of a replica 𝑟 sending a successful acknowledgement, which means that the sequencer forwarded 𝑟’s acknowledgement to the client.

Definition 1. An operation 𝑂 is globally committed if a client has received 𝑓 + 1 acknowledgement messages with the same res for that operation.

We say a sequence number 𝑆 is globally committed if 𝑆 is the sequence number associated by the sequencer with a globally committed operation 𝑂.

We say that 𝑂 (or 𝑆) is globally committed due to 𝑟 if𝑟 is one ofthe 𝑓 + 1 replicas that sent the agreeing acknowledgements.

Definition 2. A sequence number 𝑆 is locally committed in a non-faulty replica 𝑟’s log if 𝑟 either (1) 𝑟 received a ⟨COMMIT, 𝑆<sup>′</sup>, 𝐻, ∗⟩ message from the sequencer for some $S ^ { \prime } \geq S ,$ , where 𝐻 is the digest of 𝑟’s log from its last commit up to 𝑆<sup>′</sup>, or (2) for some sequence number $S ^ { \prime } \ge S , S ^ { \prime }$ is globally committed due to 𝑟 or 𝑟 has sent a successful acknowledgement of 𝑆<sup>′</sup> after 𝑆<sup>′</sup> was globally committed.

We say a value 𝑣 is locally committed at 𝑟 if 𝑣 is the value written in slot 𝑆 in 𝑟’s log and 𝑆 is locally committed at 𝑟.

We can now define validity, agreement and finality, and prove the three properties.

• Validity. If a value 𝑣 is locally committed at some nonfaulty replica, then 𝑣 is either ⊥ or an operation sent by a client.

• Agreement. For any two non-faulty replicas $r _ { 1 }$ and 𝑟<sub>2</sub> for which 𝑆 is locally committed with values $\nu _ { 1 }$ and 𝑣<sub>2</sub> respectively, $\nu _ { 1 } = \nu _ { 2 }$

• Finality. If a sequence number 𝑆 is globally committed, then there is some non-faulty replica 𝑟 for which the value in all slots $S ^ { \prime } \leq S$ in $r { \mathrm { : } } s$ log will never change.

We prove a validity property not just on locally committed values, but on all values that are in the log of a non-faulty replica.

Lemma 7. Ifa value 𝑣 is in the log ofa non-faulty replica, then 𝑣 is either NOP or an operation sent by a client.

Proof. A value 𝑣 enters the log of a non-faulty replica at an index 𝑆 only under one of three conditions: (1) $\nu = m$ and replica received a message $\langle m , D , S \rangle$ from the sequencer and verified that $D = h a s h ( m ) , ( 2 ) \ \nu = \tt N O P$ and the replica did not receive a message with sequence number 𝑆 from the sequencer, and (3) the replica recovered this value in the recovery protocol. By the correctness of the sequencer, if 𝑟 receives $\langle m , D , S \rangle$ from the sequencer, then the sequencer received $\langle m , D \rangle$ from the client. In case 𝑟 recovered 𝑣 in the recovery protocol, either 𝑣 = NOP or 𝑟 verified that $D =$ ℎ𝑎𝑠ℎ(𝑣) where 𝐷 is the digest 𝑟 received from the client in the ⟨RECOVER, 𝑆, 𝑣, 𝐷⟩ message. By Assumption (A2), since the digest matched the hash, 𝑣 must have been the client’s original message. □

We now turn to proving agreement. For that, we first prove a useful lemma that shows why using the number of NOP decisions is a good way to ensure that a log matches the sequencer’s known decisions.

Lemma 8. The set of sequence numbers, $S _ { r }$ that contribute to a replica 𝑟’s $N _ { N O P }$ count is a subset of the set sequence numbers, S for which the sequencer mad a NOP decision.

Proof. A replica adds 𝑆 to its local NOP decisions only upon receiving a NOP-decision message for 𝑆 from the sequencer, which only sends such a message if 𝑆 is decided to be NOP. □

A value can be locally committed for one of two reasons, and we handle each separately.

Lemma 9. Once a non-faulty replica 𝑟 receives $\begin{array} { r l } { a } & { { } \ \langle \overline { { C O M M T T } } , S , H , N \rangle } \end{array}$ from the sequencer with $H = h a s h ( r . l o g [ 0 - S ] )$ no slot in $r ' s$ log can ever change, and it has NOPs in exactly the sequence numbers in which NOP decisions have been made by the sequencer.

Proof. For an entry $S ^ { \prime }$ in a non-faulty replica’s log to change, it must be either $( 1 ) r ^ { \prime } { \bf s }$ last log entry and currently NOP, with no NOP decision on the sequencer for $S ^ { \prime }$ , or (2) non-NOP, where the sequencer decision for $S ^ { \prime }$ is a NOP.

Consider why the sequencer sent a $\langle \overline { { \mathrm { C O M M I T } } } , S , H , N \rangle$ message. There must have been some replica $r ^ { \prime }$ that initiated a log commitment, and at least $f + 1$ replicas that replied with $\langle \overline { { \mathrm { C O M M I T } } } , S , H , N \rangle$ . Thus, at least one non-faulty replica $r ^ { \prime }$ verified that its log’s digest up to 𝑆 is $H ,$ and that 𝑁 equals the number of NOP decisions $r ^ { \prime }$ is aware of. By Lemma $^ { 8 , }$ the set of sequence numbers up to 𝑆 with NOP decisions on $r ^ { \prime }$ and the sequencer is therefore the same. Furthermore, $r ^ { \prime }$ must have first ensured that it has no undecided NOP entry before sending a ⟨COMMIT, 𝑆, 𝐻, 𝑁⟩. Therefore, for every entry $S ^ { \prime } \leq S , S ^ { \prime }$ is either a decided NOP or a non-NOP entry in the log of $r ^ { \prime }$ at the time that $H = h a s h ( r ^ { \prime } . l o g [ 0 - S ] )$ ).

If 𝐻 equals the hash of $r { \mathrm { : } } s$ log, by Assumption (A2), it must be the case that $r { \mathrm { : } } s$ log is the same as $r ^ { \prime } { \boldsymbol { \mathrm { { s } } } }$ log. In particular, this means that it has NOP decisions in exactly the same slots as on the sequencer, and is not missing any values in slots that are not decided as NOP.

Finally, note that once a $\langle \overline { { \mathrm { C O M M I T } } } , S , * , * \rangle$ is sent by the sequencer, the sequencer never makes new decisions on any sequence number $\le S$ □

Lemma 10. The set of NOP decisions on the sequencer for sequence numbers $\le S$ cannot change once 𝑆 is globally committed.

Proof. Once 𝑆 is globally committed, the sequencer must have executed line 42 at least $f + 1$ times with messages from different replicas. Therefore, it must have received acknowledgements for 𝑆 from at least 𝑓 + 1 replicas, all of which failed the check on line 31 and entered the else clause. Therefore, for all sequence numbers smaller than or equal to 𝑆, it must have collected at least $f + 1$ message votes, and passed the check on line 40. Therefore, for all sequence numbers $S ^ { \prime } \leq S .$ $S ^ { \prime }$ is decided (i.e. decisions[S] ≠ ⊥).

Note that for any $S ,$ decisions[S] never changes once it is no longer ⊥. Therefore, the set of NOP decisions in the sequencer for sequence numbers $\le S$ cannot change once $s$ is globally committed. □

Lemma 11 (Agreement). For any two non-faulty replicas $r _ { 1 }$ and $r _ { 2 } f o r$ which 𝑆 is locally committed with values $\nu _ { 1 }$ and $\nu _ { 2 }$ respectively, $\nu _ { 1 } = \nu _ { 2 }$

Proof. Let 𝑆 be locally committed at two non-faulty replicas $r _ { 1 }$ and $r _ { 2 }$ . We consider the following cases.

Case 1. Replica $r _ { 1 }$ received a ⟨COMMIT, $S _ { 1 } , H _ { 1 } , * \rangle$ message from the sequencer for $S _ { 1 } \geq S ,$ and $H _ { 1 }$ is the digest of $r _ { 1 } { ' } s$ log up to $S _ { 1 }$ , and similarly, $r _ { 2 }$ received a ⟨COMMIT, $S _ { 2 } , H _ { 2 } , * \rangle$ message from the sequencer for $S _ { 2 } \geq S .$ , and $H _ { 2 }$ is the digest of $r _ { 2 } \mathrm { { ' } s }$ log up to $S _ { 2 }$ . Without loss of generality, let $S _ { 1 } \leq S _ { 2 }$ Then by Lemma $^ { 9 , }$ neither of their logs can change up to $S _ { 1 }$ and the NOPs in their logs up to $S _ { 1 }$ are the same. Note that by the Lossy Total Ordering property of VUAB, they must also have the same non-NOP entries up to $S _ { 2 }$

Case 2. Both replicas successfully acknowledged a message with sequence number $\geq S$ either after 𝑆 was globally committed or $s$ was globally committed due to them. Then both replicas must have had the same number of NOP decisions up to $S ,$ and by lemma $^ { 8 , }$ the same set of NOPs. Furthermore, by the Lossy Total Ordering property of VUAB, they must also have the same non-NOP entries up to 𝑆.

Case 3. One replica locally committed by acknowledgement and the other by log commitment. Then, just like in case $^ { 2 , }$ both replicas must have had the same number of NOP decisions up to 𝑆, and by lemma 8, the same set of NOPs. Furthermore, by the Lossy Total Ordering property of VUAB, they must also have the same non-NOP entries up to 𝑆. □

Lemma 12 (Finality.). If a sequence number 𝑆 is globally committed, then there is some non-faulty replica 𝑟 for which the value in all slots $S ^ { \prime } \leq S$ in $r ' s$ log will never change.

Proof. If 𝑆 is globally committed, then a client received $f + 1$ acknowledgements for 𝑆’s operation. Clearly, at least one of them is from a non-faulty replica 𝑟. Since, by lemma 10, the set of NOP decisions for sequence numbers ≤ 𝑆 will never change, and $r { \mathrm { : } } { } _ { \mathrm { s } }$ local NOP count is the same as the sequencer’s (since otherwise it would not have sent a successful acknowl edgement), $r { } _ { \mathrm { ~ s ~ } }$ NOPs before 𝑆 will never change. By the correctness of the VUAB protocol, none of its non-NOP slots can ever change either. □

Putting agreement, finality, and validity together, we arrive at the correctness of the SwitchBFT protocol.

Theorem 4. The SwitchBFT protocol satisfies agreement, validity, andfinality.

## C.3 Liveness of SwitchBFT

The liveness property we prove for SwitchBFT is, intuitively, that in periods in which the network behaves properly, any non-faulty client’s operation will be committed.

More formally, we define the Global Stabilization Time, GST to be an a priori unknown point in time after which no packets are lost and all messages arrive within a timeout Δ. Equipped with this definition, we prove the following key theorem.

Theorem 5. After GST, any operation sent by a non-faulty client will be committed.

Note that this theorem implies that if a client persists in retransmitting messages for which it does not receive adequate acknowledgements after some appropriately chosen timeout, then eventually its operation will be committed.

To show this theorem, we rely on the correctness of VUAB. In particular, by the validity of VUAB, in such good executions, all non-faulty replicas receive the client’s message and place it in their logs. However, this alone does not suffice; we must also show that a Byzantine replica cannot force a NOP decision when all non-faulty replicas received a message.

Lemma 13. If all non-faulty replicas receive a non-faulty client’s message at sequence number 𝑆 within Δ time since their last received message, then a NOP decision cannot occur at 𝑆.

Proof. Note that since, by Assumption (A1), for a NOP decision to occur at 𝑆, 𝑓 + 1 replicas must send a ⟨RECOVER, 𝑆, NOP⟩. So, at least one of them must be non-faulty. Let that replica be 𝑟. For 𝑟 to send a ⟨RECOVER, 𝑆, NOP⟩ response at time 𝑡, it must have NOP in its log at 𝑡. However, note that 𝑟 only sends ⟨RECOVER, 𝑆, ∗⟩ after waiting for a timeout. By assumption, all non-faulty replicas receive a non-NOP value for 𝑆 within the timeout. Therefore, 𝑟 could not have sent a ⟨RECOVER, 𝑆,NOP⟩, and no NOP decision could have been reached. □

## C.4 Log Trimming

We have now proven that the SwitchBFT protocol is correct, as long as the sequencer is correct and does not lose stored metadata. We now consider the effects of sequencer log trimming; we show that if the sequencer collects its metadata for all sequence numbers smaller than 𝑆 once a log commitment up to 𝑆 is complete, this does not harm the correctness of the protocol.

In particular, note that if all replicas already have all values at sequence numbers ≤ 𝑆 locally committed at the time of the log compaction, then there is clearly no effect on the protocol. However, it could be the case that some replica has not committed all sequence numbers ≤ 𝑆, and must execute the recovery protocol after the log compaction has occurred.

We therefore prove that the recovery protocol still works, and that any such non-faulty replica can later get to a state in which all its entries before 𝑆 are locally committed.

Lemma 14. A non-faulty replica 𝑟 can successfully recover the value or the NOP decision ofa sequence number 𝑆 even after 𝑆’s metadata is compacted by the sequencer.

Proof. We first recall how a recovery after log compaction works. A replica 𝑟 wanting to recover log slot 𝑆 sends a ⟨RECOVER, 𝑆⟩ message. If 𝑆 has already been compacted, the sequencer sends a special post-compaction recovery request to the replicas, requesting that they reply not with their entry for 𝑆 in their ⟨RECOVER, 𝑆, ∗⟩ message, but with their entire history instead. The sequencer then attaches its digest of the compacted history, and sends this to the recovering replica 𝑟. 𝑟 then checks whether the attached digest matches the history’s digest, and if so, adopts this history as its own, replacing its log. Since, before a compaction happens, there must have been at least 𝑓 + 1 replicas that sent ⟨COMMIT, 𝑆, 𝐻, 𝑁⟩ with 𝑁 matching the number of NOP decisions of the sequencer, there must have been at least one correct replica, 𝑟<sup>′</sup>, that sent a ⟨COMMIT, 𝑆, 𝐻, 𝑁⟩ message. 𝑟<sup>′</sup> must have verified that its history’s digest matches 𝐻, and therefore, when 𝑟<sup>′</sup> sends its history in the ⟨RECOVER, 𝑆, 𝐻⟩ message, 𝑟 will successfully adopt its history. □

We must also show that if a non-faulty replica 𝑟 has a non-NOP entry in a slot 𝑆 in which a NOP decision was made before 𝑆 was compacted by the sequencer, 𝑟 can correctly discover which slots have a NOP decision. This can trivially be done by having 𝑟 execute a recovery operation on any compacted slot, and have replicas reply with their entire log. However, we show that an optimization in which a replica only requests the NOP locations suffices.

Lemma 15. Once a non-faulty replica 𝑟 has successfully recovered all non-NOP entries in its log up to sequence number 𝑆, it can recover the NOP decisions even after the sequencer log has been compacted past 𝑆.

Proof. Recall that, once 𝑟 receives a ⟨COMMIT, 𝑆, 𝐻, 𝑁⟩ from the sequencer in which 𝑁 does not match its local NOP count, 𝑟 sends a request to retrieve the NOP locations, and all replicas send back their NOP locations. With every received NOP list, 𝑟 checks whether replacing those entries with NOP in its log yields a log whose digest matches 𝐻. If not, 𝑟 rejects the response, and waits for another. Since there must have been at least 𝑓 +1 ⟨COMMIT, 𝑆, 𝐻, 𝑁⟩ messages from different replicas before the sequencer compacted the log, at least one nonfaulty replica had an up-to-date log (i.e., a log whose digest matches 𝐻). That non-faulty replica will eventually send 𝑟 its NOP list, and, since by assumption all of 𝑟’s non-NOP messages are already up to date, 𝑟 will then successfully create a log whose digest matches 𝐻. □