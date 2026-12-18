"""Build a disposable three-year exercise using the actual offline review app."""

from pathlib import Path

import prepare


def record(number, title, year="2027"):
    return dict(
        title=title,
        year=year,
        authors="Example, A",
        doi=f"10.9999/practice-{number}",
        type="article",
        source="Practice index",
        evidence="Fictional study for testing. No publication or researcher is represented.",
    )


def scenarios():
    a = record(1, "Seasonal river temperatures in the Nechako watershed")
    b = record(2, "An unrelated Prince George study in Maryland")
    c = record(3, "Community perspectives on seasonal changes in river flow")
    d = record(4, "A new study of spring runoff in the Nechako watershed", "2028")
    e = record(5, "An older study indexed several years after publication", "2019")
    f = record(6, "A follow-up on riparian vegetation in the Nechako watershed", "2029")
    history = [
        dict(
            row,
            reviewer="Practice reviewer",
            stage="Title and abstract",
            decision=action,
            reason=reason,
            date="2027-12-15",
        )
        for row, action, reason in [
            (a, "include", "The study is within the watershed."),
            (b, "exclude", "A different Prince George outside British Columbia."),
            (c, "full text", "Confirm which communities participated."),
        ]
    ]
    return dict(
        history=history,
        batches=[
            dict(
                year=2027,
                rows=[a, b, c],
                guide="The first review saved one inclusion, one exclusion and one full-text request. Inspect Decided to see the reasons.",
            ),
            dict(
                year=2028,
                rows=[
                    a,
                    dict(b, doi="https://doi.org/" + b["doi"].upper()),
                    c,
                    d,
                    dict(d, source="Second practice index"),
                    e,
                ],
                guide="Six hits become five works. Two need first review, including one from 2019. The earlier full-text request is still open.",
            ),
            dict(
                year=2029,
                rows=[
                    dict(a, title="Updated title for the seasonal temperature study"),
                    b,
                    f,
                ],
                guide="Only one new work appears. Select Review history to find the earlier full-text request missing from this search.",
            ),
        ],
    )


PANEL = """
<section id="practice" style="background:#e1eee5;padding:18px 22px;margin-bottom:16px;border-radius:9px">
<div class="label">Simulation · fictional records</div>
<div class="controls" id="rounds"></div>
<p id="scenario"></p>
<div class="sub">Expected results assume the starting decisions. Try changing one and switching years. Reset clears only this exercise.</div>
</section>"""
SCRIPT = """
const practice=DATA.practice;
document.title="Nechako · Annual review practice";
document.querySelector("h1").textContent="Annual review practice";
document.querySelector(".maker").textContent="Nechako watershed  /  Practice only";
for(const id of ["load","restore","backup","pilot","export","nav","study","links","intro","footer","file","ledger"]){
  $(id).style.setProperty("display","none","important");
}
set("storage","Practice only. Decisions stay in this page and disappear when you reset or close it.");
const yearButtons=[];
function round(i) {
  const current=practice.batches[i];
  incoming=current.rows.map(r=>standard(r));
  pilot=false;
  showHistory=false;
  refresh(true);
  set("scenario",current.guide);
  message("");
  yearButtons.forEach((b,k)=>{b.classList.toggle("main",i===k); b.setAttribute("aria-pressed",String(i===k));});
}
function restart() {
  events=practice.history.map(validateEvent);
  dirty=false;
  $("reviewer").value="Practice reviewer";
  $("stage").selectedIndex=0;
  round(1);
}
for(const [i,item] of practice.batches.entries()){
  const b=document.createElement("button");
  b.textContent=item.year+" search";
  b.onclick=()=>round(i);
  yearButtons.push(b);
  $("rounds").append(b);
}
const startAgain=document.createElement("button");
startAgain.textContent="Reset practice";
startAgain.onclick=restart;
$("rounds").append(startAgain);
restart();
"""


def build():
    data = prepare.empty_data()
    data.update(known=[], practice=scenarios())
    html = prepare.render(data)
    # Keep exercise controls and data out of production review files.
    return html.replace("<main>", "<main>" + PANEL, 1).replace(
        "</body>", "<script>" + SCRIPT + "</script></body>", 1
    )


if __name__ == "__main__":
    out = Path(__file__).with_name("Annual-practice.html")
    out.write_text(build())
    print(out)
