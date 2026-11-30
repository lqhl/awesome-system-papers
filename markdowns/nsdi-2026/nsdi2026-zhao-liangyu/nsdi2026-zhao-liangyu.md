USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# ForestColl: Throughput-Optimal Collective Communications on Heterogeneous Network Fabrics

Liangyu Zhao, University of Washington; Saeed Maleki, Independent Researcher;   
Yuanhong Wang, Tsinghua University; Zezhou Wang, University of Washington; Ziyue Yang, Microsoft Research; Hossein Pourreza, Microsoft; Arvind Krishnamurthy, University of Washington

https://www.usenix.org/conference/nsdi26/presentation/zhao-liangyu

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# ForestColl: Throughput-Optimal Collective Communications on Heterogeneous Network Fabrics

Liangyu Zhao<sup>∗</sup> University of Washington

Zezhou Wang University of Washington

Saeed Maleki<sup>†</sup> Independent Researcher

Ziyue Yang Microsoft Research

Hossein Pourreza Microsoft

Yuanhong Wang<sup>‡</sup> Tsinghua University

Arvind Krishnamurthy University of Washington

## Abstract

As modern DNN models grow ever larger, collective communications between the accelerators (allreduce, etc.) emerge as a significant performance bottleneck. Designing efficient communication schedules is challenging, given today’s heterogeneous and diverse network fabrics. We present ForestColl, a tool that generates throughput-optimal schedules for any network topology. ForestColl constructs broadcast/aggregation spanning trees as the communication schedule, achieving theoretical optimality. Its schedule generation runs in polynomial time and is highly scalable. ForestColl supports any network fabric, including both switching fabrics and direct accelerator connections. We evaluated ForestColl on AMD MI250 and NVIDIA DGX A100 & H100 clusters. ForestColl shows significant improvements over the vendors’ own optimized communication libraries across various settings and in LLM training. ForestColl also outperforms other state-of-the-art schedule generation techniques with both more efficient generated schedules and substantially faster generation speed.

## 1 Introduction

Collective communications have become a cornerstone of distributed machine learning training [26, 65, 68]. As large language models (LLMs) scale to hundreds of billions of parameters [42, 48, 54, 70], their training demands immense volumes of collective communication traffic, creating a performance bottleneck [24,34,57,58,68,76,78,85]. Operational insights from AI hyperscalers (e.g., Meta [24], Alibaba [58], AWS [23]) highlight that LLM training traffic, characterized by bursty elephantflows capable of saturating NIC line rate, is predominantly throughput-bound. As a result, today’s ML hardware providers have focused on enhancing interaccelerator network speed [4, 5, 51–53].

A key observation is that today’s ML network topologies are becoming heterogeneous within individual networks and highly diverse across different hardware platforms. Because scaling high-speed networks homogeneously (i.e., uniformly across the fabric) is both technically challenging [6, 28, 29] and prohibitively costly [77, 78], hardware providers adopt heterogeneous networks, which typically consist of separate high-speed scale-up networks within multi-GPU boxes and lower-speed scale-out networks between boxes. Figure 1 shows the network topologies of NVIDIA DGX A100 [52] and AMD MI250 [4]. In both topologies, the intra-box network is an order of magnitude faster than the inter-box one— 300GB/s vs 25GB/s per GPU in DGX A100 and 350GB/s vs 16GB/s per GPU in MI250. Moreover, different hardware platforms feature highly diverse network designs. DGX A100 uses NVSwitch for inter-GPU traffic within a box, while MI250 relies on direct connections between GPUs. Although both platforms use InfiniBand for inter-box traffic, the IB switches can also be configured in various topologies, such as fat-tree [3] or rail networks [44, 77].

![](images/c94701bfd0dbb50e3dc4e4ad6a37ffa2bf754aada529a9038229836ace2740e7.jpg)  
(a) NVIDIA DGX A100

![](images/9caf9f4d6012550f15b3e9d2fe6d20e51888b05af64d1ca7803a8d49c888378b.jpg)  
(b) AMD MI250  
Figure 1: Network Topologies of NVIDIA DGX A100 and AMD MI250. The PCIe switches and IB NICs are omitted for simplicity.

Given the heterogeneity and diversity, traditional static collective algorithms (e.g., ring, recursive halving/doubling), assuming a simple homogeneous network, are ill-suited for today’s ML networks. The mismatch between the assumed homogeneity and the actual heterogeneity leads to network imbalance, congestion, and, ultimately, poor throughput. For instance, ring allreduce [26] assumes a flat network where each node sends data to the next node at equal bandwidth. When applied to multi-box DGX A100, however, ring allreduce is bottlenecked by the slower inter-box bandwidth and underuti lizes the faster intra-box bandwidth (see example in Figure 2). Further, existing static algorithms (e.g., ring, recursive halving/doubling, Bruck algorithm, BlueConnect) [16,59] assume that communicating with a single peer can saturate a node’s bandwidth. Yet, today’s ML networks often feature multiported nodes with connections to multiple GPUs/switches, which these static algorithms cannot fully exploit.

![](images/e72515ab653bf8104fa33fa42f729d6db4546eccf312106fb7eaef57cdee699c.jpg)  
Figure 2: Example of ring’s suboptimality. (a) and (b) show two broadcast paths from one of the GPUs in ring allgather and ForestColl, respectively. Note that in (a), ring’s path crosses IB switch twice, whereas the path in (b) crosses only once. In allgather, each GPU broadcasts a distinct shard of data to all other GPUs. When all GPUs broadcast simultaneously, ring allgather generates nearly twice the traffic across IB compared to (b), making it suboptimal due to IB’s much lower bandwidth compared to NVSwitch.

To address the heterogeneity and diversity of ML network topologies, recent works (e.g., SCCL [10], TACCL [66], TE-CCL [41], TACOS [80], BFB [82], Blink [71], MultiTree [30], TTO [36], SyCCL [11]) seek to dynamically generate a collective communication schedule tailored to a given topology. However, these schedule generation methods still face limitations. They either rely on NP-hard optimizations (SCCL, TACCL, TE-CCL, SyCCL), use suboptimal greedy algorithms (MultiTree, TACOS), support limited collective operations (Blink), or work only with specific topologies (TTO, BFB). Moreover, network switches pose challenges for all methods. Unlike direct GPU connections, switches support flexible traffic patterns that require specialized modeling in schedule generation. Existing methods either ignore switches (SCCL, TTO, BFB) or rely on suboptimal solutions (Blink, MultiTree, TACCL, TE-CCL, TACOS, SyCCL).

We argue that an ideal schedule generation method should achieve a triathlon: optimality to produce throughputefficient schedules, generality to support heterogeneous and diverse topologies, and scalability to handle large topologies. In this work, we present ForestColl, a triathlete method capable of generating collective communication schedules with theoretically optimal throughput for any heterogeneous topology in polynomial time. Our approach leverages span ning tree packing from graph theory for schedule generation. However, applying spanning tree packing directly is hindered by several key technical challenges, including deriving the throughput optimality, limiting the number of trees, and supporting traffic patterns of switches. ForestColl overcomes these challenges through algorithmic innovations, introducing the following key novelties:

(i) Optimality: To the best of our knowledge, ForestColl is the first work capable of deriving the optimal throughput of any topology (§4 & 5.2) and generating optimal schedules for reduce-scatter, allgather, and allreduce.

(ii) Generality: ForestColl introduces a novel transformation for switch topologies that supports their flexible traffic patterns while preserving optimal throughput (§5.3). ForestColl also leverages in-network multicast/aggregation capabilities when supported by switches (§5.6).

(iii) Scalability: Every part of ForestColl runs in polynomial time (Appendix F), scalable to large topologies (§6.5).

We evaluated ForestColl on AMD MI250 and NVIDIA DGX A100 platforms, as well as on a large-scale 128-GPU DGX H100 cluster. At 1GB data size, ForestColl achieves 16%∼61% higher throughput than state-of-the-art schedule generation methods on AMD and NVIDIA platforms, and 14%∼32% higher throughput than NCCL on the 128-GPU cluster. ForestColl also reduces iteration time in PyTorch FSDP training by 20% on 70B+ LLMs. In schedule generation, ForestColl is orders of magnitude faster than competing methods while maintaining throughput optimality.

## 2 Background & Related Work

Based on the generated schedules, current schedule generation methods can be categorized into step schedules (SCCL, TACCL, TE-CCL, TACOS, BFB, SyCCL) and tree-flow schedules (Blink, MultiTree, TTO). Step schedules specify the data exchanged between GPUs at each step, with the entire network progressing through steps in sync. Tree-flow schedules let data flow fluidly through a set of spanning trees, either broadcasting from or reducing to the roots. In this section, we examine the three goals of the triathlon and explain why existing methods fail to achieve all three simultaneously.

Scalability: Optimizing collective communication is computationally challenging. Unlike point-to-point traffic, where data dependencies can be enforced by flow conservation, col lective operations involve one-to-many multicast and manyto-one aggregation, rendering flow conservation inapplicable. Step schedules like SCCL, TACCL, TE-CCL, and SyCCL choose to track data dependencies in discrete chunks and formulate the scheduling problem as NP-hard SMT or MILP. As a result, they struggle with even modestly sized topologies (§6.5). In contrast, tree-flow schedules scale better as dependencies are naturally maintained through trees. However, existing methods fail to ensure optimality, as we discuss next.

Optimality: The performance of collective operations depends on two key metrics: throughput and latency. Latency, the fixed time cost incurred by send/recv hops, is critical for small data transfers. However, as data size grows, throughput becomes the dominant factor, as the bandwidth-bound transmission cost quickly outweighs the fixed latency. Step schedules are convenient for optimizing latency, as the number of steps directly corresponds to the number of hops. However, optimizing throughput with step schedules is challenging, requiring careful minimization of congestion across possibly heterogeneous links within each step while maintaining data dependencies across steps. Tree-flow schedules are better suited for throughput optimization, reducing the problem to minimizing congestion/overlap between trees. The remaining challenge lies in constructing optimal trees, where existing methods—such as Blink’s approximate tree packing and MultiTree’s greedy construction—are inherently suboptimal.

Generality: A general schedule generation should support topologies with (i) diverse graph structures, (ii) links with varying bandwidths,<sup>1</sup> and (iii) switches. While most existing works address (i), support for (ii, iii) remains limited. Heterogeneous links present a challenge for step schedules, as they require synchronized step execution across the entire network. Switches add further complexity as they do not produce/consume data, and many cannot multicast/aggregate, necessitating an operating model different from GPUs.

Related Work: Apart from the scalability consideration discussed earlier, none of the existing methods simultaneously achieves both optimality and generality. SCCL can achieve optimality for a given number of data chunks, but the optimal chunking is unknown, and it does not support switch topologies. TACCL, TE-CCL, and SyCCL rely on heuristic tuning (e.g., sketches in TACCL and SyCCL, the reward-based objec tive in TE-CCL) that does not guarantee optimality. Beyond scalability issues, they are tuned and evaluated on only limited scales and topology types, offering no guarantees for broader settings (§6.5). TACOS and MultiTree employ greedy approaches to assign traffic to links, which also do not ensure optimality. BFB and TTO provide optimality but only for specific types of non-switch topologies. Blink’s tree packing constructs all trees rooted at a single node, lacking support for allgather and reduce-scatter. The single root becomes a bottleneck in allreduce, as Blink performs allreduce via reduce+broadcast. Its solution for multi-box switch settings is ad hoc and unrelated to its tree packing. Table 2 in the appendix summarizes the comparison of related work.

Other efforts to accelerate ML training communications, such as network infra optimizations, hybrid parallelism, and comp-comm overlap, are orthogonal and complementary to ForestColl. In particular, ForestColl’s communication acceleration reduces the need for compute and memory trade-offs to hide communication costs in hybrid parallelism and compcomm overlap. Detailed discussion is in Appendix B.

## 3 Overview of ForestColl

We now introduce ForestColl. To ensure throughput optimality for throughput-bound LLM training [23, 24, 38, 58], ForestColl adopts tree-flow schedules. Unlike prior tree-flow methods, ForestColl leverages spanning tree packing to construct a “forest” of spanning trees—an equal number of trees rooted at each node—that achieves the triathlon for multi-root collectives. To accomplish this, ForestColl introduces several key techniques, including a method to compute the optimal throughput of any given topology and a topology transformation to support throughput optimality in switch networks.

![](images/16bdabc833c6549d8bfccf67c6f2fa917cddd355a2af8533bb3c42b876744c49.jpg)  
(a) Direct Tree Construction

![](images/585e250c55adaafaeb77e378c5698075beb8dac3eedf4c94ba7c67d697075f13.jpg)  
(b) Desired “Tree” Construction  
Figure 3: Example of spanning tree construction on a switch topology. (a) shows a spanning tree constructed directly on the input switch topology, resulting in two issues: (1) the construction assumes switches are capable of in-network multicast/aggregation, which is not always supported; (2) the tree unnecessarily spans the bottom NVSwitch, which does not consume data. (b) shows the desired “tree” construction, as provided by ForestColl, which is a spanning tree among GPU nodes only. Switches are not part of the tree but serve only to provide connections between the GPUs.

Spanning Tree Packing is a well-studied topic in graph theory that focuses on determining the maximum number of spanning trees that can be constructed in a graph given edge capacities [7,8,21,64,69]. In ForestColl’s tree-flow schedules, each tree occupies and utilizes an equal share of bandwidth, making spanning tree packing useful for constructing trees that make optimal use of the available link bandwidths. While efficient and optimal tree-packing algorithms have been proposed in graph theory, they are not directly applicable to our schedule generation, leaving several challenges.

Technical Challenges: Traditional spanning tree packing defines link capacity as the number of trees a link can support. As a result, directly using link bandwidth as capacity in our case would require constructing hundreds or even thousands of trees, as bandwidth values are typically large. This presents a scalability challenge: How to achieve throughput optimality with a small number of trees? To overcome this challenge, we choose to first determine the optimal bandwidth each tree occupies and scale link capacities accordingly before applying tree packing. This, however, raises a broader, previously unsolved optimality challenge: How can the optimal collective communication throughput ofa topology be determined? Finally, as shown in Figure 3, the traffic patterns of network switches render the desired schedule no longer properly defined by spanning trees, raising a generality challenge: How to apply spanning tree packing while supporting the unique traffic patterns of switches?

Overview: ForestColl effectively solves the challenges. We studied the throughput optimality of a topology and found that it is determined by the throughput bottleneck cut—the network cut with the highest ratio of minimal required traffic to available bandwidth (§4). In ForestColl, we combine binary search and network flow to compute this optimality, determining the optimal number of trees and the bandwidth each tree occupies (§5.2). Once edge capacities are scaled accordingly, the tree packing algorithm can be applied to construct the trees (§5.4). For switches, we devised a way to transform a switch topology into a switch-free logical topology before applying tree packing (§5.3). Unlike TACCL and TACOS, which remove switches and connect nodes in preset patterns that overlook the performance impact of losing switches’ all-to-all connectivity, ForestColl’s transformation ensures no compromise in performance. Together, ForestColl achieves the triathlon of ideal schedule generation.

(a)  
![](images/494dbf4093db48e59208d3d4c9f8ab4a28965799cba823f67eb0919ffd1c11ad.jpg)  
Figure 4: Relationships between collective operations. Reduce and reducescatter can be constructed by reversing the communications of broadcast and allgather [12]. Reduce and broadcast are single-root versions of reducescatter and allgather. Finally, allreduce can be performed via reduce-scatter plus allgather or reduce plus broadcast. While this paper focuses on allgather, the method applies to other operations.

Limitations: ForestColl does not solve all problems in collective communication. First, efficient communication requires not only effective scheduling but also optimized imple mentations for different hardware. ForestColl derives optimal schedules to guide such implementations. Second, ForestColl prioritizes throughput over latency. Latency is better optimized at the implementation level $( \mathrm { e . g . }$ ., through low-latency protocols and CUDA kernels), and low-latency scheduling has been extensively studied in step schedules. Third, Forest-Coll is designed as an offline schedule generator that runs once per topology, rather than real-time online scheduling in subseconds. The generation time is trivial when amortized over cluster setup and model training. Finally, ForestColl does not exploit topology symmetry to speedup scheduling. While it can generate symmetric schedules, preserving both symmetry and optimality does not yield performance benefits. Since the current algorithm has no scalability issues, leveraging topology symmetry is left for future work.

## 4 Throughput Optimality for Collectives

Collective operations can be classified into aggregation only (e.g., reduce, reduce-scatter), broadcast only (e.g., broadcast, allgather), and aggregation plus broadcast (e.g., allreduce). Aggregation requires in-trees, with edge directions flowing from leaves to the root, while broadcast requires out-trees, where edges flow from the root to leaves. In terms of roots, collective operations can also be categorized as single-root (e.g., reduce, broadcast) or multi-root (e.g., reduce-scatter, allgather, allreduce). Figure 4 shows the relationships between operations. While we explain ForestColl in the context of allgather, it can be easily applied to other operations (§5.7).

![](images/d3912ee5c9da602d19e8f5dd6e984fbc44399695da852461a707dbfd3a808ef4.jpg)

![](images/1c779762ee949f6cfa410e156350ead95824d8035e57a8bf7620a8ebdf1cb8be.jpg)  
Figure 5: Example of Spanning Out-Tree. (a) shows a 2-box 8-computenode switch topology along with the throughput bottleneck cut. The intra-box connections (thick lines) have 10x the bandwidth of inter-box ones (thin lines). (b) shows one example of ForestColl’s spanning out-trees rooted at $^ { c _ { 1 , 1 } }$

Knowing the throughput optimality of a given network is crucial for optimizing schedules. Previous work often defines optimality as $\frac { M ( \bar { N } - 1 ) } { N } \cdot \beta \ [ 1 0 , 1 2 , 8 2 ]$ , where $\textstyle { \frac { M ( N - 1 ) } { N } }$ is the amount of data each node must receive in allgather, and $\beta$ is the time cost per unit of data. However, this definition only holds when the bottleneck is each individual node’s bandwidth. In ML hardware, the bottleneck is often the scale-out network, e.g., the IB bandwidth of a multi-GPU box. In this section, we introduce the concept of throughput bottleneck cut, which determines the throughput optimality of allgather.

We model a network topology as a directed graph G, where edge capacities signify link bandwidths, and the vertex set V consists of compute nodes $V _ { c } \left( { \bf e . g . , G P U s } \right)$ ) and switch nodes $V _ { s } .$ Figure 5(a) shows an example. In allgather, each compute node needs to broadcast an equal shard of data to all other compute nodes. We denote the total amount of data M, the number of compute nodes $| V _ { c } | = N$ , and thus shard size $\textstyle { \frac { M } { N } }$

In Figure 5(a), consider the network cut $S ^ { * }$ , which contains all nodes in the top box: compute nodes $c _ { 1 , 1 } , c _ { 1 , 2 } , c _ { 1 , 3 } , c _ { 1 , 4 }$ and switch node $w _ { 1 }$ . To finish an allgather, each compute node within $S ^ { * }$ must send at least one copy of its shard across the cut to the bottom box; otherwise, $c _ { 2 , 1 } , c _ { 2 , 2 } , c _ { 2 , 3 } , c _ { 2 , 4 }$ will fail to receive some shards. Therefore, at least $4 { \cdot } \frac { M } { N }$ amount of data has to exit cut $S ^ { * }$ . Note that the total bandwidth exiting $S ^ { * }$ is $4 b ,$ counting all four links connecting $c _ { 1 , * }$ to the inter-box switch w . Thus, a lower bound for the allgather communication time in this topology is 4· $\frac { M } { N } / ( 4 b ) = \frac { M } { 8 b }$

The lower bound can be generalized to any topology $G .$ Given an arbitrary network cut $S \subset V$ in G, if there is any compute node not in $S \left( \mathrm { i . e . , } S \mathbb { Z } V _ { c } \right)$ , then at least $\frac { M } { N } | S \cap V _ { c } |$ amount of data has to exit S. Let $B ^ { + } ( S )$ denote the exiting bandwidth of S, i.e., the sum of bandwidths of links going from S to V−S, then $\frac { M } { N } \cdot \frac { | S \cap V _ { c } | } { B ^ { + } ( S ) }$ is a lower bound for allgather communication time $T _ { \mathrm { c o m m } }$ in topology G. Consider all such cuts in $G ,$ then $T _ { \mathrm { c o m m } }$ satisfies

$$
T _ { \mathrm { c o m m } } \geq \frac { M } { N } \operatorname* { m a x } _ { S \subset V , S \not \geq V _ { c } } \frac { | S \cap V _ { c } | } { B ^ { + } ( S ) } .\tag{⋆}
$$

We call any cut S that maximizes $\frac { | S \cap V _ { c } | } { B ^ { + } ( S ) }$ , the ratio of compute nodes within the cut to the exiting bandwidth, as the throughput bottleneck $c u t ^ { 2 }$ . In this work, we present ForestColl, which can achieve the RHS of $( { \star } )$ . Since (⋆) is a lower bound of allgather time, ForestColl achieves throughput optimality.

## 5 Algorithm Design

ForestColl’s algorithm solves the following problem:

ForestColl Problem Definition   
Input: A topology<sup>3</sup> modeled as a directed graph G with   
integer link bandwidths and a vertex set V consisting of   
compute nodes $V _ { c }$ and switch nodes $V _ { s }$   
Output: A set of spanning out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ over   
compute nodes, where each tree occupies an equal amount   
of bandwidth and collectively, they achieve optimality (⋆).

The set of spanning out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ consists of k trees rooted at each compute node u, with k determined algorithmically. Correspondingly, a $1 / k$ shard of data is broadcast along each out-tree simultaneously. Note that the out-trees are spanning trees of compute nodes only, as explained in Figure 3. Figure 5(b) shows an example of the out-tree with allocated bandwidth b.

This section introduces the high-level intuitions and steps of ForestColl’s algorithms. We provide detailed mathematical analysis in Appendix E and proofs in Appendix H. $\mathsf { A p - }$ pendix A includes a summary of notations used in this paper.

## 5.1 Algorithm Overview

ForestColl starts with a binary search to compute the optimality (⋆) established by throughput bottleneck cut. Iterating through all cuts to find the bottleneck cut is intractable due to the exponential number of possible cuts. Instead, we design an auxiliary network on which we can compute maxflow to determine if a given value is $\geq \mathrm { o r } <$ than optimality, thus enabling a binary search. Knowing the optimality is crucial for deciding the number of trees per compute node $( \mathrm { i } . \mathrm { e } . , k )$ and the bandwidth per tree to achieve optimality.

In a switch-free topology, after knowing the bandwidth per tree and the number of trees, we directly apply spanning tree packing [7, 8, 21, 64, 69] to construct the optimal set of out-trees. In a switch topology, however, we retrofit the edge splitting technique [7, 22, 31] to eliminate switch nodes before constructing spanning trees. We replace each switch node with direct logical links between its neighboring nodes, creating a switch-free logical topology where spanning tree packing can be applied. A post-processing step can further enable in-network switch multicast/aggregation.

## 5.2 Optimality Binary Search

We present ForestColl’s binary search to compute the throughput optimality (⋆). Let the total bandwidth of the out-trees rooted at each compute node be x. As each node simultaneously broadcasts a shard of data, the communication time $T _ { \mathrm { c o m m } } = { \frac { M } { N } } \cdot { \frac { 1 } { x } }$ . Therefore, to minimize $T _ { \mathrm { c o m m } }$ , we need to maximize x. The goal of the binary search is to find the maximum x such that there exists a set ofspanning out-trees broadcasting x amount offlowfrom each compute node. We denote the maximum such x as $x ^ { * }$ . Before describing the binary search for computing $x ^ { * } ,$ , we first show that $\textstyle { \frac { 1 } { x ^ { * } } }$ is precisely the ratio of compute nodes to exiting bandwidth at the throughput bottleneck cut, i.e., $\begin{array} { r } { \frac { 1 } { x ^ { * } } = \operatorname* { m a x } _ { S \subset V , S \not \geq V _ { c } } \frac { | S \cap V _ { c } | } { B ^ { + } ( S ) } } \end{array}$ in optimality (⋆).

