# Review operations

## Screen a search

Try the [annual practice exercise](Annual-practice.html) to see three fictional search years. It starts in 2028 with three prior decisions. Changes last until you close, reload or reset the practice tab. The [scenario report](SCENARIOS.md) records test inputs and limitations.

Use the [standalone interface](Nechako-review.html) or open the generated HTML for a specific run. Select all new exports together using **Load search**. Loading a search replaces the displayed batch and retains decisions. On a server, an uploaded search remains in the current tab. Only records submitted as decisions enter server history.

- RIS records should end with ER. The importer also handles the archived file with two TY tags per record.
- CSV and TSV support title, year, authors, journal, DOI, WoS UT, Scopus EID and abstract. JSON can contain an array or an object with a records array. Check counts, headings, years and IDs before screening.
- Use **Load decisions** for the saved JSON event history or an adjudicated CSV. The [blank template](decision-template.csv) supports include, exclude, full text and reopen. Supply a reviewer, date and stage for each decision, and a reason for each exclusion. Supply an identifier or a specific title, year and first author. Leave undecided rows blank. If the source uses only internal IDs, join it to its reference file first.
- When a batch contains Web of Science records the default view prioritizes that source. Switch to **All databases** for other records. Each work can appear in several source views. Totals across views overlap.
- Check research conducted in the watershed and studies concerning people who currently or traditionally live there. A university affiliation alone is insufficient. Verify language and scope, and move uncertain cases to full text. The historic cutoff applied only to that review. Confirm possible duplicate uploads against current portal holdings.
- **Save decisions** downloads a JSON history in offline mode. The server offers **Download history** as a backup. **Export view as CSV** exports every filtered row across pages, including the selected rows' latest decisions. It omits earlier revisions. A full-text request stays pending on subsequent matching runs.
- Different records can share a title. Investigate conflicting IDs, uncertain dates, repeated titles, and records without stable keys. Correct ambiguous source metadata before reimport. Reconcile disagreements before combining reviewers' histories. Never import an inferred exclusion list as adjudicated decisions.
- **Review history** shows the latest status per work across loaded decisions. The open count covers full-text requests and reopened decisions. Investigate **Check matches** separately. **Return to current batch** restores the selected search. Keep raw exports for records that have never had a decision. They cannot be recovered from decision history alone.
- A JSON history that exactly extends the open history can carry revisions. A conflicting decision or incompatible identifier in a separate import stops the import. Keep both source files and reconcile before saving. If the server reports that another reviewer saved first, download your backup, reload and compare the changes.

## Check the paper and Zotero

After a completed search, run `python review/evidence.py --run results/annual --out results/checked`. This reads the PLOS manuscript, Crossref references and all top-level records of public Zotero group 5510344. It sends no local citations, reviewer details or credentials. It verifies pagination, distinct keys and a consistent library version. Keep the original batch and its raw files. The new directory contains an annotated copy of the review snapshot and a separate audit. Use `--run results/checked` as the initial server directory or open its HTML offline.

1. Expand **Published method and library checks**. The chart compares historical annual counts with Figure 5e. **Check public additions** displays changed or additional entries for inspection. A public library entry is not an adjudicated inclusion.
2. **Review cited sources** loads the paper's references as a separate batch. The audit CSV records public library, search and portal overlap separately. A title-only match needs a person to check. The reference number opens the source citation. Where structured metadata is unavailable the full citation appears in the title field. Supply corrected bibliographic details through **Load search** before deciding records without reliable identifiers.
3. Import further expert suggestions through **Load search**. Record a suggested term in **Study details for the portal** if appropriate. Keep alternative searches separate until the team validates the changes. **Return to latest run** restores the database batch and carries decisions across sources.
4. Optional study details are stored when recording a decision. **Export included metadata** exports the latest confirmed inclusions across the loaded history. It omits reviewer identities, comments, suggested terms, excerpts and full text. Review free text, permissions and any sensitive locations. Verify abstracts and geocoding separately before sharing or uploading anything.

