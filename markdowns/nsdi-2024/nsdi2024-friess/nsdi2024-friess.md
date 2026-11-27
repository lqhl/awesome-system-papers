![](images/477ef5fa8e8e1066d4569ed3f03792d594a83f902b62f785672f1ee6cad71217.jpg)

# Cloudy with a Chance of Cyberattacks: Dangling Resources Abuse on Cloud Platforms

Jens Frieß, National Research Center for Applied Cybersecurity ATHENE and Technische Universität Darmstadt; Tobias Gattermayer, National Research Center for Applied Cybersecurity ATHENE and Fraunhofer Institute for Secure Information   
Technology SIT; Nethanel Gelernter, IONIX; Haya Schulmann, National Research Center   
for Applied Cybersecurity ATHENE and Goethe-Universität Frankfurt; Michael Waidner, National Research Center for Applied Cybersecurity ATHENE, Technische Universität Darmstadt, and Fraunhofer Institute for Secure Information Technology SIT

https://www.usenix.org/conference/nsdi24/presentation/friess

This paper is included in the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation.

April 16–18, 2024 • Santa Clara, CA, USA 978-1-939133-39-7

Open access to the Proceedings of the 21st USENIX Symposium on Networked Systems Design and Implementation is sponsored by

![](images/24cfb701004ab8d4950bacb50565722b2657ac634a13e7aefb536094deb4efc3.jpg)

# Cloudy with a Chance of Cyberattacks: Dangling Resources Abuse on Cloud Platforms

Jens Frieß<sup>§‡</sup>, Tobias Gattermayer<sup>§\*</sup>, Nethanel Gelernter<sup>⋆</sup>, Haya Schulmann<sup>§†</sup>, and Michael Waidner<sup>§‡\*</sup>

<sup>§</sup>National Research Center for Applied Cybersecurity ATHENE

<sup>\*</sup>Fraunhofer Institute for Secure Information Technology SIT

<sup>‡</sup>Technische Universität Darmstadt <sup>⋆</sup>IONIX <sup>†</sup>Goethe-Universität Frankfurt

## Abstract

Recent works showed that it is feasible to hijack resources on cloud platforms. In such hijacks, attackers can take over released resources that belong to legitimate organizations. It was proposed that adversaries could abuse these resources to carry out attacks against customers of the hijacked services, e.g., through malware distribution. However, to date, no research has confirmed the existence of these attacks.

We identify, for the first time, real-life hijacks of cloud resources. This yields a number of surprising and important insights. First, contrary to previous assumption that attackers primarily target IP addresses, our findings reveal that the type of resource is not the main consideration in a hijack. Attack ers focus on hijacking records that allow them to determine the resource by entering freetext. The costs and overhead of hijacking such records are much lower than those of hijacking IP addresses, which are randomly selected from a large pool.

Second, identifying hijacks poses a substantial challenge. Monitoring resource changes, e.g., changes in content, is insufficient, since such changes could also be legitimate. Retrospective analysis of digital assets to identify hijacks is also arduous due to the immense volume of data involved and the absence of indicators to search for. To address this challenge, we develop a novel approach that involves analyzing data from diverse sources to effectively differentiate between mali cious and legitimate modifications. Our analysis has revealed 20,904 instances of hijacked resources on popular cloud platforms. While some hijacks are short-lived (up to 15 days), <sup>1</sup><sub>3</sub> persist for more than 65 days.

We study how attackers abuse the hijacked resources and find that, in contrast to the threats considered in previous work, the majority of the abuse (75%) is blackhat search engine optimization. We also find fraudulent certificates and stolen cookies. We cluster the abuse resources and abuse content to identify about 1,800 individual attacking infrastructures.

## 1 Introduction

Digital resources form the fabric of modern societies. They provide the fundamental platform for digital services and assets, e.g., for financial services, critical infrastructure, government services. Due to their importance, digital resources pose a lucrative target for attackers. Therefore securing these resources and correctly managing them is crucial for the security of the Internet. Managing resources requires not only creating and configuring them, but also releasing them correctly after they are no longer required. Previous work [12] showed that when organizations release resources of services that are no longer needed, they often do not purge the infrastructure that was set up for them, creating dangling resources.

Dangling records. Previous work [1, 3, 12, 16, 18] studied the threat introduced by dangling records, i.e., Domain Name System (DNS) records that point to resources that were released. The concept of dangling records is related to dangling pointers in programming, which occur when a variable’s memory is deallocated. Similarly, DNS records become dangling when domain owners forget to purge the records. For example: a domain owner does not remove a mapping foo.com A 1.2.3.4 of service foo.com to a cloud IP address 1.2.3.4 from the authoritative DNS server after the resource at 1.2.3.4 is discontinued and released. Adversaries, which succeed in taking over the released resources that are pointed to by the existing DNS record, can launch attacks against clients that attempt to access the domain. In our example, if an adversary can take over 1.2.3.4 it can obtain control over all the records that point to that IP address, since all requests to foo.com are sent to the adversary. The attack does not require any extensive capabilities. All that it requires is some way of collecting domain names (e.g., via passiveDNS or Certificate Transparency), checking if the resource is hosted in the cloud and is reachable, and if not, registering the resource through an account with the cloud provider.

Research finds multiple dangling records. In 2016 [12] analyzed dangling records on cloud and other platforms and the threat that they create for hijacking domains. [12] found 467 dangling records in top 10K Alexa domains and 52 .edu domains. A follow-up study [3] extended the methodology of [12] for identifying dangling records on cloud platforms and identified over 700,000 dangling DNS records. [16] improved the subdomain enumeration of [12] and discovered exploitable vulnerabilities in 887 domains. [1] studied the risk of stale NS records finding 628 hijackable domains. Recently [18] developed a hostingChecker, eventually finding 10K vulnerable subdomains. Although dangling records and their threat have been extensively studied in previous work, no research has provided evidence that dangling records are abused for attacks and demonstrated real-life abuses.

We study real-life abuse of dangling records. The most remarkable result of our work is the first evidence and analysis of actual, real-life attacks that abuse dangling DNS records. Detecting real-life abuses is hard. The fundamental challenge is detecting malicious vs. legitimate changes in resources. We find that the hijacked resources often do not stand out and even have valid (yet fraudulent) certificates. Approaches that look for changes in the infrastructure or in the content do not work, since changes are often legitimate and happen not only in abused resources. In addition, the huge data volumes involved and lack of known indicators make finding abuses equivalent to looking for a needle in a haystack. We show that the key to finding real-life abuses is a combination of longitudinal data analysis from multiple sources with clustering of changes according to similarities and manual keyword derivation. Applying this approach we derive indicators which enable detection of real-life hijacks. Our longitudinal study of abuses in 12 cloud platforms identified 20904 hijacks that hosted malicious content. We detect hijacked domains in 219 Top Level Domains (TLDs) and abuses on popular clouds.

Selection of hijacked resources is financially motivated. Previous work measuring dangling records on cloud platforms looked for released IP addresses that were still pointed to by DNS records. In our study we surprisingly find no IP takeovers among real-life abuses of dangling records. The analysis of the abuse cases in our longitudinal dataset shows that the selection of resources by attackers is financially motivated: attackers target dangling resources which can be easily and cost-effectively taken over. These requirements do not apply to IP addresses on popular cloud platforms. Therefore, although the threat of IP address take-over considered in previous work is real, we find that attackers target different resources than previously assumed. We characterize the resources abused by real-life adversaries and explain which factors make them lucrative targets.

We also show that, surprisingly, the most popular abuse of the hijacked resources (75%) is blackhat Search Engine Optimization (SEO), rather than, e.g., malware distribution, as suggested previously [16].

Definition: hijacks & abuse. We use the term "hijack" to refer to the appropriation of a (sub)domain name through the re-registration of a released cloud resource pointed to by a dangling DNS record. We use the term “abuse" to refer to the subsequent use of such a resource for malicious purposes, such as blackhat SEO, clickjacking, phishing, etc. Our definition therefore falls into the type 2 and 3 categories of

DNS abuse, defined by [4], and subsumes their definitions of “malicious conduct", “abusive activity", “DNS abuse" and “DNS misuse". We refer to “blackhat SEO” as “SEO", unless being specifically discussed in the context of regular SEO.

Ethics and notifications. We initiated a notification campaign and already notified more than 300 organizations of the abuse we found in their resources, which already confirmed the hijacks. Large-scale vulnerability studies pose risks and therefore such research, e.g., [2, 5–8, 10, 13, 17], explicitly takes ethics of scans and collected data into account. Due to the sensitive nature of our findings we also take extensive measures to ensure the security of the organizations studied in this work. In our study and data collection we follow the ethical guidelines for network measurements [7, 14], which were also approved by the ethics committee (IRB) in our organization. By following these guidelines we ensure that the equipment of target organizations and cloud platforms is not affected or overloaded, and that the organizations’ private data is not compromised. In addition, we conducted a privacy impact assessment with our legal department, which allowed us to conduct the study. For each organization in our dataset we send at most two HTTP requests per Fully Qualified Domain Name (FQDN) to check an abuse: the first request is for the page itself, and if we cannot establish an abuse with confidence, we send another request for the sitemap. We repeat this data collection on a weekly basis.

Contributions. We develop a methodology and use it to find and analyze real-life abuse of dangling records.

▷ Longitudinal comprehensive dataset. We collect a longitudinal dataset of (sub)domains pointing to deallocated cloud assets, which started with 1,508,273 records and after three years grew to 3,101,992 records.

▷ Methodology to detect abuses. We develop the first methodology that identifies abuse of dangling records. Key to finding abuses are longitudinal data collection from multiple sources and a novel analysis methodology. In our dataset we find 20,904 cases of abused dangling records that belong to organizations in multiple sectors.

▷ Attackers prefer cheap and easy hijacks. [3] showed it was possible to take over cloud IP addresses pointed to by dangling DNS records. We find that adversaries avoid IP addresses, which are typically randomly allocated from a large pool, and instead target cheap and easy-to-take-over resources.

▷ Attacker capabilities. We show that the abuse that the attacker can launch against the clients of the victim domains is a function of the dangling resource that the attacker takes over. We develop a model of the attacker capabilities as a function of the dangling resource, extending [16] which only focused on the configuration in the legitimate service.