![](images/94bda8f2b020368afb0ace6aa89571bade4f70e9476961e1d06a27bd3f071fec.jpg)  
Figure 6: The auxiliary network for optimality binary search. (a) shows two cuts: $S ^ { * } , S ^ { \prime } ,$ , along with their exiting bandwidths. Note that $S ^ { \prime }$ is $V - c _ { 2 , 1 }$ instead of $\left\{ c _ { 2 , 1 } \right\}$ . (b) shows the auxiliary network that there exists a set of spanning out-trees broadcasting x amount of flow from each compute node if and only if the maxflow from s to every compute node is Nx.

Since each compute node broadcasts x amount of flow to every other compute node, the exiting flow of any cut S is at least $| S \cap V _ { c } | x$ if there is a compute node outside of S. Figure 6(a) shows two such cuts: $S ^ { * }$ and $S ^ { \prime } . \ S ^ { * }$ includes four compute nodes, resulting in an exiting flow of $4 x . \ S ^ { \prime }$ includes all compute and switch nodes except $^ { c _ { 2 , 1 } }$ , with an exiting flow of $7 x$ to $c _ { 2 , 1 }$ . Suppose $x = b$ (the inter-box link bandwidth). For cut $S ^ { \prime }$ , the exiting bandwidth $B ^ { + } ( S ^ { \prime } )$ is 11b, more than sufficient for the exiting flow 7b. However, for cut $S ^ { * }$ , the exiting bandwidth $B ^ { + } ( S ^ { * } )$ is exactly 4b, equal to the required amount of exiting flow. Thus, we are bottlenecked by $S ^ { * } \colon \mathrm { i f } \ x > b ,$ cut $S ^ { * }$ cannot sustain the cumulative exiting flow from $c _ { 1 , * } \ t _ { 0 } \ c _ { 2 , * }$ anymore. Consequently, $x ^ { * } = b$ bounds the maximum flow each compute node can simultaneously broadcast. In an arbitrary topology, as we increase x, we will always be bottlenecked by a cut like $S ^ { * }$ . This cut is exactly the throughput bottleneck cut in optimality (⋆), where $\begin{array} { r } { \frac { 1 } { x ^ { * } } = } \end{array}$ $\frac { | S ^ { * } \cap V _ { c } | } { B ^ { + } ( S ^ { * } ) } = \operatorname* { m a x } _ { S \subset V , S \not \geq V _ { c } } \frac { | S \cap V _ { c } | } { B ^ { + } ( S ) }$ . Therefore, $x ^ { * }$ is the maximum x that does not overwhelm any cut in the topology.

Detect Overwhelmed Cut: To conduct a binary search for $x ^ { * }$ , given a value of x, we determine if $x { \le } x ^ { * } \ { \mathrm { o r } } > x ^ { * }$ by detecting if x overwhelms any cut in the topology. This presents a challenging problem because (i) both the amount of exiting flow and the bandwidth of the cut need to be considered, $\mathrm { e . g . }$ $S ^ { \prime } { } _ { \mathrm { : } }$ bandwidth is not saturated when $x = b$ despite having a larger exiting flow than S<sup>∗</sup>; (ii) testing every possible cut is intractable due to the exponential number of cuts.

Algorithm 1: Optimality Binary Search   
Input: A directed graph $G = ( V _ { s } \cup V _ { c } , E )$   
Output: $\begin{array} { r } { \frac { 1 } { x ^ { * } } = \operatorname* { m a x } _ { S \subset V , S \not \mathbb { Z } V _ { c } } \frac { | S \cap V _ { c } | } { B ^ { + } ( S ) } } \end{array}$   
begin   
$\begin{array} { r } { l \gets \frac { N - 1 } { \operatorname* { m i n } _ { \nu \in V _ { c } } B ^ { - } ( \nu ) } } \end{array}$ // a lower bound $o f { \frac { 1 } { x ^ { * } } }$   
$r  N - 1$ $/ /$ an upper bound $o f { \frac { 1 } { x ^ { * } } }$   
while $r - l \geq 1 /$ min<sub>v∈V</sub> B<sup>−</sup>(v)<sup>2</sup> do   
$\textstyle { \frac { 1 } { x } } \gets ( l + r ) / 2$   
Add node s to G.   
foreach compute node $c \in V _ { c }$ do   
Add an edge from s to c with capacity x.   
if the maxflow from s to each $c \in V _ { c }$ is Nx then   
$\textstyle r \gets { \frac { 1 } { x } }$ // case $\textstyle { \frac { 1 } { x } } \geq { \frac { 1 } { x ^ { * } } }$   
else   
$l \gets \frac { 1 } { x }$ $/ /$ case $\textstyle { \frac { 1 } { x } } < { \frac { 1 } { x ^ { * } } }$   
Find the unique fractional number $\frac { p } { q } \in [ l , r ]$ such that   
denominator $q \leq \mathrm { m i n } _ { \nu \in V _ { c } } B ^ { - } ( \nu )$   
return ${ \begin{array} { l } { { \frac { p } { q } } \ \mathbf { a s } \ { \frac { 1 } { x ^ { * } } } } \end{array} }$

Auxiliary Network: To address the above issues, we construct an auxiliary network as in Figure 6(b). We add a source node s and connect s to every compute node with capacity x. Suppose we want to check if $S ^ { * }$ is overwhelmed. We pick an arbitrary compute node outside of $S ^ { * }$ , say $^ { c _ { 2 , 2 } }$ , and calculate the maxflow from s to $^ { c _ { 2 , 2 } }$ . If no cut is overwhelmed, then $^ { c _ { 2 , 2 } }$ should get all the flow that s can emit, which equals 8x. However, if we set $x > b ,$ , while the 4x amount of flow from s to $^ { c _ { 2 , * } }$ <sub>∗</sub> (compute nodes outside of $S ^ { * } )$ can directly bypass $B ^ { + } ( S ^ { * } )$ , the 4x amount of flow from s to $^ { c _ { 1 , : } }$ <sub>∗</sub> (compute nodes within $S ^ { * } )$ must pass through $B ^ { + } ( S ^ { * } )$ to reach $^ { c _ { 2 , 2 } , }$ , capped at 4b. Thus, if $x > b$ , then the maxflow from s to $^ { c _ { 2 , 2 } }$ is capped at $4 x + 4 b .$ , which is less than $8 x ,$ signaling a cut being overwhelmed. The maxflow to $^ { c _ { 2 , 2 } }$ checks all cuts that do not contain $^ { c _ { 2 , 2 } }$ . To check all the exponential number of cuts in the network, we only need to compute a maxflow from s to every compute node $c .$ If the maxflow from s to any c is $< N x ,$ then some cut between s and c is overwhelmed, indicating $x > x ^ { * } ;$ ; otherwise, $x \leq x ^ { * }$ for the binary search.

Binary Search: Algorithm 1 shows ForestColl’s search for $\textstyle { \frac { 1 } { x ^ { * } } }$ . We iteratively narrow l and r by adjusting the edge capacities from s and recomputing the maxflows to determine if the midpoint $( l + r ) / 2$ is $\geq \mathrm { o r } <$ than $\textstyle { \frac { 1 } { x ^ { * } } }$ . Thus, we can shrink the range $[ l , r ]$ small enough for us to determine $\textstyle { \frac { 1 } { x ^ { * } } }$ exactly by finding the unique fractional number $\frac { p } { q }$ within $[ l , r ]$ with denominator $q \leq \mathrm { m i n } _ { \nu \in V _ { c } } B ^ { - } ( \nu )$ (details in Appendix E.1).

Determine k: As previously mentioned, knowing the optimality $x ^ { * }$ helps us decide the number of trees rooted at each compute node $( \mathrm { i } . \mathrm { e } . , k )$ and the bandwidth allocated per tree. In the spanning tree packing and edge splitting algorithms that ForestColl will apply later, each unit of edge capacity is interpreted as the allocation of one tree instead of one unit of bandwidth. Suppose y is the bandwidth of each tree. Then, we need to adjust the edge capacities by dividing the bandwidth of each edge $b _ { e }$ by $y ,$ so that the new capacity $b _ { e } / y$ is the number of trees edge e can sustain. This leads to two requirements for $y \colon \left( \mathrm { i } \right) k = x ^ { \ast } / y$ must be an integer, and (ii) $b _ { e } / y$ must be an integer for all edge bandwidth $b _ { e }$ . In Algorithm 1, we have computed $\begin{array} { r } { \frac { 1 } { x ^ { * } } = \frac { p } { q } . } \end{array}$ Thus, by setting $y = \operatorname* { g c d } ( q , \{ b _ { e } \} _ { e \in E } ) / p .$ we ensure that both requirements are satisfied, and $k ,$ the number of trees rooted at each compute node, is simply $x ^ { * } / y$ For example, the optimality of Figure 5(a) is $\textstyle { \frac { 1 } { x ^ { * } } } = { \frac { 4 } { 4 b } } = { \frac { 1 } { b } }$ bottlenecked by $S ^ { * }$ . We have $y = \operatorname* { g c d } \{ b , b , 1 0 b \} = b ,$ , so the bandwidths of edges are scaled from $\{ b , 1 0 b \}$ to {1,10}, and $k = 1$ . Figure 7(a) shows the resulting topology.

The optimality binary search is necessary, as subsequent steps rely on prior knowledge of the optimal k to ensure optimality. A detailed mathematical analysis of the binary search and the derivation of k is included in Appendix E.1.

## 5.3 Switch Node Removal

We introduce ForestColl’s process to iteratively replace all switch nodes with direct logical links between their neighboring nodes. This allows us to subsequently apply the spanning tree packing algorithm on the resulting switch-free logical topology. The process ensures two key outcomes: (i) Equivalence: The spanning trees generated in the logical topology can be mapped back to the original without violating capacity constraints; (ii) Optimality: The logical topology retains the same optimal throughput (⋆). Thus, mapping the optimal trees generated on the logical topology back to the original yields the optimal trees for the switch topology. Although TACCL [66] and TACOS [80] also proposed transforming a switch topology into a switch-free logical one, they replace each switch with fixed, preset connection patterns that guarantee only (i) but not (ii), leading to performance loss.

Edge Splitting: Originally a graph theory technique for proving connectivity properties [7, 22, 31], we adapt edge splitting to handle switch topologies in the context of collective communications. Starting with the scaled topology as in Figure $\mathrm { 7 ( a ) }$ , for each switch node w, we pair one capacity of an egress link $\scriptstyle ( w , t )$ with one capacity of an ingress link $( u , w )$ and replace them with one capacity of a direct link $\scriptstyle ( u , t )$ that bypasses the switch node w. Figure 7(b) shows two such examples. In both the red and blue examples, we replace the dashed ingress and egress capacities of switch node $w _ { 0 }$ with a direct unit of capacity bypassing $w _ { 0 }$ . By continuously doing so, we can eliminate all capacities to/from the switch node w , which is guaranteed by the assumption of equal ingress and egress bandwidth. Once isolated, w<sub>0</sub> can be safely removed from the topology. Note that $u , t$ do not have to be compute nodes; they can also be other switch nodes that have not yet been removed. By applying this process to each switch node, we derive a switch-free topology, as shown in Figure 7(d). The resulting logical topology guarantees equivalence to the original, since we only allocate the capacities ofswitches to logical connections between compute nodes.

Choose Ingress Link: Given an egress capacity, there are often multiple ingress links that we can pair and replace.

(d)  
![](images/d66641bdeb5b742a6720bee267309d02421827aacff71e8c05837bfb4eede5f4.jpg)

![](images/aa81c72ec3a7bf6c261302581fe96c14911a154c1d06281d23a8b4bb2c292a2f.jpg)

![](images/eccfef3fea81b4295fd1c515fdb42af8095ca5ef5b7f56d2fefbf799eca85734.jpg)

![](images/eef94e6a6b2cce2a6023f5b827803c84d38a4247770aa3fe52652111c23c6532.jpg)  
Figure 7: Figures explaining the switch node removal process. (a) is the starting topology after optimality binary search scales edge capacities from {b, 10b} to {1,10}. (b) contains examples of replacing the ingress and egress capacities of a switch node with a direct capacity bypassing the switch. (c) shows an example of the auxiliary network ForestColl uses to compute the γ in Algorithm 2. The ∞ edges are a maxflow trick to ensure {u,t, s} and {w, c} are on opposite sides of the min cut, as we only want to consider cuts that cut through both (u, w), (w,t). (d) is the final resulting switch-free logical topology.

However, arbitrarily choosing an ingress link may lead to performance sacrifice. In the two examples of Figure 7(b), the exiting capacity of $S ^ { * }$ remains unchanged in the red $\mathbf { e x - }$ ample but decreases from 4 to 3 in the blue example. This corresponds to decreasing the exiting bandwidth $B ^ { + } ( S ^ { * } )$ from 4b to 3b in the original topology. Since $S ^ { * }$ is a throughput bottleneck cut, any decrease in its bandwidth $B ^ { + } ( S ^ { * } )$ further bottlenecks the overall performance. Therefore, when replacing capacities, we must ensure that we do not create a bottleneck cut worse than the existing ones. For an already bottlenecked cut, any decrease in exiting bandwidth is unacceptable. For a non-bottleneck cut, we can only reduce its exiting bandwidth to the point where its ratio of compute nodes to exiting bandwidth just becomes a bottleneck.

From the two examples in Figure 7(b), we observe that replacing capacities decreases the exiting capacities of cuts that cut through both the ingress and egress links. Consider replacing a certain capacity of (u, w), (w,t) with (u,t). If we compute among all cuts that cut through both $( u , w ) , ( w , t )$ , the minimum decrease γ in exiting capacity that would turn any cut into a bottleneck, then by replacing at most this amount of capacity, we are safe from creating a worse bottleneck cut. Figure 7(c) shows the auxiliary network we use to compute γ. Similar to the optimality binary search, we compute maxflow with respect to each compute node and take the minimum. We leave the details to compute γ in Theorem 6 in Appendix E.2.

Algorithm 2 shows the pseudocode of the switch node removal process. For each switch node w and each egress edge $f = \left( \boldsymbol { w } , t \right)$ , we pair it with each ingress edge $e { = } \left( u , w \right)$ and calculate $\gamma ,$ the maximum capacity we can safely replace $e , f$ by $\scriptstyle ( u , t )$ . The process iteratively removes switch edges and nodes. Once all switch nodes are removed, we obtain a switch free logical topology H that is equivalent to the original G and has the same optimal throughput (⋆). Appendix E.2 provides more details of the algorithm.

## 5.4 Spanning Tree Construction

Given the switch-free logical topology like Figure 7(d), ForestColl applies the spanning out-tree packing algorithm [8,

Algorithm 2: Switch Node Removal   
Input: A directed graph $G = ( V _ { s } \cup V _ { c } , E )$ and k.   
Output: A directed graph $H \overset { \cdot } { = } \left( V _ { c } , E ^ { \prime } \right)$   
begin   
foreach switch node $w \in V _ { s }$ do   
foreach egress edge $f = ( w , t ) \in E$ do   
foreach ingress edge $e = ( u , w ) \in E$ do   
Compute γ, the maximum capacity we can safely   
replace f, e by (u,t), as in Theorem 6.   
if $\cdot \gamma = 0$ then continue   
Decrease f’s and e’s capacity by γ. Remove e if its   
capacity reaches 0.   
Increase the capacity of (u,t) by γ. Add the edge if   
(u,t) ∈/ E.   
if f’s capacity reaches 0 then break   
// Edge f should have 0 capacity at this point.   
Remove edge f from G.   
// Node w should be isolated at this point.   
Remove node w from G.   
return the resulting G as H

64]. Our earlier efforts have ensured that in the logical topology, there exist k spanning out-trees rooted at each node, with respect to the scaled link capacities. With all switch nodes removed, the out-trees simply span all nodes in the topology. Because k can potentially be large, constructing spanning trees one by one may be intractable and not within polynomial time. It turns out that these k out-trees are often not distinct. For example, we may have a batch of $\frac { k } { 2 }$ identical out-trees and another batch of $\frac { k } { 2 }$ identical out-trees rooted at the same node. In the algorithm, we construct the out-trees in batches, or rather, trees with capacities. For each node v, the algorithm starts by initializing a k-capacity out-tree containing only a root node {v}. Then, it iteratively adds edges to each tree, expanding the tree until it spans all nodes in the graph. When adding an edge to an out-tree, the algorithm calculates the maximum capacity $\mu$ of the edge that can be added to the out-tree while maintaining the feasibility of constructing the remaining trees. If $\mu$ is less than the tree’s capacity m, the algorithm splits the tree into two: one with capacity $m - \mu$ and another with capacity $\mu ,$ adding the edge to

![](images/eaad50d719a8fe60ea594b84901c38e4f8bbc933957abb4b7fc23ad9a2a775f0.jpg)  
(a)

![](images/a293280141918709ebeb9cf467092aad3b87ad4a8ff3f8b88e4a2c831f596846.jpg)  
(b)

![](images/d4424224785567294e09ebd60c2e3d3f523855dd10c0cd833788704fb6633680.jpg)  
(c)  
Figure 8: The constructed spanning out-tree. (a) shows one example of the spanning out-trees generated by applying the spanning tree packing algorithm to Figure 7(d). (b) shows the corresponding tree after mapping (a) back to the original topology. (c) shows the post-processed tree utilizing the in-network multicast/aggregation capabilities of switches w<sub>1</sub>, w<sub>2</sub>.

Table 1: Fixed-k algorithmic bandwidth for the 2-box AMD MI250 topology. Although the optimal throughput is achieved at k = 83, small values of k can already achieve performance close to optimal.
<table><tr><td rowspan=1 colspan=1>Fixed-k</td><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>2</td><td rowspan=1 colspan=1>3</td><td rowspan=1 colspan=1>4</td><td rowspan=1 colspan=1>5</td><td rowspan=1 colspan=1>…</td><td rowspan=1 colspan=1>83*</td></tr><tr><td rowspan=1 colspan=1>Algbw (GB/s)</td><td rowspan=1 colspan=1>320</td><td rowspan=1 colspan=1>341</td><td rowspan=1 colspan=1>343</td><td rowspan=1 colspan=1>341</td><td rowspan=1 colspan=1>348</td><td rowspan=1 colspan=1>…</td><td rowspan=1 colspan=1>354</td></tr></table>

the latter. Appendix E.3 describes the details of the algorithm.

Figure 8(a) shows one example of the spanning out-trees constructed by applying the algorithm to Figure 7(d). Thanks to the equivalence guarantee of the logical topology, we can map the out-tree back to the original topology, resulting in the tree shown in Figure 8(b).

## 5.5 Fixed-k Schedule Generation

In §5.2, the optimality binary search automatically determines k (the number of trees rooted at each compute node) and y (the bandwidth utilized by each tree) to achieve theoretically throughput-optimal allgather. However, the k required by optimality can sometimes be a large number. Although the time complexity of ForestColl does not depend on k, a large k may complicate the implementation of the schedule. To address this, ForestColl provides an option to generate the highest-throughput schedule given any fixed k. The method uses a binary search, similar to §5.2, to determine the optimality for the fixed k, followed by the usual switch node removal and spanning tree construction to create the out-trees. Appendix E.4 provides further details on the algorithm.

Fixed-k schedule generation can significantly simplify the schedule when the optimal k is large. A small k—much smaller than what is required for exact optimality—can still achieve performance very close to the optimal. Table 1 shows an example. In practice, if the optimality binary search gives a too large k, we opt to scan k values within a much smaller range (< 10) and pick the best k for schedule construction.

## 5.6 In-Network Multicast & Aggregation

On the constructed trees, ForestColl applies a post-processing step to utilize the in-network multicast/aggregation of some switches. Counterintuitively, in-network multicast/aggregation does not affect allgather/reduce-scatter optimality, as their optimality is determined by the throughput bottleneck cut in §4, which is unaffected by the switches’ capabilities. The intuition is that, in allgather, while in-network multicast can save GPUs from repeatedly sending the same data, each GPU still must receive N−1 distinct data shards, making ingress bandwidth the true bottleneck. Nonetheless, in-network multicast/aggregation is effective for offloading work from GPUs to switches and for reducing overall network traffic.

For each constructed tree, we traverse it from the root, removing traffic that becomes redundant due to in-network multicast of switches. Figure 8 gives an example. In Figure 8(b), starting from the root, when we reach a node (c<sub>2,1</sub>) sending data to a switch (w<sub>2</sub>) capable of in-network multicast, we check if other nodes in the tree also send data to the same switch $( c _ { 2 , 2 } , c _ { 2 , 3 } \to w _ { 2 } )$ ). As the data being sent is the same throughout the tree, such traffic can be deleted, resulting in the tree in Figure 8(c). The same approach also applies to reduce-scatter using in-network aggregation, with everything in the reversed direction. ForestColl is, thus, fully compatible with switches w/ or w/o in-network multicast/aggregation, maximizing performance in all cases.

## 5.7 Other Collective Operations

While introduced in the context of allgather, ForestColl can be easily adapted for other collectives. For reduce-scatter, we reverse the allgather out-trees to create in-trees for aggregation. For allreduce, the in-trees and out-trees can be combined to first aggregate to the roots and then broadcast. However, simply combining reduce-scatter and allgather trees does not guarantee allreduce optimality, since (i) allreduce allows each root to reduce/broadcast variable amounts of data, and (ii) congestion between in-trees and out-trees can be further optimized. To compute allreduce optimality, a linear program is detailed in Appendix G. Nevertheless, in practice, directly combining reduce-scatter and allgather trees has been sufficient to achieve optimality in all topologies we have evaluated, and we hypothesize that this holds for any topology with equal bandwidth per compute node. For non-uniform allgather/reduce-scatter, where compute nodes broadcast/reduce varying amounts of data, the link capacities from source node s to compute nodes in the auxiliary networks can be adjusted to accommodate such variations.

## 6 Evaluation

We present a comprehensive evaluation of ForestColl. §6.1 describes our implementations of ForestColl’s schedules. §6.2 compares the performance of various schedules on both AMD and NVIDIA hardware. §6.3 evaluates ForestColl against NCCL [50] on a large-scale GPU cluster. §6.4 presents results from LLM training with PyTorch FSDP. Finally, §6.5 compares methods for large-scale schedule generation.

## 6.1 Schedule Implementation

We adopted two implementations: (i) expressing the schedules in XMLs to be executed by the MSCCL runtime, and (ii)

using the MSCCL++ library to implement the trees in customized CUDA kernels. MSCCL [47] is built on top of NCCL, sharing the same communication primitives. It is widely used by schedule generation methods, integrates seamlessly with PyTorch, but suffers from scalability limitations. We use it to compare schedule performance, eliminating any differences due to schedule implementation. MSCCL++ [67] is a CUDA library that provides send/recv channels over NVLink and IB networks, supporting zero-copy communication and NVLink SHARP. For large-scale experiments, we use it to build our own customized CUDA kernels that scale effectively and deliver the best performance with ForestColl’s schedules.

## 6.2 Schedule Performance Comparison

Setup: We evaluated ForestColl’s schedules against vendor libraries and other schedule generation methods on 2-box AMD MI250 and 2-box NVIDIA DGX A100 systems. To eliminate performance differences due to implementation, we uniformly use MSCCL to execute schedules from both ForestColl and the baselines. Thus, any observed performance difference can be attributed solely to the quality of the schedules.

Baselines: We evaluated ForestColl’s schedules against TACCL, Blink, and NCCL/RCCL. Due to a runtime error in TACCL’s code, we were only able to generate and compare its allgather schedules. For Blink, which lacks publicly available code, we implemented an optimal single-root spanning tree packing based on its paper. Since Blink does not support switch topology, we applied Blink’s tree packing to ForestColl’s switch-free logical topology to create the “Blink+Switch” baseline. Furthermore, Blink’s tree packing is limited to single-root reduce+broadcast for allreduce, and it suggests performing allgather as allreduce without reduction, so we only evaluated Blink’s allreduce. Both TACCL and Blink use MSCCL in our experiments. While TACCL’s code generates MSCCL schedule XMLs, we used Forest-Coll’s compiler to generate Blink’s XMLs, as both are treeflow schedules. Finally, on AMD hardware, we compared against RCCL [62] (ROCm Collective Communication Library), AMD’s library optimized for its GPUs, instead of NCCL. Because TE-CCL’s code lacks executable schedules and SyCCL’s was released only shortly before submission, we evaluate them on theoretical performance (§6.5).

