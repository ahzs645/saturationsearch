"""Check the built HTML in headless Chromium. No external requests or real decisions."""

import argparse
import json
import shutil
from pathlib import Path

from playwright.sync_api import expect, sync_playwright


def run(browser, html, ris):
    errors = []

    def open_page(width=1380):
        p = browser.new_page(
            viewport={"width": width, "height": 930}, accept_downloads=True
        )
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.set_content(html.read_text())
        p.wait_for_selector("#queue button", timeout=10000)
        return p

    p = open_page()

    def file(selector, filename, body):
        p.locator(selector).set_input_files(
            dict(name=filename, mimeType="text/plain", buffer=body.encode())
        )
        expect(p.locator(selector)).to_have_value("")

    def stats():
        return p.evaluate(
            "Object.fromEntries(groups().map(g=>[g,rows.filter(r=>r.group===g).length]))"
        )

    if p.evaluate("!!document.getElementById('source').value"):
        print("Primary database", stats())
        p.locator("#source").select_option("")
    print("Combined", stats())
    assert p.evaluate(
        "visible.every(r=>r.signal==='Nechako' && ['article','data-paper'].includes(r.type))"
    )
    assert p.evaluate("rows.length===DATA.rows.length")
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator("#study summary").click()
    assert p.locator("#trend span").count() == 74
    if p.evaluate("!!DATA.evidence"):
        p.click("#changes")
        print("Public additions", stats())
        p.click("#pilot")
        p.locator("#study summary").click()
        p.click("#citations")
        print("Cited sources", stats())
        assert p.evaluate("incoming.length") == 125
        assert p.evaluate(
            "incoming.some(r=>r.reference==='62' && r.doi==='10.24124/2023/59417')"
        )
        p.click("#pilot")
    else:
        p.locator("#study summary").click()
    if ris:
        p.locator("#file").set_input_files(ris)
        expect(p.locator("#pilot")).to_be_visible()
        print("RIS replay", stats())
        assert (
            stats()["In library"] == 744
            and stats()["Check matches"] == 21
            and stats()["To review"] == 0
        )
    base = p.evaluate("DATA.known")
    old = [r for r in base if r["year"] == "2023"]
    new = p.evaluate("DATA.rows.filter(r=>r.source.includes('Crossref'))")
    if len(new) == 8 and len(old) == 19:
        file("#file", "controlled.json", json.dumps({"records": old + new}))
        print("Same controlled 27 as the legacy test", stats())
        assert stats()["In library"] == 19 and stats()["To review"] == 8
        assert set(p.evaluate("visible.map(r=>r.doi)")) == {r["doi"] for r in new}
    # All records in these tests are synthetic. The app writes nothing to a server.
    sample = 'Title,Year,DOI,UT,Authors,Abstract\r\n"First test, in the Nechako",2026,https://doi.org/10.9999/TeST,WOS:000000000001001,"West, C","River\\nresearch"\r\nSecond item,2025,10.9999/abc,,Smith,Text\r\nDifferent paper,,10.9999/missing,,Miles,Text\r\n'
    sample = sample.replace("\\n", "\n")
    file("#file", "rerun.csv", sample)
    assert stats()["To review"] == 3
    p.fill("#reviewer", "Offline test")
    p.click('[data-action="exclude"]')
    assert stats()["To review"] == 3 and "reason" in p.inner_text("#msg")
    p.fill("#reason", "Synthetic test, outside the study area")
    p.click('[data-action="exclude"]')
    p.locator("#profiling summary").click()
    p.select_option("#theme", "Environment")
    p.fill("#studyArea", "Example watershed")
    p.fill("#populations", "Sample population")
    p.fill("#methods", "Example methods")
    p.fill("#suggestedTerm", "Private suggestion")
    p.fill("#reason", "Confidential comment")
    p.click('[data-action="include"]')
    assert p.input_value("#theme") == ""
    p.click('[data-action="full text"]')
    assert stats()["Full text"] == 1 and stats()["Decided"] == 2
    with p.expect_download() as download:
        p.click("#backup")
    history = download.value.path().read_text()
    assert json.loads(history)["events"][0]["reason"].startswith("Synthetic")
    p.close()
    p = open_page(390)
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    file("#ledger", "history.json", history)
    p.locator("#study summary").click()
    with p.expect_download() as download:
        p.click("#included")
    table = download.value.path().read_text()
    assert "Example watershed" in table and "Environment" in table
    assert "Example methods" in table and "Sample population" in table
    assert not any(
        s in table
        for s in [
            "Confidential comment",
            "Offline test",
            "Private suggestion",
            "outside the study area",
        ]
    )
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    p.locator("#study summary").click()
    file(
        "#file",
        "added.csv",
        sample.replace("https://doi.org/10.9999/TeST", "10.9999/test")
        + "Genuinely new Nechako paper,2026,10.9999/new,,Tang,review\n"
        + "Genuinely new Nechako paper,2026,10.9999/new,,Tang,review\n",
    )
    print("Manual history replay with one fresh item and one duplicate", stats())
    assert (
        stats()["Full text"] == 1
        and stats()["Decided"] == 2
        and stats()["To review"] == 1
    )
    assert p.inner_text("#title") == "Genuinely new Nechako paper"
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert "nechako" in p.inner_text("#warning").lower()
    with p.expect_download() as download:
        p.click("#export")
    assert "10.9999/new" in download.value.path().read_text()
    p.locator("#collections button").filter(has_text="Decided").click()
    assert "outside the study area" in p.inner_text("#voices")
    p.fill("#reviewer", "Offline test")
    p.click('[data-action="reopen"]')
    assert stats()["Decided"] == 1 and stats()["To review"] == 2
    file(
        "#file",
        "check.csv",
        "title,year,doi,authors\nSecond item,2025,10.9999/different,Smith\n",
    )
    assert stats()["Check matches"] == 1
    file(
        "#file",
        "check.ris",
        "TY  - JOUR\nTI  - New article from an old year\nPY  - 1998\nDO  - 10.9999/old\nER  -\n",
    )
    assert stats()["To review"] == 1
    file(
        "#ledger",
        "decisions.csv",
        "title,year,doi,decision,reason,reviewer,stage,date\nNew article from an old year,1998,10.9999/old,exclude,Test,Tester,Title,2026-10-01\nOther article,1996,10.9999/oth,,,,,\n",
    )
    assert stats()["Decided"] == 1
    before = stats()
    file(
        "#ledger",
        "bad.csv",
        "title,year,doi,decision\nNo manual record,2024,10.9999/bad,exclude\n",
    )
    assert before == stats() and "could not be loaded" in p.inner_text("#msg")
    file("#file", "bad.ris", "TY  - JOUR\nTI  - Truncated\n")
    assert before == stats() and "could not be loaded" in p.inner_text("#msg")
    print(
        "Year, stage, evidence, CSV restore, missing reason, reopened decision, conflicting DOI, old backfill, incomplete input and mobile checks passed."
    )
    assert not errors, errors
    p.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("html", type=Path)
    parser.add_argument(
        "--ris", type=Path, help="Optional December 2024 deduplicated saturation RIS"
    )
    args = parser.parse_args()
    with sync_playwright() as engine:
        b = engine.chromium.launch(
            executable_path=shutil.which("chromium"), headless=True
        )
        run(b, args.html, args.ris)
        b.close()
