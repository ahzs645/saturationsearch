"""Rebuild a supplemental OpenAlex review queue. A new directory starts a fresh run."""

import argparse
import json
from datetime import date
from pathlib import Path
from urllib.parse import urlencode

import openalex_pilot
import prepare


def refresh():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument("--end", type=date.fromisoformat, default=date.today())
    parser.add_argument(
        "--resume",
        action="store_true",
        help="Reuse the same date range and cached pages of an interrupted job.",
    )
    parser.add_argument(
        "--reference", type=Path, default=Path(__file__).with_name("reference.json")
    )
    args = parser.parse_args()
    if args.end < args.start:
        parser.error("End precedes start")
    if args.out.exists() and not args.resume:
        parser.error(
            "Choose a new output folder or pass --resume for an interrupted job."
        )
    reference = args.reference if args.reference.is_file() else None
    if (
        reference is None
        and not (prepare.ROOT / "data/baseline_766_articles.json").exists()
    ):
        parser.error("Missing comparison library. Use the reference.json from the kit.")
    cache = args.out / "raw"
    cache.mkdir(parents=True, exist_ok=True)
    dates = cache / "dates.json"
    period = {"start": str(args.start), "end": str(args.end)}
    if dates.exists() and json.loads(dates.read_text()) != period:
        parser.error("Dates changed. Choose a fresh directory.")
    dates.write_text(json.dumps(period))
    openalex_pilot.search(cache, args.start, args.end)
    params = {
        "filter": f"title_and_abstract.search:nechako,from_publication_date:{args.start},to_publication_date:{args.end}",
        "per_page": 200,
        "select": "id,doi,title,publication_year,publication_date,type,authorships,primary_location,abstract_inverted_index,language,is_retracted",
    }
    rows = []
    urls = []
    expected = None
    for page in range(1, 51):
        if page > 1:
            params["page"] = page
        urls.append("https://api.openalex.org/works?" + urlencode(params))
        response = openalex_pilot.fetch(urls[-1], cache / f"supplement-{page}.json")
        if expected is None:
            expected = response["meta"]["count"]
        rows.extend(response["results"])
        if len(rows) >= expected or not response["results"]:
            break
    if len(rows) != expected or len({r["id"] for r in rows}) != expected:
        raise RuntimeError("Incomplete supplementary results")
    supplement = cache / "supplement.json"
    supplement.write_text(json.dumps({"meta": {"count": expected}, "results": rows}))
    (args.out / "supplement-search.txt").write_text("\n".join(urls))
    prepare.run(
        argparse.Namespace(
            pilot=cache / "pilot.json",
            supplement=supplement,
            reference=reference,
            out=args.out,
            crossref=None,
            portal=None,
            map=None,
            rdf=None,
        )
    )
    print("Review file", args.out / "Nechako-review.html")
    print("Load your saved decisions there to compare against this run.")


if __name__ == "__main__":
    refresh()
