# NR-Surface: NextG-ready µW-reconfigurable mmWave Metasurface

Minseok Kim, Namjo Ahn, and Song Min Kim, KAIST https://www.usenix.org/conference/nsdi24/presentation/kim

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA 978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

# NR-Surface: NextG-ready µW-reconfigurable mmWave Metasurface

Minseok Kim<sup>†</sup>

Namjo Ahn<sup>†</sup>

Song Min Kim<sup>∗</sup>

KAIST

## Abstract

Metasurface has recently emerged as an economic solution to expand mmWave coverage. However, their pervasive deployment remains a challenge, mainly due to the difficulty in reaching the tight 260ns NR synchronization requirement and real-time wireless reconfiguration while maintaining multiyear battery life. This paper presents NR-Surface, the first real-time reconfigurable metasurface fully compliant with the NR standard, operating at 242.7 µW for a 2.1-year lifetime on an AA battery. NR-Surface incorporates (i) a new extremely low-power (14KHz sampling) reconfiguration interface, NarrowBand Packet Unit (NBPU), for synchronization and real-time reconfiguration, and (ii) a highly responsive and low-leakage metasurface designed for low-duty cycled operation, by carefully leveraging the structure and the periodicity of the NR beam management procedure in the NR standard. NR-Surface is prototyped and evaluated end-to-end with NR BS built on srsRAN to demonstrate diverse usage scenarios including multiple NR-Surface per BS, multiple UE per NR-Surface, and 3D beamforming. Around-the-corner UE evaluations showcase NR-Surface efficacy under different user mobility patterns (20.3dB gain) and dynamic blockage (22.2dB gain).

## 1 Introduction

With the rich bandwidth spanning multi-GHz, millimeterwave (mmWave) is a key technology to breakthrough spectrum shortage in the sub-6GHz, towards enhanced mobile broadband (eMBB) under the exponential growth of mobile data in the 5G and 6G cellular services. However, the benefit of mmWave communication comes at the cost of the technical hurdle of substantial path loss – limiting the coverage, especially under complex indoor scenarios with significant obstructions, and hindering reliability for mobile users. To address this, various approaches have been introduced, including dense deployment of base stations (BS) [39, 60], relays [21, 58, 62], and distributed antennas [48, 57, 59, 72].

While simple and straightforward, installing a large body of costly transceivers is a hurdle to pervasive deployment and widespread of mmWave technology.

More recently, metasurface has emerged as an economic solution to expand mmWave coverage. Diverse designs were introduced including reconfigurable metasurfaces that adapt to varying channel and user mobility [22, 23], and low-cost 3D printed metasurface [64], where they are commonly designed to operate by passively reflecting the BS signal without RF chain for signal generation. This significantly simplifies the metasurfaces’ RF structure compared to the full-fledged mmWave transceiver for lower manufacturing costs. However, pervasive deployment of the metasurfaces still remains a challenge, mainly due to the lack of a metasurface synchronization mechanism (to NR infrastructure BS) and real-time wireless reconfiguration interface, especially with multi-year battery lifetime to minimize deployment and maintenance costs.

This paper presents NR-Surface, the first real-time reconfigurable metasurface fully compliant with the NR standard operating at µW regime for a 2.1-year battery lifetime. For this NR-Surface tackles the challenges imposed by the NR standard at only 242.7µW power: (i) 260ns timing synchronization with the BS [10,13] and (ii) in-time metasurface reconfiguration following the beam management procedure [11, 12]. NR-Surface co-designs extremely low-power (15KHz sampling rate) wireless reconfiguration interface and highly responsive and low-leakage varactor-based metasurface. The reconfiguration interface is overlayed on top of NB-IoT (on the NR guard band). This imposes no hardware change on the BS while minimizing disruption to the cellular traffic. NR-Surface’s metasurface achieves low-latency reconfigura tion within the NR cyclic prefix (preventing communication error) with 10% low-duty cycling. NR-Surface performance is evaluated end-to-end with NR BS built on USRP X300 with srsRAN [70], where it offers 20.3dB and 22.2dB gain for around-the-corner UEs under mobility and dynamic blockage, respectively. Support for multiple NR-Surface per BS and multiple-UE per NR-Surface were also evaluated for diversified practical scenarios.

![](images/d616edca093d599259512b14d4f825ec89affa76631356711ecf1732c7009a56.jpg)  
Figure 1: (a) NR beam management procedure and (b) the corresponding NR-Surface operation, offering NR-compliance. (c) Illustrative view of NR-Surface operation in the beam management procedure.

NR-Surface presents a reconfiguration interface of NarrowBand Packet Unit (NBPU), embedded on NR NB-IoT. NBPU is an asymmetric communication having NB-IoT with 180KHz bandwidth as the transmitter (BS side) and custom-built NBPU Rx with 15KHz bandwidth as the receiver (NR-Surface side). BS carefully selects the NB-IoT symbol to be interpreted as an OOK NBPU symbol at the NBPU Rx, via aliasing and harmonics from the envelope detector. Equivalent time sampling is applied to achieve 260ns synchronization accuracy meeting the NR requirement, by leveraging the insight that the arrival timing of the NBPU symbol is easily inferable from the periodic nature of the NR beam management procedure (repeated every 20ms). NBPU also delivers timing and phase for metasurface reconfiguration. The beam management procedure offers another energy-saving opportunity, where the metasurface reconfiguration takes merely 3.8% of the time. The metasurface simply holds the same configuration during the rest of the period. With varactor-based cells and GPIO-controlled control, NR-Surface metasurface is designed for efficient low-duty cycling with 3ps low-latency reconfiguration and a negligible 280nW power leakage when the configuration is maintained.

As the first NR-controlled real-time reconfigurable mmWave metasurface, NR-Surface co-designs a new lowduty-cycled metasurface and BS-controlled wireless interface to collaboratively achieve NR-compliance at µW power dissipation. We believe NR-Surface is a practical step towards the pervasive deployment of mmWave technology in our everyday lives. Our contributions are as follows:

• To the best of our knowledge, NR-Surface is the first real-time reconfigurable, NR-compliant, and low-power mmWave metasurface towards pervasive deployment.

• NR-Surface is immediately deployable and incurs a minimum cost, as it does not require any hardware change on the NR BS.

## 2 Background

• We prototype NR-Surface on PCB (metasurface on Rogers RO4003C substrate) and perform diverse realworld evaluations under diversified usage settings, including multiple NR-Surface, mobile users, and under dynamic blockages.

NR beam management procedure. NR mmWave communication follows the beam management procedure depicted in Figure 1(a) that incorporates the entire communication cycle – beam sweep, report, and alignment (i.e., data communication). During beam sweep in the first 5ms of the period, the BS transmits up to 64 Synchronization Signal Blocks (SSB) with different beam patterns, one of which is selected by each UE and fed back to the BS via beam report. Finally, the uplink and downlink data is exchanged during data beam alignment through the selected beam patterns. We note that the beam management procedure iterates exactly every 20ms and beam sweep, report, and alignment timings are known in advance. This offers the opportunity to integrate NR-Surface into the procedure in low-power, saving energy by being active only at known duration in the beam management procedure.

While mmWave in NR is known for its high data rate, the link frequently suffers from low reliability due to beam misalignments and blockages, especially in dynamic and mobile scenarios. To alleviate this, NR features inter-band Carrier Aggregation (CA) that integrates the high-rate FR2 (mmWave) data plane with a robust FR1 control plane [8], as in existing 5G platforms including Qualcomm [65–67] and MediaTek modems [53]. This is used to integrate NR-Surface control into the NR standard, where NR-Surface is controlled via the robust FR1 (sub-6GHz) in an energy-efficient manner.

NB-IoT. NB-IoT is an NR protocol for massive Machine Type Communication (mMTC) use cases, designed to serve IoT devices. To enable lightweight communication, NB-IoT uses the FR1 band and occupies only 180KHz bandwidth which is narrower than the minimum bandwidth of the under lying NR. This narrowband property allows NB-IoT to utilize the guardband of the FR1 band. Furthermore, NB-IoT only encodes data via 4QAM OFDM with 12 subcarriers, considering the limited performance of low-end devices. NR-Surface leverages the NB-IoT guardband mode to integrate the control plane of NR-Surface into the existing NR control plane.

## 3 Design Overview

Figure 2 illustrates NR-Surface prototype, comprising 900MHz antenna, reconfiguration interface, low-power MCU, and 24GHz metasurface. The 900MHz antenna captures the NR-Surface’s control channel, named NarrowBand Packet Unit (NBPU), embedded in the NR FR1. NBPU Rx synchronizes with the NBPU and decodes the reconfiguration info at µW-regime. The low-power MCU reconfigures the 24GHz metasurface via GPIO to steer the received beam based on the decoded info. Figure 1(b) provides an overview of NR-Surface operation aligned with the NR beam management procedure, explaining the illustrative view of NR-Surface operation in Figure 1(c). During the beam sweep (Figure 1(c) left), the 24GHz metasurface is reconfigured at the allocated SSBs, sweeping the beams beyond the blockages. In the beam alignment (Figure 1(c) middle), the metasurface steers the beam toward UE’s direction as reported in the previous procedure. NBPU Rx acquires reconfiguration info and timing for the next beam management procedure, based on the UE’s beam report (Figure 1(c) right). During this whole procedure, our MCU enters idle mode to save energy when neither receiving NBPU nor reconfiguring the metasurface (Figure 1(b)).

![](images/1082f393becad7bc0d0fdd63584dc7e2554e7deb9ff5719ea01b7cbeda345070.jpg)  
Figure 2: NR-Surface prototype implementation consisting of low-power reconfiguration interface with antenna, FR2 metasurface, and MCU.

