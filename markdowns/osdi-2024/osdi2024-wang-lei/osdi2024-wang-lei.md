![](images/d5538917c3ea25c1eb6a546f4a620d4a1491c6f7b9ca99f049c64e8791471227.jpg)

# Ladder: Enabling Efficient Low-Precision Deep Learning Computing through Hardware-aware Tensor Transformation

Lei Wang, University of Chinese Academy of Sciences & Microsoft Research; Lingxiao Ma, Shijie Cao, Quanlu Zhang, and Jilong Xue, Microsoft Research; Yining Shi, Peking University & Microsoft Research; Ningxin Zheng, Ziming Miao, Fan Yang, Ting Cao, Yuqing Yang, and Mao Yang, Microsoft Research https://www.usenix.org/conference/osdi24/presentation/wang-lei

# This paper is included in the Proceedings of the 18th USENIX Symposium on Operating Systems Design and Implementation.

July 10–12, 2024 • Santa Clara, CA, USA

978-1-939133-40-3

Open access to the Proceedings of the 18th USENIX Symposium on Operating Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# LADDER: Enabling Efficient Low-Precision Deep Learning Computing through Hardware-aware Tensor Transformation

Lei Wang<sup>†⋄∗</sup> Lingxiao Ma<sup>⋄</sup> Shijie Cao<sup>⋄</sup> Quanlu Zhang<sup>⋄</sup> Jilong Xue<sup>⋄</sup> Yining Shi<sup>‡⋄∗</sup> Ningxin Zheng<sup>⋄</sup> Ziming Miao<sup>⋄</sup> Fan Yang<sup>⋄</sup> Ting Cao<sup>⋄</sup> Yuqing Yang<sup>⋄</sup> Mao Yang<sup>⋄</sup>

<sup>†</sup>University of Chinese Academy of Sciences

<sup>‡</sup>Peking University <sup>⋄</sup>Microsoft Research

## Abstract

The increasing demand for improving deep learning model performance has led to a paradigm shift in supporting lowprecision computation to harness the robustness of deep learning to errors. Despite the emergence of new low-precision data types and optimization approaches, existing hardware and software have insufficient and inefficient support for those evolving data types, making it challenging to achieve real performance gains through low-precision computing.

This paper introduces LADDER, a novel compiler designed to bridge the gap between evolving custom data types and the fixed precision formats supported by current hardware. Leveraging a general type system, tType, and an extended tensor expression, LADDER transforms deep neural network (DNN) computations into optimized computing pipelines with custom data types as the first-class citizen, exposing an optimization space for efficiently handling data storage, accesses, and type conversions. LADDER employs a new set of tensor scheduling primitives and a hardware-aware optimization policy to navigate the complex transformation space, ensuring optimal performance across different memory layers and DNN operators. Our evaluation demonstrates LADDER’s capability to systematically support a wide array of low-bit precision custom data types, significantly enhancing the performance of DNN computations on modern accelerators without necessitating hardware modifications. This innovation empowers model designers with the ability to explore data type optimizations and offers hardware vendors a flexible solution to expand their support for diverse precision formats.

## 1 Introduction

Building on the recent advancements in scaling up deep learn ing models [11, 17, 26], there’s a growing demand for more powerful computing performance in hardware accelerators like GPUs. The inherent robustness of deep learning to errors enables the use of lower precision arithmetic, setting it apart from traditional workload like scientific computing, which necessitate high precision like float64. In line with this trend, cutting-edge accelerators are increasingly integrating more low-precision computational units, such as 32-bit, 16-bit, and even 8-bit floating-point operations, into their new generations. At the same time, model developers are vigorously investigating various custom low-precision data types, such as mixed precision formats, to strike an optimal balance between model accuracy and training efficiency. Moreover, during the model deployment phase, computations can be converted to even more compact data representations to achieve extreme efficiency, such as 2 bits fixed-point precision in LLM [12] or group-based types where multiple values share the same scaling factor [41].

However, hardware accelerators are challenging in keeping pace with the diverse and rapidly evolving requirements for supporting various data precision formats, i.e., custom data types. This difficulty arises because each accelerator can only integrate a few types of computing units for standard data types, given the limited chip area and high hardware cost. Even for those recently supported low-precision data types, such as those under 16 bits in width, existing software is generally inefficient due to the complexity of aligning finegrained low-bit data access with the coarse-grained memory system. For instance, NVIDIA GPU’s shared memory bank size is 4 bytes in width, and simply loading or storing 8-bit data elements can easily lead to bandwidth waste. This often necessitates non-trivial optimizations, such as packing multiple data values together to align with the features of different memory hierarchies. Consequently, optimizing kernel libraries for all these new data types, combined with different operators and shapes, becomes a challenging task. For instance, the highly-optimized cutlass library for NVIDIA GPUs only achieves 422 tflops (68% utilization) on INT8 matrix multiplication. The inadequacy and inefficiency in sup porting these new custom data types significantly hinder the innovation for both models and accelerators.

To address these challenges, we make the following observations: First, despite hardware accelerators lacking computing instructions for those custom data types, their memory system can be utilized to store arbitrary data types by cast ing them into an opaque data chunk with a fixed bit width. Second, most custom data type can be losslessly converted to a wider-bits standard data type supported by the computing units in existing hardware. For example, NF4 tensors can be computed with an FP16 or FP32 operation by converting their data types. These observations inspire us a general approach to support all custom data types by separating data storage and computation. That is, store and transmit tensors in custom data types and compute in standard data types through type conversion. Given that modern DNN models tend to be memory-intensive and the latest hardware faces the memory wall issue [43], such an approach is increasingly critical as it can effectively exploit the performance benefits of low-bits data types by saving memory traffic and footprint.

However, efficiently supporting such computing pipeline for general custom data types on existing accelerators is nontrivial. A typical tensor computation pipeline involves loading data from multiple layers of memory hierarchy, such as DRAM, L2 cache, shared memory, register, etc. First, converting tensor data types in different layers could significantly impact the performance factors like memory footprint, data access traffic, hardware cost, etc., which is complex to optimize. For example, converting a low-bit data chunk to a higher-bit type in a register could lead to register spill, causing a dramatic performance drop. Second, pipelines involving different data types usually require different data layout optimization to align with memory system, e.g., align with memory bank, to maximize the data access throughput. Existing optimizations like swizzling memory accesses [6] are mostly designed for a few specific data types, which is hard to be generalized.

To address these challenges, we present LADDER, a compiler for efficient deep learning computation on general custom data types. To facilitate the implementation of quicklyevolving custom data types, such as block-wise data types like MXFP, LADDER first introduces a general type system called tType. tType is inherently a tile-wise data type, which can define all common custom types by explicitly specifying type width, element shape, and the type-converting functions. Based on tType, LADDER extends the existing tensor expression, used to express a DNN operator, to natively support annotating tType for each tensor. This way, LADDER can systematically translate a DNN computation with custom data types into a standard computation pipeline.

To optimize the computation pipeline involving custom data storage, access, and type conversions, we observe that tensor storage and access in a pipeline can be transformed into various logically equivalent formats, each with dramatically different performance impacts. For instance, a sub-tensor can be stored in row-major, column-major, block-wise, or even custom-defined layouts, padded to a certain shape to match computing instructions, and accessed in different granularities (e.g., different tile shapes) by the upper-layer memory.

All these factors significantly affect overall performance. To facilitate such transformations, LADDER introduces a set of tensor scheduling primitives, including slice, map, pad, and convert, that can be used to transform a default computing pipeline into optimized ones.

Deriving optimal tensor transformations for a specific computing pipeline requires holistic consideration of intermemory layer and inter-operator optimizations. For example, a specific data layout can be propagated to adjacent operators to avoid explicit layout conversation costs. Moreover, the data layout in a specific memory layer needs to consider both the memory feature and upper-layer access pattern. Both cross-layer or cross-operator optimizations form a vast optimization space. LADDER optimizes such transformation space through a layer-wise hardware-aware optimization policy: a lower-layer memory provides the preferred data access granularity as a hint, and the upper layer decides the optimal compute granularity by aligning with the data access granularity. Thus, LADDER first models a DNN computation into a tile-level data flow graph and then optimizes the transformation scheduling using a granularity-aware scheduling policy.

LADDER is implemented on top of TVM [13], Roller [57] and Welder [43]. We have open-sourced LADDER <sup>1</sup>. Furthermore, the DNN operation compilation in LADDER has also been released as BitBLAS <sup>2</sup>, a library that can be integrated into existing DNN and LLM frameworks to empower efficient low-precision computing in existing deep learning ecosystem. Our evaluation of DNN inference on NVIDIA A100, NVIDIA V100, NVIDIA RTX A6000 and AMD Instinct MI250 GPUs shows that LADDER outperforms state-of-the-art DNN compilers on native-supported data types, while efficiently supports custom data types that GPUs do not support with up to 14.6× speedup. As a result, LADDER is the first system to systematically support general low-bit precision represented by custom data types for DNN computation on modern hardware accelerators. It opens the door for both model designers to explore more flexible data type optimization with real performance feedback and hardware vendors to support a large range of types without hardware modification.

## 2 Background and Motivation

## 2.1 Precision Requirements in Deep Learning

The increasing demand to scale deep learning models to larger sizes, such as Large Language Models (LLM), enhances the requirement of computing in lower bits and mixed precision to increase computation efficiency and save memory. This section introduces some new data type requirements in deep learning.

![](images/2f6d6e8ceb53b9ec2de171b9e5bb4113f4d4729f8208e2a3f3f376117550b837.jpg)  
Figure 1: Diverse narrow-precision data types in deep learning training and inference.

Lower-bit numeric precision. FP32 (32-bit float) has been the go-to choice for data representation in deep learning models. However, recent practices suggest that the high precision of FP32 isn’t always necessary. Lower precision can deliver the same level of effectiveness while simultaneously reducing costs. A pivotal example of this precision shift is the FP16/BF16 computation in Automatic Mixed Precision (AMP) training [36]. More aggressively, systems like Transformer Engine [37] and MS-AMP [39] have begun to employ FP8 for weight, gradient, and even optimizer tensors, pushing the boundaries of precision reduction in deep learning. During inference, models are frequently quantized to significantly lower precision, typically down to 8 or 4 bits [14,22,48]. Contemporary cutting-edge research is challenging these limits further, aiming to decrease weight quantization to a remarkable 2 or even 1 bit [12, 46]. This is primarily due to the redundancy inherent in pretrained weights and the fact that computations are mostly forward passes. Figure 1 highlights various data formats used in deep learning models, marking the notable shift from high-precision formats to low-bit alternatives.

