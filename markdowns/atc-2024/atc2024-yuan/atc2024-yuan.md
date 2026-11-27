![](images/fb3db6d9c5007f49c867632f7cc8bd7c83083b34932c1a6a6a63f808929a2128.jpg)

# Accelerating the Training of Large Language Models using Efficient Activation Rematerialization and Optimal Hybrid Parallelism

Tailing Yuan, Yuliang Liu, Xucheng Ye, Shenglong Zhang, Jianchao Tan, Bin Chen, Chengru Song, and Di Zhang, Kuaishou Technology https://www.usenix.org/conference/atc24/presentation/yuan

This paper is included in the Proceedings of the 2024 USENIX Annual Technical Conference. July 10–12, 2024 • Santa Clara, CA, USA 978-1-939133-41-0

Open access to the Proceedings of the 2024 USENIX Annual Technical Conference is sponsored by

![](images/5861b87bc17ac716bcf12a1baed0eba60ed051fe9bda9d417c14ceaa97a93a79.jpg)

King Abdullah University of Science and Technology

# Accelerating the Training of Large Language Models using Efficient Activation Rematerialization and Optimal Hybrid Parallelism

Tailing Yuan, Yuliang Liu<sup>∗</sup>, Xucheng Ye, Shenglong Zhang, Jianchao Tan, Bin Chen, Chengru Song, and Di Zhang

Kuaishou Technology, Beijing, China

## Abstract

Recent advancements in training large-scale models have centered on optimizing activation strategies and exploring various parallel training options. One research avenue focuses on enhancing activation-related operations, such as offloading and recomputing. However, there is room for further refinement in these strategies to improve the balance between computation and memory utilization. Another line of work explores different training parallelisms, which often require extensive parameter tuning and achieve suboptimal combinations of parallel options.

To tackle these challenges, this paper introduces a novel method for losslessly accelerating the training of large language models. Specifically, two efficient activation rematerialization strategies are proposed: Pipeline-Parallel-Aware Offloading, which maximizes the utilization of host memory for storing activations, and Compute-Memory Balanced Checkpointing, which seeks a practical equilibrium between activation memory and computational efficiency. Additionally, the paper presents an extremely efficient searching method for optimizing parameters for hybrid parallelism, considering both offloading and checkpointing to achieve optimal performance. The efficacy of the proposed method is demonstrated through extensive experiments on public benchmarks with diverse model sizes and context window sizes. For example, the method significantly increases Model FLOPs Utilization (MFU) from 32.3% to 42.7% for a 175B Llama-like model with a context window size of 32,768 on 256 NVIDIA H800.

## 1 Introduction

Large language models (LLMs) [3, 5, 27, 28] have emerged as powerful tools capable of transforming various domains, including natural language processing, machine translation, and conversational AI applications. These models, however, require extensive computational resources and memory, particularly during training, necessitating the development of strategies to accelerate the training process. Existing work has focused on optimizing various activation strategies and exploring different parallel training options.

![](images/58e1cdd134205c66e54aa3014a244eba12139f68dfe021c133d64ffcab9dd65f.jpg)  
Figure 1: Overview of our system. Hybrid parallel variables t, c, p, d stand for tensor, context, parallel, and data parallelism sizes. Variables under model-related and cluster-related primitive information are defined in Table 7. Model primitives can be measured with a single layer and cluster primitives can be obtained with only a few nodes. The configuration generated from our system gives optimal performance in real large distributed training runtime.

In the realm of checkpointing, methods such as [4, 13] have been designed to save memory by swapping computing resources, thus minimizing memory usage on a single GPU. However, these methods are either limited to networks with residual connections due to the linearization assumption or suffer from high search complexity and sensitivity to parallel configurations, resulting in high search overhead and difficulty in direct application to large models.

Current approaches to hybrid parallelism tuning for large models can be categorized into two main strategies. One strategy [12, 32, 36] employs mathematical modeling and optimization techniques, such as dynamic programming or integer linear programming, to identify the optimal parallel configuration. This method assumes a direct proportionality between computational costs and the amount of computation or communication, which may not always be accurate. The other strategy [8] involves a brute-force enumeration of parallelism parameters. While this approach circumvents the complexities of modeling, it is resource-intensive due to the extensive experimentation needed to evaluate numerous parameter combinations.

To address these challenges, this paper introduces a novel approach to losslessly accelerate the training of large language models by optimizing activation strategies and exploring optimal hybrid parallel training, as shown in Figure 1. Specifically, we propose two efficient activation rematerialization strategies: Pipeline-Parallel-Aware Offloading, which maximizes the utilization of host memory for storing activations, and Compute-Memory Balanced Checkpointing, which seeks a practical equilibrium between activation memory and computational efficiency.

Our Pipeline-Parallel-Aware Offloading algorithm addresses the challenge of efficiently managing the organization of activations. It operates on the principle that the host-todevice bandwidth may be a limiting factor in offloading, and thus, it carefully schedules offloading and reloading of activations to minimize performance overhead. It follows a scheduling granularity of “pipeline stages”, ensuring that the time to finish both offloading and computing is determined by the slower process, allowing for efficient overlap.

The Compute-Memory Balanced Checkpointing algorithm tackles the challenge of balancing memory cost and computational efficiency. It identifies the minimum computational expenditure required to reconstruct each activation tensor while adhering to a specified memory budget. This method focuses on the size of stored activation, as it is more significant than temporary memory generated by at most a few layers. By enumerating the set of stored activations, we derive the Pareto frontier of memory cost and computation cost, from which we select a compute-memory balanced solution.

To optimize the vast search space of parallelism parameters, we propose an efficient method that involves measuring cluster-related primitive information and the model-related primitive information, such as the forward and backward time of each transformer layer, the time of pipeline parallel peer-topeer communication, the bandwidth of optimizer communication, and so on. These measurements are then used to build a performance model that accurately predicts the time of each iteration, allowing us to exhaustively search for the optimal combination of parameters that minimize the time of each iteration while satisfying memory constraints.

The contribution is highlighted as follows:

1. Pipeline-Parallel-Aware Offloading is proposed to sched ule offloading and reloading of activations, following the pipeline parallel schema, fully utilizing host memory to store activations with negligible overhead.

2. Compute-Memory Balanced Checkpointing is proposed to balance memory cost and computation cost to achieve the Pareto optimality.

3. We propose an efficient searching method to find the optimal hybrid parallelism parameters using the performance model measured from cluster-related primitive information and model-related primitive information.

4. Extensive experiments demonstrate the superiority of the proposed method. Remarkably, our method significantly increases Model FLOPs Utilization (MFU) from 32.3% to 42.7% for a 175B Llama-like model with a context window size of 32,768 on 256 NVIDIA H800 GPUs.

## 2 Related Work

## 2.1 Checkpointing

Activating checkpoints [4, 13] is a strategy designed to save memory by swapping computing resources, thus minimizing memory usage on a single GPU. When applied to a sequence of layers, this method retains only the input of the first layer for backpropagation. During the backward pass, intermediate outputs are recomputed as needed for gradient calculations. This approach significantly reduces the memory consumption associated with intermediate activations, freeing up memory to support larger models. Tools such as Rotor [1], Pofo [2], Checkmate [11], and POET [20] have been developed to automate the decision-making process of applying activation checkpoints in training pipelines, optimizing strategies to achieve the best runtime performance within a memory budget. Activation checkpointing does not involve tensor sharding, which is compatible with other parallelization methods.

## 2.2 Hybrid Parallelism

Data parallelism Data parallelism [34] is widely adopted for distributed learning. Each GPU processes its assigned dataset partition, and gradient synchronization occurs during the backward pass. Frameworks such as PyTorch Distributed-DataParallel [16] and Horovod [25] facilitate the incorporation of data parallel training into existing codebases with minimal code changes. A critical limitation of data parallelism is the redundancy in memory usage, as each GPU retains a full copy of the model weights. To address this issue, Deep-Speed introduces a series research work on zero-redundancy optimizer [21, 22, 24, 30] that partitions the optimizer state, gradients, and model parameters during data-parallel training.

Tensor parallelism and context parallelism Tensor parallelism involves the partitioning of parameters and inputs within an operator, which is a technique used to distribute the computational load across multiple devices. In the context of the Transformer [29], Megatron-LM [26] takes advantage of the structure of transformer networks to remove a synchronization point. Additionally, there are some researches [14,17] that focus on partitioning along the sequence dimension, which makes activations further split along the context window. Sequence parallelism [14] distributes all activations along tensor parallel groups, while tensor parallelism only distributes part of activations. Research [17] distributes activations to a new kind of parallel groups that are orthogonal to tensor parallel groups, and this technique is named “context parallelism” in Megatron-LM.

Pipeline parallelism Pipeline parallelism partitions a model by its layers, distributing different layers across various devices for concurrent execution. This approach can introduce “bubbles” due to load imbalance and idle periods. To address the issue of bubbles in pipeline parallelism, numerous studies [9,15,18,35] have explored solutions from the perspective of asynchronous updates. However, this approach can lead to issues with model performance. In this work, we employ an interleaved schedule [19], which offers improvements over the basic schedule [7,10,18] approach in terms of both bubble size and memory consumption.

Hybrid parallelism tuning The current landscape of distributed parameter search for large models can be broadly categorized into two main approaches. One approach [12,32,36] involves modeling static compute graph and then employing some search algorithms, such as dynamic programming or integer linear programming, to identify the optimal solution. The other approach [8] involves enumerating distributed parameters and selecting the best solution based on empirical performance comparisons. However, the first approach has its limitations. It assumes that computational or communication costs are directly proportional to the amount of computation or communication, which may not always hold true. More critically, it struggles to accurately model the impact of hardware-specific computations that are overlapped by communication [23]. The second approach, which relies on exhaustive enumeration and empirical measurements, circumvents the modeling difficulties encountered by the first approach. However, this method can be time-consuming and costly due to the need to experiment with a large number of possible parameter combinations.

![](images/e225649fcd111e37e9a6ea8eeb47e7746771a6471bc4ad1d6b0a9220f22e42f1.jpg)  
Figure 2: Structure of Llama series of models.

Table 1: Notation table.
<table><tr><td colspan="2">Notations of model</td><td colspan="2">Notations of hybrid parallelism</td></tr><tr><td>L h</td><td># transformer layers hidden dimension size</td><td>t C</td><td>tensor parallel size</td></tr><tr><td>H</td><td>intermediate size</td><td>p</td><td>context parallel size pipeline parallel size</td></tr><tr><td>a</td><td># attention heads</td><td>d</td><td>data parallel size</td></tr><tr><td>g</td><td># query groups</td><td>ν</td><td># pipeline stages per GPU</td></tr><tr><td>V</td><td>vocabulary size</td><td>l</td><td></td></tr><tr><td>B</td><td>global batch size</td><td>b</td><td># layers per stage</td></tr><tr><td></td><td></td><td></td><td>micro-batch size</td></tr><tr><td>S</td><td>sequence length</td><td></td><td></td></tr></table>

## 3 Preliminaries

Model definition A large language model usually consists of an embedding layer, L transformer layers, and a head layer. Figure 2 gives the structure of the Llama series of models. The dimension of hidden state of transformer layer is denoted h. The dimension of outputs of activation functions in feedforward networks is named “intermediate size” and denoted H. See Table 1 for more notations that define the model.

Hybrid parallel groups During the hybrid parallel training, GPUs in a cluster are partitioned into a Cartesian product of tensor-parallel group, context-parallel group, pipeline-parallel group, and data-parallel group, of which the group sizes are denoted t, c, p, and d respectively, thus #GPUs = tcpd.

