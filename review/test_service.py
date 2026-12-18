"""Run with python -m unittest discover -s review. No API requests or real decisions."""

import json
import secrets
import threading
import time
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import control
import openalex_pilot
import practice
import prepare
import providers
import runner
import serve
from fastapi.testclient import TestClient

TODAY = datetime.now(timezone.utc).date()


class Matching(TestCase):
    def test_isolated_practice(self):
        html = practice.build()
        self.assertEqual((prepare.HERE / "Annual-practice.html").read_text(), html)
        self.assertNotIn("drive.google.com/", html)
        self.assertNotIn("docs.google.com/", html)
        self.assertNotIn("10.9999/practice-", prepare.render(prepare.empty_data()))
        self.assertIn("connect-src 'none'", html)

    def test_broader_control(self):
        a = dict(
            ut="WOS:1",
            title="Known record",
            year="2025",
            doi="10.9999/abc",
            evidence="",
            groups="key_places-1",
        )
        b = dict(a, ut="WOS:2", title="Additional study", doi="10.9999/def")
        c = dict(b, ut="WOS:3", year="2027", doi="10.9999/ghi", caution="Check.")
        batch = [a, dict(b, ut="", oa="W123")]
        rows = control.compare([a, b, c], batch, "2024", "2026")
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["combined_match"], "ID in combined results")
        self.assertIn("check title", rows[1]["combined_match"])
        self.assertIn("early access", rows[1]["caution"])
        with self.assertRaises(ValueError):
            control.compare([b, c], batch, "2024", "2026")

    def test_terms(self):
        terms = [t for _, group in openalex_pilot.groups() for t in group]
        self.assertEqual(len(terms), 653)
        self.assertEqual(set(terms), prepare.get_all_terry_terms())
        self.assertIn('ALL=("British Columbia" OR "Canada")', prepare.queryfile())

    def test_control_and_requested_years(self):
        base = providers.query("wos", ["Nechako"], None, None, regional=False)
        self.assertEqual(base, 'TS=("Nechako")')
        self.assertIn("OG=", providers.query("wos", ["Nechako"], None, None))
        self.assertIn(
            "PY=(2024-2026)",
            providers.query("wos", ["Nechako"], date(2024, 1, 1), date(2026, 12, 18)),
        )
        self.assertIn(
            "PUBYEAR < 2027",
            providers.query(
                "scopus", ["Nechako"], date(2024, 1, 1), date(2026, 12, 18)
            ),
        )

    def test_matching(self):
        oa = dict(
            title="A field investigation of regional watershed hydrology",
            journal="Test Journal",
            year="2025",
            authors="Alex Example",
            doi="10.9999/test",
            oa="W123",
            source="OpenAlex",
        )
        wos = dict(
            oa,
            oa="",
            authors="Example, Alex",
            doi="",
            ut="WOS:123",
            source="WoS Starter",
        )
        scopus = dict(oa, oa="", eid="2-s2.0-456", source="Scopus")
        result, log = providers.deduplicate([oa, wos, scopus])
        self.assertEqual(len(result), 1)
        self.assertEqual([r["field"] for r in log], ["bibliography", "doi"])
        self.assertEqual(result[0]["ut"], wos["ut"])
        self.assertEqual(result[0]["eid"], scopus["eid"])
        for changed in [
            dict(doi="10.9999/another"),
            dict(authors="Different, A"),
            dict(year="2026"),
            dict(journal=""),
        ]:
            self.assertEqual(
                len(providers.deduplicate([oa, dict(wos, **changed)])[0]), 2
            )

    def test_conflicting_ids(self):
        a = dict(doi="10.9999/test", ut="WOS:11", source="WoS Starter", title="Example")
        result, _ = providers.deduplicate([a, dict(a, ut="WOS:22")])
        self.assertEqual(len(result), 2)
        self.assertTrue(all(r["collision"] for r in result))

    def test_incomplete_page(self):
        def page(*args):
            return {"metadata": {"total": 4}, "hits": []}

        with TemporaryDirectory() as directory, self.assertRaises(RuntimeError):
            providers.search(
                "wos", TODAY, TODAY, [("key", ["Nechako"])], Path(directory), fetch=page
            )

    @patch("providers.time.sleep")
    def test_paging(self, _):
        def page(provider, params):
            if provider == "scopus":
                n = params["start"] + 1
                return {
                    "search-results": {
                        "opensearch:totalResults": "2",
                        "entry": [
                            {
                                "dc:title": "Demo",
                                "prism:coverDate": "2025-09-01",
                                "eid": f"2-s2.0-{n}",
                            }
                        ],
                    }
                }
            return {
                "metadata": {"total": 2},
                "hits": [
                    {
                        "title": "Demo",
                        "uid": "WOS:" + str(params["page"]),
                        "source": {"publishYear": 2025},
                    }
                ],
            }

        with TemporaryDirectory() as directory:
            for provider in ["scopus", "wos"]:
                results, logs = providers.search(
                    provider,
                    TODAY,
                    TODAY,
                    [("key", ["Nechako"])],
                    Path(directory),
                    fetch=page,
                )
                self.assertEqual(len(logs), 2)
                self.assertEqual([r["year"] for r in results], ["2025", "2025"])

    def test_missing_requested_key(self):
        with (
            TemporaryDirectory() as directory,
            patch.dict("os.environ", {}, clear=True),
        ):
            path = Path(directory) / "new"
            result = runner.run(path, TODAY, TODAY, ["scopus"])
            self.assertTrue(result["incomplete"])
            self.assertFalse((path / "complete").exists())

    def test_private_data_stays_out(self):
        html = prepare.render(prepare.empty_data())
        self.assertNotIn("drive.google.com/", html)
        self.assertNotIn("docs.google.com/", html)
        self.assertNotIn("/*APP*/", html)
        self.assertIn("connect-src 'none'", html)
        self.assertEqual(Path(prepare.HERE / "Nechako-review.html").read_text(), html)


