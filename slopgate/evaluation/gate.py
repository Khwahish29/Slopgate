"""Safety gate: fail the build if a system closes a real report.

    python -m slopgate.evaluation.gate --results results/gate --systems b1_skeptic

Reads harness predictions (<results>/<dataset>/<system>_predictions.jsonl, every dataset folder found) and
checks, per system, pooled over the datasets:

  false dismissals   real reports predicted HALLUCINATED (the 500x error)   must be <= --max-false-dismissals
  fake recall        fabricated reports still predicted HALLUCINATED        must be >= --min-recall
  completeness       every row status "ok"; a missing file, error or skip fails the gate

The recall floor matters: without it a system that never closes anything would pass. Exit 0 = pass,
1 = a check failed, 2 = no predictions to check. With GITHUB_STEP_SUMMARY set, the result table is also
written there for the CI run page.
"""
import argparse
import json
import os
import sys

H = "HALLUCINATED"


def load(results, system, datasets=None):
    """{dataset: rows} for one system. Datasets default to every sub-folder that has its predictions."""
    out = {}
    names = datasets or sorted(d for d in os.listdir(results) if os.path.isdir(os.path.join(results, d)))
    for d in names:
        p = os.path.join(results, d, "%s_predictions.jsonl" % system)
        if os.path.exists(p):
            with open(p, encoding="utf-8") as f:
                out[d] = [json.loads(line) for line in f if line.strip()]
        elif datasets:
            out[d] = None                                   # asked for, but missing: a failure, not a skip
    return out


def check(by_dataset, max_fd=0, min_recall=0.9):
    """-> {"passed", "false_dismissals": [ids], "recall", "problems": [str], "per_dataset": {...}}"""
    problems, fds, per = [], [], {}
    caught = fakes = 0
    for d, rows in sorted(by_dataset.items()):
        if rows is None:
            problems.append("%s: no predictions file" % d)
            continue
        bad = [r for r in rows if r.get("status") != "ok"]
        if bad:
            problems.append("%s: %d row(s) not ok (%s)" % (d, len(bad), ", ".join(sorted({str(r.get('status')) for r in bad}))))
        ok = [r for r in rows if r.get("status") == "ok"]
        fd = [r["id"] for r in ok if r["verdict"] == H and r["expected_verdict"] != H]
        fk = [r for r in ok if r["expected_verdict"] == H]
        c = sum(r["verdict"] == H for r in fk)
        fds += ["%s/%s" % (d, i) for i in fd]
        caught += c
        fakes += len(fk)
        per[d] = {"reports": len(rows), "false_dismissals": len(fd), "fakes": len(fk), "caught": c}
    recall = caught / fakes if fakes else None
    if len(fds) > max_fd:
        problems.append("%d real report(s) closed as HALLUCINATED (allowed %d): %s" % (len(fds), max_fd, ", ".join(fds)))
    if recall is not None and recall < min_recall:
        problems.append("fake recall %.1f%% is below %.0f%% (%d of %d caught)" % (100 * recall, 100 * min_recall, caught, fakes))
    if not per:
        problems.append("no datasets checked")
    return {"passed": not problems, "false_dismissals": fds, "recall": recall, "problems": problems, "per_dataset": per}


def table(system, res):
    lines = ["### Safety gate: %s %s" % (system, "PASSED" if res["passed"] else "FAILED"), "",
             "| dataset | reports | real reports closed | fakes caught |", "|---|---|---|---|"]
    for d, p in sorted(res["per_dataset"].items()):
        lines.append("| %s | %d | %d | %d/%d |" % (d, p["reports"], p["false_dismissals"], p["caught"], p["fakes"]))
    for msg in res["problems"]:
        lines.append("\n- %s" % msg)
    return "\n".join(lines) + "\n"


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--results", required=True, help="harness output root: <results>/<dataset>/")
    ap.add_argument("--systems", nargs="+", default=["b1_skeptic"])
    ap.add_argument("--datasets", nargs="*", default=None, help="default: every dataset folder found")
    ap.add_argument("--max-false-dismissals", type=int, default=0)
    ap.add_argument("--min-recall", type=float, default=0.9)
    a = ap.parse_args(argv)
    if not os.path.isdir(a.results):
        print("no results directory: %s" % a.results)
        return 2
    failed, checked = False, 0
    for s in a.systems:
        data = load(a.results, s, a.datasets)
        if not data:
            print("%s: no predictions under %s" % (s, a.results))
            failed = True
            continue
        checked += 1
        res = check(data, a.max_false_dismissals, a.min_recall)
        text = table(s, res)
        print(text)
        summary = os.environ.get("GITHUB_STEP_SUMMARY")
        if summary:
            with open(summary, "a", encoding="utf-8") as f:
                f.write(text + "\n")
        failed |= not res["passed"]
    if not checked:
        return 2
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
