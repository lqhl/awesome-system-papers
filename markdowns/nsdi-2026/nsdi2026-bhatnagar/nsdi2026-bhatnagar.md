USENIX

THE ADVANCED COMPUTING SYSTEMS ASSOCIATION

## Secure Vickrey Auctions for Online Advertising

Archit Bhatnagar, University of Michigan; Yunming Xiao, The Chinese University of Hong Kong, Shenzhen; Ang Chen and Amrita Roy Chowdhury, University of Michigan

https://www.usenix.org/conference/nsdi26/presentation/bhatnagar

# This paper is included in the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation.

May 4–6, 2026 • Renton, WA, USA

ISBN 978-1-939133-54-0

Open access to the Proceedings of the 23rd USENIX Symposium on Networked Systems Design and Implementation is sponsored by

King Abdullah University of

![](images/f6a01a34bedb757bc2508cdbf04aee1bd5a8f12a42b54b73b85f77e20f5cd652.jpg)

# Secure Vickrey Auctions for Online Advertising

Archit Bhatnagar Yunming Xiao<sup>†</sup> Ang Chen Amrita Roy Chowdhury University of Michigan <sup>†</sup>The Chinese University of Hong Kong, Shenzhen

## Abstract

Online advertising is an essential part of the web ecosystem. When a user’s browser lands on a webpage, advertisers bid for the ad space. An auction algorithm (e.g., Vickrey/second-price auction) is executed to determine the winner and the price; ideally, only this information is revealed, and everything else (i.e., the losing bids and the bidder identities) is kept private. However, achieving these privacy goals under a malicious security model, while operating under stringent performance requirements for online advertising, is challenging.

Obsidian enables secure Vickrey auctions for online advertising with three ideas: a new Multiparty Computation (MPC)- friendly encoding scheme that decouples bid values from bidders’ identities; a novel use of function secret sharing to shift the cost of encoding validation to an offline phase; and a lightweight ring signature scheme to anonymously verify bidders. Obsidian outperforms generic MPC and homomorphic encryption approaches by orders of magnitude. Moreover, it also surpasses the state-of-the-art system, Addax, which is tailored to ad auctions under a weaker (covert) threat model and leaks more information.

## 1 Introduction

Online web advertising must meet privacy goals while satisfying stringent performance requirements at scale. Every page load triggers a real-time protocol that handles sensitive financial and personal data across a distributed set of parties, spanning browsers, publishers, ad exchanges, and advertisers, which must complete in hundreds of milliseconds. Online ads generate over \$260 billion annually in the U.S. alone [43], making it the economic engine of the modern web, and powering the business models of major platforms, such as Google and Facebook. Real-time ad auctions are the backbone of this ecosystem. When a user visits a publisher’s site, their browser initiates an auction via an ad exchange. The exchange shares user metadata with advertisers, collects bids, runs the auction, and delivers the winning ad—all within a fraction of a second.

Given the scale and financial stakes of online advertising, its privacy concerns are increasingly gaining attention:

Bid Confidentiality. A major risk from the bidder’s (i.e., advertiser) perspective is the exposure of bid values <sup>1</sup>, which can reveal sensitive business strategies. Advertisers’ bid amounts often reflect proprietary information, such as targeting logic, campaign priorities, or real-time business decisions—data that can be exploited by a malicious ad-exchange. This risk is exacerbated in Vickrey auctions, which incentivize bidders to disclose their true valuations. These concerns are not merely theoretical: Google has been accused of leveraging insider access to past bid data to gain unfair advantages when its subsidiaries participated in auctions [44]; additional reports allege that Google pressured Facebook to abandon “header bidding”—a more open and decentralized bidding mechanism—by offering privileged data advantages that skewed the auction in Facebook’s favor [2]. Google has also been found to “tune” the auction outcome to raise advertising revenues [13].

Bidder Anonymity. Another privacy concern of ad auctions is the exposure of bidder identities, which can inadvertently leak information about the user. Since advertisers are invited to participate in an auction based on a user’s personal data—such as browsing history, demographics, and inferred interests—the very presence of a bidder reveals sensitive information about the user. For example, if a user is shown ads for experimental cancer treatments, one could reasonably infer that someone in their household is likely affected by the disease. Hence, bidder identities serve as a proxy for user profiling, and their concealment is key to better user privacy.

In response to these concerns [2, 28, 60], there has been a concerted push toward privacy-preserving ad auctions from both industry [9, 10, 11] and academia [65, 71, 72]. Google’s recent FLEDGE/Protected Audience API (Section 2) sand boxes the entire auction within the browser, ensuring that sensitive data never leaves users’ devices. However, this does not provide formal cryptographic guarantees and has been shown to be vulnerable to practical attacks [29]; placing the entire trust onto the browser also creates concerns, since a malicious browser could extract bid values/patterns and manipulate auction outcomes arbitrarily. The academic community has also studied cryptographic protocols for secure auctions in the context of secure multiparty computation (MPC), but most existing solutions are designed for generic auction settings and assume architectural features (e.g., direct communication among bidders or trusted third-party auctioneers) that are incompatible with today’s web advertising infrastructure. The most relevant work to our setting is Addax [72], which specifically targets online ad auctions—it provides real-time performance but is limited to first-price auctions and only provides covert security; it does not address bidder anonymity.

Obsidian closes this gap by enabling secure Vickrey auctions with both bid confidentiality and bidder anonymity— even in the malicious threat model. It also delivers real-time performance while integrating seamlessly with today’s ad infrastructure. In Obsidian, each bidder’s value is secret-shared between two parties—the browser and the ad exchange— which then jointly execute an MPC protocol for the auction <sup>2</sup>.

A conceptual challenge in secure Vickrey auctions is the decoupling of bidder identities I and bid values V. In firstprice auctions, the values and identities are coupled together, and once we sort the tuples [V,I] by bid values, the first entry [v ,i ] determines both the winner and their price. However, in Vickrey auctions, this entry only allows us to identify the winner’s identity $i _ { 1 } ;$ we still need to look at $\left[ \nu _ { 2 } , i _ { 2 } \right]$ to determine the second-highest bid. Hence, the auction needs to maneuver carefully to avoid unwanted leakage—namely, v<sub>1</sub>, which would reveal the winner’s original bid, and i , which would reveal the closest contender (linking them to their bid v ). Breaking the coupling between I and V to execute the auctions, and then securely linking them back to determine the winner and price, therefore, is key in devising a solution.

Obsidian introduces three new ideas. First, we propose a new Vickrey auction algorithm based on an encoding scheme that decouples bidder identities from their bid values. This algorithm is MPC-friendly, relying only on linear operations, amenable to efficient implementation under secret-sharingbased MPC. Second, while the above algorithm makes the actual computation of the auction more efficient, it introduces a new challenge in the malicious threat model—ensuring that submitted encodings are well-formed (i.e., syntactically valid). To resolve this, Obsidian’s MPC protocol leverages a novel application of function secret sharing to shift the cost of validating encodings entirely to an offline phase, therefore achieving malicious security almost for free in the online phase. Finally, achieving bidder anonymity becomes more complex under the malicious threat model, as we must also ensure that all participants are legitimate advertisers. Without this, an unauthorized party could flood the auction with fake bids. Obsidian addresses this by proposing a lightweight ring signature scheme which allows each bidder to prove membership in an authorized set without revealing their exact identity.

We have implemented Obsidian and evaluated it against several baselines. Obsidian outperforms generic MPC (MAS-COT [49] on MPSPDZ [48]) and homomorphic encryption (SEAL [8, 31]) solutions by orders of magnitude, under the same malicious security model. Compared to Addax [72], which leaks more information for Vickrey auctions<sup>3</sup> and assumes only a weaker covert security model, Obsidian improves the performance by 15.4% for auction latency and 4 − 10× for ad-exchange throughput. These findings show that Obsidian is a practical solution that can offer strong privacy guarantees without compromising on performance.

## 2 Motivation

Fig. 1 illustrates the workflow of online advertising. When a browser (i.e., a user) visits a publisher’s website (e.g., Facebook), it triggers three steps that ultimately result in an ad being displayed on the page. 1. Bid accumulation. Upon the user’s visit, the publisher contacts an ad exchange (e.g., run by Google), which forwards a bid request to a set of advertisers <sup>4</sup> (e.g., Adidas, Nike) for the available ad slot. Each advertiser computes a bid based on their strategy, and user information (e.g., browsing history, demographics, and inferred interests), which may be maintained by both the publisher and the advertiser depending on the tracking mechanisms. 2. Auction. The exchange collects all bids and executes an auction to determine the winner—this is the heart of the en tire workflow and the focus of Obsidian. Obsidian aims to provide a privacy-preserving solution for this stage, while remaining efficient enough for real-time deployment. 3. Ad delivery. The ad exchange forwards the winner’s ad tag to the publisher to render their page and subsequently bills the winning advertiser. Additional telemetry (e.g., click-through rates, conversions, and other engagement metrics) may be col lected to analyze the performance of the ad campaign based on the user’s interaction with the ad.

![](images/42f961a704aec1a437e14422e445ff16df27ff5422c03e7c66e5160746849305.jpg)  
Figure 1: The architecture and workflow of online ads.

## 2.1 Need for privacy

In practice, today’s ad exchanges like Google’s Display & Video 360 and Meta’s Audience Network collect plaintext bids from advertisers on a central server, enforcing bid confidentiality only through contractual terms of service. The OpenRTB protocol [4], which governs the majority of programmatic advertising today, transmits bid requests and responses as plaintext over TLS, treating the exchange as a fully trusted broker. These exchanges further share user data (like demographics and history) to invite bidders, thus both the bidder identities and their bids are known to these exchanges.

In response to growing regulatory and public scrutiny over how user data is handled in online advertising, the ad tech industry is giving browsers greater control over the above process. A prominent trend across several proposals—including Turtledove [3], Parrot [5], Dovekey [1] and the most recent Protected Audience API [11] (formerly known as FLEDGE)—is to run the entire ad auction within the user’s browser. This grants users greater agency by allowing them to control which bidders can participate, and hides bidder identities from both publishers and ad exchanges, thereby protecting users’ privacy. However, this browser-centric model places complete trust in the user. Since the entire auction runs locally on the user’s device, a malicious user can relatively easily extract the values of all private bids, violating bidder privacy. Worse still, a more devious user could arbitrarily tamper with the auction process, compromising its integrity. To mitigate these issues, other proposals such as Dovekey [1] and Ibex [71] instead outsource the auction to two or more non-colluding servers (e.g., the bidders themselves [39, 52]) using MPC. However, generic MPC approaches introduce significant performance overhead, limiting practical deployment.

![](images/a47774d3296cbdf2c8ec8a3eb015e1140b9a2485af23c64288aad5c928bcd97b.jpg)  
Figure 2: Steps covered by Obsidian are marked in red.

## 2.2 Obsidian

Obsidian builds on the existing ad infrastructure with minimal modifications (Fig. 2), in the (2+1)-party setting which is an MPC model known for its efficiency [22, 68]. The protocol is divided into offline and online phases. The offline phase is independent of the input data (i.e., the bids) and can be executed at any time in advance, amortized across many auctions, since a single offline execution generates material for a batch of upcoming auctions and can be scheduled opportunistically during device idle time. The online phase performs the actual auction computation after the bids have been collected: the bidders’ values are secret-shared between two parties—the browser and the ad exchange—who jointly execute an MPC protocol to run Vickrey auctions. An auxiliary server (i.e., “dealer”) participates only in the offline phase to generate and distribute correlated randomness to both the browser and the exchange, but it is not involved in the online execution. As a result, our protocol is asymmetric, with the dealer performing a different set of tasks than the browser and the exchange. This design allows us to offload the computationally intensive work to the offline phase, maintaining high performance during the online phase. This setup places an overhead on the browser computing linear operations over secret shares in the online phase, while the offline phase can be run asynchronously. This is consistent with recent industry proposals shifting more computation to the browser for better privacy.

Existing services like Divvi Up [42]<sup>5</sup> provide infrastructure for non-colluding auxiliary servers, and could fulfill the role of the dealer in practice. The offline phase can be scheduled during periods of device inactivity (e.g., overnight while charging), minimizing user disruption. It is also possible to eliminate the dealer entirely by using a separate MPC protocol between the browser and the exchange to generate the necessary randomness, albeit at a higher computational overhead during the offline phase.

Threat Model. Obsidian is designed to operate under the malicious threat model. During the offline phase, either (1) the dealer may be malicious, providing ill-formed correlated randomness that must be verified; or (2) one of the browser or ad exchange parties may be malicious. In this case, the entire MPC computation must be performed in a “dishonest majority” setting [22, 68] due to our asymmetric protocol design, since the dealer does not participate in the online phase. During the online phase, either the browser or the ad exchange may be corrupted and attempt to violate the privacy goals stated above. Additionally, any number of bidders may be malicious and collude with a corrupt browser or ad exchange. Security Guarantees Bid Confidentiality. The value of every bid, except the second-highest one, remains private. This is inherent to Vickrey auction semantics, since the winner pays the second-highest price. Any winning party, by design, learns the price they must pay; this does not constitute a privacy leak beyond what the auction mechanism itself requires. Bidder Anonymity. Obsidian adheres to the privacy goals of recent in-browser auction proposals, ensuring that only the browser learns the identities of participating bidders. After the auction is executed, only the browser learns the identity of the winning bidder, but it does not learn the bid rankings of the losing bidders. Moreover, the ad exchange, publisher, and other bidders learn nothing about the identities of any bidders—not even the winner. As a result, all bidders remain completely anonymous to all parties except the browser.

Non-Goals. Obsidian focuses strictly on the privacy concerns that arise during the computation of the auction outcome—beginning from the moment bids are submitted and ending when a winner is selected. In particular, in the preauction phase: (1) how the bidders are decided upon and vetted, (2) how the bidders compute their bids (based on information about user profiles and internal business logic), are beyond the scope of Obsidian. Nevertheless, it is straightfor ward to address them by combining Obsidian with existing techniques for oblivious bidding, such as those proposed in Ibex [71]. Similarly, in the post-auction phase, (1) how the ad gets delivered and rendered on the webpage and (2) how the exchange privately bills the winning advertiser, are orthogonal to our design. These tasks can also be supported by integrating Obsidian with existing systems [30, 55, 66].

## 3 Vickrey Auction Algorithm

Challenge. A naïve approach to implementing Vickrey auctions in a two-party MPC setting is to securely (and partially) sort all bids, extract the top two values, and return the index of the highest bid along with the second-highest value. However, this is computationally expensive because secure comparisons, being non-linear operations, are not amenable to linear secret-sharing schemes. Each secure comparison incurs significant computational and communication overheads, requiring multiple rounds of interaction [56, 57]. While garbled circuits handle such non-linear operations more efficiently, they incur a high communication cost that grows with the number of bidders. In practice, auctions must complete within hundreds of milliseconds to meet the stringent latency requirements of real-time bidding systems [7, 12]. Consequently, achieving both high throughput and low latency is critical, rendering both approaches ill-suited for practical deployment.

