![](images/61c187748f2036ce38667b9f6f87634853ae8dc6b5a1b10c619a1056c2e16493.jpg)

# From Address Blocks to Authorized Prefixes: Redesigning RPKI ROV with a Hierarchical Hashing Scheme for Fast and Memory-Efficient Validation

Zedong Ni, Computer Network Information Center, Chinese Academy of Sciences; and School of Cyber Science & Engineering, Southeast University; Yinbo Xu, Hui Zou, and Yanbiao Li, Computer Network Information Center, Chinese Academy of Sciences; and University of   
Chinese Academy of Sciences; Guang Cheng, School of Cyber Science & Engineering, Southeast   
University; and Purple Mountain Laboratories; Gaogang Xie, Computer Network Information Center, Chinese Academy of Sciences; and University of Chinese Academy of Sciences

https://www.usenix.org/conference/nsdi25/presentation/ni

This paper is included in the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation.

April 28–30, 2025 • Philadelphia, PA, USA

978-1-939133-46-5

Open access to the Proceedings of the 22nd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of Science and Technology

# From Address Blocks to Authorized Prefixes: Redesigning RPKI ROV with a Hierarchical Hashing Scheme for Fast and Memory-Efficient Validation

Zedong Ni<sup>1,2,#</sup>, Yinbo Xu<sup>1,3,#</sup>, Hui Zou<sup>1,3</sup>, Yanbiao Li<sup>1,3,\*</sup>, Guang Cheng<sup>2,4</sup>, and Gaogang Xie<sup>1,3,\*</sup>

<sup>1</sup>Computer Network Information Center, Chinese Academy of Sciences <sup>2</sup>School of Cyber Science & Engineering, Southeast University <sup>3</sup>University of Chinese Academy of Sciences <sup>4</sup>Purple Mountain Laboratories

## Abstract

Route Origin Validation (ROV) with Route Origin Authorizations (ROAs), built on top of the Resource Public Key Infrastructure (RPKI), serves as the only formally standardized and production-grade defense mechanism against route hijackings in global interdomain routing infrastructures. However, the widespread adoption of RPKI has introduced escalating scalability challenges in validating high volumes of route messages against massive ROA entries.

In this paper, we attribute the performance bottleneck of existing ROV schemes to their underlying validation model, where the route is matched against rules in the form of address blocks. To overcome this bottleneck, we propose the Authorized Prefix (AP) model that enables validation at the prefix granularity, and redesign RPKI ROV based on this new model with a hierarchical hashing scheme named h<sup>2</sup>ROV. Extensive evaluations verify h<sup>2</sup>ROV’s superiority over state-of-the-art approaches in IPv4, with a speedup of 1.7× ∼ 9.8× in validation and a reduction of 49.3% ∼ 86.6% in memory consumption. System emulations using real-world network topologies further demonstrate h<sup>2</sup>ROV confines its impact to routing convergence to below 8.5% during update burst events, while reducing ROV-induced delays by 30.4% ∼ 64.7% compared to existing solutions.

## 1 Introduction

## 1.1 BGP Security and Route Origin Validation

The Border Gateway Protocol (BGP) [1] is a fundamental building block of the Internet, which enables reachability information exchange among autonomous systems (ASes). Despite its critical role in maintaining global connectivity, BGP exhibits inherent vulnerabilities to malicious exploitation, particularly route hijacking attacks that can propagate invalid routing announcements across AS boundaries, causing persistent and large-scale disruptions to the global Internet.

To mitigate these threats, Route Origin Validation (ROV) has emerged as the sole standardized and production-ready security mechanism. Built upon the Resource Public Key Infrastructure (RPKI) [2], ROV utilizes cryptographically signed Route Origin Authorizations (ROAs) to establish a trust anchor for BGP route origination. Network operators implement ROV through router-side verification processes that cross-check advertised BGP routes against RPKI-validated ROAs, thereby identifying and filtering unauthorized origin AS claims.

## 1.2 Concerns about the Efficiency of ROV

While ROV significantly enhances the security of BGP route origination, its effectiveness remains constrained by incomplete global RPKI adoption. Notably, despite ROAs covering over 50% of BGP route prefixes, only approximately 12% of ASes actively enforce ROV in production networks [3]. This adoption gap persists even among operators with deployed ROAs, highlighting systemic barriers beyond mere infrastructure readiness. A longitudinal study [4] identifies operational efficiency concerns as the primary deterrent to ROV adoption.

ROV introduces two critical operational challenges for routers. First, the validation process imposes per-route computational overhead, requiring real-time verification of ROAs against BGP routes. Second, the sequential validation of bulk routing updates compounds latency, directly impacting BGP convergence—a key performance metric for global routing stability. Our experimental analysis reveals that stateof-the-art ROV implementations increase BGP convergence time by 8.0% ∼ 25.6% under update bursts<sup>1</sup>, a frequent phenomenon driven by recurring route anomalies (e.g., misconfigurations and hijacks). Worse still, inefficient ROV introduces a new attack vector, enabling adversaries to overwhelm ROVenforcing routers by amplifying validation overhead [6].

Another concern arises from ROV’s escalating storage demands as RPKI adoption increases. Our empirical analysis demonstrates that contemporary ROV implementations exhibit memory footprints approaching parity with the core Routing Information Base (Table 3, Appendix D.1). This substantial overhead originates from two fundamental requirements: 1) maintaining synchronized replicas of cryptographically validated ROA entries, and 2) supporting specialized lookup structures for accelerated route validation processes. These combined components directly compete with allocation priorities for essential routing functions, creating an operational paradox where network operators face pressure to disable ROV - despite its security benefits - to preserve baseline routing stability.

## 1.3 Prior Arts and Limitations

Existing research has explored two dominant approaches to optimize ROV performance: hash-based and trie-based validation architectures. Hash-based methods [7] organize ROAs in hash tables, achieving memory efficiency by compressing prefix-to-AS mappings. Nevertheless, this approach increases validation latency, as resolving super/prefix containment requires multiple hash probes. Conversely, trie-based implementations [6–8] improve validation speed by structuring address blocks into hierarchical prefix trees, achieving O(log n) lookup times. However, they introduce higher memory overhead due to trie node proliferation.

Although existing optimizations partially mitigate ROV inefficiencies, our large-scale emulations demonstrate that both trie- and hash-based architectures exhibit critical scalability limitations under projected RPKI adoption trajectories. Specifically, the accelerating coverage of BGP routes by ROAs will substantially increase the proportion of ROVvalidated routes. Counterintuitively, validation latency in stateof-the-art systems sharply increases with valid route volume. This divergence leads to an operational dilemma: improved security via RPKI adoption directly degrades real-time route processing capabilities.

## 1.4 Key Insights and Our Contributions

Regarding the aforementioned challenge in ROV with existing solutions, we conduct a comprehensive investigation to identify the root cause of their performance bottlenecks. Our systematic analysis reveals that the fundamental limitation stems from inherent deficiencies in the conventional validation model [9]. To address this critical issue, we propose a groundbreaking Authorized Prefix (AP) validation framework in Section 3, a novel paradigm that establishes two pivotal advancements: (1) superior operational efficiency compared to the traditional model especially when valid route volume is large, and (2) guaranteed equivalence in validation accuracy through formal verification.

Then, in Section 4, we present h<sup>2</sup>ROV, a hierarchical hashing scheme for fast and memory-efficient ROV based on the AP model. It employs two hierarchical hash tables to manage authorized prefixes extracted from ROAs with bitmap encod ing, enabling ROV at prefix granularity. We further propose two optimizations to improve its validation performance in IPv4 and IPv6 respectively. In addition, we validate h<sup>2</sup>ROV’s practical applicability through a reference implementation integrated with two widely-deployed open-source software routers, FRRouting<sup>2</sup> and BIRD<sup>3</sup>, in Section 5.

At last, in Section 6, we evaluate h<sup>2</sup>ROV using real-world RPKI repositories, BGP routing tables and update traces from operational networks. Compared to state-of-the-art ROV solutions, h<sup>2</sup>ROV reduces memory usage by 49.3% ∼ 86.6% and accelerates IPv4 route validation by 1.7 ∼ 9.8 times. System emulations using real-world network topologies further demonstrate h<sup>2</sup>ROV mitigates ROV-induced routing convergence delays by up to 64.7%, outperforming conventional validation architectures under routing instability scenarios.

## 2 Background and Motivation

## 2.1 Route Origin Authorizations

As defined in RFC 9582 [10], an ROA is a cryptographically signed object, containing an ASN and a sequence of ipAddrBlocks. An ipAddrBlock encodes a tuple (IP Prefix, maxLength), encompassing all sub-prefixes of IP Prefix with prefix lengths up to the specified maxLength. We call such a tuple as an address block (AB). The Replying Party (RP) retrieves ROAs from the RPKI repository and vali dates them locally. Then, all validated ROAs are distributed to routers via the RPKI-to-Router (RTR) protocol [11]. Routers receive these ROAs and extract the key authorization information to guide the ROV process. We define the extracted authorization information as ROV rules. Additionally, to clarify terminology, in this paper, references to ROAs specifically denote an AB paired with its authorized AS, represented by the tuple (IP Prefix, maxLength, ASN), abbreviated as (pfx, ml, ao).

## 2.2 ROV Model with Address Blocks

Current ROV schemes validate BGP routes using a list of ROV rules, where each ROV rule, extracted from received ROAs, can be represented as a tuple (pfx, ml, ao) comprising an AB and its authorized AS [9]. We define the AB model as the ROV model that uses AB-based ROV rules. Validity states of the AB model is defined as follows.

Definition 1 Let r denote a route, represented as a tuple (rp, ro), where rp is the route prefix and ro is the origin ASN.

<table><tr><td colspan="2">Prefix-to-ASN Mappings</td></tr><tr><td>192.0.2.0/25, AS X</td><td>192.0.2.64/31, AS Z</td></tr><tr><td>192.0.2.64/26, AS Y</td><td>192.0.2.64/32, AS Z</td></tr><tr><td>192.0.2.64/27, AS Y 192.0.2.96/27, AS Y</td><td>192.0.2.65/32, AS Z</td></tr></table>

![](images/07b407e7dc11fea3e85c82149b86c4ab450536e384a2ffb4677ccbd59d8940f7.jpg)  
Figure 1: Prefix-to-ASN Mappings.  
Figure 2: List of ROV rules.

Definition 2 Let $\left| p _ { i } \right|$ denote the prefix length of p<sub>i</sub>. $p _ { i } \subseteq p _ { j }$ means $p _ { i }$ is a sub-prefix of $\dot { p } _ { j }$

Definition 3 Validity states: Given a list ofROV rules RL and a route r, the validity state can be valid, invalid, or notFound. Valid means $\exists R \in R L ,$ , R matches r. Invalid means $( \exists R \in R L$ R covers r) $\textstyle \bigwedge \left( \forall R \in R L \right.$ , R covers $r \implies R$ does not match r). NotFound means $\forall R \in R L$ , R does not cover r.

Definition 4 Cover/Match: Given an ROV rule R and a route r, R covers r means $r . r p \subseteq R . p f x .$ . R matches r means R covers r∧|r.rp|≤ R.ml $\land r . r o = R . a o .$

