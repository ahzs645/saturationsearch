"""Optional public-index pilot. Only public geography terms and dates go to OpenAlex."""

import argparse
import hashlib
import json
import sys
import time
import urllib.parse
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.utils.terry_search_terms import TERRY_SEARCH_TERMS


def groups():
    seen = set()
    for name, terms in TERRY_SEARCH_TERMS.items():
        distinct = []
        for term in terms:
            if term.casefold() not in seen:
                seen.add(term.casefold())
                distinct.append(term)
        for k in range(0, len(distinct), 38):
            yield f"{name}-{k // 38 + 1}", distinct[k : k + 38]


def fetch(url, dest):
    if dest.exists():
        return json.loads(dest.read_text())
    from providers import get

    time.sleep(0.4)
    parsed = urllib.parse.urlsplit(url)
    if (parsed.scheme, parsed.netloc, parsed.path) != (
        "https",
        "api.openalex.org",
        "/works",
    ):
        raise ValueError("Unexpected OpenAlex request")
    data = get("openalex", dict(urllib.parse.parse_qsl(parsed.query)))
    tmp = dest.with_suffix(".part")
    tmp.write_text(json.dumps(data))
    tmp.replace(dest)
    return data


def search(out, start, end):
    out.mkdir(exist_ok=True, parents=True)
    manifest = []
    merged = {}
    for group, terms in groups():
        search = (
            "("
            + " OR ".join('"' + s + '"' for s in terms)
            + ') AND ("British Columbia" OR Canada)'
        )
        params = {
            "filter": f"title_and_abstract.search:{search},from_publication_date:{start},to_publication_date:{end}",
            "per_page": 200,
            "select": "id,doi,title,publication_year,publication_date,type,authorships,primary_location,abstract_inverted_index,language,is_retracted",
        }
        expected = None
        found = set()
        for page in range(1, 51):
            params["page"] = page
            url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
            filename = (
                group + "-" + hashlib.sha256(url.encode()).hexdigest()[:14] + ".json"
            )
            data = fetch(url, out / filename)
            if expected is None:
                expected = data["meta"]["count"]
            if expected != data["meta"]["count"]:
                raise RuntimeError("Changing index count for " + group)
            if any(row["id"] in found for row in data["results"]):
                raise RuntimeError("Repeated page entry for " + group)
            for row in data["results"]:
                found.add(row["id"])
                merged.setdefault(row["id"], dict(row, groups=[]))["groups"].append(
                    group
                )
            manifest.append(
                dict(
                    group=group,
                    page=page,
                    terms=terms,
                    url=url,
                    cache=filename,
                    hits=len(data["results"]),
                    expected=expected,
                )
            )
            if len(found) == expected:
                break
            if not data["results"]:
                break
        print(group, len(terms), len(found), expected, flush=True)
        if len(found) != expected:
            raise RuntimeError("Incomplete search for " + group)
    print("Unique works", len(merged))
    output = dict(
        start=str(start), end=str(end), manifest=manifest, works=list(merged.values())
    )
    (out / "pilot.json").write_text(json.dumps(output, ensure_ascii=False))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument(
        "--out",
        type=Path,
        required=True,
        help="Use a fresh folder for a new snapshot. The same folder resumes a run.",
    )
    p.add_argument("--start", type=date.fromisoformat, default=date(2024, 1, 1))
    p.add_argument("--end", type=date.fromisoformat, default=date.today())
    args = p.parse_args()
    if args.start > args.end:
        p.error("Check the date range")
    search(args.out, args.start, args.end)