## 6.2.1 AMD MI250 Experiments

Testbed Setup: The AMD MI250’s complex topology presents significant challenges for schedule generation. Figure 9(a) shows the 2-box topology, characterized by a hybrid of direct intra-box connections and an inter-box switch net work. Each box contains 16 GPUs, each directly connected to three or four other GPUs through 7× AMD Infinity Fabric links at 50GB/s per link. Each box also has 8× IB NICs, offering 256GB/s total inter-box bandwidth and connected to GPUs via PCIe switches. Note that although ForestColl can model PCIe switches and IB NICs as switch nodes in sched ule generation, for simplicity, we omit these components and assume each GPU has 16GB/s bandwidth to the IB switch.

Experiment Setup: We tested allgather, reduce-scatter, and allreduce performance of ForestColl and the baselines in two settings: one involving all 32 GPUs (16+16) and another with 8 GPUs per box (8+8). In the 8+8 setting, we only enable GPUs 0 ∼ 7 in each box, which corresponds to the left half of Figure 9(a). The 8+8 setting can result from hybrid training parallelism or bin-packing jobs in a cloud environment. Figure 9(b) and (c) show two examples of the trees ForestColl generated for the 16+16 and 8+8, respectively.

16+16 Results: The left column of Figure 10 shows our results in 16+16 setting. We compare performance by algorithmic bandwidth (algbw), calculated as data size divided by runtime. ForestColl consistently outperforms baselines. In allgather comparison with TACCL, ForestColl shows a 61% higher algbw at 1GB data size and an average<sup>4</sup> 36% higher algbw from 1MB to 1GB. Against Blink+Switch in allreduce, ForestColl is 16% faster at 1GB and 23% faster on average. In Figure 10, allgather is generally twice as fast as allreduce, con tradicting Blink’s suggestion to perform allgather as allreduce. RCCL performs comparably to ForestColl at 1GB. However, in allgather and reduce-scatter, RCCL relies solely on the RCCL ring, which has high hop latency. Thus, ForestColl is much faster at smaller data sizes, outperforming RCCL by 91% and 87% on average in allgather and reduce-scatter, respectively. For allreduce, where RCCL tree is available, ForestColl still outperforms RCCL by 15% on average.

8+8 Results: In 8+8 setting, ForestColl also outperforms the baselines. The comparison between ForestColl and TACCL remains similar, with ForestColl being 43% faster at 1GB and 32% faster on average from 1MB to 1GB. Against Blink+Switch, ForestColl is 36% faster both at 1GB and on average. RCCL’s performance drops significantly in the 8+8 setting, with ForestColl being on average 2.98x, 2.86x, and 1.40x as fast in allgather, reduce-scatter, and allreduce, respectively. At 1GB data size, ForestColl has 2.7x, 2.42x, and 1.66x algbws compared to RCCL’s best-performing algorithm. RCCL’s performance drops because it is hand-tuned for fixed topologies with full 16 GPUs per box. In contrast, ForestColl, TACCL, and Blink+Switch can dynamically generate schedules for the new 8+8 topology and have stable performance.

## 6.2.2 NVIDIA DGX A100 Experiments

Testbed Setup: On a 2-box NVIDIA DGX A100 testbed, we evaluated ForestColl’s schedules against TACCL and NCCL. Each box has 8× NVIDIA A100 GPUs, interconnected by an NVSwitch with 300GB/s intra-box bandwidth per GPU. Additionally, every two GPUs are connected to two IB NICs via a PCIe switch. Each NIC offers 25GB/s inter-box bandwidth.

Results: Figure 11 presents our experiment results. Forest-Coll leads in all three collectives by a considerable margin over the closest baseline. While TACCL’s performance improves in a switch-only topology, ForestColl still outperforms it by 16% at 1GB and by an average of 53% for sizes from 1MB to 1GB. The improvement of ForestColl over NCCL is even more pronounced. At 1GB, ForestColl achieves 32%, 30%, and 26% higher algbws for allgather, reduce-scatter, and allreduce, respectively. Averaged across 1MB∼1GB, ForestColl is 130%, 85%, and 27% faster than NCCL.

![](images/ec56ba1bddaa334ded3deaae6cfb54e1ff4bb722b0273183fb5ef7958fdbfae6.jpg)

![](images/ac9ea683093fea2ea9cd5438c53418a54e04f0f6e273016109d27a7deccafddb.jpg)

![](images/b11209cafbe0cd20ea68b3ccc0b616de278279e1e138ab2ab71c0933de170bb8.jpg)

Figure 9: 2-box AMD MI250 topology and examples of ForestColl’s spanning out-trees in 16+16 and 8+8 settings. PCIe switches and IB NICs are omitted for simplicity. (b) and (c) showcase ForestColl’s trees rooted at the bold GPU. The complete schedules have at least one tree rooted at each GPU.  
![](images/6ec86e747933898dc4b09f0043c1ad8eed56f2dd77e74dce21df4c49b7150908.jpg)  
Figure 10: Comparing collective communication performance of TACCL, Blink+Switch, RCCL, and ForestColl in 16+16 and 8+8 settings on 2-box AMD MI250. The columns and rows correspond to different settings and collectives, respectively. “Blink+Switch” represents Blink aug mented with our switch removal technique, enabling it to support switches.

In addition to comparing NCCL and ForestColl, we implemented the NCCL ring as MSCCL XML and tested its performance. In Figure 11, the NCCL ring in MSCCL shows identical performance to the default NCCL ring in all collectives, showing that ForestColl’s improvements stem solely from scheduling optimization, not runtime tuning or inherent performance difference between NCCL and MSCCL.

![](images/f29e0d72d4232151d96c93e0eafcfb1f8fd0da99b5dbcb90dc3941f515683af7.jpg)  
Figure 11: Comparing collective communication performance of TACCL, NCCL, and ForestColl on 2-box NVIDIA DGX A100. The “NCCL Ring (MSCCL)” is NCCL ring implemented in MSCCL XMLs to confirm no inherent performance difference between NCCL and MSCCL.

## 6.3 Large-Scale GPU Cluster Experiments

Setup: We evaluated ForestColl against NCCL on a testbed of 16× DGX H100 boxes (128× H100 GPUs). Each DGX box is equipped with an NVSwitch, providing 450GB/s of intra-box bandwidth per GPU, and 8× IB NICs, each offering 50GB/s of inter-box bandwidth. Due to scalability limitations of MSCCL—specifically, each SM can send/recv data from only one peer—we implemented customized CUDA kernels using MSCCL++ based on ForestColl’s generated trees.

16x8 Results: Figure 12(a) shows allgather, reduce-scatter and allreduce performance on 16× DGX H100 boxes (128× GPUs). ForestColl achieves substantially higher throughput than NCCL in all three collectives, benefiting from both more efficient scheduling and optimized implementation. For allgather and reduce-scatter, ForestColl delivers 32% and 14% higher throughput at 1GB data size. In allreduce, while NCCL’s tree algorithms perform better at smaller, latencysensitive data sizes, ForestColl still dominates at large data sizes, achieving 25% higher throughput at 1GB. In production, existing runtime systems can seamlessly switch between low-latency schedules and ForestColl depending on the input data size, allowing the two to complement each other.

![](images/2b5676e458637621517a5c131e1abeb1cfc05673cea9b7a01fdd959676eceee3.jpg)  
(a) Allgather, reduce-scatter, allreduce algbws at 16x8 H100

![](images/9bda5b7975dd797c56ff641b55f86d41f01c339a05eeeff30980d55bcf3c5d1b.jpg)  
(b) Allgather algbws at {1, 2, 4, 8, 16}x8 H100

Figure 12: Comparing NCCL and ForestColl collective communication performance on NVIDIA DGX H100.  
![](images/dfcd16f711d0ba1364267652f0e9ce187e0128d56b69bebc67f5b5fc82e66122.jpg)  
Figure 13: Comparing NCCL and ForestColl in Fully Sharded Data Parallel (FSDP) training. The training is on 2x DGX A100 with 16 GPUs using PyTorch FSDP [83]. The compute times are measured by training with communications skipped. Given the limited scale of our testbed, context lengths are set to 2048 for Gemma and 1024 for Llama models, with batch sizes set to the maximum allowed by GPU memory (80GB per GPU). Models are from Hugging Face [79] and use FlashAttention [18, 19] with BFloat16.

1-16x8 Results: Figure 12(b) presents allgather performance from 1 to 16× DGX H100 boxes. At the 1x8 scale, where communication is intra-box only, ForestColl and NCCL have similar throughput, with ForestColl NVLS performing better at smaller data sizes due to the lower latency of zerocopy implementation. At larger scales, where inter-box bandwidth becomes the bottleneck, ForestColl’s schedules have less cross-box traffic and outperform NCCL by larger margins. The results show that collective communication implementations guided by ForestColl’s scheduling can achieve higher throughput than state-of-the-art communication libraries.

## 6.4 FSDP Training Experiments

To show that the communication speedup provided by Forest-Coll accelerates LLM training, we run Fully Sharded Data Parallel (FSDP) training [61, 83] with open-source LLMs: Gemma-2 [25] from Google and Llama-2 [45] & 3 [42] from Meta. FSDP is widely used for training large models that far exceed the memory capacity of a single GPU [2, 42, 45]. It shards model parameters across GPUs and allgathers them as needed. In LLM training, FSDP typically allgathers the weights at each layer, performs the computation, and discards the weights to free up memory for the next layer in the forward and backward passes. A reduce-scatter is also needed in the backward pass to aggregate the gradients of each layer.

With MSCCL’s seamless integration with PyTorch, we use the same setup as in §6.2.2. Figure 13 shows our training results, comparing iteration times (forward+backward) using NCCL vs ForestColl. The iteration times are broken down into compute (comp) time<sup>5</sup> and communication (comm) time not overlapped by comp. For smaller models, such as Gemma-2-2b, Llama-2-7b, and Llama-3-8b, the improvements with ForestColl are minimal, showing reductions in iteration time of less than 5%. With comp accounting for over 88% of the iteration time, these small models are comp-bound, with speedup in comm having little effect on overall performance. However, as model size increases, the trend shifts toward becoming comm-bound. For Gemma-2-27b, Llama-2-70b, and Llama-3-119b<sup>6</sup>, comp accounts for only 65%, 50%, and 43% of the iteration times. As a result, compared to NCCL, ForestColl reduces iteration times by 14% for Gemma-2-27b and 20% for both Llama-2-70b and Llama-3-119b.

Large models are more comm-bound for two reasons. First, large models cannot be trained with large batch sizes due to higher GPU memory usage. In our experiments, while a small model like Llama-3-8b can be trained with a batch size of 8, Llama-3-70b is limited to a batch size of 1 to avoid GPU out-of-memory, even with memory-efficient techniques like FlashAttention [18, 19] and BF16 parameters. Second, large models have poor comp-comm overlap due to contention between comp and comm kernels for GPU resources. For example, the comp kernel in FlashAttention uses a number of Streaming Multiprocessors (SM) proportional to the number of attention heads, while comm kernel requires more SMs to saturate bandwidth for large data transfers. For large models, the combined demands of comp and comm kernels exceed a GPU’s total SMs, forcing sequential execution.

![](images/b4234be4e1696e45588b6e933328df8785677ccb52091d65f845f5b5eebe0509.jpg)  
Figure 14: Large-scale schedule generation comparison between Multi-Tree, TACCL, TE-CCL, SyCCL, and ForestColl on NVIDIA A100 and AMD MI250 topologies. The top row compares the time spent on generation, and the bottom row compares the theoretical algorithmic bandwidth of the generated schedules. TACCL and TE-CCL are run with varying numbers of chunks. The time limit is set to 10<sup>4</sup>s for A100 and 3×10<sup>4</sup>s for MI250.

## 6.5 Large-Scale Schedule Generation Comparison

In large-scale schedule generation, we compare ForestColl against MultiTree, TACCL, TE-CCL, and SyCCL. While Blink, TACOS, and BFB also conduct schedule generation, Blink and BFB lack support for switch topologies, and the released TACOS implementation does not support switches (as of submission). In Figure 14, we compare MultiTree, TACCL, TE-CCL, and ForestColl in generating allgather schedules for NVIDIA A100 and AMD MI250 topologies, with SyCCL included for A100 only due to failures in schedule generation for MI250. Appendix C details our implementation and parallelization of ForestColl’s scheduling algorithm.

Setup: TACCL, TE-CCL, and SyCCL use mixed integer linear programming (MILP) to generate schedules. Since solving MILP to optimality is NP-hard and often extremely time-consuming, these methods support setting a time limit to stop early and return the best solution found so far. However, for large topologies, the solver may not find any solution within the time limit. We set a 10<sup>4</sup>s time limit for A100 topologies and $3 \times 1 0 ^ { 4 } \mathrm { s }$ (8.3 hours) for the more complicated MI250. MultiTree briefly mentions handling heterogeneity by creating multiedges with unit bandwidth but does not specify how to determine the unit bandwidth. If too small, all trees could be scheduled to use the same congested link. Here, we set the unit bandwidth to the bandwidth of the slowest link.

Generation Runtime: In Figure 14, ForestColl is orders of magnitude faster than TACCL, TE-CCL, and SyCCL in schedule generation. On A100, while TACCL hits the time limit at 4 boxes (32 GPUs), ForestColl generates a schedule in under a second. For larger topologies, TACCL fails to generate any solution within the time limits for > 128 GPUs, and TE-CCL cannot generate a schedule beyond two A100 or MI250 boxes. We also tried TE-CCL’s A<sup>∗</sup> technique, but it also failed to scale further. SyCCL runs faster by exploiting topology symmetry, but still fails to scale beyond 64 GPUs. Its paper reports scaling to 512 GPUs (37min) with heuristic tuning, yet ForestColl (4min) is still order of magnitude faster at the same scale. Compared to MultiTree, ForestColl is slower on the A100 topology but faster on the more complex MI250. Despite MultiTree’s use of a much simpler greedy algorithm, ForestColl still achieves a similar scalability curve. Notably, ForestColl is the only method able to generate both 1024-GPU schedules within 1 hour (A100: 37min, MI250: 38min). Although not generated in seconds, these runtimes are far more practical than MILP approaches and acceptable given that schedules are only precomputed once per topology.

Theoretical Schedule Throughput: ForestColl is always theoretically optimal, outperforming all other methods in Figure 14. On A100, TACCL and SyCCL initially match Forest-Coll but their throughput drops significantly at larger scales due to early stop of the MILP solver at the time limit. Multi-Tree starts with considerably lower throughput than Forest-Coll but asymptotically matches it as topology size scales, likely due to the simplicity of A100 topologies. On the more complex MI250, ForestColl outperforms MultiTree by 50%+. Meanwhile, TE-CCL lags behind all other methods.

TACCL, TE-CCL, and SyCCL rely on extensive heuristic tuning with tens of parameters in their configs/sketches. Despite our tuning efforts, we still observed instability in scalability and schedule throughput. In contrast, ForestColl needs only the input topology as a capacitated graph to ensure both scalability and optimality. ForestColl makes finding optimal schedules for large-scale topologies mathematically provable and achievable within tractable runtime bounds.

## 7 Concluding Remarks

Collective communication has become a performance bottleneck in distributed ML. The heterogeneity and diversity of the network topologies pose significant challenges to design ing efficient communication algorithms. In this paper, we proposed ForestColl, which efficiently generates throughputoptimal schedules for any type of network topology. Experiments on popular ML hardware platforms have demonstrated our significant performance improvements over both the platforms’ own optimized communication libraries and other state-of-the-art schedule generation techniques.

## 8 Acknowledgments

We thank the anonymous reviewers and our shepherd for their insightful feedback and guidance. We thank our collaborators at Microsoft Research, including Madan Musuvathi, Aashaka Shah, and Changho Hwang, for their support in the project. This work was also supported in part by ACE, one of the seven centers in JUMP 2.0, a Semiconductor Research Corporation (SRC) program sponsored by DARPA.

## References

[1] AGRAWAL, A., AGA, S., PATI, S., AND ISLAM, M. Optimizing ml concurrent computation and communication with gpu dma engines, 2024.

[2] AI2. Olmo: Accelerating the science of language models, 2024.

[3] AL-FARES, M., LOUKISSAS, A., AND VAHDAT, A. A scalable, commodity data center network architecture. In Proceedings of the ACM SIGCOMM 2008 Conference on Data Communication (New York, NY, USA, 2008), SIGCOMM ’08, Association for Computing Machinery, p. 63–74.

[4] AMD CDNA<sup>TM</sup> 2 Architecture. https://www.amd.com/ content/dam/amd/en/documents/instinct-business-doc s/white-papers/amd-cdna2-white-paper.pdf.

[5] AMD CDNA<sup>TM</sup> 3 Architecture. https://www.amd.com/ content/dam/amd/en/documents/instinct-tech-docs/wh ite-papers/amd-cdna-3-white-paper.pdf.

[6] BAI, W., ABDEEN, S. S., AGRAWAL, A., ATTRE, K. K., BAHL, P., BHAGAT, A., BHASKARA, G., BROKHMAN, T., CAO, L., CHEEMA, A., CHOW, R., COHEN, J., ELHADDAD, M., ETTE, V., FIGLIN, I., FIRESTONE, D., GEORGE, M., GERMAN, I., GHAI, L., GREEN, E., GREENBERG, A., GUPTA, M., HAA-GENS, R., HENDEL, M., HOWLADER, R., JOHN, N., JOHNSTONE, J., JOLLY, T., KRAMER, G., KRUSE, D., KUMAR, A., LAN, E., LEE, I., LEVY, A., LIP-SHTEYN, M., LIU, X., LIU, C., LU, G., LU, Y., LU, X., MAKHERVAKS, V., MALASHANKA, U., MALTZ, D. A., MARINOS, I., MEHTA, R., MURTHI, S., NAMDHARI, A., OGUS, A., PADHYE, J., PANDYA, M., PHILLIPS, D., POWER, A., PURI, S., RAINDEL, S., RHEE, J., RUSSO, A., SAH, M., SHERIFF, A., SPARACINO, C., SRIVASTAVA, A., SUN, W., SWAN-SON, N., TIAN, F., TOMCZYK, L., VADLAMURI, V., WOLMAN, A., XIE, Y., YOM, J., YUAN, L., ZHANG, Y., AND ZILL, B. Empowering azure storage with RDMA. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23) (Boston, MA, Apr. 2023), USENIX Association, pp. 49–67.

[7] BANG-JENSEN, J., FRANK, A., AND JACKSON, B. Preserving and increasing local edge-connectivity in mixed graphs. SIAM Journal on Discrete Mathematics 8, 2 (1995), 155–178.

[8] BÉRCZI, K., AND FRANK, A. Packing arborescences (combinatorial optimization and discrete algorithms). RIMS Kokyuroku Bessatsu B23 (2010), 1–31.

[9] BERMOND, J.-C., AND FRAIGNIAUD, P. Broadcasting and NP-completeness. In Graph Theory Notes ofNew York (1992), vol. XXII, pp. 8–14.

[10] CAI, Z., LIU, Z., MALEKI, S., MUSUVATHI, M., MYTKOWICZ, T., NELSON, J., AND SAARIKIVI, O. Synthesizing optimal collective algorithms. In Proceedings of the 26th ACM SIGPLAN Symposium on Principles and Practice of Parallel Programming (New York, NY, USA, 2021), PPoPP ’21, Association for Computing Machinery, p. 62–75.

[11] CAO, J., SHI, S., GAO, J., LIU, W., YANG, Y., XU, Y., ZHENG, Z., GUAN, Y., QIAN, K., LIU, Y., XU, M., WANG, T., WANG, N., DONG, J., FU, B., CAI, D., AND ZHAI, E. Syccl: Exploiting symmetry for efficient collective communication scheduling. In Proceedings of the ACM SIGCOMM 2025 Conference (New York, NY, USA, 2025), SIGCOMM ’25, Association for Computing Machinery, p. 645–662.

[12] CHAN, E., HEIMLICH, M., PURKAYASTHA, A., AND VAN DE GEIJN, R. Collective communication: Theory, practice, and experience: Research articles. Concurr. Comput. : Pract. Exper. 19, 13 (sep 2007), 1749–1783.

[13] CHANG, L.-W., BAO, W., HOU, Q., JIANG, C., ZHENG, N., ZHONG, Y., ZHANG, X., SONG, Z., YAO, C., JIANG, Z., LIN, H., JIN, X., AND LIU, X. Flux: Fast software-based communication overlap on gpus through kernel fusion, 2024.

[14] CHEN, C., LI, X., ZHU, Q., DUAN, J., SUN, P., ZHANG, X., AND YANG, C. Centauri: Enabling efficient scheduling for communication-computation overlap in large model training via communication partitioning. In Proceedings of the 29th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 3 (New York, NY, USA, 2024), ASPLOS ’24, Association for Computing Machinery, p. 178–191.

[15] CHEN, Z., LIU, X., LI, M., HU, Y., MEI, H., XING, H., WANG, H., SHI, W., LIU, S., AND XU, Y. Rina: Enhancing ring-allreduce with in-network aggregation in distributed model training. In 2024 IEEE 32nd International Conference on Network Protocols (ICNP) (2024), pp. 1–12.

[16] CHO, M., FINKLER, U., KUNG, D., AND HUNTER, H. Blueconnect: Decomposing all-reduce for deep learning on heterogeneous network hierarchy. In Proceedings of Machine Learning and Systems (2019), A. Talwalkar, V. Smith, and M. Zaharia, Eds., vol. 1, pp. 241–251.

[17] CHO, S., SON, H., AND KIM, J. Logical/physical topology-aware collective communication in deep learning training. In 2023 IEEE International Symposium

on High-Performance Computer Architecture (HPCA) (2023), pp. 56–68.

[18] DAO, T. FlashAttention-2: Faster attention with better parallelism and work partitioning. In International Conference on Learning Representations (ICLR) (2024).

[19] DAO, T., FU, D. Y., ERMON, S., RUDRA, A., AND RÉ, C. FlashAttention: Fast and memory-efficient exact attention with IO-awareness. In Advances in Neural Information Processing Systems (NeurIPS) (2022).

[20] DE SENSI, D., DI GIROLAMO, S., ASHKBOOS, S., LI, S., AND HOEFLER, T. Flare: flexible in-network allreduce. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis (New York, NY, USA, 2021), SC ’21, Association for Computing Machinery.

[21] EDMONDS, J. Edge-disjoint branchings. Combinatorial algorithms (1973), 91–96.

[22] FRANK, A. On connectivity properties of eulerian digraphs. In Graph Theory in Memory of G.A. Dirac, L. D. Andersen, I. T. Jakobsen, C. Thomassen, B. Toft, and P. D. Vestergaard, Eds., vol. 41 ofAnnals ofDiscrete Mathematics. Elsevier, 1988, pp. 179–194.

[23] FU, X., ZHANG, Z., FAN, H., HUANG, G., EL-SHABANI, M., HUANG, R., SOLANKI, R., WU, F., DIAMANT, R., AND WANG, Y. Distributed training of large language models on aws trainium. In Proceedings of the 2024 ACM Symposium on Cloud Computing (New York, NY, USA, 2024), SoCC ’24, Association for Computing Machinery, p. 961–976.

[24] GANGIDI, A., MIAO, R., ZHENG, S., BONDU, S. J., GOES, G., MORSY, H., PURI, R., RIFTADI, M., SHETTY, A. J., YANG, J., ZHANG, S., FERNANDEZ, M. J., GANDHAM, S., AND ZENG, H. Rdma over ethernet for distributed training at meta scale. In Proceedings of the ACM SIGCOMM 2024 Conference (New York, NY, USA, 2024), ACM SIGCOMM ’24, Association for Computing Machinery, p. 57–70.

