# GTM: A GENERAL TIME-SERIES MODEL FOR EN-HANCED REPRESENTATION LEARNING OF TIME-SERIES DATA

Cheng He<sup>1,2</sup>, Xu Huang<sup>1,2</sup>, Gangwei Jiang<sup>1,2</sup>, Zhaoyi Li<sup>1,2</sup>, Defu Lian<sup>1,2∗</sup>, Hong Xie<sup>1,2∗</sup>, Enhong Chen<sup>1,2</sup>, Xijie Liang<sup>3</sup>, Zengrong Zheng<sup>4</sup>, Patrick P. C. Lee<sup>5</sup> <sup>1</sup> University of Science and Technology of China

<sup>2</sup> State Key Laboratory of Cognitive Intelligence <sup>3</sup> Shanghai Black Wing Asset Management   
<sup>4</sup> Di-Matrix Information Technology <sup>5</sup> The Chinese University of Hong Kong   
{cheng.he, xuhuangcs, gwjiang, lizhaoyi777}@mail.ustc.edu.cn   
{liandefu, hongx87, cheneh}@ustc.edu.cn   
lxjie@blackwingasset.com, zengrong.zheng@di-matrix.com   
pclee@cse.cuhk.edu.hk

## ABSTRACT

Despite recent progress in time-series foundation models, challenges persist in improving representation learning and adapting to diverse downstream tasks. We introduce a General Time-series Model (GTM), which advances representation learning via a novel frequency-domain attention mechanism that captures timegranularity-aware features, an aspect underexplored in prior research. We further propose a novel pre-training strategy that unifies reconstruction and autoregressive objectives through a hybrid masking mechanism. Our pre-training strategy, combined with 2D positional encoding and span shuffling, enhances the robustness and generalization of representations. GTM is established as the first generative-taskagnostic model for time-series analysis, enabling seamless adaptation to various generative tasks without any task-specific modifications. Extensive experiments demonstrate that GTM consistently outperforms SOTA models on various generative tasks and achieves strong classification results with minimal adaptation. Furthermore, GTM exhibits clear scaling behavior, with accuracy improving as model size and pre-training data increase.

## 1 INTRODUCTION

Foundation Models (FMs) have achieved remarkable success, owing to their ability to learn rich representations from large-scale data and transfer effectively to diverse downstream tasks (Bommasani et al., 2021). However, extending these benefits to Time Series (TS) analysis remains challenging due to two major obstacles: (i) limited expressiveness of scalar, temporally indexed sequences, and (ii) wide heterogeneity of downstream tasks.

Recent advances in Time-Series Foundation Models (TSFMs) fall into two main categories: (i) Forecasting-only FMs, which are tailored for forecasting tasks and leverage temporal features such as lag covariates and adaptive patches (Rasul et al., 2023; Ekambaram et al., 2024; Shi et al., 2024); and (ii) Multi-task FMs, which employ autoregressive modeling, masked autoencoders, and contrastive learning to support multi-task adaptation (Liu et al., 2024b; Zhang et al., 2024; Dong et al., 2024; Goswami et al., 2024). While these models have improved feature extraction and generalization, they still require task-specific changes, especially for generative tasks, and rarely explore new perspectives beyond typical time-domain features.

In multi-task TS analysis, downstream tasks are generally categorized as either generative (e.g., forecasting, imputation, anomaly detection), which requires modeling the underlying data distribution, or discriminative (e.g., classification), which maps TS inputs to categorical labels. Although recent

![](images/8dce0e89b0a5098f0028d5283886b14adaefb6fb7851ab9faaf349cf170c50d8.jpg)  
(a) 4-s amp

![](images/a3b9bf4ec4ba95ca71ce1b70d40159998e4072af05be34eaa72385f0d5814ded.jpg)  
(b) 5-min amp

![](images/5a82f7c10be4bf400306771999837f062c37a12d80cabf185fd55e4e50b17213.jpg)  
(c) 1-hour amp

![](images/829cbede2d667e68323bc088fc0e6fafc7474ebe3ec8a1b0a7ea288ac4a9dccf.jpg)  
(d) 1-day amp

![](images/192c2f3b1cc5c874721305a126804f69d0fbc7ef1e6a296d4062654112ffaf14.jpg)  
(e) 4-s phase

![](images/2f14b2325a53595e6cfd57fb126727e0668ac79ac75eccc458321a6eae8937cd.jpg)  
(f) 5-min phase

![](images/bfdd5aacb1d3cdc8d24fd86566d0a02c119c0bef5c23414738fce4faeb5405e5.jpg)  
(g) 1-hour phase

![](images/04e79629acb91184801f5aaf0b537c07774261c32e53b12c20617e4ca839519e.jpg)  
(h) 1-day phase  
Figure 1: Amplitude- and phase-frequency joint distributions for TS data with varying granularities.

TSFMs can handle multiple generative tasks (Liu et al., 2024b; Zhang et al., 2024) or adapt across both categories of tasks (Dong et al., 2024; Gao et al., 2024), they typically require modifications at the token, pre-training, or projection-header levels to achieve such flexibility. To our knowledge, no TSFM can adapt to all generative tasks in a truly task-agnostic manner without such changes.

In this work, we present a comprehensive analysis of large-scale, multi-domain TS data using Fast Fourier Transform and 2D Kernel Density Estimation to estimate the joint probability distributions of amplitude-frequency and phase-frequency at various temporal granularities. As shown in Figure 1, these distributions differ significantly across time granularities, highlighting a critical but unexplored dimension in TS representation learning. This empirical observation directly informs our model design, motivating the development of frequency-domain network modules tailored to capture such multi-granularity representations.

Building on these insights, we propose a General Time Series Model (GTM), which explicitly incorporates time granularity as a key factor for robust TS representation. To enable effective adaptation to generative tasks, we introduce a novel pre-training framework that unifies reconstruction and autoregressive objectives via a hybrid masking strategy. Our framework combines random and controlled consecutive tail masking, 2D positional encoding, and span shuffling. This design enables GTM to learn robust and generalizable representations, allowing seamless adaptation to a wide range of generative tasks without any task-specific modifications.

## Our main contributions are:

• We design GTM, a TSFM built with a novel Fourier attention mechanism to capture distributional differences across temporal granularities, substantially improving TS representation quality.

• We propose a unified pre-training framework that integrates hybrid masking, 2D positional encoding, and span shuffling, jointly optimizing reconstruction and autoregressive objectives to enhance robustness and generalizability. This establishes GTM as the first generative-task-agnostic TSFM.

• Extensive experiments demonstrate that GTM consistently outperforms state-of-the-art baselines across a variety of benchmarks, offering scalable and cost-effective performance suitable for industrial applications.

The code and implementation details are available at: https://github.com/MMTS4All/GTM.

## 2 RELATED WORK

We focus on TSFMs trained from scratch. Additional literature survey can be found in Section B.1. Early Attempts. Early FMs adapted techniques for TS tasks, thereby laying the foundation for TSFMs. For example, TimesNet (Wu et al., 2023) transforms 1D time series into 2D feature maps using CNNs to capture multi-periodicity patterns, while adding task-specific projection headers for diverse generative tasks. Similarly, PatchTST (Nie et al., 2023) enhances pre-trained Transformers for forecasting by learning channel-independent, inter-patch representations. Despite their progress, these models fall short of TSFM standards due to the lack of large-scale pre-training and effective adaptation across diverse tasks.

TSFMs for Forecasting. Lag-Llama (Rasul et al., 2023) and GPHT (Liu et al., 2024c) both utilize decoder-only architectures to model temporal dependencies, with Lag-Llama incorporating lagged covariates and timestamp features, while GPHT employs a hierarchical backbone for long-term forecasting across arbitrary time horizons. TimesFM (Das et al., 2024) pushes the boundaries by using a stacked Transformer pretrained on O(100B) data points to learn domain-invariant representations. Other works, such as GPD (Yang et al., 2024) and UTSD (Ma et al., 2024), explore the use of diffusion models to capture cross-domain correlations and improve robustness across diverse forecasting tasks. MOIRAI (Woo et al., 2024) and TTMs (Ekambaram et al., 2024) focus on multivariate time series forecasting, with MOIRAI tackling cross-frequency learning through a masked Transformer architecture and TTMs emphasizing the learning of cross-channel correlations. Finally, TIME-MOE (Shi et al., 2024) introduces a MOE design that offers flexibility and supports multi-resolution forecasting. Despite these advancements, most models primarily focus on modeling temporal dependencies and do not fully exploit richer, multi-domain information (e.g., frequency-domain features) that could enhance the ability to address more complex forecasting tasks.

Multi-task TSFMs. Recent work has greatly advanced the adaptability of TSFMs for diverse tasks. UP2ME (Zhang et al., 2024) combines Masked AutoEncoder pretraining with Graph Transformer fine-tuning for flexible adaptation. Timer (Liu et al., 2024b) adopts an autoregressive, causal-attention framework, pretraining on unified sequences to improve generalization. For discriminative tasks, TimeSiam (Dong et al., 2024) applies Siamese contrastive learning, while LPTM (Kamarthi & Prakash, 2023) fuses Transformer and GRU modules to extract robust tokenized representations from heterogeneous data. UniTS (Gao et al., 2024) introduces task tokenization within a dual-tower Transformer, supporting both generative and classification tasks. Overall, masked reconstruction and contrastive learning are oriented towards representation learning by capturing intra-sequence patterns and inter-sequence similarities, respectively, with downstream adaptation typically achieved by replacing the projection head. Predictive pretraining, on the other hand, focuses on modeling long-term temporal dependencies to forecast multi-step future outcomes, making it particularly suited to downstream predictive tasks. However, due to the absence of a unified pretraining objective, these models require task-specific modifications at the tokenization (e.g., UniTS), pre-training strategy (e.g., Timer), or model level (e.g., UP2ME, TimeSiam, LPTM) to achieve strong downstream performance.

## 3 METHOD

## 3.1 DESIGN OVERVIEW

We denote a TS by $\pmb { X } = [ X _ { c , t } : c \in [ C ] , t \in [ T ] ]$ , where C and T are the number of variables and timestamps, respectively. We pre-train our model, GTM, from scratch on the large-scale UTSD-12G dataset (Liu et al., 2024b), which covers diverse application domains. Figure 2 shows the overall architecture:

• Input Embedding: We apply Reversible Instance Normalization (Kim et al., 2022), Channel Independence (CI), patching (Nie et al., 2023), and masking (Du et al., 2022) to transform raw TS data into univariate masked token sequences. Each token is further enriched with linear and positional embeddings before entering the backbone.

• N-stack Decoder-only Backbone: GTM uses a decoder-only Transformer backbone to generate outputs autoregressively. To capture both temporal and frequency-domain information, we retain a temporal self-attention module and design the Fourier attention module (details in Section 3.2).

• Output Projection: A unified linear projection layer, followed by instance denormalization, produces outputs autoregressively for both pretraining and downstream tasks.

![](images/ba437454dbb149e6cf5f0ee7288d0e75933508e231c9aeb63b5557de0fbf55a9.jpg)  
Figure 2: GTM model architecture for pre-training. Left: TS data pass through three key components: input embedding, N-stack Transformer backbone, and output projection, to generate reconstruction results autoregressively. Lower right: Patching and masking using both full and causal attention mechanisms, adapted from the NLP field and optimized for TS pre-training. Upper right: A Fourier attention module designed to learn representation of TS data with varying granularities. Pseudo-code of GTM architecture and pre-training strategy is provided in Algorithm 1 in Appendix B.2.3.

## 3.2 N-STACK DECODER-ONLY BACKBONE

We design an N-stack decoder-only backbone that jointly models temporal and frequency patterns in TS data. Each decoder block consists of a standard temporal self-attention layer followed by a Fourier attention module, which incorporates frequency-domain information via FFT. To enable granularity-aware frequency modeling, we represent time granularity as a quintuple: (day, hour, minute, second, millisecond). For example, the ETTm dataset (Wu et al., 2021) is encoded as [0, 0, 15, 0, 0]. We also introduce five learnable key embeddings, each for a typical granularity. Attention weights are computed by taking the dot product of the query with each key, followed by softmax normalization, and used to combine five corresponding frequency learning matrices. In addition, a global frequency learning module operates in parallel to capture patterns not tied to any specific time granularity. This module is always active and complements the granularity-specific modules.

Temporal & Fourier Attention. Given the embedded input $\pmb { H } _ { i n } \in \mathbb { R } ^ { N _ { t o t a l } \times D }$ —where $N _ { t o t a l }$ is the total number of masked and reconstructed patches and D is the embedding dimension—the temporal self-attention module computes

$$
H _ { \mathrm { T e m A t t O u t } } = \mathsf { S e l f \_ A t t e n t i o n } ( \boldsymbol { Q } _ { h } , \boldsymbol { K } _ { h } , V _ { h } ) \in \mathbb { R } ^ { N _ { t o t a l } \times D } ,\tag{1}
$$

where $\begin{array} { r } { Q _ { h } = H _ { i n } W _ { h } ^ { Q } , K _ { h } = H _ { i n } W _ { h } ^ { K } } \end{array}$ , and $\pmb { V } _ { h } = \pmb { H } _ { i n } \pmb { W } _ { h } ^ { V }$ are linear projections with learnable weight matrices. Next, a column-wise FFT transforms each temporal patch into the frequency domain:

$$
\begin{array} { r } { \pmb { H } _ { \mathrm { F F T } } = \mathrm { F F T } \big ( \pmb { H } _ { \mathrm { T e m A t t O u t } } \big ) . } \end{array}\tag{2}
$$

To capture frequency-specific patterns, we design six frequency-domain modules: five low-rank modules for five granularities, parameterized by $\{ A _ { i } , B _ { i } \} _ { i = 1 } ^ { 5 }$ , and one global module with full connection $W _ { \mathrm { f u l l } } .$ . The time granularity is encoded as a quintuple and embedded into a query vector $\begin{array} { r } { q _ { f } = q W _ { f } ^ { Q } } \end{array}$ . Five learnable key vectors $K _ { f }$ represent the corresponding granularities. Fourier attention weights are computed as $\begin{array} { r } { \alpha = { \tt S o f t M a x } \left( \frac { { { q } _ { f } } K _ { f } ^ { \top } } { \sqrt { d _ { f k } } } \right) } \end{array}$ and are subsequently used to aggregate the outputs of the five low-rank modules:

$$
H _ { \mathrm { F o u r i e r A t t } } = \sum _ { i = 1 } ^ { 5 } \alpha _ { i } ( A _ { i } B _ { i } ) H _ { \mathrm { F F T } } + W _ { \mathrm { f u l l } } H _ { \mathrm { F F T } } .\tag{3}
$$

The final output is obtained by applying the inverse FFT:

$$
H _ { \mathrm { o u t } } = \mathrm { i F F T } \big ( H _ { \mathrm { F o u r i e r A t t } } \big ) \in \mathbb { R } ^ { N _ { t o t a l } \times D } .\tag{4}
$$

This process is repeated for N stacked decoder-only layers, with each layer taking the output of the previous layer as input:

$$
\pmb { H } _ { o u t } ^ { ( n ) } = \mathtt { G T M \_ D e c o d e r } ( \pmb { H } _ { i n } ^ { ( n ) } ) , \quad \pmb { H } _ { i n } ^ { ( n ) } = \pmb { H } _ { o u t } ^ { ( n - 1 ) } ,\tag{5}
$$

where $n \in [ N ]$ and ${ \pmb { H } } _ { i n } ^ { ( 1 ) } = { \pmb { H } } _ { i n }$

Output Projection: A unified linear projection maps the backbone output to patch-level predictions:

$$
\begin{array} { r } { { X _ { o u t } } = { W _ { \mathrm { L i n P r o j } } } \cdot { H _ { o u t } ^ { ( N ) } } . } \end{array}\tag{6}
$$

This enables GTM to support various generative tasks without further architectural changes.

## 3.3 PRE-TRAINING FRAMEWORK

We divide each time series into overlapping patches using CI and patching (Nie et al., 2023). For each variable, the series is split into overlapping windows of length L and stride τ, as $X _ { i } \ =$ $[ X _ { c , i \times \tau } , \dots , X _ { c , i \times \tau + L - 1 } ]$ , then divided into $N _ { p }$ patches. Inspired by GLM (Du et al., 2022), we use a hybrid masking strategy:

• Randomly sample ℓ patch spans (each a consecutive group of patches).

• Randomly permute the sampled spans, and pad learnable vectors [START] and [END] tokens to form input and target sequences.

• Replace each span with a single [MASK] token to create a corrupted input.

• Apply a controlled proportion of consecutive [MASK] tokens to at the tail.

Specifically, we introduce a hyperparameter pred\_ratio to flexibly control the probability of applying consecutive tail masking. As an example, for each training instance, a random variable $r \sim \mathcal { U } ( 0 , 1 )$ is sampled and a corrupted input can be constructed as follows:

