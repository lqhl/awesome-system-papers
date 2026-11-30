USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Geminet: Learning the Duality-based Topology-Agnostic Update Operator for Lightweight Traffic Engineering in Changing Topologies

Ximeng Liu, Shanghai Jiao Tong University and Zhongguancun Academy;   
Zhuoran Liu, Shanghai Jiao Tong University; Yingming Mao, Xi’an Jiaotong University and Shanghai Innovation Institute; Yatao Li, Zhongguancun Academy   
and Zhongguancun Institute of Artificial Intelligence; Shizhen Zhao and Xinbing Wang, Shanghai Jiao Tong University

https://www.usenix.org/conference/nsdi26/presentation/liu-ximeng

This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# Geminet: Learning the Duality-based Topology-Agnostic Update Operator for Lightweight Traffic Engineering in Changing Topologies

Ximeng Liu<sup>1,2</sup>, Zhuoran Liu<sup>1</sup>, Yingming Mao<sup>3,4</sup>, Yatao Li<sup>2,5</sup>, Shizhen Zhao<sup>1</sup>, Xibing Wang<sup>1</sup>

<sup>1</sup>Shanghai Jiao Tong University <sup>2</sup>Zhonggancun Academy

<sup>3</sup>Xi’an Jiaotong University <sup>4</sup>Shanghai Innovation Institute

<sup>5</sup>Zhongguancun Institute of Artificial Intelligence

## Abstract

Recently, researchers have explored ML-based Traffic Engineering (TE), leveraging neural networks to solve TE problems traditionally addressed by optimization. However, existing ML-based TE schemes remain impractical: they either fail to handle topology changes or suffer from poor scalability due to excessive computational and memory overhead. To overcome these limitations, we propose Geminet, a lightweight and scalable ML-based TE framework that can handle changing topologies. Geminet is built upon two key insights: (i) decoupling neural networks from topology by learning a topology-agnostic update operator inspired by classical iterative optimization methods (e.g., gradient descent), which depend only on a few gradient-related quantities; (ii) shifting optimization from path-level routing weights to edge-level dual variables, reducing memory consumption by leverag ing the fact that edges are far fewer than paths. Evaluations on WAN and data center datasets show that Geminet significantly improves scalability. Its neural network size is only 0.04% − 7% of existing schemes, while handling topology variations as effectively as HARP, a state-of-the-art ML-based TE approach, without performance degradation. When trained on large-scale topologies, Geminet consumes less than 10 GiB of memory compared to more than 80 GiB required by HARP, while achieving 18× faster convergence, demonstrating its potential for large-scale deployment.

## 1 Introduction

Both data center networks [7, 8, 12, 16, 18, 44, 51] and Wide Area Networks [10, 20, 21, 28, 30, 31, 34, 46, 50, 55, 58, 61] increasingly rely on traffic engineering (TE) to optimize network performance. TE, typically enabled by a centralized controller [5, 6, 13, 24, 25, 33, 35, 44, 60], solves optimization problems to efficiently route traffic across network paths.

Conventional TE schemes typically rely on optimization techniques, such as linear programming. However, as the scale of network topologies grows, conventional optimization meth ods struggle to swiftly adapt to traffic changes at fine time scales. Consequently, recent research has explored alternative approaches to design TE schemes based on neural network models [9,37,43,58]. This shift is driven by the fact that neural networks not only infer significantly faster than conventional models [58], but also have the potential to perform prediction and optimization jointly for better network performance [43] and handle traffic bursts [37].

Despite their promising potential, existing ML-based TE schemes face two critical challenges that prevent their practical deployment in production environments: (i) Handling variations in topology. Network topologies continually change due to evolution, failures, or planned maintenance [9]. For ML-based TE schemes that cannot handle variations in topology, each change necessitates retraining, which increases operational costs and delays decision-making. Most ML-based TE schemes, such as DOTE [43], FIGRET [37], and TEAL [58], are not explicitly designed for such variations in topology, which limits their practical applicability. (ii) Scalability in computational resource consumption and memory usage. While some approaches, such as HARP [9] and SaTE [57], are designed to handle changing topologies, they face significant scalability challenges. As network size increases, the hardware requirements of this method grow super-linearly, resulting in prohibitive memory consumption and extremely long training times. To make things worse, the recurrent adjustment unit in HARP requires frequent synchronization, making multi-GPU deployment costly, while SaTE also notes that efficient training of its graph neural networks in multi-GPU environments remains an open challenge. This discourages network operators from adopting such approaches in production environments.

The reasons why there are no TE schemes that can handle changing topologies while maintaining high scalability can be summarized as follows: (i) The lack of a principled methodology for handling changing topologies forces existing approaches to rely on stacking neural network modules. However, these modules may generate a large amount of intermediate data during computation. (ii) TE requires computing split ratios for each path. However, in large-scale topologies, the number of paths is extremely large, as the number of source-destination pairs grows quadratically with the number of nodes, and each pair may have multiple paths. In existing ML-based TE schemes, these split ratios are generated using neural networks, but the sheer number of paths either results in overly large models or an excessive number of intermediate variables, limiting scalability.

To tackle these challenges, we design Geminet, a lightweight and scalable ML-based TE scheme capable of handling changing topologies without compromising TE performance. Our key idea is to learn a topology-agnostic update operator rather than directly solving the entire TE problem. Intuitively, classical iterative optimization methods, such as gradient descent, update path split ratios using derivatives of the objective function, and these update rules are inherently independent of specific network topologies. Building on this insight, we abstract the update step as a learnable operator that maps gradient-related quantities—such as link utilization and traffic demand—to adjustments of split ratios. Since this mapping remains invariant across topologies, the neural network is fully decoupled from explicit topology inputs. Consequently, Geminet generalizes naturally to diverse and evolving topologies without requiring additional modules to process topology structure.

Through learning the Topology-agnostic update operator, Geminet can handle changing topologies without requiring additional modules. However, as mentioned earlier, when the topology grows, the number of paths increases significantly. If the model iterates over each path, it leads to excessive per-path computations, resulting in high memory and compu tation overhead. To address this, we harness duality theory and find that determining the optimal values of edge-based dual variables allows us to effortlessly obtain the solution to the original TE problem, i.e., the split ratios on paths. This enables a seamless transition from path-based to edge-based optimization. Theoretically, this approach transforms the iteration complexity from $O ( K N ^ { 2 } )$ at the path level to just $O ( N ^ { 2 } )$ at the edge level, where K is the number of paths per sourcedestination pair and N is the number of nodes. Even more favorably, since the total number of paths is always $K N ^ { 2 }$ open-source network topologies reveal that the actual number of edges is often far smaller than $N ^ { 2 }$ , making this approach even more efficient in practice.

We evaluate Geminet using publicly available WAN datasets, as well as data center PoD-level and ToR-level topologies and traffic data. Our key results are as follows: (i) Geminet’s ability to handle all topology variations is on par with HARP without any performance compromises. This holds for any scenarios, including the addition and removal of nodes and links, changes in edge nodes, variations in link capacity (including link failures), and recomputation of tunnels. (ii) Geminet requires significantly fewer parameters, utilizing just 7% of TEAL’s, 2.6% of HARP’s, 1.1% of SaTE’s, and 0.04% of DOTE’s. (iii) In large-scale topologies, where

HARP’s training memory consumption exceeds 80 GiB, Geminet requires less than 10 GiB. The convergence speed is 18× faster than HARP’s. Additionally, Geminet’s inference time is 2.3× faster than $\mathrm { H A R P } \mathrm { s } .$ . Our code is available at [3]. This work does not raise any ethical concerns.

## 2 Background and motivation

## 2.1 Background: ML-based TE

Given a network topology, a traffic matrix, and a set of paths, TE schemes determine traffic routing on each path to optimize a desired network performance objective, such as minimizing the Maximum Link Utilization (MLU). Conventional TE sys tems are primarily based on linear programming algorithms.

Due to linear programming algorithms struggling to scale solution times with growing network sizes, researchers have recently begun to explore ML-based TE schemes. We introduce several representative ML-based TE schemes as follows:

DOTE/FIGRET [37, 43]: As illustrated in Figure 1(a), both DOTE and FIGRET employ a simple multilayer perceptron (MLP) which receives a flattened traffic matrix as input and directly outputs the flattened split ratios. It has two limitations: (i) This approach does not model nodes, edges, link capacities, or paths, assuming these elements to be static. (ii) Additionally, the neural network is required to output the split ratios for all paths; the size of the neural network is directly related to the total number of paths.

TEAL [58]: As illustrated in Figure 1(b), TEAL models the topology using a bipartite graph of edges and paths, processed by FlowGNN. FlowGNN generates path embeddings by combining Graph Neural Network (GNN) layers, which capture edge-path relationships, with MLP layers, which model interactions among paths within the same flow. To achieve scalability, TEAL does not aggregate all path embeddings into a single large network. Instead, it employs a sharded MLP that processes each source–destination pair independently. However, this approach has two key limitations: (i) it assumes a fixed set of paths for each source-destination pair, and (ii) processing source-destination pairs separately rather than concurrently may compromise TE performance.

SaTE [57]: In TEAL, the MLP requires all paths between a source–destination pair as input, which limits its ability to generalize under path variations. SaTE overcomes this by employing three attention-enabled GNNs on different graphs: the original topology, an edge–path bipartite graph, and a flow–path bipartite graph. This design captures global topology, path–edge, and flow–path relationships, making it robust to dynamic topologies and path changes; however, it suffers from scalability issues. The bipartite graphs can be extremely large, as the number of flows scales quadratically with the number of nodes, and the number of paths grows by an additional factor k, representing the number of candidate paths per flow. To mitigate this, SaTE prunes source–destination pairs with zero traffic demand and their corresponding paths. However, this strategy is less effective on dense traffic matrices and is orthogonal to the algorithms themselves, since it can also be applied to other methods designed for dynamic topologies, such as HARP and Geminet. Therefore, our analysis focuses on the algorithms rather than scalability-enhancing strategies.

![](images/b437c8a4187057d8db83d70ecfa3d7cb1a532ca5fbbc3c1a72a16bedc2c4092e.jpg)  
(b) TEAL. $r _ { s _ { i } t _ { j } k }$ represents the split ratio for the k-th path from source i to destination j.

![](images/62ead9c1310453a3e7efc931b8f9932058654d963669557b9f7422ea71b46391.jpg)  
(c) HARP. The ‘edge embedding’ is generated by a GNN using the topology as input, but this process is omitted for clarity.  
Figure 1: Illustration of existing ML-based TE schemes. Dimensions of key quantities are indicated in parentheses.

HARP [9]: As illustrated in Figure 1(c), building on TEAL’s approach of processing source-destination pairs independently, which may be sensitive to path order, HARP processes each path independently to handle changing topologies. It uses a GNN to extract edge embeddings, which are input into a set transformer to compute path embeddings. These are combined with source-destination traffic demands to determine split ratios. To enhance TE performance, HARP introduces a recurrent adjustment unit (RAU). However, while effective with variable topologies, HARP demands substantial computational resources and memory due to (i) the computational cost of the set transformer being directly proportional to path lengths, which grow with network scale, and (ii) iterative adjustments for each path, significantly increasing intermediate variables in large-scale networks.

RedTE [23]: In addition to the centralized TE methods, there is also a distributed ML-based TE scheme. During inference, each node maintains a dedicated actor model that determines the split ratio based on previous time step local information, such as its own pending traffic and outgoing link capacities. To address the lack of a global perspective, RedTE uses a centralized training framework in which each node has both a local actor and a global critic that evaluates the actor’s output using global topology and traffic information. This allows each node to learn its role within the topology during training and make near-global decisions using only local information during inference. However, this approach has two main limitations: (1) it does not support variable topologies, as each node is associated with a dedicated actor. When the topology changes and node roles shift, the actor models must be retrained; (2) it incurs high training overhead, as each node has its critic that processes global information; as the topology grows, the number and size of critics increase.

Why not use a single neural network to learn all parameters? End-to-end designs typically require fixed-dimensional inputs/outputs that scale with the number of OD pairs/paths/edges, making the model topology-specific (e.g., DOTE/FI-GRET) and not directly reusable under topology changes.

Why periodic retraining is insufficient. One may ask whether a topology-specific neural TE model can be periodically retrained after topology updates. However, topology updates can be frequent in operational WANs (e.g., tens of distinct topology changes within a few weeks as reported by HARP [9]). More importantly, for models with fixeddimensional inputs/outputs (e.g., DOTE/FIGRET), a topology or tunnel update changes the dimensionality and semantics of the model interface, making the existing model unusable immediately. Retraining after each update would therefore introduce a non-trivial window with no usable learned policy, forcing operators to fall back to slower optimization solvers and defeating the goal of learning-based TE in practice.

