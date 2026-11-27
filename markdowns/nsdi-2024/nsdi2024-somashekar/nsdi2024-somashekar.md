# OPPerTune: Post-Deployment Configuration Tuning of Services Made Easy

Gagan Somashekar, Stony Brook University; Karan Tandon and Anush Kini, Microsoft Research; Chieh-Chun Chang and Petr Husak, Microsoft; Ranjita Bhagwan, Google; Mayukh Das, Microsoft365 Research; Anshul Gandhi, Stony Brook University; Nagarajan Natarajan, Microsoft Research

https://www.usenix.org/conference/nsdi24/presentation/somashekar

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA

978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# OPPerTune: Post-Deployment Configuration Tuning of Services Made Easy

Gagan Somashekar<sup>\*</sup> <sup>1</sup> Karan Tandon<sup>\*</sup> <sup>2</sup> Anush Kini<sup>2</sup> Chieh-Chun Chang<sup>4</sup> Petr Husak<sup>4</sup> Ranjita Bhagwan<sup>+</sup> <sup>5</sup> Mayukh Das<sup>3</sup> Anshul Gandhi<sup>1</sup> Nagarajan Natarajan<sup>2</sup>

<sup>1</sup>Stony Brook University <sup>2</sup>Microsoft Research <sup>3</sup>Microsoft365 Research <sup>4</sup>Microsoft <sup>5</sup>Google

## Abstract

Real-world application deployments have hundreds of interdependent configuration parameters, many of which significantly influence performance and efficiency. With today’s complex and dynamic services, operators need to continuously monitor and set the right configuration values (configuration tuning) well after a service is widely deployed. This is challenging since experimenting with different configurations post-deployment may reduce application performance or cause disruptions. While state-of-the-art ML approaches do help to automate configuration tuning, they do not fully address the multiple challenges in end-to-end configuration tuning of deployed applications.

This paper presents OPPerTune, a service that enables configuration tuning of applications in deployment at Microsoft. OPPerTune reduces application interruptions while maximizing the performance of deployed applications as and when the workload or the underlying infrastructure changes. It automates three essential processes that facilitate post-deployment configuration tuning: (a) determining which configurations to tune, (b) automatically managing the scope at which to tune the configurations, and (c) using a novel reinforcement learning algorithm to simultaneously and quickly tune numerical and categorical configurations, thereby keeping the overhead of configuration tuning low. We deploy OPPerTune on two enterprise applications in Microsoft Azure’s clusters. Our experiments show that OPPerTune reduces the end-toend P95 latency of microservice applications by more than 50% over expert configuration choices made ahead of deployment. The code and datasets used are made available at https://aka.ms/OPPerTune.

## 1 Introduction

The performance and efficiency of large services and application deployments depend heavily on how they are configured. Configurations can be system-level, such as the read\_ahead\_- kb parameter, which decides how much extra data to read from disk during I/O in Linux, and resources.limits.cpu that limits the amount of CPU a Kubernetes container uses. They can also be application-level, such as maxmemory, the memory usage limit at which Redis starts evicting keys. Any large application deployment invariably includes hundreds, if not thousands, of such configuration parameters at multiple layers and components [25, 35, 48, 50, 66, 75] .

Today, application operators determine the configuration values using domain-knowledge and canary testing on relatively small deployments before widely deploying the application. However, application behavior can change considerably with time and therefore the configuration values set before deployment may not work well in the longer term; e.g., developers continuously add features, the user population and their usage behavior varies [47], the underlying hardware hosting the applications also can also change [67, 75]. Consequently, to squeeze the most performance—say throughput or latency— or to make it run efficiently on as small a set of resources as possible without compromising performance, operators need to constantly monitor and modify these configuration parameters well after they have deployed the application.

Manually exploring and changing the configurations at regular time intervals can be tedious and risky, given that the number of parameters is large and, more often than not, the values of parameters can depend on each other and the deployment environment. Several recent efforts have proposed using machine learning (ML) based techniques [15, 25, 27, 40, 44, 46, 48, 61, 68, 69] to automate the process of configuration tuning. These efforts use online learning or reinforcement learning (RL) to set the configurations, observe the application state to determine how well it is doing, and then iteratively refine the configuration based on the observed states. This approach does reduce the burden on the operator, and yet, the problem is far from solved. The algorithm is only one necessary component of post-deployment configuration tuning. Through our experience deploying popular techniques (e.g., Bayesian Optimization (BO)) and stateof-the-art frameworks (e.g., SelfTune [40], Kubernetes Autoscaler [3]) for parameter tuning in application deployments at Microsoft, we have observed that there are significant gaps to be bridged in the end-to-end process ofconfiguration tuning. Some of these gaps, discussed below, may have been overlooked by prior research, as they are more pronounced in actual production deployments.

First, since services can easily have hundreds of config uration parameters, it would be prohibitively expensive to automatically tune all of them simultaneously. Thus, an automated approach should determine which components or layers of the service to tune, and for each component or layer, which configuration parameters it should tune.

Second, when a service is running, all configuration parameters are not equally easy to tune. For instance, changing worker\_process of Nginx (this sets the number of Nginx worker processes) requires only a service reload after chang ing a configuration file [2] with no downtime, but changing wiredTigerCollectionBlockCompressor in MongoDB requires a pod restart which leads to a downtime of close to 8 seconds when deployed with the recreate strategy on Kubernetes [6]. Changing isolcpus, the parameter that isolates CPUs from the kernel scheduler in Linux, will require an entire system reboot [63]. Previously proposed algorithms do not consider this varying difficulty of tuning different types of parameters. Importantly, to reduce potential disruptions for deployed services, the tuning approach should use a very small number of iterations to converge on the right values.

Third, the tuning system needs to determine the right granularity for each tuning instance. It could tune a single set of configuration values for the entire service, or it could tune different values for each geography, or perhaps for every machine type. We refer to this as determining the right tuning scope. Currently, the operator has to scope the tuning instances manually irrespective of the tuning algorithm used.

Finally, standard algorithms for tuning work only on numerical [30, 40] or only on categorical [19, 20, 38, 65] parameters; real-world services will almost always have a combination of categorical and numerical parameters. For instance, Redis’s maxmemory and maxmemory-policy (sets the eviction policy) are related parameters that are of type numeric and categorical, respectively. The key difference between handling numerical and categorical parameters is the notion of continuity. Categorical parameters lack continuity so the performance can change drastically every time the value of the parameter is changed. There is no easy way to encode/decode categoricals as numerals as the usual approaches like 1-hot encoding [34] would increase the search space substantially. Popular techniques like BO [16,17] do handle such hybrid parameter spaces, but they are not meant for scenarios where the environment of the service changes continually. Deep neural models for configuration tuning [45, 57], on the other hand, are usually trained offline rather than in deployment.

We have designed, developed, and deployed OPPerTune (Online Post-deployment Performance Tuner), a configuration tuning service that addresses all the above challenges. Given a superset of configuration parameters<sup>1</sup> that can be potentially tuned, OPPerTune can automatically create, manage, and scope tuning instances for application operators of large-scale services. The key contributions we make are: 1. OPPerTune introduces a novel tuning algorithm, as part of its backend, that can tune categorical and numerical parameters simultaneously within the same instance.

2. OPPerTune uses a novel decision-tree based algorithm to automatically determine the right scope of tuning instances, taking into account the varying application context in production environments, such as workload types and volumes.

3. We have built and deployed OPPerTune as a cloud service at Microsoft. First-party applications that are already in production can be on-boarded to our service with minimal engineering overhead.

We have evaluated OPPerTune on two applications: (i) the social networking application from the DeathStarBench benchmark suite driven by workload traces collected from a large-scale service that is part of Microsoft Teams application, and (ii) a large-scale ML experimentation pipeline that uses Azure ML for model development and Apache Spark for data processing. Our evaluation and comparison with closely related works [17,40,45,58,65] show that by using OPPerTune to tune configuration parameters: (i) the tail latency of the application consisting of tens of microservices reduces by more than 50% while tuning in deployment, even under significant workload variations, compared to carefully-chosen pre-deployment configurations; (ii) service disruptions that may occur due to configuration tuning are reduced by nearly 30%; and (iii) workload completion times drop by 10%–50% on two Azure ML clusters, over two weeks of deployment;

## 2 OPPerTune Overview

The goal of OPPerTune is to continuously tune the configuration parameters of an application such that, over time, a given reward metric (e.g., daily P95 latency) is maximized, and the application sustains good performance through long-term and short-term hardware changes and workload fluctuations. Throughout, we use the term ‘application’ to refer to the system/service/application being tuned to avoid confusion with the OPPerTune service itself. OPPerTune works under the least knowledge of the application being tuned, i.e., black-box access. In particular, it does not have access to the code-base of the application, does not require any form of instrumentation or any knowledge of how its performance metrics are computed. OPPerTune relies only on the reward as feedback from the application (after a certain amount of time) for a set of configuration values it sets for the application. It uses this feedback to tune the configurations iteratively. OPPerTune’s back-end supports algorithms that can function with or without context (e.g., workload characteristic, resource utilization, etc.). If context is available, the operators can use all of the algorithms in the back-end, but this is not necessary.

Consider the following example. A web application uses two containers on a single machine: one to host a front-end webserver, and the other to run a back-end database. While serving user requests, the application can enlist OPPerTune to learn how to distribute the machine’s memory and compute between the webserver and the database so as to minimize P95 request latency. OPPerTune consumes feedback (or reward) from the application in the form of observed hourly P95 latency, and uses multiple hours’ feedback to converge on the right memory and compute distribution between the two containers. Request characteristics can vary with time; thus, OPPerTune may need to change the distribution of memory and compute frequently, and converge quickly to stable configuration values while continuing to minimize P95 latency.

![](images/9e4b7be4676f18c5abaa15fed6b64887baa61ae824f9232cc3926457678a38d2.jpg)  
Figure 1: OPPerTune service architecture. Applications create tuning instances on the server to tune various configuration parameters. Autoscoper helps automatically create, manage, and scope tuning instances based on the application’s dynamic context. Selector helps pick the most promising configuration parameters to tune.

OPPerTune architecture: Figure 1 presents the high-level architecture of the OPPerTune service. The basic unit of the service is a tuning instance that consists of (a) configuration parameters, their data types, enumerations of possible values/ranges for categorical/numerical configurations; and (b) a tuning algorithm for updating the instance. Applications can create one or more tuning instances to tune configura tion parameters across various layers of the application stack, based on its requirements (as shown for ‘App 2’ in the figure). Alternatively, OPPerTune provides an automatic scoping component (autoscoper) to help applications create, manage, and scope the tuning instances in deployment based on dynamic context information they provide (as shown for ‘App 1’). OPPerTune can also aid applications to pre-determine (using an offline step) which configuration parameters to tune in deployment via the selector module.

Creating, fetching, and updating tuning instances: An application intending to use OPPerTune makes an API call to create a tuning instance along with a list of parameters and their meta-data (e.g., range of parameters). This step can be automated, as in prior works [62, 72], or can involve the developer to convey a super set of parameters along with their meta-data. The operators can use their domain-knowledge to select a subset of parameters to pass to OPPerTune, but this is optional. The parameter list can be arbitrarily large, and OPPerTune’s selector module will pick the performance-critical parameters as discussed later in this section. OPPerTune persists tuning instances on a database for the application to access at any point in time, possibly from multiple machines. For each tunable configuration parameter, the operator can optionally supply the cost (e.g., is a system restart required) associated with changing it. When such cost information is available, OPPerTune uses it to decide how often to tune the configuration parameters. OPPerTune implements the standard fetch and update client-API paradigm of existing work [14,40] for online tuning. The application invokes (a) Predict to fetch the recommended configuration values from a tuning instance, and (b) SetReward, at some point in time after (one or more) Predict calls, with a reward value. The SetReward call updates the associated tuning instance, as per the tuning algorithm it uses. Any delay in sending back the rewards will only delay the model update/convergence but not affect the application performance.

OPPerTune supports parallel exploration when enough servers/resources are available to deploy multiple instances of the same application. If the servers in the cluster are identical, a single OPPerTune instance can be employed to which all servers issue Predict and SetReward calls. OPPerTune would use all deployments to explore and converge towards a single optimal configuration for the application. For heterogeneous servers, AutoScope (Section 4) can enlist contextual attributes (e.g. region, hardware type) to cluster the servers, and tune parameters for different deployments.

