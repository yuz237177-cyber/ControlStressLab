"""Check public log-weak-05 evidence and the offline artifact without outputs/."""
import csv
from hashlib import sha256
import json
from math import comb, sqrt
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reports/log-weak-05"
RECEIPT = json.loads((DATA / "checks.json").read_text(encoding="utf-8"))
CUT = RECEIPT["thresholds"]


def table(name):
    with (DATA / name).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


class WeakEvidence(unittest.TestCase):
    def test_published_files(self):
        for name, h in RECEIPT["csv_sha256"].items():
            self.assertEqual(sha256((DATA / name).read_bytes()).hexdigest(), h)
        page = (ROOT / "examples/log-weak.html").read_bytes()
        browser = json.loads((DATA / "page-check.json").read_text(encoding="utf-8"))
        self.assertTrue(browser["passed"] and browser["offline"] and browser["csv_roundtrip"])
        self.assertEqual(browser["errors"] + browser["network"], [])
        self.assertEqual([r["id"] for r in browser["examples"]], RECEIPT["example_ids"])
        self.assertEqual(sha256(page).hexdigest(), RECEIPT["page_sha256"])
        self.assertEqual(browser["page_sha256"], RECEIPT["page_sha256"])
        engine = (ROOT / "diagnosis/weak_browser.js").read_bytes()
        self.assertEqual(sha256(engine).hexdigest(), RECEIPT["browser_calculation"]["script"])
        self.assertIn(engine, page)
        self.assertEqual(RECEIPT["browser_calculation"]["estimates"], 3840)

    def test_design_and_thresholds(self):
        for name, n, expected in (("calibration.csv", 1, 1920), ("pairs.csv", 3, 3840)):
            data = table(name)
            self.assertEqual(len(data), 480*n)
            self.assertEqual(len({(r["index"],r["noise"],r["truth"]) for r in data}), 480*n)
            self.assertEqual(len({r[k] for r in data for k in ("a","a2","b","b2")}), expected)
            self.assertEqual(len({r["index"] for r in data}), 240)
            self.assertEqual(len({r["a"] for r in data}), 480)
        data = table("calibration.csv")
        self.assertTrue(all(r["truth"] == "normal" for r in data))
        for noise in ("white", "ar80"):
            group = [r for r in data if r["noise"] == noise]
            self.assertEqual(len(group), 240)
            self.assertEqual(RECEIPT["calibration_order_stats"][noise], {
                "L": sorted(float(r["score"]) for r in group)[143],
                "U": sorted(max(float(r["score"]),float(r["score2"])) for r in group)[-2],
                "A": sorted(float(r["gain"]) for r in group)[-2],
            })
        for k in ("L","U","A"):
            self.assertEqual(CUT[k], max(v[k] for v in RECEIPT["calibration_order_stats"].values()))

    def test_every_decision(self):
        data = table("pairs.csv")
        self.assertEqual(table("errors.csv"), [r for r in data if r["truth"] != r["selective"]])
        for r in data:
            for suffix, n in (("", 1), ("2", 2)):
                a = float(r["rho"+suffix])
                self.assertTrue(0 <= a <= .95)
                self.assertAlmostEqual(float(r["score"+suffix]),
                                       float(r["gain"+suffix])*sqrt(n*(1-a)/(1+a)))
            normal = "normal"
            primary = r["hypothesis"]
            g, s, t = (float(r[k]) for k in ("gain","score","score2"))
            self.assertEqual(r["legacy"], primary if g > 5 else normal)
            self.assertEqual(r["raw"], primary if g > CUT["A"] else normal)
            self.assertEqual(r["single"], primary if s > CUT["U"] else normal)
            self.assertEqual(int(r["repeat"]), int(CUT["L"] < s <= CUT["U"]))
            extra = r["hypothesis2"] if t > CUT["U"] else normal
            self.assertEqual(r["all_negative"], primary if s > CUT["U"] else extra)
            self.assertEqual(r["selective"], extra if r["repeat"] == "1" else r["single"])

    def test_group_counts_and_same_cost_control(self):
        data = table("pairs.csv")
        rest = [r for r in data if r["single"] == "normal"]
        n = sum(int(r["repeat"]) for r in rest)
        self.assertEqual((len(rest), n), (874, 545))
        p = n / len(rest)
        groups = table("groups.csv")
        self.assertEqual(len(groups), 90)
        for row in groups:
            z, t, key = row["noise"], row["truth"], row["method"]
            sub = [r for r in data if z in ("both", r["noise"]) and
                   (t in ("all", r["truth"]) or t == "weak" and r["truth"] != "normal")]
            self.assertEqual(len(sub), int(row["n"]))
            methods = (("single", 1-p), ("all_negative", p)) if key == "uniform_expected" else ((key, 1.),)
            actual = [0.]*5
            for method, weight in methods:
                for r in sub:
                    pred, truth = r[method], r["truth"]
                    repeat = int(r["repeat"]) if method == "selective" else (
                        method == "all_negative" and r["single"] == "normal")
                    outcome = (pred == truth, truth == "normal" != pred, pred == "normal" != truth,
                               pred != truth and "normal" not in (pred, truth), repeat)
                    for i, val in enumerate(outcome):
                        actual[i] += weight*val
            for k, val in zip(("correct","false_alarm","miss","wrong_cause","repeats"), actual):
                self.assertAlmostEqual(val, float(row[k]))
        k = sum(r["all_negative"] == r["truth"] != "normal" for r in rest)
        self.assertEqual(k, 124)
        ways = [comb(k, j)*comb(len(rest)-k, n-j) for j in range(k+1)]
        bounds = [next(i for i in range(k+1) if sum(ways[:i+1])*40 >= a*sum(ways)) for a in (1,39)]
        self.assertEqual(bounds, [67,87])
        self.assertAlmostEqual(RECEIPT["results"]["advantage"], 122 - k*p)
        self.assertEqual(RECEIPT["checks"]["validation"]["observed"], 18910)
