# Swing: Short-cutting Rings for Higher Bandwidth Allreduce

Daniele De Sensi, Sapienza University of Rome; Tommaso Bonato, ETH Zurich; David Saam, RWTH Aachen University; Torsten Hoefler, ETH Zurich https://www.usenix.org/conference/nsdi24/presentation/de-sensi

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA 978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# Swing: Short-cutting Rings for Higher Bandwidth Allreduce

Daniele De Sensi Sapienza University ofRome

Tommaso Bonato ETH Zurich

David Saam RWTH Aachen University

Torsten Hoefler ETH Zurich

## Abstract

The allreduce collective operation accounts for a significant fraction of the runtime of workloads running on distributed systems. One factor determining its performance is the number of hops between communicating nodes, especially on networks like torus, where a higher number of hops implies multiple messages being forwarded on the same link, thus reducing the allreduce bandwidth. Torus networks are widely used on systems optimized for machine learning workloads (e.g., Google TPUs and Amazon Trainium devices), as well as on some of the Top500 supercomputers. To improve allreduce performance on torus networks we introduce Swing, a new algorithm that reduces the number of hops between communicating nodes by swinging between torus directions. Our analysis and experimental evaluation show that Swing outper forms by up to 3x existing allreduce algorithms for vectors ranging from 32B to 128MiB, on different types of torus and torus-like topologies, regardless of their shape and size.

## 1 Introduction and Motivation

Allreduce is a collective operation used to aggregate vectors among a set of nodes and to distribute the aggregated result back to them. Allreduce is widely used to perform distributed gradient aggregation when training deep learning models [10]. Studies have shown that it can account for up to 40% of the total training time [32, 45, 51] and between 19% and 30% of the total core hours in MPI jobs running on production supercomputers [14].

In this work, we design a new allreduce algorithm optimized for torus-like networks. Torus networks are widely used, both on systems optimized for running machine learning (ML) workloads and on some of the top supercomputers [2, 11] (e.g., Fugaku uses a 6D torus [4]). Although torus networks are characterized by a lower bisection and global bandwidth compared to other topologies (e.g., Clos), their simplicity and lower cost allow running some workloads such as ML training in a more cost-effective way, since their communication is often arranged as a 3D logical torus [26].

Seen from a different perspective, torus networks trade off a lower cost for a lower bisection bandwidth, which, however, is enough to train most ML models efficiently [26]. This is the reason why many systems optimized for ML training rely on torus-like topologies. These include, for example, Google TPUs [31] (a TPU v5p pod connects ∼ 9,000 chips on a 3D torus [15]), Amazon Trainium devices [7] (16 chip on a 2D torus), Graphcore IPU-POD [24] (connecting 64 chips on a 2D torus), Enflame [40] (2D torus).

Researchers proposed several allreduce algorithms [6, 29, 50], and the most performing one depends on a combination of vector size, number of nodes, and physical topology [27,49]. Those algorithms perform a predefined number of steps and, at each step, each node sends and receives data to and from some predetermined nodes. Different trade-offs exist between the number of steps to perform (more critical for allreduce on small vectors) and the total number of bytes it transmits (more relevant for larger allreduce). However, a third factor that must be considered when designing a new collective algorithm is the number of hops between communicating nodes [38,44,49,50]. This is particularly relevant on networks that do not provide full bisection bandwidth such as torus, since the higher the number of hops, the higher the number of flows sharing the same links.

![](images/0d845a50e876fa5b84d1aa0e5fbcd17f81da84c67319e522c2da895ae2e3d510.jpg)  
Figure 1: First three steps of the recursive doubling and Swing allreduce algorithms on a 1D torus with 16 nodes.

We show the importance of the number of hops in the allreduce through an example. In Fig. 1, we show a 16 node 1D torus (we only show a subset of the nodes since the communications are symmetric). We assume minimal (i.e., shortest path) routing and we show the communications performed by the bandwidth-optimal recursive doubling algorithm [50] (also known as Rabenseifner algorithm [41], which we describe more in detail in Sec. 2.3.3), and by the Swing algorithm (that we propose in this work).

Both algorithms perform the same number of steps (we show only the first three for simplicity). We denote with n the number of bytes of the allreduce vector. In the first step, in both algorithms, each node r sends $n / 2$ bytes to node $q =$ r XOR 1 (and receives $n / 2$ bytes from it). In the second step, however, in the recursive doubling, each node r sends $n / 4$ bytes to node $q = r \mathrm { X O R } 2$ (two hops distant), whereas in the Swing algorithm, each node still sends $n / 4$ bytes of data, but with the other neighbor (one hop distant).

Although both algorithms transmit the same number of bytes, two different messages cross the same link in the recursive doubling. For example, two messages cross the link between nodes 1 and 2 and that between nodes 5 and 6. As a consequence, in the worst case all nodes transmit data at most at half the bandwidth of the link between 1 and 2, thus slowing down the entire allreduce operation. Instead, in the Swing algorithm, each node can still transmit at full bandwidth because, in this example, in the second step each link is crossed at most by one message per direction. Something similar also happens in the third step. Indeed, when using Swing at most two messages cross each link instead of the four messages crossing the link between nodes 3 and 4 in recursive doubling.

It is thus clear how even if two different algorithms transmit the same number of bytes and perform the same number of steps, they might have different performance, depending on the network characteristics and the distance between communicating nodes. In this example, we have shown an extreme case using a 1D torus. However, similar effects can happen on any topology that does not providefull bisection bandwidth.

Although some algorithms (i.e., ring [38, 50] and bucket [9, 29,44]) avoid this problem by having each node communicate with its neighbors only, they perform more steps (linear in the number of nodes) and are thus not well-suited for small- and medium-sized vectors. Those are the sizes that, however, are practically used in most machine learning [35] and HPC [14] workloads. Indeed, larger allreduce are split into smaller ones to overlap better computation and communication, especially more when using 3D parallelism in machine learning training [10].

This work makes the following contributions:

• We design a new allreduce algorithm called Swing, which performs a logarithmic number of steps and transmits the minimal number of bytes while reducing the distance between communicating nodes compared to other known algorithms designed for small- and medium-sized vectors (Sec. 3 and Sec. 4).

• We evaluate Swing on different torus and torus-like topologies (e.g., HammingMesh [26] and HyperX [3,20]), by comparing it with the best state-of-the-art algorithms (Sec. 5). Our evaluation shows that Swing outperforms the other existing algorithms for allreduce on vectors ranging from 32B to 128MiB on different torus-like topologies, and regardless oftheir shape and size. We show that Swing outperforms the best-known algorithm up to 2.2x on square torus with 4,096 to 16,384 nodes and up to 3x on rectangular tori and HyperX with 4,096 nodes.

## 2 Background

## 2.1 Targeted Collectives

We briefly introduce the reduce-scatter and allgather collectives since for medium and large vectors, Swing allreduce algorithm executes a reduce-scatter followed by an allgather (similarly to the Rabenseifner algorithm [41]). In the reducescatter, the compute nodes reduce vectors (one per node) using a reduction operation (e.g., addition) and shard the resulting vector across all the nodes. In the allgather, each node provides a vector that they concatenate and distribute to all the nodes.

If the vector contains a number of elements larger or equal than $p ,$ the nodes can run the allreduce as a reduce-scatter followed by an allgather [50]. I.e., they aggregate vectors coming from all the nodes and distribute back the resulting vector. Although for space reasons we mainly target the allreduce, Swing can also be used for performing reduce-scatter and allgather collectives, as well as any other collective operation where recursive doubling or binomial tree can be used (e.g., broadcast and reduce) [49].

## 2.2 Notation and Model

We consider D-dimensional tori of size $\{ d _ { 0 } , d _ { 1 } , \dotsc , d _ { D - 1 } \}$ and we denote with p the number of nodes in the torus, i.e., $p = d _ { 0 } \cdot d _ { 1 } \cdot . . . \cdot d _ { D - 1 }$ . We assume the collectives run on p nodes, that ranks are mapped to nodes linearly and, without loss of generality, to have one process (or rank) per node. We assume that each node in the network has 2 · D ports, that each link is bidirectional, and that each node can send 2 · D messages and receive 2 · D messages concurrently (one send and receive per port). We also assume the network forward packets using minimal adaptive routing, and that does not have any hardware support to accelerate collective operations (e.g., in-network aggregation [6, 18, 23]).

To support the description of the different algorithms, we model their performance with the commonly used latency and bandwidth model [5, 16, 39]. We model the communication time $T ( n )$ to send n bytes in a point-to-point communication as $T ( n ) = { \bf { \alpha } } + n { \bf { \beta } }$ , where α represents the latency (i.e., the time for the first byte to reach the destination), and β the time to transmit a single byte (it can be seen as the inverse of the bandwidth). When modeling collective operations involving data reduction, researchers also consider an additional γ term to model the aggregation cost. To avoid burdening the notation, we do not model this term explicitly since Swing is no worst than the other algorithms in that regard and most implementations overlap the aggregation with the communication [37, 52].

<table><tr><td rowspan=1 colspan=1>NAME</td><td rowspan=1 colspan=1>DESCRIPTION</td></tr><tr><td rowspan=1 colspan=1>D</td><td rowspan=1 colspan=1>Number of torus dimensions</td></tr><tr><td rowspan=1 colspan=1> $d _ { 0 } , \ldots , d _ { D - 1 }$ </td><td rowspan=1 colspan=1>Size of each dimension</td></tr><tr><td rowspan=1 colspan=1>n</td><td rowspan=1 colspan=1>Size of the vector to reduce</td></tr><tr><td rowspan=1 colspan=1>p</td><td rowspan=1 colspan=1>Number of nodes in the network</td></tr><tr><td rowspan=1 colspan=1>Λ</td><td rowspan=1 colspan=1>Latency deficiency</td></tr><tr><td rowspan=1 colspan=1>Ψ</td><td rowspan=1 colspan=1>Bandwidth deficiency</td></tr><tr><td rowspan=1 colspan=1>日</td><td rowspan=1 colspan=1>Congestion deficiency</td></tr><tr><td rowspan=1 colspan=1> $\overline { { \delta ( s ) } }$ </td><td rowspan=1 colspan=1>Number of hops between 2 communicating nodes at step s</td></tr><tr><td rowspan=1 colspan=1> $\overline { { \mathsf { p } ( s ) } }$ </td><td rowspan=1 colspan=1> $\overline { { \sum _ { i = 0 } ^ { s } - 2 ^ { i } } }$ </td></tr><tr><td rowspan=1 colspan=1> $\overline { { \pi ( r , s ) } }$ </td><td rowspan=1 colspan=1>The node with which node r communicates at step s</td></tr></table>

Table 1: Variables and functions used in our modeling.

Collective operations involve multiple communication steps. Previous works proved that the allreduce requires at least $\log _ { 2 } p$ steps and the transmission of at least $2 \frac { p - \mathrm { \hat { 1 } } } { p } n \approx 2 n$ bytes of data [9]. Hence, the optimal allreduce time can be modeled as $T ( n ) = \alpha \log _ { 2 } p + \beta 2 n$ . However, because each node has 2D ports, bandwidth-optimal algorithms distribute the data equally across all the ports [9, 26, 29, 44], and we can model the allreduce time as $\begin{array} { r } { T ( n ) = \alpha \log _ { 2 } p + \beta \frac { n } { D } } \end{array}$ In practice, however, algorithms have some deficiency compared to optimal, either in the latency or the bandwidth terms (or in both).