$$
\mathbf { X } _ { \mathbf { P } _ { c r p t } } = \left\{ \begin{array} { l l } { [ \mathbf { X } _ { 1 } , \ldots , \mathbf { X } _ { N _ { p } - k } , \underbrace { [ \mathrm { M A S K } ] , \ldots , [ \mathrm { M A S K } ] } _ { k } ] , } & { \mathrm { i f ~ } r \leq \mathrm { p r e d } \_ \mathrm { r a t i o n } } \\ { \mathbf { R } \mathrm { a n d o m M a s k } ( \mathbf { X } _ { P } ) , } & { \mathrm { o t h e r w i s e } } \end{array} \right.
$$

where $k = \lfloor \alpha N _ { p } \rfloor$ , and α representing the tail masking ratio. This approach unifies mask reconstruction and autoregressive forecasting under a single pre-training objective, enabling the model to learn both general representations and future prediction capabilities. Based on this strategy, we can get:

$$
X _ { \mathrm { i n } } = [ X _ { P \mathrm { c r p t } } , [ S ] , S _ { \sigma ( 1 ) } , \ldots , [ S ] , S _ { \sigma ( \ell ) } ]\tag{7}
$$

$$
Y = [ S _ { \sigma ( 1 ) } , [ E ] , \dots , S _ { \sigma ( \ell ) } , [ E ] ]\tag{8}
$$

where $X _ { P \mathrm { c r p t } }$ denotes the masked input, $\sigma ( \cdot )$ is a random permutation. The pre-training objective is to autoregressively reconstruct all masked patches by minimizing MSE:

$$
\mathbb { P } ( X _ { o u t } ) = \prod _ { i } \mathbb { P } ( X _ { o u t i } | X _ { P \mathrm { c r p t } } , S _ { \sigma ( j \leq i ) } )\tag{9}
$$

$$
\mathrm { L o s s } _ { M S E } = \frac { 1 } { | { \cal Y } | } \sum _ { i } \| { \cal X } _ { o u t i } - { \bf y } _ { i } \| ^ { 2 }\tag{10}
$$

Before feeding to the backbone, we apply trainable linear embedding and 2D positional encoding (Du et al., 2022), ensure that the backbone model is aware of the length of the masked span when generating output patches:

$$
H _ { i n } = W _ { e m b } X _ { i n } + W _ { 1 D \_ p o s } + W _ { 2 D \_ p o s }\tag{11}
$$

We employ full attention for masked reconstruction and causal attention for autoregressive generation, effectively preventing information leakage.

Table 1: Avg. MSE & MAE forecasting results. Results are averaged over varying prediction lengths. Bold & underline indicate the best & 2nd-best results respectively. See full results in Table 18.
<table><tr><td>Models</td><td colspan="2">GTM</td><td colspan="2">GPT4TS</td><td colspan="2">|UniTS-PMT</td><td colspan="2">TTM_E</td><td colspan="2">PatchTST</td><td colspan="2">TimesNet</td><td colspan="2">DLinear</td><td colspan="2">|FEDformer |Autoformer</td><td colspan="2"></td><td colspan="2">Informer</td></tr><tr><td>dataset</td><td colspan="2">|MSE|MAE|</td><td colspan="2">|MSE|MAE|MSE|</td><td colspan="2">MAE</td><td colspan="2"></td><td colspan="2">|MSE|MAE|MSE|MAE|</td><td colspan="2">MSE|MAE|</td><td colspan="2"></td><td colspan="2">|MSE|MAE|MSE|MAE|MSE|1</td><td colspan="2">|MAE|</td><td colspan="2">|MSE |MAE</td></tr><tr><td>ETTh1</td><td>.404</td><td>.429</td><td>.427</td><td>.426</td><td>.461</td><td>.454</td><td>.402</td><td></td><td>.413</td><td>.434</td><td>.458</td><td>.450</td><td>.422</td><td>.437</td><td>.428</td><td>.453</td><td>.473</td><td>.476</td><td>1.040</td><td>.795</td></tr><tr><td>ETTm1</td><td>.339</td><td>.376</td><td>.352</td><td>.383</td><td></td><td></td><td>.350</td><td></td><td>.352</td><td>.382</td><td>.400</td><td>.406</td><td>.357</td><td>.378</td><td>.382</td><td>.422</td><td>.515</td><td>.493</td><td>.961</td><td>.734</td></tr><tr><td>Weather</td><td>.225</td><td>.266</td><td>.237</td><td>.270</td><td>.243</td><td>.273</td><td>.234</td><td></td><td>.225</td><td>.263</td><td>.259</td><td>.287</td><td>.246</td><td>.300</td><td>.332</td><td>.375</td><td>.335</td><td>.379</td><td>.634</td><td>.548</td></tr><tr><td>Traffic</td><td>.385</td><td>.266</td><td>.414</td><td>.294</td><td>.494</td><td>.313</td><td>.385</td><td></td><td>.390</td><td>.263</td><td>.620</td><td>.336</td><td>.433</td><td>.295</td><td>.603</td><td>.372</td><td>.616</td><td>.383</td><td>.764</td><td>.416</td></tr><tr><td>Electricity</td><td>.161</td><td>.254</td><td>.167</td><td>.263</td><td>.184</td><td>.282</td><td>.158</td><td></td><td>.159</td><td>.252</td><td>.192</td><td>.295</td><td>.166</td><td>.263</td><td>.207</td><td>.321</td><td>.214</td><td>.326</td><td>.311</td><td>.397</td></tr></table>

## 3.4 FINE-TUNING FOR DOWNSTREAM TASKS

Due to its unified architecture and pre-training strategy, GTM yields robust representations and supports a wide range of generative downstream tasks without task-specific modifications, aside from minor preprocessing (e.g., removing masking and 2D positional encoding). This versatility enables GTM to deliver high-precision results across diverse time series applications (Section 4).

## 4 EXPERIMENTS

We extensively evaluate GTM primarily on generative tasks, while also including discriminative tasks, to demonstrate its advanced representation learning and seamless multi-task adaptability. Across all tasks, GTM is compared with state-of-the-art baselines (see Appendix B.2.2). We further analyze the benefits of large-scale pre-training, generalization in zero-shot and few-shot settings, and perform ablation and scalability studies. Finally, we assess the computational overhead of GTM’s key components and its overall model efficiency. Additional results on hyperparameter sensitivity analysis are provided in Appendix B.3.7 and B.3.8, confirming GTM’s cost-effectiveness and industrial applicability.

## 4.1 DATASETS DESCRIPTION

We use the large-scale public TS dataset, UTSD-12G, for pre-training, ensuring no downstream task-related data is included to prevent leakage. We conduct experiments on five widely used public datasets for forecasting and imputation (Wu et al., 2021), five popular labeled datasets for anomaly detection (Su et al., 2019; Hundman et al., 2018; Mathur & Tippenhauer, 2016; Abdulaal et al., 2021), and ten standard datasets for classification (Bagnall et al., 2018). The detailed statistics of these public datasets are provided in Appendix B.2.1.

## 4.2 LONG-TERM FORECASTING

For long-term forecasting, we select representative baselines and cite their results respectively. These SOTA models include the LLM-enhanced model GPT4TS (Zhou et al., 2023), the multi-task TSFM UniTS-PMT (Gao et al., 2024), the task-specific TSFM TTM , TimesNet (Ekambaram et al., 2024; Wu et al., 2023), the Transformer-based models PatchTST, FEDformer, Autoformer, Informer (Nie et al., 2023; Zhou et al., 2022; Wu et al., 2021; Zhou et al., 2021), and the MLP-based model Dlinear (Zeng et al., 2023). We focus on baselines that align closely with our experimental settings, excluding models that require pre-training and fine-tuning on the same datasets for downstream tasks. The long-term forecasting lengths include T ∈ {96, 192, 336, 720} time points. We use MSE and MAE as evaluation metrics. Notably, GTM directly utilizes a pre-trained model without any modifications. As shown in Table 1, GTM outperforms all SOTA models, achieving the highest total number of best- and 2nd-best-place results across tests with varying forecasting lengths, while PatchTST ranks second. Full results, additional baseline comparisons with SOTA TSFMs Sundial and Time-MOE, and error bar analysis with 95% confidence intervals and more experiments on extended challenging, real-world datasets are provided in Appendix B.3.1.

Table 2: Avg. MSE & MAE results of Imputation. Results are averaged over varying data missing ratios at the time-point level. Bold and underline denote the best and the 2nd-best results, respectively. Full results are listed in Table 22.
<table><tr><td>Models</td><td colspan="2">GTM</td><td colspan="2">GPT4TS</td><td colspan="2">TimesNet</td><td colspan="2">PatchTST</td><td colspan="2">DLinear</td><td colspan="2">Fedformer</td><td colspan="2">Informer</td></tr><tr><td>Dataset</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE MAE</td></tr><tr><td>ETTh1 ETTm1 weather Electricity</td><td>0.053 0.021 0.030 0.054</td><td>0.152 0.096 0.086 0.202</td><td>0.069 0.028 0.031 0.0900.207</td><td>0.173 0.105 0.056</td><td>0.078 0.027 0.030 0.092</td><td>0.187 0.107 0.054 0.210</td><td>0.115 0.047 0.0600.144 0.072 0.183</td><td>0.224 0.140</td><td>0.201 0.093 0.052 0.132 0.260</td><td>0.306 0.206 0.110</td><td>0.117 0.062 0.099 0.1300.259</td><td>0.246 0.161 0.177 0.203</td><td>0.279 0.071 0.188 0.0450.104 0.222 0.328</td></tr></table>

Table 3: The F1 scores for the anomaly detection tasks.
<table><tr><td>Models</td><td>GTM</td><td>UP2ME</td><td>GPT4TS</td><td>TimesNet</td><td>PatchTST</td><td>FEDformer</td><td>DLinear</td><td>Autoformer | Informer</td><td></td></tr><tr><td>Dataset</td><td>F1(%) |</td><td>F1(%)</td><td>F1(%)</td><td>F1(%)</td><td>F1(%)</td><td>F1(%)</td><td>F1(%)</td><td>F1(%)</td><td>F1(%)</td></tr><tr><td>MSL SMAP SWaT SMD PSM</td><td>82.53 77.57 94.78 85.47 95.43</td><td>93.85 83.31 97.16</td><td>82.45 72.88 94.23 86.89 97.13</td><td>81.84 69.39 93.02 84.61 97.34</td><td>78.70 68.82 85.72 84.62 96.08</td><td>78.57 70.76 93.19 85.08 97.23</td><td>84.88 69.26 87.52 77.10 93.55</td><td>79.05 71.12 92.74 85.11 93.29</td><td>84.06 69.92 81.43 81.65 77.10</td></tr><tr><td>Average</td><td>87.01</td><td></td><td>86.72</td><td>85.24</td><td>82.79</td><td>84.97</td><td>82.46</td><td>84.26</td><td>78.83</td></tr></table>

## 4.3 IMPUTATION

We use the same publicly available datasets in forecasting tasks and follow the protocol proposed by (Zhou et al., 2023) for imputation tasks. To align with benchmark settings, we apply point-wise missing ratios for interpolation, and directly use pre-trained model for fine-tuning, only omitting the patching process. The point-wise imputation baselines include GPT4TS, TimesNet, PatchTST, FEDformer, Informer, and Dlinear. We conduct the task with varying missing data ratios of {12.5%, 25%, 37.5%, 50%} at the time-point level. Table 2 demonstrates that, even without patch preprocessing, GTM achieves significant performance improvements. Compared to the second-best model, GTM gets a 23.1% reduction in MSE, 12.1% in MAE for ETTh1 data, and 25.0% reduction in MSE, 8.6% in MAE for ETTm1 data. More details are in Appendix B.3.2

## 4.4 ANOMALY DETECTION

For anomaly detection, we fine-tune the pre-trained GTM model in a self-supervised manner via data reconstruction, without any task-specific modifications. Following a standard approach (Xu et al., 2018), points with reconstruction errors above a threshold are labeled as anomalies. We compare GTM against baselines, including the multi-task TSFMs (UP2ME, TimesNet), the LLM-enhanced model (GPT4TS), transformer-based models (PatchTST, FEDformer, Autoformer, Informer), and the MLP-based model (DLinear). As shown in Table 3, GTM achieves the highest F1 score across all baselines, with improvements ranging from 0.33% (over GPT4TS) to 10.38% (over Informer). We also report results on the TSB-AD datasets, using various widely used measures (Liu & Paparrizos, 2024), along with a broad coverage of TSFMs’ test results. See Appendix B.3.3 for details.

## 4.5 CLASSIFICATION

Although GTM is designed as a generative-task-agnostic foundation model, it can be extended to discriminative tasks like classification. As outlined in Section 1, we adapt only the output projection layer to map inputs to categorical labels, leaving the rest of the model unchanged. Following this approach, we fine-tune pre-trained GTM on 10 widely-used classification datasets (Bagnall et al., 2018), with accuracy as the evaluation metric. As shown in Table 4, GTM achieves the most best-(5) and second-best(4) results compared to SOTA multi-task TSFMs.

Table 4: The Accuracy results of Classification tasks.
<table><tr><td>Dataset/Model</td><td>GTM</td><td>UNITS-SUP</td><td>UNITS-PMT</td><td>GPT4TS</td><td>TimesNet</td><td>iTransformer</td></tr><tr><td>EthanolConcentration</td><td>34.2</td><td>1</td><td>1</td><td>34.2</td><td>35.7</td><td>28.1</td></tr><tr><td>FaceDetection</td><td>69.9</td><td> $6 5 . 4$ </td><td>58</td><td>69.2</td><td>68.6</td><td>66.3</td></tr><tr><td>Handwriting</td><td>34.8</td><td>1</td><td>1</td><td>32.7</td><td>32.1</td><td>24.2</td></tr><tr><td>Heartbeat</td><td>77.5</td><td>63.9</td><td>65.4</td><td>77.2</td><td>78</td><td>75.6</td></tr><tr><td>Japanese Vowels</td><td>92.1</td><td>92.2</td><td>90.3</td><td>98.6</td><td>98.4</td><td>96.6</td></tr><tr><td>PEMS-SF</td><td>88.4</td><td>83.2</td><td>82.7</td><td>87.9</td><td>89.6</td><td>87.9</td></tr><tr><td>SelfRegulationSCP1</td><td>92.5</td><td>1</td><td>1</td><td>93.2</td><td>91.8</td><td>90.2</td></tr><tr><td>SelfRegulationSCP2</td><td>60</td><td>48.9</td><td>57.2</td><td>59.4</td><td>57.2</td><td>54.4</td></tr><tr><td>SpokenArabicDigits</td><td>99.2</td><td>96.8</td><td>95.5</td><td>99.2</td><td>99</td><td>96</td></tr><tr><td>UWaveGestureLibrary</td><td>89.3</td><td>82.2</td><td>85.3</td><td>88.1</td><td>85.3</td><td>85.9</td></tr><tr><td>Best Count</td><td>5</td><td>0</td><td>0</td><td>2</td><td>3</td><td>0</td></tr></table>

Table 5: Zero-shot capability (MSE) of GTM compared to SOTA TSFMs.
<table><tr><td>Dataset</td><td>GTM |</td><td>TIMER-1B</td><td></td><td>MOIRAI-S | MOMENT |</td><td></td><td>TimesFM | CHRONOS-S1</td></tr><tr><td>ETTh1</td><td>0.407</td><td>0.438</td><td>0.441</td><td>0.674</td><td>0.414</td><td>0.571</td></tr><tr><td>ETTm1</td><td>0.593</td><td>0.690</td><td>0.562</td><td>0.670</td><td>0.354</td><td>0.632</td></tr><tr><td>Weather</td><td>0.172</td><td>0.181</td><td>0.195</td><td>0.255</td><td></td><td></td></tr><tr><td>Electricity</td><td>0.187</td><td>0.192</td><td>0.212</td><td>0.744</td><td></td><td></td></tr><tr><td>Traffic</td><td>0.542</td><td>0.458</td><td>0.616</td><td>1.293</td><td></td><td></td></tr><tr><td>Average</td><td>0.380</td><td>0.392</td><td>0.405</td><td>0.727</td><td></td><td></td></tr></table>

## 4.6 EFFECTIVENESS OF PRE-TRAINING

By pre-training on large-scale TS data across multiple temporal granularities, GTM learns richer, more diverse patterns. We first demonstrate the effectiveness of pre-training by evaluating GTM’s generalization in zero-shot and few-shot settings. Table 5 shows that, compared to 5 SOTA TSFMs: Timer, MOIRAI-S(Woo et al., 2024), MOMENT(Goswami et al., 2024), TimesFM(Das et al., 2024), and Chronos-S1(Ansari et al., 2024), GTM ranks first on average MSE across 5 datasets with a forecasting length of 96 in zero-shot. In few-shot testing, Figure 3 shows that GTM outperforms TimesFM across 4 forecasting lengths on ETTm1 data, achieving better performance with only 10% of the data for fine-tuning, improving results with the largest MSE reduction of 7.53%.

![](images/0afb94180de5c3b6058321d04152bdfdb049aed8c48061d807ba203260987b03.jpg)  
Figure 3: GTM VS. TimesFM in few-shot on ETTm1 dataset, 10% samples for fine-tuning.

![](images/3ae352eca437078b95898aa28cfb179aeb0c65b08ac42d237baa47356aecb6ac.jpg)  
Figure 4: Average results of long-term forecasting in ablation test.

We also compare the fine-tuned GTM pre-trained on UTSD datasets with the baseline GTM, which is trained directly on task-specific datasets with random initialization. This further highlights the benefits of pre-training across various tasks. Tables 6 and 7 present the average performance of both models across all datasets, covering forecasting tasks with varying prediction lengths and imputation tasks with different missing data ratios. The results show that, for forecasting, the fine-tuned GTM consistently outperforms the baseline GTM in every comparison. It achieves reductions in MSE of 0.5%-7.8% and in MAE of 0.8%-8.0%. Similarly, for imputation, the fine-tuned GTM also outperforms the baseline GTM, achieving MSE reductions of 1.2%-11.7% and MAE reductions of 0.5%-14.2%. More details are provided in Appendix B.3.4. For anomaly detection, Table 8 shows that with pre-training, the fine-tuned GTM model achieves performance gains across all test datasets, with an average increase of 1.2% in F1-score compared to the baseline GTM model.

Table 6: Avg. results of forecasting results compared with GTM model w/o pre-train. Table 24 shows full results in Appendix B.3.4.
<table><tr><td>Models</td><td>GTM</td><td>GTM no pretrain</td></tr><tr><td>dataset</td><td>MSE MAE|MSE</td><td>MAE</td></tr><tr><td>ETTh1</td><td>0.4040.429</td><td>|0.435 0.447</td></tr><tr><td>ETTm1</td><td>0.339 0.376 0.351</td><td>0.389</td></tr><tr><td>Weather</td><td>0.2250.266 0.244</td><td>0.289</td></tr><tr><td>Traffic</td><td>0.3850.266</td><td>0.387 0.268</td></tr><tr><td>Electricity</td><td>0.161 0.254 0.163</td><td>0.256</td></tr></table>

Table 7: Avg. Imputation results compared with GTM model without pre-training. Table25 in Appendix B.3.4 shows the full results.
<table><tr><td rowspan=1 colspan=1>Models</td><td rowspan=1 colspan=1>GTM   GTM no pretrain</td></tr><tr><td rowspan=1 colspan=1>dataset</td><td rowspan=1 colspan=1>MSE MAE|MSE   MAE</td></tr><tr><td rowspan=1 colspan=1>ETTh1ETTm1WeatherElectricity</td><td rowspan=1 colspan=1>0.053 0.152||0.055  0.1560.021 0.0960.023  0.1000.030 0.0540.034  0.0630.086 0.2020.087  0.203</td></tr></table>

![](images/1abcd88ffcbd629f154a2d09acc4c13092ba84620d2178ddff41ba4461d41f96.jpg)  
Figure 5: Model scalability analysis (ETTh1).

Table 8: Anomaly detection results compared with GTM model without pre-training.
<table><tr><td>Models</td><td>GTM</td><td>GTM no pretrain</td></tr><tr><td>dataset</td><td>F1(%)</td><td>F1(%)</td></tr><tr><td rowspan="4">MSL SMAP SWaT</td><td>82.53</td><td>81.92</td></tr><tr><td>77.57</td><td>76.48</td></tr><tr><td>94.78</td><td>94.66</td></tr><tr><td>85.47</td><td>82.11</td></tr><tr><td>SMD PSM</td><td>95.43</td><td>95.42</td></tr><tr><td>Average</td><td>87.15(+1.2%)</td><td>86.11</td></tr></table>

## 4.7 ABLATION TESTS

We conduct ablation experiments on long-term forecasting tasks across different prediction lengths to evaluate the key components in the GTM model. We use a baseline version of the GTM model without the frequency-domain analysis module and compare it with an advanced version that lacks the time-granularity-aware modules. By also comparing both with the complete GTM model, we gain insights into the impact of these key design elements.

Figure 4 shows the average forecasting results for each dataset. The complete GTM model outperforms all other models in every test. The advanced GTM model ranks second. This demonstrates that combining temporal and frequency-domain analysis, especially time granularity-aware modules, enables the GTM model to effectively learn distribution representations from TS datasets with varying time granularities. More details of ablation tests are given in Appendix B.3.5.

## 4.8 SCALABILITY ANALYSIS

FMs generally adhere to scaling laws, where their accuracy and capabilities scale predictably with both model size and training data (Kaplan et al., 2020). This is crucial for FM design and deployment. To explore the scalability of GTM, we pre-train the model with increasing model size (layers and dimensions) and data size, and conduct forecasting tests on various downstream tasks. Figure 5 shows the average forecasting results on the ETTh1 dataset for various forecasting lengths, including T ∈ {96, 192, 336, 720} time points, using pre-trained models with different numbers of layers and embedding dimensions. The results indicate that GTM follows scaling laws, achieving a better MSE with deeper and wider models. However, when the model depth is insufficient, increasing the width (embedding dimension) may not improve performance.

We also pre-trained GTM on different scales of the UTSD dataset and evaluated its forecasting performance for various forecasting lengths on the ETTh1 and Weather datasets with fine-tuning. Figure 6 in Appendix B.3.6 shows that GTM performs better with larger pre-training datasets, as evidenced by the average MSE results, consistent with the expected data scaling laws.

## 4.9 COMPUTATIONAL OVERHEAD AND EFFICIENCY ANALYSIS

We compare GTM with four reproduced baseline models, including three TSFMs: Time-MOE(base), GPT-2(6)-768, TimesNet-768, and one deep learning model: FEDformer-768, in terms of model size and efficiency. As shown in Table 9, GTM achieves suitable trade-offs for industrial deployment: it ranks second in parameter size(35.7M), training speed(0.290s/iter for batchsize 128), and inference memory(1.25GB), and retains competitive performance in inference speed(0.165s/iter) and training memory(8.32GB), demonstrating both efficiency and applicability for real-time deployment.

Table 9: Comparison of model parameters and efficiency. Training and inference speeds are reported in seconds per iteration. An iteration is a full forward-backward pass over a batch for training and a forward pass for inference. All timings exclude data loading and logging overheads.
<table><tr><td>Model</td><td>Parameter</td><td>Training Speed</td><td>Inference Speed</td><td>Training Mem</td><td>Inference Mem</td></tr><tr><td>GTM</td><td>35.73M</td><td>0.290s/iter</td><td>0.165s/iter</td><td>8324.00MB</td><td>1250.00MB</td></tr><tr><td>Time-Moe(base)</td><td>50.00M</td><td>0.840s/iter</td><td>0.095s/iter</td><td>1812.48MB</td><td>226.70MB</td></tr><tr><td>GPT-2(6)-768</td><td>82.28M</td><td>0.104s/iter</td><td>0.054s/iter</td><td>5230.00MB</td><td>2566.00MB</td></tr><tr><td>FEDformer-768</td><td>30.75M</td><td>0.467s/iter</td><td>0.172s/iter</td><td>9535.00MB</td><td>1880.19MB</td></tr><tr><td>TimesNet-768</td><td>42.21M</td><td>1.849s/iter</td><td>0.547s/iter</td><td>35871.00MB</td><td>1904.18MB</td></tr></table>

Table 10: Analysis of model inference latency and computational overhead in critical modules. F.A. denotes Fourier Attention module.
<table><tr><td rowspan=1 colspan=1>GPU</td><td rowspan=1 colspan=1>Channel</td><td rowspan=1 colspan=1>|Inference(s/item)</td><td rowspan=1 colspan=1>|FFT+iFFT(s/item)</td><td rowspan=1 colspan=1>F.A.(s/item)</td></tr><tr><td rowspan=1 colspan=1>A100</td><td rowspan=1 colspan=1>17862</td><td rowspan=1 colspan=1>0.0430.0440.142</td><td rowspan=1 colspan=1>0.00070.00070.0009</td><td rowspan=1 colspan=1>0.0330.0340.103</td></tr><tr><td rowspan=2 colspan=1>RTX4090</td><td rowspan=2 colspan=1>17862</td><td rowspan=1 colspan=1>0.0410.041</td><td rowspan=2 colspan=1>0.00070.00070.0009</td><td rowspan=2 colspan=1>0.0310.0310.107</td></tr><tr><td rowspan=1 colspan=1>0.144</td></tr></table>

Table 11: Analysis of model inference latency across different frequency modules.
<table><tr><td rowspan=1 colspan=1>Low-rankmodules</td><td rowspan=1 colspan=1>Channel</td><td rowspan=1 colspan=1>|Inference|(s/item)</td><td rowspan=1 colspan=1>F.A.(s/item)</td></tr><tr><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>17</td><td rowspan=1 colspan=1>0.0300.030</td><td rowspan=1 colspan=1>0.0200.020</td></tr><tr><td rowspan=1 colspan=1>10</td><td rowspan=1 colspan=1>17</td><td rowspan=1 colspan=1>0.0600.061</td><td rowspan=1 colspan=1>0.0490.050</td></tr><tr><td rowspan=2 colspan=1>20</td><td rowspan=2 colspan=1>17</td><td rowspan=2 colspan=1>0.0920.094</td><td rowspan=1 colspan=1>0.080</td></tr><tr><td rowspan=1 colspan=1>0.081</td></tr></table>

We further break down the computational overhead of the Fourier Attention module and FFT/iFFT operations. Table 10 presents latency measured on both A100 and RTX4090 GPUs. For univariate data (1440 input points, 96 prediction length), GTM achieves a total inference latency of just 0.043s/item, with FFT/iFFT and Fourier Attention modules introducing only marginal overhead. Similar results are observed for the multivariate case(ETT and Traffic data), confirming GTM’s low-latency and capable for sub-second real-time streaming applications. We provide more model efficiency scale analysis with significantly longer prediction lengths in Appendix B.3.8.

Finally, we evaluate how the number of low-rank modules in Fourier Attention affects inference latency. Table 11 shows that increasing the number of modules provides finer-grained distribution representation across temporal granularities, with only a gradual, sub-linear rise in processing time. Even with 20 modules, latency stays below 0.1s/item, meeting the demands of real-time applications. This highlights GTM’s ability to balance model expressiveness and computational efficiency.

## 5 CONCLUSION

Large-scale TS analysis poses distinct challenges compared to LLMs, particularly in learning effective universal knowledge and building models for multi-task settings. In this paper, we propose GTM, a general framework for TS analysis that utilizes a decoder-only architecture. GTM incorporates granularity-aware attention mechanisms in both the temporal and frequency domains to improve TS representations. Furthermore, we introduce a blank infilling pre-training strategy specifically designed for multi-task TS analysis, unifying all generative downstream tasks. Experimental results show that GTM either matches or outperforms SOTA methods across all generative TS analysis tasks. Additionally, our findings demonstrate that GTM adheres to scaling laws, achieving better performance with larger model sizes and more extensive pre-training datasets. However, challenges and limitations remain in the design of TSFM, including the lack of large-scale datasets and the absence of consistent benchmark models and settings. A detailed discussion of future work and limitations is provided in Appendix B.5 for further enhancement.

## 6 ACKNOWLEDGEMENTS

The work was supported by grants from the National Natural Science Foundation of China (Nos.   
92367110 and U23A20319).

## REFERENCES

Ahmed Abdulaal, Zhuanghua Liu, and Tomer Lancewicki. Practical approach to asynchronous multivariate time series anomaly detection and localization. In Feida Zhu, Beng Chin Ooi, and Chunyan Miao (eds.), KDD ’21: The 27th ACM SIGKDD Conference on Knowledge Discovery and Data Mining, Virtual Event, Singapore, August 14-18, 2021, pp. 2485–2494. ACM, 2021. doi: 10.1145/3447548.3467174. URL https://doi.org/10.1145/3447548.3467174.

Taha Aksu, Gerald Woo, Juncheng Liu, Xu Liu, Chenghao Liu, Silvio Savarese, Caiming Xiong, and Doyen Sahoo. Gift-eval: A benchmark for general time series forecasting model evaluation. CoRR, abs/2410.10393, 2024. doi: 10.48550/ARXIV.2410.10393. URL https://doi.org/ 10.48550/arXiv.2410.10393.

Abdul Fatir Ansari, Lorenzo Stella, Ali Caner Türkmen, Xiyuan Zhang, Pedro Mercado, Huibin Shen, Oleksandr Shchur, Syama Sundar Rangapuram, Sebastian Pineda-Arango, Shubham Kapoor, Jasper Zschiegner, Danielle C. Maddix, Michael W. Mahoney, Kari Torkkola, Andrew Gordon Wilson, Michael Bohlke-Schneider, and Yuyang Wang. Chronos: Learning the language of time series. CoRR, abs/2403.07815, 2024. doi: 10.48550/ARXIV.2403.07815. URL https: //doi.org/10.48550/arXiv.2403.07815.

Anthony J. Bagnall, Hoang Anh Dau, Jason Lines, Michael Flynn, James Large, Aaron Bostrom, Paul Southam, and Eamonn J. Keogh. The UEA multivariate time series classification archive, 2018. CoRR, abs/1811.00075, 2018. URL http://arxiv.org/abs/1811.00075.

Rishi Bommasani, Drew A. Hudson, Ehsan Adeli, Russ B. Altman, Simran Arora, Sydney von Arx, Michael S. Bernstein, Jeannette Bohg, Antoine Bosselut, Emma Brunskill, Erik Brynjolfsson, Shyamal Buch, Dallas Card, Rodrigo Castellon, Niladri S. Chatterji, Annie S. Chen, Kathleen Creel, Jared Quincy Davis, Dorottya Demszky, Chris Donahue, Moussa Doumbouya, Esin Durmus, Stefano Ermon, John Etchemendy, Kawin Ethayarajh, Li Fei-Fei, Chelsea Finn, Trevor Gale, Lauren E. Gillespie, Karan Goel, Noah D. Goodman, Shelby Grossman, Neel Guha, Tatsunori Hashimoto, Peter Henderson, John Hewitt, Daniel E. Ho, Jenny Hong, Kyle Hsu, Jing Huang, Thomas Icard, Saahil Jain, Dan Jurafsky, Pratyusha Kalluri, Siddharth Karamcheti, Geoff Keeling, Fereshte Khani, Omar Khattab, Pang Wei Koh, Mark S. Krass, Ranjay Krishna, Rohith Kuditipudi, and et al. On the opportunities and risks of foundation models. CoRR, abs/2108.07258, 2021. URL https://arxiv.org/abs/2108.07258.

Defu Cao, Furong Jia, Sercan Ö. Arik, Tomas Pfister, Yixiang Zheng, Wen Ye, and Yan Liu. TEMPO: prompt-based generative pre-trained transformer for time series forecasting. In The Twelfth International Conference on Learning Representations, ICLR 2024, Vienna, Austria, May 7-11, 2024. OpenReview.net, 2024. URL https://openreview.net/forum?id= YH5w12OUuU.

Hugo Carreira Pedro, David Larson, and Carlos Coimbra. A comprehensive dataset for the accelerated development and benchmarking of solar forecasting methods, June 2019. URL https://doi. org/10.5281/zenodo.2826939.

Ching Chang, Wei-Yao Wang, Wen-Chih Peng, Tien-Fu Chen, and Sagar Samtani. Align and finetune: Enhancing llms for time-series forecasting. In NeurIPS Workshop on Time Series in the Age ofLarge Models, 2024.

Abhimanyu Das, Weihao Kong, Rajat Sen, and Yichen Zhou. A decoder-only foundation model for time-series forecasting. In Forty-first International Conference on Machine Learning, ICML 2024, Vienna, Austria, July 21-27, 2024. OpenReview.net, 2024. URL https://openreview. net/forum?id=jn2iTJas6h.

Jiaxiang Dong, Haixu Wu, Yuxuan Wang, Yunzhong Qiu, Li Zhang, Jianmin Wang, and Mingsheng Long. Timesiam: A pre-training framework for siamese time-series modeling. In Forty-first International Conference on Machine Learning, ICML 2024, Vienna, Austria, July 21-27, 2024. OpenReview.net, 2024. URL https://openreview.net/forum?id=wrTzLoqbCg.

Zhengxiao Du, Yujie Qian, Xiao Liu, Ming Ding, Jiezhong Qiu, Zhilin Yang, and Jie Tang. GLM: general language model pretraining with autoregressive blank infilling. In Smaranda Muresan, Preslav Nakov, and Aline Villavicencio (eds.), Proceedings ofthe 60th Annual Meeting ofthe Associationfor Computational Linguistics (Volume 1: Long Papers), ACL 2022, Dublin, Ireland, May 22-27, 2022, pp. 320–335. Association for Computational Linguistics, 2022. doi: 10.18653/V1/ 2022.ACL-LONG.26. URL https://doi.org/10.18653/v1/2022.acl-long.26.

Vijay Ekambaram, Arindam Jati, Nam H. Nguyen, Pankaj Dayama, Chandra Reddy, Wesley M. Gifford, and Jayant Kalagnanam. Tiny time mixers (ttms): Fast pre-trained models for enhanced zero/few-shot forecasting of multivariate time series. CoRR, abs/2401.03955, 2024. doi: 10.48550/ ARXIV.2401.03955. URL https://doi.org/10.48550/arXiv.2401.03955.

Shanghua Gao, Teddy Koker, Owen Queen, Thomas Hartvigsen, Theodoros Tsiligkaridis, and Marinka Zitnik. Units: A unified multi-task time series model. In The Thirty-eighth Annual Conference on Neural Information Processing Systems, 2024.

Mononito Goswami, Konrad Szafer, Arjun Choudhry, Yifu Cai, Shuo Li, and Artur Dubrawski. MOMENT: A family of open time-series foundation models. In Forty-first International Conference on Machine Learning, ICML 2024, Vienna, Austria, July 21-27, 2024. OpenReview.net, 2024. URL https://openreview.net/forum?id=FVvf69a5rx.

Kyle Hundman, Valentino Constantinou, Christopher Laporte, Ian Colwell, and Tom Söderström. Detecting spacecraft anomalies using lstms and nonparametric dynamic thresholding. In Yike Guo and Faisal Farooq (eds.), Proceedings of the 24th ACM SIGKDD International Conference on Knowledge Discovery & Data Mining, KDD 2018, London, UK, August 19-23, 2018, pp. 387–395. ACM, 2018. doi: 10.1145/3219819.3219845. URL https://doi.org/10.1145/ 3219819.3219845.

Ming Jin, Shiyu Wang, Lintao Ma, Zhixuan Chu, James Y. Zhang, Xiaoming Shi, Pin-Yu Chen, Yuxuan Liang, Yuan-Fang Li, Shirui Pan, and Qingsong Wen. Time-llm: Time series forecasting by reprogramming large language models. In The Twelfth International Conference on Learning Representations, ICLR 2024, Vienna, Austria, May 7-11, 2024. OpenReview.net, 2024. URL https://openreview.net/forum?id=Unb5CVPtae.

Harshavardhan Kamarthi and B. Aditya Prakash. Large pre-trained time series models for crossdomain time series analysis tasks. CoRR, abs/2311.11413, 2023. doi: 10.48550/ARXIV.2311. 11413. URL https://doi.org/10.48550/arXiv.2311.11413.

Jared Kaplan, Sam McCandlish, Tom Henighan, Tom B. Brown, Benjamin Chess, Rewon Child, Scott Gray, Alec Radford, Jeffrey Wu, and Dario Amodei. Scaling laws for neural language models. CoRR, abs/2001.08361, 2020. URL https://arxiv.org/abs/2001.08361.

Taesung Kim, Jinhee Kim, Yunwon Tae, Cheonbok Park, Jang-Ho Choi, and Jaegul Choo. Reversible instance normalization for accurate time-series forecasting against distribution shift. In The Tenth In ternational Conference on Learning Representations, ICLR 2022, Virtual Event, April 25-29, 2022. OpenReview.net, 2022. URL https://openreview.net/forum?id=cGDAkQo1C0p.

Qinghua Liu and John Paparrizos. The elephant in the room: Towards A reliable time-series anomaly detection benchmark. In Amir Globersons, Lester Mackey, Danielle Belgrave, Angela Fan, Ulrich Paquet, Jakub M. Tomczak, and Cheng Zhang (eds.), Advances in Neural Information Processing Systems 38: Annual Conference on Neural Information Processing Systems 2024, NeurIPS 2024, Vancouver, BC, Canada, December 10 - 15, 2024, 2024. URL http://papers.nips.cc/paper\_files/paper/2024/ hash/c3f3c690b7a99fba16d0efd35cb83b2c-Abstract-Datasets\_and\_ Benchmarks\_Track.html.

Xu Liu, Junfeng Hu, Yuan Li, Shizhe Diao, Yuxuan Liang, Bryan Hooi, and Roger Zimmermann. Unitime: A language-empowered unified model for cross-domain time series forecasting. In Tat-Seng Chua, Chong-Wah Ngo, Ravi Kumar, Hady W. Lauw, and Roy Ka-Wei Lee (eds.), Proceedings of the ACM on Web Conference 2024, WWW 2024, Singapore, May 13-17, 2024, pp. 4095–4106. ACM, 2024a. doi: 10.1145/3589334.3645434. URL https://doi.org/10. 1145/3589334.3645434.

Yong Liu, Haoran Zhang, Chenyu Li, Xiangdong Huang, Jianmin Wang, and Mingsheng Long. Timer: Generative pre-trained transformers are large time series models. In Forty-first International Conference on Machine Learning, ICML 2024, Vienna, Austria, July 21-27, 2024. OpenReview.net, 2024b. URL https://openreview.net/forum?id=bYRYb7DMNo.

Yong Liu, Guo Qin, Zhiyuan Shi, Zhi Chen, Caiyin Yang, Xiangdong Huang, Jianmin Wang, and Mingsheng Long. Sundial: A family of highly capable time series foundation models. arXiv preprint arXiv:2502.00816, 2025.

Zhiding Liu, Jiqian Yang, Mingyue Cheng, Yucong Luo, and Zhi Li. Generative pretrained hierarchical transformer for time series forecasting. In Ricardo Baeza-Yates and Francesco Bonchi (eds.), Proceedings of the 30th ACM SIGKDD Conference on Knowledge Discovery and Data Mining, KDD 2024, Barcelona, Spain, August 25-29, 2024, pp. 2003–2013. ACM, 2024c. doi: 10.1145/3637528.3671855. URL https://doi.org/10.1145/3637528.3671855.

Xiangkai Ma, Xiaobin Hong, Wenzhong Li, and Sanglu Lu. UTSD: unified time series diffusion model. CoRR, abs/2412.03068, 2024. doi: 10.48550/ARXIV.2412.03068. URL https://doi. org/10.48550/arXiv.2412.03068.

Aditya P. Mathur and Nils Ole Tippenhauer. Swat: a water treatment testbed for research and training on ICS security. In 2016 International Workshop on Cyber-physical Systemsfor Smart Water Networks, CySWater@CPSWeek 2016, Vienna, Austria, April 11, 2016, pp. 31–36. IEEE Computer Society, 2016. doi: 10.1109/CYSWATER.2016.7469060. URL https://doi.org/ 10.1109/CySWater.2016.7469060.

Yuqi Nie, Nam H. Nguyen, Phanwadee Sinthong, and Jayant Kalagnanam. A time series is worth 64 words: Long-term forecasting with transformers. In The Eleventh International Conference on Learning Representations, ICLR 2023, Kigali, Rwanda, May 1-5, 2023. OpenReview.net, 2023. URL https://openreview.net/forum?id=Jbdc0vTOcol.

Adam Paszke, Sam Gross, Francisco Massa, Adam Lerer, James Bradbury, Gregory Chanan, Trevor Killeen, Zeming Lin, Natalia Gimelshein, Luca Antiga, Alban Desmaison, Andreas Köpf, Edward Z. Yang, Zachary DeVito, Martin Raison, Alykhan Tejani, Sasank Chilamkurthy, Benoit Steiner, Lu Fang, Junjie Bai, and Soumith Chintala. Pytorch: An imperative style, high-performance deep learning library. In Hanna M. Wallach, Hugo Larochelle, Alina Beygelzimer, Florence d’Alché-Buc, Emily B. Fox, and Roman Garnett (eds.), Advances in Neural Information Processing Systems 32: Annual Conference on Neural Information Processing Systems 2019, NeurIPS 2019, December 8-14, 2019, Vancouver, BC, Canada, pp. 8024–8035, 2019. URL https://proceedings.neurips.cc/paper/2019/hash/ bdbca288fee7f92f2bfa9f7012727740-Abstract.html.

Kashif Rasul, Arjun Ashok, Andrew Robert Williams, Arian Khorasani, George Adamopoulos, Rishika Bhagwatkar, Marin Bilos, Hena Ghonia, Nadhir Vincent Hassen, Anderson Schneider, Sahil Garg, Alexandre Drouin, Nicolas Chapados, Yuriy Nevmyvaka, and Irina Rish. Lag-llama: Towards foundation models for time series forecasting. CoRR, abs/2310.08278, 2023. doi: 10. 48550/ARXIV.2310.08278. URL https://doi.org/10.48550/arXiv.2310.08278.

Avirup Saha, Prerna Agarwal, Sambit Ghosh, Neelamadhav Gantayat, and Renuka Sindhgatta. Towards business process observability. In Proceedings ofthe 7th Joint International Conference on Data Science & Management of Data (11th ACM IKDD CODS and 29th COMAD), pp. 257–265, 2024.

Lifeng Shen, Zhuocong Li, and James T. Kwok. Timeseries anomaly detection using temporal hierarchical one-class network. In Hugo Larochelle, Marc’Aurelio Ranzato, Raia Hadsell, Maria-Florina Balcan, and Hsuan-Tien Lin (eds.), Advances in Neural Information Processing Systems

33: Annual Conference on Neural Information Processing Systems 2020, NeurIPS 2020, December 6-12, 2020, virtual, 2020. URL https://proceedings.neurips.cc/paper/2020/ hash/97e401a02082021fd24957f852e0e475-Abstract.html.

Xiaoming Shi, Shiyu Wang, Yuqi Nie, Dianqi Li, Zhou Ye, Qingsong Wen, and Ming Jin. Time-moe: Billion-scale time series foundation models with mixture of experts. CoRR, abs/2409.16040, 2024. doi: 10.48550/ARXIV.2409.16040. URL https://doi.org/10.48550/arXiv.2409. 16040.

Ya Su, Youjian Zhao, Chenhao Niu, Rong Liu, Wei Sun, and Dan Pei. Robust anomaly detection for multivariate time series through stochastic recurrent neural network. In Ankur Teredesai, Vipin Kumar, Ying Li, Rómer Rosales, Evimaria Terzi, and George Karypis (eds.), Proceedings ofthe 25th ACM SIGKDD International Conference on Knowledge Discovery & Data Mining, KDD 2019, Anchorage, AK, USA, August 4-8, 2019, pp. 2828–2837. ACM, 2019. doi: 10.1145/3292500. 3330672. URL https://doi.org/10.1145/3292500.3330672.

Mingtian Tan, Mike A Merrill, Vinayak Gupta, Tim Althoff, and Thomas Hartvigsen. Are language models actually useful for time series forecasting? In The Thirty-eighth Annual Conference on Neural Information Processing Systems, 2024.

Gerald Woo, Chenghao Liu, Akshat Kumar, Caiming Xiong, Silvio Savarese, and Doyen Sahoo. Unified training of universal time series forecasting transformers. In Forty-first International Conference on Machine Learning, ICML 2024, Vienna, Austria, July 21-27, 2024. OpenReview.net, 2024. URL https://openreview.net/forum?id=Yd8eHMY1wz.

Haixu Wu, Jiehui Xu, Jianmin Wang, and Mingsheng Long. Autoformer: Decomposition transformers with auto-correlation for long-term series forecasting. In Marc’Aurelio Ranzato, Alina Beygelzimer, Yann N. Dauphin, Percy Liang, and Jennifer Wortman Vaughan (eds.), Advances in Neural Information Processing Systems 34: Annual Conference on Neural Information Processing Systems 2021, NeurIPS 2021, December 6-14, 2021, virtual, pp. 22419–22430, 2021. URL https://proceedings.neurips.cc/paper/2021/hash/ bcc0d400288793e8bdcd7c19a8ac0c2b-Abstract.html.

Haixu Wu, Tengge Hu, Yong Liu, Hang Zhou, Jianmin Wang, and Mingsheng Long. Timesnet: Temporal 2d-variation modeling for general time series analysis. In The Eleventh International Conference on Learning Representations, ICLR 2023, Kigali, Rwanda, May 1-5, 2023. OpenReview.net, 2023. URL https://openreview.net/forum?id=ju\_Uqw384Oq.

Haowen Xu, Wenxiao Chen, Nengwen Zhao, Zeyan Li, Jiahao Bu, Zhihan Li, Ying Liu, Youjian Zhao, Dan Pei, Yang Feng, Jie Chen, Zhaogang Wang, and Honglin Qiao. Unsupervised anomaly detection via variational auto-encoder for seasonal kpis in web applications. In Pierre-Antoine Champin, Fabien Gandon, Mounia Lalmas, and Panagiotis G. Ipeirotis (eds.), Proceedings of the 2018 World Wide Web Conference on World Wide Web, WWW 2018, Lyon, France, April 23-27, 2018, pp. 187–196. ACM, 2018. doi: 10.1145/3178876.3185996. URL https://doi.org/ 10.1145/3178876.3185996.

Jiarui Yang, Tao Dai, Naiqi Li, Junxi Wu, Peiyuan Liu, Jinmin Li, Jigang Bao, Haigang Zhang, and Shutao Xia. Generative pre-trained diffusion paradigm for zero-shot time series forecasting. CoRR, abs/2406.02212, 2024. doi: 10.48550/ARXIV.2406.02212. URL https://doi.org/ 10.48550/arXiv.2406.02212.

Ailing Zeng, Muxi Chen, Lei Zhang, and Qiang Xu. Are transformers effective for time series forecasting? In Brian Williams, Yiling Chen, and Jennifer Neville (eds.), Thirty-Seventh AAAI Conference on Artificial Intelligence, AAAI 2023, Thirty-Fifth Conference on Innovative Applications of Artificial Intelligence, IAAI 2023, Thirteenth Symposium on Educational Advances in Artificial Intelligence, EAAI 2023, Washington, DC, USA, February 7-14, 2023, pp. 11121–11128. AAAI Press, 2023.

Yunhao Zhang, Minghao Liu, Shengyang Zhou, and Junchi Yan. UP2ME: univariate pre-training to multivariate fine-tuning as a general-purpose framework for multivariate time series analysis. In Forty-first International Conference on Machine Learning, ICML 2024, Vienna, Austria, July 21-27, 2024. OpenReview.net, 2024. URL https://openreview.net/forum?id= aR3uxWlZhX.

Haoyi Zhou, Shanghang Zhang, Jieqi Peng, Shuai Zhang, Jianxin Li, Hui Xiong, and Wancai Zhang. Informer: Beyond efficient transformer for long sequence time-series forecasting. In Thirty-Fifth AAAI Conference on Artificial Intelligence, AAAI 2021, Thirty-Third Conference on Innovative Applications of Artificial Intelligence, IAAI 2021, The Eleventh Symposium on Educational Advances in Artificial Intelligence, EAAI 2021, Virtual Event, February 2-9, 2021, pp. 11106–11115. AAAI Press, 2021. doi: 10.1609/AAAI.V35I12.17325. URL https://doi. org/10.1609/aaai.v35i12.17325.

Tian Zhou, Ziqing Ma, Qingsong Wen, Xue Wang, Liang Sun, and Rong Jin. Fedformer: Frequency enhanced decomposed transformer for long-term series forecasting. In Kamalika Chaudhuri, Stefanie Jegelka, Le Song, Csaba Szepesvári, Gang Niu, and Sivan Sabato (eds.), International Conference on Machine Learning, ICML 2022, 17-23 July 2022, Baltimore, Maryland, USA, volume 162 of Proceedings ofMachine Learning Research, pp. 27268–27286. PMLR, 2022. URL https://proceedings.mlr.press/v162/zhou22g.html.

Tian Zhou, Peisong Niu, Xue Wang, Liang Sun, and Rong Jin. One fits all: Power general time series analysis by pretrained LM. In Alice Oh, Tristan Naumann, Amir Globerson, Kate Saenko, Moritz Hardt, and Sergey Levine (eds.), Advances in Neural Information Processing Systems 36: Annual Conference on Neural Information Processing Systems 2023, NeurIPS 2023, New Orleans, LA, USA, December 10 - 16, 2023, 2023. URL http://papers.nips.cc/paper\_files/paper/2023/hash/ 86c17de05579cde52025f9984e6e2ebb-Abstract-Conference.html.

## A THE USE OF LARGE LANGUAGE MODELS

LLMs were used only occasionally to help polish the writing (propose new words, grammar and spelling correction). All technical ideas, experimental designs, analyses, conclusions, writing were developed and carried out entirely by the authors. The authors have full responsibility for the final text.

## B TECHNICAL APPENDICES AND SUPPLEMENTARY MATERIAL

## B.1 ADDITIONAL RELATED WORK

LLM Empowered TSFMs: This line of works follow the paradigm that freeze LLM encoder backbones while simultaneously fine-tuning/adapting the input and projection heads for forecasting, and notable ones include Time-LLM(Jin et al., 2024), LLM4TS(Chang et al., 2024), GTP4TS(Zhou et al., 2023), UniTime(Liu et al., 2024a), Chronos(Ansari et al., 2024) and Tempo(Cao et al., 2024). This effectiveness of this paradigm is currently under debate in the sense that some works present promising results while the latest ablation studies show the counterpart (Tan et al., 2024).

Table 12 highlights the key distinctions between our approach and existing SOTA models. First, whereas prior TSFMs primarily rely on temporal information from discrete scalar values, our method uniquely integrates both temporal and frequency-domain features through a Fourier attention mechanism that captures time granularity-aware representations. Second, previous models often require downstream task-specific customization at the token, pre-training strategy, or model level. In contrast, our approach introduces a hybrid masking-based pre-training strategy that unifies reconstruction and autoregressive objectives, enabling generative-task-agnostic adaptation without additional modifications.

## B.2 DETAILS OF IMPLEMENTATION AND EXPERIMENTAL SETTINGS

## B.2.1 DATASETS DESCRIPTION

We use the UTSD-12G dataset, released by (Liu et al., 2024b), for pre-training. The Unified Time Series Dataset (UTSD) includes seven domains: Energy, Environment, Health, IoT, Nature, Transportation, and Web, with varying sampling frequencies. It contains up to 1 billion time points and hierarchical structures, supporting large-scale time series model research. The overall statistics of UTSD-12G is shown in Table 13.

For downstream tasks such as long-term forecasting and imputation, we conduct experiments on five widely used public datasets from (Wu et al., 2021): ETTh, ETTm, Weather, Electricity, and Traffic. For anomaly detection, we utilize five popular datasets: SMD (Su et al., 2019), MSL, SMAP (Hundman et al., 2018), SWaT (Mathur & Tippenhauer, 2016), and PSM (Abdulaal et al., 2021). For classification, we select ten standard datasets from Bagnall et al. (2018): EthanolConcentration, FaceDetection, Handwriting, Heartbeat, JapaneseVowels, PEMS-SF, SelfRegulationSCP1, SelfRegulationSCP2, SpokenArabicDigits, and UWaveGestureLibrary. Dataset statistics for these tasks are summarized in Tables 14, 15, and16. Among these datasets, the ETTm dataset represents the longest-range testing scenario, spanning over 725 days and containing up to 69,680 time points at a 15-minute sampling interval.

## B.2.2 BASELINE MODEL SELECTION

We summarize the baseline models in Table17. We classify these models into four categories, including LLM-enhanced models for TS analysis, MLP-based models, Transformer-based models, and TSFMs. The TSFMs are further divided into two sub-categories: task-specific foundation models and multi-task foundation models. Since each model has its own design goals and experimental settings, it is challenging to align them all for reproducing their best results presented in papers. Therefore, we follow established protocols from previous works and select typical models as benchmarks for each downstream task, ensuring a fair comparison of GTM with SOTA results.

Table 12: Comparison between GTM and SOTA time series foundation models trained from scratch. The models are characterized by their approach to representation learning, ability to handle downstream tasks, and adaptability to multi-task scenarios. The list of the abbreviation of the table is: Temporal Domain: T. D., Frequency Domain: F. D., Anomaly Detection: AD., Inference Adaption: Inf. Ad.
<table><tr><td></td><td colspan="3">| Time Series Features |</td><td colspan="3">Downstream Tasks</td><td colspan="2">| Adaptability</td></tr><tr><td></td><td>|T. D. F. D. Time Gran. | Forecasting AD. Imputation CLF. | W/o Inf. Ad.</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td>PatchTST, Lag-Llama, GPD GPHT, TimesFM, MOIRAI, UTSD, TTMs, TIME-MOE</td><td>√</td><td>×</td><td>×</td><td>L</td><td>×</td><td>×</td><td>×</td><td>×</td></tr><tr><td>TimeSiam, LPTM</td><td>√</td><td>×</td><td>×</td><td>√</td><td>×</td><td>×</td><td>√</td><td>×</td></tr><tr><td>TIMER, UP2ME</td><td>√</td><td>×</td><td>×</td><td>√</td><td>√</td><td>√</td><td>× |</td><td>×</td></tr><tr><td>UniTS</td><td>√</td><td>X</td><td>×</td><td>√</td><td>√</td><td>√</td><td>√</td><td>×</td></tr><tr><td>GTM(ours)</td><td>√</td><td>√</td><td>L</td><td>√</td><td>√</td><td>√</td><td>√1</td><td>√</td></tr></table>

Table 13: Statistics of UTSD-12G dataset.

<table><tr><td>Domain</td><td>Dataset Number</td><td>Time Points</td><td>File Size</td><td>Freq.</td></tr><tr><td>Energy</td><td>3</td><td>175.06M</td><td>4334M</td><td>[4 sec, 30 min, Hourly]</td></tr><tr><td>Environment</td><td>39</td><td>31.54M</td><td>286M</td><td>[Hourly]</td></tr><tr><td>Health</td><td></td><td>289.72M</td><td>2685M</td><td>[1ms, 2ms, 4ms, 8ms]</td></tr><tr><td>IoT</td><td>1</td><td>165.4M</td><td>2067M</td><td>[20ms]</td></tr><tr><td>Nature</td><td>11</td><td>241.4M</td><td>2227M</td><td>[33ms, Hourly, 3h, Daily]</td></tr><tr><td>Transport</td><td>1</td><td>3.13M</td><td>72M</td><td>[Hourly]</td></tr><tr><td>Web</td><td>1</td><td>116.49M</td><td>388M</td><td>[Daily]</td></tr></table>

Table 14: Statistics of datasets for forecasting & imputation.
<table><tr><td>Dataset</td><td>Length</td><td>Dimension</td><td>Frequency</td></tr><tr><td>ETTh</td><td>17420</td><td>7</td><td>1 hour</td></tr><tr><td rowspan="3">ETTm Weather</td><td>69680</td><td>7</td><td>15 min</td></tr><tr><td>52696</td><td>21</td><td>10 min</td></tr><tr><td>26304 17544</td><td>321 862</td><td>1 hour 1 hour</td></tr></table>

## B.2.3 EXPERIMENTAL SETTINGS AND IMPLEMENTATION DETAILS

Pre-training In the pre-training stage, we trained our GTM model on the UTSD-12G dataset (Liu et al., 2024b). During data preprocessing, we defined a lookback window of 1440 timestamps and split the raw data into overlapping samples with a stride $\tau = 1 9 2$ . We then generated 15 patches with a patch size $L _ { p } = 9 6$ . To enable the model to learn both reconstruction and forecasting objectives, for each training instance, we empirically set the hyperparameter pred\_ratio to 0.3, and masked the last 30% of the sequence (tail masking) with probability pred\_ratio. For other critical model hyperparameters, we set the batch size to 1024 and the learning rate to $1 \times 1 0 ^ { - 5 }$ , using Adam as the optimizer with a cosine annealing learning rate decay. We trained for 30 epochs with an early stopping mechanism, and the decay steps were proportional to the number of training epochs. In the model backbone, we set the number of layers (N-stack) to 12 and the feature dimension to 768. The Fourier Knowledge Attention layer consisted of 5 attention modules, each with a low-rank matrix parameterized by AB, where $\mathbf { \bar { A } } \in \mathbb { R } ^ { 3 8 5 \times 1 } , B \in \mathbb { R } ^ { 1 \times 3 8 5 }$ . We provide pseudo-code of GTM architecture and pre-training strategy in Algorithm 1. Finally, we implemented the GTM model in PyTorch (Paszke et al., 2019) and trained it on 6 NVIDIA A100 40GB GPUs.

Fine-tune We present experimental settings for three generative downstream tasks.

• Long-term Forecasting For long-term forecasting, we directly reuse the pre-trained GTM model without any special adaptations, only removing the masking process. We dynamically choose look-back window in range [96, 1440] and forecast future time points $T \in \{ 9 6 , 1 9 2 , 3 3 6 , 7 2 0 \}$ . The results are compared with the best-performing results SOTA models presented in papers or source codes.

Table 15: Statistics of datasets for anomaly detection.
<table><tr><td>Dataset</td><td>Training size</td><td>Validation size</td><td>Test size</td><td>Dimension</td><td>Frequency</td><td>Anomaly rate</td></tr><tr><td>MSL</td><td>46653</td><td>11664</td><td>73729</td><td>55</td><td>1 min</td><td>10.5%</td></tr><tr><td>SMAP</td><td>108146</td><td>27037</td><td>427617</td><td>25</td><td>1 min</td><td>12.8%</td></tr><tr><td>SMD</td><td>566724</td><td>141681</td><td>708420</td><td>38</td><td>1 min</td><td>4.2%</td></tr><tr><td>SWaT</td><td>396000</td><td>99000</td><td>449919</td><td>51</td><td>1 sec</td><td>12.1%</td></tr><tr><td>PSM</td><td>105984</td><td>26497</td><td>87841</td><td>25</td><td>1 min</td><td>27.8%</td></tr></table>

Table 16: Statistics of datasets for classification.
<table><tr><td>Dataset</td><td>Train Cases</td><td>Test Cases</td><td>Dimensions</td><td>| Length</td><td>Classes</td></tr><tr><td>EthanolConcentration</td><td>261</td><td>263</td><td>3</td><td>1751</td><td>4</td></tr><tr><td>FaceDetection</td><td>5890</td><td>3524</td><td>144</td><td>62</td><td>2</td></tr><tr><td>Handwriting</td><td>150</td><td>850</td><td>3</td><td>152</td><td>26</td></tr><tr><td>Heartbeat</td><td>204</td><td>205</td><td>61</td><td>405</td><td>2</td></tr><tr><td>JapaneseVowels</td><td>270</td><td>370</td><td>12</td><td>29</td><td>9</td></tr><tr><td>PEMS-SF</td><td>267</td><td>173</td><td>963</td><td>144</td><td>7</td></tr><tr><td>SelfRegulationSCP1</td><td>268</td><td>293</td><td>6</td><td>896</td><td>2</td></tr><tr><td>SelfRegulationSCP2</td><td>200</td><td>180</td><td>7</td><td>1152</td><td>2</td></tr><tr><td>SpokenArabicDigits</td><td>6599</td><td>2199</td><td>13</td><td>93</td><td>10</td></tr><tr><td>UWaveGestureLibrary</td><td>120</td><td>320</td><td>3</td><td>315</td><td>8</td></tr></table>

Table 17: Selected SOTA baseline models for downstream tasks comparison.
<table><tr><td rowspan=1 colspan=2>Task</td><td rowspan=1 colspan=2>Method Types                       Method</td></tr><tr><td rowspan=5 colspan=2>Forecasting</td><td rowspan=1 colspan=1>LLM-Enhanced for TS</td><td rowspan=1 colspan=1>GPT4TS</td></tr><tr><td rowspan=1 colspan=1>MLP-based</td><td rowspan=1 colspan=1>DLinear</td></tr><tr><td rowspan=1 colspan=1>Transformer-based</td><td rowspan=1 colspan=1>PatchTST, FEDformer,Autoformer, Informer</td></tr><tr><td rowspan=1 colspan=1>task-specific foundation model</td><td rowspan=1 colspan=1>TTMs UTSD</td></tr><tr><td rowspan=1 colspan=1>multi-task foundation model</td><td rowspan=1 colspan=1>UniTS-SUP, UniTS-PMT,TimesNet</td></tr><tr><td rowspan=5 colspan=2>Anomaly Detection</td><td rowspan=1 colspan=1>LLM-Enhanced for TS</td><td rowspan=1 colspan=1>GPT4TS</td></tr><tr><td rowspan=1 colspan=1>MLP-based</td><td rowspan=1 colspan=1>DLinear</td></tr><tr><td rowspan=1 colspan=1>Transformer-based</td><td rowspan=1 colspan=1>PatchTST, FEDformer,Autoformer, Informer</td></tr><tr><td rowspan=1 colspan=1>task-specific foundation model</td><td rowspan=1 colspan=1>1</td></tr><tr><td rowspan=1 colspan=1>multi-task foundation model</td><td rowspan=1 colspan=1>TimesNet, UP2ME</td></tr><tr><td rowspan=3 colspan=2></td><td rowspan=1 colspan=1>LLM-Enhanced for TS</td><td rowspan=1 colspan=1>GPT4TS</td></tr><tr><td rowspan=1 colspan=1>MLP-based</td><td rowspan=1 colspan=1>DLinear</td></tr><tr><td rowspan=1 colspan=1>Impution</td><td rowspan=1 colspan=1>Transformer-based</td><td rowspan=1 colspan=1>PatchTST, FEDformer,Autoformer Informer</td></tr><tr><td rowspan=2 colspan=2></td><td rowspan=1 colspan=1>task-specific foundation model</td><td rowspan=1 colspan=1>UTSD</td></tr><tr><td rowspan=1 colspan=1>multi-task foundation model</td><td rowspan=1 colspan=1>TimesNet UP2ME</td></tr><tr><td rowspan=2 colspan=2></td><td rowspan=1 colspan=1>LLM-Enhanced for TS</td><td rowspan=1 colspan=1>GPT4TS</td></tr><tr><td rowspan=1 colspan=1>MLP-based</td><td rowspan=1 colspan=1>1</td></tr><tr><td rowspan=1 colspan=2>Classification</td><td rowspan=1 colspan=1>Transformer-based</td><td rowspan=1 colspan=1>iTransformer</td></tr><tr><td rowspan=2 colspan=2></td><td rowspan=1 colspan=1>task-specific foundation model</td><td rowspan=1 colspan=1>1</td></tr><tr><td rowspan=1 colspan=2>multi-task foundation model|UniTS-SUP, UniTS-PMT, TimesNet</td></tr></table>

• Imputation To align with benchmark settings, we follow the protocol proposed by (Zhou et al., 2023) for imputation tasks. We use point-wise missing ratios of {12.5%, 25%, 37.5%, 50%} at the time-point level for interpolation, omitting the patching process. For all other aspects, we reuse the settings from the pre-training stage.

Algorithm 1 GTM pre-train strategy   
Require: : Input look\_back time series x, $x \in \mathbb { R } ^ { L \times C }$ ; look\_back window length $L ,$ number of   
channels or variables $C ;$ number of patches $N _ { p } ;$ patch length $L _ { p } ;$ no. of masked patch $N _ { m p } ;$ no.   
of reconstruction patch label $N _ { r p } ;$ no. of total patches $N _ { t o t a l } = N _ { m p } + N _ { r p } ;$ patch embedding   
dimension D.   
1: ▷ CI and Patching:   
2: $P = \mathbf { P a t c h } ( \mathbf { C I } ( x ) )$ ${ \sf \sf P } \in \mathbb { R } ^ { N _ { p } \times L _ { p } }$   
3: ▷ Masking:   
4: $X _ { i n } = [ P _ { c r p t } , S _ { i n } ]$ ▷ $X _ { i n } \in \mathbb { R } ^ { ( N _ { m p } + N _ { r p } ) \times L _ { p } }$   
5: ▷ Embedding:   
6: $H _ { i n } ^ { 0 } = E m b e d d i n g ( X _ { i n } )$ ▷ $H _ { i n } ^ { 0 } \in \mathbb { R } ^ { N _ { t o t a l } \times D }$   
7: for i = 1 to N do ▷ through GTM blocks   
8: ▷ Temporal attention:   
9: $H _ { T e m A t t O u t } ^ { n - 1 } = S e l f A t t e n t i o n ( H _ { i n } ^ { n - 1 } )$ ▷ $H _ { T e m A t t O u t } ^ { n - 1 } \in \mathbb { R } ^ { N _ { t o t a l } \times D }$   
10: ▷ Fourier attention:   
11: $H _ { o u t } ^ { n } = F o u r i e r A t t e n t i o n ( H _ { T e m A t t O u t } ^ { n - 1 } )$ ▷ $H _ { o u t } ^ { n } \in \mathbb { R } ^ { N _ { t o t a l } \times D }$   
12: end for   
13: ▷ Output Projection:   
14: $X _ { o u t } = M L P ( H _ { o u t } ^ { N } )$ ▷ $X _ { o u t } \in \mathbb { R } ^ { N _ { t o t a l } \times L _ { p } }$   
15: return $X _ { o u t }$

• Anomaly Detection We use a common adjustment strategy (Xu et al., 2018; Su et al., 2019; Shen et al., 2020) for anomaly detection: if an anomaly is detected at any time point in an abnormal segment, all anomalies in that segment are considered detected. This approach is based on the fact that detecting one abnormal point usually triggers an alert for the entire segment in real-world scenarios. We calculate F1-scores for each datasets to evaluate the results. the As we do in other generative tasks, we directly reuse the GTM model settings from the pre-training stage.

• Classification For discriminative tasks such as classification, we replace the projection head to output class label probabilities instead of future time step predictions, while keeping the rest of the model architecture unchanged to ensure smoothly adaptation. We employ cross-entropy loss, aiming to minimize the divergence between the predicted and true class distributions, which is equivalent to maximizing the log-likelihood of the correct label. Model performance is evaluated using accuracy, enabling direct comparison between GTM and SOTA TSFMs.

## B.3 FULL RESULTS

Due to space limitations in the main body of the paper, we provide the full experimental results in this section, to complement the discussion in section 4.

## B.3.1 FORECASTING

Table 18 demonstrates the full results of long-term forecasting. it shows that GTM outperforms all the SOTA models, achieving the best result in 21 and second best in 22 out of total 50 tests. The second best model PatchTST, achieves the best in 14 and second best in 15.

Table 18: Full results of MSE and MAE for long-term forecasting. We conduct experiments for different length T ∈ {96, 192, 336, 720}. Bold and underline numbers denote the best and the 2nd-best results, respectively.
<table><tr><td>Models</td><td></td><td>GTM</td><td></td><td></td><td>GPT4TS [UniTS-PMT|</td><td></td><td></td><td>TTME</td><td></td><td>PatchTST</td><td></td><td>TimesNet |</td><td>DLinear</td><td></td><td>[FEDformer|Autoformer|</td><td></td><td></td><td></td><td>Informer</td></tr><tr><td>Dataset</td><td></td><td></td><td></td><td>|T |MSE MAE|MSE MAE|MSE MAE |I</td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td></td><td>MSE MAE|MSE MAE|MSE MAE|MSE MAE|MSE MAE|MSE MAE|</td><td></td><td></td><td></td><td>MSE MAE</td><td></td></tr><tr><td rowspan="4">ETTh1</td><td>96</td><td>|.360</td><td>.398</td><td>.376.397</td><td></td><td>.390 .411</td><td>.363</td><td></td><td></td><td>.370.400</td><td>.384.402</td><td></td><td>|.375 .399</td><td>.376</td><td>.415</td><td>.435</td><td>.446</td><td></td><td>.865.713</td></tr><tr><td>192 336</td><td>.397 .420</td><td>.422</td><td>.416</td><td>.418</td><td>.432 .438</td><td></td><td>.394</td><td>.413</td><td>.429</td><td>.436</td><td>.429</td><td>.405.416</td><td></td><td>.423 .446</td><td>.456</td><td>.457</td><td></td><td>1.008.792</td></tr><tr><td>720</td><td>.438</td><td>.437</td><td>.442</td><td>.433</td><td>.480</td><td>.460</td><td>.403</td><td>.422</td><td>.440</td><td>.491</td><td>.469</td><td>.439</td><td>9.443</td><td>.444 .462</td><td>.486</td><td>.487</td><td></td><td>1.107.809</td></tr><tr><td>Avg</td><td>.404</td><td>.457 429</td><td>.477 .427</td><td>.456 .426</td><td>.542 .508 .454</td><td></td><td>.449</td><td>.447</td><td>.468</td><td>.521</td><td>.500</td><td>.472</td><td>.490</td><td>.469 .492</td><td>.515</td><td>.517</td><td>1.181.865</td><td></td></tr><tr><td></td><td></td><td></td><td></td><td></td><td></td><td>.461</td><td>.402</td><td></td><td>.413</td><td>.434</td><td>.458</td><td>.450</td><td>.422</td><td>.437 .428</td><td>.453</td><td>.473</td><td>.476</td><td>1.040.795</td><td></td></tr><tr><td rowspan="5">ETTm1</td><td>96 192</td><td>|.282</td><td>2.341</td><td>.292</td><td>.346</td><td></td><td>.293</td><td></td><td></td><td>.293.346</td><td></td><td>.338.375</td><td>.299</td><td>.343</td><td>.326 .390</td><td>.510</td><td>.492</td><td></td><td>.672.571</td></tr><tr><td></td><td>.325</td><td>.366</td><td>.332</td><td>.372</td><td></td><td></td><td>.335</td><td></td><td>.333</td><td>.370</td><td>.374 .387</td><td>.335</td><td>.365</td><td>.365</td><td>.415</td><td>.514</td><td>.495</td><td>.795.669</td></tr><tr><td>336</td><td>.353</td><td>.385</td><td>.366</td><td>.394</td><td></td><td></td><td>.364</td><td>.369</td><td>.392</td><td>.410</td><td>.411</td><td>.369</td><td>.386</td><td>.392</td><td>.425 .510</td><td>.492</td><td></td><td>1.212.871</td></tr><tr><td>720</td><td>.396</td><td>.410</td><td>.417</td><td>.421</td><td></td><td></td><td>.408</td><td>.416</td><td>.420</td><td>.478</td><td>.450</td><td>.425</td><td>.421</td><td>.446 .458</td><td>.527</td><td>.493</td><td></td><td>1.166.823</td></tr><tr><td>|Aνg|</td><td>.339</td><td>.376</td><td>.352</td><td>.383</td><td></td><td>350</td><td></td><td>.352</td><td>.382</td><td>.400</td><td>.406</td><td>.357</td><td>.378</td><td>.382 .422</td><td>.515</td><td>.493</td><td>.961.734</td><td></td></tr><tr><td rowspan="5">Weather</td><td>96 192</td><td></td><td>|.147.197</td><td>.162</td><td>.212</td><td>.157</td><td>.206</td><td>|.154</td><td>.149</td><td>.198</td><td>.172</td><td>.220</td><td>.176</td><td>.237</td><td>.238</td><td>.314</td><td>.249 .329</td><td></td><td>.300.384</td></tr><tr><td>336</td><td>.192 .250</td><td>.241</td><td>.204</td><td>.248</td><td>.208</td><td>.251</td><td>.207</td><td></td><td>.194</td><td>.241</td><td>.219 .261</td><td>.220</td><td>.282</td><td>.325</td><td>.370</td><td>.325</td><td>.370</td><td>.598 .544</td></tr><tr><td></td><td></td><td>.291</td><td>.254</td><td>.286</td><td>.264</td><td>.291</td><td>.250</td><td>.245</td><td>.282</td><td>.280</td><td>.306</td><td>.265</td><td>.319</td><td>.351</td><td>.391 .351</td><td>.391</td><td></td><td>.578.523</td></tr><tr><td>720</td><td>.310</td><td>.334</td><td>.326</td><td>.337</td><td>.344 .344</td><td>.324</td><td></td><td>.314</td><td>.334</td><td>.365</td><td>.359</td><td>.323</td><td>3.362</td><td>.415 .426</td><td>.415</td><td>.426</td><td></td><td>1.059.741</td></tr><tr><td>|Aνg|</td><td>.225</td><td>.266</td><td>.237</td><td>.270 .243</td><td>.273</td><td>.234</td><td></td><td>225</td><td>.263</td><td>.259</td><td>.287</td><td>.246 .300</td><td></td><td>.332 .375</td><td>.335</td><td>.379</td><td>.634 .548</td><td></td></tr><tr><td rowspan="5">Traffic</td><td>96 192</td><td>|.351</td><td>.250</td><td>.388</td><td>.282</td><td>.465</td><td>.298</td><td>.372</td><td>.360</td><td>.249</td><td>.593</td><td>.321</td><td>.410</td><td>.282</td><td>.576</td><td>.359</td><td>.597 .371</td><td>.719</td><td>.391</td></tr><tr><td></td><td>.373</td><td>.260</td><td>.407</td><td>.290</td><td>.484</td><td>.306</td><td>.365</td><td></td><td>.379</td><td>.256</td><td>.617 .336</td><td>.423</td><td>.287</td><td>.610</td><td>.380</td><td>.607</td><td>.382</td><td>.696</td><td>.379</td></tr><tr><td>336</td><td>.388</td><td>.267</td><td>.412</td><td>.294</td><td>.494</td><td>.312</td><td>.379</td><td></td><td>.392 .264</td><td></td><td>.629</td><td>.336</td><td>.436 .296</td><td>.608</td><td>.375</td><td>.623</td><td>.387</td><td>.777</td><td>.420</td></tr><tr><td>720</td><td>.428</td><td>.288</td><td>.450</td><td>.312</td><td>.534</td><td>.335</td><td>.425</td><td></td><td>.432 .286</td><td></td><td>.640.350</td><td></td><td>.466.315</td><td></td><td>.621.375</td><td>.639</td><td>.395</td><td></td><td>.864.472</td></tr><tr><td>|Aνg| .385</td><td></td><td>.266</td><td>.414 .294</td><td></td><td>.494</td><td>.313</td><td>.385</td><td></td><td>.390.263</td><td></td><td>.620 .336</td><td></td><td>.433 .295</td><td>.603</td><td>.372</td><td>.616</td><td>.383</td><td>.764 .416</td><td></td></tr><tr><td rowspan="5">Electricity</td><td>96 |.131 192 .149</td><td></td><td>.225</td><td>.139</td><td>.238</td><td>.157</td><td>.258</td><td>.129</td><td></td><td>129 .222</td></table>

We further conduct error bar analysis by running 10 independent trials for long-term forecasting tasks. The 95% confidence interval for each metric is calculated as $t _ { 0 . 0 2 5 , n - 1 } \times { \frac { \mathrm { s t d } } { \sqrt { n } } }$ , where $t _ { 0 . 0 2 5 , n - 1 }$ is the 97.5th percentile of the Student’s t-distribution with n − 1 degrees of freedom. For n = 10 runs, it is approximately 2.26. As shown in Table 19, the error bars for both MSE and MAE across all prediction lengths and datasets are consistently low, indicating high reliability and stability of the reported results.

To provide a comprehensive baseline comparison for long-term forecasting tasks, we further include two recent TSFMs, Sundial-SmallLiu et al. (2025) and Time-MOE-BaseShi et al. (2024), both of which are comparable to GTM in model size and are evaluated under similar experimental settings. Note that Time-MOE-Base was not evaluated on the Electricity dataset; therefore, best count statistics are reported both for all tasks and for the subset where Time-MOE-Base results are available. As shown in Table 20, GTM achieves the best performance on 13 out of 20 metrics overall, and on 8 out of 15 metrics when directly compared with Time-MOE-Base (numbers in parentheses in the table), slightly outperforming the Time-MOE-Base model. In contrast, Sundial-Small achieves the best result in only one case. These results demonstrate GTM’s strong competitiveness and robustness across diverse datasets and prediction horizons.

For more experiments on challenging, real-world datasets, we have identified two such kind of datasets that have not yet been over exploited: one is an open PV(PhotoVoltaic) solar energy forecasting datasetCarreira Pedro et al. (2019), and the other is the L2C (lead-to-cash) datasetSaha et al. (2024), which combines observations of Business Key Performance Indicators (Biz-KPIs) and IT events. We also have reproduced two SOTA models, PatchTST and TimesNet, conducting experiments on forecasting with various prediction length. Table 21 shows that GTM consistently delivers SOTA performance across both the PV and L2C datasets, achieving the best results in most test cases for both MSE and MAE metrics. The most significant improvement of GTM over competing methods is observed on the L2C dataset with a prediction length of 720. For MSE, GTM achieves a score of 0.7170, outperforming the second-best method (TimesNet, 1.2984) which means a 44.8% reduction.

Table 19: 95% CI error bar analysis for forecasting tasks.
<table><tr><td rowspan=1 colspan=1>Dataset</td><td rowspan=1 colspan=1>pred_len</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MSE error-bar</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MAE error-bar</td></tr><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>96</td><td rowspan=1 colspan=1>0.3611</td><td rowspan=1 colspan=1>±0.00093</td><td rowspan=1 colspan=1>0.3991</td><td rowspan=1 colspan=1>±0.00072</td></tr><tr><td rowspan=4 colspan=1>ETTh1</td><td rowspan=2 colspan=1>192336</td><td rowspan=1 colspan=1>0.3990</td><td rowspan=1 colspan=1>±0.00099</td><td rowspan=1 colspan=1>0.4241</td><td rowspan=1 colspan=1>±0.00099</td></tr><tr><td rowspan=1 colspan=1>0.4236</td><td rowspan=1 colspan=1>±0.00099</td><td rowspan=1 colspan=1>0.4395</td><td rowspan=1 colspan=1>±0.00099</td></tr><tr><td rowspan=2 colspan=1>720Avg.</td><td rowspan=1 colspan=1>0.4428</td><td rowspan=1 colspan=1>±0.00344</td><td rowspan=1 colspan=1>0.4643</td><td rowspan=1 colspan=1>±0.00265</td></tr><tr><td rowspan=1 colspan=1>0.4066</td><td rowspan=1 colspan=1>±0.00157</td><td rowspan=1 colspan=1>0.4318</td><td rowspan=1 colspan=1>±0.00136</td></tr><tr><td rowspan=5 colspan=1>ETTm1</td><td rowspan=1 colspan=1>96</td><td rowspan=1 colspan=1>0.2828</td><td rowspan=1 colspan=1>±0.0014</td><td rowspan=1 colspan=1>0.3430</td><td rowspan=1 colspan=1>±0.0010</td></tr><tr><td rowspan=4 colspan=1>192336720Avg.</td><td rowspan=1 colspan=1>0.3304</td><td rowspan=1 colspan=1>±0.0022</td><td rowspan=1 colspan=1>0.3698</td><td rowspan=1 colspan=1>±0.0005</td></tr><tr><td rowspan=1 colspan=1>0.3580</td><td rowspan=1 colspan=1>±0.0021</td><td rowspan=1 colspan=1>0.3890</td><td rowspan=2 colspan=1>±0.0009±0.0016</td></tr><tr><td rowspan=1 colspan=1>0.4040</td><td rowspan=1 colspan=1>±0.0020</td><td rowspan=1 colspan=1>0.4122</td></tr><tr><td rowspan=1 colspan=1>0.3438</td><td rowspan=1 colspan=1>±0.0019</td><td rowspan=1 colspan=1>0.3785</td><td rowspan=1 colspan=1>±0.0010</td></tr><tr><td rowspan=5 colspan=1>Weather</td><td rowspan=5 colspan=1>96192336720Avg.</td><td rowspan=1 colspan=1>0.1474</td><td rowspan=1 colspan=1>±0.00043</td><td rowspan=1 colspan=1>0.1983</td><td rowspan=1 colspan=1>±0.00050</td></tr><tr><td rowspan=1 colspan=1>0.1943</td><td rowspan=1 colspan=1>±0.00107</td><td rowspan=1 colspan=1>0.2427</td><td rowspan=1 colspan=1>±0.00115</td></tr><tr><td rowspan=2 colspan=1>0.24450.3100</td><td rowspan=1 colspan=1>±0.00014</td><td rowspan=1 colspan=1>0.2876</td><td rowspan=2 colspan=1>±0.00021±0.00115</td></tr><tr><td rowspan=1 colspan=1>±0.00229</td><td rowspan=1 colspan=1>0.3355</td></tr><tr><td rowspan=1 colspan=1>0.2241</td><td rowspan=1 colspan=1>±0.00099</td><td rowspan=1 colspan=1>0.2660</td><td rowspan=1 colspan=1>±0.00079</td></tr></table>

For MAE, GTM attains a value of 0.5218 compared to PatchTST’s 0.8460, resulting in a 38.3% reduction.

## B.3.2 IMPUTATION

Table22 provides the full results of Imputation for various data missing ratios of {12.5%, 25%, 37.5%, 50%} at the time-point level. Except for the Electricity dataset (where it achieved second-best performance), GTM outperforms all other methods in other experiments.

## B.3.3 EXTENDED ANOMALY DETECTION

Recent work by (Liu & Paparrizos, 2024) has highlighted several critical challenges in time series anomaly detection, including flawed datasets and biased evaluation metrics. To provide a more comprehensive evaluation of our model, we utilize the TSB-AD benchmark, which features an extensive and carefully curated collection of datasets, widely used measures, along with broad coverage of TSFMs testing results. Table 23 presents the mean accuracy scores across the TSB-AD-U datasets using various evaluation metrics. Compared to SOTA TSFMs such as MOMENT, TimesFM, Lag-Llama, Chronos, and other deep learning models, GTM achieves the best performance in 8 out of 9 metrics. These results demonstrate that GTM is highly adaptable and robust across diverse datasets and evaluation criteria.

## B.3.4 EFFECTIVENESS OF PRE-TRAINING

Forecasting Table 24 presents a detailed comparison between the pre-trained GTM model and the GTM model without pre-training. We also conduct experiments for different length $T \in$ {96, 192, 336, 720}. The results demonstrate that pre-trained GTM model outperforms the non-pretrained version, highlighting the benefit of the pre-training stage in leveraging general knowledge from large-scale datasets.

Imputation Table 25 provides detailed results of comparison in Imputation tasks between the pre-trained GTM model and the GTM model without pre-training. As described in Sec4.3, we also conduct experiment for different data missing ratios of {12.5%, 25%, 37.5%, 50%} at the time-point level. As expected, the pre-trained GTM model outperforms the non-pre-trained version in all tests, achieving significant improvements.

Table 20: Full MSE and MAE results for long-term forecasting on additional SOTA TSFMs: Time-MOE-Base and Sundial-Small. Experiments are conducted for prediction lengths $T \in$ {96, 192, 336, 720}. Bold numbers denote the best results.
<table><tr><td>Models</td><td></td><td colspan="2">GTM</td><td colspan="2">|Time-MOE-b| Sundial-s</td><td colspan="2"></td></tr><tr><td>dataset</td><td>|Pred_len|]</td><td>|MSE|MAE|MSE|</td><td></td><td></td><td>MAE</td><td>MSE |MAE</td><td></td></tr><tr><td rowspan="4">ETTh1</td><td>96 192</td><td>|0.360|0.398</td><td></td><td>|0.345</td><td>0.373</td><td>|0.341|0.381</td><td></td></tr><tr><td></td><td>0.397</td><td>0.422</td><td>0.372</td><td>0.396</td><td>0.381</td><td>0.408</td></tr><tr><td>336</td><td>0.420</td><td>0.437</td><td>0.389</td><td>0.412</td><td>0.405</td><td>0.424</td></tr><tr><td>720 Avg.</td><td>0.438 0.404</td><td>0.457 0.429</td><td>0.410 0.379</td><td>0.443 0.406</td><td>0.433</td><td>0.458 0.390|0.418</td></tr><tr><td rowspan="5">ETTm1</td><td>96</td><td>0.282</td><td>20.341|0.286|</td><td></td><td>0.334</td><td>|0.292|0.342</td><td></td></tr><tr><td>192</td><td>0.325</td><td>0.366</td><td>0.307</td><td>0.358</td><td>|0.337|</td><td>0.376</td></tr><tr><td>336</td><td>0.353</td><td>0.385</td><td>0.354</td><td></td><td></td><td></td></tr><tr><td>720</td><td>0.396</td><td>0.410</td><td>0.433</td><td>0.390</td><td></td><td>|0.370|0.401</td></tr><tr><td>Avg.</td><td>0.339</td><td>0.376</td><td>0.345</td><td>0.445 0.381</td><td>0.418 0.354</td><td>0.433 0.388</td></tr><tr><td rowspan="5">weather</td><td>96</td><td>0.147|</td><td>0.197</td><td>|0.151</td><td>0.203</td><td>|0.158|</td><td>0.206</td></tr><tr><td>192</td><td>0.192</td><td>0.241</td><td>0.195</td><td>0.246</td><td>0.205</td><td>0.253</td></tr><tr><td>336</td><td>0.250</td><td>0.291</td><td>0.247</td><td>0.288</td><td>0.254</td><td>0.290</td></tr><tr><td>720</td><td>0.310</td><td>0.334</td><td>0.352</td><td>0.366</td><td>0.315</td><td>0.336</td></tr><tr><td>Avg.</td><td>0.225</td><td>0.266</td><td>0.236</td><td>0.275</td><td>|0.233|</td><td>0.271</td></tr><tr><td rowspan="4">Electricity</td><td>96 192</td><td>|0.131|</td><td>|0.225|</td><td>一</td><td>一</td><td>|0.134|0.231</td><td></td></tr><tr><td>336</td><td>0.149 0.166</td><td>0.243 0.259</td><td>一 一</td><td>一 一</td><td>0.154 0.174</td><td>0.251 0.271</td></tr><tr><td>720</td><td>0.201</td><td>0.292</td><td>一</td><td>一</td><td>0.215</td><td>0.307</td></tr><tr><td>Avg.</td><td>0.161</td><td>0.254</td><td>一</td><td>1</td><td>0.169</td><td>0.265</td></tr><tr><td>Best Count|</td><td></td><td>|13(8)|</td><td>|12(7)|</td><td>6</td><td>8</td><td>1</td><td>0</td></tr></table>

## B.3.5 ABLATION TEST

Table 26 presents the full ablation results for forecasting tasks with varying prediction lengths, includes $\dot { T } \in \{ 9 6 , 1 9 2 , 3 3 6 , 7 2 0 \}$ time points. The comparison involves the complete GTM model, an advanced version of GTM without the frequency knowledge attention module, and a baseline version that includes only the temporal analysis module. The results demonstrate that the complete design of the GTM model effectively supports the learning of universal representations for MTS datasets with varying time granularities.

## B.3.6 SCALABILITY ANALYSIS

Figure 6 illustrates the data scalability analysis, while Table 27 provides the complete forecasting results using different pre-trained data sizes. The findings confirm that GTM follows scaling laws, where pre-training on larger datasets consistently enhances fine-tuning performance across diverse downstream tasks.

Table 21: Full results of MSE and MAE for long-term forecasting on PhotoVoltaic(PV) and Lead-tocash(L2C) datasets. Bold numbers denote the best results.
<table><tr><td rowspan=3 colspan=1>Dataset</td><td rowspan=3 colspan=1>Pred_len</td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td rowspan=2 colspan=2>GTM</td><td></td><td></td><td></td><td></td></tr><tr><td rowspan=1 colspan=2>PatchTST</td><td rowspan=1 colspan=2>TimesNet</td></tr><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td></tr><tr><td rowspan=6 colspan=1>L2C</td><td rowspan=6 colspan=1>96240720Avg.</td><td rowspan=6 colspan=1>0.44630.76920.71700.6442</td><td></td><td></td><td></td><td></td><td></td></tr><tr><td rowspan=3 colspan=1>0.35080.5359</td><td rowspan=2 colspan=1>0.3516</td><td></td><td></td><td></td></tr><tr><td rowspan=1 colspan=1>0.3143</td><td rowspan=2 colspan=1>0.33300.7345</td><td rowspan=2 colspan=1>0.35750.5598</td></tr><tr><td rowspan=1 colspan=1>0.7732</td><td rowspan=1 colspan=1>0.5670</td></tr><tr><td rowspan=2 colspan=1>0.52180.4695</td><td rowspan=1 colspan=1>1.3400</td><td rowspan=2 colspan=1>0.8460.5758</td><td rowspan=2 colspan=1>1.29840.7886</td><td rowspan=2 colspan=1>0.83740.5849</td></tr><tr><td rowspan=1 colspan=1>0.82160</td></tr><tr><td rowspan=2 colspan=1>PV</td><td rowspan=2 colspan=1>60240720Avg.</td><td rowspan=2 colspan=1>0.17630.30300.54760.3423</td><td rowspan=1 colspan=1>0.25040.3880</td><td rowspan=1 colspan=1>0.20170.3650</td><td rowspan=1 colspan=1>0.28920.4691</td><td rowspan=2 colspan=1>0.25780.36550.49280.3720</td><td rowspan=2 colspan=1>0.39210.46910.54140.4675</td></tr><tr><td rowspan=1 colspan=1>0.56160.4000</td><td rowspan=1 colspan=1>0.57800.3816</td><td rowspan=1 colspan=1>0.58520.4478</td></tr><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>Best_count</td><td rowspan=1 colspan=1>5</td><td rowspan=1 colspan=1>6</td><td rowspan=1 colspan=1>0</td><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>3</td><td rowspan=1 colspan=1>1</td></tr></table>

Table 22: Full results of Imputation. We conduct experiment for different data missing ratios of {12.5%, 25%, 37.5%, 50%} at the time-point level.
<table><tr><td colspan="2">Models</td><td colspan="2">GTM</td><td colspan="2">GPT4TS</td><td colspan="2">TimesNet</td><td colspan="2">PatchTST</td><td colspan="2">DLinear</td><td colspan="2">Fedformer</td><td colspan="2">Informer</td></tr><tr><td>Dataset</td><td>|Mask Ratio|MSE MAE|]</td><td></td><td></td><td></td><td></td><td>MSE MAE|MSE MAE|]</td><td></td><td>E|MSE MAE|MSE MAE|MSE MAE|MSE MAE</td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td rowspan="5">ETTh1</td><td>12.5%</td><td>.034.125</td><td></td><td>.043</td><td>.140</td><td>.057</td><td>.159</td><td>.093 .201</td><td>.151</td><td>.267</td><td>.070</td><td>.190</td><td></td><td>.114.234</td></tr><tr><td>25%</td><td>.046.143</td><td></td><td>.054</td><td>.156</td><td>.069</td><td>.178</td><td>.107 .217</td><td>.180</td><td>.292</td><td>.106</td><td>.236</td><td>.140</td><td>.262</td></tr><tr><td>37.5%</td><td>.059.163</td><td></td><td>.072</td><td>.180</td><td>.084.196</td><td></td><td>.120 .230</td><td></td><td>.215 .318</td><td>.124</td><td>.258</td><td></td><td>.174 .293</td></tr><tr><td>50%</td><td>.073.179</td><td></td><td>.107</td><td>.216</td><td>.102</td><td>.215</td><td>.141.248</td><td>.257</td><td>.347</td><td>.165</td><td>.299</td><td></td><td>.215.325</td></tr><tr><td>Avg.</td><td>.053 .152</td><td></td><td>.069</td><td>.173</td><td>.078</td><td>3.187</td><td>.115 .224</td><td>.201</td><td>.306</td><td>.117</td><td>.246</td><td>.161</td><td>.279</td></tr><tr><td rowspan="5">ETTm1</td><td>12.5%</td><td>.015 .082</td><td></td><td>.017</td><td>.085</td><td>.023</td><td>3.101</td><td>.041.130</td><td></td><td>.080.193</td><td></td><td>.052.166</td><td></td><td>.063.180</td></tr><tr><td>25%</td><td>.019 .090</td><td></td><td>.022</td><td>.096</td><td>.023</td><td>.101</td><td>.044.135</td><td></td><td>.080</td><td>.193</td><td>.052.166</td><td></td><td>.063.180</td></tr><tr><td>37.5%</td><td>.023 .100</td><td></td><td>.029</td><td>.111</td><td>.029</td><td>.111</td><td>.049.143</td><td>.103</td><td>.219</td><td>.069</td><td>9.191</td><td></td><td>.079.200</td></tr><tr><td>50%</td><td>.029.112</td><td></td><td>.040</td><td>.128</td><td>.036</td><td>.124</td><td>.055.151</td><td>.132</td><td>.248</td><td>.089</td><td>.218</td><td>.093</td><td>.218</td></tr><tr><td>Avg.</td><td>.021 .096</td><td></td><td>.028</td><td>.105</td><td>.027</td><td>.107</td><td>.047 .140</td><td>.093</td><td>.206</td><td>.062</td><td>2.177</td><td>.071</td><td>.188</td></tr><tr><td rowspan="5">Weather</td><td>12.5%</td><td>.026</td><td>.046</td><td>.026</td><td>.049</td><td>.025</td><td>.045</td><td>.029 9.049</td><td>.039</td><td>.084</td><td></td><td>.041.107</td><td>.218</td><td>.326</td></tr><tr><td>25%</td><td></td><td>.030.055</td><td></td><td>.028 .052</td><td>.029</td><td>.052</td><td>.031.053</td><td></td><td>.048.103</td><td></td><td>.064.163</td><td></td><td>.219.326</td></tr><tr><td>37.5%</td><td>.031.057</td><td></td><td>.033 .060</td><td></td><td>.031</td><td>.057</td><td>.035 .058</td><td></td><td>.057 .117</td><td>.107</td><td>.229</td><td></td><td>.222 .328</td></tr><tr><td>50%</td><td>.034 .061</td><td></td><td>.037 .065</td><td></td><td>.034</td><td>.062</td><td>.038 .063</td><td>.066</td><td>.134</td><td>.183</td><td>.312</td><td>.228</td><td>.331</td></tr><tr><td>Avg.</td><td>.030.054</td><td></td><td>.031.056</td><td></td><td>.030</td><td>.054</td><td>.060.144</td><td></td><td>.052.110</td><td></td><td>.099.203</td><td>.222</td><td>.328</td></tr><tr><td rowspan="5">Electricity</td><td>12.5%</td><td>.077</td><td>.191</td><td></td><td>.080.194</td><td>.085</td><td>.202</td><td>.055.160</td><td></td><td>.092</td><td>.214</td><td>.107 1.237</td><td></td><td>.037.093</td></tr><tr><td>25%</td><td>.084</td><td>.199</td><td>.087</td><td>.203</td><td>.089</td><td>.206</td><td>.065.175</td><td></td><td>.118</td><td>.247</td><td>.120</td><td>.251</td><td>.042.100</td><td></td></tr><tr><td>37.5%</td><td>.090</td><td>.206</td><td>.094</td><td>.211</td><td>.094</td><td>.213</td><td>.076.189</td><td></td><td>.144</td><td>.276</td><td>.136</td><td>.266</td><td>.049</td><td>.111</td></tr><tr><td>50%</td><td>.096</td><td>.215</td><td>.101</td><td>.220</td><td>.100</td><td>.221</td><td></td><td>.091 .208</td><td>.175</td><td>.305</td><td>.158</td><td>.284</td><td>.053</td><td>.114</td></tr><tr><td>Avg.</td><td>.086</td><td>.202</td><td>.090</td><td>.207</td><td>.092</td><td>.210</td><td></td><td>.072.183</td><td>.132</td><td>.260</td><td>.130.259</td><td></td><td>.045.104</td><td></td></tr></table>