[25] GEMMA TEAM, GOOGLE DEEPMIND. Gemma 2: Improving open language models at a practical size, 2024.

[26] GIBIANSKY, A. Bringing hpc techniques to deep learning. Baidu Research, Tech. Rep. (2017). https: //andrew.gibiansky.com/blog/machine-learning/ba idu-allreduce/.

[27] GOLDBERG, A. V., AND TARJAN, R. E. A new approach to the maximum-flow problem. J. ACM 35, 4 (oct 1988), 921–940.

[28] GUO, C., WU, H., DENG, Z., SONI, G., YE, J., PAD-HYE, J., AND LIPSHTEYN, M. Rdma over commodity ethernet at scale. In Proceedings of the 2016 ACM SIGCOMM Conference (New York, NY, USA, 2016), SIGCOMM ’16, Association for Computing Machinery, p. 202–215.

[29] HU, S., ZHU, Y., CHENG, P., GUO, C., TAN, K., PADHYE, J., AND CHEN, K. Deadlocks in datacenter networks: Why do they form, and how to avoid them. In Proceedings ofthe 15th ACM Workshop on Hot Topics in Networks (New York, NY, USA, 2016), HotNets ’16, Association for Computing Machinery, p. 92–98.

[30] HUANG, J., MAJUMDER, P., KIM, S., MUZAHID, A., YUM, K. H., AND KIM, E. J. Communication algorithm-architecture co-design for distributed deep learning. In Proceedings of the 48th Annual International Symposium on Computer Architecture (2021), ISCA ’21, IEEE Press, p. 181–194.

[31] JACKSON, B. Some remarks on arc-connectivity, vertex splitting, and orientation in graphs and digraphs. Journal ofGraph Theory 12, 3 (1988), 429–436.

[32] JANGDA, A., HUANG, J., LIU, G., SABET, A. H. N., MALEKI, S., MIAO, Y., MUSUVATHI, M., MYTKOW-ICZ, T., AND SAARIKIVI, O. Breaking the computation and communication abstraction barrier in distributed ma chine learning workloads. In Proceedings of the 27th ACM International Conference on Architectural Support for Programming Languages and Operating Systems (New York, NY, USA, 2022), ASPLOS ’22, Association for Computing Machinery, p. 402–416.

[33] JIA, Z., ZAHARIA, M., AND AIKEN, A. Beyond data and model parallelism for deep neural networks. In Proceedings of Machine Learning and Systems (2019), A. Talwalkar, V. Smith, and M. Zaharia, Eds., vol. 1, pp. 1–13.

[34] JIANG, Z., LIN, H., ZHONG, Y., HUANG, Q., CHEN, Y., ZHANG, Z., PENG, Y., LI, X., XIE, C., NONG, S., JIA, Y., HE, S., CHEN, H., BAI, Z., HOU, Q., YAN, S., ZHOU, D., SHENG, Y., JIANG, Z., XU, H., WEI, H., ZHANG, Z., NIE, P., ZOU, L., ZHAO, S., XIANG, L., LIU, Z., LI, Z., JIA, X., YE, J., JIN, X., AND LIU, X. MegaScale: Scaling large language model training to more than 10,000 GPUs. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24) (Santa Clara, CA, Apr. 2024), USENIX Association, pp. 745–760.

[35] LAO, C., LE, Y., MAHAJAN, K., CHEN, Y., WU, W., AKELLA, A., AND SWIFT, M. ATP: In-network aggregation for multi-tenant learning. In 18th USENIX

Symposium on Networked Systems Design and Implementation (NSDI 21) (Apr. 2021), USENIX Association, pp. 741–761.

[36] LASKAR, S., MAJHI, P., KIM, S., MAHMUD, F., MUZAHID, A., AND KIM, E. J. Enhancing collective communication in mcm accelerators for deep learning training. In 2024 IEEE International Symposium on High-Performance Computer Architecture (HPCA) (2024), pp. 1–16.

[37] LI, S., ZHAO, Y., VARMA, R., SALPEKAR, O., NOORDHUIS, P., LI, T., PASZKE, A., SMITH, J., VAUGHAN, B., DAMANIA, P., AND CHINTALA, S. PyTorch distributed: experiences on accelerating data parallel training. Proc. VLDB Endow. 13, 12 (Aug. 2020), 3005–3018.

[38] LI, W., LIU, X., LI, Y., JIN, Y., TIAN, H., ZHONG, Z., LIU, G., ZHANG, Y., AND CHEN, K. Understanding communication characteristics of distributed training. In Proceedings ofthe 8th Asia-Pacific Workshop on Networking (New York, NY, USA, 2024), APNet ’24, Association for Computing Machinery, p. 1–8.

[39] LIN, Z., MIAO, Y., ZHANG, Q., YANG, F., ZHU, Y., LI, C., MALEKI, S., CAO, X., SHANG, N., YANG, Y., XU, W., YANG, M., ZHANG, L., AND ZHOU, L. nnScaler: Constraint-Guided parallelization plan generation for deep learning training. In 18th USENIX Symposium on Operating Systems Design and Implementation (OSDI 24) (Santa Clara, CA, July 2024), USENIX Association, pp. 347–363.

[40] LIU, S., WANG, Q., ZHANG, J., WU, W., LIN, Q., LIU, Y., XU, M., CANINI, M., CHEUNG, R. C. C., AND HE, J. In-network aggregation with transport transparency for distributed training. In Proceedings of the 28th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 3 (New York, NY, USA, 2023), ASPLOS 2023, Association for Computing Machinery, p. 376–391.

[41] LIU, X., ARZANI, B., KAKARLA, S. K. R., ZHAO, L., LIU, V., CASTRO, M., KANDULA, S., AND MAR-SHALL, L. Rethinking machine learning collective communication as a multi-commodity flow problem. In Proceedings ofthe ACM SIGCOMM 2024 Conference (New York, NY, USA, 2024), ACM SIGCOMM ’24, Association for Computing Machinery, p. 16–37.

[42] LLAMA TEAM, AI @ META. The llama 3 herd of models, 2024.

[43] MAHAJAN, K., CHU, C.-H., SRIDHARAN, S., AND AKELLA, A. Better together: Jointly optimizing

ML collective scheduling and execution planning using SYNDICATE. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23) (Boston, MA, Apr. 2023), USENIX Association, pp. 809–824.

[44] MANDAKOLATHUR, K., AND JEAUGEY, S. Doubling all2all Performance with NVIDIA Collective Communication Library 2.12. https://developer.nvidia.com/blo g/doubling-all2all-performance-with-nvidia-collectiv e-communication-library-2-12/.

[45] META. Llama 2: Open foundation and fine-tuned chat models, 2023.

[46] MICHAIL, D., KINABLE, J., NAVEH, B., AND SICHI, J. V. Jgrapht—a java library for graph data structures and algorithms. ACM Trans. Math. Softw. 46, 2 (May 2020).

[47] Microsoft Collective Communication Library (MSCCL). https://github.com/Azure/msccl.

[48] Mixtral 8x22B. https://mistral.ai/news/mixtral-8x22b/.

[49] NARAYANAN, D., SHOEYBI, M., CASPER, J., LEGRESLEY, P., PATWARY, M., KORTHIKANTI, V., VAINBRAND, D., KASHINKUNTI, P., BERNAUER, J., CATANZARO, B., PHANISHAYEE, A., AND ZAHARIA, M. Efficient large-scale language model training on gpu clusters using megatron-lm. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis (New York, NY, USA, 2021), SC ’21, Association for Computing Machinery.

[50] NVIDIA Collective Communication Library (NCCL). https://github.com/NVIDIA/nccl.

[51] NVIDIA DGX-1 With Tesla V100 System Architecture. https://images.nvidia.com/content/pdf/dgx1-v100-sys tem-architecture-whitepaper.pdf.

[52] NVIDIA DGX A100 System Architecture. https://reso urces.nvidia.com/en-us-dgx-systems/dgxa100-system.

[53] NVIDIA H100 Tensor Core GPU Architecture Overview. https://resources.nvidia.com/en-us-ten sor-core/gtc22-whitepaper-hopper.

[54] NVIDIA. Nemotron-4 340b technical report, 2024.

[55] PATI, S., AGA, S., ISLAM, M., JAYASENA, N., AND SINCLAIR, M. D. T3: Transparent tracking & triggering for fine-grained overlap of compute & collectives. In Proceedings ofthe 29th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 2 (New York, NY, USA,

2024), ASPLOS ’24, Association for Computing Machinery, p. 1146–1164.

[56] PENG, Y., ZHU, Y., CHEN, Y., BAO, Y., YI, B., LAN, C., WU, C., AND GUO, C. A generic communication scheduler for distributed dnn training acceleration. In Proceedings of the 27th ACM Symposium on Operating Systems Principles (New York, NY, USA, 2019), SOSP ’19, Association for Computing Machinery, p. 16–29.

[57] POPE, R., DOUGLAS, S., CHOWDHERY, A., DEVLIN, J., BRADBURY, J., HEEK, J., XIAO, K., AGRAWAL, S., AND DEAN, J. Efficiently scaling transformer inference. 606–624.

[58] QIAN, K., XI, Y., CAO, J., GAO, J., XU, Y., GUAN, Y., FU, B., SHI, X., ZHU, F., MIAO, R., WANG, C., WANG, P., ZHANG, P., ZENG, X., RUAN, E., YAO, Z., ZHAI, E., AND CAI, D. Alibaba hpn: A data center network for large language model training. In Proceedings of the ACM SIGCOMM 2024 Conference (New York, NY, USA, 2024), ACM SIGCOMM ’24, Association for Computing Machinery, p. 691–706.

[59] RABENSEIFNER, R. Optimization of collective reduction operations. In Computational Science - ICCS 2004 (Berlin, Heidelberg, 2004), M. Bubak, G. D. van Albada, P. M. A. Sloot, and J. Dongarra, Eds., Springer Berlin Heidelberg, pp. 1–9.

[60] RAJASEKARAN, S., GHOBADI, M., AND AKELLA, A. CASSINI: Network-Aware job scheduling in machine learning clusters. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24) (Santa Clara, CA, Apr. 2024), USENIX Association, pp. 1403–1420.

[61] RAJBHANDARI, S., RASLEY, J., RUWASE, O., AND HE, Y. Zero: Memory optimizations toward training trillion parameter models. In Proceedings of the Inter national Conference for High Performance Computing, Networking, Storage and Analysis (2020), SC ’20, IEEE Press.

[62] ROCm Collective Communication Library (RCCL). ht tps://github.com/ROCm/rccl.

[63] SAPIO, A., CANINI, M., HO, C.-Y., NELSON, J., KALNIS, P., KIM, C., KRISHNAMURTHY, A., MOSHREF, M., PORTS, D., AND RICHTARIK, P. Scaling distributed machine learning with In-Network aggregation. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21) (Apr. 2021), USENIX Association, pp. 785–808.

[64] SCHRIJVER, A. Combinatorial optimization : polyhedra and efficiency, 2003.

[65] SERGEEV, A., AND BALSO, M. D. Horovod: fast and easy distributed deep learning in tensorflow, 2018.

[66] SHAH, A., CHIDAMBARAM, V., COWAN, M., MALEKI, S., MUSUVATHI, M., MYTKOWICZ, T., NELSON, J., SAARIKIVI, O., AND SINGH, R. TACCL: Guiding collective algorithm synthesis using communication sketches. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23) (Boston, MA, Apr. 2023), USENIX Association, pp. 593–612.

[67] SHAH, A., JANGDA, A., LI, B., ROCHA, C., HWANG, C., JOSE, J., MUSUVATHI, M., SAARIKIVI, O., CHENG, P., ZHOU, Q., DATHATHRI, R., MALEKI, S., AND YANG, Z. Msccl++: Rethinking gpu communication abstractions for cutting-edge ai applications, 2025.

[68] SHOEYBI, M., PATWARY, M., PURI, R., LEGRESLEY, P., CASPER, J., AND CATANZARO, B. Megatron-lm: Training multi-billion parameter language models using model parallelism, 2020.

[69] TARJAN, R. E. A good algorithm for edge-disjoint branching. Information Processing Letters 3, 2 (1974), 51–53.

[70] THE MOSAIC RESEARCH TEAM. DBRX 132B. https: //www.databricks.com/blog/introducing-dbrx-new-sta te-art-open-llm.

[71] WANG, G., VENKATARAMAN, S., PHANISHAYEE, A., DEVANUR, N., THELIN, J., AND STOICA, I. Blink: Fast and generic collectives for distributed ml. In Proceedings of Machine Learning and Systems (2020), I. Dhillon, D. Papailiopoulos, and V. Sze, Eds., vol. 2, pp. 172–186.

[72] WANG, G., ZHANG, C., SHEN, Z., LI, A., AND RUWASE, O. Domino: Eliminating communication in llm training via generic tensor slicing and overlapping, 2024.

[73] WANG, H., TIAN, H., CHEN, J., WAN, X., XIA, J., ZENG, G., BAI, W., JIANG, J., WANG, Y., AND CHEN, K. Towards Domain-Specific network transport for distributed DNN training. In 21st USENIX Symposium on Networked Systems Design and Implementation (NSDI 24) (Santa Clara, CA, Apr. 2024), USENIX Association, pp. 1421–1443.

[74] WANG, R., DONG, D., LEI, F., MA, J., WU, K., AND LU, K. Roar: A router microarchitecture for in-network allreduce. In Proceedings ofthe 37th ACM International Conference on Supercomputing (New York, NY, USA, 2023), ICS ’23, Association for Computing Machinery, p. 423–436.

[75] WANG, S., WEI, J., SABNE, A., DAVIS, A., ILBEYI, B., HECHTMAN, B., CHEN, D., MURTHY, K. S., MAGGIONI, M., ZHANG, Q., KUMAR, S., GUO, T., XU, Y., AND ZHOU, Z. Overlap communication with dependent computation via decomposition in large deep learning models. In Proceedings of the 28th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 1 (New York, NY, USA, 2022), ASPLOS 2023, Association for Computing Machinery, p. 93–106.

[76] WANG, W., GHOBADI, M., SHAKERI, K., ZHANG, Y., AND HASANI, N. How to build low-cost networks for large language models (without sacrificing performance)?, 2023.

[77] WANG, W., GHOBADI, M., SHAKERI, K., ZHANG, Y., AND HASANI, N. Rail-only: A low-cost highperformance network for training llms with trillion parameters. In 2024 IEEE Symposium on High-Performance Interconnects (HOTI) (Los Alamitos, CA, USA, aug 2024), IEEE Computer Society, pp. 1–10.

[78] WANG, W., KHAZRAEE, M., ZHONG, Z., GHOBADI, M., JIA, Z., MUDIGERE, D., ZHANG, Y., AND KE-WITSCH, A. TopoOpt: Co-optimizing network topology and parallelization strategy for distributed training jobs. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23) (Boston, MA, Apr. 2023), USENIX Association, pp. 739–767.

[79] WOLF, T., DEBUT, L., SANH, V., CHAUMOND, J., DE-LANGUE, C., MOI, A., CISTAC, P., RAULT, T., LOUF, R., FUNTOWICZ, M., DAVISON, J., SHLEIFER, S., VON PLATEN, P., MA, C., JERNITE, Y., PLU, J., XU, C., SCAO, T. L., GUGGER, S., DRAME, M., LHOEST, Q., AND RUSH, A. M. Transformers: State-of-theart natural language processing. In Proceedings of the 2020 Conference on Empirical Methods in Natural Language Processing: System Demonstrations (Online, Oct. 2020), Association for Computational Linguistics, pp. 38–45.

[80] WON, W., ELAVAZHAGAN, M., SRINIVASAN, S., GUPTA, S., AND KRISHNA, T. TACOS: Topology-Aware Collective Algorithm Synthesizer for Distributed Machine Learning. In 2024 57th IEEE/ACM International Symposium on Microarchitecture (MICRO) (Los Alamitos, CA, USA, Nov. 2024), IEEE Computer Society, pp. 856–870.

[81] WU, Y., XU, Y., CHEN, J., WANG, Z., ZHANG, Y., LENTZ, M., AND ZHUO, D. Mccs: A service-based approach to collective communication for multi-tenant cloud. In Proceedings of the ACM SIGCOMM 2024

Conference (New York, NY, USA, 2024), ACM SIG-COMM ’24, Association for Computing Machinery, p. 679–690.

[82] ZHAO, L., PAL, S., CHUGH, T., WANG, W., FANTL, J., BASU, P., KHOURY, J., AND KRISHNAMURTHY, A. Efficient Direct-Connect topologies for collective communications. In 22nd USENIX Symposium on Networked Systems Design and Implementation (NSDI 25) (Philadelphia, PA, Apr. 2025), USENIX Association, pp. 705–737.

[83] ZHAO, Y., GU, A., VARMA, R., LUO, L., HUANG, C.-C., XU, M., WRIGHT, L., SHOJANAZERI, H., OTT, M., SHLEIFER, S., DESMAISON, A., BALIOGLU, C., DAMANIA, P., NGUYEN, B., CHAUHAN, G., HAO, Y., MATHEWS, A., AND LI, S. PyTorch fsdp: Experiences on scaling fully sharded data parallel. Proc. VLDB Endow. 16, 12 (aug 2023), 3848–3860.

[84] ZHAO, Y., LIU, X., AND JIN, X. How useful is communication scheduling for distributed training? In 2024 International Scientific and Technical Conference Modern Computer Network Technologies (MoNeTeC) (2024), pp. 1–13.

[85] ZHENG, L., LI, Z., ZHANG, H., ZHUANG, Y., CHEN, Z., HUANG, Y., WANG, Y., XU, Y., ZHUO, D., XING, E. P., GONZALEZ, J. E., AND STOICA, I. Alpa: Automating inter- and Intra-Operator parallelism for distributed deep learning. In 16th USENIX Symposium on Operating Systems Design and Implementation (OSDI 22) (Carlsbad, CA, July 2022), USENIX Association, pp. 559–578.

## Appendix

In this appendix, we provide detailed mathematical analysis and proofs to supplement the main text. To summarize,

• §A provides a summary of notations used in the main text and appendix.

• §B discusses related works beyond schedule generation.

• §C describes the implementation and parallelization of schedule generation algorithm.

• §D shows a dilemma for step schedules to reach optimality.

• §E elaborates on the mathematical details of the algorithm.

• §F proves that every part of our algorithm runs in polynomial time.

• §G describes a linear program to construct optimal allreduce schedule.

• §H provides proofs of all theorems in this paper.

## A Notations

To ensure rigorous mathematical reasoning, we introduce the following notations:

$G { = } ( V { = } V _ { s } \cup V _ { c } , E )$ : the input topology as a directed graph. $V _ { s }$ and $V _ { c }$ represent the switch nodes and compute nodes, respectively.

${ \vec { G } } _ { x } :$ the auxiliary network constructed for optimality binary search. Defined in §E.1.

$G ( \{ U b _ { e } \} )$ : a graph obtained by multiplying each link band width $b _ { e }$ of G by U. Defined in §E.1.

$G ^ { e f } \colon$ a graph obtained by splitting off edge e and f of G.   
Defined in §E.2.

$G ^ { * } = \left( V _ { c } , E ^ { * } \right)$ : the graph after removing all switch nodes from G using edge splitting technique. Defined in §E.2.

$\widehat { D } _ { ( u , w ) , \nu } , \widehat { D } _ { ( w , t ) , \nu }$ : the auxiliary networks for edge splitting (computing γ). Defined in §E.2.

• D: the auxiliary network for spanning tree construction (computing µ). Defined in §E.3.

• M: total size of the data across all nodes.

• N: the number of compute nodes, i.e., $N = | V _ { c } |$

$b _ { e } \colon$ the bandwidth of link e.

• k: the number of out-trees rooted at each compute node.

• x: the total bandwidth of the out-trees rooted at each compute node.

• y: the bandwidth utilized by each out-tree.

• U: equal to $1 / y$ . Used to scale edge capacities.

• γ: the maximum capacity we can safely replace (or split off) $( u , w ) , ( w , t )$ with (u,t). Defined in Theorem 6.

• µ: the maximum capacity we can add an edge into a tree. Defined in (3) of §E.3.

$S , S ^ { * } \colon$ a cut represented as a vertex subset. $S ^ { * }$ denotes the

Table 2: Summary of related work. “Fixed-Chunk”: SCCL’s optimality is for a fixed number of data chunks with optimal chunking unknown. “Heuristic/Greedy”: these methods rely on heuristic/greedy methods without optimality guarantees. “Conditional”: BFB’s optimality is conditioned on the underlying topology. “Single-Root”: Blink focuses on single-root reduce/broadcast instead of reduce-scatter/allgather. “Mesh-Only”: TTO supports only mesh topologies. “Non-Switch”: these methods are limited to direct-connect topologies without switches. “NP-hard”: these methods rely on NP-hard optimization formulations.
<table><tr><td rowspan=1 colspan=1>Method</td><td rowspan=1 colspan=1>Optimality</td><td rowspan=1 colspan=1>Generality</td><td rowspan=1 colspan=1>Scalability</td></tr><tr><td rowspan=1 colspan=1>SCCL [10]</td><td rowspan=1 colspan=1>Fixed-Chunk</td><td rowspan=1 colspan=1>Non-Switch</td><td rowspan=1 colspan=1>NP-hard</td></tr><tr><td rowspan=4 colspan=1>TACCL [66]TE-CCL [41]TACOS [80]BFB [82]</td><td rowspan=1 colspan=1>Heuristic</td><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>NP-hard</td></tr><tr><td rowspan=1 colspan=1>Heuristic</td><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>NP-hard</td></tr><tr><td rowspan=1 colspan=1>Greedy</td><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>Yes</td></tr><tr><td rowspan=1 colspan=1>Conditional</td><td rowspan=1 colspan=1>Non-Switch</td><td rowspan=1 colspan=1>Yes</td></tr><tr><td rowspan=4 colspan=1>Blink [71]MultiTree [30]TTO [36]SyCCL [11]</td><td rowspan=1 colspan=1>Single-Root</td><td rowspan=1 colspan=1>Non-Switch</td><td rowspan=1 colspan=1>Yes</td></tr><tr><td rowspan=3 colspan=1>GreedyMesh-OnlyHeuristic</td><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>Yes</td></tr><tr><td rowspan=1 colspan=1>Non-Switch</td><td rowspan=1 colspan=1>Yes</td></tr><tr><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>NP-hard</td></tr><tr><td rowspan=1 colspan=1>ForestColl</td><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>Yes</td><td rowspan=1 colspan=1>Yes</td></tr></table>

bottleneck cut, where $\frac { | S ^ { * } \cap V _ { c } | } { B _ { G } ^ { + } ( S ^ { * } ) } \geq \frac { | S \cap V _ { c } | } { B _ { G } ^ { + } ( S ) }$ for all $S \subset V , S \not \supseteq V _ { c }$

$B _ { G } ^ { + } ( S ) , B _ { G } ^ { - } ( S )$ : the exiting bandwidth and entering bandwidth of a vertex set S on a graph G, i.e., sum of the bandwidths of all links exiting/entering S.

$F ( x , y ; G )$ : the maxflow from node x to y in graph G.

$c ( A , B ; G )$ : the total capacity from vertex set A to B in graph G, i.e., the sum of the capacities of directed edges going from A to B.

$\lambda ( x , y ; G )$ : the edge connectivity from x to y in graph G. In integer-capacity graph, $\lambda ( x , y ; G ) = F ( x , y ; G )$

$d ^ { + } ( \nu ) , d ^ { - } ( \nu )$ : the in-degree and out-degree of node v. In integer-capacity graph, $d ^ { + } ( \nu ) , d ^ { - } ( \nu )$ are total ingress and egress capacity of v.

