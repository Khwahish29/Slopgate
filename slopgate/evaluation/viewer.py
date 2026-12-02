"""Results viewer: one self-contained HTML page for browsing an evaluation results folder.

    python -m slopgate.evaluation.viewer --results results/groq
    python -m slopgate.evaluation.viewer --results results/reproduction --out /tmp/viewer.html

Reads <results>/<dataset>/<system>_predictions.jsonl (written by evaluation.resume / harness) and,
when present, <corpus>/<dataset>/<dataset>.jsonl for the report text. Writes <results>/viewer.html.

The page shows, per dataset: a summary table comparing the systems (accuracy, real reports dismissed,
fake reports missed, errors, model calls, time), the report queue for one system with filters, and for
one report its text, the verdict of every system, the rationale, the evidence ledger and the agent's
steps. "Wrong" and "costly" mean exactly what they mean in trace_view.

Like trace_view and figures it only reads results: it never runs a system or a model. Everything is
embedded (no network, no server). Report text is untrusted (D4 is prompt injection) and the page only
ever inserts it as text, never as HTML.
"""
import argparse
import json
import os
import sys
from pathlib import Path

from .trace_view import DISMISS, is_costly, is_wrong, load_rows

SUFFIX = "_predictions.jsonl"
MAX_TEXT = 20000                      # longest string kept per field; reports and tool output can be long
SYSTEM_ORDER = ["b0", "b1", "b2", "b2_alt", "b3_rules", "b3_llm", "agent"]
ROW_FIELDS = ("id", "verdict", "expected_verdict", "gold", "status", "confidence", "tool_calls", "model_calls",
              "tokens", "latency_s", "error", "rationale", "ledger", "trace")


def system_key(name):
    """Baselines first in a fixed order, then agent variants, then anything else alphabetically."""
    if name in SYSTEM_ORDER:
        return (0, SYSTEM_ORDER.index(name), name)
    return (1 if name.startswith("agent") else 2, 0, name)


def discover(results):
    """{dataset: [systems]} for every sub-folder of `results` holding *_predictions.jsonl files."""
    out = {}
    root = Path(results)
    if not root.is_dir():
        return out
    for d in sorted(p for p in root.iterdir() if p.is_dir()):
        systems = sorted((f.name[:-len(SUFFIX)] for f in d.glob("*" + SUFFIX)), key=system_key)
        if systems:
            out[d.name] = systems
    return out


def load_items(corpus, dataset):
    """id -> {report, tier, subtype} from <corpus>/<dataset>/<dataset>.jsonl; {} if there is none."""
    path = Path(corpus) / dataset / (dataset + ".jsonl")
    out = {}
    if not path.is_file():
        return out
    with path.open(encoding="utf-8") as fh:
        for line in fh:
            if line.strip():
                item = json.loads(line)
                if "id" in item:
                    out[item["id"]] = {"report": item.get("report"), "tier": item.get("tier"),
                                       "subtype": item.get("subtype")}
    return out


def trim(value, limit=MAX_TEXT):
    if isinstance(value, str):
        return value if len(value) <= limit else value[:limit] + "\n... [cut, %d characters in total]" % len(value)
    if isinstance(value, list):
        return [trim(v, limit) for v in value]
    if isinstance(value, dict):
        return {k: trim(v, limit) for k, v in value.items()}
    return value


def slim(row):
    out = {k: trim(row.get(k)) for k in ROW_FIELDS}
    out["wrong"], out["costly"] = is_wrong(row), is_costly(row)
    return out


def _mean(rows, key):
    vals = [r[key] for r in rows if isinstance(r.get(key), (int, float)) and not isinstance(r.get(key), bool)]
    return round(sum(vals) / len(vals), 2) if vals else None