Autoscoper: Applications may have different performance characteristics on machines with different CPUs or memory sizes, and hence may consider using a different configuration tuning instance for each machine type. Similarly, applications could behave differently for light versus heavy workloads, and for different API call types. For instance, if the application runs independently on the cluster machines with varying hard ware and workloads, then it could create one tuning instance per machine (as is done in [40] for tuning configuration parameters of a workload scheduler). Thus, tuning instances for the application could be “scoped” along (at least) three dimensions: infrastructure (e.g., machine type), functionality (e.g., API call), and workload (e.g., requests per second). Currently, determining the “right” scope for tuning instances is usually done, if at all, by domain experts [40], and periodically revisited. As an alternative, in Section 4, we present AutoScope, an automatic, efficient, and interpretable way of scoping tuning instances. A Predict call to an AutoScope instance returns configuration values corresponding to the context presented.

Configuration selector: For applications that have several hundreds or thousands of configuration parameters to tune across various layers of the application stack, OPPerTune employs a selector module to pick the most promising configuration parameters to tune. The selector module uses a simple and effective microbenchmarking strategy to identify such configurations, as discussed in Section 5. The module provides a list of parameters, ordered in decreasing order of their importance, along with a score that quantifies the importance.

The operator can then choose the top-n parameters from this list, based on their importance score.

Rounds and Sample complexity: Online tuning algorithms, implemented in OPPerTune’s back-end, iteratively tune the configuration parameters. Each iteration is called a round. At each round, the tuning algorithm (i) determines the next set of parameter values for the application, (ii) observes a reward computed by the application over a predetermined period (1 hour, 24 hours, etc.), and (iii) updates its “policy” (which prescribes how to choose parameters) based on the reward. Changes made by the algorithm to configuration val ues can cause disruptions, e.g., may necessitate application restarts or even cause downtime. Thus, a desired property of a tuning service is that it require only a few rounds to learn suitable configuration values. This quantity, proportional to the number of rewards measured, is called sample complexity. OPPerTune achieves low sample complexity for tuning in real deployments, as we demonstrate in Section 7, using multi ple techniques including a novel tuning algorithm (Section 3), automatic scoping, and microbenchmarking.

## 3 Configuration Tuning in Hybrid Spaces

In this section, we present a novel algorithm for the postdeployment configuration tuning problem (Section 2) on a hybrid space wherein the configuration parameters are a mix of numerical and categorical ones. We consider the basic setting when OPPerTune has no additional knowledge (“context”) about the system being tuned; the setting where some context may be available is considered in the next section.

## 3.1 Problem Definition and Terminology