<table><tr><td rowspan="2">TE scheme</td><td colspan="2">GEANT #Node 22, #Edge 72</td><td colspan="2">Cogentco #Node 197, #Edge 486</td><td colspan="2">Meta WEB DC #Node 324, #Edge 12796</td><td colspan="2">KDL #Node 754, #Edge 1790</td><td colspan="2">ASN #Node 1739, #Edge 8558</td></tr><tr><td>Model Mem</td><td>Total Mem</td><td>Model Mem</td><td>Total Mem</td><td>Model Mem</td><td>Total Mem</td><td>Model Mem</td><td>Total Mem</td><td>Model Mem</td><td>Total Mem</td></tr><tr><td>DOTE/FIGRET</td><td>0.004</td><td>0.02</td><td>0.30</td><td>0.53</td><td>0.80</td><td>1.33</td><td>4.36</td><td>9.97</td><td>7.25</td><td>40.10</td></tr><tr><td>TEAL</td><td>2.6e-5</td><td>0.02</td><td>2.6e-5</td><td>0.78</td><td>2.6e-5</td><td>1.48</td><td>2.6e-5</td><td>14.6</td><td>2.6e-5</td><td>43.49</td></tr><tr><td>SaTE</td><td>4.2e-5</td><td>0.19</td><td>4.2e-5</td><td>48.88</td><td>4.2e-5</td><td>&gt;80</td><td>4.2e-5</td><td>&gt;80</td><td>4.2e-5</td><td>&gt;80</td></tr><tr><td>HARP</td><td>7.3e-5</td><td>0.07</td><td>7.3e-5</td><td>18.8</td><td>7.3e-5</td><td>10.62</td><td>7.3e-5</td><td>&gt;80</td><td>7.3e-5</td><td>&gt;80</td></tr><tr><td>Ours</td><td>1.9e-6</td><td>0.02</td><td>1.9e-6</td><td>0.45</td><td>1.9e-6</td><td>0.99</td><td>1.9e-6</td><td>9.83</td><td>1.9e-6</td><td>20.50</td></tr></table>

Table 1: Comparison of GPU memory usage for training across different topologies. The data in the Table is in GiB. Ours, i.e., Geminet, is proposed in §4 and evaluated in §5.

## 2.2 ML-based TE needs streamlining

Poor scalability in terms of computational resource consumption and memory usage. As observed in §2.1, the trend in the development of ML-based TE indicates that researchers are increasingly stacking more modules into the architecture to enhance functionality and performance. However, deep learning is not a panacea. While stacking various deep learning modules can enhance performance, it also significantly increases the demand for computational resources. For HARP, the state-of-the-art algorithm that supports variable topologies, training for deployment in large-scale topologies may require hundreds of gigabytes of GPU resources. To illustrate this, we summarize the memory usage of various ML-based TE algorithms in Table 1. The reported memory consumption is measured using the peak GPU memory allocation, as tracked by PyTorch’s built-in memory profiling tools. Training is conducted with a batch size of 16 in single-precision. The table presents two types of memory usage: (i) Model Mem, corresponding to the memory associated with neural network parameters, and (ii) Total Mem, representing overall GPU consumption. It can be seen that GPU usage depends not only on model size but also on additional intermediate variables generated during computation. Notably, HARP, when trained on a topology with 754 nodes and 1,790 edges, occupies over 80 GiB of memory, with inference memory demands reaching 71.85 GiB. We exclude RedTE from the table because its memory consumption exceeds 80 GiB on all but the smallest topologies (e.g., GEANT), making it impractical to profile under consistent settings. Instead, in §5.5, we provide a theoretical analysis of RedTE’s neural network memory usage to illustrate the root cause of its excessive training overhead. It is worth noting that in §5.7 we evaluate the performance of HARP when applied to topologies that are drastically different from the training topology, and observe sub-optimality. This indicates that training on small topologies and directly deploying on large and different ones is impractical.

Adding more hardware resources is not a cost-effective solution. First, hardware demand grows super-linearly with network size, making this approach unsustainable. Realworld networks can be much larger than the topology discussed earlier, and as they continue to expand, they make hardware-based scaling a bottomless pit. Second, even with sufficient hardware, HARP’s architecture complicates distribution across multiple GPUs. Existing parallelization techniques, such as tensor parallelism (splitting within layers) and pipeline parallelism (splitting between layers) [48], become inefficient under HARP’s RAU process. Since the RAU requires numerous iterative updates, distributing it across different GPUs necessitates frequent data exchanges among them, leading to significant communication overhead. Consequently, distributing HARP across GPUs is impractical. In contrast, our approach can be implemented on a single GPU, eliminating costly multi-GPU coordination.

Reasons for poor scalability. To understand the reasons for poor scalability, we first outline the key sources of memory consumption in neural network training [49]. These include model memory, which stores the neural network’s parameters; optimizer memory, which holds gradients and momentum buffers; and activation memory, which stores intermediate values required during backpropagation, including the outputs of each layer in the forward pass and their corresponding gradients in the backward pass. Thus, memory consumption is influenced not only by model size but also by the intermediate variables generated during computation. Based on this, the scalability limitations of existing approaches can be attributed to two main factors: (i) Stacking modules to handle changing topologies. Methods using graph neural networks for topology modeling or transformers for path embeddings introduce considerable computational overhead. For instance, self-attention in transformers processes each path individually, generating intermediate variables that scale quadratically with path length (see Appendix C.1 for details). (ii) The burden of optimizing large path outputs. As the network size increases, the number of paths grows significantly. A network with N nodes contains $N ( N - 1 )$ source-destination pairs, each with K available paths, resulting in a total of $K N ( N - 1 )$ paths. Schemes like DOTE, which directly output TE decisions for all paths, require large models due to high-dimensional outputs, while HARP generates excessive intermediate variables due to the need for per-path adjustments.

## 2.3 Insights to improve scalability

Decoupling topology-related parameters from neural networks. Given the computational and memory overhead of handling topology within neural networks, we ask: can topol ogy be decoupled from the neural network? Fortunately, the gradient descent update rule is inherently topology-agnostic, relying only on a few gradient-related quantities—such as link utilization and traffic demand—rather than explicit topology structures. This leads to our insight: instead of solving TE decisions directly, we use the neural network to learn the iterative adjustment process, mapping these gradient-related quantities to split ratio updates.

Leveraging duality to shift from path-based to edge-based optimization. The total number of paths in a network is large, making direct path-level TE decisions memory-intensive. However, as shown in Table 1, the number of edges is significantly smaller. Even in the extreme case of a fully connected graph, the number of edges remains only $\frac { 1 } { K }$ of the total number of paths, where K is the number of paths per source-destination pair. This observation motivates us to explore whether duality theory can transform path-level TE optimization into solving dual variables associated with edges, significantly reducing memory consumption.

## 3 Model

Notations & Definitions. We introduce recurring mathematical notations and definitions of TE. All notations used in this paper are also tabulated in Table 3 for ease of reference.

• Network. Network topology is represented as a graph $G ( V , E , c )$ , where V and E are the node and edge sets, respectively, and $c : E \to \mathbf { R } ^ { + }$ assigns capacities to edges.

• Traffic demands. A demand matrix D is of size $| V | \times | V |$ where $D _ { s t }$ represents the traffic demand from s to t.

• Paths. Each source s communicates with each destination t via a set of network paths $P _ { s t }$

• TE configurations. A TE configuration $\mathcal { R }$ specifies for each path $p \in P _ { s t }$ a split ratio $r _ { p }$ , where $r _ { p }$ is the fraction of the traffic demand from s to t forwarded along path $p .$ The split ratios must satisfy $\textstyle \sum _ { p \in P _ { s t } } r _ { p } = 1$

• TE objective. We focus on Maximum Link Utilization (MLU), a widely used TE metric [11, 12, 19, 44, 54], for concreteness. Given a demand matrix D and TE configuration ${ \mathcal { R } } ,$ the total traffic traversing an edge e is $f _ { e } =$ $\begin{array} { r } { \sum _ { s , t \in V } \sum _ { p \in P _ { s t } , p \ni e } D _ { s t } r _ { p } } \end{array}$ , and then the MLU induced by D and R is ma $\mathbf { X } _ { e \in E } \frac { f _ { e } } { c ( e ) }$

TE model. Given the above definitions, Traffic Engineering optimization can be formulated in the form of Equation (1):

```perl
minimize m
R ,m
subject to $\begin{array} { r l } { \sum } & { { } \sum \quad D _ { s t } \cdot r _ { p } \leq m \cdot c ( e ) , \quad \forall e \in E , } \end{array}$
$s , t \in V ~ p \in P _ { s t } , p \ni e$
$\sum _ { p \in P _ { s t } } r _ { p } = 1 , \quad \forall s , t \in V ,$
$r _ { p } \geq 0 , \quad \forall s , t \in V , p \in P _ { s t } .$
```

(1)

## 4 Design

## 4.1 Topology-agnostic update operator

In TE, changes in network topology and paths pose significant challenges for learning-based methods. A common approach is to feed raw topology/path structures into neural models, which increases complexity and makes cross-topology transfer more data-hungry and sensitive to distribution shifts in practice. To address this issue, we propose a topologyagnostic update operator. Here, topology-agnostic means that the learned update operator itself is agnostic to learned topology embeddings: its parameters and input/output interface remain unchanged across topologies. Importantly, topology is still used in an analytic and pre-computable manner when computing objective/gradient-related quantities such as flows and MLU (e.g., through the path-to-edge incidence matrix and link capacities). Our method compresses these topology-dependent computations into a small set of computable, gradient-related features, which are then fed into a lightweight neural network. In this way, the update mechanism can be reused across arbitrary topologies.

Generalized update operator formulation. Concretely, let M(R) denote the objective in Equation (1), and assume an initial solution R is given. The update of R towards the optimum can be expressed in a generalized form as:

$$
\boldsymbol { r } _ { p } ^ { \mathrm { n e w } } = \boldsymbol { r } _ { p } - \boldsymbol { \mathcal { G } } ( s _ { p } ) ,\tag{2}
$$

where, $\mathcal { G } ( \cdot )$ denotes the update operator, and $s _ { p }$ is the state feature vector of path $p .$ . This unified form covers a broad range of iterative optimization methods, such as gradient descent, Newton’s method, and projected subgradient methods [14]. In other words, the existence of the update operator is not an extra assumption but rather is naturally ensured by the construction of these standard methods. Notably, HARP’s RAU can be viewed as a concrete instantiation of the generalized update operator in Equation (2). Here we make this connection explicit through a mathematical interpretation, and highlight that the recurrent update operator—rather than learned topology encoders—is the key mechanism for enabling cross-topology reuse under changing topologies.

Design of path state vector. In principle, the state vector $s _ { p }$ must capture the local sensitivity of the objective function with respect to $r _ { p } ,$ as any update rule fundamentally relies on gradient- or curvature-related information. This aligns with classical optimization: gradient descent uses first-order derivatives, Newton’s method incorporates second-order terms, and subgradient methods rely on generalized gradients. Thus, $s _ { p }$ can be viewed as a compact representation of such derivative information. In the TE problem, however, $M ( \mathcal { R } )$ is piecewise linear, so higher-order derivatives are identically zero within linear regions or are undefined at non-differentiable boundaries. Consequently, the update reduces to relying solely on first-order information.

From the definition of $M ( \mathcal { R } )$ , the first-order derivative with respect to $r _ { p }$ is given by: $\frac { \partial \dot { \boldsymbol { M } } ( \dot { \mathcal { R } } ) } { \partial \boldsymbol { r } _ { p } } = \frac { \boldsymbol { D } _ { s t } } { c ( \boldsymbol { e } ) }$ if the path p includes a link e whose Utilization $\begin{array} { r } { ( e ) = \frac { \sum _ { s , t \in V } \sum _ { p \in P _ { s t } , p \ni e } D _ { s t } \cdot r _ { p } } { c ( e ) } } \end{array}$ equals the MLU m; otherwise, $\begin{array} { r } { \frac { \partial M ( \mathcal { R } ) } { \partial r _ { p } } = 0 } \end{array}$ . Therefore, the gradient value for $r _ { p }$ is completely determined by the following four quantities: (i) the utilization of the most heavily utilized link on the path $U ( e _ { \mathrm { h e a v y } } )$ , (ii) the global maximum link utilization MLU, (iii) the traffic demand flowing through the path $D _ { s t }$ and (iv) the capacity of the most heavily utilized link $c ( e _ { \mathrm { h e a v y } } )$ We directly collect them into the path state vector $s _ { p } .$ . Note that $U ( e _ { \mathrm { h e a v y } } )$ and MLU are computed deterministically from the current topology, link capacities, traffic demands, and split ratios; thus, topology changes affect only the values of these features, not the parameterization of the learned mapping.

Neural network realization of the update operator. With the above, the update rule can be rewritten in the form of Equation (3). Here, $f ( \cdot )$ serves as the concrete realization of the operator $\mathcal { G } ( \cdot )$ , tailored to the first-order derivative.

$$
r _ { p } ^ { \mathrm { n e w } } = r _ { p } - f \left( U ( e _ { \mathrm { h e a v y } } ) , \mathbf { M L U } , D _ { s t } , c ( e _ { \mathrm { h e a v y } } ) \right)\tag{3}
$$

We use a neural network to learn the function $f ,$ which takes the four quantities $U ( e _ { \mathrm { h e a v y } } ) , \mathrm { M L U } , D _ { s t } , c ( e _ { \mathrm { h e a v y } } )$ as input and outputs the adjustment for $r _ { p } .$ As discussed above, f is topology-agnostic in the sense that its parameterization and input/output interface are fixed and do not depend on any learned topology embeddings; hence, the neural network is decoupled from topology-specific encoders and can be reused across topologies. Owing to the low dimensionality of both the input and the output, a lightweight MLP is sufficient to learn $f .$ Notably, the inputs $U ( e _ { \mathrm { h e a v y } } )$ , MLU, and $c ( e _ { \mathrm { h e a v y } } )$ encapsulate topology-related information that can be computed with simple calculations; hence, changes in topology are reflected through these features, while the learned mapping f itself remains independent of any particular topology and generalizes across topologies.

The design of the topology-agnostic update operator, how it decouples the neural network from topology information, and how topology information is incorporated through simple computations is illustrated in Figure 2.

![](images/f94c0265857869d5fad7213a29be260d3fc360ed2907fc2e98620596a00bc6f2.jpg)  
Figure 2: Illustrating the topology-agnostic update operator: The neural network (NN) is decoupled from topology, with topology information fused into variables through simple mathematical operations before input to the NN.

## 4.2 Harnessing duality

