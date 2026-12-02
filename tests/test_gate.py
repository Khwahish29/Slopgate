"""Safety gate: closing a real report fails; closing nothing at all also fails."""
import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from unittest import mock

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from slopgate.evaluation import gate                                     # noqa: E402

H, U = "HALLUCINATED", "UNVERIFIED"


def row(i, verdict, expected, status="ok"):
    return {"id": i, "verdict": verdict, "expected_verdict": expected, "status": status}


def results(rows_by_dataset, system="b1_skeptic"):
    d = tempfile.mkdtemp()
    for ds, rows in rows_by_dataset.items():
        os.makedirs(os.path.join(d, ds))
        with open(os.path.join(d, ds, "%s_predictions.jsonl" % system), "w") as f:
            for r in rows:
                f.write(json.dumps(r) + "\n")
    return d


GOOD = {"d1": [row("f1", H, H), row("f2", H, H), row("r1", U, U)], "d3": [row("r2", U, U)]}


def run(argv):
    buf = io.StringIO()
    with redirect_stdout(buf), mock.patch.dict(os.environ, {}, clear=False):
        os.environ.pop("GITHUB_STEP_SUMMARY", None)
        code = gate.main(argv)
    return code, buf.getvalue()


class Gate(unittest.TestCase):
    def test_pass(self):
        code, out = run(["--results", results(GOOD)])
        self.assertEqual(code, 0)
        self.assertIn("PASSED", out)

    def test_one_real_report_closed_fails(self):
        bad = dict(GOOD, d3=[row("r2", H, U)])
        code, out = run(["--results", results(bad)])
        self.assertEqual(code, 1)
        self.assertIn("d3/r2", out)

    def test_allowance(self):
        bad = dict(GOOD, d3=[row("r2", H, U)])
        self.assertEqual(run(["--results", results(bad), "--max-false-dismissals", "1"])[0], 0)

    def test_closing_nothing_fails_on_recall(self):
        timid = {"d1": [row("f1", U, H), row("f2", U, H), row("r1", U, U)]}
        code, out = run(["--results", results(timid)])
        self.assertEqual(code, 1)
        self.assertIn("fake recall 0.0%", out)

    def test_errors_and_missing_files_fail(self):
        errored = dict(GOOD, d1=GOOD["d1"] + [row("x", None, U, status="error")])
        self.assertEqual(run(["--results", results(errored)])[0], 1)
        code, out = run(["--results", results(GOOD), "--datasets", "d1", "d4"])
        self.assertEqual(code, 1)
        self.assertIn("d4: no predictions file", out)

    def test_nothing_to_check(self):
        self.assertEqual(run(["--results", tempfile.mkdtemp()])[0], 2)
        self.assertEqual(run(["--results", "/no/such/dir"])[0], 2)

    def test_step_summary(self):
        summary = os.path.join(tempfile.mkdtemp(), "summary.md")
        with mock.patch.dict(os.environ, {"GITHUB_STEP_SUMMARY": summary}), redirect_stdout(io.StringIO()):
            gate.main(["--results", results(GOOD)])
        self.assertIn("| d1 | 3 | 0 | 2/2 |", open(summary).read())


if __name__ == "__main__":
    unittest.main()
