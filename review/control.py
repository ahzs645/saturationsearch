"""Compare a dated topic-only WoS control with a completed regional batch."""

import argparse
import csv
import json
import os
from collections import Counter
from pathlib import Path

import prepare
import providers


def compare(control, batch, start, end):
    accessions = {r["ut"] for r in batch if r.get("ut")}
    seen = {r["ut"] for r in control}
    if not all(seen) or len(seen) != len(control):
        raise ValueError("Control requires distinct Web of Science accessions")
    if accessions - seen:
        raise ValueError(
            "Regional records missing from control. Verify dates and indexes."
        )
    primary = {tag for r in batch for tag in providers.identifiers(r)}
    titles = {prepare.fold(r["title"]) for r in batch if r["title"]}
    extra = [r for r in control if r["ut"] not in accessions]
    repeated = Counter(prepare.fold(r["title"]) for r in extra if r["title"])
    output = []
    for row in extra:
        row = row.copy()
        title = prepare.fold(row["title"])
        text = prepare.fold(row["title"] + " " + row["evidence"])
        places = prepare.places(text)
        overlap = "no ID or title match"
        if any(tag in primary for tag in providers.identifiers(row)):
            overlap = "ID in combined results"
        elif title and title in titles:
            overlap = "check title in combined results"
        cautions = [row.pop("caution", "")]
        if repeated[title] > 1:
            cautions.append("Repeated title in topic-only results. Check versions.")
        if not start <= row["year"] <= end:
            cautions.append("Check early access and publication year.")
        if overlap != "no ID or title match":
            cautions.append(overlap + ".")
        output.append(
            dict(
                combined_match=overlap,
                terms=", ".join(prepare.terms[k] for k in places),
                caution=" ".join(cautions).strip(),
                **row,
                decision="",
                reviewer="",
                date="",
                stage="",
                reason="",
            )
        )
    output.sort(
        key=lambda row: (
            "first_nations-" not in row["groups"],
            not row["terms"],
            row["title"],
        )
    )
    return output


def run(folder, control, out):
    if not (folder / "complete").exists():
        raise ValueError("Select a complete batch.")
    report = json.loads((folder / "run.json").read_text())
    spec = json.loads((control / "request.json").read_text())
    start, end = report["start"][:4], report["end"][:4]
    if (
        report["sources"]["wos"]["status"] != "complete"
        or spec["scope"] != "TS only"
        or spec["period"] != [int(start), int(end)]
    ):
        raise ValueError(
            "Select a regional WoS batch and a topic-only control for the same years."
        )
    with (control / "deduplicated.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        entries = list(csv.DictReader(stream))
    snapshot = json.loads((folder / "snapshot.json").read_text())
    extra = compare(entries, snapshot["rows"], start, end)
    out.mkdir(parents=True, exist_ok=False)
    prepare.writecsv(out / "topic-only-additions.csv", extra)
    print(
        len(extra),
        "additional accessions",
        dict(Counter(r["combined_match"] for r in extra)),
    )


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--control", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    run(args.run, args.control, args.out)