## B.3.7 HYPER-PARAMETER ANALYSIS

The look-back window length and patch length are two critical hyperparameters in the GTM model. We conducted experiments with varying values for these parameters to analyze the model’s sensitivity. Table 28 shows that performance steadily improves as the patch length increases, while Table 29 demonstrates that both MAE and MSE results are consistently enhanced as the look-back window length is extended.

Table 23: Summary accuracy comparison of mean value on TSB-AD-U by various metrics. The best-performing method as per each metric is marked in bold.
<table><tr><td>Models\Metrics</td><td>AUC-PR</td><td>AUC-ROC</td><td>VUS-PR</td><td>VUS-ROC</td><td>Standard-F1</td><td>PA-F1</td><td>Event-based-F1</td><td>R-based-F1</td><td>Affiliation-F1</td></tr><tr><td>GTM</td><td>0.33</td><td>0.71</td><td>0.36</td><td>0.78</td><td>0.38</td><td>0.86</td><td>0.71</td><td>0.36</td><td>0.91</td></tr><tr><td>MOMENT (FT)</td><td>0.30</td><td>0.69</td><td>0.39</td><td>0.76</td><td>0.35</td><td>0.65</td><td>0.49</td><td>0.35</td><td>0.86</td></tr><tr><td>TimesFM</td><td>0.28</td><td>0.67</td><td>0.3</td><td>0.74</td><td>0.34</td><td>0.84</td><td>0.63</td><td>0.34</td><td>0.89</td></tr><tr><td>Lag-Llama</td><td>0.25</td><td>0.65</td><td>0.27</td><td>0.72</td><td>0.3</td><td>0.77</td><td>0.59</td><td>0.31</td><td>0.88</td></tr><tr><td>Chronos</td><td>0.26</td><td>0.66</td><td>0.27</td><td>0.73</td><td>0.32</td><td>0.83</td><td>0.61</td><td>0.33</td><td>0.88</td></tr><tr><td>TimesNet</td><td>0.18</td><td>0.61</td><td>0.26</td><td>0.72</td><td>0.24</td><td>0.67</td><td>0.47</td><td>0.21</td><td>0.86</td></tr><tr><td>FITS</td><td>0.17</td><td>0.61</td><td>0.26</td><td>0.73</td><td>0.23</td><td>0.65</td><td>0.42</td><td>0.2</td><td>0.86</td></tr><tr><td>AnomalyTransformer</td><td>0.08</td><td>0.5</td><td>0.12</td><td>0.56</td><td>0.12</td><td>0.53</td><td>0.34</td><td>0.14</td><td>0.77</td></tr></table>