▷ Characterization ofabuses. We find that the main abuse (75%) is SEO. The attackers mostly target domains with established reputation to increase the ranking of their malicious content by search engines. We also identify cookie stealing attacks, fraudulent certificates and malware distribution - and we analyze these attacks. Overall, we find that the hacking groups successfully attacked 31% of the Fortune 500 companies and 25.4% of the Global 500 companies, some over long periods of time. Many of the victim organizations were abused more than once, with one even suffering abuse across more than 100 different subdomains.

▷ Methodology to detect vulnerability to cookie theft. We develop the first method which enables IT staff to automatically and easily check their own (sub)domain setup for vulnerability to cookie theft, should one of them be hijacked. Using this method we perform a large-scale study of top 10K Alexa domains, finding 65% of domains to be vulnerable to cookie theft and 23% to theft of authentication cookies.

▷ Characterization ofattackers. We develop a methodology for clustering attackers into groups, using content and metadata on the abuse sites and the infrastructure of the attackers. We identify 1,800 individual attackers infrastructures.

Organization. We review related work in Section 2. In Section 3.1 we develop a methodology for collecting hijacks. In Section 4 we characterize hijacked resources and in Section 5 analyze the abuse deployed on hijacked resources. In Section 6 we develop methods to cluster the abuse by attacker infrastructure and conclude in Section 7.

## 2 Related Work

The threat of hijacking domains by taking over released resources, pointed to by dangling (stale) DNS records, was considered in previous work [3, 12, 16, 18]. The idea is that the attacker attempts to get assigned a recently released resource, therefore taking over the domain which points to that resource. [12] showed that it was practical for an attacker to obtain the desired IP address from the cloud pool by repeatedly allocating and releasing IP addresses. The authors scanned cloud IP addresses to find dangling DNS records from their dataset of domains using Zmap [7] and found hundreds of dangling records on cloud platforms and on top 10K Alexa domains. [3] extended the dataset of [12] and collected 130M domains that point to IP addresses in cloud platforms. [3] found that over 700,000 domains point to cloud IP addresses that were free and hence vulnerable to domain takeover attacks. [3] also estimated that it would be economically practical for attackers to obtain a target IP address from the cloud pool. [16] further improved the subdomain enumeration and their analysis of deprovisioned cloud instances yielded 13,532 potentially vulnerable domains with dangling records. [1] analyzed dangling NS records and found 628 hijackable domains. Recently, [18] developed an automated framework for detecting dangling records by reconstructing DNS resolution chains and found 10K subdomains among the top 1M Tranco domains with dangling records. Our research augments the previous work in the following aspects:

Targeted dangling records. While [16] suggested that the likelihood of a domain being vulnerable is directly related to the number of subdomains it has, we show that the ease of taking over the dangling DNS record and the reputation of the target domain define the likelihood of an attack.

Analysis ofthe attack surface. To measure the prevalence of the dangling records previous work sent liveness probes to IP addresses in cloud IP ranges to determine if the IP addresses were allocated and in use. [12] checked TCP ports 80 and 443 and TCP/UDP port 53, [3] sent ICMP pings and TCP/UDP requests to 36 common TCP/UDP ports, and [16] scanned 148 TCP/UDP ports. Records that pointed to IP addresses that did not respond on any ports were classified as dangling.

Due to virtual hosting, TCP/UDP and ICMP pings do not accurately reflect the availability of a (web)service. Reaching a virtually hosted service requires connecting on the application layer, rather than the transport layer, in order to traverse the forwarding logic in the webserver. To illustrate this we compare ICMP, TCP and HTTP requests using our dataset of cloud-hosted, hijacked domains. Using ICMP pings we receive responses from 72% of the domains in the cloud. On TCP ports 80/443 we receive responses from 93% of the domains. An HTTP request to the respective FQDN results in 89% responsive domains. The results indicate that ICMP pings tend to overestimate unresponsiveness, and therefore vulnerability of services by around 20%, whereas TCP pings tend to underestimate by around 4%, compared to HTTP requests to the actual FQDNs. Therefore, to accurately check domain liveness we download HTML files via HTTP/S from the services rather than simply probing the ports on the target servers, therefore capturing the availability of each individual FQDN, regardless of virtual hosting.

Abuse of dangling records. In contrast to previous work that measured the prevalence of dangling records, in our work we identify and analyze real-life abuse of the dangling records. We analyze the resources that the attackers take over, characterize the target domains and the abuses of the dangling resources for attacks. Previous work proposed that dangling records could be exploited for stealing cookies, issuing fraud ulent certificates, loading malware or authentication bypass. In our work we show that the most common abuse of dangling records is for SEO, which was not considered in prior work.

## 3 Collection of Abused Resources

In January 2020 we started monitoring 1.5 million cloud assets in use by large organizations. After a couple of months we noticed that, after a time period of being inactive, domains of large organizations became active again. However, all those pages that became active after a period of inactivity, shared something in common: they had similar error pages, in different languages, reporting that the website was under maintenance; an interested reader is referred to Figure 23 in the Appendix for one such example in English on a Fortune 500 company domain. Further analysis of these domains revealed that behind the web pages with the error messages were thousands of other pages. In all those cases the hackers gained control over the domains by taking over abandoned resources on cloud platforms. We identified such abuse patterns in hundreds of domains, belonging to governments, universities and enterprises worldwide. Periodically adding more organizations to our list, we were identifying more hijacked domains. In June 2020 we were already tracking more than two million domains, over multiple cloud assets, most of them in Azure and AWS (see Table 2 for full list of asset types). In this section we describe our three-year data collection methodology and the resulting dataset of assets. An overview of this collection process is shown in the top left (blue) of Figure 25. This data forms the basis for the analyses, shown in the top right (green), which are covered in Sections 4, 5 and 6.

Algorithm 1 Collection of Cloud-pointing FQDNs.   
1: function COLLECT\_FQDNS(fqdns, cloud\_suffixes, cloud\_IPs)   
2: fqdns\_to\_analyze ← { }   
3: for f qdn in f qdns do   
4: A\_results, CNAME\_results ← DNS\_A\_query(f qdn)   
5: for CNAME in CNAME\_results do   
6: if CNAME.ends\_with\_any(cloud\_suffixes) then   
7: f qdns\_to\_analyze.add(f qdn)   
8: end if   
9: end for   
10: for IP in A\_results do   
11: if IP in cloud\_IPs then   
12: fqdns\_to\_analyze.add(fqdn)   
13: end if   
14: end for   
15: end for   
16: return f qdns\_to\_analyze   
17: end function

## 3.1 Dataset

Our initial search space contains domains across a number of sectors: a list of 2M government domains<sup>1</sup>, Fortune 1000<sup>2</sup> and Global 500 enterprise domains<sup>3</sup>, and 1M-top Alexa domains<sup>4</sup>. We also use a list of 9,933 university domains<sup>5</sup>. These domains serve as candidates for finding potential hijacks. We do not sanitize these further, as inaccessible domains are automatically removed as part of our search methodology. Using the FarSight passive DNS service, with global sources across all continents, we also discover all subdomains observed for these domains. From this initial list of known high-profile (sub)domains we determine the subset that points to cloud assets, resulting in a list of 1,508,273 (sub)domains, which constitutes the dataset we study in this work.

The pseudocode of our methodology is described in Algorithm 1. We select domains and subdomains that have a CNAME DNS record referencing an FQDN with a known cloud suffix (e.g., \*.azurewebsites.net, \*.amazonaws.com); we provide a list of the known cloud suffixes relevant for our research in Appendix A.1. For domains without CNAMEs we check if one of its IPs falls within a subnet used for cloud hosting. This is often the case with domains hosted on AWS S3 buckets or dedicated VM servers, which refer to these servers using A records rather than CNAME. Subnet information is published by the cloud providers (see Appendix A.1). By downloading these regulary we ensure that we are using up-to-date information.

![](images/b508f17352b4da54cea47191dca22a343ff5862c32b8cbad862a8413f79606fe.jpg)  
Figure 1: Monitored vs. hijacked cloud-hosted domains over time.

Over the 3 year period, we kept updating the list by consuming a commercial feed of FQDNs for the enterprises in our dataset (in Section 3.1). Within that time, we filtered through more than 87,000,000 non-NXDOMAIN (i.e., with at least one DNS record) domains and subdomains, resulting in a doubling of our initial list to 3,101,992 monitored FQDNs. Figure 1 shows this monthly increase of monitored cloud-hosted FQDNs, overlayed with the cumulative number of abuses seen until that time. We collected the data and monitored the changes in DNS records and in HTML files for over 3 years.

## 3.2 Detection of Abused Domains

Finding abuses is hard, hence it is not surprising that so far no analysis of dangling records has found actual abuses. The main problem is that changes in DNS records and websites are often legitimate, and without knowing what malicious content to look for, finding abuse is virtually impossible. To determine whether assets were abused, we track changes of site content. To accomplish this we take regular samples of each site, downloading the index HTML as well as the sitemap stored in a database. By comparing these snapshots, including changes to DNS, HTTP response, sitemap (e.g., size changes of 100KB), language changes, and keywords, differences can be detected. The components in our analysis are illustrated in Appendix, Figure 25).

Signatures. Having identified content changes in groups of assets within a short time frame, we manually inspect the new content to ensure no false positives when notifying affected organizations. We then create signatures by automatically extracting keywords from the index page and other pages, as well as sitemap features, JavaScript and other loaded objects. We validate that these are shared across multiple abuse pages and finally test these against a large dataset of benign assets to ensure they do not yield false positives; those that do are discarded. The benign assets are also assembled from Alexa websites, Fortune 500 sites and university sites, ensuring cross-sector representation, and verified to not contain malicious content. Once created, these signatures can be used to detect similar malicious changes on other domains we monitor. Examples of the signatures we create include:

(1) index page includes "Comming soon ..."   
//"Comming" is written with a typo instead of "Coming".   
(2) index page refers to 3 other pages in a specific   
structure; the referred pages are written to create a   
new window on each click.   
(3) loading a particular "popunder.js" script   
(4) sitemap with several thousand pages (> 5 MB);   
each page is structured similarly; consistent random name   
generation   
(5) New sitemap or 100KB increase in sitemap size.   
(6) Language change.   
(7) Keywords related to content uploaded by the attackers

We validated the changes manually on the abused assets. Figure 2 shows what percentage of domains in our dataset match different types of indicators or combinations thereof. For example, some domains (30.2%) can be identified with just keywords (such as those shown in Table 5), whereas others (10.1%) require using keywords as well as attacker infrastructure-related indicators, such as hyperlinks or scripts and images loaded from other domains, as differentiating features. If the required features are present on the site, the signature matches and the domain is classified as abused.

