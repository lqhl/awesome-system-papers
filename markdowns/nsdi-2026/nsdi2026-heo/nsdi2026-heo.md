の

USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

# Stimpack: An Adaptive Rendering Optimization System for Scalable Cloud Gaming

Jin Heo, Dolby Laboratories; Vic Wang, Ketan Bhardwaj, and Ada Gavrilovska, Georgia Institute of Technology

https://www.usenix.org/conference/nsdi26/presentation/heo

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of

# Stimpack: An Adaptive Rendering Optimization System for Scalable Cloud Gaming

Jin Heo<sup>†∗</sup>, Vic Wang<sup>‡</sup>, Ketan Bhardwaj<sup>‡</sup>, and Ada Gavrilovska<sup>‡</sup>

<sup>†</sup>Dolby Laboratories, <sup>‡</sup>Georgia Tech

## Abstract

In distributed multimedia applications, content is often delivered to users in a degraded form due to network-induced lossy compression. Real-time and interactive use cases like cloud gaming, which render content on the fly, require low latency and are hosted at resource-constrained edge servers. We present a new insight: when rendered content is delivered over a network with lossy compression, high-quality rendering can be ineffective in improving user-perceived quality, leading to a poor return on computing resources. Leveraging this observation, we built Stimpack, a novel system that adaptively optimizes game rendering quality by balancing server-side rendering costs against user-perceived quality. The system uses a mechanism that quantifies the efficiency of resource usage to maximize overall system utility in multi-user scenarios. Our open-sourced implementation and extensive evaluations show that Stimpack achieves up to 24% higher service quality and serves twice as many users with the same resources compared to baselines. A user study further validates that Stimpack provides a measurably better user experience.

## 1 Introduction

Cloud gaming enables users to play video games on commodity devices by offloading game execution to a remote server and streaming the rendered output. Unlike streaming pre-generated content, servers generate frames on the fly in response to real-time user interactions. This requires a powerful server with graphics processing units (GPUs) and a lowlatency network to deliver the high frames per second (FPS) and visual quality necessary for a responsive user experience.

While cloud gaming offers the benefit of playing video games without powerful user devices, its stringent network and computation requirements pose a fundamental challenge: the trade-off between latency and scalability. To ensure a low-latency connection, game servers must be located close to users, typically at resource-constrained edge sites [5, 15, 34, 46]. However, this proximity creates a scalability bottleneck, as these servers are provisioned with limited resources and struggle to serve a number of concurrent users [2,13,36,44]. While centralized datacenters can provide massive scalability, they are too far from most users to offer a low-latency connection, compromising service accessibility [3, 12, 32].

To ensure desired service quality, existing cloud gaming services limit session playtime and queue users when nearby servers are fully occupied [25, 26]. While this approach guarantees service quality, it significantly diminishes service availability with long wait times. Previous research has explored serving multiple users by focusing on network resources, such as through effective bandwidth allocation and adaptive compression [2,18,35,42,44]. However, they do not offer a fundamental solution for serving concurrent users on edge servers with limited computational resources. Although a separate line of research has explored reducing the server’s computational costs and maintaining playable FPS by adjusting the game rendering quality (RQ) [13], it does not consider how the generated content’s quality is actually realized on the user side, given the effects of network-induced lossy compression. This can lead to suboptimal user experiences and inefficient resource usage.

We identify a new insight: the impact of a server’s computational effort on user-perceived quality varies significantly depending on the user’s network condition and the resulting degree of lossy compression. When a user’s network is poor, frames generated with the highest RQ can fail to improve the user’s perceived quality due to heavy compression. Concretely, in Figure 1, the highest RQ takes ∼5.4 ms to render the sample scene, while the lowest takes just ∼1.5 ms on our testbed (§6.1). In cases of severe compression loss (bottom row of Figure 1), the highest RQ, which takes 3.6× more rendering time, becomes ineffective as its quality improvement is overshadowed by compression loss. In contrast, with a good network connection (top row), the resource usage for the higher RQ is better justified as it is effective in improving the user-side visual quality.

![](images/ba6ff07c6d573c456f600951bad2b565e494366b74bbdad895eaac9fd253b76c.jpg)  
Figure 1: The screenshots of a sample game scene with different RQs and compression parameters of H.264 corresponding to good and poor network conditions

This observation provides a fundamental opportunity to systematically utilize server resources more efficiently and maintain user experiences. Our goal is to mitigate the scalability issue on resource-constrained servers at the edge of the network by accommodating more users with each GPU. To realize this, we introduce Stimpack, a novel system that adaptively optimizes the resources used for rendering game content. Stimpack operates by quantifying resource efficiency based on the rendering cost (i.e., rendering time) and the userside visual quality, which is estimated by considering both RQ and compression lossiness. By systematically leveraging this metric, Stimpack adapts each user’s RQ to ensure that resource usage is effectively translated into user-perceived quality while maintaining a playable FPS, thereby maximizing overall system utility in multi-user scenarios.

Stimpack’s adaptive RQ optimization is enabled by three key features. (1) It estimates user-side visual quality on the server by using a prediction model that considers both a given RQ and compression parameter (§4.2). (2) Stimpack introduces a scoring mechanism that quantifies the efficiency of an RQ setting with respect to its rendering cost and estimated visual quality. This allows Stimpack’s round-based RQ optimization process to systematically balance the rendering cost required for a playable FPS against the user’s perceived qual ity. Additionally, in multi-user scenarios, it helps to prioritize and coordinate RQ adjustments among users to maximize overall system utility (§4.3). (3) As changing RQ incurs overheads due to the reconfiguration and reloading of graphical assets on the GPU, Stimpack adopts a backoff mechanism. This mitigates the negative impact of frequent and oscillatory RQ adjustments on user experience and helps to stabilize each user’s RQ at a suitable level (§4.4).

Overall, this paper makes the following contributions:

• We present a new insight that a server’s computational effort can be wasted due to network-induced lossy compression, and demonstrate that user-perceived quality can be estimated from server-side information.

![](images/d47ffa66600d671d7a680968017ddb83a3f8ac75dd04be63e8d8c75ee7e498cc.jpg)  
Figure 2: General architecture of cloud gaming

Table 1: Summary of rendering quality (RQ) and network conditions’ compression parameter (QP) settings in this paper
<table><tr><td rowspan=1 colspan=1>Term</td><td rowspan=1 colspan=1>Description</td></tr><tr><td rowspan=1 colspan=1>RQ</td><td rowspan=1 colspan=1>The quality levels with different intensity of rendering optimizationsLow, Medium, High, and Very High (the higher, the better quality)</td></tr><tr><td rowspan=1 colspan=1>QP</td><td rowspan=1 colspan=1>The lossiness parameter to control the compression ratio10 (Good), 30 (Fair), 40 (Poor) (the higher, the more lossy)</td></tr></table>

• We introduce Stimpack, a novel system that adaptively optimizes multi-user RQ settings based on its efficiency score and incorporates a stabilization mechanism to ensure a stable user experience.

• We validate Stimpack’s effectiveness through comprehensive evaluations with two Unreal Engine-based games and a user study.

• We open-source Stimpack<sup>1</sup>, hoping to reduce the barriers for further research.

## 2 Background

Cloud Gaming. Cloud gaming services use a client-server architecture to offload game execution to a remote server. As shown in Figure 2, the client runtime on the user side captures user inputs and sends them to the server. The game application, running on the server, processes these inputs and renders the game contents. For efficient transmission of the generated game frames, the streaming module on the server uses a video codec, e.g., H.264 [43] and HEVC [38], which performs lossy compression. The encoded frames are transmitted to the client via streaming methods, e.g., WebRTC [11] and RTP with RTCP [33]. Streaming modules estimate the available bandwidth using congestion control algorithms such as Google congestion control [17] and adapt its compression parameter to the estimated bandwidth [2].

Rendering Optimization and Quality. 3D graphics are generated through a rendering pipeline, a multi-stage process that includes vertex processing, geometry, and pixel shaders to render 3D objects and convert them into a 2D image. Throughout the pipeline, there are optimization opportunities, e.g., visibility and distance-based culling, anti-aliasing, and texture mipmaps. These optimizations introduce a trade-off between generated content quality and computational cost. Modern game engines, e.g., Unity [39], Unreal Engine [9], and Godot [7], provide a knob to adjust the RQ during gameplay. These engines offer preset options that curate optimization levels across the entire rendering pipeline; we have further discussion on the RQ control granularity in Appendix A.

![](images/5bbbeaca1ef3115f0940dc3ea362851cfebbd058a729c47e31a2f2466b8c5f47.jpg)

![](images/6d78d891d4af1a88fc0ba188a9a0f99dad3cd735adc6038799e7667b8d206a68.jpg)  
(b) Stimpack adapts the rendering workloads via RQ optimization with the consideration on resource efficiency and user-side service quality.  
Figure 3: The visualization of multi-application rendering on a GPU

Rendering Multiple Game Applications on GPU. Modern GPUs and drivers use time-multiplexing to share GPU resources among multiple applications. Figure 3a shows how multiple game applications can be rendered on a single GPU. The CPU runs the game simulation and submits rendering commands to the GPU. The GPU then processes these com mands in a time-multiplexed manner, switching between the rendering queues of different applications. Therefore, in cloud gaming, serving more users on a shared GPU directly increases rendering latency, which in turn degrades the user experience with lower FPS and reduced responsiveness.

Rendering Quality and Compression Parameter Settings. In this paper, we use the optimization presets of Unreal Engine to define four levels of RQ: Low, Medium, High, and Very High, as summarized in Table 1. For each RQ level, rendering optimization techniques are applied with different degrees of intensity. For example, when the RQ is Low, optimizations are applied most aggressively to achieve the lowest visual quality and computational cost.

Similarly, video codecs determine compression rates using a lossiness parameter; H.264 and HEVC employ a quantization parameter (QP) that ranges from 0 (lossless) to 51 (most lossy). We establish three QP settings – 10 for good network conditions, 30 for fair, and 40 for poor – corresponding to different degrees of compression, as also shown in Table 1.

![](images/69fc6c9c40aa2c3fb08c515b9379431db8a5c1a9cff32b4d3976711e00163f61.jpg)  
Figure 4: The FPS and visual quality (VMAF) measurements of the scene in Figure 1 with different RQs and QPs

## 3 Motivation

In cloud gaming, the user-perceived visual quality is influenced by both RQ and network-dictated QP. Lowering the RQ reduces the rendering workload for each user, which allows a shared GPU to accommodate more users while maintaining playable FPS, as shown in Figure 3. However, blindly setting the lowest RQ to reduce cost can significantly compromise user experiences. Therefore, it is crucial to determine the effective RQ for each user, striking a balance between computational efficiency and maintaining a user experience.

Our key observation is that the quality loss due to compression is more significant for frames of higher RQ than those of lower RQ, resulting in lower efficiency. As introduced, Figure 1 shows the qualitative results of this visual quality loss. For a given scene, when a network condition is poor, the details of a higher-RQ frame become blurred and difficult to appreciate due to severe compression loss, even though more rendering resources were used.