Memory footprint Memory consumption on each device can be categorized into the following four parts. Terms in the polynomials that are two or more orders of magnitude smaller than the others are omitted.

1) Model weights and gradients. The weight of each transformer layer is denoted to

$$
P = \left( 2 + \frac { 2 g } { a } + \frac { 3 H } { h } \right) h ^ { 2 }\tag{1}
$$

In hybrid parallelism, L transformer layers are split by interleaved pipeline parallelism. Each device holds v stages and each stage includes l transformer layers, thus $L = p \nu l .$ Then weights and gradients are distributed to t devices along tensor-parallel group. The size on each device is

$$
M _ { m } = \frac { 6 } { t } \left( \nu l P + V h \cdot \mathbb { 1 } _ { r _ { \mathrm { p p } } \in \{ 0 , p - 1 \} } \right)\tag{2}
$$

where 1 is known as indicator function and $r _ { \mathrm { p p } }$ is defined as pipeline parallel rank. The coefficient $6 = 2 \overset { \cdot } { + } 4$ consists of

BF16 weights and FP32 gradients. Change the coefficient if other data precision formats are specified.

2) Optimizer states and main weights. Optimizer is further distributed in data-parallel groups, whose size on each device is

$$
M _ { o } = \frac { 1 2 } { t c d } \left( \nu l P + V h \cdot \mathbb { 1 } _ { r _ { \mathrm { p p } } \in \{ 0 , p - 1 \} } \right)\tag{3}
$$

where the coefficient $1 2 = 4 + 4 + 4$ is the sum of FP32 main weights and two FP32 Adam states.

3) Maximum living activation size. Activation is distributed in both tensor-parallel groups and context-parallel groups. In this paper, sequence-parallelism is always enabled whenever t $\geq 2$ to ensure activations are fully distributed along tensor-parallel groups; FlashAttention [6] is adopted to reduce the memory overhead of the attention. For convenience, we use the term “activation block” to refer to all activations stored by one pipeline stage (which contains l transformer layers) for one micro-batch. The size of the activation block is

$$
M _ { b } = \frac { 1 } { t c } \left( 1 2 + \frac { 4 g } { a } + \frac { 8 H } { h } \right) l b s h\tag{4}
$$

In interleaved pipeline-parallelism, the number of forward steps before the first backward step is $( \nu p + p - 2 r _ { \mathrm { p p } } - 1 )$ Thus the maximum living activation size on each device is

$$
M _ { a } = ( \nu p + p - 2 r _ { \mathrm { p p } } - 1 ) M _ { b }\tag{5}
$$

4) Other buffers and overheads. The size of this part is implementation-dependent, including CUDA context overhead, memory management fragments, NCCL buffers, cuBLAS workspaces, and temporary variables. If the buffer size is not enough during training, an out-of-memory (OOM) error occurs, or the program may run under borderline conditions (e.g., frequent garbage collection, and frequent device synchronization).

## 4 Motivation

## 4.1 Activation Bottleneck

During the training of large language models, the GPU memory is faced with significant challenges, particularly in training models with a long context window. For example, training Llama-175B with a 32k context window takes at least $M _ { a } = 1 7 1 . 5 \mathrm { G B }$ activation memory on the first rank, regardless of the hybrid parallel parameters employed (assuming $t c \leq 8 )$ . The configurations of the models used for the experiments are presented in Table 2.

There are two straightforward methods to address the GPU memory issue, but they come with considerable side effects. The first approach to solve this problem is full checkpointing, but it leads to 1/3 additional computation cost. Another way to solve this problem is increasing the tensor parallelism or context parallelism sizes, but it incurs substantial communication overhead and a reduction in computational intensity.

To illustrate this issue, we present the estimated memory requirements and computation times for various parallelism configurations in Table 3. Due to practical limitations in GPU memory capacity for training models with the specified hybrid parallel parameters, we initially measured the forward and backward pass times for a single transformer layer. Subsequently, we approximate the time per iteration based on Equation (1) of [19]:

$$
T _ { \mathrm { r o u g h } } = ( m \nu + p - 1 ) l ( T _ { \mathrm { F } } + T _ { \mathrm { B } } )\tag{6}
$$

where $m = B / ( b d )$ is the number of micro-batches for each data-parallel group, $T _ { \mathrm { F } } + T _ { \mathrm { B } }$ is the forward and backward time of one transformer layer.

Table 2: The configurations of the models in experiments.
<table><tr><td>Model</td><td>L</td><td>h</td><td>H</td><td>a</td><td>g</td><td>V</td></tr><tr><td>Llama-175B</td><td>96</td><td>12288</td><td>32768</td><td>96</td><td>96</td><td>32005</td></tr><tr><td>Llama-65B</td><td>80</td><td>8192</td><td>22016</td><td>64</td><td>64</td><td>32005</td></tr><tr><td>Llama2-70B</td><td>80</td><td>8192</td><td>28672</td><td>64</td><td>8</td><td>32005</td></tr></table>

Table 3: Roughly estimated computation times and memory requirements for different hybrid parallel parameters. B = 256, $b = 1 , l = 2 , \# \mathrm { G P U s } = 2 5 6 .$
<table><tr><td>Model</td><td>S</td><td>t</td><td>C</td><td> $p$ </td><td> $T _ { \mathrm { r o u g h } }$  (s)</td><td> $M _ { m } + M _ { o }$  (MB)</td><td> $M _ { a }$  (MB)</td><td>Can run?</td></tr><tr><td>175B</td><td>4k</td><td>8</td><td>1</td><td>8</td><td>10.20</td><td>23,750</td><td>24,640</td><td>√</td></tr><tr><td>175B</td><td>4k</td><td>4</td><td>1</td><td>8</td><td>8.91</td><td>39,583</td><td>49,280</td><td>OOM</td></tr><tr><td>65B</td><td>4k</td><td>2</td><td>2</td><td>8</td><td>3.70</td><td>26,899</td><td>28,200</td><td>√</td></tr><tr><td>65B</td><td>4k</td><td>2</td><td>1</td><td>8</td><td>3.47</td><td>26,899</td><td>56,400</td><td>OOM</td></tr><tr><td>70B</td><td>16k</td><td>4</td><td>4</td><td>4</td><td>19.51</td><td>27,962</td><td>27,864</td><td>V</td></tr><tr><td>70B</td><td>16k</td><td>4</td><td>2</td><td>4</td><td>18.13</td><td>27,962</td><td>55,728</td><td>OOM</td></tr></table>

## 4.2 Challenge of Hybrid Parallel Tuning

Problem 1 (Basic problem). Given the model, sequence length s, global batch size B, and the number of nodes, searching a group of hybrid parallel parameters $( t , c , p , l , \mathrm { c k p t } )$ to minimize the time of each iteration T.

Problem 2 (Throughput-maximization problem). Given the model, sequence length s, the range of satisfying global batch size $B \in \left[ B _ { \mathrm { m i n } } , B _ { \mathrm { m a x } } \right]$ , and a maximum number of nodes, searching a group of hybrid parallel parameters $( t , c , p , l , \mathrm { c k p t } )$ to maximize throughput Bs/T.

Here is some prior knowledge about reducing the searching space of performance tuning. The micro-batch size can be fixed to b = 1 to reduce parallel size thus achieving higher performance [8]. Cross-node tensor parallelism should be avoided because the communication size of tensor parallelism is $2 0 l b s h / c$ for each pipeline stage on each device, which is 5lt times larger than the communication size of pipeline parallelism. Similarly, for models that do not employ grouped query attention (GQA), inter-node context parallelism should also be avoided, as it entails a $1 2 l b s h / t$ communication size for each pipeline stage on each device. Our parameter tuning method can work well without the above constraints; however, these conditions were determined in the early stages of our research.

Even with the aforementioned prior knowledge to help shrink the search space, it is still very large, as shown in Ta ble 4. Exhaustive searching for Problem 2 by enumerating combinations of (B,#nodes) will repeatedly invoke the pro cedure of Problem 1.

Table 4: Searching space of Problem 1.
<table><tr><td>#GPUs</td><td colspan="2">Llama-175B  $\# ( t , c , p , l )$ </td><td colspan="2">Llama-65B Llama2-70B</td></tr><tr><td></td><td>#(t,c)</td><td> $\# ( t , c )$   $\# ( t , c , p , l )$ </td><td> $\# ( t , c )$ </td><td> $\# ( t , c , p , l )$ </td></tr><tr><td>64</td><td>10</td><td>141 10 86</td><td>14</td><td>106</td></tr><tr><td>192</td><td>10 287</td><td>10 86</td><td>14</td><td>106</td></tr><tr><td>240</td><td>10</td><td>175 10</td><td>125 14</td><td>141</td></tr><tr><td>256</td><td>10</td><td>160 10</td><td>90 22</td><td>178</td></tr><tr><td>1024</td><td>10</td><td>160 10</td><td>90 30</td><td>250</td></tr><tr><td>7680</td><td>10</td><td>310 10</td><td>190</td><td>34 514</td></tr></table>

## 5 Method

This section begins with an exposition of two methods for rematerializing activations. Subsequently, it presents an approach capable of identifying optimal hybrid parallel parameters, which are designed to simultaneously take the rematerialization of activations into account.

## 5.1 Pipeline-Parallelism-Aware Offloading

As shown in Figure 3, we take advantage of the flow of interleaved pipeline parallelism [19] according to two principles to design our offloading scheme: 1) Offloading starts as soon as possible after the end of each pipeline stage forward. 2) Reloading starts at the beginning of the previous pipeline stage backward.

## 5.1.1 Implementation

Scheduling granularity The granularity of scheduling of floading and reloading is “pipeline stages”. In large language models, all pipeline stages have the same computation time and activation size (also the same transmission time). Thus the time to finish both offloading and computing is decided by the slower one between computation time and transmission time, and the faster one can be completely overlapped.

Event serialization The timing to serialize offloading events is worth considering because GPU memory allocations that are under-transferring cannot be reused. We use cudaStreamWaitEvent to make each offloading wait for the previous offloading finishes. This ensures the activation of at most one pipeline stage is under offloading.

Ping-pong reloading Two buffers are used in reloading: one is used as the target of reloading, and the other is used by the current backward step. At the next backward step, the roles of two buffers are swapped. Activation tensors are in-place constructed from the previous reloaded buffer.

Bandwidth utilization enhancing To achieve the highest bandwidth between GPU and host, we bind the Non-Uniform Memory Access (NUMA) node for each process and use page-locked memory for CPU buffers.

## 5.1.2 Memory Size

Additionally, the offload ratio α $( 0 \leq \mathsf { \pmb { \alpha } } \leq 1 )$ is used to control how much activation is offloaded to host memory.

With the offloading schema, on the first pipeline parallel rank, the maximum number of offloaded activation blocks is $( \nu p + p - 3 )$ , one activation block is under offloading, one activation block is generated by the current forward step, and two buffers are used by reloading. Peak GPU memory usage is

$$
M _ { \mathrm { g p u } } = M _ { m } + M _ { o } + ( ( \nu p + p - 3 ) ( 1 - \alpha ) + 2 + 2 \alpha ) M _ { b }\tag{7}
$$

On the host side, there are at most $( \nu p + p - 3 )$ activation blocks that are offloaded (including one activation block is under reloading), and one activation block is under offloading. Peak host memory usage is

$$
M _ { \mathrm { h o s t } } = ( \nu p + p - 2 ) \alpha M _ { b }\tag{8}
$$

We select offload ratio α as less as possible for two reasons: Memory copy between host and device may slow down computation due to the competition for resources; offloading may be not completely overlapped by computation. First solve α using Equation 7 with maximum available GPU memory size. Then compute $M _ { \mathrm { h o s t } }$ and check whether it is out of host memory.