$T _ { u , i } \mathrm { : }$ the i-th out-tree rooted at node u.

$R _ { u , i } , \mathcal { V } ( T _ { u , i } )$ : the vertex set of the out-tree $T _ { u , i }$

$\mathcal { E } ( T _ { u , i } )$ : the edge set of the out-tree $T _ { u , i }$

$m ( R _ { u , i } ) , g ( x , y )$ : notations for spanning tree construction.   
Defined in Theorem 9.

## B Other Related Work

Other Optimizations of Collective Communications: Beyond schedule generation, other works optimize collective comms in ways orthogonal to ForestColl. TopoOpt [78], Rail-only [77], and BFB [82] optimize the underlying network topology, where ForestColl’s optimality for any topology can be beneficial. C-Cube [17] explores efficient comm on logical trees, such as overlapping reduction and broadcast, but does not mention tree construction. BlueConnect [16] proposes a collective algorithm for single hierarchical switching fabrics but is otherwise inapplicable. Recent works [15, 20, 35, 40, 63, 74] explore prototype hardware/protocol designs for in-network multicast/aggregation under simplistic topologies. ForestColl is compatible with these designs, extending them to more complex topologies. Other works also optimize ML comm through network transport [73], packet scheduling [56, 84], and multi-tenancy [60, 81].

Hybrid Parallelism: A major line of work focuses on designing hybrid parallelism strategies to co-optimize the use of comp, comm, and memory resources. Megatron-LM [49, 68] showcases how to combine data, tensor, and pipeline parallelisms to speed up LLM training. FlexFlow [33] and Alpa [85] propose automated search for hybrid parallelism strategies, with Alpa specifically aiming to minimize comm cost. nnScaler [39] incorporates domain experts into the search process for more parallelization opportunities.

Comp-Comm Overlap: Another line of research aims to enhance the overlap between comp and comm in ML training. Some implementations of parallelisms, such as PyTorch DDP [37], FSDP [83], and Domino [72], exploit overlap opportunities within a single parallelism. More complicated approaches, including CoCoNet [32], Syndicate [43], and Centauri [14], optimize the scheduling of comp and comm operations to achieve overlap in hybrid parallelism. Recent works like CoCoNet [32], [75], T3 [55], and Flux [13] overlap at the finest scale by fusing comp and comm kernels.

ForestColl complements both hybrid parallelism and compcomm overlap. In hybrid parallelism, comm cost plays a pivotal role in overall performance [33, 39, 85]. By speeding up comm, ForestColl alleviates comm bottlenecks and enables more optimizations for comp and memory access. Its adaptability to any topology—including subsets of a topology (§6.2.1)—enables more possibilities for hybrid parallelism. While comp-comm overlap aims to hide comm cost, the massive traffic required by LLMs means that comm cost remains substantial [13, 55, 72, 75]. Besides, resource contention on GPUs (e.g., comp units, memory bandwidth) between comp and comm operations underscores that overlap is not costfree [1, 75]. ForestColl helps reduce the non-overlapped comm cost and enhance comm efficiency in overlap (§6.4).

## C Implementation of Schedule Generation

In this section, we describe our implementation of Forest-Coll’s schedule generation algorithm, focusing on how we parallelize key components to leverage multicore processors. The algorithm is implemented in Java with ∼1100 LOC. For maxflow, we use the push–relabel algorithm [27] provided by JGraphT library [46]. Table 3 shows the breakdown of schedule generation time for 1024-GPU topologies in §6.5.

Table 3: Breakdown of schedule generation time for 1024-GPU topologies in §6.5. Runtimes were measured on a 128-core 2.2GHz CPU.
<table><tr><td rowspan=1 colspan=1>Topology</td><td rowspan=1 colspan=1>OptimalityBinary Search</td><td rowspan=1 colspan=1>Switch NodeRemoval</td><td rowspan=1 colspan=1>Spanning TreeConstruction</td><td rowspan=1 colspan=1>Total Time</td></tr><tr><td rowspan=1 colspan=1>1024-GPU A100</td><td rowspan=1 colspan=1>2.2s</td><td rowspan=1 colspan=1>979s</td><td rowspan=1 colspan=1>1209s</td><td rowspan=1 colspan=1>36.5min</td></tr><tr><td rowspan=1 colspan=1>1024-GPU MI250</td><td rowspan=1 colspan=1>3.8s</td><td rowspan=1 colspan=1>550s</td><td rowspan=1 colspan=1>1708s</td><td rowspan=1 colspan=1>37.7min</td></tr></table>

Optimality binary search is the fastest stage of the schedule generation algorithm. In Algorithm 1, we parallelize the computation of maxflows from node s to each compute node c. With this parallelization, ForestColl can derive the optimal throughput of 1024-GPU topologies within seconds. For switch node removal, we similarly parallelize the computation of γ in Algorithm 2, which also requires independent maxflow computations for each compute node. The runtime of this stage depends on the amount of switches in the network; for example, switch node removal on the A100 topology takes longer than on the MI250 due to the additional NVSwitches.

Parallelizing spanning tree construction is more challenging. The main bottleneck lies in computing µ in Algorithm 4. This step is difficult to parallelize because it requires only a single maxflow computation, and the push–relabel algorithm in JGraphT is not parallelized. The challenge is compounded by the sequential nature of edge additions: for each edge $e _ { i } ,$ we must compute $\mu ,$ decide whether to add or skip $e _ { i } ,$ and then move on to $e _ { i + 1 }$ . As a result, constructing kN spanning trees requires computing $\mu$ for $\Omega ( k N ^ { 2 } )$ times. To address this, we take inspiration from branch prediction. Specifically, thread j speculatively computes $\mu$ for edge $e _ { i + j }$ under the assumption that edges $e _ { i } , \ldots , e _ { i + j - 1 }$ are all added. If all consecutive edges can indeed be added, they are incorporated in the wall-clock time of a single $\mu$ computation. To further accelerate the process, we also assign threads to test subsequent edges under the assumption that $e _ { i }$ is rejected, ensuring that the next eligible edge is immediately available.

## D Minimality-or-Saturation Dilemma

In this section, we discuss why we need a tree-flow schedule instead of an ordinary step schedule to achieve throughput optimality. We show that in certain situations, a tree-flow schedule is the only possible way to achieve optimality. As shown in optimality (⋆), the performance of a topology is bounded by a bottleneck cut $( S ^ { * } , { \overline { { S ^ { * } } } } )$ . Suppose we want to achieve the performance bound given by the bottleneck cut, i.e., $( M / N ) | S ^ { * } \cap V _ { c } | / B _ { G } ^ { + } ( S ^ { * } )$ , then the schedule must satisfy two requirements: (a) the bandwidth of the bottleneck cut, i.e., $B _ { G } ^ { + } ( S ^ { * } )$ , must be saturated at all times, and (b) only the minimum amount of data required, i.e., $( M / N ) | S ^ { * } \cap V _ { c } | ,$ is transmitted through the bottleneck cut.

Consider the switch topology in Figure 15a. The topology has 8 compute nodes and 3 switch nodes. The eight compute nodes are in two boxes. Each box has a switch $\nu _ { 1 } ^ { s }$ or $\nu _ { 2 } ^ { s }$ providing 10b egress/ingress bandwidth for each compute node in the box. The 8 compute nodes are also connected to a global switch $\nu _ { 0 } ^ { s } ,$ providing b egress/ingress bandwidth for each compute node. It is easy to check that the bottleneck cut in this topology is a box cut $S ^ { * } = \{ \nu _ { 1 } ^ { s } , \nu _ { 1 , 1 } ^ { c } , \nu _ { 1 , 2 } ^ { c } , \nu _ { 1 , 3 } ^ { c } , \nu _ { 1 , 4 } ^ { c } \}$ shown in Figure 15b. The cut provides a communication time lower bound of $( M / N ) ( 4 / 4 b )$ . In comparison, a singlecompute-node cut provides a much lower communication time lower bound $( M / N ) ( 1 / 1 1 b )$

Suppose we want to achieve the lower bound by bottleneck cut $S ^ { * }$ . Let C be the last chunk sent through the cut to box

(c)  
![](images/1411e12c8b2d949c8eabc03074c0dc3837372da52415ad3df0ab931371ff1cba.jpg)  
(a)

![](images/44bb846a534a2d5a804275feac7490c11837da33436a9a54609101a4eb4f859e.jpg)

![](images/489126dd00b632cf3d11c65dcd70a6f76fc49362402ff2dafd3a6f75ffb319e0.jpg)

![](images/d87e155cb7477a9882f312d6063e6b9b0d8c4f7ab578850257db69a00394d51a.jpg)  
(d)  
Figure 15: An 8-compute-node switch topology in 2-box setting. The thick links have 10x the bandwidth of the thin ones. Figure (a) shows the original switch topology. Figure (b) shows the bottleneck cut in this topology. Figure (c) shows a spanning tree rooted at $\nu _ { 1 , 1 } ^ { c }$ with switch-node broadcast. Figure (d) shows a suboptimal way of transforming the switch topology into a direct-connect logical topology (resulting in 4x worse optimal performance).

2, and suppose it is sent to $\nu _ { 2 , 1 } ^ { c }$ . The first thing to try is to saturate the bandwidth. It means that the schedule terminates right after C is sent, leaving no idle time for $B _ { G } ^ { + } ( S ^ { * } )$ . Then, at least one of $\nu _ { 2 , 2 } ^ { c } , \nu _ { 2 , 3 } ^ { c } , \nu _ { 2 , 4 } ^ { c }$ must get C directly from box 1 because they have no time to get it from $\nu _ { 2 , 1 } ^ { c }$ . This violates minimality, however, because chunk C got sent through the bottleneck cut at least twice.

Suppose we want to achieve minimality. Then, $\nu _ { 2 , 1 } ^ { c }$ has to broadcast C to $\nu _ { 2 , 2 } ^ { c } , \nu _ { 2 , 3 } ^ { c } , \nu _ { 2 , 4 } ^ { c }$ within the box. However, because C is the last chunk sent through the cut by assumption, the cut bandwidth $B _ { G } ^ { + } ( S ^ { * } )$ is idle during the broadcast. The saturation requirement is violated. Thus, we are in a minimalityor-saturation dilemma that we cannot achieve both at the same time. However, we can do infinitely close by making chunk C infinitesimally small. By doing so, we transmit minimum data required, and we also make the idle time of bottleneck cut close to 0. In step schedule, one always needs to specify C as a fixed fraction of the total data, so it is impossible to achieve optimality in such a case. In contrast, the size of one send/recv can be arbitrarily small in tree-flow schedule. Therefore, a tree-flow schedule is the only way to achieve throughput optimality.

## E Algorithm Design

Let $G { = } ( V { = } V _ { s } \cup V _ { c } , E )$ be an arbitrary network topology. We will compute an allgather schedule that reaches the optimal communication time (⋆). We make two trivial assumptions about the topology: (a) all link bandwidths are integers and (b) G is Eulerian, i.e., the total egress bandwidth equals the total ingress bandwidth for any node. For (a), when bandwidths are rational numbers, one can always scale them up to become integers. For (b), we use $B _ { G } ^ { + } ( \nu )$ and $B _ { G } ^ { - } ( \nu )$ to denote the total egress and ingress bandwidth of node v respectively. Since G is Eulerian, we have $B _ { G } ^ { + } ( \nu ) = B _ { G } ^ { - } ( \nu )$ for all $\nu \in V$ and, consequently, $B _ { G } ^ { + } ( S ) = B _ { G } ^ { - } ( { \bar { S } } )$ for any $S \subseteq V$

In summary, the algorithm contains three parts:

• §E.1: Conduct a binary search to compute the optimal communication time (⋆). The binary search uses a network flow based oracle to test if a certain value is $\geq \mathbf { o r } <$ than the true value of optimality (⋆).

• §E.2: Transform the switch topology into a direct-connect logical topology by using edge splitting to remove switch nodes. The transformation is done without compromising optimal performance. This part can be skipped if the input topology is already direct-connect.

• §E.3: Construct spanning trees in direct-connect topology to achieve optimal performance. These spanning trees can then be mapped back to the original topology by reversing edge splitting, which determines the routing of communications between compute nodes.

The algorithm design is centered on earlier graph theoretical results on constructing edge-disjoint out-trees in directed graph [7, 8, 21, 64, 69]. A key observation leading to this algorithm is that given a set ofout-trees, there are at most U out-trees congested on any edge of G, if and only if, the set of out-trees is edge-disjoint in a multigraph topology obtained by duplicating each ofG’s edges U times.

Another core design of our algorithm relies on edge splitting, also a technique from graph theory [7, 22, 31]. It is used to transform the switch topology into a direct-connect topology so that one can construct compute-node-only spanning trees. Previous works such as TACCL [66] and TACOS [80] attempt to do this by “unwinding” switch topologies into predefined logical topologies, such as rings. However, their transformations often result in a loss of performance compared to the original switch topology. For example, the previous works may unwind all switches in Figure 15a into rings, resulting in Figure 15d. However, it makes the bottleneck cut S<sup>∗</sup> worse in that the egress bandwidth of S<sup>∗</sup> becomes b instead of 4b, causing the optimality (⋆) to be $( M / N ) ( 4 / b )$ (4x worse). In contrast, our edge splitting strategically removes switch nodes without sacrificing any overall performance. Our transformation generates a direct-connect topology in Figure 16b, which has the same optimality as Figure 15a.

In this paper, we make extensive use of network flow between different pairs of nodes. For any flow network D, we use $F ( x , y ; D )$ to denote the value of maxflow from x to y in D. For disjoint $A , B ,$ , let $c ( A , B ; D )$ be the total capacity from A to B in D. By min-cut theorem, $F ( x , y ; D ) \leq c ( A , \bar { A } ; D )$ if $x \in A , y \in { \bar { A } }$ , and there exists an x-y cut $( A ^ { * } , { \overline { { A ^ { * } } } } )$ that $F ( x , y ; D ) = c ( A ^ { * } , \overline { { A ^ { * } } } ; D )$

## E.1 Optimality Binary Search

In this section, we will show a way to compute the optimality (⋆). Let $\{ b _ { e } \} _ { e \in E }$ be the link bandwidths of G. By assumption, $\{ b _ { e } \} _ { e \in E }$ are in $\mathbb { Z } _ { + }$ and represented as capacities of edges in $G .$ For any $x \in \mathbb { Q }$ , we define $\vec { G } _ { x }$ to be the flow network that (a) a source node s is added and (b) an edge $( s , u )$ is added with capacity x for every vertex $u \in V _ { c }$ . Now, we have the following theorem:

Theorem 1. mi $1 _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x } ) \geq | V _ { c } | x i f$ and only $i f 1 / x \geq$ max<sub>S⊂</sub> $\cdot v , s \textcircled { \mathscr { P } } v _ { c }  | S \cap V _ { c } | / B _ { G } ^ { + } ( S )$

The implication of Theorem 1 is that we can do a binary search to get 1/x<sup>∗</sup> = max<sub>S⊂V,S̸⊇V</sub> $| S \cap V _ { c } | / B _ { G } ^ { + } ( S )$ . The following initial range is trivial

$$
\frac { N - 1 } { \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) } \leq \operatorname* { m a x } _ { S \subset V , S \not \geq V _ { c } } \frac { | S \cap V _ { c } | } { B _ { G } ^ { + } ( S ) } \leq N - 1 .
$$

The lower bound corresponds to a partition containing all nodes except the compute node with minimum ingress bandwidth. The upper bound is due to the fact that $| S \cap V _ { c } | \le N - 1$ and $B _ { G } ^ { + } ( S ) \geq 1$ . Starting with the initial range, one can then continuously test if min $_ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x } ) \geq | V _ { c } | x$ for some midpoint x to do a binary search. To find the exact $1 / x ^ { * }$ , let $S ^ { * } =$ $\mathrm { a r g m a x } _ { S C V , S \mathcal { D } V _ { c } } | S \cap V _ { c } | / B _ { G } ^ { + } ( S )$ , then $1 / x ^ { * }$ equals a fractional number with $B _ { G } ^ { + } ( S ^ { * } )$ as its denominator. Observe that $| S ^ { * } \cap$ $V _ { c } | \le N - 1$ and $\begin{array} { r } { | S ^ { * } \cap V _ { c } | / B _ { G } ^ { + } ( S ^ { * } ) \geq ( N - 1 ) / \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) , } \end{array}$ so $B _ { G } ^ { + } ( S ^ { * } ) \leq \mathrm { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu )$ . Therefore, the denominator of $1 / x ^ { * }$ is bounded by min $\nu \in V _ { c } B _ { G } ^ { - } ( \nu )$ . Now, we use the following proposition: Given two unequal fractional numbers $a / b$ and $c / d$ with $a , b , c , d \in \mathbb { Z } _ { + }$ , if denominators $b , d \leq X$ for some $X \in \mathbb { Z } _ { + }$ , then $| a / b - c / d | \geq 1 / X ^ { 2 }$ The proposition implies that if $1 / x ^ { * } = a / b$ for some $b \leq$ min $\phantom { } _ { \kappa \kappa } B _ { G } ^ { - } ( \nu )$ , then any $c / d \neq 1 / x ^ { * }$ with $d \leq \mathrm { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu )$ satisfies $| c / d - 1 / x ^ { * } | \geq$ $1 / \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) ^ { 2 }$ Thus, one can run binary search until the range is smaller than $1 / \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) ^ { 2 }$ Then, $1 / x ^ { * }$ can be computed exactly by finding the fractional number closest to the midpoint with a denominator not exceeding $\mathrm { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu )$ . This can be done with the continued fraction algorithm or a simple brute-force search if $\mathrm { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu )$ is not astronomical.

At this point, we have already known the optimality of communication time given a topology G. For the remainder of this section, we will show that there exists a family of spanning trees that achieves this optimality. First of all, we have assumed that $\vec { G } \cdot \mathrm { \nabla }$ links have the set of bandwidths $\{ b _ { e } \} _ { e \in E }$ For the simplicity of notation, we use $G ( \{ c _ { e } \} )$ to denote the same topology as G but with the set of bandwidths $\{ c _ { e } \} _ { e \in E }$ instead. $\vec { G } _ { x } ( \{ c _ { e } \} )$ is also defined accordingly. When $\{ c _ { e } \} _ { e \in E }$ are integers, we say a family of out-trees F is edge-disjoint in $G ( \{ c _ { e } \} )$ if the number of trees using any edge $e \in E$ is less than or equal to $c _ { e } , \mathrm { i . e . , } \sum _ { T \in \mathcal { F } } \mathbb { I } [ e \in T ] \leq c _ { e }$ for all $e \in E$ The intuition behind this edge-disjointness is that the integer capacity $c _ { e }$ represents the number ofmultiedgesfrom the tail to the head ofe.

Now, we find $U \in \mathbb { Q } , k \in \mathbb { N }$ such that $U / k = 1 / x ^ { * }$ and $U b _ { e } \in \mathbb { Z } _ { + }$ for all $e \in E$ . For simplicity of schedule, we want k to be as small as possible. The following proposition shows how to find such $U , k \colon$ Given $\{ b _ { e } \} _ { e \in E } \subset \mathbb { Z } .$ <sub>+</sub> and $1 / x ^ { * } \in \mathbb { Q }$ let $p / q$ be the simplest fractional representation of $1 / x ^ { * }$ , i.e., $p / q = 1 / x ^ { * }$ and $\operatorname* { g c d } ( p , q ) = 1$ . Suppose $k \in \mathbb N$ is the smallest such that there exists $U \in \mathbb { Q }$ satisfying $U / k = 1 / x ^ { * }$ and $U b _ { e } \in$ $\mathbb { Z } _ { + }$ for all $e \in E$ , then $U = p / \operatorname* { g c d } ( q , \{ b _ { e } \} _ { e \in E } )$ and $k = U x ^ { * }$ In Figure 15a’s example, we have $1 / x ^ { * } = | S ^ { * } \cap V _ { c } | / B _ { G } ^ { + } ( S ^ { * } ) =$ $4 / 4 b = 1 / b$ and thus $U = 1 / b , k = 1$

Consider the digraph $G ( \{ U b _ { e } \} )$ . Each edge of $G ( \{ U b _ { e } \} )$ has integer capacity. We will show that there exists a family of edge-disjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ( \{ U b _ { e } \} )$ with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq V _ { c }$ . Here, $[ \dot { k } ] = \{ 1 , 2 , \dots , k \}$ and $\mathcal { V } ( T _ { u , i } )$ denotes the vertex set of $T _ { u , i }$ . We use the following theorem proven by Bang-Jensen et al. [7]:

Theorem 2 (Bang-Jensen et al. [7]). Let $D = \left( V , E \right)$ be a digraph with a special node s called a root, and let $T ^ { \prime } =$ $\{ \nu | \nu \in V - s , d ^ { - } ( \nu ) < d ^ { + } ( \nu ) \}$ . Assume that $\lambda ( s , \nu ; D ) \ge n ( \ge$ 1) for all $\nu \in T ^ { \prime }$ . Then there is a family F of n edge-disjoint out-trees rooted at s so that every $\nu \in V$ belongs to at least min $( n , \lambda ( s , \nu ; D ) )$ members of $\mathcal { F }$ .

Because we see integer capacity as the number of multiedges, here, the total in-degree $d ^ { - } ( \nu )$ and out-degree $d ^ { + } ( \nu )$ are simply the total ingress and egress capacity of v in $G ( \{ U b _ { e } \} ) . \ \lambda ( x , y ; D )$ denotes the edge-connectivity from x to y in $\begin{array} { r } { D , { \mathrm { i . e . , } } \lambda ( x , y ; D ) = \operatorname* { m i n } _ { x \in A , v \in \bar { A } } c ( A , \bar { A } ; D ) } \end{array}$ . By min-cut theorem, $\lambda ( x , y ; D )$ is also equal to the maxflow from x to y. Theorem 2 leads to the following:

Theorem 3. Given an integer-capacity Eulerian digraph $D = ( V _ { s } \cup V _ { c } , E )$ and $k \in \mathbb { N } ,$ , there exists a family of edgedisjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in D with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq V _ { c }$ if and only if mi $\mathsf { 1 } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k .$

Consider the flow network $\vec { G } _ { k } ( \{ U b _ { e } \} )$ . It is trivial to see that each edge in $\vec { G } _ { k } ( \{ U b _ { e } \} )$ has exactly U times the capacity as in ${ \vec { G } } _ { x ^ { * } }$ , including the edges incident from s. Thus, we have

$$
\begin{array} { l } { \displaystyle \operatorname* { m i n } _ { \nu \in V _ { c } } F \big ( s , \nu ; \vec { G } _ { k } ( \{ U b _ { e } \} ) \big ) = U \cdot \operatorname* { m i n } _ { \nu \in V _ { c } } F \big ( s , \nu ; \vec { G } _ { x ^ { * } } \big ) } \\ { \displaystyle \geq U \cdot | V _ { c } | x ^ { * } } \\ { \displaystyle = | V _ { c } | k . } \end{array}
$$

By Theorem $^ { 3 , }$ there exists a family of edge-disjoint outtrees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ( \{ U b _ { e } \} )$ with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq V _ { c }$ . Observe that for any edge $e \in E$ , at most $U b _ { e }$

Algorithm 3: Remove Switch Nodes   
Input: Integer-capacity Eulerian digraph $D = ( V _ { s } \cup V _ { c } , E )$   
and $\bar { k } \in \mathbb { N } .$   
Output: Direct-connect digraph $D ^ { * } = \left( V _ { c } , E ^ { * } \right)$ and path   
recovery table routing.   
begin   
Initialize table routing   
foreach switch node $w \in V _ { s }$ do   
foreach egress edge $f = \left( w , t \right) \in E$ do   
foreach ingress edge $e = ( u , w ) \in E$ do   
Compute γ as in (1).   
i $\vdots \gamma > 0$ then   
Decrease $f \mathbf { \hat { s } }$ and e’s capacity by γ. Remove e if   
its capacity reaches 0.   
Increase capacity of $\scriptstyle ( u , t )$ by γ. Add the edge if   
$( u , t ) \notin E .$   
routing $\vert [ ( u , t ) ] [ w ]  \mathsf { r o u t i n g } [ ( u , t ) ] [ w ] + \gamma$   
if $f \mathbf { \hat { s } }$ capacity reaches 0 then break   
// Edge f should have $\boldsymbol { \theta }$ capacity at this point.   
Remove edge f from D.   
// Node w should be isolated at this point.   
Remove node w from D.   
return the latest D as $D ^ { * }$ and table routing