We pose the problem of configuration tuning for an application post deployment as that of online learning with bandit feedback. That is, we want to tune iteratively, only interfacing with the application for setting new parameter values $( \mathrm { e . g . }$ , # CPU cores or memory size for containers), and for obtaining feedback in response to the set parameter values, as an observed reward value that is to be optimized (e.g., latency or throughput of the application).

A key aspect of bandit formulation is the explore-exploit tradeoff. We want to exploit the “best” parameters as per policy learned so far to ensure that the application is functioning well without disruption; at the same time, we want to explore potential parameter choices that might yield better rewards. This tradeoff is especially important in practical scenarios where the reward function itself changes with time—the same parameter choices could have different effects on the service at different time points. For instance, diurnal workload fluctuations can induce very different reward values for the same setting of memory requirements for a container, depending on how and when the reward is computed, e.g., hourly P95 latency can vary significantly between peak and off-peak hours.

Bandit learning techniques that can handle time-varying rewards, therefore, are more appropriate to our problem than popular alternatives such Bayesian Optimization (BO) [16, 17], heuristic search and global optimization [52], and genetic algorithms [32]. For instance, BO needs to evaluate the same reward function at multiple parameter values by design. This is infeasible for post-deployment tuning because we cannot evaluate a deployed application multiple times. Most systems research that leverage BO typically use it in offline scenarios (i.e., pre-deployment tuning in controlled settings) [17, 22], in contrast to our post-deployment tuning scenario.

## 3.2 Hybrid Configuration Space

In practical scenarios, the space of configuration parameters can be complex: (i) it can be very large; if there are n parameters to tune, with, say, s possible values each, we have $s ^ { n }$ choices, and (ii) they may be discrete (e.g., number of CPU cores), real-valued (e.g., CPU utilization threshold), or categorical (e.g., cache eviction policy). Some state-of-theart techniques for bandit learning/RL work for categorical spaces [19, 20, 38, 65] or numerical spaces [30, 40], but not both. Others have high sample complexity for tuning in deployment [42, 57]. To address this gap, we design a novel learning algorithm to handle hybrid configurations efficiently.

Formally, the “hybrid configuration space” comprises: (a) categorical space C over k categorical parameters, and (b) numerical space W over m numerical parameters which is a bounded subspace of $\mathbb { R } ^ { m }$ . In our formulation, we treat discrete parameters as numerical rather than categorical to exploit the fact that they are ordered spaces.

## 3.3 Proposed Algorithm: HybridBandits

Our configuration tuning HybridBandits algorithm is presented in Algorithm 1. It leverages two simple but key ideas. At each round, (1) it maintains different types of policies for sampling categorical and numerical actions; in particular: (i) ε-greedy policy for the categorical configuration space, standard in multi-arm bandit algorithms, where with probability ε a random arm is explored, and with probability 1 − ε, highreward arms are exploited; and (ii) a “perturbation” policy for numerical configurations, where the algorithm samples numerical configurations from an ε-radius ball centered around the “current best” configuration vector, and (2) it uses a single reward that the system provides as feedback to update both the policies simultaneously. In particular, it applies sampleefficient gradient-descent update [30, 40] for the numerical parameters, and the exponential weights update [41, Chap. 11] for the categorical parameters.

Algorithm description: Algorithm 1 maintains a multinomial distribution $\mathbf { p } ^ { \left( t \right) }$ over categorical actions C, i.e., there is a probability associated with each possible k-tuple of categorical parameter choices at every round t. For the numerical actions, it maintains a vector $\mathbf { w } ^ { ( t ) } \in \mathbb { R } ^ { m }$

Initialization: The weights for the numerical parameters w are initialized to default choices that the application provides. The multinomial p is initialized to the uniform distribution, i.e., $p _ { i } = { \frac { 1 } { | c | } }$ for $i \in { \mathcal { C } } .$ At each round, the algorithm performs: Sampling actions (Steps 5-6): For the categorical actions, following the standard exponential weights algorithm (EXP3, [41, Chap. 11]), it samples a k-tuple from the distribution p (exploit) with probability $1 - \varepsilon ,$ and from the uniform distribution (explore) with probability ε. For the numerical actions, it samples a m-dimensional vector from a ball centered at the current w, with radius ε.

Algorithm 1 HybridBandits: Post-Deployment Configuration Tuning for Hybrid Spaces   
1: Input: exploration parameter ε ∈ $( 0 , 1 )$ , learning rate $\begin{array} { r } { \boldsymbol { \eta } > 0 , } \end{array}$ space C of k categorical parameters, space W of m numerical parameters.   
2: Initialize: categorical space weights $p _ { i } ^ { ( 0 ) } = 1 / | \mathcal { C } | ,$ , for $1 \leq i \leq \left| \mathscr { C } \right| / /$ uniform distribution, and numerical parameters $\mathbf { w } ^ { ( 0 ) }$ ∈ W // default   
3: for $t = 0 , 1 , 2 , \ldots$ do   
4: Let ${ \widetilde { p } } _ { i } : = { \big ( } 1 - \varepsilon { \big ) } p _ { i } ^ { ( t ) } + \pounds { \frac { 1 } { | { \mathcal { C } } | } } \ / { / }$ / Define explore-exploit multinomial distribution over the categorical space   
$\textcircled{1}$ Sample categorical and numerical actions to deploy   
5: Sample $c \sim \widetilde { \mathbf { p } }$ from the multinomial and let $\mathbf { a } _ { c } ^ { ( t ) }$ be the corresponding k-tuple of categorical parameters   
6: Sample numerical parameters from a ball centered at $\mathbf { w } ^ { ( t ) }$ , radius ε; i.e., $\widetilde { \mathbf { w } } ^ { ( t ) } : = \mathbf { w } ^ { ( t ) }$ + εu, where $\mathbf { u } \in \mathbb { R } ^ { m }$ is sampled from $\mathbf { { \left\{ u : \left\| u \right\| \right\} _ { 2 } = 1 } }$   
// Identical to Bluefin [40]   
2 Deploy the actions and measure reward   
7: Deploy numerical $\mathbf { a } _ { r } ^ { ( t ) } : = \Pi _ { \mathcal { W } } ( \widetilde { \mathbf { w } } ^ { ( t ) } )$ // appropriately scaled and categorical actions $\mathbf { a } _ { c } ^ { ( t ) }$ in the application   
8: Receive reward $r ^ { ( t ) } : = r _ { t } \big ( \mathbf { a } _ { c } ^ { ( t ) } , \mathbf { a } _ { r } ^ { ( t ) } \big )$ ∈ R // black-box access to a metric, e.g., hourly P95 latency, computed by the application   
$\textcircled{3}$ Perform updates based on the reward received   
9: Update numerical parameters center: $\begin{array} { r } { \mathbf { w } ^ { ( t + 1 ) }  \mathbf { w } ^ { ( t ) } + \frac { 1 } { \varepsilon } \cdot \boldsymbol { \eta } \cdot \boldsymbol { r } ^ { ( t ) } . } \end{array}$ u, where u is the sample obtained in Step 6.   
10: Define scaled reward: $\widetilde { r } ^ { ( t ) } = r ^ { ( t ) } / \widetilde { p _ { c } }$ , where c is the sample obtained in Step 5   
11: Update categorical distribution: $p _ { c } ^ { ( t + 1 ) } \gets p _ { c } ^ { ( t ) } e ^ { \eta \widetilde { r } ^ { ( t ) } }$ , and for i ≠ c, $p _ { i } ^ { ( t + 1 ) }  p _ { i } ^ { ( t ) }$ ; Renormalize $\mathbf { p } ^ { ( t + 1 ) }$ to sum to 1

Deploy actions and receive reward (Steps 7-8): The sampled numerical (scaled appropriately) and categorical configurations are then deployed in the application, and (after a certain amount of time) the algorithm receives a reward value from the application (implementation details in Section 7).

Update policies (Steps 9-11): For the numerical parameter weights, the algorithm follows the gradient estimation scheme studied in the optimization literature [30], as well as applied in the context of online system parameter tuning [40]. For the categorical parameters, it: (a) computes an unbiased estimate of the reward for the sampled choices, and (b) scales the probability of the sampled choices using a factor that is exponential in the reward estimate.

The algorithm has hyperparameters ε and η, and we set these to default values in all of our experiments (following SelfTune [40]). In practice, $\mathcal { C }$ can be very large; the microbenchmarking strategy (Section 5) can be used to restrict C to the most impactful categorical parameters, and to ensure that the algorithm has low sample complexity. We conjecture that Algorithm HybridBandits has convergence guarantees for certain classes of reward functions (for instance, if the reward functions $r _ { t }$ are convex, for any fixed combination of the categorical parameters in C). Empirically (in Section 7, and in our synthetic problem setup in Appendix B), we find that the algorithm convergences well in practice; obtaining a formal proof of convergence is an exciting open problem. We also note that when the configuration space contains only numerical parameters, HybridBandits is the same as SelfTune’s Bluefin algorithm.

## 4 Automatic Scoping of Tuning Instances

Consider an operator who wants to tune the parameters of a distributed application that is I/O-bound. There are two extreme options available to the operator in terms of how they can set up tuning instances on the OPPerTune server (Figure 1): (1) set up one “global” instance to tune all the application parameters across all machines/workloads, that, say, uses HybridBandits presented in Section 3 for tuning; or (2) set up multiple “local” instances based on the domain expertise that the workloads are I/O-bound; e.g., one instance per disk type or one instance per spindle speed, where each instance independently tunes parameters using HybridBandits. The latter option is more appealing as the application performance, and therefore the optimal parameter choices will likely vary with the disk type the workloads are accessing.

In this section, we consider the setting when OPPerTune is provided some context of the application (i.e., disk type and spindle speed in the above example) being tuned at every round. OPPerTune can exploit the observed context to simultaneously do scoping and configuration tuning.

## 4.1 Joint Scoping and Configuration Tuning

To perform joint scoping and configuration tuning, at each round, along with the reward, the application must provide additional context information such as machine type, disk type, spindle speed, workload volume, etc. Using this additional context, OPPerTune determines a lightweight and interpretable scoping policy that the operators can understand. For instance, given job type jobtype and requests per second (rps) as context, and numcores and mem as the configuration values to tune, it learns rules of the form if (jobtype == ‘cpu\_bound’) and $( \tt r p s > 1 0 0 0 )$ then numcores=16, mem=2G else numcores=4, mem=2G.

![](images/6b7c410cd1f619be4e80509c8cd045278ef63cc830ea5277e8c0ba27cc4c7765.jpg)  
Figure 2: AutoScope: Iteratively learning to scope tuning instances via decision trees. At each round, the observed context (rps, cluster, job) is used to update the tree model and the leaf instance (numcores, mem configurations) it lands in.

These kinds of scoping rules can be captured by decision tree models illustrated in Figure 2(d). Each root-to-leaf path in the tree constitutes a scope, and each leaf maintains a tuning instance for the scope. In the Figure, ‘Scope 7’ is interpreted as application running in Cluster A, when its workload volume $( R P S ) > I O O O ,$ , involving jobs of type $1 o r 2 .$ . Its leaf node maintains a tuning instance, i.e., values for the two parameters numcores and mem. These values will be returned for Predict requests satisfying this scope, and will be updated when a reward arrives for these requests from the application.

## 4.2 Proposed Algorithm: AutoScope

Learning decision trees in the bandit setting is a challenging problem, and popular tree learning algorithms do not apply (see Section 8). We extend a state-of-the-art technique proposed in [39] (for trees with only one parameter in leaf nodes) to our general setting where each leaf node is a tuning instance with several (hybrid) parameters.

We start by giving the key intuitions, before giving a detailed technical description of the tree learning algorithm.

Algorithm outline: AutoScope maintains a binary decision tree $f _ { T }$ of max specified height h (h = 3 suffices for scenarios evaluated in Section 7), as illustrated in Figure 2. At first, the tree $f _ { T } ^ { ( 0 ) }$ effectively behaves like a single tuning instance, initialized identical to Algorithm 1, i.e., all the leaf instances $I _ { k } ^ { 0 }$ in Figure 2 (a), for $0 \leq k \leq 7$ , are initialized identically. At round t, the algorithm observes a context vector, denoted as $\mathbf { c } _ { t }$ . When the current tree model $f _ { T } ^ { ( t ) } ( \mathbf { c } _ { t } )$ is applied to $\mathbf { c } _ { t } ,$ it will land in a unique leaf node containing a tuning instance. That ${ \mathrm { i s } } ,$ the context vector is first applied to a linear model in the root node (whose weights are initialized to default value in the beginning). Depending on the sign of the resulting value, c<sub>t</sub> traverses left or right, and continues in this fashion making branching decisions at every intermediate node until it reaches a leaf. The root-to-leaf path $\mathbf { c } _ { t }$ traverses is its “current scope”, and AutoScope will invoke the lea $\mathrm { f } ^ { \ } \mathrm { { s } }$ tuning instance. Figure 2 (b) shows the attributes $( R P S > 5 0 0 , c l u s t e r = A , J o b = 3 )$ getting resolved to the scope $6 ( I _ { 6 } ^ { 1 } )$ in the first round.

This amounts to doing one round of Algorithm 1 on the leaf’s tuning instance, thereupon updating it. Now the technical challenge is updating the tree model $f _ { T } ^ { ( t ) }$ parameters (i.e., the internal node weights for making branching or scoping decisions), besides the configuration parameter values in each of the leaf nodes. We describe the algorithm in detail next.

Algorithm description: We present the procedure for jointly learning the scoping and the tuning instances, i.e., parameters corresponding to each scope, formally in Algorithm 2 in Appendix ${ \mathrm { A } } .$ The algorithm maintains a decision tree model denoted $f _ { T } ;$ each internal node j in the tree has a linear model $\mathbf { z } _ { j } \in \mathbb { R } ^ { d }$ (where d is the number of context variables) that makes routing decisions of the form $\langle \mathbf { c } ^ { ( t ) } , \mathbf { z } _ { j } \rangle > 0$ Each root-to-leaf path in the tree corresponds to a scope. Each scope ends at a leaf node ℓ which holds a tuning instance, i.e., $\mathbf { p } _ { \ell } \in [ 0 , 1 ] ^ { | \mathcal { C } | }$ (for categorical actions) and $\mathbf { w } _ { \ell } \in \mathbb { R } ^ { m }$ (for numerical actions). We work with binary trees of height h with $2 ^ { h }$ scopes (and tuning instances).

Learning a tree policy entails learning the internal node parameters $\mathbf { z } _ { j } .$ , for $0 \leq j \leq 2 ^ { h } - 2$ and the leaf instances $\mathbf { p } _ { \ell } , \mathbf { w } _ { \ell }$ for $0 \leq \ell \leq 2 ^ { h } - 1$ . Widely-used tree learning algorithms like CART [23], C4.5 [56], and their variants do not apply to the bandit feedback setting because they need access to labeled training data (which in our scenario means optimal parameters for different context vectors, which is difficult to obtain in practice). There has been recent work on learning trees using bandit feedback [28, 29], but they work only for categorical spaces. The closest to our setting is the technique proposed in [39], but it handles only a single parameter (either numerical or categorical) in the leaf nodes. We extend their technique to handle multi-dimensional, hybrid tuning instances in the leaf nodes.

Algorithm 2 follows the structure of Algorithm 1 closely. Each leaf node is initialized (Step 2) identical to Algorithm 1, Step 2. The first key difference is that, at each round t, the observed context c<sub>t</sub> determines which tuning instance, i.e., leaf node is selected (Steps 4–5). Once the leaf node is selected, in Step 6, we use the corresponding tuning instance to obtain the configuration and deploy the system with this configuration (Step 7) to observe the reward just as in Algorithm 1. The second key difference is how the tree is updated (Steps 8–9), as discussed below.

The main challenge in learning decision trees in general, not just in the bandit setting, is that the tree function $f _ { T }$ ∶ $\mathbf { c } _ { t } \mapsto$ leaf ℓ is highly discontinuous and non-differentiable. If we can approximate $f _ { T }$ with a differentiable function, then we will be able to jointly learn $f _ { T }$ model as well as the leaf node parameters using online gradient descent techniques in a sample-efficient manner. We leverage the relaxation in [39] that, in particular, replaces discontinuous branching decisions (“go left or right”) at the internal nodes with differentiable sigmoid functions (“go left with probability 0.9 and right with probability 0.1”).

Using chain rule of differentiation, we can show that the gradient of the reward function $r _ { t }$ with respect to the tree model parameters (both internal node and leaf) can be written as a tensor product of the gradient of $r _ { T }$ with respect to the leaf node parameters and the gradient of $f _ { T }$ with respect to the tree model parameters.

Scalability: AutoScope scales well with arbitrary state spaces. Its model size scales linearly in the size of context vector c and the tree’s height is typically very small. Though there are far too many ways of jointly slicing the context dimensions, AutoScope tries to automatically find scopes that are most beneficial in improving the reward metric without other hints.

## 5 Configuration Selection

For applications that have several hundreds or thousands of configuration parameters to tune across various layers of the application stack, OPPerTune employs a configuration selector module (Figure 1) that leverages a simple and effective microbenchmarking strategy to identify the most promising configuration parameters. while the techniques outlined here are heuristic, they are inspired by optimization theory [51,53].

The role of the selector module is two-fold: (a) it prunes the size of the configuration space, which in turn helps reduce the algorithm’s sample complexity; and (b) it helps minimize the number of disruptions (e.g., container restarts) in the application while tuning. If (b) is the only goal, selecting just the configuration parameters that do not require restarts, may suffice. However, that might compromise on application performance by ignoring configurations that could significantly impact the performance (as illustrated in Section 7.3).

OPPerTune uses a microbenchmarking strategy to assess the effect of changing each configuration parameter on the application’s performance (i.e., the reward value), while keeping the others fixed. Let us consider numerical configurations for the moment. The strategy is inspired by how coordinate descent algorithms [51], which are rigorously studied in the optimization community, work. These algorithms pick one coordinate (i.e., configuration parameter) at a time and compute the gradient of the reward function with respect to only that parameter. They iteratively pick coordinates (cyclically or randomly) to optimize the reward function.

We do not know of any variants of these algorithms that provably work in our online bandit setting. But, we find that the basic idea is empirically effective for the goal of selecting candidate parameters to tune. We use the same gradient esti mation technique employed in Step 9 of Algorithm 1 for each configuration parameter while holding all other parameters fixed (to the default choices, for example). OPPerTune accomplishes this by simply creating microbenchmarking instances, each with just one configuration parameter, and performing one round of the HybridBandits algorithm. The magnitude of the (scalar) gradients computed at the instances tells us the impact of each configuration parameter. In practice, this idea can also be extended to categorical spaces—perform one round of the algorithm on each categorical parameter, and compute the magnitude of change in reward for a randomly chosen value vs. the default value for the parameter.

The configuration selector module then picks top-n parameters, sorted by decreasing magnitudes of these “gradients” where n is customizable by the application. This greedy selection strategy, i.e., picking the coordinate (or parameter) yielding maximum absolute gradient, has been shown to be provably better than other heuristics for selecting coordinates, for some classes of reward functions [53].

Microbenchmarking can be done in canary/test deployments of the application. The tuning instances for the application can work with the selected configuration parameters in deployment. OPPerTune provides a flag to periodically revisit microbenchmarking and re-assess the top-n parameter selections. Operators can turn this flag on when there are long-term changes (e.g., hardware, new workloads).

## 6 OPPerTune Implementation

OPPerTune’s implementation has three major components: the server, client, and the algorithm backend. We have imple mented the server in Go using Fiber [10], and the client in Python (for ease of integration with applications which are often written in Python). We have implemented our proposed algorithms in Python, and have integrated the server with existing Python implementations of other algorithms. We now describe each component in some detail.

1. OPPerTune Server: The server implements three key interfaces for the applications (clients) submitting requests via REST API calls: a) creation of tuning instances, b) fetching the values from the instances, and c) updating the instances using the the reward values sent back to the server. The server persists configuration tuning instances (consisting of the list of parameters to tune and their constraints, and the model for tuning) in a database. Persisting instances enables resuming from the saved model state at a later point of time, and freeing the memory taken up by instances that are not needed. For each fetch call from the client, the server responds with the configuration values along with a requestId. The client is expected to pass the reward value along with the associated requestId, for the server to be able to correctly issue an update to the corresponding tuning instance. System changes that are bursty and short-lived can potentially impact the observed reward. OPPerTune mitigates this by eliciting an optional reward measurement period from developers that sustains such spikes (e.g., aggregation of the metric over a time period). Furthermore, our bandit algorithms (Section 3 and 4) accommodate such adversarial changes. We host the server on Microsoft Azure that provides persistent storage, high availability, and wide accessibility.

2. OPPerTune Client: The client is a library which implements easy-to-use REST API calls; these calls provide abstraction over raw HTTP requests, and applications use them to create, fetch (i.e., Predict), or update (i.e., SetReward) instances at the OPPerTune server. The library also manages mapping client requests to API endpoints, payload preparation, and error-checking. We provide an installable package of OPPerTune client for applications to use.

3. Service Backend/Tuning Algorithms: The backend consists of implementations of various tuning algorithms, and autoscoper and configuration selector components. Any tuning algorithm is expected to implement Predict and SetReward interfaces. We have implemented (i) the proposed algorithms HybridBandits and AutoScope; (ii) state-of-the-art online parameter tuning algorithm Bluefin [30, 40] and deep reinforcement learning (RL) algorithm DDPG [45, 55, 57]; and (iii) with minimal effort, we have integrated the contextual banditsbased algorithm Slates [65], and BayesianOptimization from the popular Python libraries VowpalWabbit [12] and scikitoptimize [11], respectively. The challenge in using deep RL techniques such as DDPG in deployment, typically, is their prohibitive model sizes and sample complexity. They use context differently than AutoScope to learn policies that require large complex models (the notion of scoping is implicit in DDPG). Hence, we have implemented a custom version of DDPG with light-weight models, similar to AutoScope, to be of use in post-deployment tuning.

## 7 Evaluation