This insight is further supported by quantitative results from our testbed, as shown in Figure 4. A sample scene shows that the highest RQ takes 3.6× more per-frame rendering time than the lowest RQ (5.4 ms vs. 1.5 ms). Visual quality, measured by VMAF [22] ranging from 0 (bad) to 100 (excellent), degrades significantly more for Very High RQ due to network conditions: from 91.1 (good) to 45.3 (poor). In contrast, Low RQ shows less quality loss, degrading from 45.1 (good) to 16.4 (poor). Based on the interpretation guide of VMAF score [22], the quality loss is more severe for Very High RQ. Importantly, as highlighted with the red dotted line, Very High RQ under poor network conditions yields a similar quality (45.3) to Low RQ under good network conditions (45.1), while still taking 3.6× more per-frame rendering time. These findings highlight the need to strategically assign RQ for each user by balancing rendering costs with the user-perceived visual quality of RQ under network conditions.

![](images/13664be57667f3804a31b9e26309392273a689f3cf37454b553fe97fd23fa6f0.jpg)  
Figure 5: The architecture of Stimpack

## 4 Stimpack

Based on the insights from our motivation, we introduce Stimpack, a novel system designed to adaptively optimize RQ for scalable cloud gaming. Stimpack aims to improve a game server’s scalability by optimizing rendering workloads to balance resource efficiency with user experiences. To achieve this, Stimpack develops an efficiency score by leveraging a prediction of user-perceived visual quality (based on RQ and QP) and monitored per-frame rendering latency. This score guides its multi-user RQ optimization process. Furthermore, Stimpack incorporates a stabilization mechanism to mitigate the negative impacts of frequent and oscillatory RQ adjust ments on user experiences.

## 4.1 System Overview

As shown in Figure 5, Stimpack is a server-side system with two main components: the Stimpack plugin and the runtime. The plugin integrates into each game application, while the runtime system orchestrates the overall optimization process.

1 The server-side runtime includes a user information manager and an RQ optimizer with a quality predictor for estimating user-perceived visual quality. 2 When a game starts, its Stimpack plugin initializes user information, including user ID and threshold FPS (tFPS) for playable experience, to the user information manager. QP is fetched from the streaming module; Stimpack uses compression parameters, making it agnostic to streaming methods. It sets the initial RQ to the lowest level to reduce initial lag and ensure higher FPS than the threshold, also setting an FPS upper bound to prevent FPS from going too high to overuse server resources.

![](images/cd35f10b7ea9103469affff07ad89b7bce9bc29fd31fa0f9af7f8d79ec0c1088.jpg)

3 The Stimpack plugin periodically monitors per-frame rendering latencies and updates the current FPS to the runtime. 4 The RQ optimizer is round-based and adjusts RQ based on the updated information. In each adjustment round, the optimizer promotes or demotes the RQ of a user with the highest priority to maximize the overall efficiency and maintain playable status. 5 When the RQ optimizer finds the highestpriority user, the priority is determined by the efficiency score (§4.3.1). The efficiency score is calculated as a weighted sum of the per-frame rendering latency and the predicted user-side visual quality. It uses a pretrained regression model to predict the user-side visual quality with the given RQ and QP (§4.2).

6 When the optimizer makes a decision for an RQ change, it is forwarded to the plugin of the corresponding game application. The RQ controller then changes its RQ.

## 4.2 User-side Visual Quality Prediction

Stimpack’s design is predicated on the premise that a server can accurately estimate a user-perceived visual quality. To validate this, we need to address two key questions: how to design a prediction model, and whether its performance is sufficient. We approach this prediction task as a regression problem, where the model predicts the visual quality metric, VMAF, based on server-side parameters, i.e., RQ and QP. Through training and testing regression models, we demonstrate the feasibility and accuracy of estimating user-side visual quality from the server.

$$
V M A F _ { e s t } = f \left( R Q _ { u } , Q P _ { u } \right)\tag{1}
$$

Training and Testing Data. The regression problem is formulated in Eq. 1, where f is the regression model, and an estimated VMAF is in the range of [0, 100]. To train and test f, we collected 60,000 frames recorded from different 3D scenes with the combination of RQ and QP settings. The scenes are Town, Forest, Desert, Office, and Sky Field in Figure 6. In each scene, we set 5 different locations without overlapping field of views to prevent the test data from being leaked to the training data. From each location, we collected 150 frames for each RQ: Low, Medium, High, and Very High. The recorded frames are encoded and decoded with QP settings for good, fair, and poor network conditions described in Table 1.

As the ideal case is with the original frames of Very High RQ without compression loss, we use them as the reference for VMAF calculation. The VMAF data is generated by comparing the frames of different RQs and QPs to the reference frames. The training and test data are split based on the capturing locations in the scenes; among the 5 locations, 4 are for training data and the remaining location is for testing data.

Prediction Models and Errors. Using our synthesized data, we trained and tested several regression models to predict $V M A F _ { e s t }$ based on RQ and QP. To select the most effective model, we benchmarked different linear and non-linear regressors, including support vector (SVR), linear, K-nearest neighbor (KNN), decision tree, AdaBoost, and Bagging. As shown in Table 2, we calculated the prediction errors as the rootmean-square error (RMSE) between predicted and groundtruth values. The decision tree regressor achieved the lowest error with an RMSE of 9.05, a reasonably low value consider ing the VMAF scale of [0-100]. In addition to these results, we conducted cross-validation with different train-test splits, confirming that user-perceived visual quality can be estimated with reasonable accuracy (Appendix B).

![](images/d3a9451de1d818c58e906fc72c07172e2f63c2a2fd0af5b64edf561c43b2c081.jpg)  
(a) Town

![](images/593fc702e0fbc2984e54531b67ba2b87a90dddb5ea99b7ad13824e2930d4e1aa.jpg)  
(b) Forest

![](images/3b5041b37000883b78ab0db3f29b12626917082cb79f2e71bf66afc2f8df2fd6.jpg)  
(c) Desert

![](images/b02ad5b22e37503fa822eb634a66834b571b7b42705de6ac2e2ae284ef6c0456.jpg)  
(d) Office

![](images/7f429d87ae585c819f6ce58e51c9b6db79dac0dfd2990e3448981529cd2901e1.jpg)  
(e) Sky Field

Figure 6: The screenshots of 3D scenes used for predicting the frame quality with given RQs and QPs  
Table 2: RMSE of different regressors for VMAF prediction
<table><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>SVR</td><td rowspan=1 colspan=1>Linear</td><td rowspan=1 colspan=1>KNN</td><td rowspan=1 colspan=1>DecisionTree</td><td rowspan=1 colspan=1>AdaBoost</td><td rowspan=1 colspan=1>Bagging</td></tr><tr><td rowspan=1 colspan=1>RMSE</td><td rowspan=1 colspan=1>18.36</td><td rowspan=1 colspan=1>11.88</td><td rowspan=1 colspan=1>10.7</td><td rowspan=1 colspan=1>9.05</td><td rowspan=1 colspan=1>12.26</td><td rowspan=1 colspan=1>9.05</td></tr></table>

## 4.3 Rendering Quality Optimization

Objectives and Approach. Stimpack’s primary goal is to improve resource efficiency by optimizing RQ, thereby enhancing a game server’s scalability and accommodating more users while maintaining their gaming experience. Achieving this requires an adaptive RQ optimization with three key ob jectives. (O1) The system must maintain users’ FPS above a threshold (tFPS) to ensure a minimum bar for a playable experience. (O2) With this constraint met, the system should maintain user-perceived visual quality to deliver a satisfactory and immersive experience. (O3) In multi-user scenarios, the optimization process needs to prioritize and coordinate RQ adjustments across users to maximize system-wide utility. To accomplish these objectives, Stimpack employs a round-based RQ optimization process based on its scoring mechanism that quantifies server resource efficiency.

## 4.3.1 Efficiency Score for Multi-user Optimization

The efficiency score is a key component that enables the prioritization and coordination of RQ optimization in multiuser scenarios. Each user’s efficiency score, $S c o r e _ { u } \left( \mathrm { E q . ~ } 2 \right) .$ , is defined as a unified metric that quantifies server resource efficiency by weighing the rendering cost, which is based on the monitored FPS, against the predicted user-perceived visual quality, which is based on the estimated VMAF. Both score terms, FPS\_Score<sub>u</sub> (Eq. 3) and VQ\_Score<sub>u</sub> (Eq. 4), have a value between 0 and 1. With this metric, Stimpack can systematically determine priorities and coordinate RQ adjustments among multiple users to maximize overall system efficiency.

$$
\begin{array} { r l } & { S c o r e _ { u } = \alpha \left( V Q _ { - } S c o r e _ { u } \right) + \left( 1 - \alpha \right) \left( F P S \_ S c o r e _ { u } \right) , } \\ & { \mathrm { w h e r e \quad } 0 \leq \alpha \leq 1 } \end{array}\tag{2}
$$

FPS\_Score (Eq. 3) is logarithmically scaled based on the current FPS and upper bound. As FPS increases closer to the upper bound (lower cost), the score approaches 1. The motivation of the logarithmic scaling is the human perception characteristics [27, 30, 31]. For instance, an FPS increment is more effective at lower FPS ranges, with its impact diminishing as FPS increases; the same 30 increment from 10 to 40 FPS is more noticeable than from 90 to 120 FPS.

$$
F P S \_ S c o r e _ { u } = m a x \left( 0 , 1 + l o g \left( { \frac { F P S _ { u } } { F P S _ { u p p e r } } } \right) \right)\tag{3}
$$

The visual quality score, VQ\_Score (Eq. 4), is a normalized value representing $\Delta V M A F _ { e s t }$ , the expected change in user-perceived quality due to an RQ adjustment. This change quantifies the predicted quality gain from an RQ promotion or the quality loss from an RQ demotion. We normalize this change by scaling $\Delta V M A F _ { e s t }$ by the total predicted VMAF range (the difference between $V M A F _ { e s t \_ m a x }$ and $V M A F _ { e s t \_ m i n } )$ This approach ensures that the visual quality score is also bounded between 0 and 1, making it a comparable term in the overall efficiency score.

$$
\begin{array} { r l } & { V Q \_ S c o r e _ { u } = \frac { \Delta V M A F _ { e s t } } { V M A F _ { e s t \_ m a x } - V M A F _ { e s t \_ m i n } } , } \\ & { \mathrm { w h e r e } \quad \Delta V M A F _ { e s t } = | f \left( R Q _ { t o \_ c h a n g e } , Q P _ { u } \right) - V M A F _ { e s t } | } \end{array}\tag{4}
$$

## 4.3.2 RQ Optimization Process

Stimpack’s RQ optimization process is designed to achieve the key objectives outlined earlier while accommodating multiple users given the available resources. With $S c o r e _ { u } ,$ the objective function for the optimization can be formulated as Eq. 5. The optimization process adapts users’ RQ within the RQ levels described in Table 1 to maximize the aggregate efficiency score across all users (O2), while ensuring that each user’s FPS remains within a playable range between the threshold and an upper bound (O1)