## 5.1.3 Overlap

As long as the offload ratio α increases, offloading may be not completely overlapped by computation. The pipeline schedule consists of 3 phases: warm-up phase that contains only forward, steady phase that contains pairs of forward and back ward, and cooldown phase that contains only backward. Nonoverlapped offloading/reloading will first occur in the warmup phase. The reason is forward is about 2× faster than backward, thus steady phase has 3× time to do offload and reload, and the cooldown phase has 2× time to do reload.

There are vp − 1 steps in the critical path of the warm-up phase. The first forward step overlaps nothing, and the second to the p-th steps overlaps $T _ { \mathrm { e m b F } } + l T _ { \mathrm { F } }$ , where $T _ { \mathrm { e m b F } }$ is forward time of the embedding layer. Other $\nu p - p - 1$ steps overlaps $l T _ { \mathrm { F } }$ . The overhead at the warm-up phase is

![](images/c08df501fa1de77fcdbaa8c56ebd6f36aaf7218ee7ae776443036358987fccac.jpg)  
Figure 3: Schedule of pipeline-parallelism-aware offloadding and reloading. The pipeline parallel size is 4, each device has 2 virtual pipeline stages. Dark blocks are corresponding to the first virtual pipeline stage, light blocks are corresponding to the second virtual pipeline stage.

$$
\begin{array}{c} \underbrace { \left( p - 1 \right) \operatorname* { m a x } ( 0 , \alpha M _ { b } / \mathrm { B W } _ { \mathrm { D t o H } } - T _ { \mathrm { e m b F } } - l T _ { \mathrm { F } } ) } _ { \mathrm { o v e r l a p p e d ~ b y ~ 2 n d ~ t o ~ } p \cdot \mathrm { t h ~ f o r w a r d s } } +  \\ { \underbrace { \left( \nu p - p - 1 \right) \operatorname* { m a x } ( 0 , \alpha M _ { b } / \mathrm { B W } _ { \mathrm { D t o H } } - l T _ { \mathrm { F } } ) } _ { \mathrm { o v e r l a p e d ~ b y ~ n e x t ~ f o r w a r d s } } } \end{array}\tag{9}
$$

where $\mathrm { B W } _ { \mathrm { D t o H } }$ is the device to host memory copy bandwidth when all GPUs do the same memory copy in parallel. The overhead at the steady phase and cooldown phase can be calculated similarly, see Appendix B.3 for equations.

In summary, although we can make use of host memory, there is some overhead if offload too many activations. The activation size will be reduced in the next section.

## 5.2 Compute-Memory Balanced Checkpointing

In this section, we initially determine the minimum computational expenditure for each enumerated memory budget. We then deploy a checkpointing strategy that balances computational requirements and memory constraints, functioning on the Pareto optimal frontier. This strategy aims to introduce massive memory savings while incurring negligible incremental computational costs.

## 5.2.1 Overview

Several works [1, 2, 11, 20] have been devoted to designing strategies to minimize the memory consumption of the entire model or to optimize the computational cost within a defined memory budget. In pursuit of high accuracy, these studies carefully evaluate the cost associated with temporary tensors per operator, which not only increases the cost of individual computations but also renders previous solutions obsolete due to changes in parallel configurations. Most critically, in hybrid parallel scenarios, determining the optimal parallel configuration requires a large number of trials, resulting in unacceptable solution overhead for existing methods.

However, in the field of pipeline parallelism, the scope of checkpoints is often limited to a maximum of l layers rather than encompassing the entire model. Furthermore, the size of stored activation size should be focused, as on-theflying temporary memory is generated by at most l layers, while stored activations are generated by at most $( \nu p + p - 2 )$ l layers.

We propose a compute-memory balanced solution on the Pareto Frontier that is insensitive to parallel configurations given a specified memory budget.

## 5.2.2 Pareto Frontier

In a transformer layer, the size of activation stored by each sublayer is shown in Table 5. First, for each activation tensor, we find the minimum computation cost to reconstruct it. As is different from previous works, temporary memory can be ignored in pipeline parallelism, thus we reconstruct activations layer by layer. During the construction, all activations of previous layers can be used, no matter whether the previous activation is stored or reconstructed.

Figure 4(a) shows an example of reconstructing the input of Attention. Two layers are required to recompute. Figure 4(b) shows a slightly more complex case. Linear is required to be recomputed when reconstructing the input of SiLU, and the output of Linear is used by both SiLU and Mul, so recomputing the Linear layer reconstructs both activations.

Table 5: Stored activation size of each sublayer in a transformer layer for Llama/Llama2 models. The size that is two or more orders of magnitude smaller than the others is omitted.
<table><tr><td>#</td><td>Operation</td><td>Input sublayer ID</td><td>Stored activation size (in bytes)</td></tr><tr><td>1</td><td>RMSNorm</td><td>0†</td><td> $2 b s h / ( t c )$ </td></tr><tr><td>2</td><td>Linear</td><td>1</td><td> $2 b s h / ( t c )$ </td></tr><tr><td>3</td><td>RoPE</td><td>2</td><td></td></tr><tr><td>4</td><td>Attention</td><td>2,3</td><td> $( 4 + 4 g / a ) b s h / ( t c )$ </td></tr><tr><td>5</td><td>Linear</td><td>4</td><td> $2 b s h / ( t c )$ </td></tr><tr><td>6</td><td>Add</td><td> $0 ; 5$ </td><td></td></tr><tr><td>7</td><td>RMSNorm</td><td>6</td><td> $2 b s h / ( t c )$ </td></tr><tr><td>8</td><td>Linear</td><td>7</td><td> $2 b s h / ( t c )$ </td></tr><tr><td>9</td><td>SiLU</td><td>8</td><td> $2 b s H / ( t c )$ </td></tr><tr><td>10</td><td>Mul</td><td>8,9</td><td> $4 b s H / ( t c )$ </td></tr><tr><td>11</td><td>Linear</td><td>10</td><td> $2 b s H / ( t c )$ </td></tr><tr><td>12</td><td>Add</td><td>6,11</td><td></td></tr><tr><td colspan="3">Total</td><td> $\begin{array} { r } { \overline { { ( 1 2 + \frac { 4 g } { a } + \frac { 8 H } { h } ) b s h / ( t c ) ^ { \ddagger } } } } \end{array}$ </td></tr></table>

<sup>†</sup> Sublayer ID 0 refers to the input of the transformer layer.  
<sup>‡</sup> Attention (#4) and Linear (#5) share one stored activation tensor of size 2bsh/(tc).

![](images/c837e0c928bcf34536db2d574a93fb6da230449e343e2103e27cfd85f1da077d.jpg)  
(a) Reconstruct the input of Attention. Two layers are required to recompute.

![](images/7edc1debbb83ab8a88b821011c8fbba6f817c443dae4d71984862028cab4e856.jpg)  
(b) Reconstruct the input of SiLU. The second operand of Mul is also reconstructed.  
Figure 4: Reconstruction cost. Operators recomputed are marked in gray. Tensors reconstructed are marked in bold.

The computation cost to reconstruct each activation tensor is shown in Table 6. For example, reconstructing activation#2 (i.e., the activation stored by the second layer in Table 5) is compute-memory efficient because it saves $2 b s h / ( t c )$ memory by introducing only recomputing of RMSNorm#1, where the computation cost is only 0.061 ms. In contrast, reconstructing activation#7 is not efficient because it saves the same memory size but introduces 1.018 ms recomputing.

By enumerating the set of stored activations, we can get the Pareto frontier of memory cost and computation cost, as shown in Figure 5. The granularity of our checkpointing method is each transformer layer, so reconstructing the input of a transformer layer by recomputing the last two layers of the previous transformer layer is not considered. Splitting one layer into multiple layers (for example, recomputing half of Linear to reconstruct half activation size) may generate more solutions but is not considered in our method.

Table 6: Stored activation and corresponding saved recomputing. Activation ID is the index of the sublayer that stores the activation. Recomputing ID is the index of the sublayer. A check mark indicates the activation is stored in our checkpointing and the reconstruction time is saved. Activation size and reconstruction time are measured on Llama-175B, b = 1, $s = 4 0 9 6 , t = 4 , c = 1$
<table><tr><td colspan="2">Activation</td><td colspan="2">Recomputing</td><td rowspan="2">Balanced checkpointing</td></tr><tr><td>ID</td><td>size</td><td>ID</td><td>time (ms)</td></tr><tr><td>#1</td><td> $\overline { { 2 b s h / ( t c ) } }$ </td><td>-</td><td></td><td> $\bigtriangledown ^ { \ddag }$ </td></tr><tr><td>#2</td><td> $2 b s h / ( t c )$ </td><td>#1</td><td>0.061</td><td></td></tr><tr><td> $\# 4 \mathrm { a } ^ { \dag }$ </td><td> $6 b s h / ( t c )$ </td><td>#2 #3</td><td>1.432</td><td>√</td></tr><tr><td>#5</td><td> $2 b s h / ( t c )$ </td><td>#4</td><td>0.454</td><td>√</td></tr><tr><td>#7</td><td> $2 b s h / ( t c )$ </td><td>#5 #6</td><td>1.018</td><td>√</td></tr><tr><td>#8</td><td> $2 b s h / ( t c )$ </td><td>#7</td><td>0.061</td><td></td></tr><tr><td> $\# 9 \# 1 0 \mathbf { b } ^ { \dagger }$ </td><td> $1 0 . 7 b s h / ( t c )$ </td><td>#8</td><td>2.287</td><td>√</td></tr><tr><td> $\# 1 0 \mathrm { a } ^ { \dag }$ </td><td> $5 . 3 b s h / ( t c )$ </td><td>#9</td><td>0.105</td><td></td></tr><tr><td>#11</td><td> $5 . 3 b s h / ( t c )$ </td><td>#10</td><td>0.107</td><td></td></tr><tr><td></td><td></td><td>#11 #12</td><td>1.684</td><td> $\checkmark ^ { \ddagger }$ </td></tr><tr><td>Total</td><td> $\overline { { 3 7 . 3 b s h / ( t c ) } }$ </td><td></td><td>7.209</td><td></td></tr></table>

<sup>†</sup> #4a is QKV while the other part (#4b) is the output of Attention (alias to #5). #10a is the first operand of Mul that alias to the output of SiLU, #10b is the second operand.  
The input must be stored. The last two layers do not need to be recomputed, so no activation is stored and the recomputing time is always saved.

## 5.2.3 Compute-Memory Balanced Solution

Our compute-memory balanced checkpointing method uses the inflection point of the Pareto frontier. Stored activations are shown in Table 6. All computing-intensive layers (Linear and Attention) are not recomputed in our method. The set of layers that are recomputed includes RMSNorm#1, RM-SNorm#7, SiLU#9, and Mul#10. Total recomputing time is only 1.5% times forward and backward time.

By using the compute-memory balanced checkpointing, the stored activation size of each transformer layer becomes

$$
M _ { b } ^ { \prime } = \frac { 1 } { t c } \left( 8 + \frac { 4 g } { a } + \frac { 4 H } { h } \right) l b s h\tag{10}
$$

Compared to no checkpointing, it saves 39% activation memory usage for Llama-175B and Llama-65B, and it saves 44% for Llama2-70B. Although the time is measured on one model, our checkpointing method is efficient for models of all scales. Because the executed recomputing cost is proportional to bsh, while each of the saved recomputing cost is proportional to $b s h ^ { 2 }$ or $b s ^ { 2 } h$ . Interestingly, full checkpointing is not on the Pareto frontier. The reason is that full checkpointing always recomputes all layers including the last two layers.

![](images/a1e14eb4890603a3af94ae579925e7171156e294bec99fc20d02eee352135426.jpg)

Figure 5: Memory cost and computation cost of different checkpointing methods of Llama-175B. Computation time is the sum of forward, recomputing, and backward. Triangle marks: all feasible choices. Blue line: Pareto frontier. Green point: compute-memory balanced checkpointing that is selected from the Pareto frontier. Red point: full checkpointing.  
![](images/723639940922bd23691b97e1616f3722a092ef1bd2cfd05e32788c1d43202d0f.jpg)  
Figure 6: Difference between two checkpointing methods. SuperNeurons [31] uses more recomputing than our method when reconstructing the input of Linear.

Both SuperNeurons [31] and our approach avoid recalculating Linear/Attention/Conv layers. However, Figure 6 shows an example where these two checkpointing methods are different indeed. SuperNeurons store the output of Linear, so they recompute more layers than ours.

## 5.3 Hybrid Parallel Parameters Tuning

The search space for hybrid parallelism parameters is vast, and the addition of offloading and checkpointing mechanisms further amplifies this complexity. This section treats parameter tuning as a constrained optimization problem and proposes an efficient method to solve this problem. In pursuit of modeling accuracy, we incorporate factors that are difficult to model, such as hardware characteristics and resource contention caused by concurrent computation and communication, into empirical measurements. By utilizing these empirically determined parameters, the model’s theoretical predictions are in good agreement with its actual performance, with a difference of about two percent. Therefore, the optimal parallel configuration can be quickly determined through an exhaustive search, greatly improving the efficiency of the search process.

## 5.3.1 Tuning Algorithm

To reduce the total number of experiments, we measure some primitive information and subsequently construct a performance model based on those. Before explaining the performance model, we give the formulation of the optimization problem. The time of each iteration is modeled as $T _ { \mathrm { m o d e l } }$ . Then we solve the minimizing problem:

$$
\begin{array} { c } { { \displaystyle { \operatorname* { m i n } _ { t , c , p , l , \mathrm { c k p t } } T _ { \mathrm { m o d e l } } } } } \\ { { \mathrm { s . t . } M _ { \mathrm { g p u } } \leq M _ { \mathrm { g p u } } ^ { \mathrm { t h r e s h } } \wedge M _ { \mathrm { h o s t } } \leq M _ { \mathrm { h o s t } } ^ { \mathrm { t h r e s h } } } } \end{array}\tag{11}
$$

where $M _ { \mathrm { g p u } } ^ { \mathrm { t h r e s h } }$ and $M _ { \mathrm { h o s t } } ^ { \mathrm { t h r e s h } }$ are the GPU memory size threshold and host memory threshold for each device, respectively.

## 5.3.2 Performance Modeling

In pursuit of accurate modeling, key performance benchmarks as shown in Table 7 must be identified. The motivation for tracking computation and communication durations stems from their nonlinear relationship with theoretical computational complexity and message size. Specifically, the forward propagation time of the embedding layer, transformer layer, and header layer must be evaluated on all permutations of (t,c). These timings may vary due to factors such as GPU type, CUDA version, and specific operator implementation. Concurrently, this methodology offers the advantage of implicitly accounting for factors that are challenging to model explicitly, such as resource contention arising from variations in data shapes, concurrent communication and computation tasks, and other related complexities.

Typically, for a specific model configuration, the measurement process can be completed within a few minutes. The time for each iteration can be divided into the following parts:

1) Pipeline warm-up phase starts from the beginning of the first micro-batch forward on the first pipeline stage (on the first pipeline parallel rank), and ends at the beginning of the first micro-batch forward on the last pipeline stage (on the last pipeline parallel rank).