NR-Surface design consists of two main parts enabling NR-compliant operation while at µW-consumption. The first part, discussed in Section 4, is the NBPU design for tight ns-synchronization with NR BS. To achieve this, the channel is co-designed with the µW-regime Rx to maximize the SNR and hence the synchronization accuracy, with signals selected to constructively add when passing through the low-end Rx. Section 5 presents a low-power metasurface design, tailored for real-time reconfigurations with short delays. NR-Surface implements duty-cycling to further save energy down to 242.7µW, by hardware components designed to consume only 6.4µW during the idle mode, maintaining configurations efficiently until known wake-up timings derived from the NR periodicity.

## 4 µW Synchronization with NR Base Station

Per the NR standard [10, 13], a tight time synchronization of under ±260ns between BS and NR-Surface is required to prevent FR2 communication errors. Doing so lets NR-Surface reconfiguration fall within FR2 cyclic prefix (CP) of 585ns (i.e., 260×2 with 65ns margin for multipath), thereby preventing error. For this NR-Surface establishes an FR1 control channel with the BS for a tight and reliable synchronization and reconfiguration. To minimize the disruption on the ongoing NR traffic and maintain compatibility, this channel is built on NB-IoT on the FR1 guardband and readily available on NR BS.

The control is a downlink-only (BS → NR-Surface) channel carrying the synchronization (i.e., preamble) and reconfiguration info, where BS uses NB-IoT for Tx. Meanwhile, NR-Surface aims at µW-regime and is unable to equip NB-IoT Rx that consumes 75mW [41] to limit the battery life to only two days on a single AA [4]. For this we present NarrowBand Packet Unit (NBPU), an asymmetric control channel overlayed on NB-IoT. In particular, by emulating with NB-IoT, NBPU is designed as a single-carrier 15KHz OOK. NR-Surface uniquely leverages aliasing from the bandwidth asymmetry between the 180KHz NBPU Tx (i.e., NB-IoT in the BS) and 15KHz NBPU Rx, to achieve 234ns synchronization (therefore meeting that NR requirement) and decoding with only 119.3µW for 2.1-year battery lifetime with a single AA.

![](images/6447fc923b73dec424064a744bccc36fd6479584a9b815102e3a775ca3f3fe2f.jpg)

Figure 3: NBPU Rx to yield NBPU symbol from NB-IoT, comprising a filter for NR guardband operation, envelop detector for zero-power downconversion, and µW amplifiers to boost SNR.  
![](images/c348ea91ef8cd85b44d7aa02f3f6fa9650d53bafc9e9438e5102c153a727c1c1.jpg)

![](images/0e9535eda13cf8bf340eec3af972441921ca63ba85fe97199849ab0a0741afa7.jpg)  
Figure 4: (a) The selected NBPU symbol with the maximum SNR and the corresponding (b) NB-IoT symbol (4QAM OFDM with 12 subcarriers).

## 4.1 NBPU Embedding in NB-IoT

NBPU Symbol. Here we discuss generating an NBPU symbol from an NB-IoT symbol – 12 subcarrier 4QAM OFDM with 15KHz spacing (from 15KHz to 180KHz). NBPU Rx in Figure 3 leverages the envelope detector for zeropower downconversion. The envelope comprises multiple harmonics, where the 1st order harmonics dominate over higher order harmonics (∼37.3dB in our experiments). From this, the envelope is modeled entirely as the set of 1storder harmonics – Each component has the frequency and phase from the difference between a pair of NB-IoT subcarriers, where the envelope detector yields the summation of all harmonic components from all subcarriers pairs.

Letting $\Delta f$ denote 15KHz subcarrier spacing and φ represent one of 4QAM phases, $\left\{ \begin{array} { l l }  { \frac { \pi } { 4 } } , { \frac { 3 \pi } { 4 } } , { \frac { 5 \pi } { 4 } } , { \frac { 7 \pi } { 4 } } \right\} \end{array}$ , the envelope becomes $\begin{array} { r } { \sum _ { k = 1 } ^ { 1 1 } \sum _ { i = k + 1 } ^ { 1 2 } \cos ( 2 \pi k \Delta f t + \dot { \Phi _ { i } } - \dot { \Phi _ { i - k } } ) } \end{array}$ where $k \Delta f$ and $\left( \phi _ { i } - \phi _ { i - k } \right)$ denote the frequency and phase difference between ith and $i - k \mathrm { t h }$ subcarriers. This indicates that the phase of the envelope is determined solely by the combinations of the NB-IoT subcarrier phases.

Figure 4 depicts the NBPU symbol and the corresponding NB-IoT symbol. Among all possible NB-IoT envelopes, we use the one with the maximum power as the NBPU symbol for the maximum SNR and thus, the best synchronization performance. This is achieved by selecting an NB-IoT symbol such that its 1st harmonics (i.e., subcarrier difference from the envelope detector) with equal frequencies align in phase; All 1st harmonics are constructively added in the frequency domain (and in the time domain from the Parseval’s theorem) to yield the maximum power. To see why, without loss of generality, let all odd number subcarriers have phases $\pi / 4$ and the other subcarriers have phases $5 \pi / 4$ (as shown in Figure 4(b)). This makes harmonics’ phases kπ for 2πk∆f frequency component. These harmonics yield an envelope of $\begin{array} { r } { \sum _ { k = 1 } ^ { 1 \bar { 1 } } \bigl ( 1 2 - k \bigr ) \mathrm { c o s } \bigl ( 2 \pi k \Delta f t + k \pi \bigr ) } \end{array}$ . Here, the amplitude of each frequency component, $k \Delta f ,$ , is maximized to (12 − k), the sum of all harmonics. Figure 4(a) illustrates the NBPU symbol and its NB-IoT symbol whose 12 subcarrier phases are carefully chosen.<sup>1</sup> As shown in Figure 3, the NBPU symbol is extracted with the implemented NBPU Rx board, which consists of the filter for extracting NB-IoT band, the envelope detector for downconversion, and 34µW consuming amplifier.

![](images/a9b730af3df802f7a4dd0f325ca24f7d62e253e76e3b722a36bb1c0794b6b01d.jpg)  
Figure 5: An NBPU Frame fits into one NB-IoT subframe. It has sync and reconfiguration info. (i.e., timing and phase).

NBPU Frame. As depicted in Figure 5 an NBPU frame is fit into a single NB-IoT subframe. An NBPU frame involves 5 NBPU symbols for synchronization and another 5 for the reconfiguration info, where two columns following the synchronization and reconfiguration info are unused as they are preoccupied with the mandatory Narrowband Reference Signal (NRS) for channel sounding. We note that one NBPU frame is inserted every 20 NB-IoT subframes to align with the periodic NR beam management procedure repeating every 20ms (Details in Section 5).

![](images/bb3a090f8bf725447b1962753aed07234cf6ddce6da192f863c540abf2e9096c.jpg)  
Figure 6: (a) Equivalent time sampling utilizes the accumulated sampling time offset T where t is common offset for all five symbols. (b) The windowed symbol makes the computationally complex matched-filtering light.

## 4.2 ns-synchronization

Meeting the NR requirement of ±260ns synchronization accuracy requires the corresponding sampling rate of 3.84Msps [63]. However, running the ADC at this rate consumes mW-level power in low-power SAR ADCs [17, 73], which is unaffordable for NR-Surface. Instead, NR-Surface leverages repeated symbols from which offset (T in Figure 6) samples mimic the higher sampling rate, or equivalently, obtain fine-grained samples – a technique known as the Equivalent-Time Sampling [61]. Specifically, as in Figure 6(a), five NBPU symbols are repeated back-to-back with a single sample per symbol (14Ksps sampling rate); By enforcing an offset of T = 260ns between consecutive samples (using MCU clock), the five samples collectively mimic a 3.84Msps sampling with only 14Ksps ADC – cutting down the ADC power consumption by 274× compared to using 3.84Msps ADC.

NR-Surface runs matched filtering on the samples for optimal detection and synchronization [63]. In particular, as in Figure 6(b), matched filtering is performed only on a central 780ns window out of 66.7µs symbol. This (i) significantly reduces the computation and energy consumption, and (ii) maintains the synchronization performance as the signal power is concentrated in the central portion of the symbol. This requires first finding the center of the symbol so as to sample within the window – Upon system bootup, NR-Surface simply runs Equivalent-Time Sampling across the entire symbol from which the center is found by matched filtering. This takes 1.2s to complete (derivation in Appendix B) and is a one-time task as the NBPU Time Sync repeats exactly every 20ms following the beam management protocol in NR standard. NR-Surface achieves 234ns average synchronization error under 0dB SNR (>30m [15]), as evaluated in Section 7.5.

<table><tr><td rowspan="4">BS NR-</td><td>NBPU(FR1)</td><td>SSB1</td><td>SSB2</td><td>SSB3</td><td>• • </td><td>SSB63 SSB64</td><td>DATA</td><td></td></tr><tr><td>t0</td><td></td><td>ti</td><td></td><td>tj</td><td></td><td>tk</td><td></td></tr><tr><td colspan="3">↑ ↑</td><td></td><td>↑</td><td></td><td>↑</td></tr><tr><td colspan="3">Time sync &amp; Get (ti, φi), (tj, φj), (tk, φk)</td><td>Reconfig to φi &amp; φjfor assigned SSBs</td><td colspan="2"></td><td>Reconfig to  $\phi _ { k }$  for data transfer to UE</td></tr></table>

