"""Create the offline review package using the saved search definition."""

import argparse
import csv
import json
import re
import sys
import unicodedata
import xml.etree.ElementTree as ET
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT))
from src.utils.terry_search_terms import (
    KNOWN_FALSE_POSITIVE_TERMS,
    build_terry_wos_query_parts,
    get_all_terry_terms,
)


def fold(text):
    plain = "".join(
        c
        for c in unicodedata.normalize("NFKD", text.casefold())
        if not unicodedata.combining(c)
    )
    return re.sub(r"[\W_]+", " ", plain).strip()


terms = {fold(t): t for t in sorted(get_all_terry_terms(), reverse=True)}
lengths = sorted({len(s.split()) for s in terms}, reverse=True)
starts = {s.split()[0] for s in terms}
notes = json.loads((HERE / "pilot_notes.json").read_text())


def places(norm):
    words = norm.split()
    seen = {}
    for i, w in enumerate(words):
        if w in starts:
            for n in lengths:
                name = " ".join(words[i : i + n])
                if name in terms:
                    seen[name] = None
    return list(seen)


warnings = {fold(k): v for k, v in KNOWN_FALSE_POSITIVE_TERMS.items()}


def normdoi(d):
    return re.sub(r"^https?://(?:dx\.)?doi\.org/", "", (d or "").strip().lower())


def openalex(row, source):
    title = row["title"] or ""
    loc = row["primary_location"] or {}
    words = sorted(
        (n, t)
        for t, positions in (row["abstract_inverted_index"] or {}).items()
        for n in positions
    )
    abstract = " ".join(t for n, t in words)
    norm = fold(title + " " + abstract)
    matched = places(norm)
    region = bool(re.search(r"\b(canada|british columbia)\b", norm))
    names = [
        (a["author"] or {}).get("display_name", "") or "" for a in row["authorships"]
    ]
    signal = (
        "Nechako"
        if "nechako" in matched
        else ("Other place" if matched else "Unverified")
    )
    # A title match and a short fragment make the queue useful offline.
    # There is no classifier or decision in the matching code.
    at = (
        next((i for i, (_, w) in enumerate(words) if "nechako" in w.lower()), None)
        if matched
        else 0
    )
    if at is None:
        first = {m.split()[0] for m in matched}
        at = next((i for i, (_, w) in enumerate(words) if fold(w) in first), 0)
    lo = max(0, at - 12)
    snippet = " ".join(t for n, t in words[lo : at + 17]) if matched else ""
    if snippet:
        snippet = (
            ("… " if lo else "") + snippet + (" …" if at + 17 < len(words) else "")
        )
    cues = [
        terms[m] + " also occurs elsewhere (" + warnings[m] + ")."
        for m in matched
        if m in warnings
    ]
    if not matched:
        cues.append(
            "No literal place match in available text. Check stemming or missing metadata."
        )
    if not region:
        cues.append("Regional phrase not visible in available title or abstract.")
    if row["language"] != "en":
        cues.append("Check language against the protocol.")
    if row["is_retracted"]:
        cues.append("Index marks this work retracted.")
    return dict(
        title=title,
        year=str(row["publication_year"] or ""),
        doi=normdoi(row["doi"]),
        authors="; ".join(names[:6]) + (" et al." if len(names) > 6 else ""),
        journal=(loc.get("source") or {}).get("display_name", "") or "",
        oa=row["id"].split("/")[-1],
        type=row["type"],
        language=row["language"] or "",
        source=source,
        signal=signal,
        terms=", ".join(terms[m] for m in matched),
        region="yes" if region else "check",
        evidence=snippet,
        caution=" ".join(cues),
        groups=", ".join(row.get("groups", [])),
        note=notes.get(row["id"].split("/")[-1], ""),
    )


def writecsv(path, rows):
    if not rows:
        return
    with path.open("w", encoding="utf-8-sig", newline="") as fp:
        columns = dict.fromkeys(k for r in rows for k in r)
        out = csv.DictWriter(fp, fieldnames=list(columns))
        out.writeheader()
        for r in rows:
            out.writerow(
                {
                    k: "'" + v
                    if isinstance(v, str) and re.match(r"^\s*[=@+\-]", v)
                    else v
                    for k, v in r.items()
                }
            )