Group-wise precision scaling. To improve the accuracy and robustness of low-precision deep learning models, a common approach is to use a scaling factor to rescale the values for a more accurate representation of the data distribution. Traditional methods typically employ a tensor-wise or channelwise scaling factor. However, group-wise scaling, by virtue of its finer granularity, can better capture the distribution of sub-tensors or groups, leading to improved performance. For instance, in Post-training Quantization (PTQ) [22], group sizes of 128 and 64 are typically preferred, with each group scaled using FP16. In OCP-MXFP [41], an 8-bit shared scale is applied to a group of 32 elements.

Mixed-precision operations. Mixed-precision operations emerge in data quantization due to the varying sensitivity of different tensors to lower bit quantization. For example, mixed-precision training employs a combination of higher and lower bit tensors, such as FP32, FP16, and FP8. This strategic utilization of precision levels strikes a balance between computational efficiency and precision, thereby optimizing performance. Similarly, in Large Language Model (LLM) quantization, weights that are more receptive to quantization can be represented using lower bits. On the other hand, activations, which pose more substantial quantization challenges, require higher bit representations. This divergence leads to mixed-precision operations, including W4A16 (i.e., weight values are represented in 4-bit data types, and activations are represented in 16-bit data types), W2A16, W1A8, and others [12, 22, 46].

<table><tr><td>Data Type</td><td colspan="3">WFP16AFP16</td><td>WINT8AINT8</td><td>WFP8AFP8</td><td></td><td>WNF4AFP16</td></tr><tr><td>GPU</td><td>V100</td><td>A100</td><td>MI250</td><td>V100 A100</td><td>MI250</td><td colspan="2">V100/A100/MI250</td></tr><tr><td>cuBLAS</td><td>78%</td><td>87%</td><td>X</td><td>X 68%</td><td>X</td><td>X</td><td>X</td></tr><tr><td>rocBLAS</td><td>X</td><td>X</td><td>46%</td><td>X X</td><td>75%</td><td>X</td><td>X</td></tr><tr><td>AMOS</td><td>64%</td><td>38%</td><td>X</td><td>X 45%</td><td>X</td><td>X</td><td>X</td></tr><tr><td>TensorIR</td><td>67%</td><td>56%</td><td>22%</td><td>X X</td><td>X</td><td>X</td><td>X</td></tr><tr><td>Roller</td><td>50%</td><td>70%</td><td>29%</td><td>X X</td><td>X</td><td>X</td><td>X</td></tr></table>

Table 1: MatMul [M,N]=[M,K]x[N,K] where M,N,K=16384. "X" indicates not supported in tensor core or matrix core.

## 2.2 Insufficient Precision Supports in GPUs

Hardware accelerators like GPUs are constantly adapting to the evolving data type requirements in deep learning. Early generations of GPUs, such as NVIDIA’s Fermi, supported standard data types like FP32 and FP64. As deep learning workloads gained relevance, lower precision formats like FP16 were introduced in the Pascal architecture. The Turing architecture further expanded support by introducing INT4 and INT8 for inference workloads. The Ampere architecture later introduced BF16, striking a balance between performance benefits and numerical range for machine learning applications. The latest architecture, NVIDIA’s Hopper, extends this trend by supporting FP8, showcasing the ongoing pursuit of efficiency by adjusting the precision-performance trade-off. This evolution highlights the increasing versatility of GPUs in handling diverse computing workloads.

However, hardware typically lags behind the requirements of algorithms or models. When encountering unsupported data types, we must convert or simulate them in higherprecision supported data types. This could lead to significant performance issues and inefficiencies.

## 2.3 Inefficiency of Low-precision Computing

Low-precision computing is particularly challenging to optimize due to the fine-grained data access granularity and special hardware units, such as TensorCore. We tested the performance of a standard matrix multiplication benchmark with different precisions, using the latest software libraries and compilers on three of the latest GPUs: NVIDIA V100 and A100, and AMD MI250, as shown in Table 1. We make the following observations. First, the hardware utilization of lowprecision computing is generally low, i.e., less than 60% on average. Even for the most dominant precision in today’s deep learning workload, like FP16, the average utilization is around 60%. Second, some hardware-supported precisions are not well supported by the software. For example, while INT8 is supported in both A100 and MI250, most existing deep learning compilers do not support INT8 computing on these GPUs. Third, meeting new precision requirements is challenging for hardware to support in a timely manner. For instance, FP8 is only available in the next generation of NVIDIA Hopper architectures. Mixed precision computing, such as F16 × NF4, is not supported by all the latest GPUs.

![](images/89e53f9400c016c99bfdd541460711b58e0d27309df7d653407c67df49d6a707.jpg)  
Figure 2: MatMul: C<sub>FP16</sub>[2,2]=A<sub>FP16</sub>[2,4]×B<sub>INT8</sub>[2,4]

## 2.4 Our Insights

We use mixed-precision matrix multiplication, specifically FP16×INT8, as an example to illustrate our key insights, as shown in Figure 2. A DNN operation is often implemented as a computing pipeline, which continuously loads small data tiles from input tensors across multiple layers of memory hierarchy to compute in the top-level cores. Each memory layer usually has its preferred minimum access granularity, such as an 8-byte transaction length in the L1 layer. Some of the latest GPUs even introduce built-in instructions for highly efficient data loading, which load a two-dimensional data tile at a time—for instance, the ldmatrix.2x2.f16 loads a 2x2 tile. Given that a data tile is typically stored in a strided memory space, data access often becomes unaligned with the transaction length or instruction shape, potentially leading to low bandwidth utilization. For example, the left figure illustrates that each memory access from L1 only achieves half utilization for both tensors. Furthermore, due to the absence of computing instructions for FP16×INT8, the operation cannot be supported, even if we manage to load the corresponding data into the register.

To address these issues, we observe that the alignment issue can be circumvented by transforming the tensor layout into a well-optimized one based on the data type width, memory transaction length, and instruction shape. For instance, in the right figure, we store each 2x2 tile in contiguous memory space in the L1 layer so that the load instructions at the upper layer can fully utilize the bandwidth. Moreover, given that the computing instruction only supports the FP16 data format, we can convert the second tensor from INT8 to FP16 during the data loading from the L2 to the L1 memory layer. Consequently, the data loading from L2 to L1 efficiently leverages the low traffic due to the low-bit data type, the data loading from L1 to L0 fully utilizes the memory bandwidth through transaction alignment, and the computation is ultimately accelerated in the hardware computing unit by type conversion. This example demonstrates that a DNN computation on a custom data type not supported by hardware can still be scheduled and optimized through a well-designed tensor transformation on its layout and data types.

![](images/620bbd13f3a85acc824ca652c63bb9b4fb6ca6d7df9a30ff0f8e784b00d14fd0.jpg)  
Figure 3: The system overview of LADDER

## 3 LADDER Design

The observations in §2 motivate LADDER, a DNN compiler that treats data type as a first-class citizen and introduces tensor transformations to support efficient DNN computation on custom data types. Figure 3 shows the system architecture.

The core of LADDER is the TypedTile (tTile) abstraction, which augments the tile-based tensor abstraction with data type (i.e., tType, §3.1). Specifically, the algorithm designer can use commonly-used data type (e.g., FP16) or define a custom data type (e.g., MXFP8, NF4) as a tType, and define the DNN computation at this data type. Then, LADDER takes the DNN model as input and converts it into a tTile-based data-flow graph (i.e., tTile-graph) where operators are defined as tTile-based computing tasks (i.e., tTile-operator) (§3.1).

Besides, LADDER abstracts a hardware accelerator as a multi-layer hierarchy where the requirement of each layer is represented as a tTile (tTile-device, §3.1). tTile-device explicitly describes the requirements of each layer, e.g., supported data type, transaction size, etc. By aligning tTiles in the tTilegraph with the tTile-device, the tTile-graph represented DNN computation can be executed on the hardware accelerator.

Given the initial tTile-graph and the hardware specifications, LADDER will compile the DNN model into an efficient execution plan on the accelerator. To schedule the tTile-graph on the tTile-device and satisfy the requirements of the hardware hierarchy, LADDER separates the scheduling mechanism from its policy. On the mechanism side, LADDER proposes four tTile transformation primitives: slice, map, pad, and convert, enabling the transformation from a tTile to an equivalent tTile (§3.2).

Then, the scheduler will schedule the initial tTile-graph into a tTile-graph of fine-grained control over tTile configurations, transformations and tTile placement on the hardware hierarchy. The tTile abstraction enlarges the scheduling space for DNN computation and opens a new trade-off between memory footprint efficiency and latency efficiency. On the policy side, LADDER plays heuristics based on observations and provides a hardware-aware layer-wise policy optimizing for latency efficiency (§3.3).

![](images/f569d6ec47ce1096e89e323901d81ec8f7e8637e4b76744f505948c3e131815b.jpg)  
Figure 4: The definition of tType, tTile and tTile-operator

Finally, the compiled plan represented as a tTile-graph is then generated as an executable code for the given hardware accelerator.

## 3.1 The tTile Abstraction

tType According to the observations in §2, data types in DNN computation are usually defined at either element-wise granularity or block-wise granularity. To express these data types, LADDER introduces the concept of tType (Figure 4(a)). Specifically, the tType represents a data type that consists of a group of homogeneous elements. The layout of these elements is a n-dimensional array shape. Each element shares the same type with nElemBits bits to store an element. This group of elements also share the same metadata. As described in §2, data types usually can be losslessly represented by some higher-bit data types. The c\_tTypes represents a tType can be losslessly converted to another tType with the c\_func function.

Both existing commonly-used data types and new customized data types can be represented with tType. For example, the FP16 type can be expressed as a tType of shape=[1] with nElemBits=16. The element-wise granulated NF4 type can be expressed as a tType of shape=[1] with nElemBits=4 and the shared value map in metadata. The NF4 type can be losslessly represented as FP16, and therefore there could be a <FP16, NF4\_to\_FP16\_func> entry in c\_tTypes. The block-wise granulated OCP-MXFP8 type can be expressed as a tType of shape=[32] with nElemBits=8 and the shared scaling factor in metadata.

tTile Based on the tType that represents a data type, LADDER proposes tTile to represent a tensor of a specific data type at the fine-grained tiles. Specifically, as shown in Figure 4(b), a tTile is defined as a group of homogeneous elements with the same data type dtype and a layout of a n-dimensional array shape. Elements in a tTile share a metadata. Besides, elements in a tTile are stored as row-major.