The optimization in Stimpack is a round-based process that is performed periodically. In each round, it adjusts the most-prioritized user’s RQ by one level, either promoting or demoting, based on the current serving status. This gradual adjustment helps prevent sudden and negative impacts on user experiences. When Stimpack promotes a user’s RQ, it selects the user with the highest $S c o r e _ { u }$ because this indicates low rendering cost (high FPS) and an estimated high visual quality gain. Conversely, for a demotion, Stimpack selects the user with the lowest Score because this means a high rendering cost and a low quality loss from lowering the RQ. By adjusting the highest-priority user and then re-evaluating the serving status in the next round, Stimpack effectively coordinates RQ changes in a multi-user environment (O3).

Algorithm 1 The RQ optimization process of Stimpack   
1: procedure OPTIMIZE\_RQ(user\_table, N = current round)   
2: if N < Backoff Round then   
3: return   
4: end if   
5: demote\_candidates ← users $( \mathrm { R } \mathsf { Q } _ { m i n } < \mathrm { R } \mathsf { Q } _ { u } \leq \mathrm { R } \mathsf { Q } _ { m a x } )$   
6: promote\_candidates ← users (RQ<sub>min</sub> ≤ RQ<sub>u</sub> < RQ<sub>max</sub>)   
7: if users (FPS < FPS ) exist in user\_table then   
8: /\* RQ Demotion \*/   
9: for candidate in demote\_candidates do   
10: Calculate Score<sub>u</sub> (Eq. 2)   
11: end for   
12: demote\_user ← candidate of minimum Score   
13: Demote\_RQ(demote\_user)   
14: adjusted\_user ← demote\_user   
15: else   
16: /\* RQ Promotion \*/   
17: if candidates (FPS $< \mathrm { F P S } _ { t h r e s h } + \mathrm { F P S } _ { b u f f e r } )$ exist then   
18: return   
19: end if   
20: for candidate in promote\_candidates do   
21: Calculate Score<sub>u</sub> (Eq. 2)   
22: end for   
23: promote\_user ← candidate of maximum Score   
24: Promote\_RQ(promote\_user)   
25: adjusted\_user ← promote\_user   
26: end if   
27: if Is\_RQ\_oscillating(adjusted\_user) then   
28: Backoff Round ← Get\_backoff\_round(N)   
29: end if   
30: end procedure

$$
\begin{array} { r l } { \underset { R Q } { \operatorname* { m a x } } \sum _ { u } S c o r e _ { u } , } & { } \\ { \mathrm { s . t . } F P S _ { t h r e s h } \leq F P S _ { u } \leq F P S _ { u p p e r } } & { \forall u } \\ { R Q _ { m i n } \leq R Q _ { u } \leq R Q _ { m a x } \quad \forall u } \end{array}\tag{5}
$$

Algorithm 1 describes Stimpack’s RQ optimization process, which is invoked by the RQ optimizer. The process first identifies candidates for demotion and promotion based on users’ current RQs and the defined RQ levels. The system prioritizes the demotion phase to maintain all users’ FPS above the threshold. This is because ensuring a playable FPS is a critical requirement for a satisfactory gaming experience; there is a physiological threshold for human perception to recognize motion portrayal [23], and game responsiveness can be significantly impaired with infrequent frame updates. When there are users with FPS below the threshold, it selects the user with the lowest $S c o r e _ { u }$ for demotion.

Once all users are served with an FPS above the threshold, the process enters the promotion phase to improve visual quality. In this phase, it firstly checks if there are users with FPS close to the threshold among the promotion candidates. If such users exist, the promotion is skipped to prevent the FPS drop below the threshold due to the promotion. Otherwise, it calculates $S c o r e _ { u }$ for promotion candidates and selects the user with the highest score.

![](images/b39a67dc29cf22c9f97e2bbfdc6271331041557726daa2b9e5d46eeadda9457a.jpg)  
Figure 7: The FPS traces with and without the backoff

## 4.4 RQ Stabilization Mechanism

RQ Oscillation Issue. As the optimization process adjusts a user’s RQ by one level each round, it can cause the user’s RQ to oscillate between two levels, leading to unnecessary RQ adjustments. Such frequent and oscillatory RQ changes can significantly degrade the user’s gaming experience. This is because changing RQ presents overhead, as the rendering assets on a GPU need to be reloaded and reconfigured for the new RQ. These FPS drops (downward spikes in Figure 7) are a direct result of this overhead. When a user’s RQ starts to oscillate and the optimization process is frequently invoked, the user experiences FPS drops and game lag every round, resulting in a poor gaming experience.

RQ Stabilization Mechanism with Backoff. A naive solution to this problem is to set a long interval, but this prevents the RQ optimization process from adapting quickly to user state changes. To address this, Stimpack has a stabilization mechanism based on exponential backoff. This mechanism keeps track of a user’s past RQ updates and detects when their RQ starts to oscillate. If oscillation is detected, it sets a backoff round for the optimization process, which is then skipped until the current round reaches the backoff round.

The backoff round is set by the Get\_backoff\_round function in Algorithm 1, which increases the user’s backoff count and sets the backoff round to N + backoff\_base<sup>backoff\_count</sup>; N is the current round number. backoff\_base and backoff\_count are adjustable parameters. Additionally, to prevent excessively long suppression, Stimpack allows setting a maximum backoff count. When a user’s RQ stops oscillating, the backoff count is reset, and the optimization process is resumed.

To demonstrate the effectiveness of our stabilization mechanism, we conducted an experiment with an optimization interval of 3 seconds, a backoff base of 2, a maximum backoff count of 5, and an FPS threshold of 60. Figure 7 shows the FPS traces of users with and without the backoff. The trace without the backoff shows that the RQ oscillation occurs frequently, causing frequent FPS drops. Moreover, when the RQ change overhead affects the next round with low FPS, the user’s RQ is demoted again, leading to another FPS drop and poor visual quality. Conversely, the user with the backoff initially experiences RQ oscillation, but the backoff relieves it after a few rounds, stabilizing the user’s RQ and providing a consistent gaming experience. Our stabilization mechanism effectively relieves performance degradation caused by RQ oscillations, ensuring a stable gaming experience.

## 5 Implementation

Stimpack, currently implemented and tested on Ubuntu 22.04, uses Python for its runtime and scikit-learn [28] for regression models. While it primarily supports Unreal Engine (UE) games through its plugin for UE, it can be easily adapted for other game engines like Unity [39] and Godot [7]. The evaluation games are C++ implementations on UE, and ZeroMQ [19] is used inter-process communication between the Stimpack runtime and plugin.

## 6 Evaluation

This section presents a comprehensive evaluation to demon strate the feasibility and effectiveness of Stimpack. Our evaluation addresses two key questions. First, can Stimpack effectively increase a server’s scalability by accommodating more users while maintaining playable FPS? Second, compared to other baselines, does Stimpack better maintain gaming service quality and user experience beyond simply serving more users? We answer these questions by conducting a series of experiments on our testbed using two UE-powered games.

## 6.1 Experiment Setup

Testbed. Stimpack was evaluated on a testbed consisting of a server and multiple synthetic users. This controlled environment allows us to manage the number of users and their compression settings, ensuring that Stimpack’s performance can be evaluated and compared to other baselines under consistent conditions. The testbed runs on a workstation with AMD Ryzen 9 7950X processor with 16 cores and 32 threads, 64 GB main memory, and Nvidia RTX 4090 with 24 GB VRAM. This machine emulates multiple users by running multiple game instances, each configured with different compression settings to simulate diverse network conditions.

Sample Games. Two UE games [8, 37], shown in Figure 8, were used for the evaluation. The games differ in their graphical complexity: Village Shooter features relatively simple, cartoonish graphics, while Mountain Hiker has more complex, realistic graphics, resulting in higher rendering costs.

![](images/7a473f89c7e41586349d18b6a0f17626925908d2465913db704d41abedd0a443.jpg)  
(a) Village Shooter

![](images/c0c17e621ec226fa3a771e38dd02c1ed90fd3a311421174b577d9d2b44309d48.jpg)  
(b) Mountain Hiker  
Figure 8: The screenshots of sample games

Experiment Scenarios. We designed three experimental scenarios for evaluation, each involving a server accommodating up to six users divided into two groups (A and B) of three users each. Within each group, users have different network conditions: Good (G), Fair (F), and Poor (P) with corresponding QPs as outlined in Table 1. The primary distinction between the groups lies in their arrival patterns: Group A users join the server sequentially at 20-second intervals (G at 0 seconds, F at 20 seconds, P at 40 seconds), whereas all Group B users (G, F, P) join simultaneously at 60 seconds. These patterns allow us to evaluate Stimpack’s adaptability and performance for both gradual and burst user arrivals.

In Scenario 1 and 2, all users play the same game, Village Shooter and Mountain Hiker, respectively. In Scenario 3 (Mixed-game Case), Group A plays Village Shooter and Group B plays Mountain Hiker. This variation in gameplay scenarios helps assess Stimpack’s effectiveness under different rendering workloads.

The RQ optimization interval is set to 5 seconds, with tFPS of 30 and a FPS upper bound of 120. The cost and quality terms in the efficiency score (Eq. 2) are equally weighted (α=0.5). For backoff settings, we use a base of 2 with a maximum backoff count of 5.

## 6.2 Scalability

We run the experiments in Scenarios 1 and 2 and compare Stimpack’s performance with a naive baseline that naively accommodates more users by assigning Very High RQ to all users. In this baseline, which is inspired by an existing cloud gaming service [26], each user is assigned a GPU with the highest RQ, and users are queued when all GPUs are occupied. We use this highest-only case as a proxy to evaluate how such an approach would scale. The performance is measured by FPS traces and GPU usage.

## 6.2.1 Village Shooter: FPS Trace

Figure 9 shows the FPS trace graphs of Village Shooter.

Highest-only Case. For the initial 3 users in Group A, User1<sub>A</sub> (G) is served with 120 FPS and Very High RQ (Figure 9a). When $\mathrm { U s e r } 2 _ { A }$ (F) joins the server, both users are served with ∼93 FPS due to the increased load (as described with Figure 3). users’ FPS further drops to ∼60 FPS when Use ${ \cdot } 3 _ { A }$ (P) arrives. When Group B joins the server simultaneously, the FPS for all users drops to ∼28 FPS, falling below tFPS.

Stimpack. User $1 _ { A }$ (G) begins with a Low RQ setting, as Stimpack initially assigns the lowest rendering quality to users. Due to the high FPS achieved, Stimpack progressively promotes User $1 _ { A } \mathbf { \overrightarrow { s } } \mathbf { R } \mathbf { Q } .$ . As shown in Figure 9b, User $1 _ { A }$ (G) eventually reaches the same state as in the highest-only case, achieving Very High RQ and 120 FPS after RQ promotions at ∼18 seconds. When $\mathrm { U s e r } 2 _ { A }$ (F) and $\mathrm { U s e r } 3 _ { A }$ (P) join the server, they also start with Low RQ and maintain higher FPS compared to the highest-only case. As all three users consistently achieve above tFPS, Stimpack continues to promote their RQs, enabling them to reach the same state as the highestonly case by around 50 seconds.

![](images/11c8150ee999a469a3b8a6e17c7408908535dec2d5bf4a0ffefe5b76ab34dc82.jpg)  
(a) The highest-only case: all users with Very High RQ

