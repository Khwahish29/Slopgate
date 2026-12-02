"""Confidence calibration and the HALLUCINATED operating threshold.

    python -m slopgate.evaluation.calibrate --fit results/d1/b1_predictions.jsonl \
        --eval results/d3/b1_predictions.jsonl results/d4/b1_predictions.jsonl --cv repo

Input: harness prediction files (rows with verdict, expected_verdict, confidence, status).

1. Reliability. Is a stated confidence of 0.9 right 90% of the time? Equal-width bins, expected
   calibration error (ECE) and Brier score, overall and for HALLUCINATED verdicts alone (the
   verdict that closes a report, so the one whose confidence matters).
2. Isotonic map. Pool-adjacent-violators fit of P(correct | confidence) for HALLUCINATED verdicts:
   a monotone table from the system's raw confidence to observed precision.
3. Threshold. The cost model is asymmetric (scoring.py: a false dismissal costs 500, a missed
   hallucination 1). Choose tau so that a HALLUCINATED verdict with confidence < tau is downgraded to
   UNVERIFIED, minimising total cost on the fit set. --cv repo (or tier) refits tau with each group
   held out and scores it on that group, which is the honest estimate on data this small.

The threshold is a recommendation with its evidence; this module does not change any system.
apply_threshold() is exported for whoever wires it in.
"""
import argparse
import collections
import json
import os

from .scoring import FALSE_DISMISSAL_COST, MISSED_HALLUCINATION_COST

H = "HALLUCINATED"


def load_rows(paths):
    rows = []
    for p in paths:
        with open(p, encoding="utf-8") as f:
            rows += [json.loads(line) for line in f if line.strip()]
    return rows


def usable(rows):
    return [r for r in rows if r.get("status") == "ok" and isinstance(r.get("confidence"), (int, float))
            and not isinstance(r.get("confidence"), bool)]


def correct(r):
    return r["verdict"] == r["expected_verdict"]


def reliability(rows, bins=10):
    """-> {bins: [...], ece, brier, n}. Confidence is read as P(this verdict is correct)."""
    rows = usable(rows)
    if not rows:
        return {"bins": [], "ece": None, "brier": None, "n": 0}
    acc = collections.defaultdict(list)
    for r in rows:
        b = min(int(r["confidence"] * bins), bins - 1)
        acc[b].append(r)
    out, ece = [], 0.0
    for b in sorted(acc):
        rs = acc[b]
        conf = sum(r["confidence"] for r in rs) / len(rs)
        a = sum(correct(r) for r in rs) / len(rs)
        ece += len(rs) / len(rows) * abs(conf - a)
        out.append({"range": [b / bins, (b + 1) / bins], "n": len(rs), "mean_confidence": round(conf, 4),
                    "accuracy": round(a, 4)})
    brier = sum((r["confidence"] - correct(r)) ** 2 for r in rows) / len(rows)
    return {"bins": out, "ece": round(ece, 4), "brier": round(brier, 4), "n": len(rows)}


def isotonic(points):
    """Pool-adjacent-violators on [(x, y)], y in {0,1}. -> [(x_lo, x_hi, value, n)] non-decreasing.
    Equal x values form one block first: tied confidences must get one calibrated value."""
    tied = collections.OrderedDict()
    for x, y in sorted(points):
        s = tied.setdefault(x, [0.0, 0])
        s[0] += y
        s[1] += 1
    blocks = []
    for x, (ysum, n) in tied.items():
        blocks.append([x, x, ysum / n, n])
        while len(blocks) > 1 and blocks[-2][2] > blocks[-1][2]:
            lo, hi, v, n = blocks.pop()
            p = blocks[-1]
            p[2] = (p[2] * p[3] + v * n) / (p[3] + n)
            p[1], p[3] = hi, p[3] + n
    return [(lo, hi, round(v, 4), n) for lo, hi, v, n in blocks]


def apply_threshold(rows, tau):
    """Copy of rows with HALLUCINATED below tau downgraded to UNVERIFIED (rows without a
    confidence are left alone)."""
    out = []
    for r in rows:
        r = dict(r)
        c = r.get("confidence")
        if r.get("status") == "ok" and r.get("verdict") == H and isinstance(c, (int, float)) and c < tau:
            r["verdict"] = "UNVERIFIED"
            r["calibrated"] = True
        out.append(r)
    return out