class Server(TestCase):
    def setUp(self):
        tmp = TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path = Path(tmp.name)
        self.auth = ("review", secrets.token_hex(16))
        self.headers = {"X-Nechako-Review": "1"}
        self.payload = {
            "version": 0,
            "events": [
                dict(
                    title="An example",
                    decision="exclude",
                    year="2024",
                    doi="10.9999/abc",
                    reason="Outside the test area",
                    reviewer="Test",
                    date="2026-02-14",
                    stage="Full text",
                )
            ],
        }

    def client(self, search=None):
        app = serve.create_app(self.path, self.auth[1], search=search)
        c = TestClient(app, headers=self.headers)
        c.auth = self.auth
        return c

    def test_auth_version_persistence(self):
        client = self.client()
        self.assertEqual(client.get("/", auth=None).status_code, 401)
        self.assertEqual(
            client.post(
                "/api/decisions", headers={"X-Nechako-Review": "0"}, json=self.payload
            ).status_code,
            403,
        )
        self.assertEqual(
            client.post("/api/decisions", json=self.payload).status_code, 200
        )
        self.assertEqual(
            client.post("/api/decisions", json=self.payload).status_code, 409
        )
        restored = self.client().get("/")
        self.assertEqual(restored.status_code, 200)
        self.assertEqual(restored.headers["cache-control"], "no-store")
        self.assertIn("Outside the test area", restored.text)
        self.assertNotIn(self.auth[1], restored.text)

    def test_invalid_exclusion(self):
        self.payload["events"][0]["reason"] = ""
        self.assertEqual(
            self.client().post("/api/decisions", json=self.payload).status_code, 422
        )

    def test_invalid_request_does_not_start_job(self):
        client = self.client()
        valid = dict(sources=["crossref"], start=str(TODAY), end=str(TODAY))
        for change in (
            {"end": str(TODAY + timedelta(days=1))},
            {"end": str(TODAY - timedelta(days=1))},
            {"sources": ["crossref", "crossref"]},
            {"sources": []},
            {"sources": ["other"]},
        ):
            self.assertEqual(
                client.post("/api/run", json=valid | change).status_code, 422
            )
        self.assertEqual(client.get("/api/status").json()["status"], "idle")

    def test_batch_save_is_atomic(self):
        client = self.client()
        good = self.payload["events"][0]
        bad = dict(good, reason="")
        self.assertEqual(
            client.post(
                "/api/decisions", json=dict(version=0, events=[good, bad])
            ).status_code,
            422,
        )
        self.assertEqual(
            client.post("/api/decisions", json=self.payload).json(), {"version": 1}
        )

    def test_saved_batch_integrity(self):
        folder = self.path / "test"
        folder.mkdir()
        (folder / "complete").touch()
        data = prepare.empty_data()
        data["summary"] = dict(start=str(TODAY), end=str(TODAY), total=0)
        snapshot = folder / "snapshot.json"
        snapshot.write_text(json.dumps(data))
        serve.validate_run(folder, 0)
        with self.assertRaises(ValueError):
            serve.validate_run(folder, 1)
        for broken in [
            dict(data, rows=[{}]),
            dict(data, summary=dict(data["summary"], incomplete=True)),
            dict(data, rows=None),
        ]:
            snapshot.write_text(json.dumps(broken))
            with self.assertRaises(ValueError):
                serve.validate_run(folder)

    def test_run_lock_and_incomplete_search(self):
        gate = threading.Event()

        def failed(*args):
            gate.wait(5)
            return {
                "incomplete": True,
                "sources": {"crossref": {"status": "incomplete"}},
            }

        c = self.client(failed)
        params = dict(sources=["crossref"], start=str(TODAY), end=str(TODAY))
        self.assertEqual(c.post("/api/run", json=params).status_code, 202)
        self.assertEqual(c.post("/api/run", json=params).status_code, 409)
        gate.set()
        for _ in range(80):
            if c.get("/api/status").json()["status"] == "failed":
                break
            time.sleep(0.025)
        self.assertEqual(c.get("/api/status").json()["status"], "failed")
        self.assertFalse((self.path / "active.txt").exists())

    def test_publish_completed_snapshot(self):
        def successful(out, *args):
            out.mkdir(parents=True)
            snapshot = prepare.empty_data()
            snapshot["summary"] = {
                "start": str(TODAY),
                "end": str(TODAY),
                "marker": "completed-mock",
            }
            (out / "snapshot.json").write_text(json.dumps(snapshot))
            (out / "complete").touch()
            return {"incomplete": False}

        c = self.client(successful)
        self.assertEqual(
            c.post(
                "/api/run",
                json=dict(sources=["crossref"], start=str(TODAY), end=str(TODAY)),
            ).status_code,
            202,
        )
        for _ in range(80):
            if c.get("/api/status").json()["status"] == "ready":
                break
            time.sleep(0.025)
        self.assertIn("completed-mock", self.client().get("/").text)