Figure 7: Interoperation overview to control FR2. BS transmits NBPU to synchronize $t _ { 0 }$ and inform reconfiguration such as $( t _ { i } , \Phi _ { i } ) , ( t _ { j } , \Phi _ { j } ) , ( t _ { k } , \Phi _ { k } )$ . Then, NR-Surface reconfigures in the right time and beam.

![](images/24e4009f311f68fbd31e35614a1f6d68216dd1cb9e63c210482209cd7d799787.jpg)  
Figure 8: (a) Two NBPU symbols indicating 0 and 1. (b) They are OOK symbol pairs within the synchronization accuracy (red box).

## 5 µW Real-time Reconfiguration

NR-Surface needs to be tightly coupled with the NR beam management procedure for interoperability. As shown in Figure 7, upon receiving the NBPU frame, NR-Surface performs synchronization to obtain t and extracts reconfiguration info, $( t _ { i } , \Phi _ { i } ) , ( t _ { j } , \Phi _ { j } ) , ( t _ { k } , \Phi _ { k } )$ . Including one NBPU symbol used for synchronization, We design two NBPU symbols (illustrated in Figure 8(a)), enabling low-power and robust communication of reconfiguration info. Specifically, two NBPU symbols are interpreted as 15KHz OOK symbol pairs by NBPU Rx, and our synchronization accuracy allows us to sample only the central part (red box in Figure $8 ( \mathbf { b } ) ) . ^ { 2 }$ This asymmetric communication (180KHz → 15KHz) allows NBPU Rx to focus on only the constructively/destructively added portion of each NBPU symbol. This offers an additional 13dB SNR gain, which helps robust communication even with the passive envelope detector.

![](images/ba746e83dd1a2d58d8b2e5ee29bb8c8bbfb92dbc4a4119ac96c1ebe9316b4a8d.jpg)

![](images/2902c94b012f6256f6ec70a8a91ed9ef4b25ba953a4c364e49a529350e2fcb0d.jpg)  
Figure 9: (a) GPIO-controlled metasurface structure and (b) example beam patterns. The main lobes are marked with triangles.

## 5.1 ns-reconfigurable Metasurface

Figure 9(a) illustrates the metasurface consisting of a 16x16 array of unit-cells, reconfigured in real-time at NRsynchronized timings derived from NBPU. In satisfying the NR synchronization requirement, the reconfiguration should finish within the margin between the NR requirement and NR-Surface accuracy. NR-Surface achieves this with the varactor-based unit-cell design and 1-bit digital output (GPIO) control, whose short response time allows NR-Surface to reconfigure beam patterns in less than 10ns while consuming only negligible energy (∼ 12pJ in our implementation). From this, NR-Surface forms narrow beam patterns towards various directions to cover a wide area. Figure 9(b) plots example beam patterns that NR-Surface provides with 16 columns, whose half-power beam width is 6.3°. Moreover, < 260ns NR synchronization requirement is still satisfied at a low SNR of +0dB, including both the synchronization error from NBPU and reconfiguration delay.

![](images/f36e41aad462167e2744ad9fa5fa93d663d6ca326c7e7dc69b69fef00a793a71.jpg)

![](images/6dda692b3713734740faaf8e5b3c773917febf0b07b4ad008d7f2353cafa1f52.jpg)  
Figure 10: NR-Surface (a) unit-cell design and equivalent circuit models for (b) unit-cell and (c) varactor diode. Dimensions are in mm.

Figure 10(a) illustrates NR-Surface unit-cell design achieving 1-bit phase shift in 10ns while consuming only ∼ 12pJ. Unit-cell consists of two metal plates and a single varactor diode (Figure 10(b)), whose rectangular structure has been shown to be effective as a phase shifter [69, 75]. Specifically, the MAVR-011020-1411 varactor diode [5] is placed, consisting of a varying capacitance from $C _ { j } = 0 . 2 2 \mathrm { p F }$ to $C _ { j } = 0 . 0 4 \mathrm { p F }$ at 0V to 15V bias, respectively, with a series resistance of $R _ { s } = 1 3 \Omega$ (Figure 10(c)). The GPIO interface is directly connected to provide bias voltage across the diode, allowing fast reconfigurations within 10ns owing to short rise/fall times of the GPIO interface (< 7ns in our implementation) and the small time constant $R _ { s } C _ { j } = 3 \mathrm { p s }$ of the diode. Furthermore, the unit-cell only consumes ∼ 12pJ during reconfiguration, mainly due to small energy stored and dissipated at the varactor diode. However, the reduced voltage range of GPIO limits the minimum capacitance of the diode to $C _ { j } = 0 . 0 8 \mathrm { p F }$ at 3.3V. Hence, the key design parameters such as length, width, and gap of metal plates are chosen, such that the varactor diode in parallel still shifts the phase by 180° over the reduced capacitance range.

![](images/3a6c6cff349666157d58533d1adedf2fc6fc92103ad3f91302c23fc9150fd62b.jpg)

![](images/e3c3474b38199170752c526f42dd865a07dc4cc87bc4e24910b42a597875c50c.jpg)  
Figure 11: (a) Amplitude and (b) phase of the reflection coef ficient when 0V and 3.3V are applied.

Figure 10(a) shows the fine-tuned dimensions aimed at 1-bit phase shift, from simulations conducted with Ansys HFSS [1] on the RO4003C substrate with $\mathfrak { E } _ { r } = 3 . 5 5$ . The amplitude and phase of the reflection coefficient are plotted in Figure 11(a) and (b), respectively, showing NR-Surface unit-cell design achieves ∼ 180° phase shift with 0.6 amplitude across the entire 200MHz channel. We note the simulation and the implementation are carried out on 24GHz ISM band which shares similar RF properties with 28GHz NR mmWave, for the prototype evaluation. Figure 9(b) plots the example beam patterns simulated with HFSS, whose main lobe is steered towards different directions from 10° to 70° from the normal direction. The beam width in the example is 6.3°, however, this can be as narrow as 1.3° for 80-column metasurface, leveraging large availability of GPIO (up to 80 interfaces in typical low-power MCUs [54, 71, 74]). We note NR-Surface can also be extended to provide 3D beam patterns as evaluated in Section 7.9 with separately controlled unit-cells. To this end, NR-Surface reconfigures beam patterns towards a wide range of ±70°, where 256 unit-cells consume only a negligible amount of ∼ 3nJ. While these energy-efficient reconfigurations facilitate low-power operation, the rest of the period should also be made low-power as well since ns-reconfigurations occupy a small portion of the period.

![](images/9d5f5c02dda923afc3e7197147c1070010b8cdea9a979c3428a8bc297c2b3427.jpg)  
Figure 12: Overall operation of NR-Surface. (a) NB-IoT containing the NBPU frame, (b) NR-Surface duty-cycled operation synchronized with NR BS, (c) Measured power consumption, and (d) FR2 signal with improved SNR from aligned beams.

## 5.2 Duty-cycling NR-Surface

The final piece to µW operation is NR-synchronized low dutycycling, by leveraging the two opportunities from the beam management procedure: (i) The synchronization and reconfiguration only take 10% and NR-Surface is kept idle with the beam pattern maintained for the rest of the time. Also, (ii) the idle/wakeup times are known a priori, as beam management procedure repeats every 20ms. This makes in-time mode switch possible even in NR-Surface’s low-end hardware with slow wake up (e.g., 10µs for MCU). In particular, all hardware components (i.e., NBPU Rx, MCU, and metasurface) are carefully designed to collaboratively achieve idle power consumption of 6.4µW. Specifically, the varactor-based unit-cell maintains the phase at an extremely low 72nW leakage. In the meantime, the bias voltage via GPIO is kept stable under low power modes supported by typical MCUs at hundreds of nW range [54, 71, 74] and NBPU Rx is turned off. The MCU and NBPU Rx wakes up only at the time when the NBPU frame is expected.

## 5.3 Putting It All Together

With duty-cycling, µW synchronization, and reconfiguration NR-Surface achieves 242.7µW consumption for a 2.1-year lifetime on a single AA battery. Figure 12 plots the overall operation from the experiment results encompassing synchronization, reconfiguration, and beam alignment, as well as the corresponding power consumption. In Figure 12(a), (b) NR-Surface synchronizes with NBPU and decodes reconfiguration info. As shown in Figure 12(c) this step involves the heaviest computation to consume near half of the entire power (119.3µW). Metasurface reconfiguration and the correspond ing short power bursts in Figure 12(b) and (c), respectively, take place in accordance with beam sweep and alignment in Figure 12(d). The short bursts sum up to 117µW. NR-Surface then keeps the beam towards the UE for the rest of the period. This is when the duty-cycling is in effect, consuming only 6.4µW to maintain the metasurface configuration. We note NR-Surface is reconfigured only at half-subframes for non-colocated scenarios (i.e., NB-IoT and FR2 BS in separate devices) which increments synchronization error by 260ns, leveraging longer CPs of 1106ns at half-subframe boundaries to avoid signal losses. Collectively, battery-powered operation facilitates pervasive deployment without wall plugs, in dynamic indoor scenarios as well as outdoors. NR-Surface real-time operations in dynamic environments are evaluated in Section 7.1.

## 5.4 Multi NR-Surface

Multiple NR-Surface for a single BS may be necessary under complex environments with a large number of blockages and blind spots. For this, a separate set of SSBs is allocated to each NR-Surface and the same NR-compliant operation is applied. The BS tracks which SSB (i.e., beam pattern) corresponds to which NR-Surface, and transmits multiple NBPUs for independent reconfiguration. In particular, they are embedded in different frames of a single NB-IoT spectrum, or extended to multiple NB-IoT spectrums in other NR guardbands for a large number of deployments. Beam patterns of up to 64 limit the number of NR-Surface that can cooperate with a single BS, however, exceeding beam patterns can be leveraged by other BS to benefit from dense NR-Surface deployment. We evaluated the real-time multiple operations in Section 7.3.