Table 24: Full results of forecasting comparison between GTM and GTM w/o pre-train. We conduct experiments for different length T ∈ {96, 192, 336, 720}.
<table><tr><td rowspan=1 colspan=1>Models</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=4>GTM             GTM w/o pretrain</td></tr><tr><td rowspan=1 colspan=1>Dataset</td><td rowspan=1 colspan=1>pred_len</td><td rowspan=1 colspan=3>MSE         MAE</td><td rowspan=1 colspan=1>MSE   MAE</td></tr><tr><td rowspan=2 colspan=1>ETTh1</td><td rowspan=2 colspan=1>96192336720Avg.</td><td rowspan=2 colspan=3>0.360         0.3980.397         0.4220.420         0.4370.438         0.4570.404(+7.1%)0.429(+4.0%)</td><td rowspan=1 colspan=1>0.376   0.412</td></tr><tr><td rowspan=1 colspan=1>0.411   0.4280.454   0.4530.500   0.4970.435   0.447</td></tr><tr><td rowspan=3 colspan=1>ETTm1</td><td rowspan=3 colspan=1>96192336720Avg.</td><td rowspan=3 colspan=3>0.282         0.3410.325         0.3660.353         0.3850.396         0.4100.339(+3.3%)  0.376(3.3%)</td><td rowspan=2 colspan=1>0.291   0.3520.378</td></tr><tr><td rowspan=1 colspan=1>0.35 0.303</td></tr><tr><td rowspan=1 colspan=1>0.3970.415   0.4290.351   0.389</td></tr><tr><td rowspan=3 colspan=1>Weather</td><td rowspan=3 colspan=1>96192336720Avg.</td><td rowspan=3 colspan=3>0.147         0.1970.192         0.2410.250         0.2910.310         0.3340.225(+7.8%)0.266(+8.0%)</td><td rowspan=2 colspan=1>0.154   0.2040.212   0.267</td></tr><tr><td rowspan=2 colspan=1>0.244   0.289</td></tr><tr><td rowspan=1 colspan=2>8.0%)</td></tr><tr><td rowspan=2 colspan=1>Traffic</td><td rowspan=2 colspan=1>96192336720Avg.</td><td rowspan=2 colspan=3>0.351         0.2500.373         0.2600.388         0.2670.428         0.2880.385(+0.5%)0.266(+0.8%)</td><td rowspan=1 colspan=1></td></tr><tr><td rowspan=1 colspan=1>0.391   0.2700.432   0.2910.387   0.268</td></tr><tr><td rowspan=4 colspan=1>Electricity</td><td rowspan=4 colspan=1>96192336720Avg.</td><td rowspan=1 colspan=3>0.131         0.2250.149         0.243</td><td rowspan=1 colspan=1>0.132   0.2250.150   0.244</td></tr><tr><td rowspan=2 colspan=3>0.166         0.2590.201         0.292</td><td rowspan=1 colspan=1>0.170   0.262</td></tr><tr><td rowspan=1 colspan=1>0.203   0.294</td></tr><tr><td rowspan=1 colspan=3>0.161(+1.2%)0.254(+0.8%)</td><td rowspan=1 colspan=1>0.163   0.256</td></tr></table>

