"""Check the public diagnosis tables without the private simulation archive."""
import csv
from hashlib import sha256
import json
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "reports/log-diagnosis-04"
CHECKS = json.loads((DATA / "checks.json").read_text(encoding="utf-8"))


def table(name):
    with (DATA / (name + ".csv")).open(encoding="utf-8-sig", newline="") as fh:
        return list(csv.DictReader(fh))


def hits(rows, key):
    return sum(row["truth"] == row[key] for row in rows)


class DiagnosisEvidence(unittest.TestCase):
    def test_public_bytes(self):
        for name, expected in CHECKS["csv_sha256"].items():
            self.assertEqual(sha256((DATA / name).read_bytes()).hexdigest(), expected, name)
        page = ROOT / "examples/log-diagnosis.html"
        browser = CHECKS["offline_page"]
        self.assertEqual(sha256(page.read_bytes()).hexdigest(), browser["html_sha256"])
        self.assertEqual(CHECKS["csv_sha256"]["04-pairs.csv"], browser["pairs_sha256"])

    def test_pairs_and_totals(self):
        seen = 8830
        for batch, counts in CHECKS["batches"].items():
            rows = table(batch + "-pairs")
            sources = {r["source"] for r in rows}
            targets = {r["target"] for r in rows}
            self.assertTrue(sources.isdisjoint(targets))
            self.assertEqual(len(sources), counts["conditions"])
            self.assertEqual(len(targets), len(rows))
            self.assertEqual(len(rows), counts["pairs"])
            self.assertEqual(len(sources | targets), counts["runs"])
            self.assertEqual(counts["previous"], seen)
            self.assertEqual(counts["overlap"], 0)
            seen += counts["runs"]
            self.assertEqual(counts["observed"], seen)
            for method, correct in counts["correct"].items():
                self.assertEqual(hits(rows, method), correct)
        self.assertEqual(seen, 13150)

    def test_original_outcomes(self):
        pairs = table("04-pairs")
        for group in table("04-groups"):
            m = group["method"]
            rows = [r for r in pairs if r["stage"] == group["stage"]]
            errors = [r for r in rows if r[m] != r["truth"]]
            self.assertEqual(len(rows), int(group["n"]))
            self.assertEqual(hits(rows, m), int(group["correct"]))
            self.assertEqual(sum(r[m] == "normal" for r in errors), int(group["miss"]))
            self.assertEqual(sum(r["truth"] == "normal" for r in errors), int(group["false_alarm"]))
            wrong = sum("normal" not in (r["truth"], r[m]) for r in errors)
            self.assertEqual(wrong, int(group["wrong_cause"]))

    def test_frozen_comparisons(self):
        causes = {"delay", "friction"}
        for batch in ("04b", "04c"):
            pairs = table(batch + "-pairs")
            for r in pairs:
                if r["refined"] != r["profile"]:
                    self.assertEqual({r["refined"], r["profile"]}, causes)
            for group in table(batch + "-groups"):
                stage = group["stage"]
                if stage == "all":
                    rows = pairs
                elif stage == "delay_or_friction":
                    rows = [r for r in pairs if r["truth"] in causes]
                else:
                    rows = [r for r in pairs if r["stage"] == stage]
                self.assertEqual(len(rows), int(group["n"]))
                for m in ("profile", "refined"):
                    self.assertEqual(hits(rows, m), int(group[m]))
                fixed = sum(r["profile"] != r["truth"] == r["refined"] for r in rows)
                worse = sum(r["refined"] != r["truth"] == r["profile"] for r in rows)
                self.assertEqual((fixed, worse), (int(group["fixed"]), int(group["worse"])))