![](images/89d64415d73413ca790796385125df6bbe350d276a62180f9c5b9ec4b2906c22.jpg)  
Figure 13: Metasurface and a unit-cell.

## 6 Prototype Implementation

We fabricate a prototype of NR-Surface and implement the real-time reconfiguration inside the NR deployment setup.

## 6.1 Hardware Configuration

Metasurface. Figure 13 shows the fabricated metasurface with the RO4003C substrate [6] of 32mil thickness, consisting of 16x16 unit-cells. Each column is connected to a single bias line and configured by a GPIO interface of the MCU. The unit-cell is magnified in the red box, showing the MAVR 011020-1411 [5] varactor mounted on the center.

NBPU Rx. NR-Surface employs a fully operational NBPU Rx aiming at a high SNR for reliable synchronization and decoding while minimizing the power consumption down to µW regime. Figure 3 shows the NBPU Rx consisting of a filter, envelope detector, and two amplifiers. NBPU Rx first filters out signals in passband using the TFR915X [56] Surface-Acoustic-Wave filter, whose center frequency is 915MHz with the 3dB-bandwidth 320KHz suitable for the NBPU’s guardband operation of the NB spectrum. We note the passband filter is particularly important for the NBPU, as the envelope detector down-converts all signals into the same baseband.

NBPU Rx employs a MA4E2200 [46] Schottky diode to yield the envelope of the filtered NBPU signal. The diode is matched to the antenna with an L-matching network consisting of two inductors, 22nH in parallel and 48nH in series, reducing the impedance mismatch loss to -4dB. To boost SNR, NBPU Rx employs 2-stage µW-consuming MCP6G03 [55] amplifiers to boost the signal strength by +68dB in total, which can be controlled from +68dB to +40dB to avoid distortions at large signal strengths. We note the amplifier yields +14dB SNR on the typical operating scenario [15], suitable for tight synchronization which we demonstrated in Section 7.5.

Power consumption. NR-Surface consume the most energy during the tight synchronization and decoding of NBPU, up to 2.4mW consisting of 655µW for amplifier, 294µW for ADC, 111µW for the synchronization timer, and 1.36mW for the synchronization and decoding logics. Leveraging dutycycling, the power-hungry components are only active during a duration of NBPU which is much shorter than the entire 20ms period. This allows NR-Surface to significantly reduce power consumption to 119.3µW by 20.4x. Meanwhile, reconfigurations consume 1.67mW from the synchronization timer and reconfiguration logic which converts beam patterns into GPIO states. This is also reduced with duty-cycling, down to 117µW by 13.9x when 8 SSBs are assigned to NR-Surface beam patterns. During the low-power mode, NR-Surface consumes only 6.4µW to hold configurations, which consists of 5.9µW for the low-power mode standby current, 0.5µW for a timer for reconfiguration timings, and 0.072µW for power dissipated at unit-cells. NR-Surface power consumption during the 20ms period sums up to a total 242.7µW, which provides a 2.1-year lifetime from a single AA battery.

## 6.2 NR Evaluation Setup

We consider a general NR FR2 scenario. The BS is configured to transmit NB-IoT frames in FR1 containing the NBPU, and data packets in FR2 of large bandwidth.

FR2 transmissions. The BS employs USRP X300 series [29] software-defined radio platform, transmitting NR-compatible signals generated from the MATLAB 5G Toolbox [49]. The baseband signal is configured with 50MHz channel bandwidth, which consists of 64 SSBs for the beam sweeping followed by 15ms of data. The signal is continuously generated with a period of 20ms. For FR2 communication, the baseband signal is upconverted by ADMV1013 [19] to mmWave ISM band centered at 24.125GHz for the prototype evaluation, with +5dBm transmit power. The FR2 signal is transmitted by the 24GHz microstrip patch array antenna [27] with a fixed beam direction and +22dBi directivity.

The UE is also equipped with the same microstrip patch array antenna to receive the FR2 signal, which is downconverted by ADMV1014 [18]. The UE employs USRP X300 series to process the baseband frame of bandwidth 50MHz, running a custom GNURadio [28] block. The UE measures SNRs of SSBs in the beam sweeping, which is reported to the BS using the 905MHz spectrum within the ISM band. We note the RF characteristics of 900MHz ISM spectrum are also similar to NR low-band spectrum.

FR1 transmissions. The BS employs the same USRP running srsRAN [70], an open-source software implementation of an O-RAN compliant base station. The BS is configured to 900MHz ISM band centered at 915MHz for the prototype evaluation, with 180KHz bandwidth for the NB-IoT signal. We provide NB-IoT payload bits such that the generated NB-IoT signal contains the NBPU. On the other hand, the BS receives the beam report from the UE and extracts the best SSB index, whose center frequency is configured to 905MHz within the ISM band. This SSB index is immediately reflected to the next NBPU transmission. For the transmission, the BS is equipped with a VERT900 [30] antenna of +3dBi gain.

![](images/335265bd91fef036dd17fa82179efdd480bbf38878a32615311123fa6c51286e.jpg)

![](images/3d8d573d98853b81054c6f78363d1cf9e7d118b800ff1bd68ec1b76e8412b7a5.jpg)

![](images/91d59d231c9bb77adc5f85f5af5efd553d7595db5a4e7c1847668a05e90f9a18.jpg)

Figure 14: NR-Surface’s real-time reconfiguration performance under mobile UE scenario. (a) In the indoor experiment setting, NR-Surface can increase coverage with multiple beams. Under various UE movements (e.g., linear & S-curve), the best beam is changed by the location (b,c) and NR-Surface reflects it in real time (d,e).  
![](images/04f077b3c26f07ac6aab6dd0c4d7540ad8e1ad1f5074194f47a86740de70ef87.jpg)  
Figure 15: (a) Experiment setting for the mobile environment in the corridor and (b) the two tracks of mobile UE moved where the detailed scale is in (c).

## 7 Evaluation

In this section, we perform experiments under a dynamic environment to show that NR-Surface is ready to be deployed in practice. Specifically, we demonstrate the practicality of NR-Surface system by deploying NR-Surface in mobile and rapidly changing environments such as human movement scenarios. We measure various performances required for practicality such as SNR gain, latency, coverage, robustness of NBPU, and power consumption.

## 7.1 Dynamic Environment

NR-Surface is ready for practical deployment in NR scenario, achieving both the high average SNR gain (max 22.2dB) with fast beam tracking performance (< 20ms reconfiguration delay). In order to utilize NR-Surface in real life, NR-Surface must be able to quickly change the best beam direction in the dynamic environment that the mobile UE can experience. Since the environment around the handheld device is rapidly changed due to human movement, such as irregular movement or blockage by the human body, we evaluate the performance of NR-Surface reconfiguration in both scenarios.

SNR gain in mobile UE environment. We evaluate the SNR gain in real-time reconfiguration of NR-Surface with respect to the UE mobility. The evaluation setup is shown in Figure 15 (a) where the BS cannot support UE without NR-Surface since the LoS path is blocked by the corridor. NR-Surface is placed at the intersection to improve coverage of such UEs in the blind spot, which is tightly synchronized to the FR2 frame and sweeps beam configurations during the SS burst. The FR2 UE moves around the corridor following two paths in Figure 15 (b), namely "linear" in which UE moves at a typical human walking speed of 1m/s with constant distances to NR-Surface, and "S-curve" which UE pass through multiple points with different distance to NR-Surface. The detailed scale of our deployment is shown in Figure 15 (c).

As a reference, the region in Figure 14 (a) is colored depending on which beam configuration provides maximum SNR. Figure 14(b) and Figure 14(c) plot the dynamic SNR variation of 4 SSBs for the movement path "linear" and "Scurve", respectively, smoothed with window 10 over measurements taken once every 20ms. Specifically, UE with the linear movement passes through from SSB1 to SSB4 in sequence, and UE with the S-curve movement passes through in sequence as SSB1 → SSB2 → SSB3 → SSB2 → SSB3 → SSB4. The SNR variation plots confirm that the best SSB changes as the UE passes through regions.

Figure 14 (d) and Figure 14 (e) illustrate the SNR of data, measured every 20ms for the movement path "linear" and "S-shape" respectively. In response to the change of optimal beam configuration when the UE crosses the virtual boundary, the UE reports the best SSB to NR BS every 20ms as a single fixed beam would quickly deteriorate. The colored backgrounds in these figures indicate the timing boundary of the best SSB changes. This is applied to NR-Surface for real time reconfiguration, such that the data SNR always follows the largest SNR among SSBs. NR-Surface achieves high average SNR gain of 18.3dB and 20.3dB in each UE movement, respectively, without significant SNR drop at crossing boundaries.

SNR gain in blockage changing environment. Considering the human body can suddenly block the established beam direction, NR-Surface should be able to rapidly update the best beam to cope with complex environments due to dynamically changing blockages. In the NR beam management procedure, the UE experiences serious SNR drop when the LoS path is blocked by the dynamic environment. NR-Surface deployment can recover the SNR drop by reconfiguring beam patterns in real time.

![](images/0a8b71aa57d8b3b8dc7bb504113b967ca9710785ff390e0a48c614750be40964.jpg)  
Figure 16: Real-world measurements of transmitted signals at the moment of blockage change. (1)-(3) Due to the dynamic blockage, the data SNR drops and the best SSB changes during the beam sweep. (4) The best SSB is determined and reported to the BS, which is also delivered to NR-Surface within 20ms. (5) NR-Surface is reconfigured to recover data SNR gain.