![](images/96bea40d5593e89119b11192c1c1f3aa7971d4a2ac9a47424f24bbd498db4e06.jpg)  
(b) Stimpack: users with adaptive RQ with its optimization

Figure 9: The FPS traces of Village Shooter with and without Stimpack. The dashed line is the FPS threshold (30), and the blue background color indicates all users are served with higher FPS than the threshold, while the red indicates the opposite.  
![](images/5fa39e8c6cd32e9a7ff1dbcfbd56ea7bd9fab79db36f8298960594c09afe6a9a.jpg)  
(a) The highest-only case: all users with Very High RQ

![](images/fce3daad922fcc065548bac5a79ecff7d5b734e68e62c2bec32129d7b3cec123.jpg)  
(b) Stimpack: users with adaptive RQ with its optimization

Figure 10: The FPS traces of Mountain Hiker with and without Stimpack. The dashed line is the FPS threshold (30), and the blue background color indicates all users are served with higher FPS than the threshold, while the red indicates the opposite.  
![](images/c2d84f0bfafa94923eca1bfec8ab348cc567715b6e223d5fc13d26f5746d4442.jpg)  
(a) GPU usage with Village Shooter (matched to Figure 9)

![](images/6baa18b47b2861ed84aa9d0ed8cfdd92ebe219abb85803dfaf828df0fbeb7859.jpg)  
(b) GPU usage with Mountain Hiker (matched to Figure 10)  
Figure 11: The server’s GPU usage of Stimpack and the highest-only case

At the 60-second mark, Group B joins the server with Low RQ, and Group A still maintains FPS above tFPS. Stimpack then begins promoting the RQs of Group B. User4<sub>B</sub> (G) and User5<sub>B</sub> (F) are promoted to Medium RQ first, as these promotions are expected to be more effective in improving visual quality with their better network conditions. After these promotions, Group A, which is at Very High RQ, sees its FPS drop to ∼35 FPS, while User4 and $\mathrm { U s e r } 5 _ { B }$ reach ∼80 FPS with Medium. When User6<sub>B</sub> (P) is promoted around 70 seconds, FPS for Very High RQ users drop below tFPS, as indicated by the red background in Figure 9b.

To address these users with below tFPS, Stimpack initiates a demotion phase. During this phase, $\mathrm { U s e r } 3 _ { A }$ (P) is initially demoted to High, followed by further demotions of the remaining users at Very High. Around 95 seconds, these adjustments make all users’ FPS above tFPS. Stimpack then continues to optimize users’ RQs based on their Score , balancing FPS and user-perceived visual quality. In the later part of the trace in Figure 9b, Stimpack converges users’ RQs to optimized levels, as summarized in Table 3.

## 6.2.2 Mountain Hiker: FPS Trace

Figure 10 illustrates the FPS traces of Mountain Hiker, a game with higher rendering resource demands.

Highest-only case. In the highest-only case (Figure 10a), User1 (G) initially experiences ∼94 FPS. As $\mathrm { U s e r } 2 _ { A }$ and $\mathrm { U s e r } 3 _ { A }$ join the server, FPS of Group A decreases to ∼32. When Group B joins the server, it becomes overloaded, and the FPS for all users plummets to ∼13 FPS, which is too low to provide playable gaming experiences.

Stimpack. The effectiveness of Stimpack is more pronounced with Mountain Hiker’s intensive workload. Initially,

User $1 _ { A }$ (G) and $\mathrm { U s e r } 2 _ { A }$ (F) start with Low RQ and are subsequently promoted to Very High, reaching the same state as the highest-only case. However, when $\mathrm { U s e r } 3 _ { A } \ ( \mathbf { P } )$ joins and is promoted to High RQ around 50 seconds, the FPS of $\mathrm { U s e r } 1 _ { A }$ and $\mathrm { U s e r } 2 _ { A }$ falls below tFPS. This drop is attributed to the overhead of RQ adjustment, as demonstrated in §4.4; the highest-only case serves Group A with near tFPS without this overhead.

The situation further deteriorates when Group B joins at 60 seconds. Despite starting with Low RQ, the server is already heavily loaded and struggles to maintain users’ FPS above tFPS. Stimpack responds by keeping Group B at Low and demoting the RQs of the other users. $\mathrm { U s e r } 3 _ { A } \left( \mathrm { P } \right)$ is demoted continuously to Medium because the quality loss from demoting a user with a poor network condition is expected to be less significant. However, $\mathrm { U s e r } 1 _ { A }$ and $\mathrm { U s e r } 2 _ { A }$ are also demoted to Medium as their FPS remains below tFPS. The FPS of all users becomes higher than tFPS around 80 seconds.

After ensuring the FPS of all users is above tFPS, Stimpack begins promoting users’ RQs in subsequent optimization rounds. Group B users are promoted from Low to Medium RQ, resulting in ∼37 FPS for all users at Medium. Stimpack then attempts to promote User1<sub>A</sub> (G) around 110 seconds, but this causes User1<sub>A</sub>’s FPS to drop below tFPS, leading to a demotion around 115 seconds. Detecting this oscillation, Stimpack’s backoff mechanism is activated to prevent further oscillatory RQ adjustments. As the trace progresses, the backoff duration increases, and users’ RQs stabilize with FPS above tFPS, as summarized in Table 3.

## 6.2.3 Summary

Our scalability evaluation demonstrates that Stimpack significantly outperforms a naive baseline. While the highest-only approach suffers a severe performance collapse that renders the games unplayable under increased user load, Stimpack maintains a playable FPS for all users. Specifically, in the highest-only case, the maximum number of users that can be served with an above-threshold FPS is 5 for Village Shooter and 3 for Mountain Hiker, as shown in Figures 9a and 10a. Stimpack, on the other hand, improves the user capacity of the server by 1.2× for Village Shooter and 2× for Mountain Hiker, while using the same resource footprint (Figure 11). This proves that our approach effectively addresses the scalability bottleneck on resource-constrained servers by adaptively adjusting users’ RQ, which allows each GPU to accommodate a more number of users.

## 6.3 Gaming Service Quality

Having demonstrated Stimpack’s ability to improve server scalability, we now evaluate how well it maintains gaming service quality and user experience compared to various base lines. This section addresses the second key question of our evaluation: whether Stimpack provides a better user experience beyond simply accommodating more users per GPU. To provide a comprehensive analysis, we perform both a quantitative comparison using a service quality metric and a qualitative comparison through a user study.

## 6.3.1 Baselines

Along with the highest-only case, we consider two other baselines: the lowest-only case and dJay [13]. The lowest-only case represents a naive scenario where all users are assigned the lowest RQ. While the highest-only case maximizes visual quality, the lowest-only case prioritizes user accommodation with high FPS, offering contrasting perspectives on resource allocation strategies.

dJay is a previous work that adjusts users’ RQs to reduce server load. Although it shares similarities with Stimpack in terms of RQ adjustment, there are significant differences in approach. Firstly, dJay adapts RQs to maintain FPS but does not consider the user-perceived visual quality affected by compression settings under varying network conditions. Secondly, while dJay is also round-based, it simultaneously adjusts all users’ RQs every round without a stabilization mechanism.

In contrast, Stimpack addresses these limitations with a holistic approach. It intelligently selects the most efficient RQ adjustments among users based on server-side rendering costs and the estimated user-perceived visual quality, which is affected by their QPs. This prioritization is enabled by Score<sub>u</sub> (§4.3.1) with our user-side quality estimation model (§4.2). Additionally, Stimpack incorporates a stabilization mechanism to mitigate the negative effects caused by RQ oscillation overheads (§4.4). These features allow Stimpack to optimize performance for multi-user scenarios, effectively managing the trade-off between resource efficiency and service quality in ways that existing baselines cannot. The highest-only, lowest-only, and dJay cases thus serve as reference points for our evaluation.

## 6.3.2 Quantitative Comparison

Service Quality Metric. Gaming service quality assessment requires the comprehensive consideration of both FPS and visual quality. To our best knowledge, no established single metric holistically encompasses both factors. While FPS and visual quality have traditionally been measured and used separately to estimate gaming experience, we introduce an aggregate metric - the service quality score (Eq. 6) - to facilitate a direct comparison with the baselines. This score is calculated as the product of the FPS score (Eq. 3), which is designed to reflect human visual perception, and the visual quality measured by VMAF, with a higher score indicating better performance. We have further discussion on the metric design and need of comprehensive metric in Appendix C.