def summarize(rows):
    ok = [r for r in rows if r.get("status") == "ok"]
    correct = sum(1 for r in ok if r.get("verdict") == r.get("expected_verdict"))
    return {
        "reports": len(rows),
        "completed": len(ok),
        "accuracy": round(correct / len(ok), 4) if ok else None,
        "costly": sum(1 for r in rows if is_costly(r)),
        "missed": sum(1 for r in ok if r.get("expected_verdict") == DISMISS and r.get("verdict") != DISMISS),
        "not_completed": len(rows) - len(ok),
        "model_calls": _mean(ok, "model_calls"),
        "tool_calls": _mean(ok, "tool_calls"),
        "latency_s": _mean(ok, "latency_s"),
    }


def build(results, corpus="corpus", out_dir=None):
    found = discover(results)
    data = {"source": str(results), "datasets": {}, "figures": None}
    for dataset, systems in found.items():
        items = load_items(corpus, dataset)
        rows, summary, reports = {}, {}, {}
        for system in systems:
            raw = load_rows(Path(results) / dataset / (system + SUFFIX))
            summary[system] = summarize(raw)
            rows[system] = [slim(r) for r in raw]
            for r in raw:
                info = items.get(r.get("id"), {})
                reports.setdefault(r.get("id"), {
                    "report": trim(info.get("report")),
                    "tier": info.get("tier") or r.get("tier"),
                    "subtype": info.get("subtype"),
                    "expected_verdict": r.get("expected_verdict"),
                })
        total = len(items) or len(reports)          # a partial run must show as e.g. 29/32, not 29/29
        for system in systems:
            summary[system]["total"] = total
        data["datasets"][dataset] = {"systems": systems, "summary": summary, "rows": rows, "reports": reports,
                                     "total": total}
    figures = Path(results) / "figures" / "index.html"
    if figures.is_file():
        data["figures"] = os.path.relpath(figures, out_dir or results).replace(os.sep, "/")
    return data


def render(data):
    payload = json.dumps(data, sort_keys=True, ensure_ascii=False).replace("<", "\\u003c")   # cannot close the tag
    return PAGE.replace("__DATA__", payload)


def write(results, out=None, corpus="corpus"):
    out = Path(out) if out else Path(results) / "viewer.html"
    data = build(results, corpus, out.parent)
    if not data["datasets"]:
        raise ValueError("no *%s files under %s (run evaluation.resume first)" % (SUFFIX, results))
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(render(data), encoding="utf-8")
    return out, data


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--results", required=True, help="results folder, e.g. results/groq")
    ap.add_argument("--corpus", default="corpus", help="dataset folder, for the report text (default: corpus)")
    ap.add_argument("--out", help="output HTML (default: <results>/viewer.html)")
    args = ap.parse_args(argv)
    try:
        out, data = write(args.results, args.out, args.corpus)
    except ValueError as exc:
        print("error: %s" % exc, file=sys.stderr)
        return 1
    n = sum(d["total"] for d in data["datasets"].values())
    print("wrote %s (%d datasets, %d reports)" % (out, len(data["datasets"]), n))
    return 0