To evaluate OPPerTune, we use a combination of microbenchmarking and real deployments of two applications. Our evaluation focuses on the following aspects: 1) How does application performance improve using OPPerTune?, 2) How does OPPerTune reduce the cost of tuning (e.g., system restarts)? 3) How effectively does automatic scoping accelerate the tuning process in real deployments by reducing sample complexity?, and 4) How scalable is our service implementation (OPPerTune server and backend algorithms)?

## 7.1 Evaluated Applications

To evaluate OPPerTune, we use two applications, each serving certain classes of workloads.

## 7.1.1 Social Networking Application

We use the SocialNetwork application from the DeathStarBench [31] benchmarking suite which mimics a stack consisting of a gateway server (Nginx), database engine (MongoDB), caches (Redis), and application logic. The application creates a network of users, and supports API calls to create and read messages from the users’ home pages. We use wrk2 [9] to emulate two workloads: (a) constRPS: a mix of 90% GET (read timeline) and 10% POST (create posts) requests (this mix has been used in previous work [40]), with the requests generated at a constant rate (requests-per-second), and (b) AMStraces: real access traces collected from AMS, a large-scale asynchronous media-sharing service that is part of the Microsoft Teams application, on 3 production clusters over 4 weeks from Sep 14, 2022 to Oct 10, 2022 (see Appendix C.1 for details on the traces and experiments).

<table><tr><td rowspan="2">Microservice type</td><td colspan="6">Number of parameters</td></tr><tr><td>Categorical</td><td></td><td colspan="2">Continuous</td><td colspan="2">Discrete</td></tr><tr><td></td><td>MS</td><td>RS</td><td>MS</td><td>RS</td><td>MS</td><td>RS</td></tr><tr><td>memcached</td><td>0</td><td>0</td><td>4</td><td>8</td><td>16</td><td>8</td></tr><tr><td>MongoDB</td><td>12</td><td>0</td><td>6</td><td>12</td><td>12</td><td>12</td></tr><tr><td>Nginx</td><td>0</td><td>0</td><td>0</td><td>4</td><td>8</td><td>4</td></tr><tr><td>RabbitMQ</td><td>0</td><td>0</td><td>0</td><td>2</td><td>0</td><td>2</td></tr><tr><td>Redis</td><td>4</td><td>0</td><td>0</td><td>8</td><td>16</td><td>8</td></tr><tr><td>App logic</td><td>0</td><td>0</td><td>0</td><td>24</td><td>23</td><td>24</td></tr></table>

MS=Microservices, RS=Rightsizing (Kubernetes)  
Table 1: SocialNetwork application configuration parameters (217 in total) used for Figures 4, 5, and Tables 3, 6.

For this application, the performance metric of interest is P95 latency of requests submitted. This metric is critical to consumer-facing services [26, 31]. For the constRPS workload, we measure the P95 latency for each 10-minute period, and for AMStraces, we measure it for each hour. This is fed as the reward value to the OPPerTune service.

Table 1 outlines the list of microservices that SocialNetwork uses. Here, “rightsizing” layer refers to configuration parameters in Kubernetes that are used to determine the compute and memory limits for containers running the microservices. For each of the microservices, we tune a mix of real-valued, discrete, and categorical parameters picked from prior works and product documents [1, 4, 5, 7, 8, 13, 40, 61]. We note that operators can use such prior knowledge to reduce the number of parameters. However, the design of OPPerTune does not enforce this approach and the operators can pass arbitrarily large number of parameters. OPPerTune can automatically select a subset of performance-critical parameters if needed, as discussed in Section 7.3. The optimal values of these parameters depend on the workload characteristics; e.g., to support the same P95 latency, the MongoDB microservice will require higher resource limits for a higher request volume, and a larger number of clients would require higher concurrency setting for Nginx, etc. Additionally, the cost of tuning these parameters is passed to OPPerTune so it can decide how often to tune (as noted in Section 2). For example, some of these parameters require a container restart. OPPerTune piggybacks on scheduled maintenance (once daily for AMS) to tune such parameters. We defer the evaluation of other types of tuning costs (e.g., performance degradation without impacting availability and revenue cost associated with changing resource parameters) to future research. We use the default values of all the parameters as the starting configuration for all the algorithms.

We deploy the SocialNetwork application on a cluster with 7 virtual machines (VMs) provisioned on Azure. Each VM hosts a copy of the application stack, with the component microservices running on individual containers on the same VM, managed by Kubernetes. Thus, by tuning the parameters in Table 1 appropriately, OPPerTune allocates each VM’s resources in the right proportions to the various microservices so as to minimize P95 latency.

We use separate, dedicated VMs (7 more) in the same cluster as Kubernetes master nodes, to generate the workloads. Each VM has Intel Xeon Platinum 8272CL processor (32 vCPUs), 64 GiB RAM and 250 GiB storage (large enough to support the entire application stack).

## 7.1.2 ML-Experimentation Pipeline

We deploy OPPerTune in one of Microsoft’s ML experimentation pipelines called MLExp (real name withheld) that uses Apache Spark to prepare data before training various ML models. This is an actual production deployment consisting of workloads and jobs. Each workload is an experiment, consisting of a collection of jobs arranged in a directed acyclic graph (DAG). A job loads, selects, filters, or processes data in different ways. MLExp supports 11 job types.

Table 2 shows the configuration parameters that MLExp developers manually set for each job before submitting the workload to the cluster. We use OPPerTune to tune the same set of parameters for each job, initialized to modest initialization values elicited from the developers for our and the baseline algorithms.

Developers wish to minimize average job completion time over all jobs that comprise a workload. Lower job completion times imply lower workload completion time, which further implies faster iterations of building ML models. When a workload completes, the platform provides the individual job completion times, which OPPerTune uses as the reward for updating tuning instances.

One could argue that setting the parameters in Table 2 to maximum values (such as setting spark.driver.memory to 25GB, spark.driver.cores to 4, etc.) would minimize average job completion time. However this does not work in practice because MLExp’s scheduler will enqueue this workload until all the specified resources are available, thereby increasing the completion time. Hence, OPPerTune attempts to find the right balance between increasing these values and decreasing the workload’s wait time in the MLExp scheduler’s queue.

We have integrated OPPerTune in two production compute clusters: Cluster1, with 120 nodes, 1800 cores, and 7.03 TB of memory, and Cluster2 with 100 nodes, 1500 cores and 5.86 TB of memory. Each of these clusters serves 24 workloads on average every day, submitted by the ML pipeline developers. Figure 3 shows the spread of completion times for the 11 job types in the two clusters over a period of 1 week before integrating with OPPerTune.

<table><tr><td rowspan="2">Parameter</td><td colspan="2">Range</td></tr><tr><td>Min</td><td>Max</td></tr><tr><td>spark.driver.memory</td><td>4GB</td><td>25GB</td></tr><tr><td>spark.driver.cores</td><td>1</td><td>4</td></tr><tr><td>spark.executor.memory</td><td>4GB</td><td>24GB</td></tr><tr><td>spark.executor.cores</td><td>1</td><td>4</td></tr><tr><td>spark.executor.instances</td><td>24</td><td>384</td></tr><tr><td>spark.default.parallelism</td><td>100</td><td>10000</td></tr><tr><td>spark.sql.shuffle_partitions</td><td>100</td><td>10000</td></tr></table>

Table 2: Job configuration parameters used for Tables 4, 5.

![](images/f6721067bc1baa06ac6e219a3c681dbdbff3af603d9971f02ae2d93c1c0afed1.jpg)  
Figure 3: Apache Spark job completion times sorted by the P95 percentile in the third week of November 2022 in two production clusters of MLExp application.

## 7.2 Improving Application Performance

A) Effectiveness of HybridBandits: We first look at how effective the proposed algorithm HybridBandits is for performance tuning of applications in deployment, and how it fares relative to various state-of-the-art tuning techniques that we implement as part of OPPerTune backend (as discussed in Section 6). For this evaluation, we use the SocialNetwork application, as it has a mix of real-valued, discrete, and categorical parameters (Table 1). For each rps (constRPS workload), we run each tuning algorithm for a maximum of 50 rounds. The results are presented in Figure 4. We report the mean and standard deviation of P95 latencies, for the converged configuration values, over 5 trials (10-minute windows each).

“Predeployment” in Figure 4 refers to the baseline performance against manually chosen configurations that optimized the performance for a 3500 rps workload (which is close to the peak capacity supported by our cluster), and keeping them fixed for the rest of the rps. “Kubernetes Autoscaler” refers to the Vertical Pod Autoscaler (VPA) [3] for determining the rightsizing parameters. VPA performs poorly in general, as rightsizing decisions are solely based on container utilization, and not P95 latency of the application. We also baseline against several existing approaches, i.e. Bayesian Optimization (BO)<sup>2</sup>, state-of-the-art RL techniques Slates and DDPG (we set episode length to 1 for the constRPS experiments, so DDPG is effectively standard contextual bandits [74]), and SelfTune’s Bluefin with HybridBandits.

![](images/f4bc5a6273989f8a6f695f20ecb8897251be3187bf9cb26032fb962b88a766d7.jpg)  
Figure 4: Comparison of various techniques for postdeployment configuration tuning of the SocialNetwork application using constRPS workloads. ‘Predeployment’ is the baseline performance achieved with configuration choices we manually chose based on 3500-rps workload.

First, the benefit of using OPPerTune service postdeployment is clear: every algorithm, almost for every rps, finds better configuration choices to adapt to changing workload volumes. Second, almost for every rps, HybridBandits significantly outperforms BO, Slates, and DDPG, and achieves the best P95 latency. For instance, at the peak workload of 3600 rps, HybridBandits achieves nearly 2x reduction in P95 latency compared to the best configuration predicted by BO that has a large variance. Third, the utility of tuning categorical parameters together with the numerical parameters, using HybridBandits, is clear at high workloads, compared to Bluefin algorithm in the SelfTune framework [40] that supports only numerical parameters. In particular, HybridBandits (32.6ms) achieves about 15% reduction in P95 latency relative to Bluefin (38.6ms) for the 3600-rps workload. DDPG performs reasonably well in high workloads, despite the absence of informative context. We see similar results when the initial configuration to our algorithm is bad (i.e., yields very high latency), indicating HybridBandits’s ability to converge to near-optimal configurations quickly even if the configurations are poor in the initial few rounds.

Takeaway 1. OPPerTune with HybridBandits achieves the best performance, especially at peak workloads, among the state-of-the-art ML techniques used in systems performance optimization.

B) Effectiveness of AutoScope: We now evaluate the benefits of automatically scoping tuning instances using AutoScope, in terms of the application performance as well as sample complexity. We consider SocialNetwork with AMStraces and MLExp for this evaluation.

1. SocialNetwork + AMStraces: We compare

AutoScope with a domain-expertise based scoping strategy, informed by the diurnal patterns of workloads in AMStraces. We use one tuning instance for every 2 consecutive hours in a cluster-day. Each tuning instance runs HybridBandits independently to learn suitable configuration parameters for its 2-hour scope. We refer to this as HybridBandits<sub>cluster,hour</sub>. For AutoScope, we use average rps over every 2 consecutive hours in a day as context. We build a simple estimator for rps values using the first week traces, and use them for all the weeks. This is because we can not know the true rps values (in the future) at the time of Predict calls.