## B.3.8 MODEL EFFICIENCY ANALYSIS

We further analyze model efficiency by conducting experiments with longer prediction lengths and larger input look-back windows. As shown in Table 30, the inference time remains nearly constant even as both the look-back window and prediction length increase by an order of magnitude. This illustrates that GTM does not fully saturate the computational resources of the A100 GPU, demonstrating high efficiency at the current scales and is well-suited for practical deployment in real-world sub-second streaming applications.

Table 25: Full results of Imputation comparison between GTM and GTM w/o pre-training. We conduct experiments for varying data missing ratios of {12.5%, 25%, 37.5%, 50%} at the time-point level.
<table><tr><td>Models</td><td></td><td>GTM</td><td></td><td>GTM w/o pretrain</td></tr><tr><td>Dataset</td><td>Mask Ratio</td><td>MSE MAE</td><td>MSE</td><td>MAE</td></tr><tr><td rowspan="4">ETTh1</td><td>12.5% 25%</td><td>0.034</td><td>0.125 0.143</td><td>0.037</td><td>0.131 0.146</td></tr><tr><td>37.5%</td><td>0.046</td><td></td><td>0.048 0.060</td><td>0.163</td></tr><tr><td>50%</td><td>0.059</td><td>0.163</td><td></td><td></td></tr><tr><td>Avg.</td><td>0.073 0.053(+3.6%)</td><td>0.179 0.152(+2.5%)</td><td>0.077 0.055</td><td>0.184 0.156</td></tr><tr><td rowspan="5">ETTm1</td><td>12.5%</td><td>0.015</td><td>0.082</td><td>0.020</td><td>0.096</td></tr><tr><td>25%</td><td>0.019</td><td>0.090</td><td>0.019</td><td>0.091</td></tr><tr><td>37.5%</td><td>0.023</td><td>0.100</td><td>0.024</td><td>0.101</td></tr><tr><td>50%</td><td>0.029</td><td>0.112</td><td>0.030</td><td>0.113</td></tr><tr><td>Avg.</td><td>0.021(+8.6%)</td><td>0.096(+4.0%)</td><td>0.023</td><td>0.100</td></tr><tr><td rowspan="5">Weather</td><td>12.5%</td><td>0.026</td><td>0.046</td><td>0.028</td><td>0.051</td></tr><tr><td>25%</td><td>0.030</td><td>0.055</td><td>0.029</td><td>0.056</td></tr><tr><td>37.5%</td><td>0.031</td><td>0.057</td><td>0.032</td><td>0.060</td></tr><tr><td>50%</td><td>0.034</td><td>0.061</td><td>0.049</td><td>0.088</td></tr><tr><td>Avg.</td><td>0.030(+11.7%)</td><td>0.054(+14.2%)</td><td>0.034</td><td>0.063</td></tr><tr><td rowspan="5">Electricity</td><td>12.5%</td><td>0.077</td><td>0.191</td><td>0.078</td><td>0.192</td></tr><tr><td>25%</td><td>0.084</td><td>0.199</td><td>0.084</td><td>0.199</td></tr><tr><td>37.5%</td><td>0.090</td><td>0.206</td><td>0.091</td><td>0.207</td></tr><tr><td>50%</td><td>0.096</td><td>0.215</td><td>0.097</td><td>0.215</td></tr><tr><td>Avg.</td><td>0.086(+1.2%)</td><td>0.202(+0.5%)</td><td>0.087</td><td>0.203</td></tr></table>