$$
T _ { \mathrm { w a r m u p } } = \underbrace { p ( T _ { \mathrm { e m b F } } + l T _ { \mathrm { F } } + T _ { \mathrm { p 2 p } } ) } _ { \mathrm { f i r s t } ~ p \mathrm { f o r w a r d s ~ o n ~ f i r s t ~ r a n k } } + \underbrace { ( \nu p - p - 1 ) ( l T _ { \mathrm { F } } + T _ { \mathrm { p 2 p } } ) } _ { \mathrm { n e x t ~ s t a g e s ~ o f ~ f i r s t ~ m i c r o - b a t c h } }\tag{12}
$$

where $T _ { \mathrm { p 2 p } }$ is the time of the pipeline parallel peer-to-peer communication. $T _ { \mathrm { p 2 p } }$ should be measured for each communication message size $2 b s h / ( t c )$

Table 7: Notations of primitive information.
<table><tr><td>Symbol</td><td>Explanation</td><td>Measured times</td><td>Time to measure</td></tr><tr><td> $T _ { \mathrm { e m b F } } , T _ { \mathrm { e m b B } }$   $T _ { \mathrm { F } } , T _ { \mathrm { B } }$ </td><td>Fwd/bwd time of the embedding layer Fwd/bwd time of each transformer layer</td><td>each model, each  $\left( b , s , t , c \right)$ </td><td>2 ～15 min for each model each (b, s)</td></tr><tr><td> $T _ { \mathrm { h e a d F } } , T _ { \mathrm { h e a d B } }$   $T _ { \mathrm { c k p t } }$ </td><td>Fwd/bwd time of the head layer Recompute time of the balanced checkpointing</td><td>each  $\overline { { ( b , s / ( t c ) , h , s / c , H / t ) } }$ </td><td rowspan="2">total &lt;15 min for all models (shared</td></tr><tr><td> $T _ { \mathrm { p 2 p } }$ </td><td>Time of pipeline parallel peer-to-peer comm.</td><td>each  $\overline { { ( 2 b s h / ( t c ) ) } }$ </td></tr><tr><td> $\mathrm { B W _ { o p t } }$ </td><td>Algorithm bandwidth of optimizer comm.</td><td> $\overline { { \mathrm { e a c h } \left( t , c d \right) } }$ </td><td>among models)</td></tr><tr><td> $\overline { { \mathbf { B W } _ { \mathrm { D t o H } } } }$ </td><td>DtoH memory copy bandwidth per GPU</td><td></td><td>total &lt;10 min for</td></tr><tr><td> $\mathbf { B W } _ { \mathrm { H t o D } }$ </td><td>HtoD memory copy bandwidth per GPU</td><td></td><td></td></tr><tr><td> $\mathrm { B W _ { b i d i r } }$ </td><td>Bidirectional memory copy bandwidth per GPU</td><td>once</td><td>all models (shared</td></tr><tr><td> ${ \mathfrak { O } } _ { \mathrm { a d a m } }$ </td><td>#Param. to time ratio of Adam optimizer</td><td></td><td>among models)</td></tr><tr><td> $\beta _ { \mathsf { p 2 p } }$   $\beta _ { \mathrm { o f f l o a d } }$ </td><td>Computation slow down ratio if overlaps  ${ \tt p } 2 { \tt p }$  Computation slow down ratio if overlaps offloading</td><td></td><td></td></tr></table>

2) Pipeline steady phase follows the warm-up phase and ends to the tail of the last micro batch backward on the last pipeline stage.

$$
\begin{array} { r } { T _ { \mathrm { s t e a d y } } = \underbrace { p ( l T _ { \mathrm { F } } + T _ { \mathrm { h e a d F } } + T _ { \mathrm { h e a d B } } + l T _ { \mathrm { B } } ) } _ { \mathrm { f r s t ~ } p \mathrm { ~ m i c r o - b a t c h e s ~ o n ~ t h e ~ l a s t ~ r a n k } } + } \\ { \underbrace { ( m - p ) ( \nu l T _ { \mathrm { F } } + T _ { \mathrm { h e a d F } } + T _ { \mathrm { h e a d B } } + \nu l T _ { \mathrm { B } } ) } _ { \mathrm { o t h e r ~ } m - p \mathrm { ~ m i c r o - b a t c h e s ~ o n ~ t h e ~ l a s t ~ r a n k } } } \end{array}\tag{13}
$$

3) Pipeline cooldown phase follows the steady phase and ends to the tail of the last micro batch backward on the first pipeline stage.

$$
T _ { \mathrm { c o o l d o w n } } = \underbrace { p ( T _ { \mathrm { p 2 p } } + l T _ { \mathrm { B } } + T _ { \mathrm { e m b B } } ) } _ { \mathrm { l a s t } \ : p \ : \mathrm { b a c k w a r d s ~ o n ~ l a s t ~ r a n k } } + \underbrace { ( \nu p - p - 1 ) ( T _ { \mathrm { p 2 p } } + l T _ { \mathrm { B } } ) } _ { \mathrm { o t h e r ~ s t a g e s ~ o f ~ l a s t ~ m i c r o - b a t c h } }\tag{14}
$$

4) Optimizer communication and computation includes reduce-scatter of gradients, optimizer step, and all-gather of model weights.

Gradients and weights are communicated in the Cartesian product of context parallel group and data parallel group. The message size of optimizer communication is large enough, thus transmission time is decided by bandwidth, while latency is ignored. Denote $\mathrm { B W _ { o p t } }$ as the algorithm bandwidth of the optimizer communication group. Denote ${ \mathfrak { O } } _ { \mathrm { a d a m } }$ as the ratio of the number parameters to Adam optimizer execution time. Then optimizer communication and computation time is modeled as

$$
T _ { \mathrm { o p t } } = \underbrace { M _ { m } / \mathrm { B W _ { o p t } } } _ { \mathrm { c o m m u n i c a t i o n } } + \underbrace { ( \nu l P + V h ) / ( t c d ) / \mathfrak { t o } _ { \mathrm { a d a m } } } _ { \mathrm { A d a m \ c o m p u t a t i o n } }\tag{15}
$$

where $\mathsf { B W _ { o p t } }$ should be measured for each combination of $( t , c d )$ , and ${ \mathfrak { c o } } _ { \mathrm { a d a m } } = 5 3 .$ 4 GHz for Megatron-LM implementation on NVIDIA H800 80GB.

5) Offloading overhead and checkpointing overhead. Offloading overhead is computed according to Section 5.1.3, and the total offloading overhead is denoted to $T _ { \mathrm { o f f l o a d } }$ . The time to recompute selected sublayers in one transformer layer is denoted to $T _ { \mathrm { c k p t } } .$ . If compute-memory balanced checkpointing is used, $T _ { \mathrm { c k p t } }$ is added to $T _ { \mathrm { B } }$ . Our performance model also supports full checkpointing with the replacement of $T _ { \mathrm { c k p t } }$ to $T _ { \mathrm { F } }$

6) Computation slow down caused by overlap. The number of pipeline parallel peer-to-peer communications that are overlapped with computation on the critical execution path is $( 4 m \nu - 2 m + 2 p - 2 )$ , where bidirectional communications are counted twice because both compete with computation. The additional time caused by computation slowdown is considered proportional to overlapped communication time with a ratio $\beta _ { \mathrm { p 2 p } }$ . The number of offloading that overlaps with computation on the critical execution path is $( m \nu + p - 2 )$ and so is reloading. The additional time caused by computation slow down is considered proportional to offload size with a ratio $\beta _ { \mathrm { o f f l o a d } } .$

$$
\begin{array} { c } { { T _ { \mathrm { s l o w d o w n } } = ( 4 m \nu - 2 m + 2 p - 2 ) \beta _ { \mathrm { p } 2 \mathrm { p } } T _ { \mathrm { p } 2 \mathrm { p } } + } } \\ { { \beta _ { \mathrm { o f f l o a d } } ( m \nu + p - 2 ) \alpha M _ { b } } } \end{array}\tag{16}
$$