tTile-Operator A DNN operator (e.g., MatMul) are commonly implemented as a group of independent and homogeneous tasks, where each task processes a tile of the input tensor and outputs a tile of the output tensor. With the tTile abstraction, a tensor of a specific data type is represented at the fine-grained tile granularity. Therefore, LADDER can leverage tTile to representent a DNN operator of custom data types as a group of independent and homogeneous finegrained tasks, i.e., tTile-operator. Specifically, as Figure 4(c) shown, a tTile-operator explicitly represents the tensor computation task over elements of shape. get\_input\_tTiles() and get\_output\_tTiles() return the input and output tTiles of this computation task. compute() executes the computation defined in the tensor expression expr for the input and output tTiles.

The computation of a tTile-operator is defined as an indexbased lambda expression expr [13, 40, 57]. However, the tensor expression in existing tensor compilers [13, 21, 52, 56, 57] focuses on describing the index and the shape and cannot flexibly indicate the data type during computation. For example, it cannot express a tensor in FP16 multiples a tensor in FP16 with FP32 as the accumulation. To support expressing computation over mix-ed data types, it requires the expression of data types during computation. Therefore, LADDER introduces the tType annotation in tensor expression to explicitly indicate the data type during computation, including inputs, outputs and intermediate data, to represent computation over mix-ed data types. For example, a tensor A[M,K] of FP16 type multiplies a tensor B[N,K] of NF4 type with FP32 as the accumulation and outputs a tensor C[M,N] of FP16 type can be expressed as Figure 5(a). With the tType-annotated tensor expression, given the shape, LADDER can infer the corresponding input and output tTiles.

With the tTile-based fine-grained representation for DNN operators, a DNN model can be represented as a fine-grained tTile-graph, where each node is a tTile-operator and each edge represents the dependency of two tTile-operators.

tTile-based Hardware Abstraction Modern hardware accelerators usually have a hardware hierarchy, including memory layers (e.g., DRAM, register) and computing units. Each layer in the hardware hierarchy has its preference for data accessing. Specifically, a memory layer usually requires accesses via transactions where a transaction is a sequential or a shape of data at a granularity. For example, the shared memory of NVIDIA GPUs requires a transaction of 32 4-byte banks. A compute unit also usually requires processing a shape of data at a granularity. For example, the hfma2 instruction in NVIDIA GPUs processes at the granularity of two FP16 value.

![](images/35bd03b3411378976e326704067f8097da1eaa91c96bddd4220c61538d5742ef.jpg)  
Figure 5: MatMul of FP16 tensor A and NF4 tensor B: (a) tType-annotated tensor expression, (b) tTile-device for NVIDIA A100, (c) Pseudo code of computing pipeline, (d) Tramsform-Load with tTile transformation primitives, (e) Tensor B transformations

These requirements can be described as tTiles.

Therefore, LADDER abstracts a hardware accelerator as a hierarchy of multiple layers described as tTiles, i.e., tTiledevice. Each layer is a memory layer or the compute unit, whose requirement represented as a shape on a granularity is described as a tTile and the granularity is described as tType.

Figure 5(b) shows the tTile-device for the NVIDIA A100 GPU with the FP16 tensor cores. The FP16 tensor core MMA instruction <sup>3</sup> requires processing at a granularity of [16,16] and [8, 16] for two inputs, respectively. This can be expressed as a tTile of shape[16,16] with the dtype=FP16. The FP16 tensor core data loading instruction <sup>4</sup> requires loading [16,2] data at a granularity of half8 (i.e., 8 FP16 value), and can be expressed as a tTile of shape[16,2] with the dtype=16B. Besides, the requirement of fully utilizing the shared memory can be expressed as a tTile of shape[32] with the dtype=4B. The 32-byte transaction requirement of the global memory can be expresses as a tTile of shape[32] with the dtype=1B.

## 3.2 tTile Transformation

tTile explicitly describes the fine-grained tensor storage and the requirements of the hardware hierarchy. The tTilerepresented DNN computation in the tTile-graph should align with the tTile-device for efficient execution. Fortunately, according to our observations in §2, the tensor storage and access in a pipeline can be transformed into logically equivalent formats, where each has different performance impacts in the hardware hierarchy. Therefore, LADDER proposes tTile transformation mechanism to enable transforming the layout or the tType of a tTile to an equivalent tTile. Specifically, LAD-DER augments the computation pipeline of a tTile-operator as three stages on the hardware hierarchy: Transform-Load, Compute, and Transform-Store. Transform-Load loads the tTiles from the lower memory layer to a higher memory layer with tTile transformations. Compute executes the computation task of the tTile-operator on the compute units. Transform-Store stores the tTiles from the higher memory layer to a lower memory layer with tTile transformations.

![](images/23661fc69357e2191b6dcba78a4bcbb98bd565d3378c8acfdb06a085886f3fb5.jpg)  
Figure 6: tTile transformation primitives

LADDER provides four primitives to transform a tTile to an equivalent tTile, as shown in Figure 6.

Slice The slice primitive slices a group elements of shape from the address index of the tTile\_input and returns them as a new tTile of out\_shape. The slice primitive is usually used to represent the data tiling.

Map The map primitive modifies the layout of the elements in a tTile. Given the map\_func, the map primitive maps the address of each element to the expected address. For example, in Figure 5(d), the TransformLoad\_L1B from the L2 memory layer to the L1 memory layer leverages the map primitive to modify the elements’ addresses with the map\_func.

Pad The pad primitive pads the tTile\_input with the pad\_value on each border given in pad\_shape. The length of the pad\_shape is 2 times of that of the tTile\_input’s shape, and describes the left and the right borders of each dimension, respectively.

Convert The convert primitive converts the tType of the tTile\_input to the given new\_tType. The given new\_tType should be in the c\_tTypes of the tTile\_input’s tType. convert will call the corresponding c\_func of the given new\_tType on each element in the tTile\_input, and return the expected tTile of new\_tType. For example, in Figure 5(d), the TransformLoad\_L1B converts the tType from NF4 to FP16 with the convert primitive to satisfy the cores FP16 tType requirement.

With the above four primitives, a tTile can be transformed to another equivalent tTile by changing the shape with slice and pad, modifying the elements’ layout with map, or converting the tType with convert. This enables transforming the tTiles of a tTile-operator to align with the tTile-device, so that these tTiles can be efficiently processed in the hardware hierarchy.

Figure 5 shows an example that a FP16 tensor A[32,63] multiplies a NF4 tensor B[32,63] with FP32 as the accumulation and outputs a FP16 tensor C[32,32] (Figure 5(a)) on a four-layered tTile-device (i.e., from L2 to core, Figure 5(b)). Specifically, Figure 5(c) shows the pseudo code of the execution. tTiles of A and B are transformed and loaded from L2 to L1 as FP16 type. Then, the tTiles are loaded to L0 with ldmatrix and processed by the mma instruction which accumulates intermediates as FP32 in L0. Finally, the tTiles of C in L0 are transformed and stored to L2 as FP16. Figure 5(d)(e) shows the detailed transformations of the NF4 tensor B to align with the tTile-device, while the transformations of tensor A are similar. Specifically, the mma and ldmatrix instructions require the FP16 data type in L1. Each layer also has its transaction requirement shown as Figure 5(b). Therefore, TransformLoad\_L1B slices [16,63] and pads it to [16,64], which aligns with the L2’s transaction requirement. Then, TransformLoad\_L1B converts it to FP16 and maps it to another elements layout to align with the transaction requirements of L1 and L0. We get the FP16 L1\_B[16,64] in L1. Then, TransformLoad\_L0B leverages the ldmatrix to slice the L1\_B and gets the FP16 L0\_B[16,16] on L0, which aligns with the requirements of L1, L0 and the mma core.

## 3.3 Hardware-Aware tTile-Graph Scheduling

Given the DNN computation represented as a tTile-graph, to schedule it to a tTile-device, we can map each tTile-operator’s computation pipeline for tTiles (i.e., Transform-Load, Compute, and Transform-Store) to the tTile-device. Specifically, we can partition each tTile-operator into multiple tTiles to fit the capacity of each memory layer, schedule tTile transformations to align the tTiles with the requirements of hardware layers, and coordinate inter-operator tTile configurations and transformations for holistic optimizations. Finally, the entire tTile-graph is scheduled as a data pipeline where tTiles of a tTile-operator node move up and down on the hardware hierarchy and are passed cross the edge to the successor tTileoperator node.

The scheduling space of the tTile-graph becomes much larger because tTile opens another dimension (i.e., tensor transformation) in DNN computation scheduling. Furthermore, the tTile transformations introduce a new trade-off between memory footprint efficiency and latency efficiency, which brings more complexities and challenges in scheduling. Take the MatMul of a FP16 tensor and a NF4 tensor on NVIDIA GPU as an example, it requires to convert the NF4 type to FP16 due to the hardware support limitation. This conversion should be finished before the Transform-Load from L1 to L0, and therefore can be scheduled to either L2 or L1. When the conversion is on L2, it will take more memory on L2 and L1, but it will not occupy the compute unit in later tTile movement from L2 to L1 and to L0. When the conversion is on L1, it will save memory on L2 and save the memory bandwidth of L2, but it will occupy the compute unit for the type conversion. When the operator is bounded by the compute unit, the previous option can achieve lower latency but more memory footprint. When the operator is bounded by the memory IO, the latter one can achieve better performance on both latency and memory footprint. Additionally, as the convert is only required to be finished before the Transform-Load from L1 to L0, this convert can be fused into the previous operator for execution to achieve better endto-end performance.

Algorithm 1: Hint-based layer-wise scheduling   
Data: g: tTile-graph; D: tTile-device   
Result: g<sub>ret</sub> : scheduled tTile-graph   
1 Function GetDeviceHint(g, D):   
2 D = SelectDeviceConfig(g, D);   
3 HintShape = None, HintGranularity = None;   
4 for layer ∈ D.layers do   
5 HintGranularity = LCM(HintGranularity, layer.tTile.type);   
6 for layer ∈ D.layers do   
7 layer.tTile = convert(layer.tTile, HintGranularity);   
8 HintShape = LCM(HintShape, layer.tTile.shape);   
9 for layer ∈ D.layers do   
10 layer.tTile.shape = HintShape;   
11 return D;   
12 Function ScheduleTransform(op, $D , l _ { i d } ) \colon$   
13 tTile<sub>h</sub> = op.tTile[l<sub>id</sub>-1];   
14 tTile<sub>l</sub> = op.tTile[l<sub>id</sub> ];   
15 ScheduleSlice(tTile<sub>l</sub> , tTile<sub>h</sub>);   
16 if LCM(tTile .shape, tTile .shape) ̸= tTile .shape then   
17 SchedulePad(tTile , tTile , D);   
18 if tTile<sub>l</sub> .type ̸= tTile<sub>h</sub>.type then   
19 ScheduleConvert(tTile , tTile , D);   
20 if nBits(tTile .shape[-1]) ̸= nBits(D.layers[l ].shape[-1]) then   
21 ScheduleMap(tTile<sub>l</sub> , tTile<sub>h</sub>, D);   
22 return op.transform[l<sub>id</sub>-1];   
23 Function ScheduleConnectedGraph(g, D):   
24 D = GetDeviceHint(g, D);   
25 for $l _ { i d }$ in length(D.layers) do   
26 for op ∈ g[l<sub>id</sub>] do   
27 op.tTile[l ] = ScheduleTiling(op,D,l );   
28 if l > 0 then   
29 op.transform[l ] = ScheduleTransform(op,D,l );   
30 g = ProfileAndSelect(g);   
31 return g;   
32 Function Schedule(g,D):   
33 g = ExtractConnectedGraph(g, D);   
34 for g<sub>conn</sub> ∈ g do   
35 g<sub>conn</sub> = ScheduleConnectedGraph(g<sub>conn</sub>, D);   
36 return g;