![](images/bee1010413251029d293347988c21eb0879d34b953f3559f200218f69658d7c5.jpg)  
(a) Downstream results on ETTh1

![](images/eeb18c70c045e039934cfa121f3933c52450e4269b45eff67da4db0fa4bca5ba.jpg)  
(b) Downstream results on Weather  
Figure 6: Data scalability analysis. GTM achieves better results with larger pre-training datasets.

From an architectural perspective, there are three mainstream output projection designs in time series forecasting models. Below we clarify these designs and discuss their implications for flexibility and inference efficiency:

## • Flatten layer with a linear projection (direct mapping)

In this design, the backbone outputs a tensor of size $[ B , N _ { p } , D ]$ (batch size B, number of patches $N _ { p } ,$ feature dimension D), which is flattened and projected via a linear layer of shape $[ \tilde { N _ { p } } \times D , L ] ,$ where L is the prediction length. This approach is adopted by models such as PatchTST, TimesNet, Crossformer, FreTS, etc..

Limitations: The output head must be reconfigured for each $L ,$ limiting flexibility for variable-length forecasting. It is a clear disadvantage for TSFMs. Moreover, inference time increases with larger L due to the growing size of the output head.

## • Autoregressive Approach

Table 26: Full results of ablation test in forecasting tasks. Experiments are conducted for varying prediction lengths, includes $T \in$ {96, 192, 336, 720} time points.
<table><tr><td>Models</td><td></td><td>GTM</td><td></td><td>GTM w/o time_gran.</td><td colspan="2">|GTM w/o Freq.</td></tr><tr><td>Dataset</td><td>|Pred_len|</td><td>MSE MAE</td><td>MSE</td><td>MAE</td><td>|MSE</td><td>MAE</td></tr><tr><td rowspan="5">ETTh1</td><td>96</td><td>0.360</td><td>0.398</td><td>0.372 0.406</td><td>|0.384</td><td>0.416</td></tr><tr><td>192</td><td>0.397 0.422</td><td>0.405</td><td>0.427</td><td>0.408</td><td>0.429</td></tr><tr><td>336</td><td>0.420 0.437</td><td>0.428</td><td>0.437</td><td>0.433</td><td>0.443</td></tr><tr><td>720</td><td>0.438 0.457</td><td>0.450</td><td>0.463</td><td>0.449</td><td>0.466</td></tr><tr><td>Avg.</td><td colspan="4">0.404(3.57%, 2.42%) 0.429(2.28%,0.92%)| 0.414(1.19%) 0.433(1.37%)</td><td>0.419 0.439</td></tr><tr><td rowspan="5">ETTm1</td><td>96</td><td>0.282 0.341</td><td>0.299</td><td>0.353</td><td>|0.301</td><td>0.354</td></tr><tr><td>192</td><td>0.325</td><td>0.366</td><td>0.334 0.372</td><td>0.335</td><td>0.375</td></tr><tr><td>336</td><td>0.353</td><td>0.385</td><td>0.360 0.391</td><td>0.363</td><td>0.393</td></tr><tr><td>720</td><td>0.396 0.410</td><td>0.398</td><td>0.411</td><td>0.398 0.349</td><td>0.412</td></tr><tr><td>Avg.</td><td colspan="5">0.339(2.87%,2.59%)0.376(2.08%,1.57%) 0.348(0.29%) 0.382(0.52%) 0.384</td></tr><tr><td rowspan="5">Weather</td><td>96</td><td>0.147 0.197</td><td>0.153</td><td>0.217</td><td>|0.158</td><td>0.212</td></tr><tr><td>192</td><td>0.192</td><td>0.241</td><td>0.206 0.254</td><td>0.208</td><td>0.258</td></tr><tr><td>336</td><td>0.250</td><td>0.291</td><td>0.252 0.293</td><td>0.256</td><td>0.297</td></tr><tr><td>720 Avg.</td><td>0.310</td><td>0.334</td><td>0.311 0.335</td><td>0.313 0.233</td><td>0.337</td></tr><tr><td></td><td colspan="5">0.225(3.43%,2.60%) 0.266(3.62%,3.27%) 0.231(0.86%) 0.275(0.36%) 0.276</td></tr><tr><td rowspan="5">Traffic</td><td>96</td><td>0.351</td><td>0.250 0.355</td><td>0.253</td><td>|0.359</td><td>0.256</td></tr><tr><td>192</td><td>0.373</td><td>0.260</td><td>0.374 0.262</td><td>0.379</td><td>0.264</td></tr><tr><td>336</td><td>0.388</td><td>0.267</td><td>0.389 0.270</td><td>0.393</td><td>0.271</td></tr><tr><td>720</td><td>0.428</td><td>0.288</td><td>0.431 0.291</td><td>0.435 0.392</td><td>0.293</td></tr><tr><td>Avg.</td><td colspan="5">0.385(1.79%,0.52%) 0.266(1.85%,1.12%) 0.387(1.28%) 0.269(0.74%) 0.271</td></tr><tr><td rowspan="5">Electricity</td><td>96</td><td>0.131 0.225</td><td>0.132</td><td>0.226</td><td>|0.134</td><td>0.227</td></tr><tr><td>192</td><td>0.149</td><td>0.243</td><td>0.150 0.246</td><td>0.152</td><td>0.248</td></tr><tr><td>336</td><td>0.166</td><td>0.259</td><td>0.168 0.262</td><td>0.169</td><td>0.264</td></tr><tr><td>720</td><td>0.201</td><td>0.292</td><td>0.202 0.295</td><td>0.205</td><td>0.296</td></tr><tr><td>Avg.</td><td colspan="5">0.161(2.42%,1.23%) 0.254(1.93%,1.17%)0.163(1.21%) 0.257(0.77%)0.165 0.259</td></tr></table>