def cost(rows):
    rows = [r for r in rows if r.get("status") == "ok"]
    fd = sum(r["verdict"] == H and r["expected_verdict"] != H for r in rows)
    mh = sum(r["verdict"] != H and r["expected_verdict"] == H for r in rows)
    caught = sum(r["verdict"] == H and r["expected_verdict"] == H for r in rows)
    pos = sum(r["expected_verdict"] == H for r in rows)
    return {"cost": FALSE_DISMISSAL_COST * fd + MISSED_HALLUCINATION_COST * mh, "false_dismissals": fd,
            "missed_hallucinations": mh, "hallucination_recall": round(caught / pos, 4) if pos else None,
            "auto_closed": caught + fd, "n": len(rows)}


def fit_threshold(rows):
    """tau minimising cost. Candidates: every HALLUCINATED confidence, plus 0 (keep all) and a value
    above 1 (close nothing). Ties go to the smaller tau: same cost, more reports closed automatically."""
    conf = sorted({r["confidence"] for r in usable(rows) if r["verdict"] == H})
    cands = [0.0] + conf + [1.01]
    best = None
    for t in cands:
        c = cost(apply_threshold(rows, t))["cost"]
        if best is None or c < best[1]:
            best = (t, c)
    return best[0]


def cross_validate(rows, field):
    """Leave-one-group-out: tau fitted without the group, scored on the group. -> summary."""
    groups = collections.defaultdict(list)
    for r in rows:
        groups[str(r.get(field))].append(r)
    if len(groups) < 2:
        return None
    held, per = [], {}
    for g, rs in sorted(groups.items()):
        train = [r for k, v in groups.items() if k != g for r in v]
        tau = fit_threshold(train)
        scored = apply_threshold(rs, tau)
        held += scored
        per[g] = {"tau": tau, **cost(scored)}
    return {"by_group": per, "pooled": cost(held), "uncalibrated": cost(rows)}


def calibrate(fit_rows, eval_sets=None, cv=None, bins=10):
    hall = [r for r in usable(fit_rows) if r["verdict"] == H]
    tau = fit_threshold(fit_rows)
    out = {"n_fit": len(usable(fit_rows)),
           "reliability_all": reliability(fit_rows, bins),
           "reliability_hallucinated": reliability(hall, bins),
           "isotonic_hallucinated": [{"from": a, "to": b, "precision": v, "n": n}
                                     for a, b, v, n in isotonic([(r["confidence"], correct(r)) for r in hall])],
           "threshold": tau,
           "fit": {"before": cost(fit_rows), "after": cost(apply_threshold(fit_rows, tau))},
           "costs": {"false_dismissal": FALSE_DISMISSAL_COST, "missed_hallucination": MISSED_HALLUCINATION_COST}}
    if cv:
        out["cross_validation"] = {"by": cv, **(cross_validate(fit_rows, cv) or {"note": "fewer than 2 groups"})}
    out["auto_close_curve"] = auto_close_curve(fit_rows)
    out["safest_useful"] = safest_useful(out["auto_close_curve"])
    out["eval"] = {}
    for name, rows in (eval_sets or {}).items():
        out["eval"][name] = {"before": cost(rows), "after": cost(apply_threshold(rows, tau)),
                             "reliability_hallucinated": reliability([r for r in usable(rows) if r["verdict"] == H], bins)}
    return out


# --------------------------------------------------------------------------- auto-close curve

def auto_close_curve(rows):
    """One point per possible threshold: auto-close a report only if it is HALLUCINATED with
    confidence >= tau. For each tau, how many fake reports are still closed automatically, and how
    many real reports are closed by mistake. tau = 0 is the system as it is; the last point closes
    nothing. This is the trade-off a maintainer actually picks from."""
    rows = [r for r in rows if r.get("status") == "ok"]
    fakes = sum(r["expected_verdict"] == H for r in rows)
    real = len(rows) - fakes
    conf = sorted({r["confidence"] for r in usable(rows) if r["verdict"] == H})
    pts = []
    for t in [0.0] + conf + [1.01]:
        c = cost(apply_threshold(rows, t))
        caught = c["auto_closed"] - c["false_dismissals"]
        pts.append({"threshold": t, "fakes_closed": caught, "fakes": fakes,
                    "fake_rate": round(caught / fakes, 4) if fakes else None,
                    "real_closed": c["false_dismissals"], "real": real,
                    "real_rate": round(c["false_dismissals"] / real, 4) if real else None,
                    "cost": c["cost"]})
    return pts


def safest_useful(curve):
    """The lowest threshold at which no real report is closed: the most automation you can have for
    free. None if every threshold that closes anything also closes a real report."""
    safe = [p for p in curve if p["real_closed"] == 0 and p["fakes_closed"] > 0]
    return min(safe, key=lambda p: p["threshold"]) if safe else None


# Validated categorical slots 1 and 2 (light / dark), see the team's figure palette.
CURVE_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {W} {H}" width="{W}" height="{H}" role="img"
 aria-labelledby="t d" font-family="system-ui, -apple-system, Segoe UI, sans-serif">
