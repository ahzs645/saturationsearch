"use strict";
const $ = (id) => document.getElementById(id),
  set = (id, value) => {
    $(id).textContent = value;
  };
const DATA = JSON.parse($("data").textContent);
const profileFields = [
  "theme",
  "methods",
  "populations",
  "studyArea",
  "suggestedTerm",
];
const plain = (x) => String(x ?? "").trim();
const norm = (x) =>
  plain(x)
    .normalize("NFKD")
    .replace(/\p{M}/gu, "")
    .toLowerCase()
    .replace(/[^\p{L}\p{N}]+/gu, " ")
    .trim();
const doi = (x) =>
  plain(x)
    .toLowerCase()
    .replace(/^(?:doi\s*:\s*|https?:\/\/(?:dx\.)?doi\.org\/)/, "")
    .trim();
const validDoi = (x) => /^10\.\d{4,9}\/\S+$/i.test(x);
const year = (x) => plain(x).match(/\b(?:1[6789]|20|21)\d{2}\b/)?.[0] || "";
const num = (n) => n.toLocaleString("en-CA");
function cues(r) {
  const text = " " + norm(r.title + " " + r.evidence + " " + r.terms) + " ";
  const matches = DATA.vocabulary.filter((term) =>
    text.includes(" " + term[0] + " "),
  );
  if (!matches.length) return "";
  return (
    "Place names found locally · " +
    matches.map((t) => t[1]).join(", ") +
    ". Check the actual study area."
  );
}
function standard(input, source = "") {
  if (!input || typeof input !== "object")
    throw Error("Expected a table of records.");
  const r = Object.fromEntries(
    Object.entries(input).map(([k, v]) => [norm(k), v]),
  );
  function val(...keys) {
    for (const key of keys) {
      let a = r[key];
      if (Array.isArray(a)) a = a.join("; ");
      if (plain(a)) return plain(a);
    }
    return "";
  }
  const title = val(
    "title",
    "article title",
    "document title",
    "ti",
    "t1",
    "dc title",
  );
  const d = doi(
    val("doi", "di", "do", "prism doi", "digital object identifier"),
  );
  const raw = val(
    "ut",
    "uid",
    "accession number",
    "ut wos accession number",
    "wos id",
    "an",
  ).toUpperCase();
  const ut = /^WOS:[A-Z0-9._-]+$/.test(raw) ? raw : "";
  const eid = val("eid", "scopus eid", "scopus id").toLowerCase();
  const oa = val("oa", "openalex id", "openalex")
    .replace(/^https?:\/\/openalex.org\//i, "")
    .toUpperCase();
  const entry = {
    title,
    doi: d,
    ut,
    eid: /^2-s2\.0-\d+$/.test(eid) ? eid : "",
    oa: /^W\d+$/.test(oa) ? oa : "",
    year: year(
      val(
        "year",
        "publication year",
        "py",
        "y1",
        "publication date",
        "coverdate",
        "prism coverdate",
      ),
    ),
    authors: val(
      "authors",
      "author",
      "au",
      "a1",
      "author full names",
      "dc creator",
    ),
    journal: val(
      "journal",
      "publication title",
      "source title",
      "so",
      "t2",
      "jo",
      "jf",
      "prism publicationname",
    ),
    evidence: val("evidence", "abstract", "ab", "n2"),
    source: source || val("source", "database", "db"),
    type: val("type", "document type", "ty", "dt"),
    terms: val("terms", "keywords", "kw", "de"),
    note: val("note"),
    caution: val("caution"),
    signal: val("signal"),
    language: val("language", "la"),
    reference: val("reference"),
    ...Object.fromEntries(profileFields.map((k) => [k, val(norm(k))])),
  };
  if (!entry.title && !ids(entry).length)
    throw Error(
      "A row has neither a recognized title nor a valid identifier. Check the input headers.",
    );
  return entry;
}
function ids(r) {
  return [validDoi(r.doi) ? "doi:" + r.doi : "", r.ut, r.eid, r.oa].filter(
    Boolean,
  );
}
function bib(r) {
  const t = norm(r.title),
    first = norm(plain(r.authors).split(";")[0]);
  return t.length >= 24 && first && r.year ? [t, r.year, first].join("|") : "";
}
function conflict(a, b) {
  return ["doi", "ut", "eid", "oa"].some((k) => a[k] && b[k] && a[k] !== b[k]);
}
function parseTable(text) {
  const sep = text.split(/\r?\n/)[0].includes("\t") ? "\t" : ",";
  let quoted = false,
    cell = "",
    row = [],
    rows = [];
  for (let i = 0; i <= text.length; i++) {
    const ch = i === text.length ? "\n" : text[i];
    if (ch === '"') {
      if (quoted && text[i + 1] === '"') {
        cell += '"';
        i++;
      } else quoted = !quoted;
    } else if (!quoted && (ch === sep || ch === "\n" || ch === "\r")) {
      row.push(cell);
      cell = "";
      if (ch !== sep) {
        if (row.some((c) => c.trim())) rows.push(row);
        row = [];
        if (ch === "\r" && text[i + 1] === "\n") i++;
      }
    } else cell += ch;
  }
  if (quoted) throw Error("Unclosed quote in CSV.");
  const headers = rows.shift()?.map(norm);
  if (!headers || new Set(headers).size !== headers.length)
    throw Error("Check the column headers.");
  return rows.map((r, i) => {
    if (r.length !== headers.length)
      throw Error("Check the number of columns in row " + (i + 2) + ".");
    return Object.fromEntries(headers.map((k, j) => [k, r[j]]));
  });
}
function parseRIS(text) {
  const archivedTypes = {
    JFULL: "journalArticle",
    GEN: "generic",
    CONF: "conferenceProceedings",
    MGZN: "magazineArticle",
    THES: "thesis",
    CHAP: "bookSection",
    MPCT: "filmOrBroadcast",
  };
  let out = [],
    row = {},
    prev = "";
  for (const line of text.split(/\r\n?|\n/)) {
    let m = line.match(/^([A-Z0-9]{2})\s{1,3}-\s?(.*)$/);
    if (!m) {
      if (line.trim() && prev) row[prev] += " " + line.trim();
      continue;
    }
    let [, k, v] = m;
    if (k === "ER") {
      out.push(row);
      row = {};
      prev = "";
      continue;
    }
    // The archived Deduplicator export uses two TY tags per paper.
    if (k === "TY" && row.TY && archivedTypes[row.TY] !== v.trim())
      throw Error("Check RIS end markers.");
    row[k] = row[k] && k !== "TY" ? row[k] + "; " + v : v;
    prev = k;
  }
  if (Object.keys(row).length)
    throw Error("Incomplete RIS record. Expected an ER end marker.");
  return out;
}
function fileBody(text) {
  // Tabs in the last row of a TSV represent real, empty columns.
  return text.replace(/^\uFEFF/, "").replace(/^[ \r\n]+|[ \r\n]+$/g, "");
}
function readRecords(text, source) {
  text = fileBody(text);
  let rows;
  if (/^[\[{]/.test(text)) {
    let data = JSON.parse(text);
    rows = Array.isArray(data) ? data : data.records;
    if (
      data.retrieved_results != null &&
      data.retrieved_results !== rows?.length
    )
      throw Error(
        "Retrieved result count differs from the records in the file.",
      );
  } else rows = /^TY\s+-/m.test(text) ? parseRIS(text) : parseTable(text);
  if (!Array.isArray(rows) || !rows.length) throw Error("No records found.");
  return rows.map((r) => {
    const rec = standard(r, source);
    rec.caution = [rec.caution, cues(rec)].filter(Boolean).join(" ");
    return rec;
  });
}
const actions = ["include", "exclude", "full text", "reopen"];
function validateEvent(row) {
  const r = standard(row);
  const ev = {
    ...r,
    decision: plain(row.decision).toLowerCase(),
    reason: plain(row.reason),
    date: plain(row.date),
    reviewer: plain(row.reviewer),
    stage: plain(row.stage),
  };
  if (
    !actions.includes(ev.decision) ||
    !ev.reviewer ||
    !ev.date ||
    !ev.stage ||
    (!ids(ev).length && !bib(ev)) ||
    (ev.decision === "exclude" && !ev.reason)
  )
    throw Error(
      "Invalid decision for " +
        (r.title || r.doi) +
        ". Check identifiers, decision, reviewer, date, stage and reason.",
    );
  return ev;
}
function ledgerFrom(text) {
  text = fileBody(text);
  const obj = /^[{\[]/.test(text) ? JSON.parse(text) : parseTable(text);
  const list = Array.isArray(obj) ? obj : obj.events;
  if (!Array.isArray(list))
    throw Error("Expected a saved history or a reviewed CSV.");
  if (!Array.isArray(obj) && obj.schema != null) {
    if (obj.schema !== 1) throw Error("Unknown decision history version.");
    return { ordered: true, rows: list.map(validateEvent) };
  }
  const reviewed = list.filter((e) => plain(e.decision)).map(validateEvent);
  if (!reviewed.length)
    throw Error(
      "No explicit decisions found. Search results belong under Load search.",
    );
  // A reviewed table is not an ordered revision history.
  const seen = index([]);
  for (const ev of reviewed) {
    checkImport(ev, seen);
    ids(ev).forEach((k) => append(seen.strong, k, ev));
    append(seen.title, norm(ev.title), ev);
  }
  return { ordered: false, rows: reviewed };
}
function checkImport(ev, prior) {
  const shared = ids(ev).flatMap((k) => prior.strong.get(k) || []);
  const fallback = (prior.title.get(norm(ev.title)) || []).filter(
    (r) => (!ids(r).length || !ids(ev).length) && bib(ev) && bib(ev) === bib(r),
  );
  if (
    [...shared, ...fallback].some(
      (r) =>
        conflict(r, ev) ||
        r.decision !== ev.decision ||
        ["reason", "stage", ...profileFields].some(
          (k) => r[k] && r[k] !== ev[k],
        ),
    )
  ) {
    throw Error(
      "Conflicting history for " +
        (ev.title || recordKey(ev)) +
        ". Save this history and reconcile the decisions before combining files.",
    );
  }
}
function newEvents(history, current) {
  const serial = current.map((e) => JSON.stringify(e)),
    known = new Set(serial);
  // Only an exact continuation of our log can revise existing decisions.
  if (
    history.ordered &&
    serial.every((s, i) => s === JSON.stringify(history.rows[i]))
  )
    return history.rows.slice(current.length);
  const prior = index(lastDecisions(current)),
    fresh = [];
  for (const row of history.rows) {
    const key = JSON.stringify(row);
    if (known.has(key)) continue;
    checkImport(row, prior);
    known.add(key);
    fresh.push(row);
  }
  return fresh;
}
function append(map, k, r) {
  if (!k) return;
  if (!map.has(k)) map.set(k, []);
  map.get(k).push(r);
}
const base = DATA.known.map((r) => standard(r)),
  byPortal = new Set(
    DATA.portal
      .flatMap(([d, t]) => [validDoi(d) ? d : "", norm(t)])
      .filter(Boolean),
  );
function index(rows) {
  const strong = new Map(),
    title = new Map();
  for (const r of rows) {
    ids(r).forEach((k) => append(strong, k, r));
    append(title, norm(r.title), r);
  }
  return { strong, title };
}
const library = index(base);
const publicChanges = index(
  (DATA.evidence?.additions || []).map((r) => standard(r)),
);
function match(r, idx, ambiguous = false) {
  const found = [...new Set(ids(r).flatMap((k) => idx.strong.get(k) || []))];
  const byTitle = idx.title.get(norm(r.title)) || [];
  if (found.length) {
    if (
      found.length !== 1 ||
      conflict(found[0], r) ||
      (norm(found[0].title) !== norm(r.title) &&
        byTitle.some((other) => conflict(other, r)))
    )
      return { warning: "Conflicting identifiers. Verify both records." };
    return { row: found[0], via: "identifier" };
  }
  if (
    !ambiguous &&
    byTitle.length === 1 &&
    bib(r) &&
    bib(r) === bib(byTitle[0]) &&
    !conflict(r, byTitle[0])
  )
    return { row: byTitle[0], via: "title, first author and year" };
  return byTitle.length
    ? {
        warning:
          "Matching title on file (" +
          [byTitle[0].year, byTitle[0].authors, byTitle[0].doi]
            .filter(Boolean)
            .join(", ") +
          "). Verify identity.",
      }
    : {};
}
function collapse(rows) {
  const map = new Map(),
    out = [];
  for (const x of rows) {
    const r = { ...x },
      existing = [
        ...new Set(
          ids(r)
            .map((k) => map.get(k))
            .filter(Boolean),
        ),
      ];
    if (
      existing.length === 1 &&
      !r.collision &&
      !existing[0].collision &&
      !conflict(existing[0], r)
    ) {
      const prior = existing[0];
      for (const k of Object.keys(r)) if (!prior[k]) prior[k] = r[k];
      prior.source = [...new Set([prior.source, r.source])]
        .filter(Boolean)
        .join(" / ");
      ids(prior).forEach((k) => map.set(k, prior));
      continue;
    }
    if (existing.length) {
      for (const item of [...existing, r]) item.collision = true;
    }
    out.push(r);
    ids(r).forEach((k) => map.set(k, r));
  }
  return out;
}
const recordKey = (r) => ids(r)[0] || bib(r);
function lastDecisions(events) {
  const latest = new Map();
  const owner = new Map();
  for (const e of events) {
    const keys = [
      ...new Set(
        ids(e)
          .map((k) => owner.get(k))
          .filter(Boolean),
      ),
    ];
    // A reviewed bibliography can gain a stable identifier in a later run.
    if (
      !keys.length &&
      ids(e).length &&
      latest.has(bib(e)) &&
      !ids(latest.get(bib(e))).length &&
      !conflict(e, latest.get(bib(e)))
    )
      keys.push(bib(e));
    // A second source can supply a DOI later. Keep the original accession as an alias.
    const previous = keys.length === 1 ? latest.get(keys[0]) : null;
    if (previous && !conflict(previous, e)) {
      const updated = { ...e };
      for (const name of [
        "doi",
        "ut",
        "eid",
        "oa",
        "title",
        "year",
        "authors",
        "journal",
        "type",
      ])
        updated[name] ||= previous[name];
      latest.set(keys[0], updated);
      ids(updated).forEach((k) => owner.set(k, keys[0]));
    } else {
      const id = recordKey(e);
      const unique =
        ids(e).length && latest.has(id) ? id + "#" + latest.size : id;
      latest.set(unique, e);
      ids(e).forEach((k) => owner.set(k, unique));
    }
  }
  return [...latest.values()];
}
function classify(rows, events, pilot, latest = lastDecisions(events)) {
  const prior = index(latest);
  const titles = new Map();
  const bibliographies = new Map();
  for (const r of rows) {
    append(titles, norm(r.title), r);
    append(bibliographies, bib(r), r);
  }
  return rows.map((r) => {
    const ambiguous = bibliographies.get(bib(r))?.length > 1;
    const old = match(r, library, ambiguous),
      newer = match(r, publicChanges, ambiguous),
      past = match(r, prior, ambiguous),
      action = past.row?.decision;
    let warning = old.warning || past.warning || "",
      group = "";
    if (byPortal.has(r.doi) || byPortal.has(norm(r.title)))
      warning += " Possible portal overlap. Check the archived title or DOI.";
    if (newer.row || newer.warning)
      warning +=
        " Possible additional public Zotero entry. Confirm scope and identity before reuse.";
    if (titles.get(norm(r.title))?.length > 1)
      warning += " Repeated title in this run. Verify versions.";
    const collision = r.collision || (ambiguous && !ids(r).length);
    if (collision || (old.row && action === "exclude")) {
      group = "Check matches";
      warning += " Conflicting records or decisions. Check manually.";
    } else if (
      past.warning ||
      ((old.warning || newer.row || newer.warning) && !action)
    ) {
      group = "Check matches";
    } else if (action === "include" || action === "exclude") group = "Decided";
    else if (action === "full text") group = "Full text";
    else if (old.row && action !== "reopen") group = "In library";
    else if (!pilot) group = warning && !action ? "Check matches" : "To review";
    else if (r.signal === "Provider only") group = "Check source";
    else if (r.signal === "Unverified") group = "Unverified";
    else if (!["article", "data-paper"].includes(r.type))
      group = "Other formats";
    else group = r.signal === "Nechako" ? "Start here" : "Other places";
    return {
      ...r,
      collision,
      group,
      warning: warning.trim(),
      prior: past.row,
      via: past.via || old.via || "",
    };
  });
}
const server = DATA.server;
let events = server?.events.map(validateEvent) || [],
  pilot = true,
  showHistory = false,
  incoming = DATA.rows,
  rows = [],
  visible = [],
  group = "Start here",
  page = 0,
  active,
  dirty = false;
const LIMIT = 36;
const labels = {
  "Check source":
    "The provider found these records, but the available fields do not show a place name. Check the original abstract and keywords.",
  "Start here":
    "Articles and data papers mentioning Nechako in the available title or abstract. These are candidates for review.",
  "Other places":
    "Articles and data papers matching another place name. Common names and locations outside the watershed need a closer look.",
  "Other formats":
    "Other materials with a place match, including theses, reports and datasets. Check eligibility separately.",
  Unverified:
    "No literal place name in the metadata available here. Broad word matching or missing abstracts can explain a hit. No rejection has been recorded.",
  "Check matches":
    "Overlaps, weak matches or conflicting identifiers. Check each one before reusing a decision.",
  "To review":
    "No match to a recorded decision or the baseline. Watch for spelling changes and incomplete metadata.",
  "Full text":
    "Open questions requiring additional reading. These records stay active across runs.",
  Decided:
    "Matches to explicitly recorded decisions. Select a paper to inspect or reopen it.",
  "In library":
    "Matches to the April 2024 library. A library match does not establish a historical screening reason.",
};
const mainSource = DATA.rows.some((r) => r.ut) ? "ut" : "";
const sourceLabels = {
  "": "All databases",
  ut: "Web of Science",
  eid: "Scopus",
  oa: "OpenAlex",
  crossref: "Crossref",
};
const belongs = (r, k) =>
  !k || Boolean(k === "crossref" ? r.source?.includes("Crossref") : r[k]);
for (const [key, name] of Object.entries(sourceLabels)) {
  const count = DATA.rows.filter((r) => belongs(r, key)).length;
  if (count) $("source").add(new Option(name + " (" + num(count) + ")", key));
}
$("source").value = mainSource;
$("source").onchange = () => refresh(true);
function groups() {
  return [
    ...(pilot && !showHistory && !$("source").value
      ? [
          "Start here",
          "Other places",
          "Other formats",
          ...(rows.some((r) => r.group === "Check source")
            ? ["Check source"]
            : []),
          "Unverified",
        ]
      : ["To review"]),
    "Check matches",
    "Full text",
    "Decided",
    "In library",
  ];
}
function resetGroup(name) {
  group = name;
  page = 0;
  $("filter").value = "";
  $("years").value = "";
  render();
}
function refresh(reset = false) {
  const latest = lastDecisions(events);
  const open = latest.filter(
    (r) => r.decision === "full text" || r.decision === "reopen",
  ).length;
  $("historyView").hidden = !latest.length;
  $("historyHelp").hidden = !showHistory;
  $("historyView").setAttribute("aria-pressed", String(showHistory));
  set(
    "historyView",
    showHistory
      ? "Return to current batch"
      : "Review history · " +
          num(latest.length) +
          " records · " +
          num(open) +
          " open",
  );
  const lens = pilot && !showHistory ? $("source").value : "";
  $("lenses").hidden = showHistory || !pilot || !DATA.rows.length;
  const batch = showHistory
    ? latest
    : collapse(incoming.filter((r) => belongs(r, lens)));
  rows = classify(batch, events, pilot && !lens && !showHistory, latest);
  set(
    "remaining",
    num(
      rows.filter((r) => !["In library", "Decided"].includes(r.group)).length,
    ) + " pending, including identity and full-text checks",
  );
  const ys = [...new Set(rows.map((r) => r.year || "Unknown"))]
    .sort()
    .reverse();
  const saved = $("years").value;
  $("years").replaceChildren(
    new Option("All years", ""),
    ...ys.map((y) => new Option(y, y)),
  );
  if (!reset && ys.includes(saved)) $("years").value = saved;
  const empty = !showHistory && pilot && !DATA.summary.start;
  $("intro").hidden = !empty;
  for (const selector of [
    ".summary",
    "#collections",
    ".tools",
    "#legend",
    ".workspace",
  ]) {
    document.querySelector(selector).hidden = empty;
  }
  set(
    "heading",
    showHistory
      ? "Review history · all batches"
      : pilot
        ? "Search results · " + DATA.summary.start + " to " + DATA.summary.end
        : (incoming === citedSources
            ? "Parkes et al. · cited sources"
            : incoming === publicAdditions
              ? "Public Zotero · changes"
              : "Imported search") +
          " · " +
          num(incoming.length) +
          " records",
  );
  set(
    "run",
    num(rows.length) +
      " distinct entries  /  " +
      (lens || showHistory
        ? ""
        : num(
            incoming.length -
              rows.length +
              (pilot
                ? (DATA.summary.merged || 0) +
                  (DATA.summary.openAlexRepeatHits || 0)
                : 0),
          ) + " merged  /  ") +
      num(base.length) +
      " library rows",
  );
  set(
    "footer",
    num(events.length) +
      " decision events in this session. " +
      (dirty
        ? "Save your updated history before leaving."
        : "The original library and search files are unchanged."),
  );
  $("pilot").hidden = pilot || showHistory;
  set("pilot", DATA.summary.start ? "Return to latest run" : "Return to start");
  $("audit").hidden = !pilot || showHistory || !DATA.summary.sources;
  if (reset)
    resetGroup(
      (showHistory && rows.some((r) => r.group === "Full text")
        ? "Full text"
        : groups().find((g) => rows.some((r) => r.group === g))) || groups()[0],
    );
  else render();
}
function render() {
  $("collections").replaceChildren();
  for (const name of groups()) {
    let b = document.createElement("button"),
      n = document.createElement("b");
    b.textContent = name;
    n.textContent = num(rows.filter((r) => r.group === name).length);
    b.prepend(n);
    b.setAttribute("aria-pressed", String(group === name));
    b.onclick = () => resetGroup(name);
    $("collections").append(b);
  }
  const query = norm($("filter").value),
    y = $("years").value;
  visible = rows.filter(
    (r) =>
      r.group === group &&
      (!y || (r.year || "Unknown") === y) &&
      (!query ||
        norm(
          [
            r.title,
            r.terms,
            r.doi,
            r.authors,
            r.journal,
            r.ut,
            r.oa,
            r.source,
            r.prior?.studyArea,
            r.prior?.theme,
            r.prior?.reason,
          ].join(" "),
        ).includes(query)),
  );
  page = Math.min(page, Math.max(0, Math.ceil(visible.length / LIMIT) - 1));
  set("legend", labels[group]);
  $("queue").replaceChildren();
  const from = page * LIMIT,
    to = Math.min(visible.length, from + LIMIT);
  $("prev").disabled = !page;
  $("next").disabled = to === visible.length;
  $("export").disabled = !visible.length;
  set(
    "shown",
    visible.length
      ? from + 1 + "–" + to + " of " + num(visible.length)
      : "No papers in this view",
  );
  for (const r of visible.slice(from, to)) {
    const b = document.createElement("button"),
      small = document.createElement("small");
    small.textContent = [
      r.year || "Year unknown",
      r.prior?.decision || r.type,
      r.terms?.slice(0, 56),
    ]
      .filter(Boolean)
      .join("  ·  ");
    b.append(small, document.createTextNode(r.title || ids(r)[0]));
    b.onclick = () => select(r);
    $("queue").append(b);
  }
  if (!visible.length) {
    const e = document.createElement("p");
    e.className = "empty";
    e.textContent = "Try another queue or clear the filters.";
    $("queue").append(e);
  }
  select(visible.slice(from, to).includes(active) ? active : visible[from]);
}
function select(r) {
  active = r;
  $("detail").hidden = !r;
  if (!r) return;
  [...$("queue").children].forEach((b, i) =>
    b.setAttribute("aria-current", String(visible[page * LIMIT + i] === r)),
  );
  set(
    "context",
    [r.year || "Year unknown", r.journal || r.type || "Research record"].join(
      "   /   ",
    ),
  );
  set("title", r.title || "Untitled record");
  set(
    "metadata",
    [
      r.authors,
      r.source,
      r.ut,
      r.wos_year && r.year !== r.wos_year ? "WoS year " + r.wos_year : "",
      r.eid,
    ]
      .filter(Boolean)
      .join("  ·  "),
  );
  $("links").replaceChildren();
  for (const [title, href] of [
    [
      /^\d{1,3}$/.test(r.reference) && "Paper reference " + r.reference,
      "https://journals.plos.org/water/article?id=10.1371/journal.pwat.0000263#pwat.0000263.ref" +
        String(r.reference).padStart(3, "0"),
    ],
    [validDoi(r.doi) && r.doi, "https://doi.org/" + r.doi],
    [r.oa && "OpenAlex", "https://openalex.org/" + r.oa],
    [
      r.ut && "Web of Science",
      "https://www.webofscience.com/wos/woscc/full-record/" + r.ut,
    ],
    [
      r.eid && "Scopus",
      "https://www.scopus.com/record/display.uri?eid=" +
        encodeURIComponent(r.eid),
    ],
  ]) {
    if (!title) continue;
    let a = document.createElement("a");
    a.href = href;
    a.target = "_blank";
    a.rel = "noopener noreferrer";
    a.textContent = title;
    $("links").append(a, document.createTextNode("   "));
  }
  set(
    "proof",
    r.evidence ||
      "No abstract excerpt available. Check the source before deciding.",
  );
  set("note", r.note ? "AI review note · " + r.note : "");
  set(
    "warning",
    [
      r.warning,
      r.caution,
      !recordKey(r)
        ? "Missing a reliable key. Check identifiers before recording a decision."
        : "",
    ]
      .filter(Boolean)
      .join(" "),
  );
  const prev = r.prior;
  set(
    "voices",
    [
      r.via ? "Matched by " + r.via : "",
      prev
        ? [prev.decision, prev.reviewer, prev.date, prev.stage, prev.reason]
            .filter(Boolean)
            .join(" · ")
        : "",
    ]
      .filter(Boolean)
      .join(" — "),
  );
  $("reason").value = "";
  for (const field of profileFields)
    $(field).value = prev?.[field] ?? r[field] ?? "";
  document.querySelectorAll("[data-action]").forEach((b) => {
    b.disabled =
      !recordKey(r) || r.collision || (!prev && b.dataset.action === "reopen");
  });
}
function download(name, content, type) {
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([content], { type }));
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 30000);
}
function quote(x) {
  let y = plain(x);
  if (/^[=+\-@]/.test(y)) y = "'" + y;
  return '"' + y.replace(/"/g, '""') + '"';
}
function asCSV(
  records,
  columns = [
    "title",
    "year",
    "wos_year",
    "doi",
    "ut",
    "eid",
    "oa",
    "authors",
    "journal",
    "source",
    "type",
    "terms",
    "language",
    "group",
    "warning",
    "caution",
    "evidence",
    "note",
    "decision",
    "reviewer",
    "stage",
    "date",
    "reason",
    "reference",
    ...profileFields,
  ],
) {
  return (
    "\uFEFF" +
    [
      columns.join(","),
      ...records.map((r) =>
        columns
          .map((k) =>
            quote(
              profileFields.includes(k)
                ? (r.prior?.[k] ?? r[k])
                : (r[k] ?? r.prior?.[k]),
            ),
          )
          .join(","),
      ),
    ].join("\r\n")
  );
}
function message(s) {
  set("msg", s);
}
function record(decision) {
  let r = active;
  if (!r) return;
  const reason = $("reason").value.trim(),
    reviewer = $("reviewer").value.trim();
  if (!reviewer) {
    message("Enter your name or initials.");
    $("reviewer").focus();
    return;
  }
  if (decision === "exclude" && !reason) {
    message("Add the reason for exclusion so the decision can be reused.");
    $("reason").focus();
    return;
  }
  const pos = visible.indexOf(r);
  let ev;
  try {
    ev = validateEvent({
      ...r,
      ...Object.fromEntries(profileFields.map((k) => [k, $(k).value.trim()])),
      decision,
      reviewer,
      reason,
      date: new Date().toISOString(),
      stage: $("stage").value,
    });
    if (r.prior && !conflict(ev, r.prior)) {
      for (const k of ["doi", "ut", "oa", "eid"]) ev[k] ||= r.prior[k];
    }
  } catch (err) {
    message(err.message);
    return;
  }
  events.push(ev);
  dirty = true;
  refresh();
  syncHistory();
  const next = visible[Math.min(pos, visible.length - 1)];
  if (next) {
    select(next);
    $("queue")
      .querySelector("[aria-current=true]")
      ?.scrollIntoView({ block: "nearest" });
  }
  message(
    "Recorded “" +
      decision +
      "” for " +
      (r.title || r.doi).slice(0, 72) +
      (server || DATA.practice ? "." : ". Save decisions to keep this change."),
  );
}
document
  .querySelectorAll("[data-action]")
  .forEach((b) => (b.onclick = () => record(b.dataset.action)));
$("filter").oninput = $("years").onchange = () => {
  page = 0;
  render();
};
$("prev").onclick = () => {
  page--;
  render();
  $("queue").scrollTop = 0;
};
$("next").onclick = () => {
  page++;
  render();
  $("queue").scrollTop = 0;
};
$("load").onclick = () => $("file").click();
$("restore").onclick = () => $("ledger").click();
$("historyView").onclick = () => {
  showHistory = !showHistory;
  refresh(true);
  message("");
};
$("file").onchange = async () => {
  try {
    let next = [];
    for (const f of $("file").files)
      next = next.concat(readRecords(await f.text(), f.name));
    if (!next.length) return;
    showHistory = false;
    pilot = false;
    incoming = next;
    refresh(true);
    message(
      "Search loaded. Check the record count against the database export. Decision history was retained.",
    );
  } catch (err) {
    message("Search file could not be loaded. " + err.message);
  } finally {
    $("file").value = "";
  }
};
$("ledger").onchange = async () => {
  try {
    const file = $("ledger").files[0];
    if (!file) return;
    const history = ledgerFrom(await file.text());
    const fresh = newEvents(history, events);
    if (
      server &&
      fresh.length &&
      !confirm("Add " + fresh.length + " decisions to shared server history?")
    )
      return;
    events.push(...fresh);
    dirty =
      dirty ||
      (fresh.length > 0 &&
        (!history.ordered || events.length > history.rows.length));
    refresh(true);
    syncHistory();
    message(
      "Loaded " +
        num(fresh.length) +
        " additional decisions. Current search rechecked.",
    );
  } catch (err) {
    message("Decision file could not be loaded. " + err.message);
  } finally {
    $("ledger").value = "";
  }
};
$("pilot").onclick = () => {
  showHistory = false;
  pilot = true;
  incoming = DATA.rows;
  refresh(true);
  message("Decision history retained.");
};
$("backup").onclick = () => {
  download(
    "nechako-decisions.json",
    JSON.stringify({ schema: 1, events }, null, 2),
    "application/json",
  );
  dirty = false;
  set(
    "footer",
    num(events.length) +
      " decision events. Keep the downloaded history with your search exports.",
  );
  message(
    "Download requested. Verify the JSON file is saved before you close the tab.",
  );
};
$("export").onclick = () =>
  download(
    "nechako-" + group.toLowerCase().replace(/ /g, "-") + ".csv",
    asCSV(visible),
    "text/csv;charset=utf-8",
  );
window.addEventListener("beforeunload", (e) => {
  if (dirty && !DATA.practice) {
    e.preventDefault();
    e.returnValue = "";
  }
});
const m = DATA.summary;
const dbNames = {
  openalex: "OpenAlex",
  crossref: "Crossref",
  wos: "Web of Science Starter",
  scopus: "Scopus",
};
if (m.hits !== undefined) {
  set(
    "method",
    "The regional OpenAlex search used " +
      m.groups +
      " groups of place terms with Canada or British Columbia in titles or abstracts. It returned " +
      num(m.hits) +
      " hits, or " +
      num(m.regionalUnique) +
      " distinct OpenAlex works. A Nechako search without the regional constraint added " +
      m.supplementOnly +
      ". This pilot differs from Web of Science Topic and All Fields.",
  );
} else
  set(
    "method",
    "The WoS worksheet contains all six saved topic groups and the regional All Fields search. Keep your run dates and the unmodified export.",
  );
if (m.sources) {
  const label = Object.entries(m.sources)
    .map(
      ([k, v]) =>
        dbNames[k] +
        " · " +
        (v.status === "complete" ? num(v.hits) + " hits" : v.status),
    )
    .join("   /   ");
  set(
    "audit",
    (m.incomplete ? "INCOMPLETE SEARCH · " : "") +
      label +
      (m.pageReuse ? " · Includes previously saved pages." : ""),
  );
}
for (const [name, url] of Object.entries(DATA.resources || {})) {
  if (!/^https:\/\/(?:docs|drive)\.google\.com\//.test(url)) continue;
  const link = document.createElement("a");
  link.href = url;
  link.target = "_blank";
  link.rel = "noopener noreferrer";
  link.textContent = name;
  $("nav").append(link);
}
$("getQuery").onclick = () =>
  download("WoS-search.txt", DATA.worksheet, "text/plain;charset=utf-8");
$("choose").onclick = () => $("file").click();
$("example").onclick = () => {
  showHistory = false;
  const demo = (title, year, author) =>
    standard({
      title: "Example · " + title,
      year,
      authors: author,
      source: "Practice record",
    });
  const a = demo(
    "Seasonal temperature variation in the Nechako watershed",
    2025,
    "Example, A",
  );
  a.ut = "WOS:EXAMPLE0001";
  incoming = [
    base.find((r) => validDoi(r.doi)),
    a,
    { ...a, source: "Second practice database" },
    demo(
      "Health and access to recreation near Fraser Lake",
      2026,
      "Example, B",
    ),
    demo("Community planning in the Vanderhoof area", 2024, "Example, C"),
  ];
  pilot = false;
  refresh(true);
  message(
    "Practice batch · one archived paper, three fictional examples and one repeated ID. Reload to reset the practice session.",
  );
};
async function post(path, body) {
  const response = await fetch(path, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-Nechako-Review": "1" },
    body: JSON.stringify(body),
  });
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}
let synced = events.length,
  saving = false,
  version = server?.version;
async function syncHistory() {
  if (!server || saving || synced === events.length) return;
  saving = true;
  dirty = true;
  set("historyStatus", "Saving decisions…");
  try {
    while (synced < events.length) {
      const next = events.slice(synced, synced + 250);
      const answer = await post("/api/decisions", { version, events: next });
      version = answer.version;
      synced += next.length;
    }
    dirty = false;
    set(
      "historyStatus",
      "Saved to the review server · " + num(version) + " decision events",
    );
    set("footer", "Download a JSON backup at any time.");
  } catch (err) {
    dirty = true;
    set(
      "historyStatus",
      (err.message === "409"
        ? "Another reviewer saved changes. "
        : "Server save failed. ") +
        "Download your history before reloading. Reconcile any conflicting decisions.",
    );
  } finally {
    saving = false;
  }
}
async function progress() {
  try {
    const response = await fetch("/api/status", { cache: "no-store" });
    if (!response.ok) throw Error();
    const state = await response.json();
    const running = state.status === "running",
      ready = state.status === "ready" && state.run !== server.snapshot;
    $("runNow").disabled = running;
    $("reload").hidden = !ready;
    set(
      "progress",
      ready || running || state.status === "failed" ? state.message : "",
    );
    if (running) setTimeout(progress, 3000);
  } catch {
    set(
      "progress",
      "Unable to read search status. Reload to check the current run.",
    );
  }
}
if (server) {
  $("cloud").hidden = false;
  $("cloud").open = true;
  $("example").hidden = true;
  set("backup", "Download history");
  set(
    "storage",
    "Decisions sync to this server, including citation metadata. File imports alone stay in your browser. Use Download history to keep a backup.",
  );
  set("historyStatus", "Shared history · " + num(version) + " decision events");
  $("start").value = m.start || "2024-01-01";
  $("end").value = server.today;
  $("start").max = server.today;
  $("end").max = server.today;
  for (const [name, label] of Object.entries(dbNames)) {
    const field = document.createElement("label"),
      box = document.createElement("input");
    box.type = "checkbox";
    box.value = name;
    box.disabled = !server.sources.includes(name);
    box.checked =
      !box.disabled && (!m.sources || m.sources[name]?.status === "complete");
    field.append(
      box,
      document.createTextNode(
        label + (box.disabled ? " (key unavailable)" : ""),
      ),
    );
    $("options").append(field);
  }
  set(
    "providerStatus",
    "Only checked sources will run. A failed request keeps the current queue in place.",
  );
  $("reload").onclick = () => window.location.reload();
  $("runNow").onclick = async () => {
    const sources = [...$("options").querySelectorAll("input:checked")].map(
      (el) => el.value,
    );
    if (!sources.length) {
      set("progress", "Choose at least one source.");
      return;
    }
    $("runNow").disabled = true;
    try {
      await post("/api/run", {
        sources,
        start: $("start").value,
        end: $("end").value,
      });
      await progress();
    } catch (err) {
      $("runNow").disabled = false;
      set(
        "progress",
        err.message === "409"
          ? "A search is already running."
          : "Could not start the search. Check dates and server access.",
      );
    }
  };
  progress();
}
const citedSources = (DATA.evidence?.citations || []).map((r) => standard(r));
const publicAdditions = (DATA.evidence?.additions || []).map((r) =>
  standard({
    ...r,
    source: "Public Zotero · " + r.key,
    caution:
      r.caution ||
      "Compare the public library entry with the archive and the latest search.",
  }),
);
const series = Object.entries(DATA.publication.annual).map(
  ([year, published]) => {
    const archive = base.filter((r) => r.year === year).length;
    return { year, published, archive, difference: archive - published };
  },
);
const scale = Math.max(...series.map((r) => r.archive), 1);
for (const r of series) {
  const bar = document.createElement("span");
  bar.style.height = (100 * r.archive) / scale + "%";
  bar.title =
    r.year + " · archive " + r.archive + " / published " + r.published;
  if (r.difference) bar.className = "diff";
  $("trend").append(bar);
}
const gaps = series.filter((r) => r.difference);
const totals = (field) => series.reduce((n, r) => n + r[field], 0);
set(
  "annualNote",
  "1950–2023 · " +
    totals("archive") +
    " archive rows and " +
    totals("published") +
    " in Figure 5e. " +
    base.filter((r) => r.year && r.year < "1950").length +
    " earlier archive rows fall outside the figure.",
);
set(
  "difference",
  gaps.length
    ? "Orange bars show differences. Archive / figure by year — " +
        gaps
          .map((r) => r.year + " (" + r.archive + " / " + r.published + ")")
          .join(", ") +
        ". Verify dates and duplicate versions."
    : "All annual totals agree.",
);
$("getYears").onclick = () =>
  download(
    "nechako-years.csv",
    asCSV(series, ["year", "archive", "published", "difference"]),
    "text/csv;charset=utf-8",
  );
if (DATA.evidence) {
  const e = DATA.evidence;
  set(
    "publicCheck",
    e.checked.slice(0, 10) +
      " UTC · " +
      e.linked +
      " archived rows matched out of " +
      e.publicCount +
      " public entries by title and year with compatible identifiers. " +
      publicAdditions.length +
      (publicAdditions.length === 1
        ? " public entry needs checking."
        : " public entries need checking.") +
      (e.duplicateHints?.length
        ? " Check possible duplicate records for " +
          e.duplicateHints.map((d) => d.doi).join(", ") +
          "."
        : ""),
  );
  for (const [id, batch] of [
    ["citations", citedSources],
    ["changes", publicAdditions],
  ]) {
    $(id).hidden = !batch.length;
    $(id).textContent += " (" + batch.length + ")";
    $(id).onclick = () => {
      showHistory = false;
      incoming = batch;
      pilot = false;
      refresh(true);
      $("study").open = false;
      message(
        id === "citations"
          ? "Citations are leads. Verify the study area and source type. Correct incomplete metadata before reimporting records without a stable key."
          : "Check these entries against the archive before recording any decision.",
      );
    };
  }
} else {
  set(
    "publicCheck",
    "Use the evidence command in the operating guide to check the current public library and load all 125 cited sources.",
  );
}
$("included").onclick = () => {
  const latest = lastDecisions(events);
  const accepted = classify(latest, events, false).filter(
    (r) =>
      r.group === "Decided" &&
      r.decision === "include" &&
      r.prior?.decision === "include",
  );
  if (!accepted.length) {
    message("No confirmed inclusions are available to export.");
    return;
  }
  const columns = [
    "title",
    "year",
    "doi",
    "ut",
    "oa",
    "eid",
    "authors",
    "journal",
    "type",
    "language",
    "theme",
    "methods",
    "populations",
    "studyArea",
  ];
  download(
    "nechako-included-metadata.csv",
    asCSV(accepted, columns),
    "text/csv;charset=utf-8",
  );
  message(
    num(accepted.length) +
      " included records from all saved batches in this session. Verify metadata and locations before any upload.",
  );
};

refresh(true);