In the AB model, two conditions are defined: ExistCover (EC), which finds an ROV rule that covers route r, and Check-Match (CM), which examines whether the covering ROV rule R satisfies R.ml ${ \geq } | r . r p | { \land } R . a o = r . r o .$ If the EC condition fails, the ROV result is notFound. Otherwise, if both EC and CM conditions are met, the ROV result is valid. In this case, the EC and CM conditions are performed α times, where α ranges from 1 to n, with n being the number of ROV rules covering r in RL. If the EC condition is satisfied but the CM condition is not, the ROV result is invalid, and both conditions are performed n times. We abstract a decision tree from the AB model, namely the CoverFirst (CF) tree, as shown in Figure 3.

## 2.3 Hanging ROA and Bitmap Encoding

Hanging ROA (h-ROA) is a bitmap-based encoding scheme for ROAs [12]. It encodes authorized prefixes within ROAs into split sub-trees. In this way, an ROA is transformed into an ASN and a list of encoded sub-trees, each represented as a tuple (id, bm). The id uniquely identifies each sub-tree, derived from the root prefix of that sub-tree. The operation of computing id can be defined as ID(p, n), which concatenates a set bit (’1’) with the first n bits of prefix p and converts the resulting binary string to a decimal value. The bm records authorized prefixes within the sub-tree. Each bit represents a prefix, where ‘1’ indicates authorization and ‘0’ otherwise. Due to its design of encoding authorized prefixes into bitmaps, h-ROA supports ROA updates at prefix level.

## 2.4 Motivation and A Running Example

However, the ROV with AB model is inherently limited. We use an example to illustrate the limitations of the AB model. There are seven prefixes assigned to three ASes, mapped in Figure 1, generating three ROV rules shown in Figure 2. For a route (192.0.2.64/32, AS Z), the ROV-enforcing router determines its validity state as valid. In this example, the router performs three queries, sequentially checking whether each ROV rule covers the route prefix and ultimately identifying a matching ROV rule.

![](images/cbc01d4f4fecff7731251db7360ff3142e60a2ecd131f6ef2a56fb12b1e86f36.jpg)  
Figure 3: Decision tree of the AB model.  
Figure 4: Decision tree of the AP model.

The AB model’s performance bottleneck lies in its coarsegrained address block management. The bitmap-based encoding enables fine-grained management of authorized prefixes and provides valuable insights for improving ROV. We propose the Authorized Prefix (AP) model, which uses authorized prefixes for route validation and builds on bitmap-based encoding to achieve fine-grained management of ROV rules. Through careful design and optimization, the AP model can overcome the performance bottlenecks of the AB model.

## 3 ROV Model with Authorized Prefixes

## 3.1 Model Definition

Instead of encoding an ROV rule as an AB and its authorized AS, the AP model maintains ROV rules at prefix granularity. Each ROV rule is encoded as a tuple (pfx, ao) comprising a prefix and its authorized AS. Validity states of the AP model remain the same as those of the AB model, while the definition of Cover/Match differs, as defined below.

Definition 5 Cover/Match: Given an ROV rule R and a route $r ,$ R covers r means $r . r p \subseteq R . p f x .$ R matches r means r.rp = $R . p f x \land r . r o = R . a o .$

In the AP model, we define two conditions: ExistCover (EC), which finds an ROV rule that covers route r, and Exist-Match (EM), which finds an ROV rule that matches r. If the EM condition is satisfied, the ROV result is valid. Otherwise, the ROV result is invalid or notFound, depending on whether the EC condition is met. Both conditions are executed at most once. We abstract a decision tree from the AP model, namely the MatchFirst (MF) tree, as shown in Figure 4.

## 3.2 Cost Analysis of ROV

Cost of the AB model. To analyze the validation cost of the AB model, we define the execution costs of EC and CM as $X _ { 1 }$ and $Y _ { 1 } ,$ as the complexities of these two conditions obviously differ. Then, the validation costs determining ROV results are $\alpha X _ { 1 } + \alpha Y _ { 1 } , n X _ { 1 } + n Y _ { 1 }$ , and $X _ { 1 }$ for valid, invalid, and notFound routes, respectively. Finally, we formalize the minimal cost of the AB model according to the CF tree based on the distribution across three validity states (with $\alpha = 1$ and $n = 1$ for minimal cost):

$$
\begin{array} { c } { c o s t { ( C F ) } = P _ { 1 } ( X _ { 1 } + Y _ { 1 } ) + P _ { 2 } ( X _ { 1 } + Y _ { 1 } ) + P _ { 3 } X _ { 1 } } \\ { = X _ { 1 } + ( 1 - P _ { 3 } ) Y _ { 1 } \qquad } \end{array}\tag{1}
$$

where $P _ { 1 } , P _ { 2 }$ , and $P _ { 3 }$ are the proportions of valid, invalid, and notFound routes, respectively, and their total equals 100%. Clearly, as RPKI deployment increases, the proportion of notFound routes decreases correspondingly. Therefore, the validation cost of the AB model increases.

Cost of the AP model. The costs of executing the EC and EM conditions are defined as $X _ { 2 }$ and $Y _ { 2 } .$ . Thus, the validation costs determining ROV results are $Y _ { 2 } , X _ { 2 } + Y _ { 2 }$ , and $X _ { 2 } + Y _ { 2 }$ for valid, invalid, and notFound routes, respectively. Finally, we formalize the cost of the AP model using the MF tree based on the distribution across three validity states:

$$
\begin{array} { c } { c o s t { ( M F ) } = P _ { 1 } Y _ { 2 } + P _ { 2 } ( X _ { 2 } + Y _ { 2 } ) + P _ { 3 } ( X _ { 2 } + Y _ { 2 } ) } \\ { = ( 1 - P _ { 1 } ) X _ { 2 } + Y _ { 2 } } \end{array}\tag{2}
$$

The validation cost of the AP model is affected by $P _ { 1 }$ . As the proportion of valid routes increases, the validation cost decreases.

Cost comparison. We compare the validation costs of the two ROV models based on the previous analysis. In both models, the EC condition tries to find one or more ROV rules that cover a given route. This can be regarded as the subset rankproblem, which has a time complexity of O(log n), where n is the number of ROV rules [13]. Therefore, we assign the same time consumption to X and $X _ { 2 }$ , denoted as $\textstyle X _ { 1 } \equiv$ $X _ { 2 } \equiv x$ . The CM and EM conditions, on the other hand, can be performed in constant time, so we define $Y _ { 1 } \equiv Y _ { 2 } \equiv y$ Furthermore, it is clear that $x \gg y .$ . With these assumptions, we can formalize the difference between the minimum cost of cost(CF) (where n = 1 and α = 1) and the maximum cost cost(MF) as follows:

$$
\begin{array} { r l } & { \Delta ( c o s t ) = c o s t _ { m i n } ( C F ) - c o s t _ { m a x } ( M F ) } \\ & { \qquad = X _ { 1 } + ( 1 - P _ { 3 } ) Y _ { 1 } - ( ( 1 - P _ { 1 } ) X _ { 2 } + Y _ { 2 } ) } \\ & { \qquad = P _ { 1 } x - P _ { 3 } y } \end{array}\tag{3}
$$

Currently, $P _ { 1 } > P _ { 3 }$ , so the difference in cost between the two models is greater than 0, indicating that the maximum cost of the AP model is lower than the minimum cost of the AB model. Moreover, as RPKI gets more widely deployed, the proportion of valid routes $( P _ { 1 } )$ will increase and that of notFound routes $( P _ { 3 } )$ will decrease. This will further widen the cost difference between the two models.

## 3.3 Equivalence in Validation Accuracy

This subsection presents the proof that the AP model is equivalent to the AB model in terms of ROV outcomes.

Definition 6 Given an ROV rule R (pfx,ml,ao), the set of prefixes contained in R is defined as: $A P _ { s e t } ( R ) = \{ p \mid p \subseteq$ $R . p f x \wedge | p | \leq R . m l \}$

Definition 7 Given a list of ROV rules $R L _ { A B }$ under the AB model, the AP model generates its list of ROV rules $R L _ { A P } \ a s \ f o l l o w s ; \ R L _ { A P } = \{ ( p f x , a o ) \ | \ p f x \in A P _ { s e t } ( R ) \land a o =$ $R . a o , \forall R \in R L _ { A B } \}$

Theorem 1 Given an ROV rule R (pfx, ml, ao) and a route prefix rp, $r p \not \subseteq R . p f x \iff \forall p \in A P _ { s e t } ( R ) , r p \not \subseteq p .$

The proof of this theorem is provided in Appendix B.

Theorem 2 For a given route r (rp, ro), the ROV result under the AB model is identical to that under the AP model.

By Definition 3, if the ROV result for route r (rp, ro) is not Found under the AB model, then $\forall R \in R L _ { A B } , r p \not \subseteq R . p f x . { \mathrm { A c } } -$ cording to Theorem 1, we can infer that $\forall p \in A P _ { s e t } ( R ) , r p \notin$ p for all $R \in R L _ { A B }$ . Combining with Definition $7 , \forall R \in$ $R L _ { A P } , r p \not \subseteq R . p f x$ , the ROV result for route r under the AP model is also notFound, and conversely.

If the ROV result for r is valid under the AB model, then $\exists R \in R L _ { A B } , r p \subseteq R . p f x \land | r p | \leq R$ .ml $\wedge r o = R . a o$ . Let this ROV rule be MR. According to Definition $6 , r p \in$ $A P _ { s e t } ( M R ) \wedge r o = M R . a o$ . Since $M R \in R L _ { A B }$ , by Definition 7, we deduce that $( r p , r o ) \in R L _ { A P }$ . Consequently, $\exists R \in$ $R L _ { A P } , R . p f x = r p \land R . a o = r o$ . Hence, the ROV result under the AP model is also valid, and conversely.

If the ROV result for r is invalid under the AB model, it is neither valid nor notFound. Since the AB and AP models agree on classifying routes as valid or notFound, the AP model also deem it neither valid nor notFound. Hence, the result under the AP model is invalid, and conversely.

In conclusion, given identical ROAs and routes, the validation results produced by the AB model and the AP model are equivalent.

## 4 h<sup>2</sup>ROV: Hierarchical Hashing-Based ROV

In this section, we introduce the basic version of our proposed ROV scheme, h<sup>2</sup>ROV. Subsequently, we introduce two optimizations specifically tailored for IPv4 and IPv6.

## 4.1 Maintaining ROV rules with Bitmaps

Instead of refining ROV under the limitations of the AB model, we propose a novel ROV scheme, h<sup>2</sup>ROV, which performs ROV based on the AP model. To achieve this, h<sup>2</sup>ROV employs the basic version of h-ROA for managing ROV rules at the prefix level, which sets the hanging levels as multiples of 5. Figure 5 illustrates how $\mathtt { h } ^ { 2 } \mathtt { R O V }$ maintains the ROV rules at the prefix level and performs ROV based on these finer-granularity authorizations. For example, the ROA (192.0.2.64/26, 27, AS Y) (blue square) authorizes three prefixes for AS Y. h<sup>2</sup>ROV first locates the sub-tree containing these prefixes, rooted at 192.0.2.0/25. The sub-tree’s id is calculated as 58720260, derived from the binary string formed by concatenating a set bit (’1’) with the first 25 bits of 192.0.2.0. Then, h<sup>2</sup>ROV encodes the three authorized prefixes into the bitmap 11001000 (only the last 8 bits are shown, as the higher bits are 0). Bits 3, 6, and 7 are set to 1, corresponding to these prefixes. Similarly, ROAs (192.0.2.0/25, 25, AS X) (orange square) and (192.0.2.64/31, 32, AS Z) (green square) are encoded into (58720260, 00000010, AS X) and (1879048336, 00110100, AS Z). In summary, when routers receive ROAs, h<sup>2</sup>ROV transforms them into ROV rules, which are represented as (id, bm, ASN) tuples.

