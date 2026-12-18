"""Measure coverage against the mixed-source archive without inferring exclusions."""

import argparse
import json
import os
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path

import openalex_pilot
import prepare
import providers


def compare(known, rows):
    ids, titles = defaultdict(list), defaultdict(list)
    for r in rows:
        for tag in providers.identifiers(r):
            ids[tag].append(r)
        titles[prepare.fold(r["title"])].append(r)
    output = []
    for item in known:
        method = "not recovered"
        matched = ""
        for tag in providers.identifiers(item):
            if tag in ids:
                method = tag[0]
                matched = ids[tag][0]["ut"]
                break
        if not matched:
            candidates = titles.get(prepare.fold(item["title"]), [])
            if candidates:
                method = "title check"
                matched = " + ".join(c["ut"] for c in candidates)
        output.append(
            dict(
                title=item["title"],
                year=item["year"],
                doi=item["doi"],
                match=method,
                ut=matched,
            )
        )
    return output


def run(out, reference, regional, start=None, end=None):
    if (start is None) != (end is None) or (start and end < start):
        raise ValueError("Specify both dates in chronological order or omit both.")
    out.mkdir(parents=True, exist_ok=True)
    path = out / "request.json"
    spec = {
        "scope": "TS and (TS or OG)" if regional else "TS only",
        "period": "all years" if not start else [start.year, end.year],
        "terms": dict(openalex_pilot.groups()),
    }
    if path.exists() and json.loads(path.read_text()) != spec:
        raise ValueError("Choose a fresh directory for changed settings.")
    path.write_text(json.dumps(spec, indent=2))
    known = (
        json.loads(reference.read_text())["known"]
        if reference
        else prepare.empty_data()["known"]
    )
    all_rows = []
    for name, terms in openalex_pilot.groups():
        file = out / (name + ".complete.json")
        if not file.exists():
            rows, log = providers.search(
                "wos", start, end, [(name, terms)], out, regional=regional
            )
            file.write_text(json.dumps({"rows": rows, "pages": log}))
        batch = json.loads(file.read_text())
        all_rows.extend(batch["rows"])
        print(name, len(batch["rows"]), flush=True)
    for r in all_rows:
        r["doi"] = prepare.normdoi(r["doi"])
    unique, duplicates = providers.deduplicate(all_rows)
    coverage = compare(known, unique)
    summary = dict(
        scope=spec["scope"],
        raw=len(all_rows),
        retained=len(unique),
        merged=len(duplicates),
        wosIDs=len({r["ut"] for r in unique}),
        coverage=dict(Counter(r["match"] for r in coverage)),
    )
    prepare.writecsv(out / "coverage.csv", coverage)
    prepare.writecsv(out / "deduplicated.csv", unique)
    prepare.writecsv(out / "duplicates.csv", duplicates)
    (out / "summary.json").write_text(json.dumps(summary, indent=2))
    print(summary)


if __name__ == "__main__":
    os.umask(0o077)
    providers.load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--reference", type=Path)
    parser.add_argument("--start", type=date.fromisoformat)
    parser.add_argument("--end", type=date.fromisoformat)
    parser.add_argument(
        "--topic-only",
        action="store_true",
        help="Measure coverage before regional filtering",
    )
    args = parser.parse_args()
    run(args.out, args.reference, not args.topic_only, args.start, args.end)
