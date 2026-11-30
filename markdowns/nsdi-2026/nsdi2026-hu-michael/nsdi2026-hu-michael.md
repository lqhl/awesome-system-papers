USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Lemonshark: Asynchronous DAG-BFT With Early Finality

Michael Yiqing Hu, Alvin Hong Yao Yan, Yihan Yang, Xiang Liu, and Jialin Li, National University of Singapore

https://www.usenix.org/conference/nsdi26/presentation/hu-michael

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# Lemonshark: Asynchronous DAG-BFT With Early Finality

Michael Yiqing Hu National University of Singapore hmichael@nus.edu.sg

Yihan Yang National University of Singapore yangyihan@comp.nus.edu.sg

Alvin Hong Yao Yan National University of Singapore dcsayhy@nus.edu.sg

Xiang Liu National University of Singapore liu.xiang@u.nus.edu

Jialin Li National University of Singapore lijl@comp.nus.edu.sg

## Abstract

DAG-Rider popularized a new paradigm of DAG-BFT protocols, separating dissemination from consensus: all nodes disseminate transactions as blocks that reference previously known blocks, while consensus is reached by electing certain blocks as leaders. This design yields high throughput but confers optimal latency only to leader blocks; non-leader blocks cannot be committed independently.

We present Lemonshark, an asynchronous DAG-BFT protocol that reinterprets the DAG at a transactional level and identifies conditions where commitment is sufficient—but not necessary—for safe results, enabling nodes to finalize transactions before official commitment, without compromising correctness. Compared to the state-of-the-art asynchronous BFT protocol, Lemonshark reduces latency by up to 65%.

## 1 Introduction

Modern distributed applications require consensus protocols that can achieve both high throughput and low latency in adversarial environments. From cryptocurrency networks [1, 5, 6] processing millions of transactions daily to geo-distributed databases [39, 43, 45, 46] serving global user bases, these systems must maintain consistency despite po tential node failures and malicious behavior.

Byzantine Fault-Tolerant (BFT) consensus protocols [17, 18,24] address this challenge by solving the Byzantine Atomic Broadcast (BAB) problem [22]: ensuring all honest processes agree on a total order of messages (e.g., transactions) despite Byzantine faults, with both safety and liveness guarantees.

While BFT protocols solve this fundamental problem, classical Asynchronous BFT approaches [26, 38, 40, 42] utilize paradigms [14, 15, 18] that have been perceived as either excessively complex or prohibitively costly for practical deployment. While recent advances have substantially improved performance [10, 40], a novel class of DAG-based protocols [13,28] has emerged, introducing an innovative paradigm that promises optimal round and amortized communication complexity [23, 29, 34].

DAG-based BFT protocols [23, 29, 34] follow the principle of decoupled data dissemination and consensus to improve throughput and expected latency. These protocols enable every node to propose transactions in the form of blocks that reference previously known blocks, collectively forming a Directed Acyclic Graph (DAG) across rounds. This parallelization is the key to their increased throughput. While the DAG imposes only a partial order, a total order can be derived by selecting specific blocks as leaders.

DAG-BFT protocols achieve consensus by electing leader blocks using a Global Perfect Coin abstraction [16, 37, 47]. This mechanism significantly improves expected latencies compared to traditional approaches [26, 38, 40, 42]. Once confirmed, leader blocks and their causal histories (all blocks reachable through directed paths) are committed, then ordered deterministically and executed to produce finalized outcomes for the constituent transactions of blocks.

Prevailing designs couple finalized outcomes with block commitment. The leader election process fundamentally governs block commitment. Elected leaders may achieve optimal latency (committed after the next round), while non-leader blocks require inclusion in the causal history of a subsequently elected leader to be committed. This asymmetry creates a latency disparity: even under perfect network conditions without faults, non-leader blocks experience 1-2 additional rounds of delay compared to leader blocks.

Moreover, leader elections typically yield a single leader and occur infrequently, thereby exacerbating latencies for the majority of blocks. The current state-of-the-art asynchronous DAG-BFT protocol, Bullshark [29], has only partially addressed this issue by enabling more frequent leader elections during periods of relative progress.

Rather than accelerating leader election, Lemonshark introduces a theoretical shift:

We may yield finalized outcomes for transactions in a non-leader block before it is committed.

We term this capability Early Finality — which decouples finalization from commitment. Lemonshark demonstrates that commitment via inclusion in a committed leader block’s causal history represents a sufficient, but not necessary, condition for obtaining finalized outcomes when it comes to transactions in asynchronous DAG-BFT protocols.

Naively attempting to derivefinalized outcomes for transactions contained within non-leader blocks before their commitment is generally unsafe. In asynchronous, adversarial environments, a node’s local view of the global DAG may not be complete. As such, there may exist blocks unknown to the node—whose transactions conflict with or otherwise influence outcomes of those in its local view. Even if the node’s local view includes all the blocks, the inclusion of a given block in the causal history of a subsequently elected leader cannot always be guaranteed.

Lemonshark addresses these safety challenges through a key insight: knowing the ordering of conflicting blocks within the eventual committed leader block’s causal history enables the determination of safe, finalized outcomes even before the leader block is proposed. We implement this through keyspace partitioning and deterministic causal history ordering.

Lemonshark partitions the key-space across blocks within each round, ensuring that each block operates on a distinct shard and eliminating most intra-round conflicts. This constraint, combined with predefined ordering rules, enables nodes to safely derive final transaction outcomes by observing only conflicting actions from previous rounds — a practically achievable requirement even under network asynchrony and Byzantine adversaries. While key-space sharding introduces complexity for cross-shard transactions, Lemonshark achieves early finality by re-interpreting the DAG locally without additional coordination. Failing the checks does not introduce additional throughput or latency penalties; transactions simply finalize at their original commitment time.

To the best of our knowledge, Lemonshark is the only asynchronous DAG-BFT protocol that provides early finality in such a manner. We empirically compared Lemonshark with Bullshark, the state-of-the-art asynchronous BFT protocol, in a geo-distributed setting across five AWS regions. Lemonshark attains up to 65% lower consensus latency in the failure-free case, while achieving virtually equivalent throughput. Even under adversarial conditions, Lemonshark maintains its early finality benefits. In the presence of a single node failure, Lemonshark attains an approximate 50% improvement; even under maximum tolerable failures, Lemonshark still maintains an approximate 24% latency benefit.

## 2 Preliminaries

We consider a set of n nodes: $\Pi = \{ p 1 , \cdots , p _ { n } \}$ , where a dynamic computationally-bounded adversary can corrupt up to $f < \frac { n } { 3 }$ unique nodes. Corrupted nodes are considered Byzan tine, whilst the remainder are regarded as honest. Byzantine nodes may exhibit arbitrary behavior, whereas honest nodes follow the protocol faithfully. We assume a public key infrastructure exists for node identity verification.

We adopt identical timing assumptions as Bullshark: we make no timing assumptions, and progress occurs even under full network asynchrony. Messages may be reordered or delayed arbitrarily, but are eventually delivered.

Since Lemonshark utilizes identical dissemination and consensus mechanisms as Bullshark, we assume a reliable broadcast (RBC) [17] primitive with agreement, integrity, and validity properties [29]. We also assume a Global Perfect Coin (instantiated with threshold signatures) [16,37,47] for randomized leader election to circumvent the FLP impossibility [27].

## 3 Background and challenges

The current state-of-the-art asynchronous BFT protocols are all DAG-based protocols, with Bullshark being the most performant implementation. Since Lemonshark utilizes the same state-of-the-art core consensus mechanism, we first examine its design before analyzing the fundamental challenges that prevent early finality.

## 3.1 DAG Core

DAG-BFT protocols, such as Bullshark [29], decouple message dissemination from consensus. The dissemination protocol operates in sequential rounds $r = 1 , 2 , 3 , . . . ,$ , where each node performs reliable broadcast (RBC) [17] of a message containing:

• A unique node identifier.

• A set of client-submitted transactions.

• Pointers to $( \geq 2 f + 1 )$ blocks from the previous round.

• Some additional metadata.

Transactions represent atomic operations that read and modify key-value pairs in a shared state.

Upon successful completion of the RBC, the message becomes established as a block b. The RBC primitive provides two crucial guarantees: eventual availability of a completed broadcast (block) to all correct nodes, and identical block delivery across all correct nodes (non-equivocation). In effect, this strong primitive mitigates the most disruptive aspects of Byzantine behavior, ensuring that malicious nodes can only interfere with the protocol by remaining silent; much like a crashed node.

These blocks serve as vertices in a graph structure, with their pointers to previous-round blocks forming edges, collectively constructing the global DAG. It is possible for a block to become orphaned if no subsequent block in the following round points to it. We elaborate in Appendix D how Lemonshark handles such blocks.

![](images/d6f5f91e005ab3f807c48879cdeec366f49fb7e6a0eaf27951c4607f13a9907e.jpg)  
Figure 1: An example of latency disparities in Bullshark. Only critical pointers are shown for clarity. Red blocks denote steady leaders, purple blocks denote fallback leaders, with crowns indicating committed leaders. The steady leader at round r + 1 commits upon obtaining sufficient votes, while the green block at round r must await inclusion in a future leader’s causal history, incurring 8 additional rounds of delay. Were the green block itself a steady leader, it would commit at round r + 1.

## 3.1.1 Consensus Core

Under network asynchrony, nodes may maintain divergent local views of the global DAG. However, since reliable broadcast precludes equivocation, Byzantine Atomic Broadcast is achieved by reaching consensus on a totally ordered list of blocks designated as leaders.

The challenge lies in achieving agreement on which blocks are selected as leaders. Bullshark specifically employs two leader types, where at most one type may commit within each 4-round wave:

• Steady leaders: Selected deterministically via roundrobin every 2 rounds.

• Fallback leaders: Selected randomly using a global perfect coin every 4 rounds to circumvent the FLP impossibility [27].

When referring to a leader, we mean a block with that allocated designation. Lemonshark utilizes the same consensus mechanism as Bullshark. The leader selection process works as follows: in each wave, blocks produced by a particular node and its pointers constitute either a vote for a steady orfallback leader depending on whether progress was witnessed as part of its causal history in the previous wave. A steady leader commits when at least 2f + 1 blocks from the subsequent round have pointers to it. Fallback leaders are identified at the end of the wave, where blocks vote to commit by having paths to it. Optimal latency is enjoyed by a steady leader that obtains sufficient votes in the following round. It is important to note that at most one leader type may commit each wave.

This leader commitment process is illustrated in Fig. 1, where the blocks are the result of reliable broadcast. The red blocks are steady leaders, and the purple blocks are fallback leaders. The steady leader in r + 1 obtained sufficient votes and commits, while the missing steady leader in r+3 impedes the progress, leading to all block paths in the subsequent wave to be the fallback votes. The fallback leader in round r + 4 is identified and voted upon at r + 7.

![](images/e40de26a334a9ac482a3fc8083790285929b6dd0c87e46f53b91db082a5d2363.jpg)  
Figure 2: Both b<sup>ˆ</sup> and b<sup>˜</sup> contain transactions conflicting with those in b. This figure demonstrates that Bullshark requires commitment to resolve ordering uncertainty for such blocks.

## 3.1.2 Ordering and Executing Transactions

The consensus core (§3.1.1) produces a totally ordered list of leaders. We define a block’s causal history as the set of blocks it has paths to, excluding those already committed by previous leaders. A node’s view of any block’s causal history may vary depending on its perception of the last committed leader. Each leader block’s causal history is sorted using a deterministic algorithm and ordered in the same sequence as the initial totally ordered list.

When a new leader $b ^ { \prime }$ commits, its sorted causal history is appended to this sequence. Transactions within each block are then executed in this order, yielding finalized outcomes for the corresponding transactions and blocks. Prior works [23, 34] employ different leader commitment mechanisms with varying election frequencies. However, the resulting leader list and transaction execution semantics remain analogous.

## 3.2 Inequitable Finality

While the ordering and execution mechanism described in §3.1.2 ensures consistency, it creates significant latency disparities between different types of blocks. For a block to commit, it must either be part of a committed leader’s causal history or be a leader itself. Since only a single leader may be elected every 2 rounds, most blocks experience longer commitment latencies than leaders. Even under optimal network conditions, non-leader blocks experience 1-2 additional rounds of delay compared to leaders, as they must await inclusion in a future leader’s causal history.

This creates an inherent asymmetry where transaction latency depends not on network conditions or system load, but solely on the arbitrary assignment of transactions to leader versus non-leader blocks.

## 3.3 Challenges in Achieving Early Finality

This asymmetry raises a fundamental question: can we determine a transaction’s finalized outcome before its containing block commits—circumventing the leader election bottleneck? This section demonstrates why early finality determination is unsafe in Bullshark, with formal proofs in Lemma A.1.

The core challenge stems from network asynchrony and Byzantine adversaries creating uncertainty about the complete set of conflicting transactions that may execute before a given block. We illustrate this using Fig. 2: Consider Node 2 at round $r + 1$ producing block b. Its local DAG view includes $b \mathbf { \bar { s } }$ causal history and at least $2 f$ blocks from other nodes in round $r + 1$ . Due to asynchrony and potentially inactive Byzantine nodes, Node 2 proceeds to round $r + 2$ without awaiting all n blocks from round $r + 1$

![](images/1ea55efd07c5c93832e882bed116ecb24e01db121a02a6cc850d9c4eb035cf85.jpg)  
Figure 3: Blue blocks represent the causal history of b—excluding previously committed blocks. Blocks are ordered via breadth-first traversal by ascending round number, terminating at b. (a) Executing blocks in this order $( b _ { 1 } , \ldots , b )$ yields the execution prefix $b ^ { \prime } \langle b \rangle$

This introduces ordering uncertainty: a block $\hat { b }$ outside Node $2 \mathrm { { } s }$ view may contain transactions affecting $b \mathbf { \bar { s } }$ outcome if $\hat { b }$ precedes b in execution order. Since conventional DAG-BFT protocols impose no restrictions on transaction-toblock assignment, Byzantine adversaries can introduce such blocks in any round, modifying every system key. If b<sup>ˆ</sup> obtains insufficient pointers $( < f + 1 )$ in round $r + 2$ , we cannot guarantee that a future leader b<sup>′</sup> (that has a path to b) at round $r ^ { \prime }$ will have a path to ${ \hat { b } } .$ Thus, we must first witness $b ^ { \prime } .$

However, even this is insufficient. After observing $b ^ { \prime }$ at round $r ^ { \prime } ,$ uncertainty remains about whether $b ^ { \prime }$ will commit; $b ^ { \prime }$ may fail to secure sufficient votes, and a different eventual leader $( b ^ { \prime \prime } )$ may have a different view regarding $\hat { b } \mathrm { ^ { * } s }$ effect on b—potentially excluding $\hat { b }$ from its causal history entirely.

These compounding uncertainties yield our main result: without fundamental modifications to how the DAG structure is perceived, early finality is unachievable under network asynchrony with Byzantine nodes.

## 4 Problem Definition

The inequitable finality described in §3.2 illustrates how arbitrary transaction-to-block assignments lead to the uneven latencies when obtaining finalized outcomes. Lemonshark thus aims to determine a transaction’sfinalized outcome before it is committed. Thereby allowing all blocks to yield lower latencies! This section formalizes the notion of Early Finality and establishes the theoretical framework for Lemonshark.

## 4.1 Refined Definition of Causal History

We begin by providing a concrete definition of causal history, specifying the exact ordering mechanism:

Definition 4.1 ((Sorted) Causal History of a Block). For a block b, its causal history is the set of nodes that are part of a sub-DAG, where b is the root, exclusive of the blocks that are in the previous known committed leader’s causal history. Its sorted causal history is obtained by applying Kahn’s algorithm [32] to the sub-DAG and reversing the list, where ties (blocks ofthe same round) are broken deterministically. We denote this list as $H _ { b } = [ \dots , b ]$

Unlike existing DAG-BFT protocols that accept any deterministic ordering method, we impose a temporal constraint on the ordering: In a block’s causal history, blocks from earlier rounds must be ordered before those from later rounds (Fig. 3 illustrates this concept). This ordering choice, while intuitive, is critical to Lemonshark’s early finality guarantees— arbitrary orderings would undermine our ability to evaluate transaction outcomes before commitment.

When a leader $b ^ { \prime }$ commits, all blocks in $H _ { b ^ { \prime } }$ are committed and executed sequentially. Non-leader blocks are committed if and only if they appear in some committed leader’s causal history. For a committed leader $b ^ { \prime } ,$ we say it commits $^ b$ for all $b \in H _ { b ^ { \prime } }$ as well as all transactions in $b .$ Given the strict monotonic ordering between committed leaders, for leaders $b ^ { \prime }$ and $b ^ { \prime \prime }$ that are committed consecutively, all elements in $H _ { b ^ { \prime } }$ are committed before those in $H _ { b ^ { \prime \prime } }$

It is also important to note that a block b can only be committed by a single leader. Once committed by a leader, b is excluded from the causal history of any other leader.

## 4.2 Transaction and Block Outcomes

To evaluate early finality, we first define outcomes for transactions and blocks:

Definition 4.2 (Transaction Outcome (TO)). For a block $\boldsymbol { b } = [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ]$ , the transaction outcome (TO) of $t _ { i }$ is the outcome $o f t _ { i }$ when executing transactions in thefollowing order: $H _ { b } [ : - 1 ] + [ t _ { 1 } , \ldots , t _ { i } ]$ . We denote the prefix of $H _ { b }$ exclusive ofb as $H _ { b } [ : - 1 ]$