As mentioned, the update operator can be applied to either the primal variables or the dual variables. Considering that the number of primal variables $r _ { p }$ in the TE problem is $K N ( N - 1 )$ , where N is the number of nodes, applying the update operator over the primal variables would result in a large number of intermediate variables, leading to higher memory usage and increased computational resource consumption. Therefore, in this section, we leverage duality theory to transform the updates on the primal variables into updates on the edge-associated dual variables. The maximum number of edges is $N ( N - 1 )$ , and as shown in the topology details in Table 1, the actual number of edges is often much smaller, significantly reducing the intermediate variable count and thereby decreasing memory usage.

Formulate the Lagrangian. For the optimization problem defined by Equation (1), the constraints $\begin{array} { r } { \sum _ { p \in P _ { s t } } r _ { p } = 1 , \forall s , t \in V } \end{array}$ and $r _ { p } \geq 0 , \forall s , t \in V , p \in P _ { s t }$ can be easily satisfied through normalization [37]. Consequently, we apply a partial Lagrangian solely to the first constraint. To do this, we introduce a Lagrangian multiplier vector λ (where $\lambda \in \mathbb { R } ^ { | E | } )$ and formulate the Lagrangian as Equation (4). At this stage, the feasible region $\mathcal { R } _ { \mathrm { f e a s } }$ for R , defined by $\mathcal { R } _ { \mathrm { f e a s } } = \{ \mathcal { R } \in \mathbb { R } ^ { K N ^ { 2 } }$ | $\begin{array} { r } { \sum _ { p \in P _ { s t } } r _ { p } = 1 , \forall s , t \in V _ { : } } \end{array}$ , and $r _ { p } \geq 0 , \forall s , t \in V , p \in P _ { s t } \}$

$$
\begin{array} { r l } & { L ( \mathcal { R } , m , \lambda ) = m + \displaystyle \sum _ { e \in E } \lambda _ { e } ( \displaystyle \sum _ { s , t \in V } \displaystyle \sum _ { p \in P _ { s t } , p \ni e } D _ { s t } r _ { p } - m \cdot c ( e ) ) } \\ & { \qquad = \bigg ( 1 - \displaystyle \sum _ { e \in E } \lambda _ { e } c ( e ) \bigg ) m + \displaystyle \sum _ { e \in E } \displaystyle \sum _ { s , t \in V } \sum _ { p \in P _ { s t } , p \ni e } \lambda _ { e } D _ { s t } r _ { p } } \\ & { \qquad = \bigg ( 1 - \displaystyle \sum _ { e \in E } \lambda _ { e } c ( e ) \bigg ) m + \displaystyle \sum _ { s , t \in V } \displaystyle \sum _ { p \in P _ { s t } } \sum _ { e \in p } \lambda _ { e } D _ { s t } r _ { p } . } \end{array}\tag{4}
$$

The transition from the second to the third line in Equation (4) involves swapping the order of summation. A step-by-step derivation is provided in Appendix B.1 for completeness.

Dualizing only the capacity constraints while keeping the simplex constraints in the primal domain is standard and yields the same LP dual as the full Lagrangian construction, since the dual function is defined by minimizing $L ( \mathcal { R } , m , \lambda )$ over $\mathcal { R } \in \mathcal { R } _ { \mathrm { f e a s } }$ . Because the underlying TE formulation is a feasible and bounded linear program, strong duality holds.

Derive the primal optimal from the Lagrangian. Since the primal problem is a linear programming problem, the optimal solution for R can be directly obtained by optimizing the Lagrangian function, as shown in Equation (5), where $\lambda ^ { * }$ is the optimal solution of λ.

$$
\operatorname* { m i n i m i z e } _ { \mathcal { R } , m } \left\{ L ( \mathcal { R } , m , \lambda ^ { * } ) | \mathcal { R } _ { \mathrm { f e a s } } \right\} .\tag{5}
$$

Since only the second term involves R in Equation (4), it can be rewritten in the form of Equation (6).

$$
\operatorname* { m i n i m i z e } _ { \mathcal { R } , m } \Bigg \{ \sum _ { s , t \in V } \sum _ { p \in P _ { s t } } \sum _ { e \in p } \lambda _ { e } ^ { * } D _ { s t } r _ { p } | \mathcal { R } \in \mathcal { R } _ { \mathrm { f e a s } } \Bigg \} .\tag{6}
$$

Furthermore, the optimization problem specified in Equation (6) can be rewritten as minimize $\begin{array} { r } { \mathcal { R } _ { - } m \left\{ \sum _ { s , t \in V } D _ { s t } \sum _ { p \in P _ { s t } } \bigl ( \sum _ { e \in p } \lambda _ { e } ^ { * } \bigr ) r _ { p } \big | \mathcal { R } \ \in \quad \mathcal { R } _ { \mathrm { f e a s } } \right\} } \end{array}$ This reformulation shows that the objective function and the feasible region constraint are independent for each source-destination pair $\scriptstyle ( s , t )$ . Given this structuring, we can decouple the optimization for each source-destination pair under the premise of maintaining optimality. The optimization problem for each pair can be formulated as in Equation (7).

$$
\begin{array} { r l r l } & { \boxed { \mathrm { m i n i m i z e } } } & & { \displaystyle \sum _ { p \in P _ { s t } } D _ { s t } ( \sum _ { e \in p } \lambda _ { e } ^ { * } ) r _ { p } } \\ & { \mathrm { s u b j e c t \ t o } } & & { \displaystyle \sum _ { p \in P _ { s t } } r _ { p } = 1 , r _ { p } \ge 0 , \forall p \in P _ { s t } . } \end{array}\tag{7}
$$

The solution to Equation (7) is remarkably simple. Since the $D _ { s t }$ can be treated as a constant, it can be temporarily set aside. The objective $\begin{array} { r } { \sum _ { p \in P _ { s t } } ( \sum _ { e \in p } \lambda _ { e } ^ { * } ) r _ { p } } \end{array}$ is minimized by placing all the weight on a path $p \in P _ { s t }$ with the smallest $\begin{array} { r } { \sum _ { e \in p } \lambda _ { e } ^ { * } ( \mathrm { i } . e } \end{array}$ ., the “shortest” path under edge weights $\lambda ^ { * } )$ . If the minimum-cost path is unique, the optimal solution is one-hot: assign $r _ { p } = 1$ to that path and $r _ { p } = 0$ to all others. If there are ties (i.e., multiple paths attain the same minimum $\Sigma _ { e \in p } \lambda _ { e } ^ { * } )$ , the primal optimum is not unique: any split-ratio vector that assigns total mass 1 over the tied minimum-cost paths is optimal.

In deep learning training, we implement this mapping by applying the Softmin operation to $\textstyle \sum _ { e \in p } \lambda _ { e } ^ { * }$ across all paths $p \in P _ { s t }$ . Softmin transforms these values into a probability distribution and handles ties deterministically: equal-cost paths receive equal probabilities, while ensuring that the probabilities sum to 1. Compared to hard minimization, this yields a smooth, differentiable approximation; with a finite smoothing strength, it may assign a small probability mass to nearminimum-cost paths, trading exact hard-min selection for differentiability and numerical stability.

Update operator on dual variables. By now, we know that as long as the optimal dual variables can be obtained, the optimal splitting ratio can be easily determined. The next question is how to adjust the dual variables by defining an update operator on the dual space, analogous to the operator introduced in §4.1 for the primal variables. To address this, we first compute the derivative of Equation (4) to the dual variable. For any $\lambda _ { e } ,$ , the derivative is given in Equation (8).

$$
\frac { \partial L } { \partial \lambda _ { e } } = \sum _ { s , t \in V } \sum _ { p \in P _ { s t } , p \ni e } D _ { s t } r _ { p } - m \cdot c ( e ) .\tag{8}
$$

$$
\lambda _ { e } ^ { \mathrm { n e w } } = \lambda _ { e } - f _ { \mathrm { D u a l } } ( F ( e ) , \mathrm { M L U } , c ( e ) ) .\tag{9}
$$

Based on Equation (8), $f _ { \mathrm { { D u a l } } } ( \cdot )$ serves as the concrete realization of the update operator on the dual variables. It takes three inputs—(i) the flow passing through the edge $F ( e )$ , (ii) the MLU, and (iii) the edge capacity $c ( e )$ —and produces one output, the adjustment ∆λ. We learn this mapping using a neural network. The adjustment procedure for λ is as follows: given λ, we first compute the corresponding R using summation and Softmin operations. Based on ${ \mathcal { R } } ,$ we derive the three input features and feed them into the neural network, which outputs the update for $\lambda _ { e } .$ . This process is repeated until a predefined number of iterations is reached. The procedure is summarized in Pseudocode 1 in Appendix C.2.

## 4.3 Framework design

Initial dual variable generation module design. We first design how to solve for the initial dual variable. In principle, the update operator can be applied starting from any value; however, a well-chosen initialization can reduce the iterations required. The selection method is not unique, and we adopt a heuristic approach. As can be seen from Equation (7), λ can be interpreted physically as the "congestion price". When the "congestion price" on a path $( \sum _ { e \in p } \lambda _ { e } )$ is too high, $r _ { p }$ should be smaller to avoid excessive network congestion. Therefore, the overarching idea for determining the initial value is that this value should reflect a certain degree of congestion.

Our approach is as follows: For each path, we use a neural network that receives the traffic flow for the sourcedestination pair it serves, along with the bottleneck edge capacity $( \mathrm { m i n } _ { e \in p } c ( e ) )$ of that path. It outputs a potential load value for each path, forming a potential load vector $\Psi ^ { ( 1 , | \Phi | ) }$ where Φ denotes the set of all paths. Subsequently, the potential loads of the paths passing through each edge are aggregated to determine the “potential load” for each edge, which can be computed by calculating $\Psi ^ { ( 1 , | \Phi | ) } \times \xi ^ { ( | \Phi | , | \breve { E } | ) }$ , where $\xi ^ { ( | \Phi | , | E | ) }$ is the path-to-edge matrix, and $\xi _ { i , j } = 1$ indicates that path i contains edge j.

Overall framework of Geminet. The overall framework of Geminet comprises two main components: the Initial Dual Variable Generation Module and the Update Module, as illustrated in Figure 3. The workflow proceeds as follows. First, for each path, the demand it serves and the capacity of its bottleneck edge are used as inputs to the MLP 1, which generates the potential path load. Based on the mapping between paths and edges, the potential path loads are then aggregated to obtain the potential edge loads, serving as the initial values of the dual variables. Then, the dual update operator (MLP 2) iteratively refines the dual variables for a limited number of iterations. Finally, the updated dual variables are used to compute the split ratios-the output of Geminet.

![](images/e3ac3ac9757719eca8abc64a310efd982d899d25d2fb2c2f0bb9a203bbf1bfc2.jpg)  
Figure 3: Illustration of Geminet’s overall framework, which can be divided into two parts: the Initial Dual Variable Generation Module and the Update Module. MLP 1 predicts the potential load for initializing the dual variables; MLP 2 implements the dual-update operator described in §4.2. Blocks with the same label (e.g., MLP 1, MLP 2) share parameters.

Training methodology. Geminet is trained end-to-end, where the entire workflow-from the initial demand and bottleneck ca pacity inputs to the final split ratios-is optimized jointly. This design allows all components to be trained simultaneously under a unified objective, eliminating the need for separate optimization stages. Such an end-to-end paradigm has proven to be effective in the machine learning community [29].

## 5 Evaluation

## 5.1 Methodology

We evaluate Geminet using real-world datasets and compare Geminet with state-of-the-art ML-based traffic engineering schemes. For detailed information about the evaluation setup, including machine specifications, CUDA version, and other configurations, please refer to Appendix C.4.

Topologies. We evaluate Geminet on both single-cluster and multi-cluster topologies. Following [9], a cluster is defined as a group of topologies sharing the same set of nodes and edges. A topology is single-cluster if its nodes and edges remain unchanged across all snapshots; otherwise, it is multi-cluster.

For single-cluster topologies, we cover three settings where TE is commonly applied—WANs, the AS-level Internet, and DCNs—using canonical datasets from prior work [37, 44, 58]. For WANs, we use GEANT [53] and two Topology Zoo networks (Cogentco and KDL) [32]. For the AS-level Internet, we use the CAIDA ASN topology [15]. For DCNs, we use the Meta WEB DC [47] and model both PoD and ToR levels with a direct-connect topology [37]: PoD is fully connected, and ToR is a random regular graph.

For multi-cluster topologies, we evaluate on DynGeant, a dynamic variant of GEANT that evolves over time through changes in topology and link capacities. Since the HARP dataset is not publicly available, we construct DynGeant with dynamic characteristics similar to those described in HARP [9]. The topological variations of DynGeant are visualized in Appendix C.6, specifically in Figure 10 and Figure 11.

For each cluster, we use Yen’s algorithm to precompute the 4 shortest [34] paths between each source-destination pair, serving as the candidate paths for flow allocation.

Traffic data. For GEANT and Meta, we use publicly available traffic traces [47, 53]. For Cogentco, KDL (Topology Zoo), and ASN, we generate traffic using the gravity model [10, 45]. For DynGeant, we use the GEANT trace and apply the gravity model only for newly introduced source–destination pairs due to node additions. Unless otherwise specified, we use 75% of the data for training and 25% for testing.

Metrics. (i) TE Performance: The quality of the TE decision. It is presented by the Normalized MLU, defined as the ratio of the MLU achieved by the ML-driven TE scheme to that of the optimal solution (obtained using the Gurobi optimization solver). (ii) Memory Usage: The GPU memory consumption during training. (iii) Time-to-Performance: The training time required to achieve specific performance targets.

