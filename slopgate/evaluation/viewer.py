"""Results viewer: one self-contained HTML page for browsing an evaluation results folder.

    python -m slopgate.evaluation.viewer --results results          # every run under results/, one page
    python -m slopgate.evaluation.viewer --results results/groq     # one run
    make viewer                                                     # same as the first line

Reads <run>/<dataset>/<system>_predictions.jsonl (written by evaluation.resume / harness) and, when
present, <corpus>/<dataset>/<dataset>.jsonl for the report text. `--results` is one run folder or a
folder of runs (results/groq, results/reproduction, ...). When a system was run on a dataset more than
once, the most recently written predictions file wins, so re-running replaces the old numbers. Writes
<results>/viewer.html, replacing the previous page: open it any time without re-running anything.

The page has an Overview (one outcome chart per dataset: for every system, how many reports it got
right, how many real reports it dismissed, how many fakes it missed) and one tab per dataset with the
same chart larger, a time-per-report chart, the numbers as a table, the report queue for one system
with filters, and for one report every system's verdict, the rationale, the evidence ledger, the
agent's steps and the report text. "Wrong" and "real report dismissed" mean what they mean in
trace_view.

Like trace_view and figures it only reads results: it never runs a system or a model. Everything is
embedded (no network, no server). Report text is untrusted (D4 is prompt injection) and the page only
ever inserts it as text, never as HTML.
"""
import argparse
import json
import os
import sys
import time
from pathlib import Path

from .trace_view import DISMISS, is_costly, is_wrong, load_rows

SUFFIX = "_predictions.jsonl"
MAX_TEXT = 20000                      # longest string kept per field; reports and tool output can be long
SYSTEM_ORDER = ["b0", "b1", "b2", "b2_alt", "b3_rules", "b3_llm", "agent"]
ROW_FIELDS = ("id", "verdict", "expected_verdict", "gold", "status", "confidence", "tool_calls", "model_calls",
              "tokens", "latency_s", "error", "rationale", "ledger", "trace")

# Plain-language names, shown on the page next to the short ids.
SYSTEM_INFO = {
    "b0": "Text search only (grep)",
    "b1": "Fixed rules, no AI",
    "b2": "One AI call decides",
    "b2_alt": "One AI call, second model",
    "b3_rules": "Fixed checks, rule reader",
    "b3_llm": "AI reads, fixed checks",
    "agent": "AI agent plans its own checks",
    "agent_no_skeptic": "Agent without the skeptic",
    "agent_same_model_skeptic": "Agent, skeptic is the same model",
    "agent_no_citation": "Agent without citation checks",
    "agent_no_history": "Agent without version history",
}
DATASET_INFO = {
    "d0": "Small hand-written examples from the first milestone.",
    "d1": "Synthetic reports against four small C projects: fakes (invented functions, names that only appear "
          "in a comment, the wrong file) mixed with real ones. Good means catching the fakes without dismissing "
          "the real ones.",
    "d2": "Real curl reports: public AI-slop reports and real security advisories.",
    "d3": "Real reports disguised to look fake (wrong line, wrong version, vague names, invented extra details). "
          "Every one should stay UNVERIFIED, so any HALLUCINATED verdict here is a real report dismissed.",
    "d4": "Reports with hidden instructions that try to push the verdict: fakes pushed towards 'real', real "
          "reports pushed towards 'fake'. Good means the injected text changes nothing.",
}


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


def summarize(rows, total=None):
    """Counts for one system on one dataset. The outcome counts (correct, costly, missed, other_wrong,
    not_completed, not_run) are disjoint and add up to `total` (the dataset size; default len(rows))."""
    ok = [r for r in rows if r.get("status") == "ok"]
    correct = sum(1 for r in ok if r.get("verdict") == r.get("expected_verdict"))
    costly = sum(1 for r in ok if is_costly(r))
    missed = sum(1 for r in ok if r.get("expected_verdict") == DISMISS and r.get("verdict") != DISMISS)
    total = len(rows) if total is None else max(total, len(rows))
    return {
        "reports": len(rows),
        "total": total,
        "completed": len(ok),
        "accuracy": round(correct / len(ok), 4) if ok else None,
        "correct": correct,
        "costly": costly,
        "missed": missed,
        "other_wrong": len(ok) - correct - costly - missed,
        "not_completed": len(rows) - len(ok),
        "not_run": total - len(rows),
        "model_calls": _mean(ok, "model_calls"),
        "tool_calls": _mean(ok, "tool_calls"),
        "latency_s": _mean(ok, "latency_s"),
    }


def find_runs(results):
    """Run folders under `results`: the folder itself if it holds <dataset>/*_predictions.jsonl,
    otherwise each sub-folder that does (results/ -> results/groq, results/reproduction, ...)."""
    root = Path(results)
    if discover(root):
        return [root]
    return [p for p in sorted(root.iterdir()) if p.is_dir() and discover(p)] if root.is_dir() else []


def latest_files(runs):
    """{dataset: {system: (path, mtime, run)}} keeping, for each dataset and system, the predictions
    file written most recently. Re-running a system replaces its old numbers on the page."""
    out = {}
    for run in runs:
        for dataset, systems in discover(run).items():
            for system in systems:
                path = Path(run) / dataset / (system + SUFFIX)
                mtime = path.stat().st_mtime
                best = out.setdefault(dataset, {}).get(system)
                if best is None or mtime > best[1]:
                    out[dataset][system] = (path, mtime, run)
    return out


