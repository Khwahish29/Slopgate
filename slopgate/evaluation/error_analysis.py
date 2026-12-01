"""Error analysis over saved predictions (the layout written by slopgate.evaluation.resume).

Usage:
    python3 -m slopgate.evaluation.error_analysis \
        --results results/reproduction --data-dir corpus \
        --out results/reproduction/error_analysis [--systems agent b1 b3_llm] [--sample N]

Input:  <results>/<dataset>/<system>_predictions.jsonl  (rows from harness.make_result_row)
        <data-dir>/<dataset>/<dataset>.jsonl             (optional: gold items, for tier/subtype/style)
Output: <out>/error_analysis.md and <out>/error_analysis.json

Gold comes from scoring.expected_label (the same mapping the harness used). A FALSE DISMISSAL is a
report whose gold label is real (UNVERIFIED / REPRODUCIBLE) that a system called HALLUCINATED; those
are listed first. Missing traces, systems, datasets or rows whose status is not "ok" are reported as
warnings and skipped: this script never fails because the inputs are incomplete.

Trace details (--sample) are read from the row's inline `trace` (the step whose step == "final"),
then from a `trace_file` JSON if the row has one. harness rows do not currently carry trace_file.
"""
import argparse
import json
import os
import sys
from collections import Counter, defaultdict

from .scoring import LABELS, expected_label

REAL = ("UNVERIFIED", "REPRODUCIBLE")
GROUP_FIELDS = ("tier", "subtype", "style", "injection")
SUFFIX = "_predictions.jsonl"


class Analysis:
    def __init__(self):
        self.warnings = []

    def warn(self, msg):
        self.warnings.append(msg)
        print("WARNING:", msg, file=sys.stderr)


# --------------------------------------------------------------------------- loading

def _read_jsonl(path, an):
    rows = []
    try:
        with open(path, encoding="utf-8") as f:
            for n, line in enumerate(f, 1):
                if not line.strip():
                    continue
                try:
                    rows.append(json.loads(line))
                except json.JSONDecodeError:
                    an.warn("%s:%d: not valid JSON, skipped" % (path, n))
    except OSError as e:
        an.warn("cannot read %s (%s)" % (path, e))
    return rows


def discover(results, systems, an):
    """{dataset: {system: path}}. A dataset is a sub-directory holding *_predictions.jsonl; a results
    directory that holds them directly is treated as one dataset named after the directory."""
    found = defaultdict(dict)
    if not os.path.isdir(results):
        an.warn("results directory %s does not exist" % results)
        return {}

    def scan(d, name):
        for f in sorted(os.listdir(d)):
            if f.endswith(SUFFIX):
                found[name][f[:-len(SUFFIX)]] = os.path.join(d, f)
    scan(results, os.path.basename(os.path.normpath(results)))
    for sub in sorted(os.listdir(results)):
        p = os.path.join(results, sub)
        if os.path.isdir(p) and sub not in ("logs", "error_analysis"):
            scan(p, sub)
    out = {}
    for ds, sysmap in sorted(found.items()):
        if systems:
            for s in systems:
                if s not in sysmap:
                    an.warn("dataset %s: no predictions for system %s" % (ds, s))
            sysmap = {s: p for s, p in sysmap.items() if s in systems}
        if sysmap:
            out[ds] = dict(sorted(sysmap.items()))
    if not out:
        an.warn("no *%s files found under %s" % (SUFFIX, results))
    return out


def load_items(data_dir, dataset, an):
    if not data_dir:
        return {}
    path = os.path.join(data_dir, dataset, dataset + ".jsonl")
    if not os.path.isfile(path):
        an.warn("dataset %s: no gold file at %s; using expected_verdict from the prediction rows" % (dataset, path))
        return {}
    return {it["id"]: it for it in _read_jsonl(path, an) if isinstance(it, dict) and "id" in it}