We consider three different type of deficiencies: i) latency deficiency (Λ) i.e., how much the latency is higher than the optimal; ii) algorithmic bandwidth deficiency (Ψ), i.e., how many more bytes does the algorithm transmit; iii) congestion bandwidth deficiency (Ξ) i.e., what is the bandwidth slowdown caused by multiple messages of the same collective being forwarded on the same link (as discussed in Sec. 1). We can see deficiencies as multiplicative factors that denote how much an algorithm is distant from the optimal (e.g., a latency deficiency of one means that the algorithm is latency optimal), and we can thus model the allreduce time as:

$$
T ( n ) = \log _ { 2 } p \cdot \alpha \cdot \Lambda + \frac { n } { D } \beta \cdot \Psi \cdot \Xi\tag{1}
$$

For brevity, we refer to Ψ as bandwidth deficiency and to $\Xi$ as congestion deficiency. While Λ and Ψ only depend on the algorithm, the congestion deficiency Ξ depends on the network. To simplify the notation and the discussion, in the following, we are only going to model the three deficiencies Λ, Ψ, and Ξ. We summarize the variables we use in our modeling in Table 1.

## 2.3 State-of-the Art Algorithms

In the following, we review and model the main allreduce algorithms for multidimensional torus, and we summarize in Table 2 their deficiencies, as well as those of the Swing algorithm.

## 2.3.1 Hamiltonian Rings

Ring allreduce algorithm [38, 50] runs a reduce-scatter followed by an allgather. Each node splits its data into p equally sized blocks. For both the reduce-scatter and the allgather, the algorithm performs $p - 1$ steps. Nodes are arranged in a ring, and at each step, each node sends a block to its right neighbor and receives a block from its left neighbor. Because the algorithm performs $2 ( p - 1 ) \approx 2 p$ the latency deficiency is $\begin{array} { r } { \Lambda = \frac { 2 p } { \log _ { 2 } p } } \end{array}$

The algorithm sends ≈ 2n bytes (n in the reduce-scatter and n in the allgather). On multiport networks (assuming 2D ports), it splits the data into 2D parts (of $n / 2 D$ bytes each) and runs one ring algorithm on each part (each sending and receiving to and from a different port). Since it sends a minimal number of bytes and uses all the ports, the algorithm has no bandwidth deficiency (Ψ = 1).

Moreover, because each node only communicates with neighbors on a 1D torus, the algorithm does not have congestion deficiency since each link is used by at most one communication in each direction. In the version optimized for the 2D torus, the four rings that run in parallel are mapped into two edge-disjoint Hamiltonian cycles (one per direction) [26] so that each link is still used by at most one communication per direction (thus $\Xi = 1 )$ . To our knowledge, this algorithm does not work for $D > 2$ . Moreover, the algorithm can build the two edge-disjoint Hamiltonian cycles on an $r \times c 2 \mathrm { D }$ torus only if $r = c \cdot k , k \geq 1$ and the greatest common divisor between r and $c - 1$ is 1, which limits the applicability of the algorithm.

## 2.3.2 Latency-Optimal Recursive Doubling