We let all the methods use the first 3 weeks’ traces to tune the configuration parameters for SocialNetwork in deployment. We then evaluate the converged parameters on the last week’s trace. In Table 3, we present, for each technique and for each cluster, (a) P50, P95, and maximum value of hourly P95 latency, computed over the last week, i.e., over 168 hours, and (b) sample complexity of the technique (i.e., # rewards used while tuning). We compare AutoScope with (i) the baseline of using “Pre-deployment choices” of configuration parameters, (ii) domain-expertise based scoping HybridBandits<sub>cluster,hour</sub>, (iii) deep-RL based DDPG that uses rps, and CPU and memory utilization of microservices and VMs as features (“states”) for implicit scoping, and (iv) AutoScope<sub>cluster</sub> where a separate AutoScope instance is created for each cluster with rps as the scoping attribute. We see that max P95 latencies for Clusters 2 and 3 are in the order of seconds with the Predeployment choices. OPPerTune, using each of the three algorithms, significantly reduces the worst-case P95 latencies. Importantly, AutoScope achieves significantly better performance in general compared to HybridBandits<sub>cluster,hour</sub>, and DDPG in Clusters 2 and 3 especially.

Remarkably, AutoScope achieves this performance using one-third of samples (i.e., # rewards) as that of other techniques. AutoScope exploits the overlap of diurnal patterns and workload volumes (Appendix C.1) across clusters to improve overall performance, using as few as 8 tuning instances (a height-3 tree), compared to manual scoping using 36 (3 clusters × 12 time-windows in a day) tuning instances. Moreover, AutoScope<sub>cluster</sub> (one AutoScope instance per cluster) performs similarly (except for max latencies) to AutoScope; a single instance of AutoScope can adapt to application dynamics across deployments when the presented context (here, workload volumes) adequately captures the dynamics.

Takeaway 2. OPPerTune with AutoScope is able to significantly improve the application performance, using 3x fewer samples needed by manual scoping strategies.

2. MLExp: For this application, we have 3 types of context information available at the job submission time, namely, job type (11 possible values), dataset size (‘large’ or ‘small’), and cluster used (1 or 2). So, as a baseline, we use the following domain-expertise based scoping strategy. We create one tuning instance per combination, yielding 11 × 2 × 2 = 44 instances. Each instance runs Bluefinindependently to tune Apache Spark configuration parameters (Table 2) for the jobs in the scope. We refer to this as Bluefin<sub>cluster, type, size</sub>. AutoScope uses the 3 context values for scoping via height-3 trees, i.e., at most 8 tuning instances (in the leaves). We initialized all the instances using the default choices for job parameters that the developers provided.

<table><tr><td rowspan="2">Method</td><td colspan="8">(P50, P95, max) of P95 latency of each hour over the 4th week (ms)</td><td rowspan="2">Sample Complexity (#rewards for tuning)</td></tr><tr><td>Cluster 1</td><td></td><td></td><td>Cluster 2</td><td></td><td></td><td>Cluster 3</td><td></td></tr><tr><td></td><td>P50</td><td>P95</td><td>max</td><td>P50</td><td>P95</td><td>max</td><td>P50</td><td>P95</td><td>max</td></tr><tr><td>Pre-deployment choices</td><td>12.7</td><td>19.4</td><td>23.8</td><td>12.4</td><td>18.2</td><td>1959.1</td><td>12.3 44.1</td><td>4018.4</td><td></td></tr><tr><td>HybridBanditscluster, hour</td><td>10.6</td><td>17.3</td><td>19.3</td><td>9.5</td><td>19.6 21.0</td><td></td><td>10.9 17.4</td><td>36.7</td><td>756</td></tr><tr><td>DDPG</td><td>10.4</td><td>17.0</td><td>23.2</td><td>8.3</td><td>14.2 18.4</td><td></td><td>9.2 18.1</td><td>32.6</td><td>756</td></tr><tr><td>AutoScopecluster</td><td>10.6</td><td>15.8</td><td>17.0</td><td>8.7</td><td>15.8 16.8</td><td></td><td>7.1 15.2</td><td>17.6</td><td>756</td></tr><tr><td>AutoScope</td><td>10.1</td><td>15.8</td><td>23.7</td><td>8.5</td><td>13.5</td><td>17.1</td><td>7.9 15.7</td><td>33.4</td><td>252</td></tr></table>

Table 3: Comparison of various techniques for post-deployment configuration tuning of the SocialNetwork application using real workloads (AMStraces). Algorithms in the last three rows, implemented in OPPerTune, use the first 3 week-traces for tuning. The first row is the baseline performance achieved with manually-chosen configuration choices.

We use workloads submitted to the 2 clusters in the Nov 20-Dec 03, 2022 period to tune job parameters using Bluefin<sub>cluster, type, size</sub> (suffix indicates the manual scoping strategy) and AutoScope. We ensured that each of the 44 instances using Bluefin<sub>cluster, type, size</sub>, as well as the 8 instances of AutoScope get at least 5 reward values during the period (to make meaningful updates). We then evaluate the converged instances on the workloads submitted to the 2 clusters between Dec 04, 2022 and Dec 10, 2022. Whenever a developer submits an ML workload, a Predict call is made which decides the scope. Rewards (completion times) are sent back when workloads are complete.

The mean and standard deviation of the workload (i.e., experiment) completion times over one week for different techniques are presented in Table 4. We compare AutoScope with (i) Pre-deployment choices, (ii) Expert choices, which are jobspecific configuration choices we elicited from MLExp developers; they have implemented hand-crafted heuristics (refined over several months) to improve the job completion times on the clusters, based on individual job characteristics such as the number of data records processed in the pipeline, type of the job, repartitioning costs, etc., and (iii) Bluefin<sub>cluster, type, size</sub>.

We see that Bluefin<sub>cluster, type, size</sub> and AutoScope have reduced the mean workload completion times by more than 50% that of the Pre-deployment choices in Cluster 1; and by about 10% in Cluster 2. Also, they perform as well as the Expert choices in Cluster 1, and better (significance determined using standard t-test at p-value of 0.05) in Cluster 2. For 8 out of 11 job types, AutoScope achieves up to 2× smaller P95 completion times than expert choices (see Appendix C.2).

A highlight of this deployment study is that AutoScope, using only 90 samples (rewards) for 8 instances, is able to achieve performance competitive to Bluefin<sub>cluster,</sub> <sub>type,</sub> <sub>size</sub> that uses 407 samples for 44 instances. The manual clustering of Bluefin<sub>cluster, type, size</sub> indeed is marginally better than

<table><tr><td rowspan="2">Method</td><td colspan="2">Experiment Completion Time (in minutes)</td><td colspan="2">Sample Complexity (#rewards)</td></tr><tr><td>Cluster 1</td><td>Cluster 2</td><td>Cluster 1</td><td>Cluster 2</td></tr><tr><td>Pre-deployment choices</td><td> $1 0 5 . 8 5 \pm 1 6 . 7 5$ </td><td> $3 6 . 6 6 \pm 1 . 6 0$ </td><td>-</td><td>1</td></tr><tr><td>Expert choices</td><td> $4 2 . 4 1 \pm 5 . 2 8$ </td><td> $3 4 . 4 6 \pm 4 . 7 2$ </td><td></td><td></td></tr><tr><td>Bluefincluster, type, size</td><td> $3 8 . 5 6 \pm 6 . 5 5$ </td><td> $3 0 . 7 9 \pm 0 . 5 2$ </td><td>94</td><td>313</td></tr><tr><td>AutoScope</td><td> $3 8 . 9 8 \pm 5 . 9 0$ </td><td> $3 2 . 7 1 \pm 0 . 2 6$ </td><td>29</td><td>61</td></tr></table>

Table 4: Comparison of techniques for post-deployment configuration tuning of Apache Spark parameters in MLExp application, on 2 production clusters, over 1 week of evaluation. AutoScope is competitive to domain-expertise based scoping strategy (Bluefin<sub>cluster, type, size</sub>) using far fewer samples.

AutoScope. This is expected because Bluefin<sub>cluster, type, size</sub> fits optimal parameters for individual partitions of the deployment, i.e., job type, size, cluster. This is sample-inefficient in practice, as we can share parameters when partitions are similar (say two job types with similar resource requirements). AutoScope does this and can achieve similar results with a third of the samples. We also present individual job completion time statistics for the 11 different job types in Table 5. The observations are similar to Table 4.

## 7.3 Mitigating Cost Of Tuning In-Deployment

So far, we have focused on the impact of tuning on the application performance. We now turn to the cost of tuning in deployment—every change to configuration parameters in production introduces potential risk. This section also demonstrates how operators can use the selector (Section 5) module of OPPerTune to select a subset of parameters that improve another metric of interest along with performance. In this case, we use availability as the metric of interest. As we discussed in Section 2, tuning certain configuration parameters necessitates microservice/pod restarts, causing downtimes. Improving latency of the application at the expense of throughput, or service reliability, may not be acceptable.

We evaluate OPPerTune, in terms of how it trades off improving performance and mitigating restarts while tuning, on the SocialNetwork application and constRPS workloads. The results are summarized in Table 6 and in Figure 5. We consider various strategies for picking configuration parameters, followed by tuning the selected parameters with HybridBandits, to mitigate the number of pod restarts. The first row of the table (“Microservices ∪ Rightsizing”) corresponds to tuning all the parameters listed in Table 1. The second row of the table (“NoRestarts”) corresponds to tuning only the parameters that do not require any restarts. As expected, they achieve the best and the worst P95 latency values, respectively.

<table><tr><td rowspan="2">Method</td><td colspan="10">Job Completion Time in minutes (mean ± std. dev)</td></tr><tr><td>Select</td><td>Filter</td><td>Explode</td><td>Normalize</td><td>Stats</td><td>Extract</td><td>Dedup</td><td>Split</td><td>Sample</td><td>Debug</td><td>Eval</td></tr><tr><td>Default choices</td><td> $1 4 . 9 2 \pm 1 9 . 8 0$ </td><td> $1 8 . 4 3 \pm 7 . 5 3 $ </td><td> $2 1 . 7 0 \pm 6 . 6 4$ </td><td> $3 . 1 2 \pm 2 . 2 6$ </td><td> $4 . 1 7 \pm 1 . 4 1$ </td><td> $2 . 0 4 \pm 1 . 0 1$ </td><td> $4 . 8 6 \pm 1 . 2 8 $ </td><td> $2 . 2 4 \pm 0 . 4 5$ </td><td> $6 . 4 9 \pm 2 . 5 0$ </td><td> $6 . 1 3 \pm 2 . 8 8$ </td><td> $4 . 0 9 \pm 2 . 2 4$ </td></tr><tr><td>Expert choices</td><td> $6 . 2 0 \pm 6 . 8 7$ </td><td> $5 . 5 8 \pm 1 . 2 9$ </td><td>7.16 ± 2.56</td><td> $1 . 9 6 \pm 0 . 4 5$ </td><td> $3 . 7 3 \pm 1 . 1 7$ </td><td> $1 . 4 3 \pm 0 . 2 0$ </td><td> $5 . 5 9 \pm 2 . 3 1$ </td><td>2.52 ± 0.44</td><td> $3 . 0 6 \pm 0 . 7 8$ </td><td> $3 . 3 1 \pm 0 . 9 8$ </td><td> $2 . 2 6 \pm 0 . 8 8$ </td></tr><tr><td>Bluefincluster, type, size</td><td> $4 . 8 4 \pm 4 . 7 1 $ </td><td> $5 . 2 1 \pm 0 . 8 7$ </td><td> $7 . 4 2 \pm 4 . 0 1$ </td><td> $1 . 8 8 \pm 0 . 3 8 $ </td><td> $2 . 5 1 \pm 0 . 6 6$ </td><td> $2 . 1 4 \pm 0 . 0 9$ </td><td> $3 . 1 8 \pm 0 . 2 5$ </td><td> $3 . 0 8 \pm 0 . 3 9$ </td><td> $2 . 7 8 \pm 0 . 3 2$ </td><td> $2 . 9 6 \pm 0 . 1 9$ </td><td> $1 . 8 5 \pm 0 . 2 1 $ </td></tr><tr><td>AutoScope</td><td> $4 . 9 2 \pm 4 . 2 3 $ </td><td> $6 . 4 5 \pm 0 . 4 6$ </td><td> $6 . 6 9 \pm 3 . 1 2$ </td><td> $1 . 6 6 \pm 0 . 1 9$ </td><td> $2 . 3 6 \pm 0 . 4 2$ </td><td> $2 . 2 2 \pm 0 . 1 3$ </td><td> $4 . 7 7 \pm 0 . 3 5$ </td><td> $2 . 9 7 \pm 0 . 1 2$ </td><td> $2 . 6 2 \pm 0 . 3$ </td><td> $3 . 8 8 \pm 0 . 1$ </td><td> $1 . 7 8 \pm 0 . 2 3$ </td></tr></table>

Table 5: Job completion times for various job types submitted to 2 MLExp clusters over 1 week of evaluation.

<table><tr><td rowspan="2">Parameters/ Layers tuned</td><td colspan="4">P95 Latency (ms) (mean ± std. dev)</td></tr><tr><td>RPS = 2000</td><td> $\overline { { \mathrm { \textrm { R P S } } = 2 8 0 0 } }$ </td><td> $\overline { { \mathrm { \bf ~ \mathscr { R P S } } = 3 2 0 0 } }$ </td><td> $\overline { { \mathrm { \ R P S } = 3 6 0 0 } }$ </td></tr><tr><td>MS ∪ RS</td><td> $5 . 9 7 3 \pm 0 . 0 4 6$ </td><td> $1 7 . 8 6 4 \pm 1 . 1 5 0$ </td><td> $2 1 . 0 6 8 \pm 1 . 6 4 1$ </td><td> $3 2 . 6 5 6 \pm 2 . 7 9 8$ </td></tr><tr><td>NR</td><td> $6 . 9 1 6 \pm 0 . 0 7 6$ </td><td> $2 4 . 5 4 5 \pm 1 . 1 8 4$ </td><td> $3 1 . 2 8 1 \pm 1 . 9 5 8$ </td><td> $7 0 . 5 4 2 \pm 2 2 . 4 8 5$ </td></tr><tr><td>MS</td><td> $6 . 4 0 5 \pm 0 . 0 3 9$ </td><td> $2 4 . 2 0 9 \pm 1 . 5 9 4$ </td><td> $2 6 . 7 6 4 \pm 2 . 1 8 4$ </td><td> $3 8 . 8 5 3 \pm 2 . 5 0 0$ </td></tr><tr><td>RS</td><td> $6 . 8 2 8 \pm 0 . 0 2 2$ </td><td> $2 5 . 3 7 3 \pm 0 . 6 0 7$ </td><td> $2 6 . 7 7 4 \pm 2 . 1 6 8$ </td><td> $7 0 . 1 7 5 \pm 8 . 2 6 7$ </td></tr><tr><td>MBT-25</td><td> $6 . 8 2 0 \pm 0 . 0 6 0$ </td><td> $2 3 . 6 9 7 \pm 1 . 8 0 2$ </td><td> $2 7 . 0 2 2 \pm 1 . 2 7 8$ </td><td> $3 4 . 5 0 3 \pm 2 . 6 4 2$ </td></tr><tr><td>MBT-50</td><td> $6 . 0 9 4 \pm 0 . 0 7 5$ </td><td> $1 9 . 2 4 8 \pm 1 . 3 6 2$ </td><td> $2 1 . 8 8 8 \pm 0 . 8 5 3$ </td><td> $3 7 . 8 2 1 \pm 1 . 4 8 9$ </td></tr></table>

MS=Microservices, RS=Rightsizing, NR=NoRestarts, MBT=Microbenchmark-Top  
Table 6: Comparison of various ways of selecting parameters to tune (here, via OPPerTune-HybridBandits) in the SocialNetwork application stack using constRPS workloads. Microbenchmarking strategy (last row) yields performance nearly as good as tuning all the parameters (first row).

In Section 5, we introduced the microbenchmarking strategy in OPPerTune for picking the most promising configurations ahead of tuning in deployment. The last row of Table 6 shows the performance achieved using HybridBandits on the top-50 parameters (See Appendix D for the list of parameters): (i) in 3 out of 4 workload rates, we see that the strategy achieves statistically similar performance as the best (“Microservices ∪ Rightsizing”); (ii) with the reduced configuration space, HybridBandits converges within 30 rounds, compared to the 50 rounds needed by the best method (not indicated in the table); and (iii) HybridBandits is superior to tuning only the microservices layer parameters (third row) or rightsizing layer parameters (fourth row). We also included the performance using top-25 in the fifth row for comparison.

![](images/569f13d3cec395fd838e1c8c9ba44a2cda0e45daddffe0624f35a68f39dd7d48.jpg)  
Figure 5: Number of microservice pod restarts (per round) and mean P95 latency (RPS=2800) while tuning different parameters/layers of SocialNetwork app using HybridBandits.

Figure 5 shows the relationship between average P95 latency (measured in milliseconds) and the number of pod restarts per round for each of the five strategies shown in Table 6. We see that our microbenchmarking strategy achieves a good trade-off between cost and performance, using 2800- rps workload as example (though the findings are consistent across all rps). The best average P95 latency (17.9ms) of “Microservices ∪ Rightsizing” or “MS ∪ RS” comes at the expense of 29 pod restarts per round as seen from Figure 5. The microbenchmarking strategy (“MB-50” in 5) nearly matches the best method’s P95 latency (19.2ms), with nearly 30% fewer pod restarts per round (20 restarts).

Takeaway 3. HybridBandits + microbenchmarking strategy ofOPPerTune reduces the cost oftuning in terms ofservice disruptions in deployment significantly, while achieving competitive performance.

## 7.4 Scalability

We evaluate the scalability of OPPerTune service with respect to various tuning algorithms that we implemented (or integrated) as part of the backend (as discussed in Section 6). We perform this study on the same VM type as in Section 7.1.1.

We focus on the throughput of OPPerTune service, i.e., number of Predict and SetReward requests served, with various back-end algorithms; so, we use a simple synthetic application to stress-test the service and the algorithms.

Using wrk2, we simulate a scenario where there is one client that (a) creates a new instance, specifying 30 configuration parameters (25 numerical and 5 categorical for algorithms that allow hybrid configurations) and the algorithm to use, and (b) then repeatedly sends Predict and SetReward requests to the created instance on the OPPerTune server, for 120 seconds. For algorithms which need context (AutoScope, DDPG), we use random context vectors of size d = 8. For rewards, we use a random value between 0 and 1 (actual reward value does not matter for this study). We maintain the instance state in memory for all the tuning algorithms for this study.

In this setting, we first verified that our Go-based server can handle 4096 rps without dropping any request, bypassing the tuning algorithm. Table 7 shows the OPPerTune service throughput for various backend algorithms. First, we find that the ordering of Bluefin, HybridBandits, AutoScope, and DDPG (our implementations) is as expected. The latency of the requests is proportional to the size of the model— HybridBandits achieves lower throughput than Bluefin, because it needs to sample from a probability distribution over all possible categorical choices (∣C∣ = 720 in this study).

<table><tr><td>Algorithm</td><td>Bluefin</td><td>HybridBandits</td><td>AutoScope</td><td>DDPG</td><td>Slates</td><td>BO</td></tr><tr><td>Throughput (RPS)</td><td>2226</td><td>1540</td><td>825</td><td>594</td><td>2.2</td><td>1.5</td></tr></table>

Table 7: Maximum throughput of OPPerTune service with various back-end algorithms.

Among the algorithms that use context, i.e., AutoScope and DDPG, AutoScope is faster because its inference time is proportional to $h d + m + \vert { \mathcal { C } } \vert$ , where h = 3 is the tree height for experiments in this paper, $d = 8 , m = 2 5$ , for this study (see notation in Section 3.2); whereas, DDPG has to perform inference using a neural network of size $( m + k + d )$ × #hidden layers, where m+k = 30 parameters in this study, and #hidden layers = 32 for experiments in this paper. Popular implementations of BO and Slates algorithms, that we integrated in our back-end, do not scale at all.

## 8 Related Work

Configuration Tuning: Performance optimization of systems through configuration tuning is a long-studied prob lem [37, 59, 60] that continues to garner interest from the systems research community. Prior works on configuration tuning mainly focus on parameters of specific subsystems of applications [16,17,24,46,54,69,69–71] such as database and storage or of the hosting infrastructure [21, 22, 55, 58, 63]. In such works, the configuration search space is relatively small, and the advantages of jointly tuning parameters across the software stack are not considered. Moreover, the approaches are tailored to the specific subsystem being tuned, sometimes requiring domain expertise [16, 24]. Recently, jointly tuning parameters across the software stack [25,48] and across multiple components of an application [61, 64] is gaining attention. Such works either ignore the cost of reconfiguration [61] or require an expensive offline training [25, 48, 64].

RL/Bandit Algorithms: While there are several RL-based configuration tuning approaches [55, 57, 73], they are either limited in the type of parameters being tuned or are inefficient for online post-deployment tuning scenarios. Some approaches do handle hybrid parameter spaces [43, 49] via cascaded optimization which are effective only when trained offline. Deploying parameters, observing a reward and making updates in real systems fits the bandits paradigm (sample; re ward; update) better than long-horizon RL paradigm (sample; reward; sample; reward; . . .; update). Long-horizon/episodic RL has higher sample complexity and needs hand-crafted state information (e.g, utilization metrics) to learn effective policies. While this allows robustness in dynamic environments, it poses additional engineering overhead, and hand-designing state information is challenging in enterprise scenarios. In our experience working with developers, determining a useful reward cycle (time horizon) is fairly easy with some domain expertise making our bandits approach effective compared to RL and our proposed HybridBandits can tune all types of parameters in deployment without such overhead.

Recent work on learning trees using bandit feedback [28, 29] are designed for categorical spaces. Popular tree learning algorithms like CART [23] and C4.5 [56] do not apply to the bandit feedback setting because they need access to labeled training data (which in our scenario means optimal parameters for different context vectors, which we do not have).

Tuning Frameworks: Recent works have addressed the need for a generic configuration tuning framework for production systems [33,40,58,67,75]. KEA [75], Microsoft’s internal tuning framework for cluster-wide configurations, uses historical data to make decisions on parameters in the pre-deployment stages. The most recent SelfTune [40] framework from Microsoft for tuning cluster managers supports post-deployment tuning but lacks support for tuning categorical parameters and requires domain expertise for setting up tuning instances for complex, distributed applications. Google’s Vizier [33] is their internal service for hyper-parameter tuning of ML workloads in the offline setting. Twine [67] is Meta’s cluster management system for workload-specific customizations such as tuning of hardware and OS settings. OpenTuner [18] provides a framework to build domain-specific tuners.

## 9 Conclusion

We have designed, built, and deployed the OPPerTune configuration tuning service at Microsoft. Our work differs from related work on configuration tuning in many ways: 1) we tackle challenges arising in post-deployment tuning, 2) we focus on sample complexity of algorithms as well as the cost of tuning, unlike systems tuning efforts that rely on offline training or controlled settings, 3) we give an end-to-end solution for configuration tuning that is fairly general and readily applicable. We demonstrate through two real-world deployments that our techniques yield state-of-the-art performance, are sample-efficient, and reduce the tuning cost.

This work addresses many challenges in post-deployment configuration tuning through OPPerTune. However, future work can address the following challenges and also improve the framework for easier adoption. Firstly, OPPerTune’s scalability can be evaluated by using it to tune applications with a very large (say, thousands) number of parameters. Secondly, a fine-grained analysis of different costs (e.g., performance and revenue) associated with tuning parameters can be conducted. Thirdly, tuning parameters from different layers of the software stack (e.g., OS and hardware), along with an analysis of their interrelationships, would be an exciting direction. Lastly, OPPerTune can be implemented as a Kubernetes operator for seamless integration with the application ecosystem.

## 10 Acknowledgment

We are grateful to Sayak Ray Chowdhury for discussions and feedback on the tuning algorithms. We would like to thank our shepherd Arpit Gupta and the anonymous reviewers for their valuable feedback. This work was supported by NSF grants CNS 2324859, 2214980, 2106434, 1909356, and 1750109.

## References

[1] Beginner’s guide. https://nginx.org/en/docs/ beginners\_guide.html.

[2] Controlling nginx. https://nginx.org/en/docs/ control.html.

[3] Kubernetes Vertical Pod Autoscaler. https: //github.com/kubernetes/autoscaler/blob/ master/vertical-pod-autoscaler/.

[4] memcached(1). https://linux.die.net/man/1/ memcached.

[5] MongoDB. https://docs.mongodb.com/manual/ reference/parameters/.

[6] Recreate Deployment. https://kubernetes. io/docs/concepts/workloads/controllers/ deployment/#strategy.

[7] Redis configuration. https://redis.io/topics/ config.

[8] Tuning nginx for performance. https://www.nginx. com/blog/tuning-nginx/.

[9] wrk2 HTTP Workload Generator. https://github. com/giltene/wrk2.

[10] Fiber. https://github.com/gofiber/fiber, 2022.

[11] Scikit-optimize. https://github.com/ scikit-optimize/scikit-optimize, 2022.

[12] The vowpal wabbit library. https://github.com/ VowpalWabbit/vowpal\_wabbit, 2022.

[13] Randy Abernethy. The Programmer’s Guide to Apache Thrift. 2018.

[14] Alekh Agarwal, Sarah Bird, Markus Cozowicz, Luong Hoang, John Langford, Stephen Lee, Jiaji Li, Dan Melamed, Gal Oshri, Oswaldo Ribas, et al. A multiworld testing decision service. arXiv preprint arXiv:1606.03966, 7, 2016.

[15] Ibrahim Umit Akgun, Ali Selman Aydin, Andrew Burford, Michael McNeill, Michael Arkhangelskiy, and Erez Zadok. Improving storage systems using machine learning. ACM Trans. Storage, nov 2022.

[16] Sami Alabed and Eiko Yoneki. High-dimensional bayesian optimization with multi-task learning for rocksdb. EuroMLSys ’21, 2021.

[17] Omid Alipourfard, Hongqiang Harry Liu, Jianshu Chen, Shivaram Venkataraman, Minlan Yu, and Ming Zhang. Cherrypick: Adaptively unearthing the best cloud configurations for big data analytics. In Proceedings ofthe

14th USENIX Conference on Networked Systems Design and Implementation, NSDI’17, 2017.

[18] Jason Ansel, Shoaib Kamil, Kalyan Veeramachaneni, Jonathan Ragan-Kelley, Jeffrey Bosboom, Una-May O’Reilly, and Saman Amarasinghe. Opentuner: An extensible framework for program autotuning. In Proceedings of the 23rd international conference on Parallel architectures and compilation, pages 303–316, 2014.

[19] Peter Auer, Nicolo Cesa-Bianchi, Yoav Freund, and Robert E Schapire. The nonstochastic multiarmed bandit problem. SIAMjournal on computing, 32(1):48–77, 2002.

[20] Alberto Bietti, Alekh Agarwal, and John Langford. A contextual bandit bake-off. Journal of Machine Learning Research, 22(133):1–49, 2021.

[21] Muhammad Bilal, Marco Canini, and Rodrigo Rodrigues. Finding the right cloud configuration for analytics clusters. In Proceedings ofthe 11th ACM Symposium on Cloud Computing, SoCC ’20.

[22] Muhammad Bilal, Marco Serafini, Marco Canini, and Rodrigo Rodrigues. Do the best cloud configurations grow on trees? an experimental evaluation of black box algorithms for optimizing cloud workloads. Proc. VLDB Endow., 2020.

[23] L Breiman, JH Friedman, R Olshen, and CJ Stone. Classification and regression trees. 1984.

[24] Zhen Cao, Geoff Kuenning, and Erez Zadok. Carver: Finding important parameters for storage system tuning. In 18th USENIX Conference on File and Storage Technologies (FAST 20).

[25] Stefano Cereda, Stefano Valladares, Paolo Cremonesi, and Stefano Doni. Cgptuner: A contextual gaussian process bandit approach for the automatic tuning of it configurations under varying workload conditions. Proc. VLDB Endow., 14(8):1401–1413, oct 2021.

[26] Jeffrey Dean and Luiz André Barroso. The tail at scale. Communications of the ACM, 56:74–80, 2013.

[27] Songyun Duan, Vamsidhar Thummala, and Shivnath Babu. Tuning database configuration parameters with ituned. Proc. VLDB Endow., 2(1):1246–1257, aug 2009.

[28] Adam N Elmachtoub, Ryan McNellis, Sechan Oh, and Marek Petrik. A practical method for solving contextual bandit problems using decision trees. Uncertainty in Artificial Intelligence, 2017.

[29] Raphaël Féraud, Robin Allesiardo, Tanguy Urvoy, and Fabrice Clérot. Random forest for the contextual bandit

problem. In Artificial intelligence and statistics, pages 93–101. PMLR, 2016.

[30] Abraham D Flaxman, Adam Tauman Kalai, and H Brendan McMahan. Online convex optimization in the bandit setting: gradient descent without a gradient. In Proceedings of the sixteenth annual ACM-SIAM Symposium on Discrete Algorithms, pages 385–394, 2005.

[31] Yu Gan, Yanqi Zhang, Dailun Cheng, Ankitha Shetty, Priyal Rathi, Nayantara Katarki, Ariana Bruno, Justin Hu, Brian Ritchken, Brendon Jackson, Kelvin Hu, Meghna Pancholi, Brett Clancy, Chris Colen, Fukang Wen, Catherine Leung, Siyuan Wang, Leon Zaruvinsky, Mateo Espinosa, Yuan He, and Christina Delimitrou. An Open-Source Benchmark Suite for Microservices and Their Hardware-Software Implications for Cloud and Edge Systems. In Proceedings of the Twenty Fourth International Conference on Architectural Supportfor Programming Languages and Operating Systems (ASP-LOS), 2019.

[32] Mitsuo Gen and Runwei Cheng. Genetic algorithms and engineering optimization, volume 7. John Wiley & Sons, 1999.

[33] Daniel Golovin, Benjamin Solnik, Subhodeep Moitra, Greg Kochanski, John Elliot Karro, and D. Sculley, editors. Google Vizier: A Service for Black-Box Optimization, 2017.

[34] John Hancock and Taghi Khoshgoftaar. Survey on categorical data for neural networks. Journal ofBig Data, 7, 04 2020.

[35] Herodotos Herodotou, Yuxing Chen, and Jiaheng Lu. A survey on automatic parameter tuning for big data processing systems. ACM Comput. Surv., 53(2), apr 2020.

[36] Matthew Hoffman, Eric Brochu, and Nando de Freitas. Portfolio allocation for bayesian optimization. In Proceedings ofthe Twenty-Seventh Conference on Uncertainty in Artificial Intelligence, UAI’11, page 327–336, Arlington, Virginia, USA, 2011. AUAI Press.

[37] Chiaki Ishikawa, Ken Sakamura, and Mamoru Maekawa. Dynamic tuning of operating systems. In Mamoru Maekawa and Laszio A. Belady, editors, Operating Systems Engineering, pages 119–142, Berlin, Heidelberg, 1982. Springer Berlin Heidelberg.

[38] Satyen Kale, Lev Reyzin, and Robert E Schapire. Nonstochastic bandit slate problems. Advances in Neural Information Processing Systems, 23, 2010.

[39] Ajaykrishna Karthikeyan, Naman Jain, Nagarajan Natarajan, and Prateek Jain. Learning accurate decision trees with bandit feedback via quantized gradient descent. Transactions on Machine Learning Research, Sep 2022.

[40] Ajaykrishna Karthikeyan, Nagarajan Natarajan, Gagan Somashekar, Lei Zhao, Ranjita Bhagwan, Rodrigo Fonseca, Tatiana Racheva, and Yogesh Bansal. SelfTune: Tuning cluster managers. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1097–1114, Boston, MA, April 2023. USENIX Association.

[41] Tor Lattimore and Csaba Szepesvári. Bandit algorithms. Cambridge University Press, 2020.

[42] Boyan Li, Hongyao Tang, YAN ZHENG, HAO Jianye, Pengyi Li, Zhen Wang, Zhaopeng Meng, and LI Wang. Hyar: Addressing discrete-continuous action reinforcement learning via hybrid action representation. In International Conference on Learning Representations, 2021.

[43] Boyan Li, Hongyao Tang, YAN ZHENG, HAO Jianye, Pengyi Li, Zhen Wang, Zhaopeng Meng, and LI Wang. Hyar: Addressing discrete-continuous action reinforcement learning via hybrid action representation. In International Conference on Learning Representations, 2021.

[44] Zhao Lucis Li, Chieh-Jan Mike Liang, Wenjia He, Lianjie Zhu, Wenjun Dai, Jin Jiang, and Guangzhong Sun. Metis: Robustly tuning tail latencies of cloud systems. In 2018 USENIX Annual Technical Conference (USENIX ATC 18), pages 981–992, Boston, MA, July 2018. USENIX Association.

[45] Timothy Lillicrap, Jonathan Hunt, Alexander Pritzel, Nicolas Heess, Tom Erez, Yuval Tassa, David Silver, and Daan Wierstra. Continuous control with deep reinforcement learning. CoRR, 09 2015.

[46] Chen Lin, Junqing Zhuang, Jiadong Feng, Hui Li, Xuanhe Zhou, and Guoliang Li. Adaptive code learning for spark configuration tuning. In 2022 IEEE 38th International Conference on Data Engineering (ICDE), pages 1995–2007, 2022.

[47] Shutian Luo, Huanle Xu, Chengzhi Lu, Kejiang Ye, Guoyao Xu, Liping Zhang, Yu Ding, Jian He, and Chengzhong Xu. Characterizing microservice dependency and performance: Alibaba trace analysis. In Proceedings of the ACM Symposium on Cloud Computing, SoCC ’21, page 412–426, New York, NY, USA, 2021. Association for Computing Machinery.

[48] Ashraf Mahgoub, Alexander Michaelson Medoff, Rakesh Kumar, Subrata Mitra, Ana Klimovic, Somali Chaterji, and Saurabh Bagchi. OPTIMUSCLOUD: Heterogeneous configuration optimization for distributed databases in the cloud. In 2020 USENIX Annual Technical Conference (USENIX ATC 20), 2020.

[49] Warwick Masson, Pravesh Ranchod, and George Konidaris. Reinforcement learning with parameterized actions. In AAAI, 2016.

[50] Sonu Mehta, Ranjita Bhagwan, Rahul Kumar, Chetan Bansal, Chandra Maddila, Balasubramanyan Ashok, Sumit Asthana, Christian Bird, and Aditya Kumar. Rex: Preventing bugs and misconfiguration in large services using correlated change analysis. In 17th USENIX Sym posium on Networked Systems Design and Implementation (NSDI 20), pages 435–448, 2020.

[51] Yu Nesterov. Efficiency of coordinate descent methods on huge-scale optimization problems. SIAM Journal on Optimization, 22(2):341–362, 2012.

[52] Vladimir I Norkin, Georg Ch Pflug, and Andrzej Ruszczynski. A branch and bound method for stochas-´ tic global optimization. Mathematical programming, 83(1):425–450, 1998.

[53] Julie Nutini, Mark Schmidt, Issam Laradji, Michael Friedlander, and Hoyt Koepke. Coordinate descent converges faster with the gauss-southwell rule than random selection. In International Conference on Machine Learning, pages 1632–1641. PMLR, 2015.

[54] David Buchaca Prats, Felipe Albuquerque Portella, Carlos H. A. Costa, and Josep Lluis Berral. You only run once: Spark auto-tuning from a single run. IEEE Transactions on Network and Service Management, 17(4):2039–2051, 2020.

[55] Haoran Qiu, Subho S. Banerjee, Saurabh Jha, Zbigniew T. Kalbarczyk, and Ravishankar K. Iyer. FIRM: An intelligent fine-grained resource management framework for slo-oriented microservices. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), 2020.