Given such a large scheduling space, LADDER provides a latency-oriented policy that targets at minimizing the endto-end latency. Specifically, LADDER proposes a layer-wise scheduling policy based on hardware-awareness: a lowerlayer memory provides the preferred data access granularity as a hint represented as a tTile, and the upper layer decides the optimal compute granularity by aligning with this tTile represented granularity with transformations. To reduce the large scheduling space and schedule a proper plan within reasonable time, LADDER plays heuristics based on our observations.

Scheduling policy. Algorithm 1 describes the hint-based layer-wise scheduling policy. It takes a DNN model g represented as a tTile-graph and the hardware specifications represented as a tTile-device D, and returns the scheduled tTilegraph g<sub>ret</sub>. Initially, this policy schedules the graph into subgraphs (line 33). Each sub-graph represents as a computation pipeline that loads tTiles from the lowest memory layer to the core and then stores the results to the lowest memory layer. A sub-graph could be a tTile-operator or a group of tTileoperators that can be fused. The ExtractConnectedGraph can leverage existing DNN compiler work [13, 43].

Given a sub-graph, it first infers the hints from the hardware. Specifically, it first selects the proper hardware configurations (e.g., the compute cores) (line 2), which prefers the bit-nearest tType supported by the hardware. Because numeric types of more bits usually require more transistors to implement the hardware instructions [] and usually result in lower performance. For example, in NVIDIA A100 GPU, the NF4 type can be converted to FP16 or FP32 for processing, and LADDER will select the FP16 core (312 TFlops) rather than FP32 (19.5 TFlops). Then it finds the aligned granularity and shape for each hardware layer by bit-alignment, and configures the hints (line 1-11). Take the NVIDIA A100 as an example (Figure 5(b)), the HintGranularity is 16B required by ldmatrix and the HintShape is [4,8], where the inner dimension is 128B and aligns with the 32B transaction of global memory and the 128B transaction of shared memory. Then, the policy schedules this sub-graph from the top layer (i.e., core) to the bottom layer (i.e., DRAM) layer by layer (line 25-29). In each layer, the policy first schedules the tTile-operator tiling via ScheduleTiling with hint (line 27), and then schedules the tTile transformation (line 29). If the ScheduleTiling (line 27) schedules the operator tiling as multiple of [4,8] with 16B, the later ScheduleTransform can align this scheduling with the tTile-device. Additionally, the ScheduleTiling can leverage existing tensor compilers [13,52,57]. In ScheduleTransform, the policy will check the alignment of both shape and type with the tTile-device, and schedule corresponding transformations to align tTiles (line 12-22). There may be some candidates after the scheduling, which will be profiled and returned the best (line 30).

ScheduleMap. The map\_func in scheduling the map transformation is non-trivial. LADDER proposes a method to infer the map\_func, i.e., mapping the elements in the tTile to the required transaction size in row-major order. Figure 5(e) shows an example: at the granularity of 16B, to map the shape[16,2] in L0 to the required shape[8] in L1, elements are flatten in row-major order, resulting in shape[4,8]. map can also support other map\_funcs.

This scheduling policy is not guaranteed as optimal. However, as shown in §5, this scheduling policy can already outperform state-of-the-arts and enable efficient low-precision DNN computing on GPUs. We also hope that this optimization space from the proposed scheduling mechanism could be further explored by future research on more advanced scheduling policies.

## 4 Implementation

LADDER is implemented by about 5K lines of code, including Python and C++, based on open-source DNN compilers: TVM [13], Welder [43], and Roller [57]. LADDER modifies TVM for implementing kernel schedules and generating kernel code, while Roller is leveraged to infer efficient tTile configurations. Welder is the state-of-the-art DNN compiler that can holistically optimize DNN models, and is leveraged for end-to-end graph optimizations.

The input of LADDER is a PyTorch program. For PyTorch built-in data types, LADDER does not require any modifications on the DNN model program. Additionally, for new data types that PyTorch does not support, LADDER extends the Py-Torch with custom operators for expressing tensor expressions on the user-defined data types. Given the PyTorch program, LADDER exports it to an ONNX graph. LADDER also extends ONNX to represent computation on new data types, where the tType-annotated tensor expression is saved in the attribute of an ONNX graph node. With the exported ONNX graph and the tTile-based specification file of the targeted hardware accelerator, LADDER automatically converts the ONNX graph into the tTile-graph and performs the scheduling. Then, LADDER generates the device code for the targeted hardware accelerator.

We implemented LADDER for NVIDIA GPUs and AMD GPUs, recognizing their widespread use as the most popular accelerators for DNNs. In the rest of this section, we describe the LADDER implementation on NVIDIA GPUs in detail and briefly describe the implementation on AMD GPUs. Additionally, LADDER can be ported to new hardware instructions (e.g., FP8 tensor cores in the latest Hopper GPUs) and other hardware accelerators (e.g., Graphcore IPU) if they align with the tTile-based hardware abstraction and provide programming interfaces of loading and storing data on the hardware hierarchy.

## 4.1 LADDER on NVIDIA CUDA GPUs

## 4.1.1 tType and tTile

LADDER has implemented the tTypes for common data types, e.g., FP32, FP16, INT8, FP8, MXFP, INT4, NF4, INT1.

A GPU is a single instruction multiple threads (SIMT) architecture, and it prefers a group of threads process the same instruction on different data. Therefore, LADDER separately stores the elements and each of the metadata in the tTile. Figure 7 shows the storage of a MXFP8 tTile of shape[32,32] on NVIDIA GPU. The elements are stored in an array, while the shared scaling factors are stored in another array. To access a tTile, consecutive threads process consecutive elements, resulting in coalesced accesses.

<table><tr><td rowspan=1 colspan=1> $\underline { { \mathsf { E } _ { 0 , 0 - 1 5 } } }$ 1</td><td rowspan=1 colspan=1> $\underline { { \mathsf { E } _ { 0 , 1 6 - 3 1 } } }$ </td><td rowspan=1 colspan=1> $\underline { { \mathsf { E } } } _ { 1 , 0 - 1 5 }$ 1</td><td rowspan=1 colspan=1> $\underline { { \mathsf { E } } } _ { 1 , 1 6 - 3 1 }$ </td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1> $\underline { { \mathsf { E } _ { 3 1 , 0 - 1 5 } } }$ </td><td rowspan=1 colspan=1> $\underline { { \mathsf { E } _ { 3 1 , 1 6 - 3 1 } } }$ </td></tr><tr><td rowspan=2 colspan=1> $S _ { 0 - 1 5 , 0 }$ </td><td rowspan=2 colspan=1> $\overline { { \mathsf { S } _ { 1 6 - 3 1 , 0 } } }$ </td><td></td><td></td><td></td><td></td><td></td></tr><tr><td rowspan=1 colspan=5></td></tr></table>

Figure 7: The storage of a MXFP8 tTile of shape[32, 32] on NVIDIA GPU. E: elements. S: shared scaling in metadata.

Note that, there may be some data types that the nElemBits is not 2<sup>n</sup>, e.g., 3-bit [22]. To support these data types, LADDER stores at the granularity of 4B due to the GPU specifications, e.g., 10 3-bit value can be stored in a 4B (32-bit) granularity.

## 4.1.2 Optimizing Code Generation with PTX Instruction

NVIDIA does not provides the assembly instructions for programming. Instead, NVIDIA introduces the Parallel-Thread-Execution (PTX) as a low-level virtual machine for NVIDIA GPUs, where the ISA (Instruction Set Architecture) on the PTX virtual machine can be considered as the instruction level APIs for NVIDIA GPUs [8]. CUDA C++ code is first compiled to the PTX code and then compiled to the machine code for execution. CUDA provides both the C++ APIs and the PTX APIs for some units. For example, the tensor cores provides both the WMMA C++ APIs and the MMA PTX APIs, where a WMMA API is compiled as a group of MMA instructions by the nvcc compiler. The MMA PTX APIs have more flexibility and better performance than the WMMA C++ APIs. LADDER uses the MMA PTX APIs for codegen on tensor cores, and uses cp.async instructions for the new asynchronous memory copy feature on Ampere GPUs [3]. Additionally, we observed converting low-bit integers (e.g., INT4) to floats (e.g., FP16) may introduce significant overheads. LADDER implements the conversion of integers of lower than 4 bits with the LOP3 instruction [8]. We modified the code generation module in TVM to implement these optimizations.

## 4.2 LADDER on AMD ROCm GPUs

AMD GPUs are similar to NVIDIA GPUs, which also have a hardware hierarchy of global memory shared by all CUs, local data store in each CU (similar to the shared memory), registers, and cores. Therefore, similar to NVIDIA GPUs, an AMD GPU can be abstracted as a four-layer tTile-device with different tTile configurations. ROCm provides the HIP programming model [1] for AMD GPUs, which is similar to CUDA’s functionality and supports most CUDA statements. We implemented a new code generation backend for HIP in TVM to support AMD ROCm GPUs. Additionally, we use the

MFMA (Matrix Fused-Multiply Add) ISA-level APIs to utilize the matrix core (the equivalent of the NVIDIA tensor core).

## 5 Evaluation

## 5.1 Evaluation Setup