Definition 4.3 (Block Outcome (BO)). For a block b and its Sorted Causal History $H _ { b } ,$ , the Block Outcome (BO) of b is the execution results of all transactions in b after executing the blocks in the order of $H _ { b }$

The rationale for evaluating transaction and block outcomes based on its own causal history is to eliminate intra-round dependencies; treating it as if it were a leader itself.

## 4.3 Early Finality

To this end, we define Execution Prefix as the outcome of intermediary blocks within a block’s sorted causal history $H _ { b ^ { \prime } }$ computed prior to deriving the BO of $b ^ { \prime } .$ . This serves as our reference point for comparison.

Definition 4.4 (Execution Prefix (Block)). For blocks $b ^ { \prime } , b$ $\boldsymbol { b } = [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ] ,$ , where $b \in H _ { b ^ { \prime } }$ . The execution prefix $b ^ { \prime } \langle b \rangle$ is the outcome of the transactions in b when executing the prefix of $H _ { b ^ { \prime } }$ up to and including b (i.e., H<sub>b</sub>′ [0 : index(b)] or $H _ { b ^ { \prime } }$ [0 : index $( b ) - 1 ] + [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ]$ ). We describe this as the execution prefix ofb with respect to b<sup>′</sup>.

Definition 4.5 (Execution Prefix (Transactions)). For blocks $b ^ { \prime } , b : b = [ t _ { 1 } , \ldots , t _ { i } , \ldots , t _ { p } ]$ , where $b \in H _ { b ^ { \prime } }$ . The execution prefix $b ^ { \prime } \langle b ( t _ { i } ) \rangle$ is outcome of transaction $t _ { i }$ when executing the prefix of $H _ { b ^ { \prime } }$ right before b and $[ t _ { 1 } , \ldots , t _ { i } ] \ ( i . e . , \ H _ { b ^ { \prime } } [ 0$ $i n d e x ( b ) - 1 ] + [ t _ { 1 } , \dots , t _ { i } ] )$ . We describe this as the execution prefix of t<sub>i</sub> with respect to $b ^ { \prime } .$

When the leader block $b ^ { \prime }$ (where $b \in H _ { b ^ { \prime } } )$ obtains sufficient votes, the execution prefix of each block/transaction in $H _ { b ^ { \prime } }$ with respect to $b ^ { \prime }$ becomes the finalized immutable outcome. Suppose a non-leader block’s BO matches the execution prefix with respect to the leader that commits it. In that case, deriving the BO is functionally equivalent to deriving the block’s eventual finalized outcome. We formalize this as Safe Transaction/Block Outcome:

![](images/a4d5363e4faad742fc1ba9a74fbe949b743dd89a8d9c184044e5a87df64c34da.jpg)  
Figure 4: Orange blocks represent all uncommitted blocks from rounds prior to $b \mathrm { { ' s } }$ round that might impact the finalized outcome of $b .$ The totally ordered list of committed leaders is generated by the DAG consensus core (§3.1).

Definition 4.6 (Safe Transaction Outcome (STO)). For a particular transaction $t _ { i } \in b ,$ we say that its transaction outcome is safe iffor a committed leader block $b ^ { \prime } : b \in H _ { b ^ { \prime } }$ , the transaction outcome of $t _ { i }$ is equivalent to the execution prefix $b ^ { \prime } \langle b ( t _ { i } ) \rangle$ ⟩.

Definition 4.7 (Safe Block Outcome (SBO)). If all transactions within a block b have STO, we say the block has a safe block outcome (SBO).

Finally, we define our central objective of Lemonshark: Definition 4.8 (Early Finality). For a non-leader block $b ,$ early finality is achieved for b if the SBO of b may be determined before b is determined to be committed.

## 5 Lemonshark

Lemonshark builds upon the block dissemination and consensus mechanisms described in §3.1, but restructures block content and reinterprets the DAG structure to enable early finality evaluation. As demonstrated in §3.3, early finality was unattainable because blocks potentially ordered before b—which may contain conflicting transactions—remain ambiguous until the leader committing b is determined.

Lemonshark addresses this fundamental limitation through a key insight (illustrated with Fig. 4): Suppose a block $b \mathrm { ^ * s }$ causal history includes all uncommitted blocks from prior rounds that can affect its execution outcome. When b is committed by the leader $b ^ { \prime } ,$ , our ordering constraint (Definition 4.1) ensures that only blocks from the same round as b may affect b’s execution prefix with respect to $b ^ { \prime } .$ . If those blocks indeed do not affect b’s execution, SBO for b can be evaluated before it is known to be committed.

In Lemonshark, this determination is made independently by each node using its local view of the DAG. It is important to note that Lemonshark does not enforce the conditions for early finality; rather, each node surveys its local DAG and identifies blocks that have met the criterion for SBO. All honest nodes will eventually make the same determination or, once the corresponding leader block $b ^ { \prime }$ is committed, derive identical finalized outcomes for all transactions in b. When SBO for b is determined before commitment of $b ^ { \prime } ,$ , it may be delivered to the clients early, reducing perceived latency.

In this section, we present the sufficient conditions that nodes can check locally to determine whether early finality can be achieved for a block, enabling safe execution results before commitment.

## 5.1 Sharded Key-Space

As discussed in §3.3, each node must proceed after witnessing $\geq 2 f + 1$ blocks in round $r ,$ since waiting indefinitely for potentially inactive Byzantine nodes is impractical.

Consequently, when a node produces block b in round $r + 1$ it cannot assert that all blocks prior to round $r + 1$ containing transactions affecting $b \mathrm { ^ * s }$ execution prefix with respect to its eventual committing leader are included in b’s causal history.

Lemonshark addresses this limitation by requiring each node to operate on a distinct, rotating partition of the keyspace within each round. Specifically, we partition the keyspace over which transactions operate into n disjoint shards: $K = \{ k _ { 1 } , \ldots , k _ { n } \}$

In each round, only a single node may produce a block containing transactions that modify keys of a particular shard. Furthermore, the node-to-shard mapping rotates each round according to a publicly known schedule. For example, node $p _ { i }$ in-charge of shard $k _ { i }$ at round r becomes in-charge of shard $k _ { ( i + 1 ) \bmod n }$ at round $r + 1$ . A block containing transactions that exclusively write to keys in shard $k _ { i }$ is designated as being in-charge of that shard.

For notational clarity, we denote $b _ { i } ^ { r }$ as a block from round r that is in-charge of shard $k _ { i } .$ . Clients may broadcast their transactions to all nodes, ensuring that a node in-charge of that key-space will be able to handle it immediately upon receiving it.

This rotation scheme prevents censorship attacks and simplifies dependency tracking: block b only needs to consider uncommitted blocks from previous rounds that operated on the same shard, rather than all potentially conflicting blocks. We assume the key-space partitioning scheme [31,44] that achieves load balance while minimizing cross-shard transactions—The specific mechanisms for achieving optimal partitioning are beyond the scope of Lemonshark.

Key-space partitioning introduces cross-shard transaction complexity. To demonstrate Lemonshark’s generality, we define three transaction types:

• Type α: Intra-shard transactions that read and write exclusively within shard $k _ { i }$

• Type β: Cross-shard read transactions that read from multiple shards but write only to shard $k _ { i }$

• Type $\boldsymbol { \gamma s }$ Atomic multi-shard transactions consisting of coordinated Type $\alpha / \beta$ sub-transactions that maintain serializability.

These transaction types cover essential database operations [21,36,50]: local updates (α), cross-shard reads (β), and

![](images/201616fde2857deaf1d42975b27f17a9befd655ed92edb6806450a8c76119bfd.jpg)

Figure 5: Consider a scenario where all blocks before round 1 has committed. The blue and green blocks are in-charge of two distinct shards $( k _ { 1 } , k _ { 2 } )$ , and the red blocks $b ^ { \prime } , b ^ { \prime \prime }$ are leader blocks. Suppose both $b _ { 1 } ^ { 4 } , b _ { 2 } ^ { 4 }$ persists in round 5. For $b _ { 2 } ^ { 4 } ,$ , it has all uncommitted blue blocks as part of its causal history; however, each block does not point to the block of the same shard in the previous round. The block outcome of $b _ { 2 } ^ { 4 }$ will execute blue blocks in the order of: $( b _ { 2 } ^ { 1 } , b _ { 2 } ^ { 2 } , b _ { 2 } ^ { 3 } , b _ { 2 } ^ { 4 } )$ . However, i $: b _ { 2 } ^ { 2 } \in H _ { b ^ { \prime } } , b _ { 2 } ^ { 1 } , b _ { 2 } ^ { 3 } \notin H _ { b ^ { \prime } }$ and $b ^ { \prime }$ is committed, then the final order is $b _ { 2 } ^ { 2 } , \mathbf { \tilde { \it { b } } } _ { 2 } ^ { 1 } , b _ { 2 } ^ { 3 } , b _ { 2 } ^ { 4 } ;$ therefore, $b _ { 2 } ^ { 4 }$ does not have SBO. In contrast, suppose $\tilde { b _ { 1 } ^ { 3 } }$ has SBO, and $b _ { 1 } ^ { 4 }$ points to it and persists in round 5, its BO will execute the green blocks in the order: $( b _ { 1 } ^ { 1 } , b _ { 1 } ^ { 2 } , b _ { 1 } ^ { 3 } , b _ { 1 } ^ { 4 } )$ . Regardless of which subset of green blocks is in $H _ { b ^ { \prime } }$ the block outcome of $b _ { 1 } ^ { 4 }$ will always be equivalent to the execution prefix $b ^ { \prime \prime } \langle b _ { 1 } \rangle$ .

atomic coordination (γ). Extensions to additional transaction types are possible, but beyond our current scope.

For clarity, we focus on Type β transactions that read from a single other shard, and Type γ transactions that are subtransaction pairs. Extensions to Type β transactions reading from an arbitrary number of shards and Type $\gamma$ transactions as n-tuples are detailed in Appendix B.

The remainder of this section examines how each transaction type may achieve early finality, along with various intricacies Lemonshark must handle.

## 5.2 Type α: Intra-Shard Transactions

Type α transactions represent the optimal case for our Lemonshark, performing both reads and writes exclusively within a single shard. This subsection demonstrates how blocks containing only Type α transactions can achieve SBO before commitment, building the foundation for the more complex transaction types.

We proceed inductively, first analyzing how the earliest uncommitted block in-charge of a shard achieves SBO. We then extend this analysis to subsequent blocks, carefully examining necessary conditions and potential edge cases that arise from evaluating early finality.

## 5.2.1 First Uncommitted Block

To inductively establish whether a block in-charge of a shard achieves SBO, we begin with the first uncommitted block in-charge of that shard, illustrated by block $b _ { 1 } ^ { 1 }$ in Fig. 5.

This block possesses a unique advantage: if no leaders exist in the subsequent round and it is committed by a leader $b ^ { \prime }$ from round 3 or later, it can guarantee its position as the first block in-charge of shard $k _ { 1 }$ within the ordering of $H _ { b ^ { \prime } }$ Our ordering constraint (Definition 4.1) ensures that no other block in-charge of shard $k _ { i }$ may precede $b _ { 1 } ^ { 1 }$ in $H _ { b ^ { \prime } }$

![](images/71ce224ef08060f3f112cf066118521c1b4f0d62fd47c578ce52d9e34446d771.jpg)  
Figure 6: Suppose green blocks are in-charge of a unique shard $\left( k _ { 1 } \right)$ On the left portion of the figure, $b ^ { \prime }$ eventually commits $b _ { 1 } ^ { 1 }$ . This figure illustrates two ways the restriction discussed in §5.2.2 may be bypassed.

However, $b _ { 1 } ^ { 1 }$ must still ensure its eventual inclusion in a leader’s causal history. This requirement is satisfied by achieving persistence. A block persists at round $r \operatorname { i f } > f + 1$ blocks from that round have paths to it. Since each block contains $\geq 2 f + 1$ pointers to blocks from the previous round, quorum intersection ensures that if a block persists at round $r ,$ all blocks from round $r + 1$ onwards must have a path<sup>1</sup> to it.

Consequently, if $b _ { 1 } ^ { 1 }$ persists at round 2, any leader from round 3 onwards is guaranteed to have a path to it. Therefore, absent a leader at round 2 and given that $\bar { b _ { 1 } ^ { 1 } }$ persists at round 2, its BO equals the execution prefix with respect to any leader from round $\geq 3$ that eventually commits it. Since the earliest such leader commits at round $^ { 4 , }$ exceeding the round at which $b _ { 1 } ^ { 1 }$ persists (round 2), early finality is achievable for the first uncommitted block in-charge of a shard containing exclusively Type α transactions.

## 5.2.2 Leader in the Next Round

In §5.2.1, early finality was achieved for $b _ { 1 } ^ { 1 }$ under the assumption that no leader exists in round 2. However, suppose $b _ { 1 } ^ { 2 }$ is a leader that commits without having a path to $b _ { 1 } ^ { 1 }$ (illustrated in the left portion of Fig. 6), where as $b _ { 1 } ^ { 1 }$ is eventually committed by $b ^ { \prime } \neq b _ { 1 } ^ { 2 }$ . In this case, we cannot assert that the BO of $b _ { 1 } ^ { 1 }$ is safe, as execution follows the totally ordered list of committed leaders, possibly placing $b _ { 1 } ^ { 2 }$ before $b _ { 1 } ^ { 1 }$ in execution order. We now discuss sufficient conditions to circumvent this situation.

One approach is to wait until leader $b _ { 1 } ^ { 2 }$ commits: Once $b _ { 1 } ^ { 2 }$ is known to be committed, we can guarantee that no other block in-charge of $k _ { 1 }$ will precede $b _ { 1 } ^ { 1 }$ in $H _ { b ^ { \prime } }$ . We formally show this in Proposition $\mathrm { A . 4 }$ . Since the earliest $b _ { 1 } ^ { 2 }$ may commit is at round 3, and the next leader $( b ^ { \prime } )$ can only exist from round 4 onwards, early finality remains achievable for block $b _ { 1 } ^ { 1 }$

Alternatively, if $b _ { 1 } ^ { 2 }$ has a pointer to $b _ { 1 } ^ { 1 }$ (illustrated in the right portion of Fig. 6), then committing $b _ { 1 } ^ { 2 }$ also commits $b _ { 1 } ^ { 1 }$ . Since $b _ { 1 } ^ { 1 }$ is from an earlier round, our ordering method guarantees it executes before $b _ { 1 } ^ { 2 }$ . This generalizes as follows: for a block $b _ { i } ^ { r }$ , if $b _ { i } ^ { r + 1 }$ is a leader with a pointer to $b _ { i } ^ { r }$ , then $b _ { i } ^ { r }$ executes before $b _ { i } ^ { r + 1 }$ when committed.

How can we determine which blocks may be elected as leaders in round $r + 1 2$ At each wave’s beginning, the labeling of steady and fallback votes across rounds is predetermined, enabling identification of potential committed steady lead ers per wave. However, determining potential fallback leaders is not possible a priori. Consequently, when a fallback leader could potentially commit, we conservatively assume any block in the wave’s first round could become a committed fallback leader. In this case, we require $b _ { i } ^ { r + 1 }$ to have a pointer to $b _ { i } ^ { r } ,$ , guaranteeing that $b _ { i } ^ { r + 1 }$ will not execute before $b _ { i } ^ { r }$ . We formalize this requirement in Proposition ${ \mathrm { A } } . 3 .$

We denote all conditions specified in this subsection as leader-checks for shard $k _ { i } .$ Specifically, if either condition is satisfied for a block b from round r with respect to block $b _ { i } ^ { r + 1 }$ , we say that it passes the leader-checks for shard $k _ { i }$ . We summarize and illustrate the detailed conditions for leaderchecks in Algorithm A-1.

## 5.2.3 Subsequent Uncommitted Blocks

We now demonstrate how blocks other than the earliest uncommitted ones in-charge of a shard may achieve early finality. Reusing the conditions specified in Sections 5.2.1 and $5 . 2 . 2$ is insufficient. We illustrate this limitation by examining $b _ { 2 } ^ { 3 }$ in Fig. 5. Suppose $b _ { 2 } ^ { 3 }$ persists in round 4, passes the leader-check for shard $k _ { 2 }$ and is eventually committed by $b ^ { \prime \prime } .$ Further suppose $b _ { 2 } ^ { 2 }$ does not persist in rounds 3, making it impossible to determine whether $b _ { 2 } ^ { 2 }$ will be in $H _ { b ^ { \prime \prime } }$ preceding $b _ { 2 } ^ { 3 }$ in execution. This is because although $b _ { 2 } ^ { 3 }$ ensures its eventual commitment by persisting in round 4, the fate of uncommitted blocks in-charge of $k _ { 2 }$ prior to round 3 remains uncertain.

A straw-man solution would require all uncommitted blocks prior to round 3 and in-charge of $k _ { 2 }$ to be part of $b _ { 2 } ^ { 3 } \mathrm { ^ s }$ causal history, but we illustrate in Fig. 5 that this may not be sufficient. Similar to the problem described in §3.3, having complete knowledge of all blocks locally does not necessarily imply the execution order. A leader’s causal history might include only a subset of those blocks, resulting in a completely different execution order from the one in $b _ { ? } ^ { 3 } \mathrm { { ^ { s } } }$ BO.

However, if a committed leader must include a proper prefix of those blocks, then we can ensure the eventual execution is consistent with $b _ { 2 } ^ { 3 } \colon$ BO. Lemonshark addresses this challenge by requiring block $b _ { i } ^ { r }$ to have a pointer to $b _ { i } ^ { r - 1 }$ , where the latter has SBO. This creates a recursive path of blocks from $b _ { i } ^ { r }$ to the oldest uncommitted block in-charge of $k _ { i }$ in round ${ \hat { r } } ,$ traversing blocks from rounds rˆ + 1 to r − 1 that are in-charge of $k _ { i } .$ . When such a path exists, we demonstrate in Fig. 5 that this structure is sufficient to ensure that any committed leader must include a proper prefix of this chain; it may not contain an arbitrary subset of blocks from this chain within its causal history.

More generally, if $b _ { i } ^ { r }$ points to $b _ { i } ^ { r - 1 }$ where the latter has SBO, persists in r + 1, and passes the leader-check for $k _ { i }$ , we can guarantee that no block in-charge of $k _ { i }$ that is not contained in $b _ { i } ^ { r } \colon$ causal history can execute before $b _ { i } ^ { r } .$ . Therefore, we can ensure that the BO of $b _ { i } ^ { r }$ will match the execution prefix with respect to the leader that eventually commits it and thus have SBO.

Algorithm 1 α-STO Eligibility Check   
1: function α-STOCHECK(t ∈ $b _ { i } ^ { r } )$   
2: if ∃t<sup>′</sup> ∈ DL where t modifies same key as t<sup>′</sup> then   
3: return false   
4: end if   
5: if not LEADERCHECK $( b _ { i } ^ { r } , k _ { i } )$ then   
6: return false   
7: end if   
8: return $\left( ( b _ { i } ^ { r } \right)$ is oldest uncommitted block in-charge of k<sub>i</sub>) or $( b _ { i } ^ { r }$ points   
to $b _ { i } ^ { r - 1 }$ and $\dot { b } _ { i } ^ { r - 1 }$ has SBO) and $( b _ { i } ^ { r }$ persists in r + 1)   
$9 { : }$ end function   
Note: $D L _ { i }$ <sub>r</sub> will be elaborated further when we discuss Type γ transactions   
in $\ S 5 . 4 . 3$ . LEADERCHECK() is described with §5.2.2 and illustrated in   
Algorithm A-1.

Since the earliest a non-leader block $b _ { i } ^ { r }$ can be committed is in round $r + 2 .$ , while learning that it persists can be achieved in $r + 1$ , early finality remains possible. We illustrate all sufficient conditions for a Type α transaction to have STO in Algorithm 1 and provide formal proofs in Lemma A.2. We also demonstrate in Proposition A.6 that since a substantial subset of at least $\textstyle { \frac { 3 f + 2 } { 2 } }$ blocks from each round must persist in the subsequent round, early finality for some blocks remains achievable even in the presence of byzantine adversaries and network asynchrony.

## 5.3 Type β: Cross-shard Read Transactions

Type β transactions differ from Type α transactions by reading from a different shard that they write to. Since Type β transactions continue to write to the shard that their containing block is in-charge of, they retain the same requirements as Type α transactions. Additionally, we must ensure that the perceived read value when evaluating its TO matches that obtained when evaluating the execution prefix of the transaction with respect to the leader that eventually commits it.

In this subsection, we specifically examine how a particular block from round r may exhibit characteristics that accommodate possible modifications to the read value occurring before, during, and after r. We then identify conditions sufficient for a Type β transaction within it to achieve early finality . To aid in our illustration, consider a Type β transaction t in a nonleader block $b _ { i } ^ { r }$ . It reads from $k _ { j } : k _ { j } \neq k _ { i }$ and is eventually committed by a leader block $b ^ { \prime }$

## 5.3.1 Read Value Before r

Similar to §5.2.3, we must ensure that all possible uncommitted blocks modifying $k _ { j }$ prior to round r execute before $b _ { i } ^ { r } .$ . This is achieved by having $b _ { i } ^ { r }$ point to $b _ { j } ^ { r - 1 }$ , where the latter has SBO. We can then assert: no uncommitted blocks in-charge of $k _ { j }$ existing before round r will execute before $b _ { i } ^ { r }$ Alternatively, if the oldest uncommitted block in-charge of $k _ { j }$ is at round $\geq r ,$ then no block in-charge of $k _ { j }$ prior to round r may be ordered before $b _ { i } ^ { r }$ in execution.

## 5.3.2 Read Value During r

Our ordering procedure (Definition 4.1) orders blocks of the same round in a mere deterministic order. Therefore, it is possible that $b _ { j } ^ { r }$ exists in $H _ { b ^ { \prime } }$ and is ordered before $b _ { i } ^ { r } .$ . We do not make any ordering assumptions for blocks within the same round. Yet, we have to ensure that $b _ { j } ^ { r }$ does not affect the execution prefix of t with respect to $b ^ { \prime }$

![](images/ffc8870103ca40f926ccc1117cd775c9682b86909733c646ca996d62428b362c.jpg)  
Figure 7: Suppose the green and yellow blocks are in-charge of two distinct shards, $k _ { 1 } , k _ { 2 }$ respectively, no blocks exist before round 1, and leader $b ^ { \prime }$ eventually commits $b _ { 1 } ^ { 2 }$ . This figure illustrates the two cases in which $b _ { 2 } ^ { 2 }$ may be committed while $b _ { 1 } ^ { 2 }$ is not—a case for Type β transactions.

Instead, if a node were to witness $b _ { j } ^ { r }$ in its local DAG, it has to verify if it contains any transactions that write to the key that t reads. If it does not, then it need not worry if any transaction in $b _ { j } ^ { r }$ were to affect the execution prefix of t with respect to $b ^ { \prime }$ . However, if it does, $b _ { j } ^ { r }$ must be committed by a different leader $b ^ { \prime \prime }$ in a round earlier than that of $b ^ { \prime } ,$ so as not to affect the execution prefix of t with respect to $b ^ { \prime }$ . This condition is analogous to the first one described in §5.2.2. There exist some intricacies in when exactly $b _ { j } ^ { r }$ is committed. We illustrate $2$ cases in Fig. 7, focusing on the green block $b _ { 1 } ^ { 2 }$ Suppose $b _ { 1 } ^ { 2 }$ has already satisfied all requirements described in §5.3.1 and contains a Type β transaction (t) that reads from the yellow shard $k _ { 2 }$

In the first case (depicted in the left portion of Fig. 7), $b _ { 2 } ^ { 2 } \in H _ { b ^ { \prime \prime } }$ , where $b ^ { \prime \prime }$ is a committed leader. Furthermore, $b _ { 2 } ^ { 2 }$ does not have a path to $b _ { 2 } ^ { 1 }$ and not $b _ { 1 } ^ { 2 }$ , but $b _ { 1 } ^ { 2 }$ has a path to $b _ { 2 } ^ { 1 }$ (where the latter has SBO). Per §5.3.1, $b ^ { \prime \prime }$ must therefore have a path to $b _ { 2 } ^ { 1 }$ . At this point, all blocks before round 3 that are in-charge of $k _ { 2 }$ have been committed, and we can be assured that no block in-charge of $k _ { 2 }$ before round 3 will supersede $b _ { 1 } ^ { 2 }$ in $H _ { b ^ { \prime } }$ . In the second case (depicted in the right portion of Fig. 7), $b _ { 2 } ^ { 2 }$ is a committed leader. Regardless of whether $b _ { 2 } ^ { 2 }$ has a path to $b _ { 2 } ^ { 1 }$ , once $b _ { 2 } ^ { 2 }$ is known to be committed, $b _ { 2 } ^ { 1 }$ satisfies the second condition of leader-checks on $k _ { 2 }$ (per §5.2.2) and t achieves STO. Similarly to the previous case, we can be assured that no block in-charge of $k _ { 2 }$ before round 3 will supersede $b _ { 1 } ^ { 2 }$ in $H _ { b ^ { \prime } }$ that does not exist in $H _ { b _ { 1 } ^ { 2 } }$

## 5.3.3 Read Value After r

Lastly, similar to §5.2.2, we must consider the case where block $\bar { b _ { j } ^ { r + 1 } }$ may contain transactions that modify the key t reads and is committed before $b ^ { \prime } / b _ { i } ^ { r } .$ In such a case, we simply perform the same leader-checks for $b _ { i } ^ { r }$ but on shard $k _ { j }$ . These checks can be omitted if $b _ { j } ^ { r + 1 }$ does not contain transactions that modify the key t is reading, since even if it precedes $b _ { i } ^ { r }$ in execution, it does not affect the execution prefix of t with respect to $b ^ { \prime }$

Collectively, with the conditions mentioned in Sections 5.3.1 and 5.3.2, we can ensure that blocks in-charge of $k _ { j }$ from rounds before, during, and after r will not impact the execution prefix of t with respect to $b ^ { \prime }$ . We illustrate the sufficient conditions for a Type β transaction to have STO in Algorithm 2. Furthermore, all these conditions may be evaluated by analyzing the local DAG before $b ^ { \prime }$ is committed; therefore, early finality for Type β transactions is achievable. We provide complete formal proofs in Lemma A.3.

Algorithm 2 β-STO Eligibility Check   
1: function β-STOCHECK(t ∈ $b _ { i } ^ { r } , k _ { j } : k _ { j } \neq k _ { i } )$   
2: i $\left. \hat { \exists } t ^ { \prime } \in D L _ { r } \right.$ where t modifies same key as t<sup>′</sup> or not α-STOCHECK(t ∈   
$b _ { i } ^ { r } )$ then   
3: return false   
4: end if   
5: if not $\left( ( b _ { j } ^ { r } \right)$ is oldest uncommitted block in-charge of k<sub>i</sub>) or $( b _ { i } ^ { r }$ points   
to $b _ { j } ^ { r - 1 }$ and $b _ { i } ^ { r - 1 }$ has SBO) then   
6: return false   
7: end if   
8: if $\mathbf { \delta } ^ { \mathrm { ~  ~ } } b _ { j } ^ { r }$ modifies key that t reads and $b _ { j } ^ { r }$ not yet committed then   
9: return false   
10: end if   
11: return LEADERCHECK $( b _ { i } ^ { r } , k _ { j } )$ or not $\exists t ^ { \prime } \in b _ { j } ^ { r + 1 }$ that modifies what   
t reads   
12: end function  
Note: $D L _ { r }$ will be elaborated further when we discuss Type γ transactions in §5.4.3. LEADERCHECK() is described in §5.2.2 and illustrated with Algorithm A-1.

## 5.4 Type $\boldsymbol { \gamma s }$ Coordinated Cross-Shard Transactions

Coordinated operations across multiple shards are a fundamental requirement in distributed databases. Atomic and serializable tuples of transactions enable consistent writes across shards. Combined with Type $\alpha , \beta$ transactions, these three transaction types are sufficient to express the core operations required by most distributed database workloads.

A Type γ transaction is a specialized tuple of Type $\alpha / \beta$ sub-transactions that are atomic and serializable as a tuple. As mentioned in §5.1, we will discuss Type γ transactions as a pair of sub-transactions.

Atomicity is guaranteed if all sub-transactions are eventually executed; this can be achieved by having both subtransactions include each other as part of its metadata. Therefore, if one is part of a block, the other will be known by all nodes and eventually be incorporated into the DAG and committed as well.

The challenge lies in ensuring that Type γ sub-transactions are serializable as a pair. We illustrate this with an example: Consider a Type γ transaction that swaps the values of two keys $k _ { j } ^ { 1 } \mapsto$ apple and $k _ { i } ^ { 1 } \mapsto$ orange, where $k _ { j } ^ { 1 } \in k _ { j } , k _ { i } ^ { 1 } \in k _ { i }$ and $k _ { i } \neq k _ { j } ^ { ' }$ . In this particular instance, the Type γ transaction comprises two Type β sub-transactions:

1. Sub-transaction 1: Read $k _ { j } ^ { 1 }$ and write it into $k _ { i } ^ { 1 }$

2. Sub-transaction 2: Read $k _ { i } ^ { 1 }$ and write it into $k _ { j } ^ { 1 }$

The desired outcome should be $k _ { j } ^ { 1 } \mapsto o r a n g e , k _ { i } ^ { 1 } \mapsto a p p l e$ However, as the sub-transactions execute independently and sequentially, the result will be both keys having identical values. This is the case even if both transactions are adjacent in the sorted causal history of a leader that commits them both. Furthermore, a third transaction (such as writing mango to $k _ { i } ^ { 1 } )$ may be ordered between the two sub-transactions, causing the final outcome to deviate from the desired result.

![](images/3a187a779e80ffafc8d7b7621a7a8fc72e43208390f88af79e7164e022b5f487.jpg)  
Figure 8: This figure shows how a Type γ transaction $( t _ { 1 } , t _ { 2 } )$ affects the execution order.

Therefore, the sub-transactions that constitute a Type $\gamma$ transaction must be executed atomically at the same time for the desired outcome to be achievable.

## 5.4.1 Ordering and Executing Type γ Sub-Transactions

Enforcing that both sub-transactions of a Type γ transaction are executed together is non-trivial, especially since both components of a Type γ transaction may exist in different blocks, potentially in different rounds and within different committed leaders’ causal histories.

Type α and $\beta$ transactions follow the commitment and execution procedure described in §3.1.2, while Type γ transaction executions deviate slightly. Consider two sub-transactions that constitute a Type γ transaction, $t _ { 1 } \in b _ { i } ^ { r _ { 1 } }$ and $t _ { 2 } \in b _ { j } ^ { r _ { 2 } }$ , where $b _ { i } ^ { r _ { 1 } } \neq b _ { i } ^ { r _ { 2 } }$ . We consider 3 cases:

• Consider $r _ { 1 } = r _ { 2 }$ and $b _ { i } ^ { r _ { 1 } } , b _ { j } ^ { r _ { 2 } }$ are committed by the same leader. Suppose $b _ { i } ^ { r _ { 1 } }$ is ordered before $b _ { j } ^ { r _ { 2 } }$ (per Definition 4.1). $t _ { 1 }$ will not be executed with the other transactions in $b _ { i } ^ { r _ { 1 } }$ . Instead, $t _ { 1 }$ is executed concurrently with $t _ { 2 }$ in $b _ { i } ^ { r _ { 2 } }$ . We illustrate this example in Fig. 8.

• Consider $r _ { 1 } < r _ { 2 }$ and $b _ { i } ^ { r _ { 1 } } , b _ { j } ^ { r _ { 2 } }$ are committed by the same leader. Since $b _ { i } ^ { r _ { 1 } }$ is from an earlier round, it is ordered before $b _ { j } ^ { r _ { 2 } }$ in the leader’s sorted causal history. Therefore, similar to the previous case, $t _ { 1 }$ is executed together with $t _ { 2 }$ in $b _ { j } ^ { r _ { 2 } }$

• Consider $b _ { i } ^ { r _ { 1 } } , b _ { j } ^ { r _ { 2 } }$ are committed by different leaders (with $b _ { i } ^ { r _ { 1 } }$ committed earlier). Transaction $t _ { 1 }$ will not execute until $t _ { 2 }$ is committed, and $t _ { 1 }$ will similarly be executed together with $t _ { 2 }$ in $b _ { j } ^ { r _ { 2 } }$

Essentially, although sub-transactions may exist in distinct blocks, they are reordered such that they execute together, as-if both exist in one of the 2 blocks. For illustration, we denote that block as the prime block and the corresponding transaction (that exists physically in the block) as the prime sub-transaction. The other block/transaction is likewise referred to as the non-prime block/sub-transaction.

A challenge of achieving early finality for Type γ transactions is determining which transaction is prime. This is mainly because it requires us to witness both blocks and identify which leader’s causal history they are part of.

Lemonshark’s technique to achieve early finality for Type γ transactions is straightforward: if we can guarantee that both sub-transactions are part of the same leader’s causal history, we can determine which sub-transaction is prime. Subsequently, from the position of the prime sub-transaction, we evaluate if STO for both sub-transactions can be achieved before it is committed.

## 5.4.2 Same Round, Same Leader

We now describe how early finality for Type γ transactions may be achieved per the first case described in §5.4.1. Consider two sub-transactions that constitute a Type γ transaction, $t _ { 1 }$ and $t _ { 2 } ,$ existing in blocks $b _ { i } ^ { r _ { 1 } }$ and $b _ { j } ^ { r _ { 2 } }$ respectively.

Same Leader’s Causal History The requirement that both blocks exist within the same leader’s causal history is readily satisfied. This condition is trivially met when a leader in round $\operatorname* { m a x } ( r _ { 1 } , r _ { 2 } ) + 1$ contains both blocks within its causal history. Conversely, when no leader from a round prior to max $( r _ { 1 } , r _ { 2 } ) + 1$ has either block in its causal history, the persistence of both blocks in round max $( r _ { 1 } , r _ { 2 } ) + 1$ ensures their eventual inclusion in the same committed leader’s $( b ^ { \prime } )$ causal history. We establish this property in Proposition A.7.

Suppose $b ^ { \prime }$ is the leader that ultimately commits both blocks. Under the assumption $r _ { 1 } = r _ { 2 }$ and $b _ { i } ^ { \bar { r } _ { 1 } }$ precedes $b _ { j } ^ { r _ { 2 } }$ in the ordering of $H _ { b ^ { \prime } } \colon t _ { 2 }$ constitutes the prime sub-transaction.

Condition for STO Firstly, we require that $t _ { 1 }$ and $t _ { 2 }$ be evaluated to have STO independently—treating each as an autonomous Type α or $\beta$ transaction. When the non-prime subtransaction $t _ { 1 }$ achieves STO independently, this indicates that all uncommitted blocks capable of influencing its outcome that exist in rounds $< r _ { 1 }$ are contained within $\bar { b _ { i } ^ { r _ { 1 } } }$

Similarly, satisfying the leader-checks ensures that blocks in the subsequent round $r _ { 1 } + 1 = r _ { 2 } + 1$ will not supersede them during execution according to our sorting procedure established in Definition 4.1. Given that both $b _ { i } ^ { r _ { 1 } }$ and $b _ { j } ^ { r _ { 2 } }$ are elements of $H _ { b ^ { \prime } }$ , this guarantees that $t _ { 1 }$ would maintain STO if it were the sole transaction in $b _ { j } ^ { r _ { 2 } }$

When no additional transactions exist in $b _ { i } ^ { r _ { 1 } }$ and $b _ { j } ^ { r _ { 2 } }$ , this condition alone suffices for STO evaluation of $t _ { 1 }$ and $t _ { 2 } .$ . However, given that this scenario is not frequently realized, we must account for the potential influence of other transactions in $b _ { i } ^ { r _ { 1 } }$ and those preceding $t _ { 2 } \in b _ { j } ^ { r _ { 2 } }$ on the outcome of $t _ { 1 }$ . To address this complexity, we impose a comprehensive constraint: all remaining transactions in both $\hat { b _ { i } ^ { r _ { 1 } } }$ and $b _ { j } ^ { r _ { 2 } }$ must have STO. This requirement enables the deterministic assessment of their impact on $t _ { 1 }$ in advance, enabling us to produce STOs for both $t _ { 1 }$ and $t _ { 2 }$ that match the execution prefix of $t _ { 1 }$ and $t _ { 2 }$ with respect to $b ^ { \prime }$

Given that every transaction within $b _ { i } ^ { r _ { 1 } }$ and $b _ { i } ^ { r _ { 2 } }$ can be determined to possess STO in round max $( r _ { 1 } , r _ { 2 } ) + \check { 1 }$ before commitment, early finality remains achievable for Type γ transactions. The complete formal proof is presented in Lemma A.4.

We relegate the more intricate case where $r _ { 1 } \neq r _ { 2 }$ to the appendix (Lemma A.5). Nevertheless, the underlying principle is intuitive: if we can reduce the problem to the one described in this section, then early finality is achievable as well.

## 5.4.3 Different Leaders, Delay List

As highlighted by the third case specified in §5.4.1—it is entirely possible that $b _ { i } ^ { r _ { 1 } }$ and $b _ { j } ^ { r _ { 2 } }$ are committed by two distinct leaders. In this particular case, we are unable to evaluate the TO of the non-prime sub-transaction (suppose it is $t _ { 1 } \in$ $b _ { i } ^ { r _ { 1 } } )$ until the prime counterpart is committed. This inability to evaluate the TO of $t _ { 1 }$ makes it impossible to derive the outcome of subsequent transactions from shard $k _ { i }$ that read or write to the same key that $t _ { 1 }$ modifies. This naturally implies that STO would be impossible to derive as well.

We handle this constraint with a blacklisting approach: by adding $t _ { 1 }$ in the Delay List for round $r _ { 1 } ~ ( D L _ { r _ { 1 } } )$ . The delay list $D L _ { r }$ contains transactions from rounds up to r that are appended in this manner. If a transaction in a block from round r reads or writes to the same key modified by a transaction that exists in $D L _ { r }$ , that transaction automatically becomes ineligible to achieve STO. To ensure that the delay list is comprehensive, we show in Proposition A.8 that when a node deems that a transaction were to fulfill all other requirements for STO, its view of the Delay List must include all transactions that may possibly affect it.

A Type γ sub-transaction is only removed from DL if both sub-transactions are committed, or when the prime subtransaction is evaluated to have STO. We elaborate on how the latter is possible in Lemma A.5, where $t _ { 1 }$ and t are part of the same leader’s causal history but in different rounds.

An unfortunate consequence of the Delay List mechanism is that if $t _ { 1 }$ is committed earlier, we are delaying its execution until $t _ { 2 }$ is committed, possibly incurring rounds of additional delay. Nevertheless, because Type γ transactions are assumed to be relatively rare (due to how the key-space is partitioned into shards), we expect this issue to have only a negligible impact in practice.

## 6 Pipelined Dependent Transactions

Orthogonal to our main insight in §5, we observe that clients with dependent transactions (where subsequent transactions rely on the outcomes of prior transactions) typically face multiplicative latency penalties. By providing tentative speculated results earlier, subsequent transactions may be introduced into the DAG sooner (Fig. 9). When speculation succeeds, this approach achieves lower latencies; when incorrect, subsequent transactions are merely aborted and latency reverts to the baseline case. We provide a more detailed analysis, experimental results, and the integration with Lemonshark’s core contributions in Appendix F.

## 7 Implementation

We implement Asynchronous Bullshark by forking Bullshark’s [3] open source repository, which itself forks from the Narwhal project [7] and utilizes Narwhal’s DAG structure for its consensus core. We then implement Lemonshark on top of our Asynchronous Bullshark implementation to interpret the DAG differently for early finality. The implementation is written in Rust and uses tokio [9] for asynchronous network ing. ed25519-dalek [4] is used as the cryptographic library and RocksDB [8] for persistent storage of the DAG.

![](images/c287005ec63cef3deb2874b533d7d0d9f4af6f47cd0b88487b41eeeaa2c30f5e.jpg)  
Figure 9: How speculation can aid in reducing latencies for dependent transactions. Suppose the pairs $t _ { a } , t _ { b }$ and $t _ { x } , t _ { y }$ are dependent. However, we allow $t _ { y }$ to be submitted earlier along with a speculated result for $t _ { x } , t _ { y }$ execution is contingent on whether that a speculated result is equivalent to the finalized outcome of $t _ { x }$

Baselines: We compare Lemonshark explicitly against Bullshark [29] as it is the only state-of-the-art asynchronous DAG-BFT with a complete open-source implementation. We exclude Tusk [23] from comparison as Bullshark’s greater leader election frequency yields 33% lower latencies. We also exclude Agreement-on-Common-Set asynchronous BFT protocols like Dumbo [40], as Tusk demonstrates substantial (20×) latency improvements over these approaches. Uncertified DAG BFT protocols either lack practical implementations [35] or operate under different network synchrony assumptions [12], which makes direct comparison with Lemonshark inappropriate.

## 8 Evaluation

In theory, early finality in Lemonshark should improve transaction latency while maintaining throughput and scalability of a DAG-BFT protocol. We now evaluate Lemonshark to empirically demonstrate the benefit of early finality. In particular, we aim to answer the following questions:

• Can Lemonshark consistently achieve lower latency through early finality, while maintaining high throughput and scalability?

• Can Lemonshark sustain its performance even for crossshard transactions?

• Can Lemonshark maintain its latency benefit even in the presence of failures?

We use two types of latencies in the evaluation. Consensus latency refers to the time taken for a block to be finalized after its reliable broadcast. End-to-end (E2E) latency refers to the duration for a transaction within a block to be finalized after it has been generated by the client. For Type γ transactions, both E2E/consensus latencies are recorded with respect to the latest submitted sub-transaction onto the DAG.

Experimental Setup: We deploy our testbed on AWS, utilizing m5.8xlarge [2] instances distributed across 5 regions: N. Virginia (us-east-1), N. California (us-west-1), Sydney (ap-southeast-2), Stockholm (eu-north-1), and Tokyo (apnortheast-1). Each machine has 10Gbps bandwidth, 32 vCPUs running at 3.1GHz, and 128GiB memory. These machines are selected as they mirror those deployed by production blockchains and represent commodity servers.

![](images/19bcc96af52e4ab3d12af41354a6329a942a4f47a0618094757808cbc157a4d4.jpg)  
Figure 10: Performance of Lemonshark with Type α transactions vs Bullshark with no faults, varying the number of nodes.

As described in §5.1, shard-rotation is deterministic and public, but clients should broadcast transactions to all nodes. Following previous works [11, 23, 29], our clients connect locally to each instance and continuously send streams of 512B “nop” transactions. This approach isolates consensus performance from two orthogonal factors: (1) client geolocation, which would otherwise introduce variable network delays based on client proximity to the instances<sup>2</sup>, and (2) transaction execution overhead, which would confound measurements of consensus latency.

To evaluate cross-shard operations, we mark each block’s meta at dissemination to denote transaction types it carries (e.g., whether it contains a set of type β transactions that read from other shards).

Narwhal proposes scaling dissemination by utilizing an additional “worker-layer” that performs the first step of reliable broadcast in batches. Blocks in the DAG then contain hashes representing batches. In our experiments, we utilize batch sizes of 500KB and block sizes of 1000B<sup>3</sup>. We utilize a leader-timeout value of 5 seconds; if a steady leader should exist in a round, each node waits that duration before proceeding without the leader’s block in its local DAG.

As discussed in §3.1.1, Byzantine nodes are unable to equivocate due to the reliable broadcast primitive. Therefore, in our experiments, we simulate only crash-faults. We deviate from past experimental methodologies [23, 29], normalizing failure behavior by randomly selecting faulty nodes and randomizing steady leader selection. We elaborate in Appendix E on why we believe this approach is fairer. We also elaborate in Appendix D how missing blocks caused by crash faults can be identified by honest nodes. All measurements represent the average of 3 independent runs of 3 minutes.

## 8.1 Single Shard Transactions

Lemonshark’s latency is optimal when all transactions are Type α. As such, we compare that performance with Bullshark with no crash-faults present. Since every non-leader block in Lemonshark should qualify for early finality after witnessing sufficient blocks in the subsequent round, consensus latency for all blocks approaches optimal at approximately 65% lower than Bullshark (Fig. 10). This performance is sustained even when we increase client transaction rates and committee sizes. Eventually, client transaction rates exceed consensus capacity, causing queues to form indefinitely and latencies to spike.

![](images/daddb9fd3b2ac3e7aa25d0a97095073a1c8df0458d1d1ede19663947f53b3288.jpg)  
Figure 11: Performance of Lemonshark with Type β transactions, while varying the amount of cross-shard activity and STO failure rates; “Cs Count” refers to “Cross-shard Count”.

For the remainder of our experiments, we utilize a baseline transaction rate of 100K-tx/s and a committee size of 10. This represents a moderate load that effectively stresses the consensus mechanism while remaining within capacity.

## 8.2 Cross-Shard Transactions

Since Type γ transactions consist of pairs of Type α/β transactions, their performance closely correlates with that of their constituent sub-transactions in failure-free scenarios. Therefore, we evaluate cross-shard behavior by simulating Type β transactions and γ sub-transactions. We configure 50%<sup>4</sup> of all blocks to contain cross-shard transactions that either read from a number of shards equal to “Cross-shard Count” or have sub-transactions distributed across that many shards. When a block in round r contains cross-shard transactions, we randomly determine the number of shards it interacts with (uniformly from 0 to “Cross-shard Count”) for either reads or sub-transaction placement. For each shard from which it reads, “Cross-shard Failure” denotes the probability that the read key is modified by another block in round r, or that the companion sub-transactions do not exist in the same round.

Given the relatively synchronous nature of the AWS network, the primary factor preventing a Type β transaction t (from a block in round r reading from $k _ { j } )$ from obtaining STO is not pointing to blocks from the previous round (§5.3.1) or failing the Leader-check (§5.3.3), but rather when $b _ { j } ^ { r }$ modifies the read value (§5.3.2). However, when $b _ { j } ^ { r }$ commits before t, we can determine its effect on the read value and evaluate STO for t. This scenario explains why, even when Type β transactions are abundant and “Cross-shard Failure” rates are high, our consensus latencies remain approximately 25% lower (Fig. 11) than those of Bullshark. Even when all transactions are cross-shard, we maintain ∼18% consensus latency reduction when “Cross-shard ${ \mathrm { C o u n t } } = 4 ^ { , , }$ (details in Appendix E.3).

![](images/205a5b965655e966437d187fdaad7a160b47448dd9ee3c2a8b5c733bd109856d.jpg)  
(a)

![](images/38c5558d98e050fe30345c3beee9edf0d99d37e2db0c44ef22d7b8985f96a71b.jpg)  
(b)  
Figure 12: Performance of (a) Type α (b) Type β/γ (with moderate amount of cross-shard activity, (Cross-shard Count = 4, Cross-Shard Failure = 33%, while varying the number of faults.

## 8.3 Performance under Failures

We vary the number of crash-faults to evaluate their impact on consensus latency. When $f = 1$ , Lemonshark’s consensus latency improvement decreased from approximately 65% to approximately 50%, and further declined to approximately 24% when $f = 3$ . As demonstrated in Fig. 12, Type $\beta / \gamma$ transactions exhibited similar performance degradation: approximately 23% improvement when $f = 1$ and approximately 14% when $f = 3$ . This behavior is expected, as commitment disruption reduces the likelihood of the scenario described in §5.3.2. For Type $\beta$ transactions, t and $b _ { j } ^ { r }$ are often committed together by a fallback leader instead. Nevertheless, Lemonshark consistently achieves lower latencies than Bullshark across all failure scenarios.

## 8.3.1 Missing Blocks In-Charge of a Shard

Since only a single node may write to a particular shard per round, if the node in-charge of the shard is faulty, transactions designated to that shard will be delayed till an honest becomes in-charge of that shard. This represents a fundamental trade-off in Lemonshark’s sharding design; if a transaction is submitted while the node in-charge of it is unavailable, that transaction will incur an additional delay. Those unfortunate transactions perform slightly worse than in Bullshark, with an average increase of approximately 500ms (approximately 12%) in end-to-end latency when f = 1, and approximately 1500ms (approximately 17%) when $f = 3$

## 9 Related Work

Traditional Asynchronous BFT Traditional DAG-free asynchronous BFT protocols [26, 38, 40, 42] utilize either the BKR [14, 15] or CKPS [18] agreement-on-common set paradigm; both with expected O(logn) time complexity. DAG-Rider [34] established the current standard for asyn chronous BAB protocols by achieving constant expected time complexity with high throughput by establishing a common core [19, 25] and subsequently electing a leader.

DAG-BFT with Weaker Network Assumptions Several descendants [11,29,48] of early DAG-BFT protocols [13,23,34] reduce commitment latency through leader-focused strategies, such as increasing leader count or introducing faster commitment rules. These improvements come at the cost of reduced resilience to asynchrony [11, 48]. Autobahn [30] addresses the inefficiency of lock-step dissemination in DAG-BFT but employs PBFT [20]-style commitment, weakening network assumptions to partial synchrony. In contrast, Lemonshark preserves strong asynchrony assumptions, aligning with DAG-Rider [34] and Tusk [23]. Since Lemonshark builds upon Bullshark, our insights extend to those protocols [23, 34].

Uncertified DAG-BFT Recent work has introduced “uncertified DAGs” [35, 41] to reduce DAG-BFT latency by replacing expensive reliable broadcast primitives with best-effort dissemination. However, this introduces a synchronization overhead on the critical path [11, 30]. This overhead can outweigh the latency savings, resulting in significant performance degradation under minor message loss.

Fast Finality in other works Other uncertified DAG-BFT protocols, such as Mysticeti-FPC [12], employ explicit voting to ensure conflict-free transaction ordering for distinct keys, allowing certain transactions to achieve finality faster. However, this approach differs fundamentally from Lemonshark: Mysticeti-FPC requires explicit coordination, whereas Lemonshark implicitly determines whether early finality conditions are satisfied through local DAG inspection.

For simplicity, Lemonshark evaluates early finality at the coarse-grained block level. However, the mechanism can be refined to operate at the transaction level exclusively as well (see Appendix C). Moreover, Mysticeti-FPC trades network resilience for performance and still inherits the synchronization issues fundamental to all uncertified DAG-BFT protocols.

Similarly, Hotstuff-1 [33] nodes “vote” explicitly by conveying their speculative execution results to clients. However, Hotstuff-1 also lacks resilience to network asynchrony, and its single-leader architecture limits throughput scalability.

## 10 Conclusion

In this work, we identify latency disparities between leader and non-leader blocks in DAG-BFT protocols and present Lemonshark: an asynchronous DAG-BFT protocol that enables early finality. Early finality allows non-leader blocks to return finalized results before commitment when specific conditions are satisfied, enabling them to achieve optimal latencies previously exclusive to leader blocks.

## Acknowledgements

We thank our shepherd Andreas Haeberlen and the anonymous NSDI reviewers for their insightful comments and valuable feedback. We are grateful to Natacha Crooks for her valuable discussions. Jialin Li was supported by the Singapore Ministry of Education, under Academic Research Fund Tier 2 grant MOE-T2EP20222-0016.

## References

[1] Accolade gathers \$202 million for new blockchain fund of funds as crypto market recovers. Wall Street Journal, https://arc.net/l/quote/sr jmeosq. Accessed: 2026-02-21.

[2] Amazon EC2 instance types. https://aws.amazon.com/ec2/instance-t ypes/m5/.

[3] Bullshark Github implementation. https://github.com/asonnino/narw hal/tree/bullshark-fallback.

[4] Dalek elliptic curve cryptography library. https://github.com/dalek-cry ptography/curve25519-dalek.

[5] European Central Bank: The digital euro. https://www.ecb.europa.eu/ euro/digital\_euro/html/index.en.html.

[6] Janus Henderson to follow BlackRock and Fidelity into tokenisation. https://arc.net/l/quote/srjmeosq.

[7] Narwhal Github implementation. https://github.com/facebookresearch/ narwhal.

[8] RocksDB, A persistent key-value store. https://rocksdb.org/.

[9] Tokio: An asynchronous runtime for the Rust programming language. https://tokio.rs/.

[10] ABRAHAM, I., MALKHI, D., AND SPIEGELMAN, A. Asymptotically optimal validated asynchronous Byzantine agreement. ACM Symposium on Principles of Distributed Computing (2019).

[11] ARUN, B., LI, Z., SURI-PAYER, F., DAS, S., AND SPIEGELMAN, A. Shoal++: High throughput DAG BFT can be fast! ArXiv abs/2405.20488 (2024).

[12] BABEL, K., CHURSIN, A., DANEZIS, G., KICHIDIS, A., KOKORIS-KOGIAS, L., KOSHY, A., SONNINO, A., AND TIAN, M. Mysticeti: Reaching the latency limits with uncertified DAGs. Network and Distributed System Security Symposium (2023).

[13] BAIRD, L. The Swirlds Hashgraph consensus algorithm: Fair, fast, Byzantine fault tolerance.

[14] BEN-OR, M. Another advantage of free choice (Extended Abstract): Completely asynchronous agreement protocols. In ACM SIGACT SIGOPS Symposium on Principles ofDistributed Computing (1983).

[15] BEN-OR, M., KELMER, B., AND RABIN, T. Asynchronous secure computations with optimal resilience (extended abstract). In ACM SIGACT-SIGOPS Symposium on Principles of Distributed Computing (1994).

[16] BONEH, D., LYNN, B., AND SHACHAM, H. Short signatures from the Weil pairing. Journal of Cryptology 17 (2001), 297–319.

[17] BRACHA, G. Asynchronous Byzantine agreement protocols. Inf. Comput. 75 (1987), 130–143.

[18] CACHIN, C., KURSAWE, K., PETZOLD, F., AND SHOUP, V. Secure and efficient asynchronous broadcast protocols. In Annual International Cryptology Conference (2001).

[19] CANETTI, R. Studies in secure multiparty computation and applications.

[20] CASTRO, M. Practical Byzantine fault tolerance. In USENIX Symposium on Operating Systems Design and Implementation (1999).

[21] CLARK, J., DONALDSON, A. F., WICKERSON, J., AND RIGGER, M. Validating database system isolation level implementations with version certificate recovery. Proceedings ofthe Nineteenth European Conference on Computer Systems (2024).

[22] CORREIA, M. P., NEVES, N. F., AND VERÍSSIMO, P. From consensus to atomic broadcast: Time-Free Byzantine-Resistant protocols without signatures. 82–96.

[23] DANEZIS, G., KOKORIS-KOGIAS, E., SONNINO, A., AND SPIEGEL-MAN, A. Narwhal and Tusk: A DAG-based mempool and efficient BFT consensus. European Conference on Computer Systems (2021).

[24] DOLEV, D., FISCHER, M. J., FOWLER, R. J., LYNCH, N. A., AND STRONG, H. R. An efficient algorithm for Byzantine agreement without authentication. Information and Control 52 (1982), 257–274.

[25] DOLEV, D., AND GAFNI, E. Some garbage in - some garbage out: Asynchronous t-Byzantine as Asynchronous benign t-resilient system with fixed t-trojan-horse inputs. ArXiv abs/1607.01210 (2016).

[26] DUAN, S., REITER, M. K., AND ZHANG, H. BEAT: Asynchronous BFT made practical. ACM SIGSAC Conference on Computer and Communications Security (2018).

[27] FISCHER, M. J., LYNCH, N. A., AND PATERSON, M. Impossibility of distributed consensus with one faulty process. J. ACM 32 (1985), 374–382.

[28] GAGOL, A., LESNIAK, D., STRASZAK, D., AND SWIETEK, M. Aleph: Efficient atomic broadcast in asynchronous networks with Byzantine nodes. ACM Conference on Advances in Financial Technologies (2019).

[29] GIRIDHARAN, N., KOKORIS-KOGIAS, L., SONNINO, A., AND SPIEGELMAN, A. Bullshark: DAG BFT protocols made practical. ACM SIGSAC Conference on Computer and Communications Security (2022).

[30] GIRIDHARAN, N., SURI-PAYER, F., ABRAHAM, I., ALVISI, L., AND CROOKS, N. Autobahn: Seamless high speed BFT. ACM SIGOPS Symposium on Operating Systems Principles (2024).

[31] HAN, R., YU, J., AND ZHANG, R. Analysing and improving shard allocation protocols for sharded blockchains. ACM Conference on Advances in Financial Technologies (2022).

[32] KAHN, A. B. Topological sorting of large networks. Communications ofthe ACM 5 (1962), 558 – 562.

[33] KANG, D. H., GUPTA, S., MALKHI, D., AND SADOGHI, M. Hotstuff-1: Linear consensus with one-phase speculation. Proceedings of the ACM on Management ofData 3 (2024), 1 – 29.

[34] KEIDAR, I., KOKORIS-KOGIAS, E., NAOR, O., AND SPIEGELMAN, A. All you need is DAG. ACM Symposium on Principles ofDistributed Computing (2021).

[35] KEIDAR, I., NAOR, O., POUPKO, O., AND SHAPIRO, E. Y. Cordial miners: Fast and efficient consensus for every eventuality. In International Symposium on Distributed Computing (2022).

[36] KINGSBURY, K., AND ALVARO, P. Elle: Inferring isolation anomalies from experimental observations. ArXiv abs/2003.10554 (2020).

[37] LIBERT, B., JOYE, M., AND YUNG, M. Born and raised distributively: Fully distributed non-interactive adaptively-secure threshold signatures with short shares. ACM symposium on Principles of Distributed computing (2014).

[38] LIU, C., DUAN, S., AND ZHANG, H. EPIC: Efficient Asynchronous BFT with adaptive security. IEEE/IFIP International Conference on Dependable Systems and Networks (DSN) (2020), 437–451.

[39] LLOYD, W., FREEDMAN, M. J., KAMINSKY, M., AND ANDERSEN, D. G. Don’t settle for eventual: Scalable causal consistency for widearea storage with COPS. ACM Symposium on Operating Systems Principles (2011).

[40] LU, Y., LU, Z., TANG, Q., AND WANG, G. Dumbo-MVBA: Optimal multi-valued validated asynchronous Byzantine agreement, revisited. Symposium on Principles ofDistributed Computing (2020).

[41] MALKHI, D., STATHAKOPOULOU, C., AND YIN, M. BBCA-CHAIN: One-Message, low latency BFT consensus on a DAG. ArXiv abs/2310.06335 (2023).

[42] MILLER, A. K., XIA, Y., CROMAN, K., SHI, E., AND SONG, D. X. The Honey Badger of BFT protocols. Proceedings of the 2016 ACM SIGSAC Conference on Computer and Communications Security (2016).

[43] MU, S., NELSON, L., LLOYD, W., AND LI, J. Consolidating concurrency control and consensus for commits under conflicts. In USENIX Symposium on Operating Systems Design and Implementation (2016).

[44] OKANAMI, N., NAKAMURA, R., AND NISHIDE, T. Load balancing for sharded blockchains. In Financial Cryptography Workshops (2020).

[45] PETERSEN, K., SPREITZER, M., TERRY, D. B., AND THEIMER, M. Bayou: Replicated database services for world-wide applications.

[46] SHEN, W., CUI, Y., SEN, S., ANGEL, S., AND MU, S. Mako: Speculative distributed transactions with geo-replication. In USENIX Symposium on Operating Systems Design and Implementation (2025).

[47] SHOUP, V. Practical threshold signatures. In International Conference on the Theory and Application ofCryptographic Techniques (2000).

[48] SPIEGELMAN, A., AURN, B., GELASHVILI, R., AND LI, Z. Shoal: Improving DAG-BFT latency and robustness. ArXiv abs/2306.03058 (2023).

[49] SPIEGELMAN, A., GIRIDHARAN, N., SONNINO, A., AND KOKORIS-KOGIAS, L. Bullshark: The partially synchronous version. ArXiv abs/2209.05633 (2022).

[50] TAN, C., ZHAO, C., MU, S., AND WALFISH, M. Cobra: Making transactional key-value stores verifiably serializable. In USENIX Symposium on Operating Systems Design and Implementation (2020).

## A Definitions and Proofs

## A.1 Definitions for Bullshark

This subsection describes the Bullshark consensus engine. We utilize definitions to illustrate better how Lemonshark works in the later sections.

## A.1.1 Blocks

Definition A.1 (Rounds and Waves). The protocol progresses in virtual rounds; For every round. Beginning from round 1, every 4 rounds constitute a wave; round 1-4 belongs to wave 1, round 5-8 to round 2, and so on.

In each round (r), a node p<sub>i</sub> may call upon the Reliable Broadcast Primitive to disseminate a message $( r b c ( m , p _ { i } , r ) )$ where m is the message. When a node receives that message, it calls deliv $\mathcal { e r } ( m , p _ { i } , r )$ . The Reliable Broadcast primitive guarantees the following properties:

• Agreement: If two honest party calls $d e l i \nu e r ( m , p _ { i } , r )$ $d e l i \nu e r ( m ^ { \prime } , p _ { i } , r )$ , then $m ^ { \prime } = m$

• Validity: If the sending node is honest, all honest nodes will eventually call $d e l i \nu e r ( m , p _ { i } , r )$

• Totality: If an honest node calls deliver $( m , p _ { i } , r )$ , all honest nodes eventually call $d e l i v e r ( m , p _ { i } , r )$ .

In this work, we imagine a 2-phased reliable broadcast primitive akin to Bracha’s reliable broadcast [17].

Definition A.2 (Blocks and Pointers). A block b is the result of a message being delivered deliver $\cdot ( m , p _ { i } , r ) ,$ ; we say p<sub>i</sub> produced the block b in round r. The message m includes a set of transactions $b = [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ]$ ordered by $p _ { i } ,$ as well as a set of at least $2 f + 1$ blocks from r − 1. We say b has pointers to any block within that set.

In Bullshark, blocks from r might have direct pointers to blocks in $r ^ { \prime } : r ^ { \prime } < r - 1$ . These pointers are called “weaklinks”. However, in this work, we disregard this optimization and focus solely on what they refer to as “strong-links”; or pointers to the immediate previous round r − 1.

It is also clear how the blocks and their pointers intrinsically form a DAG, where the blocks are the vertices and the pointers represent the edges.

Definition A.3 (Block Path). For a block b<sup>′</sup> in round r<sup>′</sup> and a block b in round $r : r ^ { \prime } > r ,$ b<sup>′</sup> has a path to b if1) b<sup>′</sup> has a pointer to b, or 2) there exist blocks in rounds $r ^ { \prime } - 1$ to $r + 1$ that b<sup>′</sup> has pointers recursively to b.

## A.1.2 Leaders and Votes

In Bullshark, there exist two classes of leaders: Stable leaders for when the network is relatively synchronous, and fallback leaders when there exists byzantine interference or asynchrony.

Definition A.4 (Stable Leader). A Stable leader is a pseudonym that is deterministically given to a block in the first and third rounds of any wave.

Stable leaders are typically assigned in a round-robin manner.

Definition A.5 (Fallback Leader). A fallback leader is a pseudonym randomly given to a block in the first round of any wave. This allocation is only revealed at the end of the fourth round of the wave, utilizing a global perfect coin.

Definition A.6 (Raw Causal history of a block). The raw causal history of a particular block b is the blocks to which it has paths to.

Definition A.7 (Stable Vote). For a particular wave w : w > 1, in the raw causal history ofthe block produced by $p _ { i }$ in the first round ofthe wave: ifit shows either the 2nd Stable leader in wave w − 1 or the Fallback leader is committed, then paths by blocks produced in the 2nd and last rounds in w by the same node are considered stable votes.

Definition A.8 (Fallback Vote). For a particular wave w : w > 1. In the raw causal history of the block produced by p in thefirst round ofthe wave: ifit shows neither the 2nd Stable leader in wave w − 1 nor the Fallback leader is committed, paths by the block produced by $p _ { i }$ in the last round ofw to the Fallback leader are considered as afallback vote.

In Bullshark, a leader that has garnered sufficient votes is considered Committed. By quorum intersection, it’s clear to see that only a single leader type may be committed for the first round of a wave.

Definition A.9 (Committed Leader). A leader is “Committed” once it has received sufficient votes; a fallback leader that has received at least 2f + 1fallback votes, or a stable leader that has received at least 2f + 1 stable votes in the same wave. A leader is also “Committed” if it’s in another committed leader’s causal history, and has obtained sufficient votes: $\geq$ f + 1 ofthe appropriate vote type with less than f + 1 votes of the other vote type present. .

## A.1.3 Causal Histories

Once a leader is committed, the blocks it has paths to are ordered deterministically. As such, we define:

Definition A.10 ((Sorted) Causal History of a Block). For a block b, its causal history is the set ofnodes that are part of a sub-DAG, where b is the root, exclusive ofthe blocks that are in the previous known committed leader’s causal history. Its sorted causal history is obtained by applying Kahn’s algorithm to the sub-DAG and reversing the list. where ties (blocks ofthe same round) are broken deterministically. We denote this list as $H _ { b } = [ \dots , b ]$

The causal history of any block excludes blocks that are already committed, as those blocks cannot be executed again and are safe to ignore. In contrast to previous works that accept any deterministic method, we specify a particular ordering procedure. This choice is both intuitive (older blocks execute first, in round-by-round order) and critical to Lemonshark, ensuring that older blocks never precede newer blocks. We do not impose constraints on how blocks from the same round are ordered, provided the ordering remains deterministic. We illustrate this concept in Fig. 3.

Once a leader commits, we commit and execute transactions within blocks of its sorted causal history sequentially, proceeding block by block. Consequently, non-leader blocks are committed if and only if they exist in the sorted causal history of a committed leader block, where any non-leader block may be included in at most one committed leader’s causal history. For a committed leader $b ^ { \prime } .$ , we say it commits $b : b \in H _ { b ^ { \prime } }$ as well as all transactions in b. Given the strict monotonic ordering between committed leaders, for leaders $b ^ { \prime }$ and $b ^ { \prime \prime }$ that are committed consecutively, all elements in $H _ { b ^ { \prime } }$ are committed before those in $H _ { b ^ { \prime \prime } }$

Definition A.11 (Commitment of a non-leader block). For a non-leader block b, it is committed ifit is in the causal history ofa committed leader block $b ^ { \prime } : b \in H _ { b ^ { \prime } }$ and b<sup>′</sup> has sufficient votes. We say b and its transactions are committed by b<sup>′</sup> in the order of $H _ { b ^ { \prime } }$

Definition A.12 (Commitment ordering). For two subsequently committed leaders $b ^ { \prime } , b ^ { \prime \prime }$ from rounds $r ^ { \prime } , r ^ { \prime \prime }$ such that $\bar { \boldsymbol { r ^ { \prime } } } < \boldsymbol { r ^ { \prime \prime } }$ where $H _ { b ^ { \prime } } = [ b _ { 1 } , b _ { 2 } , b ^ { \prime } ] , H _ { b ^ { \prime \prime } } = [ b _ { x } , b _ { y } , b ^ { \prime \prime } ]$ We say $b ^ { \prime }$ and elements in H ′ are committed before $b ^ { \prime \prime }$ and elements in $H _ { b ^ { \prime \prime } }$ . Similarly in $H _ { b ^ { \prime } }$ we say $b _ { 1 }$ is committed before $b _ { 2 }$

## A.1.4 Transaction/Block Outcomes

Definition A.13 (Key-spaces and Transactions). Let K represent the key-space ofa database, and a transaction as a unit of work that modifies a key $k \in K$ in the database.

Definition A.14 (Transaction Outcome (TO)). For a block $b = [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ] ,$ , the transaction outcome (TO) oft is the outcome $o f t _ { i }$ when executing transactions in the following order: $H _ { b } [ : - 1 ] + [ t _ { 1 } , \dots , t _ { i } ]$ , where $H _ { b } [ : - 1 ]$ is the prefix of $H _ { b }$ exclusive ofb.

Definition A.15 (Block Outcome (BO)). For a block b and its Sorted Causal History $H _ { b } ,$ the Block Outcome (BO) ofb is the execution results of all transactions in b after executing the blocks in the order of H<sub>b</sub>.

It is key to note that a block’s causal history changes based on which leader a node believes is the latest that has been committed. Therefore, a node’s view on a block’s sorted causal history, as well as the TO of the transactions within the block might not be static.

Definition A.16 (Execution Prefix (Block)). For blocks $b ^ { \prime } , b$ $\boldsymbol { b } = [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ] ,$ , where $b \in H _ { b ^ { \prime } }$ . The execution prefix $b ^ { \prime } \langle b \rangle$ is the outcome of the transactions in b when executing the prefix of H<sub>b</sub>′ up to and including b $( i . e . , H _ { b ^ { \prime } } [ 0 : i n d e x ( b ) ]$ or $H _ { b ^ { \prime } } [ 0 : i n d e x ( b ) - 1 ] + [ t _ { 1 } , \dots , t _ { i } , \dots , t _ { p } ] \ ,$ . We describe this as the execution prefix ofb with respect to $b ^ { \prime } .$

Definition A.17 (Execution Prefix (Transactions)). For blocks $b ^ { \prime } , b : b = [ t _ { 1 } , \ldots , t _ { i } , \ldots , t _ { p } ] ,$ , where $b \in H _ { b ^ { \prime } }$ . The execution prefix $b ^ { \prime } \langle b ( t _ { i } ) \rangle$ is outcome of transaction $t _ { i }$ when executing the prefix of $H _ { b ^ { \prime } }$ right before b and $\left[ t _ { 1 } , \ldots , t _ { i } \right]$ (i.e., $H _ { b ^ { \prime } } [ 0$ $i n d e x ( b ) - 1 ] + [ t _ { 1 } , \dots , t _ { i } ] ) .$ . We describe this as the execution prefix $o f t _ { i }$ with respect to $b ^ { \prime }$

When the leader block $b ^ { \prime }$ (where $b \in H _ { b ^ { \prime } } )$ obtains sufficient votes to commit in round $r _ { \cdot } ^ { \prime }$ the execution prefix of each block/transaction in $H _ { b ^ { \prime } }$ with respect to $b ^ { \prime }$ becomes the finalized immutable outcome.

Definition A.18 (Safe Transaction Outcome (STO)). For a particular transaction $t _ { i } \in b ,$ we say that its transaction outcome is safe iffor a committed leader block $b ^ { \prime } : b \in H _ { b ^ { \prime } }$ , the transaction outcome of t<sub>i</sub> is equivalent to the execution prefix $b ^ { \prime } \langle b ( t _ { i } ) \rangle$ .

Definition A.19 (Safe Transaction Outcome (SBO)). If all transactions within a block b have STO, we say the block has a safe block outcome (SBO).

Definition A.20 (Early Finality). For a non-leader block b, earlyfinality is achievedfor b ifthe SBO ofb may be determined before b is determined to be committed.

Definition A.21 (Block Persistence). We say that a block b in round r persists in round $r ^ { \prime } : r ^ { \prime } > r ,$ if for any set of $2 f + 1$ blocks in round $r ^ { \prime } ,$ at least one block in the set has a path to $b .$

Proposition A.1. A block b in round r has greater than f blocks in round r + 1 pointing to it iff it persists in round $r + 1$

Proof. By quorum intersection. If there are at least $f + 1$ blocks in round $r + 1$ which have a path to b, then clearly any subset of size $2 f + 1$ blocks must contain at least one such block. If b persists, assume for the sake of contradiction that at most f blocks point to it. Take the set of all blocks that do not have a path to b. This set clearly has size at least $2 f + 1$ contradicting that b persists. □

The notion of Block persistence is that if a block has sufficient pointers to it at some round, then it will definitely be included in some committed leader’s causal history.

## A.1.5 Impossibility of Early Finality in Bullshark

In Bullshark, there is no restriction on which transactions may be included in which block. As such, a block may include transactions that touch on all keys in K. Therefore, in our proof, we demonstrate that it’s precisely because of this general approach to transaction block inclusion that leads to Bullshark being unable to achieve early finality.

Proposition A.2. Due to network asynchrony, there may exist at least f blocksfrom round r that do not persist in $r + 1$

Proof. Suppose at round r, there exists a 2 partitions of nodes: π ,π such that $\pi _ { 1 } \cap \pi _ { 2 } = \varnothing , \pi _ { 1 } \cup \pi _ { 2 } = \Pi , | \pi _ { 1 } | = 2 f + 1$ . Its possible that the blocks in π<sub>1</sub> only learn of blocks in its own partition. As a result, its blocks in $r + 1$ only point to the blocks produced by nodes in $\pi _ { 1 }$

Suppose at this point the partition is lifted. The nodes in $\pi _ { 2 }$ now see all blocks from round $r .$ Each block in $\pi _ { 2 }$ may point to all blocks created by those in $\pi _ { 2 } ,$ but those blocks may only get at most f pointers, and therefore do not persist in $r + 1$

Lemma A.1. Consider the Bullsharkprotocol; in the presence of Byzantine adversaries and network asynchrony, it is not possible to determine ifa non-leader block b in round r has SBO before it is committed.

Proof. Suppose b persists in round $r + 1$ and there exists a committed leader $b ^ { \prime }$ from $r ^ { \prime }$ obtains sufficient votes in round $r ^ { \prime } + \infty$ such that $b \in H _ { b ^ { \prime } }$ . We focus on a single transaction $t \in b .$ , that modifies key $k \in K$

Consider some block a in round r which contains transactions that modifies every single key in K. By Proposition $\mathrm { A . } 2 ,$ it is possible that by the means of an inactive adversary, or manipulated network ordering, a does not persist in round $r + 1$

It is clear that if a is ordered before b in execution, it will affect the BO of b. Since a does not persist, for any block $b ^ { \prime }$ there is guarantee that $a \in H _ { b ^ { \prime } }$ ′. Suppose that it holds that $a \in H _ { b ^ { \prime } }$ , and for a block $b ^ { \prime \prime }$ it holds that $a \in H _ { b ^ { \prime \prime } }$

For early finality, we must evaluate if b has SBO before it is committed.

Now, at round $r ^ { \prime } + \infty - 1$ , it is not known if b<sup>′</sup> will get sufficient votes to be committed as leader. If it is committed, then to achieve early finality, we must evaluate if b has SBO by this round. Suppose the SBO evaluation is that a is not committed and executed before transactions of b. Then consider that at round $r ^ { \prime } +$ ω it is revealed that $b ^ { \prime }$ is committed as leader, and so a is ordered before b. This conflicts with the evaluated BO for $^ { b , }$ and violates correctness. Conversely, suppose the SBO evaluation is that a is committed. Then suppose that at round $r ^ { \prime } + \infty$ it is revealed that $b ^ { \prime }$ is not committed, and eventually the next leader committed is $b ^ { \prime \prime }$ , where we have that $a \notin H _ { b ^ { \prime \prime } }$ , again violating correctness. As such, it is not possible to correctly decide on the finalized outcome of executing the transactions in b at round $r ^ { \prime } + \infty - 1$

Therefore, early finality is not possible in the presence of Byzantine adversaries and network asynchrony

## A.2 Lemonshark

Definition A.22 (Sharded Key-space). For the Key-space $K =$ $\{ k _ { 1 } , k _ { 2 } , \ldots , k _ { n } \}$ , let it be partitioned into n distinct shards $k _ { i } =$ $\{ k _ { i } ^ { 1 } , k _ { i } ^ { 2 } , \ldots \} : \forall i , j \in n , i \neq j , k _ { i } \cap k _ { j } = 0 .$ . We say a block is in-charge of a shard if its transactions only modify keys from that particular shard.

Definition A.23 (Shard ownership). A block b from round r and in-charge ofa shard $k _ { i } \in K$ is denoted as $b _ { i } ^ { r } .$

Lemonshark supports three types of transactions, each capable of early finality. For simplicity and as a proof of concept, we present these transaction types and argue that they are sufficient to cover the essential operations in typical database usage, namely, local updates, cross-shard reads, and coordinated atomic actions. These transaction types are:

• Type α: A transaction in a block in-charge of $k _ { i }$ that reads from and writes to $k _ { i }$

• Type β: A transaction in a block in-charge of $k _ { i }$ that reads from a key in $k _ { j }$ where $j \neq i$ and writes to $k _ { i }$

• Type γ: An unordered pair of Type $\alpha / \beta$ sub-transactions that are atomic and pair-wise serializable.

For clarity, we focus on Type β transactions that read from a single other shard, and Type γ transactions that are subtransaction pairs. Extensions to Type β transactions reading from arbitrary numbers of shards and Type γ transactions as n-tuples are detailed in Appendix B.

Definition A.24 (Pair-wise serializable). A pair of subtransactions is considered Pair-wise serializable if it is executed concurrently, with no other transaction interleaving $i t .$

Since a Type γ transaction is two separate sub-transactions that may exist in two separate blocks, it’s possible that one sub-transaction is committed before the other. For Type γ sub-transactions to be pair-wise serializable, they must be executed together. Therefore, the earlier committed subtransaction must be delayed. This is achieved by means of a Delay List.

Definition A.25 (Delay List (DL)). A Delay listfrom round r includes an ordered list oftransactions belonging to rounds up to r; we denote this at $D L _ { r } .$ Any transaction t that reads or modifies a key from round r automatically fails to gain STO if there exists a transaction in $D L _ { r }$ that also modifies the same key.

Suppose for a pair of sub-transactions $t _ { 1 } , t _ { 2 }$ that make up a Type γ transaction. If one of the sub-transactions $\left( t _ { 1 } \right)$ is committed before the other, or exists in an earlier round than the other $\left( t _ { 2 } \right)$ , the former is placed into the ordered delay list.

It is only removed from the DL once $t _ { 2 }$ is committed or has STO. $D L _ { r }$ includes all transactions that might be included in it before and up to round r. Since a transaction that is placed into the delay list has an unknown outcome until the other half is committed, we make the restriction that a transaction t that modifies or reads a key $k _ { i } ^ { j }$ may not have STO if there exists a transaction in DL that also modifies $k _ { i } ^ { j }$

Since only one block may modify a key k every round, we need not worry about concurrent additions into the $D L _ { r }$ involving the same shard.

## A.3 Leader check

Here, we discuss in more formal detail the leader check mentioned in §5.2.2

Algorithm A-1 Leader Check   
1: function LEADER\_CHECK(b<sup>r</sup>, k )   
2: if leader in round $r + 1$ or leader in round r + 1 is committed   
then   
3: return true   
4: end if   
5: $w  \lfloor r / 4 \rfloor + 1$   
6: steady\_ok ← enough steady votes in wave w   
7: fallback\_ok ← enough fallback votes in wave w   
8: if not steady\_ok and not fallback\_ok then   
9: return true   
10: end if   
11: steady\_leader\_check ← steady leader in $r + 1$ is in charge   
of k<sub>i</sub>   
12: if fallback\_ok and both leaders exist then   
13: return CHECKPATH(b<sup>r</sup>, $b _ { i } ^ { r + 1 } )$   
14: end if   
15: if steady\_ok and steady\_leader\_check then   
16: return CHECKPATH(b<sup>r</sup>, $b _ { i } ^ { r + 1 } )$   
17: end if   
18: return true   
19: end function   
20: function CHECKPATH(b<sup>r</sup>, $b _ { i } ^ { r + 1 } )$   
21: return $b _ { i } ^ { r + 1 }$ has path to $b ^ { r }$   
22: end function

Definition A.26 (Leader Check). For a block b in round $r ,$ it b passes the leader check on shard $k _ { i } \mathrm { { \it { i f } } : }$

1. In the next round, there exist no leaders (odd round).

2. ifthere exists a steady leader and there exists sufficient steady votes, if it is in-charge of $k _ { i } ,$ it must have a pointer to $b .$

3. Ifthere exists sufficientfallback votes, $b _ { i } ^ { r + 1 }$ must have a pointer to b.

Or a leader in $r + 1$ is already committed, while b is not. Otherwise, the blockfails the leader check on shard $k _ { i } .$

Note that b does not need to be in-charge of shard $k _ { i }$ in this definition.

We now prove using the following propositions that if the leader check is satisfied for a block b, then we have sufficient conditions to be certain that the block in-charge of $k _ { i }$ in round $r + 1$ cannot execute before b.

Proposition A.3. Let b be an uncommitted block in round r that persists in round $r + 1 .$ . If b passes the leader check for shard $k _ { i } ,$ then b will always be committed before $b _ { i } ^ { r + 1 }$

Proof. Suppose otherwise, $b _ { i } ^ { r + 1 }$ executes before b.

Consider the case that $b _ { i } ^ { r + 1 }$ is committed due to a committed leader $b ^ { \prime }$ in round $r + 2$ or after. As b persists in round $\boldsymbol { r } + \boldsymbol { 1 } , \boldsymbol { b } ^ { \prime }$ must have a path to b and so it will also commit b. Recall from Definition A.10 that blocks are ordered in nondescending order of the rounds they are created. Therefore, b must be ordered to execute before $\bar { b } _ { i } ^ { r + 1 }$ in $H _ { b ^ { \prime } }$ and this case is impossible.

Therefore, the committed leader $b ^ { \prime }$ must exist in round $r + 1$ . Since $b _ { i } ^ { r + 1 }$ is committed by a leader block in round $r + 1$ , this implies $b _ { i } ^ { r + 1 } = b ^ { \prime }$ . As b passes the leader check for shard k, the second and third items of the leader check condition guarantee that $b ^ { \prime }$ must have a pointer to b. However, this means b will be committed by $b _ { i } ^ { r + \mathbf { \hat { l } } }$ and by the ordering of blocks in the causal history, b will execute before $b _ { i } ^ { r + 1 }$

This shows that the only block from $r + 1$ that can possibly be committed before a block from r that persists in $r + 1$ is a leader block in $r + 1$ . However, if this leader has pointers to the persisting block, it will not be committed before the persisting block due to the ordering defined in Definition A.10.

Proposition A.4. Let b be an uncommitted block in round r that persists in round $r + 1 .$ . If there exists a leader b<sup>′</sup> in round $r + 1$ where b ∈/ $H _ { b ^ { \prime } }$ , and b<sup>′</sup> is already known to be committed, then any uncommitted block in $r + 1$ may not be executed before b.

Proof. As b is not in $H _ { b ^ { \prime } }$ , the next elected leader that can commit b must be in round $r { \mathrm { + } } 2$ or after. Since b persists in r+ 1, this block must contain b in its causal history and so commit b. Due to the ordering defined in Definition A.10, no blocks in round r + 1 may be ordered and execute before b even if they exist and are in the next leader’s causal history. □

## A.3.1 STO for Type α

Let us define a notion that will be useful when showing that we can correctly determine STO for a transaction before the parent block is committed.

Definition A.27 (Complete Shard History). For an uncommitted block b in round r and a shard $k _ { i } ,$ let $b _ { i } ^ { \hat { r } }$ be the earliest uncommitted block in charge ofshard k from round rˆ where ${ \hat { r } } \leq r .$

We say b has Complete Shard History for $k _ { i }$ if and only if b has a path to b<sup>ˆ</sup> which includes all blocks from round $r - 1$ to $\hat { r } + 1$ that are in-charge of $k _ { i } .$ . We denote this ordered path ofblocks as $C _ { b } ( i ) = [ b _ { i } ^ { \hat { r } } , b _ { i } ^ { \hat { r } + 1 } . . . , b _ { i } ^ { r - 1 } , b ]$ , where $| C _ { b } ( i ) | = r -$ $\hat { r } + 1$

![](images/413916d72cef6061a76e23ca9ea5050ad1678da3ae8b840e3f003a3c6239fdd0.jpg)  
Figure A-1: This Figure illustrates the checks to ensure that if a leader block in-charge of a shard $k _ { i }$ in the immediate subsequent round exists, it must be executed after block b.

Observe that by requiring a path containing all the blocks in-charge of $k _ { i } ,$ , each block on this path also has Complete Shard History. Note that b does not have to be in-charge of k to have Complete Shard History for $k _ { i }$

Now, we show why Complete Shard History is useful in helping correctly determine STO. Suppose some block b in round r has Complete Shard History for shard $k _ { i }$ . Then b knows of all of the relevant transactions on shard $k _ { i }$ that can be committed. Further, if the next committed leader has a pointer to $^ { b , }$ then the leader must also have pointers to all of these blocks, and so these blocks will be committed. Therefore, b knows that all of these blocks must be executed, and so can correctly determine the outcome of executing these blocks before its own execution.

Proposition A.5. Consider a block b in round r which has complete shard historyfor k . Ifb passes the leader check on k and persists in $r + 1 ,$ , there may not be any block in-charge of $\mathrm { { } } : k _ { i }$ which is not in $H _ { b }$ that may be executed before b besides $b _ { i } ^ { r } .$

Proof. Let $b ^ { \prime }$ be the leader that eventually commits $b .$ Observe that as b has complete shard history for $k _ { i } ,$ , blocks incharge of $k _ { i }$ but not in $H _ { b }$ must be in round r or after. Now, assume otherwise that some block besides $b _ { i } ^ { r }$ in-charge of $k _ { i }$ from some round before r is executed before b. This implies that it must be committed by some leader $b ^ { \prime \prime }$ which commits before $b ^ { \prime }$ . If it is committed by $b ^ { \prime } .$ , our ordering (see Definition 4.1) guarantees that it is executed after $b .$

Suppose $b ^ { \prime \prime }$ is in round $r + 2$ or after. Since b persists in round $r + 1$ , it must hold that $b \in H _ { b ^ { \prime \prime } }$ and so is committed by $b ^ { \prime \prime }$ . This directly contradicts that $b ^ { \prime }$ is the leader that eventually commits b.

Now, suppose that $b ^ { \prime \prime }$ is in round $r + 1$ . Since b passes the leader-check, $b ^ { \prime \prime }$ must have a pointer to b and therefore commits b and again directly contradicts that b is committed by $b ^ { \prime }$ .

![](images/39c02bba9769234188ee4b5303ebf204e35ce5a77c7084e7facec5f3de8b7d30.jpg)  
Figure A-2: This Figure illustrates all the sufficient conditions for a Type α transaction to have STO.

Finally, i $\mathrm { f } b ^ { \prime \prime }$ is in round r, the only block in-charge of k that it can commit but is not in $H _ { b }$ is $b _ { i } ^ { r }$ (that is, $b ^ { \prime \prime }$ is $b _ { i } ^ { r } )$ . It cannot possibly commit any block in rounds $r + 1$ or after. □

Note that b does not need to be in-charge of $k _ { i }$ to have complete shard history for shard $k _ { i }$

Lemma A.2. For a shard $k _ { i } ,$ a Type α transaction $t \in b _ { i } ^ { r }$ can be determined to have STO in round r+1 ifall ofthefollowing hold:

• There does not exist any transaction in $D L _ { r }$ that modifies $k _ { i } .$

$b _ { i } ^ { r - 1 }$ has SBO and b<sup>r</sup> has a pointer to it, or $b _ { i } ^ { r }$ is the earliest uncommitted block in-charge of $k _ { i }$

• $b _ { i } ^ { r }$ passes the leader check on $k _ { i }$

• $b _ { i } ^ { r }$ persists in round $r + 1 .$

Proof. Recall that a transaction has STO if its TO matches the execution prefix of that transaction with respect to the leader that eventually commits it. Let $b ^ { \prime }$ be the leader that eventually commits $b _ { i } ^ { r }$

First consider the case where $b _ { i } ^ { r }$ is the earliest block incharge of $k _ { i }$ which is not committed. $\operatorname { A s } b _ { i } ^ { r }$ passes the leader check, by Proposition ${ \mathrm { A } } . 3$ it holds that $b _ { i } ^ { r + 1 }$ cannot execute before it. Next, as $b _ { i } ^ { r }$ persists in round $r + 1$ , any block incharge of $\cdot _ { k _ { i } }$ in round $r + 2$ or after cannot execute before it, as any leader committing such a block necessarily has a path to $b _ { i } ^ { r }$ and so commits it. By the ordering on the blocks, $b _ { i } ^ { r }$ must execute before any block in-charge of k<sub>i</sub> in round $r + 2$ or later. Therefore, it is safe to conclude that $b _ { i } ^ { r }$ will execute before any other blocks in-charge of $k _ { i }$ in rounds after r. Therefore, the transaction outcome of t must be equivalent against the execution prefix $b ^ { \prime } \langle b ( t _ { i } ) \rangle$ ⟩.

Suppose $b _ { i } ^ { r }$ is not the earliest uncommitted block in-charge of $k _ { i } ,$ but it has a pointer to $b _ { i } ^ { r - 1 }$ which has SBO. This implies either $b _ { i } ^ { r - 1 }$ is the earliest uncommitted block in-charge of shard k and the earlier argument holds for all its transactions; or it has a pointer to the block that is in-charge of $k _ { i }$ in the preceding round, which has SBO. By applying this argument recursively, this implies that $b _ { i } ^ { r }$ has complete shard history of $k _ { i } .$ . As $b _ { i } ^ { r }$ passes the leader check, by Proposition ${ \mathrm { A } } . 3$ and Proposition $\mathrm { A . 5 } ,$ , we can be sure that there does not exist any block not in $H _ { b }$ in-charge of $k _ { i }$ that may be executed before $b _ { i } ^ { r } .$

Since $\cdot { \bf b } _ { i } ^ { r - 1 }$ has SBO, its block outcome is equivalent to its execution prefix with respect to the leader block that commits it. As it must also have complete shard history for $k _ { i }$ (at round $r - 1 )$ , its block outcome must execute all of the blocks incharge of $k _ { i }$ in rounds prior to $r - 1$ in order of their rounds. Therefore this also holds true for the execution order of blocks in-charge of $k _ { i }$ by committed leader blocks. So it is clear that when committed by $b _ { \mathbf { \lambda } } ^ { \prime } , b _ { \mathbf { \lambda } _ { i } } ^ { r }$ must be the next block in-charge of $k _ { i }$ to be executed after $\dot { b } _ { i } ^ { r - 1 }$ . This naturally implies that the transaction outcome of any Type α transaction in $b _ { i } ^ { r }$ must be equivalent to the execution prefix of it against $b ^ { \prime } .$

Finally, it is straightforward to observe that these conditions can be determined in round $r + 1$

Proposition A.6. Even under network asynchrony and the presence of Byzantine adversaries, there must exist at least $( 3 f + 2 ) / 2$ blocksfrom round r that persist in $r + 1$

Proof. Suppose there exist $3 f + 1$ blocks in round r, and due to byzantine inaction, there exist only $2 f + 1$ blocks in round $r + 1$ . There may exist fewer than $3 f + 1$ blocks in round $r ,$ but with fewer blocks, more blocks persist, as there are fewer options for blocks in round r to point to. To minimize the number of blocks that persist in round $r + 1$ , each block in $r + 1$ have exactly $2 f + 1$ pointers to blocks in r.

Suppose there exist A blocks from round r that must persist in. To minimize the pointers from blocks in round r that point to the remainder $3 f + 1 - A$ blocks, we let all blocks in $r + 1$ point to those blocks in A.

This means each block in $r + 1$ need to point to a remainder of $2 f + 1 - A$ blocks in round $r _ { \ast }$

Since each $2 f + 1 - A$ blocks in the remainder $3 f + 1 - A$ blocks in r can only have at most $f$ blocks pointing to it and there exists $2 f + 1$ blocks, we need $\lceil 2 f + 1 / f \rceil = 3$ of these sets in the $3 f + 1 - A$ blocks. Therefore, we solve the inequality:

$$
\begin{array} { r } { ( 3 f + 1 - A ) ( 2 f + 1 - A ) > = 3 } \\ { 2 f + 1 > A > = ( 3 f + 2 ) / 2 } \end{array}
$$

Therefore, $( 3 f + 2 ) / 2$ is the minimum number of blocks that must persist in $r + 1$

Proposition A.6 shows that a certain number of blocks must persist in each round. Therefore, its possible for certain blocks to gain SBO even in the presence of byzantine adversaries and network asynchrony.

## A.3.2 STO for Type β

Lemma A.3. Take any two distinct shards $k _ { i } , k _ { j }$ . Let $b _ { i } ^ { r }$ be a block in round r in-charge of shard $k _ { i } ,$ , and let $\dot { b } _ { j } ^ { r - 1 } , b _ { j } ^ { r } , b _ { j } ^ { r + 1 }$ be blocks in-charge $o f k _ { j }$ in rounds $r - 1 , r , r + 1$ respectively. A Type β transaction $t \in b _ { i } ^ { r }$ that reads from $k _ { j } ^ { a } \in k _ { j }$ can be determined to have STO in $r + 1$ ifall ofthefollowing hold:

1. t meets all of the conditions for STO for a Type α transaction (see Lemma A.2).

2. $b _ { i } ^ { r }$ has a pointer to $b _ { i } ^ { r - 1 }$ and it has SBO, or $b _ { j } ^ { r }$ is the oldest uncommitted block in-charge of $k _ { j }$

3. $b _ { j } ^ { r }$ does not have a transaction that modifies $k _ { j } ^ { a } ,$ , or $b _ { j } ^ { r }$ is known to already be committed by some leader block.

4. $b _ { i } ^ { r }$ passes the leader check for $k _ { j }$ or the $b _ { j } ^ { r + 1 }$ does not have a transaction that modifies $k _ { j } ^ { a }$

Proof. Let $b ^ { \prime }$ be the leader block that eventually commits $b _ { i } ^ { r } .$ As the transaction writes to $k _ { i }$ , we require that t meets the conditions for STO as if it is a Type α transaction, including that it persists in round $r + 1$

Now, since t reads from $k _ { j }$ , we now additionally need to ensure that our read value based on the block outcome of $b _ { i } ^ { r }$ will be the same as that for t when it is committed, so that the transaction outcome of t is equivalent to the execution prefix of t in $b ^ { \prime }$

![](images/54478f10abe0d62cd2d74ddf87eca5ac4e2c6ea90a9b8cbbaba950fd505b859f.jpg)  
Figure A-3: This Figure illustrates all the sufficient conditions for a Type β transaction to have STO.

First, suppose that either $b _ { j } ^ { r }$ does not have a transaction that modifies $k _ { j } ^ { a }$ . Given this, executing $b _ { j } ^ { r }$ before $b _ { i } ^ { r }$ in leads to an identical execution prefix of t with respect to $b ^ { \prime }$ as if it were executed after. Alternatively, if this does not hold, then we know that $b _ { j } ^ { r }$ is already committed by some previous leader. If so, then clearly $b _ { j } ^ { r }$ cannot be in $H _ { b ^ { \prime } }$ (by definition of causal history of a block) and therefore it will not affect the execution prefix of t with respect to $b ^ { \prime } .$ . In either case, we can thus safely ignore $b _ { j } ^ { r }$ as it has no effect on the execution prefix of t with respect to $b ^ { \prime }$

We have that either $b _ { i } ^ { r }$ has a pointer to $b _ { i } ^ { r - 1 }$ and $b _ { i } ^ { r - 1 }$ has SBO, or that $b _ { j } ^ { r }$ is the oldest uncommitted block in-charge of $k _ { j }$ . We then apply a similar argument as Lemma $_ { \mathrm { A } . 2 }$ . This implies that b has complete shard history of $k _ { j } .$ , and further that the blocks in-charge of $k _ { j }$ in $H _ { b _ { i } ^ { r - } }$ <sub>1</sub> must be executed in order of their rounds, followed by $b _ { j } ^ { \dot { r } - 1 }$ . Therefore, our read value of $k _ { j } ^ { a }$ in the transaction outcome of t will be equivalent to the execution prefix of t with respect to $b ^ { \prime }$ , as long as no block in-charge of $k _ { j }$ after round r affects the execution prefix of t with respect to $\bar { b } ^ { \prime }$

If $b _ { i } ^ { r }$ passes the leader check on $k _ { j } .$ , by Proposition $\mathrm { A . 5 . }$ there cannot exist any block in-charge of $k _ { j }$ that can be ordered before $b _ { i } ^ { r }$ in the next committed leader’s causal history besides $b _ { j } ^ { r } .$ . Otherwise, if $b _ { i } ^ { r }$ does not pass the leader check on $k _ { j }$ then we have that $b _ { j } ^ { r + 1 }$ does not have a transaction that modifies t. Then it is clear that executing $b _ { j } ^ { r + 1 }$ before $b _ { i } ^ { r }$ leads to an equivalent execution prefix of t with respect to $b ^ { \prime }$ as if it were executed after. Therefore, $b _ { i } ^ { r + 1 }$ will not affect the execution prefix of t with respect to $\bar { b ^ { \prime } } .$ . As $b ^ { \prime }$ persists in round $r + 1$ then no blocks in-charge of $k _ { j }$ will execute before $b _ { i } ^ { r }$

Therefore, we can conclude that the transaction order of t is equivalent to the execution prefix of t with respect to $b ^ { \prime } .$

These conditions can be evaluated in round $r + 1$

## A.3.3 STO for Type γ

The following proposition shows how we may infer that two blocks may exist in the causal history of a single leader block before even witnessing the said leader block.

Proposition A.7. Consider a block b in round r and a block $\hat { b }$ in round rˆ, and without loss ofgenerality let $r < { \hat { r } } .$ If both blocks persist in round rˆ + 1 and neither block is in the causal history ofany leader block before and up to round $\hat { r } + 1$ , then both blocks must exist in the same committed leader block’s causal history.

Proof. Since neither block exists in the causal history of leader blocks from before and up to round $\hat { r } + 1$ , the next possible leader block can contain both must exist after $\hat { r } + 1$ Since both blocks persist in round $\hat { r } + 1$ , that leader block must have a path to both blocks. Therefore, they must exist in the same committed leader block’s causal history. □

The following proposition shows that we will not incorrectly determine a transaction to have STO when there is uncertainty due to a conflicting transaction in the delay list.

Proposition A.8. Consider two blocks $b _ { i } ^ { r - 1 }$ ,b<sup>r</sup> in-charge of shard $k _ { i }$ in rounds $r - 1$ , r respectively.

Ifb points to $b _ { i } ^ { r - 1 }$ , which has SBO, or ifwe know b<sup>r</sup> is the oldest uncommitted block in-charge of $k _ { i } ,$ , then it implies that $D L _ { I }$ <sub>r</sub> contains all possible transactions that modified keys in $k _ { i } .$

Proof. If $b _ { i } ^ { r }$ was the oldest uncommitted block in-charge of $k _ { i }$ and it is in $r ,$ then any other possible block in-charge of $k _ { i }$ prior to r must have been committed and therefore known.

Similarly, if $b _ { i } ^ { r - 1 }$ has SBO, it implies that b has complete shard history of $k _ { i }$ . Therefore, there does not exist an uncommitted block in-charge of $k _ { i }$ from before round r that is not in $H _ { b }$ . Therefore, all blocks in-charge of $k _ { i }$ prior to r is known as well.

Since all blocks that are in-charge of k is known, there must not exist a transaction that would be in $D L _ { I }$ that we do not know. □

Definition A.28 (Type $\gamma$ sub-transactions execution order). Consider a Type γ transaction comprised of two subtransactions $t _ { 1 } , t _ { 2 }$ that exist in blocks $b _ { 1 } , b _ { 2 }$ from rounds $r _ { 1 } , r _ { 2 }$ respectively.

$I f r _ { 1 } = r _ { 2 }$ , and $b _ { 1 } , b _ { 2 }$ are in the same leader’s causal history, then $t _ { 1 } , t _ { 2 }$ are executed in some deterministic order between the 2 transactions.

$I f r _ { 1 } < r _ { 2 } ,$ , and $b _ { 1 } , b _ { 2 }$ are in the same leader’s causal history. Then $t _ { 1 }$ will be executed concurrently with $t _ { 2 } .$ That is to say, it is not executed along with the other transactions in $b _ { 1 }$

$H b _ { 1 } , b _ { 2 }$ are committed by different leaders. The one committed earlier executes at $m a x ( r _ { 1 } , r _ { 2 } )$ with the one committed later.

Lemma A.4. Consider a Type γ transaction of $^ 2$ subtransactions $t = [ t _ { 1 } , t _ { 2 } ]$ where $t _ { 1 } \in b _ { 1 } , t _ { 2 } \in b _ { 2 }$ in round r. The transaction t can be determined to have STO in $r _ { 1 } + 1$ if all of the following hold:

• Both $t _ { 1 }$ and t<sub>2</sub> may be evaluated to have STO independently.

• Every other transaction in $b _ { 1 }$ and $b _ { 2 }$ have STO.

• The conditions of Proposition A.7 is met and so there exists some eventually committed leader block b<sup>′</sup> such that both $t _ { 1 } , t _ { 2 }$ exist in $H _ { b ^ { \prime } }$

Proof. First, given that the conditions of Proposition A.7 hold, we now assume $b _ { 1 }$ and $b _ { 2 }$ are committed by the some leader block $b ^ { \prime } .$ , and without loss of generality, let the prime transaction be $t _ { 2 }$ . Given that blocks of the same round are ordered deterministical $\mathsf { l y } ,$ it is known that all blocks will order $b _ { 1 }$ before $b _ { 2 }$ and this assumption can be safely made.

Now, given that both $t _ { 1 }$ and $t _ { 2 }$ satisfy the requirements to have STO independently, the transaction outcome of $t _ { 1 }$ and $t _ { 2 }$ are each equivalent to their respective execution prefix with respect to $b ^ { \prime } .$ . However, now $t _ { 1 }$ will be concurrently executed with $t _ { 2 }$ instead of following the typical ordering on the blocks and transactions.

Given that all other transactions in $b _ { 1 }$ and the transactions prior to $t _ { 2 }$ in $b _ { 2 }$ will be guaranteed to execute before $t _ { 1 } .$ , their execution may now affect the transaction outcome of $t _ { 1 }$ . Given that all of these transactions have STO, their transaction out come is equivalent to their execution prefix with respect to $b ^ { \prime }$ and therefore, it can be correctly determined their effect on transaction outcome of $\dot { \boldsymbol { t } } _ { 1 }$ . Therefore transaction outcome of $t _ { 1 }$ now, when ordered concurrently with $t _ { 2 }$ is indeed equivalent to its execution prefix with respect to $b ^ { \prime }$ . This is illustrated with Fig. 8.

All of the above may be evaluated in round $r + 1$

Lemma A.5. Consider a Type γ transaction of 2 subtransactions $t = [ t _ { 1 } , t _ { 2 } ]$ where $t _ { 1 } \in b _ { i } ^ { r _ { 1 } }$ and $t _ { 2 } \in b _ { j } ^ { r _ { 2 } }$ , and without loss of generality, $r _ { 1 } < r _ { 2 }$

$t = [ t _ { 1 } , t _ { 2 } ]$ can be determined to have STO in round $r _ { 2 } + 1$ ifall ofthefollowing hold:

$t _ { 1 }$ independently has STO when considering it to be in $b _ { i } ^ { r _ { 2 } }$ . This condition includes that $b _ { i } ^ { r _ { 2 } }$ must be observed.

• $t _ { 2 }$ independently has STO.

• Every other transaction in $b _ { j } ^ { r _ { 2 } }$ has $S T O .$

• Furthermore, all other transactions in $b _ { i } ^ { r _ { 2 } }$ have STO given that $t _ { 1 }$ were to be in $b _ { i } ^ { r _ { 2 } }$ instead of $\dot { b _ { i } ^ { r _ { 1 } } }$ .

• The conditions of Proposition A.7 is met and so there exists some eventually committed leader block b<sup>′</sup> such that both $t _ { 1 } , t _ { 2 }$ exist in $H _ { b ^ { \prime } }$

Proof. First, given that the conditions of Proposition A.7 hold, we now assume that $b _ { i } ^ { r _ { 1 } }$ and $b _ { j } ^ { r _ { 2 } }$ are committed by the same leader block $b ^ { \prime }$

Since $r _ { 1 } < r _ { 2 } , t _ { 1 }$ will be moved to execute concurrently with $t _ { 2 }$ instead of in $b _ { i } ^ { r _ { 1 } }$ . Given that $b _ { i } ^ { r _ { 2 } }$ is observed, then now let t be removed from $b _ { i } ^ { r _ { 1 } }$ and placed as the last transaction in $b _ { i } ^ { r _ { 2 } }$ instead. Now, this becomes an instance which is covered by Lemma $\mathrm { A . 4 }$ . Given that the conditions of this lemma are met, then it holds that the conditions of Lemma $\mathrm { A . 4 }$ are satisfied as well. Therefore, the transaction order of $t _ { 1 }$ will be equivalent to its execution prefix with respect to $b ^ { \prime }$

There is one technical detail that is different, since it is known that $t _ { 1 }$ will now be executed with $t _ { 2 }$ (as if in $b _ { j } ^ { r _ { 2 } } )$ . Therefore, its presence in the delay list can now be safely ignored when considering STO for transactions in blocks incharge of $k _ { i }$ in between and including rounds $r _ { 1 }$ and $r _ { 2 } .$ , as it is guaranteed that this transaction will only execute after these blocks.

If the above conditions are true, STO may be evaluated at round $r + 1$ □

Lemma A.6. Type $\alpha , \beta ,$ ,γ transactions may be evaluated to have STO before the leader $b ^ { \prime }$ that includes them in its causal history is committed.

Proof. For a Type $\alpha , \beta$ transaction in round $r + 1$ , it may be evaluated to have STO in round $r + 1$ as per Lemmas $_ { \mathrm { A } . 2 }$ and ${ \mathrm { A } } . 3 .$ . Since the leader checks were passed, the earliest the transaction may be committed is round $r + 2 .$ , where $b ^ { \prime }$ is a steady leader.

For Type $\gamma$ transactions, that exist in two parts $b _ { 1 } , b _ { 2 }$ from rounds $r _ { 1 } , r _ { 2 }$ respectively. STO may be evaluated at round $m a x ( r _ { 1 } , r _ { 2 } ) + 1$ . whilst the leader may exist in the earliest round max $\left[ \left( r _ { 1 } , r _ { 2 } \right) + 1 + 1 \right]$ and committed in round $m a x ( r _ { 1 } , r _ { 2 } ) + 1 + 2$ □

Therefore, by Lemma ${ \mathrm { A . 6 } } ,$ early finality is possible for Type $\mathsf { \alpha } , \mathsf { \beta } ,$ , γ transactions.

## B Extending Type $\beta / \gamma$ transactions

Extending Type β transactions to read from a set of shards is quite simple. Suppose we have a transaction $t \in b _ { i } ^ { r }$ that reads from a set of shards $\mathcal { K } = \{ \ldots \} . \forall k _ { j } \in \mathcal { K } , b _ { i } ^ { r }$ needs points to a block $b _ { i } ^ { r - 1 }$ that has SBO, and it passes the leader check on shard $k _ { j } .$ If these conditions are achieved, it’s clear to see how Lemma ${ \mathrm { A } } . 3$ may be extended to prove that t has STO.

Extending Type γ transactions to be an n-tuple across n shards is quite simple as well. Suppose all n sub-transactions exist in the same round, have SBOs, and we can ensure that all sub-transactions will eventually be in the causal history of the same committed leader. Per Lemma A.4, the Type γ transaction has STO as well. A similar argument may be applied to Lemma A.5 when all n sub-transactions exist in different rounds, but is eventually committed by the same leader.

## C Future Work: A Finer Grained Lemonshark

For clarity, Lemonshark presents sufficient conditions for determining whether a block has SBO, evaluated recursively starting from the earliest uncommitted block in each shard. Intuitively, SBO is “inherited” from one block to the next: a block cannot have SBO if the uncommitted block in-charge of the same shard in the previous round does not.

However, this inheritance requirement is stronger than necessary for individual transactions. Consider blocks $b _ { 1 } , b _ { 2 } -$ the first and second uncommitted blocks in charge of a shard— and a type α transaction $t \in b _ { 2 }$ that modifies a key untouched by any transaction in $b _ { 1 }$ . Transaction t can achieve STO as long as $b _ { 2 }$ persists and passes the leader check, regardless of whether $b _ { 1 }$ has SBO or whether $b _ { 2 }$ references it.

This observation reveals that Lemonshark’s current conditions are sufficient but not necessary. Deriving tight necessary conditions for STO evaluation remains an interesting direction for future work.

## D Missing blocks, Weak links, Orphaned and Dangling Blocks

Determining the “oldest uncommitted block” for a shard in the presence of Byzantine nodes requires identifying whether missing blocks are genuinely absent or exist without a node’s knowledge.

Missing blocks can be ascertained by a node querying the remaining nodes to determine whether they voted in the second phase (vote phase) of the reliable broadcast [17]. If fewer than $2 f + 1$ nodes voted (ascertained by having $< f + 1$ positive responses out of the $2 f + 1$ responses obtained), such a block will never exist and can be categorized as missing.

However, if at least $2 f + 1 \ ( \geq f + 1$ out of the $2 f + 1$ responses obtained) nodes voted, that block might exist. This is not problematic if all blocks in subsequent rounds are known and none reference the missing block. We refer to those as orphaned blocks. Dangling blocks (blocks pointed to by only a small subset of blocks and never committed) are categorized similarly. Bullshark [29] allows blocks to reference blocks from non-immediate previous rounds via pointers referred to as “weak links.”

These weak links do not participate in consensus; instead, they are used to help orphaned or dangling blocks eventually get committed. However, since blocks may be referenced via weak links almost arbitrarily, we disallow such links in Lemonshark, as they enable arbitrary inclusion of blocks into a node’s causal history.

The problem with dangling blocks is that if they are not committed, they will always be the oldest uncommitted block in-charge of a particular shard, preventing other blocks incharge of the same shard from ever gaining SBO.

In this section, we will define limited look-back as a potential solution to handle such cases, effectively acting as a high-water mark that eventually excludes these dangling blocks from consideration.

We first define Sorted Causal History with Limited Lookback to be used in-place of Sorted Causal History.

Definition D.1 (Sorted Causal History with Limited look-back (v)). Suppose the last known committed leader is in round $r ^ { \prime } ,$ where the next possibly committed leader is in round $r ^ { \prime } + 2 .$ Consider a block b in round $r > r ^ { \prime }$ and let v be a publicly known constant. b’s Sorted Causal History with Limited lookback $L H _ { b }$ is defined to be all blocks in $H _ { b }$ that arefrom round $r ^ { \prime } + 2 - \nu$ or after. We denote $r ^ { \prime } + 2 - \nu$ as the watermark $m _ { b }$ for b.

Consider some block b in round r and the leader block $b ^ { \prime }$ in round $r ^ { \prime }$ that eventually commits b. One issue that can potentially occur with the above definition is that a node’s local view of $L H _ { b }$ may include blocks that are not in $L H _ { b ^ { \prime } }$ , if they have different watermarks. Therefore, we need to show that for any block $b \in L H _ { b ^ { \prime } }$ , their Sorted Causal History with limited look-back excludes blocks from the same rounds, that is, their watermarks are the same.

Lemma D.1. Consider a leader block b<sup>′</sup> from round r<sup>′</sup> that eventually commits. For all $b \in L H _ { b ^ { \prime } }$ , the watermark $m _ { b }$ of block b is identical to watermark $m _ { b ^ { \prime } }$ ofblock b<sup>′</sup>.

Proof. Suppose that for any node’s local view of the DAG, there exists a block $b \in L H _ { b ^ { \prime } }$ where its watermark differs from $m _ { b ^ { \prime } }$ . By the definition of watermark of b and $b ^ { \prime } .$ , this implies that there exist two distinct next possibly committed leaders from 2 different rounds, which is absurd. □

The next question to address is whether for a given block b (from round $r ) ,$ , the Sorted Causal History with Limited Lookback of b will differ for two distinct nodes. Observe that the only factor that changes the local view of the watermark is the knowledge of the latest committed leader. If a node evaluates a block to have met the criteria for SBO, the criterion will hold regardless of which leader prior to r is newly committed. This consistency is illustrated in Appendix A.2.

In other words, suppose the view of the watermark is for a fixed block b for a node is $m _ { b 1 }$ and it evaluates b to have SBO. Even if the view of the watermark for b is m where $m _ { b 2 } > m _ { b 1 }$ for another node, it will not alter the execution prefix of b with respect to the leader that eventually commits it. Intuitively, this holds because the node with the lower watermark must account for a larger set of conflicts.

It is also important to note that even in the case outlined using Definition 4.1, it is not possible for a node to initially evaluate a block as meeting the SBO criterion, and later, after learning of a more recently committed leader, revise this evaluation to not meet the SBO criterion. This holds as well when utilizing Definition D.1.

Thus, the use of Sorted Causal Histories with Limited Lookback eventually eliminates dangling blocks from consideration. By constantly updating the threshold for the oldest uncommitted block, this mechanism refreshes the possibility for blocks to meet the SBO criterion.

## E Additional Experimental Discussion

## E.1 Rationale for Randomizing Faulty Nodes

There are a few reasons to randomize which nodes are faulty; firstly, in the case where there is a single fault: In the original Bullshark [29] implementation, the steady leader is elected in a round robin manner. Which means it is possible that the supposed faulty node will never be the 2nd steady leader of a wave, causing the system to never enter fallback mode. Secondly, the original implementation orders the node randomly and then selects the leader in a round-robin manner, enabling the previous case even when $f > 1$ . Artificially improving the performance of the protocol when faults exist.

Lastly, since Lemonshark requires a recursive chain of SBO for a block to gain SBO (if it was not the latest uncommitted block). Randomizing the failures will result in a worse but fairer representation of Lemonshark.

## E.2 Major Code Differences

Here we discuss some changes made to Bullshark’s Code.

1. We were unable to get the claimed performance when utilizing parameters as described in their paper (utilizing their code). However, we achieved similar results when we utilized the parameters present in their repository<sup>5</sup>. We believe this could either be a mistake on their part or one of the various bugs in their fallback version of the protocol.

2. Similar to Narwhal-Tusk [23], nodes perform 1 round of one-to-all broadcast to create batches, and another oneto-all broadcast to form blocks including those batches. Each batch contains up to 500kB of transactions, but can be represented by a 32B hash. Therefore, a block size of 1000B should only contain approximately 32 batches. In their code, whenever producing a block, the entire batch queue is flushed, resulting in blocks containing an unbounded number of batches (and an extremely large block including many hashes). We set an upper-limit (bounded by the block size); therefore, we exhibit a queuing behavior in our results when the client transaction rate is increased.

3. In Bullshark’s implementation, they ordered the nodes sequentially and selected the last f nodes to be faulty. We instead, chose to randomized the selection of faulty nodes. Furthermore, we also randomized the steady leader election as compared to a simple round-robin rotation (per Bullshark). However, we add a restriction that no two consecutive steady leaders are the same. This is to introduce a more normalized yet realistic failure behavior. Previously, because the rotation of leaders was static, it was possible for the system to never enter fallback mode in some cases; when a single faulty node is only ever elected as the first steady leader of the wave— skewing the results. Our procedure allows the state to enterfall-back mode reliably when $f = 1$ , making it more aligned with an adaptive adversary.

## E.3 Additional Experiment results

Varying “Cross-shard probability” in Lemonshark In §8.2 we utilized “Cross-shard probability”= 50%, denoting the percentage of blocks containing Type $\beta / \gamma$ transactions; in Fig. A-4 we show the effects of varying that rate. Even at 100%, we enjoy ∼ 13% E2E latency reduction and ∼ 18% consensus latency reduction.

![](images/f465a5803746cfb749bfab4e283d91d4000c0a9236676160a2bd470924923dde.jpg)  
Figure A-4: Performance of Lemonshark with moderate amount of Type β transactions,(Cross-shard count = 4, Cross-shard Failure = 33%) while varying Cross-shard probability.

## E.4 Cost of Experiments

As illustrated in the appendix of Narhwal-Tusk [23], running these experiments on AWS can become very costly, extremely quickly.

## F Pipelining Dependent Client Transactions

Beyond the scope of our main insight in §5, we observe that if a client has a chain of transactions $t _ { 1 } , \ldots , t _ { l }$ such that every t<sub>i</sub> requires the outcome of the previous transaction $t _ { i - 1 }$ , a client will typically need to send $t _ { 1 }$ , wait for its finalized outcome when committed, before sending $t _ { 2 } ,$ , and so on. Therefore, the total latency incurred is at least the time required for l distinct leaders to be committed.

![](images/046b56102c30008da15032bf8fef0a8efc3c952ecfa2cf965d191246910005c6.jpg)  
Figure A-5: For illustration, we break the RBC of our block into two one/all-to-all broadcast instances $B C _ { 1 } , B C _ { 2 } ;$ ; akin to the 2-phase nature of Bracha’s reliable broadcast [17]. The client first sends in a transaction $t _ { 1 } . ~ ( 2 )$ After the first $B C _ { 1 }$ , the process provides a speculative outcome for $t _ { 1 }$ in the form of $t o _ { 1 }$ . (3) The client then sends in the next transaction $t _ { 2 }$ with the requirement that it only executes if the execution of $t _ { 1 }$ yields $t o _ { 1 }$ . (4,5,6) similar steps repeat for $t _ { 2 } , t _ { 3 }$

Since a RBC primitive may be decomposed into two phases [17] of one-to-all broadcast. Suppose the process receiving the transaction provides the (unfinalized and potentially unsafe) speculative TO for $t _ { 1 }$ in $b _ { 1 }$ for round $r _ { 1 }$ during the first phase. In that case, the client may send a tentative transaction $t _ { 2 } ^ { \prime }$ that executes conditionally on the speculated outcome of $t _ { 1 }$ being the one specified in $t _ { 2 } ^ { \prime } .$

Before the first phase of the next block b<sub>2</sub> $: t _ { 2 } ^ { \prime } \in b _ { 2 } , b _ { 2 } \in$ $H _ { b _ { 1 } }$ in round $r _ { 1 } + 1$ can be proposed, a similar operation is performed for $t _ { 3 } ^ { \prime } \in b _ { 3 }$ , and so forth.

Such pipelined behavior can potentially achieve much lower latencies for the entire chain of transactions $t _ { 1 } , \ldots , t _ { l } ;$ we illustrate this in Fig. A-5. It is important to note that due to our sorting algorithm in Definition $4 . 1 , \forall b : b _ { 1 } , b _ { 2 } \in H _ { b } , b _ { 2 }$ is always ordered after $b _ { 1 }$ in $H _ { b }$

Eventually, when the block is committed or has satisfied the conditions for early finality, the finalized outcome of $t _ { 1 }$ is communicated to the client, whereupon two cases may occur:

1. The finalized outcome matches the speculated outcome provided previously: In this case, the client simply continues, knowing that $t _ { 2 } ^ { \prime }$ has been submitted and will be executed in due time.

2. The finalized outcome does not match the previously speculated outcome: In this case, $t _ { 2 } ^ { \prime }$ will only execute if the speculative outcome of $t _ { 1 }$ aligns with the one included in $t _ { 2 } ^ { \prime } .$ . If not, $t _ { 2 } ^ { \prime }$ is aborted, as are any subsequent transactions that depend on its speculated outcome. The client then immediately submits a new transaction, $t _ { 2 } ^ { \prime \prime } ,$ based on the finalized outcome of $t _ { 1 }$ , thereby restarting the chain of transactions.

Because cascading failure is intrinsic to the transaction chain itself, the above conclusions can be reached independently by each process without requiring coordination. Even if an unexpected outcome occurs, the latency remains upperbounded by the rate of normal consensus progress via leader election. Thus, in the worst case, this pipelined behavior in curs no additional penalties.

![](images/0029159d35946ab9d40f1d2fb61f6478132764543826f1cee798d64069ce4e20.jpg)  
Figure A-6: Catching the next bus: (1) Our client sends a Type $\beta$ transaction to the process. (2) After the first $B C _ { 1 } ,$ , the process sends a speculative outcome. (3) The client uses this speculative outcome to send its 2nd causally related transaction. (4) At $r + 1$ we learn that our read will be stale, and the process informs the client (5) The client then re-sends the 2nd transaction in the immediate subsequent block, incurring a single block worth of delay compared to an entire consensus latency worth.

![](images/d79ec2d6325eb2ea23e753c19b6620bf91f30984aa12fa913aff1d6197628cc6.jpg)  
Figure A-7: Performance of Pipelined client transactions (L-shark + PT) when varying the number of crash-faults. Where 50% of transactions are Type $\beta / \gamma ,$ “Cross-shard $\mathrm { C o u n t } ^ { \prime \prime } = 4 $ , and ”Crossshard Failure $\% = 3 3 \%$ .

## F.1 Pipelining and Lemonshark

Lemonshark allows processes to determine whether transactions may have STO or whether they definitively cannot have STO. In such cases, the provided speculative TO may be known to be definitively inaccurate before commitment. This can be communicated to the client before finality, thereby allowing the client to resubmit its chain of transactions earlier; we illustrate this in Fig. A-6.

However, transactions that may execute based on some condition are analogous to Type γ transactions, in that the conditional execution of a transaction may affect other transactions. As such, all contingent transactions are added to the Delay List as well. They are removed when they are finalized or removed entirely when cascading failure occurs.

## F.2 Evaluation

We also evaluated how pipelined dependent transactions may perform by fixing a moderate amount of Type $\beta$ transactions (Cross-shard count = 4, Cross Shard Failure = 33%), and varying the number of failures. We also added a parameter “Speculation Failure” to denote the probability that the speculated outcome deviates from the finalized outcome if STO is not possible. In the best case, we saw an ∼ 80% improvement in latencies when there are no faults, but even in the worst case we still saw ∼ 11% lower E2E latencies. This is because of the phenomenon we describe in Fig. A-6.