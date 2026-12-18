"""Offline regression checks for the published comparison and public library."""

import json
from unittest import TestCase
from unittest.mock import patch

import evidence
import prepare


class PublishedChecks(TestCase):
    def test_doi_in_publisher_link(self):
        a = dict(
            doi="",
            key="A",
            title="An older title",
            url="https://example.org/doi/abs/10.9999/A",
        )
        b = dict(a, doi="10.9999/a", key="B", title="A variant")
        pairs = evidence.url_duplicates([a, b])
        self.assertEqual([(p["url_key"], p["doi_key"]) for p in pairs], [("A", "B")])
        self.assertEqual(a["doi"], "")

    def test_figure5e(self):
        data = prepare.empty_data()
        rows = evidence.annual(data["known"])
        self.assertEqual(len(rows), 74)
        self.assertEqual(sum(r["figure5e"] for r in rows), 761)
        self.assertEqual(sum(r["archive"] for r in rows), 761)
        self.assertEqual(
            {
                r["year"]: r["archive_minus_figure"]
                for r in rows
                if r["archive_minus_figure"]
            },
            {"1979": -1, "1994": 1, "2005": 1, "2006": -1},
        )
        self.assertEqual(sum(r["year"] < "1950" for r in data["known"]), 5)

    def test_public_library_keeps_ambiguities(self):
        r = dict(
            title="A field investigation of regional watershed hydrology",
            year="2023",
            doi="10.9999/a",
        )
        changes, missing = evidence.audit_library(
            [r],
            [
                dict(r, doi="10.9999/b"),
                dict(r, year="2024"),
                dict(r, title="Other paper", doi="10.9999/c"),
            ],
        )
        self.assertEqual(missing, [r])
        self.assertEqual(
            [c["status"] for c in changes],
            ["verify metadata", "verify metadata", "additional public record"],
        )
        self.assertEqual(evidence.audit_library([dict(r, doi="")], [r]), ([], []))

    @patch("evidence.time.sleep")
    def test_zotero_page_integrity(self, _):
        def make(key, version=1):
            return (
                json.dumps(
                    [
                        dict(
                            library=dict(id=5510344, type="group"),
                            key=key,
                            meta={"parsedDate": "2021-02-01"},
                            data={
                                "title": key,
                                "dateAdded": "2024-04-01",
                                "itemType": "journalArticle",
                            },
                        )
                    ]
                ),
                {"Total-Results": "2", "Last-Modified-Version": str(version)},
            )

        for second in [make("A"), make("B", version=2)]:
            pages = iter([make("A"), second])
            with self.assertRaises(ValueError):
                evidence.public_library(lambda url: next(pages))
        pages = iter([make("A"), make("B")])
        items, version = evidence.public_library(lambda url: next(pages))
        self.assertEqual((len(items), version), (2, 1))

    def test_citation_provenance(self):
        self.assertEqual(
            evidence.unbc_id("https://unbc.arcabc.ca/islandora/object/unbc%3A59417."),
            "59417",
        )
        row = dict(
            title="A specific paper", doi="10.9999/new", reference="62", terms="Nechako"
        )
        evidence.compare(
            [row],
            [dict(row, doi="10.9999/other")],
            [],
            [("10.9999/new", "Archived title")],
        )
        self.assertEqual(
            (row["zotero"], row["search"], row["portal"]), ("check title", "", "DOI")
        )
        self.assertNotIn("decision", row)