Table 3: The summary of the user serving states of Stimpack and the other baselines
<table><tr><td rowspan=2 colspan=2></td><td rowspan=1 colspan=3>Village Shooter (Scenario 1)</td><td rowspan=1 colspan=6>Mountain Hiker (Scenario 2)</td><td rowspan=1 colspan=3>Mixed-game Case (Scenario 3)(A for Village Shooter, B for Mountain Hiker)</td></tr><tr><td rowspan=1 colspan=1>RQ</td><td rowspan=1 colspan=1>FPS</td><td rowspan=1 colspan=1>VisualQuality</td><td rowspan=1 colspan=4>RQ</td><td rowspan=1 colspan=1>FPS</td><td rowspan=1 colspan=1>VisualQuality</td><td rowspan=1 colspan=1>RQ</td><td rowspan=1 colspan=1>FPS</td><td rowspan=1 colspan=1>VisualQuality</td></tr><tr><td rowspan=6 colspan=1>Stimpack</td><td rowspan=1 colspan=1>User1A (G)</td><td rowspan=1 colspan=1>Very High</td><td rowspan=1 colspan=1>30.88</td><td rowspan=1 colspan=1>81.71</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>37.91</td><td rowspan=1 colspan=1>51.01</td><td rowspan=1 colspan=1>Very High</td><td rowspan=1 colspan=1>30.17</td><td rowspan=1 colspan=1>81.71</td></tr><tr><td rowspan=1 colspan=1>User2A (F)</td><td rowspan=1 colspan=1>High</td><td rowspan=1 colspan=1>37.91</td><td rowspan=1 colspan=1>59.64</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>37.74</td><td rowspan=1 colspan=1>47.31</td><td rowspan=1 colspan=1>High</td><td rowspan=1 colspan=1>38.64</td><td rowspan=1 colspan=1>59.64</td></tr><tr><td rowspan=1 colspan=1>User3A (P)</td><td rowspan=1 colspan=1>Medium</td><td rowspan=1 colspan=1>72.05</td><td rowspan=1 colspan=1>38.1</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>35.4</td><td rowspan=1 colspan=1>38.1</td><td rowspan=1 colspan=1>Medium</td><td rowspan=1 colspan=1>61.05</td><td rowspan=1 colspan=1>38.1</td></tr><tr><td rowspan=1 colspan=1>User4B (G)</td><td rowspan=1 colspan=1>Very High</td><td rowspan=1 colspan=1>30.41</td><td rowspan=1 colspan=1>81.71</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>37.81</td><td rowspan=1 colspan=1>51.01</td><td rowspan=1 colspan=1>Medium</td><td rowspan=1 colspan=1>38.64</td><td rowspan=1 colspan=1>51.01</td></tr><tr><td rowspan=1 colspan=1>User5B (F)</td><td rowspan=1 colspan=1>High</td><td rowspan=1 colspan=1>39.22</td><td rowspan=1 colspan=1>59.64</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>36.85</td><td rowspan=1 colspan=1>47.31</td><td rowspan=1 colspan=1>Medium</td><td rowspan=1 colspan=1>38.33</td><td rowspan=1 colspan=1>47.31</td></tr><tr><td rowspan=1 colspan=1>User6B (P)</td><td rowspan=1 colspan=1>Medium</td><td rowspan=1 colspan=1>69.54</td><td rowspan=1 colspan=1>38.1</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>35.87</td><td rowspan=1 colspan=1>38.1</td><td rowspan=1 colspan=1>Medium</td><td rowspan=1 colspan=1>37.7</td><td rowspan=1 colspan=1>38.1</td></tr><tr><td rowspan=6 colspan=1>Highest-only</td><td rowspan=1 colspan=1>User1A (G)</td><td rowspan=4 colspan=1>Very High</td><td rowspan=1 colspan=1>27.69</td><td rowspan=1 colspan=1>81.71</td><td rowspan=2 colspan=4></td><td rowspan=1 colspan=1>13.4</td><td rowspan=1 colspan=1>81.71</td><td rowspan=4 colspan=1>Very High</td><td rowspan=1 colspan=1>25.32</td><td rowspan=1 colspan=1>81.71</td></tr><tr><td rowspan=1 colspan=1>User2A (F)</td><td rowspan=1 colspan=1>28.57</td><td rowspan=1 colspan=1>77.42</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>13.51</td><td rowspan=1 colspan=1>77.42</td><td rowspan=1 colspan=1>25.64</td><td rowspan=1 colspan=1>77.42</td></tr><tr><td rowspan=1 colspan=1>User3A (P)</td><td rowspan=1 colspan=1>27.87</td><td rowspan=1 colspan=1>44.84</td><td rowspan=1 colspan=1></td><td></td><td rowspan=1 colspan=2></td><td rowspan=1 colspan=1>13.09</td><td rowspan=1 colspan=1>44.84</td><td rowspan=1 colspan=1>26.06</td><td rowspan=1 colspan=1>44.84</td></tr><tr><td rowspan=1 colspan=1>User4B (G)</td><td rowspan=1 colspan=1>28.07</td><td rowspan=1 colspan=1>81.71</td><td rowspan=1 colspan=2></td><td rowspan=1 colspan=2></td><td rowspan=1 colspan=1>13.25</td><td rowspan=1 colspan=1>81.71</td><td rowspan=1 colspan=1>14.36</td><td rowspan=1 colspan=1>81.71</td></tr><tr><td rowspan=1 colspan=1>User5B (F)</td><td rowspan=2 colspan=1></td><td rowspan=1 colspan=1>28.78</td><td rowspan=1 colspan=1>77.42</td><td rowspan=2 colspan=4></td><td rowspan=1 colspan=1>13.75</td><td rowspan=1 colspan=1>77.42</td><td rowspan=2 colspan=1></td><td rowspan=1 colspan=1>13.87</td><td rowspan=1 colspan=1>77.42</td></tr><tr><td rowspan=1 colspan=1>User6B (P)</td><td rowspan=1 colspan=1>28.47</td><td rowspan=1 colspan=1>44.84</td><td rowspan=1 colspan=1>13.46</td><td rowspan=1 colspan=1>44.84</td><td rowspan=1 colspan=1>14.01</td><td rowspan=1 colspan=1>44.84</td></tr><tr><td rowspan=6 colspan=1>Lowest-only</td><td rowspan=1 colspan=1>User1A (G)</td><td rowspan=6 colspan=1>Low</td><td rowspan=6 colspan=1>120</td><td rowspan=1 colspan=1>24.43</td><td rowspan=6 colspan=4>Low</td><td rowspan=6 colspan=1>120</td><td rowspan=1 colspan=1>24.43</td><td rowspan=6 colspan=1>Low</td><td rowspan=6 colspan=1>120</td><td rowspan=1 colspan=1>24.43</td></tr><tr><td rowspan=1 colspan=1>User2A (F)</td><td rowspan=1 colspan=1>22.76</td><td rowspan=1 colspan=1>22.76</td><td rowspan=1 colspan=1>22.76</td></tr><tr><td rowspan=1 colspan=1>User3A (P)</td><td rowspan=1 colspan=1>16.98</td><td rowspan=1 colspan=1>16.98</td><td rowspan=1 colspan=1>16.98</td></tr><tr><td rowspan=1 colspan=1>User4B (G)</td><td rowspan=1 colspan=1>24.43</td><td rowspan=1 colspan=1>24.43</td><td rowspan=1 colspan=1>24.43</td></tr><tr><td rowspan=1 colspan=1>User5B (F)</td><td rowspan=1 colspan=1>22.76</td><td rowspan=1 colspan=1>22.76</td><td rowspan=1 colspan=1>22.76</td></tr><tr><td rowspan=1 colspan=1>User6B (P)</td><td rowspan=1 colspan=1>16.98</td><td rowspan=1 colspan=1>16.98</td><td rowspan=1 colspan=1>16.98</td></tr><tr><td rowspan=6 colspan=1>dJay [13]</td><td rowspan=1 colspan=1>User1A (G)</td><td rowspan=3 colspan=1>High</td><td rowspan=1 colspan=1>39.35(25.81)</td><td rowspan=1 colspan=1>65.42(81.71)</td><td rowspan=2 colspan=4></td><td rowspan=1 colspan=1>34.56(19.9)</td><td rowspan=1 colspan=1>51.01(65.42)</td><td rowspan=2 colspan=1>High(Very High)</td><td rowspan=1 colspan=1>37.9(23.44)</td><td rowspan=1 colspan=1>65.42(81.71)</td></tr><tr><td rowspan=1 colspan=1> $\operatorname { U s e r } 2 _ { A } \left( \operatorname { F } \right)$ </td><td rowspan=1 colspan=1>40.61(26.1)</td><td rowspan=1 colspan=1>59.64(77.42)</td><td rowspan=1 colspan=1>34.41(19.5)</td><td rowspan=1 colspan=1>47.31(59.64)</td><td rowspan=1 colspan=1>37.38(23.7)</td><td rowspan=1 colspan=1>59.64(77.42)</td></tr><tr><td rowspan=1 colspan=1>User3A (P)</td><td rowspan=1 colspan=1>40.48(26.2)</td><td rowspan=1 colspan=1>42.57(44.84)</td><td rowspan=1 colspan=4>Medium</td><td rowspan=1 colspan=1>36.44(19.78)</td><td rowspan=1 colspan=1>38.1(42.57)</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>37.4(23.81)</td><td rowspan=1 colspan=1>42.57(44.84)</td></tr><tr><td rowspan=1 colspan=1>User4B (G)</td><td rowspan=1 colspan=1>(Very High)</td><td rowspan=1 colspan=1>39.63(26.41)</td><td rowspan=1 colspan=1>65.42(81.71)</td><td rowspan=1 colspan=4>(High)</td><td rowspan=1 colspan=1>37.11(19.34)</td><td rowspan=1 colspan=1>51.01(65.42)</td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>36.59(13.4)</td><td rowspan=1 colspan=1>51.01(65.42)</td></tr><tr><td rowspan=1 colspan=1>User5B (F)</td><td rowspan=2 colspan=1></td><td rowspan=1 colspan=1>40.01(25.9)</td><td rowspan=1 colspan=1>59.64(77.42)</td><td rowspan=2 colspan=4></td><td rowspan=1 colspan=1>36.8(19.48)</td><td rowspan=1 colspan=1>47.31(59.64)</td><td rowspan=2 colspan=1>Medium(High)</td><td rowspan=1 colspan=1>37.08(13.21)</td><td rowspan=1 colspan=1>47.31(59.64)</td></tr><tr><td rowspan=1 colspan=1>User6B (P)</td><td rowspan=1 colspan=1>39.93(26.21)</td><td rowspan=1 colspan=1>42.57(44.84)</td><td rowspan=1 colspan=1>37.2(19.14)</td><td rowspan=1 colspan=1>38.1(42.57)</td><td rowspan=1 colspan=1>36.9(12.97)</td><td rowspan=1 colspan=1>38.1(42.57)</td></tr></table>

$$
S e r \nu i c e ~ Q u a l i t y ~ S c o r e = F P S \_ S c o r e _ { u } \cdot V M A F _ { u }\tag{6}
$$

Service Quality Comparison. Table 3 summarizes the serving states of users under Stimpack and the baselines across three experimental scenarios: Scenario 1 (Village Shooter), Scenario 2 (Mountain Hiker), and Scenario 3 (Mixed-game Case). In Scenario 3, Group A plays Village Shooter, while Group B plays Mountain Hiker. Since dJay lacks a stabilization mechanism, it faces RQ oscillation overheads. Therefore, we report FPS and visual quality metrics for the two oscillating RQ levels (shown in parentheses) that it alternates between. Stimpack’s results, by contrast, are the final stabilized serving states.

Figure 12 shows the comparative results of the service quality scores based on the serving states in Table 3. dJay’s score is the average of the two oscillating RQ levels.

Scenario 1. In Figure 12a, Stimpack (red) shows the better service quality scores across all users. For users with (G) and (F) network conditions, the highest-only case (blue) achieves comparable results to Stimpack, as their FPS remains close to, though slightly below, tFPS. However, the highest-only case shows quality degradation for Use $\mathrm { r } 3 _ { A }$ and User6<sub>B</sub> (P) due to its failure to account for compression losses under network conditions, which results in inefficient resource usage.

dJay’s performance (green) falls short of Stimpack due to RQ oscillation overheads for users with (G) and (F) network conditions. Similar to the highest-only case, dJay’s inability to account for varying network conditions leads to inefficient resource usage for User3<sub>A</sub> and User6<sub>B</sub> (P). At the other extreme, the lowest-only case (yellow), despite high FPS, delivers consistently poor service quality due to its minimal RQ that results in low visual quality.

Stimpack achieves better service quality through optimized resource allocation, enhancing visual quality for users with (G) and (F) network conditions while reducing RQs for users with (P) to prevent resource waste. In this scenario, the most competitive baseline is dJay. Stimpack outperforms dJay by 19% in the averaged score across all users: 31.2 for Stimpack and 26.2 for dJay.

Scenario 2. In Figure 12b, the service quality results differ notably due to Mountain Hiker’s higher resource demands, resulting in lower service quality scores across all cases. The highest-only case shows particularly poor results as its FPS drops far below the playable threshold (∼13 FPS).

For dJay, the performance difference compared to Stimpack becomes less pronounced for $\mathrm { U s e r } 3 _ { A }$ and User6 (P). This is because the heavy load limits both systems’ ability to increase RQ, thereby reducing dJay’s tendency to waste resources with RQ adjustments that are agnostic to user-side quality.

In Scenario 2, the lowest-only case is the most competitive baseline, as it maintains smooth gameplay. Stimpack outperforms it by a small margin, 5% in the averaged score across all users: 22.4 for Stimpack and 21.3 for the lowest-only case. As summarized in Table 3, Stimpack optimizes performance by stabilizing all users’ RQ at Medium, striking a balance between maintaining FPS and visual quality. The serving states of Stimpack (Medium, 38 FPS) achieve better results with the aggregate metric than those of the lowest-only case (Low, 120 FPS). However, users may have different subjective preferences; some may prioritize visual quality over FPS, while others may prefer smoother gameplay. We further explore the user preferences in our qualitative user study.