![](images/09ca19f68af56bf139deb044dd9ef53a58c5fbe3ff538ba0d3abb0af67d5aa2d.jpg)  
Figure 5: In h<sup>2</sup>ROV scheme, when the router receives ROAs, it first encodes them into a series of ROV rules and then inserts them into the corresponding data structures.

## 4.2 Matching the Route

Given a route (rp, ro), h<sup>2</sup>ROV first calculates the sub-tree’s id as ID (rp, |rp|). If a bitmap is found in the SOT for (id, ro), h<sup>2</sup>ROV calculates the index of rp in the sub-tree as i and checks whether the i-th bit in the bitmap is set to 1. If the bit is set, it indicates that rp is authorized by an ROA for ro, and the route is valid. By leveraging the SOT, this matching process achieves a time complexity of O(1).

As shown in Figure 5, the router encodes the fetched ROAs into three ROV rules: (58720260, 00000010, AS X), (58720260, 11001000, AS Y), and (1879048336, 00110100, AS Z). These entries are then inserted into the SOT as ((58720260, AS X), 00000010), ((58720260, AS Y), 11001000), and ((1879048336, AS Z), 00110100). For a received route (192.0.2.64/32, AS Z), h<sup>2</sup>ROV first calculates the sub-tree’s id as 1879048336. It then identifies the index of the route within the sub-tree as 4. Next, h<sup>2</sup>ROV queries the SOT using the key (1879048336, AS Z) and retrieves the corresponding bitmap 00110100. Finally, h<sup>2</sup>ROV determines the route’s validity state by checking whether the 4th bit in this bitmap is set to 1. In this case, the bit is set, confirming that the route is valid.

## 4.3 Covering the Route Prefix

For valid routes, the SOT enables direct matching. However, for invalid or notFound routes, where SOT alone cannot confirm status, further validation is needed. We deploy a secondary hash table STT to locate ROV rules covering the route prefix. The STT utilizes sub-tree’s id as key and stores a bitmap union of all authorized prefixes within corresponding sub-tree.

When a route (rp, ro) fails SOT matching, h<sup>2</sup>ROV retrieves the bm in the STT using id=ID(rp, |rp|). If there exists an authorized prefix covering rp marked in the bm, the ROV result is invalid. If no covering prefix is marked in the bm or no bm is found for the given id, h<sup>2</sup>ROV proceeds to query the sub-trees associated with the super-prefixes of rp. This process continues until either an authorized prefix covering rp is found (resulting in invalid), or the root of the IP prefix trie is reached without a match (resulting in notFound).

As shown in Figure 5, the router inserts the three ROV rules into the STT without their authorized ASes. These entries are (58720260, 00000010), (58720260, 11001000), and (1879048336, 00110100). Since the first two entries share the same id, their bms are merged with a bitwise OR, resulting in an updated entry with the key 58720260 and the value 11001010 (i.e., 11001000 OR 00000010). For route (192.0.2.64/26, AS X), h<sup>2</sup>ROV calculates the id of the sub-tree as 58720260, and determines its index within the sub-tree as 3. After an SOT query fails, h<sup>2</sup>ROV proceeds to query the STT using the id as the key. The merged bitmap 11001010 is retrieved, and since the 3rd bit is set to 1, the ROV result for this route is invalid. This outcome indicates that the rp is covered but not matched by an ROV rule; otherwise, a matching ROV rule would have been found in the SOT. In contrast, route (192.0.2.0/24, AS Y) receives a notFound verdict due to missing matches in both SOT and STT.

## 4.4 Basic Design of h<sup>2</sup>ROV

The h<sup>2</sup>ROV validation process operates through two distinct phases: matching the route and covering the route prefix.

Algorithm 1: Validate a given route with $\mathtt { h } ^ { 2 } \mathtt { R O V }$   
Input :the Subtree-Origin Table: SOT, the SubTree   
Table: STT, the Route: $( r p , r o )$   
Output :the ROV result of the given route: res   
1 res ← NotFound;   
2 id,pos ← calculate\_ID\_AND $P O S ( r p ) ;$   
3 if $( b m _ { 1 } = S O T [ i d + r o ]$ and bm<sub>1</sub>[pos] == 1) then   
4 res ← Valid;   
5 return res;   
6 end   
7 while id > 0 do   
8 if $b m _ { 2 } = S T T [ i d ]$ and ExistCover(bm ,pos) then   
9 res ← Invalid;   
10 return res;   
11 end   
12 id $> > = 5 ;$   
13 end   
14 return res;

First, h<sup>2</sup>ROV determines whether a route is valid by querying the SOT for matching ROV rules (in Section 4.2). If the SOT query fails, h<sup>2</sup>ROV recursively searches the STT for ROV rules that cover the route prefix to determine whether the route is invalid or notFound (in Section 4.3).

The pseudo code of h<sup>2</sup>ROV is shown in Algorithm 1. In the worst case, h<sup>2</sup>ROV requires one SOT query and $\left\lceil { \frac { | r p | } { 5 } } \right\rceil$ STT queries to validate a given route $( r p , r o )$ . Therefore, the time complexity of h<sup>2</sup>ROV for validation is $\mathrm { O } ( | r p | )$ .

## 4.5 Optimization for IPv4 Route Validation

Obviously, the performance bottleneck of $\mathrm { h } ^ { 2 }$ ROV arises from repeated lookups in the STT, termed the backtracking issue. This issue occurs as a bitmap only encode authorized prefixes within the sub-tree, leaving coverage by other sub-trees uncertain. To tackle this challenge, we propose optimizations for IPv4 and IPv6 scenarios to reduce backtracking.

In the IPv4 scenario, to expedite the process of checking whether $\mathtt { r p }$ is covered, we introduce additional bitmap arrays to mark covered sub-tree root prefixes. For root prefixes at hanging levels 5, 10, 15, and 20, we construct bitmap arrays $B _ { i }$ of $2 ^ { i }$ bits, respectively. For instance, $B _ { 5 }$ has $2 ^ { 5 } { = } 3 2$ bits and is initially set to 0. These bitmap arrays are referred to as the Level Bitmap (LB). For each root prefix $\mathbb { p }$ at these levels, we use the decimal value of first $| { \tt p } |$ bits of $\mathrm { p }$ as its index in $B _ { i } .$ For example, the index of 8.0.0.0/5 in $B _ { 5 }$ is 1(0b00001). When a prefix is authorized, we mark all covered root prefixes at these hanging levels with 1. For a given route (rp, ro), if h<sup>2</sup>ROV fails to match the route in the SOT, it uses the LB to check if rp is covered by other authorized prefixes, thus avoiding multiple STT queries. This optimization enables efficient processing of routes with prefix lengths of 24 or shorter. For routes whose prefix lengths exceed 24, h<sup>2</sup>ROV requires up to three STT queries and one LB access in the worst case. This is because sub-trees rooted at hanging levels 20, 25, and 30 may contain authorized prefixes covering rp, while the LB only records the coverage status up to hanging level 20.

To balance validation speed and memory usage, we refrain from constructing bitmap arrays for hanging levels 25 and 30 for two main factors. First, the vast majority of IPv4 prefixes have lengths of 24 or shorter [14]. Second, constructing bitmap arrays for hanging levels 25 and 30 would demand 32MB and 1GB of memory respectively. By limiting LB construction to hanging levels 5, 10, 15, and 20, h<sup>2</sup>ROV incurs only an additional 1MB of memory overhead while reducing time complexity of validation to O(1).

## 4.6 Optimization for IPv6 Route Validation

In the IPv6 scenario, for a route with a prefix length of 128, h<sup>2</sup>ROV requires 26 $( \left\lceil \frac { 1 2 8 } { 5 } \right\rceil )$ STT queries in the worst case. Despite applying LB, the number of STT queries merely decreases to $2 2 ( \left\lceil \frac { \overline { { 1 } } 2 8 - 2 0 } { 5 } \right\rceil )$ , which is a limited improvement in validation performance. In fact, most IPv6 routes have prefix lengths between 32 and 48 [15]. However, constructing bitmap arrays for hanging levels 30 and 45 is impractical due to the excessive storage requirements. Therefore, a more efficient optimization tailored to IPv6 scenario is necessary.

We introduce Cover Flag (CF), which is the 0th bit of the bm, to indicate whether at least one super-prefix covers the sub-tree. The CF enables early termination of STT backtracking by instantly checking coverage upon retrieving bm. However, even with the CF effectively reducing the number of STT backtracking queries, 26 queries can still be required in the worst case when intermediate entries are missing from the STT. To further optimize the validation performance, we incorporate a binary search strategy. However, the binary search can only be performed if all intermediate sub-trees along the path from the root of the sub-tree containing rp to the root of the IPv6 address prefix trie exist in the STT. Therefore, before performing binary search, we ensure that all intermediate subtrees exist in the STT by inserting placeholder entries to fill in the missing ancestor sub-trees. These placeholder entries are initialized with bitmaps set to $0 ,$ ensuring structural continuity for binary search.

For binary search on a route (rp,ro), two pointers are initialized: the left pointer (lft) to 0 and the right pointer (rt) to |rp|. The middle pointer (mid) is calculated as (lft+rt)/2. If the bitmap corresponding to $\mathrm { i d } = \ I _ { \mathrm { D } } \ ( \mathrm { r p }$ , mid) is absent in the STT, mid is recalculated as (lft+mid) $/ 2 ;$ otherwise, if the corresponding bit in the obtained bitmap for this route is set to 1 or the CF of the obtained bitmap is set to 1, the route is determined to be invalid and the search terminates. If neither condition is satisfied, mid is updated to $( \mathrm { m i d } + \mathrm { r t } ) / 2$ and the query to the STT continues. This approach reduces the time complexity from $O ( | r p | )$ to $O ( l o g ( | r p | ) ) ,$ ).

![](images/d57ea15e58fe139e9b3690fa76ee568aeb4e6cc1f3f7633318a90d1cfa6ebac2.jpg)  
Figure 6: The implementation of the h<sup>2</sup>ROV scheme in the software router.

## 5 Implementation with Software Routers

## 5.1 System Design

We implemented the h<sup>2</sup>ROV module in two open-source software routers, FRRouting [16] and BIRD [7]. The module consists of three components: encoder, parser, and validator, whose interactions with the original components of the software router are illustrated in Figure 6. The encoder identifies whether ROAs received from the RP are IPv4 or IPv6 by examining the Type field in the RTR Prefix PDU, encodes them into ROV rules, and maintains separate storage for each address family. The parser processes BGP updates from neighbors, distinguishing IPv4 and IPv6 routes via the Address Family Identifier field. It extracts essential information for ROV, including the prefix from the Network Layer Reachability Information (NLRI) attribute and the origin AS (the rightmost AS in the AS Path attribute). The validator performs origin validation on parsed routes using the encoded ROV rules, applying the appropriate ROV algorithm based on the prefix type (IPv4 or IPv6). Validated routes, along with their ROV results, are forwarded to the path selection module.