Our Approach. We address the problem by proposing a novel Vickrey auction algorithm specifically designed to be MPC-friendly. The algorithm relies solely on linear operations, making it compatible with secret-sharing-based MPC protocols. This is important as linear operations require no interaction between parties during the online phase, and all communication is a single round of share exchange. Network latency is minimized as the round-trip count remains constant regardless of the number of bidders or the bid domain size. For clarity, we first present the algorithm as it would run in the clear, and defer its secure implementation in MPC to the next section. We assume n bidders, each with a private bid $b _ { i } .$ Without loss of generality, bids are discrete and belong to the domain $[ d ] = \{ 1 , \cdots , d \}$ . We initially assume there are no ties, and later explain how ties can be handled.

Algorithm. Our algorithm works in three stages:

Encoding Bids. First, a bid value $b \in [ d ]$ is encoded as a binary vector with 1s followed by b-1 trailing 0s:

$$
\operatorname { E } ( b ) = \underbrace { [ 1 , \dots , 1 } _ { d - ( b - 1 ) } , \underbrace { 0 , \dots , 0 } _ { b - 1 } ]
$$

All bids form a matrix $ { \mathbf { b } } \in \{ 0 , 1 \} ^ { n \times d }$ , where the row $\mathbf { b } [ i ] [ : ]$ corresponds to the unary encoding $\operatorname { E } ( b _ { i } )$ of the i-th bidder. Computing the Second-Highest Bid. We compute the columnwise sum of b and denote the j-th column as $\begin{array} { r } { c _ { j } = \sum _ { k = 1 } ^ { n } \mathbf { b } [ k ] [ j ] } \end{array}$ Since $\mathbf { b } [ k ] [ j ] = \operatorname { E } ( b _ { k } ) [ j ] = 0 , \forall j < b _ { k } ,$ , this corresponds to the number of bidders with bids at most $j .$ Hence, the secondhighest bid corresponds to the smallest $j ^ { * }$ such that $c _ { j ^ { * } } =$ $n - 1$ . That is, n − 1 bidders bid at most $j ^ { * }$ , with at least one bidder placing a bid of exactly $j ^ { * }$

Identifying the Winner. Finally, the winner has placed a bid strictly greater than $j ^ { * }$ , making them the highest bidder. We can identify the winner as the unique row $k ^ { * }$ in b, such that, ${ \mathbf b } [ k ^ { * } ] [ j ^ { * } ] = { \mathrm E } ( b _ { k * } ) [ j ^ { * } ] = 0$ , encoding a bid higher than $j ^ { * } .$ Example: The following table illustrates this for a simple example with four bidders and a bid domain of size 8. The column-wise sum rises to $n - 1 = 3$ (where $n = 4$ is the number of bidders) at the column index of 5. Hence, $j ^ { * } = 5$ and the second-highest bid is 5. Among the bidders, only Bidder 3 has a 0 at this position, meaning that it has a higher bid and is identified as the winner.