[56] J Ross Quinlan. Program for machine learning. C4. 5, 1993.

[57] Fabiana Rossi, Valeria Cardellini, Francesco Lo PRESTI, and Matteo Nardelli. Dynamic multimetric thresholds for scaling applications using reinforcement learning. IEEE Transactions on Cloud Computing, pages 1–1, 2022.

[58] Krzysztof Rzadca, Pawel Findeisen, Jacek Swiderski, Przemyslaw Zych, Przemyslaw Broniek, Jarek Kusmierek, Pawel Nowak, Beata Strack, Piotr Witusowski, Steven Hand, and John Wilkes. Autopilot: Workload autoscaling at google. In Proceedings of the Fifteenth European Conference on Computer Systems, EuroSys ’20, New York, NY, USA, 2020. Association for Computing Machinery.

[59] Jeffrey Semke, Jamshid Mahdavi, and Matthew Mathis. Automatic tcp buffer tuning. SIGCOMM Comput. Commun. Rev., 28(4):315–323, oct 1998.

[60] Dennis Shasha. Lessons from wall street: Case studies in configuration, tuning, and distribution. In Proceedings of the 1997 ACM SIGMOD International Conference on Management ofData, SIGMOD ’97, page 498–501, New York, NY, USA, 1997. Association for Computing Machinery.