h<sup>2</sup>ROV validator. As discussed in Section 6.1, h<sup>2</sup>ROV excels at validating IPv4 routes but is slightly less efficient for IPv6 routes. This limitation has a negligible impact on overall performance due to two factors. First, IPv4 updates occur 1.8 ∼ 3 times more frequently than IPv6 updates, reducing the proportion of IPv6 validation tasks [17]. Second, expanding RPKI deployment will increase valid routes, including those for IPv6, enhancing the validation performance of h<sup>2</sup>ROV beyond existing ROV schemes. Therefore, we have integrated IPv4 and IPv6 optimizations of h<sup>2</sup>ROV into our validator, ensuring robust performance.

Modifications to the software router. As shown in Figure 6, the software router handles two distinct data flows: the routing message flow (black arrows) and the ROA data flow (blue arrows). The integration of the h<sup>2</sup>ROV module replaces the original ROV validator component within the RPKI val idator with a parser and validator for routing messages, and the original PDU handler with an encoder for received ROAs. This design limits modifications to a minimal scope, ensuring backward compatibility and the integrity of the software router’s core functionality.

## 5.2 h<sup>2</sup>ROV with Wide ROAs

We define δ as the difference between the maxLength and the prefix length of an ROA. The number of prefixes authorized by an ROA $\mathrm { i s } 2 ^ { ( \delta + 1 ) } - 1$ . With hanging levels as multiples of 5, each sub-tree can encode 31 prefixes. In the best case, an ROA generates $( \biggl \lceil \frac { ( 2 ^ { ( \delta + 1 ) } - 1 ) } { 3 1 } \biggr \rceil .$ ) ROV rules.

Consequently, an ROA with a large δ generates numerous ROV rules. To avoid excessive memory consumption, ROAs with δ exceeding a predefined threshold are classified as wide ROAs and stored in the Wide ROA Trie (WRT), a Patricia triebased structure. The threshold values are chosen to optimize the validation performance and storage overhead in h<sup>2</sup>ROV (details in Section 6.2.1). WRT allows direct insertion of wide ROAs, bypassing ROV rule encoding. Since the authorized prefixes in wide ROAs are not recorded in the SOT, h<sup>2</sup>ROV queries the WRT whenever no matching ROV rule is found in the SOT during route matching.

## 5.3 ROA Update for h<sup>2</sup>ROV

We introduce the ROA update process for h<sup>2</sup>ROV in this subsection. For a normal ROA, the first step is to encode it into ROV rules as described in Section 4.1, followed by inserting or deleting these entries in the SOT and STT. For IPv4 ROAs, the LB needs to be updated based on the authorized prefixes contained in the ROAs. For IPv6 ROAs, the process involves checking whether encoded sub-trees from the ROA are covered by existing authorized prefixes and identifying which existing authorized prefixes are covered by the newly encoded sub-trees. Based on these checks, the corresponding CFs should be updated. Wide ROAs are inserted or deleted at the appropriate nodes in the WRT, with their prefixes encoded for insertion or deletion in the STT. Additionally, h<sup>2</sup>ROV uses a reference count to track bit marking frequency, preventing erroneous deletions when a bit is marked multiple times.

## 6 Evaluation

In this section, we conduct extensive experiments to evaluate the performance of h<sup>2</sup>ROV. Each experiment is run 100 times, and the average results are reported <sup>4</sup>.

Table 1: The datasets used for evaluation.
<table><tr><td rowspan=1 colspan=1>Name</td><td rowspan=1 colspan=1>Date/Time Period</td><td rowspan=1 colspan=1>Source</td><td rowspan=1 colspan=1>Type</td></tr><tr><td rowspan=1 colspan=1>ROA_2024</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>RIPE NCC</td><td rowspan=1 colspan=1>real-trace ROAs</td></tr><tr><td rowspan=1 colspan=1>ROA_13Y</td><td rowspan=1 colspan=1>2012/1/1~2024/1/1</td><td rowspan=1 colspan=1>RIPE NCC</td><td rowspan=1 colspan=1>real-trace ROAs</td></tr><tr><td rowspan=1 colspan=1>BGP_RRC00</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>RIS RRC0O</td><td rowspan=1 colspan=1>real-trace BGP updates</td></tr><tr><td rowspan=1 colspan=1>BGP_13Y</td><td rowspan=1 colspan=1>2012/1/1~2024/1/1</td><td rowspan=1 colspan=1>RIS RRC00</td><td rowspan=1 colspan=1>real-trace BGP updates</td></tr><tr><td rowspan=1 colspan=1>BGP_20C</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>RIS 20 collectors</td><td rowspan=1 colspan=1>real-trace BGP updates</td></tr><tr><td rowspan=1 colspan=1>BGP_ROV</td><td rowspan=1 colspan=1>N/A</td><td rowspan=1 colspan=1>N/A</td><td rowspan=1 colspan=1>randomly-generatedBGP updates</td></tr><tr><td rowspan=1 colspan=1>BGP_IP46</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>RIS 20 collectors</td><td rowspan=1 colspan=1>randomly-selectedBGP updates</td></tr><tr><td rowspan=1 colspan=1>BGP_SIZE</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>RIS 20 collectors</td><td rowspan=1 colspan=1>randomly-selectedBGP updates</td></tr></table>

Table 2: The experimental environments.
<table><tr><td rowspan=3 colspan=1>Experimental&amp;SystemEvaluation</td><td rowspan=1 colspan=1>CPU</td><td rowspan=1 colspan=1>AMD EPYC 7742(2.2GHz, 128cores)</td></tr><tr><td rowspan=1 colspan=1>RAM</td><td rowspan=1 colspan=1>DRAM 128G</td></tr><tr><td rowspan=1 colspan=1>NIC</td><td rowspan=1 colspan=1>BCM57412 NetXtreme-E 10Gb</td></tr><tr><td rowspan=3 colspan=1>EmulationPlatform</td><td rowspan=1 colspan=1>CPU</td><td rowspan=1 colspan=1>ARM Kunpeng-920 (344MHz, 128cores)</td></tr><tr><td rowspan=1 colspan=1>RAM</td><td rowspan=1 colspan=1>RAM 560GB</td></tr><tr><td rowspan=1 colspan=1>NIC</td><td rowspan=1 colspan=1>Intel Corporation 82599ES 10-Gigabit</td></tr></table>

## 6.1 Methodology

Evaluated schemes. We evaluate our proposed ROV scheme, h<sup>2</sup>ROV, and all existing ROV schemes mentioned in Section 7 except for xBGP. These schemes are represented by their core data structures namely LPFST (RTRLib), HT (BIRD), HT+PT (BIRD), and Patricia (BGP-SRx).

Data sets. We evaluate h<sup>2</sup>ROV using two types of datasets: ROA and BGP update. ROA datasets, sourced from RIPE NCC [18], include the dataset ROA\_13Y, comprising 13 annual sets collected on January 1st from 2012 to 2024 for scalability experiments, and the dataset ROA\_2024, collected on August 25, 2024, for other experiments. For BGP update datasets, we use three categories: real-trace, randomly-generated, and randomly-selected updates. Real-trace BGP updates are obtained from RIPE Routing Information Service (RIS) [19] collectors. The dataset BGP\_20C comprises BGP updates from 20 RIPE RIS collectors on August 25, 2024. The dataset BGP\_13Y contains annual RRC00 BGP updates on January 1st from 2012 to 2024 for scalability experiments. The dataset BGP\_RRC00 comprises BGP updates from RRC00 on August 25, 2024. Furthermore, based on the dataset ROA\_2024, we generate the dataset BGP\_ROV by varying the proportion of randomly generated BGP updates corresponding to each ROV result (valid, invalid, notFound) from 0% to 100% in 10% increments, ensuring the sum of proportions equals 1. This results in 66 sets of BGP updates. The dataset BGP\_IP46 consists of 11 sets with varying IPv4/IPv6 ratios, proportionally sampled from BGP\_20C. The dataset BGP\_SIZE includes 3 sets of BGP updates with sizes of 10K, 100K, and 1M, randomly sampled from BGP\_20C. For further details, refer to Table 1 and Appendix E.

Performance metrics. For experimental evaluation, we introduce three key performance metrics to compare ROV schemes. First, validation speed is measured as the average number of routes validated per second, in million validations per second (MVPS). Second, memory consumption is measured in megabytes (MB). Lastly, update performance is measured as the average time taken to update an ROA. For the system implementation, we also introduce three performance metrics to evaluate the impact of ROV schemes. First, the average proportion of delay introduced by ROV in BGP decision process under normal router operation is evaluated. Then, the impact of ROV on BGP update processing speed during an update burst is measured by the average packet processing delay per second. Finally, the impact of ROV deployment on BGP convergence time is measured.

Experimental environment. For system evaluation, a small-scale RPKI and BGP testbed is constructed, with Routinator as the RP and FRRouting and BIRD as ROVenforcing routers (abbreviated as validators). Furthermore, a BGP sender and receiver, both modified from FRRouting, are deployed. The sender replays BGP updates by extracting AS Path and NLRI attributes from archived BGP update files, encapsulating them into BGP updates, and sending them to the validator according to their timestamps. The validator synchronizes ROAs from the RP, performs ROV on the received BGP updates, and forwards the validated updates to the receiver, which logs the timestamp of each validated update upon arrival. Moreover, we measure BGP convergence time based on our team’s self-developed emulation platform [20]. The configuration information of the experimental environment is shown in Table 2.

## 6.2 Algorithm Performance Evaluation

## 6.2.1 Configurations of h<sup>2</sup>ROV

The threshold for δ determines the set of wide ROAs, influencing both validation speed and memory usage in h<sup>2</sup>ROV. We set the optimal threshold for both original and refined versions of h<sup>2</sup>ROV via experiments using datasets ROA\_2024 and BGP\_RRC00, considering both speed and memory costs.

As shown in Figures 7 and 8, the optimal threshold for δ in IPv4 and IPv6 scenarios for the original version of h<sup>2</sup>ROV is 8 and 5, respectively, and 8 and 7 for the refined version. These thresholds are used in our evaluations.

## 6.2.2 Performance optimization

Figures 9 and 10 show validation speed and memory cost when performing ROV on BGP updates with the original and refined versions of h<sup>2</sup>ROV, using datasets ROA\_2024 and BGP\_RRC00. The refined version achieves an increase in validation speed of 20.1% and 48.6%, respectively, for IPv4 and IPv6 compared to the original version. Correspondingly, memory usage increases by 11.4% for IPv4 and 72% for IPv6 but remains within acceptable limits. Furthermore, we evaluate the validation speed of both versions of h<sup>2</sup>ROV using BGP\_20C. The experimental results in Appendix D.3 demonstrate that the refined version exhibits a clear advantage in validation speed. Therefore, we adopt the refined version for further experiments and system implementation.

![](images/455a6a24c5065619278c9fcd0b1ecc56ecc5910ac5ac9be9cc326c3f42c53b0c.jpg)

![](images/cd27899d1774491d490b682e56dbbacc6ccfcf12518e12c67cbce5363f03d3f0.jpg)

![](images/42e984e0f24354a2eecf8aed09884e7d570a77416fe388cdd7dab7b577701a74.jpg)  
Figure 7: The validation speed Figure 8: The memory cost <sup>Figure</sup> <sup>9:</sup> <sup>The</sup> <sup>validation</sup> <sup>speed</sup> with different thresholds for δ. with different thresholds for δ. <sup>of</sup> <sup>two</sup> <sup>versions</sup> <sup>of</sup> <sup>h2ROV.</sup>