where $\beta _ { \mathrm { p 2 p } }$ is measured by comparing the origin timeline and the timeline without peer-to-peer communication (replace peer-to-peer communication with a null operation), and β is measured by comparing the timelines with different offload ratio α. On our hardware, we have $\beta _ { \mathrm { p 2 p } } = 0 . 0 5$ and $\beta _ { \mathrm { o f f o a d } } = 0 . 0 0 1 6 \sec / \mathrm { G B }$

As a result, we can estimate the total time as

$$
\begin{array} { r } { T _ { \mathrm { m o d e l } } = T _ { \mathrm { w a r m u p } } + T _ { \mathrm { s t e a d y } } + T _ { \mathrm { c o o l d o w n } } + } \\ { T _ { \mathrm { o p t } } + T _ { \mathrm { o f f o a d } } + T _ { \mathrm { s l o w d o w n } } \quad } \end{array}\tag{17}
$$

## 5.3.3 Parameter Searching

Before searching for the optimal parameter, we make some primitive measurements:

(1) For each combination of $( t , c )$ , we record the model layers computation time. Since the computation time is independent of data parallelism and pipeline parallelism, we can perform these measurements on a model with a reduced number of layers for time-saving. Depending on the size of the model and the length of the sequence, the measurement duration varies from a few minutes to tens of minutes.

(2) The recomputation time of the memory balancing checkpoint is evaluated for each input shape of the selected sublayer. Models with different sequence lengths can share these measurements, which typically take a minute to complete.

(3) Measure point-to-point communication time for each 2bsh/(tc) configuration, which also takes approximately one minute.

(4) Evaluate the communication speed of the optimizer for each combination of $( t , c d )$ , which takes less than 10 minutes.

(5) Memory copy bandwidth and the parameters ${ \mathrm { { G o } } } _ { \mathrm { { a d a m } } } ,$ $\beta _ { \mathrm { o p t } }$ , and $\beta _ { \mathrm { o f f l o a d } }$ are measured only once and then applied to all models and sequence lengths.

After obtaining the primitive information mentioned above, we exhaustively enumerate all combinations of $( t , c , p , l , \mathrm { c k p t } )$ , ensure it is a valid group of hybrid parallel parameters, affirm the memory size matches the constraint, and estimate $T _ { \mathrm { m o d e l } }$ using Equation 17.

Based on our record, Problem 1 introduced in Section 4.2 is solved in 0.001 seconds with an exhaustive searching algorithm implemented in Python. Problem 2 can also be resolved in a short time since no additional primitive information is needed.

## 6 Evaluation

## 6.1 Experimental Settings

Experiments are conducted on a cluster where each node is equipped with eight NVIDIA H800 80GB GPUs interconnected via NVLink, with a bandwidth of 400 GB/s per GPU. For inter-node communication, each node is outfitted with eight 100 Gbps NICs. The nodes are configured with two Intel Xeon 8468V CPUs and 1TB of host memory. The cluster consists of 32 nodes. Training precision is BF16 with FP32 gradients accumulation. The optimizer is Adam with FP32 optimizer states. Interleaved pipeline parallel is always enabled. The global batch size is 256 if not specified otherwise. Micro batch size is fixed to 1. Our baseline is forked from Megatron-LM and we implement some industry level improvement on it. Further implementation details refer to Appendix B.1.

## 6.2 Offloading and Checkpointing

In this section, we measure GPU memory size to examine whether offloading and checkpointing work as expected.

Figure 7 shows the relationship between GPU memory usage and offload ratio. Without the help of offloading, running Llama-65B with context windows size of 8192 using parallel parameter $( t , c , p , l ) = ( 2 , 2 , 8 , 2 )$ results in out-of-memory. The model can be trained using the offloading technique with ${ \alpha } \geq 0 . 3$ . The model can also be trained using the checkpointing technique. GPU memory size decreases as long as the offload ratio increases. Extra tensors not included in our memory model are small. The size of extra tensors is “max memory allocated” minus $M _ { \mathrm { g p u } } ,$ which is 1,188 MB on average.

![](images/1032b0e73942a641000e132e2e960a8f69eb4015370b17a18b4405f54d476cff.jpg)  
Figure 7: GPU memory with the use of offloading and checkpointing. Left bar: w/o checkpointing. Right bar: w/ checkpointing. From bottom to top: $M _ { m } + M _ { o } , M _ { \mathrm { g p u } }$ , peak of all tensors (max\_memory\_allocated), PyTorch reserved memory (max\_memory\_reserved), total GPU memory usage. The cross mark indicates OOM. The model is Llama-65B, $s = 8 1 9 2 , t = 2 , c = 2 , p = 8 , l = 2$

In this example, the extra memory size reserved by PyTorch is 4,864 MB on average, extra memory size out of PyTorch memory management is 6,814 MB on average. The total memory size of NVIDIA H800 is 81,559 MB. There are 69,881 MB left on average for $M _ { \mathrm { g p u } }$ and other tensors.

In the next sections, we set $M _ { \mathrm { g p u } } ^ { \mathrm { t h r e s h } } = 6 5 , 0 0 0$ MB if not otherwise specified. As for host memory, the total host memory size is 1 TB, so we allocate at most $M _ { \mathrm { h o s t } } ^ { \mathrm { t h r e s h } } = 1 0 0$ ,000 MB for each device.

## 6.3 Performance Model

This section evaluates the accuracy of the performance model. We utilize a controlled variable methodology to measure the impact of various distributed parameters on the performance model. Figure 8(a)(b)(c) reveals our performance model is accurate for various t and c. Figure 8(a)(e)(f) suggests it is robust for different p and l. Figure 8(a)(g)(h) indicates our performance model maintains correctness for all three checkpointing methods. Figure 8(a)(d) illustrates the model can fit different global batch sizes. In all the cases, the difference between measured time and $T _ { \mathrm { m o d e l } }$ is no larger than 2.0%.

## 6.4 End-to-End Performance Tuning

In this section, we compare the optimal performance of the baseline system and our system on three models and a variety of sequence lengths. For each system, optimal hybrid parallel parameters are solved by our performance model. Results are shown in Table 8. The performance of the latest Megatron-LM is also shown for comparison. Our baseline slightly outperforms the latest Megatron-LM using the same parameters. Note that our performance model is not tuned for the latest Megatron-LM, we just use the same parameters to run it. With the help of offloading and balanced checkpointing, our method has more room to trade-off parallel configurations, resulting in significant performance gain compared to the baseline. For example, our method significantly increases MFU from 32.3% to 42.7% for Llama-175B with a context window size of 32,768 on 256 NVIDIA H800 GPUs.

Llama-175B T Llama-175B $T _ { \mathrm { m o d e l } }$ Llama-65B T Llama-65B $T _ { \mathrm { m o d e l } }$ Llama2-70B T Llama2-70B $T _ { \mathrm { m o d e l } }$  
![](images/aa9957c8d7fd61ae997fdea063f69b8ee3aa3ab24c7369b1966b00afa67a0875.jpg)  
(a) (8, 1, 8, 2, ours)

![](images/07f85334581b98c0e1f3e38c78794a913af97fd52f968eb9c26d3ff7563726e4.jpg)  
(b) (4, 1, 8, 2, ours)

![](images/f6d8f9c900ec737bfdcacd101e42683163a832098891ba5e2dbe94ef4b335cdd.jpg)  
(c) (2, 2, 8, 2, ours)

![](images/3356346c4114abd655725ae81948970002a42332ee4cd111c378411525da8643.jpg)  
(d) (8, 1, 8, 2, ours), B = 64

![](images/22aa389631b1c6837020d189b99900c1722cd03ec5f9daef2af0664c713a04d9.jpg)  
(e) (8, 1, 4, 4, ours)

![](images/73320caef61bb2d4f8feafbc6440769d28f3e0a8ad8dd6ac2e70c7ea712bf746.jpg)  
(f) (8, 1, 16, 1, ours)

![](images/5053a80a7d82af946a00cc3423f8f1a2ec74149f058ec1079cdbdfe0cbd62cbf.jpg)  
(g) (8, 1, 8, 2, no)

![](images/332b0b71a276add75f9fa3ac31683a76da44d03033f5976d85b2b7509c7d14ca.jpg)  
(h) (8, 1, 8, 2, full)  
Figure 8: Verify the accuracy of our performance model with different parameters. Items in a parenthesis are $t , c , p , l ,$ and checkpointing method, respectively.

Table 8: End-to-end performance tuning. The global batch size is 256, number of GPUs is 256, throughput metric is normalized to tokens per second per GPU.
<table><tr><td rowspan="2">Model</td><td rowspan="2">S</td><td colspan="7">w/o offloading and balanced checkpointing</td><td colspan="7">w/ offloading and balanced checkpointing</td></tr><tr><td>t</td><td>C</td><td>p</td><td>l</td><td>ckpt</td><td>Throughput /MFU</td><td>Latest Megatron</td><td>t</td><td>C</td><td>p</td><td>l</td><td>ckpt</td><td>α</td><td>Throughput /MFU</td></tr><tr><td>Llama-175B</td><td>4096</td><td>4</td><td>2</td><td>16</td><td>2</td><td>no</td><td>367 / 39.8%</td><td>340 / 37.0%</td><td>2</td><td>2</td><td>16</td><td>1</td><td>no</td><td>53%</td><td>381 / 41.4%</td></tr><tr><td>Llama-175B</td><td>8192</td><td>2</td><td>2</td><td>16</td><td>1</td><td>full</td><td>299 / 33.4%</td><td>278 / 31.0%</td><td>4</td><td>1</td><td>8</td><td>2</td><td>ours</td><td>63%</td><td>387 / 43.2%</td></tr><tr><td>Llama-175B</td><td>16384</td><td>4</td><td>1</td><td>8</td><td>2</td><td>full</td><td>289 / 34.0%</td><td>284 / 33.3%</td><td>4</td><td>1</td><td>8</td><td>2</td><td>ours</td><td>85%</td><td>382 / 44.8%</td></tr><tr><td>Llama-175B</td><td>32768</td><td>4</td><td>2</td><td>8</td><td>2</td><td>full</td><td>250 / 32.3%</td><td>234 / 30.2%</td><td>4</td><td>2</td><td>8</td><td>2</td><td>ours</td><td>85%</td><td>330 / 42.7%</td></tr><tr><td>Llama-65B</td><td>4096</td><td>4</td><td>1</td><td>8</td><td>2</td><td>no</td><td>897 / 36.8%</td><td>868 / 35.6%</td><td>2</td><td>1</td><td>8</td><td>2</td><td>no</td><td>36%</td><td>914/37.5%</td></tr><tr><td>Llama-65B</td><td>8192</td><td>2</td><td>4</td><td>8</td><td>2</td><td>no</td><td>884 / 37.7%</td><td>802 / 34.2%</td><td>2</td><td>2</td><td>8</td><td>2</td><td>no</td><td>36%</td><td>929 / 39.6%</td></tr><tr><td>Llama-65B</td><td>16384</td><td>8</td><td>1</td><td>8</td><td>1</td><td>no</td><td>785 / 36.1%</td><td>753 / 34.6%</td><td>4</td><td>1</td><td>4</td><td>2</td><td>ours</td><td>43%</td><td>879 / 40.4%</td></tr><tr><td>Llama-65B</td><td>32768</td><td>2</td><td>2</td><td>4</td><td>2</td><td>full</td><td>590 /31.0%</td><td>551 / 28.9%†</td><td>4</td><td>2</td><td>4</td><td>2</td><td>ours</td><td>43%</td><td>734 / 38.5%</td></tr><tr><td>Llama-65B</td><td>65536</td><td>2</td><td>4</td><td>4</td><td>2</td><td>full</td><td>433 / 28.3%</td><td>335 /21.9%†</td><td>4</td><td>2</td><td>4</td><td>2</td><td>ours</td><td>77%</td><td>548 / 35.9%</td></tr><tr><td>Llama2-70B</td><td>4096</td><td>2</td><td>2</td><td>8</td><td>2</td><td>no</td><td>875 / 37.9%</td><td>804 / 34.8%</td><td>2</td><td>2</td><td>8</td><td>2</td><td>no</td><td>0%</td><td>875 / 37.9%</td></tr><tr><td>Llama2-70B</td><td>8192</td><td>2</td><td>4</td><td>8</td><td>2</td><td>no</td><td>896 / 40.2%</td><td>807 / 36.3%</td><td>2</td><td>4</td><td>8</td><td>2</td><td>no</td><td>0%</td><td>896 / 40.2%</td></tr><tr><td>Llama2-70B</td><td>16384</td><td>2</td><td>8</td><td>8</td><td>2</td><td>no</td><td>771 /37.2%</td><td>612 / 29.5%</td><td>2</td><td>4</td><td>8</td><td>2</td><td>no</td><td>44%</td><td>846 / 40.8%</td></tr><tr><td>Llama2-70B</td><td>32768</td><td>2</td><td>16</td><td>8</td><td>2</td><td>no</td><td>612 / 33.5%</td><td>424 / 23.2%</td><td>2</td><td>4</td><td>4</td><td>2</td><td>ours</td><td>89%</td><td>724 /39.6%</td></tr><tr><td>Llama2-70B</td><td>65536</td><td>4</td><td>16</td><td>4</td><td>5</td><td>no</td><td>438 / 29.7%</td><td>402 / 27.2%</td><td>2</td><td>4</td><td>8</td><td>1</td><td>ours</td><td>75%</td><td>544 / 36.9%</td></tr><tr><td>Llama2-70B</td><td>131072</td><td>2</td><td>4</td><td>8</td><td>1</td><td>full</td><td>285 / 26.7%</td><td>00M</td><td>2</td><td>8</td><td>8</td><td>1</td><td>ours</td><td>77%</td><td>352 / 33.0%</td></tr></table>

