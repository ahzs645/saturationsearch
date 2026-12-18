# Annual review rehearsal

The [practice interface](Annual-practice.html) uses fictional studies. Download the raw HTML file, then open it locally. It opens on the 2028 update. You can switch years in any order and reset the exercise. The page has no access to review history on a server. It does not load research files, contact providers or save changes to disk.

## Try three years

| Search | What to inspect | Starting result |
| --- | --- | --- |
| 2027 | Open **Decided** to read an exclusion reason. | One inclusion, one exclusion and one full-text request |
| 2028 | Compare a repeated result across two indexes and an older paper added late. | Six hits, five distinct works, two needing first review |
| 2029 | Open **Review history**. Choose the pending full-text request, record an inclusion, and return to the 2028 search. | One new work in 2029. After your change, 2028 shows three decided and zero pending full texts. |

The history view spans the loaded decision log. An outstanding full-text request stays accessible even when it disappears from the latest search. Unscreened records that never received a decision require the original batch. Keep those files.

## Replay with archived search results

In a separate offline test, the December search snapshot was split by publication year. Each round included the preceding years. The test assigned synthetic include, exclude and full-text actions in rotation after each round. The table counts matches to these simulated decisions before adding the current year's actions.

| Year added | Added records | Earlier records with decisions | Earlier decisions found | Added records inheriting an earlier decision |
| --- | ---: | ---: | ---: | ---: |
| 2024 | 1,184 | 0 | 0 | 0 |
| 2025 | 1,399 | 1,184 | 1,184 | 0 |
| 2026 | 2,676 | 2,583 | 2,583 | 0 |

All 5,259 records had a usable identifier. The same metadata was reused across years, giving a controlled identity test. A separate exercise changes titles and identifiers. The replay cannot establish which articles are eligible, measure database coverage, or replace historical screening decisions. The earlier library also passed two checks.

- Holding back the 19 records dated 2023 and comparing them with the other 747 library entries produced zero false library matches.
- Replaying the 765-record archived RIS produced 744 library matches, 21 identity checks and zero papers in **To review**. The importer recognizes the archive's seven pairs of record-type tags and rejects incomplete records.

## Additional tests

| Situation | Observed behavior |
| --- | --- |
| Two versions share title, first author and publication year | A prior exclusion without a stable identifier sends both for review. Distinct confirmed DOIs can retain separate decisions. |
| A DOI arrives after screening | An unambiguous earlier title, author and year can link to the new identifier. Later accession-only records keep the decision. |
| A second import contradicts a saved accession | Import stops without replacing the first decision. Loading the same backup twice adds no events. |
| Spreadsheet or RIS is damaged | The active batch is retained. A valid TSV ending in an empty cell imports successfully. |
| Filter spans multiple pages | A year filter on 151 records exported all 75 matching records. Spreadsheet formulas in citation fields were treated as text. |
| Two tabs save against the same starting version | The stale save is rejected. That reviewer can download a recovery copy. |
| Provider times out or a completed snapshot is truncated | The previously completed queue remains active. |
| Valid search returns zero records | An empty batch can become active. Earlier decisions remain available across a service restart. |

## Repeat the checks

Run from the repository root after installing [test requirements](requirements-test.txt) and Chromium. No provider credentials are required. The server test uses temporary storage, a loopback port and a simulated provider.

```sh
python review/standalone.py
python review/practice.py
python -m unittest discover -s review -v
python review/test_scenarios.py
```

For the historical replay add `--snapshot PATH` to the last command and supply the private 2024–2026 snapshot. The original RIS check uses `python review/test_review.py PATH_TO_REVIEW_HTML --ris PATH_TO_ARCHIVE_RIS`. Private exports and reviewer identities stay outside this repository.