![](images/14bd03c5a5e5284e1f894bb284b46126dbfd926a780407d05a7a02eedfc469da.jpg)  
(a) Scenario 1: Village Shooter

![](images/29e5f085393c82a0fcc392e88b567dec792c03f995fa586dc54683a80565a553.jpg)  
(b) Scenario 2: Mountain Hiker

![](images/73bb49c20a2de2dc08163817590e1656675a81e0419e4c29107251f898d1e53e.jpg)  
(c) Scenario 3: Mixed games  
Figure 12: Service quality score comparison of Stimpack and the other baselines. The dashed line corresponds to the score of 30 FPS with High RQ and good network condition.

Scenario 3. In Figure 12c, the mixed-game scenario shows Stimpack’s versatility in handling heterogeneous workloads. For Group A playing Village Shooter (moderate resource demands), Stimpack maintains higher RQs for User $1 _ { A }$ (G) and User2<sub>A</sub> (F) similar to the highest-only case. Unlike the highest-only case, Stimpack adjusts the RQ of User3<sub>A</sub> (P) to an efficient level, balancing visual quality and FPS. For Group B playing Mountain Hiker (higher resource demands), the efficient RQ levels are close to the lowest-only case. In this scenario, Stimpack achieves 24% higher service quality than the lowest-only case, with scores of 26.5 and 21.3, respectively.

The results demonstrate Stimpack’s adaptability in finding efficient operating states between the two extremes. When a game’s resource demand is high and a server is heavily loaded, Stimpack may converge to the lowest RQ settings to maintain above-threshold FPS, similar to the lowest-only case. Conversely, when resources are sufficient and a game’s resource demand is low, Stimpack matches the highest RQ settings to improve visual quality with a playable FPS. Through its userside quality-aware RQ optimization, Stimpack sets efficient RQ settings for users of different network conditions based on game workloads and serving states, maximizing aggregate service quality.

## 6.3.3 Qualitative User Evaluation

Methodology. To validate Stimpack’s performance, we conduct a user study based on the mixed-game case (Scenario

3). The study involves 30 participants aged 20-58, with varying levels of video game familiarity: 11 very familiar, 15 somewhat familiar, and 4 not really familiar.

Participants compare pairs of anonymous recorded gaming clips (A and B), where one is served by Stimpack and the other by a baseline. They are asked to choose which clip they preferred in terms of smoothness and visual quality, or indicate a draw, following a subjective evaluation methodology [20]. Following the initial survey, we asked participants to provide additional feedback to explore the reasons behind their choices. Based on the responses, a winning rate is calculated using the formula in Eq. 7, which serves as a metric to compare Stimpack’s performance against the baselines.

$$
W i n n i n g R a t e = \frac { W i n s + 0 . 5 \cdot D r a w s } { T o t a l \ C o m p a r i s o n s }\tag{7}
$$

Stimpack vs dJay. As shown in Figure 13, Stimpack consistently outperforms dJay across all users. This demonstrates the effectiveness of Stimpack’s holistic approach, which incorporates both user-side quality-aware RQ adaptation and a stabilization mechanism. One notable observation from our user feedback is that the unstable gaming experience caused by dJay’s lack of a stabilization mechanism was also a factor in users’ preferences for Stimpack. While this aspect was not directly captured in the quantitative score results, it underscores the importance of smooth and stable gaming experiences, which Stimpack delivers effectively.

Stimpack vs Highest-only. For Mountain Hiker, Stimpack significantly outperforms the highest-only case, since the latter struggles to maintain playable FPS. For Village Shooter, Stimpack’s winning rate decreases as a user’s network condition gets better: 92% for $\mathrm { U s e r } 3 _ { A }$ (P), 73% for $\mathrm { U s e r } 2 _ { A }$ (F), and 62% for User $1 _ { A }$ (G). These results align with the service quality scores, where the highest-only case becomes more competitive as the benefits of its higher RQ settings become pronounced for users with better network conditions and FPS

## slightly below tFPS.

Stimpack vs Lowest-only. For Village Shooter, Stimpack shows a high winning rate against the lowest-only case. Interestingly, Stimpack’s winning rate for $\operatorname { U s e r } 2 _ { A } \left( \operatorname { F } \right)$ is $83 \%$ which is higher than the 73% for $\mathrm { U s e r } 1 _ { A } \left( \mathbf { G } \right)$ . Based on the feedback, this result is attributed to subjective preferences with different weightings between visual quality and smoothness. $\mathrm { U s e r l } _ { A } \left( \mathbf { G } \right)$ is served with (Very High, ∼30 FPS) by Stimpack. Compared to the lowest-only case (Low, 120 FPS), some participants preferred the smoother clip, while others favored the better visual quality. As $\mathrm { U s e r } 2 _ { A }$ (F) is served with (High, 39 FPS), the participants perceived a more balanced experience with both good visual quality and smoothness, leading to a higher winning rate than User1<sub>A</sub> (G).

For Mountain Hiker, Stimpack’s winning rate is lower than the lowest-only case except for the good network condition: 56% for $\operatorname { U s e r } 4 _ { B } \left( \mathbf { G } \right)$ , 47% for User5 (F), and 35% for $\mathrm { U s e r } 6 _ { B }$ (P). Stimpack optimizes for Medium RQ with ∼38 FPS for Group B, while the lowest-only case provides Low RQ with 120 FPS. Participants’ feedback suggests that in this situation, many users prefer the significant smoothness of the lowestonly case over the visual quality provided by Stimpack. This finding highlights a more fundamental issue: a lack of an objective metric for gaming experience that comprehensively captures a user’s subjective trade-off between FPS and visual quality. The development of such a metric would enable better system performance, but we leave this as future work as it is beyond the scope of this paper.

## 6.3.4 Summary

Our evaluation on service quality demonstrates that Stimpack’s core mechanisms effectively manage service quality, going beyond simply serving more users. Through quantita tive evaluation, we show that in both gradual and bursty sce narios, Stimpack utilizes the same resources to accommodate more users by adapting and stabilizing their RQs, achieving up to 24% higher service quality scores compared to the most competitive baseline in each scenario. Additionally, we conducted further evaluations under the situation where users network conditions fluctuate and demonstrated that Stimpack effectively operates with such real-world network dynamics (Appendix D). From a qualitative perspective, while user gaming experience is subjective and further research is needed to develop a comprehensive metric that captures this subjectivity, our user study shows Stimpack’s features are effective in maintaining service quality in most scenarios with a high winning rate against the baselines.

## 7 Related Work

Previous research has focused on improving cloud gaming service quality and efficiency through various approaches. One popular method involves optimizing server provisioning and allocation based on user demand and geographical distri bution to minimize network latency and service operational costs [1, 4, 5, 10, 21, 35, 44].

![](images/73cb6abab75059fa43c96ebc1656da76b43ec80d02c0cf2afd8843e5b21a4dbf.jpg)  
(a) Village Shooter

![](images/f5e834b7e9a056b745474eb95fda793bdcb2f3d2bee0ba1442b0455f807dbfe7.jpg)  
(b) Mountain Hiker  
Figure 13: The winning rate of Stimpack against the other baselines from the user study under Scenario 3

Another line of research has explored enhancing server resource efficiency through GPU scheduling and resource allocation, utilizing virtual machines (VMs) and virtualized GPUs [14, 16, 29, 45, 47, 48]. From the perspective that Stimpack utilizes an application-level knob to adapt user workloads and improve per-GPU scalability, it is orthogonal to those previous works focused on server allocation and GPU scheduling. This suggests potential opportunities for joint optimizations with previously proposed techniques to reduce the operational cost of cloud gaming services while maintaining service quality and availability.

Some works have leveraged RQ adjustments for scalability [13, 42]. Wang et al. presented a system that reduces bandwidth usage by lowering streamed frame resolution, while Grizan et al. proposed dJay, which adjusts RQ to reduce GPU resource usage. While dJay shares similarity with Stimpack in using RQ, Stimpack has more advanced approaches with its user-perceived quality-aware RQ optimization, efficiencybased prioritization, and RQ stabilization mechanisms (more details in Appendix E). In our evaluation, we demonstrate the effectiveness of Stimpack’s features for gaming service quality compared to existing approaches including dJay.

## 8 Conclusion

This paper introduced a new insight: the computational effort for real-time content generation in cloud gaming can be wasted because the resulting high-quality output becomes ineffective on the user side due to network-induced lossy compression. Building on this insight, we developed Stimpack, a novel system that adaptively optimizes RQ by balancing server-side costs with user-perceived visual quality. Stimpack’s efficiency-driven approach significantly improves server scalability, allowing it to serve more users while ensur ing a stable and satisfactory experience. Our comprehensive evaluations and a user study confirmed that Stimpack provides a measurably better and more consistent user experience than existing methods, validating its effectiveness beyond just performance metrics.

## Acknowledgment

We thank our shepherd, Zili Meng, and the anonymous reviewers for their invaluable feedback and help in improving the paper. This work has been partially supported by NSF projects CCF-2217070 and CNS-1909769, the Applications Driving Architectures (ADA) Research Center, a JUMP Center co-sponsored by SRC and DARPA, and by funding and equipment gifts from VMware and Intel, and travel support from Dolby Laboratories.

## References

[1] Mohaddeseh Basiri and Abbas Rasoolzadegan. Delayaware resource provisioning for cost-efficient cloud gaming. IEEE Transactions on Circuits and Systems for Video Technology, 28(4):972–983, 2016.

[2] Hao Chen, Xu Zhang, Yiling Xu, Ju Ren, Jingtao Fan, Zhan Ma, and Wenjun Zhang. T-gaming: A costefficient cloud gaming system at scale. IEEE Transactions on Parallel and Distributed Systems, 30(12):2849– 2865, 2019.

[3] Sharon Choy, Bernard Wong, Gwendal Simon, and Catherine Rosenberg. The brewing storm in cloud gaming: A measurement study on cloud to end-user latency. In 2012 11th Annual Workshop on Network and Systems Supportfor Games (NetGames), pages 1–6. IEEE, 2012.

[4] Yunhua Deng, Yusen Li, Ronald Seet, Xueyan Tang, and Wentong Cai. The server allocation problem for sessionbased multiplayer cloud gaming. IEEE Transactions on Multimedia, 20(5):1233–1245, 2017.

[5] Yunhua Deng, Yusen Li, Xueyan Tang, and Wentong Cai. Server allocation for multiplayer cloud gaming. In Proceedings ofthe 24th ACM international conference on Multimedia, pages 918–927, 2016.

[6] FFmpeg team. Ffmpeg, a complete, cross-platform solution to record, convert and stream audio and video. https://www.ffmpeg.org/, 2026.

[7] Godot Foundation. Godot engine - free and open source 2d and 3d game engine. https://godotengine.org/, 2026.

[8] Game Asset Factory. Medieval houses modular vol 2. https://www. unrealengine.com/marketplace/en-US/item/ 96a5ab5b99ef4c1ab36a1bbc5a36074a, 2026.