<sup>†</sup> We configure torch.cuda.set\_per\_process\_memory\_fraction to run the case, otherwise, the latest Megatron-LM runs out of memory. <sup>‡</sup> The offload ratio is set to 2% higher than that is calculated by the memory model because memory overhead is large when the context window is long.

![](images/652b20609551e407a3f18cbf5ea75bfc1ba9b2d50e029c307a40b1c712657b1d.jpg)  
(a) Llama-175B, s = 4096

![](images/74f4df24975840a190205a96ed8aa179cc39063cf42c5ae7ff41f8a73e0f9e2e.jpg)  
(b) Llama-65B, s = 4096

![](images/e12e15a6937b6d50a33a9a8043033624a44812ad9ceb86b7a0ec29fbc4dfb6cf.jpg)  
(c) Llama2-70B, s = 8192  
Figure 9: Data parallel scaling and optimal scaling. Lines are modeled throughput, marks are achieved throughput. The range of global batch size is $2 5 6 \pm 1 6$

Here are some interesting observations from the result:

(1) None of the factors in the hybrid parallel search space are trivial to achieve optimum performance. For a single model, the solution evolves with varying context window sizes. Models using the same context window size may also demand distinct parallel parameters to attain maximum throughput.

(2) For the GQA model, context parallelism is preferred over tensor parallelism. This reason is that context parallelism communication size $1 2 l b s g ( h / a ) / t$ is only $g / a = 1 / 8$ times that of the model without GQA (which is $1 2 l b s h / t )$

(3) For the GQA model, inter-node context parallelism is preferred over full checkpointing. However inter-node context parallelism has a significant overhead. For example, when s increases from 8192 to 16384, MFU drops 3.0% using our implementation, and MFU drops 6.8% using the latest Megatron-LM implementation; the overhead of offloading is much smaller than inter-node context parallelism, and no MFU drop is observed.

## 6.5 Optimal Scaling

It is a practical requirement to find the optimal training configuration for each scale of a cluster. The example is to train three models with different context window lengths, global batch size can be chosen from the range $2 5 6 \pm 1 6$ . The number of nodes scales from 4 to 32. The data parallel scaling method is to tune the optimal parameters for B = 256 on half nodes, and scale data parallel size as long as the number of nodes changes.

The optimal scaling method is to tune the parameters for every global batch size and every number of nodes. The output of the optimal scaling algorithm is $( B , t , c , p , l , \mathrm { c k p t } )$ for each number of nodes. We implement the optimal scaling algorithm by exhaustive searching using Python. The algorithm finishes in 1 second. The result is shown in Figure 9.

Then we run experiments on each output of the optimal scaling algorithm. The result shows that each modeled throughput is achieved with an error of at most 1.9%. The optimal scaling method outperforms data parallel scaling at many numbers of nodes. For example, given 24 nodes, the optimal scaling achieves $1 . 8 0 \times 1 0 ^ { \bar { 5 } }$ tokens per second (TPS) on Llama-65B $s = 4 0 9 6$ , and the optimal parameter is $( B , t , c , p , l , \mathrm { c k p t } ) = ( 2 4 0 , 4 , 1 , 8 , 2 , \mathrm { n o } )$ . Data parallel scaling can utilize only 20 nodes and is expected to achieve $1 . 4 8 \times 1 0 ^ { 5 } \ \mathrm { T P S }$ , the parameter is (240, 2, 1, 8, 2, ours). Besides, it’s also worse than the optimal parameter on 20 nodes, which is (240, 2, 1, 10, 2, no) and achieves $1 . 5 9 \times 1 0 ^ { 5 } \mathrm { T P S }$

## 7 Conclusion

This paper proposed two activation rematerialization methods including Pipeline-Parallel-Aware Offloading, which maximizes the utilization of host memory for storing activations, and Compute-Memory Balanced Checkpointing, which seeks a practical equilibrium between activation memory and computational efficiency. To optimize the vast search space of parallelism parameters, an efficient method is proposed to exhaustively search for the optimal combination of parameters by building the performance model with few-shot measurements on the primitive information.

Limitation and Future Work Our proposed computememory balanced checkpointing method supports a smaller maximum sequence length than the full checkpointing method. In the future, we may explore more optimization strategies to solve this problem. Furthermore, the temperature of the GPUs may affect the accuracy of the time measurement and thus the performance model, it is interesting to take a thorough consideration of these aspects in the future.

## References

[1] Olivier Beaumont, Lionel Eyraud-Dubois, Julien Hermann, Alexis Joly, and Alena Shilova. Optimal checkpointing for heterogeneous chains: how to train deep neural networks with limited memory. arXiv preprint arXiv:1911.13214, 2019.

[2] Olivier Beaumont, Lionel Eyraud-Dubois, and Alena Shilova. Efficient combination of rematerialization and offloading for training DNNs. In Advances in Neural Information Processing Systems, volume 34, pages 23844–23857, 2021.

[3] Tom B. Brown, Benjamin Mann, Nick Ryder, Melanie Subbiah, Jared Kaplan, Prafulla Dhariwal, Arvind Neelakantan, Pranav Shyam, Girish Sastry, Amanda Askell, Sandhini Agarwal, Ariel Herbert-Voss, Gretchen Krueger, Tom Henighan, Rewon Child, Aditya Ramesh, Daniel M. Ziegler, Jeffrey Wu, Clemens Winter, Christopher Hesse, Mark Chen, Eric Sigler, Mateusz Litwin, Scott Gray, Benjamin Chess, Jack Clark, Christopher Berner, Sam McCandlish, Alec Radford, Ilya Sutskever, and Dario Amodei. Language models are few-shot learners. In Advances in Neural Information Processing Systems, volume 33, pages 1877–1901, 2020.

[4] Tianqi Chen, Bing Xu, Chiyuan Zhang, and Carlos Guestrin. Training deep nets with sublinear memory cost. arXiv preprint arXiv:1604.06174, 2016.

[5] Aakanksha Chowdhery, Sharan Narang, Jacob Devlin, Maarten Bosma, Gaurav Mishra, Adam Roberts, Paul Barham, Hyung Won Chung, Charles Sutton, Sebastian Gehrmann, Parker Schuh, Kensen Shi, Sasha Tsvyashchenko, Joshua Maynez, Abhishek Rao, Parker Barnes, Yi Tay, Noam Shazeer, Vinodkumar Prabhakaran, Emily Reif, Nan Du, Ben Hutchinson, Reiner Pope, James Bradbury, Jacob Austin, Michael Isard, Guy Gur-Ari, Pengcheng Yin, Toju Duke, Anselm Levskaya, Sanjay Ghemawat, Sunipa Dev, Henryk Michalewski, Xavier Garcia, Vedant Misra, Kevin Robinson, Liam Fedus, Denny Zhou, Daphne Ippolito, David Luan, Hyeontaek Lim, Barret Zoph, Alexander Spiridonov, Ryan Sepassi, David Dohan, Shivani Agrawal, Mark Omernick, Andrew M. Dai, Thanumalayan Sankaranarayana Pillai, Marie Pellat, Aitor Lewkowycz, Erica Moreira, Rewon Child, Oleksandr Polozov, Katherine Lee, Zongwei Zhou, Xuezhi Wang, Brennan Saeta, Mark Diaz, Orhan Firat, Michele Catasta, Jason Wei, Kathy Meier-Hellstern, Douglas Eck, Jeff Dean, Slav Petrov, and Noah Fiedel. PaLM: Scaling language modeling with pathways. Journal of Machine Learning Research, 24(240):1–113, 2023.

[6] Tri Dao, Daniel Y. Fu, Stefano Ermon, Atri Rudra, and Christopher Ré. FlashAttention: Fast and memoryefficient exact attention with IO-awareness. In Advances in Neural Information Processing Systems, volume 35, pages 16344–16359, 2022.

[7] Shiqing Fan, Yi Rong, Chen Meng, Zongyan Cao, Siyu Wang, Zhen Zheng, Chuan Wu, Guoping Long, Jun Yang, Lixue Xia, Lansong Diao, Xiaoyong Liu, and Wei Lin. DAPPLE: A pipelined data parallel approach for training large models. In Proceedings ofthe 26th ACM SIGPLAN Symposium on Principles and Practice of Parallel Programming, pages 431–445, 2021.

[8] Johannes Hagemann, Samuel Weinbach, Konstantin Dobler, Maximilian Schall, and Gerard de Melo. Efficient parallelization layouts for large-scale distributed model training. In Workshop on Advancing Neural Network Training at 37th Conference on Neural Information Processing Systems, 2023.

[9] Aaron Harlap, Deepak Narayanan, Amar Phanishayee, Vivek Seshadri, Nikhil R. Devanur, Gregory R. Ganger, and Phillip B. Gibbons. PipeDream: Fast and efficient pipeline parallel DNN training. arXiv preprint arXiv:1806.03377, 2018.

[10] Yanping Huang, Yonglong Cheng, Dehao Chen, HyoukJoong Lee, Jiquan Ngiam, Quoc V. Le, and Zhifeng Chen. GPipe: Efficient training of giant neural networks using pipeline parallelism. In Advances in Neural Information Processing Systems, volume 32, pages 103–112, 2019.