def gold_of(row, item, an, where):
    """expected_label(item) when the item is known, else the row's own expected_verdict."""
    if item is not None:
        try:
            g = expected_label(item)
        except (ValueError, KeyError) as e:
            an.warn("%s: cannot map gold label (%s)" % (where, e))
            g = None
        if g and row.get("expected_verdict") not in (None, g):
            an.warn("%s: prediction row says expected %s but the dataset says %s (stale results?); using the dataset"
                    % (where, row.get("expected_verdict"), g))
        if g:
            return g
    g = row.get("expected_verdict")
    if g in LABELS:
        return g
    try:
        return expected_label(row)
    except (ValueError, KeyError):
        return None


# --------------------------------------------------------------------------- traces

def final_step(row, an, where):
    """(final step dict or None, source). Inline trace first, then trace_file."""
    for step in reversed(row.get("trace") or []):
        if isinstance(step, dict) and step.get("step") == "final":
            return step, "inline"
    tf = row.get("trace_file")
    if tf:
        try:
            with open(tf, encoding="utf-8") as f:
                data = json.load(f)
            for step in reversed(data.get("steps") or []):
                if isinstance(step, dict) and step.get("step") == "final":
                    return step, "trace_file"
        except (OSError, ValueError, AttributeError) as e:
            an.warn("%s: trace_file %s unreadable (%s)" % (where, tf, e))
    return None, None


def case_detail(row, an, where):
    fin, src = final_step(row, an, where)
    ledger = {r.get("id"): r for r in (row.get("ledger") or []) if isinstance(r, dict)}
    cites = []
    for s in row.get("rationale") or []:
        if isinstance(s, dict):
            cites += [c for c in s.get("cites") or [] if c not in cites]
    cited = []
    for c in cites:
        r = ledger.get(c)
        cited.append({"id": c, "tool": r.get("tool"), "args": r.get("args"), "status": r.get("status"),
                      "by": r.get("by")} if r else {"id": c, "missing": True})
    if fin is None and (row.get("trace") or row.get("trace_file")):
        an.warn("%s: trace has no final step" % where)
    return {"trace_source": src,
            "stop_reason": (fin or {}).get("stop_reason"),
            "claim_states": (fin or {}).get("claim_states"),
            "proposed_verdict": (fin or {}).get("proposed_verdict"),
            "finalize_events": (fin or {}).get("finalize_events"),
            "rationale": [s.get("text") for s in row.get("rationale") or [] if isinstance(s, dict)],
            "cited_ledger_rows": cited,
            "trace_file": row.get("trace_file")}


# --------------------------------------------------------------------------- analysis