![](images/b81e5a4e3c987502481e3bcf5ab96d2468af9c5e4bee514bcaebd096844770f1.jpg)  
Figure 17: (a) outline of both blockage and UE design and (b) its implementation.

We setup the UE and blockage as in Figure 17(a)-(b), which has three microstrip patch antennas for Rx and movable metallic sheets via servo motor. Each three Rx antenna of UE is directed in different directions to check the best beam between multiple Rx beams, where each antenna is correlated to one Rx beam of digital beamforming. For an accurate evaluation, the movement of blockage is mechanically controlled to minimize errors from manual manipulation. By rotating the servo motor accurately, the metallic sheets always block two antennas and allow only one antenna can receive the signal from NR-Surface. Thus, after the blockage environment is changed, UE finds the best SSB during the beam sweep step among multiple Rx beamforming. Then, UE reports the best SSB index to BS, which reconfigures NR-Surface in real time.

Figure 18 (a) - (c) shows our evaluation setup, where the line-of-sight between BS and UE is blocked by the corridor. Each figure shows that only one antenna is allowed to receive a signal while the other is blocked by metallic sheets. We control the servo motor to change blockage quickly within 60ms, in (a) → (b) → (c) → (b) → (a) sequence where the servo motor is paused for 400ms in each state. Figure 18(d) plots the SNR gain of data every 20ms, where colored regions show the beam index in NBPU. SNR drops slightly between regions due to fast servo movements, and a stable SNR at paused durations. NR-Surface can establish a high SNR path with 22.2dB average SNR by fast recovery.

![](images/2425375565ac91ddaa5e13689ccb9ab79c3ba78504c35b1209a68cf7e609ce3b.jpg)  
Figure 18: (a) - (c) show a scenario that only one antenna among 3 is not blocked. (d) shows the achieved SNR by the blockage environment change.

Time domain analysis for beam establishment. To get a closer look at what control sequence actually exists at the moment of blockage change, Figure 16 shows what the received signals by UE, BS, and NR-Surface look like by zooming in on the moment of blockage change from Figure 18 (c) to (b). The FR2 SNR plot demonstrates the strongest SSB is changed during (1)-(3) due to the new blockage setting. Thus, the SNR gain of the data at (2) is lower than the previous data at (1). Then, during the next beam sweep step at (3), UE newly determines the best SSB among 3 Rx antennas. After UE’s beam determination, UE reports the best SSB index to BS via the FR1 channel in (4), where a few milliseconds (25 ms - 29 ms in our implementation) delay occurs due to UE’s processing time and allocated UL time. Note that this UE-driven delay can be shorter when UE has a powerful signal processing unit or BS allocates resources more frequently to UE. After BS gets a report from UE, BS transmits NBPU to control, shown as the blue solid line in (1). The fixed time of NBPU causes a max 20 ms delay, which is short enough to recover the blocked path by human movement. Finally, NR-Surface is reconfigured to the new SSB index in (5).

![](images/ecffaa1cf40c047e11ae0a42d14a10aa1b85a67a78b4aebda20484d40ccb759d.jpg)  
Figure 19: SNR of three beam patterns when NR-Surface is reconfigured in real-time. NR-Surface continuously receives NBPU and reconfigures beam patterns every 20ms.

![](images/e7933956ebb8e84d8219e59a82c659fef48beb20d74531f92c00807163a4a21e.jpg)  
Figure 20: (a) NR-Surface operation scenario with multiple UEs (b) SNR fluctuation of the received FR2 per each UE.

Real-time configuration analysis. NR-Surface real-time reconfiguration can support highly dynamic environments where the best beam pattern changes every 20ms period of the NR beam management procedure. We employ the same metalsheet blockage and a fast servo that changes blockage within 20ms, such that the UE reports different beam patterns in each NR beam management procedure. This is also delivered to NR-Surface via NBPU every 20ms. Figure 19 plots the SNR of three antennas placed at the main lobe of beam patterns, which demonstrates NR-Surface being continuously reconfigured every 20ms to support dynamic environments in real-time.

## 7.2 Multi UE Operation

To demonstrate multi-UE operation, we place two UEs at different locations such that each UE can select different SSBs for its data transmission (Figure 20(a)). UE1 and UE2 are scheduled to receive data from 5ms to 12.5ms, and 12.5ms to 20ms, respectively. NR-Surface receives the schedule info along with SSB indices. Figure 20(b) illustrates the SNR of the received FR2 signal at each UE. During the beam sweeping, UEs report different SSBs as their best SSB index, which are SSB1 and SSB3 for UE1 and UE2 (triangles in Figure 20), respectively. NR-Surface is reconfigured to SSB1 at 5ms for the UE1, such that the UE1 achieves +21.4dB SNR dur ing its data transmission. Then NR-Surface is reconfigured at 12.5ms such that the UE2 achieves +20.6dB SNR from 12.5ms to 20ms. These SNRs are +17.3dB and +12.9dB better when compared to NR-Surface is reconfigured to only a single beam pattern of the other UE, for UE1 and UE2, respectively.

![](images/26ceefd4538b1f6e8f2508bfdef5c380cde0b38dd7ba9b53dfc7afb3aa2a62cf.jpg)  
Figure 21: (a) Multiple NR-Surface scenario with multiple moving UEs (b) SNR fluctuation of the received FR2 per each UE (c) Received SNR of each UE, while both users moved during 5 sec.

## 7.3 Multi NR-Surface

NR-Surface supports deployment scenarios where one BS controls multiple NR-Surface. Figure 21(a) illustrates the evaluation setup where two NR-Surface are placed and two UEs move around NR-Surface. Note the NR BS reconfigures its beam towards multiple NR-Surface, where the evaluation setup comprises two fixed antennas at the BS for demonstration purposes. Two NBPUs are placed in the same NB-IoT guardband at different subframes, with different IDs in the reconfiguration info to control two NR-Surface separately. Figure 21(b) plots the data SNR of each UE, showing each NR-Surface is concurrently reconfigured in real-time to track each UE, respectively, with an average 22.5dB SNR gain. Figure 21(c) plots the example 20ms period during the movement, showing each UE experiences different SSB as their best beam pattern. This is separately reflected to two NR-Surface such that both UE achieve high data SNR. The evaluation demonstrates the capability of multiple NR-Surface deployment in complex environments, providing a large number of SSBs to cover multiple blind spots.

![](images/6051ffbe0ba11b6651ced93f1985d4e4ffc6fc40e33e642b0b196b1a6212a366.jpg)  
Figure 22: Comparison of SNR at various Rx locations (dots) between (a) NR-Surface placed at red rectangle (b) metal mirror of the same size with NR-Surface (c) no reflector placed. The Tx is placed at orange triangle steered towards NR-Surface.

## 7.4 Coverage Extension

We evaluate SNR improvements of NR-Surface in various UE locations, compared to a naive metal reflector and no reflector being placed. Figure 22(a) illustrates the measurement setup, a typical around-the-corner scenario with a strong blockage between Tx and Rx. Tx to reflector distance is fixed at 13m, and the transmit power is configured to 10dB less than previous experiments to emulate more practical attenuation. The SNR is measured at 4x5 UE locations on a rectangular grid of 1m spacing, with a maximum Rx to reflector distance is 7.3m. NR-Surface and metal mirror are placed at the intersection facing the Tx, where NR-Surface is reconfigured to steer the best beam possible while the metal mirror is fixed. Figure 22(a)-(c) show NR-Surface can achieve on average 7.6dB gain than the SNR with a metal mirror, and 8.8dB gain than the SNR without reflectors. Note the SNR improvement diminishes at UE locations whose steering angle exceeds 70° from the normal direction, showing NR-Surface can support wide range of steering angles up to 140° in practice.

![](images/146184a0e3b74c51ac5a8e3458fc4c10636f6169b7b3266e85396a5183adb188.jpg)  
Figure 23: NBPU Synchronization error versus SNR.

![](images/778455cd3791a6d8e8b6061455f83af6436f694662a08db1634ee8872adf0a9d.jpg)  
Figure 24: NR-Surface BER versus distance to the BS.

## 7.5 µW Synchronization Accuracy

We evaluate NR-Surface synchronization accuracy which is necessary to ensure compliance with NR standards. Figure 23 plots the average synchronization error with respect to the SNR over 400 NBPUs, measured as the difference between the boundary of the NBPU transmission and the rising edge of the GPIO interface in NR-Surface. Specifically, we connect a high sampling rate (∼ 1Gsps) oscilloscope to both NR-Surface Rx and GPIO interface. NR-Surface successfully achieves 234ns synchronization error at low SNR of +0dB, which is much lower than SNR in typical operation scenarios [15]. From this, reconfigurations satisfy the NR requirements of < 260ns including < 10ns reconfiguration delay, even under the typical clock drift < 20ns [3, 7] quartz crystal occurring every 20ms period. NR-Surface achieves this high accuracy in low-power by the equivalent time sampling, which mimics 3.84MHz ADC with a low-end 14KHz ADC.

## 7.6 NBPU BER Measurements

We evaluate NR-Surface demodulation performance and corresponding reliability of NR-Surface reconfigurations. Figure 24 plots the average BER of NR-Surface with respect to the distance to the NR BS, averaged over 200,000 symbols. Specifically, NR BS is placed in the indoor corridor and transmits NBPU at +16dBm, the maximum transmit power of NB-IoT in small cell BS. NR-Surface is equipped with the +11dBi Yagi antenna towards the BS, assuming antenna direction is known during the installation. NR-Surface achieves $< 2 \times 1 0 ^ { - 5 }$ BER up to 50m distance, which corresponds to 99.99% satisfying high data-rate applications by NR KPIs [14], assuming 5 bits are used for reconfiguration info. NR-Surface achieves this in low-power by asymmetric NBPU OOK symbol design maximizing SNR while reducing bandwidth for low-power NR-Surface Rx.

