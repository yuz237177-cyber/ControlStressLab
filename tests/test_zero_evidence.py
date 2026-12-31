"""Recheck the public 06 evidence on a clean checkout using only the standard library."""
import csv
import hashlib
import json
from pathlib import Path
import unittest


ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reports/log-zero-06"
RECEIPT = json.loads((DATA / "checks.json").read_text(encoding="utf-8"))
AUDIT = RECEIPT["audit"]
CUT = json.loads((ROOT / "reports/log-weak-05/checks.json").read_text(encoding="utf-8"))["thresholds"]


def table(name):
    with (DATA / (name + ".csv")).open(encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def sha(blob):
    return hashlib.sha256(blob).hexdigest()


class ZeroEvidence(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.main = table("pairs")
        cls.stress = table("fixture")

    def test_artifacts_and_page(self):
        for k, h in RECEIPT["csv_sha256"].items():
            self.assertEqual(sha((DATA / k).read_bytes()), h)
        page = (ROOT / "examples/log-zero.html").read_bytes()
        self.assertEqual(sha(page), RECEIPT["page_sha256"])
        check = json.loads((DATA / "page-check.json").read_text(encoding="utf-8"))
        self.assertTrue(check["passed"] and check["offline"] and check["local_roundtrip"])
        self.assertEqual(check["page_sha256"], sha(page))
        self.assertEqual(check["network"] + check["errors"], [])
        self.assertEqual(len(check["examples"]), 8)
        for key in ("weak", "zero"):
            engine = (ROOT / "diagnosis" / (key + "_browser.js")).read_bytes()
            self.assertEqual(sha(engine), RECEIPT["browser"][key])
            self.assertIn(engine, page)
        self.assertTrue(AUDIT["passed"] and RECEIPT["browser"]["passed"])
        self.assertEqual(RECEIPT["browser"]["tasks"], 2400)

    def test_grouping_and_reference_counterexample(self):
        self.assertEqual((len(self.main), len(self.stress)), (1920, 480))
        self.assertEqual(len({r[k] for r in self.main for k in ("a", "b", "a2", "b2")}), 4800)
        self.assertEqual(len({r["z"] for r in self.main}), 1920)
        self.assertEqual(AUDIT["prior"] + AUDIT["runs"], AUDIT["observed"])
        self.assertEqual((AUDIT["overlap"], AUDIT["observed"]), (0, 23710))
        grouped = {(r["index"], r["noise"], r["truth"]):r for r in self.main}
        self.assertEqual(len(grouped), len(self.main))
        for r in self.stress:
            key = (r["index"], r["noise"])
            normal = grouped[key + ("normal",)]
            bias = grouped[key + ("bias",)]
            self.assertEqual(r["stress"], "1")
            for col in ("a", "b", "a2", "b2", "first_score", "repeat24", "selective05"):
                self.assertEqual(r[col], normal[col])
            for col in ("z", "long_before_mm", "long_after_mm", "short_score", "long_score"):
                self.assertEqual(r[col], bias[col])

    def test_static_and_guard_rules(self):
        for row in self.main + self.stress:
            self.assertEqual(int(row["repeat05"]), int(CUT["L"] < float(row["first_score"]) <= CUT["U"]))
            for method, p in (("zero6", "short_"), ("zero24", "long_"), ("guard24", "long_")):
                pre, post, se = [float(row[p+k]) for k in ("before_mm", "after_mm", "se_mm")]
                constant = (pre+post)/(2**.5*se)
                ramp = post/se
                self.assertAlmostEqual(constant, float(row[p+"constant"]))
                self.assertAlmostEqual(ramp, float(row[p+"ramp"]))
                label = "bias" if abs(constant) >= abs(ramp) else "drift"
                self.assertEqual(label, row[p+"cause"])
                amount = (pre+post)/2 if label == "bias" else post
                trigger = max(abs(constant), abs(ramp)) > 3.30
                if method == "guard24":
                    signed = float(row["first_c"] if label == "bias" else row["first_d"])
                    trigger = trigger and abs(signed) > 1.645 and signed * amount > 0
                self.assertEqual(int(row[method+"_used"]), int(trigger))
                self.assertEqual(row[method], label if trigger else row["single05"])
                mid = amount if label == "bias" else amount/2
                self.assertAlmostEqual(float(row[method+"_mid_mm"]), mid if trigger else 0.)

    def test_group_counts_and_costs(self):
        groups = table("groups")
        self.assertEqual(len(groups), 108)
        for row in groups:
            z, t, m = row["noise"], row["state"], row["method"]
            subset = [r for r in (self.stress if t=="fixture" else self.main)
                      if z in ("both", r["noise"]) and t in ("fixture", "all", r["truth"])]
            errors = [r for r in subset if r["truth"] != r[m]]
            self.assertEqual(len(subset), int(row["n"]))
            self.assertEqual(len(subset)-len(errors), int(row["correct"]))
            self.assertEqual(sum(r["truth"] == "normal" for r in errors), int(row["false_alarm"]))
            self.assertEqual(sum(r[m] == "normal" for r in errors), int(row["miss"]))
            self.assertEqual(sum("normal" not in (r[m],r["truth"]) for r in errors), int(row["wrong"]))
            cost = sum(24 * int(r["repeat05"]) if m == "selective05" else
                       0 if m == "single05" else 6 if m == "zero6" else 24 for r in subset)
            self.assertEqual(cost, int(row["extra_seconds"]))

    def test_preregistered_endpoint_and_all_errors(self):
        self.assertEqual(table("errors"), [r for r in self.main if r["truth"] != r["zero24"]])
        target = [r for r in self.main if r["noise"] == "ar80" and r["truth"] == "bias"]
        gain = sum(r["repeat24"] != "bias" == r["zero24"] for r in target)
        loss = sum(r["repeat24"] == "bias" != r["zero24"] for r in target)
        out = AUDIT["outcomes"]
        self.assertEqual((gain, loss, gain-loss), (out["fixed"], out["worse"], out["difference"]))
        self.assertEqual((len(target), gain, loss), (240,124,11))
        false = {z: sum(r["truth"] == "normal" != r["zero24"] and r["noise"] == z for r in self.main)
                 for z in ("white", "ar80")}
        self.assertEqual(false, out["false_alarms"])
        self.assertEqual(out["supported"], gain > loss and max(false.values()) <= 4)