<title id="t">{title}</title><desc id="d">{desc}</desc>
<style>
 svg {{ --surface:#fcfcfb; --ink:#0b0b0b; --ink2:#52514e; --grid:#e6e5e1; --s1:#2a78d6; --s2:#eb6834; }}
 @media (prefers-color-scheme: dark) {{ svg {{ --surface:#1a1a19; --ink:#f0efec; --ink2:#c3c2b7; --grid:#33332f; --s1:#3987e5; --s2:#d95926; }} }}
 .bg {{ fill:var(--surface); }} .t1 {{ fill:var(--ink); font-size:15px; font-weight:600; }}
 .t2 {{ fill:var(--ink2); font-size:12px; }} .ax {{ fill:var(--ink2); font-size:11px; }}
 .lab {{ fill:var(--ink); font-size:12px; }} .grid {{ stroke:var(--grid); stroke-width:1; }}
 .l1 {{ stroke:var(--s1); }} .l2 {{ stroke:var(--s2); }} .ln {{ fill:none; stroke-width:2; stroke-linejoin:round; stroke-linecap:round; }}
 .m1 {{ fill:var(--s1); }} .m2 {{ fill:var(--s2); }} .mk {{ stroke:var(--surface); stroke-width:2; }}
 .mk:hover {{ r:6; }} .safe {{ stroke:var(--ink2); stroke-width:1; }}
</style>
<rect class="bg" width="{W}" height="{H}"/>
<text class="t1" x="{L}" y="24">{title}</text>
<text class="t2" x="{L}" y="42">{subtitle}</text>
<g transform="translate({L},{LEG})">
 <line class="ln l1" x1="0" y1="0" x2="18" y2="0"/><text class="lab" x="24" y="4">Fake reports auto-closed</text>
 <line class="ln l2" x1="190" y1="0" x2="208" y2="0"/><text class="lab" x="214" y="4">Real reports wrongly closed</text>
</g>
{body}
</svg>
"""


def curve_svg(curve, title="Auto-close trade-off", W=680, H=380):
    """Step chart of the two rates against the confidence threshold. Plain SVG: light and dark from
    prefers-color-scheme, a native tooltip on every point, a legend (the lines converge at 0%, so no
    end labels), and the numbers in <desc> as the text equivalent."""
    L, R, T, B = 56, 28, 92, 46        # no end labels: both lines end at 0%, the legend names them
    pw, ph = W - L - R, H - T - B

    # One evenly spaced slot per threshold option: the confidences cluster near 1, so a 0-1 scale would
    # leave most of the width empty. "any" is the system as it is, "never" closes nothing.
    slots = {p["threshold"]: i for i, p in enumerate(curve)}
    step = pw / max(1, len(curve) - 1)

    def x(t):
        return L + slots[t] * step

    def tick(t):
        return "any" if t == 0 else ("never" if t > 1 else "%.2f" % t)

    def y(v):
        return T + ph - (v or 0) * ph

    out = []
    for v in (0, 0.25, 0.5, 0.75, 1.0):                       # recessive hairline grid, % axis
        out.append('<line class="grid" x1="%d" x2="%d" y1="%.1f" y2="%.1f"/>' % (L, L + pw, y(v), y(v)))
        out.append('<text class="ax" x="%d" y="%.1f" text-anchor="end">%d%%</text>' % (L - 8, y(v) + 4, v * 100))
    for p in curve:
        out.append('<text class="ax" x="%.1f" y="%d" text-anchor="middle">%s</text>' % (x(p["threshold"]), T + ph + 18, tick(p["threshold"])))
    out.append('<text class="ax" x="%.1f" y="%d" text-anchor="middle">auto-close only if confidence &#8805; this</text>'
               % (L + pw / 2, H - 8))
    best = safest_useful(curve)
    if best:
        bx = x(best["threshold"])
        out.append('<line class="safe" x1="%.1f" x2="%.1f" y1="%d" y2="%d"/>' % (bx, bx, T, T + ph))
        anchor = "end" if bx > L + pw / 2 else "start"
        out.append('<text class="t2" x="%.1f" y="%d" text-anchor="%s">no real report closed &#8594;</text>'
                   % (bx + (-6 if anchor == "end" else 6), T + ph - 8, anchor))
    for key, cls, label in (("fake_rate", "1", "fakes"), ("real_rate", "2", "real")):
        d, prev = [], None
        for p in curve:                                        # step-after: the rate holds until the next threshold
            px, py = x(p["threshold"]), y(p[key])
            d.append(("M%.1f %.1f" % (px, py)) if prev is None else ("H%.1f V%.1f" % (px, py)))
            prev = p
        d.append("H%.1f" % (L + pw))
        out.append('<path class="ln l%s" d="%s"/>' % (cls, " ".join(d)))
        for p in curve:
            n = p["fakes_closed"] if key == "fake_rate" else p["real_closed"]
            tot = p["fakes"] if key == "fake_rate" else p["real"]
            out.append('<circle class="mk m%s" cx="%.1f" cy="%.1f" r="4"><title>confidence &#8805; %s: %d of %d %s reports closed (%.0f%%)</title></circle>'
                       % (cls, x(p["threshold"]), y(p[key]), tick(p["threshold"]),
                          n, tot, label, 100 * (p[key] or 0)))
    if best and best["threshold"] == 0:
        sub = ("As it is, the system closes %d of %d fake reports automatically and no real report."
               % (best["fakes_closed"], best["fakes"]))
    elif best:
        sub = ("At confidence %.2f and above, %d of %d fake reports are still closed automatically and no real report is."
               % (best["threshold"], best["fakes_closed"], best["fakes"]))
    else:
        sub = "No threshold closes fake reports without also closing a real one."
    desc = "; ".join("threshold %s: fakes %.0f%%, real %.0f%%" % (tick(p["threshold"]), 100 * (p["fake_rate"] or 0),
                                                                 100 * (p["real_rate"] or 0)) for p in curve)
    from xml.sax.saxutils import escape                       # a title with "&" or "<" must not break the file
    return CURVE_SVG.format(W=W, H=H, L=L, LEG=66, title=escape(title), subtitle=escape(sub), desc=escape(desc),
                            body="\n".join(out))


def print_curve(curve, out=None):
    import sys
    out = out or sys.stdout
    out.write("  threshold  fakes closed      real closed\n")
    for p in curve:
        t = "none" if p["threshold"] > 1 else "%.2f" % p["threshold"]
        out.write("  %-9s  %3d/%-3d (%5.1f%%)  %3d/%-3d (%5.1f%%)\n"
                  % (t, p["fakes_closed"], p["fakes"], 100 * (p["fake_rate"] or 0),
                     p["real_closed"], p["real"], 100 * (p["real_rate"] or 0)))


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--fit", nargs="+", required=True, help="prediction files to fit on")
    ap.add_argument("--eval", nargs="*", default=[], help="prediction files to score the fitted threshold on")
    ap.add_argument("--cv", choices=["repo", "tier"], default=None)
    ap.add_argument("--bins", type=int, default=10)
    ap.add_argument("--out", default=None)
    ap.add_argument("--curve", default=None, help="write the auto-close trade-off chart (SVG) here")
    ap.add_argument("--title", default="Auto-close trade-off", help="chart title")
    a = ap.parse_args(argv)
    res = calibrate(load_rows(a.fit), {p: load_rows([p]) for p in a.eval}, a.cv, a.bins)
    res["fit_files"] = a.fit
    f = res["fit"]
    print("fit on %d rows: ECE %s (all), %s (HALLUCINATED); threshold tau = %s"
          % (res["n_fit"], res["reliability_all"]["ece"], res["reliability_hallucinated"]["ece"], res["threshold"]))
    print("  cost %d -> %d, false dismissals %d -> %d, recall %s -> %s"
          % (f["before"]["cost"], f["after"]["cost"], f["before"]["false_dismissals"], f["after"]["false_dismissals"],
             f["before"]["hallucination_recall"], f["after"]["hallucination_recall"]))
    cvr = res.get("cross_validation")
    if cvr and "pooled" in cvr:
        print("  leave-one-%s-out: cost %d -> %d (held-out)" % (cvr["by"], cvr["uncalibrated"]["cost"], cvr["pooled"]["cost"]))
    for name, e in res["eval"].items():
        print("  eval %s: cost %d -> %d, false dismissals %d -> %d"
              % (name, e["before"]["cost"], e["after"]["cost"], e["before"]["false_dismissals"],
                 e["after"]["false_dismissals"]))
    print("auto-close curve (fit set):")
    print_curve(res["auto_close_curve"])
    best = res["safest_useful"]
    print("  safest useful threshold: %s" % ("none" if not best else "%.2f -> %d/%d fakes closed, 0 real"
                                              % (best["threshold"], best["fakes_closed"], best["fakes"])))
    if a.curve:
        os.makedirs(os.path.dirname(os.path.abspath(a.curve)), exist_ok=True)
        with open(a.curve, "w", encoding="utf-8") as fh:
            fh.write(curve_svg(res["auto_close_curve"], a.title))
        print("wrote %s" % a.curve)
    if a.out:
        os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
        with open(a.out, "w", encoding="utf-8") as fh:
            json.dump(res, fh, indent=2)
        print("wrote %s" % a.out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