The latency-optimal recursive doubling algorithm [50] executes $\log _ { 2 } p$ steps (thus it has a latency deficiency Λ = 1). At each step s (we denote steps starting from 0), each node r sends its vector to node $q = r \mathrm { X O R } 2 ^ { s }$ (assuming p is a power of 2) and receives $q \mathrm { ' s }$ vector, which aggregates with its own before moving to the next step. When running on a torus, if the size of each dimension is a power of two, it can keep a shorter distance between communicating nodes by communicating in a different dimension at each step, as shown in Fig. 2.

Each node transmits nlog p bytes of data. To our knowledge, no multiport versions of this algorithm exist, and we model its bandwidth deficiency as $\Psi = D \log _ { 2 } p ,$ . Each node communicates with D nodes at distance 2<sup>i</sup> (one per dimension), with $0 \leq i < { \frac { \log _ { 2 } p - 1 } { D } }$ . For this algorithm, the number of messages forwarded on the most congested link is equal to the distance between communicating nodes<sup>1</sup>. We can thus estimate the congestion deficiency as the sum of the distance between communicating nodes over all the steps, i.e., $\begin{array} { r } { \Xi = D \sum _ { i = 0 } ^ { \frac { \log _ { 2 } p - 1 } { D } } 2 ^ { i } \leq 2 D \sqrt [ { D } ] { p } . } \end{array}$

![](images/620016799b1543b353b4f206d3901dc0c0b2ccfa353e97348871c4906c9ebf43.jpg)

Figure 2: Example of recursive doubling on a 4x4 torus. Wraparound links are not shown.
<table><tr><td>ALGORITHM</td><td>LAT. DEF. (Λ)</td><td>BAND. DEF. (Ψ)</td><td>CONG. DEF. ()  $D { = } 2 D { = } 3 D { = } 4$ </td></tr><tr><td>RING</td><td>2p  $\begin{array} { l } { { \frac { \cdot } { \log _ { 2 } p } } } \\ { 1 } \end{array}$ </td><td>1</td><td>1</td></tr><tr><td>REC.DOUB. (L)</td><td>1</td><td> $D \log _ { 2 } p$ </td><td> $2 D \sqrt [ D ] { p }$ </td></tr><tr><td>REC.DOUB. (B)</td><td>2</td><td>2D</td><td> $\frac { 2 ^ { D } - 1 } { 2 ^ { D } - 2 }$ </td></tr><tr><td>BUCKET</td><td>2DDP log2 P</td><td>1</td><td>1</td></tr><tr><td>SWING (L) SWING (B)</td><td>1 2</td><td> $\overline { { D \log _ { 2 } p } }$  1</td><td> $\scriptstyle { \overline { { { \frac { 4 } { 3 } } D \underbrace { D } _ { \scriptstyle \mathrm { { V } } } p } } }$   $1 . 1 9 \stackrel { ^ { \prime } } { \quad } 1 . 0 \dot { 3 } 1 . 0 0 8$ </td></tr></table>

Table 2: Algorithms deficiencies on D-dimensional torus with $D \geq 2 . ( \mathrm { L } )$ and (B) stands for latency-optimal and bandwidthoptimal (-optimized for recursive doubling) respectively.

Non-power-of-two If the size of a dimension is not a power of two, some extra steps are needed. One possible solution consists in reducing the number of nodes to the largest power of-two $p ^ { \prime } < p \left[ 8 , 1 2 \right]$ . Before starting the allreduce, each node in the range $\left( p ^ { \prime } , p - 1 \right)$ sends its data to a node in the range $( 0 , p ^ { \prime } - 1 )$ . Then, the first $p ^ { \prime }$ nodes run the allreduce and, when completed, send the reduced data to the nodes in the range $\left( p ^ { \prime } , p - 1 \right)$ . This algorithm increases all the deficiencies compared to the case where $p$ is a power of two, but we do not model this explicitly for brevity.

## 2.3.3 Bandwidth-Optimal Recursive Doubling

The classic bandwidth-optimal recursive doubling algorithm (also known as Rabenseifner algorithm [50]) performs an allreduce as a reduce-scatter followed by an allgather. The reduce-scatter and the allgather use recursive doubling (each performing $\log _ { 2 } p$ steps). Differently from the latencyoptimal algorithm, each node divides the data into $p$ blocks $\big \{ b _ { 0 } , \dotsc , b _ { p - 1 } \big \}$ , each of size ${ \frac { n } { p } } .$

At each step, the reduce-scatter halves the size of the transmitted data and doubles the distance between communicating nodes. Thus, each node transmits n bytes of data in the reduce-scatter. The allgather works similarly but reverses the communication pattern, doubling the size of the transmitted data at each step and halving the distance between communicating nodes. The allreduce executes $2 \log _ { 2 } p$ steps $( \Lambda = 2 )$ , and transmits 2n bytes of data.

Sack et al. optimized the algorithm for torus networks [44], similarly to what we described for the latency-optimal algorithm, to reduce its congestion deficiency $\begin{array} { r } { \mathrm { t o } ~ \Xi = \frac { 2 ^ { D } - 1 } { 2 ^ { D } - 2 } } \end{array}$ for $D > 1$ [44]. However, to our knowledge, no multiport versions of this algorithm exist, and its bandwidth deficiency is $\Psi = 2 D$ . Hence, for torus networks we consider this algorithm as bandwidth-optimized rather than bandwidth-optimal.

Non-power-of-2 If the number of nodes p is not a power of 2, the algorithm performs some extra steps [42, 50] that increase the latency and reduce the bandwidth (because transmit extra data). Allreduce implementations can use either similar techniques like those described for the latency-optimal recursive doubling or more sophisticated ones like the 3-2 elimination technique [42] (which increases the bandwidth deficiency to $3 / 2 )$ . However, we found no reference of adaptations to torus networks.

## 2.3.4 Bucket Algorithm

To simplify the exposition, we first describe the algorithm for a a × a 2D torus (with $a \cdot a = p )$ [9]. Each node runs a ring reduce-scatter with the other a − 1 nodes on the same row. This requires $a - 1$ steps, and each node transfers $n { \frac { a - 1 } { a } }$ bytes. Then a ring reduce-scatter with the other a − 1 nodes on the same column, but only on the data already reduced at the previous step (of size $\textstyle { \frac { n } { a } } )$ . Then, each node runs an allgather with all the nodes on the same column and then with all those on the same row.

On a D−dimensional torus, the algorithm performs D reduce-scatter followed by D allgather (each on $\sqrt [ D ] { p }$ nodes <sub>on</sub> <sub>a</sub> <sub>square</sub> <sub>torus).</sub> <sub>Because</sub> <sub>it</sub> <sub>runs</sub> <sub>2D</sub> √D <sub>p</sub> <sub>steps,</sub> <sub>the</sub> <sub>latency</sub> deficiency is $\begin{array} { r } { \Lambda = \frac { 2 D \sqrt [ D ] { p } } { \log _ { 2 } p } } \end{array}$ . To use all the 2 · D ports, the algorithm splits the data into 2 · D parts and concurrently runs 2 · D bucket algorithms (one for each part) [29, 44]. Since the algorithm sends the minimal number of bytes and uses all the ports evenly, the bandwidth deficiency is $\Psi = 1$ . Each of the 2 · D bucket algorithms starts from a different dimension and direction so that, at each step, each link is used by at most one ring per direction (i.e., the congestion deficiency is $\Xi = 1 )$

## 2.3.5 Other Approaches

Topology-Specific Algorithms Researchers proposed several allreduce algorithms [9, 30, 33, 41, 43, 49], some of which optimized for specific topologies [6, 22, 36]. In this work, we focus on those explicitly designed for torus networks, since they are characterized by a lower congestion deficiency.

Automatic Generation of Collective Algorithms Some approaches use linear programming formulations for finding the best collective algorithm given a network specification and the size of the collective [13, 48]. However, this requires solving an NP-hard problem that grows exponentially with scale. Finding a solution for 128 nodes requires up to 11 hours [48], and a new solution might need to be found when changing the number of nodes or the size of the collective. This makes generating collective algorithms for large systems like the 9,000 nodes Google’s TPU v5p pod [15] challenging or even impossible. On the contrary, Swing can seamlessly run on any number of nodes. Moreover, unlike Swing, some of these solutions do not explicitly model the congestion deficiency.

Topology Reconfiguration and In-Network Compute Other solutions improve allreduce performance by reconfiguring the network topology according to the specific traffic pattern [51]. Swing is orthogonal to these approaches and, by reducing the network congestion, can make the expensive network re-configurations less frequent. Last, some algorithms exploit in-network compute capabilities of programmable switches [17, 21, 34, 46] to aggregate data directly in the network, reducing network traffic and improving performance. However, unlike Swing, these solutions require specific switches to be deployed in the network, whereas Swing can seamlessly run on any network.

## 3 Swing Design

By analyzing the algorithms we described, we observe different tradeoffs. The latency-optimal recursive doubling has the lowest latency deficiency. It is thus more suited to small allreduce, where the number of steps executed by the algorithm, rather than the total number of transmitted bytes, dominates the runtime. On the other hand, ring and bucket algorithms are characterized by the lowest bandwidth and congestion deficiency, and we expect them to perform better on large allreduce. The bandwidth-optimized recursive doubling lies somewhere in between since it has a higher bandwidth and congestion deficiency but a lower latency deficiency and would perform better for medium-sized vectors.

With the Swing algorithm, we aim at designing an algorithm with a congestion deficiency Ξ lower than the bandwidth-optimized recursive doubling algorithm by reducing the distance between communicating nodes. We also aim to reduce bandwidth deficiency Ψ by using all the 2D available ports. To simplify the exposition, we first discuss the design of the bandwidth-optimal Swing algorithm on a 1D torus, assuming the number of nodes $p$ is a power of 2 (Sec. 3.1).

Then, we extend it to any number of nodes (Sec. 3.2), and describe its design for tors with more than one dimension (Sec. 4).

## 3.1 Algorithm Design

## 3.1.1 Bandwidth-optimal Algorithm

We describe in the following the design of the Swing algorithm, and we formally prove its correctness in Appendix A. The bandwidth-optimal Swing algorithm runs a reduce-scatter followed by an allreduce. In the reduce scatter, at step s (starting from 0), each node r communicates with a node $\pi ( r , s )$ such that:

$$
\pi ( r , s ) = { \left\{ \begin{array} { l l } { r + \rho ( s ) { \bmod { p } } , } & { { \mathrm { i f ~ } } r { \mathrm { ~ i s ~ e v e n } } } \\ { r - \rho ( s ) { \bmod { p } } , } & { { \mathrm { i f ~ } } r { \mathrm { ~ i s ~ o d d } } } \end{array} \right. }\tag{2}
$$

Where $\begin{array} { r } { \mathsf { p } ( s ) = \sum _ { i = 0 } ^ { s } ( - 2 ) ^ { i } = \frac { 1 - ( - 2 ) ^ { s + 1 } } { 3 } } \end{array}$ . This selection of the communicating peer leads to a communication pattern like the one shown in Figure 1 for a 16 nodes 1D torus. We observe how, at each step, the communicating peer of each node swings from left to right and vice versa (hence the algorithm’s name). Intuitively, unlike recursive doubling, each node reaches distant nodes in fewer hops by short-cutting the ring.

More precisely, at each step, each node communicates with a node at a distance $\ S ( s )$ , with:

$$
\begin{array} { c l c r } { { \displaystyle \ S ( s ) = | \rho ( s ) | = \Big | \sum _ { i = 0 } ^ { s } - 2 ^ { i } \Big | = \frac { 2 ^ { s + 1 } - ( - 1 ) ^ { s + 1 } } { 3 } \le } } \\ { { \le \displaystyle \frac { 2 ^ { s + 1 } + 1 } { 3 } < 2 ^ { s } + \frac { 1 } { 3 } } } \end{array}
$$

Because $\ S ( s )$ is always a natural number, we have $\mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \mathbf { \delta } \delta \mathbf { \delta } \mathbf { \delta } \delta \mathbf { \delta } \delta \delta \mathbf { \delta } \delta \delta \mathbf \delta \delta \delta \delta \mathbf { } \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta \delta $ (it is strictly smaller for $s > 1 )$ . Hence, Swing has a lower congestion deficiency than recursive doubling because of the lower distance between communicating nodes (we estimate precisely the congestion deficiency in Sec. 4).

For simplicity, we first describe the reduce-scatter algorithm using only one port and extend it to use all the 2D ports. In the reduce-scatter each node splits data into p blocks $\left\{ b _ { 0 } , b _ { 1 } , \dotsc , b _ { p - 1 } \right\}$ , each of size ${ \frac { n } { p } } .$ . Each node r runs log p steps, communicating at each step s with the node $\pi ( r , s )$ and halving the size of the transmitted data. At the end of the reduce-scatter, we want each node r to have the fully aggregated block $b _ { r }$

To do so, data transmitted from r to q includes the block $b _ { q } ,$ plus all the blocks that q will transmit to other nodes in the subsequent steps. The allgather works similarly, but each node selects its peer in the reverse order, thus communicating first with the more distant ones. In the first step, each node r sends its block $b _ { r } ,$ , doubling the transmitted data’s size at each step (data transmitted from r to q includes all the blocks that r gathered until step s). Because the algorithm performs $2 \log _ { 2 } p$ steps, its latency deficiency is $\Lambda { = } \frac { \log _ { 2 } p } { 2 }$ . Because it transmits the minimal number of bytes and uses all the ports (as we will show in Sec. 4), its bandwidth deficiency is $\Psi = 1$ . We estimate the congestion deficiency in Sec. 4 when describing the algorithm for torus with more than one dimension.

We summarize the algorithm in Listing 1 for reducescatter (the algorithm for allgather is analogous). The function $\mathsf { g e t \_ r s \_ i d x s }$ computes the indexes of the data blocks that a given node r must send at step step, and relies on the function ${ \mathrm { p i } }$ we defined in Eq. 2. Then, the reduce\_scatter function executes log p steps, and at each step, computes the bitmaps blocks\_s and blocks\_r denoting the blocks of data that must be sent and received. Last, it sends and receives those blocks.

def get\_rs\_idxs(r, step, p, blocks):   
if step >= log2(p): return   
for s in range(step, int(log2(p))):   
peer = pi(r, s, p)   
# Set to 1 the node I directly reach   
blocks[peer] = 1   
# and those that it will reach   
get\_rs\_idxs(peer, s+1, p, blocks)   
def reduce\_scatter(r, p, data):   
for s in range(0, int(log2(p))):   
blocks\_s = blocks\_r = [0]\*p   
dest = pi(r, s)   
get\_rs\_idxs(r, s, p, blocks\_s)   
get\_rs\_idxs(peer, s, p, blocks\_r)   
# Send blocks where blocks\_s[i]=1,   
# recv blocks where blocks\_r[i]=1   
sendrecv(dest, data, blocks\_s, block\_r)  
Listing 1: Swing reduce-scatter pseudocode.

We can transmit non-contiguous data using, for example, MPI indexed datatypes. However, because communicating non-contiguous data can introduce overhead [25, 47], in the allreduce, we logically remap the blocks (i.e., without any actual memory movement) so that each node sends contiguous data. Indeed, even if the algorithm shuffles the block in the reduce-scatter, they are eventually placed again in the proper order in the buffers by the allgather. Moreover, by sending contiguous data, we also guarantee that the algorithm works with non-commutative reduction operators [42, 49].

## 3.1.2 Latency-optimal Algorithm

The latency-optimal Swing algorithm uses the same communication pattern as the bandwidth-optimal one, but instead of running a reduce-scatter followed by an allgather, at each step each node exchanges its entire vector with that of its peer (similarly to the latency-optimal recursive doubling). The algorithm only requires $\log _ { 2 } p$ steps (Λ = 1) but transmits $n \cdot \log _ { 2 } p$ bytes $( \Psi = D \log _ { 2 } p$ because the algorithm uses all the ports). We estimate the congestion deficiency in Sec. 4 when describing the algorithm for torus with more than one dimension.

## 3.2 Non-power-of-two Nodes

When $p$ is even but not a power of 2, some nodes can receive the same block of data twice (one of which in the last step, see Appendix A.2). Thus, in that case, it is enough for each node not to send the same data block twice. Because no extra data is sent compared to the power of two cases, deficiencies do not increase.

If $p$ is odd, we run the algorithm on $p - 1$ nodes, while node $p - 1$ at each step sends $( p - 1 ) / 2 ^ { s }$ of its blocks to the corresponding $( p - 1 ) / 2 ^ { s }$ nodes (and receiving from those its block). We show this through an example in Fig. 3 for a 1D torus with 7 nodes (we only show the first two steps). The first 6 nodes run the algorithm for even nodes as usual. At step 0 the last node sends (and receives) <sup>n</sup> bytes to nodes 0, 1, and 2. At step 1, the last node sends <sup>n</sup> bytes to node 3 and 4, and in the last step <sup>n</sup> bytes to node 5. This slightly increases the bandwidth deficiency (by a 1/p additive factor).

![](images/1125ffa955e91c680a44266aa8478ec5fa9c3d347cea7bb5259567e384d45b39.jpg)  
Figure 3: First 2 step of the Swing algorithm on a 1D torus with 7 nodes.

## 4 Design for Multidimensional Tori

In Sec. 3.1, we described the design of the Swing algorithm for 1D torus. We now discuss how to extend it to square (Sec. 4.1) and non-square (Sec. 4.2) torus with more than one dimension.

## 4.1 Square Tori

Like the recursive doubling algorithms optimized for tori (discussed in Sec. 2.3.2 and Sec. 2.3.3), in the Swing algorithm (both the latency- and the bandwidth-optimal) each node communicates on one dimension at a time. Formally, at step s, each node communicates on the dimension $\mathbf { \omega } _ { \mathfrak { o } } ( s ) = s$ mod D. We define with $\mathbf { \sigma } { \mathfrak { o } } ( s ) = \lfloor { \frac { s } { D } } \rfloor$ the step of the algorithm relative to a specific dimension. For example, on a 2D torus, the third step of the algorithm is the second step executed in the first dimension (i.e., because we count steps starting from 0, $\sigma ( 2 ) = \lfloor 3 / 2 \rfloor = 1 )$ .

We denote the coordinates of a node with $\left( a _ { 0 } , a _ { 1 } , \ldots , a _ { D - 1 } \right)$ Then, at step s, each node communicates with a node with the same coordinates, except for the coordinate $a _ { \infty ( s ) } . \operatorname { I f } a _ { \infty ( s ) }$ is even, the coordinate $a _ { \infty ( s ) }$ is then replaced with $( a _ { \mathfrak { O } ( s ) } +$ $\ S ( \sigma ( s ) )$ mod $d _ { \infty ( s ) }$ (if odd, we flip the sign before $\delta ( \sigma ( s ) ) )$ .

To use all the $2 \cdot D$ ports, Swing splits the data into $2 \cdot D$ parts and runs one allreduce on each. To avoid increasing the congestion deficiency, we must guarantee that, at each step, each of these 2 · D collectives use different links. Swing runs D of these collectives (that we call plain collectives), each starting from a different dimension, using the algorithm described above. Swing runs the remaining D collectives (which we call mirrored collectives) with the same approach but starting from the opposite direction than that of the corresponding plain collective. By doing so, each of the 2 · D allreduce uses a different port at each step.

![](images/dedeed8ef05bfe5eb837735c59faa5f069009ddfce84eff868b59c0c61b07630.jpg)  
Figure 4: First step of the Swing algorithm on a 4x4 torus.

We show this through an example in Figure 4 on a $4 \times 4$ torus by showing the first step of the Swing algorithm. Node 0 runs a plain collective on the horizontal dimension exchanging data with node 1, and one in the vertical dimension with node 4. The two mirrored allreduce inverts the directions, exchanging data with node 3 in the horizontal dimension and node 12 in the vertical one.

Whereas both latency and bandwidth deficiencies are unaffected by the number of dimensions, congestion deficiency decreases with the number of dimensions due to increased bisection bandwidth. Intuitively, the more dimensions the torus has, the more communications the algorithm does with nodes at a closer distance before moving to higher distances. Because Swing halves the data size at each step, when a node needs to communicate with a distant node, data size becomes smaller and is thus less affected by congestion.

We can model the bandwidth term of the Swing allreduce as:

$$
{ \frac { n } { 2 D } } \beta \sum _ { s = 0 } ^ { \log _ { 2 } ( p ) - 1 } { \frac { \delta ( \sigma ( s ) ) } { 2 ^ { s + 1 } } }
$$

I.e., at each step s Swing halves the size of the data and, because the distance between communicating nodes at step s is $\ S ( \sigma ( s ) )$ , there is at least one link shared by $\ S ( \sigma ( s ) )$ , proportionally increasing the time to transmit one byte.

We can estimate the congestion deficiency by dividing this quantity by $( n \beta ) / D$ . Instead of deriving a hardly readable closed form, we report in Table 2 the values for different dimensions and for $p  \infty$ (since the congestion deficiency increases with p). If $D \geq 3 .$ , the Swing algorithm has a congestion deficiency $\Xi < 1 . 0 0 3 ( \mathrm { i . e . }$ ., lower than 3%). To estimate the latency-optimal version’s congestion deficiency, we sum the distances over all the steps, similar to what we did in Sec. 2.3.2 for the latency-optimal recursive doubling algorithm. I.e.:

$$
\Xi = D \sum _ { s = 0 } ^ { \frac { \log _ { 2 } { ( p ) } - 1 } { D } } \delta ( s ) \leq { \frac { 4 } { 3 } } D \sqrt [ { D } ] { p }
$$

We want to remark that the state-of-the-art latency-optimal and bandwidth-optimized recursive doubling algorithms described in Sec. 2.3.2 and Sec. 2.3.3 only use one port. In principle, we could extend them to use 2D ports by using the same approach we used for Swing, running D plain and D mirrored collectives. However, as we show in Sec. 5.1, they will perform strictly worse than Swing. Indeed, while mirroring decreases their bandwidth deficiencies, their congestion deficiencies are still higher than that of Swing due to the higher distance between communicating nodes.

## 4.2 Non-Square Tori

If not all the dimensions have equal size, the algorithm completes all the steps in one dimension while there are still steps to execute in other dimensions. If $d _ { m i n }$ is the smallest dimension, for the first $D \cdot \log _ { 2 } ( d _ { m i n } )$ the algorithm behaves exactly like in a $d _ { m i n } \times \ldots \times d _ { m i n }$ torus. After that, no data is sent anymore on that dimension, and the algorithm proceeds on the remaining ones. However, from that point on, it does not use all the available ports.

Indeed, since data is not transmitted anymore into one of the dimensions, the ports on that dimension are not used. If $d _ { m i n }$ is large enough, this has a limited impact because the size of the transmitted data decreases after each step. We show this through an example in Fig. 5 on a $2 \times 4$ torus where to not clutter the figure, we report only the communications performed by node 0. In step 2 (the last step), all the 4 collectives communicate on the horizontal dimension since each node has already reached all the nodes in their column.

While there is no difference in latency and bandwidth deficiency, the congestion deficiency increases compared to a square torus. In practice, it will be somewhere between that of an equivalent 1D torus (in the worst case) and of a perfectly square D-dimensional torus with the same number of nodes. The actual congestion deficiency depends on the relative differences between the dimensions. We denote with $d _ { m i n }$ the smallest dimension and with $d _ { m a x }$ the largest one and we consider, as a worst case, a $d _ { m i n } \times d _ { m i n } \times . . . \times d _ { m a x }$ torus.

![](images/92b8a8cd3e00684529228f1056111e7b0f48d5f865c5bb6484efc42ab96882d8.jpg)  
Figure 5: Multiport Swing collective on a 2x4 torus.

The algorithm uses all the ports for the first $D \cdot \log _ { 2 } ( d _ { m i n } )$ steps and behaves as it runs on a D-dimensional torus with $d _ { m i n } ^ { D }$ nodes. After that, it used only two ports for the remaining steps, behaving as it runs on a 1D torus, but starting from step $s = 1 0 \mathbf { g } _ { 2 } d _ { m i n }$ and on data of size $\begin{array} { r } { \frac { n } { 2 \cdot 2 ^ { D \log _ { 2 } d _ { m i n } } } = \frac { n } { 2 d _ { m i n } ^ { D } } } \end{array}$ . We denote the congestion deficiency of this second phase as:

$$
\begin{array} { r l r } {  { \Xi _ { \mathcal Q } = \frac { 1 } { 2 \cdot d _ { m i n } ^ { D } } \sum _ { s = \log 2 } ^ { \log _ { 2 } ( d _ { m a x } ) - 1 } \frac { 2 ^ { s + 1 } - ( - 1 ) ^ { s + 1 } } { 3 \cdot 2 ^ { s + 1 - \log _ { 2 } d _ { m i n } } } \approx } } \\ & { } & \\ & { } & { \approx \frac { 1 } { 6 \cdot d _ { m i n } ^ { D } } \sum _ { s = \log 2 } ^ { \log _ { 2 } ( d _ { m a x } ) - 1 } 2 ^ { \log _ { 2 } d _ { m i n } } = } \\ & { } & \\ & { } & { = \frac { ( \log _ { 2 } ( d _ { m a x } / d _ { m i n } ) ) } { 6 \cdot d _ { m i n } ^ { D - 1 } } } \end{array}\tag{3}
$$

We can then approximate the congestion deficiency for rectangular tori by summing the one for square tori to the one in Eq.3 (that is 0 for square tori). Generally, the higher the ratio between the largest and the smallest dimension, the more steps the algorithm executes not using all the available 2D ports. Nevertheless, we show in Sec. 5.2 that Swing still outperforms state-of-the-art algorithms by up to 3x, except on very large allreduce (≥ 128MiB).

## 5 Experimental Evaluation

We evaluate the performance of the Swing algorithm on several torus and torus-like networks by comparing it with the best state-of-the-art algorithms described in Sec. 2.3. We implemented all these algorithms in the Structural Simulation Toolkit (SST [1]), a packet-level network simulator. We sim ulate networks with 400Gb/s links with 100ns latency and 300ns of per-hop packet processing latency [19, 28].

Since each node has 2D ports, the maximum injection bandwidth of a node is 2 · D · 400Gb/s. Also, in all the plots, we show the goodput, i.e., how many bytes are reduced per time unit. Because the allreduce needs to send at least twice the number of bytes in the vector [9], the peak goodput is half the injection bandwidth (i.e., D · 400Gb/s).

In the following, we analyze the performance on 2D square (Sec. 5.1) and rectangular tori (Sec. 5.2), higher-dimensional tori (Sec. 5.3), and other torus-like topologies (Sec. 5.4). Even tually, we summarize the results (Sec. 5.5).

## 5.1 Performance on 2D Square Torus

In Fig. 6, we show the performance evaluation on a 64x64 2D torus with 4,096 nodes. In the main plot, we show the goodput of the allreduce for different vector sizes, with each line representing a different algorithm. For the Swing algorithm, for each size we only report the best between the latencyand bandwidth-optimal versions, and we annotate the point where we switch from the latency-optimal to the bandwidthoptimal algorithm with a large dot. We do something similar for recursive doubling as well.

![](images/f2fd6216cd62017062e83493ecd673298d46fa34cae631d5591c4577762e83ec.jpg)

Figure 6: Goodput of allreduce algorithms on a 64x64 2D Torus topology with 4,096 nodes. The small plot in the bottom left reports runtime for small allreduce (ranging from 32B to 32KiB). The runtime for 32B allreduce is annotated using the same one-letter labels as in the main plot. The top left inner plot shows the goodput gain of Swing compared to the best-known state-of-the-art algorithm, and the letters on top of each datapoint denote the name of the best-known algorithm.

The zoomed-in plot in the bottom left shows the runtime of each algorithm for allreduce on small vectors (from 32B to 32KiB). We also denote the runtime for 32B allreduce for each algorithm, using the same one-letter labels used in the main plot. Because the runtime of the ring algorithm for small vectors is orders of magnitude larger than the other algorithms, it is always out of scale (the time is nevertheless annotated on the top of the small plot).

Last, the top left plot shows, for each allreduce size, the goodput gain of Swing compared to the best-known algorithm as a function of the allreduce size. For example, a 100% gain denotes Swing is 2x faster than the best state-of-the-art algorithm. The letter at each data point represents the name of the best-known algorithm.

For completeness, in this plot, we also show our improved version of recursive doubling, which uses all the ports (denoted as Mirrored Recursive Doubling) using the same plain and mirrored allreduce technique used by Swing (and described in Sec. 4). Swing consistently outperforms our mirrored recursive doubling at any size due to the lower congestion deficiency, and we thus exclude it from the comparison and from the subsequent results.

By analyzing the results, we observe that Swing outperforms all the other allreduce algorithms for vectors ranging from 32B to 32MiB due to the lower latency deficiency compared to the ring and bucket algorithms and the lower bandwidth deficiency compared to the latency-optimal recursive doubling algorithm. We observe more than 2x improvement over the recursive doubling algorithm for 2MiB allreduce.

The bucket algorithm performs better than Swing starting from 128MiB due to its lower congestion deficiency, which compensates for the higher latency deficiency on large vectors. This is instead not the case for the ring algorithm, characterized by a higher latency deficiency than the bucket algorithm. Moreover, we observe that on 512MiB, Swing achieves around 77% of the peak goodput, which is what we would expect from our modeling. Indeed, a congestion deficiency of 1.19 on a 2D torus (see Table 2) means Swing can reach at most 81% of peak goodput.

By analyzing the two small inner plots, we observe up to 50% improvement for small vectors (≤ 32KiB) compared to the latency-optimal recursive doubling algorithm. This is partly due to the lower congestion deficiency, but mostly to the shorter distance between communicating nodes, which reduces the latency α (although we did not explicitly model it so as not to burden the notation). We observe the highest goodput gains (around 120%) for 2MiB vectors. This is indeed the sweet spot where the recursive doubling algorithm performs poorly, and the performance of the bucket and ring algorithms is still severely affected by their higher latency deficiency.

## 5.1.1 Scaling

We then analyze the performance of Swing on 2D torus of different sizes. We show in Fig. 7 the goodput gain of Swing over the best-known algorithm at each allreduce size and for networks ranging from 64 to 16,384 nodes. We observe that Swing outperforms state-of-the-art algorithms regardless of the network size, for up to 32MiB allreduce.

Moreover, we can see that the maximum Swing gain increases when increasing the network size. Indeed, the larger the network, the larger the impact of latency deficiency on performance. As a consequence, both the bucket and ring algorithm performance decreases when increasing the number of nodes (and the Swing gain increases).

Nevertheless, the bucket algorithm outperforms Swing for large vectors (≥ 128MiB). Indeed, when increasing the network size, Swing congestion deficiency increases. However, as estimated in Table 2 and as shown in the figure, on 2D torus, we expect at most a negative gain of around 20% (i.e., a peak bandwidth of around 80%) regardless of network size.

![](images/7bed876fb16841ca7ed8f4f287a31cb09fdfeb424fc4e139fbf0b47b94565756.jpg)  
Figure 7: Swing goodput gain on square torus networks ranging from 64 to 16,384 nodes.

## 5.1.2 Bandwidth Impact

To analyze Swing performance for different network bandwidths, we show in Fig. 8 the goodput gain for 8x8 torus networks with bandwidth ranging from 100 Gb/s to 3.2 Tb/s. We observe consistent gains over the best-known state-of-theart algorithm regardless of the network bandwidth.

For low bandwidths, the relative impact of bandwidth and congestion deficiencies on performance is higher, and the gain of Swing over recursive doubling for small messages increases. At higher bandwidth, the relative impact of congestion deficiency is lower, and the maximum gain of Swing for small allreduce decreases. At the same time, however, Swing is not outperformed anymore by the bucket algorithm for large allreduce. For example, on 3.2 Tb/s networks, Swing outperforms all the other algorithms even for 512MiB allreduce.

![](images/a931186b8b365d7e8ca8ff03d682fced13ad5a0e9db5e9f427b40299e9eb087f.jpg)  
Figure 8: Swing goodput gain on 8x8 torus networks with network bandwidth ranging from 100 Gb/s to 3.2 Tb/s.

## 5.2 Performance on Rectangular Tori

As discussed in Sec. 4.2, the congestion deficiency of the Swing algorithm increases if the torus dimensions are not all equal, proportionally to the ratio between the sizes of the largest and smallest dimension. The ring algorithm is instead unaffected by the shape of the torus, because the Hamiltonian rings span over all the nodes (as long as the conditions discussed in Sec. 2.3.1 are satisfied).

On the other hand, the shape of the torus negatively impacts the bucket algorithm’s latency deficiency. Indeed, if some torus dimensions are larger than the others, some of the 2D concurrent collectives might move from dimension i to dimension i + 1, whereas there are still collectives running on dimension i + 1. We show this through an example in Fig. 9, where at step 1, one bidirectional ring moves from the vertical to the horizontal dimension while the other bidirectional ring is still running.

![](images/d2aef1ade9781bd503e670da5ce1515d0eaf5d3abdc1db41cd32afeb7c0812bd.jpg)  
Figure 9: First steps of the Bucket algorithm on a 2x4 torus.

This is usually detrimental to performance, and it is better if all the collectives synchronously move from one dimension to the next one [44]. Thus, each step is completed only after all the collectives running on the largest dimension are completed. Hence, if $d _ { m a x }$ is the size of the largest dimension, the latency deficiency becomes $\begin{array} { r } { \Lambda = { \frac { 2 D \cdot d _ { m a x } } { \log _ { 2 } p } } } \end{array}$ . Bandwidth and congestion deficiencies are instead unaffected. In a nutshell, this means that the latency deficiency of the bucket algorithm is the same as that for a $. d _ { m a x } \times d _ { m a x } \cdot \cdot \cdot \times d _ { m a x }$ torus.

For these reasons, we show in Fig. 10 the goodput of the different algorithms for different torus networks, all with 1,024 nodes but with different rectangular shapes. First, we observe that, as expected, the ring algorithm is unaffected by the shape of the torus, and outperforms both the bucket and Swing algorithms for allreduce larger than 512MiB. On the other hand, the latency deficiency of the bucket algorithm increases proportionally to the ratio between the largest and the smallest dimensions, reducing its performance for small and medium vectors. This is visible, for example, by analyzing how the goodput for large allreduce decreases when moving from a 64x16 to a 256x4 torus.

Last, Swing performance decreases compared to a square torus due to its higher congestion deficiency for rectangular torus networks. Nevertheless, we observe that Swing still outperforms the other algorithms up to 32MiB regardless of the network shape (up to 3x on the 128x8 and 256x4 torus).

![](images/2bf5f5dc5e1b7eecdf2d5c413ff9076f1f1105bc51d2bc411333db1fd47b4c2e.jpg)

![](images/8ec60649b77f1f4d38c76abf9c065f14c70e9ae84c15bdd48bfcbee43f74370b.jpg)

![](images/745f16ee548ca30cc48002fa07899641776b3f3cdfff2d9532a3f41622bfe4ee.jpg)  
Figure 10: Goodput on 2D torus with 1,024 nodes and different rectangular shapes: 64x16, 32x8, and 256x4.

## 5.3 Performance for 3D and 4D Torus

As discussed in Sec. 4 and summarized in Table 2, the performance of the allreduce algorithm for multidimensional torus also depends on the number of dimensions. Thus, we evaluate the performance of the different allreduce algorithms on $8 ^ { 2 }$ $8 ^ { 3 }$ , and $8 ^ { 4 }$ torus networks.

![](images/74aa2f368c8f0a824d425784a1031056c6370ece80abc7aeb28ebfdfe6e14378.jpg)

![](images/e3a008b1802154c1a93a7663b991441b50c53a034145a5c5019186c4033bf54c.jpg)

![](images/02207140956079505f21ab480bfbd92b69b18bb5e09328fa41bca646f9f61b4d.jpg)  
Figure 11: Goodput on higher-dimensional torus networks: 2D 8x8, 3D (8x8x8), and 4D (8x8x8x8).

We report the evaluation result in Fig. 11. We do not include the Hamiltonian ring algorithm in the 3D and 4D torus results since it only works for 2D torus networks. When increasing the number of dimensions, the goodput gain of Swing increases because, as shown in Table 2 and discussed in Sec. 4, the congestion deficiency drops to 3% on 3D torus and to 0.8% on 4D torus. Consequently, for 3D and 4D torus networks, Swing outperforms by up to 2x all existing algorithms on allreduce rangingfrom 32B to 2GB.

## 5.4 Performance on Torus-Like Topologies

Some topologies like HammingMesh [26] and HyperX [3,20] extend torus by adding additional links, thus increasing the network bisection bandwidth. Seen from a different perspective, those extra links allow distant nodes to communicate crossing fewer hops, decreasing Swing congestion deficiency.

## 5.4.1 Performance on HammingMesh

HammingMesh [26] groups nodes into square boards. Each board is a 2D mesh, and nodes on the same column (or row) located at the edge of the boards are connected together using fat trees. Due to its higher performance and flexibility compared to a torus a similar topology is used, for example, to interconnect TPUv4 devices [31]. Because of the extra links, the congestion deficiency of Swing on a HammingMesh is lower than that on a 2D torus. Moreover, for a fixed number of nodes, having smaller boards increases the number of extra (fat tree) links and, thus, decreases the congestion deficiency.

![](images/898253e031f9410ae3360df09b297d92810b522e4b9e8f10d71d6b39fcab9ca7.jpg)  
Figure 12: Goodput on a 4,096 nodes Hx2Mesh.

We show in Fig. 12 the performance of the different algorithms for a Hx2Mesh network with 4,096 nodes (2x2 boards arranged in a 32x32 configuration). For such configuration, Swing outperforms the state-of-the-art algorithms at any size, up to 2.5x for 2MiB allreduce. Moreover, because of the lower congestion deficiency, we observe how the peak Swing performance is higher compared to a 2D torus with the same number of nodes (Fig. 6). Last, we also observe a runtime reduction for all the algorithms for small vectors, since nodes on the same board on HammingMesh are connected through PCB traces, with lower latency than optical network cables.

In Fig. 13 we instead report the results for a HammingMesh with the same number of nodes (4,096), but using 4x4 boards (4x4 boards arranged in a 16x16 configuration). This configuration is a middle point between the torus topology and the Hx2Mesh since it has more extra links than a torus, but fewer than a Hx2Mesh. Due to fewer extra links compared to Hx2Mesh, on Hx4Mesh Swing has a higher congestion deficiency, as we can see starting from 128MiB allreduce.

![](images/27366382d4a9f5c378e75fccbbd408c7bdb7ab8ae5910ca20c5d8276a8fa0ca0.jpg)  
Figure 13: Goodput on a 4,096 nodes Hx4Mesh.

## 5.4.2 Performance on 2D HyperX

Last, we report in Fig. 14 the performance on a 4,096 2D HyperX topology [3] (which can be seen as a HammingMesh with 1x1 boards [26]). HyperX connects each node to every node in the same row and column. Because in Swing each node communicates only with nodes on the same row (or the same column), on HyperX Swing does not experience any congestion deficiency. We indeed observe from the plot that Swing outperforms all the other algorithms at any allreduce size. Moreover, the maximum goodput gain increases from 2.5x in Hx2Mesh and Hx4Mesh, to 3x in HyperX.

![](images/3a8e23c365a245905aff343fff270c0a2a656c88cedeba541ea2336eecb8f7f1.jpg)  
Figure 14: Goodput on a 4,096 nodes HyperX.

## 5.5 Summary

Last, we summarize all the presented results in Fig. 15, where we report the distribution of Swing goodput gain over the best algorithm at each message size for the different scenarios we analyzed. We show data for allreduce sizes up to 512MiB since these are the sizes practically used in existing HPC [14] and machine learning workloads [35] and larger allreduce are usually split into smaller ones to overlap communication and computation better.

For each box, the triangle shows the median across the allreduce sizes. The left and right sides of the box represent the first (Q1) and third (Q3) quartile, respectively. The left whisker denotes the smallest point larger than Q1−1.5·(Q3− Q1), whereas the right whisker the biggest point smaller than $Q 3 + 1 . 5 \cdot ( Q 3 - Q 1 )$ . Empty dots outside the whiskers are considered outliers.

![](images/232495e034a4184f836efc354334f11abb44978c41aa65394e58fe63f51b0ec8.jpg)  
Figure 15: Summary of Swing goodput gain on different topologies.

First, by observing the performance on square torus networks, we see that Swing median and maximum goodput gain increases with the network size (going from 8x8 to 128x128 torus). As discussed in Sec. 5.1, the maximum negative gain also increases with network size, but is at most around 20% and only occurs for large allreduce (≥ 128MiB).

For rectangular torus networks, Swing median and maximum goodput gain increase proportionally to the ratio between the maximum and minimum-sized dimension (i.e., going from 64x16 to 256x4 torus), up to 3x for 128x8 torus. For 256x4 torus, Swing performs around 60% worse than the ring algorithm on 512MiB allreduce.

Increasing the network bandwidth has a positive effect on Swing goodput gain. Although the maximum goodput gain decreases, for higher bandwidths, Swing outperforms all the state-of-the-art algorithms at any allreduce size. Regardless of the bandwidth, the median Swing goodput gain across different allreduce sizes stands around 25%.

Swing goodput gain also increases with the number of dimensions (moving from 8x8 to 8x8x8x8 torus) since each node has additional one-hop distant nodes. Because in the reduce-scatter nodes communicate first with their neighbors, and halve the data size at each step, Swing can further reduce the transmitted data size before nodes need to communicate with more distant ones. On one side, this increases the maximum goodput gain up to 2x. On the other side, it outperforms all the other algorithms at any size.

Last, Swing provides consistent performance gains even on other torus-like topologies such as HammingMesh and HyperX. When comparing HammingMesh with a torus with the same number of nodes (i.e., 64x64), we observe higher goodput gains on HammingMesh, due to the extra links compared to the torus, which helps in reducing Swing congestion deficiency. Also, on both Hx2Mesh and HyperX, Swing outperforms the other algorithms regardless of the allreduce size.

Overall we observe a median goodput ranging between 20% and 50%, and a maximum goodput gain of 3x. This underlines the advantages of using the Swing allreduce algorithm on torus and torus-like networks of any shape and number of dimensions and at any network bandwidth.

## 6 Discussion

Extension to Other Collectives Although in this work we focus on allreduce (and, indirectly, on reduce-scatter and allgather), a similar approach can be adopted for other collective operations. Namely, Swing can replace the recursive doubling algorithm for all those collectives where it is used (e.g., broadcast and reduce).

Routing Impact In all our experiments, we used minimal adaptive routing. I.e., packets are forwarded on the least congested shortest path. Because in all the analyzed algorithms, each node only communicates with others on the same row/column, traffic is evenly distributed across links. Sending packets on non-shortest paths would unnecessarily increase network traffic and decrease performance.

Swing Performance on Full-Bandwidth Topology On full-bandwidth topologies (e.g., non-blocking fat trees), both Swing and recursive doubling will not have any congestion deficiency, and we expect them to have the same performance.

## 7 Conclusions

Due to the relevance of torus networks in high-performance machine learning systems, in this work, we presented Swing, a new allreduce algorithm for torus networks. To motivate Swing design, we modeled the latency, bandwidth, and congestion deficiencies, of Swing and of the best state-of-the-art algorithms. Our modeling highlights the shortcomings of existing allreduce algorithms for torus networks, especially for small- and medium-sized allreduce.

We then presented the Swing design. Swing performs a logarithmic number of steps and transmits a minimal number of bytes. To reduce the impact of the torus low bisection bandwidth, Swing shortcuts the torus, reducing the distance between communicating nodes and, thus, the congestion deficiency. Last, we extensively evaluated Swing performance and compared it against the best state-of-the-art algorithms, for different node counts, network bandwidths, shapes, number of dimensions, and topologies. Our evaluation shows improvements up to 3x on all practically used allreduce sizes.

## Acknowledgments

We thank the anonymous NSDI reviewers and our shepherd, Philip Levis, for their constructive feedback. This work was supported by Sapienza University under the SEED-2022 and "Progetti Grandi 2023" funding schemes; by UrbanTwin, an ETH Board Joint Initiatives project; and by EuroHPC-JU under grant agreement RED-SEA, No 055776. Daniele De Sensi is a member of the Gruppo Nazionale Calcolo Scientifico - Istituto Nazionale di Alta Matematica (GNCS-INdAM).

## References

[1] Helgi Adalsteinsson, Scott Cranford, David A. Evensky, Joseph P. Kenny, Jackson Mayo, Ali Pinar, and Curtis L. Janssen. A simulator for large-scale parallel computer architectures. Int. J. Distrib. Syst. Technol., 1(2):5773, apr 2010.

[2] N.R. Adiga, G. Almasi, G.S. Almasi, Y. Aridor, R. Barik, D. Beece, R. Bellofatto, G. Bhanot, R. Bickford, M. Blumrich, A.A. Bright, J. Brunheroto, C. Cascaval, J. Castanos, W. Chan, L. Ceze, P. Coteus, S. Chatterjee, D. Chen, G. Chiu, T.M. Cipolla, P. Crumley, K.M. Desai, A. Deutsch, T. Domany, M.B. Dombrowa, W. Donath, M. Eleftheriou, C. Erway, J. Esch, B. Fitch, J. Gagliano, A. Gara, R. Garg, R. Germain, M.E. Giampapa, B. Gopalsamy, J. Gunnels, M. Gupta, F. Gustavson, S. Hall, R.A. Haring, D. Heidel, P. Heidelberger, L.M. Herger, D. Hoenicke, R.D. Jackson, T. Jamal-Eddine, G.V. Kopcsay, E. Krevat, M.P. Kurhekar, A.P. Lanzetta, D. Lieber, L.K. Liu, M. Lu, M. Mendell, A. Misra, Y. Moatti, L. Mok, J.E. Moreira,

B.J. Nathanson, M. Newton, M. Ohmacht, A. Oliner, V. Pandit, R.B. Pudota, R. Rand, R. Regan, B. Rubin, A. Ruehli, S. Rus, R.K. Sahoo, A. Sanomiya, E. Schenfeld, M. Sharma, E. Shmueli, S. Singh, P. Song, V. Srinivasan, B.D. Steinmacher-Burow, K. Strauss, C. Surovic, R. Swetz, T. Takken, R.B. Tremaine, M. Tsao, A.R. Umamaheshwaran, P. Verma, P. Vranas, T.J.C. Ward, M. Wazlowski, W. Barrett, C. Engel, B. Drehmel, B. Hilgart, D. Hill, F. Kasemkhani, D. Krolak, C.T. Li, T. Liebsch, J. Marcella, A. Muff, A. Okomo, M. Rouse, A. Schram, M. Tubbs, G. Ulsh, C. Wait, J. Wittrup, M. Bae, K. Dockser, L. Kissel, M.K. Seager, J.S. Vetter, and K. Yates. An overview of the bluegene/l supercomputer. In SC ’02: Proceedings of the 2002 ACM/IEEE Conference on Supercomputing, pages 60–60, 2002.

[3] Jung Ho Ahn, Nathan Binkert, Al Davis, Moray McLaren, and Robert S. Schreiber. Hyperx: Topology, routing, and packaging of efficient large-scale networks. In Proceedings of the Conference on High Performance Computing Networking, Storage and Analysis, SC ’09, New York, NY, USA, 2009. Association for Computing Machinery.

[4] Yuichiro Ajima, Takahiro Kawashima, Takayuki Okamoto, Naoyuki Shida, Kouichi Hirai, Toshiyuki Shimizu, Shinya Hiramoto, Yoshiro Ikeda, Takahide Yoshikawa, Kenji Uchida, and Tomohiro Inoue. The tofu interconnect d. In 2018 IEEE International Conference on Cluster Computing (CLUSTER), pages 646–654, 2018.

[5] Albert Alexandrov, Mihai F. Ionescu, Klaus E. Schauser, and Chris Scheiman. Loggp: Incorporating long messages into the logp model for parallel computation. Journal of Parallel and Distributed Computing, 44(1):71–79, 1997.

[6] George Almási, Philip Heidelberger, Charles J. Archer, Xavier Martorell, C. Chris Erway, José E. Moreira, B. Steinmacher-Burow, and Yili Zheng. Optimization of mpi collective communication on bluegene/l systems. In Proceedings of the 19th Annual International Conference on Supercomputing, ICS ’05, page 253–262, New York, NY, USA, 2005. Association for Computing Machinery.

[7] Amazon. AWS Trn1 Architecture. https: //awsdocs-neuron.readthedocs-hosted.com/ en/v2.3.0/general/arch/neuron-hardware/ trn1-arch.html, 2023. Accessed: 06-Mar-2023.

[8] AMOTZ BAR-NOY, SHLOMO KIPNIS, and BARUCH SCHIEBER. An optimal algorithm for computing census functions in message-passing systems. Parallel Processing Letters, 03(01):19–23, 1993.

[9] M. Barnett, R. Littlefield, D.G. Payne, and R. Vandegeijn. Global combine algorithms for 2-d meshes with wormhole routing. Journal of Parallel and Distributed Computing, 24(2):191–201, 1995.

[10] Tal Ben-Nun and Torsten Hoefler. Demystifying parallel and distributed deep learning: An in-depth concurrency analysis, 2018.

[11] Brett Bode, Michelle Butler, Thom Dunning, Torsten Hoefler, William Kramer, William Gropp, and Wen-mei Hwu. The Blue Waters Super-System for Super-Science, pages 339–366. 11 2017.

[12] JEHOSHUA BRUCK and CHING-TIEN HO. Efficient global combine operations in multi-port messagepassing systems. Parallel Processing Letters, 03(04):335–346, 1993.

[13] Zixian Cai, Zhengyang Liu, Saeed Maleki, Madanlal Musuvathi, Todd Mytkowicz, Jacob Nelson, and Olli Saarikivi. Synthesizing optimal collective algorithms. In Proceedings of the 26th ACM SIGPLAN Symposium on Principles and Practice of Parallel Programming, PPoPP ’21, page 62–75, New York, NY, USA, 2021. Association for Computing Machinery.

[14] Sudheer Chunduri, Scott Parker, Pavan Balaji, Kevin Harms, and Kalyan Kumaran. Characterization of mpi usage on a production supercomputer. In SC18: International Conferencefor High Performance Computing, Networking, Storage and Analysis, pages 386–400, 2018.

[15] Google Cloud. Enabling next-generation ai workloads: Announcing tpu v5p and ai hypercomputer, 2024.

[16] David Culler, Richard Karp, David Patterson, Abhijit Sahay, Klaus Erik Schauser, Eunice Santos, Ramesh Subramonian, and Thorsten von Eicken. Logp: Towards a realistic model of parallel computation. SIGPLAN Not., 28(7):1–12, jul 1993.

[17] Daniele De Sensi, Edgar Costa Molero, Salvatore Di Girolamo, Laurent Vanbever, and Torsten Hoefler. Canary: Congestion-aware in-network allreduce using dynamic trees. Future Generation Computer Systems, 152:70–82, 2024.

[18] Daniele De Sensi, Salvatore Di Girolamo, Saleh Ashkboos, Shigang Li, and Torsten Hoefler. Flare: Flexible in-network allreduce. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, SC ’21, New York, NY, USA, 2021. Association for Computing Machinery.

[19] Daniele De Sensi, Salvatore Di Girolamo, Kim H. McMahon, Duncan Roweth, and Torsten Hoefler. An In-Depth Analysis of the Slingshot Interconnect. In Proceedings ofthe International Conferencefor High Performance Computing, Networking, Storage and Analysis (SC20), Nov. 2020.

[20] Jens Domke, Satoshi Matsuoka, Ivan R. Ivanov, Yuki Tsushima, Tomoya Yuki, Akihiro Nomura, Shin’ichi Miura, Nie McDonald, Dennis L. Floyd, and Nicolas Dubé. Hyperx topology: First at-scale implementation and comparison to the fat-tree. In Proceedings of the International Conferencefor High Performance Computing, Networking, Storage and Analysis, SC ’19, New York, NY, USA, 2019. Association for Computing Machinery.

[21] Jiawei Fei, Chen-Yu Ho, Atal N. Sahu, Marco Canini, and Amedeo Sapio. Efficient sparse collective communication and its application to accelerate distributed deep learning. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, SIGCOMM ’21, page 676–691, New York, NY, USA, 2021. Association for Computing Machinery.

[22] Guangnan Feng, Dezun Dong, and Yutong Lu. Opti mized mpi collective algorithms for dragonfly topology. In Proceedings ofthe 36th ACM International Conference on Supercomputing, ICS ’22, New York, NY, USA, 2022. Association for Computing Machinery.

[23] Richard L. Graham, Lion Levi, Devendar Bureddy, Gil Bloch, Gilad Shainer, David Cho, George Elias, Daniel Klein, Joshua Ladd, Ophir Maor, Ami Marelli, Valentin Petrov, Evyatar Romlet, Yong Qin, and Ido Zemah. Scalable hierarchical aggregation and reduction protocol (sharp)tm streaming-aggregation hardware design and evaluation. High Performance Computing, 12151:41 – 59, 2020.

[24] Graphcore. Graphcore ipu-pod system, 2024.

[25] William Gropp, Ewing Lusk, and Deborah Swider. Improving the performance of mpi derived datatypes. In Proceedings of the Third MPI Developer’s and User’s Conference, pages 25–30. Citeseer, 1999.

[26] Torsten Hoefler, Tommaso Bonato, Daniele De Sensi, Salvatore Di Girolamo, Shigang Li, Marco Heddes, Jon Belk, Deepak Goel, Miguel Castro, and Steve Scott. Hammingmesh: A network topology for large-scale deep learning. In Proceedings of the International Conference on High Performance Computing, Networking, Storage and Analysis, SC ’22. IEEE Press, 2022.

[27] Torsten Hoefler and D. Moor. Energy, Memory, and Runtime Tradeoffs for Implementing Collective Communi-

cation Operations. Journal ofSupercomputing Frontiers and Innovations, 1(2):58–75, Oct. 2014.

[28] Torsten Hoefler, Duncan Roweth, Keith Underwood, Bob Alverson, Mark Griswold, Vahid Tabatabaee, Mohan Kalkunte, Surendra Anubolu, Siyan Shen, Abdul Kabbani, Moray McLaren, and Steve Scott. Datacenter ethernet and rdma: Issues at hyperscale, 2023.

[29] Nikhil Jain and Yogish Sabharwal. Optimal bucket algorithms for large mpi collectives on torus interconnects. In Proceedings ofthe 24th ACM International Conference on Supercomputing, ICS ’10, page 27–36, New York, NY, USA, 2010. Association for Computing Machinery.

[30] Andreas Jocksch, Noé Ohana, Emmanuel Lanti, Eirini Koutsaniti, Vasileios Karakasis, and Laurent Villard. An optimisation of allreduce communication in messagepassing systems. Parallel Computing, 107:102812, 2021.

[31] Norman P. Jouppi, George Kurian, Sheng Li, Peter Ma, Rahul Nagarajan, Lifeng Nai, Nishant Patil, Suvinay Subramanian, Andy Swing, Brian Towles, Cliff Young, Xiang Zhou, Zongwei Zhou, and David Patterson. Tpu v4: An optically reconfigurable supercomputer for machine learning with hardware support for embeddings, 2023.

[32] Benjamin Klenk, Nan Jiang, Greg Thorson, and Larry Dennison. An in-network architecture for accelerating shared-memory multiprocessor collectives. In 2020 ACM/IEEE 47th Annual International Symposium on Computer Architecture (ISCA), pages 996–1009, 2020.

[33] Dmitry Kolmakov and Xuecang Zhang. A generalization of the allreduce operation, 2020.

[34] ChonLam Lao, Yanfang Le, Kshiteej Mahajan, Yixi Chen, Wenfei Wu, Aditya Akella, and Michael Swift. ATP: In-network aggregation for multi-tenant learning. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 741–761. USENIX Association, April 2021.

[35] Shen Li, Yanli Zhao, Rohan Varma, Omkar Salpekar, Pieter Noordhuis, Teng Li, Adam Paszke, Jeff Smith, Brian Vaughan, Pritam Damania, and Soumith Chintala. Pytorch distributed: Experiences on accelerating data parallel training. Proc. VLDB Endow., 13(12):3005–3018, aug 2020.

[36] Junchao Ma, Dezun Dong, Cunlu Li, Ke Wu, and Liquan Xiao. Paard: Proximity-aware all-reduce communication for dragonfly networks. In 2021 IEEE Intl Conf on Parallel & Distributed Processing with Applications, Big Data & Cloud Computing, Sustainable

Computing & Communications, Social Computing & Networking (ISPA/BDCloud/SocialCom/SustainCom), pages 255–262, 2021.

[37] Open MPI. Open MPI Allreduce. https: //github.com/open-mpi/ompi/blob/main/ompi/ mca/coll/base/coll\_base\_allreduce.c, 2023. Accessed: 06-Mar-2023.

[38] Pitch Patarasuk and Xin Yuan. Bandwidth optimal all reduce algorithms for clusters of workstations. J. Parallel Distrib. Comput., 69(2):117–124, feb 2009.

[39] J. Pjesivac-Grbovic, T. Angskun, G. Bosilca, G.E. Fagg, E. Gabriel, and J.J. Dongarra. Performance analysis of mpi collective operations. In 19th IEEE International Parallel and Distributed Processing Symposium, pages 8 pp.–, 2005.

[40] The Next Platform. The ai training chip tencent has an eye on, 2021.

[41] Rolf Rabenseifner. Optimization of collective reduction operations. In Marian Bubak, Geert Dick van Albada, Peter M. A. Sloot, and Jack Dongarra, editors, Computational Science - ICCS 2004, pages 1–9, Berlin, Heidelberg, 2004. Springer Berlin Heidelberg.

[42] Rolf Rabenseifner and Jesper Larsson Träff. More efficient reduction algorithms for non-power-of-two number of processors in message-passing parallel systems. In Dieter Kranzlmüller, Péter Kacsuk, and Jack Dongarra, editors, Recent Advances in Parallel Virtual Ma chine and Message Passing Interface, pages 36–46, Berlin, Heidelberg, 2004. Springer Berlin Heidelberg.

[43] Martin Ruefenacht, Mark Bull, and Stephen Booth. Gen eralisation of recursive doubling for allreduce: Now with simulation. Parallel Computing, 69:24–44, 2017.

[44] Paul Sack and William Gropp. Collective algorithms for multiported torus networks. ACM Trans. Parallel Comput., 1(2), feb 2015.

[45] Amedeo Sapio, Marco Canini, Chen-Yu Ho, Jacob Nelson, Panos Kalnis, Changhoon Kim, Arvind Krishnamurthy, Masoud Moshref, Dan Ports, and Peter Richtarik. Scaling distributed machine learning with In-Network aggregation. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 785–808. USENIX Association, April 2021.

[46] Amedeo Sapio, Marco Canini, Chen-Yu Ho, Jacob Nelson, Panos Kalnis, Changhoon Kim, Arvind Krishnamurthy, Masoud Moshref, Dan R. K. Ports, and Peter Richtárik. Scaling Distributed Machine Learning with In-Network Aggregation. In Proceedings of the 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), Apr 2021.

[47] Timo Schneider, Fredrik Kjolstad, and Torsten Hoefler. MPI datatype processing using runtime compilation. In Jack J. Dongarra, Javier García Blas, and Jesús Carretero, editors, 20th European MPI Users’s Group Meeting, EuroMPI ’13, Madrid, Spain - September 15 - 18, 2013, pages 19–24. ACM, 2013.

[48] Aashaka Shah, Vijay Chidambaram, Meghan Cowan, Saeed Maleki, Madan Musuvathi, Todd Mytkowicz, Jacob Nelson, Olli Saarikivi, and Rachee Singh. Taccl: Guiding collective algorithm synthesis using communication sketches, 2022.

[49] Rajeev Thakur and William D. Gropp. Improving the performance of collective operations in mpich. In Jack Dongarra, Domenico Laforenza, and Salvatore Orlando, editors, Recent Advances in Parallel Virtual Machine and Message Passing Interface, pages 257–267, Berlin, Heidelberg, 2003. Springer Berlin Heidelberg.

[50] Rajeev Thakur, Rolf Rabenseifner, and William Gropp. Optimization of collective communication operations in mpich. Int. J. High Perform. Comput. Appl., 19(1):49–66, feb 2005.

[51] Weiyang Wang, Moein Khazraee, Zhizhen Zhong, Manya Ghobadi, Zhihao Jia, Dheevatsa Mudigere, Ying Zhang, and Anthony Kewitsch. TopoOpt: Co-optimizing network topology and parallelization strategy for distributed training jobs. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 739–767, Boston, MA, April 2023. USENIX Association.

[52] J. Worringen. Pipelining and overlapping for mpi collective operations. In 28th Annual IEEE International Conference on Local Computer Networks, 2003. LCN ’03. Proceedings., pages 548–557, 2003.

## A Correctness Proof

In this section we first prove the correctness of the Swing algorithm when the number of nodes is a power of two (Sec. A.1) and then extend it for an arbitrary number of nodes (Sec. A.2).

## A.1 Power of Two Number of Nodes

For clarity reasons, we prove the correctness of the latencyoptimal algorithm (both the latency- and bandwidth-optimal algorithms perform the same communication pattern, although nodes transmit different data). To prove the algorithm’s correctness, we need to prove that the data transmitted by each node eventually reaches all the other nodes. For example, on a 1D torus with p nodes, at step 0, node 0 communicates with node 1 (which aggregates the received data with its own). At step 1, node 0 communicates with node −1 mod $p = p - 1$ , whereas node 1 communicates with node 2. Thus, we can say that at step 1 the data sent from 0 reached nodes $\{ 1 , 2 , p - 1 \}$ (2 has been reached indirectly through node 1).

Because the number of reached nodes doubles at each step, and because we perform log p steps, the data sent from any given node would eventually reach $p - 1$ nodes. We need, however, to prove that those $p - 1$ nodes are distinct (i.e., that the data sent by each node reach every other node exactly once and is thus never aggregated twice). To do so, we need first to prove a few lemmas.

Lemma A.1. ρ(s) and $\ S ( s )$ are $o d d \forall s \in \mathbb { N } .$

Proof. $( - 2 ) ^ { i }$ is odd for $i = 0$ , and even for $i > 0$ . The sum of even numbers with an odd number is odd. □

Lemma A.2. Ifr is even, $\pi ( r , s )$ is odd, and vice versa.

Proof. An even node r communicates at step s with node $\pi ( r , s ) = r + \rho ( s )$ mod $p .$ Because p is a power of two (thus even), and $\rho ( s )$ is odd (Lemma $\operatorname { A . 1 } ) , \pi ( r , s )$ is odd. Vice versa, odd nodes communicate with even nodes. □

If a node r communicates at step s with a node $q = \pi ( r , s )$ and q communicates with a node $z = \pi ( q , h )$ at step $h > s ,$ , we say that s indirectly reached node z. Because even nodes only communicate with odd nodes (and vice versa), if r is even, we can rewrite:

$$
z = \overbrace { \underbrace { ( r + { \mathsf { p } } ( s ) { \bmod { \mathsf { p } } } ) } \mathrm { - } { \mathsf { p } } ( h ) { \bmod { \mathsf { p } } } } ^ { q = \pi ( r , s ) } = r + { \mathsf { p } } ( s ) - { \mathsf { p } } ( h ) { \bmod { \mathsf { p } } }
$$

I.e., the sign behind $\rho ( s )$ alternates between positive and negative, starting from positive. In general, an even node r can reach through a sequence of k steps $\left\{ s _ { 0 } < s _ { 1 } < s _ { 2 } < \ldots < \right.$ $s _ { k - 1 } \}$ a node q, with:

$$
\begin{array} { l } { q = r + \pm \mathsf { p } ( s _ { 0 } ) - \mathsf { p } ( s _ { 1 } ) + \mathsf { p } ( s _ { 2 } ) - \hdots \mathrm { m o d } \ p = } \\ { \displaystyle = ( r + \sum _ { i = 0 } ^ { k - 1 } - 1 ^ { i } \mathsf { p } ( s _ { i } ) ) \bmod p } \end{array}
$$

The same applies if r is odd, by replacing −1<sup>i</sup> with −1<sup>i+1</sup>.

Lemma A.3. Even nodes reach (directly or indirectly) odd nodes through an odd number of steps k. Odd nodes reach (directly or indirectly) even nodes through an odd number of steps k.

Proof. This stems from Lemma A.2. If r is even and k is odd, then $q = ( r + \textstyle \sum _ { i = 0 } ^ { k - 1 } - 1 ^ { i } \rho ( s _ { i } ) )$ mod p is odd because $\rho ( s )$ is always odd. Similarly, if r is odd and k is odd, q is even.

Lemma A.4. Given k integers $\left\{ e _ { 0 } < e _ { 1 } < \ldots < e _ { k - 1 } \right\}$ , with $e _ { k - 1 } \leq \log _ { 2 } ( p ) - 1 , t h e n - p < \sum _ { i = 0 } ^ { k - 1 } ( - 2 ) ^ { e _ { i } } < p .$

Proof. We have $\begin{array} { r } { \sum _ { i = 0 } ^ { k - 1 } ( - 2 ) ^ { e _ { i } } \leq \sum _ { i = 0 } ^ { k - 1 } 2 ^ { e _ { i } } < 2 ^ { e _ { k - 1 } + 1 } \leq p } \end{array}$ . Similarly, $\begin{array} { r } { \sum _ { i = 0 } ^ { k - 1 } ( - 2 ) ^ { e _ { i } } \geq - \sum _ { i = 0 } ^ { k - 1 } 2 ^ { e _ { i } } > - ( 2 ^ { e _ { k - 1 } + 1 } ) \geq - p . } \end{array}$ □

Theorem A.5. On a 1D torus, if a node r at step s communicates with node $\pi ( r , s )$ (defined in $E q . 2 ) ,$ , it will reach (directly or indirectly) all the other $p - 1$ nodes in $l o g _ { 2 } ( p )$ steps (with p power oftwo).

Proof. We need to prove that, a unique sequence of k steps $\left\{ s _ { 0 } < s _ { 1 } < \ldots s _ { k - 1 } \right\}$ exists by which a given node r reaches a node q. We prove this by contradiction, and we will prove it by assuming that r is even and $q$ is odd (the proof for the other cases is analogous and only requires changing the signs before the ρ terms). Assume that there are two different sequences of steps $\{ s _ { 0 } < s _ { 1 } < \ldots s _ { k - 1 } \leq \log _ { 2 } ( p ) - 1 \}$ and $\{ t _ { 0 } < t _ { 1 } < \ldots t _ { h - 1 } \leq \log _ { 2 } ( p ) - 1 \}$ of k and h steps respectively (both k and h are odd from Lemma A.3), so that:

$$
\begin{array} { r l } & { q = r + \mathsf { p } ( s _ { 0 } ) - \mathsf { p } ( s _ { 1 } ) + \mathsf { p } ( s _ { 2 } ) - \hdots + \mathsf { p } ( s _ { k - 1 } ) \mathrm { ~ m o d ~ } p = } \\ & { \hphantom { \frac { p } { s _ { 0 } } + \mathsf { p } ( s _ { 0 } ) - \mathsf { p } ( s _ { 1 } ) + \mathsf { p } ( s _ { 2 } ) - \hdots + \mathsf { p } ( s _ { k - 1 } ) \mathrm { ~ m o d ~ } p } ( 4 ) } \\ & { \hphantom { \frac { p } { s _ { 0 } } + \mathsf { p } ( s _ { 0 } ) - \mathsf { p } ( s _ { 1 } ) + \mathsf { p } ( 4 ) - \hdots + \mathsf { p } ( 4 _ { h - 1 } ) \mathrm { ~ m o d ~ } p } } \end{array}
$$

By expanding the first of the two sequences we have:

$$
\begin{array} { l } { { q = r + \displaystyle \sum _ { i = 0 } ^ { s _ { 0 } } ( - 2 ) ^ { i } - \displaystyle \sum _ { i = 0 } ^ { s _ { 1 } } ( - 2 ) ^ { i } + . . . + \displaystyle \sum _ { i = 0 } ^ { s _ { k - 1 } } ( - 2 ) ^ { i } \bmod p } } \\ { { = r + \displaystyle \sum _ { i = 0 } ^ { s _ { 0 } } ( - 2 ) ^ { i } + \displaystyle \sum _ { i = s _ { 1 } + 1 } ^ { s _ { 2 } } ( - 2 ) ^ { i } + . . . + \displaystyle \sum _ { i = s _ { k - 2 } + 1 } ^ { s _ { k - 1 } } ( - 2 ) ^ { i } \bmod p } } \end{array}
$$

By expanding similarly the second assignment in Eq. 4, we have that the two sequences exist if:

$$
\begin{array} { l } { { \displaystyle \sum _ { i = 0 } ^ { s _ { 0 } } ( - 2 ) ^ { i } + . . . + \sum _ { i = s _ { k - 2 } + 1 } ^ { s _ { k - 1 } } ( - 2 ) ^ { i } \equiv } } \\ { { \displaystyle \equiv \sum _ { i = 0 } ^ { t _ { 0 } } ( - 2 ) ^ { i } + . . . + \sum _ { i = t _ { k - 2 } + 1 } ^ { t _ { h - 1 } } ( - 2 ) ^ { i } \ ( \mathrm { m o d } \ p ) } } \end{array}\tag{5}
$$

From Lemma ${ \mathrm { A . 4 } } ,$ we know that both sides are in the range $( - p , p )$ . Thus, the two sides are congruent only if: i) they have the same sign and are equal, or; ii) they have different signs, and by summing p on the negative side, we get the positive side. Since each side is the sum of distinct powers of $^ { - 2 , }$ case i) is only possible if the two sequences of steps are equal. To prove that case ii) is impossible, let us consider the case where the left side is negative (the other case is analogous). Because $p = 2 ^ { a }$ for some $a \in \mathbb { N }$ , and because $2 ^ { a } = ( - 2 ) ^ { a }$ (if a is even<sup>2</sup>), Eq. 5 becomes:

