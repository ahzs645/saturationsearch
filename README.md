# Nechako watershed literature review

This repository maintains the annual saturation search, article matching and manual review queue. The interface handles screening and keeps a reusable record of decisions. The map and portal visualization are separate downstream tools.

**[Download the review interface](review/Nechako-review.html)** · [Operating guide](review/README.md) · [Methods and results](review/METHODS.md) · [Search terms](src/utils/terry_search_terms.py)

On GitHub open the HTML file, choose **Download raw file**, then open it locally. Use **Try five sample records** to verify the workflow or **Load search** to select one or more RIS, CSV, TSV or JSON exports. The standalone file includes the existing 766-row comparison library, runs offline and needs no API keys. It contains no private decision history. Use **Download WoS search** to get the six topic groups and the regional query.

## Start a review

To rehearse an annual update, [download the 2027–2029 practice file](review/Annual-practice.html) and open it in a browser. It uses fictional records and keeps your changes in that tab. Switch to 2029 and select **Review history** to resolve an earlier full-text request missing from that year's search. See the [scenario results](review/SCENARIOS.md).

1. Load a new search and the latest approved decision history. The app checks identifiers first and keeps uncertain matches visible.
2. Review **To review**, **Check matches** and **Full text**. A record missing from the archive needs a decision. Record a reason when excluding it.
3. Use **Review history** to access earlier batches. Save the JSON history before closing an offline session. Reload it on the next run. The optional private server saves decisions automatically.
4. Check included papers against the current portal before upload. The review app makes no changes to the portal or Zotero.

## Run searches and deduplicate

Use Python 3.10 or newer from the repository root. Configure provider credentials through environment variables or a private `.env` file. Supported names include `WOS_API_KEY`, `SCOPUS_API_KEY` and `OPENALEX_API_KEY`. Keep secrets out of Git, HTML, logs and command arguments.

```sh
python3 -m venv .venv
. .venv/bin/activate
python -m pip install -r review/requirements.txt
python review/runner.py --out results/update --start 2024-01-01 --sources wos openalex crossref
```

Open `results/update/Nechako-review.html`. Add `scopus` to the source list on a host with Elsevier access. Use a fresh output directory per run. If you omit `--sources`, the runner selects OpenAlex, Crossref and licensed providers with configured keys. Check `run.json` before using a result. Failed searches exit with an error and never replace the active server queue.

## Check the published method and public collection

The [2024 PLOS Water study](https://doi.org/10.1371/journal.pwat.0000263) combined database searching with publications supplied by researchers. To compare a completed search against [public Zotero](https://www.zotero.org/groups/5510344/nechako_watershed_saturation_search_public/library) and inspect the paper's 125 cited sources, run the following read-only check.

```sh
python review/evidence.py --run results/update --out results/checked
```

Open `results/checked/Nechako-review.html` and expand **Published method and library checks**. The [operating guide](review/README.md) explains how to screen the additional sources and export metadata. The standalone download includes the Figure 5e comparison. Live comparison results and decision histories stay private.

**Coverage matters.** Web of Science Starter restricts which fields can be queried. Use the All Fields worksheet in the institutional interface for a reference export. The API approximation is documented in [Methods and results](review/METHODS.md). Keep the original unfiltered exports for validation.

## Run privately on a server

Set a strong `NECHAKO_REVIEW_PASSWORD` in the server environment. The service binds to loopback and supports a single review team. Use an SSH tunnel or an authenticated HTTPS reverse proxy. The [operating guide](review/README.md) covers backups, access, concurrency and optional private source links.

```sh
python review/serve.py --state results/server --run results/update
```

## Maintain the workflow

The [review directory](review/) contains the provider clients, deduplication logic, audit exports, interface and tests. Rebuild the standalone download with `python review/standalone.py` whenever the template, app, baseline or search terms change. The tests check that the committed HTML is current.

The [earlier implementation notes](https://github.com/ahzs645/saturationsearch/blob/c3013e91b2c82d1fcffc473ad5b6fa3420367754/README.md) and legacy scripts remain available for comparison. Avoid using `scripts/build_exclusion_list.py` and `scripts/find_new_articles.py` for screening. Their historical assumptions can suppress unseen articles. Use `review/runner.py` for new work.