Algorithm 1 Obsidian’s Vickrey Auction Algorithm   
Input: Bids $\overline { { \{ b _ { 1 } , \cdots , b _ { n } \} } }$ where each $\overline { { b _ { i } \in \{ 1 , \ldots , d \} } }$   
Output: Winner index $k ^ { * }$ and second-highest bid $j ^ { * }$   
1 (\* Encode bids \*)   
2 for $k = 1$ to n do   
3 Encode $b _ { k }$ into bit vector $\operatorname { E } ( b _ { k } )$ of length $\vert d \vert \colon$   
$\mathrm { E } ( b _ { k } ) [ i ] = \left\{ { \begin{array} { l l } { 1 } & { { \mathrm { i f } } b _ { k } \geq i } \\ { 0 } & { { \mathrm { o t h e r w i s e } } } \end{array} } , { \mathrm { f o r } } i = 1 , \ldots , | d | \right.$   
4 (\* Column-wise sum \*)   
5 for $j = 1$ to |d| do   
6 $\begin{array} { r l r } { \ L } & { { } } & { c _ { j } = \dot { \Sigma } _ { k = 1 } ^ { n } \operatorname { E } ( b _ { k } ) [ j ] } \end{array}$   
7 (\* Identify second-highest bid, may have ties \*)   
8 $T \gets n - 1 ~ .$ // Initialize threshold to handle ties   
9 while $j ^ { * }$ notfound do   
10 for $j = n$ to 1 do   
11 if $\mathbf { \dot { \gamma } } _ { c _ { j } } = T$ then   
12 $j ^ { * } \gets j$   
break   
13 $T \gets T - 1$ // Decrease threshold   
14 (\* Identify winner \*)   
for $k = \dot { 1 }$ to n do   
15 if $\mathrm { E } ( b _ { k } ) [ j ^ { * } ] = 0$ then   
16 Set $k ^ { * }  k$ break

Resolving Ties. Next, we consider resolving ties when there are $t \geq 2$ bidders who have placed the highest bid $( \mathrm { i . e . }$ , the maximum value among all bids), the smallest index $j ^ { * }$ with $c _ { j ^ { * } } = n - t$ corresponds to the second-highest value. The win ner is now selected at random from all t bidders (rows) with a 0 in the j<sup>∗</sup>-th column.

<table><tr><td>Bidder</td><td>8 7</td><td>6</td><td>5</td><td>4</td><td>3</td><td>2</td><td>1</td></tr><tr><td>Bidder 1 (bid=5)</td><td>1 1</td><td>1</td><td>1</td><td>0</td><td>0</td><td>0</td><td>0</td></tr><tr><td>Bidder 2 (bid=3) Bidder 3 (bid=7)</td><td>1 1 1 1</td><td>1 0</td><td>1 0</td><td>1 0</td><td>1 0</td><td>0 0</td><td>0 0</td></tr><tr><td>Bidder 4 (bid=2)</td><td>1 1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>0</td></tr><tr><td>Column Sum</td><td>4 4</td><td>3</td><td>3</td><td>2</td><td>2</td><td>1</td><td>0</td></tr></table>

The correctness of the algorithm is formalized by the following lemma, we include a proof for this in Appendix 1.

## Lemma 1. Algorithm 1 implements Vickrey auction.

Moreover, this algorithm can be implemented using simple linear operations, and the structure of our encoding allows us to clearly disentangle the bid values (columns) from the bidder identities (rows). This separation is the key to efficiently implementing it under MPC, discussed next.

## 4 Obsidian Design

## 4.1 Building Blocks

Linear Secret Shares. LSS is an MPC technique that allows mutually-distrusting parties to securely compute over secret inputs. We use $[ x ]$ to denote a linear secret sharing of an input $x \in \mathbb { F }$ . Throughout, F denotes a finite field, and λ is the security parameter governing the computational security of the cryptographic primitives. Each party $P _ { i }$ holds a share $[ x ] _ { i }$ such that $\begin{array} { r } { \bar { \sum _ { i = 1 } ^ { k } } [ x ] _ { i } = x . \mathrm { L S S } } \end{array}$ supports local linear operations. Authenticated Secret Shares. We use SPDZ-style [35, 50] Auth-Secret shares, which ensure the integrity of the shared secrets. This approach augments the secret shares with an additional sharing of an information-theoretic message authentication code (IT-MAC). Each party shares $[ \gamma ]$ for a secret MAC key $\gamma \in \mathbb { F }$ , and for a shared value [x], they also share the corresponding MAC [γ· x]. We denote $\langle x \rangle = ( [ x ] , [ \gamma \cdot x ] )$ to be the authenticated secret sharing for a secret x and $\langle x \rangle _ { i } = ( [ x ] , [ \gamma \cdot x ] ) \in \mathbb { F } ^ { 2 }$ as the authenticated secret share held by party $P _ { i }$ . ASS also supports local linear operations.

Function Secret Share (FSS). A two-party function secret sharing [23, 24] scheme splits a function f into succinct function shares such that individual shares provide no information about function $f ,$ yet when their evaluations are aggregated at any input point $x ,$ they reconstruct the correct output $f ( x ) . \mathrm { A }$ two-party FSS construction consists of a pair of algorithms:

$K _ { 1 } , K _ { 2 } \gets \mathrm { G e n } ( \mathbb { 1 } ^ { \lambda } , f )$ : Takes as input the security parameter $1 ^ { \lambda }$ and a function specification $f ,$ generates and returns two keys $K _ { 1 }$ and $K _ { 2 }$

$y _ { i } \gets \mathrm { E v a l } ( K _ { i } , \boldsymbol { x } )$ : Takes as input a key $K _ { i }$ and an evaluation point $x ,$ then outputs a value y<sub>i</sub> representing the i-th party’s share of $f ( x )$

The correctness property ensures that combining the evaluation outputs $y _ { 1 } + y _ { 2 } = f ( x )$ for any input x. We focus on distributed point functions (DPFs), which implement FSS for point functions $f _ { \alpha , \beta }$ where $f _ { \alpha , \beta } ( \alpha ) = \beta$ and $f _ { \alpha , \beta } ( \alpha ^ { \prime } ) = 0$ for all $\alpha ^ { \prime } \neq \alpha$ . We denote the DPF generator algorithm as Gen $( 1 ^ { \lambda } , \mathsf { \alpha } , \mathsf { \beta } )$ , with evaluation performed using Eval. For $f _ { \alpha , \beta }$ if $e = \operatorname { E v a l } ( K _ { 1 } , x ) + ( K _ { 2 } , x )$ for x over the entire function domain $| \mathcal { D } |$ , the expanded shares are of the one-hot form: $\mathbf { e } = ( 0 , \ldots , 0 , \beta , 0 , \ldots , 0 )$ where $\beta$ appears at position α. The evaluated share for party i at x is then the i-th share of this one-hot encoding, $\mathrm { i . e . , } y _ { i } ( x )$ such that $y _ { 1 } ( x ) + y _ { 2 } ( x ) = f _ { \mathbb { \alpha } , \beta } ( x )$ for all x. We use EvalAll to denote a full domain evaluations which can be performed more efficiently.

Verifiable Function Secret Sharing (VFSS). VFSS extends FSS by enabling parties to check that the shares are wellformed. Specifically, in the context of DPFs, it allows the parties to check that the expanded vector is indeed a valid one-hot encoding. This is typically done with the help of malicious sketching protocols [21, 68].

Commitment scheme A commitment scheme allows a sender to commit to a secret value and later open it in a verifiable way, such that a receiver can verify whether the revealed value is consistent with the committed one.

Signature scheme A digital signature scheme enables a signer to provide cryptographic authentication for a message, which a receiver can subsequently verify. The scheme is formally characterized by three algorithms:

$( \mathrm { s k , p k } ) \mathrel { \mathop { \longleftarrow } } \mathrm { S i g . k e y G e n } ( 1 ^ { \lambda } )$ : Takes the security parameter $1 ^ { \lambda }$ as input & generates a sign-verify key pair $( s k , p k )$

$\sigma \xleftarrow { \updownarrow } \operatorname { S i g . s i g n } ( \operatorname { s k } , m ) ;$ Given a signing key sk and message m, produces a signature σ.

$b \gets \mathrm { S i g . v e r i f y } ( \mathrm { p k } , \sigma , m )$ : Takes a verification key pk, signature σ, and message m, then returns $b = 1$ if σ is a valid signature on m under pk, and $b = 0$ otherwise.

Ring signatures are a special type of signature, where a user adaptively defines a ring R of users (of which it is a member), and then generates a signature that can be verified as having been generated by some user in that ring (without revealing precisely which one; formal definition is in App. A.3).

Key Agreement Protocol. A key agreement protocol consists of a tuple of the following three algorithms:

$( \mathrm { p p } ) \xleftarrow { \mathbb { S } } \mathbf { K A . p a r a m } ( 1 ^ { \kappa } )$ . The parameter generation algorithm samples a set of public parameters pp with security parameter κ.

$( \mathrm { p k } , \mathrm { s k } ) \mathrel { \mathop  } \mathrm { K A }$ .gen(pp). Key generation samples a public/secret key pair from the public parameters.

$\mathbf { s k } _ { i j }  \mathbf { K A . a g r e e ( p k } _ { i } , \mathbf { s k } _ { j } )$ . The key agreement protocol receives a public key pk and a secret key sk<sub>j</sub> as input and generates the shared key sk<sub>ij</sub>.

Unless stated otherwise, we assume the following key generation algorithm: (sk, $\begin{array} { r } { \mathbf { \Theta } , g ^ { \mathrm { s k } } ) \gets \mathrm { K e y } \mathrm { G e n } ( g , \mathbb { G } ) } \end{array}$ , where $g$ is a generator of a cyclic group G in which the Decisional Diffie-Hellman (DDH) assumption holds.

Anonymized Bulletin Board. We assume the availability of a public, anonymized bulletin board U, accessible to all parties, as in prior work [20, 62, 63]. In practice, U can be implemented as an append-only log hosted at a public web address, allowing anyone to post messages anonymously. All parties have read and write access to $\mathcal { U } ,$ which serves as a broadcast mechanism [59].

Authenticated Encryption provides confidentiality and in tegrity guarantees for messages exchanged between two parties. It consists of a tuple of three algorithms as follows:

$k \overset { \mathbb { S } } {  } \mathsf { A E . g e n } ( 1 ^ { \mathsf { \kappa } } )$ The key generation algorithm outputs a private key k where κ is the security parameter.

$\bar { \boldsymbol { x } } \mathbin { \{ \stackrel { \mathbb { S } } { - } \mathsf { A E } . \mathsf { e n c } ( \boldsymbol { k } , \boldsymbol { x } ) } $ . Encryption takes as input a key k and a message x, and outputs a ciphertext x.

• x ← AE.dec(k, x). Decryption takes as input a ciphertext and a key and outputs either the original plaintext or a special error symbol ⊥ on failure.

Pseudorandom Function. A pseudorandom function (PRF) is a deterministic function from a random seed and an input, such that the output is computationally indistinguishable from truly random one. Here we use the Dodis-Yampolskiy PRF [36] which is detailed in App. A.1.

Non-interactive Zero-Knowledge Argument of Knowledge. We use non-interactive zero knowledge argument ZK and argument of knowledge ZKPoK for a relation ${ \mathcal { R } } .$ . For our purposes, we require the following properties from ZK and

ZKPoK: Perfect completeness; Computational Soundness;   
Computational Zero-Knowledge.

## 4.2 Workflow

Challenge. Consider the basic approach: each bidder encodes their bid using E, generates secret shares of the encoded vector, and sends these shares to the browser and the exchange to execute Algorithm 1. While this protocol is efficient, as it only involves linear operations, it still faces an important challenge in the malicious threat model. Specifically, a corrupt bidder could send a malformed encoding—that is, a vector that does not conform to the expected format (a contiguous sequence of 1s followed by 0s)—and can compromise the correctness of the protocol. Verifying that an encoding is well-formed involves detecting a single transition from 1 to 0. Naïvely performing this check requires secure multiplications to compare adjacent bits, which scales as $O ( n d )$ . Since each secure multiplication involves interaction between parties, the verification process incurs significant communication cost.

Our Approach. We address this challenge through a novel use of VFSS, which shifts the task of generating shares of the encoded bids from the bidders to the three computation parties – browser, exchange, and the dealer. Concretely, Obsidian makes two key observations. First, if a bidder with bid b generates VFSS keys for the DPF $f _ { b , 1 }$ –which outputs 1 only on input b and 0 elsewhere–and shares these keys with the browser B and the exchange E, then the resulting outputs can be locally transformed into secret shares of $\operatorname { E } ( b )$ . These shares can then serve directly as inputs to the MPC protocol that securely executes Algorithm 1. Now this introduces the additional overhead of verifying that the FSS keys are well-formed (i.e., they encode a valid DPF). This is where our second observation comes into play: the verification process can be entirely offloaded to an offline phase with the help of the dealer D. As a result, Obsidian incurs no additional overhead in the online phase for verifying the well-formedness of bids. By leveraging this novel usage of FSS, Obsidian achieves malicious security (almost)forfree.

Detailed workflow. For ease of exposition, we begin with a relaxed setting where the exchange can learn the identities of the bidders just like the browser. Concretely, at the end of the protocol execution, both the browser and the exchange learn the identity of the winner and the price to charge, but nothing more. Importantly, the privacy of the losing bid values remains protected, and so does the bid ranking of all losing bidders. In Section 4.3, we extend the protocol to hide bidder identities from the exchange as well.

4.2.1 Setup Phase Obsidian has a one-time setup phase where all parties are initialized with the system-wide parameters, namely the security parameter λ, public parameters for the key agreement protocol $p p \overset { \mathfrak { S } } {  } \mathrm { K A . p a r a m } ( 1 ^ { \lambda } )$ , and a field F. Let $\mathcal { V } ^ { \ast }$ denote the set of all legitimate bidders, i.e., advertisers who have registered with the exchange. In each auction, the browser selects a subset of these bidders to participate. We assume that all the parties–browser B, exchange E and all the bidders in $\mathcal { V } ^ { \ast } { \mathrm { - a r e } }$ authenticated with the help of standard public key infrastructure (PKI). This PKI enables the parties to register identities (public keys), and sign messages using their identity (associated secret keys), such that others can verify this signature, but cannot impersonate them [61]. Additionally, both the browser and the exchange establish a common secret key with each bidder $\mathcal { V } _ { i } \in \mathcal { V } ^ { \ast }$ using the key agreement protocol, denoted by $\mathbf { s k } _ { \mathcal { B } , i }$ and $\mathbf { s k } _ { \mathcal { E } , i }$ respectively. Finally, we assume that the browser and exchange communicate over a private, authenticated channel. All parties also have both read and write access to the public bulletin board U via anonymous communication channels [37].

![](images/867f2dc250f26d8a79c9f883eb90c60292534bf2d2095eeef2db3b00a761e2a2.jpg)  
Figure 3: Workflow for using FSS to convert masked bid into shares of the encoded form of the bid.

4.2.2 Offline Phase. In the offline phase, we leverage the dealer D to generate the FSS keys. Since the dealer does not know the actual bids (which are only revealed during the online phase), it generates FSS keys for a random DPF, i.e., $f _ { r , 1 }$ for some random $r \in [ d ]$ . These keys can later be converted to correspond to the DPFs of the actual bids during the online phase. We now describe how Obsidian securely verifies the correctness of these keys under the malicious threat model. Our design follows the general approach proposed by [68], which we briefly summarize. In this setting, two main challenges must be addressed:

• Browser B or exchange E is malicious. Given that the FSS keys are correctly generated by the dealer, the shares obtained by expanding these keys will later be converted into secret shares of the bid encodings during the online phase. Hence, the challenge is to ensure that B and E perform the correct computation over these expanded shares for the auction algorithm in the online phase. To address this, we require the expanded values to be authenticated secret-shares, i.e., shares augmented with SPDZ-style MACs (see Section 4.1). Since the DPF encodes a point function, the corresponding MAC shares also form a DPF. As a result, we can meet this requirement by having the dealer generate not only the FSS keys for the DPF $f _ { r , 1 }$ , but also additional FSS keys for the MAC shares $f _ { r , \alpha } .$ where α is a global MAC key.

• Dealer D is malicious. Here, we have to verify that the DPF keys and correlated randomness r generated by the dealer are well-formed. This corresponds to verifiable

FSS (see Section 4.1) and is enforced with the help of a malicious sketching scheme.

Concretely, in the offline phase the dealer D samples a random index $r \in [ d ]$ and a MAC key $\alpha \in \mathbb { F }$ and generates two pairs of DPF keys as:

$$
( \mathsf { K } _ { r } ^ { \mathcal { B } } , \mathsf { K } _ { r } ^ { \mathcal { E } } ) \overset { \mathcal { S } } { \longleftarrow } \mathrm { F S S . } \mathrm { g e n } ( 1 ^ { \lambda } , r , 1 ) , ( \mathsf { K } _ { \alpha } ^ { \mathcal { B } } , \mathsf { K } _ { \alpha } ^ { \mathcal { E } } ) \overset { \mathcal { S } } { \longleftarrow } \mathrm { F S S . } \mathrm { g e n } ( 1 ^ { \lambda } , r , \alpha )
$$

The dealer then sends to the browser B the keys $\{ \mathsf { K } _ { r } ^ { \mathcal { B } } , \mathsf { K } _ { \alpha } ^ { \mathcal { B } } \}$ along with the linear secret shares $\{ [ r ] _ { \mathcal { B } } , [ \alpha ] _ { \mathcal { B } } \}$ . It sends the analogous keys and shares to the exchange E. Next, the parties ${ \mathfrak { o } } \in { \mathcal { B } } , { \mathcal { E } }$ engage in a malicious sketching protocol which verifies the following properties:

${ \sf K } _ { r } ^ { \sigma } , { \sf K } _ { \alpha } ^ { \sigma }$ form shares of well formed DPFs

2 $[ r ] _ { \sigma }$ form shares of the index of the DPFs

• The expanded shares [y] = FSS.evalAll(K ) and $[ m _ { \mathrm { y } } ] _ { \sigma } =$ FSS.eva $\mathsf { I A I I } ( \mathsf { K } _ { \alpha } )$ satisfy $m _ { y } = \mathbf { \alpha } \cdot \mathbf { y }$

The details of the sketching scheme are provided in $\mathsf { A p - }$ pendix A.4. Instead of using two separate keys, an optimization is encoding both the function & its MAC shares within a single DPF key by extending its payload. This effectively halves the cost of FSS.evalAll. The dealer generates n such keys for DPFs of the form $f _ { ( r _ { i } , 1 ) } , r _ { i } \in [ d ] , i \in [ n ]$ (and their corresponding MACs) where n is the upper bound on the number of bidders participating in the online phase of each auction. Additionally, it generates d DPFs over the domain $[ n + 1 ] ^ { 6 }$

Lastly, the dealer D generates shared random bit strings with both the browser $( \{ \mathbf { v } _ { \mathcal { B } , i } \} _ { i = 1 } ^ { n } )$ and the exchange $( \{ \mathbf { v } _ { E , i } \} _ { i = 1 } ^ { n } )$ , each of length determined by the security parameter λ. It then publishes the commitments to the random masks used in the DPFs, specifically $\mathsf { H } ( r _ { i } | | \mathsf { v } _ { \mathcal { B } , i } | | \mathsf { v } _ { \mathcal { E } , i } )$ , on the bulletin board.

4.2.3 Online Phase We begin by considering the relaxed privacy setting, where both the browser B and the exchange E share the same view of the protocol. In this setting, both B and E are aware of the set of bidders $\mathcal { V } \subseteq \mathcal { V } ^ { * } = \mathcal { V } _ { 1 } , \cdots , \mathcal { V } _ { n }$ participating in the current auction. As noted in Section 2.2, the selection mechanism for $\mathcal { V }$ is out of scope for this work.

Recall that from the offline phase, B and E hold $n + 1$ authenticated shares of one-hot vectors in $\{ 0 , 1 \} ^ { d }$ , denoted by $\langle y _ { i } \rangle _ { i = 1 } ^ { n + 1 }$ . These are constructed by expanding the DPF keys for the functions $f _ { ( r _ { i } , 1 ) }$ and $f _ { \left( r _ { i } , \boldsymbol { \alpha } \right) }$ . Each share $\left. y _ { i } \right.$ consists of linear secret shares $[ y _ { i } ]$ and their corresponding SPDZ-style MACs $\left[ m _ { y _ { i } } \right]$ such that $m _ { y _ { i } } = \mathbf { \alpha } \cdot \boldsymbol { y } _ { i }$

We now describe how to use the shares $\left. y _ { i } \right.$ to obtain authenticated shares of a bidder $\mathcal { V } _ { i } ^ { \flat } \mathrm { s }$ bid $b _ { i } .$ For each bidder $\mathcal { V } _ { i } ,$ , the browser encrypts its share of the corresponding random index $[ r _ { i } ] _ { \mathcal B }$ and the bit string $\boldsymbol { \nu } _ { \mathcal { B } , i }$ using an authenticated encryption scheme with their common secret key $\mathbf { s k } _ { \mathcal { B } , i }$ as

AE.enc $\left( [ r _ { i } ] _ { \mathcal { B } } | | \mathbf { v } _ { \mathcal { B } , i } , \mathrm { s k } _ { \mathcal { B } , i } \right)$ and posts the ciphertext to the public bulletin board U. The exchange performs the same operation with its own share $[ r _ { i } ] _ { \mathcal { E } }$ and the bit string $\boldsymbol { \ v } _ { \mathcal { E } , i }$ using the common secret key $\mathbf { s k } _ { \mathcal { E } , i }$

Each bidder $\mathcal { V } _ { i }$ retrieves both ciphertexts from the bulletin board and decrypts them using the respective shared keys to reconstruct the full mask $r _ { i } .$ The bidder then verifies that r matches the commitment com<sub>r</sub> previously published by the dealer $\mathcal { D } ^ { 7 }$ . If the check fails, indicating that incorrect shares may have been submitted, the bidder aborts the protocol. If the check passes, the bidder computes their masked bid value as $a _ { i } = b _ { i } - r _ { i }$ . To further prevent the dealer from learning $b _ { i }$ (since the dealer knows $r _ { i } )$ , the bidder encrypts $a _ { i }$ separately under the shared secret keys with the browser and the exchange. The bidder then publishes the resulting ciphertexts on the bulletin board.

Upon receiving the ciphertexts, both B and $\mathcal { E }$ decrypt their respective ciphertexts. Using the revealed value $a _ { i } ,$ they can derive additive shares of a shifted vector $\left. \hat { y } _ { i } \right.$ , defined as:

$$
\langle { \hat { y } } _ { i } [ j ] \rangle = \langle y _ { i } [ j + a _ { i } ] { \bmod { d } } \rangle
$$

It is easy to see that this shifted vector corresponds to the shares of the DPF $f _ { b _ { i } , 1 }$ . Next, the shares for $\left. \tilde { y } _ { i } \right. = \left. \mathrm { E } ( b _ { i } ) \right.$ can be constructed as

$$
\begin{array} { c } { { \langle \tilde { y } _ { i } [ 1 ] \rangle = \langle \hat { y } _ { i } [ 1 ] \rangle } } \\ { { \langle \tilde { y } _ { i } [ j ] \rangle = \hat { y } _ { i } [ j - 1 ] \rangle + \hat { y } _ { i } [ j ] , j \in [ 2 , d ] . } } \end{array}
$$

The shares constructed this way are guaranteed to be wellformed (i.e., correspond to a valid encoding) since the FSS keys were verified in the offline phase. We further highlight the workflow for converting a masked bid to its encoded form using FSS keys expanded in the offline phase in Fig. 3.

From here, Obsidian assembles the matrix of bid encodings ⟨b⟩ and proceeds to compute the auction algorithm 1. In particular, the browser and the exchange can now locally compute the shares of the column-wise sum as $\begin{array} { r } { \left. c _ { j } \right. = \sum _ { k = 1 } ^ { n } \left. \mathbf { b } [ k ] [ j ] \right. } \end{array}$ and securely compute the column sums needed for the auction. However, two technical challenges must be addressed before we can proceed to computing the value of the secondhighest bid. First, we have to determine whether there exists a tie. Second, we can reveal only the smallest index j such that $c _ { j } = n - k$ where k is the number of bidders tied for the highest bid. Revealing anything else about the rest of the $c _ { j } \mathbf { s }$ leaks extra information. A straightforward approach is to evaluate the predicate $\langle c _ { j } \rangle = = n - 1$ sequentially for each j in ascending order until the condition is met. If no such index exists, this implies a tie at the highest bid, and the process can be repeated with the condition $\langle c _ { j } \rangle = = n - 2$ , and so on. Note that in Vickrey auctions, the number of tied bidders and their identities are part of the output to be revealed.

However, this naive method requires communication rounds that scale with the size of the bid domain, which is inefficient for latency. To address this, we again leverage FSS. In particular, we first convert $\langle c _ { j } \rangle$ to shares of the DPF $f _ { c _ { j } , 1 }$ over the domain $[ n ]$ . This can be done similarly to the strategy mentioned above, with a slight modification. Let $\langle y _ { i } ^ { \prime } \rangle _ { i = 1 } ^ { d }$ be the shares of DPFs over the domain [n] expanded in the offline phase. Now the browser and the exchange can directly perform an authenticated opening of $t _ { j } = r _ { j } ^ { \prime } - c _ { j }$ where $r _ { j } ^ { \prime }$ is the random index of $\left. y _ { j } ^ { \prime } \right.$ . Using $t _ { j } , \langle y _ { j } ^ { \prime } \rangle$ can be shifted to form the shares of $f _ { c _ { j } , 1 }$ as before. Let this resulting share be denoted by the one-hot vector $\langle \tilde { y ^ { \prime } } _ { j } \rangle$ . For ease of exposition, assume there is no tie at the highest bid. Then there must exist some $j$ such that $c _ { j } = n - 1$ , and at least one of the vectors $\tilde { y } _ { j }$ will have its $( n - \dot { 1 } ) ^ { t h }$ entry set to 1, ensuring

$$
1 + \sum _ { j = 1 } ^ { d } \tilde { y _ { j } ^ { \prime } } [ n - 1 ] > 1 .
$$

Instead of computing this inequality directly over secret shares—which would be expensive, as it involves non-linear operations—we again employ FSS to perform this check efficiently. We treat this sum as a lookup input to a function represented via FSS: if the sum is 1, the function returns 1; otherwise, it returns 0. We convert $\begin{array} { r } { \sum _ { j = 1 } ^ { d } \langle \tilde { y _ { j } ^ { \prime } } [ n - 1 ] \rangle } \end{array}$ to the shares of its one-hot vector representation using FSS as above. Let this be denoted by ⟨h⟩. Now, for the above equation to hold, we must have $h [ 1 ] = 0 ;$ the browser and the exchange can reconstruct $\langle h [ 1 ] \rangle ^ { \bar { 8 } }$ and verify this.

Once the absence of a tie is confirmed, we proceed to solve the second challenge: identifying the smallest index $j$ for which $c _ { j } = n - 1$ . Since the column-wise sums $\{ c _ { j } \} _ { j = 1 } ^ { d }$ are monotonically increasing, this index can be determined efficiently by testing whether $c _ { j } \geq n - 1$ for each $j .$ Unlike the naive sequential approach, this test can be performed in parallel across all indices. The smallest index satisfying the condition corresponds to the second-highest bid. This test can be implemented using $\tilde { y } _ { j } ^ { \prime }$ obtained earlier. In particular, for each $j \in [ d ]$ , we evaluate

$$
\tilde { y } _ { j } ^ { \prime } [ n - 1 ] + \tilde { y } _ { j } ^ { \prime } [ n ] = 1
$$

The smallest index for which this holds is the desired one. Once this index is found, the corresponding column of $\left. \mathbf { b } \right.$ can be opened to identify the unique row where the value is 0, which corresponds to the winning bidder.

If a tie is detected— $- \mathrm { i . e . , i f } \ h [ 1 ] = 1$ from the FSS-based tie detection step—we repeat the above process by checking whether there exists some $j$ such that $c _ { j } = n - 2$ , and so on, until the appropriate value is found. To further improve efficiency, rather than checking all values linearly, we can adopt a binary search approach over the possible values of $c _ { j } \in { 0 , \ldots , n - 1 }$ . Given k tied for the winner, we can change the previous equation to $\begin{array} { r } { \sum _ { l = 0 } ^ { k } \tilde { y _ { j } ^ { \prime } } [ n - l + 1 ] = 1 } \end{array}$

## 4.3 Extension for Anonymizing Bidders

Challenge. We now describe extending the above solution to provide anonymity for the bidders with respect to the exchange. In this setting, the browser B is solely responsible for selecting the set of active bidders $\mathcal { V } \subseteq \mathcal { \dot { V } } ^ { \ast }$ and is the only party that knows the identities of the bidders in $\mathcal { V }$ (as a set). Introducing anonymity, however, raises challenges in maintaining bidder credibility. Without safeguards, malicious actors could impersonate legitimate bidders or submit multiple bids in the same auction. To prevent this, we must ensure:

• The exchange can verify that each bidder is legitimate, $\mathrm { i . e . , }$ , in $\mathcal { V } ^ { \ast }$ , via an anonymous credential check.

• The exchange can enforce rate limits, so that each bidder can submit at most one bid per auction round.

• The browser can validate that parties submitting a bid are members of the selected set $\mathcal { V }$ and identify them.

While existing cryptographic primitives can address each of these requirements in isolation, designing a unified protocol that satisfies all three simultaneously—while remaining practically efficient—remains an open challenge. In particular, the key challenge—and what makes our setting unique—is that validation is split across two different parties: the exchange must check global legitimacy (membership to $\mathcal { V } ^ { \ast } )$ and enforce rate limits. At the same time, the browser must validate membership in the selected subset $\mathcal { V } .$ Existing anonymous credential systems are not designed to accommodate this split trust model.

Our Approach. Obsidian co-designs both the system architecture and cryptographic protocols. In particular, we design a lightweight cryptographic protocol in which all three parties—the browser, exchange, and bidders—communicate exclusively via the public, anonymous bulletin board U. Our core idea is a novel ring signature scheme that allows bidders to anonymously prove membership in $\mathcal { V } ^ { \ast }$ . This requires a few additional steps at the beginning of the protocol to obtain the masked bids $b _ { i } = r _ { i } - s _ { i }$ from the bidders in an anonymized manner. The rest of the protocol is exactly the same as in Section 4.2.3.

Our protocol begins after the browser B has selected the set of bidders, denoted by $\mathcal { V } = \mathfrak { p k } _ { 1 } , \cdots , \mathfrak { p k } _ { n }$ , and notified them through a secure channel. The browser then publishes commitments to each bidder on the public bulletin board in the form $\mathsf { H } ( \mathsf { p k } _ { i } | \mathsf { p } _ { i } )$ , where each $\rho _ { i }$ is a random bit string of length determined by the security parameter λ. Additionally, the exchange assigns a unique auction identifier ψ to every auction and publicly announces it.

Anonymous Credential Check. This task has two main objectives. First, the exchange must be convinced that it is interacting with a legitimate bidder, i.e., someone in $\mathcal { V } ^ { \ast }$ without learning their specific identity. Second, the exchange must establish a session key with the bidder for this auction to securely transmit private information. In particular, the exchange needs to send its share of $[ r _ { i } ] _ { \mathcal { E } }$ to the anonymous bidder and, in turn, obtain the masked bid $r _ { i } - b _ { i }$ , which is necessary for the bidder to compute masked bid values used in forming the final secret shares, as described in Section 4.2.3. These objectives can be accomplished as follows. Let R be the set of public keys of all members in $\mathcal { V } ^ { \ast }$ i.e., $R = \{ \mathsf { p k } _ { i } \mid \mathcal { V } _ { i } \in \mathcal { V } ^ { * } \}$ . Suppose a bidder generates a fresh ephemeral key pair $( \mathrm { p k } ^ { \prime } , \mathrm { s k } ^ { \prime } ) \gets$ KeyGen(pp), and signs $\mathsf { p k } ^ { \prime }$ using a ring signature w.r.t $R ,$ i.e., $\sigma \gets \mathrm { R S . S i g n } ( R , \mathrm { s k } _ { i } , \mathrm { p k } ^ { \prime } )$ The bidder then sends $( \mathrm { p k } ^ { \prime } , \sigma )$ to the exchange. Upon receiving and verifying the ring signature, the exchange computes a common secret key for securely communicating with the anonymous bidder $\mathcal { V } _ { i } \mathrm { . }$

Next, we elaborate on the construction of such a ring signature, which is similar in spirit to the one in [47]. For ease of exposition, we describe it only in the context relevant to our setting, with a formal definition in Appendix A.3. The bidder $\mathcal { V } _ { i }$ first computes a PRF evaluation on $\mathrm { p k } ^ { \prime }$ using their (static) secret key $\mathbf { s k } _ { i } ,$ as $\gamma = \mathcal { F } ( \mathrm { s k } _ { i } , \mathsf { H } ( \mathbf { p k } ^ { \prime } ) )$ . Then, the bidder $\mathcal { V } _ { i }$ issues a commitment to their (static) public key, denoted $\mathrm { c o m } _ { \mathrm { p k } _ { i } }$ and then constructs the following two zero-knowledge proofs: proof of set-membership in $R \colon$

$$
\pi _ { 1 } = Z { \mathsf { K } } \{ { \mathsf { O p e n } } ( { \mathsf { c o m } } _ { \mathrm { p k } _ { i } } ) \in R \}
$$

and proof of correct PRF evaluation:

$$
\pi _ { 2 } = \mathsf { Z K P o K } \{ \mathsf { s k } _ { i } | y = \mathcal { F } ( \mathsf { s k } _ { i } , \mathsf { H } ( \mathrm { p k } ^ { \prime } ) ) , \mathsf { O p e n } ( \mathsf { c o m } _ { \mathsf { p k } _ { i } } ) = g ^ { \mathrm { s k } _ { i } } \}
$$

We adopt a specific PRF proposed by Dodis and Yampolskiy [36] as its algebraic structure facilitates efficient composition with ZKPs. This PRF supports efficient verification of evaluations using bilinear maps, so the above proof can be reduced to proving the correctness of a single pairing check:

$$
\pi _ { 2 } = \mathsf { Z K } \{ p = \mathrm { O p e n } ( \mathrm { c o m } _ { \mathsf { p k } _ { i } } ) , e ( g ^ { \mathsf { H } ( \mathrm { p k } ^ { \prime } ) } p , \gamma ) = e ( g , g ) \}
$$

Thus, $\pi _ { 2 }$ serves as a signature on $\mathrm { p k } ^ { \prime }$ by the party with the secret key $\mathrm { s k } _ { i } \mathrm { - } \mathrm { i } . \mathrm { e } .$ , the legitimate owner of $\mathrm { p k } _ { i }$ Combined with the proof of set membership, $\pi _ { 1 }$ , which shows that $\mathrm { p k } _ { i }$ is one of the valid public keys in $R ,$ the tuple $\mathfrak { O } = \{ \mathrm { c o m } _ { p k _ { i } } , \mathrm { p k } ^ { \prime } , \pi _ { 1 } , \pi _ { 2 } \}$ constitutes the desired ring signature on the message pk<sup>′</sup>.

Anonymous Rate-Throttling. The next challenge is to enforce rate-limiting, ensuring that each bidder can submit at most one bid per auction, without compromising anonymity. For this, we associate each bidder with a unique token for each auction. Each bidder computes a per-auction token as ${ \boldsymbol { \tau } } = { \sf H } ( \mathbf { { s k } } _ { i } \parallel \boldsymbol { \psi } )$ using there , (static) secret key sk<sub>i</sub>. Next, they compute a ZKP of the correct computation:

$$
\pi _ { 3 } = \mathsf { Z K P o K } \left\{ \mathrm { s k } _ { i } \left| \tau = \mathsf { H } ( \mathrm { s k } _ { i } \left\| \Psi \right) , \mathsf { O p e n } ( \mathrm { c o m } _ { \mathrm { p k } _ { i } } ) = g ^ { \mathrm { s k } _ { i } } \right. \right\}
$$

The tuple $\left( \mathrm { c o m } _ { \mathrm { p k } _ { i } } , \tau , \pi _ { 3 } \right)$ proves that the token was correctly generated by the owner of $\mathrm { p k } _ { i } .$ , and enables the exchange to rate-limit by checking for duplicate tokens.

Authentication. Finally, the browser B needs to authenticate and identify a bidder, i.e., verify that they are in the set of bidders selected for this round $\mathcal { V } _ { i } \in \mathcal { V } .$ . To achieve this, each bidder encrypts the opening of their commitment under the secret key $\mathbf { s k } _ { \mathcal { B } , i }$ shared with the browser: $\bar { s } \gets \mathrm { A E . e n c } ( \mathrm { s k } _ { \mathcal { B } , i } , \mathrm { O p e n } ( \mathrm { c o m } _ { \mathrm { p k } _ { i } } ) )$ and publishes $( c , m )$ on U. The browser B then decrypts s using $\mathbf { s k } _ { \mathcal { B } , i }$ to recover the opening of $\mathrm { c o m } _ { \mathrm { p k } _ { i } }$ and verifies that the opening is correct. This establishes a link between the messages published (Eq. 1) by the bidder and their identity, which is known only to the browser.

In summary, each bidder publishes the following tuple

$$
( l _ { i } , { \mathrm { c o m } } _ { \mathrm { p k } _ { i } } , { \mathrm { p k } } ^ { \prime } , \gamma , \tau , \overline { { s } } , \pi _ { 1 } , \pi _ { 2 } , \pi _ { 3 } )\tag{1}
$$

on the anonymous bulletin board U, where $l _ { i } { } ^ { 9 }$ is a per-auction identifier assigned by the browser when notifying the bidder of their selection.

Upon reading this tuple from $\mathcal { U } ,$ the browser B decrypts s using $\mathbf { s k } _ { \mathcal { B } , i }$ to recover the opening of $\mathrm { c o m } _ { \mathrm { p k } _ { i } }$ , verifies it against the commitment, and then checks the validity of $\mathrm { Z K P s } .$ . If all checks pass, it publishes 1) a signed message $( \mathrm { m s g } = \tt { O K } , \tt { \sigma } ( \mathrm { m s g } , \mathrm { s k } _ { \mathcal { B } } ) )$ on $\mathcal { U } ,$ signaling to the exchange that the bidder is valid; and 2) the ciphertext of its share of the random mask and the corresponding bit string AE.Enc $( \mathrm { s k } _ { \mathcal { B } , i } , [ r _ { i } ] _ { \mathcal { B } } | | \mathbf { v } _ { \mathcal { B } , i } )$ using the secret key common with $\mathcal { V } _ { i } .$