$$
\begin{array} { l } { { \displaystyle \sum _ { i = 0 } ^ { s _ { 0 } } ( - 2 ) ^ { i } + \ldots + \sum _ { i = s _ { k - 2 } + 1 } ^ { s _ { k - 1 } } ( - 2 ) ^ { i } + ( - 2 ) ^ { a } = } } \\ { { \displaystyle = \sum _ { i = 0 } ^ { t _ { 0 } } ( - 2 ) ^ { i } + \ldots + \sum _ { i = t _ { k - 2 } + 1 } ^ { t _ { h - 1 } } } } \end{array}
$$

<sup>2</sup>If a is odd, $p = 2 ^ { a } = ( - 2 ) ^ { a + 1 } + ( - 2 ) ^ { a }$ , and the same considerations still hold.

However, because both sides are sums of distinct powers of $^ { - 2 }$ , they can be equal only if the two sequences of steps are equal, which implies that there must be $\mathrm { ~ a ~ } t _ { i }$ such that $t _ { i } = a .$ This is impossible because the number of steps can be at most equal to $\log _ { 2 } ( p ) - 1 = a - 1$

We thus proved by contradiction that there are no two sequences of steps leading to the same node and that, at each step, each node reaches only nodes that it did not already reach. □

## A.2 Non-Power of Two Number of Nodes