![](images/a71ff24c191126553b24fa25318ad1da5e9714e040fa3828292bde85d2d7baba.jpg)

![](images/6f973d3b311a3e293329c37c9177affbc8c598b172bf7e2ca4a57bcf3372d526.jpg)  
(a) Coexistence of NBPU and in- (b) BER versus SINR in band FR1. NR guardband  
Figure 25: Evaluation setup and BER performance against NR interference.

## 7.7 Interference Robustness

We evaluate NR-Surface robustness against the NR interference. NBPU is implemented on top of NB-IoT, which is placed at guardbands of the NR spectrum. Figure 25(a) plots the fully utilized 5MHz NR spectrum consisting of heavy NR traffic (blue) and NBPU (red) in the guardband, placed with only a 70KHz gap between the NR traffic. Note the NB-IoT in the guardband is allowed to boost transmit power by +6dB compared to the NR spectrum. Figure 25(b) plots the BER with respect to the SINR. The SINR drops down to −8dB when the NR spectrum is fully utilized. However, NR-Surface successfully achieves $< 2 \times 1 0 ^ { - 5 }$ BER even at maximum interference (up to −10dB). NR-Surface achieves this by a narrow passband filter of 320KHz bandwidth to suppress the interference by −18dB, such that NR-Surface still achieves low BER and high reliability in practical NR deployments.

![](images/8089a48100cc8380604aa5dc6ebfa584c9e595830c5950310282f97654530aa8.jpg)

![](images/7cb14e3d93e304a8a087bf0a7c0ff7a1eda1bebb37efef2ffea7ca88b2551de7.jpg)  
(a) Simulated beam pattern (b) Measured beam pattern Figure 26: Beam patterns with desired main-lobe angles from 10° to 70°.

## 7.8 Beam Pattern Validation

Figure 26(a) and (b) illustrate the simulated and measured beam patterns generated from NR-Surface using 1-bit GPIO outputs, respectively. Power simulation and measurement results are arranged such that each row represents a single beam pattern desired to be steered towards $+ 1 0 ^ { \circ } \mathrm { t o } + 7 0 ^ { \circ }$ . Note that the measurement resolution is $2 ^ { \circ }$ . The power measurement matrix has a similar appearance to the simulation, having a strong diagonal demonstrating each beam pattern is successfully steered to the desired angle. NR-Surface successfully covers up to $1 4 0 ^ { \circ }$ from $- 7 0 ^ { \circ } ~ \mathrm { t o } \ + 7 0 ^ { \circ }$ using symmetric patterns, where side-lobes of the beam pattern are suppressed.

![](images/241f23314568732528781575c34ab1589b3f19c6c5eb540c1afa66e1caa1b1b8.jpg)

![](images/44db89a49eeb6dc932d1a8389cab56a1138f540d7094748adfed628513588d5a.jpg)

![](images/e3e4340ee91f257f31cea1e1cc33f1a54d266c0d4d76ae5afb5655c08ecdfe94.jpg)  
Figure 27: (a) Fabricated 3D metasurface and (b) measured 3D Beam pattern of NR-Surface steered towards different azimuth angles and (c) different elevation angles direction (smoothed with window=10°).

## 7.9 Extension to 3D Beamforming

To demonstrate the 3D beamforming capability, we fabricate a 4x4 metasurface whose unit-cells are separately controlled. Figure 27(a) shows the fabricated metasurface, whose bias lines are separately connected to different bias terminals. Fig ure 27(b),(c) illustrates measured beam patterns steered to ward different azimuth angles and different elevation angles. We note the valid beam patterns with strong main-lobe are drawn in Figure 27(b),(c). NR-Surface successfully steers beam towards azimuth angles $\mathrm { f r o m } + 1 0 ^ { \circ } { \mathrm { t o } } + 6 0 ^ { \circ }$ , covering $1 2 0 ^ { \circ } \mathrm { f r o m } - 6 0 ^ { \circ } \mathrm { t o } + 6 0 ^ { \circ }$ using symmetric patterns. With the same 3D metasurface, NR-Surface can also steer beams toward elevation directions from $+ 1 0 ^ { \circ } \mathrm { t o } + 4 0 ^ { \circ }$ , covering $9 0 ^ { \circ }$ from $- 4 5 ^ { \circ } \ \mathrm { t o } \ + 4 5 ^ { \circ }$ using symmetric patterns. We note the slightly narrower elevation coverage can be compensated with multiple NR-Surface deployments. NR-Surface successfully steers the beam to different directions in 3D, which can be further extended to narrower and stronger beam patterns when implemented with larger metasurfaces.

## 8 Related Works

mmWave communication is considered to be the future of mobile communications, on which extensive research has been conducted [16,26,32,36,51]. However, mmWave communication suffers from high attenuation, such that antenna arrays for effective beamforming are necessary [20,31,34,35,37,47,50]. In efforts to increase the coverage and reliability of mmWave systems, approaches such as dense deployment of base stations (BS) [39, 60], dual-band wireless network architecture with sub-6GHz [77], relays [21, 58, 62], and distributed antennas [48, 57, 59, 72] has been proposed. While simple and straightforward, these solutions require installing a large body of costly transceivers, hindering pervasive applicability and widespread of mmWave technology.

Metasurface [79, 80] has emerged as an economic solution for aiding mmWave beamforming for reliable communication with extended coverage. Specifically, NR-Surface cost (i.e., ∼ \$600) is much cheaper than COTS repeater solutions pricing ∼ \$3000 [2]. Furthermore, NR-Surface still has a similar cost to the existing mmWave metasurface with the same or smaller size [33,76,78] which cost \$500−\$800. They support dynamic channel [22, 23], MIMO [81], or even utilize lowcost 3D printing [64]. A recent metasurface, mmWall [24], integrates link layer discovery protocol of mmWave networks into the design. Nevertheless, real-time, NR-compliant MAC layer design still remains a challenge. In the given context, NR-Surface prioritizes seamless integration with NR standards, presenting distinct challenges such as achieving tight synchronization in low-power consumption.

Another line of research [25, 40, 43–45, 52, 68] focuses low power communication for sustainable deployment. Recent works [38, 42] are capable of demodulating network symbols with mW level power consumption. NR-Surface uniquely implements the low power Rx for metasurface control, to operate with 247 $\mu W$ end-to-end for practical deployment.

## 9 Conclusion

We present NR-Surface, an NR-compliant metasurface reconfigured in real-time within the NR standard. NR-Surface operates at $\mu \mathrm { W } .$ -regime achieving a 2.1-year lifetime on an AA battery, consisting of the metasurface and NR-compliant Rx, which are duty-cycled leveraging the unique features of the NR standards. NR-Surface end-to-end system is implemented on srsRAN and evaluated on diverse scenarios from dynamic environments, multiple UEs to 3D beamforming achieving up to 22.2dB gain.

## Acknowledgements

We thank our shepherd, Prof. Haitham Hassanieh, and the anonymous reviewers for their constructive comments. This research was supported in part by the MSIT(Ministry of Science and ICT), Korea, under the ITRC(Information Technology Research Center) support program(IITP-2024-2020-0- 01787) supervised by the IITP(Institute of Information & Communications Technology Planning & Evaluation), the IITP grant funded by the Korea government (MSIT) (No.2021- 000269, Development of sub-THz band wireless transmission and access core technology for 6G Tbps data rate, %33), and the National Research Foundation of Korea(NRF) grant funded by the Korea government (MSIT) (No. RS-2023- 00213816). We would like to acknowledge the technical support from ANSYS Korea.

## References

[1] Ansoft high frequency structure simulator. https://www.ansys.com/Products/Electronics/ ANSYS-HFSS.

[2] Debunking the myth that millimeter wavelengths aren’t viable for 5g. https://movandi.com/debunkingthe-myth-that-millimeter-wavelengthsarent-viable-for-5g/.

[3] Ecx-31b smd crystal datasheet. https: //www.mouser.kr/datasheet/2/122/ecx\_31b-15952.pdf.

[4] Energizer max aa. https://energizer.com/wpcontent/uploads/2023/12/e91\_max\_na.pdf.

[5] Mavr-011020-1411. https://www.macom.com/ products/product-detail/MAVR-011020-1411.

[6] Rogers ro4003c. https://www.rogerscorp.com/ advanced-electronics-solutions/ro4000- series-laminates/ro4003c-laminates.

[7] Quartz crystal technology overview. Technical report, Diodes, November 2018.

[8] 5G mmWave Deployment Best Practices. Technical report, GSMA, November 2022.

[9] 3GPP. Evolved Universal Terrestrial Radio Access (E-UTRA); Physical layer procedures. Technical Specification (TS) 36.213, 3rd Generation Partnership Project (3GPP), 03 2023. Version 17.5.0.

[10] 3GPP. NR; Base Station (BS) radio transmission and reception. Technical Specification (TS) 38.104, 3rd Generation Partnership Project (3GPP), 06 2023. Version 18.2.0.

[11] 3GPP. NR; Multiplexing and channel coding. Technical Specification (TS) 38.212, 3rd Generation Partnership Project (3GPP), 09 2023. Version 18.0.0.

[12] 3GPP. NR; Physical channels and modulation. Technical Specification (TS) 38.211, 3rd Generation Partnership Project (3GPP), 06 2023. Version 17.5.0.