Baselines. We compare Geminet with state-of-the-art MLbased TE schemes, including HARP, SaTE, DOTE, TEAL, RedTE, and FIGRET. HARP, SaTE, DOTE, TEAL, and RedTE are described in §2.1. FIGRET, designed for traffic uncertainty, shares DOTE’s architecture but introduces an additional loss function to enhance robustness. If the input is the exact traffic matrix at the current time step, traffic uncertainty is absent, and FIGRET degenerates to DOTE. RedTE also determines split ratios based on local information from the previous time step. Therefore, both FIGRET and RedTE are evaluated only under the traffic-uncertainty setting (§5.5). Hyperparameter details are provided in Appendix C.5.

## 5.2 Handling topology changes

We compare the performance of Geminet with HARP and SaTE on the changing topology DynGeant. The characteristics of DynGeant and our train/test split are described in §5.1; all results reported below are obtained on the test set. The results evaluated on the test set are summarized in Table 2. From these results, we make two key observations:

• Under the premise that Geminet and HARP perform similarly, the memory usage of Geminet is 4% of that of HARP. Regarding convergence speed, Geminet reaches the target performance 1.9×, 2.7×, and 3.6× faster at the 1.2, 1.18, and 1.16 Normalized MLU thresholds, respectively.

• For HARP, memory consumption for handling similar-scale topologies, GEANT and DynGeant, is 0.07 and 0.53, respectively. This is because HARP first applies a graph neural network to generate edge embeddings and then uses a transformer to derive path embeddings. In static topologies, where the network structure and edge-path mappings remain unchanged, embeddings are computed only once. However, in changing topologies, HARP must recompute embeddings for each data point.

• For SaTE, its performance is inferior to that of Geminet and HARP. Methods that mainly rely on GNN and reinforcement learning do not achieve the best results in minimizing MLU, as demonstrated in several studies, including SaTE itself [9, 37, 57]. The underlying reason for this phenomenon requires further investigation.

<table><tr><td colspan="2"></td><td>Geminet</td><td>HARP</td><td>SaTE</td></tr><tr><td rowspan="3">Performance (Normalized MLU)</td><td>Average</td><td>1.12</td><td>1.14</td><td>1.47</td></tr><tr><td>25th Pct. 50th Pct.</td><td>1.07 1.12</td><td>1.09 1.11</td><td>1.18</td></tr><tr><td>75th Pct.</td><td>1.16</td><td>1.16</td><td>1.32 1.67</td></tr><tr><td colspan="2"></td><td>1.28 0.02</td><td>1.33</td><td>2.46</td></tr><tr><td colspan="3">Memory Usage (GiB)</td><td>0.53</td><td>0.19</td></tr><tr><td colspan="2">Time-to-Performance (s) (1.2/1.18/1.16 Normalized MLU)</td><td>43/53/59</td><td>82/146/214</td><td>1</td></tr></table>

Table 2: Comparing Geminet, HARP, and SaTE on DynGeant.

## 5.3 Comparing in single-cluster topologies

We compare TE schemes on single-cluster topologies, focusing on performance, the number of neural network parameters, GPU memory usage, and convergence speed.

Performance. Figure 4(a) and Figure 4(b) summarize TE performance for two scenarios: (a) when path orders in training and testing are the same, and (b) when they are shuffled. Geminet and HARP perform well in both cases, while DOTE struggles under shuffled conditions. As discussed in §2.1, TEAL’s independent optimization for each source-destination pair may sometimes lead to suboptimal results, e.g., as shown in Figure 4(a). Results for additional topologies are provided in Appendix D.2, which exhibit similar characteristics.

Number of neural network model parameters. In Figure 5(a), we analyze how the number of model parameters for Geminet, HARP, TEAL, SaTE, and DOTE/FIGRET change with topology size. It can be observed that the number of Geminet’s model parameters is significantly smaller than the other four methods. For example, on the GEANT topology, the number of parameters in Geminet is only 0.07 of TEAL, 0.026 of HARP, 0.011 of SaTE, and $\mathbf { 4 \times 1 0 ^ { - 4 } }$ of DOTE/FI-GRET. Smaller parameter sizes offer many advantages: in addition to requiring less model memory, smaller models typically require less training data, are less prone to overfitting, and may exhibit better generalization performance [52]. The constant parameter counts of TEAL, HARP, and

SaTE are expected. These methods represent topology using weight-sharing graph-/set-based modules (e.g., GNN message passing and permutation-invariant attention), whose trainable weights are shared across all nodes/edges/paths; thus, the number of parameters is determined by fixed hyperparameters rather than the topology size.

Memory Usage. The GPU memory usage results are summarized in Table 1. As shown, Geminet has the smallest memory usage among all schemes. Moreover, compared to HARP, another TE scheme capable of handling changing topologies, Geminet significantly reduces memory usage. For instance, on the small-scale GEANT topology, its memory usage is only 25.6% of HARP, and on the large-scale Meta WEB DC ToR topology, its memory usage is just 9.3% of HARP. For HARP, on the KDL topology, it is unable to run even on modern GPUs with 80 GiB of memory. According to our evaluations, even with a batch size of 1 and FP16 training, HARP still consumes 67 GiB of memory on the KDL topology.

To quantify the savings contributed solely by the dualitybased edge-level formulation (edge-level vs. path-level variables), we conduct an ablation in Appendix D: while achieving comparable final TE performance, the edge-level variant reduces training GPU memory by 19.0%–25.6% on large topologies (Cogentco, WEB ToR, and KDL).

Time-to-Performance. We compare Time-to-Performance of several methods on large-scale KDL topologies, as shown in Figure 5(b). To ensure fairness, we set the batch size of all methods to 1, since HARP cannot run with larger batches due to out-of-memory issues. As illustrated in Figure 5(b), Geminet converges faster than HARP and performs comparably to DOTE, which only uses a few fully connected layers. Specifically, the times required for Geminet, DOTE, and HARP to reach a normalized MLU of 1.01 are 77s, 56s, and 1357s, respectively. The convergence speed of Geminet is 18× faster than that of HARP. For a fixed topology with sufficient memory and training data, DOTE can converge fast, since it only has a few fully connected layers, and its forward and backward passes are fast due to the shallow depth. We omit TEAL and SaTE from Figure 5(b) for readability, since RL-based methods typically take much longer to converge than the baselines shown. For example, TEAL requires about 8 hours to converge on KDL (consistent with TEAL’s report).

## 5.4 Handling link failure

In this section, we compare the ability of ML-based TE schemes to handle link failures. Since TEAL sometimes performs sub-optimally, we focus only on comparing Geminet, HARP, and DOTE. For Geminet and HARP, handling link failures can be regarded as a change in edge capacity. DOTE’s strategy for handling link failures is local rescaling [43]. Specifically, traffic on unavailable tunnels is rerouted to the surviving tunnels in proportion to the split ratios.

Figure 4(c) shows the impact of randomly selected link failures in the GEANT. Geminet performs on par with HARP in handling link failures. Moreover, ML-based TE schemes like Geminet and HARP, which support variable topologies, outperform DOTE, which relies on rerouting. Results for other topologies in Appendix D.7 exhibit similar trends.

![](images/0afe899c7fd80a987a92d223898c0e277b9758e8ede1554b813a5095a40f7f99.jpg)  
(a) TE performance on GEANT under original and shuffled paths.

![](images/2425e90e20adf2b647b30cac645b9f153fe8d02126195ee01f60c4aa8be2170b.jpg)

![](images/b2a099164fe92a45cf1e23d4dcafa0a25d32e478ad9b51f2e12adccf5fbbaa19.jpg)  
Number of Failures  
(c) Coping with different numbers of random link failures on GEANT.

Figure 4: TE performance across different scenarios, including path shuffling (4(a), 4(b)) and link failures (4(c)). The y-axis shows the MLU normalized by the optimal MLU obtained using Gurobi, and is therefore always greater than 1.  
![](images/692b4b7099e3242b1d54ebc4359d26c6a01e971fd5ad997f960822a1b9c5e6b7.jpg)  
(a) Comparison of the number of model parameters.

![](images/443e1fecac9f42ad6281cdd2f427c3549b4193c3e356603eb9ddc432147a213a.jpg)  
(b) Comparison of Time-to-Performance on KDL.  
Figure 5: Comparison of the number of model parameters and Time-to-Performance across different TE schemes.

## 5.5 Handling traffic uncertainty

Performance comparison across TE schemes. Our results so far have evaluated schemes using exact traffic matrices. However, in practice, both optimization solvers and ML-based schemes operate with predicted traffic matrices. Consequently, we next aim to evaluate the performance of our algorithm under traffic uncertainty. Similar to HARP [9], we first predict the traffic matrices and then feed these predicted matrices to Geminet. During the training phase, TE configurations are generated using the predicted matrix, but the loss is computed using the actual matrix. In the inference phase, only the predicted matrix is available to Geminet. For traffic prediction, we employ two methods, as described in [9]: (i) MovAvg: The predicted value is the average of the corresponding historical window. (ii) LinReg: The predicted value is based on linear regression applied to the historical window. The historical window length is set to 12 [9, 43]. The performance compari son of Geminet, HARP, and Gurobi on the dynamic topology

DynGeant under predicted traffic demands is summarized in Figure 6. First, similar to findings in [9], ML-based TE demonstrates an ability to learn robustness against prediction errors compared to Gurobi. Second, Geminet shows a lower mean and 50th percentile compared to HARP. However, in extreme cases, such as the top end of the whiskers in the MovAvg boxplot, Geminet exhibits higher values. This is due to their differing adjustment strategies: Geminet adjusts at the edge level, while HARP operates at the path level. Edge-level adjustments aggregate flows from multiple paths, allowing prediction errors to partially cancel out, which generally benefits Geminet. However, when prediction errors across paths align, this cancellation effect diminishes, leading to greater errors and causing Geminet to underperform in extreme cases.

To compare Geminet and HARP with end-to-end approaches like DOTE and FIGRET, which directly map historical traffic matrices to next-time TE decisions, we evaluate them on the WEB DC topology under two scenarios: (i) fixed edge capacities and (ii) changing edge capacities, with FI-GRET’s traffic burst handling weight set to 0.1. The results, summarized in Figure 7, show that end-to-end methods outperform Geminet and HARP in handling traffic uncertainty when edge capacities are fixed. However, their performance degrades significantly when edge capacities change (PoD WEB CC), as they assume a static topology. Additional results on other topologies are provided in Appendix D.5.

Discussion on RedTE performance. We observe that RedTE performs worse than expected in Figure 7 even when there is no topology change. First, we clarify that RedTE follows the standard one-step-ahead control setting: it observes the state at time t and outputs an action applied to the demand at time t+1, rather than applying actions to the same instantaneous demand (consistent with the RedTE paper and official code [1]). This formulation is more effective when the control interval is short; at the sampling granularity of the public traces we use, the demand can change non-trivially between consecutive steps. Second, we reproduce RedTE using the authors’ open-source implementation and recommended hyperparameters; however, RL-based methods are harder to train and tune and can be sensitive to training stability, so our results may underestimate RedTE’s best achievable performance, which we acknowledge as a limitation. Additionally, we provide an analysis of RedTE’s large memory footprint in Appendix C.7.

![](images/dd996fea093babef60de006ecd0f2c4136acbf0cdc834f3a846eae76c32590dc.jpg)

![](images/86478167b01151811a8ab783c159f75fd8bf488302721bf242c02f85c82aee72.jpg)

![](images/3b6928ecc41970b5ee372d21b2dae4b59d701435bf0ea1382c4af59aa0700f8b.jpg)  
Figure 6: Comparison of Geminet, HARP, and Gurobi performance on DynGeant with predicted traffic demands.  
Figure 7: Comparison of schemes on PoD Figure 8: Cross-topology generalization WEB under traffic uncertainty, where CC results with models trained on GEANT represents changing edge capacity. and tested on different topologies.

## 5.6 Computation Time

We analyze the computation time of ML-based TE schemes and Gurobi. We create the model and run inference directly for ML-based TE schemes with too large memory requirements to train, as whether the model has been trained does not affect inference time. The results are summarized in Figure 21. Figure 21 includes both WAN and DC topologies; the 8-node and 324-node cases correspond to DC networks. We measure the end-to-end latency from receiving the topology, traffic, and paths to outputting splitting ratios, including preprocessing overhead (e.g., bipartite map construction in SaTE to form the input of its neural network). From the results, we draw the following findings: (i) ML-based TE schemes have an advantage over Gurobi in computation time, being faster than two orders of magnitude for large-scale topologies such as KDL. (ii) The two TE schemes, Geminet and HARP, which are capable of handling changing topologies, require iterative adjustments, making them slower than TEAL and DOTE. (iii) Among the ML-based TE schemes designed for changing topologies, Geminet is faster than HARP and SaTE. On the KDL topology, Geminet achieves a computation speed 2.3× that of HARP. (iv) For ASN, its average path length is shorter than KDL, resulting in a sparser path-to-edge mapping. Thus, the computation time does not increase sig nificantly for TEAL, Geminet, and HARP, which all process path-edge relationships during inference. In contrast, computation time increases on ASN for DOTE, whose model size depends only on the number of nodes. A similar effect holds for the DC topologies, where paths are typically shorter and the path–link mapping is sparser. In addition, to better support deployment considerations, we report Geminet’s peak GPU memory footprint during inference in Appendix D.8.

## 5.7 Handling drastically different topology

In this section, we evaluate the performance of Geminet and HARP when trained on one topology and tested on a completely different one. SaTE is omitted here due to its suboptimal performance. Specifically, both models are trained on GEANT and tested on Meta WEB PoD-level and Cogentco topologies, with results summarized in Figure 8. We observe that when the test topology differs substantially from the training topology, both Geminet and HARP exhibit noticeable performance degradation, which is a typical manifestation of domain shift in machine learning. Consequently, training on a small topology and directly deploying on a large and structurally different topology without adaptation is unlikely to yield optimal TE performance. To rule out that the above trend is an artifact of a particular train/test direction, Appendix D.9 (Figure 25) reports the reverse transfer setting (trained on Cogentco and tested on Meta WEB PoD-level and GEANT), which shows a similar degradation. Notably, we do not observe a consistent winner between Geminet and HARP across transfer directions; the relative performance depends on the specific source–target pair and the induced domain shift.

