"""Annual review regressions in Chromium. No real decisions, uploads or external requests."""

import argparse
import csv
import io
import json
import secrets
import shutil
import socket
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from tempfile import TemporaryDirectory

import practice
import prepare
import serve
import uvicorn
from playwright.sync_api import expect, sync_playwright

HERE = Path(__file__).resolve().parent


def send(page, records, name="search.json", field="#file"):
    content = records if isinstance(records, str) else json.dumps(records)
    page.locator(field).set_input_files(
        dict(name=name, mimeType="text/plain", buffer=content.encode())
    )
    expect(page.locator(field)).to_have_value("")


def download(page, selector):
    with page.expect_download() as saved:
        page.click(selector)
    return saved.value.path().read_text(encoding="utf-8-sig")


def counts(p):
    return p.evaluate(
        "Object.fromEntries(groups().map(k=>[k,rows.filter(r=>r.group===k).length]))"
    )


def decide(p, kind):
    p.fill("#reviewer", "Simulated")
    if kind == "exclude":
        p.fill("#reason", "Outside the simulated review")
    p.click('[data-action="' + kind + '"]')


def exercise(p):
    p.set_content((HERE / "Annual-practice.html").read_text())
    assert counts(p) == {
        "To review": 2,
        "Full text": 1,
        "Decided": 2,
        "Check matches": 0,
        "In library": 0,
    }
    expect(p.locator("#run")).to_contain_text("1 merged")
    assert p.evaluate("visible.map(r=>r.year)") == ["2028", "2019"]
    p.get_by_text("2027 search", exact=True).click()
    assert counts(p)["To review"] == 0 and counts(p)["Decided"] == 2
    p.get_by_text("2029 search", exact=True).click()
    assert counts(p)["To review"] == 1 and counts(p)["Full text"] == 0
    expect(p.locator("#historyView")).to_contain_text("1 open")
    p.click("#historyView")
    assert counts(p)["Full text"] == 1
    expect(p.locator("#voices")).to_contain_text("Confirm which communities")
    decide(p, "include")
    p.click("#historyView")
    expect(p.locator("#title")).to_contain_text("follow-up")
    p.get_by_text("2028 search", exact=True).click()
    assert counts(p)["Decided"] == 3 and counts(p)["To review"] == 2
    p.get_by_text("Reset practice").click()
    assert counts(p)["Full text"] == 1
    assert p.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert not p.locator("#backup").is_visible()
    print(
        "Practice 2027–29 · duplicate, late indexing, missing full text, return to batch, reset"
    )


def offline(p):
    html = (HERE / "Nechako-review.html").read_text()
    p.set_content(html)
    sample = practice.record(
        11, "Synthetic study about winter in a small northern watershed"
    )
    a = dict(sample, ut="WOS:011")
    b = dict(sample, doi="10.9999/distinct", ut="WOS:012")
    blank = dict(sample, doi="")
    send(p, [blank])
    decide(p, "exclude")
    send(p, [a, b])
    assert counts(p)["Check matches"] == 2 and counts(p)["Decided"] == 0
    send(p, [a, dict(a, ut=b["ut"])])
    assert counts(p)["Check matches"] == 2
    assert p.locator('[data-action="exclude"]').is_disabled()
    # Use a new document to isolate the next history.
    p.reload()
    p.set_content(html)
    send(p, [a, b])
    decide(p, "include")
    decide(p, "exclude")
    assert counts(p)["Decided"] == 2
    p.click("#historyView")
    assert counts(p)["Decided"] == 2
    p.click("#historyView")
    previous = download(p, "#backup")
    send(p, previous, "saved.json", "#ledger")
    assert p.evaluate("events.length") == 2
    # If a supplied title belongs to a different identified work, require verification.
    other = dict(b, title="An unrelated field report from a different research group")
    assert p.evaluate(
        """([a,b])=>{
        const lookup=index([standard(a), standard(b)]);
        return !!match(standard({...a,title:b.title}),lookup).warning;
    }""",
        [a, other],
    )
    send(
        p,
        "title,ut,decision,reviewer,date,stage,reason\nAnother title,WOS:011,exclude,Two,2028-04-01,Full text,Conflict\n",
        "conflict.csv",
        "#ledger",
    )
    assert (
        p.evaluate("events.length") == 2 and "conflict" in p.inner_text("#msg").lower()
    )
    send(p, "title,doi,year\nBad,10.9999/bad\n", "bad.csv")
    assert counts(p)["Decided"] == 2 and "could not be loaded" in p.inner_text("#msg")
    send(p, "TY  - JOUR\nTI  - Incomplete\nTY  - JOUR\nTI  - New\nER  -\n", "bad.ris")
    assert counts(p)["Decided"] == 2 and "could not be loaded" in p.inner_text("#msg")
    send(p, "Title\tDOI\tYear\tUT\nLate\t10.9999/late\t1980\t\n", "late.tsv")
    assert counts(p)["To review"] == 1 and p.inner_text("#title") == "Late"
    print(
        "Conflicts · bibliographic ambiguity, reused DOI, distinct versions, overlapping accessions, duplicate restore, malformed files and empty TSV cells"
    )
    items = [
        dict(
            practice.record(100 + i, "Seasonal review " + str(i)),
            year=str(2027 + i % 2),
        )
        for i in range(151)
    ]
    send(p, items)
    p.select_option("#years", "2028")
    p.click("#next")
    table = list(csv.DictReader(io.StringIO(download(p, "#export"))))
    assert len(table) == 75 and all(r["year"] == "2028" for r in table)
    send(p, [dict(sample, doi="10.9999/formula", title="=1+2", authors="@example")])
    exported = download(p, "#export")
    assert "'=1+2" in exported and "'@example" in exported
    print(
        "Filtered export · 151 works, 75 matches across three pages, spreadsheet-safe text"
    )


