# Nechako search methods and validation

The objective is to maintain a list of publications awaiting a human decision. An article can be new to an index, already reviewed, or already on the portal. These are separate facts. A missing record in the included library does not establish that someone excluded it.

## What the earlier review established

The search protocol counts 1,907 Web of Science records and 640 legacy citations of uncertain provenance. It reports 216 duplicates, leaving 2,331 titles and abstracts. Of these, reviewers excluded 1,265, included 576 directly by subtraction, and sent 490 to full text. They excluded 314 more and included 176. The resulting 752 inclusions fell to 748 after four publication-date removals. Comparing these with the portal left 408 uploads. Deduplication, relevance, the historical date cutoff and portal presence each answer a different question.

The available record-level evidence has limits.

- The [comparison library](../data/baseline_766_articles.json) agrees with all 766 rows of an April 2024 export by title, year and DOI. It contains 747 records through 2022 and 19 from 2023. The one-record difference from 748 remains unresolved. The public file contains 570 DOIs. A private companion export supplied seven more DOIs and 22 Web of Science accession numbers by matching title and year.
- The counts document 1,579 relevance exclusions. The individual decisions have yet to be located. Retain the original reviewer, stage, reason and identifier if those decisions are recovered. Load only explicit decisions. Do not reconstruct them by subtracting the included library from a rerun.
- A later working session cites about 1,764 hits and the [saved search terms](../src/utils/terry_search_terms.py) cite 1,790. The editions, filters, and exact date and history of each export need verification. Treat them as separate snapshots. Keep an unmodified export with each run.

## Search specification

Use the six saved topic sets, which contain 653 distinct geographic terms. The interface downloads a worksheet for Web of Science Core Collection. It combines the six Topic sets with OR, then intersects with British Columbia or Canada in All Fields. Topic includes Keywords Plus. Validate the worksheet against the institution's saved search and export accession numbers and complete metadata. Compare IDs as well as counts.

The Starter endpoint rejected All Fields. The API client splits the place names into 21 queries, using Topic for geography and either Topic or Organization for the regional terms. It applies whole publication years and flags unexpected dates for inspection. Scopus uses title, abstract and keywords with a regional All Fields condition. The Scopus integration still needs live validation on a host with access to Elsevier. Neither API query has a language filter. Language and geographic relevance are screening decisions.

OpenAlex uses title and abstract search, plus a separate Nechako query without the regional filter. Crossref provides a supplementary journal article title search for Nechako. Stemming can turn a place like Mapes into many unrelated matches. Missing text also affects prioritization. The interface keeps those records accessible. The short AI notes on a small set of direct matches are reading aids. No model decides inclusion, exclusion or upload.

## Validation on 18 December 2026 UTC

The following all-year comparisons use the privately enriched library. The archive contains several source types. These figures measure overlap with a known collection. They cannot estimate absolute recall. A title match requires checking.

| Web of Science Starter search | Raw hits | Distinct accessions | DOI matches | Title checks | Unmatched library rows |
| --- | ---: | ---: | ---: | ---: | ---: |
| Topic with regional condition | 1,577 | 1,387 | 385 | 40 | 341 |
| Topic alone | 6,369 | 6,163 | 408 | 72 | 286 |

The broader set included every accession from the regional result. Its 4,776 additional accessions recovered 23 additional archive DOIs and 32 potential matches by title. For each update, review the regional queue first. Compare the topic-only control with that queue by accession, DOI and title to find possible misses. Confirm the saved search in the institutional interface before claiming full replication.

The 2024–2026 regional run yielded 147 Web of Science hits across groups. There were 126 distinct accessions. One DOI was in the archive under an earlier year. Two papers shared a title and had different DOIs. This left 123 papers to assess and two to verify. The combined OpenAlex, Crossref and Web of Science search returned 5,453 hits, with 5,259 retained after merging 194 repeat hits. The larger pool includes material of unknown relevance. These counts exclude Scopus.

The topic-only control over the same publication years yielded 810 distinct accessions, including all 126 regional records. Four of the additional 684 matched other sources in the combined results by DOI. Of the 684, 20 had a displayed publication year outside the query years. Keep the extra records in a separate coverage check and inspect early access dates. Some matching place names occur far outside British Columbia.

## Matching and regression checks