Hardware platforms. We evaluate LADDER on a diverse range of GPUs from both NVIDIA and AMD to ensure a comprehensive assessment of performance across different hardware ecosystems. Our evaluation comprises three high-performance NVIDIA GPUs: Tesla V100 (16GB), A100 (80GB), and RTX A6000 (48GB), utilizing the CUDA toolkit version 12.1 for optimal performance. We extend to the AMD ecosystem with the inclusion of the AMD Instinct MI250 GPU (128GB), utilizing the ROCm toolkit version 5.7.0. The operating systems remain consistent, utilizing Ubuntu 20.04. DNN models. We evaluate the effectiveness of LADDER by benchmarking the inference on a suite of state-of-the-art DNN models that span various domains and architectures. These models encompass large language models, such as LLAMA-70B [45] and BLOOM-176B [47], computer vision models, including ResNet-50 [24], ShuffleNet-V2 [34], and ViT-Base [19], as well as audio models like transducer Conformerl [23]. The data type configurations used in these models are all from state-of-the-art research literature and have been evaluated by the deep learning community. LADDER follows these configurations and does not introduce additional model quality loss. The data type configurations, representing both weights and activations and denoted as $W _ { \mathrm { t y p e } } A _ { \mathrm { t y p e } }$ , for the evaluated models are detailed below:

• LLAMA-70B and BLOOM-176B: Evaluated with data type configurations of $W _ { \mathrm { F P 1 6 } } A _ { \mathrm { F P 1 6 } }$ [45, 47], W<sub>INT4</sub>A<sub>FP16</sub> [22, 31], W<sub>NF4</sub>A<sub>FP16</sub> [15], W<sub>FP8</sub>A<sub>FP8</sub> [37], W A [41], and W A [46].

• ResNet-50: Evaluated with data type configurations of W A [24], W A [37], W A [41], and W<sub>INT1</sub>A<sub>INT4</sub> [25].

• ShuffleNet-V2: Evaluated with data type configurations of W<sub>FP16</sub>A<sub>FP16</sub> [34] and W<sub>FP8</sub>A<sub>FP8</sub> [42].

• ViT-Base: Evaluated with data type configurations of W<sub>FP16</sub>A<sub>FP16</sub> [19], W<sub>FP8</sub>A<sub>FP8</sub> [27], and W<sub>INT4</sub>A<sub>INT4</sub> [29].

• Conformer-L: Evaluated with data type configurations of W<sub>FP16</sub>A<sub>FP16</sub> [23], W<sub>INT8</sub>A<sub>INT4</sub> [18], and W<sub>INT4</sub>A<sub>INT4</sub> [18].

We configure various batch size (BS) and sequence length (SEQ) settings to cover diverse deployment scenarios. For large language models such as LLAMA-70B and BLOOM-176B, we conduct tests with (BS, SEQ) settings of (1, 1), (32, 1), and (1, 4096) to comprehensively represent online and offline inference scenarios, as well as pre-fill and decoding stages. Additionally, models like ResNet-50, ShuffleNet-V2, ViT-Base, and Conformer-L are evaluated with batch sizes of both 1 and 128 to assess performance across online and offline inference scenarios.

![](images/2e238b503aeeb34bb6dd2c92f51838f69786f63ffdd6021c3950096249d62b25.jpg)  
Figure 8: End-to-end performance on the NVIDIA A100 GPU.

![](images/d15f54c0f1bdebd3661fba0d511b0e3ce9009a3aa9601b422cc81695e0c16ace.jpg)  
Figure 9: End-to-end performance on the NVIDIA V100 GPU.

Baselines. We compare LADDER against various wellestablished compilers and frameworks across different GPU platforms. For NVIDIA GPUs, we include comparisons with Welder [43], PyTorch-Inductor [38], ONNXRuntime [7], Ten sorRT [9], AMOS [56], TensorIR [21], vLLM [28], vLLM-W<sub>INT4</sub>A<sub>FP16</sub> (the 4-bit quantized model support in vLLM) [28]. On AMD GPUs, we compare LADDER with Welder [43], PyTorch-Inductor [38], ONNXRuntime [7] and TensorIR [21]. To harness the MatrixCore capabilities on ROCm devices, we have integrated MIOpen and rocBLAS into Welder, and we have also enhanced TensorIR with rocWMMA Auto Tensorize support. For operator benchmarks, LADDER is evaluated against cuBLAS [4], CUTLASS [6], vLLM [28], cuDNN [5], AMOS [56] and TensorIR [21].

## 5.2 Evaluation on NVIDIA GPUs

## 5.2.1 End-to-End Performance

Inference latency. Our inference latency evaluation targets the previously detailed DNN models, executed on the Tesla A100, V100, and RTX A6000 GPUs. For large language models, such as LLAMA-70B and BLOOM-176B, due to GPU memory constraints, we evaluate the inference latency using one decoder layer of these models, which serves as a proxy for the full model’s performance because each layer is the same and the latency is linear with the number of layers.

Figure 8 summarizes the inference latency results on the A100 GPU. In the data type configuration of W<sub>FP16</sub>A<sub>FP16</sub>, LADDER achieves notable performance enhancements. Compared to Welder, we report an average speedups of 1.0×, 1.2×, 2.0×, 1.2×, 1.1×, and 1.4× for LLAMA, BLOOM, ResNet, ShuffleNet, Conformer, and ViT, respectively. The reason is because Welder leverages Roller [57], cuBLAS [4] and CUT-LASS [6] for kernel generations and suffers from kernel performance issues like shared memory bank conflicts, especially in ResNet where Conv2D operations introduce more irregular shapes. LADDER can achieve higher efficiency by resolving these kernel performance issues with tensor transformation scheduling, e.g., 1.1 ms and 7.6 ms latency on BS1 and BS128 of ResNet. In the data type configuration of W<sub>INT4</sub>A<sub>FP16</sub> which is widely used in LLMs, LADDER achieves a remarkable 2.3× speedup on average over vLLM. Moreover, LADDER exhibits robust versatility by supporting custom data types not traditionally accommodated by other systems. For instance, in the case of W<sub>INT1</sub>A<sub>INT8</sub> configuration, LADDER achieves an impressive speedup of up to 10× relative to Welder on one layer of BLOOM-176B-BS1SEQ1 with 0.32 ms latency.

Our inference latency evaluation extends to the Tesla V100 and RTX A6000 GPUs, with results shown in Figures 9 and Figure 10. The results on these platforms align closely with those observed on the A100. It is important to note that the V100, equipped with 16GB of memory, encounters limitations when handling even a single decoder layer of the BLOOM model, resulting in out-of-memory errors. In terms of performance gains, with the $W _ { \mathrm { F P 1 6 } } A _ { \mathrm { F P 1 6 } }$ configuration, LADDER delivers an average speedup of 1.1× on the V100 and 1.2× on the A6000, compared to Welder on both platforms. With the $W _ { \mathrm { I N T } 4 } A _ { \mathrm { F P 1 6 } }$ configuration, LADDER achieves an average speedup of 2.0× compared to vLLM on the A6000 GPUs, and also enables effective $W _ { \mathrm { I N T } 4 } A _ { \mathrm { F P 1 6 } }$ inference on V100 GPUs. In scenarios utilizing the W<sub>INT1</sub>A<sub>INT8</sub> configuration, LADDER reaches up to 13.3× speedup on the V100 and 14.6× speedup on the A6000, compared to Welder.

![](images/ecd6eb5cd28136310ee4491be48fc4a09436ca7c65b706abef4ed3801361aaa8.jpg)  
Figure 10: End-to-end performance on the NVIDIA RTX A6000 GPU.

![](images/a16ac6ae74154618fc87975df7a04db5ce52375802aef84c7a9d12deee4db1dc.jpg)  
Figure 11: Memory usage of LLM inference on the NVIDIA A100 GPU across varying data type configurations.

Memory usage. Employing reduced-precision data types is a critical strategy for alleviating the substantial memory requirements of large language models (LLMs). To quantify the benefits of this approach, we conduct a thorough investigation of memory usage across various data type configurations during LLM inference on the A100 GPU. The results are shown in Figure 11, which illustrates a near-linear decrease in memory usage corresponding to the reduction in bit width. This trend is particularly pronounced during the decoding phase with a sequence length of 1, highlighting the advantages of precision scaling in the memory-intensive decoding stage of inference. In the most extreme scenario, employing a weight precision of 1-bit and activation precision of 8-bit (W<sub>INT1</sub>A<sub>INT8</sub>), we observe substantial memory savings. Specifically, when compared to the full precision $( W _ { \mathrm { F P 1 6 } } A _ { \mathrm { F P 1 6 } } )$ configuration, the memory footprint for LLAMA model inference is reduced by 74%, 74%, and 24% across three different batch size and sequence length combinations, respectively. For the BLOOM model, the memory footprint is reduced by 85%, 85%, and 6% for the corresponding settings.

<table><tr><td>Model (BS)</td><td>AMOS</td><td>TensorIR</td><td>Welder</td><td>LADDER</td></tr><tr><td>ResNet (1)</td><td>3852</td><td>156</td><td>11</td><td>31</td></tr><tr><td>ResNet (128)</td><td>2191</td><td>836</td><td>18</td><td>44</td></tr><tr><td>ShuffleNet (1)</td><td>3328</td><td>128</td><td>13</td><td>17</td></tr><tr><td>ShuffleNet (128)</td><td>3121</td><td>400</td><td>12</td><td>29</td></tr></table>

Table 2: Compilation time (in minutes) comparison of end-toend models on NVIDIA A100 GPU.

Compilation time. To assess the efficiency of our system, we present a comparative analysis of compilation times in Table 2. Our evaluation compares LADDER against other prominent systems: AMOS, TensorIR, and Welder. The compilation times are measured for the end-to-end compilation of two representative neural network models, ResNet and ShuffleNet, with different batch sizes (1 and 128) on an NVIDIA A100 GPU. The results highlight that on average, LADDER demonstrates a significant reduction in compilation time compared to both AMOS and TensorIR. Notably, LADDER is an order of magnitude faster than TensorIR, and two orders of magnitude faster than AMOS. As LADDER enables supporting low precision arithmetic through tensor transformation and thus, inherently, a broader schedule space. While it allows LADDER to capitalize on the performance benefits of low-precision arithmetic, it also imposes additional overhead during the compilation process. Consequently, LADDER exhibits slightly higher compilation times compared to Welder.

## 5.2.2 Operator Benchmark

