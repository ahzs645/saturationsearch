"""Read public sources cited in Parkes et al. and audit a completed run without changing it."""

import argparse
import json
import os
import re
import time
import xml.etree.ElementTree as ET
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote, urlsplit
from urllib.request import HTTPRedirectHandler, Request, build_opener

import prepare
import providers

PAPER = "10.1371/journal.pwat.0000263"
GROUP = "5510344"
PUBLIC = f"https://api.zotero.org/groups/{GROUP}/items/top"
ARTICLE = f"https://journals.plos.org/water/article/file?id={PAPER}&type=manuscript"
CROSSREF = f"https://api.crossref.org/works/{PAPER}"


class PlosFile(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        dest = urlsplit(newurl)
        if (
            dest.scheme == "https"
            and dest.netloc == "plos-corpus-prod.storage.googleapis.com"
        ):
            return super().redirect_request(req, fp, code, msg, headers, newurl)
        return None


def fetch(url):
    req = Request(url, headers={"User-Agent": "NechakoLiteratureReview/1.0"})
    with build_opener(PlosFile() if url == ARTICLE else providers.FixedHost()).open(
        req, timeout=60
    ) as reply:
        return reply.read(), reply.headers


def public_library(get=fetch):
    records = []
    total = version = None
    while total is None or len(records) < total:
        blob, headers = get(
            f"{PUBLIC}?format=json&limit=100&start={len(records)}&sort=dateAdded&direction=asc"
        )
        count = int(headers["Total-Results"])
        current = int(headers["Last-Modified-Version"])
        if total is None:
            total, version = count, current
        page = json.loads(blob)
        if (
            (count, current) != (total, version)
            or not page
            or len(records) + len(page) > count
        ):
            raise ValueError(
                "Incomplete or changing public Zotero library. Retry in a fresh directory."
            )
        for item in page:
            if (
                str(item["library"]["id"]) != GROUP
                or item["library"]["type"] != "group"
            ):
                raise ValueError("Unexpected Zotero collection")
            row = item["data"]
            records.append(
                dict(
                    key=item["key"],
                    title=row.get("title", ""),
                    year=item["meta"].get("parsedDate", "")[:4],
                    doi=prepare.normdoi(row.get("DOI")),
                    url=row.get("url", ""),
                    type=row["itemType"],
                    authors="; ".join(
                        c.get("lastName") or c.get("name", "")
                        for c in row.get("creators", [])
                        if c.get("creatorType") == "author"
                    ),
                    journal=row.get("publicationTitle", ""),
                    added=row["dateAdded"][:10],
                )
            )
        if len(records) < total:
            time.sleep(max(0.5, float(headers.get("Backoff", 0))))
    if len({r["key"] for r in records}) != total:
        raise ValueError("Repeated public Zotero key")
    return records, version


def audit_library(known, public):
    by_title = defaultdict(list)
    by_doi = defaultdict(list)
    for i, row in enumerate(known):
        by_title[(prepare.fold(row["title"]), row["year"])].append(i)
        if row["doi"]:
            by_doi[row["doi"]].append(i)
    linked = set()
    additions = []
    for row in public:
        title_year = by_title[prepare.fold(row["title"]), row["year"]]
        by_id = by_doi.get(row["doi"], [])
        # A changed title, date or contradictory identifier requires human review.
        if len(title_year) == 1 and title_year[0] not in linked:
            i = title_year[0]
            old = known[i]
            if (not by_id or by_id == [i]) and not (
                old["doi"] and row["doi"] and old["doi"] != row["doi"]
            ):
                linked.add(i)
                continue
        status = (
            "verify metadata" if by_id or title_year else "additional public record"
        )
        additions.append(dict(row, status=status))
    return additions, [r for i, r in enumerate(known) if i not in linked]


def annual(known):
    series = json.loads((prepare.HERE / "figure5e.json").read_text())["annual"]
    counts = Counter(row["year"] for row in known)
    return [
        dict(year=y, figure5e=n, archive=counts[y], archive_minus_figure=counts[y] - n)
        for y, n in series.items()
    ]


def url_duplicates(public):
    """Flag DOI evidence in publisher links for inspection. Keep every original key."""
    by_doi = defaultdict(list)
    for row in public:
        if row["doi"]:
            by_doi[row["doi"]].append(row["key"])
    pairs = []
    for row in public:
        path = unquote(urlsplit(row["url"]).path).lower().rstrip("/")
        match = re.search(r"/(10\.\d{4,9}/\S+)$", path)
        if not match:
            continue
        identifier = match[1].removesuffix("/full")
        for other in by_doi.get(identifier, []):
            if other != row["key"]:
                pairs.append(
                    dict(
                        doi=identifier,
                        url_key=row["key"],
                        doi_key=other,
                        title=row["title"],
                    )
                )
    return pairs


def content(node):
    return " ".join("".join(node.itertext()).split()) if node is not None else ""


def unbc_id(text):
    found = re.search(r"islandora/object/unbc:(\d+)", unquote(text), re.I)
    return found[1] if found else ""


def cited(xml, metadata, public):
    doc = ET.fromstring(xml)
    if (
        doc.findtext(".//article-id[@pub-id-type='doi']") != PAPER
        or metadata["DOI"].lower() != PAPER
    ):
        raise ValueError("Unexpected seed paper")
    # Crossref splits citation 54 into two fragments. Follow the numbered JATS list.
    enriched = {x["key"]: x for x in metadata["reference"] if x.get("key")}
    refs = doc.findall("./back/ref-list/ref")
    if len(refs) != 125 or {r.findtext("label") for r in refs} != {
        str(i) for i in range(1, 126)
    }:
        raise ValueError(
            "Check the published reference list before updating the parser."
        )
    # For six unstructured theses the article gives the author, title, year and UNBC object.
    objects = {unbc_id(r["url"]): r for r in public if unbc_id(r["url"])}
    result = []
    for ref in refs:
        m = ref.find("mixed-citation")
        label = ref.findtext("label")
        source = content(m)
        cr = enriched.get(ref.get("id"), {})
        title = content(m.find("article-title")) or content(m.find("chapter-title"))
        year = m.findtext("year", "")
        authors = "; ".join(content(n) for n in m.findall("name"))
        doi = prepare.normdoi(cr.get("DOI"))
        basis = "Crossref reference" if doi else ""
        if (
            doi
            and title
            and cr.get("article-title")
            and prepare.fold(title) != prepare.fold(cr["article-title"])
        ):
            doi, basis = "", "Crossref title differs. Check DOI."
        kind = m.get("publication-type", "")
        journal = content(m.find("source"))
        obj = unbc_id(source)
        if obj and re.search(r"Masters Thesis", source, re.I):
            kind = "thesis"
            authors, title = re.split(
                r"[.,] ",
                re.split(r"\. Masters Thesis", source, flags=re.I)[0],
                maxsplit=1,
            )
            year = re.search(r"; (\d{4})\.", source)[1]
            if obj in objects:
                doi = objects[obj]["doi"]
                basis = "Same UNBC repository object in Zotero"
            elif obj == "59417" and label == "62":
                # Crossref title and author checked against McKinnon, ref. 62.
                doi = "10.24124/2023/59417"
                basis = "UNBC object and Crossref title and author"
        result.append(
            dict(
                reference=label,
                title=title or source,
                doi=doi,
                year=year,
                authors=authors,
                type=kind,
                journal=journal,
                source=f"Parkes et al. (2024), ref. {label}",
                evidence=source,
                identifier_source=basis,
                terms=", ".join(
                    prepare.terms[m]
                    for m in prepare.places(prepare.fold(title or source))
                ),
            )
        )
    return result


def compare(citations, public, batch, portal):
    def index(rows):
        return (
            {r["doi"] for r in rows if r.get("doi")},
            {prepare.fold(r["title"]) for r in rows if r["title"]},
        )

    indexes = [
        index(public),
        index(batch),
        index([dict(doi=d, title=t) for d, t in portal]),
    ]
    for r in citations:
        for field, (ids, titles) in zip(["zotero", "search", "portal"], indexes):
            r[field] = (
                "DOI"
                if r["doi"] in ids
                else "check title"
                if prepare.fold(r["title"]) in titles
                else ""
            )
        hints = [f"{k} · {r[k]}" for k in ("zotero", "portal") if r[k]]
        if not r["doi"]:
            hints.append("Check citation details and versions before deciding.")
        if r["reference"] in ("50", "87"):
            hints.append("References 50 and 87 may describe the same strategic plan.")
        r["caution"] = " ".join(hints)
    citations.sort(
        key=lambda r: (
            bool(r["zotero"] or r["search"]),
            not bool(r["terms"]),
            not bool(r["doi"]),
            int(r["reference"]),
        )
    )


def audit(run, out):
    if not (run / "complete").is_file():
        raise ValueError("Select a completed batch")
    data = json.loads((run / "snapshot.json").read_text())
    if out.exists():
        raise ValueError("Use a fresh directory. The original batch is preserved.")
    xml, _ = fetch(ARTICLE)
    cr, _ = fetch(CROSSREF)
    public, version = public_library()
    refs = cited(xml, json.loads(cr)["message"], public)
    return save(run, out, data, public, version, refs)


def save(run, out, data, public, version, refs):
    known = data["known"]
    additions, unlinked = audit_library(known, public)
    duplicates = url_duplicates(public)
    for item in additions:
        if item["doi"] == "10.1186/s12913-024-11402-4":
            item["caution"] = (
                "The publisher describes rural sites in Queensland, Australia. Verify whether this record belongs in the Nechako collection."
            )
    compare(refs, public, data["rows"], data["portal"])
    out.mkdir(parents=True)
    table = annual(known)
    stamp = datetime.now(timezone.utc).isoformat()
    info = dict(
        checked=stamp,
        version=version,
        publicCount=len(public),
        linked=len(known) - len(unlinked),
        additions=additions,
        duplicateHints=duplicates,
        citations=refs,
    )
    data["evidence"] = info
    details = dict(
        paper=PAPER,
        group=GROUP,
        checked=stamp,
        zoteroVersion=version,
        publicCount=len(public),
        urlDuplicatePairs=len(duplicates),
        matched=info["linked"],
        unlinked=len(unlinked),
        additionalOrChanged=len(additions),
        figureTotal=sum(r["figure5e"] for r in table),
        yearDifferences=[r["year"] for r in table if r["archive_minus_figure"]],
        referenceCount=len(refs),
        referenceMatches=dict(Counter(r["zotero"] or "unresolved" for r in refs)),
        sourceRun=json.loads((run / "run.json").read_text())["startedUTC"],
    )
    for filename, rows in [
        ("annual-comparison", table),
        ("zotero-duplicate-checks", duplicates),
        ("cited-sources", refs),
        ("zotero-additions", additions),
        ("archive-unlinked", unlinked),
    ]:
        prepare.writecsv(out / (filename + ".csv"), rows)
    for filename, obj in [
        ("evidence-audit", details),
        ("snapshot", data),
        ("reference", {k: data[k] for k in ("known", "portal", "evidence")}),
    ]:
        (out / (filename + ".json")).write_text(
            json.dumps(obj, ensure_ascii=False, indent=2)
        )
    (out / "run.json").write_bytes((run / "run.json").read_bytes())
    (out / "Nechako-review.html").write_text(prepare.render(data))
    (out / "complete").write_text(stamp)
    print(json.dumps(details, indent=2))
    return details


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    audit(args.run, args.out)