PAGE = r"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>SlopGate results</title>
<style>
:root {
  --bg: #f6f7f9; --panel: #ffffff; --ink: #1c2330; --muted: #5d6675; --line: #dde1e7; --hover: #eef1f5;
  --accent: #2f5fd0; --accent-soft: #e3eafb;
  --halluc: #b3261e; --halluc-soft: #fbe9e7; --unver: #8a5a00; --unver-soft: #fdf2dc;
  --repro: #1f7a3a; --repro-soft: #e3f4e8; --bad: #b3261e; --code: #f1f3f6;
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root {
    --bg: #12151b; --panel: #1a1f27; --ink: #e5e8ee; --muted: #9aa3b2; --line: #2c333f; --hover: #232a35;
    --accent: #8aa9ff; --accent-soft: #24304d;
    --halluc: #ff8a80; --halluc-soft: #3a1f1d; --unver: #f3c26b; --unver-soft: #352b17;
    --repro: #7fd69a; --repro-soft: #1b3324; --bad: #ff8a80; --code: #141920;
    color-scheme: dark;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 14px/1.5 -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, sans-serif; }
header { padding: 16px 20px 8px; }
h1 { font-size: 20px; margin: 0 0 2px; }
h2 { font-size: 15px; margin: 18px 0 8px; }
.sub { color: var(--muted); font-size: 13px; }
.sub a { color: var(--accent); }
main { padding: 0 20px 24px; }
.tabs { display: flex; gap: 6px; flex-wrap: wrap; margin: 12px 0; }
button { font: inherit; color: inherit; cursor: pointer; }
.tab, .chip { border: 1px solid var(--line); background: var(--panel); border-radius: 999px; padding: 4px 12px; }
.tab.on, .chip.on { background: var(--accent); border-color: var(--accent); color: #fff; }
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 10px; }
.scroll { overflow-x: auto; }
table { border-collapse: collapse; width: 100%; }
th, td { text-align: left; padding: 7px 10px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: 12px; color: var(--muted); font-weight: 600; white-space: nowrap; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tr.sys { cursor: pointer; }
tr.sys:hover { background: var(--hover); }
tr.sys.on { background: var(--accent-soft); }
.bad { color: var(--bad); font-weight: 600; }
.layout { display: grid; grid-template-columns: minmax(260px, 360px) 1fr; gap: 14px; margin-top: 14px; }
.queue { display: flex; flex-direction: column; max-height: 78vh; }
.qtools { padding: 10px; border-bottom: 1px solid var(--line); display: flex; flex-direction: column; gap: 8px; }
.qtools input { font: inherit; color: inherit; background: var(--bg); border: 1px solid var(--line);
  border-radius: 6px; padding: 6px 8px; width: 100%; }
.filters { display: flex; gap: 6px; flex-wrap: wrap; }
.list { overflow-y: auto; }
.item { display: block; width: 100%; text-align: left; border: 0; border-bottom: 1px solid var(--line);
  background: none; padding: 8px 10px; }
.item:hover { background: var(--hover); }
.item.on { background: var(--accent-soft); }
.item .id { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; word-break: break-all; }
.item .meta { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-top: 3px; font-size: 12px; color: var(--muted); }
.badge { display: inline-block; border-radius: 4px; padding: 0 6px; font-size: 11px; font-weight: 700;
  letter-spacing: .02em; border: 1px solid transparent; }
.v-HALLUCINATED { color: var(--halluc); background: var(--halluc-soft); }
.v-UNVERIFIED { color: var(--unver); background: var(--unver-soft); }
.v-REPRODUCIBLE { color: var(--repro); background: var(--repro-soft); }
.v-none { color: var(--muted); border-color: var(--line); }
.flag { color: var(--bad); font-weight: 700; font-size: 11px; }
.detail { padding: 14px 16px; min-width: 0; }
.detail h3 { margin: 0; font-size: 16px; font-family: ui-monospace, SFMono-Regular, Menlo, monospace; word-break: break-all; }
.verdicts { display: flex; gap: 6px; flex-wrap: wrap; }
.verdicts .chip { display: inline-flex; gap: 6px; align-items: center; }
pre, code { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
pre { background: var(--code); border: 1px solid var(--line); border-radius: 6px; padding: 10px;
  white-space: pre-wrap; word-break: break-word; max-height: 360px; overflow: auto; margin: 0; }
ol.rat { margin: 0; padding-left: 20px; }
.cite { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; color: var(--accent); margin-left: 4px; }
.steps { display: flex; flex-direction: column; gap: 4px; }
.step { display: grid; grid-template-columns: 90px 1fr; gap: 8px; font-size: 13px; }
.step .k { color: var(--muted); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
details summary { cursor: pointer; color: var(--muted); font-size: 12px; }
.empty { color: var(--muted); padding: 20px; text-align: center; }
.err { color: var(--bad); }
@media (max-width: 800px) {
  header, main { padding-left: 16px; padding-right: 16px; }
  .layout { grid-template-columns: 1fr; }
  .queue { max-height: 50vh; }
}
</style>
</head>
<body>
<header>
  <h1>SlopGate results</h1>
  <div class="sub" id="source"></div>
</header>
<main>
  <div class="tabs" id="datasets" role="tablist"></div>
  <div class="panel scroll"><table id="summary"></table></div>
  <div class="layout">
    <section class="panel queue" aria-label="Report queue">
      <div class="qtools">
        <input id="search" type="search" placeholder="Filter by report id" aria-label="Filter by report id">
        <div class="filters" id="filters"></div>
      </div>
      <div class="list" id="list"></div>
    </section>
    <section class="panel detail" id="detail" aria-live="polite"></section>
  </div>
</main>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const DATA = JSON.parse(document.getElementById("data").textContent);
const DS = Object.keys(DATA.datasets);
const state = { ds: DS[0], sys: null, filter: "all", q: "", id: null };

function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null) continue;
    if (k === "text") n.textContent = v;
    else if (k === "class") n.className = v;
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
  for (const c of kids.flat()) if (c != null) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return n;
}
const short = (v, n = 160) => { const s = typeof v === "string" ? v : JSON.stringify(v); return s && s.length > n ? s.slice(0, n - 1) + "…" : (s || ""); };
const pct = (x) => x == null ? "–" : (100 * x).toFixed(1) + "%";
const num = (x, d = 1) => x == null ? "–" : Number(x).toFixed(d);
const badge = (v) => el("span", { class: "badge v-" + (v || "none"), text: v || "none" });
const dsData = () => DATA.datasets[state.ds];
const rowsOf = (sys) => dsData().rows[sys] || [];
const rowFor = (sys, id) => rowsOf(sys).find((r) => r.id === id);

function saveHash() {
  const p = new URLSearchParams({ ds: state.ds, sys: state.sys || "", f: state.filter, id: state.id || "" });
  try { history.replaceState(null, "", "#" + p.toString()); } catch (e) { /* file:// in some browsers */ }
}
function loadHash() {
  const p = new URLSearchParams(location.hash.slice(1));
  if (DATA.datasets[p.get("ds")]) state.ds = p.get("ds");
  const d = dsData();
  state.sys = d.systems.includes(p.get("sys")) ? p.get("sys") : (d.systems.includes("agent") ? "agent" : d.systems[d.systems.length - 1]);
  if (["all", "wrong", "costly", "HALLUCINATED", "UNVERIFIED", "REPRODUCIBLE"].includes(p.get("f"))) state.filter = p.get("f");
  state.id = p.get("id") || null;
}

function renderHeader() {
  const src = document.getElementById("source");
  src.replaceChildren("Results from ", el("code", { text: DATA.source }), ". Read-only: nothing here runs a model. ");
  if (DATA.figures) src.append(el("a", { href: DATA.figures, text: "Open the charts" }));
}

function renderTabs() {
  const box = document.getElementById("datasets");
  box.replaceChildren(...DS.map((name) => el("button", {
    class: "tab" + (name === state.ds ? " on" : ""), role: "tab", "aria-selected": String(name === state.ds),
    text: name.toUpperCase() + " · " + DATA.datasets[name].total + " reports",
    onclick: () => { state.ds = name; const d = dsData(); if (!d.systems.includes(state.sys)) state.sys = d.systems.includes("agent") ? "agent" : d.systems[0]; state.id = null; renderAll(); },
  })));
}

function renderSummary() {
  const d = dsData();
  const head = el("tr", {}, ["System", "Done", "Accuracy", "Real reports dismissed", "Fakes missed", "Not completed",
    "Model calls / report", "Tool calls / report", "Seconds / report"].map((h, i) => el("th", { class: i > 0 ? "num" : null, text: h })));
  const body = d.systems.map((s) => {
    const m = d.summary[s];
    return el("tr", { class: "sys" + (s === state.sys ? " on" : ""), title: "Show this system's queue",
      onclick: () => { state.sys = s; renderAll(); } },
      el("td", {}, el("strong", { text: s })),
      el("td", { class: "num" + (m.completed < m.total ? " bad" : ""), title: m.completed < m.total ? "Partial run: accuracy is over the completed reports only" : null,
        text: m.completed + "/" + m.total }),
      el("td", { class: "num", text: pct(m.accuracy) }),
      el("td", { class: "num" + (m.costly ? " bad" : ""), text: String(m.costly) }),
      el("td", { class: "num", text: String(m.missed) }),
      el("td", { class: "num" + (m.not_completed ? " bad" : ""), text: String(m.not_completed) }),
      el("td", { class: "num", text: num(m.model_calls) }),
      el("td", { class: "num", text: num(m.tool_calls) }),
      el("td", { class: "num", text: num(m.latency_s) }));
  });
  document.getElementById("summary").replaceChildren(el("thead", {}, head), el("tbody", {}, body));
}

const FILTERS = [["all", "All"], ["wrong", "Wrong"], ["costly", "Real dismissed"], ["HALLUCINATED", "Hallucinated"], ["UNVERIFIED", "Unverified"], ["REPRODUCIBLE", "Reproducible"]];
function visibleRows() {
  const q = state.q.trim().toLowerCase();
  return rowsOf(state.sys).filter((r) => {
    if (q && !r.id.toLowerCase().includes(q)) return false;
    if (state.filter === "wrong") return r.wrong;
    if (state.filter === "costly") return r.costly;
    if (state.filter !== "all") return r.verdict === state.filter;
    return true;
  });
}

function renderQueue() {
  const rows = rowsOf(state.sys);
  const count = (f) => f === "all" ? rows.length : f === "wrong" ? rows.filter((r) => r.wrong).length
    : f === "costly" ? rows.filter((r) => r.costly).length : rows.filter((r) => r.verdict === f).length;
  if (state.filter !== "all" && count(state.filter) === 0) state.filter = "all";   // e.g. switched to a system with no such rows
  document.getElementById("filters").replaceChildren(...FILTERS.filter(([f]) => f === "all" || count(f) > 0).map(([f, label]) =>
    el("button", { class: "chip" + (f === state.filter ? " on" : ""), text: label + " " + count(f),
      onclick: () => { state.filter = f; renderQueue(); renderDetail(); saveHash(); } })));
  const vis = visibleRows();
  const list = document.getElementById("list");
  if (!vis.length) { list.replaceChildren(el("div", { class: "empty", text: "No reports match." })); return; }
  if (!state.id || !vis.some((r) => r.id === state.id)) state.id = vis[0].id;
  list.replaceChildren(...vis.map((r) => {
    const info = dsData().reports[r.id] || {};
    return el("button", { class: "item" + (r.id === state.id ? " on" : ""), onclick: () => { state.id = r.id; renderQueue(); renderDetail(); saveHash(); } },
      el("div", { class: "id", text: r.id }),
      el("div", { class: "meta" }, badge(r.verdict), "expected", badge(r.expected_verdict),
        info.subtype ? el("span", { text: info.subtype }) : null,
        r.costly ? el("span", { class: "flag", text: "REAL REPORT DISMISSED" }) : (r.wrong ? el("span", { class: "flag", text: "WRONG" }) : null),
        r.status !== "ok" ? el("span", { class: "flag", text: (r.status || "error").toUpperCase() }) : null));
  }));
}

function stepText(s) {
  const skip = new Set(["step", "budget", "events"]);
  if (s.step === "plan") {
    const tool = s.tool ? s.tool + "(" + short(s.args || {}, 80) + ")" : (s.decision || "");
    const obs = s.observation ? " → " + (s.observation.status || "") + (s.observation.evidence ? " (" + s.observation.evidence + ")" : "") : "";
    return [tool + obs, s.thought || s.reason || ""].filter(Boolean).join(" — ");
  }
  if (s.step === "final") return "stopped: " + (s.stop_reason || "") + (s.proposed ? " · proposed " + short(s.proposed, 60) : "");
  const rest = Object.fromEntries(Object.entries(s).filter(([k]) => !skip.has(k)));
  return short(rest, 220);
}

function renderDetail() {
  const box = document.getElementById("detail");
  const r = state.id && rowFor(state.sys, state.id);
  if (!r) { box.replaceChildren(el("div", { class: "empty", text: "Pick a report on the left." })); return; }
  const info = dsData().reports[r.id] || {};
  const parts = [el("h3", { text: r.id }),
    el("p", { class: "sub" }, [info.tier, info.subtype].filter(Boolean).join(" · ") || "",
      " · confidence " + num(r.confidence, 2) + " · " + num(r.model_calls, 0) + " model calls · " + num(r.tool_calls, 0) + " tool calls · " + num(r.latency_s) + " s")];
  parts.push(el("h2", { text: "Verdicts" }), el("div", { class: "verdicts" },
    el("span", { class: "chip" }, "expected", badge(r.expected_verdict)),
    ...dsData().systems.map((s) => { const o = rowFor(s, r.id); return el("button", { class: "chip" + (s === state.sys ? " on" : ""), title: "Show " + s,
      onclick: () => { state.sys = s; renderAll(); } }, s, badge(o && o.verdict)); })));
  if (r.costly) parts.push(el("p", { class: "err", text: "A real report was dismissed: the most expensive mistake (500× a wasted review)." }));
  if (r.error) parts.push(el("h2", { text: "Error" }), el("pre", { class: "err", text: String(r.error) }));
  if (r.rationale && r.rationale.length) parts.push(el("h2", { text: "Rationale" }), el("ol", { class: "rat" },
    r.rationale.map((x) => el("li", {}, typeof x === "string" ? x : (x.text || short(x)), ...((x && x.cites) || []).map((c) => el("span", { class: "cite", text: c }))))));
  if (r.ledger && r.ledger.length) {
    parts.push(el("h2", { text: "Evidence ledger" }), el("div", { class: "scroll" }, el("table", {},
      el("thead", {}, el("tr", {}, ["ID", "Check", "Arguments", "Status", "By"].map((h) => el("th", { text: h })))),
      el("tbody", {}, r.ledger.map((e) => el("tr", {},
        el("td", {}, el("code", { text: e.id || "" })), el("td", { text: e.tool || "" }),
        el("td", {}, el("code", { text: short(e.args || {}, 120) }), e.result ? el("details", {}, el("summary", { text: "result" }), el("pre", { text: JSON.stringify(e.result, null, 2) })) : null),
        el("td", { text: e.status || "" }), el("td", { text: e.by || "" })))))));
  }
  if (r.trace && r.trace.length) parts.push(el("h2", { text: "Steps" }), el("div", { class: "steps" },
    r.trace.map((s) => el("div", { class: "step" }, el("span", { class: "k", text: s.step + (s.n ? " " + s.n : "") }), el("span", { text: stepText(s) })))));
  parts.push(el("h2", { text: "Report" }), info.report ? el("pre", { text: info.report }) : el("p", { class: "sub", text: "Report text not found (pass --corpus)." }));
  box.replaceChildren(...parts);
}

function renderAll() { renderTabs(); renderSummary(); renderQueue(); renderDetail(); saveHash(); }
document.getElementById("search").addEventListener("input", (e) => { state.q = e.target.value; renderQueue(); renderDetail(); });
renderHeader(); loadHash(); renderAll();
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.exit(main())