The comparison snapshot is dated. A subsequent server search retains it. Repeat the evidence command on the latest completed directory to refresh the public library and citation overlap checks. The command does not upload or modify Zotero, Drive or the portal. See [published protocol and results](METHODS.md#published-protocol-and-additional-sources).

## Run on a private host

Install [requirements.txt](requirements.txt) in a dedicated Python environment. Configure the provider keys and a unique random ASCII password of at least 16 characters in a secret manager or a local file readable only by the service account. Environment variables take precedence. The server accepts HTTP Basic authentication with username `review`. The shared password gates access, while the reviewer field is self-reported. For separate identities and access logs use an institutional identity proxy. Do not expose the loopback port over plaintext HTTP.

```sh
python review/serve.py --state results/server --port 8765
```

Start without a run to import search files or use **Run database searches**. Add `--run results/update` to start with an existing completed batch. From the same host visit [the local service](http://127.0.0.1:8765/). From a workstation, forward the loopback port using SSH to the host running the service. Use one server process on persistent disk. Only the configured team should have access. The app has no public registration or automatic publishing.

1. Set dates and check the sources for the run. Source availability indicates a configured credential. Confirm actual access in the run status. Explicitly deselect an unavailable provider to run a smaller batch.
2. Choose **Run and deduplicate**. One search can run at a time. A search continues if the tab closes. The previous queue remains available until all requested sources complete.
3. Open the completed run. History is applied again by identity. The service keeps an append-only SQLite log at `STATE/review.sqlite3`. A stale tab cannot overwrite another reviewer's save. On a conflict, download the history, reload and reconcile outstanding changes.
4. Preserve the state directory, including `active.txt` and `runs/`, and any external initial run. Back up SQLite with a consistent snapshot or after stopping the service. The active pointer uses an absolute path. Restore to the same location or update it after a move. If a process ends mid-run, the previous completed run remains active.

## Command line and provenance

```sh
python review/runner.py --start 2024-01-01 --end 2026-12-18 --sources wos openalex crossref --out results/annual
python review/benchmark.py --out results/regional
python review/benchmark.py --topic-only --out results/topic-control
python review/benchmark.py --topic-only --start 2024-01-01 --end 2026-12-18 --out results/topic-update
python review/control.py --run results/annual --control results/topic-update --out results/comparison
```

The last two commands audit the regional filter for the same publication years as the annual search. The resulting `topic-only-additions.csv` lists accessions missing from the regional search. The first column flags matching identifiers or titles already in the combined results. The file prioritizes the First Nations search group and visible place terms. It makes no relevance decisions. Load it separately with **Load search** to check for missed records while retaining the same review history.

The benchmark commands use the WoS Starter key. They cover all publication years unless both dates are specified. The runner selects whole publication years in WoS and Scopus, and calendar dates in OpenAlex and Crossref. Use overlapping windows to capture late additions. Every output directory should be new. Add `--resume` for a failed request with the same dates and sources. This reuses OpenAlex pages and reruns other requested sources. For a completed OpenAlex extraction, use `--saved-oa PATH` with its original dates. The path must contain the extraction's raw directory and snapshot.

The source set is recorded in `run.json`. Spot-check raw provider counts and early-access years. `openalex-membership.csv` maps each repeated OpenAlex work to its search groups. `duplicate-links.csv` records additional merges. `check-repeated-titles.csv` lists potential title collisions. `wos-to-screen.csv` checks the archive only. Load the current decision history in the UI to remove adjudicated works and export the remaining queue. Run directories can contain licensed metadata and private information. Keep them out of source control.

OpenAlex offers a shared unauthenticated quota and can stop a run when it is exhausted. The runner also accepts an OpenAlex key. Crossref checks titles containing Nechako and journal-article metadata. WoS and Scopus use API headers on their own HTTPS origins. The software makes read-only searches. No API credentials are sent to the browser.

## Local reference data and links

The repository includes the original library. Supply `--reference PATH` to the runner and benchmarks for a privately enriched reference. To build it, run `review/prepare.py` with a completed OpenAlex `--pilot` JSON and a new `--out` directory. Optional inputs are `--rdf` for the saturation Zotero export, `--portal` for EndNote XML, and `--map` for the cleaned portal JSON. The resulting `reference.json` contains the library and portal comparison fields.

For private research links, put a JSON object mapping short labels to Google Docs or Drive URLs in `review/links.private.json`. Local run files and authenticated server pages include those links. The redistributable standalone download omits them. Drive permissions remain unchanged. Do not commit review results, decisions, local links, password files or access tokens.

## Verification

```sh
python -m pip install -r review/requirements-test.txt
python review/standalone.py
python review/practice.py
python -m unittest discover -s review -v
python review/test_scenarios.py
python review/test_review.py results/annual/Nechako-review.html
```

The last test uses Chromium through Playwright. Install Chromium with Playwright if there is no system copy. The optional `--ris PATH` fixture is the December 2024 deduplicated saturation RIS. Tests use temporary decisions. Run provider checks separately with permission to use the relevant quota.