[13] 3GPP. NR; Requirements for support of radio resource management. Technical Specification (TS) 38.133, 3rd Generation Partnership Project (3GPP), 06 2023. Version 18.2.0.

[14] 3GPP. Service requirements for the 5G system. Technical Specification (TS) 22.261, 3rd Generation Partnership Project (3GPP), 06 2023. Version 19.3.0.

[15] 3GPP. Study on channel model for frequencies from 0.5 to 100 GHz. Technical report (TR) 38.901, 3rd Generation Partnership Project (3GPP), 01 2024. Version 17.1.0.

[16] Talal Ahmad, Ramón Agüero, and Lakshminarayanan Subramanian. Learning congestion state for mmwave channels. In Proceedings of the 3rd ACM Workshop on Millimeter-wave Networks and Sensing Systems, pages 19–25, 2019.

[17] Analog Devices. A/D Converters (ADC). https://www.analog.com/en/product-category/analogto-digital-converters.html.

[18] Analog Devices. 24 GHz to 44 GHz, Wideband, Microwave Downconverter, ADMV1014, 2018. Available at https://www.analog.com/media/en/technicaldocumentation/data-sheets/ADMV1014.pdf, Rev. A.

[19] Analog Devices. 24 GHz to 44 GHz, Wideband, Microwave Upconverter, ADMV1013, 2018. Available at https://www.analog.com/media/en/technicaldocumentation/data-sheets/ADMV1013.pdf, Rev. B.

[20] Kang Min Bae, Hankyeol Moon, Sung-Min Sohn, and Song Min Kim. Hawkeye: Hectometer-range subcentimeter localization for large-scale mmwave backscatter. In Proceedings of the 21st Annual International Conference on Mobile Systems, Applications and Services, MobiSys ’23, 2023.

[21] Qi Bi. The proximity radio access network for 5g and 6g. IEEE Communications Magazine, 60(1):67–73, 2022.

[22] Kun Woo Cho, Yasaman Ghasempour, and Kyle Jamieson. Towards dual-band reconfigurable metasurfaces for satellite networking. In Proceedings of the 21st ACM Workshop on Hot Topics in Networks, pages 17–23, 2022.

[23] Kun Woo Cho, Mohammad H Mazaheri, Jeremy Gummeson, Omid Abari, and Kyle Jamieson. mmwall: A reconfigurable metamaterial surface for mmwave networks. In Proceedings ofthe 22nd International Workshop on Mobile Computing Systems and Applications, pages 119–125, 2021.

[24] Kun Woo Cho, Mohammad H Mazaheri, Jeremy Gummeson, Omid Abari, and Kyle Jamieson. {mmWall}: A steerable, transflective metamaterial surface for {NextG}{mmWave} networks. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1647–1665, 2023.

[25] A Eid, J Hester, and M Tentzeris. mm-wave tunnel diode-based rectifier for perpetual iot. In 2020 IEEE International Symposium on Antennas and Propagation and North American Radio Science Meeting, pages 1495–1496. IEEE, 2020.

[26] Aline Eid, Jimmy Hester, and Manos M Tentzeris. A scalable high-gain and large-beamwidth mm-wave harvesting approach for 5g-powered iot. In 2019 IEEE MTT-S International Microwave Symposium (IMS), pages 1309–1312. IEEE, 2019.

[27] Eravant. K-Band Microstrip Patch Array Antenna, 12° x 12°, SAM-2432432212-KF-L1, 2022. Rev 1.4.

[28] Ettus Research. GNURadio. https://www.gnuradio.org/.

[29] Ettus Research. USRP™ X300 and X310, X Series. Available at https://www.ettus.com/wp-content/ uploads/2019/01/X300\_X310\_Spec\_Sheet.pdf.

[30] Ettus Research. WSS016 Antenna With SMA(M), VERT900. Available at https://kb.ettus.com/images/2/2b/ ettus\_research\_vert900\_datasheet.pdf.

[31] Yasaman Ghasempour, Muhammad K Haider, Carlos Cordeiro, Dimitrios Koutsonikolas, and Edward Knightly. Multi-stream beam-training for mmwave mimo networks. In Proceedings of the 24th Annual International Conference on Mobile Computing and Networking, pages 225–239, 2018.

[32] Moinak Ghoshal, Z Jonny Kong, Qiang Xu, Zixiao Lu, Shivang Aggarwal, Imran Khan, Yuanjie Li, Y Charlie Hu, and Dimitrios Koutsonikolas. An in-depth study of uplink performance of 5g mmwave networks. In Proceedings of the ACM SIGCOMM Workshop, pages 29–35, 2022.

[33] Jean-Baptiste Gros, Vladislav Popov, Mikhail A. Odit, Vladimir Lenets, and Geoffroy Lerosey. A reconfig urable intelligent surface at mmwave based on a binary phase tunable metasurface. IEEE Open Journal of the Communications Society, 2:1055–1064, 2021.

[34] Muhammad Kumail Haider, Yasaman Ghasempour, Dimitrios Koutsonikolas, and Edward W Knightly. Listeer: Mmwave beam acquisition and steering by tracking indicator leds on wireless aps. In Proceedings of the 24th Annual International Conference on Mobile Computing and Networking, pages 273–288, 2018.

[35] Haitham Hassanieh, Omid Abari, Michael Rodriguez, Mohammed Abdelghany, Dina Katabi, and Piotr Indyk. Fast millimeter wave beam alignment. In Proceedings of the 2018 Conference of the ACM Special Interest Group on Data Communication, pages 432–445, 2018.

[36] Suraj Jog, Zikun Liu, Antonio Franques, Vimuth Fernando, Haitham Hassanieh, Sergi Abadal, and Josep Torrellas. Millimeter wave wireless network on chip using deep reinforcement learning. In Proceedings ofthe SIGCOMM’20 Poster and Demo Sessions, pages 70–72. 2020.

[37] Suraj Jog, Jiaming Wang, Junfeng Guan, Thomas Moon, Haitham Hassanieh, and Romit Roy Choudhury. {Manyto-Many} beam alignment in millimeter wave networks. In 16th USENIX Symposium on Networked Systems Design and Implementation (NSDI 19), pages 783–800, 2019.

[38] Zerina Kapetanovic, Ali Saffari, Ranveer Chandra, and Joshua R Smith. Glaze: Overlaying occupied spectrum with downlink iot transmissions. Proceedings of the ACM on Interactive, Mobile, Wearable and Ubiquitous Technologies, 3(4):1–21, 2019.

[39] Mirza Golam Kibria, Kien Nguyen, Gabriel Porto Villardi, Kentaro Ishizu, and Fumihide Kojima. Next generation new radio small cell enhancement: Architectural options, functionality and performance aspects. IEEE Wireless Communications, 25(4):120–128, 2018.

[40] Atsutse Kludze and Yasaman Ghasempour. {LeakyScatter}: A {Frequency-Agile} directional backscatter network above 100 {GHz}. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 375–388, 2023.

[41] Lauridsen. An empirical nb-iot power consumption model for battery lifetime estimation. In 2018 IEEE 87th Vehicular Technology Conference (VTC Spring), pages 1–5, 2018.

[42] Haofan Lu, Mohammad Mazaheri, Reza Rezvani, and Omid Abari. A millimeter wave backscatter network for two-way communication and localization. In Proceedings of the ACM SIGCOMM 2023 Conference, pages 49–61, 2023.

[43] Charles Lynch, Ajibayo O Adeyeye, Aline Eid, Jimmy GD Hester, and Manos M Tentzeris. 5g/mmwave fully-passive dual rotman lens-based harmonic mmid for long range microlocalization over wide angular ranges. IEEE Transactions on Microwave Theory and Techniques, 71(1):330–338, 2023.

[44] Charles A Lynch, Ajibayo O Adeyeye, Aline Eid, JGD Hester, and Manos M Tentzeris. 5g/mm-wave next generation rfid systems for future iot applications. In 2021 IEEE International Conference on RFID Technology and Applications (RFID-TA), pages 77–80. IEEE, 2021.

[45] Charles A Lynch, Ajibayo O Adeyeye, Aline Eid, Jimmy Hester, and Manos M Tentzeris. Ultra-long-range dual rotman lenses-based harmonic mmld’s for 5g/mm-wave lot applications. In 2022 IEEE/MTT-S International Microwave Symposium-IMS 2022, pages 32–35. IEEE, 2022.

[46] MACOM. Surface Mount Zero Bias Schottky Diodes, MA4E2200. Available at https://cdn.macom.com/ datasheets/MA4E2200%20Series.pdf, Rev. V10.

[47] Sohrab Madani, Suraj Jog, Jesus O Lacruz, Joerg Widmer, and Haitham Hassanieh. Practical null steering in millimeter wave networks. In 18th USENIX Sympo sium on Networked Systems Design and Implementation (NSDI 21), pages 903–921, 2021.

[48] Saad Mahboob and Rodney G Vaughan. Fiber-fed distributed antenna system in an fpga software defined radio for 5g demonstration. IEEE Transactions on Circuits and Systems II: Express Briefs, 67(2):280–284, 2019.

[49] MathWorks. Matlab 5g toolbox, 2023.

[50] Mohamamd Mazaheri, MohammadSadegh Vafaeinezhad, Mostafa Alizadeh, Mohammad Fakharzadeh, and Safieddin Safavi-Naeini. A low-cost and low-power single bit phased array at ka-band for 5g applications. In 2019 49th European Microwave Conference (EuMC), pages 622–625. IEEE, 2019.

[51] Mohammad H Mazaheri, Soroush Ameli, Ali Abedi, and Omid Abari. A millimeter wave network for billions of things. In Proceedings of the ACM Special Interest Group on Data Communication, pages 174–186. 2019.