The correctness proof in Sec. A.1 assumes $p$ is a power of 2 (needed by the last part of Theorem A.5). If $p$ is not a power of $2 ,$ , the theorem only holds until the second-last step. If $p ^ { \prime }$ is the largest power of 2 smaller than $p ,$ in the second last step, the data sent by each node reached $p ^ { \prime } - 1$ nodes. Thus, we need to guarantee that in the last step: i) no nodes receive data it already received; ii) each node reaches the remaining $p - p ^ { \prime } - 1$ nodes. To guarantee property i), it is enough for each node to pre-compute the blocks $b _ { i }$ it will send at each step and if it would send a block twice, send that only in the last step.

To guarantee property ii), it is enough to prove that $\pi ( r , s ) =$ $\pi ( g , s ) \Leftrightarrow g = s$ . Indeed, if no two nodes reach the same node in the last step, then each node has reached each other node once. First, if $r$ and $g$ are both even, we need to prove that $r +$ ${ \mathfrak { p } } ( s ) \equiv g + { \mathfrak { p } } ( s )$ (mod $p )$ . This implies $r - g \equiv 0$ (mod $p )$ However, because we have $r < p$ and $g < p ,$ this is only possible if $r = g$ . The proof for odd $r$ and $g$ is analogous. Then, if r is even and $g$ is odd, we have $r + \rho ( s ) \equiv g - \rho ( s )$ (mod $p )$ , which implies $2 \rho ( s ) \equiv g - r$ (mod $p )$ . However, we know from Lemma $\mathrm { A } . 1$ 1 that $\rho ( s )$ is always odd, and thus $2 \rho ( s )$ is even. Because $r$ is even and $g$ is odd, $g - r$ is odd. Thus, if $p$ is even, this can only hold for $r = g$

When $p$ is even but not a power of $2 ,$ , it is enough for each node not to send the same data block twice, thus not increasing the deficiency compared to the power of two case.

Last, if $p$ is odd, we might have $\pi ( r , s ) = \pi ( g , s )$ even $\mathrm { f } r \neq$ $^ { g , }$ and also Lemma $\mathrm { A } . 2$ does not hold anymore. Consequently, some nodes might not reach all the nodes and, at a given step, might receive data from more nodes simultaneous $^ { \mathrm { l y , } }$ thus decreasing the performance. For this reason, we run the algorithm on $p - 1$ nodes, with the $" o d d "$ node sending data directly to each of the other nodes.