Next, the exchange verifies all ZKPs in the bidder’s tuple. Upon successful verification, it generates an ephemeral key pair $( \mathrm { s k } ^ { \prime \prime } , \mathrm { p k } ^ { \prime \prime } )$ , performs a key agreement protocol using the bidder’s ephemeral public key $\mathrm { p k } ^ { \prime }$ , and publishes its random mask’s share along with the corresponding bit string $\mathbf { v } _ { \mathcal { E } , i } ,$ encrypted under the derived session key. It also includes a signed message containing $\mathrm { p k } ^ { \prime \prime }$ to ensure authenticity.

The bidder $\mathcal { V } _ { i }$ then decrypts both shares, $[ r _ { i } ] _ { \mathcal B }$ and $[ r _ { i } ] _ { \mathcal { E } } ,$ reconstructs the full mask $r _ { i } ,$ and verifies its consistency with the commitment previously published by the dealer. Upon successful verification, the bidder computes the masked bid value $a _ { i } = b _ { i } - r _ { i } . $ . This masked bid is then encrypted under both the session key with the exchange and the shared key with the browser, and published on the bulletin board. The remainder of the protocol proceeds exactly as in Section 4.2.3. Ultimately, only the browser learns the identity of the winner, as it is the only party that knows the public keys of all the bidders. To summarize, Fig. 9 and Fig. 10 illustrate the formal workflow of the online phase with this extension and the offline phase, respectively.

Note. We envision that bidder authentication need not be performed in every single auction. Instead, the browser and the exchange could randomly select a subset of auctions to perform the full authentication process. This selective, randomized verification reduces overhead while still providing a meaningful deterrence against misbehavior.

## 4.4 Discussion and Security Analysis

Efficiency. Obsidian uses an encoding scheme that decouples bids from bidder identities. The row-wise and column-wise computation precisely identifies the winning bid and the winner, without revealing additional information, and only linear operations are involved. The well-formedness checks can be entirely offloaded to the offline phase, so Obsidian achieves malicious security (almost) <sup>10</sup> for free in the online stage.

Constant Round Communication. Obsidian incurs a constantround communication, independent of both the bid domain size and the number of bidders. This is enabled by the embarrassingly parallel structure of the computation.

General-purpose Algorithm. Our core algorithm can be easily modified to identify the k-th highest value, while providing the same privacy guarantees.

We use the simulation paradigm [61] to prove Obsidian’s security guarantees. The ideal functionality (Fig. 12), formal theorem (Thm. 3), and full proof are in App. A.5.

Theorem 1. Obsidian is secure against a static adversary that can corrupt at most one among the browser, the exchange, or the dealer, and any number ofbidders, guaranteeing:

• Correctness. Only the set of valid bidders selected by the browser can participate in the auction.

• Privacy of bid values. All parties learn only the secondhighest bid value, and nothing else.

• Privacy of bidder identity. Only the browser learns the identity of the highest bidder; all other parties learn nothing about bidder identities.

## 5 Evaluation

Our evaluation answers the following questions: a) How does Obsidian perform at different stages of the auction, and how well does it scale with the number of bidders and bid domains? b) How well does Obsidian perform against other baseline systems? c) What are the auction throughputs and response latencies that Obsidian can achieve?

We have implemented Obsidian in 1500+ lines of Rust code; our implementation and baseline evaluations are open-sourced and available at github.com/architbhatnagar/obsidian-nsdi-ae. For the ZKPs, we use the commitand-prove paradigm and use Legosnark [40], Groth-Sahai proof system [41] and the ZK set-membership proof from [18]. The typical number of bidders for an auction is between 30 and 50 [15, 69], but we test a wider range from 25 to 100 bidders. The bid prices for online ad auctions typically vary between cents to a dollar [70]; therefore, we benchmark with bid domains of size up to 10,000 (i.e., 13-bit wide bids), which can well represent this range with fine step granularity. For the comparison over WAN, we use TCP sockets to connect the different parties and use netem to control the network latency. The timing measurements start when bids are received and end when the auction completes. All experiments are performed on an Intel Xeon Silver 4310 server with 48 cores.

## 5.1 Microbenchmarks