number of trees from $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ use edge e. For allgather, we make each tree broadcast $1 / k$ of the root’s data shard, then the communication time is

$$
\begin{array} { r l } & { T _ { \mathrm { c o m m } } \leq \displaystyle \operatorname* { m a x } _ { e \in E } \frac { M } { N k } \cdot \frac { U b _ { e } } { b _ { e } } = \frac { M } { N } \cdot \frac { U } { k } } \\ & { \qquad = \displaystyle \frac { M } { N } \cdot \frac { 1 } { x ^ { * } } = \frac { M } { N } \operatorname* { m a x } _ { S \subset V , S \geq V _ { c } } \frac { | S \cap V _ { c } | } { B _ { G } ^ { + } ( S ) } } \end{array}
$$

reaching the optimality (⋆) given topology G.

At this point, one may be tempted to construct and use $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ to perform allgather. However, because $T _ { u , i }$ can be an arbitrary tree in $G ( \{ U b _ { e } \} )$ ), it may force switch nodes to broadcast like $\nu _ { 0 } ^ { s } , \nu _ { 1 } ^ { s }$ in Figure 15c. In the following section, we introduce a way to remove switch nodes from $G ( \{ U b _ { e } \} )$ , while preserving the existence of out-trees with the same communication time. Afterward, we construct out-trees in the compute-node-only topology and map the communications back to $G ( \{ U b _ { e } \} )$ . This yields a schedule that achieves the same optimal performance but avoids switch-node broadcast.

## E.2 Edge Splitting

To remove the switch nodes from $G ( \{ U b _ { e } \} )$ , we apply a technique called edge splitting. Consider a vertex w and two incident edges $( u , w ) , ( w , t )$ . The operation of edge splitting is to replace $( u , w ) , ( w , t )$ by a direct edge $\scriptstyle ( u , t )$ while maintaining edge-connectivities in the graph. In our context, w is a switch node. We continuously split off one capacity of an incoming edge to w and one capacity of an outgoing edge from w until w is isolated and can be removed from the graph. Because the edge-connectivities are maintained, we are able to show that $\begin{array} { r } { \operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { k } ( \{ U b _ { e } \} ) ) \geq | V _ { c } | k } \end{array}$ is maintained in the process. Thus, by Theorem 3, the existence of spanning trees with the same optimal performance is also preserved.

We start with the following theorem from Bang-Jensen et al. [7]. The theorem was originally proven by Frank [22] and Jackson [31].

Theorem 4 (Bang-Jensen et al. [7]). Let $D = \left( V + w , E \right)$ be a directed Eulerian graph, that $i s , d ^ { - } ( x ) = d ^ { + } ( x ) f o r$ every node x of D. Then, for every edge $f = ( w , t )$ there is an edge $\boldsymbol { e } = \left( u , w \right)$ such that $\lambda ( x , y ; D ^ { e f } ) = \lambda ( x , y ; D )$ for every $x , y \in V ,$ where $D ^ { e f }$ is the resulting graph obtained by splitting $o f e$ and f in D.

In our case, we are only concerned with edge-connectivity from s. We allow $\lambda ( x , y ; D ^ { e f } ) \neq \lambda ( x , y ; D )$ as long as min $\begin{array} { r } { { \ L } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ^ { e f } ) = \operatorname* { m i n } _ { \nu \in V _ { c } } \lambda ( s , \nu ; \vec { D } _ { k } ^ { e f } ) \geq | V _ { c } | } \end{array}$ k holds after splitting. Theorem 4 is used to derive the following theorem:

Theorem 5. Given an integer-capacity Eulerian digraph $D = ( V _ { s } \cup V _ { c } , E )$ and $k \in \mathbb N$ with min $\mathsf { i } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k _ { \mathrm { ~ } }$ for every edge $f = ( w , t ) \ ( w \in V _ { s } )$ there is an $e d g e \ e = ( u , w )$ such that min $_ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ^ { e f } ) \geq | V _ { c } | k .$

Note that here, f and e each represent one of the multiedges (or one capacity) between $w , t$ and $u , w ,$ respectively. Observe that edge splitting does not affect a graph being Eulerian. Thus, in $G ( \{ U b _ { e } \} )$ , we can iteratively replace edges $e = ( u , w ) , f = ( w , t )$ by $\left( u , t \right)$ for each switch node $w \in V _ { s } ,$ while maintaining mi $\ L _ { 1 _ { \nu \in V _ { c } } } F ( s , \nu ; \vec { G } _ { k } ^ { e f } ( \{ U b _ { e } \} ) ) \geq | V _ { c } | k $ . The resulting graph will have all nodes in $V _ { s }$ isolated. By removing $V _ { s } ,$ we get a graph $G ^ { * } = \left( V _ { c } , E ^ { * } \right)$ having compute nodes only. Because of Theorem $^ { 3 , }$ there exists a family of edge-disjoint out-trees in $G ^ { * }$ that achieves the same optimal performance.

While one can split off one capacity of $( u , w ) , ( w , t )$ at a time, this becomes inefficient if the capacities of edges are large. Here, we introduce a way to split off $( u , w ) , ( w , t )$ by maximum capacity at once. Given edges $( u , w ) , ( w , t ) \in E$ we construct a flow network $\widehat { D } _ { ( u , w ) , \nu }$ from $\vec { D } _ { k }$ for each $\nu \in$ $V _ { c }$ that $\widehat { D } _ { ( u , w ) , \nu }$ connects $( u , s ) , ( u , t ) , ( \nu , w )$ with ∞ capacity. Similarly, we construct a flow network $\widehat { D } _ { ( w , t ) , \nu }$ that connects $( w , s ) , ( u , t ) , ( \nu , t )$ with ∞ capacity.

Theorem 6. Given an integer-capacity Eulerian digraph $D = \left( V _ { s } \cup V _ { c } , E \right)$ and k∈N with mi $\mathsf { \iota } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k ,$ , the maximum capacity that $e = ( u , w ) , f = ( w , t )$ can be split off with the resulting graph $D ^ { e f }$ satisfying min $_ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ^ { e f } ) \geq$ $| V _ { c } | k$ is

$$
\begin{array} { r l } & { \gamma = \operatorname* { m i n } \bigg \{ c ( u , w ; D ) ~ , ~ c ( w , t ; D ) ~ , } \\ & { \qquad \underset { { \nu \in { \cal V } _ { c } } } { \operatorname* { m i n } } F ( u , w ; \widehat { D } _ { ( u , w ) , \nu } ) - | V _ { c } | k ~ , } \\ & { \qquad \underset { { \nu \in { \cal V } _ { c } } } { \operatorname* { m i n } } F ( w , t ; \widehat { D } _ { ( w , t ) , \nu } ) - | V _ { c } | k \bigg \} . } \end{array}\tag{1}
$$

Based on Theorem $^ { 6 , }$ we are able to develop Algorithm 3. Note that the runtime of Algorithm 3 does not depend on the capacities of the digraph. One should also note that we update a table routing while splitting. After edge splitting, we are ready to construct spanning trees that only use compute nodes for broadcast. routing is then used to convert the spanning trees back to paths in G that use switch nodes for send/receive between compute nodes.

![](images/5380dfcdd1191a12513b1742abfa616661dd08697ad4c3cebfc68feb1747ea8d.jpg)  
(a)

![](images/6e04afcab2d361a53346b95dd8ed9b193dc09d5984497dcd999711a0e57a540a.jpg)  
(b)

Figure 16: Different stages of the topology in schedule construction. Figure (a) shows the topology of $G ( \{ U b _ { e } \} )$ . Note that the link capacities no longer have b as a multiplier. Figure (b) shows the topology $G ^ { * }$ after edge splitting removes all switch nodes. Figure (c) shows a spanning tree constructed in G<sup>∗</sup>. Figure (d) shows the routings in G corresponding to the spanning tree.  
(c)  
![](images/ba690c620ba8193a5213630ac183373d4c63d9a60ac301174d44fbe242e170d5.jpg)  
(d)

![](images/227f49344f97cdf59d42187c07eac14a7e7bad3bfc6021e6d059f1fa78893e21.jpg)

Algorithm 4: Spanning Tree Construction   
Input: Integer-capacity digraph $D ^ { * } = \left( V _ { c } , E ^ { * } \right)$ and $k \in \mathbb { N } .$   
Output: Spanning tree $\left( R _ { u , i } ^ { - } , \mathbf { \hat { \mathcal { F } } } ( R _ { u , i } ) \right)$ for each   
$\mathsf { i } \stackrel { \cdot } { \in } V _ { c } , i \stackrel { \cdot } { \in } [ n _ { u } ] .$ . Subgraph $( R _ { u , i } , \mathcal { E } ( R _ { u , i } ) ) \mathrm { s }$ satisfy   
$\forall u \in V _ { c } : \textstyle \sum _ { i = 1 } ^ { n _ { u } } m ( R _ { u , i } ) = k$ and   
$\forall e \in \bar { E ^ { * } } : \overline { { \sum } } \overline { { \left\{ m ( R _ { u , i } ) \right\} } } \mid e \in \mathcal { Z } ( R _ { u , i } ) \} \leq c ( e ; D ^ { * } ) .$   
begin   
Initialize $R _ { u , 1 } = \{ u \} , \mathcal { Z } ( R _ { u , 1 } ) = 0 , m ( R _ { u , 1 } ) = k , n _ { u } = 1$ for   
all $u \in V _ { c } .$   
Initialize $g ( e ) = c ( e ; D ^ { * } )$ for all $e \in E ^ { * }$   
while there exists $R _ { u , i } \neq V _ { c }$ do   
while $R _ { u , i } \neq V _ { c }$ do   
Pick an edge (x,y) in $D ^ { * }$ that $x \in R _ { u , i } , y \notin R _ { u , i } .$   
Compute µ as in (4).   
i $: \mu = 0$ then continue   
$\mathbf { i f } \mu < m ( R _ { u , i } )$ then   
$n _ { u } \gets n _ { u } + 1$   
Create a new copy $R _ { u , n _ { u } } = R _ { u , i } , \mathcal { Z } ( R _ { u , n _ { u } } ) =$   
$\mathcal { Z } ( R _ { u , i } ) , m ( R _ { u , n _ { u } } ) = \ddot { m ( R _ { u , i } ) } - \mu .$   
$m ( R _ { u , i } ) \gets \mu$   
$\dot { \mathcal { Z } } ( R _ { u , i } ) \gets \mathcal { Z } ( R _ { u , i } ) + ( x , y )$   
$R _ { u , i } \gets { } R _ { u , i } + \dot { y } $   
$g ( x , y ) \gets g ( x , y ) - \mu .$   
Remove (x, y) if g(x, y) reaches 0.

Figure 16 gives an example of edge splitting. In Figure 16a, within each box $i \in \{ 1 , 2 \}$ , we split off 10 capacity of $( \nu _ { i , j } ^ { c } , \nu _ { i } ^ { s } ) , ( \nu _ { i } ^ { s } , \nu _ { i , ( j \mathrm { m o d } 4 ) + 1 } ^ { c } )$ for $j = 1 , 2 , 3 , 4$ to form a ring topology. Across boxes, we split off 1 capacity of $( \nu _ { i , j } ^ { c } , \nu _ { 0 } ^ { s } ) , ( \nu _ { 0 } ^ { s } , \nu _ { ( i \bmod 2 ) + 1 , j } ^ { c } )$ for $j = 1 , 2 , 3 , 4 .$ The resulting topology Figure 16b has compute nodes only, and the op timal communication time is still $( M / N ) ( 4 / 4 b )$ if bandwidth multiplier b is added.

## E.3 Spanning Tree Construction

At this point, we have a digraph $G ^ { * } = \left( V _ { c } , E ^ { * } \right)$ with only compute nodes. In this section, we construct k out-trees from every node that span all nodes $V _ { c }$ in $G ^ { * }$ . We start by showing the existence of spanning trees with the following theorem in Tarjan [69]. The theorem was originally proven by Edmonds [21].

Theorem 7 (Tarjan [69]). For any integer-capacity digraph $D = \left( V , E \right)$ and any sets $R _ { i } \subseteq V , i \in [ k ]$ , there exist k edgedisjoint spanning out-trees $T _ { i } , i \in [ k ]$ , rooted respectively at $R _ { i } ,$ ifand only iffor every $S \neq V$

$$
c ( S , \bar { S } ; D ) \geq | \{ i \mid R _ { i } \subseteq S \} | .\tag{2}
$$

A spanning out-tree is rooted at $R _ { i }$ if for every $\nu \in V - R _ { i } .$ there is exactly one directed path from a vertex in $R _ { i }$ to v within the acyclic subgraph of out-tree. To see there exists a family of edge-disjoint spanning out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ^ { * }$ , observe that each $T _ { u , i }$ is rooted at ${ \cal { R } } _ { u , i } = \{ u \}$ , so $| \{ ( u , i ) \mid R _ { u , i } \subseteq S \} | = | S | k$ for any $S \subset V _ { c } , S \neq V _ { c }$ . We show the following theorem:

Theorem 8. Given an integer-capacity digraph $D = \left( V _ { c } , E \right)$ and $k \in \mathbb { N } , c ( S , { \bar { S } } ; D ) \geq | S | k _ { \cdot }$ for all $S \subset V _ { c } , S \neq V _ { c }$ if and only ${ i f \mathrm { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k }$

Since we ensured min $_ { \cdot \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { k } ^ { * } ) \geq | V _ { c } | k$ , condition (2) is satisfied. Spanning tree construction essentially involves iteratively expanding each $R _ { u , i } = \mathcal { V } ( T _ { u , i } )$ from $\{ u \}$ to $V _ { c }$ by adding edges to $T _ { u , i }$ , while maintaining condition (2). Tarjan [69] has proposed such an algorithm. For each $T _ { u , i }$ , the algorithm continuously finds an edge (x,y) with $x \in R _ { u , i } , y \notin R _ { u , i }$ that adding this edge to $T _ { u , i }$ does not violate (2). It is proven that such an edge is guaranteed to exist. However, the runtime of the algorithm quadratically depends on the total number of spanning trees, i.e., Nk in our case. This becomes problematic when k is large, as k can get up to min<sub>v∈V</sub> $B _ { G } ^ { - } ( \nu ) / \operatorname* { g c d } ( \{ b _ { e } \} _ { e \in E } )$ . Fortunately, Bérczi & Frank [8] have proposed a strongly polynomial time algorithm based on Schrijver [64]. The runtime of the algorithm does not depend on k at all. In particular, the following theorem has been shown:

(b)

Theorem 9 (Bérczi & Frank [8]). Let $D / = \left( V , E \right)$ be a digraph, $g : E \to \mathbb { Z } _ { + }$ a capacity function, $\mathcal { R } = \{ R _ { 1 } , \ldots , R _ { n } \}$ a list of root-sets, ${ \mathcal { U } } = \{ U _ { 1 } , \ldots , U _ { n } \}$ a set ofconvex sets with $R _ { i } \subseteq U _ { i }$ and m $: { \mathcal { R } } \to \mathbb { Z } _ { + }$ a demand function. There is a strongly polynomial time algorithm that finds (if there exist) $m ( \mathcal { R } )$ out-trees so that $m ( R _ { i } )$ of them are spanning $U _ { i }$ with root-set $R _ { i }$ and each edge $e \in E$ is contained in at most g(e) out-trees.

In our context, we start with $\mathcal { R } = \{ R _ { u } \ | \ u \in V _ { c } \}$ and $R _ { u } =$ $\{ u \} , U _ { u } = V _ { c } , m ( R _ { u } ) = k .$ . We define $\mathcal { E } ( R _ { i } )$ to be the edge set of the $m ( R _ { i } )$ out-trees corresponding to $R _ { i } .$ , so $\mathcal { L } ( R _ { u } ) = \emptyset$ is initialized. Given $\mathcal { R } = \{ R _ { 1 } , \ldots , R _ { n } \}$ , we pick an $R _ { i } \neq V _ { c } ,$ , say $R _ { 1 }$ . Then, we find an edge $( x , y )$ such that $x \in R _ { 1 } , y \notin R _ { 1 }$ and $( x , y )$ can be added to $\mu : 0 < \mu \leq \operatorname* { m i n } \{ g ( x , y ) , m ( R _ { 1 } ) \}$ copies of the $m ( R _ { 1 } )$ out-trees without violating (2). If $\mu = m ( R _ { 1 } )$ then we directly add $( x , y )$ to $\mathcal { E } ( R _ { 1 } )$ and $R _ { 1 } = R _ { 1 } + y$ . If $\mu < m ( R _ { 1 } )$ , then we add a copy $R _ { n + 1 }$ of $R _ { 1 }$ that $\textstyle { \mathcal { E } } ( R _ { n + 1 } ) =$ $\operatorname { \mathcal { Z } } ( R _ { 1 } ) , m ( R _ { n + 1 } ) = m ( R _ { 1 } ) - \mu .$ We revise $m ( R _ { 1 } )$ to $\mu ,$ add $( x , y )$ to $\mathcal { E } ( R _ { 1 } )$ , and $R _ { 1 } = R _ { 1 } + y .$ . Finally, we update $g ( x , y ) =$ $g ( x , y ) - \mu$ . Now, given $\mathcal { R } = \{ R _ { 1 } , . . . , R _ { n + 1 } \}$ , we can apply the step repeatedly until $R _ { i } = V _ { c }$ for all $R _ { i } \in \mathcal { R }$ . According to Bérczi & Frank [8], µ is defined as follows:

$$
\begin{array} { r l } & { \mu = \operatorname* { m i n } \left\{ g ( x , y ) , m ( R _ { 1 } ) , \right. } \\ & { \qquad \left. \operatorname* { m i n } \{ c ( S , \bar { S } ; D ) - p ( S ; D ) : x \in S , y \in \bar { S } , R _ { 1 } \not \subseteq S \} \right\} } \end{array}\tag{3}
$$

where $p ( S ; D ) = \Sigma \{ m ( R _ { i } ) \ | \ R _ { i } \subseteq S \}$ Neither Bérczi & Frank [8] nor Schrijver [64] explicitly mentioned how to compute µ in polynomial time. Therefore, we describe a method for doing so. We construct a flow network D such that (a) a node $s _ { i }$ is added for each $R _ { i }$ except i = 1, (b) connect x to each $s _ { i }$ with capacity m(R<sub>i</sub>), and (c) connect each s<sub>i</sub> to every vertex in $R _ { i }$ with ∞ capacity. We then show the following result:

Theorem 10. For any edge $( x , y )$ in D with $x \in R _ { 1 } , y \notin R _ { 1 }$

$$
\begin{array} { r } { \mu = \operatorname* { m i n } \left\{ g ( x , y ) , m ( R _ { 1 } ) , F ( x , y ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) \right\} . } \end{array}\tag{4}
$$

Thus, µ can be calculated by computing a single maxflow from x to y in D. The complete algorithm is described in Algorithm 4. The resulting $\mathcal { R }$ can be indexed as $\mathcal { R } =$ $\textstyle \bigcup _ { u \in V _ { c } } \left\{ R _ { u , 1 } , \dotsc , R _ { u , n _ { u } } \right\}$ , where $R _ { u , i }$ corresponds to $m ( R _ { u , i } )$ number of identical out-trees rooted at u and specified by edge set $\mathcal { E } ( R _ { u , i } )$ . We have $\begin{array} { r } { \sum _ { i = 1 } ^ { n _ { u } } m ( R _ { u , i } ) = k } \end{array}$ for all u. Thus, R can be decomposed into $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ . However, since all spanning trees within $R _ { u , i }$ are identical, the allgather schedule can simply be specified in terms of $\mathcal { E } ( R _ { u , i } )$ and $m ( R _ { u , i } )$ ).

After construction, we have edge-disjoint spanning trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ^ { * }$ . Each of the edge $\left( u , \nu \right)$ in $T _ { u , i }$ may correspond to a path $u \to w _ { 1 } \to \dots \to w _ { n } \to \nu$ in G with $w _ { 1 } , \ldots , w _ { n }$ being switch nodes. In other words, edges in $T _ { u , i }$ only specify the source and destination of send/recv between compute nodes. Thus, one needs to use the routing in Algorithm 3 to recover the paths in G. For any edge $\left( u , t \right)$ in $G ^ { * }$ routing[(u,t)][w] denotes the amount of capacity from u to t that is going through $( u , w ) , ( w , t )$ . It should be noted that routing may be recursive, meaning that $( u , w ) , ( w , t )$ may also go through some other switches. Because each capacity of $\left( u , t \right)$ corresponds to one capacity of a path from u to t in G, the resulting schedule in G has the same performance in $G ^ { * }$ , achieving the optimal performance (⋆).

![](images/b4c880feaf0d88d1abc035fc5a0e1c931a9f9661f5791f367befa5214c91c967.jpg)

![](images/ad9f0eaba328b5b76f884e693484a839a52041d58da7217d2392c02bd901290f.jpg)  
(a)  
Figure 17: The auxiliary network for fixed-k binary search. (a) shows the original topology. (b) shows the auxiliary network ForestColl uses to binary search for the optimal y (the bandwidth utilized by each tree) given a fixed k (the number of trees rooted at each compute node).

In Figure 16’s example, we construct a spanning tree like 16c for each compute node. By reversing the edge splitting with routing, the spanning tree becomes the schedule in 16d. Note that the corresponding schedule of a spanning tree in $G ^ { * }$ is not necessarily a tree in G. For example, the schedule in 16d visits switches $\nu _ { 1 } ^ { s } , \nu _ { 2 } ^ { s }$ multiple times. By reversing the edge splitting for all spanning trees, we obtain a complete allgather schedule that achieves the optimal communication time of $( M / N ) ( 4 / 4 b )$ .

One may be tempted to devise a way to construct spanning trees with low heights. This has numerous benefits such as lower latency at small data sizes and better convergence towards optimality. Although there is indeed potential progress to be made in this direction, constructing edge-disjoint spanning trees of minimum height has already been proven to be an NP-complete problem [9].

## E.4 Fixed-k Optimality

A potential problem of our schedule is that $k ,$ the number of spanning trees per root, depends linearly on link bandwidths, potentially reaching up to min $\nu { \in } V _ { c } B _ { G } ^ { - } ( \nu ) / \operatorname* { g c d } ( \{ b _ { e } \} _ { e \in E } )$ . Although the runtime of spanning tree construction does not depend on k, in practice, one may want to reduce k to simplify the schedule. In this section, we offer a way to construct a schedule with the best possible performance for a fixed k. We start with the following theorem:

Theorem 11. Given $U \in \mathbb { R } _ { + }$ and $k \in \mathbb { N } ,$ , afamily ofout-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq V _ { c }$ achieves $\begin{array} { r } { \frac { M } { N k } \cdot U } \end{array}$ communication time ifand only ifit is edge-disjoint in ${ \overrightarrow { G } } ( \{ \lfloor U b _ { e } \rfloor \} _ { e \in E } )$

To test the existence of edge disjoint $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ( \{ | U b _ { e } | \} _ { e \in E } )$ , by Theorem 3, we can simply test whether