def queryfile():
    q = build_terry_wos_query_parts()
    return "\n\n".join(
        [
            "Web of Science Core Collection  |  Nechako search reconstruction",
            "Use Advanced Search in an empty history with lemmatization on. Run each TS line separately, then combine the sets using the numbers assigned in your history. This uses the six groups saved in terry_search_terms.py. This All Fields worksheet requires validation in the WoS web interface. The Starter API only ran an approximation.",
            *q,
            "#1 OR #2 OR #3 OR #4 OR #5 OR #6",
            'ALL=("British Columbia" OR "Canada")',
            "#7 AND #8",
            "For a yearly slice, intersect the final set with the chosen publication year. For example, use #9 AND PY=2025. Keep an unrestricted run for late indexing. Export full records with accession number, DOI, title, year, authors, keywords and abstract in RIS or CSV. Record the index editions, date, filters, count and all pages. Topic includes Keywords Plus. No language or year filter was added to the reconstruction.",
        ]
    )


def run(args):
    out = args.out
    out.mkdir(parents=True, exist_ok=True)
    seed = json.loads(args.reference.read_text()) if args.reference else None
    base = (
        []
        if seed
        else json.loads((ROOT / "data/baseline_766_articles.json").read_text())
    )
    known = [
        dict(
            title=r["title"],
            year=str(r["year"]),
            doi=normdoi(r["doi"]),
            authors="; ".join(r["authors"][:1]),
            source="April 2024 library",
        )
        for r in base
    ]
    # A Zotero RDF export can retain IDs that are absent from EndNote XML.
    if seed:
        known = seed["known"]
    additions = []
    if args.rdf:
        by_title = {(r["title"], r["year"]): r for r in known}
        for node in ET.parse(args.rdf).getroot():
            key = (node.findtext("{*}title", ""), node.findtext("{*}date", "")[:4])
            item = by_title.get(key)
            if not item:
                continue
            for tag, field, expr in [
                ("description", "doi", r"(?i)DOI: (10[.]\d{4,9}/\S+)"),
                ("coverage", "ut", r"(WOS:\d+)"),
            ]:
                m = re.fullmatch(expr, node.findtext("{*}" + tag, "").strip())
                if m and not item.get(field):
                    item[field] = normdoi(m[1]) if field == "doi" else m[1]
                    additions.append(
                        dict(
                            title=key[0],
                            year=key[1],
                            field=field,
                            value=item[field],
                            source=args.rdf.name,
                        )
                    )
        writecsv(out / "recovered-ids.csv", additions)
    portal = seed["portal"] if seed else []
    if args.portal:
        for r in ET.parse(args.portal).findall("records/record"):
            portal.append(
                [
                    normdoi(r.findtext("electronic-resource-num")),
                    r.findtext("titles/title", ""),
                ]
            )
    if args.map:
        portal.extend(["", r["title"]] for r in json.loads(args.map.read_text()))
    inputdata = json.loads(args.pilot.read_text())
    rows = {r["id"]: openalex(r, "OpenAlex · regional") for r in inputdata["works"]}
    primary = len(rows)
    if args.supplement:
        supp = json.loads(args.supplement.read_text())
        if supp["meta"]["count"] != len(supp["results"]):
            raise ValueError("Incomplete supplement")
        for r in supp["results"]:
            if r["id"] in rows:
                rows[r["id"]]["source"] = "OpenAlex · both searches"
            else:
                rows[r["id"]] = openalex(r, "OpenAlex · Nechako only")
    cr = set()
    if args.crossref:
        items = json.loads(args.crossref.read_text())["message"]
        if items["total-results"] != len(items["items"]):
            raise ValueError("Incomplete Crossref result")
        cr = {normdoi(r["DOI"]) for r in items["items"]}
        for r in rows.values():
            if r["doi"] in cr:
                r["source"] += " + Crossref"
    articles = ("article", "data-paper")

    def priority(r):
        return (
            ["Nechako", "Other place", "Unverified"].index(r["signal"]),
            r["type"] not in articles,
            "nechako" not in r["title"].lower(),
            -int(r["year"] or 0),
            r["title"],
        )

    records = sorted(rows.values(), key=priority)
    counts = Counter((r["signal"], r["type"] in articles) for r in records)
    manifest = inputdata["manifest"]
    summary = {
        "start": inputdata["start"],
        "end": inputdata["end"],
        "pages": len(manifest),
        "groups": len(set(m["group"] for m in manifest)),
        "hits": sum(m["hits"] for m in manifest),
        "regionalUnique": primary,
        "supplementOnly": len(rows) - primary,
        "total": len(rows),
        "crossrefMatched": len(cr & {r["doi"] for r in records}),
    }
    print(summary, counts)
    print(
        "duplicate DOIs",
        [(d, n) for d, n in Counter(r["doi"] for r in records).items() if d and n > 1][
            :10
        ],
    )
    print(
        "exact title repeats",
        sum(n > 1 for t, n in Counter(fold(r["title"]) for r in records).items() if t),
    )
    summary["additionalDOIs"] = sum(x["field"] == "doi" for x in additions)
    summary["additionalUTs"] = sum(x["field"] == "ut" for x in additions)
    data = dict(
        known=known,
        portal=portal,
        rows=records,
        summary=summary,
        vocabulary=list(terms.items()),
    )
    if seed and seed.get("evidence"):
        data["evidence"] = seed["evidence"]
    write_bundle(out, data, manifest)