We benchmark the three stages of Obsidian: offline precomputation, online auction, and credential verification. These benchmarks set the network latency to zero to measure the scalability of the system, along two dimensions: a) the number of bidders (from 50 to 800), and b) the size of the domain (from 128 to 4096). We double the step size along each dimension for experiments, run 1000 trials for each benchmark with different bids, and report the average. When scaling the domain size, we set the number of bidders to be 100; when scaling the number of bidders, we set the domain size to 1024. Offline stage. The orange, dotted lines in Fig. 4 show the precomputation time (we parallelize DPF evaluations) and the communication overheads in the offline stage. We see that both computation and communication overheads of this stage scale linearly with the domain size (note that both axes are log scale), because the cost is dominated by DPF evaluations, which scale linearly with the domain size. Similarly, the number of DPF evaluations scales linearly with the number of bidders; hence the computation time scales linearly (Fig. 4c). Online auction. The blue, solid lines in Fig. 4 shows the computation and communication overheads of the online auction stage—both scale roughly linearly across the number of bidders and bid domains. This is expected since, as discussed in Section 4.2.3, the size and the number of DPF shares that Obsidian needs to compute and communicate are linearly dependent on the number of bidders and the domain size.

Credential verification. We now benchmark the credential verification extension, by measuring the total message generation times for the bidders, browser, and the exchange. Fig. 8c shows the results. To measure the overheads at the bidder, we include the time for each bidder to generate the three proofs (as discussed in Section 4.3), and the setup costs for generating these proofs (e.g., commitments, encryption, hashing, and PRF computation). For the browser and the exchange, we benchmark the overheads incurred per bidder, which are the verification time of the three proofs. We found that the verification adds an overhead of only around 270ms, which is low enough to be practical. The browser and the exchange can perform batched verification for further improvement. As stated in Section 4.3, we envision that in practice, this verification will be performed at random instead of for all auctions.

## 5.2 Comparison Against Baseline Solutions

Next, we compare Obsidian’s performance against the baseline systems, where auctions occur through TCP sockets over

![](images/c99dc476c7b1035d2ee3b584f162a7c7c72e52eb9eb781d4495626ddb72fea82.jpg)  
(a) Compute latency with different domain sizes (100 bidders).

![](images/f0c0c0ba1a95da016fb8e182a28a1c9c758999a5e571e17c76e7e33a5bad6704.jpg)  
(b) Comm. cost with different domain sizes (100 bidders).

![](images/ae6363df90a3dafab553a0d27e500cd6fbbdc174bcc7db279dc9d7e077b9e995.jpg)  
(c) Compute latency with different #bidders (domain: 1024).

![](images/51954de923e297e5044e8099608817f81e5fc063107d3b0bcff1a0408d45f637.jpg)  
(d) Comm. cost with different #bidders (domain: 1024).

Figure 4: Microbenchmarks of Obsidian for the offline and online auction computation stages (without credential verification). We test its scalability in two dimensions: the number of bidders (from 50 to 800), and the sizes of the domains (from 128 to 4096). We double the step size along each dimension and repeat each measurement 1000 times and report the average. Furthermore, we fix the #bidders when scaling the domain size and vice versa. Across all cases, the online auction time is less than 35ms, which is fast enough to be deployed in a practical online advertising setting.

![](images/757b64d73975a4d330deeeafbd601593128d198b084514e4f0be0756412c2abf.jpg)  
Figure 5: Auction latency across different #bidders

![](images/866c033905f11eb210d3b9774a9ed6ed738eef8b25cfc969f2d3fa83f523b7a2.jpg)  
Figure 6: Auction latency across different domain sizes

![](images/5e23dd3847e1918d0adca2d96c2c262fa1cf7add71cf504e76c0e1688ee7953f.jpg)  
Figure 7: Obsidian achieves higher throughput and better median/99percentile latency than Addax.

a netem-based network with various WAN latencies set by this tool. We measure the latencies starting from the time when the bids are received until the auction computation (without credential verification for Obsidian).

