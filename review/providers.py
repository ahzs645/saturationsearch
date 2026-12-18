"""Read-only searches. Keys are sent in headers only to the provider's own HTTPS origin."""

import json
import os
import re
import time
from pathlib import Path
from urllib import error, parse, request

KEYS = {
    "wos": ("WOS_API_KEY", "CLARIVATE_API_KEY", "WEB_OF_SCIENCE_API_KEY", "wos"),
    "scopus": ("SCOPUS_API_KEY", "ELSEVIER_API_KEY", "elsevier", "elseviet"),
    "openalex": ("OPENALEX_API_KEY",),
}
URLS = {
    "wos": "https://api.clarivate.com/apis/wos-starter/v1/documents",
    "scopus": "https://api.elsevier.com/content/search/scopus",
    "crossref": "https://api.crossref.org/works",
    "openalex": "https://api.openalex.org/works",
}


def load_env():
    path = Path(__file__).resolve().parents[1] / ".env"
    if path.is_file():
        from dotenv import load_dotenv

        load_dotenv(path, override=False, interpolate=False)


def key(provider):
    for name in KEYS.get(provider, ()):
        value = os.getenv(name, "").strip()
        if value and not value.startswith(("your_", "<")):
            return value
    return ""


class FixedHost(request.HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def get(provider, params):
    headers = {
        "Accept": "application/json",
        "User-Agent": "NechakoLiteratureReview/1.0",
    }
    secret = key(provider)
    if provider in ("wos", "scopus"):
        if not secret:
            raise ValueError(f"Missing {KEYS[provider][0]}")
        headers["X-ApiKey" if provider == "wos" else "X-ELS-APIKey"] = secret
    if provider == "openalex" and secret:
        headers["Authorization"] = "Bearer " + secret
    req = request.Request(
        URLS[provider] + "?" + parse.urlencode(params), headers=headers
    )
    for attempt in range(3):
        try:
            with request.build_opener(FixedHost()).open(req, timeout=60) as reply:
                return json.load(reply)
        except error.HTTPError as exc:
            if exc.code not in (500, 502, 503, 504) or attempt == 2:
                raise RuntimeError(
                    f"{provider} HTTP {exc.code}. Run incomplete."
                ) from None
        except (error.URLError, TimeoutError, ConnectionError):
            if attempt == 2:
                raise RuntimeError(
                    f"{provider} connection failed. Run incomplete."
                ) from None
        time.sleep(3 * (attempt + 1))


def query(provider, terms, start, end, regional=True):
    places = " OR ".join(f'"{t}"' for t in terms)
    region = '"British Columbia" OR "Canada"'
    if provider == "wos":
        # Starter rejects ALL. The original ALL worksheet stays available separately.
        result = f"TS=({places})"
        if regional:
            result += f" AND (TS=({region}) OR OG=({region}))"
        if start is not None:
            years = (
                str(start.year)
                if start.year == end.year
                else f"{start.year}-{end.year}"
            )
            result += f" AND PY=({years})"
        return result
    if provider == "scopus":
        return (
            f"TITLE-ABS-KEY({places}) AND ALL({region}) AND "
            f"PUBYEAR > {start.year - 1} AND PUBYEAR < {end.year + 1}"
        )
    raise ValueError("Unsupported provider")


def converted(provider, raw):
    if provider == "wos":
        source = raw.get("source") or {}
        authors = (raw.get("names") or {}).get("authors") or []
        return dict(
            title=raw.get("title"),
            ut=raw.get("uid"),
            year=source.get("publishYear"),
            authors="; ".join(
                a.get("displayName") or a.get("wosStandard") or "" for a in authors
            ),
            journal=source.get("sourceTitle"),
            doi=(raw.get("identifiers") or {}).get("doi"),
            evidence=" ".join((raw.get("keywords") or {}).get("authorKeywords") or []),
            type=(raw.get("types") or [""])[0],
            source="WoS Starter",
        )
    if provider == "scopus":
        return dict(
            title=raw.get("dc:title"),
            eid=raw.get("eid"),
            year=(raw.get("prism:coverDate") or "")[:4],
            authors=raw.get("dc:creator"),
            journal=raw.get("prism:publicationName"),
            doi=raw.get("prism:doi"),
            type=raw.get("subtypeDescription"),
            source="Scopus",
        )
    return dict(
        title=(raw.get("title") or [""])[0],
        year=raw["published"]["date-parts"][0][0],
        authors="; ".join(
            a.get("family") or a.get("name") or "" for a in raw.get("author", [])
        ),
        journal=(raw.get("container-title") or [""])[0],
        doi=raw.get("DOI"),
        type="article",
        source="Crossref",
    )


def search(provider, start, end, groups, directory, fetch=get, *, regional=True):
    """Never produce a completed result when a requested page or identifier is missing."""
    results, log = [], []
    checks = [("nechako-title", ["Nechako"])] if provider == "crossref" else groups
    for label, terms in checks:
        seen, expected, page = set(), None, 1
        while True:
            if provider == "crossref":
                params = {
                    "query.title": "Nechako",
                    "filter": f"from-pub-date:{start},until-pub-date:{end},type:journal-article",
                    "rows": 100,
                    "offset": len(seen),
                }
            elif provider == "wos":
                params = {
                    "q": query(provider, terms, start, end, regional),
                    "db": "WOS",
                    "page": page,
                    "limit": 50,
                }
            else:
                params = {
                    "query": query(provider, terms, start, end),
                    "count": 25,
                    "start": len(seen),
                    "view": "STANDARD",
                }
            data = fetch(provider, params)
            if provider == "wos":
                count, entries = int(data["metadata"]["total"]), data.get("hits") or []
            elif provider == "scopus":
                meta = data["search-results"]
                count = int(meta["opensearch:totalResults"])
                entries = (meta.get("entry") or []) if count else []
            else:
                count, entries = (
                    int(data["message"]["total-results"]),
                    data["message"]["items"],
                )
            if expected is None:
                expected = count
            if count != expected or (not entries and len(seen) != count):
                raise RuntimeError(f"{provider} incomplete page in {label}")
            for item in entries:
                row = converted(provider, item)
                field = {"wos": "ut", "scopus": "eid", "crossref": "doi"}[provider]
                uid = row.get(field)
                if not uid or uid in seen:
                    raise RuntimeError(f"{provider} missing or repeated ID in {label}")
                seen.add(uid)
                row["groups"] = label
                results.append({k: str(v or "") for k, v in row.items()})
            (directory / f"{provider}-{label}-{page}.json").write_text(
                json.dumps(data, ensure_ascii=False)
            )
            log.append(
                dict(
                    group=label,
                    page=page,
                    returned=len(entries),
                    expected=count,
                    params=params,
                )
            )
            if len(seen) == count:
                break
            if len(seen) > count or page >= 250:
                raise RuntimeError(f"{provider} pagination limit in {label}")
            page += 1
            time.sleep(0.5)
        time.sleep(0.5)
    return results, log


def identifiers(row):
    for field, pattern in (
        ("doi", r"10\.\d{4,9}/\S+"),
        ("ut", r"WOS:[\w.-]+"),
        ("eid", r"2-s2\.0-\d+"),
        ("oa", r"W\d+"),
    ):
        if re.fullmatch(pattern, row.get(field) or "", re.I):
            yield field, row[field]


def fingerprint(r):
    """For a missing DOI require title, journal, year and the same first author's full name."""
    from prepare import fold

    title = fold(r.get("title", ""))
    journal = fold(r.get("journal", ""))
    lead = fold(r.get("authors", "").split(";")[0]).split()
    if len(title) < 35 or not journal or not r.get("year") or len(lead) < 2:
        return None
    return title, journal, str(r["year"]), tuple(sorted(lead))


def deduplicate(rows):
    """Merge compatible identifiers or unique fully corroborated bibliographies."""
    from collections import defaultdict

    output, links, audit = [], {}, []
    citations = defaultdict(set)
    for incoming in rows:
        row = dict(incoming)
        ids = list(identifiers(row))
        hits = {links[k] for k in ids if k in links}
        basis = next((k for k in ids if k in links), None)
        fingerprint_key = fingerprint(row)
        if not hits and fingerprint_key and len(citations[fingerprint_key]) == 1:
            i = next(iter(citations[fingerprint_key]))
            candidate = output[i]
            # Only bridge independent sources, and never override a conflicting ID.
            if (not row.get("doi") or not candidate.get("doi")) and not any(
                candidate.get(k) for k, _ in ids
            ):
                hits = {i}
                basis = (
                    "bibliography",
                    row.get("ut") or row.get("eid") or row.get("oa") or row["title"],
                )
        if len(hits) == 1:
            index = next(iter(hits))
            old = output[index]
            if not old.get("collision") and not any(
                old.get(k) and old[k] != v for k, v in ids
            ):
                audit.append(
                    dict(
                        source=row["source"],
                        matched_to=old["source"],
                        field=basis[0],
                        value=basis[1],
                        title=row["title"],
                        group=row.get("groups", ""),
                        doi=old.get("doi") or row.get("doi"),
                        oa=old.get("oa", ""),
                        ut=row.get("ut") or old.get("ut", ""),
                        eid=row.get("eid") or old.get("eid", ""),
                    )
                )
                warnings = [old.get("caution", ""), row.get("caution", "")]
                if basis[0] == "bibliography":
                    warnings.append(
                        "Cross-index match by exact normalized title, year, journal and first author. Verify the DOI."
                    )
                if row.get("year") and old.get("year") and row["year"] != old["year"]:
                    warnings.append(
                        row["source"]
                        + " lists "
                        + row["year"]
                        + ". Check online and issue dates."
                    )
                old["caution"] = " ".join(dict.fromkeys(w for w in warnings if w))
                for field in row:
                    if not old.get(field):
                        old[field] = row[field]
                for field in ("source", "groups"):
                    old[field] = " + ".join(
                        dict.fromkeys(
                            v
                            for item in (old, row)
                            for v in item.get(field, "").split(" + ")
                            if v
                        )
                    )
                for k in ids:
                    links[k] = index
                if fingerprint_key:
                    citations[fingerprint_key].add(index)
                continue
        if hits:
            row["collision"] = True
            for i in hits:
                output[i]["collision"] = True
        for k in ids:
            links[k] = len(output)
        if fingerprint_key:
            citations[fingerprint_key].add(len(output))
        output.append(row)
    return output, audit