[61] G. Somashekar, A. Suresh, S. Tyagi, V. Dhyani, K. Donkada, A. Pradhan, and A. Gandhi. Reducing the tail latency of microservices applications via optimal configuration tuning. In 2022 IEEE International Conference on Autonomic Computing and Self-Organizing Systems (ACSOS), pages 111–120, Los Alamitos, CA, USA, sep 2022. IEEE Computer Society.

[62] Gagan Somashekar and Rajat Kumar. Enhancing the configuration tuning pipeline of large-scale distributed applications using large language models (idea paper). In Companion of the 2023 ACM/SPEC International Conference on Performance Engineering, ICPE ’23 Companion, page 39–44, New York, NY, USA, 2023. Association for Computing Machinery.

[63] Akshitha Sriraman, Abhishek Dhanotia, and Thomas F. Wenisch. Softsku: Optimizing server architectures for microservice diversity @scale. In Proceedings of the 46th International Symposium on Computer Architecture, ISCA ’19, page 513–526, New York, NY, USA, 2019. Association for Computing Machinery.

[64] Akshitha Sriraman and Thomas F. Wenisch. Mtune: AutoTuned Threading for OLDI microservices. In Proceedings of the 13th USENIX Conference on Operating Systems Design and Implementation, OSDI 2018, page 177–194, USA, 2018. USENIX Association.