In our analysis we find that the page contents, i.e., keywords, are the most telling indicators of abused assets, whereas infrastructure-related indicators are only useful in combination with keywords or sitemap features. Looking at the sitemap and keywords in combination is the most effective, identifying an additional 36.1% of abused assets in our dataset, compared to just keywords.

![](images/2ab3453058fac0ffffe6cd6f664d9030c5a9c86ad4e1e531ba59cd01318b8f9e.jpg)  
Figure 2: % of detected hijacks with extracted signatures by type.

![](images/25a67cb4f022fee500a2b7b6a1d7c9c904e1fce471ee33b558b8646dc142cae5.jpg)  
Figure 3: Content classification on hijacked domains.

Keywords. We extracted 56,946 keywords with an average keyword count of 2.72 to classify index HTML files as abused. Table 1 shows the top keywords found, with gambling and adult content as the major sources. Figure 3 shows the full distribution of topics found based on keywords. We list the most popular keywords in the Appendix, Figure 29.

<table><tr><td>#</td><td>Keyword</td><td>Count</td><td>#</td><td>Keyword</td><td>Count</td></tr><tr><td></td><td>HTML Snippet</td><td>4615</td><td>2</td><td>HTML Snippet</td><td>4288</td></tr><tr><td>3</td><td>HTML Snippet</td><td>4199</td><td>4</td><td>sex</td><td>3257</td></tr><tr><td>5</td><td>daftar (list)</td><td>2930</td><td>6</td><td>porn</td><td>2786</td></tr><tr><td>7</td><td>situs judi (gambling sites)</td><td>2611</td><td>8</td><td>HTML Snippet</td><td>2193</td></tr><tr><td>9</td><td>gacor (hot streak)</td><td>2048</td><td>10</td><td>[jJudi slot online (gambling online)</td><td>1892</td></tr><tr><td>11</td><td>situs slot (slot/gambling sites)</td><td>1880</td><td>12</td><td>slot gacor (hot slot machine)</td><td>1564</td></tr></table>

Table 1: Top 12 keywords for index.html classification.

Abuse dataset. After 3 years of monitoring, we detect 17,698 unique, abused FQDNs (where 1,565 are Second-Level Domains (SLDs), Figure 5) across 11,924 unique SLDs and 218 affected TLDs (see Appendix Table 6 for top 12). These abused domain names point to 15,248 unique CNAMEs (11,654 unique IP addresses). This dataset forms the basis for our subsequent analyses. We notified > 300 affected organizations, which confirmed the abuse.

![](images/17408de7fc8c87daf3a2648dd5a9470fbcf3e39f5008139c98163e44ea355b86.jpg)  
Figure 6: HTML Files uploaded to each abused site

The Tranco list is a research-focused ranking of the top websites based on their popularity and stability over time [11]. We find 7,049 of 17,698 (39.8%) unique hijacked FQDNs on SLDs included in the Tranco domain list. On average, every tranco-ranked SLD has 2 (1.89) hijacked subdomains. The rank and corresponding unique hijacked subdomain count are illustrated in Figure 4.

![](images/db7e7364376404a69b6470a3c17c4bf3e5b640b19f14773a8be206cc40fd8e55.jpg)  
Figure 4: Rank of SLDs and associated hijacked subdomain counts.

![](images/798ed88e17ae78a6dcd424bc1c57c3dcffb58175c0f99e7bdd8f1062bd9b6fe4.jpg)  
Figure 5: Abused second level domains and sub-domains.

Abuse data volume. We collected 54,325 index HTML files classified as abused content with an average file size of 52.4kB, some of them for the same assets (with changes made by the hackers). We also collected 15,482 sitemaps and analyzed them for the quantity of total malicious HTML content uploaded. Figure 6 shows a histogram of the number of HTML files uploaded, grouped into bins of 5,000. The number of files ranges from 2 to 144,349 HTML files per site, with the clear majority of sites containing many thousands of pages. Abusers uploaded a total of nearly 500M (492,489,492) files with an estimated size of 24TB (25,806,449,380.8kB) and an average of 31,810 HTML files per site.

Ruling out benign changes. There are cases in which changes in content can be legitimate, e.g., changes in parked domains, that display commercial HTML content that changes collectively over time. To rule out legitimate changes applied by registrars that manage multiple domains, we analyze information of the registrars and the owners of the domains. Specifically, we check that clusters of domains with identical changes in content, have different owners and registrars.

To do this we aggregate domains into clusters based on the keywords extracted from their web pages. Identical keyword lists indicate the same page content. By matching the second level domains to their respective registrars, we determine the set of unique registrars for each cluster of domains with the same content-changes. We then plot the percentage of these clusters, with at least two domains, by the number of unique registrars observed. This is shown in Figure 10.

![](images/7025b7cd2218b09a82bbf085d377166b16831cd0862d88303c2ca0694d7720cb.jpg)  
Figure 7: Abuse in top 1M Tranco Domains.

![](images/08128413c0a9d7c61ff08497e11c06cba11d93d2267eb07a6104d42b4edec88c.jpg)  
Figure 8: Abuse in Fortune 500 companies.

![](images/392bf2ecacec6dd1e1e2d55ae3b59477de36002bb4601a1d955773911793d198.jpg)  
Figure 9: Abuse in QS-ranked universities.

Our analysis yielded that in 89% of the cases, where the same change is detected on at least 2 domains, these changes span 2 or more different registrars and owners. In 33% of cases, the changes occur across domains owned by 4 or more registrars; see distribution in Figure 10. This result demon strates that identical changes in clusters of domains are not made by the registrars, since the domains typically have different registrars.

![](images/d7ba56312e277e4f4a8ab440750d09007bf2ab6d8e6534587fd5f776ea05c4dd.jpg)  
Figure 10: % abuse clusters (grouped by keywords) spanning ≥ X registrars.

## 4 Analysis of Abused Resources

We describe resources of organizations that were abused and identify which cloud platforms host abused resources. To confirm a hijack we have downloaded and manually examined malicious content on hijacked domains. The fact that the same content is seen across unrelated, independent domains and that the content is unrelated to the topics of these domains provides an evidence of abuse by a third party. We also analyzed abuse showing that the content hosted on those hijacked resources are malicious in Section 5.

## 4.1 Abused Organisations

Popular domains. Among the abused domains we find 8,432 popular websites from the Tranco list [15] (top 25 shown in Figure 7).

Enterprises. We find abuse in 31% of the Fortune 500 companies<sup>2</sup> and 25.4% of the Global 500 companies. Comparing these two lists suggests that the attackers focused on Western countries. The 25 highest-ranking Fortune 500 enterprises abused are shown in Figure 8. Many of the companies were abused more than once, hosting fraudulent content on more than one subdomain at some point in time. Figure 12 shows that the Industrial, Energy and Motor Vehicle sectors have the highest volume of hijacks, but overall the abuse is widespread rather than localized to any one sector.

Universities. We find hijacks of university domains worldwide<sup>5</sup> (top 25 shown in Figure 9). Between May 2020 and 2023 we found 264 abused subdomains in universities globally. University domains have good reputations and are therefore a desirable target for promoting fraudulent content.

![](images/2ea2f2f5392a996162d1151b6493ca3980eebef42419cc64044e9c7d67d79578.jpg)

![](images/8b2bb15d6171c570e25b251a1772cc7c69862750fa07fd096155bbb5f1f25ffb.jpg)  
Figure 11: Cloud resources.  
Figure 12: Abused content by sector.

## 4.2 Abused Providers & Resource Types

Hackers exploit a variety of cloud platforms to claim dangling records. The different services provided by each platform can be determined by the respective cloud domain suffix. Figure 11 and Table 2 show, that Microsoft Azure Cloud services are hosting more than half of the content, followed by AWS S3 static hosting and AWS Elastic Beanstalk, which together make up <sup>1</sup><sub>3</sub> . All other cloud providers only account for small fractions. A 2016 study showed substantially fewer dangling records pointing to Azure than AWS [12].

<table><tr><td>Cloud Resource</td><td># Monitored</td><td># Abuses</td><td>% Abuses</td></tr><tr><td>Azure Web Application</td><td>690,779</td><td>8,347</td><td>1.21</td></tr><tr><td>Azure VM</td><td>565,684</td><td>983</td><td>0.17</td></tr><tr><td>Azure Blob</td><td>20,389</td><td></td><td></td></tr><tr><td>AWS Elasticbeanstalk</td><td>138,523</td><td>668</td><td>0.48</td></tr><tr><td>Azure Traffic Manager</td><td>140,183</td><td>2,980</td><td>0.21</td></tr><tr><td>Azure Cloud Service</td><td>299,494</td><td>1,060</td><td>0.35</td></tr><tr><td>Azure API</td><td>17,100</td><td></td><td></td></tr><tr><td>Azure FrontDoor</td><td>14,183</td><td></td><td></td></tr><tr><td>Heroku App</td><td>30,532</td><td>146</td><td>0.48</td></tr><tr><td>Azure CDN</td><td>37,360</td><td>461</td><td>1.23</td></tr><tr><td>Azure Service Bus</td><td>10,152</td><td></td><td></td></tr><tr><td>AWS S3</td><td>1,137,613</td><td>5,876</td><td>0.52</td></tr></table>

Table 2: Abused cloud services among domains monitored.

## 4.3 The Problem of User-Nameable Resources

We find that the common denominator among the hijacks is user-nameable resources. As shown in Table 3, all hijacks we discovered exploited cloud resources that allow free choice of a text-based identifier (blue in Figure 13), enabling easy

![](images/480d53172e4e9dc1e80a8eaab72064f3b3145f0a71bbf7c464356014e0a3f98c.jpg)  
Figure 13: Hijack types: dashed lines are released resources an attacker could re-register to take over the routing and/or content of hijackable.com.

re-registration by an attacker.

CNAMEs & internal routing. Such user-chosen names are found at the DNS-level and the virtual hosting-level to route requests to the appropriate resource. At the DNS-level, these names are used in resource’s domain, auto-generated by the cloud provider to resolve to the resource’s IP address. For example, choosing the name example for an Azure website results in the subdomain example.azurewebsites.net being generated, resolving to the IP of one of the Azure servers. The server also configures its virtual hosting layer to route incoming requests for example.azurewebsites.net to the example resource (Figure 14).