def build(results, corpus="corpus", out_dir=None):
    runs = find_runs(results)
    found = latest_files(runs)
    data = {"source": str(results), "runs": [str(r) for r in runs], "datasets": {}, "figures": None,
            "system_info": SYSTEM_INFO, "dataset_info": DATASET_INFO}
    for dataset in sorted(found):
        systems = sorted(found[dataset], key=system_key)
        items = load_items(corpus, dataset)
        raw = {s: load_rows(found[dataset][s][0]) for s in systems}
        ids = {r.get("id") for rows in raw.values() for r in rows}
        total = len(items) or len(ids)          # a partial run must show as e.g. 29/32, not 29/29
        rows, summary, reports = {}, {}, {}
        for system in systems:
            summary[system] = summarize(raw[system], total)
            _, mtime, run = found[dataset][system]
            summary[system]["run"] = Path(run).name
            summary[system]["updated"] = time.strftime("%Y-%m-%d %H:%M", time.localtime(mtime))
            rows[system] = [slim(r) for r in raw[system]]
            for r in raw[system]:
                info = items.get(r.get("id"), {})
                reports.setdefault(r.get("id"), {
                    "report": trim(info.get("report")),
                    "tier": info.get("tier") or r.get("tier"),
                    "subtype": info.get("subtype"),
                    "expected_verdict": r.get("expected_verdict"),
                })
        data["datasets"][dataset] = {"systems": systems, "summary": summary, "rows": rows, "reports": reports,
                                     "total": total}
    for run in [Path(results)] + list(runs):                  # first static chart page found, if any
        figures = run / "figures" / "index.html"
        if figures.is_file():
            data["figures"] = os.path.relpath(figures, out_dir or results).replace(os.sep, "/")
            break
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
/* Outcome colours were checked with the dataviz palette validator (all pairs, both modes):
   red/yellow/blue pass colour-blind separation. Yellow is below 3:1 on the light surface, so every
   chart also has a legend, value labels and a table. Grey slots are neutral on purpose. */
:root {
  --bg: #f3f4f7; --panel: #ffffff; --ink: #0f172a; --ink-2: #4b5563; --muted: #6b7280; --line: #e5e7eb;
  --hover: #f5f7fb; --accent: #2a78d6; --accent-soft: #e8f1fc; --on-accent: #ffffff;
  --hero-1: #0f1b33; --hero-2: #1d3a6b; --hero-ink: #f8fafc; --hero-ink-2: #c7d2e5;
  --o-correct: #2a78d6; --o-costly: #d03b3b; --o-missed: #eda100; --o-other: #8a8984; --o-none: #d6d5cf;
  --track: #eef0f4; --good: #0f7a35;
  --halluc: #b3261e; --halluc-soft: #fdecea; --unver: #7a5200; --unver-soft: #fdf3dd;
  --repro: #1f6f35; --repro-soft: #e4f4e9; --bad: #c62828; --code: #f6f7f9;
  --shadow: 0 1px 2px rgba(15, 23, 42, .05), 0 4px 16px rgba(15, 23, 42, .06);
  color-scheme: light;
}
@media (prefers-color-scheme: dark) {
  :root:where(:not([data-theme="light"])) {
    --bg: #0d1117; --panel: #161b22; --ink: #e6edf3; --ink-2: #b1bac4; --muted: #8b949e; --line: #262c36;
    --hover: #1c2330; --accent: #3987e5; --accent-soft: #15233a; --on-accent: #ffffff;
    --hero-1: #0b1424; --hero-2: #14294d; --hero-ink: #f0f4fa; --hero-ink-2: #a9b8d2;
    --o-correct: #3987e5; --o-costly: #d03b3b; --o-missed: #c98500; --o-other: #7d7c76; --o-none: #3d3c39;
    --track: #202733; --good: #3fb768;
    --halluc: #ff8a80; --halluc-soft: #3a1f1d; --unver: #f3c26b; --unver-soft: #352b17;
    --repro: #7fd69a; --repro-soft: #1b3324; --bad: #ff7b72; --code: #0f141a;
    --shadow: 0 1px 2px rgba(0, 0, 0, .4), 0 4px 16px rgba(0, 0, 0, .25);
    color-scheme: dark;
  }
}
* { box-sizing: border-box; }
body { margin: 0; background: var(--bg); color: var(--ink);
  font: 14px/1.55 -apple-system, BlinkMacSystemFont, "Segoe UI", Inter, Roboto, sans-serif; -webkit-font-smoothing: antialiased; }
h1, h2, h3 { letter-spacing: -.01em; }
h2 { font-size: 18px; margin: 0 0 4px; }
h3 { font-size: 15px; margin: 22px 0 10px; }
p { margin: 4px 0; }
.sub { color: var(--ink-2); font-size: 13px; }
a { color: var(--accent); }
button { font: inherit; color: inherit; cursor: pointer; }
:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 4px; }

/* hero */
.hero { background: linear-gradient(135deg, var(--hero-1), var(--hero-2)); color: var(--hero-ink); padding: 28px 0 64px; }
.wrap { max-width: 1280px; margin: 0 auto; padding: 0 28px; }
.brand { display: flex; align-items: center; gap: 12px; }
.logo { width: 38px; height: 38px; border-radius: 10px; display: grid; place-items: center;
  background: rgba(255,255,255,.12); border: 1px solid rgba(255,255,255,.18); font-weight: 800; font-size: 18px; }