![](images/2848d11f93b21c0a6eccf21fca3e324453cfcef197a753599ed81b922171cd57.jpg)  
Figure 10: The memory cost of two versions of h<sup>2</sup>ROV.

![](images/e5031ea76221a1c7b61709dc1acbc0947b8433d5106f9849ea0a85608f6fa894.jpg)  
Figure 11: The validation speed of five ROV schemes in IPv4.

![](images/828b59999e0ff99cc440d28fa870d2824f4519cb4b7fb5ba48e358f54124a098.jpg)

![](images/bf4d18fc0e3e6ba0cc818f948979fc88cc41986af2d657059463467d741d467a.jpg)  
Figure 13: The memory cost.

![](images/93e6417db1f6465ae4d3d3726aff32dda976b5283a69267392401d219afcba01.jpg)  
Figure 14: The average insertion time.

![](images/f9364899907faa72a180adcad59db9b6e62f610e70a36048d3f57c443b2c2099.jpg)  
Figure 15: The average deletion time.

## 6.2.3 Comparison with existing ROV schemes

Validation speed. We evaluate the validation speed of five schemes using datasets ROA\_2024 and BGP\_20C, as shown in Figures 11 and 12. In the IPv4 scenario, h<sup>2</sup>ROV achieves validation speed of 8.1 to 12.9 MVPS across different BGP collectors. Its validation speed is 6.8× to 9.8×, 4.3× to 6.2×, 1.7× to 2.4×, and 2.2× to 2.9× that of LPFST, HT, HT+PT, and Patricia, respectively. These results demonstrate a significant performance advantage of h<sup>2</sup>ROV in the IPv4 scenario. In the IPv6 scenario, h<sup>2</sup>ROV achieves validation speed of 3 to 5.96 MVPS. While it outperforms three ROV schemes—LPFST, HT, and HT+PT—it is slightly slower than Patricia across most collectors.

Memory consumption. Figure 13 shows the memory consumption of five ROV schemes. In the IPv4 scenario, h<sup>2</sup>ROV consumes 8.5 MB memory, reducing memory consumption by 78.1%, 49.3%, 86.6%, and 86.4% compared to LPFST, HT, HT+PT, and Patricia, respectively. In the IPv6 scenario, h<sup>2</sup>ROV consumes 12.6 MB memory. Although it uses less memory than HT+PT and Patricia, it requires more memory than LPFST and HT. Overall, h<sup>2</sup>ROV achieves combined memory consumption of 21.1 MB for IPv4 and IPv6, exceeding HT by only 0.2 MB while remaining significantly lower than other evaluated schemes.

Update performance. We evaluate the update performance of five ROV schemes. For insertion evaluation, we use the dataset ROA\_2024. For deletion evaluation, we randomly select part of the dataset ROA\_2024 for removal. Figures 14 and 15 show that the update performance of h<sup>2</sup>ROV is better than other ROV schemes except for HT in the IPv4 scenario. However, in the IPv6 scenario, h<sup>2</sup>ROV outperforms only LPFST. Overall, h<sup>2</sup>ROV completes an ROV rule insertion or deletion in under 1µs. Appendix C indicates that the frequency of ROA updates per second is significantly low. Consequently, the ROV update performance does not pose a bottleneck for route validation.

## 6.3 Scalability of ${ \mathtt { h } } ^ { 2 }$ ROV

## 6.3.1 Volume of ROAs

With the ROAs and BGP updates collected from the operational networks every year (datasets ROA\_13Y and BGP\_13Y ), we measure the validation speed and memory consumption of the five schemes.

As shown in Figure 16, h<sup>2</sup>ROV demonstrates a more stable and upward trend in validation speed for IPv4 BGP updates, whereas the validation speeds of other ROV schemes decline over time, except for HT. From the trend demonstrated in Figure 17, we can deduce that the superiority of h<sup>2</sup>ROV over other ROV schemes will become clearer with the increase in the number of ROAs in IPv6 scenario. In terms of memory cost, h<sup>2</sup>ROV clearly outperforms other schemes in IPv4, as shown in Figure 18, and for IPv6 (Figure 19), its memory usage increases but at a slower rate than Patricia and HT+PT.

![](images/c66069958b46ea7875d93909c0da8da9cca11a85501340c630cf864e6a280edc.jpg)

![](images/eb2caf2b0aff1851f50d54d67d3a9ba88baea36013ecdefa8bd7a3622da1b972.jpg)

![](images/7e10538b2d72e39b08e395e92353951ff9a3e6d185c5efcffff162ce2cb3c661.jpg)  
Date(years)

![](images/b775db8ee9aeba69c052c4e9aff90a5facdde31aca93bc3573cc7ddbf8e83f04.jpg)  
Date(years)

Figure 16: The validation Figure 17: The validation Figure 18: The memory cost at Figure 19: The memory cost at speed at varying times in IPv4. speed at varying times in IPv6. varying times in IPv4. varying times in IPv6.  
![](images/fe467215d1bfdc4bb7243b2aa30a9593c68ff14b358457ee9da49cdb85a5bb74.jpg)  
# of BGP Updates  
Figure 20: The validation speed with different volume of BGP updates.

## 6.3.2 Volume of BGP updates

To investigate the impact of BGP update volume on ROV validation speed, we use the datasets ROA\_2024 and BGP\_SIZE. As depicted in Figure 20, our results demonstrate a consistent pattern across all ROV schemes: validation speed gradually increases with the growing number of BGP updates. This is because extracting more BGP updates increases the cache hit rate due to redundancy in BGP updates, leading to a gradual rise in validation speed.

## 6.3.3 Distribution of validity states

As RPKI adoption grows, the increasing issuance of ROAs will alter the distribution of route validity states. To measure the impact of these changes on validation speed, we evaluate ROV schemes using the datasets ROA\_2024 and BGP\_ROV.

The experimental results are shown in Figure 21 and Figure 22. LPFST, HT+PT, and Patricia show a decreasing trend in validation speed compared to the current state (nearly 50% valid), as the ratio of valid results increases in both IPv4 and IPv6. These ROV schemes achieve the fastest validation when the ratio of notFound results is highest. In contrast, HT shows an increasing trend in validation speed as the ratio of valid results rises. However, it remains slower than h<sup>2</sup>ROV due to the AB Model, which prevents HT from finding a matching ROA directly. Overall, h<sup>2</sup>ROV outperforms all other ROV schemes when the ratio of notFound results is below 40%, a scenario reflecting the future RPKI deployment levels.

## 6.3.4 Incremental IPv6 deployment

To analyze the impact of the incremental IPv6 deployment, we use datasets ROA\_2024 and BGP\_IP46 to measure the validation performance of five ROV schemes under different proportions of IPv4 and IPv6 BGP updates.

As shown in Figure 23, as the proportion of IPv6 BGP updates increases, a noticeable decline in validation speed is observed for h<sup>2</sup>ROV, LPFST, HT, and HT+PT, while Patricia shows an increase in validation speed. The validation speed of h<sup>2</sup>ROV decreases from 6.53 MVPS to 3.99 MVPS as the IPv6 proportion rises from 0% to 100%. However, it still demonstrates significantly better validation performance than LPFST, HT, and HT+PT, except at 100% IPv6 updates, where its speed is just 0.028 MVPS lower than Patricia.

## 6.4 System Performance Evaluation

In the system evaluation, we first measure the average delay introduced by ROV in the BGP decision process during normal BGP update reception. We implement five ROV schemes in FRRouting and BIRD and evaluate them using datasets ROA\_2024 and BGP\_RRC00. Based on experimental results, h<sup>2</sup>ROV introduces the least average delay to the BGP decision process at 19.8%(5.9%) , achieving reduction of 10.4%(13.3%) ∼ 56.1%(61.4%) compared to other ROV schemes in FRRouting (BIRD).

Next, we replicate a real update burst event to evaluate the impact of ROV on average BGP update processing delay during sudden high-volume updates. Using 340K BGP updates from BGP\_RRC00 replayed in a small-scale testbed, Figures 24 and 25 reveal a significant increase in average processing delay during the burst, exacerbated by ROV enforcement. Overall, h<sup>2</sup>ROV exhibits the least impact compared to other ROV schemes. When the average processing delay reached its peak (282nd second), h<sup>2</sup>ROV introduces the smallest average processing delay, reducing it by 48.8%(46.9%) ∼ 83.2%(70.9%) compared to other schemes with FRRouting (BIRD).

Finally, we evaluate the impact of ROV on BGP convergence time in the fully ROV-deployed scenario across realworld and generated topologies, based on our team’s selfdeveloped emulation platform [20]. The real-world topologies are constructed using data from the CAIDA’s AS relationships [21]. The first real topology includes the top 100 ranked ASes, where ROV deployment is assumed to be more prevalent, following suggestions from studies [3, 22] to prioritize high-ranking or Tier-1 ASes. The second real topology is the South Korean network, chosen for its regional completeness, supported scale in the emulation platform, and the real-world KT network outage incident [23]. We source the top 100 ranked ASes from AS Rank [24] and Korea ASes from Hurricane Electric [25]. Then, we derive sub-graphs containing top 100 ranked ASes and Korea ASes from the complete topology built using CAIDA AS Relationship data on June, 2024 as top 100 topology and Korea topology. The top 100 topology has 100 nodes and 1,916 edges, and the Korea topology has 803 nodes and 1,413 edges. Furthermore, ten AS topologies with statistical parameters aligned with known AS topologies are constructed using the Hyperbolic Graph Generator [26]. Each topology has 1K ASes, an average node degree of 6.4 which is the value observed in the CAIDA AS level topology [21] on June 2024, and a power-law degree distribution with an exponent of 2.1, as in [27, 28]. The AS transit delay is set to 1 ms for all topologies. Once the BGP nodes in the topology are initiated and neighbor relationships are established, BGP updates from the dataset BGP\_RRC00 are injected into the node with the highest connectivity. The BGP convergence time is measured from the start of route reception until all routing tables stabilize without further changes [29]. We evaluate the impact of ROV implementation on convergence time under both normal route updates and update burst scenarios. In the normal scenario, BGP updates were transmitted according to the timestamps in the dataset, whereas in the burst scenario, all updates were transmitted simultaneously. Under normal operating conditions, the convergence time increased only by 1.1% ∼ 9.5%. However, during the update burst scenario, ROV-induced routing convergence delays were substantial, reaching up to 8.0% ∼ 25.6%. As shown in Figure 26, h<sup>2</sup>ROV increases the convergence time by only 3.8% ∼ 8.5%. Specifically, in real-world network topologies, it mitigates ROV-induced routing convergence delays by up to 30.4% ∼ 64.7%, while in generated topologies, the mitigation reaches up to 12.5% ∼ 81.6%. In summary, h<sup>2</sup>ROV exhibits the minimal impact on convergence time.

Figure 24: The average processing delay  
![](images/c08907812ab6eb54121177e43cd36308204628db0f78a438b949b1b342fc3da0.jpg)  
Valid

![](images/68b530d5b079ce6d630db2e52ffa3191ce990386c615a99388ff721f5d95dd44.jpg)

![](images/202bc95730931dc8b7fd0f84d152dc54fcf6190a760963cf5ebee37bdcd3f2d0.jpg)