To assess kernel performance within LADDER, we constructed an operator benchmark incorporating commonly utilized operators from the LLAMA and ResNet models. The benchmark is composed of six matrix multiplication (Mat-Mul) operators, labeled M0-M5, and eight 2D convolution (Conv2d) operators, labeled C0-C7. We tested each operator under a variety of data type configurations, including W<sub>FP16</sub>A<sub>FP16</sub>, W<sub>INT4</sub>A<sub>FP16</sub>, W<sub>NF4</sub>A<sub>FP16</sub>, W<sub>FP8</sub>A<sub>FP16</sub>, W<sub>INT1</sub>A<sub>INT8</sub>, W<sub>MXFP8</sub>A<sub>MXFP8</sub>, and W<sub>INT4</sub>A<sub>INT4</sub>. All experiments were executed on an NVIDIA A100 GPU to ensure consistency and reliability in performance evaluation. As depicted in Figure 12, LADDER demonstrates optimal performance with the $W _ { \mathrm { F P 1 6 } } A _ { \mathrm { F P 1 6 } }$ configuration. Transitioning to $W _ { \mathrm { I N T } 4 } A _ { \mathrm { F P 1 6 } } .$ LADDER achieves an average speedup of 1.8×, while the W<sub>INT1</sub>A<sub>INT8</sub> configuration enables an even further average speedup of 4.5×.

![](images/4e915d6b55f8718d4392b7a5a1f0c8dda60dd86fce4adbf4ee943a240d7ca109.jpg)  
Figure 12: Operator benchmark on NVIDIA A100 GPU.

![](images/8551844c34951599364de2ed9c818bdde83de007e8e3a81a96afeda7b58ab081.jpg)  
Figure 13: Operator benchmark on NVIDIA RTX 4090 GPU.

The Ada Lovelace, Hopper and Blackwell GPUs support W<sub>FP8</sub>A<sub>FP8</sub> tensor core. We also conducted the operator benchmark on a NVIDIA RTX 4090 GPU with CUDA 12.4 to evaluate the hardware-supported W<sub>FP</sub> A<sub>FP</sub> performance. Figure 13 shows the results. For W<sub>FP8\_E4M3</sub>A<sub>FP8\_E4M3</sub>, LAD-DER outperforms cuBLAS and achieves comparable performance over CUTLASS. For W<sub>FP8\_E5M2</sub>A<sub>FP8\_E5M2</sub>, LADDER achieves comparable performance over CUTLASS, while cuBLAS does not support this case. RTX 4090 only enables the $W _ { F P 8 } A _ { F P 8 }$ with FP32 accumulation which has the same theoretical performance as $W _ { F P 1 6 } A _ { F P 1 6 }$ . Therefore, cuBLAS, CUTLASS and LADDER of $W _ { F P 8 } A _ { F P 8 }$ is similar to that of $W _ { F P 1 6 } A _ { F P 1 6 }$ on large matrices like M2 and M5. Although $W _ { F P 8 } A _ { F P 8 }$ with FP16 accumulation has double theoretical performance, it is not exposed by NVIDIA currently. LAD-DER achieves higher speedup on data types like W<sub>NF4</sub>A<sub>FP16</sub> and W A than those on A100, because RTX 4090 has more powerful cores for transforming data types.

## 5.2.3 Optimization Breakdown

Figure 14 illustrates the step-by-step optimizations LADDER applied to the LLAMA-70B model’s kernels for both single (BS1 SEQ1) and large batch sequences (BS1 SEQ4096)

![](images/fd5c0eef8c7cb0bad8c167187c471c1e1b87fafe64acd9a39ed9e2cace0c0ec0.jpg)

![](images/eeaa11fe4eb122bfc21e53a23ae41b72c0e8d0775590e879b0c30e03dcc005cd.jpg)  
Figure 14: Optimization breakdown

![](images/e03e5622d1fd9569beb8280343acefe5b82537b2ba1d5e1c8d3c4e82a18cdb34.jpg)  
Figure 15: Scaling the bit width of weight and activation.

across different data formats. Tile-aware kernel transformation led to smoother data handling and a 2.0× speed boost over the Roller baseline, also enabling support for various data types. PTX-level optimizations reduced GPU memory load, and with advanced control over tensor operations and layout, LADDER achieved a further up to 1.7× speedup. A comprehensive scheduling strategy yielded a up to 2.5× speedup, especially benefiting memory-constrained types like MXFP8, by optimizing transformations. Overall, LADDER’s optimizations enhance computational efficiency and adaptability, delivering marked performance gains across multiple operations.

## 5.2.4 Scaling Bit Width

Leveraging the versatile capabilities of LADDER, we are able to support a wide range of data types with arbitrary bit widths for both weights and activations. To thoroughly evaluate the performance implications of precision scaling, we conducted experiments across data type settings that progressively decrease bit widths. Our evaluation encompasses end-to-end performance as well as individual operator performance across two distinct batch size and sequence length configurations. The experimental outcomes are detailed in Figure 15. As we scale down the bit widths of W and A, we observe a corresponding escalation in speedup, reflecting the efficiency gains of lower precision arithmetic. In decoding scenarios with sequence length of 1, which are memory-bound, our experiments show a clear speedup increase with reduced W bit width (from W<sub>INT4</sub>A<sub>INT4</sub> to W<sub>INT2</sub>A<sub>INT4</sub>, to W<sub>INT1</sub>A<sub>INT4</sub>). However, during encoding at sequence length of 4096, which is compute-bound, speedup remains unchanged across these configurations due to the reliance on higher-precision computations in mixed-precision operations.

![](images/955be9655ada6ebcdc22b6bca6347913e0e6a481b7cee6b1ce607731b289704d.jpg)  
Figure 16: PPL on WikiText-2 (↓) and latency (ms) of decoding single token on A100 for different low-precision methods on LLMs. G64 of W<sub>INT2</sub>A<sub>FP16</sub> indicates a group-wise scaling of 64 elements. LLAMA2-70B uses pipeline parallelism.

## 5.2.5 Efficiency and Accuracy of Low-Precision LLMs

Low-precision computing focuses on both model quality and model efficiency, thus there is usually an efficiency-accuracy trade-off in designing low-precision models. We take LLMs (i.e., LLAMA2-3B, LLAMA2-7B, LLAMA2-13B and LLAMA2-70B) as the example to evaluate both the efficiency and the accuracy of state-of-the-art low-precision methods. Specifically, we evaluated PTQ for W<sub>FP8\_E4M3</sub>A<sub>FP8\_E4M3</sub> [2, 37], GPTQ for $W _ { I N T 4 } A _ { F P 1 6 }$ [22], PTQ for W<sub>NF4</sub>A<sub>FP16</sub> [16], BitDistiller for W<sub>INT2</sub>A<sub>FP16</sub> [20], OneBit for W<sub>INT1</sub>A<sub>FP16</sub> [49], and BitNet-b1.58 for $W _ { I N T 2 } A _ { I N T 8 }$ [35]. Both PTQ and GPTQ are post-training quantization methods, which does not include model training. BitDistiller and OneBit are quantizationaware training methods, leveraging distillation to achieve 2-bit and 1-bit weight quantization. BitNet-b1.58 trains LLMs from scratch to achieve ternary weights represented in $W _ { I N T 2 } A _ { I N T 8 } .$

Figure 16 shows the perplexity (PPL) on WikiText-2 and the latency of decoding single token on A100. Note that the lower PPL indicates the better model quality. The PPL of W<sub>INT4</sub>A<sub>FP16</sub>, W<sub>NF4</sub>A<sub>FP16</sub> is reported by AFPQ [51]. The PPL of $W _ { I N T 1 } A _ { F P 1 6 }$ is reported by OneBit [49]. The PPL of W<sub>FP16</sub>A<sub>FP16</sub> on LLAMA2-3B is reported by BitNetb1.58 [35]. The PPL of other models are evaluated with open-sourced model checkpoints and open-sourced implementations. $W _ { F P 8 \_ E 4 M 3 } A _ { F P 8 \_ E 4 M 3 } , W _ { N F 4 } A _ { F P 1 6 }$ and $W _ { I N T 4 } A _ { F P 1 6 }$ show little affects on PPL, while achieve $1 . 6 { \times } , 1 . 7 { \times } , 2 . 5 { \times }$ on average, respectively. Quantizing LLMs to 2-bit weights with PTQ and GPTQ will result in NaN PPL [20,49], while BitDistiller and OneBit leverage distillation to achieve stable results in 2-bit and 1-bit quantization. However, the group-wise scaling introduces extra computation cost to $W _ { I N T 2 } A _ { F P 1 6 } – \mathrm { G } 6 4$ resulting in similar speedup as $W _ { I N T 4 } A _ { F P 1 6 }$

It is noticeable that BitNet-b1.58 achieves even better PPL with 1.8× speedup on the LLAMA2-3B configuration, when compared to the $W _ { F P 1 6 } A _ { F P 1 6 }$ model trained on the same dataset with same tokens [35]. This speedup does not achieve the theoretical speedup because the LLAMA2-3B is too small to saturate the GPU. We further evaluated BitNetb1. $. 5 8 ^ { \circ } \mathrm { s } W _ { I N T 2 } A _ { I N T 8 }$ on the LLAMA2-70B configuration and achieved 4.6× speedup over $W _ { F P 1 6 } A _ { F P 1 6 }$ , thus BitNet-b1.58 shows a good potential on both accuracy and efficiency.

When comparing across different model configurations, the model size has significant impact on both accuracy and efficiency. It is noticeable that LLAMA2-13B with W<sub>INT4</sub>A<sub>FP16</sub> achieved better performance than LLAMA2-7B with $W _ { F P 1 6 } A _ { F P 1 6 }$ on both accuracy and efficiency, and the quantized LLAMA2-7B models also outperform LLAMA2- 3B with W<sub>FP16</sub>A<sub>FP16</sub> on both accuracy and efficiency. This shows the power of low-precision computing.

The community is actively exploring low-precision computing, and we hope LADDER can help researchers to explore this direction by providing feedback on efficiency.

## 5.3 Evaluation on AMD GPUs

We evaluate the efficient LADDER on AMD Instinct MI250 GPU by comparing it with Welder, PyTorch-Inductor and ONNXRuntime. Figure 17 shows the end-to-end performance of 6 models. In the data type of W A , LADDER achieves an average 2.1×, 2.35×, 1.5×, 10.5×, 1.6×, and 1.5× speedup over Welder for LLAMA, BLOOM, ResNet, ShuffleNet, Conformer, and ViT, respectively. Welder does not perform well on ShuffleNet because it leverages rocBLAS and MIOpen for matrix core and thus breaks fusion opportunities. LADDER not only generates efficient computing kernel for matrix core but also enables more fusion opportunities, resulting in 14.1× speedup over Welder on ShuffleNet-BS1 with 0.43 ms latency. In the data type configuration of W<sub>INT4</sub>A<sub>FP16</sub> for LLMs, LADDER achieves up to 3.8× speedup on LLAMA with 0.73 ms latency on BS1SEQ1 and 4.5× speedup on BLOOM with 1.75 ms latency on BS1SEQ1 over Welder.