Algorithm 5: Fixed-k Binary Search   
Input: A directed graph $G = ( V _ { s } \cup V _ { c } , E )$ and $k ,$ the number   
of trees rooted at each compute node.   
Output: $y ^ { * }$ , the maximum bandwidth of each tree.   
begin   
$\begin{array} { r } { l  \frac { ( N - 1 ) k } { \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) } } \end{array}$ // a lower bound $o f { \frac { 1 } { y ^ { * } } }$   
$r  ( N - 1 ) k$ // an upper bound of $\cdot \ 1$   
while $r - l \geq 1 /$ max $\cdot e \in E ^ { b _ { e } ^ { 2 } }$ do   
$\textstyle { \frac { 1 } { y } } \gets ( l + r ) / 2$   
Add node s to $G .$   
foreach compute node $c \in V _ { c }$ do   
Add an edge from s to c with capacity $k .$   
foreach link $e \in E$ with bandwidth $\bar { b } _ { e }$ do   
Adjust the capacity of e to $\lfloor b _ { e } / y \rfloor$   
if the maxflow from s to each $c \in V _ { c }$ is Nk then   
$r  \textstyle { \frac { 1 } { y } }$ // case ${ \frac { 1 } { y } } \geq { \frac { 1 } { y ^ { \ast } } }$   
else   
$l \gets \frac { 1 } { y }$ // case $\frac { 1 } { y } < \frac { 1 } { y ^ { \ast } }$   
Find the unique fractional number $\frac { p } { q } \in [ l , r ]$ such that   
denominator $q \leq \operatorname* { m a x } _ { e \in E } b _ { e }$   
return $\begin{array} { r } { \frac { q } { p } \ : \mathrm { a s } \ : y ^ { * } } \end{array}$

I $\begin{array} { r } { \operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { k } ( \{ | U b _ { e } | \} ) ) \geq | V _ { c } | k } \end{array}$ holds. The following theorem provides a method for binary search to find the lowest communication time for the given k.

Theorem 12. Let $\frac { M } { N k } \cdot U ^ { * }$ be the lowest communication time that can be achieved with k out-trees per $\nu \in V _ { c }$ . Then, there exists a family of edge-disjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ( \{ | U b _ { e } \} \} _ { e \in E } )$ with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq \dot { V } _ { c } \dot { i f }$ and only $i f U \ge U ^ { * }$

The initial range is:

$$
\frac { ( N - 1 ) k } { \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) } \leq U ^ { * } \leq ( N - 1 ) k .
$$

Observe that there must exists $b _ { e } \in E$ such that $U ^ { \ast } b _ { e } \in \mathbb { Z } _ { + } ;$ otherwise, $U ^ { * }$ can be further decreased. Thus, the denominator of $U ^ { * }$ must be less than or equal to $\operatorname* { m a x } _ { e \in E } b _ { e }$ . Similar to optimality binary search, by Proposition E.1, one can run binary search until the range is smaller than $1 / \operatorname* { m a x } _ { e \in E } b _ { e } ^ { 2 }$ Then, $U ^ { * }$ can be determined exactly by computing the fractional number that is closest to the midpoint, while having a denominator less than or equal to $\operatorname* { m a x } _ { e \in E } b _ { e }$ . Algorithm 5 and Figure 17 show the pseudocode and auxiliary network for binary search, respectively, with $y = 1 / U$ . After having $U ^ { * }$ , one can simply apply edge splitting and spanning tree construction to $G ( \{ \lfloor U ^ { * } b _ { e } \rfloor \} _ { e \in E } )$ to derive the pipeline schedule. Note that $G ( \{ \lfloor U ^ { * } b _ { e } \rfloor \} _ { e \in E } )$ is not necessarily Eulerian. $I f G ( \{ \lfloor U ^ { * } b _ { e } \rfloor \} _ { e \in E } )$ is not Eulerian, then edge splitting cannot be applied. However, in cases where G is bidirectional, $G ( \{ \lfloor U ^ { * } b _ { e } \rfloor \} _ { e \in E } )$ is guaranteed to be Eulerian.

The following theorem gives a bound on how close $\frac { M } { N k } \cdot U ^ { * }$ is to optimality (⋆):

Theorem 13. Let $\frac { M } { N k } \cdot U ^ { * }$ be the lowest communication time that can be achieved with k out-trees per $\nu \in V _ { c }$ . Then,

$$
\frac { M } { N k } \cdot U ^ { * } \leq \frac { M } { N } \operatorname* { m a x } _ { S \subset V , S \geq V _ { c } } \frac { | S \cap V _ { c } | } { B _ { G } ^ { + } ( S ) } + \frac { M } { N k } \cdot \frac { 1 } { \operatorname* { m i n } _ { e \in E } b _ { e } } .
$$

## F Time Complexity Analysis

In this section, we analyze the runtime complexity of different parts of the algorithm. To summarize, all parts run in polynomial time. One might be concerned by the time complexity like $N ^ { 8 }$ . However, the runtime bounds are very loose—for example, using $O ( N ^ { 2 } )$ to bound the number of edges, whereas realistic network topologies are typically much sparser. The bounds also assume single-core execution, while §C describes various techniques to extensively parallelize the algorithm in practice. The purpose of this analysis is to show that the algorithm runs in polynomial time, rather than to provide tight runtime bounds. We leave proofs of tighter runtime bounds for future work. The empirical runtime performance of ForestColl is evaluated in §6.5.

Optimality Binary Search The key part of optimality binary search is to compute mi $\Pi _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x } )$ , which involves computing maxflow from s to every compute node in $V _ { c } .$ . Assuming the use of preflow-push algorithm [27] to solve network flow, the time complexity to compute $\begin{array} { r } { \operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x } ) } \end{array}$ is $O ( N | V | ^ { 2 } | E | )$ . Note that in practice, one can compute the maxflow from s to each $\nu \in V _ { c }$ in parallel to significantly speed up the computation. As for how many times min $\nu { \in } V _ { c } F ( s , \nu ; \vec { G } _ { x } )$ is computed, observe that the binary search terminates when range is smaller than $1 / \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) ^ { 2 }$ . The initial range of binary search is bounded by interval $( 0 , N )$ , so the binary search takes at most $\lceil \log _ { 2 } ( N \operatorname* { m i n } _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) ^ { 2 } ) \rceil$ iterations. Because min $\ L _ { \nu \in V _ { c } } B _ { G } ^ { - } ( \nu ) < | V | \operatorname* { m a x } _ { e \in E } b _ { e }$ , the total runtime complexity is $O ( N | V | ^ { 2 } | E | ( \log | V | + \log \operatorname* { m a x } _ { e \in E } b _ { e } ) )$

Edge Splitting In Algorithm 3, while we possibly add more edges to the topology, the number of edges is loosely bounded by $O ( | V | ^ { 2 } )$ . Thus, computing γ in Theorem 6 takes $O ( N | V | ^ { 4 } )$ , and $\gamma$ is computed at most $O ( | V _ { s } | | V | ^ { 4 } )$ times in the nested foreach loop. The total runtime can be loosely bounded by $O ( N | V _ { s } | | V | ^ { 8 } )$

Spanning Tree Construction Upon completion of Algorithm $3 , G ^ { * }$ has N vertices and hence $O ( N ^ { 2 } )$ number of edges. In Algorithm $4 , \mu$ only needs one maxflow to be computed. The runtime is thus $O ( N ^ { 4 } )$ . Bérczi & Frank [8] proved that µ only needs to be computed $O ( m n ^ { 2 } )$ times, where m and n are the number of edges and vertices respectively. Thus, the runtime of Algorithm 4 can be loosely bounded by $O ( N ^ { 8 } )$ .

Fixed-k Optimality The runtime of this part is similar to optimality binary search, with the exception that the binary search takes at most $\lceil \log _ { 2 } ( N k \operatorname* { m a x } _ { e \in E } b _ { e } ^ { 2 } ) \rceil$ iterations instead. The total runtime complexity is $O ( N | V | ^ { 2 } | E | ( \log N + \log k +$ log $\operatorname* { m a x } _ { e \in E } b _ { e } ) \big )$ .

## G Allreduce Linear Program

Generating an allreduce schedule is similar to generating an allgather schedule, as we can also use spanning tree packing. For allreduce, data flows through spanning in-trees to be reduced at root nodes and then is broadcast through spanning out-trees. One can apply the algorithm introduced in the main text to generate optimal out-trees and then reverse them for the in-trees. While this approach always yields the optimal allreduce schedule in our work so far, theoretically, allreduce can be further optimized from two perspectives:

(i) Each node can be the root of a variable number of spanning trees instead of equal number in allgather.

(ii) Congestion between spanning in-trees and out-trees may be further optimized.

In this section, we introduce a linear program designed to optimize allreduce schedules, addressing both perspectives. This linear program formulation automatically determines: for (i), the number of trees rooted at each node, and for (ii), the bandwidth allocation of each edge for the reduce in-trees and broadcast out-trees, respectively.

The linear program works by formulating maxflow and edge splitting as linear program constraints. Given a graph $G ,$ suppose we want the maxflow from s to t in $G { \mathrm { ~ b e i n g } } \geq L .$ , i.e., $F ( s , t ; G ) \geq L$ . This constraint can be expressed in terms of linear program constraints:

$$
\begin{array} { r l r } { \mathrm { s . t . } \quad } & { \displaystyle \sum _ { u \in N _ { G } ^ { - } ( \nu ) } f _ { ( u , \nu ) } ^ { s , t } \geq \sum _ { w \in N _ { G } ^ { + } ( \nu ) } f _ { ( \nu , w ) } ^ { s , t } , } & { \forall \nu \in V ( G ) , \nu \not \in \{ s , t \} } \\ & { \displaystyle \sum _ { u \in N _ { G } ^ { - } ( t ) } f _ { ( u , t ) } ^ { s , t } \geq \sum _ { w \in N _ { G } ^ { + } ( t ) } f _ { ( t , w ) } ^ { s , t } + L , } \\ & { \displaystyle \qquad \quad 0 \leq f _ { ( u , \nu ) } ^ { s , t } \leq c _ { ( u , \nu ) } . } & { \forall ( u , \nu ) \in E ( G ) } \end{array}
$$

As long as a solution exists for the set of decision variables $\{ f _ { ( u , \nu ) } ^ { s , t } \ \bar { | } \ ( u , \nu ) \in E _ { G } \}$ , the maxflow from s to $t \ \mathrm { i s } \geq L$ . Recall from §5.2 that our objective is to maximize x while ensuring that the maxflow from s to any $\nu \in V _ { c } { \mathrm { ~ i s } } \geq N x .$ . Here, because of (i), we assign a distinct $x _ { \nu }$ for each $\nu \in V _ { c }$ . Consequently, the optimization problem shifts to maximize $\scriptstyle \sum _ { \nu \in V _ { c } } x _ { \nu }$ without causing any $\begin{array} { r } { F ( s , \nu ; \vec { G } ) < \sum _ { \nu \in V _ { c } } x _ { \nu } } \end{array}$ . The resulting allreduce communication time is

$$
T _ { \mathrm { c o m m } } = M / \sum _ { \nu \in V _ { c } } x _ { \nu } .
$$

To optimize (ii), we introduce variables $c _ { ( u , \nu ) } ^ { \mathrm { R E } }$ and $c _ { ( u , \nu ) } ^ { \mathrm { B C } }$ to reserve the bandwidth of each link $\left( u , \nu \right)$ for reduce in-trees and broadcast out-trees, respectively, with $c _ { ( u , \nu ) } ^ { \mathrm { R E } } + c _ { ( u , \nu ) } ^ { \mathrm { B C } } = b _ { ( u , \nu ) }$ Thus, $c _ { ( u , \nu ) } ^ { \mathrm { R E } } \mathrm { s }$ and $c _ { ( u , \nu ) } ^ { \mathrm { B C } } s$ induce two separate graph $G \mathrm { s } ,$ on which we can apply the spanning tree construction to derive in-trees and out-trees, respectively. The linear program

formulation is as follows:

$$
\begin{array} { r l r } { \operatorname* { m a x } \ } & { \sum _ { \nu \in V _ { c } } x _ { \nu } } \\ { \mathrm { s . t . } \ } & { F ( s , t ; \vec { G } ) \geq \sum _ { \nu \in V _ { c } } x _ { \nu } , } & { \forall t \in V _ { c } } \\ & { } & { \mathrm { w . r . t . } \ 0 \leq f _ { ( s , \nu ) } ^ { s , 1 } \leq x _ { \nu } \mathrm { ~ a n d ~ } 0 \leq f _ { ( u , \nu ) } ^ { s , 1 } \leq c _ { ( u , \nu ) } ^ { \mathrm { B C } } } \\ & { } & { F ( t , s ; \vec { G } ) \geq \sum _ { \nu \in V _ { c } } x _ { \nu } , } \\ & { } & { \mathrm { w . r . t . } \ 0 \leq f _ { ( \nu , s ) } ^ { t , s } \leq x _ { \nu } \mathrm { ~ a n d ~ } 0 \leq f _ { ( u , \nu ) } ^ { t , s } \leq c _ { ( u , \nu ) } ^ { \mathrm { R E } } } \\ & { } & { c _ { ( u , \nu ) } ^ { \mathrm { R E } } + c _ { ( u , \nu ) } ^ { \mathrm { B C } } \leq b _ { ( u , \nu ) } , } & { \forall ( u , \nu ) \in E _ { G } } \\ & { } & { c _ { ( u , \nu ) } ^ { \mathrm { R E } } , c _ { ( u , \nu ) } ^ { \mathrm { B C } } \geq 0 , } & { \forall ( u , \nu ) \in E _ { G } } \\ & { } & { x _ { \nu } \geq 0 . } & { \forall \nu \in V _ { c } } \end{array}\tag{5}
$$

Note that for reduce in-trees, we constrain the maxflow from $V _ { c }$ to s rather than from s to $V _ { c } .$ Accordingly, the $x _ { \nu } \mathbf { S }$ are also capacities from $\nu \in V _ { c }$ to s. The solution to LP (5) yields the optimal allreduce performance.

The linear program is sufficient for switch-free topology. In a switch topology G, similar to the algorithm in the main text, we need to convert it into a switch-free topology before applying the LP. We are unable to solve the LP and then apply edge splitting technique, as the $c _ { ( u , \nu ) } ^ { \mathrm { R E } } { } ^ { \mathrm { s } }$ and $c _ { ( u , \nu ) } ^ { \mathrm { B C } } s$ do not guarantee Eulerian capacity in the respective induced graphs. To remove switch nodes, we add a level of indirection by defining $b _ { \left( \alpha , \beta \right) } ^ { \prime } \mathrm { s }$ for all $( \mathbf { \alpha } \mathbf { \alpha } \mathbf { \alpha } , \mathbf { \beta } ) \in V _ { c } ^ { 2 }$ to replace the $b _ { ( u , \nu ) } \mathbf { s }$ in $\mathrm { L P } \left( 5 \right)$ . We add multi-commodity flow constraints into the LP to ensure $b _ { ( \alpha , \beta ) } ^ { \prime }$ commodity flow from α to β in G under the capacities $b _ { ( u , \nu ) } \mathbf { s }$ . Thus, the linear program can automatically allocate switch bandwidth for compute-to-compute flows.

In ideal mathematics, we can obtain rational solutions for all variables to derive the in-trees and out-trees to reach optimality. However, in practice, modern LP solvers cannot guarantee rational solutions. We can only round down $x _ { \nu } , c _ { ( u , \nu ) } ^ { \mathbf { \check { R } E } } , c _ { ( u , \nu ) } ^ { \mathbf { B C } } \mathbf { s }$ to the nearest $1 / k$ and construct spanning trees, assuming one wants at most $\textstyle k \cdot \sum _ { \nu \in V _ { c } } x _ { \nu }$ trees. This approach can approximate the optimal solution as k increases. Nevertheless, the optimal objective value of LP (5) provided by any solver always suggests the optimal allreduce performance, and we can use it to verify the optimality of allreduce schedule derived by using the algorithm in the main text.

## H Proofs

Theorem 1. min<sub>v∈V</sub> $F ( s , \nu ; \vec { G } _ { x } ) \geq | V _ { c } | x$ if and only $i f 1 / x \geq$ max<sub>S⊂V,S̸⊇Vc</sub> $| S \cap V _ { c } | / B _ { G } ^ { + } ( S )$

Proof. ⇒: Suppose $1 / x < \operatorname* { m a x } _ { S \subset V , S \not \ni V _ { c } } | S \cap V _ { c } | / B _ { G } ^ { + } ( S )$ . Let $S ^ { \prime } \subset V , S ^ { \prime } \nsubseteq V _ { c }$ be the set that $1 / x < | S ^ { \prime } \cap V _ { c } | / B _ { G } ^ { + } ( \bar { S } ^ { \prime } )$ . Pick arbitrary $\nu ^ { \prime } \in V _ { c } - S ^ { \prime }$ . Consider the maxflow $F ( s , \nu ^ { \prime } ; \vec { G } _ { x } )$ and $s { - } \nu ^ { \prime }$ cut $( A , { \bar { A } } )$ in $\vec { G } _ { x }$ that $A = S ^ { \prime } + s$ . We have

$$
\begin{array} { l } { { { c ( A , \vec { A } ; \vec { G } _ { x } ) = c ( S ^ { \prime } , \vec { A } ; \vec { G } _ { x } ) + \displaystyle \sum _ { u \in \vec { A } \cap V _ { c } } c ( s , u ; \vec { G } _ { x } ) } } } \\ { { { { } } } } \\ { { { } = B _ { G } ^ { + } ( S ^ { \prime } ) + | V _ { c } - S ^ { \prime } | x } } \\ { { { } < | S ^ { \prime } \cap V _ { c } | x + | V _ { c } - S ^ { \prime } | x } } \\ { { { } } } \\ { { { } = | V _ { c } | x . } } \end{array}\tag{6}
$$

By min-cut theorem, min $\ L _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x } ) \leq F ( s , \nu ^ { \prime } ; \vec { G } _ { x } ) \leq$ $c ( A , \bar { A } ; \vec { G } _ { x } ) < | V _ { c } | x$

⇐: Suppose $1 / x \geq$ max<sub>S⊂</sub> $\cdot v { \mathbb { S } } \mathbb { Z } V _ { c }  | S \cap V _ { c } | / B _ { G } ^ { + } ( S )$ . Pick arbitrary $\nu ^ { \prime } \in V _ { c }$ . Let $( A , { \bar { A } } )$ be an arbitrary $s { - } \nu ^ { \prime }$ cut and $S ^ { \prime } = V \cap A = A - s .$ . It follows that $1 / x \ge | \dot { S ^ { \prime } } \cap V _ { c } | / B _ { G } ^ { + } ( S ^ { \prime } )$ Thus, following (6),

$$
\begin{array} { r l } & { c ( A , \bar { A } ; \vec { G } _ { x } ) = B _ { G } ^ { + } ( S ^ { \prime } ) + | V _ { c } - S ^ { \prime } | x } \\ & { ~ \geq | S ^ { \prime } \cap V _ { c } | x + | V _ { c } - S ^ { \prime } | x } \\ & { ~ = | V _ { c } | x . } \end{array}
$$

Because cut $( A , { \bar { A } } )$ is arbitrary, we have $F ( s , \nu ^ { \prime } ; \vec { G } _ { x } ) \geq | V _ { c } | x .$ Because $\nu ^ { \prime }$ is also arbitrary, min $_ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x } ) \geq | V _ { c } | x$ 7

Given two unequal fractional numbers $a / b$ and $c / d$ with $a , b , c , d \in \mathbb { Z } _ { + }$ , if denominators $b , d \leq X$ for some $X \in \mathbb { Z } _ { + }$ then $| a / b - c / d | \geq 1 / X ^ { 2 }$

Proof. Because $a / b \neq c / d$ , we have ad $- b c \neq 0$ . Thus,

$$
\left| { \frac { a } { b } } - { \frac { c } { d } } \right| = \left| { \frac { a d - b c } { b d } } \right| \geq { \frac { 1 } { b d } } \geq { \frac { 1 } { X ^ { 2 } } } .
$$

Given $\{ b _ { e } \} _ { e \in E } \subset \mathbb { Z } _ { + }$ and $1 / x ^ { * } \in \mathbb { Q }$ , let $p / q$ be the simplest fractional representation of $1 / x ^ { * } , \mathrm { i . e . , } p / q = 1 / x ^ { * }$ and $\operatorname* { g c d } ( p , q ) = 1$ . Suppose $k \in \mathbb N$ is the smallest such that there exists $U \in \mathbb { Q }$ satisfying $U / k = 1 / x ^ { * }$ and $U b _ { e } \in \mathbb { Z } _ { + }$ for all $e \in E .$ , then $U = p / \operatorname* { g c d } ( q , \{ b _ { e } \} _ { e \in E } )$ and $k = U x ^ { * }$

Proof. Since $U / k = 1 / x ^ { * }$ , we have $k = U x ^ { * }$ , so finding the smallest k is to find the smallest U such that (a) $U x ^ { * } = U q / p \in$ N and (b) $U b _ { e } \in \mathbb { N }$ for all $e \in E$ . Suppose $U = \alpha / \beta$ and $\operatorname* { g c d } ( \alpha , \beta ) = 1$ . Because $\alpha , \beta$ are coprime, $U b _ { e } \in \mathbb { N }$ implies $\beta | b _ { e }$ for all $e \in E$ . Again, because $p , q$ are coprime, $U q / p \in \mathbb { N }$ implies $p | \mathbf { \alpha }$ and $\beta | q$ . Thus, the smallest such α is $p ,$ and the largest such $\beta$ is $\operatorname* { g c d } ( q , \{ b _ { e } \} _ { e \in E } )$ . The proposition immediately follows. □

Theorem 2 (Bang-Jensen et al. [7]). Let $D = \left( V , E \right)$ be a digraph with a special node s called a root, and let $T ^ { \prime } =$ $\{ \nu | \nu \in V - s , d ^ { - } ( \nu ) < d ^ { + } ( \nu ) \}$ . Assume that $\lambda ( s , \nu ; D ) \ge n ( \ge$ 1) for all $\nu \in T ^ { \prime }$ . Then there is afamily F ofn edge-disjoint out-trees rooted at s so that every $\nu \in V$ belongs to at least min $( n , \lambda ( s , \nu ; D ) )$ members ofF.

Theorem 3. Given an integer-capacity Eulerian digraph $D = ( V _ { s } \cup V _ { c } , E )$ and $k \in \mathbb N ,$ there exists a family of edgedisjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in D with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq V _ { c }$ if and only $\begin{array} { r } { i f \operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k . } \end{array}$

Proof. ⇒: Pick arbitrary $\nu \in V _ { c }$ . Given the family of edgedisjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ , we push one unit of flow from s to v along the path from u to v within tree $T _ { u , i }$ for each $u \in V _ { c } , i \in [ k ]$ . Thus, we have constructed a flow assignment with $| V _ { c } | k$ amount of flow. Since $\nu \in V _ { c }$ is arbitrary, we have min $\underset { \nu \in V _ { c } } { \cdot } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k$

⇐: Suppose min $_ { \prime \in V _ { c } } \dot { F } ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k$ . Because D is Eulerian, we have $T ^ { \prime } = \bar { \boldsymbol { \varnothing } }$ and the assumption in Theorem 2 trivially satisfied for $n = | V _ { c } | k$ . Therefore, a family ${ \mathcal { F } } \ { \mathrm { { o f } } }$ $| V _ { c } | k$ edge-disjoint out-trees rooted at s exists that each $\nu \in V _ { c }$ belongs to all of them. In addition, for each $\nu \in V _ { c } ,$ , since $c ( s , \nu ; \vec { D } _ { k } ) = k$ and $d ^ { + } ( s ) = | V _ { c } | k = | \mathcal { F } |$ , there are exactly k out-trees in F in which v is the only child of root s. By removing the root s from every out-tree in F, we have the family of edge-disjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $D$ as desired. □

Theorem 4 (Bang-Jensen et al. [7]). Let $D = \left( V + w , E \right)$ ) be a directed Eulerian graph, that $i s , d ^ { - } ( x ) = d ^ { + } ( x )$ for every node x ofD. Then,for every edge $f = ( w , t )$ there is an edge $\boldsymbol { e } = \left( u , w \right)$ such that $\lambda ( x , y ; D ^ { e f } ) = \lambda ( x , y ; D )$ for every $x , y \in V ,$ where $D ^ { e f }$ is the resulting graph obtained by splitting off e and f in D.