Table 27: Full results of scalability analysis on pre-trained data size in forecasting tasks. Experiments are conducted for varying prediction lengths, includes $T \in$ {96, 192, 336, 720} time points.
<table><tr><td>Data_size</td><td></td><td colspan="2">1G</td><td colspan="2">2G</td><td colspan="2">4G</td><td colspan="2">12G</td></tr><tr><td></td><td>Pred_len</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td><td>MSE</td><td>MAE</td></tr><tr><td rowspan="4">ETTh1</td><td>96 192</td><td>0.372</td><td>0.409</td><td>0.369</td><td>0.405</td><td>0.363</td><td>0.400</td><td>0.360</td><td>0.398</td></tr><tr><td></td><td>0.404</td><td>0.425</td><td>0.405</td><td>0.426</td><td>0.399</td><td>0.423</td><td>0.397</td><td>0.422</td></tr><tr><td>336</td><td>0.427</td><td>0.439</td><td>0.423</td><td>0.438</td><td>0.422</td><td>0.438</td><td>0.420</td><td>0.437</td></tr><tr><td>720 Avg.</td><td>0.448</td><td>0.462</td><td>0.445</td><td>0.459</td><td>0.441</td><td>0.458</td><td>0.438</td><td>0.457</td></tr><tr><td rowspan="5">Weather</td><td>96</td><td>0.413 0.147</td><td>0.434 0.197</td><td>0.410 0.148</td><td>0.432 0.199</td><td>0.406 0.147</td><td>0.429 0.198</td><td>0.404 0.147</td><td>0.429 0.197</td></tr><tr><td>192</td><td>0.193</td><td>0.244</td><td>0.192</td><td>0.241</td><td>0.193</td><td>0.242</td><td>0.192</td><td>0.241</td></tr><tr><td>336</td><td></td><td>0.295</td><td>0.253</td><td>0.292</td><td></td><td></td><td></td><td></td></tr><tr><td>720</td><td>0.257</td><td>0.361</td><td>0.351</td><td>0.352</td><td>0.251</td><td>0.291</td><td>0.250</td><td>0.291</td></tr><tr><td>Avg.</td><td>0.364 0.240</td><td>0.274</td><td>0.236</td><td>0.271</td><td>0.321 0.228</td><td>0.340 0.267</td><td>0.310 0.225</td><td>0.334 0.266</td></tr></table>