def render(data, server=False):
    data = dict(
        data,
        worksheet=queryfile(),
        publication=json.loads((HERE / "figure5e.json").read_text()),
    )
    private = HERE / "links.private.json"
    if private.is_file() and (server or data["summary"]):
        data["resources"] = json.loads(private.read_text())
    html = (
        (HERE / "index.html")
        .read_text()
        .replace("/*APP*/", (HERE / "app.js").read_text())
    )
    if server:
        html = html.replace("connect-src 'none'", "connect-src 'self'")
    return html.replace(
        "/*DATA*/",
        json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace(
            "<", r"\u003c"
        ),
    )


def empty_data():
    base = json.loads((ROOT / "data/baseline_766_articles.json").read_text())
    known = [
        dict(
            title=r["title"],
            year=str(r["year"]),
            doi=normdoi(r["doi"]),
            authors="; ".join(r["authors"][:1]),
        )
        for r in base
    ]
    return dict(
        known=known, portal=[], rows=[], summary={}, vocabulary=list(terms.items())
    )


def write_bundle(out, data, manifest):
    records = data["rows"]
    articles = ("article", "data-paper")
    (out / "reference.json").write_text(
        json.dumps(
            {k: data[k] for k in ("known", "portal", "evidence") if k in data},
            ensure_ascii=False,
        )
    )
    (out / "snapshot.json").write_text(json.dumps(data, ensure_ascii=False))
    (out / "WoS-search.txt").write_text(queryfile())
    writecsv(
        out / "search-log.csv",
        [
            dict(
                group=m["group"],
                page=m["page"],
                returned=m["hits"],
                expected_in_group=m["expected"],
                url=m["url"],
            )
            for m in manifest
        ],
    )
    for name, subset in [
        ("all-hits", records),
        (
            "review-articles",
            [
                r
                for r in records
                if r["signal"] in ("Nechako", "Other place") and r["type"] in articles
            ],
        ),
        (
            "first-pass",
            [r for r in records if r["signal"] == "Nechako" and r["type"] in articles],
        ),
        (
            "place-matches",
            [r for r in records if r["signal"] in ("Nechako", "Other place")],
        ),
    ]:
        writecsv(
            out / (name + ".csv"),
            [
                dict(r, decision="", reviewer="", date="", stage="", reason="")
                for r in subset
            ],
        )
    (out / "decision-template.csv").write_text(
        "title,year,doi,ut,eid,oa,authors,decision,reviewer,date,stage,reason\n"
    )
    (out / "Nechako-review.html").write_text(render(data))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    for arg in [
        "pilot",
        "out",
        "portal",
        "map",
        "supplement",
        "crossref",
        "rdf",
        "reference",
    ]:
        p.add_argument("--" + arg, type=Path, required=arg in ("pilot", "out"))
    run(p.parse_args())