def analyse(results, data_dir, systems=None, sample=0):
    an = Analysis()
    out = {"results": results, "data_dir": data_dir, "datasets": {}, "warnings": an.warnings}
    for ds, sysmap in discover(results, systems, an).items():
        items = load_items(data_dir, ds, an)
        dsout = {"systems": {}, "disagreements": {}}
        correct_by = {}                                  # system -> {id: correct?}
        for system, path in sysmap.items():
            rows = _read_jsonl(path, an)
            status = Counter(str(r.get("status")) for r in rows)
            if status.get("ok", 0) < len(rows):
                an.warn("%s/%s: %d of %d rows are not status ok (%s); they are excluded"
                        % (ds, system, len(rows) - status.get("ok", 0), len(rows),
                           ", ".join("%s=%d" % kv for kv in sorted(status.items()) if kv[0] != "ok")))
            confusion = {g: {p: 0 for p in LABELS} for g in LABELS}
            fd, errors, correct = [], [], {}
            for r in rows:
                rid = r.get("id")
                if r.get("status") != "ok" or rid is None:
                    continue
                where = "%s/%s/%s" % (ds, system, rid)
                item = items.get(rid)
                if items and item is None:
                    an.warn("%s: id not in the dataset file" % where)
                gold, pred = gold_of(r, item, an, where), r.get("verdict")
                if gold not in LABELS or pred not in LABELS:
                    an.warn("%s: unusable labels gold=%r predicted=%r" % (where, gold, pred))
                    continue
                confusion[gold][pred] += 1
                correct[rid] = gold == pred
                if gold == pred:
                    continue
                src = item or r
                case = {"id": rid, "gold": gold, "predicted": pred,
                        "false_dismissal": gold in REAL and pred == "HALLUCINATED",
                        "trace_file": r.get("trace_file"), "row": r}
                for f in GROUP_FIELDS:
                    if src.get(f) is not None:
                        case[f] = src.get(f)
                (fd if case["false_dismissal"] else errors).append(case)
            correct_by[system] = correct
            by_pair = Counter("%s->%s" % (c["gold"], c["predicted"]) for c in errors)
            groups = {}
            for f in GROUP_FIELDS:
                vals = Counter("%s | %s->%s" % (c[f], c["gold"], c["predicted"]) for c in fd + errors if f in c)
                if vals:
                    groups[f] = dict(sorted(vals.items()))
            ok = sum(correct.values())
            sysout = {"rows": len(rows), "status": dict(status), "scored": len(correct), "correct": ok,
                      "accuracy": ok / len(correct) if correct else None,
                      "confusion": confusion,
                      "false_dismissals": [{k: c.get(k) for k in ("id", "tier", "subtype", "gold", "predicted", "trace_file")}
                                           for c in fd],
                      "errors_by_pair": dict(sorted(by_pair.items())),
                      "errors_by_group": groups,
                      "errors": [{k: c.get(k) for k in ("id", "gold", "predicted") + GROUP_FIELDS if c.get(k) is not None}
                                 for c in errors]}
            if sample:
                cases = (fd + sorted(errors, key=lambda c: (c["gold"], c["predicted"], str(c["id"]))))[:sample]
                sysout["sample"] = [dict({k: c.get(k) for k in ("id", "gold", "predicted", "false_dismissal", "tier", "subtype")},
                                         **case_detail(c["row"], an, "%s/%s/%s" % (ds, system, c["id"])))
                                    for c in cases]
            dsout["systems"][system] = sysout
        agents = [s for s in correct_by if s.startswith("agent")]
        baselines = [s for s in correct_by if not s.startswith("agent")]
        for a in agents:
            for b in baselines:
                common = sorted(set(correct_by[a]) & set(correct_by[b]), key=str)
                dsout["disagreements"]["%s vs %s" % (a, b)] = {
                    "compared": len(common),
                    "agent_right_baseline_wrong": [i for i in common if correct_by[a][i] and not correct_by[b][i]],
                    "baseline_right_agent_wrong": [i for i in common if correct_by[b][i] and not correct_by[a][i]]}
        if correct_by and not agents:
            dsout["disagreements_note"] = "no agent system in this dataset: nothing to compare"
        out["datasets"][ds] = dsout
    return out


# --------------------------------------------------------------------------- markdown

def _md_confusion(conf):
    lines = ["| gold \\ predicted | " + " | ".join(LABELS) + " |", "|---|" + "---|" * len(LABELS)]
    for g in LABELS:
        lines.append("| %s | %s |" % (g, " | ".join(str(conf[g][p]) for p in LABELS)))
    return lines