def aliases(p):
    p.set_content((HERE / "Nechako-review.html").read_text())
    row = practice.record(
        44, "An example of an article given a DOI after first screening"
    )
    send(p, [dict(row, doi="")])
    decide(p, "full text")
    send(p, [dict(row, ut="WOS:044")])
    assert counts(p)["Full text"] == 1
    decide(p, "include")
    assert p.evaluate("lastDecisions(events).length") == 1
    prefix = download(p, "#backup")
    send(p, [dict(row, doi="", title="Corrected journal title", ut="WOS:044")])
    assert counts(p)["Decided"] == 1
    decide(p, "reopen")
    assert counts(p)["To review"] == 1
    revised = download(p, "#backup")
    p.reload()
    p.set_content((HERE / "Nechako-review.html").read_text())
    for ledger in [prefix, revised, prefix]:
        send(p, ledger, "previous.json", "#ledger")
    assert p.evaluate("events.length") == 3
    send(p, [row])
    assert (
        counts(p)["To review"] == 1 and p.evaluate("active.prior.decision") == "reopen"
    )
    print(
        "Identity changes · title → DOI + accession → changed title, reopening and ordered backup restore"
    )


def backtest(p, path):
    data = json.loads(path.read_text())
    subset = {
        y: [r for r in data["rows"] if r.get("year") == y]
        for y in ("2024", "2025", "2026")
    }
    assert all(subset.values()), "Use a snapshot covering 2024–2026."
    p.set_content((HERE / "Nechako-review.html").read_text())
    result = p.evaluate(
        """(years)=>{
      const all=[],ledger=[],report=[];
      for(const [year,raw] of Object.entries(years)){
        const batch=raw.map(r=>standard(r));
        const older=all.length;
        all.push(...batch);
        const classified=classify(collapse(all),ledger,false);
        const kept=classified.filter(r=>r.prior).length;
        const unexpected=classified.filter(r=>r.year===year && r.prior).length;
        const clean=batch.filter(r=>ids(r).length);
        report.push({year,older,replayed:kept,added:batch.length,unexpected,stable:clean.length});
        for (const [i,r] of clean.entries())ledger.push(validateEvent({...r,decision:["include","exclude","full text"][i%3],reason:"Simulation only",stage:"Simulation",reviewer:"Synthetic",date:year+"-12-31"}));
      }
      return report;
    }""",
        subset,
    )
    print("Saved search replay with simulated decisions", result)
    for m in result:
        assert (
            not m["unexpected"]
            and m["replayed"] == m["older"]
            and m["added"] == m["stable"]
        )
    # A separate holdout checks the boundary before the 2024 update.
    known = data["known"]
    history = [r for r in known if r["year"] != "2023"]
    tested = [r for r in known if r["year"] == "2023"]
    matched = p.evaluate(
        """([held,archive])=>{
       const lookup=index(archive.map(r=>standard(r)));
       return held.filter(r=>match(standard(r),lookup).row).length;
    }""",
        [tested, history],
    )
    assert matched == 0
    print(
        "2023 holdout",
        len(tested),
        "tested against",
        len(history),
        "archive rows, 0 hidden",
    )


