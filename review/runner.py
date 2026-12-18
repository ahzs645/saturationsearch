"""Run and reconcile configured providers. Keep incomplete batches out of the active queue."""

import argparse
import collections
import json
import os
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import openalex_pilot
import prepare
import providers

HERE = Path(__file__).resolve().parent
NAMES = ("openalex", "crossref", "wos", "scopus")


def configured():
    return [
        name
        for name in NAMES
        if name in ("crossref", "openalex") or providers.key(name)
    ]


def enrich(row):
    row["doi"] = prepare.normdoi(row.get("doi"))
    matched = prepare.places(prepare.fold(row["title"] + " " + row.get("evidence", "")))
    row["terms"] = ", ".join(prepare.terms[m] for m in matched)
    row["signal"] = (
        "Nechako"
        if "nechako" in matched
        else ("Other place" if matched else "Provider only")
    )
    if row.get("type", "").lower() in ("article", "journal article", "data paper"):
        row["type"] = "article"
    for name in [
        "ut",
        "eid",
        "oa",
        "type",
        "language",
        "region",
        "evidence",
        "caution",
        "note",
        "groups",
    ]:
        row.setdefault(name, "")
    return row


def reconcile(out, oa, additions, report, manifest):
    # The source JSON and the page-level logs remain unchanged for later audit.
    input_rows = [dict(r, ut="", eid="") for r in oa["rows"]]
    input_rows.extend(enrich(r) for r in additions)
    rows, audit = providers.deduplicate(input_rows)
    rows.sort(
        key=lambda r: (
            {"Nechako": 0, "Other place": 1, "Provider only": 2, "Unverified": 3}[
                r["signal"]
            ],
            r["type"] not in ("article", "data-paper"),
        )
    )
    # Preserve Web of Science dates independently from online-first publication dates.
    library_ids = {tag for ref in oa["known"] for tag in providers.identifiers(ref)}
    library_titles = {prepare.fold(ref["title"]) for ref in oa["known"]}
    by_uid = {r["ut"]: r for r in additions if r.get("ut")}
    wos_rows = []
    wos_titles = collections.Counter(
        prepare.fold(r["title"]) for r in rows if r.get("ut") and r["title"]
    )
    for row in rows:
        if not row.get("ut"):
            continue
        original = by_uid[row["ut"]]
        row["wos_year"] = original.get("year", "")
        if (
            row["wos_year"]
            and not report["start"][:4] <= row["wos_year"] <= report["end"][:4]
        ):
            row["caution"] += " Year outside request. Check early access."
        status = "review"
        if row.get("collision"):
            status = "check identifiers"
        elif any(tag in library_ids for tag in providers.identifiers(row)):
            status = "in library"
        elif (
            prepare.fold(row["title"]) in library_titles
            or wos_titles[prepare.fold(row["title"])] > 1
        ):
            status = "check title"
        wos_rows.append(
            dict(
                archive_status=status,
                **row,
                decision="",
                reviewer="",
                stage="",
                date="",
                reason="",
            )
        )
    prepare.writecsv(out / "wos-reconciled.csv", wos_rows)
    prepare.writecsv(
        out / "wos-to-screen.csv",
        [r for r in wos_rows if r["archive_status"] != "in library"],
    )
    report["woSArchiveComparison"] = dict(
        collections.Counter(r["archive_status"] for r in wos_rows)
    )
    report["mergeBasis"] = dict(collections.Counter(r["field"] for r in audit))
    report["crossIndexWoS"] = sum(bool(r.get("ut") and r.get("oa")) for r in rows)
    summary = dict(oa["summary"])
    summary.update(
        start=report["start"],
        end=report["end"],
        total=len(rows),
        sources=report["sources"],
        merged=len(audit),
        openAlexRepeatHits=sum(
            v["hits"] for v in report["sources"].values() if v["status"] == "complete"
        )
        - len(input_rows),
        incomplete=report["incomplete"],
        crossrefMatched=sum(a["source"] == "Crossref" for a in audit),
    )
    if report.get("pageReuse"):
        summary["pageReuse"] = report["pageReuse"]
    # Ingestion counts include overlaps within OpenAlex groups and the title/abstract supplement.
    fetched = sum(
        v["hits"] for v in report["sources"].values() if v["status"] == "complete"
    )
    groups = collections.defaultdict(list)
    for r in rows:
        title = prepare.fold(r["title"])
        if title:
            groups[title].append(r)
    repeated = [
        dict(
            normalized_title=k,
            title=r["title"],
            year=r["year"],
            doi=r["doi"],
            oa=r["oa"],
            ut=r["ut"],
            eid=r["eid"],
            source=r["source"],
        )
        for k, bucket in groups.items()
        if len(bucket) > 1
        for r in bucket
    ]
    report.update(
        rawHits=fetched,
        openAlexRepeatHits=fetched - len(input_rows),
        additionalMerges=len(audit),
        retained=len(rows),
        conflictingRows=sum(bool(r.get("collision")) for r in rows),
        repeatedTitleGroups=sum(len(b) > 1 for b in groups.values()),
        repeatedTitleRows=len(repeated),
    )
    if fetched < len(input_rows) or fetched - report["openAlexRepeatHits"] - len(
        audit
    ) != len(rows):
        raise RuntimeError("Unbalanced counts")
    prepare.writecsv(out / "duplicate-links.csv", audit)
    prepare.writecsv(out / "check-repeated-titles.csv", repeated)
    prepare.write_bundle(out, dict(oa, rows=rows, summary=summary), manifest)
    (out / "run.json").write_text(json.dumps(report, indent=2))
    print(json.dumps(report, indent=2), flush=True)
    return report