## 5.8 Visualization of the Update Process

We provide several examples to visualize the update process. Results on Meta WEB PoD-level and GEANT are shown in Figure 26. For clarity, we select the 1st, 100th, and 200th test samples as illustrative cases. As can be seen, the update operator iteratively drives the solution towards the optimum within only a few steps. This not only offers an intuitive visualization but also empirically verifies that the learned operator effectively captures the desired update dynamics.

Convergence behavior. Figure 26 empirically demonstrates a convergent optimization trajectory: the normalized MLU decreases over iterations and gradually plateaus, indicating diminishing improvements after several update steps. Due to the black-box nature of the learned update operator, providing rigorous theoretical convergence/stability bounds is non-trivial. Therefore, we unroll a fixed number of iterations T and rely on empirical evidence to validate stability.

Controlled probe of the learned updater. To better understand what the core network learns, we conduct a controlled input sweep on MLP 2: we fix link capacity and jointly vary the $\mathbf { L U / M L U } \in ( 0 , 1 ]$ and the current dual variable λ, with both ranges calibrated from real inference trajectories (Appendix Figure 27). The resulting response surface shows that the network tends to increase the dual variable of edges whose utilization approaches the bottleneck, thereby raising their routing costs and steering traffic away from congested links.

## 6 Discussion

Extensibility to other objectives. Other optimization objectives can generally be categorized into two types. The first includes convex objectives, such as maximizing total throughput, which can often be formulated similarly to MLU. Geminet can be adapted to optimize these objectives with only minor modifications. The second category consists of non convex and non-differentiable objectives, such as minimizing flow completion time or packet loss rate, which often lack explicit analytical formulations. These present a greater challenge for existing ML-based approaches, which are currently not well-suited to handle such objectives. A potential solution is to integrate a simulator that can approximate these objectives and provide feedback, allowing an ML-based method to refine its strategy. We acknowledge that when the objective does not admit a closed-form analytical expression, Geminet cannot be directly applied, and additional neural modules may be necessary. We leave this exploration for future work.

Improving Geminet’s solution time. As discussed in §5.6, Geminet takes longer to compute solutions than DOTE, primarily because DOTE produces results directly through fully connected layers, whereas Geminet relies on an adjustment process. This process requires computing gradient-related quantities, such as MLU, which involves sparse matrix multiplications. These computations bottleneck Geminet’s solution time. This is the cost of supporting changing topologies, which remains an area for future optimization; in particular, standard accelerations for sparse matrix multiplications (e.g., mixed precision and more efficient compressed sparse formats) may help reduce this overhead.

End-to-end training of Geminet with prediction tasks. Figure 7 (§5.5) shows that in static topologies, end-to-end meth ods (DOTE/FIGRET), which directly map historical traffic matrices to TE decisions via joint training, outperform twostage pipelines (Geminet/HARP) under traffic uncertainty. This benefit largely comes from mitigating the mismatch between prediction losses (e.g., MSE) and TE objectives (e.g., MLU) [43]. Extending this idea to TE schemes that handle changing topologies is non-trivial, since their iterative procedures require accurate demands to evaluate MLU; enabling end-to-end training in this setting remains open.

How to handle drastic topology changes. As shown in §5.7, Geminet’s performance declines when the test topology differs markedly from the training one. A practical remedy is to apply fine-tuning when adapting to drastic topology changes. We acknowledge that we do not yet have a precise quantitative definition of what constitutes a drastic shift; qualitatively, we consider a shift to be drastic when it changes the structural characteristics of the topology (e.g., connectivity patterns or overall sparsity), rather than incremental updates such as adding/removing a few nodes or links or adjusting link capacities. In practice, engineers may adopt periodic fine-tuning when such structural changes are detected. Thanks to Geminet’s small model size, we expect only a few iterations would suffice for convergence, and we leave this for future work.

## 7 Related work

TE is widely used in WANs and data centers. However, as network topologies expand, TE optimization becomes increasingly time-consuming. To address this, efforts have focused on accelerating TE, including scaling optimization via decomposition methods [4, 22, 26, 42]. However, these methods are constrained by limited subproblem partitioning, balancing runtime and TE performance, but achieving only modest parallelism and speedup. These limitations have spurred solver-free accelerators, which optimize per-SD split ratios via balanced binary search [39, 40], as well as ML-based TE.

ML-based TE has been extensively studied [9, 23, 36, 37, 41, 43, 54, 58, 59]. TEAL [58] leverages ML to accelerate TE decision-making, while DOTE [43] optimizes routing under traffic uncertainty using historical traffic demand. FI-GRET [37] enhances robustness against traffic bursts by incorporating an additional loss function. Then, HARP [9] introduces ML-based TE for topology variations, but its high computational cost limits practicality. In this work, we propose a lightweight ML-based TE solution for dynamic topologies, making it more suitable for real-world deployment.

For link failures, TE schemes are either proactive or reactive. Proactive methods guarantee congestion-free operation across all predefined failure scenarios [27, 35, 56] or enough scenarios to meet a percentile target [13, 17], often via conservative bandwidth allocation. Reactive methods adapt after failures via local rescaling or explicit recomputation [4, 34]. These strategies can be combined, and recent ML-based TE further incorporates fault tolerance via failureaware losses [38]. Our approach is reactive and adapts to post-failure topologies.

## 8 Conclusion

We introduce Geminet, a framework that leverages a dualitybased update process for lightweight traffic engineering in dynamic topologies. Geminet decouples the neural network from topology by learning a topology-agnostic update operator and applies duality theory to transform the optimization problem from the path level to the edge level. Our evaluation demonstrates that Geminet substantially reduces computational and memory overhead while maintaining performance, showing its potential for deployment in production.

## Acknowledgments

We sincerely thank our shepherd, T. S. Eugene Ng, and the anonymous reviewers for their constructive feedback. This work was supported by the NSF China (No. U25B2039) and the Zhongguancun Academy (No. C20250205).

## References

[1] Github repository containing the redte code. https: //github.com/NASP-THU/RedTE.git, 2024.

[2] Github repository containing the sate code. https:// github.com/hyizhak/satellite-te.git, 2025.

[3] Github repository containing our code. https:// github.com/Geminet/Geminet.git, 2026.

[4] Firas Abuzaid, Srikanth Kandula, Behnaz Arzani, Ishai Menache, Matei Zaharia, and Peter Bailis. Contracting wide-area network topologies to solve flow problems quickly. In 18th USENIX Symposium on Networked Systems Design and Implementation (NSDI 21), pages 175–200, 2021.

[5] Sugam Agarwal, Murali Kodialam, and TV Lakshman. Traffic engineering in software defined networks. In 2013 Proceedings IEEE INFOCOM, pages 2211–2219. IEEE, 2013.

[6] Ian F Akyildiz, Ahyoung Lee, Pu Wang, Min Luo, and Wu Chou. A roadmap for traffic engineering in sdnopenflow networks. Computer Networks, 71:1–30, 2014.

[7] Mohammad Al-Fares, Sivasankar Radhakrishnan, Barath Raghavan, Nelson Huang, Amin Vahdat, et al. Hedera: dynamic flow scheduling for data center networks. In Nsdi, volume 10, pages 89–92. San Jose, USA, 2010.

[8] Mohammad Alizadeh, Tom Edsall, Sarang Dharmapurikar, Ramanan Vaidyanathan, Kevin Chu, Andy Fingerhut, Vinh The Lam, Francis Matus, Rong Pan, Navindra Yadav, et al. Conga: Distributed congestion-aware load balancing for datacenters. In Proceedings of the 2014 ACM conference on SIGCOMM, pages 503–514, 2014.

[9] Abd AlRhman AlQiam, Yuanjun Yao, Zhaodong Wang, Satyajeet Singh Ahuja, Ying Zhang, Sanjay G Rao, Bruno Ribeiro, and Mohit Tawarmalani. Transferable neural wan te for changing topologies. In Proceedings of the ACM SIGCOMM 2024 Conference, pages 86–102, 2024.

[10] David Applegate and Edith Cohen. Making intradomain routing robust to changing and uncertain traffic demands: Understanding fundamental tradeoffs. In Proceedings of the 2003 conference on Applications, technologies, architectures, and protocols for computer communications, pages 313–324, 2003.

[11] Yossi Azar, Edith Cohen, Amos Fiat, Haim Kaplan, and Harald Racke. Optimal oblivious routing in polynomial time. In Proceedings of the thirty-fifth annual ACM symposium on Theory of computing, pages 383–388, 2003.

[12] Theophilus Benson, Ashok Anand, Aditya Akella, and Ming Zhang. Microte: Fine grained traffic engineering for data centers. In Proceedings of the seventh conference on emerging networking experiments and technologies, pages 1–12, 2011.

[13] Jeremy Bogle, Nikhil Bhatia, Manya Ghobadi, Ishai Menache, Nikolaj Bjørner, Asaf Valadarsky, and Michael Schapira. Teavar: striking the right utilizationavailability balance in wan traffic engineering. In Proceedings of the ACM Special Interest Group on Data Communication, pages 29–43. 2019.

[14] Stephen Boyd and Lieven Vandenberghe. Convex optimization. Cambridge university press, 2004.

[15] CAIDA. The caida as relationships dataset, 2022.

[16] Peirui Cao, Shizhen Zhao, Min Yee The, Yunzhuo Liu, and Xinbing Wang. Trod: Evolving from electrical data center to optical data center. In 2021 IEEE 29th International Conference on Network Protocols (ICNP), pages 1–11. IEEE, 2021.

[17] Yiyang Chang, Chuan Jiang, Ashish Chandra, Sanjay Rao, and Mohit Tawarmalani. Lancet: Better network resilience by designing for pruned failure sets. Proceedings ofthe ACM on Measurement and Analysis of Computing Systems, 3(3):1–26, 2019.

[18] Li Chen, Justinas Lingys, Kai Chen, and Feng Liu. Auto: Scaling deep reinforcement learning for datacenter-scale automatic traffic optimization. In Proceedings of the 2018 conference of the ACM special interest group on data communication, pages 191–205, 2018.

[19] Marco Chiesa, Gábor Rétvári, and Michael Schapira. Lying your way to better traffic engineering. In Proceedings of the 12th International on Conference on emerging Networking EXperiments and Technologies, pages 391–398, 2016.

[20] Anwar Elwalid, Cheng Jin, Steven Low, and Indra Widjaja. Mate: Mpls adaptive traffic engineering. In Proceedings IEEE INFOCOM 2001. Conference on Computer Communications. Twentieth Annual Joint Conference ofthe IEEE Computer and Communications Society (Cat. No. 01CH37213), volume 3, pages 1300–1309. IEEE, 2001.

[21] Bernard Fortz and Mikkel Thorup. Internet traffic engineering by optimizing ospf weights. In Proceedings IEEE INFOCOM 2000. conference on computer communications. Nineteenth annual joint conference ofthe IEEE computer and communications societies (Cat. No. 00CH37064), volume 2, pages 519–528. IEEE, 2000.

[22] Amitabha Ghosh, Sangtae Ha, Edward Crabbe, and Jennifer Rexford. Scalable multi-class traffic management in data center backbone networks. IEEE Journal on Selected Areas in Communications, 31(12):2673–2684, 2013.

[23] Fei Gui, Songtao Wang, Dan Li, Li Chen, Kaihui Gao, Congcong Min, and Yi Wang. Redte: Mitigating subsecond traffic bursts with real-time and distributed traffic engineering. In Proceedings of the ACM SIGCOMM 2024 Conference, pages 71–85, 2024.

[24] Chi-Yao Hong, Srikanth Kandula, Ratul Mahajan, Ming Zhang, Vijay Gill, Mohan Nanduri, and Roger Wattenhofer. Achieving high utilization with software-driven wan. In Proceedings ofthe ACM SIGCOMM 2013 Conference on SIGCOMM, pages 15–26, 2013.

[25] Sushant Jain, Alok Kumar, Subhasree Mandal, Joon Ong, Leon Poutievski, Arjun Singh, Subbaiah Venkata, Jim Wanderer, Junlan Zhou, Min Zhu, et al. B4: Experience with a globally-deployed software defined wan. ACM SIGCOMM Computer Communication Review, 43(4):3–14, 2013.

[26] Chuan Jiang, Zixuan Li, Sanjay Rao, and Mohit Tawar malani. Flexile: Meeting bandwidth objectives almost always. In Proceedings ofthe 18th International Conference on emerging Networking EXperiments and Technologies, pages 110–125, 2022.

[27] Chuan Jiang, Sanjay Rao, and Mohit Tawarmalani. Pcf: provably resilient flexible routing. In Proceedings ofthe Annual conference ofthe ACM Special Interest Group on Data Communication on the applications, technologies, architectures, and protocols for computer communication, pages 139–153, 2020.

[28] Wenjie Jiang, Rui Zhang-Shen, Jennifer Rexford, and Mung Chiang. Cooperative content distribution and traffic engineering in an isp network. In Proceedings of

the eleventh international joint conference on Measurement and modeling of computer systems, pages 239–250, 2009.

[29] John Jumper, Richard Evans, Alexander Pritzel, Tim Green, Michael Figurnov, Olaf Ronneberger, Kathryn Tunyasuvunakool, Russ Bates, Augustin Žídek, Anna Potapenko, et al. Highly accurate protein structure prediction with alphafold. nature, 596(7873):583–589, 2021.

