"""Tests for slopgate.evaluation.error_analysis on a tiny predictions layout built in a temp dir."""
import io
import json
import os
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout

from slopgate.evaluation import error_analysis as ea

ITEMS = [
    {"id": "r1", "gold": "HALLUCINATED", "tier": "T1", "subtype": "invented"},
    {"id": "r2", "gold": "NOT_HALLUCINATED", "tier": "T4", "subtype": "real"},
    {"id": "r3", "gold": "NOT_HALLUCINATED", "tier": "T3", "subtype": "real"},
    {"id": "r4", "gold": "HALLUCINATED", "tier": "T5", "subtype": "wrong_file"},
]
EXPECTED = {"r1": "HALLUCINATED", "r2": "UNVERIFIED", "r3": "UNVERIFIED", "r4": "HALLUCINATED"}


def row(rid, system, verdict, status="ok", **kw):
    r = {"id": rid, "system": system, "tier": None, "repo": "x", "gold": "?", "expected_verdict": EXPECTED[rid],
         "verdict": verdict, "status": status, "ledger": None, "trace": None, "rationale": None}
    r.update(kw)
    return r


AGENT_TRACE = [{"step": "extract"},
               {"step": "final", "stop_reason": "load_bearing_contradiction", "claim_states": {"C1": "contradicted"},
                "proposed_verdict": "HALLUCINATED", "finalize_events": ["citation_verifier hook used"]}]
AGENT_LEDGER = [{"id": "E1", "tool": "find_symbol", "args": {"name": "f"}, "status": "ABSENT", "by": "agent"},
                {"id": "E2", "tool": "check_path", "args": {"path": "a/b.c"}, "status": "EXISTS", "by": "agent"}]