def run(out, start, end, sources, reference=None, *, saved_oa=None, resume=False):
    if (
        len(set(sources)) != len(sources)
        or not sources
        or any(x not in NAMES for x in sources)
        or end < start
    ):
        raise ValueError("Check the requested sources and dates")
    if out.exists() and not resume:
        raise ValueError("Use a new output directory for each run")
    out.mkdir(parents=True, exist_ok=True)
    raw = out / "raw"
    raw.mkdir(exist_ok=True)
    spec = {"start": str(start), "end": str(end), "requested": sources}
    marker = out / "request.json"
    if resume and (
        not marker.exists()
        or json.loads(marker.read_text()) != spec
        or (out / "complete").exists()
    ):
        raise ValueError("Only an interrupted job with an identical request can resume")
    marker.write_text(json.dumps(spec))
    report = dict(
        spec,
        startedUTC=datetime.now(timezone.utc).isoformat(),
        sources={},
        incomplete=False,
    )
    oa = prepare.empty_data()
    if reference:
        seed = json.loads(reference.read_text())
        oa.update(known=seed["known"], portal=seed["portal"])
        if seed.get("evidence"):
            oa["evidence"] = seed["evidence"]
    extra, manifest = [], []
    for name in NAMES:
        if name not in sources:
            report["sources"][name] = {
                "status": "not requested" if name in configured() else "key unavailable"
            }
            continue
        try:
            if name == "openalex":
                folder = saved_oa or (out / "openalex")
                if not saved_oa:
                    cmd = [
                        sys.executable,
                        str(HERE / "refresh.py"),
                        "--out",
                        str(folder),
                        "--start",
                        str(start),
                        "--end",
                        str(end),
                    ]
                    if reference:
                        cmd.extend(["--reference", str(reference)])
                    if resume and folder.exists():
                        cmd.append("--resume")
                    with (out / "openalex.log").open("a") as log:
                        p = subprocess.run(cmd, stdout=log, stderr=log, timeout=1800)
                    if p.returncode:
                        raise RuntimeError(
                            "OpenAlex did not complete. Inspect the local openalex.log."
                        )
                snapshot = json.loads((folder / "snapshot.json").read_text())
                meta = snapshot["summary"]
                if (meta["start"], meta["end"]) != (str(start), str(end)):
                    raise ValueError("OpenAlex period mismatch")
                if (folder / "page-sources.json").exists():
                    report["pageReuse"] = dict(
                        collections.Counter(
                            json.loads(
                                (folder / "page-sources.json").read_text()
                            ).values()
                        )
                    )
                pages = json.loads((folder / "raw" / "pilot.json").read_text())[
                    "manifest"
                ]
                supplement = json.loads(
                    (folder / "raw" / "supplement.json").read_text()
                )["results"]
                hits = sum(m["hits"] for m in pages) + len(supplement)
                if len(snapshot["rows"]) != meta["total"] or meta["hits"] != hits - len(
                    supplement
                ):
                    raise ValueError("OpenAlex counts do not reconcile")
                if saved_oa:
                    report["openAlexInput"] = "previously retrieved snapshot"
                (out / "supplement-search.txt").write_text(
                    (folder / "supplement-search.txt").read_text()
                )
                log = []
                for m in pages:
                    page = json.loads((folder / "raw" / m["cache"]).read_text())
                    for r in page["results"]:
                        log.append(
                            {
                                "oa": r["id"].split("/")[-1],
                                "group": m["group"],
                                "page": m["page"],
                            }
                        )
                log.extend(
                    {"oa": r["id"].split("/")[-1], "group": "supplement", "page": ""}
                    for r in supplement
                )
                if len(log) != hits or {x["oa"] for x in log} != {
                    r["oa"] for r in snapshot["rows"]
                }:
                    raise ValueError("OpenAlex IDs do not reconcile")
                prepare.writecsv(out / "openalex-membership.csv", log)
                manifest = pages
                oa.update(rows=snapshot["rows"], summary=meta)
                if not reference:
                    oa.update(known=snapshot["known"], portal=snapshot["portal"])
                    if snapshot.get("evidence"):
                        oa["evidence"] = snapshot["evidence"]
                report["sources"][name] = dict(
                    status="complete", hits=hits, unique=len(oa["rows"])
                )
            else:
                records, log = providers.search(
                    name, start, end, openalex_pilot.groups(), raw
                )
                (out / (name + "-search.json")).write_text(json.dumps(log, indent=2))
                extra.extend(records)
                report["sources"][name] = dict(status="complete", hits=len(records))
        except (
            RuntimeError,
            ValueError,
            KeyError,
            TypeError,
            OSError,
            subprocess.TimeoutExpired,
        ) as exc:
            # Raw payloads and provider secrets must never enter the served summary.
            reason = str(exc) if isinstance(exc, RuntimeError) else type(exc).__name__
            report["sources"][name] = dict(status="incomplete", error=reason)
            report["incomplete"] = True
        (out / "run.json").write_text(json.dumps(report, indent=2))
    if any(v["status"] == "complete" for v in report["sources"].values()):
        reconcile(out, oa, extra, report, manifest)
        if not report["incomplete"]:
            (out / "complete").write_text(datetime.now(timezone.utc).isoformat())
    return report


if __name__ == "__main__":
    os.umask(0o077)
    providers.load_env()
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--start", type=date.fromisoformat, default=date(2024, 1, 1))
    parser.add_argument(
        "--end", type=date.fromisoformat, default=datetime.now(timezone.utc).date()
    )
    parser.add_argument("--sources", nargs="+", choices=NAMES, default=configured())
    parser.add_argument("--reference", type=Path)
    parser.add_argument(
        "--saved-oa",
        type=Path,
        help="Use a completed OpenAlex snapshot for these dates, retaining its provenance",
    )
    parser.add_argument("--resume", action="store_true")
    args = parser.parse_args()
    result = run(
        args.out,
        args.start,
        args.end,
        args.sources,
        args.reference,
        saved_oa=args.saved_oa,
        resume=args.resume,
    )
    if result["incomplete"]:
        sys.exit("Incomplete run. See run.json. Do not replace the current queue.")