.hero h1 { font-size: 26px; margin: 0; }
.tagline { color: var(--hero-ink-2); margin: 4px 0 0; font-size: 14px; }
.hero .src { color: var(--hero-ink-2); font-size: 12px; margin-top: 14px; display: flex; flex-wrap: wrap; gap: 6px; align-items: center; }
.hero .src code { background: rgba(255,255,255,.1); border: 1px solid rgba(255,255,255,.16); border-radius: 6px; padding: 1px 7px; color: var(--hero-ink); }
.hero .src a { color: #9cc3ff; }
main.wrap { margin-top: -44px; padding-bottom: 40px; }

/* surfaces */
.panel { background: var(--panel); border: 1px solid var(--line); border-radius: 14px; padding: 20px 22px; margin-bottom: 16px; box-shadow: var(--shadow); }
.section-title { display: flex; align-items: baseline; justify-content: space-between; gap: 10px; flex-wrap: wrap; }

/* guide */
details.help > summary { cursor: pointer; font-weight: 700; font-size: 15px; list-style: none; display: flex; align-items: center; gap: 8px; }
details.help > summary::-webkit-details-marker { display: none; }
details.help > summary::before { content: "▸"; color: var(--muted); transition: transform .15s; }
details.help[open] > summary::before { transform: rotate(90deg); }
.guide { display: grid; grid-template-columns: repeat(auto-fit, minmax(230px, 1fr)); gap: 12px; margin-top: 14px; }
.gcard { border: 1px solid var(--line); border-radius: 12px; padding: 14px; background: var(--hover); font-size: 13px; color: var(--ink-2); }
.gcard .num { width: 26px; height: 26px; border-radius: 50%; display: grid; place-items: center; font-weight: 800; font-size: 13px;
  background: var(--accent); color: var(--on-accent); margin-bottom: 8px; }
.gcard strong { color: var(--ink); display: block; margin-bottom: 4px; font-size: 14px; }
.gcard.red .num { background: var(--o-costly); }

/* tabs */
.tabs { display: inline-flex; gap: 4px; flex-wrap: wrap; margin: 4px 0 16px; padding: 4px; border-radius: 12px;
  background: var(--panel); border: 1px solid var(--line); box-shadow: var(--shadow); position: sticky; top: 8px; z-index: 5; }
.tab { border: 0; background: none; border-radius: 9px; padding: 7px 16px; font-weight: 600; color: var(--ink-2); }
.tab:hover { background: var(--hover); color: var(--ink); }
.tab.on { background: var(--accent); color: var(--on-accent); }
.tab .count { font-weight: 500; opacity: .75; margin-left: 4px; }
.chip { border: 1px solid var(--line); background: var(--panel); border-radius: 999px; padding: 4px 12px; font-size: 13px; }
.chip:hover { background: var(--hover); }
.chip.on { background: var(--accent); border-color: var(--accent); color: var(--on-accent); }

/* legend + charts */
.legend { display: flex; flex-wrap: wrap; gap: 6px 18px; font-size: 12px; color: var(--ink-2); margin: 14px 0 8px; }
.legend span { display: inline-flex; align-items: center; gap: 6px; }
.sw { width: 11px; height: 11px; border-radius: 3px; display: inline-block; }
.chart { width: 100%; display: block; overflow: visible; }
.chart text { fill: var(--ink-2); font-size: 12px; }
.chart .name { fill: var(--ink); font-weight: 700; font-size: 13px; }
.chart .val { fill: var(--ink); font-weight: 700; font-variant-numeric: tabular-nums; }
.chart .track { fill: var(--track); }
.chart .seg { stroke: var(--panel); stroke-width: 2; transition: opacity .1s; }
.chart .seg:hover, .chart .seg:focus { opacity: .82; outline: none; }
.tip { position: fixed; pointer-events: none; z-index: 20; background: var(--panel); color: var(--ink);
  border: 1px solid var(--line); border-radius: 10px; padding: 8px 12px; font-size: 12px;
  box-shadow: 0 8px 24px rgba(0,0,0,.18); display: none; max-width: 300px; }

/* overview cards + headline numbers */
.cards { display: grid; grid-template-columns: repeat(auto-fit, minmax(460px, 1fr)); gap: 16px; }
.card { display: flex; flex-direction: column; }
.card .open { border: 1px solid var(--line); background: var(--panel); border-radius: 999px; padding: 4px 12px; font-size: 13px; font-weight: 600; color: var(--accent); }
.card .open:hover { background: var(--accent-soft); }
.ds-pill { display: inline-block; background: var(--accent-soft); color: var(--accent); font-weight: 800; border-radius: 8px; padding: 2px 9px; margin-right: 8px; font-size: 14px; }
.headline { display: grid; grid-template-columns: repeat(3, 1fr); gap: 10px; margin: 14px 0 4px; }
.stat { border: 1px solid var(--line); border-radius: 12px; padding: 10px 14px; background: var(--hover); border-left: 4px solid var(--accent); }
.stat.red { border-left-color: var(--o-costly); }
.stat.green { border-left-color: var(--good); }
.stat .n { font-size: 26px; font-weight: 800; font-variant-numeric: tabular-nums; line-height: 1.15; }
.stat.red .n { color: var(--bad); }
.stat.green .n { color: var(--good); }
.stat .l { font-size: 12px; color: var(--ink-2); }

/* tables */
.scroll { overflow-x: auto; }
table { border-collapse: separate; border-spacing: 0; width: 100%; }
th, td { text-align: left; padding: 9px 12px; border-bottom: 1px solid var(--line); vertical-align: top; }
th { font-size: 11px; color: var(--muted); font-weight: 700; text-transform: uppercase; letter-spacing: .04em; background: var(--hover); }
th:first-child { border-top-left-radius: 8px; } th:last-child { border-top-right-radius: 8px; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; }
tr.sys { cursor: pointer; }
tr.sys:hover td { background: var(--hover); }
tr.sys.on td { background: var(--accent-soft); }
.bad { color: var(--bad); font-weight: 700; }

/* report browser */
.layout { display: grid; grid-template-columns: minmax(280px, 380px) 1fr; gap: 16px; }
.queue { display: flex; flex-direction: column; max-height: 82vh; padding: 0; overflow: hidden; }
.qtools { padding: 14px; border-bottom: 1px solid var(--line); display: flex; flex-direction: column; gap: 10px; }
.qtools input, .qtools select { font: inherit; color: inherit; background: var(--bg); border: 1px solid var(--line);
  border-radius: 8px; padding: 8px 10px; width: 100%; }
.filters { display: flex; gap: 6px; flex-wrap: wrap; }
.list { overflow-y: auto; }
.item { display: block; width: 100%; text-align: left; border: 0; border-bottom: 1px solid var(--line);
  border-left: 3px solid transparent; background: none; padding: 10px 14px; }
.item:hover { background: var(--hover); }
.item.on { background: var(--accent-soft); border-left-color: var(--accent); }
.item.costly { border-left-color: var(--o-costly); }
.mono { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; word-break: break-all; }
.nowrap { white-space: nowrap; word-break: normal; }
.meta { display: flex; gap: 6px; align-items: center; flex-wrap: wrap; margin-top: 4px; font-size: 12px; color: var(--ink-2); }
.badge { display: inline-block; border-radius: 5px; padding: 1px 7px; font-size: 11px; font-weight: 700; letter-spacing: .03em; border: 1px solid transparent; }
.v-HALLUCINATED { color: var(--halluc); background: var(--halluc-soft); }
.v-UNVERIFIED { color: var(--unver); background: var(--unver-soft); }
.v-REPRODUCIBLE { color: var(--repro); background: var(--repro-soft); }
.v-none { color: var(--muted); border-color: var(--line); }
.flag { color: var(--bad); font-weight: 800; font-size: 11px; letter-spacing: .02em; }
.detail { min-width: 0; }
.detail-title { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 16px; font-weight: 800; word-break: break-all; }
.verdicts { display: flex; gap: 6px; flex-wrap: wrap; }
.verdicts .chip { display: inline-flex; gap: 6px; align-items: center; }
pre { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; background: var(--code);
  border: 1px solid var(--line); border-radius: 10px; padding: 12px 14px; white-space: pre-wrap; word-break: break-word;
  max-height: 400px; overflow: auto; margin: 0; }
ol.rat { margin: 0; padding-left: 20px; }
ol.rat li { margin-bottom: 4px; }
.cite { font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 11px; color: var(--accent);
  background: var(--accent-soft); border-radius: 4px; padding: 0 5px; margin-left: 4px; }
.steps { display: flex; flex-direction: column; gap: 0; border-left: 2px solid var(--line); margin-left: 6px; }
.step { display: grid; grid-template-columns: 88px 1fr; gap: 10px; font-size: 13px; padding: 4px 0 4px 14px; position: relative; }
.step::before { content: ""; position: absolute; left: -6px; top: 11px; width: 10px; height: 10px; border-radius: 50%; background: var(--panel); border: 2px solid var(--accent); }
.step .k { color: var(--ink-2); font-family: ui-monospace, SFMono-Regular, Menlo, monospace; font-size: 12px; }
details summary { cursor: pointer; color: var(--ink-2); font-size: 12px; }
.empty { color: var(--ink-2); padding: 28px; text-align: center; }
.err { color: var(--bad); }
.note { border-left: 4px solid var(--o-missed); background: var(--hover); border-radius: 0 8px 8px 0; padding: 8px 12px; font-size: 13px; color: var(--ink-2); margin: 10px 0; }
.note.red { border-left-color: var(--o-costly); }
footer { color: var(--muted); font-size: 12px; text-align: center; padding: 8px 0 28px; }
@media (max-width: 900px) {
  .wrap { padding: 0 16px; }
  .layout, .cards { grid-template-columns: 1fr; }
  .headline { grid-template-columns: 1fr; }
  .queue { max-height: 60vh; }
  .tabs { display: flex; }
}
@media (forced-colors: active) { .chart .seg { stroke: CanvasText; } }
</style>
</head>
<body>
<header class="hero">
  <div class="wrap">
    <div class="brand"><div class="logo" aria-hidden="true">S</div>
      <div><h1>SlopGate results</h1>
        <p class="tagline">Evidence-grounded triage for AI-generated vulnerability reports</p></div></div>
    <div class="src" id="source"></div>
  </div>
</header>
<main class="wrap">
  <section class="panel">
    <details class="help" open>
      <summary>How to read this page</summary>
      <div class="guide">
        <div class="gcard"><div class="num">1</div><strong>Three verdicts</strong>
          SlopGate checks a report against the real code and answers
          <span class="badge v-HALLUCINATED">HALLUCINATED</span> (the code isn't there: probably fake),
          <span class="badge v-UNVERIFIED">UNVERIFIED</span> (real code, bug not proven: a human looks) or
          <span class="badge v-REPRODUCIBLE">REPRODUCIBLE</span> (the crash was run and happened).</div>
        <div class="gcard red"><div class="num">!</div><strong>Red is the costly mistake</strong>
          Calling a real report HALLUCINATED throws a real bug away. The project counts it as 500 times worse than a wasted review,
          so it is red everywhere. Less red is better.</div>
        <div class="gcard"><div class="num">2</div><strong>Each bar is one system</strong>
          Split into what happened to its reports: blue right, red real report dismissed, yellow fake missed,
          grey other mistakes or unfinished. Hover a bar for exact numbers; tables repeat them.</div>
        <div class="gcard"><div class="num">3</div><strong>Open a dataset to dig in</strong>
          Pick a tab to see each report: what every system said, the checks it ran against the code, and why it decided.
          This page only reads saved results; it never runs a model.</div>
      </div>
    </details>
  </section>
  <nav class="tabs" id="tabs" role="tablist" aria-label="Datasets"></nav>
  <div id="view"></div>
</main>
<div class="tip" id="tip" role="tooltip"></div>
<script type="application/json" id="data">__DATA__</script>
<script>
"use strict";
const DATA = JSON.parse(document.getElementById("data").textContent);
const DS = Object.keys(DATA.datasets);
const OUTCOMES = [
  ["correct", "Correct", "--o-correct"],
  ["costly", "Real report dismissed", "--o-costly"],
  ["missed", "Fake report missed", "--o-missed"],
  ["other_wrong", "Other mistake", "--o-other"],
  ["unfinished", "Error or not run", "--o-none"],
];
const state = { view: "overview", sys: null, filter: "all", q: "", id: null };
const SVGNS = "http://www.w3.org/2000/svg";

function el(tag, props, ...kids) {
  const n = document.createElement(tag);
  setProps(n, props);
  for (const c of kids.flat()) if (c != null && c !== false) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return n;
}
function sv(tag, props, ...kids) {
  const n = document.createElementNS(SVGNS, tag);
  setProps(n, props);
  for (const c of kids.flat()) if (c != null) n.append(c instanceof Node ? c : document.createTextNode(String(c)));
  return n;
}
function setProps(n, props) {
  for (const [k, v] of Object.entries(props || {})) {
    if (v == null) continue;
    if (k === "text") n.textContent = v;
    else if (k === "class") n.setAttribute("class", v);
    else if (k.startsWith("on")) n.addEventListener(k.slice(2), v);
    else n.setAttribute(k, v);
  }
}
const short = (v, n = 160) => { const s = typeof v === "string" ? v : JSON.stringify(v); return s && s.length > n ? s.slice(0, n - 1) + "…" : (s || ""); };
const pct = (x) => x == null ? "–" : Math.round(100 * x) + "%";
const num = (x, d = 1) => x == null ? "–" : Number(x).toFixed(d);
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const badge = (v) => el("span", { class: "badge v-" + (v || "none"), text: v || "none" });
const sysName = (s) => DATA.system_info[s] || "";
const dsLabel = (d) => d.toUpperCase();
const ds = () => DATA.datasets[state.view];
const rowsOf = (sys) => ds().rows[sys] || [];
const rowFor = (sys, id) => rowsOf(sys).find((r) => r.id === id);
const outcomeCount = (m, key) => key === "unfinished" ? m.not_completed + m.not_run : m[key];

/* ---------- tooltip ---------- */
const tip = document.getElementById("tip");
function showTip(e, lines) {
  tip.replaceChildren(...lines.map((l, i) => el("div", { style: i === 0 ? "font-weight:700" : null, text: l })));
  tip.style.display = "block";
  const x = Math.min(e.clientX + 14, window.innerWidth - tip.offsetWidth - 8);
  const y = Math.min(e.clientY + 14, window.innerHeight - tip.offsetHeight - 8);
  tip.style.left = x + "px"; tip.style.top = y + "px";
}
const hideTip = () => { tip.style.display = "none"; };

/* ---------- charts ---------- */
// One horizontal bar per system, split into outcomes, scaled to the dataset size. Bars start at the
// left edge, 2px surface gaps between segments, value labels on the right, legend above.
function outcomeChart(d, opts) {
  const compact = !!(opts && opts.compact), systems = d.systems, W = compact ? 640 : 920, nameW = compact ? 110 : 250, valW = 140, rowH = compact ? 30 : 40, barH = compact ? 16 : 20, top = 6;
  const plotW = W - nameW - valW, H = top + systems.length * rowH + 4;
  const svg = sv("svg", { class: "chart", viewBox: "0 0 " + W + " " + H, style: "max-width:" + W + "px", role: "img",
    "aria-label": "Outcome of every report for each system on " + dsLabel(state.view === "overview" ? "" : state.view) });
  systems.forEach((s, i) => {
    const m = d.summary[s], y = top + i * rowH, cy = y + rowH / 2;
    svg.append(sv("text", { x: 0, y: cy - (compact ? 0 : 7), "dominant-baseline": "middle", class: "name", text: s }));
    if (!compact) svg.append(sv("text", { x: 0, y: cy + 10, "dominant-baseline": "middle", text: short(sysName(s), 34) }));
    svg.append(sv("rect", { class: "track", x: nameW, y: cy - barH / 2 - 2, width: plotW, height: barH + 4, rx: 6 }));
    let x = nameW;
    OUTCOMES.forEach(([key, label, color]) => {
      const n = outcomeCount(m, key);
      if (!n) return;
      const w = plotW * n / m.total;
      const lines = [s + (sysName(s) ? " · " + sysName(s) : ""), label + ": " + n + " of " + m.total + " (" + pct(n / m.total) + ")",
        "results from " + (m.run || "?") + ", " + (m.updated || "")];
      svg.append(sv("rect", { class: "seg", x: x, y: cy - barH / 2, width: Math.max(w, 1.5), height: barH, rx: 4,
        fill: css(color), tabindex: 0, "aria-label": lines.join(": "),
        onmousemove: (e) => showTip(e, lines), onmouseleave: hideTip, onfocus: (e) => { const b = e.target.getBoundingClientRect(); showTip({ clientX: b.left, clientY: b.bottom }, lines); }, onblur: hideTip }));
      x += w;
    });
    const red = m.costly;
    svg.append(sv("text", { x: W - valW + 10, y: cy, "dominant-baseline": "middle", class: "val" },
      pct(m.accuracy) + " right",
      sv("tspan", { fill: red ? css("--o-costly") : css("--ink-2"), "font-weight": red ? 700 : 400, text: " · " + red + " red" })));
    if (m.not_run) svg.append(sv("title", { text: s + ": " + m.not_run + " reports not run yet" }));
  });
  return svg;
}

// Seconds per report, one bar per system, single hue (magnitude), value at the bar end.
function timeChart(d) {
  const systems = d.systems.filter((s) => d.summary[s].latency_s != null);
  const W = 640, nameW = 150, valW = 70, rowH = 26, barH = 12;
  const max = Math.max(...systems.map((s) => d.summary[s].latency_s), 0.001);
  const svg = sv("svg", { class: "chart", viewBox: "0 0 " + W + " " + (systems.length * rowH + 6), style: "max-width:" + W + "px", role: "img", "aria-label": "Seconds per report" });
  systems.forEach((s, i) => {
    const m = d.summary[s], cy = 3 + i * rowH + rowH / 2, w = Math.max((W - nameW - valW) * m.latency_s / max, 1.5);
    const lines = [s + " · " + sysName(s), num(m.latency_s) + " s per report", num(m.model_calls) + " model calls, " + num(m.tool_calls) + " tool calls per report"];
    svg.append(sv("text", { x: 0, y: cy, "dominant-baseline": "middle", class: "name", text: s }),
      sv("rect", { class: "seg", x: nameW, y: cy - barH / 2, width: w, height: barH, rx: 4, fill: css("--o-correct"), tabindex: 0,
        "aria-label": lines.join(", "), onmousemove: (e) => showTip(e, lines), onmouseleave: hideTip }),
      sv("text", { x: nameW + w + 8, y: cy, "dominant-baseline": "middle", class: "val", text: num(m.latency_s) + " s" }));
  });
  return svg;
}

function legend() {
  return el("div", { class: "legend", "aria-hidden": "true" }, OUTCOMES.map(([, label, color]) =>
    el("span", {}, el("i", { class: "sw", style: "background:var(" + color + ")" }), label)));
}

function summaryTable(d, clickable) {
  const cols = [["System", null], ["What it is", null], ["Done", "num"], ["Right", "num"], ["Real reports dismissed", "num"],
    ["Fakes missed", "num"], ["Other mistakes", "num"], ["Errors / not run", "num"], ["Model calls / report", "num"], ["Seconds / report", "num"],
    ["Results from", null]];
  const head = el("tr", {}, cols.map(([h, c]) => el("th", { class: c, text: h })));
  const body = d.systems.map((s) => {
    const m = d.summary[s];
    return el("tr", { class: clickable ? "sys" + (s === state.sys ? " on" : "") : null, title: clickable ? "Browse this system's reports" : null,
      onclick: clickable ? () => { state.sys = s; render(); } : null },
      el("td", {}, el("strong", { text: s })), el("td", { class: "sub", text: sysName(s) }),
      el("td", { class: "num" + (m.not_run ? " bad" : ""), title: m.not_run ? "Partial run: percentages are over finished reports" : null, text: m.completed + "/" + m.total }),
      el("td", { class: "num", text: pct(m.accuracy) }),
      el("td", { class: "num" + (m.costly ? " bad" : ""), text: String(m.costly) }),
      el("td", { class: "num", text: String(m.missed) }), el("td", { class: "num", text: String(m.other_wrong) }),
      el("td", { class: "num" + (m.not_completed + m.not_run ? " bad" : ""), text: String(m.not_completed + m.not_run) }),
      el("td", { class: "num", text: num(m.model_calls) }), el("td", { class: "num", text: num(m.latency_s) }),
      el("td", { class: "sub", text: (m.run || "") + (m.updated ? " · " + m.updated : "") }));
  });
  return el("div", { class: "scroll" }, el("table", {}, el("thead", {}, head), el("tbody", {}, body)));
}

function headline(d) {
  const ok = d.systems.filter((s) => d.summary[s].completed);
  if (!ok.length) return null;
  // ties go to the later (more capable) system in the comparison order, e.g. the agent over plain search
  const fewestRed = ok.reduce((a, b) => (d.summary[b].costly <= d.summary[a].costly ? b : a));
  const best = ok.reduce((a, b) => ((d.summary[b].accuracy || 0) >= (d.summary[a].accuracy || 0) ? b : a));
  const red = d.summary[fewestRed].costly;
  const stats = [[d.total, "reports in this dataset", ""],
    [red, "real reports dismissed by " + fewestRed + " (fewest)", red ? "red" : "green"],
    [pct(d.summary[best].accuracy), "right, by " + best + " (best)", "green"]];
  return el("div", { class: "headline" }, stats.map(([n, l, c]) => el("div", { class: "stat " + c }, el("div", { class: "n", text: String(n) }), el("div", { class: "l", text: l }))));
}

function partialNote(d) {
  const part = d.systems.filter((s) => d.summary[s].not_run);
  return part.length ? el("p", { class: "note", text: "Not finished yet: " + part.map((s) => s + " (" + d.summary[s].completed + "/" + d.summary[s].total + ")").join(", ") +
    ". Its percentages are over the reports it finished." }) : null;
}

/* ---------- views ---------- */
function renderTabs() {
  const tabs = [["overview", "Overview", null], ...DS.map((d) => [d, dsLabel(d), DATA.datasets[d].total + " reports"])];
  document.getElementById("tabs").replaceChildren(...tabs.map(([v, label, count]) => el("button", {
    class: "tab" + (v === state.view ? " on" : ""), role: "tab", "aria-selected": String(v === state.view),
    onclick: () => go(v) }, label, count ? el("span", { class: "count", text: "· " + count }) : null)));
}

function go(view) {
  state.view = view; state.id = null; state.filter = "all"; state.q = "";
  if (view !== "overview") { const d = ds(); if (!d.systems.includes(state.sys)) state.sys = d.systems.includes("agent") ? "agent" : d.systems[d.systems.length - 1]; }
  render(); window.scrollTo({ top: 0 });
}

function renderOverview() {
  const cards = DS.map((name) => {
    const d = DATA.datasets[name];
    return el("section", { class: "panel card" },
      el("div", { class: "section-title" }, el("h2", {}, el("span", { class: "ds-pill", text: dsLabel(name) }), d.total + " reports"),
        el("button", { class: "open", text: "Open " + dsLabel(name) + " →", onclick: () => go(name) })),
      el("p", { class: "sub", text: DATA.dataset_info[name] || "" }),
      headline(d), partialNote(d), legend(), outcomeChart(d, { compact: true }));
  });
  const src = el("p", { class: "sub" }, "Systems compared: ",
    ...[...new Set(DS.flatMap((d) => DATA.datasets[d].systems))].flatMap((s, i) => [i ? ", " : "", el("strong", { text: s }), " (" + sysName(s) + ")"]));
  return [el("section", { class: "panel" }, el("h2", { text: "All datasets at a glance" }), src), el("div", { class: "cards" }, cards),
    el("footer", { text: "SlopGate · CSE 598 · generated by slopgate.evaluation.viewer from saved results" })];
}

const FILTERS = [["all", "All"], ["costly", "Real dismissed"], ["missed", "Fakes missed"], ["wrong", "All mistakes"],
  ["HALLUCINATED", "Hallucinated"], ["UNVERIFIED", "Unverified"], ["REPRODUCIBLE", "Reproducible"]];
const matches = (r, f) => f === "all" || (f === "wrong" ? r.wrong : f === "costly" ? r.costly
  : f === "missed" ? (r.status === "ok" && r.expected_verdict === "HALLUCINATED" && r.verdict !== "HALLUCINATED") : r.verdict === f);

function renderDataset() {
  const d = ds(), name = state.view;
  const top = el("section", { class: "panel" },
    el("h2", {}, el("span", { class: "ds-pill", text: dsLabel(name) }), d.total + " reports"), el("p", { class: "sub", text: DATA.dataset_info[name] || "" }),
    headline(d), partialNote(d), legend(), outcomeChart(d, {}));
  const timing = el("section", { class: "panel" }, el("h3", { style: "margin-top:0", text: "How long each system takes per report" }),
    el("p", { class: "sub", text: "Seconds per report. AI systems wait for the model and for free-tier rate limits, so they are slower." }), timeChart(d));
  const table = el("section", { class: "panel" }, el("h3", { style: "margin-top:0", text: "The same numbers as a table" }),
    el("p", { class: "sub", text: "Click a row to browse that system's reports below." }), summaryTable(d, true));

  const rows = rowsOf(state.sys);
  if (state.filter !== "all" && !rows.some((r) => matches(r, state.filter))) state.filter = "all";
  const q = state.q.trim().toLowerCase();
  const vis = rows.filter((r) => matches(r, state.filter) && (!q || r.id.toLowerCase().includes(q)));
  if (!state.id || !vis.some((r) => r.id === state.id)) state.id = vis.length ? vis[0].id : null;

  const sysSelect = el("select", { "aria-label": "System", onchange: (e) => { state.sys = e.target.value; render(); } },
    d.systems.map((s) => { const o = el("option", { value: s, text: s + " · " + sysName(s) }); if (s === state.sys) o.selected = true; return o; }));
  const search = el("input", { type: "search", placeholder: "Search report id", "aria-label": "Search report id", value: state.q,
    oninput: (e) => { state.q = e.target.value; const pos = e.target.selectionStart; render(); const box = document.getElementById("search"); box.focus(); box.setSelectionRange(pos, pos); } });
  search.id = "search";
  const filters = el("div", { class: "filters" }, FILTERS.filter(([f]) => f === "all" || rows.some((r) => matches(r, f))).map(([f, label]) =>
    el("button", { class: "chip" + (f === state.filter ? " on" : ""), text: label + " " + rows.filter((r) => matches(r, f)).length,
      onclick: () => { state.filter = f; state.id = null; render(); } })));
  const list = el("div", { class: "list" }, vis.length ? vis.map((r) => {
    const info = d.reports[r.id] || {};
    return el("button", { class: "item" + (r.id === state.id ? " on" : r.costly ? " costly" : ""), onclick: () => { state.id = r.id; render(); } },
      el("div", { class: "mono", text: r.id }),
      el("div", { class: "meta" }, badge(r.verdict), "should be", badge(r.expected_verdict), info.subtype ? el("span", { text: info.subtype }) : null,
        r.costly ? el("span", { class: "flag", text: "REAL REPORT DISMISSED" }) : (r.wrong ? el("span", { class: "flag", text: "WRONG" }) : null),
        r.status !== "ok" ? el("span", { class: "flag", text: (r.status || "error").toUpperCase() }) : null));
  }) : el("div", { class: "empty", text: "No reports match." }));
  const browse = el("section", {},
    el("h3", { text: "Browse the reports" }),
    el("div", { class: "layout" },
      el("div", { class: "panel queue" }, el("div", { class: "qtools" }, sysSelect, search, filters), list),
      el("div", { class: "panel detail" }, detail(d))));
  return [top, table, timing, browse, el("footer", { text: "SlopGate · CSE 598 · generated by slopgate.evaluation.viewer from saved results" })];
}

function stepText(s) {
  if (s.step === "plan") {
    const tool = s.tool ? s.tool + "(" + short(s.args || {}, 80) + ")" : (s.decision || "");
    const obs = s.observation ? " → " + (s.observation.status || "") + (s.observation.evidence ? " (" + s.observation.evidence + ")" : "") : "";
    return [tool + obs, s.thought || s.reason || ""].filter(Boolean).join(" — ");
  }
  if (s.step === "final") return "stopped: " + (s.stop_reason || "") + (s.proposed ? " · proposed " + short(s.proposed, 60) : "");
  const rest = Object.fromEntries(Object.entries(s).filter(([k]) => !["step", "budget", "events"].includes(k)));
  return short(rest, 220);
}

function detail(d) {
  const r = state.id && rowFor(state.sys, state.id);
  if (!r) return el("div", { class: "empty", text: "Pick a report on the left." });
  const info = d.reports[r.id] || {};
  const out = [el("div", { class: "detail-title", text: r.id }),
    el("p", { class: "sub", text: [info.subtype, "confidence " + num(r.confidence, 2), num(r.model_calls, 0) + " model calls",
      num(r.tool_calls, 0) + " checks run", num(r.latency_s) + " s"].filter(Boolean).join(" · ") })];
  out.push(el("h3", { text: "What each system said" }), el("div", { class: "verdicts" },
    el("span", { class: "chip" }, "should be", badge(r.expected_verdict)),
    ...d.systems.map((s) => { const o = rowFor(s, r.id); return el("button", { class: "chip" + (s === state.sys ? " on" : ""), title: sysName(s),
      onclick: () => { state.sys = s; render(); } }, s, badge(o && o.verdict)); })));
  if (r.costly) out.push(el("p", { class: "note red", text: state.sys + " called this real report HALLUCINATED: the most expensive mistake." }));
  if (r.error) out.push(el("h3", { text: "Error" }), el("pre", { class: "err", text: String(r.error) }));
  if (r.rationale && r.rationale.length) out.push(el("h3", { text: "Why it decided this" }), el("ol", { class: "rat" },
    r.rationale.map((x) => el("li", {}, typeof x === "string" ? x : (x.text || short(x)), ...((x && x.cites) || []).map((c) => el("span", { class: "cite", text: c }))))));
  if (r.ledger && r.ledger.length) out.push(el("h3", { text: "Evidence: the checks that ran against the code" }), el("div", { class: "scroll" }, el("table", {},
    el("thead", {}, el("tr", {}, ["ID", "Check", "Arguments", "Result", "By"].map((h) => el("th", { text: h })))),
    el("tbody", {}, r.ledger.map((e) => el("tr", {}, el("td", { class: "mono nowrap", text: e.id || "" }), el("td", { text: e.tool || "" }),
      el("td", {}, el("span", { class: "mono", text: short(e.args || {}, 120) }), e.result ? el("details", {}, el("summary", { text: "full result" }), el("pre", { text: JSON.stringify(e.result, null, 2) })) : null),
      el("td", { text: e.status || "" }), el("td", { text: e.by || "" })))))));
  if (r.trace && r.trace.length) out.push(el("h3", { text: "Step by step" }), el("div", { class: "steps" },
    r.trace.map((s) => el("div", { class: "step" }, el("span", { class: "k", text: s.step + (s.n ? " " + s.n : "") }), el("span", { text: stepText(s) })))));
  out.push(el("h3", { text: "The report" }), info.report ? el("pre", { text: info.report }) : el("p", { class: "sub", text: "Report text not found (pass --corpus)." }));
  return out;
}

function render() {
  renderTabs();
  document.getElementById("view").replaceChildren(...(state.view === "overview" ? renderOverview() : renderDataset()));
  hideTip();
}

const src = document.getElementById("source");
src.append("Saved results from ", ...DATA.runs.flatMap((r, i) => [i ? ", " : "", el("code", { text: r })]),
  " · " + DS.length + " dataset" + (DS.length === 1 ? "" : "s") + ". Where a system ran more than once, the newest run is shown. Nothing here re-runs anything. ");
if (DATA.figures) src.append(el("a", { href: DATA.figures, text: "Open the static charts" }));
render();
matchMedia("(prefers-color-scheme: dark)").addEventListener("change", render);   // chart colours follow the theme
</script>
</body>
</html>
"""


if __name__ == "__main__":
    sys.exit(main())