[30] Srikanth Kandula, Dina Katabi, Bruce Davie, and Anna Charny. Walking the tightrope: Responsive yet stable traffic engineering. ACM SIGCOMM Computer Communication Review, 35(4):253–264, 2005.

[31] Srikanth Kandula, Ishai Menache, Roy Schwartz, and Spandana Raj Babbula. Calendaring for wide area networks. In Proceedings ofthe 2014 ACM conference on SIGCOMM, pages 515–526, 2014.

[32] Simon Knight, Hung X Nguyen, Nickolas Falkner, Rhys Bowden, and Matthew Roughan. The internet topology zoo. IEEE Journal on Selected Areas in Communications, 29(9):1765–1775, 2011.

[33] Alok Kumar, Sushant Jain, Uday Naik, Anand Raghuraman, Nikhil Kasinadhuni, Enrique Cauich Zermeno, C Stephen Gunn, Jing Ai, Björn Carlin, Mihai Amarandei-Stavila, et al. Bwe: Flexible, hierarchical bandwidth allocation for wan distributed computing. In Proceedings of the 2015 ACM Conference on Special Interest Group on Data Communication, pages 1–14, 2015.

[34] Praveen Kumar, Yang Yuan, Chris Yu, Nate Foster, Robert Kleinberg, Petr Lapukhov, Chiun Lin Lim, and Robert Soulé. {Semi-oblivious} traffic engineering: The road not taken. In 15th USENIX Symposium on Networked Systems Design and Implementation (NSDI 18), pages 157–170, 2018.

[35] Hongqiang Harry Liu, Srikanth Kandula, Ratul Mahajan, Ming Zhang, and David Gelernter. Traffic engineering with forward fault correction. In Proceedings of the 2014 ACM Conference on SIGCOMM, pages 527–538, 2014.

[36] Libin Liu, Li Chen, Hong Xu, and Hua Shao. Automated traffic engineering in sdwan: Beyond reinforcement learning. In IEEE INFOCOM 2020-IEEE Conference on Computer Communications Workshops (INFO-COM WKSHPS), pages 430–435. IEEE, 2020.

[37] Ximeng Liu, Shizhen Zhao, Yong Cui, and Xinbing Wang. Figret: Fine-grained robustness-enhanced traffic engineering. In Proceedings of the ACM SIGCOMM 2024 Conference, pages 117–135, 2024.

[38] Xiyuan Liu, Yang Liu, Jingyi Cheng, Ximeng Liu, and Shizhen Zhao. Faute: Fault-tolerant traffic engineering in data center network. In Proceedings of the 9th Asia-Pacific Workshop on Networking, pages 214–219, 2025.

[39] Yingming Mao, Qiaozhu Zhai, Ximeng Liu, Xinchi Han, Shizhen Zhao, Yuzhou Zhou, Zhen Yao, Xia Zhu, et al. Atro: A fast algorithm for topology engineering of reconfigurable datacenter networks. arXiv preprint arXiv:2507.13717, 2025.

[40] Yingming Mao, Qiaozhu Zhai, Ximeng Liu, Zhen Yao, Xia Zhu, and Yuzhou Zhou. A fast solver-free algorithm for traffic engineering in large-scale data center network. arXiv preprint arXiv:2504.04027, 2025.

[41] Bashir Mohammed, Mariam Kiran, and Nandini Krishnaswamy. Deeproute on chameleon: Experimenting with large-scale reinforcement learning and sdn on chameleon testbed. In 2019 IEEE 27th International Conference on Network Protocols (ICNP), pages 1–2. IEEE, 2019.

[42] Deepak Narayanan, Fiodar Kazhamiaka, Firas Abuzaid, Peter Kraft, Akshay Agrawal, Srikanth Kandula, Stephen Boyd, and Matei Zaharia. Solving large-scale granular resource allocation problems efficiently with pop. In Proceedings of the ACM SIGOPS 28th Symposium on Operating Systems Principles, pages 521–537, 2021.

[43] Yarin Perry, Felipe Vieira Frujeri, Chaim Hoch, Srikanth Kandula, Ishai Menache, Michael Schapira, and Aviv Tamar. {DOTE}: Rethinking (predictive){WAN} traffic engineering. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1557–1581, 2023.

[44] Leon Poutievski, Omid Mashayekhi, Joon Ong, Arjun Singh, Mukarram Tariq, Rui Wang, Jianan Zhang, Virginia Beauregard, Patrick Conner, Steve Gribble, et al. Jupiter evolving: transforming google’s datacenter network via optical circuit switches and software-defined networking. In Proceedings of the ACM SIGCOMM 2022 Conference, pages 66–85, 2022.

[45] Matthew Roughan, Albert Greenberg, Charles Kalmanek, Michael Rumsewicz, Jennifer Yates, and Yin Zhang. Experience in measuring backbone traffic variability: Models, metrics, measurements and meaning. In Proceedings of the 2nd ACM SIGCOMM Workshop on Internet Measurment, pages 91–92, 2002.

[46] Matthew Roughan, Mikkel Thorup, and Yin Zhang. Traffic engineering with estimated traffic matrices. In Proceedings of the 3rd ACM SIGCOMM Conference on Internet Measurement, pages 248–258, 2003.

[47] Arjun Roy, Hongyi Zeng, Jasmeet Bagga, George Porter, and Alex C Snoeren. Inside the social network’s (datacenter) network. In Proceedings of the 2015 ACM Conference on Special Interest Group on Data Communication, pages 123–137, 2015.

[48] Mohammad Shoeybi, Mostofa Patwary, Raul Puri, Patrick LeGresley, Jared Casper, and Bryan Catanzaro. Megatron-lm: Training multi-billion parameter language models using model parallelism. arXiv preprint arXiv:1909.08053, 2019.

[49] Nimit S Sohoni, Christopher R Aberger, Megan Leszczynski, Jian Zhang, and Christopher Ré. Lowmemory neural network training: A technical report. arXiv preprint arXiv:1904.10631, 2019.

[50] Martin Suchara, Dahai Xu, Robert Doverspike, David Johnson, and Jennifer Rexford. Network architecture for joint failure recovery and traffic engineering. ACM SIG-METRICS Performance Evaluation Review, 39(1):97– 108, 2011.

[51] Min Yee Teh, Shizhen Zhao, Peirui Cao, and Keren Bergman. Couder: robust topology engineering for opti cal circuit switched data center networks. arXiv preprint arXiv:2010.00090, 2020.

[52] Yingjie Tian and Yuqi Zhang. A comprehensive survey on regularization strategies in machine learning. Information Fusion, 80:146–166, 2022.

[53] Steve Uhlig, Bruno Quoitin, Jean Lepropre, and Simon Balon. Providing public intradomain traffic matrices to the research community. ACM SIGCOMM Computer Communication Review, 36(1):83–86, 2006.

[54] Asaf Valadarsky, Michael Schapira, Dafna Shahaf, and Aviv Tamar. Learning to route. In Proceedings of the 16th ACM workshop on hot topics in networks, pages 185–191, 2017.

[55] Hao Wang, Haiyong Xie, Lili Qiu, Yang Richard Yang, Yin Zhang, and Albert Greenberg. Cope: Traffic engineering in dynamic networks. In Proceedings of the 2006 conference on Applications, technologies, architectures, and protocols for computer communications, pages 99–110, 2006.

[56] Ye Wang, Hao Wang, Ajay Mahimkar, Richard Alimi, Yin Zhang, Lili Qiu, and Yang Richard Yang. R3: resilient routing reconfiguration. In Proceedings of the ACM SIGCOMM 2010 conference, pages 291–302, 2010.

[57] Hao Wu, Yizhan Han, Mohit Rajpal, Qizhen Zhang, and Jingxian Wang. Sate: Low-latency traffic engineering for satellite networks. In Proceedings ofthe ACM SIG-COMM 2025 Conference, pages 896–916, 2025.

[58] Zhiying Xu, Francis Y Yan, Rachee Singh, Justin T Chiu, Alexander M Rush, and Minlan Yu. Teal: Learningaccelerated optimization of wan traffic engineering. In Proceedings ofthe ACM SIGCOMM 2023 Conference, pages 378–393, 2023.

[59] Zhiyuan Xu, Jian Tang, Jingsong Meng, Weiyi Zhang, Yanzhi Wang, Chi Harold Liu, and Dejun Yang. Experience-driven networking: A deep reinforcement learning based approach. In IEEE INFOCOM 2018- IEEE conference on computer communications, pages 1871–1879. IEEE, 2018.

[60] Nicu Florin Zaicu, Matthew Luckie, Richard Nelson, and Marinho Barcellos. Helix: Traffic engineering for multi-controller sdn. In Proceedings of the ACM SIG-COMM Symposium on SDN Research (SOSR), pages 80–87, 2021.

[61] Zhizhen Zhong, Manya Ghobadi, Alaa Khaddaj, Jonathan Leach, Yiting Xia, and Ying Zhang. Arrow: restoration-aware traffic engineering. In Proceedings ofthe 2021 ACM SIGCOMM 2021 Conference, pages 560–579, 2021.

## Appendix

## A Notation table

We tabulate the notations in Table 3.

<table><tr><td rowspan=1 colspan=1>Notation</td><td rowspan=1 colspan=1>Description</td></tr><tr><td rowspan=1 colspan=1> $G ( V , E , c )$ </td><td rowspan=1 colspan=1>Network topology, V is node set, E is edgeset, and c assigns capacities to edges</td></tr><tr><td rowspan=1 colspan=1> $D$ </td><td rowspan=1 colspan=1>Demand matrix, where $\overline { { D _ { i j } } }$ denotes thetraffic from i to j</td></tr><tr><td rowspan=1 colspan=1> $P$ </td><td rowspan=1 colspan=1>Network paths, where $\overline { { P _ { s t } } }$ denotes the setof network paths through which the sources communicates with destination t</td></tr><tr><td rowspan=1 colspan=1> $r _ { p }$ </td><td rowspan=1 colspan=1>The split ratio of the traffic demand froms to t forwarded along path p</td></tr><tr><td rowspan=1 colspan=1> $\overline { { \mathcal { R } } }$ </td><td rowspan=1 colspan=1>TE configuration</td></tr><tr><td rowspan=1 colspan=1> $m$ </td><td rowspan=1 colspan=1>Max Link Utilization</td></tr><tr><td rowspan=1 colspan=1> $\overline { { U ( e ) } }$ </td><td rowspan=1 colspan=1>Link utilization of edge e</td></tr><tr><td rowspan=1 colspan=1> $\lambda _ { e }$ </td><td rowspan=1 colspan=1>Lagrange dual variable associated withedge e</td></tr><tr><td rowspan=1 colspan=1> $\overline { { L ( \mathcal { R } , m , \lambda ) } }$ </td><td rowspan=1 colspan=1>Lagrangian function</td></tr><tr><td rowspan=1 colspan=1> $\overline { { \Phi } }$ </td><td rowspan=1 colspan=1>The set of all paths</td></tr><tr><td rowspan=1 colspan=1> $\xi ^ { ( | \Phi | , | E | ) }$ </td><td rowspan=1 colspan=1>Path-to-Edge Matrix: A binary matrixindicating whether a given path icontains edge j. Specifically, $\xi _ { i j } = 1$ if edge j is part of path i</td></tr><tr><td rowspan=1 colspan=1> $\Psi ^ { ( | \Phi | , 1 ) }$ </td><td rowspan=1 colspan=1>A vector representing the potential loadassociated with each path</td></tr><tr><td rowspan=1 colspan=1> $\overline { { \Omega } }$ </td><td rowspan=1 colspan=1>The set of all source-destination pairs</td></tr><tr><td rowspan=1 colspan=1>S</td><td rowspan=1 colspan=1>The number of sub-traffic matrices obtainedby partitioning the traffic matrix.</td></tr></table>

Table 3: Notations used in this paper.

## B Mathematical Preliminaries

## B.1 Summation order exchange detail

We explain the transition from the second to the third line in Equation (4). We begin by writing out the second term of the second line in Equation (4), which is given by:

$$
\sum _ { e \in E s , t \in V } \sum _ { p \in P _ { s t } , p \ni e } \lambda _ { e } D _ { s t } r _ { p } .\tag{10}
$$

To facilitate this transition, we introduce the indicator function $I ( p , e )$ , which equals 1 if path p includes edge e (denoted $p \ni$ e), and 0 otherwise. Incorporating $I ( p , e )$ into the Equation (10), we rewrite it as:

$$
\sum _ { e \in E } \sum _ { s , t \in V } \sum _ { p \in P _ { s t } } I ( p , e ) \lambda _ { e } D _ { s t } r _ { p } .\tag{11}
$$

Since the summations in Equation (11) are independent and do not interfere with each other, we can rearrange the order of summation as follows:

$$
\sum _ { s , t \in V } \sum _ { p \in P _ { s t } } \sum _ { e \in E } I ( p , e ) \lambda _ { e } D _ { s t } r _ { p } .\tag{12}
$$

Given that the indicator function $I ( p , e )$ equals 1 only when $p \ni e ,$ , the summation $\textstyle \sum _ { e \in E } I ( p , e )$ simplifies to $\textstyle \sum _ { e \in p } .$ Consequently, Equation (12) can be rewritten as:

$$
\sum _ { s , t \in V } \sum _ { p \in P _ { s t } } \sum _ { e \in p } \lambda _ { e } D _ { s t } r _ { p } ,\tag{13}
$$

which is the second term of the third line in Equation (4).

## B.2 Primal optimal from Lagrangian

Lemma 1. The solution of the Equation (5) is primal optimal.

To prove LEMMA 1, we begin by presenting two foundational lemmas from duality theory [14]:

Lemma 2. For linear programming problems, strong duality always holds ifthe primal problem isfeasible and bounded [14].