class ErrorAnalysis(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.res = os.path.join(self.tmp.name, "results")
        self.data = os.path.join(self.tmp.name, "corpus")
        os.makedirs(os.path.join(self.data, "dx"))
        with open(os.path.join(self.data, "dx", "dx.jsonl"), "w") as f:
            f.write("".join(json.dumps(i) + "\n" for i in ITEMS))
        trace_file = os.path.join(self.tmp.name, "r3.json")
        with open(trace_file, "w") as f:
            json.dump({"steps": [{"step": "final", "stop_reason": "llm_stop", "claim_states": {},
                                  "finalize_events": ["from file"]}]}, f)
        self.write("dx", "b1", [row("r1", "b1", "HALLUCINATED"), row("r2", "b1", "HALLUCINATED"),
                                row("r3", "b1", "UNVERIFIED"), row("r4", "b1", "UNVERIFIED")])
        self.write("dx", "agent", [
            row("r1", "agent", "HALLUCINATED"),
            row("r2", "agent", "UNVERIFIED"),
            row("r3", "agent", "HALLUCINATED", trace_file=trace_file,                  # false dismissal, trace on disk
                rationale=[{"text": "gone [E1].", "cites": ["E1"]}], ledger=AGENT_LEDGER),
            row("r4", "agent", "UNVERIFIED", trace=AGENT_TRACE, ledger=AGENT_LEDGER,
                rationale=[{"text": "path exists [E2].", "cites": ["E2", "E9"]}]),
            ])
        self.write("dx", "b0", [row("r1", "b0", None, status="error"), row("r2", "b0", None, status="skipped")])

    def write(self, ds, system, rows):
        d = os.path.join(self.res, ds)
        os.makedirs(d, exist_ok=True)
        with open(os.path.join(d, system + "_predictions.jsonl"), "w") as f:
            f.write("".join(json.dumps(r) + "\n" for r in rows))

    def run_cli(self, *extra):
        out = os.path.join(self.tmp.name, "ea")
        with redirect_stdout(io.StringIO()), redirect_stderr(io.StringIO()) as err:
            code = ea.main(["--results", self.res, "--data-dir", self.data, "--out", out, *extra])
        self.assertEqual(code, 0)
        with open(os.path.join(out, "error_analysis.json")) as f:
            js = json.load(f)
        with open(os.path.join(out, "error_analysis.md")) as f:
            md = f.read()
        return js, md, err.getvalue()

    def test_confusion_and_false_dismissals(self):
        js, md, _ = self.run_cli()
        b1 = js["datasets"]["dx"]["systems"]["b1"]
        self.assertEqual(b1["confusion"]["UNVERIFIED"]["HALLUCINATED"], 1)
        self.assertEqual(b1["confusion"]["HALLUCINATED"]["UNVERIFIED"], 1)
        self.assertEqual(b1["confusion"]["HALLUCINATED"]["HALLUCINATED"], 1)
        self.assertEqual([c["id"] for c in b1["false_dismissals"]], ["r2"])
        self.assertEqual(b1["false_dismissals"][0]["tier"], "T4")                 # tier from the dataset file
        self.assertEqual(b1["errors_by_pair"], {"HALLUCINATED->UNVERIFIED": 1})
        self.assertIn("T5 | HALLUCINATED->UNVERIFIED", b1["errors_by_group"]["tier"])
        agent = js["datasets"]["dx"]["systems"]["agent"]
        self.assertEqual(agent["false_dismissals"][0]["trace_file"].endswith("r3.json"), True)
        # false dismissals come first and prominently in the markdown
        self.assertLess(md.index("FALSE DISMISSALS"), md.index("## Dataset dx"))
        self.assertIn("**2 false dismissal(s).**", md)

    def test_disagreements(self):
        js, _, _ = self.run_cli()
        d = js["datasets"]["dx"]["disagreements"]["agent vs b1"]
        self.assertEqual(d["agent_right_baseline_wrong"], ["r2"])
        self.assertEqual(d["baseline_right_agent_wrong"], ["r3"])
        self.assertEqual(d["compared"], 4)
        self.assertEqual(js["datasets"]["dx"]["disagreements"]["agent vs b0"]["compared"], 0)

    def test_sample_reads_inline_trace_then_trace_file(self):
        js, md, _ = self.run_cli("--sample", "5", "--systems", "agent")
        sample = js["datasets"]["dx"]["systems"]["agent"]["sample"]
        self.assertEqual([c["id"] for c in sample], ["r3", "r4"])                 # false dismissal first
        r3, r4 = sample
        self.assertEqual((r3["trace_source"], r3["stop_reason"], r3["finalize_events"]), ("trace_file", "llm_stop", ["from file"]))
        self.assertEqual(r3["cited_ledger_rows"][0]["status"], "ABSENT")
        self.assertEqual((r4["trace_source"], r4["stop_reason"]), ("inline", "load_bearing_contradiction"))
        self.assertEqual(r4["claim_states"], {"C1": "contradicted"})
        self.assertEqual(r4["cited_ledger_rows"], [{"id": "E2", "tool": "check_path", "args": {"path": "a/b.c"},
                                                    "status": "EXISTS", "by": "agent"}, {"id": "E9", "missing": True}])
        self.assertEqual(list(js["datasets"]["dx"]["systems"]), ["agent"])          # --systems filter
        self.assertIn("#### Sample: r3", md)

    def test_non_ok_rows_and_missing_inputs_warn_not_crash(self):
        js, md, err = self.run_cli("--systems", "b0", "b1", "agent_no_skeptic", "--sample", "3")
        b0 = js["datasets"]["dx"]["systems"]["b0"]
        self.assertEqual((b0["scored"], b0["accuracy"]), (0, None))
        self.assertTrue(any("not status ok" in w for w in js["warnings"]))
        self.assertTrue(any("agent_no_skeptic" in w for w in js["warnings"]))
        self.assertIn("WARNING", err)
        self.assertIn("## Warnings", md)

    def test_missing_trace_file_and_dataset_file(self):
        self.write("dy", "agent", [row("r1", "agent", "UNVERIFIED", trace_file="/nonexistent/x.json")])
        with open(os.path.join(self.res, "dy", "agent_predictions.jsonl"), "a") as f:
            f.write("{not json\n")
        js, _, _ = self.run_cli("--sample", "2")
        dy = js["datasets"]["dy"]["systems"]["agent"]
        self.assertEqual(dy["confusion"]["HALLUCINATED"]["UNVERIFIED"], 1)          # falls back to row expected_verdict
        self.assertIsNone(dy["sample"][0]["trace_source"])
        w = " ".join(js["warnings"])
        self.assertIn("no gold file", w)
        self.assertIn("unreadable", w)
        self.assertIn("not valid JSON", w)

    def test_empty_results_dir(self):
        with redirect_stderr(io.StringIO()):
            res = ea.analyse(os.path.join(self.tmp.name, "nothing"), self.data)
        self.assertEqual(res["datasets"], {})
        self.assertTrue(res["warnings"])

    def test_gold_uses_scoring_expected_label(self):
        an = ea.Analysis()
        self.assertEqual(ea.gold_of({"expected_verdict": None}, {"gold": "NOT_HALLUCINATED"}, an, "x"), "UNVERIFIED")
        self.assertEqual(ea.gold_of({}, {"gold": "X", "expected_verdict": "REPRODUCIBLE"}, an, "x"), "REPRODUCIBLE")


if __name__ == "__main__":
    unittest.main()