[52] Mohammad Hossein Mazaheri, Alex Chen, and Omid Abari. Mmtag: A millimeter wave backscatter network. In Proceedings ofthe 2021 ACM SIGCOMM 2021 Conference, pages 463–474, 2021.

[53] MediaTek. MediaTek M80 5G Modem, 2021.

[54] Microchip. 8-bit PCI and AVR Microcontrollers. https://www.microchip.com/enus/products/microcontrollers-and-microprocessors/8- bit-mcus.

[55] Microchip Technology. 110 <sub>μ</sub>A Selectable Gain Amplifier, MCP6G03, 2006. Available at https: //ww1.microchip.com/downloads/aemDocuments/ documents/OTH/ProductDocuments/DataSheets/ 22004b.pdf.

[56] Microchip Technology. Signal Conditioning 915.0 MHz SAW resonator, TFR915X, 2017. Available at https://www.mouser.kr/datasheet/2/268/ TFR915X-1665563.pdf, V1.2.

[57] Arno Moerman, Joris Van Kerrebrouck, Olivier Caytan, Igor Lima de Paula, Laurens Bogaert, Guy Torfs, Piet Demeester, Hendrik Rogier, and Sam Lemey. Beyond 5g without obstacles: mmwave-over-fiber distributed antenna systems. IEEE Communications Magazine, 60(1):27–33, 2022.

[58] Syed Hassan Raza Naqvi and Pin-Han Ho. Achieving 5g nr mmwave indoor coverage under integrated access backhaul. IEEE Systems Journal, 15(4):5429–5439, 2021.

[59] Syed Hassan Raza Naqvi, Pin Han Ho, and Limei Peng. 5g nr mmwave indoor coverage with massive antenna system. Journal of Communications and Networks, 23(1):1–11, 2021.

[60] Kien Nguyen, Mirza Golam Kibria, Jing Hui, Kentaro Ishizu, and Fumihide Kojima. Minimum latency and optimal traffic partition in 5g small cell networks. In 2018 IEEE 87th Vehicular Technology Conference (VTC Spring), pages 1–5, 2018.

[61] NI. NI-SCOPE, 2023.

[62] Konstantinos Ntontin and Christos Verikoukis. Relayaided outdoor-to-indoor communication in millimeterwave cellular networks. IEEE Systems Journal, 14(2):2473–2484, 2019.

[63] J.G. Proakis and M. Salehi. Fundamentals ofCommunication Systems. Pearson Education, 2013.

[64] Kun Qian, Lulu Yao, Xinyu Zhang, and Tse Nga Ng. Millimirror: 3d printed reflecting surface for millimeterwave coverage expansion. In Proceedings ofthe 28th Annual International Conference on Mobile Computing And Networking, MobiCom ’22, page 15–28, New York, NY, USA, 2022. Association for Computing Machinery.

[65] Qualcomm. Snapdragon X65 5G Modem-RF System Product Brief, 2021.

[66] Qualcomm. Snapdragon X70 5G Modem-RF System Product Brief, 2022.

[67] Qualcomm. Snapdragon X75 5G Modem-RF System Product Brief, 2023.

[68] Elahe Soltanaghaei, Adwait Dongare, Akarsh Prabhakara, Swarun Kumar, Anthony Rowe, and Kamin Whitehouse. Tagfi: Locating ultra-low power wifi tags using unmodified wifi infrastructure. Proceedings of the ACM on Interactive, Mobile, Wearable and Ubiquitous Technologies, 5(1):1–29, 2021.

[69] Xinyun Song, Xudong Bai, and Weiren Zhu. Reconfigurable metasurface for nearly full-range and continuous modulation of reflection, transmission, and absorption. ACS Applied Electronic Materials, 4(3):1225– 1231, 2022.

[70] srsRAN PROJECT. srsRAN. https://www.srslte.com/.

[71] STMicroelectronics. STM8 8-bit MCUs. https://www.st.com/en/microcontrollersmicroprocessors/stm8-8-bit-mcus.html.

[72] Minkyu Sung, Joonyoung Kim, Eon-Sang Kim, Seung-Hyun Cho, Young-Jun Won, Byoung-Chul Lim, Sung-Yeop Pyun, Joon Ki Lee, and Jong Hyun Lee. 5g trial services demonstration: Ifof-based distributed antenna system in 28 ghz millimeter-wave supporting gigabit mobile services. Journal of Lightwave Technology, 37(14):3592–3601, 2019.

[73] Texas Instruments. Analog-to-Digital Converters. https://www.ti.com/ko-kr/data-converters/adccircuit/products.html.

[74] TEXAS INSTRUMENTS. MSP430 microcontrollers. https://www.ti.com/microcontrollers-mcusprocessors/msp430-microcontrollers/overview.html.

[75] Shuncheng Tian, Haixia Liu, and Long Li. Design of 1-bit digital reconfigurable reflective metasurface for beam-scanning. Applied Sciences, 7(9):882, 2017.

[76] Alexander Wolff, Lars Franke, Steffen Klingel, Janis Krieger, Lukas Mueller, Ralf Stemler, and Marco Rahm. Continuous beam steering with a varactor-based reconfigurable intelligent surface in the Ka-band at 31GHz. Journal ofApplied Physics, 134(11):114502, 09 2023.

[77] Li Yan, Xuming Fang, Yuguang Fang, Li Hao, Qing Xue, and Chenren Xu. Kf-lstm based beam tracking for uav-assisted mmwave hsr wireless networks. IEEE Transactions on Vehicular Technology, 71(10):10796– 10807, 2022.

[78] Fei Yang, Fan Xu, Chenxi Liu, Xinyu Yang, Ziqiang Wang, Junwei Wu, and Xiaojian Fu. Two-dimensional beam steering based on compact programmable coding metasurface. Applied Sciences, 12(22), 2022.

[79] Haobo Zhang, Hongliang Zhang, Boya Di, Kaigui Bian, Zhu Han, Chenren Xu, Daqing Zhang, and Lingyang Song. Rss fingerprinting based multi-user outdoor local ization using reconfigurable intelligent surfaces. In 2021 15th International Symposium on Medical Information and Communication Technology (ISMICT), pages 167– 172. IEEE, 2021.

[80] Yongzhao Zhang, Yezhou Wang, Lanqing Yang, Mei Wang, Yi-Chao Chen, Lili Qiu, Yihong Liu, Guangtao Xue, and Jiadi Yu. Acoustic sensing and communication using metasurface. In 20th USENIX Symposium on Networked Systems Design and Implementation (NSDI 23), pages 1359–1374, 2023.

[81] Yutong Zhang, Boya Di, Hongliang Zhang, Jinlong Lin, Chenren Xu, Daqing Zhang, Yonghui Li, and Lingyang Song. Beyond cell-free mimo: Energy efficient reconfigurable intelligent surface aided cell-free mimo communications. IEEE Transactions on Cognitive Communications and Networking, 7(2):412–426, 2021.

![](images/d5ba6b8cf474c3be5317b3795905cd64c2b93a82ce3534d4b1e6d5044afcbd19.jpg)  
(a) NB-IoT downlink frame structure in guardband mode

![](images/12403962c6a3c3c11c82f539fa7adec43f77e1fad337f765894529956322cda4.jpg)  
(b) NB-IoT PHY block diagram  
Figure 28: Emulating NBPU with NB-IoT

## Appendix A. Emulating NBPU

As shown in Figure 28, NBPU is embedded in the NB-IoT downlink data channel, which constitutes an NB-IoT downlink frame. NBPU should be embedded avoiding Narrowband Reference Signal (NRS), subcarriers with fixed phases, in the 5, 6, 12, and 13th symbols of one subframe. By two  <sup>12</sup> = 66 2 harmonics can be controlled, reducing the number of controllable by 68%. NBPU frame with 10 symbols is embedded in the blue box of Figure 28 while the Rx will ignore the 5 and 6th symbols.

The payload bits that can embed NBPU should be found through reverse engineering of the PHY block diagram in Figure 28. In this figure, coded bits Y and modulated bits Y<sup>0</sup> are one-to-one mapping, so its reverse engineering is straightforward. On the other hand, in the 1/3 code rate channel coding, payload bits X cannot generate arbitrary Y since the length of X is shorter than Y which induces a reduced degree of freedom. To solve this problem, the 240 bits of NBPU can be completely reverse-engineered by adding redundancy bits to Y such that X becomes greater than 240 bits. Since the length of payload bits is pre-defined in TS 36.213 [9], we utilize a 256-bit payload, the shortest length among candidates, whose result of PHY block diagram is allocated in 3 subframes.

## Appendix B. Sweeping NBPU Symbol

For equivalent time sampling, NR-Surface samples with 260ns shifted sampling offset every NB-IoT symbol where symbol length is $6 6 . 6 7 \mu \mathrm { s } \simeq 2 5 6 \times 2 6 0 \mathrm { n s }$ . Since the number of symbols transmitted in 20ms is 280 symbols, the accumulated sampling offset after 20ms is (280 − 256 − 1) × 260ns where −1 is for the overflowed sampling offset than symbol length. Thus, after NBPU is transmitted N times (i.e., N × 20ms), NR-Surface samples NBPU with (13 × N mod 256) × 260ns sampling offset. Then, the minimum N is 256 to sweep NBPU with 260ns fully. Considering that NR-Surface transmits 5 NBPU symbols every 20ms, we can achieve a fully swept symbol 5 times faster (i.e., N becomes 60). Then, the corresponding time is $1 . 2 \mathrm { s } \left( = 6 0 \times 2 0 \mathrm { m s } \right)$