In this approach, the model predicts one future value at a time: at each step t, it uses its previous prediction $\hat { y } _ { t - 1 }$ together with the input history to predict $\hat { y } _ { t }$ . This process is repeated until the desired prediction length L is reached.  
Advantage: Enables high flexibility, the same output head can generate forecasts of varying lengths without retraining.

Table 28: Performance of GTM for Different Patch Lengths.
<table><tr><td rowspan=1 colspan=1>Patch-len</td><td rowspan=1 colspan=2>8</td><td rowspan=1 colspan=2>16</td><td rowspan=1 colspan=2>32</td><td rowspan=1 colspan=2>64</td><td rowspan=1 colspan=2>96</td></tr><tr><td rowspan=1 colspan=1>Dataset</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td></tr><tr><td rowspan=1 colspan=1>ETTh1</td><td rowspan=1 colspan=1>0.426</td><td rowspan=1 colspan=1>0.443</td><td rowspan=1 colspan=1>0.416</td><td rowspan=1 colspan=1>0.441</td><td rowspan=1 colspan=1>0.422</td><td rowspan=1 colspan=1>0.439</td><td rowspan=1 colspan=1>0.413</td><td rowspan=1 colspan=1>0.437</td><td rowspan=1 colspan=1>0.405</td><td rowspan=1 colspan=1>0.429</td></tr><tr><td rowspan=1 colspan=1>ETTm1</td><td rowspan=1 colspan=1>0.363</td><td rowspan=1 colspan=1>0.402</td><td rowspan=1 colspan=1>0.349</td><td rowspan=1 colspan=1>0.381</td><td rowspan=1 colspan=1>0.355</td><td rowspan=1 colspan=1>0.388</td><td rowspan=1 colspan=1>0.351</td><td rowspan=1 colspan=1>0.379</td><td rowspan=1 colspan=1>0.342</td><td rowspan=1 colspan=1>0.377</td></tr></table>

Table 29: Performance of GTM for different look-back window lengths.
<table><tr><td rowspan=1 colspan=1>Seq-len</td><td rowspan=1 colspan=2>96</td><td rowspan=1 colspan=2>192</td><td rowspan=1 colspan=2>336</td><td rowspan=1 colspan=2>512</td><td rowspan=1 colspan=2>672</td><td rowspan=1 colspan=2>1440</td></tr><tr><td rowspan=1 colspan=1>Dataset</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td><td rowspan=1 colspan=1>MSE</td><td rowspan=1 colspan=1>MAE</td></tr><tr><td rowspan=1 colspan=1>ETTh1</td><td rowspan=1 colspan=1>0.435</td><td rowspan=1 colspan=1>0.452</td><td rowspan=1 colspan=1>0.428</td><td rowspan=1 colspan=1>0.447</td><td rowspan=1 colspan=1>0.416</td><td rowspan=1 colspan=1>0.439</td><td rowspan=1 colspan=1>0.418</td><td rowspan=1 colspan=1>0.440</td><td rowspan=1 colspan=1>0.411</td><td rowspan=1 colspan=1>0.433</td><td rowspan=1 colspan=1>0.405</td><td rowspan=1 colspan=1>0.429</td></tr><tr><td rowspan=1 colspan=1>ETTm1</td><td rowspan=1 colspan=1>0.371</td><td rowspan=1 colspan=1>0.401</td><td rowspan=1 colspan=1>0.363</td><td rowspan=1 colspan=1>0.395</td><td rowspan=1 colspan=1>0.355</td><td rowspan=1 colspan=1>0.389</td><td rowspan=1 colspan=1>0.354</td><td rowspan=1 colspan=1>0.387</td><td rowspan=1 colspan=1>0.342</td><td rowspan=1 colspan=1>0.379</td><td rowspan=1 colspan=1>0.342</td><td rowspan=1 colspan=1>0.377</td></tr></table>

Table 30: Model efficiency analysis for varying prediction and look-back window lengths.
<table><tr><td rowspan="2">GPU</td><td rowspan="2">Channels</td><td rowspan="2">Lookback Len.</td><td rowspan="2">Pred. Len.</td><td rowspan="2">Inference (s/item)</td><td rowspan="2">FFT + iFFT</td><td rowspan="2">Fourier Attention (s/item)</td></tr><tr><td>(s/item)</td></tr><tr><td rowspan="4">A100</td><td>1</td><td>1440</td><td>96</td><td>0.043</td><td>0.0007</td><td>0.033</td></tr><tr><td>1</td><td>2880</td><td>1440</td><td>0.043</td><td>0.0007</td><td>0.033</td></tr><tr><td>1</td><td>5120</td><td>2880</td><td>0.043</td><td>0.0007</td><td>0.033</td></tr><tr><td>1</td><td>14400</td><td>5120</td><td>0.043</td><td>0.0007</td><td>0.033</td></tr></table>

Limitations: Inference latency scales linearly with L (since prediction is done step by step), and error may accumulate as the prediction length increases. For these reasons, SOTA TSFMs rarely use this mechanism for output projection.

## • Sequence to Sequence(seq2seq) approach

Here, the model’s projection layer is designed to directly output the entire prediction sequence of arbitrary length. In our implementation, the backbone output $[ B , N _ { p } , D ]$ is processed to generate $N _ { \mathrm { p r e d } } = N _ { p }$ × patchsize time points, corresponding to the look-back window. At post-processing, outputs are truncated to the required prediction length L.

Advantages: Offers flexible output lengths, since the output head does not require specific configuration for each $L ,$ making it highly suitable for variable-length forecasting. Inference time is generally insensitive to $L ,$ as the whole sequence is produced in parallel. This design explains why, in our tests (with a fixed look-back window), inference latency remains nearly constant for different prediction lengths up to the input window length. SOTA TSFMs such as TIMER, UP2ME, UniTS etc., adopt this approach.

Note: the distinction between the seq2seq and autoregressive approaches can sometimes be ambiguous: for example, while TIMER follows a seq2seq implementation, its paper describes the output generation process as "autoregressive".

## B.4 VISUALIZATION ANALYSIS

## B.4.1 DISTRIBUTION DISCREPANCY OF TS DATASETS

We conduct measurement analysis on UTSD-12G datasets and 5 popular multi-domain datasets for downstream tasks as described in Table 13 and 14. To complement the limited information available in the temporal domain, we transform the datasets into the frequency domain using FFT. This allows us to analyze data distribution patterns from various perspectives, including amplitude, phase, periodicity, frequency resolution, etc.. Due to the complexity of the joint distribution, we apply a non-parametric estimation method, specifically 2-D Kernel Density Estimation (KDE) (Equation 12), to estimate the joint probability density distribution (PDF) of amplitude-frequency and phase-frequency for time series data with varying granularities. We use a 2-D Gaussian kernel function (Equation 13) and 2-D Scott’s rule (Equation 14) as bandwidth fuction. Where n denotes number of data samples, h is the bandwidth, σ and $\mu$ are standard deviation and mean of the samples. The results are presented in Figure 1. It reveals notable discrepancies in the joint distributions across TS datasets with different time granularities. This observation highlights the importance of learning these distribution discrepancies as critical knowledge in the process of building a universal representation of MTS, which has often been overlooked in previous studies.

$$
{ \hat { f } } ( x , y ) = { \frac { 1 } { n h _ { x } h _ { y } } } \sum _ { i = 1 } ^ { n } K \left( { \frac { x - x _ { i } } { h _ { x } } } , { \frac { y - y _ { i } } { h _ { y } } } \right)\tag{12}
$$

$$
K ( x , y ) = \frac { 1 } { 2 \pi \sigma _ { x } \sigma _ { y } } \exp { \left( - \frac { ( x - \mu _ { x } ) ^ { 2 } } { 2 \sigma _ { x } ^ { 2 } } - \frac { ( y - \mu _ { y } ) ^ { 2 } } { 2 \sigma _ { y } ^ { 2 } } \right) }\tag{13}
$$

$$
h _ { x } = h _ { y } = n ^ { - \frac { 1 } { 6 } } ( \sigma _ { x } \sigma _ { y } ) ^ { \frac { 1 } { 2 } }\tag{14}
$$

## B.4.2 LONG-TERM FORECASTING

To clearly present the results, we select some representative samples for visualization analysis. Figure7 shows the long-term forecasting results from 4 different datasets. We select 3 typical forecasting results from 3 different dimensions of each datasets.

## B.4.3 IMPUTATION

Figure 8 illustrates the imputation results from three dimensions across four different datasets. Clearly, GTM can effectively reconstruct the missing data, adapting to varying data patterns.

## B.4.4 ANOMALY DETECTION

Figure 9 demonstrates four anomaly events detected by GTM in two datasets, along with their corresponding anomaly scores. The results align precisely with the labeled anomalies in the data.

## B.5 LIMITATIONS AND FUTURE WORK

Although GTM achieves promising results in multi-task time series analysis, several important limitations remain. First, the current architecture is primarily effective for data exhibiting clear periodicity or trend, while its robustness to low signal-to-noise ratio (SNR) or highly irregular time series is not yet fully understood. Future work will focus on developing a frequency-domain time granularity-aware learning module and expanding GTM into a comprehensive Mixture-of-Experts (MoE) framework with gate control mechanisms, aiming to further enhance its representation learning capacity and adaptability to complex temporal patterns. In addition, we plan to leverage the GIFT (Aksu et al., 2024), a larger-scale time series dataset for pre-training and utilize GIFT-Eval for downstream task evaluation, which will provide a more rigorous and diverse assessment of GTM’s generalization ability. However, the absence of unified evaluation protocols and benchmarks—where algorithms are compared under consistent pre-training datasets, hyperparameter settings and experimental conditions—remains a significant barrier to fair and reproducible research in the field. Addressing these challenges, including improving model robustness and establishing standardized benchmarking practices, will be crucial for advancing time series analysis and realizing the full potential of GTM in both academic and real-world scenarios.

![](images/92b915903a1c5101d654f209a876b227ef8fe974479a494eebe06bfc304b7b4d.jpg)  
(a) ELC dim. 0

![](images/330e7d57d7ae667b0bcf47c3afd6b0d66d0f121edb4bdec0fc93e1a3b4056738.jpg)  
(b) ELC dim. 165

![](images/3cbd35496dbc59392782e5b895827c2788141a39fc85aff54d846108d607e82e.jpg)  
(c) ELC dim. 320

![](images/f8c08e96ea537091ac6f9ab6cfd35c27c393efd6cdc0f8cb420ee86f8853faf2.jpg)  
(d) ETTh1 dim. 0

![](images/bb214a72c58ac3c47a148f2c2e3e39833682df6dc5bddc7d4a2751dfd4deb3e3.jpg)  
(e) ETTh1 dim. 1

![](images/bf5b98ff6cb2ed837675d87d47dd014d90a47538ed028b8c34856a09b2d41da6.jpg)  
(f) ETTh1 dim. 3

![](images/43b9f834c457f8ee42e096432a3627e98e78fc99c82c43db32da8d391d66ff40.jpg)  
(g) ETTm1 dim. 0

![](images/a88d77e053d9c1a490e7b582d6d834a91d794697728e95b5a63f1b5f5b67b6d4.jpg)  
(h) ETTm1 dim. 2

![](images/9a40f8f76e4f76b0af5cb9d620150a3e591b81531a52f5b62fd2fed0b38ed383.jpg)  
(i) ETTm1 dim. 4

![](images/3cbf47844229628cec7604cf0e6206ad5bffc2e98d85df676f0179c0178cc944.jpg)  
(j) Weather dim. 1

![](images/e5d2d97716f2ae630f344bd4438a45dceba031df717857aa0e0564fda3ad3c12.jpg)  
(k) Weather dim. 7

![](images/97d330dc51ef0b336db1b56de241a3df79d60704ec6dc0969a78faf3b9694bb1.jpg)  
(l) Weather dim. 19

Figure 7: Visualization of forecasting results.  
![](images/381106b8ea72da1de271fa77e2c587a26870698634952117c286326139a54915.jpg)  
(a) MSL dim6 data

![](images/a30a5f3ea2ff9b1837fe86dba3b00fb6a741394be55c68d7f3fe661632170acd.jpg)  
(b) MSL dim9 data

![](images/0c861990bf5c5f0263ba0bb13aa26f12d136bffd3a45fcb8cdb7976cb2f54916.jpg)  
(c) SMAP dim4 data

![](images/43e1e9cfe846845134cc562c2d45c80b21b4fc6f8347e871f75497492744aa35.jpg)  
(e) MSL dim6 score

![](images/4170f4fa872077b0ea7ffd51d9b0fbe340d377e8c89e6c17de82573aeea1ffd3.jpg)  
(f) MSL dim9 score

![](images/fe8cc7e7e1375269a66350ef4ab674ce30b4b0a3662f68c2c14689bb7a7429b1.jpg)

![](images/c310936b974d1cfae3a05cbce9fd04e9a17eb0caafb338fb1895e8065b663606.jpg)  
(d) SMAP dim5 data

(g) SMAP dim4 score  
![](images/0c5588973c503b8ab0275df45d0b5add3598ffc492dd5c6067a0694a634fd87d.jpg)  
(h) SMAP dim5 score  
Figure 9: Visualization of anomaly\_detection results.

![](images/fc0f34f976d6699b82d0420af5c97cd2beb330577722a8b323810eab4386b79f.jpg)  
(a) ELC dim. 1

![](images/efdcf01b13bc76abb30a76a0ff16b7dcfc3acd79d03cf8d2c0f9cd9e30403470.jpg)  
(b) ELC dim. 150

![](images/a46f33cc9637ff489a2b2a4d0ca9eea2aeeec8f9c7e629980a15b0e3ba28c38a.jpg)  
(c) ELC dim. 320

![](images/eba6e60fd280d8e798ab8944b706231a70b421fa77838616b7c5218e8534f6bb.jpg)  
(d) ETTh1 dim. 0

![](images/647af1b68dc411837ff0f20d9eac8cfd38aa4762afc06fda0aaca5fc473ad382.jpg)  
(e) ETTh1 dim. 4

![](images/1c970c52d77476c0b7d044ad54176ab2effc62167416ae8f2b6a5e18d16440fd.jpg)  
(f) ETTh1 dim. 6

![](images/cb695a75c4a5d861de980b78bd35a829c0dd20be6087d6165a85ba6da7ee5486.jpg)  
(g) ETTm1 dim. 0

![](images/00226f55ce817da2648434e0a1f1074241b350c4d14b16fa38f9baa3e1055098.jpg)  
(h) ETTm1 dim. 4

![](images/bdfa179702e5d457eaa3c4eceedd3e91dfa948a94dd7f04db56cbf8b1063cfb7.jpg)  
(i) ETTm1 dim. 6

![](images/19f870d54ced3ab9dd8597d8665ab2a3835175ede0f72f0fb0754278c7ad1cd5.jpg)  
(j) Weather dim. 1

![](images/3055878ab382a7f1c11c1330a12ae93629af1ec70a1296574aff1fa5dd26e1cc.jpg)  
(k) Weather dim. 4

![](images/b7744dbc194a968f8b1165f6bb77599f3b0272aa1964d1500acb36ac660c4650.jpg)  
(l) Weather dim. 19  
Figure 8: Visualization of imputation results.