[9] Epic Games. Unreal engine: The most powerful real-time 3d creation platform. https://www. unrealengine.com, 2026.

[10] Yongqiang Gao, Lin Wang, and Jiantao Zhou. Costefficient and quality of experience-aware provisioning of virtual machines for multiplayer cloud gaming in geographically distributed data centers. IEEE Access, 7:142574–142585, 2019.

[11] Google. Webrtc, real-time communication for the web. https://webrtc.org/, 2026.

[12] Philippe Graff, Xavier Marchal, Thibault Cholez, Stéphane Tuffin, Bertrand Mathieu, and Olivier Festor. An analysis of cloud gaming platforms behavior under different network constraints. In 2021 17th International Conference on Network and Service Management (CNSM), pages 551–557. IEEE, 2021.

[13] Sergey Grizan, David Chu, Alec Wolman, and Roger Wattenhofer. djay: Enabling high-density multi-tenancy for cloud gaming servers with dynamic cost-benefit gpu load balancing. In Proceedings of the sixth ACM symposium on cloud computing, pages 58–70, 2015.

[14] Haibing Guan, Jianguo Yao, Zhengwei Qi, and Runze Wang. Energy-efficient sla guarantees for virtualized gpu in cloud gaming. IEEE Transactions on Parallel and Distributed Systems, 26(9):2434–2443, 2014.

[15] Jin Heo, Ketan Bhardwaj, and Ada Gavrilovska. Flexr: A system enabling flexibly distributed extended reality. In Proceedings of the 14th Conference on ACM Multimedia Systems, pages 1–13, 2023.

[16] Alex Herrera. Nvidia grid: Graphics accelerated vdi with the visual performance of a workstation. Nvidia Corp, pages 1–18, 2014.

[17] Stefan Holmer, H Lundin, G Carlucci, L De Cicco, and S Mascolo. A google congestion control algorithm for real-time communication on the world wide web. IETF Draft, June, 2015.

[18] Hua-Jun Hong, Chih-Fan Hsu, Tsung-Han Tsai, Chun-Ying Huang, Kuan-Ta Chen, and Cheng-Hsin Hsu. Enabling adaptive cloud gaming in an open-source cloud gaming platform. IEEE Transactions on Circuits and Systemsfor Video Technology, 25(12):2078–2091, 2015.

[19] iMatix. Zeromq, an open-source universal messaging library. https://zeromq.org/, 2026.

[20] ITU-T. Subjective video quality assessment methods for multimedia applications. Recommendation ITU-T P.910 (10/2023), 2023.

[21] Yusen Li, Changjian Zhao, Xueyan Tang, Wentong Cai, Xiaoguang Liu, Gang Wang, and Xiaoli Gong. Towards minimizing resource usage with qos guarantee in cloud gaming. IEEE Transactions on Parallel and Distributed Systems, 32(2):426–440, 2020.

[22] Zhi Li, Christos Bampis, Julie Novak, Anne Aaron, Kyle Swanson, Anush Moorthy, and JD Cock. Vmaf: The journey continues. Netflix Technology Blog, 25(1), 2018.

[23] Margaret Kurniawan, Hiroshi Hara. What is frame rate? https://www.adobe.com/creativecloud/ video/discover/frame-rate.html, 2024.

[24] Florian Metzger, Stefan Geißler, Alexej Grigorjew, Frank Loh, Christian Moldovan, Michael Seufert, and Tobias Hoßfeld. An introduction to online video game qos and qoe influencing factors. IEEE Communications Surveys & Tutorials, 24(3):1894–1925, 2022.

[25] Microsoft. Xbox cloud gaming. https://www.xbox. com/en-us/play, 2026.

[26] Nvidia Corporation. Geforce now - the next generation in cloud gaming. https://www.nvidia.com/en-us/ geforce-now/, 2024.

[27] Yen-Fu Ou, Zhan Ma, Tao Liu, and Yao Wang. Perceptual quality assessment of video considering both frame rate and quantization artifacts. IEEE Transactions on Circuits and Systemsfor Video Technology, 21(3):286– 298, 2010.

[28] Fabian Pedregosa, Gaël Varoquaux, Alexandre Gramfort, Vincent Michel, Bertrand Thirion, Olivier Grisel, Mathieu Blondel, Peter Prettenhofer, Ron Weiss, Vincent Dubourg, et al. Scikit-learn: Machine learning in python. the Journal of machine Learning research, 12:2825–2830, 2011.

[29] Zhengwei Qi, Jianguo Yao, Chao Zhang, Miao Yu, Zhizhou Yang, and Haibing Guan. Vgris: Virtualized gpu resource isolation and scheduling in cloud gaming. ACM Transactions on Architecture and Code Optimization (TACO), 11(2):1–25, 2014.

[30] Mahalakshmi Ramamurthy and Vasudevan Lakshminarayanan. Human vision and perception. In Handbook of advanced lighting technology, pages 1–23. Springer, 2015.

[31] Peter Reichl, Sebastian Egger, Raimund Schatz, and Alessandro D’Alconzo. The logarithmic nature of qoe and the role of the weber-fechner law in qoe assessment. In 2010 IEEE International Conference on Communications, pages 1–5. IEEE, 2010.

[32] Saeed Shafiee Sabet, Steven Schmidt, Saman Zadtootaghaj, Babak Naderi, Carsten Griwodz, and Sebastian Möller. A latency compensation technique based on game characteristics to mitigate the influence of delay on cloud gaming quality of experience. In Proceedings of the 11th ACM Multimedia Systems Conference, pages 15–25, 2020.

[33] Henning Schulzrinne, Stephen Casner, Ron Frederick, and Van Jacobson. Rtp: A transport protocol for realtime applications. Technical report, 2003.

[34] Ryan Shea, Jiangchuan Liu, Edith C-H Ngai, and Yong Cui. Cloud gaming: architecture and performance. IEEE network, 27(4):16–21, 2013.

[35] Ivan Slivar, Lea Skorin-Kapov, and Mirko Suznjevic. Qoe-aware resource allocation for multiple cloud gaming users sharing a bottleneck link. In 2019 22nd conference on innovation in clouds, internet and networks and workshops (ICIN), pages 118–123. IEEE, 2019.

[36] Omar Soliman, Abdelmounaam Rezgui, Hamdy Soliman, and Najib Manea. Mobile cloud gaming: Issues and challenges. In International Conference on Mobile Web and Information Systems, pages 121–128. Springer, 2013.

[37] StylArts. Stylized fantasy provencal. https: //www.unrealengine.com/marketplace/en-US/ item/f0f978cdc78348b5b5d0b1c5a11e6d53, 2026.

[38] Gary J Sullivan, Jens-Rainer Ohm, Woo-Jin Han, and Thomas Wiegand. Overview of the high efficiency video coding (hevc) standard. IEEE Transactions on circuits and systems for video technology, 22(12):1649–1668, 2012.

[39] Unity Technologies. Unity real-time development platform. https://unity.com, 2026.

[40] Karthik Vaidyanathan, Marco Salvi, Robert Toth, Theresa Foley, Tomas Akenine-Möller, Jim Nilsson, Jacob Munkberg, Jon Hasselgren, Masamichi Sugihara, Petrik Clarberg, et al. Coarse pixel shading. In Proceed ings ofhigh performance graphics, pages 9–18. 2014.

[41] J. van der Hooft, S. Petrangeli, T. Wauters, R. Huysegems, P. Rondao Alface, T. Bostoen, and F. De Turck. HTTP/2-based adaptive streaming of HEVC video over 4G/LTE networks. IEEE Communications Letters, 20(11):2177–2180, 2016.

[42] Shaoxuan Wang and Sujit Dey. Adaptive mobile cloud computing to enable rich mobile multimedia applications. IEEE Transactions on Multimedia, 15(4):870– 883, 2013.

[43] Thomas Wiegand, Gary J Sullivan, Gisle Bjontegaard, and Ajay Luthra. Overview of the h. 264/avc video coding standard. IEEE Transactions on circuits and systemsfor video technology, 13(7):560–576, 2003.

[44] Mehrdad Hosseinnejad Yami, Farhad Pakdaman, and Mahmoud Reza Hashemi. Sara-sdn: state aware resource allocation in sdn to improve qoe in cloud gaming.

In Proceedings of the 25th ACM Workshop on Packet Video, pages 8–14, 2020.

[45] Chao Zhang, Jianguo Yao, Zhengwei Qi, Miao Yu, and Haibing Guan. vgasa: Adaptive scheduling algorithm of virtualized gpu resource in cloud gaming. IEEE Transactions on Parallel and Distributed Systems, 25(11):3036– 3045, 2013.

[46] Qunshu Zhang and Xiaoxing Zhu. Under the hood: Meta’s cloud gaming infrastructure. https://engineering.fb.com/2022/06/09/web/ cloud-gaming-infrastructure/, 2022.

[47] Wei Zhang, Xiaofei Liao, Peng Li, Hai Jin, Li Lin, and Bing Bing Zhou. Fine-grained scheduling in cloud gaming on heterogeneous cpu-gpu clusters. IEEE Network, 32(1):172–178, 2017.

[48] Youhui Zhang, Peng Qu, Jiang Cihang, and Weimin Zheng. A cloud gaming system based on user-level virtualization and its resource scheduling. IEEE Transactions on Parallel and Distributed Systems, 27(5):1239–1252, 2015.

## A Trade-offs in RQ Control Granularity

Stimpack currently employs coarse-grained RQ adjustments by leveraging predefined game engine presets, as discussed in our background analysis (§2). While this approach to the rendering pipeline enables the high cost-reduction potential necessary for maximizing per-GPU scalability, it introduces reconfiguration overhead. As observed in §4.4, this can lead to transient FPS down-spikes during RQ transitions. In contrast, fine-grained quality adjustments at later pipeline stages, such as Variable Rate Shading (VRS) [40], could offer smoother RQ transitions with lower overhead. However, such localized adjustments are inherently limited in their ability to reduce overall rendering costs compared to the broader pipeline-level optimizations which Stimpack utilizes. Thus, a trade-off exists between the granularity of RQ control, the achievable resource savings, and the associated transition overhead. While this work mainly focuses on demonstrating the benefits of userperceived quality-aware resource optimization through coarsegrained adjustments, identifying which stages of the rendering pipeline offer the efficient balance of adjustment overhead, cost-reduction capacity, and user-perceived quality remains an area for future investigation.

## B Model Generalization and Practical Deployment Strategy

Stimpack optimizes resource efficiency by assigning RQ based on a predictive model of user-side frame quality. This section discusses the model’s generalization capabilities and outlines a deployment strategy tailored for production cloud gaming environments.

Model Robustness with Cross Validation. To evaluate the robustness of our quality prediction model, we performed cross-validation across the collected dataset. Following the methodology in §4.2, we partitioned the data by game scene locations, training the model on specific subsets and testing it on unseen scenes. This process was iterated across all scene combinations.