![](images/429c536f3b6f18da49da59e2893bd806d1897243f01366d704e4639f0fd055be.jpg)

![](images/0e6a26f30f6c6c3ba96814bf89872bb72e59ef35892202d95a20171e071e7247.jpg)  
Figure 21: The validation speed of five schemes with different distributions of validity states of routes in IPv4.

![](images/88afc120895ced9181de393fce78c3d68d9992d61b29b148d3b6ab22a9aa8b88.jpg)  
Valid

![](images/6b33a5c59a4c77b88391755067db19b69261dd702d97b163a4e6d0d8749acd3f.jpg)

![](images/7abedc1c0a382164ad38660a09d3129c3b300e5ec0dfc753b580b0ba92ebbf00.jpg)

![](images/c9b5dd40b4298b27e95d0a06fb7661d2bf009aface77ab7930a2c38e9a8a1241.jpg)

![](images/c6432d96be2a4cae56b41d26f5c2bf693b423acf3c1b57123e899fc7e754ed20.jpg)  
Figure 22: The validation speed of five schemes with different distributions of validity states of routes in IPv6.

![](images/aa176d6bc064f27125914e0e0c08ec048e62f13b4c8439ff07273b67af85e264.jpg)  
% of IPv6 BGP Updates  
Figure 23: The validation speed with different IPv4/IPv6 updates ratio.

![](images/729751fbae2f7d7dacd50a3c70b744b04b15e1feb792dccd28b56a2839f9d5bf.jpg)  
Seconds

![](images/504b5e27b6962a2e62c6c15587515e84626bc9edd8821d45ef584885329f477b.jpg)  
Seconds  
Figure 25: The average processing delay with BIRD.

![](images/7e4b3163b3e8e254f016bd1139c65fd199f0bea66449a88c2925da3143a584d9.jpg)  
Figure 26: The average proportion of ROV delay in the BGP convergence time.

## 7 Related Work

Measurement of ROV enforcement. The quantification of ROV adoption is important to assess its effect in protecting the inter-domain routing system. Generally, measurement of ROV enforcement can be conducted with uncontrolled BGP data analysis [22] or enhanced passive monitoring [30]. On the other hand, active probing techniques [3, 31] have been used to improve the accuracy. While hybrid approaches [32] and multi-plane analysis [33] achieve better trade-offs between accuracy and efficiency.

Boosting the security benefit of ROV. Partial RPKI deployment limits the security benefit of ROV. It has been demonstrated that Tier-1 ISP adoption [22, 34] and transit provider prioritization [3, 30] maximize effect of ROV in stopping route hijackings. While ROV++ [35] introduces a series of optimizations that can prevent over 90% of subprefix hijackings with a low rate of ROV adoption. Besides, providerorigin validation [4] has been proposed towards asymmetric trust relationships, and RPKIN [36] enables collaborative hijack containment via neighbor notifications.

Advances in ROV implementation. IETF has standardized RPKI ROV [9] for years, its reference implementation using linear search has been outdated. RTRLib [6] employs a Longest Prefix First Search Tree (LPFST) to simplify the validation process at the cost of poor scalability. BIRD [7] introduces a hybrid approach combining prefix trie and hash tables together to improve the comprehensive performance. While BGP-SRx [8] employs a Patricia tree to accelerate the validation, outperforming other solutions.

## 8 Discussion

## 8.1 Performance Limitation of h<sup>2</sup>ROV in IPv6

The basic h<sup>2</sup>ROV scheme incurs linearly scaling hash probes on the STT relative to route prefix length. In IPv4, our levelbitmap optimization bounds this to a constant three probes, yielding O(1) time complexity. In IPv6, however, the 128-bit address space precludes direct application of level bitmaps. While our binary search approach reduces the complexity to O(log n), it achieves less pronounced speedups than IPv4’s constant-time validation. Consequently, h<sup>2</sup>ROV’s performance in IPv6 shows marginal improvements over existing schemes; it is even slightly slower than Patricia in some cases. Our future work will explore heuristic strategies [37] to bridge this performance gap, potentially aligning IPv6 efficiency with IPv4’s deterministic guarantees.

## 8.2 Hardware Implementation Guidelines

Modern hardware routers implement control plane functions—including BGP decision processes and RPKI-based validation—via software stacks [38, 39] running on generalpurpose CPUs. Critically, these workflows exhibit structural parity with software router implementations. Consequently, empirical insights we have learned from integrating h<sup>2</sup>ROV into software routers directly inform its deployment in hardware environments. Two implementation requirements persist across both platforms: (1) augmenting the PDU handler to construct ROV rules with the bitmap encoding, and (2) substituting the legacy route origin validator with h<sup>2</sup>ROV’s validator module that can boost the performance.

## 8.3 Incremental Deployment of the AP Model

The AP model advances the conventional AB framework through a redefined validation process with structured encoding format of validation rules. Its deployment occurs in two backward-compatible phases. In the first phase with legacy compatibility, routers operate without RTR protocol modifications, but require h<sup>2</sup>ROV’s validator as well as its encoder. While the encoder introduces marginal overhead, the cost is dwarfed by h<sup>2</sup>ROV’s aggregate performance gains. Crucially, adoption of the AP model remains optional per router, allowing autonomous cost-benefit analysis by operators. In the second phase, when RTR PDUs with bitmap-encoded ROV rules become available<sup>5</sup>, h<sup>2</sup>ROV’s encoder can be bypassed. Critically, both phases can operate concurrently within a single administrative domain, enabling incremental AP model adoption without stranding legacy infrastructure.

## 9 Conclusion

While ROV remains a critical defense against BGP hijacking, existing AB-model systems struggle to scale with the increasing volume of ROV rules and velocity of BGP updates. Our proposed AP model and its instantiation, h<sup>2</sup>ROV, address this challenge through prefix-granular validation, reducing IPv4 lookup complexity to O(1) via levelbitmap optimization. However, IPv6’s sparse address hierarchy limits these gains, as h<sup>2</sup>ROV’s binary search adaptation achieves only O(log n) complexity. The integration of h<sup>2</sup>ROV into BIRD and FRRouting demonstrates its compatibility with classic router control planes, providing a practical pathway for hardware router adoption. The source code of the reference implementation of h<sup>2</sup>ROV is available at https://github.com/FIRLab-CNIC/h-2ROV.

## Acknowledgment

We sincerely thank our shepherd Hongqiang Liu and the anonymous reviewers for their insightful and constructive suggestions. This work was supported by the National Key R&D Program of China under Grant No.2022YFB3104800 and the National Natural Science Foundation of China under the Grant No. 62072430. The corresponding authors of this paper are Yanbiao Li and Gaogang Xie.

## References

[1] Yakov Rekhter, Tony Li, and Susan Hares. Rfc 4271: A border gateway protocol 4 (bgp-4), 2006.

[2] Matt Lepinski and S Kent. Rfc 6480: an infrastructure to support secure internet routing, 2012.

[3] Weitong Li, Zhexiao Lin, Md Ishtiaq Ashiq, Emile Aben, Romain Fontugne, Amreesh Phokeer, and Taejoong Chung. Rovista: Measuring and analyzing the route origin validation (rov) in rpki. In Proceedings of the 2023 ACM on Internet Measurement Conference, pages 73–88, 2023.

[4] Lancheng Qin, Li Chen, Dan Li, Honglin Ye, and Yutian Wang. Understanding route origin validation (rov) deployment in the real world and why manrs action 1 is not followed. NDSS, 2024.

[5] Bgpmon. https://www.bgpmon.net, 2024.

[6] Matthias Wählisch, Fabian Holler, Thomas C. Schmidt, and Jochen H. Schiller. RTRlib: An Open-Source library in c for RPKI-based prefix origin validation. In 6th Workshop on Cyber Security Experimentation and Test (CSET 13), Washington, D.C., August 2013. USENIX Association.

[7] The bird internet routing daemon. https://bird. network.cz/, 2024.

[8] Oliver Borchert, Kyehwan Lee, Kotikalapudi Sriram, Douglas Montgomery, Patrick Gleichmann, and Mehmet Adalier. Bgp secure routing extension (bgp-srx): Reference implementation and test tools for emerging bgp security standards. 2021.

[9] P Mohapatra, J Scudder, D Ward, R Bush, and R Austein. Rfc 6811: Bgp prefix origin validation, 2013.

[10] J Snijders, B Maddison, M Lepinski, D Kong, and S Kent. Rfc 9582: A profile for route origin authorizations (roas), 2024.

[11] R. Bush and R. Austein. The Resource Public Key Infrastructure (RPKI) to Router Protocol, Version 1. RFC 8210, September 2017.

[12] Yanbiao Li, Hui Zou, Yuxuan Chen, Yinbo Xu, Zhuoran Ma, Di Ma, Ying Hu, and Gaogang Xie. The hanging roa: A secure and scalable encoding scheme for route origin authorization. In IEEE INFOCOM 2022-IEEE Conference on Computer Communications, pages 21–30. IEEE, 2022.

[13] Michael Fredman and Michael Saks. The cell probe complexity of dynamic data structures. In Proceedings ofthe twenty-first annual ACM symposium on Theory of computing, pages 345–354, 1989.

[14] Bgp in 2023 – have we reached peak ipv4? https://labs.apnic.net/index.php/2024/01/ 05/bgp-in-2023-have-we-reached-peak-ipv4/, 2024.

[15] Donghong Jiang, Yanbiao Li, Yuxuan Chen, Jing Hu, Yi Huang, and Gaogang Xie. Heuristic binary search: Adaptive and fast ipv6 route lookup with incremental updates. In Proceedings of the 7th Asia-Pacific Workshop on Networking, pages 47–53, 2023.

[16] Frrouting project. https://frrouting.org/, 2024.

[17] Bgp in 2023 – bgp updates. https: //labs.apnic.net/index.php/2024/01/08/ bgp-in-2023-bgp-updates/, 2024.

[18] Index of /rpki/. https://ftp.ripe.net/rpki/, 2024.

[19] Routing information service (ris). https://www. ripe.net/analyse/internet-measurements/ routing-information-service-ris/, 2024.

[20] Sernes. https://www.sernes.cn/, 2024.

[21] The caida as relationships dataset. https: //www.caida.org/catalog/datasets/ as-relationships, 2024.

[22] Yossi Gilad, Avichai Cohen, Amir Herzberg, Michael Schapira, and Haya Shulman. Are we there yet? on rpki’s deployment and security. Cryptology ePrint Archive, 2016.

[23] South korean telco goes down, blames ddos attack, later admits its bgp broke. https://www.theregister. com/2021/10/26/kt\_outage\_bgp\_not\_ddos/, 2021.

[24] As rank. https://asrank.caida.org/, 2024.

[25] Hurricane electric. https://bgp.he.net/, 2024.

[26] Dmitri Krioukov, Fragkiskos Papadopoulos, Maksim Kitsak, Amin Vahdat, and Marián Boguná. Hyperbolic geometry of complex networks. Physical Review E—Statistical, Nonlinear, and Soft Matter Physics, 82(3):036106, 2010.

[27] Thomas Holterbach, Stefano Vissicchio, Alberto Dainotti, and Laurent Vanbever. Swift: Predictive fast reroute. In Proceedings of the Conference of the ACM Special Interest Group on Data Communication, pages 460–473, 2017.