## 6 Discussion

LADDER’s current implementation mainly focuses on model inference. We discuss some LADDER’s limitations and future work in this section.

Multi-GPU serving. Multiple GPUs are required to deploying some large-scale models like BLOOM-176B and LLAMA2-70B, becuase these models cannot fit into a single GPU. Multi-GPU support is complementary with LADDER. LADDER focuses on supporting low-precision computing on a hardware accelerator. Multi-GPU frameworks [28, 30, 32, 53] focus on partitioning model and scheduling parallel computation across multiple GPUs. LADDER can collaborate with multi-GPU frameworks to enable parallel computation for low-precision models on multiple GPUs that multi-GPU frameworks partition a model and schedule the partitioned computation to LADDER on a device for execution. We leave integrating LADDER with multi-GPU frameworks to our future work.

Low-precision training. LADDER’s design is not limited to inference. Both training and inference of low-precision models require low-precision support of system and hardware. And the backward computation in training is similar to the forward computation. Low-precision model training can achieve gains from: 1) leveraging more efficient low-precision computation units, e.g., $W _ { I N T 8 } A _ { I N T 8 }$ tensor core supported on A100 has 2× throughput than that of $W _ { F P 1 6 } A _ { F P 1 6 } .$ , while $W _ { I N T 4 } A _ { I N T 4 }$ tensor core has 4×; and 2) less memory footprint from low-precision model representation enabling larger batch sizes which may improve the hardware utilization. We leave low-precision training to our future work.

![](images/605361883a158b020dfd0b39c7bba2cfb667382fb572e56dc8b569a3e58da2a3.jpg)  
Figure 17: End-to-end performance on AMD Instinct MI250 GPU.

## 7 Related Work

Deep learning compilers and frameworks. Most existing deep learning compilers, such as [10, 13, 33, 38, 43, 50, 52, 54, 57], focus on operator or model computation optimizations for mainstream data types, e.g., FP16 or FP32, with little emphasis on low-precision data types. However, many optimizations are complementary with low-precision computing, for example, Roller [57] is leveraged to infer efficient tTile configurations, and Welder [43] is leveraged for end-to-end graph optimization in LADDER. SparTA [55] treats model pruning and quantization as model sparsity to holistically optimize sparse model inference and training, and LADDER can provide efficient low-precision kernels to further improve the performance. AMOS [56] has optimized for TensorCore computation, covering FP16 and INT8 types, but it is specific to NVIDIA GPUs. In comparison, LADDER is the first compiler to optimize for general low-precision computations that support general custom data types on different GPUs. Deep learning libraries or frameworks like ONNXRuntime [7] and TensorRT [9] support some low-bit operators for inference scenarios, but their coverage is still limited due to the significant effort required to implement those combinatorial cases. Some recent compilers like Triton [44] and TensorIR [21] allow users to directly write the computation pipeline of a DNN operator, providing flexibility in specifying scheduling in each stage. However, these compilers mostly focus on computation scheduling and have little support in data scheduling for custom data types, which is the primary focus of LADDER. Model-specific low-precision optimization. Given the lacking efficient support of low-precision in existing compilers and frameworks, many works have conducted workloadspecific low-precision optimizations. For example, some quantization and model training on low-precision types are optimized for Large Language Models (LLMs) [22, 28, 31, 35, 41, 45–47]. Previous work like [23–25, 34, 42] optimizes other models like ShuffleNet, Conformer, etc., into FP8 or FP16 precision. In comparison, LADDER provides a mechanism to allow one to more easily implement custom data types and optimization policies. Thus, these optimization approaches are complementary to LADDER, as they can be implemented or automatically optimized in LADDER.

## 8 Conclusion

In conclusion, this paper introduces LADDER, the first deep learning compiler designed to optimize general low-precision computation on accelerators like GPUs. LADDER exposes a general type system (tType) and an extended tensor expression, enabling users to easily implement and express new data types in deep learning. It introduces a set of new tensor scheduling primitives to facilitate optimizations like tensor storage, access, and type conversions in a computing pipeline. The layer-wise hardware-aware optimization policy of LAD-DER navigates the complex transformation space, showcasing its capability to systematically support a wide array of low-bit precision custom data types. This enhances DNN computation performance on modern accelerators without requiring hardware modifications. This innovation empowers model designers to explore data type optimizations and offers hardware vendors a flexible solution to expand support for diverse precision formats.

## Acknowledgement

We thank anonymous reviewers and our anonymous shepherd for their extensive suggestions.

## References

[1] AMD ROCm Platform. https://github.com/ RadeonOpenCompute/ROCm.

[2] AutoFP8. https://github.com/neuralmagic/ AutoFP8.

[3] NVIDIA A100 Tensor Core GPU Architecture. https://images.nvidia.com/ aem-dam/en-zz/Solutions/data-center/ nvidia-ampere-architecture-whitepaper.pdf.

[4] NVIDIA cuBLAS. https://developer.nvidia. com/cublas.

[5] NVIDIA cuDNN. https://developer.nvidia.com/ cudnn.

[6] NVIDIA cutlass. https://github.com/NVIDIA/ cutlass.

[7] Onnx runtime. https://www.onnxruntime.ai.

[8] PTX ISA. https://docs.nvidia.com/cuda/ parallel-thread-execution/index.html.

[9] Tensorrt. https://github.com/NVIDIA/TensorRT.

[10] Jason Ansel, Edward Yang, Horace He, Natalia Gimelshein, Animesh Jain, Michael Voznesensky, Bin Bao, Peter Bell, David Berard, Evgeni Burovski, et al. Pytorch 2: Faster machine learning through dynamic python bytecode transformation and graph compilation. In Proceedings ofthe 29th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 2, pages 929– 947, 2024.

[11] Tom B. Brown, Benjamin Mann, Nick Ryder, Melanie Subbiah, Jared Kaplan, Prafulla Dhariwal, Arvind Neelakantan, Pranav Shyam, Girish Sastry, Amanda Askell, Sandhini Agarwal, Ariel Herbert-Voss, Gretchen Krueger, Tom Henighan, Rewon Child, Aditya Ramesh, Daniel M. Ziegler, Jeffrey Wu, Clemens Winter, Christopher Hesse, Mark Chen, Eric Sigler, Mateusz Litwin, Scott Gray, Benjamin Chess, Jack Clark, Christopher Berner, Sam McCandlish, Alec Radford, Ilya Sutskever, and Dario Amodei. Language models are few-shot learners. CoRR, abs/2005.14165, 2020.

[12] Jerry Chee, Yaohui Cai, Volodymyr Kuleshov, and Christopher De Sa. Quip: 2-bit quantization of large language models with guarantees. arXiv preprint arXiv:2307.13304, 2023.

[13] Tianqi Chen, Thierry Moreau, Ziheng Jiang, Haichen Shen, Eddie Q Yan, Leyuan Wang, Yuwei Hu, Luis

Ceze, Carlos Guestrin, and Arvind Krishnamurthy. Tvm: end-to-end optimization stack for deep learning. arXiv preprint arXiv:1802.04799, 11(20), 2018.

[14] Tim Dettmers, Mike Lewis, Younes Belkada, and Luke Zettlemoyer. Llm. int8 (): 8-bit matrix multiplication for transformers at scale. arXiv preprint arXiv:2208.07339, 2022.

[15] Tim Dettmers, Artidoro Pagnoni, Ari Holtzman, and Luke Zettlemoyer. Qlora: Efficient finetuning of quantized llms. arXiv preprint arXiv:2305.14314, 2023.

[16] Tim Dettmers and Luke Zettlemoyer. The case for 4-bit precision: k-bit inference scaling laws. In International Conference on Machine Learning, pages 7750–7774. PMLR, 2023.

[17] Jacob Devlin, Ming-Wei Chang, Kenton Lee, and Kristina Toutanova. BERT: pre-training of deep bidirectional transformers for language understanding. CoRR, abs/1810.04805, 2018.

[18] Shaojin Ding, Phoenix Meadowlark, Yanzhang He, Lukasz Lew, Shivani Agrawal, and Oleg Rybakov. 4-bit conformer with native quantization aware training for speech recognition. arXiv preprint arXiv:2203.15952, 2022.

[19] Alexey Dosovitskiy, Lucas Beyer, Alexander Kolesnikov, Dirk Weissenborn, Xiaohua Zhai, Thomas Unterthiner, Mostafa Dehghani, Matthias Minderer, Georg Heigold, Sylvain Gelly, et al. An image is worth 16x16 words: Transformers for image recognition at scale. arXiv preprint arXiv:2010.11929, 2020.

[20] Dayou Du, Yijia Zhang, Shijie Cao, Jiaqi Guo, Ting Cao, Xiaowen Chu, and Ningyi Xu. Bitdistiller: Unleashing the potential of sub-4-bit llms via self-distillation. arXiv preprint arXiv:2402.10631, 2024.

[21] Siyuan Feng, Bohan Hou, Hongyi Jin, Wuwei Lin, Junru Shao, Ruihang Lai, Zihao Ye, Lianmin Zheng, Cody Hao Yu, Yong Yu, et al. Tensorir: An abstraction for automatic tensorized program optimization. In Proceedings of the 28th ACM International Conference on Architectural Support for Programming Languages and Operating Systems, Volume 2, pages 804–817, 2023.

[22] Elias Frantar, Saleh Ashkboos, Torsten Hoefler, and Dan Alistarh. Gptq: Accurate post-training quantization for generative pre-trained transformers. arXiv preprint arXiv:2210.17323, 2022.

[23] Anmol Gulati, James Qin, Chung-Cheng Chiu, Niki Parmar, Yu Zhang, Jiahui Yu, Wei Han, Shibo Wang, Zhengdong Zhang, Yonghui Wu, et al. Conformer:

Convolution-augmented transformer for speech recogni tion. arXiv preprint arXiv:2005.08100, 2020.

[24] Kaiming He, Xiangyu Zhang, Shaoqing Ren, and Jian Sun. Deep residual learning for image recognition. In Proceedings of the IEEE conference on computer vision and pattern recognition, pages 770–778, 2016.

[25] Kun Huang, Bingbing Ni, and Xiaokang Yang. Efficient quantization for neural networks with binary weights and low bitwidth activations. In Proceedings of the AAAI Conference on Artificial Intelligence, volume 33, pages 3854–3861, 2019.

[26] Jared Kaplan, Sam McCandlish, Tom Henighan, Tom B. Brown, Benjamin Chess, Rewon Child, Scott Gray, Alec Radford, Jeffrey Wu, and Dario Amodei. Scaling laws for neural language models. CoRR, abs/2001.08361, 2020.