Lemma 3. Ifstrong duality holds and the optimal dual variables ${ \boldsymbol { \lambda } } ^ { * } , \mathbf { v } ^ { * }$ are known, and the minimizer of $L ( x , \lambda ^ { * } , \mathbf { V } ^ { * } )$ , i.e., the solution of

$$
m i n i m i z e \quad f _ { 0 } ( x ) + \sum _ { i = 1 } ^ { m } \lambda _ { i } ^ { * } f _ { i } ( x ) + \sum _ { i = 1 } ^ { p } { \bf v } _ { i } ^ { * } h _ { i } ( x ) ,\tag{14}
$$

is unique. Then if the solution of Equation 14 is primal feasi-$b l e ,$ it must be primal optimal [14].

Given LEMMA 2 and LEMMA 3, we proof LEMMA 1 as follow:

Proof. Given that the original problem specified by Equation (1) is a linear programming problem, we apply LEMMA 2 to assert that strong duality holds. Furthermore, the minimization of the Lagrangian, as formulated in Equation (5), constitutes another linear problem. Since linear problems are a subset of convex optimization problems, the solution is unique. Therefore, according to LEMMA 3, solving Equation (5) yields the optimal solution to the original problem. □

## B.3 Dual problem of TE optimization

In this section, we present the dual problem of the primal problem defined by Equation (1), The dual function $g ( \lambda )$ is defined as the infimum of the Lagrangian $L ( \mathcal { R } , m , \lambda )$ with respect to the primal decision variables $\mathcal { R }$ and m: $g ( \lambda ) =$ $\mathrm { i n f } _ { \mathcal { R } , m } L ( \mathcal { R } , m , \lambda )$

(i) Minimization with Respect to m: The Lagrangian contains the following term involving m:

$$
\biggl ( 1 - \sum _ { e \in E } \lambda _ { e } c ( e ) \biggr ) m .
$$

To ensure the dual function $g ( \lambda )$ remains bounded, we analyze the behavior of this term in the following cases:

• If $\begin{array} { r } { 1 - \sum _ { e \in E } \lambda _ { e } c ( e ) > 0 . } \end{array}$ , the term $\begin{array} { r } { \left( 1 - \sum _ { e \in E } \lambda _ { e } c ( e ) \right) } \end{array}$ m becomes unbounded as $m \to - \infty ,$ , causing $L ( R , m , \lambda )$ to diverge to −∞. This makes the dual problem infeasible.

• If $\begin{array} { r } { 1 - \sum _ { e \in E } \lambda _ { e } c ( e ) < 0 } \end{array}$ , the term becomes unbounded as $m \to + \infty$ , leading to a similar divergence of $L ( R , m , \lambda )$ to −∞.

• Therefore, the only feasible case is when: $\begin{array} { r } { 1 - \sum _ { e \in E } \lambda _ { e } c ( e ) = 0 } \end{array}$

(ii) Minimization with Respect to $\mathcal { R }$ : The part of the Lagrangian involving R is given by:

$$
\sum _ { s , t \in V } \sum _ { p \in P _ { s t } } \sum _ { e \in p } { \lambda } _ { e } D _ { s t } r _ { p } .
$$

Minimizing this term with respect to R must satisfy the primal constraints $r _ { p } \ge 0$ and $\begin{array} { r } { \sum _ { p \in P _ { s t } } r _ { p } = 1 } \end{array}$ . As analyzed in §4.2, this is minimized when all the weight is placed on the path $p \in P _ { s t }$ with the smallest $\textstyle \sum _ { e \in p } \lambda _ { \epsilon }$ .

(iii) In summary, the dual problem is shown in Equation (15).

$$
\begin{array} { r l r l } & { \mathrm { ~ \ m a x i m i z e ~ } } & & { \displaystyle \sum _ { \lambda , t \in V } D _ { s t } \bigg ( \operatorname* { m i n } _ { p \in P _ { s t } } \big ( \displaystyle \sum _ { e \in p } \lambda _ { e } \big ) \bigg ) } \\ & { \mathrm { ~ s u b j e c t ~ t o ~ } } & & { 1 - \displaystyle \sum _ { e \in E } \lambda _ { e } c ( e ) = 0 , } \\ & { } & & { \lambda _ { e } \geq 0 , \forall e \in E . } \end{array}\tag{15}
$$

## C Additional Details

## C.1 Details of self-attention

In this section, we briefly introduce the computation process of self-attention and explain why using transformers to obtain path embeddings generates intermediate variables whose size is proportional to the square of the path length.

The self-attention mechanism processes an input sequence $X \in \mathbb { R } ^ { l \times d }$ , where l is the sequence length and d is the feature dimension, to compute a weighted output that captures contextualized representations of each position in the sequence. The process involves several steps:

1. Projection into Query, Key, and Value: The input X is transformed into three learned representations: Query (Q), Key (K), and Value (V). These are computed as: $Q =$ $X W _ { Q } , K = X W _ { K } , V = X W _ { V }$ , where $W _ { O } , W _ { K } , \bar { W _ { V } } \in \mathbb { R } ^ { d \times d _ { k } }$ are learnable projection matrices, and $Q , \bar { K } , V \in \mathbb { R } ^ { l \times d _ { k } }$

2. Computing the Attention Matrix: To model the relationships between all sequence positions, pairwise similarity scores between $Q$ and $K$ are calculated using a scaled dotproduct:

$$
A = \mathrm { S o f t m a x } ( \frac { Q K ^ { \mathrm { T } } } { \sqrt { d _ { k } } } ) ,\tag{16}
$$

where $A \in \mathbb { R } ^ { l \times l }$ represents the attention weights. Each entry in A reflects the importance of one sequence position to another, normalized using the softmax function.

3. Weighted Summation with the Value Matrix The attention matrix A is then multiplied with the Value matrix V to compute the final output.

The intermediate variable that grows with the square of the Path length is generated during the computation of the attention matrix, given that the sequence length in HARP is equal to the Path length.

## C.2 Pseudocode for adjusting dual variable

We demonstrate how to adjust the dual variable λ in Pseudocode 1. Our input also includes an additional term, $\lambda _ { e } ,$ as it helps the neural network determine the magnitude of $\Delta \lambda _ { e }$ based on the value of $\lambda _ { e } .$ , which is equivalent to selecting an appropriate step size in the gradient descent process. The details of Softmin Operation in Line 4 are as follows:

Softmin is a commonly used mathematical operation typically applied to tasks such as normalization or weight assignment in deep learning. The Softmin operation assigns larger weights to smaller input values and smaller weights to larger input values.

Formula: Given an input vector $x = [ x _ { 1 } , x _ { 2 } , \ldots , x _ { n } ]$ , the output of the Softmin operation is computed as:

$$
y _ { i } = \frac { e ^ { - x _ { i } } } { \sum _ { j = 1 } ^ { n } e ^ { - x _ { j } } } .\tag{17}
$$

Characteristics:

Pseudocode 1: Adjust dual variable λ   
Input: Path-to-Edge matrix $\overline { { \xi ^ { ( | \Phi | , | E | ) } } }$ , Capacity vector   
$C ^ { ( | E | , 1 ) } .$ , Path traffic demand $\dot { D } M ^ { ( | \Phi | , 1 ) }$ , Initial   
dual variable $\lambda ^ { ( | E | , 1 ) }$ , Number of adjustment   
iteration $L ,$ Number of source-destination Paris   
$| \Omega | ,$ Number of paths per pair $K .$   
Output: Adjusted dual variable $\bigwedge ^ { \bullet } ( | E | , 1 )$   
1 Let $\mathcal { N }$ be a neural network with input dimension 4 and   
output dimension 1.   
2 for i in $0 , 1 , \ldots , L$ do   
3 Sum lambda on path $\Lambda ^ { ( | \Phi | , 1 ) } = \xi ^ { ( | \Phi | , | E | ) } \times \lambda ^ { ( | E | , 1 ) } ;$   
$/ / \Lambda _ { \mathrm { r e s h a p e } } ^ { ( | \Omega | , K ) }$ is the reshaped form of   
$\Lambda ^ { ( | \Phi | , 1 ) }$ . The Softmin operation is   
applied along the last dimension.   
For a detailed explanation of the   
Softmin operation, please refer to   
Appendix C.2.   
4 TE configuration $\begin{array} { r } { \mathcal { R } _ { \mathrm { { r e s h a p e } } } ^ { ( | \Omega | , K ) } = \mathrm { { S o f t m i n } } ( \Lambda _ { \mathrm { { r e s h a p e } } } ^ { ( | \Omega | , K ) } ) ; } \end{array}$   
5 Flow on edge $\mathcal { Z } ^ { ( | E | , 1 ) } =$   
$\boldsymbol { \xi } ^ { \mathrm { T } } \times ( \mathrm { D M } ^ { ( | \Phi | , 1 ) } \odot \mathcal { R } ^ { ( | \Phi | , 1 ) } ) ;$   
6 MLU m = max $\left( \mathcal { Z } ^ { \left( | E | , 1 \right) } / C ^ { \left( | E | , 1 \right) } \right)$   
$/ / \ m _ { \mathrm { r e p e a t } }$ is the repetition of m for   
$| E |$ times. The Concatenate operation   
is performed along the last   
dimension.   
7 Neural Network Input $I ^ { ( | E | , 4 ) } =$   
Concatenate $( \varSigma ^ { ( | E | , 1 ) } , C ^ { ( | E | , 1 ) } , \lambda ^ { ( | E | , 1 ) } , m _ { \mathrm { r e p e a t } } ^ { ( | E | , 1 ) } ) ;$   
8 $\Delta \lambda ^ { ( | E | , 1 ) } = \mathcal { N } ( \boldsymbol { I } ^ { ( | E | , 4 ) } ) ;$   
9 $\hat { \lambda } ^ { ( | E | , 1 ) } = \hat { \lambda } ^ { ( | E | , 1 ) } + \Delta \hat { \lambda } ^ { ( | E | , 1 ) } ;$   
10 end   
11 return $\textstyle \lambda ^ { ( | E | , 1 ) }$

• Normalized output: Softmin operation ensures that the output is always greater than 0 and the sum of the outputs equals 1. This satisfies the constraints in Equation (7).

• Smaller input values correspond to larger output weights: Due to the negative exponent, Softmin maps smaller input values to larger weights. This aligns with the requirements of the objective function in Equation (7).

## C.3 Training on sub-traffic matrices (Optional)

While Geminet is already lightweight—requiring significantly less memory than prior schemes—we additionally introduce an optional strategy to reduce training overhead further. This strategy is not essential to the core design of Geminet but can be applied when memory constraints are particularly stringent.

In the evaluation section, results are reported without this strategy unless explicitly stated to highlight its effect.

![](images/d3ec33c99e3c4ab4be3f99e8b157aa1b8fb3b06de1de251d96963bdfd588da0a.jpg)  
Figure 9: Traffic matrix partitioning (S = 2).

How to partition the traffic matrix. Since we learn the update operator, which is independent of the structure of the traffic matrix, we can partition the traffic matrix into sub-traffic matrices to further reduce memory consumption. This involves splitting the source-destination (SD) pairs into multiple subsets and training on these sub-traffic matrices. More specifically, given a topology $G ( V , E )$ with |Ω| SD pairs, each with K paths, the Path-to-Edge matrix has dimensions $( K | \Omega | , | E | )$ , and the TE configuration has dimensions (K|Ω|,1). Then, while keeping the topology unchanged, we divide the traffic matrix into S sub-traffic matrices, each containing |Ω|/S SD pairs. Consequently, the dimensions of the Path-to-Edge matrix and TE configuration become (K|Ω|/S, |E|) and (K|Ω|/S, 1), respectively. Importantly, we partition only the traffic matrix and not the topology itself. Figure 9 illustrates an example of traffic matrix partitioning in a topology with 3 nodes and 6 source-destination pairs. As shown in the figure, the topology remains unchanged, while only the source-destination pairs are partitioned.

Benefits of partitioning. Partitioning reduces activation memory and memory consumption from sparse matrix multiplications. Since only a subset of the original traffic matrix is processed, fewer paths are included, leading to lower activation memory. Additionally, smaller sparse matrices require less memory for computation.

Why partitioning works. Equation (8) shows that updating $\lambda _ { e }$ depends on the difference between edge utilization and the MLU, not on the absolute edge load. As traffic partitioning only changes absolute loads, the update rule remains unaffected, implying that partitioning has a negligible impact on training the dual update operator. Evaluations in Appendix D.4 further confirm that both the distribution of MLP 2’s input and the trained neural network parameters remain highly similar before and after partitioning.

## C.4 Evaluation setup

Our evaluation setup is as follows: The experiments are conducted using Ubuntu 18.04, an Intel Xeon Silver 4110 CPU at 2.10 GHz, and 128 GiB RAM. The programming is carried (a) Number of unique capacity val- (b) Average capacity across snapues per link across snapshots of the shots of the last cluster. last cluster.

out using Python 3.8, and the deep learning framework em ployed is PyTorch, version 2.4.0. The default GPU used is the NVIDIA Tesla P100-PCIE with 16 GiB of VRAM, running CUDA version 11.8. However, due to the high GPU memory demands of TE schemes like HARP, some topologies cause ‘Out of Memory’ (OOM) errors when tested on the Tesla P100- PCIE. Additionally, as analyzed in §2.2, HARP is challenging to parallelize across multiple GPUs. Consequently, for these cases, we have to use the advanced A100-SXM4-80GiB GPU with 80 GiB. To ensure consistency, all time-related results obtained on the A100-SXM4-80GiB are normalized to align with the computation speed of the Tesla P100-PCIE, based on the proportional difference in processing speed between the two GPUs. We use the Tesla P100-PCIE as the primary GPU to showcase that even on a standard GPU, our approach remains both effective and practical.