[28] Thomas Alfroy, Thomas Holterbach, Thomas Krenc, KC Claffy, and Cristel Pelsser. The next generation of bgp data collection platforms. In Proceedings of the ACM SIGCOMM 2024 Conference, pages 794–812, 2024.

[29] Almekdad Abaid, Mahmoud Hraib, Abdulrazig Ben Ghazzi, and Salem Sati. Convergence time analysis of border gateway protocol using gns3. In 2021 IEEE 1st International Maghreb Meeting of the Conference on Sciences and Techniques ofAutomatic Control and Computer Engineering MI-STA, pages 689–694. IEEE, 2021.

[30] Cecilia Testart, Philipp Richter, Alistair King, Alberto Dainotti, and David Clark. To filter or not to filter: Measuring the benefits of registering in the rpki today. In Passive and Active Measurement: 21st International Conference, PAM 2020, Eugene, Oregon, USA, March 30–31, 2020, Proceedings 21, pages 71–87. Springer, 2020.

[31] Andreas Reuter, Randy Bush, Italo Cunha, Ethan Katz-Bassett, Thomas C Schmidt, and Matthias Wählisch. Towards a rigorous methodology for measuring adoption of rpki route validation and filtering. ACM SIGCOMM Computer Communication Review, 48(1):19–27, 2018.

[32] Nils Rodday, Ítalo Cunha, Randy Bush, Ethan Katz-Bassett, Gabi D Rodosek, Thomas C Schmidt, and Matthias Wählisch. Revisiting rpki route origin validation on the data plane. In Proc. of Network Traffic Measurement and Analysis Conference (TMA), IFIP, 2021.

[33] Tomas Hlavacek, Amir Herzberg, Haya Shulman, and Michael Waidner. Practical experience: Methodologies for measuring route origin validation. In 2018 48th Annual IEEE/IFIP International Conference on Dependable Systems and Networks (DSN), pages 634– 641. IEEE, 2018.

[34] Tomas Hlavacek, Haya Shulman, Niklas Vogel, and Michael Waidner. Keep your friends close, but your routeservers closer: Insights into {RPKI} validation in the internet. In 32nd USENIX Security Symposium (USENIX Security 23), pages 4841–4858, 2023.

[35] Reynaldo Morillo, Justin Furuness, Cameron Morris, James Breslin, Amir Herzberg, and Bing Wang. Rov++: Improved deployable defense against bgp hijacking. In NDSS, 2021.

[36] Man Zeng, Xiaohong Huang, Pei Zhang, Dandan Li, and Kun Xie. Improving prefix hijacking defense of rpki from an evolutionary game perspective. IEEE Transactions on Dependable and Secure Computing, 2024.

[37] Donghong Jiang, Yanbiao Li, Yuxuan Chen, Jing Hu, Yi Huang, and Gaogang Xie. Heuristic binary search: Adaptive and fast ipv6 route lookup with incremental prefix updates. IEEE/ACM Transactions on Networking, 2024.

[38] Examine border gateway protocol frequently asked questions. https://www.cisco.com/c/en/us/support/ docs/ip/border-gateway-protocol-bgp/ 5816-bgpfaq-5816.html, 2024.

[39] H3c routers document shelf-6w100. https://www. h3c.com/en/Support/Resource\_Center/EN/Home/ Routers/00-Public/Doc\_Sets/Doc\_Shelf/H3C\_ Routers\_Document\_Shelf-13071/?CHID=900688, 2024.

[40] index of rpkiviews. https://www.rpkiviews.org/, 2024.

![](images/196c6f859a278a37b68d091269dd8012408da4e9250dd90b9a95657302c8fc57.jpg)  
Figure 27: The number of hijacked route prefixes and those protected by ROAs.

## A ROA-Protected yet Hijacked Route Prefixes

This appendix provides supplementary results for the measurement described in Section 1.

We measured the number of hijacked prefixes and the number of prefixes for which ROAs were issued. BGPMon [5], a well-known BGP anomaly detection platform<sup>6</sup>, reports daily hijacking events. We use reported hijacking events collected from May 1, 2023-February 29, 2024, to measure the number of hijacked prefixes. Then, we identify whether these hijacked route prefixes are protected by RPKI using a set of ROAs archived by RIPE NCC on the same day. As shown in Figure 27, 21% ∼ 48% of route prefixes are protected by ROAs but are still hijacked, primarily due to the low ROV adoption rate.

## B Theorem Proof

This appendix provides proof of Theorem 1 introduced in Section 3.3.

Definition 8 Given a prefix p, thefirst n bits ofp are denoted by $B I T ( p , n )$

Definition 9 $p _ { i } \subseteq p _ { j }$ if and only if $B I T ( p _ { i } , | p _ { j } | ) =$ $B I T ( p _ { j } , | p _ { j } | )$ and $| p _ { j } | \le | p _ { i } |$

Proof. If $r p \not \subseteq R . p f x$ , there are two cases according to Definition 9:

<sup>6</sup>It has ceased to offer free service to the public since February 2024.

![](images/7eba77f11b4f2c038ab5d078e664e9da4cc228b4b23518650d693caf3b21e086.jpg)  
Figure 28: The number of daily announced and withdrawn ROAs.

1. $| R . p f x | > | r p |$ , or

$$
2 . \ B I T ( R . p f x , l ) \neq B I T ( r p , l ) , { \mathrm { w h e r e ~ } } l = | R . p f x |
$$

For the first case, according to the Definitions 6 and $9 , \forall p \in$ $A P _ { s e t } ( R ) , | p | \geq | R . p f x |$ , thus we can get $\forall p \in A P _ { s e t } ( R ) , | p | >$ |rp|. Therefore, $\forall p \in A P _ { s e t } ( R ) , r p \notin p .$

For the second case, according to the Definitions 6 and 9, $\forall p \in A P _ { s e t } ( R ) , B I T ( p , l ) = B I T ( R . p f x , l )$ , where $l = \left| R . p f x \right|$ thus we can get $\forall p \in A P _ { s e t } ( R ) , B I T ( p , l ) \neq B I T ( r p , l )$ . Therefore, $\forall p \in A P _ { s e t } ( R ) , r p \notin p .$

To sum up, in both cases, rp cannot be a sub-prefix of any authorized prefix in $A P _ { s e t } ( R )$ . Therefore, we conclude

$$
r p \not \subseteq R . p f x \implies \forall p \in A P _ { s e t } ( R ) , r p \not \subseteq p .\tag{4}
$$

$\mathrm { I f } \forall p \in A P _ { s e t } ( R ) , r p \notin p ,$ , according to Definition 7,we have $R . p f x \in A P _ { s e t } ( R )$ , then $r p \not \subseteq A B . p f x$ . Therefore, we can obtain

$$
\forall p \in A P _ { s e t } ( R ) , r p \not \subseteq p \Longrightarrow r p \not \subseteq R . p f x\tag{5}
$$

By combining Eqs. 4 and 5, we prove Theorem 1.

## C The Number of Daily Updated ROAs

This appendix provides additional results regarding the number of ROA updates, supplementing the analysis presented in Section 6.2.3 of the main text.

In this section, we measured the number of daily updated ROAs, including both announced ROAs and withdrawn ROAs. We collected the updated ROAs at 30-minute intervals from June 1, 2023 to May 31, 2024 provided by RPKIViews [40]. Then we calculated the number of updated ROAs generated in each interval and sum them up to obtain the total number of updates per day. The result is shown in Figure 28. Obviously, the number of daily updated ROAs is relatively small.

## D More Experimental Results

## D.1 Memory Usage Compared to RIB

This appendix provides additional results regarding the memory usage of five ROV schemes compared to RIB, supplementing the analysis presented in Section 1.

Table 3: The memory consumption of ROAs of five schemes compared to that of RIB in the current scenarios.
<table><tr><td rowspan=1 colspan=3>the size of ROAs (MB)</td><td rowspan=1 colspan=1>the size of RIB (MB)</td></tr><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>current</td><td rowspan=1 colspan=1>future</td><td rowspan=1 colspan=1>current</td></tr><tr><td rowspan=1 colspan=1>LPFST</td><td rowspan=1 colspan=1>48.79</td><td rowspan=1 colspan=1>109.40</td><td rowspan=5 colspan=1>111.92 (FRRouting)102.56 (BIRD)</td></tr><tr><td rowspan=1 colspan=1>HT</td><td rowspan=1 colspan=1>20.97</td><td rowspan=1 colspan=1>43.31</td></tr><tr><td rowspan=1 colspan=1>HT+PT</td><td rowspan=1 colspan=1>88.70</td><td rowspan=1 colspan=1>199.25</td></tr><tr><td rowspan=1 colspan=1>Patricia</td><td rowspan=1 colspan=1>78.98</td><td rowspan=1 colspan=1>179.00</td></tr><tr><td rowspan=1 colspan=1> $\overline { { \mathbf { n } ^ { 2 } \mathbf { R } \circ \mathbf { v } } }$ </td><td rowspan=1 colspan=1>21.19</td><td rowspan=1 colspan=1>23.25</td></tr></table>

To evaluate the additional memory overhead introduced by ROV across five schemes, we conducted a comparative analysis in two scenarios: the current real-world environment and a projected future scenario reflecting increased RPKI adoption. For the current scenario, we used the dataset ROA\_2024 to calculate the size of ROV rules. In the future scenario, we assume that all route prefixes will be authorized by ROAs. Therefore, we used BGP updates in dataset BGP\_RRC00 as a reference for the issued ROAs. In addition, we use BGP RIB from RRC00 on August 25, 2024 to evaluate the size of RIB. In both scenarios, we evaluated the memory overhead of five schemes used for ROV rule maintenance on two widely-used software routers: FRRouting and BIRD. As shown in Table 3, the memory requirements of existing ROV schemes are significantly lower than those of the RIB in the current environment. However, as RPKI adoption progresses, the memory consumption of these schemes (except for h<sup>2</sup>ROV) may become comparable to or even significantly exceed that of the RIB. It is noteworthy that h<sup>2</sup>ROV maintains consistently minimal memory overhead in both current and future scenarios, representing a significant improvement over existing solutions.

## D.2 Stability of Results

This section explains why the average of 100 runs was used as the experimental result at the beginning of Section 6.

To evaluate the performance stability of all ROV schemes, both implementations were subjected to 100 independent experimental trials with datasets BGP\_RRC00 and ROA\_2024, and visualized the results using box plots. As depicted in Figure 29 and Figure 30, the box lengths of all box plots are relatively short, and the median is close to the mean, indicating stable validation speed across trials. Therefore, all experimental results presented in this paper are based on the average of 100 runs.

## D.3 Original VS. Refined

This appendix provides additional results for the experiments described in Section 6.2.2.

We compare the validation speeds of the original and refined versions of h<sup>2</sup>ROV using the BGP\_20C dataset. The results, shown in Figures 31 and 32, clearly indicate that the

![](images/98725d9eb2bebdecf49df983a76f735e1b051a3649bd9bf41b8a00b61234ce6b.jpg)  
Figure 29: The validation speed (MVPS) distribution across 100 runs in IPv4.

![](images/1ec69febe13a3ae7ae3155215efa3eae106ce3433ab282ce60ed3eb6d2330c97.jpg)  
Figure 31: The validation speed of original and refined versions of h<sup>2</sup>ROV across different sets of BGP updates in IPv4.

refined version consistently outperforms the original version across different collectors.

## E More Details about Datasets

This appendix provides further details regarding datasets utilized in the experimental evaluation presented in Section 6.1.