Theorem 5. Given an integer-capacity Eulerian digraph $D = ( V _ { s } \cup V _ { c } , E )$ and $k \in \mathbb N$ with min $_ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k _ { 3 }$ for every edge $f = ( w , t ) \ ( w \in V _ { s } )$ there is an edge $\boldsymbol { e } = \left( u , w \right)$ such that min $\mathsf { i } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ^ { e f } ) \ge | V _ { c } | k .$

Proof. Consider the flow network $\vec { D } _ { k }$ . We construct $\vec { D } _ { k } ^ { \prime }$ by adding a k-capacity edge from each $\nu \in V _ { c }$ back to s. It is trivial to see that $\vec { D } _ { k } ^ { \prime }$ is Eulerian. By Theorem 4, given $f =$ $\scriptstyle ( w , t )$ , there exists an edge $\boldsymbol { e } = \left( u , w \right)$ such that $\lambda ( s , \nu ; \vec { D } _ { k } ^ { \prime e f } ) =$ $\lambda ( s , \nu ; \vec { D } _ { k } ^ { \prime } )$ for all $\nu \in V _ { c }$ . Observe that adding edges from $V _ { c }$ to s does not affect the edge-connectivity from s to any $\nu \in V _ { c } .$ so for all $\nu \in V _ { c }$

$$
\begin{array} { r l } & { F ( s , \nu ; \vec { D } _ { k } ^ { e f } ) = \lambda ( s , \nu ; \vec { D } _ { k } ^ { e f } ) = \lambda ( s , \nu ; \vec { D } _ { k } ^ { ' e f } ) } \\ & { \qquad = \lambda ( s , \nu ; \vec { D } _ { k } ^ { \prime } ) = \lambda ( s , \nu ; \vec { D } _ { k } ) = F ( s , \nu ; \vec { D } _ { k } ) . } \end{array}
$$

The theorem trivially follows.

Theorem 6. Given an integer-capacity Eulerian digraph $D = \left( V _ { s } \cup V _ { c } , E \right)$ and $k \in \mathbb { N }$ with mi $\begin{array} { r } { \mathfrak { 1 } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \ge | V _ { c } | k , } \end{array}$ , the maximum capacity that $e = ( u , w ) , f = ( w , t )$ can be split off with the resulting graph $D ^ { e f }$ satisfying min $_ { v \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ^ { e f } ) \ge$ $| V _ { c } | k$ is

$$
\begin{array} { r l } & { \gamma = \operatorname* { m i n } \bigg \{ c ( u , w ; D ) ~ , ~ c ( w , t ; D ) ~ , } \\ & { \qquad \displaystyle \operatorname* { m i n } _ { \nu \in V _ { c } } F ( u , w ; \widehat { D } _ { ( u , w ) , \nu } ) - | V _ { c } | k ~ , } \\ & { \qquad \displaystyle \operatorname* { m i n } _ { \nu \in V _ { c } } F ( w , t ; \widehat { D } _ { ( w , t ) , \nu } ) - | V _ { c } | k \bigg \} . } \end{array}\tag{1}
$$

Proof. First of all, one should note that for any s-v cut $( A , { \bar { A } } )$ with $\nu \in V _ { c }$ and $A \subset V _ { s } \cup V _ { c } + s .$ if $s , u , t \in A \land \nu , w \in \bar { A }$ then $( A , { \bar { A } } )$ has the same capacity in $\vec { D } _ { k }$ and $\widehat { D } _ { ( u , w ) , \nu } , \mathrm { i . e . }$ $c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( A , \bar { A } ; \widehat { D } _ { ( u , w ) , \nu } )$ . Similarly, if $s , w \in A \land \nu , u , t \in$ ${ \bar { A } } ,$ , then $c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( A , \bar { A } ; \widehat { D } _ { ( w , t ) , \nu } )$

≥: Suppose we split off $( u , w ) , ( w , t )$ by γ times and then $F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ^ { e f } ) < | V _ { c } | k$ for some $\nu ^ { \prime } \in V _ { c }$ . Let $( A , { \bar { A } } )$ be the min $s { - } \nu ^ { \prime }$ cut in $\vec { D } _ { k } ^ { e f }$ that $c ( A , \bar { A } ; \vec { D } _ { k } ^ { e f } ) = F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ^ { e f } ) < | V _ { c } | k$ . We assert that $( A , { \bar { A } } )$ must cut through $( u , w )$ and $\scriptstyle ( w , t )$ such that either $s , u , t \in A \land \nu ^ { \prime } , w \in \bar { A }$ or $s , w \in A \land \nu ^ { \prime } , u , t \in \bar { A } ;$ otherwise, we have $F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ) \le c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( A , \bar { A } ; \vec { D } _ { k } ^ { e f } ) < | V _ { c } | k$ (note that splitting off $( u , w ) , ( w , t )$ adds edge $\scriptstyle ( u , t ) )$ . Suppose $s , u , t \in A \land \nu ^ { \prime } , w \in \bar { A } .$ , then $c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( A , \bar { A } ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } )$ . It is trivial to see that $c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( A , \bar { A } ; \vec { D } _ { k } ^ { e f } ) + \gamma .$ Thus,

$$
\begin{array} { r l r } {  { F ( u , w ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } ) \leq c ( A , \bar { A } ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } ) } } \\ & { } & { \qquad = c ( A , \bar { A } ; \widehat { D } _ { k } ) = c ( A , \bar { A } ; \vec { D } _ { k } ^ { e f } ) + \gamma < | V _ { c } | k + \gamma , } \end{array}
$$

contradicting $\begin{array} { r } { \gamma \le \operatorname* { m i n } _ { \nu \in V _ { c } } F ( u , w ; \widehat { D } _ { ( u , w ) , \nu } ) - | V _ { c } | k } \end{array}$ . For $s , w \in$ $A \land \nu ^ { \prime } , u , t \in \bar { A }$ , one can similarly show a contradiction by looking at $F \big ( w , t ; \widehat { D } _ { ( w , t ) , \nu ^ { \prime } } \big )$

≤: Suppose we split off $( u , w ) , ( w , t )$ by $\gamma ^ { \prime } > \gamma$ times and the resulting graph is $D ^ { e f } , \quad \mathrm { I t }$ is trivial to see that $\gamma$ cannot be greater than $c ( u , w ; D )$ or $c ( w , t ; D )$ . Suppose $\gamma ^ { \prime } > F ( u , w ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } ) - | V _ { c } | k$ for some $\nu ^ { \prime } \in V _ { c }$ . Consider the min u-w cut $( A , { \bar { A } } )$ with $c ( A , \bar { A } ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } ) = F ( u , w ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } )$ Because $( u , s ) , ( u , t ) , ( \nu ^ { \prime } , w )$ have ∞ capacity, we have $s , u , t \in$ $A \land \nu ^ { \prime } , w \in \bar { A }$ and hence $c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( A , \bar { A } ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } )$ . It is again trivial to see that $c ( A , \bar { A } ; \vec { D } _ { k } ^ { e f } ) = c ( A , \bar { A } ; \vec { D } _ { k } ) - \gamma ^ { \prime }$ and $( A , { \bar { A } } )$ being an $s { - } \nu ^ { \prime }$ cut in $\vec { D } _ { k } ^ { e f }$ . Hence,

$$
\begin{array} { r l } & { F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ^ { e f } ) \leq c ( A , \bar { A } ; \vec { D } _ { k } ^ { e f } ) = c ( A , \bar { A } ; \vec { D } _ { k } ) - \gamma ^ { \prime } } \\ & { \qquad = c ( A , \bar { A } ; \widehat { D } _ { ( u , w ) , \nu ^ { \prime } } ) - \gamma ^ { \prime } < | V _ { c } | k . } \end{array}
$$

One can show similar result for $\begin{array} { r } { \gamma ^ { \prime } > F ( w , t ; \widehat { D } _ { ( w , t ) , \nu ^ { \prime } } ) - | V _ { c } | k . } \end{array}$ □

Theorem 7 (Tarjan [69]). For any integer-capacity digraph $D = \left( V , E \right)$ and any sets $R _ { i } \subseteq V , i \in [ k ]$ , there exist k edgedisjoint spanning out-trees $T _ { i } , i \in [ k ]$ , rooted respectively at $R _ { i } ,$ ifand only iffor every $S \neq V$

$$
c ( S , \bar { S } ; D ) \geq | \{ i \mid R _ { i } \subseteq S \} | .\tag{2}
$$

Theorem 8. Given an integer-capacity digraph $D = \left( V _ { c } , E \right)$ $a n d k \in \mathbb { N } , c ( S , \bar { S } ; D ) \ge | S | k f o r a l l S \subset V _ { c } , S \ne V _ { c }$ if and only $\begin{array} { r } { i f \operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { D } _ { k } ) \geq | V _ { c } | k } \end{array}$

Proof. $\Rightarrow :$ Suppose min<sub>v∈V</sub> $F ( s , \nu ; \vec { D } _ { k } ) < | V _ { c } | k$ . Let $\nu ^ { \prime }$ be the vertex that $F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ) \ : \stackrel { \textstyle \cdot } { < } \ : | V _ { c } | k$ . By min-cut theorem, there exists an $s { - } \nu ^ { \prime }$ cut $( A , { \bar { A } } )$ in $\vec { D } _ { k }$ such that $c ( A , \bar { A } ; \vec { D } _ { k } ) =$ $F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ) < | V _ { c } | k$ . Let $S = V _ { c } \cap A$ , then $A = S + s , \bar { S } =$ $V _ { c } - S = V _ { c } + s - A = \bar { A }$ , and hence

$$
\begin{array} { l } { { c ( S , \bar { S } ; D ) = c ( A , \bar { A } ; \vec { D } _ { k } ) - \displaystyle \sum _ { u \in \bar { A } } c ( s , u ; \vec { D } _ { k } ) } } \\ { { < | V _ { c } | k - | V _ { c } - S | k = | S | k . } } \end{array}
$$

⇐: Suppose there exists $S \subset V _ { c } , S \neq V _ { c }$ such that $c ( S , { \bar { S } } ; D ) <$ $| S | k .$ . Pick arbitrary $\nu ^ { \prime } \in V _ { c } - S$ . Consider $s { - } \nu ^ { \prime }$ cut $( A , { \bar { A } } )$ such that $A = S + s .$ . By min-cut theorem, we have

$$
\begin{array} { l } { { F ( s , \nu ^ { \prime } ; \vec { D } _ { k } ) \le c ( A , \bar { A } ; \vec { D } _ { k } ) = c ( S , \bar { S } ; D ) + \displaystyle \sum _ { u \in \bar { A } } c ( s , u ; \vec { D } _ { k } ) } } \\ { { < | S | k + | V _ { c } - S | k = | V _ { c } | k . } } \end{array}
$$

□

Theorem 9 (Bérczi & Frank [8]). Let $D / = \left( V , E \right)$ be a digraph, $g : E \to \mathbb { Z } _ { + }$ a capacity function, $\mathcal { R } = \{ R _ { 1 } , \ldots , R _ { n } \}$ a list of root-sets, ${ \mathcal { U } } = \{ U _ { 1 } , \ldots , U _ { n } \}$ a set of convex sets with $R _ { i } \subseteq U _ { i } ,$ and m : $\mathcal { R } \to \mathbb { Z } _ { + }$ a demand function. There is a strongly polynomial time algorithm that finds (if there exist) $m ( \mathcal { R } )$ out-trees so that $m ( R _ { i } )$ of them are spanning $U _ { i }$ with root-set $R _ { i }$ and each edge $e \in E$ is contained in at most $g ( e )$ out-trees.

Theorem 10. For any edge $( x , y )$ in D with $x \in R _ { 1 } , y \notin R _ { 1 }$

$$
\mu = \operatorname * { m i n } \left\{ g ( x , y ) ~ , m ( R _ { 1 } ) ~ , ~ F ( x , y ; \overline { { { D } } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) \right\}\tag{4}
$$

Proof. For simplicity of notation, let ${ \cal L } = \operatorname * { m i n } \{ c ( S , \bar { S } ; D ) -$ $p ( S ; D ) : x \in S , y \in \bar { S } , R _ { 1 } \not \subseteq S \}$ . We will prove $( 4 )$ by showing that either $\begin{array} { r } { L = F ( x , y ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) } \end{array}$ or $L \geq F ( x , y ; { \overline { { D } } } ) -$ $\Sigma _ { i \neq 1 } m ( R _ { i } ) \geq m ( R _ { 1 } )$ . Let $S \subset V _ { c }$ be arbitrary that $x \in S , y \in$ $\bar { S } , R _ { 1 } \notin S ,$ , and let $A = S \cup \{ s _ { i } \mid R _ { i } \subseteq S \}$ . It follows that $( A , { \bar { A } } )$ is an x-y cut in $\overline { { D } }$ and hence

$$
\begin{array} { r l } & { c ( S , \bar { S } ; D ) - p ( S ; D ) = c ( S , \bar { S } ; D ) - \sum \{ m ( R _ { i } ) \mid R _ { i } \subseteq S \} } \\ & { \qquad = c ( S , \bar { S } ; D ) + \sum \{ m ( R _ { i } ) \mid i \neq 1 , R _ { i } \nsubseteq S \} } \\ & { \qquad - \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { \qquad = c ( A , \bar { A } ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { \qquad \geq F ( x , y ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) . } \end{array}
$$

The second equality is due to $R _ { 1 } \ \not \subseteq S ,$ so $\Sigma \{ m ( R _ { i } ) \mid R _ { i } \subseteq$ $S \} = \Sigma \{ m ( R _ { i } ) \mid i \neq 1 , R _ { i } \subseteq S \}$ . Since S is arbitrary, we have $\begin{array} { r } { L \geq F ( x , y ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) } \end{array}$

Let $( A ^ { \prime } , { \overline { { A ^ { \prime } } } } )$ be the min x-y cut in $\overline { { D } }$ and $S ^ { \prime } { = } A ^ { \prime } \cap V _ { c }$ . We assert that for any $\vdots \neq 1 , R _ { i } \subseteq S ^ { \prime }$ , we have $s _ { i } \in A ^ { \prime } ;$ otherwise, by moving s<sub>i</sub> from $\overline { { A ^ { \prime } } }$ to $A ^ { \prime }$ , we create a cut with lower capacity, contradicting $( A ^ { \prime } , { \overline { { A ^ { \prime } } } } )$ being min-cut. We also assert that for any $i \neq 1 , R _ { i } \notin S ^ { \prime }$ , we have $s _ { i } \in \overline { { A ^ { \prime } } } ;$ otherwise, there exists $\nu \in R _ { i } - S ^ { \prime }$ that ∞ edge $\left( { { s _ { i } } , \nu } \right)$ crosses $( A ^ { \prime } , { \overline { { A ^ { \prime } } } } )$ . Thus, we have

$$
\begin{array} { r l } & { \quad F ( x , y ; \overline { { D } } ) - \textstyle \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { = c ( A ^ { \prime } , \overline { { A ^ { \prime } } } ; \overline { { D } } ) - \textstyle \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { = c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) + \textstyle \sum \{ m ( R _ { i } ) \mid i \neq 1 , R _ { i } \not \subseteq S ^ { \prime } \} - \textstyle \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { = c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) - \textstyle \sum \{ m ( R _ { i } ) \mid i \neq 1 , R _ { i } \subseteq S ^ { \prime } \} . } \end{array}\tag{7}
$$

Now, we consider two cases:

(a) Suppose $R _ { 1 } \ \not \subseteq S ^ { \prime }$ . Then, $c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) - p ( S ^ { \prime } ; D ) \ge L$ . By (7), we have

$$
\begin{array} { r l } & { L \geq F ( x , y ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { \quad = c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) - \sum \{ m ( R _ { i } ) \ | \ i \neq 1 , R _ { i } \subseteq S ^ { \prime } \} } \\ & { \quad = c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) - p ( S ^ { \prime } ; D ) } \end{array}
$$

Thus, ${ \cal L } ~ = ~ c ( S ^ { \prime } , \overline { { { S ^ { \prime } } } } ; D ) ~ - ~ p ( S ^ { \prime } ; D ) ~ = ~ F ( x , y ; \overline { { { D } } } ) ~ - ~$ $\textstyle \sum _ { i \neq 1 } m ( R _ { i } )$ and (4) holds.

(b) Suppose $R _ { 1 } \subseteq S ^ { \prime }$ . Because the existence of spanning trees is guaranteed, we have

$$
c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) \geq p ( S ^ { \prime } ; D ) = m ( R _ { 1 } ) + \sum \{ m ( R _ { i } ) \ | \ i \neq 1 , R _ { i } \subseteq S ^ { \prime } \} .
$$

Hence,

$$
\begin{array} { r l } & { L \geq F ( x , y ; \overline { { D } } ) - \sum _ { i \neq 1 } m ( R _ { i } ) } \\ & { \quad = c ( S ^ { \prime } , \overline { { S ^ { \prime } } } ; D ) - \sum \{ m ( R _ { i } ) \mid i \neq 1 , R _ { i } \subseteq S ^ { \prime } \} } \\ & { \quad \geq m ( R _ { 1 } ) . } \end{array}
$$

Thus, $\mu = \operatorname* { m i n } \{ g ( x , y ) , m ( R _ { 1 } ) \}$ and (4) also holds.

Theorem 11. Given $U \in \mathbb { R } _ { + }$ <sub>+</sub> and $k \in \mathbb { N } ,$ , a family of out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq V _ { c }$ achieves $\begin{array} { r } { \frac { M } { N k } \cdot U } \end{array}$ communication time ifand only ifit is edge-disjoint in ${ \overrightarrow { G } } ( \{ \lfloor U b _ { e } \rfloor \} _ { e \in E } )$

Proof. ⇐: Suppose $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ is edge disjoint in $G ( \{ | U b _ { e } | \} _ { e \in E } )$ , then

$$
T _ { \mathrm { c o m m } } = \frac { M } { N k } \cdot \operatorname* { m a x } _ { e \in E } \frac { 1 } { b _ { e } } \sum _ { T \in \{ T _ { u , i } \} } \mathbb { I } [ e \in T ] \phantom { \frac { 1 } { b _ { e } } }  \\  \leq \frac { M } { N k } \cdot \operatorname* { m a x } _ { e \in E } \frac { \left\lfloor U b _ { e } \right\rfloor } { b _ { e } } \leq \frac { M } { N k } \cdot U . \phantom { \frac { 1 } { b _ { e } } }
$$

⇒: Suppose $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ achieves $\begin{array} { r } { \frac { M } { N k } \cdot U } \end{array}$ communication time, then

$$
\begin{array} { r l } & { \displaystyle \operatorname* { m a x } _ { e \in E } \frac { 1 } { b _ { e } } \sum _ { T \in \{ T _ { u , i } \} } \mathbb { I } [ e \in T ] \le U } \\ & { \qquad \implies \quad \displaystyle \sum _ { T \in \{ T _ { u , i } \} } \mathbb { I } [ e \in T ] \le U b _ { e } \quad \mathrm { f o r ~ a l l ~ } e \in E . } \end{array}
$$

Since $\Sigma _ { T \in \{ T _ { u , i } \} } \mathbb { I } [ e \in T ]$ must be an integer, the edgedisjointness trivially follows. □

Theorem 12. Let $\frac { M } { N k } \cdot U ^ { * }$ be the lowest communication time that can be achieved with k out-trees $p e r \nu \in V _ { c }$ . Then, there exists a family of edge-disjoint out-trees $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ( \{ | U b _ { e } | \} _ { e \in E } )$ with $T _ { u , i }$ rooted at u and $\mathcal { V } ( T _ { u , i } ) \supseteq \dot { V _ { c } }$ if and only $i f U \ge U ^ { * }$

Proof. ⇒: The existence of edge-disjoint $\{ T _ { u , i } \} _ { u \in V _ { c } , i \in [ k ] }$ in $G ( \{ | U b _ { e } | \} _ { e \in E } )$ with $U < U ^ { * }$ simply contradicts $\begin{array} { r } { \frac { M } { N k } \cdot U ^ { * } } \end{array}$ being the lowest communication time. ⇐: Let $\{ T _ { u , i } ^ { * } \} _ { u \in V _ { c } , i \in [ k ] }$ be the family of out-trees with the lowest communication time, then by Theorem 11, it is edge-disjoint in $G ( \{ | U b _ { e } \} \} _ { e \in E } )$ for all $U \geq U ^ { * }$ □

Theorem 13. Let $\frac { M } { N k } \cdot U ^ { * }$ be the lowest communication time that can be achieved with k out-trees per $\nu \in V _ { c }$ . Then,

$$
\frac { M } { N k } \cdot U ^ { * } \leq \frac { M } { N } \operatorname* { m a x } _ { S \subset V , S \geq V _ { c } } \frac { | S \cap V _ { c } | } { B _ { G } ^ { + } ( S ) } + \frac { M } { N k } \cdot \frac { 1 } { \operatorname* { m i n } _ { e \in E } b _ { e } } .
$$

Proof. Let $U ~ = ~ \mathrm { m a x } _ { e \in E } \left[ k b _ { e } / x ^ { * } \right] / b _ { e }$ where $1 / x ^ { * } =$ max $\cdot _ { S \subset V , S \mathbb { \mathcal { D } } V _ { c } } | S \cap V _ { c } | / B _ { G } ^ { + } ( S )$ For each edge $\left( u , \nu \right)$ in $G ( \lfloor U b _ { e } \rfloor )$ , we have

$$
\begin{array} { r l } & { c ( \lfloor \boldsymbol { u } , \boldsymbol { \nu } ; \boldsymbol { G } ( \lfloor \boldsymbol { U } b _ { e } \rfloor ) ) = \left\lfloor b _ { ( \boldsymbol { u } , \boldsymbol { \nu } ) } \cdot \underset { e \in E } { \operatorname* { m a x } } \frac { \left\lceil k b _ { e } / x ^ { * } \right\rceil } { b _ { e } } \right\rfloor } \\ & { \qquad \geq \left\lfloor b _ { ( \boldsymbol { u } , \boldsymbol { \nu } ) } \cdot \frac { \left\lceil k b _ { ( \boldsymbol { u } , \boldsymbol { \nu } ) } / x ^ { * } \right\rceil } { b _ { ( \boldsymbol { u } , \boldsymbol { \nu } ) } } \right\rfloor = \left\lceil k b _ { ( \boldsymbol { u } , \boldsymbol { \nu } ) } / x ^ { * } \right\rceil . } \end{array}
$$

Thus, each edge in $\vec { G } _ { k } ( \lfloor U b _ { e } \rfloor )$ has at least $k / x ^ { * }$ times the capacity in G<sup>⃗</sup><sub>x</sub>∗ , so

$$
\operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { k } ( \lfloor U b _ { e } \rfloor ) ) \ge ( k / x ^ { * } ) \operatorname* { m i n } _ { \nu \in V _ { c } } F ( s , \nu ; \vec { G } _ { x ^ { * } } ) \ge | V _ { c } | k .
$$

Therefore, $\begin{array} { r } { \frac { M } { N k } \cdot U } \end{array}$ is achievable and hence $U ^ { * } \leq U$ by Theorem 12.

$$
\begin{array} { r l } & { \displaystyle \frac { U ^ { * } } { k } \bigg / \frac { 1 } { x ^ { * } } \le \frac { U } { k } \bigg / \frac { 1 } { x ^ { * } } = \frac { \operatorname* { m a x } _ { e \in E } \big [ k b _ { e } / x ^ { * } \big ] / b _ { e } } { k / x ^ { * } } } \\ & { \displaystyle = \operatorname* { m a x } _ { e \in E } \frac { \big [ k b _ { e } / x ^ { * } \big ] } { k b _ { e } / x ^ { * } } \le 1 + \operatorname* { m a x } _ { e \in E } \frac { 1 } { k b _ { e } / x ^ { * } } = 1 + \frac { x ^ { * } } { k \cdot \operatorname* { m i n } _ { e \in E } b _ { e } } . } \end{array}
$$

The theorem trivially follows.