We use the following baseline systems. (i) A recent auction system, Addax [72], which operates under a weaker (i.e., covert) threat model and leaks additional information under Vickrey auctions (leaks the highest bid value as well). (ii) An MPC framework, MPSPDZ [48], running an efficient sorting algorithm using MASCOT [49] with the optimal performance setting (with 4 threads, based on our measurements). (iii) A homomorphic encryption method, SEAL [8], running the topk maxID algorithm [32]. For all systems, we compared the latencies for performing Vickrey auctions for the same setting (i.e., domain size, #bidders).

Fig. 5 shows the latency of these systems for different numbers of bidders with a fixed domain size, and Fig. 6 shows the latency for different domain sizes for a fixed number of bidders. In both cases, we can see that Obsidian outperforms

MASCOT and SEAL by several orders of magnitude, as these two solutions use generic MPC and homomorphic encryption methods, without any specialization to the tasks at hand. Addax outperforms these generic systems, but still takes longer than Obsidian to perform these auctions, even though we operate under the stronger, malicious threat model. Moreover, Addax leaks the highest bid value as well. Aggregating over these measurements, Obsidian outperforms Addax by 15.4% on average on 20ms WAN RTT. For instance, consider a representative scenario with an RTT of 20ms, 50 bidders, and 1024- bit domain size, the auction computation for Obsidian takes only around 158ms to finish; 120ms comes from network latency. Moreover, Obsidian’s performance scales linearly and has a smaller slope compared to the other systems, because the number of rounds of communication is independent of the number of bidders and bid domains. The effect of network latency on the auction latency is discussed in Appendix A.7.

## 5.3 Throughput of the exchange

Next, we seek to understand the auction throughput of the ad exchange, benchmark both Obsidian (without credential verification) and Addax, which is the system with the closest performance. Since auction systems can easily process different auctions on different cores in a parallel manner, we measure the auction throughput and latency for a single core. We generate a stress-testing trace with different arrival rates, each with 100 bidders and a bid domain of 1024. The bid inputs are held in memory without the effect of network latency to measure the raw throughput of the ad exchange. Fig. 7 shows the median and 99-percentile latencies for Obsidian and Addax. For the latter, we use two setups, using the noninteractive and 2-round interactive (i.e., publisher interacts with the bidders) settings. Our finding is that the throughput of Obsidian outperforms Addax by 10x and 4x, respectively, for these two settings. This is a significant result, given that Addax targets a much weaker security model (i.e., covert).

![](images/8d86b049bd03496db04c6ad3ffe95f3443cd6ce475bb86bf60d5635e3a0bd28b.jpg)  
(a) Comm. cost vs. #bidders (domain: 1024); Obsidian outperforms other baselines.

![](images/1240d3a01806d8eb47816e7975c73918c4cff7a15da5437641f0a72cfd19c04f.jpg)

![](images/96912b87c567d03f7a39dbfb522efe32ef76e915601426db002a07cd9e6ea331.jpg)  
(c) Message generation time for the preauction bidder credential verification.  
Figure 8: WAN communication costs (a and b) and credential verification overhead (c).

## 6 Discussion

Practical deployment. The offline phase is inputindependent and can be scheduled like background tasks (e.g., browser/OS updates) during idle periods, amortized across many auctions without re-execution until the correlated randomness pool is exhausted. If the dealer is temporarily unavailable, the browser and exchange can fall back to a two-party protocol for correlated randomness generation, preserving liveness at higher cost.

Domain size & scalability. Obsidian fixes domain size d and bidder bound n at offline time. In practice, operators can pregenerate offline material for a small menu of (d,n) pairs and select the appropriate one per auction at negligible cost. For large d (e.g., fractional bids), the offline phase dominates but scales linearly, so operators can expand offline batches during low-traffic windows to trade storage for latency.

Bulletin board. The board U needs to support public appendonly availability and anonymous write access. For availability, certificate transparency-style logs [54] are already deployed at scale. For anonymity, write access can be proxied through any mix-net or onion-routing layer.

Broader applicability. Obsidian’s MPC protocol is not adspecific: the encoding scheme and FSS-based validation apply to any sealed-bid Vickrey auction where bids are discrete and bounded. The bidder anonymity extension can be omitted when identities are already authenticated—e.g., in enterprise procurement or cloud spot markets, where the auctioneer knows all participants but still wants bid confidentiality.

## 7 Related work

Secure auctions. Past work has considered first-price auctions, e.g., using garbled circuit [34], homomorphic encryption [64], MPC [38, 51], or specialized algorithms [53, 72] without revealing individual bids. Secure Vickrey auctions have been studied using homomorphic encryption [16], MPC [58, 71], and specialized algorithms [45], but they typically rely on non-collusion assumptions among auctioneers and only offer weaker guarantees. Auctioneer-free designs enable bidders to jointly compute the auction outcome [17, 25, 26, 27, 39, 52], but they are not suitable for the ad ecosystem. Obsidian introduces a practical two-party auction protocol that provides malicious security.

Ad exchanges. At the pre-auction stage, browser-based solutions can reduce cross-site tracking. Adnostic [67] maintains a local user profile for client-side ad selection. Google Topics [10] summarizes user interests into coarse-grained topic IDs. Microsoft PARAKEET [9] uses a trusted intermediary to anonymize the ad requests. AdVeil [65] and Ibex [71] employ private information retrieval to hide user interests. Brave Browser [6] uses on-device machine learning for local ad selection. In addition, Google Protected Audience API [11] (previously FLEDGE) enables privacy-preserving retargeting through trusted environments. Post-auction conversion measurements can also improve privacy by coarse-grained reporting, and differential privacy to conceal individual data and reduce re-identification risks [14, 19, 33]; using divisible e-cash for conversion billing [55] further improves unlinkability. Obsidian specifically focuses on the auction stage, and the closest work to us, Addax [72] operates under a weaker (covert) threat model.

## 8 Conclusion

Obsidian is a secure Vickrey auction protocol in the malicious threat model. Its core contribution is an MPC-friendly algorithm that hides both losing bids and bidder identities while computing the outcome. Obsidian is also highly efficient, outperforming baselines in similar or weaker threat models, making it practical for real-world use.

Acknowledgments. We thank the anonymous NSDI reviewers and our shepherd, Nandita Dukkipati, for their valuable feedback. This work is partially supported by a VMware Early Career Faculty Grant, a Cisco grant, and NSF grants CNS-1942219, CNS-2106751, CNS-2107147, CNS-2214272.

## References

[1] ads-privacy/proposals/dovekey. https://github.com /google/ads-privacy/tree/master/proposals/ dovekey.

[2] Behind a Secret Deal Between Google and Facebook. https://www.nytimes.com/2021/01/17/technol ogy/google-facebook-ad-deal-antitrust.html.

[3] GitHub - WICG/turtledove: TURTLEDOVE. https: //github.com/WICG/turtledove.

[4] IAB - Standards and Guidelines — iab.com. https: //www.iab.com/guidelines/openrtb/. [Accessed 24-02-2026].

[5] identity-gatekeeper/proposals/PARRROT.md. https://github.com/prebid/identity-gatek eeper/blob/master/proposals/PARRROT.md.

[6] An introduction to brave’s in-browser ads. https://br ave.com/blog/intro-to-brave-ads/.

[7] Latency Restrictions and Peering | Real-time Bidding | Google for Developers. https: //developers.google.com/authorized-buyer s/rtb/get-started/peer-guide.

[8] Microsoft SEAL: Fast and Easy-to-Use Homomorphic Encryption Library. https://www.microsoft.com/ en-us/research/project/microsoft-seal/.

[9] microsoft/parakeet. https://github.com/microso ft/PARAKEET.

[10] Overview of topics api | privacy sandbox. https://privacysandbox.google.com/privat e-advertising/topics.

[11] Protected audience api overview | privacy sandbox. https://privacysandbox.google.com/priv ate-advertising/protected-audience.

[12] Real-Time Ad Impression Bids Using DynamoDB | Amazon Web Services. https: //aws.amazon.com/blogs/aws/real-time-adimpression-bids-using-dynamodb/.

[13] The Google Ads Auction Exposed: Antitrust Trial Revelations - Part 1 - PPC Hero. https: //www.ppchero.com/the-google-ads-auction-e xposed-antitrust-trial-revelations-part-1/.

[14] Uieventattributionview | apple developer documentation. https://developer.apple.com/documentat ion/uikit/uieventattributionview.

[15] Unpacking Real Time Bidding through FTC’s case on Mobilewalla — ftc.gov. https: //www.ftc.gov/policy/advocacy-research/t ech-at-ftc/2024/12/unpacking-real-time -bidding-through-ftcs-case-mobilewalla. [Accessed 24-02-2026].

[16] Masayuki Abe and Koutarou Suzuki. M+1-st price auction using homomorphic encryption. In Proc. PKC, 2002.

[17] Samiran Bag, Feng Hao, Siamak F Shahandashti, and

Indranil Ghosh Ray. Seal: Sealed-bid auction without auctioneers. IEEE Transactions on Information Forensics and Security, 15:2042–2052, 2019.

[18] Daniel Benarroch, Matteo Campanelli, Dario Fiore, Kobi Gurkan, and Dimitris Kolonelos. Zero-knowledge proofs for set membership: Efficient, succinct, modular. Designs, Codes and Cryptography, 91(11):3457–3525, 2023.

[19] Andrea Bittau, Úlfar Erlingsson, Petros Maniatis, Ilya Mironov, Ananth Raghunathan, David Lie, Mitch Rudominer, Ushasree Kode, Julien Tinnes, and Bernhard Seefeld. Prochlo: Strong privacy for analytics in the crowd. In Proc. OSDI, pages 441–459, 2017.

[20] Keith Bonawitz, Vladimir Ivanov, Ben Kreuter, Antonio Marcedone, H. Brendan McMahan, Sarvar Patel, Daniel Ramage, Aaron Segal, and Karn Seth. Practical secure aggregation for privacy-preserving machine learning. In Proc. CCS, pages 1175–1191, 2017.

[21] Dan Boneh, Elette Boyle, Henry Corrigan-Gibbs, Niv Gilboa, and Yuval Ishai. Lightweight techniques for private heavy hitters. In Proc. SP, 2021.

[22] Elette Boyle, Niv Gilboa, Matan Hamilis, Yuval Ishai, and Ariel Nof. Preprocessing for life: Dishonestmajority MPC with a trusted or untrusted dealer. Cryptology ePrint Archive, Paper 2025/787, 2025.

[23] Elette Boyle, Niv Gilboa, and Yuval Ishai. Function secret sharing. In Proc. EUROCRYPT, pages 337–367. Springer, 2015.

[24] Elette Boyle, Niv Gilboa, and Yuval Ishai. Function secret sharing: Improvements and extensions. In Proc. CCS, pages 1292–1303, 2016.

[25] Felix Brandt. Cryptographic protocols for secure secondprice auctions. In International Workshop on Cooperative Information Agents. Springer, 2001.

[26] Felix Brandt. Secure and private auctions without auctioneers. Technical report, Citeseer, 2002.

[27] Felix Brandt. How to obtain full privacy in auctions. International Journal of Information Security, 5:201– 216, 2006.

[28] Clare Duffy Brian Fung. Google is an online advertising monopoly, judge rules | CNN Business — cnn.com. https://www.cnn.com/2025/04/17/tec h/google-adtech-trial-decision/index.html.

[29] Giuseppe Calderonio, Mir Masood Ali, and Jason Polakis. Fledging will continue until privacy improves: Empirical analysis of google’s Privacy-Preserving targeted advertising. In Proc. USENIX Security, 2024.

[30] Sébastien Canard, David Pointcheval, Olivier Sanders, and Jacques Traoré. Divisible e-cash made practical. Cryptology ePrint Archive, Paper 2014/785, 2014.

[31] Jung Hee Cheon, Andrey Kim, Miran Kim, and Yongsoo Song. Homomorphic encryption for arithmetic of approximate numbers. In Proc. ASIACRYPT, 2017.

[32] Jung Hee Cheon, Dongwoo Kim, Duhyeong Kim,

Hun Hee Lee, and Keewoo Lee. Numerical method for comparison on homomorphically encrypted numbers. In Proc. EUROCRYPT, pages 415–445. Springer, 2019.

[33] Henry Corrigan-Gibbs and Dan Boneh. Prio: Private, robust, and scalable computation of aggregate statistics. In Proc. NSDI, pages 259–282, 2017.

[34] MALKHI Dahlia. Fairplay-a secure two-party computation system. In Proc. USENIX Security, 2004.

[35] Ivan Damgård and Claudio Orlandi. Multiparty computation for dishonest majority: from passive to active security at low cost. In Proc. CRYPTO, 2010.

[36] Yevgeniy Dodis and Aleksandr Yampolskiy. A verifiable random function with short proofs and keys. PKC’05, page 416–431, Berlin, Heidelberg, 2005. Springer-Verlag.

[37] Matthew Edman and Bülent Yener. On anonymity in an electronic society: A survey of anonymous communication systems. ACM Comput. Surv., 42(1), December 2009.

[38] Matthew K Franklin and Michael K Reiter. The design and implementation of a secure auction service. IEEE Transactions on Software Engineering, 22(5):302–312, 1996.

[39] Chaya Ganesh, Shreyas Gupta, Bhavana Kanukurthi, and Girisha Shankar. Secure vickrey auctions with rational parties. In Proc. CCS, 2024.

[40] Jens Groth. On the size of pairing-based non-interactive arguments. In Proc. EUROCRYPT, 2016.

[41] Jens Groth and Amit Sahai. Efficient noninteractive proof systems for bilinear groups. SIAM Journal on Computing, 41(5):1193–1232, 2012.

[42] Internet Security Research Group. Divvi Up — divviup.org. https://divviup.org/.

[43] Keirsten Hansen. Digital Ad Revenue Surges 15 https://www.iab.com/news/digital-ad-reve nue-2024/.

[44] J. Horwitz and K. Hagey. Google’s Secret ‘Project Bernanke’ Revealed in Texas Antitrust Case. https://www.wsj.com/business/media/googl es-secret-project-bernanke-revealed-in-tex as-antitrust-case-11618097760.

[45] Ari Juels and Michael Szydlo. A two-server, sealed-bid auction protocol. In Proc. FC, pages 72–86, 2003.

[46] Seny Kamara, Payman Mohassel, and Mariana Raykova. Outsourcing multi-party computation. Cryptology ePrint Archive, 2011.

[47] Jonathan Katz, Vladimir Kolesnikov, and Xiao Wang. Improved non-interactive zero knowledge with applications to post-quantum signatures. In Proc. CCS, 2018.

[48] Marcel Keller. Mp-spdz: A versatile framework for multi-party computation. In Proc. CCS, 2020.

[49] Marcel Keller, Emmanuela Orsini, and Peter Scholl. Mascot: faster malicious arithmetic secure computation

with oblivious transfer. In Proc. CCS, 2016.

[50] Marcel Keller, Emmanuela Orsini, and Peter Scholl. MASCOT: Faster malicious arithmetic secure computation with oblivious transfer. Cryptology ePrint Archive, Paper 2016/505, 2016.

[51] Hiroaki Kikuchi, Michael Hakavy, and Doug Tygar. Multi-round anonymous auction protocols. IEICE Trans. Inf. Syst., 82(4):769–777, 1999.

[52] Lucy Klinger, Mengfan Lyu, and Lei Zhang. Secure and private vickrey auction protocols: A secure multiparty computation approach. arXiv:2304.14626, 2023.

[53] Kaoru Kurosawa and Wakaha Ogata. Bit-slice auction circuit. In Proc. ESORICS, 2002.

[54] Ben Laurie, Eran Messeri, and Rob Stradling. Certificate Transparency Version 2.0. RFC 9162, December 2021.

[55] Kevin Liao, Henry Corrigan-Gibbs, and Dan Boneh. Divisible e-cash for billing in private ad retargeting. PoPETS, 2024.

[56] Xin Liu, Shundong Li, Jian Liu, Xiubo Chen, and Gang Xu. Secure multiparty computation of a comparison problem. SpringerPlus, 5:1–17, 2016.

[57] Eleftheria Makri, Dragos Rotaru, Frederik Vercauteren, and Sameer Wagh. Rabbit: Efficient comparison for secure multi-party computation. In Proc.FC, 2021.

[58] Moni Naor, Benny Pinkas, and Reuban Sumner. Privacy preserving auctions and mechanism design. In Proc. EC, 1999.

[59] Zachary Newman, Sacha Servan-Schreiber, and Srinivas Devadas. Spectrum: High-bandwidth anonymous broadcast. In Proc. NSDI, 2022.

[60] Elizabeth Nielson. Dislike: Facbook’s anticompetitive monopoly on social media and why u.s. antitrust laws must adapt to the technological era. SMU Law Review Forum, 75:120–149, 01 2022.

[61] Goldreich Oded. Foundations of Cryptography: Volume 2, Basic Applications. Cambridge University Press, USA, 1st edition, 2009.

[62] Edo Roth, Daniel Noble, Brett Hemenway Falk, and Andreas Haeberlen. Honeycrisp: Large-scale differentially private aggregation without a trusted core. In Proc. SOSP, 2019.

[63] Amrita Roy Chowdhury, Chuan Guo, Somesh Jha, and Laurens van der Maaten. Eiffel: Ensuring integrity for federated learning. In Proc. CCS, 2022.

[64] Kazue Sako. An auction protocol which hides bids of losers. In Proc. PKC, 2000.

[65] Sacha Servan-Schreiber, Kyle Hogan, and Srinivas Devadas. Adveil: A private targeted advertising ecosystem. Cryptology ePrint Archive, 2021.

[66] Sacha Servan-Schreiber, Kyle Hogan, and Srinivas Devadas. AdVeil: A private targeted advertising ecosystem. Cryptology ePrint Archive, Paper 2021/1032, 2021.

[67] Vincent Toubiana, Arvind Narayanan, Dan Boneh, Helen Nissenbaum, and Solon Barocas. Adnostic: Privacy

preserving targeted advertising. In Proc. NDSS, 2010.

[68] Sameer Wagh. Pika: Secure computation using function secret sharing over rings. Proc. PETS, 2022.

[69] Shuai Yuan, Jun Wang, Bowei Chen, Peter Mason, and Sam Seljan. An empirical study of reserve price optimisation in real-time bidding. In Proc. KDD, 2014.

[70] Weinan Zhang, Shuai Yuan, Jun Wang, and Xuehua Shen. Real-time bidding benchmarking with ipinyou dataset. arXiv preprint arXiv:1407.7073, 2014.

[71] Ke Zhong, Yiping Ma, and Sebastian Angel. Ibex: Privacy-preserving ad conversion tracking and bidding. In Proc. CCS, 2022.

[72] Ke Zhong, Yiping Ma, Yifeng Mao, and Sebastian Angel. Addax: A fast, private, and accountable ad exchange infrastructure. In Proc. NSDI, 2023.

## A Appendix

## A.1 Obsidian Other Building Blocks

Authenticated Encryption provides confidentiality and integrity guarantees for messages exchanged between two parties. It consists of a tuple of three algorithms as follows:

$k \overset { \mathbb { S } } {  } \mathsf { A E . g e n } ( 1 ^ { \mathsf { \kappa } } )$ The key generation algorithm outputs a private key k where κ is the security parameter.

$\bar { \boldsymbol { x } } \mathbin { \{ \stackrel { \mathbb { S } } { - } \mathsf { A E } . \mathsf { e n c } ( \boldsymbol { k } , \boldsymbol { x } ) } $ . Encryption takes as input a key k and a message x, and outputs a ciphertext x.

• x ← AE.dec(k, x). Decryption takes as input a ciphertext and a key and outputs either the original plaintext or a special error symbol ⊥ on failure.

Dodis-Yampolskiy Pseudorandom Function. A pseudorandom function (PRF) is a deterministic function from a random seed and an input, such that the output is computationally indistinguishable from truly random one. The Dodis-Yampolskiy PRF [36] is defined by $y = \mathcal { F } ( \mathbf { s } \mathbf { k } , x ) = g ^ { \frac { 1 } { x + \mathrm { s } \mathbf { k } } }$ where g is the generator of a bilinear group $\mathcal { G }$ of prime order. This is a verifiable PRF which means that $e ( g ^ { x } \cdot { \mathsf { p k } } , y ) =$ $e ( g , g )$ where $\mathrm { p k } = g ^ { \mathrm { s k } }$

Non-interactive Zero-Knowledge Argument of Knowledge. We use non-interactive zero knowledge argument ZK and argument of knowledge ZKPoK for a relation R. For our purposes, we require the following properties from ZK and ZKPoK: Perfect completeness; Computational Soundness; Computational Zero-Knowledge.

## A.2 Proof of Lemma 1

Proof. By contradiction. Suppose that the algorithm identifies index $j ^ { * }$ as the smallest index satisfying $c _ { j ^ { * } } = T$ (with $T \leq B - 1 )$ , but $j ^ { * }$ is not the correct second-highest bid according to the auction semantics. By the definition of encoding, $c _ { j }$ counts the number of bidders whose bids are at least j. Therefore, a correct second-highest bid should satisfy $c _ { j ^ { * } } = T$ , meaning that exactly T bidders bid at least $j ^ { * }$ . The second-highest bid is defined as the largest value with at least T bidders bidding at least that value but not all B bidders. We consider the following exhaustive cases:

Case 1. There exists some $j ^ { \prime } < j ^ { \ast } \ \mathrm { s . t . } \ c _ { j ^ { \prime } } = T$ . Then, by construction, the algorithm would have selected $j ^ { \prime }$ before $j ^ { * } -$ contradicting the assumption that $j ^ { * }$ was chosen.

Case 2. There exists some $j ^ { \prime } > j ^ { * } \mathrm { ~ s . t . ~ } c _ { j ^ { \prime } } = T$ . However, since the encoding function is monotonic decreasing in $j ,$ we have $c _ { j ^ { \prime } } \leq c _ { j ^ { \ast } }$ . But by assumption, $c _ { j ^ { * } } = T , \mathrm { s o } c _ { j ^ { \prime } } \leq T$ . Since $j ^ { * }$ is defined as the smallest index satisfying this threshold, j<sup>′</sup> cannot be smaller than j<sup>∗</sup>—contradicting our assumption that $j ^ { \prime }$ is the correct second-highest bid.

Case 3. For all $j , c _ { j } < T$ . Then by definition, the algorithm would have already reduced the threshold to a lower value (e.g. T − 1, T − 2, etc.), contradicting the assumption that j<sup>∗</sup> with threshold T was chosen.

In all cases, we arrive at a contradiction. Therefore, the index $j ^ { * }$ identified by the algorithm correctly corresponds to the second-highest bid according to the monotonic encoding and the auction semantics. □

## A.3 Ring Signature Construction

Definition 1 (Unforgeability). Ring signature scheme (Gen,Sign,Vrfy) is unforgeable if, for any ppt adversary A and any polynomial ℓ, the probability that A succeeds in the following experiment is negligible in κ:

1. Keys $\{ ( p k _ { i } , s k _ { i } ) \} _ { \ell } ^ { i = 1 }$ are generated by Gen(1<sup>κ</sup>). The public keys $S \stackrel { d e f } { = } \{ p k _ { i } \} _ { \ell } ^ { i = 1 }$ are given to A.

2. A may query an oracle $S i g n ^ { \prime } ( \cdot , \cdot , \cdot )$ , where $S i g n ^ { \prime } ( R , i , M )$ (with $p k _ { i } \in R )$ outputs $S i g n ( R , s k _ { i } , M )$ . (Note that we do not require $R \subseteq S . \jmath$ 0

3. A may also query a corruption oracle Corrupt that on input i returns sk . IfA queries Corrupt(i) then we say that $p k _ { i }$ is corrupted. We let C be the set of corrupted public keys at the end ofthe experiment.

4. A outputs M<sup>∗</sup>,R<sup>∗</sup>, σ<sup>∗</sup>. It succeeds if (1) $V r f y ( R ^ { * } , M ^ { * } , \sigma ^ { * } ) = 1 ; ( 2 ) R ^ { * } \subseteq S \setminus C ;$ and (3) A never queried $S i g n ^ { \prime } ( R ^ { * } , \star , M ^ { * } )$

Definition 2 (Anonymity). Ring signature scheme (Gen,Sign,Vrfy) is anonymous if, for any ppt adversary A and any polynomial ℓ, the probability that A succeeds in the following experiment is at most $1 / 2 + n e g l ( \kappa )$

1. Keys $\{ ( p k _ { i } , s k _ { i } ) \} _ { \ell } ^ { i = 1 }$ are generated by Gen(1<sup>κ</sup>) and all keys (both public and private) are given to A.

2. A outputs a message M, a ring R, and $i _ { 0 } , i _ { 1 } \in [ \ell ] .$ A uniform $b \in \{ 0 , 1 \}$ is chosen, and A is given $S i g n ( R ^ { \prime } , s k _ { i _ { b } } , M )$ , where $R ^ { \prime } = R \cup \{ p k _ { i _ { 0 } } , p k _ { i _ { 1 } } \}$

3. A outputs a bit b<sup>′</sup>, and succeeds $i f b ^ { \prime } = b .$

Online Phase: Browser commits to the set of bidders $\mathcal { V } = \mathfrak { p k } _ { 1 } , \cdots , \mathfrak { p k } _ { n } ,$ it has chosen as $\{ \mathsf { H } ( \mathsf { p k } _ { i } | | \mathsf { p } _ { i } ) \}$ where $\rho _ { i }$ is a random bit   
string of sufficient length as required by the security parameter $\lambda .$ The exchange announces the auction $\mathrm { I D } \Psi .$   
Each bidder $\mathcal { V } _ { i } \mathrm { : }$   
• Decides on bid $b _ { i } \in \{ 1 , \ldots , d \}$   
• Generates ephemeral key pair $( \mathrm { p k } ^ { \prime } , \mathrm { s k } ^ { \prime } ) \gets$ KeyGen(pp) and computes PRF evaluation: $\gamma = \mathcal { F } ( \mathrm { s k } _ { i } , \mathrm { H } ( \mathrm { p k } ^ { \prime } ) )$   
• Issues commitment: $\mathrm { c o m } _ { \mathrm { p k } _ { i } } = \mathrm { p k } _ { i } \cdot P + r \cdot Q$ and generates per-auction token: $\bar { \mathbf { \tau } } = \mathrm { H } ( \mathrm { s k } _ { i } \| \boldsymbol { \Psi } )$   
• Encrypts opening of the commitment for browser: $\overline { s }  \mathrm { A E }$ .enc $( \mathrm { s k } _ { \mathcal { B } , i } , \mathrm { O p e n ( c o m _ { p k } } _ { i } ) )$   
• Constructs zero-knowledge proofs: $\pi _ { 1 } = Z { \mathsf { K } } \{ { \mathsf { O p e n } } ( { \mathsf { c o m } } _ { \mathrm { p k } _ { i } } ) \in R \}$ $\pi _ { 2 } = \mathsf { Z K P o K } \{ \mathrm { s k } _ { i } | \gamma = \mathcal { F } ( \mathrm { s k } _ { i } , \mathrm { H ( p k ' ) } ) , \mathrm { O p e n } ( \mathrm { c o m } _ { \mathrm { p k } _ { i } } ) :$ =   
$g ^ { \mathrm { s k } _ { i } } \big \}$ $\pi _ { 3 } = Z { \sf K P o K } \{ \mathrm { s k } _ { i } | \tau = { \sf H } ( \mathrm { s k } _ { i } \| \Psi )$ $\mathrm { O p e n } ( \mathrm { c o m } _ { \mathrm { p k } _ { i } } ) = g ^ { \mathrm { s k } _ { i } } \big \}$   
• Publishes $( l _ { i } , { \mathrm { c o m } } _ { \mathrm { p k } _ { i } } , { \mathrm { p k } } ^ { \prime } , \gamma , \tau , \overline { { s } } , \pi _ { 1 } , \pi _ { 2 } , \pi _ { 3 } )$ on $\mathcal { U }$   
The Browser $\mathcal { B } \mathrm { : }$   
• Decrypts s using sk ${ \mathcal { B } } , i$ to recover bidder identity, and verifies commitment opening and checks the validity of ZKPs   
• If valid, publishes acknowledgment and encrypted share AE.enc $( \mathbf { s k } _ { \mathcal { B } , i } , [ r _ { i } ] _ { \mathcal { B } } | | \mathbf { v } _ { \mathcal { B } , i } )$ on U   
The Exchange $\mathcal { E } \dot { \cdot }$   
• Verifies all $\mathrm { Z K P s } \ \pi _ { 1 } , \pi _ { 2 } , \pi _ { 3 }$ for anonymous credential validation   
• Checks token $\bar { \mathbf { \tau } } = \mathrm { H } ( \mathrm { s k } _ { i } \| \boldsymbol { \Psi } )$ for rate-limiting (no duplicates per auction $\Psi )$   
• Generates ephemeral key pair $( \mathrm { s k } ^ { \prime \prime } , \mathrm { p k } ^ { \prime \prime } )$ and establishes a session key with bidder using $\mathrm { p k } ^ { \prime }$   
• Publishes encryption of $[ r _ { i } ] _ { \mathcal { E } } | | \mathbf { v } _ { \mathcal { E } , i } )$ under common secret key $\mathbf { s k } _ { \mathcal { E } , i }$ (session key along with signed $\mathrm { p k } ^ { \prime \prime } )$   
Again each bidder $\mathcal { V } _ { i } \mathrm { : }$   
• Decrypts the ciphertexts to obtain $r _ { i } , \mathbf { v } _ { \mathcal { B } , i } , \mathbf { v } _ { \mathcal { E } , i }$ and check consistency with the dealer’s commitment $\mathsf { H } ( r _ { i } | | \mathsf { v } _ { \mathcal { B } , i } | | \mathsf { v } _ { \mathcal { E } , i } )$ , aborts   
if check fails   
• Computes masked bid $a _ { i } = b _ { i } - r _ { i }$ and publishes the encryption of $a _ { i }$ under $\mathbf { s k } _ { \mathcal { B } , i }$ and $\mathrm { s k } _ { E x , i }$ (session key)   
Browser B and Exchange $\mathcal { E } .$   
• Map bid shares to corresponding $D P F$ expansions: For each bidder $i ,$ decrypt to get $a _ { i }$ and shift previously generated DPF   
expansions to get $\langle f _ { b _ { i } , 1 } \rangle : \langle \hat { y } _ { i } [ j ] \rangle = \langle y _ { i } [ ( j + a _ { i } )$ mod $d ] \rangle$   
• Convert to shares of the bid encoding $\langle \widetilde { y } _ { i } \rangle = \langle \dot { \mathrm { E } } ( b _ { i } ) \rangle \colon \langle \dot { \widetilde { y } } _ { i } [ 1 ] \rangle = \langle \hat { y } _ { i } [ 1 ] \rangle \ , \ \langle \widetilde { y } _ { i } [ j ] \rangle = \langle \hat { y } _ { i } [ j - 1 ] \rangle + \langle \hat { y } _ { i } [ j ] \rangle , j \in [ 2 , d ]$   
• Compute the second-highest bid: Compute share of column-wise sums: $\begin{array} { r } { \left. c _ { j } \right. = \sum _ { k = 1 } ^ { n } \left. \tilde { y } _ { k } [ j ] \right. } \end{array}$ for $j = 1 , \ldots , d$   
• Convert each $\langle c _ { j } \rangle$ to the corresponding DPF expansion using :   
– Re-randomize shares and reveal offset: $\langle t _ { j } \rangle = \langle r _ { j } ^ { \prime } \rangle - \langle c _ { j } \rangle$ , and shift vectors: $\langle \tilde { y } _ { j } ^ { \prime } [ l ] \rangle = \langle y _ { j } ^ { \prime } [ ( l + t _ { j } )$ mod $\left( n + 1 \right) ] \rangle$   
• Detect ties: convert $\begin{array} { r } { \langle s \rangle = \sum _ { j = 1 } ^ { d } \tilde { y } _ { j } ^ { \prime } [ n - 1 ] } \end{array}$ to DPF expansion $\langle h \rangle$   
– Re-randomize shares, reveal offset: $\left. t _ { k } \right. = \left. r _ { k } ^ { \prime \prime } \right. - \left. s \right.$ , shift $\langle \tilde { y } _ { k } ^ { \prime \prime } [ l ] \rangle = \langle y _ { k } ^ { \prime \prime } [ ( l + t _ { k } )$ mod $\left( n + 1 \right) ] \rangle$ , evaluate $h [ 1 ]$   
• If no tie $( h [ 1 ] = 0 ) \colon$ compute $\tilde { y } _ { j } ^ { \prime } [ n - 1 ] + \tilde { y } _ { j } ^ { \prime } [ n ]$ and find $j ^ { * } =$ min $\{ j : \tilde { y } _ { j } ^ { \prime } [ n - 1 ] + \tilde { y } _ { j } ^ { \prime } [ n ] \geq 1 \}$   
• If tie detected $( h [ 1 ] = 1 ) $ : repeat with threshold $n - 2 , n - 3 , \ldots$ . using binary search   
Identify auction winner:   
• For each row $k ,$ re-randomize shares and revea $\langle \tilde { y } _ { k } [ j ^ { * } ] \rangle$   
• Handle ties by random selection among all k with $\tilde { y } _ { k } [ j ^ { * } ] = 0$  
Figure 9: Online protocol description: additional steps required for anonymizing the bidders are colored in red.

Parameters: Number of bidders $n ,$ bid domain $\{ 1 , \ldots , d \}$ , finite field F.   
Output: Auction winner $k ^ { * }$ and second-highest bid $j ^ { * } .$   
Parties: Bidders $\{ \mathcal { V } _ { 1 } , \ldots , \mathcal { V } _ { n } \}$ , Browser B, Ad Exchange E, Dealer D (preprocessing only).   
Setup Phase:   
• All parties authenticate via PKI and key agreement: sk $_ { \cdot \mathcal { B } , i }$ and $\mathbf { s k } _ { \mathcal { E } , i }$ for each bidder $\mathcal { V } _ { i } \in \mathcal { V } ^ { * }$   
• Public parameters: $\mathrm { p p } \ll \mathrm { K A . p a r a m } ( \lambda )$ , field F and setup anonymous bulletin board U accessible to all parties   
Offline Phase:   
Dealer D:   
• Samples a global MAC key $\alpha \in \mathbb { F }$ as two calls to $\mathcal { F } _ { \sf R a n d }$ one with the browser and the other with the exchange   
• For each bidder $i \in [ n ]$ , samples random masks $r _ { i } \in [ d ]$ with two calls to $\mathcal { F } _ { \sf R a n d }$ as before   
• Generates FSS key pairs for $f _ { r _ { i } , 1 }$ and their MACs: $( \mathsf { K } _ { r _ { i } } ^ { \mathcal { B } } , \mathsf { K } _ { r _ { i } } ^ { \mathcal { Z } } ) \gets$ FSS. $\begin{array} { r } { \mathrm { g e n } ( \mathbb { 1 } ^ { \lambda } , r _ { i } , \mathbb { 1 } ) , ( \mathsf { K } _ { \alpha , i } ^ { \mathcal { B } } , \mathsf { K } _ { \alpha , i } ^ { \mathcal { L } } ) \xleftarrow { \mathbb { S } } } \end{array}$ FSS $\mathbf { \pi } _ { \cdot } \mathrm { g e n } ( 1 ^ { \lambda } , r _ { i } , \alpha )$   
• Generates another set of keys $( \mathsf { K } _ { r _ { i } ^ { \prime } } ^ { \mathcal { B } } , \mathsf { K } _ { r _ { i } ^ { \prime } } ^ { \mathcal { Z } } ) \gets$ FSS.gen $\ L _ { 1 } ( 1 ^ { \lambda } , r _ { j } ^ { \prime } , 1 ) , ( \mathsf { K } _ { \alpha , j } ^ { \mathcal { B } } , \mathsf { K } _ { \alpha , j } ^ { \mathcal { Z } } ) \xleftarrow { \xi }$ FSS. $\mathbf { \cdot g e n } ( 1 ^ { \lambda } , r _ { j } ^ { \prime } , \alpha )$ over domain $[ n + 1 ]$ for   
column sum processing, $r _ { j } ^ { \prime } \mathrm { s }$ are randomly chosen as before   
• Generates another set of keys $( \mathsf { K } _ { r _ { k } ^ { \prime \prime } } ^ { \mathcal { B } } , \mathsf { K } _ { r _ { k } ^ { \prime \prime } } ^ { \mathcal { Z } } ) \gets $ FSS. $\mathrm { g e n } ( \mathbb { 1 } ^ { \lambda } , r _ { k } ^ { \prime \prime } , 1 ) , ( \mathsf { K } _ { \alpha , k } ^ { \mathcal { B } } , \mathsf { K } _ { \alpha , k } ^ { \mathcal { E } } ) \overset { \xi } { \longleftarrow }$ FSS.gen $( 1 ^ { \lambda } , r _ { k } ^ { \prime \prime } , \mathsf { \alpha } )$ over domain [n] for tie   
detection, $r _ { k } ^ { \prime \prime } \mathrm { s }$ are randomly chosen as before   
• Distributes keys and secret shares $\{ [ r _ { i } ] _ { \mathcal { B } } , [ r _ { j } ^ { \prime } ] _ { \mathcal { B } } , [ r _ { k } ^ { \prime \prime } ] _ { \mathcal { B } } , [ \mathbf { \boldsymbol { \alpha } } ] _ { \mathcal { B } } \}$ to B and $\{ [ r _ { i } ] _ { \mathcal { E } } , [ r _ { j } ^ { \prime } ] _ { \mathcal { E } } , [ r _ { k } ^ { \prime \prime } ] _ { \mathcal { E } } , [ \mathbf { \vec { \alpha } } ] _ { \mathcal { E } } \}$ to E and publishes co ${ \mathfrak { a } } _ { r _ { i } } =$   
$\mathsf { H } ( r _ { i } | | \mathsf { v } _ { \mathcal { B } , i } | | \mathsf { v } _ { \mathcal { E } , i } )$ on the bulletin board   
Browser B and Exchange $\mathcal { E } \dot { \cdot }$   
• Expands DPF shares for all keys: $y _ { i } ^ { ( \sigma ) } = \{ \mathrm { F S S . e v a l A l l } ( \mathsf { K } _ { r _ { i } } ^ { ( \sigma ) } ) \} , m y _ { i } ^ { ( \sigma ) } = \{ \mathrm { F S S . e v a l A l l } ( \mathsf { K } _ { \alpha , i } ^ { ( \sigma ) } ) \}$ , for ${ \mathfrak { O } } \in \{ { \mathcal { B } } , { \mathcal { E } } \}$   
$\begin{array} { r l r } { \bullet \ \mathbf { y } _ { j } ^ { \prime ( \mathfrak { G } ) } } & { = } & { \{ \mathrm { F S S . e v a l A l l } ( \mathsf { K } _ { r _ { i } ^ { \prime } } ^ { ( \mathfrak { G } ) } ) \} , m \mathsf { y } _ { j } ^ { \prime } \mathfrak { G } ^ { \dag \mathfrak { O } } \quad = \quad \{ \mathrm { F S S . e v a l A l l } ( \mathsf { K } _ { \alpha , j } ^ { ( \mathfrak { O } ) } ) \} } \end{array}$ and $\begin{array} { r l r } { y _ { k } ^ { \prime \prime ( \sigma ) } } & { = } & { \{ \mathrm { F S S . e v a l A l l } ( \mathsf { K } _ { r _ { k } ^ { \prime \prime } } ^ { ( \sigma ) } ) \} , m \mathsf { y } _ { k } ^ { \prime \prime ( \sigma ) } } \end{array} =$   
{FSS.eval $\mathsf { A l l } ( \mathsf { K } _ { \alpha , k } ^ { ( \sigma ) } ) \}$ , for ${ \mathfrak { O } } \in \{ { \mathcal { B } } , { \mathcal { E } } \}$   
• Execute malicious sketching protocol to verify:   
$- ~ \mathsf { K } _ { r _ { i } } ^ { ( \sigma ) } , \mathsf { K } _ { \alpha , i } ^ { ( \sigma ) }$ f h f ll f d $[ r _ { i } ] _ { \sigma }$ form shares of the DPF indices & MAC correctness: $m y _ { i } = \mathbf { \alpha } \cdot y _ { i }$  
Figure 10: Obsidian: Protocol Description (Setup + Offline)

RS.GenParam(1<sup>κ</sup>)   
• Generate the parameters of the PRF $\mathcal { F } _ { \mathrm { ~ \scriptsize ~ p p _ { \mathcal { F } } ~ } } $   
PRF.param(1<sup>κ</sup>)   
• Generate the parameters for the keys $( \mathcal { G } , g ) \stackrel { \mathbb { S } } {  }$   
KA.param(1<sup>κ</sup>)   
• Generate the parameters of the ZKP system $\mathrm { p } \mathrm { p } _ { \pi } \llangle ^ { \mathbb { S } }$   
ZKP.setup(1<sup>κ</sup>)   
Output $p p = ( \mathtt { p p } _ { \mathcal { F } } , \mathcal { G } , g , \mathtt { p p } _ { \pi } )$   
RS.KeyGen(pp)   
• Parse $\mathsf { p p } = ( \mathsf { p p } _ { \mathcal { F } } , \mathcal { G } , g , \mathsf { p p } _ { \pi } )$   
• Generate a pair of keys $( \mathbf { s k } , \mathbf { p k } ) \xleftarrow { \mathbb { S } }$ KA.gen(1<sup>κ</sup>)   
Output. (sk, pk)   
RS.Sign(m,R,sk, pp)   
• Parse $\mathsf { p p } = ( \mathsf { p p } _ { \mathcal { F } } , \mathcal { G } , g , \mathsf { p p } _ { \pi } )$   
• Parse $R = \{ { \sf p k } _ { 1 } , \cdots , { \sf p k } _ { n } \}$   
• If $g ^ { \mathrm { s k } }$ ̸∈ R, then return ⊥   
• Generate a commitment com<sub>pk</sub> where $\mathrm { p k } = g ^ { \mathrm { s k } }$   
• Compute y = F (sk, m)   
• Generate the following ZKPs   
π1 = ZK $\mathrm { \{ O p e n ( c o m _ { p k } ) } $ ∈   
R}, π<sub>2</sub> = $Z | \mathcal { K } \mathsf { P o K } \{ \mathsf { s k } | \gamma$ =   
F (sk, m), KA.valid $( \mathrm { O p e n } ( \mathrm { c o m } _ { \mathrm { p k } } ) , \mathrm { s k } ) = 1 \}$   
Output. $m , \sigma = \left( y , \pi _ { 1 } , \pi _ { 2 } \right)$   
RS.Verify(m,σ,R)   
• Parse ${ \mathfrak { O } } = ( y , \pi _ { 1 } , \pi _ { 2 } )$   
• If $\pi _ { 1 }$ and $\pi _ { 2 }$ are valid set b = 1, else b = 0   
Output. b  
Figure 11: New Ring Signature Scheme

## Theorem 2. The construction in Fig. 11 is a ring signature.

Proof. The unforgeability of the scheme follows from the pseudo randomness of the PRF and the zero-knowledge property of the ZKPoK $\pi _ { 2 }$ . In particular, an adversary who forges a signature for some ring R of uncorrupted keys, we can use the knowledge extractor of the ZKPoK to extract sk such that KA.Public(sk) ∈ R for some uncorrupted party i. That ${ \mathrm { i s } } ,$ the adversary is able to find a private key for some uncorrupted party, which happens with negligible probability. The anonymity of the scheme follows similarly. □

## A.4 Sketching Scheme

To ensure malicious security against the ill-formed FSS keys, we employ a sketching scheme to verify the correctness of these keys. Over a DPF lookup of size $d = 2 ^ { k }$ , the browser and the exchange evaluate vectors y and $m _ { y } ,$ of length d. The scheme has two primary objectives: verification should always succeed for well-formed keys, and malformed vectors y or my should be accepted with only negligible probability. The input shares are constructed over a finite field $F = 2 ^ { m }$ for some m. We employ the following linear sketch matrix $L \in \mathbb { Z } _ { F } ^ { 4 \times d } \colon$

$$
L = \left( \begin{array} { l l l l } { a _ { 1 , 1 } } & { a _ { 1 , 2 } } & { \cdot \cdot \cdot } & { a _ { 1 , d } } \\ { a _ { 2 , 1 } } & { a _ { 2 , 2 } } & { \cdot \cdot \cdot } & { a _ { 2 , d } } \\ { a _ { 3 , 1 } } & { a _ { 3 , 2 } } & { \cdot \cdot \cdot } & { a _ { 3 , d } } \\ { a _ { 4 , 1 } } & { a _ { 4 , 2 } } & { \cdot \cdot \cdot } & { a _ { 4 , d } } \end{array} \right)
$$

For each $i \in [ d ]$ , the entries $a _ { 1 , i } , a _ { 2 , i }$ are sampled uniformly from $\mathbb { Z } _ { 2 ^ { s } }$ (in implementation, B and E share PRG seeds to generate these values), $a _ { 3 , i } = a _ { 1 , i } \cdot a _ { 2 , i }$ (mod $F )$ , and $a _ { 4 , i } =$ $i - 1$ . The intuition behind this construction is clarified in Eq. 4. This matrix requires generation only once and can be reused throughout the protocol unless a party aborts. Let $L _ { 1 } , L _ { 2 } , L _ { 3 } , L _ { 4 }$ represent the rows of L.

Verification. Define $z _ { j } = \langle L _ { j } , y \rangle \in F$ for $j = 1 , 2 , 3 , 4 .$ Furthermore, let $z ^ { * } = \langle L _ { 1 } , m _ { y } \rangle \in F$ . Note that each party only holds a share of these values, $\mathrm { i . e . , y }$ (and thus each $z _ { j } )$ is secret shared over F between B and E. The parties then evaluate the following expression (within MPC) and check if the value (as an element of F) is equal to 0:

$$
( z _ { 1 } z _ { 2 } - z _ { 3 } ) + ( z _ { 4 } - r ) \stackrel { ? } { = } 0\tag{2}
$$

$$
( \alpha z _ { 1 } - z ^ { * } ) \overset { ? } { = } 0\tag{3}
$$

The browser and exchange run this verification over MPC and use this verification to check correct/incorrect keys.

Completeness. The completeness of this sketching scheme is pretty intuitive. For honestly generated correlated random ness, $( z _ { 4 } - r )$ by the construction of the DPF scheme equals zero (the DPF outputs 1 at r). At the same time, since y is of hamming weight one, the first term is zero:

$$
z _ { 1 } z _ { 2 } - z _ { 3 } = \sum _ { i } a _ { 1 , i } a _ { 2 , i } ( y _ { i } ^ { 2 } - y _ { i } ) + \sum _ { i \ne j } a _ { 1 , i } a _ { 2 , j } ( y _ { i } y _ { j } ) = 0\tag{4}
$$

, where the first term is zero because each $y _ { i } \in \{ 0 , 1 \}$ and the second term is zero because if at most one of $y _ { i } , y _ { j }$ is nonzero for any pair of distinct $i , j .$ . Thus, each term equals zero for Eq. 2. Moreover, the verification Eq. 3 is valid by honest construction.

Correctness. The correctness of the protocol is easy to follow from the correctness of the DPF:

$$
u [ i ] = y [ i + x ] \neq 0 { \mathrm { i f f } } i + x = r
$$

## A.5 Security Analysis

in Fig. 12. The input $I _ { 1 }$ corresponds to the initial set of bidders identified by the browser ${ \mathcal { B } } .$ However, participation is not restricted—any entity can choose to join via the anonymous bulletin board, which is captured by $I _ { 2 }$ . The input $I _ { 3 }$ represents the subset of bidders that the browser ultimately approves. Note that B is permitted to exclude some bidders from $I _ { 1 }$ as well.<sup>11</sup> Finally, $I _ { 4 }$ represents the set of approved bidders who actually submit bids and are included in the auction. This allows the bidders flexibility to drop out before the auction. We use the simulation paradigm [61] to prove Obsidian’s security guarantees (Appendix A.6):

Ideal Functionality   
Initialization. All bidders are associated with a   
unique, logical ID.   
Functionality   
• Receives a set of IDs $I _ { 1 }$ from the browser   
• Receives a set of IDs $I _ { 2 }$ of all bidders who want   
to participate in the auction   
• Outputs |I<sub>2</sub>|   
• Send $I _ { 2 }$ to the browser   
• Receive a set of IDs $I _ { 3 }$ s.t. $I _ { 3 } \subseteq \{ I _ { 2 } \cap I _ { 1 } \}$   
• Outputs $\left| I _ { 3 } \right|$   
• Receives bids from bidders in $I _ { 4 } \subseteq I _ { 3 }$   
• Outputs $\left| I _ { 4 } \right|$   
• Send $I _ { 4 }$ to the browser   
• Runs the Vickrey auction algorithm on the bids   
• Sends the value of the second-highest bid and   
the ID of the bidder with the highest bid to the   
browser   
• Sends the value of the second-highest bid to the   
exchange.  
Figure 12: Ideal Functionality: F<sub>Obsidian</sub>

## A.6 Proof of Theorem 3

Theorem 3. Assume the ZKPs are Perfect Special Honest-Verifier Zero-Knowledge, i.e., they can befaked by a simulator, H is a random oracle, F is a PRF, and AE is a semantically secure encryption. Then Obsidian achieves the idealfunctionality given by Figure 12 against a static adversary corrupting one out of the browser, exchange, and the dealer, and any number ofbidders.

Proof. Honest Browser and Exchange. We first consider the case with only malicious users. First, the simulator creates a simulated browser and exchange to interact with the adversarial bidders, and then extracts the sk from the ZKPoK. For each bidder $\mathcal { V } _ { i }$ with a valid submission, the simulated browser computes $\mathbf { s k } _ { \mathcal { B } , i }$ and encrypts a random value $( r _ { 1 } ^ { \prime } , \tau _ { 1 } ^ { \prime } )$ and sends it to the bidder. For each bidder with a valid submission, the simulated exchange will sample an ephemeral key pair $( \mathrm { p k } ^ { \prime \prime } , \mathrm { s k } ^ { \prime \prime } )$ , and encrypt a random value $( r _ { 2 } ^ { \prime } , \tau _ { 2 } ^ { \prime } )$ with the new secret key and sends it to the bidder. Let h be the hash the dealer submitted. The simulator reprograms the random oracle such that $\mathsf { H } ( r _ { 1 } ^ { \prime } + r _ { 2 } ^ { \prime } | | \tau _ { 1 } ^ { \prime } | | \tau _ { 2 } ^ { \prime } ) = h$

Hybrids. Let $\mathcal { H } _ { 0 }$ be the view of the adversary and output of the protocol in the real world. Let $\mathcal { H } _ { 1 }$ be the output with the zero knowledge proof extractions performed. This is indistinguish able by the security of the zero-knowledge proof system. Let $\mathcal { H } _ { 2 }$ be $\mathcal { H } _ { 1 }$ but with the simulated browser instead of the real one and the real exchange altered to think the public key $\mathrm { p k } _ { \mathcal { B } }$ key generated by the simulated browser is the public key of the real browser. We now show $\mathcal { H } _ { 1 }$ is indistinguishable from $\mathcal { H } _ { 2 }$ . Note that the set of bidders receiving a reply is exactly the same in both cases as the simulated browser verifies proofs the same way and is told by the ideal functionality who the real browser would drop. Next, let $\mathcal { H } _ { 3 }$ be the view in the ideal world. $\mathcal { H } _ { 3 }$ is with high probability equal to $\mathcal { H } _ { 2 }$ because of the security of the secret-shares and the associated MAC checks, and FSS.

Malicious Browser. Offline Phase. We construct a simulator Sim as follows. Sim invokes $\mathcal { F } _ { \sf R a n d }$ to get random values for $[ \alpha ] _ { 0 } , [ \alpha ] _ { 1 } , [ r ] _ { 0 } , [ r ] _ { 1 }$ <sub>1</sub>. Sim generates the DPF keys honestly and sends a share of [αr] and $\mathsf { K } _ { r } ^ { \mathcal { B } } , \mathsf { K } _ { \alpha } ^ { \mathcal { B } }$ to A. Sim also runs $\Pi _ { \mathrm { O b s i d i a n } }$ internally to simulate the exchange and the dealer. With the internal run, Sim proceeds to complete the malicious sketch with A. If the check fails, Sim sends abort to the ideal functionality F<sub>Obsidian</sub>.

Online Phase. The simulator has access to the random oracle and hence, knows the set of bidders the browser has selected for the current auction. It forwards this to the ideal functionality. We assume all honest bidders chosen for a particular auction will always participate. From the calls to the random oracle, it identifies the set of honest and legitimate bidders who have been selected for the auction $\{ \mathsf { p k } _ { 1 } , \cdots , \mathsf { p k } _ { c } \} , c \leq n .$ For each honest bidder, it simulates ${ \overline { { s } } } = m \oplus k ,$ , creates a commitment for pk using the mask m, and sends the commitment, s and a randomly chosen ν to the browser. The simulator can then reprogram the random oracle such that $\mathsf { H } ( \mathrm { s k } _ { \mathcal { B } , i } | | \mathsf { v } ) = k$ The simulator also sends a random value as the masked bid to the browser. During reveal, the simulator can create the consistent values from the output of the functionality.

Hybrids. Let $\mathcal { H } _ { 0 }$ be the adversary’s view in the real world.

Let $\mathcal { H } _ { 1 }$ be the output after reprogramming the random oracle. This is indistinguishable since the oracle is random. Let $\mathcal { H } _ { 2 }$ be $\mathcal { H } _ { 1 }$ but with the simulated exchange instead of the real one. $\mathcal { H } _ { 1 }$ is indistinguishable from $\mathcal { H } _ { 2 }$ because of the security of the encryption scheme and zero-knowledge proofs. Let $\mathcal { H } _ { 3 }$ be the view in the ideal world. $\mathcal { H } _ { 3 }$ is with high probability equal to $\mathcal { H } _ { 2 }$ because of the security of the secret-shares and the associated MAC checks, and FSS.

Malicious Exchange. The simulator behaves the same way as that in the offline phase.

Online Phase. The simulator gets the count of the number of messages received from the ideal functionality, and computes how many of them are honest—denoted as k. Next it selects a set of $k$ public keys at random from $\mathcal { V } ^ { \ast } \backslash$ {public keys of corrupt bidders}, commits to them and simulates the messages and ZKP for the exchange by correctly generating the $\mathrm { p k ^ { \prime } s } .$ . If the ideal functionality aborts at any time, it sends abort to the adversary.

Hybrids. Let $\mathcal { H } _ { 0 }$ be the view of the adversary in the real world. Let $\mathcal { H } _ { 1 }$ be the output with the ring signatures replaced by signatures on the random set of public keys. This is indistinguishable by the anonymity of ring signatures. Let $\mathcal { H } _ { 2 }$ be $\mathcal { H } _ { 1 }$ but with the simulated browser instead of the real one. In particular, the public key $\mathrm { p k } _ { \mathcal { B } }$ key generated by the simulated browser is the public key of the real browser. Since, the simulator aborts if the ideal functionality aborts, H is indistinguishable from $\mathcal { H } _ { 2 }$ . Let $\mathcal { H } _ { 3 }$ be the view in the ideal world. $\mathcal { H } _ { 3 }$ is with high probability equal to $\mathcal { H } _ { 2 }$ because of the security of the secret-shares and the associated MAC checks, and FSS.

Malicious Dealer. Sim invokes $\mathcal { F } _ { \sf R a n d } = \mathrm { t o }$ get random values for $\mathbf { \alpha } \mathbf { \alpha } \mathbf { 0 } , \mathbf { \alpha } \mathbf { 1 } , r _ { 0 } , r _ { 1 }$ . It receives shares of $\alpha r$ and the DPF keys from $\mathcal { A }$ . If the shares are invalid, Sim sends abort to the ideal functionality.

![](images/dbad03cd3074e2ff565ced245792f8a1e6d3e41732f0614cbbfb214576ea5613.jpg)  
Figure 13: Auction latency for different network latencies (100 bidders, 1024 bid domain)

## A.7 Effect of Network Latency

We further evaluated the effect of network latency on the overall latency of the auction. Given the closest comparison is with Addax [72], we primarily compare Obsidian for an auction with 100 bidders and a bid domain of 1024 in Fig 13.

Observably, the auction latency Obsidian scales linearly with network latency, is consistently lower than Addax, and even with 80 ms round-trip latency, is less than 500 ms.