## C.5 Hyperparameter Search

For DOTE, our hyperparameter search considers a learning rate of (1e-4, 1e-3), the number of hidden layers (2, 3, 4), and a hidden dimension of (128, 256). FIGRET shares the same architectural hyperparameters as DOTE, with an additional robustness-enhancing loss function, for which we set the weight to 0.1.

For TEAL, we explore a learning rate of (1e-5, 1e-4, 5e-4, 1e-3), FlowGNN layers (6, 8), and (5, 10) samples for reward estimation. In addition to hyperparameters, we find that normalizing the input traffic matrix and link capacities improves performance [9]. To achieve this, we experiment with multiple renormalization factors. Moreover, TEAL’s primary objective is to maximize the total feasible flow, meaning the total traffic that can be accommodated without exceeding link capacities. As a result, the split ratios for a given source-destination pair do not necessarily sum to 1, reflecting uncollected traffic. However, in MLU optimization, this constraint is required. To align TEAL with MLU optimization, we introduce a minor adjustment to its formulation.

For HARP, we search over a learning rate of (1e-4, 1e-3, 7e-3), the number of RAUs (3–10), GNN layers (1, 2, 4), and Transformer layers (1, 2).

For RedTE, we follow all hyperparameter settings specified in its source code [1], including random seed and reinforcement learning parameters such as epsilon step, explore decay, and others. For complete details, please refer to [1].

For SaTE, we follow the hyperparameter settings specified in its source code [2]. In addition, for AlloGNN (which processes the bipartite graph between path-edges and flow-paths), we experiment with hidden sizes (32, 64, 128) and with the number of attention heads (1, 2, 4).

For Geminet, we consider a learning rate of (1e-4, 7e-3), the number of iterative adjustments (3–10), and two MLP components: MLP1 in the Initial Dual Variable Generation Module with (2, 3, 4, 5) layers and MLP2 in the Adjustment

Module with (1, 2) layers.

## C.6 Details of DynGeant

In this section, we present the topological variations of Dyn-Geant. The topological variations across clusters and within clusters are depicted in Figure 10 and Figure 11, respectively.

![](images/fbcbd475d782ecfdb92e4520b2ffbf999b89032dba4ad3938a6e121d6b5668eb.jpg)  
(a) Variation in the number of nodes/edges per snapshot (normal ized to the maximum number of nodes across snapshots).

![](images/91561e0fb45738f69045b11b6bb5165505d9758204809221b90ef2ccd60c0ab2.jpg)  
(b) Changes in Paths across Clusters: Analysis of path additions and removals in clusters at every 5- Cluster interval.

Figure 10: Topology variations across clusters in the Dyn-Geant.  
![](images/4f292e2a52a5591fa98c709576087ed3ae21e865d9c3e0e35697576d088267b0.jpg)

![](images/9ec4c789f2a65b14b7ba6be19d47a7a32b6efd384aac519d0d9f7c48f9370ee4.jpg)  
Figure 11: Topology variations across snapshots within the last cluster in the DynGeant.

## C.7 Details of memory overhead in RedTE

We report the memory usage of all TE schemes except RedTE in Table 1. In our experiments, RedTE’s memory usage exceeds 80 GiB on all topologies except GEANT. To illustrate the root cause, we analyze RedTE’s model memory usage theoretically based on its open-source implementation [1]. In RedTE, the critic network takes two high-dimensional inputs: (i) the splitting ratios for all source–destination pairs and (ii) the aggregated local environment features of all nodes. On the KDL topology with 4 paths per source–destination pair, the input dimensionalities are 2,271,048 and 569,552, respectively. According to the open-source implementation, each critic contains 219 million parameters. Using float32, a single critic requires $2 1 9 \times 1 0 ^ { 6 } \times 4 \approx 0 . 8 8$ GiB to store parameters alone. RedTE maintains a critic for each agent during training, so storing all critic models requires approximately 613 GiB of memory (even before accounting for optimizer states, gradients, and activation buffers), highlighting RedTE’s poor scalability to large topologies.

## D Additional Results

## D.1 Ablation Study

We conduct ablation studies to examine the effectiveness of §4.1 and §4.2. Specifically, we compare the Path-based update operator and the Edge-based update operator in terms of memory consumption and TE performance, with the results presented in Figure 12 and Table 4. The observations are as follows: (i) both operators achieve the same TE performance; (ii) regardless of which operator is used for iteration, the memory consumption remains consistently lower than that of previous approaches, with the edge-based update operator consuming less memory.

![](images/791e4da44100b96891580179fd00f14bcb7b13e97e3a59aed952f6e0328276fa.jpg)  
Figure 12: Comparison of memory usage between Path-based operator and Edge-based operator.

<table><tr><td>Topology name</td><td>WEB PoD</td><td>GEANT</td><td>Cogentco</td><td>WEB ToR</td><td>Kdl</td></tr><tr><td>Performance Ratio</td><td>0.99</td><td>1</td><td>1</td><td>0.99</td><td>1</td></tr></table>

Table 4: Path-based operator performance, where the ratio is its MLU divided by the Edge-based operator’s.

## D.2 Additional performance results

This section presents additional performance results evaluated on the one-cluster topologies. This includes results on the PoD-level Meta WEB topology (Figure 13) and on the KDL topology (Figure 14). In Figure 14, considering the low throughput of HARP and TEAL on KDL, which results in long training times, our results only include Geminet and DOTE. However, this does not affect our conclusion: on the original tunnels, Geminet performs on par with any ML-based TE scheme and can handle tunnel shuffle.

## D.3 Training on sub traffic matrix

Memory usage. Figure 17 reports GPU memory consumption during training. As the number of partitions increases, peak memory usage decreases substantially. For example, on the KDL dataset, using two partitions reduces memory consumption to 49.8% of the non-partitioned baseline, while four partitions further reduce it to 24.4%.

Performance of training on one group. Figure 18 shows the performance of this. Even when training with a single partitioned group, Geminet maintains robust performance with only marginal degradation: 0.7%, 0.1%, and 0.09% drops on ToR WEB for $S = 2 , 4 , 8$ , respectively; and 0.4%, 0.7%, and 0.05% drops on KDL.

Performance of training on all groups. Figure 19 summarizes the performance results when training with all partitioned groups. From the results, it can be observed that training with all partitioned groups performs as well as the nonpartitioned baseline. On the WEB ToR topology, the performance drops compared to the non-partitioned baseline for $S = 2 , S = 4 ,$ and S = 8 are −0.7%, −0.1%, and −0.8%, respectively. For the KDL topology, the corresponding values are 0.1%, 0.1%, and −0.1%. Negative values indicate an improvement rather than a drop in performance.

Regarding why the performance improves, our initial investigation suggests that when the data is partitioned into s groups, it adds s − 1 additional groups of training data compared to the non-partitioned scenario. As discussed in Appendix C.3, the edge relative load (edge utilization / Max Link Utilization) is more critical for adjustments. The additional s − 1 groups of training data may expose the neural network to more diverse edge relative load scenarios, thereby enhancing the model’s ability to make adjustments.

## D.4 Interpreting of training on sub-tms

In this section, we visualize the distribution of the input values and the parameters of the neural network models. Figure 15 shows the distribution of relative link utilization (edge utilization divided by MLU) before and after partitioning. It can be observed that partitioning has little impact on the distribution of relative link utilization. As analyzed in §C.3, Geminet relies on relative link utilization rather than absolute edge loads for training. Since partitioning does not alter the relative utilization distribution, it does not affect the final training performance.

To further validate this, we visualize the trained neural network parameters. Figure 16 compares the model of the nonpartitioned baseline with the model trained on one group after partitioning into 8 groups for the KDL topology. The neural networks consist of three layers: an input layer, a hidden layer, and an output layer. The weight matrices of these three layers are visualized. From the results, it can be observed that the parameters of the trained neural networks are relatively similar. The cosine similarity is 97%.

![](images/324d60df8378ff87d100a31a929d7f1d61ff7e22ad874b309876ac770c995764.jpg)

![](images/731098e926ba15c9fcf10cc82f88d5c3dcdb101fce04fe8721d7ef344a86863b.jpg)  
Figure 13: Comparing ML-based TE schemes for PoD-level Meta WEB.

Figure 14: Comparing ML-based TE schemes for KDL topology.  
![](images/24ea0552ebc495493e4404d09071108180c9a50a9c50803c89989a987d40eb55.jpg)  
Figure 15: The distribution of edge utilization divided by MLU.

![](images/27cd4a7109ff39346e78d880d093054ae9e7b8780817ad946b00395510257e51.jpg)

![](images/f0f517c0d2e64afb144d61086a21286e936e98d91467f096a5f16b80f01fb965.jpg)  
(d) S = 8: (e) S = 8: Hidden layer. (f) S = 8: Input Output layer. layer

Figure 16: Comparison of the neural network parameters between the non-partitioned baseline S = 1 and the model trained with partitioning into 8 groups S = 8 (using only one group for training) on KDL. For better visualization, the input layer weigh matrix has been transposed. The trained neural network exhibits highly similar parameters.  
![](images/eaabc7c5f041a74c9e03045282f3341ecc468c2c49c3c492d7c0a52f101b44f3.jpg)  
Figure 17: GPU memory usage (GiB) with partitions (S).

![](images/708ff87914afab14b4aafbd4919efa3f7a63f3fc0cc6956827d27683555225d3.jpg)  
Figure 18: Changes in average normalized MLU with the number of partitions (S) when training with just one of the partitioned groups.

## D.5 Additional Traffic Uncertainty Results

We present additional results on handling traffic uncertainty in the WAN topology GEANT. Figure 20 compares different schemes under traffic uncertainty on GEANT, where CC denotes scenarios with changing edge capacity.

![](images/e7e2d08cb4790a3fe7241999fd0d2171203462a605590379baf743da1fb5eaee.jpg)  
Figure 19: Changes in average normalized MLU with the number of partitions (S) when training with all groups.

## D.6 Fewer parameters, less training data

In this section, we compare Geminet, a TE scheme with fewer parameters, to DOTE, which has significantly more parameters, under reduced training data conditions to highlight the advantage of models with fewer parameters requiring less data to train effectively. The results, summarized in Figure 22, illustrate the relationship between model quality and training data quantity for Geminet and DOTE. Geminet requires less training data than DOTE due to its smaller number of parameters—only 20% of the data is sufficient.

## D.7 Additional link failure results

In this section, we present the results from evaluating link failures on PoD-level Meta WEB and ToR-level Meta WEB, as shown in Figure 23 and Figure 24. From the results, it can be observed that Geminet performs on par with HARP across WAN topologies, data center PoD-level, and ToR-level topologies. Additionally, Geminet and HARP consistently outperform DOTE in addressing link failures.

![](images/319374c9b26a981366de3a9ca07d805f153b23846cd875ce14789d9865ddfb54.jpg)  
Figure 20: Comparison of schemes on GEANT under traffic uncertainty, where CC represents changing edge capacity.

![](images/9a575092b2b424ee382cc7f1345f5f31dbf550c3bc41a387b3bfcef9abf7117b.jpg)  
Figure 21: Comparison of computation times across different topology sizes.

![](images/a713f5e73f28f8dfe44d89c6026f0f08326c8d1f76b43ebe74dc30a31c57ec27.jpg)  
Figure 22: Relationship between model quality and data quantity on GEANT.

![](images/917644749d7e151e8834851d65b2ae96aa6a625e45586fc62146c3245ee70dc1.jpg)  
Figure 23: Coping with different numbers of random link failures on PoD-level Meta WEB.

![](images/3dcdf8d948f2211bc9b40e09d083a170a668ebe5bc2a45550b00a4760ab69ae7.jpg)  
Figure 24: Coping with different numbers of random link failures on ToR-level Meta WEB.

<table><tr><td>Topology</td><td>8</td><td>22</td><td>197</td><td>324</td><td>754</td><td>1739</td></tr><tr><td>Memory</td><td>8.9e-3</td><td>9.1e-3</td><td>1.6e-1</td><td>9.8e-2</td><td>4.3</td><td>4</td></tr></table>

Table 5: Peak inference memory (GB).

## D.8 Inference Memory Footprint

Table 5 summarizes Geminet’s peak GPU memory footprint during inference.

## D.9 Cross-topology generalization results

To complement §5.7, we report an additional transfer setting where the source and target topologies are swapped. Specifically, we train Geminet and HARP on Cogentco and directly test the trained models on PoD WEB and GEANT without any fine-tuning. The results are summarized in Figure 25.

![](images/12d63982743c0a2adb01470a63a4bd1e06509f070156b0ed64610466958f03aa.jpg)  
Figure 25: Cross-topology generalization results with models trained on Cogentco and tested on different topologies.

## D.10 Controlled Input Sweep of MLP 2

![](images/8078d39b996ce395249451f214dfcad4e0d35564dd4e3948e9ea6d277a1c9d6b.jpg)  
(a) Meta WEB PoD-level.

![](images/bb13426dcbaa2901874fd074e2a6d5c10e79c3e322e05d0d88d1e2eaf5fbb2c0.jpg)  
(b) GEANT.

Figure 26: Visualization of the update process.  
![](images/2b22b2f24ea165cde5868b1beffe9a2ef54bd99b8a7f9712391d0c253a0ba8d8.jpg)  
(a) Meta WEB PoD-level.

![](images/bb5a73fbd1c6b29613ea44e8ef7b85ca2bd6535c30c541ead7c10c64dd91c331.jpg)  
(b) GEANT.

Figure 27: Controlled input sweep of MLP 2 with fixed capacity. We jointly vary LU/MLU and λ (ranges calibrated from real inference trajectories) and visualize the update behavior.