1. Preserve the original export, database, search group and identifiers. The runner merges repeated OpenAlex IDs and then compatible DOI, accession, EID or OpenAlex IDs. For a missing DOI it can join a unique candidate across sources by a sufficiently long normalized title, journal, year and first author. Audit these joins and date discrepancies. A shared title alone is insufficient.
2. The interface merges compatible identifiers within imports. It compares the batch with the library and saved decisions. For records lacking a shared identifier it requires a specific normalized title, matching first author and year, and no contradictory identifiers. Inspect warnings, older versions and portal overlaps. The portal snapshot may be stale.
3. Decide whether the research took place in the watershed or concerns people who currently or traditionally live there. An institutional address alone is insufficient. The original review excluded non-English papers. Seek full text if the study population or location is uncertain. Reopen a decision to reconsider it. Do not carry forward the old publication cutoff.
4. For each release, replay a known input and verify that prior decisions survive a save and reload. A 765-record archived RIS returned 744 library matches, 21 identity checks and zero newly surfaced records. A controlled set of 19 archived records and eight independently retrieved citations returned all eight for review. The earlier inferred-exclusions workflow surfaced zero under its original date settings. A separate synthetic rerun retained one inclusion, one exclusion and one full-text request, and showed one new work after duplicate removal.

See [Review operations](README.md) for commands, input formats and backup procedures. Cite the original Nechako methodology, this software version and the databases used when reporting results. Keep private exports and reviewer identities outside the public repository.

## Published protocol and additional sources

[Parkes et al. (2024), PLOS Water](https://doi.org/10.1371/journal.pwat.0000263) describe four steps in the section on integrating knowledge through the Nechako Watershed Portal. The published total is 766 records since 1934. The article describes a broader collection than a single annual database query.

| Published step | How to apply it here |
| --- | --- |
| Identify and deduplicate | Combine the English-language Web of Science place search with works known to researchers. The authors used DataBC names within the watershed and DistillerSR for duplicate identification. Inspect missed papers to improve the place list. Preserve original inputs and test proposed aliases separately. |
| Share a bibliography | Compare the archived list with [public Zotero group 5510344](https://www.zotero.org/groups/5510344/nechako_watershed_saturation_search_public/library) before adding anything. Keep reviewer history private. The paper proposes annual updates. Verify the abstract against a full source export. A short search excerpt is insufficient. |
| Describe the literature | Record the main Figure 6 theme (environment, community or health), methods and populations. Leave unknown values blank. These codes describe the literature and should not determine eligibility. |
| Map approved records | Review the study area and existing portal holdings before preparing a spatial submission. Use metadata and approved public locations. The application does not post submissions, infer coordinates or share full articles. |

The paper describes title and abstract retrieval at a high level. The detailed historical protocol specifies Topic and a regional All Fields condition. Keep both descriptions with the exact queries and index editions used. The paper also records an expert-led snowball search. Examining this paper's references is an additional way to identify leads. Its reference list cannot reconstruct that original sample or its exclusions.

### Checks on 18 December 2026 UTC

- The [S1 File](https://doi.org/10.1371/journal.pwat.0000263.s001) contains Box 1. The [S2 File](https://doi.org/10.1371/journal.pwat.0000263.s002) and [S1 Table](https://doi.org/10.1371/journal.pwat.0000263.s003) have identical Figure5e values for all 74 years. The [annual series](figure5e.json) reproduces those counts with attribution to Parkes et al., licensed under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). These are aggregate observations. No item-level screening log appears in these supplements.
- The series totals 761 for 1950–2023. Five archived records predate 1950, bringing the archive to 766. Archive counts compared with the figure are 2 vs 3 for 1979, 13 vs 12 for 1994, 18 vs 17 for 2005 and 17 vs 18 for 2006. Avoid editing dates to force agreement. Two 1994 Zotero entries point to [the same DOI](https://doi.org/10.1139/f94-096) through the publisher link and DOI field. This is a plausible explanation for one difference. It does not settle the others or the separate 748 vs 747 discrepancy.
- The public library at version 135 contained 767 top-level items. All 766 archive rows matched on normalized title and year with compatible DOI metadata. The enriched comparison matched all 766 including the DOI field. The [additional record](https://doi.org/10.1186/s12913-024-11402-4) describes Queensland, Australia. Check its purpose before using it as an example of a missed local paper. No live records were changed.
- The PLOS XML contains 125 numbered references. Crossref split number 54 into two fragments. The audit retains the original numbering. There were 19 DOI matches to public Zotero and three possible title matches. For five theses the UNBC object link connects the citation to its Zotero DOI. [McKinnon’s 2023 thesis, reference 62](https://doi.org/10.24124/2023/59417), is a lead outside the update window and requires a decision on non-journal material. Treat unmatched references as leads of unknown relevance.
- A separate 2024–2026 Topic search tested five name variants drawn from Box 1 plus Dakelh from the paper. It returned four Web of Science records. Three overlapped the combined run. The [additional caribou study](https://doi.org/10.1139/facets-2023-0139) mentions Southern Dakelh. Verify its geographic and population connection before including it. The 653-term search remains unchanged.

The exploratory query below omits the regional condition so the terms can be evaluated independently. Confirm spellings and community preferences before adopting terms for future searches.

```text
TS=("Binche Whut'en" OR "Lheidli T'enneh" OR "Nadleh Whut'en" OR "Takla Band" OR "Ts'il Kaz Koh" OR "Dakelh") AND PY=(2024-2026)
```