The ROA datasets comprise ROA\_13Y and ROA\_2024, both sourced from RIPE NCC. The dataset ROA\_13Y contains ROAs collected annually on January 1 from 2012 to 2024, while the dataset ROA\_2024 contains ROAs from August 25, 2024. The BGP datasets consist of BGP\_RRC00, BGP\_13Y, BGP\_20C, BGP\_ROV, BGP\_IP46, and BGP\_SIZE. The dataset BGP\_RRC00 contains BGP updates collected by RRC00 on August 25, 2024. The dataset BGP\_13Y contains BGP updates provided by RRC00 on January 1 of each year between 2012 and 2024. The dataset BGP\_20C contains BGP updates collected from 20 RIPE RIS collectors on August 25, 2024. The dataset BGP\_ROV is randomly generated based on ROA\_2024, forming 66 subsets with 10% incremental ROV result proportions, each containing 100K updates. These randomly generated BGP updates are constructed as follows: the origin AS in each BGP update is randomly generated, and the IP prefix is generated by first creating a random 32-bit or 128-bit IP address, then selecting a mask length at random, and finally setting the bits beyond the mask length to 0. The dataset BGP\_IP46 is derived by sampling 400K updates from BGP\_20C and adjusting the proportion of IPv4 and IPv6 up dates in 10% increments, producing 11 subsets. Similarly, The dataset BGP\_SIZE constructed from BGP\_20C but varying the number of BGP updates to three predefined sizes: 10K, 100K, and 1,000K. Among these, BGP\_RRC00, BGP\_13Y, and BGP\_20C are based on real-world BGP traces, whereas BGP\_ROV, BGP\_IP46, and BGP\_SIZE are either randomly generated or selected according to predefined rules. Details about

![](images/cea01e23af847f9736bb7a1b76f820dfbcb253f1cf24063d38cbaafaacd9258c.jpg)  
Figure 30: The validation speed (MVPS) distribution across 100 runs in IPv6.

![](images/e924f0cfc182d0644ecfc2bf3a8067793249f6356251e1595d10de0a27cb0ac5.jpg)  
Figure 32: The validation speed of original and refined versions of h<sup>2</sup>ROV with different sets of BGP updates in IPv6.

BGP\_RRC00, BGP\_13Y, and BGP\_20C are presented in Table 4.

Table 4: The details about datasets.
<table><tr><td rowspan=1 colspan=1>Dataset</td><td rowspan=1 colspan=1>Date</td><td rowspan=1 colspan=1># of IPv4 entries</td><td rowspan=1 colspan=1># of IPv6 entries</td><td rowspan=1 colspan=1>Source</td></tr><tr><td rowspan=13 colspan=1>ROA_13Y</td><td rowspan=1 colspan=1>2012/1/1</td><td rowspan=1 colspan=1>1282</td><td rowspan=1 colspan=1>292</td><td rowspan=14 colspan=1>ARIN,RIPENCC,APNIC,LACNIC,AFRINIC</td></tr><tr><td rowspan=1 colspan=1>2013/1/1</td><td rowspan=1 colspan=1>3729</td><td rowspan=1 colspan=1>753</td></tr><tr><td rowspan=1 colspan=1>2014/1/1</td><td rowspan=1 colspan=1>7538</td><td rowspan=1 colspan=1>1301</td></tr><tr><td rowspan=1 colspan=1>2015/1/1</td><td rowspan=1 colspan=1>13852</td><td rowspan=1 colspan=1>2331</td></tr><tr><td rowspan=1 colspan=1>2016/1/1</td><td rowspan=1 colspan=1>25714</td><td rowspan=1 colspan=1>3599</td></tr><tr><td rowspan=1 colspan=1>2017/1/1</td><td rowspan=1 colspan=1>46143</td><td rowspan=1 colspan=1>5638</td></tr><tr><td rowspan=1 colspan=1>2018/1/1</td><td rowspan=1 colspan=1>77960</td><td rowspan=1 colspan=1>14557</td></tr><tr><td rowspan=1 colspan=1>2019/1/1</td><td rowspan=1 colspan=1>59924</td><td rowspan=1 colspan=1>10127</td></tr><tr><td rowspan=1 colspan=1>2020/1/1</td><td rowspan=1 colspan=1>108419</td><td rowspan=1 colspan=1>18370</td></tr><tr><td rowspan=1 colspan=1>2021/1/1</td><td rowspan=1 colspan=1>184381</td><td rowspan=1 colspan=1>30267</td></tr><tr><td rowspan=1 colspan=1>2022/1/1</td><td rowspan=1 colspan=1>256707</td><td rowspan=1 colspan=1>50590</td></tr><tr><td rowspan=1 colspan=1>2023/1/1</td><td rowspan=1 colspan=1>340052</td><td rowspan=1 colspan=1>73849</td></tr><tr><td rowspan=1 colspan=1>2024/1/1</td><td rowspan=1 colspan=1>405157</td><td rowspan=1 colspan=1>92160</td></tr><tr><td rowspan=1 colspan=1>ROA_2024</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>487751</td><td rowspan=1 colspan=1>116911</td></tr><tr><td rowspan=1 colspan=1>BGP_RRC00</td><td rowspan=1 colspan=1>2024/8/25</td><td rowspan=1 colspan=1>473412</td><td rowspan=1 colspan=1>507589</td><td rowspan=1 colspan=1>RRC00</td></tr><tr><td rowspan=13 colspan=1>BGP_13Y</td><td rowspan=1 colspan=1>2012/1/1</td><td rowspan=1 colspan=1>92486</td><td rowspan=1 colspan=1>547</td><td rowspan=13 colspan=1>RRC00</td></tr><tr><td rowspan=1 colspan=1>2013/1/1</td><td rowspan=1 colspan=1>26813</td><td rowspan=1 colspan=1>3545</td></tr><tr><td rowspan=1 colspan=1>2014/1/1</td><td rowspan=1 colspan=1>55163</td><td rowspan=1 colspan=1>1283</td></tr><tr><td rowspan=1 colspan=1>2015/1/1</td><td rowspan=1 colspan=1>29280</td><td rowspan=1 colspan=1>100109</td></tr><tr><td rowspan=1 colspan=1>2016/1/1</td><td rowspan=1 colspan=1>56114</td><td rowspan=1 colspan=1>8484</td></tr><tr><td rowspan=1 colspan=1>2017/1/1</td><td rowspan=1 colspan=1>129369</td><td rowspan=1 colspan=1>17985</td></tr><tr><td rowspan=1 colspan=1>2018/1/1</td><td rowspan=1 colspan=1>24043</td><td rowspan=1 colspan=1>9662</td></tr><tr><td rowspan=1 colspan=1>2019/1/1</td><td rowspan=1 colspan=1>419878</td><td rowspan=1 colspan=1>27081</td></tr><tr><td rowspan=1 colspan=1>2020/1/1</td><td rowspan=1 colspan=1>1563401</td><td rowspan=1 colspan=1>560336</td></tr><tr><td rowspan=1 colspan=1>2021/1/1</td><td rowspan=1 colspan=1>732461</td><td rowspan=1 colspan=1>622754</td></tr><tr><td rowspan=1 colspan=1>2022/1/1</td><td rowspan=1 colspan=1>395531</td><td rowspan=1 colspan=1>321171</td></tr><tr><td rowspan=1 colspan=1>2023/1/1</td><td rowspan=1 colspan=1>246565</td><td rowspan=1 colspan=1>469999</td></tr><tr><td rowspan=1 colspan=1>2024/1/1</td><td rowspan=1 colspan=1>542245</td><td rowspan=1 colspan=1>868546</td></tr><tr><td rowspan=23 colspan=2>BGP_20C    2024/8/25</td><td rowspan=1 colspan=1>473412</td><td rowspan=1 colspan=1>507589</td><td rowspan=1 colspan=1>RRC00</td></tr><tr><td rowspan=1 colspan=1>548969</td><td rowspan=1 colspan=1>243079</td><td rowspan=1 colspan=1>RRC01</td></tr><tr><td rowspan=1 colspan=1>438326</td><td rowspan=1 colspan=1>264281</td><td rowspan=1 colspan=1>RRC03</td></tr><tr><td rowspan=1 colspan=1>47883</td><td rowspan=1 colspan=1>26104</td><td rowspan=1 colspan=1>RRC04</td></tr><tr><td rowspan=1 colspan=1>111812</td><td rowspan=1 colspan=1>78794</td><td rowspan=1 colspan=1>RRC05</td></tr><tr><td rowspan=1 colspan=1>45943</td><td rowspan=1 colspan=1>29425</td><td rowspan=1 colspan=1>RRC06</td></tr><tr><td rowspan=1 colspan=1>146265</td><td rowspan=1 colspan=1>80305</td><td rowspan=1 colspan=1>RRC07</td></tr><tr><td rowspan=1 colspan=1>113893</td><td rowspan=1 colspan=1>63433</td><td rowspan=1 colspan=1>RRC10</td></tr><tr><td rowspan=1 colspan=1>222002</td><td rowspan=1 colspan=1>62804</td><td rowspan=1 colspan=1>RRC11</td></tr><tr><td rowspan=1 colspan=1>468027</td><td rowspan=1 colspan=1>280173</td><td rowspan=1 colspan=1>RRC12</td></tr><tr><td rowspan=1 colspan=1>119613</td><td rowspan=1 colspan=1>50995</td><td rowspan=1 colspan=1>RRC13</td></tr><tr><td rowspan=1 colspan=1>94229</td><td rowspan=1 colspan=1>58061</td><td rowspan=1 colspan=1>RRC14</td></tr><tr><td rowspan=1 colspan=1>200757</td><td rowspan=1 colspan=1>112557</td><td rowspan=1 colspan=1>RRC15</td></tr><tr><td rowspan=1 colspan=1>51621</td><td rowspan=1 colspan=1>31763</td><td rowspan=1 colspan=1>RRC16</td></tr><tr><td rowspan=1 colspan=1>3619</td><td rowspan=1 colspan=1>3198</td><td rowspan=1 colspan=1>RRC18</td></tr><tr><td rowspan=1 colspan=1>131208</td><td rowspan=1 colspan=1>19635</td><td rowspan=1 colspan=1>RRC19</td></tr><tr><td rowspan=1 colspan=1>292710</td><td rowspan=1 colspan=1>261981</td><td rowspan=1 colspan=1>RRC20</td></tr><tr><td rowspan=1 colspan=1>212891</td><td rowspan=1 colspan=1>107878</td><td rowspan=1 colspan=1>RRC21</td></tr><tr><td rowspan=1 colspan=1>15089</td><td rowspan=1 colspan=1>23071</td><td rowspan=1 colspan=1>RRC22</td></tr><tr><td rowspan=1 colspan=1>155382</td><td rowspan=1 colspan=1>84208</td><td rowspan=1 colspan=1>RRC23</td></tr><tr><td rowspan=1 colspan=1>340887</td><td rowspan=1 colspan=1>114207</td><td rowspan=1 colspan=1>RRC24</td></tr><tr><td rowspan=1 colspan=1>806405</td><td rowspan=1 colspan=1>638830</td><td rowspan=1 colspan=1>RRC25</td></tr><tr><td rowspan=1 colspan=1>51992</td><td rowspan=1 colspan=1>27539</td><td rowspan=1 colspan=1>RRC26</td></tr></table>