[11] Paras Jain, Ajay Jain, Aniruddha Nrusimha, Amir Gholami, Pieter Abbeel, Kurt Keutzer, Ion Stoica, and Joseph E. Gonzalez. Checkmate: Breaking the memory wall with optimal tensor rematerialization. In Proceedings ofMachine Learning and Systems, volume 2, pages 497–511, 2020.

[12] Zhihao Jia, Matei Zaharia, and Alex Aiken. Beyond data and model parallelism for deep neural networks. In Proceedings of Machine Learning and Systems, volume 1, 2019.

[13] Marisa Kirisame, Steven Lyubomirsky, Altan Haan, Jen nifer Brennan, Mike He, Jared Roesch, Tianqi Chen, and Zachary Tatlock. Dynamic tensor rematerialization. arXiv preprint arXiv:2006.09616, 2020.

[14] Vijay Korthikanti, Jared Casper, Sangkug Lym, Lawrence McAfee, Michael Andersch, Mohammad Shoeybi, and Bryan Catanzaro. Reducing activation recomputation in large transformer models. In Proceedings of Machine Learning and Systems, volume 5, pages 341–353, 2023.

[15] Atli Kosson, Vitaliy Chiley, Abhinav Venigalla, Joel Hestness, and Urs Köster. Pipelined backpropagation at scale: Training large models without batches. In Proceedings ofMachine Learning and Systems, volume 3, pages 479–501, 2021.

[16] Shen Li, Yanli Zhao, Rohan Varma, Omkar Salpekar, Pieter Noordhuis, Teng Li, Adam Paszke, Jeff Smith, Brian Vaughan, Pritam Damania, and Soumith Chintala. PyTorch distributed: Experiences on accelerating data parallel training. In Proceedings ofthe VLDB Endowment, volume 13, pages 3005–3018, 2020.

[17] Shenggui Li, Fuzhao Xue, Yongbin Li, and Yang You. Sequence parallelism: Making 4D parallelism possible. arXiv preprint arXiv:2105.13120, 2021.

[18] Deepak Narayanan, Amar Phanishayee, Kaiyu Shi, Xie Chen, and Matei Zaharia. Memory-efficient pipelineparallel DNN training. In Proceedings ofthe 38th International Conference on Machine Learning, volume 139, pages 7937–7947, 2021.

[19] Deepak Narayanan, Mohammad Shoeybi, Jared Casper, Patrick LeGresley, Mostofa Patwary, Vijay Korthikanti, Dmitri Vainbrand, Prethvi Kashinkunti, Julie Bernauer, Bryan Catanzaro, Amar Phanishayee, and Matei Zaharia. Efficient large-scale language model training on GPU clusters using Megatron-LM. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, number 58, pages 1–15, 2021.

[20] Shishir G. Patil, Paras Jain, Prabal Dutta, Ion Stoica, and Joseph E. Gonzalez. POET: Training neural networks on tiny devices with integrated rematerialization and paging. In Proceedings of the 39th International Conference on Machine Learning, volume 162, pages 17573–17583, 2022.

[21] Samyam Rajbhandari, Jeff Rasley, Olatunji Ruwase, and Yuxiong He. ZeRO: Memory optimizations toward training trillion parameter models. In Proceedings of the International Conferencefor High Performance Computing, Networking, Storage and Analysis, pages 1–16, 2020.

[22] Samyam Rajbhandari, Olatunji Ruwase, Jeff Rasley, Shaden Smith, and Yuxiong He. ZeRO-Infinity: Breaking the GPU memory wall for extreme scale deep learning. In Proceedings of the International Conference for High Performance Computing, Networking, Storage and Analysis, number 59, pages 1–14, 2021.

[23] Saeed Rashidi, Matthew Denton, Srinivas Sridharan, Sudarshan Srinivasan, Amoghavarsha Suresh, Jade Nie, and Tushar Krishna. Enabling compute-communication

overlap in distributed deep learning training platforms. In 2021 ACM/IEEE 48th Annual International Symposium on Computer Architecture (ISCA), pages 540–553, 2021.

[24] Jie Ren, Samyam Rajbhandari, Reza Yazdani Aminabadi, Olatunji Ruwase, Shuangyan Yang, Minjia Zhang, Dong Li, and Yuxiong He. ZeRO-Offload: Democratizing billion-scale model training. In Proceedings of the 2021 USENIX Annual Technical Conference, pages 551–564, 2021.

[25] Alexander Sergeev and Mike Del Balso. Horovod: fast and easy distributed deep learning in TensorFlow. arXiv preprint arXiv:1802.05799, 2018.

[26] Mohammad Shoeybi, Mostofa Patwary, Raul Puri, Patrick LeGresley, Jared Casper, and Bryan Catanzaro. Megatron-LM: Training multi-billion parameter language models using model parallelism. arXiv preprint arXiv:1909.08053, 2019.

[27] Hugo Touvron, Thibaut Lavril, Gautier Izacard, Xavier Martinet, Marie-Anne Lachaux, Timothée Lacroix, Baptiste Rozière, Naman Goyal, Eric Hambro, Faisal Azhar, Aurélien Rodriguez, Armand Joulin, Edouard Grave, and Guillaume Lample. LLaMA: Open and efficient foundation language models. arXiv preprint arXiv:2302.13971, 2023.

[28] Hugo Touvron, Louis Martin, Kevin Stone, Peter Albert, Amjad Almahairi, Yasmine Babaei, Nikolay Bashlykov, Soumya Batra, Prajjwal Bhargava, Shruti Bhosale, Dan Bikel, Lukas Blecher, Cristian Canton-Ferrer, Moya Chen, Guillem Cucurull, David Esiobu, Jude Fernandes, Jeremy Fu, Wenyin Fu, Brian Fuller, Cynthia Gao, Vedanuj Goswami, Naman Goyal, Anthony Hartshorn, Saghar Hosseini, Rui Hou, Hakan Inan, Marcin Kardas, Viktor Kerkez, Madian Khabsa, Isabel Kloumann, Artem Korenev, Punit Singh Koura, Marie-Anne Lachaux, Thibaut Lavril, Jenya Lee, Diana Liskovich, Yinghai Lu, Yuning Mao, Xavier Martinet, Todor Mihaylov, Pushkar Mishra, Igor Molybog, Yixin Nie, Andrew Poulton, Jeremy Reizenstein, Rashi Rungta, Kalyan Saladi, Alan Schelten, Ruan Silva, Eric Michael Smith, Ranjan Subramanian, Xiaoqing Ellen Tan, Binh Tang, Ross Taylor, Adina Williams, Jian Xiang Kuan, Puxin Xu, Zheng Yan, Iliyan Zarov, Yuchen Zhang, Angela Fan, Melanie Kambadur, Sharan Narang, Aurélien Rodriguez, Robert Stojnic, Sergey Edunov, and Thomas Scialom. Llama 2: Open foundation and fine-tuned chat models. arXiv preprint arXiv:2307.09288, 2023.

[29] Ashish Vaswani, Noam Shazeer, Niki Parmar, Jakob Uszkoreit, Llion Jones, Aidan N. Gomez, Lukasz Kaiser, and Illia Polosukhin. Attention is all you need. In

Advances in Neural Information Processing Systems, volume 30, 2017.

[30] Guanhua Wang, Heyang Qin, Sam Ade Jacobs, Connor Holmes, Samyam Rajbhandari, Olatunji Ruwase, Feng Yan, Lei Yang, and Yuxiong He. ZeRO++: Extremely efficient collective communication for giant model training. arXiv preprint arXiv:2306.10209, 2023.

[31] Linnan Wang, Jinmian Ye, Yiyang Zhao, Wei Wu, Ang Li, Shuaiwen Leon Song, Zenglin Xu, and Tim Kraska. SuperNeurons: Dynamic GPU memory management for training deep neural networks. In Proceedings of the 23rd ACM SIGPLAN Symposium on Principles and Practice ofParallel Programming, pages 41–53, 2018.

[32] Minjie Wang, Chien-chin Huang, and Jinyang Li. Sup porting very large models using automatic dataflow graph partitioning. In Proceedings of the Fourteenth EuroSys Conference 2019, number 26, pages 1–17, 2019.

[33] Shibo Wang, Jinliang Wei, Amit Sabne, Andy Davis, Berkin Ilbeyi, Blake A. Hechtman, Dehao Chen, Karthik Srinivasa Murthy, Marcello Maggioni, Qiao Zhang, Sameer Kumar, Tongfei Guo, Yuanzhong Xu, and Zongwei Zhou. Overlap communication with dependent computation via decomposition in large deep learning models. In Proceedings of the 28th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, volume 1, pages 93–106, 2023.

[34] Eric P. Xing, Qirong Ho, Wei Dai, Jin Kyu Kim, Jinliang Wei, Seunghak Lee, Xun Zheng, Pengtao Xie, Abhimanu Kumar, and Yaoliang Yu. Petuum: A new platform for distributed machine learning on big data. IEEE Transactions on Big Data, 1(2):49–67, 2015.

[35] Bowen Yang, Jian Zhang, Jonathan Li, Christopher Ré, Christopher R. Aberger, and Christopher De Sa. PipeMare: Asynchronous pipeline parallel DNN train ing. In Proceedings of Machine Learning and Systems, volume 3, pages 269–296, 2021.

[36] Lianmin Zheng, Zhuohan Li, Hao Zhang, Yonghao Zhuang, Zhifeng Chen, Yanping Huang, Yida Wang, Yuanzhong Xu, Danyang Zhuo, Eric P. Xing, Joseph E. Gonzalez, and Ion Stoica. Alpa: Automating inter- and intra-operator parallelism for distributed deep learning. In Proceedings of the 16th USENIX Symposium on Operating Systems Design and Implementation, pages 559– 578, 2022.

## A Artifact Appendix

## A.1 Abstract

This artifact offers resources to reproduce the accelerating method. The minimum demo can be run on 4 GPUs, and all the experiment results can be verified on a cluster that hardware is specified in Section 6.1. This artifact also includes scripts and a Docker image, ensuring reproducibility of the experiment results. The artifact is publicly accessible on GitHub to promote further research.

## A.2 Scope

1. Getting Started Instructions: To reproduce the accelerating method on a minimum demo using 4 GPU cards. It verifies that our activation rematerialization mechanism reduces GPU memory consumption, and achieves a significant performance improvement over the baseline by utilizing offloading and balanced checkpointing. Besides, it verifies that our baseline outperforms the latest Megatron-LM.

2. Detailed Instructions: To reproduce the exact performance reported in this work. By following these instructions, researchers should be able to reproduce all the memory usage values in Figure 7, all the “Throughput / MFU” values listed in Table 8, and all the “achieved throughput” values in Figure 9.

## A.3 Contents

This artifact includes source code, a readme document, scripts, a Docker image, and a sample dataset.

## A.4 Hosting

This artifact can be downloaded from the atc24ae branch of https://github.com/kwai/Megatron-Kwai. The readme document and scripts are located at examples/atc24.

Table 9: The main differences between the latest Megatron-LM, codebase, and our code may influence performance. Whether our implementation is the same as Megatron-LM is shown in the last column.
<table><tr><td>Feature</td><td>Latest Megatron</td><td>Codebase</td><td>Ours</td><td>Impl.</td></tr><tr><td rowspan="5">Context parallelism Overlap TP comm. Manual Python GC Embedding layer Grouped query attn.</td><td>√</td><td rowspan="5">√</td><td>√</td><td>Diff.</td></tr><tr><td>√</td><td>√</td><td>Diff.</td></tr><tr><td>√</td><td>√</td><td>Diff.</td></tr><tr><td>√</td><td>√</td><td>Diff.</td></tr><tr><td>√</td><td>√</td><td>Diff.</td></tr><tr><td>FlashAttention-2 Fused RMSNorm</td><td>√ √</td><td></td><td>√</td><td>Same</td></tr><tr><td>Fused RoPE</td><td></td><td></td><td>√ √</td><td>Same</td></tr><tr><td>Our offloading</td><td></td><td></td><td>√</td><td>一</td></tr><tr><td></td><td></td><td></td><td>√</td><td></td></tr><tr><td>Our checkpointing</td><td></td><td></td><td></td><td></td></tr></table>