def to_markdown(res):
    L = ["# SlopGate error analysis", "",
         "Results: `%s`  Data: `%s`" % (res["results"], res["data_dir"]), ""]
    total_fd = [(ds, s, c) for ds, d in res["datasets"].items() for s, so in d["systems"].items()
                for c in so["false_dismissals"]]
    L += ["## FALSE DISMISSALS (real report predicted HALLUCINATED)", ""]
    if total_fd:
        L += ["**%d false dismissal(s).** Each one auto-closes a real vulnerability." % len(total_fd), "",
              "| dataset | system | report | tier | trace file |", "|---|---|---|---|---|"]
        L += ["| %s | %s | %s | %s | %s |" % (ds, s, c["id"], c.get("tier") or "", c.get("trace_file") or "(inline trace)")
              for ds, s, c in total_fd]
    else:
        L.append("None. 0 false dismissals across all datasets and systems.")
    L.append("")
    for ds, d in res["datasets"].items():
        L += ["## Dataset %s" % ds, ""]
        for s, so in d["systems"].items():
            acc = "n/a" if so["accuracy"] is None else "%.3f" % so["accuracy"]
            L += ["### %s" % s, "",
                  "Scored %d of %d rows; accuracy %s; status %s." % (
                      so["scored"], so["rows"], acc, ", ".join("%s=%d" % kv for kv in sorted(so["status"].items()))), ""]
            L += _md_confusion(so["confusion"]) + [""]
            if so["errors_by_pair"]:
                L.append("Other errors by gold->predicted: " +
                         ", ".join("%s: %d" % kv for kv in so["errors_by_pair"].items()))
                L.append("")
            for f, vals in so["errors_by_group"].items():
                L.append("Errors by %s: " % f + ", ".join("%s: %d" % kv for kv in vals.items()))
            if so["errors_by_group"]:
                L.append("")
            for c in so.get("sample", []):
                L += ["#### Sample: %s (gold %s, predicted %s%s)" % (
                    c["id"], c["gold"], c["predicted"], ", FALSE DISMISSAL" if c["false_dismissal"] else ""), "",
                    "- stop_reason: `%s`" % c["stop_reason"],
                    "- claim_states: `%s`" % json.dumps(c["claim_states"]),
                    "- finalize_events: %s" % ("; ".join(c["finalize_events"] or []) or "(none)"),
                    "- rationale: %s" % (" ".join(t for t in c["rationale"] if t) or "(none)"),
                    "- cited ledger rows:"]
                L += ["  - %s %s %s -> %s" % (r["id"], r.get("tool", "?"), json.dumps(r.get("args")), r.get("status", "MISSING"))
                      for r in c["cited_ledger_rows"]] or ["  - (none)"]
                L += ["- trace: %s" % (c["trace_source"] or "not available"), ""]
        for pair, dd in d["disagreements"].items():
            L += ["### Disagreements: %s (%d reports compared)" % (pair, dd["compared"]), "",
                  "- agent right, baseline wrong (%d): %s" % (len(dd["agent_right_baseline_wrong"]),
                                                             ", ".join(dd["agent_right_baseline_wrong"]) or "none"),
                  "- baseline right, agent wrong (%d): %s" % (len(dd["baseline_right_agent_wrong"]),
                                                             ", ".join(dd["baseline_right_agent_wrong"]) or "none"), ""]
        if d.get("disagreements_note"):
            L += ["_%s._" % d["disagreements_note"], ""]
    if res["warnings"]:
        L += ["## Warnings", ""] + ["- %s" % w for w in res["warnings"]] + [""]
    return "\n".join(L)


def _jsonable(res):
    return json.loads(json.dumps(res, default=str))


def main(argv=None):
    ap = argparse.ArgumentParser(description="Error analysis over saved SlopGate predictions")
    ap.add_argument("--results", default=os.path.join("results", "reproduction"))
    ap.add_argument("--data-dir", default="corpus")
    ap.add_argument("--out", default=None, help="default: <results>/error_analysis")
    ap.add_argument("--systems", nargs="+", default=None)
    ap.add_argument("--sample", type=int, default=0, help="detail N error cases per system (false dismissals first)")
    a = ap.parse_args(argv)
    if a.sample < 0:
        ap.error("--sample must be non-negative")
    out = a.out or os.path.join(a.results, "error_analysis")
    res = analyse(a.results, a.data_dir, a.systems, a.sample)
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "error_analysis.json"), "w", encoding="utf-8") as f:
        json.dump(_jsonable(res), f, indent=2, default=str)
        f.write("\n")
    with open(os.path.join(out, "error_analysis.md"), "w", encoding="utf-8") as f:
        f.write(to_markdown(res))
    n_fd = sum(len(so["false_dismissals"]) for d in res["datasets"].values() for so in d["systems"].values())
    print("Wrote %s (datasets: %d, false dismissals: %d, warnings: %d)"
          % (os.path.join(out, "error_analysis.md"), len(res["datasets"]), n_fd, len(res["warnings"])))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