@contextmanager
def local_service(directory, search):
    """Temporary state and generated credentials. No calls to live providers."""
    password = secrets.token_hex(20)
    app = serve.create_app(directory, password, search=search)
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        server = uvicorn.Server(
            uvicorn.Config(app, access_log=False, log_level="error")
        )
        thread = threading.Thread(
            target=server.run, kwargs={"sockets": [sock]}, daemon=True
        )
        thread.start()
        try:
            for _ in range(120):
                if server.started:
                    break
                time.sleep(0.05)
            assert server.started
            yield (
                f"http://127.0.0.1:{port}/",
                dict(username="review", password=password),
            )
        finally:
            server.should_exit = True
            thread.join(8)


def team(browser, errors):
    phases = iter(["initial", "truncated", "failed", "zero"])

    def search(out, start, end, sources, reference):
        phase = next(phases)
        out.mkdir(parents=True)
        snapshot = prepare.empty_data()
        if phase == "failed":
            raise TimeoutError("Synthetic provider timeout")
        if phase == "initial":
            row = practice.record(
                90, "Study for a two-reviewer simulation", str(start.year)
            )
            snapshot["rows"] = [
                dict(row, signal="Nechako", source="Crossref", ut="", oa="", eid="")
            ]
        size = len(snapshot["rows"])
        snapshot["summary"] = dict(
            start=str(start),
            end=str(end),
            total=size,
            sources={"crossref": dict(status="complete", hits=size)},
        )
        prepare.write_bundle(out, snapshot, [])
        if phase == "truncated":
            (out / "snapshot.json").write_text('{"rows":[')
        (out / "complete").touch()
        return dict(
            incomplete=False, retained=size, sources=snapshot["summary"]["sources"]
        )

    def run(p):
        for box in p.locator("#options input").all():
            if box.is_enabled():
                box.set_checked(box.get_attribute("value") == "crossref")
        p.click("#runNow")

    def page(ctx, url):
        p = ctx.new_page()
        p.on("pageerror", lambda e: errors.append(str(e)))
        p.goto(url)
        return p

    with TemporaryDirectory() as state:
        with local_service(state, search) as (url, auth):
            ctx = browser.new_context(http_credentials=auth)
            p = page(ctx, url)
            run(p)
            p.locator("#reload").click(timeout=12000)
            expect(p.locator("#title")).to_contain_text("two-reviewer")
            q = page(ctx, url)
            decide(p, "full text")
            expect(p.locator("#historyStatus")).to_contain_text(
                "Saved to the review server"
            )
            decide(q, "exclude")
            expect(q.locator("#historyStatus")).to_contain_text("Another reviewer")
            fallback = json.loads(download(q, "#backup"))
            assert fallback["events"][0]["decision"] == "exclude"
            q.reload()
            assert counts(q)["Full text"] == 1 and counts(q)["Decided"] == 0
            # Reload each time to avoid matching a stale status from a previous failure.
            previous = (Path(state) / "active.txt").read_text()
            for _ in range(2):
                run(p)
                expect(p.locator("#runNow")).to_be_enabled(timeout=12000)
                expect(p.locator("#progress")).to_contain_text(
                    "incomplete", timeout=12000
                )
                p.reload()
                assert (Path(state) / "active.txt").read_text() == previous
                assert counts(p)["Full text"] == 1
            run(p)
            p.locator("#reload").click(timeout=12000)
            expect(p.locator("#run")).to_contain_text("0 distinct")
            expect(p.locator("#historyView")).to_contain_text("1 open")
            ctx.close()
        with local_service(state, search) as (url, auth):
            ctx = browser.new_context(http_credentials=auth)
            p = page(ctx, url)
            expect(p.locator("#run")).to_contain_text("0 distinct")
            p.click("#historyView")
            assert counts(p)["Full text"] == 1
            decide(p, "include")
            expect(p.locator("#historyStatus")).to_contain_text(
                "Saved to the review server"
            )
            p.reload()
            p.click("#historyView")
            assert counts(p)["Decided"] == 1
            ctx.close()
        print(
            "Server · concurrent reviewers, recovery download, damaged snapshot, timeout, zero hits, restart and completed full text"
        )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--snapshot",
        type=Path,
        help="Optional private 2024–26 snapshot for historical replay",
    )
    args = parser.parse_args()
    errors = []
    with sync_playwright() as api:
        browser = api.chromium.launch(
            executable_path=shutil.which("chromium"), headless=True
        )
        for test in [exercise, offline, aliases, backtest]:
            if test == backtest and not args.snapshot:
                continue
            p = browser.new_page(
                viewport=dict(width=390 if test == exercise else 1320, height=900)
            )
            p.set_default_timeout(9000)
            p.on("pageerror", lambda e: errors.append(str(e)))
            if test == backtest:
                test(p, args.snapshot)
            else:
                test(p)
            p.close()
        team(browser, errors)
        browser.close()
    assert not errors, errors
    print("All scenario checks passed")


if __name__ == "__main__":
    main()