Cloud providers typically also allow configuration of custom domains as aliases, so that incoming requests for, e.g., example.com, are also directed to the example resource. The customer can then conveniently set up a CNAME record directing example.com to example.azurewebsites.net, allowing the example resource to be resolved through example.com at the DNS level.

Deterministic re-registration. However, this system poses two problems. First, the resource name chosen by the legitimate user is publicly visible through the DNS record of the auto-generated CNAME. Second, this resource name can be re-registered by an attacker. An attacker who has found a DNS record pointing at example.azurewebsites.net can check if the example resource still exists and, if not, register this specific resource. As long as the CNAME record linking example.com to example.azurewebsites.net is never purged, requests for example.com (and any other domain in a CNAME chain to example.azurewebsites.net) will be hijacked by the attacker.

Randomized identifiers. One effective mitigation of these hijacks is to randomly generate the resource names, because then an attacker is not able to deterministically replicate a target resource. This would maintain the convenience of linking custom domains to the resource through a CNAME record, but provide comparable security to the random IP assignment used for cloud servers with dedicated public IPs.

Cloud resources with dedicated IP addresses are assigned their IP at random from a pool available to the cloud provider (red in Figure 13). Similarly, cloud providers who offer DNS hosting distribute user-created DNS zones randomly across a range of nameservers (purple in Figure 13). When a dangling A or NS record, respectively, points at the IP of such a resource, attackers must register a similar resource repeatedly in the hope of being assigned the desired IP.

![](images/3e92d22fd981208fcb0db65f75718da3c7eb5a7e4171730fa994f49ee75b679b.jpg)  
Figure 14: User-nameable resource informs CNAME and internal routing.