Figure 14 illustrates the prediction error (RMSE) distribution for various regression models (SVR, Linear, KNN, Decision Tree, AdaBoost, and Voting). We observe a trade-off: models with higher overall errors (SVR, Linear, AdaBoost, Voting) produce fewer outliers, whereas those with lower median errors (KNN, DT) exhibit more frequent outliers. This indicates that while KNN and DT perform well on average, they can fail on certain scenes with unique characteristics, e.g., graphics complexities or motion dynamics, that deviate from the training distribution. This observation is corroborated by the average VMAF heatmaps in Figure 15; even under identical RQ and QP settings, the Forest and Sky Field scenes of Figure 6 yield different quality changes, highlighting how scene-specific characteristics impact prediction performance.

![](images/cfd04db6fa59fc446171688dddf3fabe1c4a2dc90f17240cb2a618f9644db762.jpg)  
Figure 14: The distribution of prediction errors (RMSE) from cross-validation for different prediction models

Practical Deployment Strategy. These findings suggest that a single general model may not suffice for all scenarios, necessitating a trade-off between model generalization and specialization. To navigate this in production environments, we envision a hybrid deployment strategy.

In the video game industry, a few blockbuster AAA titles command extensive player bases, while a long tail of diverse, less popular games exists. For these high-impact titles, the significant QoE gains from specialized models can justify the additional costs of per-game training and maintenance. Conversely, the vast long tail of titles can be served by a general model, ensuring broad system scalability without the need for exhaustive per-title optimization.

Beyond the parameters investigated in this study (RQ and QP), prediction accuracy could be further refined by incorporating content-aware features with advanced prediction methods. For instance, integrating scene metadata such as motion intensity, texture complexity, or even user-side display characteristics could provide a more granular understanding of perceived quality. While exploring these high-dimensional feature sets is beyond the scope of this paper, such approaches would enhance the prediction model’s robustness across diverse game play scenarios.

## C Metric Validity: Current Approach and Comprehensive QoE

Rationale for Service Quality Score. To the best of our knowledge, a unified and standardized metric that fully captures cloud gaming QoE does not currently exist [24]. Traditionally, gaming performance has been evaluated using disjoint metrics, primarily visual quality (e.g., PSNR, SSIM, VMAF) and smoothness (e.g., FPS, frame time). However, evaluating these dimensions in isolation fails to capture the holistic user experience. To address this gap, we designed the service quality score (Eq. 6) by combining VMAF and a logarithmic FPS score. The logarithmic scaling of FPS re flects the Weber-Fechner law of the human visual system, where the perceived benefit of higher frame rates diminishes as FPS increases [31]. This fused metric facilitates the quantitative comparison of Stimpack against existing baselines by providing a single, representative value for overall service quality.

![](images/9d7a4ddd808fea24b30bc85ba09c6021bc9df4bd035e490dbe9d01a01fe9cafc.jpg)  
(a) Forest

![](images/230e46def051010f7660451e908d06301e498a2e98844a65ee589934a4d1e3cd.jpg)  
(b) Sky Field  
Figure 15: The VMAF heatmaps with different RQs and QPs in two sample scenes

The Need for Holistic QoE Metrics. We acknowledge that the service quality score is a proxy and does not yet encompass all factors influencing user experience, particularly network performance metrics inherent to cloud gaming, such as jitter, packet loss, and latency. As VMAF successfully fused multiple metrics into a comprehensive perceptual quality score through extensive validation, similar efforts are required to develop such QoE metrics that incorporate both gaming and network dimensions. We argue that the current lack of such comprehensive metrics acts as a constraint, limiting the development of more efficient cloud gaming systems and the ability to quantify system design trade-offs.

Towards Application-Specific Efficiency. Stimpack positions itself as a stepping stone toward this goal. In this work, we demonstrate that incorporating application-level awareness into resource optimization leads to superior userperceived quality while simultaneously improving scalability. This highlights the relationship between metric design and system efficiency. We argue that the development of more reliable, holistic QoE metrics, incorporating visual fidelity, smoothness, and network interactivity, will unlock new levels of efficiency for cloud gaming systems, and we leave the integration of these factors as a future research direction.

## D Performance under Real-World Dynamics and Stress

## D.1 Adaptability to Dynamic Network Conditions

To validate Stimpack’s effectiveness in realistic cloud gaming scenarios, we conducted additional experiments using dynamic network conditions. In our evaluations (§6), even when considering multiple users with different QPs, we assumed their QP values remained constant throughout the session.

![](images/32472f2350a2bb64f68200ae9f8279e84e8bed0f0c41eff04a49157135e1cc41.jpg)  
(a) The selected 4G/LTE bandwidth traces for 4 users

![](images/7e6f3ef2353a1fb52ea764b5c761add467954764172066c051e44f2df67e3cb6.jpg)  
(b) The generated QP traces from the bandwidth traces  
Figure 16: The bandwidth and QP traces used in the dynamic network condition experiment

While this synthetic setup was beneficial for evaluating Stimpack’s core mechanisms, it does not fully represent real-world cloud gaming environments, where users’ network conditions fluctuate over time, directly impacting the compression levels applied to their video streams.

Experimental Setup. To reflect real-world network dynamics, we designed an experiment where each user’s QP trace varies based on actual 4G/LTE bandwidth measurements [41]. We selected four distinct bandwidth traces (Figure 16a) for four concurrent users playing Village Shooter. By compressing a gameplay clip with FFmpeg [6] to match these bandwidth logs, we generated corresponding QP traces (Figure 16b). As expected, the QP traces exhibit an inverse relationship with bandwidth: lower bandwidth necessitates a higher QP (more lossy compression), while higher bandwidth allows for better frame quality with a lower QP.

Results and Analysis. We measured how Stimpack optimizes RQs for each user under these dynamic QP conditions. Figure 17 shows the RQ traces for the four users. A key observation is that each user’s RQ level closely mirrors their bandwidth trace in Figure 16a, demonstrating that Stimpack effectively adapts RQs in response to changing network condi tions with prioritization. Specifically, User 1 is maintained at a Medium RQ during an initial period of poor network condition (∼200 s), while the others are prioritized with higher RQs due to their superior bandwidth. Around ∼200 s, as User 1’s network condition improves and User 2’s degrades, Stimpack dynamically adjusts their RQs by increasing User 1’s RQ to Very High and lowering User 2’s to Low. Later, around ∼400 s, as User 2’s condition recovers and the others worsen, Stimpack again reallocates resources, elevating User 2’s RQ to Very High while reducing the others. These adjustments demonstrate that Stimpack adaptively reallocates resources based on real-time network conditions, effectively identifying which users can benefit most from higher rendering quality. Furthermore, Figure 18 confirms that Stimpack maintains a playable FPS for all users throughout these transitions.

![](images/04dec7d7fb776fc0af43cff8f907cb7f0480d8aae562047f62f9990c4f07984a.jpg)  
Figure 17: The RQ traces for 4 users under dynamic network conditions

![](images/9bdec2cf0dd8306b12ba42cb09d8f10488ee4bd3f9fe93374735c7c84e27de0b.jpg)  
Figure 18: The FPS traces for 4 users under dynamic network conditions

## D.2 Limitations and Cluster-Level Orchestration

While Stimpack improves per-GPU scalability, our evaluations revealed its operational boundaries under extreme stress. When a single server is subjected to excessive load, Stimpack must prioritize basic playability by aggressively reducing RQs across all sessions. As shown with Scenario 2 of Table 3, the opportunity for Stimpack’s to adjust RQs becomes limited in such saturated states, as there is insufficient GPU budget to promote a user’s RQ without compromising others’ playability. These observations indicate that under extreme overload, localized optimization alone cannot overcome the resource constraints.

Such results imply that the performance gains from Stimpack are most effective when the system has sufficient operational headroom to make meaningful trade-offs, necessitating its integration into a more comprehensive system architecture. In a practical production environment, Stimpack is intended to function as a optimization layer that manages per-GPU efficiency for individual servers. To achieve end-to-end reliability, it should be paired with cluster-level orchestration that operates at a higher hierarchy. This management layer would handle workload distribution and admission control mechanisms to prevent individual servers from reaching the saturation points where Stimpack’s optimization capacity becomes limited.

## E Qualitative Comparison: Paradigm Shift from Prior Work

While prior works like dJay [13] have successfully demonstrated the potential of adjusting RQ to conserve GPU resources, Stimpack represents a fundamental shift from servercentric resource management to end-to-end experience opti mization. We summarize the qualitative differences in Table 4. Compression-Awareness vs. Network-Blindness. The most critical distinction lies in how the system perceives quality. dJay operates in a network-blind manner; it assumes that higher rendering quality on the server is translated to better visual quality on the user side, provided the target FPS is met. However, as our results show (Figure 1 and 4), this assumption is not always valid in cloud gaming scenarios where the rendered frames are not transmitted losslessly. High-fidelity frames rendered by dJay may be severely degraded by the video encoder when the bitrate is insufficient, resulting in wasted GPU resources that do not contribute to the user’s effective experience. In contrast, Stimpack is compression aware. By explicitly modeling the interaction between RQs and QPs, Stimpack identifies the point of diminishing returns. It recognizes when a user’s network condition cannot sustain high detail and lower rendering effort, redirecting those resources to users who can actually perceive the improvement. Efficiency-Based Prioritization. Consequently, the resource allocation strategy using RQ differs fundamentally. While dJay typically applies uniform adjustments across users, Stimpack presents an efficiency-based prioritization scheme. It treats GPU resources as a shared budget and allocates them based on the how effectively resource usage is translated into user-perceived quality improvements. This efficiency-driven approach enables Stimpack to maintain the higher overall service quality, while still accommodating multiple users under same resource footprint.

Stability and Practicality. Finally, Stimpack highlights the importance of stability in RQ adjustments for user experience and incorporates a backoff mechanism to diminish oscillations. While dJay adjusts RQ every round based on immediate

Table 4: The comparison summary between dJay and Stimpack
<table><tr><td rowspan=1 colspan=1>Feature / Aspect</td><td rowspan=1 colspan=1>dJay</td><td rowspan=1 colspan=1>Stimpack</td></tr><tr><td rowspan=1 colspan=1>Optimization Goal</td><td rowspan=1 colspan=1>Server-centric resource savingfor playable FPS</td><td rowspan=1 colspan=1>Maintaining user-perceivedquality with playable FPS</td></tr><tr><td rowspan=1 colspan=1>Network Awareness</td><td rowspan=1 colspan=1>Network-blind(Ignores compression loss)</td><td rowspan=1 colspan=1>Compression-aware(Considers user-side quality)</td></tr><tr><td rowspan=1 colspan=1>Resource Allocation</td><td rowspan=1 colspan=1>FPS-driven adjustment(Uniform across users)</td><td rowspan=1 colspan=1>Efficiency-based prioritization</td></tr><tr><td rowspan=1 colspan=1>Stability Mechanism</td><td rowspan=1 colspan=1>Immediate adjustment(Prone to oscillation)</td><td rowspan=1 colspan=1>Backoff to mitigate oscillation</td></tr></table>

FPS feedback, Stimpack’s stabilization mechanism prevents rapid FPS fluctuations that can be more detrimental to user experience than static low quality, which is also supported by our user study (§6.3.3). This holistic approach makes Stimpack not just a resource optimizer, but a comprehensive QoE management system for cloud gaming.