[65] Adith Swaminathan, Akshay Krishnamurthy, Alekh Agarwal, Miro Dudik, John Langford, Damien Jose, and Imed Zitouni. Off-policy evaluation for slate recommendation. Advances in Neural Information Processing Systems, 30, 2017.

[66] Chunqiang Tang, Thawan Kooburat, Pradeep Venkatachalam, Akshay Chander, Zhe Wen, Aravind

Narayanan, Patrick Dowell, and Robert Karl. Holistic configuration management at facebook. In Proceedings of the 25th symposium on operating systems principles, pages 328–343, 2015.

[67] Chunqiang Tang, Kenny Yu, Kaushik Veeraraghavan, Jonathan Kaldor, Scott Michelson, Thawan Kooburat, Aravind Anbudurai, Matthew Clark, Kabir Gogia, Long Cheng, Ben Christensen, Alex Gartrell, Maxim Khutornenko, Sachin Kulkarni, Marcin Pawlowski, Tuomas Pelkonen, Andre Rodrigues, Rounak Tibrewal, Vaishnavi Venkatesan, and Peter Zhang. Twine: A unified cluster management system for shared infrastructure. In 14th USENIX Symposium on Operating Systems Design and Implementation (OSDI 20), pages 787–803. USENIX Association, November 2020.

[68] Dana Van Aken, Andrew Pavlo, Geoffrey J. Gordon, and Bohan Zhang. Automatic database management system tuning through large-scale machine learning. In Proceedings of the 2017 ACM International Conference on Management of Data, SIGMOD ’17, page 1009–1024, New York, NY, USA, 2017. Association for Computing Machinery.

[69] Dana Van Aken, Andrew Pavlo, Geoffrey J Gordon, and Bohan Zhang. Automatic database management system tuning through large-scale machine learning. In Proceedings ofthe 2017 ACM international conference on management ofdata, pages 1009–1024, 2017.

[70] Muhammad Wajahat, Salman Masood, Abhinav Sau, and Anshul Gandhi. Lessons learnt from software tuning of a memcached-backed, multi-tier, web cloud appli cation. In 2017 Eighth International Green and Sustainable Computing Conference (IGSC), pages 1–6, 2017.

[71] Jinhan Xin, Kai Hwang, and Zhibin Yu. Locat: Lowoverhead online configuration auto-tuning of spark sql applications. In Proceedings of the 2022 International Conference on Management of Data, SIGMOD ’22, page 674–684, New York, NY, USA, 2022. Association for Computing Machinery.

[72] Tianyin Xu, Jiaqi Zhang, Peng Huang, Jing Zheng, Tian wei Sheng, Ding Yuan, Yuanyuan Zhou, and Shankar Pasupathy. Do not blame users for misconfigurations. In Proceedings of the Twenty-Fourth ACM Symposium on Operating Systems Principles, SOSP ’13, page 244–259, New York, NY, USA, 2013. Association for Computing Machinery.

[73] Ji Zhang, Yu Liu, Ke Zhou, Guoliang Li, Zhili Xiao, Bin Cheng, Jiashu Xing, Yangtao Wang, Tianheng Cheng, Li Liu, Minwei Ran, and Zekang Li. An end-to-end

automatic cloud database tuning system using deep reinforcement learning. In Proceedings of the 2019 International Conference on Management ofData, SIGMOD ’19, page 415–432, New York, NY, USA, 2019. Association for Computing Machinery.

[74] Zihan Zhang, Xiangyang Ji, and Simon Du. Is reinforcement learning more difficult than bandits? a nearoptimal algorithm escaping the curse of horizon. In Proceedings ofThirty Fourth Conference on Learning Theory, pages 4528–4531, 2021.

[75] Yiwen Zhu, Subru Krishnan, Konstantinos Karanasos, Isha Tarte, Conor Power, Abhishek Modi, Manoj Kumar, Deli Zhang, Kartheek Muthyala, Nick Jurgens, Sarvesh Sakalanaga, Sudhir Darbha, Minu Iyer, Ankita Agarwal, and Carlo Curino. Kea: Tuning an exabyte-scale data infrastructure. In Proceedings of the 2021 International Conference on Management ofData, SIGMOD/PODS ’21, 2021.

Algorithm 2 AutoScope: Automatic Scoping of Configura  
tion Tuning via Decision Trees   
1: Input: tree height h, learning rate $\boldsymbol \eta > 0 ,$ , categorical pa  
rameter space $\mathcal { C } : = \mathcal { C } _ { 1 } \times \mathcal { C } _ { 2 } \times \cdots \times \mathcal { C } _ { k } ,$ , numerical parameter   
space $\mathcal { W } = \mathcal { W } _ { 1 } \times \mathcal { W } _ { 2 } \times \dots \times \mathcal { W } _ { m }$   
2: Initialize: Tree node weights $\mathbf { z } _ { j } ^ { ( 0 ) } \in \mathbb { R } ^ { d }$ , for each internal   
node $0 \leq j \leq 2 ^ { h } - 2 .$ , ℓth leaf node categorical space weights   
$p _ { i , \ell } ^ { ( 0 ) } = 1 / | \mathcal { C } | .$ for $1 \leq i \leq \left| \mathscr { C } \right| / /$ uniform distribution, and ℓth   
leaf node numerical parameters $w _ { i , \ell } ^ { ( 0 ) } \in \mathcal { W } _ { i }$ , for $1 \leq i \leq m .$   
$0 \leq \ell \leq 2 ^ { h } - 1 / /$ default choices   
$\textcircled{*}$ Each leaf node $\boldsymbol { \cdot } = \mathrm { a }$ “tuning instance”, and is   
initialized identical to Algorithm HybridBandits Step 2.   
3: for $t = 0 , 1 , 2 , \ldots$ . do   
Determine the scope using the tree guided by   
the observed context, and use the appropriate tuning in  
stance   
4: Observe context $\mathbf { c } ^ { ( t ) } \in \mathbb { R } ^ { d }$   
5: Get the instance at the leaf node ℓ by navigating the   
tree $f _ { T } ( \mathbf { c } ^ { ( t ) } ; \{ \mathbf { z } _ { j } ^ { ( t ) } \} )$   
6: Sample categorical and numerical actions following   
Steps 4–6 of Algorithm HybridBandits on the ℓth instance   
2 Deploy the actions and measure reward   
7: Follow Steps 7–8 of Algorithm HybridBandits and   
observe the reward $r ^ { ( t ) } = r _ { t } ( \cdot )$   
3 Perform updates on the tree   
8: Update the ℓth instance using Steps 9–11 of Algo  
rithm HybridBandits // Other tuning instances remain the   
same   
9: Update tree node weights, for $0 \leq j \leq 2 ^ { h } - 2 $   
$\mathbf { z } _ { j } ^ { \left( t + 1 \right) ^ { * } } \gets \mathbf { z } _ { j } ^ { \left( t \right) } + \eta \widetilde { \nabla } _ { \mathbf { z } _ { j } } r _ { t } ( \cdot ) \mathbf { \delta } / / \widetilde { \nabla }$ is the estimated gradient   
as in [38]

## B HybridBandits Convergence

We design a simple synthetic function characterized by five continuous parameters and one categorical parameter. The categorical parameter offers a choice between two options {f1, f2} while all continuous parameters are bounded within the range [0,1]. The blackbox function, $ f \colon [ { \mathcal { C } } , { \mathcal { W } } ] \to \mathbb { R } .$ , calculates the root mean squared error of the continuous parameters. Additionally, it incorporates a bias term that depends on the categorical parameter’s choice (bias=1 if f2 else bias=0). We compare the convergence of our proposed HybridBandits algorithm, with Hyperopt’s Tree of Parzen Estimators (TPE) and the random search baseline in Figure 6. The metric plotted here is the mean cumulative “regret” (i.e., the difference between the estimates of the parameters and their optimal values, accumulated over rounds) with shaded 95% Confidence Interval (CI). We can see that random search does not converge as expected, while HybridBandits demonstrates significantly

![](images/27add66132ee2a156fb9c1052060416b20841e71904ba88138442aab1fb61225.jpg)  
Figure 6: Mean ± 95% CI cumulative regret over 25 runs.

## C Experiment Details

In this section, we provide additional experimental details.

## C.1 SocialNetwork + AMStraces

The AMStraces consist of traces collected from 3 different data center regions across two continents. The traces consist of the number of GET and PUT requests that arrive each minute over four weeks along with additional details like payload size, latency, etc. The peak requests per minute (RPM) across the 3 clusters are around 30000, 40000, and 140000. As seen in Figure 7, the traces show a diurnal pattern with a reduced load over the weekend. We sample from these traces such that a day’s original trace can be replayed in 1.2 hours. We started with a higher sampling rate and arrived at this as it succinctly captures the patterns in the original traces yet makes the experiment iteration feasible.

The PUT and GET requests in the AMStraces are mapped to the PUT (compose-post) and GET (read-user-timeline and read-home-timeline) requests of the social networking application. The payload size of the PUT requests is also driven by the payload sizes from the traces. The call graphs of the GET and PUT requests in the social networking application capture the complexities of the GET and PUT requests in the AMS service.

## C.2 MLExp

In Table 8, we provide $9 5 ^ { t h }$ percentile of the job completion time in minutes. For 8 out of 11 job types, AutoScope achieves up to smaller P95 completion times than expert choices.

## D Microbenchmarking: Top-50 Parameters

Figure 8 gives the top-50 parameters used in Table 6 and Figure 5. The figure also indicates the importance of tuning the application (30 out of top-50) and Kubernetes parameters

![](images/cc7b63a11c8fb4d68edb6ac2f5ae6e8448b912f155efc53368c26d4cd6545241.jpg)

Figure 7: Requests Per Minute (RPM) across the three clusters over a week. The figure shows a diurnal pattern with a significant reduction in traffic over the weekends.
<table><tr><td rowspan="2">Method</td><td colspan="10">P95 Job Completion Time in minutes</td></tr><tr><td>Select</td><td>Filter</td><td>Explode</td><td>Normalize</td><td>Stats</td><td>Extract</td><td>Dedup</td><td>Split</td><td>Sample</td><td>Debug</td><td>Eval</td></tr><tr><td>Default choices</td><td>58.39</td><td>29.16</td><td>31.78</td><td>6.72</td><td>5.96</td><td>3.71</td><td>6.96</td><td>2.96</td><td>11.56</td><td>10.76</td><td>7.64</td></tr><tr><td>Expert choices</td><td>17.36</td><td>7.65</td><td>9.9</td><td>2.68</td><td>5.48</td><td>1.75</td><td>9.04</td><td>3.13</td><td>4.38</td><td>4.60</td><td>3.55</td></tr><tr><td>Bluefincluster, type, size</td><td>13.47</td><td>6.33</td><td>12.38</td><td>2.49</td><td>3.92</td><td>2.29</td><td>3.56</td><td>3.69</td><td>3.43</td><td>3.13</td><td>2.11</td></tr><tr><td>AutoScope</td><td>11.45</td><td>7.05</td><td>10.56</td><td>1.85</td><td>3.12</td><td>2.35</td><td>5.14</td><td>3.14</td><td>3.15</td><td>3.94</td><td>2.09</td></tr></table>

Table 8: P95 Job completion times for various job types submitted to 2 MLExp clusters over 1 week of evaluation.

(20 out of top-50) jointly as they are both critical to the application’s performance. We can also see a mixture of numerical

and categorical parameters among the top 50 parameters.

![](images/754d8426c676a91346c79211b092aa0db74f5a898724ba87480e3366b3907e14.jpg)  
Figure 8: Top 50 parameters selected by the micro-benchmarking strategy in Section 6, and the maximum absolute relative difference in P95 latencies observed by perturbing each of the 50 parameters one at a time w.r.t. a fixed baseline.