Table 10: Schedule of offloading and reloading on the first pipeline parallel rank. In the example, the number of micro-batches is 8, and the number of pipeline stages is 2. Each activation block is represented in two numbers in parenthesis: micro batch index and pipeline stage index. An overview of the pipeline of all ranks can be found in Figure 3.
<table><tr><td>step</td><td>1</td><td>2</td><td>3</td><td>4</td><td>5</td><td>6</td><td>7</td><td>8</td><td>9</td><td></td><td>10</td><td>11</td><td>12</td><td>13</td><td>14</td><td>15</td><td></td><td>16</td></tr><tr><td>forward backward # living act.</td><td>(1,1)</td><td>(2,1)</td><td>(3,1)</td><td>(4,1)</td><td>(1,2)</td><td>(2,2)</td><td></td><td>(3,2)</td><td>(4,2)</td><td>(5,1)</td><td>(6,1)</td><td>(7,1)</td><td>(1,2)</td><td>(8,1)</td><td>(2,2)</td><td>(5,2)</td><td>(3,2)</td><td>(6,2)</td></tr><tr><td>offload reload</td><td>1</td><td>2 (1,1)</td><td>3 (2,1)</td><td>4 (3,1)</td><td>(4,1)</td><td></td><td>6 (1,2)</td><td>7 (2,2)</td><td>8 (3,2)</td><td>9 (4,2)</td><td>10 (5,1)</td><td>11 (6,1) (1,2)</td><td>11 (7,1) (2,2)</td><td>11</td><td>11 (8,1) (3,2)</td><td>11</td><td>11 (5,2) (4,2)</td><td>11</td></tr><tr><td># living @GPU # living @host</td><td>1 0</td><td>2 1</td><td>2 2</td><td></td><td></td><td>4</td><td>2 5</td><td>2 6</td><td>2 7</td><td>2 8</td><td>2</td><td>3</td><td>3</td><td>3</td><td>3</td><td>3</td><td>3</td><td>3 10</td></tr><tr><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td>9</td><td>10</td><td>10</td><td>10</td><td>10</td><td>10</td><td>10</td><td></td></tr><tr><td>step</td><td>18</td><td>19</td><td>20</td><td>21</td><td>22</td><td>23</td><td></td><td>24</td><td>25</td><td>26</td><td>27</td><td>28</td><td>29</td><td>30</td><td>31</td><td>32</td><td></td><td></td></tr><tr><td>forward</td><td></td><td>(7,2)</td><td></td><td>(8,2)</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td>backward</td><td>(4,2)</td><td></td><td>(1,1)</td><td></td><td>(2,1)</td><td>(3,1)</td><td></td><td>(4,1)</td><td>(5,2)</td><td>(6,2)</td><td>(7,2)</td><td>(8,2)</td><td>(5,1)</td><td>(6,1)</td><td>(7,1)</td><td>(8,1)</td><td></td><td></td></tr><tr><td># living act.</td><td>11</td><td>11</td><td>11</td><td>11</td><td>11</td><td>10</td><td></td><td>9</td><td></td><td>7</td><td>6</td><td>5</td><td>4</td><td>3</td><td>2</td><td>1</td><td></td><td></td></tr><tr><td>offload</td><td></td><td>(6,2)</td><td></td><td>(7,2)</td><td>(8,2)</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td>reload</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td></td><td></td><td>(1,1)</td><td></td><td>(2,1)</td><td>(3,1)</td><td>(4,1)</td><td>(5,2)</td><td>(6,2)</td><td>(7,2)</td><td></td><td>(8,2)</td><td>(5,1)</td><td>(6,1)</td><td>(7,1)</td><td>(8,1)</td><td></td><td></td><td></td></tr><tr><td># living @GPU</td><td>3</td><td>3</td><td>3</td><td>3</td><td></td><td></td><td></td><td></td><td></td><td></td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>1</td><td></td><td></td></tr><tr><td></td><td></td><td></td><td></td><td></td><td>3</td><td>2</td><td>2</td><td></td><td>2</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td># living @host</td><td></td><td></td><td></td><td></td><td></td><td>9</td><td></td><td>2</td><td></td><td></td><td></td><td>4</td><td>3</td><td></td><td></td><td></td><td></td><td></td></tr><tr><td></td><td>10</td><td>10</td><td>10</td><td>10</td><td>10</td><td></td><td>8</td><td>7</td><td>6</td><td>5</td><td></td><td></td><td></td><td>2</td><td>1</td><td>0</td><td></td><td></td></tr></table>

## B Implementation Details

## B.1 Software Version

CUDA toolkit version is 12.3.0, PyTorch version is 2.1.0-rc2, NCCL version is 2.18.3-1, FlashAttention version is 2.2.5, and TransformerEngine version is 1.1.0.

“Latest Megatron” refers to the publicly available Megatron-LM. We checked out the main branch on Jan 1, 2024, when the latest commit was 2bc6cd3. We follow their example to set experiments. These options are additionally used to enhance performance: 1) The implementation from Megatron core (which uses TransformerEngine) is used; 2) Distributed optimizer is used; 3) FlashAttention-2 is used; 4) Overlap of tensor parallel communication and Gemm kernels [33] is enabled when $c = 1 ^ { 1 } ;$ 5) Manual Python garbage collection is enabled and the interval is set to infinity<sup>2</sup>.

Our codebase is forked from Megatron-LM on Jun 9, 2023, with commit db71a33. Table 9 shows the main difference between our code and Megatron-LM. We implement offloading and checkpointing on the top of the codebase rather than the latest Megatron-LM because we have made a lot of industrial modifications to the codebase, and our code is more robust and faster than the latest Megatron-LM before offloading and checkpointing are added.

## B.2 Detailed Counting of Activations

A schedule of $p = 4 , \nu = 2$ on the first pipeline parallel rank is shown in Table 10. An activation block is represented by a pair of micro-batch ID and pipeline stage ID.

Let’s explain the example through a case. (3,2) is the activation block of the third micro batch generated by the second pipeline stage. (3,2) is generated at step 7. Offloading of (3,2) starts at the beginning of step 8 and is serialized to finish before the beginning of step 9. Reloading of (3,2) starts at the beginning of step 14 and is serialized to finish before the beginning of step 16. At last, (3,2) is used in the backward stage at step 16.

At each step, the statistics “# living act.” is the number of unique stored activation blocks. With the offloaded schema, living activation blocks are divided into activation blocks on the GPU and activation blocks on the host. Activation blocks that are under offloading or reloading are counted to both “# living @GPU” and “# living @host”.

## B.3 Not Overlapped Offloading

The overhead caused by not overlapped offloading at the warm-up phase is given in Section 5.1.3.

In the steady phase, on the device whose pipeline parallel rank is $p - 2 .$ , the first forward stage is followed by the pipeline bubble. The each of the following $p - 2$ backward and forward stages overlaps $l T _ { \mathrm { F + B } } + T _ { \mathrm { h e a d } }$ , where $T _ { \mathrm { F + B } } =$ $T _ { \mathrm { F } } + T _ { \mathrm { B } } , T _ { \mathrm { h e a d } } = T _ { \mathrm { h e a d F } } + T _ { \mathrm { h e a d B } }$ . Then there are $m / p$ groups of paired backward and forward stages. In each group, there are (v − 1)p backward and forward stages that each overlaps $l T _ { \mathrm { F + B } }$ and each of the other p groups overlaps $l T _ { \mathrm { F + B } } + T _ { \mathrm { h e a d } }$ An exception is the last backward stage in the last group is followed by the pipeline bubble. In summary, the overhead at the steady phase is

![](images/3455d6e1558bac5c05f55fc3622fe3c33ac9fd89b75bff19339341998caf44b7.jpg)  
(a) Llama-175B, s = 4096, t = 4, c = 1, p = 16, l = 1

![](images/eb9d707d9c774e1572e3e0098ef098fec1366307a2c9092b9d15ca61b1aef42d.jpg)  
(b) Llama2-70B, s = 8192, t = 4, c = 1, p = 4, l = 2  
Figure 10: GPU memory with the use of offloading and checkpointing. Left bar: w/o checkpointing. Right bar: w/ checkpointing. From bottom to top: $M _ { m } + M _ { o } , M _ { \mathrm { g p u } }$ , peak of all tensors (max\_memory\_allocated), PyTorch reserved memory (max\_memory\_reserved), total GPU memory usage. The cross mark means the OOM.

$$
\begin{array} { c } { ( m - 3 ) \operatorname* { m a x } ( 0 , 2 \alpha M _ { b } / \mathrm { B W } _ { \mathrm { b i d i r } } - l T _ { \mathrm { F + B } } - T _ { \mathrm { h e a d } } ) + } \\ { ( m - p ) ( \nu - 1 ) \operatorname* { m a x } ( 0 , 2 \alpha M _ { b } / \mathrm { B W } _ { \mathrm { b i d i r } } - l T _ { \mathrm { F + B } } ) } \end{array}\tag{18}
$$

The overhead at the cooldown phase is

$$
\begin{array} { r l } { { \displaystyle } } & { { \displaystyle ( \nu p - p - 1 ) \mathrm { m a x } ( 0 , \alpha M _ { b } / \mathrm { B W } _ { \mathrm { H t o D } } - l T _ { \mathrm { B } } ) + } } \\ { { \displaystyle } } & { { \displaystyle ( p - 1 ) \mathrm { m a x } ( 0 , \alpha M _ { b } / \mathrm { B W } _ { \mathrm { H t o D } } - l T _ { \mathrm { B } } - T _ { \mathrm { e m b B } } ) } } \end{array}\tag{19}
$$

## C Additional Evaluation

## C.1 Additional Offloading and Checkpointing Results

We further verify our proposed methods on two additional benchmark models, as shown in Figure 10. We observe a similar memory overhead pattern as in Figure 7.

## C.2 Training Loss

We train a Llama2-70B model from scratch to plot the training loss pattern. The context window size is 4096, the global batch size is 1024. Learning rate and optimizer parameters are set the same as Meta’s Llama 2 [28]. The learning rate schedule strategy is cosine, the peak learning rate is $1 . 5 \times 1 0 ^ { - 4 }$ , the number of learning rate decay iterations is 500,000, the number of warm-up iterations is 2000, the decay final learning rate is $1 . 5 \times 1 0 ^ { - 5 }$ , weight decay is 0.1, gradient clipping is 1.0. Adam parameters are $\beta _ { 1 } = 0 . 9 , \beta _ { 2 } = 0 . 9 5 , \mathrm { e p s } = 1 \times 1 0 ^ { - 5 }$ To verify that our techniques correctly work together with all hybrid parallel methods, we set the parameters as follows: $t = 2 , c = 2 , p = 8 , l = 2 , { \mathrm { c k p t } } = { \mathrm { o u r s } } , \alpha = 0 . 5$

![](images/093ad50645feee60f945ef76f2988a41dbae27ee5df23e8c607d8e608db3a179.jpg)  
Figure 11: Training loss.

We compare the training loss with the latest Megatron-LM, as shown in Figure 11. The result shows that our accelerating techniques do not harm the original model’s performance.