[27] Andrey Kuzmin, Mart Van Baalen, Yuwei Ren, Markus Nagel, Jorn Peters, and Tijmen Blankevoort. Fp8 quantization: The power of the exponent. Advances in Neural Information Processing Systems, 35:14651–14662, 2022.

[28] Woosuk Kwon, Zhuohan Li, Siyuan Zhuang, Ying Sheng, Lianmin Zheng, Cody Hao Yu, Joseph Gonzalez, Hao Zhang, and Ion Stoica. Efficient memory management for large language model serving with pagedattention. In Proceedings of the 29th Symposium on Operating Systems Principles, pages 611–626, 2023.

[29] Yanjing Li, Sheng Xu, Baochang Zhang, Xianbin Cao, Peng Gao, and Guodong Guo. Q-vit: Accurate and fully quantized low-bit vision transformer. Advances in Neural Information Processing Systems, 35:34451– 34463, 2022.

[30] Zhuohan Li, Lianmin Zheng, Yinmin Zhong, Vincent Liu, Ying Sheng, Xin Jin, Yanping Huang, Zhifeng Chen, Hao Zhang, Joseph E Gonzalez, et al. AlpaServe: Statistical multiplexing with model parallelism for deep learning serving. In 17th USENIX Symposium on Operating Systems Design and Implementation (OSDI 23), pages 663–679, 2023.

[31] Ji Lin, Jiaming Tang, Haotian Tang, Shang Yang, Xingyu Dang, and Song Han. Awq: Activation-aware weight quantization for llm compression and acceleration. arXiv preprint arXiv:2306.00978, 2023.

[32] Zhiqi Lin, Youshan Miao, Quanlu Zhang, Fan Yang, Yi Zhu, Cheng Li, Saeed Maleki, Xu Cao, Ning Shang, Yilei Yang, Weijiang Xu, Mao Yang, Lintao Zhang, and Lidong Zhou. nnScaler: Constraint-guided parallelization plan generation for deep learning training. In 18th

USENIX Symposium on Operating Systems Design and Implementation (OSDI 24). USENIX Association, 2024.

[33] Lingxiao Ma, Zhiqiang Xie, Zhi Yang, Jilong Xue, Youshan Miao, Wei Cui, Wenxiang Hu, Fan Yang, Lintao Zhang, and Lidong Zhou. Rammer: Enabling holistic deep learning compiler optimizations with rTasks. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 881–897, 2020.

[34] Ningning Ma, Xiangyu Zhang, Hai-Tao Zheng, and Jian Sun. Shufflenet v2: Practical guidelines for efficient cnn architecture design. In Proceedings of the European conference on computer vision (ECCV), pages 116–131, 2018.

[35] Shuming Ma, Hongyu Wang, Lingxiao Ma, Lei Wang, Wenhui Wang, Shaohan Huang, Li Dong, Ruiping Wang, Jilong Xue, and Furu Wei. The era of 1-bit llms: All large language models are in 1.58 bits. arXiv preprint arXiv:2402.17764, 2024.

[36] Paulius Micikevicius, Sharan Narang, Jonah Alben, Gregory Diamos, Erich Elsen, David Garcia, Boris Ginsburg, Michael Houston, Oleksii Kuchaiev, Ganesh Venkatesh, et al. Mixed precision training. In International Conference on Learning Representations, 2018.

[37] Paulius Micikevicius, Dusan Stosic, Neil Burgess, Marius Cornea, Pradeep Dubey, Richard Grisenthwaite, Sangwon Ha, Alexander Heinecke, Patrick Judd, John Kamalu, et al. Fp8 formats for deep learning. arXiv preprint arXiv:2209.05433, 2022.

[38] Adam Paszke, Sam Gross, Francisco Massa, Adam Lerer, James Bradbury, Gregory Chanan, Trevor Killeen, Zeming Lin, Natalia Gimelshein, Luca Antiga, et al. Py torch: An imperative style, high-performance deep learning library. Advances in neural information processing systems, 32, 2019.

[39] Houwen Peng, Kan Wu, Yixuan Wei, Guoshuai Zhao, Yuxiang Yang, Ze Liu, Yifan Xiong, Ziyue Yang, Bolin Ni, Jingcheng Hu, et al. Fp8-lm: Training fp8 large language models. arXiv preprint arXiv:2310.18313, 2023.

[40] Jonathan Ragan-Kelley, Connelly Barnes, Andrew Adams, Sylvain Paris, Frédo Durand, and Saman Amarasinghe. Halide: A language and compiler for optimizing parallelism, locality, and recomputation in image processing pipelines. In Proceedings of the 34th ACM SIGPLAN Conference on Programming Language Design and Implementation, PLDI ’13, pages 519–530, New York, NY, USA, 2013. ACM.

[41] Bita Darvish Rouhani, Ritchie Zhao, Ankit More, Mathew Hall, Alireza Khodamoradi, Summer Deng, Dhruv Choudhary, Marius Cornea, Eric Dellinger, Kristof Denolf, et al. Microscaling data formats for deep learning. arXiv preprint arXiv:2310.10537, 2023.

[42] Haihao Shen, Naveen Mellempudi, Xin He, Qun Gao, Chang Wang, and Mengni Wang. Efficient posttraining quantization with fp8 formats. arXiv preprint arXiv:2309.14592, 2023.

[43] Yining Shi, Zhi Yang, Jilong Xue, Lingxiao Ma, Yuqing Xia, Ziming Miao, Yuxiao Guo, Fan Yang, and Lidong Zhou. Welder: Scheduling deep learning memory access via tile-graph. In 17th USENIX Symposium on Operating Systems Design and Implementation (OSDI 23), pages 701–718, Boston, MA, July 2023. USENIX Association.

[44] Philippe Tillet, Hsiang-Tsung Kung, and David Cox. Triton: an intermediate language and compiler for tiled neural network computations. In Proceedings of the 3rd ACM SIGPLAN International Workshop on Machine Learning and Programming Languages, pages 10–19, 2019.

[45] Hugo Touvron, Louis Martin, Kevin Stone, Peter Albert, Amjad Almahairi, Yasmine Babaei, Nikolay Bashlykov, Soumya Batra, Prajjwal Bhargava, Shruti Bhosale, et al. Llama 2: Open foundation and fine-tuned chat models. arXiv preprint arXiv:2307.09288, 2023.

[46] Hongyu Wang, Shuming Ma, Li Dong, Shaohan Huang, Huaijie Wang, Lingxiao Ma, Fan Yang, Ruiping Wang, Yi Wu, and Furu Wei. Bitnet: Scaling 1-bit transformers for large language models. arXiv preprint arXiv:2310.11453, 2023.

[47] BigScience Workshop, Teven Le Scao, Angela Fan, Christopher Akiki, Ellie Pavlick, Suzana Ilic, Daniel´ Hesslow, Roman Castagné, Alexandra Sasha Luccioni, François Yvon, et al. Bloom: A 176b-parameter openaccess multilingual language model. arXiv preprint arXiv:2211.05100, 2022.

[48] Guangxuan Xiao, Ji Lin, Mickael Seznec, Hao Wu, Julien Demouth, and Song Han. Smoothquant: Accu rate and efficient post-training quantization for large language models. In International Conference on Machine Learning, pages 38087–38099. PMLR, 2023.

[49] Yuzhuang Xu, Xu Han, Zonghan Yang, Shuo Wang, Qingfu Zhu, Zhiyuan Liu, Weidong Liu, and Wanxiang Che. Onebit: Towards extremely low-bit large language models. arXiv preprint arXiv:2402.11295, 2024.

[50] Chen Zhang, Lingxiao Ma, Jilong Xue, Yining Shi, Ziming Miao, Fan Yang, Jidong Zhai, Zhi Yang, and Mao Yang. Cocktailer: Analyzing and optimizing dynamic control flow in deep learning. In 17th USENIX Symposium on Operating Systems Design and Implementation (OSDI 23), pages 681–699, 2023.

[51] Yijia Zhang, Sicheng Zhang, Shijie Cao, Dayou Du, Jianyu Wei, Ting Cao, and Ningyi Xu. Afpq: Asymmetric floating point quantization for llms. arXiv preprint arXiv:2311.01792, 2023.

[52] Lianmin Zheng, Chengfan Jia, Minmin Sun, Zhao Wu, Cody Hao Yu, Ameer Haj-Ali, Yida Wang, Jun Yang, Danyang Zhuo, Koushik Sen, et al. Ansor: Generating high-performance tensor programs for deep learning. In 14th USENIX symposium on operating systems design and implementation (OSDI 20), pages 863–879, 2020.

[53] Lianmin Zheng, Zhuohan Li, Hao Zhang, Yonghao Zhuang, Zhifeng Chen, Yanping Huang, Yida Wang, Yuanzhong Xu, Danyang Zhuo, Eric P Xing, et al. Alpa: Automating inter-and intra-operator parallelism for dis tributed deep learning. In 16th USENIX Symposium on Operating Systems Design and Implementation (OSDI 22), pages 559–578, 2022.

[54] Ningxin Zheng, Huiqiang Jiang, Quanlu Zhang, Zhenhua Han, Lingxiao Ma, Yuqing Yang, Fan Yang, Chengruidong Zhang, Lili Qiu, Mao Yang, et al. PIT: Optimization of dynamic sparse deep learning models via permutation invariant transformation. In Proceedings of the 29th Symposium on Operating Systems Principles, pages 331–347, 2023.

[55] Ningxin Zheng, Bin Lin, Quanlu Zhang, Lingxiao Ma, Yuqing Yang, Fan Yang, Yang Wang, Mao Yang, and Lidong Zhou. SparTA: Deep-learning model sparsity via tensor-with-sparsity-attribute. In 16th USENIX Symposium on Operating Systems Design and Implementation (OSDI 22), pages 213–232, 2022.

[56] Size Zheng, Renze Chen, Anjiang Wei, Yicheng Jin, Qin Han, Liqiang Lu, Bingyang Wu, Xiuhong Li, Shengen Yan, and Yun Liang. Amos: enabling automatic mapping for tensor computations on spatial accelerators with hardware abstraction. In Proceedings ofthe 49th Annual International Symposium on Computer Architecture, pages 874–887, 2022.

[57] Hongyu Zhu, Ruofan Wu, Yijia Diao, Shanbin Ke, Haoyu Li, Chen Zhang, Jilong Xue, Lingxiao Ma, Yuqing Xia, Wei Cui, et al. Roller: Fast and efficient tensor compilation for deep learning. In 16th USENIX Symposium on Operating Systems Design and Implementation (OSDI 22), pages 233–248, 2022.