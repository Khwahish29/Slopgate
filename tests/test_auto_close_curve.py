"""The auto-close trade-off curve in calibrate.py: numbers, the safe point, and the SVG chart."""
import io
import json
import os
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))

from slopgate.evaluation import calibrate as cal                         # noqa: E402

H, U = "HALLUCINATED", "UNVERIFIED"


def row(i, verdict, expected, conf):
    return {"id": i, "verdict": verdict, "expected_verdict": expected, "confidence": conf, "status": "ok"}


def rows():
    # 4 fakes closed (two at 0.95, two at 0.88), one real report wrongly closed at 0.88, 3 real left open
    return [row("f1", H, H, 0.95), row("f2", H, H, 0.95), row("f3", H, H, 0.88), row("f4", H, H, 0.88),
            row("r1", H, U, 0.88), row("r2", U, U, 0.5), row("r3", U, U, 0.5), row("r4", U, U, 0.3)]


class Curve(unittest.TestCase):
    def test_points(self):
        c = cal.auto_close_curve(rows())
        self.assertEqual([p["threshold"] for p in c], [0.0, 0.88, 0.95, 1.01])
        self.assertEqual([p["fakes_closed"] for p in c], [4, 4, 2, 0])
        self.assertEqual([p["real_closed"] for p in c], [1, 1, 0, 0])
        self.assertEqual((c[0]["fakes"], c[0]["real"]), (4, 4))
        self.assertEqual(c[2]["fake_rate"], 0.5)

    def test_safest_useful(self):
        best = cal.safest_useful(cal.auto_close_curve(rows()))
        self.assertEqual((best["threshold"], best["fakes_closed"], best["real_closed"]), (0.95, 2, 0))

    def test_already_safe_system(self):
        rs = [r for r in rows() if r["id"] != "r1"]
        best = cal.safest_useful(cal.auto_close_curve(rs))
        self.assertEqual(best["threshold"], 0.0)                        # no threshold needed at all
        self.assertIn("As it is", cal.curve_svg(cal.auto_close_curve(rs)))

    def test_no_safe_threshold(self):
        rs = [row("f", H, H, 0.9), row("r", H, U, 0.99)]                 # the most confident verdict is the wrong one
        self.assertIsNone(cal.safest_useful(cal.auto_close_curve(rs)))
        self.assertIn("No threshold", cal.curve_svg(cal.auto_close_curve(rs)))

    def test_errored_rows_ignored(self):
        rs = rows() + [dict(row("e", H, U, 0.99), status="error")]
        self.assertEqual(cal.auto_close_curve(rs)[0]["real"], 4)


class Chart(unittest.TestCase):
    def test_valid_svg_with_tooltips_and_dark_mode(self):
        svg = cal.curve_svg(cal.auto_close_curve(rows()), "T & <b>")
        root = ET.fromstring(svg)                                       # well-formed, title escaped
        self.assertEqual(root.find("{http://www.w3.org/2000/svg}title").text, "T & <b>")
        ns = "{http://www.w3.org/2000/svg}"
        circles = root.findall(".//%scircle" % ns)
        self.assertEqual(len(circles), 8)                               # 4 thresholds x 2 series
        self.assertTrue(all(c.find("%stitle" % ns) is not None for c in circles))
        self.assertIn("prefers-color-scheme: dark", svg)
        self.assertIn("2 of 4 fake reports are still closed automatically", svg)
        self.assertIn("no real report closed", svg)
        self.assertIn(">any<", svg)
        self.assertIn(">never<", svg)

    def test_cli_writes_chart_and_table(self):
        d = tempfile.mkdtemp()
        p = os.path.join(d, "p.jsonl")
        with open(p, "w") as f:
            for r in rows():
                f.write(json.dumps(r) + "\n")
        svg, out = os.path.join(d, "fig", "c.svg"), os.path.join(d, "c.json")
        buf = io.StringIO()
        old, sys.stdout = sys.stdout, buf
        try:
            cal.main(["--fit", p, "--curve", svg, "--out", out])
        finally:
            sys.stdout = old
        self.assertTrue(os.path.exists(svg))
        self.assertIn("safest useful threshold: 0.95", buf.getvalue())
        res = json.load(open(out))
        self.assertEqual(res["safest_useful"]["fakes_closed"], 2)
        self.assertEqual(len(res["auto_close_curve"]), 4)


if __name__ == "__main__":
    unittest.main()