<table><tr><td>Provider</td><td>Configurable Sub domain name</td><td colspan="2"></td><td>Function</td><td>Record</td><td>Abuses</td></tr><tr><td>Azure</td><td></td><td colspan="2">[freetext].azurewebsites.net</td><td>Web App</td><td>CNAME</td><td>6,288</td></tr><tr><td>Azure</td><td></td><td colspan="2">[freetext].trafficmanager.net</td><td>Traffic Router</td><td>CNAME</td><td>1,468</td></tr><tr><td>Azure</td><td></td><td colspan="2">[freetext].cloudapp.net (legacy naming)</td><td>VM</td><td>CNAME</td><td>1,037</td></tr><tr><td>Azure</td><td>[freetext].</td><td colspan="2">].azureedge.net</td><td>CDN</td><td>CNAME</td><td>830</td></tr><tr><td>Azure</td><td>[freetext]</td><td colspan="2">j.REGIOÑ.cloudapp.azure.com</td><td>VM</td><td>CNAME</td><td>928</td></tr><tr><td>Azure</td><td></td><td colspan="2">[freetext].sip.azurewebsites.windows.net</td><td>Web App</td><td>CNAME</td><td>223</td></tr><tr><td>AWS</td><td></td><td colspan="2">[freetext].s3-website.REGION.amazonaws.com</td><td>Static Hosting</td><td>CNAME</td><td>2,227</td></tr><tr><td>AWS</td><td></td><td colspan="2">[freetext].REGION.elasticbeanstalk.com</td><td>Orchestration</td><td>CNAME</td><td>555</td></tr><tr><td>Heroku</td><td></td><td colspan="2">[freetext].herokuapp.com</td><td>Web App</td><td>CNAME</td><td>139</td></tr><tr><td>Pantheon</td><td></td><td colspan="2">[test-T dev- live-] [[freetext].pantheonsite.io</td><td>CMS</td><td>CNAME</td><td>50</td></tr><tr><td>Netlify</td><td></td><td colspan="2">[freetext].netlify.app</td><td>Web App</td><td>CNAME</td><td>14</td></tr></table>

Table 3: Abused resources on cloud platforms with free text entry.

Previous work [3, 12] showed strategies to do this effectively, but it is still a probabilistic technique, which, according to our data, attackers do not pursue. Since our collection methodology (see Algorithm 1) also takes A records pointing to cloud IPs into account, such takeovers of specific IPs would also be captured in our dataset. However, we find no instances of such takeovers in our dataset, suggesting that it is not worth the effort compared to the deterministic approach possible with user-nameable resources. This is further underlined by the absence of abused Google Cloud-hosted domains, which are assigned a random subdomain, allowing no user input.

## 4.4 Abuse Duration

We calculate the approximate lifespan of the abused domains as the difference between the timestamp of the first HTML sample that is recognized as abused and the timestamp of the DNS record that is eventually created by the domain owner to correct the dangling vulnerability. Figure 15 shows the lifespan distribution of the domains in our dataset. A large number of abused domain names are removed within 15 days. At the same time, more than 1 of the domains last longer than 65 days, some more than a year. This gives the attacker time to monetize content by exploiting the reputation of the abused domains. Figure 16 illustrates for each domain the time frame that it was hijacked as a horizontal line from start to end date. The domains are sorted by start date. We see an initial period of hijacks in 2020, followed by a period of relative inactivity in early 2021, and finally a ramping up of activity throughout late 2021, 2022 and 2023. The number of concurrently hijacked domains continuously increases in this period, indicating a growing problem.

## 5 Characterization of Abuse

In this section we first explain how the attacks with hijacked resources depend on the type of dangling resource that the attacker took over. We then report on different types of attacks we identified that have been launched from the hijacked domains in our dataset. These include SEO, malware distribution, cookie theft and fraudulent certificates.

![](images/1caab103f2ff6b466742652bb041a78330285cb65ae65457f05a11a2b582948f.jpg)  
Figure 15: Hijack duration in days.

![](images/d4ecf7a3e551d9c2d52e74fbd61bce4cf9ade05e399f33f56289698c5b49e448.jpg)  
Figure 16: Hijack time frames.

## 5.1 Abuse Depends on Hijacked Resource

The capabilities of the adversary are dictated by the type of cloud resource used in the hijack (Table 4).

![](images/78e120d96241d64086b0ceb1183f6a81559691775828fa303a9f699e08a3dfca.jpg)  
Figure 17: Attacker capabilities based on cloud resource - red indicates attacker-controlled resources, blue indicates hosting-provided resources.

With a dedicated server resource the attacker can host a full webserver (shown in Figure 17 on the right). With other resources the hosting provider may host multiple domains on a single logical webserver through virtual hosting and route to the appropriate resource by domain name. Storage resources such as AWS S3 or Content Management Systems (CMS) such as Pantheon allow control only of static content, which is read and returned by the provider’s webserver (Figure 17, left), whereas with traffic management and web applications the provider’s server forwards requests to a specified endpoint, where the requests can be processed in full (Figure 17, center).

In the context of cookie stealing, control of the webserver (Figure 17, center & right) affords the attacker both access to cookies in headers and those available via javascript, thus allowing access to all cookies, whereas control of just the content (Figure 17, left) only enables access to cookies accessible via javascript<sup>6</sup>, in other words, cookies without the HttpOnly flag. The former also affords the https capability, required to access cookies with the Secure flag enabled, whereas the latter scenario does not necessarily afford this capability for the hijacked domain. [16] characterized the limitations that configurations on the victim webserver impose on attacks, e.g., the impact of HttpOnly and Secure flags in cookies or that bypassing CSP requires only file and html capabilities, while abuse of CORS, postMessage and domain relaxation also requires the javascript capability. In our model we show that all of these are possible from static hosting resources. However, depending on the configuration of the target, https may be necessary, which generally requires full webserver access to configure a certificate<sup>7</sup>. In addition to the configuration of related domains (shown by [16]), the type of attacks that can be launched with a hijacked domain are also a function of the cloud resource that the attacker controls.

<table><tr><td rowspan=1 colspan=1>Resource</td><td rowspan=1 colspan=1>Function</td><td rowspan=1 colspan=1>Access</td><td rowspan=1 colspan=1>Capabilities</td></tr><tr><td rowspan=1 colspan=1>AWS S3</td><td rowspan=1 colspan=1>Storage</td><td rowspan=2 colspan=1>Static Content</td><td rowspan=2 colspan=1>file, content,html, javascript²</td></tr><tr><td rowspan=1 colspan=1>Pantheon Site</td><td rowspan=1 colspan=1>CMS</td></tr><tr><td rowspan=1 colspan=1>Netlify</td><td rowspan=4 colspan=1>Web App</td><td rowspan=8 colspan=1>Full Webserver</td><td rowspan=8 colspan=1>file, content,html, javascript,headers, https</td></tr><tr><td rowspan=1 colspan=1>Heroku</td></tr><tr><td rowspan=1 colspan=1>AWS Elastic Beanstalk</td></tr><tr><td rowspan=1 colspan=1>Azure Web Application</td></tr><tr><td rowspan=1 colspan=1>Azure CDN</td><td rowspan=3 colspan=1>CDN &amp;Load Balancing</td></tr><tr><td rowspan=1 colspan=1>Azure Load Balancer</td></tr><tr><td rowspan=1 colspan=1>Cloudflare</td></tr><tr><td rowspan=1 colspan=1>Azure VM</td><td rowspan=1 colspan=1>Server</td></tr></table>

Table 4: Attacker capabilities based on cloud resource

## 5.2 Generating Traffic

We find that the main abuse of hijacked, dangling resources is to generate traffic to adversarial services. The attackers exploit the reputation of the hijacked domains to generate page impressions to the content they control to earn money. Once they control the content, sources of income are either advertisements displayed directly on the websites hosted on the hijacked domains or referral (click-through) to another site, where they earn a small amount for each page impression, a higher amount for account registration (Figure 24 in Appendix) and even more for money spent.

Attackers use different techniques to generate traffic and increase the click-through rate to the target site that pays for the traffic. Next we describe the two techniques (SEO and clickjacking) for which we find evidence in our dataset.

## 5.2.1 Blackhat Search Engine Optimization (SEO)

Search Engine Optimization (SEO) is the process of improving a website’s visibility in search engine results. Blackhat SEO or spamdexing<sup>8</sup> involves ethically questionable techniques or violates search engine guidelines. We found that 75% of HTML samples we collected contain some form of (blackhat) SEO. We determine this by manually examining a sample of 100 HTMLs in a sandboxed environment and then checking which of the other sites contain similar content based on keyword features. Specifically, we found the following techniques:

Cloaking. The Japanese Keyword hack<sup>9</sup> is one example of cloaking, a technique where content presented to search engine spiders is different from what is presented to the user. About 1% of the sites (Figure 3) featured a large number of randomly generated Japanese pages, which we categorize as the Japanese Keyword Hack. If hackers have the ability to add content to a site, they upload a large number of randomly named HTML pages (see Figure 6) with autogenerated Japanese content. These cloaked pages are served in parallel to the original site content, but shown only to crawlers, not regular users. Search engines then associate the site and its reputation with the parasitic content. Additional modifications of the .htaccess and robots.txt files in the website’s root directory point the crawlers to the generated spam pages and away from the legitimate content. We find that 7.17% of SEO creates private link networks and utilizes the Japanese Keyword Hack.

Private link networks. Some websites host a large number of files with the sole purpose of linking to other pages and domains , without any valuable content of their own. The reputation of incoming links contributes to the reputation of the target, so hackers create 2-way link networks across pages on hijacked subdomains, exploiting their reputation; we explain this in Section 5.2.3. In our dataset the abusers uploaded a total of about 500M files with an estimated size of 25.8TB, with an average of 31,810 HTML files per site; statistics are visualized in Figure 6.

Doorway pages. These are low-quality web pages created to rank highly in search results, but link or redirect visitors to a target page that enables monetization. Most of these doorway pages we observed were gambling-related and featured gambling content from Wikipedia. We find that 62.13% of the SEO uses doorway pages.

Keyword stuffing. This technique optimizes keywords, placing them in the content and keyword meta tag: 41% of 58353 HTML pages we analyzed contain the keyword meta tag to help make them more discoverable. Table 5 shows the top 12 keywords used.

<table><tr><td rowspan=1 colspan=1>#</td><td rowspan=1 colspan=1>Keyword</td><td rowspan=1 colspan=1>Count</td><td rowspan=1 colspan=1>#</td><td rowspan=1 colspan=1>Keyword</td><td rowspan=1 colspan=1>Count</td></tr><tr><td rowspan=1 colspan=1></td><td rowspan=1 colspan=1>slot</td><td rowspan=1 colspan=1>144,108</td><td rowspan=1 colspan=1>2</td><td rowspan=1 colspan=1>online</td><td rowspan=1 colspan=1>77,669</td></tr><tr><td rowspan=1 colspan=1>3</td><td rowspan=1 colspan=1>judi (gambling)</td><td rowspan=1 colspan=1>60,521</td><td rowspan=1 colspan=1>4</td><td rowspan=1 colspan=1>situs (website)</td><td rowspan=1 colspan=1>35,265</td></tr><tr><td rowspan=1 colspan=1>5</td><td rowspan=1 colspan=1>joker123</td><td rowspan=1 colspan=1>23,630</td><td rowspan=1 colspan=1>6</td><td rowspan=1 colspan=1>terpercaya (trusted)</td><td rowspan=1 colspan=1>19,407</td></tr><tr><td rowspan=1 colspan=1>7</td><td rowspan=1 colspan=1>gacor (hot streak)</td><td rowspan=1 colspan=1>18,006</td><td rowspan=1 colspan=1>8</td><td rowspan=1 colspan=1>agen (agent)</td><td rowspan=1 colspan=1>16,939</td></tr><tr><td rowspan=1 colspan=1>9</td><td rowspan=1 colspan=1>daftar (register)</td><td rowspan=1 colspan=1>12,881</td><td rowspan=1 colspan=1>10</td><td rowspan=1 colspan=1>game</td><td rowspan=1 colspan=1>12,113</td></tr><tr><td rowspan=1 colspan=1>11</td><td rowspan=1 colspan=1>bola (football)</td><td rowspan=1 colspan=1>11,688</td><td rowspan=1 colspan=1>12</td><td rowspan=1 colspan=1>pulsa (credit)</td><td rowspan=1 colspan=1>10,467</td></tr></table>

Table 5: Top 12 meta tag keywords on content hosted on hijacked domains.

## 5.2.2 Click-Jacking

With this technique an onClick event is inserted early in the event bubbling pipeline to intercept a user’s mouse click on a legitimate looking hyperlink and redirect it to a malicious JavaScript function. Through our manual inspection we found this method was used on adult-related pages. Instead of navigating to the indicated page, the user is redirected to another server where ads are served.

## 5.2.3 Reputation of Abused Domains

We find that hijacked subdomains are valuable for hackers due to their reputation (or that of the parent domain), which often takes years to establish. Injecting fraudulent content on hijacked subdomains exploits the historic reputation of the parent domain, ranking high in search engine results. Google is the primary source of traffic to websites and accounts for 85- 92% of all search engine traffic for the past 8 years <sup>10</sup>. As such both legitimate and fraudulent content is optimized to rank as high as possible in search results. Details of Google’s ranking algorithm and weights of ranking signals are proprietary and change over time. Nevertheless, domain age, as well as other parameters discussed below, play a role in the ranking.

Domain age. Nearly all (98.51%) of the hijacked secondlevel domains are older than one year and the vast majority is older than a decade. This is clearly seen in Figure 18, which shows the distribution of creation dates obtained through WHOIS for second-level domains in our dataset. Since subdomains inherit their reputation from the parent, we look at the second-level domain for each subdomain.

![](images/689937fc4f9443e647d2231bd5e169e9dba5681236b6fa49c084a9b9f6fa6c2e.jpg)  
Figure 18: Domain age based on WHOIS creation date of SLDs.

Secure transport. Google also gives preference to sites that are secure. We find that 18.2% of the (sub)domains in our dataset had valid certificates.

Backlinks. Backlinks play an important role in domain selection by attackers. When other reputable websites link to a domain, Google sees this as a sign of trust and authority. This is especially true if the linking sites are themselves highreputation domains.

## 5.3 More Page Views Mean More Profit

In summary, scammers leverage the reputation inherited from the parent domain to drive search traffic to fraudulent content on the hijacked subdomain. Since search engines are the primary source of traffic, scammers optimize SEO signals to boost their pages’ rankings.

In Appendix, Figure 24 we show a screenshot of the traffic accounting infrastructure of a gambling site that receives traffic from the hijacked domains. The resources behind the hijacked domains are used to relay traffic to the sign-up screen in Figure 24. In this infrastructure a referral code is passed from the content hosted on a hijacked domain to the gambling website. The website pays for traffic based on the referral ID attached to incoming requests, thereby paying the hijackers for each page view, each account sign-up, and money spent on the site. The presence of the referral ID also suggests that website owners and domain hijackers are two different entities. In this abuse we witness an ecosystem, involving multiple entities creating revenue from the hijacked resources.

In summary, we find referral links, a large focus on SEO, ads and gambling, hijacking of cloud resources exclusively with user-chosen names requiring particularly low effort to hijack, and a lack of differentiation of abuse content across a wide range of SLDs (see Section 6). We view this to be strong evidence for a financial motive as the driver for these hijacks.

## 5.4 Malware Distribution & Flagged Sites

We find almost no evidence of malware distribution, which was considered to be one of the main threats of dangling records in previous work [16]. Since this is the first work to find exploitation of dangling domains, there is no comparable dataset in previous work. We scanned 58,353 samples of HTML index pages for downloadable executable files for all operating systems, to determine, if hijacked domains are directly used for the distribution of malware or other software and which operating systems are targeted.

VirusTotal executables analysis. We retrieved 2628 binaries using cURL. Among these were 181 unique Android apps (.apk) and a single Windows executable (.exe). Only 2 EXEs were labeled as Trojans by VirusTotal<sup>11</sup>. The vast majority of APKs were gambling apps corresponding to the gambling sites. Our data suggests that the hijacked domains are not predominantly used for large-scale malware distribution.

VirusTotal domains analysis. VirusTotal also allows checking if domains are flagged by various antivirus vendors. We queried VirusTotal for our dataset of hijacked domains: only 135 were flagged by at least one vendor, only 18 by two or more. Figure 19 plots these values over time (based on the earliest certificate issuance found for that domain), suggesting that widespread blacklisting takes at least 2 years. Whether due to lack of traffic to these domains, the slow inclusion of domains in blacklists or a general disinterest of AV vendors to include hijacked domains, the small percentage of blocked domains suggests that blacklisting does not effectively protect clients from being served content from hijacked domains.

![](images/af8b3ab45a6b59bc9f5270614d4c5fc1aab145ea9c6781723e740a2bbe78be1c.jpg)  
Figure 19: VirusTotal blacklist counts for hijacked domains by date of first certificate issuance.

## 5.5 Stolen (Authentication) Cookies

As pointed out by [12,16], one of the threats of gaining control of a subdomain’s content (e.g., access to a CMS) and/or an entire webserver, is access to cookies. Cookies are used for tracking users across pages via a session identifier, as well as storing authentication tokens which tell the server that a user has previously logged in. As a consequence, stealing authentication cookies enables full access to the website as a logged-in user. This sensitive data can be stolen as they visit the legitimate-looking, but adversary-controlled content or webserver on a hijacked subdomain.

Cookie policies implemented by browsers are such that a cookie is only sent back to the domain that created it, or a subdomain thereof. Cookie access depends on the degree of control an adversary has of a hijacked domain. With full server access, they can read all cookies (including authentication), but if they are only able to inject content onto a running webserver (of a CMS), they are only able to read a subset of browser-accessible cookies: cookies with the HttpOnly attribute set to “false" or not set at all (the default).

Stolen cookies of abused domains. Since there is no way to tell if cookies are being actively exfiltrated from HTTP headers on the server, we look for stolen authentication cookies for sale. In a collaboration with a threat intelligence organization we identify 83 unique authentication cookies detected in darknet leaks in the timeframe in which the corresponding dangling domains were detected by us as hijacked. These cookies are linked to 3 different hijacked subdomains originating from 53 unique IP addresses. The low number of leaked authentication cookies we found is not surprising, due to their relatively short expiration time.

## 5.6 Fraudulent Certificates

In this section we describe our analysis of the fraudulent certificates we found on hijacked domains. Due to availability of HTTP-based Domain Validation, hijackers are in a position to obtain a valid certificate, simply by having access to the webserver root. In fact, many hosting providers, such as Azure, integrate functionality within their dashboards to issue certificates for custom domains that point to the hosting resource. Once a hijacked subdomain is taken over, obtaining a valid certificate is trivial. We can therefore expect hijackers to use certificates, as it allows the use of HTTPS, increasing the efficacy of various attacks. One of the more critical possible abuses for domain hijacks is access to cookies. As detailed in Section 5.5, subdomains will typically receive not just cookies set for that subdomain, but those for the parent domains as well. However, if a cookie has the "Secure" flag set, it will only be sent via HTTPS. So attackers looking to steal, e.g., secure authentication cookies would need to setup HTTPS with a valid certificate for the hijacked subdomain. An interested reader is referred to Section A.2 in Appendix for explanation on different motivations for obtaining a valid but fraudulent certificate for abused resources.

## 5.6.1 Analysis of Certificates on Abused Domains

Certificate Transparency (CT) logs publicly list all certificates issued by CAs. We use CT to analyze the entire timeline of certificates for all domains in our dataset, looking for anomalies. Across CT history for our dataset we find 24239 single-SAN (single-Subject Alternative Name) certificates and 41877 multi-SAN/wildcard certificates. Since during domain validation hijackers can typically only successfully prove control of a single subdomain that they control, we search the CT history of hijacked subdomains for certificates that contain only a single, non-wildcard subdomain name.

We contrast this set with the certificates issued for these subdomains (Figure 20). We see two distinct time frames (2017-07-31 to 2017-08-14 and 2022-09-09 to 2022-12-16) where a significant number of certificates were individually issued across our set of hijacked subdomains. Particularly the former shows a clear anomaly, covering a significant number of "www." subdomains. Taking a closer look at these time frames, we find that the majority of the single-subdomain certificates (95% and 53%, respectively, for each time frame) were issued by Let’sEncrypt, suggesting that these were intentionally issued, as opposed to automatically by a hosting provider. A correlation with our dataset of the abused domains shows that the time frames correspond to campaigns to gather vulnerable subdomains. Based on the dates, we trace this kind of activity back to mid 2017, about a year after the first paper on dangling DNS records was published [12].

![](images/51746a4b0b273fe934c39b9a358cc0989ca52ee53dafbb36f553891b1fbafe5a.jpg)  
Figure 20: Multi-SAN vs. single-SAN certs issued for hijacked subdomains.

## 5.6.2 CAA Records are not Effective

Hijackers have many options for obtaining a certificate. Cloud providers, such as Azure and AWS, often run their own CAs and provide certificate issuance built into their hosting products, free of charge, which can be leveraged by anyone in control of the hosted resource. Let’s Encrypt and ZeroSSL are two additional CAs that provide certificates via domain validation and at no cost.

It has been suggested that domain owners could configure CAA records to allow certificate issuance only by an authorized set of CAs, in order to prevent unauthorized issuance. This is unlikely to be effective, however, since an attacker can simply register an account with one of the authorized CAs and still issue a certificate. This kind of restriction would only be protective if certificate issuance is restricted to a specific account with a specific CA ("domain locking"<sup>12</sup>).

In can be argued that, in the case of cyber-criminals gathering large numbers of domains to use for SEO and traffic generation, authorizing only CAs who charge for certificates (i.e., unauthorizing all CAs with free certificates) might disincentivize attackers from issuing certificates at scale, due to an increase in cost. This would, however, necessitate the majority of domain owners switching to a paid CA and setting the appropriate CAA records, in order to function as a deterrent.

This is unlikely to happen due to cost to the legitimate owners. Hence, we find that only 2% of parent domains (and only 0.2% of subdomains) have a CAA record set and only 0.4% (0.01%) specify a CA without free certificate issuance. We also find that half of these domains still had hijacked subdomains with valid certificates. This suggests that CAA records are not a suitable countermeasure for such attacks.

![](images/efdf7947d409b9c06a701d9dfc2237830dcb1c3d3d6f92fd9fbdd2cf867d6c81.jpg)  
Figure 21: Geo-distribution of phone numbers based on country code.

## 5.6.3 Certificate Transparency as Countermeasure

CT can be leveraged as a much more effective countermeasure than CAA records. Though reactive, rather than preventative, CT monitoring of one’s domain via third-party services is a low-to-zero cost, set-and-forget measure to ensure one is notified whenever a certificate is issued for the domain or one of its subdomains. Should an attacker take over even a long-forgotten subdomain and issue a certificate, an alert is triggered and the domain owner is made aware of the hijack, typically within a few hours. However, the effectiveness of detection rests on the attacker’s choice to obtain a certificate.

## 6 Characterization of Attacker Infrastructure

In this section we characterize the infrastructure used in the hijacks in our abuse dataset. We look for indicators from the infrastructure and the user-facing content side. Due to the large number of hijacks we combine manual analysis of a subset of examples with automated keyword-based approaches.

Hijacked webserver software. Using the Generator Meta tag, we identified that about 22% of the 54,325 collected HTML samples were homepages of WordPress blogs. These are custom WordPress installations on cloud.

Static identifiers. Next we considered other backend links present in the HTML samples. We analyzed the href attributes of <a> and <link> tags contained in the HTML documents served by the hijacked domains. We discovered 792 unique phone numbers through WhatsApp links. Based on the country code, we can see that all of them are based in Asia, primarily Indonesia and Cambodia; see Figure 21. We also discovered 1,884 unique contacts in the form of Telegram, Twitter, Instagram and Facebook accounts/channels/groups and direct chat IDs, as well as 2,671 unique forwarding links provided by URL shortening services. We also discovered 3,553 unique references to IP addresses. Based on WHOIS data, we find that the majority of these IPs belong to various hosting providers (Figure 26 (a) in Appendix). This also matches the concentration of IPs in the US, France and Singapore, based on GeoIP information (Figure 26 (b) in Appendix). The use of cloud hosting does not allow identification of the countries where attackers are operating.

Clustering attacking infrastructure. All of the above data points serve as identifiers. If two identifiers appear on the same HTML page, it is reasonable to assume that they are associated with the same operation. Thus, we cluster these data points based on how many HTML pages of hijacked domains each pair appears on. The resulting relationships between identifiers are visualized as a network graph in Figure 27 in the Appendix. The network graph provides a broad overview. To delineate concrete groupings we find all nodes that are connected through some path in the network graph. This is accomplished by successive hierarchical clustering, plotted in Figure 28 in Appendix.

![](images/1a8c90385d857003d5d99e7d0b9119ae53b2a9af6d3c3d55d7a181494bba6d5b.jpg)  
Figure 22: Top 50 clusters sorted by number of hijacked domains.

Each tick on the x-axis represents an identifier, while the y-axis indicates the distance (on a scale of 0 to 1) at which identifiers are grouped. The minimum distance of 0 indicates that a pair of identifiers are associated with an identical set of hijacked domains and the maximum distance of 1 indicates that two identifiers share no domains at all. The dendrogram displays all groupings up to a cutoff point at a distance of 0.95 (since at the end of the hierarchical clustering process all nodes are merged into one). The cutoff is chosen to achieve the maximal degree of grouping. This is warranted, since the probability of an identifier appearing on two domains by coincidence is very small. Groupings are delineated by color, so all adjacent vertical lines of the same color point to identifiers that have been grouped; the largest grouping is displayed in gray on the right side of the dendrogram. Long, single-color vertical lines indicate identifiers that do not share any domains with other identifiers and thus cannot be grouped.

The hierarchical clustering results in 1,798 clusters, with the vast majority consisting of 1 or 2 identifiers which could not be linked to any others. For the largest grouping, however, it was possible to tie together 1,609 identifiers, associated with 743 hijacked domains. The four next-largest clusters contain 414, 222, 179 and 112 domains, respectively. Figure 22 shows this long-tailed clustering result for the top 50 clusters, sorted by the number of hijacked domains in each cluster. The identifiers cover 8,489 (\~ <sup>1</sup> ) of the hijacked domains and all are associated with Indonesian gambling.

While the clustering still leaves the possibility for a large number of actors involved, it ties large sets of domains together, showing that at least some actors collect a wide range of diverse domains in a coordinated effort. These are then homogeneously used for the same purpose of referring traffic or manipulating search rankings. The lack of differentiation in how the hijacked domains are abused suggests an attempt at maximizing profit by maximizing the number of domains recruited for a campaign, as opposed to specific targeting of individual domains, e.g., for political reasons.

Our analyses do not yet allow conclusions as to the noticeable bias of observed page content, linked infrastructure, discovered APKs and phone numbers toward Indonesia. However, because our discovery of hijacks begins with a set of domains based on global organizations (e.g., Alexa 1M, Fortune 1000, etc.), there is little reason to assume a biased dataset. Instead, we see a possible explanation in the population size (4th largest in the world) and strict illegality of gambling in Indonesia, leading to a prevalence of online gambling and a need to advertise it through illicit means.

## 7 Conclusions

Although the threat of take-over of dangling resources in the cloud was explored, there was no evidence in research of real-life abuse. We explore this question empirically with a longitudinal three-year analysis of cloud-hosted resources. Our two key contributions are a methodology for detecting abuse and a longitudinal dataset of abused resources at scale. Our research shows that the abuse of dangling resources on cloud platforms is a real problem that affects a large number of victims in popular and established organizations across different sectors. Our methodology and the findings provide a feasibility proof for identifying abused resources without assuming control over the cloud platform.

Based on our analysis we derive lessons for improving visibility of abuse and developing countermeasures. The hijacks we found show that the attackers target released resources that (1) are cheap and (2) can be directly determined by entering freetext, while avoiding resources that are expensive and require effort to obtain, such as the lottery-based IP assignment from a pool of IP addresses. Therefore, as an easy-to-deploy mitigation we recommend that cloud platforms either do not allow user-created resource names to be publicly visible (e.g., through DNS records) and/or disallow the re-registration of recently released resource names. We also recommend, similarly to previous work, to purge stale DNS records. In addition, cloud platforms should keep track of released resources using our methodology and alert owners of registered domains about changes to the content or sitemap. Since we observe that attackers issue certificates for hijacked domains, we recommend that cloud providers also monitor CT logs for unusual patterns across domains hosted on their platforms to help detect potential large-scale abuse campaigns.

Finally, we point out that although our work focuses on resources on cloud platforms, our results can be used to identify abuse in other third-party services. For instance, while Content Management Systems (CMS) like Wordpress are not included in our dataset, we expect a large number of hijacks of [freetext].wordpress.com subdomains, since Wordpress also implements freetext subdomain registration for its blogs.

## Acknowledgements

This work has been co-funded by the German Federal Ministry of Education and Research and the Hessen State Ministry for Higher Education, Research and Arts within their joint support of the National Research Center for Applied Cybersecurity ATHENE and by the Deutsche Forschungsgemeinschaft (DFG, German Research Foundation) SFB 1119.

## References

[1] Eihal Alowaisheq, Siyuan Tang, Zhihao Wang, Fatemah Alharbi, Xiaojing Liao, and XiaoFeng Wang. Zombie awakening: Stealthy hijacking of active domains through dns hosting referral. In Proceedings of the 2020 ACM SIGSAC Conference on Computer and Communi cations Security, pages 1307–1322, 2020.

[2] Omar Alrawi, Charles Lever, Kevin Valakuzhy, Ryan Court, Kevin Z Snow, Fabian Monrose, and Manos Antonakakis. The circle of life: A large-scale study of the iot malware lifecycle. In USENIX Security Symposium, pages 3505–3522, 2021.

[3] Kevin Borgolte, Tobias Fiebig, Shuang Hao, Christopher Kruegel, and Giovanni Vigna. Cloud strife: Mitigating the security risks of domain-validated certificates. In Internet Society Symposium on Network and Distributed System Security (NDSS), 2018.

[4] European Commission, Content Directorate-General for Communications Networks, Technology, I Paulovics, A Duda, and M Korczynski. Study on Domain Name System (DNS) abuse. Publications Office of the European Union, 2022.

[5] Andrei Costin, Jonas Zaddach, Aurélien Francillon, and Davide Balzarotti. A large-scale analysis of the security of embedded firmwares. In 23rd USENIX Security Symposium (USENIX Security 14), pages 95–110, 2014.

[6] Zakir Durumeric, Michael Bailey, and J Alex Halderman. An internet-wide view of internet-wide scanning. In 23rd USENIX Security Symposium (USENIX Security 14), pages 65–78, 2014.

[7] Zakir Durumeric, Eric Wustrow, and J Alex Halderman. Zmap: Fast internet-wide scanning and its security applications. In Usenix Security, volume 2013, 2013.

[8] Liz Izhikevich, Renata Teixeira, and Zakir Durumeric. Lzr: Identifying unexpected internet services. In USENIX Security Symposium, pages 3111–3128, 2021.

[9] Doowon Kim, Haehyun Cho, Yonghwi Kwon, Adam Doupé, Sooel Son, Gail-Joon Ahn, and Tudor Dumitras. Security analysis on practices of certificate authorities in the https phishing ecosystem. ASIA CCS ’21: Proceedings of the 2021 ACM Asia Conference on Computer and Communications Security, pages 407–420, May 2021.

[10] Deepak Kumar, Kelly Shen, Benton Case, Deepali Garg, Galina Alperovich, Dmitry Kuznetsov, Dmitry

Kuznetsov, Rajarshi Gupta, and Zakir Durumeric. All things considered: an analysis of iot devices on home networks. In Proceedings ofthe 28th USENIX Conference on Security Symposium, pages 1169–1185, 2019.

[11] Victor Le Pochat, Tom Van Goethem, Samaneh Tajalizadehkhoob, Maciej Korczynski, and Wouter Joosen.´ Tranco: A research-oriented top sites ranking hardened against manipulation. In Proceedings ofthe 26th Annual Network and Distributed System Security Symposium, NDSS 2019, February 2019.

[12] Daiping Liu, Shuai Hao, and Haining Wang. All your dns records point to us: Understanding the security threats of dangling dns records. In Proceedings ofthe 2016 ACM SIGSAC Conference on Computer and Communications Security, pages 1414–1425, 2016.

[13] Yang Liu, Armin Sarabi, Jing Zhang, Parinaz Naghizadeh, Manish Karir, Michael Bailey, and Mingyan Liu. Cloudy with a chance of breach: Forecasting cyber security incidents. In 24th USENIX security symposium (USENIX Security 15), pages 1009–1024, 2015.

[14] Craig Partridge and Mark Allman. Ethical considerations in network measurement papers. Communications ofthe ACM, 59(10):58–64, 2016.

[15] Victor Le Pochat, Tom Van Goethem, Samaneh Tajalizadehkhoob, Maciej Korczynski, and Wouter Joosen.´ Tranco: A research-oriented top sites ranking hardened against manipulation. arXiv preprint arXiv:1806.01156, 2018.

[16] Marco Squarcina, Mauro Tempesta, Lorenzo Veronese, Stefano Calzavara, and Matteo Maffei. Can i take your subdomain? exploring same-site attacks in the modern web. In USENIX Security Symposium, pages 2917–2934, 2021.

[17] Benjamin VanderSloot, Johanna Amann, Matthew Bernhard, Zakir Durumeric, Michael Bailey, and J Alex Halderman. Towards a complete view of the certificate ecosystem. In Proceedings of the 2016 Internet Measurement Conference, pages 543–549, 2016.

[18] Mingming Zhang, Xiang Li, Baojun Liu, Jianyu Lu, Yiming Zhang, Jianjun Chen, Haixin Duan, Shuang Hao, and Xiaofeng Zheng. Detecting and measuring security risks of hosting-based dangling domains. Proceedings ofthe ACM on Measurement and Analysis ofComputing Systems, 7(1):1–28, 2023.

<table><tr><td>TLD</td><td>Count</td><td>TLD</td><td>Count</td></tr><tr><td>1. com</td><td>12942</td><td>7. de</td><td>758</td></tr><tr><td>2. org</td><td>1069</td><td>8. edu</td><td>414</td></tr><tr><td>3. net</td><td>996</td><td>9.ca</td><td>398</td></tr><tr><td>4. uk</td><td>758</td><td>10. nl</td><td>207</td></tr><tr><td>5. au</td><td>414</td><td>11. j p</td><td>183</td></tr><tr><td>6. br</td><td>398</td><td>12. Co</td><td>156</td></tr></table>

Table 6: Top 12 Top Level Domains (from a total of 218) and their counts.

## A Appendix

## A.1 Cloud Suffixes

We compiled the list of cloud suffixes using the following sources:

https://docs.aws.amazon.com/general/latest/gr/rande.html   
https://learn.microsoft.com/en-us/azure/security/   
fundamentals/azure-domains

https://docs.netlify.com/domains-https/custom-domains/ https://docs.pantheon.io/guides/domains/platform-domains https://devcenter.heroku.com/articles/custom-domains https://infogalactic.com/info/List\_of\_Google\_domains.

Cloud IP ranges were obtained from these provider published sources:

https://ip-ranges.amazonaws.com/ip-ranges.json   
https://www.microsoft.com/en-us/download/   
details.aspx?id=56519   
https://www.gstatic.com/ipranges/cloud.json

Based on recent market share data, the AWS, Azure and Google clouds cover 65% of the hosting market, with the rest split across a long tail of providers. Our cloud identification is therefore not 100% complete, but covers a large majority share of the cloud market.

## A.2 Motivations for Obtaining a Certificate for a Hijacked Domain

Browser Warnings. Most popular browsers display a warning when attempting to connect to a domain with a self-signed, expired or otherwise invalid certificate. Some end-users might ignore this warning, but many won’t. Obtaining and using a valid certificate would remove this barrier and thus increase traffic to the site.

Similarly, browser UI indicators (i.e. green lock icon) increase the users’ trust in the legitimacy of the site. It has been shown that phishing sites using HTTPS are more effective [9].

Thus, a certificate for the hijacked site likely serves to increase user interaction.

SEO. The primary type of abuse seen on hijacked domains is SEO spam. A key parameter in search engine rankings is the use of HTTPS. Sites that don’t use HTTPS are typically ranked lower. Thus, a certificate would help boost the efficacy of SEO spam.

HSTS. If a hijacked subdomain (or its parent) has previously added the domain to the HSTS list of visiting clients, these clients will only connect to this domain via HTTPS in the future (until expiration of the HSTS setting). Hijackers wishing to capture this traffic, will need to serve HTTPS connections and will thus require a certificate. We queried 1,323 parent domains from our hijacked dataset and found over 16% of non-error responses contained an HSTS header.

Secure Cookies. One of the more critical possible abuses for domain hijacks is access to cookies. As detailed in Section 5.5, subdomains will typically receive not just cookies set for that subdomain, but those for the parent domains as well. However, if a cookie has the "Secure" flag set, it will only be sent via HTTPS. So attackers looking to steal, e.g., secure authentication cookies would need to setup HTTPS with a valid certificate for the hijacked subdomain.

Furthermore, the SameSite flag differentiates HTTPS and HTTP origins. In particular, SameSite=None requires Secure=True, increasing the likelihood that a domain uses secure authentication cookies<sup>13</sup>.

![](images/f3aac0dd3f47dbbade11e0ae21794047df6f5b3e4a9549ce7f5c42b904450b7c.jpg)  
Figure 23: Main page for a Fortune 500’s abused site with an error message (May 2020).

![](images/234043aae8d5a47f9dd1e6ede1330857466ddb711385649d014a64ca89a39c1d.jpg)  
Figure 24: Referral code is passed for traffic accounting.

![](images/7fabc7b4695a83df268f822b9b62f599fe85ea80f348d447b4e9c1e060165346.jpg)  
Figure 25: Overview of data collection and analysis process.

![](images/a38fd9dca1e46bcd4d070c38f4c0205f7728f5685c00f950f77f8e72c001ee51.jpg)

![](images/bee54261208567c40daf682e59258368ad18494693f95e277dd36bbc60e8ed73.jpg)  
Figure 26: (a) Organizations associated with extracted IPs based on WHOIS data. (b) Geographical distribution of extracted IPs based on GeoIP data.

![](images/24fdb9b2d14afcd6212ecc4fbe6c24238ee53cdf00264177f356238c2134afd3.jpg)  
Figure 27: Clustering of extracted identifiers - IPs (red), contact information such as phone numbers, social media channels and chat links (green), and URL shortener links (blue). Node size indicates the number of hijacked domains associated with the identifier, edge thickness indicates the number of shared domains between a pair of identifiers.

![](images/4bcfb2e1d07bb90a30427ec0a64ce8a070875716b871303c8fd4dce04e8dd1ce.jpg)  
Figure 28: Dendrogram of identifier clustering.

<table><tr><td rowspan=1 colspan=1>sex</td><td rowspan=1 colspan=1>porn</td></tr><tr><td rowspan=1 colspan=1>daftar</td><td rowspan=1 colspan=1>FAFA800</td></tr><tr><td rowspan=1 colspan=1>nu</td><td rowspan=1 colspan=1>mu</td></tr><tr><td rowspan=1 colspan=1>sbobet</td><td rowspan=1 colspan=1>DominoQQ</td></tr><tr><td rowspan=1 colspan=1>gacor</td><td rowspan=1 colspan=1>Rondo Royal</td></tr><tr><td rowspan=1 colspan=1>Our website is currently undergoingscheduled maintenance</td><td rowspan=1 colspan=1>adult videos and photos&lt;/title&gt;</td></tr><tr><td rowspan=1 colspan=1>© 2020 &lt;a href=&quot;http://</td><td rowspan=1 colspan=1>ite checkserverwork.ru just created.</td></tr><tr><td rowspan=1 colspan=1>&lt;/a&gt; | &lt;a href=&quot;</td><td rowspan=1 colspan=1>&gt;SORRY!&lt;/span&gt;</td></tr><tr><td rowspan=1 colspan=1>&lt;body class=&quot;stretched device-xl has-plugin-fitvids has-plugin-easing has-plugin-bootstrap&quot;&gt;</td><td rowspan=1 colspan=1>&lt;p&gt;&lt;h3&gt;The site was createdsuccessfully and this page isautomatically generated by thesystem.&lt;/h3&gt;&lt;/p&gt;</td></tr><tr><td rowspan=1 colspan=1>The page cannot be displayed because aninternal server error has occurred.</td><td rowspan=1 colspan=1>We&#x27;re working to restore all servicesas soon as possible. Please check backsoon</td></tr><tr><td rowspan=1 colspan=1>ust another WordPress site</td><td rowspan=1 colspan=1>Comming Soon</td></tr><tr><td rowspan=1 colspan=1>This page is generated by &lt;ahref=&quot;https://www.webuzo.com&quot;&gt;Softaculous webuzo&lt;/a&gt;, a leading provider ofsoftware for the webhosting industry.</td><td rowspan=1 colspan=1>Use deployment center to get codepublished from your client or setupcontinuous deployment.&lt;/span&gt;&lt;br&gt;</td></tr><tr><td rowspan=1 colspan=1>Unsere Website wird derzeit planmäßiggewartet</td><td rowspan=1 colspan=1>&lt;h3 class=&quot;has-text-align-left&quot;&gt;fathnersitus :&lt;/h3&gt;</td></tr><tr><td rowspan=1 colspan=1>xinslot</td><td rowspan=1 colspan=1>judi dominoqq</td></tr><tr><td rowspan=1 colspan=1>situs slot</td><td rowspan=1 colspan=1>ueulaú</td></tr><tr><td rowspan=1 colspan=1>jili slot</td><td rowspan=1 colspan=1>&lt;h3&gt;fathner :&lt;/h3&gt;</td></tr><tr><td rowspan=1 colspan=1>content=&#x27;fafa800&#x27;</td><td rowspan=1 colspan=1>aftar slot</td></tr><tr><td rowspan=1 colspan=1>aula</td><td rowspan=1 colspan=1>pkv games</td></tr><tr><td rowspan=1 colspan=1>judi bola</td><td rowspan=1 colspan=1>acor 77</td></tr><tr><td rowspan=1 colspan=1>&lt;meta name=&#x27;author&#x27;content=&#x27;fafa</td><td rowspan=1 colspan=1>oto macau</td></tr><tr><td rowspan=1 colspan=1>nxdomain 0-_-0</td><td rowspan=1 colspan=1>acor 96</td></tr><tr><td rowspan=1 colspan=1>jadwal bola</td><td rowspan=1 colspan=1>kun demo slot</td></tr><tr><td rowspan=1 colspan=1>situs judi</td><td rowspan=1 colspan=1></td></tr><tr><td rowspan=1 colspan=1>#daftarisi a</td><td rowspan=1 colspan=1>gacor situs</td></tr><tr><td rowspan=1 colspan=1>aftar-judi</td><td rowspan=1 colspan=1>live draw sdy</td></tr><tr><td rowspan=1 colspan=1>bobetmobile</td><td rowspan=1 colspan=1>udi slot online</td></tr><tr><td rowspan=1 colspan=1>aftar agen pkv</td><td rowspan=1 colspan=1>itus togel</td></tr><tr><td rowspan=1 colspan=1>aftar togel</td><td rowspan=1 colspan=1>aftar sistus</td></tr><tr><td rowspan=1 colspan=1>selamat datang di wordpress! ini adalahpos pertama anda. sunting atau hapuspos tersebut sebagai langkah pertamadalam perjalanan blogging anda.</td><td rowspan=1 colspan=1>style=&quot;position:fixed; top:0px;left:0px; bottom:0px; right:0px;width:100%; height:100%; border:none;margin:0; padding:0; scrolling= autooverflow:hidden;z-index:999999;&quot;&gt;&lt;/object&gt;</td></tr><tr><td rowspan=1 colspan=1>aftar judiitus gacor</td><td rowspan=1 colspan=1>slot gacor</td></tr></table>

<table><tr><td rowspan=1 colspan=1>slotxo</td><td rowspan=1 colspan=1>aftar sbobet</td></tr><tr><td rowspan=1 colspan=1>aftar situs</td><td rowspan=1 colspan=1>ominoqq online</td></tr><tr><td rowspan=1 colspan=1>ページデイレクトリ&lt;/a&gt;|&lt;a href=&quot;http</td><td rowspan=1 colspan=1>&lt;meta property=&#x27;og:title&#x27;content=&#x27;casino online</td></tr><tr><td rowspan=1 colspan=1>.ru/trd&quot;&gt;&lt;/script&gt;</td><td rowspan=1 colspan=1>&lt;/a&gt;|&lt;a href=&quot;</td></tr><tr><td rowspan=1 colspan=1>dzeroki.ru</td><td rowspan=1 colspan=1>.win/pops&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>&gt;Sitemap&lt;/a&gt; | &lt;a href=</td><td rowspan=1 colspan=1>/sitemap.xml&quot;&gt;ページデイレクトリ&lt;/a&gt;|&lt;a</td></tr><tr><td rowspan=1 colspan=1>document.cookie = &quot;kxxxf=&quot; + keyfin</td><td rowspan=1 colspan=1>.ru/push&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>{\n &quot;@context&quot;:&quot;https://schema.org/&quot;,\n   &quot;@type&quot;:&quot;Product&quot;,</td><td rowspan=1 colspan=1>&lt;p&gt;著作権©2020日本の無料ブログ.全著作権所有.&lt;/p&gt;</td></tr><tr><td rowspan=1 colspan=1>onedragon.win/trd</td><td rowspan=1 colspan=1>&lt;script type=&quot;application/ld+json&quot;&gt;</td></tr><tr><td rowspan=1 colspan=1>当社のウェブサイトは現在メンテナンス中です</td><td rowspan=1 colspan=1>Unsere Website wird derzeit</td></tr><tr><td rowspan=1 colspan=1>.win/trd&quot;&gt;&lt;/script&gt;</td><td rowspan=1 colspan=1>.ru/js/popunder.js&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>&lt;/a&gt;&lt;script type=&quot;text/javascript&quot;&gt;$(function(){(&quot;img.lazy&quot;).lazyload({threshold :200});});&lt;/script&gt;</td><td rowspan=1 colspan=1>style=&#x27;color:white;background-color:#555555&#x27;&gt;&lt;/div&gt;&lt;scripttype=&#x27;text/javascript&#x27;&gt;setTimeout(function(){{vars=document.createElement(&#x27;script&#x27;);</td></tr><tr><td rowspan=1 colspan=1>&lt;title&gt;Top adult videos andphotos&lt;/title&gt;</td><td rowspan=1 colspan=1>&lt;meta name=&quot;description&quot; content=&quot;xxxporn images found for on</td></tr><tr><td rowspan=1 colspan=1>    </td><td rowspan=1 colspan=1>&quot;&gt;1&lt;/a&gt; | &lt;a href=&quot;</td></tr><tr><td rowspan=1 colspan=1>&lt;div style=height:50px;width:300px;z-index:2147483647;cursor:pointer;top:1269.17px;left:935.333px;position:fixed&gt;&lt;/div&gt;&lt;/body&gt;</td><td rowspan=1 colspan=1>&lt;1&gt;   ?&lt;/h1&gt;            .</td></tr><tr><td rowspan=1 colspan=1>&lt;--  --&gt;</td><td rowspan=1 colspan=1>.win/js/popunder.js&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>onerror=&quot;this.src=&#x27;https://i.imgur.com/</td><td rowspan=1 colspan=1>.ru/cry&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>&lt;label for=&quot;first-name&quot;&gt;Your best emailaddress:&lt;/label&gt;</td><td rowspan=1 colspan=1>&lt;p class=&quot;t1&quot;&gt;Your request did not findthis site in the web server!</td></tr><tr><td rowspan=1 colspan=1>The IP address for this domain may havechanged recently. Check your DNSsettings to verify that the domain isset up correctly. It may take 8-24hours for DNS changes to propagate.</td><td rowspan=1 colspan=1>&lt;div class=&quot;main-area center-text&quot;style=&quot;background-image:url(images/</td></tr><tr><td rowspan=1 colspan=1>&lt;title&gt;  3 a?&lt;/titl&gt;</td><td rowspan=1 colspan=1>.ru/dtt&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>/sitemap.xml&quot;&gt;sitemap&lt;/a&gt; | &lt;a</td><td rowspan=1 colspan=1>.ru/js/pops.js&quot;&gt;&lt;/script&gt;</td></tr><tr><td rowspan=1 colspan=1>&lt;p&gt;現在作成中です&lt;/p&gt;</td><td rowspan=1 colspan=1>&quot;&gt;脱出 ゲーム sign 攻略&lt;/a&gt;&lt;br&gt;</td></tr><tr><td rowspan=1 colspan=1>.onlyfuns.win/</td><td rowspan=1 colspan=1>&quot;&gt;#&lt;/a&gt; | &lt;a href=&quot;</td></tr><tr><td rowspan=1 colspan=1>&lt;a style=&quot;text-decoration: none; color:white;&quot; href=&quot;</td><td rowspan=1 colspan=1>/sitemap.xml&quot;&gt;Sitemap&lt;/a&gt; | &lt;strong&gt;&lt;a</td></tr><tr><td rowspan=1 colspan=1>auan</td><td rowspan=1 colspan=1></td></tr></table>

Figure 29: List of extracted keywords and code fragments.