![](images/44d1ee99eb489e9a2b0ffb4dcf22066d83a0a6bf511fe7de70c236d589a159ab.jpg)

# Finding Adversarial Inputs for Heuristics using Multi-level Optimization

Pooria Namyar, Microsoft and University of Southern California; Behnaz Arzani   
and Ryan Beckett, Microsoft; Santiago Segarra, Microsoft and Rice University; Himanshu Raj and Umesh Krishnaswamy, Microsoft; Ramesh Govindan, University of Southern California; Srikanth Kandula, Microsoft https://www.usenix.org/conference/nsdi24/presentation/namyar-finding

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA

978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# Finding Adversarial Inputs for Heuristics using Multi-level Optimization

Pooria Namyar<sup>†‡</sup>, Behnaz Arzani<sup>†</sup>, Ryan Beckett<sup>†</sup>, Santiago Segarra<sup>†⋆</sup>,

Himanshu Raj<sup>†</sup>, Umesh Krishnaswamy<sup>†</sup>, Ramesh Govindan<sup>‡</sup>, Srikanth Kandula<sup>†</sup>

<sup>†</sup>Microsoft, <sup>‡</sup>University of Southern California, <sup>⋆</sup>Rice University

Abstract– Production systems use heuristics because they are faster or scale better than their optimal counterparts. Yet, practitioners are often unaware of the performance gap between a heuristic and the optimum or between two heuristics in realistic scenarios. MetaOpt is a system that helps analyze these heuristics. Users specify the heuristic and the optimal (or another heuristic) as input, and MetaOpt encodes these efficiently for a solver to find performance gaps and their corresponding adversarial inputs. Its suite of built-in opti mizations helps it scale to practical problem sizes. We used MetaOpt to analyze heuristics from three domains (traffic engineering, vector bin packing, and packet scheduling). We found a production traffic engineering heuristic can require 30% more capacity than the optimal in realistic cases. We modified the heuristic based on the patterns in the adversarial inputs MetaOpt discovered and reduced the performance gap by 12.5×. We examined adversarial inputs to a vector bin packing heuristic and proved a new lower bound on its performance.

## 1 Introduction

Many solutions to network and systems problems are heuristic approximations to potentially intractable optimal algorithms [3, 20, 35, 38, 39, 53, 57, 58, 76]. These heuristics are often faster or scale better than their optimal counterparts. However, operators often do not fully understand how these heuristics will behave with new and untested inputs or how far from the optimal their results may drift in realistic use.

For example, Microsoft uses a heuristic, demand pinning (DP), on its wide-area network [46, 56]. It routes small demands (i.e., demands ≤ a threshold) through their shortest path and uses a more computationally complex optimization to route the rest [38] (DP reduces the number of demands the optimization routes and completes faster). In Fig. 1, we show an example where DP allocates 40% less demand than the optimal routing. With this gap, Microsoft may have to either over-provision its network by 40%, delay 40%, or drop 40% of its customers’ demands! Note that the 40% gap is a lower bound, and the worst-case gap can be higher.

We often do not understand the potential impact of such heuristics at scale: Does their gap depend on the problem size? Which inputs make them perform poorly? Are there realistic scenarios that they struggle with? We ask if we can develop techniques to analyze heuristics and answer such questions.

As a first step towards this goal, we have developed

<table><tr><td rowspan="7">100 100 7 2 3 V 50 50 50 4 5 &gt;</td><td colspan="2">Demand</td><td>DP (thresh = 50)</td><td>OPT</td><td></td></tr><tr><td>src-dest</td><td>value</td><td>path value</td><td>path</td><td>value</td></tr><tr><td>1-3</td><td>50</td><td>1-2-3 50</td><td>1-4-5-3</td><td>50</td></tr><tr><td>1-2</td><td>100</td><td>1-2 50</td><td>1-2</td><td>100</td></tr><tr><td>2-3</td><td>100</td><td>2-3 50</td><td>2-3</td><td>100</td></tr><tr><td></td><td></td><td>Total DP 150</td><td>Total OPT</td><td>250</td></tr></table>

FIGURE 1: Suboptimal performance of DP. (left) Topology with unidirectional links. (right) A set of demands and their flow allocations using the DP heuristic and the optimal (H<sup>′</sup>) solution. DP first sends the demands at or below the threshold (50) over their shortest paths and then optimally routes the remaining demands.

MetaOpt, a system that allows users to automatically discover the performance gap between a heuristic H and any other function H<sup>′</sup> for much larger problem sizes than in Fig. 1. MetaOpt also returns the adversarial inputs to these functions that cause large performance gaps. Users can use MetaOpt to (a) understand the performance gap of H relative to the optimal or to another heuristic; and (b) examine adversarial inputs to provide performance bounds on H or to modify H to improve its performance gap (§2).

In many problem domains, such as traffic engineering [38, 39, 46, 58], vector bin packing [35, 60], and packet scheduling [5, 64, 74], we can specify both H<sup>′</sup> and H either as an optimization (with an objective and several constraints) or as a feasibility problem (with a set of constraints). Then, we can model the problem of finding large performance gaps between H and H<sup>′</sup> in the language of optimization theory:

$$
\underset { \mathrm { s . t . \ i n p u t { \mathscr { L } } \in C o n s t r a i n e d S e t } } { \arg \operatorname* { m a x } } \ \mathsf { H } ^ { \prime } ( \mathcal { T } ) - \mathsf { H } ( \mathcal { T } ) ,\tag{1}
$$

where H() and ${ \sf H ^ { \prime } ( \tau ) }$ take I as input and solve the corresponding algorithms. ConstrainedSet specifies a set of constraints that limit the set of values I can take.

In theory, we could throw this model at a solver [16, 36] and find performance gaps, but existing solvers do not support these optimizations. This model is an instance of a bi-level optimization [15] (with connections to Stackelberg games [23], see §6), and practitioners have to rewrite them into singlelevel optimizations before using a solver [15]. Rewriting a bi-level optimization into a single-level one by hand is tedious and can lead to poor performance if done incorrectly.

MetaOpt abstracts away this complexity and only asks users to specify H<sup>′</sup> and H (§3). It also provides helper functions to make it easier to specify H<sup>′</sup> and H. These functions are especially useful for constructs (e.g., conditionals, randomization) that are harder to express as optimization constraints.

Under the hood, MetaOpt performs rewrites automatically and supports multiple solvers (Gurobi [36] and Zen [16]). We add three techniques to scale MetaOpt to large problems (e.g., large topologies and demands for traffic engineering). First, since many rewrites can introduce non-linearities, we carefully select which part of the input to rewrite. Second, we introduce a new rewriting technique (Quantized Primal-Dual) that allows MetaOpt to trade-off between scale and optimality. Third, we design a new partitioning technique for graph-based problems to improve MetaOpts scalability further.

We show the versatility of MetaOpt<sup>1</sup> by using it to study several heuristics in traffic engineering [38, 39, 46, 58], vector bin packing [35, 60], and packet scheduling [5, 64, 74]. We have applied MetaOpt to (a) study performance gaps of these heuristics, (b) analyze adversarial inputs to prove properties, and (c) devise and evaluate new heuristics (see Table 1):

• DP can allocate 33% less demand compared to the optimal in large topologies. We analyzed adversarial inputs MetaOpt found and designed modified-DP which reduced this gap by an order of magnitude.

• We show for the first time that a two-dimensional vector bin packing heuristic FFDSum can require at least twice as many bins as the optimal across all problem sizes.

• A recently proposed programmable packet scheduler, SP-PIFO [64], an approximation of PIFO [64], can delay the highest priority packet by at least 3× relative to PIFO.

## 2 Heuristic Analysis at a Glance

Network and systems designers use heuristics when the optimum is too expensive to compute at relevant problem scales. We use examples of heuristics to motivate the types of analyses designers might wish to perform and describe how MetaOpt can aid these analyses.

## 2.1 Heuristics and their Importance

We describe heuristics from traffic engineering, cluster resource allocation, and switch packet scheduling.

Traffic engineering (TE). There are many techniques to scale TE solutions to large networks/demands (see §A.2 for details):

Demand Pinning (DP) [46,56] is a heuristic that Microsoft uses in production. It pre-allocates flows along the shortest path for any node pair with demand smaller than a threshold T<sub>d</sub> and uses the SWAN [38] optimizer on the rest. When many demands are small, this can result in substantial speedup.

Partitioned Optimization Problems (POP) [58] divides node pairs (and their demands) uniformly at random into partitions. It then assigns each partition an equal share of the edge capacities and solves the original problem (e.g., the SWAN LP optimization [38]) once per partition. POP is faster than SWAN because it can solve each LP sub-problem much faster than the original [22] and can do so in parallel.

Vector bin packing (VBP). Production deployments use VBP to allocate resources in clusters efficiently [2, 35, 37, 53, 68]. One version of VBP takes a set of balls and bins with specific sizes and multiple dimensions (e.g., memory, CPU, GPU [32, 48, 69]) and tries to pack the balls into the fewest number of bins. The optimal algorithm for this version is APX-hard [71]. Instead, many practitioners use a heuristic, first fit decreasing (FFD), which is greedy and iterative. At each step, FFD picks the unassigned ball with the largest weight and places it in the first bin that fits (has enough capacity). Prior works propose different ways to weigh the balls [35, 37, 53, 60, 66, 67, 72]. One variant, FFDSum, uses the sum across all dimensions as the weight of a ball.

Packet scheduling [5, 74]. Push-In-First-Out (PIFO [64]) queuing is a scheduling primitive that enables various packet scheduling algorithms for programmable switches. SP-PIFO [5] uses n priority FIFO queues to approximate PIFO and presents a heuristic we can implement at line rate. In SP-PIFO, each queue has a priority (usually equal to the priority of the last packet in it). A queue only admits a new packet if its priority is higher than the packet’s priority. The algorithm scans queues from lowest to highest priority and places the new packet in the first queue that accepts it. SP-PIFO updates all queue priorities if no queue admits the packet.

Performance Analyses. Often, heuristic designers wish to answer questions such as:

• How far is my heuristic from the optimum?

• What inputs cause my heuristic’s performance to degrade at practical problem instances?

• How can I redesign my heuristic to improve its performance?

• How can I compare the performance of two heuristics?

• Can I prove lower bounds on a heuristic’s performance relative to another standard algorithm?

## 2.2 MetaOpt, a Heuristic Analyzer

MetaOpt is a heuristic analyzer that can help designers answer these questions. It finds (a) the performance gap between a given H() and an alternative H<sup>′</sup>() (where H<sup>′</sup>() can be the optimal solution) and (b) the adversarial inputs to H() that cause the performance gap. The performance of a heuristic measures its solution quality. Users decide what performance metric to use; for example, they can define the performance as the total flow that the heuristic admits in TE or the average packet delay in packet scheduling. The performance gap is the difference between the performance of H() and H<sup>′</sup>(). MetaOpt can analyze a broad set of well-defined heuristics (see §3). We discuss its limitations in §5.

## 2.3 Using MetaOpt to Analyze Heuristics

Heuristic designers can use MetaOpt to answer the questions we presented in §2.1. They can use MetaOpt in two ways:

<table><tr><td></td><td>MetaOpt finds performance gaps</td><td>MetaOpt helps prove properties</td><td>MetaOpt helps modify heuristics</td></tr><tr><td>TE</td><td>DP and POP can be 33.9% and 20% less efficient than optimal. MetaOpt finds realistic demands with strong locality that produce the same gap.</td><td></td><td>Modified-DP (which we designed with MetaOpt&#x27;s help) has an order of magnitude lower gap than DP. We cannot improve the gap by running DP and POP in parallel.</td></tr><tr><td>VBP</td><td>MetaOpt finds tighter performance gaps under realistic constraints. It also finds the same examples which took theoreticians decades to find and prove a tight bound for 1d-FFD.</td><td>MetaOpt helped prove a tighter ap- proximation ratio for 2-d FFDSum than previously known [60].</td><td></td></tr><tr><td>PIFO</td><td>MetaOpt finds SP-PIFO can delay the highest priority packet by 3×, and also finds inputs where AIFO incurs 6× more priority inversion than SP-PIFO.</td><td>MetaOpt helped prove a new lay of SP-PIFO.</td><td>Modified-SP-PIFO (which MetaOpt helped de- bound on the weighted average de-sign) has 2.5× lower weighted average packet delay.</td></tr><tr><td colspan="4">TABLE 1: MetaOpt (1) finds the performance gap between the heuristic and optimal; (2) helps prove various properties about the heuristic; and (3) helps modify them to improve their performance.</td></tr></table>

(a) to find performance gaps and (b) to prove properties or improve heuristics based on the adversarial inputs it finds. We next describe the results we obtained by applying MetaOpt to the heuristics in §2.1. We present more details and other results in §4. These use cases are not the only way operators can use MetaOpt, but they demonstrate its versatility (see §8).

Finding performance gaps. We show how MetaOpt helps find performance gaps in TE and packet scheduling.

Performance gaps in traffic engineering. We use MetaOpt to find the performance gaps for DP and POP, where H<sup>′</sup>() is the optimal multi-commodity flow algorithm (§A.1). We measure the performance gap as the difference between the heuristic’s and the optimal’s total flow, normalized by the total network capacity. The performance gap is a lower bound on the optimality gap, the worst-case gap between the two.

We find DP and POP incur 33.9% and 20% relative performance gaps on a large topology (Cogentco, §4). This means there exists (and we can find) adversarial traffic demands that cause DP to use at least 33.9% more capacity than optimal. Network operators that use DP may need to over-provision the network by that much to satisfy this demand.

MetaOpt, by default, searches for adversarial inputs among all possible demands. We can constrain MetaOpt to search over realistic demands. These are sparse and exhibit strong locality, which means few node pairs that are close to each other exchange most of the traffic [3]. When we run MetaOpt with these constraints, the gap for POP and DP remains almost the same as before, but the discovered adversarial demands exhibit stronger locality and are sparser (i.e., the adversarial demands that MetaOpt finds becomes more realistic).

Performance gaps in packet scheduling. We compare SP-PIFO to PIFO. We compute and compare the priorityweighted average packet delay (§4) between the two algorithms, which penalizes them if they increase the delay of high-priority packets. MetaOpt shows there exists an input packet sequence where SP-PIFO is 3× worse than PIFO.

We also use MetaOpt to compare SP-PIFO and AIFO [74] (two heuristics). AIFO emulates PIFO through a single FIFO queue and replaces H() in this scenario. MetaOpt finds inputs for which AIFO incurs 6× more priority inversions than SP-PIFO. Such analyses can help designers weigh performance trade-offs against switch resource usage.

Proving properties of and improving heuristics. MetaOpt discovers performance gaps and the corresponding adversarial inputs. We show how to prove performance bounds for these heuristics or to improve them in several cases<sup>2</sup>. These require the user to analyze the inputs further to see if they share a common pattern (see §B.2 for an example).

A new bound for vector bin-packing. VBP heuristics try to minimize the number of bins they use. Theoreticians prove bounds on their approximation ratio: the worst-case ratio of the number of bins the heuristic uses compared to the optimal over any input. Recent work [60] showed 2-dimensional FFD-Sum asymptotically approaches an approximation ratio of 2 (where the optimal uses nearly infinite bins). We prove (§4) that the approximation ratio is always at least 2 — even when the optimal requires a finite number of bins!

A new bound and a better heuristicforpacket scheduling. We analyzed adversarial inputs MetaOpt found for SP-PIFO and proved a lower bound on its priority-weighted average delay relative to PIFO. The bound is a function of the priority range and the number of packets.

Adversarial inputs to SP-PIFO trigger priority inversions, which means they cause SP-PIFO to enqueue high-priority packets behind low-priority ones. We tested a Modified-SP-PIFO that splits queues into groups; it assigns each group a priority range and runs SP-PIFO on each group independently. This modification reduces the possibility of packets with vastly different priorities interfering with each other and causing priority inversions. Modified-SP-PIFO reduces the performance gap of SP-PIFO by 2.5×. Users should weigh the trade-off between the improved performance gap, the memory allocation, and the impact on ongoing traffic to decide if they should deploy Modified-SP-PIFO.

![](images/b2a0b7c909eef92fab4c3c95337aaffdf306d6370a5298f5f42c0e801db47b46.jpg)

FIGURE 2: MetaOpt’s workflow involves four steps; (1) User encodes H and H<sup>′</sup> §3.2, (2) MetaOpt automatically applies rewrites to obtain a single-level optimization §3.3, (3) it partitions the problem into smaller subproblems to achieve scalability §3.5, (4) MetaOpt feeds the resulting optimizations into existing solvers [36, 55] and finds large performance gaps.
<table><tr><td colspan="4"></td></tr><tr><td>Optimal</td><td>Heur.</td><td>Formul.</td><td>Rewrite</td></tr><tr><td rowspan="2">OptMaxFlow</td><td>POP</td><td>Convex(Random) §A.3</td><td>KKT/PD</td></tr><tr><td>DP</td><td>Convex(Conditional) §A.3</td><td>KKT/PD</td></tr><tr><td>VBP MILP</td><td>FFD</td><td>NonConv.(Greedy) §B.1</td><td>Feasibility</td></tr><tr><td rowspan="2">PIFO MILP</td><td>SP-PIFO</td><td>NonConv.(Priority) §C.1</td><td>Feasibility</td></tr><tr><td>AIFO</td><td>NonConv.(Admission) §C.2</td><td>Feasibility</td></tr></table>

TABLE 2: Overview of the five heuristics we explored in this paper. We cover how to formulate the heuristics as optimizations in the appendix and discuss their rewrites as constraints in §3.3.

Improving traffic engineering heuristics. We found that DP performs poorly when small demands traverse long paths. We used MetaOpt to analyze a Modified-DP, which routes demands on their shortest paths if the shortest path is less than k hops and the demand is less than $T _ { d }$ . This simple change reduced the performance gap by an order of magnitude. Modified-DP presents a trade-off between the speed and the performance gap of the heuristic. Users can control this tradeoff through k and $T _ { d }$ . MetaOpt can guide users in choosing these values by quantifying each choice’s performance gap.

## 3 MetaOpt Design

Our goal is to build a widely applicable system that finds large performance gaps between H and H<sup>′</sup>quickly and at scale.

## 3.1 MetaOpt Approach

This is a hard problem when H and H<sup>′</sup> are arbitrary algorithms, but we observe that we can formulate many heuristics in networks and systems as:

Convex optimization problems in which the heuristic seeks to optimize an objective subject to a collection of constraints. DP and POP fall into this category: DP solves optimization for large demands, and POP solves optimization for each partition.

Feasibility problems in which the heuristic searches for a solution that satisfies a collection of constraints. FFDSum and SP-PIFO fall into this category: FFDSum packs balls into bins subject to weight and capacity constraints, and SP-PIFO places packets into the queues based on their priorities.

We can find the performance gap between any H<sup>′</sup> and H through a bi-level or meta optimization (hence MetaOpt) as long as H falls in one of these two classes. We do not need convexity for H<sup>′</sup> — we need it to be either an optimization or

![](images/b7169cae29d4417818e2799d6d4892dcf6e0a54433313990e249b92d8ad8cfa8.jpg)  
FIGURE 3: Rewrite using KKT in an example where we find a rectangle’s optimal width w and length ℓ such that its perimeter is $\geq P .$ . The inner variables are w and ℓ. The right panel shows the feasibility problem using the KKT theorem. Equations with λ variables correspond to first-order derivatives of inequality constraints in the original problem. P is a variable of the outer optimization but is treated as a constant in the inner problem.

a feasibility problem. We model the problem $\mathbf { a s } ^ { 3 }$   
argmax H<sup>′</sup>(I) − H(I) (leader problem)   
I   
s.t. I ∈ ConstrainedSet (input constraints)   
H<sup>′</sup>(I) = max H<sup>′</sup>\_Objective(f<sup>′</sup>,I) (optimal)   
f<sup>′</sup>∈F<sup>′</sup>   
H(I) = max H\_Objective(f,I) (heuristic) (2   
f∈F

(2)

where the leader or outer optimization maximizes the difference between the two functions $( i . e . ,$ , the performance gap) over a space of possible inputs I. This leader problem is subject tofollower or inner problems $( \mathsf { H } ^ { \prime }$ and H). We model the performance of H’ on input I through H’\_Objective. This function decides the values for the variables $\mathbf { f ^ { \prime } } ,$ , internally encodes problem constraints, and computes the overall performance of H<sup>′</sup>. H’\_Objective treats the outer problem’s variables, I, as input and constant. We define H\_Objective the same way.

Bi-level Optimization: A Brief Primer. Modern solvers do not directly support the style of bi-level optimizations we described in Equation 2 [36]. To solve these, users need to rewrite the bi-level optimization as a single-level optimization [15]. These rewrites convert an optimization problem into a set of feasibility constraints: if the inner problems are both optimizations, the rewrites will replace both H<sup>′</sup>() and H() with a set of feasibility constraints in the outer optimization. The resulting formulation is a single-level optimization that modern solvers [16, 36] can attempt to solve.

Fig. 3 shows an example of an inner problem and the corresponding rewrite. This somewhat contrived example finds a rectangle’s optimal length and width subject to some constraints (the outer problem may want to optimize P). The rewrite uses the Karush–Kuhn–Tucker (KKT) theorem [22] and converts convex optimizations with at least one strictly feasible point [22] into feasibility problems. The theorem states any point that solves the new problem matches the solution of the original. We describe another technique in §3.4, which exploits the Primal-Dual theorem [22]. Both of these rewriting techniques produce a single-level optimization equivalent to the bi-level formulation if the inner problems are convex [15]. The problem MetaOpt solves has properties that allow us to reduce the overhead of these rewrites (see §3.3).

![](images/2a91329dfef1494a66726e0fa5eb0501412773e949086e17e6aa2fee37441a4a.jpg)  
FIGURE 4: Modeling DP in MetaOpt. (see Table A.1 for notation)

## 3.2 MetaOpt: The User View

Inputs. MetaOpt could have asked the user to input the singlelevel formulation, which can be hard and error-prone. The rewritten single-level formulation can have an order ofmagnitude more constraints than the original bi-level formulation (§4) and is hard to optimize for practitioners who do not understand bi-level optimizations.

MetaOpt simply lets the user input H and H<sup>′</sup> (Fig. 2). It then automatically produces a single-level formulation, optimizes the rewrites, feeds these into a solver of the user’s choice (MetaOpt currently supports Gurobi [36] and Zen [16]), and produces performance gaps and adversarial inputs.

How to specify H or H<sup>′</sup>. It can be hard to describe H or H<sup>′</sup> in the optimization language. When we modeled problems in MetaOpt, we observed certain constructs are common across many heuristics. We encode these as helper functions to make it easier for users less familiar with optimization theory to model their heuristics. The set of helper functions is not complete (there may be constraints for which we have not devised a corresponding helper function) but the interface is extensible and we can add new functions as needed.

For instance, a user who wants to compare the performance of DP and the optimal TE multi-commodity flow would have to specify the formulation of both of these algorithms. Standard textbooks describe the former [17], so we focus on the latter. DP involves a conditional (an if statement on the left of Fig. 4) where the outcome is determined based on the demands. These demand values are variables of the outer problem and unknown apriori, which means we need to determine the outcome of these conditionals as part of the optimization and model them as convex constraints.

We can use the big-M method [22] (§A.3) to convert this if statement into constraints optimization solvers support. MetaOpt provides a helper function, ForceToZeroIfLeq (see Fig. 4), to help users do this conversion. This level of indirection makes it easier for the user to specify DP and also gives MetaOpt the flexibility to optimize or change the formulations when needed. For example, the big-M method causes numerical instability in larger problems, and MetaOpt uses an alternate method to convert it to constraints (see §A.3).

![](images/085e271239fb01939dcce3b3da3575cf3d61b263271965fdb2a7338ff2d0f642.jpg)  
FIGURE 5: MetaOpt automatically converts the bi-level problem to a single-level optimization. It supports any follower, which either (1) is a convex optimization; (2) is a feasibility problem; or (3) has an objective that aligns with the outer problem.

Our helper functions (§D, Table A.8) codify common design patterns and help specify constraints across a diverse set of problems. We show how to use and combine them to model other heuristics, such as, FFD, which involves greedy decisions, and SP-PIFO, which involves dynamic priority updates. These helper functions encode succinct and readable models.

## 3.3 Automatic Rewrites

MetaOpt produces a bi-level optimization from H<sup>′</sup> and H (Equation 2) and then automatically rewrites it. While the underlying theory behind rewrites is well-known [15], to our knowledge, there are no automated rewriters, and the process has required human intervention until now. We need to be careful when we automate rewrites. For example, one challenge is modeling non-linear constraints that involve the multiplication of variables. In the Primal-Dual rewrite (§3.4), the constraints in the dual depend on the type of optimization (maximization or minimization) and whether the corresponding primal variable is unconstrained, positive, or negative [22].

We have developed automatic rewrite techniques for KKT, Primal-Dual, and a new variant of the latter (i.e., Quantized Primal-Dual §3.4). Users can choose which rewrite they use.

MetaOpt does not naïvely rewrite the bi-level formulation and only rewrites the inner problems if necessary. We call this technique selective rewriting. It avoids rewriting in two cases (Fig. 5): when the inner problem is a feasibility problem or when it is “aligned”. In these cases, we can directly merge the inner problem’s constraints into the outer problem and remove its objective if they have one.

An aligned innerproblem is one where optimizing the outer problem’s objective directly or indirectly optimizes the inner problem as well. We observe that the objective of MetaOpt is such that one of H<sup>′</sup> or H is always aligned with the outer problem. The outer problem maximizes H<sup>′</sup> and minimizes H to maximize the gap. This aligns with H<sup>′</sup> if H<sup>′</sup> is a maximization problem and with H when H is a minimization (both H and H<sup>′</sup> solve the same problem, so they are either both maximizations or both minimizations).

For all other instances, we need to rewrite the inner problem. MetaOpt currently rewrites an inner problem only if it is an unaligned convex optimization. KKT and Primal-Dual apply to these cases. MetaOpt also supports unaligned non-convex inner problems that can be written as a feasibility problem (e.g.,SP-PIFO and FFD). See $\ S 5$ for other extensions.

![](images/7d22a4cc8169fc1c417d051ccb7d9739e56e84712bdd32ebfa1d2570772c9f91.jpg)  
FIGURE 6: Left shows rewrite using primal-dual theorem. It has fewer constraints and different multiplicative terms $( P \lambda$ versus $\begin{array} { r } { \lambda ( w + \ell - \frac { P } { 2 } ) } \end{array}$ in the KKT rewrite). On the right, we show how to quantize the parameters of the outer problem (P). The QPD rewrite no longer has any multiplicative terms since we can linearize the multiplication of binary $( x _ { j } )$ and continuous vari ables (λ). The quadratic terms $( e . g . , w ^ { 2 } )$ is due to the quadratic objective of the original problem. $L _ { j } \mathrm { s }$ are constants.

With all this, MetaOpt generates a single-level formulation that is equivalent to the bi-level optimization, preserves the theoretical properties, and scales well.

## 3.4 The Quantized Primal-Dual Rewrite

The KKT rewrite does not scale beyond small problems. It introduces multiplicative terms (pink highlighted constraint in Fig. 3) that commodity solvers support (special ordered sets in Gurobi [36] and disjunctions in Z3 [55]). However, these constraints with multiplicative terms slow down the solvers and dictate their latency.

A similar observation holds for the Primal-Dual rewrite [15]. It uses the strong duality theorem [22] to convert an optimization into a feasibility problem. According to this theorem, any feasible point of a convex problem is optimal iff the primal objective at that point is the same as the dual. Therefore, the Primal-Dual rewrite contains a constraint that ensures the primal and dual objectives are equal in addition to the primal and the dual constraints. Fig. 6 (left) shows the Primal-Dual rewrite for the optimization in Fig. 3. This rewrite can generally result in non-linear constraints that impact the scalability.

To scale, we have developed a technique called Quantized Primal-Dual (QPD) that converts the Primal-Dual rewrite into a simpler problem (see Fig. 6). In QPD, we replace the input $P$ with $\Sigma _ { j = 1 } ^ { Q } L _ { j } x _ { j }$ where $L _ { j } \mathbf { s }$ are constants we choose a priori and $x _ { j } \mathrm { s }$ are binary variables. We require $\Sigma _ { j } x _ { j } \leq 1 .$ which means the outer problem has to pick one of the $Q + 1$ values $( 0 , L _ { 1 } , \ldots , L _ { Q } )$ for P. We only need to quantize the leader’s variables that appear in the multiplicative terms of the Primal-Dual rewrite. The inner problem is still optimal under this rewrite, but we trade off the optimality of the outer problem for speed by quantizing the input space.

![](images/85e5c2dabd796f4b3f7f2a82da2a7f1beeae216b1f91d191289deba20e2ac6d9.jpg)  
FIGURE 7: Partitioning in MetaOpt. We first find the demands that maximize the gap between H<sup>′</sup> and H in each cluster. We then fix the demands within each cluster and, one by one, find the demands between pairs of clusters that increase the gap.

Two challenges remain: (a) determining the number of quanta and (b) picking the values $( L _ { j } )$ . Using more quanta leads to more integer variables, slowing down the solver. Using fewer quanta results in lower-quality adversaries as we will limit the input to only a few pre-selected values.

Since QPD rewrites are much faster to solve than the other rewrites, we can sweep multiple quanta choices and pick the best. We use the exact KKT rewrite on smaller problems to find good candidates. We observe empirically that adversarial inputs occur at so-called extreme points. For example, the worst-case demands have either 0 or the maximum possible value in ${ \mathsf { P O P } } ^ { 4 }$ . Although we do not have a formal proof, we conjecture that the intuition behind these observations is similar to the intuition behind the simplex theorem [18].

We evaluate how these rewrites impact the scalability and investigate the approximation gap of QPD in §4.

## 3.5 Partitioning to Scale MetaOpt

We have found it necessary to use more aggressive scaling techniques to analyze problem instances at practical scales, such as TE heuristics for realistic topologies and demands. One such technique is partitioning. We can partition any problem, but we show the key steps in Fig. 7 for the TE heuristics where the problem has an intrinsic graph structure.

<table><tr><td>Topology</td><td>#Nodes</td><td>#Edges</td><td>#Part.</td><td>DP</td><td>POP</td></tr><tr><td>Cogentco</td><td>197</td><td>486</td><td>10</td><td>33.9%</td><td>20.76%</td></tr><tr><td>Uninett2010</td><td>74</td><td>202</td><td>8</td><td>28.4%</td><td>20.15%</td></tr><tr><td>Abilene [65]</td><td>10</td><td>26</td><td>一</td><td>12.69%</td><td>17.31%</td></tr><tr><td>B4 [39]</td><td>12</td><td>38</td><td>一</td><td>13.16%</td><td>17.89%</td></tr><tr><td>SWAN [38]</td><td>8</td><td>24</td><td>一</td><td>2.29%</td><td>22.08%</td></tr></table>

TABLE 3: Details of the topologies used in §4.1 and discovered gap.

First, we partition nodes in the underlying network graph into clusters and solve the rewritten single-level optimization on each cluster in parallel. In this step, we only consider the intra-cluster demands (the diagonal pink blocks in Fig. 7).

We then freeze the demands from the last step and find the demands between pairs of clusters that worsen the gap by solving the rewritten problem on each pair. This step iteratively fills the blue blocks of the demand matrix in Fig. 7.

We can parallelize the second step between cluster pairs with little overlap and produce an overall demand by adding the values MetaOpt discovers after invoking each optimization. This method speeds up MetaOpt because each individual optimization, whether per cluster or per cluster pair, is much smaller than the overall problem.

We empirically find this partitioning approach consistently discovers inputs with large performance gaps. This is because more than one adversarial input exists, and our partitioning method does not bias against them. For example, the adversarial inputs for DP follow a common pattern where demands between distant nodes are just below the threshold. For such inputs, the heuristic wastes the capacity of many links by routing the demands on their shortest paths. In contrast, the optimal routing allocates those link capacities to multiple demands between nearby nodes. Our partitioning method still allows MetaOpt to find many inputs with this pattern.

## 4 Evaluation

We apply MetaOpt to traffic engineering, vector bin packing, and packet scheduling heuristics to show its generality. MetaOpt helped us quantify and understand the performance gaps of heuristics, prove theoretical properties, and design heuristics with lower performance gaps. Table 1 summarizes our findings. We also show the importance of our optimizations in MetaOpt and quantify its speed and scalability.

Implementation. Our prototype is in C# and uses Gurobi v9.5.2 [36]. We also have a port that uses Z3 [55]. To partition the graph, we adapt the previous code [3, 25] for spectral clustering [59] and FM partitioning [19, 24] and report results for different cluster numbers and clustering techniques.

## 4.1 Heuristics for WAN Traffic Engineering

In this section, we (a) obtain performance gaps for DP and POP with respect to the optimal max-flow algorithm and (b) devise modified versions of these heuristics based on our analysis of their adversarial patterns.

<table><tr><td>Heu</td><td>Additional Constraints on I</td><td>Density</td><td>Gap</td></tr><tr><td rowspan="2">DP</td><td></td><td>54.06%</td><td>33.9%</td></tr><tr><td>locality (distance of large demands ≤ 4)</td><td>12.03%</td><td>33.4%</td></tr><tr><td rowspan="2">POP</td><td></td><td>16.14%</td><td>20.76%</td></tr><tr><td>locality (distance of large demands ≤ 4)</td><td>4.74%</td><td>20.70%</td></tr></table>

(a) Impact of adding locality constraints on gap and density.

![](images/93c0c8104244b32838e6708c77a3de6330b64861ec5103c7fbb85b5c60550c27.jpg)  
(b) Impact of adding locality constraints on DP

![](images/bae8f62c69e7011100003971d695495044581d49cf6fbdfeb414a5ed427c228d.jpg)  
(c) Impact of adding locality constraints on POP  
FIGURE 8: Using MetaOpt to find practical adversarial inputs on Cogentco. We can find more local and sparser adversarial inputs by constraining the input space.

Experiment Setup. We use K-shortest paths [73] to find the paths between node pairs (= 4 if unspecified). We constrain the demands to be below a maximum value (half the average link capacity if unspecified) to ensure they are realistic and a single demand does not create a bottleneck. For DP, we vary the demand pinning threshold (=5% of average link capacity if unspecified). For POP, we vary the number of partitions (=2 if unspecified) and report the average gap over 5 random trials (see §A.3). We report runtimes on an AMD Opteron 2.4GHz CPU (6234) with 24 cores and 64GB of memory and use all available threads (unless mentioned otherwise). We timeout each optimization after 20 minutes.

Topologies. We use two large topologies from [1] and three public production topologies [38, 39, 65] (Table 3).

Metrics. We normalize the performance gap by the sum of the link capacities so we can compare across different scales.

Finding performance gaps. We compare DP and POP to the optimal max-flow on topologies that range from 8 to nearly 200 nodes (Table 3). We use the QPD rewrite (§3.4) and partitioning (§3.5) for most experiments but do not need the partitioning technique for small topologies (SWAN, B4, and Abilene). DP’s performance gap ranges from 2% to over 33%. POP also exhibits a large performance gap (up to 22%).

These performance gaps are over any possible input demand. We can also use MetaOpt to obtain performance gaps on realistic inputs. Production demands are sparse and exhibit strong locality [3]. We can express these properties in MetaOpt through constraints on the input space (I in Equation 2). The gaps for DP and POP on those inputs are only slighly lower than in the unconstrained case, but we find adversarial demands that are sparser and more local (Fig. 8).

![](images/545c1df4e953b37862e46bcfa0a3b97553033206c53435457163435c4c843fcc.jpg)

(a) Gap vs. the threshold value for DP.  
![](images/997fefe0a867d2f35ee60fe8e80b6da3642679776cbad963b4f281d47aad13bd.jpg)  
(b) Gap vs. connectivity.  
FIGURE 9: DP’s performance gap increases with the threshold and decreases with the connectivity.

Designing heuristics with lower performance gap. We can use the adversarial inputs from MetaOpt to design new heuristics or explore whether we can combine heuristics to improve their gap. We first describe how we identified patterns in the adversarial inputs of DP and POP and then show how we used these patterns to improve these heuristics’ performance gap.

Adversarial input patterns for DP. Intuitively, DP’s performance gap increases as we increase its threshold since the heuristic forces more demands on their shortest path. Yet, the gap grows faster on some topologies even though they have roughly the same #nodes, #edges, and diameter.

We used synthetic topologies to study DP. To create each topology, we start with a ring graph and then connect each node to a varying number of its nearest neighbors. The results (Fig. 9(b)) indicate that the performance gap grows with the (average) shortest path length (fewer connections across nearest neighbors = longer shortest paths). Intuitively, if the shortest path lengths are longer on average, DP will use the capacity on more edges to route the small demands. This reduces the available capacity to route the rest of the demands.

Adversarial input patternsfor POP. Since POP is a random heuristic, we search for inputs that maximize the expected gap. We approximate this expectation by an empirical average over n random partition samples. Then, we check whether the adversarial inputs can generalize by testing them on 100 other random instances. When MetaOpt uses a small number of samples to estimate the expected gap, the adversarial inputs overfit. We can improve its generalization by increasing the number of samples but at the cost of scalability. We find n = 5 permits scaling without overfitting (Fig. 10(a)).

POP’s performance gap increases as we increase the number of paritions because each partition (1) gets a smaller fraction of each edge’s capacity, and (2) has less information about the global state. We can reduce this gap by increasing the number of paths as it helps each partition better allocate the fragmented capacity.

![](images/22c61233922cdfbdd906d9d01a0a82f3cafdbfc661df543c4b099ed11420f968.jpg)  
(a) Gap vs. instances to approximate the expected value.

![](images/add9dcb3ba70c9eb2f28cb693cf98fe485273b36664e6c6c98f0c222c877a77d.jpg)  
(b) Gap vs. #paths and #partitions for avg POP.

FIGURE 10: $\mathsf { P O P s }$ performance gap when varying (a) #instances to approximate average and (b) #paths and #partitions.
<table><tr><td>Heuristic</td><td>Distance</td><td>Threshold wrt avg link cap</td></tr><tr><td>DP</td><td></td><td>0.1%</td></tr><tr><td rowspan="2">modified-DP</td><td> $\overline { { \le 6 } }$ </td><td>1% (10x)</td></tr><tr><td> $\leq 4$ </td><td>5% (50x)</td></tr></table>

(a) Maximum threshold such that discovered gap ∼ 5%.

![](images/7a7c54acdfb09fa547dea90b6ceb0fb8ccaa79e9d18b7bf1051c9b44e53088c7.jpg)  
(b) DP vs. modified-DP  
FIGURE 11: We propose modified-DP based on insights from MetaOpt. It only pins small demands between near nodes, is more resilient, and pins more demands with the same gap.

Modified-DP. DP has a higher performance gap when nodes have a larger average distance. We use this insight to modify DP and design a heuristic with a lower gap. Modified-DP only pins demands that are (a) smaller than a threshold and (b) between nodes less than k hops apart (user specifies k). This heuristic routes small demands between distant nodes optimally, leaving more capacity for other demands. Its gap is 12.5× smaller than DP for $T _ { d } = 1 \%$ and k = 4.

Increasing the distance threshold in modified-DP allows for better scalability by pinning more demands but at the cost of a higher performance gap. MetaOpt can help users adjust the parameter k based on their needs.

Modified-DP has another benefit. We can use a higher demand threshold (10 - 50×) and maintain the same gap as the original DP. We show this by using MetaOpt to compute the maximum threshold each method can admit while having a gap ≤ 5% (Fig. 11(a)). Operators can leverage this to pin more demands when small demands exhibit strong locality [3].

<table><tr><td>max #balls</td><td>ball size granularity</td><td> $\mathsf { F F D } ( \mathbb { Z } _ { \mathsf { M e t a O p t } } )$ </td></tr><tr><td>20</td><td>0.01×</td><td>8</td></tr><tr><td>20</td><td>0.05×</td><td>7</td></tr><tr><td>14</td><td>0.01×</td><td>7</td></tr></table>

TABLE 4: MetaOpt finds slightly tighter bounds when constraining the number and size of balls. For ${ \mathsf { O P T } } ( { \mathcal { T } } ) { = } { \mathbf { 6 } } ,$ , the tightest known theoretical bound for FFD [30] is 8. This assumes the input can have unlimited balls of any size.

<table><tr><td rowspan="2"> ${ \mathsf { O P T } } ( { \mathcal { T } } )$ </td><td colspan="2">MetaOpt</td><td colspan="2">theoretical bound [60]</td></tr><tr><td>#balls</td><td>approx ratio</td><td>#balls</td><td>approx ratio</td></tr><tr><td>2</td><td>6</td><td>2.0</td><td>4</td><td>1.0</td></tr><tr><td>3</td><td>9</td><td>2.0</td><td>12</td><td>1.33</td></tr><tr><td>4</td><td>12</td><td>2.0</td><td>24</td><td>1.5</td></tr><tr><td>5</td><td>15</td><td>2.0</td><td>40</td><td>1.6</td></tr></table>

TABLE 5: MetaOpt finds adversarial examples with tighter approx. ratio for 2d-FFD than the best known theoretical bound [60].

Meta-POP-DP. This meta-heuristic runs POP and DP in parallel and selects the best solution for each input. The two heuristics appear to have distinct adversarial inputs: DP underperforms when distant pairs have small demands, and POP when large demands that go through the same link end up in the same partition. We expected combining them would reduce the performance gap significantly compared to each one. But MetaOpt shows the new heuristic only improves the performance gap by 6% on the Cogentco topology. It finds inputs where small demands are between distant pairs (adversarial to DP) and large demands are between nearby nodes that end up in the same partition (adversarial to POP).

## 4.2 Heuristics for Vector Bin Packing

We use MetaOpt to (a) derive performance gaps that verify known results for FFD in one dimension and (b) prove a new property for FFD in 2 dimensions.

Finding performance gaps. Performance in FFD is measured by the number of bins required to fit a given number of balls. After decades of theoretical studies on 1d-FFD [14, 30, 43, 52], the work in [30] established the tight bound $\mathsf { F F D } ( \mathcal { T } ) \leq$ $\frac { 1 1 } { 9 } \mathsf { H } ^ { \prime } ( \mathscr { T } ) + \frac { 6 } { 9 }$ for any I (H<sup>′</sup> is the optimal). To prove tightness, the authors craft a careful example where $\mathsf { H } ^ { \prime } ( \mathcal { T } ) = 6$ bins and $\mathsf { F F D } ( \mathcal { T } ) = 8$ . MetaOpt found the same example when we constrained its inputs to $\mathsf { H } ^ { \prime } ( \mathcal { T } ) = 6$ and proved FFD needs 8 bins in the worst-case.

[30] assumes (1) I can have an unlimited number of balls and (2) the balls in I can have any size (even 0.00001cm<sup>3</sup>!). However, when packing jobs (balls) in machines (bins) [68], we often know a priori an upper bound on the number ofjobs or the quantization levels for resource requirements. We can incorporate such constraints and ensure MetaOpt finds practical performance gaps. As Table 4 shows, when we constrain the number of balls and the ball sizes, MetaOpt finds adver sarial inputs that produce a tighter bound compared to [30].

![](images/e280b466bc71e4ecbfcd214c4f5a4e4313e337216e516e2497331cf933e363fd.jpg)  
FIGURE 12: SP-PIFO can delay the highest priority packet (rank = 0) by 3×. We show the average delay of packets with the same priority normalized by the average delay of the highest-priority packets in PIFO. We assume packets have priorities between 0 - 100, and the queues can admit all the packets (similar to SP-PIFO). When 10K packets arrive at the same time, and the queues drain at 40 Gbps, the average delay for the highest priority packets in PIFO is 0.74ms (the performance gap in this figure is independent of the number of packets).

<table><tr><td rowspan="2">MetaOpt max objective</td><td colspan="2">#priority inversions</td></tr><tr><td>SP-PIFO [5]</td><td>AIFO [74]</td></tr><tr><td>AIFO()-SP-PIFO()</td><td>6</td><td>37</td></tr><tr><td> ${ \mathsf { S P - P I F O } } ( ) - { \mathsf { A I F O } } ( )$ </td><td>24</td><td>11</td></tr></table>

TABLE 6: Using MetaOpt to compare two heuristics. We show the number of priority inversions on an 18-packet trace from MetaOpt. The total queue size is 12 and SP-PIFO has 4 queues.

Proving properties. While multi-dimensional FFD is widely used in practice [35, 37, 53], its theoretical guarantees are less well understood. Recently, [60] crafted an example where 2- dimensional FFDSum uses α times more bins than the optimal. $\alpha \in [ 1 , 2 )$ and $\alpha  2$ as the optimal tends to infinity. In other words, α is strictly less than 2 for a finite size problem.

MetaOpt found adversarial inputs with $\alpha = 2$ for every problem size we considered (Table 5). For example, when the optimal uses 4 bins, MetaOpt finds an adversarial input with 12 balls causing FFDSum to use 8 bins. In constrast, [60] uses 24 balls and only achieves approximation ratio of 1.5.

We studied the adversarial inputs from MetaOpt and proved the following theorem, establishing an approximation ratio of at least 2 for FFDSum. §B.2 contains the detailed proof.

Theorem 1. In 2-dimensional VBP,for any k > 1, there exists an input I with OP T(I) = k and $F F D S u m ( { \mathcal { T } } ) \geq 2 k .$

## 4.3 Heuristics for Packet Scheduling

We use MetaOpt to compare the performance of SP-PIFO with both optimal (PIFO [64]) and another heuristic (AIFO [74]). Unlike SP-PIFO, AIFO uses a single queue but adds admission control based on packet priorities to approximate PIFO.

Finding performance gaps. We use the average delay of packets weighted by their priorities to compare PIFO and SP-PIFO. MetaOpt discovers packet traces where SP-PIFO fails to prioritize packets correctly and incurs 3× higher delays for high-priority packets than PIFO (Fig. 12).

We also use MetaOpt to compare SP-PIFO and AIFO. Unlike SP-PIFO, AIFO is designed for shallow-buffered switches, and its admission control can drop packets. For a fair comparison, we assume both heuristics use the same switch buffer size, and we split the buffer evenly across SP-PIFO queues. With limited buffers, these algorithms may drop packets, so we need to consider the impact of their respective drop rates when comparing their performance. We borrow a metric from SP-PIFO: we count k priority inversions when a packet is inserted in a queue after k lower priority packets (even if the queue is full and the packet would have been dropped). We found (Table 6):

![](images/bf47053c2d604ab7ce5b6eb1d16678426d59076f03e40434f7281c4fd9a202a6.jpg)  
(a) Gap vs. latency for B4 + DP $( T _ { d } = 1 \% )$

![](images/5b045495441fc4c45129cc854c6d4e3f8c443ef859d6d4dca428571cc0524b58.jpg)  
(b) B4 + DP (T<sub>d</sub> = 5%)

![](images/479301a0434baae1ef34b99f38f456a53a9075539c3a70886e9d729ff330fb56.jpg)

![](images/f7d667d92308146dd717d5bacf1c6aba89c6ce8ec2029c5a32ae9e75f151d9f3.jpg)  
(d) Gap vs. latency for Cogentco + DP $( T _ { d } = 1 \% )$

(c) B4 + average gap of POP  
![](images/a0ebdf585a6d45b4ae4aa52c7d6e8e25814f350502d245f6d9c6c559988d2987.jpg)  
(e) Cogentco + DP $( T _ { d } = 5 \% )$

![](images/62c41d30eac5d4f725c138db92369c84eb03b4ac3441a85c4a2e7413030b1dfa.jpg)  
(f) Cogentco + average gap of POP  
FIGURE 13: MetaOpt is faster and finds larger gaps between OPT and POP or DP on Cogentco and B4. We report the gap relative to the total capacity and use only one thread to run each method for fair comparison (SA = Simulated Annealing, HC = Hill Climbing).

AIFO sometimes outperforms SP-PIFO because (1) it has one large queue instead of n smaller ones – SP-PIFO drops many packets when faced with a burst of packets with the same priority since it assigns them to a single smaller queue; and (2) SP-PIFO lacks admission control – we can create an adversarial pattern where lower-priority packets arrive right before a group of high-priority ones to make SP-PIFO admit the lower-priority packets and drop the higher-priority ones.

But SP-PIFO also sometimes outperforms AIFO because (1) AIFO lacks a sorting mechanism, which can cause high priority packets to get delayed behind lower-priority ones, and (2) AIFO depends on an estimate of the distribution based on the most recent window of packets. MetaOpt found traces in which a few packets with entirely different priorities compared to others can disrupt AIFO’s distribution estimate!

Proving properties. MetaOpt shows that SP-PIFO’s adversarial inputs exhibit significant priority inversions. We used these inputs to prove a lower bound on the worst-case performance gap, in terms of priority-weighted average delay, between SP-PIFO and PIFO (see §C.3):

Theorem 2. For any number ofpackets $N \geq 1$ , integer priorities between $0 - R _ { m a x }$ and $q \geq 2$ queues, there exists a sequence of packets I where the difference between the weighted average packet delay that resultsfrom SP-PIFO is

$$
( R _ { m a x } - 1 ) ( N - 1 - p ) p \quad w h e r e \ p = \lceil ( N - 1 ) / 2 \rceil\tag{3}
$$

worse compared to PIFO.

Designing better heuristics. SP-PIFO uses the same set of queues to schedule packets with a wide range of priorities. We found it underperforms when the difference between packet priorities is large. Theorem 2 also confirms this, as the gap is proportional to $R _ { m a x }$

We evaluated a Modified-SP-PIFO, in which we limited the range of packet priorities that can compete with each other: we formed m queue groups where each group served a fixed priority range. SP-PIFO runs on queues within a group. This modified version can reduce the gap of SP-PIFO by 2.5×.

## 4.4 Evaluating MetaOpt

We show MetaOpt can find solutions faster than other baseline search methods and helps users describe H<sup>′</sup> and H in a compact way. We also show how our various design choices help.

How fast MetaOpt discovers a performance gap. Alternatives to MetaOpt include random search, hill climbing [29], and simulated annealing [45]. Random search repeatedly picks new random inputs and returns the one with a maximum gap. Hill climbing (HC) and simulated annealing (SA) use information from past observed inputs to guide the search (more details in §E).

![](images/175f2e1c045f2feac2555137cda273d7403f8477d6c476d64112edbade4ac386.jpg)  
FIGURE 14: Users specify DP and OPT in MetaOpt. We show the complexity of these specifications and the rewrites in terms of the number of variables and constraints (see Fig. A.2 for POP).

MetaOpt finds 1.7× - 17× larger gaps than the next best (Fig. 13). The baselines fail since they ignore the heuristic’s details and treat it as a black box. MetaOpt uses its knowledge of the heuristic and the topology to guide the search.

MetaOpt is the only method that consistently discovers substantially larger gaps over time, while other techniques get stuck in local optima and improve only slightly even after many hours (Fig. 13(a), 13(d)).

Input and rewrite complexity. Users specify H<sup>′</sup> and H, and MetaOpt automatically applies selective rewrites (§3.3) to scale better. We evaluate how complex these specifications and rewrites are regarding the number of binary variables, continuous variables, and constraints (Fig. 14). In general, solvers perform better if these quantities are lower.

We use DP as an example to highlight three features in MetaOpt’s design (Fig. 14). The three metrics show the user’s inputs are more compact than the rewritten optimization; they have a fifth of the constraints and half the number of continuous variables. This quantifies how MetaOpt’s automatic rewrites can reduce the user’s burden. Selective rewrites are important: we can use them to reduce the number of constraints (2.2K vs. 3.6K for QPD) and continuous variables (1.8K vs. 2.3K for QPD) compared to when we always rewrite the bi-level optimization. We can produce more compact specifications (with fewer variables and constraints) through QPD compared to KKT, even with selective rewrites. This explains why it helps MetaOpt scale.

The impact of partitioning. MetaOpt partitions the problem to find larger gaps faster than both (non-partitioned) quantized primal-dual and KKT, even on medium-sized topologies (Fig. 15(a)). For larger topologies, KKT and primal-dual cannot find large gaps without partitioning.

As we increase the number of partitions, MetaOpt scales better and finds larger gaps until it eventually plateaus (10 for Cogentco in Fig. 15(b)). We can slightly improve the gap if we double the solver timeout.

The inter-cluster step in partitioning is important, especially for heuristics that underperform when demands are between distant nodes (DP in Fig. 15(c)). The partitioning algorithm also impacts the discovered gap (Fig. 15(d)).

The impact of quantization. To quantify, we compare the relative difference between the gap from quantized primaldual and KKT (which does not use quantization). We found quantization has little impact on solution quality: 4% for DP and 0 for POP on B4 (we can not scale KKT to larger topologies). For POP, we use two quantiles: 0 and the max demand. If a demand d in an uncongested partition falls in between these values, forcing the demand to zero cannot decrease the gap: the rewrite’s throughput would drop by d, and the optimal throughput by some value between 0 and d. A similar argument applies to the congested case.

![](images/d0d0942159d0e94fe9ffab17c87fbbac40b6dc63ac7398dd99ac7dd13be2345f.jpg)  
(a) KKT vs Quantized primal-dual vs w partitioning on Uninett2010

![](images/ea7ceb51afa8a1770795785ab78af988edb9e8296acd22504a090caa37dc01bb.jpg)  
(b) Number of partitions and solver timeout on Cogentco

![](images/5a30b094c7dc07419f8c9d91944f8a597f92324f4ef0cbe7bf9d90797e48524b.jpg)

![](images/8eb3fef188005cabf65b670ed3f193d70880720924fed69255547253ee18eec4.jpg)  
(c) Inter-cluster on Cogentco  
(d) Graph partitioning on Cogentco  
FIGURE 15: Partitioning helps MetaOpt find larger gaps faster.

We use three quantiles for DP: 0, the threshold, and the max demand. For a high enough threshold, quantized primal-dual may avoid assigning the threshold value to demands between distant nodes to not violate capacity constraints, whereas KKT can assign any value, which causes the relative difference in solution quality.

## 5 Discussion

We have shown MetaOpt applies to various heuristics in multiple domains. We have developed a simple partitioning technique to scale MetaOpt to large problem instances (with partitioning, it focuses on finding large performance gaps instead of the worst-case). We defer the following to future work:

Application to a broader set of heuristics. MetaOpt only applies to heuristics, which we can model as convex or feasibility problems. A number of heuristics in systems and networking do not fit in either of these two categories (e.g., mixed integer maximizations or minimizations [76] that we cannot cast as a feasibility problem). Our approach in MetaOpt has roots in the theory of Stackelberg games and goes beyond bi-level optimization. We discuss how the theory in this space can help extend MetaOpt’s scope in §6.

Finding adversarial settings. The set up (e.g., topology in DP) influences the performance gap as well. Users can model this aspect as part of MetaOpt and find adversarial problem settings. This may impact MetaOpt’s scalability.

Ease of use. In MetaOpt, users have to write their heuristics in the optimization language, which requires expertise. MetaOpt provides a set of helper functions to simplify the process. However, there is room for improvement in enabling users to model their heuristics and extending MetaOpt to explain why a heuristic underperforms automatically.

## 6 Extending MetaOpt’s scope

We observe the dynamics of the problem MetaOpt addresses resembles leader-follower games (Stackelberg equilibria [49]). In such games, a leader maximizes their payoff and controls the inputs to one or more followers. With thisfixed input from the leader, the followers have to respond and optimize for their own payoff and decide outputs, which the leader does not control but influences their payoff.

These games apply to a variety of leader-follower combinations (e.g., optimization-based and Bayesian) and there are various techniques to find the equilibrium in such games [21, 44, 70, 75]. Hence, in theory, we can use these techniques to analyze the performance gaps of a broader class of heuristics than MetaOpt currently supports, as long as we have a leader-follower combination where we know how to compute the equilibrium. This is future work.

## 7 Related Work

To the best of our knowledge, no prior work finds provable adversarial inputs for heuristics that approximate optimal problems. Our techniques (e.g., big-M, convex rewrites, and generally translating the problem to one that is amenable to off-theshelf solvers) are not per-se novel [8, 26, 31], and prior work in networking have used some of these theories [6, 11, 12, 42]. However, no other work has combined them in this way. We also extend them to randomized, conditional, and sequential non-convex heuristics. Without our changes, we could not apply existing solvers directly or quickly find large gaps.

Our qualitative results – the optimality gap and hard examples for POP, DP, FFD, SP-PIFO, and AIFO – are novel. We also find and prove tighter bounds for the optimality gap of FFD and SP-PIFO.

Our work is different from most prior techniques. Traditional algorithmic worst- or average-case analyses [27,54] are specific to an individual heuristic and must be applied case by case. We cannot do such analyses for some heuristics as they only find loose bounds or do not account for realistic input constraints (none exist for DP, POP, or [63, 76]).

Verification methods seek inputs that violate an staticallyspecified safety or correctness invariant on a given function [41]. In contrast, we look for inputs that maximize the performance gap.

Model checking approaches based on SMT solvers [4, 7, 9, 10, 34] can search for adversarial inputs that result in performance gaps greater than a fixed bound when users can encode both the optimal and heuristic as pure feasibility problems. However, these approaches cannot handle bi-level optimization, where the optimal or heuristic must be formulated as optimizations (e.g., traffic engineering).

Local search algorithms [29, 45] apply to any (potentially black-box) heuristic or optimal algorithm. However, the flip side of such generality is that they are slow on large input spaces, get stuck in local optima, and fail to find practical inputs because they ignore the inner workings of the heuristic.

Recent work finds malicious inputs to learned techniques [33, 51]. However, none of these find provably large gaps or even consider the optimal algorithm. Other broadly related work include [13, 28, 50, 61].

Our partitioning approach is different from [3,58]. NCFlow and POP need to return a feasible solution given an input (e.g., one that respects capacity and path constraints). As a result, they have to combine the solutions from all partitions to ensure their feasibility. This makes them complex when they have to enforce global constraints. For example, POP [58] sacrifices quality and partitions demands separately to ensure the sub-problems enforce rigorous constraints. MetaOpt does not need such constraints because it generates an input for the problem, not the solution. Notice a certain ‘coming full circle aspect here: we use a similar (but not the same) partitioning to analyze the optimality gap of POP quickly.

This paper is an extended version of [56]. Compared to this workshop paper, we changed the methodology to improve generality and scalability, added helper functions for ease of use, added support for heuristics from VBP and packet scheduling, and did a more extensive evaluation.

## 8 Conclusion

MetaOpt is a heuristic analyzer for heuristics that can be posed as an optimization or a feasibility problem. It can be used to find performance gaps at scale, prove lower bounds on worstcase gaps, and devise improvements to heuristics. At its core, MetaOpt solves a bi-level optimization problem. To do this efficiently, it selectively rewrites heuristic specifications as a single-level optimization, and incorporates several scaling techniques. Future work can include using it to evaluate and improve other heuristics, increasing its expressivity (§6), and identifying infeasible inputs instead of adversarial ones.

Acknowledgments. We thank our shepherd, Marco Chiesa, and the anonymous reviewers for their insightful comments. We also thank Siva Kakarla, Rodrigo Fonseca, Jeff Mogul, Jay Lorch, and Daniel Berger for their helpful feedback. This material is based upon work supported in part by the U.S. National Science Foundation under grant No. CNS-1901523.

## References

[1] Internet Topology Zoo. http://www.topologyzoo.org/.

[2] Yarn resource allocation of multiple resource-types. https://bit.ly/3YMDL2Z.

[3] Firas Abuzaid, Srikanth Kandula, Behnaz Arzani, Ishai Menache, Matei Zaharia, and Peter Bailis. Contracting wide-area network topologies to solve flow problems quickly. In NSDI, 2021.

[4] Anup Agarwal, Venkat Arun, Devdeep Ray, Ruben Martins, and Srinivasan Seshan. Automating network heuristic design and analysis. In HotNets, 2022.

[5] Albert Gran Alcoz, Alexander Dietmüller, and Laurent Vanbever. {SP-PIFO}: Approximating {Push-In}{First-Out} behaviors using {Strict-Priority} queues. In 17th USENIX Symposium on Networked Systems Design and Implementation (NSDI 20), pages 59–76, 2020.

[6] David Applegate and Edith Cohen. Making intradomain routing robust to changing and uncertain traffic demands: Understanding fundamental tradeoffs. In Proceedings of the 2003 conference on Applications, technologies, architectures, and protocols for computer communications, pages 313–324, 2003.

[7] Mina Tahmasbi Arashloo, Ryan Beckett, and Rachit Agarwal. Formal methods for network performance analysis. In NSDI, 2023.

[8] Bryan Arguello, Richard L. Chen, William E. Hart, John D. Siirola, and Jean-Paul Watson. Modeling bilevel program in pyomo. https://www.osti.gov/ servlets/purl/1526125.

[9] Venkat Arun, Mohammad Alizadeh, and Hari Balakr ishnan. Starvation in end-to-end congestion control. In SIGCOMM, 2022.

[10] Venkat Arun, Mina Tahmasbi Arashloo, Ahmed Saeed, Mohammad Alizadeh, and Hari Balakrishnan. Toward formally verifying congestion control behavior. In SIG COMM, 2021.

[11] Behnaz Arzani, Alexander Gurney, Bo Li, Xianglong Han, Roch Guerin, and Boon Thau Loo. Fixroute: A unified logic and numerical tool for provably safe internet traffic engineering. arXiv preprint arXiv:1511.08791, 2015.

[12] Behnaz Arzani, Nicholas Iodice, Steven Hwang, Praha lad Venkataramanan, Roch Geurin, and Boon Thau Loo. Sunstar: A cost-effective multi-server solution for reliable video delivery. arXiv preprint arXiv:1812.00109, 2018.

[13] Nirav Atre, Hugo Sadok, Erica Chiang, Weina Wang, and Justine Sherry. Surgeprotector: Mitigating temporal algorithmic complexity attacks using adversarial scheduling. In SIGCOMM, 2022.

[14] Brenda S Baker. A new proof for the first-fit decreasing bin-packing algorithm. Journal ofAlgorithms, 1985.

[15] Y. Beck and M. Schmidt. A Gentle and Incomplete Introduction to Bilevel Optimization. https: //optimization-online.org/?p=17182, July 2023.

[16] Ryan Beckett and Ratul Mahajan. A general framework for compositional network modeling. In Proceedings of the 19th ACM Workshop on Hot Topics in Networks, pages 8–15, 2020.

[17] Dimitri Bertsekas and Robert Gallager. Data Networks. Englewood Cliffs, 1992.

[18] Dimitris Bertsimas and John N Tsitsiklis. Introduction to linear optimization, volume 6. Athena Scientific Belmont, MA, 1997.

[19] Vincent D Blondel, Jean-Loup Guillaume, Renaud Lambiotte, and Etienne Lefebvre. Fast unfolding of communities in large networks, 2008.

[20] Jeremy Bogle, Nikhil Bhatia, Manya Ghobadi, Ishai Menache, Nikolaj Bjørner, Asaf Valadarsky, and Michael Schapira. TEAVAR: striking the right utilization-availability balance in WAN traffic engineering. In SIGCOMM, 2019.

[21] Branislav Bosansky and Jiri Cermak. Sequenceform algorithm for computing stackelberg equilibria in extensive-form games. In Proceedings of the AAAI Conference on Artificial Intelligence, volume 29, 2015.

[22] Stephen Boyd and Lieven Vandenberghe. Convex Optimization. Cambridge University Press, 2004.

[23] Wu chang Feng, Francis Chang, Wu chi Feng, and Jonathan Walpole. Provisioning on-line games: A traffic analysis of a busy counter-strike server.

[24] A. Clauset, M.E.J. Newman, and C. Moore. Finding community structure in very large networks. Phys. Rev., 2004.

[25] Aaron Clauset. Fast Modularity Community Structure Inference Algorithm. https://bit.ly/3aAVGQH.

[26] Benoît Colson, Patrice Marcotte, and Gilles Savard. Bilevel programming: A survey. 4OR, 2005.

[27] Thomas H Cormen, Charles E Leiserson, Ronald L Rivest, and Clifford Stein. Introduction to algorithms. MIT press, 2022.

[28] Anthony Corso, Robert Moss, Mark Koren, Ritchie Lee, and Mykel Kochenderfer. A survey of algorithms for black-box safety validation of cyber-physical systems. Journal ofAI Research, 2021.

[29] L. Davis. Bit-climbing, representational bias, and test suit design. Proc. Intl. Conf. Genetic Algorithm, pages 18–23, 1991.

[30] György Dósa. The tight bound of first fit decreasing bin-packing algorithm is $f f d ( i ) \leq 1 1 / 9 o p t ( i ) + 6 / 9 .$ In Combinatorics, Algorithms, Probabilistic and Exper imental Methodologies: First International Symposium, ESCAPE. Springer, 2007.

[31] Pablo Garcia-Herreros, Lei Zhang, Pratik Misra, Erdem Arslan, Sanjay Mehta, and Ignacio E Grossmann. Mixedinteger bilevel optimization for capacity planning with rational markets. Computers & Chemical Engineering, 86:33–47, 2016.

[32] Ali Ghodsi, Matei Zaharia, Benjamin Hindman, Andy Konwinski, Scott Shenker, and Ion Stoica. Dominant resource fairness: Fair allocation of multiple resource types. In NSDI, 2011.

[33] Tomer Gilad, Nathan H. Jay, Michael Shnaiderman, Brighten Godfrey, and Michael Schapira. Robustifying network protocols with adversarial examples. In HotNets. ACM, 2019.

[34] Saksham Goel, Benjamin Mikek, Jehad Aly, Venkat Arun, Ahmed Saeed, and Aditya Akella. Quantitative verification of scheduling heuristics. arXiv preprint arXiv:2301.04205, 2023.

[35] Robert Grandl, Ganesh Ananthanarayanan, Srikanth Kandula, Sriram Rao, and Aditya Akella. Multiresource packing for cluster schedulers. In SIGCOMM, 2014.

[36] Gurobi Optimization, LLC. Gurobi Optimizer Reference Manual, 2022.

[37] Ori Hadary, Luke Marshall, Ishai Menache, Abhisek Pan, Esaias E Greeff, David Dion, Star Dorminey, Shailesh Joshi, Yang Chen, Mark Russinovich, and Thomas Moscibroda. Protean: Vm allocation service at scale. In OSDI, 2020.

[38] Chi-Yao Hong, Srikanth Kandula, Ratul Mahajan, Ming Zhang, Vijay Gill, Mohan Nanduri, and Roger Watten hofer. Achieving high utilization with software-driven WAN. In SIGCOMM, 2013.

[39] Sushant Jain, Alok Kumar, Subhasree Mandal, Joon Ong, Leon Poutievski, Arjun Singh, Subbaiah Venkata,

Jim Wanderer, Junlan Zhou, and Min Zhu. B4: Experience with a globally-deployed software defined WAN. In SIGCOMM, 2013.

[40] Virajith Jalaparti, Ivan Bliznets, Srikanth Kandula, Brendan Lucier, and Ishai Menache. Dynamic pricing and traffic engineering for timely inter-datacenter transfers. In SIGCOMM, 2016.

[41] Ranjit Jhala and Rupak Majumdar. Software model checking. ACM Comput. Surv., 41:21:1–21:54, 2009.

[42] Chuan Jiang, Sanjay Rao, and Mohit Tawarmalani. Pcf: provably resilient flexible routing. In Proceedings ofthe Annual conference ofthe ACM Special Interest Group on Data Communication on the applications, technologies, architectures, and protocols for computer communication, pages 139–153, 2020.

[43] David S Johnson. Near-optimal bin packing algorithms. PhD thesis, Massachusetts Institute of Technology, 1973.

[44] Jan Karwowski, Jacek Mandziuk, and Adam´ Zychowski.<sup>˙</sup> Sequential stackelberg games with bounded rationality. Applied Soft Computing, 132:109846, 2023.

[45] Scott Kirkpatrick, C Daniel Gelatt Jr, and Mario P Vecchi. Optimization by simulated annealing. Science, 220(4598):671–680, 1983.

[46] Umesh Krishnaswamy, Rachee Singh, Nikolaj Bjørner, and Himanshu Raj. Decentralized cloud wide-area network traffic engineering with BLASTSHIELD. In NSDI, 2022.

[47] Alok Kumar et al. Bwe: Flexible, hierarchical bandwidth allocation for wan distributed computing. In SIGCOMM, 2015.

[48] Huaicheng Li, Daniel S. Berger, Stanko Novakovic, Lisa Hsu, Dan Ernst, Pantea Zardoshti, Monish Shah, Samir Rajadnya, Scott Lee, Ishwar Agarwal, Mark D. Hill, Marcus Fontoura, and Ricardo Bianchini. Pond: Cxl-based memory pooling systems for cloud platforms, 2022.

[49] Tao Li and Suresh P Sethi. A review of dynamic stackelberg game models. Discrete & Continuous Dynamical Systems-B, 22(1):125, 2017.

[50] Zinan Lin, Hao Liang, Giulia Fanti, and Vyas Sekar. Raregan: Generating samples for rare classes. arXiv preprint arXiv:2203.10674, 2022.

[51] Roland Meier, Thomas Holterbach, Stephan Keck, Matthias Stähli, Vincent Lenders, Ankit Singla, and Laurent Vanbever. (self) driving under the influence: Intoxicating adversarial network inputs. In HotNets. ACM, 2019.

[52] Yue Minyi. A simple proof of the inequality ff d(l) ≤ 11/9opt(l) + 1, ∀l, for the ffd bin-packing algorithm. Acta Mathematicae Applicatae Sinca, 1991.

[53] Jayashree Mohan, Amar Phanishayee, Janardhan Kulkarni, and Vijay Chidambaram. Looking beyond GPUs for DNN scheduling on Multi-Tenant clusters. In OSDI, 2022.

[54] Rajeev Motwani and Prabhakar Raghavan. Randomized algorithms. Cambridge university press, 1995.

[55] Leonardo de Moura and Nikolaj Bjørner. Z3: An efficient SMT solver. In International conference on Tools and Algorithms for the Construction and Analysis of Systems, pages 337–340. Springer, 2008.

[56] Pooria Namyar, Behnaz Arzani, Ryan Beckett, Santiago Segarra, Himanshu Raj, and Srikanth Kandula. Minding the gap between fast heuristics and their optimal counterparts. In HotNets, 2022.

[57] Pooria Namyar, Behnaz Arzani, Srikanth Kandula, Santiago Segarra, Daniel Crankshaw, Umesh Krishnaswamy, Ramesh Govindan, and Himanshu Raj. Solving Max-Min Fair Resource Allocations Quickly on Large Graphs. In NSDI, 2024.

[58] Deepak Narayanan, Fiodar Kazhamiaka, Firas Abuzaid, Peter Kraft, Akshay Agrawal, Srikanth Kandula, Stephen Boyd, and Matei Zaharia. Solving large-scale granular resource allocation problems efficiently with POP. In SOSP, 2021.

[59] Andrew Y Ng, Michael I Jordan, and Yair Weiss. On spectral clustering: Analysis and an algorithm. In NIPS, 2002.

[60] Rina Panigrahy, Kunal Talwar, Lincoln Uyeda, and Udi Wieder. Heuristics for vector bin packing. January 2011.

[61] Pedro Reviriego and Daniel Ting. Breaking cuckoo hash: Black box attacks. IEEE Transactions on Dependable and Secure Computing, 2021.

[62] Thomas Sauerwald. Sorting networks. https: //www.cl.cam.ac.uk/teaching/1415/AdvAlgo/ advalg.pdf.

[63] Rachee Singh, Nikolaj Bjorner, Sharon Shoham, Yawei Yin, John Arnold, and Jamie Gaudette. Cost-effective capacity provisioning in wide area networks with Shoofly. In SIGCOMM, 2021.

[64] Anirudh Sivaraman, Suvinay Subramanian, Mohammad Alizadeh, Sharad Chole, Shang-Tse Chuang, Anurag Agrawal, Hari Balakrishnan, Tom Edsall, Sachin Katti, and Nick McKeown. Programmable packet scheduling

at line rate. In Proceedings ofthe 2016 ACM SIGCOMM Conference, SIGCOMM ’16, page 44–57, New York, NY, USA, 2016. Association for Computing Machinery.

[65] Stanford University IT. Abilene core topology, 2015.

[66] Mark Stillwell, David Schanzenbach, Frédéric Vivien, and Henri Casanova. Resource allocation algorithms for virtualized service hosting platforms. Journal of Parallel and Distributed Computing, 2010.

[67] Chunqiang Tang, Malgorzata Steinder, Michael Spreitzer, and Giovanni Pacifici. A scalable application placement controller for enterprise data centers. In WWW, 2007.

[68] Abhishek Verma, Madhukar Korupolu, and John Wilkes. Evaluating job packing in warehouse-scale computing. In 2014 IEEE International Conference on Cluster Com puting (CLUSTER), 2014.

[69] Abhishek Verma, Luis Pedrosa, Madhukar Korupolu, David Oppenheimer, Eric Tune, and John Wilkes. Largescale cluster management at google with borg. In EuroSys, 2015.

[70] Jiali Wang, He Chen, Rujun Jiang, Xudong Li, and Zihao Li. Fast algorithms for stackelberg prediction game with least squares loss. In International Conference on Machine Learning, pages 10708–10716. PMLR, 2021.

[71] Gerhard J. Woeginger. There is no asymptotic ptas for two-dimensional vector packing. Inf. Process. Lett., 1998.

[72] Timothy Wood, Prashant Shenoy, Arun Venkataramani, and Mazin Yousif. Black-box and gray-box strategies for virtual machine migration. In NSDI, 2007.

[73] Jin Y. Yen. Finding the K Shortest Loopless Paths in a Network. Management Science, 17(11):712–716, 1971.

[74] Zhuolong Yu, Chuheng Hu, Jingfeng Wu, Xiao Sun, Vladimir Braverman, Mosharaf Chowdhury, Zhenhua Liu, and Xin Jin. Programmable packet scheduling with a single queue. In Proceedings of the 2021 ACM SIGCOMM 2021 Conference, SIGCOMM ’21, page 179–193, New York, NY, USA, 2021. Association for Computing Machinery.

[75] Yunxiao Zhang and Pasquale Malacaria. Bayesian stackelberg games for cyber-security decision support. Deci sion Support Systems, 148:113599, 2021.

[76] Zhizhen Zhong, Manya Ghobadi, Alaa Khaddaj, Jonathan Leach, Yiting Xia, and Ying Zhang. Arrow: Restoration-aware traffic engineering. In SIGCOMM, 2021.

<table><tr><td>Term</td><td>Meaning</td></tr><tr><td> $\nu , \mathcal { E } , \mathcal { D } , \mathcal { P }$ </td><td>Sets of nodes, edges, demands, and paths</td></tr><tr><td>N, M, K</td><td>Number of nodes, edges, and demands,  $\mathbf { i . e . , } N =$   $| \mathcal { V } | , M = | \mathcal { E } | , K = \bar { | \mathcal { D } | }$ </td></tr><tr><td> $c _ { e } , p$ </td><td>Ce: capacity of edge  $e \in \mathcal { E }$  path  $p \mathrm { : }$  set of connected edges</td></tr><tr><td> $( s _ { k } , t _ { k } , d _ { k } )$ </td><td>The kth element in D has source and target nodes  $( s _ { k } , t _ { k } \in \mathcal { V } )$  and a non-negative vol- ume  $( d _ { k } )$ </td></tr><tr><td> $\mathbf { f } , f _ { k } ^ { p }$ </td><td>f: flow assignment vector with elements  $f _ { k }$   $f _ { k } ^ { p } \colon$  flow for demand k on path p</td></tr></table>

TABLE A.1: Multi-commodity flow problems’ notation.

## A Details of Traffic Engineering

Table A.1 summarizes our notation.

## A.1 Multi-commodity flow problem

The optimal form of WAN-TE typically involves solving a multi-commodity flow problem. Given a set of nodes, capacitated edges, demands, and pre-chosen paths per demand, a flow allocation is feasible if it satisfies demand and capacity constraints. The goal is to find a feasible flow to optimize a given objective (e.g., total flow [3], max-min fairness [38, 39, 57], or utility curves [47]). We define the feasible flow over a pre-configured set of paths as (see Table A.1)

$$
\begin{array} { r l } { \mathsf { F e a s i b l e F l o w } ( \mathcal { V } , \mathcal { E } , \mathcal { D } , \mathcal { P } ) \triangleq \left\{ \mathbf { f } \ \mathsf { I } \ \right. } & { } \\ { f _ { k } = \displaystyle \sum _ { p \in \mathcal { P } _ { k } } f _ { k } ^ { p } , } & { \forall k \in \mathcal { D } \quad \mathrm { ( f l o w ~ f o r ~ d e m a n d ~ } k \mathrm { ) } } \\ { f _ { k } \leq d _ { k } , } & { \forall k \in \mathcal { D } \quad \mathrm { ( f l o w ~ b e l o w ~ v o l u m e ) } } \\ { \displaystyle \sum _ { k , p | p \in \mathcal { P } _ { k } } f _ { k } ^ { p } \leq c _ { e } , } & { \forall e \in \mathcal { E } } & { \mathrm { ( f l o w ~ b e l o w ~ c a p a c i t y ) } } \\ { \displaystyle \sum _ { p \geq 0 } } & { } \\ { f _ { k } ^ { p } \geq 0 } & { \forall p \in \mathcal { P } , k \in \mathcal { D } \quad \mathrm { ( n o n \mathrm {  { \mathrm { \ n e g a t i v e } } ~ f l o w ) } } \big \} } \end{array}\tag{4}
$$

Among all the feasible flows, the optimal solution seeks to maximize the total flow across the network:

$$
\begin{array} { r l } { \displaystyle \mathsf { O p t M a x F } | \mathsf { o w } ( \mathcal { V } , \mathcal { E } , \mathcal { D } , \mathcal { P } ) \triangleq \arg \underset { \mathbf { f } } { \operatorname* { m a x } } \sum _ { k \in \mathcal { D } } f _ { k } } & { } \\ { \mathrm { s . t . } \quad } & { \mathbf { f } \in \mathsf { F e a s i b } | \mathsf { e F } | \mathsf { o w } ( \mathcal { V } , \mathcal { E } , \mathcal { D } , \mathcal { P } ) . } \end{array}\tag{5}
$$

## A.2 More details on DP and POP heuristics

Demand Pinning (DP) [46]. First, it routes all demands at or below a predefined threshold $T _ { d }$ through their shortest path. It then jointly routes the rest of the demands optimally over multiple paths:

$$
\begin{array} { r l } & { \mathsf { D e m a n d P i n n i n g } ( \mathcal { D } , \mathcal { P } ) \triangleq \big \{ \mathbf { f } ~ | } \\ & { f _ { k } ^ { p } = \displaystyle \left\{ d _ { k } \begin{array} { l l } { \mathrm { i f } \ p \ \mathrm { i s ~ s h o r t e s t ~ p a t h ~ i n } \ P _ { k } } \\ { 0 } & { \mathrm { o t h e r w i s e } } \end{array} \right. , \forall k \in \mathcal { D } : d _ { k } \leq T _ { d } \big \} , } \end{array}\tag{6}
$$

We can pose DP as an optimization with constraints that route demands below the threshold on the shortest paths:

$$
\begin{array} { r l } { \displaystyle { \mathsf { D e m P i n M a x F l o w } ( \mathcal { V } , \mathcal { E } , \mathcal { D } , \mathcal { P } ) \triangleq \mathop { \mathrm { a r g m a x } } _ { \mathbf { f } } \sum _ { k \in \mathcal { D } } f _ { k } } } & { } \\ { \mathrm { s . t . } \quad } & { \mathbf { f } \in \mathsf { F e a s i b l e F l o w } ( \mathcal { V } , \mathcal { E } , \mathcal { D } , \mathcal { P } ) } \\ & { \mathbf { f } \in \mathsf { D e m a n d P i n n i n g } ( \mathcal { D } , \mathcal { P } ) } \end{array}\tag{7}
$$

Partitioned Optimization Problems (POP). [58] POP divides node pairs (and their demands) uniformly at random into partitions, assigns each partition an even share of edge capacities, and solves the original problem (e.g., the SWAN optimization [38]) in parallel, once per partition.

$$
\begin{array} { r l } & { \mathsf { P O P M a x F l o w } ( \mathcal { V } , \mathcal { E } , \mathcal { D } , \mathcal { P } ) \triangleq } \\ & { \qquad \bigcup _ { \mathsf { p a r t . c } } \mathsf { O p t M a x F l o w } ( \mathcal { V } , \mathcal { E } _ { c } , \mathcal { D } _ { c } , \mathcal { P } ) , } \end{array}\tag{8}
$$

where ∪ is the vector union, the per-partition demands $\mathcal { D } _ { c }$ are disjoint subsets of the actual demands drawn uniformly at random, and the per-partition edge list $\mathcal { E } _ { c }$ matches the original edges but with proportionally smaller capacities.

## A.3 Formulation of DP and POP

Demand Pinning formulation for quantized demands. DP has conditional or ifclauses: if a demand is smaller than the threshold $T _ { d } ,$ then route it over its shortest path; otherwise, use the optimal algorithm to route it.

We describe the shortest path for demand k using $\widehat { p } _ { k }$ and write the ifclause as:

$$
f _ { k } ^ { \widehat { p _ { k } } } \geq \sum _ { q = 1 } ^ { Q } \mathbb { 1 } \left[ L _ { q } \leq T _ { d } \right] L _ { q } x _ { q } ^ { k } , \forall k \in \mathcal { D } .\tag{9}
$$

The $\{ 0 , L _ { 1 } , \ldots , L _ { Q } \}$ are the quantas and $x _ { q } ^ { k } \mathrm { s }$ are binary variables that pick which quanta is active for demand k. The term $\mathbb { 1 } \left[ L _ { q } \le T _ { d } \right]$ is constant at runtime and only shows which terms exist in the sum.

Note that $\begin{array} { r } { d _ { k } = \sum _ { q } L _ { q } x _ { q } ^ { k } } \end{array}$ by the definition of quantization. Thus, if the demand $d _ { k }$ is smaller than the threshold $T _ { d } ,$ Equation 9 will ensure that the allocation on the shortest path is equal to $d _ { k }$ 5

Demand Pinning big-M formulation. We can also encode DP using the standard big-M approach from optimization theory. This formulation does not require quantized demands and is useful for the KKT rewrite. However, big-M can cause numerical instability at scale.

![](images/f5906a08f1f9d4101d4488f0f12e1bc0924cd4552b0781f9bf45ba25ffe626cf.jpg)  
FIGURE A.1: The pseudocode for DP and how users can model it in MetaOpt using the helper functions.

![](images/6ca2161abaaba3ec99937eb729eeb50c65b24d9504737f988da63bdc4ba53642.jpg)  
FIGURE A.2: The complexity of user’s input for POP and the subsequent rewrites in terms of the size of the optimization.

$$
\begin{array} { r } { { \displaystyle \sum _ { p \in P _ { k } , \ p \neq \widehat { p _ { k } } } f _ { k } ^ { p } \leq \operatorname* { m a x } \left( M ( d _ { k } - T _ { d } ) , 0 \right) , \ \forall k \in \mathcal { D } } , } \\ { d _ { k } - f _ { k } ^ { \widehat { p _ { k } } } \leq \operatorname* { m a x } \left( M ( d _ { k } - T _ { d } ) , 0 \right) , \ \forall k \in \mathcal { D } , } \end{array}
$$

where M is a large pre-specified constant. Notice that whenever demand $d _ { k }$ is below the threshold $T _ { d } ,$ the constraints allocate zero flow on all but the (default) shortest path — DP routes thefull demand on the default path in such cases. We can use standard optimization theory to convert the max in these constraints into a set of linear constraints [22] (this requires us modifying the objective but does not impact the final solution’s quality).

Partitioned Optimization Problems Formulation. POP is convex as it is the union of solutions to disjoint linear optimizations (Equation 8). It is hard to encode POP as it uses random partitions, which makes POP (I) a random variable in the leader problem, but MetaOpt needs a deterministic representation of the heuristic. We can consider a specific instance of each random variable (e.g., one random assignment of demands to partitions). However, it will overfit to that instance and not reflect $\mathsf { P O P s }$ true behavior.

We use the expected value or tail percentile of the gap from multiple random trials. To compute the average, we replace H in Equation 2 with its expected value and approximate the expectation through empirical averages over a few randomly generated partitions (see §4.1). To find the tail, we use a sorting network [40, 62] to compute the desired percentile across multiple random trials.

In addition, we encode an advanced version of POP in $\ S \mathrm { A . 4 }$ that splits large demands across multiple partitions instead of assigning each demand to one partition.

## A.4 POP Client Splitting

In §2, we introduce the (basic) POP heuristic [58], which incorporates resource splitting for our WAN TE problem, and in §A.3, we present POP as a convex optimization. The work in [58] also specifies an extended full-fleshed version of POP that incorporates “client splitting”. We next show how to express this variant as a convex optimization problem.

We can think of POP client splitting as an operation that takes in a set of demands D and returns a modified set $\mathcal { D } _ { \mathrm { c s } } =$ ClientSplit(D) that can then be input into POP as in (8). The function ClientSplit() generates several duplicates of the existing demands and reduces their volume in proportion. It performs several operations where it replaces $( s _ { k } , t _ { k } , d _ { k } ) \in \mathcal { D }$ with two elements of the form $( s _ { k } , t _ { k } , d _ { k } / 2 )$ . It iterates and repeats this operation until it terminates (see [58]).

We encode a version of client splitting where we split an element in D if its demand value $d _ { k }$ is larger than or equal to a threshold $d _ { \mathrm { t h } }$ , and we keep splitting it until either we get to a predefined number of maximum splits (of the original demand<sup>6</sup>) or the split demand is lower than $d _ { \mathrm { t h } }$

Without loss of generality, we describe this idea for a single demand $d _ { 1 }$ : we can replicate this process for all demands in D. Take for example the scenario where we split the demand at most twice (which creates at most 4 virtual clients). We a-priori encode all the flow variables for all possible splits of $d _ { 1 } \colon$ we use seven variables of the form $f _ { i , j }$ instead of the single $f _ { i }$ where $f _ { 1 _ { 1 } }$ is the flow if we do not split the client; $f _ { 1 , 2 }$ and $f _ { 1 , 3 }$ are the flows if we split the client once and $f _ { 1 , 4 }$ through $f _ { 1 , 7 }$ are the flows if we split the client twice. These

<table><tr><td>Term</td><td>Meaning</td></tr><tr><td> $i , j , d$ </td><td>indexes for ball, bin and dimension</td></tr><tr><td> $\mathbf { Y } _ { i } , \mathbf { C } _ { j }$ </td><td>Multi-dim vectors of ball and bin sizes</td></tr><tr><td> $W _ { i }$ </td><td>Weight of ball i</td></tr><tr><td> $\alpha _ { i j }$ </td><td>= 1 if ball i is assigned to bin j and 0 otherwise</td></tr><tr><td> $\mathbf { x } _ { i j }$ </td><td>Vector of resources allocated to ball i in bin j</td></tr><tr><td> $f _ { i j }$ </td><td>= 1 if ball i can fit in bin j and 0 otherwise</td></tr></table>

TABLE A.2: Our notation to formulate FFD as a feasibility problem. We use bold to indicate multi-dimensional vectors and capitalize variables, which are typically constants for FFD, but can be variables of the outer problem in MetaOpt.

flows have to satisfy:

$$
\begin{array} { r l } & { 0 \leq f _ { 1 , 1 } \leq d _ { 1 } , } \\ & { 0 \leq f _ { 1 , i } \leq \displaystyle \frac { d _ { 1 } } { 2 } , \mathrm { ~ f o r ~ } i \in \{ 2 , 3 \} } \\ & { 0 \leq f _ { 1 , i } \leq \displaystyle \frac { d _ { 1 } } { 4 } , \mathrm { ~ f o r ~ } i \in \{ 4 , 5 , 6 , 7 \} . } \end{array}
$$

The variable $f _ { 1 , 1 }$ should be zero unless $d _ { 1 } < d _ { \mathrm { t h } }$ (when we do not split clients), which we can achieve using big-M constraints ( §A.3):

$$
f _ { 1 , 1 } \leq \operatorname* { m a x } ( M ( d _ { \mathrm { t h } } - d _ { 1 } ) , 0 ) .
$$

We want $f _ { 1 , 2 }$ and $f _ { 1 , 3 }$ to be exactly zero unless $d _ { 1 } \geq d _ { \mathrm { t h } }$ and $d _ { 1 } / 2 < d _ { \mathrm { t h } }$ , which we can achieve by doing

$$
\begin{array} { r l r } & { f _ { 1 , i } \le \operatorname* { m a x } ( M ( d _ { 1 } - d _ { \mathrm { t h } } + \epsilon ) , 0 ) , } & { \quad \mathrm { f o r } i \in \{ 2 , 3 \} , } \\ & { f _ { 1 , i } \le \operatorname* { m a x } ( M ( d _ { \mathrm { t h } } - d _ { 1 } / 2 ) , 0 ) , } & { \quad \mathrm { f o r } i \in \{ 2 , 3 \} , } \end{array}
$$

where we added the small pre-specified $\epsilon > 0$ to allow for the case where $d _ { 1 } = d _ { \mathrm { t h } } .$ . Lastly, we want $f _ { 1 , 4 }$ through $f _ { 1 , 7 }$ to be exactly zero unless $d _ { 1 } \geq 2 d _ { \mathrm { t h } }$ . We encode this as:

$$
\begin{array} { r } { f _ { 1 , i } \le \operatorname* { m a x } ( M ( d _ { 1 } - 2 d _ { \mathrm { t h } } + \epsilon ) , 0 ) , \quad \mathrm { ~ f o r ~ } i \in \{ 4 , 5 , 6 , 7 \} . } \end{array}
$$

We can replicate this procedure for all $d _ { k }$ and encode POP with client splitting as a convex optimization problem. Once this is done, the techniques in §3.4 apply.

## B Details of Vector Bin Packing

## B.1 Formulation of FFD (First-Fit-Decreasing)

We formulate the first-fit-decreasing heuristic as a feasibility problem (a set of constraints and no objective). Such a formulation allows the bi-level optimization in MetaOpt to become a single-level optimization without a rewrite (§3.3). To our knowledge, this formulation of FFD is novel.

Modeling FFD using MetaOpt’s helper functions. Fig. A.3 (right) shows how users can easily model FFD without having to go through the mathematical details. It also shows the mapping between the helper functions and the pseudocode using different colors.

Details of how we model FFD as an optimization. Table A.2 lists our notation. The model uses binary variables. It is not a scalable method to solve FFD in practical systems, and we propose it only as an effective method to find adversarial inputs for the FFD heuristic.

<table><tr><td></td><td>Bin index j →</td><td></td><td></td></tr><tr><td>Fit  $f _ { i j }$ </td><td>0 0 1</td><td>0</td><td>1</td><td>1</td></tr><tr><td>RHS of Equation 11</td><td>0 1</td><td>240</td><td>450</td><td>4-6</td></tr><tr><td> $\alpha _ { i j }$ </td><td>1-20 0 1</td><td></td><td></td><td>0</td></tr></table>

TABLE A.3: Illustrating how we model first-fit in Equation 11.

Modeling decreasing ball weights: Recall that FFD places the unassigned ball with the largest weight in each iteration. We can use a sorting network [62] to ensure we pick balls in decreasing order. Instead, we propose a simpler alternative:

We observe the ball-weighting functions are a fixed function of the ball size. Let Y be a multi-dimension vector that captures the size of the i’th ball on each dimension. Then, the weight of the i’th ball, $W _ { i } , \mathrm { i s } \sum _ { d } Y _ { i } ^ { d }$ in FFDSum $[ 6 6 ] , \prod _ { d } Y _ { i } ^ { d }$ in FFDProd [72] and $Y _ { i } ^ { 1 } / Y _ { i } ^ { 2 }$ in FFDDiv [67] respectively.<sup>7</sup>

We constrain the input space (ConstrainedSet in Equation 2) to ensure that we assign balls in decreasing order of their weight if we assign them based on their index:

$$
W _ { i } \geq W _ { i + 1 } { \mathrm { ~ } } \forall { \mathsf { i t e m } } i\tag{10}
$$

Modelingfirst-fit: FFD assigns each ball to the first bin that has enough capacity. Let bins be ordered by their index and $\alpha _ { i j }$ be a binary variable with value of 1 iff bin j is the first bin (i.e., the one with the smallest index) that has enough capacity for ball i. We model the first-fit constraint as:

$$
\sum _ { \boldsymbol { \mathrm { b i n } } _ { j } } \alpha _ { i j } = \frac { f _ { i j } + \sum _ { \boldsymbol { \mathrm { b i n } } _ { k < j } } ( 1 - f _ { i k } ) } { j } \mathrm { ~ } \forall \mathrm { i t e m } i , \mathrm { ~ } \forall \boldsymbol { \mathrm { b i n } } _ { j }\tag{11}
$$

(12)

Table A.3 shows an example that illustrates this constraint in action. It is easy to prove that the right-hand-side of Eqn. 11 is 1 for the first bin where the ball can fit (i.e., smallest index in set of bins {j∥ fit $f _ { i j } = 1 \} )$ ) and less than 1 for all other bins. The second constraint is necessary to ensure that $\alpha _ { i j } = 1$ for exactly the first-fitting bin for each ball.

Modeling resource allocation and capacity constraints: We first ensure our allocation is consistent with the ball assignment: we allocate sufficient resources only from the assigned bin (not any other bin). We can do this simply by: $\mathbf { x } _ { i j } \triangleq \mathbf { Y } _ { i } \alpha _ { i j }$ . Here, the resource assigned to a ball i at bin j $( { \bf x } _ { i j } )$ is simply the product of the ball size vector Y with the assignment indicator variable α. But Y is a variable of the outer (or leader) problem, so such equations are non-linear. To linearize, we use a technique similar to what is colloquially known as big-M in optimization literature. Let Z be an appropriately large postive constant, then:

![](images/6dc1148c4402fe7ca5f43665198a000c7b4902657664585113cf9a36e8b47bd8.jpg)  
FIGURE A.3: The pseudocode for FFD and how users can model it in MetaOpt using the helper functions.

$$
x _ { i j } ^ { d } \leq Z \alpha _ { i j } \forall \mathsf { i t e m } i \forall \mathsf { b i n } j \forall \mathsf { d i m } d\tag{13}
$$

$$
\sum _ { \mathsf { b i n } _ { j } } x _ { i j } ^ { d } = Y _ { i } ^ { d } \qquad \forall \mathsf { i t e m } i \forall \mathsf { d i m } d\tag{14}
$$

We define the residual capacity of bin $j$ after placing ball i in it as (remember we allocate ball i only after we place all the balls with a lower index):

$$
\mathbf { r } _ { i j } \triangleq \mathbf { C } _ { j } - \mathbf { Y } _ { i } - \sum _ { \mathrm { b a l l s ~ } u < i } \mathbf { x } _ { u j } \quad \forall \mathsf { i t e m } i \forall \mathsf { b i n } j\tag{15}
$$

The sum on the right captures how much resources we have already allocated to other balls from this bin. We next ensure $f _ { i j }$ is 1 iff the bin j has adequate resources to fit ball i. Let M be some appropriately large positive constant:

$$
\operatorname* { m i n } _ { d } r _ { i j } ^ { d } \leq M f _ { i j } \leq M + \operatorname* { m i n } _ { d } r _ { i j } ^ { d } , \quad \forall \mathsf { i t e m } i \forall \mathsf { b i n } j \forall \mathsf { d i m } d\tag{16}
$$

Here, if ball i fits in bin $j ,$ , the residual capacity $r _ { i j } ^ { d }$ should be greater than 0 across all dimensions d. Therefore, Equation 16 clamps Mf between a positive number and M plus that positive number (remember $r _ { i j }$ is the remaining capacity of bin j after placing ball i in it).<sup>8</sup> Since $f$ is a binary variable, the only feasible assignment in this case is 1. Conversely, if the ball does not fit in a bin, the residual capacity $r _ { i j } ^ { d }$ is below 0 on at least one dimension d and the constraint in Eqn. 16 clamps Mf to be between a negative number and M plus that negative number which forces f to be 0. In practice we set the value of M to be larger than the largest single-dimension bin capacity $( i . e . , \operatorname* { m a x } _ { j , d } C _ { j } ^ { d } )$

Unique solution for FFD: The Equations 11–16 uniquely specify a solution to the iterative first-fit-decreasing heuristic. These constraints are linear even if the ball and bin sizes are variables in the outer problem. This is key because MetaOpt can apply without having to rewrite the heuristic follower.

Counting the number of bins: In this case, MetaOpt seeks inputs that cause the heuristic to use more bins than the optimal. To find such adversarial inputs, the outer (leader) problem needs the number of bins used by FFD:

$$
\mathrm { N u m . \ b i n s { \ u s e d \ b y } \mathsf { F F D } } \triangleq \sum _ { \flat \ i n \ j } \operatorname* { m a x } _ { \flat \mathrm { a l l } \ i } \alpha _ { i j } .\tag{17}
$$

The term simply counts bins that have at least one ball. This is linear (max has a linear rewrite) and does not give rise to any additional concerns.

## B.2 Proof of Theorem 1

Our goal is to show that for any $k > 1$ , an input I exists where FFDSum(I) needs at least 2k bins while OPT(I) only needs k. Since we are proving a lower bound on the approximation ratio of FFDSum, it suffices to show an example for each k. We do this by the following; for every value of $k > 1$ , we can find m and $p$ such that $k = 2 m + 3 p$ and $p \in \{ 0 , 1 \}$ . Then, we create an example consisting of 6m + 9p balls where $\mathsf { F F D S u m } ( \mathbb { Z } ) = 2 0 \mathsf { P T } ( \mathbb { Z } ) = 2 k$ . We show the constructed example in Table A.4 along with the allocation from OPT and FFDSum.

## C Details of Packet Scheduling Heuristics

We describe how we model SP-PIFO [5] and AIFO [74] as feasibility problems. These formulations are to the best of our knowledge novel. Table A.5 lists our general notations, and Table A.6 and Table A.7 show our specific notations for SP-PIFO and AIFO respectively.

Definition (Ranks and Priorities). Packet scheduling papers [5, 74] use both ranks and priorities: a packet with a higher rank has a lower priority and vice-versa. If a packet has rank $R _ { p } { \mathrm { , } }$ , and $R _ { m a x }$ is the maximum possible rank, we can compute the the packet’s priority by $R _ { m a x } - R _ { p }$ . This ensures that all the packets with a rank lower than $R _ { p }$ have higher priority values, and all those with a rank higher than $R _ { p }$ have lower priority values.

<table><tr><td rowspan=1 colspan=1>BallID</td><td rowspan=1 colspan=1>BallSize</td><td rowspan=1 colspan=1>Weight</td><td rowspan=1 colspan=5>Num</td><td rowspan=1 colspan=1>Bin ID(OPT)</td><td rowspan=1 colspan=1>Bin ID(FFD)</td></tr><tr><td rowspan=1 colspan=1>1</td><td rowspan=1 colspan=1>[0.92, 0.00]</td><td rowspan=1 colspan=1>0.92</td><td rowspan=1 colspan=5>m</td><td rowspan=1 colspan=1>B1</td><td rowspan=1 colspan=1>B1</td></tr><tr><td rowspan=1 colspan=1>2</td><td rowspan=1 colspan=1>[0.91, 0.01]</td><td rowspan=1 colspan=1>0.92</td><td rowspan=1 colspan=5>m</td><td rowspan=1 colspan=1>B2</td><td rowspan=1 colspan=1>B2</td></tr><tr><td rowspan=1 colspan=1>3</td><td rowspan=1 colspan=1>[0.48, 0.20]</td><td rowspan=1 colspan=1>0.68</td><td rowspan=2 colspan=5></td><td rowspan=1 colspan=1>C1</td><td rowspan=1 colspan=1>C1</td></tr><tr><td rowspan=1 colspan=1>4</td><td rowspan=1 colspan=1>[0.68, 0.00]</td><td rowspan=1 colspan=1>0.68</td><td rowspan=1 colspan=2></td><td rowspan=1 colspan=1>C2</td><td rowspan=1 colspan=1>C2</td></tr><tr><td rowspan=1 colspan=1>5</td><td rowspan=1 colspan=1>[0.52, 0.12]</td><td rowspan=1 colspan=1>0.64</td><td rowspan=3 colspan=4></td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>C3</td><td rowspan=1 colspan=1>C1</td></tr><tr><td rowspan=2 colspan=1>6</td><td rowspan=2 colspan=1>[0.32, 0.32]</td><td rowspan=2 colspan=1>0.64</td><td></td><td></td><td></td></tr><tr><td rowspan=1 colspan=4></td><td rowspan=1 colspan=3></td><td rowspan=1 colspan=1>C3</td><td rowspan=1 colspan=1>C2</td></tr><tr><td rowspan=2 colspan=1>7</td><td rowspan=2 colspan=1>[0.19, 0.45]</td><td rowspan=2 colspan=1>0.64</td><td rowspan=6 colspan=1></td><td></td><td rowspan=2 colspan=3>× p</td><td rowspan=2 colspan=1>p</td><td></td><td></td></tr><tr><td></td><td rowspan=1 colspan=1>C2</td><td rowspan=1 colspan=1>C3</td></tr><tr><td rowspan=3 colspan=1>8</td><td rowspan=3 colspan=1>[0.42, 0.22]</td><td rowspan=3 colspan=1>0.64</td><td></td><td></td><td></td><td></td><td></td><td></td></tr><tr><td rowspan=4 colspan=3></td><td></td><td rowspan=2 colspan=1></td><td></td><td></td></tr><tr><td></td><td rowspan=1 colspan=1>C1</td><td rowspan=1 colspan=1>C3</td></tr><tr><td rowspan=1 colspan=1>9</td><td rowspan=1 colspan=1>[0.10, 0.54]</td><td rowspan=1 colspan=1>0.64</td><td rowspan=1 colspan=3></td><td rowspan=1 colspan=1>C1</td><td rowspan=1 colspan=1>C4</td></tr><tr><td rowspan=1 colspan=1>10</td><td rowspan=1 colspan=1>[0.10, 0.54]</td><td rowspan=1 colspan=1>0.64</td><td rowspan=2 colspan=5></td><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1></td></tr><tr><td rowspan=1 colspan=1>11</td><td rowspan=1 colspan=1>[0.10, 0.53]</td><td rowspan=1 colspan=1>0.63</td><td rowspan=1 colspan=1>C3</td><td rowspan=1 colspan=1>C6</td></tr><tr><td rowspan=1 colspan=1>12</td><td rowspan=1 colspan=1>[0.06, 0.48]</td><td rowspan=1 colspan=1>0.54</td><td rowspan=1 colspan=5>m</td><td rowspan=1 colspan=1>B2</td><td rowspan=1 colspan=1>B1</td></tr><tr><td rowspan=1 colspan=1>13</td><td rowspan=1 colspan=1>[0.07, 0.47]</td><td rowspan=1 colspan=1>0.54</td><td rowspan=1 colspan=5>m</td><td rowspan=1 colspan=1>B1</td><td rowspan=1 colspan=1>B2</td></tr><tr><td rowspan=1 colspan=1>14</td><td rowspan=1 colspan=1>[0.01, 0.53]</td><td rowspan=1 colspan=1>0.54</td><td rowspan=1 colspan=5>m</td><td rowspan=1 colspan=1>B1</td><td rowspan=1 colspan=1>B3</td></tr><tr><td rowspan=1 colspan=1>15</td><td rowspan=1 colspan=1>[0.03, 0.51]</td><td rowspan=1 colspan=1>0.54</td><td rowspan=1 colspan=5>m</td><td rowspan=1 colspan=1>B2</td><td rowspan=1 colspan=1>B4</td></tr></table>

TABLE A.4: Constructed example to prove the approximation ratio of 2d-FFDSum is always lower bounded by 2 for any value of ${ \mathsf { O P T } } ( { \mathcal { T } } ) > 1$

## C.1 Formulation of SP-PIFO

SP-PIFO approximates PIFO [64] using n strict priority FIFO queues. It keeps a packet rank for each queue (i.e., queue rank) that shows the lower bound on packet ranks the queue admits. For each packet, it starts from the lowest priority queue until it finds the first queue that can admit the packet (packet rank ≥ queue rank). If a queue admits the packet, SP-PIFO adds the packet to the queue and updates the queue rank to the recently admitted packet’s rank (i.e., push up). If none of the queues admit the packet (packet rank < highest-priority queue rank), it reduces the rank of all the queues such that the highest-priority queue can admit the packet (i.e., push down). Fig. A.4 (left) shows the pseudocode for SP-PIFO.

Modeling SP-PIFO using MetaOpt’s helper functions. Fig. A.4 (right) shows how users can easily model SP-PIFO without having to go through the mathematical details. It also shows the mapping between the helper functions and the pseudocode using different colors.

Modeling push down. SP-PIFO reduces the rank of all the queues if none of the queues can admit the packet. This happens when the rank of the highest priority queue is higher than the packet rank $( R _ { p } )$ . We model this as:

$$
\hat { l } _ { q } ^ { p } = l _ { q } ^ { p - 1 } + m a x ( 0 , l _ { N } ^ { p - 1 } - R _ { p } )\tag{18}
$$

This constraint keeps the queue ranks the same if the packet rank $R _ { p }$ is greater than the highest priority queue $l _ { N } ^ { p - 1 }$ . Otherwise, it applies push down and reduces the rank of all the queues so that the highest priority queue can admit the packet (after the update, the rank of highest priority queue N is the same as packet rank $R _ { p } )$

<table><tr><td>Term</td><td>Meaning</td></tr><tr><td> $P , p$ </td><td>Number of packets and index for packet</td></tr><tr><td> $R _ { m a x } , R _ { p }$ </td><td>Maximum rank and Rank of packet p</td></tr><tr><td> $w _ { p }$ </td><td>Weight of packet p</td></tr><tr><td> $d _ { p j }$ </td><td>= 1 if packet p dequeued after j  $\mathbf { \partial } , \mathbf { o . w . } = 0$ </td></tr></table>

TABLE A.5: Our notation for formulating packet scheduling heuristics as feasibility problems. We capitalize variables which are typically constants for heuristic but can be variables of the outer problem in MetaOpt.

<table><tr><td>Term</td><td>Meaning</td></tr><tr><td> $N , q$ </td><td>number of queues, and index for queue</td></tr><tr><td> $1 ^ { p - 1 }$ </td><td>vector of queue ranks when deciding for packet p</td></tr><tr><td> $\hat { \mathbf { l } } ^ { p }$ </td><td>vector of queue ranks after push down for packet p</td></tr><tr><td> $x _ { p q }$ </td><td>= 1 if packet p is in queue q, o.w. =0</td></tr><tr><td colspan="2">TABLE A.6: Additional Notations for SP-PIFO.</td></tr></table>

Deciding on the proper queue. Recall SP-PIFO adds a packet to the queue with the lowest priority among the ones that can admit the packet; that is the q that admits the packet $( R _ { p } \geq \hat { l } _ { q } ^ { p } )$ but the one lower priority queue $q - 1$ does not admit the packet $( R _ { p } < \hat { l } _ { q - 1 } ^ { p } )$ . We model this as following:

$$
M x _ { p q } \leq M + R _ { p } - \hat { l } _ { q } ^ { p } \qquad \forall p \mathop { \mathbf { a c k e t } } p \forall q \mathop { \mathbf { u e u e } } q\tag{19}
$$

$$
M x _ { p q } \leq M + \hat { l } _ { q - 1 } ^ { p } - R _ { p } - \epsilon \forall { \mathsf { p a c k e t } } p \forall { \mathsf { q u e u e } } q\tag{20}
$$

$$
\sum _ { q } x _ { p q } = 1
$$

$$
\forall \mathsf { p a c k e t } p\tag{21}
$$

where M is a large constant $( \geq R _ { m a x } )$ and ϵ is a small constant $( < 1 )$ . The first constraint ensures a queue with rank greater than the rank of the packet does not admit the packet (if $R _ { p } < \hat { l } _ { q } ^ { p }$ , the constraint forces $x _ { p q }$ to 0). The second constraint ensures a queue does not admit the packet if a lower priority queue admits the packet (if $R _ { p } \geq \hat { l } _ { q - 1 } ^ { p }$ , the constraint forces $x _ { p q } \mathrm { \ t o ) }$ . The last constraint forces the optimization to place the packet in one of the queues.

Modeling push up. Recall SP-PIFO updates the rank of the queue to the most recently admitted packet’s rank. We model this as:

$$
l _ { q } ^ { p } = \hat { l } _ { q } ^ { p } + x _ { p q } ( R _ { p } - \hat { l } _ { q } ^ { p } ) \ \forall \mathsf { p a c k e t } p \ \forall \mathsf { q u e u e } q\tag{22}
$$

This constraint only updates the rank of queue q to $R _ { p }$ if the packet is placed in the queue $( x _ { p q } = 1 )$ . We can linearize this constraint [22].

Unique solution for SP-PIFO. We can combine these constraints to uniquely specify SP-PIFO’s decisions on a sequence of incoming packets. All these constraints are linear or linearizable using standard techniques even though packet ranks are variables in the outer problem.

![](images/e0de097822fec9eb3e32efbd7b1d48d8af0bd59b56a9bebbbffbb9b6f470f0fd.jpg)  
FIGURE A.4: The pseudocode for SP-PIFO and how users can model it in MetaOpt using the helper functions.

Computing weighted average delay. We measure the gap in terms of the average delay of forwarding packets weighted by their priority. To measure delay of a packet, we count how many packets SP-PIFO decides to dequeue before it. Let $d _ { p j }$ indicate whether packet $p$ is dequeued after packet j. We model the weighted average delay as:

$$
\mathrm { W e i g h t e d ~ a v g ~ d e l a y } = \frac { 1 } { P } \sum _ { \mathsf { p k t } p , j \neq p } ( R _ { m a x } - R _ { p } ) d _ { p j }\tag{23}
$$

Next, we define $d _ { p j }$ . We first assign weights to the packets such that the weights respect the order in which the packets should be dequeued (a packet p has a higher weight than j if it should be dequeued before $j )$ . We assign weights $w _ { p }$ as:

$$
w _ { p } = - p + \sum _ { { \mathfrak { q u e u e q } } } q P x _ { p q }\tag{24}
$$

This weighting guarantees that (1) a packet from a higher priority queue always has a higher weight than a packet from a lower priority queue, and (2) among the packets in the same priority queue, the one arrived earlier has a higher weight. Packet p is dequeued after packet j if the weight of packet j is higher.

$$
w _ { j } - w _ { p } \leq M d _ { p j } \leq M + w _ { j } - w _ { p } ~ \forall \mathsf { p a c k e t s } p , j\tag{25}
$$

Note that weights are unique.

## C.2 Formulation of AIFO

AIFO [74] is an admission control on top of a FIFO queue that tries to approximate the same set of packets a PIFO queue would admit and is specifically designed for shallow buffers. AIFO keeps a window of recently seen packet ranks and computes the relative rank of the new packet with respect to this window. Then, it compares this quantile estimate with the fraction of available space in the queue (multiplied by some constant burst factor). If the quantile is lower or equal, AIFO admits the packet. Otherwise, it drops the packet.

Finding quantile estimate. Recall that AIFO computes how many packets in its recent window have lower ranks than an incomming packet p. We model this as:

$$
\begin{array} { c } { { R _ { p } - R _ { j } \le M g _ { p j } \le M + R _ { p } - R _ { j } - \epsilon } } \\ { { \forall \mathsf { p a c k e t } p \forall \mathsf { p a c k e t } j : p - K \le j \le p - 1 } } \\ { { g _ { p } = \displaystyle \sum _ { \mathsf { p k t } j : p - K \le j \le p } g _ { p j } } } \end{array}\tag{26}
$$

(27)

where M is a large constant $( M \geq R _ { m a x } )$ and ϵ is a small constant $( \epsilon < 1 )$ . Observe that the first constraint compares the current packet with the last K packets (the ones in the window). For every pair, if $R _ { p } > R _ { j }$ , the left constraint in Equation 26 forces $M g _ { p j }$ to be positive and consequently $g _ { p j } = 1$ (packet j in the window has a lower rank). If $R _ { p } \leq R _ { j }$ the right constraint forces $g _ { p j }$ to be 0. Equation 27 keeps track of the number of packets in the window with rank less than the rank of packet $p .$ For packets $p < K$ , we add some additional variables that represent the rank of packets arrived and departed before this sequence.

<table><tr><td>Term</td><td>Meaning</td></tr><tr><td>B</td><td>burst factor</td></tr><tr><td> $C$ </td><td>queue size in the number of packets</td></tr><tr><td> $a _ { p }$ </td><td>1 if packet p is admitted, = 0 if dropped</td></tr><tr><td> $K$ </td><td>number of samples in the window to estimate the quantile</td></tr><tr><td> $g _ { p }$ </td><td>number of packet ranks in the window smaller than rank of packet p</td></tr><tr><td> $g _ { p j }$ </td><td>1 if rank of packet j in the window is smaller than rank of packet  $\mathit { \Delta } _ { p }$ </td></tr></table>

TABLE A.7: Additional Notations for AIFO.

Deciding to admit or drop. Recall that AIFO admits the packet if the quantile estimate of the current packet rank is less than some factor of the available capacity of the queue. We model this as:

$$
\hat { c } _ { p } = B \frac { C - \sum _ { \mathsf { p k t } \ i < p } a _ { i } } { C } \quad \forall \mathsf { p a c k e t } p\tag{28}
$$

$$
\hat { c } _ { p } - g _ { p } + \epsilon \le Z a _ { p } \le Z + \hat { c } _ { p } - g _ { p } ~ \forall \mathsf { p a c k e t } p\tag{29}
$$

where $Z$ is a large constant $( \geq$ maximum of window size and queue size). The first constraint computes the fraction of available capacity multipled by a constant (burst factor in [74]) and the second constraint ensures $a _ { p } = 0 ~ ( i . e .$ , we drop the packet) if the quantile estimate is higher than the available capacity metric $\hat { c } _ { p }$ and $a _ { p } = 1$ otherwise.

Computing the final ordering of packet is similar to SP-PIFO. These constraints in combination find AIFO’s unique solution. All the constraints are also linear.

## C.3 Proof of Theorem 2

We use the same approach as our proof for FFDSum. We show a constructive example that matches the gap. In our example, first p packets with the lowest rank (=0) arrive, then 1 packet with the highest possible rank $( = R _ { m a x } )$ , and finally, $p ^ { * }$ packets with the second highest possible rank $( = R _ { m a x } - 1 )$

Given this sequence of packets; SP-PIFO first adds all the p packets with the lowest rank to the lowest priority queue and then, updates the queue rank to 0 (i.e., push up). Then, it adds the highest rank packet to the lowest priority queue and updates the queue rank to $R _ { m a x } .$ Lowest priority queue can not admit the packets with ran $\scriptstyle \mathrm { k } = R _ { m a x } - 1$ anymore because the condition to admit a packet is that the queue rank should be lower than the packet rank. So, all the $p ^ { * }$ packets are enqueued in a higher priority queue. As a result, all these $p ^ { * }$ packets are going to be forwarded before the p packets with highest priority (Fig. A.5 shows this using an example).

We can compute the weighted sum of packet delays for SP-PIFO and PIFO as:

![](images/9c7868aed61b989b9ca9c17cc9d8362dacfd72753eb4091498631b81184986c9.jpg)  
FIGURE A.5: Example of the input trace for SP-PIFO when $R _ { m a x } = 8 .$ . In this case, SP-PIFO dequeues all the packets with the lowest rank (highest priority) after all the second lowest priority packets $( r = R _ { m a x } - 1 )$ . Packets arrived earlier are on the right side of the queue.

$$
\mathsf { W d e l a y } _ { \mathsf { P l F O } } = \frac { R _ { m a x } p ( p - 1 ) } { 2 } + p p ^ { * } + \frac { p ^ { * } ( p ^ { * } - 1 ) } { 2 }\tag{30}
$$

$$
\mathsf { W d e l a y } _ { \mathsf { S P - P l F O } } = \frac { p ^ { * } ( p ^ { * } - 1 ) } { 2 } + R _ { m a x } p p ^ { * } + \frac { R _ { m a x } p ( p - 1 ) } { 2 }\tag{31}
$$

We can compute the difference in the weighted sum of delays as:

$$
\begin{array} { r } { \mathsf { W d e l a y } _ { \mathsf { S P - P l F O } } - \mathsf { W d e l a y } _ { \mathsf { P l F O } } = ( R _ { m a x } - 1 ) p p ^ { * } \qquad } \\ { = ( R _ { m a x } - 1 ) ( N - 1 - p ) p } \end{array}\tag{32}
$$

Note that $p + p ^ { * } = N - 1$ . We can derive Theorem 2 by finding the maximum of Equation 32.

## D List of MetaOpt Helper Function

Table A.8 lists the helper functions in MetaOpt. MetaOpt internally and automatically translates these into constraints. For specific use cases, please refer to Fig. A.1 for DP, Fig. A.3 for FFD, and Fig. A.4 for SP-PIFO.

## E Black-box search methods

We next describe our baselines in more detail. We compared MetaOpt to these baselines in §4.

Random search. This strawman solution picks random inputs, computes the gap, and returns the input that resulted in the maximum gap after .

Hill climbing is a simple local search algorithm. It first randomly chooses an arbitrary input ${ \bf d } _ { 0 }$ and then generates its neighbors $( \mathbf { d } _ { a u x } ) \colon$ it adds to ${ \bf d } _ { 0 }$ a value, which it draws from a zero-mean $\sigma ^ { 2 } .$ -variance Gaussian distribution. If this neighboring input increases the gap the hill climber moves to it. Otherwise it draws another neighbor.

The hill climber repeats these steps until it fails to make progress and terminates. This happens when it fails to increase the gap for K consecutive iterations. The hill climber outputs its current solution as a local maximum once it terminates (Algorithm 1).

Helper Function Description   
IfThen(b, [(x<sub>i</sub>, F<sub>i</sub>())]) if binary variable b = 1 then $x _ { i } = F _ { i } ( )$ for all i.   
IfThenElse(b, [x<sub>i</sub>, F<sub>i</sub>()], [(y<sub>j</sub>, G<sub>j</sub>())]) if binary variable b = 1 then $x _ { i } = F _ { i } ( )$ for all i, otherwise $y _ { j } = G _ { j } ( )$ for all j.   
b = AllLeq([x<sub>i</sub>], A) b = 1 if all x s are ≤ a constant A, otherwise $b = 0 .$   
b = IsLeq(x, y) b = 1 if $x \leq y ,$ otherwise $b = 0 .$   
b = AllEq([x<sub>i</sub>], A) b = 1 if all $x _ { i } \mathbf { s }$ are = a constant A, otherwise $b = 0 .$   
b = AND([u<sub>i</sub>]) b = 1 if all u s are = 1, otherwise $b = 0 .$   
b = OR([u<sub>i</sub>]) b = 1 if at least one $u _ { i } = 1 ,$ otherwise $b = 0 .$   
Linearizes multiplication of a binary variable u and a continuous variable x.   
y = Multiplication(u, x)   
(Internally, we choose a simpler encoding if x is non-negative)   
y = MAX([x<sub>i</sub>], A) y = maximum of $x _ { i } \mathbf { s }$ and a constant A.   
y = MIN([x<sub>i</sub>], A) y = minimum of $x _ { i } \mathbf { s }$ and a constant A.   
$[ \mathsf { b } _ { \mathsf { i } } ] = \mathsf { F i n d L a r g e s t V a l u e } ( [ \mathsf { x } _ { \mathsf { i } } ] , [ \mathsf { u } _ { \mathsf { i } } ] )$ $b _ { i } = 1 \mathrm { i f } x _ { i }$ $u _ { j } = 1 ,$ , otherwise is the largest among the group of variables $b _ { i } = 0 .$ At least one $b _ { i } = 1 .$ $x _ { j }$ with corresponding   
$b _ { i } = 1 \mathrm { i f } x _ { i }$ is the smallest among the group of variables $x _ { j }$ with corresponding   
[b<sub>i</sub>] = FindSmallestValue([x<sub>i</sub>], [u<sub>i</sub>])   
$u _ { j } = 1 ,$ , otherwise $b _ { i } = 0 .$ At least one $b _ { i } = 1 .$   
r = Rank(y, [x<sub>i</sub>]) r = rank of variable y among the group of variables $[ x _ { i } ]$ (quantile).   
Forces $v = 0 { \mathrm { ~ i f ~ } } x \leq y$ (users can model this with IfThen, but this one is cus-  
ForceToZeroIfLeq(v, x, y)   
tomized and faster). Internally, we choose a simpler encoding if v is binary.

TABLE A.8: MetaOpt’s helper functions. (b and u are binary variables, and x and y are continuous variables)

Algorithm 1 Hill climbing   
Input: $\mathbf { d } _ { 0 } , \sigma ^ { 2 } , K$   
$\mathbf { d }  \mathbf { d } _ { 0 } , \ k  0$   
while $k < K$ do   
d<sub>aux</sub> ← max $( \mathbf { d } + \mathbf { z } , \mathbf { 0 } )$ where $\mathbf z \sim \mathcal N ( \mathbf 0 , \sigma ^ { 2 } \mathbf I )$   
if gap $( \mathbf { d } _ { \mathrm { a u x } } ) { \dot { > } }$ gap(d) then d $1  \mathbf { d } _ { \mathrm { a u x } } ,$ k ← −1 end if   
$k \gets k + 1$   
end while   
Output: d

We re-run the hill climber $M _ { \mathrm { h c } }$ times with different initial inputs and return the solution that produces the maximum gap to minimize the impact of the starting point.

Simulated annealing refines hill-climbing and seeks to avoid getting trapped in a local maxima [45]. The difference between the two algorithms is simulated annealing may still (with some probability) move to a neighboring input even if that input does not improve the gap.

Simulated annealing gradually decreases the probability of moving to inputs that do not change the gap: it defines a temperature term, $t _ { p } ,$ which it decreases every $K _ { p }$ iterations to $t _ { p + 1 } = \gamma t _ { p }$ . Here, $0 < \gamma < 1$ which ensures $t _ { p } \to 0 .$ $\mathrm { I f ~ g a p } ( \mathbf { d } _ { \mathrm { a u x } } ) \leq \mathrm { g a p } ( \mathbf { d } )$ , we have d $ \mathbf { d } _ { \mathrm { a u x } }$ with probability $\exp ( \frac { \mathrm { g a p } ( \mathbf { d } _ { \mathrm { a u x } } ) - \mathrm { g a p } ( \mathbf { d } ) } { t _ { p } } )$ . We repeat the process $M _ { \mathrm { s a } }$ times

and return the best solution.

Hill climbing vs simulated annealing. Hill climbing has less parameters and is better suited for smooth optimizations where there are few local-optima. But simulated annealing is better suited for intricate non-convex optimizations with many local-optima because its exploration phase, although slower, allows it to avoid local optima and works better in the long run.

Both of these algorithms have a number of hyperparameters: we run grid-search to find the ones that produce the highest gap.